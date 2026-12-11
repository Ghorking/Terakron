"""Manage contract cash forecasts in the ledger without treating principal as yield."""

from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
import json
import re

from anbima_coupon_calendar import SOURCE, schedule
from app import Accounts
from audit_trail import AuditTrail
from finance_validation import FinanceValidationError
from fund_registration import application_day
from fund_settlement import available_conditions
from investment_disposals import number, payout_condition
from investment_income_forecasts import positions
from investment_records import asset_class_label, asset_display_name
from investment_private_estimate import PRODUCTS
from investment_settlement import table_exists
from note_market import folded

LABELS = {'interest':'Juros','amortization':'Amortização','principal':'Resgate no vencimento',
          'combined':'Juros e amortização no mesmo crédito'}
TABLE = 'investment_private_cash'
PENDING = '''FROM investment_private_cash f JOIN lifecycle_entries e ON e.id=f.original_entry AND e.id=f.entry_id
    WHERE e.state=1 AND e.deleted=0 AND e.kind='income' AND e.account_id=f.cash_account
      AND e.expected_day=f.payment AND e.cents=f.cents'''


def catalog(db):
    if not table_exists(db,'investment_fixed_titles'):
        return {}
    return {asset:dict(json.loads(terms),name=asset_display_name(kind,name),kind=asset_class_label(kind)) for asset,name,kind,terms in db.execute('''
        SELECT a.id,a.name,a.kind,t.terms FROM investment_assets a
        JOIN investment_fixed_titles t ON t.asset=a.id
        WHERE a.kind IN ('CDB','RDB','LCI','LCA','LC','LF','Debênture','CRI','CRA','LGI','LIG','Tesouro Direto')''')}


def agenda(titles,today):
    valid = any(title['kind']=='Debênture' and re.fullmatch(r'[A-Z0-9]{6}',title.get('code',''))
                for title in titles.values())
    if not valid:
        return set(),False
    rows,unavailable = schedule(today)
    by_day = defaultdict(set)
    for code,day,kind,_ in rows:
        by_day[code,day].add(kind)
    combined = {(code,day,'combined',day) for (code,day),kinds in by_day.items()
                if {'interest','amortization'}<=kinds}
    return rows | combined,unavailable


def treasury_due(title):
    if title['kind']=='Tesouro Direto':
        from datetime import date
        from investment_income_treasury import payment_day
        maturity=date.fromisoformat(title['expiry'])
        return (payment_day(maturity) or maturity).isoformat()
    return title['expiry']


def details(db,titles,events,today):
    names = dict(db.execute("SELECT id,name FROM accounts WHERE active=1 AND account_type IN ('checking','brokerage','investment')"))
    from investment_payment_sync import reported_units,PRIVATE
    choices = []
    for asset,title in titles.items():
        scheduled = {(day,kind) for code,day,kind,_ in events
                     if title['kind']=='Debênture' and code==title.get('code')}
        dates = [dict(payment=day,kind=kind,label=LABELS[kind]) for day,kind in sorted(scheduled)]
        for account,quantity in positions(db,asset,today.isoformat()).items():
            if quantity>0 and account in names:
                choices.append(dict(asset=asset,name=title['name'],kind=title['kind'],account=account,
                    account_name=names[account],expiry=title['expiry'],payment_expiry=treasury_due(title),treasury_fixed=title.get('title','').lower().startswith('tesouro prefixado'),code=title.get('code',''),events=dates,
                    units=str(reported_units(db,asset,account) or '') if title['kind'] in PRIVATE else '',rate_type=title.get('rate_type')))
    rows = []
    if table_exists(db,TABLE):
        for asset,account,kind,day,amount,state,deleted,entry,revision in db.execute('''
            SELECT f.asset,f.cash_account,f.kind,f.payment,e.cents,e.state,e.deleted,e.id,e.revision
            FROM investment_private_cash f JOIN lifecycle_entries e ON e.id=f.entry_id
            WHERE f.payment BETWEEN ? AND ? ORDER BY f.payment,f.asset''',
            ((today-timedelta(days=30)).isoformat(),(today+timedelta(days=90)).isoformat())):
            if asset not in titles or account not in names:
                continue
            title = titles[asset]
            label='Previsto no Extrato'
            tracked = db.execute('SELECT revision,official FROM investment_payment_sync WHERE entry=?',(entry,)).fetchone() if table_exists(db,'investment_payment_sync') else None
            if tracked:
                label += ' · ajuste manual' if tracked[0]!=revision else ' · referência publicada' if tracked[1] else ' · estimativa'
            rows.append(dict(asset=asset,name=title['name'],label=LABELS[kind],cash_account=account,
                account_name=names[account],cents=amount,payment=day,dates=[],net=True,
                status='Previsão removida' if deleted else label if state==1 else 'Recebido',
                source=SOURCE if title['kind']=='Debênture' else None,source_name='ANBIMA'))
    return choices,rows


def validate(titles,data,today):
    asset = number(data['asset'],'o título','asset')
    account = number(data['cash_account'],'a conta da posição','cash_account')
    kind = data['kind']
    day = application_day(data['settlement_day'],'settlement_day')
    try:
        cents = Accounts.parse_amount(data['proceeds'])
    except FinanceValidationError:
        cents = 0
    if cents<=0:
        raise FinanceValidationError('Informe o valor líquido em reais e centavos.',field='proceeds')
    title = titles.get(asset)
    if title is None or kind not in LABELS:
        raise FinanceValidationError('Confira o título e o tipo de pagamento.')
    if not today-timedelta(days=30)<=day<=today+timedelta(days=90):
        raise FinanceValidationError('Informe um pagamento entre os últimos 30 e os próximos 90 dias.')
    if title['kind'] in {'CRI','CRA'}:
        if day.isoformat()>title['expiry'] or (kind=='principal' and day.isoformat()!=title['expiry']):
            raise FinanceValidationError('Confira a data do evento e o vencimento.')
    elif title['kind']=='Tesouro Direto':
        from investment_income_treasury import payment_day
        from datetime import date
        expiry=date.fromisoformat(title['expiry'])
        due=payment_day(expiry) or expiry
        if not (kind=='principal' and day==due or kind=='interest' and day<due):
            raise FinanceValidationError('Confira o tipo de pagamento e o vencimento do Tesouro.')
    elif title['kind'] in PRODUCTS and title['kind']!='Debênture':
        if kind not in {'interest','principal'} or (kind=='principal' and day.isoformat()!=title['expiry']) or (
                kind=='interest' and day.isoformat()>=title['expiry']):
            raise FinanceValidationError('Confira o vencimento e os juros previstos no contrato do título.')
    else:
        events,unavailable = agenda({asset:title},today)
        listed = {(payment,event_kind) for code,payment,event_kind,_ in events if code==title.get('code')}
        if listed and (day.isoformat(),kind) not in listed:
            raise FinanceValidationError('Escolha um pagamento que conste na agenda da ANBIMA para esse código.')
        if not listed and (day.isoformat()>title['expiry'] or kind=='principal' and day.isoformat()!=title['expiry']):
            raise FinanceValidationError('Confira a data do evento manual e o vencimento da debênture.')
    return asset,account,kind,day.isoformat(),cents


def credits_on_day(db,account,day,cents=None):
    free = available_conditions(db,'credit.id')+payout_condition(db,'m.id')
    private = ('AND NOT EXISTS (SELECT 1 FROM investment_private_cash taken WHERE taken.entry_id=credit.id)'
               if table_exists(db,TABLE) else '')
    return db.execute(f'''SELECT m.id,m.description,m.cents FROM movements m
        LEFT JOIN lifecycle_entries credit ON credit.movement_id=m.id
        WHERE m.account_id=? AND m.day=? AND m.cents>0 AND (? IS NULL OR m.cents=?) AND m.deleted=0 AND m.transfer_id IS NULL
          AND (credit.id IS NULL OR (credit.deleted=0 AND credit.kind='income'))
          {private}{free} ORDER BY m.id LIMIT 51''',(account,day,cents,cents)).fetchall()


def candidate_id(row):
    move,_,_ = row
    return f'{move}:{sha256(repr(row).encode()).hexdigest()[:20]}'


def save(db,accounts,contract,title,today,candidate=None,*,automatic=False):
    asset,account,kind,payment,cents = contract
    if catalog(db).get(asset)!=title:
        raise FinanceValidationError('O cadastro do título mudou. Atualize a consulta.')
    if not db.execute("SELECT 1 FROM accounts WHERE id=? AND active=1 AND account_type IN ('checking','brokerage','investment')",
                      (account,)).fetchone() or positions(db,asset,today.isoformat()).get(account,0)<=0:
        raise FinanceValidationError('Escolha uma conta ativa que tenha posição no título.')
    if not table_exists(db,TABLE):
        db.execute('''CREATE TABLE investment_private_cash(
            asset INTEGER NOT NULL REFERENCES investment_assets(id), cash_account INTEGER NOT NULL REFERENCES accounts(id),
            kind TEXT NOT NULL, payment TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents>0),
            original_entry INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
            entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
            PRIMARY KEY(asset,cash_account,kind,payment))''')
        db.execute('CREATE INDEX investment_private_cash_due ON investment_private_cash(payment,cash_account)')
        AuditTrail.install(db,tables=(TABLE,))
    key = asset,account,kind,payment
    prior = db.execute('SELECT cents,entry_id FROM investment_private_cash WHERE asset=? AND cash_account=? AND kind=? AND payment=?',key).fetchone()
    conflicts = {'interest','amortization'} if kind=='combined' else {'combined'} if kind in {'interest','amortization'} else set()
    if conflicts and db.execute('''SELECT 1 FROM investment_private_cash f JOIN lifecycle_entries e ON e.id=f.entry_id
            WHERE f.asset=? AND f.cash_account=? AND f.payment=? AND e.deleted=0
              AND f.kind IN (SELECT value FROM json_each(?))''',(asset,account,payment,json.dumps(sorted(conflicts)))).fetchone():
        raise FinanceValidationError('Já existe uma previsão que inclui esse pagamento. Confira o Extrato.')
    movement = None
    if candidate is not None:
        credits = credits_on_day(db,account,payment)
        if payment>today.isoformat() or len(credits)>50:
            raise FinanceValidationError('Confira novamente o crédito no Extrato.')
        movement = next((row[0] for row in credits if candidate==candidate_id(row)),None)
        if movement is None:
            raise FinanceValidationError('O crédito selecionado mudou. Confira novamente no Extrato.')
    if prior:
        updated_amount = False
        if not automatic and table_exists(db,'investment_payment_sync'):
            auto=db.execute('SELECT revision FROM investment_payment_sync WHERE entry=?',(prior[1],)).fetchone()
            current=db.execute('SELECT revision,state,deleted FROM lifecycle_entries WHERE id=?',(prior[1],)).fetchone()
            if auto and current and current[0]==auto[0] and current[1]==1 and not current[2]:
                if prior[0]!=cents:
                    db.execute('UPDATE lifecycle_entries SET cents=?,revision=revision+1 WHERE id=?',(cents,prior[1]))
                    db.execute('UPDATE investment_private_cash SET cents=? WHERE entry_id=?',(cents,prior[1]))
                    prior=(cents,prior[1])
                    updated_amount = True
                db.execute('DELETE FROM investment_payment_sync WHERE entry=?',(prior[1],))
        if prior[0]!=cents:
            raise FinanceValidationError('Já existe uma previsão para esse pagamento. Confira o Extrato.')
        if candidate is not None:
            revision = db.execute('SELECT e.revision '+PENDING+' AND e.id=?',(prior[1],)).fetchone()
            if revision is None:
                raise FinanceValidationError('Esse pagamento já foi recebido ou a previsão foi alterada.')
            current = settle(db,accounts,prior[1],revision[0],movement)
            return dict(entry_id=current,created=False,state='received')
        result = dict(entry_id=prior[1],created=False)
        if updated_amount:
            result['updated_amount'] = True
        return result
    digest = sha256(str(key).encode()).hexdigest()[:24]
    description = f'{LABELS[kind]} · {title["kind"]} {title.get("code","")} · {title["name"]}'
    saved = accounts.entry_lifecycle.save(dict(account_id=account,kind='income',state=1,expected_day=payment,
        amount=f'{cents//100}.{cents%100:02d}',request_key='private-cash-'+digest,description=description[:150]))
    entry = saved['id']
    db.execute('INSERT INTO investment_private_cash VALUES(?,?,?,?,?,?,?)',(*key,cents,entry,entry))
    if candidate is not None:
        settle(db,accounts,entry,saved['revision'],movement)
    else:
        reconcile(db,accounts,today)
    current,state = db.execute('''SELECT e.id,e.state FROM investment_private_cash f
        JOIN lifecycle_entries e ON e.id=f.entry_id WHERE f.original_entry=?''',(entry,)).fetchone()
    return dict(entry_id=current,created=True,state='planned' if state==1 else 'received')


def compatible(title, kind, description):
    words = f' {folded(description)} '
    flag = {
        'interest':('JUROS','CUPOM','RENDIMENTO'),
        'principal':('RESGATE','VENCIMENTO','LIQUIDACAO'),
        'amortization':('AMORTIZACAO',),
        'combined':('AMORTIZACAO',),
    }[kind]
    if not any(f' {cue} ' in words for cue in flag):
        return False
    compound = ' AMORTIZACAO ' in words and any(f' {cue} ' in words for cue in ('JUROS','CUPOM','RENDIMENTO'))
    if (kind=='combined' and not compound) or (kind in {'interest','amortization'} and compound):
        return False
    code = folded(title.get('code',''))
    issuer = folded(title.get('issuer',''))
    return (len(code)>=4 and f' {code} ' in words) or (
        title['kind'] in PRODUCTS and f' {title["kind"]} ' in words and len(issuer)>=6 and f' {issuer} ' in words)


def settle(db,accounts,entry,revision,movement):
    current = accounts.entry_lifecycle.adopt(movement_id=movement)['id']
    accounts.entry_lifecycle.change_deleted(dict(entry_id=entry,expected_revision=revision,deleted=True))
    db.execute('UPDATE investment_private_cash SET entry_id=? WHERE original_entry=?',(current,entry))
    return current


def matching_forecast(db,credit):
    if not table_exists(db,TABLE):
        return None
    rows = db.execute('SELECT f.asset,f.kind,e.id '+PENDING+
        ' AND f.cash_account=? AND f.payment=? AND f.cents=?',(credit['account'],credit['day'],credit['cents'])).fetchall()
    titles = catalog(db) if rows else {}
    matches = [(entry,) for asset,kind,entry in rows if asset in titles and compatible(titles[asset],kind,credit['memo'])]
    return matches[0] if len(matches)==1 else None


def reconcile(db,accounts,today):
    if not table_exists(db,TABLE):
        return
    groups = defaultdict(list)
    for asset,acc,kind,day,cents,entry,revision in db.execute(
            'SELECT f.asset,f.cash_account,f.kind,f.payment,f.cents,e.id,e.revision '+PENDING+' AND f.payment<=?',
            (today.isoformat(),)):
        groups[acc,day,cents].append((asset,kind,entry,revision))
    if not groups:
        return
    titles = catalog(db)
    for (account,day,cents), forecasts in groups.items():
        credits = credits_on_day(db,account,day,cents)
        if len(credits)>50:
            continue
        matching = defaultdict(list)
        used = defaultdict(int)
        for asset,kind,entry,revision in forecasts:
            if asset in titles:
                for move,memo,_ in credits:
                    if compatible(titles[asset],kind,memo):
                        matching[entry,revision].append(move)
                        used[move]+=1
        for (entry,revision), movements in matching.items():
            if len(movements)==1 and used[movements[0]]==1:
                settle(db,accounts,entry,revision,movements[0])
