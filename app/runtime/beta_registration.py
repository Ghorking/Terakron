"""Prepare fictitious beta registrations before exposing an HTTP endpoint."""

from uuid import uuid4

from beta_identity import AccessDenied, Passwords
from beta_invites import BetaInvites, fictitious_email


class RegistrationUnavailable(RuntimeError):
    pass


class WorkspacePreparationFailed(RegistrationUnavailable):
    pass


class BetaRegistration:
    NOTICE_VERSION = 'terakron-cadastro-2026-11-16'

    def __init__(self, identity, prepare_workspace, *, limit):
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ValueError('Limite de cadastros inválido.')
        self.identity = identity
        self.invites = BetaInvites(identity)
        self.prepare_workspace = prepare_workspace
        self.limit = limit

    def register(self, email, password, *, accepted_notice, invite, contact_email=None, _verified_signup=None, _outcome=None):
        if accepted_notice != self.NOTICE_VERSION:
            raise AccessDenied('Confirme o aviso vigente para continuar.')
        email = fictitious_email(self.identity, email)
        if contact_email is not None:
            from email_verification import real_email
            contact_email=real_email(contact_email)
        if contact_email is not None:Passwords.validate_strong(password)
        elif isinstance(password,str) and len(password)==6 and password.isascii() and password.isdigit():Passwords.validate_new(password)
        else:Passwords.validate_strong(password)
        salt, password_hash = Passwords.hash(password)
        workspace = str(uuid4())

        # Reserve identity and workspace together. A crash after reservation
        # leaves a disabled account with no membership for operator review.
        user = None
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            proof = _verified_signup(db,email,contact_email) if _verified_signup is not None else self.invites.consume(db, email, invite)
            if proof:
                full = self.limit is not None and db.execute('SELECT count(*) FROM beta_registrations').fetchone()[0] >= self.limit
                if full or db.execute('SELECT 1 FROM beta_users WHERE email=?', (email,)).fetchone():
                    raise RegistrationUnavailable('Cadastro indisponível.')
                user = db.execute('INSERT INTO beta_users(email,salt,password_hash,active) VALUES(?,?,?,0)',
                                  (email, salt, password_hash)).lastrowid
                if _verified_signup is not None:db.execute("UPDATE beta_users SET contact_email=?,email_verified_at=?,password_policy='strong' WHERE id=?",(contact_email,self.identity.clock(),user))
                elif contact_email is not None:db.execute("UPDATE beta_users SET pending_email=?,password_policy='strong' WHERE id=?",(contact_email,user))
                elif len(password)!=6:db.execute("UPDATE beta_users SET password_policy='strong' WHERE id=?",(user,))
                if isinstance(proof,dict) and proof.get('public'):
                    import plan_limits  # 1.0089 r39
                    granted=plan_limits.grant_new_account(db,user,proof.get('promo'),self.identity.clock())
                    if _outcome is not None:_outcome.update(promo_requested=bool(proof.get('promo')),promo_granted=granted)
                db.execute('INSERT INTO beta_registrations VALUES(?,?,?,?,?)',
                           (user, workspace, self.NOTICE_VERSION, self.identity.clock(), 'pending'))
        if user is None:
            raise AccessDenied('Convite indisponível.')

        try:
            # A trusted provisioner creates and validates the encrypted DB.
            # No SQL identity lock is held while it does disk or vault work.
            self.prepare_workspace(workspace)
        except Exception as error:
            with self.identity.transaction() as db:
                db.execute("UPDATE beta_registrations SET state='failed' WHERE user_id=? AND state='pending'",
                           (user,))
            raise WorkspacePreparationFailed('Cadastro temporariamente indisponível.') from error

        with self.identity.transaction() as db:
            self.identity.require_available(db)
            changed = db.execute("UPDATE beta_registrations SET state='ready' WHERE user_id=? AND state='pending'",
                                 (user,)).rowcount
            if changed != 1:
                raise RegistrationUnavailable('Cadastro indisponível.')
            db.execute('INSERT INTO beta_memberships VALUES(?,?,?)', (user, workspace, 'owner'))
            db.execute('UPDATE beta_users SET active=1 WHERE id=?', (user,))
        return workspace
