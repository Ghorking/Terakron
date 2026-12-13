"""Identidade persistente isolada por usuário e workspace.

HTTP coordena cadastro por convite, verificação de e-mail e recuperação;
este módulo valida credenciais, sessões, vínculos e transações da identidade.
"""
from contextlib import closing,contextmanager
import hashlib,hmac,re,secrets,time
from tenant_policy import TenantPolicy,Context


class AccessDenied(PermissionError):pass


class Passwords:
    @staticmethod
    def validate_strong(value):
        if (not isinstance(value,str) or not 9<=len(value)<=256 or len(value.encode())>1024
            or not re.search(r'[a-z]',value) or not re.search(r'[A-Z]',value) or not re.search(r'[0-9]',value)
            or not re.search(r'[^A-Za-z0-9\s]',value) or any(c.isspace() or c=='\ufeff' for c in value)):
            raise ValueError('Use pelo menos nove caracteres, com maiúscula, minúscula, número e símbolo, sem espaços.')
        return value
    @staticmethod
    def validate_new(value):
        if not isinstance(value,str) or not re.fullmatch(r'[0-9]{6}',value):
            raise ValueError('Use uma nova senha com seis dígitos numéricos.')
        return value

    @staticmethod
    def validate(value):
        if isinstance(value,str) and re.fullmatch(r'[0-9]{6}',value):
            return value
        if not isinstance(value,str) or not 9<=len(value)<=256 or len(value.encode())>1024:
            raise ValueError('Informe uma senha válida.')
        return value
    @classmethod
    def hash(cls,value):
        cls.validate(value);salt=secrets.token_bytes(16)
        digest=hashlib.scrypt(value.encode(),salt=salt,n=2**15,r=8,p=3,maxmem=64*1024*1024,dklen=32)
        return salt,digest
    @classmethod
    def verify(cls,value,salt,digest):
        try:cls.validate(value)
        except ValueError:return False
        computed=hashlib.scrypt(value.encode(),salt=salt,n=2**15,r=8,p=3,maxmem=64*1024*1024,dklen=32)
        return hmac.compare_digest(computed,digest)


class BetaIdentity:
    IDLE=30*60;ABSOLUTE=12*60*60;ATTEMPT_WINDOW=15*60;MAX_ATTEMPTS=5
    # C08 (08/12/2026): a sessão expira por inatividade e, mesmo em uso contínuo, 12 h depois de criada.
    def __init__(self,store,path,key_provider,clock=time.time,*,idle_seconds=None):
        self.store=store;self.path=path;self.keys=key_provider;self.clock=clock
        if idle_seconds is not None:
            if type(idle_seconds) is not int or idle_seconds<=0:
                raise ValueError('Prazo de sessão inválido.')
            self.IDLE=idle_seconds
        self.dummy=Passwords.hash(secrets.token_urlsafe(32))
        with self.transaction() as db:
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            allowed={'beta_users','beta_memberships','beta_sessions','beta_login_attempts','beta_recovery_lock',
                     'beta_registrations','beta_entry_limits','beta_invites','beta_signup_flows',
                     'beta_temporary_owner_access','beta_second_factors','beta_factor_flows','beta_factor_challenges','beta_factor_backups','beta_factor_mail_budget','beta_trusted_browsers','beta_release_deliveries',
                     'beta_card_diagnostics','beta_closure_codes','beta_login_approvals',
                     'beta_support_tickets','beta_support_operators','beta_support_assignments',
                     'beta_investment_access','beta_investment_access_audit','beta_investment_access_notifications'}
            if tables-allowed:
                raise AccessDenied('Esquema de identidade incompatível; nenhuma conversão automática permitida.')
            db.executescript('''BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS beta_recovery_lock(id INTEGER PRIMARY KEY CHECK(id=1),recovery_id TEXT NOT NULL UNIQUE,created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS beta_users(id INTEGER PRIMARY KEY,email TEXT NOT NULL UNIQUE,salt BLOB NOT NULL,password_hash BLOB NOT NULL,active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)));
            CREATE TABLE IF NOT EXISTS beta_memberships(user_id INTEGER NOT NULL REFERENCES beta_users(id),workspace TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN('owner','editor','reader')),PRIMARY KEY(user_id,workspace));
            CREATE TABLE IF NOT EXISTS beta_sessions(digest TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES beta_users(id),created REAL NOT NULL,last_seen REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS beta_login_approvals(request TEXT PRIMARY KEY,ticket TEXT UNIQUE NOT NULL,user_id INTEGER NOT NULL REFERENCES beta_users(id) ON DELETE CASCADE,anchor TEXT NOT NULL REFERENCES beta_sessions(digest) ON DELETE CASCADE,workspace TEXT NOT NULL,expires REAL NOT NULL,state TEXT NOT NULL,created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS beta_login_attempts(identity TEXT NOT NULL,created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS beta_registrations(
                user_id INTEGER PRIMARY KEY REFERENCES beta_users(id),
                workspace TEXT NOT NULL UNIQUE,
                notice_version TEXT NOT NULL,
                accepted_at REAL NOT NULL,
                state TEXT NOT NULL CHECK(state IN('pending','ready','failed'))
            );
            CREATE TABLE IF NOT EXISTS beta_entry_limits(
                operation TEXT PRIMARY KEY CHECK(operation IN('register','login')),
                window INTEGER NOT NULL, hits INTEGER NOT NULL CHECK(hits>0)
            );
            CREATE TABLE IF NOT EXISTS beta_invites(
                email TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE, expires_at REAL NOT NULL,
                consumed_at REAL, revoked_at REAL
            );
            CREATE INDEX IF NOT EXISTS beta_attempts_window ON beta_login_attempts(identity,created);
            CREATE TABLE IF NOT EXISTS beta_signup_flows(
                email TEXT PRIMARY KEY,contact_email TEXT NOT NULL,flow_digest TEXT NOT NULL UNIQUE,
                invite_digest TEXT NOT NULL,notice_version TEXT NOT NULL,code_digest TEXT,expires_at REAL NOT NULL,
                sent_at REAL NOT NULL,send_window REAL NOT NULL,send_count INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,grant_digest TEXT,grant_expires REAL,verified_at REAL
            );
            COMMIT;''')
            db.execute('BEGIN IMMEDIATE')
            if not any(row[1]=='failed_attempts' for row in db.execute('PRAGMA table_info(beta_invites)')):
                db.execute('ALTER TABLE beta_invites ADD COLUMN failed_attempts INTEGER NOT NULL DEFAULT 0 CHECK(failed_attempts BETWEEN 0 AND 5)')
            user_columns = {row[1] for row in db.execute('PRAGMA table_info(beta_users)')}
            for name, declaration in (
                ('reset_digest', 'TEXT'),
                ('reset_expires_at', 'REAL'),
                ('reset_attempts', 'INTEGER NOT NULL DEFAULT 0 CHECK(reset_attempts BETWEEN 0 AND 5)'),
                ('contact_email', 'TEXT'),
                ('mail_reset_digest', 'TEXT'),
                ('mail_reset_expires', 'REAL'),
                ('mail_reset_attempts', 'INTEGER NOT NULL DEFAULT 0 CHECK(mail_reset_attempts BETWEEN 0 AND 5)'),
                ('mail_reset_email', 'TEXT'),
                ('password_policy', "TEXT NOT NULL DEFAULT 'legacy' CHECK(password_policy IN('legacy','strong'))"),
                ('display_name', "TEXT NOT NULL DEFAULT ''"),
                ('postal_address', "TEXT NOT NULL DEFAULT ''"),
                ('profile_revision', 'INTEGER NOT NULL DEFAULT 0'),
                ('release_notice_seen', 'TEXT'),
                ('release_news_opted_out', 'INTEGER NOT NULL DEFAULT 0 CHECK(release_news_opted_out IN (0,1))'),
                ('email_verified_at', 'REAL'),
                ('pending_email', 'TEXT'),
                ('email_code_digest', 'TEXT'),
                ('email_code_expires', 'REAL'),
                ('email_code_attempts', 'INTEGER NOT NULL DEFAULT 0'),
                ('email_code_sent_at', 'REAL'),
                ('email_send_window', 'REAL'),
                ('email_send_count', 'INTEGER NOT NULL DEFAULT 0'),
            ):
                if name not in user_columns:
                    db.execute(f'ALTER TABLE beta_users ADD COLUMN {name} {declaration}')
            from release_delivery import ReleaseDelivery
            ReleaseDelivery.install(db)
            from account_closure_confirmation import AccountClosureConfirmation
            AccountClosureConfirmation.install(db)
            import plan_limits  # 1.0089 r39: planos e promoção Natal2026
            plan_limits.install(db)
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS beta_verified_email ON beta_users(contact_email) WHERE email_verified_at IS NOT NULL')

    @contextmanager
    def transaction(self,*,write=True,existing=False):
        options={'existing':True} if existing else {}
        with closing(self.store.connect(self.path,self.keys(),readonly=not write,**options)) as db:
            try:db.execute('BEGIN IMMEDIATE' if write else 'BEGIN');yield db;db.commit()
            except Exception:db.rollback();raise

    @staticmethod
    def email(value):
        if not isinstance(value,str) or not 3<=len(value)<=254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value):raise ValueError('E-mail inválido.')
        return value.strip().casefold()

    def provision_user(self,email,password):
        """Trusted operator-only API. No unauthenticated HTTP binding is allowed."""
        email=self.email(email);salt,digest=Passwords.hash(password)
        with self.transaction() as db:
            self.require_available(db)
            if db.execute('SELECT 1 FROM beta_users WHERE contact_email=? AND email_verified_at IS NOT NULL',(email,)).fetchone():raise ValueError('Identidade indisponível.')
            return db.execute('INSERT INTO beta_users(email,salt,password_hash) VALUES(?,?,?)',(email,salt,digest)).lastrowid

    def provision_membership(self,user,workspace,role):
        """Trusted operator-only API, pending invitation/product workflow."""
        if type(user) is not int or user<1:raise ValueError('Usuário inválido.')
        TenantPolicy.workspace(workspace)
        if role not in TenantPolicy.PERMISSIONS:raise ValueError('Papel inválido.')
        with self.transaction() as db:
            self.require_available(db)
            db.execute('INSERT INTO beta_memberships VALUES(?,?,?) ON CONFLICT(user_id,workspace) DO UPDATE SET role=excluded.role',(user,workspace,role))

    @staticmethod
    def token_digest(token):
        if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise AccessDenied('Sessão inválida.')
        return hashlib.sha256(token.encode()).hexdigest()

    def login(self,email,password):
        return self._login(email,password,beta_only=False)[0]

    def login_beta(self,email,password):
        return self._login(email,password,beta_only=True)

    def verify_beta_password(self,email,password):
        """Password proof for second-factor coordination; never creates a session."""
        return self._login(email,password,beta_only=True,password_only=True)

    def _login(self,email,password,*,beta_only,password_only=False):
        try:email=self.email(email)
        except ValueError:email='invalid-email'
        now=self.clock();identity=hashlib.sha256(email.encode()).hexdigest();success=False;token=None;workspace=None
        # Failures are committed before raising, preserving rate limits across
        # processes and service restarts. Unknown users pay the same scrypt cost.
        with self.transaction() as db:
            self.require_available(db)
            db.execute('DELETE FROM beta_login_attempts WHERE created<=?',(now-self.ATTEMPT_WINDOW,))
            attempts=db.execute('SELECT count(*) FROM beta_login_attempts WHERE identity=?',(identity,)).fetchone()[0]
            if attempts<self.MAX_ATTEMPTS:
                matches=db.execute('SELECT id,salt,password_hash,active FROM beta_users WHERE email=? OR (contact_email=? AND email_verified_at IS NOT NULL)',(email,email)).fetchall()
                row=matches[0] if len(matches)==1 else None
                salt,digest=(row[1],row[2]) if row else self.dummy
                verified=Passwords.verify(password,salt,digest)
                if row and row[3] and verified:
                    if beta_only:
                        ready=db.execute("""SELECT r.workspace FROM beta_registrations r
                            JOIN beta_memberships m ON m.user_id=r.user_id AND m.workspace=r.workspace
                            WHERE r.user_id=? AND r.state='ready'""",(row[0],)).fetchone()
                        workspace=ready[0] if ready else None
                    if not beta_only or workspace is not None:
                        if password_only:
                            token=dict(user_id=row[0],password_stamp=hashlib.sha256(salt+digest).hexdigest())
                        else:
                            token=secrets.token_urlsafe(32)
                            db.execute('INSERT INTO beta_sessions VALUES(?,?,?,?)',(self.token_digest(token),row[0],now,now))
                        db.execute('DELETE FROM beta_login_attempts WHERE identity=?',(identity,));success=True
                if not success:db.execute('INSERT INTO beta_login_attempts VALUES(?,?)',(identity,now))
        if not success:raise AccessDenied('Acesso indisponível; confira as credenciais ou tente mais tarde.')
        return token,workspace

    def session_is_current(self, row, now):
        return bool(row and row[3] and row[1]<=now<row[1]+self.ABSOLUTE and row[2]<=now<row[2]+self.IDLE)

    def authenticate(self,token,workspace,action):
        workspace=TenantPolicy.workspace(workspace);digest=self.token_digest(token);now=self.clock();context=None
        with self.transaction() as db:
            self.require_available(db)
            row=db.execute('SELECT s.user_id,s.created,s.last_seen,u.active FROM beta_sessions s JOIN beta_users u ON u.id=s.user_id WHERE s.digest=?',(digest,)).fetchone()
            if self.session_is_current(row,now):
                role=db.execute('SELECT role FROM beta_memberships WHERE user_id=? AND workspace=?',(row[0],workspace)).fetchone()
                if role and action in TenantPolicy.PERMISSIONS.get(role[0],()):
                    db.execute('UPDATE beta_sessions SET last_seen=? WHERE digest=?',(now,digest));context=Context(row[0],workspace)
            elif row:db.execute('DELETE FROM beta_sessions WHERE digest=?',(digest,))
        if context is None:raise AccessDenied('Sessão ou ambiente indisponível.')
        return context

    def resume(self,token):
        """Descobre somente o ambiente da sessão já autenticada, sem criar token."""
        digest=self.token_digest(token)
        with self.transaction() as db:
            self.require_available(db)
            row=db.execute("""SELECT r.workspace FROM beta_sessions s
                JOIN beta_registrations r ON r.user_id=s.user_id AND r.state='ready'
                JOIN beta_memberships m ON m.user_id=s.user_id AND m.workspace=r.workspace
                WHERE s.digest=? ORDER BY r.workspace LIMIT 1""",(digest,)).fetchone()
        if not row:raise AccessDenied('Sessão ou ambiente indisponível.')
        context=self.authenticate(token,row[0],'read')
        return dict(workspace=context.workspace_id)

    def session_user(self,db,token,*,touch=True):
        """Revalida a sessão na mesma transação que altera o próprio cadastro."""
        self.require_available(db);now=self.clock();digest=self.token_digest(token)
        row=db.execute('SELECT s.user_id,s.created,s.last_seen,u.active FROM beta_sessions s JOIN beta_users u ON u.id=s.user_id WHERE s.digest=?',(digest,)).fetchone()
        if not self.session_is_current(row,now):raise AccessDenied('Sessão indisponível.')
        member=db.execute("SELECT m.role FROM beta_registrations r JOIN beta_memberships m ON m.user_id=r.user_id AND m.workspace=r.workspace WHERE r.user_id=? AND r.state='ready'",(row[0],)).fetchone()
        if not member or 'read' not in TenantPolicy.PERMISSIONS.get(member[0],()):raise AccessDenied('Sessão indisponível.')
        if touch:
            db.execute('UPDATE beta_sessions SET last_seen=? WHERE digest=?',(now,digest))
        return row[0]

    def logout(self,token):
        digest=self.token_digest(token)
        with self.transaction() as db:db.execute('DELETE FROM beta_sessions WHERE digest=?',(digest,))

    def change_password(self,token,current_password,new_password):
        """Altera a senha em uma sessão vigente e retorna o destinatário confirmado."""
        Passwords.validate_strong(new_password)
        success=False
        with self.transaction() as db:
            user=self.session_user(db,token,touch=False)
            now=self.clock()
            salt,digest,recipient=db.execute('''SELECT salt,password_hash,
                CASE WHEN email_verified_at IS NOT NULL THEN contact_email END
                FROM beta_users WHERE id=?''',(user,)).fetchone()
            identity=hashlib.sha256(('password-change:'+str(user)).encode()).hexdigest()
            db.execute('DELETE FROM beta_login_attempts WHERE created<=?',(now-self.ATTEMPT_WINDOW,))
            attempts=db.execute('SELECT count(*) FROM beta_login_attempts WHERE identity=?',(identity,)).fetchone()[0]
            if attempts<self.MAX_ATTEMPTS:
                if Passwords.verify(current_password,salt,digest):
                    salt,password_hash=Passwords.hash(new_password)
                    db.execute('''UPDATE beta_users SET salt=?,password_hash=?,reset_digest=NULL,
                        reset_expires_at=NULL,reset_attempts=0,mail_reset_digest=NULL,mail_reset_expires=NULL,mail_reset_email=NULL,mail_reset_attempts=0,email_code_digest=NULL,email_code_expires=NULL,email_code_attempts=0,password_policy='strong' WHERE id=?''',(salt,password_hash,user))
                    db.execute('DELETE FROM beta_sessions WHERE user_id=?',(user,))
                    db.execute('DELETE FROM beta_login_attempts WHERE identity=?',(identity,))
                    success=True
                else:db.execute('INSERT INTO beta_login_attempts VALUES(?,?)',(identity,now))
        if not success:raise AccessDenied('Sessão ou credenciais indisponíveis.')
        return recipient


    @staticmethod
    def require_available(db):
        if db.execute('SELECT 1 FROM beta_recovery_lock').fetchone():
            raise AccessDenied('Identidade restaurada aguarda revisão do operador.')

    def quarantine_recovered_identity(self,recovery_id):
        """Operator-only, candidate identity DB only. No unlock/activation API.

        Call on an isolated restored copy before runtime access. Does not cover
        legacy Auth, external tokens, or stop another service using old code.
        """
        from uuid import UUID
        if not isinstance(recovery_id,str):raise ValueError('Recuperação inválida.')
        try:parsed=UUID(recovery_id)
        except (ValueError,AttributeError):raise ValueError('Recuperação inválida.') from None
        if str(parsed)!=recovery_id or parsed.version!=4:raise ValueError('Recuperação inválida.')
        with self.transaction() as db:
            row=db.execute('SELECT recovery_id FROM beta_recovery_lock WHERE id=1').fetchone()
            if row:
                if row[0]!=recovery_id:raise AccessDenied('Identidade já bloqueada por outra recuperação.')
                return False
            db.execute('INSERT INTO beta_recovery_lock VALUES(1,?,?)',(recovery_id,self.clock()))
            db.execute('DELETE FROM beta_signup_flows')
            db.execute('DELETE FROM beta_sessions')
            db.execute('DELETE FROM beta_memberships')
            db.execute('UPDATE beta_users SET active=0,reset_digest=NULL,reset_expires_at=NULL,reset_attempts=0,mail_reset_digest=NULL,mail_reset_expires=NULL,mail_reset_email=NULL,mail_reset_attempts=0')
        return True
