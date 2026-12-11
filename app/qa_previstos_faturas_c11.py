"""C11 (Bloco 3): um mesmo previsto de cartão não aparece em mais de uma fatura. Banco SQLCipher exclusivamente fictício."""
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from sqlcipher3 import dbapi2
import database_backend
from encrypted_store import EncryptedStore
from connection_registry import ConnectionRegistry
from app import Accounts
from beta_writes import BoundAccounts
from cards import Cards
from card_purchases import CardPurchases
from card_recurrences import CardRecurrences
from card_fixed_series import CardFixedSeries
from card_statement import CardStatement

MONTHS = ['2026-07', '2026-08', '2026-09', '2026-10', '2026-11', '2026-12', '2027-01']


def statement(db, card, month):
    page = CardStatement.build(db, card, month, include_planned=True)
    rows = list(page['rows'])
    while page['next_offset'] is not None:
        page = CardStatement.build(db, card, month, include_planned=True, offset=page['next_offset'])
        rows.extend(page['rows'])
    return rows


def check(db, card, label):
    seen = defaultdict(list)
    for month in MONTHS:
        for row in statement(db, card, month):
            seen[(row['kind'], row['id'], row['number'], row['description'])].append(month)
    repeated = {k: v for k, v in seen.items() if len(v) > 1}
    assert not repeated, (label, repeated)
    return seen


with TemporaryDirectory() as folder:
    path = Path(folder) / 'qa.sqlite3'
    database_backend.configure(ConnectionRegistry(EncryptedStore(dbapi2), {path.resolve(): token_bytes(32)}))
    a = Accounts(path, enable_cards=True)
    a.create('Banco QA', '1000', '2026-01-01')
    with a.mutation() as db:
        bound = BoundAccounts(db, 1, 'qa-c11', writable=True)
        card = Cards(bound).create(dict(command_key='card-c11', name='Cartão C11', payment_account_id=1, limit='50000', initial_balance='0',
                                        initial_day='2026-01-01', closing_day=10, due_day=20, closing_policy='next'))['card_id']
        p = CardPurchases(bound)
        # Compra parcelada prevista e compra parcelada realizada, uma antes e outra depois do fechamento.
        for key, day, realize in (('parc-prev', '2026-07-12', False), ('parc-real', '2026-07-08', True)):
            data = dict(command_key=key, card_id=card, description='Parcelada ' + key, purchased=day, amount='400.00', installments=4,
                        realize=realize, category_id=None)
            q = p.preview(data)
            p.create(dict(data, expected_signature=q['signature'], confirm_plan=True, confirm_limit=True, confirm_realization=True))
        # Recorrência mensal com 6 ocorrências, primeira realizada.
        series = CardRecurrences(bound)
        data = dict(command_key='rec-c11', card_id=card, description='Assinatura C11', purchased='2026-07-10', amount='39.90', count=6,
                    frequency='month', interval=1, realize=True, category_id=None)
        q = series.preview(data)
        series.create(dict(data, expected_signature=q['signature'], confirmed=True))
        # Série fixa sem término, prevista, com data no fim do mês.
        fixed = CardFixedSeries(bound)
        fd = dict(command_key='fixa-c11', card_id=card, description='Fixa C11', purchased='2026-07-31', amount='25.00', frequency='month',
                  interval=1, realize=False, category_id=None)
        fq = fixed.preview(fd)
        fixed.create(dict(fd, expected_signature=fq['signature'], confirmed=True))
        seen = check(db, card, 'antes do fechamento')
        names = defaultdict(int)
        for kind, ident, number, description in seen:
            names[description] += 1
        assert names['Parcelada parc-prev'] == 4 and names['Parcelada parc-real'] == 4, names
        assert names['Assinatura C11'] == 6, names
        assert names['Fixa C11'] >= 6, names
        # Fechamento: fatura com previsto não fecha (o previsto não fica preso numa fatura fechada);
        # fatura só com realizados fecha e os previstos seguem em uma única fatura.
        from card_closing import CardClosing
        from finance_validation import FinanceValidationError
        closing = CardClosing(bound)
        closed = blocked = 0
        for due in ('2026-07-20', '2026-08-20', '2026-09-20'):
            request = dict(card_id=card, invoice_due=due, state='closed', reason='Conferida C11')
            try:
                quote = closing.preview(request)
            except FinanceValidationError as error:
                assert 'compras previstas' in str(error), error
                blocked += 1
                continue
            closing.save(dict(request, command_key='fechar-' + due, confirmed=True, expected_signature=quote['signature']))
            closed += 1
        assert closed and blocked, (closed, blocked)
        after = check(db, card, 'depois do fechamento')
        assert sorted(after) == sorted(seen), (set(after) ^ set(seen))
print('APROVADO: C11 — parcelas, recorrência e série fixa previstas aparecem uma única vez entre as faturas de 07/2026 a 01/2027, antes e depois de fechar fatura; fatura com previsto não fecha.')
