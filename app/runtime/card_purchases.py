from datetime import date
from account_dates import today_in_sao_paulo
from finance_validation import FinanceValidationError, FUTURE_REALIZED, INVALID_AMOUNT, INVALID_DATE, INVALID_INSTALLMENTS, POSITIVE_AMOUNT, card_destination_error
from card_schedule import CardSchedule
from card_classifications import CardClassifications
"""Compras candidatas: original único e alocações econômicas, sem pagamento."""
import hashlib
import json
from contextlib import contextmanager
from cards import Cards
from card_calendar import BillingRules, iso_day
from card_allocations import PurchaseProjection
from audit_trail import AuditTrail


class CardPurchases:
    def __init__(self, accounts):
        self.accounts = accounts

    @staticmethod
    def install(db):
        Cards.install(db)
        db.execute('''CREATE TABLE IF NOT EXISTS card_purchases(
            id INTEGER PRIMARY KEY,card_id INTEGER NOT NULL REFERENCES cards(id),
            entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
            installments INTEGER NOT NULL CHECK(installments BETWEEN 1 AND 1200))''')
        db.execute('CREATE INDEX IF NOT EXISTS card_purchases_card ON card_purchases(card_id,id)')
        db.execute('''CREATE TABLE IF NOT EXISTS card_installments(
            purchase_id INTEGER NOT NULL REFERENCES card_purchases(id),
            number INTEGER NOT NULL CHECK(number>0),cents INTEGER NOT NULL CHECK(cents>0),
            closing TEXT NOT NULL,due TEXT NOT NULL,PRIMARY KEY(purchase_id,number))''')
        db.execute('CREATE INDEX IF NOT EXISTS card_installments_due ON card_installments(due,purchase_id)')
        db.execute('''CREATE TABLE IF NOT EXISTS card_purchase_commands(
            command_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,
            purchase_id INTEGER NOT NULL REFERENCES card_purchases(id))''')
        db.execute('UPDATE card_schema SET version=3 WHERE id=1 AND version=2')
        db.execute('DROP TRIGGER IF EXISTS card_movement_guard_insert')
        db.execute('''CREATE TRIGGER card_movement_guard_insert BEFORE INSERT ON movements
            WHEN EXISTS(SELECT 1 FROM cards WHERE account_id=NEW.account_id) AND card_purchase_write()=0
            BEGIN SELECT RAISE(ABORT,'Use o fluxo próprio de compra ou pagamento do cartão.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_entry_insert_guard BEFORE INSERT ON lifecycle_entries
            WHEN EXISTS(SELECT 1 FROM cards WHERE account_id=NEW.account_id OR account_id=NEW.destination_id)
              AND card_purchase_write()=0
            BEGIN SELECT RAISE(ABORT,'Use o fluxo próprio de planejamento da compra do cartão.'); END''')
        for table in ('card_purchases','card_installments','card_purchase_commands'):
            for event in ('UPDATE','DELETE'):
                db.execute('CREATE TRIGGER IF NOT EXISTS '+table+'_immutable_'+event.lower()+
                           ' BEFORE '+event+' ON '+table+" BEGIN SELECT RAISE(ABORT,'Use a revisão própria da compra do cartão.'); END")
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_installment_insert_guard BEFORE INSERT ON card_installments
            WHEN EXISTS(SELECT 1 FROM card_purchase_commands WHERE purchase_id=NEW.purchase_id)
              OR NEW.number>(SELECT installments FROM card_purchases WHERE id=NEW.purchase_id)
            BEGIN SELECT RAISE(ABORT,'Cronograma da compra já confirmado ou parcela inválida.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_purchase_complete BEFORE INSERT ON card_purchase_commands
            WHEN (SELECT count(*) FROM card_installments WHERE purchase_id=NEW.purchase_id)
                 != (SELECT installments FROM card_purchases WHERE id=NEW.purchase_id)
              OR (SELECT COALESCE(sum(cents),0) FROM card_installments WHERE purchase_id=NEW.purchase_id)
                 != (SELECT e.cents FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id WHERE p.id=NEW.purchase_id)
            BEGIN SELECT RAISE(ABORT,'O cronograma precisa preservar o total e todas as parcelas.'); END''')
        fields=('kind','account_id','destination_id','description','cents','category_id','contact_id','payment_method_id',
                'expected_day','realized_day','movement_id','transfer_id','deleted')
        same=' AND '.join('OLD.'+f+' IS NEW.'+f for f in fields)
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_entry_update_guard BEFORE UPDATE ON lifecycle_entries
            WHEN EXISTS(SELECT 1 FROM card_purchases WHERE entry_id=OLD.id)
              AND NOT (OLD.realized_day IS NOT NULL AND OLD.state IN (2,3) AND NEW.state IN (2,3) AND '''+same+''')
            BEGIN SELECT RAISE(ABORT,'Use o fluxo próprio da compra para alterar previsão ou valores.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_entry_delete_guard BEFORE DELETE ON lifecycle_entries
            WHEN EXISTS(SELECT 1 FROM card_purchases WHERE entry_id=OLD.id)
            BEGIN SELECT RAISE(ABORT,'Compra de cartão preserva histórico.'); END''')
        AuditTrail.install(db)

    @staticmethod
    def digest(value):
        return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()

    def normalize(self, data):
        if not isinstance(data,dict): raise FinanceValidationError('Informe os dados da compra.')
        cid=data.get('card_id')
        if type(cid) is not int or not 1<=cid<=2**63-1: raise FinanceValidationError('Cartão inválido.')
        description=data.get('description')
        if not isinstance(description,str) or not 1<=len(description.strip())<=160:
            raise FinanceValidationError('Informe uma descrição com até 160 caracteres.', field='description')
        realize=data.get('realize')
        if type(realize) is not bool: raise FinanceValidationError('Escolha explicitamente previsão ou compra realizada.')
        try:
            day = iso_day(data.get('purchased')).isoformat()
        except FinanceValidationError:
            raise FinanceValidationError(INVALID_DATE, field='purchased') from None
        if realize and date.fromisoformat(day) > today_in_sao_paulo():
            raise FinanceValidationError(FUTURE_REALIZED, field='purchased')
        category=data.get('category_id')
        if category is not None and (type(category) is not int or not 1<=category<=2**63-1):
            raise FinanceValidationError('Categoria inválida.', field='category_id')
        count=data.get('installments')
        if type(count) is not int or not 1<=count<=1200: raise FinanceValidationError(INVALID_INSTALLMENTS, field='installments')
        try:
            cents = self.accounts.parse_amount(data.get('amount'))
        except FinanceValidationError:
            raise FinanceValidationError(INVALID_AMOUNT, field='amount') from None
        if cents<=0: raise FinanceValidationError(POSITIVE_AMOUNT, field='amount')
        payload=dict(card_id=cid,description=description.strip(),realize=realize,purchased=day,
                    category_id=category,installments=count,cents=cents)
        if 'member_id' in data:payload['member_id']=data['member_id']
        payload.update(CardClassifications.normalize(data))
        from card_terms import CardTerms
        return CardTerms.with_invoice(CardTerms.normalize(payload,data.get('first_installment',1)),data)

    def _preview(self, db, payload, *, card_snapshot=None):
        card_id=payload['card_id']
        if card_snapshot is not None and card_id in card_snapshot:
            row=card_snapshot[card_id]
        else:
            row=db.execute('''SELECT c.account_id,c.limit_cents,c.closing_day,c.due_day,c.closing_policy,
            a.active,CASE WHEN a.cents<>0 THEN a.initial_day END,a.cents+COALESCE((SELECT sum(cents) FROM movements WHERE account_id=a.id AND deleted=0),0),
            (SELECT count(*) FROM card_purchases WHERE card_id=c.id)
            FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=?''',(card_id,)).fetchone()
            if card_snapshot is not None:
                card_snapshot[card_id]=row
        if not row or not row[5]:
            raise card_destination_error(registered=bool(row), active=False, field='card_id')
        from card_members import CardMembers
        member=None
        if CardMembers.enabled(db):
            default=db.execute("SELECT id FROM card_members WHERE card_id=? AND kind='main'",(payload['card_id'],)).fetchone()
            member=CardMembers.validate(db,payload['card_id'],payload.get('member_id',default[0] if default else None))
        self.accounts.check_category(db,payload['category_id'],'expense')
        CardClassifications.validate(db,payload)
        rules=BillingRules(row[2],row[3],row[4])
        plan=PurchaseProjection.prepare('preview',payload['purchased'],payload['cents'],payload['installments'],
                                        rules,payload['category_id'])
        allocations=[dict(number=p.number,cents=p.cents,closing=p.closing,due=p.due) for p in plan.allocations]
        from card_terms import CardTerms
        allocations=CardTerms.invoice(allocations,payload,rules)
        CardTerms.check_opening_overlap(db,payload['card_id'],row[0],payload['purchased'],row[6],
                                        payload,allocations[0]['due'])
        for a in allocations:a['display_number']=a['number']+payload.get('first_installment',1)-1
        return dict(account_id=row[0],member_id=member,signature=self.digest([payload,row,allocations]),allocations=allocations,
                    card_balance_cents=row[7],projected_balance_cents=row[7]-payload['cents'],
                    exceeds_limit=row[7]-payload['cents'] < -row[1],limit_cents=row[1],
                    financial_change=payload['realize'],state=2 if payload['realize'] else 1)

    def preview(self,data,*,card_snapshot=None):
        payload=self.normalize(data)
        with self.accounts.connect() as db:
            return dict(preview_only=True,**self._preview(db,payload,card_snapshot=card_snapshot))

    @contextmanager
    def write_scope(self):
        context=self.accounts._context;old=getattr(context,'card_purchase_write',False)
        context.card_purchase_write=True
        try: yield
        finally: context.card_purchase_write=old

    def create(self,data):
        payload=self.normalize(data)
        key=self.key(data.get('command_key'))
        if data.get('confirm_plan') is not True:
            raise FinanceValidationError('Confirme a prévia da compra e suas parcelas.')
        if payload['realize'] and data.get('confirm_realization') is not True:
            raise FinanceValidationError('Confirme explicitamente que a compra aconteceu.')
        digest=self.digest(payload)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT payload_hash,purchase_id FROM card_purchase_commands WHERE command_key=?',(key,)).fetchone()
            if old:
                if old[0]!=digest: raise FinanceValidationError('Confirmação já usada para outra compra.')
                return dict(purchase_id=old[1],replayed=True)
            quote=self._preview(db,payload)
            if data.get('expected_signature')!=quote['signature']:
                raise FinanceValidationError('Cartão ou prévia mudou. Confira novamente antes de salvar.')
            if payload['realize'] and quote['exceeds_limit'] and data.get('confirm_limit_exceeded') is not True:
                raise FinanceValidationError('Confirme o valor realizado que excede o limite do cartão.')
            links=CardClassifications.validate(db,payload)
            mid=None
            if payload['realize']:
                with self.write_scope():
                    mid=db.execute('INSERT INTO movements(account_id,description,day,cents,category_id,contact_id,payment_method_id) VALUES(?,?,?,?,?,?,?)',
                        (quote['account_id'],payload['description'],payload['purchased'],-payload['cents'],payload['category_id'],links['contact_id'],links['payment_method_id'])).lastrowid
            with self.write_scope():
                eid=db.execute('''INSERT INTO lifecycle_entries(state,kind,account_id,description,cents,category_id,
                    expected_day,realized_day,movement_id,contact_id,payment_method_id,reason) VALUES(?,'expense',?,?,?,?,?,?,?,?,?,?)''',
                    (quote['state'],quote['account_id'],payload['description'],payload['cents'],payload['category_id'],
                     payload['purchased'],payload['purchased'] if mid else None,mid,links['contact_id'],links['payment_method_id'],'Compra de cartão confirmada.' if mid else 'Compra de cartão prevista.')).lastrowid
            pid=db.execute('INSERT INTO card_purchases(card_id,entry_id,installments) VALUES(?,?,?)',
                           (payload['card_id'],eid,payload['installments'])).lastrowid
            if payload.get('first_installment',1)>1 or payload.get('invoice_month'):
                db.execute('INSERT INTO card_purchase_terms VALUES(?,?,?,?,?)',(pid,payload.get('first_installment',1),payload.get('installment_total',payload['installments']),payload.get('original_cents',payload['cents']),payload.get('invoice_month')))
            for row in quote['allocations']:
                db.execute('INSERT INTO card_installments(purchase_id,number,cents,closing,due) VALUES(?,?,?,?,?)',
                           (pid,row['number'],row['cents'],row['closing'],row['due']))
            from card_members import CardMembers
            if CardMembers.enabled(db):CardMembers.attach(db,pid,quote['member_id'])
            db.execute('INSERT INTO card_purchase_commands VALUES(?,?,?)',(key,digest,pid))
            return dict(purchase_id=pid,replayed=False)

    @staticmethod
    def key(value):
        if not isinstance(value,str) or not 1<=len(value)<=160 or value!=value.strip():
            raise FinanceValidationError('Chave de confirmação inválida.')
        return value

    def result(self,key):
        with self.accounts.connect() as db:
            row=db.execute('SELECT purchase_id FROM card_purchase_commands WHERE command_key=?',(self.key(key),)).fetchone()
        return self.get(row[0]) if row else None

    def get(self,purchase_id):
        if type(purchase_id) is not int or not 1<=purchase_id<=2**63-1:raise FinanceValidationError('Compra inválida.')
        with self.accounts.connect() as db:
            own=not db.in_transaction
            if own:db.execute('BEGIN')
            try:
                row=db.execute('SELECT card_id,entry_id,installments FROM card_purchases WHERE id=?',(purchase_id,)).fetchone()
                if not row:raise FinanceValidationError('Compra não encontrada.')
                entry=self.accounts.entry_lifecycle._get(db,row[1])
                original=[dict(number=n,cents=c,closing=close,due=due) for n,c,close,due in db.execute(
                    'SELECT number,cents,closing,due FROM card_installments WHERE purchase_id=? ORDER BY number',(purchase_id,))]
                count=db.execute('SELECT '+CardSchedule.count_sql(db)+' FROM card_purchases p WHERE p.id=?',(purchase_id,)).fetchone()[0]
                allocations=[dict(number=n,cents=c,closing=close,due=due) for n,c,close,due in db.execute(
                    'SELECT number,cents,closing,due FROM '+CardSchedule.sql(db)+' WHERE purchase_id=? ORDER BY number',(purchase_id,))]
                from card_terms import CardTerms
                terms=CardTerms.get(db,purchase_id)
                for a in allocations:a['display_number']=a['number']+terms.get('first_installment',1)-1
                member_info={}
                from card_members import CardMembers
                if CardMembers.enabled(db):
                    member=db.execute('SELECT m.id,m.name,m.kind FROM card_purchase_members pm JOIN card_members m ON m.id=pm.member_id WHERE pm.purchase_id=?',(purchase_id,)).fetchone()
                    if member:member_info=dict(member_id=member[0],member_name=member[1],member_kind=member[2])
                recurring={}
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='card_recurring_purchases'").fetchone():
                    r=db.execute('SELECT x.series_id,x.number,s.count FROM card_recurring_purchases x JOIN card_recurring_series s ON s.id=x.series_id WHERE purchase_id=?',(purchase_id,)).fetchone()
                    if r:recurring=dict(recurrence_id=r[0],occurrence_number=r[1],occurrence_total=r[2])
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='card_fixed_instances'").fetchone():
                    r=db.execute('SELECT series_id,number FROM card_fixed_instances WHERE purchase_id=?',(purchase_id,)).fetchone()
                    if r:recurring=dict(fixed_series_id=r[0],occurrence_number=r[1],occurrence_total=None)
                imported={}
                if count==1 and terms.get('installment_total',1)==1:
                    from card_import_parts import CardImportParts
                    part=CardImportParts.labels(db,[purchase_id]).get(purchase_id)
                    if part:imported['imported_part']=dict(number=part[0],total=part[1])
                return dict(id=purchase_id,card_id=row[0],entry=entry,installments=terms.get('installment_total',count),
                    remaining_installments=count,first_installment=terms.get('first_installment',1),
                    original_cents=terms.get('original_cents',entry['cents']),allocations=allocations,
                    original_allocations=original,**member_info,**recurring,**imported)
            finally:
                if own:db.rollback()
