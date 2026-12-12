"""1.0089 r2: resgate com bruto/IRRF/IOF/despesas, edição de provento sem bloqueio de duplicidade, aviso de provento
repetido, conta no Histórico do ativo e correção pelo Extrato (somente base fictícia)."""
import sys, os, json
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from io import BytesIO
candidate = Path(__file__).resolve().parent
sys.path[:0] = [str(candidate / 'runtime'), str(candidate), str(candidate.parents[2] / 'tmp/p32-persistencia-20261102/vendor')]
import serve_beta_guests as service
from beta_identity import BetaIdentity
from beta_invites import BetaInvites
from beta_registration import BetaRegistration


with TemporaryDirectory() as folder:
    root = Path(folder).resolve(); state = root / 'state'; state.mkdir()
    (root / 'beta-convidados.keys').write_bytes(token_bytes(64))
    os.environ.update(STATE_DIRECTORY=str(state), CREDENTIALS_DIRECTORY=str(root), TERAKRON_TEMPORARY_OWNER_EMAIL='first@example.invalid')
    service.STATE_ROOT = state; app = service.create_app()
    _, store, key, _ = service.startup(); identity = BetaIdentity(store, state / 'identity.sqlite3', lambda: key); invites = BetaInvites(identity)

    def req(path, expected=200, data=None, cookie='', query=''):
        body = json.dumps(data).encode() if data is not None else b''
        env = dict(HTTP_HOST='terakron.com.br', HTTP_ORIGIN='https://terakron.com.br', HTTP_COOKIE=cookie, PATH_INFO=path,
                   REQUEST_METHOD='POST' if data is not None else 'GET', CONTENT_LENGTH=str(len(body)), CONTENT_TYPE='application/json', QUERY_STRING=query)
        env.update({'wsgi.url_scheme': 'https', 'wsgi.input': BytesIO(body)})
        response = []; raw = b''.join(app(env, lambda status, headers: response.append((int(status[:3]), dict(headers)))))
        assert response[0][0] == expected, (path, response[0], raw)
        return json.loads(raw) if raw[:1] in (b'{', b'[') else raw

    credentials = dict(email='first@example.invalid', password='SeguraQA123!')
    app.api.registration.register(**credentials, accepted_notice=BetaRegistration.NOTICE_VERSION, invite=invites.issue(credentials['email']))
    env = dict(HTTP_HOST='terakron.com.br', HTTP_ORIGIN='https://terakron.com.br', PATH_INFO='/api/beta/login', REQUEST_METHOD='POST')
    body = json.dumps(credentials).encode(); headers = []
    raw = b''.join(app(dict(env, CONTENT_LENGTH=str(len(body)), CONTENT_TYPE='application/json', HTTP_COOKIE='',
                            **{'wsgi.url_scheme': 'https', 'wsgi.input': BytesIO(body)}), lambda s, h: headers.append(dict(h))))
    own = '/api/workspaces/' + json.loads(raw)['workspace']; cookie = headers[0]['Set-Cookie'].split(';')[0]

    def db_bound():
        return app.api.writes.finance.bound(cookie.split('=', 1)[1], own.rsplit('/', 1)[1])

    broker = req(own + '/accounts', 201, dict(request_key='qa-10089-r2-corretora', name='Corretora QA', amount='0', initial_day='2026-01-01', account_type='investment'), cookie)['id']
    other = req(own + '/accounts', 201, dict(request_key='qa-10089-r2-banco', name='Banco QA', amount='0', initial_day='2026-01-01', account_type='investment'), cookie)['id']
    fund = req(own + '/asset-add', 201, dict(request_key='qa-10089-r2-fundo', name='FUNDO QA RENDA FIXA', asset_class='Fundo'), cookie)['asset_id']
    fii = req(own + '/asset-add', 201, dict(request_key='qa-10089-r2-fii', name='FIIQ11', asset_class='FII', ticker='FIIQ11'), cookie)['asset_id']
    req(own + '/position-add', 201, dict(request_key='qa-10089-r2-pos', account=str(broker), asset=str(fund), day='2026-01-05', quantity='10', average_price='1000'), cookie)
    req(own + '/position-add', 201, dict(request_key='qa-10089-r2-pos-fii', account=str(broker), asset=str(fii), day='2026-01-05', quantity='100', average_price='10'), cookie)

    # 1) Resgate com bruto, IRRF, IOF e despesas: o líquido sai calculado e a composição fica guardada.
    base = dict(operation='redeem', account=str(broker), asset=str(fund), cash_account=str(broker), day='2026-02-03',
                settlement_day='2026-02-03', quantity='3.6351502', receipt='')
    plan = req(own + '/investment-disposal-preview', 200, dict(base, proceeds='', gross='5000.00', irrf='29.51', iof='0', other_costs=''), cookie)
    assert plan['cents'] == 497049 and plan['costs'] == dict(gross_cents=500000, irrf_cents=2951, iof_cents=0, other_costs_cents=0), plan
    wrong = req(own + '/investment-disposal-preview', 400, dict(base, proceeds='4980.00', gross='5000.00', irrf='29.51', iof='', other_costs=''), cookie)
    assert '4.970,49' in wrong['error'], wrong
    too_much = req(own + '/investment-disposal-preview', 400, dict(base, proceeds='', gross='10.00', irrf='10.00', iof='', other_costs=''), cookie)
    assert 'superar' in too_much['error'], too_much
    plain = req(own + '/investment-disposal-preview', 200, dict(base, proceeds='100.00'), cookie)
    assert 'costs' not in plain, 'sem bruto, o resgate continua como antes (só o líquido)'
    saved = req(own + '/investment-disposal', 201, dict(base, proceeds='', gross='5000.00', irrf='29.51', iof='0', other_costs='',
                cash_choice='create', settlement_revision=plan['revision'], request_key='qa-10089-r2-resgate'), cookie)
    with db_bound() as (db, _):
        assert db.execute('SELECT cents FROM lifecycle_entries WHERE id=?', (saved['entry_id'],)).fetchone()[0] == 497049
        assert db.execute('SELECT gross_cents,irrf_cents,iof_cents,other_costs_cents FROM investment_disposal_costs WHERE entry_id=?',
                          (saved['entry_id'],)).fetchone() == (500000, 2951, 0, 0)
    history = req(own + '/investment-review/historico/2026-02', cookie=cookie, query=f'asset={fund}')['operations']
    redeem = next(r for r in history if r.get('entry_id') == str(saved['entry_id']))
    assert redeem['account'] == broker and redeem['costs'] == dict(gross=500000, irrf=2951, iof=0, other=0), redeem
    assert all('account' in r for r in history), history
    print('APROVADO: resgate com bruto, IRRF, IOF e despesas; líquido calculado; composição e conta no Histórico do ativo.')

    # Editar o líquido do resgate mantém IRRF/IOF e o bruto acompanha.
    edit = dict(entry_id=str(saved['entry_id']), action='edit', values=dict(day='2026-02-03', settlement='2026-02-03', quantity='3.6351502', amount='4960.49', receipt=''))
    change = req(own + '/investment-operation-change-preview', 200, edit, cookie)
    req(own + '/investment-operation-change', 201, dict(edit, revision=change['revision'], reason='', confirm_reconciled=False, request_key='qa-10089-r2-edit-resgate'), cookie)
    with db_bound() as (db, _):
        assert db.execute('SELECT gross_cents,irrf_cents FROM investment_disposal_costs WHERE entry_id=?', (saved['entry_id'],)).fetchone() == (499000, 2951)

    # 2) Provento lançado errado (99,71) e o correto (17,29) já no Extrato: o aviso de duplicidade não bloqueia a edição.
    def payout(kind, cents_text, key):
        values = dict(payout_type=kind, asset=str(fii), day='2026-01-13', cash_account=str(broker), settlement_day='2026-01-20', proceeds=cents_text, receipt='')
        preview = req(own + '/investment-payout-preview', 200, values, cookie)
        result = req(own + '/investment-payout', 201, dict(values, cash_choice='create', settlement_revision=preview['revision'], request_key=key), cookie)
        return preview, result
    first_preview, wrong_payout = payout('yield', '99.71', 'qa-10089-r2-prov-errado')
    assert 'warnings' not in first_preview, first_preview
    second_preview, right_payout = payout('dividend', '17.29', 'qa-10089-r2-prov-certo')
    assert second_preview['warnings'] and 'Rendimento R$ 99,71' in second_preview['warnings'][0] and '20/01/2026' in second_preview['warnings'][0], second_preview
    fix = dict(entry_id=str(wrong_payout['entry_id']), action='edit',
               values=dict(day='2026-01-13', settlement='2026-01-20', quantity='', amount='17.29', receipt='', payout_type='yield'))
    plan = req(own + '/investment-operation-change-preview', 200, fix, cookie)
    assert any('mesma conta, data e valor' in w for w in plan['warnings']), plan
    with db_bound() as (db, _):
        before = db.execute('SELECT COUNT(*) FROM lifecycle_entries WHERE deleted=0').fetchone()[0]
    req(own + '/investment-operation-change', 201, dict(fix, revision=plan['revision'], reason='correção', confirm_reconciled=False, request_key='qa-10089-r2-prov-fix'), cookie)
    with db_bound() as (db, _):
        assert db.execute('SELECT COUNT(*) FROM lifecycle_entries WHERE deleted=0').fetchone()[0] == before, 'edição não cria lançamento'
        assert db.execute('SELECT cents FROM lifecycle_entries WHERE id=?', (wrong_payout['entry_id'],)).fetchone()[0] == 1729
        assert db.execute('SELECT cents FROM investment_payouts WHERE entry_id=?', (wrong_payout['entry_id'],)).fetchone()[0] == 1729
    print('APROVADO: edição de provento com outro lançamento igual vira aviso, salva no mesmo lançamento e não cria outro.')

    # 3) Excluir o provento a mais pela operação de origem (como o Extrato e Proventos B3 fazem agora).
    drop = dict(entry_id=str(wrong_payout['entry_id']), action='delete')
    plan = req(own + '/investment-operation-change-preview', 200, drop, cookie)
    req(own + '/investment-operation-change', 201, dict(drop, revision=plan['revision'], reason='', confirm_reconciled=False, request_key='qa-10089-r2-prov-drop'), cookie)
    with db_bound() as (db, _):
        assert db.execute('SELECT deleted FROM lifecycle_entries WHERE id=?', (wrong_payout['entry_id'],)).fetchone()[0] == 1
        from investment_entry_lock import locks
        lock = locks(db, [right_payout['entry_id'], saved['entry_id']])
        assert lock[right_payout['entry_id']]['operation_entry'] == right_payout['entry_id'] and lock[saved['entry_id']]['operation_entry'] == saved['entry_id'], lock
    statement = req(own + '/statement/2026-01', cookie=cookie)
    rows = [e for value in statement.values() if isinstance(value, list) for e in value if isinstance(e, dict) and e.get('investment_lock')]
    assert rows and all(e['investment_lock'].get('operation_entry') for e in rows), rows
    print('APROVADO: o Extrato recebe a operação de origem para corrigir/excluir; exclusão do provento a mais.')

    # 4) P_INV_EVENTOS_COBERTURA_01: aluguel BTC crédito e débito (eventos que não mudam a quantidade).
    stock = req(own + '/asset-add', 201, dict(request_key='qa-10089-r2-acao-btc', name='ACAO QA3', asset_class='Ação', ticker='ACQA3'), cookie)['asset_id']
    req(own + '/position-add', 201, dict(request_key='qa-10089-r2-pos-acao', account=str(broker), asset=str(stock), day='2026-01-05', quantity='50', average_price='20'), cookie)
    for kind, text, key in (('btc', '3.10', 'qa-10089-r2-btc-credito'), ('btc_debit', '0.45', 'qa-10089-r2-btc-debito')):
        values = dict(payout_type=kind, asset=str(stock), day='2026-02-02', cash_account=str(broker), settlement_day='2026-02-05', proceeds=text, receipt='')
        preview = req(own + '/investment-payout-preview', 200, values, cookie)
        done = req(own + '/investment-payout', 201, dict(values, cash_choice='create', settlement_revision=preview['revision'], request_key=key), cookie)
        with db_bound() as (db, _):
            kind_cash, cents = db.execute('SELECT kind,cents FROM lifecycle_entries WHERE id=?', (done['entry_id'],)).fetchone()
        assert (kind_cash, cents) == (('income', 310) if kind == 'btc' else ('expense', 45)), (kind, kind_cash, cents)
    with db_bound() as (db, _):
        from investment_payouts import list_rows
        rows = {r['payout_type']: r['cents'] for r in list_rows(db, '2026-02-01', '2026-02-28', None) if r['asset'] == stock}
        units = db.execute('SELECT quantity FROM investment_positions WHERE asset=?', (stock,)).fetchall()
    assert rows == {'btc': 310, 'btc_debit': -45}, rows
    assert [float(u[0]) for u in units] == [50.0], 'BTC não altera a quantidade'
    print('APROVADO: aluguel BTC crédito entra como receita e débito como despesa, sem mudar a quantidade.')

    # 5) P_INV_CONVERSAO_01: conversão por conta, quantidade convertida -> recebida, custo proporcional.
    target = req(own + '/asset-add', 201, dict(request_key='qa-10089-r2-fii-novo', name='FIINOVO11', asset_class='FII', ticker='FNQA11'), cookie)['asset_id']
    req(own + '/position-add', 201, dict(request_key='qa-10089-r2-pos-outra', account=str(other), asset=str(fii), day='2026-01-05', quantity='30', average_price='10'), cookie)
    bad = req(own + '/event-add', 400, dict(request_key='qa-10089-r2-conv-ruim', event_type='conversion', account=str(broker), asset=str(fii),
              day='2026-03-02', description='', target_asset=str(target), quantity='40', ratio_to=''), cookie)
    assert bad.get('field') in ('ratio_to', None), bad
    req(own + '/event-add', 201, dict(request_key='qa-10089-r2-conversao', event_type='conversion', account=str(broker), asset=str(fii),
        day='2026-03-02', description='', target_asset=str(target), quantity='40', ratio_to='20'), cookie)
    with db_bound() as (db, _):
        from investment_valuation import position_events
        def held(asset, account):
            total = 0
            for event in position_events(db, '2026-03-31', account, asset)[0]:
                total = float(event[4]) if event[1] == 1 else total + float(event[4])
            return total
        assert held(fii, broker) == 60 and held(target, broker) == 20, (held(fii, broker), held(target, broker))
        assert held(fii, other) == 30 and held(target, other) == 0, 'a outra conta não muda'
    print('APROVADO: conversão por conta troca 40 cotas por 20 do novo ativo e preserva a outra conta.')

    # 6) P_INV_APELIDO_CAMPO_01 / SUGESTAO_01: apelido opcional, sugerido e editável.
    long_name = 'ALFA PRIVATE CREDITO FIC FIM CREDITO PRIVADO RESPONSABILIDADE LIMITADA'
    nick_asset = req(own + '/asset-add', 201, dict(request_key='qa-10089-r2-apelido-novo', name=long_name, asset_class='Fundo', nickname='Alfa Crédito'), cookie)['asset_id']
    with db_bound() as (db, _):
        from investment_records import snapshot
        found = {a['id']: a for a in snapshot(db)['assets']}
        revision = found[nick_asset]['revision']
        assert found[nick_asset]['nickname'] == 'Alfa Crédito', found[nick_asset]
        assert found[fii]['nickname'] == '' and found[fii]['nickname_suggestion'] == '', 'nome curto não recebe sugestão'
    req(own + '/asset-edit', 400, dict(request_key='qa-10089-r2-apelido-longo', asset=str(nick_asset), name=long_name, revision=str(revision), nickname='x' * 41), cookie)
    req(own + '/asset-edit', 200, dict(request_key='qa-10089-r2-apelido-limpa', asset=str(nick_asset), name=long_name, revision=str(revision), nickname=''), cookie)
    with db_bound() as (db, _):
        found = {a['id']: a for a in snapshot(db)['assets']}
        assert found[nick_asset]['nickname'] == '' and found[nick_asset]['nickname_suggestion'] == 'Alfa Private', found[nick_asset]
    print('APROVADO: apelido do ativo salvo, limitado a 40 caracteres, apagado e sugerido a partir do nome.')

source = (candidate / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
for marker in ("window.terakronInvestmentChange=", "ledgerLock && ledgerLock.operation_entry && window.terakronInvestmentChange",
               "field('gross','Valor bruto (R$)')", "investment-fund-quote/'+chosen.id+'?ate='", "if(next.warnings?.length)"):
    assert marker in source, marker
page = (candidate / 'outputs' / 'layouts-notas' / 'ativo.js').read_text('utf-8')
for marker in ("'Data','Operação','Conta'", "const drop=action('Excluir'", "investment-history-costs"):
    assert marker in page, marker
print('APROVADO: marcadores de interface (Extrato, formulário de resgate, Proventos B3 e Histórico do ativo).')
