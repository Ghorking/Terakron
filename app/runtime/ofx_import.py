"""Bounded OFX bank/card statement adapter for the existing review/commit pipeline."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from html import unescape
import json
import re

from bank_report_import import invoice_credit_description


class OFXImport:
    MAX_ROWS = 2000
    POSTED = re.compile(
        r'[0-9]{8}(?:(?:[01][0-9]|2[0-3])[0-5][0-9][0-5][0-9](?:\.[0-9]+)?)?'
        r'(?:[ \t]*\[(?P<offset>[+-]?[0-9]{1,2}(?:\.[0-9]{1,2})?)'
        r'(?::[^\[\]\r\n:]{1,16})?\])?'
    )
    CURRENCY_TAG = re.compile(r'</?CURRENCY\s*>', re.I)
    CURRENCY = re.compile(r'<CURRENCY\s*>(.*?)</CURRENCY\s*>', re.I | re.S)
    RESPONSE = re.compile(r'<(SONRS|STMTTRNRS|CCSTMTTRNRS)\s*>(.*?)</\1\s*>', re.I | re.S)
    RESPONSE_STATUS = re.compile(r'<STATUS\s*>(.*?)</STATUS\s*>', re.I | re.S)
    STATEMENT_BODY = re.compile(r'<(?:BANKTRANLISTP?|STMTTRNP?)\s*>', re.I)
    PENDING_LIST = re.compile(r'<BANKTRANLISTP\s*>(.*?)</BANKTRANLISTP\s*>',re.I|re.S)
    PENDING_LIST_TAG = re.compile(r'</?BANKTRANLISTP\s*>',re.I)
    PENDING_TAG = re.compile(r'</?STMTTRNP\s*>',re.I)
    BANK_NAMES = {'001': 'Banco do Brasil', '033': 'Santander', '077': 'Inter',
                  '079': 'PicPay', '081': 'PagBank', '104': 'Caixa',
                  '208': 'BTG Pactual', '237': 'Bradesco', '260': 'Nubank',
                  '290': 'PagBank', '323': 'Mercado Pago', '380': 'PicPay',
                  '336': 'C6 Bank', '341': 'Itaú', '348': 'Banco XP', '102': 'XP Investimentos',
                  '748': 'Sicredi', '756': 'Sicoob'}

    @staticmethod
    def field(block, name):
        values = re.findall(r'<'+name+r'\s*>\s*([^<]*)', block, re.I)
        if len(values) > 1:
            raise ValueError('OFX: campo repetido '+name+'.')
        value = unescape(values[0].strip()) if values else ''
        if len(value) > 2048:
            raise ValueError('OFX: campo excessivamente longo.')
        return value

    @classmethod
    def statement_issue(cls, chunk):
        replaces = cls.field(chunk, 'CORRECTFITID')
        action = cls.field(chunk, 'CORRECTACTION').upper()
        if replaces or action:
            if replaces and action == 'REPLACE':
                return 'OFX: o banco enviou uma substituição. Confira o lançamento original no extrato antes de corrigi-lo.'
            if replaces and action == 'DELETE':
                return 'OFX: o banco enviou uma exclusão. Confira o lançamento original no extrato antes de excluí-lo.'
            return 'OFX: a correção bancária está incompleta. Confira o lançamento com o banco.'
        tags = cls.CURRENCY_TAG.findall(chunk)
        if tags:
            currencies = cls.CURRENCY.findall(chunk)
            if len(tags) != 2 or len(currencies) != 1 or cls.field(currencies[0], 'CURSYM').upper() != 'BRL':
                return 'OFX: este valor não está identificado em BRL. Exporte a operação convertida em reais.'
        return None

    @staticmethod
    def existing_aliases(db, records):
        from import_record_state import active_sql
        active = active_sql(db, 'import_records')
        # Look up old spellings without rewriting the identifiers stored in backups.
        by_source = {}
        for record in records:
            for source, alias in record.get('_ofx_identifier_aliases', ()):
                by_source.setdefault(source, {})[alias] = record['_ofx_external']
        found = set()
        for source, aliases in by_source.items():
            found.update(aliases[alias] for alias, in db.execute(f'''
                SELECT external_id FROM import_records
                WHERE source=? AND external_id IN (SELECT value FROM json_each(?)) AND {active}
            ''', (source, json.dumps(list(aliases)))))
        return found

    @classmethod
    def read(cls, raw):
        try:
            text = raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
        except UnicodeError:
            header = raw[:1024].decode('ascii', errors='ignore').upper()
            encoding = ('cp1252' if re.search(r'CHARSET\s*:\s*1252\b|ENCODING=["\']WINDOWS-1252["\']', header)
                        else 'iso8859-1' if re.search(r'CHARSET\s*:\s*(?:8859-1|ISO-8859-1)\b|ENCODING=["\']ISO-8859-1["\']', header)
                        else None)
            if not encoding:
                raise ValueError('OFX: codificação não reconhecida; use UTF-8 ou o cabeçalho original do banco.') from None
            try:
                text = raw.decode(encoding)
            except UnicodeError:
                raise ValueError('OFX: caracteres incompatíveis com a codificação informada.') from None
        if '\x00' in text or re.search(r'<!\s*(?:DOCTYPE|ENTITY)', text, re.I):
            raise ValueError('OFX: conteúdo binário ou entidades externas não permitidos.')
        if not re.search(r'<OFX\s*>', text, re.I) or not re.search(r'</OFX\s*>\s*$', text, re.I):
            raise ValueError('OFX: documento incompleto.')
        for _, response in cls.RESPONSE.findall(text):
            header = re.split(r'<(?:STMTRS|CCSTMTRS)\s*>', response, maxsplit=1, flags=re.I)[0]
            if any(cls.field(status, 'SEVERITY').upper() == 'ERROR' for status in cls.RESPONSE_STATUS.findall(header)):
                raise ValueError('OFX: o banco indicou falha ao emitir o extrato. Exporte um novo arquivo.')
        # One statement/account per review avoids assigning transactions to the wrong bank.
        if len(re.findall(r'<(?:STMTRS|CCSTMTRS)\s*>',text,re.I))!=1:
            raise ValueError('OFX: selecione um arquivo com um único extrato/conta.')
        statements = re.findall(r'<(STMTRS|CCSTMTRS)\s*>(.*?)</\1\s*>', text, re.I | re.S)
        if len(statements) != 1:
            raise ValueError('OFX: selecione um arquivo com um único extrato/conta.')
        statement_type, block = statements[0]
        card_statement = statement_type.upper() == 'CCSTMTRS'
        header = cls.STATEMENT_BODY.split(block, maxsplit=1)[0]
        currency = cls.field(header, 'CURDEF').upper()
        if currency != 'BRL':
            raise ValueError('OFX: somente valores em BRL são aceitos; nenhuma conversão de moeda é feita.')
        origins=re.findall(r'<(BANKACCTFROM|CCACCTFROM)\s*>(.*?)</\1\s*>',header,re.I|re.S)
        if len(origins)!=1:raise ValueError('OFX: conta de origem ausente ou ambígua.')
        if (origins[0][0].upper()=='CCACCTFROM') != card_statement:
            raise ValueError('OFX: o tipo de conta não corresponde ao tipo de extrato.')
        if re.search(r'<(?:BANKACCTFROM|CCACCTFROM|CURDEF)\s*>',block[len(header):],re.I):
            raise ValueError('OFX: conta de origem ou moeda repetida fora do cabeçalho do extrato.')
        origin=origins[0][1]
        account = cls.field(origin, 'ACCTID')
        if not account:
            raise ValueError('OFX: identificação da conta ausente.')
        bank_id = cls.field(origin,'BANKID')
        bank_code = str(int(bank_id)).zfill(3) if re.fullmatch(r'0?[0-9]{1,3}', bank_id) else ''
        bank = cls.BANK_NAMES.get(bank_code)
        origin_fields = (cls.field(origin,'BRANCHID'), account, currency, statement_type.upper())
        def origin_hash(code):
            return sha256('\0'.join((code,*origin_fields)).encode()).hexdigest()
        scope = origin_hash(bank_id)
        source = 'OFX:'+scope[:48]
        alternate_scopes = ()
        if bank:
            digits = str(int(bank_code))
            spellings = {digits.zfill(width) for width in range(len(digits),5)}
            alternate_scopes = tuple(origin_hash(code) for code in sorted(spellings-{bank_id}))
        pending_lists=list(cls.PENDING_LIST.finditer(block))
        settled_block=cls.PENDING_LIST.sub('',block)
        if (len(pending_lists)>1 or len(cls.PENDING_LIST_TAG.findall(block))!=2*len(pending_lists)
                or cls.PENDING_TAG.search(settled_block)
                or any(re.search(r'</?(?:BANKTRANLIST|STMTTRN)\s*>',item[1],re.I) for item in pending_lists)):
            raise ValueError('OFX: a lista de pendências está misturada aos lançamentos efetivados. Exporte um novo arquivo.')
        if pending_lists:
            prefix=block[:pending_lists[0].start()]
            boundaries={name.upper():not close for close,name in re.findall(r'<(/?)(BANKTRANLIST|STMTTRN)\s*>',prefix,re.I)}
            if any(boundaries.values()):
                raise ValueError('OFX: a lista de pendências está dentro da lista de lançamentos efetivados.')
        transaction_list = re.compile(r'<BANKTRANLIST\s*>(.*?)</BANKTRANLIST\s*>',re.I|re.S)
        lists = transaction_list.findall(settled_block)
        if (len(re.findall(r'</?BANKTRANLIST\s*>',settled_block,re.I)) != len(lists) * 2
                or len(lists)>1 or lists and re.search(r'</?STMTTRN\s*>',transaction_list.sub('',settled_block),re.I)):
            raise ValueError('OFX: confira a estrutura da lista de lançamentos e envie um único extrato.')
        ledger = lists[0] if lists else settled_block
        chunks=[];opened=None
        for tag in re.finditer(r'</?STMTTRN\s*>',ledger,re.I):
            if tag.group().startswith('</'):
                if opened is None:raise ValueError('OFX: estrutura de lançamento inválida.')
                chunks.append(ledger[opened:tag.start()]);opened=None
                if len(chunks)>cls.MAX_ROWS:raise ValueError('OFX: limite de 2.000 lançamentos.')
            else:
                if opened is not None:raise ValueError('OFX: lançamentos não podem estar aninhados.')
                opened=tag.end()
        if opened is not None:
            raise ValueError('OFX: o último lançamento está incompleto.')
        if not chunks:
            if pending_lists:
                raise ValueError('OFX sem lançamentos efetivados. O arquivo contém uma seção de pendências.')
            raise ValueError('OFX sem lançamentos. Confira o período exportado.')
        records=[]
        for line, chunk in enumerate(chunks, 2):
            issues = {}
            stamp=cls.field(chunk,'DTPOSTED')
            try:
                posted = cls.POSTED.fullmatch(stamp)
                if not posted or (posted['offset'] is not None and abs(Decimal(posted['offset'])) > 12):
                    raise ValueError()
                day=date(int(stamp[:4]),int(stamp[4:6]),int(stamp[6:8])).isoformat()
            except ValueError:
                day=stamp[:10]
                issues['data'] = 'Data de lançamento inválida no OFX. Corrija a data na prévia.'
            raw_amount=cls.field(chunk,'TRNAMT')
            try:
                if not re.fullmatch(r'[+-]?[0-9]+(?:\.[0-9]+)?',raw_amount):raise InvalidOperation()
                original=Decimal(raw_amount)
                amount=original.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
                if abs(amount)>Decimal('999999999.99'):raise InvalidOperation()
                kind='despesa' if amount<0 else 'receita';value=format(abs(amount),'.2f')
                rounded = original != amount
            except InvalidOperation:
                kind='';value=raw_amount
                rounded = False
                issues['valor'] = 'Valor inválido no OFX. Corrija o valor e confira o tipo na prévia.'
            fitid=cls.field(chunk,'FITID')
            external='ofx:'+sha256((scope+'\0'+fitid).encode()).hexdigest() if fitid else ''
            name=' '.join(cls.field(chunk,'NAME').split())
            memo=' '.join(cls.field(chunk,'MEMO').split())
            full_description=' - '.join(dict.fromkeys(v for v in (name,memo) if v));description=full_description[:160]
            record=dict(data=day,tipo=kind,conta='',descricao=description,valor=value,
                        id_externo=external,estado='confirmado',registro='realizado',
                        _ofx_source=source,_ofx_external=external,_identified_bank=bank)
            if issue := cls.statement_issue(chunk):
                record['_ofx_statement_issue'] = issue
            if fitid and alternate_scopes:
                record['_ofx_identifier_aliases']=[
                    ('OFX:'+alternate[:48], 'ofx:'+sha256((alternate+'\0'+fitid).encode()).hexdigest())
                    for alternate in alternate_scopes
                ]
            if card_statement:
                record['_signed_profile']='invoice'
                if kind=='receita':
                    record['_invoice_non_purchase']=True
            else:
                record['_signed_profile']='statement'
            bank_notice = f'Banco identificado no OFX: {bank}.' if bank else 'Banco não identificado no OFX.'
            choice = ' Selecione o cartão e o mês da fatura.' if card_statement else ' Selecione a conta correspondente.'
            record['_sheet_notices']=[bank_notice+choice]
            if len(full_description)>160:record['_sheet_notices'].append('Descrição reduzida a 160 caracteres; o arquivo original não é alterado.')
            transaction_type=cls.field(chunk,'TRNTYPE').upper()
            if transaction_type=='HOLD':
                record.setdefault('_ofx_statement_issue',
                                  'OFX: reserva pendente identificada na lista de efetivados. Aguarde a liquidação bancária.')
            expected={'CREDIT':'receita','DEBIT':'despesa'}.get(transaction_type)
            if expected and kind and expected!=kind:
                record['_sheet_notices'].append('OFX: o tipo informado diverge do sinal do valor. Confira a natureza na prévia.')
            if card_statement and (transaction_type in ('XFER','PAYMENT')
                                   or any(invoice_credit_description(text) for text in (name,memo))):
                record['_invoice_non_purchase']=True
            elif transaction_type=='XFER':
                record['tipo']='transferencia'
                record['_ofx_incoming_transfer']=kind!='despesa'
                record['_sheet_notices'].append('OFX: transferência identificada; confira explicitamente as contas de origem e destino.')
            if not fitid:record['_sheet_notices'].append('OFX sem FITID: confira possíveis duplicatas antes de confirmar.')
            if rounded:record['_sheet_notices'].append('Valor OFX arredondado aos centavos.')
            if issues:record['_ofx_invalid_fields']=issues
            records.append((line,record))
        if pending_lists and cls.PENDING_TAG.search(pending_lists[0][1]):
            records[0][1]['_sheet_notices'].append('OFX: pendências bancárias ficaram fora da importação.')
        return records
