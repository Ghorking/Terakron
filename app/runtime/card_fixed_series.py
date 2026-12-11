"""Série sem término: projeção limitada ao período, sem gravar durante consulta."""
from finance_validation import FinanceValidationError
from copy import copy
from contextlib import nullcontext
from datetime import date,timedelta
import json
from card_calendar import BillingRules,anchored_month
from card_purchases import CardPurchases
from recurrences import Recurrences
from recurrence_schedule import RecurrenceSchedule,ScheduleRule
from audit_trail import AuditTrail


class CardFixedSeries:
    MAX_ROWS=5000

    def __init__(self,accounts):
        self.accounts=accounts;self.purchases=CardPurchases(accounts)

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_fixed_series(
            id INTEGER PRIMARY KEY,card_id INTEGER NOT NULL REFERENCES cards(id),
            start TEXT NOT NULL,frequency TEXT NOT NULL,interval INTEGER NOT NULL,
            template TEXT NOT NULL,command_key TEXT NOT NULL UNIQUE,payload_hash TEXT NOT NULL)''')
        db.execute('CREATE INDEX IF NOT EXISTS card_fixed_card ON card_fixed_series(card_id,id)')
        db.execute('''CREATE TABLE IF NOT EXISTS card_fixed_instances(
            series_id INTEGER NOT NULL REFERENCES card_fixed_series(id),number INTEGER NOT NULL CHECK(number>0),
            purchase_id INTEGER NOT NULL UNIQUE REFERENCES card_purchases(id),PRIMARY KEY(series_id,number))''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_fixed_omissions(
            series_id INTEGER NOT NULL REFERENCES card_fixed_series(id),number INTEGER NOT NULL CHECK(number>0),
            reason TEXT NOT NULL,PRIMARY KEY(series_id,number))''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_fixed_commands(
            command_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,result TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_fixed_revisions(
            id INTEGER PRIMARY KEY,series_id INTEGER NOT NULL REFERENCES card_fixed_series(id),
            from_number INTEGER NOT NULL CHECK(from_number>0),start TEXT NOT NULL,
            frequency TEXT NOT NULL,interval INTEGER NOT NULL,template TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_fixed_rules(
            series_id INTEGER NOT NULL REFERENCES card_fixed_series(id),from_number INTEGER NOT NULL,
            revision_id INTEGER REFERENCES card_fixed_revisions(id),PRIMARY KEY(series_id,from_number))''')
        db.execute('INSERT INTO card_fixed_rules SELECT id,1,NULL FROM card_fixed_series s WHERE NOT EXISTS(SELECT 1 FROM card_fixed_rules r WHERE r.series_id=s.id)')
        for event in ('UPDATE','DELETE'):
            db.execute('CREATE TRIGGER IF NOT EXISTS card_fixed_revisions_'+event.lower()+' BEFORE '+event+
                " ON card_fixed_revisions BEGIN SELECT RAISE(ABORT,'Revisões da série preservam histórico.'); END")
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_fixed_revision_insert BEFORE INSERT ON card_fixed_revisions
            WHEN card_fixed_write_series()!=NEW.series_id BEGIN SELECT RAISE(ABORT,'Use a revisão própria da série.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_fixed_rule_insert BEFORE INSERT ON card_fixed_rules
            WHEN card_fixed_write_series()!=NEW.series_id
              OR (NEW.revision_id IS NULL AND NEW.from_number!=1)
              OR (NEW.revision_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM card_fixed_revisions v
                  WHERE v.id=NEW.revision_id AND v.series_id=NEW.series_id AND v.from_number=NEW.from_number))
            BEGIN SELECT RAISE(ABORT,'Regra efetiva inválida.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_fixed_rule_delete BEFORE DELETE ON card_fixed_rules
            WHEN card_fixed_write_series()!=OLD.series_id BEGIN SELECT RAISE(ABORT,'Use a revisão própria da série.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_fixed_rule_update BEFORE UPDATE ON card_fixed_rules
            BEGIN SELECT RAISE(ABORT,'Use a revisão própria da série.'); END''')
        for table in ('card_fixed_series','card_fixed_instances','card_fixed_omissions','card_fixed_commands'):
            for event in ('UPDATE','DELETE'):
                db.execute('CREATE TRIGGER IF NOT EXISTS '+table+'_'+event.lower()+' BEFORE '+event+' ON '+table+
                    " BEGIN SELECT RAISE(ABORT,'Série fixa preserva histórico e identidades.'); END")
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_fixed_instance_card BEFORE INSERT ON card_fixed_instances
            WHEN NOT EXISTS(SELECT 1 FROM card_fixed_series s JOIN card_purchases p ON p.card_id=s.card_id
                WHERE s.id=NEW.series_id AND p.id=NEW.purchase_id)
              OR EXISTS(SELECT 1 FROM card_fixed_omissions x WHERE x.series_id=NEW.series_id AND x.number=NEW.number)
            BEGIN SELECT RAISE(ABORT,'Ocorrência inválida ou já excluída.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_fixed_omission_guard BEFORE INSERT ON card_fixed_omissions
            WHEN EXISTS(SELECT 1 FROM card_fixed_instances x WHERE x.series_id=NEW.series_id AND x.number=NEW.number)
            BEGIN SELECT RAISE(ABORT,'Exclua a compra materializada pelo fluxo próprio.'); END''')
        AuditTrail.install(db)

    @staticmethod
    def enabled(db):return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='card_fixed_series'").fetchone())

    def normalize(self,data):
        interval=data.get('interval');frequency=data.get('frequency')
        if type(interval) is not int or not 1<=interval<=120 or frequency not in Recurrences.FREQUENCIES:
            raise FinanceValidationError('Periodicidade inválida.')
        payload=self.purchases.normalize(dict(data,installments=1,first_installment=1))
        return dict(payload,frequency=frequency,interval=interval)

    @staticmethod
    def row(db,series_id,number):
        if type(series_id) is not int or series_id<1 or type(number) is not int or not 1<=number<=2**31-1:
            raise FinanceValidationError('Série ou ocorrência inválida.')
        saved=db.execute('SELECT card_id,start,frequency,interval,template FROM card_fixed_series WHERE id=?',(series_id,)).fetchone()
        if not saved:raise FinanceValidationError('Série não encontrada.')
        if db.execute('SELECT 1 FROM card_fixed_instances WHERE series_id=? AND number=?',(series_id,number)).fetchone():
            raise FinanceValidationError('A ocorrência já possui compra própria. Reabra o extrato para editá-la.')
        if db.execute('SELECT 1 FROM card_fixed_omissions WHERE series_id=? AND number=?',(series_id,number)).fetchone():
            raise FinanceValidationError('Esta ocorrência foi excluída.')
        return CardFixedSeries.scheduled(db,series_id,number)

    @staticmethod
    def segments(db,series_id):
        return [dict(number=n,start=day,frequency=f,interval=i,template=json.loads(raw)) for n,day,f,i,raw in db.execute('''
            SELECT r.from_number,COALESCE(v.start,s.start),COALESCE(v.frequency,s.frequency),
                COALESCE(v.interval,s.interval),COALESCE(v.template,s.template)
            FROM card_fixed_rules r JOIN card_fixed_series s ON s.id=r.series_id
            LEFT JOIN card_fixed_revisions v ON v.id=r.revision_id WHERE r.series_id=? ORDER BY r.from_number''',(series_id,))]

    @staticmethod
    def cycle(rules,day,template):
        cycle=rules.cycle_for(day);offset=template.get('invoice_offset',0)
        return rules.cycle(anchored_month(cycle.closing,offset,rules.closing_day)) if offset else cycle

    @classmethod
    def scheduled(cls,db,series_id,number):
        saved=db.execute('SELECT card_id FROM card_fixed_series WHERE id=?',(series_id,)).fetchone()
        if not saved:raise FinanceValidationError('Série não encontrada.')
        segment=next((s for s in reversed(cls.segments(db,series_id)) if s['number']<=number),None)
        if not segment:raise FinanceValidationError('Regra da série indisponível.')
        day=Recurrences.occurrence(date.fromisoformat(segment['start']),segment['frequency'],segment['interval'],number-segment['number']+1)
        config=db.execute('SELECT closing_day,due_day,closing_policy FROM cards WHERE id=?',(saved[0],)).fetchone()
        cycle=cls.cycle(BillingRules(*config),day,segment['template'])
        return dict(segment['template'],series_id=series_id,number=number,card_id=saved[0],purchased=day.isoformat(),
                    due=cycle.due.isoformat(),closing=cycle.closing.isoformat(),realize=False)

    @classmethod
    def virtual(cls,db,card_id,start,end,overrides=None,exclude=()):
        if not cls.enabled(db):return []
        first,last=date.fromisoformat(start),date.fromisoformat(end)
        if last<=first or (last-first).days>367:raise FinanceValidationError('Consulte até 12 meses por vez para as séries fixas.')
        config=db.execute('SELECT closing_day,due_day,closing_policy FROM cards WHERE id=?',(card_id,)).fetchone()
        rules=BillingRules(*config);result=[];exclude=set(exclude)
        for sid, in db.execute('SELECT id FROM card_fixed_series WHERE card_id=?',(card_id,)):
            segments=(overrides or {}).get(sid,cls.segments(db,sid));candidates=[]
            for index,segment in enumerate(segments):
                template=segment['template'];offset=template.get('invoice_offset',0)
                def inverse(value):
                    month=(value.year-1)*12+value.month-1-offset
                    if month<0:return date.min
                    year,mon=divmod(month,12)
                    return date(year+1,mon+1,min(value.day,28))
                left=inverse(first);left-=timedelta(days=min(70,(left-date.min).days))
                limit=inverse(last);limit+=timedelta(days=min(70,(date.max-limit).days))
                schedule=RecurrenceSchedule([ScheduleRule(1,segment['start'],segment['frequency'],segment['interval'])])
                stop=segments[index+1]['number'] if index+1<len(segments) else None
                anchor=date.fromisoformat(segment['start'])
                if cls.cycle(rules,anchor,template).due>=last:continue
                if stop is not None:
                    final=Recurrences.occurrence(anchor,segment['frequency'],segment['interval'],stop-segment['number'])
                    if cls.cycle(rules,final,template).due<first:continue
                while left<limit:
                    right=min(limit-timedelta(days=1),left+timedelta(days=364))
                    for row in schedule.occurrences(left.isoformat(),right.isoformat()):
                        number=segment['number']+row['number']-1
                        if stop is not None and number>=stop:continue
                        cycle=cls.cycle(rules,date.fromisoformat(row['due']),template)
                        if first<=cycle.due<last:candidates.append((number,row['due'],cycle,template))
                    left=right+timedelta(days=1)
            if not candidates:continue
            lower=min(r[0] for r in candidates);upper=max(r[0] for r in candidates)
            excluded={r[0] for r in db.execute('''SELECT number FROM card_fixed_instances WHERE series_id=? AND number BETWEEN ? AND ?
                UNION SELECT number FROM card_fixed_omissions WHERE series_id=? AND number BETWEEN ? AND ?''',(sid,lower,upper,sid,lower,upper))}
            for number,day,cycle,template in candidates:
                if number in excluded or (sid,number) in exclude:continue
                result.append(dict(kind='recurring',id=sid,number=number,day=day,due=cycle.due.isoformat(),
                    description=template['description'],cents=-template['cents'],state='Previsto',category_id=template['category_id'],
                    total=None,purchase_id=None,payment_id=None,member_id=template.get('member_id'),contact_id=template.get('contact_id'),payment_method_id=template.get('payment_method_id')))
                if len(result)>cls.MAX_ROWS:raise FinanceValidationError('Muitas ocorrências fixas neste período. Reduza o intervalo da consulta.')
        return result

    @classmethod
    def forecasts(cls,db,card_id,start,end,overrides=None,exclude=()):
        """Agrega por fatura em janelas mensais; limite visual não trunca o ano."""
        first,last=date.fromisoformat(start),date.fromisoformat(end)
        if last<=first or (last-first).days>367:raise FinanceValidationError('Consulte até 12 meses por vez para as séries fixas.')
        totals={};left=first
        while left<last:
            right=min(last,anchored_month(left.replace(day=1),1,1))
            for row in cls.virtual(db,card_id,left.isoformat(),right.isoformat(),overrides,exclude):
                totals[row['due']]=totals.get(row['due'],0)+row['cents']
            left=right
        return [dict(due=due,cents=cents) for due,cents in sorted(totals.items())]

    def preview(self,data):
        payload=self.normalize(data)
        with self.accounts.connect() as db:
            quote=self.purchases._preview(db,payload)
            config=db.execute('SELECT closing_day,due_day,closing_policy FROM cards WHERE id=?',(payload['card_id'],)).fetchone()
            rules=BillingRules(*config);rows=[]
            start=date.fromisoformat(payload['purchased'])
            for n in range(1,13):
                day,cycle=rules.recurring_cycle(start,payload['frequency'],payload['interval'],n,field='interval')
                rows.append(dict(number=n,day=day.isoformat(),due=cycle.due.isoformat(),cents=payload['cents']))
            return dict(preview_only=True,rows=rows,exceeds_limit=quote['exceeds_limit'] and payload['realize'],
                        signature=self.purchases.digest([payload,quote['signature'],rows]),open_ended=True)

    def create(self,data):
        payload=self.normalize(data);key=self.purchases.key(data.get('command_key'));digest=self.purchases.digest(payload)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            previous=db.execute('SELECT id,payload_hash FROM card_fixed_series WHERE command_key=?',(key,)).fetchone()
            if previous:
                if previous[1]!=digest:raise FinanceValidationError('Comando reutilizado para outra série.')
                return dict(series_id=previous[0],open_ended=True,replayed=True)
            bound=copy(self.accounts);bound.connect=lambda:nullcontext(db);bound.mutation=lambda:nullcontext(db);bound.write_lock=nullcontext()
            service=CardFixedSeries(bound);quote=service.preview(data)
            if data.get('expected_signature')!=quote['signature'] or data.get('confirmed') is not True:
                raise FinanceValidationError('Confira e confirme a programação sem término.')
            sid=db.execute('INSERT INTO card_fixed_series(card_id,start,frequency,interval,template,command_key,payload_hash) VALUES(?,?,?,?,?,?,?)',
                (payload['card_id'],payload['purchased'],payload['frequency'],payload['interval'],json.dumps(dict(payload,member_id=service.purchases._preview(db,payload)['member_id']),sort_keys=True),key,digest)).lastrowid
            context=bound._context;previous_scope=getattr(context,'card_fixed_write_series',0);context.card_fixed_write_series=sid
            try:db.execute('INSERT INTO card_fixed_rules VALUES(?,1,NULL)',(sid,))
            finally:context.card_fixed_write_series=previous_scope
            if payload['realize']:
                item=dict(data,installments=1,command_key=key+':1',confirm_plan=True,confirm_realization=True)
                q=service.purchases.preview(item);item['expected_signature']=q['signature']
                pid=service.purchases.create(item)['purchase_id'];db.execute('INSERT INTO card_fixed_instances VALUES(?,1,?)',(sid,pid))
            return dict(series_id=sid,open_ended=True,replayed=False)

    def entry_preview(self,data):
        with self.accounts.connect() as db:
            row=self.row(db,data.get('series_id'),data.get('number'))
            state=data.get('state')
            if state not in ('planned','confirmed'):raise FinanceValidationError('Escolha prevista ou realizada.')
            item=dict(card_id=row['card_id'],description=data.get('description'),purchased=data.get('day'),amount=data.get('amount'),
                installments=1,realize=state=='confirmed',category_id=data.get('category_id'),member_id=data.get('member_id',row.get('member_id')),
                invoice_month=data.get('invoice_month',''))
            for field in ('contact_id','payment_method_id'):
                if data.get(field,row.get(field)) is not None:item[field]=data.get(field,row.get(field))
            quote=self.purchases.preview(item)
            return dict(quote,projected_balance_cents=quote['projected_balance_cents'] if item['realize'] else quote['card_balance_cents'],
                exceeds_limit=quote['exceeds_limit'] if item['realize'] else False,
                signature=self.purchases.digest([row,item,quote['signature']]),source_due=row['due']),item

    def save_entry(self,data):
        key=self.purchases.key(data.get('command_key'));intent={k:v for k,v in data.items() if k not in ('command_key','request_key','expected_signature','confirmed')};digest=self.purchases.digest(intent)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            replay=db.execute('SELECT payload_hash,result FROM card_fixed_commands WHERE command_key=?',(key,)).fetchone()
            if replay:
                if replay[0]!=digest:raise FinanceValidationError('Comando reutilizado para outra ocorrência.')
                return dict(json.loads(replay[1]),replayed=True)
            bound=copy(self.accounts);bound.connect=lambda:nullcontext(db);bound.mutation=lambda:nullcontext(db);bound.write_lock=nullcontext()
            service=CardFixedSeries(bound);quote,item=service.entry_preview(data)
            if data.get('expected_signature')!=quote['signature'] or data.get('confirmed') is not True:raise FinanceValidationError('A ocorrência mudou. Confira novamente.')
            source=service.row(db,data['series_id'],data['number'])
            planned=dict(item,realize=False,purchased=source['purchased'] if item['realize'] else item['purchased'])
            q=service.purchases.preview(planned)
            saved=service.purchases.create(dict(planned,command_key=key+':plan',expected_signature=q['signature'],confirm_plan=True))
            db.execute('INSERT INTO card_fixed_instances VALUES(?,?,?)',(data['series_id'],data['number'],saved['purchase_id']))
            if item['realize']:
                from card_purchase_edits import CardPurchaseEdits
                editor=CardPurchaseEdits(bound);purchase=service.purchases.get(saved['purchase_id'])
                revision=dict(purchase_id=saved['purchase_id'],expected_revision=purchase['entry']['revision'],
                    description=item['description'],amount=item['amount'],day=item['purchased'],state='confirmed',
                    installments=1,category_id=item['category_id'],member_id=item['member_id'],invoice_month=item['invoice_month'])
                rq=editor.preview(revision);editor.save(dict(revision,command_key=key+':realize',expected_signature=rq['signature'],
                    confirmed=True,confirm_limit_exceeded=data.get('confirm_limit_exceeded',False)))
            result=dict(purchase_id=saved['purchase_id']);db.execute('INSERT INTO card_fixed_commands VALUES(?,?,?)',(key,digest,json.dumps(result)))
            return dict(result,replayed=False)

    def delete_preview(self,data):
        # Preserve the signature of requests sent by clients from before the confirmation was simplified.
        reason=data.get('reason','')
        if not isinstance(reason,str) or len(reason.strip())>200:raise FinanceValidationError('Dados de confirmação inválidos.')
        with self.accounts.connect() as db:row=self.row(db,data.get('series_id'),data.get('number'))
        return dict(preview_only=True,signature=self.purchases.digest([row,reason.strip()]),cents=row['cents'],due=row['due'])

    def delete(self,data):
        key=self.purchases.key(data.get('command_key'));intent={k:v for k,v in data.items() if k not in ('command_key','request_key','expected_signature','confirmed')};digest=self.purchases.digest(intent)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            replay=db.execute('SELECT payload_hash,result FROM card_fixed_commands WHERE command_key=?',(key,)).fetchone()
            if replay:
                if replay[0]!=digest:raise FinanceValidationError('Comando reutilizado.')
                return dict(json.loads(replay[1]),replayed=True)
            quote=self.delete_preview(data)
            if data.get('expected_signature')!=quote['signature'] or data.get('confirmed') is not True:raise FinanceValidationError('Confira e confirme a exclusão.')
            db.execute('INSERT INTO card_fixed_omissions VALUES(?,?,?)',(data['series_id'],data['number'],''))
            result=dict(deleted=True,series_id=data['series_id'],number=data['number']);db.execute('INSERT INTO card_fixed_commands VALUES(?,?,?)',(key,digest,json.dumps(result)))
            return dict(result,replayed=False)
