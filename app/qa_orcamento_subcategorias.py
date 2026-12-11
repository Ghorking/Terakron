"""Budget regression against an isolated encrypted workspace."""
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory

from sqlcipher3 import dbapi2

from app import Accounts
from category_removal import CategoryRemoval
from connection_registry import ConnectionRegistry
import database_backend
from encrypted_store import EncryptedStore
from finance_validation import FinanceValidationError


with TemporaryDirectory() as folder:
    db_path = (Path(folder) / 'orcamento-qa.sqlite3').resolve()
    database_backend.configure(ConnectionRegistry(EncryptedStore(dbapi2),{db_path:token_bytes(32)}))
    app = Accounts(db_path)
    assert app.parse_amount('1.234,56') == 123456
    assert app.parse_amount('-1.234.567,89') == -123456789
    assert app.parse_amount('1.000') == 100
    for invalid in ('1.23,45','1,234.56','100.000.000,001'):
        try:
            app.parse_amount(invalid)
        except FinanceValidationError:
            pass
        else:
            raise AssertionError('Valor mal formatado aceito: '+invalid)
    root = app.create_category(dict(name='Alimentação QA',kind='expense'))
    first = app.create_category(dict(name='Restaurante QA',kind='expense',parent_id=root))
    second = app.create_category(dict(name='Supermercado QA',kind='expense',parent_id=root))
    sibling = app.create_category(dict(name='Destinação QA',kind='expense',parent_id=root))
    month = '2026-02'

    def save(category, amount, *, scope='month', period=month):
        app.budgets.save(dict(month=period,category_id=category,amount=amount,scope=scope))

    def report(period=month):
        result = app.budgets.report(period)
        row = next(row for row in result['rows'] if row['category_id'] == root)
        return row, result['summary']['expense']

    assert report()[0]['planned'] is None
    save(first,'100')
    save(second,'150',scope='forward')
    row,summary = report()
    assert row['configured_planned'] is None and row['children_planned'] == row['planned'] == 25000
    assert summary['planned'] == 25000
    assert {child['category_id']:child['planned'] for child in row['children']} == {
        first:10000, second:15000, sibling:None}
    save(root,'350')
    before,summary = report()
    assert before['configured_planned'] == before['planned'] == 35000
    assert before['children_planned'] == 25000 and summary['planned'] == 35000
    try:
        save(root,'249.99')
    except FinanceValidationError as error:
        assert error.field == 'amount' and 'R$ 250,00' in str(error)
    else:
        raise AssertionError('Meta abaixo da soma aceita.')
    assert report()[0] == before
    save(first,'210')
    assert report()[0]['planned'] == 36000
    assert report()[0]['configured_planned'] == 35000
    save(first,'100')
    assert report()[0]['planned'] == 35000

    assert report('2026-01')[0]['planned'] is None and report('2026-03')[0]['planned'] == 15000
    save(root,'150',scope='forward',period='2026-03')
    save(second,'200',period='2026-04')
    assert report('2026-03')[0]['planned'] == 15000
    assert report('2026-04')[0]['planned'] == 20000
    assert report('2026-05')[0]['planned'] == 15000

    with app.connect() as db:
        CategoryRemoval.install(db)
        db.commit()
        db.execute('BEGIN IMMEDIATE')
        quote,_ = CategoryRemoval.preview(db,first,sibling)
        CategoryRemoval.execute(db,dict(category_id=first,target_category_id=sibling,
                                        expected_signature=quote['signature']))
    row,_ = report()
    assert {child['category_id']:child['planned'] for child in row['children']} == {
        sibling:10000, second:15000}
    app.archive_category(dict(category_id=root,archived=True))
    try:
        save(second,'20')
    except FinanceValidationError as error:
        assert error.field == 'category_id'
    else:
        raise AssertionError('Meta gravada em subcategoria de categoria arquivada.')
    assert report()[0]['planned'] == 35000

    with app.connect() as db:
        db.executemany('INSERT INTO budget_defaults(month,category_id,cents) VALUES(?,?,?)',
                       [(f'{year}-{part:02d}',sibling,year*100+part) for year in range(1940,2020) for part in range(1,13)])
        ticks=[]
        db.set_progress_handler(lambda: (ticks.append(100),0)[1],100)
        try:
            historical=app.budgets._planned(db,'2019-11')
        finally:
            db.set_progress_handler(None,0)
        assert historical[sibling]==201911,historical
        assert sum(ticks)<1000,ticks
        print('APROVADO: entre 960 metas históricas, orçamento encontrou a vigência por índice em menos de 1.000 passos do SQLite.')

    vigencia=app.create_category(dict(name='Vigência QA',kind='expense'))
    child=app.create_category(dict(name='Meta futura QA',kind='expense',parent_id=vigencia))
    save(vigencia,'450',scope='forward',period='2026-11')
    save(child,'225',scope='forward',period='2026-05')
    save(child,'100',period='2026-05')
    save(vigencia,'300',period='2026-06')
    save(child,'400',scope='forward',period='2026-08')
    save(child,'900',scope='forward',period='2026-12')
    for amount,minimum,period in [('120','R$ 225,00','07/2026'),('300','R$ 400,00','08/2026')]:
        try:
            save(vigencia,amount,scope='forward',period='2026-05')
        except FinanceValidationError as error:
            assert error.field=='amount' and minimum in str(error) and period in str(error),error
        else:
            raise AssertionError('Meta com vigência abaixo de uma soma futura foi aceita.')
    with app.connect() as db:
        assert vigencia not in app.budgets._planned(db,'2026-05')
    save(vigencia,'400',scope='forward',period='2026-05')
    with app.connect() as db:
        assert {period:app.budgets._planned(db,period).get(vigencia) for period in
                ('2026-04','2026-05','2026-06','2026-07','2026-10','2026-11','2026-12')}=={
                    '2026-04':None,'2026-05':40000,'2026-06':30000,'2026-07':40000,
                    '2026-10':40000,'2026-11':45000,'2026-12':45000}
    print('APROVADO: meta com vigência respeita exceções mensais, padrões futuros e a próxima vigência da categoria.')

    seasonal_root = app.create_category(dict(name='Metas sazonais QA',kind='expense'))
    seasonal_child = app.create_category(dict(name='IPVA QA',kind='expense',parent_id=seasonal_root))
    seasonal_target = app.create_category(dict(name='Impostos QA',kind='expense',parent_id=seasonal_root))

    def schedule(category, year, amount, months, signature=None):
        if signature is None:
            signature = app.budgets.schedule(year,category)['signature']
        app.budgets.save(dict(month=year+'-01',category_id=category,amount=amount,scope='seasonal',
                              months=months,expected_schedule=signature))

    save(seasonal_child,'25',scope='forward',period='2027-01')
    save(seasonal_child,'130',period='2027-03')
    schedule(seasonal_child,'2027','100',[1,2,3])
    schedule(seasonal_child,'2028','300',[5,11])
    stale = app.budgets.schedule('2027',seasonal_child)['signature']
    schedule(seasonal_child,'2027','110',[2,3])
    try:
        schedule(seasonal_child,'2027','201',[1],stale)
    except FinanceValidationError as error:
        assert error.code=='203'
    else:
        raise AssertionError('Agenda de metas antiga sobrescreveu uma edição.')
    try:
        schedule(seasonal_root,'2027','110',[2,3])
    except FinanceValidationError as error:
        assert error.field=='amount' and '03/2027' in str(error)
    else:
        raise AssertionError('Meta sazonal ficou abaixo da meta de uma subcategoria.')
    assert app.budgets.schedule('2027',seasonal_root)['targets']=={}
    with app.connect() as db:
        assert [app.budgets._planned(db,period)[seasonal_child] for period in
                ('2027-01','2027-02','2027-03','2028-05','2028-06','2028-11')]==[
                    2500,11000,13000,30000,2500,30000]
        db.execute('BEGIN IMMEDIATE')
        quote,_ = CategoryRemoval.preview(db,seasonal_child,seasonal_target)
        CategoryRemoval.execute(db,dict(category_id=seasonal_child,target_category_id=seasonal_target,
                                        expected_signature=quote['signature']))
    assert app.budgets.schedule('2027',seasonal_target)['targets']=={2:11000,3:11000}
    assert app.budgets.schedule('2028',seasonal_target)['targets']=={5:30000,11:30000}
    print('APROVADO: metas sazonais coexistem com padrão e exceção, rejeitam revisão antiga e acompanham a categoria transferida.')

print('APROVADO: metas por subcategoria e vigência, subtotal, extra, mínimo, migração e histórico.')
