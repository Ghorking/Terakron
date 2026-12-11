"""Despacho restrito de cartões; autenticação/origem/CSRF pertencem ao handler."""
import json
import database_backend as sqlite3
from urllib.parse import parse_qs
from cards import Cards
from card_purchases import CardPurchases
from card_realizations import CardRealizations
from card_payments import CardPayments
from card_refunds import CardRefunds
from card_invoices import CardInvoices
from card_plans import CardPlanCancellations
from card_credits import CardCredits


class CardAPI:
    POSTS={
        '/api/card-credit-preview':('credits','preview'),'/api/card-credit-save':('credits','apply'),
        '/api/card-credit-cancel-preview':('credits','preview_cancel'),'/api/card-credit-cancel':('credits','cancel'),
        '/api/card-create-preview':('cards','preview_registration'),'/api/card-create':('cards','create'),
        '/api/card-purchase-preview':('purchases','preview'),'/api/card-purchase-save':('purchases','create'),
        '/api/card-realize-preview':('realizations','preview'),'/api/card-realize-save':('realizations','realize'),
        '/api/card-payment-preview':('payments','preview'),'/api/card-payment-save':('payments','pay'),
        '/api/card-payment-cancel-preview':('payments','preview_cancel'),'/api/card-payment-cancel':('payments','cancel'),
        '/api/card-refund-preview':('refunds','preview'),'/api/card-refund-save':('refunds','save'),
        '/api/card-refund-cancel-preview':('refunds','preview_cancel'),'/api/card-refund-cancel':('refunds','cancel'),
        '/api/card-plan-cancel-preview':('plans','preview'),'/api/card-plan-cancel':('plans','cancel'),
        '/api/card-active':('cards','active')}
    GETS={'/api/cards','/api/card-invoices','/api/card-purchases','/api/card-purchase','/api/card-payments','/api/card-refunds','/api/card-result'}

    def __init__(self,accounts):
        self.accounts=accounts
        self.cards=Cards(accounts);self.purchases=CardPurchases(accounts);self.realizations=CardRealizations(accounts)
        self.payments=CardPayments(accounts);self.refunds=CardRefunds(accounts);self.invoices=CardInvoices(accounts)
        self.plans=CardPlanCancellations(accounts);self.credits=CardCredits(accounts)

    @staticmethod
    def integer(query,key):
        value=query.get(key,[''])[0]
        if not isinstance(value,str) or not value.isascii() or not value.isdigit() or not 1<=int(value)<=2**63-1:raise ValueError('Identificador inválido.')
        return int(value)

    def get(self,path,query):
        if path=='/api/cards':
            balances={a['id']:a for a in self.accounts.list()}
            return [dict(c,balance_cents=balances[c['account_id']]['cents']) for c in self.cards.list()]
        if path=='/api/card-invoices':return self.invoices.report(self.integer(query,'card_id'))
        if path=='/api/card-purchase':return self.purchases.get(self.integer(query,'purchase_id'))
        if path=='/api/card-result':
            operation=query.get('operation',[''])[0];key=query.get('command_key',[''])[0]
            if operation=='create':
                if not isinstance(key,str) or not 1<=len(key)<=160:raise ValueError('Chave inválida.')
                with self.accounts.connect() as db:row=db.execute('SELECT card_id FROM card_commands WHERE command_key=?',(key,)).fetchone()
                return dict(card_id=row[0]) if row else dict(pending=True)
            if operation not in ('purchase','realize','payment','refund','plan_cancel','credit_apply'):raise ValueError('Operação inválida.')
            service={'purchase':self.purchases,'realize':self.realizations,'payment':self.payments,'refund':self.refunds,'plan_cancel':self.plans,'credit_apply':self.credits}[operation]
            return service.result(key) or dict(pending=True)
        if path=='/api/card-refunds':
            pid=self.integer(query,'purchase_id')
            with self.accounts.connect() as db:ids=[r[0] for r in db.execute('SELECT reversal_id FROM card_refunds WHERE purchase_id=? ORDER BY reversal_id DESC LIMIT 100',(pid,))]
            return [self.refunds.get(rid) for rid in ids]
        cid=self.integer(query,'card_id');before=self.integer(query,'before') if 'before' in query else 2**63-1
        with self.accounts.connect() as db:
            table='card_purchases' if path=='/api/card-purchases' else 'card_payments'
            rows=[r[0] for r in db.execute('SELECT id FROM '+table+' WHERE card_id=? AND id<? ORDER BY id DESC LIMIT 51',(cid,before))]
        next_before=rows[49] if len(rows)>50 else None
        getter=self.purchases.get if path=='/api/card-purchases' else self.payments.get
        return dict(rows=[getter(pid) for pid in rows[:50]],next_before=next_before)

    def post(self,path,data):
        service,method=self.POSTS[path];preview=path.endswith('-preview')
        if method=='active':
            cid=data.get('card_id')
            if type(cid) is not int:raise ValueError('Cartão inválido.')
            with self.accounts.connect() as db:row=db.execute('SELECT account_id FROM cards WHERE id=?',(cid,)).fetchone()
            if not row:raise ValueError('Cartão não encontrado.')
            self.accounts.set_active(dict(account_id=row[0],active=data.get('active')))
            return dict(ok=True)
        if path=='/api/card-create' and (data.get('confirmed') is not True or not isinstance(data.get('expected_signature'),str)):
            raise ValueError('Confira e confirme a prévia do cadastro.')
        argument=data.get('payment_id' if service=='payments' else 'application_id' if service=='credits' else 'reversal_id') if method=='preview_cancel' else data
        return getattr(getattr(self,service),method)(argument)
