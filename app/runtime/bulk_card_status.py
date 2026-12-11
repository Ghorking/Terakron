"""Apply changes to whole card purchases inside the workspace transaction."""
from hashlib import sha256
import json

from card_purchase_edits import CardPurchaseEdits
from finance_validation import FinanceValidationError


class BulkCardStatus:
    def __init__(self, accounts):
        self.edits = CardPurchaseEdits(accounts)

    def prepare(self, db, data):
        target = data['state']
        items = data['items']
        if target not in ('planned', 'confirmed') or not isinstance(items, list) or not 1 <= len(items) <= 50:
            raise FinanceValidationError('Escolha o status e selecione de 1 a 50 compras.')
        seen = set()
        prepared = []
        available = {}
        for item in items:
            if not isinstance(item, dict) or set(item) != {'id', 'revision'}:
                raise FinanceValidationError('Seleção de compras inválida.')
            identity, revision = item['id'], item['revision']
            if type(identity) is not int or not 1 <= identity < 2**63 or identity in seen or type(revision) is not int:
                raise FinanceValidationError('Seleção de compras inválida ou repetida.')
            seen.add(identity)
            purchase = self.edits.purchases.get(identity)
            entry = purchase['entry']
            if entry['state'] != (1 if target == 'confirmed' else 2) or entry['deleted']:
                raise FinanceValidationError('A seleção contém uma compra em estado incompatível. Revise os status no extrato.', code='203')
            if db.execute('SELECT 1 FROM card_fixed_instances WHERE purchase_id=?',(identity,)).fetchone() or db.execute(
                    'SELECT 1 FROM card_recurring_purchases WHERE purchase_id=?',(identity,)).fetchone():
                raise FinanceValidationError('Altere a compra recorrente pelo fluxo de origem.')
            day = entry['expected_day'] or entry['realized_day']
            cents = purchase.get('original_cents', entry['cents'])
            payload = dict(purchase_id=identity, expected_revision=revision, state=target,
                           description=entry['description'], category_id=entry['category_id'], day=day,
                           amount=f'{cents // 100}.{cents % 100:02d}', installments=purchase['installments'],
                           first_installment=purchase.get('first_installment', 1),
                           invoice_month=purchase['allocations'][0]['due'][:7])
            quote = self.edits.preview(payload)
            if quote['calendar_changed']:
                raise FinanceValidationError('Uma compra teria parcelas alteradas. Confira essa compra individualmente.')
            affected_dues = {allocation['due'] for allocation in quote['allocations']}
            if any(invoice['due'] in affected_dues and (invoice.get('closed') or invoice['paid_cents'])
                   for invoice in quote['invoices']):
                raise FinanceValidationError('Uma compra pertence a uma fatura fechada ou com pagamento. Confira pelo extrato do cartão.')
            change = -entry['cents'] if target == 'confirmed' else entry['cents']
            card = quote['card_id']
            available.setdefault(card, quote['projected_available_cents'] - change)
            available[card] += change
            if target == 'confirmed' and available[card] < 0:
                raise FinanceValidationError('O lote ultrapassa o limite disponível do cartão. Revise as compras selecionadas.')
            prepared.append((payload, quote))
        signature = sha256(json.dumps([target, [quote['signature'] for _,quote in prepared]]).encode()).hexdigest()
        return signature, prepared

    def preview(self, db, data):
        signature, prepared = self.prepare(db, data)
        return dict(signature=signature, rows=[dict(description=payload['description'],day=payload['day'],cents=quote['cents'])
                                               for payload,quote in prepared])

    def apply(self, db, data, key):
        signature, prepared = self.prepare(db, data)
        if data['expected_signature'] != signature:
            raise FinanceValidationError('As compras ou faturas mudaram. Confira novamente.', code='203')
        for payload, _ in prepared:
            quote = self.edits.preview(payload)
            command = sha256(f'bulk-card:{key}:{payload["purchase_id"]}'.encode()).hexdigest()
            self.edits.save(dict(payload, command_key=command, expected_signature=quote['signature'],
                                 confirmed=True, confirm_limit_exceeded=payload['state']=='planned'))
        return dict(count=len(prepared))
