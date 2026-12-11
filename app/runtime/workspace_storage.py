"""Durable encrypted workspace provisioning for the isolated beta candidate."""

from contextvars import ContextVar
import os
from pathlib import Path
import stat

from key_envelopes import KeyUnavailable
from tenant_policy import TenantPolicy


class BootstrapKeys:
    """Allow the legacy schema constructor to access exactly one new database."""

    def __init__(self):
        self.current = ContextVar('beta_bootstrap_database', default=None)

    def get(self, path):
        entry = self.current.get()
        return entry[1] if entry and path == entry[0] else None


class WorkspaceStorage:
    FILE = 'financeiro.sqlite3'
    ENVELOPE = 'finance.envelope'

    def __init__(self, root, store, backups, envelopes, wrap, initialize, bootstrap_keys):
        root = Path(root)
        if root.is_symlink() or root.is_junction():
            raise ValueError('Raiz de ambientes inválida.')
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError('Raiz de ambientes inválida.')
        self.store, self.backups, self.envelopes = store, backups, envelopes
        self.wrap, self.initialize, self.bootstrap_keys = wrap, initialize, bootstrap_keys

    def _folder(self, workspace):
        folder = self.root / TenantPolicy.workspace(workspace)
        if folder.is_symlink() or folder.is_junction():
            raise KeyUnavailable('Ambiente indisponível.')
        return folder

    def get(self, reference):
        workspace, scope = reference
        if scope != 'finance':
            return None
        path = self._folder(workspace) / self.ENVELOPE
        try:
            if not stat.S_ISREG(path.lstat().st_mode) or path.is_junction():
                raise KeyUnavailable('Envelope indisponível.')
            flags = (os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
                     | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0))
            with os.fdopen(os.open(path, flags), 'rb') as stream:
                mode = os.fstat(stream.fileno()).st_mode
                if not stat.S_ISREG(mode) or (os.name == 'posix' and mode & 0o077):
                    raise KeyUnavailable('Permissões do envelope inválidas.')
                data = stream.read(2049)
            if not 1 <= len(data) <= 2048:
                raise KeyUnavailable('Envelope indisponível.')
            return data
        except OSError:
            raise KeyUnavailable('Envelope indisponível.') from None

    @staticmethod
    def _sync_directory(path):
        if os.name == 'posix':
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def prepare(self, workspace):
        folder = self._folder(workspace)
        folder.mkdir(mode=0o700)
        database = folder / self.FILE
        envelope = self.wrap(workspace)
        key = self.envelopes.open(envelope, workspace, 'finance')
        scope = self.bootstrap_keys.current.set((database, key))
        try:
            self.initialize(database)
        finally:
            self.bootstrap_keys.current.reset(scope)

        # Publish the envelope last. A failed signup remains disabled and its
        # directory is left for inspection. Never reopen or replace an old one.
        verified = self.backups.validate(database, key)
        if not {'accounts', 'movements', 'lifecycle_entries', 'audit_log'} <= set(verified['tables']):
            raise RuntimeError('Esquema financeiro incompleto.')
        for suffix in ('-wal', '-journal', '-shm'):
            if Path(str(database) + suffix).exists():
                raise RuntimeError('Arquivos auxiliares pendentes na nova base.')
        os.chmod(database, 0o600)
        with database.open('r+b') as stream:
            os.fsync(stream.fileno())
        descriptor = os.open(folder / self.ENVELOPE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(envelope)
            stream.flush()
            os.fsync(stream.fileno())
        self._sync_directory(folder)
        self._sync_directory(self.root)
