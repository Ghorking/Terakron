"""Cotações de um pregão parcialmente incluído no pacote, com dados fictícios."""
import sqlite3
from unittest.mock import patch

import b3_closing_quotes as closing
import investment_market_reference as reference

day = '2026-12-04'
a = ('AAAA3', 'BRAAAAACNOR1')
b = ('BBBB3', 'BRBBBBACNOR2')
bundle = {day: {a: ('10', 'Acervo B3')}, '2026-12-03': {b: ('18', 'Acervo B3')}}
market = {a: ('11', closing.SOURCE), b: ('20', closing.SOURCE)}
catalog = {ticker: (ticker, 'ON', isin, 'Cadastro do instrumento', 'Ação') for ticker, isin in (a, b)}

with patch.object(reference, 'daily', return_value=catalog), patch.object(reference, 'bundled_prices', return_value=bundle), patch.object(reference, 'online_prices', return_value=market) as remote:
    def lookup(ticker):
        return reference.lookup({'kind': 'stock', 'day': day, 'identifier': ticker})['matches'][0]
    first = lookup(a[0])
    assert first['reference'] == '10'
    remote.assert_not_called()
    second = lookup(b[0])
    assert second.get('reference') == '20', second
    assert second['quote_source'] == closing.SOURCE and second['source'] == catalog[b[0]][3]
    remote.assert_called_once()
    remote.return_value = {(b[0], 'OUTRO-ISIN'): ('999', closing.SOURCE)}
    reference._lookup.cache_clear()
    assert 'reference' not in lookup(b[0])

with sqlite3.connect(':memory:') as db, patch.object(closing, 'bundled_prices', return_value=bundle), patch.object(closing, 'online_prices', side_effect=lambda d, w: market if d == day else {}) as remote:
    db.execute('CREATE TABLE investment_asset_identifiers (asset INTEGER,field TEXT,value TEXT)')
    for asset, (ticker, isin) in enumerate((a, b), 1):
        db.executemany('INSERT INTO investment_asset_identifiers VALUES (?,?,?)', [(asset,'ticker',ticker),(asset,'isin',isin)])
    assert closing.price_rows(db, day, [1], recent=True) == [(day, 1, '10', 'Acervo B3')]
    remote.assert_not_called()
    assert set(closing.price_rows(db, day, [1,2], recent=True)) == {(day, 1, '10', 'Acervo B3'), (day, 2, '20', closing.SOURCE)}
    remote.assert_called_once()
    remote.side_effect = lambda d, w: {}
    assert closing.price_rows(db, day, [2], recent=True) == [('2026-12-03', 2, '18', 'Acervo B3')]
    remote.reset_mock()
    assert (day, 2, '20', closing.SOURCE) not in closing.price_rows(db, day, [2], recent=False)
    remote.assert_not_called()
print('APROVADO: fechamento por ativo e ISIN, data, origem, prioridade local e consulta limitada.')
