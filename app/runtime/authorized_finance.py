"""Isolated persistent-session/finance boundary. Not an HTTP integration.

For writes, identity BEGIN IMMEDIATE serializes cooperating access/role changes, including
other processes. Long work/network/streaming must never run inside this scope.
Two databases do NOT form a distributed atomic transaction. A failure after a
financial commit must be treated as uncertain and queried through command IDs.
"""
from contextlib import contextmanager,closing,ExitStack
from pathlib import Path
from beta_identity import AccessDenied
from tenant_policy import TenantPolicy,Context


class AuthorizedFinance:
    def __init__(self,identity,root,store,envelopes,envelope_provider):
        root=Path(root)
        if root.is_symlink() or root.is_junction():raise ValueError('Raiz inválida.')
        self.root=root.resolve(strict=True)
        if not self.root.is_dir():raise ValueError('Raiz inválida.')
        self.identity=identity;self.store=store;self.envelopes=envelopes;self.provider=envelope_provider

    def _session(self,db,token,workspace,action):
        self.identity.require_available(db)
        workspace=TenantPolicy.workspace(workspace);digest=self.identity.token_digest(token);now=self.identity.clock()
        row=db.execute('SELECT s.user_id,s.created,s.last_seen,u.active FROM beta_sessions s JOIN beta_users u ON u.id=s.user_id WHERE s.digest=?',(digest,)).fetchone()
        if not self.identity.session_is_current(row,now):
            raise AccessDenied('Sessão ou ambiente indisponível.')
        role=db.execute('SELECT role FROM beta_memberships WHERE user_id=? AND workspace=?',(row[0],workspace)).fetchone()
        if not role or action not in TenantPolicy.PERMISSIONS.get(role[0],()):raise AccessDenied('Sessão ou ambiente indisponível.')
        from investment_access import protected_request
        if protected_request.get():
            exists=db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='beta_investment_access'").fetchone()
            enabled=db.execute('SELECT enabled FROM beta_investment_access WHERE user_id=?',(row[0],)).fetchone() if exists else None
            if not enabled or enabled[0]!=1:raise AccessDenied('Acesso a investimentos indisponível.')
        return Context(row[0],workspace)

    def _path(self,context):
        folder=self.root/context.workspace_id;path=folder/'financeiro.sqlite3'
        if folder.is_symlink() or folder.is_junction() or folder.resolve(strict=True).parent!=self.root:
            raise AccessDenied('Ambiente indisponível.')
        if path.is_symlink() or path.is_junction() or not path.is_file() or path.resolve(strict=True).parent!=folder.resolve(strict=True):
            raise AccessDenied('Banco indisponível.')
        return path

    @contextmanager
    def connection(self,session_token,workspace,*,write=False):
        with self.bound(session_token,workspace,write=write) as (db,_context):
            yield db

    def require_write_access(self, session_token, workspace):
        """Authorize parsing before opening the workspace database for the write."""
        with self.identity.transaction(write=False) as db:
            self._path(self._session(db,session_token,workspace,'write'))

    @contextmanager
    def bound(self,session_token,workspace,*,write=False,category_backup=False):
        if type(write) is not bool:raise ValueError('Modo inválido.')
        action='write' if write else 'read'
        # Do not accept user IDs, paths, keys or role names from the caller.
        # The envelope provider is a local snapshot. The unwrap can use HTTPS.
        with self.identity.transaction(write=False) as auth_db:
            context=self._session(auth_db,session_token,workspace,action)
            path=self._path(context)
            reference=(context.workspace_id,'finance')
            envelope=self.provider.get(reference)
        key=self.envelopes.open(envelope,context.workspace_id,'finance')

        def revalidate(auth_db):
            current = self._session(auth_db,session_token,workspace,action)
            if current!=context or self._path(current)!=path or self.provider.get(reference)!=envelope:
                raise AccessDenied('Ambiente ou chave mudou durante a abertura.')
            return current

        if not write:
            if category_backup:
                raise ValueError('Backup de categoria requer gravação autorizada.')
            with ExitStack() as stack:
                with self.identity.transaction(write=False) as auth_db:
                    current = revalidate(auth_db)
                    finance = stack.enter_context(closing(self.store.connect(path,key,readonly=True)))
                yield finance,current
            # Read routes buffer their response. Discard it if access changed during the query.
            with self.identity.transaction(write=False) as auth_db:
                revalidate(auth_db)
            return

        # Re-admit under the identity lock. A logout, permission change or
        # replacement during the vault call must take effect before DB access.
        with self.identity.transaction() as auth_db:
            current = revalidate(auth_db)
            with closing(self.store.connect(path,key,readonly=not write)) as finance:
                try:
                    if write:finance.execute('BEGIN IMMEDIATE')
                    if category_backup:
                        if not write:raise ValueError('Backup de categoria requer gravação autorizada.')
                        from encrypted_backups import EncryptedBackups
                        from secrets import token_hex
                        folder=path.parent/'category-backups'
                        folder.mkdir(mode=0o700,exist_ok=True)
                        if folder.is_symlink() or folder.is_junction() or not folder.is_dir():
                            raise ValueError('Durabilidade do backup indisponível.')
                        EncryptedBackups(self.store).copy(path,key,folder/('antes-'+token_hex(12)+'.sqlite3'),key)
                    if write:
                        import plan_limits  # 1.0089 r39: limite mensal de lançamentos do plano
                        plan=plan_limits.workspace_plan(auth_db,current.workspace_id,self.identity.clock())
                        mark=plan_limits.movement_mark(finance) if plan[2] is not None else None
                    yield finance,current
                    if write and mark is not None:plan_limits.enforce(finance,mark,plan)
                    self._session(auth_db,session_token,workspace,action)
                    # No authentication writes after financial commit. Session
                    # activity is conservatively not extended by this candidate.
                    if write:finance.commit()
                except Exception:
                    finance.rollback();raise
