"""WSGI entry point and trusted startup for the invited beta."""

import os
from pathlib import Path
import sys

from sqlcipher3 import dbapi2

sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
from beta_runtime import build_beta
from access_policy import HOMOLOGATION_IDLE_SECONDS
from encrypted_store import EncryptedStore
from key_envelopes import KeyEnvelopes, RetiredWorkspaceKeys


STATE_ROOT = Path('/var/lib/terakron-beta-convidados')


def startup():
    root = STATE_ROOT
    if os.environ.get('STATE_DIRECTORY') != str(root) or root.resolve(strict=True) != root:
        raise RuntimeError('Diretório de estado da homologação inválido.')
    identity_path = root / 'identity.sqlite3'
    if identity_path.is_symlink() or identity_path.is_junction():
        raise RuntimeError('Identidade indisponível.')

    credential = Path(os.environ['CREDENTIALS_DIRECTORY']) / 'beta-convidados.keys'
    with credential.open('rb') as stream:
        keys = stream.read(65)
    if len(keys) != 64:
        raise RuntimeError('Credencial da homologação inválida.')

    return root, EncryptedStore(dbapi2), keys[:32], keys[32:]


def create_app():
    root, store, identity_key, wrapping_key = startup()
    retirement_path = os.environ.get('TERAKRON_RETIREMENT_REGISTRY')
    retirements = RetiredWorkspaceKeys(retirement_path,root,os.environ.get("TERAKRON_RETIREMENT_CONFIRMATIONS")) if retirement_path else None
    envelopes = KeyEnvelopes({'convidados-local': wrapping_key}, retirements)
    return build_beta(root, store, lambda: identity_key, envelopes,
                      lambda workspace: envelopes.generate(workspace, 'finance', 'convidados-local'),
                      limit=None, pages=True, investments_enabled=True,
                      session_idle_seconds=HOMOLOGATION_IDLE_SECONDS)
