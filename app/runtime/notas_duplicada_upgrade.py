"""Migração sob bloqueio de identidade, com backup cifrado antes de gravar."""
from contextlib import closing
from secrets import token_hex
from encrypted_backups import EncryptedBackups
from investment_notes import _previous_note_base as previous_note  # C02: mesma regra usada antes da incorporação
from notas_duplicada_schema import migrate

def ensure(finance,token,workspace,note):
    # Ignore consent when identifying the existing note, so no unrelated request
    # can invoke a schema migration.
    unconfirmed=dict(note);unconfirmed.pop('review',None)
    with finance.identity.transaction() as auth:
        context=finance._session(auth,token,workspace,'write')
        path=finance._path(context)
        envelope=finance.provider.get((context.workspace_id,'finance'))
        key=finance.envelopes.open(envelope,context.workspace_id,'finance')
        with closing(finance.store.connect(path,key,existing=True)) as db:
            prior=previous_note(db,unconfirmed)
            if not prior or prior['match']!='other_account':return False
            def backup():
                current=finance._session(auth,token,workspace,'write')
                if current!=context or finance._path(current)!=path or finance.provider.get((context.workspace_id,'finance'))!=envelope:
                    raise ValueError('A sessão ou o ambiente mudou; confira novamente.')
                folder=path.parent/'note-schema-backups'
                folder.mkdir(mode=0o700,exist_ok=True)
                if folder.is_symlink() or folder.is_junction() or not folder.is_dir():raise ValueError('Pasta de backup indisponível.')
                EncryptedBackups(finance.store).copy(path,key,folder/('antes-'+token_hex(12)+'.sqlite3'),key)
            return migrate(db,backup=backup)
