"""1.0089 r30 (P_IMPORT_DESFAZER_LOTE_01): desfazer uma importação inteira, com prévia e restauração.

Os lançamentos saem por exclusão lógica pelos mesmos fluxos de exclusão do extrato e da fatura;
o recibo da importação (import_batches/import_records) é preservado como histórico.
"""
import json
from hashlib import sha256

from finance_validation import FinanceValidationError


def install(db):
    db.execute('''CREATE TABLE IF NOT EXISTS import_undo_log(
        batch_id TEXT NOT NULL, kind TEXT NOT NULL, record_id INTEGER NOT NULL,
        undone_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, restored_at TEXT,
        PRIMARY KEY(batch_id, kind, record_id))''')


def _has(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _batch(db, batch_id):
    if not isinstance(batch_id, str) or not 1 <= len(batch_id) <= 128:
        raise FinanceValidationError('Importação inválida.')
    row = db.execute("SELECT id,filename,source,created_at,result FROM import_batches WHERE id=? AND result<>'{}'",
                     (batch_id,)).fetchone()
    if not row:
        raise FinanceValidationError('Importação não encontrada.')
    return row


def batches(db):
    out = []
    for bid, filename, source, created, result in db.execute(
            "SELECT id,filename,source,created_at,result FROM import_batches WHERE result<>'{}' ORDER BY created_at DESC LIMIT 40"):
        try:
            records = json.loads(result).get('records') or []
        except ValueError:
            continue
        if not records:
            continue
        undone = db.execute('SELECT COUNT(*) FROM import_undo_log WHERE batch_id=? AND restored_at IS NULL', (bid,)).fetchone()[0] if _has(db, 'import_undo_log') else 0
        out.append(dict(id=bid, filename=filename, source=source, created_at=created, count=len(records), undone=undone))
    return out


def _edited(db, entry_id, created):
    if not _has(db, 'audit_log'):
        return False
    return db.execute('''SELECT 1 FROM audit_log WHERE entity='lifecycle_entries' AND operation='update'
        AND json_extract(after_data,'$.id')=? AND julianday(created_at)>julianday(?)+2.0/1440 LIMIT 1''',
                      (entry_id, created)).fetchone() is not None


def _items(db, batch_id):
    bid, filename, source, created, result = _batch(db, batch_id)
    records = json.loads(result).get('records') or []
    items = []
    for record in records:
        line = record.get('line')
        if record.get('record_type') == 'card_purchase':
            row = db.execute('''SELECT p.id,p.card_id,e.id,e.revision,e.deleted,e.state,e.description,e.cents,
                       COALESCE(e.realized_day,e.expected_day) FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
                WHERE p.id=?''', (record.get('purchase_id'),)).fetchone()
            if not row:
                continue
            pid, card_id, eid, revision, deleted, state, description, cents, day = row
            item = dict(line=line, kind='card', id=pid, card_id=card_id, entry_id=eid, revision=revision,
                        description=description, cents=-abs(cents), day=day)
        else:
            if record.get('kind') == 'transfer' or record.get('action'):
                reason = 'Transferência: desfaça pelo extrato.' if record.get('kind') == 'transfer' else \
                    'Ligado a um lançamento que já existia: confira no extrato.'
                items.append(dict(line=line, kind='other', id=record.get('id'), group='blocked', reason=reason,
                                  description='Linha '+str(line), cents=0, day=None))
                continue
            if record.get('planned'):
                where, value = 'e.id=?', record.get('id')
            else:
                where, value = 'e.movement_id=?', record.get('id')
            row = db.execute('''SELECT e.id,e.revision,e.deleted,e.state,e.description,e.cents,e.kind,
                       COALESCE(e.realized_day,e.expected_day) FROM lifecycle_entries e WHERE '''+where+' ORDER BY e.id DESC LIMIT 1',
                             (value,)).fetchone()
            if not row:
                items.append(dict(line=line, kind='other', id=record.get('id'), group='blocked',
                                  reason='Lançamento sem ciclo de vida: exclua pelo extrato.',
                                  description='Linha '+str(line), cents=0, day=None))
                continue
            eid, revision, deleted, state, description, cents, kind, day = row
            item = dict(line=line, kind='entry', id=eid, entry_id=eid, revision=revision, description=description,
                        cents=-abs(cents) if kind == 'expense' else abs(cents), day=day)
        logged = db.execute('SELECT restored_at IS NULL FROM import_undo_log WHERE batch_id=? AND kind=? AND record_id=?',
                            (bid, item['kind'], item['id'])).fetchone() if _has(db, 'import_undo_log') else None
        if deleted:
            item.update(group='undone' if logged and logged[0] else 'gone',
                        reason='Removido ao desfazer.' if logged and logged[0] else 'Já excluído antes.')
        elif state == 3:
            item.update(group='blocked', reason='Conciliado/conferido: desfaça a conferência antes.')
        elif _edited(db, item['entry_id'], created):
            item.update(group='edited', reason='Alterado depois da importação.')
        else:
            item.update(group='intact')
        items.append(item)
    return dict(id=bid, filename=filename, source=source, created_at=created), items


def preview(db, batch_id):
    batch, items = _items(db, batch_id)
    key = [(i['kind'], i['id'], i.get('revision'), i['group']) for i in items]
    signature = sha256(json.dumps([batch_id, key]).encode()).hexdigest()
    return dict(batch=batch, items=items, signature=signature,
                restorable=sum(i['group'] == 'undone' and i['kind'] == 'entry' for i in items))


def undo(db, accounts, batch_id, signature, include_edited, delete_entry):
    install(db)
    quote = preview(db, batch_id)
    if quote['signature'] != signature:
        raise FinanceValidationError('A importação mudou. Abra a conferência novamente.', code='203')
    groups = ('intact', 'edited') if include_edited is True else ('intact',)
    chosen = [i for i in quote['items'] if i.get('group') in groups]
    if not chosen:
        raise FinanceValidationError('Nenhum lançamento desta importação pode ser removido agora.')
    from card_deletes import CardPurchaseDeletes
    deletes = CardPurchaseDeletes(accounts)
    for item in chosen:
        if item['kind'] == 'card':
            q = deletes.preview(dict(purchase_id=item['id'], expected_revision=item['revision'],
                                     reason='Importação desfeita'))
            deletes._remove(db, q, 'Importação desfeita', 'import_undo_'+batch_id)
        else:
            delete_entry(dict(entry_id=item['id'], expected_revision=item['revision'], deleted=True))
        db.execute('''INSERT INTO import_undo_log(batch_id,kind,record_id) VALUES(?,?,?)
            ON CONFLICT(batch_id,kind,record_id) DO UPDATE SET undone_at=CURRENT_TIMESTAMP,restored_at=NULL''',
                   (batch_id, item['kind'], item['id']))
    return dict(removed=len(chosen), cents=sum(i['cents'] for i in chosen))


def restore(db, batch_id, restore_entry):
    install(db)
    _, items = _items(db, batch_id)
    back = [i for i in items if i.get('group') == 'undone' and i['kind'] == 'entry']
    if not back:
        raise FinanceValidationError('Não há lançamentos de conta para restaurar nesta importação.')
    for item in back:
        restore_entry(dict(entry_id=item['id'], expected_revision=item['revision'], deleted=False))
        db.execute('UPDATE import_undo_log SET restored_at=CURRENT_TIMESTAMP WHERE batch_id=? AND kind=? AND record_id=?',
                   (batch_id, item['kind'], item['id']))
    cards = sum(i.get('group') == 'undone' and i['kind'] == 'card' for i in items)
    return dict(restored=len(back), cards_pending=cards)
