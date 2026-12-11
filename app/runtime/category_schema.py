"""Unicidade de nomes por natureza e ramo, preservando IDs e referências."""
import database_backend as sqlite3
from contextlib import closing
from finance_validation import check_unique_name


def check_category_name(db, name, kind, parent_id, category_id=None):
    shared=db.execute("SELECT 1 FROM sqlite_master WHERE name='category_scopes'").fetchone()
    if shared:
        siblings=db.execute('''SELECT c.id,c.name FROM categories c WHERE c.parent_id IS ?
            AND (?='both' OR c.kind=? OR EXISTS(SELECT 1 FROM category_scopes s
                WHERE s.category_id=COALESCE(c.parent_id,c.id)))''',(parent_id,kind,kind))
    else:
        siblings=db.execute('SELECT id,name FROM categories WHERE kind=? AND parent_id IS ?',(kind,parent_id))
    check_unique_name(siblings,name,'Já existe uma categoria com esse nome neste ramo.',category_id)


def migrate_category_tree(path):
    # Conexão exclusiva: SQLite exige desativar FKs antes de reconstruir a
    # tabela referenciada. Toda a operação é atômica e validada antes do commit.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('PRAGMA foreign_keys=OFF')
        db.execute('BEGIN IMMEDIATE')
        legacy = any(
            row[2] and [c[2] for c in db.execute('PRAGMA index_info("'+row[1].replace('"','""')+'")')] == ['name', 'kind']
            for row in db.execute('PRAGMA index_list(categories)').fetchall()
        )
        if legacy:
            columns = [r[1] for r in db.execute('PRAGMA table_info(categories)')]
            if columns != ['id', 'name', 'kind', 'parent_id', 'archived']:
                raise RuntimeError('Estrutura de categorias inesperada; migração cancelada.')
            extras = db.execute("SELECT sql FROM sqlite_master WHERE tbl_name='categories' AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
            db.execute("CREATE TABLE categories_tree_new (id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE, kind TEXT NOT NULL CHECK(kind IN ('income','expense')), parent_id INTEGER REFERENCES categories(id), archived INTEGER NOT NULL DEFAULT 0)")
            db.execute('INSERT INTO categories_tree_new SELECT id,name,kind,parent_id,archived FROM categories')
            db.execute('DROP TABLE categories')
            db.execute('ALTER TABLE categories_tree_new RENAME TO categories')
            for (sql,) in extras:
                db.execute(sql)
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS category_root_name ON categories(name,kind) WHERE parent_id IS NULL')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS category_child_name ON categories(name,kind,parent_id) WHERE parent_id IS NOT NULL')
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('Vínculos inválidos; migração de categorias cancelada.')
