"""Comando único de testes do pacote TeraKron.

Uso (na raiz do pacote):
    python -B rodar_testes.py [--node CAMINHO] [--navegador] [--paralelo N] [--relatorio ARQUIVO] [--somente NOME ...]

Roda todos os scripts qa_*.py e tests/qa_*.py e os testes .cjs que não dependem de navegador.
Os testes de navegador (Playwright) só rodam com --navegador. Os testes aposentados ficam
listados abaixo com o motivo e não contam como aprovados. O comando termina com código 1
se qualquer teste falhar, para bloquear o empacotamento.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent

# Testes de versões antigas cujo objeto não existe mais no pacote atual.
RETIRED = {
    'qa_preservacao_10028.py': 'Confere pacotes .zip da 1.0026 a 1.0028, que não fazem parte deste pacote.',
    'qa_preservacao_10029.py': 'Confere pacotes .zip da 1.0029, que não fazem parte deste pacote.',
    'qa_preservacao_10030.py': 'Confere pacotes .zip da 1.0030, que não fazem parte deste pacote.',
    'qa_preservacao_lote.py': 'Confere o lote de pacotes .zip 1.0026 a 1.0030, ausentes deste pacote.',
    'qa_temporary_owner_access.py': 'O acesso temporário por link foi retirado do aplicativo.',
    'qa_card_start_date_10036.py': 'Substituído por qa_card_start_date_10040.py (revisão do esquema do cartão já superada).',
    'qa_identity_contention_observation.py': ('Observava a espera entre ambientes, já corrigida; a garantia atual '
                                              'é qa_identity_concurrent_reads.py, que exige leitura sem espera.'),
}

# Precisam de navegador e servidor; rodam somente com --navegador.
BROWSER_PY = {'qa_beta_browser.py', 'qa_beta_browser_10045.py'}
BROWSER_MARK = re.compile(r"require\(['\"](?:playwright|@playwright/test|puppeteer)")


def discover():
    python = sorted(p.name for p in ROOT.glob('qa_*.py')) + sorted('tests/' + p.name for p in (ROOT / 'tests').glob('qa_*.py'))
    scripts = sorted(p.name for p in ROOT.glob('*.cjs'))
    return python, scripts


def run(command, timeout, env):
    started = time.monotonic()
    try:
        done = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=timeout)
        status = 'aprovado' if done.returncode == 0 else 'falhou'
        output = (done.stdout + done.stderr)[-4000:]
    except subprocess.TimeoutExpired as error:
        status, output = 'falhou', f'Tempo esgotado ({timeout}s). ' + str(error.stdout or '')[-2000:]
    return status, round(time.monotonic() - started, 1), output


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--node', default=shutil.which('node'))
    parser.add_argument('--navegador', action='store_true', help='Inclui os testes de navegador.')
    parser.add_argument('--paralelo', type=int, default=1)
    parser.add_argument('--relatorio', type=Path)
    parser.add_argument('--timeout', type=int, default=900)
    parser.add_argument('--somente', nargs='*')
    args = parser.parse_args()

    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    env['PYTHONPATH'] = os.pathsep.join(filter(None, (str(ROOT / 'runtime'), os.environ.get('PYTHONPATH', ''))))
    python, scripts = discover()
    plan, results = [], []
    for name in python:
        if name in RETIRED:
            results.append(dict(teste=name, situacao='aposentado', motivo=RETIRED[name]))
        elif name in BROWSER_PY and not args.navegador:
            results.append(dict(teste=name, situacao='nao_rodou', motivo='Precisa de navegador (use --navegador).'))
        else:
            plan.append((name, [sys.executable, '-B', str(ROOT / name)]))
    for name in scripts:
        browser = bool(BROWSER_MARK.search((ROOT / name).read_text('utf-8', errors='replace')))
        if browser and not args.navegador:
            results.append(dict(teste=name, situacao='nao_rodou', motivo='Precisa de navegador (use --navegador).'))
        elif not args.node:
            results.append(dict(teste=name, situacao='nao_rodou', motivo='Node.js não encontrado (use --node).'))
        else:
            plan.append((name, [args.node, str(ROOT / name)]))
    if args.somente:
        plan = [item for item in plan if item[0] in args.somente]
        results = [item for item in results if item['teste'] in args.somente]

    def execute(item):
        name, command = item
        status, seconds, output = run(command, args.timeout, env)
        extra = {'saida': output} if status != 'aprovado' else {}
        print(f'{status.upper():13} {seconds:7.1f}s  {name}', flush=True)
        return dict(teste=name, situacao=status, segundos=seconds, **extra)

    with ThreadPoolExecutor(max(1, args.paralelo)) as pool:
        results.extend(pool.map(execute, plan))
    results.sort(key=lambda r: r['teste'])
    totals = {}
    for item in results:
        totals[item['situacao']] = totals.get(item['situacao'], 0) + 1
    manifest = ROOT / 'manifesto.json'
    release = json.loads(manifest.read_text('utf-8-sig')) if manifest.is_file() else {}
    report = dict(versao=release.get('version'), revisao=release.get('revision'),
                  quando=time.strftime('%Y-%m-%dT%H:%M:%S%z'), totais=totals, resultados=results)
    if args.relatorio:
        args.relatorio.write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('Totais:', ', '.join(f'{k}={v}' for k, v in sorted(totals.items())))
    failed = [r['teste'] for r in results if r['situacao'] == 'falhou']
    if failed:
        print('FALHAS:', ', '.join(failed))
        return 1
    print('Nenhuma falha.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
