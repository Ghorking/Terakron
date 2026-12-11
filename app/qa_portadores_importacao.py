"""HTTP regression for two cards in an isolated encrypted workspace."""
from pathlib import Path

reference = Path(__file__).parent / 'qa_importacao_nativa_20261124.py'
setup = reference.read_text(encoding='utf-8').split("    edit_card = dict(",1)[0]
cases = '''
    card_two_data = card_data | {'request_key':'second-card-holder-qa','name':'Cartão Dois QA'}
    second_quote = post('/card-preview',200,**card_two_data)
    second_card = post('/cards',201,**(card_two_data | {'expected_signature':second_quote['signature']}))['card_id']
    initial_two = request(workspace+f'/card-members/{second_card}',200)[0][0]
    assert initial_two['name']=='Titular' and initial_two['kind']=='main'
    same_name=dict(name='Pessoa Fictícia QA',kind='main',active=True,expected_revision=0)
    first = post('/card-member-save',201,request_key='nomear-titular-um-qa',card_id=card,**same_name)
    full='PESSOA FICTÍCIA QA'
    def test_invoice(owner, description, amount='17,32'):
        return payload('bradesco-titular','xlsx',[
          ('Fatura',),
          (owner+' - 9001',),
          ('Data','Histórico','','Valor (US$)','Valor (R$)'),
          ('05/01',description,'','0,00',amount),
        ]) | {'import_profile':'card-bradesco','default_card_id':second_card,'default_invoice_month':'2026-01'}

    bank_before=request(workspace+'/accounts',200)[0][0]['cents']
    with_wrong_card=post('/imports/preview',200,**test_invoice(full,'Compra de outro cartão QA'))
    blocked=with_wrong_card['rows'][0]
    assert blocked['error_field']=='member_id' and 'outro cartão' in blocked['errors'][0],blocked

    purchase_without_holder=post('/imports/preview',200,**(test_invoice(full,'Compra anterior QA')| {
        'corrections':[{'line':4,'values':{'cartao':''}}]}))
    assert not purchase_without_holder['rows'][0]['errors']
    first_receipt=post('/imports/commit',201,preview_id=purchase_without_holder['preview_id'],lines=[4],
                       allow_duplicates=False)
    assert len(first_receipt['records'])==1

    named = post('/card-member-save',201,request_key='nomear-titular-dois-qa',card_id=second_card,**same_name)
    assert named['member_id']==initial_two['id'] and named['member_id']!=first['member_id']
    refused = post('/card-member-save',400,request_key='trocar-titular-sem-editar-qa',card_id=second_card,
                   **(same_name|{'name':'Outras Pessoas QA'}))
    assert refused['field']=='name' and 'Use Editar' in refused['error']
    duplicate = post('/card-member-save',400,request_key='portador-duplicado-qa',card_id=second_card,
                     **(same_name|{'name':'PESSOA FICTÍCIA QA','kind':'dependent'}))
    assert duplicate['field']=='name' and 'neste cartão' in duplicate['error']

    exact=post('/imports/preview',200,**test_invoice('PESSOA   FICTÍCIA QA','Compra com nome completo QA','21,32'))
    assert not exact['rows'][0]['errors'],exact['rows'][0]
    post('/imports/commit',201,preview_id=exact['preview_id'],lines=[4],allow_duplicates=False)

    short=test_invoice('PESSOA','Compra com nome abreviado QA','31,32')
    abbreviated=post('/imports/preview',200,**short)['rows'][0]
    assert abbreviated['error_field']=='member_id' and 'Se for “Pessoa Fictícia QA”' in abbreviated['errors'][0],abbreviated
    corrected=post('/imports/preview',200,**(short|{'corrections':[{'line':4,'values':{'cartao':full}}]}))
    assert not corrected['rows'][0]['errors'],corrected['rows'][0]
    post('/imports/commit',201,preview_id=corrected['preview_id'],lines=[4],allow_duplicates=False)

    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,_):
        purchase_members=db.execute('SELECT m.member_id FROM card_purchases p JOIN card_purchase_members m ON m.purchase_id=p.id WHERE p.card_id=?',
                                    (second_card,)).fetchall()
    assert purchase_members==[(named['member_id'],)]*3,purchase_members
    assert request(workspace+'/accounts',200)[0][0]['cents']==bank_before
    unchanged=request(workspace+f'/card-members/{card}',200)[0]
    assert len(unchanged)==1 and unchanged[0]['name']==same_name['name'] and unchanged[0]['id']==first['member_id']
    holder=post('/card-member-save',201,request_key='nomear-dependente-export-qa',card_id=second_card,
        kind='dependent',name='Pessoa Dependente QA',expected_revision=0,active=True)
    post('/card-member-save',201,request_key='criar-nome-curto-qa',card_id=second_card,
        kind='dependent',name='Nádia',expected_revision=0,active=True)
    expanded_holder=post('/imports/preview',200,**test_invoice('NADIA MPP RODRIGUES','Compra de portador abreviado QA'))['rows'][0]
    assert expanded_holder['error_field']=='member_id' and 'Se for “Nádia”' in expanded_holder['errors'][0],expanded_holder
    contact=post('/contacts',201,request_key='criar-contato-export-qa',name='Loja QA')
    method=next(item['id'] for item in request(workspace+'/payment-methods',200)[0] if item['name']=='Pix')
    purchase=dict(card_id=second_card,description='Compra do dependente QA',purchased='2026-01-05',
        amount='38,62',installments=1,invoice_month='2026-01',realize=False,member_id=holder['member_id'],
        contact_id=contact['id'],payment_method_id=method)
    quote=post('/card-purchase-preview',200,request_key='prever-compra-dependente-qa',**purchase)
    pid=post('/card-purchases',201,request_key='salvar-compra-dependente-qa',expected_signature=quote['signature'],**purchase)['purchase_id']
    details=lambda:request(workspace+f'/card-purchase/{pid}',200)[0]['entry']
    realization=dict(request_key='realizar-compra-dependente-qa',purchase_id=pid,
        expected_revision=details()['revision'],realized_day='2026-01-06')
    preview=post('/card-realization-preview',200,**realization)
    post('/card-realizations',201,expected_signature=preview['signature'],**realization)
    post('/card-conference',201,request_key='conciliar-compra-dependente-qa',purchase_id=pid,
        expected_revision=details()['revision'],reconciled=True,day='2026-01-07',reason='Conferência QA')
    for extension in ('csv','xlsx'):
        exported=request(workspace+f'/card-export/{second_card}',200,raw=True,query='format='+extension)[0]
        reviewed=post('/imports/preview',200,filename='cartao-exportado.'+extension,
            source='cartao-exportado-renomeado-'+extension,content=b64encode(exported).decode(),default_card_id=second_card)
        line=next(item for item in reviewed['rows'] if item['raw']['descricao']==purchase['description'])
        assert not line['errors'] and line['duplicates'],line
        assert line['card_id']==second_card and line['raw']['cartao']=='Pessoa Dependente QA',line
        assert line['contact']=='Loja QA',line
        assert line['method']=='Pix' and line['raw']['meio']=='Pix',line
        from interchange_states import day
        assert line['day']=='2026-01-06' and line['requires_reconciliation'],line
        assert day(line['raw']['data_prevista'],'a data prevista')=='2026-01-05'
        assert day(line['raw']['data_conferencia'],'a data de conferência')=='2026-01-07'
    assert request(workspace+'/accounts',200)[0][0]['cents']==bank_before
    print('APROVADO: exportação detalhada CSV/XLSX conserva o portador da compra e detecta duplicidade após renomear a origem.')
print('APROVADO: titulares homônimos em cartões diferentes, escopo Bradesco, revisão, pagamentos e vínculos existentes.')
'''
exec(compile(setup+cases,str(reference),'exec'))
