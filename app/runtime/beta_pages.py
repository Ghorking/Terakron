"""Serve the beta shell and its fixed assets through the canonical HTTPS origin."""

from gzip import compress
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re

from investment_records import FIELDS as INVESTMENT_WRITES
from public_information import public_assets, PAGES, ORIGIN
from beta_registration import BetaRegistration
from release_news import ReleaseNews
from access_policy import CODE_VALIDITY_HOURS
from help_tutorials import render_help_shell, render_tutorial
from financial_institutions import DIRECTORY_FILE


def render_release_items(summary_path, version):
    try:
        summary = json.loads(summary_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ''
    if not isinstance(summary, dict) or summary.get('version') != version:
        return ''
    changes = summary.get('changes')
    if not isinstance(changes, list) or not all(isinstance(text, str) and text.strip() for text in changes):
        return ''
    links = summary.get('tutorial_links', [])
    if not isinstance(links, list):
        links = []
    items = []
    for index, change in enumerate(changes):
        link = links[index] if index < len(links) else None
        suffix = ''
        if isinstance(link, dict):
            section, label = link.get('section'), link.get('label')
            if isinstance(section, str) and re.fullmatch(r'[a-z0-9-]+', section) and isinstance(label, str) and label.strip():
                suffix = f' <a href="/tutorial#{escape(section)}" target="_blank" rel="noopener">{escape(label)}</a>'
        items.append('<li>' + escape(change) + suffix + '</li>')
    return ''.join(items)


class BetaPages:
    PRIVATE_INDEX_HEADER = ('X-Robots-Tag', 'noindex, nofollow')
    CACHEABLE_TYPES = frozenset((
        'text/css', 'text/javascript', 'font/woff2', 'image/png', 'image/svg+xml',
        'application/manifest+json', 'application/json',
    ))
    ENTITY_TAG = re.compile(r'(?:W/)?"[\x21\x23-\x7e\x80-\xff]*"')
    GZIP_TYPES = frozenset({'text/css', 'text/javascript', 'application/javascript', 'application/json', 'image/svg+xml', 'text/plain'})
    GZIP_WEIGHT = re.compile(r'(gzip|\*)(?:\s*;\s*q\s*=\s*(1(?:\.0{0,3})?|0(?:\.[0-9]{0,3})?))?', re.IGNORECASE)

    def __init__(self, api, host, public_index=False, *, investments_enabled=False):
        self.api, self.host = api, host
        self.investments_enabled = investments_enabled
        self.news = ReleaseNews(api.identity)
        static = Path(__file__).resolve().parent / 'beta_static'
        version = (static.parent.parent / 'VERSAO').read_text(encoding='utf-8').strip()
        if not re.fullmatch(r'\d+\.\d{4}|1\.0040t', version):
            raise ValueError('Versão do aplicativo inválida.')
        api.release_version = version
        tutorial = f'tutorial-importacao-{version}.pdf'
        self.assets = {
            f'/{tutorial}': ('application/pdf', (static / tutorial).read_bytes()),
            '/tutorial': ('text/html; charset=utf-8', render_tutorial(version, investments_enabled=investments_enabled)),
            '/': ('text/html; charset=utf-8', render_help_shell((static / 'index.html').read_text(encoding='utf-8'), investments_enabled=investments_enabled)
                  .replace('__NOTICE_VERSION__', escape(BetaRegistration.NOTICE_VERSION, quote=True))
                  .replace('__INVESTMENT_VISIBILITY__', '' if investments_enabled else 'hidden inert')
                  .replace('__INVESTMENT_MODE__', 'all' if investments_enabled else 'per-user')
                  .replace('__APP_VERSION__', escape(version, quote=True))
                  .replace('__CODE_VALIDITY_HOURS__',str(CODE_VALIDITY_HOURS))
                  .replace('__RELEASE_ITEMS__', render_release_items(static.parent.parent / 'release-news.json', version)).encode()),
            # 1.0088 r30: página de abertura (proposta C) servida em / para quem ainda não tem sessão.
            '/abertura': ('text/html; charset=utf-8', (static / 'abertura.html').read_bytes()),
            '/abertura.css': ('text/css; charset=utf-8', (static / 'abertura.css').read_bytes()),
            # 1.0089 r35: página de Planos com a promoção Natal2026 (amostra na homologação local).
            '/planos': ('text/html; charset=utf-8', (static / 'planos.html').read_bytes()),
            '/planos.css': ('text/css; charset=utf-8', (static / 'planos.css').read_bytes()),
            '/inter-variable.woff2': ('font/woff2', (static / 'inter-variable.woff2').read_bytes()),
            '/beta.css': ('text/css; charset=utf-8', (static / 'beta.css').read_bytes()),
            '/dashboard.css': ('text/css; charset=utf-8', (static / 'dashboard.css').read_bytes()),
            '/dashboard.js': ('text/javascript; charset=utf-8', (static / 'dashboard.js').read_bytes()),
            '/financial-reports.js': ('text/javascript; charset=utf-8', (static / 'financial-reports.js').read_bytes()),
            '/modelo-importacao-terakron.xlsx': ('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', (static / 'modelo-importacao-terakron.xlsx').read_bytes()),
            '/modelo-completo-terakron.xlsx': ('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', (static / 'modelo-completo-terakron.xlsx').read_bytes()),
            '/modelo-completo-terakron.csv': ('text/csv; charset=utf-8', (static / 'modelo-completo-terakron.csv').read_bytes()),
            '/month-input-br.js': ('text/javascript; charset=utf-8', (static / 'month-input-br.js').read_bytes()),
            '/money-input.js': ('text/javascript; charset=utf-8', (static / 'money-input.js').read_bytes()),
            '/beta.js': ('text/javascript; charset=utf-8', (static / 'beta.js').read_bytes()),
            '/goal-notices.js': ('text/javascript; charset=utf-8', (static / 'goal-notices.js').read_bytes()),
            '/entry-history.js': ('text/javascript; charset=utf-8', (static / 'entry-history.js').read_bytes()),
            '/import-classifications.js': ('text/javascript; charset=utf-8', (static / 'import-classifications.js').read_bytes()),
            '/import-ui.js': ('text/javascript; charset=utf-8', (static / 'import-ui.js').read_bytes()),
            '/imposto-ui.js': ('text/javascript; charset=utf-8', (static / 'imposto-ui.js').read_bytes()),
            '/brand-logo.svg': ('image/svg+xml', (static / 'brand-logo.svg').read_bytes()),
            '/favicon.svg': ('image/svg+xml', (static / 'favicon.svg').read_bytes()),
            '/financial-institutions.json': ('application/json; charset=utf-8', DIRECTORY_FILE.read_bytes()),
            '/apple-touch-icon.png': ('image/png', (static / 'apple-touch-icon.png').read_bytes()),
        }
        for name in ("investimentos-demonstracao","investimentos-primeiro-acesso"):
            for ext,mime in (("css","text/css"),("js","text/javascript")):
                self.assets["/"+name+"."+ext]=(mime+"; charset=utf-8",(static/(name+"."+ext)).read_bytes())
            self.assets["/"+name] = ("text/html; charset=utf-8",(static/(name+".html")).read_bytes())
        for mark in (static / 'bank-logos').glob('*.png'):
            self.assets[f'/bank-logos/{mark.name}'] = ('image/png', mark.read_bytes())
        for number in range(1, 15):
            image = static / 'tutorial-importacao-ilustracoes' / f'{number:02d}.png'
            self.assets[f'/tutorial?ilustracao={number:02d}'] = ('image/png', image.read_bytes())

        self.public_index = public_index and host == ORIGIN.removeprefix("https://")
        self.assets.update(public_assets(self.public_index))
        for size in (192, 512):
            icon = f'icone-{size}.png'
            self.assets['/' + icon] = ('image/png', (static / icon).read_bytes())
        self.assets['/app.webmanifest'] = ('application/manifest+json', (static / 'app.webmanifest').read_bytes())
        # Only shared, fixed assets have validators. These URLs may stay the same
        # during deploys, so the browser revalidates before using stored bytes.
        self.asset_tags = {
            path: f'W/"{sha256(body).hexdigest()}"'
            for path, (content_type, body) in self.assets.items()
            if content_type.partition(';')[0] in self.CACHEABLE_TYPES
        }
        self.compressed_css = compress(self.assets['/beta.css'][1], mtime=0)

    @classmethod
    def accepts_gzip(cls, header):
        weights = {}
        for item in header.split(','):
            match = cls.GZIP_WEIGHT.fullmatch(item.strip())
            if match:
                encoding, weight = match.groups()
                weights[encoding.lower()] = float(weight) if weight is not None else 1
        return weights.get('gzip', weights.get('*', 0)) > 0

    def __call__(self, env, start_response):
        path = env.get('PATH_INFO')
        if path == '/tutorial':
            illustrated = path + '?' + env.get('QUERY_STRING', '')
            if illustrated in self.assets:
                path = illustrated
        if (self.public_index and path and path.endswith('/') and path[:-1] in PAGES
                and env.get('wsgi.url_scheme')=='https' and env.get('HTTP_HOST')==self.host
                and env.get('REQUEST_METHOD') in ('GET','HEAD')):
            start_response('308 Permanent Redirect', [('Location', ORIGIN + path[:-1]), ('Content-Length','0')])
            return [b'']
        if not self.investments_enabled and path and path.startswith('/api/workspaces/'):
            workspace, _, tail = path.removeprefix('/api/workspaces/').partition('/')
            action = tail.partition('/')[0]
            if action == 'investments' or action.startswith('investment-') or action in INVESTMENT_WRITES:
                from investment_access import InvestmentAccess
                token = self.api.accounts.session_token(env)
                try:
                    permitted = bool(token and InvestmentAccess(self.api.identity).permits(token, workspace))
                except Exception:
                    permitted = False
                if not permitted:
                    start_response('404 Not Found', [('Content-Length', '0'), ('Cache-Control', 'no-store'), self.PRIVATE_INDEX_HEADER])
                    return [b'']
        # /entrar é resolvido aqui (e não como cópia em assets) porque os adaptadores ajustam assets['/'] depois.
        landing = False
        if path == '/entrar':
            path = '/'
        elif path == '/' and env.get('REQUEST_METHOD') in ('GET', 'HEAD'):
            try:
                landing = not self.api.accounts.session_token(env)
            except Exception:
                landing = False
            if landing:
                path = '/abertura'
        if path == self.news.PATH:
            return self.news(env, start_response, self.host)
        if path not in self.assets:
            def private_response(status, headers, exc_info=None):
                private_headers = [(name,value) for name,value in headers if name.lower() != 'x-robots-tag']
                private_headers.append(self.PRIVATE_INDEX_HEADER)
                if exc_info is None:
                    return start_response(status, private_headers)
                return start_response(status, private_headers, exc_info)

            return self.api(env, private_response)
        if env.get('wsgi.url_scheme') != 'https' or env.get('HTTP_HOST') != self.host:
            start_response('403 Forbidden', [('Content-Length', '0'), self.PRIVATE_INDEX_HEADER])
            return [b'']
        if env.get('REQUEST_METHOD') not in ('GET', 'HEAD'):
            start_response('405 Method Not Allowed', [('Allow', 'GET, HEAD'), ('Content-Length', '0'), self.PRIVATE_INDEX_HEADER])
            return [b'']
        content_type, body = self.assets[path]
        indexing = ('X-Robots-Tag', 'index, follow') if self.public_index and (path in PAGES or landing) else self.PRIVATE_INDEX_HEADER
        tag = self.asset_tags.get(path)
        headers = [
            indexing, ('Cache-Control', 'private, no-cache' if tag else 'no-store'),
            ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer'),
            ('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; manifest-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"),
        ]
        if landing or path == '/':
            headers.append(('Vary', 'Cookie'))
        if path == '/beta.css':
            headers.append(('Vary', 'Accept-Encoding'))
            if self.accepts_gzip(env.get('HTTP_ACCEPT_ENCODING', '')):
                body = self.compressed_css
                tag = tag[:-1] + '-gzip"'
                headers.append(('Content-Encoding', 'gzip'))
        elif tag and len(body) > 1024 and content_type.partition(';')[0] in self.GZIP_TYPES:
            # Scripts grandes (beta.js ~1 MB) iam sem compressão; gzip reduz a transferência a ~1/5.
            headers.append(('Vary', 'Accept-Encoding'))
            if self.accepts_gzip(env.get('HTTP_ACCEPT_ENCODING', '')):
                cache = self.__dict__.setdefault('_gzip_cache', {})
                stored = cache.get(path)
                if stored is None or stored[0] is not body:
                    stored = cache[path] = (body, compress(body, mtime=0))
                body = stored[1]
                tag = tag[:-1] + '-gzip"'
                headers.append(('Content-Encoding', 'gzip'))
        if tag:
            headers.append(('ETag', tag))
            sent = env.get('HTTP_IF_NONE_MATCH', '')
            matches = self.ENTITY_TAG.findall(sent)
            if sent.strip() == '*' or any(value.removeprefix('W/') == tag[2:] for value in matches):
                start_response('304 Not Modified', headers)
                return []
        headers.extend((('Content-Type', content_type), ('Content-Length', str(len(body)))))
        start_response('200 OK', headers)
        return [b'' if env['REQUEST_METHOD'] == 'HEAD' else body]


_base_call=BetaPages.__call__
def _investment_guarded_call(self,env,start_response):
    path=env.get('PATH_INFO') or ''
    prefix='/api/workspaces/'
    action=path.removeprefix(prefix).partition('/')[2].partition('/')[0] if path.startswith(prefix) else ''
    protected=not self.investments_enabled and (action=='investments' or action.startswith('investment-') or action in INVESTMENT_WRITES)
    if not protected:return _base_call(self,env,start_response)
    from investment_access import protected_request,protected_action
    marker=protected_request.set(True)
    action_marker=protected_action.set(action)
    try:return _base_call(self,env,start_response)
    finally:protected_action.reset(action_marker);protected_request.reset(marker)
BetaPages.__call__=_investment_guarded_call
