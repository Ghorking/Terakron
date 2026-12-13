"""1.0089 r22: fatura no padrão MDW (despesas negativas) pelo mapeamento de colunas.

P_IMPORT_SINAL_MDW_CARTAO_01: a coluna Tipo (Despesa/Receita) é sugerida como Entrada ou saída (D/C).
P_IMPORT_DC_NEGATIVO_01: Despesa com valor negativo vira compra pelo valor absoluto; Receita vira crédito.
Dados fictícios, gerados em memória.
"""
import base64, io, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
import openpyxl
from import_column_mapping import ImportColumns

H = ('Tipo','Status','Data prevista','Data efetiva','Venc. Fatura','Valor previsto','Valor efetivo','Descrição','Categoria',
     'Subcategoria','Conta','Conta transferência','Centro','Contato','CPF/CNPJ','Razão social','Forma','Projeto','N. Documento',
     'Observações','Data competência','ID Único','Tags','Cartão','Repetição','Meta de Economia','Data de criação')
ROWS = [('Despesa','Realizado','29/08/2025','29/08/2025','10/03/2026',-199.7,-199.7,'Curso QA 7/12','','','Cartao QA','','','Loja QA','','Loja QA','','','','','','900001','','Portador QA - 1111','Parcelado','','30/08/2025'),
        ('Despesa','Realizado','09/09/2025','09/09/2025','10/03/2026',-28.57,-28.57,'Colcha QA 6/6','','','Cartao QA','','','Casa QA','','','','','','','','900002','','Portador QA - 1111','Único','','10/09/2025'),
        ('Receita','Realizado','12/09/2025','12/09/2025','10/03/2026',15.0,15.0,'Estorno QA','','','Cartao QA','','','Loja QA','','','','','','','','900003','','Portador QA - 1111','Único','','13/09/2025')]
wb = openpyxl.Workbook(); ws = wb.active; ws.append(H)
for row in ROWS: ws.append(row)
buffer = io.BytesIO(); wb.save(buffer)
data = dict(filename='fatura_mdw_qa.xlsx', content=base64.b64encode(buffer.getvalue()).decode(), source='qa-mdw',
            import_profile='card-auto', default_invoice_month='2026-03')
table = ImportColumns.inspect(data)
proposal = table.proposal()
selected = [column.get('suggested') or 'ignore' for column in proposal['columns']]
tipo = H.index('Tipo')
assert selected[tipo] == 'direcao', ('Tipo não sugerido como D/C', selected[tipo])
mapping = list(selected)
for name, role in (('Data efetiva','data'),('Valor efetivo','valor'),('Descrição','descricao'),('Cartão','cartao')):
    mapping[H.index(name)] = role
for index, role in enumerate(mapping):
    if role in ('data','valor','descricao','cartao') and H[index] not in ('Data efetiva','Valor efetivo','Descrição','Cartão'):
        mapping[index] = 'ignore'
# Uma coluna por campo: Razão social fica de fora se competir com Contato.
for index, role in enumerate(mapping):
    if role and mapping.index(role) != index:
        mapping[index] = 'ignore'
raw, records = table.prepare(mapping)
values = [(r.get('descricao'), r.get('valor'), r.get('tipo'), bool(r.get('_invoice_non_purchase')), r.get('_sheet_error')) for _, r in records]
print(values)
by = {v[0]: v for v in values}
assert by['Curso QA 7/12'][1] in ('199.70', '199.7') and not by['Curso QA 7/12'][3] and not by['Curso QA 7/12'][4], by['Curso QA 7/12']
assert by['Colcha QA 6/6'][1] in ('28.57',) and not by['Colcha QA 6/6'][3] and not by['Colcha QA 6/6'][4], by['Colcha QA 6/6']
assert by['Estorno QA'][3], by['Estorno QA']
print('APROVADO: fatura MDW com despesas negativas lida como compras; Receita como crédito.')

# 1.0089 r22: CSV pelo mapeamento nativo (o caminho usado pela tela) aceita Tipo na fatura e sugere Data/Valor efetivos.
import import_native_columns as native
csv = ('Tipo;Status;Data efetiva;Valor efetivo;Descri\u00e7\u00e3o;Contato\n'
       'Despesa;Realizado;29/08/2025;-199,70;Curso QA 7/12;Loja QA\n'
       'Receita;Realizado;12/09/2025;15,00;Estorno QA;Loja QA\n'
       'D;Realizado;13/09/2025;10,00;Outra QA;Loja QA\n')
table2 = native.ImportColumns.inspect(dict(filename='fatura_qa.csv', content=base64.b64encode(csv.encode()).decode(),
                                          source='qa', import_profile='card-auto'))
proposal2 = table2.proposal(analyze_samples=True)
mapping2 = [c['suggested'] or 'ignore' for c in proposal2['columns']]
assert mapping2[:4] == ['direcao', 'ignore', 'data', 'valor'], mapping2
_, records2 = table2.prepare(mapping2)
got = {r['descricao']: (r['valor'], bool(r.get('_invoice_non_purchase'))) for _, r in records2}
assert got['Curso QA 7/12'] == ('199.70', False), got
assert got['Estorno QA'][1], got
assert got['Outra QA'] == ('10.00', False), got
assert native.card_signed_amount('(5,00)', 'Receita') == '-5,00'
print('APROVADO: CSV de fatura com Tipo pelo mapeamento nativo.')