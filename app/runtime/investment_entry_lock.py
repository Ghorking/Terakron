"""Lançamentos do Extrato gerados por investimento (07/12/2026, Bloco 2).

Ficam travados no Extrato: não se editam, excluem, realizam, estornam nem entram em alterações em lote.
A correção é feita na operação de origem (Editar operação / Estornar no investimento), que mantém
posição, caixa e histórico coerentes. As rotinas internas de investimento continuam gravando normalmente:
a trava vale só para os comandos do Extrato.

As previsões de proventos (investment_income_forecasts) não são travadas: são estimativas que o titular
pode ajustar ou realizar no próprio Extrato.
"""
from finance_validation import FinanceValidationError

MESSAGE = ('Lançamento gerado por investimento. Para alterar, excluir ou estornar, use Abrir no investimento '
           'e corrija a operação de origem.')

# (tabela, coluna do lançamento, expressão do ativo, expressão da nota)
LINKS = (
    ('investment_fund_debits', 'entry_id', 'asset', 'NULL'),
    ('investment_disposals', 'entry_id', 'asset', 'NULL'),
    ('investment_payouts', 'entry_id', 'asset', 'NULL'),
    ('investment_private_cash', 'entry_id', 'asset', 'NULL'),
    ('investment_purchase_receipts', 'entry_id', 'NULL', 'NULL'),
    ('investment_note_settlements', 'entry_id', 'NULL', 'note_id'),
    ('investment_note_irrf_entries', 'entry_id', 'NULL', 'note_id'),
    ('investment_note_external_irrf', 'entry_id', 'NULL', 'note_id'),
)

# 08/12/2026, regra do titular: o lançamento de IR (IRRF da nota) é exceção. Continua ligado à nota
# (Abrir no investimento), mas pode ser editado, excluído ou estornado direto no Extrato.
EDITABLE_IN_LEDGER = ('investment_note_irrf_entries', 'investment_note_external_irrf')
OPERATION_TABLES = ('investment_fund_debits', 'investment_disposals', 'investment_payouts')

ENTRY_ACTIONS =('edit-entry', 'edit-entry-with-attachments', 'realize-entry', 'delete-entry')
REVERSAL_ACTIONS = ('ledger-reversal', 'ledger-reversal-preview')


def _tables(db):
    names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return [link for link in LINKS if link[0] in names]


def locks(db, entry_ids):
    """Mapa entry_id -> {'asset': id|None, 'note': id|None} dos lançamentos gerados por investimento."""
    ids = sorted({int(i) for i in entry_ids if type(i) is int})
    found = {}
    if not ids:
        return found
    for table, column, asset, note in _tables(db):
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            marks = ','.join('?' * len(chunk))
            for entry, asset_id, note_id in db.execute(
                    f'SELECT {column},{asset},{note} FROM {table} WHERE {column} IN ({marks})', chunk):
                current = found.setdefault(entry, {'asset': None, 'note': None, 'locked': False})
                current['asset'] = current['asset'] or asset_id
                current['note'] = current['note'] or note_id
                current['locked'] = current['locked'] or table not in EDITABLE_IN_LEDGER
                # 1.0089 r2: operações que o Extrato pode corrigir ou excluir pela origem, em pop-up.
                if table in OPERATION_TABLES:
                    current['operation_entry'] = entry
    return found


def is_locked(db, entry_id):
    return type(entry_id) is int and locks(db, (entry_id,)).get(entry_id, {}).get('locked', False)


def entry_for_reference(db, reference):
    if not isinstance(reference, str) or ':' not in reference:
        return None
    nature, _, number = reference.partition(':')
    if not number.isdigit() or nature not in ('m', 't'):
        return None
    column = 'movement_id' if nature == 'm' else 'transfer_id'
    row = db.execute(f'SELECT id FROM lifecycle_entries WHERE {column}=?', (int(number),)).fetchone()
    return row[0] if row else None


def guard(db, action, data):
    """Recusa, no Extrato, comandos individuais sobre lançamentos gerados por investimento."""
    if action in ENTRY_ACTIONS:
        entry = data.get('entry_id') if isinstance(data, dict) else None
    elif action in REVERSAL_ACTIONS:
        entry = entry_for_reference(db, data.get('reference')) if isinstance(data, dict) else None
    else:
        return
    if entry is not None and is_locked(db, entry):
        raise FinanceValidationError(MESSAGE)
