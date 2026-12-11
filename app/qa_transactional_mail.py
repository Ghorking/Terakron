"""Sem conexão externa: servidorSMTP simulado para verificar TLS/configuração/mensagem."""
import json,os,smtplib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from transactional_mail import TransactionalMail,MailUnavailable

class SMTP:
    events=[];refuse=False;fail_login=False
    def __init__(self,*args,**kwargs):self.events.append(('connect',args,kwargs))
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def ehlo(self):self.events.append(('ehlo',))
    def starttls(self,**kwargs):self.events.append(('tls',kwargs))
    def login(self,*args):
        self.events.append(('login',))
        if self.fail_login:raise smtplib.SMTPAuthenticationError(535,b'dummy-secret-do-not-leak')
    def send_message(self,msg,**kwargs):self.events.append(('send',msg,kwargs));return {'qa@terakron.com.br':(550,b'refused')} if self.refuse else {}

def rejects(action,error):
    try:action()
    except error as e:assert 'dummy-secret' not in str(e);return
    raise AssertionError('Falha indevidamente aceita')

with TemporaryDirectory() as folder,patch.dict(os.environ,{'CREDENTIALS_DIRECTORY':folder}):
    assert not TransactionalMail.from_credentials().configured
    p=Path(folder)/'terakron-smtp.json';c=dict(host='smtp.hostinger.com',port=465,security='tls',username=TransactionalMail.SENDER,password='dummy-secret-only-test');p.write_text(json.dumps(c),encoding='utf-8');p.chmod(0o600)
    mail=TransactionalMail.from_credentials()
    with patch('smtplib.SMTP_SSL',SMTP),patch('smtplib.SMTP',SMTP):
        mail.send_code('qa@terakron.com.br','001234');msg=next(e[1] for e in SMTP.events if e[0]=='send');assert msg['From']=='TeraKron <terakron@terakron.com.br>' and msg['To']=='qa@terakron.com.br';assert '001234' in msg.get_body(preferencelist=('plain',)).get_content() and '48 horas' in msg.get_body(preferencelist=('plain',)).get_content();assert 'dummy-secret' not in msg.as_string()
        assert SMTP.events[0][2]['context'].check_hostname
        SMTP.events=[];temporary='A'*32+'aA1!';mail.send_recovery('qa@terakron.com.br',temporary)
        recovery=next(e[1] for e in SMTP.events if e[0]=='send');assert temporary in recovery.get_body(preferencelist=('plain',)).get_content() and '48 horas' in recovery.get_body(preferencelist=('plain',)).get_content() and 'uso único' in recovery.get_body(preferencelist=('plain',)).get_content();assert 'dummy-secret' not in recovery.as_string()
        rejects(lambda:mail.send_recovery('qa@terakron.com.br','invalida'),ValueError)
        SMTP.events=[];c.update(port=587,security='starttls');p.write_text(json.dumps(c),encoding='utf-8');mail=TransactionalMail.from_credentials();mail.send_notice('qa@terakron.com.br','password');events=[e[0] for e in SMTP.events];assert events.index('tls')<events.index('login')<events.index('send')
        assert 'senha foi alterada' in next(e[1] for e in SMTP.events if e[0]=='send')['Subject']
        SMTP.events=[];mail.send_investment_access('qa@terakron.com.br')
        notice=next(e[1] for e in SMTP.events if e[0]=='send')
        assert 'investimentos liberado' in notice['Subject'].lower()
        assert 'Investimentos' in notice.get_body(preferencelist=('plain',)).get_content()
        assert 'dummy-secret' not in notice.as_string()
        SMTP.refuse=True;rejects(lambda:mail.send_code('qa@terakron.com.br','001234'),MailUnavailable);SMTP.refuse=False;SMTP.fail_login=True;rejects(lambda:mail.send_code('qa@terakron.com.br','001234'),MailUnavailable)
    rejects(lambda:mail.send_code('qa@terakron.com.br\r\nBcc:evil@qa.net','001234'),ValueError)
    c.update(port=25);p.write_text(json.dumps(c),encoding='utf-8');rejects(TransactionalMail.from_credentials,MailUnavailable)
    c.update(port=587,username='outro@terakron.com.br');p.write_text(json.dumps(c),encoding='utf-8');rejects(TransactionalMail.from_credentials,MailUnavailable)
print('APROVADO: TLSvalidado,STARTTLS antes de autenticar,remetente fixo,código e avisos separados,segredo fora da mensagem/erro; configuração insegura e injeção de cabeçalho recusadas. NenhumSMTP real contatado.')

# Regressão do formato real0440root:root visto no systemd do VPS.
from pathlib import PurePosixPath
from types import SimpleNamespace
class Credential:
    def __init__(self,directory,mode=0o440,uid=0,gid=0,link=False):
        self.parent=PurePosixPath(directory);self.info=SimpleNamespace(st_mode=mode,st_uid=uid,st_gid=gid);self.link=link
    def stat(self):return self.info
    def resolve(self):return object() if self.link else self
for directory in ('/run/credentials/terakron-beta-qa.service','/run/credentials/terakron-beta-publica.service'):
    with patch.object(os,'geteuid',return_value=1000,create=True),patch.object(os,'ST_RDONLY',1,create=True),patch.object(os,'statvfs',return_value=SimpleNamespace(f_flag=1),create=True):
        TransactionalMail._validate_permissions(Credential(directory))
        for mode in (0o444,0o640,0o660,0o777):rejects(lambda:TransactionalMail._validate_permissions(Credential(directory,mode)),MailUnavailable)
        rejects(lambda:TransactionalMail._validate_permissions(Credential(directory,gid=1000)),MailUnavailable)
        rejects(lambda:TransactionalMail._validate_permissions(Credential(directory,uid=1000)),MailUnavailable)
        rejects(lambda:TransactionalMail._validate_permissions(Credential(directory,link=True)),MailUnavailable)
        with patch.object(os,'statvfs',return_value=SimpleNamespace(f_flag=0),create=True):rejects(lambda:TransactionalMail._validate_permissions(Credential(directory)),MailUnavailable)
with patch.object(os,'geteuid',return_value=1000,create=True):
    TransactionalMail._validate_permissions(Credential('/tmp/privado',0o600,1000,1000))
    TransactionalMail._validate_permissions(Credential('/tmp/privado',0o400))
    rejects(lambda:TransactionalMail._validate_permissions(Credential('/tmp/comum')),MailUnavailable)
    rejects(lambda:TransactionalMail._validate_permissions(Credential('/tmp/comum',0o600,2000)),MailUnavailable)
print('APROVADO:0440root:root somente no diretório exato do serviço e montagemread-only; arquivo comum,world-readable,gravável,outro dono/grupo e redirecionamento recusados;400/600privados preservados.')
