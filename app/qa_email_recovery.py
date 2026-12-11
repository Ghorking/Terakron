"""HTTP/SQLCipher isolados: recuperação automática e regra forte sem mensagens reais."""
import hashlib,json,os,time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
import serve_beta_guests as service
from beta_identity import AccessDenied,Passwords
from beta_password_reset import BetaPasswordReset
from email_password_reset import EmailPasswordReset
from transactional_mail import MailUnavailable
from recovery_delivery import RecoveryDelivery
# Transporte síncrono apenas nesta prova determinística; dispatcher real é
# exercitado separadamente, inclusive saturação e falha de partida da thread.
RecoveryDelivery.submit=staticmethod(lambda action:(action(),True)[1])

class Mailbox:
    configured=True;fail=False
    def __init__(self):self.messages=[];self.notices=[]
    def send_recovery(self,email,password):
        if self.fail:raise MailUnavailable('Falha simulada.')
        self.messages.append((email,password))
    def send_notice(self,email,kind):
        if self.fail:raise MailUnavailable('Falha simulada.')
        self.notices.append((email,kind))
    def send_code(self,email,code):self.messages.append((email,code))

def rejected(action,error):
    try:action()
    except error:return
    raise AssertionError('Operação deveria ser recusada')

with TemporaryDirectory() as folder:
    root=Path(folder).resolve();state=root/'state';state.mkdir();(root/'beta-convidados.keys').write_bytes(token_bytes(64));os.environ.update(STATE_DIRECTORY=str(state),CREDENTIALS_DIRECTORY=str(root));service.STATE_ROOT=state
    app=service.create_app();api=app.api;clock=[time.time()];api.identity.clock=lambda:clock[0];mail=Mailbox();api.email_verification.mailer=mail;recovery=EmailPasswordReset(api.identity,mail)
    def http(action,body,status=200,cookie='',**extra):
        data=json.dumps(body).encode();result=[]
        env={'wsgi.url_scheme':'https','HTTP_HOST':'terakron.com.br','HTTP_ORIGIN':'https://terakron.com.br','HTTP_COOKIE':cookie,'REQUEST_METHOD':'POST','CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(data)),'PATH_INFO':'/api/beta/'+action,'QUERY_STRING':'','wsgi.input':BytesIO(data),**extra}
        content=b''.join(app(env,lambda s,h:result.append((int(s.split()[0]),dict(h)))))
        assert result[0][0]==status,(action,result,content)
        assert result[0][1]['Cache-Control']=='no-store'
        return json.loads(content),result[0][1]
    users=[]
    for index in (1,2):
        alias=f'reset-qa-{index}@example.invalid';invite=api.registration.invites.issue(alias);ws=api.registration.register(alias,'001234',accepted_notice=api.registration.NOTICE_VERSION,invite=invite)
        address=f'reset-qa-{index}@terakron.com.br'
        with api.identity.transaction() as db:db.execute('UPDATE beta_users SET contact_email=?,email_verified_at=? WHERE email=?',(address,clock[0],alias))
        users.append((alias,address,ws))
    alias,email,workspace=users[0]
    finance_before={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in state.rglob('*') if p.is_file() and 'workspaces' in p.parts}
    original,_=api.identity.login_beta(alias,'001234')
    unknown=http('recovery-email-request',{'email':'nao-cadastrado@terakron.com.br'})[0]
    known=http('recovery-email-request',{'email':email})[0];assert known==unknown and len(mail.messages)==1
    http('recovery-email-request',{'email':email},403,HTTP_ORIGIN='https://outro.invalid')
    http('recovery-email-request',{'email':'invalido'},400)
    temporary=mail.messages[-1][1];Passwords.validate_strong(temporary);assert len(temporary)==36
    with api.identity.transaction() as db:
        row=db.execute('SELECT mail_reset_digest,mail_reset_email,password_hash FROM beta_users WHERE email=?',(alias,)).fetchone();assert temporary not in row[0] and row[1]==email;old_hash=row[2]
    http('login',dict(email=email,password=temporary),401)
    assert api.identity.login_beta(alias,'001234')[1]==workspace
    http('recovery-email-verify',dict(email=users[1][1],temporary_password=temporary),403)
    grant=http('recovery-email-verify',dict(email=email,temporary_password=temporary))[0]['grant']
    http('recovery-email-verify',dict(email=email,temporary_password=temporary),403)
    http('profile',{},401)
    http('recovery-email-verify',dict(email=email,temporary_password='á'*36),403)
    payload=dict(email=email,grant=grant,password='NovaSegura123!',confirmation='NovaSegura123!')
    http('recovery-email-reset',{**payload,'grant':'á'*43},403)
    http('recovery-email-reset',{**payload,'confirmation':'OutraSegura123!'},400)
    for blank in (' ','\t','\n','\u00a0','\u0085','\ufeff','\u202f','\u001c'):
        password='Abcde1!234'+blank
        http('recovery-email-reset',{**payload,'password':password,'confirmation':password},400)
        rejected(lambda:Passwords.validate_strong(password),ValueError)
    for password in ('Abc12!','abcdefgh1!','ABCDEFGH1!','Abcdefghi!','Abcdefghi1'):
        rejected(lambda:Passwords.validate_strong(password),ValueError)
    assert api.identity.authenticate(original,workspace,'read')
    for login_name in (alias,email):
        for _ in range(api.identity.MAX_ATTEMPTS):rejected(lambda:api.identity.login_beta(login_name,'senha-errada-qa'),AccessDenied)
    mail.fail=True;result,headers=http('recovery-email-reset',payload);assert not result['notification_sent'] and 'Max-Age=0' in headers['Set-Cookie']
    rejected(lambda:api.identity.authenticate(original,workspace,'read'),AccessDenied)
    rejected(lambda:api.identity.login_beta(alias,'001234'),AccessDenied)
    assert api.identity.login_beta(email,'NovaSegura123!')[1]==workspace
    http('recovery-email-reset',payload,403)
    # Falha SMTP e solicitações repetidas nunca alteram a senha atual.
    clock[0]+=61;before=len(mail.messages);assert recovery.request(email)==known;assert len(mail.messages)==before
    assert api.identity.login_beta(email,'NovaSegura123!')[1]==workspace
    mail.fail=False;clock[0]+=61;recovery.request(email);temp=mail.messages[-1][1]
    for _ in range(5):rejected(lambda:recovery.verify(email,'incorreta-qa'),AccessDenied)
    rejected(lambda:recovery.verify(email,temp),AccessDenied)
    count=len(mail.messages);assert recovery.request(email)==known and len(mail.messages)==count
    clock[0]+=901;recovery.request(email);temp=mail.messages[-1][1];clock[0]+=recovery.TTL;rejected(lambda:recovery.verify(email,temp),AccessDenied)
    recovery.request(email);old=mail.messages[-1][1];clock[0]+=61;recovery.request(email);latest=mail.messages[-1][1];rejected(lambda:recovery.verify(email,old),AccessDenied)
    # Consumo concorrente do segredo: somente um grant.
    def consume():
        try:return recovery.verify(email,latest)['grant']
        except AccessDenied:return None
    with ThreadPoolExecutor(max_workers=2) as pool:grants=list(pool.map(lambda _:consume(),range(2)))
    assert sum(v is not None for v in grants)==1
    grant=next(v for v in grants if v);clock[0]+=300;rejected(lambda:recovery.reset(email,grant,'SenhaFinal123!','SenhaFinal123!'),AccessDenied)
    # Operador mantém emissão/consumo, exigindo senha forte na redefinição.
    operator=BetaPasswordReset(api.identity);code=operator.issue(alias);grant=operator.verify_code(alias,code)
    rejected(lambda:operator.reset(alias,grant,'001234'),ValueError)
    rejected(lambda:operator.reset(alias,grant,'Forte Nova123!'),ValueError)
    operator.reset(alias,grant,'ForteFinal123!',confirmation='ForteFinal123!')
    assert api.identity.login_beta(alias,'ForteFinal123!')[1]==workspace
    # Desativação e mudança de endereço tornam a recuperação anterior inútil.
    clock[0]+=901;recovery.request(email);temp=mail.messages[-1][1]
    with api.identity.transaction() as db:db.execute('UPDATE beta_users SET contact_email=? WHERE email=?',('mudado@terakron.com.br',alias))
    rejected(lambda:recovery.verify(email,temp),AccessDenied)
    finance_after={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in finance_before};assert finance_before==finance_after
    print('APROVADO: resposta uniforme,origem,hash/segredo,temporária36caracteres/48h,usoúnico concorrente,5erros,cooldown/limites,reenvio,grantexpira,confirmação/brancosUnicode,senha antiga preservada até salvar,revogação,isolamento,operador forte e bancos financeiros byte a byte intactos. Nenhum e-mail real enviado.')
