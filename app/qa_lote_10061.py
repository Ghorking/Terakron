"""Validate the ten final import corrections against an isolated HTTP workspace."""
from pathlib import Path

reference = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup = reference.read_text(encoding='utf-8').split('    edit_card = dict(', 1)[0]
cases = '''
    def content(name, raw, **options):
        return dict(filename=name, source=name, content=b64encode(raw).decode()) | options

    def ofx_file(body, card_statement=False):
        enclosing = 'CCSTMTRS' if card_statement else 'STMTRS'
        origin = 'CCACCTFROM' if card_statement else 'BANKACCTFROM'
        return (f'<OFX><{enclosing}><CURDEF>BRL<{origin}><BANKID>237<ACCTID>fixture</{origin}>'
                f'<BANKTRANLIST>{body}</BANKTRANLIST></{enclosing}></OFX>')

    def movement(kind, amount, identity, description='Descrição fictícia'):
        return (f'<STMTTRN><TRNTYPE>{kind}<DTPOSTED>20261005<TRNAMT>{amount}'
                f'<FITID>{identity}<NAME>{description}</STMTTRN>')

    def preview(upload, **options):
        return post('/imports/preview',200,**upload,**options)

    card_rows = movement('PAYMENT','-30','pay','Crédito QA do emissor') + movement('DEBIT','-12','buy')
    payments = preview(content('payment.ofx',ofx_file(card_rows,True).encode()),
                       default_card_id=card,default_invoice_month='2026-10')['rows']
    assert payments[0]['errors'] and 'pagamento de fatura' in payments[0]['errors'][0],payments
    assert payments[1]['errors']==[] and payments[1]['cents']==1200,payments
    print('OK 1: OFX separa PAYMENT negativo de compra.')

    extra = movement('DEBIT','-1.235','decimal') + movement('CREDIT','1.235','decimal2')
    decimals=preview(content('centavos.ofx',ofx_file(extra).encode()),default_account_id=bank)['rows']
    assert [(r['kind'],r['cents'],r['errors']) for r in decimals]==[('expense',124,[]),('income',124,[])],decimals
    assert all(any('arredondado' in note for note in r['notices']) for r in decimals),decimals
    print('OK 2: OFX arredonda casas excedentes sem inverter a natureza.')

    description='Serviço elétrico QA'
    encoded=ofx_file(movement('DEBIT','-1','unicode',description))
    for bom, codec in ((bytes.fromhex('fffe'),'utf-16-le'),(bytes.fromhex('feff'),'utf-16-be')):
        rows=preview(content('unicode.ofx',bom+encoded.encode(codec)),default_account_id=bank)['rows']
        assert rows[0]['errors']==[] and rows[0]['description']==description,rows
    print('OK 3: OFX UTF-16 com BOM conserva acentos nos dois formatos.')

    compact=[('data','descricao','tipo','valor','conta'),('05/10/2026','Declaração QA','despesa','5,10','Banco QA')]
    declared=preview(content('separador.csv',b'sep=;'+bytes([13,10])+csv_data(compact)))['rows']
    assert [(r['line'],r['errors'],r['cents']) for r in declared]==[(3,[],510)],declared
    print('OK 4: CSV com declaração sep= importa e conserva o número da linha.')

    xp_invoice = [
        ('Fatura de demonstração\\nOutubro 2026',),
        ('Data','Estabelecimento','Portador','Valor','Parcela'),
        ('05/10/2026','Mercado da Praça\\nFilial fictícia','Titular','15,50','-'),
        ('06/10/2026','Outra loja QA','Titular','38,90','-'),
    ]
    multiline = preview(content('fatura-xp-multilinha.csv', b'sep=;\\r\\n'+csv_data(xp_invoice)),
                        default_card_id=card,default_invoice_month='2026-10')
    assert [(r['line'],r['errors'],r['cents']) for r in multiline['rows']]==[(5,[],1550),(7,[],3890)],multiline
    assert multiline['rows'][0]['description']=='Mercado da Praça Filial fictícia',multiline
    print('APROVADO: prévia de CSV nativo da XP mantém linhas físicas após títulos e descrições multilinha.')

    simple=preview(content('origem.xlsx',xlsx_data(compact,'Extrato de outubro')))['rows']
    assert simple[0]['errors']==[] and simple[0]['cents']==510,simple
    print('OK 5: Excel reconhece cabeçalho simples em aba com nome livre.')

    from io import BytesIO
    from openpyxl import Workbook
    workbook = Workbook()
    workbook.active.title = 'Lancamentos'
    workbook.active.append(['Instruções da planilha fictícia'])
    sheet = workbook.create_sheet('Fatura outubro')
    card_entries = [('Data','Descrição','Tipo','Valor','Cartão','Titular','Status'),
                    ('09/10/2026','Compra da aba com dados QA','Despesa',58.25,'Cartão QA','Titular','Realizado')]
    for entry in card_entries:
        sheet.append(entry)
    stream = BytesIO()
    workbook.save(stream)
    checked = preview(content('selecao-pelo-cabecalho.xlsx',stream.getvalue()),default_invoice_month='2026-10')
    assert [(r['line'],r['card_id'],r['cents'],r['errors']) for r in checked['rows']]==[(2,card,5825,[])],checked
    alternate = workbook.create_sheet('Outra fatura')
    for entry in card_entries:
        alternate.append(entry)
    stream = BytesIO()
    workbook.save(stream)
    workbook.close()
    refused = post('/imports/preview',400,**content('abas-ambiguas.xlsx',stream.getvalue()))
    assert 'mais de uma aba com lançamentos' in refused['error'],refused
    print('APROVADO: cabeçalho da única aba de fatura prevalece sobre aba Lancamentos sem dados. Duas abas continuam exigindo separação.')

    accents=[('Data','Descricao','Tipo','Valor','Cartao','Titular','Status'),
             ('06/10/2026','Fatura sem acentos QA','despesa','13,74','Cartão QA','Titular','Realizado')]
    unaccented=preview(payload('cabecalhos-qa','csv',accents))['rows']
    assert unaccented[0]['errors']==[] and unaccented[0]['card_id']==card and not unaccented[0]['planned'],unaccented
    try:
        ImportFiles.read('duplicado.csv',b64encode(csv_data([(*accents[0],'Descrição'),(*accents[1],'Outra')])).decode())
    except ValueError:
        pass
    else:
        raise AssertionError('Cabeçalhos equivalentes repetidos foram aceitos.')
    print('OK 6: modelo reconhece cabeçalhos sem acentos e rejeita aliases duplicados.')

    timeline=[('Data','Descrição','Tipo','Valor','Conta','Status','Data prevista'),
              ('09/10/2026','Já realizado QA','receita','22','Banco QA','Realizado','02/10/2026'),
              ('10/10/2026','Ainda previsto QA','receita','33','Banco QA','Previsto','16/10/2026')]
    scheduled=preview(payload('data-prevista-qa','xlsx',timeline))
    actual,planned=scheduled['rows']
    assert actual['day']=='2026-10-09' and actual['raw']['data_prevista']=='02/10/2026' and not actual['errors'],actual
    assert planned['day']=='2026-10-16' and planned['planned'] and not planned['errors'],planned
    post('/imports/commit',201,preview_id=scheduled['preview_id'],lines=[2,3],allow_duplicates=False)
    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,_):
        saved=dict((text,(expected,realized)) for text,expected,realized in db.execute(
            'SELECT description,expected_day,realized_day FROM lifecycle_entries WHERE description IN (?,?)',
            ('Já realizado QA','Ainda previsto QA')))
    assert saved=={'Já realizado QA':('2026-10-02','2026-10-09'),'Ainda previsto QA':('2026-10-16',None)},saved
    print('OK 7: Data prevista explícita vai ao banco de dados e não sobrescreve a efetiva.')

    serial=to_excel(date(2026,10,7))
    rows=preview(payload('serial-qa','xlsx',[compact[0],(serial+0.5,'Excel serial QA','receita',serial,'Banco QA')]))['rows']
    assert rows[0]['errors']==[] and rows[0]['day']=='2026-10-07' and rows[0]['cents']==int(serial*100),rows
    print('OK 8: número de série é data apenas nas colunas de data do Excel.')

    balance=[('Data','Histórico','Documento','Valor','Saldo'),
             ('01/10/2026','Saldo','','230,00','230,00'),('03/10/2026','Recebimento QA','7','30,00','260,00')]
    entries=preview(payload('saldo-qa','csv',balance),default_account_id=bank)['rows']
    assert [(r['line'],r['cents'],r['errors']) for r in entries]==[(3,3000,[])],entries
    inconsistent=[balance[0],('01/10/2026','Saldo','','231,00','230,00'),balance[2]]
    error=post('/imports/preview',400,**payload('saldo-divergente-qa','csv',inconsistent),default_account_id=bank)
    assert 'total ou saldo' in error['error'],error
    print('OK 9: saldo de referência não vira lançamento e divergência é sinalizada.')

    month=[('Data','Descrição','Tipo','Valor','Cartão','Mês da fatura','Venc. Fatura'),
           ('05/10/2026','Competência explícita QA','despesa','15','Cartão QA','11/26',''),
           ('06/10/2026','Competências conflitantes QA','despesa','17','Cartão QA','11/26','20/10/26')]
    months=preview(payload('competencia-qa','xlsx',month))['rows']
    assert months[0]['errors']==[] and months[0]['invoice_due']=='2026-11-20',months[0]
    assert months[1]['error_field']=='invoice_month' and 'divergente' in months[1]['errors'][0],months[1]
    print('OK 10: competência em Mês da fatura aceita ano curto e detecta conflito com o vencimento.')

    from spreadsheet_import import SpreadsheetImport
    headers=SpreadsheetImport.HEADERS
    def statement_row(**values):
        return tuple(values.get(header,'') for header in headers)
    transaction={'Tipo':'Despesa','Status':'Realizado','Data prevista':'06/10/2026',
                 'Valor previsto':'-24,90','Conta':'Cartão QA','Cartão':'Titular'}
    invoice=[headers,
             statement_row(**(transaction|{'Descrição':'Compra original QA','Venc. Fatura':'20/11/2026','ID Único':'fixture-1'})),
             statement_row(**(transaction|{'Descrição':'Compra para revisar QA','Venc. Fatura':'31/11/2026','ID Único':'fixture-2'}))]
    prior_preview=None
    for extension in ('xlsx','csv'):
        statement=payload('extrato-com-27-colunas-qa',extension,invoice)
        checked=preview(statement,**({'previous_preview':prior_preview} if prior_preview else {}))
        rows=checked['rows']
        assert rows[0]['errors']==[] and rows[0]['invoice_due']=='2026-11-20',rows[0]
        assert rows[1]['error_field']=='invoice_month',rows[1]
        conflicting=preview(statement,default_card_id=card,default_invoice_month='2026-10',previous_preview=checked['preview_id'])
        conflict=conflicting['rows'][0]
        assert conflict['error_field']=='invoice_month' and 'difere' in conflict['errors'][0],conflict
        reviewed=preview(statement,previous_preview=conflicting['preview_id'],corrections=[dict(line=3,values={'mes_fatura':'2026-12'})])
        prior_preview=reviewed['preview_id']
        corrected=reviewed['rows'][1]
        assert not corrected['errors'] and corrected['invoice_due']=='2026-12-20',corrected
    print('APROVADO: fatura do arquivo original de 27 colunas é preservada em CSV e XLSX, com divergência ou vencimento inválido em revisão.')

    model_headers=SpreadsheetImport.MODEL_HEADERS
    def legacy_row(description,value):
        cells={'Data':'06/10/2026','Descrição':description,'Valor':value,'Conta':'Banco QA'}
        return tuple(cells.get(header,'') for header in model_headers)
    legacy=[model_headers,legacy_row('Saída com moeda QA','−R$ 1.234,56'),
            legacy_row('Entrada com moeda QA','R$ 345,67'),legacy_row('Moeda diferente QA','USD 10,00')]
    stream=StringIO(newline='')
    csv.writer(stream,delimiter=';').writerows(legacy)
    for upload in (payload('planilha-dezassete-qa','xlsx',legacy),
                   content('planilha-dezassete-qa.csv',stream.getvalue().encode('utf-8-sig'))):
        checked=preview(upload,previous_preview=prior_preview)
        prior_preview=checked['preview_id']
        rows=checked['rows']
        assert [(row['kind'],row['cents'],row['planned'],row['errors']) for row in rows[:2]]==[
            ('expense',123456,True,[]),('income',34567,True,[])],rows
        assert rows[2]['error_field']=='amount',rows[2]
    print('APROVADO: coluna Valor do modelo de 17 colunas aceita texto em reais e sinal preservado; outra moeda fica em revisão.')
'''
exec(compile(setup + cases, str(reference) + '+lote_10061', 'exec'))
