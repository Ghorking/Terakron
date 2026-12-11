"""Native import regression with invented amounts, names, and account identifiers."""
from base64 import b64encode
import csv
from io import BytesIO, StringIO
from datetime import date
import json
import os
import re
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory

import serve_beta_guests as service
from beta_registration import BetaRegistration
from beta_invites import BetaInvites
from file_imports import ImportFiles
from ofx_import import OFXImport
from openpyxl import Workbook
from openpyxl.utils.datetime import to_excel
from xls_import import is_static_picture


STATEMENT = [
    ('Extrato de conta corrente',),
    ('Data', 'Histórico', 'Docto.', 'Crédito (R$)', 'Débito (R$)', 'Saldo (R$)'),
    ('05/01/2026', 'SALDO ANTERIOR', '', '', '', '1.000,00'),
    ('05/01/2026', 'Rendimento QA', '7', '1.234,56', '', '2.234,56'),
    ('', 'Total do Dia', '', '1.234,56', '', ''),
    ('06/01/2026', 'Débito QA', '8', '', '-23,45', '2.211,11'),
    ('', 'Total', '', '1.234,56', '-23,45', '2.211,11'),
    ('07/01/2026', 'Agendamento', '9', '', '-42,22', ''),
]
BRADESCO_CONTACTS = [
    STATEMENT[1],
    ('05/03/2026', 'Pix Recebido', '1', '53,21', '', '1.053,21'),
    ('', 'Remet.Casa Exemplo', '', '', '', ''),
    ('06/03/2026', 'Pix Automático', '2', '', '-18,75', '1.034,46'),
    ('', 'Des: Fornecedor Novo QA 06/03', '', '', '', ''),
    ('07/03/2026', 'TED Dif.titul', '3', '', '-51,40', '983,06'),
    ('', 'Dest. Destino Outro QA', '', '', '', ''),
    ('08/03/2026', 'Pagto Cobranca', '4', '', '-10,50', '972,56'),
    ('', 'Total Express QA', '', '', '', ''),
    ('09/03/2026', 'Compra Visa', '5', '', '-15,40', '957,16'),
    (),
    ('', 'Loja de outra linha QA', '', '', '', ''),
    ('10/03/2026', 'Conta Luz', '6', '', '-43,58', '913,58'),
    ('', 'TEXTO COM DOCUMENTO QA', '654', '', '', ''),
    ('11/03/2026', 'Conta Gás', '7', '', '-20,37', '893,21'),
    ('', 'Companhia de Gás QA', '', '', '', ''),
    ('12/03/2026', 'Pix Recebido', '8', '11,37', '', '904,58'),
    ('', 'Rem: Outra Pessoa QA 12/03', '', '', '', ''),
    ('', 'Total', '', '', '', '904,58'),
    ('13/03/2026', 'Agendamento', '10', '', '-42,22', ''),
]
INVOICE = [
    ('Fatura',),
    ('PESSOA FICTICIA - 9001',),
    ('Data', 'Histórico', '', 'Valor (US$)', 'Valor (R$)'),
    ('20/12', 'Compra QA', '', '0,00', '17,32'),
    ('21/12', 'PAGAMENTO', '', '0,00', '-5,00'),
    ('21/12', 'SALDO ANTERIOR', '', '0,00', '1.000,00'),
    ('OUTRO PORTADOR - 9002',),
    ('Data', 'Histórico', '', 'Valor (US$)', 'Valor (R$)'),
    ('05/01', 'Compra exterior QA', '', '14,00', '60,00'),
    ('Total da fatura em Real:', '', '', '', '1.000,00'),
    ('Resumo', 'Reais', '', '', '1.000,00'),
]


def csv_data(rows, delimiter=';'):
    data = StringIO(newline='')
    csv.writer(data, delimiter=delimiter).writerows(rows)
    return data.getvalue().encode('cp1252')


def xlsx_data(rows, title=None):
    book = Workbook()
    if title:
        book.active.title = title
    for row in rows:
        book.active.append(row)
    with BytesIO() as data:
        book.save(data)
        return data.getvalue()


def payload(kind, extension, rows):
    data = xlsx_data(rows) if extension == 'xlsx' else csv_data(rows)
    return dict(filename=f'{kind}.{extension}', content=b64encode(data).decode(), source=kind)


def parsed(data):
    return ImportFiles.read(data['filename'], data['content'])[1]

def read_bytes(name, content):
    return ImportFiles.read(name, b64encode(content).decode())[1]

named_statement = read_bytes('declaracao.xlsx', xlsx_data(STATEMENT, 'Lancamentos'))
assert len(named_statement)==2 and named_statement[0][1]['valor']=='1234.56'
xp_header = ('','Movimentação','Liquidação','Lançamento','','Valor (R$)','Saldo (R$)')
xp_rows = [('Extrato da conta',), xp_header,
           ('',date(2026,1,2),date(2026,1,5),'Liquidação QA','', 10, 100),
           ('','Lançamentos futuros'), xp_header,
           ('',date(2026,1,12),date(2026,1,15),'Futuro QA','',-50, 50)]
xp = read_bytes('xp.xlsx',xlsx_data(xp_rows))
assert len(xp)==1 and xp[0][1]['data'].date()==date(2026,1,5) and xp[0][1]['valor']=='10.00'
xp_report=[('Movimentação','Liquidação','Lançamento','Valor (R$)','Saldo (R$)'),
           (date(2026,1,1),date(2026,1,1),'Saldo anterior','',100),
           (date(2026,1,2),date(2026,1,5),'Liquidação QA',-10,90),
           (None,None,'Saldo final','',90),('Lançamentos futuros',),
           (date(2026,1,3),date(2026,1,7),'Futuro QA',-33,57)]
for extension in ('csv','xlsx'):
    if extension=='csv':
        xp_csv=StringIO()
        csv.writer(xp_csv,delimiter=';').writerows(xp_report)
        data=xp_csv.getvalue().encode()
    else:
        data=xlsx_data(xp_report)
    verified=read_bytes('xp-saldos.'+extension,data)
    assert len(verified)==1 and verified[0][0]==3 and verified[0][1]['tipo']=='despesa'
    assert any('Os saldos declarados do extrato conferem' in notice for notice in verified[0][1]['_sheet_notices'])
print('PASS: classic XP statements reconcile explicit balances without including future rows')
ansi = read_bytes('ansi.csv','data;tipo;valor;descricao\n05/01/2026;despesa;10;Pão\n'.encode('cp1252'))
assert ansi[0][1]['descricao']=='Pão'
tab = read_bytes('tab.csv','data\ttipo\tvalor\tdescricao\n05/01/2026\tdespesa\t10\tPão\n'.encode('utf-16'))
assert tab[0][1]['descricao']=='Pão'
stub = read_bytes('opcionais.csv',b'data;tipo;valor;descricao;categoria;meio\n05/01/2026;despesa;10;Compra\n')
assert stub[0][1]['descricao']=='Compra' and stub[0][1]['categoria'] is None and stub[0][1]['meio'] is None
repeated_model=[('data','tipo','valor','descricao'),('05/01/2026','despesa','10,00','Compra QA'),
                ('data','tipo','valor','descricao'),('06/01/2026','receita','20,00','Outro lote QA')]
for extension in ('csv','xlsx'):
    if extension=='csv':
        buffer=StringIO()
        csv.writer(buffer,delimiter=';').writerows(repeated_model)
        raw=buffer.getvalue().encode()
    else:
        raw=xlsx_data(repeated_model,'Lancamentos')
    try:
        read_bytes('modelo-repetido.'+extension,raw)
    except ValueError as error:
        assert 'Linha 3' in str(error) and 'outro cabeçalho financeiro' in str(error)
    else:
        raise AssertionError('Tabela concatenada do modelo de importação foi aceita.')
print('PASS: the legacy CSV and Excel model reject concatenated tables before importing movements')
denominated = read_bytes('cabecalho.csv','Data;Histórico;Valor Crédito;Valor Débito;Saldo (R$)\n05/01/2026;Compra;0;50;100\n'.encode())
assert denominated[0][1]['tipo']=='despesa' and denominated[0][1]['valor']=='50.00'
prefaced = read_bytes('cabecalho.csv','Extrato de conta QA\n\nData;Valor;Identificador;Descrição\n05/01/2026;-40;10;Compra\n'.encode())
assert prefaced[0][0]==4 and prefaced[0][1]['valor']=='40.00'

itau_statement = [
    ('Extrato - período de janeiro de 2026',),
    ('Data','Lançamentos','Ag./Origem','Valor (R$)','Saldo (R$)'),
    ('05/01','SALDO ANTERIOR','','','1.000,00'),
    ('05/01','Agendamentos','0123','R$ 25,30','1.025,30'),
    ('06/01','Despesa fictícia','','3,25-','1.022,05'),
    ('Lançamentos futuros',),
    ('07/01','Débito futuro','','2,00-','1.020,05'),
]
itau_invoice = [
    ('Planilha fictícia',),
    ('','Data','Lançamento','Parcelamento','Valor','','','','','Número do Cartão'),
    ('',to_excel(date(2026,1,6)),'Compra do Itaú fictícia','2/4',17.32,'','','','','••1234'),
    ('',to_excel(date(2026,1,7)),'Pagamento da fatura','',-5,'','','','','••1234'),
]
regional_statements = {
    'Caixa': ('Data Mov.','Histórico','Nr. Doc.','Valor','Saldo'),
    'Banco do Brasil': ('Dt. movimento','Histórico','Documento','Valor','Saldo'),
    'Extrato bancário': ('Data','Histórico','Documento','Valor (R$)','Saldo (R$)'),
}
bb_header = ('Data','Lançamento','Detalhes','N° documento','Valor','Tipo Lançamento')
bb_rows = [
    bb_header,
    ('06/01/2026','Saldo anterior','','','500,00',''),
    ('06/01/2026','Crédito QA','Origem fictícia','001','80,00','Entrada'),
    ('07/01/2026','Débito QA','Fornecedor fictício','002','-23,45','Saída'),
    ('07/01/2026','Saldo do dia',' ',' ','556,55',' '),
    ('07/01/2026','Saldo','','','556,55',''),
]
bb_formats = {'csv':csv_data(bb_rows,delimiter=','),'xlsx':xlsx_data(bb_rows)}
for document_header in ('Nº documento','Número do documento'):
    variant = [(*bb_header[:3],document_header,*bb_header[4:]),*bb_rows[1:]]
    for suffix,content in [('csv',csv_data(variant,delimiter=',')),('xlsx',xlsx_data(variant))]:
        checked=read_bytes('bb-documento.'+suffix,content)
        assert [(row['_identified_bank'],row['tipo'],row['valor']) for _,row in checked]==[
            ('Banco do Brasil','receita','80.00'),('Banco do Brasil','despesa','23.45')]
for extension, content in bb_formats.items():
    records = read_bytes('extrato-bb.'+extension,content)
    assert [(line,row['descricao'],row['tipo'],row['valor']) for line,row in records]==[
        (3,'Crédito QA - Origem fictícia','receita','80.00'),
        (4,'Débito QA - Fornecedor fictício','despesa','23.45')]
    assert all(row['_identified_bank']=='Banco do Brasil' for _,row in records)
    divergent = read_bytes('bb-revisao.xlsx',xlsx_data([bb_header,
        ('07/01/2026','Crédito incoerente QA','','111','-5,00','Entrada'),
        ('08/01/2026','Sinal explícito incoerente QA','','112','+5,00','Saída'),
        ('09/01/2026','Valor sem direção QA','','113','5,00',''),
    ]))
    assert all(row.get('_sheet_error_field')=='kind' and not row['tipo'] for _,row in divergent)
for extension in ('csv','xlsx'):
    header = ('Dt. movimento','Histórico','Documento','Valor','D/C','Saldo','D/C')
    movement_rows = [
        ('05/03/2026','Compra QA','1',20,'D',80,'C'),
        ('06/03/2026','Entrada QA','2','20,00','C',60,'D'),
        ('07/03/2026','Débito assinado','3','(5,00)','D',65,'D'),
        ('08/03/2026','Crédito com sinal negativo','4','-5,00','C',70,'D'),
        ('09/03/2026','Débito com sinal positivo','5','R$ 5,00 C','D',75,'D'),
        ('10/03/2026','Indicador ausente','6',5,'',80,'D'),
        ('11/03/2026','Indicador desconhecido','7',5,'X',85,'D'),
        ('12/03/2026','Sem valor','8','','D',85,'D'),
        ('12/03/2026','Saldo final','','85,00','D','85,00','D'),
    ]
    movements = parsed(payload('extrato-marcadores',extension,[header,*movement_rows]))
    assert [(row['tipo'],row['valor']) for _,row in movements] == [
        ('despesa','20.00'),('receita','20.00'),('despesa','5.00'),
        ('','5.00'),('','5.00'),('','5.00'),('','5.00'),('','')],movements
    assert all(row.get('_sheet_error_field')=='kind' for _,row in movements[3:7])
    for qualified_header in (
            (*header[:4],'C/D valor',header[5],'C/D saldo'), header[:6]):
        records = parsed(payload('indicador-do-valor',extension,[qualified_header,movement_rows[0][:len(qualified_header)]]))
        assert records[0][1]['tipo']=='despesa',records
    typed=parsed(payload('extrato-direcao',extension,[
        ('Data','Descrição','Categoria','Tipo','Valor','Saldo'),
        ('05/01/2026','Compra teste','Compras','Saída','R$ 12,50',100),
        ('06/01/2026','Entrada teste','','Entrada','2,70',102.7),
        ('06/01/2026','Sinal conflitante','','Entrada','-1,00',101.7),
        ('07/01/2026','Tipo ambíguo','','Pix','1,00',102.7),
        ('08/01/2026','Tipo saída com indicador de crédito','','Saída','1,00 C',103.7)]))
    assert [(row['tipo'],row['valor']) for _,row in typed]==[
        ('despesa','12.50'),('receita','2.70'),('','1.00'),('','1.00'),('','1.00')],typed
    assert typed[0][1]['categoria']=='Compras'
    details=parsed(payload('extrato-detalhado',extension,[
        ('Data Lançamento','Histórico','Descrição','Valor','Saldo'),
        ('05/01/2026','Pix recebido','Exemplo de descrição','13,10',100),
        ('06/01/2026','Tarifa','','-5,20',94.80)]))
    assert [(row['descricao'],row['tipo']) for _,row in details]==[
        ('Exemplo de descrição','receita'),('Tarifa','despesa')],details
    records = parsed(payload('itau-extrato',extension,itau_statement))
    assert [(row['data'], row['tipo'], row['valor']) for _,row in records] == [
        ('05/01/2026','receita','25.30'), ('06/01/2026','despesa','3.25')]
    assert all('Itaú' in row['_sheet_notices'][0] for _,row in records)
    opening_report=[itau_statement[1],
        ('05/01/2026','SALDO ANTERIOR','','1.000,00 C','1.000,00'),
        ('06/01/2026','Despesa fictícia','','3,25 D','996,75')]
    reported=parsed(payload('extrato-abertura-em-valor',extension,opening_report))
    assert [(row['descricao'],row['valor']) for _,row in reported]==[('Despesa fictícia','3.25')],reported
    conflict=opening_report.copy()
    conflict[1]=('05/01/2026','SALDO ANTERIOR','','990,00','1.000,00')
    try:
        parsed(payload('extrato-abertura-divergente',extension,conflict))
    except ValueError as error:
        assert 'total ou saldo' in str(error),error
    else:
        raise AssertionError('Saldo anterior divergente foi aceito.')
    closing_report=opening_report+[
        ('06/01/2026','SALDO DO DIA','','996,75 C','996,75'),
        ('07/01/2026','Entrada fictícia','0027','12,00 C','1.008,75'),
        ('07/01/2026','SALDO FINAL','','1.008,75 C','1.008,75'),
    ]
    closing=parsed(payload('extrato-com-saldo-repetido',extension,closing_report))
    assert [(line,row['descricao'],row['valor']) for line,row in closing]==[
        (3,'Despesa fictícia','3.25'),(5,'Entrada fictícia','12.00')],closing
    unsafe=[*closing_report[:-1],('07/01/2026','SALDO FINAL','0099','1.008,75 C','1.008,75')]
    try:
        parsed(payload('extrato-com-saldo-e-documento',extension,unsafe))
    except ValueError as error:
        assert 'total ou saldo' in str(error),error
    else:
        raise AssertionError('Um saldo com documento de lançamento foi ignorado.')
    double_sign=parsed(payload('extrato-com-sinal-e-marcador',extension,[
        regional_statements['Banco do Brasil'],
        ('06/01/2026','Débito com marcador','5032','-R$ 12,50 D','105,21'),
        ('07/01/2026','Crédito com marcador','5033','+R$ 10,00 C','115,21'),
        ('07/01/2026','Sinal conflitante','5034','-R$ 3,55 C','118,76'),
    ]))
    assert [(row['tipo'],row['valor']) for _,row in double_sign]==[
        ('despesa','12.50'),('receita','10.00'),('','')],double_sign
    new_year = parsed(payload('extrato-virada-do-ano',extension,[
        ('Período do extrato: 29/12/2025 a 04/01/2026',),
        itau_statement[1],('31/12','Despesa em dezembro','0123','4,50 D','100,00'),
        ('02/01','Receita em janeiro','0123','10,00 C','110,00'),
        ('01/02','Fora do período','0123','5,00 D','105,00'),
    ]))
    assert [row['data'] for _,row in new_year]==['31/12/2025','02/01/2026','01/02'],new_year
    long_period = parsed(payload('extrato-ano-ambiguo',extension,[
        ('Período do extrato: 01/01/2025 a 04/01/2026',),
        itau_statement[1],('02/01','Mesmo dia em dois anos','0123','5,00 D','105,00'),
    ]))
    assert long_period[0][1]['data']=='02/01',long_period
    for bank_name, headers in regional_statements.items():
        records = parsed(payload('extrato',extension,[headers,
            ('05/01/2026','SALDO ANTERIOR','','','100,00'),
            ('05/01/2026','Crédito de teste','08','5,00 C','105,00'),
            ('06/01/2026','Débito de teste','09','4,77 D','100,23'),
            ('','Total','','0,23','100,23'),
        ]))
        assert [(row['tipo'],row['valor']) for _,row in records] == [('receita','5.00'), ('despesa','4.77')]
        assert bank_name in records[0][1]['_sheet_notices'][0]
itau_invoices = parsed(payload('itau-fatura','xlsx',itau_invoice))
assert itau_invoices[0][1]['data'].date() == date(2026,1,6)
assert itau_invoices[0][1]['valor'] == '17.32'
assert itau_invoices[1][1]['_invoice_non_purchase']
assert any('Parcela no arquivo: 2/4' in notice for notice in itau_invoices[0][1]['_sheet_notices'])
xp_invoice_sample = Path(__file__).parent/'tests/fixtures/amostra-sintetica-fatura-xp.csv'
xp_model_rows = list(csv.reader(xp_invoice_sample.read_text(encoding='utf8').splitlines(),delimiter=';'))
xp_xls_sample = xp_invoice_sample.with_name('fatura-xp-modelo-qa.xls')
xp_files = {'csv':xp_invoice_sample.read_bytes(),'xls':xp_xls_sample.read_bytes(),
            'xlsx':xlsx_data(xp_model_rows)}
for extension, example in xp_files.items():
    xp_invoices = read_bytes('xp-fatura.'+extension,example)
    assert [row['valor'] for _,row in xp_invoices]==['342.90','180.00','150.00','28.45','2150.00']
    assert xp_invoices[0][1]['cartao']=='NOME DO TITULAR'
    assert xp_invoices[2][1]['cartao']=='CARTAO ADICIONAL'
    assert any('2 de 5' in notice for notice in xp_invoices[2][1]['_sheet_notices'])
    assert [bool(row.get('_invoice_non_purchase')) for _,row in xp_invoices]==[False]*4+[True]
c6_invoices = parsed(payload('fatura-c6','csv',[
    ('Data de Compra','Nome no Cartão','Final do Cartão','Categoria','Descrição','Parcela',
     'Valor (em US$)','Cotação (em R$)','Valor (em R$)'),
    ('07/01/2026','Pessoa Exemplo','7421','Serviços','Compra fictícia','2/3','6','5,00','30,00'),
    ('09/01/2026','Pessoa Exemplo','7421','','Inclusão de Pagamento','Única','0','0','-120.50'),
]))
assert 'C6 Bank' in c6_invoices[0][1]['_sheet_notices'][0]
assert c6_invoices[0][1]['cartao']=='Pessoa Exemplo' and c6_invoices[0][1]['valor']=='30.00'
assert c6_invoices[1][1]['_invoice_non_purchase']
nubank_statement = read_bytes('nubank-extrato.csv',
    'Data,Valor,Identificador,Descrição\n05/01/2026,29.30,pix-exemplo,Pix recebido fictício\n'
    '06/01/2026,-15.10,debito-exemplo,Débito fictício\n'.encode())
assert [(row['tipo'],row['valor'],row['id_externo']) for _,row in nubank_statement] == [
    ('receita','29.30','pix-exemplo'), ('despesa','15.10','debito-exemplo')]
nubank_invoice = read_bytes('nubank-fatura.csv',
    b'date,title,amount\n2026-01-06,Compra QA,15.50\n2026-01-07,Pagamento recebido,-10.00\n')
assert [row['valor'] for _,row in nubank_invoice] == ['15.50','10.00']
assert nubank_invoice[1][1]['_invoice_non_purchase']
santander_style = read_bytes('fatura-por-estabelecimento.csv',(
    'Data;Estabelecimento;Cartão;Parcelas;Valor (R$)\n'
    '12/01/2026;Compra de teste;Way;10x R$ 99,90;R$ 999,00\n'
    '13/01/2026;Compra a conferir;Way;10x R$ 99,90;R$ 550,00\n').encode())
assert santander_style[0][1]['valor']=='99.90'
assert santander_style[1][1]['_sheet_error_field']=='amount'
inter_invoice=read_bytes('inter-fatura.csv',(
    'Data;Lançamento;Categoria;Tipo;Valor\n'
    '06/01/2026;Compra fictícia;Serviços QA;Compra;-R$ 25,50\n'
    '07/01/2026;Pagamento fictício;;Pagamento;R$ 100,00\n'
    '08/01/2026;Estorno fictício;;Estorno;R$ 15,00\n'
    '09/01/2026;Movimento desconhecido;;Outro;R$ 23,00\n').encode())
assert inter_invoice[0][1]['tipo']=='despesa' and inter_invoice[0][1]['valor']=='25.50'
assert inter_invoice[1][1]['_invoice_non_purchase'] and inter_invoice[2][1]['_invoice_non_purchase']
assert inter_invoice[3][1]['_sheet_error_field']=='kind'
mercado_pago_rows=[
    ('TRANSACTION_DATE','TRANSACTION_AMOUNT','SETTLEMENT_NET_AMOUNT','TRANSACTION_TYPE','SETTLEMENT_CURRENCY'),
    ('2026-01-06T23:50:30-04:00','79.00','70.15','SETTLEMENT','BRL'),
    ('2026-01-07T12:01:00-04:00','-79.00','-70.15','REFUND','BRL'),
]
for extension in ('csv','xlsx'):
    mercado_pago = parsed(payload('mercado-pago',extension,mercado_pago_rows))
    assert [(row['data'],row['tipo'],row['valor']) for _,row in mercado_pago]==[
        ('2026-01-06','receita','70.15'),('2026-01-07','despesa','70.15')]
    assert mercado_pago[0][1]['_identified_bank']=='Mercado Pago'

for extension in ('csv','xlsx'):
    statement = parsed(payload('extrato', extension, STATEMENT))
    assert [(n, r['tipo'],r['valor']) for n,r in statement] == [
        (4, 'receita', '1234.56'), (6, 'despesa', '23.45')
    ]
    invoice = parsed(payload('fatura', extension, INVOICE))
    assert [n for n,_ in invoice] == [4,5,9]
    assert [r['cartao'] for _,r in invoice] == ['PESSOA FICTICIA','PESSOA FICTICIA','OUTRO PORTADOR']
    assert invoice[1][1]['_invoice_non_purchase'] and invoice[2][1]['valor'] == '60.00'
    contacts = parsed(payload('extrato-com-contatos',extension,BRADESCO_CONTACTS))
    assert [(line,row['descricao'],row.get('pessoa')) for line,row in contacts] == [
        (2,'Pix Recebido','Casa Exemplo'),(4,'Pix Automático','Fornecedor Novo QA'),
        (6,'TED Dif.titul','Destino Outro QA'),(8,'Pagto Cobranca','Total Express QA'),
        (10,'Compra Visa',None),(13,'Conta Luz',None),(15,'Conta Gás','Companhia de Gás QA'),
        (17,'Pix Recebido','Outra Pessoa QA'),
    ]

oversized_table = payload('extrato','csv',[*STATEMENT[:6], *[()] * (ImportFiles.MAX_ROWS*5)])
try:
    parsed(oversized_table)
except ValueError as error:
    assert 'período menor' in str(error)
else:
    raise AssertionError('Relatório excessivo aceito.')

picture = b'\x15\x00\x12\x00\x08\x00' + bytes(16)
assert is_static_picture(picture + bytes(4))
assert is_static_picture(picture + bytes.fromhex('07000200ffff08000200000000000000'))
assert not is_static_picture(picture + bytes(4) + b'\x01')


def ofx(code):
    return f'''<OFX><STMTRS><CURDEF>BRL<BANKACCTFROM><BANKID>{code}<ACCTID>qa</BANKACCTFROM>
      <BANKTRANLIST><STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260106<TRNAMT>-23.45
      <FITID>qa-1<NAME>Débito QA</STMTTRN></BANKTRANLIST></STMTRS></OFX>'''.encode()


for code, name in {'077':'Inter','748':'Sicredi','756':'Sicoob'}.items():
    assert name in OFXImport.read(ofx(code))[0][1]['_sheet_notices'][0]

latin = '<?xml version="1.0" encoding="windows-1252"?>'+ofx('341').decode().replace('Débito QA','Débito\n de\t energia QA')
assert OFXImport.read(latin.encode('cp1252'))[0][1]['descricao']=='Débito de energia QA'
outside = ofx('341').replace(b'<BANKTRANLIST>',b'<BANKTRANLIST></BANKTRANLIST>').replace(b'</BANKTRANLIST></STMTRS>',b'</STMTRS>')
try:
    OFXImport.read(outside)
except ValueError as error:
    assert 'lista de lançamentos' in str(error)
else:
    raise AssertionError('Lançamento fora da lista do extrato foi aceito.')


with TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    state = root / 'state'
    state.mkdir()
    (root / 'beta-convidados.keys').write_bytes(token_bytes(64))
    service.STATE_ROOT = state
    os.environ.update(STATE_DIRECTORY=str(state), CREDENTIALS_DIRECTORY=str(root))
    app = service.create_app()
    email = 'importacao-nativa@example.invalid'
    password = 'DadosFicticiosQA4!'
    invite = BetaInvites(app.api.registration.identity).issue(email)
    app.api.registration.register(email=email, password=password, invite=invite,
                                  accepted_notice=BetaRegistration.NOTICE_VERSION)
    cookie = ''

    def request(path, status, data=None, *, raw=False, query=''):
        body = json.dumps(data).encode() if data is not None else b''
        env = {'HTTP_HOST':'terakron.com.br','HTTP_ORIGIN':'https://terakron.com.br',
               'HTTP_COOKIE':cookie,'wsgi.url_scheme':'https','PATH_INFO':path,
               'REQUEST_METHOD':'GET' if data is None else 'POST','QUERY_STRING':query,
               'CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(body)),
               'wsgi.input':BytesIO(body)}
        meta = []
        response = app(env, lambda status, headers: meta.append((int(status[:3]),dict(headers))))
        try:
            result = b''.join(response)
        finally:
            if closer := getattr(response, 'close', None):
                closer()
        assert meta[0][0] == status, (path, meta[0][0], result)
        return (result if raw else json.loads(result)), meta[0][1]

    logged, headers = request('/api/beta/login',200,dict(email=email,password=password))
    cookie = headers['Set-Cookie'].split(';')[0]
    workspace = '/api/workspaces/' + logged['workspace']

    def post(path, status, **data):
        return request(workspace + path, status, data)[0]

    bank = post('/accounts',201,request_key='native-bank-qa',name='Banco QA',amount='1000',
                initial_day='2025-01-01',account_type='unclassified')['id']
    card_data = dict(request_key='native-card-qa',name='Cartão QA',limit='1.234,56',
                     opening_due='',initial_balance='0',initial_day='2025-01-01',
                     payment_account_id=bank,closing_day=10,due_day=20,closing_policy='next')
    quote = post('/card-preview',200,**card_data)
    card = post('/cards',201,**(card_data | {'expected_signature':quote['signature']}))['card_id']
    time_columns=('data','descricao','tipo','valor','conta','data_prevista','estado','data_conferencia')
    times_rows=[time_columns,
                ('03/03/26 23:59:01','Data de texto Excel QA','Despesa','12,34','Banco QA',
                 '2026-03-03T06:12:00-03:00','conciliado','04/03/2026 08:15'),
                ('31/02/2026 09:10','Dia inválido QA','Despesa','5,00','Banco QA','','confirmado',''),
                ('03/03/2026 25:70','Data inválida QA','Despesa','5,00','Banco QA','','confirmado','')]
    timed=post('/imports/preview',200,filename='datas-texto-excel-qa.xlsx',source='datas-texto-excel-qa',
              content=b64encode(xlsx_data(times_rows,'Lancamentos')).decode())
    assert not timed['rows'][0]['errors'] and timed['rows'][0]['day']=='2026-03-03',timed
    assert [r['error_field'] for r in timed['rows'][1:]]==['day','day'],timed
    edit_card = dict(request_key='editar-limite-qa',card_id=card,name='Cartão QA',limit='2.345,67',
                     payment_account_id=bank,closing_day=10,due_day=20,closing_policy='next')
    edited = post('/card-edit-preview',200,**edit_card)
    assert edited['fields']['limit_cents'] == 234567
    self_same = dict(edit_card,expected_signature=edited['signature'])
    assert post('/card-edit',200,**self_same)['card_id'] == card
    invalid_limit = post('/card-edit-preview',400,**(edit_card | {'limit':'2.34,67'}))
    assert invalid_limit['field'] == 'limit'
    statement = payload('extrato','csv',STATEMENT) | {'default_account_id':bank}
    malformed = post('/imports/preview',400,**(statement | {'content':10}))
    assert malformed['code'] == '204' and malformed['field'] == 'content'
    exceeded = post('/imports/preview',413,**(statement | {'content':'A' * (2 * 1024 * 1024 * 4 // 3 + 9)}))
    assert exceeded['code'] == '302' and '2 MB' in exceeded['error']
    preview = post('/imports/preview',200,**statement)
    assert all(not row['errors'] for row in preview['rows'])
    assert request(workspace+'/accounts',200)[0][0]['cents'] == 100000
    confirmation = dict(preview_id=preview['preview_id'],lines=[4,6],allow_duplicates=False)
    receipt = post('/imports/commit',201,**confirmation)
    assert post('/imports/commit',201,**confirmation) == receipt
    duplicate = post('/imports/preview',200,**(statement | {'source':'reenvio-renomeado'}))
    assert all(row['duplicates'] for row in duplicate['rows'])

    wrong_destination = dict(filename='extrato.ofx',content=b64encode(ofx('237')).decode(),
                             source='ofx-qa',default_card_id=card,default_invoice_month='2026-01')
    rejected = post('/imports/preview',200,**wrong_destination)['rows'][0]
    assert rejected['error_field'] == 'account_id'

    broken_ofx = ofx('237').replace(b'20260106',b'2026-01-06').replace(b'-23.45',b'23,45')
    invalid_fields = dict(filename='invalido.ofx',content=b64encode(broken_ofx).decode(),
                          source='ofx-invalido-qa',default_account_id=bank)
    rejected_date = post('/imports/preview',200,**invalid_fields)['rows'][0]
    assert rejected_date['error_field'] == 'day'
    corrected_date = dict(line=2,values={'data':'06/01/2026'})
    rejected_amount = post('/imports/preview',200,**(invalid_fields | {
        'corrections':[corrected_date]}))['rows'][0]
    assert rejected_amount['error_field'] == 'amount'
    corrected_date['values'].update(valor='23,45',tipo='receita')
    verified = post('/imports/preview',200,**(invalid_fields | {
        'corrections':[corrected_date]}))['rows'][0]
    assert not verified['errors'] and verified['kind']=='income' and verified['cents']==2345

    invoice = payload('fatura','xlsx',INVOICE) | {
        'default_card_id':card,'default_invoice_month':'2026-01'
    }
    unregistered = post('/imports/preview',200,**invoice)['rows']
    assert 'Portador' in unregistered[0]['errors'][0]
    edits = [dict(line=line,values={'cartao':''}) for line in (4,9)]
    reviewed = post('/imports/preview',200,**(invoice | {'corrections':edits}))
    assert [row['day'] for row in reviewed['rows']] == ['2025-12-20','','2026-01-05'], reviewed
    assert 'fluxo próprio' in reviewed['rows'][1]['errors'][0]
    bank_before = request(workspace+'/accounts',200)[0][0]['cents']
    receipt = post('/imports/commit',201,preview_id=reviewed['preview_id'],lines=[4,9],
                   allow_duplicates=False)
    assert len(receipt['records']) == 2
    assert all(record['record_type']=='card_purchase' for record in receipt['records'])
    assert request(workspace+'/accounts',200)[0][0]['cents'] == bank_before

    root_id = post('/categories',201,request_key='orcamento-raiz-qa',kind='expense',
                   name='Categoria QA',parent_id=None)['id']
    child_id = post('/categories',201,request_key='orcamento-filha-qa',kind='expense',
                    name='Subcategoria QA',parent_id=root_id)['id']
    post('/budget',200,request_key='orcamento-meta-filha-qa',month='2026-01',
         category_id=child_id,amount='100')
    budget = request(workspace+'/budget/2026-01',200)[0]
    assert next(row for row in budget['rows'] if row['category_id']==root_id)['planned'] == 10000
    too_low = post('/budget',400,request_key='orcamento-meta-baixa-qa',month='2026-01',
                   category_id=root_id,amount='99,99')
    assert too_low['field'] == 'amount' and 'R$ 100,00' in too_low['error']
    assert request(workspace+'/budget/2026-01',200)[0] == budget

    planned_book = {
        'filename':'confirmado-previsto.csv','source':'planejamento-qa',
        'content':b64encode(('data;tipo;conta;descricao;valor;estado;registro\n'
                           '12/02/2026;despesa;Banco QA;Compromisso QA;12,34;confirmado;planejado\n').encode()).decode(),
        'default_account_id':bank,
    }
    plan = post('/imports/preview',200,**planned_book)
    assert not plan['rows'][0]['errors'] and plan['rows'][0]['planned']
    post('/imports/commit',201,preview_id=plan['preview_id'],lines=[2],allow_duplicates=False)
    report = request(workspace+'/statement/2026-02',200,query='include_planned=1')[0]
    pending = next(row for row in report['rows'] if row['description']=='Compromisso QA')
    assert pending['state']=='Confirmado · previsto'
    assert report['projection']['net']==-1234
    assert pending['balance'] == report['projection']['final']
    bulk = post('/ledger-bulk-state-preview',200,request_key='planejado-lote-qa',
                items=[{'entry_id':pending['entry_id'],'revision':pending['revision']}],
                target='realized',reason='',confirm_reconciled=False,day='')
    assert bulk['can_commit']
    post('/realize-entry',200,request_key='realizar-compromisso-qa',
         entry_id=pending['entry_id'],expected_revision=pending['revision'],account_id=bank,
         kind='expense',description='Compromisso QA',amount='12.34',day='2026-02-12')
    realized = request(workspace+'/statement/2026-02',200,query='include_planned=1')[0]
    assert realized['projection']['net'] == 0
    entries = [row for row in realized['rows'] if row['description']=='Compromisso QA']
    assert len(entries) == 1 and entries[0]['day'] == '2026-02-12'

    window = post('/imports/preview',200,**statement)
    compared = post('/imports/candidates',200,preview_id=window['preview_id'],line=4,window_days=31)
    assert compared['window_days']==31 and compared['candidates']
    post('/imports/candidates',400,preview_id=window['preview_id'],line=4,window_days=32)

    reserve = post('/accounts',201,request_key='reserva-exportacao-qa',name='Reserva QA',amount='150',
                   initial_day='2025-01-01',account_type='unclassified')['id']
    contact = post('/contacts',201,request_key='pessoa-exportacao-qa',name='Pessoa QA')['id']
    payment = next(item['id'] for item in request(workspace+'/payment-methods',200)[0] if item['name']=='Pix')
    recurrence = dict(day='2026-04-02',frequency='month',interval=1,count=2)
    post('/recurring',201,**(recurrence | {'request_key':'serie-qa-exportacao-valor','account_id':reserve,
                                           'kind':'expense','description':'Recorrência QA','amount':'5',
                                           'contact_id':contact,'payment_method_id':payment}))
    post('/recurring',201,**(recurrence | {'request_key':'serie-qa-exportacao-transfer','account_id':reserve,
                                           'destination_id':bank,'kind':'transfer',
                                           'description':'Transferência recorrente QA','amount':'7'}))
    result = request(workspace+'/export/2026-04',200,query='layout=spreadsheet',raw=True)[0]
    exported = list(csv.DictReader(StringIO(result.decode('utf-8-sig')),delimiter=';'))
    assert len(exported)==2
    assert any(row['Contato']=='Pessoa QA' and row['Forma']=='Pix' for row in exported)
    assert any(row['Conta']=='Reserva QA' and row['Conta transferência']=='Banco QA' for row in exported)

    snapshot = next(row for row in request(workspace+'/accounts',200)[0] if row['id']==reserve)
    edit = post('/account-edit',400,request_key='conta-data-recorrencia-qa',account_id=reserve,
                name='Reserva QA',amount='150',initial_day='2026-04-03',account_type='unclassified',
                expected_account=snapshot['account_stamp'])
    assert edit['field']=='initial_day' and '02/04/2026' in edit['error']

    original = post('/movements',201,request_key='reversal-source-native-qa',account_id=reserve,
                    kind='income',day='2026-02-20',description='Recebimento QA',amount='30')
    ref = 'm:'+str(original['movement_id'])
    reversal = post('/ledger-reversal-preview',200,request_key='reversal-preview-native-qa',reference=ref)
    revert = dict(reference=ref,amount='31',day='2026-02-20',description='Estorno QA',
                  reason='Teste de revisão',signature=reversal['signature'],request_key='reversal-save-native-qa')
    assert post('/ledger-reversal',400,**revert)['field']=='amount'
    assert post('/ledger-reversal',400,**(revert | {'amount':'10','day':'2026-02-19'}))['field']=='day'
    receipt = post('/ledger-reversal',201,**(revert | {'amount':'10'}))
    cancellation = dict(reversal_id=receipt['id'],reason='',request_key='reversal-cancel-native-qa')
    assert post('/ledger-reversal-cancel',400,**cancellation)['field']=='reason'
    post('/ledger-reversal-cancel',200,**(cancellation | {'reason':'Revisão do original'}))
    repeat = post('/ledger-reversal-cancel',400,**(cancellation | {
        'request_key':'reversal-cancel-again-native-qa','reason':'Já cancelado'}))
    assert repeat['code']=='203'

    def simple_import(filename, body, **options):
        return post('/imports/preview',200,filename=filename+'.csv',source=filename,
                    content=b64encode(body.encode()).decode(),**options)

    previous = None
    profiles={'001':'bb','033':'santander','104':'caixa','237':'bradesco','260':'nubank',
              '336':'c6','341':'itau','0341':'itau','208':'btg','348':'xp','102':'xp',
              '077':'inter','323':'mercadopago','079':'picpay','380':'picpay',
              '081':'pagbank','290':'pagbank','748':'sicredi','756':'sicoob'}
    for bank_code, profile in profiles.items():
        statement = ofx(bank_code)
        assert 'não identificado' not in OFXImport.read(statement)[0][1]['_sheet_notices'][0]
        invoice = statement.replace(b'STMTRS',b'CCSTMTRS').replace(
            b'BANKACCTFROM',b'CCACCTFROM').replace(
            f'<BANKID>{bank_code}<ACCTID>qa'.encode(),f'<ACCTID>qa-card-{bank_code}'.encode())
        for purpose, data, dest in (('account',statement,{'default_account_id':bank}),
                                    ('card',invoice,{'default_card_id':card})):
            reviewed = post('/imports/preview',200,filename='qa.ofx',content=b64encode(data).decode(),
                            source='qa-ofx',import_profile=purpose+'-'+profile,
                            **({'previous_preview':previous} if previous else {}),**dest)
            previous=reviewed['preview_id']
            row=reviewed['rows'][0]
            assert not row['errors'] and row['raw']['valor']=='23.45',row
            assert row['raw']['_signed_profile']==('invoice' if data==invoice else 'statement')
    for extension, content in bb_formats.items():
        upload=dict(filename='extrato-bb.'+extension,source='extrato-bb-qa',
                    content=b64encode(content).decode(),**({'previous_preview':previous} if previous else {}))
        reviewed=post('/imports/preview',200,**upload,import_profile='account-bb',default_account_id=bank)
        previous=reviewed['preview_id']
        assert [(row['line'],row['kind'],row['cents']) for row in reviewed['rows']]==[
            (3,'income',8000),(4,'expense',2345)],reviewed
        assert all(not row['errors'] for row in reviewed['rows'])
        refused=post('/imports/preview',400,**(upload|{'previous_preview':previous}),
                     import_profile='card-bb',default_card_id=card)
        assert 'outra coluna' in refused['error']
        if extension=='csv':
            saved=post('/imports/commit',201,preview_id=previous,lines=[3,4],allow_duplicates=False)
            assert saved['count']==2
            previous=None
        else:
            assert all(row['duplicates'] for row in reviewed['rows'])
    bb_ofx=(ofx('1').replace(b'20260106',b'20260107')
            .replace(b'</STMTTRN>','<MEMO>Fornecedor fictício</STMTTRN>'.encode()))
    reviewed=post('/imports/preview',200,filename='extrato-bb.ofx',source='extrato-bb-qa',
                  content=b64encode(bb_ofx).decode(),default_account_id=bank,
                  import_profile='account-bb',previous_preview=previous)
    previous=reviewed['preview_id']
    assert reviewed['rows'][0]['duplicates'] and not reviewed['rows'][0]['errors'],reviewed
    post('/imports/commit',400,preview_id=previous,lines=[2],allow_duplicates=False)
    bb_card=(ofx('001').replace(b'STMTRS',b'CCSTMTRS').replace(b'BANKACCTFROM',b'CCACCTFROM')
             .replace(b'<BANKID>001<ACCTID>qa',b'<ACCTID>ourocard-ficticio')
             .replace(b'<TRNAMT>-23.45',b'<TRNAMT>-21.67'))
    bb_card_upload=dict(filename='ourocard-qa.ofx',source='ourocard-qa',content=b64encode(bb_card).decode(),
                        default_card_id=card,default_invoice_month='2026-01')
    reviewed=post('/imports/preview',200,**bb_card_upload,import_profile='card-bb',previous_preview=previous)
    previous=reviewed['preview_id']
    assert reviewed['rows'][0]['card_id']==card and reviewed['rows'][0]['cents']==2167 and not reviewed['rows'][0]['errors']
    saved=post('/imports/commit',201,preview_id=previous,lines=[2],allow_duplicates=False)
    assert saved['count']==1 and saved['records'][0]['record_type']=='card_purchase'
    previous=None
    reviewed=post('/imports/preview',200,**bb_card_upload,import_profile='card-bb')
    previous=reviewed['preview_id']
    assert reviewed['rows'][0]['duplicates'],reviewed
    print('APROVADO: formato BB de conta corrente em CSV e XLSX, bloqueio do destino incorreto e fatura Ourocard OFX.')
    ofx_upload=dict(filename='caixa.ofx',source='caixa-ofx-qa',content=b64encode(ofx('104')).decode())
    bad_bank=post('/imports/preview',400,**ofx_upload,import_profile='account-nubank',default_account_id=bank)
    assert 'Caixa' in bad_bank['error'], bad_bank
    bad_column=post('/imports/preview',400,**ofx_upload,import_profile='card-caixa',default_card_id=card)
    assert 'outra coluna' in bad_column['error'],bad_column
    bad_profile=post('/imports/preview',400,**ofx_upload,import_profile='account-unknown')
    assert 'padrão da lista' in bad_profile['error'],bad_profile
    def ofx_review(file):
        return post('/imports/preview',200,filename='ofx-integridade-qa.ofx',source='ofx-integridade-qa',content=b64encode(file).decode(),
                    default_account_id=bank,previous_preview=previous)
    origin=(ofx('104').replace(b'<ACCTID>qa',b'<ACCTID>integridade-qa')
            .replace(b'<TRNAMT>-23.45',b'<TRNAMT>-72.33')
            .replace('Débito QA'.encode(),b'Ordem corrigida QA'))
    started=ofx_review(origin)
    previous=started['preview_id']
    opening=request(workspace+'/accounts',200)[0][0]['cents']
    post('/imports/commit',201,preview_id=previous,lines=[2],allow_duplicates=False)
    assert request(workspace+'/accounts',200)[0][0]['cents']==opening-7233
    card_source=origin.replace(b'STMTRS',b'CCSTMTRS').replace(b'BANKACCTFROM',b'CCACCTFROM')
    card_payment=card_source.replace(b'</STMTTRN>',b'<MEMO>PAGTO. POR DEB EM C/C</STMTTRN>')
    assert OFXImport.read(card_payment)[0][1]['_invoice_non_purchase']
    assert '_invoice_non_purchase' not in OFXImport.read(card_source)[0][1]
    assert '_invoice_non_purchase' not in OFXImport.read(
        origin.replace(b'</STMTTRN>',b'<MEMO>PAGTO. POR DEB EM C/C</STMTTRN>'))[0][1]
    card_review=post('/imports/preview',200,filename='fatura-integridade-qa.ofx',source='ofx-pagamento-qa',
                     content=b64encode(card_payment).decode(),default_card_id=card,previous_preview=previous)
    previous=card_review['preview_id']
    assert card_review['rows'][0]['errors'] and card_review['rows'][0]['raw']['_invoice_non_purchase'],card_review
    post('/imports/commit',400,preview_id=previous,lines=[2],allow_duplicates=False)
    for action, expected in [(b'REPLACE','substituição'),(b'DELETE','exclusão')]:
        corrected=(origin.replace(b'FITID>qa-1',b'FITID>qa-2<CORRECTFITID>qa-1<CORRECTACTION>'+action)
                         .replace(b'<TRNAMT>-72.33',b'<TRNAMT>-64.49'))
        reviewed=ofx_review(corrected)
        previous=reviewed['preview_id']
        assert any(expected in error for error in reviewed['rows'][0]['errors']),reviewed
        post('/imports/commit',400,preview_id=previous,lines=[2],allow_duplicates=False)
        assert request(workspace+'/accounts',200)[0][0]['cents']==opening-7233
    currency_source=origin.replace(b'<FITID>qa-1',b'<FITID>moeda-qa')
    foreign=currency_source.replace(b'</STMTTRN>',b'<CURRENCY><CURRATE>5.07<CURSYM>USD</CURRENCY></STMTTRN>')
    reviewed=ofx_review(foreign)
    previous=reviewed['preview_id']
    assert any('BRL' in error for error in reviewed['rows'][0]['errors']),reviewed
    post('/imports/commit',400,preview_id=previous,lines=[2],allow_duplicates=False)
    edited=post('/imports/preview',200,filename='ofx-integridade-qa.ofx',source='ofx-integridade-qa',
                content=b64encode(foreign).decode(),default_account_id=bank,previous_preview=previous,
                corrections=[{'line':2,'values':{'valor':'34.00'}}])
    previous=edited['preview_id']
    assert any('BRL' in error for error in edited['rows'][0]['errors']),edited
    converted=ofx_review(foreign.replace(b'CURRENCY>',b'ORIGCURRENCY>'))
    previous=converted['preview_id']
    assert not converted['rows'][0]['errors'] and converted['rows'][0]['cents']==7233,converted
    assert request(workspace+'/accounts',200)[0][0]['cents']==opening-7233
    def rejected_ofx(body, message):
        failure=post('/imports/preview',400,filename='integridade-ofx.ofx',source='integridade-ofx',
                     content=b64encode(body).decode(),default_account_id=bank,previous_preview=previous)
        assert message in failure['error'],failure
    wrapper=(origin.replace(b'<STMTRS>',b'<STMTTRNRS><STATUS><CODE>2000<SEVERITY>ERROR</STATUS><STMTRS>')
                  .replace(b'</STMTRS>',b'</STMTRS></STMTTRNRS>'))
    rejected_ofx(wrapper,'indicou falha')
    warning=ofx_review(wrapper.replace(b'<SEVERITY>ERROR',b'<SEVERITY>WARN'))
    previous=warning['preview_id']
    assert 'ID externo' in warning['rows'][0]['errors'][0],warning
    missing_currency=origin.replace(b'<CURDEF>BRL',b'').replace(b'</STMTTRN>',b'<CURDEF>BRL</STMTTRN>')
    rejected_ofx(missing_currency,'somente valores em BRL')
    original_account=b'<BANKACCTFROM><BANKID>104<ACCTID>integridade-qa</BANKACCTFROM>'
    no_account=origin.replace(original_account,b'').replace(b'</STMTTRN>',original_account+b'</STMTTRN>')
    rejected_ofx(no_account,'conta de origem')
    second_origin=original_account.replace(b'integridade-qa',b'outra-conta-qa')
    embedded_account=origin.replace(b'</STMTTRN>',second_origin+b'</STMTTRN>')
    rejected_ofx(embedded_account,'fora do cabeçalho')
    embedded_currency=origin.replace(b'</STMTTRN>',b'<CURDEF>USD</STMTTRN>')
    rejected_ofx(embedded_currency,'fora do cabeçalho')
    pending=b'<BANKTRANLISTP><STMTTRNP><DTTRAN>20260107<TRNAMT>-15.00<NAME>Pendente QA</STMTTRNP></BANKTRANLISTP>'
    clean=origin.replace(b'FITID>qa-1',b'FITID>qa-ofx-pendentes')
    with_pending=clean.replace(b'</STMTRS>',pending+b'</STMTRS>')
    reviewed=ofx_review(with_pending)
    previous=reviewed['preview_id']
    assert len(reviewed['rows'])==1 and reviewed['rows'][0]['cents']==7233
    assert any('pendências bancárias ficaram fora' in notice for notice in reviewed['rows'][0]['notices'])
    post('/imports/commit',400,preview_id=previous,lines=[3],allow_duplicates=False)
    legacy=with_pending.replace(b'<BANKTRANLIST>',b'').replace(b'</BANKTRANLIST>',b'')
    assert len(OFXImport.read(legacy))==1
    only_pending=re.sub(rb'<BANKTRANLIST>.*?</BANKTRANLIST>',b'',with_pending,flags=re.S)
    rejected_ofx(only_pending,'sem lançamentos efetivados')
    mislabeled=pending.replace(b'STMTTRNP',b'STMTTRN')
    rejected_ofx(only_pending.replace(pending,mislabeled),'misturada aos lançamentos efetivados')
    nested=clean.replace(b'</BANKTRANLIST>',pending+b'</BANKTRANLIST>')
    rejected_ofx(nested,'dentro da lista de lançamentos efetivados')
    stray=clean.replace(b'</STMTRS>',b'<STMTTRNP></STMTTRNP></STMTRS>')
    rejected_ofx(stray,'misturada aos lançamentos efetivados')
    print('PASS: OFX excludes pending movements and rejects mixed lists in the import preview')
    hold=clean.replace(b'<TRNTYPE>DEBIT',b'<TRNTYPE>HOLD')
    hold_review=ofx_review(hold)
    previous=hold_review['preview_id']
    assert any('reserva pendente' in error for error in hold_review['rows'][0]['errors'])
    post('/imports/commit',400,preview_id=previous,lines=[2],allow_duplicates=False)
    for mismatch,expected in ((clean.replace(b'-72.33',b'72.33'),'income'),
                              (clean.replace(b'<TRNTYPE>DEBIT',b'<TRNTYPE>CREDIT'),'expense')):
        checked_type=ofx_review(mismatch)
        previous=checked_type['preview_id']
        assert checked_type['rows'][0]['kind']==expected
        assert any('tipo informado diverge do sinal' in notice for notice in checked_type['rows'][0]['notices'])
    print('PASS: OFX blocks holds mislabeled as posted and warns without changing the sign of a conflicting CREDIT/DEBIT type')
    assert request(workspace+'/accounts',200)[0][0]['cents']==opening-7233
    mp_payload=payload('mercado-pago','csv',mercado_pago_rows)
    mp_preview=post('/imports/preview',200,**mp_payload,import_profile='account-mercadopago',
                    default_account_id=bank,previous_preview=previous)
    previous=mp_preview['preview_id']
    assert all(not row['errors'] for row in mp_preview['rows']),mp_preview['rows']
    assert [row['cents'] for row in mp_preview['rows']]==[7015,7015]
    foreign=mercado_pago_rows[:2]+[(*mercado_pago_rows[2][:-1],'USD')]
    currency=post('/imports/preview',400,**payload('mp-fx','csv',foreign),
                  import_profile='account-mercadopago',default_account_id=bank)
    assert 'BRL' in currency['error'],currency
    triplet = 'Data;Lançamento;Valor\n05/01/2026;Operação de teste;45,70\n'
    bank_check = simple_import('extrato-curto',triplet,default_account_id=bank,previous_preview=previous)
    bank_triplet = bank_check['rows'][0]
    card_check = simple_import('fatura-curta',triplet,default_card_id=card,previous_preview=bank_check['preview_id'])
    card_triplet = card_check['rows'][0]
    assert not bank_triplet['errors'] and bank_triplet['raw']['tipo']=='receita', bank_triplet
    assert not card_triplet['errors'] and card_triplet['raw']['tipo']=='despesa', card_triplet
    payment_check = simple_import('fatura-pagamento-positivo',triplet.replace('Operação de teste','Pagamento da fatura'),
                            default_card_id=card,previous_preview=card_check['preview_id'])
    payment = payment_check['rows'][0]
    previous=payment_check['preview_id']
    fixtures=Path(__file__).parent/'tests/fixtures'
    def caixa_upload(name):
        return dict(filename=name+'.pdf',source='cef-qa-'+name,
                    content=b64encode((fixtures/(name+'-pdf-qa.pdf')).read_bytes()).decode())
    before_pdf=request(workspace+'/accounts',200)[0][0]['cents']
    conta_pdf=post('/imports/preview',200,**caixa_upload('extrato'),import_profile='account-caixa',
                   default_account_id=bank,previous_preview=previous)
    assert [(r['kind'],r['cents']) for r in conta_pdf['rows']]==[('income',2010),('expense',1000)]
    assert request(workspace+'/accounts',200)[0][0]['cents']==before_pdf
    post('/imports/commit',201,preview_id=conta_pdf['preview_id'],lines=[2,3],allow_duplicates=False)
    after_pdf=request(workspace+'/accounts',200)[0][0]['cents']
    assert after_pdf==before_pdf+1010
    repeated=post('/imports/preview',200,**caixa_upload('extrato'),default_account_id=bank)
    assert all(row['duplicates'] for row in repeated['rows'])
    card_options=dict(default_card_id=card,default_invoice_month='2026-01',import_profile='card-caixa')
    bill_pdf=post('/imports/preview',200,**caixa_upload('fatura'),**card_options,previous_preview=repeated['preview_id'])
    buy,credit=bill_pdf['rows']
    assert not buy['errors'] and buy['cents']==1520 and buy['day']=='2026-01-06',buy
    assert credit['errors'] and credit['raw']['_invoice_non_purchase']
    receipt_pdf=post('/imports/commit',201,preview_id=bill_pdf['preview_id'],lines=[2],allow_duplicates=False)
    assert receipt_pdf['records'][0]['record_type']=='card_purchase'
    assert request(workspace+'/accounts',200)[0][0]['cents']==after_pdf
    duplicate_pdf=post('/imports/preview',200,**caixa_upload('fatura'),**card_options)
    assert duplicate_pdf['rows'][0]['duplicates']
    previous=duplicate_pdf['preview_id']
    wrong_pdf=post('/imports/preview',400,**caixa_upload('outro-banco'),default_account_id=bank)
    assert 'Caixa' in wrong_pdf['error'],wrong_pdf
    for name in ('NOME DO TITULAR','CARTAO ADICIONAL'):
        post('/card-member-save',201,request_key='xp-qa-'+name.replace(' ','-'),
             card_id=card,name=name,kind='dependent',active=True,expected_revision=0)
    for extension, example in xp_files.items():
        reviewed=post('/imports/preview',200,filename='xp-fatura.'+extension,
                      content=b64encode(example).decode(),source='xp-fatura-qa-'+extension,
                      default_card_id=card,default_invoice_month='2026-12',import_profile='card-xp',
                      previous_preview=previous)
        previous=reviewed['preview_id']
        assert all(not row['errors'] for row in reviewed['rows'][:4]),reviewed['rows']
        updated_purchase=reviewed['rows'][2]
        assert updated_purchase['cents']==15000 and updated_purchase['installments']==1,updated_purchase
        assert reviewed['rows'][4]['errors'] and reviewed['rows'][4]['raw']['_invoice_non_purchase']
    for extension in ('csv','xlsx'):
        debit_list=payload('fatura-pagamento-positivo',extension,[
            xp_model_rows[0],
            ('18/11/2026','PAGTO. POR DEB EM C/C','NOME DO TITULAR','R$ 42,50','-'),
            ('19/11/2026','PAGAMENTO SEGURO LOJA QA','NOME DO TITULAR','R$ 25,00','-'),
        ])
        checked=post('/imports/preview',200,**debit_list,default_card_id=card,
                     default_invoice_month='2026-12',import_profile='card-xp',previous_preview=previous)
        previous=checked['preview_id']
        debit,purchase=checked['rows']
        assert debit['errors'] and debit['raw']['_invoice_non_purchase'], debit
        assert not purchase['errors'] and purchase['cents']==2500, purchase
        not_allowed=post('/imports/commit',400,preview_id=previous,lines=[2],allow_duplicates=False)
        assert not_allowed['error'],not_allowed
    assert payment['errors'] and payment['raw']['_invoice_non_purchase'], payment
    for extension in ('csv','xlsx','xls'):
        if extension == 'xls':
            case = dict(filename='itau-qa.xls', source='itau-qa-xls',
                        content=b64encode((Path(__file__).parent/'tests/fixtures/itau-extrato-qa.xls').read_bytes()).decode())
            case_invoice = dict(case,content=b64encode((Path(__file__).parent/'tests/fixtures/itau-fatura-qa.xls').read_bytes()).decode())
            reviewed = post('/imports/preview',200,**case_invoice,default_card_id=card,previous_preview=previous)
            previous=reviewed['preview_id']
            checked = reviewed['rows']
            assert len(checked)==2 and not checked[0]['errors'] and checked[1]['errors'], checked
        else:
            case = payload('itau-extrato',extension,itau_statement)
        checked = post('/imports/preview',200,**case,default_account_id=bank,previous_preview=previous)
        previous=checked['preview_id']
        assert len(checked['rows'])==2 and not any(row['errors'] for row in checked['rows']), checked
        if extension=='xlsx':
            result=post('/imports/commit',201,preview_id=checked['preview_id'],lines=[4,5],allow_duplicates=False)
            assert len(result['records'])==2
            replay=post('/imports/preview',200,**case,default_account_id=bank)
            previous=replay['preview_id']
            assert all(row['duplicates'] for row in replay['rows'])

    itau_payload = payload('itau-fatura','xlsx',itau_invoice)
    itau_preview = post('/imports/preview',200,**itau_payload,default_card_id=card,previous_preview=previous,
                       default_invoice_month='2026-01')
    itau_purchase, itau_payment = itau_preview['rows']
    assert not itau_purchase['errors'] and itau_purchase['invoice_due']=='2026-01-20', itau_purchase
    assert itau_payment['errors'], itau_payment
    itau_receipt = post('/imports/commit',201,preview_id=itau_preview['preview_id'],lines=[3],
                       allow_duplicates=False)
    assert len(itau_receipt['records'])==1
    repeated_itau = post('/imports/preview',200,**itau_payload,default_card_id=card,
                        default_invoice_month='2026-01')
    assert repeated_itau['rows'][0]['duplicates'], repeated_itau['rows'][0]

    other_root = post('/categories',201,request_key='orcamento-categoria-extra',kind='expense',
                      name='Serviços QA',parent_id=None)['id']
    post('/budget',200,request_key='padrao-categoria-extra',month='2026-01',scope='forward',
         category_id=other_root,amount='100')
    change_category = post('/category-edit',400,request_key='nao-mover-meta-qa',
                           category_id=other_root,name='Serviços QA',parent_id=root_id)
    assert change_category['field']=='parent_id' and 'meta de orçamento' in change_category['error']

    invoice_native = simple_import('fatura-categoria-qa',
        'date,title,amount,category\n2026-01-06,Compra nativa categorizada,15.50,Serviços QA\n',
        default_card_id=card)
    invoice_row = invoice_native['rows'][0]
    assert not invoice_row['errors'] and invoice_row['classification']=='Serviços QA'
    assert invoice_row['invoice_due']=='2026-01-20'
    assert any('calendário do cartão' in note for note in invoice_row['notices'])

    archived_contact = post('/contacts',201,request_key='cadastro-inativo-qa',name='Contato arquivado QA')['id']
    archived_method = post('/payment-methods',201,request_key='forma-inativa-qa',
                           name='Meio arquivado QA',kinds=['expense'])['id']
    post('/contact-archive',200,request_key='arquivar-contato-qa',contact_id=archived_contact,archived=True)
    post('/payment-method-archive',200,request_key='arquivar-meio-qa',method_id=archived_method,archived=True)
    from beta_writes import BoundAccounts
    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,context):
        from file_imports import Imports
        accounts=BoundAccounts(db,context.user_id,'qa')
        imports=Imports(accounts)
        catalog=imports.catalog()
        catalog['contacts']=accounts.contacts.list()
        raw=dict(data='10/07/2026',tipo='despesa',conta='Banco QA',descricao='Opcional QA',
                 valor='1,50',estado='confirmado',pessoa='Contato arquivado QA',meio='Meio arquivado QA')
        messages=[]
        op,_,_=imports.normalize(raw,catalog,notices=messages)
        assert op['contact_id'] is None and op['payment_method_id'] is None
        assert any('Contato: sem vínculo' in msg for msg in messages)
        assert any('Meio: sem vínculo' in msg for msg in messages)
        from movement_search import MovementSearch
        assert db.row_factory is None
        assert MovementSearch(accounts).report({'q':['Recebimento QA']})['rows']
        assert db.row_factory is None

    no_dest = simple_import('sem-destino-qa','data;tipo;descricao;valor\n10/07/2026;despesa;Sem conta QA;10,00\n')
    assert no_dest['rows'][0]['error_field']=='account_id'
    from spreadsheet_import import SpreadsheetImport

    for extension in ('csv','xlsx'):
        headers=SpreadsheetImport.HEADERS
        rows=[headers]
        for index,state in enumerate(('Confirmado · realizado','Conciliado · realizado','Confirmado · previsto','',
                                      'Realizado futuramente','Previsto · não realizado'),1):
            data={'Tipo':'Despesa','Status':state,'Descrição':f'Situação histórica QA {index}',
                  'Data prevista':'13/07/2026','Data efetiva':'14/07/2026',
                  'Valor previsto':'-10,00','Valor efetivo':'-12,34','Conta':'Banco QA'}
            rows.append(tuple(data.get(heading,'') for heading in headers))
        checked=post('/imports/preview',200,**payload(f'status-historico-{extension}',extension,rows))['rows']
        assert len(checked)==6 and all(not row['errors'] for row in checked),checked
        for row in checked[:2]:
            assert not row['planned'] and not row['requires_reconciliation'],row
            assert (row['day'],row['cents'])==('2026-07-14',1234),row
        assert any('sem conciliação' in note.casefold() for note in checked[1]['notices']),checked[1]
        assert all(row['planned'] and (row['day'],row['cents'])==('2026-07-13',1000) for row in checked[2:]),checked
        assert checked[2]['state_label'].startswith('Confirmado'),checked[2]
        assert all(row['state_label'].startswith('Previsto') for row in checked[3:]),checked
        missing=[tuple(value for index,value in enumerate(row) if index!=1) for row in (headers,rows[1])]
        no_status=post('/imports/preview',200,**payload(f'sem-coluna-status-{extension}',extension,missing))['rows'][0]
        assert no_status['planned'] and (no_status['day'],no_status['cents'])==('2026-07-13',1000),no_status
    continued = simple_import('descricao-mais-de-uma-linha',
        'data;tipo;descricao;valor;conta;estado\n10/07/2026;despesa;"Compra QA\n descrição preservada";5;Banco QA;confirmado\n')
    assert continued['rows'][0]['description']=='Compra QA descrição preservada'
    equivalent = simple_import('nome-equivalente-qa',
        'date,title,amount,category\n2026-01-06,Outra compra QA,15.50,Servic\u0327os QA\n',
        default_card_id=card)
    assert equivalent['rows'][0]['classification']=='Serviços QA'
    child = post('/categories',201,request_key='optional-child-qa',kind='expense',
                 name='Reserva mensal QA',parent_id=other_root)['id']
    contact = post('/contacts',201,request_key='optional-contact-qa',name='Mercado das Flores QA')['id']
    method = post('/payment-methods',201,request_key='optional-method-qa',name='Transferência Interna QA',
                  kinds=['expense'])['id']
    post('/contacts',201,request_key='optional-close-spelling-qa',name='Contato  arquivado QA')
    post('/contacts',201,request_key='optional-ambiguous-a-qa',name='Contato Ambíguo QA')
    post('/contacts',201,request_key='optional-ambiguous-b-qa',name='Contato  Ambíguo QA')
    for extension in ('csv','xlsx'):
        headers=SpreadsheetImport.HEADERS
        rows=[headers]
        for index,raw_contact in enumerate(('Mercado\u00a0 das Flores QA','Contato arquivado QA','Contato\u00a0Ambíguo QA'),1):
            data={'Tipo':'Despesa','Status':'Realizado','Data efetiva':'14/07/2026','Valor efetivo':f'-{3+index+(extension=="xlsx")*3},17',
                  'Descrição':f'Campos opcionais {extension} {index}','Conta':'Banco QA','Categoria':'Serviços\u00a0QA',
                  'Subcategoria':'Reserva    mensal QA','Forma':'Transferência\u00a0Interna QA','Contato':raw_contact}
            rows.append(tuple(data.get(heading,'') for heading in headers))
        checked=post('/imports/preview',200,**payload(f'opcionais-espacamento-{extension}',extension,rows))
        matched,*unmatched=checked['rows']
        assert matched['contact']=='Mercado das Flores QA' and matched['classification']=='Serviços QA / Reserva mensal QA',matched
        assert all(not row['errors'] and any('Contato: sem vínculo' in note for note in row['notices']) for row in unmatched),unmatched
        result=post('/imports/commit',201,preview_id=checked['preview_id'],lines=[matched['line']],allow_duplicates=False)
        with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,_):
            assert db.execute('SELECT category_id,contact_id,payment_method_id FROM movements WHERE id=?',
                              (result['records'][0]['id'],)).fetchone()==(child,contact,method)
    without_date = simple_import('a-definir-sem-data-qa',
        'data;tipo;descricao;valor;conta;estado\n;despesa;A definir sem data QA;10;Banco QA;a_definir\n')
    assert not without_date['rows'][0]['errors'] and without_date['rows'][0]['day'] is None
    comparison = post('/imports/candidates',400,preview_id=without_date['preview_id'],line=2,window_days=3)
    assert comparison['field']=='day'
    undated = post('/imports/commit',201,preview_id=without_date['preview_id'],lines=[2],allow_duplicates=False)
    assert undated['records'][0]['planned']

    detailed = simple_import('conferencia-cartao-qa',
        'data;tipo;descricao;valor;cartao;estado;data_conferencia\n'
        '10/02/2026;despesa;Compra QA conferida;17;Cartão QA;conciliado;12/02/2026\n')
    assert not detailed['rows'][0]['errors'] and detailed['rows'][0]['requires_reconciliation']
    date_errors = simple_import('validar-data-conferencia-qa',
        'data;tipo;descricao;valor;cartao;estado;data_conferencia\n'
        '10/02/2026;despesa;Compra conciliada sem data;17;Cartão QA;conciliado;\n'
        '10/02/2026;despesa;Compra conciliada com data antiga;17;Cartão QA;conciliado;09/02/2026\n'
        '10/02/2026;despesa;Compra prevista com data de conferência;17;Cartão QA;previsto;12/02/2026\n')
    assert all(row['error_field']=='reconciled_day' for row in date_errors['rows'])
    commit = dict(preview_id=detailed['preview_id'],lines=[2],allow_duplicates=False)
    post('/imports/commit',400,**commit)
    imported = post('/imports/commit',201,**commit,confirm_reconciliation=True)['records'][0]
    assert imported['reconciled_day']=='2026-02-12'
    checked = imported['purchase_id']
    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,context):
        actual = db.execute('''SELECT e.state,e.realized_day,e.reconciled_day,e.revision
            FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id WHERE p.id=?''',(checked,)).fetchone()
    assert actual[:3]==(3,'2026-02-10','2026-02-12')
    second_proof = post('/card-conference',400,request_key='conferir-ja-conciliada-qa',
                        purchase_id=checked,expected_revision=actual[3],reconciled=True,
                        day='2026-02-13',reason='Precisa preservar a data original')
    assert second_proof['code']=='203'

    split = simple_import('faturas-distintas-qa',
        'data;tipo;descricao;valor;cartao;mes_fatura;estado\n'
        '10/02/2026;despesa;Parcela QA;10;Cartão QA;03/26;previsto\n'
        '10/02/2026;despesa;Parcela QA;10;Cartão QA;2026-04;previsto\n'
        '10/02/2026;despesa;Parcela QA;10;Cartão QA;2026-04;previsto\n')
    assert all(not row['errors'] for row in split['rows'])
    assert split['rows'][0]['invoice_due']=='2026-03-20'
    assert [bool(row['duplicates']) for row in split['rows']]==[False,False,True]
    receipt = post('/imports/commit',201,preview_id=split['preview_id'],lines=[2,3],allow_duplicates=False)
    selected = receipt['records'][0]['purchase_id']
    purchase_edit = dict(request_key='editar-valor-cartao-milhar-qa',purchase_id=selected,
                        expected_revision=1,day='2026-02-10',invoice_month='2026-03',
                        state='planned',amount='1.234,56',description='Parcela QA',installments=1)
    updated = post('/card-purchase-edit-preview',200,**purchase_edit)
    assert updated['allocations'][0]['cents']==123456
    payment = dict(request_key='validar-origem-pagamento-qa',card_id=card,source_id=9999,
                   day='2026-02-20',invoice_due=imported['first_invoice_due'],amount='10')
    missing_source = post('/card-payment-preview',400,**payment)
    assert missing_source['field']=='source_id', missing_source
    early = post('/card-payment-preview',400,**(payment | {'source_id':bank,'day':'2024-12-31'}))
    assert early['field']=='day' and '01/01/2025' in early['error'], early

    for route,key in [('/movements','movimento-milhar-qa'),('/planned','previsao-milhar-qa')]:
        money=dict(request_key=key,account_id=bank,kind='income',amount='1.234,56',
                   description='Valor brasileiro QA')
        money['day' if route=='/movements' else 'expected_day']='2026-09-05'
        post(route,201,**money)
    gone = post('/movements',201,request_key='excluir-conferencia-qa',account_id=bank,
                kind='income',amount='5',day='2026-09-05',description='Lançamento excluído QA')
    delete = post('/delete-entry',200,request_key='excluir-antes-lote-qa',entry_id=gone['id'],
                  expected_revision=gone['revision'],deleted=True)
    refuse = post('/ledger-bulk-conference',400,request_key='lote-conferir-excluido-qa',reconciled=True,
                  day='2026-09-05',items=[dict(id=gone['id'],revision=delete['revision'])])
    assert refuse['code']=='203', refuse

    post('/budget',200,request_key='meta-filha-vigencia-qa',month='2026-10',scope='forward',
         category_id=child_id,amount='200')
    denied=post('/budget',400,request_key='meta-vigencia-abaixo-qa',month='2026-09',scope='forward',
                category_id=root_id,amount='199,99')
    assert denied['field']=='amount' and 'R$ 200,00' in denied['error'] and '10/2026' in denied['error'],denied
    before=request(workspace+'/budget/2026-09',200)[0]
    assert next(row for row in before['rows'] if row['category_id']==root_id)['configured_planned'] is None
    post('/budget',200,request_key='meta-vigencia-valida-qa',month='2026-09',scope='forward',
         category_id=root_id,amount='200')
    after=request(workspace+'/budget/2026-11',200)[0]
    assert next(row for row in after['rows'] if row['category_id']==root_id)['configured_planned']==20000

    known_contact = post('/contacts',201,request_key='bradesco-casa-exemplo',name='Casa Exemplo')['id']
    selected_contact = post('/contacts',201,request_key='bradesco-destino-editado',name='Contato escolhido QA')['id']
    bradesco = payload('bradesco-contatos-qa','xlsx',BRADESCO_CONTACTS) | dict(default_account_id=bank)
    contacts_before = request(workspace+'/contacts',200)[0]
    reviewed = post('/imports/preview',200,**bradesco)
    first,second,*_ = reviewed['rows']
    assert first['contact']=='Casa Exemplo' and not first['errors']
    assert not second['contact'] and not second['errors'] and second['raw']['pessoa']=='Fornecedor Novo QA'
    assert any('Contato: sem vínculo' in note for note in second['notices'])
    assert request(workspace+'/contacts',200)[0]==contacts_before
    corrected = post('/imports/preview',200,**bradesco,previous_preview=reviewed['preview_id'],
                     corrections=[dict(line=4,values={'pessoa':'Contato escolhido QA'})])
    assert corrected['rows'][1]['contact']=='Contato escolhido QA'
    confirmed = dict(preview_id=corrected['preview_id'],lines=[2,4,6],allow_duplicates=False)
    imported = post('/imports/commit',201,**confirmed)
    assert len(imported['records'])==3 and post('/imports/commit',201,**confirmed)==imported
    assert request(workspace+'/contacts',200)[0]==contacts_before
    movements=request(workspace+'/statement/2026-03',200)[0]['rows']
    ids={movement['description']:movement['contact_id'] for movement in movements
         if movement['description'] in ('Pix Recebido','Pix Automático','TED Dif.titul')}
    assert ids=={'Pix Recebido':known_contact,'Pix Automático':selected_contact,'TED Dif.titul':None},ids

    marked = payload('indicadores-bb','xlsx',[header,*movement_rows[:4]]) | dict(default_account_id=bank)
    checked = post('/imports/preview',200,**marked)
    assert [(r['kind'],r['cents']) for r in checked['rows'][:3]] == [
        ('expense',2000),('income',2000),('expense',500)]
    assert checked['rows'][3]['errors']
    checked = post('/imports/preview',200,**marked,previous_preview=checked['preview_id'],
                   corrections=[dict(line=5,values={'tipo':'receita'})])
    assert not checked['rows'][3]['errors'] and checked['rows'][3]['kind']=='income'
    saved = post('/imports/commit',201,preview_id=checked['preview_id'],lines=[2,3,4,5],allow_duplicates=False)
    assert len(saved['records']) == 4

    post('/movements',201,request_key='historico-do-extrato-qa',account_id=bank,kind='expense',
         amount='4.50',day='2026-06-01',description='Compras da feira QA',contact_id=known_contact,
         category_id=child_id)
    reversed_purchase=post('/movements',201,request_key='historico-estornado-do-extrato-qa',account_id=bank,
                          kind='expense',amount='5.50',day='2026-06-02',description='Compra estornada QA',
                          contact_id=known_contact,category_id=root_id)
    reference='m:'+str(reversed_purchase['movement_id'])
    quote=post('/ledger-reversal-preview',200,request_key='historico-estornar-previa-qa',reference=reference)
    post('/ledger-reversal',201,request_key='historico-estornar-confirma-qa',reference=reference,
         amount='5.50',day='2026-06-03',description='Estorno de compra QA',reason='Operação desfeita QA',
         signature=quote['signature'])
    statement=payload('sugestoes-bb-qa','xlsx',[bb_header,
        ('07/06/2026','Pix - Enviado','07/06 14:17 Casa Exemplo','001','-11,00','Saída'),
        ('08/06/2026','Pix - Enviado','08/06 09:15 Prestador fictício QA','002','-19,00','Saída'),
        ('09/06/2026','Contato de linha desmarcada QA','','003','-17,00','Saída'),
    ]) | dict(default_account_id=bank,import_profile='account-bb')
    before_contacts=request(workspace+'/contacts',200)[0]
    proposed=post('/imports/preview',200,**statement)
    old,new,unselected=proposed['rows']
    assert old['contact_suggestion']=='Casa Exemplo' and not old['contact']
    assert old['description_suggestion']=='Compras da feira QA' and old['description']=='Pix - Enviado - 07/06 14:17 Casa Exemplo'
    assert old['category_suggestion']['id']==child_id and not old['classification']
    assert new['contact_suggestion']=='Prestador fictício QA' and not new['contact']
    assert new['description']=='Pix - Enviado - 08/06 09:15 Prestador fictício QA'
    assert request(workspace+'/contacts',200)[0]==before_contacts
    reviewed=post('/imports/preview',200,**statement,previous_preview=proposed['preview_id'],corrections=[
        dict(line=2,values=dict(aceite_contato=old['contact_suggestion'],aceite_descricao=old['description_suggestion'],
                                aceite_categoria=str(child_id))),
        dict(line=3,values=dict(aceite_contato=new['contact_suggestion'],descricao='Reparo confirmado QA')),
        dict(line=4,values=dict(aceite_contato=unselected['contact_suggestion'])),
    ])
    assert reviewed['rows'][0]['contact_accepted'] and reviewed['rows'][0]['category_accepted']
    assert reviewed['rows'][0]['description_accepted'] and reviewed['rows'][0]['description']=='Compras da feira QA'
    assert reviewed['rows'][1]['description']=='Reparo confirmado QA'
    assert request(workspace+'/contacts',200)[0]==before_contacts
    saved=post('/imports/commit',201,preview_id=reviewed['preview_id'],lines=[2,3],allow_duplicates=False)
    assert saved['count']==2
    contacts=request(workspace+'/contacts',200)[0]
    assert 'Prestador fictício QA' in {row['name'] for row in contacts}
    assert 'Contato de linha desmarcada QA' not in {row['name'] for row in contacts}
    reupload=post('/imports/preview',200,**statement)
    assert all(row['duplicates'] for row in reupload['rows'][:2])

    btg_book=Workbook()
    btg_book.active.title='Capa'
    btg_book.create_sheet('Fundos').append(('Data','Descrição','Valor'))
    btg_cash=btg_book.create_sheet('Conta Corrente')
    btg_cash.append((None,'Data','Descrição','Movimentação R$','Saldo conta investimentos R$'))
    btg_cash.append((None,date(2026,8,1),'Saldo anterior',None,100))
    btg_cash.append((None,date(2026,8,3),'Crédito BTG QA',25,125))
    btg_transit=btg_book.create_sheet('Valores em Trânsito')
    btg_transit.append((None,'Data Liquidação','Descrição','Valor R$'))
    btg_transit.append((None,date(2026,12,2),'Liquidação BTG QA',-4.50))
    with BytesIO() as data:
        btg_book.save(data)
        btg_upload=dict(filename='btg-fixture.xlsx',source='btg-fixture-qa',content=b64encode(data.getvalue()).decode(),
                        default_account_id=bank,import_profile='account-btg')
    btg=post('/imports/preview',200,**btg_upload,previous_preview=reupload['preview_id'])
    assert [(r['planned'],r['kind'],r['cents'],r['day']) for r in btg['rows']]==[
        (False,'income',2500,'2026-08-03'),(True,'expense',450,'2026-12-02')],btg
    assert any('Os saldos declarados do extrato conferem' in notice for notice in btg['rows'][0]['notices'])
    before_cash=next(r['cents'] for r in request(workspace+'/accounts',200)[0] if r['id']==bank)
    post('/imports/commit',201,preview_id=btg['preview_id'],lines=[r['line'] for r in btg['rows']],
         allow_duplicates=False)
    after_cash=next(r['cents'] for r in request(workspace+'/accounts',200)[0] if r['id']==bank)
    assert after_cash==before_cash+2500
    btg_cash.cell(3,5).value=125.01
    changed=BytesIO()
    btg_book.save(changed)
    changed_upload=dict(btg_upload,content=b64encode(changed.getvalue()).decode())
    unmatched=post('/imports/preview',200,**changed_upload,previous_preview=btg['preview_id'])
    assert len(unmatched['rows'])==2
    assert any('R$ 0,01' in notice for notice in unmatched['rows'][0]['notices'])
    assert not any('saldos declarados' in notice for notice in unmatched['rows'][1]['notices'])
    btg_cash.append((None,date(2026,8,4),'Débito BTG QA',-5,120))
    intermediate=BytesIO()
    btg_book.save(intermediate)
    intermediate_upload=dict(btg_upload,content=b64encode(intermediate.getvalue()).decode())
    chain=post('/imports/preview',200,**intermediate_upload,previous_preview=unmatched['preview_id'])
    assert len(chain['rows'])==3
    assert any('divergem na linha 3 em R$ 0,01' in note for note in chain['rows'][0]['notices'])
    btg_cash.cell(3,5).value=125
    btg_cash.append((None,date(2026,8,5),'Movimento sem saldo BTG QA',-8,None))
    partial=BytesIO()
    btg_book.save(partial)
    partial_upload=dict(btg_upload,content=b64encode(partial.getvalue()).decode())
    scoped=post('/imports/preview',200,**partial_upload,previous_preview=chain['preview_id'])
    assert len(scoped['rows'])==4
    assert any('Conferência limitada ao último saldo informado, na linha 4' in note for note in scoped['rows'][0]['notices'])
    print('PASS: BTG XLSX balance check uses only the posted cash sheet, excluding amounts in transit')

    from caixa_pdf import btg_table_rows
    from unittest.mock import patch
    columns=f'{"Data":<18}{"Descrição":<42}{"Débito":<16}{"Crédito":<16}Saldo'
    credit=f'{"05/06/2026":<18}{"Crédito de teste":<42}{"":<16}{"20,00":>10}{"120,00":>16}'
    debit=f'{"06/06/2026":<18}{"Débito de teste":<42}{"10,00":>10}{"110,00":>32}'
    opened=f'{"05/06/2026":<18}{"Saldo inicial":<74}100,00'
    finished=f'{"06/06/2026":<18}{"Saldo final":<74}110,00'
    pdf_pages=['BTG\n'+columns+'\n'+opened+'\n'+credit,debit+'\n'+finished+'\nValores em Trânsito',
               columns+'\n'+debit]
    assert [(r[3],r[4]) for r in btg_table_rows(pdf_pages)]==[('20,00','C'),('10,00','D')]
    rejected_balance=pdf_pages[1].replace('110,00','111,00')
    try:
        btg_table_rows([pdf_pages[0],rejected_balance])
    except ValueError as error:
        assert 'saldo' in str(error)
    else:
        raise AssertionError('Saldo divergente do PDF BTG foi aceito.')
    upload=dict(filename='btg-fixture.pdf',source='btg-pdf-qa',content=b64encode(b'%PDF-1.5').decode())
    with patch('caixa_pdf.extract',return_value=pdf_pages):
        reviewed_pdf=post('/imports/preview',200,**upload,import_profile='account-btg',default_account_id=bank)
        wrongly_card=post('/imports/preview',400,**upload,import_profile='card-btg',default_card_id=card)
    assert 'outra coluna' in wrongly_card['error']
    assert all(not row['errors'] for row in reviewed_pdf['rows'])
    posted_pdf=post('/imports/commit',201,preview_id=reviewed_pdf['preview_id'],lines=[2,3],allow_duplicates=False)
    assert posted_pdf['count']==2
    print('APROVADO: sugestões na tabela do Extrato, gravação por aceite, XLSX BTG e débitos/créditos no PDF.')

    caixa_pages=['Caixa Econômica Federal\nData Mov. Nr. Doc. Histórico Valor Saldo\n'
                 '01/06/2026 000000 Saldo anterior 0,00 C 100,00 D\n'
                 '05/06/2026 000001 Entrada BTG QA 25,00 C 75,00 D\n'
                 '06/06/2026 000002 Saída QA 10,00 D 85,00 D\n'
                 '06/06/2026 000000 Saldo final 0,00 C 85,00 D\n'
                 'Lançamentos futuros\n07/06/2026 000003 Agendamento QA 50,00 D 135,00 D']
    caixa_pdf_upload=dict(filename='caixa-extrato-ficticio.pdf',source='caixa-pdf-qa',
                          content=b64encode(b'%PDF-1.5').decode(),import_profile='account-caixa',
                          default_account_id=bank)
    last=reviewed_pdf['preview_id']
    for text,expected in ((caixa_pages[0],'Os saldos declarados do extrato conferem'),
                          (caixa_pages[0].replace('Saldo final 0,00 C 85,00 D','Saldo final 0,00 C 85,01 D'),'R$ 0,01'),
                          (caixa_pages[0].replace('25,00 C 75,00 D','25,00 C 75,01 D'),
                           'divergem na linha 2 em R$ 0,01'),
                          (caixa_pages[0].replace('Saldo final 0,00 C 85,00 D','Saldo final 9,00 C 85,00 D'),
                           'Não foi possível conferir os saldos declarados')):
        continued='Data Mov. Nr. Doc. Histórico Valor Saldo\n07/06/2026 000003 Agendamento QA 50,00 D 135,00 D'
        with patch('caixa_pdf.extract',return_value=[text,continued,columns]):
            caixa=post('/imports/preview',200,**caixa_pdf_upload,previous_preview=last)
        last=caixa['preview_id']
        assert [(row['kind'],row['cents']) for row in caixa['rows']]==[('income',2500),('expense',1000)]
        assert any(expected in notice for notice in caixa['rows'][0]['notices'])
    print('PASS: Caixa PDF preview checks signed declared balances without importing summaries or future rows')

print('APROVADO: importação nativa, destino OFX, reenvio, mensagens HTTP, limite do cartão e orçamento.')
