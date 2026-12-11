"""HTTP/SQLCipher coverage of independently planned installments."""
from pathlib import Path


fixture = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup = fixture.read_text(encoding='utf-8').split('    edit_card = dict(', 1)[0]
cases = r'''
    from unittest.mock import patch
    from card_purchases import CardPurchases
    from card_import_parts import CardImportParts
    from finance_validation import FinanceValidationError

    def preview(title, amount, count='', first='', mode='total', forecasts=False, *,
                holder='', invoice='2026-05', status='realizado'):
        rows = [('data','descricao','tipo','valor','estado','titular'),
                ('04/05/2026',title,'despesa',amount,status,holder)]
        values=dict(parcelas=count,parcela_inicial=first,modo_valor=mode,
                    gerar_previstas='sim' if forecasts else '')
        return post('/imports/preview',200,**payload(title.split()[0].casefold(), 'csv',rows),
                    default_card_id=card,default_invoice_month=invoice,
                    corrections=[{'line':2,'values':values}])

    def statement(month):
        return request(workspace+f'/card-statement/{card}',200,query='month='+month)[0]

    def get_purchase(identity):
        return request(workspace+f'/card-purchase/{identity}',200)[0]

    blank=preview('SEM OPCAO QA 1/3','14,20')
    assert blank['rows'][0]['installments']==1 and 'planned_installment_count' not in blank['rows'][0],blank
    for extension in ('csv','xlsx'):
        rows=[('data','descricao','tipo','valor','estado','parcelas','parcela_inicial')]
        for index,(count,start) in enumerate((('',''),('  ',' '),('2,00','1.0'),('5.0','3,0'),
                                              ('0,0',''),('-2',''),('2,50',''),('texto',''),('1.000','')),1):
            rows.append(('04/05/2026',f'Quantidade de parcela QA {index}','despesa','15,00','realizado',count,start))
        quantities=post('/imports/preview',200,**payload(f'quantidade-parcelas-{extension}',extension,rows),
                        default_card_id=card,default_invoice_month='2026-05')['rows']
        assert [row['installments'] for row in quantities[:4]]==[1,1,2,5],quantities
        assert all(not row['errors'] and row['invoice_due']=='2026-05-20' for row in quantities[:4]),quantities
        assert all(row['error_field']=='installments' for row in quantities[4:]),quantities
    invalid=preview('DESALINHADA QA 7/12','24,90','12','8','installment',forecasts=True)
    assert invalid['rows'][0]['error_field']=='installments',invalid

    holders=request(workspace+f'/card-members/{card}',200)[0]
    holder=next(member['name'] for member in holders if member['kind']=='main')
    view=preview('ASSINATURA QA 7/12','24,90','12','7','installment',forecasts=True,holder=holder)
    row=view['rows'][0]
    assert not row['errors'] and row['cents']==row['card_committed_cents']==2490,row
    assert row['planned_installment_count']==5 and row['installment_hint']==dict(number=7,total=12),row
    fields=dict(preview_id=view['preview_id'],lines=[2],allow_duplicates=False)
    auth=cookie.split('=',1)[1]
    original_create=CardPurchases.create
    def fail_first_batch(service,data):
        if data['command_key'].endswith('_part_9'):
            raise FinanceValidationError('Falha fictícia na primeira importação parcelada.')
        return original_create(service,data)
    with patch.object(CardPurchases,'create',fail_first_batch):
        rejected=post('/imports/commit',400,**fields)
        assert 'Falha fictícia' in rejected['error'],rejected
    with app.api.writes.finance.bound(auth,logged['workspace']) as (db,_):
        assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='card_import_parts'").fetchone()
        assert not db.execute('SELECT 1 FROM card_purchases').fetchone()
    balances={item['id']:item['cents'] for item in request(workspace+'/accounts',200)[0]}
    receipt=post('/imports/commit',201,**fields)
    assert post('/imports/commit',201,**fields)==receipt
    [entry]=receipt['records']
    parts=entry['planned_installments']
    assert [(p['number'],p['due'],p['cents']) for p in parts]==[
        (8,'2026-06-20',2490),(9,'2026-07-20',2490),(10,'2026-08-20',2490),
        (11,'2026-09-20',2490),(12,'2026-10-20',2490)],parts
    assert get_purchase(entry['purchase_id'])['entry']['realized']
    assert get_purchase(entry['purchase_id'])['imported_part']==dict(number=7,total=12)
    assert 'imported_schedule' not in get_purchase(entry['purchase_id'])
    series=request(workspace+f"/card-purchase/{entry['purchase_id']}",200,query='schedule=1')[0]
    assert [slot['display_number'] for slot in series['imported_schedule']]==list(range(7,13)),series
    assert sum(slot['cents'] for slot in series['imported_schedule'])==14940,series
    assert all(not get_purchase(part['purchase_id'])['entry']['realized'] for part in parts)
    history=request(workspace+f'/card-purchases/{card}',200)[0]['rows']
    assert {r['id']:r['imported_part']['number'] for r in history}=={
        entry['purchase_id']:7,**{p['purchase_id']:p['number'] for p in parts}},history
    assert statement('2026-05')['rows'][0]['installment_label']=='7/12'
    june=statement('2026-06')
    assert june['rows'][0]['installment_label']=='8/12' and june['rows'][0]['state']=='Previsto',june
    assert june['summary']['planned_cents']==2490 and june['summary']['purchase_cents']==0,june
    after_import={item['id']:item['cents'] for item in request(workspace+'/accounts',200)[0]}
    assert after_import[bank]==balances[bank]
    changes=[after_import[key]-value for key,value in balances.items() if after_import[key]!=value]
    assert changes==[-2490],after_import

    def compare(view):
        return post('/imports/candidates',200,preview_id=view['preview_id'],line=2,window_days=3)

    incoming=preview('ASSINATURA QA 8/12','24,90',holder=holder,invoice='2026-06')
    exact=compare(incoming)
    [match]=exact['candidates']
    assert match['reference']==f"card-part:{parts[0]['purchase_id']}" and match['invoice_due']=='2026-06-20',exact
    assert (match['number'],match['total'],match['cents'])==(8,12,2490),exact
    assert not exact['ambiguous'] and exact['requires_user_selection'],exact
    assert compare(incoming)==exact
    for different in (
        preview('ASSINATURA QA 8/12','24,91',holder=holder,invoice='2026-06'),
        preview('ASSINATURA QA 8/12','24,90',holder=holder,invoice='2026-07'),
        preview('ASSINATURA QA 8/12','24,90',invoice='2026-06'),
        preview('ASSINATURA QA 8/12','24,90',holder=holder,invoice='2026-06',status='previsto'),
    ):
        assert not compare(different)['candidates'],different
    next_purchase=get_purchase(parts[0]['purchase_id'])
    assert not next_purchase['entry']['realized']
    assert incoming['rows'][0]['card_part_comparable']
    choice=dict(line=2,reference=match['reference'],signature=match['signature'])
    commit=dict(preview_id=incoming['preview_id'],lines=[2],allow_duplicates=False)
    post('/imports/commit',400,**commit)
    post('/imports/commit',400,**commit,card_part_links=[dict(choice,signature='0'*64)])
    original_realize=CardImportParts.realize
    def fail_after_reusing(*args):
        original_realize(*args)
        raise FinanceValidationError('Falha fictícia após reaproveitar a previsão.')
    with patch.object(CardImportParts,'realize',side_effect=fail_after_reusing):
        error=post('/imports/commit',400,**commit,card_part_links=[choice])
        assert 'Falha fictícia' in error['error'],error
    assert get_purchase(parts[0]['purchase_id'])==next_purchase
    stale=preview('ASSINATURA QA 8/12','24,90',holder=holder,invoice='2026-06')
    [stale_match]=compare(stale)['candidates']
    saved=post('/imports/commit',201,**commit,card_part_links=[choice])
    assert post('/imports/commit',201,**commit,card_part_links=[choice])==saved
    assert saved['linked_count']==1 and saved['created_count']==0 and saved['realized_plan_count']==1,saved
    assert saved['records'][0]['purchase_id']==parts[0]['purchase_id'],saved
    assert saved['records'][0]['action']=='realized_card_plan',saved
    with app.api.writes.finance.bound(auth,logged['workspace']) as (db,_):
        assert db.execute('SELECT count(*) FROM card_purchases').fetchone()[0]==6
        assert db.execute("SELECT count(*) FROM audit_log WHERE entity='import_links' AND after_data LIKE ?",
                          ('%'+saved['batch_id']+'%',)).fetchone()[0]==1
    stale_link=dict(line=2,reference=stale_match['reference'],signature=stale_match['signature'])
    post('/imports/commit',400,preview_id=stale['preview_id'],lines=[2],allow_duplicates=True,
         card_part_links=[stale_link])
    assert {row['id']:row['cents'] for row in request(workspace+'/accounts',200)[0]}[bank]==balances[bank]
    actual=statement('2026-06')['rows'][0]
    assert actual['state']=='Confirmado' and actual['installment_label']=='8/12',actual
    assert not compare(stale)['candidates']
    assert statement('2026-07')['rows'][0]['state']=='Previsto'
    purchase=get_purchase(parts[0]['purchase_id'])
    post('/card-bulk-conference',201,request_key='conciliar-parcela-data-prevista-qa',reconciled=True,day='',
         items=[dict(id=purchase['id'],revision=purchase['entry']['revision'])])
    checked=get_purchase(purchase['id'])['entry']
    assert checked['reconciled_day']==checked['expected_day']=='2026-05-04',checked
    assert statement('2026-07')['rows'][0]['state']=='Previsto'
    for allow in (False,True):
        duplicate_series=preview('CONTRATO DUPLICADO QA 1/2','2,10','2','1','installment',True,holder=holder)
        post('/imports/commit',201,preview_id=duplicate_series['preview_id'],lines=[2],allow_duplicates=allow)
    uncertain=compare(preview('CONTRATO DUPLICADO QA 2/2','2,10',holder=holder,invoice='2026-06'))
    assert uncertain['ambiguous'] and not uncertain['candidates'],uncertain
    print('APROVADO: reaproveitamento explícito da mesma previsão, com recibo idempotente, reversão integral, saldo bancário preservado e assinatura obsoleta recusada.')

    # Quota validada em modo total e divisão assimétrica dos centavos.
    uneven=preview('CENTAVOS QA 1/3','100,00','3','1',forecasts=True)
    assert uneven['rows'][0]['cents']==3334,uneven
    def fail_second_part(service,data):
        if data['command_key'].endswith('_part_3'):
            raise FinanceValidationError('Falha fictícia da última parcela para testar atomicidade.')
        return original_create(service,data)
    with app.api.writes.finance.bound(auth,logged['workspace']) as (db,_):
        before=db.execute('SELECT count(*) FROM card_purchases').fetchone()[0]
    request_body=dict(preview_id=uneven['preview_id'],lines=[2],allow_duplicates=False)
    with patch.object(CardPurchases,'create',fail_second_part):
        rejected=post('/imports/commit',400,**request_body)
        assert 'Falha fictícia' in rejected['error'],rejected
    with app.api.writes.finance.bound(auth,logged['workspace']) as (db,_):
        assert db.execute('SELECT count(*) FROM card_purchases').fetchone()[0]==before
        assert not db.execute('SELECT 1 FROM card_import_parts WHERE batch_id=?',(uneven['preview_id'],)).fetchone()
        assert not db.execute('SELECT 1 FROM import_batches WHERE id=?',(uneven['preview_id'],)).fetchone()
    final=post('/imports/commit',201,**request_body)
    assert [part['cents'] for part in final['records'][0]['planned_installments']]==[3333,3333],final
    source=payload('parcela-avulsa-xp','xlsx',[
        ('Data','Estabelecimento','Portador','Valor','Parcela'),
        ('04/05/2026','PARCELA AVULSA XP QA','','14,20','2 de 5'),
        ('04/05/2026','ÚLTIMA PARCELA XP QA','','19,80','5 de 5'),
    ])
    separate=post('/imports/preview',200,**source,default_card_id=card,default_invoice_month='2026-05',import_profile='card-xp')
    fields=dict(preview_id=separate['preview_id'],lines=[2,3],allow_duplicates=False)
    recorded=post('/imports/commit',201,**fields)
    assert len(recorded['records'])==2 and post('/imports/commit',201,**fields)==recorded
    for item,number,cents in zip(recorded['records'],(2,5),(1420,1980)):
        assert 'planned_installments' not in item,item
        identity=item['purchase_id']
        saved=get_purchase(identity)
        assert saved['imported_part']==dict(number=number,total=5),saved
        assert len(saved['allocations'])==1 and saved['entry']['cents']==cents,saved
        by_month=next(row for row in statement('2026-05')['rows'] if row['purchase_id']==identity)
        assert by_month['installment_label']==f'{number}/5',by_month
    renamed=dict(source,source='parcela-xp-renomeada')
    same_month=post('/imports/preview',200,**renamed,default_card_id=card,default_invoice_month='2026-05',import_profile='card-xp')
    assert any('parcela 2/5 da fatura 20/05/2026' in label for label in same_month['rows'][0]['duplicates']),same_month
    post('/imports/commit',400,preview_id=same_month['preview_id'],lines=[2],allow_duplicates=False)
    july=post('/imports/preview',200,**renamed,default_card_id=card,default_invoice_month='2026-07',import_profile='card-xp')
    assert all(not row['duplicates'] for row in july['rows']),july
    from spreadsheet_import import SpreadsheetImport
    import base64,csv,io

    for extension in ('csv','xlsx'):
        raw = request(workspace+f'/card-export/{card}',200,query=f'layout=spreadsheet&format={extension}',raw=True)[0]
        if extension=='csv':
            values=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')),delimiter=';')
            assert tuple(values.fieldnames)==SpreadsheetImport.HEADERS
            exported={row['Descrição']:row for row in values}
            assert exported['PARCELA AVULSA XP QA']['Repetição']=='2/5',exported
            assert exported['ÚLTIMA PARCELA XP QA']['Repetição']=='5/5',exported
        replay=post('/imports/preview',200,filename=f'exportado.{extension}',
                    content=base64.b64encode(raw).decode('ascii'),source=f'reimportacao-{extension}')
        indexed={row.get('description',row['raw'].get('descricao')):row for row in replay['rows']}
        for title,part,cents in [('PARCELA AVULSA XP QA',2,1420),('ÚLTIMA PARCELA XP QA',5,1980)]:
            row=indexed[title]
            assert not row['errors'] and row['installments']==1 and row['cents']==cents,row
            assert row['invoice_due']=='2026-05-20' and row['raw']['_native_installment_label']==f'{part}/5',row
            assert 'planned_installment_count' not in row,row
        month_raw = request(workspace+f'/card-export/{card}',200,
                            query=f'layout=spreadsheet&format={extension}&month=2026-08',raw=True)[0]
        month_preview=post('/imports/preview',200,filename=f'fatura-agosto.{extension}',
                           content=base64.b64encode(month_raw).decode('ascii'),source=f'fatura-agosto-{extension}')
        assert len(month_preview['rows'])==1,month_preview
        [month_row]=month_preview['rows']
        assert month_row['invoice_due']=='2026-08-20' and month_row['planned'],month_row
        assert month_row['raw']['_native_installment_label']=='10/12',month_row
    request(workspace+f'/card-export/{card}',400,query='layout=spreadsheet&month=2026-13')
    request(workspace+f'/card-export/{card}',400,query='layout=detail&month=2026-07')
    print('APROVADO: o modelo de exportação CSV e XLSX preserva parcela, descrição, fatura e valor na reimportação.')

    second_args=dict(card_data,name='Segundo cartão QA',request_key='second-holder-card-qa')
    second_quote=post('/card-preview',200,**second_args)
    second_card=post('/cards',201,**second_args,expected_signature=second_quote['signature'])['card_id']

    def member(target,key,name,active=True):
        return post('/card-member-save',201,request_key=key,card_id=target,
                    name=name,kind='dependent',active=active,expected_revision=0)['member_id']

    nadia=member(card,'mdw-nadia-qa','Nádia Modelo QA')
    member(second_card,'mdw-nadia-other-qa','Nádia Modelo QA')
    member(card,'mdw-joao-inactive-qa','João Inativo QA',False)
    member(card,'mdw-alvaro-accent-a-qa','Álvaro QA')
    member(card,'mdw-alvaro-accent-b-qa','Àlvaro QA')
    member(second_card,'mdw-marcia-other-qa','Márcia Outro QA')

    for extension,headers in [('xlsx',SpreadsheetImport.MODEL_HEADERS),('csv',SpreadsheetImport.HEADERS)]:
        rows=[headers]
        for name in ('NADIA MODELO QA','JOAO INATIVO QA','ALVARO QA','MARCIA OUTRO QA','DESCONHECIDO QA'):
            data={'Data':'07/08/2026','Data prevista':'07/08/2026','Descrição':name,
                  'Conta':'Cartão QA','Cartão':name,'Valor':'-10,00','Valor previsto':'-10,00',
                  'Tipo':'Despesa','Status':'Previsto'}
            rows.append(tuple(data.get(heading,'') for heading in headers))
        view=post('/imports/preview',200,**payload(f'portador-modelo-{extension}',extension,rows))
        accepted,*blocked=view['rows']
        assert not accepted['errors'] and accepted['card_id']==card and accepted['planned'],accepted
        for row,message in zip(blocked,('inativo neste cartão','ambíguo neste cartão','cadastrado em outro cartão','não encontrado neste cartão')):
            assert row['error_field']=='member_id' and message in row['errors'][0],row
        result=post('/imports/commit',201,preview_id=view['preview_id'],lines=[accepted['line']],allow_duplicates=True)
        identity=result['records'][0]['purchase_id']
        with app.api.writes.finance.bound(auth,logged['workspace']) as (db,_):
            assert db.execute('SELECT member_id FROM card_purchase_members WHERE purchase_id=?',(identity,)).fetchone()==(nadia,)
    print('APROVADO: XLSX e CSV do modelo ligam portador sem acento dentro do cartão e rejeitam inativo, ambíguo e outro cartão.')
    print('APROVADO: a importação avulsa mantém 2/5 e 5/5, registra um item por linha e confere duplicatas só na fatura correspondente.')
    print('APROVADO: parcela atual, próximas previsões independentes, centavos exatos e rollback integral do lote.')
'''
exec(compile(setup + cases, str(fixture), 'exec'))
