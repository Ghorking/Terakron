from account_dates import initial_date_error
"""Previsões de transferências: uma confirmação produz duas pontas atômicas."""
import calendar
import database_backend as sqlite3
from datetime import date
from recurrences import Recurrences
from occurrence_dates import OccurrenceDates


class TransferRecurrences:
    def __init__(self,accounts):self.accounts=accounts

    def create(self,data,*,single=False):
        rule=dict(frequency='month',interval=1,count=1,first_paid=False) if single else data.get('recurrence')
        if not isinstance(rule,dict):raise ValueError('Configure a recorrência.')
        frequency=rule.get('frequency');interval=rule.get('interval');count=rule.get('count');paid=rule.get('first_paid')
        Recurrences.validate_frequency(frequency,interval)
        if count is not None and (type(count) is not int or not (1 if single else 2)<=count<=1200):raise ValueError('Informe de 2 a 1.200 ocorrências ou sem término.')
        if type(paid) is not bool:raise ValueError('Informe se a primeira transferência já ocorreu.')
        with self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            source,destination,cents,start,description=self.accounts.transfers.validate(db,data,allow_future=not paid)
            try:Recurrences.occurrence(date.fromisoformat(start),frequency,interval,count or 2)
            except (ValueError,OverflowError):raise ValueError('A recorrência ultrapassa as datas suportadas.') from None
            method=self.accounts.payment_methods.validate(db,data.get('payment_method_id'),'transfer')
            rid=db.execute('INSERT INTO transfer_recurrences(source_id,destination_id,description,start,cents,payment_method_id,frequency,interval,count) VALUES (?,?,?,?,?,?,?,?,?)',(source,destination,description,start,cents,method,frequency,interval,count)).lastrowid
            if paid:
                payload=dict(data);payload.pop('recurrence')
                tid=self.accounts.transfers.save(payload)
                db.execute('UPDATE transfers SET transfer_recurrence_id=?,occurrence_number=1 WHERE id=?',(rid,tid))
            return rid

    def plans(self):
        with self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            return [dict(r) for r in cursor.execute('SELECT r.*,s.name AS source,d.name AS destination,s.active AS source_active,d.active AS destination_active FROM transfer_recurrences r JOIN accounts s ON s.id=r.source_id JOIN accounts d ON d.id=r.destination_id')]

    def revisions(self):
        with self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            return [dict(r) for r in cursor.execute('SELECT r.*,s.name AS source,d.name AS destination,s.active AS source_active,d.active AS destination_active FROM transfer_recurrence_revisions r JOIN accounts s ON s.id=r.source_id JOIN accounts d ON d.id=r.destination_id ORDER BY from_number')]

    def scheduled(self,month,include_canceled=False,*,pending_only=False):
        try:
            first=date.fromisoformat(month+'-01');last=date(first.year,first.month,calendar.monthrange(first.year,first.month)[1])
        except (ValueError,TypeError):raise ValueError('Selecione um mês válido.') from None
        saved, actual = {}, {}
        if not pending_only:
            with self.accounts.connect() as db:
                saved={(r[0],r[1]):dict(transfer_id=r[2],deleted=bool(r[3])) for r in db.execute('SELECT transfer_recurrence_id,occurrence_number,id,deleted FROM transfers WHERE transfer_recurrence_id IS NOT NULL')}
                actual={(r[0],r[1]):dict(source_id=r[2],destination_id=r[3],description=r[4],cents=r[5],payment_method_id=r[6],source=r[7],destination=r[8]) for r in db.execute('SELECT t.transfer_recurrence_id,t.occurrence_number,t.source_id,t.destination_id,t.description,t.cents,t.payment_method_id,s.name,d.name FROM transfers t JOIN accounts s ON s.id=t.source_id JOIN accounts d ON d.id=t.destination_id WHERE t.transfer_recurrence_id IS NOT NULL')}
        with self.accounts.connect() as db:canceled={(r[0],r[1]) for r in db.execute('SELECT recurrence_id,number FROM transfer_recurrence_cancellations WHERE canceled=1')}
        revisions=Recurrences.index_revisions(self.revisions());rows=[]
        overrides=self.accounts.occurrence_dates.all(transfer=True)
        for plan in self.plans():
            if pending_only and not plan['active']:
                continue
            calendar_rules=self.accounts.recurrence_programming.settings(plan,transfer=True)
            occurrences = self.accounts.recurrence_programming.occurrences(plan,first,last,overrides,transfer=True)
            if pending_only:
                occurrences = self.accounts.occurrence_lifecycle.pending_calendar(plan['id'], occurrences,transfer=True)
            for number,due,original in occurrences:
                realized=saved.get((plan['id'],number))
                if (plan['active'] or realized) and (include_canceled or (plan['id'],number) not in canceled):
                    row=Recurrences.effective(plan,number,revisions.get(plan['id'], ()))
                    rule=next(r for r in reversed(calendar_rules) if r.from_number<=number)
                    row.update(frequency=rule.frequency,interval=rule.interval)
                    if realized:row.update(actual[(plan['id'],number)])
                    row.update(kind='transfer',account_id=row['source_id'],account=row['source']+' → '+row['destination'],account_active=bool(row['source_active'] and row['destination_active']),category_id=None,contact_id=None,number=number,due=due.isoformat(),original_due=original.isoformat(),canceled=(plan['id'],number) in canceled,realized=realized)
                    rows.append(row)
                    if len(rows)>2000:raise ValueError('Há muitas transferências previstas neste mês.')
        return self.accounts.occurrence_lifecycle.overlay(sorted(rows,key=lambda r:(r['due'],r['id'],r['number'])),transfer=True)

    def confirm(self,data):
        rid=data.get('recurrence_id');number=data.get('number');apply_next=data.get('apply_next',False)
        if type(rid) is not int or type(number) is not int or number<1 or type(apply_next) is not bool:raise ValueError('Ocorrência inválida.')
        with self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            row=cursor.execute('SELECT * FROM transfer_recurrences WHERE id=? AND active=1',(rid,)).fetchone()
            if not row or (row['count'] is not None and number>row['count']):raise ValueError('Série encerrada ou ocorrência inválida.')
            if db.execute('SELECT 1 FROM transfers WHERE transfer_recurrence_id=? AND occurrence_number=?',(rid,number)).fetchone():raise ValueError('Ocorrência já registrada; se excluída, restaure a transferência original.')
            try:self.accounts.recurrence_programming.rule_due(db,dict(row),number,transfer=True)
            except (ValueError,OverflowError):raise ValueError('Ocorrência inválida.') from None
            if db.execute('SELECT 1 FROM transfer_recurrence_cancellations WHERE recurrence_id=? AND number=? AND canceled=1',(rid,number)).fetchone():raise ValueError('Ocorrência excluída. Restaure-a antes de confirmar.')
            plan=Recurrences.effective(dict(row),number,self.revisions())
            payload={key:data.get(key,plan[key]) for key in ('source_id','destination_id','description','payment_method_id')}
            payload.update(day=data.get('day'),amount=data.get('amount'))
            tid=self.accounts.transfers.save(payload)
            db.execute('UPDATE transfers SET transfer_recurrence_id=?,occurrence_number=? WHERE id=?',(rid,number,tid))
            if apply_next and (row['count'] is None or number<row['count']):
                identities=(payload['source_id'],payload['destination_id'])
                due=self.accounts.recurrence_programming.future_revision_day(db,dict(row),number,identities,transfer=True)
                saved=db.execute('SELECT source_id,destination_id,description,cents,payment_method_id FROM transfers WHERE id=?',(tid,)).fetchone()
                db.execute('DELETE FROM transfer_recurrence_revisions WHERE recurrence_id=? AND from_number>=?',(rid,number+1))
                db.execute('INSERT INTO transfer_recurrence_revisions(recurrence_id,from_number,effective_day,source_id,destination_id,description,cents,payment_method_id) VALUES (?,?,?,?,?,?,?,?)',(rid,number+1,due,*saved))
                self.accounts.occurrence_lifecycle.propagate(db,rid,number,transfer=True)

    def stop(self,data):
        rid=data.get('recurrence_id')
        if type(rid) is not int:raise ValueError('Série inválida.')
        with self.accounts.connect() as db:
            if db.execute('UPDATE transfer_recurrences SET active=0 WHERE id=? AND active=1',(rid,)).rowcount!=1:raise ValueError('Série não encontrada ou encerrada.')
