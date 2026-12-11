"""Abrangência de categorias, preservando a identidade e a natureza histórica."""
from finance_validation import FinanceValidationError


def supports(category, kind):
    return kind in category.get('kinds', (category.get('kind'),))


class CategoryScope:
    @staticmethod
    def install(db):
        db.execute("""CREATE TABLE IF NOT EXISTS category_scopes(
            category_id INTEGER PRIMARY KEY REFERENCES categories(id),
            scope TEXT NOT NULL CHECK(scope='both'))""")
        db.execute("""CREATE TABLE IF NOT EXISTS budget_nature_targets(
            category_id INTEGER NOT NULL REFERENCES categories(id),
            kind TEXT NOT NULL CHECK(kind IN ('income','expense')),
            scope TEXT NOT NULL CHECK(scope IN ('month','forward','seasonal')),
            month TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents>=0),
            PRIMARY KEY(category_id,kind,scope,month))""")

    @staticmethod
    def shared_ids(db):
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='category_scopes'").fetchone()
        return {row[0] for row in db.execute('SELECT category_id FROM category_scopes')} if exists else set()

    @classmethod
    def kinds(cls, db, category_id):
        row=db.execute('SELECT kind,COALESCE(parent_id,id) FROM categories WHERE id=?',(category_id,)).fetchone()
        if row is None:
            return ()
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='category_scopes'").fetchone()
        shared=exists and db.execute('SELECT 1 FROM category_scopes WHERE category_id=?',(row[1],)).fetchone()
        return ('income','expense') if shared else (row[0],)

    @classmethod
    def set(cls, db, category_id, scope):
        if scope not in ('income','expense','both'):
            raise FinanceValidationError('Escolha receitas, despesas ou ambas.',field='kind')
        row=db.execute('SELECT kind,parent_id FROM categories WHERE id=?',(category_id,)).fetchone()
        if row is None:
            raise FinanceValidationError('Categoria não encontrada.')
        kind,parent=row
        if parent is not None:
            if set(cls.kinds(db,parent)) != ({'income','expense'} if scope=='both' else {scope}):
                raise FinanceValidationError('A subcategoria segue a abrangência da categoria principal.')
            return
        if scope!='both':
            if scope==kind and not db.execute(
                'SELECT 1 FROM category_scopes WHERE category_id=?',(category_id,)
            ).fetchone():
                return
            ids=[category_id]+[i for i, in db.execute('SELECT id FROM categories WHERE parent_id=?',(category_id,))]
            placeholders=','.join('?' for _ in ids)
            opposite='expense' if scope=='income' else 'income'
            for table,column in (('lifecycle_entries','kind'),('recurrences','kind'),('recurrence_revisions','kind'),('reversals','economic_kind')):
                if db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone():
                    if db.execute(f'SELECT 1 FROM {table} WHERE category_id IN ({placeholders}) AND {column}=? LIMIT 1',(*ids,opposite)).fetchone():
                        raise FinanceValidationError('Há lançamentos dessa categoria na outra natureza. Mantenha Receitas e despesas.')
            for table,column in (('card_fixed_series','template'),('card_fixed_revisions','template'),('entry_templates','payload')):
                if db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone():
                    expected="'expense'" if table.startswith('card_fixed') else f"json_extract({column},'$.kind')"
                    if db.execute(f'''SELECT 1 FROM {table} WHERE json_valid({column})
                            AND json_extract({column},'$.category_id') IN ({placeholders})
                            AND {expected}=? LIMIT 1''',(*ids,opposite)).fetchone():
                        raise FinanceValidationError('Há modelos ou séries na outra natureza. Mantenha Receitas e despesas.')
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='import_rules'").fetchone():
                fields={r[1] for r in db.execute('PRAGMA table_info(import_rules)')}
                if 'kind' in fields and db.execute(f'SELECT 1 FROM import_rules WHERE category_id IN ({placeholders}) AND kind=? LIMIT 1',(*ids,opposite)).fetchone():
                    raise FinanceValidationError('Há regras na outra natureza. Revise as regras antes de restringir a categoria.')
            from budgets import Budgets
            params=dict(start='1900-01-01',end='9999-12-31',kind=opposite)
            params.update({f'c{n}':value for n,value in enumerate(ids)})
            named=','.join(':'+f'c{n}' for n in range(len(ids)))
            if db.execute(Budgets._contributions(db)+f'SELECT 1 FROM contributions WHERE category_id IN ({named}) AND kind=:kind LIMIT 1',params).fetchone():
                raise FinanceValidationError('Há histórico na outra natureza. Mantenha Receitas e despesas.')
            from budget_terms import BudgetTerms
            if BudgetTerms.exists(db) and db.execute(
                f'SELECT 1 FROM budget_terms WHERE category_id IN ({placeholders}) AND kind=? LIMIT 1',(*ids,opposite)).fetchone():
                raise FinanceValidationError('Há metas com vigência na outra natureza. Mantenha Receitas e despesas.')
            if db.execute(f'SELECT 1 FROM budget_nature_targets WHERE category_id IN ({placeholders}) AND kind=? LIMIT 1',(*ids,opposite)).fetchone():
                raise FinanceValidationError('Há metas na outra natureza. Mantenha Receitas e despesas.')
            if scope!=kind:
                for table in ('budgets','budget_defaults','budget_schedules'):
                    if db.execute(f'SELECT 1 FROM {table} WHERE category_id IN ({placeholders}) LIMIT 1',ids).fetchone():
                        raise FinanceValidationError('Há metas da natureza original. Use Receitas e despesas para preservá-las.')
                from budget_natures import BudgetNatures
                BudgetNatures.promote(db,ids,kind,scope)
                db.execute(f'UPDATE categories SET kind=? WHERE id IN ({placeholders})',(scope,*ids))
            db.execute('DELETE FROM category_scopes WHERE category_id=?',(category_id,))
        else:
            db.execute("INSERT OR IGNORE INTO category_scopes VALUES(?,'both')",(category_id,))
