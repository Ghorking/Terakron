"""r70: leitura da nota de empréstimo de ativos (BTC) da XP.

A nota traz, por contrato, o lado (Doador ou Tomador), o papel e o valor líquido (remuneração menos emolumentos,
corretagem e IR). Para o Extrato e o histórico do ativo, os contratos do mesmo papel e lado são somados:
Doador gera crédito (Aluguel de ações · crédito) e Tomador gera débito (Aluguel de ações · débito).
Nada é gravado aqui: a prévia vira registros pelo mesmo fluxo do Registrar provento.
"""

from decimal import Decimal
import re
import unicodedata

from finance_validation import FinanceValidationError


def _fold(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c)).upper()


def _money(text):
    text = text.strip()
    if not re.fullmatch(r'-?[0-9]{1,3}(\.[0-9]{3})*,[0-9]{2}', text):
        raise ValueError(text)
    return int(Decimal(text.replace('.', '').replace(',', '.')) * 100)


def _day(text):
    d, m, y = text.split('/')
    return f'{y}-{m}-{d}'


def is_btc_note(pages):
    return bool(pages) and 'NOTA DE EMPRESTIMO' in _fold(pages[0][:400])


def parse(pages):
    """Devolve número, datas, contratos e o total líquido da nota. Levanta ValueError se a estrutura não fechar."""
    if not is_btc_note(pages):
        raise ValueError('O arquivo não é uma nota de empréstimo de ativos (BTC).')
    # O texto pode vir em colunas (um rótulo por linha) ou em linhas com vários rótulos: lê-se o texto corrido.
    text = ' '.join(_fold(' '.join(pages)).split())
    found = re.search(r'NOTA DE EMPRESTIMO.*?(\d{2}/\d{2}/\d{4})\s*-\s*\d{2}:\d{2}\s+(\d{2}/\d{2}/\d{4})\s+(\d+)', text)
    if not found:
        raise ValueError('Não encontrei a data de liquidação e o número da nota.')
    emission, settlement, number = _day(found[1]), _day(found[2]), found[3]
    body, _, summary_text = text.partition('RESUMO FINANCEIRO')
    money = r'(-?[0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2})'
    contracts = []
    for block in body.split('LADO:')[1:]:
        side = block.split()[0] if block.split() else ''
        if side not in ('DOADOR', 'TOMADOR'):
            raise ValueError('Lado do contrato não reconhecido.')
        ticker = re.search(r'PAPEL:\s*([A-Z0-9]{4,12})\b', block)
        net = re.search(r'VALOR LIQUIDO:?\s*' + money, block)
        contract = re.search(r'CONTRATO:\s*([0-9-]+)', block)
        quantity = re.search(r'QTD\. LIQUIDACAO:\s*([0-9.]+)', block)
        if not ticker or not net:
            raise ValueError('Contrato sem papel ou valor líquido.')
        contracts.append(dict(side='doador' if side == 'DOADOR' else 'tomador', ticker=ticker[1],
                              contract=contract[1] if contract else '',
                              quantity=quantity[1].replace('.', '') if quantity else '', net_cents=_money(net[1])))
    if not contracts:
        raise ValueError('A nota não tem contratos.')
    totals = re.findall(r'VALOR LIQUIDO:?\s*' + money, summary_text)
    summary = _money(totals[-1]) if totals else None
    total = sum(c['net_cents'] for c in contracts)
    # A XP arredonda cada contrato: diferença de até 1 centavo por contrato fica com o total impresso no resumo.
    if summary is not None and abs(summary - total) > len(contracts):
        raise ValueError('A soma dos contratos não fecha com o valor líquido do resumo financeiro.')
    if summary is not None and summary != total:
        biggest = max(contracts, key=lambda c: abs(c['net_cents']))
        biggest['net_cents'] += summary - total
        total = summary
    groups = {}
    for c in contracts:
        key = (c['ticker'], c['side'])
        group = groups.setdefault(key, dict(ticker=c['ticker'], side=c['side'], contracts=0, net_cents=0))
        group['contracts'] += 1
        group['net_cents'] += c['net_cents']
    return dict(number=number, emission=emission, settlement=settlement, net_cents=total,
                summary_cents=summary, groups=list(groups.values()))


HEADER = r'NOTA DE EMPRESTIMO.*?(\d{2}/\d{2}/\d{4})\s*-\s*\d{2}:\d{2}\s+(\d{2}/\d{2}/\d{4})\s+(\d+)'


def parse_all(pages):
    """Um PDF pode reunir várias notas (ex.: extrato mensal de aluguel): separa as páginas pelo número da nota."""
    groups, current = [], None
    for page in pages:
        found = re.search(HEADER, ' '.join(_fold(page[:1500]).split()))
        number = found[3] if found else None
        if number and (current is None or current[0] != number):
            current = (number, [])
            groups.append(current)
        if current is None:
            raise ValueError('O arquivo não é uma nota de empréstimo de ativos (BTC).')
        current[1].append(page)
    return [parse(group) for _, group in groups]


def preview(db, content, account=None):
    from investment_notes import extract_note_document
    _, pages = extract_note_document(content)
    try:
        notes = parse_all(pages)
    except ValueError as error:
        raise FinanceValidationError(str(error)) from None
    return dict(notes=[_rows(db, note, account) for note in notes])


def _rows(db, note, account):
    from b3_corporate_events import ticker_of
    ids = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_asset_identifiers'").fetchone():
        for asset, field, value in db.execute('SELECT asset,field,value FROM investment_asset_identifiers'):
            ids.setdefault(asset, {})[field] = value
    assets = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_assets'").fetchone():
        for ident, name in db.execute('SELECT id,name FROM investment_assets WHERE active=1'):
            code = (ticker_of(name, ids.get(ident, {})) or '').upper()
            if code:
                assets.setdefault(code, (ident, name))
    rows = []
    for group in note['groups']:
        if not group['net_cents']:
            continue
        found = assets.get(group['ticker'])
        kind = 'btc' if group['net_cents'] > 0 else 'btc_debit'
        receipt = f"BTC nota {note['number']} {group['ticker']}"
        done = False
        if found and account and db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_payouts'").fetchone():
            done = bool(db.execute('SELECT 1 FROM investment_payouts WHERE asset=? AND cash_account=? AND payout_type=? '
                                   'AND settlement_day=? AND receipt=? COLLATE NOCASE',
                                   (found[0], account, kind, note['settlement'], receipt)).fetchone())
        rows.append(dict(ticker=group['ticker'], side=group['side'], contracts=group['contracts'],
                         net=f"{abs(group['net_cents']) / 100:.2f}", signed_cents=group['net_cents'], payout_type=kind,
                         asset=found[0] if found else None, asset_name=found[1] if found else None,
                         receipt=receipt, registered=done))
    return dict(number=note['number'], emission=note['emission'], settlement=note['settlement'],
                net_cents=note['net_cents'], rows=rows)
