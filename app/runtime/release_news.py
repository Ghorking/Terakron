"""Separate release-news opt out. No login or security-mail preference is changed."""
import hmac
from html import escape
import re
from urllib.parse import parse_qsl


class ReleaseNews:
    PATH = '/novidades/descadastro'
    TOKEN = re.compile(r'([1-9][0-9]{0,18})\.([0-9a-f]{64})')

    def __init__(self, identity):
        self.identity = identity

    def _signature(self, user_id, email):
        key = hmac.digest(self.identity.keys(), b'terakron:release-news:unsubscribe:v1', 'sha256')
        return hmac.digest(key, f'{user_id}:{email}'.encode(), 'sha256').hex()

    def link(self, user_id, email):
        if type(user_id) is not int or not 1 <= user_id < 2**63 or not email:
            raise ValueError('Destinatário inválido.')
        return f'https://terakron.com.br{self.PATH}?token={user_id}.{self._signature(user_id,email)}'

    def claim_notice(self, token, version):
        if not isinstance(version, str) or not re.fullmatch(r'[0-9]+\.[0-9]{4}', version):
            return False
        with self.identity.transaction() as db:
            user_id = self.identity.session_user(db, token)
            previous = db.execute('SELECT release_notice_seen FROM beta_users WHERE id=?', (user_id,)).fetchone()[0]
            parts = lambda value: tuple(map(int, value.split('.')))
            if previous and parts(previous) >= parts(version):
                return False
            db.execute('UPDATE beta_users SET release_notice_seen=? WHERE id=?', (version, user_id))
            return True

    def eligible(self, user_id):
        """Resolve a current verified recipient immediately before preparing delivery."""
        with self.identity.transaction() as db:
            row = db.execute('''SELECT contact_email FROM beta_users WHERE id=? AND active=1
                AND contact_email IS NOT NULL AND email_verified_at IS NOT NULL AND release_news_opted_out=0''',
                (user_id,)).fetchone()
        return row[0] if row else None

    def unsubscribe(self, token):
        match = self.TOKEN.fullmatch(token)
        if match is None or (user_id := int(match[1])) >= 2**63:
            return False
        with self.identity.transaction() as db:
            row = db.execute('''SELECT contact_email FROM beta_users WHERE id=? AND active=1
                                AND contact_email IS NOT NULL AND email_verified_at IS NOT NULL''', (user_id,)).fetchone()
            if not row or not hmac.compare_digest(match[2], self._signature(user_id, row[0])):
                return False
            db.execute('UPDATE beta_users SET release_news_opted_out=1 WHERE id=?', (user_id,))
            return True

    @staticmethod
    def _token(query):
        if len(query) > 128:
            raise ValueError('Link inválido.')
        pairs = parse_qsl(query, strict_parsing=True, max_num_fields=1)
        if len(pairs) != 1 or pairs[0][0] != 'token' or not ReleaseNews.TOKEN.fullmatch(pairs[0][1]):
            raise ValueError('Link inválido.')
        return pairs[0][1]

    def __call__(self, env, start_response, host):
        if env.get('wsgi.url_scheme') != 'https' or env.get('HTTP_HOST') != host:
            return self._response(start_response, '403 Forbidden', 'Origem não permitida.')
        method = env.get('REQUEST_METHOD')
        if method not in ('GET','POST'):
            return self._response(start_response, '405 Method Not Allowed', 'Método não permitido.')
        try:
            if method == 'GET':
                token = self._token(env.get('QUERY_STRING',''))
                form = ('<form method="post" action="'+self.PATH+'">'
                        '<input type="hidden" name="token" value="'+escape(token, quote=True)+'">'
                        '<button>Confirmar descadastro</button></form>')
                return self._response(start_response, '200 OK', 'Deseja deixar de receber as novidades do TeraKron?', form)
            if env.get('HTTP_ORIGIN') != 'https://' + host:
                return self._response(start_response, '403 Forbidden', 'Origem não permitida.')
            length = env.get('CONTENT_LENGTH','')
            if (env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING')
                    or env.get('CONTENT_TYPE','').split(';',1)[0] != 'application/x-www-form-urlencoded'
                    or not re.fullmatch(r'[1-9][0-9]{0,2}',length) or int(length) > 128):
                raise ValueError('Link inválido.')
            raw = env['wsgi.input'].read(int(length))
            if len(raw) != int(length) or not self.unsubscribe(self._token(raw.decode('ascii'))):
                raise ValueError('Link inválido.')
        except (ValueError, KeyError):
            return self._response(start_response, '400 Bad Request', 'Não foi possível confirmar este link.')
        return self._response(start_response, '200 OK', 'Preferência salva. Você deixou de receber e-mails de novidades.')

    @staticmethod
    def _response(start_response, status, text, form=''):
        body = ('<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                '<title>Novidades do TeraKron</title><main><h1>Novidades do TeraKron</h1>'
                '<p>'+escape(text)+'</p>'+form+'</main></html>').encode()
        start_response(status,[('Content-Type','text/html; charset=utf-8'),('Content-Length',str(len(body))),
                               ('Cache-Control','no-store'),('Referrer-Policy','no-referrer'),
                               ('X-Robots-Tag','noindex, nofollow'),('X-Content-Type-Options','nosniff'),
                               ('Content-Security-Policy',"default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")])
        return [body]
