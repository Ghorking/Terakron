"""Seasonal budget terms with bounded or open-ended validity."""
from hashlib import sha256
import json
import re

from database_backend import Error as DatabaseError
from finance_validation import FinanceValidationError


class BudgetTerms:
    @staticmethod
    def exists(db):
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='budget_terms'").fetchone()

    @classmethod
    def install(cls, db):
        from audit_trail import AuditTrail
        db.execute("""CREATE TABLE IF NOT EXISTS budget_terms(
            category_id INTEGER NOT NULL REFERENCES categories(id),
            kind TEXT NOT NULL CHECK(kind IN ('income','expense')),
            month TEXT NOT NULL, end_year TEXT, mask INTEGER NOT NULL CHECK(mask BETWEEN 1 AND 4095),
            cents INTEGER NOT NULL CHECK(cents>=0),
            PRIMARY KEY(category_id,kind,month))""")
        AuditTrail.install(db,tables=("budget_terms",))

    @classmethod
    def at(cls, db, month, category=None, kind=None):
        try:
            rows = db.execute("""SELECT t.category_id,t.kind,t.month,t.end_year,t.mask,t.cents
                FROM budget_terms t WHERE t.month<=?
                AND (? IS NULL OR t.category_id=?) AND (? IS NULL OR t.kind=?)
                AND NOT EXISTS(SELECT 1 FROM budget_terms n
                    WHERE n.category_id=t.category_id AND n.kind=t.kind AND n.month>t.month AND n.month<=?)""",
                (month, category, category, kind, kind, month))
        except DatabaseError as error:
            if str(error) != 'no such table: budget_terms':
                raise
            return {}
        selected=1 << (int(month[5:])-1)
        return {(cat,nature):(start,end,mask,cents) for cat,nature,start,end,mask,cents in rows
                if (end is None or month[:4]<=end) and mask & selected}

    @staticmethod
    def signature(term):
        return sha256(json.dumps(term).encode()).hexdigest() if term else ""

    @classmethod
    def year(cls, db, year, category, kind, legacy):
        amounts=dict(legacy[0])
        revisions=[]
        for m in range(1,13):
            key=f"{year}-{m:02d}"
            term=cls.at(db,key,category,kind).get((category,kind))
            if term:
                amounts[m]=term[3]
                revisions.append((m,term))
        signature=sha256(json.dumps([legacy[1],revisions]).encode()).hexdigest() if revisions else legacy[1]
        return amounts,signature

    @classmethod
    def save(cls, db, data, kind, cents, expected):
        months=data.get("months")
        if (not isinstance(months,list) or not months or
                any(type(n) is not int or not 1<=n<=12 for n in months) or len(set(months))!=len(months)):
            raise FinanceValidationError("Marque pelo menos um mês válido.")
        if data.get("expected_schedule")!=expected:
            raise FinanceValidationError("A meta do ano mudou. Reabra a edição para conferir.",code="203")
        month=data["month"][:4]+"-01"
        end=data["term_end"]
        if end!="forever" and (not isinstance(end,str) or not re.fullmatch(r"[0-9]{4}",end) or end<month[:4]):
            raise FinanceValidationError("O último ano precisa ser igual ou posterior ao ano inicial.")
        cls.write(db,data["category_id"],kind,month,None if end=="forever" else end,
                  sum(1 << (n-1) for n in months),cents)

    @classmethod
    def write(cls, db, category, kind, month, end, mask, cents):
        cls.install(db)
        db.execute("""INSERT INTO budget_terms VALUES(?,?,?,?,?,?)
            ON CONFLICT(category_id,kind,month) DO UPDATE SET end_year=excluded.end_year,mask=excluded.mask,cents=excluded.cents""",
            (category,kind,month,end,mask,cents))

    @classmethod
    def validate_family(cls, db, category, kind, start, budgets):
        if not cls.exists(db):
            return
        parent,canonical=db.execute("""SELECT COALESCE(c.parent_id,c.id), COALESCE(p.kind,c.kind)
            FROM categories c LEFT JOIN categories p ON p.id=c.parent_id WHERE c.id=?""",(category,)).fetchone()
        children=[c for c, in db.execute("SELECT id FROM categories WHERE parent_id=?",(parent,))]
        if not children or not db.execute("""SELECT 1 FROM budget_terms WHERE kind=?
            AND (category_id=? OR category_id IN (SELECT id FROM categories WHERE parent_id=?))""",
            (kind,parent,parent)).fetchone():
            return
        periods={start}
        for table in ("budgets","budget_defaults","budget_schedules","budget_nature_targets","budget_terms"):
            periods.update(m for m, in db.execute(f"""SELECT DISTINCT month FROM {table}
                WHERE (category_id=? OR category_id IN (SELECT id FROM categories WHERE parent_id=?))""",
                (parent,parent)) if m>=start)
        periods.update(end+"-12" for end, in db.execute("""SELECT DISTINCT end_year FROM budget_terms
            WHERE kind=? AND end_year IS NOT NULL AND (category_id=? OR category_id IN
                (SELECT id FROM categories WHERE parent_id=?))""",(kind,parent,parent)) if end+"-12">=start)
        # In each interval between boundaries, twelve successive months
        # exercise every seasonal pattern. The extra month covers expiry.
        checks=set()
        for month in periods:
            base=int(month[:4])*12+int(month[5:])-1
            for offset in range(13):
                y,m=divmod(base+offset,12)
                if y<=9999:
                    checks.add(f"{y:04d}-{m+1:02d}")
        for month in sorted(checks):
            if canonical==kind:
                amounts=budgets._planned(db,month)
            else:
                from budget_natures import BudgetNatures
                targets=BudgetNatures.targets(db,month,"forward")|BudgetNatures.targets(db,month,"seasonal")|BudgetNatures.targets(db,month,"month")
                amounts={c:v for (c,n),v in targets.items() if n==kind}
            maximum=amounts.get(parent)
            minimum=sum(amounts.get(child,0) for child in children)
            if maximum is not None and maximum<minimum:
                budgets._invalid_parent_amount(month,minimum)
