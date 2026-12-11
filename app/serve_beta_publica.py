"""Deployment adapter for the approved invited-beta application."""

from pathlib import Path
import os
import sys

from sqlcipher3 import dbapi2

sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
from account_http import AccountReadApp
from beta_identity import BetaIdentity
from beta_invites import BetaInvites
from beta_password_reset import BetaPasswordReset
from beta_runtime import build_beta
from encrypted_store import EncryptedStore
from key_envelopes import KeyEnvelopes, RetiredWorkspaceKeys


STATE = Path('/var/lib/terakron-beta-publica')
KEY_FILE = 'beta-publica.keys'


def startup():
    if os.environ.get('STATE_DIRECTORY') != str(STATE) or STATE.resolve(strict=True) != STATE:
        raise RuntimeError('Diretório de estado da beta pública inválido.')
    identity = STATE / 'identity.sqlite3'
    if identity.is_symlink() or identity.is_junction():
        raise RuntimeError('Identidade indisponível.')
    with (Path(os.environ['CREDENTIALS_DIRECTORY']) / KEY_FILE).open('rb') as stream:
        keys = stream.read(65)
    if len(keys) != 64:
        raise RuntimeError('Credencial da beta pública inválida.')
    return EncryptedStore(dbapi2), keys[:32], keys[32:]


def create_app():
    store, identity_key, wrapping_key = startup()
    AccountReadApp.COOKIE = '__Host-terakron_beta_publica'
    retirement_path = os.environ.get('TERAKRON_RETIREMENT_REGISTRY')
    retirements = RetiredWorkspaceKeys(retirement_path,STATE,os.environ.get("TERAKRON_RETIREMENT_CONFIRMATIONS")) if retirement_path else None
    envelopes = KeyEnvelopes({'beta-publica': wrapping_key}, retirements)
    app = build_beta(STATE, store, lambda: identity_key, envelopes,
                     lambda workspace: envelopes.generate(workspace, 'finance', 'beta-publica'),
                     limit=None, pages=True, public_index=True)
    html = (Path(__file__).parent / 'apresentacao.html').read_text(encoding='utf-8')
    media_type, shell = app.assets['/']
    metadata = html.split('  <meta name="description"', 1)[1].split('  <style>', 1)[0]
    description = html.split('<h1 id="titulo" tabindex="-1">Bem-vindo ao Terakron</h1>', 1)[1]
    intro = description.split('      <div class="actions">', 1)[0]
    intro = intro.replace('Quando o cadastro for liberado, cada convidado poderá usar',
                          'Cada convidado pode usar')
    body = shell.decode('utf-8')
    start = body.index('</h1>', body.index('id="notice-title"')) + len('</h1>')
    end = body.index('      <div class="actions">', start)
    body = body[:start] + intro + body[end:]
    body = body.replace('  <link rel="stylesheet"', '  <meta name="description"' + metadata + '  <link rel="stylesheet"', 1)
    app.assets['/'] = media_type, body.encode('utf-8')
    return app


def manage(action, alias):
    store, identity_key, _ = startup()
    identity = BetaIdentity(store, STATE / 'identity.sqlite3', lambda: identity_key)
    invites = BetaInvites(identity)
    email = f'{alias}@example.invalid'
    if action == 'emitir':
        print(invites.issue(email))
    elif action == 'redefinir':
        print(BetaPasswordReset(identity).issue(email))
    elif action == 'revogar':
        print('Acesso revogado.' if invites.revoke(email) else 'Convite não encontrado ou já revogado.')
    else:
        raise ValueError('Ação inválida.')


if __name__ == '__main__':
    manage(*sys.argv[1:])
