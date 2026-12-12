"""1.0089 r7: comprovante (PDF/imagem) anexado a um evento corporativo ou anotação de investimento."""
from uuid import uuid4
from investment_settlement import table_exists

TABLE = 'investment_event_receipts'


def insert(db, kind, event_id, prepared):
    db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE}(
        id TEXT PRIMARY KEY, event_kind TEXT NOT NULL, event_id INTEGER NOT NULL,
        name TEXT NOT NULL, mime TEXT NOT NULL, content BLOB NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(event_kind,event_id))""")
    name, mime, _, content = prepared
    identity = uuid4().hex
    db.execute(f'INSERT INTO {TABLE}(id,event_kind,event_id,name,mime,content) VALUES(?,?,?,?,?,?)',
               (identity, kind, event_id, name, mime, content))
    return identity


def replace(db, kind, event_id, prepared):
    """1.0089 r11 (P_LOTE15_12): anexa ou troca o comprovante de um evento já registrado."""
    from finance_validation import FinanceValidationError
    tables = {'corporate': 'investment_corporate_events', 'note': 'investment_events'}
    if kind not in tables:
        raise FinanceValidationError('Evento inválido.', field='event_kind')
    if type(event_id) is not int and not (isinstance(event_id, str) and event_id.isdigit()):
        raise FinanceValidationError('Evento inválido.', field='event_id')
    event_id = int(event_id)
    if not table_exists(db, tables[kind]) or not db.execute(f'SELECT 1 FROM {tables[kind]} WHERE id=?', (event_id,)).fetchone():
        raise FinanceValidationError('Evento não encontrado.', field='event_id')
    remove_for(db, kind, event_id)
    return insert(db, kind, event_id, prepared)


def download(db, identity):
    if not table_exists(db, TABLE):
        return None
    return db.execute(f'SELECT mime,content FROM {TABLE} WHERE id=?', (identity,)).fetchone()


def attached(db, kind):
    """event_id -> (id do comprovante, nome do arquivo) para o tipo informado ('corporate' ou 'note')."""
    if not table_exists(db, TABLE):
        return {}
    return {event: (identity, name) for event, identity, name in db.execute(
        f'SELECT event_id,id,name FROM {TABLE} WHERE event_kind=?', (kind,))}


def remove_for(db, kind, event_id):
    if table_exists(db, TABLE):
        db.execute(f'DELETE FROM {TABLE} WHERE event_kind=? AND event_id=?', (kind, event_id))