"""Edição explícita de cadastro; compras e parcelas existentes são preservadas."""
from finance_validation import FinanceValidationError, check_unique_name
from hashlib import sha256
import json
import re
from card_calendar import BillingRules
from card_invoices import CardInvoices


class CardEditing:
    def __init__(self, accounts):
        self.accounts = accounts

    @staticmethod
    def install(db):
        db.execute('DROP TRIGGER IF EXISTS card_initial_identity_guard')
        db.execute("""CREATE TRIGGER card_initial_identity_guard
            BEFORE UPDATE OF cents,initial_day,account_type ON accounts
            WHEN EXISTS(SELECT 1 FROM cards WHERE account_id=OLD.id)
             AND (NEW.cents IS NOT OLD.cents OR NEW.account_type IS NOT OLD.account_type
                  OR (NEW.initial_day IS NOT OLD.initial_day AND NOT EXISTS(
                      SELECT 1 FROM cards WHERE account_id=OLD.id AND id=card_edit_id())))
            BEGIN SELECT RAISE(ABORT,'Use o fluxo próprio do cartão para alterar dados financeiros.'); END""")
        db.execute('UPDATE card_schema SET version=15 WHERE id=1 AND version=14')

    @staticmethod
    def earliest(db,account_id,card_id):
        dates=[row[0] for row in db.execute("""SELECT min(day) FROM movements WHERE account_id=?
            UNION ALL SELECT min(expected_day) FROM lifecycle_entries WHERE account_id=? OR destination_id=?
            UNION ALL SELECT min(realized_day) FROM lifecycle_entries WHERE account_id=? OR destination_id=?
            UNION ALL SELECT min(day) FROM card_opening_dues WHERE card_id=?""",(account_id,account_id,account_id,account_id,account_id,card_id)) if row[0]]
        for table in ('card_recurring_series','card_fixed_series'):
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                day=db.execute('SELECT min(start) FROM '+table+' WHERE card_id=?',(card_id,)).fetchone()[0]
                if day:dates.append(day)
        return min(dates) if dates else None

    def current(self, db, identity):
        if type(identity) is not int or identity <= 0:
            raise FinanceValidationError('Selecione um cartão válido.')
        row = db.execute('''SELECT c.account_id,a.name,c.payment_account_id,c.limit_cents,
            c.closing_day,c.due_day,c.closing_policy,a.initial_day,a.cents,u.card_id IS NULL
            FROM cards c JOIN accounts a ON a.id=c.account_id
            LEFT JOIN card_payment_account_opt_out u ON u.card_id=c.id WHERE c.id=?''', (identity,)).fetchone()
        if row is None:
            raise FinanceValidationError('Cartão não encontrado.')
        return row

    def preview(self, data):
        with self.accounts.connect() as db:
            current = self.current(db, data['card_id'])
            name = data['name'].strip()
            if not 1 <= len(name) <= 80:
                raise FinanceValidationError('Informe o nome do cartão.')
            linked = data['payment_account_id']
            if type(linked) is not int or not 0<=linked<=2**63-1 or linked and not db.execute('''SELECT 1 FROM accounts a WHERE a.id=? AND a.active=1
                AND COALESCE(a.initial_day,'')<>''
                AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=a.id)''', (linked,)).fetchone():
                raise FinanceValidationError('Selecione uma conta corrente ativa com saldo inicial definido.', field='payment_account_id')
            check_unique_name(db.execute('SELECT id,name FROM accounts'),name,
                              'Já existe uma conta ou cartão com esse nome.',current[0])
            amount = data['limit']
            if not isinstance(amount,str) or not re.fullmatch(
                    r'(?:[0-9]+(?:[.,][0-9]{1,2})?|[1-9][0-9]{0,2}(?:\.[0-9]{3})+,[0-9]{1,2})',
                    amount.strip()):
                raise FinanceValidationError('Informe um limite maior ou igual a zero, como R$ 1.234,56.',field='limit')
            limit = self.accounts.parse_amount(amount)
            rules = BillingRules(data['closing_day'],data['due_day'],data['closing_policy'])
            initial_day=self.accounts.valid_day(data['initial_day']) if 'initial_day' in data else current[7]
            earliest=self.earliest(db,current[0],data['card_id'])
            if initial_day and initial_day!=current[7] and earliest and initial_day>earliest:
                from datetime import date
                raise FinanceValidationError('Data de início deve ser anterior ou igual ao primeiro registro do cartão: '+date.fromisoformat(earliest).strftime('%d/%m/%Y')+'.', field='initial_day')
            report = CardInvoices.build(db,data['card_id'])
            fields = dict(name=name,payment_account_id=linked or None,limit_cents=limit,initial_day=initial_day,
                          closing_day=rules.closing_day,due_day=rules.due_day,closing_policy=rules.on_closing_day)
            signature = sha256(json.dumps([data['card_id'],current,fields,report],sort_keys=True).encode()).hexdigest()
            return dict(signature=signature,fields=fields,available_cents=limit+report['balance_cents'],previous_initial_day=current[7],initial_cents=current[8])

    def save(self,data):
        with self.accounts.write_lock,self.accounts.mutation() as db:
            quote = self.preview(data)
            if data['expected_signature'] != quote['signature']:
                raise FinanceValidationError('O cartão mudou. Confira novamente.')
            fields=quote['fields']; context=self.accounts._context
            old=getattr(context,'card_edit_id',0); context.card_edit_id=data['card_id']
            try:
                current=self.current(db,data['card_id'])
                aid=current[0]
                db.execute('UPDATE accounts SET name=?,initial_day=? WHERE id=?',(fields['name'],fields['initial_day'],aid))
                db.execute('''UPDATE cards SET payment_account_id=?,limit_cents=?,closing_day=?,due_day=?,closing_policy=? WHERE id=?''',
                           (fields['payment_account_id'] or current[2],fields['limit_cents'],fields['closing_day'],
                            fields['due_day'],fields['closing_policy'],data['card_id']))
                if fields['payment_account_id'] is None:
                    db.execute('INSERT OR IGNORE INTO card_payment_account_opt_out VALUES(?)',(data['card_id'],))
                else:
                    db.execute('DELETE FROM card_payment_account_opt_out WHERE card_id=?',(data['card_id'],))
            finally:
                context.card_edit_id=old
            return dict(card_id=data['card_id'])
