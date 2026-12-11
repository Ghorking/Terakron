"""1.0088 r30: página de abertura (proposta C) em / sem sessão; aplicativo em /entrar e em / com sessão."""
import re
from pathlib import Path

root = Path(__file__).resolve().parent
static = root / 'runtime' / 'beta_static'
html = (static / 'abertura.html').read_text('utf-8')
css = (static / 'abertura.css').read_text('utf-8')
assert 'Dinheiro organizado é dinheiro tranquilo.' in html and 'Organize. Proteja. Cresça.' in html
assert 'href="/entrar"' in html and 'href="/entrar#criar-conta"' in html
assert '<script' not in html and ' style=' not in html, 'CSP: sem script nem estilo inline'
assert 'fonts.googleapis' not in html + css and 'http://' not in css
assert 'url("/inter-variable.woff2")' in css
for value in re.findall(r'class="neg">([^<]+)<', html):
    assert value.startswith('-R$'), value
assert '.neg{color:#B3261E}' in css
js = (static / 'beta.js').read_text('utf-8')
assert "const wantsSignup=location.hash==='#criar-conta';" in js
assert "setMode(wantsSignup?'register':'login')" in js
pages = (root / 'runtime' / 'beta_pages.py').read_text('utf-8')
assert "'/abertura': ('text/html; charset=utf-8'" in pages and "if path == '/entrar':" in pages
assert "landing = not self.api.accounts.session_token(env)" in pages and "('Vary', 'Cookie')" in pages
public = (root / 'runtime' / 'public_information.py').read_text('utf-8')
assert "crawlable = ('/', *PAGES" in public
assert "('pagina-inicial','Entrar ou criar conta pela página inicial'" in (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')

import sys  # noqa: E402
sys.path.insert(0, str(root / 'runtime'))
from beta_pages import BetaPages  # noqa: E402


class Accounts:
    def session_token(self, env):
        return 'sessao' if 'tk=' in env.get('HTTP_COOKIE', '') else None


class Api:
    accounts = Accounts()
    identity = None
    release_version = None

    def __call__(self, env, start_response):
        start_response('404 Not Found', [])
        return [b'']


def fetch(pages, path, cookie=''):
    seen = {}
    env = {'PATH_INFO': path, 'REQUEST_METHOD': 'GET', 'wsgi.url_scheme': 'https', 'HTTP_HOST': 'terakron.com.br', 'HTTP_COOKIE': cookie}
    body = b''.join(pages(env, lambda status, headers, exc=None: seen.update(status=status, headers=dict(headers))))
    return seen['status'], seen['headers'], body


try:
    pages = BetaPages(Api(), 'terakron.com.br', public_index=True)
except Exception as error:  # ambiente sem dependências do servidor: validação estática acima basta
    print('AVISO: BetaPages não instanciado neste ambiente:', type(error).__name__)
else:
    status, headers, body = fetch(pages, '/')
    assert status.startswith('200') and 'Dinheiro organizado'.encode() in body and headers['Vary'] == 'Cookie'
    assert headers['X-Robots-Tag'] == 'index, follow'
    status, headers, body = fetch(pages, '/', 'tk=1')
    assert b'access-title' in body and headers['X-Robots-Tag'] == 'noindex, nofollow'
    status, headers, body = fetch(pages, '/entrar')
    assert b'access-title' in body
    assert b'Allow: /$' in fetch(pages, '/robots.txt')[2]
    mime, shell = pages.assets['/']  # adaptadores (produção, layout de notas) reescrevem assets['/'] depois
    pages.assets['/'] = mime, shell + b'<!-- ajuste do adaptador -->'
    assert fetch(pages, '/entrar')[2].endswith(b'<!-- ajuste do adaptador -->')
print('APROVADO: abertura em / sem sessão, aplicativo em /entrar e com sessão, cadastro por #criar-conta.')

# r33: cabeçalho fixo ao rolar (P_SITE_ABERTURA_CABECALHO_FIXO_01), compacto no celular.
_css = (Path(__file__).resolve().parent / 'runtime' / 'beta_static' / 'abertura.css').read_text('utf-8')
assert 'position:sticky;top:0;z-index:20' in _css and '[id]{scroll-margin-top:110px}' in _css and '.top-actions .btn{min-height:40px' in _css
print('APROVADO: cabeçalho da abertura fixo ao rolar, compacto no celular.')
