"""Empacota uma revisão 1.0089 rN a partir da rN-1 (derivado de preparar-revisao-1-0088.py).
Uso: python tmp/preparar-revisao-1-0089.py N pasta nome-anterior nome-novo "Linha LEIA-ME" "Mudança do manifesto" [arquivos novos...]
O roteiro de ativação da rN-1 deve existir em tmp/ativar-<nome-anterior>-10089-r(N-1).txt."""
import sys
import re
import json
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED

VER, TAG = '1.0089', '10089'
n = int(sys.argv[1]); folder, prev_name, new_name, leia_line, change = sys.argv[2:7]; extra = sys.argv[7:]
p = f'r{n-1}'
b = Path('tmp/homologacao-local')
old = b / f'terakron-qa-local-{VER}-{p}.zip'
stage = b / folder


def digest(x):
    return sha256(x.read_bytes()).hexdigest()


assert Path(json.loads((b / 'permanente.json').read_text('utf-8-sig'))['stage']).name == digest(old)
leia = stage / 'LEIA-ME.txt'
s = leia.read_text('utf8')
tag = f'r{n}:'
if f'Candidato {VER} r{n} ' not in s:
    s = re.sub(r'^Candidato ' + re.escape(VER) + r' r\d+[^\n]*', f'Candidato {VER} r{n} — homologação local 50941.\n{leia_line}', s, count=1)
assert f'Candidato {VER} r{n} ' in s and re.search(r'(?m)^' + re.escape(tag), s)
leia.write_text(s, 'utf8')
m = json.loads((stage / 'manifesto.json').read_bytes())
assert m['revision'] in (p, f'r{n}')
if m['revision'] == p:
    m['changes'].append(change)
m.update(version=VER, revision=f'r{n}', previous_revision={'version': VER, 'revision': p, 'sha256': digest(old)})
m['environments']['homologacao_local_50941'] = f'r{n} (após ativação)'
files = {k: None for k in m['files'] if (stage / k).exists()}
removed = sorted(set(m['files']) - set(files))
for k in extra:
    assert (stage / k).exists(), k
    files[k] = None
missing = sorted(str(q.relative_to(stage)).replace('\\', '/') for q in (stage / 'runtime').rglob('*') if q.suffix in ('.py', '.js', '.css') and '__pycache__' not in q.parts and str(q.relative_to(stage)).replace('\\', '/') not in files)
assert not missing, f'Arquivos de runtime fora do manifesto: {missing}'
for k in files:
    files[k] = digest(stage / k)
m['files'] = files
(stage / 'manifesto.json').write_text(json.dumps(m, ensure_ascii=False, indent=2) + '\n', 'utf8')
new = b / f'terakron-qa-local-{VER}-r{n}.zip'
with ZipFile(new, 'w', ZIP_DEFLATED) as z:
    for k in ['manifesto.json', *m['files']]:
        z.write(stage / k, k)
new.with_suffix('.zip.sha256').write_text(digest(new) + '  ' + new.name + '\n', 'ascii')

t = Path(f'tmp/ativar-{prev_name}-{TAG}-{p}.txt').read_text('utf8')
# oldStage passa a ser a revisão ativa (rN-1).
olds = re.search(r"\$oldStage = \(Resolve-Path '([^']+)'\)", t).group(1)
t = t.replace(olds, str((b / f'validacao-{prev_name}-{TAG}-{p}' / digest(old)).resolve()).replace('\\', '/'), 1)
retold = re.search(r'retorno_\d+_r\d+', t).group(0)
pairs = ((f"validacao-{prev_name}-{TAG}-{p}'", f"validacao-{new_name}-{TAG}-r{n}'"),
         ("if ($archiveHash -ne '" + digest(old) + "')", "if ($archiveHash -ne '" + digest(new) + "')"),
         (retold, f'retorno_{TAG}_{p}'), (f"-{VER}-{p}.zip'", f"-{VER}-r{n}.zip'"), (f"revision -ne '{p}'", f"revision -ne 'r{n}'"),
         (f'antes-{TAG}-{p}-', f'antes-{TAG}-r{n}-'), (f'Validada-{TAG}-{p}-', f'Validada-{TAG}-r{n}-'), (f'{VER} {p}', f'{VER} r{n}'))
for a, c in pairs:
    assert a in t, a
    t = t.replace(a, c)
for needle in (f'validacao-{prev_name}-{TAG}-{p}/' + digest(old), f"validacao-{new_name}-{TAG}-r{n}'", "'" + digest(new) + "'", f'{VER} r{n} ativa', f'retorno_{TAG}_{p}'):
    assert needle in t, needle
Path(f'tmp/ativar-{new_name}-{TAG}-r{n}.txt').write_text(t, 'utf8')
print('retirados do manifesto:', removed)
print(digest(new))
