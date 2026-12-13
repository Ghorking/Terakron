"""Confirmed column meanings for previously unrecognized tabular imports."""
from collections import Counter
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from itertools import islice
import json
import re
import unicodedata

ROLES = (
    ('data','Data da operação'),('descricao','Descrição'),('complemento','Descrição complementar'),
    ('valor','Valor da operação'),('debito','Débito / Saída'),('credito','Crédito / Entrada'),
    ('direcao','Entrada ou saída (D/C)'),('pessoa','Favorecido / Contato'),
    ('categoria','Categoria'),('subcategoria','Subcategoria'),
    ('meio','Forma de pagamento ou recebimento'),('saldo','Saldo'),
    ('documento','Documento / Identificador do banco'),('cartao','Portador do cartão'),
    ('parcela','Parcela atual / Total de parcelas'),('ignore','Ignorar'),
)
NATIVE_ROLES = {
    'statement': ('data','descricao','valor',None,None,'saldo','documento','direcao','ignore','ignore','ignore'),
    'invoice': ('data','descricao','valor','cartao','parcela','ignore'),
    'typed_invoice': ('data','descricao','valor',None,None,'direcao','categoria'),
    'signed_invoice': ('data','descricao','valor','cartao','parcela','categoria','ignore'),
    'typed_statement': ('data','descricao','valor',None,None,'direcao','categoria','saldo','ignore'),
    'signed_statement': ('data','descricao','valor',None,None,'saldo','documento','direcao','ignore'),
    'xp_statement': ('data','descricao','valor',None,None,'saldo','ignore','documento'),
    'bb_statement': ('data','descricao','valor',None,None,'complemento','direcao','documento','saldo','ignore'),
    'detailed_statement': ('data','descricao','valor',None,None,'saldo','documento','direcao','complemento','ignore'),
    'settlement_statement': ('data','descricao','valor',None,None,'ignore'),
    'bradesco_statement': ('data','descricao','documento','credito','debito','saldo'),
    'bradesco_invoice': ('data','descricao','ignore','valor'),
}
ALIASES = {
    'data':('data','date','datamovimento','datadaoperacao','datadacompra','datadomovimento','datadolancamento'),
    'descricao':('descricao','historico','lancamento','estabelecimento','description','title'),
    'complemento':('descricaocomplementar','historicocomplementar','detalhesdolancamento'),
    'valor':('valor','valorr','valoremr','amount','valordaoperacao','valoremreais'),
    'debito':('debito','debitosaidas','saidas','valordodebito','debitoemreais'),
    'credito':('credito','creditosentradas','entradas','valordocredito','creditoemreais'),
    'direcao':('dc','cd','tipolancamento'), 'pessoa':('contato','favorecido','beneficiario'),
    'categoria':('categoria',), 'subcategoria':('subcategoria',),
    'meio':('meio','formadepagamento','formaderecebimento','meiodepagamento','meioderecebimento'),
    'saldo':('saldo','saldor','saldoemreais'), 'documento':('documento','docto','nrdoc','numerododocumento'),
    'cartao':('portador','titular','portadordocartao'), 'parcela':('parcela','parcelas','parcelamento'),
}
HEADER_ROLES={name:role for role,names in ALIASES.items() for name in names}
NATIVE_OPTIONAL_ROLES={'pessoa','categoria','subcategoria','meio','complemento','ignore'}
INCOMPATIBLE_ROLES={'card':{'debito','credito','direcao','saldo'},'account':{'cartao','parcela'}}
CURRENCY_HEADINGS={'moeda','currency','codigodamoeda'}
FOREIGN_VALUE_HEADINGS={'valorus','valoremus','valorusd','valoremusd','valoreur','valoremeur',
                        'valoremdolares','valoremeuros','cotacao','exchangerate'}
STATUS_HEADINGS={'status','statusdolancamento','situacaodolancamento'}
SETTLED_STATUS={'realizado','efetivado','confirmado','conciliado','liquidado','pago','recebido','posted','settled'}


def key(value):
    text=unicodedata.normalize('NFKD',str(value or '')).casefold()
    return re.sub(r'[^a-z0-9]','',text)


def header_has_financial_roles(keys):
    meanings={HEADER_ROLES.get(name) for name in keys}
    return {'data','descricao'}<=meanings and ('valor' in meanings or {'debito','credito'}<=meanings)


def content_headers(rows):
    # Content can locate a table without deciding the meaning of a column.
    # A lone date/amount row can locate a table only at the end of the file.
    from bank_report_import import declared_cents, present
    from interchange_states import DATE_WITH_TIME
    possible=[]
    last=next((i for i in range(len(rows)-1,-1,-1) if any(present(value) for value in rows[i])),None)
    def is_date(value):
        if isinstance(value,date):
            return True
        if not isinstance(value,str):
            return False
        text=value.strip()
        return bool(re.fullmatch(r'(?:\d{1,2}/\d{1,2}/(?:\d{2}|\d{4})|\d{4}-\d{2}-\d{2})',text)
                    or DATE_WITH_TIME.fullmatch(text))
    def is_amount(value):
        if type(value) not in (int,float) and (not isinstance(value,str) or len(value)>80):
            return False
        try:
            declared_cents(value)
            return True
        except (TypeError,ValueError):
            return False
    for number,header in enumerate(rows[:24],1):
        names=[str(v or '').strip() for v in header]
        while names and not names[-1]:names.pop()
        if not 2<=len(names)<=27 or any(not n or not any(c.isalpha() for c in n) or is_date(n) for n in names):
            continue
        sample=rows[number:number+2]
        if number==last:
            sample=rows[number:number+1]
        elif len(sample)<2:
            continue
        if any(any(present(value) for value in row[len(names):]) for row in sample):
            continue
        sample=[list(row[:len(names)])+[None]*max(0,len(names)-len(row)) for row in sample]
        date_columns=[i for i in range(len(names)) if all(is_date(r[i]) for r in sample)]
        amount_columns=[
            i for i in range(len(names)) if i not in date_columns
            and all(is_amount(row[i]) or not str(row[i] if row[i] is not None else '').strip()
                    for row in sample)
        ]
        if date_columns and all(any(is_amount(row[i]) for i in amount_columns) for row in sample):
            possible.append((number,header))
    return possible


def card_signed_amount(value, direction):
    """Fatura: compra (D, Despesa) fica positiva e crédito (C, Receita) negativo, qualquer que seja o sinal do arquivo."""
    import bank_report_import
    if not bank_report_import.present(value) or not bank_report_import.present(direction):
        return value
    marker=bank_report_import.label(direction)
    if marker in bank_report_import.DEBIT_MARKERS:
        negative=False
    elif marker in bank_report_import.CREDIT_MARKERS:
        negative=True
    else:
        return value
    if isinstance(value,(int,float)) and not isinstance(value,bool):
        return -abs(value) if negative else abs(value)
    text=str(value).strip()
    bare=text.lstrip('-').strip()
    if bare.startswith('(') and bare.endswith(')'):
        bare=bare[1:-1].strip()
    if bare.endswith('-'):
        bare=bare[:-1].strip()
    return '-'+bare if negative else bare


@dataclass
class ImportColumns:
    raw: bytes
    rows: list
    header_line: int
    headers: list
    purpose: str
    native_records: object = None
    native_roles: object = None
    date_decoder: object = None

    @staticmethod
    def scan_profile(rows):
        import bank_report_import
        import bradesco_import
        table=bradesco_import.scan(rows)
        if table:
            line=table[0]
            kind,columns=bradesco_import.header(rows[line-1])
            return line,'Bradesco','bradesco_'+kind,columns,None
        return bank_report_import.scan(rows)

    @classmethod
    def recognized_extras(cls, data, prepared=None):
        """Ask about additional columns without replacing a native financial reader."""
        from file_imports import Imports
        import bank_report_import
        prepared = prepared if prepared is not None else Imports(None).prepare_preview(data)
        kinds = {row.get('_signed_profile') for _, row in prepared[1]}
        bradesco_statement=bool(prepared[1]) and all(
            row.get('_bank_split') and row.get('_identified_bank')=='Bradesco' for _,row in prepared[1])
        if not bradesco_statement and kinds not in ({'statement'}, {'invoice'}, {'xp_statement'}):
            return None
        if not str(data.get('filename','')).lower().endswith(('.csv','.xls','.xlsx')):
            return None
        try:
            table = cls.inspect(data,native=True)
        except ValueError as error:
            if str(error) == 'Envie uma única tabela para identificar suas colunas.':
                return None
            raise
        if table is None:
            return None
        profile = cls.scan_profile(table.rows[:24])
        if not profile or profile[0] != table.header_line:
            return None
        profile_kind=profile[2]
        row_kind='invoice' if profile_kind.endswith('invoice') else 'xp_statement' if profile_kind=='xp_statement' else 'statement'
        if profile_kind=='bradesco_statement':
            if not bradesco_statement:
                return None
        elif row_kind not in kinds:
            return None
        if profile_kind.endswith('invoice'):
            table.purpose = 'card'
        roles=NATIVE_ROLES[profile_kind]
        if profile_kind=='invoice' and profile[1]=='Fatura com categoria':
            roles=(*roles[:-1],'categoria')
        used = {index:role for index,role in zip(profile[3],roles) if index is not None and role is not None}
        # These markers belong to the bank reader's balance/context, not to a new field.
        for index,name in enumerate(table.headers):
            label=bank_report_import.label(name)
            balance_marker=(label in ('d/c','c/d') and index and
                            bank_report_import.label(table.headers[index-1]) in bank_report_import.BALANCE)
            if label in (*bank_report_import.AGENCY,'d/csaldo','c/dsaldo') or balance_marker:
                used.setdefault(index,'ignore')
            if profile_kind=='settlement_statement' and (label.endswith(('_amount','_currency'))
                    or label in ('exchange_rate','taxes','fee')):
                used.setdefault(index,'ignore')
            if label in bank_report_import.FOREIGN_VALUE_COLUMNS or (table.purpose == 'card'
                    and (label in bank_report_import.CARD_NUMBER or label in ('cartao','moeda'))):
                used.setdefault(index,'ignore')
            if profile[1]=='Itaú' and profile_kind=='invoice' and label in ('titularidade','tipodocartao'):
                used.setdefault(index,'ignore')
        extra = [index for index in range(len(table.headers)) if index not in used]
        source_lines={line for line,_ in prepared[1]}
        source_lines.update(record['_bradesco_detail_line'] for _,record in prepared[1] if record.get('_bradesco_detail_line'))
        if any(not 0<line<=len(table.rows) for line in source_lines):
            return None
        if profile_kind=='bradesco_invoice':
            from bradesco_import import header
            layouts={tuple((i,bank_report_import.label(cell)) for i,cell in enumerate(row)
                           if bank_report_import.present(cell))
                     for row in table.rows[table.header_line-1:max(source_lines)] if header(row)}
            if len(layouts)>1 and any(len(layout)>4 for layout in layouts):
                raise ValueError('A fatura do Bradesco muda as colunas entre portadores. Envie um arquivo com a mesma ordem de colunas.')
        if not extra or not any(
                index < len(table.rows[line-1]) and bank_report_import.present(table.rows[line-1][index])
                for line in source_lines for index in extra):
            return None
        table.native_records = prepared[1]
        table.native_roles = used
        return table

    @classmethod
    def inspect(cls, data, *, native=False, analyze_sheets=False):
        from file_imports import ImportFiles
        raw,suffix=ImportFiles.upload(data.get('filename'),data.get('content'))
        readers={'.csv':ImportFiles.csv_rows,'.xls':ImportFiles.xls_rows,'.xlsx':ImportFiles.xlsx_rows}
        if suffix not in readers:
            raise ValueError('A identificação de colunas está disponível para CSV e Excel.')
        metadata={'analyze_sheets':analyze_sheets}
        options={'table_metadata':metadata} if suffix!='.csv' else {}
        rows=list(islice(readers[suffix](raw,table_only=True,**options),10001))
        if len(rows)>10000:
            raise ValueError('O arquivo tem linhas demais. Exporte um período menor.')
        candidates=[(sum(key(v) in HEADER_ROLES for v in row),number,row)
                    for number,row in enumerate(rows[:24],1) if len(row)>=2]
        if native:
            profile=cls.scan_profile(rows[:24])
            if not profile or profile[2] not in NATIVE_ROLES:
                return None
            line=profile[0]
            header=rows[line-1]
        elif candidates and max(item[0] for item in candidates)>=2:
            _,line,header=max(candidates,key=lambda item:(item[0],-item[1]))
        else:
            possible=content_headers(rows)
            if len(possible)!=1:
                raise ValueError('Não identifiquei uma única linha de cabeçalho. Use uma tabela com os nomes das colunas antes dos lançamentos.')
            line,header=possible[0]
        headers=[str(value or '').strip() for value in header]
        while headers and not headers[-1]:
            headers.pop()
        if len(headers)>27:
            raise ValueError('A tabela tem mais de 27 colunas.')
        purpose='card' if data.get('import_profile','').startswith('card-') else 'account'
        table=cls(raw,rows,line,headers,purpose,date_decoder=metadata.get('date_decoder'))
        if not native:
            split_roles=ImportFiles.bank_split_headers(headers,allow_extras=True)
            if split_roles and 'descricao' in split_roles:
                if purpose=='card':
                    raise ValueError('O arquivo contém um extrato com Débito e Crédito. Selecione Conta corrente para importar.')
                table.native_roles={index:role for index,role in enumerate(split_roles) if role is not None}
        return table

    @property
    def signature(self):
        return sha256(json.dumps([self.purpose,[key(v) for v in self.headers]],ensure_ascii=True).encode()).hexdigest()

    def proposal(self, *, analyze_samples=False):
        from bank_report_import import BALANCE, decode_day, label, present
        from interchange_states import day as import_day
        meanings=[HEADER_ROLES.get(key(value),'') for value in self.headers]
        native_roles = self.native_roles or {}
        for index,role in enumerate(meanings):
            if (self.native_records is not None and role not in NATIVE_OPTIONAL_ROLES
                    or role in INCOMPATIBLE_ROLES[self.purpose]):
                meanings[index]=''
            if index and label(self.headers[index]) in ('d/c','c/d') and label(self.headers[index-1]) in BALANCE:
                meanings[index]='ignore'
            if self.native_records is None and key(self.headers[index]) in CURRENCY_HEADINGS:
                meanings[index]='ignore'
            if key(self.headers[index]) in STATUS_HEADINGS:
                meanings[index]='ignore'
        for index,role in native_roles.items():
            meanings[index]=role
        if self.native_records is None:
            # 1.0089 r22 (P_IMPORT_SINAL_MDW_CARTAO_01): Tipo, Data efetiva e Valor efetivo do padrão MDW.
            from import_mdw_hints import apply as mdw_hints
            mdw_hints(self.headers,self.rows[self.header_line:],meanings)
        if analyze_samples and self.native_records is None and 'data' not in meanings:
            sample=[row for row in self.rows[self.header_line:self.header_line+12]
                    if any(present(value) for value in row)]
            if len(sample)>=2:
                date_columns=[index for index,role in enumerate(meanings) if not role
                              and all(index<len(row) and isinstance(row[index],date) for row in sample)]
                if len(date_columns)==1:
                    meanings[date_columns[0]]='data'
        if 'valor' in meanings and {'debito','credito'}.intersection(meanings):
            for index,role in enumerate(meanings):
                if index not in native_roles and role in ('valor','debito','credito'):
                    meanings[index]=''
        counts=Counter(meanings)
        columns=[]
        for index,name in enumerate(self.headers):
            samples=[]
            role=meanings[index]
            for row in self.rows[self.header_line:self.header_line+12]:
                value=row[index] if index<len(row) else None
                if value is None or str(value).strip()=='':
                    continue
                text=value.strftime('%d/%m/%Y') if isinstance(value,date) else str(value)
                if role=='data' and counts[role]==1:
                    try:
                        day=import_day(decode_day(value,None,self.date_decoder),'a data do lançamento')
                        if day:
                            text=date.fromisoformat(day).strftime('%d/%m/%Y')
                    except ValueError:
                        pass
                if text not in samples:
                    samples.append(text[:100])
                if len(samples)==3:
                    break
            if not name and not any(index<len(row) and present(row[index]) for row in self.rows[self.header_line:]):
                role='ignore'
            suggested=role if role in ('ignore','complemento') or counts[role]==1 else ''
            columns.append(dict(index=index,name=name or f'Coluna {index+1}',samples=samples,
                                suggested=native_roles.get(index,suggested)))
        return dict(column_mapping_required=True,signature=self.signature,columns=columns,roles=ROLES)

    def validate_mapping(self, mapping):
        if (not isinstance(mapping,list) or len(mapping)!=len(self.headers)
                or any(not isinstance(role,str) or role not in dict(ROLES) for role in mapping)):
            raise ValueError('Escolha o significado ou Ignorar para todas as colunas.')
        if any(role!='ignore' and key(name) in STATUS_HEADINGS for role,name in zip(mapping,self.headers)):
            raise ValueError('A coluna Status é usada para conferência. Escolha Ignorar para ela no mapeamento do lançamento.')
        if self.native_roles is not None:
            if any(mapping[index] != role for index,role in self.native_roles.items()):
                raise ValueError('Mantenha os campos financeiros reconhecidos. Identifique ou ignore apenas as colunas adicionais.')
        if self.native_records is not None:
            if any(role not in NATIVE_OPTIONAL_ROLES or (role != 'ignore' and role in self.native_roles.values())
                   for index,role in enumerate(mapping) if index not in self.native_roles):
                raise ValueError('A coluna adicional pode complementar a descrição, o contato, a categoria ou a forma de pagamento, ou ser ignorada.')
        counts=Counter(role for role in mapping if role not in ('ignore','complemento'))
        if any(count>1 for count in counts.values()):
            raise ValueError('Escolha uma única coluna para cada informação. Use Descrição complementar ou Ignorar nas demais.')
        positions={role:index for index,role in enumerate(mapping) if role not in ('ignore','complemento')}
        if self.native_records is not None:
            return positions
        # 1.0089 r22 (P_IMPORT_SINAL_MDW_CARTAO_01): na fatura, Tipo (D/C, Despesa/Receita) acompanha a coluna Valor.
        allowed={'direcao'} if 'valor' in positions else set()
        if self.purpose=='card' and (INCOMPATIBLE_ROLES['card']-allowed)&positions.keys():
            raise ValueError('O mapeamento de fatura usa uma coluna Valor com sinal. Colunas Débito, Crédito, Tipo e Saldo exigem um formato de fatura reconhecido.')
        if self.purpose=='account' and INCOMPATIBLE_ROLES['account']&positions.keys():
            raise ValueError('Portador e Parcela são campos de fatura. Confira o tipo de documento ou escolha Ignorar para essas colunas.')
        if not {'data','descricao'}<=positions.keys() or not (
                'valor' in positions or self.purpose=='account' and {'debito','credito'}<=positions.keys()):
            raise ValueError('Identifique Data, Descrição e Valor, ou Data, Descrição, Débito e Crédito para conta corrente.')
        if 'valor' in positions and {'debito','credito'}&positions.keys():
            raise ValueError('Escolha Valor ou as colunas Débito e Crédito, para não contar o mesmo valor duas vezes.')
        if any(role!='ignore' and key(name) in CURRENCY_HEADINGS for role,name in zip(mapping,self.headers)):
            raise ValueError('A coluna Moeda é usada para conferência. Escolha Ignorar para ela no mapeamento do lançamento.')
        for role in ('valor','debito','credito','saldo'):
            if role in positions and key(self.headers[positions[role]]) in FOREIGN_VALUE_HEADINGS:
                raise ValueError('Escolha a coluna com valores em reais. Valores em outra moeda ou de cotação não podem ser importados como lançamentos.')
        return positions

    def check_source_status(self, records):
        from bank_report_import import present
        status_indexes=[i for i,name in enumerate(self.headers) if key(name) in STATUS_HEADINGS]
        for index in status_indexes:
            observed=[]
            for line,record in records:
                row=self.rows[line-1]
                value=row[index] if index<len(row) else None
                detail_line=record.get('_bradesco_detail_line')
                if not present(value) and detail_line:
                    detail=self.rows[detail_line-1]
                    value=detail[index] if index<len(detail) else None
                observed.append((record,value))
            if any(present(value) for _,value in observed):
                for record,value in observed:
                    if key(value) not in SETTLED_STATUS:
                        record['_bank_status_issue']='O Status do arquivo não confirma um lançamento efetivado. Confira o registro no banco.'
        if any(record.get('_bank_status_issue') for _,record in records):
            needs_balance_notice=False
            for _,record in records:
                notices=record.get('_sheet_notices',[])
                kept=[note for note in notices if not re.search(
                    r'saldos declarados do extrato|total declarado da fatura|total da fatura fecha',note,re.I)]
                needs_balance_notice|=len(kept)!=len(notices)
                notices[:]=kept
            if needs_balance_notice:
                subject='o total declarado da fatura' if self.purpose=='card' else 'os saldos declarados do extrato'
                records[0][1]['_sheet_notices'].append(f'Não foi possível conferir {subject}. Há linhas sem confirmação de efetivação.')

    def prepare(self, mapping):
        from file_imports import ImportFiles
        import bank_report_import
        positions=self.validate_mapping(mapping)
        if self.native_records is not None:
            return self.prepare_native(mapping)
        prepared_rows=[]
        source={}
        split_records={}
        header_keys=[key(value) for value in self.headers]
        day_index=positions['data']
        description_index=positions['descricao']
        for line,row in enumerate(self.rows[self.header_line:],self.header_line+1):
            row=list(row)
            day=row[day_index] if day_index<len(row) else None
            description=row[description_index] if description_index<len(row) else None
            populated=[value for value in row if bank_report_import.present(value)]
            if len(populated)==1 and re.fullmatch(
                    r'(?:p[aá]gina\s+\d+\s*(?:de|/)\s*\d+|fim (?:do extrato|da fatura))',
                    str(populated[0]).strip(),re.I):
                prepared_rows.append([])
                continue
            if (bank_report_import.label(day) in bank_report_import.FUTURE
                    or not bank_report_import.present(day) and bank_report_import.label(description) in bank_report_import.FUTURE
                    or len(populated)==1 and bank_report_import.label(populated[0]) in bank_report_import.FUTURE):
                break
            if any(bank_report_import.present(value) for value in row[len(mapping):]):
                raise ValueError(f'Linha {line}: há dados sem cabeçalho. Confira o arquivo.')
            row=row[:len(mapping)]+[None]*max(0,len(mapping)-len(row))
            if self.purpose=='card' and 'direcao' in positions and 'valor' in positions:
                row[positions['valor']]=card_signed_amount(row[positions['valor']],row[positions['direcao']])
            if any(isinstance(value,str) and len(value)>2048 for value in row):
                raise ValueError(f'Linha {line}: texto excessivo.')
            if all(value is None or isinstance(value,str) for value in row):
                row_keys=[key(value) for value in row]
                if row_keys==header_keys:
                    raise ValueError(f'Linha {line}: o cabeçalho se repete. Separe as tabelas antes de importar.')
                if header_has_financial_roles(row_keys):
                    raise ValueError(f'Linha {line}: há outro cabeçalho financeiro. Separe as tabelas antes de importar.')
            descriptions=[str(row[i]).strip() for i,role in enumerate(mapping)
                          if role in ('descricao','complemento') and row[i] is not None and str(row[i]).strip()]
            row[positions['descricao']]=' - '.join(descriptions)
            if 'valor' not in positions:
                debit,credit=(row[positions[role]] for role in ('debito','credito'))
                split=ImportFiles.bank_split_row(dict(data=row[positions['data']],descricao=row[positions['descricao']],
                    debito=debit,credito=credit),line)
                if split['valor'] and 'direcao' in positions:
                    direction=row[positions['direcao']]
                    markers=(bank_report_import.DEBIT_MARKERS if split['tipo']=='despesa'
                             else bank_report_import.CREDIT_MARKERS)
                    if bank_report_import.present(direction) and bank_report_import.label(direction) not in markers:
                        split.update(tipo='',_sheet_error_field='kind',
                                     _sheet_error='O indicador de natureza é desconhecido ou diverge da coluna de débito ou crédito.')
                split_records[line]=split
                if split['valor'] and not split.get('_sheet_error'):
                    row.append(('-' if split['tipo']=='despesa' else '')+split['valor'])
                else:
                    # Keep malformed monetary rows visible even without a date.
                    has_amount=any(bank_report_import.present(value) for value in (debit,credit))
                    row.append('valor inválido' if has_amount else None)
            source[line]=row
            prepared_rows.append(row)
        amount=positions.get('valor',len(mapping))
        cols=(positions['data'],positions['descricao'],amount,positions.get('cartao'),positions.get('parcela'))
        if self.purpose=='account':
            cols+=(positions.get('saldo'),positions.get('documento'))
            if 'direcao' in positions and 'valor' in positions:
                cols+=(positions['direcao'],)
        profile=(self.header_line,'Mapeamento confirmado','invoice' if self.purpose=='card' else 'statement',cols,None)
        records=list(ImportFiles.native_bank_rows(prepared_rows,profile,self.date_decoder))[1:]
        if len(records)>ImportFiles.MAX_ROWS:
            raise ValueError('Limite de 2.000 lançamentos por arquivo.')
        if not records:
            raise ValueError('O arquivo não contém lançamentos para importar.')
        self.check_source_status(records)
        currency_indexes=[index for index,name in enumerate(self.headers) if key(name) in CURRENCY_HEADINGS]
        active_currencies=[index for index in currency_indexes
                           if any(bank_report_import.present(source[line][index]) for line,_ in records)]
        if len(active_currencies)>1:
            raise ValueError('O arquivo tem mais de uma coluna de moeda preenchida. Use uma exportação que identifique o valor em reais.')
        for line,record in records:
            if active_currencies and bank_report_import.label(source[line][active_currencies[0]]) not in bank_report_import.BRL_LABELS:
                raise ValueError(f'Linha {line}: a coluna Moeda precisa identificar valores em reais.')
            if line in split_records:
                split=split_records[line]
                record['_bank_split']=True
                if not split['valor'] or split.get('_sheet_error'):
                    record['tipo']=split['tipo']
                    record['valor']=split['valor']
                    if split.get('_sheet_error'):
                        record.update(_sheet_error=split['_sheet_error'],_sheet_error_field=split['_sheet_error_field'])
                    record['_sheet_notices']=[
                        notice for notice in record['_sheet_notices']
                        if not notice.startswith('Valor ilegível no arquivo.')
                    ]
                record['_sheet_notices'].extend(split['_sheet_notices'])
            for role in ('pessoa','categoria','subcategoria','meio'):
                if role in positions:
                    record[role]=source[line][positions[role]]
            if 'documento' in positions:
                bank_report_import.add_document_reference(record,source[line][positions['documento']])
            record['_sheet_notices'].append('Colunas identificadas pelo usuário. Confira a interpretação antes de importar.')
        return self.raw,records

    def prepare_native(self, mapping):
        from copy import deepcopy
        from bank_report_import import present
        additions = [(i,role) for i,role in enumerate(mapping) if i not in self.native_roles]
        records = deepcopy(self.native_records)
        self.check_source_status(records)
        for line,record in records:
            row = self.rows[line-1]
            if any(present(value) for value in row[len(mapping):]):
                raise ValueError(f'Linha {line}: há dados sem cabeçalho. Confira o arquivo.')
            detail_line=record.get('_bradesco_detail_line')
            detail_row=self.rows[detail_line-1] if detail_line else ()
            if any(present(value) for value in detail_row[len(mapping):]):
                raise ValueError(f'Linha {detail_line}: há dados sem cabeçalho. Confira o arquivo.')
            for index,role in additions:
                value = row[index] if index<len(row) else None
                if not present(value) and index<len(detail_row):
                    value=detail_row[index]
                if isinstance(value,str) and len(value)>2048:
                    raise ValueError(f'Linha {line}: texto excessivo.')
                if role=='complemento' and value is not None and str(value).strip():
                    record['descricao'] = ' - '.join((str(record.get('descricao') or ''),str(value).strip()))
                elif role not in ('ignore','complemento') and present(value):
                    record[role] = value
            notice = ('Colunas adicionais identificadas pelo usuário; interpretação financeira da fatura preservada.'
                      if self.purpose == 'card' else
                      'Colunas adicionais identificadas pelo usuário; interpretação financeira do extrato preservada.')
            record['_sheet_notices'].append(notice)
        return self.raw,records

    @staticmethod
    def saved(db, actor, signature):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_column_profiles'").fetchone():
            return None
        row=db.execute('SELECT mapping FROM import_column_profiles WHERE actor_id=? AND signature=?',(actor,signature)).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def save(db, actor, signature, mapping):
        db.execute('CREATE TABLE IF NOT EXISTS import_column_profiles(actor_id INTEGER NOT NULL,signature TEXT NOT NULL,mapping TEXT NOT NULL,PRIMARY KEY(actor_id,signature))')
        db.execute('INSERT INTO import_column_profiles(actor_id,signature,mapping) VALUES(?,?,?) ON CONFLICT(actor_id,signature) DO UPDATE SET mapping=excluded.mapping',
                   (actor,signature,json.dumps(mapping,ensure_ascii=True)))
