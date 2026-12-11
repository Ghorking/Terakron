"""Candidate encrypted backup manager; recovery only to a new registered path."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import secrets
import database_backend as database
from platform_lock import DatabaseLock
from encrypted_backups import EncryptedBackups


class BackupManager:
    def __init__(self,database,directory):self.database=Path(database);self.directory=Path(directory)
    @staticmethod
    def validate(path):
        r=database.registry();key=r.key(r.path(path));EncryptedBackups(r.store).validate(path,key)
        with closing(database.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as db:
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'accounts','movements'}<=tables:raise ValueError('Backup financeiro inválido.')
    def create(self,reason='manual'):
        if not self.database.exists():return None
        self.directory.mkdir(parents=True,exist_ok=True)
        destination=self.directory/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'-'+secrets.token_hex(8)+'.sqlite3')
        database.encrypted_copy(self.database,destination);self.validate(destination)
        return destination
    def list(self):
        if not self.directory.exists():return []
        return [dict(name=p.name,bytes=p.stat().st_size) for p in sorted(self.directory.glob('*.sqlite3'),reverse=True)]
    def restore(self,name):
        # Replacing a live file is not part of this integration milestone.
        raise RuntimeError('Use recuperação para novo destino com o servidor parado;restauração integrada pendente.')
