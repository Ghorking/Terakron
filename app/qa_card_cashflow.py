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
  c=Cards(bound).create(dict(command_key='card-qa',name='Cartão QA',payment_account_id=1,limit='5000',initial_balance='0',initial_day='2026-01-01',closing_day=10,due_day=20,closing_policy='next'))['card_id']
  p=CardPurchases(bound);editor=CardPurchaseEdits(bound);realizer=CardRealizations(bound)
  from card_members import CardMembers
  member=CardMembers(bound).save(dict(card_id=c,member_id=None,name='Dependente QA',kind='dependent',holder_id=None,active=True,expected_revision=0))
  members=CardMembers.list(db,c);dependent=next(m['id'] for m in members if m['kind']=='dependent')
  for i in range(230):
   data=dict(command_key='flow-'+str(i),card_id=c,description='Fluxo '+str(i),purchased='2026-06-'+str(i%9+1).zfill(2),amount='1.00',installments=1,realize=i%3!=0,category_id=None,member_id=dependent if i%2 else members[0]['id'])
   quote=p.preview(data);p.create(dict(data,expected_signature=quote['signature'],confirm_plan=True,confirm_limit=True,confirm_realization=True))
  def rows(**kw):
   first=CardStatement.build(db,c,'2026-06',**kw);all_rows=list(first['rows'])
   while first['next_offset'] is not None:
    first=CardStatement.build(db,c,'2026-06',offset=first['next_offset'],**kw);all_rows.extend(first['rows'])
   return all_rows
  for planned in (False,True):
   result=CardStatement.build(db,c,'2026-06',include_planned=planned)
   all_rows=rows(include_planned=planned);assert len(all_rows)==230
   running=0
   for row in sorted(all_rows,key=lambda r:(r['day'],r['kind'],r['id'],r['number'],r['due'])):
    if row['state']=='Previsto' and not planned:assert row['balance_cents'] is None
    else:
     running+=row['cents'];assert row['balance_cents']==running,(row,running)
   assert running==-result['summary']['remaining_cents']-(result['summary']['planned_cents'] if planned else 0)
   reference={(r['kind'],r['id'],r['number']):r['balance_cents'] for r in all_rows}
   for filters in [dict(order='desc'),dict(q='Fluxo 22'),dict(state='planned'),dict(state='confirmed')]:
    for row in rows(include_planned=planned,**filters):assert row['balance_cents']==reference[(row['kind'],row['id'],row['number'])]
  try:CardStatement.build(db,c,'2026-06',include_planned='1')
  except ValueError:pass
  else:raise AssertionError('Modo de saldo sem validação')
  data=dict(command_key='filtro-monetario-qa',card_id=c,description='Valor de quatro dígitos QA',
            purchased='2026-06-09',amount='1234.56',installments=1,realize=True,category_id=None)
  quote=p.preview(data)
  identity=p.create(dict(data,expected_signature=quote['signature'],confirm_plan=True,confirm_realization=True))['purchase_id']
  for query in ('-R$ 1.234,56','−1234,56','-1234.56'):
   amounts=rows(amount_query=query)
   assert len(amounts)==1 and amounts[0]['purchase_id']==identity,(query,amounts)
  signed_balance=amounts[0]['balance_cents']
  assert signed_balance<-100000
  balance_query=f'−{abs(signed_balance)//100}.{abs(signed_balance)%100:02d}'
  assert any(row['purchase_id']==identity for row in rows(balance_query=balance_query))
  for operation_day,due_day in (('090626','20062026'),('9/6/26','20/06/26'),('09062026','20/06/2026')):
   by_day=rows(q='Valor de quatro dígitos QA',day_query=operation_day,due_query=due_day)
   assert len(by_day)==1 and by_day[0]['purchase_id']==identity,(operation_day,due_day,by_day)
  match=rows(q='  valor\u00a0 de  quatro  digitos  ')
  assert len(match)==1 and match[0]['purchase_id']==identity and match[0]['balance_cents']==signed_balance,match
  print('APROVADO: filtros de Valor e Saldo aceitam sinal colado, moeda brasileira e número sem separador de milhar.')
  print('APROVADO: saldo de 230 compras entre portadores, previsões opcionais, duas páginas, filtros e ordem reversa preservam saldo cronológico integral e resumo.')
