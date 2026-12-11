"""Eight actual additions: fictitious SQLCipher/HTTP regression only."""
import sys,os,json,base64,time
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from io import BytesIO
from datetime import date
candidate=Path(__file__).resolve().parent
sys.path[:0]=[str(candidate/'runtime'),str(candidate),str(candidate.parents[2]/'tmp/p32-persistencia-20261102/vendor')]
from ofx_import import OFXImport
from wealth_history import WealthHistory
import serve_beta_guests as service
from beta_identity import BetaIdentity
from beta_invites import BetaInvites
from beta_registration import BetaRegistration

def ofx(rows,*,currency='BRL',account='123',xml=False):
    def field(k,v):return f'<{k}>{v}'+(f'</{k}>' if xml else '')
    tx=''.join('<STMTTRN>'+''.join(field(k,v) for k,v in row.items())+'</STMTTRN>' for row in rows)
    return (('<?xml version="1.0" encoding="UTF-8"?>' if xml else 'OFXHEADER:100\nCHARSET:1252\n\n')+'<OFX><STMTRS>'+field('CURDEF',currency)+'<BANKACCTFROM>'+field('BANKID','001')+field('ACCTID',account)+'</BANKACCTFROM><BANKTRANLIST>'+tx+'</BANKTRANLIST></STMTRS></OFX>').encode()
transactions=[dict(TRNTYPE='DEBIT',DTPOSTED='20260205120000[-3:BRT]',TRNAMT='-12.34',FITID='tx-1',NAME='Energia &amp; serviços'),dict(TRNTYPE='CREDIT',DTPOSTED='20260206',TRNAMT='20.00',FITID='tx-2',MEMO='Crédito de teste')]
for xml in (False,True):
    parsed=OFXImport.read(ofx(transactions,xml=xml));assert parsed[0][1]['data']=='2026-02-05' and parsed[0][1]['valor']=='12.34';assert parsed[1][1]['tipo']=='receita'
for bad in [ofx(transactions,currency='USD'),ofx(transactions).replace(b'<OFX>',b'<!DOCTYPE OFX><OFX>'),ofx(transactions).replace(b'</STMTTRN>',b'',1)]:
    try:OFXImport.read(bad)
    except ValueError:pass
    else:raise AssertionError('OFX inseguro/incompleto aceito')
assert OFXImport.read(ofx(transactions))[0][1]['id_externo']!=OFXImport.read(ofx(transactions,account='456'))[0][1]['id_externo']
print('APROVADO: leitura OFX1/2, sinal, data, descrição, moeda, estrutura, origem e limites.')

with TemporaryDirectory() as folder:
    root=Path(folder).resolve();state=root/'state';state.mkdir()
    (root/'beta-convidados.keys').write_bytes(token_bytes(64))
    os.environ.update(STATE_DIRECTORY=str(state),CREDENTIALS_DIRECTORY=str(root),TERAKRON_TEMPORARY_OWNER_EMAIL='first@example.invalid')
    service.STATE_ROOT=state;app=service.create_app()
    _,store,key,_=service.startup();identity=BetaIdentity(store,state/'identity.sqlite3',lambda:key);invites=BetaInvites(identity)
    def req(path,expected=200,data=None,cookie='',query=''):
        body=json.dumps(data).encode() if data is not None else b''
        env=dict(HTTP_HOST='terakron.com.br',HTTP_ORIGIN='https://terakron.com.br',HTTP_COOKIE=cookie,PATH_INFO=path,REQUEST_METHOD='POST' if data is not None else 'GET',CONTENT_LENGTH=str(len(body)),CONTENT_TYPE='application/json',QUERY_STRING=query)
        env.update({'wsgi.url_scheme':'https','wsgi.input':BytesIO(body)})
        response=[];raw=b''.join(app(env,lambda status,headers:response.append((int(status[:3]),dict(headers)))))
        assert response[0][0]==expected,(path,response[0],raw)
        return json.loads(raw) if raw[:1] in (b'{',b'[') else raw,response[0][1]
    users=[]
    for email in ('first@example.invalid','second@example.invalid'):
        credentials=dict(email=email,password='SeguraQA123!')
        app.api.registration.register(**credentials,accepted_notice=BetaRegistration.NOTICE_VERSION,invite=invites.issue(email))
        result,headers=req('/api/beta/login',data=credentials);users.append(('/api/workspaces/'+result['workspace'],headers['Set-Cookie'].split(';')[0]))
    own,cookie=users[0];other,other_cookie=users[1]
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event
    entered, release, second_started = Event(), Event(), Event()
    finance = app.api.writes.finance
    def hold_read():
        with finance.connection(cookie.split('=',1)[1], own.rsplit('/',1)[1]):
            entered.set()
            assert release.wait(8)
    def independent_read():
        started = time.perf_counter()
        second_started.set()
        req(other+'/wealth-history',cookie=other_cookie,query='month=2026-03')
        return time.perf_counter()-started
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(hold_read)
        try:
            assert entered.wait(5)
            second=pool.submit(independent_read)
            assert second_started.wait(5)
            try:
                second.result(timeout=0.35)
            except TimeoutError:
                print('Leitura do segundo ambiente aguardou mais de 350 ms enquanto a primeira mantinha a transação.')
            else:
                raise AssertionError('Não reproduziu a contenção.')
        finally:
            release.set()
        first.result(timeout=5)
        print(f'Leitura concluída em {second.result(timeout=5)*1000:.0f} ms após liberar a primeira; fixture fictícia, sem medição de produção.')
