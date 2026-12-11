"""Reversible exclusion of one planned occurrence, without shifting its series."""
from datetime import date
import database_backend as sqlite3
from recurrences import Recurrences


class OccurrenceCancellations:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def migrate(db):
        for table,parent in [('recurrence_cancellations','recurrences'),('transfer_recurrence_cancellations','transfer_recurrences')]:
            db.execute(f'CREATE TABLE IF NOT EXISTS {table}(recurrence_id INTEGER NOT NULL REFERENCES {parent}(id),number INTEGER NOT NULL CHECK(number>0),canceled INTEGER NOT NULL CHECK(canceled IN (0,1)),updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(recurrence_id,number))')

    def change(self,data):
        kind,rid,number,canceled=data.get('kind'),data.get('recurrence_id'),data.get('number'),data.get('canceled')
        if kind not in ('income','expense','transfer') or type(rid) is not int or type(number) is not int or number<1 or type(canceled) is not bool:raise ValueError('Ocorrência ou ação inválida.')
        transfer=kind=='transfer';parent='transfer_recurrences' if transfer else 'recurrences';table='transfer_recurrence_cancellations' if transfer else 'recurrence_cancellations'
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            row=cursor.execute(f'SELECT * FROM {parent} WHERE id=?',(rid,)).fetchone()
            if not row or not row['active'] or row['count'] is not None and number>row['count']:raise ValueError('Série encerrada ou ocorrência inválida.')
            try:self.accounts.recurrence_programming.rule_due(db,dict(row),number,transfer)
            except (ValueError,OverflowError):raise ValueError('Ocorrência inválida.') from None
            actual='transfers' if transfer else 'movements';foreign='transfer_recurrence_id' if transfer else 'recurrence_id'
            if db.execute(f'SELECT 1 FROM {actual} WHERE {foreign}=? AND occurrence_number=?',(rid,number)).fetchone():raise ValueError('Ocorrência já registrada. Edite, exclua ou restaure o lançamento realizado pelo extrato.')
            db.execute(f'INSERT INTO {table}(recurrence_id,number,canceled) VALUES (?,?,?) ON CONFLICT(recurrence_id,number) DO UPDATE SET canceled=excluded.canceled,updated_at=CURRENT_TIMESTAMP',(rid,number,int(canceled)))
            db.execute('UPDATE lifecycle_entries SET deleted=?,revision=revision+1 WHERE id=(SELECT entry_id FROM lifecycle_occurrences WHERE '+foreign+'=? AND number=?) AND deleted!=? AND realized_day IS NULL',(int(canceled),rid,number,int(canceled)))
