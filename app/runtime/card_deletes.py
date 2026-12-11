"""Exclusão lógica de compra; pagamentos permanecem como crédito na fatura."""

from finance_validation import FinanceValidationError
from card_purchases import CardPurchases
from card_refunds import CardRefunds
from card_invoices import CardInvoices


class CardPurchaseDeletes:
    CONFIRMED_REASON = 'Exclusão confirmada pelo usuário'

    def __init__(self, accounts):
        self.accounts = accounts
        self.purchases = CardPurchases(accounts)

    def preview(self, data, *, report=None):
        purchase = self.purchases.get(data.get('purchase_id'))
        entry = purchase['entry']
        if entry['deleted'] or entry['revision'] != data.get('expected_revision'):
            raise FinanceValidationError('A compra mudou. Reabra antes de excluir.')
        reason = data.get('reason')
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 200:
            raise FinanceValidationError('Informe o motivo da exclusão.')
        with self.accounts.connect() as db:
            credits = [r[0] for r in db.execute('''SELECT f.reversal_id FROM card_refunds f
                WHERE f.purchase_id=? AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=f.reversal_id)
                ORDER BY f.reversal_id''', (purchase['id'],))]
            refunds = [CardRefunds(self.accounts).get(rid) for rid in credits]
            if report is None:
                report = CardInvoices.build(db, purchase['card_id'])
            elif purchase['card_id'] != report['card_id']:
                raise FinanceValidationError('Selecione compras do mesmo cartão.',code='203')
        projected = {row['due']: dict(row) for row in report['invoices']}
        for allocation in purchase['allocations']:
            row = projected[allocation['due']]
            field = 'purchase_cents' if entry['realized'] else 'planned_cents'
            row[field] -= allocation['cents']
        for refund in refunds:
            for allocation in refund['allocations']:
                projected[allocation['due']]['credit_cents'] -= allocation['cents']
        for row in projected.values():
            CardInvoices.update_totals(row)
        released = (entry['cents'] if entry['realized'] else 0) - sum(r['reversal']['cents'] for r in refunds)
        return dict(preview_only=True, signature=self.purchases.digest([purchase, refunds, report, reason.strip()]),
            purchase_id=purchase['id'], card_id=purchase['card_id'], entry=entry, credit_ids=credits, canceled_credit_count=len(credits),
            allocations=purchase['allocations'], invoices=list(projected.values()),
            projected_balance_cents=report['balance_cents'] + released,
            projected_available_cents=report['available_limit_cents'] + released)

    def delete(self, data):
        if data.get('confirmed') is not True:
            raise FinanceValidationError('Confirme a exclusão da compra e dos créditos vinculados.')
        with self.accounts.write_lock, self.accounts.mutation() as db:
            quote = self.preview(data)
            if data.get('expected_signature') != quote['signature']:
                raise FinanceValidationError('A fatura mudou. Confira a prévia novamente.')
            self._remove(db,quote,data['reason'].strip(),data['command_key'])
            actual = CardInvoices.build(db, quote['card_id'])
            if actual['balance_cents'] != quote['projected_balance_cents']:
                raise FinanceValidationError('O saldo mudou. Reabra a compra antes de continuar.')
            return dict(purchase_id=quote['purchase_id'], deleted=True)

    def _remove(self,db,quote,reason,command_key):
        refunds = CardRefunds(self.accounts)
        for rid in quote['credit_ids']:
            cancel = refunds.preview_cancel(rid)
            refunds.cancel(dict(reversal_id=rid,reason=reason,confirmed=True,
                command_key='delete_credit_'+self.purchases.digest([command_key,rid]),
                expected_signature=cancel['signature'],confirm_limit_exceeded=True))
        entry = quote['entry']
        context = self.accounts._context
        previous = (getattr(context,'card_delete_entry',0),getattr(context,'card_delete_movement',0))
        context.card_delete_entry = entry['id']
        context.card_delete_movement = entry['movement_id'] or 0
        try:
            if entry['movement_id'] is not None:
                db.execute('UPDATE movements SET deleted=1 WHERE id=?',(entry['movement_id'],))
            db.execute('UPDATE lifecycle_entries SET deleted=1,revision=revision+1,reason=? WHERE id=?',
                       (reason,entry['id']))
        finally:
            context.card_delete_entry, context.card_delete_movement = previous

    def _batch(self,db,data):
        items=data['items']
        if not isinstance(items,list) or not 1<=len(items)<=50:
            raise FinanceValidationError('Selecione de 1 a 50 compras para excluir.')
        selected={}
        for item in items:
            if not isinstance(item,dict) or item.keys()!={'id','revision'}:
                raise FinanceValidationError('Seleção de compras inválida.')
            identity,revision=item['id'],item['revision']
            if (type(identity) is not int or not 1<=identity<2**63 or identity in selected or
                type(revision) is not int or not 0<=revision<2**63):
                raise FinanceValidationError('Seleção de compras inválida ou repetida.')
            selected[identity]=revision
        report=CardInvoices.build(db,data['card_id'])
        if not report['active']:
            raise FinanceValidationError('Selecione um cartão ativo.')
        quotes=[self.preview(dict(purchase_id=identity,expected_revision=selected[identity],
                                  reason=self.CONFIRMED_REASON),report=report) for identity in sorted(selected)]
        signature=self.purchases.digest([quote['signature'] for quote in quotes])
        remaining=report['balance_cents']+sum(quote['projected_balance_cents']-report['balance_cents'] for quote in quotes)
        return signature,quotes,remaining

    def preview_batch(self,db,data):
        signature,quotes,_=self._batch(db,data)
        return dict(signature=signature,rows=[dict(description=q['entry']['description'],installments=len(q['allocations']))
                                              for q in quotes])

    def delete_batch(self,db,data,key):
        signature,quotes,remaining=self._batch(db,data)
        if data['expected_signature']!=signature:
            raise FinanceValidationError('Compras ou faturas mudaram. Abra novamente a confirmação.',code='203')
        for quote in quotes:
            self._remove(db,quote,self.CONFIRMED_REASON,key)
        if CardInvoices.build(db,data['card_id'])['balance_cents']!=remaining:
            raise FinanceValidationError('O saldo mudou. Abra novamente a confirmação.',code='203')
        return dict(count=len(quotes))
