from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from base64 import b64decode, b64encode
import csv
from io import BytesIO
import json
import os
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

import serve_beta_guests as service
from beta_identity import AccessDenied, BetaIdentity
from beta_invites import BetaInvites
from beta_password_reset import BetaPasswordReset
from beta_registration import BetaRegistration, RegistrationUnavailable
from beta_writes import BoundAccounts
from contacts import Contacts
from key_envelopes import KeyEnvelopes
from payment_methods import PaymentMethods

with TemporaryDirectory() as folder:
    root = Path(folder).resolve()
    state = root / 'state'
    state.mkdir()
    (root / 'beta-convidados.keys').write_bytes(token_bytes(64))
    os.environ.update(STATE_DIRECTORY=str(state), CREDENTIALS_DIRECTORY=str(root))
    service.STATE_ROOT = state
    app = service.create_app()
    _, store, key, wrapping_key = service.startup()
    now = [time.time()]
    identity = BetaIdentity(store, state / 'identity.sqlite3', lambda: key, lambda: now[0])
    invites = BetaInvites(identity)
    notice = BetaRegistration.NOTICE_VERSION
    password = 'InicialQA2537!'
    credentials = {'email': 'convite-http@example.invalid', 'password': password}

    def request(path, expected, data=None, cookie='', query=''):
        body = json.dumps(data).encode() if data is not None else b''
        env = {'HTTP_HOST': 'terakron.com.br', 'HTTP_ORIGIN': 'https://terakron.com.br',
               'HTTP_COOKIE': cookie, 'wsgi.url_scheme': 'https', 'PATH_INFO': path,
               'REQUEST_METHOD': 'POST' if data is not None else 'GET', 'CONTENT_LENGTH': str(len(body)),
               'CONTENT_TYPE': 'application/json', 'QUERY_STRING': query, 'wsgi.input': BytesIO(body)}
        response = []
        payload = b''.join(app(env, lambda status, headers: response.append((int(status[:3]), dict(headers)))))
        assert response[0][0] == expected, (path, response[0][0], payload)
        return payload, response[0][1]

    assert b'id="invite"' in request('/entrar', 200)[0]  # 1.0088 r30: sem sessão, / serve a abertura
    assert 'Dinheiro organizado'.encode() in request('/', 200)[0]
    request('/api/beta/register', 400, dict(credentials, accepted_notice=notice))
    token = invites.issue(credentials['email'])
    request('/api/beta/register', 409, dict(credentials, accepted_notice=notice, invite=token))
    app.api.registration.register(**credentials,accepted_notice=notice,invite=token)
    request('/api/beta/register', 409, dict(credentials, accepted_notice=notice, invite=token))
    recovery = BetaPasswordReset(identity)
    recovery_code = recovery.issue(credentials['email'])
    grant = json.loads(request('/api/beta/recovery-code', 200,
        dict(email=credentials['email'], code=recovery_code))[0])['grant']
    request('/api/beta/recovery-code', 403, dict(email=credentials['email'], code=recovery_code))
    request('/api/beta/recovery-password', 400, dict(email=credentials['email'], grant=grant, password='12345'))
    request('/api/beta/recovery-password', 200, dict(email=credentials['email'], grant=grant, password='RedefinidaQA734!'))
    request('/api/beta/recovery-password', 403, dict(email=credentials['email'], grant=grant, password='RedefinidaQA734!'))
    request('/api/beta/login', 401, credentials)
    credentials['password'] = 'RedefinidaQA734!'
    payload, headers = request('/api/beta/login', 200, credentials)
    cookie = headers['Set-Cookie'].split(';')[0]
    workspace = json.loads(payload)['workspace']
    own='/api/workspaces/'+workspace
    bank=json.loads(request(own+'/accounts',201,dict(request_key='bank-invoice-import-qa',name='Banco QA',amount='100',initial_day='2026-01-01',account_type='unclassified'),cookie)[0])['id']
    data=dict(request_key='card-invoice-import-qa',name='Cartão fatura QA',limit='1000',opening_due='',initial_balance='0',initial_day='2026-01-01',payment_account_id=bank,closing_day=10,due_day=20,closing_policy='next')
    quote=json.loads(request(own+'/card-preview',200,data,cookie)[0]);cid=json.loads(request(own+'/cards',201,dict(data,expected_signature=quote['signature']),cookie)[0])['card_id']
    # O primeiro purchase_id não é um movement_id: movimentos1/2 pertencem à transferência.
    other_bank=json.loads(request(own+'/accounts',201,dict(request_key='other-bank-identities-qa',name='Reserva identidades QA',amount='0',initial_day='2026-01-01',account_type='unclassified'),cookie)[0])['id']
    request(own+'/movements',201,dict(request_key='transfer-before-card-qa',account_id=bank,destination_id=other_bank,kind='transfer',description='Transferência anterior QA',amount='1',day='2026-11-01'),cookie)
    before=json.loads(request(own+'/accounts',200,cookie=cookie)[0])[0]['cents']
    payload=dict(filename='fatura.csv',content=b64encode(b'data;tipo;descricao;valor;id_externo\n01/11/2026;despesa;Compra CSV QA;12,34;csv-qa\n').decode(),source='fatura-csv',default_card_id=cid,default_invoice_month='2026-12')
    def import_once(data,*,allow_duplicates=False):
        data=dict(data);data.setdefault('corrections',[dict(line=2,values={'estado':'confirmado','registro':'realizado'})])
        quote=json.loads(request(own+'/imports/preview',200,data,cookie)[0]);assert all(not r['errors'] and r['card_id']==cid for r in quote['rows']),quote
        command=dict(preview_id=quote['preview_id'],lines=[r['line'] for r in quote['rows']],allow_duplicates=allow_duplicates)
        if allow_duplicates:
            assert any(row['duplicates'] for row in quote['rows'])
            request(own+'/imports/commit',400,dict(command,allow_duplicates=False),cookie)
        saved=request(own+'/imports/commit',201,command,cookie)[0];assert request(own+'/imports/commit',201,command,cookie)[0]==saved
        receipt=json.loads(saved)
        assert all(r['record_type']=='card_purchase' and r['purchase_id']==r['id'] and r['card_id']==cid
                   and r['first_invoice_due'] for r in receipt['records']),receipt
        return quote
    import_once(payload)
    comparison=dict(payload,source='fatura-comparacao-outro-arquivo',
        content=b64encode(b'data;tipo;descricao;valor;id_externo\n01/11/2026;despesa;Outro nome;12,34;qa-fatura-2\n').decode())
    comparison['corrections']=[dict(line=2,values={'estado':'confirmado','registro':'realizado'})]
    duplicates=json.loads(request(own+'/imports/preview',200,comparison,cookie)[0])['rows'][0]['duplicates']
    assert len(duplicates)==1 and duplicates[0].startswith('compra de cartão '),duplicates
    print('APROVADO: compra tem recibo tipado e uma só referência no alerta, inclusive com descrição diferente.')
    from zipfile import ZipFile,ZIP_DEFLATED
    from xml.sax.saxutils import escape
    workbook=BytesIO()
    values=[['data','tipo','descricao','valor','id_externo'],['2026-11-02','despesa','Compra Excel QA',5.67,'xlsx-qa']]
    rows=[]
    for number,values_row in enumerate(values,1):
        cells=[]
        for col,value in enumerate(values_row):
            ref=chr(65+col)+str(number)
            if isinstance(value,float):cells.append(f'<c r="{ref}" t="n"><v>{value}</v></c>')
            elif number==2 and col==0:cells.append(f'<c r="{ref}" t="d"><v>{value}</v></c>')
            else:cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        rows.append(f'<row r="{number}">'+''.join(cells)+'</row>')
    with ZipFile(workbook,'w',ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr('xl/workbook.xml','<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Lancamentos" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml','<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+''.join(rows)+'</sheetData></worksheet>')
    import_once(dict(payload,filename='fatura.xlsx',content=b64encode(workbook.getvalue()).decode(),source='fatura-excel'))
    invoice=json.loads(request(own+f'/card-statement/{cid}',200,cookie=cookie,query='month=2026-12&include_planned=1')[0]);assert invoice['summary']['purchase_cents']==1801 and len(invoice['rows'])==2,invoice
    assert invoice['rows'][-1]['balance_cents']==-1801
    for query in ['month=2026-12&include_planned=2','month=2026-12&include_planned=1&include_planned=0']:
        request(own+f'/card-statement/{cid}',400,cookie=cookie,query=query)
    assert json.loads(request(own+'/accounts',200,cookie=cookie)[0])[0]['cents']==before
    bad=dict(payload,default_card_id=999999);request(own+'/imports/preview',400,bad,cookie)
    request(own+'/imports/preview',401,payload)
    print('APROVADO: CSV e XLSX nativo importam na fatura escolhida, sem débito bancário; reenvio idempotente, cartão alheio/ausente recusado.')

    from spreadsheet_import import SpreadsheetImport
    header=';'.join(SpreadsheetImport.MODEL_HEADERS)
    row=['','03/11/2026','-2,50','Compra modelo spreadsheet QA','Cartão fatura QA','','Titular','','','','','','','','','','']
    raw=(header+'\n'+';'.join(row)+'\n').encode()
    model=dict(filename='spreadsheet.csv',content=b64encode(raw).decode(),source='modelo-spreadsheet',default_invoice_month='2026-12')
    import_once(model)
    wrong=model.copy();wrong['source']='modelo-portador-inexistente';wrong['content']=b64encode(raw.replace(b'Titular',b'Portador inexistente QA')).decode()
    assert any('Portador' in e for r in json.loads(request(own+'/imports/preview',200,wrong,cookie)[0])['rows'] for e in r['errors'])
    positive=dict(model,source='modelo-positivo',content=b64encode(raw.replace(b'-2,50',b'2,50').replace(b'Compra modelo spreadsheet QA',b'Compra sinal QA')).decode())
    assert any('Valor positivo' in e for r in json.loads(request(own+'/imports/preview',200,positive,cookie)[0])['rows'] for e in r['errors'])
    import_once(dict(positive,invert_sign=True),allow_duplicates=True)
    statement=json.loads(request(own+f'/card-statement/{cid}',200,cookie=cookie,query='month=2026-12')[0]);assert statement['summary']['purchase_cents']==2301,statement
    assert all(r['member_name']=='Titular' for r in statement['rows'])
    assert json.loads(request(own+'/accounts',200,cookie=cookie)[0])[0]['cents']==before
    print('APROVADO: modelo compatível identifica cartão pelo nome emConta e portador emCartão; sinal positivo exige revisão, inversão explícita importa compra; portador inválido recusado e banco preservado.')

    from card_purchase_edits import CardPurchaseEdits
    contact=json.loads(request(own+'/contacts',201,dict(request_key='metadata-contact-qa',name='Contato importado QA'),cookie)[0])['id']
    method=json.loads(request(own+'/payment-methods',201,dict(request_key='metadata-method-qa',name='Meio importado QA',kinds=['expense']),cookie)[0])['id']
    pid=statement['rows'][0]['purchase_id'];path=own+f'/card-purchase/{pid}'
    original=json.loads(request(path,200,cookie=cookie)[0]);e=original['entry']
    change=dict(request_key='metadata-http-qa',purchase_id=pid,expected_revision=e['revision'],description=e['description'],amount=format(e['cents']/100,'.2f'),day=e['realized_day'],state='confirmed',installments=original['installments'],first_installment=original['first_installment'],invoice_month=original['allocations'][0]['due'][:7],category_id=e['category_id'],contact_id=contact,payment_method_id=method)
    q=json.loads(request(own+'/card-purchase-edit-preview',200,change,cookie)[0]);command=dict(change,expected_signature=q['signature'],confirm_limit_exceeded=False)
    real_write=CardPurchaseEdits._write;write_calls=[0]
    def fail_after_write(self,*args,**kwargs):
        real_write(self,*args,**kwargs);write_calls[0]+=1
        raise ValueError('Falha fictícia após gravação para conferir rollback')
    with patch.object(CardPurchaseEdits,'_write',fail_after_write):request(own+'/card-purchase-edit',400,command,cookie)
    assert write_calls[0]==1
    assert json.loads(request(path,200,cookie=cookie)[0])==original
    request(own+'/card-purchase-edit',200,command,cookie)
    edited=json.loads(request(path,200,cookie=cookie)[0]);assert (edited['entry']['contact_id'],edited['entry']['payment_method_id'])==(contact,method)
    modelrow=['','04/11/2026','-1,11','Compra contato spreadsheet QA','Cartão fatura QA','','Titular','','','Contato importado QA','','','Meio importado QA','','','','']
    imported=dict(model,source='modelo-metadados',content=b64encode((header+'\n'+';'.join(modelrow)+'\n').encode()).decode())
    import_once(imported)
    report=json.loads(request(own+f'/card-statement/{cid}',200,cookie=cookie,query='month=2026-12')[0]);item=next(r for r in report['rows'] if r['description']=='Compra contato spreadsheet QA')
    assert (item['contact_id'],item['payment_method_id'])==(contact,method)
    assert report['summary']['purchase_cents']==2412
    assert json.loads(request(own+'/accounts',200,cookie=cookie)[0])[0]['cents']==before
    print('APROVADO: HTTP de contato/meio e importação de planilha com vínculos, rollback após gravação, repetição sem resíduo e banco preservado.')

    # Export27 usaConta para cartão principal eCartão para portador, igual ao modelo17.
    member_data=dict(request_key='member-export-qa',card_id=cid,name='Portadora QA',kind='dependent',active=True,expected_revision=0)
    member=json.loads(request(own+'/card-member-save',201,member_data,cookie)[0])
    export=['']*len(SpreadsheetImport.HEADERS)
    for key,value in {'Tipo':'Despesa','Status':'Confirmado','Data prevista':'05/11/2026','Data efetiva':'05/11/2026','Valor previsto':'-11,22','Valor efetivo':'-11,22','Descrição':'Compra export Açougue QA','Conta':'Cartão fatura QA','Cartão':'Portadora QA','Repetição':'Mensal','ID Único':'export27-qa'}.items():export[SpreadsheetImport.HEADERS.index(key)]=value
    text=__import__('io').StringIO(newline='');writer=csv.writer(text,delimiter=';');writer.writerow(SpreadsheetImport.HEADERS);writer.writerow(export)
    source=dict(filename='exportacao-legada-27.csv',content=b64encode(text.getvalue().encode('cp1252')).decode(),source='exportacao-legada-27-qa',default_invoice_month='2026-12')
    quote=import_once(source);assert quote['rows'][0]['installments']==1 and quote['rows'][0]['cents']==1122
    report=json.loads(request(own+f'/card-statement/{cid}',200,cookie=cookie,query='month=2026-12')[0]);item=next(x for x in report['rows'] if x['description']=='Compra export Açougue QA')
    assert item['member_name']=='Portadora QA' and item['total']==1 and item['number']==1
    assert json.loads(request(own+'/accounts',200,cookie=cookie)[0])[0]['cents']==before
    invalid=dict(source,source='export-portador-ausente',content=b64encode(text.getvalue().replace('Portadora QA','Portadora ausente QA').encode('cp1252')).decode())
    preview=json.loads(request(own+'/imports/preview',200,invalid,cookie)[0]);assert any('Portador' in error for row in preview['rows'] for error in row['errors'])
    explicit=dict(source,source='export-quantidade-invalida',corrections=[dict(line=2,values={'parcelas':'0'})])
    preview=json.loads(request(own+'/imports/preview',200,explicit,cookie)[0]);assert preview['rows'][0]['errors']==['Informe a quantidade total de parcelas entre 1 e 1200.'] and preview['rows'][0]['error_field']=='installments'
    print('APROVADO: exportação CSV em Windows-1252 vincula portador ao cartão principal,assume1 sem inventar série,reenvio idempotente,fatura única e banco preservado; portador ausente/quantidade inválida recusados.')

    # Novo contrato: mínimo bancário sem opcionais não cria vínculos/cadastros.
    headers=['Tipo','Status','Data prevista','Valor previsto','Conta','Categoria','Contato','Forma']
    values=['Despesa','Previsto','07/11/2026','-3,21','Banco QA','Categoria ausente QA','Contato ausente QA','Meio ausente QA']
    text=__import__('io').StringIO(newline='');writer=csv.writer(text,delimiter=';');writer.writerow(headers);writer.writerow(values)
    minimal=dict(filename='obrigatorios-qa.csv',content=b64encode(text.getvalue().encode()).decode(),source='obrigatorios-http-qa')
    prior_balance=json.loads(request(own+'/accounts',200,cookie=cookie)[0])[0]['cents']
    report=json.loads(request(own+'/imports/preview',200,minimal,cookie)[0]);line=report['rows'][0]
    assert not line['errors'] and line['planned'],line
    assert sum('sem vínculo' in n for n in line['notices'])==3,line
    assert not line['contact'] and not line['method'] and not line['classification']
    command=dict(preview_id=report['preview_id'],lines=[2],allow_duplicates=False)
    outcome=json.loads(request(own+'/imports/commit',201,command,cookie)[0])
    assert json.loads(request(own+'/imports/commit',201,command,cookie)[0])==outcome
    assert json.loads(request(own+'/accounts',200,cookie=cookie)[0])[0]['cents']==prior_balance
    print('APROVADO: obrigatórios mínimosHTTP SQLCipher,opcionais divergentes sem bloqueio,Previsto sem alterar saldo e reenvio idempotente.')

    auto=dict(payload,source='auto-line-override-qa',corrections=[dict(line=2,values={'mes_fatura':''})])
    quote=json.loads(request(own+'/imports/preview',200,auto,cookie)[0]);line=quote['rows'][0]
    assert not line['errors'] and any('2026-11-20' in n for n in line['notices']),line
    print('APROVADO: fatura automática por linha prevalece sobre seleção global;purchase_id distinto de movimento bancário importado sem adotar a transferência.')

    from datetime import datetime
    from openpyxl import Workbook
    columns = ['Data','Descrição','Tipo','Valor','Conta','Cartão','Status','Venc. Fatura']
    def entry_file(values, *, xlsx=False, **selection):
        if xlsx:
            doc = Workbook()
            doc.active.title = 'Lancamentos'
            doc.active.append(columns)
            doc.active.append(values)
            buf = BytesIO()
            doc.save(buf)
            name, raw = 'modelo.xlsx', buf.getvalue()
        else:
            buf = __import__('io').StringIO()
            out = csv.writer(buf, delimiter=';')
            out.writerow(columns)
            out.writerow(values)
            name, raw = 'modelo.csv', buf.getvalue().encode('utf-8')
        return dict(filename=name, content=b64encode(raw).decode(), source='modelo-fatura-nova', **selection)

    current_preview = {}
    def entry_preview(data):
        if 'id' in current_preview:
            data = dict(data, previous_preview=current_preview['id'])
        result = json.loads(request(own+'/imports/preview',200,data,cookie)[0])
        current_preview['id'] = result['preview_id']
        return result

    data = ['05/11/2026','Compra modelo fatura QA','Despesa','13,48','','Cartão fatura QA',
            'Realizado','20/01/27']
    excel = list(data)
    excel[-1] = datetime(2027,1,20,13,30)
    for values,xlsx in ((data,False),(excel,True)):
        source = entry_file(values,xlsx=xlsx)
        line = entry_preview(source)['rows'][0]
        assert not line['errors'] and line['invoice_due']=='2027-01-20',line
        conflict = dict(source,default_card_id=cid,default_invoice_month='2026-12')
        mismatched = entry_preview(conflict)['rows'][0]
        assert mismatched.get('error_field')=='invoice_month' and mismatched['raw']['mes_fatura']=='2027-01',mismatched
        fixed = entry_preview(dict(conflict,corrections=[dict(line=2,values={'mes_fatura':'2026-12'})]))['rows'][0]
        assert not fixed['errors'] and fixed['invoice_due']=='2026-12-20',fixed
    invalid_due = list(data)
    invalid_due[-1] = '31/02/2027'
    invalid_file = entry_file(invalid_due)
    assert entry_preview(invalid_file)['rows'][0]['error_field']=='invoice_month'
    fixed = entry_preview(dict(invalid_file, corrections=[dict(line=2,values={'mes_fatura':'2026-12'})]))['rows'][0]
    assert not fixed['errors'] and fixed['invoice_due']=='2026-12-20',fixed
    print('APROVADO: Venc. Fatura do modelo atual preservado em XLSX e CSV; conflito e erro indicam a competência; correção explícita funciona.')

    missing = list(data)
    missing[5] = ''
    bare = entry_file(missing)
    assert entry_preview(bare)['rows'][0]['error_field']=='account_id'
    bank_choice = entry_preview(dict(bare,default_account_id=bank))['rows'][0]
    assert not bank_choice['errors'] and bank_choice['account']=='Banco QA' and not bank_choice['card_id'],bank_choice
    card_choice = entry_preview(dict(bare,default_card_id=cid))['rows'][0]
    assert not card_choice['errors'] and card_choice['card_id']==cid and card_choice['invoice_due']=='2027-01-20',card_choice
    assert json.loads(request(own+'/accounts',200,cookie=cookie)[0])[0]['cents']==prior_balance
    print('APROVADO: destino em branco usa banco ou cartão escolhido; sem escolha a prévia indica o campo e nenhuma linha é gravada.')

    rounding = list(data)
    rounding[3] = '1,2,3'
    error_file = entry_file(rounding)
    bad_amount = entry_preview(error_file)['rows'][0]
    assert bad_amount['error_field']=='amount' and 'arredonda' in bad_amount['errors'][0],bad_amount
    corrected_amount = entry_preview(dict(error_file,
        corrections=[dict(line=2,values={'valor':'-13,485'})]))['rows'][0]
    assert not corrected_amount['errors'] and corrected_amount['cents']==1349,corrected_amount
    print('APROVADO: erro aponta o valor, explica arredondamento e permite corrigir com mais de duas casas.')

    def legacy_excel(name):
        file = Path(__file__).parent/'tests'/'fixtures'/name
        return dict(filename=name,content=b64encode(file.read_bytes()).decode(),source='excel97-qa')

    xls = legacy_excel('planilha-ficticia.xls')
    xls_line = entry_preview(xls)['rows'][0]
    assert not xls_line['errors'] and xls_line['day']=='2026-11-05' and xls_line['cents']==1349,xls_line
    assert xls_line['description']=='Ação fictícia' and xls_line['kind']=='expense',xls_line
    xp_xls = entry_preview(dict(legacy_excel('xp-ficticio.xls'),default_account_id=bank))['rows'][0]
    assert not xp_xls['errors'] and xp_xls['line']==4 and xp_xls['day']=='2026-11-05' and xp_xls['cents']==2512,xp_xls
    rejected,_ = request(own+'/imports/preview',400,legacy_excel('formula-ficticia.xls'),cookie)
    assert 'fórmulas' in json.loads(rejected)['error']
    request(own+'/imports/preview',400,dict(xls,filename='planilha-ficticia.xlsm'),cookie)
    request(own+'/imports/preview',400,dict(xls,filename='planilha-ficticia.xlsx'),cookie)
    request(own+'/imports/preview',400,dict(xls,content=b64encode(b'arquivo sem assinatura').decode()),cookie)
    assert json.loads(request(own+'/accounts',200,cookie=cookie)[0])[0]['cents']==prior_balance
    to_save = entry_preview(xls)
    command = dict(preview_id=to_save['preview_id'],lines=[2],allow_duplicates=False)
    receipt = request(own+'/imports/commit',201,command,cookie)[0]
    assert request(own+'/imports/commit',201,command,cookie)[0]==receipt
    bank_after = next(row for row in json.loads(request(own+'/accounts',200,cookie=cookie)[0]) if row['id']==bank)
    assert bank_after['cents']==prior_balance-1349,bank_after
    print('APROVADO: Excel .xls 97–2003 com data, hora, acentos e centavos, extrato XP, fórmula bloqueada e commit idempotente.')

    mixed = list(data)
    mixed[1] = 'Destino ambíguo fictício QA'
    mixed[4] = 'Banco QA'
    both = entry_file(mixed,default_account_id=bank)
    blocked = entry_preview(both)['rows'][0]
    assert blocked.get('error_field')=='account_id' and not blocked['raw']['conta'],blocked
    assert any('Banco QA' in note and 'Cartão fatura QA' in note for note in blocked['notices']),blocked
    corrected = [{'line':2,'values':{'conta':'Banco QA'}}]
    to_bank = entry_preview(dict(both,corrections=corrected))['rows'][0]
    assert not to_bank['errors'] and to_bank['account']=='Banco QA' and not to_bank['card_id'],to_bank
    corrected[0]['values']['conta']='Cartão fatura QA'
    to_card = entry_preview(dict(both,corrections=corrected,default_card_id=cid))['rows'][0]
    assert not to_card['errors'] and to_card['card_id']==cid and to_card['invoice_due']=='2027-01-20',to_card
    assert next(row for row in json.loads(request(own+'/accounts',200,cookie=cookie)[0]) if row['id']==bank)==bank_after
    print('APROVADO: linha com Conta e Cartão exige escolha explícita e aceita corrigir para qualquer dos destinos na prévia.')

    # A prévia e o comando passam pelas mesmas rotas da interface; a base é exclusiva deste teste.
    def invoice_total():
        result=json.loads(request(own+f'/card-statement/{cid}',200,cookie=cookie,query='month=2026-12')[0])
        return result['summary']['purchase_cents']

    baseline=invoice_total()
    def bank_balance():
        return next(r['cents'] for r in json.loads(request(own+'/accounts',200,cookie=cookie)[0]) if r['id']==bank)
    balance_before_undo=bank_balance()
    file_data=dict(payload,filename='fatura-desfazer.csv',source='fatura-desfazer-qa',content=b64encode(
        b'data;tipo;descricao;valor;id_externo\n03/11/2026;despesa;Teste A;11,77;undo-A\n'
        b'04/11/2026;despesa;Teste B;33,44;undo-B\n').decode(),
        corrections=[dict(line=line,values={'estado':'confirmado','registro':'realizado'}) for line in (2,3)])
    uploaded=import_once(file_data)
    batch=uploaded['preview_id']
    assert invoice_total()==baseline+4521
    preview_command=dict(batch_id=batch,request_key='qa-preview-undo-card')
    previous=json.loads(request(own+'/import-undo-preview',200,preview_command,cookie)[0])
    assert [r['group'] for r in previous['items']]==['intact','intact'],previous
    undo_command=dict(batch_id=batch,request_key='qa-undo-invoice-batch',expected_signature=previous['signature'],include_edited=False)
    removed=json.loads(request(own+'/import-undo',201,undo_command,cookie)[0])
    assert removed==json.loads(request(own+'/import-undo',201,undo_command,cookie)[0])
    assert removed['removed']==2 and invoice_total()==baseline
    reviewed=json.loads(request(own+'/import-undo-preview',200,dict(preview_command,request_key='qa-review-removed-card'),cookie)[0])
    assert [r['group'] for r in reviewed['items']]==['undone','undone'] and not reviewed['restorable']
    print('APROVADO: desfazer a importação de duas compras de cartão restaura a fatura e mantém o recibo no reenvio.')

    fresh=json.loads(request(own+'/imports/preview',200,file_data,cookie)[0])
    assert fresh['preview_id']!=batch
    assert not any(r['errors'] for r in fresh['rows'])
    command=dict(preview_id=fresh['preview_id'],lines=[2,3],allow_duplicates=any(r['duplicates'] for r in fresh['rows']))
    receipt=request(own+'/imports/commit',201,command,cookie)[0]
    assert request(own+'/imports/commit',201,command,cookie)[0]==receipt
    assert invoice_total()==baseline+4521
    assert bank_balance()==balance_before_undo
    print('APROVADO: reimportar o mesmo arquivo recompõe exatamente os R$ 45,21 da fatura.')
