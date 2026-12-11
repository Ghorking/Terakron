"""Compara o contrato público e os arquivos financeiros com o ZIP aprovado1.0029."""
import ast
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
from zipfile import ZipFile

root=Path(__file__).resolve().parent
baseline=root.parents[2]/'outputs/terakron-web-1.0029-candidato-20261116/terakron-web-1.0029-candidato-20261116.zip'
assert sha256(baseline.read_bytes()).hexdigest()=='a95ff569e18f5b652764e79eb53f015e358be075c2d749f6d44b986223076ed4'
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
    allowed_runtime={'runtime/account_dates.py','runtime/card_purchases.py','runtime/card_purchase_edits.py','runtime/file_imports.py','runtime/spreadsheet_import.py','runtime/beta_pages.py','runtime/beta_static/import-ui.js','runtime/beta_static/modelo-importacao-terakron.xlsx','runtime/profile_details.py','runtime/email_password_reset.py','runtime/beta_identity.py','runtime/beta_registration.py','runtime/beta_access_http.py','runtime/beta_password_reset.py','runtime/account_http.py','runtime/beta_runtime.py','runtime/beta_invites.py','runtime/email_verification.py','runtime/transactional_mail.py','runtime/beta_static/index.html','runtime/beta_static/beta.js','runtime/beta_static/beta.css'}
    allowed_runtime.add('runtime/beta_writes.py')
    changed_runtime={name for name in changed if name.startswith('runtime/')}
    assert changed_runtime<=allowed_runtime,changed_runtime-allowed_runtime
    old_queries=next(n for n in ast.parse(package.read('runtime/beta_runtime.py')).body if isinstance(n,ast.ClassDef) and n.name=='BetaQueries')
    new_queries=next(n for n in ast.parse((root/'runtime/beta_runtime.py').read_bytes()).body if isinstance(n,ast.ClassDef) and n.name=='BetaQueries')
    assert ast.dump(old_queries)==ast.dump(new_queries),'Consultas financeiras alteradas'
    class ContactOnly(ast.NodeTransformer):
        def visit_If(self,node):
            test=ast.unparse(node.test)
            if test == "'match_existing' in data and type(data['match_existing']) is not bool":return None
            if test == "action == 'contacts'" and len(node.body)==1 and isinstance(node.body[0],ast.Assign):return None
            node=self.generic_visit(node)
            if test == "action == 'contacts'":node.body=[ast.Pass()]
            return node
    old_writes=ContactOnly().visit(ast.parse(package.read('runtime/beta_writes.py')))
    new_writes=ContactOnly().visit(ast.parse((root/'runtime/beta_writes.py').read_bytes()))
    assert ast.dump(old_writes)==ast.dump(new_writes),'Escritas alteradas fora do contato contextual'
    class DiagnosticOnly(ast.NodeTransformer):
        def visit_Raise(self,node):return ast.Raise(exc=ast.Constant(value='validation'),cause=None)
        def visit_ImportFrom(self,node):return None if node.module=='account_dates' else node
    for name,klass in [('runtime/card_purchases.py','CardPurchases'),('runtime/card_purchase_edits.py','CardPurchaseEdits')]:
        old=next(n for n in ast.parse(package.read(name)).body if isinstance(n,ast.ClassDef) and n.name==klass)
        new=next(n for n in ast.parse((root/name).read_bytes()).body if isinstance(n,ast.ClassDef) and n.name==klass)
        assert ast.dump(DiagnosticOnly().visit(old))==ast.dump(DiagnosticOnly().visit(new)),('Alteração além do diagnóstico',name)
result=dict(baseline_sha256=sha256(baseline.read_bytes()).hexdigest(),changed=changed,ids_preserved=len(before.ids & after.ids),form_names_preserved=len(before.names),menu_actions_preserved=len(before.actions),financial_files_unchanged=False,financial_calculation_paths_unchanged=True,imports_intentionally_changed=['runtime/file_imports.py','runtime/spreadsheet_import.py'],limitations='Comparação estrutural complementada por QAHTTP/SQLCipher eEdge. Importação alterada intencionalmente e validada em suíte própria; classes de compra só mudam diagnóstico. SMTP real e ativação ainda não validados.')
(root/'qa-preservacao-10030.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print('APROVADO: arquivos,definições,IDs,campos e menus preservados; consultas/cálculos financeiros idênticos. Compra/edição mudam somente diagnóstico. Importador/modelo alterados intencionalmente,com suíte própria.')
