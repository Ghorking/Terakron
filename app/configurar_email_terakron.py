"""Prepara credencial SMTP cifrada para systemd; não reinicia nem envia mensagens.

Executar no VPS com sudo e terminal interativo. A senha é lida por getpass,
nunca por argumentos, variáveis de ambiente ou arquivos em texto claro.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import smtplib
import ssl
import stat
import subprocess
import sys
import tempfile

SENDER = 'terakron@terakron.com.br'
SERVICES = {'homologacao': 'terakron-beta-qa.service', 'producao': 'terakron-beta-publica.service'}
DROPIN = 'zzzzzzzzzzzzzzzzzzzzzzzzzzzz-mail-credential.conf'


def secure_directory(path):
    """Recusa ancestrais redirecionados ou graváveis por outros usuários."""
    for current in reversed((path, *path.parents)):
        if not current.exists():
            current.mkdir(mode=0o700)
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise RuntimeError('Caminho de configuração inválido.')
        if info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeError('Diretório de configuração sem proteção adequada.')


def read_previous(path):
    if not path.exists() and not path.is_symlink():
        return None
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise RuntimeError('Arquivo de configuração sem proteção adequada.')
    return path.read_bytes(), stat.S_IMODE(info.st_mode)


def atomic_write(path, content, mode=0o600):
    fd, temporary = tempfile.mkstemp(prefix='.smtp-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            if os.name == 'posix':
                os.fchmod(stream.fileno(), mode)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def encrypt_config(config, destination, run=subprocess.run):
    payload = json.dumps(config, ensure_ascii=True).encode()
    if len(payload) > 8192:
        raise RuntimeError('Credencial excede o limite permitido.')
    # stdout/stderr capturados nunca são reproduzidos em erros.
    result = run(['systemd-creds', 'encrypt', '--name=terakron-smtp.json', '--with-key=host', '-', str(destination)], input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if result.returncode:
        raise RuntimeError('Não foi possível cifrar a credencial SMTP.')
    result = run(['systemd-creds', 'decrypt', '--name=terakron-smtp.json', str(destination), '-'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if result.returncode or result.stdout != payload:
        raise RuntimeError('A conferência da credencial cifrada falhou.')
    os.chmod(destination, 0o600)


def prepare(environment, config, root=Path('/'), run=subprocess.run, connect=smtplib.SMTP_SSL):
    service = SERVICES[environment]
    folder = root / 'etc/terakron-mail'
    dropfolder = root / ('etc/systemd/system/' + service + '.d')
    backups = root / 'var/backups/terakron'
    for directory in (folder, dropfolder, backups):
        secure_directory(directory)
    credential = folder / (environment + '-smtp.cred')
    dropin = dropfolder / DROPIN
    prior = {path: read_previous(path) for path in (credential, dropin)}
    try:
        with connect(config['host'], config['port'], timeout=15, context=ssl.create_default_context()) as smtp:
            smtp.login(SENDER, config['password'])
    except (OSError, smtplib.SMTPException):
        raise RuntimeError('Não foi possível autenticar a caixa SMTP por TLS. Nenhuma configuração foi substituída.') from None
    backup = Path(tempfile.mkdtemp(prefix='email-config-' + environment + '-', dir=backups))
    os.chmod(backup, 0o700)
    for path, previous in prior.items():
        if previous is not None:
            atomic_write(backup / path.name, previous[0])
    atomic_write(backup / 'estado.json', json.dumps({str(path): previous is not None for path, previous in prior.items()}).encode())
    try:
        with tempfile.TemporaryDirectory(prefix='.preparar-', dir=folder) as temporary:
            encrypted = Path(temporary) / 'smtp.cred'
            encrypt_config(config, encrypted, run)
            atomic_write(credential, encrypted.read_bytes())
        system_path = '/etc/terakron-mail/' + environment + '-smtp.cred'
        content = '[Service]\nLoadCredentialEncrypted=terakron-smtp.json:' + system_path + '\nRestrictAddressFamilies=\nRestrictAddressFamilies=AF_UNIX AF_INET AF_INET6\n'
        atomic_write(dropin, content.encode())
        result = run(['systemd-analyze', 'verify', service], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if result.returncode:
            raise RuntimeError('A validação da unidade systemd falhou.')
    except BaseException:
        for path, previous in prior.items():
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, *previous)
        raise
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ambiente', choices=SERVICES)
    args = parser.parse_args()
    if os.name != 'posix' or os.geteuid() != 0 or not sys.stdin.isatty():
        raise RuntimeError('Execute por sudo em um terminal interativo do VPS.')
    print('Caixa: ' + SENDER + ' | SMTP TLS: smtp.hostinger.com:465')
    print('A autenticação será conferida sem envio de mensagens. Não haverá reinício de serviço.')
    password = getpass.getpass('Senha da caixa de e-mail: ')
    if not 1 <= len(password) <= 1024:
        raise RuntimeError('Senha da caixa inválida.')
    config = dict(host='smtp.hostinger.com', port=465, security='tls', username=SENDER, password=password)
    backup = prepare(args.ambiente, config)
    print('Credencial cifrada preparada. Backup: ' + str(backup))
    print('O serviço permanece como estava. A credencial será carregada na ativação assistida da versão.')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, subprocess.SubprocessError):
        print('Configuração não concluída. Confira a caixa e as permissões; alterações parciais foram revertidas quando necessário.', file=sys.stderr)
        sys.exit(1)
