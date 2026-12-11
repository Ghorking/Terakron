"""C02 (Bloco 3): remendos de notas incorporados aos módulos de origem preservam o comportamento."""
import io
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))
from beta_access_http import BetaAccessApp  # noqa: E402
import notas_extensoes  # noqa: E402


def body(path, payload, fields):
    raw = json.dumps(payload).encode()
    env = {'PATH_INFO': path, 'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw)}
    return BetaAccessApp._body(env, fields)


workspace = '/api/workspaces/' + '0' * 8 + '-0000-0000-0000-' + '0' * 12
# 1) notas_preferencia_proventos → BetaAccessApp._body: a preferência aceita booleano, só nessa rota.
assert body(workspace + '/invest-suggestions', {'enabled': True}, {'enabled'})['enabled'] is True
assert body(workspace + '/invest-suggestions', {'enabled': False}, {'enabled'})['enabled'] is False
try:
    body(workspace + '/outra-acao', {'enabled': True}, {'enabled'})
except Exception:
    pass
else:
    raise AssertionError('Booleano aceito fora da rota de sugestões')
assert 'notas_preferencia_proventos' not in {m for m, _ in notas_extensoes.ORDER}
assert not (root / 'runtime' / 'notas_preferencia_proventos.py').exists()
# 2) notas_historico_pdf → investment_notes.note_history mostra o estado do PDF.
import investment_notes  # noqa: E402
assert investment_notes.note_history is not investment_notes._note_history_rows
assert 'notas_historico_pdf' not in {m for m, _ in notas_extensoes.ORDER}
assert not (root / 'runtime' / 'notas_historico_pdf.py').exists()
# 3) notas_balanco_cotacoes → investment_valuation.monthly_balance_sheet usa as cotações de mercado da carteira.
import sqlite3  # noqa: E402
import types  # noqa: E402
from datetime import date  # noqa: E402
import investment_valuation  # noqa: E402

calls = []
row = dict(day='2026-07-31', partial=False, accounts_count=1, positive_cents=10_000, negative_cents=-2_000, covered=True)
fake_history = types.ModuleType('wealth_history')
fake_history.WealthHistory = type('W', (), {'report': staticmethod(lambda *a, **k: {'rows': [row]})})
original_points, saved_history = investment_valuation.valuation_points, sys.modules.get('wealth_history')
sys.modules['wealth_history'] = fake_history
investment_valuation.valuation_points = lambda db, days, **kw: calls.append(kw) or [dict(
    positive_cents=5_000, negative_cents=-1_000, missing={}, missing_names={}, estimated_positions=2)]
try:
    db = sqlite3.connect(':memory:')
    plain = investment_valuation.monthly_balance_sheet(db, '2026-07', date(2026, 12, 8))
    assert not calls and 'estimated_positions' not in plain and plain['net_cents'] == 8_000
    db.execute('CREATE TABLE investment_assets (id)')
    result = investment_valuation.monthly_balance_sheet(db, '2026-07', date(2026, 12, 8))
    assert calls == [dict(include_sides=True, market_quotes=True, recent_market=False)], calls
    assert result['covered_assets_cents'] == 15_000 and result['covered_liabilities_cents'] == 3_000
    assert result['net_cents'] == 12_000 and result['estimated_positions'] == 2
    row['day'] = '2026-12-08'
    investment_valuation.monthly_balance_sheet(db, '2026-12', date(2026, 12, 8))
    assert calls[-1]['recent_market'] is True
finally:
    investment_valuation.valuation_points = original_points
    if saved_history is None:
        sys.modules.pop('wealth_history', None)
    else:
        sys.modules['wealth_history'] = saved_history
assert 'notas_balanco_cotacoes' not in {m for m, _ in notas_extensoes.ORDER}
assert not (root / 'runtime' / 'notas_balanco_cotacoes.py').exists()
# 4) notas_daytrade → investment_notes.same_day_quantities/prepare_note_pages e indicadores D#2@ no leitor.
import sinacor_cash_trades  # noqa: E402
from types import SimpleNamespace as T  # noqa: E402
assert '[D@#2]+' in sinacor_cash_trades.TRADE.pattern
assert investment_notes.same_day_quantities.__module__ == 'investment_notes'
assert not getattr(investment_notes.prepare_note_pages, '_local_daytrade_fix', False)
trade = lambda side, qty, price, sec='PETR4', flags='': T(market='vista', security=sec, option_month=None, side=side, quantity=qty, unit_price=price, flags=flags)
q, amb = investment_notes.same_day_quantities(T(trades=[trade('C', 100, 10), trade('V', 60, 11), trade('C', 50, 12), trade('V', 10, 5, 'VALE3')]))
assert q == [60, 60, 0, 0] and amb == [dict(security='PETR4', side='C', lines=[1, 3])], (q, amb)
try:
    investment_notes.same_day_quantities(T(trades=[trade('C', 10, 5, 'VALE3', 'D')]))
except ValueError as error:
    assert 'contraparte day trade' in str(error)
else:
    raise AssertionError('Day trade sem contraparte aceito')
assert 'notas_daytrade' not in {m for m, _ in notas_extensoes.ORDER}
assert not (root / 'runtime' / 'notas_daytrade.py').exists()
# 5) notas_bmf_conferencia → note_conference.review/store_review e investment_notes.confirm_note.
import note_conference  # noqa: E402
assert note_conference.review is not note_conference._review_base
assert note_conference.store_review is not note_conference._store_review_base
for bad in ({'confirm_bmf_irrf': 'sim'}, {'confirm_bmf_irrf': True}):
    try:
        note_conference.review({}, bad, 'k', 'w')
    except ValueError as error:
        assert 'IRRF' in str(error)
    else:
        raise AssertionError('Escolha de IRRF inválida aceita')
try:
    investment_notes.confirm_note(None, {'bmf_irrf_inferred': True, 'review': {'choices': {'confirm_bmf_irrf': False}}}, 'ator')
except investment_notes.FinanceValidationError as error:
    assert 'hipótese de IRRF' in str(error)
else:
    raise AssertionError('Nota BM&F sem confirmação de IRRF importada')
assert 'notas_bmf_conferencia' not in {m for m, _ in notas_extensoes.ORDER}
assert not (root / 'runtime' / 'notas_bmf_conferencia.py').exists()
# 6) notas_duplicada_revisao, notas_btg_integracao e notas_duplicada_confirmada → beta_imports, investment_notes,
#    note_conference e o adaptador BTG sem install(); cada chamador mantém a regra de duplicidade que recebia.
import beta_imports  # noqa: E402
import notas_btg_integracao  # noqa: E402
import notas_duplicada_upgrade  # noqa: E402
assert notas_extensoes.ORDER == () and notas_extensoes.install_all() in (True, False)
assert not hasattr(notas_btg_integracao, 'install')
assert notas_duplicada_upgrade.previous_note is investment_notes._previous_note_base
assert note_conference._review_bmf is not note_conference.review
assert note_conference.resolve({'security': 'PETR4', 'market': 'vista'}, {'PETR4': ('PETROBRAS', 'PN', 'BRPETRACNPR6', 'COTAHIST')})['ticker'] == 'PETR4'
db = sqlite3.connect(':memory:')
db.execute('CREATE TABLE investment_notes (id INTEGER PRIMARY KEY, account_id, broker, number, trading_day, settlement_day, net_cents, document_sha256, trades_json)')
stored = [dict(side='C', security='PETR4', quantity=100, unit_price='10', gross_cents=100000)]
db.execute('INSERT INTO investment_notes VALUES (7, 1, "XP", "123", "2026-07-01", "2026-07-03", -100000, "abc", ?)', (json.dumps(stored),))
note = dict(account_id=2, broker='XP', number='123', trading_day='2026-07-01', settlement_day='2026-07-03',
            reported_net_cents=-100000, document_sha256='abc', trades=stored)
assert investment_notes.previous_note(db, note) == dict(id=7, match='other_account')
assert investment_notes.previous_note(db, dict(note, review={'choices': {'confirm_other_account': True}})) is None
assert investment_notes._previous_note_base(db, dict(note, review={'choices': {'confirm_other_account': True}})) == dict(id=7, match='other_account')
assert investment_notes.previous_note(db, dict(note, account_id=1)) == dict(id=7, match='same_pdf')
try:
    note_conference.review({}, {'confirm_other_account': 'sim'}, 'k', 'w')
except ValueError as error:
    assert 'outra conta' in str(error)
else:
    raise AssertionError('Confirmação de outra conta inválida aceita')
for name in ('notas_duplicada_revisao', 'notas_duplicada_confirmada'):
    assert not (root / 'runtime' / f'{name}.py').exists()
assert {'note_preview', 'note_commit', '_note_preview_base', '_note_commit_base'} <= set(vars(beta_imports.BetaImports))
print('APROVADO: C02 — os oito remendos de notas incorporados aos módulos de origem; nenhuma troca de função na inicialização.')
