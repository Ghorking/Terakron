from ia_leitura_editavel import draft
from note_ai_repair import repaired_pages
from hashlib import sha256
import json

day='2026-03-20'
line='1-BOVESPA C VISTA EMPRESA EXEMPLO ON @ 10 21,98 219,80 D'
def run(lines,qs=None):
    text='Negocios realizados\n'+'\n'.join(lines)+'\nResumo financeiro'
    return draft([text],qs or [{'role':'ticker','value':'EXMP3','page':1,'line':2}],
                 digest='a'*64,account=1,index=2,number='981351',day=day,total=2,
                 workspace='teste',token='sessao'),text

result,_=run([line])
assert result['source']==line and result['repair'] is None and result['suggested_tickers']==['EXMP3']
r,src=run([line[:line.index('10 ')],line[line.index('10 '):]])
fingerprint=sha256(json.dumps(['a'*64,'981351',day],separators=(',',':')).encode()).hexdigest()
identity=['teste',1,fingerprint,2]
assert line in repaired_pages([src],r['repair'],'sessao',identity)[0]
for changed in [['outro',1,fingerprint,2],['teste',2,fingerprint,2],['teste',1,fingerprint,1]]:
    try:repaired_pages([src],r['repair'],'sessao',changed)
    except ValueError:pass
    else:raise AssertionError('Reutilização de leitura fora da seleção')
assert run([line,line])[0] is None
assert run([line.replace('VISTA','EXERC OPC COMPRA')])[0] is None
assert run([line.replace('VISTA','OPCAO DE VENDA')])[0] is None
assert run([line],[{'role':'ticker','value':'EXMP3','page':1,'line':1}])[0]['suggested_tickers']==[]
print('APROVADO: origem da operação, notas múltiplas, troca de conta ou nota, linha partida e mercados inelegíveis.')
