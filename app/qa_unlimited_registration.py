"""Mais de12 cadastros em identidade SQLCipher fictícia; convites preservados."""
from pathlib import Path
from tempfile import TemporaryDirectory
import secrets
from sqlcipher3 import dbapi2
from encrypted_store import EncryptedStore
from beta_identity import BetaIdentity,AccessDenied
from beta_registration import BetaRegistration
from beta_invites import BetaInvites

with TemporaryDirectory() as folder:
    key=secrets.token_bytes(32)
    identity=BetaIdentity(EncryptedStore(dbapi2),Path(folder)/'identity.sqlite3',lambda:key)
    prepared=[];registration=BetaRegistration(identity,prepared.append,limit=None);invites=BetaInvites(identity)
    for i in range(13):
        email=f'cadastro-qa-{i}@example.invalid';code=invites.issue(email)
        registration.register(email,'123456',accepted_notice=registration.NOTICE_VERSION,invite=code)
    assert len(prepared)==13
    with identity.transaction() as db:
        assert db.execute("SELECT count(*) FROM beta_registrations WHERE state='ready'").fetchone()[0]==13
    try:registration.register('sem-convite@example.invalid','123456',accepted_notice=registration.NOTICE_VERSION,invite='0000')
    except AccessDenied:pass
    else:raise AssertionError('Sem convite foi aceito')
    print('APROVADO:13cadastros fictícios sem teto quantitativo,identidade cifrada,convite inválido recusado.')
