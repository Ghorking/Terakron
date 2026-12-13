"""E-mail real verificado sem trocar a identidade persistente do usuário."""
import hashlib,hmac,re,secrets
from beta_identity import AccessDenied,Passwords
from transactional_mail import MailUnavailable
from access_policy import CODE_VALIDITY_SECONDS

def real_email(value):
    if not isinstance(value,str) or not 3<=len(value)<=254 or not value.isascii():raise ValueError('Informe um e-mail válido.')
    value=value.strip().casefold();parts=value.split('@')
    if len(parts)!=2:raise ValueError('Informe um e-mail válido.')
    local,domain=parts
    if (not 1<=len(local)<=64 or not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+",local) or local.startswith('.') or local.endswith('.') or '..' in local
        or not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+',domain)
        or domain.rsplit('.',1)[-1] in ('invalid','test','localhost') or domain=='example.com'):
        raise ValueError('Informe um e-mail válido para receber o código.')
    return value

class EmailVerification:
    TTL=CODE_VALIDITY_SECONDS;COOLDOWN=60;WINDOW=3600;MAX_SENDS=5;MAX_ATTEMPTS=5
    def __init__(self,identity,mailer):self.identity=identity;self.mailer=mailer
    def _user(self,token):
        context=self.identity.resume(token)
        return self.identity.authenticate(token,context['workspace'],'read').user_id
    def profile(self,token):
        with self.identity.transaction() as db:
            user=self.identity.session_user(db,token)
            return self._read_profile(db,user)
    def _profile(self,user):
        with self.identity.transaction() as db:
            return self._read_profile(db,user)
    def _read_profile(self,db,user):
        row=db.execute('SELECT email,contact_email,email_verified_at,pending_email,email_code_expires,display_name,postal_address,profile_revision FROM beta_users WHERE id=? AND active=1',(user,)).fetchone()
        if not row:raise AccessDenied('Cadastro indisponível.')
        return dict(username=row[0].split('@')[0],email=row[3] or row[1] or '',verified_email=row[1] if row[2] is not None else '',email_verified=row[2] is not None and row[3] is None,needs_email=row[2] is None or row[3] is not None,code_expires_at=row[4],mail_available=self.mailer.configured,name=row[5],address=row[6],profile_revision=row[7],plan=__import__('plan_limits').describe(db,user,self.identity.clock()))
    def request(self,token,email,password):
        user=self._user(token);email=real_email(email);now=self.identity.clock();valid=False
        identity=hashlib.sha256(('email-change:'+str(user)).encode()).hexdigest()
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            if self.identity.session_user(db,token)!=user:raise AccessDenied('Sessão indisponível.')
            db.execute('DELETE FROM beta_login_attempts WHERE created<=?',(now-self.identity.ATTEMPT_WINDOW,))
            attempts=db.execute('SELECT count(*) FROM beta_login_attempts WHERE identity=?',(identity,)).fetchone()[0]
            row=db.execute('SELECT salt,password_hash FROM beta_users WHERE id=? AND active=1',(user,)).fetchone()
            if attempts<self.MAX_ATTEMPTS and row and Passwords.verify(password,*row):valid=True
            else:db.execute('INSERT INTO beta_login_attempts VALUES(?,?)',(identity,now))
        if not valid:raise ValueError('Confirme sua senha atual ou tente mais tarde.')
        return self._issue(user,email,token=token)
    def initial(self,workspace):
        with self.identity.transaction() as db:
            row=db.execute("SELECT u.id,u.pending_email FROM beta_registrations r JOIN beta_users u ON u.id=r.user_id WHERE r.workspace=? AND r.state='ready' AND u.active=1",(workspace,)).fetchone()
        if not row or not row[1]:raise ValueError('Cadastro indisponível.')
        return self._issue(*row)
    def _digest(self,user,email,code):return hmac.new(self.identity.keys(),('email-confirm\0'+str(user)+'\0'+email+'\0'+code).encode(),hashlib.sha256).hexdigest()
    def _issue(self,user,email,token=None):
        email=real_email(email)
        now=self.identity.clock();code=f'{secrets.randbelow(1000000):06d}';digest=self._digest(user,email,code)
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            if token is not None and self.identity.session_user(db,token)!=user:raise AccessDenied('Sessão indisponível.')
            row=db.execute('SELECT email_send_window,email_send_count,email_code_sent_at,contact_email,email_verified_at,pending_email FROM beta_users WHERE id=? AND active=1',(user,)).fetchone()
            if not row:raise AccessDenied('Cadastro indisponível.')
            if row[3]==email and row[4] is not None:
                if row[5] is not None:
                    db.execute('''UPDATE beta_users SET pending_email=NULL,email_code_digest=NULL,email_code_expires=NULL,
                        email_code_attempts=0 WHERE id=?''',(user,))
                    return dict(result='Alteração pendente cancelada. Seu e-mail confirmado foi mantido.',changed=False,already_verified=True)
                return dict(result='Nenhuma alteração foi feita. Este e-mail já está confirmado.',changed=False,already_verified=True)
            if not self.mailer.configured:raise MailUnavailable('Envio de e-mail ainda não configurado. Seu acesso está preservado.')
            if db.execute('SELECT 1 FROM beta_users WHERE ((contact_email=? AND email_verified_at IS NOT NULL) OR email=?) AND id<>?',(email,email,user)).fetchone():raise ValueError('Não foi possível utilizar este endereço.')
            window,count=(now,0) if row[0] is None or now>=row[0]+self.WINDOW else row[:2]
            if count>=self.MAX_SENDS or row[2] is not None and now<row[2]+self.COOLDOWN:raise ValueError('Aguarde antes de solicitar outro código.')
            db.execute('UPDATE beta_users SET pending_email=?,email_code_digest=?,email_code_expires=?,email_code_attempts=0,email_code_sent_at=?,email_send_window=?,email_send_count=? WHERE id=?',(email,digest,now+self.TTL,now,window,count+1,user))
        try:self.mailer.send_code(email,code)
        except MailUnavailable:
            with self.identity.transaction() as db:db.execute('UPDATE beta_users SET email_code_digest=NULL,email_code_expires=NULL WHERE id=? AND email_code_digest=?',(user,digest))
            raise
        return dict(result='Código enviado. Confira sua caixa de entrada.',expires_in=self.TTL)
    def confirm(self,token,code):
        user=self._user(token);success=False;recipients=[]
        if not isinstance(code,str) or not re.fullmatch(r'[0-9]{6}',code):raise ValueError('Informe o código de seis dígitos.')
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            if self.identity.session_user(db,token)!=user:raise AccessDenied('Sessão indisponível.')
            now=self.identity.clock()
            row=db.execute('''SELECT pending_email,email_code_digest,email_code_expires,email_code_attempts,
                CASE WHEN email_verified_at IS NOT NULL THEN contact_email END
                FROM beta_users WHERE id=? AND active=1''',(user,)).fetchone()
            if row and row[0] and row[1] and row[2] is not None and now<row[2] and row[3]<self.MAX_ATTEMPTS:
                if hmac.compare_digest(self._digest(user,row[0],code),row[1]):
                    if db.execute('SELECT 1 FROM beta_users WHERE ((contact_email=? AND email_verified_at IS NOT NULL) OR email=?) AND id<>?',(row[0],row[0],user)).fetchone():raise ValueError('Não foi possível confirmar este endereço.')
                    db.execute('UPDATE beta_users SET contact_email=pending_email,email_verified_at=?,pending_email=NULL,mail_reset_digest=NULL,mail_reset_expires=NULL,mail_reset_email=NULL,mail_reset_attempts=0,email_code_digest=NULL,email_code_expires=NULL,email_code_attempts=0 WHERE id=?',(now,user));success=True
                    recipients=list(dict.fromkeys(e for e in (row[4],row[0]) if e))
                else:db.execute('UPDATE beta_users SET email_code_attempts=email_code_attempts+1 WHERE id=?',(user,))
        if not success:raise ValueError('Código inválido, expirado ou já utilizado. Solicite outro código se necessário.')
        delivered=True
        for recipient in recipients:
            try:self.mailer.send_notice(recipient,'profile')
            except MailUnavailable:delivered=False
        return dict(self._profile(user),notification_sent=delivered)
