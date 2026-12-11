"""Operator CLI. Run only with the dedicated service's trusted startup context."""

import argparse

from serve_beta_guests import startup
from beta_identity import AccessDenied, BetaIdentity
from beta_invites import BetaInvites
from beta_password_reset import BetaPasswordReset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('emitir', 'revogar', 'redefinir'))
    parser.add_argument('apelido')
    args = parser.parse_args()
    root, store, identity_key, _ = startup()
    identity = BetaIdentity(store, root / 'identity.sqlite3', lambda: identity_key)
    invites = BetaInvites(identity)
    email = args.apelido + '@example.invalid'
    try:
        if args.action == 'emitir':
            print(invites.issue(email))
        elif args.action == 'redefinir':
            print(BetaPasswordReset(identity).issue(email))
        else:
            print('Acesso revogado.' if invites.revoke(email) else 'Convite inexistente ou já revogado.')
    except (ValueError, AccessDenied) as error:
        parser.exit(1, str(error) + '\n')


if __name__ == '__main__':
    main()
