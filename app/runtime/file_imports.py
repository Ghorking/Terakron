from category_scope import supports
from account_dates import initial_date_error, initial_date_error_for, today_in_sao_paulo
from payment_methods import PaymentMethods
from finance_validation import DIFFERENT_ACCOUNTS, FinanceValidationError, FUTURE_REALIZED, INVALID_DATE, MISSING_DESTINATION, POSITIVE_AMOUNT, card_destination_error
"""Importação local: prévia sem gravação e lote confirmado atomicamente."""
import base64
import csv
import hashlib
import io
import json
import re
import secrets
import sys
import time
import zipfile
from itertools import islice
from interchange_states import STATE_COLUMNS,metadata,planning_metadata
from interchange_states import day as parse_import_day
from spreadsheet_import import SpreadsheetImport
import bradesco_import
import bank_report_import
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unicodedata import normalize

VENDOR=Path(__file__).resolve().parent/'vendor'
if str(VENDOR) not in sys.path:sys.path.insert(0,str(VENDOR))


class ImportFiles:
    COLUMNS=('data','tipo','conta','descricao','valor','conta_destino','categoria','subcategoria','pessoa','meio','id_externo','cartao','parcelas','parcela_inicial','mes_fatura','titular')
    STATE_COLUMNS=STATE_COLUMNS
    STATE_FORMAT_COLUMNS=COLUMNS+STATE_COLUMNS
    ALL_COLUMNS=STATE_FORMAT_COLUMNS+('registro',)
    CORRECTION_FIELDS=frozenset(ALL_COLUMNS)|{'modo_valor','gerar_previstas','portador','repeticao_cartao',
        'frequencia_cartao','intervalo_cartao','ocorrencias_cartao','aceite_contato','aceite_descricao','aceite_categoria','aceite_regra','card_decision'}
    REQUIRED={'data','tipo','valor'}
    MAX_BYTES=2*1024*1024
    MAX_ROWS=2000
    INSTALLMENT_SUFFIX=re.compile(r'(?:^|\s)([0-9]{1,4})\s*/\s*([0-9]{1,4})\s*$')
    NATIVE_BANK_TABLE = object()
    BANK_PROFILES = {'itau': 'Itaú', 'caixa': 'Caixa', 'bb': 'Banco do Brasil',
                     'santander': 'Santander', 'nubank': 'Nubank', 'c6': 'C6 Bank',
                     'bradesco': 'Bradesco', 'xp': 'XP', 'btg': 'BTG Pactual',
                     'inter': 'Inter', 'mercadopago': 'Mercado Pago', 'picpay': 'PicPay',
                     'pagbank': 'PagBank', 'sicredi': 'Sicredi', 'sicoob': 'Sicoob'}

    @classmethod
    def simple_headers(cls,names):
        columns=set(names)
        return len(columns)==len(names) and cls.REQUIRED<=columns<=set(cls.ALL_COLUMNS)

    @classmethod
    def described_installment_reference(cls, description):
        marker = cls.INSTALLMENT_SUFFIX.search(description)
        if (marker is None or any(part.startswith('0') for part in marker.groups())
                or not any(letter.isalpha() for letter in description[:marker.start()])):
            return None
        number, total = map(int, marker.groups())
        if total > 1 and 1 <= number <= total <= 1200:
            return description[:marker.start()].strip(), number, total
        return None

    @classmethod
    def described_installment(cls, description, raw=None):
        reference = cls.imported_installment_reference(raw or {}, description)
        if reference and reference[1] < reference[2]:
            _, number, total = reference
            return {'number': number, 'total': total}
        return None

    @staticmethod
    def native_installment_reference(value):
        """Parse a dedicated bank column, where the value is not a date."""
        marker = re.fullmatch(r'\s*([0-9]{1,4})\s*(?:/|de)\s*([0-9]{1,4})\s*', value, re.I)
        if marker:
            number, total = map(int, marker.groups())
            if 1 <= number <= total <= 1200 and total > 1:
                return number, total
        return None

    @classmethod
    def imported_installment_reference(cls, raw, description):
        description=raw.get('_installment_source_description',description)
        reference = cls.described_installment_reference(description)
        label = raw.get('_native_installment_label')
        if not label:
            return reference
        native = cls.native_installment_reference(label)
        return (reference[0] if reference else description, *native) if native else None

    @classmethod
    def description_with_installment(cls, description, reference):
        description = ' '.join(str(description or '').split())
        _, number, total = reference
        entered = cls.INSTALLMENT_SUFFIX.search(description)
        if entered:
            actual_number, actual_total = map(int, entered.groups())
            if (actual_number, actual_total) != (number, total):
                raise FinanceValidationError(
                    f'A descrição indica {actual_number}/{actual_total}, mas o arquivo indica {number}/{total}. Confira a descrição.',
                    field='description')
            return description
        suffix = f' {number}/{total}'
        if len(description) + len(suffix) > 160:
            raise FinanceValidationError(
                f'Reduza a descrição para até {160 - len(suffix)} caracteres para acrescentar {number}/{total}.',
                field='description')
        return (description or 'Débito importado') + suffix

    @staticmethod
    def spreadsheet_dates(values, names, decode_date):
        date_columns={'data','data prevista','data efetiva','venc. fatura','mês da fatura','data_prevista','data_conferencia'}
        for index,name in enumerate(names):
            if index>=len(values):
                break
            value=values[index]
            if name in date_columns and type(value) in (int,float) and 25000<=value<100000:
                values[index]=decode_date(value).date()
        return values

    @classmethod
    def bradesco_rows(cls, rows, start, kind):
        yield (cls.NATIVE_BANK_TABLE,)
        previous_balance = None
        summary = {}
        payment_rows = []
        holder_rows = {}
        invoice_openings = []
        invoice_entries = []
        statement_balances=[]
        statement_entries=[]
        for line, values, party, detail, detail_line in bradesco_import.table_rows(
                rows,start,kind,cls.MAX_ROWS*5,summary_values=summary,balance_summary=statement_balances):
            if any(isinstance(value, str) and len(value) > 2048 for value in values):
                raise ValueError(f'Linha {line}: célula de texto excessiva (máximo 2.048 caracteres).')
            if kind == 'statement':
                day, description, document, credit, debit, _ = values
                record = cls.bank_split_row(dict(data=day, descricao=description, credito=credit,
                                                 debito=debit), line)
                bank_report_import.add_document_reference(record,document)
                if party:
                    record.update(pessoa=party, _bradesco_statement_contact=True)
                if detail:
                    record.update(_bradesco_rule_detail=detail,_bradesco_detail_line=detail_line)
                statement_entries.append((line,record))
                choice = 'Selecione a conta bancária correspondente.'
            else:
                holder = party
                day, description, _, amount = values
                amount = bank_report_import.scalar_amount(amount)
                prior_balance, previous_balance = previous_balance, None
                if bradesco_import.label(description) == 'saldoanterior':
                    invoice_openings.append(amount)
                    try:
                        previous_balance = (holder, bradesco_import.invoice_day_key(day), SpreadsheetImport.amount(amount))
                    except ValueError:
                        previous_balance = None
                    continue
                record = cls.signed_row(dict(date=day, title=description, amount=amount), 'invoice')
                name, last_four = holder or ('', None)
                record.update(_bradesco_invoice=True,_entry_destination='default',cartao=name)
                if last_four:
                    record['_bradesco_card_last_four'] = last_four
                    holder_rows.setdefault(Imports.name_key(name), {}).setdefault(last_four, []).append(record)
                    record['_sheet_notices'].append(f'Cartão no arquivo Bradesco: final {last_four}.')
                if (prior_balance and prior_balance[0]==holder and prior_balance[1]
                        and bradesco_import.is_payment(description)
                        and prior_balance[1]==bradesco_import.invoice_day_key(day)):
                    try:
                        debit = -SpreadsheetImport.amount(amount)
                        if 0 < debit <= prior_balance[2]:
                            record['_bradesco_payment_cents'] = int(debit * 100)
                            record['_bradesco_opening_cents'] = int(prior_balance[2] * 100)
                            payment_rows.append((record,prior_balance[2],debit))
                    except ValueError:
                        pass
                if isinstance(day, str) and bradesco_import.DAY_MONTH.fullmatch(day.strip()):
                    record['_bradesco_day_month'] = day.strip()
                invoice_entries.append((amount,record))
                choice = 'Selecione o cartão e o mês da fatura.'
            record['_sheet_notices'][0] = f'Tabela do Bradesco reconhecida. {choice}'
            record['_identified_bank'] = 'Bradesco'
            yield line, record
        if statement_balances and statement_entries:
            notice=bank_report_import.check_statement_balance(statement_balances,statement_entries)
            statement_entries[0][1]['_sheet_notices'].append(notice)
        for endings in holder_rows.values():
            if len(endings) < 2:
                continue
            for last_four, block in endings.items():
                for record in block:
                    record['cartao'] = f"{record['cartao']} - {last_four}"
                    record['_bradesco_holder_ambiguous'] = True
                    record['_sheet_notices'].append(
                        'Há mais de um cartão com este nome na fatura. Confira o portador deste final na revisão.'
                    )
        if payment_rows and summary:
            try:
                balances = {SpreadsheetImport.amount(bank_report_import.scalar_amount(value))
                            for value in summary.get('saldoanterior', ())}
                payments = {abs(SpreadsheetImport.amount(bank_report_import.scalar_amount(value)))
                            for value in summary.get('(-)pagamentos/creditos', ())}
                matches = len(balances) <= 1 and len(payments) <= 1
                if balances and payments:
                    matches = matches and min(balances) >= max(p[1] for p in payment_rows) and min(payments) >= sum(p[2] for p in payment_rows)
            except ValueError:
                matches = False
            if not matches:
                for record, _, _ in payment_rows:
                    record.pop('_bradesco_payment_cents')
                    record.pop('_bradesco_opening_cents')
                    record['_bradesco_payment_conflict'] = True
        if invoice_entries:
            notice=bank_report_import.check_invoice_total(summary,invoice_openings,invoice_entries)
            cls.add_invoice_notice(invoice_entries,notice)

    @staticmethod
    def add_invoice_notice(entries,notice):
        _,first=next((item for item in entries if not item[1].get('_invoice_non_purchase')),entries[0])
        first['_sheet_notices'].append(notice)

    @classmethod
    def native_bank_rows(cls, rows, profile, date_decoder=None):
        _, bank, kind, columns, _ = profile
        yield (cls.NATIVE_BANK_TABLE,)
        holder_rows={}
        has_balance=kind in ('statement','typed_statement','signed_statement','xp_statement','detailed_statement') or (kind=='bb_statement' and columns[8] is not None)
        balance_summary=[] if has_balance else None
        statement_records=[]
        invoice_summary=[] if kind=='typed_invoice' or kind=='invoice' and bank in ('Itaú','C6 Bank','XP') else None
        invoice_records=[]
        for line,(day,description,amount,holder,installment,extra) in bank_report_import.iter_rows(
                rows,profile,date_decoder,balance_summary=balance_summary,invoice_summary=invoice_summary):
            if any(isinstance(value,str) and len(value)>2048 for value in (day,description,amount,holder,installment)):
                raise ValueError(f'Linha {line}: célula de texto excessiva (máximo 2.048 caracteres).')
            invoice=kind.endswith('invoice')
            if kind=='by_destination':
                record=dict(data=day,descricao=description,valor=amount,_signed_by_destination=True,
                            _sheet_notices=[])
            elif invoice:
                if kind=='typed_invoice':
                    direction, category, *currency = extra
                    if currency and bank_report_import.label(currency[0]) not in bank_report_import.BRL_LABELS:
                        raise ValueError(f'Linha {line}: a coluna Moeda precisa confirmar valores em reais na fatura.')
                    direction = bradesco_import.label(direction)
                    fields = dict(date=day,title=description,amount=amount,category=category)
                    if direction in ('compra','despesa','debito'):
                        try:
                            fields['amount'] = abs(SpreadsheetImport.amount(amount))
                        except (TypeError,ValueError):
                            pass
                    record = cls.signed_row(fields,'invoice')
                    credit_type=direction in ('pagamento','credito','estorno','reembolso','ajustecredito')
                    if (credit_type
                            or bank_report_import.invoice_credit_description(description)):
                        record['_invoice_non_purchase']=True
                        if direction in ('estorno','reembolso') and not bank_report_import.is_payment(description):
                            record['_invoice_refund']=True
                    elif direction not in ('compra','despesa','debito'):
                        record.update(_sheet_error='Confira se o lançamento é compra, pagamento ou estorno.',
                                      _sheet_error_field='kind')
                    record['_sheet_notices'].insert(0,'Fatura com coluna Tipo reconhecida. Confira o cartão.')
                    total_amount=record['valor']
                    if record.get('_invoice_non_purchase'):
                        total_amount='-'+total_amount if credit_type and total_amount else None
                    invoice_records.append((line,total_amount,record))
                    yield line,record
                    continue
                installment_amount = None
                ambiguous_installment = False
                if bank=='Fatura por estabelecimento' and isinstance(installment,str):
                    breakdown = re.fullmatch(r'\s*(\d{1,3})\s*[x×]\s*(?:R\$\s*)?([\d.,]+)\s*',installment,re.I)
                    if breakdown:
                        try:
                            total = SpreadsheetImport.amount(amount)
                            part = SpreadsheetImport.amount(breakdown[2])
                            count = int(breakdown[1])
                            if count>0 and part>0 and (
                                    total==part or abs(total-part*count)<=count*Decimal('.01')):
                                installment_amount = part
                            else:
                                ambiguous_installment = True
                        except (TypeError,ValueError):
                            ambiguous_installment = True
                if installment_amount is not None:
                    amount = installment_amount
                record=cls.signed_row(dict(date=day,title=description,amount=amount),'invoice')
                if ambiguous_installment:
                    record.update(_sheet_error='O total e a parcela divergem. Informe o valor cobrado nesta fatura.',
                                  _sheet_error_field='amount')
                if bank=='Fatura com categoria':
                    record['categoria']=extra[0]
                if kind=='signed_invoice':
                    category,currency=extra
                    if columns[6] is not None and bank_report_import.label(currency) not in bank_report_import.BRL_LABELS:
                        raise ValueError(f'Linha {line}: a coluna Moeda precisa confirmar valores em reais na fatura.')
                    record['categoria']=category
                if holder:
                    record['_native_card_holder']=True
                    record['cartao']=holder
                if bank in ('Itaú','C6 Bank'):
                    last_four=bank_report_import.card_last_four(extra[0],suffix_only=bank=='C6 Bank')
                    if last_four:
                        record['_sheet_notices'].append(f'Cartão no arquivo: final {last_four}.')
                        if holder:
                            record['_native_card_last_four']=last_four
                            holder_rows.setdefault(Imports.name_key(' '.join(str(holder).split())),{}).setdefault(last_four,[]).append(record)
                if bank == 'Itaú':
                    record['_sheet_notices'].append(
                        'Confira o portador no destino. O número mascarado não identifica o portador no TeraKron.')
                if installment and bradesco_import.label(str(installment)) not in ('-','1','1/1','avista','unica'):
                    record['_native_installment_label'] = str(installment)
                    record['_sheet_notices'].append(
                        f'Parcela no arquivo: {installment}. A importação registra apenas o valor desta fatura.')
            else:
                if kind=='bb_statement':
                    details = extra[0]
                    if columns[9] is not None and bank_report_import.label(extra[4]) not in bank_report_import.BRL_LABELS:
                        raise ValueError(f'Linha {line}: a coluna Moeda precisa confirmar valores em reais no extrato.')
                    description = ' - '.join(dict.fromkeys(
                        ' '.join(str(value).split()) for value in (description,details)
                        if bradesco_import.present(value)))
                    shortened = len(description)>160
                    description = description[:160]
                source=dict(data=day,descricao=description,valor=amount)
                if bank=='Extrato consolidado' and bank_report_import.label(extra[3]) not in bank_report_import.BRL_LABELS:
                    raise FinanceValidationError(
                        'O extrato consolidado tem linhas sem moeda BRL. Separe as moedas e envie apenas os lançamentos em reais.',
                        code='204')
                if (kind in ('statement','typed_statement','signed_statement') and len(columns)>8 and columns[8] is not None
                        and bank_report_import.label(extra[3]) not in bank_report_import.BRL_LABELS):
                    raise ValueError(f'Linha {line}: a coluna Moeda precisa confirmar valores em reais no extrato.')
                if kind=='signed_statement':
                    source['identificador']=extra[1]
                if kind=='xp_statement':
                    source.update(liquidação=day,identificador=extra[2])
                record=cls.signed_row(source,'xp_statement' if kind=='xp_statement' else 'statement')
                if bank=='Extrato consolidado' and bradesco_import.present(extra[4]):
                    details=' '.join(str(extra[4]).split())
                    record['_sheet_notices'].append(f'Detalhes no arquivo: {details[:240]}')
                if kind=='bb_statement' and shortened:
                    record['_sheet_notices'].append('Descrição e detalhes reduzidos a 160 caracteres.')
                if kind=='bb_statement' and bradesco_import.present(details):
                    record['_bank_contact_hint'] = ' '.join(str(details).split())
                if kind=='bb_statement':
                    bank_report_import.add_document_reference(record,extra[2])
                if kind=='detailed_statement':
                    if columns[9] is not None and bank_report_import.label(extra[4]) not in bank_report_import.BRL_LABELS:
                        raise ValueError(f'Linha {line}: a coluna Moeda precisa confirmar valores em reais no extrato.')
                    bank_report_import.add_document_reference(record,extra[1])
                has_direction=(kind=='bb_statement' or kind in ('statement','signed_statement','detailed_statement')
                               and len(columns)>7 and columns[7] is not None)
                if has_direction and record['valor']:
                    marker_index=1 if kind=='bb_statement' else 2
                    marker = bradesco_import.label(extra[marker_index])
                    if marker in bank_report_import.DEBIT_MARKERS and not str(amount).startswith('+'):
                        record['tipo']='despesa'
                    elif marker not in bank_report_import.CREDIT_MARKERS or record['tipo']=='despesa':
                        record.update(tipo='',_sheet_error_field='kind',
                                      _sheet_error='Confira a natureza. O indicador de débito/crédito está ausente, é desconhecido ou diverge do sinal do valor.')
                if kind=='settlement_statement' and str(extra[0] or '').strip().upper()!='BRL':
                    raise FinanceValidationError('O relatório Dinheiro em conta precisa informar a moeda BRL em todas as linhas.',code='204')
                if kind=='typed_statement':
                    direction, category, _, _ = extra
                    direction=bradesco_import.label(direction)
                    if direction in bank_report_import.DEBIT_MARKERS and record['valor'] and not str(amount).startswith('+'):
                        record['tipo']='despesa'
                    elif direction not in bank_report_import.CREDIT_MARKERS or record['tipo']=='despesa':
                        record.update(tipo='',_sheet_error_field='kind',
                                      _sheet_error='Confira o tipo e o sinal do valor desta linha.')
                    record['categoria']=category
            record['_sheet_notices'].insert(0,f'Cabeçalho reconhecido ({bank}). Confira o destino antes de confirmar.')
            if bank in cls.BANK_PROFILES.values():
                record['_identified_bank'] = bank
            if balance_summary is not None:
                statement_records.append((line,record))
            if invoice_summary is not None:
                invoice_records.append((line,amount,record))
            yield line,record
        if balance_summary:
            notice=bank_report_import.check_statement_balance(balance_summary,statement_records)
            if notice:
                statement_records[0][1]['_sheet_notices'].append(notice)
        if invoice_summary is not None and invoice_records:
            first,last=invoice_records[0][0],invoice_records[-1][0]
            openings=[value for line,key,value in invoice_summary if key=='saldoanterior' and line<first]
            totals=[value for line,key,value in invoice_summary if key=='totaldafatura' and line>last]
            summary={}
            if any(key=='totaldafatura' for _,key,_ in invoice_summary):
                if len(invoice_summary)!=len(openings)+len(totals):
                    openings=[]  # Do not choose one of several summaries within the transaction table.
                summary['totaldafaturaemreal']=totals
            entries=[(amount,record) for _,amount,record in invoice_records]
            notice=bank_report_import.check_invoice_total(summary,openings,entries)
            cls.add_invoice_notice(entries,notice)
        for endings in holder_rows.values():
            if len(endings)<2:
                continue
            for last_four,block in endings.items():
                for record in block:
                    record['cartao']=f"{record['cartao']} - {last_four}"
                    record['_native_card_holder_ambiguous']=True
                    record['_sheet_notices'].append('Confira o portador deste final. Há mais de um cartão com esse nome no arquivo.')

    @classmethod
    def mapped_bank_rows(cls, rows, profile, date_decoder=None):
        _, bank, kind, _, _ = profile
        yield (cls.NATIVE_BANK_TABLE,)
        holder_rows={}
        for line,(day,description,amount,holder,installment,extra) in bank_report_import.iter_rows(
                rows,profile,date_decoder):
            if any(isinstance(value,str) and len(value)>2048 for value in (day,description,amount,holder,installment)):
                raise ValueError(f'Linha {line}: célula de texto excessiva (máximo 2.048 caracteres).')
            invoice=kind in ('invoice','typed_invoice')
            if kind=='by_destination':
                record=dict(data=day,descricao=description,valor=amount,_signed_by_destination=True,
                            _sheet_notices=[])
            elif invoice:
                if kind=='typed_invoice':
                    direction, category = extra
                    direction = bradesco_import.label(direction)
                    fields = dict(date=day,title=description,amount=amount,category=category)
                    if direction in ('compra','despesa','debito'):
                        try:
                            fields['amount'] = abs(SpreadsheetImport.amount(amount))
                        except (TypeError,ValueError):
                            pass
                    record = cls.mapped_signed_row(fields,'invoice')
                    if (direction in ('pagamento','credito','estorno','reembolso','ajustecredito')
                            or bank_report_import.invoice_credit_description(description)):
                        record['_invoice_non_purchase']=True
                        if direction in ('estorno','reembolso') and not bank_report_import.is_payment(description):
                            record['_invoice_refund']=True
                    elif direction not in ('compra','despesa','debito'):
                        record.update(_sheet_error='Confira se o lançamento é compra, pagamento ou estorno.',
                                      _sheet_error_field='kind')
                    record['_sheet_notices'].insert(0,'Fatura com coluna Tipo reconhecida. Confira o cartão.')
                    yield line,record
                    continue
                installment_amount = None
                ambiguous_installment = False
                if bank=='Fatura por estabelecimento' and isinstance(installment,str):
                    breakdown = re.fullmatch(r'\s*(\d{1,3})\s*[x×]\s*(?:R\$\s*)?([\d.,]+)\s*',installment,re.I)
                    if breakdown:
                        try:
                            total = SpreadsheetImport.amount(amount)
                            part = SpreadsheetImport.amount(breakdown[2])
                            count = int(breakdown[1])
                            if count>0 and part>0 and (
                                    total==part or abs(total-part*count)<=count*Decimal('.01')):
                                installment_amount = part
                            else:
                                ambiguous_installment = True
                        except (TypeError,ValueError):
                            ambiguous_installment = True
                if installment_amount is not None:
                    amount = installment_amount
                record=cls.mapped_signed_row(dict(date=day,title=description,amount=amount),'invoice')
                if ambiguous_installment:
                    record.update(_sheet_error='O total e a parcela divergem. Informe o valor cobrado nesta fatura.',
                                  _sheet_error_field='amount')
                if bank=='Fatura com categoria':
                    record['categoria']=extra[0]
                if holder:
                    record['_native_card_holder']=True
                    record['cartao']=holder
                if bank in ('Itaú','C6 Bank'):
                    last_four=bank_report_import.card_last_four(extra[0],suffix_only=bank=='C6 Bank')
                    if last_four:
                        record['_sheet_notices'].append(f'Cartão no arquivo: final {last_four}.')
                        if holder:
                            record['_native_card_last_four']=last_four
                            holder_rows.setdefault(Imports.name_key(' '.join(str(holder).split())),{}).setdefault(last_four,[]).append(record)
                if bank == 'Itaú':
                    record['_sheet_notices'].append(
                        'Confira o portador no destino. O número mascarado não identifica o portador no TeraKron.')
                if installment and bradesco_import.label(str(installment)) not in ('-','1','1/1','avista','unica'):
                    record['_native_installment_label'] = str(installment)
                    record['_sheet_notices'].append(
                        f'Parcela no arquivo: {installment}. A importação registra apenas o valor desta fatura.')
            else:
                if kind=='bb_statement':
                    details = extra[0]
                    description = ' - '.join(dict.fromkeys(
                        ' '.join(str(value).split()) for value in (description,details)
                        if bradesco_import.present(value)))
                    shortened = len(description)>160
                    description = description[:160]
                record=cls.mapped_signed_row(dict(data=day,descricao=description,valor=amount),'statement')
                if kind=='bb_statement' and shortened:
                    record['_sheet_notices'].append('Descrição e detalhes reduzidos a 160 caracteres.')
                if kind=='bb_statement' and bradesco_import.present(details):
                    record['_bank_contact_hint'] = ' '.join(str(details).split())
                if (kind=='bb_statement' or kind=='statement' and len(extra)==3) and record['valor']:
                    marker = bradesco_import.label(extra[-1])
                    if marker in bank_report_import.DEBIT_MARKERS and not str(amount).startswith('+'):
                        record['tipo']='despesa'
                    elif marker not in bank_report_import.CREDIT_MARKERS or record['tipo']=='despesa':
                        record.update(tipo='',_sheet_error_field='kind',
                                      _sheet_error='Confira a natureza. O indicador de débito/crédito está ausente, é desconhecido ou diverge do sinal do valor.')
                if kind=='settlement_statement' and str(extra[0] or '').strip().upper()!='BRL':
                    raise FinanceValidationError('O relatório Dinheiro em conta precisa informar a moeda BRL em todas as linhas.',code='204')
                if kind=='typed_statement':
                    direction, category = extra
                    direction=bradesco_import.label(direction)
                    if direction in ('saida','debito','d','despesa') and record['valor'] and not str(amount).startswith('+'):
                        record['tipo']='despesa'
                    elif direction not in ('entrada','credito','c','receita') or record['tipo']=='despesa':
                        record['tipo']=''
                        record['_sheet_notices'].append('Confira o tipo e o sinal do valor desta linha.')
                    record['categoria']=category
            record['_sheet_notices'].insert(0,f'Cabeçalho reconhecido ({bank}). Confira o destino antes de confirmar.')
            if bank in cls.BANK_PROFILES.values():
                record['_identified_bank'] = bank
            yield line,record
        for endings in holder_rows.values():
            if len(endings)<2:
                continue
            for last_four,block in endings.items():
                for record in block:
                    record['cartao']=f"{record['cartao']} - {last_four}"
                    record['_native_card_holder_ambiguous']=True
                    record['_sheet_notices'].append('Confira o portador deste final. Há mais de um cartão com esse nome no arquivo.')

    @staticmethod
    def mapped_signed_row(row, profile):
        invoice = profile == 'invoice'
        xp_statement = profile == 'xp_statement'
        amount = row['amount' if invoice else 'valor']
        notices = ['Formato de fatura identificado pelo cabeçalho. Selecione o cartão e a competência da fatura.'
                   if invoice else 'Formato de extrato identificado pelo cabeçalho. Selecione a conta e revise as transferências antes de confirmar.']
        if xp_statement:
            notices.append('Estrutura de extrato da XP reconhecida. A data usada é a liquidação.')
        day_field = 'date' if invoice else 'liquidação' if xp_statement else 'data'
        descriptions = ('title','lançamento','descrição','descricao')
        result = dict(data=row[day_field], tipo='despesa', valor='',
                      descricao=next((row[key] for key in descriptions if key in row),None),
                      estado='confirmado',registro='realizado',_signed_profile=profile,_sheet_notices=notices)
        if xp_statement:
            result['_identified_bank'] = 'XP'
        if invoice and row.get('category'):
            result['categoria'] = row['category']
        if invoice and bank_report_import.invoice_credit_description(result['descricao']):
            result['_invoice_non_purchase'] = True
        if not invoice:
            result['id_externo'] = row.get('identificador')
        try:
            if type(amount) in (int,float):
                amount, rounded = SpreadsheetImport.numeric_cell_amount(amount)
                if rounded:
                    notices.append('Valor numérico do Excel arredondado para duas casas.')
            if isinstance(amount,str) and amount.strip().startswith('- '):
                amount = '-' + amount.strip()[1:].strip()
            value = SpreadsheetImport.amount(amount)
        except (TypeError,ValueError):
            result['tipo'] = 'despesa' if invoice else ''
            notices.append('Valor ilegível no arquivo. Confira o valor e a natureza na prévia.')
            return result
        if invoice and value < 0:
            result.update(valor=format(abs(value),'.2f'),_invoice_non_purchase=True)
            if (bradesco_import.label(result['descricao']).startswith(('estorno','devolucao','reembolso'))
                    and not re.search(r'pagamento|pgtofatura|pagfatura',bradesco_import.label(result['descricao']))):
                result['_invoice_refund']=True
            return result
        result.update(tipo='despesa' if invoice or value < 0 else 'receita',valor=format(abs(value),'.2f'))
        return result

    @staticmethod
    def signed_headers(names):
        columns = set(names)
        if len(columns) != len(names):
            return None
        if columns in ({'date','title','amount'}, {'date','title','amount','category'}):
            return 'invoice'
        if columns in ({'data','valor','identificador','descrição'}, {'data','valor','identificador','descricao'}):
            return 'statement'
        if columns == {'liquidação','valor','identificador','lançamento'}:
            return 'xp_statement'
        return None

    @staticmethod
    def signed_row(row, profile):
        invoice = profile == 'invoice'
        xp_statement = profile == 'xp_statement'
        amount = row['amount' if invoice else 'valor']
        notices = ['Formato de fatura identificado pelo cabeçalho. Selecione o cartão e a competência da fatura.'
                   if invoice else 'Formato de extrato identificado pelo cabeçalho. Selecione a conta e revise as transferências antes de confirmar.']
        if xp_statement:
            notices.append('Estrutura de extrato da XP reconhecida. A data usada é a liquidação.')
        day_field = 'date' if invoice else 'liquidação' if xp_statement else 'data'
        descriptions = ('title','lançamento','descrição','descricao')
        result = dict(data=row[day_field], tipo='despesa', valor='',
                      descricao=next((row[key] for key in descriptions if key in row),None),
                      estado='confirmado',registro='realizado',_signed_profile=profile,_sheet_notices=notices)
        if xp_statement:
            result['_identified_bank'] = 'XP'
        if invoice and row.get('category'):
            result['categoria'] = row['category']
        if invoice and bank_report_import.invoice_credit_description(result['descricao']):
            result['_invoice_non_purchase'] = True
        if not invoice:
            result['id_externo'] = row.get('identificador')
        try:
            if type(amount) in (int,float):
                amount, rounded = SpreadsheetImport.numeric_cell_amount(amount)
                if rounded:
                    notices.append('Valor numérico do Excel arredondado para duas casas.')
            if isinstance(amount,str) and amount.strip().startswith('- '):
                amount = '-' + amount.strip()[1:].strip()
            value = SpreadsheetImport.amount(amount)
        except (TypeError,ValueError):
            result['tipo'] = 'despesa' if invoice else ''
            notices.append('Valor ilegível no arquivo. Confira o valor e a natureza na prévia.')
            return result
        if invoice and value < 0:
            result.update(valor=format(abs(value),'.2f'),_invoice_non_purchase=True)
            if (bradesco_import.label(result['descricao']).startswith(('estorno','devolucao','reembolso'))
                    and not re.search(r'pagamento|pgtofatura|pagfatura',bradesco_import.label(result['descricao']))):
                result['_invoice_refund']=True
            return result
        result.update(tipo='despesa' if invoice or value < 0 else 'receita',valor=format(abs(value),'.2f'))
        return result

    @staticmethod
    def bank_split_headers(names, *, allow_extras=False):
        aliases = {'data': 'data', 'historico': 'descricao', 'descricao': 'descricao',
                   'debito': 'debito', 'debito(r$)': 'debito', 'valordebito': 'debito',
                   'credito': 'credito', 'credito(r$)': 'credito', 'valorcredito': 'credito',
                   'saldo': 'saldo', 'saldo(r$)': 'saldo',
                   'documento': 'documento', 'docto': 'documento'}
        folded = [bradesco_import.label(name) for name in names]
        mapped = [aliases.get(name) for name in folded]
        known=[role for role in mapped if role is not None]
        if ((not allow_extras and len(known)!=len(mapped)) or len(set(known))!=len(known)
                or not {'data','debito','credito'}<=set(known)):
            return None
        return mapped

    @staticmethod
    def bank_split_row(row, line):
        values = {}
        record = dict(data=row['data'],descricao=row.get('descricao'),estado='confirmado',registro='realizado',
                      _bank_split=True,_sheet_notices=[
                          'Extrato com colunas Débito e Crédito. Selecione a conta bancária correspondente.'])
        for key in ('debito','credito'):
            value = bank_report_import.scalar_amount(row.get(key))
            if value is None or type(value) in (int,float) and value == 0 or (
                    isinstance(value,str) and re.fullmatch(r'(?:|-|[+-]?0+(?:[.,]0+)?)',value.strip())):
                values[key] = 0
                continue
            try:
                if type(value) in (int,float):
                    value, _ = SpreadsheetImport.numeric_cell_amount(value)
                values[key] = SpreadsheetImport.amount(value)
            except (TypeError,ValueError):
                record['_sheet_notices'].append(f'Linha {line}: confira o valor na coluna {key}.')
                return dict(record,tipo='despesa' if key=='debito' else 'receita',valor='')
        if values['credito'] < 0 or bool(values['credito']) == bool(values['debito']):
            record['_sheet_notices'].append(f'Linha {line}: o extrato deve indicar apenas um débito ou um crédito positivo. Confira a natureza e o valor.')
            return dict(record,tipo='',valor='')
        kind = 'despesa' if values['debito'] else 'receita'
        return dict(record,tipo=kind,valor=format(abs(values['debito'] or values['credito']),'.2f'))

    @classmethod
    def upload(cls,filename,content):
        if not isinstance(filename,str) or not 1<=len(filename)<=180:raise ValueError('Informe um nome de arquivo válido.')
        if not isinstance(content,str) or len(content)>cls.MAX_BYTES*4//3+8:raise ValueError('Arquivo maior que 2 MB.')
        try:raw=base64.b64decode(content,validate=True)
        except (ValueError,TypeError):raise ValueError('Arquivo inválido.') from None
        if not raw or len(raw)>cls.MAX_BYTES:raise ValueError('Selecione um arquivo não vazio de até 2 MB.')
        suffix=Path(filename).suffix.lower()
        return raw,suffix

    @classmethod
    def read(cls,filename,content,*,invert_sign=False):
        if type(invert_sign) is not bool:raise ValueError('Opção de sinal inválida.')
        raw,suffix=cls.upload(filename,content)
        if suffix=='.pdf':
            if invert_sign:
                raise ValueError('O PDF já identifica crédito e débito. Desmarque a inversão de sinal.')
            import caixa_pdf
            pages = caixa_pdf.extract(raw,document='bank')
            movements = caixa_pdf.btg_table_rows(pages)
            bank = 'BTG Pactual' if movements is not None else 'Caixa'
            summary=[]
            running_balances={}
            if movements is None:
                movements = caixa_pdf.table_rows(pages,balance_summary=summary,running_balances=running_balances)
            parsed=[]
            for line,(kind,day,description,amount,direction) in enumerate(movements,2):
                invoice=kind=='invoice'
                if invoice:
                    record=cls.signed_row(dict(date=day,title=description,amount=amount),'invoice')
                    if direction=='C' or bradesco_import.label(description).startswith(
                            bank_report_import.PAYMENT_MARKERS+('obrigadopelopagamento',)):
                        record['_invoice_non_purchase']=True
                    if bradesco_import.DAY_MONTH.fullmatch(day):
                        record['_caixa_day_month']=day
                else:
                    record=cls.signed_row(dict(data=day,descricao=description,
                                               valor=('-' if direction=='D' else '')+amount),'statement')
                record['_sheet_notices'].append(f'PDF identificado ({bank}). Confira a data, o valor em reais e o destino.')
                record['_identified_bank'] = bank
                parsed.append((line,record))
            if summary and parsed:
                notice=bank_report_import.check_statement_balance(summary,parsed,running_balances=running_balances)
                parsed[0][1]['_sheet_notices'].append(notice)
            return raw,parsed
        if suffix=='.ofx':
            if invert_sign:raise ValueError('OFX já informa o sinal bancário; confira débitos e créditos na prévia sem inverter sinais.')
            from ofx_import import OFXImport
            return raw,OFXImport.read(raw)
        if suffix=='.csv':rows=cls.csv_rows(raw)
        elif suffix=='.xlsx':rows=cls.xlsx_rows(raw)
        elif suffix=='.xls':rows=cls.xls_rows(raw)
        else:raise ValueError('Use CSV, Excel .xls ou .xlsx, OFX ou PDF compatível.')
        try:header=next(rows)
        except StopIteration:raise ValueError('Arquivo sem cabeçalho.') from None
        if header == (cls.NATIVE_BANK_TABLE,):
            if invert_sign:
                raise ValueError('O arquivo já informa o sinal bancário. Confira os valores na prévia.')
            parsed = list(islice(rows, cls.MAX_ROWS + 1))
            if len(parsed) > cls.MAX_ROWS:
                raise ValueError('Limite de 2.000 linhas por arquivo.')
            if not parsed:
                raise ValueError('Arquivo sem lançamentos.')
            return raw, parsed
        names=[str(v).strip().lower() if v is not None else '' for v in header]
        csv_tail = suffix=='.csv' and bool(names) and not names[-1]
        if csv_tail:
            while names and not names[-1]:
                names.pop()
        source_header=tuple(names)
        sheet_layout=SpreadsheetImport.recognizes(names)
        bank_split=None if sheet_layout else cls.bank_split_headers(names)
        signed_profile=None if sheet_layout or bank_split else cls.signed_headers(names)
        model=SpreadsheetImport.is_model(names)
        if invert_sign and not model:raise ValueError('A inversão de sinal requer o modelo de importação com coluna Valor.')
        if sheet_layout:names=SpreadsheetImport.normalize_headers(names)
        if not sheet_layout and not bank_split and not signed_profile:
            missing = sorted(cls.REQUIRED - set(names))
            issues = []
            if missing:
                issues.append('faltam as colunas obrigatórias do modelo simples (' + ', '.join(missing) + ')')
            if len(names) != len(set(names)):
                issues.append('há colunas repetidas')
            if set(names) - set(cls.ALL_COLUMNS):
                issues.append('há colunas vazias ou não reconhecidas')
            if issues:
                raise FinanceValidationError('Cabeçalho inválido: ' + '; '.join(issues) +
                                             '. Confira o modelo disponível na importação.', code='204')
        parsed=[]
        split_balances=[]
        for line,values in enumerate(rows,2):
            populated=[value for value in values if bank_report_import.present(value)]
            if not populated:continue
            if bank_split:
                if len(populated)==1 and bank_report_import.label(populated[0]) in bank_report_import.FUTURE:
                    break
                if cls.bank_split_headers(values,allow_extras=True) or bank_report_import.match_header(values):
                    raise ValueError('O arquivo contém outra tabela financeira. Separe os extratos antes de importar.')
            elif all(value is None or isinstance(value,str) for value in values):
                row_header=tuple(str(value or '').strip().lower() for value in values[:len(source_header)])
                if row_header==source_header or cls.transaction_header(values):
                    raise ValueError(f'Linha {line}: o arquivo contém outro cabeçalho financeiro. Separe as tabelas antes de importar.')
            if len(parsed)>=cls.MAX_ROWS:raise ValueError('Limite de 2.000 linhas por arquivo.')
            if csv_tail and len(values)>len(names):
                if any(str(value or '').strip() for value in values[len(names):]):
                    raise FinanceValidationError(f'Linha {line}: há dados em uma coluna sem cabeçalho.',code='204')
                values=values[:len(names)]
            if not (sheet_layout or bank_split or signed_profile) and len(values)<len(names):
                omitted=set(names[len(values):])
                if not omitted & cls.REQUIRED:
                    values=(*values, *([None] * (len(names)-len(values))))
            if len(values)!=len(names):raise ValueError(f'Linha {line}: número de colunas diferente do cabeçalho.')
            if any(isinstance(v,str) and len(v)>2048 for v in values):raise ValueError(f'Linha {line}: célula de texto excessiva (máximo 2.048 caracteres).')
            record=dict(zip(bank_split or names,values))
            if not (sheet_layout or bank_split or signed_profile) and 'titular' in record:
                card = str(record.get('cartao') or '').strip()
                bank = str(record.get('conta') or '').strip()
                if card and bank and Imports.name_key(bank)!=Imports.name_key(card):
                    record['_entry_ambiguous']=True
                    record['_sheet_notices']=[f'O arquivo informa Conta “{bank[:80]}” e Cartão “{card[:80]}”. Selecione o destino correto.']
                record.update(conta=card or bank,cartao=record.pop('titular'),
                              _entry_destination='card' if card else 'default',_native_card_holder=True)
            if bank_split:
                label=bank_report_import.label(record.get('descricao'))
                if not bank_report_import.present(record.get('data')) and label in bank_report_import.FUTURE:
                    break
                if label in bank_report_import.BALANCE_ROWS and 'saldo' in record:
                    try:
                        empty=all(not bank_report_import.present(value) or str(value).strip() in ('-','—')
                                  or bank_report_import.declared_cents(value)==0
                                  for value in (record['debito'],record['credito']))
                    except ValueError:
                        empty=False
                    if empty:
                        if label in ('saldoanterior','saldofinal'):
                            split_balances.append((line,label,record['saldo'],''))
                        continue
                split=cls.bank_split_row(record,line)
                bank_report_import.add_document_reference(split,record.get('documento'))
                parsed.append((line,split))
                continue
            if signed_profile:
                parsed.append((line,cls.signed_row(record,signed_profile)))
                continue
            rounded=[]
            if suffix in ('.xls','.xlsx'):
                for key in ('valor', 'valor previsto', 'valor efetivo'):
                    if type(record.get(key)) in (int,float):
                        record[key], changed = SpreadsheetImport.numeric_cell_amount(record[key])
                        if changed:
                            rounded.append(key.capitalize())
            record = SpreadsheetImport.adapt(record, invert_sign=invert_sign) if sheet_layout else record
            if rounded:
                record.setdefault('_sheet_notices', []).append(
                    ', '.join(rounded) + ': valor numérico do Excel arredondado para duas casas.')
            parsed.append((line,record))
        if not parsed:raise ValueError('Arquivo sem lançamentos.')
        if split_balances:
            parsed[0][1]['_sheet_notices'].append(bank_report_import.check_statement_balance(split_balances,parsed))
        return raw,parsed

    @classmethod
    def csv_rows(cls,raw,*,table_only=False):
        # ANSI só é admitido quando um cabeçalho reconhecido comprova a estrutura.
        ansi=False
        try:
            if raw.startswith((b'\xff\xfe',b'\xfe\xff')):text=raw.decode('utf-16')
            else:
                try:text=raw.decode('utf-8-sig')
                except UnicodeDecodeError:text=raw.decode('cp1252');ansi=True
        except UnicodeError:raise ValueError('Não foi possível ler os caracteres do CSV. Salve como CSV UTF-8 ou use o arquivo Excel .xlsx.') from None
        if '\0' in text:raise ValueError('CSV contém dados binários ou codificação não reconhecida. Salve como CSV UTF-8 ou use Excel .xlsx.')
        direct = re.match(r'(?i)^sep=([;,\t])\r?\n',text)
        prefix = int(direct is not None)
        if direct:
            text=text[direct.end():]
        if table_only:
            if direct:
                yield (direct[0].strip(),)
            try:
                delimiter=direct[1] if direct else csv.Sniffer().sniff(text[:8192],delimiters=';,\t').delimiter
            except csv.Error:
                # A report's title/period rows need not have the table's width.
                from import_column_mapping import content_headers
                candidates=[]
                structural=[]
                for candidate in (';',',','\t'):
                    try:
                        probe=list(islice(csv.reader(io.StringIO(text,newline=''),delimiter=candidate,strict=True),26))
                        if bradesco_import.scan(probe[:24]) or bank_report_import.scan(probe[:24]):
                            candidates.append(candidate)
                        elif len(content_headers(probe))==1:
                            structural.append(candidate)
                    except csv.Error:
                        continue
                candidates=candidates or structural
                if len(candidates)!=1:
                    raise ValueError('Não foi possível separar as colunas do CSV. Use CSV com vírgula, ponto e vírgula ou tabulação.') from None
                delimiter=candidates[0]
            yield from cls.csv_physical_rows(csv.reader(io.StringIO(text,newline=''),delimiter=delimiter,strict=True))
            return
        choices=[]
        for candidate in (direct[1],) if direct else (';',',','\t'):
            try:
                probe = csv.reader(io.StringIO(text,newline=''),delimiter=candidate,strict=True)
                header_at, header = next(
                    ((number, row) for number, row in enumerate(islice(probe,24),1)
                     if any(value.strip() for value in row)),
                    (1,[]),
                )
            except csv.Error:continue
            names=[v.strip().lower() for v in header]
            while names and not names[-1]:
                names.pop()
            sheet_layout=SpreadsheetImport.recognizes(names)
            native=cls.simple_headers(names)
            bank_split=cls.bank_split_headers(names)
            signed_profile=cls.signed_headers(names)
            bradesco_header=bradesco_import.header(header)
            if bradesco_header:
                choices.append((candidate,(header_at,bradesco_header[0])))
            elif sheet_layout or native or bank_split or signed_profile:
                choices.append((candidate,(header_at,None) if header_at>1 else None))
            else:
                try:
                    report = list(islice(csv.reader(io.StringIO(text,newline=''),delimiter=candidate,strict=True),24))
                    match = bradesco_import.scan(report)
                except csv.Error:
                    continue
                if match:
                    choices.append((candidate,match))
                elif xp := cls.xp_header_from_values(report):
                    choices.append((candidate,('xp',xp)))
                elif profile := bank_report_import.scan(report):
                    choices.append((candidate,profile))
                else:
                    for number, fields in enumerate(report[1:],2):
                        names=[value.strip().casefold() for value in fields]
                        if cls.bank_split_headers(names) or cls.signed_headers(names):
                            choices.append((candidate,(number,None)))
                            break
        if len(choices)>1:raise ValueError('Cabeçalho CSV ambíguo. Use uma única estrutura do modelo de importação, sem alterar os nomes das colunas.')
        if ansi and not choices:
            raise ValueError('CSV não reconhecido como planilha de lançamentos. Salve como CSV UTF-8 ou use o Excel de referência, preservando os cabeçalhos.')
        delimiter=choices[0][0] if choices else direct[1] if direct else ';'
        reader=csv.reader(io.StringIO(text,newline=''),delimiter=delimiter,strict=True)
        try:
            bank_table = choices[0][1] if choices else None
            if bank_table:
                if len(bank_table)==5:
                    start,*details=bank_table
                    next(islice(reader,start-1,start))
                    yield from cls.native_bank_rows(cls.csv_physical_rows(reader),(reader.line_num+prefix,*details))
                elif bank_table[0]=='xp':
                    yield from cls.xp_csv_rows(reader,bank_table[1],prefix=prefix)
                elif bank_table[1]:
                    first = max(1,bank_table[0] - 1)
                    if first>1:
                        next(islice(reader,first-2,first-1))
                    yield from cls.bradesco_rows(cls.csv_physical_rows(reader),reader.line_num+1+prefix,bank_table[1])
                else:
                    start=bank_table[0]
                    table = islice(reader,start - 1,None)
                    yield next(table)
                    for _ in range(reader.line_num - 1 + prefix):
                        yield ()
                    yield from cls.csv_physical_rows(reader)
            else:
                header = next(reader, None)
                if header is None:
                    return
                yield header
                for _ in range(reader.line_num - 1 + prefix):
                    yield ()
                yield from cls.csv_physical_rows(reader)
        except csv.Error:raise ValueError(f'CSV inválido na linha {reader.line_num + prefix}: confira aspas e separadores. Nenhuma linha foi importada.') from None

    @staticmethod
    def csv_physical_rows(reader):
        # Rows in the preview refer to physical lines, including quoted fields with line breaks.
        previous_end = reader.line_num
        for row in reader:
            yield row
            for _ in range(reader.line_num - previous_end - 1):
                yield ()
            previous_end = reader.line_num

    @staticmethod
    def xp_statement_header(sheet):
        return ImportFiles.xp_header_from_values(sheet.iter_rows(max_row=24,max_col=18,values_only=True))

    @staticmethod
    def xp_header_from_values(rows):
        labels = ('movimentação', 'liquidação', 'lançamento', 'valor (r$)', 'saldo (r$)')
        for number, row in enumerate(rows,1):
            cells = [(index,str(value).strip().casefold()) for index,value in enumerate(row)
                     if value is not None and str(value).strip()]
            if tuple(label for _,label in cells)==labels:
                return number, tuple(index for index,_ in cells)
        return None

    @classmethod
    def xp_posted_rows(cls, rows, header_line, columns):
        day, settlement, description, amount, balance = columns
        profile=(header_line,'XP','xp_statement',
                 (settlement,description,amount,None,None,balance,day,None),None)
        yield from cls.native_bank_rows(rows,profile)

    @classmethod
    def xp_csv_rows(cls,reader,profile,*,prefix=0):
        start, columns = profile
        next(islice(reader,start-1,start))
        yield from cls.xp_posted_rows(cls.csv_physical_rows(reader),reader.line_num+prefix,columns)

    @classmethod
    def xp_statement_rows(cls,sheet,profile):
        start, columns = profile
        sheet.reset_dimensions()
        def values():
            for number,cells in enumerate(sheet.iter_rows(min_row=start+1,max_col=columns[-1]+1),start+1):
                if number>cls.MAX_ROWS+start:
                    raise ValueError('Limite de 2.000 linhas por arquivo.')
                if any(cells[index].data_type in ('f','e') for index in columns):
                    raise ValueError(f'Linha {number}: fórmulas e células com erro não são aceitas.')
                yield tuple(cell.value for cell in cells)
        yield from cls.xp_posted_rows(values(),start,columns)

    @classmethod
    def transaction_header(cls, row):
        names = [str(value).strip().casefold() if value is not None else '' for value in row]
        while names and not names[-1]:
            names.pop()
        return bool(cls.simple_headers(names) or SpreadsheetImport.recognizes(names)
                    or cls.bank_split_headers(names) or cls.signed_headers(names))

    @classmethod
    def identify_generic_sheet(cls, sheets):
        """Only bypass sheets proven empty or containing a short text-only introduction."""
        from import_column_mapping import content_headers, header_has_financial_roles, key
        from bradesco_import import present
        candidates=[]
        unknown=[]
        for name,rows in sheets:
            sample=list(islice(rows,26))
            if len(sample)<26 and all(
                    len(values)<=1 and all(isinstance(value,str) and not any(c.isdigit() for c in value)
                                           for value in values)
                    for values in ([v for v in row if present(v)] for row in sample)):
                continue
            native=any(cls.transaction_header(row) or bank_report_import.match_header(row)
                       or bradesco_import.header(row) for row in sample[:24])
            if native:
                unknown.append(name)
            elif content_headers(sample) or any(header_has_financial_roles(key(v) for v in row) for row in sample[:24]):
                candidates.append(name)
            else:
                unknown.append(name)
        if len(candidates)==1 and not unknown:
            return candidates[0]
        names=', '.join((candidates+unknown)[:8])
        raise ValueError('Confira qual aba contém os movimentos e envie somente essa aba.'+
                         (' Abas para conferir: '+names+'.' if names else ''))

    @classmethod
    def xls_rows(cls, raw, *, table_only=False, table_metadata=None):
        try:
            from xls_import import checked_workbook, values
        except ImportError:
            raise ValueError('Leitor XLS indisponível. Use Excel .xlsx ou CSV.') from None
        workbook = checked_workbook(raw)
        try:
            if table_only and table_metadata is not None and 'analyze' in table_metadata:
                selected=(table_metadata or {}).get('sheet')
                if table_metadata is not None and table_metadata.get('analyze'):
                    from import_column_mapping import select_sheet
                    if workbook.nsheets>32:
                        raise ValueError('O arquivo excede 32 abas.')
                    selected=select_sheet([(name,None) for name in workbook.sheet_names()],selected)
                    table_metadata['sheet']=selected
                if workbook.nsheets!=1 and not selected:
                    raise ValueError('Envie uma única tabela para identificar suas colunas.')
                sheet=workbook.sheet_by_name(selected) if selected else workbook.sheet_by_index(0)
                for number in range(min(sheet.nrows,10001)):
                    yield tuple(values(sheet,number,workbook.datemode))
                return
            if table_only:
                name=workbook.sheet_names()[0]
                if workbook.nsheets!=1:
                    if not (table_metadata or {}).get('analyze_sheets'):
                        raise ValueError('Envie uma única tabela para identificar suas colunas.')
                    if workbook.nsheets>32:
                        raise ValueError('O Excel tem mais de 32 abas. Separe o extrato antes de importar.')
                    def samples():
                        for n in workbook.sheet_names():
                            tab=workbook.sheet_by_name(n)
                            yield n,(values(tab,i,workbook.datemode) for i in range(min(26,tab.nrows)))
                            workbook.unload_sheet(n)
                    name=cls.identify_generic_sheet(samples())
                if table_metadata is not None:
                    from xlrd import xldate_as_datetime
                    table_metadata['date_decoder']=lambda value, epoch=workbook.datemode: xldate_as_datetime(value,epoch)
                sheet=workbook.sheet_by_name(name)
                for number in range(min(sheet.nrows,10001)):
                    yield tuple(values(sheet,number,workbook.datemode))
                return

            available = [name for name in ('Lancamentos','Lançamentos') if name in workbook.sheet_names()]
            bank_tables = []
            native_tables = []
            transaction_sheets = []
            for index in range(workbook.nsheets):
                sheet = workbook.sheet_by_index(index)
                header_rows = [sheet.row_values(row)[:26] for row in range(min(24, sheet.nrows))]
                if sheet.nrows and cls.transaction_header(sheet.row_values(0)):
                    transaction_sheets.append(sheet.name)
                match = bradesco_import.scan(header_rows)
                if match:
                    bank_tables.append((index, *match))
                elif profile := bank_report_import.scan(header_rows):
                    native_tables.append((index,profile))
                workbook.unload_sheet(index)
            if bank_tables:
                if len(bank_tables) != 1 or workbook.nsheets != 1:
                    raise ValueError('Envie um extrato ou uma fatura por arquivo, em uma única planilha.')
                index, start, kind = bank_tables[0]
                sheet = workbook.sheet_by_index(index)
                first = max(1,start - 1)
                data = (values(sheet, row, workbook.datemode) for row in range(first - 1, sheet.nrows))
                yield from cls.bradesco_rows(data, first, kind)
                return
            if native_tables:
                itau_statement_with_summaries=(
                    len(native_tables)==1 and native_tables[0][1][1:3]==('Itaú','statement')
                    and workbook.sheet_names()[native_tables[0][0]]=='Lançamentos'
                    and set(workbook.sheet_names())=={'Lançamentos','Posição Consolidada','Limites'}
                    and all(title=='Lançamentos' for title in transaction_sheets))
                if len(native_tables)!=1 or (workbook.nsheets!=1 and not itau_statement_with_summaries):
                    raise ValueError('Envie um extrato ou uma fatura por arquivo.')
                from xlrd import xldate_as_datetime
                index,profile=native_tables[0]
                sheet=workbook.sheet_by_index(index)
                data=(values(sheet,row,workbook.datemode) for row in range(profile[0],sheet.nrows))
                yield from cls.native_bank_rows(data,profile,lambda value:xldate_as_datetime(value,workbook.datemode))
                return
            if len(transaction_sheets)>1:
                raise FinanceValidationError('O Excel contém mais de uma aba com lançamentos. Envie uma por arquivo.',code='204')
            if transaction_sheets:
                available=transaction_sheets
            profiles = []
            if not available:
                for index in range(workbook.nsheets):
                    candidate = workbook.sheet_by_index(index)
                    profile = cls.xp_header_from_values(
                        values(candidate,row,workbook.datemode)[:18] for row in range(min(24,candidate.nrows)))
                    if profile:
                        profiles.append((candidate.name,profile))
                    workbook.unload_sheet(index)
            if not available and len(profiles)==1:
                title,(start,columns) = profiles[0]
                sheet = workbook.sheet_by_name(title)
                if sheet.nrows > cls.MAX_ROWS+start:
                    raise ValueError('Limite de 2.000 linhas por arquivo.')
                data=(values(sheet,row,workbook.datemode) for row in range(start,sheet.nrows))
                yield from cls.xp_posted_rows(data,start,columns)
                return
            if len(available)!=1:
                raise ValueError('Use o modelo Excel do TeraKron ou uma única planilha de lançamentos compatível.')
            sheet = workbook.sheet_by_name(available[0])
            if sheet.nrows > cls.MAX_ROWS+1:
                raise ValueError('Limite de 2.000 linhas por arquivo.')
            if sheet.ncols > max(len(cls.ALL_COLUMNS),len(SpreadsheetImport.HEADERS)):
                raise ValueError('Excel com colunas além do modelo.')
            width = 0
            from xlrd import xldate_as_datetime
            for number in range(sheet.nrows):
                row = values(sheet,number,workbook.datemode)
                if number==0:
                    while row and row[-1] is None:
                        row.pop()
                    width = len(row)
                    headers=SpreadsheetImport.normalize_headers([str(v or '').strip().casefold() for v in row])
                else:
                    row=cls.spreadsheet_dates(row,headers,lambda value:xldate_as_datetime(value,workbook.datemode))
                if any(v is not None for v in row[width:]):
                    raise ValueError(f'Linha {number+1}: colunas fora do cabeçalho.')
                yield (row+[None]*width)[:width]
        except ValueError:
            raise
        except Exception:
            raise FinanceValidationError('Excel .xls contém uma planilha inválida. Confira o arquivo e tente novamente.',code='204') from None
        finally:
            workbook.release_resources()

    @classmethod
    def xlsx_rows(cls,raw,*,table_only=False,table_metadata=None):
        if raw.startswith(bytes.fromhex('D0CF11E0A1B11AE1')):
            encrypted_streams = ('EncryptionInfo','EncryptedPackage')
            if all((stream+'\0').encode('utf-16le') in raw for stream in encrypted_streams):
                raise FinanceValidationError('Este Excel está protegido por senha. Abra o arquivo no Excel e salve uma cópia .xlsx sem senha, ou exporte em CSV.', code='204')
            raise FinanceValidationError('O arquivo usa o formato antigo do Excel. Envie o original com a extensão .xls.', code='204')
        try:
            from defusedxml.ElementTree import fromstring
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                infos=archive.infolist()
                if len(infos)>1000 or len({i.filename for i in infos})!=len(infos) or sum(i.file_size for i in infos)>20*1024*1024:
                    raise ValueError('Excel excessivo: limite de 20 MB descompactados e 1.000 partes.')
                for info in infos:
                    name=info.filename.lower()
                    if info.flag_bits&1 or 'vbaproject' in name or '/externallinks/' in name or '/embeddings/' in name:
                        raise ValueError('Excel com senha, macro, vínculo externo ou objeto incorporado não é aceito.')
                    if name.endswith(('.xml','.rels')):
                        root=fromstring(archive.read(info),forbid_dtd=True)
                        if name.endswith('.rels') and any(e.attrib.get('TargetMode')=='External' for e in root):
                            raise ValueError('Excel com vínculos externos não é aceito.')
            from openpyxl import load_workbook
            workbook=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
            try:
                if table_only and table_metadata is not None and 'analyze' in table_metadata:
                    table_metadata['excel_epoch']=workbook.epoch
                    selected=(table_metadata or {}).get('sheet')
                    if table_metadata is not None and table_metadata.get('analyze'):
                        from import_column_mapping import select_sheet
                        if len(workbook.worksheets)>32:
                            raise ValueError('O arquivo excede 32 abas.')
                        selected=select_sheet([(tab.title,None) for tab in workbook.worksheets],selected)
                        table_metadata['sheet']=selected
                    if len(workbook.worksheets)!=1 and not selected:
                        raise ValueError('Envie uma única tabela para identificar suas colunas.')
                    sheet=workbook[selected] if selected else workbook.worksheets[0]
                    sheet.reset_dimensions()
                    yield from islice(cls.xlsx_table_values(sheet,1),10001)
                    return
                if table_only:
                    sheet=workbook.worksheets[0]
                    if len(workbook.worksheets)!=1:
                        if not (table_metadata or {}).get('analyze_sheets'):
                            raise ValueError('Envie uma única tabela para identificar suas colunas.')
                        if len(workbook.worksheets)>32:
                            raise ValueError('O Excel tem mais de 32 abas. Separe o extrato antes de importar.')
                        for tab in workbook.worksheets:
                            tab.reset_dimensions()
                        name=cls.identify_generic_sheet((tab.title,tab.values) for tab in workbook.worksheets)
                        sheet=workbook[name]
                    if table_metadata is not None:
                        from openpyxl.utils.datetime import from_excel
                        table_metadata['date_decoder']=lambda value, epoch=workbook.epoch: from_excel(value,epoch)
                    sheet.reset_dimensions()
                    profile=bank_report_import.scan(sheet.iter_rows(max_row=24,max_col=26,values_only=True))
                    itau_subtotal=profile if profile and profile[1:3]==('Itaú','invoice') else None
                    yield from islice(cls.xlsx_table_values(sheet,1,itau_subtotal=itau_subtotal),10001)
                    return
                if {'Conta Corrente','Valores em Trânsito'} <= set(workbook.sheetnames):
                    btg_rows = cls.btg_workbook_rows(workbook)
                    yield (cls.NATIVE_BANK_TABLE,)
                    yield from btg_rows
                    return
                available=[name for name in ('Lancamentos','Lançamentos') if name in workbook.sheetnames]
                bank_tables = [(sheet, *match) for sheet in workbook.worksheets
                               if (match := bradesco_import.scan(
                                   sheet.iter_rows(max_row=24,max_col=18,values_only=True)))]
                if bank_tables:
                    if len(bank_tables) != 1 or len(workbook.worksheets) != 1:
                        raise ValueError('Envie um extrato ou uma fatura por arquivo, em uma única planilha.')
                    sheet, start, kind = bank_tables[0]
                    sheet.reset_dimensions()
                    first = max(1,start - 1)
                    yield from cls.bradesco_rows(cls.xlsx_table_values(sheet, first), first, kind)
                    return
                native_tables = [(sheet,profile) for sheet in workbook.worksheets
                                 if (profile := bank_report_import.scan(
                                     sheet.iter_rows(max_row=24,max_col=26,values_only=True)))]
                if native_tables:
                    if len(native_tables)!=1 or len(workbook.worksheets)!=1:
                        if any(profile[1]=='Extrato consolidado' for _,profile in native_tables):
                            raise FinanceValidationError(
                                'O Excel contém várias abas. Envie uma cópia só com a tabela de lançamentos em reais (BRL), em Conta corrente.',
                                code='204')
                        raise ValueError('Envie um extrato ou uma fatura por arquivo.')
                    from openpyxl.utils.datetime import from_excel
                    sheet,profile=native_tables[0]
                    sheet.reset_dimensions()
                    data=cls.xlsx_table_values(
                        sheet,profile[0]+1,invoice_total=profile[3] if profile[1]=='Fatura com categoria' else None,
                        itau_subtotal=profile if profile[1:3]==('Itaú','invoice') else None)
                    yield from cls.native_bank_rows(data,profile,lambda value:from_excel(value,workbook.epoch))
                    return
                transaction_sheets=[
                    candidate.title for candidate in workbook.worksheets
                    if cls.transaction_header(next(candidate.iter_rows(max_row=1,values_only=True),()))
                ]
                if len(transaction_sheets)>1:
                    raise FinanceValidationError('O Excel contém mais de uma aba com lançamentos. Envie uma por arquivo.',code='204')
                if transaction_sheets:
                    available=transaction_sheets
                if not available:
                    xp_profiles = [(sheet,profile) for sheet in workbook.worksheets
                                   if (profile := cls.xp_statement_header(sheet))]
                    if len(xp_profiles)==1:
                        yield from cls.xp_statement_rows(*xp_profiles[0])
                        return
                if len(available)!=1:raise ValueError('Use o modelo Excel do TeraKron fornecido ou uma única planilha Lancamentos/Lançamentos compatível.')
                from openpyxl.utils.datetime import from_excel
                sheet=workbook[available[0]];sheet.reset_dimensions()
                for number,cells in enumerate(sheet.iter_rows(),1):
                    if number>cls.MAX_ROWS+1:raise ValueError('Limite de 2.000 linhas por arquivo.')
                    if len(cells)>max(len(cls.ALL_COLUMNS),len(SpreadsheetImport.HEADERS)):raise ValueError('Excel com colunas além do modelo.')
                    if any(c.data_type in ('f','e') for c in cells):raise ValueError(f'Linha {number}: fórmulas e células com erro não são aceitas.')
                    values=[c.value.date() if isinstance(c.value, datetime) else c.value for c in cells]
                    # Optional empty tail cells do not determine the width of an XLSX row.
                    if number==1:
                        while values and values[-1] is None:values.pop()
                        width=len(values)
                        headers=SpreadsheetImport.normalize_headers([str(v or '').strip().casefold() for v in values])
                    else:
                        values=cls.spreadsheet_dates(values,headers,lambda value:from_excel(value,workbook.epoch))
                    if len(values)>width and any(v is not None for v in values[width:]):raise ValueError(f'Linha {number}: colunas fora do cabeçalho.')
                    yield (values+[None]*width)[:width]
            finally:workbook.close()
        except ValueError:raise
        except ImportError:raise ValueError('Leitor XLSX indisponível. Use CSV ou restaure as dependências locais do projeto.') from None
        except Exception:raise ValueError('Excel inválido ou conteúdo XML não permitido.') from None

    @classmethod
    def btg_workbook_rows(cls, workbook):
        offset = 0
        for name, expected, planned in (
            ('Conta Corrente', ('data','descricao','movimentacaor$','saldocontainvestimentosr$'), False),
            ('Valores em Trânsito', ('dataliquidacao','descricao','valorr$'), True),
        ):
            sheet = workbook[name]
            last = sheet.max_row
            for number, row in enumerate(sheet.iter_rows(max_row=24,max_col=8,values_only=True),1):
                columns = tuple(i for i,value in enumerate(row) if bradesco_import.present(value))
                if tuple(bradesco_import.label(row[i]) for i in columns)==expected:
                    break
            else:
                raise ValueError(f'Tabela de movimentos do BTG não encontrada na aba {name}.')
            sheet.reset_dimensions()
            line = number
            balances=[]
            realized=[]
            running_balances={}
            for line,row in enumerate(cls.xlsx_table_values(sheet,number+1), number+1):
                if line>10000:
                    raise ValueError('A aba do BTG excede o limite físico de linhas.')
                day, description, amount = (row[i] if i<len(row) else None for i in columns[:3])
                label=bradesco_import.label(description)
                ending=row[columns[3]] if not planned and columns[3]<len(row) else None
                if not planned and label in ('saldoanterior','saldofinal'):
                    if bank_report_import.present(amount):
                        try:
                            summary_amount=bank_report_import.declared_cents(amount)
                            if summary_amount and summary_amount!=bank_report_import.declared_cents(ending):
                                ending=None
                        except ValueError:
                            ending=None
                    balances.append((offset+line,label,ending,''))
                if not day or label in bank_report_import.TOTALS:
                    continue
                record = cls.signed_row(dict(data=day,descricao=description,valor=amount),'statement')
                if planned:
                    record.update(estado='previsto',registro='planejado',data_prevista=day)
                else:
                    realized.append((offset+line,record))
                    running_balances[offset+line]=ending
                record['_identified_bank'] = 'BTG Pactual'
                record['_sheet_notices'].append(f'BTG Pactual · {name}.')
                yield offset+line,record
            if balances and realized:
                checked=realized
                if not any(label=='saldofinal' for _,label,_,_ in balances):
                    last_balance_line=next((row_line for row_line in reversed(running_balances)
                                            if bank_report_import.present(running_balances[row_line])),None)
                    if last_balance_line is not None:
                        balances.append((last_balance_line+1,'saldofinal',running_balances[last_balance_line],''))
                        checked=[item for item in realized if item[0]<=last_balance_line]
                notice=bank_report_import.check_statement_balance(balances,checked,running_balances=running_balances)
                if len(checked)<len(realized):
                    notice+=f' Conferência limitada ao último saldo informado, na linha {checked[-1][0]}.'
                realized[0][1]['_sheet_notices'].append(notice)
            offset += max(last or 0,line)

    @classmethod
    def xlsx_table_values(cls, sheet, start, *, invoice_total=None, itau_subtotal=None):
        for number, cells in enumerate(sheet.iter_rows(min_row=start), start):
            if len(cells) > max(len(cls.ALL_COLUMNS),len(SpreadsheetImport.HEADERS)):
                raise ValueError('Excel com colunas além do modelo.')
            if invoice_total is not None:
                day, description, amount, _, installment, *_ = invoice_total
                value = lambda index: cells[index].value if index < len(cells) else None
                if (not bradesco_import.present(value(day)) and not bradesco_import.present(value(description))
                        and bradesco_import.label(value(installment))=='total'
                        and all(not bradesco_import.present(cell.value) for index,cell in enumerate(cells)
                                if index not in (amount,installment))):
                    yield tuple(None for cell in cells)
                    continue
            if itau_subtotal is not None:
                _, _, amount, _, installment, *_ = itau_subtotal[3]
                if (len(cells)>max(amount,installment)
                        and bradesco_import.label(cells[installment].value) in ('subtotal','sub-total')
                        and all(not bradesco_import.present(cell.value) for index,cell in enumerate(cells)
                                if index not in (amount,installment))):
                    cell=cells[amount]
                    if cell.data_type=='f':
                        column=cell.column_letter
                        subtotal=re.fullmatch(
                            rf'=SUBTOTAL\(9,\$?{column}\$?(\d+):\$?{column}\$?(\d+)\)',
                            cell.value.upper().replace(' ',''))
                        if subtotal and itau_subtotal[0]<int(subtotal[1])<=int(subtotal[2])<number:
                            yield (None,)*len(cells)
                            continue
            if any(cell.data_type in ('f','e') for cell in cells):
                raise ValueError(f'Linha {number}: fórmulas e células com erro não são aceitas.')
            yield tuple(cell.value.date() if isinstance(cell.value, datetime) else cell.value
                        for cell in cells)


class Imports:
    rule_actor = None
    TTL=15*60
    def __init__(self,accounts):self.accounts=accounts;self.pending={}

    @staticmethod
    def session_hash(session):return hashlib.sha256(session.encode()).hexdigest()

    @staticmethod
    def bank_contact_history(db, account_id, contact_id, kind):
        sign = -1 if kind=='expense' else 1
        return db.execute('''WITH history AS (
                SELECT m.description,m.category_id,m.day,m.id FROM movements m
                WHERE m.account_id=? AND m.contact_id=? AND m.deleted=0 AND m.transfer_id IS NULL AND m.cents*?>0
                  AND NOT EXISTS(SELECT 1 FROM reversals r
                                 WHERE r.movement_id=m.id OR r.original_movement_id=m.id)
            )
            SELECT (SELECT description FROM history ORDER BY day DESC,id DESC LIMIT 1),
                   (SELECT c.id FROM history h JOIN categories c ON c.id=h.category_id
                    LEFT JOIN categories parent ON parent.id=c.parent_id
                    WHERE c.kind=? AND c.archived=0 AND (c.parent_id IS NULL OR parent.archived=0)
                    ORDER BY h.day DESC,h.id DESC LIMIT 1)''',(account_id,contact_id,sign,kind)).fetchone()

    @staticmethod
    def text(value,label,limit=160):
        if value is None:return ''
        if isinstance(value,bool) or not isinstance(value,(str,int,float)):raise ValueError(label+': use texto simples.')
        result=str(value).strip()
        if len(result)>limit or any(ord(c)<32 for c in result):raise ValueError(label+': texto inválido ou muito longo.')
        return result

    @staticmethod
    def name_key(value):
        return normalize('NFC',str(value or '').strip()).casefold()

    @classmethod
    def card_contact_prefix(cls,value):
        text=cls.name_key(value)
        part=ImportFiles.described_installment_reference(text)
        words=re.findall(r'[^\W_]+',part[0] if part else text)
        return tuple(words[:2]) if len(words)>=2 else None

    @classmethod
    def match(cls,rows,name,label,predicate=lambda r:True):
        key=cls.name_key(name)
        matches=[r for r in rows if cls.name_key(r['name'])==key and predicate(r)]
        if len(matches)!=1:raise ValueError(label+': cadastro ausente, incompatível ou ambíguo ('+name+'). Corrija o arquivo ou o cadastro e gere nova prévia.')
        return matches[0]

    @classmethod
    def match_card_member(cls,rows,name,card_id,*,suggest_abbreviated=False,last_four=None):
        from movement_search import MovementSearch

        def key(value):
            return cls.name_key(' '.join(value.split()))

        def candidates(value,pool):
            exact=[row for row in pool if key(row['name'])==value]
            if exact:
                return exact
            folded=MovementSearch.text(value)
            return [row for row in pool if MovementSearch.text(key(row['name']))==folded]

        requested=key(name)
        on_card=[row for row in rows if row['card_id']==card_id]
        matches=[]
        if last_four and not requested.endswith(f' - {last_four}'):
            qualified = f'{name} - {last_four}'
            matches=candidates(key(qualified),on_card)
            if matches:
                name,requested=qualified,key(qualified)
        if not matches:
            matches=candidates(requested,on_card)
        active=[row for row in matches if row['active']]
        if len(matches)==1 and active:
            return active[0]
        if len(matches)>1:
            message=f'Portador “{name}” ambíguo neste cartão. Confira o cadastro e selecione o nome correto na revisão.'
        elif matches:
            message=f'Portador “{name}” inativo neste cartão. Reative o cadastro ou escolha um portador ativo.'
        elif candidates(requested,[row for row in rows if row['card_id']!=card_id and row['active']]):
            message=f'Portador “{name}” cadastrado em outro cartão. Cadastre-o neste cartão ou escolha um portador do cartão de destino.'
        else:
            possible=[]
            if suggest_abbreviated:
                text=MovementSearch.text(requested)
                for row in on_card:
                    known=MovementSearch.text(key(row['name']))
                    if known==text or known.startswith(text+' ') or text.startswith(known+' '):
                        possible.append(row)
            if len(possible)==1 and possible[0]['active']:
                suggested=possible[0]['name']
                message=f'Portador “{name}” não encontrado neste cartão. Se for “{suggested}”, selecione esse nome na revisão.'
            else:
                message=f'Portador “{name}” não encontrado neste cartão. Selecione um portador do cartão de destino ou cadastre o nome.'
        raise FinanceValidationError(message,field='member_id',code='204')

    def normalize(self,raw,catalog,default_account_id=None,notices=None):
        if raw.get('_entry_destination'):
            if raw.get('_entry_ambiguous'):
                raise FinanceValidationError('A linha contém Conta e Cartão. Escolha um destino na revisão ou corrija o arquivo.', field='account_id')
            destination=self.name_key(raw.get('conta'))
            found=next((a for a in catalog['accounts'] if self.name_key(a['name'])==destination),None) if destination else None
            if raw['_entry_destination']=='default':
                if not destination:
                    found=next((a for a in catalog['accounts'] if a['id']==default_account_id and a['active']),None)
                if not found:
                    raise FinanceValidationError('Informe a conta ou o cartão na linha ou selecione um destino padrão.',field='account_id')
                card=bool(found.get('card_id'))
                raw=dict(raw,_entry_destination='card' if card else 'bank')
            else:
                if not destination:
                    raise FinanceValidationError('Preencha o destino do lançamento em Conta ou Cartão.',field='account_id')
                card=raw['_entry_destination']=='card'
            if found and bool(found.get('card_id'))!=card:
                raise FinanceValidationError('O cadastro escolhido não corresponde à coluna Conta ou Cartão.')
            if not card and str(raw.get('cartao') or '').strip():
                raise FinanceValidationError('Titular exige um destino na coluna Cartão.')
            if not str(raw.get('descricao') or '').strip():
                raise FinanceValidationError('Preencha a descrição do lançamento.')
            if str(raw.get('tipo') or '').strip().casefold() not in ('despesa','receita','transferência','transferencia'):
                raise FinanceValidationError('Informe Despesa ou Receita em Tipo. Para transferências, informe também a conta de destino.')
        card_series = raw.get('repeticao_cartao')
        if card_series not in (None, '', 'fixed', 'finite'):
            raise FinanceValidationError('Escolha uma forma válida de recorrência para a compra.')
        if raw.get('_invoice_non_purchase') and not raw.get('_invoice_refund'):
            raise FinanceValidationError('Esta linha é um crédito ou pagamento de fatura. Registre pelo fluxo próprio do cartão.', code='204')
        notices=notices if notices is not None else []
        def optional(key,label,limit=160):
            try:return self.text(raw.get(key),label,limit)
            except ValueError:
                notices.append(label+': conteúdo ignorado; campo opcional.')
                return ''
        def choice(rows,name,label,predicate=lambda r:True):
            if not name:return None
            try:return self.match(rows,name,label,predicate)
            except ValueError:
                exact=self.name_key(name)
                if not any(self.name_key(row['name'])==exact for row in rows):
                    def spaced(value):
                        return self.name_key(' '.join(value.split()))

                    spacing_key=spaced(name)
                    compatible=[row for row in rows if predicate(row) and spaced(row['name'])==spacing_key]
                    if len(compatible)==1:
                        return compatible[0]
                notices.append(label+': sem vínculo; cadastro ausente, incompatível ou ambíguo.')
                return None
        if not (raw.get('_sheet_model') or raw.get('_spreadsheet_export')):
            raw=dict(raw)
            state=str(raw.get('estado') or '').strip().casefold()
            if state=='realizado':raw.update(estado='confirmado',registro='realizado')
            elif state in ('previsto','a_definir','a definir','0','1'):
                raw.setdefault('registro','planejado')
            elif state not in ('confirmado','conciliado','2','3'):
                raw.update(estado='previsto',registro='planejado')
                notices.append('Status ausente ou não reconhecido: usado Previsto.')
        registry=self.text(raw.get('registro'),'Registro',30).casefold()
        if registry not in ('','realizado','planejado'):raise ValueError('Registro: use realizado ou planejado.')
        planned=registry=='planejado';plan=planning_metadata(raw) if planned else None
        kind=self.text(raw.get('tipo'),'Tipo',30).casefold()
        kinds={'receita':'income','crédito':'income','credito':'income','cred':'income',
               'despesa':'expense','débito':'expense','debito':'expense','deb':'expense',
               'transferencia':'transfer','transferência':'transfer','transf':'transfer','transfer':'transfer'}
        if kind not in kinds:raise ValueError('Tipo: use receita/crédito, despesa/débito ou transferência/transf.')
        kind=kinds[kind]
        if planned:day=date.fromisoformat(plan['expected_day']) if plan['expected_day'] else None
        else:
            day=date.fromisoformat(parse_import_day(raw.get('data'),'a data do lançamento',required=True,field='day'))
        if day is None and (plan is None or plan['state'] != 0):
            raise FinanceValidationError('Informe a data do lançamento.', field='day')
        if not planned and day>today_in_sao_paulo():raise FinanceValidationError(FUTURE_REALIZED, field='day')
        value=self.text(raw.get('valor'),'Valor',30)
        amount=SpreadsheetImport.amount(value)
        if kind=='expense':
            amount=abs(amount)
        cents=int(amount*100)
        if cents<=0:raise FinanceValidationError(POSITIVE_AMOUNT, field='amount')
        original_description=raw.get('descricao')
        if isinstance(original_description,str) and any(separator in original_description for separator in ('\r','\n','\t')):
            raw=dict(raw,descricao=' '.join(original_description.split()))
        description=optional('descricao','Descrição')
        if not description:
            description={'income':'Crédito importado','expense':'Débito importado','transfer':'Transferência importada'}[kind]
            notices.append('Descrição não informada: usada “'+description+'”.')

        def contact_fields():
            explicit = optional('pessoa','Contato',160)
            contacts = catalog['contacts']
            if not raw.get('_contact_from_description'):
                contact = choice(contacts,explicit,'Contato',lambda row:not row['archived'])
                return {'contact_id':contact['id']} if contact else {}
            suggested = explicit or (description if self.name_key(original_description) else '')
            if not suggested:
                return {}
            if len(suggested) > 120:
                notices.append('A descrição é longa demais para contato. Escolha um nome de até 120 caracteres.')
                return {}
            matches = [row for row in contacts if self.name_key(row['name']) == self.name_key(suggested)]
            if len(matches) == 1 and not matches[0]['archived']:
                return {'contact_id':matches[0]['id']}
            if matches:
                notices.append('Contato arquivado ou ambíguo. Escolha um contato ativo na revisão.')
                return {}
            notices.append('Novo contato sugerido. O cadastro será criado junto com a confirmação do lançamento.')
            return {'new_contact_name':suggested}

        name=self.text(raw.get('conta'),'Conta',80)
        card_name=optional('cartao','Cartão',80)
        holder_in_column = (raw.get('_sheet_model') or raw.get('_spreadsheet_export')
                            or raw.get('_bradesco_invoice') or raw.get('_native_card_holder'))
        member_name=card_name if holder_in_column else ''
        if holder_in_column:card_name=''
        if 'portador' in raw:member_name=optional('portador','Portador',80)
        cards = catalog.get('cards', [])
        credit_card_payment = PaymentMethods.is_credit_card(raw.get('meio'))
        if card_name:
            if kind!='expense':raise ValueError('Cartão: a compra precisa ser uma despesa; pagamentos de fatura seguem o fluxo próprio de Cartões.')
            named_cards = [row for row in cards if self.name_key(row['name']) == self.name_key(card_name)]
            if not any(row['active'] for row in named_cards):
                raise card_destination_error(registered=bool(named_cards), active=False, field='account_id')
            card=self.match(named_cards,card_name,'Cartão',lambda r:r['active'])
            account=next((r for r in catalog['accounts'] if r['id']==card['account_id']),None)
            if not account:raise ValueError('Conta interna do cartão indisponível.')
        elif name:
            if credit_card_payment:
                named_cards = [row for row in cards if self.name_key(row['name']) == self.name_key(name)]
                if named_cards and not any(row['active'] for row in named_cards):
                    raise card_destination_error(registered=True, active=False, field='account_id')
                if not named_cards and not any(self.name_key(row['name']) == self.name_key(name) for row in catalog['accounts']):
                    raise card_destination_error(registered=False, active=False, field='account_id')
            account=self.match(catalog['accounts'],name,'Conta',lambda r:r['active'])
        else:
            account=next((r for r in catalog['accounts'] if r['id']==default_account_id and r['active']),None)
            if not account and raw.get('_signed_profile')=='invoice':
                raise FinanceValidationError('Selecione o cartão correspondente a esta fatura.',field='account_id',code='205')
            if not account and credit_card_payment:
                raise card_destination_error(registered=bool(cards), active=any(row['active'] for row in cards), field='account_id')
            if not account:
                raise FinanceValidationError('Informe a conta no arquivo ou selecione a conta para linhas sem conta.',
                                             field='account_id')
            notices.append('Conta não informada na linha: usada a conta selecionada “'+account['name']+'”.')
        card=card if card_name else next((r for r in cards if r['id']==account.get('card_id')),None)
        if card and raw.get('_entry_invoice_due_invalid'):
            raise FinanceValidationError('Mês ou vencimento da fatura inválido ou divergente. Corrija a competência nesta linha.',field='invoice_month')
        amount_mode=raw.get('modo_valor') or 'total'
        forecast_choice=raw.get('gerar_previstas') or ''
        if forecast_choice not in ('','sim'):
            raise FinanceValidationError('Confira a escolha de criar parcelas futuras.',field='installments')
        if (amount_mode != 'total' or forecast_choice) and (
                not card or kind != 'expense' or raw.get('_sheet_positive_expense')):
            raise FinanceValidationError('Valor por parcela se aplica somente a compras parceladas do cartão.',
                                         field='amount_mode')
        if raw.get('_signed_profile')=='invoice' and not card:
            raise FinanceValidationError('Selecione o cartão correspondente a esta fatura.',field='account_id',code='205')
        if raw.get('_signed_profile')=='invoice' and not raw.get('mes_fatura'):
            notices.append('Mês da fatura não informado. A prévia usa a data da compra e o calendário do cartão.')
        if card and (raw.get('_bank_split') or raw.get('_signed_profile') in ('statement','xp_statement')):
            raise FinanceValidationError('Selecione uma conta bancária para este extrato. Para importar uma fatura, use o arquivo emitido pelo cartão.',field='account_id',code='204')
        if credit_card_payment and not card:
            raise card_destination_error(registered=bool(cards), active=any(row['active'] for row in cards), field='account_id')
        if not card and (not account['initial_day'] or day and day.isoformat()<account['initial_day']):
            label = 'da compra' if card else 'prevista' if planned else 'da transferência' if kind == 'transfer' else 'do lançamento'
            raise initial_date_error(account['name'], day, account['initial_day'], label)
        if account.get('card_id') and card is None:raise ValueError('Cartão não encontrado; selecione o cartão no campo Cartão.')
        if member_name and not card:notices.append('Cartão: sem vínculo; esta Conta não é um cartão. O campo opcional será ignorado.')
        if not card and day and kind=='expense' and bradesco_import.is_payment(description):
            from card_payment_imports import CardPaymentImports
            with self.accounts.connect() as db:
                if CardPaymentImports.known_bank_debit(db,account['id'],day.isoformat(),cents,description):
                    raise FinanceValidationError('Este débito já está representado no pagamento de um cartão. Confira o extrato da conta.',code='204')
        if card:
            if raw.get('_invoice_refund'):
                if planned or card_series or raw.get('parcelas') not in (None,'',1,'1'):
                    raise FinanceValidationError('Estorno de fatura deve ser realizado e sem repetição ou parcelas.')
                from card_calendar import anchored_month, BillingRules
                month=self.invoice_month(raw.get('mes_fatura'))
                due=(anchored_month(date.fromisoformat(month+'-01'),0,card['due_day']) if month else
                     BillingRules(card['closing_day'],card['due_day'],card['closing_policy']).cycle_for(day).due)
                raw=dict(raw,_sheet_positive_expense=True,_sheet_refund_due=due.isoformat())
                notices.append('Estorno identificado: reduz a fatura de '+due.strftime('%d/%m/%Y')+'.')
            if raw.get('_sheet_positive_expense') and kind=='expense':
                if planned:
                    raise ValueError('Crédito de estorno identificado. Confirme a realização antes de importar.')
                raw_due=raw.get('_sheet_refund_due')
                try:
                    due=date.fromisoformat(parse_import_day(raw_due,'o vencimento da fatura',required=True))
                except ValueError:
                    raise ValueError('Crédito de estorno identificado. Informe Venc. Fatura no arquivo.') from None
                month=self.invoice_month(raw.get('mes_fatura'))
                if month and month!=due.isoformat()[:7]:
                    raise ValueError('Crédito de estorno pertence a outra fatura. Confira o vencimento no arquivo.')
                notices.append('Crédito de estorno identificado pelo ID externo. Fatura de '+due.strftime('%d/%m/%Y')+'.')
                if card_series:raise FinanceValidationError('Estornos de fatura não criam recorrências.')
                op=dict(kind='invoice_refund',card_id=card['id'],account_id=account['id'],day=day.isoformat(),
                        amount=f'{cents//100}.{cents%100:02d}',description=description,invoice_due=due.isoformat())
                category=optional('categoria','Categoria',80)
                child=optional('subcategoria','Subcategoria',80)
                parent=choice(catalog['categories'],category,'Categoria',lambda r:supports(r,'expense') and r['parent_id'] is None and not r['unavailable'])
                if parent:
                    cid=parent['id']
                    if child:
                        found=choice(catalog['categories'],child,'Subcategoria',lambda r:supports(r,'expense') and r['parent_id']==parent['id'] and not r['unavailable'])
                        if found:cid=found['id']
                    op['category_id']=cid
                elif child:notices.append('Subcategoria ignorada: sem categoria principal válida.')
                from card_invoice_refunds import CardInvoiceRefunds
                op['card_signature']=CardInvoiceRefunds(self.accounts).preview(op)['signature']
                return op,optional('id_externo','ID externo',120),cents
            if raw.get('_sheet_model') and kind=='income':raise ValueError('Valor positivo no cartão representa entrada/crédito. Se estas linhas forem compras, confira e use a inversão de sinal ou corrija a natureza explicitamente.')
            member_id=None
            last_four=raw.get('_bradesco_card_last_four') or raw.get('_native_card_last_four')
            if raw.get('_native_card_final_from_detail') and 'portador' not in raw and not raw.get('_native_card_member_override'):
                endings=[row for row in catalog.get('card_members',[]) if row['card_id']==card['id'] and row['active']
                         and re.search(r'(?<!\d)'+re.escape(last_four)+r'\s*$',row['name'])]
                if len(endings)!=1:
                    raise FinanceValidationError(f'Escolha o portador do cartão final {last_four}.',field='member_id',code='204')
                member_name=endings[0]['name']
            if not member_name and (raw.get('_bradesco_holder_ambiguous') or raw.get('_native_card_holder_ambiguous')):
                raise FinanceValidationError(
                    'Escolha o portador do cartão final '+last_four+'.',
                    field='member_id',code='204',
                )
            if not member_name and raw.get('_entry_destination')=='card':
                notices.append('Titular em branco: será usado o titular principal do cartão.')
            elif (raw.get('_sheet_model') or raw.get('_spreadsheet_export')) and not member_name:
                raise ValueError('Cartão: informe o portador/cartão virtual cadastrado para esta compra.')
            if member_name:
                member=self.match_card_member(
                    catalog.get('card_members',[]),member_name,card['id'],
                    suggest_abbreviated=bool(raw.get('_bradesco_invoice')),
                    last_four=None if ('portador' in raw or raw.get('_bradesco_member_override')
                                       or raw.get('_native_card_member_override')) else last_four,
                )
                member_id=member['id']
            if kind!='expense':raise ValueError('Cartão: informe uma despesa de compra; pagamentos seguem o fluxo próprio de Cartões.')
            if day is None:raise ValueError('Cartão: informe a data da compra ou previsão para calcular o mês da fatura.')
            if name and card_name and self.name_key(name)!=self.name_key(card['name']):
                notices.append('Conta ignorada: a compra foi vinculada ao cartão informado.')
            if raw.get('conta_destino') not in (None,''):notices.append('Conta de destino ignorada: compra de cartão não é transferência.')
            category=optional('categoria','Categoria',80);child=optional('subcategoria','Subcategoria',80)
            parent=choice(catalog['categories'],category,'Categoria',lambda r:supports(r,'expense') and r['parent_id'] is None and not r['unavailable'])
            cid=parent['id'] if parent else None
            if parent and child:
                found=choice(catalog['categories'],child,'Subcategoria',lambda r:supports(r,'expense') and r['parent_id']==parent['id'] and not r['unavailable'])
                if found:cid=found['id']
            elif child:notices.append('Subcategoria ignorada: sem categoria principal válida.')
            def installment_number(value):
                if type(value) is float and value.is_integer() and 0 <= value <= 9999:
                    return int(value)
                number = '' if value is None else str(value).strip()
                # A CSV can preserve an Excel number as text with a zero decimal part.
                whole = re.fullmatch(r'([0-9]{1,4})(?:[,.]0{1,2})?', number)
                return int(whole[1]) if whole else (0 if number else 1)

            installments = installment_number(raw.get('parcelas'))
            first_installment = installment_number(raw.get('parcela_inicial'))
            if card_series and (installments!=1 or first_installment!=1 or forecast_choice):
                raise FinanceValidationError('Uma recorrência não pode ser criada com parcelas da mesma compra.')
            reference=None if card_series else ImportFiles.imported_installment_reference(raw,description)
            standalone_part=reference if installments==first_installment==1 else None
            from card_terms import CardTerms
            cents = CardTerms.original_amount(cents, installments, amount_mode)
            invoice_month = '' if card_series else self.invoice_month(raw.get('mes_fatura'))
            if standalone_part:
                notices.append(f'Parcela {reference[1]}/{reference[2]} identificada. Será importada somente nesta fatura.')
            elif raw.get('parcelas') in (None,'') and installments==1:
                notices.append('Parcelas não informadas: usada compra única (1 parcela).')
            method=None if credit_card_payment else choice(catalog['methods'],optional('meio','Meio',80),'Meio',lambda m:not m['archived'] and 'expense' in m['kinds'])
            contact=contact_fields()
            link_ids={'contact_id':contact['contact_id']} if 'contact_id' in contact else {}
            if method:link_ids['payment_method_id']=method['id']
            from card_purchases import CardPurchases
            service=CardPurchases(self.accounts)
            purchase_args=dict(card_id=card['id'],description=description,
                purchased=day.isoformat() if day else None,amount=f'{cents//100}.{cents%100:02d}',
                installments=installments,first_installment=first_installment,invoice_month=invoice_month,realize=not planned,category_id=cid,**link_ids,**({'member_id':member_id} if member_id is not None else {}))
            purchase=service.preview(purchase_args,card_snapshot=catalog.get('card_snapshot'))
            allocations=purchase['allocations']
            expanding=bool(reference and reference[1:]==(first_installment,installments) and len(allocations)>1)
            if forecast_choice and not expanding:
                raise FinanceValidationError('Confira as parcelas identificadas no arquivo ou desmarque Criar parcelas futuras.',
                                             field='installments')
            shown=allocations if len(allocations)<=12 else allocations[:10]+allocations[-2:]
            schedule=', '.join(f"{reference[1] if standalone_part else row['display_number']}: {row['due']} · {row['cents']//100},{row['cents']%100:02d}" for row in shown)
            hidden_count=len(allocations)-len(shown)
            suffix=f"; mais {hidden_count} vencimento(s) serão detalhados após importar" if hidden_count else ''
            notices.append('Prévia de parcelas por fatura (sem duplicar a despesa): '+schedule+suffix+'.')
            if forecast_choice:
                first=allocations[0]
                invoice_month=first['due'][:7]
                cents=first['cents']
                installments=first_installment=1
                single=dict(purchase_args,amount=f'{cents//100}.{cents%100:02d}',
                            installments=1,first_installment=1,invoice_month=invoice_month)
                purchase=service.preview(single,card_snapshot=catalog.get('card_snapshot'))
                notices.append(f'Serão criadas {len(allocations)-1} parcelas futuras previstas e independentes.')
            if not planned and purchase['exceeds_limit']:
                overage=max(0,-purchase['limit_cents']-purchase['projected_balance_cents'])
                notices.append(f"Compra realizada ultrapassa o limite em R$ {overage//100},{overage%100:02d}; marque o aceite do lote para importar.")
            op=dict(kind='expense',day=day.isoformat() if day else None,description=description,
                    amount=f'{cents//100}.{cents%100:02d}',account_id=account['id'],card_id=card['id'],
                    installments=installments,first_installment=first_installment,invoice_month=invoice_month,category_id=cid,member_id=member_id,card_signature=purchase['signature'],
                    first_invoice_due=purchase['allocations'][0]['due'],card_exceeds_limit=bool(purchase['exceeds_limit']),card_limit_cents=purchase['limit_cents'],
                    card_available_cents=purchase['limit_cents']+purchase['card_balance_cents'],
                    card_committed_cents=purchase['card_balance_cents']-purchase['projected_balance_cents'],**link_ids)
            op.update(contact)
            if card_series:
                frequency=raw.get('frequencia_cartao')
                interval=installment_number(raw.get('intervalo_cartao'))
                count=installment_number(raw.get('ocorrencias_cartao')) if card_series=='finite' else None
                series_fields=dict(frequency=frequency,interval=interval,count=count)
                series_service=self.card_series_service(series_fields)
                series_quote=series_service.preview(dict(purchase_args,**series_fields))
                op['card_series']=series_fields
                op['card_series_signature']=series_quote['signature']
                op['first_invoice_due']=series_quote['rows'][0]['due']
                notices.append('Recorrência sem término. As próximas ocorrências ficam previstas.' if count is None else
                               f'Recorrência de {count} ocorrência(s). As próximas ficam previstas.')
            if amount_mode=='installment' or expanding:
                op['reviewed_installment_cents']=allocations[0]['cents']
            if expanding:
                op['future_invoice_slots']=[[slot['due'],slot['cents']] for slot in allocations[1:]]
            if reference and installments==first_installment==1:
                op['imported_part']=list(reference[1:])
            external=optional('id_externo','ID externo',120)
            state=plan if planned else metadata(raw,day.isoformat())
            if state:
                if card_series and state['state']==3:
                    raise FinanceValidationError('Importe a recorrência como prevista ou realizada e confira a ocorrência na fatura.')
                op['lifecycle']=state
            if planned:op['planned']=True
            return op,external,cents
        if card_series:raise FinanceValidationError('Selecione um cartão de crédito para criar esta recorrência.')
        if account.get('card_id'):raise ValueError('Cartão indisponível para esta natureza de lançamento.')
        op=dict(kind=kind,day=day.isoformat() if day else None,description=description,amount=f'{cents//100}.{cents%100:02d}',payment_method_id=None)
        method=choice(catalog['methods'],optional('meio','Meio',80),'Meio',
                      lambda r:kind in r['kinds'] and not r['archived'])
        if method:op['payment_method_id']=method['id']
        if kind=='transfer':
            if any(raw.get(key) not in (None,'') for key in ('categoria','subcategoria','pessoa')):
                notices.append('Transferência: categoria, subcategoria e pessoa ignoradas; não se aplicam.')
            destination=self.text(raw.get('conta_destino'),'Conta de destino',80)
            if not destination:raise FinanceValidationError(MISSING_DESTINATION, field='destination_id')
            target=self.match(catalog['accounts'],destination,'Conta de destino',lambda r:r['active'])
            if target.get('card_id'):raise ValueError('Use o pagamento próprio em Cartões, sem transferir pelo importador comum.')
            if target['id']==account['id']:raise FinanceValidationError(DIFFERENT_ACCOUNTS, field='destination_id')
            if not target['initial_day'] or day and day.isoformat()<target['initial_day']:raise initial_date_error(target['name'],day,target['initial_day'],'da transferência')
            op.update(source_id=account['id'],destination_id=target['id'])
        else:
            if raw.get('conta_destino') not in (None,''):notices.append('Conta de destino ignorada: exclusiva de transferência.')
            category=optional('categoria','Categoria',80);child=optional('subcategoria','Subcategoria',80)
            contact=contact_fields()
            cid=None
            parent=choice(catalog['categories'],category,'Categoria',lambda r:supports(r,kind) and r['parent_id'] is None and not r['unavailable'])
            if parent:
                cid=parent['id']
                if child:
                    found=choice(catalog['categories'],child,'Subcategoria',lambda r:supports(r,kind) and r['parent_id']==parent['id'] and not r['unavailable'])
                    if found:cid=found['id']
            elif child:notices.append('Subcategoria ignorada: sem categoria principal válida.')
            op.update(account_id=account['id'],category_id=cid,contact_id=None)
            op.update(contact)
        external=optional('id_externo','ID externo',120)
        state=plan if planned else metadata(raw,day.isoformat())
        if state:
            for selected_account in ([account,target] if kind=='transfer' else [account]):
                if selected_account['initial_day'] and state['expected_day'] and state['expected_day']<selected_account['initial_day']:raise initial_date_error(selected_account['name'],state['expected_day'],selected_account['initial_day'],'prevista')
            op['lifecycle']=state
        if planned:op['planned']=True
        return op,external,cents

    def card_series_service(self, schedule):
        if schedule['count'] is None:
            from card_fixed_series import CardFixedSeries
            return CardFixedSeries(self.accounts)
        from card_recurrences import CardRecurrences
        return CardRecurrences(self.accounts)

    @staticmethod
    def invoice_month(value):
        return SpreadsheetImport.invoice_month(value)

    @staticmethod
    def fingerprint(op):
        values=(op['kind'],op['day'],op.get('account_id',op.get('source_id')),op.get('destination_id'),op['amount'],op['description'].strip().casefold())
        return hashlib.sha256(json.dumps(values,ensure_ascii=True).encode()).hexdigest()

    @staticmethod
    def comparison_key(op):
        values=(op['kind'],op['day'],op.get('account_id',op.get('source_id')),op.get('destination_id'),op['amount'])
        return 'possible:'+hashlib.sha256(json.dumps(values,ensure_ascii=True).encode()).hexdigest()

    @classmethod
    def batch_key(cls,op):
        due = op.get('first_invoice_due') or op.get('invoice_due')
        return cls.comparison_key(op), due[:7] if due else None

    def described_slots(self, op, raw):
        if not op.get('card_id') or not op.get('first_invoice_due') or op.get('card_series'):
            return
        cents = op.get('reviewed_installment_cents')
        if cents is None and (op.get('installments'), op.get('first_installment')) != (1, 1):
            return
        reference = ImportFiles.imported_installment_reference(raw, op['description'])
        if not reference:
            return
        name, number, total = reference
        normalized_name = self.name_key(name)
        value = cents if cents is not None else self.accounts.parse_amount(op['amount'])
        yield op['first_invoice_due'],value,normalized_name,number,total,False
        for part,(due,slot_cents) in enumerate(op.get('future_invoice_slots', ()),number+1):
            yield due,slot_cents,normalized_name,part,total,True

    def claim_installment_slots(self, claims, op, raw, line):
        conflicts = []
        holder = op.get('member_id')
        for due, cents, name, part, total, future in self.described_slots(op, raw):
            key = (op['card_id'], op['day'], due, cents, name, part, total)
            prior = claims.setdefault(key, {})
            for (other_holder, other_future), other_line in prior.items():
                if (future or other_future) and (holder is None or other_holder is None or holder == other_holder):
                    display_due = '/'.join(reversed(due.split('-')))
                    conflicts.append(f'linha {other_line} do arquivo, parcela {part}/{total} da fatura {display_due}')
            prior.setdefault((holder, future), line)
        return conflicts

    def duplicate_matches(self,existing,op):
        fingerprint=self.fingerprint(op)
        matches=existing.get(fingerprint,[])+existing.get(self.comparison_key(op),[])
        matches+=existing.get((fingerprint,op.get('first_invoice_due')),[])
        return list(dict.fromkeys(matches))

    def matching_existing(self,source,items):
        return self.existing(source)

    def import_source_operation(self,item,operation):
        if item.get('rule_accepted'):
            if item.get('rule_source_operation'):
                return item['rule_source_operation']
            return dict(operation,description=item['rule_source_description'])
        if item.get('description_accepted'):
            return dict(operation,description=item['description_original'])
        return operation

    def match_import_rows(self,source,items):
        expanded=list(items)
        for item in items:
            if (item.get('description_accepted') or item.get('rule_accepted')) and not item['errors']:
                original=self.import_source_operation(item,item['operation'])
                expanded.append(dict(item,operation=original,fingerprint=self.fingerprint(original)))
        return self.matching_existing(source,expanded)

    def import_duplicates(self,existing,item,operation):
        matches=self.duplicate_matches(existing,operation)
        original=self.import_source_operation(item,operation)
        if original is not operation:
            matches.extend(self.duplicate_matches(existing,original))
        return list(dict.fromkeys(matches))

    def import_batch_keys(self,item,operation):
        primary=self.batch_key(operation)
        original=self.batch_key(self.import_source_operation(item,operation))
        return (primary,) if primary==original else (primary,original)

    def catalog(self):
        return dict(accounts=self.accounts.list(),categories=self.accounts.categories(),methods=self.accounts.payment_methods.list(),contacts=self.accounts.contacts.list(),cards=[])

    def existing(self,source=None):
        existing={}
        def collect(op,label):
            for key in (self.fingerprint(op),self.comparison_key(op)):existing.setdefault(key,[]).append(label)
        for deleted in (False,):
            for row in self.accounts.movements(deleted):
                if row['transfer_id']:continue
                op=dict(kind=row['kind'],day=row['day'],account_id=row['account_id'],amount=f'{abs(row["cents"])//100}.{abs(row["cents"])%100:02d}',description=row['description'])
                collect(op,'lançamento '+str(row['id'])+(' excluído' if deleted else ''))
        for row in self.accounts.transfers.list():
            if row['deleted']:continue
            op=dict(kind='transfer',day=row['day'],source_id=row['source_id'],destination_id=row['destination_id'],amount=f'{row["cents"]//100}.{row["cents"]%100:02d}',description=row['description'])
            collect(op,'transferência '+str(row['id'])+(' excluída' if row['deleted'] else ''))
        with self.accounts.connect() as db:
            card_rows=db.execute('''SELECT c.account_id,COALESCE(e.realized_day,e.expected_day),e.description,e.cents,p.id,e.deleted,x.purchase_id
                FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
                JOIN cards c ON c.id=p.card_id LEFT JOIN card_plan_cancellations x ON x.purchase_id=p.id
                WHERE e.deleted=0 AND x.purchase_id IS NULL''').fetchall()
            from card_terms import CardTerms
            terms=CardTerms.all(db,[row[4] for row in card_rows])
            plans=db.execute('''SELECT e.id,e.kind,e.account_id,e.destination_id,e.description,e.cents,e.expected_day FROM lifecycle_entries e
            WHERE e.realized_day IS NULL AND e.deleted=0 AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o
            LEFT JOIN recurrences r ON r.id=o.recurrence_id LEFT JOIN transfer_recurrences t ON t.id=o.transfer_recurrence_id
            WHERE o.entry_id=e.id AND COALESCE(r.active,t.active,0)=0)
            AND NOT EXISTS(SELECT 1 FROM card_purchases cp WHERE cp.entry_id=e.id)''').fetchall()
        for account_id,day,description,cents,identity,deleted,canceled in card_rows:
            for amount in CardTerms.duplicate_amounts(cents,terms.get(identity,{})):
                op=dict(kind='expense',day=day,account_id=account_id,amount=amount,description=description)
                collect(op,'compra de cartão '+str(identity)+(' cancelada' if deleted or canceled else ''))
        for identity,kind,aid,destination,description,cents,day in plans:
            op=dict(kind=kind,account_id=aid,destination_id=destination,description=description,amount=f'{cents//100}.{cents%100:02d}',day=day)
            collect(op,'planejamento '+str(identity))
        if source:
            with self.accounts.connect() as db:
                from import_record_state import active_sql
                for fp,line,batch in db.execute(f'SELECT fingerprint,line,batch_id FROM import_records r WHERE source=? AND {active_sql(db)} ORDER BY batch_id,line',(source,)):
                    existing.setdefault(fp,[]).append('registro '+str(line)+' do lote '+batch)
        return existing

    def virtual_existing(self,items):
        days={item['operation']['day'] for item in items if not item['errors'] and item.get('operation',{}).get('planned') and item['operation']['day']}
        if not days:return {}
        if (date.fromisoformat(max(days))-date.fromisoformat(min(days))).days>=366:raise ValueError('Divida os planejamentos do arquivo em períodos de até 366 dias.')
        result={}
        for month in sorted({day[:7] for day in days}):
            for service in (self.accounts.recurrences,self.accounts.transfer_recurrences):
                for row in service.scheduled(month,pending_only=True):
                    if row['realized'] or row['canceled'] or not row['active'] or row.get('entry_id') or row['due'] not in days:continue
                    op=dict(kind=row['kind'],account_id=row.get('source_id',row['account_id']),destination_id=row.get('destination_id'),description=row['description'],day=row['due'],amount=f'{abs(row["cents"])//100}.{abs(row["cents"])%100:02d}')
                    
                    for key in (self.fingerprint(op),self.comparison_key(op)):result.setdefault(key,[]).append('ocorrência '+str(row['id'])+'/'+str(row['number']))
        return result

    def check_preview_capacity(self, previous, session):
        now=time.monotonic()
        self.pending={key:value for key,value in self.pending.items() if value['expires']>now}
        if isinstance(previous,str):
            item=self.pending.get(previous)
            if item and item['session_hash']==self.session_hash(session):return previous
        if len(self.pending)>=20:raise ValueError('Há muitas prévias abertas. Aguarde 15 minutos e tente novamente.')
        return None

    def save_preview(self, preview, previous):
        token=secrets.token_urlsafe(24)
        self.pending[token]=preview
        if previous:self.pending.pop(previous,None)
        return token

    def load_preview(self, token, session):
        preview=self.pending.get(token)
        if not preview or preview['expires']<time.monotonic() or preview['session_hash']!=self.session_hash(session):
            raise ValueError('Prévia expirada ou de outra sessão. Gere uma nova prévia.')
        return preview

    def finish_preview(self, db, token):
        self.pending.pop(token,None)

    @staticmethod
    def prepare_preview(data):
        """Parse and validate the uploaded container before taking workspace locks."""
        if not isinstance(data,dict):raise ValueError('Dados de prévia inválidos.')
        profile = data.get('import_profile','')
        if profile:
            purpose, _, bank = profile.partition('-') if isinstance(profile,str) else ('','','')
            if purpose not in ('account','card') or bank not in {'auto','terakron',*ImportFiles.BANK_PROFILES}:
                raise FinanceValidationError('Selecione um banco ou padrão da lista.',code='204')
        raw, records = ImportFiles.read(data.get('filename'),data.get('content'),invert_sign=data.get('invert_sign',False))
        if profile:
            for _, row in records:
                detected = row.get('_identified_bank')
                if detected in ('Banco XP','XP Investimentos'):
                    detected = 'XP'
                if bank not in ('auto','terakron') and detected and detected != ImportFiles.BANK_PROFILES[bank]:
                    raise FinanceValidationError(f'O arquivo foi identificado como {detected}. Confira o banco selecionado.',code='204')
                signed = row.get('_signed_profile')
                if (purpose=='account' and signed=='invoice' or purpose=='card' and
                        (signed in ('statement','xp_statement') or row.get('_bank_split'))):
                    raise FinanceValidationError('O arquivo pertence à outra coluna. Selecione Conta corrente para extrato ou Cartão de crédito para fatura.',code='204')
                if bank=='terakron' and (signed or row.get('_signed_by_destination') or row.get('_bank_split')):
                    raise FinanceValidationError('Selecione o banco do arquivo ou use Detectar pelo arquivo para este formato.',code='204')
        return raw, records

    @staticmethod
    def review_card_adjustment(item, rule_book, original, correction):
        from import_rules import CARD_CREDIT_DECISIONS, card_rule_scope

        record = item['raw']
        scope = record.get('_card_adjustment_scope')
        manual = correction.get('card_decision')
        if manual is not None and (not scope or card_rule_scope(manual) != scope):
            raise ValueError('A decisão precisa corresponder ao tipo da linha original da fatura.')
        if not scope:
            return
        item['card_adjustment_scope'] = scope
        try:
            item['card_credit_cents'] = bank_report_import.declared_cents(record.get('valor'))
        except (TypeError, ValueError):
            pass
        matches = rule_book.matching(original,card_scope=scope) if rule_book and original else ()
        acceptance = correction.get('aceite_regra')
        selected = manual
        if not manual and len(matches) == 1:
            rule = matches[0]
            label = ('Ignorar na importação' if scope=='payment' else CARD_CREDIT_DECISIONS[rule.card_decision])
            item['rule_suggestion'] = dict(id=rule.id, acceptance=rule.acceptance,
                revision=rule.revision, automatic=rule.automatic,
                phrase=rule.phrase, original=original, action=rule.action, description=label)
            automatic = rule.automatic and not acceptance
            if acceptance == rule.acceptance or automatic:
                selected = rule.card_decision
                item['rule_accepted'] = True
                item['rule_auto_applied'] = automatic
        elif not manual and len(matches) > 1:
            item['rule_issue'] = 'Há mais de uma regra para esta descrição. Revise a linha.'
        if rule_book and original and not matches:
            item['rule_offer'] = original
        if acceptance and not item.get('rule_accepted'):
            item['stale_rule_acceptance'] = True
            raise ValueError('A regra mudou. Desmarque a confirmação anterior e confira a classificação.')
        item['card_decision'] = selected
        if selected in ('ignore','payment_ignore'):
            item['rule_ignored'] = True
            item['notices'].append('Linha ignorada nesta importação.')
            # Keep the internal commit guard even though the ignored line shows a notice.
            raise FinanceValidationError('Linha fora do lote por decisão do usuário.',code='204')
        if scope == 'payment':
            raise FinanceValidationError('Pagamento identificado. Use o fluxo de pagamento da fatura ou crie uma regra para ignorar.',code='204')
        if not selected:
            raise FinanceValidationError('Crédito identificado. Escolha como tratá-lo antes de importar.',code='204')
        record['_invoice_refund'] = True
        item['notices'].append(CARD_CREDIT_DECISIONS[selected]+': reduz o valor da fatura.')

    def preview(self,data,session,*,prepared=None):
        auto_fill=data.get('auto_fill_history',False)
        if type(auto_fill) is not bool:
            raise ValueError('Opção de autopreenchimento inválida.')
        description_as_contact=data.get('description_as_contact',False)
        if type(description_as_contact) is not bool:
            raise FinanceValidationError('Escolha se a descrição deve preencher o contato.',field='contact_id')
        include_forecast_hints=data.get('include_forecast_hints',False)
        if type(include_forecast_hints) is not bool:
            raise FinanceValidationError('Opção de conferência de previsões inválida.')
        default_account_id=data.get('default_account_id')
        if default_account_id is not None and (type(default_account_id) is not int or default_account_id<1):raise ValueError('Conta para linhas sem conta inválida.')
        card_context=data.get('default_card_id');invoice_context=data.get('default_invoice_month','')
        if card_context is not None and (type(card_context) is not int or card_context<1):raise ValueError('Cartão da fatura inválido.')
        if not isinstance(invoice_context,str) or invoice_context and not re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])',invoice_context):raise ValueError('Mês da fatura inválido.')
        # A competência opcional aplica-se somente às linhas de cartão do fluxo único.
        source=self.text(data.get('source') or Path(data.get('filename') or 'importacao').stem[:80],'Fonte',80)
        if not source:raise ValueError('Informe uma fonte estável para identificar a planilha.')
        raw,records=prepared if prepared is not None else self.prepare_preview(data)
        file_hash=hashlib.sha256(raw).hexdigest()
        ofx_sources={record['_ofx_source'] for _,record in records if '_ofx_source' in record}
        if ofx_sources:
            if len(ofx_sources)!=1 or any('_ofx_source' not in record for _,record in records):raise ValueError('OFX: origem inconsistente.')
            source=next(iter(ofx_sources))
        corrections=data.get('corrections',[])
        if not isinstance(corrections,list) or len(corrections)>ImportFiles.MAX_ROWS:raise ValueError('Correções inválidas.')
        patches={};numbers={line for line,_ in records}
        for correction in corrections:
            if not isinstance(correction,dict):raise ValueError('Correção inválida.')
            line=correction.get('line');values=correction.get('values',{});absolute=correction.get('absolute_value',False)
            if type(line) is not int or line not in numbers or line in patches or not isinstance(values,dict) or set(values)-ImportFiles.CORRECTION_FIELDS or type(absolute) is not bool:raise ValueError('Correção inválida ou linha repetida.')
            if any(not isinstance(v,str) or len(v)>2048 for v in values.values()):raise ValueError('Correção: use texto de até 2.048 caracteres.')
            patches[line]=(values,absolute)
        now=time.monotonic()
        previous_token=self.check_preview_capacity(data.get('previous_preview'),session)
        if patches and previous_token:
            try:
                previous_file_hash=self.load_preview(previous_token,session)['file_hash']
            except ValueError:
                previous_file_hash=None
            if previous_file_hash and previous_file_hash!=file_hash:
                raise ValueError('As correções pertencem a outro arquivo. Gere uma nova prévia deste arquivo antes de editar as linhas.')
        catalog=self.catalog()
        context_card=next((c for c in catalog.get('cards',[]) if c['id']==card_context and c['active']),None)
        if card_context is not None and context_card is None:raise ValueError('Cartão da fatura indisponível.')
        purpose=data.get('import_profile','').partition('-')[0]
        seen={};external_seen=set();rows=[]
        installment_claims={}
        future_slots=0
        contacts_by_name={}
        contacts_by_prefix={}
        for contact in catalog['contacts']:
            contacts_by_name.setdefault(self.name_key(contact['name']),[]).append(contact)
            prefix=self.card_contact_prefix(contact['name'])
            if prefix and not contact['archived']:
                contacts_by_prefix.setdefault(prefix,[]).append(contact)
        historical_descriptions={}
        historical_categories={}
        bank_history={}
        category_map={row['id']:row for row in catalog['categories']}
        contact_map={row['id']:row for row in catalog['contacts']}
        from import_rules import ImportRules
        rule_book = None
        candidates=set()
        for line, record in records:
            correction=patches.get(line,({},False))[0]
            identifier=record.get('_ofx_external',correction.get('id_externo',record.get('id_externo')))
            if isinstance(identifier,(str,int,float)) and not isinstance(identifier,bool):
                clean=str(identifier).strip()
                if clean and len(clean)<=120:
                    candidates.add(SpreadsheetImport.canonical_identifier(clean))
        with self.accounts.connect() as db:
            if db.in_transaction:
                catalog['card_snapshot']={}
            prior=SpreadsheetImport.identifiers_for_source(db, source, candidates)
            if ofx_sources:
                from ofx_import import OFXImport
                prior.update(OFXImport.existing_aliases(db,(record for _,record in records)))
            rules_enabled=self.rule_actor is not None and ImportRules.enabled(db,self.rule_actor)
            if 'create_rule' in data and not rules_enabled:
                raise ValueError('Ative Usar minhas regras de preenchimento nas configurações para criar uma regra nesta prévia.')
            if rules_enabled:
                if 'create_rule' in data:
                    creation = data['create_rule']
                    if not isinstance(creation, dict) or set(creation) != {'line', 'rule'} or type(creation['line']) is not int:
                        raise ValueError('Escolha a linha original da regra.')
                    previous = self.load_preview(previous_token, session)
                    origin = next((row for row in previous['rows'] if row['line'] == creation['line']), None)
                    if (previous['file_hash'] != file_hash
                            or previous['source'] != source or not origin or not origin.get('rule_offer')):
                        raise ValueError('A linha de origem mudou. Gere uma nova prévia para criar a regra.')
                    definition = creation['rule']
                    if (not isinstance(definition, dict) or any(
                            value is not None and (type(value) is not int or value < 1)
                            for value in (definition.get('category_id'),definition.get('contact_id')))):
                        raise ValueError('Escolha o contato e a categoria da regra.')
                    from import_rules import ImportRule, card_rule_scope
                    scope = origin.get('card_adjustment_scope')
                    decision = definition.get('card_decision')
                    if decision is not None and not isinstance(decision,str) or card_rule_scope(decision) != scope:
                        raise ValueError('A regra deve usar o tratamento compatível com a linha original da fatura.')
                    if not scope:
                        proposed = ImportRule(0,definition.get('phrase',''),definition.get('description',''),
                            definition.get('contact_id'),definition.get('category_id'),definition.get('action','fill'),
                            definition.get('kind') or None,definition.get('destination_id') or None,
                            definition.get('payment_method_id') or None)
                        ImportRules.resolve(proposed,catalog,origin['operation'])
                    ImportRules.create(db, self.rule_actor, definition, origin['rule_offer'])
                rule_book = ImportRules.read(db, self.rule_actor)
        for line,record in records:
            record=dict(record);changes=[]
            if record.pop('_signed_by_destination',False):
                chosen = next((account for account in catalog['accounts']
                               if account['id']==default_account_id),None)
                name = patches.get(line,({},False))[0].get('conta','').strip()
                if name:
                    chosen = next((account for account in catalog['accounts']
                                   if self.name_key(account['name'])==self.name_key(name)),None)
                if purpose=='card' or context_card or chosen and chosen.get('card_id'):
                    record=ImportFiles.signed_row(dict(date=record['data'],title=record['descricao'],
                                                      amount=record['valor']),'invoice')
                    record['_sheet_notices'].append('No cartão, confira o sinal: compras positivas e créditos negativos.')
                else:
                    record=ImportFiles.signed_row(record,'statement')
            contact_missing=not self.name_key(record.get('pessoa'))
            source_description=' '.join(str(record.get('descricao') or '').split())
            original_parts = record.pop('_rule_original_parts', None)
            native_detail = record.pop('_bradesco_rule_detail', '')
            rule_text = ' '.join(original_parts or filter(None, (source_description, native_detail)))
            if line in patches:
                values,absolute=patches[line]
                if 'descricao' in values and ImportFiles.imported_installment_reference(record,source_description):
                    record['_installment_source_description'] = source_description
                for name,value in values.items():
                    if name in ('aceite_contato','aceite_descricao','aceite_categoria','aceite_regra','card_decision'):
                        continue
                    if str(record.get(name) or '')!=value:changes.append('Campo corrigido: '+name)
                    record[name]=value
                if record.get('_bradesco_card_last_four') and 'cartao' in values:
                    record['_bradesco_member_override'] = True
                if record.get('_native_card_last_four') and 'cartao' in values:
                    record['_native_card_member_override'] = True
                if record.get('_entry_ambiguous') and values.get('conta','').strip():
                    record['_entry_ambiguous']=False
                    record['_entry_destination']='default'
                repaired_field = {'amount':'valor', 'day':'data', 'kind':'tipo'}.get(record.get('_sheet_error_field'))
                if (repaired_field in values if repaired_field else
                        any(key in values for key in ('data','tipo','valor','conta','conta_destino','mes_fatura'))):
                    record.pop('_sheet_error', None)
                    record.pop('_sheet_error_field', None)
                if absolute:
                    try:
                        value = SpreadsheetImport.amount(record.get('valor'))
                        if value >= 0:
                            raise FinanceValidationError('O módulo exige um valor negativo.', field='amount')
                        record['valor'] = format(-value, '.2f')
                        changes.append('Sinal negativo ignorado por confirmação: usado o módulo do valor')
                    except FinanceValidationError as error:
                        record['_sheet_error'] = str(error)
                        record['_sheet_error_field'] = 'amount'
            contact_edit=patches.get(line, ({},False))[0].get('pessoa')
            if description_as_contact and contact_missing and (contact_edit is None or contact_edit.strip()):
                record['_contact_from_description']=True
            if '_ofx_external' in record:record['id_externo']=record['_ofx_external']
            item=dict(line=line,raw=record,errors=[],duplicates=[],changes=changes,notices=list(record.get('_sheet_notices',[])))
            try:
                if record.get('_prepaid_deferred'):
                    item['rule_ignored']=True
                    item['notices'].append('Linha deixada para conferir depois na leitura do pré-pago.')
                    raise FinanceValidationError('Linha deixada para conferir depois na leitura do pré-pago.',code='204')
                invoice_overridden=line in patches and 'mes_fatura' in patches[line][0]
                if invoice_overridden:
                    record.pop('_entry_invoice_due_invalid', None)
                if record.get('_entry_destination') and not record.get('_entry_ambiguous'):
                    named=self.name_key(record.get('conta'))
                    card_destination=record['_entry_destination']=='card'
                    if context_card and record['_entry_destination']=='default' and (
                            not named or named==self.name_key(context_card['name'])):
                        record.update(conta=context_card['name'],_entry_destination='card')
                        named=self.name_key(context_card['name'])
                        card_destination=True
                    if context_card and (not card_destination or named!=self.name_key(context_card['name'])):
                        raise FinanceValidationError('O destino da linha difere do cartão selecionado.',field='account_id')
                if context_card and not record.get('_entry_destination'):
                    destination_key='conta' if (record.get('_sheet_model') or record.get('_spreadsheet_export')
                                                or record.get('_native_card_holder')) else 'cartao'
                    destination=str(record.get(destination_key) or '').strip()
                    if destination and self.name_key(destination)!=self.name_key(context_card['name']):
                        raise ValueError('Linha pertence a outro cartão; confira a fatura selecionada.')
                    record[destination_key]=context_card['name']
                if invoice_context and context_card and not invoice_overridden and not record.get('_mapped_future_part'):
                    row_month = self.invoice_month(record.get('mes_fatura'))
                    if row_month and row_month != invoice_context:
                        raise FinanceValidationError('A fatura da linha difere da fatura selecionada. Confira o mês antes de importar.', field='invoice_month')
                    record['mes_fatura']=invoice_context
                if invoice_context and not context_card and not invoice_overridden and not record.get('_mapped_future_part'):
                    named=self.name_key(record.get('conta'))
                    row_account=next((a for a in catalog['accounts'] if self.name_key(a['name'])==named),None) if named else next((a for a in catalog['accounts'] if a['id']==default_account_id),None)
                    if row_account and row_account.get('card_id') or str(record.get('cartao') or '').strip() and not (record.get('_sheet_model') or record.get('_spreadsheet_export')):
                        if not str(record.get('mes_fatura') or '').strip():record['mes_fatura']=invoice_context
                if record.get('_mapped_future_part') and not record.get('_sheet_error'):
                    from card_calendar import anchored_month, BillingRules
                    from datetime import timedelta
                    target=self.invoice_month(record.get('mes_fatura'))
                    if not target:
                        raise FinanceValidationError('Informe o mês da fatura para esta parcela futura.',field='invoice_month',code='204')
                    account=next((a for a in catalog['accounts'] if a['id']==default_account_id and a['active']),None)
                    card=context_card or next((c for c in catalog['cards'] if c['active'] and account and c['id']==account.get('card_id')),None)
                    if not card:
                        raise FinanceValidationError('Selecione o cartão para as parcelas futuras.',field='account_id',code='205')
                    if not record.get('data'):
                        rules=BillingRules(card['closing_day'],card['due_day'],card['closing_policy'])
                        month=date.fromisoformat(target+'-01')
                        closing=anchored_month(month,0,rules.closing_day)
                        if rules.cycle(closing).due.month!=month.month:
                            closing=anchored_month(closing,-1,rules.closing_day)
                        record['data']=(anchored_month(closing,-1,rules.closing_day)+timedelta(days=1)).isoformat()
                        item['notices'].append('A data prevista é uma referência do calendário do cartão. O arquivo informa apenas o mês da fatura.')
                short_day = (record.get('_bradesco_day_month') or record.get('_caixa_day_month') or record.get('_invoice_day_month'))
                if record.get('_bradesco_payment_conflict'):
                    raise FinanceValidationError('O saldo anterior ou o pagamento diverge do resumo Bradesco. Confira pelo fluxo de Cartões.',code='204')
                if record.get('_bradesco_payment_cents') and line in patches:
                    raise FinanceValidationError('Confira este pagamento na ação própria da fatura.',code='204')
                if short_day and not (line in patches and 'data' in patches[line][0]):
                    reference_month = self.invoice_month(record.get('mes_fatura') or (invoice_context if record.get('_bradesco_payment_cents') else ''))
                    if not reference_month:
                        raise FinanceValidationError('Informe o mês da fatura para conferir as datas sem ano.',field='invoice_month',code='204')
                    try:
                        record['data'] = bradesco_import.invoice_day(short_day, reference_month)
                    except ValueError:
                        raise FinanceValidationError('Confira o dia, o mês e o ano desta compra na revisão.',field='day',code='202') from None
                    issuer='A Caixa' if record.get('_caixa_day_month') else 'O Bradesco'
                    item['notices'].append(issuer+' informou apenas dia e mês. Confira o ano sugerido pela competência da fatura.')
                if record.get('_sheet_error'):raise FinanceValidationError(record['_sheet_error'], record.get('_sheet_error_field'))
                if record.get('_bank_status_issue'):
                    raise FinanceValidationError(record['_bank_status_issue'],code='204')
                if record.get('_ofx_statement_issue'):
                    raise FinanceValidationError(record['_ofx_statement_issue'],code='204')
                if record.get('_ofx_invalid_fields'):
                    corrected = patches.get(line, ({},False))[0]
                    for column, error in record['_ofx_invalid_fields'].items():
                        if column not in corrected or not corrected[column].strip():
                            field = 'day' if column == 'data' else 'amount'
                            raise FinanceValidationError(error,field=field,code='202')
                if record.get('_ofx_incoming_transfer') and not (line in patches and {'conta','conta_destino'}.issubset(patches[line][0])):
                    raise ValueError('OFX: transferência recebida. Revise explicitamente Conta de origem e Conta de destino antes de confirmar; ela não será tratada como receita.')
                if record.get('_sheet_card_installment_error') and not str(record.get('parcelas') or '').strip():
                    raise ValueError(record['_sheet_card_installment_error'])
                if record.get('_bradesco_payment_cents'):
                    from card_payment_imports import CardPaymentImports
                    card = context_card
                    if card is None:
                        account = next((a for a in catalog['accounts'] if a['id']==default_account_id and a['active']),None)
                        card = next((c for c in catalog['cards'] if c['active'] and account and c['id']==account.get('card_id')),None)
                    item['payment'] = CardPaymentImports.evidence(record,card,invoice_context)
                    item['errors'].append('Pagamento de fatura identificado. Use Conferir pagamento.')
                    rows.append(item)
                    continue
                source_notices=item['notices'].copy()
                if record.get('gerar_previstas') == 'sim':
                    reference = ImportFiles.imported_installment_reference(record,source_description)
                    if reference:
                        record['descricao'] = ImportFiles.description_with_installment(record.get('descricao'),reference)
                if (record.get('_invoice_non_purchase') and not record.get('_invoice_refund')
                        and purpose=='card' and not record.get('_card_adjustment_scope')):
                    record['_card_adjustment_scope'] = ('payment' if bank_report_import.is_payment(source_description)
                                                        else 'credit')
                self.review_card_adjustment(item, rule_book, rule_text, patches.get(line,({},False))[0])
                op,external,cents=self.normalize(record,catalog,default_account_id,item['notices'])
                if item.get('card_adjustment_scope') and item.get('rule_accepted'):
                    item['rule_source_description'] = op['description']
                if purpose and bool(op.get('card_id')) != (purpose=='card'):
                    raise FinanceValidationError('Esta linha tem destino diferente da coluna selecionada.',field='account_id',code='204')
                correction=patches.get(line,({},False))[0]
                card_id=op.get('card_id')
                can_suggest=op['kind']=='expense' if card_id else op['kind'] in ('income','expense')
                if rule_book and can_suggest and rule_text:
                    matches = rule_book.matching(rule_text)
                    if not matches:
                        item['rule_offer'] = rule_text
                    elif len(matches) > 1:
                        item['rule_issue'] = 'Há mais de uma regra para esta descrição. Confira os campos manualmente.'
                    else:
                        rule = matches[0]
                        category = category_map.get(rule.category_id)
                        parent = category_map.get(category['parent_id']) if category else None
                        try:
                            fields = ImportRules.resolve(rule,catalog,op)
                        except ValueError as error:
                            item['rule_issue'] = str(error)
                        else:
                            fields['descricao'] = rule.description
                            for key in fields.keys() & correction.keys():
                                if rule.kind == 'transfer' and key == 'conta' and op['kind'] == 'income':
                                    continue  # A conta corrigida na linha é quem recebeu o crédito.
                                fields[key] = correction[key]
                            item['rule_suggestion'] = dict(id=rule.id, acceptance=rule.acceptance, phrase=rule.phrase, original=rule_text, action=rule.action,
                                revision=rule.revision,automatic=rule.automatic,
                                description=fields['descricao'], contact=fields.get('pessoa',''),
                                category=' / '.join(fields[key] for key in ('categoria','subcategoria') if fields.get(key)),
                                kind=rule.kind or op['kind'],origin=fields.get('conta',''),destination=fields.get('conta_destino',''),method=fields.get('meio',''))
                            acceptance = correction.get('aceite_regra')
                            automatic = rule.automatic and not acceptance
                            accepted = acceptance == rule.acceptance or automatic
                            if accepted and rule.action == 'ignore':
                                item['rule_source_description'] = op['description']
                                item['rule_accepted'] = item['rule_ignored'] = True
                                item['rule_auto_applied'] = automatic
                                item['notices'].append('Ignorar confirmado: esta linha permanece visível e fica fora do lote.')
                            elif accepted:
                                item['rule_source_description'] = op['description']
                                item['rule_source_operation'] = dict(op)
                                if ImportFiles.imported_installment_reference(record, source_description):
                                    record['_installment_source_description'] = source_description
                                    if record.get('gerar_previstas') == 'sim':
                                        reference = ImportFiles.imported_installment_reference(record, source_description)
                                        fields['descricao'] = ImportFiles.description_with_installment(fields['descricao'], reference)
                                record.update(fields)
                                record.pop('_contact_from_description', None)
                                item['notices'] = source_notices
                                op,external,cents = self.normalize(record,catalog,default_account_id,item['notices'])
                                if ((rule.contact_id is not None and 'pessoa' not in correction and op.get('contact_id') != rule.contact_id)
                                        or (rule.category_id is not None and not {'categoria','subcategoria'} & correction.keys()
                                            and op.get('category_id') != rule.category_id)):
                                    raise ValueError('O contato ou a categoria da regra está ambíguo. Confira os cadastros da linha.')
                                item['rule_accepted'] = True
                                item['rule_auto_applied'] = automatic
                            can_suggest = False
                if 'aceite_regra' in correction and not item.get('rule_accepted'):
                    item['rule_issue'] = 'A regra mudou. Desmarque a confirmação anterior e confira a classificação.'
                    item['stale_rule_acceptance'] = True
                    raise ValueError(item['rule_issue'])
                hint = record.get('_bank_contact_hint','') if not card_id else ''
                pix_payee = None
                if not card_id and record.get('_identified_bank') == 'Banco do Brasil':
                    pix_payee = re.fullmatch(
                        r'Pix\s*-?\s*(?:Enviado|Recebido)\s*-\s*'
                        r'(?:0[1-9]|[12][0-9]|3[01])/(?:0[1-9]|1[0-2])\s+'
                        r'(?:[01][0-9]|2[0-3]):[0-5][0-9]\s+([^\W\d_].*)',
                        source_description, re.I)
                clean_payee=pix_payee[1].strip() if pix_payee else ''
                supplied_contact = '' if contact_missing or card_id else str(record.get('pessoa') or '').strip()
                if (can_suggest and (contact_missing or supplied_contact) and contact_edit is None
                        and any(0<len(value)<=120 for value in (source_description,hint,clean_payee,supplied_contact)) and not re.search(
                            r'\b(iof|anuidade|tarifa|encargos|juros|multa)\b',source_description,re.I)):
                    part=ImportFiles.described_installment_reference(source_description) if card_id else None
                    merchant=supplied_contact or clean_payee or (part[0] if part else source_description)
                    matches=contacts_by_name.get(self.name_key(supplied_contact or clean_payee or source_description),[])
                    approximate=not matches
                    if approximate and not supplied_contact:
                        matches=((not clean_payee and contacts_by_name.get(self.name_key(hint))) or
                                 contacts_by_name.get(self.name_key(merchant)) or
                                 contacts_by_prefix.get(self.card_contact_prefix(merchant),[]))
                    if len(matches)==1 and not matches[0]['archived']:
                        contact_id=matches[0]['id']
                        contact_name=matches[0]['name']
                        if contact_missing and (approximate or not card_id):
                            item['contact_suggestion']=contact_name
                            if auto_fill or correction.get('aceite_contato')==contact_name:
                                item['contact_accepted']=True
                                record['pessoa']=contact_name
                        elif contact_missing:
                            record['pessoa']=contact_name
                        card_contact=(card_id,contact_id)
                        if card_id and card_contact not in historical_descriptions:
                            with self.accounts.connect() as db:
                                item_row=db.execute('''SELECT e.description FROM lifecycle_entries e
                                    JOIN card_purchases p ON p.entry_id=e.id
                                    LEFT JOIN card_plan_cancellations x ON x.purchase_id=p.id
                                    WHERE e.contact_id=? AND e.deleted=0 AND e.realized_day IS NOT NULL
                                      AND x.purchase_id IS NULL ORDER BY (p.card_id=?) DESC,e.realized_day DESC,e.id DESC LIMIT 1''',
                                    (contact_id,op['card_id'])).fetchone()
                            historical_descriptions[card_contact]=item_row[0] if item_row else ''
                        if card_id:
                            historical=historical_descriptions[card_contact]
                        else:
                            history_key=(op['account_id'],contact_id,op['kind'])
                            if history_key not in bank_history:
                                with self.accounts.connect() as db:
                                    bank_history[history_key]=self.bank_contact_history(db,*history_key)
                            history=bank_history[history_key]
                            historical=history[0] if history else ''
                        if historical and self.name_key(historical)!=self.name_key(source_description) and 'descricao' not in correction:
                            item['description_suggestion']=historical
                            item['description_original']=source_description
                            if auto_fill or correction.get('aceite_descricao')==historical:
                                item['description_accepted']=True
                                # Historical text may omit the installment or mention a different one.
                                record['_installment_source_description']=op['description']
                                record['descricao']=historical
                                if record.get('gerar_previstas') == 'sim' and reference:
                                    previous_part = ImportFiles.described_installment_reference(historical)
                                    record['descricao'] = ImportFiles.description_with_installment(
                                        previous_part[0] if previous_part else historical,reference)
                        if not any(self.name_key(record.get(key)) or key in correction
                                   for key in ('categoria','subcategoria')):
                            if card_id and card_contact not in historical_categories:
                                with self.accounts.connect() as db:
                                    classified=db.execute('''SELECT c.id FROM lifecycle_entries e
                                        JOIN card_purchases p ON p.entry_id=e.id
                                        JOIN categories c ON c.id=e.category_id
                                        LEFT JOIN categories parent ON parent.id=c.parent_id
                                        LEFT JOIN card_plan_cancellations x ON x.purchase_id=p.id
                                        WHERE p.card_id=? AND e.contact_id=? AND e.deleted=0
                                          AND e.realized_day IS NOT NULL AND x.purchase_id IS NULL
                                          AND c.kind='expense' AND c.archived=0
                                          AND (c.parent_id IS NULL OR parent.archived=0)
                                        ORDER BY e.realized_day DESC,e.id DESC LIMIT 1''',card_contact).fetchone()
                                historical_categories[card_contact]=category_map.get(classified[0]) if classified else None
                            suggested=(historical_categories[card_contact] if card_id else
                                       category_map.get(history[1]) if history else None)
                            if suggested:
                                item['category_suggestion']={'id':suggested['id'],'label':suggested['label']}
                                if auto_fill or correction.get('aceite_categoria')==str(suggested['id']):
                                    parent=category_map.get(suggested['parent_id'])
                                    record['categoria']=(parent or suggested)['name']
                                    if parent:
                                        record['subcategoria']=suggested['name']
                                    item['category_accepted']=True
                    elif not matches and len(merchant)<=120:
                        item['contact_suggestion']=merchant
                        if auto_fill or correction.get('aceite_contato')==merchant:
                            record['pessoa']=merchant
                            record['_contact_from_description']=True
                            item['contact_accepted']=True
                    if record.get('pessoa') or item.get('description_accepted') or item.get('category_accepted'):
                        item['notices']=source_notices
                        op,external,cents=self.normalize(record,catalog,default_account_id,item['notices'])
                fp=self.fingerprint(self.import_source_operation(item,op) if item.get('rule_accepted') else op)
                external = SpreadsheetImport.canonical_identifier(external)
                if external and (external in prior or external in external_seen):
                    item['duplicates'].append('ID externo já utilizado nesta fonte: '+external)
                    raise ValueError('ID externo já utilizado nesta fonte. Confira o original; não será duplicado.')
                additional_slots=len(op.get('future_invoice_slots',()))+(op.get('card_series',{}).get('count') or 0)
                if future_slots+additional_slots>10000:
                    raise FinanceValidationError('Há muitas parcelas ou ocorrências para conferir. Divida o arquivo em períodos menores.',field='installments')
                future_slots+=additional_slots
                if external:external_seen.add(external)
                item.update(operation=op,external=external,cents=cents,fingerprint=fp)
                keys=self.import_batch_keys(item,op)
                item['duplicates']=['linha '+str(number)+' do arquivo' for number in
                                    sorted({seen[key] for key in keys if key in seen})]
                item['duplicates'].extend(self.claim_installment_slots(installment_claims,op,record,line))
                for key in keys:
                    seen.setdefault(key,line)
            except ValueError as exc:
                item['errors'].append(str(exc))
                if 'aceite_regra' in patches.get(line, ({},False))[0] and not item.get('rule_accepted'):
                    item.setdefault('rule_issue','Desmarque a confirmação da regra para rever esta linha.')
                    item['stale_rule_acceptance'] = True
                if isinstance(exc, FinanceValidationError):
                    if exc.field:
                        item['error_field'] = exc.field
                    if exc.code:
                        item['error_code'] = exc.code
            rows.append(item)
        existing=self.match_import_rows(source,rows)
        for item in rows:
            if not item['errors']:item['duplicates']=self.import_duplicates(existing,item,item['operation'])+item['duplicates']
        virtual=self.virtual_existing(rows)
        for item in rows:
            if not item['errors'] and item['operation'].get('planned'):item['duplicates'].extend(self.duplicate_matches(virtual,item['operation']))
        forecast_hints={}
        if include_forecast_hints:
            from reconciliation_candidates import ReconciliationCandidates
            forecast_hints=ReconciliationCandidates(self.accounts).import_forecast_hints(rows)
        for item in rows:
            if item['line'] in forecast_hints:
                item['forecast_difference']=forecast_hints[item['line']]
        mapped_invoice=(purpose=='card' and all(record.get('_ai_mapped_table') for _,record in records))
        token=self.save_preview(dict(mapped_invoice=mapped_invoice,rows=rows,source=source,filename=data['filename'],file_hash=file_hash,session_hash=self.session_hash(session),expires=now+self.TTL,default_account_id=default_account_id,include_forecast_hints=include_forecast_hints),previous_token)
        public=[]
        card_map={row['id']:row for row in catalog.get('cards',[])}
        account_map={row['id']:row['name'] for row in catalog['accounts']}
        contact_map={row['id']:row['name'] for row in catalog['contacts']}
        method_map={row['id']:row['name'] for row in catalog['methods']}
        for item in rows:
            op=item.get('operation',{})
            display={key:(value.date().isoformat() if isinstance(value,datetime) else value.isoformat() if isinstance(value,date) else value)
                     for key,value in item['raw'].items() if key not in
                     ('_ofx_identifier_aliases','_contact_from_description','_installment_source_description',
                      '_bank_contact_hint','_bradesco_detail_line')}
            suggested_contact=contact_map.get(op.get('contact_id')) or op.get('new_contact_name','')
            if item['raw'].get('_contact_from_description') and suggested_contact:
                display['pessoa']=suggested_contact
            category=category_map.get(op.get('category_id'));parent=category_map.get(category['parent_id']) if category and category['parent_id'] else None
            account_label=(card_map[op['card_id']]['name'] if op.get('card_id') in card_map else
                           account_map.get(op.get('account_id',op.get('source_id')),''))
            public.append(dict(line=item['line'],raw=display,changes=item['changes'],errors=item['errors'],duplicates=item['duplicates'],day=op.get('day',''),kind=op.get('kind',''),description=op.get('description',''),cents=item.get('cents',0),account=account_label,destination=account_map.get(op.get('destination_id'),''),classification=((parent['name']+' / ' if parent else '')+category['name']) if category else '',contact=suggested_contact,method=method_map.get(op.get('payment_method_id'),''),card_id=op.get('card_id'),installments=op.get('installments'),invoice_due=op.get('invoice_due') or op.get('first_invoice_due'),card_exceeds_limit=op.get('card_exceeds_limit',False),card_limit_cents=op.get('card_limit_cents'),card_available_cents=op.get('card_available_cents')))
            if item['line'] in forecast_hints:
                public[-1]['possible_forecast']=True
                public[-1]['forecast_difference']=item['forecast_difference']
            for field in ('description_suggestion','description_original','description_accepted','contact_suggestion','contact_accepted',
                          'category_suggestion','category_accepted','rule_offer','rule_suggestion','rule_accepted',
                          'rule_issue','stale_rule_acceptance','rule_ignored','card_adjustment_scope',
                          'card_decision','card_credit_cents','member_offer','rule_auto_applied'):
                if field in item:public[-1][field]=item[field]
            if op.get('kind')=='transfer':
                public[-1]['incoming_transfer'] = (item.get('rule_source_operation',{}).get('kind')=='income'
                                                   or bool(item['raw'].get('_ofx_incoming_transfer')))
            if 'card_committed_cents' in op:
                public[-1]['card_committed_cents']=op['card_committed_cents']
            if op.get('imported_part'):
                from card_import_parts import CardImportParts
                number,total=op['imported_part']
                if number<total:
                    public[-1]['installment_hint']=dict(number=number,total=total)
                if op.get('future_invoice_slots'):
                    public[-1]['planned_installment_count']=len(op['future_invoice_slots'])
                if item['duplicates'] and CardImportParts.can_compare(op):
                    public[-1]['card_part_comparable']=True
            elif op.get('card_id') and op['kind']=='expense' and not op.get('card_series') and not display.get('parcelas') and not display.get('parcela_inicial'):
                installment = ImportFiles.described_installment(op['description'],item['raw'])
                if installment:
                    public[-1]['installment_hint'] = installment
            if item.get('error_code'):
                public[-1]['error_code'] = item['error_code']
            if (item.get('card_adjustment_scope') or display.get('_prepaid_deferred')) and item.get('rule_ignored'):
                public[-1]['errors'] = []
                public[-1].pop('error_code', None)
            planned=op.get('planned',False);state_value=op.get('lifecycle',{}).get('state')
            public[-1].update(planned=planned,requires_reconciliation=state_value==3,state_label=({0:'A definir',1:'Previsto',2:'Confirmado'}[state_value]+' · não realizado') if planned else 'Conciliado · exige conferência' if state_value==3 else 'Confirmado · realizado')
            public[-1]['notices']=item['notices']
            # P_CONCILIACAO_EXTRATO_AUTO_01 (11/12/2026): linha do extrato igual a um lançamento já realizado
            # pode conciliar o existente em vez de importar de novo.
            if purpose!='card' and not item['errors']:
                matched=[int(m.group(1)) for note in item['duplicates'] for m in [re.fullmatch(r'lançamento (\d+)',note)] if m]
                if len(matched)==1:public[-1]['_reconcile_movement']=matched[0]
            if 'payment' in item:
                payment=item['payment']
                public[-1].update(kind='card_payment',payment=payment,day=payment['day'],cents=payment['cents'],
                                  account=card_map[payment['card_id']]['name'],description=display['descricao'],
                                  state_label='Pagamento de fatura')
            if 'error_field' in item:public[-1]['error_field']=item['error_field']
        wanted={row['_reconcile_movement'] for row in public if '_reconcile_movement' in row}
        found={}
        if wanted:
            with self.accounts.connect() as db:
                found={movement:(entry,revision) for entry,movement,revision in db.execute(
                    "SELECT e.id,e.movement_id,e.revision FROM lifecycle_entries e JOIN movements m ON m.id=e.movement_id "
                    f"WHERE m.deleted=0 AND e.deleted=0 AND e.state<>3 AND e.movement_id IN ({','.join('?'*len(wanted))})",tuple(wanted))}
        for row in public:
            movement=row.pop('_reconcile_movement',None)
            if movement in found:row['reconcile_existing']=dict(id=found[movement][0],revision=found[movement][1],movement_id=movement)
        return dict(preview_id=token,rows=public,source=source,expires_seconds=self.TTL,mapped_invoice=mapped_invoice)

    def result(self,token,session):
        if not isinstance(token,str) or len(token)>128:raise ValueError('Lote inválido.')
        with self.accounts.connect() as db:row=db.execute('SELECT session_hash,result FROM import_batches WHERE id=?',(token,)).fetchone()
        if row:
            if row[0]!=self.session_hash(session):raise ValueError('Este lote pertence a outra sessão.')
            return json.loads(row[1])
        return None

    def card_part_report(self,db,row,token):
        from card_import_parts import CardImportParts
        from reconciliation_candidates import ReconciliationCandidates
        op=row['operation']
        ref=ImportFiles.imported_installment_reference(row['raw'],op['description'])
        normalized_title=self.name_key(ref[0]) if ref else ''
        cents=self.accounts.parse_amount(op['amount'])
        choices,ambiguous=CardImportParts.forecast_candidates(db,op,cents,normalized_title,self.name_key)
        candidates=[]
        for identity,revision,description,source_title,account in choices:
            candidates.append(dict(reference=f'card-part:{identity}',description=description,account=account,
                purchase_id=identity,revision=revision,day=op['day'],invoice_due=op['first_invoice_due'],cents=cents,
                number=op['imported_part'][0],total=op['imported_part'][1],status='planned',
                signature=ReconciliationCandidates.signature([token,row['line'],op,identity,revision,source_title])))
        return dict(scope='card_part',candidates=candidates,ambiguous=ambiguous,
                    requires_user_selection=bool(candidates),window_days=0)

    def candidates(self,data,session):
        from reconciliation_candidates import ReconciliationCandidates
        if not isinstance(data,dict):
            raise ValueError('Selecione uma linha da prévia.')
        token=data.get('preview_id');number=data.get('line')
        window=data.get('window_days',3)
        if (not isinstance(token,str) or type(number) is not int or type(window) is not int
                or not 0<=window<=31):
            raise ValueError('Selecione uma linha e uma janela de até 31 dias.')
        preview=self.load_preview(token,session)
        if self.result(token,session) is not None:raise ValueError('Este lote já foi confirmado. Gere outra prévia para comparar.')
        row=next((r for r in preview['rows'] if r['line']==number),None)
        if not row or row['errors']:raise ValueError('Corrija os dados essenciais da linha antes de comparar.')
        op=row['operation']
        if op.get('card_id'):
            with self.accounts.connect() as db:
                return self.card_part_report(db,row,token)
        if not row['operation']['day']:
            raise FinanceValidationError('Informe uma data na revisão para comparar o lançamento.',field='day')
        return ReconciliationCandidates(self.accounts).suggest(row['operation'],window,
            allow_cent_difference=preview.get('include_forecast_hints',False))

    def commit(self,data,session):
        token=data.get('preview_id')
        if not isinstance(token,str):raise ValueError('Prévia inválida.')
        result=self.result(token,session)
        if result is not None:return result
        preview=self.load_preview(token,session)
        selected=data.get('lines');allow=data.get('allow_duplicates',False)
        if not isinstance(selected,list) or not selected or any(type(n) is not int for n in selected) or len(set(selected))!=len(selected) or type(allow) is not bool:raise ValueError('Selecione linhas válidas, sem repetição.')
        confirm_card_limit=data.get('confirm_card_limit',False)
        if type(confirm_card_limit) is not bool:raise ValueError('Confirmação do limite do cartão inválida.')
        confirm_card_limit=confirm_card_limit or preview.get('mapped_invoice',False)
        items={item['line']:item for item in preview['rows']}
        if any(n not in items or items[n]['errors'] for n in selected):raise ValueError('Não é possível importar linhas inválidas.')
        if any(items[n].get('rule_ignored') for n in selected):
            raise ValueError('Uma linha foi confirmada para ignorar. Desmarque a confirmação da regra antes de importá-la.')
        if sum(items[n]['operation'].get('card_series',{}).get('count') or 0 for n in selected)>1200:
            raise FinanceValidationError('Importe até 1.200 ocorrências de séries com término por lote.')
        from import_existing_links import ImportExistingLinks
        linker=ImportExistingLinks(self.accounts);links=linker.choices(data,selected)
        from import_planning_realizations import ImportPlanningRealizations
        planner=ImportPlanningRealizations(self.accounts);realizations=planner.choices(data,selected)
        if set(links)&set(realizations):raise ValueError('Escolha vínculo ou realização, nunca ambos na mesma linha.')
        from import_conferences import ImportConferences
        conferencer=ImportConferences(self.accounts);conferences=conferencer.choices(data,selected)
        if set(conferences)&(set(links)|set(realizations)):raise ValueError('Escolha uma única ação por linha.')
        from card_import_parts import CardImportParts
        card_links=CardImportParts.choices(data,selected)
        if set(card_links)&(set(links)|set(realizations)|set(conferences)):
            raise FinanceValidationError('Escolha uma única ação por linha.')
        if any(not CardImportParts.can_compare(items[n]['operation']) for n in card_links):
            raise FinanceValidationError('A linha não é compatível com reaproveitamento de parcela prevista.')
        if any(items[n]['operation'].get('card_id') for n in set(links)|set(realizations)|set(conferences)):
            raise ValueError('Compras no cartão usam o fluxo próprio de fatura; não podem ser vinculadas ou conciliadas como lançamento bancário.')
        existing_choices=links.keys() | realizations.keys() | conferences.keys() | card_links.keys()
        new_forecasts=data.get('forecast_new_lines',[])
        if (not isinstance(new_forecasts,list) or len(new_forecasts)>len(selected)
                or any(type(line) is not int or line not in selected or 'forecast_difference' not in items[line]
                       or line in existing_choices for line in new_forecasts)
                or len(new_forecasts)!=len(set(new_forecasts))):
            raise FinanceValidationError('A escolha de importar como novo está inválida. Compare as linhas novamente.')
        decisions=existing_choices | set(new_forecasts)
        if any('forecast_difference' in items[line] and line not in decisions for line in selected):
            raise FinanceValidationError('Compare a possível previsão e escolha como importar a linha antes de confirmar.')
        allow_cent_difference=preview.get('include_forecast_hints',False)
        review=data.get('confirm_reconciliation',False)
        if type(review) is not bool:raise ValueError('Confirmação de conferência inválida.')
        if conferences and not review:raise ValueError('Confirme a conferência das correspondências selecionadas antes de gravar o lote.')
        if any(items[n]['operation'].get('lifecycle',{}).get('state')==3 for n in selected) and not review:raise ValueError('Confirme que conferiu os lançamentos selecionados como conciliados ou corrija o estado na prévia.')
        with self.accounts.write_lock,self.accounts.recurrences.atomic(),self.accounts.connect() as db:
            result=self.result(token,session)
            if result is not None:return result
            if self.rule_actor is not None:
                from import_rules import ImportRules
                current_rules = {rule.acceptance:rule for rule in ImportRules.read(db,self.rule_actor).rules}
                for number in selected:
                    item = items[number]
                    suggestion = item.get('rule_suggestion',{})
                    original = item.get('rule_source_operation', {})
                    transfer = item.get('operation', {})
                    if (item.get('rule_accepted') and original.get('kind') == 'income'
                            and transfer.get('kind') == 'transfer'
                            and transfer.get('destination_id') != original.get('account_id')):
                        raise ValueError('Confira novamente a prévia. O crédito deve entrar na conta do extrato.')
                    acceptance = suggestion.get('acceptance',str(suggestion.get('id')))
                    if item.get('rule_accepted') and (acceptance not in current_rules or not ImportRules.enabled(db,self.rule_actor)):
                        raise ValueError('Uma regra foi alterada ou desativada. Confira a prévia novamente antes de importar.')
                    if item.get('rule_auto_applied') and not current_rules[acceptance].automatic:
                        raise ValueError('A aplicação automática da regra foi desligada. Confira a prévia novamente antes de importar.')
            catalog=self.catalog();existing=self.match_import_rows(preview['source'],[items[n] for n in selected]);virtual=self.virtual_existing([items[n] for n in selected]);records=[];seen=set();used_links=set()
            installment_claims={}
            created_contacts={}
            from card_purchases import CardPurchases
            card_service=CardPurchases(self.accounts)
            # Validate every card quote against one unchanged starting balance before
            # any row in this batch can affect the next quote.
            preflight_catalog={**catalog,'card_snapshot':{}}
            card_matches={}
            for number in sorted(selected):
                original=items[number]['operation']
                if not original.get('card_id'):continue
                fresh,_,_=self.normalize(items[number]['raw'],preflight_catalog,preview.get('default_account_id'),[])
                volatile={'card_signature','card_series_signature','card_exceeds_limit','card_limit_cents','card_available_cents','card_committed_cents'}
                optional={'category_id','contact_id','payment_method_id'}
                if {k:v for k,v in fresh.items() if k not in volatile|optional}!={k:v for k,v in original.items() if k not in volatile|optional}:
                    raise ValueError('Os dados essenciais da compra no cartão mudaram. Gere uma nova prévia.')
                if fresh['card_signature']!=original['card_signature']:
                    raise ValueError('O cartão, limite, calendário ou categoria mudou desde a prévia. Gere uma nova prévia.')
                if fresh.get('card_series_signature')!=original.get('card_series_signature'):
                    raise ValueError('A recorrência mudou desde a prévia. Gere uma nova prévia.')
                if number in card_links:
                    choice=card_links[number]
                    options=self.card_part_report(db,items[number],token)['candidates']
                    match=next((option for option in options if option['reference']==choice['reference']
                                and option['signature']==choice['signature']),None)
                    if match is None:
                        raise FinanceValidationError('A previsão mudou ou já foi realizada. Compare a linha novamente.')
                    card_matches[number]=match
            identifiers = SpreadsheetImport.identifiers_for_source(db, preview['source'], (items[n].get('external') for n in selected))
            if preview['source'].startswith('OFX:'):
                from ofx_import import OFXImport
                identifiers.update(OFXImport.existing_aliases(db,(items[n]['raw'] for n in selected)))
            if any(items[number]['operation'].get('imported_part') for number in selected if number not in card_links):
                CardImportParts.install(db)
            db.execute('INSERT INTO import_batches(id,session_hash,source,filename,file_hash,result) VALUES (?,?,?,?,?,?)',(token,preview['session_hash'],preview['source'],preview['filename'],preview['file_hash'],'{}'))
            for number in sorted(selected):
                item=items[number];notices=list(item['notices']);current_notices=[]
                op,external,cents=self.normalize(item['raw'],catalog,preview.get('default_account_id'),current_notices)
                optional_keys={'category_id','contact_id','payment_method_id'}
                volatile_card={'card_signature','card_series_signature','card_exceeds_limit','card_limit_cents','card_available_cents','card_committed_cents'} if op.get('card_id') else set()
                if {k:v for k,v in op.items() if k not in optional_keys|volatile_card}!={k:v for k,v in item['operation'].items() if k not in optional_keys|volatile_card}:raise ValueError('Os dados essenciais mudaram desde a prévia. Gere uma nova prévia.')
                for key in optional_keys:
                    if op.get(key)!=item['operation'].get(key):
                        if item.get('rule_accepted') and key in ('category_id','contact_id','payment_method_id'):
                            raise ValueError('Um cadastro da regra mudou. Gere uma nova prévia.')
                        op[key]=None
                        label={'category_id':'categoria','contact_id':'pessoa','payment_method_id':'meio de pagamento/recebimento'}[key]
                        notices.append('Complemento alterado após a prévia: importado sem '+label+'.')
                notices=list(dict.fromkeys(notices+current_notices));fp=self.fingerprint(self.import_source_operation(item,op))
                current=self.import_duplicates(existing,item,op)+(self.duplicate_matches(virtual,op) if op.get('planned') else [])
                old=[x for x in item['duplicates'] if not x.startswith('linha ')]
                if current!=old:
                    raise FinanceValidationError(f'Linha {number}: as correspondências mudaram desde a prévia. Gere outra antes de importar.')
                existing_conference=number in conferences and not conferences[number]['reference'].startswith('p:')
                batch_keys = self.import_batch_keys(item,op)
                clashes = self.claim_installment_slots(installment_claims,op,item['raw'],number)
                if number not in links and number not in card_links and not existing_conference and (current or any(key in seen for key in batch_keys) or clashes) and not allow:raise ValueError('Revise as possíveis duplicatas e confirme sua inclusão explicitamente.')
                seen.update(batch_keys)
                external = SpreadsheetImport.canonical_identifier(external)
                if external:
                    if external in identifiers:
                        raise FinanceValidationError(f'Linha {number}: o ID externo já foi importado nesta fonte.', field='external_id')
                    identifiers.add(external)
                card_receipt={}
                state=op.get('lifecycle')
                planned=op.get('planned',False)
                new_contact=op.pop('new_contact_name',None)
                if new_contact and number not in existing_choices:
                    name_key=self.name_key(new_contact)
                    if name_key not in created_contacts:
                        created_contacts[name_key]=self.accounts.contacts.create({'name':new_contact})
                    op['contact_id']=created_contacts[name_key]
                if number in conferences:
                    record_id,entry_id,decision=conferencer.execute(db,op,conferences[number],preview['source'],used_links,token,number,
                        allow_cent_difference=allow_cent_difference)
                elif number in links:
                    record_id,match=linker.validate(db,op,links[number],preview['source'],used_links)
                    linker.audit(db,token,number,op['kind'],record_id,links[number],match)
                elif number in realizations:
                    record_id,entry_id,match=planner.realize(db,op,realizations[number],used_links,token,number,
                        allow_cent_difference=allow_cent_difference)
                    linker.audit(db,token,number,op['kind'],record_id,realizations[number],match)
                elif number in card_links:
                    match=card_matches[number]
                    record_id=CardImportParts.realize(self.accounts,op,match,token,number,confirm_card_limit)
                    linker.audit(db,token,number,op['kind'],record_id,dict(card_links[number],window_days=0),match)
                    card_receipt=dict(record_type='card_purchase',purchase_id=record_id,card_id=op['card_id'],
                                      first_invoice_due=match['invoice_due'],action='realized_card_plan')
                elif op['kind']=='invoice_refund':
                    from card_invoice_refunds import CardInvoiceRefunds
                    refunds=CardInvoiceRefunds(self.accounts)
                    quote=refunds.preview(op)
                    saved=refunds.save(dict(op,command_key='import_'+token+'_'+str(number),expected_signature=quote['signature']))
                    record_id=saved['movement_id']
                    card_receipt=dict(record_type='card_invoice_credit',movement_id=record_id,card_id=op['card_id'],invoice_due=op['invoice_due'])
                elif op.get('card_series'):
                    series=self.card_series_service(op['card_series'])
                    intent=dict(card_id=op['card_id'],description=op['description'],purchased=op['day'],amount=op['amount'],
                                realize=not planned,category_id=op.get('category_id'),**op['card_series'])
                    intent.update({key:op[key] for key in ('member_id','contact_id','payment_method_id') if op.get(key) is not None})
                    quote=series.preview(intent)
                    if quote['exceeds_limit'] and not confirm_card_limit:
                        raise ValueError('Confirme explicitamente a compra do cartão que excede o limite disponível.')
                    saved=series.create(dict(intent,command_key='import_'+token+'_'+str(number),confirmed=True,
                                             expected_signature=quote['signature'],confirm_limit_exceeded=confirm_card_limit))
                    record_id=saved['series_id']
                    card_receipt=dict(record_type='card_fixed_series' if saved.get('open_ended') else 'card_recurring_series',
                                      series_id=record_id,card_id=op['card_id'],first_invoice_due=quote['rows'][0]['due'])
                elif op.get('card_id'):
                    key='import_'+token+'_'+str(number)
                    quote=card_service.preview(dict(card_id=op['card_id'],description=op['description'],
                        purchased=op['day'],amount=op['amount'],installments=op['installments'],first_installment=op.get('first_installment',1),invoice_month=op.get('invoice_month',''),
                        realize=not planned,category_id=op.get('category_id'),**{f:op[f] for f in ('contact_id','payment_method_id') if op.get(f) is not None},**({'member_id':op['member_id']} if op.get('member_id') is not None else {})))
                    if quote['exceeds_limit'] and not planned and not confirm_card_limit:
                        raise ValueError('Confirme explicitamente a compra do cartão que excede o limite disponível.')
                    purchase=card_service.create(dict(card_id=op['card_id'],description=op['description'],
                        purchased=op['day'],amount=op['amount'],installments=op['installments'],first_installment=op.get('first_installment',1),invoice_month=op.get('invoice_month',''),
                        realize=not planned,category_id=op.get('category_id'),command_key=key,
                        confirm_plan=True,confirm_realization=not planned,
                        expected_signature=quote['signature'],confirm_limit_exceeded=confirm_card_limit,**{f:op[f] for f in ('contact_id','payment_method_id') if op.get(f) is not None},**({'member_id':op['member_id']} if op.get('member_id') is not None else {})))
                    record_id=purchase['purchase_id']
                    card_receipt=dict(record_type='card_purchase',purchase_id=record_id,card_id=op['card_id'],
                                      first_invoice_due=quote['allocations'][0]['due'])
                    if op.get('imported_part'):
                        title=ImportFiles.imported_installment_reference(item['raw'],op['description'])[0]
                        CardImportParts.record(db,record_id,token,number,title,*op['imported_part'])
                        if op.get('future_invoice_slots'):
                            card_receipt['planned_installments']=CardImportParts.create_forecasts(
                                db,card_service,op,token,number,title)
                    if state and state['state']==3:
                        from card_purchase_edits import CardPurchaseEdits
                        entry=card_service.get(record_id)['entry']
                        CardPurchaseEdits(self.accounts).conference(dict(purchase_id=record_id,
                            expected_revision=entry['revision'],reconciled=True,day=state['reconciled_day'],
                            reason='Conferência confirmada ao importar.'))
                        card_receipt['reconciled_day']=state['reconciled_day']
                elif planned:
                    entry=self.accounts.entry_lifecycle.save(dict(op,**state,account_id=op.get('account_id',op.get('source_id')),realized_day=None,request_key='import_'+token+'_'+str(number)))
                    record_id=entry['id']
                else:
                    record_id=self.accounts.transfers.save(op) if op['kind']=='transfer' else self.accounts.add_movement(op)
                if state and not planned and not op.get('card_id') and number not in links and number not in realizations and number not in conferences:
                    service=self.accounts.entry_lifecycle
                    entry=service.adopt(**{'transfer_id' if op['kind']=='transfer' else 'movement_id':record_id})
                    service.save(dict(op,**state,account_id=op.get('account_id',op.get('source_id')),realized_day=op['day'],entry_id=entry['id'],expected_revision=entry['revision'],checked=state['state']==3 and review,request_key='import_'+token+'_'+str(number)))
                record_kind=card_receipt['record_type'] if op.get('card_series') else ('planned_' if planned else '')+op['kind']
                from import_record_state import release_deleted_identifier
                release_deleted_identifier(db, preview['source'], external)
                db.execute('INSERT INTO import_records(batch_id,line,kind,record_id,source,external_id,fingerprint) VALUES (?,?,?,?,?,?,?)',(token,number,record_kind,record_id,preview['source'],external or None,fp))
                result_record=dict(line=number,kind=op['kind'],id=record_id,**card_receipt)
                if number in links:result_record['action']='linked'
                if number in realizations:result_record.update(action='realized_plan',entry_id=entry_id)
                if number in conferences:result_record.update(action='realized_reconciled_plan' if decision['realize'] else 'linked_reconciled',entry_id=entry_id,reconciled_day=decision['reconciled_day'])
                if planned:result_record['planned']=True
                if item['changes']:result_record['corrections']=item['changes']
                if notices:result_record['notices']=notices
                records.append(result_record)
            result=dict(batch_id=token,count=len(records),records=records)
            if created_contacts:
                result['contact_catalog_changed'] = True
            if links or realizations or conferences or card_links:
                linked=len(links)+len(card_links)+sum(not c['reference'].startswith('p:') for c in conferences.values())
                realized=len(realizations)+len(card_links)+sum(c['reference'].startswith('p:') for c in conferences.values())
                result.update(linked_count=linked,created_count=len(records)-linked,realized_plan_count=realized)
                if conferences:result['conferenced_count']=len(conferences)
            SpreadsheetImport.migrate_identifiers(db, preview['source'])
            db.execute('UPDATE import_batches SET result=? WHERE id=?',(json.dumps(result),token))
            self.finish_preview(db,token)
            return result
