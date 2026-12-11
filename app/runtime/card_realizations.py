from finance_validation import FinanceValidationError
from card_schedule import CardSchedule
"""Realização explícita da compra prevista, preservando identidade e plano original."""
from contextlib import contextmanager
from card_purchases import CardPurchases
from card_calendar import BillingRules
from card_allocations import PurchaseProjection
from audit_trail import AuditTrail


class CardRealizations:
    def __init__(self,accounts):
        self.accounts=accounts
        self.purchases=CardPurchases(accounts)

    @staticmethod
    def install(db):
        CardPurchases.install(db)
        db.execute('''CREATE TABLE IF NOT EXISTS card_realizations(
            purchase_id INTEGER PRIMARY KEY REFERENCES card_purchases(id),
            command_key TEXT NOT NULL UNIQUE,payload_hash TEXT NOT NULL,
            movement_id INTEGER NOT NULL UNIQUE REFERENCES movements(id),day TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_realized_installments(
            purchase_id INTEGER NOT NULL REFERENCES card_purchases(id),
            number INTEGER NOT NULL CHECK(number>0),cents INTEGER NOT NULL CHECK(cents>0),
            closing TEXT NOT NULL,due TEXT NOT NULL,PRIMARY KEY(purchase_id,number))''')
        db.execute('CREATE INDEX IF NOT EXISTS card_realized_due ON card_realized_installments(due,purchase_id)')
        for table in ('card_realizations','card_realized_installments'):
            for event in ('UPDATE','DELETE'):
                db.execute('CREATE TRIGGER IF NOT EXISTS '+table+'_immutable_'+event.lower()+
                           ' BEFORE '+event+' ON '+table+" BEGIN SELECT RAISE(ABORT,'Realização do cartão preserva histórico.'); END")
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_realized_insert_guard BEFORE INSERT ON card_realized_installments
            WHEN EXISTS(SELECT 1 FROM card_realizations WHERE purchase_id=NEW.purchase_id)
              OR NEW.number>(SELECT installments FROM card_purchases WHERE id=NEW.purchase_id)
            BEGIN SELECT RAISE(ABORT,'Cronograma realizado já confirmado ou parcela inválida.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_realization_complete BEFORE INSERT ON card_realizations
            WHEN (SELECT count(*) FROM card_realized_installments WHERE purchase_id=NEW.purchase_id)
                 != (SELECT installments FROM card_purchases WHERE id=NEW.purchase_id)
              OR (SELECT COALESCE(sum(cents),0) FROM card_realized_installments WHERE purchase_id=NEW.purchase_id)
                 != (SELECT e.cents FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id WHERE p.id=NEW.purchase_id)
              OR NOT EXISTS(SELECT 1 FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
                    WHERE p.id=NEW.purchase_id AND e.movement_id=NEW.movement_id AND e.realized_day=NEW.day AND e.state=2 AND e.deleted=0)
            BEGIN SELECT RAISE(ABORT,'Realização exige identidade, movimento e cronograma completos.'); END''')
        fields=('kind','account_id','destination_id','description','cents','category_id','contact_id','payment_method_id',
                'expected_day','realized_day','movement_id','transfer_id','deleted')
        unchanged=' AND '.join('OLD.'+f+' IS NEW.'+f for f in fields)
        preserved=' AND '.join('OLD.'+f+' IS NEW.'+f for f in fields if f not in ('realized_day','movement_id'))
        canceled=' AND '.join('OLD.'+f+' IS NEW.'+f for f in fields if f!='deleted')
        db.execute('DROP TRIGGER IF EXISTS card_entry_update_guard')
        db.execute('''CREATE TRIGGER card_entry_update_guard BEFORE UPDATE ON lifecycle_entries
            WHEN EXISTS(SELECT 1 FROM card_purchases WHERE entry_id=OLD.id)
            AND NOT ((OLD.realized_day IS NOT NULL AND OLD.state IN(2,3) AND NEW.state IN(2,3) AND '''+unchanged+''')
              OR (card_realize_entry()=OLD.id AND OLD.realized_day IS NULL AND OLD.state=1 AND OLD.deleted=0
                  AND NEW.state=2 AND NEW.realized_day IS NOT NULL AND NEW.movement_id IS NOT NULL
                  AND NEW.reconciled_day IS NULL AND NEW.revision=OLD.revision+1 AND '''+preserved+'''
                  AND EXISTS(SELECT 1 FROM movements m WHERE m.id=NEW.movement_id AND m.account_id=OLD.account_id
                       AND m.cents=-OLD.cents AND m.day=NEW.realized_day AND m.description=OLD.description
                       AND m.category_id IS OLD.category_id AND m.deleted=0 AND m.transfer_id IS NULL))
              OR (card_delete_entry()=OLD.id AND OLD.deleted=0 AND NEW.deleted=1
                  AND NEW.state IS OLD.state AND NEW.revision=OLD.revision+1 AND '''+canceled+''')
              OR (card_cancel_entry()=OLD.id AND OLD.realized_day IS NULL AND OLD.state=1 AND OLD.deleted=0
                  AND NEW.state=1 AND NEW.deleted=1 AND NEW.revision=OLD.revision+1 AND '''+canceled+'''))
            BEGIN SELECT RAISE(ABORT,'Use o fluxo próprio da compra para alterar previsão ou valores.'); END''')
        db.execute('UPDATE card_schema SET version=4 WHERE id=1 AND version=3')
        AuditTrail.install(db)

    def normalize(self,data):
        if not isinstance(data,dict):raise FinanceValidationError('Informe a compra prevista e a data efetiva.')
        pid=data.get('purchase_id');revision=data.get('expected_revision')
        if type(pid) is not int or not 1<=pid<=2**63-1:raise FinanceValidationError('Compra inválida.')
        if type(revision) is not int or revision<1:raise FinanceValidationError('Revisão da compra inválida.')
        try:
            day=self.accounts.valid_day(data.get('realized_day'))
        except FinanceValidationError as error:
            raise FinanceValidationError(str(error),field='realized_day',code=error.code) from None
        return dict(purchase_id=pid,expected_revision=revision,realized_day=day)

    def _preview(self,db,payload):
        names=('card_id','entry_id','installments','state','realized_day','deleted','revision','expected_day',
               'description','cents','category_id','account_id','limit','closing','due','policy','active','initial_day','balance')
        row=db.execute('''SELECT p.card_id,p.entry_id,p.installments,e.state,e.realized_day,e.deleted,e.revision,
            e.expected_day,e.description,e.cents,e.category_id,c.account_id,c.limit_cents,c.closing_day,c.due_day,
            c.closing_policy,a.active,CASE WHEN a.cents<>0 THEN a.initial_day END,
            a.cents+COALESCE((SELECT sum(cents) FROM movements WHERE account_id=a.id AND deleted=0),0)
            FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id JOIN cards c ON c.id=p.card_id
            JOIN accounts a ON a.id=c.account_id WHERE p.id=?''',(payload['purchase_id'],)).fetchone()
        if not row:raise FinanceValidationError('Compra não encontrada.')
        saved=dict(zip(names,row))
        if not saved['active']:raise FinanceValidationError('Cartão inativo.')
        if saved['deleted'] or saved['state']!=1 or saved['realized_day'] is not None:raise FinanceValidationError('Selecione uma compra prevista ainda não realizada.')
        if saved['revision']!=payload['expected_revision']:raise FinanceValidationError('Compra mudou; confira novamente.')
        if saved['initial_day'] and payload['realized_day']<saved['initial_day']:raise FinanceValidationError('Realização anterior ao saldo inicial do cartão.')
        self.accounts.check_category(db,saved['category_id'],'expense')
        plan=PurchaseProjection.prepare('realization',payload['realized_day'],saved['cents'],saved['installments'],
            BillingRules(saved['closing'],saved['due'],saved['policy']),saved['category_id'])
        allocations=[dict(number=r.number,cents=r.cents,closing=r.closing,due=r.due) for r in plan.allocations]
        original=[dict(number=n,cents=c,closing=close,due=due) for n,c,close,due in db.execute(
            'SELECT number,cents,closing,due FROM card_installments WHERE purchase_id=? ORDER BY number',(payload['purchase_id'],))]
        return dict(signature=self.purchases.digest([payload,row,allocations]),entry_id=saved['entry_id'],
            account_id=saved['account_id'],expected_day=saved['expected_day'],description=saved['description'],
            cents=saved['cents'],category_id=saved['category_id'],original_allocations=original,allocations=allocations,
            calendar_changed=original!=allocations,exceeds_limit=saved['balance']-saved['cents'] < -saved['limit'],
            projected_balance_cents=saved['balance']-saved['cents'])

    def revision_payload(self,payload):
        p=self.purchases.get(payload['purchase_id']);e=p['entry']
        if e['realized'] or e['deleted']:raise FinanceValidationError('Selecione uma compra prevista ativa.')
        return dict(purchase_id=p['id'],expected_revision=payload['expected_revision'],state='confirmed',
            description=e['description'],amount=f"{p.get('original_cents',e['cents'])//100}.{p.get('original_cents',e['cents'])%100:02d}",
            day=payload['realized_day'],invoice_month=p['allocations'][0]['due'][:7] if payload['realized_day']==e['expected_day'] else '',installments=p['installments'],first_installment=p.get('first_installment',1),category_id=e['category_id'])

    def preview(self,data):
        payload=self.normalize(data)
        with self.accounts.connect() as db:
            if CardSchedule.revised(db):
                from card_purchase_edits import CardPurchaseEdits
                return CardPurchaseEdits(self.accounts).preview(self.revision_payload(payload))
        with self.accounts.connect() as db:return dict(preview_only=True,**self._preview(db,payload))

    @contextmanager
    def entry_scope(self,eid):
        context=self.accounts._context;old=getattr(context,'card_realize_entry',0)
        context.card_realize_entry=eid
        try:yield
        finally:context.card_realize_entry=old

    def realize(self,data):
        payload=self.normalize(data);key=self.purchases.key(data.get('command_key'))
        if data.get('confirm_realization') is not True:raise FinanceValidationError('Confirme explicitamente que a compra aconteceu.')
        digest=self.purchases.digest(payload)
        with self.accounts.connect() as db:
            if CardSchedule.revised(db):
                from card_purchase_edits import CardPurchaseEdits
                edits=CardPurchaseEdits(self.accounts)
                old=edits.replay(db,key,digest)
                if old:return old
                revision=self.revision_payload(payload)
                quote=edits.preview(revision)
                if quote['calendar_changed'] and data.get('confirm_calendar_change') is not True:raise FinanceValidationError('Confirme o novo calendário.')
                return edits.save(dict(revision,command_key=key,expected_signature=data.get('expected_signature'),
                    confirmed=True,confirm_limit_exceeded=data.get('confirm_limit_exceeded')),command_payload=payload)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT payload_hash,purchase_id FROM card_realizations WHERE command_key=?',(key,)).fetchone()
            if old:
                if old[0]!=digest:raise FinanceValidationError('Confirmação já usada para outra realização.')
                return dict(purchase_id=old[1],replayed=True)
            quote=self._preview(db,payload)
            if data.get('expected_signature')!=quote['signature']:raise FinanceValidationError('Prévia mudou; confira novamente.')
            if quote['calendar_changed'] and data.get('confirm_calendar_change') is not True:raise FinanceValidationError('Confirme o novo calendário das parcelas.')
            if quote['exceeds_limit'] and data.get('confirm_limit_exceeded') is not True:raise FinanceValidationError('Confirme a realização que excede o limite do cartão.')
            with self.purchases.write_scope():
                mid=db.execute('INSERT INTO movements(account_id,description,day,cents,category_id) VALUES(?,?,?,?,?)',
                    (quote['account_id'],quote['description'],payload['realized_day'],-quote['cents'],quote['category_id'])).lastrowid
            with self.entry_scope(quote['entry_id']):
                changed=db.execute('''UPDATE lifecycle_entries SET state=2,realized_day=?,movement_id=?,revision=revision+1,
                    reason='Compra prevista realizada explicitamente.' WHERE id=? AND revision=? AND realized_day IS NULL AND deleted=0''',
                    (payload['realized_day'],mid,quote['entry_id'],payload['expected_revision'])).rowcount
                if changed!=1:raise FinanceValidationError('Compra mudou; confira novamente.')
            for row in quote['allocations']:
                db.execute('INSERT INTO card_realized_installments VALUES(?,?,?,?,?)',
                    (payload['purchase_id'],row['number'],row['cents'],row['closing'],row['due']))
            db.execute('INSERT INTO card_realizations VALUES(?,?,?,?,?)',(payload['purchase_id'],key,digest,mid,payload['realized_day']))
            return dict(purchase_id=payload['purchase_id'],replayed=False)

    def result(self,key):
        with self.accounts.connect() as db:
            if CardSchedule.revised(db):
                row=db.execute('SELECT v.purchase_id FROM card_edit_commands c JOIN card_edit_versions v ON v.id=c.edit_id WHERE c.command_key=?',(self.purchases.key(key),)).fetchone()
                if row:return self.purchases.get(row[0])
            row=db.execute('SELECT purchase_id FROM card_realizations WHERE command_key=?',(self.purchases.key(key),)).fetchone()
        return self.purchases.get(row[0]) if row else None
