from finance_validation import FinanceValidationError
from account_dates import initial_date_error, initial_date_error_for
"""Vencimento individual separado da regra original e da data de realização."""
from datetime import date
import database_backend as sqlite3


class OccurrenceDates:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def migrate(db):
        for table,parent in [('recurrence_dates','recurrences'),('transfer_recurrence_dates','transfer_recurrences')]:
            db.execute(f'CREATE TABLE IF NOT EXISTS {table}(recurrence_id INTEGER NOT NULL REFERENCES {parent}(id),number INTEGER NOT NULL CHECK(number>0),due TEXT NOT NULL,PRIMARY KEY(recurrence_id,number))')

    def all(self,transfer=False):
        table='transfer_recurrence_dates' if transfer else 'recurrence_dates'
        with self.accounts.connect() as db:
            return {(rid,number):due for rid,number,due in db.execute(f'SELECT recurrence_id,number,due FROM {table}')}

    @staticmethod
    def earliest(db,account_id):
        values=[]
        value=db.execute('SELECT MIN(d.due) FROM recurrence_dates d JOIN recurrences r ON r.id=d.recurrence_id WHERE COALESCE((SELECT v.account_id FROM recurrence_revisions v WHERE v.recurrence_id=r.id AND v.from_number<=d.number ORDER BY v.from_number DESC LIMIT 1),r.account_id)=?',(account_id,)).fetchone()[0]
        if value:values.append(value)
        value=db.execute('SELECT MIN(d.due) FROM transfer_recurrence_dates d JOIN transfer_recurrences r ON r.id=d.recurrence_id WHERE COALESCE((SELECT v.source_id FROM transfer_recurrence_revisions v WHERE v.recurrence_id=r.id AND v.from_number<=d.number ORDER BY v.from_number DESC LIMIT 1),r.source_id)=? OR COALESCE((SELECT v.destination_id FROM transfer_recurrence_revisions v WHERE v.recurrence_id=r.id AND v.from_number<=d.number ORDER BY v.from_number DESC LIMIT 1),r.destination_id)=?',(account_id,account_id)).fetchone()[0]
        if value:values.append(value)
        return min(values) if values else None

    @staticmethod
    def occurrences(plan,first,last,overrides,calculate):
        """Busca o mês original e acrescenta ocorrências movidas para este mês."""
        start=date.fromisoformat(plan['start'])
        if plan['frequency'] in ('day','week'):
            offset=max(0,(first-start).days)//(plan['interval']*(7 if plan['frequency']=='week' else 1))
        else:
            offset=max(0,(first.year-start.year)*12+first.month-start.month)//(plan['interval']*(12 if plan['frequency']=='year' else 1))
        number=max(1,offset+1)
        while plan['count'] is None or number<=plan['count']:
            try:due=calculate(start,plan['frequency'],plan['interval'],number)
            except (ValueError,OverflowError):break
            if due>last:break
            if due>=first and (plan['id'],number) not in overrides:
                yield number,due,due
            number+=1
        for (rid,number),value in overrides.items():
            if rid!=plan['id'] or (plan['count'] is not None and number>plan['count']):continue
            due=date.fromisoformat(value)
            if first<=due<=last:
                original=calculate(start,plan['frequency'],plan['interval'],number)
                yield number,due,original

    def change(self,data,*,account_ids=None):
        from recurrences import Recurrences
        kind,rid,number=data.get('kind'),data.get('recurrence_id'),data.get('number')
        if kind not in ('income','expense','transfer') or type(rid) is not int or type(number) is not int or number<1:
            raise FinanceValidationError('Selecione uma previsão válida.')
        try:due=date.fromisoformat(data.get('due','')).isoformat()
        except (ValueError,TypeError):raise FinanceValidationError('Informe um vencimento válido.') from None
        transfer=kind=='transfer'
        parent='transfer_recurrences' if transfer else 'recurrences'
        table='transfer_recurrence_dates' if transfer else 'recurrence_dates'
        actual='transfers' if transfer else 'movements'
        foreign='transfer_recurrence_id' if transfer else 'recurrence_id'
        cancellations='transfer_recurrence_cancellations' if transfer else 'recurrence_cancellations'
        service=self.accounts.transfer_recurrences if transfer else self.accounts.recurrences
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            row=cursor.execute(f'SELECT * FROM {parent} WHERE id=?',(rid,)).fetchone()
            if not row or not row['active'] or (row['count'] is not None and number>row['count']):
                raise FinanceValidationError('Previsão encerrada ou ocorrência inválida.')
            if db.execute(f'SELECT 1 FROM {actual} WHERE {foreign}=? AND occurrence_number=?',(rid,number)).fetchone():
                raise FinanceValidationError('Ocorrência já realizada. Edite o lançamento pelo extrato.')
            if db.execute(f'SELECT 1 FROM {cancellations} WHERE recurrence_id=? AND number=? AND canceled=1',(rid,number)).fetchone():
                raise FinanceValidationError('Restaure a ocorrência excluída antes de alterar o vencimento.')
            try:original=self.accounts.recurrence_programming.rule_due(db,dict(row),number,transfer)
            except (ValueError,OverflowError):raise FinanceValidationError('Ocorrência inválida.') from None
            current=db.execute(f'SELECT due FROM {table} WHERE recurrence_id=? AND number=?',(rid,number)).fetchone()
            if 'expected_due' in data and data['expected_due']!=self.accounts.recurrence_programming.current_due(db,dict(row),number,transfer):
                raise FinanceValidationError('O vencimento mudou em outra aba. Atualize a página e tente novamente.')
            plan=Recurrences.effective(dict(row),number,service.revisions())
            ids=(plan['source_id'],plan['destination_id']) if transfer else (plan['account_id'],)
            individual=db.execute('SELECT e.account_id,e.destination_id FROM lifecycle_occurrences o JOIN lifecycle_entries e ON e.id=o.entry_id WHERE o.'+foreign+'=? AND o.number=? AND e.realized_day IS NULL',(rid,number)).fetchone()
            if individual:ids=individual if transfer else individual[:1]
            if account_ids is not None:ids=account_ids
            for aid in ids:
                if type(aid) is not int or aid<1:raise FinanceValidationError('Selecione uma conta válida.')
                account=db.execute('SELECT initial_day FROM accounts WHERE id=?',(aid,)).fetchone()
                if not account:raise FinanceValidationError('Selecione uma conta válida.')
                initial=account[0]
                if initial and due<initial:raise initial_date_error_for(db,aid,due,initial,'do vencimento')
            if due==original:
                db.execute(f'DELETE FROM {table} WHERE recurrence_id=? AND number=?',(rid,number))
            else:
                db.execute(f'INSERT INTO {table}(recurrence_id,number,due) VALUES(?,?,?) ON CONFLICT(recurrence_id,number) DO UPDATE SET due=excluded.due',(rid,number,due))
            db.execute('UPDATE lifecycle_entries SET expected_day=?,revision=revision+1 WHERE id=(SELECT entry_id FROM lifecycle_occurrences WHERE '+foreign+'=? AND number=?) AND expected_day IS NOT ? AND realized_day IS NULL',(due,rid,number,due))
