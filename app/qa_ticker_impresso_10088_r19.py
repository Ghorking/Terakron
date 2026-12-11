"""1.0088 r19: "INVESTO LFTS F11" (código de 4 letras + espécie, sem LFTS11 escrito) é lido como LFTS11."""
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))
import note_market
from note_market import printed_code, resolve, search_tickers

note_market.suggest_ticker = lambda *a: None  # sem IA no teste
records = {'BOVA11': ['ISHARES BOVA', 'CI', 'BRBOVACTF003', 'COTAHIST', 'ETF'],
           'PETR4': ['PETROBRAS', 'PN', 'BRPETRACNPR6', 'COTAHIST']}
trade = dict(security='INVESTO LFTS F11', market='vista')
assert printed_code('INVESTO LFTS F11') == 'LFTS11'
assert printed_code('ISHARES BOVA CI') == 'BOVA11'
assert printed_code('PETROBRAS PN') is None and printed_code('LFTS F11') is None
match = resolve(trade, records)
assert match['ticker'] == 'LFTS11' and match['category'] == 'ETF' and match['issuer'] == 'INVESTO', match
assert match['isin'] == '' and match['source'] == 'Código impresso na nota'
assert resolve(trade, records, 'LFTS11')['ticker'] == 'LFTS11'
assert not resolve(trade, records, 'PETR4').get('ticker')
for query in ('LFTS11', 'LFTS', 'lfts1'):
    found = search_tickers(trade, records, query)
    assert [m['ticker'] for m in found] == ['LFTS11'], (query, found)
assert search_tickers(trade, records, 'PETR') == []
# Formato antigo continua: código completo impresso.
assert resolve(dict(security='INVESTO LFTB LFTB11 F11', market='vista'), records)['ticker'] == 'LFTB11'
# Código que existe no cadastro segue o cadastro (não deriva).
bova = resolve(dict(security='ISHARES BOVA CI', market='vista'), records)
assert bova['ticker'] == 'BOVA11' and bova['isin'] == 'BRBOVACTF003', bova

# IR da nota editável no Extrato; liquidação da nota continua travada.
import sqlite3
from investment_entry_lock import guard, is_locked, locks
with sqlite3.connect(':memory:') as db:
    db.execute('CREATE TABLE investment_note_settlements(note_id INTEGER, account_id INTEGER, entry_id INTEGER)')
    db.execute('INSERT INTO investment_note_settlements VALUES(77, 9, 4)')
    db.execute('CREATE TABLE investment_note_irrf_entries(note_id INTEGER, entry_id INTEGER)')
    db.execute('INSERT INTO investment_note_irrf_entries VALUES(77, 5)')
    db.execute('CREATE TABLE investment_note_external_irrf(note_id INTEGER, entry_id INTEGER)')
    db.execute('INSERT INTO investment_note_external_irrf VALUES(78, 6)')
    assert locks(db, [4, 5, 6]) == {4: {'asset': None, 'note': 77, 'locked': True},
                                    5: {'asset': None, 'note': 77, 'locked': False},
                                    6: {'asset': None, 'note': 78, 'locked': False}}
    assert is_locked(db, 4) and not is_locked(db, 5) and not is_locked(db, 6)
    for action in ('edit-entry', 'delete-entry', 'realize-entry'):
        guard(db, action, {'entry_id': 5})
        guard(db, action, {'entry_id': 6})
js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
for marker in ("const ledgerLock = investmentLock && investmentLock.locked !== false",
               "pendingInvestmentNote=lock&&lock.note?lock.note:null;",
               "byId('note-history-open').click();showNoteDetail(note);",
               "'Gerado por investimento · editável aqui'"):
    assert marker in js, marker
pages = (root / 'homologacao_paginas_notas.py').read_text('utf-8')
assert "byId('note-finish').onclick=finishNoteBatch;" in pages
assert 'function finishNoteBatch()' in (root / 'outputs' / 'layouts-notas' / 'resultado-lote.js').read_text('utf-8')
print('APROVADO: ticker derivado do código impresso e da espécie (LFTS11); IR editável no Extrato; '
      'Abrir no investimento abre a nota; Encerrar lote leva ao Histórico de notas.')
