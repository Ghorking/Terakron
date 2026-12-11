"""Cadastro de meios; não altera a natureza nem o saldo da operação."""


from unicodedata import combining, normalize

from finance_validation import FinanceValidationError, card_destination_error, check_unique_name
class PaymentMethods:
    DEFAULTS=('Pix','TED','Débito em conta','Cheque','Cartão de débito')
    KINDS=('income','expense','transfer')

    @staticmethod
    def is_credit_card(name):
        key = ''.join(letter for letter in normalize('NFKD', str(name or '')).casefold()
                      if not combining(letter))
        return ' '.join(key.split()) == 'cartao de credito'

    @classmethod
    def archive_credit_card_default(cls, db):
        ids = [(mid,) for mid, name in db.execute('SELECT id,name FROM payment_methods WHERE archived=0')
               if cls.is_credit_card(name)]
        db.executemany('UPDATE payment_methods SET archived=1 WHERE id=?', ids)

    def __init__(self,accounts):self.accounts=accounts

    def list(self):
        with self.accounts.connect() as db:
            scopes={}
            for mid,kind in db.execute('SELECT method_id,kind FROM payment_method_kinds ORDER BY kind'):
                scopes.setdefault(mid,[]).append(kind)
            return [dict(id=r[0],name=r[1],archived=bool(r[2]) or self.is_credit_card(r[1]),kinds=scopes.get(r[0],[])) for r in db.execute('SELECT id,name,archived FROM payment_methods ORDER BY name COLLATE NOCASE')]

    def archive(self,data):
        identity,archived=data.get('method_id'),data.get('archived')
        if type(identity) is not int or type(archived) is not bool:
            raise FinanceValidationError('Meio de pagamento inválido.')
        with self.accounts.connect() as db:
            if not archived:
                row = db.execute('SELECT name FROM payment_methods WHERE id=?', (identity,)).fetchone()
                if row and self.is_credit_card(row[0]):
                    raise FinanceValidationError('Registre compras no crédito em Cartões. Este meio permanece no histórico.')
            if db.execute('UPDATE payment_methods SET archived=? WHERE id=?',(int(archived),identity)).rowcount != 1:
                raise FinanceValidationError('Meio de pagamento não encontrado.')

    def create(self,data):
        return self.save(data)

    def save(self,data,method_id=None):
        name=data.get('name')
        if not isinstance(name,str) or not 1<=len(name.strip())<=80:
            raise FinanceValidationError('Informe um nome com até 80 caracteres.')
        if self.is_credit_card(name):
            raise FinanceValidationError('Registre compras no crédito em Cartões. Escolha outro nome para o meio de pagamento.')
        kinds=data.get('kinds')
        if not isinstance(kinds,list) or not kinds or any(not isinstance(k,str) or k not in self.KINDS for k in kinds):
            raise FinanceValidationError('Selecione receitas, despesas ou transferências para este meio.')
        if method_id is not None and type(method_id) is not int:
            raise FinanceValidationError('Meio de pagamento inválido.')
        with self.accounts.write_lock, self.accounts.connect() as db:
            check_unique_name(db.execute('SELECT id,name FROM payment_methods'),name.strip(),
                              'Já existe um meio de pagamento com esse nome.',method_id)
            if method_id is None:
                method_id=db.execute('INSERT INTO payment_methods(name) VALUES (?)',(name.strip(),)).lastrowid
            elif db.execute('UPDATE payment_methods SET name=? WHERE id=?',(name.strip(),method_id)).rowcount!=1:
                raise FinanceValidationError('Meio de pagamento não encontrado.')
            db.execute('DELETE FROM payment_method_kinds WHERE method_id=?',(method_id,))
            db.executemany('INSERT INTO payment_method_kinds(method_id,kind) VALUES (?,?)',[(method_id,k) for k in sorted(set(kinds))])
            return method_id

    @staticmethod
    def validate(db,value,kind,current=None):
        if type(value) is int:
            row = db.execute('SELECT name FROM payment_methods WHERE id=?', (value,)).fetchone()
            if row and PaymentMethods.is_credit_card(row[0]) and db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cards'").fetchone():
                count, active = db.execute('SELECT COUNT(*),MAX(a.active) FROM cards c JOIN accounts a ON a.id=c.account_id').fetchone()
                if value != current or not count:
                    raise card_destination_error(registered=bool(count), active=bool(active), field='payment_method_id')
            elif row and PaymentMethods.is_credit_card(row[0]) and value != current:
                raise card_destination_error(registered=False, active=False, field='payment_method_id')
        if value is not None and value != current and db.execute('SELECT 1 FROM payment_methods WHERE id=? AND archived=1',(value,)).fetchone():
            raise FinanceValidationError('Este meio está arquivado. Reative-o antes de usar em novo lançamento.', field='payment_method_id')
        if value is not None and (type(value) is not int or not db.execute('SELECT 1 FROM payment_methods WHERE id=?',(value,)).fetchone()):
            raise FinanceValidationError('Selecione um meio de pagamento válido.', field='payment_method_id')
        if value is not None and value!=current and not db.execute('SELECT 1 FROM payment_method_kinds WHERE method_id=? AND kind=?',(value,kind)).fetchone():
            raise FinanceValidationError('Este meio não está disponível para o tipo de lançamento escolhido.', field='payment_method_id')
        return value
