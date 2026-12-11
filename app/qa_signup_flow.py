"""Pré-cadastro e48h somente com SQLCipher temporário e mensagens em memória."""
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from sqlcipher3 import dbapi2
from encrypted_store import EncryptedStore
from beta_identity import BetaIdentity,AccessDenied
from beta_invites import BetaInvites
from beta_registration import BetaRegistration
from beta_password_reset import BetaPasswordReset
from email_password_reset import EmailPasswordReset
from email_verification import EmailVerification
from signup_flow import SignupFlow
from transactional_mail import MailUnavailable

class Mailbox:
    configured=True;fail=False
    def __init__(self):self.messages=[];self.notices=[]
    def send_code(self,email,code):
        if self.fail:raise MailUnavailable('Falha simulada')
        self.messages.append((email,code))
    def send_notice(self,email,kind):self.notices.append((email,kind))
    def send_recovery(self,email,password):self.messages.append((email,password))
def rejects(action,error=(ValueError,AccessDenied)):
    try:action()
    except error:return
    raise AssertionError('Operação indevidamente aceita')
with TemporaryDirectory() as scratch:
    key=token_bytes(32);clock=[1000.0];store=EncryptedStore(dbapi2);path=Path(scratch)/'identity.db'
    identity=BetaIdentity(store,path,lambda:key,lambda:clock[0]);provisioned=[]
    registration=BetaRegistration(identity,provisioned.append,limit=12);mail=Mailbox();flow=SignupFlow(registration,mail);invites=BetaInvites(identity)
    def begin(alias,email=None):
        email=email or alias+'@terakron.com.br';alias+='@example.invalid';pin=invites.issue(alias)
        return flow.request(alias,email,pin,registration.NOTICE_VERSION),alias,pin
    state,alias,pin=begin('signup-qa')
    with identity.transaction() as db:
        assert not db.execute('SELECT 1 FROM beta_users').fetchone()
        row=db.execute('SELECT code_digest,flow_digest,invite_digest,expires_at FROM beta_signup_flows').fetchone()
        assert row[3]==clock[0]+172800 and row[0]!=mail.messages[-1][1] and state['flow'] not in str(row) and pin not in str(row)
        assert db.execute('SELECT consumed_at FROM beta_invites WHERE email=?',(alias,)).fetchone()[0] is None
    rejects(lambda:identity.login_beta(alias,'Abcde123!'))
    rejects(lambda:flow.request(alias,state['email'],pin,registration.NOTICE_VERSION))
    rejects(lambda:flow.verify(state['flow'],'000000' if mail.messages[-1][1]!='000000' else '111111'))
    grant=flow.verify(state['flow'],mail.messages[-1][1])['grant']
    rejects(lambda:flow.verify(state['flow'],mail.messages[-1][1]))
    rejects(lambda:flow.finish(state['flow'],grant,'001234','001234'))
    rejects(lambda:flow.finish(state['flow'],grant,'Abcde123!','Outra123!'))
    result=flow.finish(state['flow'],grant,'Abcde123!','Abcde123!');assert result['email']==state['email'] and len(provisioned)==1
    token,workspace=identity.login_beta(state['email'],'Abcde123!');assert workspace==provisioned[0]
    assert identity.login_beta(alias,'Abcde123!')[1]==workspace
    verification=EmailVerification(identity,mail);assert verification.profile(token)['email_verified']
    before=len(mail.messages);assert verification.request(token,state['email'].upper(),'Abcde123!')['already_verified'];assert len(mail.messages)==before
    from profile_details import ProfileDetails
    details=ProfileDetails(identity,verification);saved=details.save(token,'','',0);assert not saved['changed'] and saved['result']=='Nenhuma alteração foi feita.' and not mail.notices
    rejects(lambda:flow.finish(state['flow'],grant,'Abcde123!','Abcde123!'))
    # Prazo do e-mail antes da fronteira48h; sessão é independente e não estendida.
    state2,alias2,pin2=begin('signup-48h');code2=mail.messages[-1][1];clock[0]+=172799
    grant2=flow.verify(state2['flow'],code2)['grant'];flow.finish(state2['flow'],grant2,'Abcde123!','Abcde123!')
    state3,_,_=begin('signup-expired');code3=mail.messages[-1][1];clock[0]+=172800;rejects(lambda:flow.verify(state3['flow'],code3))
    # Convite novo, revogação e fronteira são conferidos na conclusão.
    state4,alias4,_=begin('signup-revoke');grant4=flow.verify(state4['flow'],mail.messages[-1][1])['grant'];invites.revoke(alias4);rejects(lambda:flow.finish(state4['flow'],grant4,'Abcde123!','Abcde123!'))
    state5,alias5,pin5=begin('signup-grant');grant5=flow.verify(state5['flow'],mail.messages[-1][1])['grant'];clock[0]+=300;rejects(lambda:flow.finish(state5['flow'],grant5,'Abcde123!','Abcde123!'))
    # Reenvio troca flow/code, segredo anterior não volta a valer.
    clock[0]+=61;again=flow.request(alias5,state5['email'],pin5,registration.NOTICE_VERSION);rejects(lambda:flow.verify(state5['flow'],mail.messages[-1][1]));grant5=flow.verify(again['flow'],mail.messages[-1][1])['grant']
    def finish_once(_):
        try:flow.finish(again['flow'],grant5,'Abcde123!','Abcde123!');return True
        except (ValueError,AccessDenied):return False
    with ThreadPoolExecutor(2) as pool:assert sum(pool.map(finish_once,range(2)))==1
    state6,alias6,pin6=begin('signup-mail-fail');clock[0]+=61;mail.fail=True;rejects(lambda:flow.request(alias6,state6['email'],pin6,registration.NOTICE_VERSION),MailUnavailable);mail.fail=False
    rejects(lambda:flow.verify(state6['flow'],mail.messages[-1][1]))
    # Recuperação assistida permanece48h, grant5min; senha temporária também48h.
    reset=BetaPasswordReset(identity);code=reset.issue(alias);clock[0]+=172799;g=reset.verify_code(alias,code);rejects(lambda:reset.verify_code(alias,code));clock[0]+=300;rejects(lambda:reset.reset(alias,g,'NovaSenha123!'))
    code=reset.issue(alias);clock[0]+=172800;rejects(lambda:reset.verify_code(alias,code))
    recovery=EmailPasswordReset(identity,mail,dispatch=lambda action:(action(),True)[1]);recovery.request(result['email']);temporary=mail.messages[-1][1];clock[0]+=172799;g=recovery.verify(result['email'],temporary)['grant'];assert g
    clock[0]+=901;recovery.request(result['email']);temporary=mail.messages[-1][1];clock[0]+=172800;rejects(lambda:recovery.verify(result['email'],temporary))
    # Reabrir preserva prova cifrada e identidades; somente ativos têm acesso.
    reopened=BetaIdentity(store,path,lambda:key,lambda:clock[0]);assert reopened.login_beta(alias,'Abcde123!')[1]==workspace
    assert identity.IDLE==1800 and reset.GRANT_TTL==300 and recovery.GRANT_TTL==300

    for invalidate in (invites.revoke,invites.issue):
        clock[0]+=61
        pending,bound_alias,_=begin('signup-stale-invite-'+invalidate.__name__)
        received=mail.messages[-1][1]
        invalidate(bound_alias)
        rejects(lambda:flow.verify(pending['flow'],received))
    print('APROVADO: convite revogado ou substituído impede a confirmação do e-mail do pré-cadastro.')

    from contextlib import contextmanager
    transaction=identity.transaction
    @contextmanager
    def transaction_after_wait(*args,**kwargs):
        clock[0]+=1
        with transaction(*args,**kwargs) as db:
            yield db
    pending_alias='signup-code-boundary@example.invalid'
    pending_pin=invites.issue(pending_alias,ttl=flow.TTL+600)
    pending=flow.request(pending_alias,'signup-code-boundary@terakron.com.br',pending_pin,registration.NOTICE_VERSION)
    received=mail.messages[-1][1]
    clock[0]+=flow.TTL-1
    with patch.object(identity,'transaction',transaction_after_wait):
        rejects(lambda:flow.verify(pending['flow'],received))
    print('APROVADO: confirmação verifica a validade do código no início da transação de pré-cadastro.')

    pending_alias='signup-send-boundary@example.invalid'
    pending_pin=invites.issue(pending_alias,ttl=60)
    before=len(mail.messages)
    clock[0]+=59
    with patch.object(identity,'transaction',transaction_after_wait):
        rejects(lambda:flow.request(pending_alias,'signup-send-boundary@terakron.com.br',pending_pin,registration.NOTICE_VERSION))
    assert len(mail.messages)==before
    print('APROVADO: convite vencido durante espera não inicia pré-cadastro nem aciona envio de código.')

    from uuid import uuid4
    pending,_,_=begin('signup-quarantine');proof=flow.verify(pending['flow'],mail.messages[-1][1])['grant']
    recovery_id=str(uuid4());assert identity.quarantine_recovered_identity(recovery_id)
    assert not identity.quarantine_recovered_identity(recovery_id)
    with identity.transaction() as db:assert db.execute('SELECT count(*) FROM beta_signup_flows').fetchone()[0]==0
    rejects(lambda:flow.finish(pending['flow'],proof,'Abcde123!','Abcde123!'))
print('APROVADO: cadastro sem usuário/workspace antes da prova,48h e fronteira,uso único,reenvio,revogação,concorrência,senha forte,legado,sem alteração/sem e-mail e reset restrito5min. Somente dados fictícios; nenhum envio real.')
