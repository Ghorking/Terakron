"""Exercise prior-invoice settlement through the authenticated import HTTP routes."""
from pathlib import Path

reference=Path(__file__).parent/'qa_importacao_nativa_20261124.py'
setup=reference.read_text(encoding='utf-8').split('    edit_card = dict(',1)[0]
cases='''
    def invoice_for_month(month, amount, description):
        rows=[('Data','Descrição','Tipo','Valor','Cartão','Status'),(f'05/{month}/2026',description,'Despesa',amount,'Cartão QA','Realizado')]
        tested=post('/imports/preview',200,**payload('fixture-fatura-'+month,'xlsx',rows),default_invoice_month='2026-'+month)
        assert not tested['rows'][0]['errors'],tested
        result=post('/imports/commit',201,preview_id=tested['preview_id'],lines=[2],allow_duplicates=False,confirm_card_limit=True)
        return result['records'][0]['purchase_id']

    description='PAGTO. POR DEB EM C/C'
    def upload(month, day, opening, debit, source='bradesco-qa', credits=None, balance_day=None):
        rows=[
            ('Situação da Fatura: PAGO',),
            ('PESSOA TESTE - 9001',),
            ('Data','Histórico','','Valor (US$)','Valor (R$)'),
            (balance_day or day,'SALDO ANTERIOR','','0,00',opening),
            (day,description,'','0,00',debit),
            ('Total da fatura em Real:','','','','339,88'),
            ('Resumo das Despesas','Real'),
            ('Saldo Anterior',opening),
            ('(-)Pagamentos/Créditos:',credits if credits is not None else debit.lstrip('-'))]
        return payload(source,'xlsx',rows)|dict(default_card_id=card,default_invoice_month=month,import_profile='card-bradesco')

    def review(value, *, source_id=None):
        result=post('/imports/preview',200,**value)
        assert len(result['rows'])==1,result
        row=result['rows'][0]
        assert row.get('payment'),row
        body=dict(preview_id=result['preview_id'],line=row['line'])
        quote=post('/imports/payment-preview',200,**(body|({'source_id':source_id} if source_id else {})))
        return body,quote

    def remaining(month):
        invoices=request(workspace+f'/card-invoices/{card}',200)[0]['invoices']
        return next(row for row in invoices if row['due'] and row['due'].startswith(month))['remaining_cents']

    august_purchase=invoice_for_month('08','590,51','Compras de agosto QA')
    invoice_for_month('09','339,88','Compras de setembro QA')
    plan=dict(card_id=card,invoice_due='2026-08-20',state='closed',reason='Programar no dia seguinte QA',
        payment_mode='planned',payment=dict(source_id=bank,day='2026-08-21',amount='590,51'))
    plan_quote=post('/card-invoice-close-preview',200,request_key='prever-fechamento-bradesco-qa',**plan)
    post('/card-invoice-close',201,request_key='fechar-fatura-bradesco-qa',expected_signature=plan_quote['signature'],**plan)
    def august_invoice():
        return next(row for row in request(workspace+f'/card-invoices/{card}',200)[0]['invoices']
                    if row['due']=='2026-08-20')
    plan_id=august_invoice()['payment_plan']['id']
    filename=upload('2026-09','20/08','590,51','-590,51')
    summary_conflict=post('/imports/preview',200,**upload('2026-09','20/08','590,51','-590,51',credits='50,00'))
    assert 'diverge do resumo' in summary_conflict['rows'][0]['errors'][0] and not summary_conflict['rows'][0].get('payment')
    original=post('/movements',201,request_key='debito-agosto-qa',account_id=bank,description=description,
                  kind='expense',day='2026-08-20',amount='590.51')['id']
    balance=lambda:request(workspace+'/accounts',200)[0][0]['cents']
    after_existing=balance()
    body,quote=review(filename)
    assert quote['mode']=='link' and quote['remaining']==0 and quote['debit_id']==original,quote
    assert balance()==after_existing and remaining('2026-08')==59051
    separate_invoice=dict(card_id=card,description='Previsão de outra competência QA',purchased='2026-12-05',
                          amount='25',installments=1,realize=False)
    separate_quote=post('/card-purchase-preview',200,request_key='prever-outra-competencia-qa',**separate_invoice)
    post('/card-purchases',201,request_key='salvar-outra-competencia-qa',expected_signature=separate_quote['signature'],**separate_invoice)
    assert post('/imports/payment-preview',200,**body)['signature']==quote['signature']
    blocked=post('/imports/commit',400,preview_id=body['preview_id'],lines=[body['line']],allow_duplicates=True)
    assert 'linhas inválidas' in blocked['error']
    data=body|dict(source_id=bank,signature=quote['signature'],confirm_bank_negative=False)
    stale = post('/imports/payment',400,**(data|{'signature':'0'*64}))
    assert 'mudou' in stale['error']
    saved=post('/imports/payment',201,**data)
    assert saved['mode']=='link' and saved['remaining']==0
    assert balance()==after_existing and remaining('2026-08')==0 and remaining('2026-09')==33988
    assert not august_invoice().get('payment_plan')
    purchase_entry=request(workspace+f'/card-purchase/{august_purchase}',200)[0]['entry']
    update=post('/card-purchase-edit-preview',200,request_key='revisar-fatura-paga-qa',purchase_id=august_purchase,
        expected_revision=purchase_entry['revision'],description=purchase_entry['description'],day='2026-08-05',
        state='confirmed',amount='600',installments=1,first_installment=1,invoice_month='2026-08',category_id=None)
    revised_august=next(row for row in update['invoices'] if row['due']=='2026-08-20')
    assert (revised_august['remaining_cents'],revised_august['payment_status'])==(949,'partial'),revised_august
    assert remaining('2026-08')==0
    assert post('/imports/payment',201,**data)['payment_id']==saved['payment_id']
    _,repeated=review(filename|{'source':'arquivo-renomeado'})
    assert repeated['mode']=='registered' and repeated['payment_id']==saved['payment_id']
    debit_lines=[('Data','Descrição','Tipo','Valor','Conta'),('20/08/2026',description,'Despesa','590,51','Banco QA')]
    repeated_debit=post('/imports/preview',200,**payload('extrato-posterior','xlsx',debit_lines))
    assert 'já está representado' in repeated_debit['rows'][0]['errors'][0]
    nearby_lines=[debit_lines[0],('21/08/2026',description,'Despesa','590,51','Banco QA'),
                  ('21/08/2026','Compra distinta QA','Despesa','590,51','Banco QA')]
    nearby_bank=post('/imports/preview',200,**payload('compensacao-posterior-qa','xlsx',nearby_lines))
    assert 'já está representado' in nearby_bank['rows'][0]['errors'][0]
    assert not nearby_bank['rows'][1]['errors'],nearby_bank
    from beta_writes import BoundAccounts
    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,context):
        assert db.execute('SELECT deleted FROM movements WHERE id=?',(original,)).fetchone()==(1,)
        assert db.execute('SELECT movement_id FROM card_payment_source_debits WHERE payment_id=?',(saved['payment_id'],)).fetchone()==(original,)
        assert db.execute('SELECT payment_id FROM card_payment_plans WHERE id=?',(plan_id,)).fetchone()==(saved['payment_id'],)
        active=db.execute('SELECT count(*) FROM movements WHERE account_id=? AND day=? AND cents=? AND deleted=0',(bank,'2026-08-20',-59051)).fetchone()[0]
        assert active==1

    cancellation=post('/card-payment-cancel-preview',200,request_key='cancelar-agosto-previa-qa',payment_id=saved['payment_id'])
    post('/card-payment-cancel',200,request_key='cancelar-agosto-qa',payment_id=saved['payment_id'],reason='Conferência QA',
         expected_signature=cancellation['signature'],confirm_limit_exceeded=True)
    assert remaining('2026-08')==59051 and balance()==after_existing
    with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,context):
        assert db.execute('SELECT deleted FROM movements WHERE id=?',(original,)).fetchone()==(0,)

    invoice_for_month('07','650,00','Compras de julho QA')
    file_two=upload('2026-08','20/07','650,00','-590,51','bradesco-parcial-qa')
    payload_two, choose=review(file_two)
    assert choose['mode']=='choose',choose
    _,fresh=review(file_two,source_id=bank)
    assert fresh['mode']=='new' and fresh['remaining']==5949,fresh
    payment_two=post('/imports/payment',201,**(payload_two|dict(source_id=bank,signature=fresh['signature'],confirm_bank_negative=True)))
    assert payment_two['mode']=='new' and remaining('2026-07')==5949
    assert balance()==after_existing-59051
    post('/movements',201,request_key='recurso-fixture-bradesco-qa',account_id=bank,description='Crédito QA',
         kind='income',day='2026-07-01',amount='500')
    for index in range(2):
        post('/movements',201,request_key='debito-semelhante-qa-'+str(index),account_id=bank,description='Débito semelhante QA '+str(index),
             kind='expense',day='2026-07-21',amount='32')
    _,ambiguous=review(upload('2026-08','21/07','59,49','-32,00','bradesco-ambiguo-qa'))
    assert ambiguous['mode']=='pending' and 'débito semelhante' in ambiguous['message']
    post('/movements',201,request_key='compensacao-bradesco-qa',account_id=bank,
         description=description,kind='expense',day='2026-07-18',amount='19')
    _,posted_later=review(upload('2026-08','20/07','59,49','-19,00','bradesco-compensacao-qa'),source_id=bank)
    assert posted_later['mode']=='pending' and 'outra data' in posted_later['message'],posted_later
    post('/movements',201,request_key='compra-valor-igual-qa',account_id=bank,
         description='Compra distinta QA',kind='expense',day='2026-07-20',amount='42')
    _,unrelated=review(upload('2026-08','20/07','59,49','-42,00','bradesco-coincidencia-qa'),source_id=bank)
    assert unrelated['mode']=='pending' and 'débito semelhante' in unrelated['message'],unrelated
    partial_body, partial_quote=review(upload('2026-08','20/07','59,49','-11,00','bradesco-parcial-pequeno-qa'),source_id=bank)
    post('/imports/payment',201,**(partial_body|dict(source_id=bank,signature=partial_quote['signature'],confirm_bank_negative=True)))
    _, already_paid=review(upload('2026-08','19/07','59,49','-11,00','bradesco-repetido-outra-data-qa'))
    assert already_paid['mode']=='pending',already_paid
    _,missing=review(upload('2026-07','20/06','32,00','-32,00','bradesco-sem-fatura-qa'))
    assert missing['mode']=='pending',missing
    invoice_for_month('10','90,00','Compras de outubro QA')
    original_plan=post('/planned',201,request_key='previsao-pagamento-outubro-qa',account_id=bank,
        kind='expense',description=description,amount='90',expected_day='2026-10-20')
    paid_plan=post('/realize-entry',200,request_key='realizar-pagamento-outubro-qa',
        entry_id=original_plan['id'],expected_revision=original_plan['revision'],account_id=bank,
        kind='expense',description=description,amount='90',day='2026-10-20')
    post('/ledger-bulk-conference',201,request_key='conciliar-pagamento-outubro-qa',
        items=[dict(id=paid_plan['id'],revision=paid_plan['revision'])],reconciled=True,day='2026-10-21')
    def entry_state(eid):
        with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,context):
            return db.execute('SELECT state,reconciled_day,reason,revision,deleted FROM lifecycle_entries WHERE id=?',(eid,)).fetchone()
    original_state=entry_state(paid_plan['id'])
    oct_pay,oct_quote=review(upload('2026-11','20/10','90,00','-90,00','bradesco-outubro-qa'))
    assert oct_quote['mode']=='link',oct_quote
    oct_balance=balance()
    oct_result=post('/imports/payment',201,**(oct_pay|dict(source_id=bank,signature=oct_quote['signature'],confirm_bank_negative=False)))
    assert entry_state(paid_plan['id'])[3:]==(original_state[3]+1,1),(original_state,entry_state(paid_plan['id']))
    def history_payment():
        payments=request(workspace+f'/card-payments/{card}',200)[0]['rows']
        return next(p for p in payments if p['card_payment_id']==oct_result['payment_id'])
    assert history_payment()['can_cancel']
    cancel_quote=post('/card-payment-cancel-preview',200,request_key='prever-cancelamento-outubro-qa',payment_id=oct_result['payment_id'])
    assert entry_state(cancel_quote['payment']['entry_id'])[:3]==original_state[:3]
    post('/card-payment-cancel',200,request_key='reverter-vinculo-outubro-qa',payment_id=oct_result['payment_id'],
        reason='Reverter vínculo de teste',expected_signature=cancel_quote['signature'],confirm_limit_exceeded=True)
    assert entry_state(paid_plan['id'])==(*original_state[:3],original_state[3]+2,0),(original_state,entry_state(paid_plan['id']))
    assert balance()==oct_balance and remaining('2026-10')==9000
    assert not history_payment()['can_cancel']
    _, opening_mismatch = review(upload('2026-11','20/10','95,00','-90,00','bradesco-saldo-divergente-qa'))
    assert opening_mismatch['mode']=='pending' and 'saldo anterior do arquivo diverge' in opening_mismatch['message'],opening_mismatch
    post('/movements',201,request_key='debito-atrasado-outubro-qa',account_id=bank,
         description=description,kind='expense',day='2026-11-03',amount='90')
    delayed_balance=balance()
    late_body,late_quote=review(upload('2026-11','03/11','R$ 90,00','-R$ 90,00','bradesco-atrasado-qa'))
    assert late_quote['mode']=='link' and late_quote['due']=='2026-10-20',late_quote
    post('/imports/payment',201,**(late_body|dict(source_id=bank,signature=late_quote['signature'],confirm_bank_negative=False)))
    assert remaining('2026-10')==0 and balance()==delayed_balance
    timed=post('/imports/preview',200,**upload('2026-11','03/11/2026 13:45','90,00','-90,00','bradesco-horas-qa',
               balance_day='03/11/2026 00:00'),previous_preview=late_body['preview_id'])
    assert timed['rows'][0]['payment']['day']=='2026-11-03',timed
    too_old=post('/imports/preview',200,**upload('2026-11','20/09','90,00','-90,00','bradesco-fora-periodo-qa'),previous_preview=timed['preview_id'])
    assert too_old['rows'][0]['errors'] and not too_old['rows'][0].get('payment'),too_old

    other=post('/accounts',201,request_key='conta-independente-qa',name='Outra conta QA',initial_day='2026-01-01',amount='500',account_type='checking')['id']
    post('/movements',201,request_key='dedup-saldo-conta-qa',account_id=bank,
         description='Saldo de teste para deduplicação',kind='income',day='2026-10-28',amount='100')
    for idx, account in enumerate((bank,other,other)):
        post('/movements',201,request_key=f'dedup-conta-qa-{idx}',account_id=account,
             description='Lançamento da mesma data QA',kind='expense',day='2026-10-29',amount='17')
    from unittest.mock import patch
    from beta_imports import WorkspaceImports
    dedup_rows=[('Data','Descrição','Tipo','Valor','Conta'),
                ('29/10/2026','Lançamento da mesma data QA','Despesa','17','Banco QA')]
    with patch.object(WorkspaceImports,'MAX_HISTORY_MATCHES',1):
        dedup_preview=post('/imports/preview',200,**payload('dedup-historico-conta-qa','xlsx',dedup_rows),previous_preview=too_old['preview_id'])
    assert len(dedup_preview['rows'][0]['duplicates'])==1,dedup_preview
    for idx, cents in enumerate(('18','19')):
        post('/movements',201,request_key=f'dedup-outro-valor-qa-{idx}',account_id=bank,
             description='Outro valor na mesma data QA',kind='expense',day='2026-10-29',amount=cents)
    with patch.object(WorkspaceImports,'MAX_HISTORY_MATCHES',1):
        amount_match=post('/imports/preview',200,**payload('dedup-historico-valor-qa','xlsx',dedup_rows),
                          previous_preview=dedup_preview['preview_id'])
    assert amount_match['rows'][0]['duplicates']==dedup_preview['rows'][0]['duplicates'],amount_match
    from urllib.parse import urlencode
    for day_query, value in (('291026','-17.00'),('29/10/26','−R$ 17,00'),('29102026','-17,00')):
        filtered=request(workspace+'/statement/2026-10',200,query=urlencode(dict(account_id=bank,column_date=day_query,column_amount=value)))[0]
        assert [(item['day'],item['cents']) for item in filtered['rows']]==[('2026-10-29',-1700)],filtered
    unaccented=request(workspace+'/statement/2026-10',200,query=f'account_id={bank}&description=LANCAMENTO%20DA%20MESMA%20DATA')[0]
    assert [item['description'] for item in unaccented['rows']]==['Lançamento da mesma data QA'],unaccented

    essential=[('Data','Descrição','Tipo','Valor'),('23/10/2026','Somente dados obrigatórios QA','Despesa','12,00')]
    previous_preview=amount_match['preview_id']
    for extension in ('csv','xlsx'):
        minimum_preview=post('/imports/preview',200,**payload('colunas-obrigatorias-qa-'+extension,extension,essential),
                             default_account_id=other,previous_preview=previous_preview)
        previous_preview=minimum_preview['preview_id']
        row=minimum_preview['rows'][0]
        assert row['errors']==[] and row['account']=='Outra conta QA' and row['planned'],row
    card_account=next(item['account_id'] for item in request(workspace+'/cards',200)[0] if item['id']==card)
    min_card=post('/imports/preview',200,**payload('cartao-quatro-colunas-qa','xlsx',essential),default_account_id=card_account,
                  previous_preview=previous_preview)
    previous_preview=min_card['preview_id']
    row=min_card['rows'][0]
    assert row['errors']==[] and row['card_id']==card and any('Titular em branco' in note for note in row['notices']),row
    installment_header=('Data','Descrição','Tipo','Valor','Cartão','Titular','Status','Parcelas','Parcela inicial')
    installment_rows=[installment_header,('09/10/2026','Parcelas antigas QA','Despesa','25','Cartão QA','Titular','Realizado',5.0,4.0)]
    installment_preview=post('/imports/preview',200,**payload('parse-parcelas-xlsx-qa','xlsx',installment_rows),previous_preview=previous_preview)
    row=installment_preview['rows'][0]
    assert row['errors']==[] and row['card_committed_cents']==1000,row
    split_columns=('Data','Histórico','Docto','Crédito (R$)','Débito (R$)','Saldo (R$)')
    split_rows=[split_columns,('24/10/2026','Débito com moeda QA','','R$ 0,00','R$ 14,20','R$ 300,00'),
                ('25/10/2026','Crédito com moeda QA','','R$ 21,70','R$ 0,00','R$ 321,70')]
    previous_preview=installment_preview['preview_id']
    for extension in ('csv','xlsx'):
        split_preview=post('/imports/preview',200,**payload('extrato-com-moeda-qa-'+extension,extension,split_rows),
                           default_account_id=other,import_profile='account-bradesco',previous_preview=previous_preview)
        previous_preview=split_preview['preview_id']
        assert [(row['errors'],row['kind'],row['cents']) for row in split_preview['rows']]==[([], 'expense',1420),([], 'income',2170)],split_preview
    signed_csv=[('date','title','amount'),('2026-10-03','Pagamento recebido','30.00'),
                ('2026-10-04','Estorno operador QA','35.00'),('2026-10-06','Compra inequívoca QA','55.00')]
    signed_preview=post('/imports/preview',200,**payload('fatura-positivos-qa','csv',signed_csv),
                        default_card_id=card,import_profile='card-nubank',default_invoice_month='2026-10',
                        previous_preview=previous_preview)
    payments,credit,ordinary=signed_preview['rows']
    assert payments['errors'] and credit['errors'] and ordinary['errors']==[],signed_preview
    xp_csv=[('Extrato de teste XP',),('Movimentação','Liquidação','Lançamento','Valor (R$)','Saldo (R$)'),
            ('14/10/26','15/10/26','Crédito liquidado QA','R$ 29,50','R$ 29,50'),
            ('15/10/26','16/10/26','Valor pendente de revisão QA','','R$ 29,50'),
            ('Lançamentos futuros',),('15/10/26','20/10/26','A liquidar QA','R$ 24,00','R$ 53,50')]
    xp_payload=payload('xp-liquidacao-qa','csv',xp_csv)|dict(default_account_id=other)
    xp_preview=post('/imports/preview',200,**xp_payload,import_profile='account-xp',previous_preview=signed_preview['preview_id'])
    assert len(xp_preview['rows'])==2,xp_preview
    liquidated,incomplete=xp_preview['rows']
    assert liquidated['errors']==[] and liquidated['day']=='2026-10-15' and liquidated['cents']==2950,liquidated
    assert incomplete['errors'] and incomplete['line']==4,incomplete
    wrong_bank=post('/imports/preview',400,**xp_payload,import_profile='account-itau')
    assert 'identificado como XP' in wrong_bank['error'],wrong_bank
    envelopes=app.api.writes.finance.envelopes
    with patch.object(envelopes,'open',wraps=envelopes.open) as unwrap:
        reopened=post('/imports/preview',200,**xp_payload,import_profile='account-xp',previous_preview=xp_preview['preview_id'])
    assert unwrap.call_count==1,unwrap.call_args_list
    from file_imports import Imports
    authorized_cookie=cookie
    try:
        cookie=''
        with patch.object(Imports,'prepare_preview',side_effect=AssertionError('Arquivo lido sem autorização.')):
            request(workspace+'/imports/preview',401,xp_payload)
    finally:
        cookie=authorized_cookie
    statement=[('Período de 01/10/2026 a 20/10/2026',),('Data','Histórico','Documento','Valor','Saldo'),
               ('20/10','Movimento no último dia QA','99','10,00','100,00'),
               ('21/10','Movimento fora do período QA','100','20,00','120,00')]
    bounded=post('/imports/preview',200,**payload('extrato-limites-do-periodo-qa','csv',statement),default_account_id=other,
                 previous_preview=reopened['preview_id'])
    first,outside=bounded['rows']
    assert first['errors']==[] and first['day']=='2026-10-20',first
    assert outside['errors'],outside
print('APROVADO: pagamento anterior Bradesco, vínculo, débito único, recusa de duplicação, idempotência, cancelamento, parcial, competência ausente e débito em atraso.')
'''
exec(compile(setup+cases,str(reference),'exec'))
