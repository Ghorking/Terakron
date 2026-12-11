"""Pessoas/empresas reutilizáveis; dados adicionais opcionais e arquivo reversível."""
from finance_validation import FinanceValidationError, check_unique_name
import re


class Contacts:
    def __init__(self,accounts):self.accounts=accounts

    def list(self):
        with self.accounts.connect() as db:
            return [dict(id=r[0],name=r[1],address=r[2],phone=r[3],email=r[4],document=r[5],archived=bool(r[6])) for r in db.execute('SELECT id,name,address,phone,email,document,archived FROM contacts ORDER BY name COLLATE NOCASE')]

    @staticmethod
    def migrate(db):
        columns={r[1] for r in db.execute('PRAGMA table_info(contacts)')}
        for field in ('address','phone','email','document'):
            if field not in columns:db.execute(f"ALTER TABLE contacts ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")
        if 'archived' not in columns:db.execute('ALTER TABLE contacts ADD COLUMN archived INTEGER NOT NULL DEFAULT 0')
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS contact_document ON contacts(document) WHERE document!=''")

    @staticmethod
    def document(value):
        if not value:return ''
        if not isinstance(value,str) or len(value)>30 or not re.fullmatch(r'[A-Za-z0-9. /-]+',value):raise FinanceValidationError('Informe um CPF ou CNPJ válido.')
        value=re.sub(r'[. /-]','',value).upper()
        if len(set(value))==1:raise FinanceValidationError('Informe um CPF ou CNPJ válido.')
        if re.fullmatch(r'\d{11}',value):
            base=value[:9]
            for size in (10,11):
                remainder=sum(int(c)*w for c,w in zip(base,range(size,1,-1)))%11
                base+=str(0 if remainder<2 else 11-remainder)
        elif re.fullmatch(r'[A-Z0-9]{12}\d{2}',value):
            # Receita Federal: ASCII - 48; same modulo-11 for numeric and alpha CNPJ.
            base=value[:12]
            for weights in ((5,4,3,2,9,8,7,6,5,4,3,2),(6,5,4,3,2,9,8,7,6,5,4,3,2)):
                remainder=sum((ord(c)-48)*w for c,w in zip(base,weights))%11
                base+=str(0 if remainder<2 else 11-remainder)
        else:raise FinanceValidationError('Informe um CPF ou CNPJ válido.')
        if base!=value:raise FinanceValidationError('Dígitos verificadores do CPF/CNPJ inválidos.')
        return value

    def create(self,data):
        return self.save(data)

    def save(self,data,identity=None):
        name=data.get('name')
        if not isinstance(name,str) or not 1<=len(name.strip())<=120:
            raise FinanceValidationError('Informe nome ou razão social com até 120 caracteres.')
        with self.accounts.write_lock, self.accounts.connect() as db:
            previous=db.execute('SELECT address,phone,email,document FROM contacts WHERE id=?',(identity,)).fetchone() if type(identity) is int else None
            if identity is not None and (type(identity) is not int or not previous):raise FinanceValidationError('Pessoa não encontrada.')
            check_unique_name(db.execute('SELECT id,name FROM contacts'),name.strip(),
                              'Já existe um contato com esse nome.',identity)
            fields={}
            for number,(key,limit) in enumerate((('address',500),('phone',40),('email',254),('document',30))):
                value=data.get(key,previous[number] if previous else '')
                if not isinstance(value,str) or len(value.strip())>limit:raise ValueError('Campo '+key+' inválido ou muito longo.')
                fields[key]=value.strip()
            if fields['email'] and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',fields['email']):raise FinanceValidationError('Informe um e-mail válido.')
            if fields['phone'] and (not re.fullmatch(r'[+\d() .-]+',fields['phone']) or not 8<=len(re.sub(r'\D','',fields['phone']))<=15):raise FinanceValidationError('Informe um telefone válido, incluindo DDD/código do país.')
            fields['document']=self.document(fields['document'])
            values=(name.strip(),fields['address'],fields['phone'],fields['email'],fields['document'])
            if identity is None:return db.execute('INSERT INTO contacts(name,address,phone,email,document) VALUES (?,?,?,?,?)',values).lastrowid
            db.execute('UPDATE contacts SET name=?,address=?,phone=?,email=?,document=? WHERE id=?',values+(identity,))
            return identity

    def archive(self,data):
        identity,archived=data.get('contact_id'),data.get('archived')
        if type(identity) is not int or type(archived) is not bool:raise FinanceValidationError('Pessoa ou situação inválida.')
        with self.accounts.connect() as db:
            if db.execute('UPDATE contacts SET archived=? WHERE id=?',(int(archived),identity)).rowcount!=1:raise FinanceValidationError('Pessoa não encontrada.')

    @staticmethod
    def validate(db,value,current=None):
        if value is not None and (type(value) is not int or not db.execute('SELECT 1 FROM contacts WHERE id=?',(value,)).fetchone()):
            raise FinanceValidationError('Selecione um pagador ou recebedor válido.', field='contact_id')
        if value is not None and value!=current and db.execute('SELECT archived FROM contacts WHERE id=?',(value,)).fetchone()[0]:raise FinanceValidationError('Esta pessoa está arquivada. Reative ou escolha outra pessoa.')
        return value
