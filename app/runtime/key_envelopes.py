"""Encrypted data-key envelopes; the root key must come from an external vault.

This is an isolated cryptographic component, not a production vault service.
No passwords, KEKs or data keys are persisted or returned in diagnostics.
"""
import base64,json,os,re
from pathlib import Path
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from tenant_policy import TenantPolicy


class KeyUnavailable(RuntimeError):pass


class RetiredWorkspaceKeys:
    """Check an operator-managed registry outside the restored snapshot."""
    MAX_BYTES = 1024 * 1024

    def __init__(self, path, state_root, confirmations=None):
        self.path = Path(path)
        self.state_root = Path(state_root).resolve()
        self.confirmations = Path(confirmations) if confirmations else None
        if not self.path.is_absolute() or self.path.resolve().is_relative_to(self.state_root):
            raise KeyUnavailable('O registro de encerramentos deve ficar fora do estado restaurável.')

    def confirmation_directory(self):
        folder = self.confirmations
        if (folder is None or not folder.is_absolute() or not folder.is_dir()
                or folder.resolve() != folder or folder.is_relative_to(self.state_root)):
            raise KeyUnavailable('Diretório externo de confirmações indisponível.')
        return folder

    @staticmethod
    def invite_stamp(email,digest,expires):
        from hashlib import sha256
        return sha256(json.dumps([email,digest,float(expires)],separators=(',',':')).encode()).hexdigest()

    def record(self, workspace, invite_stamp=None):
        folder = self.confirmation_directory()
        name=TenantPolicy.workspace(workspace)
        if invite_stamp is not None:
            if not re.fullmatch('[0-9a-f]{64}',invite_stamp):
                raise ValueError('Identificador de convite inválido.')
            name+='.'+invite_stamp
        marker = folder / name
        try:
            with marker.open('xb') as stream:
                os.fsync(stream.fileno())
        except FileExistsError:
            if marker.is_symlink() or not marker.is_file() or marker.stat().st_size:
                raise KeyUnavailable('Registro de confirmação inválido.')
        if os.name == 'posix':
            fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def records(self):
        try:
            if self.path.is_symlink() or self.path.resolve().is_relative_to(self.state_root):
                raise ValueError('Invalid registry')
            with self.path.open('rb') as source:
                content=source.read(self.MAX_BYTES+1)
            if len(content)>self.MAX_BYTES:
                raise ValueError('Invalid registry')
            retired = {TenantPolicy.workspace(line) for line in content.decode('ascii').splitlines() if line}
            records={(workspace,None) for workspace in retired}
            if self.confirmations is not None:
                for marker in self.confirmation_directory().iterdir():
                    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size:
                        raise ValueError('Invalid confirmation')
                    workspace,separator,stamp=marker.name.partition('.')
                    workspace=TenantPolicy.workspace(workspace)
                    if separator:
                        if not re.fullmatch('[0-9a-f]{64}',stamp):
                            raise ValueError('Invalid invitation stamp')
                    records.add((workspace,stamp if separator else None))
        except (OSError,ValueError):
            raise KeyUnavailable('Registro de encerramentos indisponível.') from None
        return records

    def read(self):
        return {workspace for workspace,_ in self.records()}

    def matched_invites(self,db):
        stamps={stamp for _,stamp in self.records() if stamp}
        if not stamps or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='beta_invites'").fetchone():
            return []
        return [(email,digest) for email,digest,expires in db.execute('SELECT email,digest,expires_at FROM beta_invites')
                if self.invite_stamp(email,digest,expires) in stamps]

    def require_active(self, workspace):
        if workspace in self.read():
            raise KeyUnavailable('As chaves deste espaço estão bloqueadas por encerramento.')

    def require_clean_identity(self, db):
        retired = self.read()
        if not retired:
            return
        workspaces = {workspace for workspace, in db.execute(
            'SELECT workspace FROM beta_memberships UNION SELECT workspace FROM beta_registrations')}
        if retired.intersection(workspaces) or self.matched_invites(db):
            raise KeyUnavailable('A identidade restaurada contém espaços encerrados. O serviço não pode abrir esta cópia.')


class KeyEnvelopes:
    MAX_ENVELOPE=2048
    SCOPES=frozenset(('finance','identity','backup'))
    def __init__(self,provider,retired_workspaces=None):
        self.provider=provider
        self.retired_workspaces=retired_workspaces

    @classmethod
    def context(cls,workspace,scope):
        TenantPolicy.workspace(workspace)
        if scope not in cls.SCOPES:raise ValueError('Finalidade de chave inválida.')
        return json.dumps(['p32-dek',1,workspace,scope],separators=(',',':')).encode()

    def master(self,key_id):
        if not isinstance(key_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',key_id):raise KeyUnavailable('Identidade de chave inválida.')
        try:key=self.provider.get(key_id)
        except Exception:raise KeyUnavailable('Chave de proteção indisponível.') from None
        if type(key) is not bytes or len(key)!=32:raise KeyUnavailable('Chave de proteção indisponível.')
        return key

    def seal(self,data_key,workspace,scope,key_id):
        if type(data_key) is not bytes or len(data_key)!=32:raise ValueError('Chave de dados inválida.')
        context=self.context(workspace,scope)
        if self.retired_workspaces is not None:self.retired_workspaces.require_active(workspace)
        nonce=os.urandom(12)
        # Bind key identifier as well, preventing envelope-key-ID substitution.
        aad=context+b'\x00'+key_id.encode() if isinstance(key_id,str) else b''
        ciphertext=AESGCM(self.master(key_id)).encrypt(nonce,data_key,aad)
        return json.dumps(dict(version=1,workspace=workspace,scope=scope,key_id=key_id,
                               nonce=base64.b64encode(nonce).decode(),ciphertext=base64.b64encode(ciphertext).decode()),sort_keys=True,separators=(',',':')).encode()

    def open(self,envelope,workspace,scope):
        context=self.context(workspace,scope)
        if self.retired_workspaces is not None:self.retired_workspaces.require_active(workspace)
        if type(envelope) is not bytes or not 1<=len(envelope)<=self.MAX_ENVELOPE:raise KeyUnavailable('Envelope inválido.')
        try:
            def unique(pairs):
                result={}
                for k,v in pairs:
                    if k in result:raise ValueError('Duplicate field')
                    result[k]=v
                return result
            value=json.loads(envelope,object_pairs_hook=unique)
            if type(value) is not dict or set(value)!={'version','workspace','scope','key_id','nonce','ciphertext'}:raise ValueError('Invalid fields')
            if type(value['version']) is not int or value['version']!=1 or value['workspace']!=workspace or value['scope']!=scope:raise ValueError('Invalid context')
            nonce=base64.b64decode(value['nonce'],validate=True);ciphertext=base64.b64decode(value['ciphertext'],validate=True)
            if len(nonce)!=12 or len(ciphertext)!=48:raise ValueError('Invalid payload')
            master=self.master(value['key_id'])
            key=AESGCM(master).decrypt(nonce,ciphertext,context+b'\x00'+value['key_id'].encode())
            if len(key)!=32:raise ValueError('Invalid key')
            return key
        except (ValueError,TypeError,KeyError,UnicodeError,InvalidTag,KeyUnavailable):
            raise KeyUnavailable('Chave de dados indisponível ou envelope inválido.') from None

    def generate(self,workspace,scope,key_id):
        key=os.urandom(32)
        return self.seal(key,workspace,scope,key_id)

    def rewrap(self,envelope,workspace,scope,new_key_id):
        # Caller must atomically publish the returned envelope and retain old
        # vault versions until every retained backup has passed recovery tests.
        return self.seal(self.open(envelope,workspace,scope),workspace,scope,new_key_id)
