"""Manual sales and redemptions with an exclusive credit in the ledger."""

from decimal import Decimal, localcontext
from hashlib import sha256
from itertools import groupby
import json
import re

from account_dates import today_in_sao_paulo
from audit_trail import AuditTrail
from finance_validation import FinanceValidationError
from fund_registration import application_day, invested_cents
from investment_records import asset_class_label, asset_display_name, decimal
from investment_settlement import table_exists
from investment_valuation import position_events


LABELS = {'sale':'Venda','redeem':'Resgate'}
# 1.0089 r2: composição opcional do valor (bruto, IRRF, IOF, outras despesas); o crédito no Extrato continua sendo o líquido.
COST_FIELDS = {'gross':'o valor bruto','irrf':'o IRRF','iof':'o IOF','other_costs':'as outras despesas'}


def _cost_cents(value, field, label):
    text = value.strip() if isinstance(value, str) else ''
    if not text:
        return 0
    try:
        amount = Decimal(text)
    except Exception:
        raise FinanceValidationError(f'Informe {label} em reais e centavos.', field=field) from None
    if not amount.is_finite() or amount < 0 or amount != amount.quantize(Decimal('0.01')) or amount >= Decimal('1e13'):
        raise FinanceValidationError(f'Informe {label} em reais e centavos.', field=field)
    return int(amount * 100)


def cost_values(data):
    if not any(isinstance(data.get(k), str) and data.get(k).strip() for k in COST_FIELDS):
        return None
    values = {k + '_cents': _cost_cents(data.get(k), k, label) for k, label in COST_FIELDS.items()}
    if values['gross_cents'] <= 0:
        raise FinanceValidationError('Informe o valor bruto para detalhar IRRF, IOF e despesas.', field='gross')
    net = values['gross_cents'] - values['irrf_cents'] - values['iof_cents'] - values['other_costs_cents']
    if net <= 0:
        raise FinanceValidationError('IRRF, IOF e despesas não podem igualar ou superar o valor bruto.', field='gross')
    values['net_cents'] = net
    return values


def store_costs(db, entry_id, costs):
    db.execute('''CREATE TABLE IF NOT EXISTS investment_disposal_costs(
        entry_id INTEGER PRIMARY KEY REFERENCES lifecycle_entries(id), gross_cents INTEGER NOT NULL CHECK(gross_cents>0),
        irrf_cents INTEGER NOT NULL CHECK(irrf_cents>=0), iof_cents INTEGER NOT NULL CHECK(iof_cents>=0),
        other_costs_cents INTEGER NOT NULL CHECK(other_costs_cents>=0))''')
    db.execute('INSERT OR REPLACE INTO investment_disposal_costs VALUES(?,?,?,?,?)',
               (entry_id, costs['gross_cents'], costs['irrf_cents'], costs['iof_cents'], costs['other_costs_cents']))


def number(value, label, field):
    if not isinstance(value,str) or not re.fullmatch(r'[1-9][0-9]{0,18}',value) or int(value)>=2**63:
        raise FinanceValidationError(f'Selecione {label}.',field=field)
    return int(value)


def balances(db, account, asset, day, end):
    events, _, _ = position_events(db,end,account,asset)
    held = Decimal(0)
    later = []
    with localcontext() as context:
        context.prec = 60
        for event_day,rank,_,_,quantity,*_ in events:
            if event_day <= day:
                held = Decimal(quantity) if rank==1 else held+Decimal(quantity)
            else:
                later.append((event_day,rank,Decimal(quantity)))
        available = held
        balance = held
        for _,daily_events in groupby(later,key=lambda event:event[0]):
            daily=list(daily_events)
            # A later closing snapshot already incorporates that day's note trades.
            if any(rank==1 for _,rank,_ in daily):
                break
            balance += sum(quantity for _,_,quantity in daily)
            available = min(available,balance)
    return held, max(Decimal(0),available)


def available_position(db, data):
    """1.0089 r11: quantidade em carteira e disponível para venda/resgate (sem gravar nada)."""
    account=number(data['account'],'a conta da posição','account')
    asset=number(data['asset'],'o ativo','asset')
    day=application_day(data['day'])
    if not table_exists(db,'investment_assets'):
        return {'held':'0','available':'0'}
    held,available=balances(db,account,asset,day.isoformat(),today_in_sao_paulo().isoformat())
    plain=lambda d:format(d.normalize(),'f') if d else '0'
    result={'held':plain(held),'available':plain(available)}
    # 1.0089 r15 (P_LOTE19_01/02): custo da posição na data para o preço médio e o resultado estimado.
    try:
        from investment_valuation import valuation_points
        point=valuation_points(db,[day.isoformat()],account_id=account,asset_id=asset,include_holdings=True)[0]
        row=next((h for h in point.get('holdings',[]) if h['account']==account and h['asset']==asset),None)
        if row and row.get('cost_cents') is not None and held>0:
            result['cost_cents']=row['cost_cents']
    except Exception:
        pass
    return result


def payout_condition(db, movement, legacy_asset=None):
    if not table_exists(db,'investment_payout_links'):
        return ''
    other_asset=f' AND p.asset<>{int(legacy_asset)}' if legacy_asset is not None else ''
    return f' AND NOT EXISTS (SELECT 1 FROM investment_payout_links p WHERE p.movement={movement}{other_asset})'


def used_movement(db, movement):
    return any(table_exists(db,table) and db.execute(f'''
        SELECT 1 FROM {table} d JOIN lifecycle_entries e ON e.id=d.entry_id
        WHERE e.movement_id=?''',(movement,)).fetchone() is not None
        for table in ('investment_disposals','investment_payouts','investment_note_settlements'))


def occupied_credit(db, account, day, cents, *, investment_only=False, kind='income'):
    # r69: kind='expense' procura o débito (BTC pago pelo tomador); o Extrato guarda despesa com sinal negativo.
    signed = cents if kind == 'income' else -cents
    from fund_settlement import available_conditions
    has_entries=table_exists(db,'lifecycle_entries')
    if investment_only:
        available=''.join(f' AND NOT EXISTS (SELECT 1 FROM {table} d WHERE d.entry_id=e.id)'
                          for table in ('investment_disposals','investment_payouts')
                          if has_entries and table_exists(db,table))
    else:
        available=available_conditions(db,'e.id') if has_entries else ''
    payout=payout_condition(db,'m.id') if not investment_only else ''
    if table_exists(db,'movements') and (available or payout):
        allowed=(available+payout).removeprefix(' AND ')
        join='LEFT JOIN lifecycle_entries e ON e.movement_id=m.id' if has_entries else ''
        if db.execute(f'''SELECT 1 FROM movements m {join}
            WHERE m.account_id=? AND m.day=? AND m.cents=? AND m.deleted=0 AND m.transfer_id IS NULL
              AND NOT ({allowed}) LIMIT 1''',(account,day,signed)).fetchone():
            return True
    return bool(available and db.execute(f'''SELECT 1 FROM lifecycle_entries e
        WHERE e.account_id=? AND e.expected_day=? AND e.cents=? AND e.kind=? AND e.state=1
          AND e.deleted=0 AND NOT ({available.removeprefix(' AND ')}) LIMIT 1''',(account,day,cents,kind)).fetchone())


def credit_matches(db, account, day, cents, future, *, legacy_asset=None, kind='income'):
    signed = cents if kind == 'income' else -cents
    from fund_settlement import available_conditions
    has_entries=table_exists(db,'lifecycle_entries')
    matches=[]
    if not future and table_exists(db,'movements'):
        join='LEFT JOIN lifecycle_entries e ON e.movement_id=m.id' if has_entries else ''
        available=' AND (e.id IS NULL OR e.deleted=0)'+available_conditions(db,'e.id') if has_entries else ''
        payout=payout_condition(db,'m.id',legacy_asset)
        for entry,description in db.execute(f'''SELECT m.id,m.description FROM movements m {join}
            WHERE m.account_id=? AND m.day=? AND m.cents=? AND m.deleted=0 AND m.transfer_id IS NULL
              {available}{payout} ORDER BY m.id LIMIT 51''',(account,day,signed)):
            matches.append(dict(id=f'movement:{entry}',description=description,state='realized'))
    if has_entries and len(matches)<51:
        entries=available_conditions(db,'e.id')
        occurrence=(' AND NOT EXISTS (SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id)'
                    if table_exists(db,'lifecycle_occurrences') else '')
        for entry,description in db.execute(f'''SELECT e.id,e.description FROM lifecycle_entries e
            WHERE e.account_id=? AND e.expected_day=? AND e.cents=? AND e.kind=? AND e.state=1
              AND e.deleted=0 {entries}{occurrence} ORDER BY e.id LIMIT ?''',(account,day,cents,kind,51-len(matches))):
            matches.append(dict(id=f'entry:{entry}',description=description,state='planned'))
    if len(matches)>50:
        raise FinanceValidationError('Há muitos créditos compatíveis. Confira a conta, a data e o valor no Extrato.')
    return matches


def plan(db, data):
    operation=data['operation']
    if not isinstance(operation,str) or operation not in LABELS:
        raise FinanceValidationError('Escolha venda ou resgate.',field='operation')
    account=number(data['account'],'a conta da posição','account')
    cash=number(data['cash_account'],'a conta do crédito','cash_account')
    asset=number(data['asset'],'o ativo','asset')
    if not table_exists(db,'investment_assets'):
        raise FinanceValidationError('Cadastre a posição antes de registrar venda ou resgate.',field='asset')
    asset_row=db.execute('SELECT name,kind FROM investment_assets WHERE id=?',(asset,)).fetchone()
    if not asset_row:
        raise FinanceValidationError('Selecione um ativo cadastrado.',field='asset')
    available_accounts=dict(db.execute('''SELECT id,name FROM accounts
        WHERE id IN (?,?) AND active=1 AND account_type IN ('checking','investment','brokerage')''',(account,cash)))
    if account not in available_accounts or cash not in available_accounts:
        raise FinanceValidationError('Escolha contas ativas para a posição e para o crédito.')
    today=today_in_sao_paulo()
    day=application_day(data['day'])
    settlement=application_day(data['settlement_day'],'settlement_day')
    if day>today:
        raise FinanceValidationError('Informe a data da operação até hoje.',field='day')
    if settlement<day:
        raise FinanceValidationError('A liquidação deve ser na data da operação ou depois.',field='settlement_day')
    quantity=Decimal(decimal(data['quantity'],'Quantidade',field='quantity'))
    if quantity<=0:
        raise FinanceValidationError('Informe uma quantidade positiva.',field='quantity')
    costs=cost_values(data)
    if costs and not str(data.get('proceeds') or '').strip():
        data=dict(data,proceeds=f"{costs['net_cents']//100}.{costs['net_cents']%100:02d}")
    try:
        cents=invested_cents(data['proceeds'])
    except FinanceValidationError:
        raise FinanceValidationError('Informe o valor líquido recebido em reais e centavos.',field='proceeds') from None
    if costs and costs['net_cents']!=cents:
        shown=f"R$ {costs['net_cents']/100:,.2f}".replace(',','X').replace('.',',').replace('X','.')
        raise FinanceValidationError(f'O valor líquido deve ser o bruto menos IRRF, IOF e outras despesas ({shown}).',field='proceeds')
    raw_receipt=data['receipt']
    if not isinstance(raw_receipt,str) or len(raw_receipt.strip())>80 or any(not c.isprintable() for c in raw_receipt.strip()):
        raise FinanceValidationError('Informe uma referência de até 80 caracteres.',field='receipt')
    receipt=raw_receipt.strip()
    quantity_text=format(quantity.normalize(),'f')
    args=(account,asset,cash,operation,day.isoformat(),settlement.isoformat(),quantity_text,cents,receipt)
    if table_exists(db,'investment_disposals') and db.execute('''SELECT 1 FROM investment_disposals
        WHERE account=? AND asset=? AND cash_account=? AND operation=? AND day=? AND settlement_day=?
        AND quantity=? AND cents=? AND receipt=? COLLATE NOCASE''',args).fetchone():
        raise FinanceValidationError('Esta operação já consta no Histórico de investimentos.')
    held, available=balances(db,account,asset,day.isoformat(),today.isoformat())
    if quantity>available:
        if quantity<=held:
            raise FinanceValidationError('Essa quantidade deixaria uma operação posterior sem posição suficiente.',field='quantity')
        shown=format(available.normalize(),'f').replace('.',',') if available else '0'
        raise FinanceValidationError(f'A quantidade supera a posição disponível na conta e na data escolhidas ({shown}).',field='quantity')
    future=settlement>today
    matches=credit_matches(db,cash,settlement.isoformat(),cents,future)
    if not matches and occupied_credit(db,cash,settlement.isoformat(),cents):
        raise FinanceValidationError('O crédito correspondente já está vinculado a outra operação. Confira o Extrato.')
    result=dict(operation=operation,account=account,asset=asset,cash_account=cash,asset_name=asset_display_name(asset_row[1],asset_row[0]),
                asset_class=asset_class_label(asset_row[1]),account_name=available_accounts[account],cash_name=available_accounts[cash],
                day=day.isoformat(),settlement_day=settlement.isoformat(),quantity=quantity_text,cents=cents,
                receipt=receipt,held=str(held),available=str(available),remaining=str(held-quantity),future=future,matches=matches)
    if costs:
        result['costs']={k:v for k,v in costs.items() if k!='net_cents'}
    result['revision']=sha256(json.dumps(result,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return result


def settle_credit(data, preview, accounts, label, prefix):
    if data['settlement_revision']!=preview['revision']:
        raise FinanceValidationError('A posição ou o Extrato mudou. Confira a operação novamente.')
    choice=data['cash_choice']; candidate=data.get('cash_candidate')
    matches={item['id']:item for item in preview['matches']}
    lifecycle=accounts.entry_lifecycle
    if choice=='link' and isinstance(candidate,str) and candidate in matches:
        origin,identity=candidate.split(':')
        entry_id=int(identity) if origin=='entry' else lifecycle.adopt(movement_id=int(identity))['id']
        state=matches[candidate]['state']
    elif choice=='create' and not candidate and not matches:
        cents=preview['cents']
        day=preview['settlement_day']
        values=dict(account_id=preview['cash_account'],kind=preview.get('cash_kind','income'),amount=f'{cents//100}.{cents%100:02d}',
                    description=(label+' · '+preview['asset_name'])[:150])
        if preview['future']:
            state='planned'
            entry_id=lifecycle.save(dict(values,state=1,expected_day=day,request_key=prefix+data['request_key']))['id']
        else:
            state='realized'
            entry_id=lifecycle.adopt(movement_id=accounts.add_movement(dict(values,day=day)))['id']
    else:
        raise FinanceValidationError('Vincule um crédito compatível ou confirme a criação no Extrato.')
    return entry_id,state,choice


def commit(db, data, accounts):
    preview=plan(db,data)
    entry_id,state,choice=settle_credit(data,preview,accounts,LABELS[preview['operation']],'investment-exit-')
    if not table_exists(db,'investment_disposals'):
        db.execute('''CREATE TABLE investment_disposals(
            id INTEGER PRIMARY KEY, account INTEGER NOT NULL REFERENCES accounts(id),
            asset INTEGER NOT NULL REFERENCES investment_assets(id), cash_account INTEGER NOT NULL REFERENCES accounts(id),
            operation TEXT NOT NULL CHECK(operation IN ('sale','redeem')), day TEXT NOT NULL, settlement_day TEXT NOT NULL,
            quantity TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents>0), receipt TEXT NOT NULL COLLATE NOCASE,
            entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
            UNIQUE(account,asset,cash_account,operation,day,settlement_day,quantity,cents,receipt))''')
        db.execute('CREATE INDEX investment_disposal_day ON investment_disposals(day,account,asset)')
        AuditTrail.install(db,tables=('investment_disposals',))
    columns=('account','asset','cash_account','operation','day','settlement_day','quantity','cents','receipt')
    cursor=db.execute('''INSERT INTO investment_disposals(account,asset,cash_account,operation,day,settlement_day,
        quantity,cents,receipt,entry_id) VALUES(?,?,?,?,?,?,?,?,?,?)''',tuple(preview[key] for key in columns)+(entry_id,))
    if preview.get('costs'):
        store_costs(db,entry_id,preview['costs'])
    return dict(id=cursor.lastrowid,entry_id=entry_id,cash_state=state,cash_choice=choice,remaining=preview['remaining'])
