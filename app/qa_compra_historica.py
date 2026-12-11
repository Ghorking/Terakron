"""Verify old purchases with opening debt through the normal card service."""
from pathlib import Path

reference=Path(__file__).parent/'qa_importacao_nativa_20261124.py'
setup=reference.read_text(encoding='utf-8').split('    edit_card = dict(',1)[0]
cases='''
    def card_for_historical(name, opening_due, key, balance='-200'):
        payload = card_data | {'name':name, 'request_key':key,'initial_balance':balance,
                               'initial_day':'2026-06-01','opening_due':opening_due}
        quote = post('/card-preview',200,**payload)
        return post('/cards',201,**(payload | {'expected_signature':quote['signature']}))['card_id']

    historical=card_for_historical('Histórico aprovado QA','2026-06-20','historico-vencimento-qa')
    missing_due=card_for_historical('Histórico sem vencimento QA','','historico-sem-vencimento-qa')
    credit_balance=card_for_historical('Histórico com crédito QA','','historico-com-credito-qa','200')
    facts=dict(card_id=historical,description='Compra iniciada antes do cadastro QA',purchased='2026-04-05',
               amount='500',installments=5,first_installment=4,realize=True,invoice_month='2026-07')
    def preview_purchase(payload,status=200):
        return post('/card-purchase-preview',status,request_key='preview-qa-historico',**payload)

    def verify_error(response,card_name,field,detail):
        assert response['field']==field,response
        assert all(text in response['error'] for text in (card_name,'05/04/2026','01/06/2026',detail)),response

    no_invoice=preview_purchase(facts | {'invoice_month':''},400)
    verify_error(no_invoice,'Histórico aprovado QA','purchased','primeira parcela em aberto')
    too_early=preview_purchase(facts | {'invoice_month':'2026-06'},400)
    verify_error(too_early,'Histórico aprovado QA','invoice_month','posterior às faturas')
    cannot_classify=preview_purchase(facts | {'card_id':missing_due},400)
    verify_error(cannot_classify,'Histórico sem vencimento QA','invoice_month','Distribua a dívida inicial')
    single_without_debt=preview_purchase(facts | {'card_id':credit_balance,'installments':1,'first_installment':1},400)
    verify_error(single_without_debt,'Histórico com crédito QA','invoice_month','sem dívida inicial')

    bank_start=request(workspace+'/accounts',200)[0][0]['cents']
    quote=preview_purchase(facts)
    assert [(a['display_number'],a['due'],a['cents']) for a in quote['allocations']]==[
        (4,'2026-07-20',10000),(5,'2026-08-20',10000)],quote
    assert quote['projected_balance_cents']==-40000
    single=preview_purchase(facts | {'installments':1,'first_installment':1,'amount':'40'})
    assert single['allocations'][0]['due']=='2026-07-20' and single['allocations'][0]['cents']==4000,single
    command=facts|dict(request_key='compra-historica-qa',expected_signature=quote['signature'])
    saved=post('/card-purchases',201,**command)
    assert post('/card-purchases',201,**command)==saved
    pid=saved['purchase_id']
    row=request(workspace+f'/card-purchase/{pid}',200)[0]
    assert row['entry']['realized_day']=='2026-04-05' and row['entry']['cents']==20000,row['entry']
    report=request(workspace+f'/card-invoices/{historical}',200)[0]
    actual={i['due']:(i['opening_cents'],i['purchase_cents']) for i in report['invoices']}
    assert actual['2026-06-20']==(20000,0) and actual['2026-07-20']==(0,10000) and actual['2026-08-20']==(0,10000),actual
    assert request(workspace+'/accounts',200)[0][0]['cents']==bank_start
    for extension in ('csv','xlsx'):
        attachment=request(workspace+f'/card-export/{historical}',200,query='format='+extension,raw=True)[0]
        reimported=post('/imports/preview',200,filename='compra-historica-renomeada.'+extension,source='novo-arquivo-'+extension,
            content=b64encode(attachment).decode(),default_card_id=historical)
        duplicate=reimported['rows'][0]
        assert not duplicate['errors'] and any('compra de cartão' in match for match in duplicate['duplicates']),duplicate
        rejection=post('/imports/commit',400,preview_id=reimported['preview_id'],lines=[duplicate['line']],allow_duplicates=False)
        assert 'duplicat' in rejection['error'],rejection

    revision=dict(request_key='editar-historico-qa',purchase_id=pid,expected_revision=row['entry']['revision'],
        state='confirmed',description='Compra histórica revista QA',day='2026-04-05',amount='500',
        installments=5,first_installment=4,category_id=None,invoice_month='2026-07')
    blocked_edit=post('/card-purchase-edit-preview',400,**(revision|{'invoice_month':'2026-06'}))
    verify_error(blocked_edit,'Histórico aprovado QA','invoice_month','posterior às faturas')
    assert request(workspace+f'/card-purchase/{pid}',200)[0]==row
    edited=post('/card-purchase-edit-preview',200,**revision)
    assert not edited['calendar_changed'],edited
    post('/card-purchase-edit',200,**(revision|{'expected_signature':edited['signature'],'confirm_limit_exceeded':False}))
    card_edit=dict(request_key='abertura-incompativel-qa',card_id=historical,name='Histórico aprovado QA',limit='1500',
        initial_day='2026-07-01',payment_account_id=bank,closing_day=10,due_day=20,closing_policy='next')
    bad_opening=post('/card-edit-preview',400,**card_edit)
    assert bad_opening['field']=='initial_day',bad_opening

    future=dict(card_id=card,description='Compra prevista com calendário preservado QA',purchased='2026-09-05',
        amount='80',installments=2,first_installment=1,realize=False,invoice_month='2026-10')
    selected=preview_purchase(future)
    planned=post('/card-purchases',201,**(future|dict(request_key='calendario-previsto-qa',expected_signature=selected['signature'])))
    planned_id=planned['purchase_id']
    original=request(workspace+f'/card-purchase/{planned_id}',200)[0]
    card_settings=dict(request_key='vencimento-alterado-qa',card_id=card,name='Cartão QA',limit='1234,56',
        payment_account_id=bank,closing_day=10,due_day=25,closing_policy='next')
    settings_quote=post('/card-edit-preview',200,**card_settings)
    post('/card-edit',200,**(card_settings|dict(expected_signature=settings_quote['signature'])))
    realize=dict(purchase_id=planned_id,expected_revision=original['entry']['revision'],realized_day=future['purchased'])
    realize_quote=post('/card-realization-preview',200,request_key='realizar-prever-calendario-qa',**realize)
    assert not realize_quote['calendar_changed'] and realize_quote['allocations']==original['allocations'],realize_quote
    post('/card-realizations',201,request_key='realizar-persistir-calendario-qa',**realize,
         expected_signature=realize_quote['signature'])
    realized_entry=request(workspace+f'/card-purchase/{planned_id}',200)[0]
    assert realized_entry['entry']['realized_day']==future['purchased'] and realized_entry['allocations']==original['allocations']
    subsequent=preview_purchase(future|dict(description='Nova compra QA',purchased='2026-10-05'))
    assert subsequent['allocations'][0]['due']=='2026-10-25',subsequent
    for extension in ('csv','xlsx'):
        attachment=request(workspace+f'/card-export/{historical}',200,query='layout=spreadsheet&format='+extension,raw=True)[0]
        split=post('/imports/preview',200,filename='parcelas-renomeadas.'+extension,source='split-historico-'+extension,
            content=b64encode(attachment).decode(),default_card_id=historical)
        assert len(split['rows'])==2,split
        assert all(not item['errors'] and any('parcela' in label for label in item['duplicates']) for item in split['rows']),split
        rejected=post('/imports/commit',400,preview_id=split['preview_id'],lines=[item['line'] for item in split['rows']],allow_duplicates=False)
        assert 'duplicat' in rejected['error'],rejected
print('APROVADO: compra histórica preservada, parcelas restantes sem sobreposição, edição e limite protegidos, banco intacto.')
'''
exec(compile(setup+cases,str(reference)+'+historico','exec'))
