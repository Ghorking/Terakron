"""P32B isolado: cópias cifradas verificadas, sem migração in-place ou exportação clara."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import secrets

from encrypted_store import EncryptionUnavailable


class EncryptedBackups:
    def __init__(self,store):self.store=store

    @staticmethod
    def key(key):
        if type(key) is not bytes or len(key)!=32:raise ValueError('Chave deve conter32bytes.')
        return key

    @staticmethod
    def fingerprint(db):
        """Compara esquema, conteúdo e metadados; hashes nunca contêm chave."""
        tables={}
        schema=db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name").fetchall()
        for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            quoted='"'+name.replace('"','""')+'"'
            # Mesmo formato das provas anteriores: lista de tuplas ordenada por repr.
            # Alimentar o hash por linha evita duas cópias integrais dos anexos.
            rows = sorted(repr(row) for row in db.execute('SELECT * FROM ' + quoted))
            digest = hashlib.sha256(b'[')
            for index, row in enumerate(rows):
                if index:
                    digest.update(b', ')
                digest.update(row.encode())
            digest.update(b']')
            tables[name] = digest.hexdigest()
        return dict(schema=hashlib.sha256(repr(schema).encode()).hexdigest(),tables=tables,
                    user_version=db.execute('PRAGMA user_version').fetchone()[0],
                    application_id=db.execute('PRAGMA application_id').fetchone()[0])

    def validate(self,path,key):
        with closing(self.store.connect(path,key,readonly=True)) as db:
            db.execute('BEGIN')
            if db.execute('PRAGMA cipher_integrity_check').fetchall():raise EncryptionUnavailable('Integridade criptográfica inválida.')
            if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise EncryptionUnavailable('Integridade lógica inválida.')
            if db.execute('PRAGMA foreign_key_check').fetchall():raise EncryptionUnavailable('Referências inválidas.')
            return self.fingerprint(db)

    def _export(self,db,destination,key):
        self.key(key)
        destination=Path(destination)
        if destination.is_symlink():raise FileExistsError('Destino já existe; preservar.')
        destination=destination.resolve()
        if destination.exists():raise FileExistsError('Destino já existe; preservar.')
        if not destination.parent.is_dir():raise ValueError('Diretório de destino ausente.')
        temporary=destination.with_name('.'+destination.name+'.'+secrets.token_hex(16)+'.partial')
        descriptor=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(descriptor)
        attached=False
        try:
            db.execute('ATTACH DATABASE ? AS protected_copy KEY "x\''+key.hex()+'\'"',(str(temporary),));attached=True
            db.execute('PRAGMA protected_copy.cipher_compatibility=4')
            db.execute('BEGIN')
            before=self.fingerprint(db)
            db.execute("SELECT sqlcipher_export('protected_copy')").fetchone()
            db.execute('PRAGMA protected_copy.user_version='+str(before['user_version']))
            db.execute('PRAGMA protected_copy.application_id='+str(before['application_id']))
            db.commit()
            db.execute('DETACH DATABASE protected_copy');attached=False
            if self.validate(temporary,key)!=before:raise EncryptionUnavailable('Cópia não corresponde à origem.')
            with temporary.open('r+b') as stream:os.fsync(stream.fileno())
            # Hard-link publication is atomic and fails if the destination appeared.
            # Unsupported filesystems fail closed rather than overwrite a file.
            os.link(temporary,destination)
            return before
        except Exception:
            db.rollback()
            raise
        finally:
            if attached:
                try:db.execute('DETACH DATABASE protected_copy')
                except Exception:pass
            temporary.unlink(missing_ok=True)

    def copy(self,source,source_key,destination,destination_key):
        """Backup, restore-to-new-path or key rotation without replacing the source."""
        with closing(self.store.connect(source,source_key,readonly=True)) as db:
            if db.execute('PRAGMA cipher_integrity_check').fetchall():raise EncryptionUnavailable('Origem adulterada.')
            return self._export(db,destination,destination_key)

    def migrate_plaintext(self,source,destination,key):
        """Operator-only prototype; preserves source, writes a separate encrypted file."""
        self.key(key);self.store.probe()
        source=Path(source)
        if source.is_symlink():raise ValueError('Origem inválida.')
        source=source.resolve(strict=True)
        with source.open('rb') as stream:header=stream.read(16)
        if header!=b'SQLite format 3\x00':raise ValueError('Origem não é SQLite sem criptografia.')
        with closing(self.store.driver.connect(source.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('PRAGMA temp_store=MEMORY')
            if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise EncryptionUnavailable('Origem inválida.')
            return self._export(db,destination,key)
