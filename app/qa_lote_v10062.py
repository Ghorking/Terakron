"""Import comparison regressions in an isolated web workspace."""
from pathlib import Path


reference = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup = reference.read_text(encoding='utf-8').split('    time_columns=', 1)[0]
cases = '''
    from beta_writes import BoundAccounts
    token = cookie.split('=',1)[1]
    finance = app.api.writes.finance
    identity = logged['workspace']
    file_day = '2026-08-05'
    original_day = '2026-08-03'
    newer_day = '2026-08-04'

    def source(name, value, status='Realizado', proof=''):
        rows = [('data','descricao','tipo','valor','conta','estado','data_conferencia'),
                (file_day,name,'Receita',value,'Banco QA',status,proof)]
        return post('/imports/preview',200,**payload(name,'csv',rows))

    def choice(preview, *, reference=None):
        row = preview['rows'][0]
        assert not row['errors'], row
        report = post('/imports/candidates',200,preview_id=preview['preview_id'],line=row['line'],window_days=3)
        if reference is None:
            return report
        match = next(item for item in report['candidates'] if item['reference']==reference)
        return dict(line=row['line'],reference=reference,signature=match['signature'],window_days=3)

    def confirm(preview, *args, **options):
        return post('/imports/commit',*args,preview_id=preview['preview_id'],lines=[preview['rows'][0]['line']],
                    allow_duplicates=False,**options)

    plan_in_march = post('/planned',201,request_key='forecast-hint-march-qa',account_id=bank,
                         kind='income',amount='73.15',expected_day='2026-03-02',description='Depósito previsto QA')
    post('/planned',201,request_key='forecast-hint-february-qa',account_id=bank,
         kind='income',amount='45.55',expected_day='2026-02-28',description='Depósito de fevereiro QA')
    post('/planned',201,request_key='forecast-hint-distance-qa',account_id=bank,
         kind='income',amount='26.90',expected_day='2026-03-14',description='Recebimento de outra semana QA')
    isolated = post('/accounts',201,request_key='forecast-hint-isolated-qa',name='Outra conta para previsão QA',
                    amount='0',initial_day='2025-01-01',account_type='unclassified')['id']
    post('/planned',201,request_key='forecast-hint-other-account-qa',account_id=isolated,
         kind='income',amount='36.10',expected_day='2026-03-02',description='Recebimento em outra conta QA')
    hint_file = payload('previsoes-aviso','csv',[
        STATEMENT[1],('03/03/2026','Banco QA crédito A','8','73,15','','1000,00'),
        ('03/03/2026','Banco QA crédito B','9','73,14','','1000,00'),
        ('01/03/2026','Banco QA crédito C','10','45,55','','1000,00'),
        ('03/03/2026','Banco QA crédito D','11','26,90','','1000,00'),
        ('03/03/2026','Banco QA crédito E','12','36,10','','1000,00'),
        ('03/03/2026','Banco QA débito F','13','','-73,15','1000,00'),
    ])
    default_preview = post('/imports/preview',200,default_account_id=bank,**hint_file)
    assert all('possible_forecast' not in row for row in default_preview['rows'])
    report_preview = post('/imports/preview',200,default_account_id=bank,include_forecast_hints=True,**hint_file)
    assert [row.get('possible_forecast',False) for row in report_preview['rows']]==[
        True,False,False,False,False,False],report_preview
    assert all(not row['errors'] and not row['duplicates'] for row in report_preview['rows']),report_preview
    assert 'Compare' in confirm(report_preview,400)['error']
    selected = choice(report_preview,reference='p:e:'+str(plan_in_march['id']))
    settled = confirm(report_preview,201,planning_realizations=[selected])
    assert settled['records'][0]['action']=='realized_plan',settled
    with finance.bound(token,identity) as (db,context):
        from beta_imports import WorkspaceImports
        receipt=WorkspaceImports(db,context.user_id,token,writable=False)
        assert receipt.recover_receipt(db,settled['batch_id'],'sessao-qa-posterior',context.user_id)==settled
        assert receipt.recover_receipt(db,settled['batch_id'],'sessao-qa-posterior',context.user_id+1) is None
        try:
            receipt.commit(dict(preview_id=settled['batch_id']), 'sessao-qa-posterior')
        except ValueError as error:
            assert 'sessão' in str(error)
        else:
            raise AssertionError('A recuperação de recibo não pode confirmar o lote da sessão anterior.')
        saved=db.execute('SELECT expected_day,realized_day,movement_id,state FROM lifecycle_entries WHERE id=?',
                         (plan_in_march['id'],)).fetchone()
        assert saved==('2026-03-02','2026-03-03',settled['records'][0]['id'],2),saved
    print('OK: sinal inicial encontra previsão exata, exclui centavo, mês, data, conta e natureza diferentes.')

    cent_plan = post('/planned',201,request_key='forecast-one-cent-qa',account_id=bank,
                     kind='income',amount='750.32',expected_day='2026-03-01',description='Recebimento mensal QA')
    cent_file = payload('recebimento-um-centavo-qa','csv',[
        STATEMENT[1],('02/03/2026','Recebimento mensal QA','10','750,31','','1000,00'),
        ('02/03/2026','Texto sem correspondência QA','11','750,33','','1000,00'),
        ('02/03/2026','Recebimento mensal QA','12','750,30','','1000,00'),
    ])
    cent_preview = post('/imports/preview',200,default_account_id=bank,include_forecast_hints=True,**cent_file)
    assert [r.get('forecast_difference') for r in cent_preview['rows']]==[1,None,None],cent_preview
    [cent_match] = choice(cent_preview)['candidates']
    assert (cent_match['cents'],cent_match['actual_cents'],cent_match['amount_difference_cents'])==(75032,75031,-1)
    selected_cent = choice(cent_preview,reference='p:e:'+str(cent_plan['id']))
    legacy_preview = post('/imports/preview',200,default_account_id=bank,**cent_file)
    assert not choice(legacy_preview)['candidates']
    assert 'Compare' in confirm(legacy_preview,400,planning_realizations=[selected_cent])['error']
    assert 'Compare' in confirm(cent_preview,400)['error']
    assert 'inválida' in confirm(cent_preview,400,planning_realizations=[selected_cent],
                                  forecast_new_lines=[cent_preview['rows'][0]['line']])['error']
    cent_receipt = confirm(cent_preview,201,planning_realizations=[selected_cent])
    assert confirm(cent_preview,201,planning_realizations=[selected_cent])==cent_receipt
    with finance.bound(token,identity) as (db,context):
        saved=db.execute('SELECT expected_day,realized_day,cents,movement_id FROM lifecycle_entries WHERE id=?',
                         (cent_plan['id'],)).fetchone()
        assert saved==('2026-03-01','2026-03-02',75031,cent_receipt['records'][0]['id']),saved
        evidence=json.loads(db.execute("SELECT after_data FROM audit_log WHERE entity='import_planning_realizations'").fetchone()[0])
        assert evidence['planned_cents']==75032 and evidence['actual_cents']==75031
    independent = post('/planned',201,request_key='forecast-explicit-new-qa',account_id=bank,
                       kind='income',amount='28.50',expected_day='2026-03-01',description='Outra receita QA')
    independent_preview = post('/imports/preview',200,default_account_id=bank,include_forecast_hints=True,
                               **payload('novo-explicito-qa','csv',[STATEMENT[1],('03/03/2026','Receita distinta QA','13','28,50','','1000,00')]))
    assert independent_preview['rows'][0]['possible_forecast']
    new_item = confirm(independent_preview,201,forecast_new_lines=[independent_preview['rows'][0]['line']])
    assert len(new_item['records'])==1
    with finance.bound(token,identity) as (db,context):
        assert db.execute('SELECT realized_day FROM lifecycle_entries WHERE id=?',(independent['id'],)).fetchone()==(None,)
    print('OK: um centavo exige evidência e confirmação, grava valor efetivo uma vez e preserva previsto na auditoria.')

    realized=post('/movements',201,request_key='match-outside-result-qa',account_id=bank,
                  kind='income',amount='11',day=original_day,description='Recebido distante')
    preview=source('Vincular distante','11')
    ref='m:'+str(realized['movement_id'])
    selected=choice(preview,reference=ref)
    with finance.bound(token,identity,write=True) as (db,context):
        bound=BoundAccounts(db,context.user_id,'qa-comparison',writable=True)
        for n in range(51):
            bound.add_movement(dict(account_id=bank,kind='income',amount='11',day=newer_day,
                                    description=f'Recebido próximo {n}'))
        balance_before=db.execute('SELECT sum(cents) FROM movements WHERE account_id=? AND deleted=0',(bank,)).fetchone()[0]
    assert ref not in [row['reference'] for row in choice(preview)['candidates']]
    linked=confirm(preview,201,existing_links=[selected])
    assert linked['records'][0]['id']==realized['movement_id'] and linked['linked_count']==1, linked
    with finance.bound(token,identity) as (db,context):
        assert db.execute('SELECT sum(cents) FROM movements WHERE account_id=? AND deleted=0',(bank,)).fetchone()[0]==balance_before
    print('OK P22-02: o realizado escolhido fora das 50 sugestões é vinculado sem duplicar dinheiro.')

    plan=post('/planned',201,request_key='planned-outside-result-qa',account_id=bank,
              kind='income',amount='12',expected_day=original_day,description='Previsto distante')
    preview=source('Realizar distante','12')
    ref='p:e:'+str(plan['id'])
    selected=choice(preview,reference=ref)
    with finance.bound(token,identity,write=True) as (db,context):
        account=BoundAccounts(db,context.user_id,'qa-comparison',writable=True)
        for n in range(51):
            account.entry_lifecycle.save(dict(account_id=bank,kind='income',state=1,amount='12',
                expected_day=newer_day,description=f'Previsto próximo {n}',request_key=f'forecast-fill-qa-{n}'))
    assert ref not in [row['reference'] for row in choice(preview)['candidates']]
    actual=confirm(preview,201,planning_realizations=[selected])
    assert actual['records'][0]['action']=='realized_plan',actual
    with finance.bound(token,identity) as (db,context):
        saved=db.execute('SELECT expected_day,realized_day,movement_id,state FROM lifecycle_entries WHERE id=?',(plan['id'],)).fetchone()
        assert saved==(original_day,file_day,actual['records'][0]['id'],2),saved
    print('OK P22-03: a previsão escolhida mantém data original e é realizada uma única vez.')

    reviewed=post('/movements',201,request_key='match-proof-intact-qa',account_id=bank,
                  kind='income',amount='13',day=file_day,description='Já conferido')
    proof='2026-08-06'
    post('/ledger-bulk-conference',201,request_key='keep-proof-qa',reconciled=True,day=proof,
         items=[dict(id=reviewed['id'],revision=reviewed['revision'])])
    preview=source('Arquivo já conciliado','13','Conciliado',proof)
    ref='m:'+str(reviewed['movement_id'])
    selection=choice(preview,reference=ref)
    hit=next(item for item in choice(preview)['candidates'] if item['reference']==ref)
    assert hit['already_reconciled'] and hit['reconciled_day']==proof
    with finance.bound(token,identity) as (db,context):
        evidence=db.execute('SELECT state,revision,reconciled_day,movement_id FROM lifecycle_entries WHERE id=?',(reviewed['id'],)).fetchone()
    wrong=confirm(preview,400,confirm_reconciliation=True,
                  conference_choices=[dict(selection,checked=True,reconciled_day='2026-08-07')])
    assert 'já está conciliado' in wrong['error'],wrong
    linked=confirm(preview,201,confirm_reconciliation=True,
                   conference_choices=[dict(selection,checked=True,reconciled_day=proof)])
    assert linked['records'][0]['id']==reviewed['movement_id'],linked
    with finance.bound(token,identity) as (db,context):
        assert db.execute('SELECT state,revision,reconciled_day,movement_id FROM lifecycle_entries WHERE id=?',(reviewed['id'],)).fetchone()==evidence
    print('OK: a importação vincula linha já conciliada e preserva a conferência original.')

    from beta_imports import WorkspaceImports
    from unittest.mock import patch
    reserve=post('/accounts',201,request_key='match-scope-reserve-qa',name='Reserva QA',amount='0',
                 initial_day='2025-01-01',account_type='unclassified')['id']
    other=post('/accounts',201,request_key='match-scope-other-qa',name='Outra QA',amount='0',
               initial_day='2025-01-01',account_type='unclassified')['id']
    columns=('data','descricao','tipo','valor','conta','conta_destino','estado')
    shapes=[
        ('movimento-combinacao-qa', [
            (file_day,'Mesmo crédito','Receita','21','Banco QA','','Realizado'),
            (newer_day,'Nova despesa','Despesa','22','Reserva QA','','Realizado'),
        ]),
        ('transferencia-combinacao-qa', [
            (file_day,'Transferência certa','Transferência','23','Banco QA','Reserva QA','Realizado'),
        ]),
        ('previsto-combinacao-qa', [
            (file_day,'Previsão legítima','Receita','24','Banco QA','','Previsto'),
            (newer_day,'Outra previsão','Despesa','25','Reserva QA','','Previsto'),
        ]),
    ]
    with finance.bound(token,identity,write=True) as (db,context):
        accounts=BoundAccounts(db,context.user_id,'qa-match-scope',writable=True)
        accounts.add_movement(dict(account_id=bank,day=file_day,kind='income',amount='21',description='Mesmo crédito'))
        accounts.transfers.save(dict(source_id=bank,destination_id=reserve,day=file_day,amount='23',description='Transferência certa'))
        accounts.entry_lifecycle.save(dict(account_id=bank,kind='income',state=1,amount='24',expected_day=file_day,
            description='Previsão legítima',request_key='forecast-scope-valid-qa'))
        for n in range(3):
            accounts.add_movement(dict(account_id=reserve,day=file_day,kind='income',amount='22',description=f'Crédito estranho {n}'))
            accounts.transfers.save(dict(source_id=bank,destination_id=other,day=file_day,amount='23',description=f'Transferência distinta {n}'))
            accounts.entry_lifecycle.save(dict(account_id=reserve,kind='income',state=1,amount='24',expected_day=file_day,
                description=f'Previsão estranha {n}',request_key=f'forecast-scope-noise-qa-{n}'))
    with patch.object(WorkspaceImports,'MAX_HISTORY_MATCHES',1):
        for name, body in shapes:
            preview=post('/imports/preview',200,**payload(name,'csv',[columns,*body]))
            assert len(preview['rows'])==len(body),preview
            assert all(not row['errors'] for row in preview['rows']),preview
            assert len(preview['rows'][0]['duplicates'])==1,preview
            assert all(not row['duplicates'] for row in preview['rows'][1:]),preview
            print(f'OK {name}: somente combinações efetivas contam no limite de correspondências.')

    from spreadsheet_import import SpreadsheetImport
    identifier_columns=('data','descricao','tipo','valor','conta','estado','id_externo')
    with patch.object(SpreadsheetImport,'is_legacy_namespace',side_effect=lambda name:name=='v0x'):
        with finance.bound(token,identity,write=True) as (db,context):
            db.execute("INSERT INTO import_batches(id,session_hash,source,filename,file_hash,result) VALUES ('legacy-batch','qa','indexed-identifiers','backup.csv','fixture','{}')")
            db.executemany("INSERT INTO import_records VALUES ('legacy-batch',?,'income',1,'indexed-identifiers',?,'hash-fixture')",
                           ((n, f'fixture-{n}') for n in range(1,2501)))
            db.execute("INSERT INTO import_records VALUES ('legacy-batch',2600,'income',1,'indexed-identifiers','v0x:retido','hash-fixture')")
            steps=[0]
            def measure():
                steps[0]+=1
                return 0
            db.set_progress_handler(measure,1)
            try:
                assert SpreadsheetImport.identifiers_for_source(db,'indexed-identifiers',['fixture-2500','novo'])=={'fixture-2500'}
                assert steps[0]<200,steps[0]
            finally:
                db.set_progress_handler(None,0)
            assert SpreadsheetImport.identifiers_for_source(db,'indexed-identifiers',['externo:retido'])=={'externo:retido'}
        rows=[identifier_columns,(file_day,'ID antigo QA','Receita','37','Banco QA','Realizado','externo:retido')]
        duplicate=post('/imports/preview',200,**payload('indexed-identifiers','csv',rows))['rows'][0]
        assert duplicate['errors'] and 'ID externo já utilizado' in duplicate['errors'][0],duplicate
        revised=post('/imports/preview',200,**payload('indexed-identifiers','csv',rows),
                     corrections=[dict(line=2,values={'id_externo':'novo'})])
        assert not revised['rows'][0]['errors'],revised
        committed=confirm(revised,201)
        assert committed['count']==1,committed
        print('OK: a importação procura só os IDs selecionados e preserva a deduplicação de prefixos antigos.')

    from card_invoices import CardInvoices
    from card_closing import CardClosing
    for n, (value, realized) in enumerate((('5',True),('7',True),('3',True),('40',False),('20',False))):
        purchase=dict(card_id=card,description=f'Compra QA {n}',amount=value,purchased=file_day,installments=1,
                      realize=realized,request_key=f'invoice-aggregation-qa-{n}')
        quote=post('/card-purchase-preview',200,**purchase)
        post('/card-purchases',201,expected_signature=quote['signature'],**purchase)
    due='2026-08-20'
    with finance.bound(token,identity) as (db,context):
        class Measured:
            def __init__(self,sql):
                self.sql=sql
                self.installment_rows=0
            @property
            def in_transaction(self):
                return self.sql.in_transaction
            def execute(self,statement,args=()):
                cursor=self.sql.execute(statement,args)
                if 'e.realized_day IS NOT NULL' not in statement or 'SELECT i.due' not in statement:
                    return cursor
                rows=cursor.fetchall()
                self.installment_rows+=len(rows)
                return rows
            def rollback(self):
                self.sql.rollback()
        measured=Measured(db)
        report=CardInvoices.for_month(measured,card,'2026-08')
        matched=next(item for item in report['invoices'] if item['due']==due)
        assert matched['purchase_cents']==1500 and matched['planned_cents']==6000,matched
        assert measured.installment_rows==2,measured.installment_rows
    print('OK: a leitura agrega parcelas em dois grupos e conserva o realizado e o previsto.')

    with finance.bound(token,identity,write=True) as (db,context):
        BoundAccounts(db,context.user_id,'qa-invoice-history',writable=True)
        events='INSERT INTO card_invoice_events(card_id,due,state,components,reason,command_key,payload_hash,actor) VALUES(?,?,?,?,?,?,?,?)'
        test_parts=lambda row:json.dumps([row[k] for k in CardClosing.COMPONENTS])
        db.execute(events,(card,due,'open','[]','reabertura fictícia','close-check-a-qa','hash-qa','qa'))
        event_id=db.execute(events,(card,due,'closed',test_parts(matched),'fechamento atual','close-check-b-qa','hash-qa','qa')).lastrowid
        def closing_steps():
            steps[0]=0
            db.set_progress_handler(measure,1)
            try:
                CardClosing.annotate(db,card,[matched])
            finally:
                db.set_progress_handler(None,0)
            return steps[0]
        baseline=closing_steps()
        db.executemany(events,((card,'2005-01-01','closed','[]','histórico fictício',f'history-closing-{n}','hash-qa','qa') for n in range(4000)))
        assert closing_steps() <= baseline + 20,(steps,baseline)
        assert matched['closed'] and matched['closing_event_id']==event_id and not matched['requires_review'],matched
    print('OK: consulta da fatura encontra o último evento no mês e ignora o histórico das outras competências.')

    planned_day='2026-08-06'
    paid_day='2026-08-07'
    with finance.bound(token,identity,write=True) as (db,context):
        BoundAccounts(db,context.user_id,'qa-payment-forecast',writable=True)
        plan_id=db.execute('INSERT INTO card_payment_plans(card_id,invoice_due,source_id,day,cents) VALUES(?,?,?,?,?)',
                           (card,due,bank,planned_day,1500)).lastrowid
    payment=dict(request_key='payment-planned-date-qa',card_id=card,source_id=bank,invoice_due=due,
                 plan_id=plan_id,day=paid_day,amount='15')
    quote=post('/card-payment-preview',200,**payment)
    paid=post('/card-payments',201,expected_signature=quote['signature'],**payment)['payment_id']
    with finance.bound(token,identity) as (db,context):
        dates=db.execute('SELECT e.expected_day,e.realized_day FROM lifecycle_entries e JOIN card_payments p ON p.entry_id=e.id WHERE p.id=?',(paid,)).fetchone()
        assert dates==(planned_day,paid_day),dates
    print('OK: o pagamento realizado em outro dia preserva a data originalmente prevista.')

    cancellation=dict(request_key='payment-reinstate-plan-qa',payment_id=paid,reason='Pagamento cancelado QA',
                      confirm_limit_exceeded=False)
    quote=post('/card-payment-cancel-preview',200,request_key='prever-pagamento-reinstate-qa',payment_id=paid)
    cancelled=post('/card-payment-cancel',200,expected_signature=quote['signature'],**cancellation)
    assert post('/card-payment-cancel',200,expected_signature=quote['signature'],**cancellation)==cancelled
    with finance.bound(token,identity) as (db,context):
        history=db.execute('SELECT source_id,day,cents,payment_id FROM card_payment_plans WHERE card_id=? AND invoice_due=? ORDER BY id',(card,due)).fetchall()
        assert history==[(bank,planned_day,1500,paid),(bank,planned_day,1500,None)],history
        invoice=next(item for item in CardInvoices.for_month(db,card,'2026-08')['invoices'] if item['due']==due)
        assert invoice['paid_cents']==0 and invoice['payment_plan']['day']==planned_day,invoice
    print('OK: cancelar o pagamento recupera a previsão uma vez e mantém o histórico da anterior.')

    from card_payments import CardPayments
    from cards import Cards
    alternative=dict(card_data,command_key='card-opening-two-dues-qa',name='Cartão dois vencimentos QA',
        initial_balance='-20',opening_dues=[dict(day='2026-08-07',cents=500),dict(day='2026-08-23',cents=1500)])
    with finance.bound(token,identity,write=True) as (db,context):
        accounts=BoundAccounts(db,context.user_id,'qa-forecast-due-month',writable=True)
        cards=Cards(accounts)
        quote=cards.preview_registration(alternative)
        other_card=cards.create(dict(alternative,expected_signature=quote['signature']))['card_id']
        db.executemany('INSERT INTO card_payment_plans(card_id,invoice_due,source_id,day,cents) VALUES(?,?,?,?,?)',
                       ((other_card,'2026-08-07',bank,'2026-09-01',500),
                        (other_card,'2026-08-23',bank,'2026-09-02',1500)))
    with finance.bound(token,identity) as (db,context), patch.object(CardInvoices,'for_month',wraps=CardInvoices.for_month) as month_reads:
        projected=list(CardPayments.forecast_parts(db,other_card,'2026-09-01','2026-10-01',bank))
        assert month_reads.call_count==1,month_reads.call_args_list
        assert sorted(projected)==[('2026-09-01',bank,500,True,'2026-08-07'),
                                   ('2026-09-02',bank,1500,True,'2026-08-23')],projected
    print('OK: duas previsões de outra competência consultam a fatura uma vez e preservam os dias e valores.')

    late_bank=post('/accounts',201,request_key='forecast-late-bank-qa',name='Conta pagadora recente QA',
                   amount='50',initial_day='2026-08-23',account_type='unclassified')['id']
    linked=dict(alternative,command_key='forecast-late-card-qa',name='Cartão de duas competências QA',
                payment_account_id=late_bank)
    with finance.bound(token,identity,write=True) as (db,context):
        cards=Cards(BoundAccounts(db,context.user_id,'qa-forecast-bank-opening',writable=True))
        quote=cards.preview_registration(linked)
        linked_card=cards.create(dict(linked,expected_signature=quote['signature']))['card_id']
    with finance.bound(token,identity) as (db,context):
        invoices=CardInvoices.for_month(db,linked_card,'2026-08')['invoices']
        assert {i['due']:i['remaining_cents'] for i in invoices}=={'2026-08-07':500,'2026-08-23':1500},invoices
        projected=list(CardPayments.forecast_parts(db,linked_card,'2026-08-01','2026-09-01',late_bank))
        assert projected==[('2026-08-23',late_bank,1500,False,'2026-08-23')],projected
    statement=request(workspace+'/statement/2026-08',200,query=f'account_id={late_bank}&include_planned=1')[0]
    invoice_rows=[(r['day'],r['cents']) for r in statement['rows'] if r.get('card_id')==linked_card]
    assert invoice_rows==[('2026-08-23',-1500)],invoice_rows
    print('OK: projeção automática respeita a abertura da conta pagadora e conserva as duas dívidas no cartão.')

    from datetime import date, timedelta
    with finance.bound(token,identity,write=True) as (db,context):
        BoundAccounts(db,context.user_id,'qa-invoice-plans-period',writable=True)
        def monthly_invoice_steps():
            steps[0]=0
            db.set_progress_handler(measure,1)
            try:
                return CardInvoices.for_month(db,other_card,'2026-08'),steps[0]
            finally:
                db.set_progress_handler(None,0)
        baseline,baseline_steps=monthly_invoice_steps()
        older_days=[(date(1990,1,1)+timedelta(days=number)).isoformat() for number in range(1400)]
        db.executemany('INSERT INTO card_payment_plans(card_id,invoice_due,source_id,day,cents) VALUES(?,?,?,?,?)',
                       ((other_card,day,bank,day,25) for day in older_days))
        after,after_steps=monthly_invoice_steps()
        assert after==baseline and [i['payment_plan']['cents'] for i in after['invoices']]==[500,1500],after
        assert after_steps<=baseline_steps+80,(baseline_steps,after_steps)
    print(f'OK: leitura das previsões da competência preservada após incluir 1.400 outras ({baseline_steps} e {after_steps} instruções SQLite).')

    export=[('Data','Lançamentos','Ag./Origem','Valor (R$)','Saldo (R$)'),
            ('2026-07-10 22:08:00','Débito com parênteses','0042','(R$ 12,34)','87,66'),
            ('2026-07-11 29:90:00','Horário inválido','0042','R$ 5,00','92,66')]
    response=post('/imports/preview',200,**payload('itau-formato-valor-qa','xlsx',export),
                  import_profile='account-itau',default_account_id=bank)
    first,second=response['rows']
    assert not first['errors'] and first['kind']=='expense' and first['cents']==1234,first
    print('OK: o extrato aceita valor contábil com moeda e parênteses como saída.')
    assert first['day']=='2026-07-10' and second['errors'] and second['error_field']=='day',response
    print('OK: extrato conserva o dia do horário válido e aponta o campo diante de hora impossível.')

    from audit_trail import AuditTrail
    with finance.bound(token,identity,write=True) as (db,context):
        audit=AuditTrail(BoundAccounts(db,context.user_id,'qa-audit-page-seek',writable=True))
        first_page=audit.list(limit=10)
        cursor=first_page['next_before']
        assert cursor is not None
        def audit_page_steps():
            steps[0]=0
            db.set_progress_handler(measure,1)
            try:
                return audit.list(before=cursor,limit=10),steps[0]
            finally:
                db.set_progress_handler(None,0)
        baseline,baseline_steps=audit_page_steps()
        db.executemany("INSERT INTO audit_log(actor,action,entity,operation) VALUES('qa',?,'movements','insert')",
                       ((f'evento-{number}',) for number in range(2500)))
        after,after_steps=audit_page_steps()
        assert after==baseline and max(row['id'] for row in after['rows'])<cursor
        assert after_steps<=baseline_steps+15,(baseline_steps,after_steps)
    print(f'OK: abrir uma página anterior ignora 2.500 eventos recentes pelo identificador ({baseline_steps} e {after_steps} instruções SQLite).')

    from beta_runtime import BetaQueries
    from card_purchases import CardPurchases
    from contextlib import nullcontext
    from types import SimpleNamespace
    with finance.bound(token,identity,write=True) as (db,context):
        cursor,accounts_id=db.execute(
            'SELECT max(p.id),c.account_id FROM card_purchases p JOIN cards c ON c.id=p.card_id WHERE p.card_id=?',
            (card,)).fetchone()
        assert cursor
        queries=BetaQueries(SimpleNamespace(connection=lambda *_:nullcontext(db)),None)
        def purchase_page_steps():
            steps[0]=0
            db.set_progress_handler(measure,1)
            try:
                return queries.card_purchases(token,identity,card,cursor),steps[0]
            finally:
                db.set_progress_handler(None,0)
        baseline,baseline_steps=purchase_page_steps()
        assert baseline['rows']
        purchases=CardPurchases(BoundAccounts(db,context.user_id,'qa-purchase-page-seek',writable=True))
        with purchases.write_scope():
            for number in range(700):
                entry=db.execute(
                    "INSERT INTO lifecycle_entries(state,kind,account_id,description,cents,expected_day) "
                    "VALUES(1,'expense',?, ?, 25, '2026-08-04')",
                    (accounts_id,f'Previsão de compra fictícia {number}')).lastrowid
                purchase=db.execute('INSERT INTO card_purchases(card_id,entry_id,installments) VALUES(?,?,1)',
                                    (card,entry)).lastrowid
                db.execute("INSERT INTO card_installments VALUES(?,1,25,'2026-08-10','2026-08-20')",(purchase,))
        after,after_steps=purchase_page_steps()
        assert after==baseline
        assert after_steps<=baseline_steps+80,(baseline_steps,after_steps)
    print(f'OK: abrir a página de compras anterior ignora 700 compras recentes pelo identificador ({baseline_steps} e {after_steps} instruções SQLite).')

    from beta_identity import AccessDenied
    with patch.object(finance.identity,'transaction',wraps=finance.identity.transaction) as transactions:
        with finance.bound(token,identity) as (db,context):
            assert db.execute('SELECT name FROM accounts WHERE id=?',(bank,)).fetchone()==('Banco QA',)
        assert len(transactions.call_args_list)==3
        assert all(call.kwargs=={'write':False} for call in transactions.call_args_list)
    try:
        with finance.bound(token,identity) as (db,context):
            assert db.execute('SELECT 1').fetchone()==(1,)
            finance.identity.logout(token)
    except AccessDenied:
        pass
    else:
        raise AssertionError('A leitura deve ser descartada quando a sessão termina antes da resposta.')
    print('OK: consultas não reservam escrita no banco de identidade e continuam revalidando a sessão ao sair.')
'''
exec(compile(setup + cases, str(reference), 'exec'))
