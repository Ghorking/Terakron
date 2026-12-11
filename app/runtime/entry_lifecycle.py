from finance_validation import DIFFERENT_ACCOUNTS, FinanceValidationError, FUTURE_REALIZED, INVALID_DATE, POSITIVE_AMOUNT
from account_dates import has_zero_card_opening, initial_date_error, initial_date_error_for, today_in_sao_paulo
"""Ciclo de vida avulso: planejamento separado da realização financeira."""
import hashlib
import json
import re
from datetime import date
from contacts import Contacts
from payment_methods import PaymentMethods
from occurrence_lifecycle_reference import occurrence_reference


class EntryLifecycle:
    LABELS={0:'A definir',1:'Previsto',2:'Confirmado',3:'Conciliado'}
    COLUMNS=('id','state','kind','account_id','destination_id','description','cents','category_id','contact_id','payment_method_id','expected_day','realized_day','reconciled_day','movement_id','transfer_id','revision','reason','deleted')

    def __init__(self,accounts):self.accounts=accounts

    @classmethod
    def install(cls,db):
        db.execute('CREATE TABLE IF NOT EXISTS lifecycle_schema(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL)')
        version=db.execute('SELECT version FROM lifecycle_schema WHERE id=1').fetchone()
        if version and version[0]!=1:raise ValueError('Versão dos estados incompatível. Preserve o banco e atualize o aplicativo.')
        db.execute('''CREATE TABLE IF NOT EXISTS lifecycle_entries(
        id INTEGER PRIMARY KEY,state INTEGER NOT NULL CHECK(state BETWEEN 0 AND 3),kind TEXT NOT NULL CHECK(kind IN ('income','expense','transfer')),
        account_id INTEGER NOT NULL REFERENCES accounts(id),destination_id INTEGER REFERENCES accounts(id),description TEXT NOT NULL,
        cents INTEGER NOT NULL CHECK(cents>0),category_id INTEGER REFERENCES categories(id),contact_id INTEGER REFERENCES contacts(id),payment_method_id INTEGER REFERENCES payment_methods(id),
        expected_day TEXT,realized_day TEXT,reconciled_day TEXT,movement_id INTEGER UNIQUE REFERENCES movements(id),transfer_id INTEGER UNIQUE REFERENCES transfers(id),
        revision INTEGER NOT NULL DEFAULT 1,reason TEXT NOT NULL DEFAULT '',deleted INTEGER NOT NULL DEFAULT 0 CHECK(deleted IN (0,1)),
        CHECK(movement_id IS NULL OR transfer_id IS NULL),CHECK(state=0 OR expected_day IS NOT NULL),
        CHECK(state!=3 OR (realized_day IS NOT NULL AND reconciled_day IS NOT NULL AND (movement_id IS NOT NULL OR transfer_id IS NOT NULL))),
        CHECK(state=3 OR reconciled_day IS NULL),CHECK(state>=2 OR realized_day IS NULL),
        CHECK((realized_day IS NULL AND movement_id IS NULL AND transfer_id IS NULL) OR (realized_day IS NOT NULL AND (movement_id IS NOT NULL OR transfer_id IS NOT NULL))),
        CHECK((kind='transfer' AND destination_id IS NOT NULL AND destination_id!=account_id AND movement_id IS NULL AND category_id IS NULL AND contact_id IS NULL)
        OR (kind IN ('income','expense') AND destination_id IS NULL AND transfer_id IS NULL)))''')
        if 'deleted' not in {r[1] for r in db.execute('PRAGMA table_info(lifecycle_entries)')}:
            db.execute('ALTER TABLE lifecycle_entries ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0 CHECK(deleted IN (0,1))')
        db.execute('CREATE INDEX IF NOT EXISTS lifecycle_pending ON lifecycle_entries(realized_day,deleted,expected_day,id)')
        db.execute('INSERT OR IGNORE INTO lifecycle_schema(id,version) VALUES(1,1)')
        db.execute('CREATE TABLE IF NOT EXISTS lifecycle_commands(request_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,result TEXT NOT NULL)')
        db.execute('''CREATE TABLE IF NOT EXISTS lifecycle_events(id INTEGER PRIMARY KEY,entry_id INTEGER NOT NULL REFERENCES lifecycle_entries(id),
        happened_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,actor TEXT NOT NULL,action TEXT NOT NULL,before_data TEXT,after_data TEXT NOT NULL)''')
        def snapshot(prefix):return 'json_object('+','.join("'"+c+"',"+prefix+'.'+c for c in cls.COLUMNS)+')'
        for event in ('INSERT','UPDATE'):
            before='NULL' if event=='INSERT' else snapshot('OLD')
            db.execute('CREATE TRIGGER IF NOT EXISTS lifecycle_event_'+event.lower()+' AFTER '+event+' ON lifecycle_entries BEGIN INSERT INTO lifecycle_events(entry_id,actor,action,before_data,after_data) VALUES(NEW.id,audit_actor(),audit_action(),'+before+','+snapshot('NEW')+'); END')
        for table,column,fields in [('movements','movement_id',('account_id','description','day','cents','category_id','contact_id','payment_method_id','deleted')),('transfers','transfer_id',('source_id','destination_id','description','day','cents','payment_method_id','deleted'))]:
            changed=' OR '.join('OLD.'+f+' IS NOT NEW.'+f for f in fields)
            db.execute('CREATE TRIGGER IF NOT EXISTS lifecycle_invalidate_'+table+' AFTER UPDATE ON '+table+' WHEN '+changed+' BEGIN UPDATE lifecycle_entries SET state=2,reconciled_day=NULL,realized_day=NEW.day,revision=revision+1,reason=\'Lançamento alterado: conferir novamente.\' WHERE '+column+'=NEW.id; END')

    @staticmethod
    def day(value,label,required=False,past=False,*,field=None):
        if value is None or value=='':
            if required:raise FinanceValidationError('Informe '+label+'.',field=field)
            return None
        try:result=date.fromisoformat(value)
        except (ValueError,TypeError):raise FinanceValidationError(INVALID_DATE,field=field) from None
        if result.isoformat()!=value:raise FinanceValidationError(INVALID_DATE,field=field)
        if past and result > today_in_sao_paulo():raise FinanceValidationError(FUTURE_REALIZED,field=field)
        return value

    @staticmethod
    def identity(value,label):
        if type(value) is not int or value<1:raise FinanceValidationError(label+' inválido.')
        return value

    def _get(self,db,identity):
        self.identity(identity,'Lançamento')
        row=db.execute('SELECT '+','.join(self.COLUMNS)+' FROM lifecycle_entries WHERE id=?',(identity,)).fetchone()
        if not row:raise FinanceValidationError('Lançamento não encontrado.')
        item=dict(zip(self.COLUMNS,row))
        if item['movement_id']:
            live=db.execute('SELECT account_id,description,cents,day,category_id,contact_id,payment_method_id,deleted FROM movements WHERE id=?',(item['movement_id'],)).fetchone()
            if not live or live[7]:
                raise FinanceValidationError('Restaure o lançamento antes de alterar seu estado.',code='203')
            item.update(account_id=live[0],description=live[1],cents=abs(live[2]),realized_day=live[3],category_id=live[4],contact_id=live[5],payment_method_id=live[6],kind='income' if live[2]>0 else 'expense')
        elif item['transfer_id']:
            live=self.accounts.transfers.existing(db,item['transfer_id'])
            if live[5]:
                raise FinanceValidationError('Restaure a transferência antes de alterar seu estado.',code='203')
            item.update(account_id=live[0],destination_id=live[1],cents=live[2],realized_day=live[3],description=live[4],payment_method_id=live[6])
        item['realized']=item['realized_day'] is not None
        item['label']=self.LABELS[item['state']]
        reference=occurrence_reference(db,identity)
        if reference:item['occurrence']=reference
        self.accounts.annotate_cards([item])
        return item

    def get(self,identity):
        with self.accounts.connect() as db:return self._get(db,identity)

    def peek(self,*,movement_id=None,transfer_id=None):
        """Consulta legado sem adotar nem escrever metadados por uma leitura."""
        if (movement_id is None)==(transfer_id is None):raise FinanceValidationError('Escolha um lançamento ou uma transferência.')
        field='movement_id' if movement_id is not None else 'transfer_id'
        identity=movement_id if movement_id is not None else transfer_id
        self.identity(identity,'Identificador')
        with self.accounts.connect() as db:
            existing=db.execute('SELECT id FROM lifecycle_entries WHERE '+field+'=?',(identity,)).fetchone()
            if existing:return self._get(db,existing[0])
            if movement_id is not None:
                row=db.execute('SELECT account_id,description,cents,day,category_id,contact_id,payment_method_id,transfer_id,deleted FROM movements WHERE id=?',(identity,)).fetchone()
                if not row or row[7] or row[8]:raise FinanceValidationError('Escolha um realizado ativo; consulte transferências pelas duas contas.')
                aid,description,cents,day,category,contact,method=row[:7];kind='income' if cents>0 else 'expense';destination=None
            else:
                aid,destination,cents,day,description,deleted,method=self.accounts.transfers.existing(db,identity)
                if deleted:raise FinanceValidationError('Restaure a transferência primeiro.')
                kind='transfer';category=contact=None
            item=dict(id=None,state=2,kind=kind,account_id=aid,destination_id=destination,description=description,cents=abs(cents),category_id=category,contact_id=contact,payment_method_id=method,expected_day=day,realized_day=day,reconciled_day=None,movement_id=movement_id,transfer_id=transfer_id,revision=0,reason='',deleted=0,realized=True,label=self.LABELS[2])
            item['legacy_signature']=hashlib.sha256(json.dumps(item,sort_keys=True).encode()).hexdigest()
            return item

    @staticmethod
    def command_key(key):
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{10,100}',key):raise FinanceValidationError('Identificador da operação inválido.')
        # A aplicação atual tem um titular; namespace vem do servidor, nunca do formulário.
        return hashlib.sha256(('owner:1:'+key).encode()).hexdigest()

    def result(self,key):
        with self.accounts.connect() as db:
            row=db.execute('SELECT result FROM lifecycle_commands WHERE request_key=?',(self.command_key(key),)).fetchone()
            return self._get(db,json.loads(row[0])['id']) if row else None

    def plans(self,include_deleted=False):
        with self.accounts.connect() as db:
            rows=db.execute('''SELECT id FROM lifecycle_entries e WHERE realized_day IS NULL AND (? OR deleted=0)
            AND (expected_day IS NULL OR NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id))
            AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o LEFT JOIN recurrences r ON r.id=o.recurrence_id LEFT JOIN transfer_recurrences t ON t.id=o.transfer_recurrence_id WHERE o.entry_id=e.id AND COALESCE(r.active,t.active,0)=0)
            ORDER BY expected_day IS NOT NULL,expected_day,id LIMIT 201''',(bool(include_deleted),)).fetchall()
            return dict(rows=[self._get(db,r[0]) for r in rows[:200]],truncated=len(rows)>200)

    def change_deleted(self,data):
        if type(data.get('deleted')) is not bool:raise FinanceValidationError('Situação inválida.')
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            previous=self._get(db,data.get('entry_id'))
            if previous.get('occurrence'):return self.accounts.occurrence_lifecycle.cancel(data)
            if previous['realized']:raise FinanceValidationError('Use a exclusão do realizado no extrato.')
            if type(data.get('expected_revision')) is not int or data['expected_revision']!=previous['revision']:raise FinanceValidationError('O lançamento mudou. Recarregue antes de alterar.')
            db.execute('UPDATE lifecycle_entries SET deleted=?,revision=revision+1 WHERE id=?',(int(data['deleted']),previous['id']))
            return self._get(db,previous['id'])

    def save(self,data,*,occurrence=False,realization=False,convert_to_transfer=False,return_to_plan=False):
        if not isinstance(data,dict):raise FinanceValidationError('Dados inválidos.')
        key=self.command_key(data.get('request_key'))
        digest=hashlib.sha256(json.dumps({k:v for k,v in data.items() if k!='_negative_confirmation'},sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            replay=db.execute('SELECT payload_hash,result FROM lifecycle_commands WHERE request_key=?',(key,)).fetchone()
            if replay:
                if replay[0]!=digest:raise FinanceValidationError('Identificador já usado para outros dados.')
                # O comando não é reexecutado; mostrar o estado atual se outro
                # fluxo tiver editado/invalido a conferência depois da gravação.
                return self._get(db,json.loads(replay[1])['id'])
            previous=self._get(db,data['entry_id']) if data.get('entry_id') is not None else None
            if previous and previous.get('occurrence') and not previous['realized'] and not occurrence:raise FinanceValidationError('Edite o planejamento pelo pop-up da ocorrência.')
            if previous is None and (data.get('movement_id') is not None or data.get('transfer_id') is not None):
                legacy=self.peek(movement_id=data.get('movement_id'),transfer_id=data.get('transfer_id'))
                if legacy['id'] is not None or data.get('expected_revision')!=0 or data.get('legacy_signature')!=legacy['legacy_signature']:raise FinanceValidationError('O lançamento mudou. Recarregue antes de salvar.')
                previous=self.adopt(movement_id=data.get('movement_id'),transfer_id=data.get('transfer_id'))
                data=dict(data,expected_revision=previous['revision'])
            if previous and previous['deleted']:raise FinanceValidationError('Restaure a previsão antes de editar.')
            if previous and (type(data.get('expected_revision')) is not int or data['expected_revision']!=previous['revision']):raise FinanceValidationError('O lançamento mudou. Recarregue antes de salvar.')
            state=data.get('state')
            if type(state) is not int or state not in self.LABELS:raise FinanceValidationError('Escolha um estado válido.')
            if return_to_plan and (state!=1 or not previous or not previous['realized']
                                   or previous['state']!=2 or previous.get('occurrence')):
                raise FinanceValidationError('Selecione um lançamento avulso realizado para voltar a previsto.')
            if previous and previous['realized'] and state in (0,1) and not return_to_plan:raise FinanceValidationError('Uma realização não pode ser desfeita pela troca de estado.')
            reason=data.get('reason','')
            if not isinstance(reason,str) or len(reason.strip())>200:raise FinanceValidationError('Motivo inválido.')
            if previous and previous['state']==3 and state!=3 and not reason.strip():raise FinanceValidationError('Informe o motivo para desfazer a conciliação; a realização será preservada.')
            expected=self.day(data.get('expected_day'),'a data prevista',state!=0,field='expected_day')
            realized=self.day(data.get('realized_day',previous['realized_day'] if previous else None),'a data efetiva',state==3,past=True,field='realized_day')
            if previous and previous['realized'] and not return_to_plan and realized!=previous['realized_day'] and (realized is None or data.get('confirm_financial_edit') is not True):raise FinanceValidationError('Confirme a alteração da data efetiva, preservando a realização.')
            explicit_realization=realization and realized is not None and state==2 and previous and not previous['realized'] and data.get('confirm_realization') is True
            if realization and not explicit_realization:raise FinanceValidationError('Realização assistida exige uma previsão e confirmação explícita.')
            if realized and not (previous and previous['realized']) and state!=3 and not explicit_realization:raise FinanceValidationError('Confirme realização e conferência para efetivar este lançamento.')
            if state==3 and not (previous and previous['realized']) and data.get('confirm_realization') is not True:raise FinanceValidationError('Confirme que a operação realmente aconteceu.')
            kind=data.get('kind');aid=self.identity(data.get('account_id'),'Conta');destination=data.get('destination_id')
            if kind not in ('income','expense','transfer'):raise FinanceValidationError('Natureza inválida.')
            if previous and previous['realized'] and (kind=='transfer')!=(previous['kind']=='transfer') and not (convert_to_transfer and kind=='transfer'):raise FinanceValidationError('Preserve a natureza da operação realizada.')
            cents=self.accounts.parse_amount(data.get('amount'))
            description=data.get('description')
            if cents <= 0:
                raise FinanceValidationError(POSITIVE_AMOUNT, field='amount')
            if not isinstance(description,str) or not 1<=len(description.strip())<=160:
                raise FinanceValidationError('Informe uma descrição com até 160 caracteres.', field='description')
            ids=[aid]
            if kind=='transfer':
                self.identity(destination,'Destino')
                if destination==aid:raise FinanceValidationError(DIFFERENT_ACCOUNTS, field='destination_id')
                if data.get('category_id') is not None or data.get('contact_id') is not None:raise FinanceValidationError('Transferência não usa categoria ou pessoa.')
                ids.append(destination)
            elif destination is not None:raise FinanceValidationError('Destino é exclusivo de transferências.')
            for identity in ids:
                account=db.execute('SELECT active,initial_day,name FROM accounts WHERE id=?',(identity,)).fetchone()
                historical=previous and previous['realized'] and identity in (previous['account_id'],previous['destination_id'])
                if not account or (not account[0] and not historical):raise FinanceValidationError('Escolha uma conta ativa.')
                for label,day in (('prevista',expected),('efetiva',realized)):
                    if account[1] and day and day<account[1] and not has_zero_card_opening(db,identity):
                        raise initial_date_error_for(db,identity,day,account[1],label)
            current_category=previous['category_id'] if previous and previous['realized'] else None
            category=self.accounts.check_category(db,data.get('category_id'),kind,current_category) if kind!='transfer' else None
            contact=Contacts.validate(db,data.get('contact_id'),previous['contact_id'] if previous and previous['realized'] else None)
            method=PaymentMethods.validate(db,data.get('payment_method_id'),kind,previous['payment_method_id'] if previous and previous['realized'] else None)
            movement=previous['movement_id'] if previous else None;transfer=previous['transfer_id'] if previous else None
            operation=dict(account_id=aid,source_id=aid,destination_id=destination,kind=kind,description=description.strip(),amount=f'{cents//100}.{cents%100:02d}',day=realized,category_id=data.get('category_id'),contact_id=contact,payment_method_id=method)
            financial=dict(kind=kind,account_id=aid,destination_id=destination,description=description.strip(),cents=cents,category_id=data.get('category_id'),contact_id=contact,payment_method_id=method,realized_day=realized)
            proof_fields=('kind','account_id','destination_id','cents','payment_method_id','realized_day')
            preserve_proof=bool(previous and previous['state']==3 and state==3 and all(previous[field]==financial[field] for field in proof_fields))
            if state==3 and data.get('checked') is not True and not preserve_proof:raise FinanceValidationError('Confirme a conferência com extrato, fatura ou comprovante.')
            proof_day=previous['reconciled_day'] if preserve_proof and data.get('checked') is not True else data.get('reconciled_day',today_in_sao_paulo().isoformat())
            reconciled=self.day(proof_day,'a data de conferência',True,past=True,field='reconciled_day') if state==3 else None
            if reconciled and realized and reconciled<realized:raise FinanceValidationError('A conferência não pode ser anterior à realização.',field='reconciled_day')
            unchanged=previous and previous['realized'] and all(previous[field]==value for field,value in financial.items())
            if return_to_plan:
                if transfer is not None:
                    self.accounts.transfers.change_deleted(dict(transfer_id=transfer,deleted=True))
                else:
                    db.execute('UPDATE movements SET deleted=1 WHERE id=?', (movement,))
                movement=transfer=None
            elif realized and not unchanged:
                if kind=='transfer':
                    transfer=self.accounts.transfers.save(dict(operation,transfer_id=transfer),
                        original_movement_id=movement if convert_to_transfer else None)
                    movement=None
                else:
                    saved=self.accounts.add_movement(operation,movement_id=movement)
                    if movement is None:movement=saved
            values=(state,kind,aid,destination,description.strip(),cents,data.get('category_id'),contact,method,expected,realized,reconciled,movement,transfer,reason.strip())
            fields=('state','kind','account_id','destination_id','description','cents','category_id','contact_id','payment_method_id','expected_day','realized_day','reconciled_day','movement_id','transfer_id','reason')
            if previous:
                db.execute('UPDATE lifecycle_entries SET '+','.join(f+'=?' for f in fields)+',revision=revision+1 WHERE id=?',values+(previous['id'],));identity=previous['id']
            else:identity=db.execute('INSERT INTO lifecycle_entries('+','.join(fields)+') VALUES('+','.join('?' for _ in fields)+')',values).lastrowid
            if realization and movement is not None:
                from investment_settlement import attach_pending_note_pdf
                attach_pending_note_pdf(db,identity)
            result=self._get(db,identity)
            db.execute('INSERT INTO lifecycle_commands(request_key,payload_hash,result) VALUES(?,?,?)',(key,digest,json.dumps(result,ensure_ascii=True)))
            return result

    def adopt(self,*,movement_id=None,transfer_id=None):
        """Vincula realizado antigo sem reescrever valores, datas ou saldos."""
        if (movement_id is None)==(transfer_id is None):raise FinanceValidationError('Escolha um lançamento ou uma transferência.')
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            field='movement_id' if movement_id is not None else 'transfer_id';identity=movement_id if movement_id is not None else transfer_id
            self.identity(identity,'Identificador')
            existing=db.execute('SELECT id FROM lifecycle_entries WHERE '+field+'=?',(identity,)).fetchone()
            if existing:return self._get(db,existing[0])
            if movement_id is not None:
                row=db.execute('SELECT account_id,description,cents,day,category_id,contact_id,payment_method_id,transfer_id,deleted FROM movements WHERE id=?',(identity,)).fetchone()
                if not row or row[7] or row[8]:raise FinanceValidationError('Escolha um realizado ativo; transferências devem ser vinculadas pelas duas contas.')
                aid,description,cents,day,category,contact,method=row[:7];kind='income' if cents>0 else 'expense';destination=None
            else:
                aid,destination,cents,day,description,deleted,method=self.accounts.transfers.existing(db,identity)
                if deleted:raise FinanceValidationError('Restaure a transferência primeiro.')
                kind='transfer';category=contact=None
            self.day(day,'a data efetiva',True,past=True)
            entry=db.execute('INSERT INTO lifecycle_entries(state,kind,account_id,destination_id,description,cents,category_id,contact_id,payment_method_id,expected_day,realized_day,movement_id,transfer_id,reason) VALUES(2,?,?,?,?,?,?,?,?,?,?,?,?,?)',(kind,aid,destination,description,abs(cents),category,contact,method,day,day,movement_id,transfer_id,'Histórico realizado preservado.')).lastrowid
            return self._get(db,entry)

    def forecasts(self,start,end,account_id=None):
        self.day(start,'início',True);self.day(end,'fim',True)
        if start>end:raise FinanceValidationError('Intervalo inválido.')
        if account_id is not None:self.identity(account_id,'Conta')
        with self.accounts.connect() as db:
            rows=db.execute('SELECT id FROM lifecycle_entries e WHERE realized_day IS NULL AND deleted=0 AND expected_day BETWEEN ? AND ? AND (? IS NULL OR account_id=? OR destination_id=?) AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id) ORDER BY expected_day,id',(start,end,account_id,account_id,account_id)).fetchall()
            return [self._get(db,row[0]) for row in rows]
