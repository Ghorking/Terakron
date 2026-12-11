"""Envio transacional configurável; sem credenciais no pacote ou nos logs."""
import json,os,re,smtplib,ssl,stat
from access_policy import CODE_VALIDITY_TEXT
from mail_brand import apply_brand
from pathlib import Path
from email.message import EmailMessage

class MailUnavailable(RuntimeError):pass

class TransactionalMail:
    SENDER='terakron@terakron.com.br'
    def __init__(self,config=None):self.config=config
    @property
    def configured(self):return self.config is not None
    @staticmethod
    def _validate_permissions(path):
        info=path.stat();mode=stat.S_IMODE(info.st_mode)
        if info.st_uid not in (0,os.geteuid()):raise MailUnavailable('Proprietário da credencial de e-mail inválido.')
        if mode in (0o400,0o600):return
        # systemd pode representar a ACL de leitura do usuário do serviço como
        # 0440 root:root. Aceitar somente a cópia isolada em montagem read-only
        # dos serviços conhecidos; arquivos comuns continuam privados.
        systemd_dirs=('/run/credentials/terakron-beta-qa.service','/run/credentials/terakron-beta-publica.service','/run/credentials/terakron-beta-novidades-publica.service')
        if (mode==0o440 and info.st_uid==0 and info.st_gid==0
            and path.parent.as_posix() in systemd_dirs and path.resolve()==path
            and os.statvfs(path).f_flag & os.ST_RDONLY):return
        raise MailUnavailable('Permissões da credencial de e-mail inválidas.')
    @classmethod
    def from_credentials(cls):
        folder=os.environ.get('CREDENTIALS_DIRECTORY')
        if not folder:return cls()
        path=Path(folder)/'terakron-smtp.json'
        if not path.exists():return cls()
        if path.is_symlink() or not path.is_file() or path.stat().st_size>8192:raise MailUnavailable('Configuração de e-mail indisponível.')
        if os.name!='nt':cls._validate_permissions(path)
        config=json.loads(path.read_text(encoding='utf-8'))
        if type(config) is not dict or set(config)!={'host','port','security','username','password'}:raise MailUnavailable('Configuração de e-mail inválida.')
        if not isinstance(config['host'],str) or not re.fullmatch(r'[a-zA-Z0-9.-]{1,253}',config['host']):raise MailUnavailable('Servidor de e-mail inválido.')
        if (config['security'],config['port']) not in (('starttls',587),('tls',465)):raise MailUnavailable('Conexão de e-mail deve usar TLS.')
        if config['username']!=cls.SENDER or not isinstance(config['password'],str) or not 1<=len(config['password'])<=1024:raise MailUnavailable('Credencial de e-mail inválida.')
        return cls(config)
    def send_factor_code(self,recipient,code,purpose):
        if not isinstance(code,str) or not re.fullmatch(r'[0-9]{6}',code) or purpose not in ('login','setup','disable'):raise ValueError('Código de autenticação inválido.')
        action={'login':'concluir seu acesso','setup':'ativar a autenticação por e-mail','disable':'desativar a autenticação adicional'}[purpose]
        self._send(recipient,'Código de autenticação do TeraKron','Seu código para '+action+' é: '+code+'\n\nEste código tem seis dígitos, vale por 5 minutos e só pode ser usado uma vez para esta operação. Não compartilhe o código. Se não fez esta solicitação, ignore a mensagem e procure suporte@terakron.com.br.\n\nEquipe TeraKron')

    def send_code(self,recipient,code):
        if not isinstance(code,str) or not re.fullmatch(r'[0-9]{6}',code):raise ValueError('Código inválido.')
        self._send(recipient,'Confirme seu e-mail no TeraKron','Seu código de confirmação é: '+code+'\n\nDigite este código na tela de validação do TeraKron. Ele é de uso único e expira em ' + CODE_VALIDITY_TEXT + '.\nSe você não solicitou este código, ignore esta mensagem.\n\nEquipe TeraKron')
    def send_closure_code(self,recipient,code):
        if not isinstance(code,str) or not re.fullmatch(r'[0-9]{6}',code):raise ValueError('Código inválido.')
        self._send(recipient,'Confirme o encerramento da conta TeraKron',
                   'Seu código de encerramento é: '+code+'\n\nO código é de uso único e expira em '+CODE_VALIDITY_TEXT+
                   '. Digite-o no TeraKron somente se quiser encerrar sua conta.\n\n'
                   'Ao confirmar o encerramento, você perderá todos os dados da sua conta. Não será possível recuperá-los.\n\n'
                   'Se não solicitou o encerramento, ignore esta mensagem. Não compartilhe o código.\n\nEquipe TeraKron')
    def send_notice(self,recipient,kind):
        if kind not in ('password','profile'):raise ValueError('Notificação inválida.')
        subject='Sua senha foi alterada' if kind=='password' else 'Seu cadastro foi alterado'
        self._send(recipient,subject+' no TeraKron','Olá,\n\n'+subject+' no TeraKron.\nSe você não reconhece esta alteração, procure o suporte em suporte@terakron.com.br.\nNão compartilhe sua senha ou seus códigos.\n\nEquipe TeraKron')
    def send_investment_access(self,recipient):
        self._send(recipient,'Módulo de investimentos liberado no TeraKron',
                   'Olá,\n\nO módulo de investimentos foi liberado para sua conta no TeraKron. Entre no site e acesse Investimentos pelo menu.\n\nEquipe TeraKron')
    def send_recovery(self,recipient,temporary_password):
        if not isinstance(temporary_password,str) or not re.fullmatch(r'[A-Za-z0-9_!\-]{36}',temporary_password):raise ValueError('Credencial temporária inválida.')
        self._send(recipient,'Recupere seu acesso ao TeraKron','Olá,\n\nSua senha temporária de uso único é:\n'+temporary_password+'\n\nEla é válida por ' + CODE_VALIDITY_TEXT + '. Na tela Esqueci minha senha do TeraKron, informe seu e-mail e esta senha temporária. Em seguida, defina e confirme sua nova senha.\nA senha temporária não dá acesso aos seus dados. Sua senha atual só será substituída após concluir a redefinição.\nSe você não solicitou a recuperação, ignore esta mensagem. Não compartilhe esta senha.\n\nEquipe TeraKron')
    def _send(self,recipient,subject,body):
        if not self.configured:raise MailUnavailable('Envio de e-mail ainda não configurado.')
        if not isinstance(recipient,str) or any(ord(c)<32 or ord(c)>126 for c in recipient):raise ValueError('Destinatário inválido.')
        msg=EmailMessage();msg['From']='TeraKron <'+self.SENDER+'>';msg['To']=recipient;msg['Subject']=subject
        try:apply_brand(msg,body)
        except OSError:raise MailUnavailable('Não foi possível preparar o e-mail. Tente novamente mais tarde.') from None
        self.deliver_message(msg,recipient)

    def deliver_message(self,msg,recipient):
        if not self.configured:raise MailUnavailable('Envio de e-mail ainda não configurado.')
        if not isinstance(recipient,str) or any(ord(c)<32 or ord(c)>126 for c in recipient):
            raise ValueError('Destinatário inválido.')
        c=self.config;context=ssl.create_default_context()
        try:
            transport=smtplib.SMTP_SSL(c['host'],c['port'],timeout=15,context=context) if c['security']=='tls' else smtplib.SMTP(c['host'],c['port'],timeout=15)
            with transport as smtp:
                if c['security']=='starttls':smtp.ehlo();smtp.starttls(context=context);smtp.ehlo()
                smtp.login(c['username'],c['password'])
                refused=smtp.send_message(msg,from_addr=self.SENDER,to_addrs=[recipient])
                if refused:raise MailUnavailable('Não foi possível entregar o e-mail. Tente novamente mais tarde.')
        except MailUnavailable:raise
        except (OSError,smtplib.SMTPException):raise MailUnavailable('Não foi possível enviar o e-mail. Tente novamente mais tarde.') from None
