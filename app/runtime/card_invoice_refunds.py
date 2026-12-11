"""Créditos de fatura sem compra original cadastrada."""
from card_calendar import anchored_month, iso_day
from card_invoices import CardInvoices
from card_purchases import CardPurchases
from finance_validation import FinanceValidationError, INVALID_AMOUNT, INVALID_DATE, POSITIVE_AMOUNT


class CardInvoiceRefunds:
    def __init__(self, accounts):
        self.accounts = accounts
        self.purchases = CardPurchases(accounts)

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_invoice_refunds (
            movement_id INTEGER PRIMARY KEY REFERENCES movements(id),
            card_id INTEGER NOT NULL REFERENCES cards(id),
            invoice_due TEXT NOT NULL,
            command_key TEXT NOT NULL UNIQUE,
            payload_hash TEXT NOT NULL)''')
        db.execute('CREATE INDEX IF NOT EXISTS card_invoice_refunds_due ON card_invoice_refunds(card_id, invoice_due)')
        for event in ('UPDATE', 'DELETE'):
            db.execute(f'''CREATE TRIGGER IF NOT EXISTS card_invoice_refunds_no_{event.lower()}
                BEFORE {event} ON card_invoice_refunds
                BEGIN SELECT RAISE(ABORT,'O crédito preserva o histórico.'); END''')
        db.execute('UPDATE card_schema SET version=16 WHERE id=1 AND version=15')

    def normalize(self, data):
        card_id = data['card_id']
        if type(card_id) is not int or not 0 < card_id < 2**63:
            raise FinanceValidationError('Selecione um cartão válido.', field='card_id')
        try:
            day = self.accounts.valid_day(data['day'])
        except (ValueError, TypeError):
            raise FinanceValidationError(INVALID_DATE, field='day') from None
        try:
            due = iso_day(data['invoice_due']).isoformat()
        except ValueError:
            raise FinanceValidationError('Selecione um vencimento válido para a fatura.', field='invoice_due') from None
        try:
            cents = self.accounts.parse_amount(data['amount'])
        except (ValueError, TypeError):
            raise FinanceValidationError(INVALID_AMOUNT, field='amount') from None
        if cents <= 0:
            raise FinanceValidationError(POSITIVE_AMOUNT, field='amount')
        description = data['description']
        if not isinstance(description, str) or not 1 <= len(description.strip()) <= 200:
            raise FinanceValidationError('Informe uma descrição do estorno com até 200 caracteres.', field='description')
        description = description.strip()
        payload=dict(card_id=card_id, day=day, due=due, cents=cents, description=description)
        category=data.get('category_id')
        if category is not None:
            if type(category) is not int or not 0<category<2**63:
                raise FinanceValidationError('Categoria inválida.',field='category_id')
            payload['category_id']=category
        return payload

    def quote(self, db, payload):
        self.accounts.check_category(db,payload.get('category_id'),'expense')
        card = CardInvoices.build(db, payload['card_id'])
        if not card['active']:
            raise FinanceValidationError('Cartão inativo.')
        invoice = next((row for row in card['invoices'] if row['due'] == payload['due']), None)
        if invoice is None:
            due = iso_day(payload['due'])
            due_day, = db.execute('SELECT due_day FROM cards WHERE id=?',(payload['card_id'],)).fetchone()
            if due != anchored_month(due,0,due_day) or payload['day'] > payload['due']:
                raise FinanceValidationError('Escolha um vencimento válido para a fatura do crédito.')
        remaining = invoice['remaining_cents'] if invoice else 0
        return dict(signature=self.purchases.digest([payload, invoice, card['balance_cents']]),
                    account_id=card['account_id'], previous_cents=remaining,
                    projected_cents=remaining-payload['cents'])

    def preview(self, data):
        payload = self.normalize(data)
        with self.accounts.connect() as db:
            return self.quote(db, payload)

    def save(self, data):
        payload = self.normalize(data)
        key = self.purchases.key(data['command_key'])
        fingerprint = self.purchases.digest(payload)
        with self.accounts.write_lock, self.accounts.mutation() as db:
            existing = db.execute('SELECT movement_id,payload_hash FROM card_invoice_refunds WHERE command_key=?', (key,)).fetchone()
            if existing:
                if existing[1] != fingerprint:
                    raise FinanceValidationError('Confirmação já utilizada para outro crédito.')
                return dict(movement_id=existing[0], replayed=True)
            quote = self.quote(db, payload)
            if data.get('expected_signature') != quote['signature']:
                raise FinanceValidationError('A fatura mudou. Confira novamente antes de confirmar.')
            with self.purchases.write_scope():
                movement = db.execute('INSERT INTO movements(account_id,description,day,cents,category_id) VALUES(?,?,?,?,?)',
                                      (quote['account_id'],payload['description'],payload['day'],payload['cents'],payload.get('category_id')))
            db.execute('INSERT INTO card_invoice_refunds VALUES(?,?,?,?,?)',
                       (movement.lastrowid,payload['card_id'],payload['due'],key,fingerprint))
            return dict(movement_id=movement.lastrowid, replayed=False)

    def repair_preview(self, data):
        from card_deletes import CardPurchaseDeletes
        from file_imports import Imports

        purchase = self.purchases.get(data['purchase_id'])
        entry = purchase['entry']
        if entry['deleted'] or not entry['realized'] or len(purchase['allocations']) != 1:
            raise FinanceValidationError('Selecione um débito importado, ativo e realizado, com uma única parcela.')
        allocation = purchase['allocations'][0]
        with self.accounts.connect() as db:
            account_id = CardInvoices.build(db,purchase['card_id'])['account_id']
            cents = entry['cents']
            amount = f'{cents//100}.{cents%100:02d}'
            fingerprint = Imports.fingerprint(dict(kind='expense', account_id=account_id,
                day=entry['realized_day'], description=entry['description'], amount=amount))
            imported = db.execute("SELECT 1 FROM import_records WHERE kind='expense' AND record_id=? AND fingerprint=?",
                                  (purchase['id'],fingerprint)).fetchone()
            if not imported:
                raise FinanceValidationError('A compra não corresponde a um débito importado que possa ser corrigido.')
        deletion = CardPurchaseDeletes(self.accounts).preview(dict(purchase_id=purchase['id'],
            expected_revision=entry['revision'],reason='Correção de estorno importado como débito'))
        if deletion['credit_ids']:
            raise FinanceValidationError('A compra já possui crédito vinculado. Confira a fatura antes de corrigir.')
        refund = dict(card_id=purchase['card_id'], day=entry['realized_day'], amount=amount,
                      description=entry['description'], invoice_due=allocation['due'])
        credit = self.preview(refund)
        return dict(signature=self.purchases.digest([deletion['signature'], credit['signature']]),
                    previous_cents=credit['previous_cents'], projected_cents=credit['projected_cents']-cents,
                    refund=refund, deletion=deletion)

    def repair(self, data):
        from card_deletes import CardPurchaseDeletes

        key = self.purchases.key(data['command_key'])
        with self.accounts.write_lock, self.accounts.mutation() as db:
            quote = self.repair_preview(data)
            if data.get('expected_signature') != quote['signature']:
                raise FinanceValidationError('A compra ou a fatura mudou. Confira novamente.')
            # Gravar o crédito primeiro mantém a fatura disponível mesmo se o
            # débito original for a única compra. A transação abrange os dois.
            refund = quote['refund']
            credit = self.preview(refund)
            result = self.save(dict(refund, command_key=key, expected_signature=credit['signature']))
            deletion = CardPurchaseDeletes(self.accounts)
            request = dict(purchase_id=data['purchase_id'], expected_revision=quote['deletion']['entry']['revision'],
                           reason='Correção de estorno importado como débito', command_key=key, confirmed=True)
            deletion.delete(dict(request, expected_signature=deletion.preview(request)['signature']))
            return dict(result, purchase_id=data['purchase_id'])
