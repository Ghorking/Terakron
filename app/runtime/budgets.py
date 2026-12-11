from card_schedule import CardSchedule
"""Orçamento mensal e composição dos valores realizados."""
import re
import json
from hashlib import sha256
from unicodedata import normalize
from database_backend import Error as DatabaseError
from finance_validation import FinanceValidationError
from budget_terms import BudgetTerms


class Budgets:
    INVESTMENT_ACCOUNTS = "('brokerage','investment')"
    TRANSFER_LABEL = re.compile(
        r'(?:(?:deb|debito|cred|credito)(?: de)? )?'
        r'(?:(?:pix|ted|doc) )?(?:transf(?:erencia)?|pix|ted|doc) '
        r'(?P<scope>entre contas|entre (?:minhas|suas|proprias) contas|'
        r'entre contas (?:proprias|do mesmo titular|de mesma titularidade)|'
        r'(?:de )?mesma titularidade|do mesmo titular)'
    )
    def __init__(self,accounts):
        self.accounts=accounts

    @staticmethod
    def install(db):
        from category_scope import CategoryScope
        CategoryScope.install(db)
        db.execute('''CREATE TABLE IF NOT EXISTS budget_defaults(
            month TEXT NOT NULL, category_id INTEGER NOT NULL REFERENCES categories(id),
            cents INTEGER NOT NULL CHECK(cents>=0), PRIMARY KEY(category_id,month))''')
        db.execute('''CREATE TABLE IF NOT EXISTS budget_schedules(
            month TEXT NOT NULL, category_id INTEGER NOT NULL REFERENCES categories(id),
            cents INTEGER NOT NULL CHECK(cents>=0), PRIMARY KEY(category_id,month))''')
        db.execute('''CREATE VIEW IF NOT EXISTS budget_monthly_effective AS
            SELECT month,category_id,cents FROM budgets
            UNION ALL SELECT s.month,s.category_id,s.cents FROM budget_schedules s
            WHERE NOT EXISTS(SELECT 1 FROM budgets b WHERE b.category_id=s.category_id AND b.month=s.month)''')

    @staticmethod
    def month(value):
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',value) or not 1900<=int(value[:4])<=9999:
            raise ValueError('Selecione um mês válido.')
        return value

    def save(self,data):
        month=self.month(data.get('month'))
        scope = data.get('scope','month')
        if scope not in ('month','forward','seasonal'):
            raise ValueError('Escolha o alcance da meta.')
        if (scope!='seasonal' and {'months','expected_schedule','term_end'} & data.keys()) or (
            scope=='seasonal' and {'expected_monthly','expected_default'} & data.keys()
        ):
            raise FinanceValidationError('Confira o alcance da meta.')
        cents=self.accounts.parse_amount(data.get('amount'))
        category_id = data.get('category_id')
        if cents<0 or type(category_id) is not int or not 1<=category_id<=2**63-1:
            raise ValueError('Informe categoria e valor não negativo.')
        with self.accounts.write_lock, self.accounts.connect() as db:
            row=db.execute('''SELECT c.parent_id, c.archived OR COALESCE(p.archived,0)
                FROM categories c LEFT JOIN categories p ON p.id=c.parent_id
                WHERE c.id=?''',(category_id,)).fetchone()
            if not row or row[1]:
                raise FinanceValidationError('Selecione uma categoria ou subcategoria ativa.',field='category_id')
            from budget_natures import BudgetNatures
            requested=data.get('kind')
            kind=db.execute('SELECT kind FROM categories WHERE id=?',(category_id,)).fetchone()[0]
            alternate=requested is not None and BudgetNatures.alternate(db,category_id,requested)
            kind=requested or kind
            if scope=='seasonal' and 'term_end' in data:
                year=month[:4]
                legacy=BudgetNatures.schedule(db,year,category_id,kind) if alternate else self._schedule(db,year,category_id)
                _,expected=BudgetTerms.year(db,year,category_id,kind,legacy)
                BudgetTerms.save(db,data,kind,cents,expected)
                BudgetTerms.validate_family(db,category_id,kind,year+'-01',self)
                return
            term=BudgetTerms.at(db,month,category_id,kind).get((category_id,kind))
            if scope=='forward' and (term or data.get('expected_term')):
                if not term or data.get('expected_term')!=BudgetTerms.signature(term):
                    raise FinanceValidationError('A vigência da meta mudou. Reabra a edição para conferir.',code='203')
                _,end,mask,_=term
                BudgetTerms.write(db,category_id,kind,month,end,mask,cents)
                BudgetTerms.validate_family(db,category_id,kind,month,self)
                return
            if alternate:
                BudgetNatures.save(db,data,cents,self)
                BudgetTerms.validate_family(db,category_id,kind,month,self)
                return
            if scope=='seasonal':
                self._save_schedule(db, month[:4], category_id, cents, data, row[0] is None)
                BudgetTerms.validate_family(db,category_id,kind,month[:4]+'-01',self)
                return
            if 'expected_monthly' in data:
                expected=data['expected_monthly']
                if scope!='month' or not isinstance(expected,str) or not re.fullmatch(r'[0-9]{0,19}',expected):
                    raise FinanceValidationError('Confira novamente a meta deste mês.')
                stored=db.execute('SELECT cents FROM budgets WHERE month=? AND category_id=?',(month,category_id)).fetchone()
                if expected!=(str(stored[0]) if stored else ''):
                    raise FinanceValidationError('A meta deste mês mudou. Feche e reabra a edição para conferir.',code='203')
            if 'expected_default' in data:
                expected=data['expected_default']
                if scope!='forward' or not isinstance(expected,str) or not re.fullmatch(r'[0-9]{0,19}',expected):
                    raise FinanceValidationError('Confira novamente a meta padrão.')
                stored=db.execute('''SELECT cents FROM budget_defaults WHERE category_id=? AND month<=?
                    ORDER BY month DESC LIMIT 1''',(category_id,month)).fetchone()
                if expected!=(str(stored[0]) if stored else ''):
                    raise FinanceValidationError('A meta padrão mudou. Feche e reabra a edição para conferir.',code='203')
            if row[0] is None:
                violation = self._below_child_targets(db, category_id, month, cents, scope)
                if violation:
                    self._invalid_parent_amount(*violation)
            table = 'budget_defaults' if scope=='forward' else 'budgets'
            db.execute(f'''INSERT INTO {table}(month,category_id,cents) VALUES (?,?,?)
                ON CONFLICT(month,category_id) DO UPDATE SET cents=excluded.cents''',(month,category_id,cents))
            BudgetTerms.validate_family(db,category_id,kind,month,self)

    @staticmethod
    def _invalid_parent_amount(period,minimum):
        reais = f'{minimum//100:,}'.replace(',', '.')
        raise FinanceValidationError(
            f'A meta da categoria deve ser de pelo menos R$ {reais},{minimum%100:02d}, '
            'a soma das metas das subcategorias em '+period[5:7]+'/'+period[:4]+'.', field='amount')

    @staticmethod
    def _schedule(db,year,category):
        rows = db.execute('''SELECT month,cents FROM budget_schedules WHERE category_id=?
            AND month BETWEEN ? AND ? ORDER BY month''',(category,year+'-01',year+'-12')).fetchall()
        signature = sha256(json.dumps([category,year,rows]).encode()).hexdigest()
        return {int(month[5:]):cents for month,cents in rows},signature

    def schedule(self,year,category,kind=None):
        self.month(year+'-01')
        with self.accounts.connect() as db:
            if not db.execute('SELECT 1 FROM categories WHERE id=?',(category,)).fetchone():
                raise FinanceValidationError('Categoria indisponível.')
            from budget_natures import BudgetNatures
            targets,signature=(BudgetNatures.schedule(db,year,category,kind)
                if kind is not None and BudgetNatures.alternate(db,category,kind) else self._schedule(db,year,category))
            kind=kind or db.execute('SELECT kind FROM categories WHERE id=?',(category,)).fetchone()[0]
            targets,signature=BudgetTerms.year(db,year,category,kind,(targets,signature))
            return dict(year=year,category_id=category,targets=targets,signature=signature)

    @classmethod
    def _save_schedule(cls,db,year,category,cents,data,is_root):
        months = data.get('months')
        if not isinstance(months,list) or not 1<=len(months)<=12 or any(type(m) is not int or not 1<=m<=12 for m in months) or len(set(months))!=len(months):
            raise FinanceValidationError('Marque pelo menos um mês válido, uma vez por mês.',field='months')
        previous,signature = cls._schedule(db,year,category)
        if data.get('expected_schedule')!=signature:
            raise FinanceValidationError('A meta por meses mudou. Feche e reabra a edição para conferir.',code='203')
        selected = set(months)
        if is_root:
            children = [identity for identity, in db.execute('SELECT id FROM categories WHERE parent_id=?',(category,))]
            for number in sorted(selected|previous.keys()) if children else ():
                period = f'{year}-{number:02d}'
                manual = cls._monthly_targets(db,period).get(category)
                effective = manual if manual is not None else cents if number in selected else cls._default_targets(db,period).get(category)
                if effective is not None:
                    planned = cls._planned(db,period)
                    minimum = sum(planned.get(identity,0) for identity in children)
                    if effective<minimum:
                        cls._invalid_parent_amount(period,minimum)
        db.executemany('DELETE FROM budget_schedules WHERE category_id=? AND month=?',
                       ((category,f'{year}-{number:02d}') for number in sorted(previous.keys()-selected)))
        db.executemany('''INSERT INTO budget_schedules(month,category_id,cents) VALUES (?,?,?)
            ON CONFLICT(category_id,month) DO UPDATE SET cents=excluded.cents''',
            ((f'{year}-{number:02d}',category,cents) for number in sorted(selected) if previous.get(number)!=cents))

    @classmethod
    def _below_child_targets(cls,db,category,month,cents,scope):
        if scope=='month':
            planned=cls._planned(db,month)
            minimum=sum(planned.get(child,0) for child, in db.execute(
                'SELECT id FROM categories WHERE parent_id=?',(category,)))
            return (month,minimum) if cents<minimum else None

        # The effective amount changes only at a default or on either side of a monthly override.
        return db.execute('''
            WITH children AS (SELECT id FROM categories WHERE parent_id=:category),
                 next_default AS (SELECT MIN(month) AS month FROM budget_defaults
                                  WHERE category_id=:category AND month>:start),
                 exceptions AS (SELECT DISTINCT month FROM budget_monthly_effective WHERE month>=:start
                                AND (category_id=:category OR category_id IN (SELECT id FROM children))),
                 points(month) AS (
                     SELECT :start
                     UNION SELECT month FROM budget_defaults WHERE month>=:start AND category_id IN (SELECT id FROM children)
                     UNION SELECT month FROM exceptions
                     UNION SELECT strftime('%Y-%m',month||'-01','+1 month') FROM exceptions
                 ),
                 affected AS (SELECT p.month FROM points p CROSS JOIN next_default n
                              WHERE p.month>=:start AND (n.month IS NULL OR p.month<n.month)
                                AND NOT EXISTS(SELECT 1 FROM budget_monthly_effective exception
                                               WHERE exception.category_id=:category AND exception.month=p.month))
            SELECT a.month, SUM(COALESCE(b.cents,(
                SELECT d.cents FROM budget_defaults d
                WHERE d.category_id=c.id AND d.month<=a.month ORDER BY d.month DESC LIMIT 1
            ),0)) AS minimum
            FROM affected a CROSS JOIN children c
            LEFT JOIN budget_monthly_effective b ON b.category_id=c.id AND b.month=a.month
            GROUP BY a.month HAVING minimum>:cents ORDER BY a.month LIMIT 1
        ''',dict(category=category,start=month,cents=cents)).fetchone()

    @staticmethod
    def _default_targets(db,month):
        try:
            rows = db.execute('''SELECT c.id, (
                SELECT b.cents FROM budget_defaults b
                WHERE b.category_id=c.id AND b.month<=? ORDER BY b.month DESC LIMIT 1)
                FROM categories c''', (month,))
        except DatabaseError as error:
            if str(error) != 'no such table: budget_defaults':
                raise
            return {}
        return {identity: cents for identity, cents in rows if cents is not None}

    @classmethod
    def _planned(cls,db,month):
        return cls._default_targets(db,month)|cls._effective_monthly_targets(db,month)

    @staticmethod
    def _monthly_targets(db,month):
        return dict(db.execute('SELECT category_id,cents FROM budgets WHERE month=?',(month,)))

    @staticmethod
    def _effective_monthly_targets(db,month):
        stored=dict(db.execute('SELECT category_id,cents FROM budget_monthly_effective WHERE month=?',(month,)))
        terms=BudgetTerms.at(db,month)
        if not terms:
            return stored
        canonical=dict(db.execute('SELECT id,kind FROM categories'))
        return stored|{c:term[3] for (c,k),term in terms.items() if canonical.get(c)==k}|Budgets._monthly_targets(db,month)

    @staticmethod
    def _legacy_transfer_marker(description):
        # Bank statements may have saved the two sides as independent entries.
        # Generic PIX, TED and transfers to other parties do not establish ownership.
        folded = normalize('NFKD',description.casefold()).encode('ascii','ignore').decode()
        folded = ' '.join(re.findall(r'[a-z0-9]+',folded))
        match = Budgets.TRANSFER_LABEL.fullmatch(folded)
        return 0 if not match else 1 if match['scope']=='entre contas' else 2

    @staticmethod
    def _contributions(db, *, exclude_investments=False):
        db.create_function('budget_transfer_marker', 1, Budgets._legacy_transfer_marker, deterministic=True)
        tables = {name for name, in db.execute(
            "SELECT name FROM sqlite_master WHERE name IN "
            "('card_purchases','card_realized_installments','card_refunds','card_invoice_refunds')")}
        movements = """
            SELECT m.category_id, CASE WHEN m.cents>0 THEN 'income' ELSE 'expense' END,
                   ABS(m.cents), m.day, m.description, m.account_id, 'movement', m.id, 0
            FROM movements m
            WHERE m.deleted=0 AND m.transfer_id IS NULL AND m.day BETWEEN :start AND :end
              AND NOT EXISTS(SELECT 1 FROM reversals r WHERE r.movement_id=m.id)
              AND NOT EXISTS(SELECT 1 FROM legacy_internal_transfers t WHERE t.id=m.id)
        """
        sources = []
        if 'card_purchases' in tables:
            movements += """
                AND NOT EXISTS(SELECT 1 FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
                               WHERE e.movement_id=m.id)
            """
            installments = CardSchedule.sql(db)
            sources.append(f"""
                SELECT e.category_id, 'expense', i.cents, i.due, e.description, m.account_id,
                       'installment', p.id, i.number
                FROM {installments} i JOIN card_purchases p ON p.id=i.purchase_id
                JOIN lifecycle_entries e ON e.id=p.entry_id JOIN movements m ON m.id=e.movement_id
                WHERE e.deleted=0 AND m.deleted=0 AND e.realized_day IS NOT NULL AND e.state IN (2,3)
                  AND i.due BETWEEN :start AND :end
            """)
        if 'card_invoice_refunds' in tables:
            movements += ' AND NOT EXISTS(SELECT 1 FROM card_invoice_refunds f WHERE f.movement_id=m.id)'
            sources.append('''
                SELECT m.category_id, 'expense', -m.cents, f.invoice_due, m.description, m.account_id,
                       'card_credit', m.id, 0
                FROM card_invoice_refunds f JOIN movements m ON m.id=f.movement_id
                WHERE m.deleted=0 AND f.invoice_due BETWEEN :start AND :end
            ''')
        sources.extend((movements, *Budgets._reversal_sources('card_refunds' in tables)))
        account_filter = ''
        if exclude_investments:
            account_filter = f'JOIN accounts a ON a.id=b.account_id WHERE a.account_type NOT IN {Budgets.INVESTMENT_ACCOUNTS}'
        return """WITH legacy_transfer_candidates AS (
            SELECT m.id,m.day,m.account_id,m.cents,budget_transfer_marker(m.description) AS marker
            FROM movements m
            WHERE m.deleted=0 AND m.transfer_id IS NULL AND m.category_id IS NULL
              AND (m.day BETWEEN :start AND :end OR m.day IN (
                  SELECT original.day FROM reversals r JOIN movements original ON original.id=r.original_movement_id
                  WHERE r.day BETWEEN :start AND :end AND original.category_id IS NULL))
              AND budget_transfer_marker(m.description)>0
        ), legacy_transfer_pairs AS (
            SELECT day,abs(cents) AS amount FROM legacy_transfer_candidates WHERE marker=1
            GROUP BY day,abs(cents)
            HAVING count(*)=2 AND sum(cents)=0 AND count(DISTINCT account_id)=2
        ), legacy_internal_transfers AS (
            SELECT m.id FROM legacy_transfer_candidates m
            WHERE m.marker=2 OR EXISTS (
                SELECT 1 FROM legacy_transfer_pairs p WHERE p.day=m.day AND p.amount=abs(m.cents))
        ), contribution_sources(category_id, kind, cents, day, description, account_id, source, id, part) AS (
            """ + " UNION ALL ".join(sources) + f"""
        ), contributions AS (
            SELECT b.* FROM contribution_sources b {account_filter}
        ) """

    @staticmethod
    def _reversal_sources(has_card_refunds):
        original = """
            SELECT r.category_id, r.economic_kind, -r.cents, r.day, m.description, m.account_id,
                   'reversal', r.id, 0
            FROM reversals r JOIN movements m ON m.id=r.movement_id
            WHERE r.day BETWEEN :start AND :end AND r.economic_kind!='transfer'
              AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id)
              AND NOT EXISTS(SELECT 1 FROM legacy_internal_transfers t WHERE t.id=r.original_movement_id)
        """
        if not has_card_refunds:
            return (original,)
        return (
            original + " AND NOT EXISTS(SELECT 1 FROM card_refunds f WHERE f.reversal_id=r.id)",
            """
            SELECT r.category_id, r.economic_kind, -a.cents, a.due, m.description, m.account_id,
                   'card_credit', r.id, a.number
            FROM card_refund_allocations a JOIN reversals r ON r.id=a.reversal_id
            JOIN movements m ON m.id=r.movement_id
            WHERE a.due BETWEEN :start AND :end
              AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id)
            """,
        )

    def report(self,month):
        month = self.month(month)
        with self.accounts.connect() as db:
            defaults = self._default_targets(db,month)
            monthly = self._monthly_targets(db,month)
            planned = defaults|self._effective_monthly_targets(db,month)
            from budget_natures import BudgetNatures
            base_kinds=dict(db.execute('SELECT id,kind FROM categories'))
            defaults={(c,base_kinds[c]):v for c,v in defaults.items()}
            monthly={(c,base_kinds[c]):v for c,v in monthly.items()}
            planned={(c,base_kinds[c]):v for c,v in planned.items()}
            defaults.update(BudgetNatures.targets(db,month,'forward'))
            monthly.update(BudgetNatures.targets(db,month,'month'))
            planned.update(BudgetNatures.targets(db,month,'forward')|BudgetNatures.targets(db,month,'seasonal')|BudgetNatures.targets(db,month,'month'))
            by_category = {}
            unclassified = []
            for cid, kind, amount in db.execute(self._contributions(db, exclude_investments=True) + """
                SELECT b.category_id, b.kind, SUM(b.cents)
                FROM contributions b GROUP BY b.category_id, b.kind ORDER BY b.kind
                """, dict(start=month+'-01', end=month+'-31')):
                if cid is None:
                    if amount:
                        unclassified.append(dict(kind=kind, actual=amount))
                else:
                    by_category[(cid,kind)] = by_category.get((cid,kind), 0) + amount
            terms=BudgetTerms.at(db,month)
            rows = []
            roots = {}
            from category_scope import CategoryScope
            shared=CategoryScope.shared_ids(db)
            categories=list(db.execute('SELECT id,parent_id,name,kind,archived FROM categories ORDER BY parent_id IS NOT NULL,kind,name,id'))
            for cid,parent,name,base,archived in categories:
                for kind in (('income','expense') if (parent or cid) in shared else (base,)):
                    if parent is None:
                        target = planned.get((cid,kind))
                        root = dict(category_id=cid, name=name, kind=kind, shared=cid in shared, archived=bool(archived),
                                    planned=target, configured_planned=target, default_planned=defaults.get((cid,kind)),
                                    monthly_planned=monthly.get((cid,kind)),
                                    actual=by_category.get((cid,kind), 0),
                                    direct_actual=by_category.get((cid,kind)), children=[])
                        term=terms.get((cid,kind))
                        if term:
                            root.update(term_revision=BudgetTerms.signature(term),term_amount=term[3])
                        roots[(cid,kind)] = root
                        rows.append(root)
                    elif (cid,kind) in by_category or (cid,kind) in planned or not (archived or roots[(parent,kind)]['archived']):
                        target = planned.get((cid,kind))
                        actual = by_category.get((cid,kind), 0)
                        child = dict(category_id=cid, name=name, kind=kind, archived=bool(archived or roots[(parent,kind)]['archived']),
                                     planned=target, default_planned=defaults.get((cid,kind)), monthly_planned=monthly.get((cid,kind)), actual=actual,
                                     remaining=None if target is None else target - actual)
                        term=terms.get((cid,kind))
                        if term:
                            child.update(term_revision=BudgetTerms.signature(term),term_amount=term[3])
                        roots[(parent,kind)]['children'].append(child)
                        roots[(parent,kind)]['actual'] += child['actual']
            for row in rows:
                child_targets = [child['planned'] for child in row['children'] if child['planned'] is not None]
                row['children_planned'] = sum(child_targets) if child_targets else None
                if child_targets:
                    row['planned'] = max(row['planned'] or 0, row['children_planned'])
                row['remaining'] = None if row['planned'] is None else row['planned'] - row['actual']
            rows = [row for row in rows if not row['archived'] or row['planned'] is not None
                    or (row['category_id'],row['kind']) in by_category or row['children']]
            report=dict(month=month, rows=rows, unclassified=unclassified)
            report['summary']=self.summary(rows,unclassified)
            from budget_progress import annotate
            annotate(report)
            return report

    @staticmethod
    def summary(rows,unclassified):
        result={}
        for kind in ('income','expense'):
            roots=[r for r in rows if r['kind']==kind]
            unknown=sum(r['planned'] is None for r in roots)
            other=sum(r['actual'] for r in unclassified if r['kind']==kind)
            result[kind]=dict(planned=sum(r['planned'] or 0 for r in roots),actual=sum(r['actual'] for r in roots)+other,
                              complete=bool(roots) and not unknown and not other,missing=unknown,unclassified=other)
        result['balance']=dict(planned=result['income']['planned']-result['expense']['planned'] if result['income']['complete'] and result['expense']['complete'] else None,
                               actual=result['income']['actual']-result['expense']['actual'])
        return result

    def suggestion(self,month,category,*,today=None,kind=None):
        from datetime import date,timedelta
        from decimal import Decimal,ROUND_HALF_UP
        from account_dates import today_in_sao_paulo
        month=self.month(month);today=today or today_in_sao_paulo()
        if type(category) is not int or not 1<=category<=2**63-1:raise ValueError('Categoria inválida.')
        anchor=min(date.fromisoformat(month+'-01'),today.replace(day=1))
        index=anchor.year*12+anchor.month-1
        periods=[]
        for offset in (3,2,1):
            year,part=divmod(index-offset,12)
            if year<1900:raise ValueError('Histórico anterior ao intervalo suportado.')
            periods.append(date(year,part+1,1))
        with self.accounts.connect() as db:
            row=db.execute('''SELECT c.name,c.kind,c.archived OR COALESCE(p.archived,0)
                FROM categories c LEFT JOIN categories p ON p.id=c.parent_id WHERE c.id=?''',(category,)).fetchone()
            if not row or row[2]:raise ValueError('Selecione uma categoria ou subcategoria ativa.')
            from category_scope import CategoryScope
            if kind is not None and kind not in CategoryScope.kinds(db,category):
                raise ValueError('Natureza indisponível.')
            direction=kind or row[1]
            has_cards = db.execute("SELECT 1 FROM sqlite_master WHERE name='cards' AND type='table'").fetchone()
            coverage = f'SELECT initial_day FROM accounts a WHERE a.account_type NOT IN {self.INVESTMENT_ACCOUNTS}'
            if has_cards:
                coverage += ' AND (a.cents<>0 OR NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=a.id))'
            accounts=list(db.execute(coverage))
            amounts=dict(db.execute(self._contributions(db, exclude_investments=True)+'''SELECT substr(b.day,1,7),sum(b.cents)
                FROM contributions b LEFT JOIN categories c ON c.id=b.category_id
                WHERE (b.category_id=:category OR c.parent_id=:category) AND b.kind=:kind GROUP BY substr(b.day,1,7)''',
                dict(start=periods[0].isoformat(),end=(anchor-timedelta(days=1)).isoformat(),category=category,kind=direction)))
        samples=[]
        for position,period in enumerate(periods):
            end=periods[position+1] if position<2 else anchor
            eligible=[initial for initial, in accounts if initial and initial<end.isoformat()]
            unknown=any(not initial for initial, in accounts)
            covered=bool(eligible) and not unknown and all(initial<=period.isoformat() for initial in eligible)
            samples.append(dict(month=period.strftime('%Y-%m'),actual=amounts.get(period.strftime('%Y-%m'),0),covered=covered,
                                reason='' if covered else 'Controle sem cobertura completa neste mês.'))
        known=[s['actual'] for s in samples if s['covered']]
        mean=int((Decimal(sum(known))/len(known)).quantize(Decimal('1'),rounding=ROUND_HALF_UP)) if known else None
        return dict(month=month,category_id=category,category=row[0],kind=direction,samples=samples,covered_months=len(known),
                    mean_cents=mean,suggested_cents=max(0,mean) if mean is not None else None,
                    note='Sugestão não altera metas. Meses sem cobertura são excluídos da média; um mês coberto sem movimentos entra como zero.'+(' Média negativa por estornos: sugerido zero.' if mean is not None and mean<0 else ''))

    def details(self, month, category, kind=None, offset=0, direct=False):
        month = self.month(month)
        page_size = 50
        with self.accounts.connect() as db:
            if category == 'none':
                where = 'b.category_id IS NULL AND b.kind=:kind'
            else:
                row = db.execute('SELECT parent_id,kind FROM categories WHERE id=?', (category,)).fetchone()
                if not row:
                    raise ValueError('Categoria indisponível.')
                kind=kind or row[1]
                where = 'b.category_id=:category'
                if row[0] is None and not direct:
                    where = '(' + where + ' OR c.parent_id=:category)'
            if kind is not None:
                if kind not in ('income','expense'):raise ValueError('Natureza inválida.')
                where='('+where+') AND b.kind=:kind'
            rows = db.execute(self._contributions(db, exclude_investments=True) + """
                SELECT b.day, b.description, a.name, b.source, b.part, b.cents, c.name,
                       e.id,e.state,e.revision,m.account_id,m.cents,m.category_id,m.contact_id,m.payment_method_id
                FROM contributions b JOIN accounts a ON a.id=b.account_id
                LEFT JOIN categories c ON c.id=b.category_id
                LEFT JOIN movements m ON b.source='movement' AND m.id=b.id
                LEFT JOIN lifecycle_entries e ON b.source='movement' AND e.movement_id=m.id
                WHERE """ + where + """
                ORDER BY b.day DESC, b.source, b.id DESC, b.part
                LIMIT :limit OFFSET :offset
                """, dict(start=month+'-01', end=month+'-31', category=category, kind=kind,
                          limit=page_size+1, offset=offset)).fetchall()
            return dict(rows=[dict(day=day, description=desc, account=account, source=source,
                                   part=part, cents=cents, category=name,
                                   entry_id=entry_id, state=state, revision=revision,
                                   account_id=account_id, movement_cents=movement_cents,
                                   category_id=category_id, contact_id=contact_id,
                                   payment_method_id=payment_method_id)
                              for day, desc, account, source, part, cents, name, entry_id, state,
                                  revision, account_id, movement_cents, category_id, contact_id,
                                  payment_method_id in rows[:page_size]],
                        next_offset=offset+page_size if len(rows)>page_size else None)
