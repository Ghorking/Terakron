"""Check each financial workflow near the local day and month rollover."""
from base64 import b64encode
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sqlcipher3 import dbapi2
import database_backend
from app import Accounts
from card_invoices import CardInvoices
from card_payment_imports import CardPaymentImports
from card_purchases import CardPurchases
from cards import Cards
from conference_decisions import ConferenceDecisions
from connection_registry import ConnectionRegistry
from encrypted_store import EncryptedStore
from file_imports import Imports
from finance_validation import FinanceValidationError
from interchange_states import metadata
from wealth_history import WealthHistory


def refused(run, field):
    try:
        run()
    except FinanceValidationError as error:
        assert error.field == field, (field, error)
    else:
        raise AssertionError('A operação futura foi aceita: ' + field)


def exercise(accounts, clock):
    previous, next_day = '2026-04-30', '2026-05-01'
    before = datetime(2026, 5, 1, 2, 59, tzinfo=timezone.utc)
    after = datetime(2026, 5, 1, 3, 0, tzinfo=timezone.utc)
    clock.now.side_effect = lambda tz: before.astimezone(tz)

    accounts.create('Banco QA', '1000', '2025-01-01')
    category = accounts.create_category(dict(name='Despesas QA', kind='expense'))
    card_settings = dict(command_key='cartao-fuso-qa', name='Cartão QA', payment_account_id=1,
                         limit='1000', initial_balance='0', closing_day=10, due_day=20, closing_policy='next')
    cards = Cards(accounts)
    card = cards.create(card_settings)['card_id']
    purchases = CardPurchases(accounts)
    movement = dict(account_id=1, kind='expense', description='Despesa local QA', amount='90.00',
                    day=next_day, category_id=category)
    purchase = dict(card_id=card, description='Compra local QA', amount='10.00', purchased=next_day,
                    installments=1, realize=True)
    refused(lambda: accounts.add_movement(movement), 'day')
    refused(lambda: purchases.preview(purchase), 'purchased')
    movement_id = accounts.add_movement(dict(movement, day=previous))
    assert purchases.preview(dict(purchase, realize=False))['allocations']
    print('APROVADO: realização manual respeita a data local em conta e cartão.')

    with accounts.connect() as db:
        april = WealthHistory.report(db,'2026-04','1',start_month='2026-04')['rows'][0]
        assert (april['day'],april['partial'],april['cents']) == (previous,False,91000), april
        try:
            WealthHistory.report(db,'2026-05','1')
        except ValueError as error:
            assert 'mês futuro' in str(error), error
        else:
            raise AssertionError('Patrimônio exibiu maio antes da virada local.')

    statement = (
        'data;tipo;valor;descricao;registro;estado\n'
        '01/05/2026;despesa;23,32;Importado realizado QA;realizado;confirmado\n'
        '01/05/2026;despesa;24,41;Importado previsto QA;planejado;previsto\n'
    )
    importer = Imports(accounts)
    payload = dict(filename='fuso-qa.csv', source='fuso-qa', content=b64encode(statement.encode()).decode(),
                   default_account_id=1)
    realized, planned = importer.preview(payload, 'qa-fuso')['rows']
    assert realized['error_field'] == 'day' and realized['errors'], realized
    assert planned['planned'] and not planned['errors'], planned
    print('APROVADO: importação recusa realizado futuro e aceita previsão no mesmo dia.')

    refused(lambda: metadata(dict(estado='conciliado', data_conferencia=next_day), previous), 'reconciled_day')
    entry = accounts.entry_lifecycle.adopt(movement_id=movement_id)
    reconciliation = dict(request_key='conferencia-fuso-qa', entry_id=entry['id'],
                          expected_revision=entry['revision'], account_id=1, kind='expense', state=3,
                          description=movement['description'], amount=movement['amount'],
                          expected_day=previous, category_id=category, checked=True)
    result = accounts.entry_lifecycle.save(reconciliation)
    assert result['reconciled_day'] == previous and result['movement_id'] == movement_id, result
    try:
        ConferenceDecisions.day(next_day, 'Data da conferência')
    except ValueError as error:
        assert 'hoje ou data anterior' in str(error)
    else:
        raise AssertionError('O comparador aceitou prova de amanhã.')
    print('APROVADO: data de conferência padrão e prova importada usam o mesmo dia local.')

    payment = dict(data=next_day, _bradesco_payment_cents=1000)
    refused(lambda: CardPaymentImports.evidence(payment, {'id':card}, '2026-05'), 'day')
    assert CardPaymentImports.evidence(dict(payment, data=previous), {'id':card}, '2026-05')['day'] == previous
    print('APROVADO: débito futuro do Bradesco fica fora da conferência.')

    budget = accounts.budgets.suggestion('2026-05', category)
    assert [item['month'] for item in budget['samples']] == ['2026-01','2026-02','2026-03'], budget
    assert budget['mean_cents'] == 0, budget
    clock.now.side_effect = lambda tz: after.astimezone(tz)
    budget = accounts.budgets.suggestion('2026-05', category)
    assert [item['month'] for item in budget['samples']] == ['2026-02','2026-03','2026-04'], budget
    assert budget['mean_cents'] == 3000, budget
    print('APROVADO: média do orçamento só inclui abril quando o mês local termina.')
    clock.now.side_effect = lambda tz: before.astimezone(tz)

    opening = dict(card_settings, command_key='saldo-fuso-qa', name='Cartão com saldo QA', initial_balance='-20')
    opening_quote = cards.preview_registration(opening)
    with_debt = cards.create(dict(opening, expected_signature=opening_quote['signature']))['card_id']
    with accounts.connect() as db:
        saved = db.execute('SELECT a.initial_day FROM accounts a JOIN cards c ON c.account_id=a.id WHERE c.id=?',
                           (with_debt,)).fetchone()
        assert saved == (previous,), saved
    print('APROVADO: cadastro com dívida usa a data local para o saldo inicial.')

    fixed = CardInvoices(accounts).report(card)
    assert (fixed['fixed_projection_start'], fixed['fixed_projection_end']) == ('2026-04-01','2027-04-01'), fixed
    print('APROVADO: consulta de compromissos do cartão inicia no mês local.')

    clock.now.side_effect = lambda tz: after.astimezone(tz)
    assert not importer.preview(payload, 'qa-fuso')['rows'][0]['errors']
    assert CardPaymentImports.evidence(payment, {'id':card}, '2026-05')['day'] == next_day
    assert CardInvoices(accounts).report(card)['fixed_projection_start'] == '2026-05-01'
    assert purchases.preview(purchase)['allocations']
    assert accounts.add_movement(movement)
    with accounts.connect() as db:
        may = WealthHistory.report(db,'2026-05','1',start_month='2026-05',include_monthly=True)['rows'][0]
        assert (may['day'],may['partial'],may['cents'],may['expense']) == (next_day,True,82000,9000), may
    print('APROVADO: evolução patrimonial realizada respeita o fechamento de mês em Brasília.')


if __name__ == '__main__':
    with TemporaryDirectory() as folder:
        path = Path(folder).resolve() / 'qa-fuso.db'
        database_backend.configure(ConnectionRegistry(EncryptedStore(dbapi2), {path: token_bytes(32)}))
        with patch('account_dates.datetime') as clock:
            exercise(Accounts(path, enable_cards=True), clock)
