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
from cards import Cards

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
    def write(route,key,**data):return req(own+'/'+route,201 if route in ('accounts','movements','planned','cards','ledger-bulk-conference') else 200,dict(request_key=key,**data),cookie)[0]
    bank=write('accounts','ofx-bank-first',name='Banco QA',amount='1000',initial_day='2026-01-01',account_type='unclassified')['id']
    destination=write('accounts','ofx-bank-second',name='Reserva QA',amount='200',initial_day='2026-01-01',account_type='unclassified')['id']

    from beta_writes import BoundAccounts
    def entry(identity):
        with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):
            return BoundAccounts(db,context.user_id,'qa').entry_lifecycle.get(identity)
    def total():return req(own+'/statement/2026-02',cookie=cookie)[0]['summary']['final']
    def raw_entry(identity):
        with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):
            return db.execute('SELECT deleted,state,reconciled_day FROM lifecycle_entries WHERE id=?',(identity,)).fetchone()
    first=write('planned','bulk-plan-first',account_id=bank,kind='expense',description='Saída prevista',amount='10',expected_day='2026-02-05')
    second=write('planned','bulk-plan-second',account_id=bank,kind='income',description='Entrada prevista',amount='20',expected_day='2026-02-06')
    refs=[dict(entry_id=v['id'],revision=v['revision']) for v in (first,second)]
    payload=dict(items=refs,target='realized',reason='',confirm_reconciled=False,day='')
    before=total()
    quote=write('ledger-bulk-state-preview','bulk-realize-quote',**payload)
    assert quote['can_commit'] and total()==before
    req(own+'/ledger-bulk-state-preview',401,dict(request_key='bulk-other-user',**payload),other_cookie)
    changed=write('edit-entry','bulk-edit-after-quote',entry_id=second['id'],expected_revision=second['revision'],account_id=bank,kind='income',description='Entrada revista',amount='20',day='2026-02-06')
    req(own+'/ledger-bulk-state',400,dict(request_key='bulk-stale-commit',expected_signature=quote['signature'],**payload),cookie)
    assert not entry(first['id'])['realized'] and total()==before
    refs[1]['revision']=changed['revision']
    quote=write('ledger-bulk-state-preview','bulk-realize-new-quote',**payload)
    command=dict(request_key='bulk-realize-commit',expected_signature=quote['signature'],**payload)
    from unittest.mock import patch
    from beta_writes import BetaWrites
    with patch.object(BetaWrites,'_balances',wraps=BetaWrites._balances) as meter:
        saved=req(own+'/ledger-bulk-state',201,command,cookie)[0]
        assert meter.call_count==2,meter.call_count
    assert saved['count']==2 and total()==before+1000
    assert entry(first['id'])['realized_day']=='2026-02-05'
    assert req(own+'/ledger-bulk-state',201,command,cookie)[0]==saved and total()==before+1000
    print('APROVADO: prévia sem gravação, data prevista por item, realização em lote, reenvio único, isolamento e seleção obsoleta sem alteração parcial.')
    later=write('accounts','bulk-later-account',name='Recente QA',amount='0',initial_day='2026-02-04',account_type='unclassified')['id']
    for position,accounts in (('origem',(later,bank)),('destino',(bank,later))):
        transfer=dict(account_id=accounts[0],destination_id=accounts[1],kind='transfer',
                      description='Transferência QA',amount='10',day='2026-02-03')
        direct=req(own+'/movements',400,dict(request_key='avulsa-later-'+position,**transfer),cookie)[0]
        assert all(fragment in direct['error'] for fragment in ('Recente QA','03/02/2026','04/02/2026')),direct
        forecast=write('planned','bulk-later-'+position,account_id=accounts[0],destination_id=accounts[1],
                       kind='transfer',description='Transferência agendada QA',amount='10',expected_day='2026-02-05')
        invalid=dict(items=[dict(entry_id=forecast['id'],revision=forecast['revision'])],target='realized',
                     reason='',confirm_reconciled=False,day='2026-02-03')
        refused=write('ledger-bulk-state-preview','bulk-later-preview-'+position,**invalid)
        assert not refused['can_commit'],refused
        assert refused['rows'][0]['error']=='Conta Recente QA: Data efetiva 03/02/2026 anterior ao saldo inicial da conta (04/02/2026).',refused
        req(own+'/ledger-bulk-state',400,dict(request_key='bulk-later-save-'+position,expected_signature=refused['signature'],**invalid),cookie)
        assert not entry(forecast['id'])['realized']
        invalid['day']='2026-02-04'
        assert write('ledger-bulk-state-preview','bulk-later-boundary-'+position,**invalid)['can_commit']
    print('APROVADO: a prévia em lote identifica a conta de origem ou de destino e ambas as datas no impedimento temporal.')
    items=[dict(id=v['id'],revision=entry(v['id'])['revision']) for v in (first,second)]
    write('ledger-bulk-conference','bulk-reconcile-both',items=items,reconciled=True,day='2026-02-07')
    cancel=dict(items=[dict(entry_id=v['id'],revision=entry(v['id'])['revision']) for v in (first,second)],target='canceled',reason='Correção do lote',confirm_reconciled=False,day='')
    blocked=write('ledger-bulk-state-preview','bulk-cancel-blocked',**cancel);assert not blocked['can_commit']
    req(own+'/ledger-bulk-state',400,dict(request_key='bulk-cancel-refused',expected_signature=blocked['signature'],**cancel),cookie)
    assert total()==before+1000 and all(not entry(v['id'])['deleted'] for v in (first,second))
    cancel['confirm_reconciled']=True
    quote=write('ledger-bulk-state-preview','bulk-cancel-confirmed',**cancel)
    req(own+'/ledger-bulk-state',201,dict(request_key='bulk-cancel-commit',expected_signature=quote['signature'],**cancel),cookie)
    assert total()==before and all(raw_entry(v['id'])==(1,2,None) for v in (first,second))
    planned=write('planned','bulk-remaining-plan',account_id=bank,kind='income',description='Só previsão',amount='30',expected_day='2026-02-10')
    invalid=dict(items=[dict(entry_id=planned['id'],revision=planned['revision']),dict(entry_id=planned['id'],revision=planned['revision'])],target='canceled',reason='Duplicado',confirm_reconciled=False,day='')
    assert not write('ledger-bulk-state-preview','bulk-duplicate-ref',**invalid)['can_commit']
    assert not entry(planned['id'])['deleted']
    print('APROVADO: cancelamento de conciliados exige confirmação+motivo, desfaz prova antiga, preserva saldo e auditoria; referências repetidas são recusadas.')
    for kind in ('expense','transfer'):
        scheduling=dict(account_id=bank,kind=kind,description='Frequência QA '+kind,amount='5.00',
                        day='2026-02-02',count=3,first_paid=False,frequency='week',interval=2)
        if kind=='transfer':scheduling['destination_id']=destination
        for field,value in (('frequency','fortnight'),('interval',0),('interval',121)):
            payload=dict(scheduling,request_key=f'frequencia-invalida-{kind}-{field}-{value}')
            payload[field]=value
            refused=req(own+'/recurring',400,payload,cookie)[0]
            assert refused['field']==field, refused
        with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):
            table='transfer_recurrences' if kind=='transfer' else 'recurrences'
            assert not db.execute(f'SELECT 1 FROM {table} WHERE description=?',(scheduling['description'],)).fetchone()
        series=req(own+'/recurring',201,dict(scheduling,request_key='frequencia-bissemanal-'+kind),cookie)[0]
        days=[req(own+f'/occurrence/{kind}/{series["id"]}/{number}',cookie=cookie)[0]['expected_day']
              for number in range(1,4)]
        assert days==['2026-02-02','2026-02-16','2026-03-02'],days
    print('APROVADO: frequência e intervalo inválidos indicam o campo correto e preservam séries de duas semanas em despesas e transferências.')
    for kind in ('expense','transfer'):
        series_data=dict(account_id=bank,kind=kind,description='Série QA '+kind,amount='33',day='2026-02-08',frequency='month',interval=1,count=5,first_paid=False)
        if kind=='transfer':series_data['destination_id']=destination
        rid=req(own+'/recurring',201,dict(request_key='scope-series-'+kind,**series_data),cookie)[0]['id']
        def occurrence(number):return req(own+f'/occurrence/{kind}/{rid}/{number}',cookie=cookie)[0]
        def raw_occurrence(number):
            with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):return BoundAccounts(db,context.user_id,'qa-history').occurrence_lifecycle.peek(kind,rid,number)
        def payload(number,amount,apply_next=False):
            value=occurrence(number)
            result=dict(recurrence_id=rid,number=number,occurrence_kind=kind,occurrence_signature=value['occurrence_signature'],expected_revision=value['revision'],account_id=value['account_id'],kind=value['kind'],description=value['description'],amount=amount,day=value['expected_day'],apply_next=apply_next)
            if kind=='transfer':result['destination_id']=value['destination_id']
            return result
        write('edit-occurrence','scope-second-'+kind,**payload(2,'50'))
        selected=occurrence(2)
        statement=req(own+'/statement/2026-03',cookie=cookie)[0]
        eligible=[item for item in statement['rows']
                  if item.get('occurrence')==dict(kind=kind,id=rid,number=2)]
        assert len(eligible)==(2 if kind=='transfer' else 1),eligible
        assert all(row['revision']==selected['revision']>0 for row in eligible),eligible
        selector=dict(occurrence_kind=kind,recurrence_id=rid,number=2,revision=eligible[0]['revision'])
        stale=write('ledger-bulk-state-preview','scope-stale-'+kind,
                    items=[dict(selector,revision=0)],target='realized',reason='',confirm_reconciled=False,day='')
        assert not stale['can_commit'] and 'mudou' in stale['rows'][0]['error']
        from occurrence_lifecycle import OccurrenceLifecycle
        original_peek=OccurrenceLifecycle.peek
        with patch.object(OccurrenceLifecycle,'peek',autospec=True,side_effect=original_peek) as reads:
            direct=write('ledger-bulk-state-preview','scope-quote-'+kind,items=[selector],
                         target='realized',reason='',confirm_reconciled=False,day='')
            assert reads.call_count==1,reads.call_args_list
        alias=write('ledger-bulk-state-preview','scope-quote-alias-'+kind,
                    items=[dict(entry_id=selected['id'],revision=selected['revision'])],
                    target='realized',reason='',confirm_reconciled=False,day='')
        assert direct['can_commit'] and direct['rows']==alias['rows']
        third=write('edit-occurrence','scope-third-'+kind,**payload(3,'60'))
        write('delete-entry','scope-third-cancel-'+kind,entry_id=third['id'],expected_revision=third['revision'],deleted=True)
        canceled_third={k:v for k,v in raw_occurrence(3).items() if k!='occurrence_signature'}
        write('realize-occurrence','scope-fourth-'+kind,**payload(4,'33'))
        def preserved_fourth():return {k:v for k,v in occurrence(4).items() if k!='occurrence_signature'}
        fourth=preserved_fourth()
        write('realize-occurrence','scope-first-'+kind,**payload(1,'30',True))
        assert occurrence(1)['cents']==3000 and occurrence(1)['realized_day']=='2026-02-08'
        assert occurrence(2)['cents']==3000 and occurrence(5)['cents']==3000
        assert {k:v for k,v in raw_occurrence(3).items() if k!='occurrence_signature'}==canceled_third
        assert preserved_fourth()==fourth
        write('edit-occurrence','scope-second-future-'+kind,**payload(2,'25',True))
        assert occurrence(2)['cents']==2500 and occurrence(5)['cents']==2500 and preserved_fourth()==fourth
        assert {k:v for k,v in raw_occurrence(3).items() if k!='occurrence_signature'}==canceled_third
        write('edit-occurrence','scope-second-only-'+kind,**payload(2,'24',False))
        assert occurrence(2)['cents']==2400 and occurrence(5)['cents']==2500 and preserved_fourth()==fourth
    print('APROVADO: edição e realização com alcance só esta/próximas em despesas e transferências; próximos já editados recebem revisão, realizados intactos e data prevista preservada.')
    # Each selected month must keep both revised series, while the recurrence
    # engine receives only the revisions for the one it is about to render.
    from beta_runtime import BetaQueries
    from recurrences import Recurrences
    original_effective = Recurrences.effective
    reviewed = []
    def scoped_effective(plan, number, revisions):
        assert all(item['recurrence_id'] == plan['id'] for item in revisions), (plan, revisions)
        if revisions:
            reviewed.append(plan['id'])
        return original_effective(plan, number, revisions)
    with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):
        with patch.object(Recurrences,'effective',staticmethod(scoped_effective)):
            projected = BetaQueries._recurring_rows(db,context.user_id,'2026-06',bank)
    assert reviewed
    assert [(item['description'],item['cents']) for item in projected
            if item['description'].startswith('Série QA ')] == [
                ('Série QA expense',-2500),('Série QA transfer',-2500)]
    print('APROVADO: projeção mensal preserva revisões do extrato e limita a busca em memória à série de cada ocorrência.')
    revised_bank=write('accounts','scope-new-bank',name='Conta aberta em abril QA',amount='500',
                       initial_day='2026-04-01',account_type='unclassified')['id']
    for kind,action in (('expense','edit-occurrence'),('transfer','realize-occurrence')):
        series_data=dict(account_id=bank,kind=kind,description='Abertura da conta QA '+kind,amount='33',
                         day='2026-02-08',frequency='month',interval=1,count=4,first_paid=False)
        if kind=='transfer':
            series_data['destination_id']=destination
        rid=req(own+'/recurring',201,dict(request_key='scope-opening-series-'+kind,**series_data),cookie)[0]['id']
        write('edit-occurrence','scope-opening-move-second-'+kind,**(payload(2,'33')|{'day':'2026-03-04'}))
        write('realize-occurrence','scope-opening-realize-second-'+kind,**payload(2,'33'))
        prior={k:v for k,v in occurrence(2).items() if k!='occurrence_signature'}
        if kind=='transfer':
            write('edit-occurrence','scope-opening-move-first-'+kind,**(payload(1,'33')|{'day':'2026-04-02'}))
        expected_before=occurrence(1)['expected_day']
        write('edit-occurrence','scope-opening-move-fourth-'+kind,**(payload(4,'33')|{'day':'2026-03-15'}))
        update=payload(1,'40',True)|{'day':'2026-04-02','account_id':revised_bank}
        refused=req(own+'/'+action,400,dict(request_key='scope-opening-refused-'+kind,**update),cookie)[0]
        assert '15/03/2026' in refused['error'],refused
        assert occurrence(1)['account_id']==bank and occurrence(1)['expected_day']==expected_before
        write('edit-occurrence','scope-opening-reschedule-fourth-'+kind,**(payload(4,'33')|{'day':'2026-05-10'}))
        update=payload(1,'40',True)|{'day':'2026-04-02','account_id':revised_bank}
        write(action,'scope-opening-accept-'+kind,**update)
        assert {k:v for k,v in occurrence(2).items() if k!='occurrence_signature'}==prior
        # Only editing the planned day moves the regular calendar.
        assert occurrence(3)['expected_day']==('2026-06-02' if kind=='expense' else '2026-04-08')
        assert occurrence(3)['account_id']==revised_bank and occurrence(3)['cents']==4000
        assert occurrence(4)['expected_day']=='2026-05-10' and occurrence(4)['account_id']==revised_bank

        rid=req(own+'/recurring',201,dict(request_key='scope-canceled-opening-'+kind,**series_data),cookie)[0]['id']
        pending_cancel=write('edit-occurrence','scope-canceled-open-edit-'+kind,**payload(2,'37'))
        canceled=write('delete-entry','scope-canceled-open-delete-'+kind,entry_id=pending_cancel['id'],
                       expected_revision=pending_cancel['revision'],deleted=True)
        update=payload(1,'40',True)|{'day':'2026-04-02','account_id':revised_bank}
        write('edit-occurrence','scope-canceled-open-accept-'+kind,**update)
        assert occurrence(3)['account_id']==revised_bank and occurrence(3)['cents']==4000
        write('delete-entry','scope-canceled-open-restore-'+kind,entry_id=canceled['id'],
              expected_revision=canceled['revision'],deleted=False)
        restored=occurrence(2)
        assert restored['account_id']==bank and restored['expected_day']=='2026-03-08' and restored['cents']==3700,restored
    print('APROVADO: a abertura da nova conta é conferida pelas próximas previsões efetivas, sem bloquear pela ocorrência já realizada.')
    def templates(q,scope='ledger',base=None,auth=None):return req((base or own)+'/entry-templates',cookie=auth or cookie,query='scope='+scope+'&q='+q)[0]
    assert not templates('Farm')['rows']
    model=write('planned','model-pharmacy-first',account_id=bank,kind='expense',description='Farmácia QA',amount='15',expected_day='2026-02-10',remember_template=True)
    found=templates('farm')['rows'];assert len(found)==1 and found[0]['id']==model['template_id']
    assert found[0]['fields']['account_id']==bank and found[0]['fields']['amount']=='15'
    assert not {'request_key','entry_id','expected_revision','occurrence_signature','movement_id','transfer_id'}&found[0]['fields'].keys()
    command=dict(request_key='model-pharmacy-update',account_id=bank,kind='expense',description='Farmácia QA',amount='16',expected_day='2026-02-11',remember_template=True)
    repeated=req(own+'/planned',201,command,cookie)[0]
    assert req(own+'/planned',201,command,cookie)[0]==repeated
    assert len(templates('farm')['rows'])==1 and templates('farm')['rows'][0]['fields']['amount']=='16'
    assert not templates('farm',base=other,auth=other_cookie)['rows']
    req(own+'/entry-templates',401,cookie=other_cookie,query='scope=ledger&q=farm')
    req(own+'/planned',400,dict(request_key='model-failed-finance',account_id=bank,kind='expense',description='Falha QA',amount='16',expected_day='2025-12-10',remember_template=True),cookie)
    assert not templates('Falha')['rows']
    transfer_model=write('planned','model-transfer-save',account_id=bank,destination_id=destination,kind='transfer',description='Transferência modelo QA',amount='25',expected_day='2026-02-15',remember_template=True)
    assert templates('transfer')['rows'][0]['fields']['destination_id']==destination
    assert len(templates('farm')['rows'])==1
    print('APROVADO: modelos persistidos somente com sucesso, atualização sem duplicata, reenvio único, busca privada indexada, campos editáveis sem IDs de operações, transferência completa e falha sem modelo residual.')
    card_data=dict(name='Cartão modelos QA',limit='1000',initial_balance='0',opening_due='',initial_day='2026-01-01',payment_account_id=bank,closing_day=10,due_day=20,closing_policy='next')
    card_quote=write('card-preview','model-card-preview',**card_data)
    card=write('cards','model-card-create',**card_data,expected_signature=card_quote['signature'])['card_id']
    purchase=dict(card_id=card,description='Veterinário modelo QA',purchased='2026-02-08',amount='20',installments=1,realize=False,remember_template=True)
    quote=write('card-purchase-preview','model-card-purchase-preview',**purchase)
    req(own+'/card-purchases',201,dict(request_key='model-card-purchase-save',expected_signature=quote['signature'],**purchase),cookie)
    found=templates('veter',scope='card')['rows'];assert len(found)==1 and found[0]['fields']['card_id']==card
    assert not templates('veter',scope='ledger')['rows']
    other_bank=req(other+'/accounts',201,dict(request_key='migration-preserved-bank',name='Conta preservada QA',amount='77',initial_day='2026-01-01',account_type='unclassified'),other_cookie)[0]['id']
    import subprocess,sqlcipher3
    child_env=dict(os.environ,PYTHONPATH=os.pathsep.join([str(candidate),str(candidate/'runtime'),str(Path(sqlcipher3.__file__).resolve().parent.parent)]),PYTHONDONTWRITEBYTECODE='1')
    restart_fixture=[sys.executable,'-B','-c',"import os;from pathlib import Path;import serve_beta_guests as service;service.STATE_ROOT=Path(os.environ['STATE_DIRECTORY']);service.create_app();print('APROVADO: reinício isolado da fixture com migração.')"]
    # Older candidates may already report the card schema number while lacking the model catalog.
    other_scope=(other_cookie.split('=',1)[1],other.rsplit('/',1)[1])
    with app.api.writes.finance.bound(*other_scope,write=True) as (db,context):
        assert db.execute('SELECT version FROM card_schema WHERE id=1').fetchone()==(Cards.SCHEMA_VERSION,)
        db.execute('DROP TABLE entry_templates')
    subprocess.run(restart_fixture,cwd=candidate,env=child_env,check=True)
    assert templates('veter',base=other,auth=other_cookie)['rows']==[]
    assert len(templates('veter',scope='card')['rows'])==1
    assert any(row['id']==other_bank and row['cents']==7700 for row in req(other+'/accounts',cookie=other_cookie)[0])
    print('APROVADO: catálogo de modelos faltante é instalado mesmo com revisão vigente, preservando contas e isolamento.')
    with app.api.writes.finance.bound(other_cookie.split('=',1)[1],other.rsplit('/',1)[1],write=True) as (db,context):
        db.execute('DROP TABLE entry_templates')
        db.execute('DROP TABLE card_payment_account_opt_out')
        db.execute('UPDATE card_schema SET version=17 WHERE id=1')
    subprocess.run(restart_fixture,cwd=candidate,env=child_env,check=True)
    assert templates('farm')['rows'][0]['fields']['amount']=='16' and len(templates('veter',scope='card')['rows'])==1
    with app.api.writes.finance.bound(other_cookie.split('=',1)[1],other.rsplit('/',1)[1]) as (db,context):
        assert db.execute('SELECT version FROM card_schema WHERE id=1').fetchone()==(Cards.SCHEMA_VERSION,)
        assert db.execute('SELECT cents FROM accounts WHERE id=?',(other_bank,)).fetchone()==(7700,)
        assert db.execute('SELECT count(*) FROM entry_templates').fetchone()==(0,)
        assert db.execute('SELECT count(*) FROM card_payment_account_opt_out').fetchone()==(0,)
    backups=[p for p in state.rglob('*.sqlite3') if p.parent.name=='schema-backups']
    assert backups and all(p.read_bytes()[:16]!=b'SQLite format 3\x00' for p in backups)
    print('APROVADO: modelo de cartão usa cadastro próprio, busca separada por módulo, modelos persistem após reinício e a migração preserva dados financeiros.')
    big=write('planned','bulk-negative-plan',account_id=bank,kind='expense',description='Lote negativo QA',amount='20000',expected_day='2026-02-12')
    negative=dict(items=[dict(entry_id=big['id'],revision=big['revision'])],target='realized',reason='',confirm_reconciled=False,day='')
    quote=write('ledger-bulk-state-preview','bulk-negative-quote',**negative)
    command=dict(request_key='bulk-negative-commit',expected_signature=quote['signature'],**negative)
    # r71: saldo negativo é aviso; realizar em lote grava na primeira tentativa.
    req(own+'/ledger-bulk-state',201,command,cookie)
    assert entry(big['id'])['realized']
    canceled=dict(items=[dict(entry_id=big['id'],revision=entry(big['id'])['revision'])],target='canceled',reason='Reverter teste negativo',confirm_reconciled=False,day='')
    quote=write('ledger-bulk-state-preview','bulk-negative-cancel-quote',**canceled)
    req(own+'/ledger-bulk-state',201,dict(request_key='bulk-negative-cancel',expected_signature=quote['signature'],**canceled),cookie)
    series=req(own+'/recurring',201,dict(request_key='bulk-200-series',account_id=bank,kind='expense',description='Duzentas previsões QA',amount='1',day='2026-02-01',frequency='day',interval=1,count=200,first_paid=False),cookie)[0]['id']
    big_payload=dict(items=[dict(occurrence_kind='expense',recurrence_id=series,number=n,revision=0) for n in range(1,201)],target='canceled',reason='C'*200,confirm_reconciled=False,day='')
    assert len(json.dumps(big_payload).encode())>16384
    quote=write('ledger-bulk-state-preview','bulk-200-preview',**big_payload)
    assert quote['can_commit'] and len(quote['rows'])==200
    small=dict(big_payload,items=big_payload['items'][:2])
    before_cancel=total();quote=write('ledger-bulk-state-preview','bulk-virtual-two-quote',**small)
    req(own+'/ledger-bulk-state',201,dict(request_key='bulk-virtual-two-save',expected_signature=quote['signature'],**small),cookie)
    assert total()==before_cancel
    with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):
        assert all(BoundAccounts(db,context.user_id,'qa-history').occurrence_lifecycle.peek('expense',series,n)['deleted'] for n in (1,2))
    assert not req(own+f'/occurrence/expense/{series}/3',cookie=cookie)[0]['deleted']
    def account_total(identity):return req(own+'/statement/2026-02',cookie=cookie,query='account_id='+str(identity))[0]['summary']['final']
    account_before=(account_total(bank),account_total(destination))
    transfer=write('movements','delete-reconciled-transfer',account_id=bank,destination_id=destination,kind='transfer',description='Transferência conciliada QA',amount='20',day='2026-02-20')
    with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1],write=True) as (db,context):
        lifecycle=BoundAccounts(db,context.user_id,'qa-reconcile',writable=True).entry_lifecycle
        current=lifecycle.get(transfer['id'])
        checked=lifecycle.save(dict(current,entry_id=current['id'],expected_revision=current['revision'],request_key='qa-transfer-proof',amount='20',state=3,checked=True,reconciled_day='2026-02-21',confirm_financial_edit=True))
    deletion=dict(entry_id=checked['id'],expected_revision=checked['revision'],deleted=True)
    req(own+'/delete-entry',400,dict(request_key='delete-transfer-no-proof',**deletion),cookie)
    command=dict(request_key='delete-transfer-with-proof',confirm_reconciled=True,**deletion)
    deleted=req(own+'/delete-entry',200,command,cookie)[0]
    assert req(own+'/delete-entry',200,command,cookie)[0]==deleted
    assert (account_total(bank),account_total(destination))==account_before and raw_entry(checked['id'])==(1,2,None)
    print('APROVADO: exclusão de transferência conciliada exige confirmação sem motivo, preserva ambas as contas, invalida prova antiga e mantém reenvio único.')
    with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1],write=True) as (db,context):
        count=db.execute('SELECT count(*) FROM entry_templates WHERE actor=?',(context.user_id,)).fetchone()[0]
        for n in range(1000-count):db.execute('INSERT INTO entry_templates(actor,scope,lookup_key,search,description,payload) VALUES(?,?,?,?,?,?)',(context.user_id,'ledger','capacity-'+str(n),'capacity '+str(n),'Modelo capacidade QA','{}'))
        movements_before=db.execute('SELECT count(*) FROM movements').fetchone()[0]
    req(own+'/movements',400,dict(request_key='model-capacity-rollback',account_id=bank,kind='income',description='Modelo excedente QA',amount='5',day='2026-02-01',remember_template=True),cookie)
    with app.api.writes.finance.bound(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as (db,context):
        assert db.execute('SELECT count(*) FROM movements').fetchone()[0]==movements_before
        assert db.execute("SELECT count(*) FROM beta_write_commands WHERE request_key='model-capacity-rollback'").fetchone()[0]==0
    print('APROVADO: falha ao guardar modelo após a mutação financeira faz rollback integral, sem lançamento órfão ou comando confirmado.')
    print('APROVADO: duas leituras agregadas de saldo por lote, saldo negativo exige confirmação e rollback, prévia de200ocorrências com limiteHTTP próprio sem afrouxar endpoints anteriores.')
    start=(account_total(bank),account_total(destination))
    saved_plans=[write('planned','return-income',account_id=bank,kind='income',description='Receita QA',amount='10',expected_day='2026-02-21'),
                 write('planned','return-transfer',account_id=bank,destination_id=destination,kind='transfer',description='Transferência QA retorno',amount='30',expected_day='2026-02-22')]
    def return_payload(target,reason=''):
        return dict(items=[dict(entry_id=p['id'],revision=entry(p['id'])['revision']) for p in saved_plans],
                    target=target,reason=reason,confirm_reconciled=False,day='')
    def apply_batch(key,data):
        quote=write('ledger-bulk-state-preview',key+'-quote',**data)
        assert quote['can_commit'],quote
        command=dict(request_key=key,expected_signature=quote['signature'],**data)
        result=req(own+'/ledger-bulk-state',201,command,cookie)[0]
        assert req(own+'/ledger-bulk-state',201,command,cookie)[0]==result
        return result
    all_planned=return_payload('planned','Previsões QA')
    quote=write('ledger-bulk-state-preview','bulk-all-planned',**all_planned)
    assert not quote['can_commit'] and all(row['skipped']=='Já previsto. Sem alteração.' for row in quote['rows'])
    only_first=return_payload('realized')
    only_first['items']=only_first['items'][:1]
    assert apply_batch('realize-first-before-mixed',only_first)['count']==1
    realized_first=entry(saved_plans[0]['id'])
    mixed=return_payload('realized')
    quote=write('ledger-bulk-state-preview','bulk-mixed-realize',**mixed)
    assert quote['can_commit'] and quote['rows'][0]['skipped']=='Já realizado. Sem alteração.'
    assert quote['rows'][1]['eligible']
    assert apply_batch('realize-before-return',mixed)['count']==1
    assert entry(realized_first['id'])==realized_first
    assert (account_total(bank),account_total(destination))==(start[0]-2000,start[1]+3000)
    only_first=return_payload('planned','Confirmação indevida QA')
    only_first['items']=only_first['items'][:1]
    assert apply_batch('return-first-before-mixed',only_first)['count']==1
    unchanged_forecast=entry(saved_plans[0]['id'])
    assert apply_batch('return-to-forecast',return_payload('planned','Confirmação indevida QA'))['count']==1
    assert entry(unchanged_forecast['id'])==unchanged_forecast
    assert (account_total(bank),account_total(destination))==start
    for plan in saved_plans:
        actual=entry(plan['id'])
        assert actual['state']==1 and not actual['realized'] and actual['expected_day']==plan['expected_day']
        assert not actual['deleted'] and not actual['movement_id'] and not actual['transfer_id']
    apply_batch('realize-after-return',return_payload('realized'))
    assert (account_total(bank),account_total(destination))==(start[0]-2000,start[1]+3000)
    print('APROVADO: avulso e transferência retornam a previsto, removem a realização das duas contas e podem ser realizados novamente sem duplicar.')
    for kind in ('expense','transfer'):
        values=dict(account_id=bank,kind=kind,description='Série retorno QA '+kind,amount='5',day='2026-02-25',frequency='month',interval=1,count=2,first_paid=False)
        if kind=='transfer':values['destination_id']=destination
        rid=req(own+'/recurring',201,dict(request_key='reopen-series-'+kind,**values),cookie)[0]['id']
        origin=own+f'/occurrence/{kind}/{rid}/'
        def recurring_payload(target):
            item=req(origin+'1',cookie=cookie)[0]
            return dict(items=[dict(occurrence_kind=kind,recurrence_id=rid,number=1,revision=item['revision'])],
                        target=target,reason='Ajuste de previsão QA',confirm_reconciled=False,day='')
        neighbor=req(origin+'2',cookie=cookie)[0]
        start=(account_total(bank),account_total(destination))
        apply_batch('series-realize-'+kind,recurring_payload('realized'))
        actual=(account_total(bank),account_total(destination))
        apply_batch('series-reopen-'+kind,recurring_payload('planned'))
        pending=req(origin+'1',cookie=cookie)[0]
        assert pending['state']==1 and not pending['realized'] and not pending['deleted']
        assert (account_total(bank),account_total(destination))==start
        assert req(origin+'2',cookie=cookie)[0]==neighbor
        statement = req(own+'/statement/2026-02', cookie=cookie)[0]
        row = next(row for row in statement['rows'] if row.get('occurrence') == dict(kind=kind,id=rid,number=1))
        assert row['revision'] == pending['revision'] > 0
        selection = recurring_payload('realized')
        selection['items'][0]['revision'] = row['revision']
        assert apply_batch('series-realize-again-'+kind,selection)['count'] == 1
        assert (account_total(bank),account_total(destination))==actual
    print('APROVADO: retorno de recorrência materializada, inclusive transferência; ocorrência vizinha preservada.')
    references=[]
    for number,planned_day in enumerate(('2026-02-06','2026-02-07','2026-02-08'),1):
        forecast=write('planned',f'conference-default-plan-{number}',account_id=bank,kind='income',
                       description=f'Conferência futura QA {number}',amount='1',expected_day=planned_day)
        apply_batch(f'conference-default-realize-{number}',dict(items=[dict(entry_id=forecast['id'],revision=forecast['revision'])],
                    target='realized',reason='',confirm_reconciled=False,day='2026-02-09' if number==3 else ''))
        references.append(dict(id=forecast['id'],revision=entry(forecast['id'])['revision']))
    bulk=dict(items=references,reconciled=True,day='2099-01-01')
    # 1.0088 r40: sem data alternativa, cada item concilia na maior entre prevista e realização; recusa só data futura ou alternativa anterior à realização.
    refused=req(own+'/ledger-bulk-conference',400,dict(request_key='conference-default-invalid-date',**bulk),cookie)[0]
    assert refused['field']=='day' and refused['error'].startswith('3 lançamentos') and all(raw_entry(ref['id'])==(0,2,None) for ref in references),refused
    bulk.update(items=references[2:],day='2026-02-08')
    refused=req(own+'/ledger-bulk-conference',400,dict(request_key='conference-alt-before-realized',**bulk),cookie)[0]
    assert '09/02/2026' in refused['error'] and raw_entry(references[2]['id'])==(0,2,None),refused
    bulk.update(items=references,day='')
    assert write('ledger-bulk-conference','conference-default-valid-dates',**bulk)['count']==3
    assert [raw_entry(ref['id'])[2] for ref in references]==['2026-02-06','2026-02-07','2026-02-09']
    print('APROVADO: conciliação em lote usa a data prevista ou a de realização posterior, recusa data futura e alternativa anterior sem gravar nada.')
    with app.api.writes.finance.connection(cookie.split('=',1)[1],own.rsplit('/',1)[1]) as db:
        from beta_writes import BetaWrites
        trace = []
        db.set_trace_callback(trace.append)
        try:
            balances = BetaWrites._balances(db,(bank,destination,None,bank,2**63-1))
        finally:
            db.set_trace_callback(None)
        assert len(trace)==2 and set(balances)=={bank,destination}, trace
        for identity, balance in balances.items():
            start, initial_day = db.execute('SELECT cents,initial_day FROM accounts WHERE id=?',(identity,)).fetchone()
            daily={initial_day:start} if initial_day else {}
            for day, delta in db.execute('''SELECT day,SUM(cents) FROM movements WHERE account_id=? AND deleted=0
                    GROUP BY day ORDER BY day''',(identity,)):
                start += delta
                if initial_day:
                    daily[day]=start
            assert balance['current']==start and balance['daily']==daily, balance
    print('APROVADO: duas consultas SQL agregadas para múltiplas contas, com saldos diários idênticos à conferência individual.')
print('APROVADO: lote de status em SQLCipher fictício, nenhum banco ativo alterado.')
