"""r72: CNPJ de fundos listados (FII) pelo ISIN, nos dados abertos da CVM (informe mensal de FII).

A B3 não publica o CNPJ dos fundos na consulta usada pelos proventos; a CVM publica, por fundo, o CNPJ e o ISIN
da cota. Os arquivos ficam em cache na memória por algumas horas. Nada é gravado aqui sem pedido: backfill só
preenche o CNPJ que estiver vazio.
"""

import csv
import io
import time
import zipfile
from datetime import date
from urllib.request import Request, urlopen

from investment_records import canonical_cnpj

URL = 'https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_{year}.zip'
_cache = {'at': 0.0, 'map': {}}


def _load_year(year):
    data = urlopen(Request(URL.format(year=year), headers={'User-Agent': 'TeraKron'}), timeout=30).read()
    archive = zipfile.ZipFile(io.BytesIO(data))
    name = next(n for n in archive.namelist() if 'geral' in n)
    found = {}
    for row in csv.DictReader(archive.read(name).decode('latin-1').splitlines(), delimiter=';'):
        isin = (row.get('Codigo_ISIN') or '').strip().upper()
        cnpj = (row.get('CNPJ_Fundo_Classe') or row.get('CNPJ_Fundo') or '').strip()
        if isin.startswith('BR') and cnpj:
            found[isin] = (cnpj, (row.get('Nome_Fundo_Classe') or row.get('Nome_Fundo') or '').strip())
    return found


def table():
    if _cache['map'] and time.time() - _cache['at'] < 6 * 3600:
        return _cache['map']
    found = {}
    year = date.today().year
    for y in (year - 1, year):  # o ano corrente prevalece
        try:
            found.update(_load_year(y))
        except Exception:
            continue
    if found:
        _cache.update(at=time.time(), map=found)
    return found


def lookup(isin):
    """(CNPJ formatado, nome) do fundo pelo ISIN da cota; None se não achar ou a CVM não responder."""
    isin = (isin or '').strip().upper()
    if not isin.startswith('BR'):
        return None
    hit = table().get(isin)
    if not hit:
        return None
    try:
        canonical_cnpj(hit[0])
    except Exception:
        return None
    return hit


def pending(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_asset_identifiers'").fetchone():
        return []
    return db.execute('''SELECT a.id,a.name,i.value FROM investment_assets a
        JOIN investment_asset_identifiers i ON i.asset=a.id AND i.field='isin'
        WHERE a.active=1 AND NOT EXISTS (SELECT 1 FROM investment_asset_identifiers c WHERE c.asset=a.id AND c.field='cnpj')
        ORDER BY a.name''').fetchall()


def backfill(db, confirm):
    """Lista (confirm '') ou preenche (confirm 'sim') o CNPJ vazio dos fundos encontrados na CVM."""
    rows = []
    for asset, name, isin in pending(db):
        hit = lookup(isin)
        if hit:
            rows.append((asset, name, hit[0]))
    if confirm == 'sim':
        for asset, _, cnpj in rows:
            db.execute('INSERT OR IGNORE INTO investment_asset_identifiers(asset,field,value) VALUES(?,?,?)',
                       (asset, 'cnpj', canonical_cnpj(cnpj)))
    return rows
