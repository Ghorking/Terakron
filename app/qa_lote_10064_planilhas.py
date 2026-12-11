"""Regressões de integridade na leitura de CSV e de planilhas bancárias."""
from pathlib import Path


reference = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup = reference.read_text(encoding='utf-8').split('    edit_card = dict(', 1)[0]
cases = r'''
    from sys import argv

    header = ('data','tipo','valor','descricao','conta')
    movement = ('04/05/2026','despesa','19,78','Compra de teste','Banco QA')

    def verify(name, check):
        if len(argv)==1 or name in argv[1:]:
            check()
            print('OK '+name)

    def blank_tail():
        prefix = b'sep=;\r\n'+csv_data([(*header,'','')])
        accepted = prefix+csv_data([(*movement,'','')])
        inputs = dict(filename='colunas-vazias.csv',source='qa-colunas-vazias')
        result=post('/imports/preview',200,**inputs,content=b64encode(accepted).decode())
        assert [(r['line'],r['cents'],r['errors']) for r in result['rows']]==[(3,1978,[])],result
        rejected = prefix+csv_data([(*movement,'Valor sem cabeçalho','')])
        error=post('/imports/preview',400,**inputs,content=b64encode(rejected).decode())
        assert 'linha 3' in error['error'].lower() and 'sem cabeçalho' in error['error'],error

    def select_worksheet():
        def upload(second_title, second_rows):
            book=Workbook()
            book.active.title='Lancamentos'
            for row in (header,movement):
                book.active.append(row)
            extra=book.create_sheet(second_title)
            for row in second_rows:
                extra.append(row)
            with BytesIO() as file:
                book.save(file)
                return dict(filename='duas-abas.xlsx',source='qa-duas-abas',content=b64encode(file.getvalue()).decode())
        refusal=post('/imports/preview',400,**upload('Agosto',(header,movement)))
        assert 'mais de uma aba' in refusal['error'],refusal
        valid=post('/imports/preview',200,**upload('Instruções',[('Preencha a aba Lancamentos.',)]))
        assert len(valid['rows'])==1 and not valid['rows'][0]['errors'],valid

    def multiline_csv_numbering():
        multiline = ('04/05/2026','despesa','15,70','Texto em duas\nlinhas','Banco QA')
        for prefix in (b'', b'sep=;\r\n\r\n'):
            content=prefix+csv_data([header,multiline,movement])
            result=post('/imports/preview',200,filename='linhas-fisicas.csv',
                        source='qa-linhas-fisicas',content=b64encode(content).decode())
            extra = 2 if prefix else 0
            assert [r['line'] for r in result['rows']]==[2+extra,4+extra],result
            assert not result['rows'][-1]['errors'],result

    def spaced_holder():
        rows=[
            ('Fatura fictícia',), ('TITULAR - 1111',), INVOICE[2],
            ('05/10','Compra do titular','','0,00','31,01'), (),
            ('PESSOA ADICIONAL - 2222',), (), ('', '', '', ''), INVOICE[2],
            ('06/10','Compra de outro cartão','','0,00','32,02'),
        ]
        for extension in ('csv','xlsx'):
            parsed_rows=parsed(payload('portador-com-espaco',extension,rows))
            assert [(line,r['cartao'],r['_bradesco_card_last_four']) for line,r in parsed_rows]==[
                (4,'TITULAR','1111'),(10,'PESSOA ADICIONAL','2222')
            ],parsed_rows

    def overlapping_summary():
        base=[
            ('Fatura fictícia',), ('TITULAR - 1111',), INVOICE[2],
            ('20/09','SALDO ANTERIOR','','0,00','590,51'),
            ('20/09','PAGAMENTO','','0,00','-590,51'),
            ('05/10','Outra compra','','0,00','15,30'),
            ('Total da fatura em Real:',),
            ('Saldo Anterior','590,51'),
            ('(-)Pagamentos/Créditos:','590,51'),
        ]
        for extra, expected in [('590,51', True), ('500,00', False)]:
            rows=base+[('(-)Pagamentos/Créditos:',extra),('(-)Pagamentos/Créditos:','590,51')]
            preview=post('/imports/preview',200,**payload('resumo-repetido-'+extra,'xlsx',rows),
                         default_card_id=card,default_invoice_month='2026-10',import_profile='card-bradesco')
            first, purchase=preview['rows']
            assert bool(first.get('payment'))==expected,first
            assert not purchase['errors'],purchase
            if not expected:
                assert 'diverge do resumo' in first['errors'][0],first

    def payment_after_blank():
        prefix=[('Fatura',),('TITULAR - 1111',),INVOICE[2],('20/09','SALDO ANTERIOR','','0,00','590,51')]
        payment=('20/09','PAGAMENTO','','0,00','-590,51')
        options=[
            ([(),('', '', '')],True),
            ([('20/09','Outra compra','','0,00','15,30')],False),
            ([('OUTRO PORTADOR - 2222',),INVOICE[2]],False),
        ]
        for gap, expected in options:
            rows=parsed(payload('saldo-e-pagamento-e-intervalo','xlsx',prefix+gap+[payment]))
            assert bool(rows[-1][1].get('_bradesco_payment_cents'))==expected,rows

    def iso_column_filter():
        from urllib.parse import urlencode
        post('/movements',201,request_key='data-iso-qa',account_id=bank,
             kind='income',description='Movimento ISO QA',day='2026-08-06',amount='39.78')
        values=dict(account_id=bank,column_date='2026-08-06')
        summary=request(workspace+'/statement/2026-08',200,query=urlencode(values))[0]
        assert [(r['day'],r['description']) for r in summary['rows']]==[('2026-08-06','Movimento ISO QA')],summary
        buy=dict(card_id=card,description='Compra ISO QA',purchased='2026-08-06',
                 amount='18',installments=1,realize=True)
        quote=post('/card-purchase-preview',200,request_key='compra-iso-previa-qa',**buy)
        post('/card-purchases',201,request_key='compra-iso-qa',expected_signature=quote['signature'],**buy)
        found=request(workspace+f'/card-statement/{card}',200,
                      query=urlencode(dict(month='2026-08',day_query='2026-08-06',due_query='2026-08-20')))[0]
        assert [r['description'] for r in found['rows']]==['Compra ISO QA'],found

    def filter_credit_sign():
        from urllib.parse import urlencode
        for kind in ('income','expense'):
            post('/movements',201,request_key='sinal-explicito-qa-'+kind,
                 account_id=bank,kind=kind,description=kind,day='2026-07-04',amount='27.48')
        for term, expected in (('+ R$ 27,48',[2748]),('+27.48',[2748]),('-27,48',[-2748]),('27,48',[-2748,2748])):
            summary=request(workspace+'/statement/2026-07',200,
                            query=urlencode(dict(account_id=bank,column_amount=term)))[0]
            assert sorted(r['cents'] for r in summary['rows'])==expected,(term,summary)
        buy=dict(card_id=card,description='Compra de teste do sinal',purchased='2026-07-04',
                 amount='27.48',installments=1,realize=True)
        quote=post('/card-purchase-preview',200,request_key='compra-sinal-previa-qa',**buy)
        post('/card-purchases',201,request_key='compra-sinal-qa',expected_signature=quote['signature'],**buy)
        pay=dict(card_id=card,source_id=bank,invoice_due='2026-07-20',day='2026-07-20',amount='27.48')
        quote=post('/card-payment-preview',200,request_key='pagamento-sinal-previa-qa',**pay)
        post('/card-payments',201,request_key='pagamento-sinal-qa',expected_signature=quote['signature'],**pay)
        found=request(workspace+f'/card-statement/{card}',200,
                      query=urlencode(dict(month='2026-07',amount_query='+27.48')))[0]
        assert [(r['kind'],r['cents']) for r in found['rows']]==[('payment',2748)],found

    def descriptive_installment_hint():
        inputs = dict(source='qa-marcadores-parcelas',filename='parcelas-na-descricao.csv')
        rows = [
            header,
            ('04/05/2026','despesa','19,78','LOJA ALFA 1/12',''),
            ('05/05/2026','despesa','19,79','PETLOJA 2/3',''),
            ('06/05/2026','despesa','19,80','LOJA ALFA 12/12',''),
            ('07/05/2026','despesa','19,81','COMPRA 01/03/2026',''),
            ('08/05/2026','despesa','19,82','LOJA ALFA 3/2',''),
        ]
        enc=b64encode(csv_data(rows)).decode()
        preview=post('/imports/preview',200,**inputs,content=enc,default_card_id=card)
        assert [r.get('installment_hint') for r in preview['rows']]==[
            {'number':1,'total':12},{'number':2,'total':3},None,None,None
        ],preview
        assert all(r['installments']==1 and not r['errors'] for r in preview['rows']),preview
        bank_preview=post('/imports/preview',200,**inputs,content=enc,default_account_id=bank)
        assert all('installment_hint' not in r for r in bank_preview['rows']),bank_preview

    def history_records_by_scope():
        category=post('/categories',201,request_key='classif-history-qa',name='Despesa histórica QA',kind='expense')['id']
        contact=post('/contacts',201,request_key='contact-history-qa',name='Loja histórica QA')['id']
        for index,(label,realize) in enumerate([('Cartão histórico QA',True),('Cartão previsto QA',False)]):
            buy=dict(card_id=card,description=label,purchased='2026-08-02',amount='20',
                     installments=2,category_id=category,contact_id=contact,realize=realize)
            quote=post('/card-purchase-preview',200,request_key=f'history-preview-{index}',**buy)
            post('/card-purchases',201,request_key=f'history-save-{index}',expected_signature=quote['signature'],**buy)
        post('/movements',201,request_key='hist-banco-qa',account_id=bank,kind='expense',
             description='Conta corrente histórica QA',day='2026-08-02',amount='20',category_id=category,contact_id=contact)
        bank_history=request(workspace+'/import-history',200)[0]
        card_history=request(workspace+'/import-history',200,query='scope=card')[0]
        assert 'Conta corrente histórica QA' in [row['description'] for row in bank_history],bank_history
        assert not any(row['description']=='Cartão histórico QA' for row in bank_history),bank_history
        assert [(row['category_id'],row['contact_id']) for row in card_history if
                row['description']=='Cartão histórico QA']==[(category,contact)],card_history
        assert not any(row['description'] in ('Cartão previsto QA','Conta corrente histórica QA')
                       for row in card_history),card_history
        request(workspace+'/import-history',400,query='scope=anything')

    verify('CSV-cauda-vazia',blank_tail)
    verify('Excel-abas-concorrentes',select_worksheet)
    verify('CSV-linhas-fisicas',multiline_csv_numbering)
    verify('Bradesco-portador-com-linhas-vazias',spaced_holder)
    verify('Bradesco-resumo-contraditorio',overlapping_summary)
    verify('Bradesco-intervalo-saldo-pagamento',payment_after_blank)
    verify('Filtro-data-ISO',iso_column_filter)
    verify('Filtro-valor-sinal-positivo',filter_credit_sign)
    verify('Marcador-parcela-informativo',descriptive_installment_hint)
    verify('Historico-classificado-por-origem',history_records_by_scope)
'''
exec(compile(setup + cases, str(reference) + '+planilhas_10064', 'exec'))
