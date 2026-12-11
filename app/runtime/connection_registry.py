"""Exact-path registry for isolated encrypted runtime integration.

The process receives providers at boot. It does not infer keys from a request,
filename, user ID or passwords. HTTP tenant resolution is a separate pending step.
"""
from contextlib import closing
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit,parse_qs,unquote


class ConnectionRegistry:
    def __init__(self,store,key_provider):self.store=store;self.provider=key_provider;self.lock=RLock()
    @staticmethod
    def path(value,uri=False):
        if uri:
            parsed=urlsplit(str(value));query=parse_qs(parsed.query)
            if parsed.scheme!='file' or parsed.netloc or query!={'mode':['ro']} or parsed.fragment:raise PermissionError('URI de banco não permitida.')
            value=unquote(parsed.path)
            if len(value)>3 and value[0]=='/' and value[2]==':':value=value[1:]
        p=Path(value)
        if p.is_symlink():raise PermissionError('Link de banco não permitido.')
        return p.resolve()
    def key(self,path):
        key=self.provider.get(path)
        if type(key) is not bytes or len(key)!=32:raise PermissionError('Banco fora do contexto autorizado.')
        return key
    def connect(self,path,*,uri=False):
        path=self.path(path,uri);key=self.key(path)
        return self.store.connect(path,key,readonly=uri)
    def copy(self,source,destination,backups):
        source=self.path(source);destination=self.path(destination)
        return backups.copy(source,self.key(source),destination,self.key(destination))
