"""1.0088 r13: datas da aplicação em renda fixa (investimento, liquidação e vencimento), com dados fictícios."""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))

from finance_validation import FinanceValidationError  # noqa: E402
from fixed_income_application import fixed_asset, read_terms  # noqa: E402
from investment_operation_changes import date_warnings, target_values, title_expiry, update_cash  # noqa: E402


def refused(call, text):
    try:
        call()
    except FinanceValidationError as error:
        assert text in str(error), str(error)
    else:
        raise AssertionError('Deveria recusar: ' + text)


with sqlite3.connect(':memory:') as db:
    terms = dict(kind='cdb', issuer='Banco Fictício QA', cnpj='', expiry='2031-01-10', rate_type='cdi-plus', rate='15', code='CDBQA1')
    asset = fixed_asset(db, read_terms(dict(fixed_terms=terms, settlement_day='2025-01-09')), create=True)
    db.execute('CREATE TABLE accounts(id INTEGER PRIMARY KEY, name TEXT, initial_day TEXT)')
    db.execute("INSERT INTO accounts VALUES(1,'Conta Fictícia','2024-01-01')")
    assert title_expiry(db, asset) == '2031-01-10'
    original = dict(operation='application', asset=asset, cash_account=1, account=1, day='2025-01-09',
                    principal=True, **{'class': 'CDB'})
    values = dict(day='2025-01-09', settlement='2031-01-10', quantity='', amount='5000,00', receipt='')
    same = target_values(db, original, 1, values, '2026-12-07')
    assert date_warnings(db, original, same) == [
        'A liquidação está igual ao vencimento do título (10/01/2031). Confira a data de liquidação no comprovante.']
    fixed = target_values(db, original, 1, dict(values, settlement='2025-01-09'), '2026-12-07')
    assert fixed['settlement'] == '2025-01-09' and date_warnings(db, original, fixed) == []
    refused(lambda: target_values(db, original, 1, dict(values, settlement='2031-01-11'), '2026-12-07'),
            'até o vencimento')
    refused(lambda: target_values(db, original, 1, dict(values, settlement='2025-01-08'), '2026-12-07'),
            'liquidação na mesma data ou depois')

    calls = []

    class Lifecycle:
        def save(self, data, **options):
            calls.append((data, options))
            return dict(revision=data['expected_revision'] + 1)

    class Accounts:
        entry_lifecycle = Lifecycle()

    entry = dict(id=7, revision=1, state=1, realized_day=None, expected_day='2031-01-10', account_id=1, kind='expense',
                 description='Aplicação QA', category_id=None, contact_id=None, payment_method_id=None)
    update_cash(Accounts(), entry, fixed, 'k', 'Correção', '2026-12-07')
    data, options = calls[-1]
    assert (data['state'], data['expected_day'], data['realized_day']) == (2, '2025-01-09', '2025-01-09')
    assert options == {'return_to_plan': False, 'realization': True} and data['confirm_realization'] is True
    update_cash(Accounts(), entry, dict(fixed, settlement='2027-01-04'), 'k2', 'Correção', '2026-12-07')
    data, _ = calls[-1]
    assert (data['state'], data['realized_day']) == (1, None)
print('APROVADO: avisos e limites das três datas e realização da previsão na liquidação corrigida.')
