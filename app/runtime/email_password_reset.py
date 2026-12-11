"""Recuperação por e-mail verificado, sem trocar a senha antes da redefinição."""
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
import logging,re
from beta_identity import AccessDenied,Passwords
from beta_password_reset import BetaPasswordReset
from email_verification import real_email
from transactional_mail import MailUnavailable
from recovery_delivery import RecoveryDelivery
from access_policy import CODE_VALIDITY_SECONDS

class EmailPasswordReset:
    TTL=CODE_VALIDITY_SECONDS;GRANT_TTL=300;MAX_ATTEMPTS=5;WINDOW=900;COOLDOWN=60;MAX_REQUESTS=3;MAX_GLOBAL=30
    RESULT='Se houver uma conta ativa com esse e-mail confirmado, enviaremos uma senha temporária. Confira a caixa de entrada e o spam.'
    def __init__(self,identity,mailer,dispatch=None):self.identity=identity;self.mailer=mailer;self.signer=BetaPasswordReset(identity);self.dispatch=dispatch or RecoveryDelivery.submit
    @staticmethod
    def _account(db,email):
        return db.execute("""SELECT u.id,u.email,u.mail_reset_digest,u.mail_reset_expires,u.mail_reset_attempts,u.mail_reset_email
            FROM beta_users u JOIN beta_registrations r ON r.user_id=u.id AND r.state='ready'
            JOIN beta_memberships m ON m.user_id=u.id AND m.workspace=r.workspace
            WHERE u.contact_email=? AND u.email_verified_at IS NOT NULL AND u.active=1""",(email,)).fetchone()
    def _digest(self,stage,account,email,value):return self.signer._digest('mail-'+stage,account,email+'\0'+value)
    def request(self,email):
        email=real_email(email);now=self.identity.clock();code=token_urlsafe(24)+'aA1!';recipient=None;digest=None
        key=sha256(('mail-reset-request:'+email).encode()).hexdigest();global_key='mail-reset-requests-global'
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            db.execute('DELETE FROM beta_login_attempts WHERE created<=?',(now-self.WINDOW,))
            count,last=db.execute('SELECT count(*),max(created) FROM beta_login_attempts WHERE identity=?',(key,)).fetchone()
            total=db.execute('SELECT count(*) FROM beta_login_attempts WHERE identity=?',(global_key,)).fetchone()[0]
            if count>=self.MAX_REQUESTS or total>=self.MAX_GLOBAL or last is not None and now<last+self.COOLDOWN:return dict(result=self.RESULT)
            db.executemany('INSERT INTO beta_login_attempts VALUES(?,?)',((key,now),(global_key,now)))
            row=self._account(db,email)
            if row and self.mailer.configured:
                digest=self._digest('code',row[1],email,code);recipient=email
                db.execute('UPDATE beta_users SET mail_reset_digest=?,mail_reset_expires=?,mail_reset_attempts=0,mail_reset_email=? WHERE id=?',(digest,now+self.TTL,email,row[0]))
        def clear_failed():
            if not recipient:return
            with self.identity.transaction() as db:db.execute('UPDATE beta_users SET mail_reset_digest=NULL,mail_reset_expires=NULL,mail_reset_email=NULL WHERE id=? AND mail_reset_digest=?',(row[0],digest))
        def deliver():
            if not recipient:return
            try:
                with self.identity.transaction(write=False) as db:
                    self.identity.require_available(db)
                    current=self._account(db,recipient)
                    if not current or current[2]!=digest or current[3] is None or current[3]<=self.identity.clock():return
                self.mailer.send_recovery(recipient,code)
            except Exception:
                logging.getLogger(__name__).warning('recovery_delivery_unavailable');clear_failed()
        # Também agenda tarefa vazia para endereço desconhecido; o tempo de
        # resposta não fica ligado à conexão/autenticação do servidor SMTP.
        if not self.dispatch(deliver):clear_failed()
        return dict(result=self.RESULT)
    def verify(self,email,temporary_password):
        email=real_email(email)
        if not isinstance(temporary_password,str) or not re.fullmatch(r'[A-Za-z0-9_!\-]{9,256}',temporary_password):raise AccessDenied('Recuperação indisponível.')
        grant=None
        with self.identity.transaction() as db:
            self.identity.require_available(db);row=self._account(db,email);now=self.identity.clock()
            if row and row[2] and row[2].startswith('mail-code:') and row[3] is not None and now<row[3] and row[4]<self.MAX_ATTEMPTS and row[5]==email:
                if compare_digest(row[2],self._digest('code',row[1],email,temporary_password)):
                    grant=token_urlsafe(32)
                    db.execute('UPDATE beta_users SET mail_reset_digest=?,mail_reset_expires=?,mail_reset_attempts=0 WHERE id=?',(self._digest('grant',row[1],email,grant),now+self.GRANT_TTL,row[0]))
                else:db.execute('UPDATE beta_users SET mail_reset_attempts=mail_reset_attempts+1 WHERE id=?',(row[0],))
        if grant is None:raise AccessDenied('Recuperação indisponível.')
        return dict(grant=grant)
    def reset(self,email,grant,password,confirmation):
        email=real_email(email);Passwords.validate_strong(password)
        if password!=confirmation:raise ValueError('A nova senha e a confirmação devem ser iguais.')
        if not isinstance(grant,str) or not re.fullmatch(r'[A-Za-z0-9_\-]{43}',grant):raise AccessDenied('Recuperação indisponível.')
        # Derivação fora do lock; conferir o grant novamente na transação final.
        salt,digest=Passwords.hash(password)
        with self.identity.transaction() as db:
            self.identity.require_available(db);row=self._account(db,email);now=self.identity.clock()
            if not row or not row[2] or row[3] is None or now>=row[3] or row[5]!=email or not compare_digest(row[2],self._digest('grant',row[1],email,grant)):raise AccessDenied('Recuperação indisponível.')
            db.execute('''UPDATE beta_users SET salt=?,password_hash=?,password_policy='strong',mail_reset_digest=NULL,mail_reset_expires=NULL,mail_reset_email=NULL,mail_reset_attempts=0,
                reset_digest=NULL,reset_expires_at=NULL,reset_attempts=0,email_code_digest=NULL,email_code_expires=NULL,email_code_attempts=0 WHERE id=?''',(salt,digest,row[0]))
            db.execute('DELETE FROM beta_sessions WHERE user_id=?',(row[0],))
            db.execute('DELETE FROM beta_login_attempts WHERE identity IN (?,?)',(sha256(row[1].encode()).hexdigest(),sha256(email.encode()).hexdigest()))
        delivered=False
        try:self.mailer.send_notice(email,'password');delivered=True
        except MailUnavailable:pass
        return dict(result='Senha redefinida. Entre com sua nova senha.',notification_sent=delivered)
