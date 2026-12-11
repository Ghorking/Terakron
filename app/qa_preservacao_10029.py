"""Compara o contrato público e os arquivos financeiros com o ZIP aprovado1.0028r1."""
import ast
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
from zipfile import ZipFile

root=Path(__file__).resolve().parent
baseline=root.parents[2]/'outputs/terakron-web-1.0028-r1-candidato-20261116/terakron-web-1.0028-r1-candidato-20261116.zip'
assert sha256(baseline.read_bytes()).hexdigest()=='b82744149a676afdd416101408467c6113cca4a536b7cac5cafe354ef5ac0545'
class Controls(HTMLParser):
    def __init__(self,text):
        super().__init__();self.ids=set();self.names=set();self.actions=set();self.feed(text)
    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        if 'id' in d:self.ids.add(d['id'])
        if tag in ('input','select','textarea','button') and 'name' in d:self.names.add(d['name'])
        if 'data-menu-action' in d:self.actions.add(d['data-menu-action'])
def definitions(raw):
    tree=ast.parse(raw)
    return {node.name for node in ast.walk(tree) if isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef))}
with ZipFile(baseline) as package:
    changed=[]
    for name in package.namelist():
        path=root/name
        assert path.is_file(),('Arquivo removido',name)
        before=package.read(name);after=path.read_bytes()
        if before!=after:
            changed.append(name)
            if name.startswith('runtime/') and name.endswith('.py'):
                assert not definitions(before)-definitions(after),('Definição removida',name,definitions(before)-definitions(after))
    before=Controls(package.read('runtime/beta_static/index.html').decode())
    after=Controls((root/'runtime/beta_static/index.html').read_text(encoding='utf-8'))
    # O sufixo fictício de login foi expressamente removido da interface.
    assert before.ids-after.ids <= {'alias-suffix'},before.ids-after.ids
    assert before.names <= after.names,before.names-after.names
    assert before.actions <= after.actions,before.actions-after.actions
    allowed_runtime={'runtime/beta_identity.py','runtime/beta_registration.py','runtime/beta_access_http.py','runtime/beta_password_reset.py','runtime/account_http.py','runtime/beta_runtime.py','runtime/beta_invites.py','runtime/email_verification.py','runtime/transactional_mail.py','runtime/beta_static/index.html','runtime/beta_static/beta.js','runtime/beta_static/beta.css'}
    changed_runtime={name for name in changed if name.startswith('runtime/')}
    assert changed_runtime<=allowed_runtime,changed_runtime-allowed_runtime
    old_queries=next(n for n in ast.parse(package.read('runtime/beta_runtime.py')).body if isinstance(n,ast.ClassDef) and n.name=='BetaQueries')
    new_queries=next(n for n in ast.parse((root/'runtime/beta_runtime.py').read_bytes()).body if isinstance(n,ast.ClassDef) and n.name=='BetaQueries')
    assert ast.dump(old_queries)==ast.dump(new_queries),'Consultas financeiras alteradas'
result=dict(baseline_sha256=sha256(baseline.read_bytes()).hexdigest(),changed=changed,ids_preserved=len(before.ids & after.ids),form_names_preserved=len(before.names),menu_actions_preserved=len(before.actions),financial_files_unchanged=True,limitations='Comparação estrutural; complementar com testes de comportamento. SMTP real e ativação ainda não validados.')
(root/'qa-preservacao-10029.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print('APROVADO: arquivos anteriores, definições públicas, IDs, campos e ações de menu preservados; regras financeiras e importador inalterados.')
