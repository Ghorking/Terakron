"""1.0088 r31: importar posições iniciais de planilha (modelo simples e quadro do relatório de IR), dados fictícios."""
import base64
import io
import sqlite3
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))
from openpyxl import Workbook  # noqa: E402
import investment_records as ir  # noqa: E402
import position_import as pi  # noqa: E402
from finance_validation import FinanceValidationError  # noqa: E402


def xlsx(pages):
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in pages:
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
    data = io.BytesIO()
    wb.save(data)
    return base64.b64encode(data.getvalue()).decode()


HEAD = [None, 'Descrição', 'Quantidade', 'Preço médio (R$)', 'Valor de aquisição (R$)', 'Saldo / valor (R$)', 'Conferir no PDF']
report = xlsx([
    ('Página 1', [[None, 'Relatório fictício'], [None, 'Posição em 31/12/2025'], HEAD,
                  [None, 'Ações', None, None, 1000, 1100],
                  [None, 'ABCD3', 10, 50, 500, 520],
                  [None, '60.872.504/0001-23'],
                  [None, 'EFGH4', 20, None, 500, 580]]),
    ('Página 2', [HEAD,
                  [None, 'WXYZ34', 5, 10, 50, 60],
                  [None, 'Fundos de investimentos', None, None, 900, 950],
                  [None, 'FUNDO FICTICIO RENDA FIXA'],
                  [None, 'CREDITO PRIVADO', 100, 9, 900, 950],
                  [None, 'LONGO PRAZO'],
                  [None, 'Títulos Privados', None, None, None, 3000],
                  [None, 'CRA FICTICIO JUL/29', None, None, None, 3000],
                  [None, 'Opções', None, None, 10, 5],
                  [None, 'ABCDA123', 100, 0.1, 10, 5],
                  [None, 'ABCDB999', 100, 11500000, '141', 6, 'Coluna 2'],
                  [None, 'Debêntures', None, None, 0, 0],
                  [None, 'Créditos em trânsito'],
                  [None, 'JCP ABCD3', None, None, None, 4.5]]),
])
db = sqlite3.connect(':memory:')
db.executescript("CREATE TABLE accounts(id INTEGER PRIMARY KEY,name TEXT,active INT,account_type TEXT);"
                 "INSERT INTO accounts VALUES(1,'Corretora',1,'brokerage');")
ir.save(db, 'asset-add', {'name': 'ABCD3', 'asset_class': 'Ação', 'ticker': 'ABCD3'})
result = pi.preview(db, 'posicoes.xlsx', report, 1, '2025-12-31')
rows = {r['name']: r for r in result['rows']}
assert result['detected_day'] == '2025-12-31'
assert rows['ABCD3']['asset_id'] == 1 and rows['ABCD3']['cnpj'] == '60872504000123' and rows['ABCD3']['quote'] == '52'
assert rows['EFGH4']['average_price'] == '25' and rows['EFGH4']['computed']
assert rows['WXYZ34']['kind'] == 'BDR', rows['WXYZ34']
fund = rows['FUNDO FICTICIO RENDA FIXA CREDITO PRIVADO LONGO PRAZO']
assert fund['kind'] == 'Fundo de renda fixa' and fund['quantity'] == '100' and fund['status'] == 'pronta'
cra = rows['CRA FICTICIO JUL/29']
assert cra['kind'] == 'CRA' and cra['by_value'] and cra['quantity'] == '1' and cra['quote'] == '3000'
assert rows['ABCDA123']['kind'] == 'Opção' and rows['ABCDA123']['ticker'] == 'ABCDA123'
assert rows['ABCDB999']['status'] == 'conferir' and len(rows['ABCDB999']['notes']) >= 2
assert rows['JCP ABCD3']['status'] == 'ignorada'
assert result['totals'] == {'pronta': 6, 'conferir': 1, 'registrada': 0, 'ignorada': 1}, result['totals']

# Registro pelas operações existentes, como a tela faz; a nova prévia marca como já registrada.
for row in result['rows']:
    if row['status'] != 'pronta':
        continue
    asset = row['asset_id'] or ir.save(db, 'asset-add', {k: v for k, v in dict(name=row['name'], asset_class=row['kind'],
                                                                               ticker=row['ticker'], cnpj=row['cnpj']).items() if v})['asset_id']
    position = dict(account='1', asset=str(asset), day='2025-12-31', quantity=row['quantity'])
    if row['average_price']:
        position['average_price'] = row['average_price']
    ir.save(db, 'position-add', position)
    if row['quote']:
        ir.save(db, 'quote-add', dict(asset=str(asset), day='2025-12-31', price=row['quote'], source='Posição importada'))
again = pi.preview(db, 'posicoes.xlsx', report, 1, '2025-12-31')
assert again['totals']['registrada'] == 6 and again['totals']['pronta'] == 0, again['totals']
assert db.execute('SELECT count(*) FROM investment_positions').fetchone()[0] == 6

simple = 'Classe;Ativo;Código;Quantidade;Preço médio;Saldo\nFII;Fundo Imobiliário Fictício;FICT11;10;100,50;1.050,00\nCDB;CDB Banco Fictício;;;;2.000,00\nAção;Ação Negativa Fictícia;NEGF3;10;5,00;-50,00\n'
csv_rows = pi.preview(db, 'modelo.csv', base64.b64encode(simple.encode('utf-8')).decode(), 1, '2026-01-01')['rows']
assert csv_rows[0]['kind'] == 'FII' and csv_rows[0]['ticker'] == 'FICT11' and csv_rows[0]['quote'] == '105'
assert csv_rows[1]['kind'] == 'CDB' and csv_rows[1]['by_value'] and csv_rows[1]['quote'] == '2000'
assert csv_rows[2]['status'] == 'conferir' and csv_rows[2]['value'] == '-50' and not csv_rows[2]['quote'], csv_rows[2]
for name, content in (('x.pdf', 'JVBERg=='), ('vazio.csv', base64.b64encode(b'a;b\n1;2\n').decode())):
    try:
        pi.preview(db, name, content, 1, '2026-01-01')
    except (FinanceValidationError, ValueError):
        pass
    else:
        raise AssertionError(name)

js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
for marker in ("'positions-import':['Importar posições de uma planilha',['account','day']]", 'function renderPositionsImport(box)',
               "imports/positions-preview", "action('Importar posições',()=>manage('positions-import'))",
               "if(choice.value==='positions-import'){if(positionsImport)await positionsImport.submit();return;}",
               "submit.textContent=mode==='positions-import'?'Registrar posições marcadas'"):
    assert marker in js, marker
http = (root / 'runtime' / 'beta_access_http.py').read_text('utf-8')
assert '|ai-suggest|positions-preview)' in http and "elif action == 'positions_preview':" in http
assert 'def positions_preview(self, token, workspace, data):' in (root / 'runtime' / 'beta_imports.py').read_text('utf-8')
assert "('importar-posicoes','Importar posições de uma planilha'" in (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
print('APROVADO: importar posições iniciais (relatório de IR em planilha e modelo CSV), prévia e registro.')
