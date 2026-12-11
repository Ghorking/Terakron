"""Lote de extensões em banco SQLCipher exclusivamente fictício."""
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from unittest.mock import patch
import io,zipfile
from sqlcipher3 import dbapi2
import database_backend
from encrypted_store import EncryptedStore
from connection_registry import ConnectionRegistry
from app import Accounts
from beta_writes import BoundAccounts
from cards import Cards
from card_purchases import CardPurchases
from card_purchase_edits import CardPurchaseEdits
from card_realizations import CardRealizations
from card_recurrences import CardRecurrences
from card_statement import CardStatement
from card_invoices import CardInvoices
from card_purchase_export import CardPurchaseExport

with TemporaryDirectory() as folder:
 path=Path(folder)/'qa.sqlite3';database_backend.configure(ConnectionRegistry(EncryptedStore(dbapi2),{path.resolve():token_bytes(32)}))
 a=Accounts(path,enable_cards=True);a.create('Banco QA','1000','2026-01-01')
 with a.mutation() as db:
  bound=BoundAccounts(db,1,'qa-card-extensions',writable=True)
  c=Cards(bound).create(dict(command_key='card-qa',name='Cartão QA',payment_account_id=1,limit='1000',initial_balance='0',initial_day='2026-01-01',closing_day=10,due_day=20,closing_policy='next'))['card_id']
  p=CardPurchases(bound);editor=CardPurchaseEdits(bound);realizer=CardRealizations(bound)
  data=dict(command_key='part-qa',card_id=c,description='Parcela inicial QA',purchased='2026-06-01',amount='100.00',installments=3,first_installment=2,realize=False,category_id=None)
  q=p.preview(data);assert [r['cents'] for r in q['allocations']]==[3333,3333]
  pid=p.create(dict(data,expected_signature=q['signature'],confirm_plan=True))['purchase_id']
  current=p.get(pid);assert current['entry']['cents']==6666 and current['installments']==3 and current['remaining_installments']==2
  rd=dict(command_key='realize-qa',purchase_id=pid,expected_revision=current['entry']['revision'],realized_day='2026-06-01')
  q=realizer.preview(rd);realizer.realize(dict(rd,expected_signature=q['signature'],confirm_realization=True,confirm_calendar_change=True))
  row=CardStatement.build(db,c,'2026-06',q='Parcela inicial')['rows'][0]
  assert (row['number'],row['total'],row['cents'])==(2,3,-3333),row
  assert p.get(pid)['original_cents']==10000
  before=CardInvoices.build(db,c)['balance_cents'];entry=p.get(pid)['entry']
  editor.conference(dict(purchase_id=pid,expected_revision=entry['revision'],reconciled=True,day='2026-06-02',reason='Fatura conferida QA'))
  assert p.get(pid)['entry']['state']==3 and CardInvoices.build(db,c)['balance_cents']==before
  entry=p.get(pid)['entry'];editor.conference(dict(purchase_id=pid,expected_revision=entry['revision'],reconciled=False,day='',reason='Revisar QA'))
  assert p.get(pid)['entry']['state']==2 and CardInvoices.build(db,c)['balance_cents']==before
  delayed=dict(data,command_key='delayed-qa',description='Fatura escolhida QA',first_installment=1,invoice_month='2026-08')
  dq=p.preview(delayed);assert dq['allocations'][0]['due']=='2026-08-20'
  did=p.create(dict(delayed,expected_signature=dq['signature'],confirm_plan=True))['purchase_id'];assert p.get(did)['allocations'][0]['due']=='2026-08-20'
  export=CardPurchaseExport.document(db,c)
  with zipfile.ZipFile(io.BytesIO(export['content'])) as z:
   xml=b''.join(z.read(n) for n in z.namelist() if n.startswith('xl/') and n.endswith('.xml'))
   assert b'parcela_inicial' in xml
  series=CardRecurrences(bound);data=dict(command_key='series-qa',card_id=c,description='Mensalidade QA',purchased='2026-01-31',amount='10.00',count=3,frequency='month',interval=1,realize=True,category_id=None)
  before=CardInvoices.build(db,c)['balance_cents'];q=series.preview(data)
  assert [r['day'] for r in q['rows']]==['2026-01-31','2026-02-28','2026-03-31']
  assert db.execute('SELECT count(*) FROM card_recurring_series').fetchone()[0]==0
  saved=series.create(dict(data,expected_signature=q['signature'],confirmed=True));assert series.create(dict(data,expected_signature=q['signature'],confirmed=True))['replayed']
  links=db.execute('SELECT x.purchase_id,e.realized_day FROM card_recurring_purchases x JOIN card_purchases p ON p.id=x.purchase_id JOIN lifecycle_entries e ON e.id=p.entry_id ORDER BY x.number').fetchall()
  assert len(links)==3 and links[0][1] and not links[1][1] and not links[2][1]
  assert CardInvoices.build(db,c)['balance_cents']==before-1000
  assert p.get(links[1][0])['occurrence_number']==2
  nextrow=CardStatement.build(db,c,'2026-03',q='Mensalidade')['rows'][0]
  assert nextrow['occurrence_number']==2 and nextrow['occurrence_total']==3 and nextrow['state']=='Previsto'
  second=p.get(links[1][0]);first_before=p.get(links[0][0])
  batch=dict(command_key='series-edit-qa',purchase_id=second['id'],expected_revision=second['entry']['revision'],description='Mensalidade revisada QA',amount='12.50',installments=1,first_installment=1,day='2026-02-27',state='confirmed',scope='future',category_id=None)
  quote=editor.preview(batch);assert quote['changed_count']==2
  saved=editor.save(dict(batch,expected_signature=quote['signature'],confirmed=True));assert saved['changed_count']==2
  assert editor.save(dict(batch,expected_signature=quote['signature'],confirmed=True))['replayed']
  assert p.get(links[0][0])==first_before
  assert p.get(links[1][0])['entry']['cents']==1250 and p.get(links[1][0])['entry']['expected_day']=='2026-02-28'
  assert p.get(links[2][0])['entry']['cents']==1250 and p.get(links[2][0])['entry']['expected_day']=='2026-03-27' and not p.get(links[2][0])['entry']['realized']
  selected=p.get(links[1][0]);batch=dict(batch,command_key='series-edit-stale-qa',expected_revision=selected['entry']['revision'],description='Prévia obsoleta QA',state='planned')
  quote=editor.preview(batch)
  third=p.get(links[2][0]);change=dict(batch,scope='individual',purchase_id=third['id'],expected_revision=third['entry']['revision'],command_key='interference-qa',day=third['entry']['expected_day'],description='Alteração concorrente QA')
  iq=editor.preview(change);editor.save(dict(change,expected_signature=iq['signature'],confirmed=True))
  selected_before=p.get(links[1][0])
  try:editor.save(dict(batch,expected_signature=quote['signature'],confirmed=True))
  except ValueError as error:assert 'mudou' in str(error)
  else:raise AssertionError('Prévia obsoleta foi aceita')
  assert p.get(links[1][0])==selected_before
  from card_fixed_series import CardFixedSeries
  fixed=CardFixedSeries(bound);fd=dict(command_key='fixed-no-end-qa',card_id=c,description='Sem término QA',purchased='2026-01-31',amount='7.25',frequency='month',interval=1,realize=False,category_id=None)
  before_count=db.execute('SELECT count(*) FROM card_purchases').fetchone()[0]
  fq=fixed.preview(fd);sid=fixed.create(dict(fd,expected_signature=fq['signature'],confirmed=True))['series_id']
  assert fixed.create(dict(fd,expected_signature=fq['signature'],confirmed=True))['replayed']
  future=CardStatement.build(db,c,'2036-02',q='Sem término')
  assert len(future['rows'])==1 and future['rows'][0]['day']=='2036-01-31' and future['rows'][0]['number']==121
  assert future['summary']['planned_cents']==725
  assert db.execute('SELECT count(*) FROM card_purchases').fetchone()[0]==before_count
  far=future['rows'][0];change=dict(series_id=sid,number=far['number'],description='Sem término ajustada QA',amount='8.25',day=far['day'],state='planned',category_id=None)
  eq,item=fixed.entry_preview(change);created=fixed.save_entry(dict(change,command_key='fixed-materialize-qa',expected_signature=eq['signature'],confirmed=True))
  assert fixed.save_entry(dict(change,command_key='fixed-materialize-qa',expected_signature=eq['signature'],confirmed=True))['replayed']
  report=CardStatement.build(db,c,'2036-02',q='Sem término');assert len(report['rows'])==1 and report['summary']['planned_cents']==825
  assert p.get(created['purchase_id'])['fixed_series_id']==sid
  materialized=report['rows'][0];assert materialized['occurrence_number']==121 and materialized['occurrence_total'] is None
  deletion=dict(series_id=sid,number=122,reason='Excluir uma previsão QA',command_key='fixed-delete-qa')
  dq=fixed.delete_preview(deletion);fixed.delete(dict(deletion,expected_signature=dq['signature'],confirmed=True))
  assert not CardStatement.build(db,c,'2036-03',q='Sem término')['rows']
  assert len(CardStatement.build(db,c,'2036-04',q='Sem término')['rows'])==1
  from beta_runtime import BetaQueries
  projected=BetaQueries._invoice_forecasts(db,'2036-02-01','2036-03-01',1)
  assert len(projected)==1 and projected[0]['cents']==-825
  original=CardFixedSeries.row(db,sid,1);confirmed=dict(series_id=sid,number=1,description='Sem término realizada QA',amount='7.25',day='2026-02-01',state='confirmed',category_id=None)
  cq,_=fixed.entry_preview(confirmed);saved=fixed.save_entry(dict(confirmed,command_key='fixed-realize-date-qa',expected_signature=cq['signature'],confirmed=True))
  realized=p.get(saved['purchase_id'])['entry'];assert realized['expected_day']=='2026-01-31' and realized['realized_day']=='2026-02-01'
  from card_fixed_edits import CardFixedEdits
  future_editor=CardFixedEdits(bound);original_realized=p.get(saved['purchase_id'])
  future=dict(series_id=sid,number=3,expected_revision=0,description='Série sem término revisada QA',amount='9.00',day='2026-03-31',state='planned',category_id=None)
  quote=future_editor.preview(future);assert quote['projection_start']=='2026-04-01' and quote['projection_end']=='2027-04-01'
  before_records=db.execute('SELECT count(*) FROM card_purchases').fetchone()[0]
  result=future_editor.save(dict(future,command_key='fixed-future-qa',expected_signature=quote['signature'],confirmed=True))
  assert future_editor.save(dict(future,command_key='fixed-future-qa',expected_signature=quote['signature'],confirmed=True))['replayed']
  assert db.execute('SELECT count(*) FROM card_purchases').fetchone()[0]==before_records
  assert p.get(saved['purchase_id'])==original_realized
  assert p.get(created['purchase_id'])['entry']['cents']==900
  assert CardStatement.build(db,c,'2036-02',q='Série sem término revisada')['summary']['planned_cents']==900
  assert not CardStatement.build(db,c,'2036-03',q='Série sem término revisada')['rows']
  assert CardStatement.build(db,c,'2036-04',q='Série sem término revisada')['summary']['planned_cents']==900
  earlier=dict(future,number=2,day='2026-02-28',description='Revisão anterior prevalece QA',amount='6.00')
  eq=future_editor.preview(earlier);future_editor.save(dict(earlier,command_key='fixed-earlier-qa',expected_signature=eq['signature'],confirmed=True))
  assert db.execute('SELECT count(*) FROM card_fixed_revisions WHERE series_id=?',(sid,)).fetchone()[0]==2
  assert [r['number'] for r in fixed.segments(db,sid)]==[1,2]
  assert CardStatement.build(db,c,'2036-04',q='Revisão anterior')['summary']['planned_cents']==600
  assert not db.execute('PRAGMA foreign_key_check').fetchall()
 print('APROVADO: série sem término por período distante, consulta sem escrita, materialização, exclusão sem reaparecer, previsão bancária e data prevista preservada.');
 print('APROVADO: parcela inicial/centavos/exportação; conciliar/desfazer sem saldo; recorrência finita, mês curto, primeira realizada, previsões e reenvio.')
