"""Unit closing prices from public B3 COTAHIST archives."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from time import monotonic
from zipfile import BadZipFile, ZipFile
import json

from note_market import download_daily


SOURCE = 'B3 · COTAHIST'


def parse_closing_prices(data, day, *, options=False):
    market_prices = {}
    markets = (b'070', b'080') if options else (b'010', b'020')
    with ZipFile(BytesIO(data)) as archive:
        member, = archive.infolist()
        if member.file_size > 32_000_000:
            raise ValueError('Arquivo B3 excede o limite.')
        prefix = ('01'+day.replace('-', '')).encode('ascii')
        with archive.open(member) as table:
            for row in table:
                market = row[24:27]
                if not row.startswith(prefix) or market not in markets or row[52:56].strip() != b'R$':
                    continue
                raw_price, raw_trades, raw_factor = row[108:121], row[147:152], row[210:217]
                if not all(value.isdigit() and int(value) for value in (raw_price, raw_trades, raw_factor)):
                    continue
                price = Decimal(int(raw_price))/(100*int(raw_factor))
                ticker = row[12:24].decode('ascii').strip()
                isin = row[230:242].decode('ascii').strip()
                if market == b'020':
                    if not ticker.endswith('F'):
                        continue
                    ticker = ticker[:-1]
                key = ticker, isin
                if key not in market_prices or market == b'010':
                    market_prices[key] = format(price, 'f')
    return market_prices


@lru_cache(maxsize=1)
def bundled_prices():
    path = Path(__file__).with_name('b3-fechamentos.json')
    if not path.is_file():
        return {}
    return {day: {(ticker, isin): (price, source[0] if source else SOURCE)
                  for ticker, isin, price, *source in rows}
            for day, rows in json.loads(path.read_text('utf8')).items()}


@lru_cache(maxsize=10)
def _online_prices(day, cache_period, options):
    # 1.0089 r22 (P_COTACAO_FECHAMENTO_01): 2 s era pouco para baixar o arquivo diário da B3, e a falha
    # ficava guardada por 15 minutos; a página caía na cotação de um pregão anterior. Falhas não são guardadas.
    data = download_daily(date.fromisoformat(day), timeout=12)
    return {key:(price,SOURCE) for key,price in parse_closing_prices(data, day, options=options).items()}


def online_prices(day, cache_period, *, options=False):
    try:
        return _online_prices(day, cache_period, options)
    except (OSError, ValueError, BadZipFile):
        return {}


def price_rows(db, cutoff, active_ids, *, recent, history_from=None):
    if not active_ids or not db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_asset_identifiers'").fetchone():
        return []
    tickers = {asset: [ticker, isin] for asset,ticker,isin in db.execute('''
        SELECT t.asset, t.value, i.value FROM investment_asset_identifiers t
        LEFT JOIN investment_asset_identifiers i ON i.asset=t.asset AND i.field='isin'
        WHERE t.field='ticker' AND t.asset IN (SELECT value FROM json_each(?))
        ''', (json.dumps(sorted(active_ids)),))}
    if not tickers:
        return []
    available = {day: prices for day, prices in bundled_prices().items() if day <= cutoff}
    if recent:
        ref = date.fromisoformat(cutoff)
        days = [ref-timedelta(days=offset) for offset in range(7)]
        wanted = {(ticker, isin) for ticker, isin in tickers.values()}
        pending = []
        for day in [d.isoformat() for d in days if d.weekday()<5][:3]:
            local = available.get(day, {})
            symbols = {ticker for ticker, _ in local}
            covered = set(local) | {(ticker, None) for ticker in symbols}
            missing = wanted - covered
            if missing:
                pending.append(day)
            if history_from is None:
                wanted = missing
                if not wanted:
                    break
        if pending:
            period = int(monotonic()//900)
            with ThreadPoolExecutor(max_workers=len(pending)) as workers:
                results = workers.map(online_prices, pending, [period]*len(pending))
                for day, downloaded in zip(pending, results):
                    available[day] = downloaded | available.get(day, {})
    latest = []
    for day, prices in sorted(available.items(), reverse=True):
        # A ticker without a registered ISIN can only use a unique issue at that cutoff.
        candidates = {}
        for (ticker, isin), price in prices.items():
            candidates.setdefault(ticker, {})[isin] = price
        for asset, (ticker, isin) in list(tickers.items()):
            matches = candidates.get(ticker, {})
            record = matches.get(isin) if isin else next(iter(matches.values())) if len(matches)==1 else None
            if record is not None:
                price, source = record
                latest.append((day, asset, price, source))
                if history_from is None or day<history_from:
                    del tickers[asset]
        if not tickers:
            break
    return latest
