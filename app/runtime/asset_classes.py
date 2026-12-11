"""1.0088 r41: classe do ativo pela B3 (FII, FIAGRO, FI-Infra, ETF, BDR) em vez de "Fundo" genérico."""
import re
from datetime import date, timedelta

FUND_SPECIES = ('CI', 'F11')
ETF_WORDS = re.compile(r'ETF|ISHARE|HASH|IT NOW|ITNOW|TREND |INVESTO|INDICE|ÍNDICE|NU REND|BITCOIN|ETHER|GOLD|S&P|SP500|NASDAQ')
LISTED = re.compile(r'[A-Z][A-Z0-9]{3}\d{1,2}')
REVIEWABLE = ('Fundo', 'Ação', 'Outros ativos')


def infer(ticker='', species='', issuer='', category=''):
    """Classe para um ativo de bolsa a partir da categoria, da espécie e do nome de pregão."""
    if category in ('FII', 'FIAGRO', 'FI-Infra', 'ETF', 'ETF de renda fixa', 'BDR', 'Opção'):
        return category
    kind = (species or '').split()[0].upper() if species else ''
    text = ' ' + (issuer or '').upper() + ' '
    ticker = (ticker or '').upper()
    if kind.startswith('DR') or re.fullmatch(r'[A-Z]{4}3[1-59]', ticker):
        return 'BDR'
    if kind in FUND_SPECIES or ticker.endswith('11') and not kind:
        if 'FIAGRO' in text:
            return 'FIAGRO'
        if ' FII ' in text or text.lstrip().startswith('FII') or 'IMOB' in text:
            return 'FII'
        if 'INFRA' in text or 'FI-INFRA' in text:
            return 'FI-Infra'
        if ETF_WORDS.search(text):
            return 'ETF'
        return 'Fundo' if kind else ''
    return 'Ação' if kind else ''


def _records(today):
    from note_market import add_listed_funds, daily
    from pathlib import Path
    local = sorted(Path(__file__).parent.glob('b3-notas-*.json'))
    days = [p.stem.removeprefix('b3-notas-') for p in local]
    candidates = days[::-1][:1] + [(today - timedelta(days=n)).isoformat() for n in range(1, 6)]
    for day in candidates:
        try:
            return daily(day)
        except Exception:
            continue
    return add_listed_funds({}, today.isoformat())


def suggestions(db, today=None, records=None):
    today = today or date.today()
    has = db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_asset_identifiers'").fetchone()
    tickers = dict(db.execute("SELECT asset,value FROM investment_asset_identifiers WHERE field='ticker'")) if has else {}
    rows = []
    for asset, name, kind in db.execute('SELECT id,name,kind FROM investment_assets WHERE active=1 ORDER BY name'):
        if kind not in REVIEWABLE:
            continue
        ticker = (tickers.get(asset) or name or '').strip().upper()
        if not LISTED.fullmatch(ticker):
            # r72: sem código de negociação, o nome do ativo ainda identifica Fiagro (ex.: "FIAGRO ...", "... AGRO").
            if kind != 'FIAGRO' and re.search(r'FIAGRO|\bAGRO\b|AGRONEG', (name or '').upper()):
                rows.append(dict(asset=asset, name=name, ticker='', current=kind, suggested='FIAGRO', source='Nome do ativo'))
            continue
        if records is None:
            records = _records(today)
        record = records.get(ticker)
        if record:
            issuer, species = record[0], record[1]
            category = record[4] if len(record) > 4 else ''
        else:
            issuer = species = category = ''
        new = infer(ticker, species, issuer, category)
        if new and new != kind and not (new == 'Ação' and kind == 'Ação'):
            rows.append(dict(asset=asset, name=name, ticker=ticker, current=kind, suggested=new,
                             source='B3' if record else 'Código de negociação'))
    return rows


def apply(db, confirm, today=None, records=None):
    rows = suggestions(db, today, records)
    if confirm != 'sim':
        return {'suggestions': rows}
    for row in rows:
        db.execute('UPDATE investment_assets SET kind=?,revision=revision+1 WHERE id=? AND kind=?',
                   (row['suggested'], row['asset'], row['current']))
    return {'saved': True, 'changed': len(rows), 'suggestions': rows}
