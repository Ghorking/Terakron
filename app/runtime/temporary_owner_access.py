"""Short-lived, bounded bearer credentials for a configured owner account."""
import re
import secrets

from beta_identity import AccessDenied


class TemporaryOwnerAccess:
    LIFETIME = 15 * 60
    MAX_ENTRIES = 5
    TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')

    def __init__(self, identity, owner_email):
        self.identity = identity
        self.owner_email = identity.email(owner_email)

    @staticmethod
    def install(db):
        db.execute("""CREATE TABLE IF NOT EXISTS beta_temporary_owner_access(
            digest TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES beta_users(id),
            expires REAL NOT NULL,
            remaining INTEGER NOT NULL CHECK(remaining BETWEEN 0 AND 5),
            revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1))
        )""")

    def _owner(self, db):
        matches = db.execute("""SELECT id FROM beta_users
            WHERE email=? OR (contact_email=? AND email_verified_at IS NOT NULL)""",
            (self.owner_email,self.owner_email)).fetchall()
        if len(matches) != 1:
            return None
        return db.execute("""SELECT u.id,r.workspace FROM beta_users u
            JOIN beta_registrations r ON r.user_id=u.id AND r.state='ready'
            JOIN beta_memberships m ON m.user_id=u.id AND m.workspace=r.workspace
            WHERE u.id=? AND u.active=1 AND m.role='owner'""", (matches[0][0],)).fetchone()

    def _authorized_owner(self, db, session):
        actor = self.identity.session_user(db, session)
        owner = self._owner(db)
        if not owner or owner[0] != actor:
            raise AccessDenied('Acesso temporário indisponível.')
        return actor

    def issue(self, session):
        token = secrets.token_urlsafe(32)
        with self.identity.transaction() as db:
            actor = self._authorized_owner(db, session)
            now = self.identity.clock()
            db.execute('DELETE FROM beta_temporary_owner_access WHERE user_id=? AND expires<=?', (actor, now))
            db.execute('UPDATE beta_temporary_owner_access SET revoked=1 WHERE user_id=? AND revoked=0', (actor,))
            db.execute("""INSERT INTO beta_temporary_owner_access(digest,user_id,expires,remaining)
                VALUES(?,?,?,?)""", (self.identity.token_digest(token), actor, now+self.LIFETIME, self.MAX_ENTRIES))
        return token

    def can_manage(self, session):
        try:
            with self.identity.transaction() as db:
                self._authorized_owner(db, session)
            return True
        except AccessDenied:
            return False

    def revoke(self, session):
        with self.identity.transaction() as db:
            actor = self._authorized_owner(db, session)
            db.execute('UPDATE beta_temporary_owner_access SET revoked=1 WHERE user_id=? AND revoked=0', (actor,))

    def redeem(self, token):
        if not isinstance(token, str) or not self.TOKEN.fullmatch(token):
            raise AccessDenied('Acesso temporário indisponível.')
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            owner = self._owner(db)
            if not owner:
                raise AccessDenied('Acesso temporário indisponível.')
            now = self.identity.clock()
            changed = db.execute("""UPDATE beta_temporary_owner_access SET remaining=remaining-1
                WHERE digest=? AND user_id=? AND expires>? AND remaining>0 AND revoked=0""",
                (self.identity.token_digest(token), owner[0], now)).rowcount
            if changed != 1:
                raise AccessDenied('Acesso temporário indisponível.')
            session = secrets.token_urlsafe(32)
            db.execute('INSERT INTO beta_sessions VALUES(?,?,?,?)',
                       (self.identity.token_digest(session), owner[0], now, now))
        return session, owner[1]
