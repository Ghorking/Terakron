"""Reconhece cabeçalhos de relatórios financeiros no fluxo de prévia existente."""
from datetime import date
import re

from bradesco_import import DAY_MONTH, is_payment, label, present
from interchange_states import DATE_WITH_TIME
from spreadsheet_import import SpreadsheetImport


DATE = ('data','datamov','dtmovimento','datamovimento','databalancete','datadecompra')
DESCRIPTION = ('lancamento','lancamentos','historico','descricao','estabelecimento')
VALUE = ('valor','valor(r$)','valorr$','valoremr$','valor(emr$)','valorcompra','valordacompra')
CARD_NUMBER = ('numerodocartao','numerocartao','finaldocartao')
FOREIGN_VALUE_COLUMNS = {'valor(us$)','valor(emus$)','valoremus$','cotacao','cotacao(r$)','cotacao(emr$)'}
BRL_LABELS = ('brl','r$','real','reais')
INSTALLMENT = ('parcelamento','parcela','parcelas')
BALANCE = ('saldo','saldo(r$)','saldor$','saldos(r$)')
DOCUMENT = ('documento','doc','docto','nrdocumento','nrdoc')
AGENCY = ('ag/origem','agenciaorigem','agencia/origem')
VALUE_DIRECTION = ('d/c','c/d','d/cvalor','c/dvalor','naturezadovalor')
DEBIT_MARKERS = ('d','debito','saida','despesa')
CREDIT_MARKERS = ('c','credito','entrada','receita')
PERIOD_DAY = re.compile(r'\b(\d{1,2})/(\d{1,2})/((?:19|20)\d{2})\b')
DATED_CELL = re.compile(r'^(?:\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})(?!\d)|\d{4}-\d{2}-\d{2})(?:\s|T|$)')


def match_header(row):
    fields = [(label(value),i) for i,value in enumerate(row) if present(value)]
    # Some exports mark both the movement and the balance with identically named columns.
    fields = [(name+'saldo' if name in ('d/c','c/d') and i and label(row[i-1]) in BALANCE
               else name, i) for name,i in fields]
    columns = dict(fields)
    if len(columns) != len(fields):
        return None

    def column(options):
        found = [columns[key] for key in options if key in columns]
        return found[0] if len(found) == 1 else None

    bb_fields = {'data','lancamento','detalhes','valor','tipolancamento'}
    bb_document=column(('n°documento','nodocumento','numerododocumento','numerodocumento'))
    if bb_fields <= columns.keys() and bb_document is not None:
        if 'moeda' not in columns and FOREIGN_VALUE_COLUMNS & columns.keys():
            raise ValueError('Não foi possível identificar se o valor do extrato está em reais. Use uma exportação com valor em reais identificado.')
        return 'Banco do Brasil','bb_statement',(
            columns['data'],columns['lancamento'],columns['valor'],None,None,
            columns['detalhes'],columns['tipolancamento'],bb_document,column(BALANCE),columns.get('moeda'))

    xp_statement={'movimentacao','liquidacao','lancamento','valor(r$)','saldo(r$)'}
    if xp_statement < columns.keys():
        return 'XP','xp_statement',(
            columns['liquidacao'],columns['lancamento'],columns['valor(r$)'],None,None,
            columns['saldo(r$)'],columns['movimentacao'],columns.get('identificador'))

    settlement = ('transaction_date','transaction_type','settlement_net_amount','settlement_currency')
    if set(settlement) <= columns.keys():
        day, description, amount, currency = (columns[key] for key in settlement)
        return 'Mercado Pago','settlement_statement',(day,description,amount,None,None,currency)
    typed_invoice={'data','lancamento','categoria','tipo','valor'}
    if columns.keys() == typed_invoice:
        return 'Fatura com tipo','typed_invoice',(
            columns['data'],columns['lancamento'],columns['valor'],None,None,columns['tipo'],columns['categoria'])
    signed_invoice={'date','title','amount'}
    if signed_invoice < columns.keys() and columns.keys()-signed_invoice!={'category'}:
        currencies=[columns[key] for key in ('currency','moeda') if key in columns]
        if len(currencies)>1 or not currencies and FOREIGN_VALUE_COLUMNS & columns.keys():
            raise ValueError('Não foi possível identificar se o valor da fatura está em reais. Use uma exportação com valor em reais identificado.')
        return 'Fatura com valor sinalizado','signed_invoice',(
            columns['date'],columns['title'],columns['amount'],column(('cardholder','portador')),
            column((*INSTALLMENT,'installments')),
            columns.get('category'),currencies[0] if currencies else None)
    if columns.keys() == {'data','tipodetransacao','valor'}:
        return 'Extrato com tipo de transação','statement',(
            columns['data'],columns['tipodetransacao'],columns['valor'],None,None)
    if {'data','descricao','categoria','tipo','valor','saldo'} <= columns.keys():
        return 'Extrato com entrada e saída','typed_statement',(
            columns['data'],columns['descricao'],columns['valor'],None,None,
            columns['tipo'],columns['categoria'],columns['saldo'],columns.get('moeda'))
    if {'datalancamento','historico','descricao','valor','saldo'} <= columns.keys():
        markers=[columns[key] for key in VALUE_DIRECTION if key in columns]
        if len(markers)>1:
            raise ValueError('O extrato tem mais de uma coluna de débito/crédito para o valor do lançamento.')
        if 'moeda' not in columns and FOREIGN_VALUE_COLUMNS & columns.keys():
            raise ValueError('Não foi possível identificar se o valor do extrato está em reais. Use uma exportação com valor em reais identificado.')
        return 'Extrato com histórico e descrição','detailed_statement',(
            columns['datalancamento'],columns['descricao'],columns['valor'],None,None,
            columns['saldo'],column(DOCUMENT),markers[0] if markers else None,columns['historico'],columns.get('moeda'))
    day, description, amount = (column(names) for names in (DATE,DESCRIPTION,VALUE))
    if None in (day,description,amount):
        return None
    if columns.keys() == {'conta','moeda','data','descricao','valor','saldo','detalhes'}:
        return 'Extrato consolidado','statement',(
            day,description,amount,None,None,columns['saldo'],None,None,columns['moeda'],
            columns['detalhes'],columns['conta'])
    balance = column(BALANCE)
    document = column(DOCUMENT)
    markers = [columns[key] for key in VALUE_DIRECTION if key in columns]
    signed_fields={'data','descricao','valor','identificador'}
    if signed_fields < columns.keys():
        if len(markers)>1:
            raise ValueError('O extrato tem mais de uma coluna de débito/crédito para o valor do lançamento.')
        if 'moeda' not in columns and FOREIGN_VALUE_COLUMNS & columns.keys():
            raise ValueError('Não foi possível identificar se o valor do extrato está em reais. Use uma exportação com valor em reais identificado.')
        # Preserve the transaction identifier and the sign convention of this export.
        return 'Extrato com identificador','signed_statement',(
            day,description,amount,None,None,balance,columns['identificador'],
            markers[0] if markers else None,columns.get('moeda'))
    if balance is not None:
        agency = column(AGENCY)
        if agency is not None and label(row[description]) in ('lancamento','lancamentos'):
            bank = 'Itaú'
            if document is None:
                document = agency
        elif label(row[day])=='datamov' and 'nrdoc' in columns and label(row[description])=='historico':
            bank = 'Caixa'
        elif label(row[day]) in ('dtmovimento','datamovimento','databalancete') and column(DOCUMENT) is not None:
            bank = 'Banco do Brasil'
        elif column(DOCUMENT) is not None and label(row[description]) in ('historico','lancamento','lancamentos'):
            bank = 'Extrato bancário'
        elif label(row[day])=='data' and set(columns) <= {label(row[day]),label(row[description]),
                label(row[amount]),label(row[balance]),*VALUE_DIRECTION,'d/csaldo','c/dsaldo','moeda'}:
            bank = 'Extrato com saldo'
        else:
            return None
        positions = (day,description,amount,None,None,balance,document)
        if len(markers)>1:
            raise ValueError('O extrato tem mais de uma coluna de débito/crédito para o valor do lançamento.')
        if 'moeda' in columns:
            return bank,'statement',positions+(markers[0] if markers else None,columns['moeda'])
        return bank,'statement',positions+tuple(markers)

    installments = column(INSTALLMENT)
    if (installments is not None and label(row[description])=='estabelecimento'
            and set(columns)=={'data','estabelecimento','categoria','parcela','valor(r$)'}):
        return 'Fatura com categoria','invoice',(day,description,amount,None,installments,columns['categoria'])
    if installments is not None and 'cartao' in columns and label(row[description])=='estabelecimento':
        return 'Fatura por estabelecimento','invoice',(day,description,amount,None,installments)
    if (installments is not None and label(row[day])=='datadecompra'
            and label(row[amount])=='valor(emr$)' and {'nomenocartao','finaldocartao'} <= columns.keys()):
        return 'C6 Bank','invoice',(day,description,amount,columns['nomenocartao'],installments,columns['finaldocartao'])
    if installments is not None and column(CARD_NUMBER) is not None and label(row[description])=='lancamento':
        holder=column(('nome','portador')) if {'titularidade','tipodocartao'} <= columns.keys() else None
        return 'Itaú','invoice',(day,description,amount,holder,installments,column(CARD_NUMBER))
    if installments is not None and 'portador' in columns:
        return 'XP','invoice',(day,description,amount,columns['portador'],installments)
    if typed_invoice < columns.keys() and installments is None and column(CARD_NUMBER) is None:
        if 'moeda' not in columns and FOREIGN_VALUE_COLUMNS & columns.keys():
            raise ValueError('Não foi possível identificar se o valor da fatura está em reais. Use uma exportação com valor em reais identificado.')
        currency=(columns['moeda'],) if 'moeda' in columns else ()
        return 'Fatura com tipo','typed_invoice',(
            day,description,amount,None,None,columns['tipo'],columns['categoria'],*currency)
    if len(fields)==3 and label(row[day])=='data' and label(row[amount]) in ('valor','valor(r$)'):
        return 'Data, descrição e valor','by_destination',(day,description,amount,None,None)
    return None


def scan(rows):
    years = set()
    periods = set()
    prefix=[]
    for number,row in enumerate(rows,1):
        if match := match_header(row):
            if len(prefix)>=2:
                from import_column_mapping import content_headers, header_has_financial_roles, key
                if any(header_has_financial_roles(key(cell) for cell in heading) for _,heading in content_headers(prefix)):
                    raise ValueError('O arquivo contém outra tabela financeira antes do cabeçalho reconhecido. Separe as tabelas antes de importar.')
            dated_periods = (periods if match[1].endswith('statement') else
                             {period for period in periods if period[0].year < period[1].year})
            context = next(iter(dated_periods)) if len(dated_periods)==1 else next(iter(years)) if len(years)==1 else None
            return number,*match,context
        prefix.append(row)
        for value in row:
            if isinstance(value,str) and re.search(r'periodo|extrato|lancamentos',label(value)):
                years.update(re.findall(r'\b(?:19|20)\d{2}\b',value))
                matches = PERIOD_DAY.findall(value)
                if len(matches)==2:
                    try:
                        start, end = (date(int(y),int(m),int(d)) for d,m,y in matches)
                    except ValueError:
                        continue
                    if start <= end:
                        periods.add((start,end))
    return None


BALANCE_ROWS = {'saldo','saldododia','saldoanterior','saldofinal','saldototaldisponiveldia',
                'saldomovimentacaoconta','saldoaplicaut','saldodisponivel',
                'saldotransportado','saldodacontacorrente','saldototal'}
TOTALS = BALANCE_ROWS | {'total','totaldafatura','subtotal'}
FUTURE = {'lancamentosfuturos','lancamentosagendados','agendamentos','proximasfaturas'}
PAYMENT_MARKERS = ('pagamentodafatura','pagamentofatura','pagamentorecebido','pagamentoconfirmado',
                   'pagamentoefetuado','pagamentodefatura','creditopagamento','inclusaodepagamento',
                   'devolucao','estorno')


def invoice_credit_description(description):
    return is_payment(description) or label(description).startswith(PAYMENT_MARKERS)


def scalar_amount(value, *, keep_credit_sign=False):
    if not isinstance(value,str):
        return value
    text = value.strip().replace('\u2212','-')
    if match := re.fullmatch(r'([+-]?\s*[\d.,]+)\s+BRL',text,re.I):
        text=match[1]
    if re.fullmatch(r'[+-]?\d{1,3}(?:,\d{3})+\.\d{2}',text):
        return text.replace(',','')
    if match := re.fullmatch(r'([CD])\s*(?:R\$\s*)?([\d.,]+)',text,re.I):
        return ('-' if match[1].upper()=='D' else '+' if keep_credit_sign else '') + match[2]
    text = re.sub(r'^([+-]?)\s*R\$\s*',r'\1',text,flags=re.I)
    if match := re.fullmatch(r'([+-]?)\s*([\d.,]+)\s*([-+CD])',text,re.I):
        sign = '-' if match[3].upper() in ('-','D') else '+'
        # Divergent markers remain visible for explicit review.
        if not match[1] or match[1] == sign:
            return (sign if sign=='-' or keep_credit_sign else '') + match[2]
    if match := re.fullmatch(r'\(\s*(?:R\$\s*)?([\d.,]+)\s*\)',text,re.I):
        return '-' + match[1]
    return text


def card_last_four(value,*,suffix_only=False):
    if suffix_only and type(value) in (int,float) and 0<=value<=9999 and value==int(value):
        return f'{int(value):04d}'
    if isinstance(value,str):
        compact=re.sub(r'\s+','',value)
        match=re.fullmatch(r'[•*xX.-]*([0-9]{4})',compact)
        if match:return match[1]
    return None


def decode_day(value,context,date_decoder):
    if isinstance(value,str):
        if match := re.fullmatch(r'(\d{1,2})/(\d{1,2})',value.strip()):
            if isinstance(context,tuple):
                start,end=context
                choices=[]
                for year in range(start.year,end.year+1):
                    try:
                        candidate=date(year,int(match[2]),int(match[1]))
                    except ValueError:
                        continue
                    if start<=candidate<=end:
                        choices.append(candidate)
                        if len(choices)>1:
                            break
                if len(choices)==1:
                    return choices[0].strftime('%d/%m/%Y')
            elif context:
                return f'{int(match[1]):02d}/{int(match[2]):02d}/{context}'
        if (timestamp := DATE_WITH_TIME.fullmatch(value.strip())) and '-' in timestamp[1]:
            return timestamp[1]
        return value
    if type(value) in (int,float) and date_decoder and 25000 <= value < 100000:
        return date_decoder(value)
    return value


def declared_cents(value):
    if type(value) in (float,int):
        value,_=SpreadsheetImport.numeric_cell_amount(value)
    normalized=scalar_amount(value,keep_credit_sign=True)
    if re.fullmatch(r'[+-]?0+(?:[.,]0+)?',str(normalized)):
        return 0
    return int(SpreadsheetImport.amount(normalized)*100)


def difference_in_reais(difference):
    whole,fraction=divmod(abs(difference),100)
    return f'{whole},{fraction:02d}'


def add_document_reference(record, document):
    if present(document):
        record['_bank_document']=document
        text=str(document).strip()
        reference=text if len(text)<=120 else text[:117]+'...'
        record['_sheet_notices'].append(f'Documento informado no arquivo: {reference}.')


def check_invoice_total(summary, opening_rows, entries):
    """Check the declared BRL total against the opening balance and signed entries."""
    if 'totaldafaturaemreal' not in summary:
        return 'O formato deste arquivo não traz um total de fatura reconhecido para conferência.'
    unavailable='Não foi possível conferir o total declarado da fatura com os lançamentos reconhecidos.'
    closing=summary['totaldafaturaemreal']
    opening=summary.get('saldoanterior', ()) or opening_rows
    if len(closing)!=1 or len(opening)!=1 or not entries:
        return unavailable
    try:
        initial=declared_cents(opening[0])
        if len(opening_rows)>1 or (opening_rows and declared_cents(opening_rows[0])!=initial):
            return unavailable
        movement=0
        credits=0
        for amount,record in entries:
            value=declared_cents(amount)
            if not record.get('valor') or record.get('_sheet_error') or (record.get('_invoice_non_purchase') and value>=0):
                return unavailable
            movement+=value
            if value<0:
                credits-=value
        difference=declared_cents(closing[0])-initial-movement
    except (TypeError,ValueError):
        return unavailable
    if difference:
        return ('O total declarado da fatura diverge dos lançamentos reconhecidos em '
                f'R$ {difference_in_reais(difference)}. Confira o arquivo antes de importar.')
    declared_credits=summary.get('(-)pagamentos/creditos', ())
    try:
        if len(declared_credits)>1:
            raise ValueError('Subtotal de pagamentos e créditos ambíguo.')
        credit_difference=abs(declared_cents(declared_credits[0]))-credits if declared_credits else 0
    except (TypeError,ValueError):
        return ('O total da fatura fecha, mas não foi possível conferir o total declarado de '
                'pagamentos e créditos.')
    if credit_difference:
        return ('O total da fatura fecha, mas os pagamentos e créditos declarados divergem '
                f'dos valores reconhecidos em R$ {difference_in_reais(credit_difference)}. Confira o arquivo antes de importar.')
    return 'O total declarado da fatura confere com o saldo anterior e os lançamentos reconhecidos em reais.'


def check_statement_balance(summary, records, *, running_balances=None):
    """Return a review notice for explicit opening and closing balances."""
    if not summary or not records:
        return None
    unavailable='Não foi possível conferir os saldos declarados do extrato com os lançamentos reconhecidos.'
    opening=[(line,value,marker) for line,name,value,marker in summary if name=='saldoanterior']
    closing=[(line,value,marker) for line,name,value,marker in summary if name=='saldofinal']
    if len(opening)!=1 or len(closing)!=1 or not opening[0][0]<records[0][0]<=records[-1][0]<closing[0][0]:
        return unavailable

    def balance(entry):
        _,value,marker=entry
        if marker in DEBIT_MARKERS or marker in CREDIT_MARKERS:
            raise ValueError('Sinal do saldo em coluna separada requer conferência.')
        return declared_cents(value)

    try:
        initial=balance(opening[0])
        movement=0
        first_difference=None
        for line,record in records:
            if (not record.get('valor') or record.get('tipo') not in ('despesa','receita')
                    or record.get('_sheet_error')):
                return unavailable
            movement+=declared_cents(record['valor'])*(-1 if record['tipo']=='despesa' else 1)
            reported=running_balances.get(line) if running_balances else None
            if first_difference is None and present(reported):
                deviation=declared_cents(reported)-initial-movement
                if deviation:
                    first_difference=line,deviation
        difference=balance(closing[0])-initial-movement
    except (TypeError,ValueError):
        return unavailable
    if difference:
        value=difference_in_reais(difference)
        return f'Os saldos declarados do extrato divergem dos lançamentos reconhecidos em R$ {value}. Confira o arquivo antes de importar.'
    if first_difference:
        line,deviation=first_difference
        value=difference_in_reais(deviation)
        return f'Os saldos declarados do extrato divergem na linha {line} em R$ {value}. Confira o arquivo antes de importar.'
    return 'Os saldos declarados do extrato conferem com os lançamentos reconhecidos.'


def iter_rows(rows,profile,date_decoder=None,*,balance_summary=None,invoice_summary=None):
    start, bank, kind, columns, date_context = profile
    for line,row in enumerate(rows,start+1):
        if line-start>10000:
            raise ValueError('O relatório excede o limite físico de linhas. Selecione um período menor.')
        populated = [value for value in row if present(value)]
        if len(populated) == 1 and label(populated[0]) in FUTURE:
            return
        if match_header(row):
            raise ValueError('O arquivo contém outra tabela financeira. Separe o extrato ou a fatura.')
        day, description, amount, holder, installment, *extra = (
            row[index] if index is not None and index<len(row) else None for index in columns)
        if bank=='Itaú' and len(populated)==1 and isinstance(day,str):
            if kind=='statement' and label(day)=='lancamentos':
                continue
            if kind=='invoice' and not (DATED_CELL.match(day.strip()) or DAY_MONTH.fullmatch(day.strip())):
                continue
        if kind.endswith('statement') and (label(day) in FUTURE or kind=='xp_statement' and label(extra[1]) in FUTURE):
            return
        if not present(day) and label(description) in FUTURE:
            return
        if kind=='detailed_statement' and not present(description):
            description = extra[3]
        if (bank=='Fatura com categoria' and not present(day) and not present(description)
                and label(installment)=='total'):
            continue
        description_key=label(description)
        if (bank=='Itaú' and kind=='statement' and not present(amount)
                and description_key.startswith('saldototaldispon') and description_key.endswith('veldia')):
            description_key='saldototaldisponiveldia'
        if (invoice_summary is not None and description_key in ('saldoanterior','totaldafatura')
                and not present(day)):
            in_reais=kind!='typed_invoice' or len(extra)==2 or label(extra[-1]) in BRL_LABELS
            invoice_summary.append((line,description_key,amount if in_reais else None))
        if balance_summary is not None and description_key in ('saldoanterior','saldofinal'):
            profile_index={'typed_statement':7,'bb_statement':8}.get(kind,5)
            balance_index=columns[profile_index] if profile_index<len(columns) else None
            balance=row[balance_index] if balance_index is not None and balance_index<len(row) else None
            # Some exports put the sign of the balance in the following column.
            marker_index=balance_index+1 if balance_index is not None else len(row)
            marker=label(row[marker_index]) if marker_index<len(row) and marker_index not in columns else ''
            if kind in ('statement','signed_statement','typed_statement') and len(columns)>8 and columns[8] is not None and label(extra[3]) not in BRL_LABELS:
                balance=None
            if kind in ('bb_statement','detailed_statement') and columns[9] is not None and label(extra[-1]) not in BRL_LABELS:
                balance=None
            balance_summary.append((line,description_key,balance,marker))
        if kind=='bb_statement' and description_key in BALANCE_ROWS and not label(extra[1]):
            continue
        if description_key in TOTALS:
            normalized = scalar_amount(amount)
            if present(day) and present(normalized) and not re.fullmatch(r'[-+]?0+(?:[.,]0+)?',str(normalized)):
                if len(extra)>=2 and kind=='statement' and description_key in BALANCE_ROWS:
                    balance, document=extra[:2]
                    if present(balance) and (not present(document) or isinstance(document,str) and document.strip() in ('-', '—')):
                        try:
                            if SpreadsheetImport.amount(normalized)==SpreadsheetImport.amount(scalar_amount(balance)):
                                continue
                        except ValueError:
                            pass
                raise ValueError(f'Linha {line}: total ou saldo com valor na coluna de lançamento.')
            continue
        if not any(present(value) for value in (day,description,amount)):
            continue
        if not present(amount) and kind=='xp_statement' and not any(
                isinstance(value,date) or isinstance(value,str) and DATED_CELL.match(value.strip())
                for value in (day,extra[1])):
            continue
        if kind!='xp_statement' and not present(day) and not present(amount):
            continue
        day = decode_day(day,date_context,date_decoder)
        keep_sign=(kind in ('bb_statement','typed_statement','signed_statement','detailed_statement')
                   or kind=='statement' and len(columns)>7 and columns[7] is not None)
        amount = scalar_amount(amount,keep_credit_sign=keep_sign)
        yield line, (day,description,amount,holder,installment,extra)


def declared_cents(value):
    if type(value) in (float,int):
        value,_=SpreadsheetImport.numeric_cell_amount(value)
    normalized=scalar_amount(value,keep_credit_sign=True)
    if re.fullmatch(r'[+-]?0+(?:[.,]0+)?',str(normalized)):
        return 0
    return int(SpreadsheetImport.amount(normalized)*100)