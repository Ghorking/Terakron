"""Remove the identity of a retired private workspace inside a caller-owned transaction."""
from hashlib import file_digest, sha256
import shutil
from contextlib import closing
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory

from tenant_policy import TenantPolicy


_USER_TABLES = (
    'beta_login_approvals', 'beta_card_diagnostics', 'beta_closure_codes', 'beta_factor_backups',
    'beta_factor_challenges', 'beta_factor_flows', 'beta_factor_mail_budget',
    'beta_memberships', 'beta_registrations', 'beta_release_deliveries',
    'beta_second_factors', 'beta_sessions', 'beta_temporary_owner_access',
    'beta_trusted_browsers',
)
_OTHER_TABLES = {
    'beta_users', 'beta_login_attempts', 'beta_recovery_lock', 'beta_entry_limits',
    'beta_invites', 'beta_signup_flows',
}


def remove_closed_workspace(spaces, workspace):
    spaces = Path(spaces)
    folder = spaces / TenantPolicy.workspace(workspace)
    if spaces.resolve(strict=True) != spaces or folder.is_symlink() or folder.is_junction() or folder.resolve().parent != spaces:
        raise ValueError('Caminho inválido para a exclusão dos dados da conta.')
    if folder.exists():
        if any(p.is_symlink() or p.is_junction() for p in folder.rglob('*')):
            raise ValueError('A pasta da conta contém um vínculo inesperado.')
        shutil.rmtree(folder)


def purge_private_identity(db, workspace):
    """Idempotent for an already clean snapshot. Reject uncertain ownership before writing."""
    TenantPolicy.workspace(workspace)
    if not db.in_transaction:
        raise RuntimeError('O expurgo exige uma transação exclusiva de escrita.')
    tables = {name for name, in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if tables.difference(_USER_TABLES, _OTHER_TABLES):
        raise ValueError('A identidade contém tabelas com titularidade desconhecida.')
    registration = db.execute('SELECT user_id FROM beta_registrations WHERE workspace=?',
                              (workspace,)).fetchone()
    members = db.execute('SELECT user_id,role FROM beta_memberships WHERE workspace=?',
                         (workspace,)).fetchall()
    if registration is None and not members:
        return
    if registration is None or members != [(registration[0], 'owner')]:
        raise ValueError('O espaço tem vínculos que exigem revisão antes do encerramento.')
    user = registration[0]
    if db.execute('SELECT 1 FROM beta_memberships WHERE user_id=? AND workspace<>?',
                  (user, workspace)).fetchone():
        raise ValueError('O titular participa de outro espaço. Revise os vínculos.')
    columns={row[1] for row in db.execute('PRAGMA table_info(beta_users)')}
    verified_column='CASE WHEN email_verified_at IS NOT NULL THEN contact_email END' if {'email_verified_at','contact_email'}<=columns else 'NULL'
    alias, verified = db.execute(
        f'SELECT email, {verified_column} '
        'FROM beta_users WHERE id=?', (user,)).fetchone()
    keys = [alias, f'password-change:{user}', f'email-change:{user}']
    if verified:
        keys.extend((verified, 'mail-reset-request:' + verified))
    db.executemany('DELETE FROM beta_login_attempts WHERE identity=?',
                   [(sha256(key.encode()).hexdigest(),) for key in keys])
    if 'beta_signup_flows' in tables:
        db.execute('DELETE FROM beta_signup_flows WHERE email=?', (alias,))
    if 'beta_invites' in tables:
        db.execute('DELETE FROM beta_invites WHERE email=?', (alias,))
    for table in _USER_TABLES:
        if table in tables:
            db.execute(f'DELETE FROM {table} WHERE user_id=?', (user,))
    db.execute('DELETE FROM beta_users WHERE id=?', (user,))


def purge_retired_identities(db,registry,*,restoring=False):
    if restoring:
        records=registry.records()
        registered={w for w, in db.execute('SELECT workspace FROM beta_registrations')}
        unresolved={w for w,_ in records}-registered
        if unresolved:
            tables={t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'beta_invites' in tables:
                invites=db.execute('SELECT email,digest,expires_at FROM beta_invites').fetchall()
                stamps={registry.invite_stamp(*row) for row in invites}
                unresolved.difference_update(w for w,stamp in records if stamp in stamps)
            for table in ('beta_invites','beta_signup_flows'):
                if unresolved and table in tables and db.execute(
                    f'SELECT 1 FROM {table} t WHERE NOT EXISTS '
                    '(SELECT 1 FROM beta_users u WHERE u.email=t.email) LIMIT 1').fetchone():
                    raise ValueError('Backup com convite ou pré-cadastro sem vínculo comprovado. Use uma cópia com o cadastro do titular ou com a emissão identificada no registro de encerramentos.')
    matches=registry.matched_invites(db)
    has_flows=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='beta_signup_flows'").fetchone()
    for email,digest in matches:
        if has_flows:
            db.execute('DELETE FROM beta_signup_flows WHERE email=? AND invite_digest=?',(email,digest))
        db.execute('DELETE FROM beta_invites WHERE email=? AND digest=?',(email,digest))
    for workspace in registry.read():
        purge_private_identity(db,workspace)
    registry.require_clean_identity(db)


def restore_identity(copies, source, source_key, destination, destination_key, registry):
    """Produce a fresh, filtered SQLCipher identity from an offline backup."""
    destination = Path(destination)
    with TemporaryDirectory(dir=destination.parent) as temporary:
        working = Path(temporary) / 'identity.sqlite3'
        ephemeral_key = token_bytes(32)
        copies.copy(source, source_key, working, ephemeral_key)
        with closing(copies.store.connect(working, ephemeral_key)) as db:
            db.execute('BEGIN IMMEDIATE')
            purge_retired_identities(db,registry,restoring=True)
            if db.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('A restauração deixou vínculos inconsistentes.')
            db.commit()
        copies.copy(working, ephemeral_key, destination, destination_key)


def stage_filtered_state(copies, snapshot, destination, identity_key, registry):
    """Construct a new service state from a trusted offline, quiescent snapshot."""
    snapshot = Path(snapshot).resolve(strict=True)
    destination = Path(destination)
    if destination.exists() or destination.is_symlink() or destination.resolve().is_relative_to(snapshot):
        raise ValueError('A restauração exige um destino novo fora da cópia.')
    if {entry.name for entry in snapshot.iterdir()} != {'identity.sqlite3', 'workspaces'}:
        raise ValueError('A cópia possui arquivos fora do inventário. Confira antes de restaurar.')
    for entry in snapshot.rglob('*'):
        if entry.is_symlink() or entry.is_junction() or not (entry.is_dir() or entry.is_file()):
            raise ValueError('Tipo de arquivo inesperado na cópia.')
    retired = registry.read()
    with TemporaryDirectory(dir=destination.parent) as temporary:
        staged = Path(temporary) / 'state'
        spaces = staged / 'workspaces'
        staged.mkdir(mode=0o700)
        spaces.mkdir(mode=0o700)
        restore_identity(copies, snapshot/'identity.sqlite3', identity_key,
                         staged/'identity.sqlite3', identity_key, registry)
        for folder in (snapshot/'workspaces').iterdir():
            workspace = TenantPolicy.workspace(folder.name)
            if not folder.is_dir():
                raise ValueError('Espaço inválido na cópia.')
            if workspace in retired:
                continue
            target = spaces/workspace
            shutil.copytree(folder, target)
            for path in folder.rglob('*'):
                if path.is_file():
                    with path.open('rb') as src, (target/path.relative_to(folder)).open('rb') as dst:
                        if file_digest(src, 'sha256').digest() != file_digest(dst, 'sha256').digest():
                            raise ValueError('Divergência nos arquivos do espaço restaurado.')
        with closing(copies.store.connect(staged/'identity.sqlite3', identity_key, readonly=True)) as db:
            for workspace, in db.execute("SELECT workspace FROM beta_registrations WHERE state='ready'"):
                folder = spaces/TenantPolicy.workspace(workspace)
                if not all((folder/name).is_file() for name in ('financeiro.sqlite3','finance.envelope')):
                    raise ValueError('O espaço ativo está incompleto na cópia.')
            registry.require_clean_identity(db)
        if retired != registry.read():
            raise ValueError('Houve outro encerramento durante a restauração. Repita a operação.')
        staged.rename(destination)
