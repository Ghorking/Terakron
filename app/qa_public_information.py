from gzip import decompress
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree as ET
from beta_pages import BetaPages
from public_information import ORIGIN, PAGES, PRIVACY, PUBLIC_PAGE_ASSETS
from urllib.parse import unquote

class Tags(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.tags = []
        self.feed(page)
    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

class PrivateAPI(SimpleNamespace):
    accounts = SimpleNamespace(session_token=lambda environ: None)

    def __call__(self, env, start_response):
        start_response('401 Unauthorized', [('Content-Length', '0'), ('Cache-Control', 'no-store'),
            ('x-robots-tag', 'index'), ('Set-Cookie', 'test=1'), ('Set-Cookie', 'other=2')])
        return [b'']

def read(app, path, method="GET"):
    responses=[]
    body=b"".join(app(dict(PATH_INFO=path, HTTP_HOST=app.host, REQUEST_METHOD=method, **{"wsgi.url_scheme":"https"}),lambda status,headers:responses.append((status,dict(headers)))))
    assert responses[0][0]=="200 OK"
    return body.decode(), responses[0][1]

for public in (True, False):
    app=BetaPages(PrivateAPI(identity=None),"terakron.com.br", public)
    titles=set()
    descriptions=set()
    for path in PAGES:
        page,headers=read(app,path)
        tags=Tags(page).tags
        assert ("index, follow" if public else "noindex, nofollow")==headers["X-Robots-Tag"]
        assert any(tag=="link" and a.get("href")==ORIGIN+path and a.get("rel")=="canonical" for tag,a in tags)
        descriptions.add(next(a["content"] for tag,a in tags if a.get("name")=="description"))
        titles.add(page.split("<title>")[1].split("</title>")[0])
        links=[a["href"] for tag,a in tags if tag=="a"]
        assert set(PAGES)-{path}<=set(links)
        if path=="/contato":
            assert all(any(label in unquote(link) for link in links) for label in PRIVACY)
        app_items=[attrs for _,attrs in tags if attrs.get('itemtype')=='https://schema.org/WebApplication']
        if path=="/conheca":
            assert len(app_items)==1 and app_items[0]['itemid']==ORIGIN+path
            properties={attrs['itemprop']:attrs for _,attrs in tags if 'itemprop' in attrs}
            assert set(properties)=={'name','applicationCategory','url','description'}
            assert properties['applicationCategory']['content']=='FinanceApplication'
            assert properties['url']['href']==ORIGIN+path
            assert f'<p itemprop="description">{PAGES[path][1]}</p>' in page
        else:
            assert not app_items
        assert read(app,path,"HEAD")[0]==""
        alternate = []
        payload = b''.join(app({'PATH_INFO':path+'/','HTTP_HOST':app.host,'REQUEST_METHOD':'GET',
            'wsgi.url_scheme':'https'},lambda status,headers:alternate.append((status,dict(headers)))))
        assert payload==b''
        if public:
            assert alternate[0][0]=='308 Permanent Redirect' and alternate[0][1]['Location']==ORIGIN+path
        else:
            assert alternate[0][0]=='401 Unauthorized' and 'Location' not in alternate[0][1]
    assert len(titles)==len(descriptions)==len(PAGES)
    robots=read(app,"/robots.txt")[0]
    assert "Disallow: /" in robots
    assert ("Sitemap:" in robots)==public
    allowed = {line.removeprefix('Allow: ') for line in robots.splitlines() if line.startswith('Allow: ')}
    if public:
        assert allowed == {path+'$' for path in ('/', *PAGES, *PUBLIC_PAGE_ASSETS, '/sitemap.xml')}
        sitemap=ET.fromstring(read(app,"/sitemap.xml")[0])
        assert {n.text for n in sitemap.iter() if n.tag.endswith("}loc")}=={ORIGIN+p for p in ('/', *PAGES)}
    else:
        assert not allowed
        assert "/sitemap.xml" not in app.assets
    # 1.0088 r30: sem sessão, / serve a página de abertura; o aplicativo fica em /entrar.
    landing,headers=read(app,"/")
    assert "Dinheiro organizado" in landing and headers["Vary"]=="Cookie"
    assert headers["X-Robots-Tag"]==("index, follow" if public else "noindex, nofollow")
    shell,headers=read(app,"/entrar")
    assert headers["X-Robots-Tag"]=="noindex, nofollow"
    assert "/tutorial#erros" in shell and 'href="/conheca"' in shell
    for path, expected in (('/api/beta/session', '401 Unauthorized'),
            ('/api/workspaces/00000000-0000-0000-0000-000000000000/investments', '404 Not Found')):
        result = []
        payload = b''.join(app({'PATH_INFO':path,'HTTP_HOST':app.host,'REQUEST_METHOD':'GET','wsgi.url_scheme':'https'},
            lambda status,headers: result.append((status, headers))))
        status, headers = result[0]
        assert status == expected and payload == b''
        assert [value for name,value in headers if name.lower() == 'x-robots-tag'] == ['noindex, nofollow']
        assert dict(headers)['Cache-Control'] == 'no-store'
        if expected.startswith('401'):
            assert [value for name,value in headers if name == 'Set-Cookie'] == ['test=1', 'other=2']
print("OK: duas configurações WSGI, páginas, links, metadados, Ajuda, contato, privacidade, robots e sitemap")
    # end
import json, struct
manifest=json.loads(read(app,"/app.webmanifest")[0])
assert manifest["start_url"]==manifest["scope"]=="/"
for icon in manifest["icons"]:
    mime,body=app.assets[icon["src"]]
    assert mime==icon["type"]
    if mime=="image/png":
        w,h=struct.unpack(">II",body[16:24])
        assert icon["sizes"]==f"{w}x{h}"
print("OK: manifesto e dimensões dos ícones de instalação")

def exchange(app, path, method='GET', **options):
    responses = []
    payload = b''.join(app({'PATH_INFO':path, 'REQUEST_METHOD':method, 'HTTP_HOST':app.host,
        'wsgi.url_scheme':'https', **options}, lambda status, headers: responses.append((status, dict(headers)))))
    status, headers = responses[0]
    return status, headers, payload

for asset in ('/beta.js','/beta.css','/inter-variable.woff2','/brand-logo.svg'):
    status, headers, payload = exchange(app,asset)
    assert status == '200 OK' and payload == app.assets[asset][1]
    assert headers['Cache-Control'] == 'private, no-cache'
    tag = headers['ETag']
    for candidate in (tag,tag[2:],f'"versao-anterior", {tag}','*'):
        for method in ('GET','HEAD'):
            status, reused, payload = exchange(app,asset,method,HTTP_IF_NONE_MATCH=candidate)
            assert status == '304 Not Modified' and payload == b''
            assert reused['ETag'] == tag and reused['Cache-Control'] == headers['Cache-Control']
            assert 'Content-Length' not in reused and reused['X-Robots-Tag'] == 'noindex, nofollow'
    assert exchange(app,asset,HTTP_IF_NONE_MATCH='"versao-anterior"')[0] == '200 OK'
    assert exchange(app,asset,'POST',HTTP_IF_NONE_MATCH=tag)[0] == '405 Method Not Allowed'
    assert exchange(app,asset,HTTP_HOST='outro.example',HTTP_IF_NONE_MATCH=tag)[0] == '403 Forbidden'

old_js_tag = exchange(app,'/beta.js')[1]['ETag']
original_read = Path.read_bytes
def replaced_js(file):
    original = original_read(file)
    return original + b'\n// Novo pacote ficticio.\n' if file.name == 'beta.js' else original
with patch.object(Path,'read_bytes',replaced_js):
    newer = BetaPages(PrivateAPI(identity=None),app.host)
status, headers, updated = exchange(newer,'/beta.js',HTTP_IF_NONE_MATCH=old_js_tag)
assert status == '200 OK' and updated != app.assets['/beta.js'][1] and headers['ETag'] != old_js_tag
for path in ('/','/tutorial',f'/tutorial-importacao-{app.api.release_version}.pdf','/modelo-importacao-terakron.xlsx','/api/beta/session'):
    status, headers, _ = exchange(app,path,HTTP_IF_NONE_MATCH='*')
    assert status in ('200 OK','401 Unauthorized') and 'ETag' not in headers and headers['Cache-Control'] == 'no-store'
print("OK: revalidação dos arquivos estáticos, troca de versão e páginas e API fora do cache.")

_, plain_headers, css = exchange(app,'/beta.css')
status, compressed_headers, compressed = exchange(app,'/beta.css',HTTP_ACCEPT_ENCODING='br, gzip; q=0.8')
assert status=='200 OK' and compressed_headers['Content-Encoding']=='gzip'
assert decompress(compressed)==css and len(compressed)<len(css)//2
assert plain_headers['Vary']==compressed_headers['Vary']=='Accept-Encoding'
assert plain_headers['ETag']!=compressed_headers['ETag']
assert int(compressed_headers['Content-Length'])==len(compressed)
assert exchange(app,'/beta.css','HEAD',HTTP_ACCEPT_ENCODING='gzip')==('200 OK',compressed_headers,b'')
for encoding in ('identity','br','gzip;q=0, *;q=1','xgzip','gzip;q=1.5'):
    assert exchange(app,'/beta.css',HTTP_ACCEPT_ENCODING=encoding)==('200 OK',plain_headers,css)
assert exchange(app,'/beta.css',HTTP_ACCEPT_ENCODING='*;q=0.2')[2]==compressed
status, cached, body = exchange(app,'/beta.css',HTTP_ACCEPT_ENCODING='gzip',
    HTTP_IF_NONE_MATCH=compressed_headers['ETag'])
assert status=='304 Not Modified' and cached['Vary']=='Accept-Encoding' and body==b''
assert exchange(app,'/beta.css',HTTP_ACCEPT_ENCODING='gzip',HTTP_IF_NONE_MATCH=plain_headers['ETag'])[0]=='200 OK'
assert exchange(app,'/beta.css',HTTP_IF_NONE_MATCH=compressed_headers['ETag'])[0]=='200 OK'
assert 'Content-Encoding' not in exchange(app,'/',HTTP_ACCEPT_ENCODING='gzip')[1]
print(f"OK: CSS de {len(css)} para {len(compressed)} bytes, verificação de variantes e bytes originais preservados.")
