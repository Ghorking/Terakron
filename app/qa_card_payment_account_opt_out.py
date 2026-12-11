"""Valida ausência de conta padrão sem apagar a fatura ou pagamentos existentes."""
from pathlib import Path


reference=Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup=reference.read_text(encoding='utf-8').split('    edit_card = dict(',1)[0]
cases='''
    alternate=post('/accounts',201,request_key='conta-alternativa-vinculo-qa',
                   name='Conta alternativa QA',amount='500',initial_day='2025-01-01',
                   account_type='checking')['id']

    def move_default(account_id,key):
        data=dict(card_id=card,name='Cartão QA',payment_account_id=account_id,limit='1234.56',
                  closing_day=10,due_day=20,closing_policy='next')
        quote=post('/card-edit-preview',200,request_key=key+'-previa',**data)
        assert quote['fields']['payment_account_id']==(account_id or None),quote
        return post('/card-edit',200,request_key=key,expected_signature=quote['signature'],**data)

    def projected(month, account_id=None):
        query=f'account_id={account_id}' if account_id else ''
        statement=request(workspace+'/statement/'+month,200,query=query)[0]
        return [(r['account_id'],r['cents']) for r in statement['rows'] if r.get('projected_invoice')]

    def purchase(month,quantity):
        data=dict(card_id=card,description='Compra QA '+month,purchased=month+'-05',
                  amount=quantity,installments=1,realize=True)
        preview=post('/card-purchase-preview',200,request_key='compra-qa-previa-'+month,**data)
        post('/card-purchases',201,request_key='compra-qa-'+month,expected_signature=preview['signature'],**data)

    def payment(month,source,quantity):
        return dict(card_id=card,source_id=source,invoice_due=month+'-20',day=month+'-20',amount=quantity)

    purchase('2026-08','100')
    paid=payment('2026-08',bank,'100')
    quote=post('/card-payment-preview',200,request_key='pagar-vinculo-previa-qa',**paid)
    post('/card-payments',201,request_key='pagar-vinculo-qa',expected_signature=quote['signature'],**paid)
    previous=request(workspace+'/statement/2026-08',200,query=f'account_id={bank}')[0]['summary']

    purchase('2026-09','150')
    purchase('2026-10','85')
    plan=dict(card_id=card,invoice_due='2026-10-20',state='closed',reason='Previsão alternativa QA',
              payment_mode='planned',payment=dict(source_id=alternate,day='2026-10-21',amount='50'))
    quote=post('/card-invoice-close-preview',200,request_key='fechar-vinculo-previa-qa',**plan)
    post('/card-invoice-close',201,request_key='fechar-vinculo-qa',expected_signature=quote['signature'],**plan)
    assert projected('2026-09')==[(bank,-15000)]
    assert sorted(projected('2026-10'))==[(bank,-3500),(alternate,-5000)]

    move_default(0,'tirar-vinculo-qa')
    cards=request(workspace+'/cards',200)[0]
    assert cards[0]['payment_account_id'] is None,cards
    assert projected('2026-09')==[] and projected('2026-09',bank)==[]
    assert projected('2026-10')==[(alternate,-5000)]
    assert request(workspace+'/statement/2026-08',200,query=f'account_id={bank}')[0]['summary']==previous
    invoices=request(workspace+f'/card-invoices/{card}',200)[0]
    assert invoices['payment_account_id'] is None and any(r['remaining_cents']==15000 for r in invoices['invoices'])

    invalid=post('/card-payment-preview',400,request_key='conta-necessaria-qa',**payment('2026-09',0,'50'))
    assert 'conta' in invalid['error'].lower() or invalid['code']=='201',invalid
    another=payment('2026-09',alternate,'50')
    quote=post('/card-payment-preview',200,request_key='pagar-alternativa-previa-qa',**another)
    post('/card-payments',201,request_key='pagar-alternativa-qa',expected_signature=quote['signature'],**another)
    assert projected('2026-09')==[]
    move_default(alternate,'voltar-vinculo-qa')
    assert projected('2026-09')==[(alternate,-10000)]
    assert request(workspace+'/cards',200)[0][0]['payment_account_id']==alternate
    print('APROVADO: sem vínculo mantém a fatura, requer conta de débito e preserva pagamento e plano anteriores.')
'''
exec(compile(setup+cases,str(reference)+'+conta_opcional','exec'))
