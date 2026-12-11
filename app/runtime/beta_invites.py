"""Operator-managed invitations bound to a fictitious alias."""

from hashlib import sha256
from hmac import compare_digest, new as hmac_new
import re
from secrets import randbelow

from beta_identity import AccessDenied
from access_policy import CODE_VALIDITY_SECONDS


ALIAS_EMAIL = re.compile(r'[a-z0-9][a-z0-9._-]{1,39}@example\.invalid')


def fictitious_email(identity, value):
    email = identity.email(value)
    if not ALIAS_EMAIL.fullmatch(email):
        raise ValueError('Escolha um apelido com 2 a 40 caracteres válidos.')
    return email


class BetaInvites:
    def __init__(self, identity):
        self.identity = identity

    def _pin_digest(self, email, token):
        message = f'terakron-invite-pin\0{email}\0{token}'.encode('ascii')
        return 'pin:' + hmac_new(self.identity.keys(), message, sha256).hexdigest()

    def issue(self, email, *, ttl=CODE_VALIDITY_SECONDS):
        email = fictitious_email(self.identity, email)
        if type(ttl) is not int or not 60 <= ttl <= 7 * 86400:
            raise ValueError('Prazo de convite inválido.')
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            if db.execute('SELECT 1 FROM beta_users WHERE email=?', (email,)).fetchone():
                raise AccessDenied('Já existe um cadastro para este apelido.')
            previous = db.execute('SELECT digest FROM beta_invites WHERE email=?', (email,)).fetchone()
            token = f'{randbelow(10000):04d}'
            digest = self._pin_digest(email, token)
            while previous and digest == previous[0]:
                token = f'{randbelow(10000):04d}'
                digest = self._pin_digest(email, token)
            db.execute('''INSERT INTO beta_invites(email,digest,expires_at) VALUES(?,?,?)
                          ON CONFLICT(email) DO UPDATE SET digest=excluded.digest,
                          expires_at=excluded.expires_at,revoked_at=NULL,failed_attempts=0''',
                       (email, digest, self.identity.clock() + ttl))
        return token

    def revoke(self, email):
        email = fictitious_email(self.identity, email)
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            if not db.execute('UPDATE beta_invites SET revoked_at=? WHERE email=? AND revoked_at IS NULL',
                              (self.identity.clock(), email)).rowcount:
                return False
            db.execute('''UPDATE beta_users SET active=0,reset_digest=NULL,reset_expires_at=NULL,
                        reset_attempts=0 WHERE email=?''',(email,))
            db.execute('DELETE FROM beta_sessions WHERE user_id=(SELECT id FROM beta_users WHERE email=?)', (email,))
            db.execute('''UPDATE beta_registrations SET state='failed' WHERE state='pending'
                          AND user_id=(SELECT id FROM beta_users WHERE email=?)''', (email,))
        return True

    def consume(self, db, email, token):
        if not isinstance(token, str):
            return False
        now = self.identity.clock()
        row = db.execute('''SELECT digest,failed_attempts FROM beta_invites WHERE email=?
                            AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>?''',
                         (email, now)).fetchone()
        if not row:
            return False
        digest, failures = row
        if digest.startswith('pin:'):
            if failures >= 5 or not re.fullmatch(r'[0-9]{4}', token):
                return False
            valid = compare_digest(digest, self._pin_digest(email, token))
            if not valid:
                db.execute('UPDATE beta_invites SET failed_attempts=failed_attempts+1 WHERE email=?', (email,))
                return False
        elif not re.fullmatch(r'[A-Za-z0-9_-]{43}', token) or not compare_digest(
                digest, sha256(token.encode('ascii')).hexdigest()):
            return False
        db.execute('UPDATE beta_invites SET consumed_at=? WHERE email=?', (now, email))
        return True
