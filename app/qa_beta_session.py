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
    expected_idle = 8 * 60 * 60
    assert BetaIdentity.IDLE == 30 * 60
    identity = BetaIdentity(store, state / 'identity.sqlite3', lambda: key, lambda: now[0],
                            idle_seconds=expected_idle)
    assert app.api.identity.IDLE == expected_idle
    max_age = f'Max-Age={expected_idle}'
    app.api.identity.clock=lambda:now[0]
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
    assert max_age in headers['Set-Cookie']
    now[0] += expected_idle - 1
    resumed, session_headers = request('/api/beta/session',200,cookie=cookie)
    assert json.loads(resumed)=={'workspace':workspace}
    assert max_age in session_headers['Set-Cookie']
    request('/api/beta/session',401)
    request('/api/beta/session',400,cookie=cookie,query='workspace=other')
    raw_token,_=identity.login_beta(credentials['email'],credentials['password'])
    original=now[0]
    def denied(token):
        try:identity.resume(token)
        except AccessDenied:return
        raise AssertionError('Sessão indevida foi retomada')
    denied('invalid-token')
    now[0]=original+identity.IDLE
    denied(raw_token)
    now[0]=original
    token,_=identity.login_beta(credentials['email'],credentials['password'])
    for step in range(1,26):  # até 11,8 h de uso contínuo (antes do C08 ia até 13,7 h)
        now[0]=original+step*1700
        assert identity.resume(token)=={'workspace':workspace}
    now[0]=original+identity.ABSOLUTE
    denied(token)
    now[0]=original
    token,_=identity.login_beta(credentials['email'],credentials['password'])
    identity.logout(token);denied(token)
    identity.logout(cookie.split('=', 1)[1])
    payload,headers=request('/api/beta/login',200,credentials);activity_cookie=headers['Set-Cookie'].split(';')[0]
    assert max_age in headers['Set-Cookie']
    finance_file=state/'workspaces'/workspace/'financeiro.sqlite3';finance_before=finance_file.read_bytes();started=now[0]
    for _ in range(20):
        now[0]+=1700
        payload,headers=request('/api/beta/activity',200,{},activity_cookie)
        assert json.loads(payload)['workspace']==workspace
        assert all(part in headers['Set-Cookie'] for part in (max_age,'Secure','HttpOnly','SameSite=Strict'))
    assert now[0]>started+8*3600
    workspace_route='/api/workspaces/'+workspace
    request(workspace_route+'/accounts',200,cookie=activity_cookie)
    assert finance_file.read_bytes()==finance_before
    request(workspace_route+'/accounts',201,dict(request_key='sessao-ativa-oito-horas-qa',name='Conta fictícia após 8h',
        amount='25',initial_day='2026-01-01',account_type='checking'),activity_cookie)
    now[0]+=identity.IDLE;request('/api/beta/activity',401,{},activity_cookie)
    request(workspace_route+'/accounts',401,cookie=activity_cookie)
    # C08: mesmo em uso contínuo, a sessão termina 12 h depois de criada.
    assert BetaIdentity.ABSOLUTE == 12 * 3600
    payload,headers=request('/api/beta/login',200,credentials);long_cookie=headers['Set-Cookie'].split(';')[0];long_start=now[0]
    while now[0]+1700<long_start+identity.ABSOLUTE:
        now[0]+=1700;request('/api/beta/activity',200,{},long_cookie)
    now[0]=long_start+identity.ABSOLUTE;request('/api/beta/activity',401,{},long_cookie)
    request(workspace_route+'/accounts',401,cookie=long_cookie)
    token,_=identity.login_beta(credentials['email'],credentials['password'])
    oldest_cookie=cookie.split('=',1)[0]+'='+token
    now[0]+=10
    second_ticket=json.loads(request('/api/beta/login',200,credentials)[0])['approval_ticket']
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        with identity.transaction():
            review=pool.submit(request,'/api/beta/login-review',200,{},oldest_cookie)
            exchange=pool.submit(request,'/api/beta/login-exchange',200,dict(ticket=second_ticket))
            second_request=json.loads(review.result(timeout=3)[0])['request']
            assert json.loads(exchange.result(timeout=3)[0])=={'waiting':True}
    print('APROVADO: os dois navegadores conferem aprovação pendente durante outra transação da identidade.')
    request('/api/beta/login-decision',200,dict(request=second_request,decision='allow'),oldest_cookie)
    _,second_headers=request('/api/beta/login-exchange',200,dict(ticket=second_ticket))
    recent_cookie=second_headers['Set-Cookie'].split(';')[0]
    now[0]+=10
    request('/api/beta/activity',200,{},recent_cookie)
    third_ticket=json.loads(request('/api/beta/login',200,credentials)[0])['approval_ticket']
    assert json.loads(request('/api/beta/login-review',200,{},oldest_cookie)[0])['request'] is None
    third_request=json.loads(request('/api/beta/login-review',200,{},recent_cookie)[0])['request']
    assert third_request
    request('/api/beta/login-decision',200,dict(request=third_request,decision='allow'),oldest_cookie)
    assert json.loads(request('/api/beta/login-exchange',200,dict(ticket=third_ticket))[0])=={'waiting':True}
    request('/api/beta/login-decision',200,dict(request=third_request,decision='deny'),recent_cookie)
    request('/api/beta/login-exchange',403,dict(ticket=third_ticket))
    request('/api/beta/session',200,cookie=oldest_cookie)
    request('/api/beta/session',200,cookie=recent_cookie)
    print('APROVADO: com dois navegadores autorizados, o próximo acesso vai ao navegador ativo mais recente e a decisão de bloqueio é respeitada.')
    # 1.0088 r39: sessão antiga sem navegador aberto não trava o login; aba visível continua sendo consultada.
    from session_approval import SessionApproval
    now[0]+=SessionApproval.LIVE+60
    free=json.loads(request('/api/beta/login',200,credentials)[0])
    assert 'approval_ticket' not in free and free.get('workspace')==workspace, free
    now[0]+=SessionApproval.LIVE+60
    assert json.loads(request('/api/beta/login-review',200,{},recent_cookie)[0])['request'] is None
    assert 'approval_ticket' in json.loads(request('/api/beta/login',200,credentials)[0])
    request('/api/beta/session',200,cookie=recent_cookie)
    print('APROVADO: sem aba aberta há mais de 2 min, o login entra direto; com aba visível consultando, o novo acesso ainda pede autorização.')
    with identity.transaction() as db:
        db.execute('DELETE FROM beta_memberships WHERE workspace=?',(workspace,))
    denied(token)
    print('APROVADO: homologação mantém a sessão por 8h de inatividade e renova o cookie no login, na recarga e na atividade. O padrão continua em 30min. Sessão vencida, revogada ou encerrada não é retomada.')
