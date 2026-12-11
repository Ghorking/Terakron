from category_scope import supports
"""Preenchimento de importações por sequências de palavras."""

from collections import defaultdict
from dataclasses import dataclass
import re
import unicodedata


CARD_CREDIT_DECISIONS = {
    'refund': 'Reembolso', 'cashback': 'Cashback', 'reversal': 'Estorno',
    'other': 'Outro crédito de cartão', 'ignore': 'Ignorar na importação',
}


def card_rule_scope(decision):
    if decision == 'payment_ignore':
        return 'payment'
    if decision in CARD_CREDIT_DECISIONS:
        return 'credit'
    return None


def words(value):
    decomposed = unicodedata.normalize('NFD', value).casefold()
    plain = ''.join(character for character in decomposed
                    if not unicodedata.category(character).startswith('M'))
    return tuple(re.findall(r'[^\W_]+', plain))


@dataclass(frozen=True)
class ImportRule:
    id: int
    phrase: str
    description: str
    contact_id: int | None
    category_id: int | None
    action: str = 'fill'
    kind: str | None = None
    destination_id: int | None = None
    payment_method_id: int | None = None
    revision: int = 0
    active: bool = True
    card_decision: str | None = None
    automatic: bool = False

    @property
    def acceptance(self):
        return str(self.id) if self.revision == 0 else f'{self.id}:{self.revision}'


class ImportRules:
    @staticmethod
    def enabled(db, actor):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='import_rule_settings'").fetchone():
            return True
        row=db.execute('SELECT enabled FROM import_rule_settings WHERE actor_id=?',(actor,)).fetchone()
        return row is None or bool(row[0])

    @staticmethod
    def configure(db, actor, enabled):
        if type(enabled) is not bool:
            raise ValueError('Escolha se deseja usar suas regras de preenchimento.')
        db.execute('CREATE TABLE IF NOT EXISTS import_rule_settings(actor_id INTEGER PRIMARY KEY,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))')
        db.execute('INSERT INTO import_rule_settings VALUES(?,?) ON CONFLICT(actor_id) DO UPDATE SET enabled=excluded.enabled',(actor,int(enabled)))

    def __init__(self, rules=()):
        self.rules = tuple(rules)
        self.by_first_word = defaultdict(list)
        for rule in self.rules:
            sequence = words(rule.phrase)
            self.by_first_word[sequence[0]].append((sequence, rule))

    def matching(self, description, *, card_scope=None):
        sequence = words(description)
        found = {}
        for index, word in enumerate(sequence):
            for pattern, rule in self.by_first_word.get(word, ()):
                if card_rule_scope(rule.card_decision) == card_scope and sequence[index:index + len(pattern)] == pattern:
                    found[rule.id] = rule
        return tuple(found.values())

    @staticmethod
    def fields(contact, category, parent, kind):
        result = {}
        if contact is not None:
            if contact['archived']:
                raise ValueError('Escolha um contato ativo.')
            result['pessoa'] = contact['name']
        if category is not None:
            if (category['unavailable'] or not supports(category,kind)
                    or category['parent_id'] is not None and (not parent or parent['unavailable'])):
                raise ValueError('Escolha uma categoria disponível para a natureza do lançamento.')
            result.update(categoria=(parent or category)['name'],
                          subcategoria=category['name'] if parent else '')
        return result

    @classmethod
    def read(cls, db, actor, *, include_inactive=False):
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='import_rules'").fetchone():
            return cls()
        columns = {row[1] for row in db.execute('PRAGMA table_info(import_rules)')}
        action = 'action' if 'action' in columns else "'fill'"
        extra = ','.join(name if name in columns else 'NULL' for name in ('kind','destination_id','payment_method_id'))
        revision = 'revision' if 'revision' in columns else '0'
        active = 'active' if 'active' in columns else '1'
        card_decision = 'card_decision' if 'card_decision' in columns else 'NULL'
        automatic = f'COALESCE(auto_apply_revision={revision},0)' if 'auto_apply_revision' in columns else '0'
        rows = db.execute(f'''SELECT id,phrase,description,contact_id,category_id,{action},{extra},{revision},{active},{card_decision},{automatic} FROM import_rules
                             WHERE actor_id=? {'AND '+active+'=1' if not include_inactive else ''} ORDER BY id''', (actor,))
        return cls(ImportRule(*row[:-1],automatic=bool(row[-1])) for row in rows)

    @classmethod
    def set_automatic(cls, db, actor, rule_id, expected_revision, enabled):
        current = next((rule for rule in cls.read(db,actor).rules if rule.id==rule_id),None)
        if not current or current.revision!=expected_revision:
            raise ValueError('A regra mudou ou está desativada. Confira a prévia novamente.')
        columns={row[1] for row in db.execute('PRAGMA table_info(import_rules)')}
        if 'auto_apply_revision' not in columns:
            db.execute('ALTER TABLE import_rules ADD COLUMN auto_apply_revision INTEGER')
        db.execute('UPDATE import_rules SET auto_apply_revision=? WHERE actor_id=? AND id=?',
                   (current.revision if enabled else None,actor,rule_id))

    @classmethod
    def create(cls, db, actor, data, source, *, rule_id=None, expected_revision=None):
        if (not isinstance(data, dict) or set(data) - {'phrase','description','contact_id','category_id','action','kind','destination_id','payment_method_id','card_decision'}
                or not {'phrase','description'} <= data.keys()):
            raise ValueError('Informe a frase e a descrição da regra.')
        phrase, description = data['phrase'], data['description']
        action = data.get('action', 'fill')
        kind = data.get('kind') or None
        card_decision = data.get('card_decision')
        if card_decision is not None and (not isinstance(card_decision,str) or not card_rule_scope(card_decision)):
            raise ValueError('Escolha um tratamento válido para a linha da fatura.')
        if kind not in (None,'income','expense','transfer'):
            raise ValueError('Escolha uma natureza válida para a regra.')
        destination = data.get('destination_id') or None
        method = data.get('payment_method_id') or None
        for value in (destination, method):
            if value is not None and (type(value) is not int or value < 1):
                raise ValueError('Escolha cadastros válidos para a regra.')
        if action == 'fill' and kind == 'transfer' and destination is None:
            raise ValueError('Escolha a outra conta da transferência.')
        if action not in ('fill', 'ignore'):
            raise ValueError('Escolha preencher ou ignorar na importação.')
        if not isinstance(phrase, str) or not isinstance(description, str):
            raise ValueError('Informe textos válidos para a frase e a descrição.')
        phrase, description = ' '.join(phrase.split()), description.strip()
        pattern = words(phrase)
        if not pattern or len(phrase) > 120 or (action == 'fill' and not description) or len(description) > 160:
            raise ValueError('Informe uma frase de até 120 caracteres e uma descrição de até 160 caracteres.')
        source_words = words(source)
        if not any(source_words[index:index + len(pattern)] == pattern
                   for index in range(len(source_words))):
            raise ValueError('A frase precisa aparecer nesta ordem na descrição original.')
        contact, category = data.get('contact_id'), data.get('category_id')
        if card_decision or action == 'ignore' or kind == 'transfer':
            contact = category = None
        elif any(value is not None and (type(value) is not int or value < 1) for value in (contact, category)):
            raise ValueError('Escolha um contato e uma categoria válidos.')
        db.execute('''CREATE TABLE IF NOT EXISTS import_rules(
            id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL, phrase_key TEXT NOT NULL,
            phrase TEXT NOT NULL, description TEXT NOT NULL,
            contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
            category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
            UNIQUE(actor_id,phrase_key))''')
        if 'action' not in {row[1] for row in db.execute('PRAGMA table_info(import_rules)')}:
            db.execute("ALTER TABLE import_rules ADD COLUMN action TEXT NOT NULL DEFAULT 'fill'")
        columns = {row[1] for row in db.execute('PRAGMA table_info(import_rules)')}
        for name, definition in (('kind','TEXT'),('destination_id','INTEGER REFERENCES accounts(id) ON DELETE SET NULL'),
                                 ('payment_method_id','INTEGER REFERENCES payment_methods(id) ON DELETE SET NULL'),
                                 ('revision','INTEGER NOT NULL DEFAULT 0'),('active','INTEGER NOT NULL DEFAULT 1'),
                                 ('card_decision','TEXT')):
            if name == 'card_decision' and not card_decision:
                continue
            if name not in columns:
                db.execute(f'ALTER TABLE import_rules ADD COLUMN {name} {definition}')
        if card_decision:
            action = 'ignore' if card_decision in ('ignore','payment_ignore') else 'fill'
            kind = destination = method = None
        elif action == 'ignore':
            kind = destination = method = None
        elif kind != 'transfer':
            destination = None
        key = ' '.join(pattern)
        if card_decision:
            key = f'card-{card_rule_scope(card_decision)}:{key}'
        existing = db.execute('''SELECT id,description,contact_id,category_id,action,kind,destination_id,payment_method_id,active FROM import_rules
                                 WHERE actor_id=? AND phrase_key=?''', (actor, key)).fetchone()
        if existing:
            if not existing[-1]:
                raise ValueError('Já existe uma regra desativada com essa frase. Consulte-a em Cadastros → Regras de preenchimento ou escolha outra frase.')
            if rule_id is not None and existing[0] != rule_id:
                raise ValueError('Já existe uma regra com essa palavra ou frase.')
            if rule_id is None and existing[1:-1] == (description, contact, category, action, kind, destination, method):
                if not card_decision or db.execute('SELECT card_decision FROM import_rules WHERE id=?',(existing[0],)).fetchone()[0]==card_decision:
                    return existing[0]
            if rule_id is None:
                raise ValueError('Já existe uma regra com essa palavra ou frase.')
        if rule_id is not None:
            changed = db.execute('''UPDATE import_rules SET phrase_key=?,phrase=?,description=?,contact_id=?,category_id=?,
                action=?,kind=?,destination_id=?,payment_method_id=?,revision=revision+1
                WHERE id=? AND actor_id=? AND revision=? AND active=1''',
                (key,phrase,description,contact,category,action,kind,destination,method,rule_id,actor,expected_revision)).rowcount
            if changed != 1:
                raise ValueError('A regra mudou ou está desativada. Atualize a lista antes de editar.')
            if card_decision:
                db.execute('UPDATE import_rules SET card_decision=? WHERE id=?',(card_decision,rule_id))
            return rule_id
        saved = db.execute('''INSERT INTO import_rules(actor_id,phrase_key,phrase,description,contact_id,category_id,action,kind,destination_id,payment_method_id)
                             VALUES(?,?,?,?,?,?,?,?,?,?)''', (actor, key, phrase, description, contact, category, action,kind,destination,method)).lastrowid
        if card_decision:
            db.execute('UPDATE import_rules SET card_decision=? WHERE id=?',(card_decision,saved))
        return saved

    @classmethod
    def deactivate(cls, db, actor, rule_id, expected_revision):
        current = next((rule for rule in cls.read(db,actor).rules if rule.id==rule_id),None)
        if not current or current.revision != expected_revision:
            raise ValueError('A regra mudou ou já foi desativada. Atualize a lista.')
        columns = {row[1] for row in db.execute('PRAGMA table_info(import_rules)')}
        for name, default in (('revision',0),('active',1)):
            if name not in columns:
                db.execute(f'ALTER TABLE import_rules ADD COLUMN {name} INTEGER NOT NULL DEFAULT {default}')
        db.execute('UPDATE import_rules SET active=0,revision=revision+1 WHERE id=? AND actor_id=?',(rule_id,actor))

    @classmethod
    def resolve(cls, rule, catalog, operation):
        kind = rule.kind or operation['kind']
        if rule.action == 'ignore':
            return dict(pessoa='',categoria='',subcategoria='')
        if operation.get('card_id') and kind != 'expense':
            raise ValueError('A natureza da regra não é compatível com esta compra no cartão.')
        if kind == 'transfer':
            target = next((row for row in catalog['accounts'] if row['id']==rule.destination_id),None)
            if (not target or not target['active'] or target.get('card_id')
                    or target['id']==operation.get('account_id',operation.get('source_id'))):
                raise ValueError('Escolha uma conta ativa diferente da conta do extrato.')
            result = dict(tipo='transferencia',conta_destino=target['name'],pessoa='',categoria='',subcategoria='')
            if operation['kind'] == 'income':
                imported = next((row for row in catalog['accounts']
                                 if row['id'] == operation.get('account_id') and row['active']), None)
                if not imported or imported.get('card_id'):
                    raise ValueError('Confira a conta que recebeu a transferência.')
                result.update(conta=target['name'], conta_destino=imported['name'])
        else:
            category = next((row for row in catalog['categories'] if row['id']==rule.category_id),None)
            parent = next((row for row in catalog['categories'] if category and row['id']==category['parent_id']),None)
            contact = next((row for row in catalog['contacts'] if row['id']==rule.contact_id),None)
            if rule.contact_id is not None and contact is None or rule.category_id is not None and category is None:
                raise ValueError('O contato ou a categoria da regra está indisponível.')
            result = cls.fields(contact,category,parent,kind)
            if rule.kind:
                result['tipo'] = 'receita' if kind=='income' else 'despesa'
        if rule.payment_method_id:
            method = next((row for row in catalog['methods'] if row['id']==rule.payment_method_id),None)
            if not method or method['archived'] or kind not in method['kinds']:
                raise ValueError('A forma de pagamento ou recebimento da regra está indisponível para esta natureza.')
            result['meio'] = method['name']
        return result
