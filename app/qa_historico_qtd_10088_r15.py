"""1.0088 r15: histórico de operações do ativo como extrato de quantidade (conferência estática e do saldo intradiário)."""
from pathlib import Path

root = Path(__file__).resolve().parent
review = (root / 'runtime' / 'investment_review.py').read_text('utf-8')
for marker in ("delta=None if entry in reversed_entries or quantity is None else -abs(float(quantity))",
               "position_events(db,last.isoformat(),account,asset)[0]", "row['balance_day']=",
               "label='Posição informada'", "delta=None if not is_active or amount is None"):
    assert marker in review, marker
page = (root / 'outputs' / 'layouts-notas' / 'ativo.js').read_text('utf-8')
for marker in ("investment-quantity-ledger", "'Saldo (quantidade)'", "openCorrection(row,'edit'", "openCorrection(row,'delete'",
               "openNote(row.note)", "base+'attachments/'+row.attachment_id"):
    assert marker in page, marker


def balances(rows):
    """Mesma regra da tela: o primeiro do dia mostra o fechamento; os seguintes descontam o anterior."""
    shown = day = None
    delta = 0
    out = []
    for row in rows:
        value = row['balance_day']
        if day == row['day'] and shown is not None:
            value = shown - delta
        shown, day, delta = value, row['day'], row['delta'] or 0
        out.append(value)
    return out


rows = [dict(day='2026-10-26', delta=240, balance_day=304), dict(day='2026-10-23', delta=-1, balance_day=64),
        dict(day='2026-10-21', delta=40, balance_day=65), dict(day='2026-10-21', delta=-80, balance_day=65),
        dict(day='2026-10-21', delta=80, balance_day=65), dict(day='2026-10-20', delta=None, balance_day=25)]
assert balances(rows) == [304, 64, 65, 25, 105, 25]
print('APROVADO: extrato de quantidade com saldo após cada operação e ações preservadas.')
