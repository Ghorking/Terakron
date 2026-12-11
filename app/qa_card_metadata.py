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
  from contacts import Contacts
  from payment_methods import PaymentMethods
  from card_fixed_series import CardFixedSeries
  from card_fixed_edits import CardFixedEdits
  contact=Contacts(bound).create(dict(name='Contato cartão QA'))
  other=Contacts(bound).create(dict(name='Contato revisado QA'))
  method=PaymentMethods(bound).create(dict(name='Crédito QA',kinds=['expense']))
  wrong_method=PaymentMethods(bound).create(dict(name='Receita QA',kinds=['income']))
  data=dict(command_key='metadata-card-qa',card_id=c,description='Metadados QA',purchased='2026-06-01',amount='5.00',installments=1,realize=False,category_id=None,contact_id=contact,payment_method_id=method)
  legacy={k:v for k,v in data.items() if k not in ('contact_id','payment_method_id')}
  assert p.normalize(legacy)==p.normalize(dict(legacy,contact_id=None,payment_method_id=None))
  quote=p.preview(data);pid=p.create(dict(data,expected_signature=quote['signature'],confirm_plan=True))['purchase_id']
  entry=p.get(pid)['entry'];assert (entry['contact_id'],entry['payment_method_id'])==(contact,method)
  row=CardStatement.build(db,c,'2026-06')['rows'][0];assert (row['contact_id'],row['payment_method_id'])==(contact,method)
  rd=dict(command_key='metadata-realize-qa',purchase_id=pid,expected_revision=entry['revision'],realized_day='2026-06-01')
  quote=realizer.preview(rd);realizer.realize(dict(rd,expected_signature=quote['signature'],confirm_realization=True,confirm_calendar_change=True))
  entry=p.get(pid)['entry'];assert (entry['contact_id'],entry['payment_method_id'])==(contact,method)
  assert db.execute('SELECT contact_id,payment_method_id FROM movements WHERE id=?',(entry['movement_id'],)).fetchone()==(contact,method)
  before=CardInvoices.build(db,c)['balance_cents']
  edit=dict(command_key='metadata-edit-qa',purchase_id=pid,expected_revision=entry['revision'],description='Metadados revisados QA',amount='5.00',installments=1,first_installment=1,day='2026-06-01',state='confirmed',category_id=None,contact_id=other,payment_method_id=method)
  quote=editor.preview(edit);editor.save(dict(edit,expected_signature=quote['signature'],confirmed=True))
  assert p.get(pid)['entry']['contact_id']==other and CardInvoices.build(db,c)['balance_cents']==before
  cleared=dict(edit,command_key='metadata-clear-qa',expected_revision=p.get(pid)['entry']['revision'],contact_id=None,payment_method_id=None)
  quote=editor.preview(cleared);editor.save(dict(cleared,expected_signature=quote['signature'],confirmed=True))
  entry=p.get(pid)['entry'];assert entry['contact_id'] is None and entry['payment_method_id'] is None
  for bad in [dict(data,payment_method_id=wrong_method),dict(data,contact_id=999999),dict(data,contact_id=True)]:
   try:p.preview(bad)
   except ValueError:pass
   else:raise AssertionError('Vínculo inválido aceito')
  series=CardRecurrences(bound);sd=dict(data,command_key='metadata-series-qa',count=2,frequency='month',interval=1)
  quote=series.preview(sd);sid=series.create(dict(sd,expected_signature=quote['signature'],confirmed=True))['series_id']
  ids=[r[0] for r in db.execute('SELECT purchase_id FROM card_recurring_purchases WHERE series_id=?',(sid,))]
  assert all(p.get(i)['entry']['contact_id']==contact and p.get(i)['entry']['payment_method_id']==method for i in ids)
  fixed=CardFixedSeries(bound);fd=dict(data,command_key='metadata-fixed-qa',frequency='month',interval=1)
  quote=fixed.preview(fd);fid=fixed.create(dict(fd,expected_signature=quote['signature'],confirmed=True))['series_id']
  projected=next(r for r in CardStatement.build(db,c,'2030-06')['rows'] if r['kind']=='recurring' and r['id']==fid)
  assert (projected['contact_id'],projected['payment_method_id'])==(contact,method)
  day=projected['day'];change=dict(command_key='metadata-fixed-instance-qa',series_id=fid,number=projected['number'],description='Ocorrência QA',amount='5.00',day=day,state='planned',category_id=None)
  quote,item=fixed.entry_preview(change);saved=fixed.save_entry(dict(change,expected_signature=quote['signature'],confirmed=True))
  entry=p.get(saved['purchase_id'])['entry'];assert (entry['contact_id'],entry['payment_method_id'])==(contact,method)
  assert CardInvoices.build(db,c)['balance_cents']==before
  print('APROVADO: contato/meio em compra prevista, realização, edição/limpeza, série finita, projeção e materialização sem término; inválidos recusados e saldo preservado.')

  entry=p.get(saved['purchase_id'])['entry']
  update=dict(change,command_key='metadata-fixed-future-qa',expected_revision=entry['revision'],contact_id=other,payment_method_id=method)
  worker=CardFixedEdits(bound);quote=worker.preview(update);worker.save(dict(update,expected_signature=quote['signature'],confirmed=True))
  following=next(r for r in CardStatement.build(db,c,'2030-07')['rows'] if r['kind']=='recurring' and r['id']==fid)
  assert following['contact_id']==other and following['payment_method_id']==method
  previous=next(r for r in CardStatement.build(db,c,'2030-05')['rows'] if r['kind']=='recurring' and r['id']==fid)
  assert previous['contact_id']==contact
  Contacts(bound).archive(dict(contact_id=other,archived=True))
  current=p.get(saved['purchase_id'])['entry']
  preserve=dict(command_key='metadata-archive-preserve-qa',purchase_id=saved['purchase_id'],expected_revision=current['revision'],description='Histórico QA',amount='5.00',installments=1,first_installment=1,day=day,state='planned',category_id=None)
  quote=editor.preview(preserve);editor.save(dict(preserve,expected_signature=quote['signature'],confirmed=True))
  assert p.get(saved['purchase_id'])['entry']['contact_id']==other
  try:p.preview(dict(data,contact_id=other))
  except ValueError:pass
  else:raise AssertionError('Contato arquivado reutilizado em nova compra')
  print('APROVADO: futura de série sem término atualiza vínculos, anterior preservada e contato arquivado permanece no histórico sem permitir novo uso.')
