"""Cancelar previsão não é estornar compra realizada nem apagar seu histórico."""

from finance_validation import FinanceValidationError
from card_refunds import CardRefunds
from card_purchases import CardPurchases
from audit_trail import AuditTrail


class CardPlanCancellations:
    def __init__(self,accounts):self.accounts=accounts;self.purchases=CardPurchases(accounts)

    @staticmethod
    def install(db):
        CardRefunds.install(db)
        db.execute('''CREATE TABLE IF NOT EXISTS card_plan_cancellations(purchase_id INTEGER PRIMARY KEY REFERENCES card_purchases(id),
            command_key TEXT NOT NULL UNIQUE,payload_hash TEXT NOT NULL,reason TEXT NOT NULL,actor TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        for event in ('UPDATE','DELETE'):
            db.execute('CREATE TRIGGER IF NOT EXISTS card_plan_cancel_'+event.lower()+' BEFORE '+event+
                " ON card_plan_cancellations BEGIN SELECT RAISE(ABORT,'Cancelamento de previsão preserva histórico.'); END")
        for table,fields in [('recurrences',('account_id',)),('recurrence_revisions',('account_id',)),
                             ('transfer_recurrences',('source_id','destination_id')),('transfer_recurrence_revisions',('source_id','destination_id'))]:
            condition=' OR '.join('account_id=NEW.'+f for f in fields)
            for event in ('INSERT','UPDATE'):
                db.execute('CREATE TRIGGER IF NOT EXISTS card_generic_'+table+'_'+event.lower()+' BEFORE '+event+' ON '+table+
                    ' WHEN EXISTS(SELECT 1 FROM cards WHERE '+condition+
                    ") BEGIN SELECT RAISE(ABORT,'Use a previsão própria da compra do cartão.'); END")
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_unrelated_entry_guard BEFORE UPDATE ON lifecycle_entries
            WHEN EXISTS(SELECT 1 FROM cards WHERE account_id=NEW.account_id OR account_id=NEW.destination_id)
              AND NOT EXISTS(SELECT 1 FROM card_purchases WHERE entry_id=OLD.id)
              AND NOT EXISTS(SELECT 1 FROM card_payments WHERE entry_id=OLD.id)
              AND NOT EXISTS(SELECT 1 FROM reversals r JOIN card_refunds f ON f.reversal_id=r.id WHERE r.entry_id=OLD.id)
              AND card_purchase_write()=0
            BEGIN SELECT RAISE(ABORT,'Use os fluxos próprios do cartão.'); END''')
        fields=('kind','account_id','destination_id','description','cents','category_id','contact_id','payment_method_id',
                'expected_day','realized_day','movement_id','transfer_id')
        same=' AND '.join('OLD.'+f+' IS NEW.'+f for f in fields)
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_payment_entry_guard BEFORE UPDATE ON lifecycle_entries
            WHEN EXISTS(SELECT 1 FROM card_payments WHERE entry_id=OLD.id)
             AND NOT(NEW.state IN(2,3) AND '''+same+''' AND (NEW.deleted IS OLD.deleted
                 OR (card_payment_transfer() IS OLD.transfer_id AND OLD.deleted=0 AND NEW.deleted=1)))
            BEGIN SELECT RAISE(ABORT,'Pagamento preserva seus dados financeiros.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_refund_entry_guard BEFORE UPDATE ON lifecycle_entries
            WHEN EXISTS(SELECT 1 FROM reversals r JOIN card_refunds f ON f.reversal_id=r.id WHERE r.entry_id=OLD.id)
             AND NOT(NEW.state IN(2,3) AND '''+same+''' AND NEW.deleted IS OLD.deleted)
            BEGIN SELECT RAISE(ABORT,'Crédito preserva seus dados financeiros.'); END''')
        db.execute('UPDATE card_schema SET version=7 WHERE id=1 AND version=6')
        AuditTrail.install(db)

    def normalize(self,data):
        if not isinstance(data,dict):raise FinanceValidationError('Informe a previsão.')
        pid=data.get('purchase_id');revision=data.get('expected_revision');reason=data.get('reason')
        if type(pid) is not int or not 1<=pid<=2**63-1 or type(revision) is not int or revision<1:raise FinanceValidationError('Compra ou revisão inválida.')
        if not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise FinanceValidationError('Informe o motivo do cancelamento.')
        return dict(purchase_id=pid,expected_revision=revision,reason=reason.strip())

    def preview(self,data):
        payload=self.normalize(data);purchase=self.purchases.get(payload['purchase_id']);entry=purchase['entry']
        if entry['realized'] or entry['deleted'] or entry['state']!=1:raise FinanceValidationError('Selecione uma compra prevista ativa.')
        if entry['revision']!=payload['expected_revision']:raise FinanceValidationError('Compra mudou; confira novamente.')
        return dict(preview_only=True,signature=self.purchases.digest([payload,purchase]),
                    allocations=purchase['allocations'])

    def cancel(self,data):
        payload=self.normalize(data);key=self.purchases.key(data.get('command_key'))
        if data.get('confirmed') is not True:raise FinanceValidationError('Confirme o cancelamento da previsão.')
        digest=self.purchases.digest(payload)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT payload_hash,purchase_id FROM card_plan_cancellations WHERE command_key=?',(key,)).fetchone()
            if old:
                if old[0]!=digest:raise FinanceValidationError('Confirmação já usada para outro cancelamento.')
                return dict(purchase_id=old[1],replayed=True)
            quote=self.preview(data)
            if data.get('expected_signature')!=quote['signature']:raise FinanceValidationError('Prévia mudou; confira novamente.')
            eid=self.purchases.get(payload['purchase_id'])['entry']['id'];context=self.accounts._context
            old_scope=getattr(context,'card_cancel_entry',0);context.card_cancel_entry=eid
            try:
                db.execute('UPDATE lifecycle_entries SET deleted=1,revision=revision+1,reason=? WHERE id=?',
                    (payload['reason'],eid))
                db.execute('INSERT INTO card_plan_cancellations(purchase_id,command_key,payload_hash,reason,actor) VALUES(?,?,?,?,audit_actor())',
                    (payload['purchase_id'],key,digest,payload['reason']))
            finally:context.card_cancel_entry=old_scope
            return dict(purchase_id=payload['purchase_id'],replayed=False)

    def result(self,key):
        with self.accounts.connect() as db:row=db.execute('SELECT purchase_id FROM card_plan_cancellations WHERE command_key=?',(self.purchases.key(key),)).fetchone()
        return self.purchases.get(row[0]) if row else None
