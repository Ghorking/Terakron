"""Cadastro candidato P20A; nunca converte contas ou realiza compras/pagamentos."""
from finance_validation import FinanceValidationError, INVALID_AMOUNT, INVALID_DATE, check_unique_name
import hashlib
import json
from datetime import date
from account_dates import today_in_sao_paulo
import database_backend as sqlite3
from card_calendar import BillingRules, iso_day
from card_allocations import PurchaseProjection
from card_opening import OpeningDebtPlan
from audit_trail import AuditTrail


class Cards:
    SCHEMA_VERSION = 19

    def __init__(self, accounts):
        self.accounts = accounts

    @staticmethod
    def install(db):
        db.execute('CREATE TABLE IF NOT EXISTS card_schema(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL)')
        db.execute('INSERT OR IGNORE INTO card_schema VALUES(1,1)')
        if db.execute('SELECT version FROM card_schema WHERE id=1').fetchone() not in {
            (version,) for version in range(1, Cards.SCHEMA_VERSION + 1)
        }:
            raise FinanceValidationError('Versão de cartões não suportada.')
        db.execute('''CREATE TABLE IF NOT EXISTS cards(
            id INTEGER PRIMARY KEY,
            account_id INTEGER NOT NULL UNIQUE REFERENCES accounts(id),
            payment_account_id INTEGER NOT NULL REFERENCES accounts(id),
            limit_cents INTEGER NOT NULL CHECK(limit_cents>=0),
            closing_day INTEGER NOT NULL CHECK(closing_day BETWEEN 1 AND 31),
            due_day INTEGER NOT NULL CHECK(due_day BETWEEN 1 AND 31),
            closing_policy TEXT NOT NULL CHECK(closing_policy IN ('current','next')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK(account_id!=payment_account_id))''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_commands(
            command_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,
            card_id INTEGER NOT NULL REFERENCES cards(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_opening_dues(
            card_id INTEGER NOT NULL REFERENCES cards(id),
            day TEXT NOT NULL,cents INTEGER NOT NULL CHECK(cents>0),
            PRIMARY KEY(card_id,day))''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_payment_account_opt_out(
            card_id INTEGER PRIMARY KEY REFERENCES cards(id))''')
        for event, item in (('INSERT','NEW'),('DELETE','OLD')):
            db.execute('CREATE TRIGGER IF NOT EXISTS card_payment_account_opt_out_'+event.lower()+
                       ' BEFORE '+event+' ON card_payment_account_opt_out WHEN '+item+'.card_id!=card_edit_id()'+
                       " BEGIN SELECT RAISE(ABORT,'Confirme a edição do cartão para mudar a conta padrão.'); END")
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_payment_account_opt_out_update
            BEFORE UPDATE ON card_payment_account_opt_out
            BEGIN SELECT RAISE(ABORT,'O vínculo opcional pertence ao cartão original.'); END''')
        db.execute('UPDATE card_schema SET version=2 WHERE id=1 AND version=1')
        AuditTrail.install(db)
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_opening_insert_guard
            BEFORE INSERT ON card_opening_dues
            WHEN EXISTS(SELECT 1 FROM card_commands WHERE card_id=NEW.card_id)
              OR NEW.cents + COALESCE((SELECT SUM(cents) FROM card_opening_dues WHERE card_id=NEW.card_id),0)
                 > COALESCE((SELECT MAX(0,-a.cents) FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=NEW.card_id),0)
            BEGIN SELECT RAISE(ABORT,'O cronograma deve respeitar a dívida inicial e a confirmação original.'); END''')
        for event in ('UPDATE', 'DELETE'):
            db.execute('CREATE TRIGGER IF NOT EXISTS card_opening_guard_'+event.lower()+
                       ' BEFORE '+event+" ON card_opening_dues BEGIN SELECT RAISE(ABORT,'O saldo anterior exige revisão própria, sem alterar o histórico.'); END")
        # Até existirem os fluxos próprios de compra/pagamento, nenhum caminho
        # genérico pode contornar competência, limite ou identidade do cartão.
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_initial_identity_guard
            BEFORE UPDATE OF cents,initial_day,account_type ON accounts
            WHEN EXISTS(SELECT 1 FROM cards WHERE account_id=OLD.id)
             AND (NEW.cents IS NOT OLD.cents OR NEW.initial_day IS NOT OLD.initial_day
                  OR NEW.account_type IS NOT OLD.account_type)
            BEGIN SELECT RAISE(ABORT,'Use o fluxo próprio do cartão para alterar dados financeiros.'); END''')
        db.execute('DROP TRIGGER IF EXISTS card_rules_guard')
        db.execute('''CREATE TRIGGER card_rules_guard BEFORE UPDATE ON cards
            WHEN NOT (card_edit_id()=OLD.id AND NEW.id=OLD.id AND NEW.account_id=OLD.account_id AND NEW.created_at=OLD.created_at)
            BEGIN SELECT RAISE(ABORT,'Alteração de regras exige prévia própria do cartão.'); END''')
        for event in ('INSERT','UPDATE','DELETE'):
            checks = []
            if event != 'INSERT': checks.append('OLD.account_id')
            if event != 'DELETE': checks.append('NEW.account_id')
            condition = ' OR '.join('account_id='+field for field in checks)
            db.execute('CREATE TRIGGER IF NOT EXISTS card_movement_guard_'+event.lower()+
                       ' BEFORE '+event+' ON movements WHEN EXISTS(SELECT 1 FROM cards WHERE '+condition+
                       ") BEGIN SELECT RAISE(ABORT,'Use o fluxo próprio de compra ou pagamento do cartão.'); END")
            refs = []
            if event != 'INSERT': refs.extend(('OLD.source_id','OLD.destination_id'))
            if event != 'DELETE': refs.extend(('NEW.source_id','NEW.destination_id'))
            condition = ' OR '.join('account_id='+field for field in refs)
            db.execute('CREATE TRIGGER IF NOT EXISTS card_transfer_guard_'+event.lower()+
                       ' BEFORE '+event+' ON transfers WHEN EXISTS(SELECT 1 FROM cards WHERE '+condition+
                       ") BEGIN SELECT RAISE(ABORT,'Use o fluxo próprio de pagamento do cartão.'); END")

    def _prepare(self, data):
        if not isinstance(data, dict):
            raise FinanceValidationError('Informe os dados do cartão.')
        if 'account_id' in data:
            raise FinanceValidationError('O cartão deve criar uma conta própria, sem converter conta existente.')
        key = data.get('command_key')
        if not isinstance(key, str) or not 1 <= len(key) <= 160 or key != key.strip():
            raise FinanceValidationError('Chave de confirmação inválida.')
        name = data.get('name')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise FinanceValidationError('Informe um nome com até 80 caracteres.', field='name')
        linked = data.get('payment_account_id')
        if type(linked) is not int or not 1 <= linked <= 2**63-1:
            raise FinanceValidationError('Selecione a conta para pagamento.', field='payment_account_id')
        try:
            limit = self.accounts.parse_amount(data.get('limit'))
        except (ValueError, TypeError):
            raise FinanceValidationError(INVALID_AMOUNT, field='limit') from None
        if limit < 0:
            raise FinanceValidationError('O limite não pode ser negativo.', field='limit')
        try:
            initial = self.accounts.parse_amount(data.get('initial_balance'))
        except (ValueError, TypeError):
            raise FinanceValidationError(INVALID_AMOUNT, field='initial_balance') from None
        try:
            raw_day = data.get('initial_day')
            day = self.accounts.valid_day(raw_day) if raw_day is not None else (
                today_in_sao_paulo().isoformat() if initial else None)
        except (ValueError, TypeError):
            raise FinanceValidationError(INVALID_DATE, field='initial_day') from None
        opening = OpeningDebtPlan.prepare(initial, day, data.get('opening_dues', []))
        rules = BillingRules(data.get('closing_day'), data.get('due_day'), data.get('closing_policy'))
        payload = dict(name=name.strip(), payment_account_id=linked, limit_cents=limit,
                       initial_cents=initial, initial_day=day, closing_day=rules.closing_day,
                       due_day=rules.due_day, closing_policy=rules.on_closing_day)
        # Chaves v1 sem cronograma continuam idênticas após migração.
        if opening.dues:
            payload['opening_dues'] = [dict(day=row.day, cents=row.cents) for row in opening.dues]
        if 'registration_members' in data:
            from card_members import CardMembers
            payload['registration_members']=CardMembers.registration(data['registration_members'])
        return key,payload,opening

    def preview_registration(self,data):
        _,payload,opening=self._prepare(data)
        with self.accounts.connect() as db:
            account=db.execute('SELECT active,initial_day FROM accounts WHERE id=?',(payload['payment_account_id'],)).fetchone()
            if not account or not account[0] or not account[1]:raise FinanceValidationError('Selecione uma conta ativa com saldo inicial definido.', field='payment_account_id')
            if db.execute('SELECT 1 FROM cards WHERE account_id=?',(payload['payment_account_id'],)).fetchone():raise FinanceValidationError('Outro cartão não pode ser conta de pagamento.')
            check_unique_name(db.execute('SELECT id,name FROM accounts'),payload['name'],
                              'Já existe uma conta ou cartão com esse nome.')
            rules = BillingRules(payload['closing_day'], payload['due_day'], payload['closing_policy'])
            day = payload['initial_day']
            first_purchase_due = rules.cycle_for(iso_day(day)).due.isoformat() if day else None
            return dict(preview_only=True,signature=hashlib.sha256(json.dumps([payload,account],sort_keys=True).encode()).hexdigest(),
                initial_cents=payload['initial_cents'],limit_cents=payload['limit_cents'],
                first_purchase_due=first_purchase_due,opening=self.opening_response(opening))

    def create(self,data):
        key,payload,opening=self._prepare(data)
        initial=payload['initial_cents'];day=payload['initial_day'];linked=payload['payment_account_id']
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        with self.accounts.write_lock, self.accounts.mutation() as db:
            previous = db.execute('SELECT payload_hash,card_id FROM card_commands WHERE command_key=?', (key,)).fetchone()
            if previous:
                if previous[0] != digest:
                    raise FinanceValidationError('Esta confirmação já foi usada com outros dados.')
                return dict(card_id=previous[1], replayed=True)
            if data.get('expected_signature') is not None and data['expected_signature']!=self.preview_registration(data)['signature']:
                raise FinanceValidationError('Prévia do cadastro mudou; confira novamente.')
            account = db.execute('SELECT active,initial_day FROM accounts WHERE id=?', (linked,)).fetchone()
            if not account or not account[0]:
                raise FinanceValidationError('Selecione uma conta de pagamento ativa.')
            if db.execute('SELECT 1 FROM cards WHERE account_id=?', (linked,)).fetchone():
                raise FinanceValidationError('A conta de pagamento não pode ser outro cartão.')
            if data.get('expected_signature') is None:
                check_unique_name(db.execute('SELECT id,name FROM accounts'),payload['name'],
                                  'Já existe uma conta ou cartão com esse nome.')
            # Inicialização do cartão não é pagamento; a conta bancária não sofre débito.
            try:
                aid = db.execute('INSERT INTO accounts(name,cents,initial_day,account_type) VALUES(?,?,?,?)',
                                 (payload['name'], initial, day, 'other')).lastrowid
            except sqlite3.IntegrityError:
                raise FinanceValidationError('Já existe uma conta com esse nome; nenhuma conta foi convertida.') from None
            cid = db.execute('''INSERT INTO cards(account_id,payment_account_id,limit_cents,
                                 closing_day,due_day,closing_policy) VALUES(?,?,?,?,?,?)''',
                             (aid, linked, payload['limit_cents'], payload['closing_day'], payload['due_day'], payload['closing_policy'])).lastrowid
            for due in opening.dues:
                db.execute('INSERT INTO card_opening_dues(card_id,day,cents) VALUES(?,?,?)', (cid,due.day,due.cents))
            db.execute('INSERT INTO card_commands(command_key,payload_hash,card_id) VALUES(?,?,?)', (key, digest, cid))
            from card_members import CardMembers
            if 'registration_members' in payload:
                CardMembers.register_initial(db,cid,payload['registration_members'])
            elif CardMembers.enabled(db):CardMembers.default(db,cid)
            return dict(card_id=cid, replayed=False)

    def opening_plan(self, card_id):
        if type(card_id) is not int or not 1 <= card_id <= 2**63-1:
            raise FinanceValidationError('Selecione um cartão válido.')
        with self.accounts.connect() as db:
            row = db.execute('SELECT a.cents,a.initial_day FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=?', (card_id,)).fetchone()
            if not row:
                raise FinanceValidationError('Cartão não encontrado.')
            dues = [dict(day=day,cents=cents) for day,cents in db.execute('SELECT day,cents FROM card_opening_dues WHERE card_id=? ORDER BY day',(card_id,))]
        plan = OpeningDebtPlan.prepare(row[0], row[1], dues)
        return dict(card_id=card_id,**self.opening_response(plan))

    @staticmethod
    def opening_response(plan):
        return dict(debt_cents=plan.debt_cents,credit_cents=plan.credit_cents,
                    unallocated_cents=plan.unallocated_cents,budget_cents=plan.budget_cents,
                    projection_complete=plan.projection_complete,
                    dues=[dict(day=row.day,cents=row.cents,overdue_at_opening=row.overdue_at_opening) for row in plan.dues])

    def preview_opening(self, data):
        if not isinstance(data, dict):
            raise FinanceValidationError('Informe os dados do saldo anterior.')
        initial = self.accounts.parse_amount(data.get('initial_balance'))
        day = self.accounts.valid_day(data.get('initial_day'))
        plan = OpeningDebtPlan.prepare(initial,day,data.get('opening_dues',[]))
        return dict(preview_only=True,initial_cents=initial,initial_day=day,**self.opening_response(plan))

    def list(self):
        with self.accounts.connect() as db:
            return [dict(id=row[0], account_id=row[1], payment_account_id=row[2],
                         limit_cents=row[3], closing_day=row[4], due_day=row[5],
                         closing_policy=row[6], name=row[7], active=bool(row[8]),initial_day=row[9],
                         first_purchase_due=BillingRules(row[4],row[5],row[6]).cycle_for(iso_day(row[9])).due.isoformat()
                         if row[9] else None)
                    for row in db.execute('''SELECT c.id,c.account_id,
                        CASE WHEN u.card_id IS NULL THEN c.payment_account_id END,c.limit_cents,
                        c.closing_day,c.due_day,c.closing_policy,a.name,a.active,a.initial_day
                        FROM cards c JOIN accounts a ON a.id=c.account_id
                        LEFT JOIN card_payment_account_opt_out u ON u.card_id=c.id ORDER BY c.id''')]

    def preview_purchase(self, data):
        """Calendário consultivo; não reserva limite, realiza ou cria compra."""
        if not isinstance(data, dict) or type(data.get('card_id')) is not int:
            raise FinanceValidationError('Selecione um cartão válido.')
        cid = data['card_id']
        if not 1 <= cid <= 2**63-1:
            raise FinanceValidationError('Selecione um cartão válido.')
        purchased = iso_day(data.get('purchased')).isoformat()
        cents = self.accounts.parse_amount(data.get('amount'))
        category = data.get('category_id')
        if category is not None and (type(category) is not int or not 1 <= category <= 2**63-1):
            raise FinanceValidationError('Categoria inválida.', field='category_id')
        with self.accounts.connect() as db:
            card = db.execute('''SELECT c.closing_day,c.due_day,c.closing_policy,CASE WHEN a.cents<>0 THEN a.initial_day END,a.active
                FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=?''', (cid,)).fetchone()
            if not card or not card[4]:
                raise FinanceValidationError('Selecione um cartão ativo.')
            if card[3] and purchased < card[3]:
                raise FinanceValidationError('A compra não pode anteceder a data inicial do cartão.')
            self.accounts.check_category(db, category, 'expense')
        projection = PurchaseProjection.prepare('preview', purchased, cents, data.get('installments'),
                                               BillingRules(card[0], card[1], card[2]), category)
        return dict(preview_only=True, card_id=cid, total_cents=cents,
                    budget_basis='installment_invoice_due_month',
                    allocations=[dict(number=row.number,count=row.count,cents=row.cents,
                                      closing=row.closing,due=row.due,month=row.month,category_id=row.category_id)
                                 for row in projection.allocations])

