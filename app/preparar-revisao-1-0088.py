"""Empacota uma revisão 1.0088 rN a partir da rN-1 (derivado de preparar-acesso-r39.py).
Uso: python tmp/preparar-revisao-1-0088.py N pasta nome-anterior nome-novo "Linha LEIA-ME" "Mudança do manifesto" [arquivos novos...]
Ex.: ... 40 10088-r40-conciliar acesso conciliar "r40: ..." "..." qa_x.py"""
import sys
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED
import json

n = int(sys.argv[1]); folder, prev_name, new_name, leia_line, change = sys.argv[2:7]; extra = sys.argv[7:]
p, pp = f'r{n-1}', f'r{n-2}'
b = Path('tmp/homologacao-local')
older = b / f'terakron-qa-local-1.0088-{pp}.zip'
old = b / f'terakron-qa-local-1.0088-{p}.zip'
stage = b / folder


def digest(x):
    return sha256(x.read_bytes()).hexdigest()


assert Path(json.loads((b / 'permanente.json').read_text('utf-8-sig'))['stage']).name == digest(old)
leia = stage / 'LEIA-ME.txt'
s = leia.read_text('utf8')
import re
s = re.sub(r'Candidato 1\.0088 r\d+ - \d\d/\d\d/\d{4}', f'Candidato 1.0088 r{n} - 09/12/2026', s, count=1)
tag = f'r{n}:'
if tag not in s:
    first = re.search(r'^r\d+: ', s, re.M)
    s = s[:first.start()] + leia_line + '\n' + s[first.start():]
assert f'Candidato 1.0088 r{n}' in s and tag in s
leia.write_text(s, 'utf8')
m = json.loads((stage / 'manifesto.json').read_bytes())
assert m['revision'] in (p, f'r{n}')
if m['revision'] == p:
    m['changes'].append(change)
m.update(revision=f'r{n}', previous_revision={'revision': p, 'sha256': digest(old)})
m['environments']['homologacao_local_50941'] = f'r{n} (após ativação)'
files = {k: None for k in m['files'] if (stage / k).exists()}
removed = sorted(set(m['files']) - set(files))
for k in extra:
    assert (stage / k).exists(), k
    files[k] = None
# r48: nenhum arquivo de runtime pode ficar fora do pacote (a r45-r47 saíram sem asset_merge.py).
missing = sorted(str(q.relative_to(stage)).replace('\\', '/') for q in (stage / 'runtime').rglob('*') if q.suffix in ('.py', '.js', '.css') and '__pycache__' not in q.parts and str(q.relative_to(stage)).replace('\\', '/') not in files)
assert not missing, f'Arquivos de runtime fora do manifesto: {missing}'
for k in files:
    files[k] = digest(stage / k)
m['files'] = files
(stage / 'manifesto.json').write_text(json.dumps(m, ensure_ascii=False, indent=2) + '\n', 'utf8')
new = b / f'terakron-qa-local-1.0088-r{n}.zip'
with ZipFile(new, 'w', ZIP_DEFLATED) as z:
    for k in ['manifesto.json', *m['files']]:
        z.write(stage / k, k)
new.with_suffix('.zip.sha256').write_text(digest(new) + '  ' + new.name + '\n', 'ascii')

t = Path(f'tmp/ativar-{prev_name}-{p}.txt').read_text('utf8')
prevval = re.search(r"validacao-[a-z0-9-]+-10088-" + pp + "/" + digest(older), t).group(0)
assert t.count(prevval) == 1, prevval
t = t.replace(prevval, f'validacao-{prev_name}-10088-{p}/' + digest(old))
pairs = ((f"'tmp/homologacao-local/validacao-{prev_name}-10088-{p}'", f"'tmp/homologacao-local/validacao-{new_name}-10088-r{n}'"),
         ("if ($archiveHash -ne '" + digest(old) + "')", "if ($archiveHash -ne '" + digest(new) + "')"),
         (f'retorno_{pp}', f'retorno_{p}'), (f"-{p}.zip'", f"-r{n}.zip'"), (f"revision -ne '{p}'", f"revision -ne 'r{n}'"),
         (f'antes-10088-{p}-', f'antes-10088-r{n}-'), (f'Validada-10088-{p}-', f'Validada-10088-r{n}-'), (f"'1.0088 {p}'", f"'1.0088 r{n}'"),
         (f'1.0088 {p} ativa', f'1.0088 r{n} ativa'))
for a, c in pairs:
    assert a in t, a
    t = t.replace(a, c)
for needle in (f'validacao-{prev_name}-10088-{p}/' + digest(old), f"validacao-{new_name}-10088-r{n}'", "'" + digest(new) + "'", f'1.0088 r{n} ativa', f'retorno_{p}'):
    assert needle in t, needle
Path(f'tmp/ativar-{new_name}-r{n}.txt').write_text(t, 'utf8')
print('retirados do manifesto:', removed)
print(digest(new))
