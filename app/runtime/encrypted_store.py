"""Conector candidato que recusa SQLite comum; ainda depende de ensaio SQLCipher real."""
from pathlib import Path
import re

class EncryptionUnavailable(RuntimeError):pass
class EncryptedStore:
    def __init__(self,driver):self.driver=driver
    def probe(self):
        db=None
        try:
            db=self.driver.connect(':memory:')
            row=db.execute('PRAGMA cipher_version').fetchone()
            if not row or not isinstance(row[0],str) or not re.fullmatch(r'[4-9]\.\d+\.\d+(?:\s.*)?',row[0]):
                raise EncryptionUnavailable('SQLCipher compatível não disponível; banco não será aberto.')
            return row[0]
        except EncryptionUnavailable:raise
        except Exception:raise EncryptionUnavailable('Não foi possível verificar o mecanismo de criptografia.') from None
        finally:
            if db is not None:db.close()
    def connect(self,path,key,*,readonly=False,existing=False):
        if type(key) is not bytes or len(key)!=32:raise ValueError('Chave de dados deve ter32bytes fornecidos pelo cofre.')
        self.probe() # PRAGMA key em SQLite comum é ignorado; recusar antes de criar arquivo.
        path=Path(path)
        if path.exists():
            with path.open('rb') as stream:plaintext=stream.read(16)==b'SQLite format 3\x00'
            if plaintext:raise EncryptionUnavailable('Banco sem criptografia exige migração protegida separada.')
        db=None
        try:
            mode='ro' if readonly else 'rw' if existing else None
            target=path.resolve().as_uri()+'?mode='+mode if mode else str(path)
            db=self.driver.connect(target,uri=mode is not None)
            db.execute('PRAGMA key="x\''+key.hex()+'\'"')
            db.execute('PRAGMA cipher_compatibility=4')
            db.execute('PRAGMA temp_store=MEMORY')
            db.execute('PRAGMA cipher_memory_security=ON')
            db.execute('SELECT count(*) FROM sqlite_master').fetchone()
            if db.execute('PRAGMA cipher_status').fetchone() not in ((1,),('1',)):
                raise EncryptionUnavailable('Criptografia não confirmada pelo mecanismo.')
            db.execute('PRAGMA foreign_keys=ON')
            if db.execute('PRAGMA temp_store').fetchone()!=(2,):raise EncryptionUnavailable('Temporários em memória indisponíveis.')
            return db
        except Exception:
            if db is not None:db.close()
            raise EncryptionUnavailable('Banco indisponível ou chave incorreta. Nenhum acesso sem criptografia foi permitido.') from None
