from finance_validation import FinanceValidationError, FUTURE_REALIZED, INVALID_AMOUNT, INVALID_DATE, POSITIVE_AMOUNT, check_unique_name
from account_dates import has_zero_card_opening, initial_date_error, initial_date_error_for, today_in_sao_paulo
"""Controle financeiro local; leitor XLSX e proteção XML em vendor/."""
import argparse
import json
import re
import secrets
import database_backend as sqlite3
import webbrowser
from contextlib import contextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote
from storage_safety import BackupManager, DatabaseLock
from threading import RLock, local
from http.cookies import SimpleCookie
from authentication import Auth, AuthenticationError, RateLimitError
from transfers import Transfers
from budgets import Budgets
from reversals import Reversals
from balance_safety import BalanceSafety
from statement_filters import filter_statement
from payment_methods import PaymentMethods
from contacts import Contacts
from recurrences import Recurrences
from transfer_recurrences import TransferRecurrences
from file_imports import Imports
from account_types import AccountTypes
from statement_export import StatementExport
from interchange_export import InterchangeExport
from attachments import Attachments
from occurrence_cancellations import OccurrenceCancellations
from category_schema import check_category_name, migrate_category_tree
from projections import Projections
from audit_trail import AuditTrail
from occurrence_dates import OccurrenceDates
from entry_lifecycle import EntryLifecycle
from occurrence_lifecycle import OccurrenceLifecycle
from recurrence_programming import RecurrenceProgramming
from card_credits import CardCredits
from card_api import CardAPI

ROOT = Path(__file__).resolve().parent


class Accounts:
    TYPES = AccountTypes.DEFAULTS
    def __init__(self, path, *, enable_cards=False):
        if type(enable_cards) is not bool:raise ValueError('Configuração de cartões inválida.')
        self.cards_enabled=enable_cards
        self.path = path
        self.backups = BackupManager(path, path.parent.parent / 'backups' / 'automaticos')
        self.write_lock = RLock()
        self._context=local()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.backups.create('inicializacao')
        with self.connect() as db:
            AuditTrail.remove(db)
            db.execute('CREATE TABLE IF NOT EXISTS export_identity(id INTEGER PRIMARY KEY CHECK(id=1),value TEXT NOT NULL)')
            db.execute('INSERT OR IGNORE INTO export_identity(id,value) VALUES(1,?)',(secrets.token_hex(16),))
            AccountTypes.migrate(db)
            db.execute('CREATE TABLE IF NOT EXISTS accounts (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, cents INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
            db.execute('CREATE TABLE IF NOT EXISTS movements (id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id), description TEXT NOT NULL, day TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents != 0), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
            db.execute('CREATE INDEX IF NOT EXISTS movements_account ON movements(account_id)')
            if 'initial_day' not in [r[1] for r in db.execute('PRAGMA table_info(accounts)')]:
                db.execute('ALTER TABLE accounts ADD COLUMN initial_day TEXT')
            if 'account_type' not in [r[1] for r in db.execute('PRAGMA table_info(accounts)')]:
                db.execute("ALTER TABLE accounts ADD COLUMN account_type TEXT NOT NULL DEFAULT 'unclassified'")
            if 'active' not in {r[1] for r in db.execute('PRAGMA table_info(accounts)')}:
                db.execute('ALTER TABLE accounts ADD COLUMN active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))')
            db.execute("CREATE TABLE IF NOT EXISTS categories (id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE, kind TEXT NOT NULL CHECK(kind IN ('income','expense')), UNIQUE(name,kind))")
            category_columns={r[1] for r in db.execute('PRAGMA table_info(categories)')}
            if 'parent_id' not in category_columns:
                db.execute('ALTER TABLE categories ADD COLUMN parent_id INTEGER REFERENCES categories(id)')
            if 'archived' not in category_columns:
                db.execute('ALTER TABLE categories ADD COLUMN archived INTEGER NOT NULL DEFAULT 0')
            if 'category_id' not in [r[1] for r in db.execute('PRAGMA table_info(movements)')]:
                db.execute('ALTER TABLE movements ADD COLUMN category_id INTEGER REFERENCES categories(id)')
            if 'deleted' not in [r[1] for r in db.execute('PRAGMA table_info(movements)')]:
                db.execute('ALTER TABLE movements ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0')
            db.execute('CREATE TABLE IF NOT EXISTS transfers (id INTEGER PRIMARY KEY,source_id INTEGER NOT NULL REFERENCES accounts(id),destination_id INTEGER NOT NULL REFERENCES accounts(id),cents INTEGER NOT NULL CHECK(cents>0),day TEXT NOT NULL,description TEXT NOT NULL,deleted INTEGER NOT NULL DEFAULT 0,CHECK(source_id!=destination_id))')
            if 'transfer_id' not in [r[1] for r in db.execute('PRAGMA table_info(movements)')]:
                db.execute('ALTER TABLE movements ADD COLUMN transfer_id INTEGER REFERENCES transfers(id)')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS transfer_leg ON movements(transfer_id,account_id) WHERE transfer_id IS NOT NULL')
            Attachments.migrate(db)
            db.execute('CREATE TABLE IF NOT EXISTS budgets(month TEXT NOT NULL,category_id INTEGER NOT NULL REFERENCES categories(id),cents INTEGER NOT NULL CHECK(cents>=0),PRIMARY KEY(month,category_id))')
            Budgets.install(db)
            new_methods=not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='payment_methods'").fetchone()
            db.execute('CREATE TABLE IF NOT EXISTS payment_methods(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE COLLATE NOCASE)')
            if 'archived' not in {row[1] for row in db.execute('PRAGMA table_info(payment_methods)')}:
                db.execute('ALTER TABLE payment_methods ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN(0,1))')
            if new_methods:
                db.executemany('INSERT INTO payment_methods(name) VALUES (?)',[(name,) for name in PaymentMethods.DEFAULTS])
            PaymentMethods.archive_credit_card_default(db)
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='payment_method_kinds'").fetchone():
                db.execute("CREATE TABLE payment_method_kinds(method_id INTEGER NOT NULL REFERENCES payment_methods(id),kind TEXT NOT NULL CHECK(kind IN ('income','expense','transfer')),PRIMARY KEY(method_id,kind))")
                # Elegibilidade inicial ampla preserva os meios e vínculos existentes.
                # A separação será configurada explicitamente pelo usuário.
                db.execute("INSERT INTO payment_method_kinds(method_id,kind) SELECT p.id,k.kind FROM payment_methods p CROSS JOIN (SELECT 'income' AS kind UNION ALL SELECT 'expense' UNION ALL SELECT 'transfer') k")
            for table in ('movements','transfers'):
                if 'payment_method_id' not in {r[1] for r in db.execute(f'PRAGMA table_info({table})')}:
                    db.execute(f'ALTER TABLE {table} ADD COLUMN payment_method_id INTEGER REFERENCES payment_methods(id)')
            db.execute('CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE COLLATE NOCASE)')
            Contacts.migrate(db)
            if 'contact_id' not in {r[1] for r in db.execute('PRAGMA table_info(movements)')}:
                db.execute('ALTER TABLE movements ADD COLUMN contact_id INTEGER REFERENCES contacts(id)')
            db.execute('CREATE TABLE IF NOT EXISTS recurrences(id INTEGER PRIMARY KEY,account_id INTEGER NOT NULL REFERENCES accounts(id),description TEXT NOT NULL,start TEXT NOT NULL,kind TEXT NOT NULL,cents INTEGER NOT NULL,category_id INTEGER REFERENCES categories(id),payment_method_id INTEGER REFERENCES payment_methods(id),contact_id INTEGER REFERENCES contacts(id),frequency TEXT NOT NULL,interval INTEGER NOT NULL,count INTEGER,active INTEGER NOT NULL DEFAULT 1)')
            db.execute('CREATE TABLE IF NOT EXISTS recurrence_revisions(recurrence_id INTEGER NOT NULL REFERENCES recurrences(id),from_number INTEGER NOT NULL CHECK(from_number>1),effective_day TEXT NOT NULL,account_id INTEGER NOT NULL REFERENCES accounts(id),description TEXT NOT NULL,kind TEXT NOT NULL,cents INTEGER NOT NULL,category_id INTEGER REFERENCES categories(id),payment_method_id INTEGER REFERENCES payment_methods(id),contact_id INTEGER REFERENCES contacts(id),PRIMARY KEY(recurrence_id,from_number))')
            db.execute('CREATE TABLE IF NOT EXISTS transfer_recurrences(id INTEGER PRIMARY KEY,source_id INTEGER NOT NULL REFERENCES accounts(id),destination_id INTEGER NOT NULL REFERENCES accounts(id),description TEXT NOT NULL,start TEXT NOT NULL,cents INTEGER NOT NULL,payment_method_id INTEGER REFERENCES payment_methods(id),frequency TEXT NOT NULL,interval INTEGER NOT NULL,count INTEGER,active INTEGER NOT NULL DEFAULT 1)')
            db.execute('CREATE TABLE IF NOT EXISTS transfer_recurrence_revisions(recurrence_id INTEGER NOT NULL REFERENCES transfer_recurrences(id),from_number INTEGER NOT NULL,effective_day TEXT NOT NULL,source_id INTEGER NOT NULL REFERENCES accounts(id),destination_id INTEGER NOT NULL REFERENCES accounts(id),description TEXT NOT NULL,cents INTEGER NOT NULL,payment_method_id INTEGER REFERENCES payment_methods(id),PRIMARY KEY(recurrence_id,from_number))')
            if 'transfer_recurrence_id' not in {r[1] for r in db.execute('PRAGMA table_info(transfers)')}:
                db.execute('ALTER TABLE transfers ADD COLUMN transfer_recurrence_id INTEGER REFERENCES transfer_recurrences(id)')
                db.execute('ALTER TABLE transfers ADD COLUMN occurrence_number INTEGER')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS transfer_recurrence_occurrence ON transfers(transfer_recurrence_id,occurrence_number) WHERE transfer_recurrence_id IS NOT NULL')
            columns={r[1] for r in db.execute('PRAGMA table_info(movements)')}
            if 'recurrence_id' not in columns:db.execute('ALTER TABLE movements ADD COLUMN recurrence_id INTEGER REFERENCES recurrences(id)')
            if 'occurrence_number' not in columns:db.execute('ALTER TABLE movements ADD COLUMN occurrence_number INTEGER')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS recurrence_occurrence ON movements(recurrence_id,occurrence_number) WHERE recurrence_id IS NOT NULL')
            db.execute('CREATE TABLE IF NOT EXISTS import_batches(id TEXT PRIMARY KEY,session_hash TEXT NOT NULL,source TEXT NOT NULL,filename TEXT NOT NULL,file_hash TEXT NOT NULL,result TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
            db.execute('CREATE TABLE IF NOT EXISTS import_records(batch_id TEXT NOT NULL REFERENCES import_batches(id),line INTEGER NOT NULL,kind TEXT NOT NULL,record_id INTEGER NOT NULL,source TEXT NOT NULL,external_id TEXT,fingerprint TEXT NOT NULL,PRIMARY KEY(batch_id,line))')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS import_external_id ON import_records(source,external_id) WHERE external_id IS NOT NULL')
            from spreadsheet_import import SpreadsheetImport
            SpreadsheetImport.migrate_identifiers(db)
        migrate_category_tree(self.path)
        with self.connect() as db:
            from category_scope import CategoryScope
            CategoryScope.install(db)
            OccurrenceDates.migrate(db)
            OccurrenceCancellations.migrate(db)
            EntryLifecycle.install(db)
            OccurrenceLifecycle.install(db)
            Reversals.install(db)
            RecurrenceProgramming.install(db)
            if enable_cards:
                CardCredits.install(db)
                from card_purchase_edits import CardPurchaseEdits
                CardPurchaseEdits.install(db)
            AuditTrail.install(db)
        self.audit=AuditTrail(self)
        self.occurrence_dates=OccurrenceDates(self)
        self.occurrence_cancellations=OccurrenceCancellations(self)
        self.recurrences=Recurrences(self)
        self.transfer_recurrences=TransferRecurrences(self)
        self.transfers=Transfers(self)
        self.budgets=Budgets(self)
        self.reversals=Reversals(self)
        self.payment_methods=PaymentMethods(self)
        self.contacts=Contacts(self)
        self.account_types=AccountTypes(self)
        self.attachments=Attachments(self)
        self.entry_lifecycle=EntryLifecycle(self)
        self.occurrence_lifecycle=OccurrenceLifecycle(self)
        self.recurrence_programming=RecurrenceProgramming(self)

    @contextmanager
    def connect(self):
        shared=getattr(self._context,'db',None)
        if shared is not None:
            yield shared
            return
        db = sqlite3.connect(self.path)
        AuditTrail.register(db,self._context)
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def mutation(self):
        db=sqlite3.connect(self.path)
        AuditTrail.register(db,self._context)
        db.execute('PRAGMA foreign_keys=ON')
        try:
            db.execute('BEGIN IMMEDIATE')
            self._context.db=db
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            self._context.db=None
            db.close()

    def list(self):
        with self.connect() as db:
            rows=[dict(id=r[0], name=r[1], initial_cents=r[2], cents=r[3], initial_day=r[4], account_type=r[5],active=bool(r[6])) for r in db.execute('SELECT a.id,a.name,a.cents,a.cents+COALESCE(SUM(m.cents),0),a.initial_day,a.account_type,a.active FROM accounts a LEFT JOIN movements m ON m.account_id=a.id AND m.deleted=0 GROUP BY a.id ORDER BY a.name COLLATE NOCASE')]
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cards'").fetchone():
                identities=dict(db.execute('SELECT account_id,id FROM cards'))
                for row in rows:
                    if row['id'] in identities:row['card_id']=identities[row['id']]
            return rows

    @staticmethod
    def check_initial_day(db,account_id,day):
        first=db.execute('SELECT MIN(day) FROM (SELECT day FROM movements WHERE account_id=? UNION ALL SELECT start AS day FROM recurrences WHERE account_id=? UNION ALL SELECT effective_day AS day FROM recurrence_revisions WHERE account_id=?)',(account_id,account_id,account_id)).fetchone()[0]
        moved=OccurrenceDates.earliest(db,account_id)
        if moved and (not first or moved<first):first=moved
        programmed=RecurrenceProgramming(None).earliest(db,account_id)
        if programmed and (not first or programmed<first):first=programmed
        for table,field in (('transfer_recurrences','start'),('transfer_recurrence_revisions','effective_day')):
            value=db.execute(f'SELECT MIN({field}) FROM {table} WHERE source_id=? OR destination_id=?',(account_id,account_id)).fetchone()[0]
            if value and (not first or value<first):first=value
        if first and day>first:
            first_label = date.fromisoformat(first).strftime('%d/%m/%Y')
            raise FinanceValidationError(
                f'A data inicial deve ser anterior ou igual a {first_label}, a data do primeiro lançamento ou recorrência.',
                field='initial_day')

    def edit_account(self,data):
        aid=data.get('account_id');name=data.get('name')
        if type(aid) is not int:raise ValueError('Conta inválida.')
        if not isinstance(name,str) or not 1<=len(name.strip())<=80:raise ValueError('Informe um nome com até 80 caracteres.')
        amount=self.parse_amount(data.get('amount'));day=self.valid_day(data.get('initial_day'))
        kind=self.validate_type(data.get('account_type'))
        with self.write_lock, self.connect() as db:
            if not db.execute('SELECT 1 FROM accounts WHERE id=?',(aid,)).fetchone():raise ValueError('Conta não encontrada.')
            check_unique_name(db.execute('SELECT id,name FROM accounts'),name.strip(),
                              'Já existe uma conta ou cartão com esse nome.',aid)
            self.check_initial_day(db,aid,day)
            db.execute('UPDATE accounts SET name=?,cents=?,initial_day=?,account_type=? WHERE id=?',(name.strip(),amount,day,kind,aid))

    def set_active(self,data):
        aid=data.get('account_id');active=data.get('active')
        if type(aid) is not int or type(active) is not bool:raise ValueError('Conta ou situação inválida.')
        with self.connect() as db:
            if db.execute('UPDATE accounts SET active=? WHERE id=?',(int(active),aid)).rowcount!=1:raise ValueError('Conta não encontrada.')

    def validate_type(self,value):
        return self.account_types.validate(value)

    def set_type(self,data):
        value=self.validate_type(data.get('account_type'))
        account_id=data.get('account_id')
        if type(account_id) is not int:
            raise ValueError('Conta inválida.')
        with self.connect() as db:
            if db.execute('UPDATE accounts SET account_type=? WHERE id=?',(value,account_id)).rowcount!=1:
                raise ValueError('Conta não encontrada.')

    def movements(self, deleted=False):
        with self.connect() as db:
            return self.annotate_cards(self.reversals.annotate([dict(id=r[0], account=r[1], description=r[2], day=r[3], cents=r[4], account_id=r[5], category=r[6] or 'Sem categoria', category_id=r[7],transfer_id=r[8],payment_method_id=r[9],contact_id=r[10],recurrence_id=r[11],occurrence_number=r[12],recurrence_count=r[13],transfer_recurrence_id=r[14],transfer_occurrence_number=r[15],transfer_recurrence_count=r[16],kind='transfer' if r[8] else ('income' if r[4]>0 else 'expense')) for r in db.execute('SELECT m.id,a.name,m.description,m.day,m.cents,a.id,c.name,m.category_id,m.transfer_id,m.payment_method_id,m.contact_id,m.recurrence_id,m.occurrence_number,r.count,t.transfer_recurrence_id,t.occurrence_number,tr.count FROM movements m JOIN accounts a ON a.id=m.account_id LEFT JOIN categories c ON c.id=m.category_id LEFT JOIN recurrences r ON r.id=m.recurrence_id LEFT JOIN transfers t ON t.id=m.transfer_id LEFT JOIN transfer_recurrences tr ON tr.id=t.transfer_recurrence_id WHERE m.deleted=? ORDER BY m.day DESC,m.id DESC', (int(deleted),))]))

    def annotate_cards(self,rows):
        if not rows:return rows
        transfer_ids={row.get('transfer_id') for row in rows}
        transfer_ids.discard(None)
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cards'").fetchone():return rows
            accounts=dict(db.execute('SELECT account_id,id FROM cards'))
            transfers = {}
            if transfer_ids:
                transfers=dict(db.execute('''SELECT t.id,c.id FROM json_each(?) wanted
                    CROSS JOIN transfers t ON t.id=wanted.value
                    JOIN cards c ON c.account_id=t.source_id OR c.account_id=t.destination_id''',
                    (json.dumps(sorted(transfer_ids)),)))
        for row in rows:
            cid=accounts.get(row.get('account_id')) or transfers.get(row.get('transfer_id'))
            if cid:row['card_id']=cid
        return rows

    @staticmethod
    def guard_transfer(db,movement_id):
        row=db.execute('SELECT transfer_id FROM movements WHERE id=?',(movement_id,)).fetchone()
        if row and row[0] is not None:
            raise ValueError('Use as ações da transferência para alterar as duas contas juntas.')

    @staticmethod
    def valid_day(value):
        try:
            day = date.fromisoformat(value)
        except (ValueError, TypeError):
            raise FinanceValidationError(INVALID_DATE, field='day') from None
        if day > today_in_sao_paulo():
            raise FinanceValidationError(FUTURE_REALIZED, field='day')
        return day.isoformat()

    def set_initial_day(self, data):
        day = self.valid_day(data.get('day'))
        with self.connect() as db:
            if not db.execute('SELECT 1 FROM accounts WHERE id=?', (data.get('account_id'),)).fetchone():
                raise ValueError('Conta inválida.')
            self.check_initial_day(db,data['account_id'],day)
            db.execute('UPDATE accounts SET initial_day=? WHERE id=?', (day,data['account_id']))

    def categories(self):
        with self.connect() as db:
            from category_scope import CategoryScope
            shared=CategoryScope.shared_ids(db)
            return [dict(id=r[0],name=r[1],kind=r[2],parent_id=r[3],archived=bool(r[4]),
                kinds=['income','expense'] if (r[3] or r[0]) in shared else [r[2]],
                scope='both' if (r[3] or r[0]) in shared else r[2],
                label=(r[5]+' / ' if r[5] else '')+r[1],unavailable=bool(r[4] or r[6]))
                for r in db.execute('SELECT c.id,c.name,c.kind,c.parent_id,c.archived,p.name,COALESCE(p.archived,0) FROM categories c LEFT JOIN categories p ON p.id=c.parent_id ORDER BY c.kind,COALESCE(p.name,c.name),c.parent_id IS NOT NULL,c.name')]


    def validate_parent(self,db,parent_id,kind,category_id=None):
        if parent_id is None:
            return
        if type(parent_id) is not int or parent_id==category_id:
            raise ValueError('Categoria principal inválida.')
        parent=db.execute('SELECT kind,parent_id,archived FROM categories WHERE id=?',(parent_id,)).fetchone()
        if not parent or parent[0]!=kind or parent[1] is not None or parent[2]:
            raise ValueError('Selecione uma categoria principal ativa do mesmo tipo.')
        if category_id and db.execute('SELECT 1 FROM categories WHERE parent_id=?',(category_id,)).fetchone():
            raise ValueError('Uma categoria com subcategorias não pode virar subcategoria.')
        if category_id and db.execute('''SELECT 1 FROM budgets WHERE category_id=?
                UNION ALL SELECT 1 FROM budget_defaults WHERE category_id=? LIMIT 1''',
                (category_id,category_id)).fetchone():
            raise FinanceValidationError('Uma categoria com meta de orçamento não pode virar subcategoria.',
                                         field='parent_id')

    def create_category(self,data):
        name,kind=data.get('name'),data.get('kind')
        if not isinstance(name,str) or not 1 <= len(name.strip()) <= 80 or kind not in ('income','expense','both'):
            raise ValueError('Informe nome e tipo da categoria.')
        name = name.strip()
        parent_id = data.get('parent_id')
        scope=kind
        with self.write_lock, self.connect() as db:
            from category_scope import CategoryScope
            if parent_id is not None:
                allowed=CategoryScope.kinds(db,parent_id)
                requested={'income','expense'} if scope=='both' else {scope}
                if not requested <= set(allowed):
                    raise FinanceValidationError('Selecione uma categoria principal da mesma abrangência.')
                kind=db.execute('SELECT kind FROM categories WHERE id=?',(parent_id,)).fetchone()[0]
            else:
                kind='expense' if scope=='both' else scope
            self.validate_parent(db,parent_id,kind)
            check_category_name(db,name,scope,parent_id)
            identity=db.execute('INSERT INTO categories(id,name,kind,parent_id) VALUES (?,?,?,?)',
                              (self.next_category_id(db),name,kind,parent_id)).lastrowid
            if parent_id is None:CategoryScope.set(db,identity,scope)
            return identity

    @staticmethod
    def next_category_id(db):
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('category_merges','category_deletions')")}
        if not tables:
            return None
        recent_ids = [db.execute('SELECT max(id) FROM categories').fetchone()[0] or 0]
        for table in tables:
            recent_ids.append(db.execute(f'SELECT max(source_id) FROM {table}').fetchone()[0] or 0)
        return max(recent_ids) + 1

    def edit_category(self,data):
        name=data.get('name')
        if not isinstance(name,str) or not 1<=len(name.strip())<=80 or type(data.get('category_id')) is not int:
            raise ValueError('Informe uma categoria e nome válidos.')
        name = name.strip()
        with self.write_lock, self.connect() as db:
            row=db.execute('SELECT kind,parent_id,name FROM categories WHERE id=?',(data['category_id'],)).fetchone()
            if not row:
                raise ValueError('Categoria não encontrada.')
            parent_id=data.get('parent_id',row[1])
            if parent_id is not None and type(parent_id) is not int:
                raise ValueError('Categoria principal inválida.')
            if parent_id!=row[1]:
                from category_scope import CategoryScope
                if parent_id is not None and not set(CategoryScope.kinds(db,data['category_id']))<=set(CategoryScope.kinds(db,parent_id)):
                    raise FinanceValidationError('A nova categoria principal precisa aceitar as naturezas do histórico.')
                self.validate_parent(db,parent_id,row[0],data['category_id'])
            if name!=row[2] or parent_id!=row[1]:
                check_category_name(db,name,row[0],parent_id,data['category_id'])
            if 'kind' in data:
                check_category_name(db,name,data['kind'],parent_id,data['category_id'])
                from category_scope import CategoryScope
                CategoryScope.set(db,data['category_id'],data['kind'])
            db.execute('UPDATE categories SET name=?,parent_id=? WHERE id=?',(name,parent_id,data['category_id']))

    def archive_category(self,data):
        if type(data.get('category_id')) is not int or type(data.get('archived')) is not bool:
            raise ValueError('Ação inválida.')
        with self.connect() as db:
            row=db.execute('SELECT parent_id FROM categories WHERE id=?',(data['category_id'],)).fetchone()
            if not row:
                raise ValueError('Categoria não encontrada.')
            if not data['archived'] and row[0] is not None and db.execute('SELECT archived FROM categories WHERE id=?',(row[0],)).fetchone()[0]:
                raise ValueError('Reative primeiro a categoria principal.')
            db.execute('UPDATE categories SET archived=? WHERE id=?',(int(data['archived']),data['category_id']))

    def seed_categories(self):
        defaults={'expense':['Alimentação','Moradia','Transporte','Saúde','Educação','Lazer','Impostos e taxas','Outras despesas'],'income':['Salário','Aposentadoria','Aluguel recebido','Rendimentos','Outras receitas']}
        with self.connect() as db:
            for kind,names in defaults.items():
                for name in names:
                    db.execute('INSERT OR IGNORE INTO categories(id,name,kind) VALUES (?,?,?)',(self.next_category_id(db),name,kind))

    def check_category(self,db,category_id,kind,current_id=None):
        if category_id is not None:
            if type(category_id) is not int:
                raise FinanceValidationError('Categoria inválida.', field='category_id')
            row=db.execute('SELECT c.archived,COALESCE(p.archived,0) FROM categories c LEFT JOIN categories p ON p.id=c.parent_id WHERE c.id=?',(category_id,)).fetchone()
            from category_scope import CategoryScope
            if not row or kind not in CategoryScope.kinds(db,category_id):
                raise FinanceValidationError('Selecione uma categoria do mesmo tipo do lançamento.', field='category_id')
            if (row[0] or row[1]) and category_id!=current_id:
                raise FinanceValidationError('Essa categoria está arquivada. Escolha uma categoria ativa.', field='category_id')

    def categorize(self,data):
        with self.connect() as db:
            self.guard_transfer(db,data.get('movement_id'))
            row=db.execute('SELECT cents,category_id FROM movements WHERE id=?',(data.get('movement_id'),)).fetchone()
            if not row:
                raise ValueError('Lançamento inválido.')
            self.check_category(db,data.get('category_id'),'income' if row[0]>0 else 'expense',row[1])
            db.execute('UPDATE movements SET category_id=? WHERE id=?',(data.get('category_id'),data['movement_id']))

    def statement(self, account_id=None):
        accounts=[a for a in self.list() if account_id is None or a['id']==account_id]
        ids={a['id'] for a in accounts}
        pending=any(not a['initial_day'] for a in accounts)
        rows=[dict(r,opening=False) for r in self.movements() if r['account_id'] in ids]
        with self.connect() as db:
            states={(('t',r[1]) if r[1] else ('m',r[0])):r[2] for r in db.execute('SELECT movement_id,transfer_id,state FROM lifecycle_entries WHERE realized_day IS NOT NULL AND deleted=0')}
        for row in rows:
            row['lifecycle_state']=states.get(('t',row['transfer_id']) if row.get('transfer_id') else ('m',row['id']),2)
        for a in accounts:
            if a['initial_day']:
                rows.append(dict(id=0,account_id=a['id'],account=a['name'],description='Saldo inicial',day=a['initial_day'],cents=a['initial_cents'],category='—',opening=True))
        rows.sort(key=lambda r:(r['day'],0 if r['opening'] else 1,r['id'],r['account_id']))
        balance=0
        for i,row in enumerate(rows):
            balance+=row['cents']
            row['balance']=None if pending else balance
            row['closing']=i==len(rows)-1 or rows[i+1]['day']!=row['day']
        return dict(pending=pending,rows=rows)

    def change_deleted(self,data):
        with self.connect() as db:
            self.guard_transfer(db,data.get('movement_id'))
            row=db.execute('SELECT m.day,a.initial_day FROM movements m JOIN accounts a ON a.id=m.account_id WHERE m.id=?',(data.get('movement_id'),)).fetchone()
            if not row:
                raise ValueError('Lançamento inválido.')
            deleted=data.get('deleted')
            if type(deleted) is not bool:
                raise ValueError('Ação inválida.')
            if not deleted and row[1] and row[0]<row[1]:
                raise ValueError('Ajuste a data inicial da conta antes de restaurar este lançamento.')
            db.execute('UPDATE movements SET deleted=? WHERE id=?',(int(deleted),data['movement_id']))

    def add_movement(self, data, movement_id=None):
        if data.get('recurrence') is not None:
            if movement_id is not None:raise ValueError('Crie uma nova recorrência a partir de um novo lançamento.')
            return self.recurrences.create(data)
        description = data.get('description')
        if not isinstance(description, str) or not 1 <= len(description.strip()) <= 160:
            raise FinanceValidationError('Informe uma descrição com até 160 caracteres.', field='description')
        try:
            day = date.fromisoformat(data.get('day', ''))
        except (ValueError, TypeError):
            raise FinanceValidationError(INVALID_DATE, field='day') from None
        if day > today_in_sao_paulo():
            raise FinanceValidationError(FUTURE_REALIZED, field='day')
        amount = self.parse_amount(data.get('amount'))
        if amount <= 0:
            raise FinanceValidationError(POSITIVE_AMOUNT, field='amount')
        if data.get('kind') not in ('income', 'expense'):
            raise FinanceValidationError('Escolha receita ou despesa.', field='kind')
        account_id = data.get('account_id')
        if type(account_id) is not int:
            raise FinanceValidationError('Selecione uma conta válida.', field='account_id')
        with self.connect() as db:
            if movement_id is not None:
                self.guard_transfer(db,movement_id)
            account=db.execute('SELECT initial_day,active FROM accounts WHERE id=?', (account_id,)).fetchone()
            if not account:
                raise FinanceValidationError('Selecione uma conta válida.', field='account_id')
            if account[0] and day.isoformat()<account[0] and not has_zero_card_opening(db,account_id):
                raise initial_date_error_for(db,account_id,day,account[0])
            previous=db.execute('SELECT category_id,payment_method_id,contact_id,cents,account_id FROM movements WHERE id=? AND deleted=0',(movement_id,)).fetchone() if movement_id is not None else None
            if not account[1] and (not previous or previous[4]!=account_id):
                raise FinanceValidationError('Reative a conta antes de registrar novos lançamentos nela.', field='account_id')
            self.check_category(db,data.get('category_id'),data['kind'],previous[0] if previous else None)
            historical=previous[1] if previous and ('income' if previous[3]>0 else 'expense')==data['kind'] else None
            method=PaymentMethods.validate(db,data.get('payment_method_id',previous[1] if previous else None),data['kind'],historical)
            contact=Contacts.validate(db,data.get('contact_id',previous[2] if previous else None),previous[2] if previous else None)
            values=(account_id, description.strip(), day.isoformat(), amount if data['kind']=='income' else -amount,data.get('category_id'),method,contact)
            if movement_id is None:
                return db.execute('INSERT INTO movements(account_id,description,day,cents,category_id,payment_method_id,contact_id) VALUES (?,?,?,?,?,?,?)',values).lastrowid
            else:
                cursor=db.execute('UPDATE movements SET account_id=?,description=?,day=?,cents=?,category_id=?,payment_method_id=?,contact_id=? WHERE id=? AND deleted=0',values+(movement_id,))
                if cursor.rowcount!=1:
                    raise ValueError('Lançamento não encontrado ou excluído.')

    def create(self, name, amount, initial_day=None, account_type='unclassified'):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise ValueError('Informe um nome com até 80 caracteres.')
        cents = self.parse_amount(amount)
        initial_day=self.valid_day(initial_day)
        account_type=self.validate_type(account_type)
        with self.write_lock, self.connect() as db:
            check_unique_name(db.execute('SELECT id,name FROM accounts'),name.strip(),
                              'Já existe uma conta ou cartão com esse nome.')
            db.execute('INSERT INTO accounts(name,cents,initial_day,account_type) VALUES (?,?,?,?)', (name.strip(), cents,initial_day,account_type))

    @staticmethod
    def parse_amount(amount):
        if not isinstance(amount, str):
            raise FinanceValidationError(INVALID_AMOUNT, field='amount')
        text = amount.strip()
        if '.' in text and ',' in text:
            if not re.fullmatch(r'[+-]?[1-9][0-9]{0,2}(?:\.[0-9]{3})+,[0-9]{1,2}', text):
                raise FinanceValidationError(INVALID_AMOUNT, field='amount')
            text = text.replace('.', '')
        try:
            value = Decimal(text.replace(',', '.'))
            if not value.is_finite() or abs(value) > Decimal('999999999.99') or value != value.quantize(Decimal('.01')):
                raise FinanceValidationError(INVALID_AMOUNT, field='amount')
        except InvalidOperation:
            raise FinanceValidationError(INVALID_AMOUNT, field='amount') from None
        return int(value * 100)


def make_handler(accounts):
    token = secrets.token_urlsafe(32)
    auth = Auth(accounts.path.parent / 'acesso.sqlite3')
    safety=BalanceSafety(accounts)
    imports=Imports(accounts)
    card_api=CardAPI(accounts) if accounts.cards_enabled else None
    pages={name:(ROOT/name).read_text(encoding='utf-8') for name in ('index.html','login.html','ui-notices.js','calendar.js','money-input.js','entry-drafts.js','entry-history.js','entry-history-ui.js','import-assistance.js','import-classifications.js','import-classifications-ui.js','reversal-ui.js','import-candidates-ui.js','movement-search.js','entry-state-picker.js','entry-lifecycle-ui.js','occurrence-state-ui.js','statement-state-actions.js','card-ui.js')}

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, data, content_type='application/json; charset=utf-8', cookie=None, filename=None):
            body = data if isinstance(data,bytes) else data.encode('utf-8') if isinstance(data, str) else json.dumps(data, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            if filename:self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(filename,safe=''))
            self.send_header('Referrer-Policy','no-referrer')
            if cookie:
                self.send_header('Set-Cookie',cookie)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def session_token(self):
            try:
                cookies=SimpleCookie(self.headers.get('Cookie',''))
                return cookies['finance_session'].value if 'finance_session' in cookies else ''
            except Exception:
                return ''

        def reject_post(self,status,data):
            # Consumir o corpo limitado evita reset no Windows ao encerrar um
            # POST rejeitado pelos cabeçalhos. Não interpreta nem grava dados.
            try:length=int(self.headers.get('Content-Length','0'))
            except ValueError:length=0
            if 0<length<=3*1024*1024:
                timeout=self.connection.gettimeout()
                try:
                    self.connection.settimeout(2)
                    self.rfile.read(length)
                except OSError:pass
                finally:self.connection.settimeout(timeout)
            return self.reply(status,data)

        def local_request(self):
            host=self.headers.get('Host','')
            allowed={f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
            origin=self.headers.get('Origin')
            return host in allowed and (origin is None or origin=='http://'+host)

        def do_GET(self):
            if not self.local_request():
                return self.reply(403,{'error':'Origem não permitida.'})
            if self.path in ('/entry-history.js','/entry-history-ui.js','/entry-state-picker.js','/entry-lifecycle-ui.js','/occurrence-state-ui.js','/statement-state-actions.js'):
                return self.reply(200,pages[self.path[1:]],'text/javascript; charset=utf-8')
            if self.path=='/ui-notices.js':
                return self.reply(200,pages['ui-notices.js'],'text/javascript; charset=utf-8')
            if self.path in ('/import-assistance.js','/import-classifications.js','/import-classifications-ui.js','/reversal-ui.js','/import-candidates-ui.js'):
                return self.reply(200,pages[self.path[1:]],'text/javascript; charset=utf-8')
            if self.path=='/card-ui.js':
                return self.reply(200,pages['card-ui.js'],'text/javascript; charset=utf-8')
            if self.path=='/movement-search.js':
                return self.reply(200,pages['movement-search.js'],'text/javascript; charset=utf-8')
            if self.path=='/calendar.js':
                return self.reply(200,pages['calendar.js'],'text/javascript; charset=utf-8')
            if self.path=='/money-input.js':
                return self.reply(200,pages['money-input.js'],'text/javascript; charset=utf-8')
            if self.path=='/entry-drafts.js':
                return self.reply(200,pages['entry-drafts.js'],'text/javascript; charset=utf-8')
            parsed=urlparse(self.path)
            if self.path=='/api/auth/status':
                return self.reply(200,dict(configured=auth.owner() is not None))
            if not auth.session(self.session_token()):
                if self.path=='/':
                    return self.reply(200,pages['login.html'].replace('__TOKEN__',token),'text/html; charset=utf-8')
                return self.reply(401,{'error':'Entre novamente para continuar.'})
            if parsed.path in CardAPI.GETS:
                if not card_api:return self.reply(404,dict(error='Cartões indisponíveis neste ambiente.'))
                try:return self.reply(200,card_api.get(parsed.path,parse_qs(parsed.query)))
                except (ValueError,TypeError) as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path in ('/api/reversal-preview','/api/reversal-result'):
                try:
                    query=parse_qs(parsed.query)
                    result=accounts.reversals.preview(query.get('reference',[''])[0]) if parsed.path.endswith('-preview') else accounts.reversals.result(query.get('request_key',[''])[0])
                    return self.reply(200,result or dict(pending=True))
                except (ValueError,TypeError) as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path=='/api/import-result':
                try:
                    result=imports.result(parse_qs(parsed.query).get('preview_id',[''])[0],self.session_token())
                    return self.reply(200,result or dict(pending=True))
                except ValueError as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path=='/api/occurrence-state':
                try:
                    query=parse_qs(parsed.query)
                    return self.reply(200,accounts.occurrence_lifecycle.peek(query.get('kind',[''])[0],int(query.get('recurrence_id',['0'])[0]),int(query.get('number',['0'])[0])))
                except (ValueError,TypeError) as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path in ('/api/entry','/api/entry-result','/api/entry-plans'):
                try:
                    query=parse_qs(parsed.query)
                    if parsed.path=='/api/entry-result':
                        return self.reply(200,accounts.entry_lifecycle.result(query.get('request_key',[''])[0]) or dict(pending=True))
                    if parsed.path=='/api/entry-plans':return self.reply(200,accounts.entry_lifecycle.plans(query.get('include_deleted',['0'])[0]=='1'))
                    if query.get('id'):result=accounts.entry_lifecycle.get(int(query['id'][0]))
                    else:result=accounts.entry_lifecycle.peek(**{key:int(query[key][0]) for key in ('movement_id','transfer_id') if key in query})
                    return self.reply(200,result)
                except (ValueError,TypeError) as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path=='/api/movement-search':
                from movement_search import MovementSearch
                try:
                    result=MovementSearch(accounts).report(parse_qs(parsed.query))
                    if result.get('scope')=='realized':result['rows']=accounts.reversals.annotate(result['rows'])
                    return self.reply(200,result)
                except ValueError as exc:return self.reply(400,dict(error=str(exc)))
            if self.path=='/api/auth/profile':
                return self.reply(200,auth.profile())
            if self.path=='/api/account-types':
                return self.reply(200,accounts.account_types.list())
            if parsed.path=='/api/budgets':
                try:
                    return self.reply(200,accounts.budgets.report(parse_qs(parsed.query).get('month',[''])[0]))
                except ValueError as exc:
                    return self.reply(400,{'error':str(exc)})
            if parsed.path=='/api/audit':
                try:
                    before=parse_qs(parsed.query).get('before',[''])[0]
                    return self.reply(200,accounts.audit.list(int(before) if before else None))
                except ValueError as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path=='/api/projection':
                try:
                    query=parse_qs(parsed.query);aid=query.get('account_id',[''])[0]
                    return self.reply(200,Projections(accounts).report(query.get('start',[''])[0],query.get('end',[''])[0],int(aid) if aid else None))
                except ValueError as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path == '/api/transfer-recurrences':
                try:return self.reply(200,accounts.transfer_recurrences.scheduled(parse_qs(parsed.query).get('month',[''])[0],parse_qs(parsed.query).get('include_canceled',['0'])[0]=='1'))
                except ValueError as exc:return self.reply(400,{'error':str(exc)})
            if parsed.path == '/api/recurrences':
                try:return self.reply(200,accounts.recurrences.scheduled(parse_qs(parsed.query).get('month',[''])[0],parse_qs(parsed.query).get('include_canceled',['0'])[0]=='1'))
                except ValueError as exc:return self.reply(400,{'error':str(exc)})
            if parsed.path == '/api/statement':
                try:
                    query=parse_qs(parsed.query)
                    value=query.get('account_id',[''])[0]
                    full=accounts.statement(int(value) if value else None)
                    return self.reply(200,filter_statement(full,accounts.categories(),query.get('start',[None])[0],query.get('end',[None])[0],query.get('category',[None])[0]))
                except ValueError as exc:
                    return self.reply(400,{'error':str(exc) or 'Filtro inválido.'})
            if parsed.path=='/api/interchange-export':
                try:return self.reply(200,InterchangeExport(accounts).report(parse_qs(parsed.query)))
                except ValueError as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path=='/api/statement-export':
                try:return self.reply(200,StatementExport(accounts).report(parse_qs(parsed.query)))
                except ValueError as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path=='/api/attachments':
                try:
                    query=parse_qs(parsed.query);parent={key:int(query[key][0]) for key in ('movement_id','transfer_id') if key in query}
                    return self.reply(200,accounts.attachments.list(parent))
                except ValueError as exc:return self.reply(400,dict(error=str(exc)))
            if parsed.path=='/api/attachment-download':
                try:
                    name,mime,content=accounts.attachments.fetch(parse_qs(parsed.query).get('id',[''])[0])
                    return self.reply(200,content,mime,filename=name)
                except ValueError as exc:return self.reply(404,dict(error=str(exc)))
            if self.path == '/':
                self.reply(200, pages['index.html'].replace('__TOKEN__', token), 'text/html; charset=utf-8')
            elif self.path == '/api/accounts':
                self.reply(200, accounts.list())
            elif self.path == '/api/movements':
                self.reply(200, accounts.movements())
            elif self.path == '/api/categories':
                self.reply(200, accounts.categories())
            elif self.path == '/api/deleted':
                self.reply(200,accounts.movements(deleted=True))
            elif self.path == '/api/transfers':
                self.reply(200,accounts.transfers.list())
            elif self.path == '/api/payment-methods':
                self.reply(200,accounts.payment_methods.list())
            elif self.path == '/api/contacts':
                self.reply(200,accounts.contacts.list())
            else:
                self.reply(404, {'error': 'Página não encontrada.'})

        def do_POST(self):
            with accounts.audit.context('owner:1',urlparse(self.path).path):
                return self.post_request()

        def post_request(self):
            if not self.local_request():
                return self.reject_post(403,{'error':'Origem não permitida.'})
            if self.path.startswith('/api/auth/'):
                return self.auth_post()
            if not auth.session(self.session_token()):
                return self.reject_post(401,{'error':'Entre novamente para continuar.'})
            if self.path in CardAPI.POSTS:
                if not card_api:return self.reject_post(404,dict(error='Cartões indisponíveis neste ambiente.'))
                if self.headers.get('X-App-Token')!=token:return self.reject_post(403,dict(error='Atualize a página e tente novamente.'))
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=192*1024:raise ValueError('Dados do cartão excedem o limite.')
                    data=json.loads(self.rfile.read(length))
                    if not isinstance(data,dict):raise ValueError('Dados inválidos.')
                    with accounts.write_lock:
                        if not self.path.endswith('-preview'):accounts.backups.create('antes-cartao')
                        result=card_api.post(self.path,data)
                    return self.reply(200 if self.path.endswith('-preview') or result.get('replayed') else 201,result)
                except (ValueError,TypeError,UnicodeError) as exc:return self.reply(400,dict(error=str(exc)))
                except (sqlite3.Error,OSError):return self.reply(500,dict(error='Não foi possível proteger ou salvar a operação de cartão.'))
            if self.path=='/api/attachment-upload':
                if self.headers.get('X-App-Token')!=token:return self.reject_post(403,dict(error='Atualize a página e tente novamente.'))
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=3*1024*1024:raise ValueError('Arquivo maior que o limite de envio.')
                    data=json.loads(self.rfile.read(length))
                    if not isinstance(data,dict):raise ValueError('Dados inválidos.')
                    accounts.attachments.upload(data)
                    return self.reply(201,dict(ok=True))
                except (ValueError,UnicodeError) as exc:return self.reply(400,dict(error=str(exc)))
                except (OSError,sqlite3.Error):return self.reply(500,dict(error='Não foi possível salvar o anexo.'))
            if self.path in ('/api/import-preview','/api/import-commit','/api/import-candidates'):
                if self.headers.get('X-App-Token')!=token:return self.reject_post(403,dict(error='Atualize a página e tente novamente.'))
                return self.import_post()
            if self.path in ('/api/recurrence-programming-preview','/api/recurrence-programming-save'):
                if self.headers.get('X-App-Token') != token:
                    return self.reject_post(403, {'error':'Atualize a página e tente novamente.'})
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=4096:raise ValueError('Dados inválidos.')
                    data=json.loads(self.rfile.read(length))
                    if not isinstance(data,dict):raise ValueError('Dados inválidos.')
                    service=accounts.recurrence_programming
                    result=service.preview(data) if self.path.endswith('-preview') else service.save(data)
                    return self.reply(200 if self.path.endswith('-preview') else 201,result)
                except (ValueError,UnicodeError) as exc:
                    return self.reply(400,{'error':str(exc) or 'Dados inválidos.'})
                except (sqlite3.Error,OSError):
                    return self.reply(500,{'error':'Não foi possível proteger ou salvar a programação.'})
            if self.path not in ('/api/reversal-save','/api/reversal-cancel','/api/occurrence-state','/api/entry-save','/api/entry-cancel','/api/occurrence-due','/api/planned','/api/occurrence-cancel','/api/attachment-change','/api/contact-edit','/api/contact-archive','/api/account-type-save','/api/accounts', '/api/movements','/api/initial-day','/api/categories','/api/categorize','/api/edit','/api/delete','/api/account-type','/api/category-edit','/api/category-archive','/api/category-defaults','/api/transfers','/api/transfer-delete','/api/budgets','/api/payment-methods','/api/contacts','/api/recurrence-confirm','/api/recurrence-stop','/api/payment-method-edit','/api/account-edit','/api/account-active','/api/transfer-recurrence-confirm','/api/transfer-recurrence-stop'):
                return self.reply(404, {'error': 'Página não encontrada.'})
            if self.headers.get('X-App-Token') != token:
                return self.reject_post(403, {'error': 'Atualize a página e tente novamente.'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 4096:
                    raise ValueError('Dados inválidos.')
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError('Dados inválidos.')
                with accounts.write_lock:
                    accounts.backups.create('antes-alteracao')
                    if self.path in ('/api/reversal-save','/api/reversal-cancel','/api/occurrence-state','/api/entry-save','/api/accounts','/api/movements','/api/edit','/api/delete','/api/transfers','/api/transfer-delete','/api/initial-day','/api/recurrence-confirm','/api/account-edit','/api/transfer-recurrence-confirm'):
                        with accounts.mutation() as db:
                            before=safety.snapshot()
                            self.apply_change(data)
                            warnings=safety.warnings(before,safety.snapshot())
                            if warnings and not safety.valid(data.get('_negative_confirmation'),self.path,data,self.session_token(),before):
                                db.rollback()
                                return self.reply(409,dict(confirmation_required=True,warnings=warnings,confirmation=safety.confirmation(self.path,data,self.session_token(),before)))
                    else:
                        self.apply_change(data)
                self.reply(201, getattr(self,'change_result',{'ok': True}))
            except sqlite3.IntegrityError as exc:
                if 'estorno' in str(exc).lower():return self.reply(409,dict(error=str(exc)))
                if self.path in ('/api/categories','/api/category-edit'):
                    message='Já existe uma categoria com esse nome e tipo neste mesmo nível. Escolha outro nome ou outra categoria principal.'
                else:
                    message='Já existe um cadastro com esse nome ou CPF/CNPJ.' if self.path in ('/api/contacts','/api/contact-edit') else 'Já existe um cadastro com esse nome e tipo.'
                self.reply(409, {'error': message})
            except (ValueError, UnicodeError) as exc:
                self.reply(400, {'error': str(exc) or 'Dados inválidos.'})
            except (sqlite3.Error, OSError):
                self.reply(500, {'error': 'Não foi possível proteger ou salvar os dados. Nenhuma nova alteração será feita sem backup.'})

        def import_post(self):
            try:
                limit=3*1024*1024 if self.path=='/api/import-preview' else 1024*1024 if self.path=='/api/import-commit' else 65536
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=limit:raise ValueError('Arquivo ou seleção ultrapassa o tamanho permitido.')
                data=json.loads(self.rfile.read(length))
                if not isinstance(data,dict):raise ValueError('Dados inválidos.')
                with accounts.write_lock:
                    if self.path=='/api/import-preview':return self.reply(200,imports.preview(data,self.session_token()))
                    if self.path=='/api/import-candidates':return self.reply(200,imports.candidates(data,self.session_token()))
                    existing=imports.result(data.get('preview_id',''),self.session_token())
                    if existing is not None:return self.reply(200,existing)
                    accounts.backups.create('antes-importacao')
                    with accounts.mutation() as db:
                        before=safety.snapshot()
                        result=imports.commit(data,self.session_token())
                        warnings=safety.warnings(before,safety.snapshot())
                        if warnings and not safety.valid(data.get('_negative_confirmation'),self.path,data,self.session_token(),before):
                            db.rollback()
                            return self.reply(409,dict(confirmation_required=True,warnings=warnings,confirmation=safety.confirmation(self.path,data,self.session_token(),before)))
                    return self.reply(201,result)
            except (ValueError,UnicodeError) as exc:return self.reply(400,dict(error=str(exc) or 'Dados inválidos.'))
            except sqlite3.IntegrityError:return self.reply(409,dict(error='Lote não gravado: há identificador duplicado ou vínculo inválido. Gere uma nova prévia.'))
            except (OSError,sqlite3.Error):return self.reply(500,dict(error='Não foi possível proteger ou gravar o lote. Confira o resultado antes de repetir.'))

        def auth_post(self):
            if self.headers.get('X-App-Token')!=token:
                return self.reject_post(403,{'error':'Atualize a página e tente novamente.'})
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=4096:
                    raise ValueError('Dados inválidos.')
                data=json.loads(self.rfile.read(length))
                if not isinstance(data,dict):
                    raise ValueError('Dados inválidos.')
                if self.path=='/api/auth/setup':
                    code=auth.setup(data.get('email'),data.get('password'),data.get('name'),data.get('address'))
                    return self.reply(201,dict(recovery_code=code))
                if self.path=='/api/auth/login':
                    remember=data.get('remember',False)
                    session=auth.login(data.get('email'),data.get('password'),remember)
                    auth.logout(self.session_token())
                    age='; Max-Age='+str(auth.REMEMBER_SECONDS) if remember else ''
                    return self.reply(200,dict(ok=True),cookie='finance_session='+session+'; HttpOnly; SameSite=Strict; Path=/'+age)
                if self.path=='/api/auth/recover':
                    code=auth.recover(data.get('email'),data.get('code'),data.get('password'))
                    return self.reply(200,dict(recovery_code=code),cookie='finance_session=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/')
                if self.path=='/api/auth/logout':
                    auth.logout(self.session_token())
                    return self.reply(200,dict(ok=True),cookie='finance_session=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/')
                if self.path=='/api/auth/profile':
                    if not auth.session(self.session_token()):
                        return self.reply(401,{'error':'Entre novamente para continuar.'})
                    auth.update_profile(data.get('name'),data.get('address'))
                    return self.reply(200,dict(ok=True))
                self.reply(404,{'error':'Página não encontrada.'})
            except RateLimitError as exc:
                self.reply(429,{'error':str(exc)})
            except AuthenticationError as exc:
                self.reply(400,{'error':str(exc)})
            except (ValueError,UnicodeError):
                self.reply(400,{'error':'Dados inválidos.'})
            except (sqlite3.Error,OSError):
                self.reply(500,{'error':'Não foi possível salvar o acesso. Tente novamente.'})

        def apply_change(self,data):
                if self.path=='/api/reversal-save':
                    self.change_result=accounts.reversals.save(data)
                elif self.path=='/api/reversal-cancel':
                    self.change_result=accounts.reversals.cancel(data)
                elif self.path=='/api/occurrence-state':
                    self.change_result=accounts.occurrence_lifecycle.save(data)
                elif self.path=='/api/entry-save':
                    self.change_result=accounts.entry_lifecycle.save(data)
                elif self.path=='/api/entry-cancel':
                    self.change_result=accounts.entry_lifecycle.change_deleted(data)
                elif self.path=='/api/occurrence-due':
                    accounts.occurrence_dates.change(data)
                elif self.path=='/api/planned':
                    if data.get('recurrence') is not None:raise ValueError('Escolha agendamento avulso ou recorrência.')
                    if data.get('kind')=='transfer':accounts.transfer_recurrences.create(data,single=True)
                    else:accounts.recurrences.create(data,single=True)
                elif self.path=='/api/occurrence-cancel':
                    accounts.occurrence_cancellations.change(data)
                elif self.path=='/api/attachment-change':
                    accounts.attachments.change(data)
                elif self.path=='/api/contact-edit':
                    if type(data.get('contact_id')) is not int:raise ValueError('Pessoa inválida.')
                    accounts.contacts.save(data,data['contact_id'])
                elif self.path=='/api/contact-archive':
                    accounts.contacts.archive(data)
                elif self.path=='/api/account-type-save':
                    accounts.account_types.save(data)
                elif self.path == '/api/accounts':
                    accounts.create(data.get('name'), data.get('amount'),data.get('initial_day'),data.get('account_type'))
                elif self.path=='/api/account-edit':
                    accounts.edit_account(data)
                elif self.path=='/api/account-active':
                    accounts.set_active(data)
                elif self.path=='/api/account-type':
                    accounts.set_type(data)
                elif self.path == '/api/movements':
                    accounts.add_movement(data)
                elif self.path == '/api/initial-day':
                    accounts.set_initial_day(data)
                elif self.path == '/api/categories':
                    accounts.create_category(data)
                elif self.path == '/api/category-edit':
                    accounts.edit_category(data)
                elif self.path == '/api/category-archive':
                    accounts.archive_category(data)
                elif self.path == '/api/category-defaults':
                    accounts.seed_categories()
                elif self.path == '/api/transfers':
                    accounts.transfers.save(data)
                elif self.path == '/api/budgets':
                    accounts.budgets.save(data)
                elif self.path == '/api/payment-method-edit':
                    if type(data.get('method_id')) is not int:raise ValueError('Meio de pagamento inválido.')
                    accounts.payment_methods.save(data,data['method_id'])
                elif self.path == '/api/payment-methods':
                    accounts.payment_methods.create(data)
                elif self.path == '/api/transfer-recurrence-confirm':
                    accounts.transfer_recurrences.confirm(data)
                elif self.path == '/api/transfer-recurrence-stop':
                    accounts.transfer_recurrences.stop(data)
                elif self.path == '/api/recurrence-confirm':
                    accounts.recurrences.confirm(data)
                elif self.path == '/api/recurrence-stop':
                    accounts.recurrences.stop(data)
                elif self.path == '/api/contacts':
                    accounts.contacts.create(data)
                elif self.path == '/api/transfer-delete':
                    accounts.transfers.change_deleted(data)
                elif self.path == '/api/edit':
                    if type(data.get('movement_id')) is not int:
                        raise ValueError('Lançamento inválido.')
                    accounts.add_movement(data,data['movement_id'])
                elif self.path == '/api/delete':
                    accounts.change_deleted(data)
                else:
                    accounts.categorize(data)

    return Handler


def main():
    try:
        with DatabaseLock(ROOT / 'dados' / 'financeiro.sqlite3'):
            run_server()
    except (RuntimeError, OSError, sqlite3.Error, ValueError) as exc:
        print('Não foi possível iniciar: '+str(exc))


def run_server():
    parser = argparse.ArgumentParser()
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    accounts = Accounts(ROOT / 'dados' / 'financeiro.sqlite3',enable_cards=True)
    try:
        server = ThreadingHTTPServer(('127.0.0.1', 8000), make_handler(accounts))
    except OSError:
        print('Não foi possível iniciar: a porta 8000 está em uso. Verifique se o controle já está aberto.')
        return
    print('Controle Financeiro: http://127.0.0.1:8000\nMantenha esta janela aberta. Para encerrar, pressione Ctrl+C.')
    if not args.no_browser:
        webbrowser.open('http://127.0.0.1:8000')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
