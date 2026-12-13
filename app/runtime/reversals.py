"""Candidato P41: estornos vinculados e atômicos, sem integração em produção."""
import hashlib
import json
from reversal_policy import ReversalPolicy, reversal_blocks_change
from finance_validation import FinanceValidationError


class Reversals:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def install(db):
        db.execute('CREATE TABLE IF NOT EXISTS reversal_schema(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL)')
        version=db.execute('SELECT version FROM reversal_schema WHERE id=1').fetchone()
        if version and version[0]!=1:raise ValueError('Versão dos estornos incompatível.')
        db.execute('''CREATE TABLE IF NOT EXISTS reversals(
            id INTEGER PRIMARY KEY,original_reference TEXT NOT NULL,
            original_movement_id INTEGER REFERENCES movements(id),original_transfer_id INTEGER REFERENCES transfers(id),
            entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
            movement_id INTEGER UNIQUE REFERENCES movements(id),transfer_id INTEGER UNIQUE REFERENCES transfers(id),
            cents INTEGER NOT NULL CHECK(cents>0),economic_kind TEXT NOT NULL CHECK(economic_kind IN ('income','expense','transfer')),
            category_id INTEGER REFERENCES categories(id),day TEXT NOT NULL,reason TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK((original_movement_id IS NULL)!=(original_transfer_id IS NULL)),
            CHECK((movement_id IS NULL)!=(transfer_id IS NULL)))''')
        db.execute('CREATE INDEX IF NOT EXISTS reversal_original ON reversals(original_reference)')
        db.execute('CREATE TABLE IF NOT EXISTS reversal_commands(request_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,reversal_id INTEGER NOT NULL REFERENCES reversals(id))')
        db.execute('''CREATE TABLE IF NOT EXISTS reversal_cancellations(reversal_id INTEGER PRIMARY KEY REFERENCES reversals(id),
            reason TEXT NOT NULL,actor TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        db.execute('''CREATE TABLE IF NOT EXISTS reversal_events(id INTEGER PRIMARY KEY,reversal_id INTEGER NOT NULL REFERENCES reversals(id),
            actor TEXT NOT NULL,action TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        db.execute("CREATE TRIGGER IF NOT EXISTS reversal_created AFTER INSERT ON reversals BEGIN INSERT INTO reversal_events(reversal_id,actor,action) VALUES(NEW.id,audit_actor(),audit_action()); END")
        for event in ('UPDATE','DELETE'):
            db.execute('CREATE TRIGGER IF NOT EXISTS reversal_immutable_'+event.lower()+' BEFORE '+event+" ON reversals BEGIN SELECT RAISE(ABORT,'Vínculo de estorno imutável.'); END")
            db.execute('CREATE TRIGGER IF NOT EXISTS reversal_cancel_immutable_'+event.lower()+' BEFORE '+event+" ON reversal_cancellations BEGIN SELECT RAISE(ABORT,'Cancelamento de estorno imutável.'); END")
        for table,field,original,columns in [
            ('movements','movement_id','original_movement_id',('account_id','cents','day','description','category_id','contact_id','payment_method_id','deleted','transfer_id')),
            ('transfers','transfer_id','original_transfer_id',('source_id','destination_id','cents','day','description','payment_method_id','deleted'))]:
            test='EXISTS(SELECT 1 FROM reversals WHERE '+field+'=OLD.id OR '+original+'=OLD.id)'
            if table=='movements':test+=' OR EXISTS(SELECT 1 FROM reversals WHERE transfer_id=OLD.transfer_id OR original_transfer_id=OLD.transfer_id)'
            changed=' OR '.join('OLD.'+c+' IS NOT NEW.'+c for c in columns)
            for event in ('UPDATE','DELETE'):
                guard = test
                if event == 'UPDATE':
                    guard = reversal_blocks_change('OLD.id', 'OLD.transfer_id') if table == 'movements' else reversal_blocks_change('NULL', 'OLD.id')
                when='('+guard+')'+(' AND ('+changed+')' if event=='UPDATE' else '')
                if event=='UPDATE':
                    linked='r.movement_id=OLD.id OR r.transfer_id=OLD.transfer_id' if table=='movements' else 'r.transfer_id=OLD.id'
                    same=' AND '.join('OLD.'+c+' IS NEW.'+c for c in columns if c!='deleted')
                    cancellation='OLD.deleted=0 AND NEW.deleted=1 AND '+same+' AND EXISTS(SELECT 1 FROM reversals r JOIN reversal_cancellations x ON x.reversal_id=r.id WHERE '+linked+')'
                    if table == 'movements':
                        card_delete = '''card_delete_movement()=OLD.id AND OLD.deleted=0 AND NEW.deleted=1 AND '''+same+''' AND
                            NOT EXISTS(SELECT 1 FROM reversals r WHERE r.original_movement_id=OLD.id
                                AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id))'''
                        cancellation = '('+cancellation+') OR ('+card_delete+')'
                    db.execute('DROP TRIGGER IF EXISTS reversal_protect_'+table+'_'+event.lower())
                    when+=' AND NOT ('+cancellation+')'
                db.execute('CREATE TRIGGER IF NOT EXISTS reversal_protect_'+table+'_'+event.lower()+' BEFORE '+event+' ON '+table+' WHEN '+when+" BEGIN SELECT RAISE(ABORT,'Lançamento com estorno vinculado: alteração financeira bloqueada.'); END")
        db.execute('INSERT OR IGNORE INTO reversal_schema(id,version) VALUES(1,1)')

    def original(self,db,reference):
        nature,identity=ReversalPolicy.reference(reference)
        if nature=='m':
            row=db.execute('SELECT account_id,cents,day,description,category_id,contact_id,payment_method_id,deleted,transfer_id FROM movements WHERE id=?',(identity,)).fetchone()
            if not row or row[8]:raise ValueError('Consulte a transferência completa, não uma ponta isolada.')
            aid,cents,day,description,category,contact,method,deleted=row[:8]
            item=dict(reference=reference,kind='income' if cents>0 else 'expense',account_id=aid,destination_id=None,cents=abs(cents),day=day,description=description,category_id=category,contact_id=contact,payment_method_id=method,deleted=bool(deleted),realized=True)
            field='movement_id'
        else:
            row=self.accounts.transfers.existing(db,identity)
            item=dict(reference=reference,kind='transfer',account_id=row[0],destination_id=row[1],cents=row[2],day=row[3],description=row[4],category_id=None,contact_id=None,payment_method_id=row[6],deleted=bool(row[5]),realized=True)
            field='transfer_id'
        item['is_reversal']=bool(db.execute('SELECT 1 FROM reversals WHERE '+field+'=?',(identity,)).fetchone())
        return item

    def _preview(self,db,reference):
        item=self.original(db,reference)
        if item['deleted'] or item['is_reversal']:raise ValueError('Escolha um realizado ativo que não seja outro estorno.')
        used=db.execute('SELECT COALESCE(SUM(cents),0) FROM reversals r WHERE original_reference=? AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id)',(reference,)).fetchone()[0]
        item['reversal_revision']=db.execute('SELECT (SELECT count(*) FROM reversals WHERE original_reference=?)+(SELECT count(*) FROM reversal_cancellations x JOIN reversals r ON r.id=x.reversal_id WHERE original_reference=?)',(reference,reference)).fetchone()[0]
        if not 0<=used<=item['cents']:raise ValueError('Histórico de estornos inconsistente.')
        return dict(original=item,used_cents=used,remaining_cents=item['cents']-used,signature=ReversalPolicy.signature(item,used))

    def preview(self,reference):
        with self.accounts.connect() as db:
            result=self._preview(db,reference)
            result['reversals']=[self.get(db,row[0]) for row in db.execute('SELECT id FROM reversals WHERE original_reference=? ORDER BY id',(reference,))]
            return result

    def result(self,key):
        with self.accounts.connect() as db:
            row=db.execute('SELECT reversal_id FROM reversal_commands WHERE request_key=?',(self.accounts.entry_lifecycle.command_key(key),)).fetchone()
            return self.get(db,row[0]) if row else None

    def annotate(self,rows):
        with self.accounts.connect() as db:
            returns={};originals={}
            for row in db.execute('SELECT r.id,r.original_reference,r.movement_id,r.transfer_id,r.category_id,r.economic_kind,x.reversal_id IS NOT NULL FROM reversals r LEFT JOIN reversal_cancellations x ON x.reversal_id=r.id'):
                rid,reference,mid,tid,category,kind,canceled=row
                returns[('t:'+str(tid)) if tid else 'm:'+str(mid)]=dict(reversal_id=rid,reversal_of=reference,reversal_canceled=canceled,economic_category_id=category,economic_kind=kind)
                originals.setdefault(reference,[]).append(rid)
            result=[]
            for row in rows:
                item=dict(row);reference='t:'+str(item['transfer_id']) if item.get('transfer_id') else 'm:'+str(item.get('id'))
                if reference in returns:item.update(returns[reference])
                if reference in originals:item['linked_reversals']=originals[reference]
                result.append(item)
            return result

    def get(self,db,identity):
        row=db.execute('SELECT id,original_reference,entry_id,movement_id,transfer_id,cents,economic_kind,category_id,day,reason FROM reversals WHERE id=?',(identity,)).fetchone()
        if not row:raise FinanceValidationError('Estorno não encontrado. Atualize o extrato e confira o lançamento.',field='reversal_id')
        result=dict(zip(('id','original_reference','entry_id','movement_id','transfer_id','cents','economic_kind','category_id','day','reason'),row))
        cancellation=db.execute('SELECT reason,actor,created_at FROM reversal_cancellations WHERE reversal_id=?',(identity,)).fetchone()
        result['canceled']=bool(cancellation)
        result['cancellation']=dict(zip(('reason','actor','created_at'),cancellation)) if cancellation else None
        return result

    def save(self,data):
        if not isinstance(data,dict):raise ValueError('Dados inválidos.')
        allowed={'reference','amount','day','description','reason','signature','confirmed','request_key','_negative_confirmation'}
        if set(data)-allowed:raise ValueError('Campos não permitidos no estorno.')
        key=self.accounts.entry_lifecycle.command_key(data.get('request_key'))
        digest=hashlib.sha256(json.dumps({k:v for k,v in data.items() if k!='_negative_confirmation'},sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            replay=db.execute('SELECT payload_hash,reversal_id FROM reversal_commands WHERE request_key=?',(key,)).fetchone()
            if replay:
                if replay[0]!=digest:raise ValueError('Identificador já usado para outros dados.')
                return self.get(db,replay[1])
            preview=self._preview(db,data.get('reference'));original=preview['original']
            request=dict(data,cents=self.accounts.parse_amount(data.get('amount')))
            plan=ReversalPolicy.plan(original,preview['used_cents'],request)
            amount=f"{plan['cents']//100}.{plan['cents']%100:02d}"
            # Complementos de natureza incompatível não são transportados para a contrapartida.
            if plan['kind']=='transfer':
                tid=self.accounts.transfers.save(dict(source_id=plan['account_id'],destination_id=plan['destination_id'],amount=amount,day=plan['day'],description=plan['description']))
                entry=self.accounts.entry_lifecycle.adopt(transfer_id=tid);mid=None
            else:
                mid=self.accounts.add_movement(dict(kind=plan['kind'],account_id=plan['account_id'],day=plan['day'],amount=amount,description=plan['description']))
                entry=self.accounts.entry_lifecycle.adopt(movement_id=mid);tid=None
            nature,identity=ReversalPolicy.reference(original['reference'])
            rid=db.execute('''INSERT INTO reversals(original_reference,original_movement_id,original_transfer_id,entry_id,movement_id,transfer_id,cents,economic_kind,category_id,day,reason)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)''',(original['reference'],identity if nature=='m' else None,identity if nature=='t' else None,entry['id'],mid,tid,plan['cents'],plan['economic_kind'],plan['economic_category_id'],plan['day'],plan['reason'])).lastrowid
            db.execute('INSERT INTO reversal_commands(request_key,payload_hash,reversal_id) VALUES(?,?,?)',(key,digest,rid))
            return self.get(db,rid)

    def edit(self,data):
        """P_ESTORNO_EDICAO_01 (11/12/2026): edita um estorno numa única transação.
        Cancela a contrapartida atual (com auditoria) e grava a nova, mantendo o vínculo com o lançamento original."""
        if not isinstance(data,dict) or set(data)-{'reversal_id','amount','day','description','reason','confirmed','request_key','_negative_confirmation'}:
            raise ValueError('Dados da edição do estorno inválidos.')
        identity=data.get('reversal_id')
        if type(identity) is not int or not 0<identity<=9223372036854775807 or data.get('confirmed') is not True:
            raise ValueError('Confirme qual estorno será editado.')
        key=self.accounts.entry_lifecycle.command_key(data.get('request_key'))
        digest=hashlib.sha256(json.dumps(dict({k:v for k,v in data.items() if k!='_negative_confirmation'},operation='edit'),sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            replay=db.execute('SELECT payload_hash,reversal_id FROM reversal_commands WHERE request_key=?',(key,)).fetchone()
            if replay:
                if replay[0]!=digest:raise ValueError('Identificador já usado para outros dados.')
                return self.get(db,replay[1])
            current=self.get(db,identity)
            if current['canceled']:raise FinanceValidationError('Este estorno foi cancelado. Atualize o extrato.',code='203')
            for table,query,message in (
                    ('investment_operation_reversals','''SELECT 1 FROM investment_operation_reversals r JOIN lifecycle_entries e ON e.id=r.entry_id
                       WHERE r.reversal_id=? OR ('m:'||e.movement_id)=? LIMIT 1''','Este lançamento faz parte do estorno de um investimento.'),
                    ('investment_note_corrections','''SELECT 1 FROM investment_note_corrections c, json_each(c.entries) e
                       WHERE json_extract(e.value,'$.reversal_id')=? AND ?=? LIMIT 1''','Este lançamento faz parte do estorno de uma nota de corretagem.')):
                params=(identity,current['original_reference']) if table=='investment_operation_reversals' else (identity,1,1)
                if db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone() and db.execute(query,params).fetchone():
                    raise FinanceValidationError(message)
            reason=data.get('reason') or current['reason'] or ''
            db.execute('INSERT INTO reversal_cancellations(reversal_id,reason,actor) VALUES(?,?,audit_actor())',(identity,'Estorno editado'))
            if current['transfer_id']:
                self.accounts.transfers.change_deleted(dict(transfer_id=current['transfer_id'],deleted=True))
            else:db.execute('UPDATE movements SET deleted=1 WHERE id=?',(current['movement_id'],))
            preview=self._preview(db,current['original_reference']);original=preview['original']
            request=dict(reference=current['original_reference'],amount=data.get('amount'),day=data.get('day'),description=data.get('description'),
                         reason=reason,confirmed=True,signature=ReversalPolicy.signature(original,preview['used_cents']),
                         cents=self.accounts.parse_amount(data.get('amount')))
            plan=ReversalPolicy.plan(original,preview['used_cents'],request)
            amount=f"{plan['cents']//100}.{plan['cents']%100:02d}"
            if plan['kind']=='transfer':
                tid=self.accounts.transfers.save(dict(source_id=plan['account_id'],destination_id=plan['destination_id'],amount=amount,day=plan['day'],description=plan['description']))
                entry=self.accounts.entry_lifecycle.adopt(transfer_id=tid);mid=None
            else:
                mid=self.accounts.add_movement(dict(kind=plan['kind'],account_id=plan['account_id'],day=plan['day'],amount=amount,description=plan['description']))
                entry=self.accounts.entry_lifecycle.adopt(movement_id=mid);tid=None
            nature,origin=ReversalPolicy.reference(original['reference'])
            rid=db.execute('''INSERT INTO reversals(original_reference,original_movement_id,original_transfer_id,entry_id,movement_id,transfer_id,cents,economic_kind,category_id,day,reason)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)''',(original['reference'],origin if nature=='m' else None,origin if nature=='t' else None,entry['id'],mid,tid,plan['cents'],plan['economic_kind'],plan['economic_category_id'],plan['day'],plan['reason'])).lastrowid
            db.execute('INSERT INTO reversal_commands(request_key,payload_hash,reversal_id) VALUES(?,?,?)',(key,digest,rid))
            return self.get(db,rid)
    def cancel(self,data):
        if not isinstance(data,dict) or set(data)-{'reversal_id','confirmed','reason','request_key','_negative_confirmation'}:
            raise ValueError('Dados de cancelamento inválidos.')
        identity=data.get('reversal_id')
        if type(identity) is not int or not 0<identity<=9223372036854775807 or data.get('confirmed') is not True:
            raise ValueError('Confirme qual estorno será cancelado.')
        reason=data.get('reason','')
        if not isinstance(reason,str) or not 1<=len(reason.strip())<=200:
            raise FinanceValidationError('Informe o motivo do cancelamento com até 200 caracteres.',field='reason')
        key=self.accounts.entry_lifecycle.command_key(data.get('request_key'))
        payload=dict(data,operation='cancel')
        digest=hashlib.sha256(json.dumps({k:v for k,v in payload.items() if k!='_negative_confirmation'},sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            replay=db.execute('SELECT payload_hash,reversal_id FROM reversal_commands WHERE request_key=?',(key,)).fetchone()
            if replay:
                if replay[0]!=digest:raise ValueError('Identificador já usado para outros dados.')
                return self.get(db,replay[1])
            current=self.get(db,identity)
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_operation_reversals'").fetchone() and db.execute(
                    '''SELECT 1 FROM investment_operation_reversals r JOIN lifecycle_entries e ON e.id=r.entry_id
                       WHERE r.reversal_id=? OR ('m:'||e.movement_id)=? LIMIT 1''',
                    (identity,current['original_reference'])).fetchone():
                raise FinanceValidationError('Este lançamento faz parte do estorno de um investimento.')
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_note_corrections'").fetchone() and db.execute(
                '''SELECT 1 FROM investment_note_corrections c, json_each(c.entries) e
                   WHERE json_extract(e.value,'$.reversal_id')=? LIMIT 1''', (identity,)).fetchone():
                raise FinanceValidationError('Este lançamento faz parte do estorno de uma nota de corretagem.')
            if current['canceled']:raise FinanceValidationError('Este estorno já foi cancelado. Atualize o extrato.',code='203')
            db.execute('INSERT INTO reversal_cancellations(reversal_id,reason,actor) VALUES(?,?,audit_actor())',(identity,reason.strip()))
            # Só a contrapartida é retirada do realizado; original e auditoria ficam intactos.
            if current['transfer_id']:
                self.accounts.transfers.change_deleted(dict(transfer_id=current['transfer_id'],deleted=True))
            else:db.execute('UPDATE movements SET deleted=1 WHERE id=?',(current['movement_id'],))
            db.execute('INSERT INTO reversal_commands(request_key,payload_hash,reversal_id) VALUES(?,?,?)',(key,digest,identity))
            return self.get(db,identity)

    def budget_effects(self,month,db=None):
        """Redução econômica no mês da devolução; não reescreve meses passados."""
        month=self.accounts.budgets.month(month)
        if db is None:
            with self.accounts.connect() as opened:return self.budget_effects(month,db=opened)
        cards=bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_refunds'").fetchone())
        exclude=" AND NOT EXISTS(SELECT 1 FROM card_refunds f WHERE f.reversal_id=r.id)" if cards else ''
        totals={}
        for kind,category,cents in db.execute(
            "SELECT economic_kind,COALESCE(c.parent_id,c.id),SUM(r.cents) FROM reversals r LEFT JOIN categories c ON c.id=r.category_id WHERE substr(r.day,1,7)=? AND economic_kind!='transfer' AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id)"+exclude+" GROUP BY economic_kind,COALESCE(c.parent_id,c.id)",(month,)):
            totals[kind,category]=totals.get((kind,category),0)+cents
        if cards:
            for kind,category,cents in db.execute('''SELECT r.economic_kind,COALESCE(c.parent_id,c.id),sum(a.cents)
                FROM card_refund_allocations a JOIN reversals r ON r.id=a.reversal_id LEFT JOIN categories c ON c.id=r.category_id
                WHERE a.due BETWEEN ? AND ? AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id)
                GROUP BY r.economic_kind,COALESCE(c.parent_id,c.id)''',(month+'-01',month+'-31')):
                totals[kind,category]=totals.get((kind,category),0)+cents
        return [dict(kind=k,category_id=c,cents=-v) for (k,c),v in sorted(totals.items(),key=lambda r:(r[0][0],-1 if r[0][1] is None else r[0][1]))]
