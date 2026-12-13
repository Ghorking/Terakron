"""Regression for planned and realized card payment on an isolated fixture."""
import argparse
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
import secrets
import sqlite3
import sys
from tempfile import TemporaryDirectory
import types


sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
parser = argparse.ArgumentParser()
parser.add_argument('--sqlite-fixture', action='store_true')
args = parser.parse_args()
if args.sqlite_fixture:
    module = types.ModuleType('sqlcipher3')
    module.dbapi2 = sqlite3
    sys.modules['sqlcipher3'] = module
    sys.modules['sqlcipher3.dbapi2'] = sqlite3

import database_backend
from app import Accounts
from beta_runtime import BetaQueries
from beta_imports import WorkspaceImports
from beta_writes import BetaWrites
from card_closing import CardClosing
from card_editing import CardEditing
from card_invoices import CardInvoices
from card_invoice_refunds import CardInvoiceRefunds
from card_purchase_edits import CardPurchaseEdits
from card_purchases import CardPurchases
from cards import Cards
from finance_validation import FinanceValidationError


def main():
    with TemporaryDirectory() as folder:
        path = Path(folder) / 'fixture.db'
        if args.sqlite_fixture:
            database_backend.configure(types.SimpleNamespace(connect=sqlite3.connect))
        else:
            from sqlcipher3 import dbapi2
            from connection_registry import ConnectionRegistry
            from encrypted_store import EncryptedStore
            database_backend.configure(ConnectionRegistry(
                EncryptedStore(dbapi2), {path.resolve(): secrets.token_bytes(32)}))
        accounts = Accounts(path, enable_cards=True)
        accounts.create('Banco padrão QA', '1000', '2026-01-01')
        accounts.create('Banco alternativo QA', '1000', '2026-01-01')
        with accounts.mutation() as db:
            BetaWrites.install(db)

        @contextmanager
        def bind(_token, _workspace, *, write=False):
            with (accounts.mutation() if write else accounts.connect()) as db:
                yield db, types.SimpleNamespace(user_id=1)

        commands = BetaWrites(types.SimpleNamespace(bound=bind))
        registration = dict(command_key='qa-card', name='Cartão QA', payment_account_id=1,
                            limit='1000', initial_balance='0', initial_day='2026-05-31',
                            closing_day=10, due_day=20, closing_policy='next')
        cards = Cards(accounts)
        assert cards.preview_registration(registration)['first_purchase_due'] == '2026-06-20'
        card = cards.create(registration)['card_id']
        purchase_service = CardPurchases(accounts)
        purchase = dict(command_key='qa-purchase', card_id=card, description='Compra QA',
                        purchased='2026-06-02', amount='300.00', installments=1, realize=True)
        preview = purchase_service.preview(purchase)
        purchase_id = purchase_service.create(dict(purchase, expected_signature=preview['signature'],
                                                  confirm_plan=True, confirm_limit=True,
                                                  confirm_realization=True))['purchase_id']
        entry = purchase_service.get(purchase_id)['entry']
        CardPurchaseEdits(accounts).conference(dict(purchase_id=purchase_id, expected_revision=entry['revision'],
            reconciled=True, day='2026-06-03', reason='Conferência QA'))
        reconciled = purchase_service.get(purchase_id)['entry']
        closing = CardClosing(accounts)
        due = '2026-06-20'
        future = max(date.today() + timedelta(days=8), date(2026,7,1))
        future_start, future_end = future.isoformat(), (future + timedelta(days=1)).isoformat()
        payload = dict(card_id=card, invoice_due=due, state='closed', reason='Conferida', payment_mode='planned',
                       payment=dict(source_id=2, day=future_start, amount='100.00'))
        first_plan = dict(payload, payment=dict(payload['payment'], source_id=1))
        first_quote = closing.preview(first_plan)
        closing.save(dict(first_plan, command_key='qa-first-plan', confirmed=True, expected_signature=first_quote['signature']))
        reopen = dict(card_id=card, invoice_due=due, state='open', reason='Troca do banco')
        closing.save(dict(reopen, command_key='qa-reopen-switch-bank', confirmed=True,
                          expected_signature=closing.preview(reopen)['signature']))
        quote = commands.execute('qa', 'qa', 'card-invoice-close-preview',
                                 dict(payload, request_key='qa-preview-close'))
        assert quote['payment']['remaining_after_cents'] == 20000
        command = dict(payload, request_key='qa-save-close', expected_signature=quote['signature'])
        closed = commands.execute('qa', 'qa', 'card-invoice-close', command)
        assert closed == commands.execute('qa', 'qa', 'card-invoice-close', command)
        archive_alternative = dict(request_key='qa-archive-alternate', account_id=2, active=False, expected_active=True)
        try:
            commands.execute('qa','qa','account-archive',archive_alternative)
        except FinanceValidationError as error:
            assert 'pagamento de fatura previsto' in str(error)
        else:
            raise AssertionError('Conta alternativa com pagamento previsto precisa permanecer ativa.')
        with accounts.connect() as db:
            invoice = CardInvoices.build(db,card)['invoices'][0]
            assert invoice['paid_cents'] == 0 and invoice['remaining_cents'] == 30000
            plan = invoice['payment_plan']
            assert db.execute('SELECT COUNT(*) FROM transfers').fetchone()[0] == 0
            assert db.execute('SELECT source_id,superseded,payment_id FROM card_payment_plans ORDER BY id').fetchall() == [
                (1,1,None),(2,0,None)]
            assert not BetaQueries._invoice_forecasts(db,future_start,future_end,1)
            print('APROVADO: troca da conta no fechamento preserva o plano anterior e gera uma previsão na nova conta.')
            june = BetaQueries._invoice_forecasts(db,'2026-06-01','2026-07-01',None)
            later = BetaQueries._invoice_forecasts(db,future_start,future_end,2)
            assert [(row['day'],row['cents'],row['account_id'],row['invoice_due']) for row in june+later] == [
                (due,-20000,1,due), (future_start,-10000,2,due)]
            assert not BetaQueries._invoice_forecasts(db,future_start,future_end,1)
        actual = dict(payload['payment'], card_id=card, invoice_due=due, plan_id=plan['id'], day='2026-06-24')
        quote = commands.execute('qa', 'qa', 'card-payment-preview',
                                 dict(actual, request_key='qa-preview-payment'))
        assert quote['projected_invoice_remaining_cents'] == 20000, quote
        command = dict(actual, request_key='qa-save-payment', expected_signature=quote['signature'])
        paid = commands.execute('qa', 'qa', 'card-payments', command)
        assert paid == commands.execute('qa', 'qa', 'card-payments', command)
        from csv import DictReader
        from io import StringIO
        queries = BetaQueries(types.SimpleNamespace(bound=bind), None)
        with accounts.mutation() as db:
            db.execute('SAVEPOINT payment_export')
            try:
                payment_entry, = db.execute('SELECT entry_id FROM card_payments').fetchone()
                db.execute("UPDATE lifecycle_entries SET state=3,reconciled_day='2026-06-24',revision=revision+1 WHERE id=?",
                           (payment_entry,))
                report = queries.statement('qa','qa','2026-06',2)
                [bank_row] = report['rows']
                assert bank_row['state']=='Conciliado' and bank_row['cents']==-10000
                assert 'card_payment_id' not in bank_row
                standard = queries.statement('qa','qa','2026-06',2,export=True,layout='spreadsheet')
                assert not list(DictReader(StringIO(standard['content'].decode('utf-8-sig')),delimiter=';'))
                detail = queries.statement('qa','qa','2026-06',2,export=True)
                [exported] = list(DictReader(StringIO(detail['content'].decode('utf-8-sig')),delimiter=';'))
                assert exported['situacao']=='Conciliado' and exported['valor']=='-100,00'
            finally:
                db.execute('ROLLBACK TO payment_export')
                db.execute('RELEASE payment_export')
        # 11/12/2026: pagamento de fatura pode ser conciliado no Extrato do banco e na fatura (status único).
        [bank_row] = queries.statement('qa','qa','2026-06',2)['rows']
        with accounts.connect() as db:
            payment_entry, revision = db.execute('SELECT e.id,e.revision FROM card_payments p JOIN lifecycle_entries e ON e.id=p.entry_id').fetchone()
        assert bank_row['bulk_entry_id']==payment_entry, bank_row
        done = commands.execute('qa','qa','ledger-bulk-conference',dict(request_key='qa-pay-conf',items=[dict(id=payment_entry,revision=revision)],reconciled=True,day='2026-06-24'))
        assert done['count']==1 and done['reconciled'] is True, done
        with accounts.connect() as db:
            state, revision = db.execute('SELECT state,revision FROM lifecycle_entries WHERE id=?',(payment_entry,)).fetchone()
        assert state==3
        undone = commands.execute('qa','qa','ledger-bulk-conference',dict(request_key='qa-pay-unconf',items=[dict(id=payment_entry,revision=revision)],reconciled=False,day=''))
        assert undone['count']==1
        with accounts.connect() as db:
            assert db.execute('SELECT state FROM lifecycle_entries WHERE id=?',(payment_entry,)).fetchone()[0]==2
        print('APROVADO: pagamento histórico conciliado aparece no relatório, mas fica fora do modelo de reimportação bancário.')
        assert not commands.execute('qa','qa','account-archive',archive_alternative)['active']
        print('APROVADO: conta alternativa protegida durante a previsão e liberada após o pagamento.')
        reopen = dict(card_id=card, invoice_due=due, state='open', reason='Revisar')
        closing.save(dict(reopen, command_key='qa-reopen', confirmed=True,
                          expected_signature=closing.preview(reopen)['signature']))
        with accounts.connect() as db:
            invoice = CardInvoices.build(db,card)['invoices'][0]
            assert (invoice['paid_cents'],invoice['remaining_cents'],invoice['closed']) == (10000,20000,False)
            assert 'payment_plan' not in invoice
            assert not BetaQueries._invoice_forecasts(db,future_start,future_end,None)
            assert db.execute('SELECT COUNT(*) FROM transfers').fetchone()[0] == 1
        from wealth_history import WealthHistory
        with accounts.connect() as db:
            monthly=WealthHistory.report(db,'2026-06',today=date(2026,7,1),
                                         start_month='2026-06',include_monthly=True)['rows'][0]
            assert (monthly['income'],monthly['expense'])==(0,30000),monthly
        assert purchase_service.get(purchase_id)['entry'] == reconciled
        with accounts.connect() as db:
            importer = WorkspaceImports(db,1,'qa',writable=False)
            account_id = CardInvoices.build(db,card)['account_id']
            row = dict(kind='expense',account_id=account_id,card_id=card,day='2026-06-02',
                       description='Descrição diferente',amount='300.00',first_invoice_due=due)
            matches = importer.matching_existing('qa',[dict(errors=[],operation=row,fingerprint=importer.fingerprint(row))])
            labels = importer.duplicate_matches(matches,row)
            assert any('Compra QA · 02/06/2026 · −R$ 300,00' in label for label in labels), labels
            other_month = dict(row,first_invoice_due='2026-07-20')
            matches = importer.matching_existing('qa',[dict(errors=[],operation=other_month,
                                                         fingerprint=importer.fingerprint(other_month))])
            assert not importer.duplicate_matches(matches,other_month), matches
        for amount, month in [('200.00','06'),('49.28','08')]:
            credit_due = f'2026-{month}-20'
            credit = dict(card_id=card, invoice_due=credit_due, day='2026-07-05' if month=='08' else f'2026-{month}-05',
                          amount=amount, description='Estorno QA')
            service = CardInvoiceRefunds(accounts)
            service.save(dict(credit, command_key=f'qa-credit-{month}', confirmed=True,
                              expected_signature=service.preview(credit)['signature']))
            no_payment = dict(card_id=card, invoice_due=credit_due, state='closed', reason='Conferida')
            quote = closing.preview(no_payment)
            assert quote['invoice']['remaining_cents'] == (0 if month=='06' else -4928)
            closing.save(dict(no_payment, command_key=f'qa-close-{month}', confirmed=True,
                              expected_signature=quote['signature']))
        with accounts.connect() as db:
            assert db.execute('SELECT COUNT(*) FROM transfers').fetchone()[0] == 1
            assert db.execute('SELECT version FROM card_schema').fetchone()[0] == Cards.SCHEMA_VERSION
            summary = WealthHistory.report(db,'2026-08',today=date(2026,9,1),
                                           start_month='2026-07',include_monthly=True)['rows']
            assert [(row['income'],row['expense']) for row in summary] == [(0,0),(0,-4928)]
        report = accounts.budgets.report('2026-08')
        assert report['summary']['income']['actual']==0 and report['summary']['expense']['actual']==-4928
        assert report['unclassified']==[dict(kind='expense',actual=-4928)]
        [detail] = accounts.budgets.details('2026-08','none',kind='expense')['rows']
        assert (detail['cents'],detail['day'],detail['source'])==(-4928,'2026-08-20','card_credit')
        print('APROVADO: estorno avulso reduz despesa na competência da fatura e não aumenta receitas.')

        movement = accounts.add_movement(dict(account_id=1, kind='expense', day='2026-05-20',
                                     amount='80.00', description='Compra bancária QA'))
        adopted = accounts.entry_lifecycle.adopt(movement_id=movement)
        commands.execute('qa','qa','ledger-bulk-conference',dict(request_key='qa-reconcile-original',
            items=[dict(id=adopted['id'],revision=adopted['revision'])],reconciled=True,day='2026-05-20'))
        original = f'm:{movement}'
        quote = commands.execute('qa','qa','ledger-reversal-preview',
            dict(request_key='qa-ledger-quote',reference=original))
        refund = dict(request_key='qa-ledger-save',reference=original,amount='30.00',
                      day='2026-05-21',description='Estorno QA',reason='Devolução',signature=quote['signature'])
        entry = commands.execute('qa','qa','ledger-reversal',refund)
        assert entry == commands.execute('qa','qa','ledger-reversal',refund)
        queries = BetaQueries(types.SimpleNamespace(bound=bind), None)
        statement = queries.statement('qa','qa','2026-05',1)
        assert statement['summary']['final'] == 95000
        assert next(r for r in statement['rows'] if r['id']==entry['movement_id'])['reversal_id']==entry['id']
        locked = next(row for row in statement['rows'] if row['id']==movement)
        assert locked['entry_id'] is None
        # P_ESTORNO_EDICAO_01: editar troca a contrapartida numa transação e preserva o vínculo.
        edit = dict(request_key='qa-ledger-edit',reversal_id=entry['id'],amount='40.00',day='2026-05-22',description='Estorno QA editado',reason='')
        edited = commands.execute('qa','qa','ledger-reversal-edit',edit)
        assert edited == commands.execute('qa','qa','ledger-reversal-edit',edit)
        assert edited['id']!=entry['id'] and edited['cents']==4000 and edited['day']=='2026-05-22' and edited['reason']=='Devolução'
        assert queries.statement('qa','qa','2026-05',1)['summary']['final'] == 96000
        try:
            commands.execute('qa','qa','ledger-reversal-edit',dict(edit,request_key='qa-ledger-edit-old'))
        except Exception as error:
            assert 'cancelado' in str(error)
        else:
            raise AssertionError('editou estorno já substituído')
        try:
            commands.execute('qa','qa','ledger-reversal-edit',dict(edit,request_key='qa-ledger-edit-big',reversal_id=edited['id'],amount='81.00'))
        except Exception:
            pass
        else:
            raise AssertionError('estorno acima do original')
        assert queries.statement('qa','qa','2026-05',1)['summary']['final'] == 96000
        entry = edited
        print('APROVADO: edição de estorno troca a contrapartida de forma atômica e mantém o limite do original.')
        commands.execute('qa','qa','ledger-reversal-cancel',dict(request_key='qa-ledger-cancel',
            reversal_id=entry['id'],reason='Cadastro incorreto'))
        statement = queries.statement('qa','qa','2026-05',1)
        assert statement['summary']['final'] == 92000
        assert next(r for r in statement['rows'] if r['id']==movement)['reversal_reference']==original
        assert queries.statement('qa','qa','2026-07',1)['summary']['previous']==92000
        assert not queries.statement('qa','qa','2026-01',1)['previous_covered']
        released = next(row for row in statement['rows'] if row['id']==movement)
        assert released['entry_id'] == adopted['id'] and released['state']=='Conciliado', released
        cancel_original = dict(items=[dict(entry_id=released['entry_id'],revision=released['revision'])],
            target='canceled', reason='Teste de cancelamento', confirm_reconciled=True, day='')
        checked = commands.execute('qa','qa','ledger-bulk-state-preview',dict(cancel_original,request_key='qa-original-preview'))
        assert checked['can_commit'], checked
        commands.execute('qa','qa','ledger-bulk-state',dict(cancel_original,request_key='qa-original-cancel',
            expected_signature=checked['signature']))
        assert queries.statement('qa','qa','2026-05',1)['summary']['final'] == 100000
        with accounts.connect() as db:
            assert db.execute('SELECT COUNT(*) FROM reversals WHERE original_reference=?',(original,)).fetchone()[0] == 2
        removed = next(row for row in queries.deleted('qa','qa')['rows'] if row['id']==adopted['id'])
        commands.execute('qa','qa','delete-entry',dict(request_key='qa-original-restore',entry_id=removed['id'],
            expected_revision=removed['revision'],deleted=False))
        assert queries.statement('qa','qa','2026-05',1)['summary']['final'] == 92000
        print('APROVADO: após cancelar o último estorno, o original conciliado mantém a identidade e aceita exclusão em lote.')
        accounts.recurrences.create(dict(kind='expense',account_id=1,amount='5.00',description='Série QA',
            day='2026-07-08',recurrence=dict(frequency='month',interval=1,count=3,first_paid=False)))
        statement = queries.statement('qa','qa','2026-07',1,include_planned=True)
        occurrences = [r for r in statement['rows'] if r['description']=='Série QA']
        assert len(occurrences)==1 and occurrences[0]['state']=='Previsto'
        assert statement['summary']['previous']==92000 and statement['summary']['final']==92000
        category = accounts.create_category(dict(name='Meta QA',kind='expense'))
        budget = dict(category_id=category,month='2026-06',amount='500.00',scope='forward',
                      request_key='qa-budget-default')
        commands.execute('qa','qa','budget',budget)
        commands.execute('qa','qa','budget',dict(budget,month='2026-07',amount='650.00',scope='month',
            request_key='qa-budget-exception'))
        commands.execute('qa','qa','budget',dict(budget,month='2026-09',amount='550.00',
            request_key='qa-budget-september'))
        for month, target in [('2026-05',None),('2026-06',50000),('2026-07',65000),
                              ('2026-08',50000),('2026-09',55000)]:
            result = next(r for r in accounts.budgets.report(month)['rows'] if r['category_id']==category)
            assert result['planned']==target, (month,result)
        group = accounts.create_category(dict(name='Grupo para arquivar QA',kind='expense'))
        child = accounts.create_category(dict(name='Filha para manter QA',kind='expense',parent_id=group))
        accounts.add_movement(dict(account_id=1,kind='expense',day='2026-06-15',amount='1.25',
                                   description='Histórico da categoria QA',category_id=child))
        commands.execute('qa','qa','category-archive',dict(request_key='qa-archive-budget-category',category_id=group,archived=True))
        assert not any(row['category_id']==group for row in accounts.budgets.report('2026-09')['rows'])
        historic = next(row for row in accounts.budgets.report('2026-06')['rows'] if row['category_id']==group)
        assert historic['actual']==125 and historic['children'][0]['archived']
        commands.execute('qa','qa','category-archive',dict(request_key='qa-restore-budget-category',category_id=group,archived=False))
        restored_group = next(row for row in accounts.budgets.report('2026-09')['rows'] if row['category_id']==group)
        assert restored_group['children'][0]['category_id']==child and not restored_group['children'][0]['archived']
        print('APROVADO: arquivar grupo não gera meta ausente em mês vazio e mantém o histórico da subcategoria.')
        card_account = CardInvoices(accounts).report(card)['account_id']
        def change_active(identity, active, key):
            return commands.execute('qa','qa','account-archive',dict(request_key=key,
                account_id=identity,active=active,expected_active=not active))
        change_active(card_account,False,'qa-archive-card')
        change_active(1,False,'qa-archive-default-bank')
        try:
            change_active(card_account,True,'qa-reactivate-card')
        except FinanceValidationError as error:
            assert 'conta de pagamento' in str(error)
        else:
            raise AssertionError('Reativação exige conta de pagamento ativa.')
        assert not CardInvoices(accounts).report(card)['active']
        change_active(1,True,'qa-reactivate-default-bank')
        assert change_active(card_account,True,'qa-reactivate-card')['active']
        assert CardInvoices(accounts).report(card)['active']
        assert purchase_service.get(purchase_id)['entry'] == reconciled
        print('APROVADO: reativação do cartão preserva o histórico e exige conta de pagamento ativa.')
        change_active(2,True,'qa-reactivate-alternate-bank')
        with accounts.mutation() as db:
            db.execute('INSERT INTO card_payment_plans(card_id,invoice_due,source_id,day,cents) VALUES (?,?,?,?,?)',
                       (card,due,2,'2026-02-01',2500))
            row = db.execute('SELECT name,cents,initial_day,account_type FROM accounts WHERE id=2').fetchone()
        edit_account = dict(request_key='qa-edit-bank-opening',account_id=2,name=row[0],amount='1000',
                            account_type=row[3],initial_day='2026-03-01',expected_account=commands.account_stamp(2,*row))
        try:
            commands.execute('qa','qa','account-edit',edit_account)
        except FinanceValidationError as error:
            assert error.field=='initial_day' and '01/02/2026' in str(error)
        else:
            raise AssertionError('Saldo inicial não pode ficar depois de pagamento previsto.')
        with accounts.connect() as db:
            assert db.execute('SELECT initial_day FROM accounts WHERE id=2').fetchone()[0]==row[2]
        assert commands.execute('qa','qa','account-edit',dict(edit_account,initial_day='2026-02-01'))=={'id':2}
        print('APROVADO: data inicial respeita pagamento de fatura já previsto na conta.')
        accounts.create('Árvore QA','25','2026-01-01')
        with accounts.mutation() as db:
            legacy = db.execute("INSERT INTO accounts(name,cents) VALUES ('Banco sem data QA',0)").lastrowid
            row = db.execute('SELECT name,cents,initial_day,account_type FROM accounts WHERE id=2').fetchone()
        card_edit = dict(card_id=card,name='Cartão QA',payment_account_id=legacy,limit='1000',
                         closing_day=10,due_day=20,closing_policy='next')
        try:
            CardEditing(accounts).preview(card_edit)
        except FinanceValidationError as error:
            assert error.field=='payment_account_id'
        else:
            raise AssertionError('Conta antiga sem abertura definida não pode receber o cartão.')
        active_edit = dict(card_edit,payment_account_id=2)
        quote = CardEditing(accounts).preview(active_edit)
        CardEditing(accounts).save(dict(active_edit,expected_signature=quote['signature']))
        assert CardInvoices(accounts).report(card)['payment_account_id']==2
        print('APROVADO: troca da conta pagadora exige abertura definida e mantém troca válida.')
        duplicate = 'a\u0301RVORE QA'
        for operation in (
            lambda: accounts.create(duplicate,'0','2026-01-01'),
            lambda: accounts.edit_account(dict(account_id=2,name=duplicate,amount='1000',initial_day=row[2],account_type=row[3])),
            lambda: cards.preview_registration(dict(registration,name=duplicate)),
            lambda: cards.create(dict(registration,name=duplicate,command_key='qa-new-duplicate-card')),
            lambda: CardEditing(accounts).preview(dict(active_edit,name=duplicate)),
        ):
            try:
                operation()
            except FinanceValidationError as error:
                assert error.field=='name',error
            else:
                raise AssertionError('Nome equivalente no cadastro compartilhado deveria ser recusado.')
        assert CardInvoices(accounts).report(card)['name']=='Cartão QA'
        assert next(account for account in accounts.list() if account['id']==2)['name']==row[0]
        print('APROVADO: criação e edição de conta e cartão recusam nomes Unicode equivalentes.')
        from unittest.mock import patch
        from card_deletes import CardPurchaseDeletes
        generated = dict(purchase,command_key='qa-second-delete',description='Segunda compra para o lote QA')
        second = purchase_service.create(dict(generated,expected_signature=purchase_service.preview(generated)['signature'],
                                              confirm_plan=True,confirm_realization=True))['purchase_id']
        identities = [purchase_id,second]
        before_entries = [purchase_service.get(identity)['entry'] for identity in identities]
        before_report = CardInvoices(accounts).report(card)
        batch = dict(card_id=card,request_key='qa-delete-preview',items=[
            dict(id=identity,revision=entry['revision']) for identity,entry in zip(identities,before_entries)])
        quote = commands.execute('qa','qa','card-bulk-delete-preview',batch)
        confirmed = dict(batch,request_key='qa-delete-confirmed',expected_signature=quote['signature'])
        original_remove = CardPurchaseDeletes._remove

        def fail_second(service, db, current, reason, key):
            if current['purchase_id']==second:
                assert db.execute('SELECT deleted FROM lifecycle_entries WHERE id=?',
                                  (before_entries[0]['id'],)).fetchone()==(1,)
                raise FinanceValidationError('Falha fictícia depois da primeira compra.')
            return original_remove(service,db,current,reason,key)

        with patch.object(CardPurchaseDeletes,'_remove',fail_second):
            try:
                commands.execute('qa','qa','card-bulk-delete',confirmed)
            except FinanceValidationError as error:
                assert 'Falha fictícia' in str(error)
            else:
                raise AssertionError('A segunda exclusão deveria falhar.')
        assert [purchase_service.get(identity)['entry'] for identity in identities]==before_entries
        assert CardInvoices(accounts).report(card)==before_report
        result = commands.execute('qa','qa','card-bulk-delete',confirmed)
        assert result=={'count':2}
        assert commands.execute('qa','qa','card-bulk-delete',confirmed)==result
        with accounts.connect() as db:
            assert all(db.execute('SELECT deleted FROM lifecycle_entries WHERE id=?',
                                 (entry['id'],)).fetchone()==(1,) for entry in before_entries)
        assert sum(row['paid_cents'] for row in CardInvoices(accounts).report(card)['invoices'])==sum(
            row['paid_cents'] for row in before_report['invoices'])
        print('APROVADO: exclusão em lote desfaz a primeira alteração quando a segunda falha e confirma o mesmo recibo sem novo efeito.')
        extra=cards.create(dict(registration,command_key='partial-reclose-card',name='Cartão fechamento parcial QA'))['card_id']
        details=dict(purchase,card_id=extra,command_key='partial-reclose-purchase')
        purchase_service.create(dict(details,expected_signature=purchase_service.preview(details)['signature'],
                                     confirm_plan=True,confirm_limit=True,confirm_realization=True))
        def close_action(key, state, mode='none', payment=None):
            data=dict(card_id=extra,invoice_due=due,state=state,reason='Conferência QA',payment_mode=mode)
            if payment is not None:
                data['payment']=payment
            review=closing.preview(data)
            closing.save(dict(data,command_key=key,confirmed=True,expected_signature=review['signature']))
        close_action('partial-plan','closed','planned',dict(source_id=1,day=future_start,amount='300.00'))
        close_action('partial-reopen','open')
        close_action('partial-reclose','closed','realized',dict(source_id=1,day='2026-06-24',amount='125.00'))
        with accounts.connect() as db:
            invoice=CardInvoices.for_month(db,extra,'2026-06')['invoices'][0]
            assert (invoice['paid_cents'],invoice['remaining_cents'])==(12500,17500),invoice
            assert invoice['payment_plan']['day']==future_start
            debits=[row for row in BetaQueries._invoice_forecasts(db,future_start,future_end,1) if row['card_id']==extra]
            assert [(row['cents'],row['day']) for row in debits]==[(-17500,future_start)],debits
        close_action('full-reopen','open')
        close_action('full-reclose','closed','realized',dict(source_id=1,day='2026-06-25',amount='175.00'))
        with accounts.connect() as db:
            invoice=CardInvoices.for_month(db,extra,'2026-06')['invoices'][0]
            assert invoice['remaining_cents']==0 and 'payment_plan' not in invoice,invoice
        independent=cards.create(dict(registration,command_key='independent-qa',name='Cartão pagamento avulso QA'))['card_id']
        details=dict(purchase,card_id=independent,command_key='independent-purchase')
        purchase_service.create(dict(details,expected_signature=purchase_service.preview(details)['signature'],
                                     confirm_plan=True,confirm_limit=True,confirm_realization=True))
        planned=dict(payload,card_id=independent,payment=dict(source_id=1,day=future_start,amount='300.00'))
        closing.save(dict(planned,command_key='independent-plan',confirmed=True,
                          expected_signature=closing.preview(planned)['signature']))
        from card_payments import CardPayments
        payments=CardPayments(accounts)
        unrelated=dict(card_id=independent,source_id=1,invoice_due=due,day='2026-06-27',amount='300.00')
        saved=payments.pay(dict(unrelated,command_key='independent-paid',confirmed=True,
                                expected_signature=payments.preview(unrelated)['signature']))
        invoice=CardInvoices(accounts).report(independent)['invoices'][0]
        assert invoice['remaining_cents']==0 and 'payment_plan' not in invoice,invoice
        cancel=payments.preview_cancel(saved['payment_id'])
        payments.cancel(dict(payment_id=saved['payment_id'],reason='Cancelamento QA',confirmed=True,
                             expected_signature=cancel['signature']))
        invoice=CardInvoices(accounts).report(independent)['invoices'][0]
        assert invoice['remaining_cents']==30000 and invoice['payment_plan']['day']==future_start,invoice
        print('APROVADO: quitação avulsa baixa a previsão e cancelar a quitação recupera a previsão original.')
    print('Aprovado: reabertura e pagamento parcial preservam a previsão do saldo, quitada no pagamento integral.')


if __name__ == '__main__':
    main()
