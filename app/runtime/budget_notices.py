"""Transactional, personal goal milestones for confirmed bank entry writes."""
import re
from budgets import Budgets


class BudgetNotices:
    ACTIONS={'movement','movement-with-attachment','edit-entry','edit-entry-with-attachments',
             'realize-entry','recurring','edit-occurrence','realize-occurrence'}

    @staticmethod
    def install(db):
        db.execute('CREATE TABLE IF NOT EXISTS budget_notice_milestones(actor_id INTEGER NOT NULL, category_id INTEGER NOT NULL, month TEXT NOT NULL, level INTEGER NOT NULL, PRIMARY KEY(actor_id,category_id,month,level))')
        db.execute('CREATE TABLE IF NOT EXISTS budget_notice_nature_milestones(actor_id INTEGER NOT NULL,category_id INTEGER NOT NULL,kind TEXT NOT NULL,month TEXT NOT NULL,level INTEGER NOT NULL,PRIMARY KEY(actor_id,category_id,kind,month,level))')

    @classmethod
    def change_canonical_nature(cls,db,category_ids,previous_kind,kind):
        placeholders=','.join('?' for _ in category_ids)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='budget_notice_milestones'").fetchone():
            cls.install(db)
            db.execute(f'''INSERT OR IGNORE INTO budget_notice_nature_milestones(actor_id,category_id,kind,month,level)
                SELECT actor_id,category_id,?,month,level FROM budget_notice_milestones
                WHERE category_id IN ({placeholders})''',(previous_kind,*category_ids))
            db.execute(f'DELETE FROM budget_notice_milestones WHERE category_id IN ({placeholders})',category_ids)
            db.execute(f'''INSERT OR IGNORE INTO budget_notice_milestones(actor_id,category_id,month,level)
                SELECT actor_id,category_id,month,level FROM budget_notice_nature_milestones
                WHERE kind=? AND category_id IN ({placeholders})''',(kind,*category_ids))
            db.execute(f'''DELETE FROM budget_notice_nature_milestones
                WHERE kind=? AND category_id IN ({placeholders})''',(kind,*category_ids))

    @staticmethod
    def snapshot(accounts, month):
        report=accounts.budgets.report(month)
        rows={}
        for root in report['rows']:
            for row in (root,*root.get('children',())):
                rows[(row['category_id'],row['kind'])]=dict(name=row['name'],kind=row['kind'],target=row['planned'],
                    actual=row['actual'],parent=None if row is root else root['category_id'])
        return rows

    @classmethod
    def before(cls,accounts,action,data):
        if action=='recurring' and not data.get('first_paid'):return None
        if action in ('card-purchases','card-realizations','card-purchase-edit'):
            from card_purchases import CardPurchases
            from card_realizations import CardRealizations
            from card_purchase_edits import CardPurchaseEdits
            if action=='card-purchases' and data.get('realize') is not True:return None
            if action=='card-purchase-edit' and data.get('state')!='confirmed':return None
            service=(CardPurchases(accounts) if action=='card-purchases' else
                     CardRealizations(accounts) if action=='card-realizations' else CardPurchaseEdits(accounts))
            quote=service.preview(data)
            month=quote['allocations'][0]['due'][:7]
            return month,cls.snapshot(accounts,month)
        day=data.get('day','')
        if action not in cls.ACTIONS or not isinstance(day,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',day):
            return None
        try:month=Budgets.month(day[:7])
        except ValueError:return None  # Preserve the write handler's date error.
        return month,cls.snapshot(accounts,month)

    @classmethod
    def import_before(cls,accounts,preview,selected):
        if not preview or not isinstance(selected,list) or any(type(n) is not int for n in selected):
            return []
        chosen=set(selected)
        months=set()
        for row in preview['rows']:
            op=row.get('operation',{})
            if row['line'] not in chosen or row.get('errors') or row.get('rule_ignored') or op.get('planned') or not op.get('category_id') or op.get('kind') not in ('income','expense'):
                continue
            day=op.get('first_invoice_due','') if op.get('card_id') else op.get('day','')
            if isinstance(day,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',day):months.add(Budgets.month(day[:7]))
        return [(month,cls.snapshot(accounts,month)) for month in sorted(months)]

    @classmethod
    def collect(cls,db,accounts,actor,before):
        if before is None:return []
        month,old=before
        current=cls.snapshot(accounts,month)
        candidates=[]
        for cid,row in current.items():
            prior=old.get(cid)
            target=row['target']
            if prior is None or type(target) is not int or target<0 or prior['target']!=target:
                continue
            if target==0:
                crossed=[100] if row['kind']=='expense' and prior['actual']<=0<row['actual'] else []
            else:
                crossed=[level for level in (80,100) if prior['actual']*100<target*level<=row['actual']*100]
            if crossed:candidates.append((cid[0],row,crossed))
        if not candidates:return []
        BudgetNotices.install(db)
        notices=[]
        from budget_natures import BudgetNatures
        for cid,row,levels in candidates:
            fresh=[]
            for level in levels:
                if BudgetNatures.alternate(db,cid,row['kind']):
                    inserted=db.execute('INSERT OR IGNORE INTO budget_notice_nature_milestones VALUES(?,?,?,?,?)',(actor,cid,row['kind'],month,level))
                else:
                    inserted=db.execute('INSERT OR IGNORE INTO budget_notice_milestones VALUES(?,?,?,?)',(actor,cid,month,level))
                if inserted.rowcount:fresh.append(level)
            if fresh:
                notices.append(dict(category_id=cid,category=row['name'],kind=row['kind'],month=month,
                    level=max(fresh),actual_cents=row['actual'],target_cents=row['target'],parent=row['parent']))
        # When both levels describe the same transaction, prefer the specific child.
        parents={(n['parent'],n['kind']) for n in notices if n['parent'] is not None}
        return [{k:v for k,v in n.items() if k!='parent'} for n in notices if (n['category_id'],n['kind']) not in parents]
