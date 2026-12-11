"""Exercita os contratos emitidos com a grafia antiga e as novas aplicações."""
import json
import sqlite3
from unittest.mock import patch

from finance_validation import FinanceValidationError
from fixed_income_application import fixed_asset, read_terms
from fixed_income_terms_edit import edit
from investment_private_cash import catalog
from investment_records import save, snapshot
from investment_valuation import valuation_points


def instrument(product, rate='11'):
    terms = dict(kind='private', product=product, issuer='Banco QA', cnpj='', expiry='2029-12-04',
                 rate_type='fixed', rate=rate, code='QA-LIG-1')
    return read_terms(dict(fixed_terms=terms, settlement_day='2026-12-01'))


with sqlite3.connect(':memory:') as db:
    current = instrument('LIG')
    assert current == instrument('LGI')
    asset = fixed_asset(db, current, create=True)
    assert snapshot(db)['assets'][0]['kind'] == 'LIG'
    stored = db.execute('SELECT instrument_key,terms FROM investment_fixed_titles').fetchone()
    legacy = dict(json.loads(stored[1]), asset_class='LGI')
    old_name = current['name'].replace('LIG ·', 'LGI ·', 1)
    db.execute("UPDATE investment_assets SET kind='LGI', name=? WHERE id=?", (old_name, asset))
    db.execute('UPDATE investment_fixed_titles SET terms=? WHERE asset=?', (json.dumps(legacy), asset))
    assert fixed_asset(db, current, create=True) == asset
    assert len(snapshot(db)['assets']) == 1
    assert snapshot(db)['assets'][0]['name'] == current['name']
    assert catalog(db)[asset]['kind'] == 'LIG'
    assert db.execute('SELECT name,kind FROM investment_assets').fetchone() == (old_name, 'LGI')
    db.execute('INSERT INTO investment_positions(account,asset,day,quantity) VALUES(?,?,?,?)',
               (1, asset, '2026-12-01', '10'))
    db.execute('INSERT INTO investment_quotes VALUES(?,?,?,?)',(asset, '2026-12-01', '12.35', 'QA'))
    point, = valuation_points(db, ['2026-12-01'], asset_id=asset, include_holdings=True)
    assert point['covered_cents'] == 12350
    assert point['holdings'][0]['quantity'] == '10'
    values=dict(issuer='Banco QA',code='QA-LIG-1', rate_type='fixed',rate='11',expiry='2029-12-04',asset=asset)
    try:
        edit(db, values)
    except FinanceValidationError as exc:
        assert 'iguais' in str(exc)
    else:
        raise AssertionError('A grafia antiga não deve criar uma alteração contratual.')
    with patch('fixed_income_terms_edit._estimate',return_value=None):
        edit(db, dict(values,rate='12',confirm='1'))
    before, = db.execute('SELECT before_terms FROM investment_fixed_title_changes').fetchone()
    assert json.loads(before) == legacy
    ident = save(db,'asset-add',dict(name='Minha letra',asset_class='LGI'))['asset_id']
    assert db.execute('SELECT name,kind FROM investment_assets WHERE id=?',(ident,)).fetchone() == ('Minha letra','LIG')
    db.execute("UPDATE investment_assets SET active=0 WHERE id=?",(asset,))
    try:
        fixed_asset(db, instrument('LIG','12'), create=True)
    except FinanceValidationError:
        pass
    else:
        raise AssertionError('Título inativo duplicado.')
print('APROVADO: LIG, compatibilidade LGI, cadastro único, edição, histórico e título inativo.')
