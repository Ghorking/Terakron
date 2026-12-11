"""Statement export and candidate selection regressions using fictitious records."""
import csv
import io
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory

from sqlcipher3 import dbapi2

from app import Accounts
from category_removal import CategoryRemoval
from conference_decisions import ConferenceDecisions
from connection_registry import ConnectionRegistry
import database_backend
from encrypted_store import EncryptedStore
from file_imports import ImportFiles
from finance_validation import FinanceValidationError
from reconciliation_candidates import ReconciliationCandidates
from spreadsheet_export import SpreadsheetExport
from base64 import b64encode
from openpyxl import load_workbook


rows = [
    dict(id=52,account='Banco QA',entry_id=7,description='Depósito',day='2026-06-04',expected_day='2026-06-02',
         cents=20000,state='Confirmado',is_transfer=False),
    dict(id=31,account='Banco QA',entry_id=8,description='Estudo',day='2026-06-05',cents=-5000,
         state='Confirmado · previsto',contact_id=11,payment_method_id=12,is_transfer=False),
]
rows.extend(
    dict(id=7,entry_id=None,account=account,description='Transferência seriada',day='2026-06-04',
         cents=sign*2000,state='Previsto',source_id=1,destination_id=2,is_transfer=True,
         payment_method_id=12,occurrence_number=3)
    for account,sign in [('Banco QA',-1),('Reserva QA',1)]
)
rows.append(dict(id=9,entry_id=7,account='Banco QA',description='Transferência de exemplo',
                 day='2026-06-04',cents=-800,state='Confirmado',transfer_id=10,
                 source_id=1,destination_id=2,is_transfer=True))
for xlsx in (False, True):
    result = SpreadsheetExport.statement(
        '2026-06',rows,{}, {1:'Banco QA',2:'Reserva QA'}, {11:'Pessoa QA'}, {12:'Pix'},spreadsheet=xlsx
    )
    if xlsx:
        book = load_workbook(io.BytesIO(result['content']), read_only=True)
        try:
            records = iter(book.active.values)
            header = next(records)
            cells = [dict(zip(header,row)) for row in records]
        finally:
            book.close()
        dates = (cells[0]['Data prevista'].date().isoformat(),cells[0]['Data efetiva'].date().isoformat())
        assert dates == ('2026-06-02','2026-06-04')
    else:
        cells = list(csv.DictReader(io.StringIO(result['content'].decode('utf-8-sig')),delimiter=';'))
        assert (cells[0]['Data prevista'],cells[0]['Data efetiva']) == ('02/06/2026','04/06/2026')
    assert len(cells)==4
    assert cells[1]['Contato']=='Pessoa QA' and cells[1]['Forma']=='Pix'
    assert cells[2]['Conta']=='Banco QA' and cells[2]['Conta transferência']=='Reserva QA'
    adapted = ImportFiles.read(result['filename'],b64encode(result['content']).decode())[1][1][1]
    assert adapted['estado']=='confirmado' and adapted['registro']=='planejado'

choice = dict(line=2,reference='m:7',signature='a'*64,window_days=3,checked=True,reconciled_day='2026-06-05')
operation = dict(kind='income',day='2026-06-04')
target = dict(reference='m:7',signature='a'*64,status='realized',day='2026-06-04',already_reconciled=True)
try:
    ConferenceDecisions.validate(choice,operation,target)
except ValueError as error:
    assert 'já está conciliado' in str(error)
else:
    raise AssertionError('Conferência existente aceitou substituição.')
assert ConferenceDecisions.validate(choice,operation,target | {'already_reconciled':False})['state']==3


with TemporaryDirectory() as scratch:
    path = (Path(scratch) / 'extrato-qa.sqlite3').resolve()
    database_backend.configure(ConnectionRegistry(EncryptedStore(dbapi2),{path:token_bytes(32)}))
    app = Accounts(path)
    app.create('Banco QA','1000','2025-01-01')
    comparison = dict(kind='income',day='2026-06-03',account_id=1,amount='3.55',description='Alvo exato')
    with app.recurrences.atomic():
        for i in range(52):
            app.add_movement(dict(comparison,description=f'Outro realizado {i}',day='2026-06-01'))
        top = app.add_movement(comparison)
        for index,day in enumerate(('2026-06-09',)*52+('2026-06-03',)):
            app.entry_lifecycle.save(dict(kind='income',account_id=1,description='Previsão QA',state=1,
                                          expected_day=day,amount='3.55',request_key=f'planejamento-qa-{index}'))
    matches = ReconciliationCandidates(app).suggest(comparison,31)
    assert matches['more'] and matches['candidates'][0]['reference'] == 'm:'+str(top)
    assert any(row['status']=='planned' and row['day']=='2026-06-03' for row in matches['candidates'])
    equal_day = dict(comparison,amount='11.23',description='Serviço de gás')
    with app.recurrences.atomic():
        for i in range(52):
            app.add_movement(dict(equal_day,description=f'Outra entrada {i}'))
        last_match = app.add_movement(equal_day)
    equal_day_matches = ReconciliationCandidates(app).suggest(dict(equal_day,description='SERVICO DE GAS'),0)
    assert equal_day_matches['more']
    assert equal_day_matches['candidates'][0]['reference']=='m:'+str(last_match)

    app.create('Reserva QA','0','2025-01-01')
    series_bank = app.recurrences.create(dict(account_id=1,description='Série mensal QA',kind='expense',
        amount='5',day='2026-06-02',recurrence=dict(frequency='week',interval=1,count=4,first_paid=False)))
    series_transfer = app.transfer_recurrences.create(dict(source_id=1,destination_id=2,
        description='Série transferência QA',amount='6',day='2026-06-02',
        recurrence=dict(frequency='week',interval=1,count=4,first_paid=False)))
    app.recurrences.confirm(dict(recurrence_id=series_bank,number=1,day='2026-07-02',amount='5'))
    app.transfer_recurrences.confirm(dict(recurrence_id=series_transfer,number=2,day='2026-07-10',amount='6'))
    assert [item['number'] for item in app.recurrences.scheduled('2026-06',pending_only=True)] == [2,3,4]
    assert [item['number'] for item in app.transfer_recurrences.scheduled('2026-06',pending_only=True)] == [1,3,4]
    from file_imports import Imports
    from movement_search import MovementSearch
    from unittest.mock import patch
    with patch.object(app.recurrences,'scheduled',wraps=app.recurrences.scheduled) as reader:
        upcoming=MovementSearch(app).report(dict(scope=['planned'],start=['2026-06-01'],end=['2026-06-30']))
        assert [row['number'] for row in upcoming['rows'] if row['description']=='Série mensal QA']==[4,3,2]
        items=[{'operation':{'planned':True,'day':'2026-06-09'},'errors':[]}]
        assert Imports(app).virtual_existing(items)
        assert len(reader.call_args_list)==2 and all(call.kwargs=={'pending_only':True} for call in reader.call_args_list)
    source = app.create_category(dict(name='Origem QA',kind='expense'))
    destination = app.create_category(dict(name='Destino QA',kind='expense'))
    app.create_category(dict(name='Café QA',kind='expense',parent_id=source))
    app.create_category(dict(name='CAFÉ QA',kind='expense',parent_id=destination))
    with app.connect() as db:
        CategoryRemoval.install(db)
        try:
            CategoryRemoval.preview(db,source,destination)
        except FinanceValidationError as error:
            assert 'nome equivalente' in str(error)
        else:
            raise AssertionError('Transferência aceita apesar da duplicata.')

print('APROVADO: comparação por proximidade, proteção da conciliação, datas, contatos, transferência, status e nomes na exportação/migração.')
