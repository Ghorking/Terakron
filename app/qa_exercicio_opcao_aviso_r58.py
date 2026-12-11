"""Não tratar exercício de opção como operação comum nem iniciar IA enganosa."""
from unittest.mock import patch
from sinacor_cash_trades import parse_cash_trades
import ia_servico_candidata

page='Negociações\n1-BOVESPA V EXERC OPC COMPRA 03/26 TESTC123E ON @ 500 21,98 10.990,00 C\nResumo financeiro'
try:
    list(parse_cash_trades([page]))
    raise AssertionError('Exercício não deve ser tratado como negociação comum')
except ValueError as e:
    assert 'Exercício de opção ainda não é suportado' in str(e)

called=[]
def reject(pages):
    raise ValueError('Página 1. Exercício de opção ainda não é suportado.')
def model(*args):
    called.append(True)
    raise AssertionError('A IA não deve ser chamada para mercado não suportado')
with patch.object(ia_servico_candidata,'extract_note_document',return_value=('hash',[page])):
    try:
        ia_servico_candidata.preview('ficticio',None,'token','workspace',reject,model)
        raise AssertionError('Esperava aviso de exercício não suportado')
    except ValueError as e:
        assert 'A IA não consegue contabilizá-lo' in str(e)
assert not called
print('APROVADO: exercício não suportado é informado sem iniciar sugestão enganosa da IA.')
