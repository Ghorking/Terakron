"""Private, indexed filling models. Models never create scheduled operations."""
import hashlib,json,re,unicodedata


class EntryTemplates:
    LEDGER=frozenset(('movement','movement-with-attachment','planned','recurring','edit-entry','edit-entry-with-attachments','realize-entry','edit-occurrence','realize-occurrence'))
    CARD=frozenset(('card-purchases','card-recurring','card-fixed','card-purchase-edit'))
    ACTIONS=LEDGER|CARD
    PREVIEWS=frozenset(('card-purchase-preview','card-recurring-preview','card-fixed-preview','card-purchase-edit-preview'))
    FIELDS=frozenset(('account_id','destination_id','kind','description','amount','day','expected_day','category_id','contact_id','payment_method_id','frequency','interval','count','first_paid','card_id','member_id','purchased','installments','first_installment','realize','invoice_month','state'))

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS entry_templates(id INTEGER PRIMARY KEY,actor INTEGER NOT NULL,
            scope TEXT NOT NULL CHECK(scope IN('ledger','card')),lookup_key TEXT NOT NULL,search TEXT NOT NULL,
            description TEXT NOT NULL,payload TEXT NOT NULL CHECK(json_valid(payload)),updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(actor,lookup_key))''')
        db.execute('CREATE INDEX IF NOT EXISTS entry_template_search ON entry_templates(actor,scope,search)')

    @staticmethod
    def normalize(value):return ' '.join(''.join(c for c in unicodedata.normalize('NFD',value.casefold()) if not unicodedata.combining(c)).split())

    @classmethod
    def capture(cls,db,actor,action,data,result):
        if action not in cls.ACTIONS:raise ValueError('Este lançamento não permite salvar modelo.')
        scope='ledger' if action in cls.LEDGER else 'card'
        payload={k:v for k,v in data.items() if k in cls.FIELDS}
        description=payload.get('description','').strip()
        if not description or len(description)>160:raise ValueError('Informe a descrição para salvar o modelo.')
        payload['description']=description
        if scope=='ledger':
            payload['status']='planned' if action=='planned' or result.get('state') in (0,1) else 'movements'
            payload['repeat']=action=='recurring'
            if action=='recurring':payload['status']='movements' if data.get('first_paid') else 'planned'
        else:
            payload['repetition']='fixed' if action=='card-fixed' else 'fixed' if action=='card-recurring' else 'installment' if data.get('installments',1)>1 else 'single'
        search=cls.normalize(description)
        identity=[scope,search,*[payload.get(k) for k in ('kind','account_id','destination_id','card_id','member_id')]]
        key=hashlib.sha256(json.dumps(identity,ensure_ascii=True).encode()).hexdigest()
        if not db.execute('SELECT 1 FROM entry_templates WHERE actor=? AND lookup_key=?',(actor,key)).fetchone() and db.execute('SELECT count(*) FROM entry_templates WHERE actor=?',(actor,)).fetchone()[0]>=1000:raise ValueError('Limite de modelos atingido. Desmarque Salvar como modelo para concluir o lançamento.')
        db.execute('''INSERT INTO entry_templates(actor,scope,lookup_key,search,description,payload) VALUES(?,?,?,?,?,?)
            ON CONFLICT(actor,lookup_key) DO UPDATE SET search=excluded.search,description=excluded.description,payload=excluded.payload,updated_at=CURRENT_TIMESTAMP''',(actor,scope,key,search,description,json.dumps(payload,ensure_ascii=False)))
        return db.execute('SELECT id FROM entry_templates WHERE actor=? AND lookup_key=?',(actor,key)).fetchone()[0]

    @classmethod
    def search(cls,db,actor,scope,query):
        if scope not in ('ledger','card') or not isinstance(query,str) or not 2<=len(query.strip())<=160:raise ValueError('Digite de 2 a 160 caracteres para buscar um modelo.')
        q=cls.normalize(query)
        rows=db.execute('SELECT id,description,payload FROM entry_templates WHERE actor=? AND scope=? AND search>=? AND search<? ORDER BY search,id LIMIT 21',(actor,scope,q,q+'\U0010ffff')).fetchall()
        return dict(rows=[dict(id=i,description=d,fields=json.loads(p)) for i,d,p in rows[:20]],truncated=len(rows)>20)
