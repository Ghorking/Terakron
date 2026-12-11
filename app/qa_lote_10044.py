"""Eight actual additions: fictitious SQLCipher/HTTP regression only."""
import sys,os,json,base64,time
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from io import BytesIO
from datetime import date
from unittest.mock import patch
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
    def write(route,key,**data):return req(own+'/'+route,201 if route in ('accounts','movements','planned','cards') else 200,dict(request_key=key,**data),cookie)[0]
    bank=write('accounts','ofx-bank-first',name='Banco QA',amount='1000',initial_day='2026-01-01',account_type='unclassified')['id']
    destination=write('accounts','ofx-bank-second',name='Reserva QA',amount='200',initial_day='2026-01-01',account_type='unclassified')['id']
    content=base64.b64encode(ofx(transactions)).decode()
    payload=dict(filename='extrato.ofx',content=content,source='arquivo-original',default_account_id=bank)
    before=req(own+'/accounts',cookie=cookie)[0]
    quote=req(own+'/imports/preview',data=payload,cookie=cookie)[0]
    assert all(not r['errors'] for r in quote['rows']),quote
    assert req(own+'/accounts',cookie=cookie)[0]==before
    req(own+'/imports/preview',401,payload,other_cookie)
    command=dict(preview_id=quote['preview_id'],lines=[2,3],allow_duplicates=False)
    saved=req(own+'/imports/commit',201,command,cookie)[0]
    assert req(own+'/imports/commit',201,command,cookie)[0]==saved
    changed=dict(payload,filename='renomeado.ofx',source='outra-origem',corrections=[dict(line=2,values={'id_externo':'tentativa-outro-id'})])
    repeat=req(own+'/imports/preview',data=changed,cookie=cookie)[0]
    assert repeat['source']==quote['source'] and all(r['errors'] for r in repeat['rows']),repeat
    assert req(own+'/accounts',cookie=cookie)[0][0]['cents']==100766
    bad=ofx([dict(transactions[0],DTPOSTED='20260231',FITID='tx-bad')])
    bad_payload=dict(payload,content=base64.b64encode(bad).decode())
    bad_quote=req(own+'/imports/preview',data=bad_payload,cookie=cookie)[0];assert bad_quote['rows'][0]['errors']
    fixed=req(own+'/imports/preview',data=dict(bad_payload,corrections=[dict(line=2,values={'data':'07/02/2026','descricao':'Descrição corrigida'})]),cookie=cookie)[0]
    assert not fixed['rows'][0]['errors'],fixed
    req(own+'/imports/commit',201,dict(preview_id=fixed['preview_id'],lines=[2],allow_duplicates=False),cookie)
    print('APROVADO: OFX na prévia/correção/commit existente; sem gravação na prévia, reenvio único e FITID estável após renomear/corrigir ID.')

    # Same account/currency but two records without FITID remain reviewable, never silently discarded.
    noid=ofx([dict(TRNTYPE='DEBIT',DTPOSTED='20260208',TRNAMT='-1.00',NAME='Sem FITID')]*2)
    noid_quote=req(own+'/imports/preview',data=dict(payload,content=base64.b64encode(noid).decode()),cookie=cookie)[0]
    assert noid_quote['rows'][1]['duplicates']
    req(own+'/imports/commit',400,dict(preview_id=noid_quote['preview_id'],lines=[2,3],allow_duplicates=False),cookie)
    print('APROVADO: OFX sem FITID exige decisão sobre possível repetição; lote não é confirmado silenciosamente.')
    transfer=write('movements','wealth-transfer',account_id=bank,destination_id=destination,kind='transfer',description='Transferência QA',amount='30',day='2026-03-01')
    write('planned','wealth-planned',account_id=bank,kind='expense',description='Previsão não patrimonial',amount='10',expected_day='2026-03-10')
    wealth=req(own+'/wealth-history',cookie=cookie,query='month=2026-03')[0]
    amounts={r['month']:r['cents'] for r in wealth['rows']}
    assert amounts['2026-01']==120000 and amounts['2026-02']==119532 and amounts['2026-03']==119532,wealth
    bank_series=req(own+'/wealth-history',cookie=cookie,query=f'month=2026-03&account_id={bank}')[0]
    assert bank_series['rows'][-1]['cents']==96532
    req(own+'/wealth-history',401,cookie=other_cookie,query='month=2026-03')
    for query in ('month=2026-03&month=2026-04','month=9999-12','month=2026-03&account_id=99999'):
        req(own+'/wealth-history',400,cookie=cookie,query=query)
    assert req(other+'/wealth-history',cookie=other_cookie,query='month=2026-03')[0]['rows'][-1]['cents'] is None
    print('APROVADO: evolução consolidada/por conta, transferências neutralizadas, previsão excluída, cobertura desconhecida e isolamento.')

    card_data=dict(name='Cartão QA',limit='1000',initial_balance='0',opening_due='',initial_day='2026-01-01',payment_account_id=bank,closing_day=10,due_day=20,closing_policy='next')
    card_quote=write('card-preview','new-cycle-preview',**card_data)
    card=write('cards','new-cycle-commit',**card_data,expected_signature=card_quote['signature'])['card_id']
    for day,month in [('2026-11-09','2026-11'),('2026-11-10','2026-12'),('2026-11-11','2026-12'),('2026-12-31','2027-01')]:
        result=req(own+f'/card-cycle/{card}',cookie=cookie,query='day='+day)[0];assert result['month']==month,result
    req(own+f'/card-cycle/{card}',401,cookie=other_cookie,query='day=2026-11-09')
    incoming=ofx([dict(TRNTYPE='XFER',DTPOSTED='20260302',TRNAMT='5.00',FITID='received-transfer',NAME='Transferência recebida')])
    incoming_payload=dict(payload,content=base64.b64encode(incoming).decode())
    blocked=req(own+'/imports/preview',data=incoming_payload,cookie=cookie)[0]
    assert blocked['rows'][0]['errors'] and 'transferência recebida' in blocked['rows'][0]['errors'][0].lower()
    reviewed=req(own+'/imports/preview',data=dict(incoming_payload,corrections=[dict(line=2,values={'conta':'Reserva QA','conta_destino':'Banco QA'})]),cookie=cookie)[0]
    assert not reviewed['rows'][0]['errors'],reviewed
    req(own+'/imports/commit',201,dict(preview_id=reviewed['preview_id'],lines=[2],allow_duplicates=False),cookie)
    assert req(own+'/wealth-history',cookie=cookie,query='month=2026-03')[0]['rows'][-1]['cents']==119532
    write('planned','wealth-next-month',account_id=bank,kind='income',description='Receita prevista QA',
          amount='50',expected_day='2026-04-05')
    write('planned','wealth-next-transfer',account_id=bank,destination_id=destination,kind='transfer',
          description='Transferência prevista QA',amount='20',expected_day='2026-04-06')
    card_purchase=dict(card_id=card,description='Compra prevista QA',purchased='2026-03-08',
                       amount='25',installments=1,realize=False)
    purchase_quote=write('card-purchase-preview','wealth-card-preview',**card_purchase)
    req(own+'/card-purchases',201,dict(card_purchase,request_key='wealth-card-commit',
        expected_signature=purchase_quote['signature']),cookie)
    with patch('beta_runtime.today_in_sao_paulo', return_value=date(2026,3,9)), \
         patch('card_payments.today_in_sao_paulo', return_value=date(2026,3,9)):
        def compare(account=''):
            result=req(own+'/wealth-history',cookie=cookie,query=f'month=2026-02&account_id={account}')[0]
            assert result['rows'][-1]['month']=='2026-02'
            assert result['comparison']['as_of']=='2026-03-09'
            return result['comparison']['rows']
        combined=compare()
        checking=compare(bank)
        savings=compare(destination)
        assert combined[1]['realized']==119532
        assert [row['planned'] for row in combined]==[None,-3500,5000], combined
        assert [row['projected'] for row in combined]==[None,116032,121032], combined
        assert [row['planned'] for row in checking]==[None,-3500,3000], checking
        assert [row['planned'] for row in savings]==[None,0,2000], savings
        empty=req(other+'/wealth-history',cookie=other_cookie,query='month=2026-02')[0]
        assert all(row['projected'] is None for row in empty['comparison']['rows'])
    print('APROVADO: projeção mensal combina previsão bancária, transferência e compra no cartão sem duplicar a fatura.')
    print('APROVADO: transferência OFX recebida exige origem/destino, confirma duas pontas e não infla o patrimônio.')
    for endpoint in ('issue','redeem','revoke'):
        req('/api/beta/temporary-owner-'+endpoint,404,{'password':'SeguraQA123!'} if endpoint=='issue' else {'token':'a'*43} if endpoint=='redeem' else {},cookie)
    assert b'temporary-owner-form' not in req('/')[0]
    version=(candidate/'VERSAO').read_text(encoding='utf-8').strip()
    assert f'/tutorial-importacao-{version}.pdf' in app.assets
    print('APROVADO: fatura usa calendário canônico; rotas e formulário de link retirados mesmo com variável de ambiente antiga.')
print('APROVADO: mudanças 1.0044 em dados exclusivamente fictícios.')
