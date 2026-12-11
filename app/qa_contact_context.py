"""Criação contextual sem duplicação em SQLCipher e WSGI fictícios."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from concurrent.futures import ThreadPoolExecutor
import json,os,hashlib
import serve_beta_guests as service
from audit_trail import AuditTrail

with TemporaryDirectory() as scratch:
    root=Path(scratch).resolve();state=root/'state';state.mkdir();(root/'beta-convidados.keys').write_bytes(token_bytes(64));os.environ.update(STATE_DIRECTORY=str(state),CREDENTIALS_DIRECTORY=str(root));service.STATE_ROOT=state
    app=service.create_app();reg=app.api.registration;alias='contact-qa@example.invalid';invite=reg.invites.issue(alias);ws=reg.register(alias,'001234',accepted_notice=reg.NOTICE_VERSION,invite=invite)
    def request(route,data=None,cookie='',status=201):
        if data is not None and 'request_key' in data:data=dict(data,request_key=hashlib.sha256(data['request_key'].encode()).hexdigest())
        raw=json.dumps(data).encode() if data is not None else b'';response=[]
        env={'wsgi.url_scheme':'https','HTTP_HOST':'terakron.com.br','HTTP_ORIGIN':'https://terakron.com.br','HTTP_COOKIE':cookie,'REQUEST_METHOD':'POST' if data is not None else 'GET','CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(raw)),'PATH_INFO':route,'QUERY_STRING':'','wsgi.input':BytesIO(raw)}
        raw=b''.join(app(env,lambda s,h:response.append((int(s.split()[0]),dict(h)))))
        assert response[0][0]==status,(route,response[0][0],raw)
        return json.loads(raw),response[0][1]
    _,headers=request('/api/beta/login',dict(email=alias,password='001234'),status=200);cookie=headers['Set-Cookie'].split(';')[0];base='/api/workspaces/'+ws
    def create(name,key,**extra):return request(base+'/contacts',dict(name=name,request_key=key,**extra),cookie)[0]
    a=create('Fornecedor QA','context-a',match_existing=True);assert not a['matched_existing']
    b=create('fornecedor qa','context-b',match_existing=True);assert b['id']==a['id'] and b['matched_existing']
    cafe=create('Café QA','context-cafe');assert create('CAFE\u0301 QA','context-cafe-match',match_existing=True)['id']==cafe['id']
    request(base+'/contacts',dict(name='Fornecedor QA',request_key='manual-duplicate'),cookie,status=400)
    response,_=request(base+'/contacts',dict(name='Cafe\u0301 QA',request_key='manual-homonym'),cookie,status=400)
    assert response['field']=='name'
    # Bancos antigos podem ter uma variante criada antes da validação Unicode.
    with app.api.writes.finance.bound(cookie.split('=',1)[1],ws,write=True) as (db,context):
        AuditTrail.register(db,context)
        db.execute('INSERT INTO contacts(name) VALUES (?)',('Cafe\u0301 QA',))
        db.commit()
    response,_=request(base+'/contacts',dict(name='Café QA',request_key='context-ambiguous',match_existing=True),cookie,status=400);assert 'mais de um' in response['error']
    archived=create('Arquivado QA','archive-contact');request(base+'/contact-archive',dict(request_key='archive',contact_id=archived['id'],archived=True),cookie,status=200)
    response,_=request(base+'/contacts',dict(name='Arquivado QA',request_key='context-archive',match_existing=True),cookie,status=400);assert 'arquivado' in response['error']
    request(base+'/contacts',dict(name='Bool QA',request_key='invalid-bool',match_existing='true'),cookie,status=400)
    def concurrent(i):return create('Concorrente QA','context-concurrent-'+str(i),match_existing=True)
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(concurrent,range(2)))
    assert results[0]['id']==results[1]['id'] and sum(not r['matched_existing'] for r in results)==1
    rows,_=request(base+'/contacts',cookie=cookie,status=200);assert len([r for r in rows if r['name']=='Concorrente QA'])==1
    assert len([r for r in rows if r['name']=='Fornecedor QA'])==1
print('APROVADO: contexto reutiliza contato unívoco, cadastro recusa nomes equivalentes, legado ambíguo e arquivado exigem revisão e concorrência cria um contato.')

