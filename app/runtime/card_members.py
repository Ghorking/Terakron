"""Titular, dependentes e virtuais compartilham uma única conta e fatura."""
from finance_validation import FinanceValidationError, check_unique_name
from audit_trail import AuditTrail


class CardMembers:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def registration(data):
        """Validate the optional initial roster before creating any card records."""
        if type(data) is not dict or set(data) not in ({'main','dependents'}, {'main','dependents','virtuals'}):
            raise FinanceValidationError('Confira o titular e os dependentes do cartão.')
        main,dependents=data['main'],data['dependents']
        virtuals=data.get('virtuals', [])
        if type(main) is not str or type(dependents) is not list or type(virtuals) is not list or len(dependents)+len(virtuals)>20:
            raise FinanceValidationError('Informe um titular e até 20 dependentes ou virtuais.')
        main=main.strip() or 'Titular'
        names=[main]
        for name in dependents+virtuals:
            if type(name) is not str or not 1<=len(name.strip())<=80:
                raise FinanceValidationError('Informe o nome de cada portador com até 80 caracteres.')
            names.append(name.strip())
        if len(main)>80:
            raise FinanceValidationError('Informe o nome do titular com até 80 caracteres.')
        for index,name in enumerate(names):
            check_unique_name(enumerate(names[:index]),name,'Use nomes diferentes para os portadores deste cartão.')
        result = dict(main=main,dependents=names[1:1+len(dependents)])
        if virtuals:
            result['virtuals'] = names[1+len(dependents):]
        return result

    @classmethod
    def register_initial(cls,db,card_id,data):
        if not cls.enabled(db):
            raise FinanceValidationError('O cadastro de portadores não está disponível neste ambiente.')
        member_id=cls.default(db,card_id)
        db.execute('UPDATE card_members SET name=? WHERE id=?',(data['main'],member_id))
        db.executemany("INSERT INTO card_members(card_id,name,kind) VALUES(?,?,?)",
                       [(card_id,name,'dependent') for name in data['dependents']]
                       + [(card_id,name,'virtual') for name in data.get('virtuals', [])])

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_members(
            id INTEGER PRIMARY KEY,card_id INTEGER NOT NULL REFERENCES cards(id),
            name TEXT NOT NULL,kind TEXT NOT NULL CHECK(kind IN('main','dependent','virtual')),
            holder_id INTEGER REFERENCES card_members(id),active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)),
            revision INTEGER NOT NULL DEFAULT 1,UNIQUE(card_id,name))''')
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS card_one_main ON card_members(card_id) WHERE kind='main'")
        db.execute('''CREATE TABLE IF NOT EXISTS card_purchase_members(
            purchase_id INTEGER PRIMARY KEY REFERENCES card_purchases(id),member_id INTEGER NOT NULL REFERENCES card_members(id))''')
        for event in ('INSERT','UPDATE'):
            db.execute('CREATE TRIGGER IF NOT EXISTS card_member_match_'+event.lower()+' BEFORE '+event+''' ON card_purchase_members
                WHEN NOT EXISTS(SELECT 1 FROM card_purchases p JOIN card_members m ON m.card_id=p.card_id
                    WHERE p.id=NEW.purchase_id AND m.id=NEW.member_id)
                BEGIN SELECT RAISE(ABORT,'O portador deve pertencer ao mesmo cartão.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_member_assignment_update BEFORE UPDATE ON card_purchase_members
            WHEN card_purchase_edit_entry() IS NOT (SELECT entry_id FROM card_purchases WHERE id=OLD.purchase_id)
              OR OLD.purchase_id IS NOT NEW.purchase_id
            BEGIN SELECT RAISE(ABORT,'Use a edição própria para mudar o portador.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_member_assignment_delete BEFORE DELETE ON card_purchase_members
            BEGIN SELECT RAISE(ABORT,'A atribuição da compra preserva histórico.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_member_delete BEFORE DELETE ON card_members
            BEGIN SELECT RAISE(ABORT,'Inative o portador para preservar histórico.'); END''')
        db.execute("INSERT INTO card_members(card_id,name,kind) SELECT id,'Titular','main' FROM cards c WHERE NOT EXISTS(SELECT 1 FROM card_members m WHERE m.card_id=c.id AND m.kind='main')")
        db.execute('''INSERT INTO card_purchase_members SELECT p.id,m.id FROM card_purchases p JOIN card_members m ON m.card_id=p.card_id AND m.kind='main'
            WHERE NOT EXISTS(SELECT 1 FROM card_purchase_members x WHERE x.purchase_id=p.id)''')
        AuditTrail.install(db)

    @staticmethod
    def enabled(db):return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='card_members'").fetchone())

    @staticmethod
    def default(db,card_id):
        db.execute("INSERT INTO card_members(card_id,name,kind) SELECT ?,'Titular','main' WHERE NOT EXISTS(SELECT 1 FROM card_members WHERE card_id=? AND kind='main')",(card_id,card_id))
        return db.execute("SELECT id FROM card_members WHERE card_id=? AND kind='main'",(card_id,)).fetchone()[0]

    @staticmethod
    def validate(db,card_id,member_id):
        if type(member_id) is not int or not db.execute('SELECT 1 FROM card_members WHERE id=? AND card_id=? AND active=1',(member_id,card_id)).fetchone():
            raise FinanceValidationError('Selecione um portador ativo do cartão.', field='member_id')
        return member_id

    @staticmethod
    def attach(db,purchase_id,member_id):
        db.execute('INSERT INTO card_purchase_members VALUES(?,?) ON CONFLICT(purchase_id) DO UPDATE SET member_id=excluded.member_id',(purchase_id,member_id))

    @staticmethod
    def list(db,card_id):
        if type(card_id) is not int or card_id<1 or not db.execute('SELECT 1 FROM cards WHERE id=?',(card_id,)).fetchone():raise FinanceValidationError('Cartão inválido.')
        fields=('id','card_id','name','kind','holder_id','active','revision')
        return [dict(zip(fields,row)) for row in db.execute('SELECT '+','.join(fields)+' FROM card_members WHERE card_id=? ORDER BY kind,id',(card_id,))]

    def save(self,data):
        cid=data.get('card_id');mid=data.get('member_id');name=data.get('name');kind=data.get('kind');holder=data.get('holder_id')
        active=data.get('active');revision=data.get('expected_revision')
        if type(cid) is not int or cid<1 or not isinstance(name,str) or not 1<=len(name.strip())<=80:
            raise FinanceValidationError('Informe cartão e nome válidos.')
        if kind not in ('main','dependent','virtual') or type(active) is not bool:raise FinanceValidationError('Tipo ou situação do portador inválido.')
        with self.accounts.write_lock,self.accounts.mutation() as db:
            if not db.execute('SELECT 1 FROM cards WHERE id=?',(cid,)).fetchone():raise FinanceValidationError('Cartão inválido.')
            if holder is not None:
                if kind!='virtual' or type(holder) is not int or not db.execute("SELECT 1 FROM card_members WHERE id=? AND card_id=? AND kind!='virtual' AND active=1",(holder,cid)).fetchone():raise FinanceValidationError('Titular do cartão virtual inválido.')
            check_unique_name(db.execute('SELECT id,name FROM card_members WHERE card_id=?',(cid,)),name.strip(),
                              'Já existe um portador com esse nome neste cartão.',mid)
            if mid is None:
                if revision!=0:raise FinanceValidationError('Revisão inválida.')
                if kind=='main':
                    current=db.execute("SELECT id,name,active,revision FROM card_members WHERE card_id=? AND kind='main'",(cid,)).fetchone()
                    if current:
                        main_id,main_name,main_active,main_revision=current
                        if (main_name,main_active,main_revision)!=('Titular',1,1) or not active:
                            raise FinanceValidationError('Este cartão já tem um titular. Use Editar no cadastro dele.',field='name')
                        # Name the initial holder in place so existing purchases retain their member ID.
                        db.execute('UPDATE card_members SET name=?,revision=revision+1 WHERE id=?',(name.strip(),main_id))
                        return dict(member_id=main_id)
                mid=db.execute('INSERT INTO card_members(card_id,name,kind,holder_id,active) VALUES(?,?,?,?,?)',(cid,name.strip(),kind,holder,int(active))).lastrowid
            else:
                if type(mid) is not int or type(revision) is not int or revision<1:raise FinanceValidationError('Portador e revisão inválidos.')
                old=db.execute('SELECT kind FROM card_members WHERE id=? AND card_id=? AND revision=?',(mid,cid,revision)).fetchone()
                if not old:raise FinanceValidationError('O portador mudou. Reabra o cadastro.')
                if kind!=old[0]:raise FinanceValidationError('O tipo do portador é permanente; inative e cadastre outro se necessário.')
                if holder==mid:raise FinanceValidationError('Um portador não pode ser seu próprio titular.')
                if not active and db.execute('SELECT 1 FROM card_members WHERE holder_id=? AND active=1',(mid,)).fetchone():raise FinanceValidationError('Inative primeiro os cartões virtuais deste portador.')
                db.execute('UPDATE card_members SET name=?,holder_id=?,active=?,revision=revision+1 WHERE id=?',(name.strip(),holder,int(active),mid))
            return dict(member_id=mid)
