"""Adaptador público real, seis cadastros por HTTP, somente fixture cifrada."""
import os,json,time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
import serve_beta_publica as service
from beta_invites import BetaInvites
class Mailbox:
 configured=True
 def __init__(self):self.messages=[]
 def send_code(self,email,code):self.messages.append((email,code))
 def send_notice(self,email,kind):pass
with TemporaryDirectory(prefix='qa-public-signup-') as scratch:
 root=Path(scratch).resolve();state=root/'state';state.mkdir();(root/'beta-publica.keys').write_bytes(token_bytes(64));service.STATE=state
 os.environ.update(STATE_DIRECTORY=str(state),CREDENTIALS_DIRECTORY=str(root))
 app=service.create_app();mail=Mailbox();app.api.email_verification.mailer=mail;assert app.api.registration.limit is None
 app.api.limits.admit=lambda *args:True # Somente esta fixture: seis fluxos sem espera artificial.
 def request(route,body,expected=200):
  raw=json.dumps(body).encode();response=[]
  env={'wsgi.url_scheme':'https','HTTP_HOST':'terakron.com.br','HTTP_ORIGIN':'https://terakron.com.br','REQUEST_METHOD':'POST','CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(raw)),'PATH_INFO':'/api/beta/'+route,'QUERY_STRING':'','wsgi.input':BytesIO(raw)}
  content=b''.join(app(env,lambda status,headers:response.append(status)))
  assert int(response[0].split()[0])==expected,(route,response,content)
  return json.loads(content)
 spaces=set()
 for number in range(6):
  alias=f'qa-public-signup-{number}@example.invalid';email=f'qa-signup-{number}@terakron.com.br'
  extra = {'invite': BetaInvites(app.api.identity).issue(alias)} if number == 5 else {}
  state=request('signup-request',dict(email=alias,contact_email=email,accepted_notice=app.api.registration.NOTICE_VERSION,**extra))
  with app.api.identity.transaction() as db:
   assert not db.execute('SELECT 1 FROM beta_users WHERE email=?',(alias,)).fetchone()
  if number == 0:
   request('signup-finish',dict(flow=state['flow'],grant=state['flow'],password='Synthetic123!',confirmation='Synthetic123!'),403)
   wrong='000000' if mail.messages[-1][1]!='000000' else '111111'
   request('signup-verify',dict(flow=state['flow'],code=wrong),400)
  grant=request('signup-verify',dict(flow=state['flow'],code=mail.messages[-1][1]))['grant']
  payload=dict(flow=state['flow'],grant=grant,password='Synthetic123!',confirmation='Synthetic123!')
  if number==4:
   app.api.registration.limit=4
   request('signup-finish',payload,409)
   app.api.registration.limit=None
  request('signup-finish',payload)
  request('signup-finish',payload,403)
  login=request('login',dict(email=email,password='Synthetic123!'));assert login['workspace'] not in spaces;spaces.add(login['workspace'])
  with app.api.identity.transaction() as db:
   assert db.execute("SELECT count(*) FROM beta_registrations WHERE state='ready'").fetchone()[0]==number+1
 assert len(spaces)==6
 print('APROVADO: seis cadastros públicos completos via HTTP,prova de e-mail,login,workspaces cifrados distintos,prova reutilizada recusada. Nenhum dado ou envio real.')
