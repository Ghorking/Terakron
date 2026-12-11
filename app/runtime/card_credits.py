"""Compensação explícita entre faturas; não cria dinheiro nem despesa."""

from finance_validation import FinanceValidationError
from card_plans import CardPlanCancellations
from card_invoices import CardInvoices
from card_purchases import CardPurchases
from audit_trail import AuditTrail
from card_calendar import iso_day


class CardCredits:
    def __init__(self,accounts):self.accounts=accounts;self.purchases=CardPurchases(accounts)

    @staticmethod
    def install(db):
        CardPlanCancellations.install(db)
        db.execute('''CREATE TABLE IF NOT EXISTS card_credit_applications(id INTEGER PRIMARY KEY,card_id INTEGER NOT NULL REFERENCES cards(id),
            source_due TEXT,target_due TEXT,cents INTEGER NOT NULL CHECK(cents>0),command_key TEXT NOT NULL UNIQUE,
            payload_hash TEXT NOT NULL,reason TEXT NOT NULL,actor TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK(source_due IS NOT target_due))''')
        db.execute('CREATE INDEX IF NOT EXISTS card_credit_card ON card_credit_applications(card_id,id)')
        db.execute('''CREATE TABLE IF NOT EXISTS card_credit_cancellations(application_id INTEGER PRIMARY KEY REFERENCES card_credit_applications(id),
            reason TEXT NOT NULL,actor TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        for table in ('card_credit_applications','card_credit_cancellations'):
            for event in ('UPDATE','DELETE'):
                db.execute('CREATE TRIGGER IF NOT EXISTS '+table+'_immutable_'+event.lower()+' BEFORE '+event+' ON '+table+
                    " BEGIN SELECT RAISE(ABORT,'Compensações preservam histórico.'); END")
        db.execute('UPDATE card_schema SET version=8 WHERE id=1 AND version=7')
        db.execute('UPDATE card_schema SET version=9 WHERE id=1 AND version=8')
        AuditTrail.install(db)

    def normalize(self,data):
        if not isinstance(data,dict):raise FinanceValidationError('Informe a compensação.')
        cid=data.get('card_id');reason=data.get('reason')
        if type(cid) is not int or not 1<=cid<=2**63-1:raise FinanceValidationError('Cartão inválido.')
        if not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise FinanceValidationError('Informe o motivo da compensação.')
        source=data.get('source_due');target=data.get('target_due')
        if source is not None:source=iso_day(source).isoformat()
        if target is not None:target=iso_day(target).isoformat()
        if source==target:raise FinanceValidationError('Selecione faturas diferentes.')
        cents=self.accounts.parse_amount(data.get('amount'))
        if cents<=0:raise FinanceValidationError('Informe valor positivo.')
        return dict(card_id=cid,source_due=source,target_due=target,cents=cents,reason=reason.strip())

    def _preview(self,db,payload):
        report=CardInvoices.build(db,payload['card_id']);invoices={i['due']:i for i in report['invoices']}
        source=invoices.get(payload['source_due']);target=invoices.get(payload['target_due'])
        if not source or payload['cents']>max(0,-source['remaining_cents']):raise FinanceValidationError('Crédito disponível na origem insuficiente.')
        if not target or payload['cents']>max(0,target['remaining_cents']):raise FinanceValidationError('Compensação excede a dívida da fatura de destino.')
        return dict(signature=self.purchases.digest([payload,report]),source_remaining_cents=source['remaining_cents'],
            target_remaining_cents=target['remaining_cents'],financial_change=False)

    def preview(self,data):
        payload=self.normalize(data)
        with self.accounts.connect() as db:return dict(preview_only=True,**self._preview(db,payload))

    def apply(self,data):
        payload=self.normalize(data);key=self.purchases.key(data.get('command_key'));digest=self.purchases.digest(payload)
        if data.get('confirmed') is not True:raise FinanceValidationError('Confirme a compensação entre faturas.')
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT payload_hash,id FROM card_credit_applications WHERE command_key=?',(key,)).fetchone()
            if old:
                if old[0]!=digest:raise FinanceValidationError('Confirmação já usada com outros dados.')
                return dict(application_id=old[1],replayed=True)
            if data.get('expected_signature')!=self._preview(db,payload)['signature']:raise FinanceValidationError('Prévia mudou; confira novamente.')
            identity=db.execute('''INSERT INTO card_credit_applications(card_id,source_due,target_due,cents,command_key,payload_hash,reason,actor)
                VALUES(?,?,?,?,?,?,?,audit_actor())''',(payload['card_id'],payload['source_due'],payload['target_due'],payload['cents'],key,digest,payload['reason'])).lastrowid
            return dict(application_id=identity,replayed=False)

    def get(self,identity):
        if type(identity) is not int or not 1<=identity<=2**63-1:raise FinanceValidationError('Compensação inválida.')
        with self.accounts.connect() as db:
            row=db.execute('SELECT id,card_id,source_due,target_due,cents,reason FROM card_credit_applications WHERE id=?',(identity,)).fetchone()
            if not row:raise FinanceValidationError('Compensação não encontrada.')
            canceled=bool(db.execute('SELECT 1 FROM card_credit_cancellations WHERE application_id=?',(identity,)).fetchone())
        return dict(zip(('id','card_id','source_due','target_due','cents','reason'),row),canceled=canceled)

    def preview_cancel(self,identity):
        current=self.get(identity)
        if current['canceled']:raise FinanceValidationError('Compensação já cancelada.')
        with self.accounts.connect() as db:report=CardInvoices.build(db,current['card_id'])
        return dict(preview_only=True,signature=self.purchases.digest([current,report]))

    def cancel(self,data):
        if not isinstance(data,dict) or data.get('confirmed') is not True:raise FinanceValidationError('Confirme o cancelamento da compensação.')
        identity=data.get('application_id');reason=data.get('reason')
        if type(identity) is not int or not 1<=identity<=2**63-1 or not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise FinanceValidationError('Compensação ou motivo inválidos.')
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT reason FROM card_credit_cancellations WHERE application_id=?',(identity,)).fetchone()
            if old:
                if old[0]!=reason.strip():raise FinanceValidationError('Compensação já cancelada com outro motivo.')
                return dict(application_id=identity,replayed=True)
            if data.get('expected_signature')!=self.preview_cancel(identity)['signature']:raise FinanceValidationError('Prévia mudou; confira novamente.')
            db.execute('INSERT INTO card_credit_cancellations(application_id,reason,actor) VALUES(?,?,audit_actor())',(identity,reason.strip()))
            return dict(application_id=identity,replayed=False)

    def result(self,key):
        with self.accounts.connect() as db:row=db.execute('SELECT id FROM card_credit_applications WHERE command_key=?',(self.purchases.key(key),)).fetchone()
        return self.get(row[0]) if row else None
