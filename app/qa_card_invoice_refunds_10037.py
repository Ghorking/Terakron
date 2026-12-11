from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from hashlib import sha256
from contextlib import closing
from datetime import datetime, timezone
from unittest.mock import patch
from encrypted_backups import EncryptedBackups
from sqlcipher3 import dbapi2
from encrypted_store import EncryptedStore
from connection_registry import ConnectionRegistry
import database_backend
from app import Accounts
from beta_writes import BoundAccounts
from cards import Cards
from card_purchases import CardPurchases
from card_invoice_refunds import CardInvoiceRefunds
from card_statement import CardStatement
from file_imports import Imports
from beta_imports import WorkspaceImports
from import_preview_store import ImportPreviewStore
from base64 import b64decode, b64encode
from card_purchase_export import CardPurchaseExport
from bulk_conference import apply_bulk_conference
from file_imports import ImportFiles
from finance_validation import FinanceValidationError

# Original namespace bytes from a historical export, independent of the new recognizer.
HISTORICAL_ID = bytes.fromhex('6d64773a').decode('ascii') + 'terakron-estorno:7:1'

with TemporaryDirectory() as directory:
    path=Path(directory).resolve()/'qa.sqlite3'
    restored = path.with_name('restored.sqlite3')
    backup = path.with_name('old-backup.sqlite3')
    key = token_bytes(32)
    store = EncryptedStore(dbapi2)
    database_backend.configure(ConnectionRegistry(store, {path: key, restored: key}))
    accounts=Accounts(path,enable_cards=True)
    accounts.create('Banco QA','1000','2025-01-01')
    card_id=Cards(accounts).create(dict(command_key='card-refunds-qa',name='Cartão QA',payment_account_id=1,
        limit='1000',initial_balance='0',initial_day='2025-01-01',closing_day=10,due_day=20,closing_policy='next'))['card_id']
    purchases=CardPurchases(accounts)
    debit=dict(command_key='debit-refunds-qa',card_id=card_id,description='Ajuste QA',purchased='2026-01-02',
               amount='49.28',installments=1,realize=True,category_id=None)
    purchase=purchases.create(dict(debit,expected_signature=purchases.preview(debit)['signature'],
        confirm_plan=True,confirm_realization=True))['purchase_id']
    with accounts.mutation() as db:
        bound=BoundAccounts(db,1,'qa-estorno',writable=True)
        service=CardInvoiceRefunds(bound)
        aid=db.execute('SELECT account_id FROM cards WHERE id=?',(card_id,)).fetchone()[0]
        fingerprint=Imports.fingerprint(dict(kind='expense',day='2026-01-02',description='Ajuste QA',amount='49.28',account_id=aid))
        db.execute("INSERT INTO import_batches(id,session_hash,source,filename,file_hash,result) VALUES('qa','qa','qa','qa.csv','qa','{}')")
        db.execute("INSERT INTO import_records VALUES('qa',2,'expense',?,'qa',NULL,?)",(purchase,fingerprint))
        quote=service.repair_preview(dict(purchase_id=purchase))
        assert (quote['previous_cents'],quote['projected_cents'])==(4928,-4928),quote
        result=service.repair(dict(purchase_id=purchase,command_key='repair-refunds-qa',expected_signature=quote['signature']))
        assert db.execute('SELECT cents FROM movements WHERE id=?',(result['movement_id'],)).fetchone()==(4928,)
        assert db.execute('SELECT e.deleted FROM lifecycle_entries e JOIN card_purchases p ON p.entry_id=e.id WHERE p.id=?',(purchase,)).fetchone()==(1,)
        credit=dict(card_id=card_id,day='2026-01-03',invoice_due='2026-01-20',amount='10.00',description='Crédito avulso QA')
        quote=service.preview(credit)
        confirmed=dict(credit,command_key='direct-refunds-qa',expected_signature=quote['signature'])
        first=service.save(confirmed)
        assert service.save(confirmed)==dict(first,replayed=True)
        report=CardStatement.build(db,card_id,'2026-01')
        assert report['summary']['remaining_cents']==-5928,report
        assert sum(row['cents'] for row in report['rows'])==5928,report
        ImportPreviewStore.install(db)
        importer=WorkspaceImports(db,1,'session-test-refunds',writable=True)
        content=b64encode(('Tipo;Status;Data prevista;Data efetiva;Venc. Fatura;Valor previsto;Valor efetivo;Descrição;Conta;ID Único\n'
            'Despesa;Realizado;04/01/2026 07:20;04/01/2026;20/01/26 12:45:00;5,00;5,00;Ajuste importado QA;Cartão QA;terakron-estorno:7:1\n').encode()).decode()
        file=dict(filename='estorno.csv',source='refundos-qa',content=content)
        preview=importer.preview(file,'session-test-refunds')
        item=preview['rows'][0]
        assert (item['errors'],item['kind'],item['cents'])==([], 'invoice_refund',500),item
        command=dict(preview_id=preview['preview_id'],lines=[2])
        result=importer.commit(command,'session-test-refunds')
        assert importer.commit(command,'session-test-refunds')==result
        assert item['invoice_due']=='2026-01-20'
        record=result['records'][0]
        assert record['record_type']=='card_invoice_credit' and record['invoice_due']==item['invoice_due']
        assert record['movement_id']==record['id'] and 'purchase_id' not in record
        assert CardStatement.build(db,card_id,'2026-01')['summary']['remaining_cents']==-6428
        assert 'ID externo' in importer.preview(file,'session-test-refunds')['rows'][0]['errors'][0]
        assert db.execute('SELECT external_id FROM import_records WHERE source=?',(file['source'],)).fetchone()==('externo:terakron-estorno:7:1',)
        db.execute('UPDATE import_records SET external_id=? WHERE source=?',(HISTORICAL_ID,file['source']))
        assert 'ID externo' in importer.preview(file,'session-test-refunds')['rows'][0]['errors'][0]
        from spreadsheet_import import SpreadsheetImport
        SpreadsheetImport.migrate_identifiers(db)
        SpreadsheetImport.migrate_identifiers(db)
        assert db.execute('SELECT external_id FROM import_records WHERE source=?',(file['source'],)).fetchone()==('externo:terakron-estorno:7:1',)
        assert 'ID externo' in importer.preview(file,'session-test-refunds')['rows'][0]['errors'][0]
        bound=BoundAccounts(db,1,'qa-conferencia',writable=True)
        ids=[]
        for idx in range(2):
            data=dict(debit,command_key=f'batch-purchase-{idx}',description=f'Compra QA {idx}')
            ids.append(CardPurchases(bound).create(dict(data,expected_signature=CardPurchases(bound).preview(data)['signature'],
                confirm_plan=True,confirm_realization=True))['purchase_id'])
        basket=[dict(id=identity,revision=CardPurchases(bound).get(identity)['entry']['revision']) for identity in ids]
        assert apply_bulk_conference(bound,db,dict(items=basket,reconciled=True,day='2026-01-10'),cards=True)['count']==2
        assert all(CardPurchases(bound).get(identity)['entry']['state']==3 for identity in ids)
        from card_invoices import CardInvoices
        service=CardInvoiceRefunds(bound)
        settled = next(row for row in CardInvoices.build(db,card_id)['invoices'] if row['due']=='2026-01-20')
        assert settled['remaining_cents']==3428 and settled['payment_status']=='unpaid',settled
        adjustment=dict(credit,day='2026-01-07',amount='34,28',description='Crédito que quita a fatura QA')
        settlement=service.preview(adjustment)
        service.save(dict(adjustment,command_key='settle-with-credit-qa',expected_signature=settlement['signature']))
        settled = next(row for row in CardInvoices.build(db,card_id)['invoices'] if row['due']=='2026-01-20')
        assert (settled['remaining_cents'],settled['paid_cents'],settled['payment_status'])==(0,0,'settled_by_credit'),settled
        for format in ('csv','xlsx'):
            document=CardPurchaseExport.document(db,card_id,format=format,layout='spreadsheet')
            _, exported=ImportFiles.read(document['filename'],b64encode(document['content']).decode())
            assert len(exported)==6 and all(row['conta']=='Cartão QA' for _,row in exported),exported
            assert sum(bool(row.get('_sheet_positive_expense')) for _,row in exported)==4,exported
            roundtrip=WorkspaceImports(db,1,'session-test-refunds',writable=True).preview(
                dict(filename=document['filename'],source='roundtrip-'+format,
                     content=b64encode(document['content']).decode()),'session-test-refunds')
            assert all(not item['errors'] for item in roundtrip['rows']),roundtrip
            assert all(item['duplicates'] for item in roundtrip['rows']),roundtrip
        assert db.execute('SELECT count(*) FROM movements WHERE account_id=1').fetchone()==(0,)
        from beta_runtime import BetaQueries
        planned_purchases=CardPurchases(BoundAccounts(db,1,'card-purchases',writable=True))
        planned=dict(debit,command_key='past-credit-settlement-qa',description='Previsão na fatura quitada por crédito QA',
                     amount='15.00',realize=False)
        planned_id=planned_purchases.create(dict(planned,
            confirm_plan=True,expected_signature=planned_purchases.preview(planned)['signature']))['purchase_id']
        report=CardStatement.build(db,card_id,'2026-01')
        assert any(row['purchase_id']==planned_id and row['state']=='Previsto' for row in report['rows']),report
        forecasts=BetaQueries._invoice_forecasts(db,'2026-01-01','2026-02-01',1)
        assert not forecasts,forecasts
        print('APROVADO: crédito quitou a fatura vencida e a previsão continua disponível no cartão.')
        # At 02:59 UTC it is still the 20th in São Paulo.
        with patch('account_dates.datetime') as clock:
            before=datetime(2026,1,21,2,59,tzinfo=timezone.utc)
            after=datetime(2026,1,21,3,0,tzinfo=timezone.utc)
            clock.now.side_effect=lambda tz:before.astimezone(tz)
            forecasts=BetaQueries._invoice_forecasts(db,'2026-01-01','2026-02-01',1)
            assert [(row['day'],row['cents']) for row in forecasts]==[('2026-01-20',-1500)],forecasts
            clock.now.side_effect=lambda tz:after.astimezone(tz)
            assert not BetaQueries._invoice_forecasts(db,'2026-01-01','2026-02-01',1)
        print('APROVADO: a projeção usa a virada do dia de São Paulo.')
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        rows=['data;tipo;conta;descricao;valor']+[
            f'15/01/2026;despesa;Cartão QA;Previsão de desempenho QA {part};{part},57' for part in range(1,27)]
        traced=[]
        db.set_trace_callback(lambda sql: traced.append(sql) if 'SELECT c.account_id,c.limit_cents,c.closing_day' in sql else None)
        try:
            measured=WorkspaceImports(db,1,'session-test-refunds',writable=True).preview(
                dict(filename='desempenho-qa.csv',source='desempenho-qa',content=b64encode('\n'.join(rows).encode()).decode()),
                'session-test-refunds')
        finally:
            db.set_trace_callback(None)
        assert len(measured['rows'])==26 and all(not row['errors'] for row in measured['rows']),measured
        assert len(traced)==1,traced
        print('APROVADO: prévia de 26 compras consultou uma vez o saldo e o calendário do cartão.')
        other_session=WorkspaceImports(db,1,'sessao-independente-qa',writable=True)
        previous=measured['preview_id']
        value=dict(filename='desempenho-qa.csv',source='desempenho-qa',content=b64encode('\n'.join(rows).encode()).decode(),
                   previous_preview=previous)
        with patch.object(ImportPreviewStore,'load',side_effect=AssertionError('Leitura desnecessária da prévia inteira.')):
            other_session.preview(value,'sessao-independente-qa')
        assert importer.store.load(previous) is not None
        with patch.object(ImportPreviewStore,'load',side_effect=AssertionError('Leitura desnecessária da prévia inteira.')):
            importer.preview(value,'session-test-refunds')
        assert importer.store.load(previous) is None
        print('APROVADO: substituir a prévia poupa a leitura do conteúdo e respeita a sessão proprietária.')
        db.execute('UPDATE import_records SET external_id=? WHERE source=?',
                   (HISTORICAL_ID, file['source']))
        before_count = db.execute('SELECT count(*) FROM movements').fetchone()
    copies = EncryptedBackups(store)
    copies.copy(path, key, backup, key)
    original_backup = sha256(backup.read_bytes()).digest()
    copies.copy(backup, key, restored, key)
    with closing(store.connect(restored,key,readonly=True)) as db:
        assert db.execute('SELECT external_id FROM import_records WHERE source=?',
                          (file['source'],)).fetchone()==(HISTORICAL_ID,)
    with closing(store.connect(restored,key)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        restored_importer = WorkspaceImports(db,1,'session-test-refunds',writable=True)
        assert 'ID externo' in restored_importer.preview(file,'session-test-refunds')['rows'][0]['errors'][0]
        different = dict(file, content=b64encode(b64decode(content).replace(
            b';5,00;5,00;',b';6,00;6,00;').replace('Cartão QA'.encode(),b'Banco QA').replace(b'terakron-estorno:7:1',b'novo-id-qa')).decode())
        available = restored_importer.preview(different,'session-test-refunds')
        assert not available['rows'][0]['errors'], available
        restored_importer.commit(dict(preview_id=available['preview_id'],lines=[2],allow_duplicates=True),'session-test-refunds')
        assert db.execute('SELECT external_id FROM import_records WHERE source=? AND external_id=?',
                          (file['source'],'externo:terakron-estorno:7:1')).fetchone()==('externo:terakron-estorno:7:1',)
        assert db.execute('SELECT count(*) FROM movements').fetchone()==(before_count[0]+1,)
        assert 'ID externo' in restored_importer.preview(file,'session-test-refunds')['rows'][0]['errors'][0]
        race_file = dict(file, content=b64encode(b64decode(different['content']).replace(b'novo-id-qa',b'concorrente-qa')).decode())
        race = restored_importer.preview(race_file,'session-test-refunds')
        assert not race['rows'][0]['errors'], race
        db.execute("UPDATE import_records SET external_id='externo:concorrente-qa' WHERE external_id='externo:novo-id-qa'")
        try:
            restored_importer.commit(dict(preview_id=race['preview_id'],lines=[2],allow_duplicates=True),'session-test-refunds')
        except FinanceValidationError as error:
            assert 'Linha 2' in str(error) and error.field=='external_id',error
        else:
            raise AssertionError('Esperava recusa pelo ID externo da linha 2')
        assert db.execute('SELECT count(*) FROM movements').fetchone()==(before_count[0]+1,)
    assert sha256(backup.read_bytes()).digest()==original_backup
print('APROVADO: correção -49,28 para +49,28, crédito avulso idempotente, fatura e banco preservados.')



