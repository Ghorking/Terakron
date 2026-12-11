"""Operator utility: release announcements from the verified active public service."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

DOMAIN='terakron.com.br'
UNIT='terakron-beta-publica.service'
ROOT=None


def release_identity(path):
    match=re.fullmatch(r'terakron-beta-publica-([0-9]+\.[0-9]{4})(?:-r([0-9]+))?',path.name)
    if not match:
        raise ValueError('Diretório da produção inesperado.')
    version=(path/'VERSAO').read_text(encoding='ascii').strip()
    manifest=json.loads((path/'manifesto.json').read_text(encoding='utf-8'))
    if version!=match[1] or manifest.get('version')!=version:
        raise ValueError('A versão do serviço difere do manifesto.')
    if match[2] and manifest.get('revision')!='r'+match[2]:
        raise ValueError('A revisão do serviço difere do manifesto.')
    return version


def secure(path):
    if path.is_symlink() or path.resolve(strict=True)!=path or path.stat().st_uid!=0 or path.stat().st_mode & 0o022:
        raise ValueError('Caminho de código ausente ou inseguro.')


def active_release():
    current=subprocess.check_output(['systemctl','show',UNIT,'-p','WorkingDirectory','--value'],text=True,timeout=5).strip()
    path=Path(current)
    if path.parent!=Path('/opt'):
        raise ValueError('Diretório da produção fora de /opt.')
    for item in (path.parent,path,path/'VERSAO',path/'manifesto.json',path/'serve_beta_publica.py',path/'runtime'):
        secure(item)
    release_identity(path)
    subprocess.run(['systemctl','is-active','--quiet',UNIT],check=True,timeout=5)
    return path


def verify_publication(version):
    try:
        if ROOT is None or active_release()!=ROOT or release_identity(ROOT)!=version:
            return False
        curl=['curl','-sS','--noproxy','*','--max-time','8','--resolve',DOMAIN+':443:127.0.0.1']
        shell=subprocess.check_output(curl+['-f','https://'+DOMAIN+'/'],timeout=10)
        unsubscribe=subprocess.check_output(curl+['-w','%{http_code}','https://'+DOMAIN+'/novidades/descadastro'],timeout=10)
    except (ValueError,OSError,subprocess.SubprocessError):
        return False
    marker=('id="release-notice" data-version="'+version+'"').encode('ascii')
    return marker in shell and unsubscribe.endswith(b'400') and b'Novidades do TeraKron' in unsubscribe


def main():
    global ROOT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version',nargs='?')
    parser.add_argument('summary',type=Path,nargs='?',help='Compatibilidade: resumo da própria versão ativa.')
    parser.add_argument('--limit',type=int,default=25)
    parser.add_argument('--all',action='store_true')
    parser.add_argument('--send',action='store_true')
    parser.add_argument('--scheduled',action='store_true',help='Disparo pelo temporizador semanal da produção.')
    parser.add_argument('--check',action='store_true',help='Confere a publicação sem abrir identidade ou enviar e-mail.')
    args=parser.parse_args()
    if (args.version is None and not args.scheduled) or (args.version is not None and not re.fullmatch(r'[0-9]+\.[0-9]{4}',args.version)) or not 1<=args.limit<=100:
        parser.error('Versão ou limite inválido.')
    if args.check==args.send:
        parser.error('Escolha --check para conferir ou --send para enviar.')
    ROOT=active_release()
    if args.version is None:
        args.version=release_identity(ROOT)
    if not verify_publication(args.version):
        parser.error('Produção HTTPS não confirma esta versão e revisão ativa.')
    summary_path=ROOT/'release-news.json'
    if args.summary is not None and (args.summary.is_symlink() or args.summary.resolve(strict=True)!=summary_path):
        parser.error('Use somente o resumo do pacote ativo.')
    secure(summary_path)
    summary=json.loads(summary_path.read_text(encoding='utf-8'))
    if summary.get('version')!=args.version:
        parser.error('O resumo não corresponde à versão.')
    changes = summary.get('email_changes', summary.get('changes'))
    if not isinstance(changes, list) or not changes or not all(
        isinstance(change, str) and change.strip() for change in changes
    ):
        parser.error('O resumo do e-mail deve conter pelo menos uma novidade válida.')
    if args.check:
        print('APROVADO: serviço, manifesto, revisão, HTTPS, descadastro e resumo da produção. Nenhum e-mail enviado.')
        return 0
    # Import only from the protected service release, never from /home or cwd.
    sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
    from time import time
    from weekly_news import scheduled_slot, highlights
    if not args.scheduled:
        print('Novidades reservadas para o boletim de quarta-feira e domingo às 18h.')
        return 0
    day = scheduled_slot(time())
    if not day:
        print('Fora do horário do boletim. Nenhum envio.')
        return 0
    history=summary.get('digest_history',{})
    if not highlights(history, None, args.version):
        print('Nenhuma novidade para este boletim.')
        return 0
    from serve_beta_publica import STATE,startup
    from beta_identity import BetaIdentity
    from release_delivery import ReleaseDelivery
    from transactional_mail import TransactionalMail
    identity_path=STATE/'identity.sqlite3'
    if identity_path.is_symlink() or not identity_path.is_file():
        parser.error('Identidade de produção indisponível.')
    store,identity_key,_=startup()
    identity=BetaIdentity(store,identity_path,lambda:identity_key)
    mailer=TransactionalMail.from_credentials()
    if not mailer.configured:
        parser.error('SMTP de produção não configurado.')
    image=summary.get('image');illustration=None
    if image is not None:
        if not isinstance(image,str) or not re.fullmatch(r'[a-zA-Z0-9_-]+\.png',image):
            parser.error('Ilustração inválida no resumo.')
        image_path=summary_path.with_name(image);secure(image_path);illustration=image_path.read_bytes()
    result=dict(sent=0,uncertain=0,skipped=0)
    delivery=ReleaseDelivery(identity,mailer.deliver_message)
    while True:
        batch=delivery.dispatch(args.version,changes,publication_check=verify_publication,
            limit=args.limit,image=illustration,image_alt=summary.get('image_alt',''),day=day,history=history)
        for key,count in batch.items():result[key]+=count
        if not args.all or batch['uncertain'] or sum(batch.values())<args.limit:break
    print(json.dumps(result,ensure_ascii=False))
    return int(bool(result['uncertain']))


if __name__=='__main__':
    sys.exit(main())
