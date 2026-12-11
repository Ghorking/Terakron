"""Operator-issued recovery for a registered beta account."""
from hashlib import sha256
from hmac import compare_digest, new as hmac_new
import re
from secrets import randbelow, token_urlsafe

from beta_identity import AccessDenied, Passwords
from beta_invites import fictitious_email
from access_policy import CODE_VALIDITY_SECONDS


class BetaPasswordReset:
    CODE_TTL = CODE_VALIDITY_SECONDS
    GRANT_TTL = 5 * 60
    MAX_ATTEMPTS = 5

    def __init__(self, identity):
        self.identity = identity

    def _digest(self, stage, email, value):
        message = '\0'.join(('terakron-password-reset', stage, email, value)).encode('ascii')
        return stage + ':' + hmac_new(self.identity.keys(), message, sha256).hexdigest()

    def _email(self,value):
        email=self.identity.email(value)
        with self.identity.transaction() as db:
            rows=db.execute('SELECT email FROM beta_users WHERE email=? OR (contact_email=? AND email_verified_at IS NOT NULL)',(email,email)).fetchall()
        if len(rows)==1:return rows[0][0]
        if rows:raise AccessDenied('Recuperação indisponível.')
        return fictitious_email(self.identity,email)

    def requires_strong(self,email):
        return True

    @staticmethod
    def _active(db, email):
        return db.execute("""
            SELECT u.id,u.reset_digest,u.reset_expires_at,u.reset_attempts FROM beta_users u
            JOIN beta_registrations r ON r.user_id=u.id AND r.state='ready'
            JOIN beta_memberships m ON m.user_id=u.id AND m.workspace=r.workspace
            WHERE u.email=? AND u.active=1
            """,(email,)).fetchone()

    def issue(self, email):
        email = self._email(email)
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            account = self._active(db,email)
            if not account:
                raise AccessDenied('Conta ativa não encontrada.')
            code = f'{randbelow(10000):04d}'
            digest = self._digest('code',email,code)
            while digest == account[1]:
                code = f'{randbelow(10000):04d}'
                digest = self._digest('code',email,code)
            db.execute('UPDATE beta_users SET reset_digest=?,reset_expires_at=?,reset_attempts=0 WHERE id=?',
                       (digest,self.identity.clock()+self.CODE_TTL,account[0]))
        return code

    def verify_code(self, email, code):
        email = self._email(email)
        if not isinstance(code,str) or not re.fullmatch(r'[0-9]{4}',code):
            raise AccessDenied('Código de recuperação indisponível.')
        grant = None
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            account = self._active(db,email)
            now = self.identity.clock()
            if account and account[1] and account[1].startswith('code:') and (account[2] or 0)>now and account[3]<self.MAX_ATTEMPTS:
                if compare_digest(account[1],self._digest('code',email,code)):
                    grant = token_urlsafe(32)
                    db.execute('UPDATE beta_users SET reset_digest=?,reset_expires_at=?,reset_attempts=0 WHERE id=?',
                               (self._digest('grant',email,grant),now+self.GRANT_TTL,account[0]))
                else:
                    db.execute('UPDATE beta_users SET reset_attempts=reset_attempts+1 WHERE id=?',(account[0],))
        if not grant:
            raise AccessDenied('Código de recuperação indisponível.')
        return grant

    def reset(self, email, grant, password, confirmation=None):
        email = self._email(email)
        if not isinstance(grant,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',grant):
            raise AccessDenied('Recuperação indisponível.')
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            account = self._active(db,email)
            expected = self._digest('grant',email,grant)
            if not account or not account[1] or (account[2] or 0)<=self.identity.clock() or not compare_digest(account[1],expected):
                raise AccessDenied('Recuperação indisponível.')
            Passwords.validate_strong(password)
            if confirmation is not None and password!=confirmation:raise ValueError('A nova senha e a confirmação devem ser iguais.')
            salt, digest = Passwords.hash(password)
            db.execute('''UPDATE beta_users SET salt=?,password_hash=?,reset_digest=NULL,
                          reset_expires_at=NULL,reset_attempts=0,email_code_digest=NULL,email_code_expires=NULL,email_code_attempts=0,password_policy='strong',mail_reset_digest=NULL,mail_reset_expires=NULL,mail_reset_email=NULL,mail_reset_attempts=0 WHERE id=?''',(salt,digest,account[0]))
            db.execute('DELETE FROM beta_sessions WHERE user_id=?',(account[0],))
            verified=db.execute('SELECT contact_email FROM beta_users WHERE id=? AND email_verified_at IS NOT NULL',(account[0],)).fetchone()
            db.execute('DELETE FROM beta_login_attempts WHERE identity IN (?,?)',(sha256(email.encode()).hexdigest(),sha256((verified[0] if verified and verified[0] else email).encode()).hexdigest()))
