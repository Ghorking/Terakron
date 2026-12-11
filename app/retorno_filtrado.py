"""Reconstrói o estado de um backup offline no formato do publicador TeraKron."""
from hashlib import file_digest
import json
import hmac
from contextlib import closing
import os
import re
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent/'runtime'))
from account_retirement import purge_retired_identities,stage_filtered_state
from encrypted_backups import EncryptedBackups
from encrypted_store import EncryptedStore
from key_envelopes import RetiredWorkspaceKeys
from tenant_policy import TenantPolicy


def registry_receipt(registry,key):
    entries=sorted(workspace + ('.'+stamp if stamp else '') for workspace,stamp in registry.records())
    payload=json.dumps(entries,separators=(',',':')).encode('ascii')
    signature=hmac.digest(key,b'terakron/publica/registro/v1\0'+payload,'sha256').hex()
    return {'version':1,'entries':entries,'signature':signature}


def check_registry_receipt(document,registry,key,*,merge=False):
    if type(document) is not dict or document.keys()!={'version','entries','signature'} or type(document['version']) is not int or document['version']!=1:
        raise ValueError('Formato da cópia de cancelamentos inválido.')
    entries=document['entries']
    if type(entries) is not list or not all(type(entry) is str for entry in entries):
        raise ValueError('Lista de cancelamentos inválida.')
    payload=json.dumps(entries,separators=(',',':')).encode('ascii')
    expected=hmac.digest(key,b'terakron/publica/registro/v1\0'+payload,'sha256').hex()
    if not isinstance(document['signature'],str) or not re.fullmatch('[a-f0-9]{64}',document['signature']) or not hmac.compare_digest(expected,document['signature']):
        raise ValueError('A autenticidade da cópia de cancelamentos não foi confirmada.')
    verified=set()
    for entry in entries:
        workspace,sep,stamp=entry.partition('.')
        TenantPolicy.workspace(workspace)
        if sep and not re.fullmatch('[a-f0-9]{64}',stamp):
            raise ValueError('Identificador de emissão inválido.')
        verified.add((workspace,stamp if sep else None))
    current=registry.records()
    if merge:
        for workspace,stamp in verified-current:
            registry.record(workspace,stamp)
        if not verified<=registry.records():
            raise RuntimeError('O registro recuperado está incompleto.')
    elif not current<=verified:
        raise ValueError('A cópia externa não contém todos os cancelamentos locais.')
    return len({workspace for workspace,_ in verified})


def verified_restore(archive, destination, copies, key, registry, *, restore_owner=False):
    state=archive/'state'
    for path in (archive, state, archive/'sha256.json', archive/'ownership.json'):
        if path.resolve(strict=True)!=path:
            raise ValueError('Caminho inesperado no backup.')
    hashes=json.loads((archive/'sha256.json').read_text(encoding='utf8'))
    owners=json.loads((archive/'ownership.json').read_text(encoding='utf8'))
    paths={str(item.relative_to(state)):item for item in [state,*state.rglob('*')]}
    if set(owners)!=set(paths) or set(hashes)!={name for name,item in paths.items() if item.is_file()}:
        raise ValueError('Inventário do backup divergente.')
    for name,item in paths.items():
        if item.resolve(strict=True)!=item or not (item.is_file() or item.is_dir()):
            raise ValueError('Arquivo inesperado no backup.')
        if item.is_file():
            with item.open('rb') as stream:
                if file_digest(stream,'sha256').hexdigest()!=hashes[name]:
                    raise ValueError('A assinatura de conteúdo do backup diverge.')
    if destination.exists() or destination.is_symlink():
        raise FileExistsError('Destino ocupado.')
    with TemporaryDirectory(dir=destination.parent) as scratch:
        staged=Path(scratch)/'state'
        stage_filtered_state(copies,state,staged,key,registry)
        if restore_owner:
            for item in [*staged.rglob('*'),staged]:
                name=str(item.relative_to(staged))
                uid,gid=owners[name]
                if not all(type(value) is int and value>=0 for value in (uid,gid)):
                    raise ValueError('Titularidade inválida no inventário.')
                os.chown(item,uid,gid)
        staged.rename(destination)


def rewrite_archive(archive, destination, copies, key, registry):
    """Build a replacement for a historical public archive, including its rollback quarantine."""
    if destination.exists() or destination.is_symlink() or destination.resolve().is_relative_to(archive.resolve()):
        raise ValueError('Escolha uma nova pasta para o backup tratado.')
    configuration={'nginx-default','terakron-beta-publica.service.txt','terakron-beta-publica.socket.txt'}
    accepted=configuration|{'sha256.json','ownership.json','state','state-apos-falha'}
    if {item.name for item in archive.iterdir()}-accepted:
        raise ValueError('O backup contém arquivos sem regra de tratamento.')
    retired=registry.read()
    with TemporaryDirectory(dir=destination.parent) as scratch:
        result=Path(scratch)/'archive'
        result.mkdir(mode=0o700)
        state=result/'state'
        verified_restore(archive,state,copies,key,registry)
        prior=json.loads((archive/'ownership.json').read_text(encoding='utf8'))
        owners={}
        hashes={}
        for item in [state,*state.rglob('*')]:
            name=str(item.relative_to(state))
            owners[name]=prior[name]
            if item.is_file():
                with item.open('rb') as stream:
                    hashes[name]=file_digest(stream,'sha256').hexdigest()
        for filename,content in [('ownership.json',owners),('sha256.json',hashes)]:
            (result/filename).write_text(json.dumps(content,sort_keys=True),encoding='utf8')
        for filename in configuration:
            item=archive/filename
            if item.is_symlink() or item.is_junction():
                raise ValueError('Configuração inválida no backup.')
            if item.exists():
                shutil.copy2(item,result/filename)
        quarantine=archive/'state-apos-falha'
        if quarantine.is_symlink() or quarantine.is_junction():
            raise ValueError('Quarentena inválida no backup.')
        if quarantine.exists():
            stage_filtered_state(copies,quarantine,result/quarantine.name,key,registry)
        if registry.read()!=retired:
            raise ValueError('Repita o tratamento após o novo encerramento.')
        result.rename(destination)


def replace_managed_archive(root, name, copies, key, registry):
    """Run offline under the publisher lock. Recover either half of an interrupted replacement."""
    if not re.fullmatch(r'publica-estado-\d+\.\d{4}-[A-Za-z0-9_-]+',name):
        raise ValueError('Nome de backup público inválido.')
    root=Path(root)
    if root.resolve(strict=True)!=root:
        raise ValueError('Diretório de backups inválido.')
    archive=root/name
    pending=root/('.tratado-'+name)
    previous=root/('.anterior-'+name)
    for directory in (archive,pending,previous):
        if directory.is_symlink() or directory.is_junction() or (directory.exists() and not directory.is_dir()):
            raise ValueError('Pasta de substituição inválida.')
    def sync(directory=root):
        if os.name=='posix':
            fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    if previous.exists() and not archive.exists():
        previous.rename(archive)
        sync()
    if pending.exists():
        shutil.rmtree(pending)
    if not previous.exists():
        rewrite_archive(archive,pending,copies,key,registry)
        for item in pending.rglob('*'):
            if item.is_file():
                with item.open('r+b' if os.name=='nt' else 'rb') as stream:
                    os.fsync(stream.fileno())
        for directory in sorted((p for p in pending.rglob('*') if p.is_dir()),
                                key=lambda p:len(p.parts),reverse=True):
            sync(directory)
        sync(pending)
        archive.rename(previous)
        sync()
        pending.rename(archive)
        sync()
    # Reopen the replacement before discarding the original, including after an interruption.
    with TemporaryDirectory(dir=root) as temporary:
        verified_restore(archive,Path(temporary)/'proof',copies,key,registry)
        for state in (archive/'state',archive/'state-apos-falha'):
            if state.exists():
                if {item.name for item in (state/'workspaces').iterdir()} & registry.read():
                    raise ValueError('A cópia ainda contém um espaço encerrado.')
                with closing(copies.store.connect(state/'identity.sqlite3',key,readonly=True)) as db:
                    registry.require_clean_identity(db)
    shutil.rmtree(previous)
    sync()


def clean_offline_state(state,copies,key,registry):
    """Resume cleanup after confirmation while no service has open finance connections."""
    state=Path(state)
    spaces=state/'workspaces'
    identity=state/'identity.sqlite3'
    for item in (state,spaces,identity):
        if item.resolve(strict=True)!=item:
            raise ValueError('Caminho de estado inválido.')
    retired=registry.read()
    if not retired:
        return
    with closing(copies.store.connect(identity,key)) as db:
        db.execute('PRAGMA secure_delete=ON')
        db.execute('BEGIN EXCLUSIVE')
        purge_retired_identities(db,registry,restoring=True)
        db.commit()
        db.execute('VACUUM')
        if db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:
            raise ValueError('Há conexões ativas no banco de identidade.')
    copies.validate(identity,key)
    for workspace in retired:
        folder=spaces/workspace
        if folder.is_symlink() or folder.is_junction() or folder.resolve().parent!=spaces:
            raise ValueError('Pasta financeira inesperada.')
        if folder.exists():
            if any(p.is_symlink() or p.is_junction() for p in folder.rglob('*')):
                raise ValueError('A pasta financeira contém um vínculo inesperado.')
            shutil.rmtree(folder)


if __name__=='__main__':
    from sqlcipher3 import dbapi2
    historical=sys.argv[1:2]==['--historico']
    replace=sys.argv[1:2]==['--substituir-historico']
    offline=sys.argv[1:]==['--expurgar-estado-inativo']
    registry_action=sys.argv[1] if len(sys.argv)==2 and sys.argv[1] in ('--exportar-registro','--conferir-registro','--reaplicar-registro') else None
    if offline or registry_action:
        pass
    elif replace:
        if len(sys.argv)!=3: raise SystemExit('Informe um backup público do inventário.')
    else:
        archive,destination=map(Path,sys.argv[2:] if historical else sys.argv[1:])
    keyfile=Path('/etc/terakron/beta-publica.keys')
    with keyfile.open('rb') as source:
        keys=source.read(65)
    if len(keys)!=64:
        raise ValueError('Credencial de restauração inválida.')
    registry=RetiredWorkspaceKeys('/var/lib/terakron-encerramentos/publica/registro',
        '/var/lib/terakron-beta-publica','/var/lib/terakron-encerramentos/publica/confirmados')
    copies=EncryptedBackups(EncryptedStore(dbapi2))
    if registry_action=='--exportar-registro':
        print(json.dumps(registry_receipt(registry,keys[:32]),separators=(',',':')))
    elif registry_action:
        count=check_registry_receipt(json.load(sys.stdin),registry,keys[:32],merge=registry_action=='--reaplicar-registro')
        print(f'Registro externo conferido: {count} conta(s) encerrada(s).')
    elif offline:
        import fcntl,subprocess
        with open('/run/lock/terakron-publica-1.0014.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            for unit in ('terakron-beta-publica.socket','terakron-beta-publica.service'):
                status=subprocess.check_output(['systemctl','show',unit,'-p','ActiveState','--value'],text=True).strip()
                if status!='inactive':raise SystemExit('O expurgo exige o serviço e o socket inativos.')
            clean_offline_state(Path('/var/lib/terakron-beta-publica'),copies,keys[:32],registry)
    elif replace:
        import fcntl
        with open('/run/lock/terakron-publica-1.0014.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            replace_managed_archive(Path('/var/backups/terakron'),sys.argv[2],copies,keys[:32],registry)
    elif historical:
        rewrite_archive(archive,destination,copies,keys[:32],registry)
    else:
        verified_restore(archive,destination,copies,keys[:32],registry,restore_owner=True)
