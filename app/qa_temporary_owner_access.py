"""Validate the temporary link with an encrypted, isolated WSGI fixture."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import os
from pathlib import Path
from secrets import token_bytes
import subprocess
import sys
from tempfile import TemporaryDirectory

import serve_beta_guests as service
from beta_invites import BetaInvites


def main():
    email = 'titular-beta@example.invalid'
    contact = 'contato-titular@example.invalid'
    password = 'TitularQA739!x'
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        state = root / 'state'
        state.mkdir()
        (root / 'beta-convidados.keys').write_bytes(token_bytes(64))
        os.environ.update(STATE_DIRECTORY=str(state), CREDENTIALS_DIRECTORY=str(root),
                          TERAKRON_TEMPORARY_OWNER_EMAIL=contact)
        service.STATE_ROOT = state
        app = service.create_app()
        registration = app.api.registration
        invite = BetaInvites(app.api.identity).issue(email)
        registration.register(email,password,accepted_notice=registration.NOTICE_VERSION,invite=invite)

        def request(path, data=None, cookie=''):
            body = json.dumps(data).encode() if data is not None else b''
            env = {'PATH_INFO':path, 'REQUEST_METHOD':'POST' if data is not None else 'GET',
                   'HTTP_HOST':'terakron.com.br','HTTP_ORIGIN':'https://terakron.com.br',
                   'HTTP_COOKIE':cookie,'wsgi.url_scheme':'https','wsgi.input':BytesIO(body),
                   'CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(body))}
            headers = []
            payload = b''.join(app(env,lambda status,fields:headers.append((int(status[:3]),dict(fields)))))
            return *headers[0], payload

        status, headers, _ = request('/api/beta/login',dict(email=email,password=password))
        assert status==200
        session = headers['Set-Cookie'].split(';',1)[0]
        base = '/api/beta/temporary-owner-'
        assert request(base+'issue',dict(password=password),session)[0]==401
        with app.api.identity.transaction() as db:
            db.execute('UPDATE beta_users SET contact_email=?,email_verified_at=? WHERE email=?',
                       (contact,app.api.identity.clock(),email))
        status, headers, _ = request('/api/beta/login',dict(email=contact,password=password))
        assert status==200
        session = headers['Set-Cookie'].split(';',1)[0]
        def issue():
            status, headers, body = request(base+'issue',dict(password=password),session)
            assert status==200 and headers['Cache-Control']=='no-store'
            return json.loads(body)['path'].split('=',1)[1]
        token = issue()
        # Reopen the same encrypted identity, as a new worker or restart would.
        subprocess.run([sys.executable,'-B','-c',
            'import os; from pathlib import Path; import serve_beta_guests as service; '
            'service.STATE_ROOT=Path(os.environ["STATE_DIRECTORY"]); service.create_app()'],
            cwd=Path(__file__).resolve().parent,check=True,timeout=60)
        assert request('/')[0]==200
        assert request(base+'redeem')[0]==405
        with ThreadPoolExecutor(max_workers=9) as pool:
            results = list(pool.map(lambda _:request(base+'redeem',dict(token=token)),range(9)))
        assert sum(status==200 for status,_,_ in results)==5
        assert all('HttpOnly' in h['Set-Cookie'] for status,h,_ in results if status==200)
        token = issue()
        assert request(base+'revoke',{},session)[0]==200
        assert request(base+'redeem',dict(token=token))[0]==401
        print('APROVADO: cinco sessões concorrentes, GET sem consumo e revogação em SQLCipher fictício.')


if __name__=='__main__':
    main()
