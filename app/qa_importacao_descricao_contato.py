"""API test for the opt-in proposal, with fictitious data and no browser layout dependencies."""
from pathlib import Path


reference = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup = reference.read_text(encoding='utf-8').split('    edit_card = dict(', 1)[0]
cases = r'''
    from unittest.mock import patch
    from beta_writes import BoundAccounts

    registered=post('/contacts',201,request_key='descricao-contato-existente',name='Livraria QA')['id']
    reused=post('/contacts',201,request_key='descricao-contato-reutilizado',name='Mercado QA')['id']
    archived=post('/contacts',201,request_key='descricao-contato-arquivado',name='Antigo QA')['id']
    post('/contact-archive',200,request_key='descricao-contato-arquivar',contact_id=archived,archived=True)
    rows=[
        ('Data','Descrição','Tipo','Valor','Conta','Contato','Status'),
        ('03/10/2026','MERCADO QA','Despesa','48,90','Banco QA','','Realizado'),
        ('04/10/2026','Padaria QA','Despesa','25,00','Banco QA','','Realizado'),
        ('04/10/2026','padaria qa','Despesa','17,00','Banco QA','','Realizado'),
        ('05/10/2026','Compra de livros','Despesa','63,00','Banco QA','Livraria QA','Realizado'),
        ('06/10/2026','Fornecedor ignorado QA','Despesa','9,00','Banco QA','','Realizado'),
        ('07/10/2026','Fornecedor removido QA','Despesa','7,00','Banco QA','','Realizado'),
        ('08/10/2026','Antigo QA','Despesa','5,00','Banco QA','','Realizado'),
    ]
    source=payload('descricao-contato','csv',rows)
    def contacts():
        return {item['name']:item['id'] for item in request(workspace+'/contacts',200)[0]}

    off=post('/imports/preview',200,**source)
    assert [row['contact'] for row in off['rows']]==['','','','Livraria QA','','',''],off
    on=post('/imports/preview',200,**source,description_as_contact=True,
            previous_preview=off['preview_id'],corrections=[dict(line=7,values={'pessoa':''})])
    assert [row['contact'] for row in on['rows']]==[
        'Mercado QA','Padaria QA','padaria qa','Livraria QA','Fornecedor ignorado QA','',''], on
    assert not any(row['errors'] for row in on['rows']),on
    assert on['rows'][1]['raw']['pessoa']=='Padaria QA'
    assert contacts()=={'Livraria QA':registered,'Mercado QA':reused,'Antigo QA':archived}
    command=dict(preview_id=on['preview_id'],lines=[2,3,4,5,7,8],allow_duplicates=False)
    original = BoundAccounts.add_movement
    def fail_after_new_contact(self, data):
        if data.get('description')=='padaria qa':
            raise ValueError('Falha fictícia no lote')
        return original(self,data)
    with patch.object(BoundAccounts,'add_movement',fail_after_new_contact):
        post('/imports/commit',400,**command)
    assert set(contacts())=={'Livraria QA','Mercado QA','Antigo QA'}
    assert 'Padaria QA' not in contacts()

    receipt=post('/imports/commit',201,**command)
    assert post('/imports/commit',201,**command)==receipt
    catalog=contacts()
    assert set(catalog)=={'Livraria QA','Mercado QA','Antigo QA','Padaria QA'},catalog
    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,_):
        recorded=dict(db.execute('SELECT description,contact_id FROM movements WHERE description IN (?,?,?,?,?,?)',
            ('MERCADO QA','Padaria QA','padaria qa','Compra de livros','Fornecedor removido QA','Antigo QA')))
    assert recorded=={'MERCADO QA':reused,'Padaria QA':catalog['Padaria QA'],'padaria qa':catalog['Padaria QA'],
                      'Compra de livros':registered,'Fornecedor removido QA':None,'Antigo QA':None}, recorded

    purchase_file=payload('descricao-contato-cartao','csv',[
        ('Data','Descrição','Tipo','Valor','Status'),
        ('06/10/2026','Restaurante cartão QA','Despesa','67,50','Realizado'),
    ])
    purchase_options=dict(purchase_file,description_as_contact=True,default_card_id=card,default_invoice_month='2026-10')
    purchase_preview=post('/imports/preview',200,**purchase_options)
    assert purchase_preview['rows'][0]['contact']=='Restaurante cartão QA',purchase_preview
    assert 'Restaurante cartão QA' not in contacts()
    rechecked=post('/imports/preview',200,**purchase_options,previous_preview=purchase_preview['preview_id'],
                   corrections=[dict(line=2,values={'pessoa':'Restaurante revisto QA'})])
    assert rechecked['rows'][0]['contact']=='Restaurante revisto QA',rechecked
    saved=post('/imports/commit',201,preview_id=rechecked['preview_id'],lines=[2],allow_duplicates=False)
    pid=saved['records'][0]['purchase_id']
    assert 'Restaurante cartão QA' not in contacts()
    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,_):
        link=db.execute("""SELECT c.name FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
                         JOIN contacts c ON c.id=e.contact_id WHERE p.id=?""",(pid,)).fetchone()
    assert link==('Restaurante revisto QA',),link
    print('APROVADO: descrição opcional como contato, preservação do contato do arquivo, deduplicação, seleção, reenvio e rollback.')
'''
exec(compile(setup + cases, str(reference) + '+contato-descricao', 'exec'))
