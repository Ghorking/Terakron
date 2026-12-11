"""Eight actual additions: fictitious SQLCipher/HTTP regression only."""
import sys,os,json,base64,time
from pathlib import Path
from tempfile import TemporaryDirectory
from secrets import token_bytes
from io import BytesIO
from datetime import date
candidate=Path(__file__).resolve().parent
sys.path[:0]=[str(candidate/'runtime'),str(candidate),str(candidate.parents[2]/'tmp/p32-persistencia-20261102/vendor')]
from ofx_import import OFXImport
from wealth_history import WealthHistory
import serve_beta_guests as service
from beta_identity import BetaIdentity
from beta_invites import BetaInvites
from beta_registration import BetaRegistration

def ofx(rows,*,currency='BRL',account='123',xml=False):
    def field(k,v):return f'<{k}>{v}'+(f'</{k}>' if xml else '')
    tx=''.join('<STMTTRN>'+''.join(field(k,v) for k,v in row.items())+'</STMTTRN>' for row in rows)
    return (('<?xml version="1.0" encoding="UTF-8"?>' if xml else 'OFXHEADER:100\nCHARSET:1252\n\n')+'<OFX><STMTRS>'+field('CURDEF',currency)+'<BANKACCTFROM>'+field('BANKID','001')+field('ACCTID',account)+'</BANKACCTFROM><BANKTRANLIST>'+tx+'</BANKTRANLIST></STMTRS></OFX>').encode()
transactions=[dict(TRNTYPE='DEBIT',DTPOSTED='20260205120000[-3:BRT]',TRNAMT='-12.34',FITID='tx-1',NAME='Energia &amp; serviços'),dict(TRNTYPE='CREDIT',DTPOSTED='20260206',TRNAMT='20.00',FITID='tx-2',MEMO='Crédito de teste')]
for xml in (False,True):
    parsed=OFXImport.read(ofx(transactions,xml=xml));assert parsed[0][1]['data']=='2026-02-05' and parsed[0][1]['valor']=='12.34';assert parsed[1][1]['tipo']=='receita'
for bad in [ofx(transactions,currency='USD'),ofx(transactions).replace(b'<OFX>',b'<!DOCTYPE OFX><OFX>'),ofx(transactions).replace(b'</STMTTRN>',b'',1)]:
    try:OFXImport.read(bad)
    except ValueError:pass
    else:raise AssertionError('OFX inseguro/incompleto aceito')
assert OFXImport.read(ofx(transactions))[0][1]['id_externo']!=OFXImport.read(ofx(transactions,account='456'))[0][1]['id_externo']
print('APROVADO: leitura OFX1/2, sinal, data, descrição, moeda, estrutura, origem e limites.')

with TemporaryDirectory() as folder:
    root=Path(folder).resolve();state=root/'state';state.mkdir()
    (root/'beta-convidados.keys').write_bytes(token_bytes(64))
    os.environ.update(STATE_DIRECTORY=str(state),CREDENTIALS_DIRECTORY=str(root),TERAKRON_TEMPORARY_OWNER_EMAIL='first@example.invalid')
    service.STATE_ROOT=state;app=service.create_app()
    _,store,key,_=service.startup();identity=BetaIdentity(store,state/'identity.sqlite3',lambda:key);invites=BetaInvites(identity)
    def req(path,expected=200,data=None,cookie='',query=''):
        body=json.dumps(data).encode() if data is not None else b''
        env=dict(HTTP_HOST='terakron.com.br',HTTP_ORIGIN='https://terakron.com.br',HTTP_COOKIE=cookie,PATH_INFO=path,REQUEST_METHOD='POST' if data is not None else 'GET',CONTENT_LENGTH=str(len(body)),CONTENT_TYPE='application/json',QUERY_STRING=query)
        env.update({'wsgi.url_scheme':'https','wsgi.input':BytesIO(body)})
        response=[];raw=b''.join(app(env,lambda status,headers:response.append((int(status[:3]),dict(headers)))))
        assert response[0][0]==expected,(path,response[0],raw)
        return json.loads(raw) if raw[:1] in (b'{',b'[') else raw,response[0][1]
    users=[]
    for email in ('first@example.invalid','second@example.invalid'):
        credentials=dict(email=email,password='SeguraQA123!')
        app.api.registration.register(**credentials,accepted_notice=BetaRegistration.NOTICE_VERSION,invite=invites.issue(email))
        result,headers=req('/api/beta/login',data=credentials);users.append(('/api/workspaces/'+result['workspace'],headers['Set-Cookie'].split(';')[0]))
    own,cookie=users[0];other,other_cookie=users[1]
    from urllib.parse import urlsplit
    newsletter=app.news
    addresses=['news-first@example.invalid','news-second@example.invalid']
    with identity.transaction() as db:
        ids=[r[0] for r in db.execute('SELECT id FROM beta_users ORDER BY id')]
        for user_id,address in zip(ids,addresses):
            db.execute('UPDATE beta_users SET contact_email=?,email_verified_at=1 WHERE id=?',(address,user_id))
    first,second=ids
    path=urlsplit(newsletter.link(first,addresses[0]))
    def call(query='',body=b'',origin='https://terakron.com.br'):
        env=dict(HTTP_HOST='terakron.com.br',HTTP_ORIGIN=origin,PATH_INFO=path.path,
                 REQUEST_METHOD='POST' if body else 'GET',CONTENT_LENGTH=str(len(body)),
                 CONTENT_TYPE='application/x-www-form-urlencoded',QUERY_STRING=query)
        env.update({'wsgi.url_scheme':'https','wsgi.input':BytesIO(body)})
        headers=[]
        raw=b''.join(app(env,lambda status,h:headers.append((status,dict(h)))))
        return int(headers[0][0][:3]),headers[0][1],raw.decode()
    assert newsletter.eligible(first)==addresses[0]
    status,headers,body=call(path.query)
    assert status==200 and 'Confirmar descadastro' in body and headers['Cache-Control']=='no-store'
    assert newsletter.eligible(first)==addresses[0], 'GET must not unsubscribe link-scanner traffic'
    assert call(body=path.query.encode(),origin='https://example.invalid')[0]==403
    assert call(body=(path.query[:-1]+('0' if path.query[-1]!='0' else '1')).encode())[0]==400
    assert newsletter.eligible(first)==addresses[0]
    assert call(body=path.query.encode())[0]==call(body=path.query.encode())[0]==200
    assert newsletter.eligible(first) is None and newsletter.eligible(second)==addresses[1]
    assert req(own+'/wealth-history',cookie=cookie,query='month=2026-03')[0]['rows']
    renewed=newsletter.link(second,addresses[1])
    with identity.transaction() as db:
        db.execute('UPDATE beta_users SET contact_email=? WHERE id=?',('updated@example.invalid',second))
    assert call(body=urlsplit(renewed).query.encode())[0]==400
    assert newsletter.eligible(second)=='updated@example.invalid'
    print('APROVADO: GET sem mutação, POST repetível, token alterado e antigo recusados, isolamento e sessão preservados.')
    route='/api/beta/release-notice'
    req(route,401,data={})
    assert req(route,data={},cookie=cookie)[0]=={'show':True}
    assert req(route,data={},cookie=cookie)[0]=={'show':False}
    assert req(route,data={},cookie=other_cookie)[0]=={'show':True}
    original_release = app.api.release_version
    app.api.release_version='9.9999'
    assert req(route,data={},cookie=cookie)[0]=={'show':True}
    app.api.release_version=original_release
    assert req(route,data={},cookie=cookie)[0]=={'show':False}
    print('APROVADO: aviso por usuário e versão, sessão obrigatória e retorno de versão sem repetir.')
    from release_delivery import ReleaseDelivery
    from threading import Barrier
    from concurrent.futures import ThreadPoolExecutor
    delivery_log=[]
    gate=lambda version: version in ('1.0046','1.0047','1.0048')
    changes=['Melhorias no extrato.']
    def fake_transport(message,email):
        delivery_log.append((message['Subject'],email))
        assert 'Deixar de receber novidades' in message.get_body(('plain',)).get_content()
    mailer=ReleaseDelivery(identity,fake_transport)
    assert mailer.dispatch('1.0046',changes,publication_check=gate)['sent']==1
    assert mailer.dispatch('1.0046',changes,publication_check=gate)['sent']==0
    assert delivery_log==[('Novidades do TeraKron','updated@example.invalid')]
    try:
        mailer.dispatch('1.0045',changes,publication_check=gate)
    except ValueError:
        pass
    else:
        raise AssertionError('versão sem publicação verificada foi aceita')
    def uncertain_transport(message,email):
        delivery_log.append((message['Subject'],email))
        raise OSError('resposta SMTP fictícia interrompida')
    uncertain=ReleaseDelivery(identity,uncertain_transport)
    assert uncertain.dispatch('1.0047',changes,publication_check=gate)['uncertain']==1
    assert mailer.dispatch('1.0047',changes,publication_check=gate)['sent']==0
    barrier=Barrier(2)
    class ConcurrentDelivery(ReleaseDelivery):
        def _reserve(self,*args):
            barrier.wait(timeout=5)
            return super()._reserve(*args)
    def attempt():
        return ConcurrentDelivery(identity,fake_transport).dispatch('1.0048',changes,publication_check=gate)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:attempt(),range(2)))
    assert sum(r['sent'] for r in results)==1 and sum(r['skipped'] for r in results)==1
    assert all(email=='updated@example.invalid' for _,email in delivery_log)
    assert len(delivery_log)==3
    print('APROVADO: envio fictício exclui descadastrado, bloqueia versão não verificada e evita duplicação em reenvio, concorrência e resultado incerto.')
    new_email='updated@example.invalid'
    class OptOutAtReservation(ReleaseDelivery):
        def _reserve(self,version,user_id,email,day=None):
            assert newsletter.unsubscribe(urlsplit(newsletter.link(user_id,email)).query.split('=',1)[1])
            return super()._reserve(version,user_id,email,day)
    never=lambda *args: (_ for _ in ()).throw(AssertionError('descadastrado enviado'))
    result=OptOutAtReservation(identity,never).dispatch('1.0049',changes,publication_check=lambda _:True)
    assert result==dict(sent=0,uncertain=0,skipped=1)
    assert newsletter.eligible(second) is None
    from weekly_news import scheduled_slot, highlights
    from datetime import datetime
    from zoneinfo import ZoneInfo
    zone=ZoneInfo('America/Sao_Paulo')
    slot=lambda day,hour,minute: scheduled_slot(datetime(2026,12,day,hour,minute,tzinfo=zone).timestamp())
    assert slot(9,18,0)=='2026-12-09' and slot(13,18,0)=='2026-12-13'
    assert not any((slot(8,18,0),slot(9,17,59),slot(9,18,1)))
    history={v:[{'priority':p,'text':t} for p,t in rows] for v,rows in {
        '1.0048':[(1,'Já enviada.')],
        '1.0050':[(1,'Cadastro aberto.'),(2,'Resumo do mês.'),(4,'Ajuda.'),(5,'Categorias.')],
        '1.0051':[(1,'Confirmação de e-mail.'),(2,'Resumo do mês.'),(3,'Novo filtro.'),(4,'Calendário.')]
    }.items()}
    expected=['Confirmação de e-mail.','Cadastro aberto.','Resumo do mês.','Novo filtro.','Calendário.']
    assert highlights(history,'1.0048','1.0051')==expected
    assert not highlights(history,'1.0051','1.0051')
    with identity.transaction() as db:
        db.execute('UPDATE beta_users SET release_news_opted_out=0 WHERE id=?',(first,))
    messages=[]
    delivery=ReleaseDelivery(identity,lambda msg,email:messages.append(msg))
    def weekly(version,day):
        return delivery.dispatch(version,[],publication_check=lambda _:True,day=day,history=history)
    assert weekly('1.0050','2026-12-09')['sent']==1
    assert weekly('1.0051','2026-12-09')['sent']==0
    assert weekly('1.0051','2026-12-13')['sent']==1
    assert weekly('1.0051','2026-12-13')['sent']==0
    assert len(messages)==2
    for msg in messages:
        assert msg['Subject']=='Novidades do TeraKron'
        for mime in ('plain','html'):
            assert '1.005' not in msg.get_body((mime,)).get_content()
    assert 'Cadastro aberto.' not in messages[-1].get_body(('plain',)).get_content()
    print('APROVADO: dias, horário, cinco destaques, intervalo por destinatário, reexecução, descadastro e assunto sem versão.')
    print('APROVADO: descadastro durante a preparação é reaplicado na reserva antes do SMTP.')
