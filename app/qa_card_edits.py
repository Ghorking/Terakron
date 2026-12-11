from pathlib import Path
from tempfile import TemporaryDirectory
import json,secrets
import database_backend
from sqlcipher3 import dbapi2
from encrypted_store import EncryptedStore
from connection_registry import ConnectionRegistry
from app import Accounts
from cards import Cards
from card_purchases import CardPurchases
from card_purchase_edits import CardPurchaseEdits
from card_invoices import CardInvoices
from card_schedule import CardSchedule
from finance_validation import FinanceValidationError

with TemporaryDirectory() as folder:
 database_backend.configure(ConnectionRegistry(EncryptedStore(dbapi2),{(Path(folder)/'qa.sqlite3').resolve():secrets.token_bytes(32)}))
 a=Accounts(Path(folder)/'qa.sqlite3',enable_cards=True);a.create('Banco QA','1000','2026-01-01')
 c=Cards(a).create(dict(command_key='card-qa',name='Cartão QA',payment_account_id=1,limit='1000',initial_balance='0',initial_day='2026-01-01',closing_day=10,due_day=20,closing_policy='next'))['card_id']
 category=a.create_category(dict(name='Categoria histórica QA',kind='expense'))
 p=CardPurchases(a);payload=dict(command_key='purchase-qa',card_id=c,description='Original QA',purchased='2026-02-01',amount='90',installments=3,realize=False,category_id=category)
 quote=p.preview(payload);pid=p.create(dict(payload,expected_signature=quote['signature'],confirm_plan=True))['purchase_id']
 editor=CardPurchaseEdits(a)
 def edit(key,**changes):
  current=p.get(pid);e=current['entry'];data=dict(command_key=key,purchase_id=pid,expected_revision=e['revision'],description=e['description'],amount=f"{e['cents']/100:.2f}",day=e['realized_day'] or e['expected_day'],state='confirmed' if e['realized'] else 'planned',installments=current['installments'],category_id=e['category_id']);data.update(changes)
  q=editor.preview(data);data.update(expected_signature=q['signature'],confirmed=True);result=editor.save(data);assert editor.save(data)['replayed'];return data,q,result
 a.archive_category(dict(category_id=category,archived=True))
 try:p.preview(dict(payload,command_key='new-archived-category-qa'))
 except FinanceValidationError as error:assert error.field=='category_id'
 else:raise AssertionError('Criação nova não pode usar categoria arquivada.')
 edit('edit-plan',description='Prevista editada QA',amount='100',installments=2,day='2026-03-01')
 now=p.get(pid);assert now['entry']['cents']==10000 and now['installments']==2 and len(now['allocations'])==2 and not now['entry']['realized']
 assert now['entry']['category_id']==category
 print('APROVADO: edição da compra prevista preserva a categoria histórica arquivada.')
 edit('confirm-edit',state='confirmed',day='2026-03-02');assert CardInvoices(a).report(c)['balance_cents']==-10000
 edit('edit-confirmed',amount='120',description='Confirmada editada QA',day='2026-04-01');assert CardInvoices(a).report(c)['balance_cents']==-12000
 assert p.get(pid)['entry']['category_id']==category
 print('APROVADO: edição da compra confirmada preserva a categoria histórica arquivada.')
 edit('back-plan',state='planned',day='2026-05-01');assert CardInvoices(a).report(c)['balance_cents']==0 and not p.get(pid)['entry']['realized']
 edit('confirm-again',state='confirmed',day='2026-05-01');assert CardInvoices(a).report(c)['balance_cents']==-12000
 with a.connect() as db:
  assert db.execute('SELECT count(*) FROM card_installments WHERE purchase_id=?',(pid,)).fetchone()[0]==3
  assert db.execute('SELECT count(*) FROM card_edit_versions WHERE purchase_id=?',(pid,)).fetchone()[0]==5
  assert db.execute('SELECT count(*) FROM movements WHERE account_id=(SELECT account_id FROM cards WHERE id=?) AND deleted=0',(c,)).fetchone()[0]==1
  assert not db.execute('PRAGMA foreign_key_check').fetchall()

 from card_members import CardMembers
 from card_statement import CardStatement
 from card_closing import CardClosing
 from card_payments import CardPayments
 from card_refunds import CardRefunds
 from card_realizations import CardRealizations
 from unittest.mock import patch
 with a.connect() as db:main=CardMembers.list(db,c)[0]['id']
 members=CardMembers(a)
 dependent_data=dict(card_id=c,member_id=None,expected_revision=0,name='Ágata QA',kind='dependent',holder_id=None,active=True)
 dependent=members.save(dependent_data)['member_id']
 another=members.save(dict(dependent_data,name='Outro dependente QA'))['member_id']
 virtual_data=dict(dependent_data,name='Virtual QA',kind='virtual',holder_id=dependent)
 virtual=members.save(virtual_data)['member_id']
 for label, conflicting in (
     ('criação de dependente', dict(dependent_data,name='a\u0301GATA QA')),
     ('edição de dependente', dict(dependent_data,name='a\u0301GATA QA',member_id=another,expected_revision=1)),
     ('criação de virtual', dict(virtual_data,name='a\u0301GATA QA')),
     ('edição de virtual', dict(virtual_data,name='a\u0301GATA QA',member_id=virtual,expected_revision=1)),
 ):
  try:members.save(conflicting)
  except FinanceValidationError as error:assert error.field=='name',error
  else:raise AssertionError(f'Duplicidade na {label} deveria ser recusada.')
  print(f'APROVADO: {label} recusa o nome equivalente de outro portador do cartão.')
 with a.connect() as db:
  names={row['id']:row['name'] for row in CardMembers.list(db,c)}
  assert names[dependent]=='Ágata QA' and names[another]=='Outro dependente QA' and names[virtual]=='Virtual QA'
 edit('assign-dependent',member_id=dependent)
 assert p.get(pid)['member_id']==dependent
 with a.connect() as db:
  report=CardStatement.build(db,c,'2026-05');assert report['rows'][0]['member_id']==dependent and report['member_totals'][0]['cents']==-6000
 closing=CardClosing(a);due=p.get(pid)['allocations'][0]['due']
 def close(key,state):
  data=dict(card_id=c,invoice_due=due,state=state,reason='Conferência QA',command_key=key)
  quote=closing.preview(data);data.update(expected_signature=quote['signature'],confirmed=True);result=closing.save(data);assert closing.save(data)['replayed'];return result
 oldbalance=CardInvoices(a).report(c)['balance_cents'];close('close-qa','closed');assert CardInvoices(a).report(c)['balance_cents']==oldbalance
 assert next(r for r in CardInvoices(a).report(c)['invoices'] if r['due']==due)['closed']
 edit('after-close-edit',amount='140')
 assert next(r for r in CardInvoices(a).report(c)['invoices'] if r['due']==due)['requires_review']
 close('reopen-qa','open');assert not next(r for r in CardInvoices(a).report(c)['invoices'] if r['due']==due)['closed']
 payments=CardPayments(a);pay=dict(command_key='pay-qa',card_id=c,source_id=1,invoice_due=due,day='2026-05-05',amount='20')
 payq=payments.preview(pay);payments.pay(dict(pay,expected_signature=payq['signature'],confirmed=True))
 edit('edit-paid-qa',amount='180')
 invoice=next(r for r in CardInvoices(a).report(c)['invoices'] if r['due']==due)
 assert invoice['paid_cents']==2000 and invoice['remaining_cents']==7000
 edit('back-paid-plan',state='planned');assert CardInvoices(a).report(c)['balance_cents']==2000
 current=p.get(pid);realizer=CardRealizations(a);rd=dict(command_key='realize-revised',purchase_id=pid,expected_revision=current['entry']['revision'],realized_day='2026-05-01')
 rq=realizer.preview(rd);realizer.realize(dict(rd,expected_signature=rq['signature'],confirm_realization=True,confirm_calendar_change=True));assert realizer.result('realize-revised')['id']==pid
 assert realizer.realize(dict(rd,expected_signature=rq['signature'],confirm_realization=True,confirm_calendar_change=True))['replayed']
 current=p.get(pid);bad=dict(purchase_id=pid,expected_revision=current['entry']['revision'],description='Falha simulada QA',amount='180',day='2026-05-01',state='confirmed',installments=2,category_id=None,command_key='rollback-qa')
 bad.update(expected_signature=editor.preview(bad)['signature'],confirmed=True)
 previous=p.get(pid);original=CardInvoices.build;calls=[0]
 def fault(*args,**kwargs):
  calls[0]+=1
  if calls[0]==2:raise RuntimeError('Falha fictícia depois da gravação')
  return original(*args,**kwargs)
 with patch('card_purchase_edits.CardInvoices.build',side_effect=fault):
  try:editor.save(bad)
  except RuntimeError:pass
  else:raise AssertionError('Falha injetada não ocorreu')
 assert p.get(pid)==previous
 with a.connect() as db:assert not db.execute("SELECT 1 FROM card_edit_commands WHERE command_key='rollback-qa'").fetchone()
 refunds=CardRefunds(a);refund=dict(purchase_id=pid,mode='credit_invoice',invoice_due=due,day='2026-05-06',amount='1',reason='Crédito QA',command_key='credit-qa')
 refundq=refunds.preview(refund);refunds.save(dict(refund,expected_signature=refundq['signature'],confirmed=True))
 before=p.get(pid)
 try:edit('invalid-credited-change',amount='200')
 except ValueError as failure:assert 'créditos vinculados' in str(failure)
 else:raise AssertionError('Vínculos ignorados')
 assert p.get(pid)==before
 edit('credited-description',description='Descrição corrigida com crédito QA')
 with a.connect() as db:
  assert db.execute('SELECT cents+COALESCE((SELECT sum(cents) FROM movements WHERE account_id=accounts.id AND deleted=0),0) FROM accounts WHERE id=1').fetchone()[0]==98000
  assert not db.execute('PRAGMA foreign_key_check').fetchall()
 print('APROVADO: edição prevista/confirmada, portadores/fatura única, fechamento/reabertura, pagamento preservado, retorno à previsão, reenvio, rollback e créditos protegidos.')

 # Cadastro a partir de parcela intermediária não recria dívida histórica.
 part=dict(command_key='initial-qa',card_id=c,description='Parcela inicial QA',purchased='2026-06-01',amount='100.00',installments=3,first_installment=2,realize=False,category_id=None)
 quote=p.preview(part);assert [r['cents'] for r in quote['allocations']]==[3333,3333]
 initial=p.create(dict(part,expected_signature=quote['signature'],confirm_plan=True))['purchase_id']
 current=p.get(initial);assert current['installments']==3 and current['remaining_installments']==2 and current['entry']['cents']==6666
 assert [r['display_number'] for r in current['allocations']]==[2,3]
 realize=dict(command_key='initial-realize-qa',purchase_id=initial,expected_revision=current['entry']['revision'],realized_day='2026-06-01')
 quote=realizer.preview(realize);realizer.realize(dict(realize,expected_signature=quote['signature'],confirm_realization=True,confirm_calendar_change=True))
 assert p.get(initial)['entry']['cents']==6666 and p.get(initial)['original_cents']==10000
 with a.connect() as db:
  statement=CardStatement.build(db,c,'2026-06',q='Parcela inicial')
  assert statement['rows'][0]['number']==2 and statement['rows'][0]['total']==3 and statement['rows'][0]['cents']==-3333
 from card_purchase_export import CardPurchaseExport
 import io,zipfile
 with a.connect() as db:export=CardPurchaseExport.document(db,c)
 with zipfile.ZipFile(io.BytesIO(export['content'])) as z:assert b'parcela_inicial' in z.read('xl/worksheets/sheet1.xml') or b'parcela_inicial' in z.read('xl/sharedStrings.xml')
 print('APROVADO: parcela inicial, centavos, realização, numeração mensal e exportação preservam somente a dívida restante.')
