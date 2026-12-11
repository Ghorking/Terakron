from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).parent/'runtime'))
import note_text_cache as cache
calls=[]
def read(raw,**kw):
    calls.append((raw,kw['password']))
    if kw['password']=='errada':raise ValueError('senha')
    return ['pagina '+raw.decode()]
a=cache.extract_cached(b'%PDF-a',None,read);a[0]='alterada'
assert cache.extract_cached(b'%PDF-a',None,read)==['pagina %PDF-a'] and len(calls)==1
cache.extract_cached(b'%PDF-a','certa',read);assert len(calls)==2
for _ in range(2):
    try:cache.extract_cached(b'%PDF-a','errada',read)
    except ValueError:pass
    else:raise AssertionError('Senha incorreta aceita')
assert len(calls)==4
cache.extract_cached(b'%PDF-b',None,read);assert len(calls)==5
for i in range(10):cache.extract_cached(('%PDF-'+str(i)).encode(),None,read)
assert len(cache._ENTRIES)<=8
for k,v in cache._ENTRIES.items():cache._ENTRIES[k]=(v[0]-61,v[1],v[2])
prior=len(calls);cache.extract_cached(b'%PDF-9',None,read);assert len(calls)==prior+1
print('APROVADO: PDF, senha, cópias independentes, falha sem cache, expiração e limite de memória.')
