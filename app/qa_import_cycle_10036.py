from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from base64 import b64decode, b64encode
import csv
from io import BytesIO
import json
import os
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

import serve_beta_guests as service
from beta_identity import AccessDenied, BetaIdentity
from beta_invites import BetaInvites
from beta_password_reset import BetaPasswordReset
from beta_registration import BetaRegistration, RegistrationUnavailable
from beta_writes import BoundAccounts
from contacts import Contacts
from key_envelopes import KeyEnvelopes
from payment_methods import PaymentMethods

with TemporaryDirectory() as folder:
    root = Path(folder).resolve()
    state = root / 'state'
    state.mkdir()
    (root / 'beta-convidados.keys').write_bytes(token_bytes(64))
    os.environ.update(STATE_DIRECTORY=str(state), CREDENTIALS_DIRECTORY=str(root))
    service.STATE_ROOT = state
    app = service.create_app()
    _, store, key, wrapping_key = service.startup()
    now = [time.time()]
    identity = BetaIdentity(store, state / 'identity.sqlite3', lambda: key, lambda: now[0])
    invites = BetaInvites(identity)
    notice = BetaRegistration.NOTICE_VERSION
    password = 'InicialQA2537!'
    credentials = {'email': 'convite-http@example.invalid', 'password': password}

    def request(path, expected, data=None, cookie='', query=''):
        body = json.dumps(data).encode() if data is not None else b''
        env = {'HTTP_HOST': 'terakron.com.br', 'HTTP_ORIGIN': 'https://terakron.com.br',
               'HTTP_COOKIE': cookie, 'wsgi.url_scheme': 'https', 'PATH_INFO': path,
               'REQUEST_METHOD': 'POST' if data is not None else 'GET', 'CONTENT_LENGTH': str(len(body)),
               'CONTENT_TYPE': 'application/json', 'QUERY_STRING': query, 'wsgi.input': BytesIO(body)}
        response = []
        payload = b''.join(app(env, lambda status, headers: response.append((int(status[:3]), dict(headers)))))
        assert response[0][0] == expected, (path, response[0][0], payload)
        return payload, response[0][1]

    assert b'id="invite"' in request('/entrar', 200)[0]  # 1.0088 r30: sem sessão, / serve a abertura
    assert 'Dinheiro organizado'.encode() in request('/', 200)[0]
    request('/api/beta/register', 400, dict(credentials, accepted_notice=notice))
    token = invites.issue(credentials['email'])
    request('/api/beta/register', 409, dict(credentials, accepted_notice=notice, invite=token))
    app.api.registration.register(**credentials,accepted_notice=notice,invite=token)
    request('/api/beta/register', 409, dict(credentials, accepted_notice=notice, invite=token))
    recovery = BetaPasswordReset(identity)
    recovery_code = recovery.issue(credentials['email'])
    grant = json.loads(request('/api/beta/recovery-code', 200,
        dict(email=credentials['email'], code=recovery_code))[0])['grant']
    request('/api/beta/recovery-code', 403, dict(email=credentials['email'], code=recovery_code))
    request('/api/beta/recovery-password', 400, dict(email=credentials['email'], grant=grant, password='12345'))
    request('/api/beta/recovery-password', 200, dict(email=credentials['email'], grant=grant, password='RedefinidaQA734!'))
    request('/api/beta/recovery-password', 403, dict(email=credentials['email'], grant=grant, password='RedefinidaQA734!'))
    request('/api/beta/login', 401, credentials)
    credentials['password'] = 'RedefinidaQA734!'
    payload, headers = request('/api/beta/login', 200, credentials)
    cookie = headers['Set-Cookie'].split(';')[0]
    workspace = json.loads(payload)['workspace']
    own='/api/workspaces/'+workspace
    bank=json.loads(request(own+'/accounts',201,dict(request_key='bank-cycle-10036',name='Banco QA',amount='100',initial_day='2026-01-01',account_type='unclassified'),cookie)[0])['id']
    card=dict(request_key='card-cycle-10036',name='Cartão QA',limit='1000',opening_due='',initial_balance='0',initial_day='2025-11-01',payment_account_id=bank,closing_day=10,due_day=20,closing_policy='next')
    quote=json.loads(request(own+'/card-preview',200,card,cookie)[0]);cid=json.loads(request(own+'/cards',201,dict(card,expected_signature=quote['signature']),cookie)[0])['card_id']
    def preview(text,source='cycle-10036',**extra):
        data=dict(filename='fixture.csv',content=b64encode(text.encode()).decode(),source=source,**extra)
        return json.loads(request(own+'/imports/preview',200,data,cookie)[0]),data
    header='data;tipo;descricao;valor;conta;estado;registro;id_externo\n'
    text=header+'05/12/2025;despesa;Compra antes do banco;19.70;Cartão QA;confirmado;realizado;qa-cycle-card\n'
    quote,data=preview(text);assert not quote['rows'][0]['errors'],quote
    saved=json.loads(request(own+'/imports/commit',201,dict(preview_id=quote['preview_id'],lines=[2],allow_duplicates=False),cookie)[0])
    assert saved['count']==1
    quote,_=preview(text);assert quote['rows'][0]['errors'] and any('ID externo' in d for d in quote['rows'][0]['duplicates']),quote
    # Different description and source: same date/value/card must remain a possible repeat.
    quote,_=preview(header+'05/12/2025;despesa;Texto diferente;19.70;Cartão QA;confirmado;realizado;\n',source='other-source')
    assert not quote['rows'][0]['errors'] and quote['rows'][0]['duplicates'],quote
    request(own+'/imports/commit',400,dict(preview_id=quote['preview_id'],lines=[2],allow_duplicates=False),cookie)
    quote,_=preview(header+'06/12/2025;despesa;Compra antes do banco;19.70;Cartão QA;confirmado;realizado;\n',source='other-day')
    assert not quote['rows'][0]['duplicates'] and not quote['rows'][0]['errors'],quote
    # Bank posting before its own opening remains invalid, then a genuine catalog edit clears it.
    bank_text=header+'05/12/2025;despesa;Banco antes da abertura;2.00;Banco QA;confirmado;realizado;\n'
    quote,bank_payload=preview(bank_text);assert quote['rows'][0]['errors'],quote
    from beta_writes import BetaWrites
    stamp=BetaWrites.account_stamp(bank,'Banco QA',10000,'2026-01-01','unclassified')
    request(own+'/account-edit',200,dict(request_key='bank-date-cycle-10036',account_id=bank,name='Banco QA',amount='100',initial_day='2025-11-01',account_type='unclassified',expected_account=stamp),cookie)
    updated=json.loads(request(own+'/imports/preview',200,dict(bank_payload,previous_preview=quote['preview_id']),cookie)[0]);assert not updated['rows'][0]['errors'],updated
    quote,_=preview(header+'05/12/2025;despesa;Primeiro;2.00;Banco QA;confirmado;realizado;\n05/12/2025;despesa;Segundo texto;2.00;Banco QA;confirmado;realizado;\n',source='same-file')
    assert not quote['rows'][0]['duplicates'] and quote['rows'][1]['duplicates'],quote
    # A manual posting is compared even when the file uses a different description.
    request(own+'/movements',201,dict(request_key='manual-duplicate-10036',account_id=bank,kind='expense',description='Registro manual',amount='2.00',day='2025-12-05'),cookie)
    manual,_=preview(bank_text.replace('Banco antes da abertura','Outro texto'))
    assert manual['rows'][0]['duplicates'] and not manual['rows'][0]['errors'],manual
    different,_=preview(bank_text.replace('despesa','receita'))
    assert not different['rows'][0]['duplicates'],different
    other=json.loads(request(own+'/accounts',201,dict(request_key='other-bank-cycle-10036',name='Outro banco QA',amount='0',initial_day='2025-11-01',account_type='unclassified'),cookie)[0])['id']
    different,_=preview(bank_text.replace('Banco QA','Outro banco QA'))
    assert not different['rows'][0]['duplicates'],different
    # A concurrent insertion after preview must be detected at commit.
    concurrent_text=header+'08/12/2025;despesa;Concurrente;1.00;Banco QA;confirmado;realizado;\n'
    first,_=preview(concurrent_text,source='race-first');second,_=preview(concurrent_text.replace('Concurrente','Outro texto'),source='race-second')
    request(own+'/imports/commit',201,dict(preview_id=first['preview_id'],lines=[2],allow_duplicates=False),cookie)
    request(own+'/imports/commit',400,dict(preview_id=second['preview_id'],lines=[2],allow_duplicates=False),cookie)
    exported,headers=request(own+f'/card-export/{cid}',200,cookie=cookie,query='format=csv')
    assert headers['Content-Type'].startswith('text/csv') and exported.startswith(b'\xef\xbb\xbf')
    assert '19,70' in exported.decode('utf-8-sig')
    excel,_=request(own+f'/card-export/{cid}',200,cookie=cookie);assert excel.startswith(b'PK')
    request(own+f'/card-export/{cid}',400,cookie=cookie,query='format=pdf')
    request(own+f'/card-export/{cid}',401,query='format=csv')
    balances=json.loads(request(own+'/accounts',200,cookie=cookie)[0]);assert next(a for a in balances if a['id']==bank)['cents']==9700
    statement_route=own+f'/card-statement/{cid}'
    sort='month=2026-01&order=chronological'
    pending,_=preview(header+'03/01/2026;despesa;Débito de estorno QA;49.28;Cartão QA;confirmado;realizado;qa-repair-10037\n',
                      source='repair-fixture-10037',default_invoice_month='2026-01')
    repair_record=json.loads(request(own+'/imports/commit',201,dict(preview_id=pending['preview_id'],
        lines=[2],allow_duplicates=False),cookie)[0])['records'][0]
    baseline=json.loads(request(statement_route,200,cookie=cookie,query=sort)[0])
    assert baseline['grouped'] is False
    refund=dict(request_key='direct-credit-http-10037',card_id=cid,day='2026-01-06',invoice_due='2026-01-20',
                amount='49.28',description='Crédito avulso QA')
    quote=json.loads(request(own+'/card-invoice-refund-preview',200,refund,cookie)[0])
    assert quote['projected_cents']==quote['previous_cents']-4928
    refund['expected_signature']=quote['signature']
    route=own+'/card-invoice-refund'
    assert request(route,201,refund,cookie)[0]==request(route,201,refund,cookie)[0]
    after=json.loads(request(statement_route,200,cookie=cookie,query=sort)[0])
    assert after['summary']['remaining_cents']==baseline['summary']['remaining_cents']-4928
    assert any(row['kind']=='invoice_refund' and row['cents']==4928 for row in after['rows'])
    purchases=[row for row in after['rows'] if row['kind']=='purchase']
    items=[dict(id=row['purchase_id'],revision=row['revision']) for row in purchases[:1]]
    assert items
    request(own+'/card-bulk-conference',201,dict(request_key='bulk-card-http-10037',items=items,
            reconciled=True,day='2026-01-10'),cookie)
    repair=dict(purchase_id=repair_record['id'],request_key='repair-http-10037')
    quote=json.loads(request(own+'/card-invoice-refund-repair-preview',200,repair,cookie)[0])
    assert quote['previous_cents']-quote['projected_cents']==9856
    repair['expected_signature']=quote['signature']
    request(own+'/card-invoice-refund-repair',201,repair,cookie)
    csv,_=request(own+f'/card-export/{cid}',200,cookie=cookie,query='layout=spreadsheet&format=csv')
    assert 'Venc. Fatura;Valor previsto;Valor efetivo' in csv.decode('utf-8-sig') and 'Cartão QA' in csv.decode('utf-8-sig')
    csv,_=request(own+'/export/2025-12',200,cookie=cookie,query='layout=spreadsheet')
    assert 'Conta;Conta transferência' in csv.decode('utf-8-sig') and 'Banco QA' in csv.decode('utf-8-sig')
    statement=json.loads(request(own+'/statement/2025-12',200,cookie=cookie)[0])
    candidates=[row for row in statement['rows'] if row.get('entry_id') and row['state']=='Confirmado' and not row['is_transfer']]
    assert candidates
    selected=candidates[0]
    item=dict(id=selected['entry_id'],revision=selected['revision'])
    invalid=dict(id=999999,revision=0)
    request(own+'/ledger-bulk-conference',400,dict(request_key='rollback-ledger-http-10037',
        items=[item,invalid],reconciled=True,day='2026-01-10'),cookie)
    request(own+'/ledger-bulk-conference',201,dict(request_key='bulk-ledger-http-10037',
        items=[item],reconciled=True,day='2026-01-10'),cookie)
    statement=json.loads(request(own+'/statement/2025-12',200,cookie=cookie)[0])
    reconciled=next(row for row in statement['rows'] if row.get('bulk_entry_id')==item['id'])
    assert reconciled['state']=='Conciliado'
    request(own+'/ledger-bulk-conference',201,dict(request_key='undo-ledger-http-10037',
        items=[dict(item,revision=reconciled['revision'])],reconciled=False,day='2026-01-10'),cookie)
    def make_category(key,name,parent=None):
        data=dict(request_key=key,name=name,kind='expense',parent_id=parent)
        return json.loads(request(own+'/categories',201,data,cookie)[0])['id']
    root_category=make_category('new-root-10038','Grupo QA')
    child_category=make_category('new-child-10038','Filha QA',root_category)
    other_category=make_category('new-other-10038','Outro grupo QA')
    request(own+'/category-archive',200,dict(request_key='archive-root-10038',category_id=root_category,archived=True),cookie)
    request(own+'/category-edit',200,dict(request_key='rename-root-10038',category_id=root_category,name='Grupo QA renomeado'),cookie)
    request(own+'/category-edit',200,dict(request_key='rename-child-10038',category_id=child_category,
        name='Filha QA renomeada',parent_id=root_category),cookie)
    request(own+'/category-edit',400,dict(request_key='move-under-archived-10038',category_id=other_category,
        name='Outro grupo QA',parent_id=root_category),cookie)
    categories={row['id']:row for row in json.loads(request(own+'/categories',200,cookie=cookie)[0])}
    assert categories[child_category]['label']=='Grupo QA renomeado / Filha QA renomeada'
    assert categories[child_category]['parent_id']==root_category and categories[child_category]['unavailable']
    assert categories[other_category]['parent_id'] is None
    request(own+'/category-archive',200,dict(request_key='restore-root-10038',category_id=root_category,archived=False),cookie)
    request(own+'/category-archive',200,dict(request_key='archive-child-10038',category_id=child_category,archived=True),cookie)
    request(own+'/category-archive',200,dict(request_key='restore-child-10038',category_id=child_category,archived=False),cookie)
    custom=json.loads(request(own+'/account-types',201,dict(request_key='create-type-10038',name='Tipo QA temporário'),cookie)[0])['id']
    request(own+'/account-type-edit',200,dict(request_key='rename-type-10038',type_id=custom,name='Tipo QA renomeado'),cookie)
    migration=dict(request_key='migrate-type-10038',type_id=custom,target_type_id='unclassified')
    archive=dict(request_key='archive-custom-type',type_id=custom,archived=True)
    archived=request(own+'/account-type-archive',200,archive,cookie)[0]
    assert json.loads(archived)['archived'] and request(own+'/account-type-archive',200,archive,cookie)[0]==archived
    types=json.loads(request(own+'/account-types',200,cookie=cookie)[0])
    assert next(row for row in types if row['id']==custom)['archived']
    request(own+'/accounts',400,dict(request_key='account-with-archived-type',name='Teste',amount='0.00',
        initial_day='2025-11-01',account_type=custom),cookie)
    request(own+'/account-type-archive',400,dict(archive,request_key='archive-default-type',type_id='checking'),cookie)
    restored=request(own+'/account-type-archive',200,dict(archive,request_key='restore-custom-type',archived=False),cookie)[0]
    assert json.loads(restored)['archived'] is False
    preliminary=json.loads(request(own+'/account-type-migrate-preview',200,migration,cookie)[0])
    assert preliminary['count']==0 and preliminary['source_name']=='Tipo QA renomeado'
    disposable=json.loads(request(own+'/accounts',201,dict(request_key='account-migrate-10038',name='Conta migração QA',
        amount='73.21',initial_day='2025-11-01',account_type=custom),cookie)[0])['id']
    request(own+'/account-type-migrate',400,dict(migration,expected_signature=preliminary['signature']),cookie)
    request(own+'/account-type-archive',400,dict(archive,request_key='archive-linked-type'),cookie)
    request(own+'/account-type-migrate-preview',400,dict(migration,type_id='checking'),cookie)
    request(own+'/account-type-migrate-preview',400,dict(migration,target_type_id=custom),cookie)
    before=next(a for a in json.loads(request(own+'/accounts',200,cookie=cookie)[0]) if a['id']==disposable)
    assert before['account_type']==custom
    quote=json.loads(request(own+'/account-type-migrate-preview',200,migration,cookie)[0])
    assert quote['count']==1
    command=dict(migration,expected_signature=quote['signature'])
    first=request(own+'/account-type-migrate',201,command,cookie)[0]
    assert json.loads(first)['count']==1 and request(own+'/account-type-migrate',201,command,cookie)[0]==first
    after=next(a for a in json.loads(request(own+'/accounts',200,cookie=cookie)[0]) if a['id']==disposable)
    assert after.pop('account_stamp')!=before.pop('account_stamp')
    assert after==dict(before,account_type='unclassified'),(before,after)
    assert not any(t['id']==custom for t in json.loads(request(own+'/account-types',200,cookie=cookie)[0]))
    request(own+'/movements',201,dict(request_key='old-description-10039',account_id=bank,
        category_id=child_category,kind='expense',description='Café histórico QA',amount='1.00',day='2025-12-18',remember_template=True),cookie)
    search=json.loads(request(own+'/movement-search',200,cookie=cookie,query='scope=realized&q=CAFE%20HISTORICO%20QA')[0])
    assert len(search['rows'])==1 and search['rows'][0]['day']=='2025-12-18' and search['rows'][0]['category_id']==child_category
    removal=dict(request_key='category-inspect-10039',category_id=child_category,target_category_id=other_category)
    preview=json.loads(request(own+'/category-removal-preview',200,removal,cookie)[0])
    assert preview['source']=='Filha QA renomeada' and preview['counts']['Lançamentos realizados e excluídos']==1
    assert preview['counts']['Modelos de lançamento']==1
    assert preview['children']==[]
    request(own+'/category-removal-preview',400,dict(removal,category_id=root_category,target_category_id=child_category),cookie)
    parent=json.loads(request(own+'/category-removal-preview',200,dict(removal,category_id=root_category),cookie)[0])
    assert parent['children']==[dict(id=child_category,name='Filha QA renomeada',entries=1)]
    assert json.loads(request(own+'/movement-search',200,cookie=cookie,query='scope=realized&q=CAFE%20HISTORICO%20QA')[0])==search
    from beta_writes import BoundAccounts
    session=cookie.split('=',1)[1]
    with app.api.writes.finance.bound(session,workspace,write=True) as (db,context):
        bound=BoundAccounts(db,context.user_id,'qa-conferencia',writable=True)
        mid=search['rows'][0]['id']
        entry=bound.entry_lifecycle.adopt(movement_id=mid)
        db.execute("UPDATE lifecycle_entries SET state=3,reconciled_day='2025-12-19' WHERE id=?",(entry['id'],))
        before=db.execute('SELECT state,reconciled_day,cents,realized_day FROM lifecycle_entries WHERE id=?',(entry['id'],)).fetchone()
        member=db.execute('SELECT id FROM card_members WHERE card_id=? ORDER BY id',(cid,)).fetchone()[0]
        guards=db.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' ORDER BY name").fetchall()
    def january_expenses():
        report=json.loads(request(own+'/wealth-history',200,cookie=cookie,query='start_month=2026-01&month=2026-01')[0])
        return report['rows'][0]['expense']
    expenses_before=january_expenses()
    purchase=dict(request_key='purchase-category-10039',card_id=cid,member_id=member,description='Compra com crédito QA',
                 purchased='2026-01-02',amount='12.00',installments=1,realize=True,category_id=child_category)
    quoted=json.loads(request(own+'/card-purchase-preview',200,purchase,cookie)[0])
    pid=json.loads(request(own+'/card-purchases',201,dict(purchase,expected_signature=quoted['signature']),cookie)[0])['purchase_id']
    credit=dict(request_key='credit-category-10039',purchase_id=pid,invoice_due='2026-01-20',
                day='2026-01-03',amount='2.00',reason='Devolução QA')
    credit_quote=json.loads(request(own+'/card-refund-preview',200,credit,cookie)[0])
    rid=json.loads(request(own+'/card-refunds',201,dict(credit,expected_signature=credit_quote['signature']),cookie)[0])['reversal_id']
    assert january_expenses()==expenses_before+1000, 'Compra e estorno devem compor somente a despesa líquida.'
    fixed=dict(request_key='fixed-category-10039',card_id=cid,member_id=member,description='Série com categoria QA',
               purchased='2026-01-31',amount='7.25',frequency='month',interval=1,realize=False,category_id=child_category)
    fixed_quote=json.loads(request(own+'/card-fixed-preview',200,fixed,cookie)[0])
    sid=json.loads(request(own+'/card-fixed',201,dict(fixed,expected_signature=fixed_quote['signature']),cookie)[0])['series_id']
    request(own+'/category-removal',400,dict(removal,expected_signature=preview['signature']),cookie)
    preview=json.loads(request(own+'/category-removal-preview',200,removal,cookie)[0])
    assert preview['counts']['Estornos vinculados']==1 and preview['counts']['Séries fixas de cartão']==1
    saved=json.loads(request(own+'/category-removal',201,dict(removal,expected_signature=preview['signature']),cookie)[0])
    assert saved['target']=='Outro grupo QA'
    with app.api.writes.finance.bound(session,workspace) as (db,context):
        after=db.execute('SELECT state,reconciled_day,cents,realized_day FROM lifecycle_entries WHERE id=?',(entry['id'],)).fetchone()
        assert after==before,(before,after)
        assert db.execute('SELECT category_id FROM movements WHERE id=?',(mid,)).fetchone()==(other_category,)
        assert db.execute('SELECT category_id FROM lifecycle_entries WHERE id=?',(entry['id'],)).fetchone()==(other_category,)
        assert db.execute('SELECT category_id,cents FROM reversals WHERE id=?',(rid,)).fetchone()==(other_category,200)
        assert db.execute("SELECT json_extract(template,'$.category_id') FROM card_fixed_series WHERE id=?",(sid,)).fetchone()==(other_category,)
        assert db.execute("SELECT json_extract(payload,'$.category_id') FROM entry_templates WHERE description='Café histórico QA'").fetchone()==(other_category,)
        assert not db.execute('SELECT 1 FROM categories WHERE id=?',(child_category,)).fetchone()
        assert db.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' ORDER BY name").fetchall()==guards
    another=make_category('child-preserved-10039','Filha preservada QA',root_category)
    request(own+'/movements',201,dict(request_key='parent-template-10039',account_id=bank,
        category_id=root_category,kind='expense',description='Modelo do grupo QA',amount='1.00',day='2025-12-18',remember_template=True),cookie)
    budget_conflict=make_category('budget-conflict-10039','Grupo com orçamento QA')
    for index,category in enumerate((root_category,budget_conflict)):
        request(own+'/budget',200,dict(request_key=f'budget-conflict-10039-{index}',month='2026-01',
            category_id=category,amount='50'),cookie)
    request(own+'/category-removal-preview',400,dict(removal,category_id=root_category,target_category_id=budget_conflict),cookie)
    stale=dict(removal,request_key='stale-removal-10039',category_id=root_category,expected_signature=parent['signature'])
    request(own+'/category-removal',400,stale,cookie)
    root_request=dict(removal,request_key='root-removal-10039',category_id=root_category)
    fresh=json.loads(request(own+'/category-removal-preview',200,root_request,cookie)[0])
    assert fresh['counts']['Linhas de orçamento']==1
    assert fresh['counts']['Modelos de lançamento']==1
    with app.api.writes.finance.bound(session,workspace,write=True) as (db,context):
        db.execute(f"""CREATE TRIGGER qa_stop_category_delete BEFORE DELETE ON categories
            WHEN OLD.id={root_category} BEGIN SELECT RAISE(ABORT,'Falha simulada após mover vínculos.'); END""")
    request(own+'/category-removal',400,dict(root_request,expected_signature=fresh['signature']),cookie)
    with app.api.writes.finance.bound(session,workspace,write=True) as (db,context):
        assert db.execute('SELECT parent_id FROM categories WHERE id=?',(another,)).fetchone()==(root_category,)
        assert db.execute("SELECT cents FROM budgets WHERE month='2026-01' AND category_id=?",(root_category,)).fetchone()==(5000,)
        assert not db.execute('SELECT 1 FROM category_merges WHERE source_id=?',(root_category,)).fetchone()
        assert db.execute("SELECT json_extract(payload,'$.category_id') FROM entry_templates WHERE description='Modelo do grupo QA'").fetchone()==(root_category,)
        db.execute('DROP TRIGGER qa_stop_category_delete')
    request(own+'/category-removal',201,dict(root_request,expected_signature=fresh['signature']),cookie)
    categories={row['id']:row for row in json.loads(request(own+'/categories',200,cookie=cookie)[0])}
    assert root_category not in categories and categories[another]['parent_id']==other_category
    with app.api.writes.finance.bound(session,workspace) as (db,context):
        assert db.execute("SELECT cents FROM budgets WHERE month='2026-01' AND category_id=?",(other_category,)).fetchone()==(5000,)
        assert db.execute("SELECT json_extract(payload,'$.category_id') FROM entry_templates WHERE description='Modelo do grupo QA'").fetchone()==(other_category,)
    print('APROVADO: exclusão de categoria e subcategoria transfere modelos, com rollback da alteração.')
    root = make_category('unicode-root-qa','Água QA')
    other_root = make_category('unicode-other-root-qa','Energia QA')
    child = make_category('unicode-child-qa','Pé QA',root)
    other_child = make_category('unicode-other-child-qa','Transporte QA',root)
    for key,name,parent in [('unicode-duplicate-root-qa','água qa',None),
                            ('unicode-duplicate-child-qa','Pe\u0301 QA',root)]:
        response,_ = request(own+'/categories',400,dict(request_key=key,name=name,kind='expense',parent_id=parent),cookie)
        assert json.loads(response)['field']=='name',response
    for key,identity,name in [('unicode-rename-root-qa',other_root,'água qa'),
                              ('unicode-rename-child-qa',other_child,'PE\u0301 QA')]:
        response,_ = request(own+'/category-edit',400,dict(request_key=key,category_id=identity,name=name),cookie)
        assert json.loads(response)['field']=='name',response
    make_category('unicode-child-other-branch-qa','Pé QA',other_root)
    request(own+'/category-edit',200,dict(request_key='unicode-case-same-entry-qa',category_id=child,name='PÉ QA'),cookie)
    records={row['id']:row for row in json.loads(request(own+'/categories',200,cookie=cookie)[0])}
    assert records[other_root]['name']=='Energia QA' and records[other_child]['name']=='Transporte QA'
    print('APROVADO: criação e renomeação de categoria e subcategoria recusam duplicatas Unicode no mesmo ramo.')
    for index, (route, edit_route, id_field, options) in enumerate((
        ('contacts','contact-edit','contact_id',{}),
        ('payment-methods','payment-method-edit','method_id',{'kinds':['expense']}),
        ('account-types','account-type-edit','type_id',{}),
    )):
        label = f'Éxito {index} QA'
        equivalent = f'E\u0301XITO {index} QA'
        create = dict(options,request_key=f'unicode-create-{index}',name=label)
        original_id = json.loads(request(own+'/'+route,201,create,cookie)[0])['id']
        other_catalog_id = json.loads(request(own+'/'+route,201,dict(create,request_key=f'unicode-other-{index}',name=f'Diferente {index} QA'),cookie)[0])['id']
        response,_ = request(own+'/'+route,400,dict(create,request_key=f'unicode-duplicate-{index}',name=equivalent),cookie)
        assert json.loads(response)['field']=='name',response
        response,_ = request(own+'/'+edit_route,400,dict(options,request_key=f'unicode-rename-{index}',name=equivalent,**{id_field:other_catalog_id}),cookie)
        assert json.loads(response)['field']=='name',response
        catalog={row['id']:row for row in json.loads(request(own+'/'+route,200,cookie=cookie)[0])}
        assert catalog[original_id]['name']==label and catalog[other_catalog_id]['name']==f'Diferente {index} QA'
        if route=='payment-methods':
            assert catalog[other_catalog_id]['kinds']==['expense']
        print(f'APROVADO: criação e edição de {route} recusam nomes Unicode equivalentes sem alterar o cadastro.')
    assert tuple((state/'workspaces'/workspace/'category-backups').glob('antes-*.sqlite3'))
    request(own+'/movements',201,dict(request_key='transfer-roundtrip-10038',account_id=bank,
        destination_id=other,kind='transfer',description='Transferência QA',amount='2.00',day='2025-12-12'),cookie)
    for format in ('csv','xlsx'):
        route='excel' if format=='xlsx' else 'export'
        content,_=request(own+f'/{route}/2025-12',200,cookie=cookie,query='layout=spreadsheet')
        encoded=json.loads(content)['content'] if format=='xlsx' else b64encode(content).decode()
        reply,_=request(own+'/imports/preview',200,dict(filename='extrato.'+format,
            source='roundtrip-extrato-'+format,content=encoded),cookie)
        roundtrip=json.loads(reply)['rows']
        assert roundtrip and all(not row['errors'] for row in roundtrip),roundtrip
        transfers=[row for row in roundtrip if row['kind']=='transfer']
        assert len(transfers)==1 and transfers[0]['account']=='Banco QA' and transfers[0]['destination']=='Outro banco QA',transfers
        assert transfers[0]['duplicates'],transfers
    print('APROVADO: ID externo bloqueado e listado,duplicata sem descrição entre fontes/interna,distinção por data,compra independente do pagador,abertura bancária validada e atualização de cadastro revalidada,saldo preservado. HTTP/SQLCipher fictício.')
