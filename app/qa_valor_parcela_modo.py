"""Card purchase amounts through the import and edit HTTP paths."""
from pathlib import Path

fixture = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup = fixture.read_text(encoding='utf-8').split('    edit_card = dict(', 1)[0]
cases = r'''
    rows = [('data','descricao','tipo','valor','estado'),
            ('04/05/2026','COMPRA PARA REVISÃO QA','despesa','24,90','realizado')]
    upload = payload('modo-valor-parcela-qa','csv',rows)
    corrections = {'parcelas':'12','parcela_inicial':'7'}

    def preview(values, **destination):
        return post('/imports/preview',200,**upload,
                    corrections=[{'line':2,'values':values}],**destination)

    context = dict(default_card_id=card,default_invoice_month='2026-05')
    prior = preview(corrections,**context)['rows'][0]
    assert not prior['errors'] and prior['cents']==2490 and prior['card_committed_cents']==1242, prior
    for mode, count, amount, field in (
        ('unknown','12','24,90','amount_mode'),
        ('installment','1','24,90','installments'),
        ('installment','12','999999999,99','amount'),
    ):
        bad = preview(dict(corrections,modo_valor=mode,parcelas=count,valor=amount),**context)['rows'][0]
        assert bad['errors'] and bad['error_field']==field,bad
    bad = preview(dict(corrections,modo_valor='installment'),default_account_id=bank)['rows'][0]
    assert bad['errors'] and bad['error_field']=='amount_mode',bad

    imported = preview(dict(corrections,modo_valor='installment'),**context)
    row = imported['rows'][0]
    assert not row['errors'] and row['cents']==29880 and row['card_committed_cents']==14940,row
    assert row['raw']['valor']=='24,90' and row['raw']['modo_valor']=='installment',row
    receipt = post('/imports/commit',201,preview_id=imported['preview_id'],lines=[2],allow_duplicates=False)
    purchase_id = receipt['records'][0]['purchase_id']
    from card_purchases import CardPurchases
    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,ctx):
        assert db.execute('SELECT original_cents, first_number, total_count FROM card_purchase_terms WHERE purchase_id=?',
                          (purchase_id,)).fetchone()==(29880,7,12)

    edit = dict(request_key='modo-valor-edicao-qa',purchase_id=purchase_id,expected_revision=1,
                day='2026-05-04',invoice_month='2026-05',state='confirmed',amount='26,10',
                description='COMPRA REVISADA QA',installments=12,first_installment=7)
    legacy = post('/card-purchase-edit-preview',200,**edit)
    assert sum(line['cents'] for line in legacy['allocations'])==1302,legacy
    invalid = post('/card-purchase-edit-preview',400,**edit,amount_mode='unknown')
    assert 'total da compra ou valor de cada parcela' in invalid['error'],invalid
    edited = post('/card-purchase-edit-preview',200,**edit,amount_mode='installment')
    assert [line['cents'] for line in edited['allocations']]==[2610]*6,edited
    saved = post('/card-purchase-edit',200,**edit,amount_mode='installment',
                 expected_signature=edited['signature'],confirm_limit_exceeded=False,remember_template=True)
    from card_terms import CardTerms
    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,ctx):
        assert CardTerms.get(db,purchase_id)==dict(first_installment=7,installment_total=12,original_cents=31320)
        template=json.loads(db.execute('SELECT payload FROM entry_templates WHERE id=?',(saved['template_id'],)).fetchone()[0])
        assert template['amount']=='313.20' and template['card_id']==card,template

    pending_rows = [('data','descricao','tipo','valor','estado'),
                    ('04/05/2026','OUTRA ASSINATURA QA 7/12','despesa','31,40','realizado')]
    pending_upload = payload('modo-valor-parcela-unica-qa','csv',pending_rows)
    single = post('/imports/preview',200,**pending_upload,**context)
    post('/imports/commit',201,preview_id=single['preview_id'],lines=[2],allow_duplicates=False)
    expanded = post('/imports/preview',200,**pending_upload,**context,
                    corrections=[{'line':2,'values':dict(corrections,modo_valor='installment')}])
    assert expanded['rows'][0]['duplicates'] and not expanded['rows'][0]['errors'],expanded
    post('/imports/commit',400,preview_id=expanded['preview_id'],lines=[2],allow_duplicates=False)
    print('APROVADO: valor por parcela e valor total em compras importadas e editadas; centavos, parcela inicial e persistência conferidos.')
'''
exec(compile(setup + cases, str(fixture), 'exec'))
