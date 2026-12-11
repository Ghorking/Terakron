"""Keep the purchase receipt of a scheduled debit until and after settlement."""
from uuid import uuid4
from investment_settlement import table_exists


def insert(db,entry,prepared):
    db.execute("""CREATE TABLE IF NOT EXISTS investment_purchase_receipts(
        id TEXT PRIMARY KEY, entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
        name TEXT NOT NULL, mime TEXT NOT NULL, content BLOB NOT NULL,
        deleted INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    name,mime,_,content=prepared
    identity=uuid4().hex
    db.execute('INSERT INTO investment_purchase_receipts(id,entry_id,name,mime,content) VALUES(?,?,?,?,?)',
               (identity,entry,name,mime,content))
    return identity


def list_for(db,entry):
    if not table_exists(db,'investment_purchase_receipts'):
        return []
    rows=db.execute('''SELECT r.id,r.name,r.mime,length(r.content),r.deleted,r.created_at
        FROM investment_purchase_receipts r JOIN lifecycle_entries e ON e.id=r.entry_id
        WHERE r.entry_id=? AND e.deleted=0''',(entry,))
    return [dict(id=i,name=n,mime=m,size=s,deleted=bool(d),created_at=t) for i,n,m,s,d,t in rows]


def download(db,identity):
    if not table_exists(db,'investment_purchase_receipts'):
        return None
    return db.execute('''SELECT r.mime,r.content FROM investment_purchase_receipts r
        JOIN lifecycle_entries e ON e.id=r.entry_id WHERE r.id=? AND e.deleted=0 AND r.deleted=0''',(identity,)).fetchone()


def remove(db,entry,identity):
    if not table_exists(db,'investment_purchase_receipts'):
        return False
    return bool(db.execute('''UPDATE investment_purchase_receipts SET deleted=1 WHERE id=? AND entry_id=?
        AND EXISTS (SELECT 1 FROM lifecycle_entries WHERE id=? AND deleted=0)''',(identity,entry,entry)).rowcount)
