"""1.0088 r14: lançamentos gerados por investimento ficam travados no Extrato, com dados fictícios."""
import sqlite3
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))

from finance_validation import FinanceValidationError  # noqa: E402
from investment_entry_lock import guard, locks, entry_for_reference  # noqa: E402


def refused(call):
    try:
        call()
    except FinanceValidationError as error:
        assert 'Abrir no investimento' in str(error), str(error)
    else:
        raise AssertionError('Deveria recusar o comando no Extrato.')


with sqlite3.connect(':memory:') as db:
    db.execute('CREATE TABLE lifecycle_entries(id INTEGER PRIMARY KEY, movement_id INTEGER, transfer_id INTEGER)')
    db.executemany('INSERT INTO lifecycle_entries VALUES(?,?,?)', [(1, 11, None), (2, 12, None), (3, None, 13), (4, 14, None)])
    db.execute('CREATE TABLE investment_fund_debits(account INTEGER, asset INTEGER, day TEXT, entry_id INTEGER)')
    db.execute("INSERT INTO investment_fund_debits VALUES(9, 54, '2025-01-09', 1)")
    db.execute('CREATE TABLE investment_note_settlements(note_id INTEGER, account_id INTEGER, entry_id INTEGER)')
    db.execute('INSERT INTO investment_note_settlements VALUES(77, 9, 4)')
    db.execute('CREATE TABLE investment_income_forecasts(original_entry INTEGER, current_entry INTEGER)')
    db.execute('INSERT INTO investment_income_forecasts VALUES(2, 2)')

    assert locks(db, [1, 2, 3, 4, None]) == {1: {'asset': 54, 'note': None, 'locked': True, 'operation_entry': 1}, 4: {'asset': None, 'note': 77, 'locked': True}}
    assert entry_for_reference(db, 'm:11') == 1 and entry_for_reference(db, 't:13') == 3
    assert entry_for_reference(db, 'x:11') is None and entry_for_reference(db, None) is None
    for action in ('edit-entry', 'edit-entry-with-attachments', 'realize-entry', 'delete-entry'):
        refused(lambda: guard(db, action, {'entry_id': 1}))
        guard(db, action, {'entry_id': 2})  # previsão de provento continua livre
        guard(db, action, {'entry_id': 3})
    refused(lambda: guard(db, 'ledger-reversal', {'reference': 'm:11'}))
    refused(lambda: guard(db, 'ledger-reversal-preview', {'reference': 'm:14'}))
    guard(db, 'ledger-reversal', {'reference': 'm:12'})
    guard(db, 'movement', {'entry_id': 1})  # outros comandos não passam pela trava
    guard(db, 'investment-operation-change', {'entry_id': 1})

source = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
for marker in ("const editable = !ledgerLock", "if (!ledgerLock && (deletionId", "if(item.reversal_reference && !ledgerLock)",
               "open.title = 'Abrir no investimento'", "origin.textContent = ledgerLock ? 'Gerado por investimento'",
               "copyStatementEntry(item, copy)", "function openInvestmentFromEntry", "function indexerControls",
               "indexer.fill(terms.rate_type||'',terms.rate)"):
    assert marker in source, marker
bulk = (root / 'runtime' / 'bulk_ledger_status.py').read_text('utf-8')
assert 'investment_locked(db,entry[' in bulk and 'INVESTMENT_SKIP' in bulk
writes = (root / 'runtime' / 'beta_writes.py').read_text('utf-8')
assert writes.count('investment_entry_lock.guard(db, action, data)') == 2
print('APROVADO: trava no Extrato dos lançamentos gerados por investimento, com atalho e lote ignorando esses itens.')
