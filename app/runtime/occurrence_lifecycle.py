from account_dates import initial_date_error, initial_date_error_for
"""Estados de uma ocorrência sem duplicar a série ou a realização financeira."""
import hashlib
import json
import database_backend as sqlite3
from datetime import date
from entry_lifecycle import EntryLifecycle
from recurrences import Recurrences


class OccurrenceLifecycle:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def install(db):
        db.execute('CREATE TABLE IF NOT EXISTS occurrence_lifecycle_schema(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL)')
        version=db.execute('SELECT version FROM occurrence_lifecycle_schema WHERE id=1').fetchone()
        if version and version[0]!=1:raise ValueError('Versão das ocorrências incompatível.')
        db.execute('''CREATE TABLE IF NOT EXISTS lifecycle_occurrences(
        entry_id INTEGER PRIMARY KEY REFERENCES lifecycle_entries(id),
        recurrence_id INTEGER REFERENCES recurrences(id),transfer_recurrence_id INTEGER REFERENCES transfer_recurrences(id),
        number INTEGER NOT NULL CHECK(number>0),CHECK((recurrence_id IS NULL)!=(transfer_recurrence_id IS NULL)),
        UNIQUE(recurrence_id,number),UNIQUE(transfer_recurrence_id,number))''')
        db.execute('INSERT OR IGNORE INTO occurrence_lifecycle_schema(id,version) VALUES(1,1)')
        # Confirmações feitas pela API antiga também vinculam a mesma realização.
        for table,foreign,link in [('movements','recurrence_id','movement_id'),('transfers','transfer_recurrence_id','transfer_id')]:
            db.execute(f'''CREATE TRIGGER IF NOT EXISTS lifecycle_realize_{table} AFTER UPDATE OF {foreign},occurrence_number ON {table}
            WHEN NEW.{foreign} IS NOT NULL AND NEW.occurrence_number IS NOT NULL BEGIN
            UPDATE lifecycle_entries SET state=2,{link}=NEW.id,expected_day=COALESCE(expected_day,NEW.day),realized_day=NEW.day,reconciled_day=NULL,revision=revision+1
            WHERE id=(SELECT entry_id FROM lifecycle_occurrences WHERE {foreign}=NEW.{foreign} AND number=NEW.occurrence_number) AND realized_day IS NULL;
            END''')

    def _spec(self,db,kind,rid,number):
        if kind not in ('income','expense','transfer'):raise ValueError('Natureza de ocorrência inválida.')
        EntryLifecycle.identity(rid,'Série');EntryLifecycle.identity(number,'Ocorrência')
        transfer=kind=='transfer';parent='transfer_recurrences' if transfer else 'recurrences';foreign='transfer_recurrence_id' if transfer else 'recurrence_id'
        cursor=db.cursor();cursor.row_factory=sqlite3.Row
        row=cursor.execute('SELECT * FROM '+parent+' WHERE id=?',(rid,)).fetchone()
        if not row or row['count'] is not None and number>row['count']:raise ValueError('Ocorrência inválida.')
        plan=dict(row)
        try:original=self.accounts.recurrence_programming.rule_due(db,plan,number,transfer)
        except (ValueError,OverflowError):raise ValueError('Ocorrência inválida.') from None
        service=self.accounts.transfer_recurrences if transfer else self.accounts.recurrences
        effective=Recurrences.effective(plan,number,service.revisions())
        dates='transfer_recurrence_dates' if transfer else 'recurrence_dates'
        override=db.execute('SELECT due FROM '+dates+' WHERE recurrence_id=? AND number=?',(rid,number)).fetchone()
        due=self.accounts.recurrence_programming.current_due(db,plan,number,transfer)
        table='transfers' if transfer else 'movements'
        actual=cursor.execute('SELECT * FROM '+table+' WHERE '+foreign+'=? AND occurrence_number=?',(rid,number)).fetchone()
        cancel_table='transfer_recurrence_cancellations' if transfer else 'recurrence_cancellations'
        canceled=db.execute('SELECT canceled FROM '+cancel_table+' WHERE recurrence_id=? AND number=?',(rid,number)).fetchone()
        mapped=db.execute('SELECT entry_id FROM lifecycle_occurrences WHERE '+foreign+'=? AND number=?',(rid,number)).fetchone()
        return dict(transfer=transfer,parent=plan,effective=effective,due=due,original=original,actual=dict(actual) if actual else None,canceled=bool(canceled and canceled[0]),entry_id=mapped[0] if mapped else None)

    def peek(self,kind,rid,number):
        with self.accounts.write_lock,self.accounts.connect() as db:
            spec=self._spec(db,kind,rid,number);actual=spec['actual'];plan=spec['effective'];service=self.accounts.entry_lifecycle
            if spec['entry_id']:entry=service._get(db,spec['entry_id'])
            elif actual:entry=service.peek(**{'transfer_id' if spec['transfer'] else 'movement_id':actual['id']})
            else:
                entry=dict(id=None,state=1,kind='transfer' if spec['transfer'] else plan['kind'],account_id=plan['source_id'] if spec['transfer'] else plan['account_id'],destination_id=plan['destination_id'] if spec['transfer'] else None,description=plan['description'],cents=plan['cents'],category_id=None if spec['transfer'] else plan['category_id'],contact_id=None if spec['transfer'] else plan['contact_id'],payment_method_id=plan['payment_method_id'],expected_day=spec['due'],realized_day=None,reconciled_day=None,movement_id=None,transfer_id=None,revision=0,reason='',deleted=int(spec['canceled']),realized=False,label=EntryLifecycle.LABELS[1])
            digest=hashlib.sha256(json.dumps(dict(spec=spec,revision=entry['revision']),sort_keys=True).encode()).hexdigest()
            return dict(entry,occurrence=dict(recurrence_id=rid,number=number,kind=kind,active=bool(spec['parent']['active']),count=spec['parent']['count']),occurrence_signature=digest,original_due=spec['original'],due=spec['due'])

    def save(self,data,*,realization=False):
        if not isinstance(data,dict):raise ValueError('Dados inválidos.')
        service=self.accounts.entry_lifecycle;key=service.command_key(data.get('request_key'))
        digest=hashlib.sha256(json.dumps({k:v for k,v in data.items() if k!='_negative_confirmation'},sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        kind=data.get('occurrence_kind');rid=data.get('recurrence_id');number=data.get('number')
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            replay=db.execute('SELECT payload_hash,result FROM lifecycle_commands WHERE request_key=?',(key,)).fetchone()
            if replay:
                if replay[0]!=digest:raise ValueError('Identificador já usado para outros dados.')
                return service._get(db,json.loads(replay[1])['id'])
            current=self.peek(kind,rid,number);spec=self._spec(db,kind,rid,number)
            if data.get('occurrence_signature')!=current['occurrence_signature'] or type(data.get('expected_revision')) is not int or data['expected_revision']!=current['revision']:raise ValueError('A ocorrência mudou. Reabra antes de salvar.')
            if spec['canceled'] or current['deleted']:raise ValueError('Restaure a ocorrência antes de editar.')
            if not spec['parent']['active'] and not current['realized']:raise ValueError('A série foi encerrada.')
            if (data.get('kind')=='transfer')!=spec['transfer']:raise ValueError('Preserve a natureza da série.')
            state=data.get('state')
            if type(state) is not int or state not in service.LABELS:raise ValueError('Escolha um estado válido.')
            expected=service.day(data.get('expected_day'),'a data prevista',state!=0)
            apply_next=data.get('apply_next',False)
            if type(apply_next) is not bool:raise ValueError('Informe o alcance da alteração.')
            if apply_next and state not in (1,2,3):raise ValueError('Escolha uma previsão ou realização válida para aplicar às próximas.')
            if apply_next and current['realized']:raise ValueError('Edite as próximas ocorrências pela programação da série.')
            if not current['realized'] and expected and expected!=spec['due']:
                ids=(data.get('account_id'),data.get('destination_id')) if spec['transfer'] else (data.get('account_id'),)
                self.accounts.occurrence_dates.change(dict(kind=kind,recurrence_id=rid,number=number,due=expected,expected_due=spec['due']),account_ids=ids)
            entry_id=current['id']
            if realization and (state!=2 or current['realized'] or data.get('confirm_realization') is not True):raise ValueError('Realização assistida exige uma previsão e confirmação explícita.')
            if (state==3 or realization) and not current['realized']:
                realized=service.day(data.get('realized_day'),'a data efetiva',True,past=True)
                if data.get('confirm_realization') is not True or state==3 and data.get('checked') is not True:raise ValueError('Confirme realização e conferência antes de conciliar.')
                operation=dict(data,recurrence_id=rid,number=number,day=realized,source_id=data.get('account_id'),apply_next=apply_next)
                target=self.accounts.transfer_recurrences if spec['transfer'] else self.accounts.recurrences
                target.confirm(operation)
                actual=self._spec(db,kind,rid,number)['actual']
                if entry_id is None:entry_id=service.adopt(**{'transfer_id' if spec['transfer'] else 'movement_id':actual['id']})['id']
            elif current['realized'] and entry_id is None:
                entry_id=service.adopt(movement_id=current['movement_id'],transfer_id=current['transfer_id'])['id']
            payload=dict(data)
            for field in ('movement_id','transfer_id','legacy_signature'):payload.pop(field,None)
            if entry_id is not None:payload.update(entry_id=entry_id,expected_revision=service._get(db,entry_id)['revision'])
            else:payload.pop('entry_id',None)
            result=service.save(payload,occurrence=True)
            foreign='transfer_recurrence_id' if spec['transfer'] else 'recurrence_id'
            db.execute('INSERT OR IGNORE INTO lifecycle_occurrences(entry_id,'+foreign+',number) VALUES(?,?,?)',(result['id'],rid,number))
            mapped=db.execute('SELECT entry_id FROM lifecycle_occurrences WHERE '+foreign+'=? AND number=?',(rid,number)).fetchone()
            if mapped!=(result['id'],):raise ValueError('Ocorrência já vinculada a outro lançamento.')
            result=service._get(db,result['id'])
            if apply_next and not result['realized']:
                has_future = spec['parent']['count'] is None or number < spec['parent']['count']
                date_changed = expected and expected != spec['due']
                changed_fields = any(current[field] != result[field] for field in (
                    'account_id','destination_id','kind','description','cents','category_id','contact_id','payment_method_id'))
                if has_future and date_changed:
                    self.accounts.recurrence_programming.reprogram_edited_day(
                        db, kind, rid, number, expected, changing_fields=changed_fields)
                if changed_fields or not date_changed:
                    self._plan_future(db,spec,rid,number,result)
            db.execute('UPDATE lifecycle_commands SET payload_hash=?,result=? WHERE request_key=?',(digest,json.dumps(result,ensure_ascii=True),key))
            return result

    def _plan_future(self,db,spec,rid,number,entry):
        parent=spec['parent'];transfer=spec['transfer']
        if parent['count'] is not None and number>=parent['count']:return
        identities=(entry['account_id'],entry['destination_id']) if transfer else (entry['account_id'],)
        next_day=self.accounts.recurrence_programming.future_revision_day(db,parent,number,identities,transfer=transfer)
        table='transfer_recurrence_revisions' if transfer else 'recurrence_revisions'
        db.execute('DELETE FROM '+table+' WHERE recurrence_id=? AND from_number>=?',(rid,number+1))
        if transfer:
            db.execute('INSERT INTO transfer_recurrence_revisions(recurrence_id,from_number,effective_day,source_id,destination_id,description,cents,payment_method_id) VALUES(?,?,?,?,?,?,?,?)',(rid,number+1,next_day,entry['account_id'],entry['destination_id'],entry['description'],entry['cents'],entry['payment_method_id']))
        else:
            db.execute('INSERT INTO recurrence_revisions(recurrence_id,from_number,effective_day,account_id,description,kind,cents,category_id,payment_method_id,contact_id) VALUES(?,?,?,?,?,?,?,?,?,?)',(rid,number+1,next_day,entry['account_id'],entry['description'],entry['kind'],entry['cents'],entry['category_id'],entry['payment_method_id'],entry['contact_id']))
        actual=dict(entry,source_id=entry['account_id'],cents=-entry['cents'] if entry['kind']=='expense' else entry['cents'])
        self.propagate(db,rid,number,transfer=transfer,planned=actual)

    def cancel(self,data):
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            current=self.accounts.entry_lifecycle._get(db,data.get('entry_id'));reference=current.get('occurrence')
            if not reference:raise ValueError('Ocorrência não encontrada.')
            if type(data.get('expected_revision')) is not int or data['expected_revision']!=current['revision']:raise ValueError('A ocorrência mudou. Reabra antes de alterar.')
            self.accounts.occurrence_cancellations.change(dict(reference,canceled=data.get('deleted')))
            return self.accounts.entry_lifecycle._get(db,current['id'])

    def has_realization(self, recurrence_id, number, *, transfer=False):
        table, foreign = ('transfers', 'transfer_recurrence_id') if transfer else ('movements', 'recurrence_id')
        with self.accounts.connect() as db:
            return db.execute(f'SELECT 1 FROM {table} WHERE {foreign}=? AND occurrence_number=?',
                              (recurrence_id, number)).fetchone() is not None

    def pending_calendar(self, recurrence_id, calendar, *, transfer=False):
        items = list(calendar)
        if not items:
            return items
        table, foreign = ('transfers', 'transfer_recurrence_id') if transfer else ('movements', 'recurrence_id')
        numbers = json.dumps([number for number, _, _ in items])
        with self.accounts.connect() as db:
            realized = {number for number, in db.execute(
                f'''SELECT occurrence_number FROM {table} WHERE {foreign}=?
                    AND occurrence_number IN (SELECT value FROM json_each(?))''',
                (recurrence_id, numbers))}
        return [item for item in items if item[0] not in realized]

    def overlay(self,rows,transfer=False):
        if not rows:
            return []
        foreign='transfer_recurrence_id' if transfer else 'recurrence_id'
        pairs = json.dumps([(row['id'], row['number']) for row in rows])
        with self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            selected = cursor.execute(f'''SELECT o.{foreign},o.number,e.* FROM json_each(?) pair
                CROSS JOIN lifecycle_occurrences o ON o.{foreign}=json_extract(pair.value,'$[0]')
                    AND o.number=json_extract(pair.value,'$[1]')
                JOIN lifecycle_entries e ON e.id=o.entry_id''', (pairs,))
            mapped={(r[foreign],r['number']):dict(r) for r in selected}
            names={r[0]:(r[1],bool(r[2])) for r in db.execute('SELECT id,name,active FROM accounts')}
        result=[]
        for row in rows:
            entry=mapped.get((row['id'],row['number']))
            if entry and not entry['realized_day'] and entry['expected_day'] is None:continue
            item=dict(row,state=entry['state'] if entry else (2 if row['realized'] else 1))
            item['label']=EntryLifecycle.LABELS[item['state']]
            if entry:
                item.update(entry_id=entry['id'],revision=entry['revision'])
                if not row['realized']:
                    for field in ('kind','description','cents','category_id','contact_id','payment_method_id'):item[field]=entry[field]
                    if transfer:item.update(source_id=entry['account_id'],account_id=entry['account_id'],destination_id=entry['destination_id'],source=names[entry['account_id']][0],destination=names[entry['destination_id']][0],account=names[entry['account_id']][0]+' → '+names[entry['destination_id']][0],account_active=names[entry['account_id']][1] and names[entry['destination_id']][1])
                    else:item.update(account_id=entry['account_id'],account=names[entry['account_id']][0],account_active=names[entry['account_id']][1])
            result.append(item)
        return result

    def propagate(self,db,rid,number,transfer=False,planned=None):
        """A opção 'próximas' alcança também previsões já editadas, nunca realizados."""
        foreign='transfer_recurrence_id' if transfer else 'recurrence_id';table='transfers' if transfer else 'movements'
        cursor=db.cursor();cursor.row_factory=sqlite3.Row
        actual=planned if planned is not None else cursor.execute('SELECT * FROM '+table+' WHERE '+foreign+'=? AND occurrence_number=?',(rid,number)).fetchone()
        if not actual:raise ValueError('Realização não encontrada para revisar as próximas.')
        aid=actual['source_id'] if transfer else actual['account_id'];destination=actual['destination_id'] if transfer else None
        entries=cursor.execute('SELECT e.* FROM lifecycle_occurrences o JOIN lifecycle_entries e ON e.id=o.entry_id WHERE o.'+foreign+'=? AND o.number>? AND e.realized_day IS NULL AND e.deleted=0',(rid,number)).fetchall()
        for entry in entries:
            for identity in ((aid,destination) if transfer else (aid,)):
                initial=db.execute('SELECT initial_day FROM accounts WHERE id=?',(identity,)).fetchone()[0]
                if initial and entry['expected_day'] and entry['expected_day']<initial:raise initial_date_error_for(db,identity,entry['expected_day'],initial,'do planejamento individual')
        fields=('kind','account_id','destination_id','description','cents','category_id','contact_id','payment_method_id')
        values=('transfer' if transfer else ('income' if actual['cents']>0 else 'expense'),aid,destination,actual['description'],abs(actual['cents']),None if transfer else actual['category_id'],None if transfer else actual['contact_id'],actual['payment_method_id'])
        for entry in entries:db.execute('UPDATE lifecycle_entries SET '+','.join(f+'=?' for f in fields)+",revision=revision+1,reason='Revisão aplicada às próximas ocorrências.' WHERE id=?",values+(entry['id'],))
