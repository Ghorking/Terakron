"""Cache curto e limitado apenas da extração textual de PDFs já fornecidos."""
from collections import OrderedDict
from hashlib import sha256
import hmac
import secrets
import threading
import time

_SECRET=secrets.token_bytes(32)
_LOCK=threading.Lock()
_ENTRIES=OrderedDict()
_MAX_BYTES=8*1024*1024
_TTL=60

def extract_cached(raw,password,reader):
    # Senhas diferentes nunca compartilham a validação do PDF.
    if password is not None and (not isinstance(password,str) or len(password)>256):
        return reader(raw,document='sinacor',password=password)
    key=(sha256(raw).digest(),hmac.digest(_SECRET,b'none' if password is None else b'password:'+password.encode('utf8'),'sha256'))
    now=time.monotonic()
    with _LOCK:
        for old in list(_ENTRIES):
            if now-_ENTRIES[old][0]>=_TTL:del _ENTRIES[old]
        cached=_ENTRIES.get(key)
        if cached:
            _ENTRIES.move_to_end(key)
            return list(cached[1])
    pages=reader(raw,document='sinacor',password=password)
    immutable=tuple(pages)
    size=sum(len(p.encode('utf8')) for p in immutable)
    if size<=_MAX_BYTES:
        with _LOCK:
            _ENTRIES[key]=(time.monotonic(),immutable,size)
            _ENTRIES.move_to_end(key)
            while len(_ENTRIES)>8 or sum(v[2] for v in _ENTRIES.values())>_MAX_BYTES:
                _ENTRIES.popitem(last=False)
    return list(immutable)
