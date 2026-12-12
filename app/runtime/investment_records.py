"""Private investment records. Cash stays in the ordinary account ledger."""
import re
from datetime import date
from decimal import Decimal
import json
from finance_validation import FinanceValidationError

FUND_CLASSES = ('Fundo', 'Fundo de renda fixa', 'Fundo multimercado', 'Fundo de ações', 'Fundo cambial', 'FMP-FGTS')
PRIVATE_TITLES = ('RDB', 'LCA', 'LCI', 'LC', 'LIG', 'CRA', 'CRI', 'LF', 'Debênture')
CLASSES = (*FUND_CLASSES, 'Ação', 'FII', 'FIAGRO', 'FI-Infra', 'FIP', 'BDR', 'ETF', 'ETF de renda fixa',
           'Tesouro Direto', 'CDB', *PRIVATE_TITLES, 'Derivativo', 'Opção', 'Direito de subscrição',
           'Contrato a termo', 'Mercado futuro', 'Criptomoeda', 'Moeda', 'Imóvel', 'Outros ativos',
           'PGBL', 'VGBL', 'COE', 'Ação no exterior')
IDENTIFIERS = {'ticker','isin','cnpj'}
FIELDS = {
    'investment-manual-draft': {'note_command'},
    'investment-manual-daytrade': {'note_command'},
    'investment-manual-confirm': {'note_command'},
    'investment-manual-open': {'note_command'},
    'investment-manual-edit': {'note_command'},
    'asset-add': {'name','asset_class'},
    'asset-edit': {'asset','name','revision'},
    'asset-archive': {'asset','revision'},
    'asset-reclassify': {'confirm'},
    'payout-backfill': {'confirm'},
    'note-consolidate': {'confirm'},
    'asset-merge': {'source','target','confirm'},
    'asset-merge-undo': {'merge'},
    'asset-not-duplicate': {'source','target'},
    'portfolio-link': {'account','bank','name','revision'},
    'position-add': {'account','asset','day','quantity'},
    'position-edit': {'account','asset','original_day','day','quantity'},
    'title-position-add': {'account','day','product','issuer','cnpj','rate_type','rate','expiry','code','value','applied'},
    'title-position-edit': {'asset','original_account','original_day','expected','account','day',
                            'product','issuer','cnpj','rate_type','rate','expiry','code','quantity','value','applied','confirm'},
    'quote-add': {'asset','day','price','source'},
    'invest-suggestions': {'enabled'},
    'invest-tax-month': {'month','adjustments'},
    'invest-gcap-save': {'id','asset','kind','acquired','cost','sold','sale','expenses'},
    'invest-gcap-remove': {'id'},
    'payout-link': {'movement','account','asset','day','cents','memo'},
    'payout-unlink': {'movement','account','asset','day','cents','memo'},
    'event-add': {'account','asset','day','description'},
    'corporate-event-remove': {'event'},
    'title-terms-edit': {'asset','expiry','issuer','cnpj','rate_type','rate','code','title','confirm'},
    'note-divergence-adjust': {'note'},
}
def ensure(db):
    for sql in (
        'CREATE TABLE IF NOT EXISTS investment_assets(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE COLLATE NOCASE,kind TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1,revision INTEGER NOT NULL DEFAULT 1)',
        'CREATE TABLE IF NOT EXISTS investment_portfolios(account INTEGER PRIMARY KEY REFERENCES accounts(id),bank INTEGER REFERENCES accounts(id),name TEXT NOT NULL,revision INTEGER NOT NULL)',
        'CREATE TABLE IF NOT EXISTS investment_positions(account INTEGER REFERENCES accounts(id),asset INTEGER REFERENCES investment_assets(id),day TEXT NOT NULL,quantity TEXT NOT NULL,PRIMARY KEY(account,asset,day))',
        'CREATE TABLE IF NOT EXISTS investment_quotes(asset INTEGER REFERENCES investment_assets(id),day TEXT NOT NULL,price TEXT NOT NULL,source TEXT NOT NULL,PRIMARY KEY(asset,day))',
        'CREATE TABLE IF NOT EXISTS investment_events(id INTEGER PRIMARY KEY,account INTEGER REFERENCES accounts(id),asset INTEGER REFERENCES investment_assets(id),day TEXT NOT NULL,description TEXT NOT NULL)'):
        db.execute(sql)

def text(value,label,limit=100):
    if not isinstance(value,str) or not 1<=len(value.strip())<=limit:
        raise FinanceValidationError(f'{label}: informe entre 1 e {limit} caracteres.')
    return value.strip()

def decimal(value,label,signed=False,*,field=None):
    places = 12 if field == 'price' else 8
    pattern = (r'-?' if signed else '') + rf'[0-9]{{1,12}}([.,][0-9]{{1,{places}}})?'
    if not isinstance(value,str) or not re.fullmatch(pattern,value):
        raise FinanceValidationError(f'{label}: informe um número com até {places} casas decimais.',field=field)
    return format(Decimal(value.replace(',','.')),'f')

def asset_identifiers(values):
    identifiers = {}
    for field in sorted(IDENTIFIERS & values.keys()):
        raw = values[field]
        if not isinstance(raw,str) or not raw.isascii() or len(raw)>30:
            raise FinanceValidationError(f'Confira {field.upper()}.',field=field)
        value = raw.strip().upper()
        if value:
            if field == 'cnpj':
                value = canonical_cnpj(value)
            elif field == 'isin':
                validate_isin(value)
            elif not re.fullmatch(r'[A-Z0-9][A-Z0-9.-]{0,19}',value):
                raise FinanceValidationError('Confira o código de negociação.',field='ticker')
        identifiers[field] = value or None
    return identifiers


def canonical_cnpj(value):
    if re.fullmatch(r'[A-Z0-9]{2}\.[A-Z0-9]{3}\.[A-Z0-9]{3}/[A-Z0-9]{4}-[0-9]{2}',value):
        value = value.translate(str.maketrans('','','./-'))
    if re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',value) and len(set(value))>1:
        stem = [ord(char)-48 for char in value[:12]]
        for _ in range(2):
            rem = sum(item*(2+index%8) for index,item in enumerate(reversed(stem)))%11
            stem.append(0 if rem<2 else 11-rem)
        if value[-2:] == str(stem[-2])+str(stem[-1]):
            return value
    raise FinanceValidationError('Confira o CNPJ e seus dígitos verificadores.',field='cnpj')


def validate_isin(value):
    if re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}[0-9]',value):
        digits = ''.join(str(int(char,36)) for char in value)
        pairs = [int(char)*(1+index%2) for index,char in enumerate(reversed(digits))]
        if sum(n//10+n%10 for n in pairs)%10==0:
            return
    raise FinanceValidationError('Confira o ISIN e seu dígito verificador.',field='isin')


def asset_class_label(kind):
    return 'LIG' if kind == 'LGI' else kind


def asset_display_name(kind, name):
    # Keep custom names and historical receipts intact.
    if kind == 'LGI' and name.startswith('LGI · '):
        return 'LIG' + name[3:]
    return name


def save(db,action,v,actor=None,*,asset_name_limit=100):
    if action=='investment-manual-daytrade':
        from investment_manual_daytrade import command
        return command(db,v['note_command'])
    if action in ('investment-manual-draft','investment-manual-open','investment-manual-edit','investment-manual-confirm'):
        from investment_manual_notes import apply_command
        return apply_command(db, action, v['note_command'], actor)
    if action in ('invest-gcap-save','invest-gcap-remove'):
        from investment_gcap import save as gcap_save, remove as gcap_remove
        return (gcap_save if action=='invest-gcap-save' else gcap_remove)(db,v)
    if action=='invest-tax-month':
        from investment_tax import save_month
        try:
            return save_month(db,v,actor)
        except ValueError as error:
            raise FinanceValidationError(str(error)) from None
    if action in ('invest-suggestions','payout-link','payout-unlink'):
        from investment_review import save_review
        return save_review(db,action,v,actor)
    if action=='title-position-edit':
        from investment_position_edit import edit
        return edit(db,v)
    if action=='title-terms-edit':
        from fixed_income_terms_edit import edit
        return edit(db,v)
    if action=='note-divergence-adjust':
        from investment_notes import adjust_divergence
        note=v['note']
        if not isinstance(note,str) or not re.fullmatch(r'[0-9]{1,19}',note):
            raise FinanceValidationError('Nota não encontrada.')
        return adjust_divergence(db,int(note),actor or 'usuario')
    if action=='corporate-event-remove':
        from investment_corporate_events import remove
        return remove(db,v)
    corporate = action=='event-add' and v.get('event_type') not in (None,'','note')
    if action=='event-add' and v.get('event_type') in (None,'','note'):
        v={key:value for key,value in v.items() if key in FIELDS['event-add']}
    if corporate and v.get('account') in (None,''):
        v={key:value for key,value in v.items() if key!='account'}
    for field,label in (('account','uma conta de investimento válida'),('asset','um ativo válido'),('bank','uma conta corrente válida')):
        if field not in v or (field=='bank' and v[field] in (None,'')):
            continue
        value=v[field]
        if isinstance(value,str) and re.fullmatch(r'[0-9]{1,19}',value):
            value=int(value)
        if type(value) is not int or not 0<value<=2**63-1:
            raise FinanceValidationError(f'Selecione {label}.',field=field)
    ensure(db)
    if 'day' in v:
        try: valid=date.fromisoformat(v['day']).isoformat()==v['day']
        except (TypeError,ValueError): valid=False
        if not valid: raise FinanceValidationError('Data inválida.',field='day')
    asset=None
    if 'asset' in v:
        asset=db.execute('SELECT kind,revision FROM investment_assets WHERE id=? AND active=1',(v['asset'],)).fetchone()
        if not asset: raise FinanceValidationError('Selecione um ativo vigente.',field='asset')
    if 'account' in v and not db.execute(
        "SELECT id FROM accounts WHERE id=? AND active=1 AND account_type IN ('checking','investment','brokerage')",
        (v['account'],),
    ).fetchone():
        raise FinanceValidationError('Selecione uma conta corrente, de corretora ou de investimento ativa.',field='account')
    if action=='title-position-add':
        return title_position(db,v)
    if action=='asset-merge-undo':
        from asset_merge import undo
        return undo(db,v['merge'])
    if action=='asset-not-duplicate':
        from asset_merge import dismiss
        return dismiss(db,v['source'],v['target'])
    if action=='asset-merge':
        from asset_merge import merge
        return merge(db,v['source'],v['target'],v['confirm'])
    if action=='note-consolidate':
        from note_consolidation import run
        return run(db,v['confirm'])
    if action=='payout-backfill':
        from investment_payouts import backfill
        return backfill(db,v['confirm'])
    if action=='asset-reclassify':
        from asset_classes import apply as reclassify
        return reclassify(db,v['confirm'])
    if action in ('asset-add','asset-edit'):
        identifiers=asset_identifiers(v)
        name=text(v['name'],'Nome do ativo',asset_name_limit)
        if db.execute('SELECT 1 FROM investment_assets WHERE name=? AND id<>?',(name,v.get('asset',0))).fetchone():
            raise FinanceValidationError('Já existe um ativo com este nome.')
    if action=='asset-add':
        kind = asset_class_label(v['asset_class'])
        if kind not in CLASSES: raise FinanceValidationError('Classe do ativo inválida.')
        asset_id=db.execute('INSERT INTO investment_assets(name,kind) VALUES(?,?)',(name,kind)).lastrowid
    elif action in ('asset-edit','asset-archive'):
        if str(asset[1])!=v['revision']: raise FinanceValidationError('O ativo mudou. Reabra o cadastro.')
        if action=='asset-edit':
            asset_id=v['asset']
            db.execute('UPDATE investment_assets SET name=?,revision=revision+1 WHERE id=?',(name,asset_id))
            if v.get('asset_class'):
                # r43: a classe também é editada no Editar ativo.
                kind = asset_class_label(v['asset_class'])
                if kind not in CLASSES: raise FinanceValidationError('Classe do ativo inválida.',field='asset_class')
                db.execute('UPDATE investment_assets SET kind=? WHERE id=?',(kind,asset_id))
        else: db.execute('UPDATE investment_assets SET active=0,revision=revision+1 WHERE id=?',(v['asset'],))
    elif action=='portfolio-link':
        bank=v['bank'] or None
        if bank and str(bank)==str(v['account']):
            raise FinanceValidationError('A carteira já usa esta conta corrente. Escolha outra conta vinculada ou deixe Sem vínculo.')
        if bank and not db.execute("SELECT 1 FROM accounts WHERE id=? AND active=1 AND account_type='checking'",(bank,)).fetchone(): raise FinanceValidationError('Escolha uma conta corrente ativa.',field='bank')
        old=db.execute('SELECT revision FROM investment_portfolios WHERE account=?',(v['account'],)).fetchone()
        if str(old[0] if old else 0)!=v['revision']: raise FinanceValidationError('A carteira mudou. Reabra o formulário.')
        db.execute('INSERT INTO investment_portfolios VALUES(?,?,?,1) ON CONFLICT(account) DO UPDATE SET bank=excluded.bank,name=excluded.name,revision=revision+1',(v['account'],bank,text(v['name'],'Carteira')))
    elif action=='position-add':
        quantity=decimal(v['quantity'],'Quantidade',asset[0] in ('Opção','Derivativo'),field='quantity')
        average_price = v.get('average_price')
        if average_price not in (None, ''):
            average_price = decimal(average_price,'Preço médio',field='price')
            if Decimal(average_price) < 0:
                raise FinanceValidationError('Informe um preço médio válido.',field='average_price')
            if Decimal(quantity) < 0:
                raise FinanceValidationError('O preço médio inicial está disponível para posições compradas.',field='quantity')
        if db.execute('SELECT 1 FROM investment_positions WHERE account=? AND asset=? AND day=?',(v['account'],v['asset'],v['day'])).fetchone():raise FinanceValidationError('Já existe posição para este ativo, conta e data.')
        db.execute('INSERT INTO investment_positions VALUES(?,?,?,?)',(v['account'],v['asset'],v['day'],quantity))
        if average_price not in (None, ''):
            db.execute('''CREATE TABLE IF NOT EXISTS investment_position_costs(
                account INTEGER NOT NULL, asset INTEGER NOT NULL, day TEXT NOT NULL,
                average_price TEXT NOT NULL, PRIMARY KEY(account,asset,day),
                FOREIGN KEY(account,asset,day) REFERENCES investment_positions(account,asset,day))''')
            db.execute('INSERT INTO investment_position_costs VALUES(?,?,?,?)',
                       (v['account'],v['asset'],v['day'],average_price))
    elif action=='position-edit':
        # r47: editar a posição informada (data, quantidade e preço médio) no próprio Editar ativo; remove='sim' apaga.
        old=(v['account'],v['asset'],v['original_day'])
        if not db.execute('SELECT 1 FROM investment_positions WHERE account=? AND asset=? AND day=?',old).fetchone():
            raise FinanceValidationError('A posição mudou. Reabra o ativo.')
        costs=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_position_costs'").fetchone()
        db.execute('PRAGMA defer_foreign_keys=ON')
        if v.get('remove')=='sim':
            if costs: db.execute('DELETE FROM investment_position_costs WHERE account=? AND asset=? AND day=?',old)
            db.execute('DELETE FROM investment_positions WHERE account=? AND asset=? AND day=?',old)
            return dict(saved=True,removed=True)
        quantity=decimal(v['quantity'],'Quantidade',asset[0] in ('Opção','Derivativo'),field='quantity')
        average_price=v.get('average_price')
        if average_price not in (None,''):
            average_price=decimal(average_price,'Preço médio',field='average_price')
        # r70: trocar a conta da posição informada (ex.: posição inicial importada na corretora errada).
        target=v.get('new_account') or v['account']
        if str(target)!=str(v['account']):
            if not (isinstance(target,str) and re.fullmatch(r'[0-9]{1,19}',target)) or not db.execute(
                    "SELECT 1 FROM accounts WHERE id=? AND active=1 AND account_type IN ('checking','investment','brokerage')",(int(target),)).fetchone():
                raise FinanceValidationError('Selecione uma conta corrente, de corretora ou de investimento ativa.',field='new_account')
            target=int(target)
        new=(target,v['asset'],v['day'])
        if tuple(map(str,new))!=tuple(map(str,old)):
            if db.execute('SELECT 1 FROM investment_positions WHERE account=? AND asset=? AND day=?',new).fetchone():
                raise FinanceValidationError('Já existe posição deste ativo nessa conta e data. Escolha outra data ou edite a posição existente.',field='day')
            linked=[t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('investment_fund_applications','investment_receipt_terms','investment_fund_debits')")]
            for table in linked:
                if db.execute(f'SELECT 1 FROM {table} WHERE account=? AND asset=? AND day=?',old).fetchone():
                    raise FinanceValidationError('Esta posição veio de uma aplicação. Mude a data pela aplicação, no mesmo Editar ativo.',field='day')
            db.execute('UPDATE investment_positions SET account=?,day=?,quantity=? WHERE account=? AND asset=? AND day=?',(target,v['day'],quantity,*old))
            if costs: db.execute('UPDATE investment_position_costs SET account=?,day=? WHERE account=? AND asset=? AND day=?',(target,v['day'],*old))
        else:
            db.execute('UPDATE investment_positions SET quantity=? WHERE account=? AND asset=? AND day=?',(quantity,*old))
        if average_price not in (None,''):
            db.execute('''CREATE TABLE IF NOT EXISTS investment_position_costs(
                account INTEGER NOT NULL, asset INTEGER NOT NULL, day TEXT NOT NULL,
                average_price TEXT NOT NULL, PRIMARY KEY(account,asset,day),
                FOREIGN KEY(account,asset,day) REFERENCES investment_positions(account,asset,day))''')
            db.execute('INSERT INTO investment_position_costs VALUES(?,?,?,?) ON CONFLICT(account,asset,day) DO UPDATE SET average_price=excluded.average_price',(*new,average_price))
    elif action=='quote-add':
        price=decimal(v['price'],'Cotação',field='price')
        if db.execute('SELECT 1 FROM investment_quotes WHERE asset=? AND day=?',(v['asset'],v['day'])).fetchone():raise FinanceValidationError('Já existe cotação deste ativo nessa data.')
        db.execute('INSERT INTO investment_quotes VALUES(?,?,?,?)',(v['asset'],v['day'],price,text(v['source'],'Fonte')))
    elif corporate:
        from investment_corporate_events import save as save_corporate_event
        return save_corporate_event(db,v)
    elif action=='event-add':
        event_id=db.execute('INSERT INTO investment_events(account,asset,day,description) VALUES(?,?,?,?)',(v['account'],v['asset'],v['day'],text(v['description'],'Evento'))).lastrowid
        return {'saved':True,'event_ref':['note',event_id]}
    if action in ('asset-add','asset-edit') and 'nickname' in v:
        from investment_nicknames import store as store_nickname
        store_nickname(db,asset_id,v.get('nickname'))
    if action in ('asset-add','asset-edit') and identifiers:
        db.execute('''CREATE TABLE IF NOT EXISTS investment_asset_identifiers(
            asset INTEGER REFERENCES investment_assets(id), field TEXT NOT NULL, value TEXT NOT NULL,
            PRIMARY KEY(asset,field))''')
        for field,value in identifiers.items():
            if value is None:
                db.execute('DELETE FROM investment_asset_identifiers WHERE asset=? AND field=?',(asset_id,field))
            else:
                db.execute('''INSERT INTO investment_asset_identifiers VALUES(?,?,?)
                    ON CONFLICT(asset,field) DO UPDATE SET value=excluded.value''',(asset_id,field,value))
    return {'saved':True, 'asset_id':asset_id} if action=='asset-add' else {'saved':True}

def snapshot(db):
    result={}
    for key,table,columns,order in (
        ('assets','investment_assets','id,name,kind,active,revision','name'),
        ('portfolios','investment_portfolios','account,bank,name,revision','account'),
        ('positions','investment_positions','account,asset,day,quantity','day DESC,account,asset'),
        ('quotes','investment_quotes','asset,day,price,source','day DESC,asset'),
        ('events','investment_events','id,account,asset,day,description','day DESC,id DESC')):
        found=db.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?',('table',table)).fetchone()
        if not found:
            result[key]=[]
            continue
        source = '(SELECT * FROM investment_assets ORDER BY active DESC,name,id LIMIT 1000)' if key=='assets' else table
        result[key]=[dict(zip(columns.split(','),row)) for row in db.execute(f'SELECT {columns} FROM {source} ORDER BY {order} LIMIT 1000')]
    from investment_position_edit import attach_values
    attach_values(db,result)
    from investment_corporate_events import rows as corporate_rows
    result['corporate_events']=corporate_rows(db)
    from investment_event_receipts import attached
    note_files=attached(db,'note')
    for event in result['events']:
        event['attachment']=note_files.get(event.get('id'))
    portfolios=result['portfolios']
    assets=result['assets']
    for asset in assets:
        asset['name'] = asset_display_name(asset['kind'],asset['name'])
        asset['kind'] = asset_class_label(asset['kind'])
    from investment_nicknames import attach as attach_nicknames
    attach_nicknames(db,assets)
    result['portfolio_count']=len(portfolios) if len(portfolios)<1000 else db.execute(
        'SELECT count(*) FROM investment_portfolios').fetchone()[0]
    result['active_asset_count']=sum(bool(a['active']) for a in assets) if len(assets)<1000 else db.execute(
        'SELECT count(*) FROM investment_assets WHERE active=1').fetchone()[0]
    known_ids = {a['id'] for a in assets}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_asset_identifiers'").fetchone():
        visible = {a['id']:a for a in assets}
        for asset,field,value in db.execute('''SELECT asset,field,value FROM investment_asset_identifiers
            WHERE asset IN (SELECT value FROM json_each(?))''', (json.dumps(sorted(known_ids)),)):
            if asset in visible:
                visible[asset][field]=value
    if known_ids and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_fixed_titles'").fetchone():
        visible = {a['id']:a for a in assets}
        for asset,terms in db.execute("SELECT asset,terms FROM investment_fixed_titles WHERE asset IN (SELECT value FROM json_each(?))", (json.dumps(sorted(known_ids)),)):
            fixed=json.loads(terms)
            visible[asset]['fixed_terms']={key:fixed[key] for key in ('issuer','code','expiry','rate','rate_type','cnpj','title') if key in fixed}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_fixed_title_changes'").fetchone():
            for asset,day,before,after in db.execute("SELECT asset,changed_on,before_name,after_name FROM investment_fixed_title_changes WHERE asset IN (SELECT value FROM json_each(?)) ORDER BY id DESC", (json.dumps(sorted(known_ids)),)):
                visible[asset].setdefault('terms_history',[]).append({'day':day,'before':before,'after':after})
    other_ids = sorted({r['asset'] for key in ('positions','quotes','events','corporate_events') for r in result[key]} - known_ids)
    extra = {}
    for start in range(0, len(other_ids), 250):
        batch = other_ids[start:start+250]
        marks = ','.join('?' for _ in batch)
        for ident,kind,name in db.execute(f'SELECT id,kind,name FROM investment_assets WHERE id IN ({marks})',batch):
            extra[ident] = asset_display_name(kind,name)
    result['historical_asset_names'] = extra
    from asset_merge import history, dismissed
    result['asset_merges'] = history(db)
    result['asset_not_duplicates'] = dismissed(db)
    return result


def current_cash_account(db, account_id):
    valid = db.execute("SELECT name FROM accounts WHERE id=? AND active=1 AND account_type IN ('checking','brokerage','investment')",
                       (account_id,)).fetchone()
    if not valid:
        raise ValueError('A conta selecionada está indisponível. Abra novamente a operação em conta.')
    bank = None
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_portfolios'").fetchone():
        bank = db.execute('''SELECT b.id,b.name FROM investment_portfolios p JOIN accounts b ON b.id=p.bank
                             WHERE p.account=? AND b.active=1 AND b.account_type='checking' ''',(account_id,)).fetchone()
    return dict(account_id=account_id, name=valid[0], bank_id=bank[0] if bank else None,
                bank_name=bank[1] if bank else None)

def title_position(db, v):
    """08/12/2026: posição inicial de título privado (CRA, CDB...) com condições, por valor e sem lançamento no Extrato."""
    from fixed_income_application import RATES, fixed_asset, read_terms
    product = asset_class_label(v['product']) if isinstance(v['product'], str) else ''
    if product != 'CDB' and product not in PRIVATE_TITLES:
        raise FinanceValidationError('Escolha a classe do título.', field='product')
    if v['rate_type'] not in RATES:
        raise FinanceValidationError('Escolha o indexador.', field='rate_type')
    value = decimal(v['value'], 'Valor da posição', field='price')
    if Decimal(value) <= 0:
        raise FinanceValidationError('Informe o valor da posição na data.', field='value')
    applied = v['applied'].strip() if isinstance(v['applied'], str) else None
    if applied is None:
        raise FinanceValidationError('Confira o valor aplicado.', field='applied')
    terms = dict(kind='cdb' if product == 'CDB' else 'private', expiry=v['expiry'], issuer=v['issuer'], cnpj=v['cnpj'],
                 rate_type=v['rate_type'], rate=v['rate'], code=v['code'])
    if product != 'CDB':
        terms['product'] = product
    asset = fixed_asset(db, read_terms({'fixed_terms': terms, 'settlement_day': v['day']}), create=True)
    position = dict(account=v['account'], asset=str(asset), day=v['day'], quantity='1')
    if applied:
        position['average_price'] = applied
    save(db, 'position-add', position)
    if db.execute('SELECT 1 FROM investment_quotes WHERE asset=? AND day=?', (asset, v['day'])).fetchone():
        db.execute('UPDATE investment_quotes SET price=?,source=? WHERE asset=? AND day=?', (value, 'Posição informada pelo usuário', asset, v['day']))
    else:
        save(db, 'quote-add', dict(asset=str(asset), day=v['day'], price=value, source='Posição informada pelo usuário'))
    return {'saved': True, 'asset_id': asset}
