"""Explicit bootstrap adapter for the isolated P32 runtime; no plaintext fallback."""
from sqlcipher3.dbapi2 import Error,IntegrityError,DatabaseError,Row
from encrypted_backups import EncryptedBackups
_registry=None

def configure(registry):
    global _registry
    if _registry is not None:raise RuntimeError('Persistência já configurada.')
    _registry=registry

def registry():
    if _registry is None:raise RuntimeError('Persistência criptografada não configurada.')
    return _registry

def connect(path,*,uri=False):return registry().connect(path,uri=uri)

def encrypted_copy(source,destination):
    r=registry();return r.copy(source,destination,EncryptedBackups(r.store))
