import sqlite3
from card_statement import CardStatement

d=sqlite3.connect(':memory:')
d.executescript("""
CREATE TABLE accounts(id,name,active,cents,initial_day);CREATE TABLE cards(id,account_id,payment_account_id,limit_cents);
CREATE TABLE movements(account_id,cents,deleted);CREATE TABLE card_opening_dues(card_id,day,cents);
CREATE TABLE card_payment_account_opt_out(card_id INTEGER PRIMARY KEY REFERENCES cards(id));
CREATE TABLE card_purchases(id,card_id,entry_id,installments);
CREATE TABLE lifecycle_entries(id,expected_day,realized_day,description,cents,state,category_id,deleted,contact_id,payment_method_id);
CREATE TABLE card_installments(purchase_id,number,cents,closing,due);
CREATE TABLE card_realizations(purchase_id);CREATE TABLE card_realized_installments(purchase_id,number,cents,closing,due);
CREATE TABLE card_payments(id,card_id,entry_id,transfer_id,invoice_due,cents,day);CREATE TABLE card_payment_cancellations(payment_id);
CREATE TABLE reversals(id,day,cents,reason);CREATE TABLE reversal_cancellations(reversal_id);
CREATE TABLE card_refunds(reversal_id,purchase_id,mode);CREATE TABLE card_refund_allocations(reversal_id,number,cents,due);
CREATE TABLE card_credit_applications(id,card_id,source_due,target_due,cents,reason,created_at);CREATE TABLE card_credit_cancellations(application_id);
INSERT INTO accounts VALUES(1,'Cartão QA',1,-5000,'2026-01-01'),(2,'Banco QA',1,0,'2026-01-01');
INSERT INTO cards VALUES(1,1,2,100000);INSERT INTO card_opening_dues VALUES(1,'2026-11-20',5000);
INSERT INTO lifecycle_entries(id,expected_day,realized_day,description,cents,state,category_id,deleted) VALUES(1,'2024-10-10','2024-10-10','Compra antiga',9000,2,1,0),(2,'2026-10-12',NULL,'Prevista',500,1,1,0),(3,'2026-11-01','2026-11-01','Pagamento',2000,2,NULL,0);
INSERT INTO card_purchases VALUES(1,1,1,3),(2,1,2,1);
INSERT INTO card_installments VALUES(1,1,3000,'2026-11-10','2026-11-20'),(1,2,3000,'2026-12-10','2026-12-20'),(1,3,3000,'2027-01-10','2027-01-20'),(2,1,500,'2026-11-10','2026-11-20');
INSERT INTO card_payments VALUES(1,1,3,1,'2026-11-20',2000,'2026-11-01');
INSERT INTO reversals VALUES(1,'2026-11-02',1000,'Crédito QA');INSERT INTO card_refunds VALUES(1,1,'credit_invoice');INSERT INTO card_refund_allocations VALUES(1,1,1000,'2026-11-20');
INSERT INTO card_credit_applications VALUES(1,1,'2026-11-20','2026-12-20',200,'Compensação QA','2026-11-03');
""")
r=CardStatement.build(d,1,'2026-11');assert sum(x['cents'] for x in r['rows'])==-(r['summary']['remaining_cents']+r['summary']['planned_cents'])==-5700,r
expected_lines={('purchase',-3000),('credit',1000),('payment',2000)}
actual_lines={(line['kind'],line['cents']) for line in r['rows']}
assert expected_lines<=actual_lines,actual_lines
assert any(x['description']=='Compra antiga' and x['number']==1 and x['total']==3 for x in r['rows'])
r=CardStatement.build(d,1,'2026-12');assert sum(x['cents'] for x in r['rows'])==-2800
for i in range(207):
 identity=i+10;d.execute("INSERT INTO lifecycle_entries(id,expected_day,realized_day,description,cents,state,category_id,deleted) VALUES(?,'2025-01-01','2025-01-01','Compra QA',1,2,NULL,0)",(identity,));d.execute('INSERT INTO card_purchases VALUES(?,1,?,1)',(identity,identity));d.execute("INSERT INTO card_installments VALUES(?,1,1,'2026-11-10','2026-11-20')",(identity,))
a=CardStatement.build(d,1,'2026-11');b=CardStatement.build(d,1,'2026-11',200);assert len(a['rows'])==200 and a['next_offset']==200 and b['next_offset'] is None
newest=CardStatement.build(d,1,'2026-11',order='desc');older=CardStatement.build(d,1,'2026-11',200,order='desc')
assert newest['next_offset']==200 and older['next_offset'] is None
assert newest['rows']+older['rows']==list(reversed(a['rows']+b['rows']))
for row in b['rows']:
    day = '/'.join(reversed(row['day'].split('-')))
    due = '/'.join(reversed(row['due'].split('-')))
    filtered = CardStatement.build(d, 1, '2026-11', day_query=day, due_query=due)
    assert filtered['summary'] == a['summary']
    assert all(item['day'] == row['day'] and item['due'] == row['due'] for item in filtered['rows'])
assert not CardStatement.build(d, 1, '2026-11', day_query='99/99')['rows']
payment = next(row for row in b['rows'] if row['kind'] == 'payment')
filtered = CardStatement.build(d, 1, '2026-11', kind_query='PAGAMENTO', day_query='01/11', due_query='20/11/2026')
assert filtered['rows'] == [payment] and filtered['summary'] == a['summary'] and filtered['next_offset'] is None
filtered = CardStatement.build(d, 1, '2026-11', amount_query='R$ 20,00',
                               balance_query=CardStatement.money_search(payment['balance_cents']))
assert filtered['rows'] == [payment] and filtered['summary'] == a['summary']
filtered = CardStatement.build(d, 1, '2026-11', installment_query='1/3', card_query='cartao qa')
assert [(row['description'], row['installment_label']) for row in filtered['rows']] == [('Compra antiga', '1/3')]
assert not CardStatement.build(d, 1, '2026-11', card_query='outro cartão')['rows']
d.executescript('''
CREATE TABLE card_members (id INTEGER PRIMARY KEY, name TEXT, kind TEXT);
CREATE TABLE card_purchase_members (purchase_id INTEGER PRIMARY KEY, member_id INTEGER);
INSERT INTO card_members VALUES (10,'Titular QA','main'),(11,'Dependente QA','dependent');
INSERT INTO card_purchase_members SELECT id,CASE WHEN id%2=0 THEN 10 ELSE 11 END FROM card_purchases;
''')
all_members = CardStatement.build(d, 1, '2026-11')
assert len(all_members['member_totals']) == 3
assert sum(member['cents'] for member in all_members['member_totals']) == sum(row['cents'] for row in a['rows']+b['rows'])
members_desc=CardStatement.build(d,1,'2026-11',order='desc')['rows']+CardStatement.build(d,1,'2026-11',200,order='desc')['rows']
members_asc=all_members['rows']+CardStatement.build(d,1,'2026-11',200)['rows']
for member in (None,10,11):
    assert [row for row in members_desc if row['member_id']==member]==list(reversed([row for row in members_asc if row['member_id']==member]))
assert [row['member_id'] or 0 for row in members_desc]==sorted(row['member_id'] or 0 for row in members_desc)
for planned in (False,True):
    oldest=CardStatement.build(d,1,'2026-11',order='chronological',include_planned=planned)
    oldest_next=CardStatement.build(d,1,'2026-11',200,order='chronological',include_planned=planned)
    newest=CardStatement.build(d,1,'2026-11',order='chronological_desc',include_planned=planned)
    newest_next=CardStatement.build(d,1,'2026-11',200,order='chronological_desc',include_planned=planned)
    assert not oldest['grouped'] and not newest['grouped']
    assert oldest['next_offset']==newest['next_offset']==200 and newest_next['next_offset'] is None
    assert newest['rows']+newest_next['rows']==list(reversed(oldest['rows']+oldest_next['rows']))
    assert newest['summary']==oldest['summary'] and newest['member_totals']==oldest['member_totals']
    for filters in ({'state':'confirmed'}, {'day_query':'01/11/2026'}, {'balance_query':CardStatement.money_search(payment['balance_cents'])}):
        x=CardStatement.build(d,1,'2026-11',order='chronological',include_planned=planned,**filters)
        y=CardStatement.build(d,1,'2026-11',order='chronological_desc',include_planned=planned,**filters)
        assert x['summary']==y['summary'] and x['member_totals']==y['member_totals']
        if x['next_offset'] is None:assert y['rows']==list(reversed(x['rows']))
print('APROVADO: ordem global ascendente e descendente, empates, paginação, filtros e saldos.')
for filters in ({'day_query':'01/11/2026'}, {'balance_query':CardStatement.money_search(payment['balance_cents'])}):
    with_filter = CardStatement.build(d, 1, '2026-11', **filters)
    assert [row['kind'] for row in with_filter['rows']] == ['payment']
    assert with_filter['member_totals'] == [dict(id=0,name='Fatura',kind='invoice',cents=2000)]
    assert with_filter['summary'] == all_members['summary']
print('APROVADO: subtotais por portador e filtros de saldo e data preservam a fatura integral.')
# A compra classificada está fora da primeira página quando a fatura não tem filtro.
target = next(row for row in b['rows'] if row['kind']=='purchase')
d.executescript('''
CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT, parent_id INTEGER);
CREATE TABLE contacts (id INTEGER PRIMARY KEY, name TEXT);
INSERT INTO categories VALUES (1,'Alimentação',NULL),(2,'Refeições',1);
INSERT INTO contacts VALUES (1,'Comércio do Bairro');
''')
d.execute('UPDATE lifecycle_entries SET category_id=2,contact_id=1 WHERE id=?',(target['purchase_id'],))
for filters in ({'category_query':'alimentacao / refeicoes'}, {'contact_query':'comercio'},
                {'category_query':'refeicoes','contact_query':'bairro'}):
    filtered=CardStatement.build(d,1,'2026-11',**filters)
    assert [(row['id'],row['balance_cents']) for row in filtered['rows']]==[(target['id'], target['balance_cents'])]
    assert filtered['summary']==a['summary']
assert not CardStatement.build(d,1,'2026-11',category_query='refeicoes',contact_query='outro')['rows']
d.execute('UPDATE lifecycle_entries SET description=? WHERE id=?',('Compra\u00a0   Única QA',target['purchase_id']))
d.execute('UPDATE contacts SET name=? WHERE id=1',('Comércio\u00a0do  Bairro',))
for query in ('compra unica','  COMPRA\u00a0ÚNICA  '):
    filtered=CardStatement.build(d,1,'2026-11',q=query,contact_query='comercio do bairro',card_query='cartao\u00a0qa')
    assert [(row['id'],row['balance_cents']) for row in filtered['rows']]==[(target['id'],target['balance_cents'])]
    assert filtered['summary']==a['summary']
assert not CardStatement.build(d,1,'2026-12',q='compra unica')['rows']
print('APROVADO: Categoria e Contato filtram além da primeira página e preservam o saldo.')

assert CardStatement.installment_label('recurring', 2, None, (2, None, 1)) == 'Fixa 2/∞'
rows=a['rows']+b['rows'];assert len({(x['kind'],x['id'],x['number']) for x in rows})==len(rows)
assert sum(x['cents'] for x in rows)==-(a['summary']['remaining_cents']+a['summary']['planned_cents'])
for planned in (False,True):
 first=CardStatement.build(d,1,'2026-11',include_planned=planned);second=CardStatement.build(d,1,'2026-11',200,include_planned=planned)
 all_rows=first['rows']+second['rows'];running=0
 for item in sorted(all_rows,key=lambda r:(r['day'],r['kind'],r['id'],r['number'],r['due'])):
  if item['state']=='Previsto' and not planned:assert item['balance_cents'] is None
  else:running+=item['cents'];assert item['balance_cents']==running
 assert running==-first['summary']['remaining_cents']-(first['summary']['planned_cents'] if planned else 0)
print('APROVADO: saldo integral com saldo inicial, pagamentos, créditos e compensações; previstos opcionais e paginação preservados.')
d.execute('INSERT INTO reversal_cancellations VALUES(1)');r=CardStatement.build(d,1,'2026-11');assert not any(x['kind']=='credit' for x in r['rows'])
print('APROVADO: fatura por competência, compra antiga, índice de parcela, resumo/componentes, crédito/pagamento/compensação e paginação além200.')

d.execute("UPDATE accounts SET cents=-6000 WHERE id=1")
r=CardStatement.build(d,1,'2026-11');assert r['unallocated_opening_cents']==1000
# Calendário realizado substitui o original, não soma duas vezes.
d.execute("INSERT INTO lifecycle_entries(id,expected_day,realized_day,description,cents,state,category_id,deleted) VALUES(999,'2026-10-01','2026-11-13','Realizada QA',77,2,NULL,0)")
d.execute('INSERT INTO card_purchases VALUES(999,1,999,1)')
d.execute("INSERT INTO card_installments VALUES(999,1,77,'2026-10-10','2026-11-20')")
d.execute('INSERT INTO card_realizations VALUES(999)')
d.execute("INSERT INTO card_realized_installments VALUES(999,1,77,'2026-11-10','2026-12-20')")
assert not any(x['id']==999 and x['kind']=='purchase' for x in CardStatement.build(d,1,'2026-11')['rows'])
assert any(x['id']==999 and x['cents']==-77 for x in CardStatement.build(d,1,'2026-12')['rows'])
print('APROVADO: dívida sem vencimento permanece explícita e realização substitui calendário original sem duplicar.')
