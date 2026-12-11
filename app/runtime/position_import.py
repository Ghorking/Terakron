"""1.0088 r31: leitura de posições iniciais em planilha (XLSX ou CSV), somente prévia.

Aceita o modelo simples (Classe, Ativo, Código, Quantidade, Preço médio, Valor de aquisição, Saldo)
e o quadro "Posição em 31/12/AAAA" do relatório de IR exportado para planilha, com grupos
(Ações, FIIs, Fundos...), linhas de CNPJ e nomes de fundos em várias linhas.
Nada é gravado aqui: o registro usa as operações de posição inicial já existentes.
"""
import csv
import io
import re
import unicodedata
import zipfile
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from file_imports import ImportFiles
from finance_validation import FinanceValidationError
from investment_records import CLASSES, PRIVATE_TITLES, canonical_cnpj

MAX_ROWS = 600
BY_VALUE = set(PRIVATE_TITLES) | {'CDB', 'COE'}
GROUPS = {
    'acoes': 'Ação', 'acao': 'Ação', 'fiis': 'FII', 'fii': 'FII', 'fiagro': 'FIAGRO', 'fiagros': 'FIAGRO',
    'fundos de investimentos': 'Fundo', 'fundos de investimento': 'Fundo', 'fundos': 'Fundo',
    'etfs renda fixa': 'ETF de renda fixa', 'etfs de renda fixa': 'ETF de renda fixa', 'etfs': 'ETF', 'etf': 'ETF',
    'bdrs': 'BDR', 'bdr': 'BDR', 'titulos privados': 'Título', 'renda fixa': 'Título', 'tesouro direto': 'Tesouro Direto',
    'opcoes': 'Opção', 'outros ativos': 'Outros ativos', 'debentures': 'Debênture', 'criptomoedas': 'Criptomoeda',
    'fi-infra': 'FI-Infra', 'fi infra': 'FI-Infra', 'coe': 'COE',
}
HEADERS = {
    'name': ('ativo', 'descricao', 'nome', 'produto'), 'kind': ('classe', 'tipo'), 'ticker': ('codigo', 'ticker'),
    'quantity': ('quantidade', 'qtd'), 'average': ('preco medio',), 'cost': ('valor de aquisicao', 'custo', 'valor aplicado'),
    'value': ('saldo', 'valor atual', 'valor de mercado', 'valor na data'), 'check': ('conferir',), 'cnpj': ('cnpj',),
}
CNPJ = re.compile(r'^\s*\d{2}\.\d{3}\.\d{3}\s*/\s*\d{4}\s*-?\s*\S{1,3}\s*$')
TICKER = re.compile(r'^[A-Z]{4}(?:\d{1,2}[A-Z]?|[A-X]\d{2,3})$')
DAY = re.compile(r'posi[cç][aã]o em (\d{2})/(\d{2})/(\d{4})', re.I)


def fold(value):
    text = unicodedata.normalize('NFKD', str(value)).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\s+', ' ', re.sub(r'\(r\$\)|[()]', ' ', text)).strip()


def number(value):
    """Número da célula; texto ambíguo (como 3.331) vira None e a linha pede conferência."""
    if isinstance(value, bool) or value is None or value == '':
        return None
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip().replace('R$', '').replace(' ', '')
    if re.fullmatch(r'-?\d{1,3}(\.\d{3})+,\d+|-?\d+,\d+', text):
        text = text.replace('.', '').replace(',', '.')
    elif not re.fullmatch(r'-?\d+(\.\d{1,2})?', text):
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def plain(value, places):
    if value is None:
        return ''
    quantum = Decimal(1).scaleb(-places)
    text = format(value.quantize(quantum, ROUND_HALF_UP).normalize(), 'f')
    return '0' if text in ('-0', '') else text


def sheets(filename, content):
    raw, suffix = ImportFiles.upload(filename, content)
    if suffix == '.csv':
        for encoding in ('utf-8-sig', 'cp1252'):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        delimiter = ';' if text.count(';') >= text.count(',') else ','
        return [('CSV', list(csv.reader(io.StringIO(text), delimiter=delimiter)))]
    if suffix != '.xlsx':
        raise FinanceValidationError('Envie a planilha em .xlsx ou .csv.', code='204')
    try:
        from defusedxml.ElementTree import fromstring
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if len(infos) > 1000 or sum(i.file_size for i in infos) > 20 * 1024 * 1024:
                raise FinanceValidationError('Excel excessivo para a importação de posições.', code='204')
            for info in infos:
                name = info.filename.lower()
                if info.flag_bits & 1 or 'vbaproject' in name or '/externallinks/' in name or '/embeddings/' in name:
                    raise FinanceValidationError('Excel com senha, macro, vínculo externo ou objeto incorporado não é aceito.', code='204')
                if name.endswith(('.xml', '.rels')):
                    fromstring(archive.read(info), forbid_dtd=True)
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        try:
            return [(ws.title, [list(row) for row in ws.iter_rows(values_only=True)][:2000]) for ws in workbook.worksheets[:40]]
        finally:
            workbook.close()
    except FinanceValidationError:
        raise
    except Exception:
        raise FinanceValidationError('Não foi possível ler a planilha. Confira o arquivo e tente novamente.', code='204') from None


def header_map(row):
    found = {}
    for index, cell in enumerate(row):
        if cell is None:
            continue
        label = fold(cell)
        for key, names in HEADERS.items():
            if key not in found and any(label.startswith(name) for name in names):
                found[key] = index
                break
    return found if 'name' in found and ('quantity' in found or 'value' in found) else None


def kind_for(group, name, ticker):
    upper = fold(name).upper()
    if group == 'Ação' and ticker and re.fullmatch(r'[A-Z]{4}3[2-5]', ticker):
        return 'BDR'
    if group == 'Fundo':
        if 'MULTIMERCADO' in upper:
            return 'Fundo multimercado'
        if 'RENDA FIXA' in upper or re.search(r'\bRF\b', upper):
            return 'Fundo de renda fixa'
        if 'ACOES' in upper:
            return 'Fundo de ações'
        return 'Fundo'
    if group in ('Título', 'Outros ativos'):
        for prefix, kind in (('COE', 'COE'), ('CRA', 'CRA'), ('CRI', 'CRI'), ('LCA', 'LCA'), ('LCI', 'LCI'),
                             ('DEB', 'Debênture'), ('LIG', 'LIG'), ('LF ', 'LF')):
            if upper.startswith(prefix):
                return kind
        if 'CDB' in upper:
            return 'CDB'
        return 'Outros ativos'
    return group


def read(filename, content):
    rows, day = [], None
    # Grupo e linhas pendentes continuam entre abas: cada página do relatório vira uma aba.
    columns, group, pending, last = None, None, [], None
    for title, table in sheets(filename, content):
        columns = None
        for number_line, raw in enumerate(table, 1):
            cells = list(raw or [])
            texts = [str(c).strip() for c in cells if isinstance(c, str) and c.strip()]
            joined = ' '.join(texts)
            if not day and (match := DAY.search(joined)):
                day = f'{match[3]}-{match[2]}-{match[1]}'
            mapped = header_map(cells)
            if mapped:
                columns = mapped
                continue
            if columns is None:
                continue
            cell = lambda key: cells[columns[key]] if key in columns and columns[key] < len(cells) else None
            name = cell('name')
            name = str(name).strip() if name not in (None, '') else ''
            values = {key: number(cell(key)) for key in ('quantity', 'average', 'cost', 'value')}
            raw_values = {key: cell(key) for key in ('quantity', 'average', 'cost', 'value')}
            if not name:
                continue
            key = fold(name)
            if key in GROUPS:
                group, pending, last = GROUPS[key], [], None
                continue
            if 'quantidade' in key or key.startswith(('c xp-', 'conta')) or re.fullmatch(r'[,.\-\s]*', name):
                continue
            if CNPJ.match(name):
                if last and not last.get('cnpj'):
                    try:
                        last['cnpj'] = canonical_cnpj(re.sub(r'\s+', '', name).upper())
                    except FinanceValidationError:
                        last['notes'].append('CNPJ ilegível na planilha: ' + name)
                pending = []
                continue
            if all(v in (None, '') for v in raw_values.values()):
                if last and last['kind'].startswith('Fundo') and not last.get('cnpj') and not pending and last['continued'] < 2:
                    last['name'] = (last['name'] + ' ' + name).strip()
                    last['continued'] += 1
                else:
                    pending.append(name)
                continue
            full = ' '.join([*pending, name]).strip()
            if fold(' '.join(pending)).startswith('creditos'):
                group = 'Créditos'
            pending = []
            if group == 'Créditos':
                full = re.sub(r'(?i)^cr[eé]ditos em tr[aâ]nsito\s*', '', full)
            if group == 'Tesouro Direto' and 'Tesouro' in full:
                full = full[full.index('Tesouro'):]
            ticker = str(cell('ticker') or '').strip().upper() or (full.upper() if TICKER.match(full.upper()) else '')
            stated = str(cell('kind') or '').strip()
            kind = stated if stated in CLASSES else kind_for(group or 'Outros ativos', full, ticker)
            row = dict(sheet=title, line=number_line, name=full[:100], kind=kind, ticker=ticker if TICKER.match(ticker) else '',
                       cnpj='', notes=[], continued=0, **values)
            if cell('cnpj'):
                try:
                    row['cnpj'] = canonical_cnpj(str(cell('cnpj')).strip().upper())
                except FinanceValidationError:
                    row['notes'].append('CNPJ inválido na planilha.')
            check = cell('check')
            if check not in (None, ''):
                row['notes'].append('Marcada para conferir no original: ' + str(check)[:80])
            for field, label in (('quantity', 'Quantidade'), ('average', 'Preço médio'), ('cost', 'Valor de aquisição'), ('value', 'Saldo')):
                if raw_values[field] not in (None, '') and values[field] is None:
                    row['notes'].append(f'{label} ilegível: {raw_values[field]}')
            rows.append(row)
            last = row
            if len(rows) > MAX_ROWS:
                raise FinanceValidationError(f'A planilha tem mais de {MAX_ROWS} posições. Divida o arquivo.', code='204')
    if not rows:
        raise FinanceValidationError('Nenhuma posição encontrada. Use colunas como Ativo, Quantidade, Preço médio e Saldo.', code='204')
    return rows, day


def review(row):
    """Calcula os campos de registro e decide se a linha está pronta ou pede conferência."""
    q, avg, cost, value = row.pop('quantity'), row.pop('average'), row.pop('cost'), row.pop('value')
    row.pop('continued', None)
    if row['kind'] == 'Créditos':
        row.update(by_value=False, quantity='', average_price='', cost='', value=plain(value, 2), quote='', status='ignorada')
        row['notes'].append('Crédito a receber (provento ou venda): não é posição. Registre no Extrato quando cair na conta.')
        return row
    by_value = row['kind'] in BY_VALUE and q is None
    if by_value:
        if value is None or value <= 0:
            row['notes'].append('Informe o saldo do título na data.')
        quantity, average, quote = Decimal(1), cost, value
    else:
        quantity, average, quote = q, avg, None
        if q is None or q == 0:
            row['notes'].append('Quantidade ausente.')
        elif q < 0 and row['kind'] not in ('Opção', 'Derivativo'):
            row['notes'].append('Quantidade negativa.')
        else:
            if avg is None and cost is not None:
                average = cost / q
                row['computed'] = 'Preço médio calculado pelo valor de aquisição.'
            elif avg is not None and cost is not None and abs(q * avg - cost) > max(Decimal('0.05'), abs(cost) * Decimal('0.005')):
                row['notes'].append('Quantidade × preço médio não confere com o valor de aquisição.')
            if value is not None and value < 0 and row['kind'] not in ('Opção', 'Derivativo'):
                row['notes'].append('Saldo negativo: confira o valor na data.')
            elif value is not None:
                quote = value / q
    row.update(by_value=by_value, quantity=plain(quantity, 8), average_price=plain(average, 8) if average and average > 0 else '',
               cost=plain(cost, 2), value=plain(value, 2), quote=plain(quote, 8) if quote and quote > 0 else '')
    row['status'] = 'conferir' if row['notes'] else 'pronta'
    return row


def preview(db, filename, content, account, day):
    rows, detected = read(filename, content)
    names, tickers = {}, {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_assets'").fetchone():
        for ident, name, kind, active in db.execute('SELECT id,name,kind,active FROM investment_assets'):
            names[fold(name)] = (ident, kind, active)
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_asset_identifiers'").fetchone():
            for ident, value in db.execute("SELECT asset,value FROM investment_asset_identifiers WHERE field='ticker'"):
                tickers[value] = ident
    positions = set()
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_positions'").fetchone():
        positions = {r[0] for r in db.execute('SELECT asset FROM investment_positions WHERE account=? AND day=?', (account, day))}
    for row in rows:
        review(row)
        found = tickers.get(row['ticker']) if row['ticker'] else None
        if found is None and fold(row['name']) in names:
            found, kind, active = names[fold(row['name'])]
            if not active:
                row['notes'].append('Ativo inativo no cadastro: reative antes de importar.')
                row['status'] = 'conferir'
        row['asset_id'] = found
        if row['status'] == 'ignorada':
            continue
        if found is not None and found in positions:
            row['status'] = 'registrada'
            row['notes'].append('Já existe posição deste ativo nesta conta e data.')
    totals = {status: sum(r['status'] == status for r in rows) for status in ('pronta', 'conferir', 'registrada', 'ignorada')}
    return {'rows': rows, 'detected_day': detected, 'totals': totals}
