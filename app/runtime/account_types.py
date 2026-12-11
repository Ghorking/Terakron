"""Stable account classifications; renaming never rewrites account identities."""

from finance_validation import FinanceValidationError, check_unique_name
import uuid
import hashlib
import json


class AccountTypes:
    DEFAULTS={'unclassified':'Sem classificação','checking':'Conta corrente','savings':'Poupança','cash':'Dinheiro','brokerage':'Corretora','investment':'Investimento','other':'Outros'}

    def __init__(self,accounts):self.accounts=accounts

    @classmethod
    def migrate(cls,db):
        db.execute('CREATE TABLE IF NOT EXISTS account_types(id TEXT PRIMARY KEY,name TEXT NOT NULL UNIQUE COLLATE NOCASE)')
        db.executemany('INSERT OR IGNORE INTO account_types(id,name) VALUES (?,?)',cls.DEFAULTS.items())
        cls.install_archive(db)

    @staticmethod
    def install_archive(db):
        db.execute('''CREATE TABLE IF NOT EXISTS archived_account_types(
                    type_id TEXT PRIMARY KEY REFERENCES account_types(id) ON DELETE CASCADE)''')

    def list(self):
        with self.accounts.connect() as db:
            rows = db.execute("""SELECT t.id,t.name,a.type_id IS NOT NULL FROM account_types t
                              LEFT JOIN archived_account_types a ON a.type_id=t.id
                              ORDER BY t.id!='unclassified',t.name COLLATE NOCASE""")
            return [dict(id=identity,name=name,editable=identity!='unclassified',archived=bool(archived))
                    for identity,name,archived in rows]

    def validate(self,value):
        if not isinstance(value,str):
            raise FinanceValidationError('Selecione um tipo de conta válido.', field='account_type')
        with self.accounts.connect() as db:
            row = db.execute('''SELECT t.name, a.type_id IS NOT NULL FROM account_types t
                LEFT JOIN archived_account_types a ON a.type_id=t.id WHERE t.id=?''', (value,)).fetchone()
        if row is None:
            raise FinanceValidationError('Selecione um tipo de conta ativo.', field='account_type')
        if row[1]:
            raise FinanceValidationError(f'O tipo de conta “{row[0]}” deixou de estar disponível. Escolha um tipo ativo.',
                                         field='account_type')
        return value

    def save(self,data):
        name=data.get('name');identity=data.get('type_id')
        if not isinstance(name,str) or not 1<=len(name.strip())<=60:raise FinanceValidationError('Informe um nome de tipo com até 60 caracteres.')
        if identity is not None and (not isinstance(identity,str) or identity=='unclassified'):raise FinanceValidationError('Tipo de conta não editável.')
        with self.accounts.write_lock, self.accounts.connect() as db:
            check_unique_name(db.execute('SELECT id,name FROM account_types'),name.strip(),
                              'Já existe um tipo de conta com esse nome.',identity)
            if identity is None:
                identity='custom_'+uuid.uuid4().hex
                db.execute('INSERT INTO account_types(id,name) VALUES (?,?)',(identity,name.strip()))
            elif db.execute('UPDATE account_types SET name=? WHERE id=?',(name.strip(),identity)).rowcount!=1:raise FinanceValidationError('Tipo de conta não encontrado.')
        return identity

    @staticmethod
    def set_archived(db, identity, archived):
        if not isinstance(identity,str) or not identity.startswith('custom_') or type(archived) is not bool:
            raise FinanceValidationError('Selecione um tipo personalizado e um estado válido.')
        if not db.execute('SELECT 1 FROM account_types WHERE id=?',(identity,)).fetchone():
            raise FinanceValidationError('Tipo de conta não encontrado.')
        if archived:
            if db.execute('SELECT 1 FROM accounts WHERE account_type=? LIMIT 1',(identity,)).fetchone():
                raise FinanceValidationError('Uma conta utiliza este tipo. Altere o tipo da conta antes de arquivar.')
            db.execute('INSERT OR IGNORE INTO archived_account_types(type_id) VALUES (?)',(identity,))
        else:
            db.execute('DELETE FROM archived_account_types WHERE type_id=?',(identity,))
        return dict(id=identity,archived=archived)

    @staticmethod
    def migration_plan(db, source, target):
        if not isinstance(source,str) or not source.startswith('custom_') or source == target:
            raise FinanceValidationError('Escolha um tipo personalizado e um destino diferente.')
        types=dict(db.execute('SELECT id,name FROM account_types WHERE id IN (?,?)',(source,target)))
        if source not in types or target not in types:
            raise FinanceValidationError('Tipo de origem ou destino não encontrado.')
        if db.execute('SELECT 1 FROM archived_account_types WHERE type_id=?',(target,)).fetchone():
            raise FinanceValidationError('Escolha um tipo de destino ativo.')
        ids=[row[0] for row in db.execute('SELECT id FROM accounts WHERE account_type=? ORDER BY id',(source,))]
        signature=hashlib.sha256(json.dumps([source,target,types[source],types[target],ids]).encode()).hexdigest()
        return dict(signature=signature,count=len(ids),source_name=types[source],target_name=types[target])

    def migrate_and_delete(self, data):
        source,target=data['type_id'],data['target_type_id']
        with self.accounts.write_lock,self.accounts.mutation() as db:
            plan=self.migration_plan(db,source,target)
            if data.get('expected_signature') != plan['signature']:
                raise FinanceValidationError('O cadastro mudou. Confira novamente antes de confirmar.')
            updated=db.execute('UPDATE accounts SET account_type=? WHERE account_type=?',(target,source)).rowcount
            if updated != plan['count']:
                raise FinanceValidationError('A lista de contas mudou. Confira novamente.')
            db.execute('DELETE FROM archived_account_types WHERE type_id=?',(source,))
            db.execute('DELETE FROM account_types WHERE id=?',(source,))
            return dict(count=updated)
