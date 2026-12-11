"""Adaptador P41: crédito efetivado com alocação de fatura explicitamente confirmada."""

from finance_validation import FinanceValidationError
from contextlib import contextmanager
from card_payments import CardPayments
from card_purchases import CardPurchases
from card_invoices import CardInvoices
from card_calendar import iso_day
from reversal_policy import ReversalPolicy
from audit_trail import AuditTrail


class CardRefunds:
    def __init__(self,accounts):self.accounts=accounts;self.purchases=CardPurchases(accounts)

    @staticmethod
    def install(db):
        CardPayments.install(db)
        db.execute('''CREATE TABLE IF NOT EXISTS card_refunds(reversal_id INTEGER PRIMARY KEY REFERENCES reversals(id),
            purchase_id INTEGER NOT NULL REFERENCES card_purchases(id),mode TEXT NOT NULL CHECK(mode IN('credit_invoice','cancel_future')))''')
        db.execute('CREATE INDEX IF NOT EXISTS card_refunds_purchase ON card_refunds(purchase_id,reversal_id)')
        db.execute('''CREATE TABLE IF NOT EXISTS card_refund_allocations(reversal_id INTEGER NOT NULL REFERENCES card_refunds(reversal_id),
            number INTEGER NOT NULL CHECK(number>=0),cents INTEGER NOT NULL CHECK(cents>0),due TEXT NOT NULL,PRIMARY KEY(reversal_id,number))''')
        db.execute('CREATE INDEX IF NOT EXISTS card_refund_due ON card_refund_allocations(due,reversal_id)')
        db.execute('''CREATE TABLE IF NOT EXISTS card_refund_commands(command_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,
            reversal_id INTEGER NOT NULL REFERENCES card_refunds(reversal_id))''')
        for table in ('card_refunds','card_refund_allocations','card_refund_commands'):
            for event in ('UPDATE','DELETE'):
                db.execute('CREATE TRIGGER IF NOT EXISTS '+table+'_immutable_'+event.lower()+' BEFORE '+event+' ON '+table+
                    " BEGIN SELECT RAISE(ABORT,'Crédito de cartão preserva histórico.'); END")
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_refund_allocation_guard BEFORE INSERT ON card_refund_allocations
            WHEN EXISTS(SELECT 1 FROM card_refund_commands WHERE reversal_id=NEW.reversal_id)
            BEGIN SELECT RAISE(ABORT,'Alocação de crédito já confirmada.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_refund_complete BEFORE INSERT ON card_refund_commands
            WHEN (SELECT COALESCE(sum(cents),0) FROM card_refund_allocations WHERE reversal_id=NEW.reversal_id)
                 != (SELECT cents FROM reversals WHERE id=NEW.reversal_id)
            BEGIN SELECT RAISE(ABORT,'Alocação deve preservar o total do estorno.'); END''')
        # Pagamentos mantêm sua exceção estrita; crédito só pode ser retirado pelo
        # cancelamento P41 já registrado e pelo escopo privado de seu movimento.
        fields=('account_id','description','day','cents','category_id','transfer_id','payment_method_id','contact_id')
        same=' AND '.join('OLD.'+f+' IS NEW.'+f for f in fields)
        db.execute('DROP TRIGGER IF EXISTS card_movement_guard_update')
        db.execute('''CREATE TRIGGER card_movement_guard_update BEFORE UPDATE ON movements
            WHEN EXISTS(SELECT 1 FROM cards WHERE account_id=OLD.account_id OR account_id=NEW.account_id)
              AND NOT(OLD.deleted=0 AND NEW.deleted=1 AND '''+same+''' AND (
                  (card_delete_movement()=OLD.id AND EXISTS(SELECT 1 FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id WHERE e.movement_id=OLD.id))
                  OR card_payment_transfer() IS OLD.transfer_id OR (card_refund_movement()=OLD.id
                    AND EXISTS(SELECT 1 FROM reversals r JOIN reversal_cancellations x ON x.reversal_id=r.id WHERE r.movement_id=OLD.id))))
            BEGIN SELECT RAISE(ABORT,'Use os fluxos próprios do cartão.'); END''')
        db.execute('UPDATE card_schema SET version=6 WHERE id=1 AND version=5')
        AuditTrail.install(db)

    def normalize(self,data):
        if not isinstance(data,dict):raise FinanceValidationError('Informe o crédito da compra.')
        pid=data.get('purchase_id');mode=data.get('mode')
        if type(pid) is not int or not 1<=pid<=2**63-1:raise FinanceValidationError('Compra inválida.')
        if mode not in ('credit_invoice','cancel_future'):raise FinanceValidationError('Escolha explicitamente crédito em fatura ou cancelamento de parcelas futuras.')
        cents=self.accounts.parse_amount(data.get('amount'))
        if cents<=0:raise FinanceValidationError('Informe crédito positivo.')
        day=self.accounts.valid_day(data.get('day'));reason=data.get('reason','')
        if not isinstance(reason,str) or len(reason.strip())>200:raise FinanceValidationError('Motivo inválido.')
        if mode=='credit_invoice':
            allocations=[dict(number=0,cents=cents,due=iso_day(data.get('invoice_due')).isoformat())]
        else:
            items=data.get('allocations')
            if not isinstance(items,list) or not 1<=len(items)<=1200:raise FinanceValidationError('Selecione as parcelas futuras do crédito.')
            allocations=[];seen=set()
            for item in items:
                if not isinstance(item,dict):raise FinanceValidationError('Alocação inválida.')
                number=item.get('number');value=item.get('cents')
                if type(number) is not int or not 1<=number<=1200 or number in seen or type(value) is not int or value<=0:
                    raise FinanceValidationError('Parcela ou valor inválido/repetido.')
                seen.add(number);allocations.append(dict(number=number,cents=value))
            allocations.sort(key=lambda r:r['number'])
            if sum(r['cents'] for r in allocations)!=cents:raise FinanceValidationError('Alocações devem somar o crédito informado.')
        return dict(purchase_id=pid,mode=mode,cents=cents,day=day,reason=reason.strip(),allocations=allocations)

    def _preview(self,db,payload):
        purchase=self.purchases.get(payload['purchase_id']);entry=purchase['entry']
        if not entry['realized'] or entry['deleted']:raise FinanceValidationError('Selecione uma compra realizada ativa.')
        reference='m:'+str(entry['movement_id']);base=self.accounts.reversals._preview(db,reference)
        ReversalPolicy.plan(base['original'],base['used_cents'],dict(cents=payload['cents'],day=payload['day'],
            signature=base['signature'],confirmed=True,reason=payload['reason']))
        allocations=[dict(r) for r in payload['allocations']]
        if payload['mode']=='cancel_future':
            schedule={r['number']:r for r in purchase['allocations']}
            used=dict(db.execute('''SELECT a.number,sum(a.cents) FROM card_refund_allocations a
                JOIN card_refunds f ON f.reversal_id=a.reversal_id WHERE f.purchase_id=? AND f.mode='cancel_future'
                AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=f.reversal_id) GROUP BY a.number''',(purchase['id'],)))
            for item in allocations:
                original=schedule.get(item['number'])
                if not original or original['due']<payload['day'] or item['cents']>original['cents']-used.get(item['number'],0):
                    raise FinanceValidationError('Crédito excede parcela futura disponível.')
                item['due']=original['due']
        card=CardInvoices.build(db,purchase['card_id'])
        if not card['active']:raise FinanceValidationError('Cartão inativo.')
        return dict(signature=self.purchases.digest([payload,purchase,base,allocations,card]),reference=reference,
            reversal_signature=base['signature'],allocations=allocations,remaining_cents=base['remaining_cents'],
            projected_card_balance_cents=card['balance_cents']+payload['cents'],keeps_original_installments=True)

    def preview(self,data):
        payload=self.normalize(data)
        with self.accounts.connect() as db:return dict(preview_only=True,**self._preview(db,payload))

    @contextmanager
    def scope(self,mid=0):
        context=self.accounts._context;old=getattr(context,'card_refund_movement',0);context.card_refund_movement=mid
        try:
            with self.purchases.write_scope():yield
        finally:context.card_refund_movement=old

    def save(self,data):
        payload=self.normalize(data);key=self.purchases.key(data.get('command_key'))
        if data.get('confirmed') is not True:raise FinanceValidationError('Confirme o crédito efetivado e sua alocação.')
        digest=self.purchases.digest(dict(operation='create',**payload))
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT payload_hash,reversal_id FROM card_refund_commands WHERE command_key=?',(key,)).fetchone()
            if old:
                if old[0]!=digest:raise FinanceValidationError('Confirmação já usada para outro crédito.')
                return dict(reversal_id=old[1],replayed=True)
            quote=self._preview(db,payload)
            if data.get('expected_signature')!=quote['signature']:raise FinanceValidationError('Prévia mudou; confira novamente.')
            with self.scope():
                saved=self.accounts.reversals.save(dict(reference=quote['reference'],amount=f"{payload['cents']//100}.{payload['cents']%100:02d}",
                    day=payload['day'],reason=payload['reason'],signature=quote['reversal_signature'],confirmed=True,
                    request_key='card_refund_'+self.purchases.digest(key)))
            rid=saved['id'];db.execute('INSERT INTO card_refunds VALUES(?,?,?)',(rid,payload['purchase_id'],payload['mode']))
            for row in quote['allocations']:db.execute('INSERT INTO card_refund_allocations VALUES(?,?,?,?)',(rid,row['number'],row['cents'],row['due']))
            db.execute('INSERT INTO card_refund_commands VALUES(?,?,?)',(key,digest,rid))
            return dict(reversal_id=rid,replayed=False)

    def get(self,rid):
        if type(rid) is not int or not 1<=rid<=2**63-1:raise FinanceValidationError('Crédito inválido.')
        with self.accounts.connect() as db:
            row=db.execute('SELECT purchase_id,mode FROM card_refunds WHERE reversal_id=?',(rid,)).fetchone()
            if not row:raise FinanceValidationError('Crédito de cartão não encontrado.')
            allocations=[dict(number=n,cents=c,due=d) for n,c,d in db.execute('SELECT number,cents,due FROM card_refund_allocations WHERE reversal_id=? ORDER BY number',(rid,))]
            return dict(purchase_id=row[0],mode=row[1],allocations=allocations,reversal=self.accounts.reversals.get(db,rid))

    def result(self,key):
        with self.accounts.connect() as db:row=db.execute('SELECT reversal_id FROM card_refund_commands WHERE command_key=?',(self.purchases.key(key),)).fetchone()
        return self.get(row[0]) if row else None

    def _cancel_preview(self,db,rid):
        current=self.get(rid)
        if current['reversal']['canceled']:raise FinanceValidationError('Crédito já cancelado.')
        purchase=self.purchases.get(current['purchase_id']);card=CardInvoices.build(db,purchase['card_id'])
        return dict(signature=self.purchases.digest([current,card]),current=current,
            exceeds_limit=card['balance_cents']-current['reversal']['cents'] < -card['limit_cents'])

    def preview_cancel(self,rid):
        with self.accounts.connect() as db:return dict(preview_only=True,**self._cancel_preview(db,rid))

    def cancel(self,data):
        if not isinstance(data,dict) or data.get('confirmed') is not True:raise FinanceValidationError('Confirme o cancelamento do crédito.')
        rid=data.get('reversal_id');key=self.purchases.key(data.get('command_key'));reason=data.get('reason')
        if type(rid) is not int or not 1<=rid<=2**63-1 or not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise FinanceValidationError('Crédito ou motivo inválidos.')
        digest=self.purchases.digest(dict(operation='cancel',reversal_id=rid,reason=reason.strip()))
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT payload_hash,reversal_id FROM card_refund_commands WHERE command_key=?',(key,)).fetchone()
            if old:
                if old!=(digest,rid):raise FinanceValidationError('Confirmação já usada para outro cancelamento.')
                return dict(reversal_id=rid,replayed=True)
            quote=self._cancel_preview(db,rid)
            if data.get('expected_signature')!=quote['signature']:raise FinanceValidationError('Prévia mudou; confira novamente.')
            if quote['exceeds_limit'] and data.get('confirm_limit_exceeded') is not True:raise FinanceValidationError('Confirme cancelamento que excede limite do cartão.')
            with self.scope(quote['current']['reversal']['movement_id']):
                self.accounts.reversals.cancel(dict(reversal_id=rid,confirmed=True,reason=reason.strip(),request_key='card_cancel_'+self.purchases.digest(key)))
            db.execute('INSERT INTO card_refund_commands VALUES(?,?,?)',(key,digest,rid))
            return dict(reversal_id=rid,replayed=False)
