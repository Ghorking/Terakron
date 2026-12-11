"""Metas da segunda natureza de uma categoria compartilhada."""
import hashlib
import json
from category_scope import CategoryScope
from finance_validation import FinanceValidationError


class BudgetNatures:
    @staticmethod
    def promote(db, category_ids, previous_kind, kind):
        """Keep targets and notification history when the canonical nature changes."""
        placeholders=','.join('?' for _ in category_ids)
        for scope, table in (('month','budgets'),('forward','budget_defaults'),('seasonal','budget_schedules')):
            db.execute(f'''INSERT INTO {table}(month,category_id,cents)
                SELECT month,category_id,cents FROM budget_nature_targets
                WHERE kind=? AND scope=? AND category_id IN ({placeholders})''',
                (kind,scope,*category_ids))
        db.execute(f'''DELETE FROM budget_nature_targets
            WHERE kind=? AND category_id IN ({placeholders})''',(kind,*category_ids))
        from budget_notices import BudgetNotices
        BudgetNotices.change_canonical_nature(db,category_ids,previous_kind,kind)

    @staticmethod
    def alternate(db, category, kind):
        row=db.execute('SELECT kind FROM categories WHERE id=?',(category,)).fetchone()
        if row is None or kind not in CategoryScope.kinds(db,category):
            raise FinanceValidationError('Escolha uma natureza disponível para a categoria.')
        return row[0]!=kind

    @staticmethod
    def targets(db, month, scope):
        if scope=='forward':
            return {(c,k):v for c,k,v in db.execute("""
                SELECT t.category_id,t.kind,t.cents FROM budget_nature_targets t
                WHERE t.scope='forward' AND t.month=(
                    SELECT max(p.month) FROM budget_nature_targets p
                    WHERE p.category_id=t.category_id AND p.kind=t.kind AND p.scope='forward' AND p.month<=?)
                """,(month,))}
        result={(c,k):v for c,k,v in db.execute("""
            SELECT category_id,kind,cents FROM budget_nature_targets
            WHERE month=? AND scope=?""",(month,scope))}
        if scope=='seasonal':
            from budget_terms import BudgetTerms
            terms=BudgetTerms.at(db,month)
            if terms:
                canonical=dict(db.execute('SELECT id,kind FROM categories'))
                result.update({(c,k):term[3] for (c,k),term in terms.items() if k!=canonical.get(c)})
        return result

    @staticmethod
    def schedule(db, year, category, kind):
        rows=list(db.execute("""SELECT month,cents FROM budget_nature_targets
            WHERE category_id=? AND kind=? AND scope='seasonal' AND month BETWEEN ? AND ?
            ORDER BY month""",(category,kind,year+'-01',year+'-12')))
        signature=hashlib.sha256(json.dumps([category,kind,year,rows]).encode()).hexdigest()
        return {int(m[5:]):v for m,v in rows},signature

    @classmethod
    def save(cls, db, data, cents, budgets):
        category,kind,month=data['category_id'],data['kind'],data['month']
        scope=data.get('scope','month')
        if scope=='seasonal':
            months=data.get('months')
            _,signature=cls.schedule(db,month[:4],category,kind)
            if data.get('expected_schedule')!=signature:
                raise FinanceValidationError('A meta por meses mudou. Confira novamente.',code='203')
            if (not isinstance(months,list) or not 1<=len(months)<=12
                    or any(type(n) is not int or not 1<=n<=12 for n in months)
                    or len(set(months))!=len(months)):
                raise FinanceValidationError('Marque meses diferentes de 1 a 12.')
            db.execute("""DELETE FROM budget_nature_targets WHERE category_id=? AND kind=?
                AND scope='seasonal' AND month BETWEEN ? AND ?""",(category,kind,month[:4]+'-01',month[:4]+'-12'))
            entries=[(category,kind,scope,f'{month[:4]}-{n:02d}',cents) for n in months]
        else:
            guard='expected_default' if scope=='forward' else 'expected_monthly'
            stored=cls.targets(db,month,'forward' if scope=='forward' else 'month').get((category,kind))
            if guard in data and data[guard]!=(str(stored) if stored is not None else ''):
                raise FinanceValidationError('A meta mudou. Confira novamente.',code='203')
            entries=[(category,kind,scope,month,cents)]
        db.executemany("""INSERT INTO budget_nature_targets VALUES(?,?,?,?,?)
            ON CONFLICT(category_id,kind,scope,month) DO UPDATE SET cents=excluded.cents""",entries)
        parent=db.execute('SELECT COALESCE(parent_id,id) FROM categories WHERE id=?',(category,)).fetchone()[0]
        periods={month}
        for table in ('budgets','budget_defaults','budget_schedules','budget_nature_targets'):
            periods.update(m for m, in db.execute(f"""SELECT DISTINCT month FROM {table}
                WHERE (category_id=? OR category_id IN (SELECT id FROM categories WHERE parent_id=?))
                AND month>=?""",(parent,parent,month[:4]+'-01' if scope=='seasonal' else month)))
        for period in sorted(periods):
            defaults=cls.targets(db,period,'forward')
            planned=defaults|cls.targets(db,period,'seasonal')|cls.targets(db,period,'month')
            maximum=planned.get((parent,kind))
            minimum=sum(planned.get((c,kind),0) for c, in db.execute('SELECT id FROM categories WHERE parent_id=?',(parent,)))
            if maximum is not None and maximum<minimum:
                budgets._invalid_parent_amount(period,minimum)
