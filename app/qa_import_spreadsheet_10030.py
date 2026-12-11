"""Planilhas legadas e CSV com dados sintetizados, sem importar arquivo pessoal."""
from base64 import b64encode
from io import StringIO
import csv
from pathlib import Path
from file_imports import ImportFiles
from spreadsheet_import import SpreadsheetImport

def encode(headers,values,separator=';',encoding='utf-8-sig'):
    stream=StringIO(newline='');writer=csv.writer(stream,delimiter=separator);writer.writerow(headers);writer.writerow(values);return stream.getvalue().encode(encoding)
def read(raw):return ImportFiles.read('qa.csv',b64encode(raw).decode())
def rejects(raw):
    try:read(raw)
    except ValueError:return
    raise AssertionError('Arquivo inválido aceito')
values=['']*27
for key,value in {'Tipo':'Despesa','Status':'Confirmado','Data prevista':'05/11/2026','Data efetiva':'05/11/2026','Valor previsto':'-11,22','Valor efetivo':'-11,22','Descrição':'Açougue; loja "QA"','Conta':'Cartão QA','Cartão':'Portadora QA','Repetição':'Mensal','ID Único':'qa-spreadsheet-27'}.items():values[SpreadsheetImport.HEADERS.index(key)]=value
for encoding,separator in [('utf-8-sig',';'),('utf-8',','),('cp1252',';'),('cp1252',','),('utf-16',';')]:
    raw=encode(SpreadsheetImport.HEADERS,values,separator,encoding);original,rows=read(raw);r=rows[0][1]
    assert original==raw and r['_spreadsheet_export'] and r['cartao']=='Portadora QA' and r['conta']=='Cartão QA'
    assert r['descricao']=='Açougue; loja "QA"' and r['valor']=='11.22' and r['parcelas']=='1' and '_sheet_card_installment_error' not in r
    assert r['id_externo']=='externo:qa-spreadsheet-27' and r['registro']=='realizado'
# Modelo17 e formato nativo continuam aceitos, inclusive vírgula como separador explícito conhecido.
model=['','05/11/2026','-2,50','Compra QA','Cartão QA','','Portadora QA','','','','','','','','','','']
assert read(encode(SpreadsheetImport.MODEL_HEADERS,model,',','cp1252'))[1][0][1]['_sheet_model']
native=['data','tipo','valor','descricao'];row=['05/11/2026','despesa','11,22','Compra QA']
for delimiter in (';',','):assert read(encode(native,row,delimiter))[1][0][1]['valor']=='11,22'
rejects(b'data;tipo;valor\n05/11/2026;despesa;"1,00\n')
rejects(b'data;tipo;valor\n05/11/2026;despesa;1,00;EXTRA\n')
rejects(b'data;tipo;valor\n\x00invalid')
assert read(encode(SpreadsheetImport.HEADERS[:-1],values[:-1]))[1][0][1]['registro']=='realizado'
rejects(encode(SpreadsheetImport.HEADERS,values,encoding='utf-8')+b'\x81')
# Não converter UTF-8 corrompido em CP1252 com acentos trocados.
rejects(encode(SpreadsheetImport.HEADERS,values,encoding='utf-8')+b'\xff')
assert Path('runtime/beta_static/modelo-importacao-terakron.xlsx').is_file()
print('APROVADO: UTF8/BOM,Windows-1252 legado,UTF16BOM,vírgula/ponto e vírgula,cabeçalhos17/27,nativo,acentos/aspas/centavos e uma parcela. Binário,aspas inválidas,colunas extras eUTF8 corrompido recusados; bytes originais preservados.')
