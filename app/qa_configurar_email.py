"""Falhas de provisionamento SMTP simuladas; sem rede ou configurações reais."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import smtplib
import configurar_email_terakron as helper

config = dict(host='smtp.hostinger.com', port=465, security='tls', username=helper.SENDER, password='segredo-qa-nunca-real')

class Connection:
    def __init__(self, host, port, **kwargs):
        assert (host, port)==('smtp.hostinger.com',465)
        assert kwargs['context'].check_hostname
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def login(self,user,password):assert user==helper.SENDER and password==config['password']

for fail in (None,'encrypt','decrypt','verify','authentication'):
    with TemporaryDirectory() as directory:
        root=Path(directory);credential=root/'etc/terakron-mail/homologacao-smtp.cred';dropin=root/('etc/systemd/system/terakron-beta-qa.service.d/'+helper.DROPIN)
        for path in (credential,dropin):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'configuracao-anterior')
        payload=[None];calls=[]
        def run(command,**kwargs):
            calls.append(command)
            if command[0]=='systemd-creds' and command[1]=='encrypt':
                payload[0]=kwargs['input'];Path(command[-1]).write_bytes(b'CIFRADO-QA');return SimpleNamespace(returncode=int(fail=='encrypt'),stdout=b'')
            if command[0]=='systemd-creds' and command[1]=='decrypt':return SimpleNamespace(returncode=0,stdout=b'divergente' if fail=='decrypt' else payload[0])
            assert command==['systemd-analyze','verify','terakron-beta-qa.service'];return SimpleNamespace(returncode=int(fail=='verify'),stdout=b'')
        def read(path):return (path.read_bytes(),0o600) if path.exists() else None
        def connect(*args,**kwargs):
            if fail=='authentication':raise smtplib.SMTPAuthenticationError(535,b'recusado')
            return Connection(*args,**kwargs)
        with patch.object(helper,'secure_directory',lambda p:p.mkdir(parents=True,exist_ok=True)),patch.object(helper,'read_previous',read):
            try:backup=helper.prepare('homologacao',config,root,run,connect)
            except RuntimeError:assert fail is not None
            else:
                assert fail is None
                assert credential.read_bytes()==b'CIFRADO-QA'
                assert 'LoadCredentialEncrypted=terakron-smtp.json:/etc/terakron-mail/homologacao-smtp.cred' in dropin.read_text()
                assert (backup/credential.name).read_bytes()==b'configuracao-anterior'
        if fail:assert all(p.read_bytes()==b'configuracao-anterior' for p in (credential,dropin))
        for path in root.rglob('*'):
            if path.is_file():assert config['password'].encode() not in path.read_bytes()
        assert all('restart' not in cmd and 'reload' not in cmd for cmd in calls)
print('APROVADO: SMTP simulado por TLS, cifra conferida, backup cifrado, retorno integral em falhas de autenticação/cifra/verificação, segredo ausente nos arquivos e nenhum envio/reinício.')
