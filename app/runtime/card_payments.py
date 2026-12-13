"""Pagamento explícito por transferência; cancelamento preserva a identidade original."""
from finance_validation import FinanceValidationError
from account_dates import initial_date_error, today_in_sao_paulo
from contextlib import contextmanager, nullcontext
from datetime import date
from card_realizations import CardRealizations
from card_purchases import CardPurchases
from card_invoices import CardInvoices
from card_calendar import iso_day
from audit_trail import AuditTrail


class CardPayments:
    @staticmethod
    def matching_plan_id(invoice, source_id, day, cents):
        plan = invoice.get('payment_plan')
        if plan and (cents >= invoice['remaining_cents']
                     or (source_id,day,cents) == (plan['source_id'],plan['day'],plan['cents'])):
            return plan['id']
        return None

    def __init__(self,accounts):
        self.accounts=accounts;self.purchases=CardPurchases(accounts)

    @staticmethod
    def install(db):
        CardRealizations.install(db)
        db.execute('''CREATE TABLE IF NOT EXISTS card_payments(id INTEGER PRIMARY KEY,
            card_id INTEGER NOT NULL REFERENCES cards(id),entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
            transfer_id INTEGER NOT NULL UNIQUE REFERENCES transfers(id),invoice_due TEXT,cents INTEGER NOT NULL CHECK(cents>0),day TEXT NOT NULL)''')
        db.execute('CREATE INDEX IF NOT EXISTS card_payments_invoice ON card_payments(card_id,invoice_due)')
        db.execute('''CREATE TABLE IF NOT EXISTS card_payment_commands(command_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,
            payment_id INTEGER NOT NULL REFERENCES card_payments(id))''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_payment_cancellations(payment_id INTEGER PRIMARY KEY REFERENCES card_payments(id),
            reason TEXT NOT NULL,actor TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_payment_plans(
            id INTEGER PRIMARY KEY, card_id INTEGER NOT NULL REFERENCES cards(id),
            invoice_due TEXT NOT NULL, source_id INTEGER NOT NULL REFERENCES accounts(id),
            day TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents>0),
            payment_id INTEGER UNIQUE REFERENCES card_payments(id))''')
        if 'superseded' not in {row[1] for row in db.execute('PRAGMA table_info(card_payment_plans)')}:
            db.execute('ALTER TABLE card_payment_plans ADD COLUMN superseded INTEGER NOT NULL DEFAULT 0 CHECK(superseded IN (0,1))')
            for index in ('card_payment_active_plan','card_payment_plan_day'):
                db.execute('DROP INDEX IF EXISTS '+index)
            for trigger in ('card_payment_plan_preserve','audit_card_payment_plans_update'):
                db.execute('DROP TRIGGER IF EXISTS '+trigger)
        db.execute('''CREATE UNIQUE INDEX IF NOT EXISTS card_payment_active_plan
            ON card_payment_plans(card_id,invoice_due) WHERE payment_id IS NULL AND superseded=0''')
        db.execute('''CREATE INDEX IF NOT EXISTS card_payment_plan_day
            ON card_payment_plans(card_id,day) WHERE payment_id IS NULL AND superseded=0''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_payment_plan_preserve
            BEFORE UPDATE ON card_payment_plans WHEN OLD.payment_id IS NOT NULL OR OLD.superseded=1
                OR NEW.id != OLD.id OR NEW.card_id != OLD.card_id OR NEW.invoice_due != OLD.invoice_due
                OR NEW.source_id != OLD.source_id OR NEW.day != OLD.day OR NEW.cents != OLD.cents
                OR NOT ((NEW.superseded=1 AND NEW.payment_id IS NULL)
                    OR (NEW.superseded=0 AND EXISTS(SELECT 1 FROM card_payments p WHERE p.id=NEW.payment_id
                        AND p.card_id=OLD.card_id AND p.invoice_due=OLD.invoice_due)))
            BEGIN SELECT RAISE(ABORT,'O vínculo do pagamento previsto preserva o histórico.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_payment_plan_preserve_delete
            BEFORE DELETE ON card_payment_plans
            BEGIN SELECT RAISE(ABORT,'O pagamento previsto preserva o histórico.'); END''')
        for table in ('card_payments','card_payment_commands','card_payment_cancellations'):
            for event in ('UPDATE','DELETE'):
                db.execute('CREATE TRIGGER IF NOT EXISTS '+table+'_immutable_'+event.lower()+' BEFORE '+event+' ON '+table+
                           " BEGIN SELECT RAISE(ABORT,'Pagamento de cartão preserva histórico.'); END")
        db.execute('DROP TRIGGER IF EXISTS card_transfer_guard_insert')
        db.execute('''CREATE TRIGGER card_transfer_guard_insert BEFORE INSERT ON transfers
            WHEN EXISTS(SELECT 1 FROM cards WHERE account_id=NEW.source_id OR account_id=NEW.destination_id)
             AND NOT(card_payment_card()=NEW.destination_id AND NEW.deleted=0
                 AND NOT EXISTS(SELECT 1 FROM cards WHERE account_id=NEW.source_id))
            BEGIN SELECT RAISE(ABORT,'Use o pagamento próprio do cartão.'); END''')
        transfer_fields=('source_id','destination_id','cents','day','description','payment_method_id')
        same=' AND '.join('OLD.'+f+' IS NEW.'+f for f in transfer_fields)
        db.execute('DROP TRIGGER IF EXISTS card_transfer_guard_update')
        db.execute('''CREATE TRIGGER card_transfer_guard_update BEFORE UPDATE ON transfers
            WHEN EXISTS(SELECT 1 FROM cards WHERE account_id=OLD.source_id OR account_id=OLD.destination_id
                      OR account_id=NEW.source_id OR account_id=NEW.destination_id)
              AND NOT(card_payment_transfer()=OLD.id AND OLD.deleted=0 AND NEW.deleted=1 AND '''+same+''')
            BEGIN SELECT RAISE(ABORT,'Use o cancelamento próprio do pagamento.'); END''')
        movement_fields=('account_id','description','day','cents','category_id','transfer_id','payment_method_id','contact_id')
        same=' AND '.join('OLD.'+f+' IS NEW.'+f for f in movement_fields)
        db.execute('DROP TRIGGER IF EXISTS card_movement_guard_update')
        db.execute('''CREATE TRIGGER card_movement_guard_update BEFORE UPDATE ON movements
            WHEN EXISTS(SELECT 1 FROM cards WHERE account_id=OLD.account_id OR account_id=NEW.account_id)
             AND NOT(card_payment_transfer() IS OLD.transfer_id AND OLD.deleted=0 AND NEW.deleted=1 AND '''+same+''')
            BEGIN SELECT RAISE(ABORT,'Use os fluxos próprios do cartão.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_payment_bank_leg_guard BEFORE UPDATE ON movements
            WHEN EXISTS(SELECT 1 FROM card_payments WHERE transfer_id=OLD.transfer_id)
             AND NOT(card_payment_transfer() IS OLD.transfer_id AND OLD.deleted=0 AND NEW.deleted=1 AND '''+same+''')
            BEGIN SELECT RAISE(ABORT,'Pagamento preserva as duas pontas.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_payment_leg_delete_guard BEFORE DELETE ON movements
            WHEN EXISTS(SELECT 1 FROM card_payments WHERE transfer_id=OLD.transfer_id)
            BEGIN SELECT RAISE(ABORT,'Pagamento preserva histórico.'); END''')
        db.execute('UPDATE card_schema SET version=5 WHERE id=1 AND version=4')
        from card_payment_imports import CardPaymentImports
        CardPaymentImports.install(db)
        AuditTrail.install(db)

    @contextmanager
    def scope(self,card_account=0,transfer_id=0):
        context=self.accounts._context
        old=(getattr(context,'card_payment_card',0),getattr(context,'card_payment_transfer',0))
        context.card_payment_card,context.card_payment_transfer=card_account,transfer_id
        try:
            with self.purchases.write_scope():yield
        finally:context.card_payment_card,context.card_payment_transfer=old

    def normalize(self,data,*,planned=False):
        if not isinstance(data,dict):raise FinanceValidationError('Informe cartão, conta, valor e data do pagamento.')
        cid=data.get('card_id');source=data.get('source_id')
        if type(cid) is not int or not 1<=cid<=2**63-1:
            raise FinanceValidationError('Selecione um cartão válido.',field='card_id')
        if type(source) is not int or not 1<=source<=2**63-1:
            raise FinanceValidationError('Selecione a conta bancária do pagamento.',field='source_id')
        cents=self.accounts.parse_amount(data.get('amount'))
        if cents<=0:raise FinanceValidationError('Informe valor positivo.', field='amount')
        due=data.get('invoice_due');due=iso_day(due).isoformat() if due not in (None,'') else None
        day = iso_day(data.get('day')).isoformat() if planned else self.accounts.valid_day(data.get('day'))
        payload = dict(card_id=cid,source_id=source,cents=cents,day=day,invoice_due=due)
        if 'plan_id' in data:
            identity = data['plan_id']
            if type(identity) is not int or not 1<=identity<=2**63-1:
                raise FinanceValidationError('Pagamento previsto inválido.')
            payload['plan_id'] = identity
        return payload

    @classmethod
    def forecast_parts(cls, db, card_id, start, end, default_source):
        """Yield the debit date, account, amount, scheduled flag, and source invoice due date."""
        opening = db.execute('SELECT initial_day FROM accounts WHERE id=?',
                             (default_source,)).fetchone() if default_source is not None else None
        default_opening_day = opening[0] if opening else None
        invoices = {r['due']:r for r in CardInvoices.build(db,card_id,start,end)['invoices']}
        outside = db.execute('''SELECT invoice_due FROM card_payment_plans WHERE card_id=?
            AND payment_id IS NULL AND superseded=0 AND day>=? AND day<? AND (invoice_due<? OR invoice_due>=?)''',
            (card_id,start,end,start,end)).fetchall()
        by_month={}
        for (due,) in outside:
            month=due[:7]
            if month not in by_month:
                report=CardInvoices.for_month(db,card_id,month)
                by_month[month]={row['due']:row for row in report['invoices']}
            match=by_month[month].get(due)
            if match:
                invoices[due] = match
        today = today_in_sao_paulo().isoformat()
        for due, invoice in invoices.items():
            plan = invoice.get('payment_plan')
            remaining = max(0,invoice['remaining_cents'])
            scheduled = min(remaining,plan['cents']) if plan else 0
            if scheduled and start<=plan['day']<end:
                yield plan['day'],plan['source_id'],scheduled,True,due
            # Unconfirmed purchases can still be reviewed in the card. A past,
            # settled invoice cannot project a second debit from those purchases.
            settled_past = due and due < today and invoice['payment_status'] in ('paid', 'settled_by_credit')
            pending_purchases = 0 if settled_past else invoice['planned_cents']
            residual = max(0,invoice['remaining_cents']+pending_purchases-scheduled)
            if default_opening_day and residual and start<=due<end and default_opening_day<=due:
                yield due,default_source,residual,False,due

    @staticmethod
    def bank_state(db,source,day,cents):
        row=db.execute('SELECT cents,initial_day,active,name FROM accounts WHERE id=?',(source,)).fetchone()
        if not row or not row[2]:
            raise FinanceValidationError('Selecione uma conta bancária ativa para o pagamento.',field='source_id')
        if not row[1]:
            raise FinanceValidationError(f'Defina a data de abertura da conta {row[3]} antes de pagar.',
                                         field='source_id')
        if day<row[1]:
            raise initial_date_error(row[3],day,row[1],'do pagamento')
        history=db.execute('''SELECT NULL,COALESCE(sum(cents),0) FROM movements
            WHERE account_id=? AND deleted=0 AND day<=?
            UNION ALL SELECT day,sum(cents) FROM movements
            WHERE account_id=? AND deleted=0 AND day>? GROUP BY day ORDER BY 1''',(source,day,source,day))
        _,prior=history.fetchone()
        checkpoints=history.fetchall()
        balance=row[0]+prior
        warning=dict(day=day,cents=balance-cents) if balance-cents<0 else None
        for at,value in checkpoints:
            balance+=value
            if warning is None and balance-cents<0:warning=dict(day=at,cents=balance-cents)
        return dict(signature=[row[:3],prior,checkpoints],negative=warning)

    def _preview(self,db,payload,*,planned=False):
        due=payload['invoice_due']
        card=(CardInvoices.for_month(db,payload['card_id'],due[:7]) if due else CardInvoices.build(db,payload['card_id']))
        if not card['active']:raise FinanceValidationError('Cartão inativo.')
        if db.execute('SELECT 1 FROM cards WHERE account_id=?',(payload['source_id'],)).fetchone():
            raise FinanceValidationError('Escolha uma conta bancária, não outro cartão.',field='source_id')
        invoice=next((r for r in card['invoices'] if r['due']==payload['invoice_due']),None)
        if not invoice or invoice['total_cents']<=0:raise FinanceValidationError('Selecione uma fatura ou saldo anterior existente.')
        if 'plan_id' in payload:
            plan = invoice.get('payment_plan')
            if not plan or payload['plan_id'] != plan['id']:
                raise FinanceValidationError('O pagamento previsto já foi confirmado ou mudou. Atualize a fatura.')
        bank=self.bank_state(db,payload['source_id'],payload['day'],payload['cents'])
        # Reutilizar validação de identidade, datas e contas das transferências comuns.
        self.accounts.transfers.validate(db,dict(source_id=payload['source_id'],destination_id=card['account_id'],
            day=payload['day'],amount=f"{payload['cents']//100}.{payload['cents']%100:02d}",
            description='Pagamento de cartão'), allow_future=planned)
        return dict(signature=self.purchases.digest([payload,card,bank]),account_id=card['account_id'],invoice=invoice,
            bank_negative=bank['negative'],overpayment=payload['cents']>max(0,invoice['remaining_cents']) or payload['cents']>card['debt_cents'],
            projected_card_balance_cents=card['balance_cents']+payload['cents'],
            projected_invoice_remaining_cents=invoice['remaining_cents']-payload['cents'])

    def preview(self,data):
        payload=self.normalize(data)
        with self.accounts.connect() as db:return dict(preview_only=True,**self._preview(db,payload))

    def pay(self,data,*,transaction=None):
        payload=self.normalize(data);key=self.purchases.key(data.get('command_key'))
        if data.get('confirmed') is not True:raise FinanceValidationError('Confirme explicitamente o pagamento realizado.')
        digest=self.purchases.digest(payload)
        with self.accounts.write_lock,(self.accounts.mutation() if transaction is None else nullcontext(transaction)) as db:
            previous=db.execute('SELECT payload_hash,payment_id FROM card_payment_commands WHERE command_key=?',(key,)).fetchone()
            if previous:
                if previous[0]!=digest:raise FinanceValidationError('Confirmação já usada para outro pagamento.')
                return dict(payment_id=previous[1],replayed=True)
            quote=self._preview(db,payload)
            if data.get('expected_signature')!=quote['signature']:raise FinanceValidationError('Prévia mudou; confira novamente.')
            if quote['bank_negative'] and data.get('confirm_bank_negative') is not True:raise FinanceValidationError('Confirme o saldo bancário negativo do pagamento.')
            if quote['overpayment'] and data.get('confirm_overpayment') is not True:raise FinanceValidationError('Confirme pagamento superior ao restante da fatura ou dívida.')
            description='Pagamento de cartão'+(' · '+payload['invoice_due'] if payload['invoice_due'] else ' · saldo anterior')
            expected_day=quote['invoice']['payment_plan']['day'] if 'plan_id' in payload else payload['day']
            with self.scope(card_account=quote['account_id']):
                tid=self.accounts.transfers.save(dict(source_id=payload['source_id'],destination_id=quote['account_id'],
                    day=payload['day'],amount=f"{payload['cents']//100}.{payload['cents']%100:02d}",description=description))
                eid=db.execute('''INSERT INTO lifecycle_entries(state,kind,account_id,destination_id,description,cents,
                    expected_day,realized_day,transfer_id,reason) VALUES(2,'transfer',?,?,?,?,?,?,?,'Pagamento de cartão confirmado.')''',
                    (payload['source_id'],quote['account_id'],description,payload['cents'],expected_day,payload['day'],tid)).lastrowid
            pid=db.execute('INSERT INTO card_payments(card_id,entry_id,transfer_id,invoice_due,cents,day) VALUES(?,?,?,?,?,?)',
                (payload['card_id'],eid,tid,payload['invoice_due'],payload['cents'],payload['day'])).lastrowid
            db.execute('INSERT INTO card_payment_commands VALUES(?,?,?)',(key,digest,pid))
            plan_id = payload.get('plan_id')
            if plan_id is None and quote['projected_invoice_remaining_cents'] <= 0:
                plan = quote['invoice'].get('payment_plan')
                if plan:
                    plan_id = plan['id']
            if plan_id is not None:
                db.execute('UPDATE card_payment_plans SET payment_id=? WHERE id=? AND payment_id IS NULL AND superseded=0',
                           (pid,plan_id))
            return dict(payment_id=pid,replayed=False)

    def get(self,pid):
        if type(pid) is not int or not 1<=pid<=2**63-1:raise FinanceValidationError('Pagamento inválido.')
        with self.accounts.connect() as db:
            row=db.execute('SELECT card_id,entry_id,transfer_id,invoice_due,cents,day FROM card_payments WHERE id=?',(pid,)).fetchone()
            if not row:raise FinanceValidationError('Pagamento não encontrado.')
            canceled=bool(db.execute('SELECT 1 FROM card_payment_cancellations WHERE payment_id=?',(pid,)).fetchone())
        return dict(id=pid,card_id=row[0],entry_id=row[1],transfer_id=row[2],invoice_due=row[3],cents=row[4],day=row[5],canceled=canceled)

    def result(self,key):
        with self.accounts.connect() as db:row=db.execute('SELECT payment_id FROM card_payment_commands WHERE command_key=?',(self.purchases.key(key),)).fetchone()
        return self.get(row[0]) if row else None

    @staticmethod
    def reversible_proof(proof):
        return proof is not None and (proof[0]==2 or (proof[0]==3 and proof[:3]==proof[3:]))

    def _cancel_preview(self,db,pid):
        payment=self.get(pid)
        if payment['canceled']:raise FinanceValidationError('Pagamento já cancelado.')
        transfer=self.accounts.transfers.existing(db,payment['transfer_id'])
        if transfer[5]:raise FinanceValidationError('Transferência já excluída; revise a integridade do pagamento.')
        proof=db.execute('''SELECT e.state,e.reconciled_day,e.reason,d.previous_state,d.reconciled_day,d.reason
            FROM lifecycle_entries e
            LEFT JOIN card_payment_source_debits d ON d.payment_id=?
            WHERE e.id=? AND e.deleted=0''',(pid,payment['entry_id'])).fetchone()
        if not self.reversible_proof(proof):
            raise FinanceValidationError('O pagamento deve estar confirmado e sem conciliação para ser cancelado.')
        if db.execute('SELECT 1 FROM reversals WHERE original_transfer_id=? LIMIT 1',
                      (payment['transfer_id'],)).fetchone():
            raise FinanceValidationError('Revise o estorno vinculado antes de cancelar este pagamento.')
        due=payment['invoice_due']
        card=(CardInvoices.for_month(db,payment['card_id'],due[:7]) if due else CardInvoices.build(db,payment['card_id']))
        invoice=next((row for row in card['invoices'] if row['due']==payment['invoice_due']),None)
        if invoice is None:
            raise FinanceValidationError('Fatura do pagamento indisponível.')
        return dict(payment=payment,signature=self.purchases.digest([payment,transfer,card,proof]),
            exceeds_limit=card['balance_cents']-payment['cents'] < -card['limit_cents'],
            projected_card_balance_cents=card['balance_cents']-payment['cents'],
            projected_invoice_remaining_cents=invoice['remaining_cents']+payment['cents'])

    def preview_cancel(self,pid):
        with self.accounts.connect() as db:return dict(preview_only=True,**self._cancel_preview(db,pid))

    def cancel(self,data):
        if not isinstance(data,dict) or data.get('confirmed') is not True:raise FinanceValidationError('Confirme o cancelamento do pagamento.')
        pid=data.get('payment_id');reason=data.get('reason')
        if not isinstance(reason,str) or not 1<=len(reason.strip())<=240:raise FinanceValidationError('Informe um motivo com até240 caracteres.')
        # Validar inclusive antes da consulta de repetição.
        if type(pid) is not int or not 1<=pid<=2**63-1:raise FinanceValidationError('Pagamento inválido.')
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT reason FROM card_payment_cancellations WHERE payment_id=?',(pid,)).fetchone()
            if old:
                if old[0]!=reason.strip():raise FinanceValidationError('Pagamento já cancelado com outro motivo.')
                return dict(payment_id=pid,replayed=True)
            quote=self._cancel_preview(db,pid)
            if data.get('expected_signature')!=quote['signature']:raise FinanceValidationError('Prévia mudou; confira novamente.')
            if quote['exceeds_limit'] and data.get('confirm_limit_exceeded') is not True:raise FinanceValidationError('Confirme cancelamento que excede o limite do cartão.')
            p=quote['payment']
            with self.scope(transfer_id=p['transfer_id']):
                db.execute('UPDATE movements SET deleted=1 WHERE transfer_id=?',(p['transfer_id'],))
                db.execute('UPDATE transfers SET deleted=1 WHERE id=?',(p['transfer_id'],))
                db.execute('UPDATE lifecycle_entries SET deleted=1,revision=revision+1,reason=? WHERE id=?',(reason.strip(),p['entry_id']))
            db.execute('INSERT INTO card_payment_cancellations(payment_id,reason,actor) VALUES(?,?,?)',
                (pid,reason.strip(),getattr(self.accounts._context,'audit_actor','system')))
            if quote['projected_invoice_remaining_cents']>0:
                # A previsão consumida continua no histórico junto do pagamento cancelado.
                db.execute('''INSERT INTO card_payment_plans(card_id,invoice_due,source_id,day,cents)
                    SELECT p.card_id,p.invoice_due,p.source_id,p.day,p.cents
                    FROM card_payment_plans p JOIN accounts a ON a.id=p.source_id
                    WHERE p.payment_id=? AND a.active=1 AND a.initial_day<=p.day
                      AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=p.source_id)
                      AND NOT EXISTS(SELECT 1 FROM card_payment_plans recent
                         WHERE recent.card_id=p.card_id AND recent.invoice_due=p.invoice_due AND recent.id>p.id)''',(pid,))
            return dict(payment_id=pid,replayed=False)
