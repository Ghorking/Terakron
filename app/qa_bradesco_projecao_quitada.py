"""Reproduz importação e quitação de uma fatura com compras ainda previstas."""
from pathlib import Path


reference=Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup=reference.read_text(encoding='utf-8').split('    edit_card = dict(',1)[0]
cases='''
    def projection(month):
        statement=request(workspace+'/statement/'+month,200,query=f'account_id={bank}')[0]
        forecast=[row for row in statement['rows'] if row.get('projected_invoice')]
        return statement,forecast

    def price(month, amount):
        _, rows=projection(month)
        assert [r['cents'] for r in rows] == amount,rows

    def plan(month, amount, label):
        purchase=dict(card_id=card,description=label,purchased=month+'-05',amount=amount,installments=1,realize=False)
        quoted=post('/card-purchase-preview',200,request_key='prever-'+month,**purchase)
        return post('/card-purchases',201,request_key='salvar-'+month,expected_signature=quoted['signature'],**purchase)

    def pay(key,amount):
        payment=dict(request_key=key,card_id=card,source_id=bank,day='2026-02-20',invoice_due='2026-02-20',amount=amount)
        quote=post('/card-payment-preview',200,**payment)
        return post('/card-payments',201,expected_signature=quote['signature'],**payment)

    post('/movements',201,request_key='saldo-projecao-qa',kind='income',account_id=bank,
         description='Receita inicial QA',day='2026-01-03',amount='10000')
    card_edit=dict(card_id=card,name='Cartão QA',payment_account_id=bank,limit='20000',
                   closing_day=10,due_day=20,closing_policy='next')
    edit_quote=post('/card-edit-preview',200,request_key='editar-cartao-projecao-qa',**card_edit)
    post('/card-edit',200,request_key='salvar-cartao-projecao-qa',expected_signature=edit_quote['signature'],**card_edit)
    plan('2026-02','61.48','Previsão não conferida')
    price('2026-02',[-6148])

    rows=[
        ('Situação da Fatura: PAGO',),('TITULAR - 9001',),
        ('Data','Histórico','','Valor (US$)','Valor (R$)'),
        ('05/02','Compras da fatura','','0,00','6.870,25'),
        ('Total da fatura em Real:','','','','6.870,25'),
    ]
    preview=post('/imports/preview',200,**payload('fatura-fev-projecao','xlsx',rows),
                 default_card_id=card,default_invoice_month='2026-02',import_profile='card-bradesco')
    assert not preview['rows'][0]['errors'],preview
    preview_line=preview['rows'][0]['line']
    post('/imports/commit',201,preview_id=preview['preview_id'],lines=[preview_line],allow_duplicates=False)
    price('2026-02',[-693173])

    pay('projecao-pagar-parcial-qa','1000')
    price('2026-02',[-593173])
    last=pay('projecao-pagar-integral-qa','5870.25')
    statement,forecast=projection('2026-02')
    assert not forecast,forecast
    assert statement['projection']['net']==0,statement['projection']
    assert statement['summary']['transfer_out']==687025,statement['summary']
    query=request(workspace+f'/card-invoices/{card}',200)[0]
    february=next(row for row in query['invoices'] if row['due']=='2026-02-20')
    assert (february['remaining_cents'],february['planned_cents'],february['payment_status'])==(0,6148,'paid'),february

    quote=post('/card-payment-cancel-preview',200,request_key='cancelar-projecao-previa-qa',payment_id=last['payment_id'])
    post('/card-payment-cancel',200,request_key='cancelar-projecao-qa',payment_id=last['payment_id'],
         reason='Cancelar a última baixa no teste',expected_signature=quote['signature'],confirm_limit_exceeded=True)
    price('2026-02',[-593173])

    # Compra prevista de outra competência continua no extrato correspondente.
    plan('2026-12','25.00','Previsão de outra fatura')
    price('2026-12',[-2500])
    print('APROVADO: importação atualiza projeção; quitação elimina sobra projetada; parcial e cancelamento preservados.')
'''
exec(compile(setup+cases,str(reference)+'+projecao_quitada','exec'))
