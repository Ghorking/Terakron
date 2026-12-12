"""Review and correct registered investment operations as one transaction."""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
from hashlib import sha256
import json

from account_dates import today_in_sao_paulo, validate_application_initial_day
from audit_trail import AuditTrail
from finance_validation import FinanceValidationError
from fund_registration import application_average, application_day, invested_cents
from fund_settlement import occupied_debit
from investment_disposals import credit_matches, occupied_credit
from investment_payouts import duplicate as duplicate_payout, terms as payout_terms
from investment_records import PRIVATE_TITLES, asset_class_label, asset_display_name, decimal
from investment_settlement import table_exists
from investment_valuation import position_events


def record(db, entry_id):
    if table_exists(db,'investment_payouts'):
        row=db.execute('''SELECT p.cash_account,p.asset,p.day,p.settlement_day,p.cents,a.name,a.kind,p.receipt,p.payout_type
            FROM investment_payouts p JOIN investment_assets a ON a.id=p.asset WHERE p.entry_id=?''',(entry_id,)).fetchone()
        if row:
            fields=('cash_account','asset','day','settlement','cents','name','class','receipt','payout_type')
            result=dict(zip(fields,row),account=row[0],operation='payout',quantity='',principal=False,cash_only=False)
            result['name'] = asset_display_name(result['class'],result['name'])
            result['class'] = asset_class_label(result['class'])
            return result
    for table, label, sql in (
        ('investment_fund_debits','application','''SELECT d.account,d.asset,d.account,d.day,p.settlement_day,
            q.quantity,p.invested_cents,a.name,a.kind,'' FROM investment_fund_debits d
            JOIN investment_fund_applications p USING(account,asset,day)
            JOIN investment_positions q USING(account,asset,day) JOIN investment_assets a ON a.id=d.asset
            WHERE d.entry_id=?'''),
        ('investment_disposals',None,'''SELECT d.account,d.asset,d.cash_account,d.day,d.settlement_day,
            d.quantity,d.cents,a.name,a.kind,d.receipt,d.operation FROM investment_disposals d
            JOIN investment_assets a ON a.id=d.asset WHERE d.entry_id=?'''),
    ):
        if not table_exists(db,table):
            continue
        row=db.execute(sql,(entry_id,)).fetchone()
        if row:
            fields=('account','asset','cash_account','day','settlement','quantity','cents','name','class','receipt')
            result=dict(zip(fields,row))
            result['name'] = asset_display_name(result['class'],result['name'])
            result['class'] = asset_class_label(result['class'])
            result['operation']=label or row[-1]
            result['principal']=result['class'] in ('CDB',*PRIVATE_TITLES)
            result['cash_only']=False
            if label and table_exists(db,'investment_receipt_terms'):
                term=db.execute('''SELECT json_extract(terms,'$.debit_kind') FROM investment_receipt_terms
                                   WHERE account=? AND asset=? AND day=?''',row[:2]+(row[3],)).fetchone()
                result['cash_only']=bool(term and term[0] in ('margin','adjustment','fees'))
            return result
    raise FinanceValidationError('Operação vinculada não encontrada no Histórico.')


def is_reversed(db, entry):
    return table_exists(db,'investment_operation_reversals') and db.execute(
        'SELECT 1 FROM investment_operation_reversals WHERE entry_id=?',(entry,)).fetchone() is not None


def daily_amounts(events):
    groups=defaultdict(list)
    for day,rank,_,_,quantity,*_ in events:
        groups[day].append((rank,Decimal(quantity)))
    return groups


def inventory(db, original, target, entry, today):
    scope=(today,original['account'],original['asset'])
    before=daily_amounts(position_events(db,*scope)[0])
    after=daily_amounts(position_events(db,*scope,excluded_entry=entry)[0])
    if target is not None:
        sold=original['operation']!='application'
        after[target['day']].append((2 if sold else 0,Decimal(target['quantity'])*(-1 if sold else 1)))
    current=next_quantity=Decimal(0)
    with localcontext() as ctx:
        ctx.prec=60
        for day in sorted(before.keys()|after.keys()):
            for rank,qty in sorted(before[day],key=lambda item:item[0]):
                current=qty if rank==1 else current+qty
            for rank,qty in sorted(after[day],key=lambda item:item[0]):
                next_quantity=qty if rank==1 else next_quantity+qty
            if day>=min(original['day'],target['day'] if target else original['day']) and next_quantity<min(current,Decimal(0)):
                raise FinanceValidationError('A alteração deixaria uma venda ou resgate sem posição suficiente.')
    return dict(before=str(current),after=str(next_quantity))


def target_values(db, original, entry, values, today):
    required={'day','settlement','quantity','amount','receipt'}
    if original['operation']=='payout':
        required.add('payout_type')
    if type(values) is not dict or values.keys()!=required or any(not isinstance(v,str) for v in values.values()):
        raise FinanceValidationError('Confira os dados da edição.')
    day=application_day(values['day'])
    settlement=application_day(values['settlement'],'settlement')
    if day.isoformat()>today or settlement<day:
        raise FinanceValidationError('A operação deve ser até hoje, com liquidação na mesma data ou depois.')
    cents=invested_cents(values['amount'])
    if original['operation']=='payout':
        from investment_payouts import validate_asset_kind
        validate_asset_kind(values['payout_type'],original['class'])
        receipt=payout_terms(values['payout_type'],values['receipt'])
        if values['quantity']:
            raise FinanceValidationError('Proventos são registrados pelo valor creditado.')
        if duplicate_payout(db,original['asset'],original['cash_account'],values['payout_type'],
                            settlement.isoformat(),cents,receipt,excluding=entry):
            raise FinanceValidationError('Já existe um provento com esses dados.')
        return dict(day=day.isoformat(),settlement=settlement.isoformat(),quantity='',cents=cents,
                    receipt=receipt,payout_type=values['payout_type'])
    purchase=original['operation']=='application'
    if purchase:
        account=db.execute('SELECT name,initial_day FROM accounts WHERE id=?',(original['cash_account'],)).fetchone()
        validate_application_initial_day(*account,day)
        expiry=title_expiry(db,original['asset'])
        if expiry and day.isoformat()>=expiry:
            raise FinanceValidationError('O vencimento do título deve ser posterior à data do investimento.',field='day')
        if expiry and settlement.isoformat()>expiry:
            raise FinanceValidationError('A liquidação deve ser até o vencimento do título.',field='settlement')
    if purchase and original['principal']:
        quantity=Decimal(cents).scaleb(-2)
    else:
        quantity=Decimal(decimal(values['quantity'],'Quantidade',field='quantity'))
    if quantity<=0:
        raise FinanceValidationError('Informe uma quantidade positiva.',field='quantity')
    if purchase and table_exists(db,'investment_receipt_terms'):
        row=db.execute('SELECT terms FROM investment_receipt_terms WHERE account=? AND asset=? AND day=?',
                       (original['account'],original['asset'],original['day'])).fetchone()
        saved=json.loads(row[0]) if row else {}
        if 'fees_cents' in saved:
            principal=cents-saved['fees_cents']
            if principal<=0:
                raise FinanceValidationError('O total debitado deve superar os custos operacionais.',field='amount')
            if saved.get('expiry') and day.isoformat()>saved['expiry']:
                raise FinanceValidationError('A operação ultrapassa o vencimento informado.',field='day')
            if saved.get('asset_class')=='Ação no exterior':
                with localcontext() as ctx:
                    ctx.prec=80
                    gross=quantity*Decimal(saved['unit_price'])*Decimal(saved['exchange_rate'])*100
                if principal!=gross.to_integral_value(rounding=ROUND_HALF_UP):
                    raise FinanceValidationError('Confira o total com custos, a quantidade, o preço e o câmbio do comprovante.',field='amount')
    if original['class'] in ('Contrato a termo','Mercado futuro') and quantity!=quantity.to_integral_value():
        raise FinanceValidationError('Informe um número inteiro de contratos.',field='quantity')
    receipt=values['receipt'].strip()
    if len(receipt)>80 or not all(c.isprintable() for c in receipt):
        raise FinanceValidationError('Informe uma referência de até 80 caracteres.',field='receipt')
    quantity=format(quantity.normalize(),'f')
    date=day.isoformat()
    if purchase and date!=original['day'] and db.execute('''
        SELECT 1 FROM investment_positions WHERE account=? AND asset=? AND day=?''',
        (original['account'],original['asset'],date)).fetchone():
        raise FinanceValidationError('Já existe posição desse ativo na nova data. Confira a Carteira.')
    if not purchase and db.execute('''SELECT 1 FROM investment_disposals WHERE entry_id<>? AND account=?
        AND asset=? AND cash_account=? AND operation=? AND day=? AND settlement_day=? AND quantity=? AND cents=?
        AND receipt=? COLLATE NOCASE''',(entry,original['account'],original['asset'],original['cash_account'],
        original['operation'],date,settlement.isoformat(),quantity,cents,receipt)).fetchone():
        raise FinanceValidationError('Já existe uma operação com esses dados.')
    return dict(day=date,settlement=settlement.isoformat(),quantity=quantity,cents=cents,receipt=receipt if not purchase else '')


def title_expiry(db, asset):
    """Vencimento do título de renda fixa, quando cadastrado."""
    if not table_exists(db,'investment_fixed_titles'):
        return None
    row=db.execute("SELECT json_extract(terms,'$.expiry') FROM investment_fixed_titles WHERE asset=?",(asset,)).fetchone()
    return row[0] if row and isinstance(row[0],str) else None


def date_warnings(db, original, target):
    if not target or original['operation']!='application':
        return []
    expiry=title_expiry(db,original['asset'])
    if expiry and target['settlement']==expiry:
        shown='/'.join(reversed(expiry.split('-')))
        return [f'A liquidação está igual ao vencimento do título ({shown}). Confira a data de liquidação no comprovante.']
    return []


def existing_debit(db, account, day, cents):
    if occupied_debit(db,account,day,cents):
        return True
    return db.execute('''SELECT 1 FROM movements WHERE account_id=? AND day=? AND cents=?
        AND deleted=0 AND transfer_id IS NULL
        UNION ALL SELECT 1 FROM lifecycle_entries WHERE account_id=? AND expected_day=? AND cents=?
        AND kind='expense' AND state=1 AND deleted=0 LIMIT 1''',(account,day,-cents,account,day,cents)).fetchone() is not None


def entry_number(identity):
    if not isinstance(identity,str) or not identity.isascii() or not identity.isdecimal() or len(identity)>19 or not 1<=int(identity)<2**63:
        raise FinanceValidationError('Selecione a operação no Histórico.')
    return int(identity)


def open_operation(db, identity):
    entry_id=entry_number(identity)
    if is_reversed(db,entry_id):
        raise FinanceValidationError('Esta operação já foi estornada.')
    return record(db,entry_id)


def inspection(db, accounts, data):
    entry_id=entry_number(data['entry_id'])
    original=open_operation(db,data['entry_id'])
    entry=accounts.entry_lifecycle._get(db,entry_id)
    kind='expense' if original['operation']=='application' else 'income'
    if entry['kind']!=kind or entry['account_id']!=original['cash_account'] or entry.get('transfer_id'):
        raise FinanceValidationError('A conta ou a natureza do lançamento vinculado mudou. Confira o Extrato.')
    today=today_in_sao_paulo().isoformat()
    effective=entry['realized_day'] or entry['expected_day']
    reversal=None
    if entry['realized_day'] and not entry['deleted']:
        reversal=accounts.reversals._preview(db,f"m:{entry['movement_id']}")
        if not reversal['original']['kind']==kind or reversal['original']['account_id']!=entry['account_id'] or (
                reversal['original']['day'],reversal['original']['cents'])!=(effective,entry['cents']):
            raise FinanceValidationError('A realização diverge do lançamento vinculado. Confira o Extrato.')
    action=data['action']
    duplicate_warning=None
    if action=='edit':
        target=target_values(db,original,entry_id,data.get('values'),today)
        if entry['deleted'] or (reversal and reversal['used_cents']):
            raise FinanceValidationError('O lançamento vinculado foi excluído ou já tem estorno. Confira o Extrato.')
        cash_changes=(effective,entry['cents'])!=(target['settlement'],target['cents'])
        if cash_changes:
            account=entry['account_id']; day=target['settlement']; cents=target['cents']
            duplicate=(existing_debit(db,account,day,cents) if kind=='expense' else
                       occupied_credit(db,account,day,cents) or credit_matches(db,account,day,cents,day>today))
            if duplicate:
                # 1.0089 r2: aviso, não bloqueio. A edição altera só este lançamento; nunca cria outro.
                duplicate_warning=('Há outro lançamento com a mesma conta, data e valor no Extrato. A edição altera só este lançamento; '
                                   'se o outro já é o correto, use Excluir nesta operação para não ficar em dobro.')
        effect='update' if cash_changes else 'keep'
    elif action=='reverse':
        if data.get('values') is not None:
            raise FinanceValidationError('Escolha apenas os dados do estorno.')
        target=None
        if not entry['deleted'] and (entry['cents'],effective)!=(original['cents'],original['settlement']):
            raise FinanceValidationError('O lançamento foi alterado no Extrato. Atualize a operação antes de estornar.')
        effect='already-deleted' if entry['deleted'] else 'cancel-forecast' if reversal is None else (
            'reverse' if reversal['remaining_cents'] else 'already-reversed')
    elif action=='delete':
        # r46: excluir apaga a operação e o lançamento vinculado do Extrato (vai para a lixeira, com histórico).
        if data.get('values') is not None:
            raise FinanceValidationError('Escolha apenas excluir.')
        target=None
        if entry['state']==3 and not entry['deleted']:
            raise FinanceValidationError('O lançamento vinculado está conciliado. Desfaça a conciliação no Extrato antes de excluir.')
        effect='already-deleted' if entry['deleted'] else 'delete'
    else:
        raise FinanceValidationError('Escolha editar, estornar ou excluir.')
    cash=dict(effect=effect,day=effective,cents=entry['cents'],state=entry['state'],kind=kind,description=entry['description'],
              reversal_cents=reversal['remaining_cents'] if reversal else None,
              realize=bool(target and effect=='update' and not entry['realized_day'] and target['settlement']<=today))
    position=None if original['operation']=='payout' else inventory(db,original,target,entry_id,today)
    public=dict(entry_id=entry_id,action=action,original=original,target=target,position=position,cash=cash,
                needs_reconciliation=entry['state']==3 and effect=='update',today=today,
                warnings=date_warnings(db,original,target)+([duplicate_warning] if duplicate_warning else []))
    public['revision']=sha256(json.dumps([public,entry['revision'],reversal['signature'] if reversal else None],
                                        sort_keys=True).encode()).hexdigest()
    return public,entry,reversal


def edit_position(db, original, target, entry_id):
    if original['operation']=='payout':
        if target['payout_type'] in ('coupon','amortization','btc','restitution','btc_debit'):
            from investment_payouts import ensure_kinds
            ensure_kinds(db)
        db.execute('''UPDATE investment_payouts SET day=?,settlement_day=?,cents=?,receipt=?,payout_type=? WHERE entry_id=?''',
                   (target['day'],target['settlement'],target['cents'],target['receipt'],target['payout_type'],entry_id))
        return
    if original['operation']!='application':
        db.execute('''UPDATE investment_disposals SET day=?,settlement_day=?,quantity=?,cents=?,receipt=? WHERE entry_id=?''',
                   (target['day'],target['settlement'],target['quantity'],target['cents'],target['receipt'],entry_id))
        if table_exists(db,'investment_disposal_costs'):
            # 1.0089 r2: o líquido editado mantém IRRF, IOF e despesas; o bruto acompanha.
            db.execute('''UPDATE investment_disposal_costs SET gross_cents=?+irrf_cents+iof_cents+other_costs_cents WHERE entry_id=?''',(target['cents'],entry_id))
        return
    old=(original['account'],original['asset'],original['day'])
    new=old[:2]+(target['day'],)
    quantity=target['quantity']; cents=target['cents']; settlement=target['settlement']
    if old!=new:
        db.execute('INSERT INTO investment_positions VALUES(?,?,?,?)',new+(quantity,))
        db.execute('''INSERT INTO investment_fund_applications
            SELECT account,asset,?,?,reference_quote,? FROM investment_fund_applications
            WHERE account=? AND asset=? AND day=?''',(new[2],cents,settlement,*old))
        db.execute('UPDATE investment_fund_debits SET day=? WHERE entry_id=?',(new[2],entry_id))
        if table_exists(db,'investment_receipt_terms'):
            db.execute('UPDATE investment_receipt_terms SET day=? WHERE account=? AND asset=? AND day=?',(new[2],*old))
        if table_exists(db,'investment_position_costs'):
            db.execute('UPDATE investment_position_costs SET day=? WHERE account=? AND asset=? AND day=?',(new[2],*old))
        db.execute('DELETE FROM investment_fund_applications WHERE account=? AND asset=? AND day=?',old)
        db.execute('DELETE FROM investment_positions WHERE account=? AND asset=? AND day=?',old)
    else:
        db.execute('UPDATE investment_positions SET quantity=? WHERE account=? AND asset=? AND day=?',(quantity,*old))
        db.execute('''UPDATE investment_fund_applications SET invested_cents=?,settlement_day=?
                      WHERE account=? AND asset=? AND day=?''',(cents,settlement,*old))
    if table_exists(db,'investment_receipt_terms'):
        db.execute('''UPDATE investment_receipt_terms SET terms=json_set(terms,'$.principal_cents',
                      ?-json_extract(terms,'$.fees_cents')) WHERE account=? AND asset=? AND day=?
                      AND json_type(terms,'$.fees_cents')='integer' ''',(cents,*new))
        db.execute('''UPDATE investment_receipt_terms SET terms=json_set(terms,'$.quantity',?)
                      WHERE account=? AND asset=? AND day=? AND json_type(terms,'$.quantity') IS NOT NULL''',(quantity,*new))
    if not original['cash_only']:
        db.execute('''UPDATE investment_position_costs SET average_price=? WHERE account=? AND asset=? AND day=?''',
                   (application_average(cents,Decimal(quantity)),*new))


def remove_operation(db, original, entry_id):
    if original['operation']=='payout':
        db.execute('DELETE FROM investment_payouts WHERE entry_id=?',(entry_id,))
        return
    if original['operation']!='application':
        db.execute('DELETE FROM investment_disposals WHERE entry_id=?',(entry_id,))
        if table_exists(db,'investment_disposal_costs'):
            db.execute('DELETE FROM investment_disposal_costs WHERE entry_id=?',(entry_id,))
        return
    key=(original['account'],original['asset'],original['day'])
    db.execute('DELETE FROM investment_fund_debits WHERE entry_id=?',(entry_id,))
    for table in ('investment_receipt_terms','investment_position_costs','investment_fund_applications'):
        if table_exists(db,table):
            db.execute(f'DELETE FROM {table} WHERE account=? AND asset=? AND day=?',key)
    db.execute('DELETE FROM investment_positions WHERE account=? AND asset=? AND day=?',key)


def update_cash(accounts, entry, target, key, reason, today):
    realized=bool(entry['realized_day'])
    future=target['settlement']>today
    fields={name:entry[name] for name in ('account_id','kind','description','category_id','contact_id','payment_method_id')}
    fields.update(entry_id=entry['id'],expected_revision=entry['revision'],reason=reason)
    if realized and future and entry['state']==3:
        old=accounts.entry_lifecycle.save(dict(fields,state=2,expected_day=entry['expected_day'],
            realized_day=entry['realized_day'],amount=amount_text(entry['cents']),request_key='inv-uncheck-'+key))
        fields['expected_revision']=old['revision']
    day=target['settlement']
    return accounts.entry_lifecycle.save(dict(fields,state=1 if future else 2,
        expected_day=day,realized_day=None if future else day,
        confirm_financial_edit=True,amount=amount_text(target['cents']),request_key='inv-edit-'+key,
        **({} if realized or future else {'confirm_realization':True})),
        return_to_plan=realized and future,realization=not realized and not future)


def amount_text(cents):
    return f'{cents//100}.{cents%100:02d}'


def apply(db, accounts, data, check_balance):
    from beta_writes import BetaWrites
    preview,entry,reversal=inspection(db,accounts,data)
    if data['revision']!=preview['revision']:
        raise FinanceValidationError('A Carteira ou o Extrato mudou. Confira a alteração novamente.')
    if preview['needs_reconciliation'] and data.get('confirm_reconciled') is not True:
        raise FinanceValidationError('Confirme o desfazimento da conciliação do lançamento vinculado.')
    reason=data['reason'].strip()
    if len(reason)>200:
        raise FinanceValidationError('Informe um motivo de até 200 caracteres.')
    reason=reason or {'reverse':'Estorno de investimento','delete':'Exclusão de investimento'}.get(preview['action'],'Edição de investimento')
    identity=entry['id']; key=data['request_key']; account=entry['account_id']
    before=BetaWrites._balances(db,(account,))
    original=preview['original']; target=preview['target']; effect=preview['cash']['effect']
    reversal_id=None
    if target:
        if effect=='update':
            update_cash(accounts,entry,target,key,reason,preview['today'])
        edit_position(db,original,target,identity)
    elif preview['action']=='delete':
        if effect=='delete':
            BetaWrites._set_deleted_entry(db,accounts,dict(entry_id=identity,expected_revision=entry['revision'],
                deleted=True,reason=reason),check_balance,track_balance=False)
        remove_operation(db,original,identity)
    else:
        if effect=='cancel-forecast':
            BetaWrites._set_deleted_entry(db,accounts,dict(entry_id=identity,expected_revision=entry['revision'],
                deleted=True,reason=reason),check_balance,track_balance=False)
        elif effect=='reverse':
            result=accounts.reversals.save(dict(reference=f"m:{entry['movement_id']}",amount=amount_text(reversal['remaining_cents']),
                day=preview['today'],reason=reason,signature=reversal['signature'],confirmed=True,request_key='inv-reverse-'+key))
            reversal_id=result['id']
        db.execute('''CREATE TABLE IF NOT EXISTS investment_operation_reversals(
            entry_id INTEGER PRIMARY KEY REFERENCES lifecycle_entries(id), day TEXT NOT NULL,
            reversal_id INTEGER UNIQUE REFERENCES reversals(id), effect TEXT NOT NULL)''')
        db.execute('INSERT INTO investment_operation_reversals VALUES(?,?,?,?)',
                   (identity,preview['today'],reversal_id,effect))
    check_balance(before,BetaWrites._balances(db,(account,)))
    if not table_exists(db,'investment_operation_changes'):
        db.execute('''CREATE TABLE investment_operation_changes(id INTEGER PRIMARY KEY,
            entry_id INTEGER NOT NULL REFERENCES lifecycle_entries(id), action TEXT NOT NULL,
            day TEXT NOT NULL, reason TEXT NOT NULL, previous TEXT NOT NULL, updated TEXT,
            cash_effect TEXT NOT NULL, actor TEXT NOT NULL)''')
        AuditTrail.install(db,tables=('investment_operation_changes',))
    db.execute('''INSERT INTO investment_operation_changes(entry_id,action,day,reason,previous,updated,cash_effect,actor)
        VALUES(?,?,?,?,?,?,?,audit_actor())''',(identity,preview['action'],preview['today'],reason,
        json.dumps(original,ensure_ascii=False),json.dumps(target,ensure_ascii=False),effect))
    return dict(entry_id=identity,action=preview['action'],position=preview['position'],cash_effect=effect,reversal_id=reversal_id)
