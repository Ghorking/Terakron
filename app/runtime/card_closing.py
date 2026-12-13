"""Conferência e fechamento de fatura, com registro opcional de pagamento realizado."""

from finance_validation import FinanceValidationError
from card_calendar import iso_day
from card_purchases import CardPurchases
from audit_trail import AuditTrail
from card_payments import CardPayments


class CardClosing:
    COMPONENTS=('opening_cents','purchase_cents','credit_cents','settlement_credit_cents','planned_cents')

    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_invoice_events(
            id INTEGER PRIMARY KEY,card_id INTEGER NOT NULL REFERENCES cards(id),due TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN('closed','open')),components TEXT NOT NULL,
            reason TEXT NOT NULL,command_key TEXT NOT NULL UNIQUE,payload_hash TEXT NOT NULL,
            actor TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        db.execute('CREATE INDEX IF NOT EXISTS card_invoice_event_due ON card_invoice_events(card_id,due,id)')
        for event in ('UPDATE','DELETE'):
            db.execute('CREATE TRIGGER IF NOT EXISTS card_invoice_event_'+event.lower()+
                ' BEFORE '+event+' ON card_invoice_events'+" BEGIN SELECT RAISE(ABORT,'Fechamento preserva histórico.'); END")
        AuditTrail.install(db)

    @classmethod
    def annotate(cls,db,card_id,invoices):
        import json
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='card_invoice_events'").fetchone():return
        events={}
        dues=[row['due'] for row in invoices if row['due']]
        if dues:
            events={due:(identity,state,parts) for identity,due,state,parts in db.execute('''
                SELECT e.id,e.due,e.state,e.components FROM card_invoice_events e
                WHERE e.id IN (
                    SELECT (SELECT x.id FROM card_invoice_events x
                            WHERE x.card_id=? AND x.due=requested.value ORDER BY x.id DESC LIMIT 1)
                    FROM json_each(?) requested
                )''',(card_id,json.dumps(dues)))}
        for invoice in invoices:
            event=events.get(invoice['due']);invoice['closed']=bool(event and event[1]=='closed')
            invoice['closing_event_id']=event[0] if event else None
            invoice['requires_review']=bool(invoice['closed'] and json.loads(event[2])!=[invoice[k] for k in cls.COMPONENTS])

    def preview(self,data):
        from card_invoices import CardInvoices
        cid=data.get('card_id');due=iso_day(data.get('invoice_due')).isoformat();state=data.get('state');reason=data.get('reason')
        if type(cid) is not int or cid<1 or state not in ('closed','open'):raise FinanceValidationError('Selecione cartão, fatura e ação válidos.')
        if not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise FinanceValidationError('Informe o motivo da conferência ou reabertura.')
        with self.accounts.connect() as db:
            report=CardInvoices.for_month(db,cid,due[:7])
            invoice=next((r for r in report['invoices'] if r['due']==due),None)
            if not invoice:raise FinanceValidationError('A fatura selecionada não possui lançamentos.')
            if not report['active']:raise FinanceValidationError('Cartão inativo.')
            if state=='closed' and invoice['planned_cents']:
                raise FinanceValidationError('A fatura ainda possui compras previstas. Confirme, reagende ou exclua as previsões antes de fechar.')
            if state=='open' and not invoice.get('closed'):raise FinanceValidationError('A fatura já está aberta.')
            if state=='closed' and invoice.get('closed') and not invoice.get('requires_review'):raise FinanceValidationError('A fatura já está fechada e conferida.')
            payment = data.get('payment')
            payment_mode = data.get('payment_mode','realized' if payment is not None else 'none')
            if payment_mode not in ('none','planned','realized') or (payment_mode=='none') != (payment is None):
                raise FinanceValidationError('Escolha como registrar o pagamento.')
            payment_quote = None
            if payment is not None:
                if state != 'closed' or not isinstance(payment, dict):
                    raise FinanceValidationError('Revise os dados do pagamento no fechamento.')
                service = CardPayments(self.accounts)
                if not set(payment) <= {'source_id','day','amount'}:
                    raise FinanceValidationError('Revise os dados do pagamento no fechamento.')
                payment_data = dict(payment, card_id=cid, invoice_due=due)
                planned = payment_mode=='planned'
                payload = service.normalize(payment_data, planned=planned)
                plan_id = service.matching_plan_id(invoice,payload['source_id'],payload['day'],payload['cents'])
                if plan_id is not None:
                    payload['plan_id'] = plan_id
                payment_quote = service._preview(db, payload, planned=planned)
                if payment_mode=='realized' and payment_quote['bank_negative']:
                    raise FinanceValidationError('O pagamento deixaria a conta com saldo negativo.')
                if payment_quote['overpayment']:
                    raise FinanceValidationError('Informe um valor até o restante da fatura e da dívida do cartão.')
                payment_quote['remaining_after_cents'] = invoice['remaining_cents'] - payload['cents']
                payment_quote['payload'] = payload
            notes = {
                'none':'Nenhum pagamento será registrado.',
                'planned':'O pagamento ficará previsto no fluxo de caixa.',
                'realized':'O pagamento será registrado como transferência.',
            }
            return dict(preview_only=True,card_id=cid,invoice=invoice,state=state,payment=payment_quote,
                payment_mode=payment_mode,
                signature=CardPurchases.digest([cid,due,state,reason.strip(),invoice,payment_quote,payment_mode]),
                note=notes[payment_mode])

    def save(self,data):
        import json
        key=CardPurchases.key(data.get('command_key'))
        fields = ('card_id','invoice_due','state','reason')
        if data.get('payment') is not None:
            fields += ('payment',)
        if 'payment_mode' in data:
            fields += ('payment_mode',)
        digest=CardPurchases.digest({k:data.get(k) for k in fields})
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT id,payload_hash FROM card_invoice_events WHERE command_key=?',(key,)).fetchone()
            if old:
                if old[1]!=digest:raise FinanceValidationError('Comando reutilizado com outros dados.')
                return dict(event_id=old[0],replayed=True)
            quote=self.preview(data)
            if data.get('confirmed') is not True or data.get('expected_signature')!=quote['signature']:raise FinanceValidationError('Confira novamente a prévia da fatura.')
            if quote['payment']:
                payload = quote['payment']['payload']
                if quote['payment_mode']=='planned':
                    plan = quote['invoice'].get('payment_plan')
                    fields = ('source_id','day','cents')
                    if not plan or any(plan[field] != payload[field] for field in fields):
                        if plan:
                            retired = db.execute('''UPDATE card_payment_plans SET superseded=1
                                WHERE id=? AND payment_id IS NULL AND superseded=0
                                    AND source_id=? AND day=? AND cents=?''',
                                (plan['id'],plan['source_id'],plan['day'],plan['cents']))
                            if retired.rowcount != 1:
                                raise FinanceValidationError('A previsão mudou. Confira a fatura novamente.')
                        db.execute('''INSERT INTO card_payment_plans(card_id,invoice_due,source_id,day,cents)
                            VALUES(?,?,?,?,?)''', (payload['card_id'],payload['invoice_due'],payload['source_id'],
                                                  payload['day'],payload['cents']))
                else:
                    payment = dict(data['payment'], card_id=data['card_id'], invoice_due=data['invoice_due'],
                                   command_key=CardPurchases.digest(['closing-payment',key]),
                                   expected_signature=quote['payment']['signature'], confirmed=True)
                    if 'plan_id' in payload:
                        payment['plan_id'] = payload['plan_id']
                    CardPayments(self.accounts).pay(payment, transaction=db)
            identity=db.execute('''INSERT INTO card_invoice_events(card_id,due,state,components,reason,command_key,payload_hash,actor)
                VALUES(?,?,?,?,?,?,?,?)''',(data['card_id'],data['invoice_due'],data['state'],
                json.dumps([quote['invoice'][k] for k in self.COMPONENTS]),data['reason'].strip(),key,digest,
                getattr(self.accounts._context,'audit_actor','local'))).lastrowid
            return dict(event_id=identity,replayed=False)
