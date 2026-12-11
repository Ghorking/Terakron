"""1.0088 r41: classes de ativos pela B3 e Novo ativo com posição inicial (somente base fictícia)."""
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
    created=write('accounts','corretora',name='Corretora Fictícia',amount='0',initial_day='2026-01-01',account_type='investment')['id']
    def asset(key,name,kind,ticker):
        return req(own+'/asset-add',201,dict(request_key='qa-r41-'+key,name=name,asset_class=kind,ticker=ticker),cookie)[0]['asset_id']
    ids={t:asset(t.lower(),t,k,t) for t,k in (('VGIP11','Fundo'),('KNCA11','Fundo'),('AAPL34','Ação'),('PETR4','Ação'))}
    # Novo ativo + posição inicial zero, como faz o pop-up.
    pos=req(own+'/position-add',201,dict(request_key='qa-r41-pos-zero',account=str(created),asset=str(ids['PETR4']),day='2026-01-05',quantity='0'),cookie)[0]
    preview=req(own+'/asset-reclassify',201,dict(request_key='qa-r41-prev',confirm=''),cookie)[0]
    got={r['ticker']:r['suggested'] for r in preview['suggestions']}
    assert got=={'VGIP11':'FII','KNCA11':'FIAGRO','AAPL34':'BDR'},preview
    kinds=lambda:{a['name']:a['kind'] for a in req(own+'/investments',cookie=cookie)[0]['assets']}
    assert kinds()['VGIP11']=='Fundo'
    saved=req(own+'/asset-reclassify',201,dict(request_key='qa-r41-apply',confirm='sim'),cookie)[0]
    assert saved['changed']==3 and kinds()=={'VGIP11':'FII','KNCA11':'FIAGRO','AAPL34':'BDR','PETR4':'Ação'},kinds()
    assert any(p['asset']==ids['PETR4'] and float(p['quantity'])==0 for p in req(own+'/investments',cookie=cookie)[0]['positions'])
    print('APROVADO: prévia e correção das classes pela B3 (FII, FIAGRO, BDR); ação preservada; posição inicial zero registrada.')
    rev=next(a for a in req(own+'/investments',cookie=cookie)[0]['assets'] if a['name']=='PETR4')['revision']
    req(own+'/asset-edit',200,dict(request_key='qa-r43-edit-class',asset=str(ids['PETR4']),name='PETR4',revision=str(rev),asset_class='ETF'),cookie)
    assert kinds()['PETR4']=='ETF',kinds()
    print('APROVADO: r43 — Editar ativo altera também a classe.')
    # r45: juntar cadastro duplicado do VGIP11 sem perder posição nem cotação.
    dup=req(own+'/asset-add',201,dict(request_key='qa-r45-duplicado',name='VGIP11 duplicado',asset_class='FII'),cookie)[0]['asset_id']
    req(own+'/position-add',201,dict(request_key='qa-r45-posicao',account=str(created),asset=str(dup),day='2026-01-10',quantity='15',average_price='80'),cookie)
    for key,a,d,p in (('q1',dup,'2026-02-01','81'),('q2',ids['VGIP11'],'2026-02-01','81'),('q3',dup,'2026-02-02','82')):
        req(own+'/quote-add',201,dict(request_key='qa-r45-quote-'+key,asset=str(a),day=d,price=p,source='Manual'),cookie)
    prev=req(own+'/asset-merge',201,dict(request_key='qa-r45-previa',source=str(dup),target=str(ids['VGIP11']),confirm=''),cookie)[0]
    assert prev['total']>=3 and not prev['confirmed'],prev
    assert any(p['asset']==dup for p in req(own+'/investments',cookie=cookie)[0]['positions']),'prévia não pode gravar'
    done=req(own+'/asset-merge',201,dict(request_key='qa-r45-juntar',source=str(dup),target=str(ids['VGIP11']),confirm='sim'),cookie)[0]
    data=req(own+'/investments',cookie=cookie)[0]
    assert any(p['asset']==ids['VGIP11'] and float(p['quantity'])==15 for p in data['positions']),data['positions']
    assert not any(p['asset']==dup for p in data['positions'])
    gone=next(a for a in data['assets'] if a['id']==dup); assert not gone['active'] and 'juntado em VGIP11' in gone['name'],gone
    assert prev['before']['source']['positions']==1 and prev['after']['positions']>=1 and prev['before']['source']['quotes']==2,prev
    assert data['asset_merges'][0]['id']==done['merge_id'],data['asset_merges']
    req(own+'/asset-merge-undo',201,dict(request_key='qa-r47-desfazer-juncao',merge=str(done['merge_id'])),cookie)
    back=req(own+'/investments',cookie=cookie)[0]
    assert any(p['asset']==dup and float(p['quantity'])==15 for p in back['positions']),'posição volta ao duplicado'
    again=next(a for a in back['assets'] if a['id']==dup); assert again['active'] and again['name']=='VGIP11 duplicado',again
    assert sum(1 for q in back['quotes'] if q['asset']==dup)==2,[q for q in back['quotes'] if q['asset']==dup]
    req(own+'/asset-not-duplicate',201,dict(request_key='qa-r47-nao-sao-iguais',source=str(dup),target=str(ids['VGIP11'])),cookie)
    assert sorted([dup,ids['VGIP11']]) in req(own+'/investments',cookie=cookie)[0]['asset_not_duplicates']
    print('APROVADO: r47 — prévia com antes/depois, histórico, desfazer a junção e marcar Não são o mesmo.')
    done=req(own+'/asset-merge',201,dict(request_key='qa-r47-juntar-novamente',source=str(dup),target=str(ids['VGIP11']),confirm='sim'),cookie)[0]
    # Conflito: mesma conta e data nos dois cadastros não é descartado.
    dup2=req(own+'/asset-add',201,dict(request_key='qa-r45-duplicado2',name='VGIP11 outro',asset_class='FII'),cookie)[0]['asset_id']
    req(own+'/position-add',201,dict(request_key='qa-r45-posicao2',account=str(created),asset=str(dup2),day='2026-01-10',quantity='3'),cookie)
    body=req(own+'/asset-merge',400,dict(request_key='qa-r45-conflict',source=str(dup2),target=str(ids['VGIP11']),confirm='sim'),cookie)
    assert any(p['asset']==dup2 for p in req(own+'/investments',cookie=cookie)[0]['positions'])
    print('APROVADO: r45 — Juntar ativos move posição e cotações, inativa o duplicado e recusa conflito sem perder dados.')
    # r46: excluir uma operação (provento) apaga o provento e o crédito vinculado no Extrato.
    pay=dict(payout_type='dividend',asset=str(ids['AAPL34']),day='2026-02-10',cash_account=str(created),settlement_day='2026-02-12',proceeds='12.34',receipt='')
    prev=req(own+'/investment-payout-preview',200,pay,cookie)[0]
    saved=req(own+'/investment-payout',201,dict(pay,cash_choice='create',settlement_revision=prev['revision'],request_key='qa-r46-provento-gravar'),cookie)[0]
    entry=str(saved['entry_id'])
    plan=req(own+'/investment-operation-change-preview',200,dict(entry_id=entry,action='delete'),cookie)[0]
    assert plan['cash']['effect']=='delete',plan
    req(own+'/investment-operation-change',201,dict(entry_id=entry,action='delete',revision=plan['revision'],reason='',confirm_reconciled=False,request_key='qa-r46-excluir-gravar'),cookie)
    with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):
        assert not db.execute('SELECT 1 FROM investment_payouts WHERE entry_id=?',(int(entry),)).fetchone()
        assert db.execute('SELECT deleted FROM lifecycle_entries WHERE id=?',(int(entry),)).fetchone()[0]
    print('APROVADO: r46 — Excluir operação apaga o provento e o crédito vinculado do Extrato.')
    # r47: editar a posição informada (data, quantidade, preço médio) e removê-la.
    req(own+'/position-edit',200,dict(request_key='qa-r47-editar-posicao',account=str(created),asset=str(ids['PETR4']),original_day='2026-01-05',day='2026-01-06',quantity='7',average_price='30'),cookie)
    pos=[p for p in req(own+'/investments',cookie=cookie)[0]['positions'] if p['asset']==ids['PETR4']]
    assert any(p['day']=='2026-01-06' and float(p['quantity'])==7 for p in pos),pos
    req(own+'/position-edit',200,dict(request_key='qa-r47-remover-posicao',account=str(created),asset=str(ids['PETR4']),original_day='2026-01-06',day='2026-01-06',quantity='7',remove='sim'),cookie)
    assert not [p for p in req(own+'/investments',cookie=cookie)[0]['positions'] if p['asset']==ids['PETR4']]
    print('APROVADO: r47 — posição informada editada (data, quantidade, preço médio) e removida.')
