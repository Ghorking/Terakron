import sqlite3
from investment_records import save,snapshot
db=sqlite3.connect(':memory:')
db.execute('CREATE TABLE accounts(id INTEGER PRIMARY KEY, active INTEGER, account_type TEXT)')
db.executemany('INSERT INTO accounts VALUES(?,1,?)',[(1,'investment'),(2,'checking')])
save(db,'portfolio-link',dict(account='1',bank='2',revision='0',name='Carteira QA'))
save(db,'asset-add',dict(name='Fundo QA',asset_class='Fundo'))
save(db,'position-add',dict(account='1',asset='1',day='2026-11-22',quantity='1,2345'))
save(db,'portfolio-link',dict(account='2',bank='',revision='0',name='Carteira direta QA'))
save(db,'position-add',dict(account='2',asset='1',day='2026-11-21',quantity='2'))
save(db,'event-add',dict(account='2',asset='1',day='2026-11-21',description='Evento QA'))
from finance_validation import FinanceValidationError
try:
    save(db,'portfolio-link',dict(account='2',bank='2',revision='1',name='Vínculo duplicado QA'))
except FinanceValidationError:
    pass
else:
    raise AssertionError('A conta corrente não pode ser vinculada a si mesma.')
save(db,'asset-archive',dict(asset='1',revision='1'))
r=snapshot(db)
assert r['positions'][0]['quantity']=='1.2345' and not r['assets'][0]['active'] and r['portfolios'][0]['bank']==2
assert r['portfolios'][1]['bank'] is None and r['positions'][1]['account']==r['events'][0]['account']==2
print('APROVADO: carteira, posição fracionária e histórico de ativo inativo.')
db.executemany("INSERT INTO investment_assets(name,kind) VALUES(?,'Ação')",
               [('Ativo fictício '+str(i).zfill(4),) for i in range(1100)])
db.execute("INSERT INTO investment_events(account,asset,day,description) VALUES(1,1100,'2026-11-25','Histórico QA')")
r=snapshot(db)
assert len(r['assets'])==1000 and r['active_asset_count']==1100 and r['portfolio_count']==2
assert r['historical_asset_names'][1100]=='Ativo fictício 1098' and r['historical_asset_names'][1]=='Fundo QA'
print('APROVADO: total de ativos vigentes e nomes históricos além dos primeiros mil cadastros.')

with db:
    save(db,'asset-add',dict(name='AA Carteira Validada',asset_class='Fundo',
                           ticker='qaab11',cnpj='12.ABC.345/01DE-35',isin='US0378331005'))
asset=next(a for a in snapshot(db)['assets'] if a['name']=='AA Carteira Validada')
assert (asset['ticker'],asset['cnpj'],asset['isin'])==('QAAB11','12ABC34501DE35','US0378331005')
for field,value in [('cnpj','12.ABC.345/01DE-34'),('isin','US0378331004'),('ticker','QA AB')]:
    try:
        with db:
            save(db,'asset-edit',dict(asset=asset['id'],revision='1',name='Inválido',**{field:value}))
    except FinanceValidationError as error:
        assert error.field==field
    else:
        raise AssertionError(field)
with db:
    save(db,'asset-edit',dict(asset=asset['id'],revision='1',name='AA Carteira Renomeada',ticker=''))
asset=next(a for a in snapshot(db)['assets'] if a['name']=='AA Carteira Renomeada')
assert 'ticker' not in asset and asset['cnpj']=='12ABC34501DE35' and asset['isin']=='US0378331005'
print('APROVADO: identificadores opcionais, edição e preservação de campos omitidos.')

with db:
    db.execute('UPDATE investment_assets SET active=0')
    save(db,'asset-add',dict(name='ZZZ Ativo vigente após arquivo',asset_class='FII',ticker='ZZZA11'))
records=snapshot(db)
available=[item for item in records['assets'] if item['active']]
assert [(asset['name'],asset['ticker']) for asset in available]==[('ZZZ Ativo vigente após arquivo','ZZZA11')]
assert records['active_asset_count']==1 and len(records['assets'])==1000
assert records['historical_asset_names'][1100]=='Ativo fictício 1098'
print('APROVADO: ativos em uso e seus identificadores permanecem disponíveis mesmo com mais de mil arquivados.')
