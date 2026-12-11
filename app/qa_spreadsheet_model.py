from pathlib import Path
from base64 import b64encode
from file_imports import ImportFiles
from spreadsheet_import import SpreadsheetImport
from zipfile import ZipFile
from io import BytesIO
import xml.etree.ElementTree as ET
payload=Path('runtime/beta_static/modelo-importacao-terakron.xlsx').read_bytes()
try:ImportFiles.read('modelo-importacao-terakron.xlsx',b64encode(payload).decode())
except ValueError as error:assert str(error)=='Arquivo sem lançamentos.',str(error)
else:raise AssertionError('Modelo de download não deve conter transações de exemplo ou reais')
with ZipFile(BytesIO(payload)) as z:
 ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
 strings=[''.join(t.itertext()) for t in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('s:si',ns)] if 'xl/sharedStrings.xml' in z.namelist() else []
 sheet=ET.fromstring(z.read('xl/worksheets/sheet1.xml'));cells=sheet.findall('s:sheetData/s:row',ns)[0].findall('s:c',ns)
 headers=[strings[int(c.find('s:v',ns).text)] if c.get('t')=='s' else (''.join(c.find('s:is',ns).itertext()) if c.find('s:is',ns) is not None else c.find('s:v',ns).text) for c in cells if c.find('s:v',ns) is not None or c.find('s:is',ns) is not None]
 assert headers==list(SpreadsheetImport.ENTRY_HEADERS),(headers,SpreadsheetImport.HEADERS)
assert SpreadsheetImport.is_model([x.casefold() for x in SpreadsheetImport.MODEL_HEADERS])
assert SpreadsheetImport.recognizes([x.casefold() for x in SpreadsheetImport.HEADERS])
assert not SpreadsheetImport.recognizes(['data','valor','descrição'])
for value,kind in [('-5,67','despesa'),('5,67','receita')]:
 data=SpreadsheetImport.adapt(dict(data='01/11/2026',valor=value,descrição='Fictício QA',conta='Conta QA',cartão='Titular'))
 assert data['tipo']==kind and data['valor']=='5.67' and data['cartao']=='Titular' and data['conta']=='Conta QA'
header=';'.join(SpreadsheetImport.MODEL_HEADERS)
row=['','01/11/2026','5,67','Fictício QA','Cartão QA','','Titular','','','','','','','','','','']
content=b64encode((header+'\n'+';'.join(row)+'\n').encode()).decode()
original=ImportFiles.read('modelo.csv',content)[1][0][1]
inverted=ImportFiles.read('modelo.csv',content,invert_sign=True)[1][0][1]
assert original['tipo']=='receita' and inverted['tipo']=='despesa'
assert original['valor']==inverted['valor']=='5.67'
assert 'Sinal do arquivo: positivo (entrada).' in original['_sheet_notices']
assert 'Sinal do arquivo: positivo (entrada).' in inverted['_sheet_notices']
assert 'Inversão aplicada na prévia: saída.' in inverted['_sheet_notices']
transfer={'data':'01/11/2026','valor':'-5,67','descrição':'Transferência fictícia',
          'conta':'Conta QA','conta transferência':'Outra conta QA'}
result=SpreadsheetImport.adapt(transfer,invert_sign=True)
assert (result['tipo'],result['conta'],result['conta_destino'],result['valor'])==(
    'transferencia','Outra conta QA','Conta QA','5.67')
assert 'Sinal do arquivo: negativo (saída).' in result['_sheet_notices']
assert 'Inversão aplicada na prévia: entrada.' in result['_sheet_notices']
print('APROVADO: modelo Excel sem transações,cabeçalhos exatos,modelo17legado reconhecido,CSV equivalente e inversão explícita de sinal corretos.')


