from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import sys,subprocess
sys.path.insert(0,str(Path(__file__).parent/'runtime'))
import caixa_pdf
for document,seconds in [('sinacor',30),('caixa',12),('bank',12)]:
    with patch.object(caixa_pdf.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=b'{"pages":["pagina"]}')) as run:
        assert caixa_pdf.extract(b'%PDF-teste',document=document)==['pagina']
        assert run.call_args.kwargs['timeout']==seconds
with patch.object(caixa_pdf.subprocess,'run',side_effect=subprocess.TimeoutExpired('pdf',30)):
    try:caixa_pdf.extract(b'%PDF-teste',document='sinacor')
    except ValueError as e:assert 'excedeu o tempo' in str(e)
    else:raise AssertionError('Timeout ignorado')
print('APROVADO: prazo limitado das notas, limites dos extratos preservados e falha explícita ao expirar.')
