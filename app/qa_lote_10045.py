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
from beta_access_http import BetaAccessApp
from finance_validation import FinanceValidationError
from file_imports import ImportFiles
from openpyxl import Workbook
from entry_lifecycle import EntryLifecycle

for field,value in (('expected_day','2026-02-30'),('realized_day','2099-01-01'),('reconciled_day','')):
    try:
        EntryLifecycle.day(value,'a data',required=True,past=True,field=field)
    except FinanceValidationError as error:
        assert error.field==field,error.response()
    else:
        raise AssertionError('Data de teste deveria ser recusada')
for markers, message in ((b'', 'formato antigo'), 
        ('EncryptionInfo\0EncryptedPackage\0'.encode('utf-16le'), 'protegido por senha')):
    fake_excel=bytes.fromhex('D0CF11E0A1B11AE1')+markers
    try:
        ImportFiles.read('fatura.xlsx',base64.b64encode(fake_excel).decode())
    except FinanceValidationError as error:
        assert error.code=='204' and message in str(error)
    else:
        raise AssertionError('Planilha de teste deveria ser recusada')

for spacing in ([],[None]):
    xp=Workbook()
    xp.active.title='Extrato'
    xp.active.append(['Metadados de teste'])
    for _ in range(12):
        xp.active.append([])
    xp.active.append([None,'Movimentação','Liquidação','Lançamento',*spacing,'Valor (R$)','Saldo (R$)'])
    xp.active.append([None,date(2026,2,3),date(2026,2,5),'Despesa de teste',*spacing,-14.25,70.0])
    xp.active.append([None,'Subtotal',None,None,*spacing,None,None])
    xp.active.append([None,date(2026,2,4),date(2026,2,6),'Valor a revisar',*spacing,None,70.0])
    xp_buffer=BytesIO()
    xp.save(xp_buffer)
    _, xp_records=ImportFiles.read('extrato-xp.xlsx',base64.b64encode(xp_buffer.getvalue()).decode())
    assert [line for line,_ in xp_records]==[15,17],xp_records
    assert xp_records[0][1]['data'].date()==date(2026,2,5)
    assert xp_records[0][1]['tipo']=='despesa' and xp_records[0][1]['valor']=='14.25'
    assert xp_records[1][1]['valor']==''

bank_rows=[('Data','Histórico','Débito','Crédito','Saldo'),('05/02/2026','Compra',-12.34,0,700),
           ('06/02/2026','Crédito',None,5.50,705.50)]
bank_csv='Data,Histórico,Débito,Crédito,Saldo\n05/02/2026,Compra,"-12,34","0,00",700\n06/02/2026,Crédito,,"5,50",705.50\n'
bank_book=Workbook()
bank_book.active.title='Extrato bancário'
for bank_row in bank_rows:
    bank_book.active.append(bank_row)
bank_buffer=BytesIO()
bank_book.save(bank_buffer)
for bank_filename, bank_raw in (('banco.csv',bank_csv.encode('cp1252')),('banco.xlsx',bank_buffer.getvalue())):
    _, rows=ImportFiles.read(bank_filename,base64.b64encode(bank_raw).decode())
    assert [(row['tipo'],row['valor'],row['registro']) for _,row in rows]==[
        ('despesa','12.34','realizado'),('receita','5.50','realizado')]
for header, data, profile in (
        (('date','title','amount'), ('2026-02-05','Teste fatura',12.345), 'invoice'),
        (('Data','Valor','Identificador','Descrição'), ('2026-02-05',-12.345,'qa','Teste extrato'), 'statement')):
    workbook=Workbook()
    workbook.active.title='Exportação'
    workbook.active.append(header)
    workbook.active.append(data)
    buffer=BytesIO()
    workbook.save(buffer)
    _, rows=ImportFiles.read('exportacao.xlsx',base64.b64encode(buffer.getvalue()).decode())
    assert rows[0][1]['_signed_profile']==profile and rows[0][1]['valor']=='12.35',rows

try:
    ImportFiles.read('extrato.csv',base64.b64encode(b'data;data;historico\n').decode())
except FinanceValidationError as error:
    assert error.code=='204' and all(part in str(error) for part in ('tipo, valor','repetidas','não reconhecidas'))
else:
    raise AssertionError('Cabeçalho de teste deveria ser recusado')

for size, body, code in [('0', b'', '304'), ('5000', b'', '302'),
                         ('7', b'{}', '304'), ('1', b'{', '304'),
                         ('13', b'{"extra":"a"}', '304')]:
    try:
        BetaAccessApp._body({'CONTENT_LENGTH': size, 'wsgi.input': BytesIO(body)}, set())
    except FinanceValidationError as error:
        assert error.code == code, error.response()
    else:
        raise AssertionError('Requisição de teste deveria ser recusada')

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
assert 'Banco do Brasil' in OFXImport.read(ofx(transactions))[0][1]['_sheet_notices'][0]
assert 'não identificado' in OFXImport.read(ofx(transactions).replace(b'<BANKID>001',b'<BANKID>999'))[0][1]['_sheet_notices'][0]
for bank_code,bank_name in [('001','Banco do Brasil'),('033','Santander'),('104','Caixa'),('208','BTG Pactual'),
                            ('260','Nubank'),('336','C6 Bank'),('341','Itaú')]:
    sample=ofx(transactions).replace(b'<BANKID>001',b'<BANKID>'+bank_code.encode())
    assert bank_name in OFXImport.read(sample)[0][1]['_sheet_notices'][0]
card_ofx=ofx(transactions).replace(b'STMTRS',b'CCSTMTRS').replace(b'BANKACCTFROM',b'CCACCTFROM')
ofx_card_rows=OFXImport.read(card_ofx)
assert ofx_card_rows[0][1]['_signed_profile']=='invoice' and not ofx_card_rows[0][1].get('_invoice_non_purchase')
assert ofx_card_rows[1][1]['_invoice_non_purchase']
print('APROVADO: leitura OFX1/2, sinal, data, descrição, moeda, estrutura, origem e limites.')

with TemporaryDirectory() as folder:
    root=Path(folder).resolve();state=root/'state';state.mkdir()
    (root/'beta-convidados.keys').write_bytes(token_bytes(64))
    os.environ.update(STATE_DIRECTORY=str(state),CREDENTIALS_DIRECTORY=str(root),TERAKRON_TEMPORARY_OWNER_EMAIL='first@example.invalid')
    service.STATE_ROOT=state;app=service.create_app()
    _,store,identity_key,_=service.startup();identity=BetaIdentity(store,state/'identity.sqlite3',lambda:identity_key);invites=BetaInvites(identity)
    from contextlib import closing
    from encrypted_backups import EncryptedBackups
    original, snapshot, restored = (root/name for name in ('original.db','snapshot.db','restored.db'))
    finance_key = token_bytes(32)
    with closing(store.connect(original,finance_key)) as db:
        db.execute('CREATE TABLE closure_test (memo TEXT)')
        db.execute("INSERT INTO closure_test VALUES ('lançamento de teste')")
        db.commit()
    copies = EncryptedBackups(store)
    copies.copy(original,finance_key,snapshot,finance_key)
    with closing(store.connect(original,finance_key)) as db:
        db.execute('DELETE FROM closure_test')
        db.commit()
    copies.copy(snapshot,finance_key,restored,finance_key)
    with closing(store.connect(restored,finance_key,readonly=True)) as db:
        assert db.execute('SELECT count(*) FROM closure_test').fetchone()[0] == 1
    print('CONFIRMADO: uma cópia anterior ao apagamento ainda restaura o dado se a chave histórica permanecer disponível.')
    from key_envelopes import KeyEnvelopes, KeyUnavailable, RetiredWorkspaceKeys
    from uuid import uuid4
    closed_workspace, other_workspace = str(uuid4()), str(uuid4())
    registry = root/'retired-workspaces'
    registry.touch()
    vault = KeyEnvelopes({'qa': token_bytes(32)}, RetiredWorkspaceKeys(registry,state))
    old_envelope = vault.seal(finance_key,closed_workspace,'finance','qa')
    other_envelope = vault.seal(finance_key,other_workspace,'finance','qa')
    registry.write_text(closed_workspace+'\n',encoding='ascii')
    from retorno_filtrado import registry_receipt,check_registry_receipt
    from account_retirement import purge_retired_identities
    import sqlite3
    external_identity_key=token_bytes(32)
    marker_dir=root/'qa-marcadores'
    marker_dir.mkdir()
    source_registry=RetiredWorkspaceKeys(registry,state,marker_dir)
    stamp=source_registry.invite_stamp('qa@example.invalid','digest-2',100)
    source_registry.record(closed_workspace,stamp)
    receipt=registry_receipt(source_registry,external_identity_key)
    backup_dir=root/'qa-copia-independente'
    backup_dir.mkdir()
    exported=backup_dir/'registro.json'
    exported.write_text(json.dumps(receipt),encoding='ascii')
    destination_dir=root/'qa-vps-reconstituido'
    destination_dir.mkdir()
    new_list=destination_dir/'registro'
    new_list.touch()
    new_markers=destination_dir/'confirmados'
    new_markers.mkdir()
    recovered=RetiredWorkspaceKeys(new_list,state,new_markers)
    recovered.record(other_workspace)
    try:
        check_registry_receipt(dict(receipt,entries=[]),recovered,external_identity_key,merge=True)
    except ValueError:
        assert recovered.read()=={other_workspace}
    else:
        raise AssertionError('Aceitou lista adulterada.')
    for _ in range(2):
        check_registry_receipt(json.loads(exported.read_text()),recovered,external_identity_key,merge=True)
    assert source_registry.records()<=recovered.records() and other_workspace in recovered.read()
    with closing(sqlite3.connect(':memory:')) as legacy:
        legacy.executescript('CREATE TABLE beta_registrations(workspace); CREATE TABLE beta_users(email); CREATE TABLE beta_invites(email,digest,expires_at);')
        legacy.execute('INSERT INTO beta_invites VALUES(?,?,?)',('qa@example.invalid','emissão-anterior',50))
        try:
            purge_retired_identities(legacy,source_registry,restoring=True)
        except ValueError as err:
            assert 'sem vínculo comprovado' in str(err)
            assert legacy.execute('SELECT count(*) FROM beta_invites').fetchone()==(1,)
        else:
            raise AssertionError('Cópia com convite ambíguo liberada.')
    print('APROVADO: cópia independente autenticada, reimportação cumulativa e bloqueio de convite legado ambíguo.')
    for invalid_scope in (closed_workspace,):
        try:
            vault.open(old_envelope,invalid_scope,'finance')
        except KeyUnavailable:
            pass
        else:
            raise AssertionError('Envelope restaurado de espaço encerrado foi aberto')
    assert vault.open(other_envelope,other_workspace,'finance')==finance_key
    registry.unlink()
    try:
        vault.open(other_envelope,other_workspace,'finance')
    except KeyUnavailable:
        pass
    else:
        raise AssertionError('Registro ausente deveria bloquear abertura')
    print('APROVADO: registro externo bloqueia envelope antigo do espaço encerrado, preserva outro espaço e falha de forma segura se ausente.')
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
    def write(route,key,**data):return req(own+'/'+route,201 if route in ('accounts','movements','planned','cards','ledger-bulk-conference') else 200,dict(request_key=key,**data),cookie)[0]
    bank=write('accounts','ofx-bank-first',name='Banco QA',amount='1000',initial_day='2026-01-01',account_type='unclassified')['id']
    destination=write('accounts','ofx-bank-second',name='Reserva QA',amount='200',initial_day='2026-01-01',account_type='unclassified')['id']
    content=base64.b64encode(ofx(transactions)).decode()
    payload=dict(filename='extrato.ofx',content=content,source='arquivo-original',default_account_id=bank)
    before=req(own+'/accounts',cookie=cookie)[0]
    ambiguous=bank_csv+'07/02/2026,Ambíguo,10,20,715\n'
    split_payload=dict(filename='banco.csv',source='extrato-bancario-qa',default_account_id=bank,
                       content=base64.b64encode(ambiguous.encode('cp1252')).decode())
    split_quote=req(own+'/imports/preview',data=split_payload,cookie=cookie)[0]
    assert [bool(row['errors']) for row in split_quote['rows']]==[False,False,True],split_quote
    split_fixed=req(own+'/imports/preview',data=dict(split_payload,previous_preview=split_quote['preview_id'],
        corrections=[dict(line=4,values={'tipo':'despesa','valor':'10,00'})]),cookie=cookie)[0]
    assert not split_fixed['rows'][-1]['errors'] and split_fixed['rows'][-1]['cents']==1000,split_fixed
    assert req(own+'/accounts',cookie=cookie)[0]==before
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
    for scope in ('', f'&account_id={bank}'):
        result=req(own+'/wealth-history',cookie=cookie,query='start_month=2026-01&month=2026-03'+scope)[0]
        assert [row['month'] for row in result['rows']]==['2026-01','2026-02','2026-03']
    req(own+'/wealth-history',400,cookie=cookie,query='start_month=2026-04&month=2026-03')
    req(own+'/wealth-history',400,cookie=cookie,query='start_month=2016-03&month=2026-03')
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
    print('APROVADO: transferência OFX recebida exige origem/destino, confirma duas pontas e não infla o patrimônio.')
    for endpoint in ('issue','redeem','revoke'):
        req('/api/beta/temporary-owner-'+endpoint,404,{'password':'SeguraQA123!'} if endpoint=='issue' else {'token':'a'*43} if endpoint=='redeem' else {},cookie)
    assert b'temporary-owner-form' not in req('/')[0]
    release_version=(Path(__file__).resolve().parent/'VERSAO').read_text(encoding='utf-8').strip()
    assert f'/tutorial-importacao-{release_version}.pdf' in app.assets
    print('APROVADO: fatura usa calendário canônico; rotas e formulário de link retirados mesmo com variável de ambiente antiga.')

    expense=req(own+'/categories',201,dict(request_key='category-mean-expense',name='Casa QA',kind='expense',parent_id=None),cookie)[0]['id']
    income=req(own+'/categories',201,dict(request_key='category-mean-income',name='Renda QA',kind='income',parent_id=None),cookie)[0]['id']
    paid=write('movements','reconciled-delete-new',account_id=bank,kind='expense',description='Excluir conciliado QA',amount='10',day='2026-11-01',category_id=expense)
    write('ledger-bulk-conference','conference-delete-new',items=[dict(id=paid['id'],revision=paid['revision'])],reconciled=True,day='2026-11-02')
    ledger=req(own+'/statement/2026-11',cookie=cookie)[0]
    row=next(r for r in ledger['rows'] if r['description']=='Excluir conciliado QA')
    assert row['state']=='Conciliado'
    delete=dict(request_key='explicit-reconciled-delete',entry_id=paid['id'],expected_revision=row['revision'],deleted=True)
    req(own+'/delete-entry',400,delete,cookie)
    req(own+'/delete-entry',400,dict(delete,confirm_reconciled='true',reason='Motivo QA'),cookie)
    assert req(own+'/statement/2026-11',cookie=cookie)[0]['summary']==ledger['summary']
    approved=dict(delete,confirm_reconciled=True)
    removed=req(own+'/delete-entry',data=approved,cookie=cookie)[0]
    assert req(own+'/delete-entry',data=approved,cookie=cookie)[0]==removed
    assert req(own+'/statement/2026-11',cookie=cookie)[0]['summary']['final']==ledger['summary']['final']+1000
    restored=write('delete-entry','restore-unreconciled-new',entry_id=paid['id'],expected_revision=removed['revision'],deleted=False)
    row=next(r for r in req(own+'/statement/2026-11',cookie=cookie)[0]['rows'] if r['description']=='Excluir conciliado QA')
    assert row['state']=='Confirmado'
    write('delete-entry','delete-after-restore-new',entry_id=paid['id'],expected_revision=restored['revision'],deleted=True)
    print('APROVADO: exclusão individual de conciliado exige confirmação sem motivo, recusa bool textual, desfaz prova, preserva histórico, restaura como Confirmado e é idempotente.')
    for key,month,amount in [('budget-aug-mean-10045','2026-08','10'),('budget-sep-mean-10045','2026-09','20')]:
        write('movements',key,account_id=bank,kind='expense',description='Despesa de média '+key,amount=amount,day=month+'-01',category_id=expense)
    before=req(own+'/budget/2026-11',cookie=cookie)[0]
    suggestion=req(own+'/budget-suggestion/2026-11',cookie=cookie,query='category_id='+str(expense))[0]
    assert suggestion['suggested_cents']==1000 and suggestion['covered_months']==3,suggestion
    assert suggestion['samples'][-1]['actual']==0 and suggestion['samples'][-1]['covered']
    assert req(own+'/budget/2026-11',cookie=cookie)[0]==before
    req(own+'/budget-suggestion/2026-11',401,cookie=other_cookie,query='category_id='+str(expense))
    req(own+'/budget-suggestion/2026-11',400,cookie=cookie,query='category_id='+str(expense)+'&category_id='+str(expense))
    write('budget','budget-expense-balance',month='2026-11',category_id=expense,amount='30')
    write('budget','budget-income-balance',month='2026-11',category_id=income,amount='50')
    write('movements','income-monthly-balance',account_id=bank,kind='income',description='Renda para balanço',amount='20',day='2026-11-01',category_id=income)
    summary=req(own+'/budget/2026-11',cookie=cookie)[0]['summary']
    assert summary['income']['planned']==5000 and summary['expense']['planned']==3000,summary
    assert summary['income']['actual']==2000 and summary['expense']['actual']==0,summary
    assert summary['balance']==dict(planned=2000,actual=2000),summary
    print('APROVADO: média por três meses fechados/cobertos inclui zero real, não grava metas e isola usuários; balanço mensal usa metas/realizado canônicos sem duplicar subcategorias.')

    own,cookie=users[1]
    bank=write('accounts','missing-card-bank',name='Banco cartão QA',amount='1000',initial_day='2025-01-01',account_type='checking')['id']
    finance=app.api.writes.finance
    tenant=own.rsplit('/',1)[-1]
    token=cookie.split('=',1)[-1]
    with finance.bound(token,tenant,write=True) as (db,context):
        from beta_writes import BoundAccounts
        accounts=BoundAccounts(db,context.user_id,'qa-legacy',writable=True)
        method=db.execute("INSERT INTO payment_methods(name,archived) VALUES('Cartão de crédito',1)").lastrowid
        movement=db.execute('INSERT INTO movements(account_id,description,day,cents,payment_method_id) VALUES(?,?,?,?,?)',
                            (bank,'Despesa importada legada','2026-11-13',-12000,method)).lastrowid
        legacy=accounts.entry_lifecycle.adopt(movement_id=movement)
    category=req(own+'/categories',201,dict(request_key='category-for-edit',name='Apartamento QA',kind='expense'),cookie)[0]['id']
    edit=dict(request_key='edit-legacy-no-card',entry_id=legacy['id'],expected_revision=legacy['revision'],
              account_id=bank,kind='expense',description='Despesa importada legada',amount='120',day='2026-11-13',
              category_id=category,payment_method_id=method)
    bad_edit=req(own+'/edit-entry',400,edit,cookie)[0]
    assert bad_edit['code']=='206' and bad_edit['field']=='payment_method_id' and 'Cadastre o cartão' in bad_edit['error'],bad_edit
    raw='data;tipo;conta;descricao;valor;meio;estado\n29/12/2025;despesa;Banco cartão QA;Fatura QA;12,00;Cartão de crédito;confirmado\n'
    import_data=dict(filename='cartao.csv',source='cartao-historico',content=base64.b64encode(raw.encode()).decode())
    row=req(own+'/imports/preview',data=import_data,cookie=cookie)[0]['rows'][0]
    assert row['error_code']=='206' and row['errors']==[bad_edit['error']],row
    assert req(own+'/statement/2026-11',cookie=cookie)[0]['summary']['final']==88000

    form=dict(name='Cartão sem data QA',limit='1000',initial_balance='0',opening_due='',payment_account_id=bank,
              closing_day=10,due_day=20,closing_policy='next')
    preview=write('card-preview','no-day-preview',**form)
    assert preview['first_purchase_due'] is None
    card=write('cards','no-day-save',**form,expected_signature=preview['signature'])['card_id']
    invoice_csv=b'date,title,amount\n2025-12-28,Compra de teste,15.50\n2025-12-29,Pagamento de teste,-12.00\n'
    invoice_body=dict(filename='fatura.csv',source='fatura-com-colunas-ingles',default_card_id=card,
                      default_invoice_month='2026-01',content=base64.b64encode(invoice_csv).decode())
    invoice_quote=req(own+'/imports/preview',data=invoice_body,cookie=cookie)[0]
    assert not invoice_quote['rows'][0]['errors'] and invoice_quote['rows'][0]['cents']==1550,invoice_quote
    assert 'crédito ou pagamento' in invoice_quote['rows'][1]['errors'][0],invoice_quote
    without_month=req(own+'/imports/preview',data=dict(invoice_body,default_invoice_month=''),cookie=cookie)[0]
    assert not without_month['rows'][0]['errors'] and without_month['rows'][0]['invoice_due']=='2026-01-20',without_month
    bank_input='Data,Valor,Identificador,Descrição\n29/12/2025,-18.90,qa-1,Compra de teste\n'
    signed_statement=dict(filename='extrato.csv',source='extrato-valor-assinado',default_account_id=bank,
                          content=base64.b64encode(bank_input.encode('utf-8')).decode())
    bank_quote=req(own+'/imports/preview',data=signed_statement,cookie=cookie)[0]
    assert bank_quote['rows'][0]['kind']=='expense' and bank_quote['rows'][0]['cents']==1890,bank_quote
    profile={k:form[k] for k in ('name','limit','payment_account_id','closing_day','due_day','closing_policy')}
    profile.update(card_id=card,limit='1500')
    profile_quote=write('card-edit-preview','no-day-edit-preview',**profile)
    assert profile_quote['fields']['initial_day'] is None
    write('card-edit','no-day-edit-save',**profile,expected_signature=profile_quote['signature'])
    write('edit-entry','valid-category-after-card',**{k:v for k,v in edit.items() if k!='request_key'})
    assert req(own+'/statement/2026-11',cookie=cookie)[0]['summary']['final']==88000
    with finance.connection(token,tenant) as db:
        assert db.execute('SELECT category_id,payment_method_id,cents FROM movements WHERE id=?',(movement,)).fetchone()==(category,method,-12000)
        card_account=db.execute('SELECT account_id FROM cards WHERE id=?',(card,)).fetchone()[0]
    row=req(own+'/imports/preview',data=import_data,cookie=cookie)[0]['rows'][0]
    assert row['error_code']=='205',row
    corrected=dict(import_data,corrections=[dict(line=2,values={'conta':form['name']})])
    quote=req(own+'/imports/preview',data=corrected,cookie=cookie)[0]
    assert not quote['rows'][0]['errors'],quote
    req(own+'/imports/commit',201,dict(preview_id=quote['preview_id'],lines=[2],allow_duplicates=False),cookie)
    for realize in (True,False):
        key='purchase-old-'+str(realize)
        purchase=dict(card_id=card,description=key,purchased='2025-12-28',amount='20',installments=2,realize=realize)
        purchase_quote=write('card-purchase-preview',key+'-preview',**purchase)
        assert purchase_quote['allocations'][0]['due']=='2026-01-20',purchase_quote
        req(own+'/card-purchases',201,dict(purchase,request_key=key,expected_signature=purchase_quote['signature']),cookie)
    series=req(own+'/wealth-history',cookie=cookie,query=f'start_month=2025-12&month=2025-12&account_id={card_account}')[0]
    assert series['rows'][0]['covered'] and series['rows'][0]['cents']==-3200,series
    old_card=dict(form,name='Cartão anterior QA',initial_day='2026-01-01')
    quote=write('card-preview','dated-zero-preview',**old_card)
    old=write('cards','dated-zero-save',**old_card,expected_signature=quote['signature'])['card_id']
    purchase.update(card_id=old,realize=True)
    quote=write('card-purchase-preview','dated-zero-purchase',**purchase)
    saved=req(own+'/card-purchases',201,dict(purchase,request_key='dated-zero-purchase-save',expected_signature=quote['signature']),cookie)[0]
    purchase_id=saved['purchase_id']
    with finance.connection(token,tenant) as db:
        revision=db.execute('SELECT e.revision FROM lifecycle_entries e JOIN card_purchases p ON p.entry_id=e.id WHERE p.id=?',(purchase_id,)).fetchone()[0]
    bulk=dict(request_key='card-installments-bulk-confirm',items=[dict(id=purchase_id,revision=revision)],reconciled=True,day='2025-12-29')
    req(own+'/card-bulk-conference',400,dict(bulk,request_key='card-installments-rollback',
        items=bulk['items']+[dict(id=999999,revision=0)]),cookie)
    outcome=req(own+'/card-bulk-conference',201,bulk,cookie)[0]
    assert outcome['count']==1 and req(own+'/card-bulk-conference',201,bulk,cookie)[0]==outcome
    stale=req(own+'/card-bulk-conference',400,dict(bulk,request_key='card-installments-stale'),cookie)[0]
    assert stale['code']=='203',stale
    req(own+'/card-bulk-conference',201,dict(bulk,request_key='card-installments-undo',reconciled=False,
        items=[dict(id=purchase_id,revision=revision+1)]),cookie)
    with finance.connection(token,tenant) as db:
        state=db.execute('SELECT e.state,e.reconciled_day,e.cents FROM lifecycle_entries e JOIN card_purchases p ON p.entry_id=e.id WHERE p.id=?',(purchase_id,)).fetchone()
        assert state==(2,None,2000),state
    for index,(target,expected) in enumerate((('planned',1),('confirmed',2)),2):
        command=dict(request_key='bulk-card-state-'+target,items=[dict(id=purchase_id,revision=revision+index)],state=target)
        quote=req(own+'/card-bulk-state-preview',data=command,cookie=cookie)[0]
        assert quote['rows'][0]['day']=='2025-12-28',quote
        req(own+'/card-bulk-state',400,dict(command,expected_signature='0'*64),cookie)
        commit=dict(command,expected_signature=quote['signature'])
        assert req(own+'/card-bulk-state',201,commit,cookie)[0]['count']==1
        assert req(own+'/card-bulk-state',201,commit,cookie)[0]['count']==1
        with finance.connection(token,tenant) as db:
            assert db.execute('SELECT e.state FROM lifecycle_entries e JOIN card_purchases p ON p.entry_id=e.id WHERE p.id=?',(purchase_id,)).fetchone()[0]==expected
    balance_card=dict(form,name='Abertura com dívida QA',initial_day='2026-01-01',initial_balance='-100')
    quote=write('card-preview','debt-opening-preview',**balance_card)
    debt=write('cards','debt-opening-save',**balance_card,expected_signature=quote['signature'])['card_id']
    denied=req(own+'/card-purchase-preview',400,dict(purchase,request_key='debt-overlap',card_id=debt),cookie)[0]
    assert 'saldo inicial' in denied['error'],denied
    write('account-archive','archive-card-for-import-test',account_id=card_account,active=False,expected_active=True)
    row=req(own+'/imports/preview',data=corrected,cookie=cookie)[0]['rows'][0]
    assert row['error_code']=='207' and 'Reative' in row['errors'][0],row
    print('APROVADO: cartão ausente na edição e importação, classificação com histórico preservado, cadastro/edição sem data, importação e compra anterior e proteção de abertura com dívida.')

    restored_state=root/'restored-state'
    from account_closure_confirmation import AccountClosureConfirmation
    from transactional_mail import TransactionalMail,MailUnavailable
    from unittest.mock import patch

    class TestClosureMail(TransactionalMail):
        def _send(self,recipient,subject,body):
            self.message=(recipient,subject,body)

    mail=TestClosureMail()
    closure=AccountClosureConfirmation(identity,mail)
    with identity.transaction() as db:
        closing_user=identity.session_user(db,token)
        db.execute('UPDATE beta_users SET contact_email=?,email_verified_at=? WHERE id=?',
                   ('encerramento@example.invalid',identity.clock(),closing_user))
    with patch('account_closure_confirmation.secrets.randbelow',return_value=123456):
        assert closure.request(token)['expires_in']==172800
    assert mail.message[0]=='encerramento@example.invalid' and '123456' in mail.message[2]
    assert not any(word in mail.message[2].lower() for word in ('backup','retenção','restauração'))
    pending,_=req('/api/beta/login',data=dict(email='second@example.invalid',password='SeguraQA123!'))
    review,_=req('/api/beta/login-review',data={},cookie=cookie)
    req('/api/beta/login-decision',data=dict(request=review['request'],decision='allow'),cookie=cookie)
    _,second_headers=req('/api/beta/login-exchange',data=dict(ticket=pending['approval_ticket']))
    second_token=second_headers['Set-Cookie'].split(';')[0].split('=',1)[-1]
    assert second_token!=token
    with identity.transaction() as db:
        try:
            closure.consume(db,token,'123456',acknowledges_irrecoverable_data=False)
        except FinanceValidationError:
            pass
        else:
            raise AssertionError('Aceite explícito era necessário')
        assert closure.consume(db,second_token,'123456',acknowledges_irrecoverable_data=True) is None
        assert closure.consume(db,token,'000000',acknowledges_irrecoverable_data=True) is None
    try:
        with identity.transaction() as db:
            assert closure.consume(db,token,'123456',acknowledges_irrecoverable_data=True)==closing_user
            raise RuntimeError('Simular falha da operação final')
    except RuntimeError:
        pass
    with identity.transaction() as db:
        assert closure.consume(db,token,'123456',acknowledges_irrecoverable_data=True)==closing_user
    with identity.transaction() as db:
        assert closure.consume(db,token,'123456',acknowledges_irrecoverable_data=True) is None
        assert db.execute('SELECT active FROM beta_users WHERE id=?',(closing_user,)).fetchone()==(1,)
    with patch.object(mail,'send_closure_code',side_effect=MailUnavailable('Falha de teste')):
        try:
            closure.request(token)
        except MailUnavailable:
            pass
        else:
            raise AssertionError('Falha de e-mail deveria ser propagada')
    with identity.transaction() as db:
        assert db.execute('SELECT expires_at FROM beta_closure_codes WHERE user_id=?',(closing_user,)).fetchone()==(0,)
    print('APROVADO: código de encerramento requer aceite e sessão original, é de uso único e é invalidado se o e-mail falhar.')

    restored_state.mkdir()
    _,_,identity_key,_=service.startup()
    copies.copy(service.STATE_ROOT/'identity.sqlite3',identity_key,restored_state/'identity.sqlite3',identity_key)
    registry.write_text(tenant+'\n',encoding='ascii')
    restored_vault=KeyEnvelopes({'qa': token_bytes(32)},RetiredWorkspaceKeys(registry,restored_state))
    from beta_runtime import build_beta
    try:
        build_beta(restored_state,store,lambda:identity_key,restored_vault,
                   lambda workspace:restored_vault.generate(workspace,'finance','qa'),limit=None)
    except KeyUnavailable as error:
        assert 'identidade restaurada contém espaços encerrados' in str(error)
    else:
        raise AssertionError('Uma identidade antiga com conta encerrada foi aceita')
    print('APROVADO: inicialização recusa identidade restaurada que reintroduz espaço encerrado.')

    from account_retirement import restore_identity
    clean_identity = restored_state/'filtered.sqlite3'
    restore_identity(copies, restored_state/'identity.sqlite3', identity_key,
                     clean_identity, identity_key, restored_vault.retired_workspaces)
    with closing(store.connect(clean_identity,identity_key,readonly=True)) as clean:
        restored_vault.retired_workspaces.require_clean_identity(clean)
        assert not clean.execute('SELECT 1 FROM beta_users WHERE id=?',(closing_user,)).fetchone()
        with identity.transaction() as original:
            survivor = identity.session_user(original,users[0][1].split('=',1)[1],touch=False)
            assert survivor!=closing_user
            for table, in original.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                fields = {row[1] for row in original.execute(f'PRAGMA table_info("{table}")')}
                column = 'id' if table=='beta_users' else 'user_id' if 'user_id' in fields else None
                if column:
                    query = f'SELECT * FROM "{table}" WHERE {column}=?'
                    assert not clean.execute(query,(closing_user,)).fetchall()
                    clean_rows=sorted(clean.execute(query,(survivor,)).fetchall(),key=repr)
                    original_rows=sorted(original.execute(query,(survivor,)).fetchall(),key=repr)
                    assert clean_rows==original_rows,(table,len(clean_rows),len(original_rows),[
                        index for a,b in zip(clean_rows,original_rows) for index,(x,y) in enumerate(zip(a,b)) if x!=y])
        assert clean.execute('PRAGMA foreign_key_check').fetchall()==[]
    print('APROVADO: restauração filtrada elimina a identidade encerrada e preserva os registros individuais do segundo titular.')
    from account_retirement import stage_filtered_state
    clean_state=root/'restauracao-completa'
    stage_filtered_state(copies,service.STATE_ROOT,clean_state,identity_key,restored_vault.retired_workspaces)
    _,_,_,wrapping_key=service.startup()
    vault=KeyEnvelopes({'convidados-local':wrapping_key},RetiredWorkspaceKeys(registry,clean_state))
    with patch('database_backend._registry',None):
        rebuilt=build_beta(clean_state,store,lambda:identity_key,vault,
                           lambda workspace:vault.generate(workspace,'finance','convidados-local'),limit=None)
    assert not (clean_state/'workspaces'/tenant).exists()
    survivor_workspace=users[0][0].rsplit('/',1)[-1]
    assert rebuilt.registration.identity.login_beta('first@example.invalid','SeguraQA123!')[1]==survivor_workspace
    print('APROVADO: estado restaurado abre com a segunda conta e sem a pasta financeira da conta encerrada.')
    from retorno_filtrado import rewrite_archive,verified_restore
    import shutil
    from hashlib import file_digest
    archive=root/'backup-antigo'
    archive.mkdir()
    archive_state=archive/'state'
    shutil.copytree(service.STATE_ROOT,archive_state)
    shutil.copytree(service.STATE_ROOT,archive/'state-apos-falha')
    owners={}
    hashes={}
    for item in [archive_state,*archive_state.rglob('*')]:
        name=str(item.relative_to(archive_state))
        owners[name]=[0,0]
        if item.is_file():
            with item.open('rb') as stream:
                hashes[name]=file_digest(stream,'sha256').hexdigest()
    (archive/'ownership.json').write_text(json.dumps(owners))
    (archive/'sha256.json').write_text(json.dumps(hashes))
    treated=root/'backup-tratado'
    rewrite_archive(archive,treated,copies,identity_key,vault.retired_workspaces)
    rollback=root/'retorno-beta'
    verified_restore(treated,rollback,copies,identity_key,vault.retired_workspaces)
    for state in (treated/'state',treated/'state-apos-falha',rollback):
        assert not (state/'workspaces'/tenant).exists()
        assert (state/'workspaces'/survivor_workspace/'financeiro.sqlite3').is_file()
        with closing(store.connect(state/'identity.sqlite3',identity_key,readonly=True)) as db:
            assert db.execute('SELECT id FROM beta_users ORDER BY id').fetchall()==[(survivor,)]
    from retorno_filtrado import replace_managed_archive
    legacy_name='publica-estado-1.0046-teste'
    legacy=root/legacy_name
    shutil.copytree(archive,legacy)
    replace_managed_archive(root,legacy_name,copies,identity_key,vault.retired_workspaces)
    assert not (root/('.anterior-'+legacy_name)).exists()
    assert not (legacy/'state'/'workspaces'/tenant).exists()
    assert (legacy/'state'/'workspaces'/survivor_workspace).is_dir()
    from retorno_filtrado import clean_offline_state
    offline=root/'estado-antes-da-limpeza'
    shutil.copytree(service.STATE_ROOT,offline)
    clean_offline_state(offline,copies,identity_key,vault.retired_workspaces)
    clean_offline_state(offline,copies,identity_key,vault.retired_workspaces)
    assert not (offline/'workspaces'/tenant).exists()
    assert (offline/'workspaces'/survivor_workspace/'financeiro.sqlite3').read_bytes()==(service.STATE_ROOT/'workspaces'/survivor_workspace/'financeiro.sqlite3').read_bytes()
    (archive/'sha256.json').write_text('{}')
    invalid_destination=root/'retorno-invalido'
    try:
        verified_restore(archive,invalid_destination,copies,identity_key,vault.retired_workspaces)
    except ValueError:
        assert not invalid_destination.exists()
    else:
        raise AssertionError('Retorno aceitou manifesto incompleto.')
    print('APROVADO: backup histórico, quarentena e retorno da beta filtrados; inventário incompleto recusado.')

print(f'APROVADO: regressões do candidato {release_version} em dados exclusivamente fictícios.')
