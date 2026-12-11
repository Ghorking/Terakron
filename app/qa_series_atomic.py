"""Atomicidade de alterações em série; somente banco temporário cifrado."""
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import database_backend
from sqlcipher3 import dbapi2
from encrypted_store import EncryptedStore
from connection_registry import ConnectionRegistry
from app import Accounts
from cards import Cards
from card_purchases import CardPurchases
from card_recurrences import CardRecurrences
from card_purchase_edits import CardPurchaseEdits
from card_fixed_series import CardFixedSeries
from card_fixed_edits import CardFixedEdits
from card_statement import CardStatement

with TemporaryDirectory() as folder:
 path=Path(folder)/'qa.sqlite3';database_backend.configure(ConnectionRegistry(EncryptedStore(dbapi2),{path.resolve():token_bytes(32)}))
 a=Accounts(path,enable_cards=True);a.create('Banco QA','1000','2026-01-01')
 cid=Cards(a).create(dict(command_key='card-qa',name='Cartão QA',payment_account_id=1,limit='1000',initial_balance='0',initial_day='2026-01-01',closing_day=10,due_day=20,closing_policy='next'))['card_id']
 series=CardRecurrences(a);p=CardPurchases(a);editor=CardPurchaseEdits(a)
 data=dict(command_key='finite-atomic-qa',card_id=cid,description='Finita QA',purchased='2026-01-01',amount='10',count=4,frequency='month',interval=1,realize=False,category_id=None)
 q=series.preview(data);series.create(dict(data,expected_signature=q['signature'],confirmed=True))
 with a.connect() as db:ids=[r[0] for r in db.execute('SELECT purchase_id FROM card_recurring_purchases ORDER BY number')]
 selected=p.get(ids[0]);change=dict(command_key='finite-edit-atomic-qa',purchase_id=selected['id'],expected_revision=selected['entry']['revision'],description='Finita alterada QA',amount='12',day='2026-01-01',installments=1,state='planned',scope='future',category_id=None)
 q=editor.preview(change);command=dict(change,expected_signature=q['signature'],confirmed=True)
 def snapshot():
  with a.connect() as db:
   names=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
   return {n:db.execute('SELECT * FROM "'+n+'" ORDER BY rowid').fetchall() for n in names}
 before=snapshot();original=CardPurchaseEdits._write;calls=[0]
 def fail_second(self,*args,**kwargs):
  calls[0]+=1
  if calls[0]==2:raise RuntimeError('falha injetada QA')
  return original(self,*args,**kwargs)
 with patch.object(CardPurchaseEdits,'_write',fail_second):
  try:editor.save(command)
  except RuntimeError as error:assert 'injetada' in str(error)
  else:raise AssertionError('Falha não ocorreu')
 assert snapshot()==before,'Mutação parcial após falha na segunda ocorrência'
 with ThreadPoolExecutor(max_workers=2) as pool:
  results=list(pool.map(lambda _:editor.save(command),range(2)))
 assert sorted(r['replayed'] for r in results)==[False,True]
 assert all(p.get(pid)['entry']['cents']==1200 for pid in ids)
 fixed=CardFixedSeries(a);data=dict(command_key='endless-atomic-qa',card_id=cid,description='Sem fim QA',purchased='2026-01-31',amount='7',frequency='month',interval=1,realize=False,category_id=None)
 q=fixed.preview(data);sid=fixed.create(dict(data,expected_signature=q['signature'],confirmed=True))['series_id']
 item=dict(series_id=sid,number=2,description='Materializada QA',amount='8',day='2026-02-28',state='planned',category_id=None)
 q,_=fixed.entry_preview(item);saved=fixed.save_entry(dict(item,command_key='materialize-atomic-qa',expected_signature=q['signature'],confirmed=True))
 future=CardFixedEdits(a);data=dict(series_id=sid,number=1,expected_revision=0,description='Regra alterada QA',amount='9',day='2026-01-31',state='planned',category_id=None)
 q=future.preview(data);command=dict(data,command_key='future-atomic-qa',expected_signature=q['signature'],confirmed=True)
 before=snapshot()
 def fail_write(*args,**kwargs):raise RuntimeError('falha após regra QA')
 with patch.object(CardPurchaseEdits,'_write',fail_write):
  try:future.save(command)
  except RuntimeError as error:assert 'após regra' in str(error)
  else:raise AssertionError('Falha de regra não ocorreu')
 assert snapshot()==before,'Regra ou revisão persistiu após rollback'
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:future.save(command),range(2)))
 assert sorted(r['replayed'] for r in results)==[False,True]
 assert p.get(saved['purchase_id'])['entry']['cents']==900
 with a.connect() as db:
  assert CardStatement.build(db,cid,'2036-02',q='Regra alterada')['summary']['planned_cents']==900
  assert not db.execute('PRAGMA foreign_key_check').fetchall()
 from card_closing import CardClosing
 try:CardClosing(a).preview(dict(card_id=cid,invoice_due='2036-02-20',state='closed',reason='Conferir mês distante QA'))
 except ValueError as error:assert 'previstas' in str(error),str(error)
 else:raise AssertionError('Fechamento ignorou série futura no mês escolhido')
 from time import perf_counter
 # Vinte séries diárias ultrapassam5000 ocorrências no ano, sem ultrapassar o mês.
 with a.mutation() as db:
  from beta_writes import BoundAccounts
  bound=BoundAccounts(db,1,'qa-projection-volume',writable=True);daily=CardFixedSeries(bound)
  for i in range(20):
   data=dict(command_key='daily-volume-'+str(i),card_id=cid,description='Diária QA '+str(i),purchased='2026-01-01',amount='1',frequency='day',interval=1,realize=False,category_id=None)
   q=daily.preview(data);daily.create(dict(data,expected_signature=q['signature'],confirmed=True))
  before=db.total_changes;start=perf_counter()
  forecast=CardFixedSeries.forecasts(db,cid,'2036-01-01','2037-01-01')
  assert sum(-r['cents'] for r in forecast)>=20*366*100
  assert len(forecast)<=14 and db.total_changes==before
  elapsed=perf_counter()-start
  print('APROVADO: projeção anual agrega mais de7300 ocorrências virtuais, sem escrita nem truncamento; segundos:',round(elapsed,3))
 print('APROVADO: rollback integral das séries finitas e sem término, regras/histórico/auditoria preservados e dois comandos concorrentes sem duplicação.')
