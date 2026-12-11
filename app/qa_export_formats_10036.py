"""Formatos de exportação e contrato HTTP com fixture isolada em memória."""
import sqlite3,csv,io,json
from types import SimpleNamespace
from zipfile import ZipFile
from card_purchase_export import CardPurchaseExport
from account_http import AccountReadApp
from statement_export import StatementExport

db=sqlite3.connect(':memory:')
db.executescript("""
CREATE TABLE accounts(id INTEGER,name TEXT);
CREATE TABLE cards(id INTEGER,account_id INTEGER);
CREATE TABLE card_purchases(id INTEGER,card_id INTEGER,installments INTEGER,entry_id INTEGER);
CREATE TABLE lifecycle_entries(id INTEGER,expected_day TEXT,realized_day TEXT,description TEXT,cents INTEGER,state INTEGER,category_id INTEGER,deleted INTEGER,reconciled_day TEXT,contact_id INTEGER,payment_method_id INTEGER);
CREATE TABLE card_plan_cancellations(purchase_id INTEGER);
CREATE TABLE categories(id INTEGER,name TEXT,parent_id INTEGER);
CREATE TABLE contacts(id INTEGER,name TEXT);
CREATE TABLE payment_methods(id INTEGER,name TEXT);
CREATE TABLE card_installments(purchase_id INTEGER,number INTEGER,cents INTEGER,closing TEXT,due TEXT);
INSERT INTO accounts VALUES(1,'Cartão Exemplo');INSERT INTO cards VALUES(1,1);
INSERT INTO card_purchases VALUES(1,1,1,1);
INSERT INTO payment_methods VALUES(1,'Débito em conta');
INSERT INTO lifecycle_entries VALUES(1,'2026-01-05','2026-01-05','=Texto seguro;com acento',19970,2,NULL,0,NULL,NULL,1);
INSERT INTO card_installments VALUES(1,1,19970,'2026-01-10','2026-01-20');
""")
before=''.join(db.iterdump())
for fmt in ('xlsx','csv'):
 result=CardPurchaseExport.document(db,1,format=fmt)
 assert result['filename'].endswith('.'+fmt)
 if fmt=='xlsx':
  with ZipFile(io.BytesIO(result['content'])) as z:assert 'xl/worksheets/sheet1.xml' in z.namelist()
 else:
  assert result['content'].startswith(b'\xef\xbb\xbf')
  rows=list(csv.DictReader(io.StringIO(result['content'].decode('utf-8-sig')),delimiter=';'))
  assert rows[0]['valor']=='199,70' and rows[0]['data']=='05/01/2026' and rows[0]['meio']=='Débito em conta'
  assert rows[0]['descricao'].startswith("'=")
assert ''.join(db.iterdump())==before
db.executescript('''CREATE TABLE card_purchase_terms(purchase_id,first_number,total_count,original_cents);
INSERT INTO card_purchase_terms VALUES(1,3,3,59910);''')
historical=CardPurchaseExport.document(db,1,format='csv')
[historical_row]=csv.DictReader(io.StringIO(historical['content'].decode('utf-8-sig')),delimiter=';')
assert historical_row['parcelas']=='3' and historical_row['parcela_inicial']=='3' and historical_row['valor']=='599,10'
queries=SimpleNamespace(card_export=lambda token,workspace,card_id,**kw:CardPurchaseExport.document(db,card_id,**kw))
app=AccountReadApp(queries);workspace='11111111-1111-4111-8111-111111111111'
def request(params,expected,authenticated=True):
 env={'wsgi.url_scheme':'https','HTTP_HOST':'terakron.com.br','REQUEST_METHOD':'GET','PATH_INFO':'/api/workspaces/'+workspace+'/card-export/1','QUERY_STRING':params,'HTTP_COOKIE':app.COOKIE+'='+'a'*43 if authenticated else ''};response=[]
 body=b''.join(app(env,lambda status,headers:response.append((status,dict(headers)))))
 assert int(response[0][0][:3])==expected,(params,response,body)
 return response[0][1],body
for params in ('','format=xlsx','format=csv'):
 headers,body=request(params,200);assert headers['Cache-Control']=='no-store' and 'attachment' in headers['Content-Disposition']
for params in ('format=pdf','format=','format=csv&format=xlsx','format=csv&month=2026-01'):request(params,400)
request('format=csv',401,False)
print('APROVADO: Excel/CSV,acentos/centavos/datas,proteção de fórmula,contratoHTTP,formato inválido,duplicado e sessão recusados;sem mutação da fixture.')

ids=range(2,1201)
db.executemany('INSERT INTO card_purchases VALUES(?,1,1,?)',((n,n) for n in ids))
db.executemany("""INSERT INTO lifecycle_entries VALUES(
    ?,'2026-01-05','2026-01-05',?,100,2,NULL,0,NULL,NULL,1)""",
    ((n,'Compra QA '+str(n)) for n in ids))
db.executemany("INSERT INTO card_installments VALUES(?,1,100,'2026-01-10','2026-01-20')",((n,) for n in ids))
db.executemany('INSERT INTO card_purchase_terms VALUES(?,2,3,300)',((n,) for n in ids))
db.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER,999)
raw=CardPurchaseExport.document(db,1,format='csv')['content']
large=list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig')),delimiter=';'))
assert len(large)==1200 and large[-1]['descricao']=='Compra QA 1200'
assert large[-1]['valor']=='3,00' and large[-1]['parcela_inicial']=='2'
print('APROVADO: 1.200 compras exportadas com limite SQLite de 999 parâmetros, preservando valores e parcelas.')
