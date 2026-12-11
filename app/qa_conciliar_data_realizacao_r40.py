"""1.0088 r40: conciliação em lote na data de realização (somente base fictícia)."""
import sys,os,json
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from io import BytesIO
candidate=Path(__file__).resolve().parent
sys.path[:0]=[str(candidate/'runtime'),str(candidate),str(candidate.parents[2]/'tmp/p32-persistencia-20261102/vendor')]
import serve_beta_guests as service
from beta_identity import BetaIdentity
from beta_invites import BetaInvites
from beta_registration import BetaRegistration
from bulk_conference import conference_day

assert conference_day('2026-01-05','2026-01-16')=='2026-01-16'
assert conference_day('2026-01-20','2026-01-16')=='2026-01-20'
assert conference_day(None,'2026-01-16')=='2026-01-16'
assert conference_day('2026-01-05','2026-01-16','2026-01-18')=='2026-01-18'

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
    def write(route,key,**data):key='qa-r40-conciliar-'+key;return req(own+'/'+route,201 if route in ('accounts','movements','planned','cards','ledger-bulk-conference') else 200,dict(request_key=key,**data),cookie)[0]
    bank=write('accounts','ofx-bank-first',name='Banco QA',amount='1000',initial_day='2026-01-01',account_type='unclassified')['id']
    destination=write('accounts','ofx-bank-second',name='Reserva QA',amount='200',initial_day='2026-01-01',account_type='unclassified')['id']

    from beta_writes import BoundAccounts
    def entry(identity):
        with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):
            return BoundAccounts(db,context.user_id,'qa').entry_lifecycle.get(identity)
    def total():return req(own+'/statement/2026-02',cookie=cookie)[0]['summary']['final']
    def raw_entry(identity):
        with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):
            return db.execute('SELECT deleted,state,reconciled_day FROM lifecycle_entries WHERE id=?',(identity,)).fetchone()
    def realize(key,description,expected,realized):
        plan=write('planned',key,account_id=bank,kind='expense',description=description,amount='10',expected_day=expected)
        payload=dict(items=[dict(entry_id=plan['id'],revision=plan['revision'])],target='realized',reason='',confirm_reconciled=False,day=realized)
        quote=write('ledger-bulk-state-preview',key+'-q',**payload);assert quote['can_commit'],quote
        req(own+'/ledger-bulk-state',201,dict(request_key='qa-r40-conciliar-'+key+'-c',expected_signature=quote['signature'],**payload),cookie)
        value=entry(plan['id']);assert value['realized_day']==realized,value
        return plan['id']
    ref=lambda i:dict(id=i,revision=entry(i)['revision'])
    def conciliate(key,ids,day,expected=201):
        return req(own+'/ledger-bulk-conference',expected,dict(request_key='qa-r40-conciliar-'+key,items=[ref(i) for i in ids],reconciled=True,day=day),cookie)[0]
    irrf=realize('irrf','IRRF XP nota 126992526','2026-01-05','2026-01-16')
    early=realize('cedo','Conta de luz paga antes','2026-01-20','2026-01-12')
    saved=conciliate('lote-padrao',[irrf,early],'')
    assert raw_entry(irrf)[1:]==(3,'2026-01-16') and raw_entry(early)[1:]==(3,'2026-01-20'),(raw_entry(irrf),raw_entry(early))
    assert saved['days']=={str(irrf):'2026-01-16',str(early):'2026-01-20'},saved
    print('APROVADO: IRRF XP previsto 05/01/2026 e realizado 16/01/2026 concilia em 16/01/2026 sem data; antecipado fica na prevista.')
    a=realize('misto-a','Mensalidade QA','2026-01-03','2026-01-10')
    b=realize('misto-b','Farmácia QA','2026-01-04','2026-01-25')
    c=realize('misto-c','Padaria QA','2026-01-02','2026-01-08')
    refused=conciliate('lote-misto-recusado',[a,b,c],'2026-01-15',400)
    assert '“Farmácia QA”' in refused['error'] and '25/01/2026' in refused['error'] and 'Mensalidade' not in refused['error'],refused
    assert all(raw_entry(i)[1]==2 for i in (a,b,c)),'nada gravado'
    conciliate('lote-misto-a-c',[a,c],'2026-01-15');conciliate('lote-misto-b',[b],'')
    assert [raw_entry(i)[2] for i in (a,b,c)]==['2026-01-15','2026-01-25','2026-01-15']
    print('APROVADO: lote misto com data alternativa; recusa lista só o problema e nada é gravado.')
    d=realize('futuro-d','Aluguel QA','2026-01-06','2026-01-07');e=realize('futuro-e','Internet QA','2026-01-06','2026-01-07')
    refused=conciliate('lote-futuro',[d,e],'2099-01-01',400)
    assert refused['error'].startswith('2 lançamentos precisam de ajuste') and '“Aluguel QA”' in refused['error'] and '“Internet QA”' in refused['error'] and '01/01/2099' in refused['error'],refused
    assert raw_entry(d)[1]==2 and raw_entry(e)[1]==2
    print('APROVADO: data futura recusada, listando todos os lançamentos com problema.')