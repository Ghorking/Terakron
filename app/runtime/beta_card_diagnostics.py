"""Bounded, session-scoped diagnostics for the beta card registration flow."""
from datetime import datetime, timezone
import json
import re

from beta_identity import AccessDenied
from database_backend import Error


class BetaCardDiagnostics:
    PATH = '/api/beta/diagnostico-cartao'
    DAYS = 7
    LIMIT = 100
    ACTIONS = {'preview': 'conferir_previa', 'confirm': 'confirmar_cartao'}
    OUTCOMES = {'ok', 'validation', 'network', 'service', 'interface'}

    def __init__(self, identity):
        self.identity = identity

    @staticmethod
    def install(db):
        db.execute("""CREATE TABLE IF NOT EXISTS beta_card_diagnostics(
            user_id INTEGER NOT NULL REFERENCES beta_users(id) ON DELETE CASCADE,
            attempt TEXT NOT NULL, action TEXT NOT NULL, version TEXT NOT NULL,
            clicked REAL NOT NULL, finished REAL, outcome TEXT, status INTEGER, reference TEXT,
            PRIMARY KEY (user_id,attempt)
        )""")
        db.execute('CREATE INDEX IF NOT EXISTS beta_card_diag_expiry ON beta_card_diagnostics(clicked)')
        db.execute('CREATE INDEX IF NOT EXISTS beta_card_diag_user_recent ON beta_card_diagnostics(user_id,clicked DESC,attempt DESC)')

    @classmethod
    def read_event(cls, env):
        length = env.get('CONTENT_LENGTH', '')
        if not re.fullmatch('[0-9]{1,3}', length) or not 1 <= int(length) <= 256:
            raise ValueError()
        raw = env['wsgi.input'].read(int(length))
        if len(raw) != int(length):
            raise ValueError()
        payload = json.loads(raw.decode('utf-8'))
        if not isinstance(payload, dict):
            raise ValueError()
        kind = payload.get('event')
        common = {'event', 'attempt', 'action'}
        if kind == 'click':
            if payload.keys() != common:
                raise ValueError()
        elif kind == 'result':
            if payload.keys() != common | {'outcome', 'status', 'reference'}:
                raise ValueError()
            outcome, status, reference = (payload[key] for key in ('outcome', 'status', 'reference'))
            if not isinstance(outcome, str) or outcome not in cls.OUTCOMES:
                raise ValueError()
            if status is not None and (type(status) is not int or not 100 <= status <= 599):
                raise ValueError()
            if reference is not None and (not isinstance(reference, str) or not re.fullmatch('[a-f0-9]{16}', reference)):
                raise ValueError()
        else:
            raise ValueError()
        attempt, action = payload['attempt'], payload['action']
        if not isinstance(attempt, str) or not re.fullmatch('[a-f0-9]{32}', attempt):
            raise ValueError()
        if not isinstance(action, str) or action not in cls.ACTIONS:
            raise ValueError()
        return payload

    def store(self, db, user_id, now, version, event):
        self.prune(db, now)
        attempt = event['attempt']
        action = self.ACTIONS[event['action']]
        if event['event'] == 'click':
            db.execute("""INSERT OR IGNORE INTO beta_card_diagnostics(user_id,attempt,action,version,clicked)
                VALUES (?,?,?,?,?)""", (user_id, attempt, action, version, now))
            db.execute("""DELETE FROM beta_card_diagnostics WHERE user_id=? AND attempt IN (
                SELECT attempt FROM beta_card_diagnostics WHERE user_id=?
                ORDER BY clicked DESC,attempt DESC LIMIT -1 OFFSET ?)""", (user_id, user_id, self.LIMIT))
        else:
            db.execute("""UPDATE beta_card_diagnostics SET finished=?,outcome=?,status=?,reference=?
                WHERE user_id=? AND attempt=? AND action=? AND finished IS NULL""",
                (now, event['outcome'], event['status'], event['reference'], user_id, attempt, action))

    def prune(self, db, now):
        return db.execute(
            'DELETE FROM beta_card_diagnostics WHERE clicked <= ?',
            (now - self.DAYS * 86400,),
        ).rowcount

    @staticmethod
    def timestamp(value):
        return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec='seconds')

    def export(self, db, user_id, *, now):
        rows = db.execute("""SELECT attempt,action,version,clicked,finished,outcome,status,reference
            FROM beta_card_diagnostics WHERE user_id=? AND clicked>? ORDER BY clicked,attempt""",
                          (user_id, now - self.DAYS * 86400))
        lines = []
        for attempt, action, version, clicked, finished, outcome, status, reference in rows:
            base = dict(tentativa=attempt, tela='cadastro_cartao', acao=action, versao=version)
            lines.append(dict(base, evento='clique', horario_utc=self.timestamp(clicked)))
            if finished is not None:
                lines.append(dict(base, evento='resultado', horario_utc=self.timestamp(finished),
                                  resultado=outcome, status_http=status, referencia=reference))
        return ''.join(json.dumps(line, ensure_ascii=False, separators=(',',':'))+'\n' for line in lines).encode()

    def handle(self, env, start_response, host, token, version):
        method = env.get('REQUEST_METHOD')
        if (env.get('wsgi.url_scheme') != 'https' or env.get('HTTP_HOST') != host
                or env.get('HTTP_SEC_FETCH_SITE') not in (None,'same-origin')):
            return self.response(start_response, '403 Forbidden')
        if method != 'POST':
            return self.response(start_response, '405 Method Not Allowed', extra=[('Allow','POST')])
        if env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING'):
            return self.response(start_response, '400 Bad Request')
        if method == 'POST' and (env.get('HTTP_ORIGIN') != 'https://' + host
                or env.get('CONTENT_TYPE','').split(';',1)[0].strip().lower() != 'application/json'):
            return self.response(start_response, '403 Forbidden')
        if not token:
            return self.response(start_response, '401 Unauthorized')
        try:
            event = self.read_event(env) if method == 'POST' else None
        except (ValueError, RecursionError):
            return self.response(start_response, '400 Bad Request')
        try:
            with self.identity.transaction() as db:
                user_id = self.identity.session_user(db, token, touch=False)
                now = self.identity.clock()
                self.store(db, user_id, now, version, event)
        except AccessDenied:
            return self.response(start_response, '401 Unauthorized')
        except Error:
            return self.response(start_response, '503 Service Unavailable')
        return self.response(start_response, '204 No Content')

    @staticmethod
    def response(start_response, status, body=b'', extra=()):
        headers = [('Cache-Control','no-store'), ('X-Content-Type-Options','nosniff'), *extra]
        if status != '204 No Content':
            headers.append(('Content-Length',str(len(body))))
        start_response(status, headers)
        return [body]
