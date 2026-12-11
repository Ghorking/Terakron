"""Exercise credential recovery only against encrypted synthetic data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
import sys

sys.path.insert(0, str(Path(__file__).parent / 'runtime'))
from sqlcipher3 import dbapi2
from beta_identity import AccessDenied, BetaIdentity
from beta_password_reset import BetaPasswordReset
from encrypted_store import EncryptedStore


def denied(run, *args):
    try:
        run(*args)
    except AccessDenied:
        return
    raise AssertionError('Operação deveria ser recusada')


with TemporaryDirectory() as directory:
    now = [1000]
    identity = BetaIdentity(EncryptedStore(dbapi2), Path(directory)/'identity.sqlite3',
                            lambda:b'Q'*32, lambda:now[0])
    reset = BetaPasswordReset(identity)
    alias = 'conta-qa@example.invalid'
    legacy = 'Senha antiga fictícia'
    owner = identity.provision_user(alias, legacy)
    workspace = str(uuid4())
    identity.provision_membership(owner, workspace, 'owner')
    with identity.transaction() as db:
        db.execute('INSERT INTO beta_registrations VALUES(?,?,?,?,?)',
                   (owner,workspace,'fixture',now[0],'ready'))
    old_session, actual = identity.login_beta(alias,legacy)
    assert actual == workspace
    with patch('beta_password_reset.randbelow',return_value=7):
        assert reset.issue(alias) == '0007'
    for _ in range(5):
        denied(reset.verify_code,alias,'0008')
    denied(reset.verify_code,alias,'0007')
    with patch('beta_password_reset.randbelow',side_effect=[7,8]):
        assert reset.issue(alias) == '0008'
    denied(reset.verify_code,'outra-qa@example.invalid','0008')
    grant = reset.verify_code(alias,'0008')
    denied(reset.verify_code,alias,'0008')
    now[0] += reset.GRANT_TTL
    denied(reset.reset,alias,grant,'001234')
    with patch('beta_password_reset.randbelow',return_value=9):
        assert reset.issue(alias) == '0009'
    grant = reset.verify_code(alias,'0009')
    reset.reset(alias,grant,'RedefinidaQA1234!')
    denied(reset.reset,alias,grant,'999999')
    denied(identity.authenticate,old_session,workspace,'read')
    denied(identity.login_beta,alias,legacy)
    _, same_workspace = identity.login_beta(alias,'RedefinidaQA1234!')
    assert same_workspace == workspace
    with patch('beta_password_reset.randbelow',return_value=10):
        assert reset.issue(alias) == '0010'
    assert reset.CODE_TTL == 48 * 60 * 60
    now[0] += reset.CODE_TTL
    denied(reset.verify_code,alias,'0010')
    print('APROVADO: conta preservada, senha forte, código único, bloqueio e revogação de sessões')
