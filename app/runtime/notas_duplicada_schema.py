"""Migração do índice único das notas para (conta, documento)."""
import re

def migrate(db,backup=None):
    if db.in_transaction:raise ValueError('Migração exige uma conexão sem transação ativa.')
    if db.execute('PRAGMA foreign_keys').fetchone()[0]!=1:raise ValueError('Proteção de integridade deve estar ativa.')
    schema=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='investment_notes'").fetchone()
    if not schema:raise ValueError('Tabela ausente.')
    ddl=schema[0]
    if re.search(r'UNIQUE\s*\(\s*account_id\s*,\s*document_sha256\s*\)',ddl,re.I):return False
    if len(re.findall(r'UNIQUE\s*\(\s*document_sha256\s*\)',ddl,re.I))!=1:raise ValueError('Esquema diferente; migração cancelada.')
    replacement=re.sub(r'UNIQUE\s*\(\s*document_sha256\s*\)','UNIQUE(account_id,document_sha256)',ddl,count=1,flags=re.I)
    replacement=re.sub(r'^CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?["\[]?investment_notes["\]]?', 'CREATE TABLE investment_notes_migration',replacement,count=1,flags=re.I)
    artifacts=[r[0] for r in db.execute("SELECT sql FROM sqlite_master WHERE tbl_name='investment_notes' AND type IN ('trigger','index') AND sql IS NOT NULL")]
    db.execute('PRAGMA foreign_keys=OFF')
    try:
        db.execute('BEGIN IMMEDIATE')
        if backup is not None:backup()
        db.execute(replacement)
        db.execute('INSERT INTO investment_notes_migration SELECT * FROM investment_notes')
        db.execute('DROP TABLE investment_notes')
        db.execute('ALTER TABLE investment_notes_migration RENAME TO investment_notes')
        for sql in artifacts:db.execute(sql)
        if db.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Integridade referencial divergente.')
        db.commit()
        return True
    except Exception:
        db.rollback();raise
    finally:
        db.execute('PRAGMA foreign_keys=ON')
