"""Comparação de layouts com lançamentos fictícios, exclusiva da homologação local."""

from base64 import b64encode

from gzip import compress
from hashlib import sha256

from pathlib import Path

import re



ROUTE = '/previas/notas'

BAR_CSS = b"""

.notas-layouts{display:inline-flex;align-items:center;gap:3px}

.notas-layouts button{display:inline-grid;place-items:center;min-width:25px;height:26px;

border:1px solid currentColor;border-radius:5px;color:inherit;padding:0;background:transparent;font:600 12px/1 system-ui}

.notas-layouts button:hover,.notas-layouts button:focus-visible{background:white;color:#204b6d}

@media(max-width:640px){.app-header:has(.notas-layouts){flex-wrap:wrap;height:auto}

.header-end:has(.notas-layouts){flex-wrap:wrap}.notas-layouts button{min-width:24px}}

"""



def build_page():

    outputs = Path(__file__).resolve().parent / 'outputs'

    page = (outputs / 'previa-notas-ajuste-do-liquido.html').read_text(encoding='utf-8-sig')

    parts = outputs / 'layouts-notas'

    changes = [

        ('<main>', (parts / 'lote.html').read_text(encoding='utf-8') + '\n<main>'),

        ('</style>', (parts / 'lote.css').read_text(encoding='utf-8') + '\n' + (parts / 'comparacao.css').read_text(encoding='utf-8') + '\n</style>'),

        (' drawAssets(n,a);', " drawAssets(n,a);\n window.dispatchEvent(new Event('nota-atualizada'));"),

        ('</script>', (parts / 'comparacao.js').read_text(encoding='utf-8') + '\n</script>'),

    ]

    for marker, replacement in changes:

        if page.count(marker) != 1:

            raise ValueError('Prévia de notas incompatível com a comparação.')

        page = page.replace(marker, replacement)

    return page.encode('utf-8')



def apply_shared_pages(app):
    if getattr(app, '_investment_pages_ready', False):
        return
    from homologacao_paginas_notas import apply_pages
    mime, home = app.assets['/']
    app.assets['/'] = mime, apply_pages(home, app.assets)
    app.compressed_css = compress(app.assets['/beta.css'][1], mtime=0)
    for path in ('/','/beta.js','/beta.css'):
        if path in app.asset_tags:
            app.asset_tags[path] = f'W/"{sha256(app.assets[path][1]).hexdigest()}"'
    app._investment_pages_ready = True


def attach(app):
    """Attach the comparison only when called by the permanent loopback launcher."""
    from homologacao_paginas_notas import LOCAL_REVISION
    apply_shared_pages(app)
    assets = app.assets
    page = build_page()

    script, = re.findall(rb'<script>(.*?)</script>', page, flags=re.S)

    digest = b64encode(sha256(script).digest()).decode('ascii')

    policy = (f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; "

              "img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")

    buttons = ''.join(

        f'<button type="button" data-note-layout="{i}" aria-label="Layout {i} · {label}" aria-pressed="{str(i == 1).lower()}" title="{label}">{i}</button>'

        for i, label in enumerate(('TeraKron', 'Painel de conferência', 'Compacto', 'Visão do lote', 'Mesa de conferência', 'Lote e mesa sem tarja', 'Compacto do arquivo original'), 1)

    )

    nav = f'<nav class="notas-layouts" aria-label="Layouts das notas">{buttons}</nav>'.encode('utf-8')

    mime, home = assets['/']

    marker = b'<div class="header-end">'

    if home.count(marker) != 1:

        raise ValueError('Barra superior da homologação não encontrada.')

    css_path = ROUTE + '-barra.css'

    home = home.replace(marker, marker + nav)
    home = home.replace(b'</head>', f'<link rel="stylesheet" href="{css_path}"></head>'.encode())

    home = re.sub(rb'(Beta de testes .{1,4} vers.{1,3}o [0-9]+\.[0-9]{4})(?: r[0-9]+)?(?=</span>)',
                  lambda match: match[1]+b' '+LOCAL_REVISION.encode('ascii'),home,count=1)
    assets['/'] = mime, home
    assets[css_path] = ('text/css; charset=utf-8', BAR_CSS)
    if '/' in app.asset_tags:
        app.asset_tags['/'] = f'W/"{sha256(home).hexdigest()}"'

    def dispatch(environ, respond):

        path = environ.get('PATH_INFO')

        if path not in (ROUTE, css_path):

            return None

        method = environ.get('REQUEST_METHOD')

        if method not in ('GET', 'HEAD'):

            respond('405 Method Not Allowed', [('Allow', 'GET, HEAD'), ('Content-Length', '0')])

            return [b'']

        body, content_type = (page, 'text/html') if path == ROUTE else (BAR_CSS, 'text/css')

        respond('200 OK', [('Content-Type', content_type + '; charset=utf-8'), ('Content-Length', str(len(body))),

                           ('Cache-Control', 'no-store'), ('Content-Security-Policy', policy),

                           ('X-Content-Type-Options', 'nosniff')])

        return [body if method == 'GET' else b'']

    return dispatch

