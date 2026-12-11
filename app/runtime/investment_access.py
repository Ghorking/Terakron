"""Per-user investment entitlement, stored and audited in the identity database."""
from beta_identity import AccessDenied
from support_tickets import SupportTickets
from contextvars import ContextVar

protected_request = ContextVar('investment_access_protected_request',default=False)
protected_action = ContextVar('investment_access_protected_action',default='')


class InvestmentAccess:
    def __init__(self, identity, mailer=None):
        self.identity = identity
        self.mailer = mailer

    @staticmethod
    def ensure(db):
        db.execute('CREATE TABLE IF NOT EXISTS beta_investment_access(user_id INTEGER PRIMARY KEY REFERENCES beta_users(id), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), updated_by INTEGER NOT NULL REFERENCES beta_users(id), updated_at REAL NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS beta_investment_access_audit(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES beta_users(id), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), operator_id INTEGER NOT NULL REFERENCES beta_users(id), changed_at REAL NOT NULL)')
        db.execute("CREATE TABLE IF NOT EXISTS beta_investment_access_notifications(audit_id INTEGER PRIMARY KEY REFERENCES beta_investment_access_audit(id), status TEXT NOT NULL CHECK(status IN ('reserved','sent','uncertain','no_email','unavailable')), updated_at REAL NOT NULL)")

    def status(self, token):
        with self.identity.transaction(write=False) as db:
            user = self.identity.session_user(db, token, touch=False)
            exists = db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='beta_investment_access'").fetchone()
            row = db.execute('SELECT enabled FROM beta_investment_access WHERE user_id=?', (user,)).fetchone() if exists else None
            return {'enabled': bool(row and row[0]), 'operator': SupportTickets.is_operator(db, user)}

    def lookup(self, token, identifier):
        if not isinstance(identifier, str) or not 1 <= len(identifier.strip()) <= 254:
            raise ValueError('Informe o identificador do usuário.')
        with self.identity.transaction(write=False) as db:
            actor = self.identity.session_user(db, token, touch=False)
            if not SupportTickets.is_operator(db, actor):
                raise AccessDenied('Acesso restrito ao operador.')
            requested = identifier.strip()
            login = requested if '@' in requested else requested + '@example.invalid'
            matches = db.execute('SELECT id,email FROM beta_users WHERE active=1 AND (lower(email)=lower(?) OR (email_verified_at IS NOT NULL AND lower(contact_email)=lower(?)))', (login,requested)).fetchall()
            if len(matches) != 1:
                raise ValueError('Usuário ativo não encontrado.')
            target, name = matches[0]
            exists = db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='beta_investment_access'").fetchone()
            row = db.execute('SELECT enabled FROM beta_investment_access WHERE user_id=?', (target,)).fetchone() if exists else None
            notices = db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='beta_investment_access_notifications'").fetchone()
            last = db.execute('SELECT n.status FROM beta_investment_access_notifications n JOIN beta_investment_access_audit a ON a.id=n.audit_id WHERE a.user_id=? ORDER BY a.id DESC LIMIT 1',(target,)).fetchone() if notices else None
            return {'user_id': target, 'identifier': name, 'enabled': bool(row and row[0]), 'notification': last[0] if last else None}

    def set_access(self, token, user_id, enabled):
        if type(user_id) is not int or user_id < 1 or type(enabled) is not bool:
            raise ValueError('Confira o usuário e a escolha.')
        event_id=None;recipient=None;notification=None
        with self.identity.transaction() as db:
            actor = self.identity.session_user(db, token, touch=False)
            if not SupportTickets.is_operator(db, actor):
                raise AccessDenied('Acesso restrito ao operador.')
            if not db.execute('SELECT 1 FROM beta_users WHERE id=? AND active=1', (user_id,)).fetchone():
                raise ValueError('Usuário ativo não encontrado.')
            existing={r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name IN ('beta_investment_access','beta_investment_access_audit','beta_investment_access_notifications')")}
            if len(existing)!=3:
                # A trava de identidade permanece ativa durante a cópia cifrada;
                # só adicionamos o esquema depois de validar o backup.
                from encrypted_backups import EncryptedBackups
                from secrets import token_hex
                folder=self.identity.path.parent/'identity-schema-backups'
                folder.mkdir(mode=0o700,exist_ok=True)
                if folder.is_symlink() or folder.is_junction() or not folder.is_dir():raise ValueError('Pasta de backup indisponível.')
                key=self.identity.keys()
                EncryptedBackups(self.identity.store).copy(self.identity.path,key,folder/('antes-investimentos-'+token_hex(12)+'.sqlite3'),key)
            self.ensure(db)
            row = db.execute('SELECT enabled FROM beta_investment_access WHERE user_id=?', (user_id,)).fetchone()
            if row is None or bool(row[0]) != enabled:
                now = self.identity.clock()
                db.execute('INSERT INTO beta_investment_access VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled,updated_by=excluded.updated_by,updated_at=excluded.updated_at', (user_id, int(enabled), actor, now))
                event_id=db.execute('INSERT INTO beta_investment_access_audit(user_id,enabled,operator_id,changed_at) VALUES(?,?,?,?)', (user_id, int(enabled), actor, now)).lastrowid
                if enabled:
                    row=db.execute('SELECT contact_email,email_verified_at FROM beta_users WHERE id=?',(user_id,)).fetchone()
                    recipient=row[0] if row and row[0] and row[1] is not None else None
                    notification='no_email' if not recipient else 'reserved' if self.mailer and getattr(self.mailer,'configured',False) and callable(getattr(self.mailer,'send_investment_access',None)) else 'unavailable'
                    db.execute('INSERT INTO beta_investment_access_notifications VALUES(?,?,?)',(event_id,notification,now))
        if notification=='reserved':
            try:
                self.mailer.send_investment_access(recipient)
                notification='sent'
            except Exception:
                # SMTP pode ter aceitado antes de falhar; nunca reenviar automaticamente.
                notification='uncertain'
            with self.identity.transaction() as db:
                db.execute("UPDATE beta_investment_access_notifications SET status=?,updated_at=? WHERE audit_id=? AND status='reserved'",(notification,self.identity.clock(),event_id))
        return {'user_id': user_id, 'enabled': enabled, 'notification': notification}

    def permits(self, token, workspace):
        try:
            self.identity.authenticate(token, workspace, 'read')
            return self.status(token)['enabled']
        except AccessDenied:
            return False
