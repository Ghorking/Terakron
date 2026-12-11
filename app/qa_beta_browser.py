"""Loopback-only browser QA with temporary credentials and synthetic data."""

import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from wsgiref.simple_server import WSGIRequestHandler, make_server

from sqlcipher3 import dbapi2

HERE = Path(__file__).resolve().parent
RUNTIME = HERE / 'beta-convidados' / 'runtime'
sys.path.insert(0, str(RUNTIME if RUNTIME.is_dir() else HERE / 'runtime'))
from beta_runtime import build_beta
from beta_invites import BetaInvites
from beta_password_reset import BetaPasswordReset
from encrypted_store import EncryptedStore
from key_envelopes import KeyEnvelopes


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *_args):
        pass


def main():
    os.umask(0o077)
    with TemporaryDirectory(prefix='terakron-browser-qa-') as scratch:
        identity_key = secrets.token_bytes(32)
        vault = KeyEnvelopes({'qa': secrets.token_bytes(32)})
        canonical = 'terakron.com.br'
        app = build_beta(Path(scratch).resolve(), EncryptedStore(dbapi2), lambda: identity_key, vault,
                         lambda workspace: vault.generate(workspace, 'finance', 'qa'), limit=6, pages=True)
        class Mailbox:
            configured=True
            def __init__(self):self.messages=[]
            def send_code(self,email,code):self.messages.append(dict(email=email,code=code))
            def send_notice(self,email,kind):pass
            def send_recovery(self,email,password):self.messages.append(dict(email=email,temporary_password=password))
        mailbox=Mailbox() if '--email-qa' in sys.argv else None
        if mailbox:app.api.email_verification.mailer=mailbox

        def loopback(env, respond):
            if env.get('HTTP_HOST') != local or env.get('REMOTE_ADDR') != '127.0.0.1':
                respond('403 Forbidden', [('Content-Length', '0')])
                return [b'']
            if mailbox and env.get('PATH_INFO')=='/__qa__/email':
                body=json.dumps(mailbox.messages).encode();respond('200 OK',[('Content-Type','application/json'),('Content-Length',str(len(body)))]);return [body]
            env['HTTP_HOST'] = canonical
            env['wsgi.url_scheme'] = 'https'
            if env.get('HTTP_ORIGIN') == 'http://' + local:
                env['HTTP_ORIGIN'] = 'https://' + canonical
            return app(env, respond)

        with make_server('127.0.0.1', 0, loopback, handler_class=QuietHandler) as server:
            local = f'127.0.0.1:{server.server_port}'
            info = {'qa_url': 'http://' + local, 'pid': os.getpid()}
            if '--emitir-convite-ficticio' in sys.argv:
                info['invite'] = BetaInvites(app.api.identity).issue('qa-recorrencia@example.invalid')
                alias = 'qa-recuperacao@example.invalid'
                invite = BetaInvites(app.api.identity).issue(alias)
                app.api.registration.register(alias,'001236',accepted_notice=app.api.registration.NOTICE_VERSION,
                                              invite=invite)
                info['reset_code'] = BetaPasswordReset(app.api.identity).issue(alias)
                def stop_when_parent_closes():
                    sys.stdin.read()
                    server.shutdown()
                Thread(target=stop_when_parent_closes, daemon=True).start()
            print(json.dumps(info), flush=True)
            server.serve_forever()


if __name__ == '__main__':
    main()
