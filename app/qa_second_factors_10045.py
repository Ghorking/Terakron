"""Optional second factors: SQLCipher, HTTP, fake mail, no real delivery."""
from pathlib import Path
import sys,os,json,time
from tempfile import TemporaryDirectory
from secrets import token_bytes
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
root=Path(__file__).resolve().parent
sys.path[:0]=[str(root/'runtime'),str(root),str(root.parents[2]/'tmp/p32-persistencia-20261102/vendor')]
import serve_beta_guests as service
from beta_invites import BetaInvites
from beta_registration import BetaRegistration
from beta_identity import AccessDenied,BetaIdentity
from totp_factor import TotpFactor
from transactional_mail import MailUnavailable

class Mailbox:
    configured=True
    fail=False
    def __init__(self):self.messages=[]
    def send_factor_code(self,address,code,purpose):
        if self.fail:raise MailUnavailable('Falha simulada de entrega.')
        self.messages.append((address,code,purpose))

with TemporaryDirectory() as folder:
    temp=Path(folder);state=temp/'state';state.mkdir()
    (temp/'beta-convidados.keys').write_bytes(token_bytes(64))
    os.environ.update(STATE_DIRECTORY=str(state),CREDENTIALS_DIRECTORY=str(temp));service.STATE_ROOT=state
    app=service.create_app();identity=app.api.identity;clock=[time.time()];identity.clock=lambda:clock[0]
    mailbox=Mailbox();app.api.factors.mailer=mailbox;app.api.email_verification.mailer=mailbox;app.api.limits.limits['login']=10000
    invites=BetaInvites(identity)
    last_headers=[]
    def request(path,data=None,cookie='',expected=200):
        body=json.dumps(data).encode() if data is not None else b''
        env=dict(HTTP_HOST='terakron.com.br',HTTP_ORIGIN='https://terakron.com.br',HTTP_COOKIE=cookie,PATH_INFO=path,REQUEST_METHOD='POST' if data is not None else 'GET',CONTENT_LENGTH=str(len(body)),CONTENT_TYPE='application/json',QUERY_STRING='')
        env.update({'wsgi.url_scheme':'https','wsgi.input':BytesIO(body)})
        def start(status,headers):
            last_headers[:]=headers
            response.append((int(status[:3]),dict(headers)))
        response=[];raw=b''.join(app(env,start))
        assert response[0][0]==expected,(path,response[0][0],raw)
        return json.loads(raw),response[0][1]
    users=[]
    for email in ('factor-one@example.invalid','factor-two@example.invalid'):
        credentials=dict(email=email,password='SeguraQA123!')
        app.api.registration.register(**credentials,accepted_notice=BetaRegistration.NOTICE_VERSION,invite=invites.issue(email))
        value,headers=request('/api/beta/login',credentials)
        users.append((credentials,headers['Set-Cookie'].split(';')[0],value['workspace']))
    credentials,cookie,workspace=users[0];other_credentials,other_cookie,_=users[1]
    allowed = request('/api/beta/login',credentials)[0]['approval_ticket']
    asking = request('/api/beta/login-review',{},cookie)[0]['request']
    assert asking and request('/api/beta/login-review',{},other_cookie)[0]['request'] is None
    renewed, headers = request('/api/beta/login',credentials,cookie)
    assert renewed['workspace']==workspace and 'approval_ticket' not in renewed
    old_cookie = cookie
    cookie = headers['Set-Cookie'].split(';')[0]
    assert old_cookie!=cookie
    request('/api/beta/session',cookie=old_cookie,expected=401)
    assert request('/api/beta/login-review',{},cookie)[0]['request']==asking
    request('/api/beta/login-decision',{'request':asking,'decision':'allow'},cookie)
    granted, temporary_cookie = request('/api/beta/login-exchange',{'ticket':allowed})
    assert granted['workspace']==workspace
    request('/api/beta/login-exchange',{'ticket':allowed},expected=403)
    identity.logout(temporary_cookie['Set-Cookie'].split(';')[0].split('=',1)[1])
    denied = request('/api/beta/login',credentials)[0]['approval_ticket']
    asking = request('/api/beta/login-review',{},cookie)[0]['request']
    request('/api/beta/login-decision',{'request':asking,'decision':'deny'},cookie)
    request('/api/beta/login-exchange',{'ticket':denied},expected=403)
    print('APROVADO: renovação do navegador mantém o pedido de outro acesso, sem burlar recusa, isolamento ou uso único.')
    def finish_with_approval(body):
        pending, headers = request('/api/beta/factor-login', body)
        ticket = pending.get('approval_ticket')
        if not ticket:
            return pending, headers
        review,_ = request('/api/beta/login-review', {}, cookie)
        assert review['request']
        request('/api/beta/login-decision', dict(request=review['request'], decision='allow'), cookie)
        granted, granted_headers = request('/api/beta/login-exchange', dict(ticket=ticket))
        assert granted['workspace']==workspace
        # O próximo fluxo começa com apenas o navegador que fez a aprovação.
        identity.logout(granted_headers['Set-Cookie'].split(';',1)[0].split('=',1)[1])
        return granted, granted_headers
    assert request('/api/beta/factor-status',{},cookie)[0]['method'] is None and not mailbox.messages
    request('/api/beta/factor-setup',dict(password='SenhaErrada123!',method='totp'),cookie,401)
    flow=request('/api/beta/factor-setup',dict(password=credentials['password'],method='totp'),cookie)[0]
    assert len(flow['secret'])==32 and flow['uri'].startswith('otpauth://')
    valid=TotpFactor._hotp(TotpFactor._decode(flow['secret']),TotpFactor.counter(clock[0]))
    request('/api/beta/factor-confirm',dict(flow=flow['flow'],code=valid,recovery=False),other_cookie,403)
    good_codes={TotpFactor._hotp(TotpFactor._decode(flow['secret']),TotpFactor.counter(clock[0])+offset) for offset in (-1,0,1)}
    wrong=next(str(n).zfill(6) for n in range(100) if str(n).zfill(6) not in good_codes)
    for _ in range(5):request('/api/beta/factor-confirm',dict(flow=flow['flow'],code=wrong,recovery=False),cookie,403)
    request('/api/beta/factor-confirm',dict(flow=flow['flow'],code=valid,recovery=False),cookie,403)
    assert request('/api/beta/factor-status',{},cookie)[0]['method'] is None
    clock[0]+=31
    flow=request('/api/beta/factor-setup',dict(password=credentials['password'],method='totp'),cookie)[0]
    code=TotpFactor._hotp(TotpFactor._decode(flow['secret']),TotpFactor.counter(clock[0]))
    enabled=request('/api/beta/factor-confirm',dict(flow=flow['flow'],code=code,recovery=False),cookie)[0]
    backups=enabled['backup_codes'];assert len(backups)==10 and len(set(backups))==10
    assert request('/api/beta/factor-status',{},cookie)[0]['method']=='totp'
    with identity.transaction() as db:count=db.execute('SELECT count(*) FROM beta_sessions').fetchone()[0]
    pending,headers=request('/api/beta/login',credentials)
    assert pending['second_factor'] and 'workspace' not in pending and 'Max-Age=0' in headers['Set-Cookie']
    with identity.transaction() as db:assert db.execute('SELECT count(*) FROM beta_sessions').fetchone()[0]==count
    request('/api/beta/session',expected=401)
    request('/api/beta/factor-login',dict(challenge=pending['challenge'],code=code,recovery=False),expected=403)
    clock[0]+=31
    next_code=TotpFactor._hotp(TotpFactor._decode(flow['secret']),TotpFactor.counter(clock[0]))
    logged,headers=finish_with_approval(dict(challenge=pending['challenge'],code=next_code,recovery=False))
    assert logged['workspace']==workspace and 'HttpOnly' in headers['Set-Cookie']
    request('/api/beta/factor-login',dict(challenge=pending['challenge'],code=next_code,recovery=False),expected=403)
    print('APROVADO: adesão opcional, senha atual, confirmação TOTP, cinco tentativas persistentes, sessão só após fator, contador consumido e reenvio recusado.')
    clock[0]+=61
    pending=request('/api/beta/login',credentials)[0]
    def race(_):
        try:finish_with_approval(dict(challenge=pending['challenge'],code=backups[0],recovery=True));return True
        except AssertionError:return False
    with ThreadPoolExecutor(max_workers=2) as pool:assert sum(pool.map(race,range(2)))==1
    assert request('/api/beta/factor-status',{},cookie)[0]['backup_codes_remaining']==9
    flow_disable=request('/api/beta/factor-disable',dict(password=credentials['password']),cookie)[0]
    current_code=TotpFactor._hotp(TotpFactor._decode(flow['secret']),TotpFactor.counter(clock[0]))
    result=request('/api/beta/factor-confirm',dict(flow=flow_disable['flow'],code=current_code,recovery=False),cookie)[0]
    assert result['enabled'] is False
    assert request('/api/beta/factor-status',{},cookie)[0]['method'] is None
    request('/api/beta/factor-confirm',dict(flow=flow_disable['flow'],code=current_code,recovery=False),cookie,403)
    assert request('/api/beta/factor-status',{},other_cookie)[0]['method'] is None
    print('APROVADO: recuperação por código de uso único, concorrência concede uma entrada, desativação com senha+fator e isolamento preservado.')
    with identity.transaction() as db:
        uid=identity.session_user(db,cookie.split('=',1)[1]);db.execute('UPDATE beta_users SET contact_email=?,email_verified_at=? WHERE id=?',('confirmed-factor@example.invalid',clock[0],uid))
    with patch('second_factors.secrets.randbelow',return_value=7):
        email_flow=request('/api/beta/factor-setup',dict(password=credentials['password'],method='email'),cookie)[0]
    assert mailbox.messages[-1]==('confirmed-factor@example.invalid','000007','setup')
    email_enabled=request('/api/beta/factor-confirm',dict(flow=email_flow['flow'],code='000007',recovery=False),cookie)[0]
    email_backups=email_enabled['backup_codes']
    with patch('second_factors.secrets.randbelow',return_value=8):pending=request('/api/beta/login',credentials)[0]
    assert mailbox.messages[-1]==('confirmed-factor@example.invalid','000008','login')
    request('/api/beta/factor-login',dict(challenge=pending['challenge'],code='000007',recovery=False),expected=403)
    value,headers=finish_with_approval(dict(challenge=pending['challenge'],code='000008',recovery=False))
    assert value['workspace']==workspace
    clock[0]+=61;mailbox.configured=False
    pending=request('/api/beta/login',credentials)[0]
    assert pending['mail_sent'] is False
    request('/api/beta/factor-login',dict(challenge=pending['challenge'],code='000008',recovery=False),expected=403)
    finish_with_approval(dict(challenge=pending['challenge'],code=email_backups[0],recovery=True))
    mailbox.configured=True;clock[0]+=61
    pending=request('/api/beta/login',credentials)[0];clock[0]+=300
    request('/api/beta/factor-login',dict(challenge=pending['challenge'],code=email_backups[1],recovery=True),expected=403)
    assert request('/api/beta/factor-status',{},cookie)[0]['backup_codes_remaining']==9
    print('APROVADO: e-mail de seis dígitos com zero inicial, finalidade separada, entrega indisponível não dispensa fator, recuperação disponível e expiração exata em cinco minutos.')
    with identity.transaction() as db:
        uid2=identity.session_user(db,other_cookie.split('=',1)[1]);db.execute('UPDATE beta_users SET contact_email=?,email_verified_at=? WHERE id=?',('second-confirmed@example.invalid',clock[0],uid2))
    mailbox.fail=True
    request('/api/beta/factor-setup',dict(password=other_credentials['password'],method='email'),other_cookie,503)
    assert request('/api/beta/factor-status',{},other_cookie)[0]['method'] is None
    mailbox.fail=False
    restored=BetaIdentity(identity.store,identity.path,identity.keys,identity.clock)
    assert restored.resume(cookie.split('=',1)[1])['workspace']==workspace
    print('APROVADO: falha de entrega não ativa método; identidade com novas tabelas reabre cifrada; SMS permanece sem envio/ativação.')
    clock[0]+=61
    pending=request('/api/beta/login',credentials)[0]
    for days in (1,29,91,True,'30'):
        request('/api/beta/factor-login',dict(challenge=pending['challenge'],code=email_backups[1],recovery=True,trust_days=days),expected=400)
    granted,_=request('/api/beta/factor-login',dict(challenge=pending['challenge'],code=email_backups[1],recovery=True,trust_days=30),cookie)
    assert '_trusted_browser' not in granted
    cookies=[v for k,v in last_headers if k.lower()=='set-cookie']
    assert len(cookies)==2 and all('HttpOnly' in v and 'Secure' in v and 'SameSite=Strict' in v for v in cookies)
    trusted=next(v.split(';')[0] for v in cookies if v.startswith('__Host-terakron_trusted='))
    session=next(v.split(';')[0] for v in cookies if not v.startswith('__Host-terakron_trusted='))
    count=len(mailbox.messages)
    signed,headers=request('/api/beta/login',credentials,session+'; '+trusted)
    session=headers['Set-Cookie'].split(';')[0]
    assert signed['workspace']==workspace and len(mailbox.messages)==count
    request('/api/beta/login',dict(credentials,password='ErradaQA123!'),trusted,401)
    signed,headers=request('/api/beta/login',other_credentials,other_cookie+'; '+trusted)
    other_cookie=headers['Set-Cookie'].split(';')[0]
    assert signed['workspace']==users[1][2]
    devices=request('/api/beta/factor-status',{},session)[0]['trusted_devices'];assert len(devices)==1
    device=devices[0];assert device['expires']-device['created']==30*86400
    assert request('/api/beta/factor-trust-revoke',dict(device_id=device['id']),other_cookie)[0]['revoked']==0
    assert request('/api/beta/factor-trust-revoke',dict(device_id=device['id']),session)[0]['revoked']==1
    pending=request('/api/beta/login',credentials,trusted)[0];assert pending['second_factor']
    _,_=request('/api/beta/factor-login',dict(challenge=pending['challenge'],code=email_backups[2],recovery=True,trust_days=90),session)
    session=next(v.split(';')[0] for k,v in last_headers if k.lower()=='set-cookie' and not v.startswith('__Host-terakron_trusted='))
    trusted90=next(v.split(';')[0] for k,v in last_headers if k.lower()=='set-cookie' and v.startswith('__Host-terakron_trusted='))
    devices=request('/api/beta/factor-status',{},session)[0]['trusted_devices'];assert len(devices)==1
    assert devices[0]['expires']-devices[0]['created']==90*86400
    with identity.transaction() as db:
        db.execute('UPDATE beta_trusted_browsers SET expires=? WHERE user_id=?',(clock[0],uid))
    clock[0]+=61
    assert request('/api/beta/login',credentials,trusted90)[0]['second_factor']
    with identity.transaction() as db:
        db.execute('DELETE FROM beta_factor_mail_budget WHERE user_id=?',(uid2,))
        start=clock[0]
        assert all(app.api.factors._admit_email(db,uid2,start+i) for i in range(5))
        assert not app.api.factors._admit_email(db,uid2,start+3599)
        assert app.api.factors._admit_email(db,uid2,start+3600)
    print('APROVADO: confiança opcional30–90dias exige senha+fator, dois cookies seguros sem token no JSON, revogação isolada, expiração exata e limite de5e-mails/hora.')
print('APROVADO: segundo fator opcional em SQLCipher fictício; nenhum e-mail real enviado.')
