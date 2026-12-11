"""Exercise the public adapter with encrypted synthetic state."""
from hashlib import sha256
import os
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from tempfile import TemporaryDirectory

import serve_beta_publica as public
from beta_identity import AccessDenied


with TemporaryDirectory() as folder:
    root = Path(folder).resolve()
    public.STATE = root / 'state'
    public.STATE.mkdir()
    (root / public.KEY_FILE).write_bytes(token_bytes(64))
    os.environ.update(STATE_DIRECTORY=str(public.STATE), CREDENTIALS_DIRECTORY=str(root))
    app = public.create_app()
    registration = app.api.registration
    invites = registration.invites
    assert b'quatro d' in app.assets['/'][1]
    assert registration.limit is None
    aliases = [f'convidado-qa-{i}@example.invalid' for i in range(6)]
    legacy = token_urlsafe(32)
    with app.api.identity.transaction() as db:
        db.execute('INSERT INTO beta_invites(email,digest,expires_at) VALUES(?,?,?)',
                   (aliases[0], sha256(legacy.encode('ascii')).hexdigest(), app.api.identity.clock()+600))
    pins = [legacy, *[invites.issue(alias) for alias in aliases[1:]]]
    created = set()
    for alias, pin in zip(aliases, pins):
        created.add(registration.register(alias, '001263',
                                         accepted_notice=registration.NOTICE_VERSION, invite=pin))
    assert len(created) == len(aliases)
    try:
        registration.register('sem-convite-qa@example.invalid', '001263',
                              accepted_notice=registration.NOTICE_VERSION, invite='1234')
    except AccessDenied:
        pass
    else:
        raise AssertionError('Cadastro sem convite foi aceito.')
    with app.api.identity.transaction() as db:
        assert db.execute('SELECT count(*) FROM beta_users WHERE active=1').fetchone() == (len(aliases),)
        assert db.execute('SELECT count(*) FROM beta_invites WHERE consumed_at IS NOT NULL').fetchone() == (len(aliases),)
    print('APROVADO: adaptador publico aceita mais de quatro convidados, incluindo o legado, e continua exigindo convite.')
