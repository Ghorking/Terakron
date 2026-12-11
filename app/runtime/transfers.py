from finance_validation import DIFFERENT_ACCOUNTS, FinanceValidationError, INVALID_DATE, POSITIVE_AMOUNT
from account_dates import has_zero_card_opening, initial_date_error, initial_date_error_for
from datetime import date
"""TransferÃªncias registradas atomicamente nas duas contas."""


class Transfers:
    def __init__(self,accounts):
        self.accounts=accounts

    def list(self):
        with self.accounts.connect() as db:
            return [dict(id=r[0],source_id=r[1],destination_id=r[2],cents=r[3],day=r[4],description=r[5],deleted=bool(r[6]),payment_method_id=r[7]) for r in db.execute('SELECT id,source_id,destination_id,cents,day,description,deleted,payment_method_id FROM transfers ORDER BY day DESC,id DESC')]

    def validate(self,db,data,historical_accounts=(),allow_future=False):
        source,destination=data.get('source_id'),data.get('destination_id')
        if type(source) is not int or type(destination) is not int or source==destination:
            raise FinanceValidationError(DIFFERENT_ACCOUNTS, field='destination_id')
        if allow_future:
            try:day=date.fromisoformat(data.get('day','')).isoformat()
            except (ValueError,TypeError):raise FinanceValidationError(INVALID_DATE, field='day') from None
        else:day=self.accounts.valid_day(data.get('day'))
        cents=self.accounts.parse_amount(data.get('amount'))
        if cents<=0:
            raise FinanceValidationError(POSITIVE_AMOUNT, field='amount')
        description=data.get('description','')
        if not isinstance(description,str) or len(description.strip())>160:
            raise FinanceValidationError('Informe uma descrição com até 160 caracteres.', field='description')
        for account_id in (source,destination):
            account=db.execute('SELECT initial_day,active FROM accounts WHERE id=?',(account_id,)).fetchone()
            if not account:
                raise FinanceValidationError('Conta não encontrada.')
            if not account[1] and account_id not in historical_accounts:
                raise FinanceValidationError('Reative as contas antes de registrar novas transferências nelas.')
            if account[0] and day<account[0] and not has_zero_card_opening(db,account_id):
                raise initial_date_error_for(db,account_id,day,account[0],'da transferência')
        return source,destination,cents,day,description.strip() or 'TransferÃªncia entre contas'

    @staticmethod
    def existing(db,transfer_id):
        if type(transfer_id) is not int:
            raise FinanceValidationError('Transferência inválida.')
        row=db.execute('SELECT source_id,destination_id,cents,day,description,deleted,payment_method_id FROM transfers WHERE id=?',(transfer_id,)).fetchone()
        if not row:
            raise FinanceValidationError('Transferência não encontrada.')
        legs=db.execute('SELECT account_id,cents,day,deleted,category_id,payment_method_id FROM movements WHERE transfer_id=? ORDER BY cents',(transfer_id,)).fetchall()
        expected=[(row[0],-row[2],row[3],row[5],None,row[6]),(row[1],row[2],row[3],row[5],None,row[6])]
        if legs!=expected:
            raise FinanceValidationError('Transferência inconsistente. Nenhuma alteração foi aplicada.')
        return row

    def save(self,data,*,original_movement_id=None):
        transfer_id=data.get('transfer_id')
        if data.get('recurrence') is not None:
            if transfer_id is not None:raise FinanceValidationError('Crie uma nova série para transferências recorrentes.')
            return self.accounts.transfer_recurrences.create(data)
        with self.accounts.connect() as db:
            previous=self.existing(db,transfer_id) if transfer_id is not None else None
            source,destination,cents,day,description=self.validate(db,data,previous[:2] if previous else ())
            old_method=db.execute('SELECT payment_method_id FROM transfers WHERE id=?',(transfer_id,)).fetchone() if transfer_id is not None else None
            method=self.accounts.payment_methods.validate(db,data.get('payment_method_id',old_method[0] if old_method else None),'transfer',old_method[0] if old_method else None)
            if transfer_id is None:
                transfer_id=db.execute('INSERT INTO transfers(source_id,destination_id,cents,day,description,payment_method_id) VALUES (?,?,?,?,?,?)',(source,destination,cents,day,description,method)).lastrowid
                original_value = None
                if original_movement_id is not None:
                    original = db.execute('''SELECT cents FROM movements WHERE id=? AND deleted=0
                        AND transfer_id IS NULL AND recurrence_id IS NULL''', (original_movement_id,)).fetchone()
                    if not original:
                        raise FinanceValidationError('O lançamento original não pode ser convertido.')
                    original_value = cents if original[0] > 0 else -cents
                for account_id,value in ((source,-cents),(destination,cents)):
                    if value == original_value:
                        db.execute('''UPDATE movements SET account_id=?,description=?,day=?,cents=?,transfer_id=?,
                            payment_method_id=?,category_id=NULL,contact_id=NULL WHERE id=?''',
                            (account_id,description,day,value,transfer_id,method,original_movement_id))
                    else:
                        db.execute('INSERT INTO movements(account_id,description,day,cents,transfer_id,payment_method_id) VALUES (?,?,?,?,?,?)',
                                   (account_id,description,day,value,transfer_id,method))
                if original_movement_id is not None:
                    db.execute('UPDATE attachments SET transfer_id=?, movement_id=NULL WHERE movement_id=?',
                               (transfer_id, original_movement_id))
            else:
                row=self.existing(db,transfer_id)
                if row[5]:
                    raise FinanceValidationError('Restaure a transferência antes de editar.')
                # Os IDs das pontas são referenciados pelo histórico da importação.
                source_leg, destination_leg = (leg[0] for leg in db.execute(
                    'SELECT id FROM movements WHERE transfer_id=? ORDER BY cents', (transfer_id,)))
                db.execute('UPDATE transfers SET source_id=?,destination_id=?,cents=?,day=?,description=?,payment_method_id=? WHERE id=?',(source,destination,cents,day,description,method,transfer_id))
                for identity, account_id, value in ((source_leg,source,-cents),(destination_leg,destination,cents)):
                    db.execute('''UPDATE movements SET account_id=?,description=?,day=?,cents=?,payment_method_id=?
                        WHERE id=?''', (account_id,description,day,value,method,identity))
            return transfer_id

    def change_deleted(self,data):
        if type(data.get('deleted')) is not bool:
            raise FinanceValidationError('Ação inválida.')
        with self.accounts.connect() as db:
            row=self.existing(db,data.get('transfer_id'))
            if not data['deleted']:
                self.validate(db,dict(source_id=row[0],destination_id=row[1],amount=f'{row[2]//100}.{row[2]%100:02d}',day=row[3],description=row[4]),row[:2])
            db.execute('UPDATE movements SET deleted=? WHERE transfer_id=?',(int(data['deleted']),data['transfer_id']))
            db.execute('UPDATE transfers SET deleted=? WHERE id=?',(int(data['deleted']),data['transfer_id']))
