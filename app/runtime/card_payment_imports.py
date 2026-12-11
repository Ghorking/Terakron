"""Recognize and settle a previous Bradesco invoice without a second bank debit."""
from datetime import date
from hashlib import sha256

from bradesco_import import is_payment
from card_calendar import anchored_month
from card_invoices import CardInvoices
from card_payments import CardPayments
from finance_validation import FinanceValidationError
from interchange_states import day as import_day
from account_dates import today_in_sao_paulo


class CardPaymentImports:
    BANK_POSTING_WINDOW_DAYS = 3

    def __init__(self, accounts):
        self.accounts = accounts
        self.payments = CardPayments(accounts)

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_payment_source_debits(
            payment_id INTEGER PRIMARY KEY REFERENCES card_payments(id),
            movement_id INTEGER NOT NULL REFERENCES movements(id),
            entry_id INTEGER REFERENCES lifecycle_entries(id),
            previous_state INTEGER, reconciled_day TEXT, reason TEXT)''')
        db.execute('''CREATE INDEX IF NOT EXISTS card_payment_source_movement
            ON card_payment_source_debits(movement_id)''')
        for event in ('UPDATE', 'DELETE'):
            db.execute(f'''CREATE TRIGGER IF NOT EXISTS card_payment_source_immutable_{event.lower()}
                BEFORE {event} ON card_payment_source_debits BEGIN
                SELECT RAISE(ABORT,'O vínculo do débito preserva histórico.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_payment_source_prevent_restore BEFORE UPDATE ON movements
            WHEN EXISTS(SELECT 1 FROM card_payment_source_debits d WHERE d.movement_id=OLD.id
                AND NOT EXISTS(SELECT 1 FROM card_payment_cancellations x WHERE x.payment_id=d.payment_id))
            BEGIN SELECT RAISE(ABORT,'Cancele o vínculo pelo pagamento da fatura.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_payment_source_restore AFTER INSERT ON card_payment_cancellations
            WHEN EXISTS(SELECT 1 FROM card_payment_source_debits WHERE payment_id=NEW.payment_id)
            BEGIN
                UPDATE movements SET deleted=0 WHERE id=(
                    SELECT movement_id FROM card_payment_source_debits WHERE payment_id=NEW.payment_id);
                UPDATE lifecycle_entries SET deleted=0,
                    (state,reconciled_day,reason)=(SELECT previous_state,reconciled_day,reason
                         FROM card_payment_source_debits WHERE payment_id=NEW.payment_id)
                    WHERE id=(SELECT entry_id FROM card_payment_source_debits WHERE payment_id=NEW.payment_id);
            END''')

    @staticmethod
    def evidence(record, card, statement_month):
        if card is None:
            raise FinanceValidationError('Selecione o cartão da fatura antes de conferir este pagamento.',field='account_id')
        if not statement_month:
            raise FinanceValidationError('Informe o mês da fatura do arquivo para conferir o pagamento anterior.',field='invoice_month')
        statement = date.fromisoformat(statement_month+'-01')
        previous = anchored_month(statement,-1,1)
        try:
            day = date.fromisoformat(import_day(record['data'],'a data do débito',required=True,field='day'))
        except ValueError:
            raise FinanceValidationError('Confira a data do débito do Bradesco.',field='day') from None
        # The paired opening balance identifies the prior invoice even when
        # the bank posts its payment in the month of the new statement.
        if not previous<=day.replace(day=1)<=statement or day>today_in_sao_paulo():
            raise FinanceValidationError('O dia do débito está fora do período das duas faturas. Confira a data do pagamento.',field='day')
        return dict(card_id=card['id'],month=previous.isoformat()[:7],day=day.isoformat(),
                    cents=record['_bradesco_payment_cents'],opening_cents=record.get('_bradesco_opening_cents'))

    @classmethod
    def active_payment(cls, db, card_id, due, day, cents):
        return db.execute('''SELECT p.id,p.day FROM card_payments p JOIN transfers t ON t.id=p.transfer_id
            WHERE p.card_id=? AND p.invoice_due=? AND p.day BETWEEN ? AND ? AND p.cents=? AND t.deleted=0
                AND NOT EXISTS(SELECT 1 FROM card_payment_cancellations x WHERE x.payment_id=p.id)
            ORDER BY p.id LIMIT 2''',(card_id,due,*cls.posting_window(day),cents)).fetchall()

    @classmethod
    def posting_window(cls, day):
        reference = date.fromisoformat(day).toordinal()
        earliest = max(date.min.toordinal(), reference-cls.BANK_POSTING_WINDOW_DAYS)
        latest = min(date.max.toordinal(), reference+cls.BANK_POSTING_WINDOW_DAYS)
        return date.fromordinal(earliest).isoformat(), date.fromordinal(latest).isoformat()

    @classmethod
    def known_bank_debit(cls, db, account_id, day, cents, description):
        """Block a later bank-file copy of the registered card payment."""
        if not is_payment(description):
            return False
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='card_payments'").fetchone():
            return False
        return db.execute('''SELECT 1 FROM card_payments p JOIN transfers t ON t.id=p.transfer_id
            WHERE t.source_id=? AND p.day BETWEEN ? AND ? AND p.cents=? AND t.deleted=0
                AND NOT EXISTS(SELECT 1 FROM card_payment_cancellations x WHERE x.payment_id=p.id)
            LIMIT 1''',(account_id,*cls.posting_window(day),cents)).fetchone() is not None

    def review(self, db, evidence, source_id=None):
        card = CardInvoices.for_month(db,evidence['card_id'],evidence['month'])
        matches = [i for i in card['invoices'] if i['due'] and i['due'][:7]==evidence['month']]
        if not card['active'] or len(matches)!=1 or matches[0]['total_cents']<=0:
            return dict(mode='pending', message='Confira a fatura anterior ou o saldo inicial acompanhado antes de vincular.')
        invoice = matches[0]
        active = self.active_payment(db,card['card_id'],invoice['due'],evidence['day'],evidence['cents'])
        if len(active)==1 and active[0][1]==evidence['day']:
            return dict(mode='registered',payment_id=active[0][0],remaining=invoice['remaining_cents'],due=invoice['due'])
        if active or invoice['remaining_cents']<evidence['cents']:
            return dict(mode='pending',message='O valor excede o saldo da fatura ou já há pagamentos semelhantes. Confira o histórico.')
        opening=evidence.get('opening_cents')
        if opening is not None and opening not in (invoice['total_cents'],invoice['remaining_cents']):
            return dict(mode='pending',message='O saldo anterior do arquivo diverge da fatura no TeraKron. Confira os lançamentos antes de vincular.')

        accounts = [dict(id=i,name=name) for i,name in db.execute('''SELECT a.id,a.name FROM accounts a
            WHERE a.active=1 AND a.initial_day<=? AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=a.id)
            ORDER BY a.name,a.id''',(evidence['day'],))]
        debits = db.execute('''SELECT m.id,m.account_id,m.description,m.transfer_id,m.recurrence_id,
                    e.id,e.revision,e.state,e.reconciled_day,e.reason,e.deleted,
                    EXISTS(SELECT 1 FROM reversals r WHERE m.id IN(r.movement_id,r.original_movement_id)),
                    EXISTS(SELECT 1 FROM attachments a WHERE a.movement_id=m.id AND a.deleted=0)
            FROM movements m
            LEFT JOIN lifecycle_entries e ON e.movement_id=m.id
            WHERE m.day=? AND m.cents=? AND m.deleted=0
                AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=m.account_id)
            ORDER BY m.id LIMIT 2''',(evidence['day'],-evidence['cents'])).fetchall()
        debit = debits[0] if len(debits)==1 else None
        quote = dict(due=invoice['due'], remaining=invoice['remaining_cents']-evidence['cents'],
                     accounts=accounts,source_id=source_id)
        nearby = db.execute('''SELECT description FROM movements m
            WHERE m.day BETWEEN ? AND ? AND m.day<>? AND m.cents=? AND m.deleted=0
                AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=m.account_id)''',
            (*self.posting_window(evidence['day']),evidence['day'],-evidence['cents']))
        if any(is_payment(description) for description, in nearby):
            return dict(quote,mode='pending',message='Há um pagamento semelhante em outra data. Confira o extrato e vincule pelo histórico da fatura.')
        if debits:
            if (not debit or debit[3] is not None or debit[4] is not None
                    or (debit[5] is not None and (debit[7] not in (2,3) or debit[10]))
                    or debit[11] or debit[12] or not is_payment(debit[2]) or not any(a['id']==debit[1] for a in accounts)):
                return dict(quote,mode='pending',message='Já existe débito semelhante. Confira a conta ou os vínculos antes de confirmar.')
            quote.update(mode='link',source_id=debit[1],debit_id=debit[0],description=debit[2])
        elif source_id is None:
            return dict(quote,mode='choose',suggested_source=card['payment_account_id'])
        elif any(a['id']==source_id for a in accounts):
            quote.update(mode='new')
        else:
            raise FinanceValidationError('Selecione uma conta pagadora ativa na data do débito.',field='source_id')

        payload = self.payload(evidence,quote,invoice)
        payment_quote = self.payments.preview(payload)
        if payment_quote['overpayment']:
            return dict(quote,mode='pending',message='O débito supera a dívida disponível do cartão. Confira pelo pagamento da fatura.')
        quote['negative'] = payment_quote['bank_negative'] if not debit else None
        quote['signature'] = self.payments.purchases.digest([evidence,quote,debit,payload,payment_quote['signature']])
        return quote

    @staticmethod
    def payload(evidence, quote, invoice):
        cents=evidence['cents']
        payload=dict(card_id=evidence['card_id'],source_id=quote['source_id'],invoice_due=quote['due'],
                     day=evidence['day'],amount=f'{cents//100}.{cents%100:02d}')
        plan_id=CardPayments.matching_plan_id(invoice,payload['source_id'],payload['day'],cents)
        if plan_id is not None:
            payload['plan_id']=plan_id
        return payload

    def confirm(self, db, evidence, data):
        quote = self.review(db,evidence,data['source_id'])
        if quote['mode']=='registered':
            return dict(payment_id=quote['payment_id'],mode='registered',remaining=quote['remaining'])
        if (quote['mode'] not in ('link','new') or quote['signature']!=data['signature']
                or quote['source_id']!=data['source_id']):
            raise FinanceValidationError('A fatura ou o extrato mudou. Confira novamente antes de confirmar.')
        invoice = next(i for i in CardInvoices.for_month(db,evidence['card_id'],evidence['month'])['invoices'] if i['due']==quote['due'])
        payload = self.payload(evidence,quote,invoice)
        debit_id=quote.get('debit_id')
        original=None
        if debit_id is not None:
            original=db.execute('SELECT id,state,reconciled_day,reason FROM lifecycle_entries WHERE movement_id=?',(debit_id,)).fetchone()
            self.accounts.change_deleted(dict(movement_id=debit_id,deleted=True))
            if original:
                db.execute("UPDATE lifecycle_entries SET deleted=1,reason='Débito vinculado ao pagamento de fatura.' WHERE id=?",(original[0],))
        fresh=self.payments.preview(payload)
        # Debit and replacement are in the same workspace transaction. A link has no bank balance effect.
        key=sha256(f"bradesco:{evidence['card_id']}:{quote['due']}:{evidence['day']}:{evidence['cents']}:{data['signature']}".encode()).hexdigest()
        result=self.payments.pay(dict(payload,command_key=key,confirmed=True,
            expected_signature=fresh['signature'],confirm_bank_negative=debit_id is not None or data['confirm_bank_negative']),transaction=db)
        if debit_id is not None:
            values = original or (None,None,None,None)
            payment_id=result['payment_id']
            db.execute('INSERT INTO card_payment_source_debits VALUES(?,?,?,?,?,?)',(payment_id,debit_id,*values))
            if original and original[1]==3:
                db.execute('''UPDATE lifecycle_entries SET state=3,reconciled_day=?,reason=?
                    WHERE id=(SELECT entry_id FROM card_payments WHERE id=?)''',(original[2],original[3],payment_id))
        return dict(payment_id=result['payment_id'],mode=quote['mode'],remaining=quote['remaining'])
