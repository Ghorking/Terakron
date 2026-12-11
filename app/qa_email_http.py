"""ContratoHTTP de cadastro/e-mail com estado cifrado isolado e envio em memória."""
import json,os,time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from unittest import TestCase
import serve_beta_guests as service
from beta_access_http import logger
from beta_registration import BetaRegistration
from transactional_mail import MailUnavailable
from beta_password_reset import BetaPasswordReset

class Mailbox:
    configured=True
    fail=False
    def __init__(self):self.messages=[]
    def send_code(self,email,code):
        if self.fail:raise MailUnavailable('Envio temporariamente indisponível.')
        self.messages.append((email,code))
    def send_notice(self,email,kind):
        if self.fail:raise MailUnavailable('Envio temporariamente indisponível.')

with TemporaryDirectory() as folder:
    root=Path(folder).resolve();state=root/'state';state.mkdir();(root/'beta-convidados.keys').write_bytes(token_bytes(64));os.environ.update(STATE_DIRECTORY=str(state),CREDENTIALS_DIRECTORY=str(root));service.STATE_ROOT=state
    app=service.create_app();api=app.api;clock=[time.time()];api.identity.clock=lambda:clock[0];mail=Mailbox();api.email_verification.mailer=mail
    def request(route,body,expected=200,cookie='',**extra):
        raw=json.dumps(body).encode();response=[]
        env={'wsgi.url_scheme':'https','HTTP_HOST':'terakron.com.br','HTTP_ORIGIN':'https://terakron.com.br','HTTP_COOKIE':cookie,'REQUEST_METHOD':'POST','CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(raw)),'PATH_INFO':'/api/beta/'+route,'QUERY_STRING':'','wsgi.input':BytesIO(raw),**extra}
        content=b''.join(app(env,lambda status,headers:response.append((status,dict(headers)))))
        assert int(response[0][0].split()[0])==expected,(route,response,content)
        assert response[0][1]['Cache-Control']=='no-store'
        return json.loads(content),response[0][1].get('Set-Cookie','').split(';')[0]
    def signup(alias,real=None):
        login=alias+'@example.invalid';invite=api.registration.invites.issue(login);body=dict(email=login,password='Abcde123!',invite=invite,accepted_notice=BetaRegistration.NOTICE_VERSION)
        if real:
            body['contact_email']=real;request('register-email',body,409)
            state,_=request('signup-request',{k:body[k] for k in ('email','contact_email','invite','accepted_notice')})
            request('login',dict(email=login,password=body['password']),401)
            proof,_=request('signup-verify',dict(flow=state['flow'],code=mail.messages[-1][1]))
            request('signup-finish',dict(flow=state['flow'],grant=proof['grant'],password='001234',confirmation='001234'),400)
            result,_=request('signup-finish',dict(flow=state['flow'],grant=proof['grant'],password=body['password'],confirmation=body['password']))
        else:
            body['password']='001234';request('register',body,409);legacy_ws=api.registration.register(**body);result={'workspace':legacy_ws}
        signed,cookie=request('login',dict(email=login,password=body['password']))
        return login,body['password'],signed['workspace'],cookie,result
    old,password,ws,cookie,_=signup('email-legado-qa')
    assert request('profile',{},cookie=cookie)[0]['needs_email']
    request('profile',{},401);request('email-code',dict(email='qa@terakron.com.br',password=password),403,cookie,HTTP_ORIGIN='https://evil.invalid')
    request('email-code',dict(email='qa@terakron.com.br',password='errada'),400,cookie)
    result,_=request('email-code',dict(email='qa@terakron.com.br',password=password),cookie=cookie);code=mail.messages[-1][1];assert code not in json.dumps(result)
    confirmed,_=request('email-confirm',dict(code=code),cookie=cookie);assert confirmed['email_verified']
    request('email-confirm',dict(code=code),400,cookie)
    by_email,cookie=request('login',dict(email='qa@terakron.com.br',password=password),cookie=cookie);assert by_email['workspace']==ws
    details=dict(name='João QA',address='Rua QA, 10\nCidade QA',expected_revision=0)
    saved,_=request('profile-save',details,cookie=cookie);assert saved['name']=='João QA' and saved['address']==details['address'] and saved['profile_revision']==1 and saved['notification_sent']
    unchanged,_=request('profile-save',details,cookie=cookie);assert not unchanged['changed'] and unchanged['profile_revision']==1
    request('profile-save',{**details,'name':'Outra aba QA'},400,cookie)
    request('profile-save',{**details,'name':'x'*121,'expected_revision':1},400,cookie)
    request('profile-save',{**details,'expected_revision':True},400,cookie)
    new,new_password,new_ws,new_cookie,registered=signup('email-novo-qa','novo@terakron.com.br');assert 'concluído' in registered['result'].lower()
    assert request('profile',{},cookie=new_cookie)[0]['email_verified']
    assert request('profile',{},cookie=cookie)[0]['email']=='qa@terakron.com.br'
    assert request('profile',{},cookie=new_cookie)[0]['email']=='novo@terakron.com.br'
    assert request('profile',{},cookie=new_cookie)[0]['name']==''
    assert request('profile',{},cookie=cookie)[0]['address']==details['address']
    from unittest.mock import patch
    clock[0]+=61
    failed_alias='preparo-falhou-qa@example.invalid'
    failed_email='preparo-falhou-qa@terakron.com.br'
    failed_invite=api.registration.invites.issue(failed_alias)
    started,_=request('signup-request',dict(email=failed_alias,contact_email=failed_email,
        invite=failed_invite,accepted_notice=BetaRegistration.NOTICE_VERSION))
    proof,_=request('signup-verify',dict(flow=started['flow'],code=mail.messages[-1][1]))
    failed_signup=dict(flow=started['flow'],grant=proof['grant'],password='OutroAcesso123!',confirmation='OutroAcesso123!')
    with patch.object(api.registration,'prepare_workspace',side_effect=OSError('diretório fictício interno')):
        with TestCase().assertLogs(logger,level='ERROR') as records:
            unavailable,_=request('signup-finish',failed_signup,503)
    diagnostic=' '.join(records.output)+json.dumps(unavailable,ensure_ascii=False)
    assert 'reference='+unavailable['reference'] in diagnostic and 'workspace_preparation_failed' in diagnostic
    assert all(secret not in diagnostic for secret in (failed_alias,failed_email,proof['grant'],'diretório fictício interno'))
    with api.identity.transaction(write=False) as db:
        failed=db.execute('''SELECT r.state,u.active,count(m.user_id) FROM beta_users u
            JOIN beta_registrations r ON r.user_id=u.id LEFT JOIN beta_memberships m ON m.user_id=u.id
            WHERE u.email=? GROUP BY r.state,u.active''',(failed_alias,)).fetchone()
        assert failed==('failed',0,0)
    request('login',dict(email=failed_email,password=failed_signup['password']),401)
    token=cookie.split('=',1)[1]
    with patch.object(api.identity,'session_user',wraps=api.identity.session_user) as authorized:
        profile,_=request('profile',{},cookie=cookie)
        assert profile['name']==details['name'] and profile['address']==details['address']
        assert authorized.call_count==1 and authorized.call_args.args[1]==token
    block=api.identity.session_user
    def reject_before_read(db,token,*args,**kwargs):
        from beta_identity import AccessDenied
        assert db.in_transaction
        raise AccessDenied('Sessão revogada no ensaio.')
    with patch.object(api.identity,'session_user',side_effect=reject_before_read), \
            patch.object(api.email_verification,'_read_profile',wraps=api.email_verification._read_profile) as read_profile:
        response,_=request('profile',{},401,cookie)
        assert not read_profile.called and details['name'] not in json.dumps(response)
    print('APROVADO: Meu cadastro valida sessão na transação de leitura e não consulta dados após recusa.')
    reset=BetaPasswordReset(api.identity);recovery_code=reset.issue('novo@terakron.com.br')
    result,_=request('recovery-code',dict(email='novo@terakron.com.br',code=recovery_code));assert result['password_policy']=='strong'
    recovery_body=dict(email='novo@terakron.com.br',grant=result['grant'],password='001234')
    request('recovery-password',recovery_body,400)
    request('recovery-password',{**recovery_body,'password':'Recuperada123!'})
    signed,new_cookie=request('login',dict(email='novo@terakron.com.br',password='Recuperada123!'));assert signed['workspace']==new_ws
    print('APROVADO: recuperação por e-mail confirmado preserva usuário/workspace e exige senha forte, impedindo retorno à senha de seis dígitos; código legado do operador continua compatível.')
    clock[0]+=61;mail.fail=True
    saved,_=request('profile-save',{**details,'name':'João QA atualizado','expected_revision':1},cookie=cookie);assert saved['changed'] and not saved['notification_sent'] and saved['profile_revision']==2
    with patch.object(mail,'send_code',side_effect=MailUnavailable('detalhe interno fictício')):
        with TestCase().assertLogs(logger,level='ERROR') as records:
            unavailable,_=request('email-code',dict(email='troca@terakron.com.br',password=password),503,cookie)
    assert unavailable['code']=='903' and unavailable['reference']
    assert any('reference='+unavailable['reference'] in line and 'action=email-code' in line for line in records.output)
    proof=json.dumps(unavailable,ensure_ascii=False)+' '.join(records.output)
    assert all(secret not in proof for secret in ('detalhe interno fictício','troca@terakron.com.br',password,cookie))
    signed,cookie=request('login',dict(email='qa@terakron.com.br',password=password),cookie=cookie);assert signed['workspace']==ws
    changed=dict(current_password=password,new_password='NovaSenha123!',confirmation='NovaSenha123!')
    request('password-change',{**changed,'confirmation':'Diferente123!'},400,cookie)
    request('password-change',{**changed,'current_password':'errada'},400,cookie)
    assert request('profile',{},cookie=cookie)[0]['verified_email']=='qa@terakron.com.br'
    clock[0]+=61;mail.fail=False;request('email-code',dict(email='pendente@terakron.com.br',password=password),cookie=cookie);old_code=mail.messages[-1][1];mail.fail=True
    result,cleared=request('password-change',changed,cookie=cookie);assert result['changed'] and not result['notification_sent'] and cleared.endswith('=')
    request('profile',{},401,cookie);request('login',dict(email=old,password=password),401)
    signed,new_session=request('login',dict(email='qa@terakron.com.br',password=changed['new_password']));assert signed['workspace']==ws
    request('email-confirm',dict(code=old_code),400,new_session)
    assert request('profile',{},cookie=new_cookie)[0]['email']=='novo@terakron.com.br'
    print('APROVADO: troca autenticada de senha forte confirma igualdade e senha atual sem logout indevido; sucesso revoga sessões, invalida código antigo, preserva workspace e não é desfeito por falha do avisoSMTP.')
    print('APROVADO: nome/endereço próprios,unicode,normalização,limites,conflito entre abas,reenvio idempotente e isolamento; avisoSMTP falho não desfaz cadastro salvo.')
    print('APROVADO: HTTPcadastro com e-mail/senha forte, legado e workspace preservados, perfil isolado, código automático, login por e-mail confirmado, origem/sessão/reuso recusados e erroSMTP explícito sem perder acesso anterior.')
