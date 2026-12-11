from unittest.mock import patch
from option_exercise_reference import inspect_row, describe, official_records, ExerciseReviewRequired
from investment_notes import prepare_note_list

day='2026-03-20'
row='1-BOVESPA V EXERC OPC COMPRA 03/26 BBASC223E ON @ 500 21,98 10.990,00 C'
result=inspect_row(row,day)
assert (result['option'],result['underlying'],result['quantity'],result['gross_cents'],result['kind'])==('BBASC223','BBAS3',500,1099000,'CALL')
assert 'Venda de 500 BBAS3 a R$ 21,98' in describe(row,day)
assert 'Compra de 500 BBAS3' in describe(row.replace('V EXERC','C EXERC')[:-1]+'D',day)
for bad in [row.replace('V EXERC','C EXERC'),row.replace('03/26','04/26'),row.replace('COMPRA','VENDA'),row.replace('10.990,00','10.990,01'),row.replace('21,98','22,00').replace('10.990,00','11.000,00')]:
    assert 'underlying' not in inspect_row(bad,day)
assert 'underlying' not in inspect_row(row,'2026-03-19')
assert not official_records('../2026-03-20')
with patch('investment_notes.extract_note_document',return_value=('digest',['fake'])), patch('investment_notes.group_xp_note_pages',return_value=[(('QA',day),['fake'])]),patch('investment_notes.prepare_note_pages',side_effect=ExerciseReviewRequired('Exercício pendente')),patch('note_ai_repair.candidates',side_effect=AssertionError('IA acionada')):
    reply=prepare_note_list('qa',1,'fake','qa')[0]
    assert reply['error'] and not reply['ai_available'] and 'signature' not in reply
    try:prepare_note_list('qa',1,'fake','qa',note_index=1)
    except ExerciseReviewRequired:pass
    else:raise AssertionError('Nota com exercício liberada')
print('APROVADO: série, ação, sentido, preço e total. Divergências e notas com exercício sem confirmação ou reparo automático.')
