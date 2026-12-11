"""Transferência de classificação, com prévia e transação atômica."""
from contextlib import contextmanager
import hashlib
import json
from finance_validation import FinanceValidationError, check_unique_name


class CategoryRemoval:
    LINKS = (
        ('movements','Lançamentos realizados e excluídos'),
        ('lifecycle_entries','Registros de status e previsões'),
        ('recurrences','Séries recorrentes'),
        ('recurrence_revisions','Revisões de recorrências'),
        ('budgets','Linhas de orçamento'),
        ('budget_nature_targets','Metas por natureza'),
        ('budget_schedules','Metas para meses selecionados'),
        ('budget_defaults','Metas padrão do orçamento'),
        ('reversals','Estornos vinculados'),
    )
    TEMPLATES = (('card_fixed_series','template','Séries fixas de cartão'),
                 ('card_fixed_revisions','template','Revisões de séries fixas'),
                 ('entry_templates','payload','Modelos de lançamento'))

    @staticmethod
    def install(db):
        from category_scope import CategoryScope
        CategoryScope.install(db)
        db.execute('''CREATE TABLE IF NOT EXISTS category_merges(
            source_id INTEGER PRIMARY KEY,target_id INTEGER NOT NULL,
            snapshot TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        db.execute('''CREATE TABLE IF NOT EXISTS category_deletions(
            source_id INTEGER PRIMARY KEY,snapshot TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    @staticmethod
    def preview(db, source_id, target_id, child_targets=None):
        if type(source_id) is not int or (target_id is not None and type(target_id) is not int) or source_id == target_id:
            raise FinanceValidationError('Selecione uma origem e um destino diferentes.')
        rows = db.execute('''SELECT c.id,c.name,c.kind,c.parent_id,c.archived,
                            COALESCE(p.archived,0) FROM categories c
                            LEFT JOIN categories p ON p.id=c.parent_id WHERE c.id IN (?,?)''',
                          (source_id,target_id)).fetchall()
        found = {row[0]:row for row in rows}
        source,target = found.get(source_id),found.get(target_id)
        if not source or (target_id is not None and not target):
            raise FinanceValidationError('Categoria de origem ou destino não encontrada.')
        if target and (source[2] != target[2] or target[4] or target[5] or target[3] == source_id):
            raise FinanceValidationError('Escolha um destino ativo do mesmo tipo, fora do grupo que será excluído.')
        from category_scope import CategoryScope
        if target and not set(CategoryScope.kinds(db,source_id))<=set(CategoryScope.kinds(db,target_id)):
            raise FinanceValidationError('O destino precisa aceitar todas as naturezas da origem.')
        if target and db.execute('''SELECT 1 FROM budget_nature_targets a JOIN budget_nature_targets b
                ON a.month=b.month AND a.kind=b.kind AND a.scope=b.scope
                WHERE a.category_id=? AND b.category_id=? LIMIT 1''',(source_id,target_id)).fetchone():
            raise FinanceValidationError('Os destinos têm metas na mesma natureza e período. Revise antes de transferir.')
        children = [dict(id=identity,name=name) for identity,name in db.execute(
            'SELECT id,name FROM categories WHERE parent_id=? ORDER BY name,id',(source_id,))]
        if children:
            counts = dict(db.execute('''WITH children AS (SELECT id FROM categories WHERE parent_id=?)
                SELECT category_id,sum(total) FROM (
                    SELECT category_id,count(*) AS total FROM movements
                    WHERE category_id IN children GROUP BY category_id
                    UNION ALL
                    SELECT category_id,count(*) FROM lifecycle_entries
                    WHERE movement_id IS NULL AND category_id IN children GROUP BY category_id
                ) GROUP BY category_id''',(source_id,)))
            for child in children:
                child['entries'] = counts.get(child['id'],0)
        # r69: cada subcategoria pode ir para um destino próprio (inclusive uma subcategoria do destino);
        # as não mapeadas continuam passando para dentro do destino, como antes.
        mapping = {}
        if child_targets is not None and type(child_targets) is not dict:
            raise FinanceValidationError('Confira o destino das subcategorias.')
        for key, value in (child_targets or {}).items():
            if not str(key).isdigit():
                raise FinanceValidationError('Confira o destino das subcategorias.')
            child = int(key)
            if child not in {c['id'] for c in children} or type(value) is not int:
                raise FinanceValidationError('Confira o destino das subcategorias.')
            if value == source_id or value in {c['id'] for c in children}:
                raise FinanceValidationError('Escolha para cada subcategoria um destino fora do grupo que será excluído.')
            mapping[child] = value
        child_quotes = {}
        for child, value in sorted(mapping.items()):
            quote, _ = CategoryRemoval.preview(db, child, value)
            child_quotes[child] = quote
        unmapped = [child for child in children if child['id'] not in mapping]
        if unmapped and target and target[3] is not None:
            raise FinanceValidationError('Uma categoria com subcategorias exige um destino principal.')
        for child in children:
            if child['id'] in mapping:
                child['target'] = mapping[child['id']]
        if unmapped and target:
            siblings = db.execute('SELECT id,name FROM categories WHERE parent_id=?',(target_id,)).fetchall()
            for child in unmapped:
                check_unique_name(siblings,child['name'],
                                  'Há subcategorias com nome equivalente. Renomeie antes de transferir.')
                siblings.append((child['id'],child['name']))
        budgets=db.execute('SELECT month,cents FROM budgets WHERE category_id=? ORDER BY month',(source_id,)).fetchall()
        root_to_child = target is not None and source[3] is None and target[3] is not None
        nature_targets=db.execute('''SELECT kind,scope,month,cents FROM budget_nature_targets
            WHERE category_id=? ORDER BY kind,scope,month''',(source_id,)).fetchall()
        if root_to_child and nature_targets:
            raise FinanceValidationError('Uma categoria com metas exige um destino principal compatível.')
        if target and budgets and (root_to_child or db.execute('''SELECT 1 FROM budgets a JOIN budgets b ON a.month=b.month
            WHERE a.category_id=? AND b.category_id=? LIMIT 1''',(source_id,target_id)).fetchone()):
            raise FinanceValidationError('Escolha um destino compatível sem orçamento no mesmo mês da origem.')
        schedules=db.execute('SELECT month,cents FROM budget_schedules WHERE category_id=? ORDER BY month',(source_id,)).fetchall()
        if target and schedules and (root_to_child or db.execute('''SELECT 1 FROM budget_schedules a JOIN budget_schedules b ON a.month=b.month
            WHERE a.category_id=? AND b.category_id=? LIMIT 1''',(source_id,target_id)).fetchone()):
            raise FinanceValidationError('O destino já tem uma meta programada para um dos meses da origem.')
        defaults=db.execute('SELECT month,cents FROM budget_defaults WHERE category_id=? ORDER BY month',(source_id,)).fetchall()
        if target and defaults and (root_to_child or db.execute('SELECT 1 FROM budget_defaults WHERE category_id=? LIMIT 1',(target_id,)).fetchone()):
            raise FinanceValidationError('Escolha um destino compatível sem metas padrão para transferir.')
        from budget_terms import BudgetTerms
        terms=[]
        if BudgetTerms.exists(db):
            terms=db.execute('SELECT rowid,kind,month,end_year,mask,cents FROM budget_terms WHERE category_id=? ORDER BY month,kind',(source_id,)).fetchall()
            if target and terms and (root_to_child or db.execute('SELECT 1 FROM budget_terms WHERE category_id=?',(target_id,)).fetchone()):
                raise FinanceValidationError('Escolha um destino compatível sem metas com vigência já definidas.')
        references={}
        counts={}
        if terms:
            references['budget_terms']=[row[0] for row in terms]
            counts['Metas com vigência']=len(terms)
        for table,label in CategoryRemoval.LINKS:
            references[table]=[row[0] for row in db.execute(f'SELECT rowid FROM {table} WHERE category_id=? ORDER BY rowid',(source_id,))]
            counts[label]=len(references[table])
        tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table,field,label in CategoryRemoval.TEMPLATES:
            if table not in tables:
                continue
            references[table]=[row[0] for row in db.execute(
                f"SELECT rowid FROM {table} WHERE json_extract({field},'$.category_id')=? ORDER BY rowid",(source_id,))]
            counts[label]=len(references[table])
        evidence=dict(child_quotes={k:v['signature'] for k,v in child_quotes.items()},scopes={i:CategoryScope.kinds(db,i) for i in (source_id,target_id) if i is not None},source=source,target=target,children=children,references=references,budgets=budgets,defaults=defaults,
                      schedules=schedules,nature_targets=nature_targets,terms=terms)
        signature=hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()
        return dict(source=source[1],target=target[1] if target else None,children=children,counts=counts,
                    child_counts={k:v['counts'] for k,v in child_quotes.items()},
                    requires_target=bool(unmapped or any(references.values())),signature=signature),evidence

    @staticmethod
    @contextmanager
    def classification_scope(db,source,target):
        # DDL is transactional in SQLite. Other connections never observe a
        # relaxed trigger, and audit triggers are left active.
        definitions=[]
        guards=(
            ('lifecycle_invalidate_movements','movements','category_id'),
            ('card_movement_guard_update','movements','category_id'),
            ('reversal_protect_movements_update','movements','category_id'),
            ('card_entry_update_guard','lifecycle_entries','category_id'),
            ('reversal_immutable_update','reversals','category_id'),
            ('card_fixed_series_update','card_fixed_series','template'),
            ('card_fixed_revisions_update','card_fixed_revisions','template'),
        )
        for name,table,field in guards:
            row=db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=? AND tbl_name=?",(name,table)).fetchone()
            if not row:
                continue
            sql=row[0]
            columns=[column[1] for column in db.execute(f'PRAGMA table_info({table})') if column[1]!=field]
            unchanged=' AND '.join(f'OLD."{column}" IS NEW."{column}"' for column in columns)
            if field=='template':
                changed=f"json_extract(OLD.template,'$.category_id')={source} AND NEW.template=json_set(OLD.template,'$.category_id',{target})"
            else:
                changed=f'OLD.category_id={source} AND NEW.category_id={target}'
            start=sql.upper().index(' BEGIN ')
            join=' AND ' if ' WHEN ' in sql[:start].upper() else ' WHEN '
            db.execute(f'DROP TRIGGER {name}')
            db.execute(sql[:start]+join+f'NOT COALESCE(({unchanged} AND {changed}),0)'+sql[start:])
            definitions.append((name,sql))
        try:
            yield
        finally:
            for name,sql in definitions:
                db.execute(f'DROP TRIGGER {name}')
                db.execute(sql)

    @classmethod
    def _transfer(cls,db,source,target,snapshot):
        with cls.classification_scope(db,source,target):
            for table,_ in cls.LINKS:
                db.execute(f'UPDATE {table} SET category_id=? WHERE category_id=?',(target,source))
            if snapshot['references'].get('budget_terms'):
                db.execute('UPDATE budget_terms SET category_id=? WHERE category_id=?',(target,source))
            for table,field,_ in cls.TEMPLATES:
                if snapshot['references'].get(table):
                    db.execute(f"UPDATE {table} SET {field}=json_set({field},'$.category_id',?) WHERE json_extract({field},'$.category_id')=?",(target,source))
        db.execute('UPDATE categories SET parent_id=? WHERE parent_id=?',(target,source))
        db.execute('INSERT INTO category_merges(source_id,target_id,snapshot) VALUES(?,?,?)',
                   (source,target,json.dumps(snapshot,ensure_ascii=False)))

    @classmethod
    def execute(cls,db,data):
        if not db.in_transaction:
            raise RuntimeError('Transferência requer transação de gravação.')
        source,target=data['category_id'],data['target_category_id']
        mapping=data.get('child_targets') or {}
        quote,snapshot=cls.preview(db,source,target,mapping)
        if quote['signature']!=data['expected_signature']:
            raise FinanceValidationError('Os vínculos mudaram. Confira o impacto novamente.')
        for child,value in sorted((int(k),v) for k,v in mapping.items()):
            _,child_snapshot=cls.preview(db,child,value)
            cls._transfer(db,child,value,child_snapshot)
            db.execute('DELETE FROM category_scopes WHERE category_id=?',(child,))
            db.execute('DELETE FROM categories WHERE id=?',(child,))
        if target is None:
            if quote['requires_target']:
                raise FinanceValidationError('Selecione um destino para os vínculos da categoria.')
            db.execute('INSERT INTO category_deletions(source_id,snapshot) VALUES(?,?)',
                       (source,json.dumps(snapshot,ensure_ascii=False)))
        else:
            cls._transfer(db,source,target,snapshot)
        db.execute('DELETE FROM category_scopes WHERE category_id=?',(source,))
        db.execute('DELETE FROM categories WHERE id=?',(source,))
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise FinanceValidationError('A exclusão deixaria vínculos inválidos. Nenhuma alteração foi gravada.')
        return quote
