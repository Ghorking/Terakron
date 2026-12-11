"""Regression for duplicate installments in an explicitly expanded bank invoice."""
from pathlib import Path


fixture = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup = fixture.read_text(encoding='utf-8').split('    edit_card = dict(', 1)[0]
cases = r'''
    def add_existing(description, invoice, amount='43.25', **extra):
        data = dict(card_id=card,description=description,purchased='2026-05-04',
                    amount=amount,installments=1,realize=False,invoice_month=invoice,**extra)
        quote=post('/card-purchase-preview',200,request_key='qa-preview-'+invoice+description.replace(' ','-').replace('/','-'),**data)
        return post('/card-purchases',201,request_key='qa-save-'+invoice+description.replace(' ','-').replace('/','-'),
                    expected_signature=quote['signature'],**data)['purchase_id']

    standalone = add_existing('LOJA QA 3/4','2026-07')
    add_existing('LOJA QA 3/4','2026-08')
    add_existing('OUTRA LOJA QA 2/4','2026-06')
    add_existing('LOJA QA 2/4','2026-06','43.26')
    add_existing('LOJA QA 4/6','2026-08')

    def review(title='LOJA QA 1/4', *, mode='installment', invoice='2026-05', amount='43,25',
               count='4', first='1', extension='csv'):
        if extension == 'xlsx':
            data = payload('fatura-xp-qa', extension, [
                ('Data','Estabelecimento','Portador','Valor','Parcela'),
                ('04/05/2026', title, '', amount, '1 de 4'),
            ])
            options = dict(import_profile='card-xp')
        else:
            data = payload('fatura-de-qa', extension, [
                ('data','tipo','valor','descricao'), ('04/05/2026','despesa',amount,title),
            ])
            options = {}
        patch = dict(parcelas=count,parcela_inicial=first,modo_valor=mode)
        return post('/imports/preview',200,**data,default_card_id=card,default_invoice_month=invoice,
                    corrections=[{'line':2,'values':patch}],**options)

    def assert_known(result):
        row = result['rows'][0]
        assert not row['errors'] and row['invoice_due']=='2026-05-20',row
        assert row['duplicates']==[f'compra de cartão {standalone}, parcela 3/4 da fatura 20/07/2026'],row

    result = review()
    assert_known(result)
    assert_known(review('LOJA QA', extension='xlsx'))
    assert_known(review(mode='total',amount='173,01'))
    native_suggestion = payload('sugerir-parcela-xp-qa','xlsx',[
        ('Data','Estabelecimento','Portador','Valor','Parcela'),
        ('04/05/2026','LOJA QA','','43,25','2 de 5'),
        ('04/05/2026','ULTIMA PARCELA QA','','19,26','5/5'),
        ('04/05/2026','COMPRA AVULSA QA','','12,16','-'),
    ])
    hints=post('/imports/preview',200,**native_suggestion,default_card_id=card,
               default_invoice_month='2026-05',import_profile='card-xp')['rows']
    assert all(not row['errors'] and row['installments']==1 for row in hints),hints
    assert hints[0]['installment_hint']==dict(number=2,total=5),hints
    assert all('installment_hint' not in row for row in hints[1:]),hints
    assert 'installment_hint' not in review('LOJA QA',extension='xlsx')['rows'][0]
    assert not review(mode='total')['rows'][0]['duplicates']
    assert not review(count='1',first='1',mode='total')['rows'][0]['duplicates']
    assert not review(title='LOJA AMBIGUA QA 1/4')['rows'][0]['duplicates']
    refused=post('/imports/commit',400,preview_id=result['preview_id'],lines=[2],allow_duplicates=False)
    assert 'duplicatas' in refused['error'].casefold(),refused

    # Uma revisão concorrente na fatura futura precisa tornar a seleção anterior obsoleta.
    before = review('LOJA NOVA QA 1/4')
    assert not before['rows'][0]['duplicates'],before
    add_existing('LOJA NOVA QA 4/4','2026-08')
    post('/imports/commit',400,preview_id=before['preview_id'],lines=[2],allow_duplicates=False)
    after = review('LOJA NOVA QA 1/4')
    assert any('4/4 da fatura 20/08/2026' in label for label in after['rows'][0]['duplicates']),after
    allowed=post('/imports/commit',201,preview_id=after['preview_id'],lines=[2],allow_duplicates=True)
    assert allowed['count']==1,allowed

    batch=payload('futuras-no-mesmo-lote','csv',[
        ('data','tipo','valor','descricao','mes_fatura'),
        ('04/05/2026','despesa','22,32','LOJA NO MESMO LOTE QA 1/4','2026-05'),
        ('04/05/2026','despesa','22,32','LOJA NO MESMO LOTE QA 3/4','2026-07'),
    ])
    reviewed=post('/imports/preview',200,**batch,default_card_id=card,
                  corrections=[{'line':2,'values':dict(parcelas='4',parcela_inicial='1',modo_valor='installment')}])
    assert not reviewed['rows'][0]['duplicates'],reviewed
    assert reviewed['rows'][1]['duplicates']==['linha 2 do arquivo, parcela 3/4 da fatura 20/07/2026'],reviewed
    refused=post('/imports/commit',400,preview_id=reviewed['preview_id'],lines=[2,3],allow_duplicates=False)
    assert 'duplicatas' in refused['error'].casefold(),refused
    receipt=post('/imports/commit',201,preview_id=reviewed['preview_id'],lines=[3],allow_duplicates=False)
    assert [entry['line'] for entry in receipt['records']]==[3],receipt
    print('APROVADO: futuras por competência e no mesmo lote; seleção avulsa, corrida, aceite e marcador nativo do XP conferidos.')
'''
exec(compile(setup + cases, str(fixture), 'exec'))
