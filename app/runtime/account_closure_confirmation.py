"""Single-use e-mail confirmation for the final account closure transaction."""
import hashlib
import hmac
import re
import secrets

from access_policy import CODE_VALIDITY_SECONDS
from finance_validation import FinanceValidationError
from transactional_mail import MailUnavailable


class AccountClosureConfirmation:
    COOLDOWN = 60
    MAX_ATTEMPTS = 5

    def __init__(self, identity, mailer):
        self.identity = identity
        self.mailer = mailer

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS beta_closure_codes(
            user_id INTEGER PRIMARY KEY REFERENCES beta_users(id) ON DELETE CASCADE,
            digest TEXT NOT NULL, expires_at REAL NOT NULL, sent_at REAL NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            session_digest TEXT NOT NULL)''')

    def digest(self, user, address, session_digest, code):
        payload = '\0'.join(('account-closure', str(user), address, session_digest, code))
        return hmac.new(self.identity.keys(), payload.encode(), hashlib.sha256).hexdigest()

    def request(self, token):
        code = f'{secrets.randbelow(1000000):06d}'
        now = self.identity.clock()
        session_digest = self.identity.token_digest(token)
        with self.identity.transaction() as db:
            user = self.identity.session_user(db, token)
            address = db.execute('''SELECT contact_email FROM beta_users WHERE id=?
                                    AND email_verified_at IS NOT NULL''', (user,)).fetchone()
            if not address or not address[0]:
                raise FinanceValidationError('Confirme seu e-mail em Meu cadastro antes de solicitar o encerramento.')
            address = address[0]
            previous = db.execute('SELECT sent_at FROM beta_closure_codes WHERE user_id=?',(user,)).fetchone()
            if previous and now < previous[0] + self.COOLDOWN:
                raise FinanceValidationError('Aguarde um minuto antes de solicitar outro código.',code='104')
            digest = self.digest(user, address, session_digest, code)
            db.execute('''INSERT INTO beta_closure_codes VALUES(?,?,?,?,0,?)
                          ON CONFLICT(user_id) DO UPDATE SET digest=excluded.digest,
                          expires_at=excluded.expires_at,sent_at=excluded.sent_at,attempts=0,
                          session_digest=excluded.session_digest''',
                       (user,digest,now+CODE_VALIDITY_SECONDS,now,session_digest))
        try:
            self.mailer.send_closure_code(address,code)
        except MailUnavailable:
            with self.identity.transaction() as db:
                db.execute('UPDATE beta_closure_codes SET expires_at=0 WHERE user_id=? AND digest=?',(user,digest))
            raise
        return {'expires_in':CODE_VALIDITY_SECONDS}

    def consume(self, db, token, code, *, acknowledges_irrecoverable_data):
        """Return the authenticated user on success. Caller commits with the final operation.

        Return None on rejection so the caller can commit a failed attempt.
        """
        if acknowledges_irrecoverable_data is not True:
            raise FinanceValidationError('Marque a ciência sobre a exclusão definitiva dos dados.')
        user = self.identity.session_user(db,token)
        session_digest = self.identity.token_digest(token)
        row = db.execute('''SELECT c.digest,c.expires_at,c.attempts,u.contact_email
                            FROM beta_closure_codes c JOIN beta_users u ON u.id=c.user_id
                            WHERE c.user_id=? AND c.session_digest=? AND u.email_verified_at IS NOT NULL
                            AND u.contact_email IS NOT NULL''',(user,session_digest)).fetchone()
        if not row or self.identity.clock() >= row[1] or row[2] >= self.MAX_ATTEMPTS:
            return None
        valid_format = isinstance(code,str) and re.fullmatch(r'[0-9]{6}',code)
        if not valid_format or not hmac.compare_digest(row[0],self.digest(user,row[3],session_digest,code)):
            db.execute('UPDATE beta_closure_codes SET attempts=attempts+1 WHERE user_id=?',(user,))
            return None
        db.execute('DELETE FROM beta_closure_codes WHERE user_id=?',(user,))
        return user
