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
    # Fixture legada confiável para manter cobertura financeira/sessão. Novo cadastroHTTP tem suíte própria.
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
    own = '/api/workspaces/' + workspace
    path = own + '/accounts'
    assert json.loads(request(path, 200, cookie=cookie)[0]) == []

    second = dict(credentials, email='outro-http@example.invalid')
    app.api.registration.register(**second,accepted_notice=notice,invite=invites.issue(second['email']))
    payload, headers = request('/api/beta/login', 200, second)
    other = '/api/workspaces/' + json.loads(payload)['workspace']
    second_cookie = headers['Set-Cookie'].split(';')[0]
    folder = state / 'workspaces' / workspace
    envelope = (folder / 'finance.envelope').read_bytes()
    finance_key = KeyEnvelopes({'convidados-local': wrapping_key}).open(envelope, workspace, 'finance')
    with closing(store.connect(folder / 'financeiro.sqlite3', finance_key)) as db:
        db.execute('BEGIN IMMEDIATE')
        accounts = BoundAccounts(db, 1, 'qa-catalogs')
        accounts.account_types.save({'name': 'Tipo privativo QA'})
        accounts.create_category({'name': 'Categoria de teste QA', 'kind': 'expense'})
        Contacts(accounts).create({'name': 'Contato privativo QA'})
        PaymentMethods(accounts).create({'name': 'Meio privativo QA', 'kinds': ['expense']})
        db.commit()

    for resource, expected_name in {'account-types': 'Tipo privativo QA', 'categories': 'Categoria de teste QA',
                                    'contacts': 'Contato privativo QA', 'payment-methods': 'Meio privativo QA'}.items():
        own_url, other_url = own + '/' + resource, other + '/' + resource
        own_names = {row['name'] for row in json.loads(request(own_url, 200, cookie=cookie)[0])}
        assert expected_name in own_names, (resource, own_names)
        assert expected_name not in {row['name'] for row in json.loads(request(other_url, 200, cookie=second_cookie)[0])}
        request(own_url, 401, cookie=second_cookie)
        request(other_url, 401, cookie=cookie)
        request(own_url, 400, cookie=cookie, query='workspace=outro')
    print('APROVADO: quatro cadastros de consulta com isolamento entre dois usuarios')

    created_type, _ = request(own + '/account-types', 201,
        {'request_key':'tipo-conta-criar-qa','name':'Conta digital QA'}, cookie)
    type_id = json.loads(created_type)['id']
    types = {row['id']:row for row in json.loads(request(own + '/account-types', 200, cookie=cookie)[0])}
    assert types[type_id]['name'] == 'Conta digital QA' and types[type_id]['editable']
    request(own + '/account-type-edit', 200,
        {'request_key':'tipo-conta-editar-qa','type_id':type_id,'name':'Conta digital revisada QA'}, cookie)
    types = {row['id']:row for row in json.loads(request(own + '/account-types', 200, cookie=cookie)[0])}
    other_types = json.loads(request(other + '/account-types', 200, cookie=second_cookie)[0])
    assert types[type_id]['name'] == 'Conta digital revisada QA'
    assert type_id not in {row['id'] for row in other_types}
    method_created, _ = request(own + '/payment-methods', 201,
        {'request_key':'meio-criar-qa','name':'Cartao e TED QA','kinds':['expense','transfer']}, cookie)
    methods = {row['name']:row for row in json.loads(request(own + '/payment-methods', 200, cookie=cookie)[0])}
    assert methods['Cartao e TED QA']['kinds'] == ['expense','transfer']
    method_id = methods['Cartao e TED QA']['id']
    request(own + '/payment-method-edit', 200,
        {'request_key':'meio-editar-qa','method_id':method_id,'name':'Cartao QA','kinds':['expense']}, cookie)
    methods = {row['id']:row for row in json.loads(request(own + '/payment-methods', 200, cookie=cookie)[0])}
    assert methods[method_id]['name'] == 'Cartao QA' and methods[method_id]['kinds'] == ['expense']
    assert 'Cartao QA' not in {row['name'] for row in json.loads(request(other + '/payment-methods', 200, cookie=second_cookie)[0])}
    print('APROVADO: tipos de lançamento do meio de pagamento persistem por workspace')

    request(path, 201, {'request_key': 'conta-resumo-qa', 'name': 'Conta ficticia QA',
                       'amount': '100', 'initial_day': '2026-01-01', 'account_type':type_id}, cookie)
    accounts_with_type = json.loads(request(own + '/accounts', 200, cookie=cookie)[0])
    assert next(row for row in accounts_with_type if row['name']=='Conta ficticia QA')['account_type'] == type_id
    print('APROVADO: tipo de conta criado, renomeado e atribuído sem mudar identidade')
    invalid_amount, _ = request(own + '/movements', 400,
        {'request_key':'precisao-invalida-qa', 'account_id':1, 'kind':'income',
         'description':'Precisao invalida QA', 'amount':'5505,148', 'day':'2026-01-03'}, cookie)
    assert 'duas casas decimais' in json.loads(invalid_amount)['error']
    invalid_account, _ = request(path, 400,
        {'request_key':'saldo-precisao-invalida-qa', 'name':'Conta invalida QA',
         'amount':'1,001', 'initial_day':'2026-01-01', 'account_type':'unclassified'}, cookie)
    assert 'duas casas decimais' in json.loads(invalid_account)['error']
    assert not any(row['name'] == 'Conta invalida QA' for row in json.loads(request(own + '/accounts', 200, cookie=cookie)[0]))
    print('APROVADO: tres casas decimais recusadas com mensagem clara, sem criar conta ou lancamento')
    request(own + '/movements', 201, {'request_key': 'despesa-resumo-qa', 'account_id': 1,
            'kind': 'expense', 'description': 'Despesa ficticia', 'amount': '9.87', 'day': '2026-01-03'}, cookie)
    request(own + '/planned', 201, {'request_key': 'previsao-resumo-qa', 'account_id': 1,
            'kind': 'expense', 'description': 'Previsao ficticia', 'amount': '12.34', 'expected_day': '2026-11-20'}, cookie)
    january = json.loads(request(own + '/statement/2026-01', 200, cookie=cookie)[0])
    assert january['summary'] == dict(previous=0, initial=10000, income=0, expense=987,
                                      transfer_in=0, transfer_out=0, final=9013)
    assert january['rows'][0]['balance'] == 9013
    november = json.loads(request(own + '/statement/2026-11', 200, cookie=cookie)[0])
    assert november['summary']['previous'] == november['summary']['final'] == 9013
    assert november['projection'] == {'net':-1234,'final':7779}
    assert november['summary']['expense'] == 0 and november['rows'][0]['state'] == 'Previsto'
    assert november['rows'][0].get('balance') is None
    request(own + '/statement/2026-11', 401, cookie=second_cookie)
    print('APROVADO: resumo mensal, saldo anterior e previsao separada')

    request(path, 201, {'request_key': 'outra-conta-resumo-qa', 'name': 'Segunda conta QA',
                       'amount': '25', 'initial_day': '2026-11-01', 'account_type':'unclassified'}, cookie)
    statement = own + '/statement/2026-11'
    combined = json.loads(request(statement, 200, cookie=cookie)[0])
    first = json.loads(request(statement, 200, cookie=cookie, query='account_id=1')[0])
    second_summary = json.loads(request(statement, 200, cookie=cookie, query='account_id=2')[0])
    assert combined['summary']['final'] == 11513 and first == november
    assert second_summary['summary']['initial'] == second_summary['summary']['final'] == 2500
    assert second_summary['rows'] == []
    request(statement, 401, cookie=second_cookie, query='account_id=1')
    for query in ('account_id=0', 'account_id=9223372036854775808', 'account_id=1&account_id=2'):
        request(statement, 400, cookie=cookie, query=query)
    print('APROVADO: filtro por conta aplicado a lista e resumo sem acesso cruzado')

    with closing(store.connect(folder / 'financeiro.sqlite3', finance_key)) as db:
        db.execute('BEGIN IMMEDIATE')
        accounts = BoundAccounts(db, 1, 'qa-statement-category')
        parent = db.execute('SELECT id FROM categories WHERE name=?', ('Categoria de teste QA',)).fetchone()[0]
        accounts.create_category({'name': 'Subcategoria QA', 'kind': 'expense', 'parent_id': parent})
        child = db.execute('SELECT id FROM categories WHERE name=?', ('Subcategoria QA',)).fetchone()[0]
        db.execute('UPDATE movements SET category_id=? WHERE id=1', (child,))
        db.execute('UPDATE lifecycle_entries SET category_id=? WHERE state=1', (child,))
        db.commit()
    january_url = own + '/statement/2026-01'
    filtered = json.loads(request(january_url, 200, cookie=cookie, query=f'category={parent}&account_id=1')[0])
    assert filtered['rows'][0]['balance'] == 9013
    assert filtered['summary'] == january['summary']
    assert filtered['matched_count'] == 1 and filtered['matched_net'] == -987
    uncategorized = json.loads(request(january_url, 200, cookie=cookie, query='category=none')[0])
    assert uncategorized['rows'] == [] and uncategorized['matched_net'] == 0
    planned_only = json.loads(request(statement, 200, cookie=cookie, query=f'category={parent}')[0])
    assert planned_only['rows'][0]['state'] == 'Previsto' and planned_only['matched_count'] == 0
    request(statement, 400, cookie=cookie, query='category=9223372036854775807')
    request(statement, 401, cookie=second_cookie, query=f'category={parent}')
    print('APROVADO: categoria e subcategoria filtram a lista sem alterar os saldos')

    with closing(store.connect(folder / 'financeiro.sqlite3', finance_key, readonly=True)) as db:
        revisions = {row[0]: (row[1], row[2]) for row in db.execute('SELECT state,id,revision FROM lifecycle_entries')}
        contact = db.execute('SELECT id FROM contacts WHERE name=?', ('Contato privativo QA',)).fetchone()[0]
        method = db.execute('SELECT id FROM payment_methods WHERE name=?', ('Meio privativo QA',)).fetchone()[0]
    planned_id, planned_revision = revisions[1]
    movement_id, movement_revision = revisions[2]
    listed_plan = json.loads(request(statement, 200, cookie=cookie, query='account_id=1')[0])['rows'][0]
    assert (listed_plan['entry_id'], listed_plan['revision'], listed_plan['account_id']) == (planned_id, planned_revision, 1)
    edit_url = own + '/edit-entry'
    plan_edit = dict(request_key='editar-previsto-qa', entry_id=planned_id,
                     expected_revision=planned_revision, account_id=1, kind='expense',
                     description='Previsao editada QA', amount='15', day='2026-11-21',
                     contact_id=contact, payment_method_id=method)
    request(edit_url, 401, plan_edit, second_cookie)
    edited = json.loads(request(edit_url, 200, plan_edit, cookie)[0])
    assert edited['id'] == planned_id and edited['state'] == 1 and not edited['realized']
    assert edited['category_id'] == child and edited['cents'] == 1500
    assert (edited['contact_id'], edited['payment_method_id']) == (contact, method)
    assert json.loads(request(edit_url, 200, plan_edit, cookie)[0]) == edited
    request(edit_url, 400, dict(plan_edit, request_key='previsto-revisao-antiga'), cookie)
    actual_edit = dict(request_key='editar-realizado-qa', entry_id=movement_id,
                       expected_revision=movement_revision, account_id=1, kind='expense',
                       description='Realizado editado QA', amount='999', day='2026-01-04')
    # r71: saldo negativo é aviso; a edição do usuário é gravada.
    negative = json.loads(request(edit_url, 200, actual_edit, cookie)[0])
    assert negative['cents'] == 99900
    edited = json.loads(request(edit_url, 200, dict(actual_edit, amount='10', category_id=None,
                                                     request_key='editar-realizado-qa-2',
                                                     expected_revision=negative['revision']), cookie)[0])
    assert edited['id'] == movement_id and edited['realized'] and edited['state'] == 2
    assert edited['realized_day'] == '2026-01-04' and edited['expected_day'] == '2026-01-03'
    assert edited['category_id'] is None
    final = json.loads(request(statement, 200, cookie=cookie, query='account_id=1')[0])
    assert final['summary']['final'] == 9000 and len(final['rows']) == 1
    assert final['rows'][0]['cents'] == -1500
    search_url = own + '/movement-search'
    searched = json.loads(request(search_url, 200, cookie=cookie,
        query='scope=realized&q=Realizado%20editado%20QA&state=2')[0])
    assert searched['scope'] == 'realized' and len(searched['rows']) == 1
    assert searched['rows'][0]['description'] == 'Realizado editado QA'
    assert searched['rows'][0]['cents'] == -1000 and searched['rows'][0]['account'] == 'Conta ficticia QA'
    request(search_url, 401, cookie=second_cookie, query='scope=realized')
    for query in ('scope=realized&unexpected=x', 'scope=realized&scope=planned', 'scope=realized&start=2026-02-30'):
        request(search_url, 400, cookie=cookie, query=query)
    audit_url = own + '/audit'
    audit = json.loads(request(audit_url, 200, cookie=cookie)[0])
    assert audit['rows'] and any(row['entity'] == 'movements' and row['actor'] == 'beta:1'
                                  for row in audit['rows'])
    request(audit_url, 401, cookie=second_cookie)
    request(audit_url, 400, cookie=cookie, query='before=1&before=2')
    print('APROVADO: busca paginada e histórico de auditoria autenticados, somente leitura e isolados')
    print('APROVADO: edicao preserva identidade, estado, categoria e saldo sem duplicacao')

    transfer = {'request_key': 'transferencia-prevista-qa', 'account_id': 1, 'destination_id': 2,
                'kind': 'transfer', 'description': 'Transferencia QA', 'amount': '5', 'expected_day': '2026-11-22'}
    request(own + '/planned', 401, transfer, second_cookie)
    request(own + '/planned', 400, dict(transfer, category_id=child), cookie)
    request(own + '/planned', 400, dict(transfer, destination_id=1), cookie)
    planned_transfer = json.loads(request(own + '/planned', 201, transfer, cookie)[0])
    assert not planned_transfer['realized']
    for account_id, amount, expected_balance in ((1, -500, 9000), (2, 500, 2500)):
        filtered = json.loads(request(statement, 200, cookie=cookie, query=f'account_id={account_id}')[0])
        assert filtered['summary']['final'] == expected_balance
        projected_net = amount - 1500 if account_id == 1 else amount
        assert filtered['projection'] == {'net':projected_net,'final':expected_balance + projected_net}
        assert [(row['cents'],row['entry_id']) for row in filtered['rows'] if row['is_transfer']] == [(amount,planned_transfer['id'])]
    actual_transfer = dict(transfer, request_key='transferencia-realizada-qa', day='2026-11-07')
    del actual_transfer['expected_day']
    # r71: saldo negativo é aviso; a transferência fica bloqueada só por regra de dados, não por saldo.
    saved = request(own + '/movements', 201, actual_transfer, cookie)[0]
    assert json.loads(saved)['realized']
    assert request(own + '/movements', 201, actual_transfer, cookie)[0] == saved
    combined = json.loads(request(statement, 200, cookie=cookie)[0])
    assert combined['summary']['final'] == 11500
    assert combined['projection'] == {'net':-1500,'final':10000}
    assert combined['summary']['transfer_in'] == combined['summary']['transfer_out'] == 500
    assert sorted(row['cents'] for row in combined['rows'] if row['is_transfer']) == [-500,-500,500,500]
    print('APROVADO: transferencias avulsas previstas e realizadas com duas pontas e sem duplicacao')

    def edit_transfer(entry, amount, day, key):
        return {'request_key':key, 'entry_id':entry['id'], 'expected_revision':entry['revision'],
                'account_id':1, 'destination_id':2, 'kind':'transfer',
                'description':'Transferencia editada QA', 'amount':amount, 'day':day}

    planned_edit = edit_transfer(planned_transfer, '6', '2026-11-23', 'edicao-transferencia-prevista')
    assert json.loads(request(edit_url, 200, planned_edit, cookie)[0])['state'] == 1
    realized_transfer = json.loads(saved)
    actual_edit = edit_transfer(realized_transfer, '999', '2026-11-07', 'edicao-transferencia-realizada')
    # r71: saldo negativo é aviso; a edição grava e pode ser corrigida em seguida.
    negative = json.loads(request(edit_url, 200, actual_edit, cookie)[0])
    result = json.loads(request(edit_url, 200, dict(actual_edit, amount='7', request_key='edicao-transferencia-realizada-2',
                                                    expected_revision=negative['revision']), cookie)[0])
    assert result['state'] == 2 and result['transfer_id'] == realized_transfer['transfer_id']
    combined = json.loads(request(statement, 200, cookie=cookie)[0])
    assert combined['summary']['final'] == 11500
    assert combined['summary']['transfer_in'] == combined['summary']['transfer_out'] == 700
    assert sorted(row['cents'] for row in combined['rows'] if row['is_transfer']) == [-700,-600,600,700]
    receiving = [row for row in combined['rows'] if row['is_transfer'] and row['cents'] == 700][0]
    assert (receiving['source_id'], receiving['destination_id'], receiving['entry_id']) == (1,2,result['id'])
    print('APROVADO: edicao de transferencias preserva vinculo e recalcula as duas contas')

    series = {'request_key':'serie-prevista-qa', 'account_id':1, 'kind':'expense',
              'description':'Serie de teste QA', 'amount':'3', 'day':'2026-11-30',
              'frequency':'month', 'interval':1, 'count':2, 'category_id':child}
    route = own + '/recurring'
    request(route, 401, series, second_cookie)
    recurring = request(route, 201, series, cookie)[0]
    assert request(route, 201, series, cookie)[0] == recurring
    transfer_series = dict(series, request_key='serie-transferencia-qa', kind='transfer',
                           destination_id=2, category_id=None, description='Serie de transferencia QA')
    transfer_series_id = json.loads(request(route, 201, transfer_series, cookie)[0])['id']
    december = own + '/statement/2026-12'
    result = json.loads(request(december, 200, cookie=cookie)[0])
    assert result['summary']['previous'] == result['summary']['final'] == 11500
    assert result['projection'] == {'net':-300,'final':11200}
    assert sorted(row['cents'] for row in result['rows']) == [-300,-300,300]
    assert {row['day'] for row in result['rows']} == {'2026-12-30'}
    assert all(row['recurrence_index'] == {'number':2, 'total':2} for row in result['rows'])
    assert {row['state'] for row in result['rows']} == {'Previsto'}
    categorized = json.loads(request(december, 200, cookie=cookie, query=f'category={parent}')[0])
    assert [row['description'] for row in categorized['rows']] == ['Serie de teste QA']
    assert categorized['matched_count'] == 0
    assert categorized['projection'] == result['projection']
    assert json.loads(request(december, 200, cookie=cookie, query='account_id=2')[0])['projection']['net'] == 300
    january_next = json.loads(request(own + '/statement/2027-01', 200, cookie=cookie)[0])
    assert january_next['rows'] == []
    print('APROVADO: series previstas no extrato mensal sem alterar saldos')

    series_id = json.loads(recurring)['id']
    occurrence_url = own + f'/occurrence/expense/{series_id}/2'
    request(occurrence_url, 401, cookie=second_cookie)
    detail = json.loads(request(occurrence_url, 200, cookie=cookie)[0])
    occurrence_edit = dict(request_key='editar-ocorrencia-qa', recurrence_id=series_id, number=2,
                           occurrence_kind='expense', occurrence_signature=detail['occurrence_signature'],
                           expected_revision=detail['revision'], account_id=1, kind='expense',
                           description='Ocorrencia de dezembro QA', amount='4', day='2026-12-28')
    request(own + '/edit-occurrence', 401, occurrence_edit, second_cookie)
    saved_edit = request(own + '/edit-occurrence', 200, occurrence_edit, cookie)[0]
    assert request(own + '/edit-occurrence', 200, occurrence_edit, cookie)[0] == saved_edit
    request(own + '/edit-occurrence', 400, dict(occurrence_edit, request_key='ocorrencia-versao-antiga'), cookie)
    edited_statement = json.loads(request(december, 200, cookie=cookie)[0])
    assert edited_statement['projection'] == {'net':-400,'final':11100}
    edited_rows = edited_statement['rows']
    edited = [row for row in edited_rows if not row['is_transfer']]
    assert [(row['day'],row['cents'],row['state']) for row in edited] == [('2026-12-28',-400,'Previsto')]
    assert json.loads(request(own + f'/occurrence/expense/{series_id}/1', 200, cookie=cookie)[0])['cents'] == 300
    print('APROVADO: edicao de ocorrencia prevista com escopo individual e sem duplicacao')

    planned_item = json.loads(saved_edit)
    deletion_url = own + '/delete-entry'
    removed = json.loads(request(deletion_url, 200, dict(request_key='excluir-previsto-serie-qa', entry_id=planned_item['id'], expected_revision=planned_item['revision'], deleted=True), cookie)[0])
    assert removed['deleted'] is True
    assert any(x['id']==planned_item['id'] for x in json.loads(request(own+'/deleted',200,cookie=cookie)[0])['rows'])
    restored = json.loads(request(deletion_url, 200, dict(request_key='restaurar-previsto-serie-qa', entry_id=planned_item['id'], expected_revision=removed['revision'], deleted=False), cookie)[0])
    assert restored['deleted'] is False
    assert json.loads(request(own + f'/occurrence/expense/{series_id}/1',200,cookie=cookie)[0])['cents'] == 300
    print('APROVADO: exclusao e restauracao de ocorrencia prevista preservam a serie')
    detail = json.loads(request(occurrence_url, 200, cookie=cookie)[0])
    realize_url = own + '/realize-occurrence'
    realize = dict(occurrence_edit, request_key='realizar-ocorrencia-qa', day='2026-11-07',
                   expected_revision=detail['revision'], occurrence_signature=detail['occurrence_signature'])
    request(realize_url, 401, realize, second_cookie)
    request(realize_url, 400, dict(realize, day='2099-01-01'), cookie)
    # r71: valor que deixa saldo negativo não é mais recusado (aviso); não reexecutado aqui para não realizar duas vezes.
    result = request(realize_url, 200, realize, cookie)[0]
    saved = json.loads(result)
    assert saved['id'] == json.loads(saved_edit)['id']
    assert (saved['state'], saved['expected_day'], saved['realized_day'], saved['reconciled_day']) == (
        2, '2026-12-28', '2026-11-07', None)
    assert request(realize_url, 200, realize, cookie)[0] == result
    request(realize_url, 400, dict(realize, request_key='realizar-ocorrencia-outra-vez'), cookie)
    transfer_detail = json.loads(request(own + f'/occurrence/transfer/{transfer_series_id}/2', 200, cookie=cookie)[0])
    transfer_realize = dict(realize, request_key='realizar-transferencia-recorrente-qa',
                            recurrence_id=transfer_series_id, occurrence_kind='transfer', kind='transfer',
                            destination_id=2, description='Transferencia recorrente confirmada QA', amount='3',
                            expected_revision=transfer_detail['revision'],
                            occurrence_signature=transfer_detail['occurrence_signature'])
    saved_transfer = json.loads(request(realize_url, 200, transfer_realize, cookie)[0])
    assert (saved_transfer['state'], saved_transfer['expected_day'], saved_transfer['realized_day']) == (
        2, '2026-12-30', '2026-11-07')
    realized_statement = json.loads(request(december, 200, cookie=cookie)[0])
    assert realized_statement['rows'] == [] and realized_statement['projection']['net'] == 0
    november = json.loads(request(own + '/statement/2026-11', 200, cookie=cookie)[0])
    assert all(row['recurrence_index'] == {'number':2, 'total':2} for row in november['rows']
               if row['description'] == transfer_realize['description'])
    assert sorted(row['cents'] for row in november['rows']
                  if row['description'] == transfer_realize['description']) == [-300, 300]
    assert november['summary']['final'] == 11100
    print('APROVADO: realizacao individual, data prevista preservada, duas pontas e rollback de saldo')

    confirmed = [row for row in november['rows'] if row['description'] == occurrence_edit['description']]
    assert [row['occurrence'] for row in confirmed] == [{'kind':'expense','id':series_id,'number':2}]
    realized_detail = json.loads(request(occurrence_url, 200, cookie=cookie)[0])
    realized_edit = dict(realize, request_key='editar-ocorrencia-confirmada-qa', amount='5', day='2026-11-06',
                         expected_revision=realized_detail['revision'],
                         occurrence_signature=realized_detail['occurrence_signature'])
    edit_route = own + '/edit-occurrence'
    request(edit_route, 401, realized_edit, second_cookie)
    # r71: saldo negativo na edição é aviso (não reexecutado aqui).
    response = request(edit_route, 200, realized_edit, cookie)[0]
    edited_confirmed = json.loads(response)
    assert (edited_confirmed['id'], edited_confirmed['movement_id']) == (saved['id'], saved['movement_id'])
    assert (edited_confirmed['state'], edited_confirmed['expected_day'], edited_confirmed['realized_day']) == (
        2, '2026-12-28', '2026-11-06')
    assert request(edit_route, 200, realized_edit, cookie)[0] == response
    request(edit_route, 400, dict(realized_edit, request_key='edicao-confirmada-obsoleta'), cookie)
    transfer_detail = json.loads(request(own + f'/occurrence/transfer/{transfer_series_id}/2', 200, cookie=cookie)[0])
    edit_confirmed_transfer = dict(transfer_realize, request_key='editar-transferencia-confirmada-qa', amount='4',
                                   expected_revision=transfer_detail['revision'],
                                   occurrence_signature=transfer_detail['occurrence_signature'])
    edited_confirmed_transfer = json.loads(request(edit_route, 200, edit_confirmed_transfer, cookie)[0])
    assert (edited_confirmed_transfer['id'], edited_confirmed_transfer['transfer_id']) == (saved_transfer['id'], saved_transfer['transfer_id'])
    november = json.loads(request(own + '/statement/2026-11', 200, cookie=cookie)[0])
    assert sorted(row['cents'] for row in november['rows']
                  if row['description'] == transfer_realize['description']) == [-400, 400]
    assert november['summary']['final'] == 11000
    assert json.loads(request(own + f'/occurrence/expense/{series_id}/1', 200, cookie=cookie)[0])['cents'] == 300
    print('APROVADO: edicao de ocorrencias confirmadas preserva vinculos, previsao e demais ocorrencias')

    budget_write = own + '/budget'
    budget_read = budget_write + '/2026-11'
    budget_goal = dict(request_key='meta-mensal-qa', month='2026-11', category_id=parent, amount='4')
    request(budget_read, 401, cookie=second_cookie)
    request(budget_read, 400, cookie=cookie, query='account_id=1')
    request(budget_write + '/2026-13', 400, cookie=cookie)
    request(budget_write, 401, budget_goal, second_cookie)
    request(budget_write, 200, dict(budget_goal, category_id=child, amount='3',
                                  request_key='meta-subcategoria-qa'), cookie)
    minimum = json.loads(request(budget_write, 400, dict(budget_goal, amount='2',
                         request_key='meta-inferior-a-soma-qa'), cookie)[0])
    assert minimum['field'] == 'amount' and 'R$ 3,00' in minimum['error']
    request(budget_write, 400, dict(budget_goal, amount='-1'), cookie)
    response = request(budget_write, 200, budget_goal, cookie)[0]
    assert request(budget_write, 200, budget_goal, cookie)[0] == response
    request(budget_write, 400, dict(budget_goal, amount='3'), cookie)
    report = json.loads(request(budget_read, 200, cookie=cookie)[0])
    budget_line = next(row for row in report['rows'] if row['category_id'] == parent)
    assert (budget_line['planned'], budget_line['actual'], budget_line['remaining']) == (400, 500, -100)
    budget_child = next(row for row in budget_line['children'] if row['category_id'] == child)
    assert (budget_child['actual'],budget_child['planned']) == (500,300)
    assert budget_line['direct_actual'] is None
    details_path = own + '/budget-details/2026-11'
    request(details_path, 401, cookie=second_cookie, query=f'category={parent}')
    request(details_path, 400, cookie=cookie, query=f'category={parent}&category={child}')
    request(details_path, 400, cookie=cookie, query='category=none')
    request(details_path, 400, cookie=cookie, query='category=none&kind=expense&scope=direct')
    request(details_path, 400, cookie=cookie, query=f'category={parent}&offset=-1')
    for category_id in (parent, child):
        details = json.loads(request(details_path, 200, cookie=cookie, query=f'category={category_id}')[0])
        assert sum(row['cents'] for row in details['rows']) == 500
        assert details['next_offset'] is None
    direct = json.loads(request(details_path, 200, cookie=cookie, query=f'category={parent}&scope=direct')[0])
    assert direct['rows'] == []
    for unclassified in report['unclassified']:
        details = json.loads(request(details_path, 200, cookie=cookie,
                                     query=f"category=none&kind={unclassified['kind']}")[0])
        assert sum(row['cents'] for row in details['rows']) == unclassified['actual']
    next_report = json.loads(request(budget_write + '/2026-12', 200, cookie=cookie)[0])
    assert next_report['rows'][0]['planned'] is None and next_report['rows'][0]['actual'] == 0
    assert json.loads(request(other + '/budget/2026-11', 200, cookie=second_cookie)[0])['rows'] == []
    for key_suffix in ('primeiro', 'repetido'):
        request(other + '/category-defaults', 201, {'request_key':'categorias-padrao-qa-' + key_suffix}, second_cookie)
    defaults = json.loads(request(other + '/budget/2026-11', 200, cookie=second_cookie)[0])['rows']
    assert len(defaults) == 13 and all(row['planned'] is None for row in defaults)
    category_route = other + '/categories'
    category_data = dict(request_key='categoria-web-qa', name='Categoria nova QA', kind='expense')
    request(category_route, 401, category_data, cookie)
    request(category_route, 201, category_data, second_cookie)
    request(category_route, 201, category_data, second_cookie)
    request(category_route, 400, dict(category_data, request_key='categoria-duplicada-qa'), second_cookie)
    categories = json.loads(request(category_route, 200, cookie=second_cookie)[0])
    custom_parent = next(row['id'] for row in categories if row['name'] == category_data['name'])
    subcategory = dict(request_key='subcategoria-web-qa', name='Subcategoria nova QA', kind='expense', parent_id=custom_parent)
    request(category_route, 400, dict(subcategory, kind='income'), second_cookie)
    request(category_route, 201, subcategory, second_cookie)
    categories = json.loads(request(category_route, 200, cookie=second_cookie)[0])
    assert next(row['parent_id'] for row in categories if row['name'] == subcategory['name']) == custom_parent
    assert len(json.loads(request(other + '/budget/2026-11', 200, cookie=second_cookie)[0])['rows']) == 14
    assert json.loads(request(budget_read, 200, cookie=cookie)[0]) == report
    assert json.loads(request(own + '/statement/2026-11', 200, cookie=cookie)[0]) == november
    print('APROVADO: orcamento mensal isolado, categorias proprias e padrao sem duplicar, extrato preservado')

    export_path = own + '/export/2026-11'
    request(export_path, 401, cookie=second_cookie)
    request(export_path, 400, cookie=cookie, query='limit=200')
    download, csv_headers = request(export_path, 200, cookie=cookie, query=f'account_id=1&category={parent}')
    assert csv_headers['Content-Type'] == 'text/csv; charset=utf-8'
    assert csv_headers['Content-Disposition'] == 'attachment; filename="extrato_2026-11.csv"'
    assert csv_headers['Cache-Control'] == 'no-store' and download.startswith(b'\xef\xbb\xbf')
    export_rows = list(csv.DictReader(download.decode('utf-8-sig').splitlines(), delimiter=';'))
    assert sorted(row['valor'] for row in export_rows) == ['-15,00','-3,00','-5,00']
    assert all(row['categoria'] == 'Categoria de teste QA' and row['subcategoria'] == 'Subcategoria QA' for row in export_rows)
    assert next(row['data'] for row in export_rows if row['situacao'] == 'Confirmado') == '06/11/2026'

    long_account = json.loads(request(path, 201, {'request_key':'conta-historico-longo-qa',
        'name':'Histórico fictício QA', 'amount':'100', 'initial_day':'1999-01-01', 'account_type':'unclassified'}, cookie)[0])['id']
    long_series = dict(series, request_key='serie-historico-longo-qa', account_id=long_account,
                       kind='income', category_id=None, description='Histórico QA', day='1999-01-01',
                       frequency='day', count=None, amount='0.03')
    long_id = json.loads(request(route, 201, long_series, cookie)[0])['id']
    with closing(store.connect(folder / 'financeiro.sqlite3', finance_key)) as db, db:
        scoped = BoundAccounts(db, 1, 'qa-performance')
        db.execute('''WITH RECURSIVE numbers(n) AS (
            SELECT 1 UNION ALL SELECT n+1 FROM numbers WHERE n<10000
        ) INSERT INTO movements(account_id,description,day,cents,recurrence_id,occurrence_number)
        SELECT ?, 'Histórico QA', date('1999-01-01','+'||(n-1)||' days'), 1, ?, n FROM numbers''',
                   (long_account, long_id))
        monthly = scoped.recurrences.scheduled
        started = time.perf_counter()
        legacy = [item for item in monthly('2026-12') if not item['realized']]
        old_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        bounded = monthly('2026-12', pending_only=True)
        new_ms = (time.perf_counter() - started) * 1000
        assert bounded == legacy and len(bounded) == 31
        assert [item for item in monthly('2026-05') if not item['realized']] == monthly('2026-05', pending_only=True)
        assert any('recurrence_occurrence' in row[3] for row in db.execute('''EXPLAIN QUERY PLAN
            SELECT 1 FROM movements WHERE recurrence_id=? AND occurrence_number=?''', (long_id, 1)))
        print(f'APROVADO: previsoes iguais com 10000 realizados; leitura mensal {old_ms:.1f} -> {new_ms:.1f} ms')
        db.execute('''WITH RECURSIVE numbers(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM numbers WHERE n<205)
            INSERT INTO lifecycle_entries(state,kind,account_id,description,cents,expected_day)
            SELECT 1,'expense',?,CASE WHEN n=1 THEN '=1+1' ELSE 'Previsão em massa QA' END,100,'2027-01-02'
            FROM numbers''', (long_account,))
    long_report = json.loads(request(own + '/statement/2027-01', 200, cookie=cookie,
                                    query=f'account_id={long_account}')[0])
    assert len(long_report['rows']) == 200 and long_report['truncated']
    assert long_report['projection'] == {'net':-20407,'final':-407}
    asc_report = json.loads(request(own + '/statement/2027-01', 200, cookie=cookie,
                                   query=f'account_id={long_account}&order=asc')[0])
    assert asc_report['rows'][0]['day'] == '2027-01-01' and long_report['rows'][0]['day'] == '2027-01-31'
    assert len(asc_report['rows']) == 200 and asc_report['truncated']
    assert asc_report['summary'] == long_report['summary'] and asc_report['projection'] == long_report['projection']
    request(own + '/statement/2027-01', 400, cookie=cookie, query='order=invalido')
    print('APROVADO: ordenação crescente e decrescente seleciona corretamente entre mais de 200 linhas')
    print('APROVADO: projecao mensal inclui previsoes alem do limite visual e neutraliza transferencias consolidadas')
    download = request(own + '/export/2027-01', 200, cookie=cookie, query=f'account_id={long_account}')[0]
    export_rows = list(csv.DictReader(download.decode('utf-8-sig').splitlines(), delimiter=';'))
    assert len(export_rows) == 236 and any(row['descricao'] == "'=1+1" for row in export_rows)
    print('APROVADO: CSV mensal autenticado, filtros, data brasileira, proteção de fórmulas e mais de 200 linhas')
    excel_path = own + '/excel/2027-01'
    request(excel_path, 401, cookie=second_cookie)
    excel_started = time.perf_counter()
    xlsx, headers = request(excel_path, 200, cookie=cookie, query=f'account_id={long_account}')
    excel_ms = (time.perf_counter() - excel_started) * 1000
    from openpyxl import load_workbook
    report = json.loads(xlsx)
    assert report['filename'] == 'extrato_2027-01.xlsx' and report['encoding'] == 'base64'
    assert report['mime'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    assert headers['Cache-Control'] == 'no-store'
    with closing(load_workbook(BytesIO(b64decode(report['content'], validate=True)), read_only=True)) as book:
        sheet = book.active
        assert sheet.max_row == 237
        formula_text = next(row for row in sheet.iter_rows(min_row=2) if row[2].value == '=1+1')
        assert formula_text[2].data_type == 's'
        assert formula_text[0].value.date().isoformat() == '2027-01-02'
        assert formula_text[0].number_format == 'dd/mm/yyyy'
        assert formula_text[7].value == -1 and '[Red]' in formula_text[7].number_format
    print(f'APROVADO: XLSX com datas e valores nativos, texto de fórmula inerte e acesso isolado ({excel_ms:.0f} ms)')

    bank = json.loads(request(other + '/accounts', 201, {'request_key':'conta-cartao-web-qa', 'name':'Banco cartão QA',
        'amount':'200', 'initial_day':'2026-01-01', 'account_type':'unclassified'}, second_cookie)[0])['id']
    card = {'request_key':'cadastro-cartao-web-qa','name':'Cartão fictício QA','limit':'500',
            'initial_balance':'-50','initial_day':'2026-11-01','opening_due':'2026-11-20',
            'payment_account_id':bank,'closing_day':10,'due_day':20,'closing_policy':'next'}
    cards_path = other + '/cards'
    preview_path = other + '/card-preview'
    request(preview_path, 401, card, cookie)
    preview = json.loads(request(preview_path, 200, card, second_cookie)[0])
    assert preview['preview_only'] and preview['opening']['unallocated_cents'] == 0
    assert json.loads(request(cards_path, 200, cookie=second_cookie)[0]) == []
    request(cards_path, 400, card, second_cookie)
    confirmation = dict(card, expected_signature=preview['signature'])
    request(cards_path, 401, confirmation, cookie)
    request(cards_path, 400, dict(confirmation, limit='550'), second_cookie)
    created = request(cards_path, 201, confirmation, second_cookie)[0]
    assert request(cards_path, 201, confirmation, second_cookie)[0] == created
    card_id = json.loads(created)['card_id']
    cards = json.loads(request(cards_path, 200, cookie=second_cookie)[0])
    assert len(cards) == 1 and cards[0]['payment_account_id'] == bank
    request(cards_path, 401, cookie=cookie)
    assert json.loads(request(own + '/cards', 200, cookie=cookie)[0]) == []
    invoices_path = other + f'/card-invoices/{card_id}'
    request(invoices_path, 401, cookie=cookie)
    request(own + f'/card-invoices/{card_id}', 400, cookie=cookie)
    invoices = json.loads(request(invoices_path, 200, cookie=second_cookie)[0])
    assert invoices['balance_cents'] == -5000 and invoices['available_limit_cents'] == 45000
    assert [(line['due'],line['remaining_cents'],line['paid_cents']) for line in invoices['invoices']] == [
        ('2026-11-20',5000,0)]
    accounts_after = json.loads(request(other + '/accounts', 200, cookie=second_cookie)[0])
    assert next(row['cents'] for row in accounts_after if row['id'] == bank) == 20000
    card_account = cards[0]['account_id']
    bank_statement = json.loads(request(other + '/statement/2026-11', 200, cookie=second_cookie)[0])
    assert bank_statement['summary']['final'] == 20000 and bank_statement['projection']['final'] == 15000
    assert bank_statement['rows'][0]['state'] == 'Projeção de fatura'
    request(other + '/statement/2026-11', 400, cookie=second_cookie, query=f'account_id={card_account}')
    request(other + '/planned', 400, {'request_key':'previsao-generica-cartao-qa','account_id':card_account,
        'kind':'expense','description':'Despesa genérica QA','amount':'1','expected_day':'2026-11-20'}, second_cookie)
    print('APROVADO: cartão isolado, dívida inicial sem débito e projeção de fatura no banco')

    purchase = {'request_key':'compra-cartao-web-qa','card_id':card_id,'description':'Compra parcelada QA',
                'purchased':'2026-11-07','amount':'90','installments':3,'realize':True,'category_id':custom_parent}
    purchases_path = other + '/card-purchases'
    purchase_preview = other + '/card-purchase-preview'
    request(purchase_preview, 401, purchase, cookie)
    preview = json.loads(request(purchase_preview, 200, purchase, second_cookie)[0])
    assert [item['cents'] for item in preview['allocations']] == [3000,3000,3000]
    assert json.loads(request(purchases_path + f'/{card_id}', 200, cookie=second_cookie)[0])['rows'] == []
    request(purchases_path, 400, purchase, second_cookie)
    confirmed = dict(purchase, expected_signature=preview['signature'])
    request(purchases_path, 400, dict(confirmed, amount='100'), second_cookie)
    saved_purchase = request(purchases_path, 201, confirmed, second_cookie)[0]
    assert request(purchases_path, 201, confirmed, second_cookie)[0] == saved_purchase
    request(purchases_path + f'/{card_id}', 401, cookie=cookie)
    purchases = json.loads(request(purchases_path + f'/{card_id}', 200, cookie=second_cookie)[0])
    assert len(purchases['rows']) == 1 and purchases['rows'][0]['entry']['label'] == 'Confirmado'
    over_limit = dict(purchase, request_key='compra-cartao-excesso-qa', amount='1000', installments=1)
    preview = json.loads(request(purchase_preview, 200, over_limit, second_cookie)[0])
    assert preview['exceeds_limit']
    request(purchases_path, 400, dict(over_limit,expected_signature=preview['signature']), second_cookie)
    assert json.loads(request(purchases_path + f'/{card_id}', 200, cookie=second_cookie)[0]) == purchases
    planned_purchase = dict(purchase, request_key='compra-prevista-cartao-qa', description='Previsão cartão QA',
                            amount='20', installments=1, realize=False)
    preview = json.loads(request(purchase_preview, 200, planned_purchase, second_cookie)[0])
    request(purchases_path, 201, dict(planned_purchase,expected_signature=preview['signature']), second_cookie)
    invoices = json.loads(request(invoices_path, 200, cookie=second_cookie)[0])
    assert invoices['available_limit_cents'] == 36000
    assert (invoices['invoices'][0]['remaining_cents'], invoices['invoices'][0]['planned_cents']) == (8000,2000)
    bank_statement = json.loads(request(other + '/statement/2026-11', 200, cookie=second_cookie)[0])
    assert bank_statement['summary']['final'] == 20000 and bank_statement['projection']['final'] == 10000
    for competence in ('2026-11','2026-12','2027-01'):
        budget = json.loads(request(other + '/budget/' + competence, 200, cookie=second_cookie)[0])
        assert next(item['actual'] for item in budget['rows'] if item['category_id'] == custom_parent) == 3000
    print('APROVADO: compra parcelada, previsão, limite e competência da fatura sem duplicar despesa')
    statement_path=other+f'/card-statement/{card_id}'
    request(statement_path,401,cookie=cookie,query='month=2026-11')
    invoice_statement=json.loads(request(statement_path,200,cookie=second_cookie,query='month=2026-11')[0])
    assert sum(item['cents'] for item in invoice_statement['rows'])==-10000,invoice_statement
    assert invoice_statement['summary']['remaining_cents']==8000 and invoice_statement['summary']['planned_cents']==2000
    request(statement_path,400,cookie=second_cookie,query='month=2026-13')
    request(statement_path,400,cookie=second_cookie,query='month=2026-11&offset=100001')
    selected_purchase=next(row['purchase_id'] for row in invoice_statement['rows'] if row['kind']=='purchase')
    detail_path=other+f'/card-purchase/{selected_purchase}'
    request(detail_path,401,cookie=cookie)
    detail=json.loads(request(detail_path,200,cookie=second_cookie)[0]);assert detail['card_id']==card_id and detail['entry']['revision']>=1
    print('APROVADO: extrato de fatura autenticado, mês real de vencimento, resumo e isolamento.')


    payment = {'request_key':'pagamento-cartao-web-qa','card_id':card_id,'source_id':bank,
               'invoice_due':'2026-11-20','day':'2026-11-07','amount':'20'}
    payment_preview = other + '/card-payment-preview'
    payment_route = other + '/card-payments'
    request(payment_preview, 401, payment, cookie)
    preview = json.loads(request(payment_preview, 200, payment, second_cookie)[0])
    assert not preview['bank_negative'] and not preview['overpayment']
    assert json.loads(request(other + '/statement/2026-11', 200, cookie=second_cookie)[0]) == bank_statement
    request(payment_route, 400, payment, second_cookie)
    confirmed_payment = dict(payment,expected_signature=preview['signature'])
    request(payment_route, 401, confirmed_payment, cookie)
    request(payment_route, 400, dict(confirmed_payment,amount='30'), second_cookie)
    unsafe = dict(payment, request_key='pagamento-acima-saldo-qa', amount='250')
    unsafe_preview = json.loads(request(payment_preview, 200, unsafe, second_cookie)[0])
    assert unsafe_preview['bank_negative'] and unsafe_preview['overpayment']
    request(payment_route, 400, dict(unsafe,expected_signature=unsafe_preview['signature']), second_cookie)
    saved_payment = request(payment_route, 201, confirmed_payment, second_cookie)[0]
    assert request(payment_route, 201, confirmed_payment, second_cookie)[0] == saved_payment
    after = json.loads(request(other + '/statement/2026-11', 200, cookie=second_cookie)[0])
    assert after['summary']['final'] == 18000 and after['summary']['transfer_out'] == 2000
    assert after['projection'] == {'net':-8000,'final':10000}
    actual_payment = [row for row in after['rows'] if row['state'] == 'Confirmado']
    assert len(actual_payment) == 1 and actual_payment[0]['entry_id'] is None
    invoices = json.loads(request(invoices_path, 200, cookie=second_cookie)[0])
    assert (invoices['invoices'][0]['paid_cents'],invoices['invoices'][0]['remaining_cents']) == (2000,6000)
    budget = json.loads(request(other + '/budget/2026-11', 200, cookie=second_cookie)[0])
    assert next(item['actual'] for item in budget['rows'] if item['category_id'] == custom_parent) == 3000
    assert budget['unclassified'] == []
    for month, installment in (('2026-11', 1), ('2026-12', 2)):
        detail = json.loads(request(other + '/budget-details/' + month, 200,
                                    cookie=second_cookie, query=f'category={custom_parent}&scope=direct')[0])
        assert [(item['source'], item['day'], item['part'], item['cents']) for item in detail['rows']] == [
            ('installment', month + '-20', installment, 3000)]
    print('APROVADO: composicao por categoria, subcategoria, mes da fatura e exclusao do pagamento')
    print('APROVADO: pagamento parcial explícito, transferência sem nova despesa, reenvio e bloqueios')

    realization_plan = dict(planned_purchase, request_key='compra-prevista-recalendarizar-qa',
                            description='Previsão para realização QA', purchased='2026-11-15', amount='30')
    preview = json.loads(request(purchase_preview, 200, realization_plan, second_cookie)[0])
    assert preview['allocations'][0]['due'] == '2026-12-20'
    purchase_response = request(purchases_path, 201, dict(realization_plan,expected_signature=preview['signature']), second_cookie)[0]
    purchase_id = json.loads(purchase_response)['purchase_id']
    card_purchases = purchases_path + f'/{card_id}'
    listed = json.loads(request(card_purchases, 200, cookie=second_cookie)[0])['rows']
    original = next(row for row in listed if row['id'] == purchase_id)
    realization = {'request_key':'realizar-previsao-cartao-qa','purchase_id':purchase_id,
                   'expected_revision':original['entry']['revision'],'realized_day':'2026-11-07'}
    realization_preview = other + '/card-realization-preview'
    realization_route = other + '/card-realizations'
    request(realization_preview, 401, realization, cookie)
    request(realization_preview, 400, dict(realization,realized_day='2099-01-01'), second_cookie)
    preview = json.loads(request(realization_preview, 200, realization, second_cookie)[0])
    assert preview['calendar_changed'] and preview['allocations'][0]['due'] == '2026-11-20'
    assert json.loads(request(card_purchases, 200, cookie=second_cookie)[0])['rows'] == listed
    confirmed = dict(realization,expected_signature=preview['signature'])
    request(realization_route, 400, realization, second_cookie)
    request(realization_route, 400, dict(confirmed,realized_day='2026-11-06'), second_cookie)
    saved_realization = request(realization_route, 201, confirmed, second_cookie)[0]
    assert request(realization_route, 201, confirmed, second_cookie)[0] == saved_realization
    request(realization_route, 400, dict(confirmed,request_key='segunda-realizacao-cartao-qa'), second_cookie)
    new_rows = json.loads(request(card_purchases, 200, cookie=second_cookie)[0])['rows']
    assert len(new_rows) == len(listed)
    updated = next(row for row in new_rows if row['id'] == purchase_id)['entry']
    assert (updated['label'],updated['expected_day'],updated['realized_day']) == ('Confirmado','2026-11-15','2026-11-07')
    after_realization = json.loads(request(other + '/statement/2026-11', 200, cookie=second_cookie)[0])
    assert after_realization['summary']['final'] == 18000 and after_realization['projection']['final'] == 7000
    november_budget = json.loads(request(other + '/budget/2026-11', 200, cookie=second_cookie)[0])
    december_budget = json.loads(request(other + '/budget/2026-12', 200, cookie=second_cookie)[0])
    assert next(row['actual'] for row in november_budget['rows'] if row['category_id'] == custom_parent) == 6000
    assert next(row['actual'] for row in december_budget['rows'] if row['category_id'] == custom_parent) == 3000
    print('APROVADO: realização da compra prevista preserva identidade e data prevista, com calendário confirmado')

    payment_id = json.loads(saved_payment)['payment_id']
    assert next(row for row in after_realization['rows'] if row.get('card_payment_id'))['card_payment_id'] == payment_id
    history_path = other + f'/card-payments/{card_id}'
    request(history_path, 401, cookie=cookie)
    request(history_path, 400, cookie=second_cookie, query='before=-1')
    assert json.loads(request(history_path, 200, cookie=second_cookie,
                              query=f'before={payment_id}')[0])['rows'] == []
    history = json.loads(request(history_path, 200, cookie=second_cookie)[0])
    assert len(history['rows']) == 1 and history['rows'][0]['can_cancel']
    cancel_preview = other + '/card-payment-cancel-preview'
    cancel_route = other + '/card-payment-cancel'
    cancel_ref = dict(request_key='prever-cancelamento-qa', payment_id=payment_id)
    request(cancel_preview, 401, cancel_ref, cookie)
    before_cancel = json.loads(request(invoices_path, 200, cookie=second_cookie)[0])
    preview = json.loads(request(cancel_preview, 200, cancel_ref, second_cookie)[0])
    assert preview['projected_invoice_remaining_cents'] == before_cancel['invoices'][0]['remaining_cents'] + 2000
    assert json.loads(request(invoices_path, 200, cookie=second_cookie)[0]) == before_cancel
    cancel_data = dict(cancel_ref, request_key='cancelamento-pagamento-qa', reason='Registro fictício incorreto',
                       expected_signature=preview['signature'], confirm_limit_exceeded=False)
    request(cancel_route, 401, cancel_data, cookie)
    request(cancel_route, 400, dict(cancel_data, expected_signature='0'*64), second_cookie)
    assert json.loads(request(invoices_path, 200, cookie=second_cookie)[0]) == before_cancel
    canceled = request(cancel_route, 200, cancel_data, second_cookie)[0]
    assert request(cancel_route, 200, cancel_data, second_cookie)[0] == canceled
    assert request(cancel_route, 200, dict(cancel_data, request_key='reenvio-cancelamento-qa'), second_cookie)[0] != canceled
    request(cancel_preview, 400, cancel_ref, second_cookie)
    updated_invoices = json.loads(request(invoices_path, 200, cookie=second_cookie)[0])
    assert updated_invoices['invoices'][0]['remaining_cents'] == preview['projected_invoice_remaining_cents']
    assert updated_invoices['available_limit_cents'] == before_cancel['available_limit_cents'] - 2000
    restored_bank = json.loads(request(other + '/statement/2026-11', 200, cookie=second_cookie)[0])
    assert restored_bank['summary']['final'] == 20000 and restored_bank['summary']['transfer_out'] == 0
    assert all('card_payment_id' not in row for row in restored_bank['rows'])
    assert json.loads(request(other + '/budget/2026-11', 200, cookie=second_cookie)[0]) == november_budget
    history = json.loads(request(history_path, 200, cookie=second_cookie)[0])
    assert len(history['rows']) == 1 and not history['rows'][0]['can_cancel']
    assert history['rows'][0]['reason'] == cancel_data['reason']
    print('APROVADO: cancelamento de pagamento reabre fatura, restaura banco, preserva orçamento e é idempotente')

    plans = json.loads(request(card_purchases, 200, cookie=second_cookie)[0])['rows']
    planned_card = next(row for row in plans if row['entry']['description'] == planned_purchase['description'])
    plan_preview = other + '/card-plan-cancel-preview'
    plan_cancel = other + '/card-plan-cancel'
    plan_ref = dict(request_key='previa-cancelar-previsao-qa', purchase_id=planned_card['id'],
                    expected_revision=planned_card['entry']['revision'], reason='Previsão fictícia dispensada')
    request(plan_preview, 401, plan_ref, cookie)
    request(plan_preview, 400, dict(plan_ref, expected_revision=99), second_cookie)
    request(plan_preview, 400, dict(plan_ref, purchase_id=purchase_id, expected_revision=updated['revision']), second_cookie)
    quote = json.loads(request(plan_preview, 200, plan_ref, second_cookie)[0])
    assert [(row['due'], row['cents']) for row in quote['allocations']] == [('2026-11-20', 2000)]
    assert json.loads(request(card_purchases, 200, cookie=second_cookie)[0])['rows'] == plans
    plan_data = dict(plan_ref, request_key='confirmar-cancelar-previsao-qa', expected_signature=quote['signature'])
    request(plan_cancel, 401, plan_data, cookie)
    request(plan_cancel, 400, dict(plan_data, reason='Motivo mudou depois da prévia'), second_cookie)
    result = request(plan_cancel, 200, plan_data, second_cookie)[0]
    assert request(plan_cancel, 200, plan_data, second_cookie)[0] == result
    canceled_plan = next(row for row in json.loads(request(card_purchases, 200, cookie=second_cookie)[0])['rows']
                         if row['id'] == planned_card['id'])
    assert canceled_plan['entry']['label'] == 'Cancelada'
    assert canceled_plan['entry']['cancellation_reason'] == plan_ref['reason']
    after_plan = json.loads(request(invoices_path, 200, cookie=second_cookie)[0])
    assert after_plan['available_limit_cents'] == updated_invoices['available_limit_cents']
    assert after_plan['invoices'][0]['planned_cents'] == updated_invoices['invoices'][0]['planned_cents'] - 2000
    assert after_plan['invoices'][0]['remaining_cents'] == updated_invoices['invoices'][0]['remaining_cents']
    after_bank = json.loads(request(other + '/statement/2026-11', 200, cookie=second_cookie)[0])
    assert after_bank['summary'] == restored_bank['summary']
    assert after_bank['projection']['net'] == restored_bank['projection']['net'] + 2000
    assert json.loads(request(other + '/budget/2026-11', 200, cookie=second_cookie)[0]) == november_budget
    print('APROVADO: cancelamento de compra prevista preserva histórico, orçamento, limite e saldo realizado')

    standalone_plan = dict(request_key='previsao-avulsa-realizar-qa', account_id=bank, kind='expense',
                           description='Despesa avulsa a realizar', amount='5', expected_day='2026-12-05',
                           category_id=custom_parent)
    planned_entry = json.loads(request(other+'/planned', 201, standalone_plan, second_cookie)[0])
    realize_path = other+'/realize-entry'
    realize = {key:value for key,value in standalone_plan.items() if key!='expected_day'}
    realize.update(request_key='realizar-despesa-avulsa-qa', entry_id=planned_entry['id'],
                   expected_revision=planned_entry['revision'], day='2026-11-07')
    request(realize_path, 401, realize, cookie)
    request(realize_path, 400, dict(realize, expected_revision=99), second_cookie)
    request(realize_path, 400, dict(realize, day='2099-01-01'), second_cookie)
    # r71: saldo negativo ao realizar é aviso (não reexecutado aqui).
    assert json.loads(request(other+'/statement/2026-11', 200, cookie=second_cookie)[0]) == after_bank
    realized_reply = request(realize_path, 200, realize, second_cookie)[0]
    assert request(realize_path, 200, realize, second_cookie)[0] == realized_reply
    realized = json.loads(realized_reply)
    assert (realized['id'], realized['state'], realized['expected_day'], realized['realized_day'], realized['reconciled_day']) == (
        planned_entry['id'], 2, '2026-12-05', '2026-11-07', None)
    request(realize_path, 400, dict(realize, request_key='segunda-realizacao-avulsa-qa'), second_cookie)
    december = json.loads(request(other+'/statement/2026-12', 200, cookie=second_cookie)[0])
    assert not any(row['description'] == realize['description'] for row in december['rows'])
    statement_after = json.loads(request(other+'/statement/2026-11', 200, cookie=second_cookie)[0])
    assert statement_after['summary']['final'] == 19500
    assert len([row for row in statement_after['rows'] if row['description']==realize['description']]) == 1
    destination = json.loads(request(other+'/accounts', 201, dict(request_key='conta-transferir-realizar-qa',
        name='Destino realização avulsa', amount='0', initial_day='2026-01-01', account_type='unclassified'), second_cookie)[0])['id']
    transfer_plan = dict(standalone_plan, request_key='previsao-transferencia-realizar-qa', kind='transfer',
        description='Transferência avulsa a realizar', destination_id=destination, category_id=None, amount='3')
    transfer_entry = json.loads(request(other+'/planned', 201, transfer_plan, second_cookie)[0])
    transfer_realize = dict(realize, request_key='realizar-transferencia-avulsa-qa', kind='transfer',
        description=transfer_plan['description'], entry_id=transfer_entry['id'], expected_revision=transfer_entry['revision'],
        destination_id=destination, category_id=None, amount='3')
    request(realize_path, 200, transfer_realize, second_cookie)
    statement_after = json.loads(request(other+'/statement/2026-11', 200, cookie=second_cookie)[0])
    legs = [row for row in statement_after['rows'] if row['description']==transfer_realize['description']]
    assert sorted(row['cents'] for row in legs) == [-300,300]
    assert all(row['state']=='Confirmado' and row['entry_id']==transfer_entry['id'] for row in legs)
    print('APROVADO: realização de avulsos preserva identidade e data prevista, com transferência em duas pontas')

    purchase_to_credit = json.loads(saved_purchase)['purchase_id']
    credit_history = other + f'/card-purchase-credits/{purchase_to_credit}'
    credit_preview = other + '/card-refund-preview'
    credit_route = other + '/card-refunds'
    credit = dict(request_key='prever-credito-fatura-qa', purchase_id=purchase_to_credit,
                  invoice_due='2026-12-20', day='2026-11-07', amount='12', reason='Crédito fictício da operadora')
    request(credit_history, 401, cookie=cookie)
    assert json.loads(request(credit_history, 200, cookie=second_cookie)[0])['rows'] == []
    request(credit_preview, 401, credit, cookie)
    request(credit_preview, 400, dict(credit, amount='91'), second_cookie)
    request(credit_preview, 400, dict(credit, day='2099-01-01'), second_cookie)
    quote = json.loads(request(credit_preview, 200, credit, second_cookie)[0])
    assert quote['allocations'] == [dict(number=0,cents=1200,due='2026-12-20')]
    assert json.loads(request(credit_history, 200, cookie=second_cookie)[0])['rows'] == []
    credit_data = dict(credit, request_key='registrar-credito-fatura-qa', expected_signature=quote['signature'])
    request(credit_route, 401, credit_data, cookie)
    request(credit_route, 400, dict(credit_data, amount='11'), second_cookie)
    credit_response = request(credit_route, 201, credit_data, second_cookie)[0]
    assert request(credit_route, 201, credit_data, second_cookie)[0] == credit_response
    request(credit_route, 400, dict(credit_data, request_key='repetir-credito-fatura-qa'), second_cookie)
    credit_row = json.loads(request(credit_history, 200, cookie=second_cookie)[0])['rows']
    assert len(credit_row) == 1 and credit_row[0]['cents'] == 1200 and credit_row[0]['reason'] == credit['reason']
    listed = json.loads(request(other + f'/card-purchases/{card_id}', 200, cookie=second_cookie)[0])
    purchase_listing = next(row for row in listed['rows'] if row['id'] == purchase_to_credit)
    assert len(purchase_listing['credits']) == 1 and purchase_listing['credits'][0]['cents'] == 1200
    assert purchase_listing['credits'][0]['cancellation_reason'] is None
    request(other + f'/card-purchases/{card_id}', 401, cookie=cookie)
    report_after_credit = json.loads(request(invoices_path, 200, cookie=second_cookie)[0])
    december_invoice = next(row for row in report_after_credit['invoices'] if row['due']=='2026-12-20')
    assert (december_invoice['purchase_cents'], december_invoice['credit_cents'], december_invoice['remaining_cents']) == (3000, 1200, 1800)
    assert report_after_credit['available_limit_cents'] == after_plan['available_limit_cents'] + 1200
    budget_after_credit = json.loads(request(other+'/budget/2026-12', 200, cookie=second_cookie)[0])
    assert next(row['actual'] for row in budget_after_credit['rows'] if row['category_id']==custom_parent) == 1800
    assert json.loads(request(other+'/statement/2026-11', 200, cookie=second_cookie)[0])['summary'] == statement_after['summary']
    print('APROVADO: crédito da compra reduz fatura e orçamento na competência, sem movimento bancário')

    reversal_id = json.loads(credit_response)['reversal_id']
    undo_preview = other+'/card-refund-cancel-preview'
    undo_route = other+'/card-refund-cancel'
    undo_ref = dict(request_key='prever-cancelar-credito-qa', reversal_id=reversal_id)
    request(undo_preview, 401, undo_ref, cookie)
    quote = json.loads(request(undo_preview, 200, undo_ref, second_cookie)[0])
    assert quote['current']['allocations'] == [dict(number=0,cents=1200,due='2026-12-20')]
    assert json.loads(request(invoices_path, 200, cookie=second_cookie)[0]) == report_after_credit
    undo_data = dict(undo_ref, request_key='cancelar-credito-fatura-qa', reason='Crédito informado por engano',
                     expected_signature=quote['signature'], confirm_limit_exceeded=False)
    request(undo_route, 401, undo_data, cookie)
    request(undo_route, 400, dict(undo_data, expected_signature='0'*64), second_cookie)
    canceled_credit = request(undo_route, 200, undo_data, second_cookie)[0]
    assert request(undo_route, 200, undo_data, second_cookie)[0] == canceled_credit
    listed_after_cancel = json.loads(request(other + f'/card-purchases/{card_id}', 200, cookie=second_cookie)[0])
    visible_credit = next(row for row in listed_after_cancel['rows'] if row['id'] == purchase_to_credit)['credits'][0]
    assert visible_credit['cancellation_reason'] == undo_data['reason']
    print('APROVADO: credito e cancelamento visiveis na compra com isolamento por usuario')
    request(undo_preview, 400, undo_ref, second_cookie)
    request(undo_route, 400, dict(undo_data, request_key='cancelar-credito-duas-vezes-qa'), second_cookie)
    credit_row = json.loads(request(credit_history, 200, cookie=second_cookie)[0])['rows']
    assert len(credit_row) == 1 and credit_row[0]['cancellation_reason'] == undo_data['reason']
    assert json.loads(request(invoices_path, 200, cookie=second_cookie)[0]) == after_plan
    assert json.loads(request(other+'/budget/2026-12', 200, cookie=second_cookie)[0]) == december_budget
    assert json.loads(request(other+'/statement/2026-11', 200, cookie=second_cookie)[0])['summary'] == statement_after['summary']
    print('APROVADO: cancelamento de crédito recompõe fatura e orçamento e conserva o histórico')

    allocation_preview = other+'/card-refund-installments-preview'
    allocation_commit = other+'/card-refund-installments'
    allocation = dict(request_key='prever-credito-parcelas-qa', purchase_id=purchase_to_credit,
                      day='2026-11-07', amount='12', reason='Crédito para parcelas futuras',
                      allocations=[dict(number=2,cents=400),dict(number=3,cents=800)])
    request(allocation_preview, 401, allocation, cookie)
    request(allocation_preview, 400, dict(allocation, allocations=[dict(number=2,cents=1)]), second_cookie)
    request(allocation_preview, 400, dict(allocation, allocations=[dict(number=2,cents=1200),dict(number=2,cents=1)]), second_cookie)
    oversized_normal = dict(credit, reason='x'*4200)
    oversized_error = json.loads(request(credit_preview, 400, oversized_normal, second_cookie)[0])
    assert oversized_error['code'] == '302' and 'tamanho permitido' in oversized_error['error'], oversized_error
    full_request = dict(allocation, allocations=[dict(number=i,cents=1) for i in range(1,1201)])
    error = json.loads(request(allocation_preview, 400, full_request, second_cookie)[0])['error']
    assert 'parcela futura disponível' in error
    quote = json.loads(request(allocation_preview, 200, allocation, second_cookie)[0])
    assert [(row['number'],row['due'],row['cents']) for row in quote['allocations']] == [
        (2,'2026-12-20',400), (3,'2027-01-20',800)]
    assert json.loads(request(invoices_path, 200, cookie=second_cookie)[0]) == after_plan
    action = dict(allocation, request_key='confirmar-credito-parcelas-qa', expected_signature=quote['signature'])
    request(allocation_commit, 401, action, cookie)
    request(allocation_commit, 400, dict(action, expected_signature='0'*64), second_cookie)
    saved = request(allocation_commit, 201, action, second_cookie)[0]
    assert request(allocation_commit, 201, action, second_cookie)[0] == saved
    after = json.loads(request(invoices_path, 200, cookie=second_cookie)[0])
    assert [(row['purchase_cents'],row['credit_cents']) for row in after['invoices'] if row['due'] in
            ('2026-12-20','2027-01-20')] == [(3000,400),(3000,800)]
    assert json.loads(request(other+'/statement/2026-11', 200, cookie=second_cookie)[0])['summary'] == statement_after['summary']
    print('APROVADO: compensação de parcelas selecionadas e corpo amplo restrito ao fluxo')

    long_purchase = dict(purchase, request_key='compra-1200-parcelas-qa', description='Compra de teste extensa',
                         amount='12', installments=1200)
    long_preview = json.loads(request(purchase_preview, 200, long_purchase, second_cookie)[0])
    assert len(long_preview['allocations']) == 1200
    long_id = json.loads(request(purchases_path, 201, dict(long_purchase,
                         expected_signature=long_preview['signature']), second_cookie)[0])['purchase_id']
    long_refund = dict(full_request, request_key='previa-credito-1200-parcelas-qa', purchase_id=long_id)
    assert 4096 < len(json.dumps(long_refund).encode()) < 65536
    long_quote = json.loads(request(allocation_preview, 200, long_refund, second_cookie)[0])
    assert [(row['number'], row['due'], row['cents']) for row in long_quote['allocations']] == [
        (row['number'], row['due'], row['cents']) for row in long_preview['allocations']]
    long_action = dict(long_refund, request_key='confirmar-credito-1200-parcelas-qa',
                       expected_signature=long_quote['signature'])
    long_reply = request(allocation_commit, 201, long_action, second_cookie)[0]
    assert request(allocation_commit, 201, long_action, second_cookie)[0] == long_reply
    final_report = json.loads(request(invoices_path, 200, cookie=second_cookie)[0])
    assert final_report['available_limit_cents'] == after['available_limit_cents']
    assert sum(row['credit_cents'] for row in final_report['invoices']) - sum(row['credit_cents'] for row in after['invoices']) == 1200
    print('APROVADO: lote válido de 1200 parcelas confirmado sem duplicação')

    cash = json.loads(request(other+'/accounts', 201, dict(request_key='conta-negativo-editavel-qa',
        name='Conta editável QA', amount='10', initial_day='2026-11-01', account_type='unclassified'), second_cookie)[0])['id']
    account_list = lambda: json.loads(request(other+'/accounts', 200, cookie=second_cookie)[0])
    cash_before = next(row for row in account_list() if row['id']==cash)
    movement_path = other+'/movements'
    movement = dict(request_key='realizado-negativo-qa', account_id=cash, kind='expense',
                    description='Despesa acima do saldo', amount='12', day='2026-11-07')
    earlier = json.loads(request(movement_path, 400, dict(movement, day='2026-10-01'), second_cookie)[0])
    assert 'senha' not in earlier['error'] and 'saldo inicial' in earlier['error'].lower(), earlier
    # r71: saldo negativo é aviso; o lançamento grava na primeira tentativa.
    realized_negative = dict(movement)
    saved = request(movement_path, 201, realized_negative, second_cookie)[0]
    assert request(movement_path, 201, realized_negative, second_cookie)[0] == saved
    assert next(row for row in account_list() if row['id']==cash)['cents'] == -200
    edit_path = other+'/account-edit'
    account_edit = dict(request_key='editar-saldo-inicial-qa', account_id=cash, name='Conta renomeada QA',
                        amount='5', initial_day='2026-10-01', account_type='unclassified',
                        expected_account=cash_before['account_stamp'])
    request(edit_path, 401, account_edit, cookie)
    invalid_date = json.loads(request(edit_path, 400, dict(account_edit, initial_day='2026-11-08'), second_cookie)[0])
    assert 'data inicial' in invalid_date['error'].lower()
    edit_action = dict(account_edit)
    edited_account = request(edit_path, 200, edit_action, second_cookie)[0]
    assert request(edit_path, 200, edit_action, second_cookie)[0] == edited_account
    cash_after = next(row for row in account_list() if row['id']==cash)
    assert (cash_after['name'], cash_after['initial_cents'], cash_after['initial_day'], cash_after['cents']) == (
        'Conta renomeada QA', 500, '2026-10-01', -700)
    request(edit_path, 400, dict(edit_action, request_key='editar-saldo-desatualizado-qa'), second_cookie)
    ledger = json.loads(request(other+'/statement/2026-11', 200, cookie=second_cookie, query=f'account_id={cash}')[0])
    assert len([row for row in ledger['rows'] if row['description']==movement['description']]) == 1
    print('APROVADO: realizado com saldo negativo e edição de conta com data, saldo, confirmação e histórico preservados')

    # Keep all import writes after the balance-sensitive regression assertions.
    # This is an isolated fictitious SQLCipher workspace, never user data.
    import_url = own + '/imports'
    import_root = dict(request_key='categoria-importacao-raiz-qa',name='Categoria importação QA',kind='expense')
    created_category, _ = request(own+'/categories',201,import_root,cookie)
    import_categories = json.loads(request(own+'/categories',200,cookie=cookie)[0])
    import_parent = next(item['id'] for item in import_categories if item['name']==import_root['name'])
    assert json.loads(created_category)['id'] == import_parent
    import_child = dict(request_key='categoria-importacao-sub-qa',name='Subcategoria importação QA',
                        kind='expense',parent_id=import_parent)
    request(own+'/categories',201,import_child,cookie)
    import_contact = dict(request_key='contato-importacao-qa',name='Contato importação QA')
    request(own+'/contacts',401,import_contact,second_cookie)
    created_contact, _ = request(own+'/contacts',201,import_contact,cookie)
    repeated_contact, _ = request(own+'/contacts',201,import_contact,cookie)
    assert json.loads(created_contact)['id'] == json.loads(repeated_contact)['id']
    import_method = dict(request_key='meio-importacao-qa',name='Meio importação QA',kinds=['expense'])
    request(own+'/payment-methods',401,import_method,second_cookie)
    created_method, _ = request(own+'/payment-methods',201,import_method,cookie)
    repeated_method, _ = request(own+'/payment-methods',201,import_method,cookie)
    assert json.loads(created_method)['id'] == json.loads(repeated_method)['id']
    request(own+'/payment-methods',400,dict(import_method,request_key='meio-importacao-tipo-invalido',kinds=['invalido']),cookie)
    csv_rows = 'data;tipo;conta;descricao;valor;conta_destino;categoria;subcategoria;pessoa;meio;id_externo;estado\n2026-11-01;transferencia;Conta ficticia QA;Transferencia importada QA;5,00;Segunda conta QA;Invalida;Invalida;Invalida;Invalido;transferencia-importada-qa;confirmado\n2026-11-02;despesa;Conta ficticia QA;Despesa importada QA;1,25;;Categoria importação QA;Subcategoria importação QA;Contato importação QA;Meio importação QA;despesa-importada-qa;confirmado\n'
    import_payload = {'filename':'qa-importacao.csv', 'content':b64encode(csv_rows.encode('utf-8')).decode('ascii'),
                      'source':'qa-importacao-web', 'default_account_id':None}
    request(import_url + '/preview', 401, import_payload, second_cookie)
    future_csv = csv_rows.replace('2026-11-01', '2099-01-01', 1)
    future = json.loads(request(import_url + '/preview', 200, dict(import_payload,
        content=b64encode(future_csv.encode('utf-8')).decode('ascii')), cookie)[0])
    assert future['rows'][0]['error_field']=='day' and future['rows'][0]['errors']==[
        'A data deve ser hoje ou anterior.'], future['rows'][0]
    preview = json.loads(request(import_url + '/preview', 200, import_payload, cookie)[0])
    assert len(preview['rows']) == 2 and all(not row['errors'] for row in preview['rows']), preview
    assert any('Transferência:' in notice for notice in preview['rows'][0]['notices'])
    assert preview['rows'][1]['classification']=='Categoria importação QA / Subcategoria importação QA'
    assert preview['rows'][1]['contact']=='Contato importação QA' and preview['rows'][1]['method']=='Meio importação QA'
    commit = {'preview_id':preview['preview_id'], 'lines':[2,3], 'allow_duplicates':False}
    before_import = json.loads(request(statement, 200, cookie=cookie)[0])['summary']
    imported = json.loads(request(import_url + '/commit', 201, commit, cookie)[0])
    assert json.loads(request(import_url + '/commit', 201, commit, cookie)[0]) == imported
    assert json.loads(request(import_url + '/result', 200, cookie=cookie,
                              query='preview_id=' + preview['preview_id'])[0]) == imported
    request(import_url + '/result', 401, cookie=second_cookie,
            query='preview_id=' + preview['preview_id'])
    after_import = json.loads(request(statement, 200, cookie=cookie)[0])
    assert sorted(row['cents'] for row in after_import['rows']
                  if row['is_transfer'] and row['description']=='Transferencia importada QA') == [-500,500]
    assert after_import['summary']['final'] == before_import['final'] - 125
    print('APROVADO: importacao HTTP em SQLCipher ficticio; classificacao de transferencia ignorada, resultado isolado e reenvio idempotente')

    expiring = json.loads(request(import_url + '/preview', 200, import_payload, cookie)[0])
    with closing(store.connect(folder / 'financeiro.sqlite3', finance_key)) as db, db:
        db.execute('UPDATE web_import_previews SET expires_at=0 WHERE id=?', (expiring['preview_id'],))
    request(import_url + '/commit', 400,
            {'preview_id':expiring['preview_id'], 'lines':[2], 'allow_duplicates':False}, cookie)
    assert request(import_url + '/result', 404, cookie=cookie,
                   query='preview_id=' + expiring['preview_id'])[0]
    oversized = {'filename':'qa-importacao.csv', 'content':'A' * (3 * 1024 * 1024), 'source':'qa'}
    too_large = json.loads(request(import_url + '/preview', 413, oversized, cookie)[0])
    assert too_large['code']=='302'
    print('APROVADO: expiracao da previa e limite de corpo da importacao')

    comparison_csv = ('data;tipo;conta;descricao;valor;estado;data_conferencia;id_externo\n'
                      '2026-01-04;despesa;Conta ficticia QA;Realizado editado QA;10,00;conciliado;2026-01-05;qa-conferencia-1\n')
    comparison_payload = {'filename':'qa-comparacao.csv',
        'content':b64encode(comparison_csv.encode('utf-8')).decode('ascii'),
        'source':'qa-comparacao-web', 'default_account_id':None}
    before = json.loads(request(own + '/statement/2026-01', 200, cookie=cookie)[0])['summary']
    compared = json.loads(request(import_url + '/preview', 200, comparison_payload, cookie)[0])
    row = compared['rows'][0]
    assert row['requires_reconciliation'] and not row['errors'], row
    request(import_url + '/candidates', 401,
            {'preview_id':compared['preview_id'],'line':2,'window_days':3}, second_cookie)
    request(other + '/imports/candidates', 400,
            {'preview_id':compared['preview_id'],'line':2,'window_days':3}, second_cookie)
    report = json.loads(request(import_url + '/candidates', 200,
        {'preview_id':compared['preview_id'],'line':2,'window_days':3}, cookie)[0])
    match = next(candidate for candidate in report['candidates'] if candidate['reference']=='m:1')
    with closing(store.connect(folder / 'financeiro.sqlite3', finance_key, readonly=True)) as db:
        assert db.execute('SELECT state FROM lifecycle_entries WHERE movement_id=1').fetchone() == (2,)
    conference = {'line':2,'reference':match['reference'],'signature':match['signature'],
                  'window_days':3,'checked':True,'reconciled_day':'2026-01-05'}
    decision = {'preview_id':compared['preview_id'],'lines':[2],'allow_duplicates':False,
                'confirm_reconciliation':True,'conference_choices':[conference]}
    outcome = json.loads(request(import_url + '/commit', 201, decision, cookie)[0])
    assert outcome['conferenced_count'] == 1 and outcome['records'][0]['action'] == 'linked_reconciled'
    assert json.loads(request(import_url + '/commit', 201, decision, cookie)[0]) == outcome
    after = json.loads(request(own + '/statement/2026-01', 200, cookie=cookie)[0])
    assert after['summary'] == before
    with closing(store.connect(folder / 'financeiro.sqlite3', finance_key)) as db:
        reconciled_entry = db.execute('SELECT state,reconciled_day FROM lifecycle_entries WHERE movement_id=1').fetchone()
    assert reconciled_entry == (3,'2026-01-05'), reconciled_entry
    print('APROVADO: comparacao escolhida manualmente, conciliacao explicita, idempotencia e saldo preservado')

    pix = json.loads(request(own + '/payment-methods', 201,
        {'request_key':'meio-pix-recorrencia-qa','name':'Pix QA','kinds':['transfer']}, cookie)[0])['id']
    deletable = json.loads(request(own + '/planned', 201,
        {'request_key':'previsto-exclusao-qa','account_id':1,'kind':'expense',
         'description':'Previsto para exclusao QA','amount':'2','expected_day':'2026-11-20'}, cookie)[0])
    delete_path = own + '/delete-entry'
    delete = {'request_key':'excluir-previsto-qa','entry_id':deletable['id'],
              'expected_revision':deletable['revision'],'deleted':True}
    request(delete_path, 401, delete, second_cookie)
    removed = request(delete_path, 200, delete, cookie)[0]
    assert request(delete_path, 200, delete, cookie)[0] == removed
    trash = json.loads(request(own + '/deleted', 200, cookie=cookie)[0])
    assert any(row['id']==deletable['id'] for row in trash['rows'])
    request(own + '/deleted', 401, cookie=second_cookie)
    assert not any(row['description']=='Previsto para exclusao QA' for row in
                   json.loads(request(statement, 200, cookie=cookie)[0])['rows'])
    request(delete_path, 400, dict(delete, request_key='excluir-versao-antiga-qa'), cookie)
    restored = dict(delete, request_key='restaurar-previsto-qa', expected_revision=deletable['revision']+1, deleted=False)
    request(delete_path, 200, restored, cookie)
    assert not any(row['id']==deletable['id'] for row in json.loads(request(own + '/deleted', 200, cookie=cookie)[0])['rows'])
    assert any(row['description']=='Previsto para exclusao QA' for row in
               json.loads(request(statement, 200, cookie=cookie)[0])['rows'])
    paid = json.loads(request(own + '/movements', 201,
        {'request_key':'despesa-exclusao-qa','account_id':1,'kind':'expense',
         'description':'Despesa para exclusao QA','amount':'1','day':'2026-11-07'}, cookie)[0])
    paid_delete = dict(delete, request_key='excluir-realizado-qa', entry_id=paid['id'], expected_revision=paid['revision'])
    before_paid = json.loads(request(statement, 200, cookie=cookie)[0])['summary']['final']
    request(delete_path, 200, paid_delete, cookie)
    assert json.loads(request(statement, 200, cookie=cookie)[0])['summary']['final'] == before_paid+100
    request(delete_path, 200, dict(paid_delete, request_key='restaurar-realizado-qa',
        expected_revision=paid['revision']+1,deleted=False), cookie)
    assert json.loads(request(statement, 200, cookie=cookie)[0])['summary']['final'] == before_paid
    transferred = json.loads(request(own + '/movements', 201,
        {'request_key':'transferencia-exclusao-qa','account_id':1,'destination_id':2,'kind':'transfer',
         'description':'Transferencia para exclusao QA','amount':'3','day':'2026-11-07'}, cookie)[0])
    before_src = json.loads(request(statement, 200, cookie=cookie, query='account_id=1')[0])['summary']['final']
    before_dst = json.loads(request(statement, 200, cookie=cookie, query='account_id=2')[0])['summary']['final']
    del_transfer = dict(delete, request_key='excluir-transferencia-qa', entry_id=transferred['id'],
                        expected_revision=transferred['revision'])
    result = json.loads(request(delete_path, 200, del_transfer, cookie)[0])
    assert json.loads(request(statement, 200, cookie=cookie, query='account_id=1')[0])['summary']['final'] == before_src+300
    assert json.loads(request(statement, 200, cookie=cookie, query='account_id=2')[0])['summary']['final'] == before_dst-300
    request(delete_path, 200, dict(del_transfer, request_key='restaurar-transferencia-qa',
            expected_revision=result['revision'],deleted=False), cookie)
    assert json.loads(request(statement, 200, cookie=cookie, query='account_id=1')[0])['summary']['final'] == before_src
    assert json.loads(request(statement, 200, cookie=cookie, query='account_id=2')[0])['summary']['final'] == before_dst
    guard_account = json.loads(request(path, 201, {'request_key':'conta-exclusao-alerta-qa',
        'name':'Conta alerta exclusao QA','amount':'0','initial_day':'2026-01-01','account_type':'unclassified'}, cookie)[0])['id']
    income = json.loads(request(own + '/movements', 201, {'request_key':'receita-exclusao-alerta-qa',
        'account_id':guard_account,'kind':'income','description':'Receita QA','amount':'100','day':'2026-11-07'}, cookie)[0])
    request(own + '/movements', 201, {'request_key':'despesa-exclusao-alerta-qa',
        'account_id':guard_account,'kind':'expense','description':'Despesa QA','amount':'100','day':'2026-11-07'}, cookie)
    income_delete = {'request_key':'excluir-receita-alerta-qa','entry_id':income['id'],
                     'expected_revision':income['revision'],'deleted':True}
    # r71: excluir com saldo negativo é aviso; grava na primeira tentativa.
    approved_delete = dict(income_delete)
    result = request(delete_path, 200, approved_delete, cookie)[0]
    assert request(delete_path, 200, approved_delete, cookie)[0] == result
    assert json.loads(request(statement, 200, cookie=cookie, query=f'account_id={guard_account}')[0])['summary']['final'] == -10000
    request(delete_path, 200, dict(income_delete, request_key='restaurar-receita-alerta-qa',
        expected_revision=json.loads(result)['revision'],deleted=False), cookie)
    print('APROVADO: exclusao e restauracao de avulsos preservam identidade, saldo e isolamento')

    negative_series = dict(transfer_series, request_key='serie-negativa-confirmacao-qa', amount='99999',
                           payment_method_id=pix)
    negative_id = json.loads(request(route, 201, negative_series, cookie)[0])['id']
    negative_detail = json.loads(request(own + f'/occurrence/transfer/{negative_id}/1', 200, cookie=cookie)[0])
    negative = dict(request_key='realizar-transferencia-negativa-qa', recurrence_id=negative_id,
                    number=1, occurrence_kind='transfer', kind='transfer', destination_id=2,
                    account_id=1, description='Transferencia QA', amount='99999', day='2026-11-07', payment_method_id=pix,
                    expected_revision=negative_detail['revision'], occurrence_signature=negative_detail['occurrence_signature'])
    # r71: realizar com saldo negativo é aviso; grava na primeira tentativa.
    approved = dict(negative)
    saved_negative = request(realize_url, 200, approved, cookie)[0]
    assert request(realize_url, 200, approved, cookie)[0] == saved_negative
    assert json.loads(saved_negative)['state'] == 2 and json.loads(saved_negative)['payment_method_id'] == pix
    print('APROVADO: transferencia recorrente com saldo negativo exige confirmacao e nao duplica')

    paid_series = dict(series, request_key='serie-inicial-realizada-qa', kind='income',
                       category_id=None, amount='2', day='2026-11-07', first_paid=True)
    paid_result = request(route, 201, paid_series, cookie)[0]
    assert request(route, 201, paid_series, cookie)[0] == paid_result
    paid_id = json.loads(paid_result)['id']
    paid_first = json.loads(request(own + f'/occurrence/income/{paid_id}/1', 200, cookie=cookie)[0])
    paid_second = json.loads(request(own + f'/occurrence/income/{paid_id}/2', 200, cookie=cookie)[0])
    assert paid_first['state'] == 2 and paid_second['state'] == 1
    assert paid_first['id'] is None
    paid_removal = dict(request_key='excluir-primeira-serie-realizada-qa', recurrence_id=paid_id,
                        number=1, occurrence_kind='income', occurrence_signature=paid_first['occurrence_signature'],
                        expected_revision=paid_first['revision'])
    paid_before = json.loads(request(statement, 200, cookie=cookie)[0])['summary']['final']
    # r71: saldo negativo é aviso; grava na primeira tentativa.
    assert json.loads(request(own + f'/occurrence/income/{paid_id}/1', 200, cookie=cookie)[0])['id'] is None
    paid_approved = dict(paid_removal)
    removed_raw = request(own+'/delete-occurrence', 200, paid_approved, cookie)[0]
    assert request(own+'/delete-occurrence', 200, paid_approved, cookie)[0] == removed_raw
    removed_paid = json.loads(removed_raw)
    assert json.loads(request(statement, 200, cookie=cookie)[0])['summary']['final'] == paid_before - 200
    assert json.loads(request(own + f'/occurrence/income/{paid_id}/2', 200, cookie=cookie)[0])['state'] == 1
    request(delete_path, 200, dict(request_key='restaurar-primeira-serie-realizada-qa', entry_id=removed_paid['id'],
            expected_revision=removed_paid['revision'], deleted=False), cookie)
    assert json.loads(request(statement, 200, cookie=cookie)[0])['summary']['final'] == paid_before
    assert paid_second['id'] is None
    pending_delete = dict(request_key='excluir-ocorrencia-virtual-qa', recurrence_id=paid_id,
        number=2, occurrence_kind='income', occurrence_signature=paid_second['occurrence_signature'],
        expected_revision=paid_second['revision'])
    request(own+'/delete-occurrence', 401, pending_delete, second_cookie)
    deleted_virtual = json.loads(request(own+'/delete-occurrence', 200, pending_delete, cookie)[0])
    assert deleted_virtual['deleted'] is True
    assert json.loads(request(own+'/delete-occurrence', 200, pending_delete, cookie)[0]) == deleted_virtual
    assert json.loads(request(own + f'/occurrence/income/{paid_id}/1', 200, cookie=cookie)[0])['state'] == 2
    request(delete_path, 200, dict(request_key='restaurar-ocorrencia-virtual-qa', entry_id=deleted_virtual['id'],
        expected_revision=deleted_virtual['revision'], deleted=False), cookie)
    assert not json.loads(request(own + f'/occurrence/income/{paid_id}/2', 200, cookie=cookie)[0])['deleted']
    print('APROVADO: exclusao e restauracao de ocorrencia virtual sem alterar a serie')
    print('APROVADO: serie inicia realizada e preserva ocorrencia seguinte prevista')
    paid_transfer = dict(transfer_series, request_key='serie-transferencia-realizada-qa', amount='3',
                         day='2026-11-07', first_paid=True)
    # r71: saldo negativo é aviso; grava na primeira tentativa.
    approved_transfer = dict(paid_transfer)
    result = request(route, 201, approved_transfer, cookie)[0]
    assert request(route, 201, approved_transfer, cookie)[0] == result
    paid_transfer_id = json.loads(result)['id']
    first = json.loads(request(own + f'/occurrence/transfer/{paid_transfer_id}/1', 200, cookie=cookie)[0])
    second = json.loads(request(own + f'/occurrence/transfer/{paid_transfer_id}/2', 200, cookie=cookie)[0])
    assert first['state'] == 2 and second['state'] == 1
    assert first['id'] is None
    legacy_transfer_delete = dict(request_key='excluir-primeira-transferencia-serie-qa', recurrence_id=paid_transfer_id,
        number=1, occurrence_kind='transfer', occurrence_signature=first['occurrence_signature'], expected_revision=first['revision'])
    previous_source = json.loads(request(statement, 200, cookie=cookie, query='account_id=1')[0])['summary']['final']
    previous_target = json.loads(request(statement, 200, cookie=cookie, query='account_id=2')[0])['summary']['final']
    deleted_first_transfer = json.loads(request(own+'/delete-occurrence', 200, legacy_transfer_delete, cookie)[0])
    assert json.loads(request(statement, 200, cookie=cookie, query='account_id=1')[0])['summary']['final'] == previous_source+300
    assert json.loads(request(statement, 200, cookie=cookie, query='account_id=2')[0])['summary']['final'] == previous_target-300
    transfer_restore = dict(request_key='restaurar-primeira-transferencia-serie-qa', entry_id=deleted_first_transfer['id'],
        expected_revision=deleted_first_transfer['revision'], deleted=False)
    # r71: saldo negativo é aviso; grava na primeira tentativa.
    request(delete_path, 200, dict(transfer_restore), cookie)
    assert json.loads(request(statement, 200, cookie=cookie, query='account_id=1')[0])['summary']['final'] == previous_source
    assert json.loads(request(statement, 200, cookie=cookie, query='account_id=2')[0])['summary']['final'] == previous_target
    print('APROVADO: transferencia recorrente iniciada realizada e proxima prevista')
    first = json.loads(saved_negative)
    deletion_series_id = negative_id
    second = json.loads(request(own + f'/occurrence/transfer/{deletion_series_id}/2', 200, cookie=cookie)[0])
    removal = dict(request_key='excluir-transferencia-serie-qa', entry_id=first['id'],
                   expected_revision=first['revision'], deleted=True)
    removed_series = json.loads(request(delete_path, 200, removal, cookie)[0])
    trash = json.loads(request(own + '/deleted', 200, cookie=cookie)[0])
    assert any(row['id'] == first['id'] for row in trash['rows'])
    assert json.loads(request(own + f'/occurrence/transfer/{deletion_series_id}/2', 200, cookie=cookie)[0]) == second
    restore_series = dict(request_key='restaurar-transferencia-serie-qa', entry_id=first['id'],
                          expected_revision=removed_series['revision'], deleted=False)
    # r71: saldo negativo é aviso; grava na primeira tentativa.
    restored_series = json.loads(request(delete_path, 200,
        dict(restore_series), cookie)[0])
    assert restored_series['deleted'] is False
    print('APROVADO: exclusao e restauracao de transferencia recorrente realizada preservam proxima ocorrencia')
    paid_expense = dict(series, request_key='serie-despesa-realizada-qa', amount='2',
                        day='2026-11-07', first_paid=True)
    # r71: saldo negativo é aviso; grava na primeira tentativa.
    approved_expense = dict(paid_expense)
    expense_result = request(route, 201, approved_expense, cookie)[0]
    assert request(route, 201, approved_expense, cookie)[0] == expense_result
    expense_id = json.loads(expense_result)['id']
    first = json.loads(request(own + f'/occurrence/expense/{expense_id}/1', 200, cookie=cookie)[0])
    second = json.loads(request(own + f'/occurrence/expense/{expense_id}/2', 200, cookie=cookie)[0])
    assert first['state'] == 2 and second['state'] == 1
    print('APROVADO: despesa recorrente realizada exige confirmação se reduz saldo negativo')

    before_card_edit = json.loads(request(other + f'/card-purchases/{card_id}', 200, cookie=second_cookie)[0])
    edit_card = dict(request_key='editar-cadastro-cartao-qa',card_id=card_id,name='Cartão editado QA',
        payment_account_id=bank,limit='1200,50',closing_day=8,due_day=18,closing_policy='next')
    request(other+'/card-edit-preview',401,edit_card,cookie)
    edit_quote = json.loads(request(other+'/card-edit-preview',200,edit_card,second_cookie)[0])
    edit_command = dict(edit_card,expected_signature=edit_quote['signature'])
    edit_result = request(other+'/card-edit',200,edit_command,second_cookie)[0]
    assert request(other+'/card-edit',200,edit_command,second_cookie)[0] == edit_result
    saved_card = next(row for row in json.loads(request(other+'/cards',200,cookie=second_cookie)[0]) if row['id']==card_id)
    assert (saved_card['name'],saved_card['limit_cents'],saved_card['closing_day'],saved_card['due_day']) == ('Cartão editado QA',120050,8,18)
    assert json.loads(request(other + f'/card-purchases/{card_id}',200,cookie=second_cookie)[0]) == before_card_edit
    print('APROVADO: cadastro de cartao editado com isolamento e compras preservadas')
    archive_bank = dict(request_key='arquivar-banco-vinculado-qa',account_id=bank,active=False,expected_active=True)
    request(other+'/account-archive',401,archive_bank,cookie)
    request(other+'/account-archive',400,archive_bank,second_cookie)
    archive_card = dict(request_key='arquivar-cartao-qa',account_id=saved_card['account_id'],active=False,expected_active=True)
    request(other+'/account-archive',200,archive_card,second_cookie)
    assert not next(row for row in json.loads(request(other+'/cards',200,cookie=second_cookie)[0]) if row['id']==card_id)['active']
    request(other+'/account-archive',200,dict(archive_card,request_key='reativar-cartao-qa',active=True,expected_active=False),second_cookie)
    assert json.loads(request(other + f'/card-purchases/{card_id}',200,cookie=second_cookie)[0]) == before_card_edit
    methods_catalog = json.loads(request(other+'/payment-methods',200,cookie=second_cookie)[0])
    archive_method = dict(request_key='arquivar-meio-qa',method_id=methods_catalog[0]['id'],archived=True)
    request(other+'/payment-method-archive',401,archive_method,cookie)
    request(other+'/payment-method-archive',200,archive_method,second_cookie)
    assert next(row for row in json.loads(request(other+'/payment-methods',200,cookie=second_cookie)[0]) if row['id']==archive_method['method_id'])['archived']
    request(other+'/payment-method-archive',200,dict(archive_method,request_key='reativar-meio-qa',archived=False),second_cookie)
    print('APROVADO: inativacao de cartao e meio, vinculos bancarios protegidos e historico preservado')
    target = next(row for row in json.loads(request(other + f'/card-purchases/{card_id}', 200, cookie=second_cookie)[0])['rows'] if row['id'] == purchase_to_credit)
    deletion = dict(request_key='excluir-compra-com-creditos-qa', purchase_id=purchase_to_credit,
                    expected_revision=target['entry']['revision'], reason='Compra fictícia incorreta')
    request(other+'/card-purchase-delete-preview', 401, deletion, cookie)
    quote = json.loads(request(other+'/card-purchase-delete-preview', 200, deletion, second_cookie)[0])
    assert quote['canceled_credit_count'] >= 1
    command = dict(deletion, expected_signature=quote['signature'])
    raw_deleted = request(other+'/card-purchase-delete', 201, command, second_cookie)[0]
    assert json.loads(raw_deleted)['deleted'] is True
    assert request(other+'/card-purchase-delete', 201, command, second_cookie)[0] == raw_deleted
    assert all(row['id'] != purchase_to_credit for row in json.loads(request(other + f'/card-purchases/{card_id}', 200, cookie=second_cookie)[0])['rows'])
    report = json.loads(request(other + f'/card-invoices/{card_id}', 200, cookie=second_cookie)[0])
    assert report['balance_cents'] == quote['projected_balance_cents']
    assert report['available_limit_cents'] == quote['projected_available_cents']
    print('APROVADO: exclusao de compra com creditos, isolamento, fatura e reenvio')
    # Lote de cartões independente dos totais usados nas provas anteriores.
    bank_new=json.loads(request(other+'/accounts',201,dict(request_key='banco-lote-10026',name='Banco lote QA',amount='1000',initial_day='2026-01-01',account_type='unclassified'),second_cookie)[0])['id']
    card_data=dict(request_key='cartao-lote-10026',name='Cartão lote QA',payment_account_id=bank_new,limit='1000',initial_balance='0',initial_day='2026-01-01',opening_due='',closing_day=10,due_day=20,closing_policy='next')
    card_quote=json.loads(request(other+'/card-preview',200,card_data,second_cookie)[0])
    batch_card=json.loads(request(other+'/cards',201,dict(card_data,expected_signature=card_quote['signature']),second_cookie)[0])['card_id']
    member_data=dict(request_key='dependente-lote-qa',card_id=batch_card,name='Dependente lote QA',kind='dependent',active=True,expected_revision=0,member_id=None,holder_id=None)
    request(other+'/card-member-save',401,member_data,cookie)
    batch_member=json.loads(request(other+'/card-member-save',201,member_data,second_cookie)[0])['member_id']
    purchase_data=dict(request_key='compra-lote-10026',card_id=batch_card,member_id=batch_member,description='Médico lote QA',purchased='2026-03-01',amount='60',installments=2,realize=False,category_id=None)
    purchase_quote=json.loads(request(other+'/card-purchase-preview',200,purchase_data,second_cookie)[0])
    batch_pid=json.loads(request(other+'/card-purchases',201,dict(purchase_data,expected_signature=purchase_quote['signature']),second_cookie)[0])['purchase_id']
    detail=json.loads(request(other+f'/card-purchase/{batch_pid}',200,cookie=second_cookie)[0]);assert detail['member_id']==batch_member
    edit_data=dict(request_key='editar-lote-10026',purchase_id=batch_pid,expected_revision=detail['entry']['revision'],description='Médico lote QA editado',amount='80',day='2026-03-01',state='confirmed',installments=2,category_id=None,member_id=batch_member)
    request(other+'/card-purchase-edit-preview',401,edit_data,cookie)
    edit_quote=json.loads(request(other+'/card-purchase-edit-preview',200,edit_data,second_cookie)[0]);assert edit_quote['projected_balance_cents']==-8000
    command=dict(edit_data,expected_signature=edit_quote['signature'],confirm_limit_exceeded=False)
    request(other+'/card-purchase-edit',401,command,cookie)
    saved=request(other+'/card-purchase-edit',200,command,second_cookie)[0];assert request(other+'/card-purchase-edit',200,command,second_cookie)[0]==saved
    detail=json.loads(request(other+f'/card-purchase/{batch_pid}',200,cookie=second_cookie)[0]);assert detail['entry']['cents']==8000 and detail['entry']['realized']
    invoice_view=json.loads(request(other+f'/card-statement/{batch_card}',200,cookie=second_cookie,query='month=2026-03&q=medico&state=confirmed&order=desc')[0])
    assert len(invoice_view['rows'])==1 and invoice_view['rows'][0]['cents']==-4000 and invoice_view['member_totals'][0]['id']==batch_member
    close_data=dict(request_key='fechar-lote-10026',card_id=batch_card,invoice_due='2026-03-20',state='closed',reason='Fatura conferida QA')
    request(other+'/card-invoice-close-preview',401,close_data,cookie)
    close_quote=json.loads(request(other+'/card-invoice-close-preview',200,close_data,second_cookie)[0])
    request(other+'/card-invoice-close',201,dict(close_data,expected_signature=close_quote['signature']),second_cookie)
    invoices=json.loads(request(other+f'/card-invoices/{batch_card}',200,cookie=second_cookie)[0]);assert next(r for r in invoices['invoices'] if r['due']=='2026-03-20')['closed'] and invoices['balance_cents']==-8000
    reopen=dict(close_data,request_key='reabrir-lote-10026',state='open');rq=json.loads(request(other+'/card-invoice-close-preview',200,reopen,second_cookie)[0]);request(other+'/card-invoice-close',201,dict(reopen,expected_signature=rq['signature']),second_cookie)
    print('APROVADO: HTTP de edição, realização, portadores, fatura única, filtros, fechamento/reabertura, idempotência e isolamento.')
    detail=json.loads(request(other+f'/card-purchase/{batch_pid}',200,cookie=second_cookie)[0])
    conference=dict(request_key='conferir-card-lote-qa',purchase_id=batch_pid,expected_revision=detail['entry']['revision'],reconciled=True,day='2026-03-02',reason='Compra conferida QA')
    request(other+'/card-conference',401,conference,cookie)
    request(other+'/card-conference',201,conference,second_cookie)
    detail=json.loads(request(other+f'/card-purchase/{batch_pid}',200,cookie=second_cookie)[0]);assert detail['entry']['state']==3
    request(other+'/card-conference',201,dict(conference,request_key='desfazer-card-lote-qa',expected_revision=detail['entry']['revision'],reconciled=False),second_cookie)
    initial_data=dict(purchase_data,request_key='parcela-inicial-http-qa',description='Inicial HTTP QA',purchased='2026-06-01',amount='100',installments=3,first_installment=2)
    iq=json.loads(request(other+'/card-purchase-preview',200,initial_data,second_cookie)[0]);assert sum(r['cents'] for r in iq['allocations'])==6666
    ipid=json.loads(request(other+'/card-purchases',201,dict(initial_data,expected_signature=iq['signature']),second_cookie)[0])['purchase_id']
    detail=json.loads(request(other+f'/card-purchase/{ipid}',200,cookie=second_cookie)[0]);assert detail['first_installment']==2 and detail['entry']['cents']==6666
    fixed=dict(request_key='recorrente-card-http-qa',card_id=batch_card,member_id=batch_member,description='Fixa HTTP QA',purchased='2026-04-01',amount='10',count=3,frequency='month',interval=1,realize=True,category_id=None)
    request(other+'/card-recurring-preview',401,fixed,cookie)
    fq=json.loads(request(other+'/card-recurring-preview',200,fixed,second_cookie)[0]);assert len(fq['rows'])==3
    command=dict(fixed,expected_signature=fq['signature']);saved=request(other+'/card-recurring',201,command,second_cookie)[0];assert request(other+'/card-recurring',201,command,second_cookie)[0]==saved
    fixed_rows=json.loads(request(other+f'/card-statement/{batch_card}',200,cookie=second_cookie,query='month=2026-05&q=Fixa')[0]);assert len(fixed_rows['rows'])==1 and fixed_rows['rows'][0]['state']=='Previsto' and fixed_rows['rows'][0]['occurrence_number']==2
    print('APROVADO: HTTP de parcela inicial, recorrência finita, conferência/desfazer, isolamento e reenvio.')
    endless=dict(request_key='fixed-endless-http-qa',card_id=batch_card,member_id=batch_member,description='Sem fim HTTP QA',purchased='2026-01-31',amount='7.25',frequency='month',interval=1,realize=False,category_id=None)
    request(other+'/card-fixed-preview',401,endless,cookie)
    eq=json.loads(request(other+'/card-fixed-preview',200,endless,second_cookie)[0]);assert len(eq['rows'])==12
    ec=dict(endless,expected_signature=eq['signature']);er=request(other+'/card-fixed',201,ec,second_cookie)[0];assert request(other+'/card-fixed',201,ec,second_cookie)[0]==er
    sid=json.loads(er)['series_id']
    def fixed_statement(month,text='Sem fim'):
        return json.loads(request(other+f'/card-statement/{batch_card}',200,cookie=second_cookie,query='month='+month+'&q='+text)[0])
    fr=fixed_statement('2036-02');assert fr['summary']['planned_cents']==725 and fr['rows'][0]['number']==121
    request(other+f'/card-fixed-entry/{sid}/121',401,cookie=cookie)
    detail=json.loads(request(other+f'/card-fixed-entry/{sid}/121',200,cookie=second_cookie)[0]);assert detail['entry']['expected_day']=='2036-01-31'
    change=dict(request_key='fixed-edit-http-qa',series_id=sid,number=121,description='Sem fim editada HTTP QA',amount='8.25',day='2036-01-31',state='planned',member_id=batch_member,category_id=None)
    cq=json.loads(request(other+'/card-fixed-save-preview',200,change,second_cookie)[0]);command=dict(change,expected_signature=cq['signature'],confirm_limit_exceeded=False)
    result=request(other+'/card-fixed-save',201,command,second_cookie)[0];assert request(other+'/card-fixed-save',201,command,second_cookie)[0]==result
    changed=fixed_statement('2036-02');assert len(changed['rows'])==1 and changed['rows'][0]['occurrence_number']==121 and changed['rows'][0]['occurrence_total'] is None
    history=json.loads(request(other+f'/card-purchases/{batch_card}',200,cookie=second_cookie)[0]);assert any(r.get('occurrence_number')==121 for r in history['rows'])
    future=dict(change,request_key='fixed-future-http-qa',number=122,expected_revision=0,day='2036-02-29',description='Sem fim futuras HTTP QA',amount='9.25')
    fq=json.loads(request(other+'/card-fixed-series-edit-preview',200,future,second_cookie)[0]);assert fq['projection_start']=='2036-03-01'
    fc=dict(future,expected_signature=fq['signature'],confirm_limit_exceeded=False);request(other+'/card-fixed-series-edit',200,fc,second_cookie)
    assert fixed_statement('2036-03')['summary']['planned_cents']==925
    delete=dict(request_key='fixed-delete-http-qa',series_id=sid,number=122,reason='Excluir uma previsão fictícia')
    dq=json.loads(request(other+'/card-fixed-delete-preview',200,delete,second_cookie)[0]);dc=dict(delete,expected_signature=dq['signature']);request(other+'/card-fixed-delete',201,dc,second_cookie);request(other+'/card-fixed-delete',201,dc,second_cookie)
    assert not fixed_statement('2036-03')['rows'] and fixed_statement('2036-04')['summary']['planned_cents']==925
    print('APROVADO: HTTP série sem término, mês distante, edição individual/futuras, numeração, exclusão, isolamento e reenvio.')
    old_accounts = json.loads(request(own+'/accounts',200,cookie=cookie)[0])
    old_statement = json.loads(request(statement,200,cookie=cookie)[0])
    with closing(store.connect(folder/'financeiro.sqlite3',finance_key)) as db, db:
        for event in ('insert','update','delete'):
            db.execute('DROP TRIGGER IF EXISTS audit_payment_methods_'+event)
        db.execute('ALTER TABLE payment_methods DROP COLUMN archived')
        db.execute('CREATE TABLE qa_migration_payload(id INTEGER PRIMARY KEY,cents INTEGER NOT NULL)')
        db.execute('INSERT INTO qa_migration_payload VALUES(1,98765)')
        db.execute('UPDATE card_schema SET version=8 WHERE id=1')
    from card_purchase_edits import CardPurchaseEdits
    original_install=CardPurchaseEdits.install
    def corrupt_migration(db):
        original_install(db)
        db.execute('UPDATE qa_migration_payload SET cents=1 WHERE id=1')
    with patch('database_backend._registry',None),patch.object(CardPurchaseEdits,'install',side_effect=corrupt_migration):
        try:service.create_app()
        except RuntimeError as error:assert 'qa_migration_payload' in str(error)
        else:raise AssertionError('Migração alterou tabela fora da lista antiga sem recusar')
    with closing(store.connect(folder/'financeiro.sqlite3',finance_key)) as db:
        assert db.execute('SELECT cents FROM qa_migration_payload').fetchone()==(98765,)
        assert db.execute('SELECT version FROM card_schema WHERE id=1').fetchone()==(8,)
    with patch('database_backend._registry',None):
        app = service.create_app()
    assert json.loads(request(own+'/accounts',200,cookie=cookie)[0]) == old_accounts
    assert json.loads(request(statement,200,cookie=cookie)[0]) == old_statement
    assert json.loads(request(own+'/payment-methods',200,cookie=cookie)[0])
    assert list((folder/'schema-backups').glob('*.sqlite3'))
    print('APROVADO: migração confere todas as tabelas anteriores, recusa alteração fora da antiga lista, faz rollback e mantém backup cifrado; cadastros/extrato/saldo preservados')
    assert invites.revoke(credentials['email'])
    assert not invites.revoke(credentials['email'])
    request(path, 401, cookie=cookie)
    request('/api/beta/login', 401, credentials)

    prepared = []
    reg = BetaRegistration(identity, prepared.append, limit=12)
    email = 'corrida@example.invalid'
    expired = invites.issue(email, ttl=60)
    now[0] += 61
    def attempt(alias, token):
        try:
            reg.register(alias, password, accepted_notice=notice, invite=token)
            return True
        except AccessDenied:
            return False
    assert not attempt(email, expired)
    superseded = invites.issue(email)
    token = invites.issue(email)
    assert not attempt(email, superseded)
    assert not attempt('outro@example.invalid', token)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(attempt, email, token) for _ in range(2)]
        assert sorted(result.result() for result in attempts) == [False, True]
    assert len(prepared) == 1

    locked_email = 'pin-bloqueado@example.invalid'
    with patch('beta_invites.randbelow', return_value=7):
        pin = invites.issue(locked_email)
    assert pin == '0007'
    for wrong_pin in ('0000', '0001', '0002', '0003', '0004'):
        assert not attempt(locked_email, wrong_pin)
    reopened = BetaIdentity(store, state / 'identity.sqlite3', lambda: key, lambda: now[0])
    with reopened.transaction() as db:
        digest, attempts = db.execute('SELECT digest,failed_attempts FROM beta_invites WHERE email=?',
                                     (locked_email,)).fetchone()
        assert digest.startswith('pin:') and pin != digest and attempts == 5
    assert not attempt(locked_email, pin)
    with patch('beta_invites.randbelow', side_effect=[7, 8]):
        replacement = invites.issue(locked_email)
    assert replacement == '0008' and attempt(locked_email, replacement)
    print('APROVADO: PIN de quatro digitos, zero inicial, cinco erros persistentes e reemissao')

    email = 'pendente@example.invalid'
    token = invites.issue(email)
    def revoke_pending(workspace):
        assert invites.revoke(email)
    try:
        BetaRegistration(identity, revoke_pending, limit=12).register(email, password, accepted_notice=notice, invite=token)
    except RegistrationUnavailable:
        pass
    else:
        raise AssertionError('Revogacao durante cadastro permitiu ativacao')
    with identity.transaction() as db:
        assert db.execute('SELECT active,state FROM beta_users JOIN beta_registrations ON beta_users.id=user_id WHERE email=?', (email,)).fetchone() == (0, 'failed')
    print('APROVADO: WSGI, expiracao, reemissao, apelido, concorrencia e revogacao antes/depois da ativacao')


