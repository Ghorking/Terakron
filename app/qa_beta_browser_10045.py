"""Loopback-only browser QA with temporary credentials and synthetic data."""

from contextlib import closing, nullcontext
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4
from wsgiref.simple_server import WSGIRequestHandler, make_server

from sqlcipher3 import dbapi2

HERE = Path(__file__).resolve().parent
RUNTIME = HERE / 'beta-convidados' / 'runtime'
sys.path.insert(0, str(RUNTIME if RUNTIME.is_dir() else HERE / 'runtime'))
from beta_runtime import build_beta
from access_policy import HOMOLOGATION_IDLE_SECONDS
from beta_invites import BetaInvites
from beta_password_reset import BetaPasswordReset
from encrypted_store import EncryptedStore
from key_envelopes import KeyEnvelopes


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *_args):
        pass


def main():
    os.umask(0o077)
    demo_forecasts = '--demonstrar-previsoes' in sys.argv
    local_port = next((int(arg.split('=',1)[1]) for arg in sys.argv if arg.startswith('--porta-local=')),0)
    if '--downloads-qa' in sys.argv:
        # The deployment has no NumPy. The bundled Windows QA runtime can stall loading its native module.
        sys.modules['numpy'] = None
    local_data = os.environ.get('TERAKRON_QA_LOCAL_DATA') if demo_forecasts else None
    persisted=os.environ.get('QA_PERSIST_STATE')
    scope=nullcontext(persisted) if persisted else TemporaryDirectory(prefix='terakron-browser-qa-', dir=local_data)
    with scope as scratch:
        identity_key = bytes(range(32)) if persisted else secrets.token_bytes(32)
        from key_envelopes import RetiredWorkspaceKeys
        base=Path(scratch).resolve()
        state=base/'state'
        state.mkdir(exist_ok=bool(persisted))
        confirmations=base/'confirmed'
        confirmations.mkdir(exist_ok=bool(persisted))
        registry=base/'retirements'
        registry.touch()
        vault = KeyEnvelopes({'qa': bytes(range(32,64)) if persisted else secrets.token_bytes(32)},RetiredWorkspaceKeys(registry,state,confirmations))
        canonical = 'terakron.com.br'
        store = EncryptedStore(dbapi2)
        app = build_beta(state, store, lambda: identity_key, vault,
                         lambda workspace: vault.generate(workspace, 'finance', 'qa'), limit=6, pages=True,
                         investments_enabled="--investimentos" in sys.argv,
                         session_idle_seconds=HOMOLOGATION_IDLE_SECONDS if demo_forecasts else None)
        if '--local-layout-qa' in sys.argv:
            from homologacao_layout_notas import attach
            attach(app)
        class Mailbox:
            configured=True
            def __init__(self):self.messages=[]
            def send_code(self,email,code):self.messages.append(dict(email=email,code=code))
            def send_closure_code(self,email,code):self.messages.append(dict(email=email,code=code,purpose='closure'))
            def send_notice(self,email,kind):pass
            def send_recovery(self,email,password):self.messages.append(dict(email=email,temporary_password=password))
            def send_factor_code(self,email,code,purpose):self.messages.append(dict(email=email,code=code,purpose=purpose))
        mailbox=Mailbox() if '--email-qa' in sys.argv else None
        if mailbox:
            app.api.email_verification.mailer=mailbox
            app.api.factors.mailer=mailbox
        alias='qa-factor@example.invalid';password='SeguraQA123!'
        reuse=os.environ.get('QA_REUSE_STATE')=='1'
        invite=None if reuse else BetaInvites(app.api.identity).issue(alias)
        if '--provar-retorno' in sys.argv:
            import shutil
            from signup_flow import SignupFlow
            neighbor='outro-convidado@example.invalid'
            BetaInvites(app.api.identity).issue(neighbor)
            SignupFlow(app.api.registration,mailbox).request(alias,'factor-browser@example.org',invite,app.api.registration.NOTICE_VERSION)
            pre_signup=base/'antes-do-cadastro'
            shutil.copytree(state,pre_signup)
        if not reuse:app.api.registration.register(alias,password,accepted_notice=app.api.registration.NOTICE_VERSION,invite=invite)
        if '--investment-access-qa' in sys.argv and not reuse:
            for other in ('qa-investidor@example.invalid','qa-investidor-dois@example.invalid'):
                other_invite=BetaInvites(app.api.identity).issue(other)
                app.api.registration.register(other,password,accepted_notice=app.api.registration.NOTICE_VERSION,invite=other_invite)
        with app.api.identity.transaction() as db:
            db.execute('UPDATE beta_users SET contact_email=?,email_verified_at=? WHERE email=?',('factor-browser@example.invalid',app.api.identity.clock(),alias))
            if os.environ.get('QA_INVESTMENT_MAIL')=='1':
                for address in ('qa-investidor@example.invalid','qa-investidor-dois@example.invalid'):
                    db.execute('UPDATE beta_users SET contact_email=?,email_verified_at=? WHERE email=?',(address,app.api.identity.clock(),address))
            if '--support-operator-qa' in sys.argv:
                from support_tickets import SupportTickets
                SupportTickets.grant_verified_operator(db,'factor-browser@example.invalid')
        if os.environ.get('QA_INVESTMENT_MAIL')=='1':
            class InvestmentMailFixture:
                configured=True
                def __init__(self):self.deliveries=[]
                def send_investment_access(self,recipient):
                    self.deliveries.append(recipient)
                    app.assets['/__qa__/investment-mails']=('application/json',json.dumps(self.deliveries).encode())
                    if recipient=='qa-investidor-dois@example.invalid':raise RuntimeError('falha SMTP fictícia após aceitação possível')
            app.api.email_verification.mailer=InvestmentMailFixture()
            app.assets['/__qa__/investment-mails']=('application/json',b'[]')
        if '--carteira-qa' in sys.argv:
            token, ws = app.api.identity.login_beta(alias,password)
            try:
                def fixture(action,**values):
                    return app.api.writes.execute(token,ws,action,dict(request_key=uuid4().hex,**values))
                acct=fixture('account',name='Corretora QA',amount='1000',initial_day='2026-01-01',account_type='brokerage')['id']
                fixture('asset-add',name='Ativo QA',asset_class='Ação')
                from account_dates import today_in_sao_paulo
                fixture('movement',account_id=acct,kind='income',amount='10.00',day=today_in_sao_paulo().isoformat(),description='Dividendo fictício')
            finally:
                app.api.identity.logout(token)
        if demo_forecasts:
            token, workspace = app.api.identity.login_beta(alias,password)

            def write(action,**data):
                return app.api.writes.execute(token,workspace,action,dict(request_key=uuid4().hex,**data))

            try:
                account=write('account',name='Conta homologação local',amount='5000',initial_day='2026-01-01',
                              account_type='checking')['id']
                for description,kind,amount in (('Aluguel previsto local','expense','1450.00'),
                                                 ('Recebimento mensal local','income','750.32')):
                    write('planned',account_id=account,description=description,kind=kind,amount=amount,
                          expected_day='2026-03-01')
            finally:
                app.api.identity.logout(token)
            sample=('Data;Histórico;Docto.;Crédito (R$);Débito (R$);Saldo (R$)\n'
                    '02/03/2026;Aluguel do extrato local;1;;-1450,00;3550,00\n'
                    '02/03/2026;Recebimento mensal local;2;750,31;;4300,31\n').encode('utf-8')

        def loopback(env, respond):
            if env.get('HTTP_HOST') != local or env.get('REMOTE_ADDR') != '127.0.0.1':
                respond('403 Forbidden', [('Content-Length', '0')])
                return [b'']
            if mailbox and env.get('PATH_INFO')=='/__qa__/email':
                body=json.dumps(mailbox.messages).encode();respond('200 OK',[('Content-Type','application/json'),('Content-Length',str(len(body)))]);return [body]
            if demo_forecasts and env.get('PATH_INFO')=='/__qa__/saude' and env['REQUEST_METHOD'] in ('GET','HEAD'):
                try:
                    finance = state / 'workspaces' / workspace / 'financeiro.sqlite3'
                    if not finance.is_file() or finance.stat().st_size == 0:
                        raise OSError('Banco de teste indisponível.')
                    with closing(store.connect(state/'identity.sqlite3', identity_key, readonly=True)) as db:
                        db.execute('SELECT 1 FROM beta_users LIMIT 1').fetchone()
                    respond('200 OK', [('Content-Length','0'),('Cache-Control','no-store')])
                except Exception:
                    respond('503 Service Unavailable', [('Content-Length','0'),('Cache-Control','no-store')])
                return [b'']
            if demo_forecasts and env.get('PATH_INFO')=='/__qa__/extrato-previsoes.csv' and env['REQUEST_METHOD']=='GET':
                respond('200 OK',[('Content-Type','text/csv; charset=utf-8'),('Content-Length',str(len(sample))),
                                  ('Content-Disposition','attachment; filename="extrato-ficticio-previsoes.csv"'),
                                  ('Cache-Control','no-store')])
                return [sample]
            env['HTTP_HOST'] = canonical
            env['wsgi.url_scheme'] = 'https'
            if env.get('HTTP_ORIGIN') == 'http://' + local:
                env['HTTP_ORIGIN'] = 'https://' + canonical
            return app(env, respond)

        with make_server('127.0.0.1', local_port, loopback, handler_class=QuietHandler) as server:
            local = f'127.0.0.1:{server.server_port}'
            info = {'qa_url': 'http://' + local, 'pid': os.getpid(),'user':alias,'password':password}
            if demo_forecasts:
                info['sample_url']='http://'+local+'/__qa__/extrato-previsoes.csv'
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
            if '--provar-retorno' in sys.argv:
                import shutil
                from account_retirement import stage_filtered_state
                from encrypted_backups import EncryptedBackups
                snapshot=base/'anterior'
                shutil.copytree(state,snapshot)
                with app.api.identity.transaction() as db:
                    retired_workspace=db.execute('SELECT workspace FROM beta_registrations JOIN beta_users ON id=user_id WHERE email=?',(info['user'],)).fetchone()[0]
                    survivor=db.execute('SELECT id FROM beta_users WHERE email=?',(alias,)).fetchone()[0]
            server.serve_forever()
            if '--provar-retorno' in sys.argv:
                assert retired_workspace in vault.retired_workspaces.read()
                assert not (state/'workspaces'/retired_workspace).exists()
                assert (snapshot/'workspaces'/retired_workspace/'financeiro.sqlite3').is_file()
                after=base/'restaurado'
                stage_filtered_state(EncryptedBackups(app.api.identity.store),snapshot,after,identity_key,vault.retired_workspaces)
                assert not (after/'workspaces'/retired_workspace).exists()
                with closing(app.api.identity.store.connect(after/'identity.sqlite3',identity_key,readonly=True)) as db:
                    assert db.execute('SELECT id FROM beta_users').fetchall()==[(survivor,)]
                print('APROVADO: o registro gerado pelo clique impede a volta da conta no backup anterior.',flush=True)
                clean_pre=base/'antes-do-cadastro-restaurado'
                stage_filtered_state(EncryptedBackups(app.api.identity.store),pre_signup,clean_pre,identity_key,vault.retired_workspaces)
                with closing(app.api.identity.store.connect(clean_pre/'identity.sqlite3',identity_key,readonly=True)) as db:
                    assert db.execute('SELECT email FROM beta_invites').fetchall()==[(neighbor,)]
                    assert db.execute('SELECT COUNT(*) FROM beta_signup_flows').fetchone()==(0,)
                    assert db.execute('SELECT COUNT(*) FROM beta_users').fetchone()==(0,)


if __name__ == '__main__':
    main()

