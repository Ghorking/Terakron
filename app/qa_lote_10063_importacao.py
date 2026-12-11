"""Regressões HTTP isoladas de leitura de arquivos bancários."""
from pathlib import Path


reference = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup = reference.read_text(encoding='utf-8').split('    edit_card = dict(', 1)[0]
cases = r'''
    from sys import argv

    def verify(name, check):
        if len(argv)>1 and name not in argv[1:]:
            return
        check()
        # Cada cenário termina no seu próprio estado. Descarte as prévias
        # abandonadas no banco fictício antes de abrir o próximo cenário.
        with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace'],write=True) as (db,_):
            db.execute("DELETE FROM web_import_previews")
        print('OK ' + name)

    def ofx_datetime():
        bank_file = """<OFX><STMTRS><CURDEF>BRL
<BANKACCTFROM><BANKID>237<ACCTID>fixture</BANKACCTFROM><BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261005996000<TRNAMT>-8.01<FITID>a<NAME>Teste inválido</STMTTRN>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261005235959.001[-3:BRT]<TRNAMT>-8.02<FITID>b<NAME>Teste válido</STMTTRN>
</BANKTRANLIST></STMTRS></OFX>"""
        rows=post('/imports/preview',200,filename='horario.ofx',source='ofx-horario',
                  content=b64encode(bank_file.encode()).decode(),default_account_id=bank)['rows']
        assert rows[0]['errors'] and rows[0]['error_field']=='day',rows
        assert rows[1]['errors']==[] and rows[1]['day']=='2026-10-05',rows

    def ofx_timestamp_offset():
        rows = ''.join(
            f'<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>{stamp}<TRNAMT>-{i}.01<FITID>fuso-{i}</STMTTRN>'
            for i, stamp in enumerate((
                '20261005235959.001[hora inválida]', '20261005235959[12.01:TZ]',
                '20261005235959 [-3:BRT]', '20261005000500[+5.50:IST]', '20261005233000[0]',
            ), 1)
        )
        body=('<OFX><STMTRS><CURDEF>BRL<BANKACCTFROM><ACCTID>qa-fuso</BANKACCTFROM>'
              '<BANKTRANLIST>'+rows+'</BANKTRANLIST></STMTRS></OFX>')
        options=dict(filename='fuso-bancario.ofx',source='fuso-bancario',
                     content=b64encode(body.encode()).decode(),default_account_id=bank)
        preview=post('/imports/preview',200,**options)
        broken, outside, *valid = preview['rows']
        assert all(row['error_field']=='day' and row['errors'] for row in (broken,outside)), preview
        assert all(row['day']=='2026-10-05' and not row['errors'] for row in valid), preview
        fixed=post('/imports/preview',200,**options,previous_preview=preview['preview_id'],
                   corrections=[dict(line=2,values={'data':'05/10/2026'})])
        assert not fixed['rows'][0]['errors'] and fixed['rows'][0]['day']=='2026-10-05', fixed

    def timezone_fields():
        dates=[
            ('Data','Descrição','Tipo','Valor','Conta','Status'),
            ('2026-10-05T12:00:00-03:99','Fuso inválido','despesa','8,01','Banco QA','Realizado'),
            ('2026-10-05T12:00:00-03:00','Fuso válido','despesa','8,02','Banco QA','Realizado'),
        ]
        rows=post('/imports/preview',200,**payload('fuso','xlsx',dates))['rows']
        assert rows[0]['errors'] and rows[0]['error_field']=='day',rows
        assert rows[1]['errors']==[] and rows[1]['day']=='2026-10-05',rows

    def ofx_bank_code_equivalence():
        def preview(code,fitid,day,amount,account='codigo-banco-qa'):
            body=(f'<OFX><STMTRS><CURDEF>BRL<BANKACCTFROM><BANKID>{code}<ACCTID>{account}</BANKACCTFROM>'
                  f'<BANKTRANLIST><STMTTRN><TRNTYPE>DEBIT<DTPOSTED>{day}<TRNAMT>-{amount}'
                  f'<FITID>{fitid}<NAME>Movimentação com código QA</STMTTRN></BANKTRANLIST></STMTRS></OFX>')
            return post('/imports/preview',200,filename='codigo-banco.ofx',source='codigo-banco-qa',
                        content=b64encode(body.encode()).decode(),default_account_id=bank)
        def commit(report,status=201,allow=False):
            return post('/imports/commit',status,preview_id=report['preview_id'],lines=[2],allow_duplicates=allow)
        padded=preview('0237','sinal-igual','20261007','5.15')
        plain=preview('237','sinal-igual','20261005','4.15')
        assert not padded['rows'][0]['errors'] and not plain['rows'][0]['errors']
        original=plain['rows'][0]['raw']['id_externo']
        commit(plain)
        refused=commit(padded,400,allow=True)
        assert refused['field']=='external_id',refused
        again=preview('0237','sinal-igual','20261010','8.15')['rows'][0]
        assert 'ID externo já utilizado' in again['errors'][0],again
        assert '_ofx_identifier_aliases' not in again['raw'],again
        other=preview('0237','sinal-igual','20261013','9.15','outra-conta-qa')['rows'][0]
        assert not other['errors'],other
        second=preview('0001','zeros-legados','20261015','17.25')
        commit(second)
        shorter=preview('1','zeros-legados','20261016','18.25')['rows'][0]
        assert 'ID externo já utilizado' in shorter['errors'][0],shorter
        with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,_):
            assert db.execute('SELECT external_id FROM import_records WHERE source=?',(plain['source'],)).fetchall()==[(original,)]

    def csv_opening_blanks():
        rows=[
            (), ('', '', '', '', '', ''), ('Data','Descrição','Tipo','Valor','Conta','Status'),
            ('05/10/2026','Descrição CSV','despesa','8,01','Banco QA','Realizado'),
        ]
        preview=post('/imports/preview',200,**payload('blanks','csv',rows))
        assert [(r['line'],r['cents'],r['errors']) for r in preview['rows']]==[(4,801,[])],preview

    def signed_currency_credit():
        rows=[
            ('Data','Histórico','Documento','Valor','Saldo'),
            ('04/10/2026','Recebimento','60','+ R$ 1.234,56','5.234,56'),
            ('05/10/2026','Débito','61','- R$ 23,45','5.211,11'),
        ]
        preview=post('/imports/preview',200,**payload('moeda','csv',rows),default_account_id=bank)
        assert [(r['kind'],r['cents'],r['errors']) for r in preview['rows']]==[
            ('income',123456,[]),('expense',2345,[])],preview

    def bradesco_repeated_header():
        data=[
            ('Fatura',),('TITULAR FICTICIO - 1234',),
            INVOICE[2],('05/10','Primeira página','','0,00','31,01'),
            INVOICE[2],('06/10','Segunda página','','0,00','32,02'),
            ('OUTRO PORTADOR - 9876',),INVOICE[2],('07/10','Cartão adicional','','0,00','33,03'),
        ]
        _, rows=ImportFiles.read('fatura.csv',b64encode(csv_data(data)).decode())
        assert [(line,row['cartao']) for line,row in rows]==[
            (4,'TITULAR FICTICIO'),(6,'TITULAR FICTICIO'),(9,'OUTRO PORTADOR')],rows

    def zero_in_unused_bank_column():
        rows=[
            ('Data','Histórico','Crédito (R$)','Débito (R$)'),
            ('04/10/2026','Recebimento','5,99','0,00000'),
            ('05/10/2026','Compra','0.00000','17,31'),
            ('06/10/2026','Valores nas duas colunas','1,00','0,00001'),
        ]
        preview=post('/imports/preview',200,**payload('zero-decimal','csv',rows),default_account_id=bank)
        assert [(r['kind'],r['cents'],r['errors']) for r in preview['rows'][:2]]==[
            ('income',599,[]),('expense',1731,[])],preview
        assert preview['rows'][2]['errors'],preview

    def bradesco_homonymous_cards():
        with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,_):
            before=db.execute("SELECT COALESCE(MAX(id), 0) FROM card_purchases").fetchone()[0]
        data=[
            ('Fatura',),('PESSOA   EXEMPLO - 1111',),INVOICE[2],
            ('05/10','Compra do primeiro','','0,00','31,01'),
            ('OUTRA PESSOA - 2222',),INVOICE[2],
            ('06/10','Compra da segunda','','0,00','32,02'),
            ('PESSOA EXEMPLO - 3333',),INVOICE[2],
            ('07/10','Compra do terceiro','','0,00','33,03'),
        ]
        def preview(**corrections):
            return post('/imports/preview',200,**payload('tres-finais','xlsx',data),
                        default_card_id=card,default_invoice_month='2026-10',**corrections)
        def member(name,kind):
            return post('/card-member-save',201,request_key='finais-'+name.replace(' ','-'),card_id=card,
                        name=name,kind=kind,active=True,expected_revision=0)
        member('Pessoa Exemplo','main')
        member('Outra Pessoa','dependent')
        initial=preview()['rows']
        assert [(r['raw']['cartao'],r['raw']['_bradesco_card_last_four']) for r in initial]==[
            ('PESSOA EXEMPLO - 1111','1111'),('OUTRA PESSOA','2222'),('PESSOA EXEMPLO - 3333','3333')
        ],initial
        assert initial[0]['error_field']=='member_id' and initial[2]['error_field']=='member_id',initial
        assert initial[1]['errors']==[],initial
        empty=preview(corrections=[dict(line=4,values={'cartao':''})])['rows'][0]
        assert empty['error_field']=='member_id' and '1111' in empty['errors'][0],empty
        explicit=preview(corrections=[dict(line=4,values={'cartao':'Pessoa Exemplo'})])['rows'][0]
        assert not explicit['errors'],explicit
        member('Pessoa Exemplo - 1111','dependent')
        member('Pessoa Exemplo - 3333','virtual')
        accepted=preview()
        assert all(not r['errors'] for r in accepted['rows']),accepted
        post('/imports/commit',201,preview_id=accepted['preview_id'],lines=[4,7,10],allow_duplicates=False)
        single=data[:1] + data[-3:-1] + [('08/10','Compra sem homônimo na fatura','','0,00','34,04')]
        qualified=post('/imports/preview',200,**payload('um-final','xlsx',single),
                       default_card_id=card,default_invoice_month='2026-10')
        assert not qualified['rows'][0]['errors'],qualified
        post('/imports/commit',201,preview_id=qualified['preview_id'],lines=[4],allow_duplicates=False)
        with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,_):
            saved=db.execute("""
                SELECT m.name FROM card_purchases p
                JOIN card_purchase_members l ON l.purchase_id=p.id
                JOIN card_members m ON m.id=l.member_id
                WHERE p.id > ? ORDER BY p.id""",(before,)).fetchall()
        assert saved==[
            ('Pessoa Exemplo - 1111',),('Outra Pessoa',),
            ('Pessoa Exemplo - 3333',),('Pessoa Exemplo - 3333',)
        ],saved

    def itau_booked_only():
        rows=[('Extrato - período de outubro de 2026',),itau_statement[1],
              ('05/10','Despesa liquidada','0310','10,00 D','990,00'),
              ('Lançamentos futuros','A partir de 10/10/2026','','',''),
              ('10/10','Crédito agendado','0310','25,00 C','1.015,00')]
        for extension in ('csv','xlsx'):
            preview=post('/imports/preview',200,**payload('itau-futuro',extension,rows),
                         import_profile='account-itau',default_account_id=bank)
            assert [(r['line'],r['kind'],r['cents'],r['errors']) for r in preview['rows']]==[
                (3,'expense',1000,[])],preview

    def itau_invoice_payment_and_mask():
        rows=[itau_invoice[1],
              ('','05/10/2026','Compra liquidada','',17.32,'','','','','••1234'),
              ('','06/10/2026','PAGTO. POR DEB EM C/C','',59.01,'','','','','••1234')]
        for extension in ('csv','xlsx'):
            preview=post('/imports/preview',200,**payload('itau-pagto',extension,rows),
                         import_profile='card-itau',default_card_id=card,default_invoice_month='2026-10')
            purchase, payment=preview['rows']
            assert purchase['cents']==1732 and not purchase['errors'],purchase
            assert not purchase['raw'].get('_native_card_holder') and any(
                'final 1234' in n for n in purchase['raw']['_sheet_notices']),purchase
            assert payment['raw']['_invoice_non_purchase'],payment

    def c6_holder_last_four():
        columns=('Data de Compra','Nome no Cartão','Final do Cartão','Categoria','Descrição','Parcela',
                 'Valor (em US$)','Cotação (em R$)','Valor (em R$)')
        rows=[columns,
              ('05/10/2026','Titular QA',7,'Serviços','Compra C6 um','Única',0,0,17.32),
              ('06/10/2026','Titular QA','7421','Serviços','Compra C6 dois','Única',0,0,21.10)]
        def add_member(name,kind):
            post('/card-member-save',201,request_key='c6-'+name.replace(' ','-'),card_id=card,
                 name=name,kind=kind,active=True,expected_revision=0)
        def preview(**options):
            return post('/imports/preview',200,**payload('c6-finais','xlsx',rows),
                        import_profile='card-c6',default_card_id=card,default_invoice_month='2026-10',**options)
        add_member('Titular QA','dependent')
        proposal=preview()
        assert proposal.get('column_mapping_required'),proposal
        mapping=[column['suggested'] for column in proposal['columns']]
        assert mapping==['data','cartao','ignore','categoria','descricao','parcela','ignore','ignore','valor'],mapping
        # A operação em teste trata portadores. O usuário escolhe ignorar a categoria do banco.
        mapping[3]='ignore'
        initial=preview(column_mapping=mapping,remember_columns=True)['rows']
        assert [(r['raw']['cartao'],r['raw']['_native_card_last_four'],r['error_field']) for r in initial]==[
            ('Titular QA - 0007','0007','member_id'),('Titular QA - 7421','7421','member_id')],initial
        explicit=preview(corrections=[{'line':2,'values':{'cartao':'Titular QA'}}])['rows']
        assert not explicit[0]['errors'] and explicit[1]['errors'],explicit
        add_member('Titular QA - 0007','dependent')
        add_member('Titular QA - 7421','virtual')
        accepted=preview()
        assert all(not r['errors'] for r in accepted['rows']),accepted
        post('/imports/commit',201,preview_id=accepted['preview_id'],lines=[2,3],allow_duplicates=False)
        with app.api.writes.finance.bound(cookie.split('=',1)[1],logged['workspace']) as (db,_):
            saved=db.execute("""SELECT m.name FROM card_purchase_members l
                                JOIN card_members m ON m.id=l.member_id
                                WHERE m.name LIKE 'Titular QA - %' ORDER BY l.purchase_id""").fetchall()
        assert saved==[('Titular QA - 0007',),('Titular QA - 7421',)],saved

    def caixa_pdf_scheduled_section():
        from caixa_pdf import table_rows
        header='Data Mov. Nr. Doc. Histórico Valor Saldo'
        booked='05/10/2026 012345 COMPRA LIQUIDADA 10,00 D 990,00 C'
        scheduled='07/10/2026 013579 CRÉDITO AGENDADO 50,00 C 1.040,00 C'
        page='\n'.join(('Caixa Econômica Federal',header,booked,'Lançamentos agendados',scheduled))
        next_booked='06/10/2026 012356 CRÉDITO LIQUIDADO 5,00 C 995,00 C'
        assert table_rows([page,header+'\n'+next_booked])==[
            ('statement','05/10/2026','COMPRA LIQUIDADA','10,00','D'),
            ('statement','06/10/2026','CRÉDITO LIQUIDADO','5,00','C')]
        try:
            table_rows([page,next_booked])
        except ValueError as exc:
            assert 'fora da tabela' in str(exc)
        else:
            raise AssertionError('Lançamento em outra página sem cabeçalho aceito.')

    def bb_direction_before_value():
        rows=[regional_statements['Banco do Brasil'],
              ('04/10/2026','Crédito QA','101','C R$ 1.234,56','2.234,56 C'),
              ('05/10/2026','Débito QA','102','D 16,20','2.218,36 C'),
              ('06/10/2026','Sinais em conflito QA','103','C 2,50 D','2.215,86 C')]
        for extension in ('csv','xlsx'):
            preview=post('/imports/preview',200,**payload('bb-cr-deb',extension,rows),
                         import_profile='account-bb',default_account_id=bank)
            credit, debit, mixed=preview['rows']
            assert [(r['kind'],r['cents'],r['errors']) for r in (credit,debit)]==[
                ('income',123456,[]),('expense',1620,[])],preview
            assert mixed['errors'],mixed

    verify('BB-credito-debito-prefixo',bb_direction_before_value)
    verify('Itau-extrato-futuros',itau_booked_only)
    verify('Itau-fatura-pagto-final',itau_invoice_payment_and_mask)
    verify('C6-fatura-finais',c6_holder_last_four)
    verify('Caixa-PDF-agendados',caixa_pdf_scheduled_section)
    verify('OFX-horario',ofx_datetime)
    verify('OFX-fuso-da-data-bancaria',ofx_timestamp_offset)
    verify('OFX-codigo-banco-equivalente',ofx_bank_code_equivalence)
    verify('competencia-fuso',timezone_fields)
    verify('CSV-linhas-vazias',csv_opening_blanks)
    verify('moeda-credito-positivo',signed_currency_credit)
    verify('Bradesco-portador-em-paginacao',bradesco_repeated_header)
    verify('Debito-credito-zero-decimal',zero_in_unused_bank_column)
    verify('Bradesco-finais-homonimos',bradesco_homonymous_cards)

    def bradesco_rename_installment():
        source = [
            ('Data','Histórico','','Valor (US$)','Valor (R$)'),
            ('06/12','ESTABELECIMENTO FICTÍCIO 2/10','','0,00','31,98'),
        ]
        options=dict(payload('fatura-fevereiro-parcelada-qa','xlsx',source),
                     default_card_id=card,default_invoice_month='2026-02',import_profile='card-bradesco')
        original=post('/imports/preview',200,**options)
        row=original['rows'][0]
        assert row['installment_hint']=={'number':2,'total':10},row
        def review(prior, description):
            return post('/imports/preview',200,**options,previous_preview=prior['preview_id'],corrections=[
                dict(line=row['line'],values=dict(descricao=description,parcelas='10',parcela_inicial='2',
                                                 modo_valor='installment',gerar_previstas='sim')),
            ])
        wrong=review(original,'Presentes 2/9')
        assert 'A descrição indica 2/9, mas o arquivo indica 2/10.' in wrong['rows'][0]['errors'][0],wrong
        renamed=review(wrong,'Presentes')
        assert renamed['rows'][0]['description']=='Presentes 2/10',renamed
        with_zero=review(renamed,'Presentes 02/10')
        assert with_zero['rows'][0]['description']=='Presentes 02/10',with_zero
        changed=review(with_zero,'Presentes 2/10')
        row=changed['rows'][0]
        assert not row['errors'],row
        assert (row['description'],row['cents'],row['day'],row['invoice_due'],row['planned_installment_count'])==(
            'Presentes 2/10',3198,'2025-12-06','2026-02-20',8),row
        receipt=post('/imports/commit',201,preview_id=changed['preview_id'],lines=[row['line']],allow_duplicates=False)
        projected=receipt['records'][0]['planned_installments']
        assert [item['due'] for item in projected]==[f'2026-{month:02d}-20' for month in range(3,11)],projected
        assert all(item['cents']==3198 for item in projected),projected

    verify('Bradesco-renomear-parcela',bradesco_rename_installment)

    def equivalent_bank_rows():
        expected = [('2026-10-01','expense',1707), ('2026-10-02','income',4309)]
        simple = [('Data','Histórico','Valor','Saldo'),
                  ('01/10/2026','Débito fictício','-17,07','982,93'),
                  ('02/10/2026','Crédito fictício','43,09','1.026,02')]
        xp = [xp_header,
              ('','29/09/2026','01/10/2026','Débito fictício','','-17,07','982,93'),
              ('','30/09/2026','02/10/2026','Crédito fictício','','43,09','1.026,02')]
        ofx = ('<OFX><STMTRS><CURDEF>BRL<BANKACCTFROM><BANKID>102<ACCTID>ficticia</BANKACCTFROM><BANKTRANLIST>'
               '<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261001<TRNAMT>-17.07<FITID>a1<NAME>Débito fictício</STMTTRN>'
               '<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261002<TRNAMT>43.09<FITID>a2<NAME>Crédito fictício</STMTTRN>'
               '</BANKTRANLIST></STMTRS></OFX>')
        files = [payload('qa-mapa-'+origin,ext,rows) for origin,rows in [('simples',simple),('xp',xp)]
                 for ext in ('csv','xlsx')]
        files.append(dict(filename='qa-mapa.ofx', source='qa-mapa-ofx', content=b64encode(ofx.encode()).decode()))
        previous = {}
        for candidate in files:
            result = post('/imports/preview',200,**candidate,default_account_id=bank,**previous)
            rows = result['rows']
            assert all(not r['errors'] for r in rows), rows
            assert [(r['day'],r['kind'],abs(r['cents'])) for r in rows] == expected,rows
            previous = dict(previous_preview=result['preview_id'])
        card_rows = [('date','title','amount'),('2026-10-01','Compra fictícia','17,07')]
        invoice_ofx = ('<OFX><CCSTMTRS><CURDEF>BRL<CCACCTFROM><ACCTID>cartao-ficticio</CCACCTFROM>'
                       '<BANKTRANLIST><STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261001<TRNAMT>-17.07'
                       '<FITID>c1<NAME>Compra fictícia</STMTTRN></BANKTRANLIST></CCSTMTRS></OFX>')
        invoices = [payload('fatura-qa',ext,card_rows) for ext in ('csv','xlsx')]
        invoices.append(dict(filename='fatura-qa.ofx',source='fatura-qa',content=b64encode(invoice_ofx.encode()).decode()))
        for candidate in invoices:
            result = post('/imports/preview',200,**candidate,default_card_id=card,
                          default_invoice_month='2026-11',**previous)
            purchase, = result['rows']
            assert purchase['errors']==[] and purchase['card_id']==card, purchase
            assert (purchase['day'], purchase['cents']) == ('2026-10-01',1707), purchase
            previous = dict(previous_preview=result['preview_id'])
    verify('mapeamento-campos-entre-formatos',equivalent_bank_rows)
'''
exec(compile(setup + cases, str(reference) + '+lote_10063', 'exec'))

