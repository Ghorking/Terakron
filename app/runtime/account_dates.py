"""Datas e mensagens de validação financeira."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


from finance_validation import FinanceValidationError


try:
    SAO_PAULO = ZoneInfo('America/Sao_Paulo')
except ZoneInfoNotFoundError:
    SAO_PAULO = timezone(timedelta(hours=-3))


def today_in_sao_paulo():
    return datetime.now(SAO_PAULO).date()


class InitialDateError(FinanceValidationError):
    """Validação de negócio segura para exibir ao titular autenticado."""
    pass


def initial_date_error(name, day, initial, label='do lançamento'):
    """Retorna erro conciso com a conta e ambas as datas relevantes."""
    if not initial:
        return InitialDateError(f'Conta {name}: defina a data do saldo inicial.')
    field = 'purchased' if label == 'da compra' else 'expected_day' if 'prevista' in label else 'day'
    def display(value):
        return date.fromisoformat(str(value)).strftime('%d/%m/%Y')
    if label == 'da compra':
        return InitialDateError(
            f'Cartão {name}: compra de {display(day)} anterior ao saldo inicial de {display(initial)}. '
            'Confira se a compra já está no saldo inicial para evitar contá-la duas vezes.',
            field=field,
        )
    return InitialDateError(f'Conta {name}: Data {label} {display(day)} anterior ao saldo inicial da conta ({display(initial)}).', field=field)


def validate_application_initial_day(account_name, initial_day, day):
    if initial_day and day.isoformat()<initial_day:
        raise initial_date_error(account_name,day,initial_day,'da aplicação')


def initial_date_error_for(db, account_id, day, initial, label='do lançamento'):
    row=db.execute('SELECT name FROM accounts WHERE id=?',(account_id,)).fetchone()
    return initial_date_error(row[0] if row else str(account_id),day,initial,label)


def has_zero_card_opening(db, account_id):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cards'").fetchone():
        return False
    return db.execute('''SELECT 1 FROM cards c JOIN accounts a ON a.id=c.account_id
                         WHERE a.id=? AND a.cents=0''', (account_id,)).fetchone() is not None
