"""Comparação estática complementar aos testes HTTP/Edge; não prova execução."""
import ast
import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parent
BASE=ROOT.parents[2]/'outputs/terakron-web-1.0026-r2-candidato-20261114/terakron-web-1.0026-r2-candidato-20261114.zip'
EXPECTED='9f71b55417c3ac7ddd7c08b07f5c9b56cdb672514c4010d841297eea26c0fc44'

class Controls(HTMLParser):
    def __init__(self,text):
        super().__init__();self.ids=set();self.fields=set();self.form=None;self.feed(text)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if a.get('id'):self.ids.add(a['id'])
        if tag=='form':self.form=a.get('id')
        if tag in ('input','select','textarea') and a.get('name'):self.fields.add((self.form,a['name']))
    def handle_endtag(self,tag):
        if tag=='form':self.form=None

def definitions(raw):
    result=set()
    for node in ast.parse(raw).body:
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and not node.name.startswith('_'):result.add(node.name)
        if isinstance(node,ast.ClassDef):
            for member in node.body:
                if isinstance(member,(ast.FunctionDef,ast.AsyncFunctionDef)) and not member.name.startswith('_'):result.add(node.name+'.'+member.name)
    return result

assert hashlib.sha256(BASE.read_bytes()).hexdigest()==EXPECTED
with ZipFile(BASE) as z:
    old=Controls(z.read('runtime/beta_static/index.html').decode('utf-8'))
    new=Controls((ROOT/'runtime/beta_static/index.html').read_text(encoding='utf-8'))
    # O seletor de cartão introduzido neste candidato não pertence à base publicada.
    missing_ids=sorted(old.ids-new.ids);missing_fields=sorted(old.fields-new.fields)
    missing_files=[];missing_definitions={};changed=[]
    for name in z.namelist():
        if not name.startswith('runtime/') or name.endswith('/'):continue
        current=ROOT/name
        if not current.is_file():missing_files.append(name);continue
        previous=z.read(name);raw=current.read_bytes()
        if previous!=raw:changed.append(name)
        if name.endswith('.py'):
            removed=definitions(previous)-definitions(raw)
            if removed:missing_definitions[name]=sorted(removed)
    report=dict(baseline_sha256=EXPECTED,missing_files=missing_files,missing_ids=missing_ids,missing_fields=missing_fields,missing_public_definitions=missing_definitions,changed_runtime_files=changed,
        behavior_evidence=['qa-regressao-final-10027.log','qa-cartoes-final-wide.log','qa-cartoes-final-mobile.log','qa-import-form-final.log','qa-import-recovery-conferencia-final.log'],
        limitation='Comparação estrutural não substitui testes de comportamento. Linux/HTTPS e aceite em homologação ainda pendentes.')
    (ROOT/'qa-preservacao-10027.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    assert not missing_files and not missing_ids and not missing_fields and not missing_definitions,report
    print('APROVADO: arquivos runtime, IDs, campos e definições públicas da versão1.0026r2 preservados; '+str(len(changed))+' arquivos runtime alterados.')
