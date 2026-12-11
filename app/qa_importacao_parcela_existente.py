"""Uma fatura nativa deve sinalizar parcelas que já compõem uma compra."""
from pathlib import Path


fixture = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup = fixture.read_text(encoding='utf-8').split('    edit_card = dict(', 1)[0]
cases = r'''
    purchase = dict(card_id=card, description='LOJA ALFA QA', purchased='2026-05-04',
                    amount='75.00', installments=3, realize=True)
    quote = post('/card-purchase-preview', 200, request_key='parcela-existente-previa', **purchase)
    post('/card-purchases', 201, request_key='parcela-existente-compra',
         expected_signature=quote['signature'], **purchase)
    second, last = quote['allocations'][1:]

    def preview(description, invoice, amount='25,00', *, source='fatura-de-outro-arquivo'):
        rows = [('data','tipo','valor','descricao'), ('04/05/2026','despesa',amount,description)]
        return post('/imports/preview', 200, **payload(source, 'csv', rows),
                    default_card_id=card, default_invoice_month=invoice)

    correct = preview('LOJA ALFA QA 2/3', second['due'][:7])
    found = correct['rows'][0]
    assert found['invoice_due']==second['due'] and not found['errors'], found
    due_br = '/'.join(reversed(second['due'].split('-')))
    assert any('parcela 2/3 da fatura '+due_br in label for label in found['duplicates']), found
    refused = post('/imports/commit', 400, preview_id=correct['preview_id'], lines=[2], allow_duplicates=False)
    assert 'duplicatas' in refused['error'].casefold(), refused
    closing = preview('LOJA ALFA QA 3/3', last['due'][:7])['rows'][0]
    assert any('parcela 3/3' in label for label in closing['duplicates']), closing
    assert 'installment_hint' not in closing, closing
    for extension, marker in (('csv','2 de 3'), ('xlsx','02/03')):
        native_rows = [('Data','Estabelecimento','Portador','Valor','Parcela'),
                       ('04/05/2026','LOJA ALFA QA','','25,00',marker)]
        native = post('/imports/preview', 200, **payload('fatura-nativa-parcela', extension, native_rows),
                      default_card_id=card, default_invoice_month=second['due'][:7], import_profile='card-xp')
        row = native['rows'][0]
        assert not row['errors'] and any('parcela 2/3' in label for label in row['duplicates']), row

    # Uma semelhança parcial não é suficiente para provar que a parcela já existe.
    for description, invoice, amount in (
        ('LOJA ALFA QA 3/3', second['due'][:7], '25,00'),
        ('LOJA ALFA QA 2/3', last['due'][:7], '25,00'),
        ('LOJA ALFA QA 2/3', second['due'][:7], '25,01'),
        ('OUTRA LOJA QA 2/3', second['due'][:7], '25,00'),
        ('LOJA ALFA QA 2/4', second['due'][:7], '25,00'),
    ):
        row = preview(description, invoice, amount)['rows'][0]
        assert not row['errors'] and not row['duplicates'], row

    # O reconhecimento por valor total continua protegendo a compra inteira.
    original = preview('LOJA ALFA QA', second['due'][:7], '75,00')['rows'][0]
    assert original['duplicates'], original

    # Dia da compra idêntico, valor idêntico e parcela de outra fatura.
    prior = preview('ÓTICA QA 7/10','2026-08','33,20',source='fatura-otica')
    post('/imports/commit', 201, preview_id=prior['preview_id'], lines=[2], allow_duplicates=False)
    different_bill = preview('ÓTICA QA 8/10','2026-09','33,20',source='fatura-otica')['rows'][0]
    assert not different_bill['errors'] and not different_bill['duplicates'], different_bill
    same_text_new_bill = preview('ÓTICA QA 7/10','2026-09','33,20',source='fatura-otica')
    assert not same_text_new_bill['rows'][0]['duplicates'], same_text_new_bill
    post('/imports/commit', 201, preview_id=same_text_new_bill['preview_id'], lines=[2], allow_duplicates=False)
    repeat = preview('ÓTICA QA 7/10','2026-09','33,20',source='fatura-otica')['rows'][0]
    assert len([label for label in repeat['duplicates'] if label.startswith('compra de cartão')])==1, repeat
    assert len([label for label in repeat['duplicates'] if label.startswith('registro')])==1, repeat
    # Descrição diferente, mesma fatura e mesmo valor: ainda pede conferência.
    suspected = preview('OUTRO TEXTO DA ÓTICA','2026-09','33,20')['rows'][0]
    assert any(label.startswith('compra de cartão') for label in suspected['duplicates']), suspected
    intentional = preview('ÓTICA QA 7/10','2026-09','33,20',source='fatura-otica')
    assert intentional['rows'][0]['duplicates'] and not intentional['rows'][0]['errors'], intentional
    received = post('/imports/commit', 201, preview_id=intentional['preview_id'], lines=[2], allow_duplicates=True)
    assert received['count']==1, received

    rows = [('data','tipo','valor','descricao','id_externo'),
            ('04/05/2026','despesa','13,20','COMPRA COM ID QA','id-fixo-qa')]
    upload = payload('fatura-id-estavel','csv',rows)
    first = post('/imports/preview', 200, **upload, default_card_id=card, default_invoice_month='2026-08')
    post('/imports/commit', 201, preview_id=first['preview_id'], lines=[2], allow_duplicates=False)
    blocked = post('/imports/preview', 200, **upload, default_card_id=card, default_invoice_month='2026-09')['rows'][0]
    assert blocked['errors'] and 'ID externo' in ' '.join(blocked['errors']), blocked
    print('APROVADO: parcela existente sinalizada por dia, fatura, valor e número; última parcela protegida e regra anterior preservada.')
    print('APROVADO: possíveis duplicatas restritas à fatura; mesmo texto em outro mês aceito e ID externo ainda bloqueado.')
'''
exec(compile(setup + cases, str(fixture), 'exec'))
