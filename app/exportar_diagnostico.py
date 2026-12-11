"""Exporta diagnóstico do cadastro de cartões ao operador no contexto da unidade."""
import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ambiente', choices=('homologacao', 'producao'))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('usuario_id', type=int, nargs='?')
    mode.add_argument('--expurgar-vencidos', action='store_true',
                      help='Remove diagnósticos de sete dias ou mais sem exportar dados de usuários.')
    args = parser.parse_args()
    if args.usuario_id is not None and not 1 <= args.usuario_id <= 2**63-1:
        parser.error('Informe um identificador positivo.')
    if args.ambiente == 'producao':
        from serve_beta_publica import STATE as root, startup
        store, identity_key, _ = startup()
    else:
        from serve_beta_guests import startup
        root, store, identity_key, _ = startup()
    from beta_identity import BetaIdentity
    from beta_card_diagnostics import BetaCardDiagnostics
    path = Path(root) / 'identity.sqlite3'
    if path.is_symlink() or path.is_junction() or not path.is_file():
        parser.exit(1, 'Banco de identidade indisponível.\n')
    identity = BetaIdentity(store, path, lambda: identity_key)
    diagnostics = BetaCardDiagnostics(identity)
    with identity.transaction(existing=True) as db:
        now = identity.clock()
        if args.expurgar_vencidos:
            deleted = diagnostics.prune(db, now)
        else:
            if not db.execute('SELECT 1 FROM beta_users WHERE id=?',(args.usuario_id,)).fetchone():
                parser.exit(1, 'Usuário inexistente.\n')
            diagnostics.prune(db, now)
            report = diagnostics.export(db, args.usuario_id, now=now)
    if args.expurgar_vencidos:
        print(f'Diagnósticos vencidos removidos: {deleted}.')
    else:
        sys.stdout.buffer.write(report)


if __name__ == '__main__':
    main()
