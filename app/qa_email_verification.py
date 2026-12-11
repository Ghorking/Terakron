"""Somente identidades cifradas temporárias e caixa de saída em memória."""
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from sqlcipher3 import dbapi2
from encrypted_store import EncryptedStore
from beta_identity import BetaIdentity,AccessDenied
from beta_registration import BetaRegistration
from beta_invites import BetaInvites
from email_verification import EmailVerification,real_email
from transactional_mail import MailUnavailable

class Mailbox:
    configured=True
    fail=False
    def __init__(self):self.messages=[];self.notices=[];self.recoveries=[]
    def send_code(self,email,code):
        if self.fail:raise MailUnavailable('Falha fictícia de entrega.')
        self.messages.append((email,code))
    def send_notice(self,email,kind):
        if self.fail:raise MailUnavailable('Falha fictícia de entrega.')
        self.notices.append((email,kind))
    def send_recovery(self,email,temporary):
        if self.fail:raise MailUnavailable('Falha fictícia de entrega.')
        self.recoveries.append((email,temporary))

def rejects(action,error=ValueError):
    try:action()
    except error:return
    raise AssertionError('Entrada indevida aceita')

with TemporaryDirectory() as folder:
    key=token_bytes(32);clock=[1000.0];path=Path(folder)/'identity.sqlite3';store=EncryptedStore(dbapi2)
    identity=BetaIdentity(store,path,lambda:key,lambda:clock[0]);registration=BetaRegistration(identity,lambda workspace:None,limit=4)
    users=[]
    for alias in ('email-qa-a','email-qa-b'):
        email=alias+'@example.invalid';invite=BetaInvites(identity).issue(email);workspace=registration.register(email,'001234',accepted_notice=registration.NOTICE_VERSION,invite=invite);token,_=identity.login_beta(email,'001234');users.append((token,workspace))
    mailbox=Mailbox();service=EmailVerification(identity,mailbox);a,b=users[0][0],users[1][0]
    assert service.profile(a)['needs_email'];rejects(lambda:service.profile('invalid'),AccessDenied)
    for invalid in ('foo@example.invalid','foo@example.com','a\r\nBcc:b@qa.net','a..b@qa.net','bad','a@-qa.net'):
        rejects(lambda:real_email(invalid))
    rejects(lambda:service.request(a,'qa@terakron.com.br','wrong'))
    service.request(a,'qa@terakron.com.br','001234');email,code=mailbox.messages[-1];assert email=='qa@terakron.com.br' and len(code)==6
    with identity.transaction() as db:
        digest=db.execute('SELECT email_code_digest FROM beta_users WHERE pending_email=?',(email,)).fetchone()[0];assert code not in digest
    rejects(lambda:service.request(a,email,'001234'))
    rejects(lambda:service.confirm(b,code))
    bad='000000' if code!='000000' else '111111'
    for _ in range(5):rejects(lambda:service.confirm(a,bad))
    identity2=BetaIdentity(store,path,lambda:key,lambda:clock[0]);service=EmailVerification(identity2,mailbox);rejects(lambda:service.confirm(a,code))
    clock[0]+=61;service.request(a,email,'001234');code=mailbox.messages[-1][1]
    result=service.confirm(a,code);assert result['email_verified'] and result['email']==email
    rejects(lambda:service.confirm(a,code))
    assert identity2.login_beta(email,'001234')[1]==users[0][1]
    rejects(lambda:service.request(b,email,'001234'))
    clock[0]+=61;service.request(a,'outro@terakron.com.br','001234');newcode=mailbox.messages[-1][1]
    profile=service.profile(a);assert profile['verified_email']==email and profile['email']=='outro@terakron.com.br'
    assert identity2.login_beta(email,'001234')[1]==users[0][1]
    service.confirm(a,newcode);rejects(lambda:identity2.login_beta(email,'001234'),AccessDenied)
    assert identity2.login_beta('outro@terakron.com.br','001234')[1]==users[0][1]
    assert identity2.login_beta('email-qa-a@example.invalid','001234')[1]==users[0][1]
    clock[0]+=61;mailbox.fail=True;rejects(lambda:service.request(a,'falha@terakron.com.br','001234'),MailUnavailable)
    with identity.transaction() as db:assert db.execute("SELECT email_code_digest FROM beta_users WHERE email='email-qa-a@example.invalid'").fetchone()[0] is None
    mailbox.fail=False;clock[0]+=61;service.request(a,'expirado@terakron.com.br','001234');code=mailbox.messages[-1][1];clock[0]+=service.TTL
    a,_=identity2.login_beta('email-qa-a@example.invalid','001234')
    rejects(lambda:service.confirm(a,code));assert service.request(a,'limite@terakron.com.br','001234')['expires_in']==172800
    print('APROVADO: e-mail próprio, código sem texto claro, cinco erros persistentes, expiração/consumo, limite de reenvio, falha de entrega, isolamento, unicidade e troca só após confirmação; login antigo e workspace preservados.')
    # Revogação entre a autenticação inicial e a transação que grava o cadastro.
    from unittest.mock import patch
    from profile_details import ProfileDetails
    a,_=identity2.login_beta('email-qa-a@example.invalid','001234')
    original_user=service._user
    def revoked_user(token):
        user=original_user(token);identity2.logout(token);return user
    with patch.object(service,'_user',revoked_user):
        rejects(lambda:service.request(a,'corrida@terakron.com.br','001234'),AccessDenied)
    a,_=identity2.login_beta('email-qa-a@example.invalid','001234')
    with patch.object(service,'_user',revoked_user):
        rejects(lambda:service.confirm(a,'000000'),AccessDenied)
    a,_=identity2.login_beta('email-qa-a@example.invalid','001234')
    original_auth=identity2.authenticate
    def revoked_auth(*args,**kwargs):
        context=original_auth(*args,**kwargs);identity2.logout(args[0]);return context
    with patch.object(identity2,'authenticate',revoked_auth):
        rejects(lambda:ProfileDetails(identity2,service).save(a,'Não salvar','Não salvar',0),AccessDenied)
    with identity2.transaction() as db:
        assert db.execute("SELECT display_name,postal_address FROM beta_users WHERE email='email-qa-a@example.invalid'").fetchone()==('','')
        assert not db.execute("SELECT 1 FROM beta_users WHERE pending_email='corrida@terakron.com.br'").fetchone()
    print('APROVADO: revogação concorrente entre autenticação e gravação impede envio/validação de código e mudança de nome/endereço.')

    visible='email-confirmado-qa@terakron.com.br'
    b,_=identity2.login_beta('email-qa-b@example.invalid','001234')
    with identity2.transaction() as db:
        db.execute("UPDATE beta_users SET contact_email='email-antigo-nao-confirmado-qa@terakron.com.br' WHERE email='email-qa-b@example.invalid'")
    before=len(mailbox.notices)
    service.request(b,visible,'001234')
    service.confirm(b,mailbox.messages[-1][1])
    assert mailbox.notices[before:]==[(visible,'profile')],mailbox.notices[before:]
    print('APROVADO: confirmação de endereço não envia aviso para contato anterior nunca verificado.')

    from profile_security import ProfileSecurity
    before=len(mailbox.notices)
    with patch.object(service,'profile',return_value={'verified_email':'perfil-antigo-qa@terakron.com.br'}):
        password=ProfileSecurity(identity2,service).change_password(b,'001234','FicticiaQA123!','FicticiaQA123!')
    assert password['notification_sent'] and mailbox.notices[before:]==[(visible,'password')]
    rejects(lambda:identity2.resume(b),AccessDenied)
    print('APROVADO: o aviso de troca de senha usa o endereço confirmado na própria gravação.')

    from contextlib import contextmanager
    from email_password_reset import EmailPasswordReset
    pending=[]
    def queue(job):
        pending.append(job)
        return True
    recovery=EmailPasswordReset(identity2,mailbox,dispatch=queue)
    recovery.request(visible)
    clock[0]+=recovery.TTL
    pending.pop()()
    assert not mailbox.recoveries
    print('APROVADO: envio de recuperação atrasado descarta uma senha temporária já expirada.')

    recovery.request(visible);pending.pop()()
    assert len(mailbox.recoveries)==1
    grant=recovery.verify(visible,mailbox.recoveries[-1][1])['grant']
    clock[0]+=recovery.GRANT_TTL-1
    transaction=identity2.transaction
    @contextmanager
    def entered_after_wait(*args,**kwargs):
        clock[0]+=1
        with transaction(*args,**kwargs) as db:
            yield db
    with patch.object(identity2,'transaction',entered_after_wait):
        rejects(lambda:recovery.reset(visible,grant,'NovaFicticiaQA123!','NovaFicticiaQA123!'),AccessDenied)
    assert identity2.login_beta(visible,'FicticiaQA123!')[1]==users[1][1]
    print('APROVADO: redefinição confere a expiração após entrar na transação e preserva a senha anterior.')

    clock[0]+=recovery.COOLDOWN
    recovery.request(visible);pending.pop()()
    temporary=mailbox.recoveries[-1][1]
    clock[0]+=recovery.TTL-1
    with patch.object(identity2,'transaction',entered_after_wait):
        rejects(lambda:recovery.verify(visible,temporary),AccessDenied)
    print('APROVADO: a senha temporária expirada durante a espera pela transação não abre a redefinição.')

    b,_=identity2.login_beta(visible,'FicticiaQA123!')
    service.request(b,'novo-endereco-qa@terakron.com.br','FicticiaQA123!')
    code=mailbox.messages[-1][1]
    clock[0]+=service.TTL-1
    b,_=identity2.login_beta(visible,'FicticiaQA123!')
    user=service._user(b)
    with patch.object(service,'_user',return_value=user), patch.object(identity2,'transaction',entered_after_wait):
        rejects(lambda:service.confirm(b,code))
    assert service.profile(b)['verified_email']==visible
    print('APROVADO: um código de novo endereço vencido na espera não substitui o e-mail confirmado.')

    service.request(b,'outra-alteracao-pendente-qa@terakron.com.br','FicticiaQA123!')
    code=mailbox.messages[-1][1]
    before=len(mailbox.messages)
    restored=service.request(b,visible,'FicticiaQA123!')
    assert restored['already_verified'] and len(mailbox.messages)==before
    profile=service.profile(b)
    assert profile['email']==visible and profile['email_verified'] and not profile['needs_email']
    rejects(lambda:service.confirm(b,code))
    print('APROVADO: voltar ao e-mail confirmado cancela a alteração pendente sem enviar código adicional.')

    original_profile=service.profile
    def lose_membership(token):
        profile=original_profile(token)
        with identity2.transaction() as db:
            db.execute('DELETE FROM beta_memberships WHERE workspace=?',(users[1][1],))
        return profile
    with identity2.transaction() as db:
        previous=db.execute('SELECT salt,password_hash FROM beta_users WHERE id=?',(user,)).fetchone()
    before=len(mailbox.notices)
    with patch.object(service,'profile',lose_membership):
        rejects(lambda:ProfileSecurity(identity2,service).change_password(
            b,'FicticiaQA123!','SemAcessoQA123!','SemAcessoQA123!'),AccessDenied)
    with identity2.transaction() as db:
        assert db.execute('SELECT salt,password_hash FROM beta_users WHERE id=?',(user,)).fetchone()==previous
    assert len(mailbox.notices)==before
    print('APROVADO: troca de senha revalida a autorização na gravação e recusa sessão que perdeu o vínculo.')
