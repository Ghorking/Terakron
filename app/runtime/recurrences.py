from finance_validation import FinanceValidationError
from account_dates import initial_date_error, initial_date_error_for
"""Séries previstas: nenhuma ocorrência altera saldo até ser confirmada."""
import calendar
import database_backend as sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from contacts import Contacts
from occurrence_dates import OccurrenceDates
from payment_methods import PaymentMethods


class Recurrences:
    FREQUENCIES={'day','week','month','year'}

    def __init__(self, accounts):
        self.accounts=accounts

    @contextmanager
    def atomic(self):
        if getattr(self.accounts._context,'db',None) is not None:
            yield
        else:
            with self.accounts.mutation():yield

    @staticmethod
    def occurrence(start, frequency, interval, number):
        """Sempre usa a data original: 31/jan → fev → 31/mar."""
        offset=interval*(number-1)
        if frequency in ('day','week'):
            return start+timedelta(days=offset*(7 if frequency=='week' else 1))
        months=start.year*12+start.month-1+offset*(12 if frequency=='year' else 1)
        year,month=divmod(months,12);month+=1
        return date(year,month,min(start.day,calendar.monthrange(year,month)[1]))

    def create(self,data,*,single=False):
        rule=dict(frequency='month',interval=1,count=1,first_paid=False) if single else data.get('recurrence')
        if not isinstance(rule,dict):raise FinanceValidationError('Configure a recorrência.')
        frequency=rule.get('frequency');interval=rule.get('interval');count=rule.get('count')
        self.validate_frequency(frequency,interval)
        if count is not None and (type(count) is not int or not (1 if single else 2)<=count<=1200):
            raise FinanceValidationError('Informe de 2 a 1.200 ocorrências ou sem término.')
        paid=rule.get('first_paid')
        if type(paid) is not bool:raise FinanceValidationError('Informe se a primeira ocorrência foi realizada.')
        try:start=date.fromisoformat(data.get('day',''))
        except (ValueError,TypeError):raise FinanceValidationError('Informe uma data válida.') from None
        description=data.get('description');kind=data.get('kind');aid=data.get('account_id')
        amount=self.accounts.parse_amount(data.get('amount'))
        if not isinstance(description,str) or not 1<=len(description.strip())<=160:
            raise FinanceValidationError('Informe uma descrição com até 160 caracteres.', field='description')
        if kind not in ('income','expense') or amount<=0 or type(aid) is not int:
            raise FinanceValidationError('Informe conta, receita ou despesa e valor maior que zero.')
        try:
            self.occurrence(start,frequency,interval,count or 2)
        except (ValueError,OverflowError):raise FinanceValidationError('A recorrência ultrapassa as datas suportadas.') from None
        with self.atomic(),self.accounts.connect() as db:
            account=db.execute('SELECT initial_day,active FROM accounts WHERE id=?',(aid,)).fetchone()
            if not account:raise FinanceValidationError('Selecione uma conta válida.')
            if not account[1]:raise FinanceValidationError('Reative a conta antes de criar uma recorrência nela.')
            if account[0] and start.isoformat()<account[0]:raise initial_date_error_for(db,aid,start,account[0],'inicial da recorrência')
            self.accounts.check_category(db,data.get('category_id'),kind)
            method=PaymentMethods.validate(db,data.get('payment_method_id'),kind)
            contact=Contacts.validate(db,data.get('contact_id'))
            rid=db.execute('INSERT INTO recurrences(account_id,description,start,kind,cents,category_id,payment_method_id,contact_id,frequency,interval,count) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                (aid,description.strip(),start.isoformat(),kind,amount,data.get('category_id'),method,contact,frequency,interval,count)).lastrowid
            if paid:
                movement=dict(data);movement.pop('recurrence')
                mid=self.accounts.add_movement(movement)
                db.execute('UPDATE movements SET recurrence_id=?,occurrence_number=1 WHERE id=?',(rid,mid))
            return rid

    @classmethod
    def validate_frequency(cls,frequency,interval):
        if not isinstance(frequency,str) or frequency not in cls.FREQUENCIES:
            raise FinanceValidationError('Selecione uma frequência válida.',field='frequency')
        if type(interval) is not int or not 1<=interval<=120:
            raise FinanceValidationError('Informe um intervalo entre 1 e 120.',field='interval')

    def plans(self):
        with self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            return [dict(r) for r in cursor.execute('SELECT r.*,a.name AS account,a.active AS account_active FROM recurrences r JOIN accounts a ON a.id=r.account_id ORDER BY r.id DESC')]

    def revisions(self):
        with self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            return [dict(r) for r in cursor.execute('SELECT v.*,a.name AS account,a.active AS account_active FROM recurrence_revisions v JOIN accounts a ON a.id=v.account_id ORDER BY v.from_number')]

    @staticmethod
    def index_revisions(rows):
        indexed = {}
        for row in rows:
            indexed.setdefault(row['recurrence_id'], []).append(row)
        return indexed

    @staticmethod
    def effective(plan,number,revisions):
        result=dict(plan)
        for revision in revisions:
            if revision['recurrence_id']==plan['id'] and revision['from_number']<=number:
                result.update(revision)
        return result

    def scheduled(self,month,include_canceled=False,*,pending_only=False):
        try:
            first=date.fromisoformat(month+'-01')
            last=date(first.year,first.month,calendar.monthrange(first.year,first.month)[1])
        except (ValueError,TypeError):raise FinanceValidationError('Selecione um mês válido.') from None
        realized, actual = {}, {}
        if not pending_only:
            with self.accounts.connect() as db:
                realized={(r[0],r[1]):dict(movement_id=r[2],deleted=bool(r[3])) for r in db.execute('SELECT recurrence_id,occurrence_number,id,deleted FROM movements WHERE recurrence_id IS NOT NULL')}
                actual={(r[0],r[1]):dict(account_id=r[2],description=r[3],cents=abs(r[4]),kind='income' if r[4]>0 else 'expense',category_id=r[5],payment_method_id=r[6],contact_id=r[7],account=r[8],account_active=bool(r[9])) for r in db.execute('SELECT m.recurrence_id,m.occurrence_number,m.account_id,m.description,m.cents,m.category_id,m.payment_method_id,m.contact_id,a.name,a.active FROM movements m JOIN accounts a ON a.id=m.account_id WHERE m.recurrence_id IS NOT NULL')}
        with self.accounts.connect() as db:canceled={(r[0],r[1]) for r in db.execute('SELECT recurrence_id,number FROM recurrence_cancellations WHERE canceled=1')}
        rows=[]
        revisions=self.index_revisions(self.revisions())
        overrides=self.accounts.occurrence_dates.all()
        for plan in self.plans():
            if pending_only and not plan['active']:
                continue
            calendar_rules=self.accounts.recurrence_programming.settings(plan)
            occurrences = self.accounts.recurrence_programming.occurrences(plan,first,last,overrides)
            if pending_only:
                occurrences = self.accounts.occurrence_lifecycle.pending_calendar(plan['id'], occurrences)
            for number,due,original in occurrences:
                saved=realized.get((plan['id'],number))
                if (plan['active'] or saved) and (include_canceled or (plan['id'],number) not in canceled):
                    details=self.effective(plan,number,revisions.get(plan['id'], ()))
                    rule=next(r for r in reversed(calendar_rules) if r.from_number<=number)
                    details.update(frequency=rule.frequency,interval=rule.interval)
                    rows.append(dict(details,number=number,due=due.isoformat(),original_due=original.isoformat(),canceled=(plan['id'],number) in canceled,realized=saved,actual=actual.get((plan['id'],number))))
                    if len(rows)>2000:raise FinanceValidationError('Há muitas ocorrências neste mês. Encerre séries desnecessárias.')
        from recurrence_settings import apply as apply_settings
        with self.accounts.connect() as db:rows=apply_settings(db,rows)
        return self.accounts.occurrence_lifecycle.overlay(sorted(rows,key=lambda r:(r['due'],r['id'],r['number'])))

    def confirm(self,data):
        rid=data.get('recurrence_id');number=data.get('number')
        if type(rid) is not int or type(number) is not int or number<1:
            raise FinanceValidationError('Ocorrência inválida.')
        with self.atomic(),self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            row=cursor.execute('SELECT * FROM recurrences WHERE id=? AND active=1',(rid,)).fetchone()
            if not row or (row['count'] is not None and number>row['count']):raise FinanceValidationError('Recorrência encerrada ou inválida.')
            try:self.accounts.recurrence_programming.rule_due(db,dict(row),number)
            except (ValueError,OverflowError):raise FinanceValidationError('Ocorrência inválida.') from None
            if db.execute('SELECT 1 FROM movements WHERE recurrence_id=? AND occurrence_number=?',(rid,number)).fetchone():
                raise FinanceValidationError('Esta ocorrência já foi registrada. Se foi excluída, restaure o lançamento original.')
            apply_next=data.get('apply_next',False)
            if type(apply_next) is not bool:raise FinanceValidationError('Informe se a alteração vale para as próximas ocorrências.')
            if db.execute('SELECT 1 FROM recurrence_cancellations WHERE recurrence_id=? AND number=? AND canceled=1',(rid,number)).fetchone():raise FinanceValidationError('Ocorrência excluída. Restaure-a antes de confirmar.')
            plan=self.effective(dict(row),number,self.revisions())
            movement={key:data.get(key,plan[key]) for key in ('account_id','description','kind','category_id','contact_id','payment_method_id')}
            movement.update(day=data.get('day'),amount=data.get('amount'))
            mid=self.accounts.add_movement(movement)
            db.execute('UPDATE movements SET recurrence_id=?,occurrence_number=? WHERE id=?',(rid,number,mid))
            if apply_next and (row['count'] is None or number<row['count']):
                next_day=self.accounts.recurrence_programming.future_revision_day(db,dict(row),number,(movement['account_id'],))
                saved=db.execute('SELECT account_id,description,cents,category_id,payment_method_id,contact_id FROM movements WHERE id=?',(mid,)).fetchone()
                db.execute('DELETE FROM recurrence_revisions WHERE recurrence_id=? AND from_number>=?',(rid,number+1))
                db.execute('INSERT INTO recurrence_revisions(recurrence_id,from_number,effective_day,account_id,description,kind,cents,category_id,payment_method_id,contact_id) VALUES (?,?,?,?,?,?,?,?,?,?)',
                    (rid,number+1,next_day,saved[0],saved[1],movement['kind'],abs(saved[2]),saved[3],saved[4],saved[5]))
                self.accounts.occurrence_lifecycle.propagate(db,rid,number)


    def stop(self,data):
        if type(data.get('recurrence_id')) is not int:raise FinanceValidationError('Recorrência inválida.')
        with self.accounts.connect() as db:
            if db.execute('UPDATE recurrences SET active=0 WHERE id=? AND active=1',(data['recurrence_id'],)).rowcount!=1:
                raise FinanceValidationError('Recorrência não encontrada ou já encerrada.')
