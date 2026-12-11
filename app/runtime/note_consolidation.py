"""r69: grava as notas com as execuções do mesmo ativo e operação juntas (pedido do Wilson, uma vez, com backup e desfazer).

Junta só execuções idênticas em tudo, menos linha, quantidade, valor, taxas rateadas e preço. Notas com day trade
ficam como estão. A quantidade, o valor bruto e as taxas totais da nota não mudam; o preço passa a ser o médio.
"""

from decimal import Decimal
import json

from finance_validation import FinanceValidationError

SUMMED = ('quantity', 'gross_cents', 'fee_cents')
IGNORED = {'line', 'unit_price'} | set(SUMMED)


def _key(trade):
    return json.dumps({k: v for k, v in trade.items() if k not in IGNORED}, sort_keys=True, ensure_ascii=False)


def consolidate(trades):
    """Lista nova com as execuções iguais somadas, na ordem da primeira ocorrência."""
    if any(t.get('day_trade_quantity') for t in trades):
        return list(trades)
    groups, order = {}, []
    for trade in trades:
        key = _key(trade)
        if key not in groups:
            groups[key] = dict(trade)
            order.append(key)
            continue
        same = groups[key]
        for field in SUMMED:
            if field in trade or field in same:
                a, b = same.get(field, 0), trade.get(field, 0)
                same[field] = a + b if isinstance(a, int) and isinstance(b, int) else str(Decimal(str(a)) + Decimal(str(b)))
        same['executions'] = same.get('executions', 1) + 1
    result = []
    for key in order:
        trade = groups[key]
        if trade.get('executions', 1) > 1 and trade.get('unit_price') is not None:
            quantity = Decimal(str(trade['quantity']))
            if quantity:
                trade['unit_price'] = str((Decimal(trade['gross_cents']) / 100 / quantity).quantize(Decimal('0.00000001')).normalize())
        result.append(trade)
    return result


def _install(db):
    db.execute('''CREATE TABLE IF NOT EXISTS investment_note_trades_backup(
        note_id INTEGER PRIMARY KEY REFERENCES investment_notes(id), trades_json TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')


def run(db, confirm):
    if confirm not in ('', 'sim', 'desfazer'):
        raise FinanceValidationError('Confirmação inválida.')
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_notes'").fetchone():
        return {'pending': 0, 'changed': 0, 'rows': []}
    _install(db)
    if confirm == 'desfazer':
        rows = db.execute('SELECT note_id,trades_json FROM investment_note_trades_backup').fetchall()
        for note, raw in rows:
            db.execute('UPDATE investment_notes SET trades_json=? WHERE id=?', (raw, note))
        db.execute('DELETE FROM investment_note_trades_backup')
        return {'pending': 0, 'changed': len(rows), 'undone': True, 'rows': []}
    listing, changes = [], []
    for ident, number, day, raw in db.execute('SELECT id,number,trading_day,trades_json FROM investment_notes ORDER BY trading_day,id'):
        trades = json.loads(raw)
        merged = consolidate(trades)
        if len(merged) == len(trades):
            continue
        changes.append((ident, raw, merged))
        listing.append(dict(note=number, day=day, before=len(trades), after=len(merged)))
    if confirm != 'sim':
        return {'pending': len(changes), 'changed': 0, 'rows': listing[:200]}
    for ident, raw, merged in changes:
        db.execute('INSERT OR IGNORE INTO investment_note_trades_backup(note_id,trades_json) VALUES(?,?)', (ident, raw))
        db.execute('UPDATE investment_notes SET trades_json=? WHERE id=?', (json.dumps(merged, ensure_ascii=False), ident))
    return {'pending': 0, 'changed': len(changes), 'rows': listing[:200]}


def undo_available(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_note_trades_backup'").fetchone()
                and db.execute('SELECT 1 FROM investment_note_trades_backup LIMIT 1').fetchone())
