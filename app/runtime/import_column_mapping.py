"""Confirmed column meanings for previously unrecognized tabular imports."""
from collections import Counter, defaultdict
from import_native_columns import header_has_financial_roles
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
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
INVOICE_MONTH_ROLE=('mes_fatura','Mês da fatura')
INVOICE_MONTH_HEADERS={'mesdafatura','mesfatura','competenciadafatura','mesprevisto','vencfatura','vencimentodafatura'}
INVOICE_CENTS_HEADERS={'vlcentavos','valoremcentavos','valorcentavos'}
INVOICE_RECONCILIATION_FIELDS={'datafatura':'data','descricaofatura':'descricao','valorfatura':'valor'}
INVOICE_RECONCILIATION_AUX={'datacontabil','descricaocontabil','valorcontabil','diferenca','status'}
ALIASES = {
    'data':('data','date','datamovimento','datadaoperacao','datadacompra','dt'),
    'descricao':('descricao','historico','lancamento','estabelecimento','estabelecimentocidade','description','title','descr'),
    'valor':('valor','valorr','amount','valordaoperacao'),
    'debito':('debito','debitor','debitosaidas','saidas','valoresdescontados'), 'credito':('credito','creditor','creditosentradas','entradas','valoresrecebidos'),
    'direcao':('dc','cd','tipolancamento','tipodelancamento'), 'pessoa':('contato','favorecido','beneficiario'),
    'categoria':('categoria',), 'subcategoria':('subcategoria',),
    'meio':('meio','formadepagamento','formaderecebimento'),
    'saldo':('saldo','saldor'), 'documento':('documento','docto','nrdoc','nodocumento','ndocumento'),
    'cartao':('portador','titular'), 'parcela':('parcela','parcelas','parcelamento'),
}
CARD_IDENTITY = {
    'cartao': (('nome','portador','nomedoportador'), 'Portador do cartão'),
    'cartao_tipo': (('tipodocartao',), 'Tipo do cartão'),
    'cartao_final': (('numerodocartao','finaldocartao'), 'Final do cartão'),
}


def key(value):
    text=unicodedata.normalize('NFKD',str(value or '')).casefold()
    return re.sub(r'[^a-z0-9]','',text)


def content_headers(rows):
    # Content can locate a table without deciding the meaning of a column.
    # A lone date/amount row can locate a table only at the end of the file.
    from bank_report_import import declared_cents, present
    from interchange_states import DATE_WITH_TIME, named_month_day
    possible=[]
    last=next((i for i in range(len(rows)-1,-1,-1) if any(present(value) for value in rows[i])),None)
    def is_date(value):
        if isinstance(value,date):
            return True
        if not isinstance(value,str):
            return False
        text=value.strip()
        return bool(re.fullmatch(r'(?:\d{1,2}/\d{1,2}/(?:\d{2}|\d{4})|\d{4}-\d{2}-\d{2})',text)
                    or DATE_WITH_TIME.fullmatch(text) or named_month_day(text))
    def is_amount(value):
        if type(value) not in (int,float) and (not isinstance(value,str) or len(value)>80):
            return False
        try:
            declared_cents(value)
            return True
        except (TypeError,ValueError):
            return False
    for number,header in enumerate(rows[:100],1):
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


def infer_invoice_columns(rows):
    from bank_report_import import declared_cents, present
    from interchange_states import day

    candidates=defaultdict(list)
    previous=None
    for index,row in enumerate(rows[:100]):
        cells=[(column,value) for column,value in enumerate(row) if present(value)]
        kinds={}
        if len(cells)==3 and cells[-1][0]<27:
            for column,value in cells:
                if isinstance(value,(date,str)):
                    try:
                        day(value,'data',True)
                    except ValueError:
                        pass
                    else:
                        kinds[column]='Data'
                        continue
                try:
                    declared_cents(value)
                except (TypeError,ValueError):
                    if isinstance(value,str) and any(c.isalpha() for c in value):
                        kinds[column]='Descrição'
                else:
                    kinds[column]='Valor (R$)'
        if set(kinds.values())!={'Data','Descrição','Valor (R$)'}:
            previous=None
            continue
        layout=tuple(kinds.items())
        if previous==layout:
            candidates[layout].append(index-1)
        previous=layout
    if len(candidates)!=1:
        return None
    layout,starts=next(iter(candidates.items()))
    headers=['']*(layout[-1][0]+1)
    for column,heading in layout:
        headers[column]=heading
    return starts[0],headers


def mapped_invoice_holder(row):
    from bradesco_import import invoice_holder
    heading=str(row[0]).strip() if row else ''
    leading=re.fullmatch(r'cart[aã]o\s+final\s+(\d{4})\s*[-–]\s*(.+)',heading,re.I)
    if leading:
        return leading[2],leading[1]
    trailing=re.fullmatch(r'portador:\s*(.+?)\s+cart[aã]o\s+final\s+(\d{4})',heading,re.I)
    return (trailing[1],trailing[2]) if trailing else invoice_holder(row)


class SheetChoice(ValueError):
    def __init__(self, names):
        super().__init__('Escolha a aba que deseja importar.')
        self.names=names


class TableChoice(ValueError):
    def __init__(self, sheet, tables):
        super().__init__('Escolha as tabelas que deseja importar.')
        self.sheet=sheet
        self.tables=tables


class DateOrderChoice(ValueError):
    def __init__(self, example):
        super().__init__('Confirme a ordem do dia e do mês.')
        self.example=example


def invoice_sections(rows,line,sheet):
    """Separate explicitly titled invoice periods that share a header."""
    from bank_report_import import DATED_CELL

    titles=[]
    for index,row in enumerate(rows[line-2:],line-2):
        text=[str(value).strip() for value in row if value is not None and str(value).strip()]
        if len(text)==1 and re.match(r'^(?:fatura\s+(?:atual|anterior)|pr[oó]xima\s+fatura)(?:\s*\(|\s*$)',text[0],re.I):
            titles.append((index,text[0]))
    if len(titles)<2 or titles[0][0]!=line-2:
        return []
    tables=[]
    for (start,title),(end,_) in zip(titles,(*titles[1:],(len(rows),''))):
        count=sum(bool(row) and (isinstance(row[0],date) or bool(DATED_CELL.match(str(row[0] or '').strip())))
                  for row in rows[max(start+1,line):end])
        if count:
            tables.append(dict(ref=f':rows:{start}:{end}:{sheet}',label=title,count=count,row_start=start,row_end=end))
    return tables if len(tables)>1 else []


def invoice_tables(rows, line, sheet):
    """Confirm two independently populated invoice grids within one worksheet."""
    from interchange_states import day
    from bank_report_import import declared_cents

    boundaries=[i for i,value in enumerate((*rows[line-1],None)) if not key(value)]
    start=0
    tables=[]
    for end in boundaries:
        headers=[key(value) for value in rows[line-1][start:end]]
        roles=('data','descricao','valor')
        if all(headers.count(role)==1 for role in roles):
            date_col,description_col,value_col=(start+headers.index(role) for role in roles)
            count=0
            for row in rows[line:]:
                if len(row)<=max(date_col,description_col,value_col) or not isinstance(row[description_col],str):
                    continue
                try:
                    day(row[date_col],'data',True)
                    declared_cents(row[value_col])
                except ValueError:
                    continue
                count+=1
            if count:
                title=rows[line-2] if line>1 else ()
                name=str(title[start] or '').strip() if len(title)>start else ''
                tables.append(dict(ref=f':{start}:{end}:{sheet}',label=name or f'Tabela {len(tables)+1}',
                                   count=count,start=start,end=end))
        start=end+1
    return tables if len(tables)>1 else []


def select_sheet(sheets, selected):
    if len(sheets)>32:
        raise ValueError('O arquivo excede 32 abas.')
    names=[name for name, _ in sheets]
    if selected is not None:
        if selected not in names:
            raise ValueError('A aba selecionada não está disponível neste arquivo.')
        return selected
    if len(names)==1:
        return names[0]
    if names:
        raise SheetChoice(names)
    raise ValueError('Nenhuma tabela encontrada no arquivo.')


@dataclass
class ImportColumns:
    raw: bytes
    rows: list
    header_line: int
    headers: list
    purpose: str
    inferred_header: bool=False
    excel_epoch: object=None
    source_table: str|None=None
    source_invoice_month: str|None=None

    @classmethod
    def inspect(cls, data, *, analyze=False):
        from file_imports import ImportFiles
        raw,suffix=ImportFiles.upload(data.get('filename'),data.get('content'))
        readers={'.csv':ImportFiles.csv_rows,'.xls':ImportFiles.xls_rows,'.xlsx':ImportFiles.xlsx_rows}
        if suffix not in readers:
            raise ValueError('A identificação de colunas está disponível para CSV e Excel.')
        selector=data.get('sheet_name')
        table_ref=selector if isinstance(selector,str) and re.fullmatch(r':(?:rows:)?\d+:\d+:.*',selector) else None
        sheet=re.sub(r'^:(?:rows:)?\d+:\d+:','',table_ref) if table_ref else selector
        metadata={'analyze':analyze,'sheet':sheet or None}
        options={'table_metadata':metadata} if suffix!='.csv' else {}
        rows=list(islice(readers[suffix](raw,table_only=True,**options),10001))
        if metadata.get('sheet'):
            raw=raw+b'\0sheet:'+metadata['sheet'].encode('utf8')
        if len(rows)>10000:
            raise ValueError('O arquivo tem linhas demais. Exporte um período menor.')
        aliases={name:role for role,names in ALIASES.items() for name in names}
        candidates=[(sum(key(v) in aliases for v in row),number,row)
                    for number,row in enumerate(rows[:100] if analyze else rows[:24],1) if len(row)>=2]
        purpose='card' if data.get('import_profile','').startswith('card-') else 'account'
        inferred=False
        if not candidates or max(item[0] for item in candidates)<2:
            possible=content_headers(rows) if analyze else []
            if len(possible)!=1:
                inferred_table=infer_invoice_columns(rows) if analyze and purpose=='card' and not possible else None
                if inferred_table is None:
                    raise ValueError('Não identifiquei um cabeçalho único. Confira a tabela e seus nomes de colunas.')
                line,header=inferred_table
                inferred=True
            else:
                line,header=possible[0]
        else:
            _,line,header=max(candidates,key=lambda item:(item[0],-item[1]))
        source_table=None
        source_invoice_month=None
        if analyze and purpose=='card' and not inferred:
            tables=invoice_tables(rows,line,metadata.get('sheet') or '') or invoice_sections(rows,line,metadata.get('sheet') or '')
            if tables and not table_ref:
                raise TableChoice(selector,tables)
            if table_ref:
                chosen=next((table for table in tables if table['ref']==table_ref),None)
                if not chosen:
                    raise ValueError('A tabela selecionada não está disponível neste arquivo.')
                if 'row_start' in chosen:
                    from card_calendar import anchored_month
                    from interchange_states import day
                    due_dates=set()
                    for row in rows[:line-2]:
                        if len(row)>1 and key(row[0]) in ('vencimento','vencimentodafatura') and row[1]:
                            try:
                                due_dates.add(date.fromisoformat(day(row[1],'vencimento',True)))
                            except ValueError:
                                pass
                    if len(due_dates)==1:
                        title=key(chosen['label'])
                        offset=-1 if title.startswith('faturaanterior') else 1 if title.startswith('proximafatura') else 0
                        source_invoice_month=anchored_month(due_dates.pop(),offset,1).isoformat()[:7]
                    rows=[row if index<line or chosen['row_start']<index<chosen['row_end'] else ()
                          for index,row in enumerate(rows[:chosen['row_end']])]
                else:
                    rows=[row[chosen['start']:chosen['end']] for row in rows]
                    header=rows[line-1]
                source_table=chosen['label']
                raw=raw+b'\0table:'+table_ref.encode('utf8')
        headers=[str(value or '').strip() for value in header]
        while headers and not headers[-1]:
            headers.pop()
        if len(headers)>27:
            raise ValueError('A tabela tem mais de 27 colunas.')
        fields={key(value) for value in headers}
        if purpose=='account' and {'parcelafutura','mesprevisto'}<=fields:
            raise ValueError('Esta tabela contém parcelas de cartão. Selecione Cartão de crédito e o cartão de destino.')
        if purpose=='account' and {'data','lancamento','valor','titularidade','tipodocartao','numerodocartao'}<=fields:
            raise ValueError('O arquivo é uma fatura de cartão. Selecione Cartão de crédito e escolha o cartão antes de gerar a prévia.')
        return cls(raw,rows,line,headers,purpose,inferred,metadata.get('excel_epoch'),source_table,source_invoice_month)

    @property
    def signature(self):
        names=[key(v) for v in self.headers]
        identity=[self.purpose,names]
        if self.inferred_header:
            identity.append('sem cabeçalho')
        elif self.purpose=='card' and INVOICE_MONTH_HEADERS.intersection(names):
            identity.append('competência da fatura')
        return sha256(json.dumps(identity,ensure_ascii=True).encode()).hexdigest()

    @property
    def layout_signature(self):
        names=[key(v) for v in self.headers]
        if self.inferred_header or len(set(names))!=len(names) or not all(names):
            return None
        identity=[self.purpose,sorted(names)]
        if self.purpose=='card' and INVOICE_MONTH_HEADERS.intersection(names):
            identity.append('competência da fatura')
        return sha256(json.dumps(identity,ensure_ascii=True).encode()).hexdigest()

    def learned(self, db, actor):
        if not self.layout_signature or not db.execute("SELECT 1 FROM sqlite_master WHERE name='import_column_layouts' AND type='table'").fetchone():
            return None
        row=db.execute('SELECT meanings FROM import_column_layouts WHERE actor_id=? AND signature=?',
                       (actor,self.layout_signature)).fetchone()
        if row:
            meanings=json.loads(row[0])
            return [meanings[key(name)] for name in self.headers]
        return None

    def remember_layout(self, db, actor, mapping):
        if not self.layout_signature:
            return
        db.execute('CREATE TABLE IF NOT EXISTS import_column_layouts(actor_id INTEGER NOT NULL,signature TEXT NOT NULL,meanings TEXT NOT NULL,PRIMARY KEY(actor_id,signature))')
        meanings={key(name):role for name,role in zip(self.headers,mapping)}
        db.execute('INSERT INTO import_column_layouts VALUES(?,?,?) ON CONFLICT(actor_id,signature) DO UPDATE SET meanings=excluded.meanings',
                   (actor,self.layout_signature,json.dumps(meanings,ensure_ascii=True)))

    def card_identity_columns(self):
        if self.purpose!='card':
            return {}
        names=[key(value) for value in self.headers]
        columns={}
        for role,(aliases,_) in CARD_IDENTITY.items():
            matches=[index for index,name in enumerate(names) if name in aliases]
            if len(matches)!=1:
                return {}
            columns[matches[0]]=role
        return columns

    def resolve_card_mapping(self, mapping):
        identity=self.card_identity_columns()
        if isinstance(mapping,list) and len(mapping)==len(self.headers):
            return [identity[index] if index in identity and role=='cartao' else role
                    for index,role in enumerate(mapping)]
        return mapping

    def redundant_card_amounts(self, meanings):
        from bank_report_import import CREDIT_MARKERS, DEBIT_MARKERS, DATED_CELL, declared_cents, present
        from bradesco_import import DAY_MONTH

        roles=('data','valor','direcao','debito','credito')
        if self.purpose!='card' or any(meanings.count(role)!=1 for role in roles):
            return False
        positions={role:meanings.index(role) for role in roles}
        checked=0
        for row in self.rows[self.header_line:]:
            cells={role:row[index] if index<len(row) else None for role,index in positions.items()}
            value=cells['data']
            if not (isinstance(value,date) or isinstance(value,str) and (
                    DATED_CELL.match(value.strip()) or DAY_MONTH.fullmatch(value.strip()))):
                continue
            direction=key(cells['direcao'])
            if direction in DEBIT_MARKERS:
                expected,other='debito','credito'
            elif direction in CREDIT_MARKERS:
                expected,other='credito','debito'
            else:
                return False
            try:
                paired=declared_cents(cells[expected])
                total=declared_cents(cells['valor'])
                if paired<=0 or total!=paired or present(cells[other]) and declared_cents(cells[other])!=0:
                    return False
            except (TypeError,ValueError):
                return False
            checked+=1
        return checked>=2

    def proposal(self, *, analyze_samples=False):
        aliases={name:role for role,names in ALIASES.items() for name in names}
        meanings=[aliases.get(key(value),'') for value in self.headers]
        roles=ROLES
        if self.purpose=='card':
            meanings=['mes_fatura' if key(value) in INVOICE_MONTH_HEADERS else
                      'parcela' if key(value) in ('parcelafutura','parc') else
                      'valor' if key(value) in INVOICE_CENTS_HEADERS else role
                      for value,role in zip(self.headers,meanings)]
            roles=(*ROLES[:-1],INVOICE_MONTH_ROLE,ROLES[-1])
        keys=[key(value) for value in self.headers]
        if self.prepaid_statement():
            meanings=[{'recargas':'credito','recarga':'credito','compras':'debito'}.get(name,role)
                      for name,role in zip(keys,meanings)]
        reconciliation=(self.purpose=='card' and set(INVOICE_RECONCILIATION_FIELDS)<=set(keys)
                        and {'datacontabil','descricaocontabil','valorcontabil'}<=set(keys))
        if reconciliation:
            meanings=[INVOICE_RECONCILIATION_FIELDS.get(name,'ignore' if name in INVOICE_RECONCILIATION_AUX else role)
                      for name,role in zip(keys,meanings)]
        identity=self.card_identity_columns()
        for index,role in identity.items():
            meanings[index]=role
        # 1.0089 r22 (P_IMPORT_SINAL_MDW_CARTAO_01): Tipo (Despesa/Receita), Data efetiva e Valor efetivo do padrão MDW.
        from import_mdw_hints import apply as mdw_hints
        mdw_hints(self.headers,self.rows[self.header_line:],meanings)
        if analyze_samples:
            from bank_report_import import DEBIT_MARKERS, CREDIT_MARKERS
            sample=self.rows[self.header_line:self.header_line+12]
            for index,role in enumerate(meanings):
                values=[row[index] for row in sample if index<len(row) and row[index] is not None and str(row[index]).strip()]
                if not role and len(values)>=2 and self.purpose=='account' and all(key(v) in DEBIT_MARKERS+CREDIT_MARKERS for v in values):
                    meanings[index]='direcao'
                if not role and len(values)>=2 and all(isinstance(v,date) for v in values):
                    meanings[index]='data'
        if self.purpose == 'card' and 'direcao' not in meanings and keys.count('tipo') == 1:
            from bank_report_import import CREDIT_MARKERS, DEBIT_MARKERS
            index = keys.index('tipo')
            values = [key(row[index]) for row in self.rows[self.header_line:self.header_line + 12]
                      if index < len(row) and row[index] is not None and str(row[index]).strip()]
            if values and all(value in DEBIT_MARKERS + CREDIT_MARKERS for value in values):
                meanings[index] = 'direcao'
        counts=Counter(meanings)
        redundant=self.redundant_card_amounts(meanings)
        competing=not redundant and 'valor' in meanings and bool({'debito','credito'}&set(meanings))
        columns=[]
        for index,name in enumerate(self.headers):
            samples=[]
            for row in self.rows[self.header_line:self.header_line+12]:
                value=row[index] if index<len(row) else None
                if value is None or str(value).strip()=='':
                    continue
                if identity.get(index)=='cartao_final':
                    from bank_report_import import card_last_four
                    ending=card_last_four(value)
                    if not ending:
                        continue
                    text='••••'+ending
                else:
                    text=value.strftime('%d/%m/%Y') if isinstance(value,date) else str(value)
                if text not in samples:
                    samples.append(text[:100])
                if len(samples)==3:
                    break
            role=meanings[index]
            confirmed=role and counts[role]==1 and not (competing and role in ('valor','debito','credito'))
            column=dict(recognized=bool((analyze_samples or index in identity) and confirmed),
                        index=index,name=name or f'Coluna {index+1}',samples=samples,
                        suggested=role if role=='ignore' or counts[role]==1 else '')
            if reconciliation and keys[index] in INVOICE_RECONCILIATION_FIELDS.keys() | INVOICE_RECONCILIATION_AUX:
                column.update(recognized=False)
            if self.inferred_header:
                column.update(recognized=False, name=f'Coluna {index+1}')
            if redundant and role in ('debito','credito'):
                column.update(recognized=analyze_samples,suggested='ignore')
            if role in ('cartao_tipo','cartao_final'):
                column['role_label']=CARD_IDENTITY[role][1]
            columns.append(column)
        return dict(column_mapping_required=True,signature=self.signature,columns=columns,roles=roles)

    def prepaid_statement(self):
        if self.purpose!='card':
            return False
        headers={key(value) for value in self.headers}
        return (bool(headers & {'saldo','saldor'}) and
                (bool(headers & {'recarga','recargas'}) and 'compras' in headers or
                 any('prepago' in key(value) or 'prepaga' in key(value)
                     for row in self.rows[:self.header_line-1] for value in row)))

    def invoice_date_reference(self, records, selected_month):
        from interchange_states import day
        from datetime import timedelta
        from finance_validation import FinanceValidationError

        pending=[record for _,record in records if record.get('_invoice_day_month') and not record.get('mes_fatura')]
        if not pending or selected_month:
            return
        samples=', '.join(dict.fromkeys(str(record['_invoice_day_month']) for record in pending[:3]))
        def confirm(reason):
            raise FinanceValidationError(f'{reason} Informe ou confirme o mês e o ano no campo Fatura para completar datas como {samples}.',
                                         field='invoice_month',code='204')
        references=defaultdict(set)
        periods=set()
        for row in self.rows[:self.header_line-1]:
            if len(row)<2:
                continue
            label=key(row[0])
            if label in ('periodo','periododafatura','periododoslancamentos'):
                dates=re.findall(r'\b\d{1,2}/\d{1,2}/\d{4}\b',' '.join(str(v or '') for v in row[1:]))
                if len(dates)==2:
                    try:
                        start,end=(date.fromisoformat(day(v,'período da fatura',True)) for v in dates)
                        if start<=end:
                            periods.add((start,end))
                    except ValueError:
                        pass
                continue
            if label not in ('fechamento','vencimento','datadefechamento','datadevencimento'):
                continue
            try:
                value=date.fromisoformat(day(row[1],'referência da fatura',True))
            except ValueError:
                continue
            kind='fechamento' if 'fechamento' in label else 'vencimento'
            references[kind].add(value)
        if len(periods)>1 or any(len(values)>1 for values in references.values()):
            confirm('O arquivo informa datas de referência divergentes.')
        closing=next(iter(references['fechamento']),None)
        due=next(iter(references['vencimento']),None)
        if closing and due and not timedelta(0)<due-closing<=timedelta(days=62):
            confirm(f'Confira o fechamento em {closing:%d/%m/%Y} e o vencimento em {due:%d/%m/%Y}.')
        period=next(iter(periods),None)
        if period and ((closing and period[1]>closing) or (due and period[1]>due)):
            confirm('O período do arquivo é incompatível com o fechamento ou o vencimento.')
        anchor=period[1] if period else closing or due
        if not anchor:
            confirm('O arquivo traz datas sem ano.')
        start=period[0] if period else anchor-timedelta(days=min(93,anchor.toordinal()-1))
        if anchor.year-start.year>1:
            confirm('O período do arquivo abrange mais de um ano de possíveis lançamentos.')
        for record in pending:
            d,m=map(int,record['_invoice_day_month'].split('/'))
            matches=[]
            for year in range(start.year,anchor.year+1):
                try:
                    value=date(year,m,d)
                except ValueError:
                    continue
                if start<=value<=anchor:
                    matches.append(value)
            if len(matches)!=1:
                confirm('As datas das compras não coincidem com um único período da fatura.')
            record['_resolved_invoice_day']=matches[0].isoformat()
            if due:
                record['mes_fatura']=due.isoformat()[:7]

    def review_fragments(self, records, mapping, choices, *, db=None, actor=None, destination=None):
        from bank_report_import import TOTALS, FUTURE, label
        movements = dict(records)
        fragments = []
        parent = None
        for line, row in enumerate(self.rows[self.header_line:], self.header_line + 1):
            if line in movements:
                parent = line if movements[line].get('data') and movements[line].get('valor') else None
                continue
            cells = [(i, v.strip() if isinstance(v, str) else v) for i, v in enumerate(row)
                     if v is not None and str(v).strip()]
            if parent is None or len(cells) != 1:
                parent = None
                continue
            index, text = cells[0]
            if (index >= len(mapping) or mapping[index] not in ('descricao', 'complemento')
                    or not isinstance(text, str) or label(text) in TOTALS | FUTURE
                    or key(text) in ('fimdoextrato','fimdafatura')
                    or re.fullmatch(r'Página \d+(?: de \d+)?',text,re.I)):
                parent = None
                continue
            record = movements[parent]
            fragments.append(dict(line=line, parent=parent, text=text, description=record['descricao'],
                                  day=str(record['data']), amount=str(record['valor']), kind=record.get('tipo')))
        if not fragments:
            return None
        # A posição é relativa ao lançamento: não depende do nome, valor ou dia.
        positions = Counter()
        for fragment in fragments:
            parent = fragment['parent']
            positions[parent] += 1
            fragment['position'] = positions[parent] + 1
            if self.purpose=='card':
                text=fragment['text']
                if ending:=re.fullmatch(r'cart[aã]o\s+final\s*:?\s*([0-9]{4})',text,re.I):
                    fragment.update(role='cartao_final',value=ending[1])
                elif category:=re.fullmatch(r'categoria\s*:\s*(.{1,80})',text,re.I):
                    fragment.update(role='categoria',value=category[1].strip())
                elif parcel:=re.fullmatch(r'parcela\s+(\d{1,3}\s*(?:de|/)\s*\d{1,3})',text,re.I):
                    fragment.update(role='parcela',value=parcel[1])
        structured=bool(fragments and all(fragment.get('role') for fragment in fragments))
        if structured:
            role_order=[role for role in ('cartao_final','categoria','parcela')
                        if any(fragment['role']==role for fragment in fragments)]
            for fragment in fragments:
                fragment['position']=role_order.index(fragment['role'])+2
        roles_by_position=defaultdict(set)
        for fragment in fragments:
            roles_by_position[fragment['position']].add(fragment.get('role'))
        suggested={position:next(iter(roles)) for position,roles in roles_by_position.items()
                   if len(roles)==1 and None not in roles}
        depth = 1+len(role_order) if structured else 1+max(positions.values(),default=0)
        scope = json.dumps([self.purpose, destination])
        shape = json.dumps([scope, [key(v) for v in self.headers], mapping, depth])
        if suggested:
            shape=json.dumps([shape,suggested])
        signature = sha256(shape.encode()).hexdigest()
        changed = False
        if db is not None:
            db.execute('CREATE TABLE IF NOT EXISTS import_history_readings(actor_id INTEGER NOT NULL, scope TEXT NOT NULL, signature TEXT NOT NULL, choices TEXT NOT NULL, PRIMARY KEY(actor_id,scope))')
            saved = db.execute('SELECT signature,choices FROM import_history_readings WHERE actor_id=? AND scope=?',(actor,scope)).fetchone()
            changed = bool(saved and saved[0] != signature)
        if not isinstance(choices,dict) or choices.get('signature') != signature:
            choices = json.loads(saved[1]) if db is not None and saved and not changed else None
        else:
            choices = choices.get('positions')
        required = {str(i) for i in range(1, depth+1)}
        min_depth = 1 if structured else min(positions.values(),default=0)+1
        samples = {}
        contexts = {}  # 1.0089 r34 (P_IMPORT_LINHA_AMBIGUA_SEM_VALOR_01): lançamento a que o trecho sem valor pertence.
        if fragments:
            samples[1] = fragments[0]['description']
            for f in fragments:
                if f['position'] not in samples:
                    samples[f['position']]=f['text']
                    contexts[f['position']]=f.get('description')
        else:
            samples[1] = next((r['descricao'] for _,r in records if r.get('descricao')),'')
        if choices is None and (fragments or changed):
            return dict(history_format_required=True,signature=signature,changed=changed,
                        minimum=min_depth,structured=structured,examples=[dict(position=i,text=samples[i],suggested=suggested.get(i),context=contexts.get(i))
                                                    for i in sorted(samples)])
        if choices is None:
            choices = {'1':'descricao'}
        if (not isinstance(choices,dict) or set(choices)!=required
                or any(role not in ('descricao','ignore') and role!=suggested.get(int(i)) for i,role in choices.items())
                or all(choices[str(i)]!='descricao' for i in range(1,min_depth+1))):
            raise ValueError('Mantenha ao menos uma linha de descrição para cada lançamento.')
        for f in fragments:
            record = movements[f['parent']]
            if '_rule_original_parts' not in record:
                record['_rule_original_parts']=[record['descricao']]
                if choices['1']=='ignore':
                    record['descricao']=''
            text = f['text']
            record['_rule_original_parts'].append(text)
            record['_sheet_notices'].append(f"Linha {f['line']} do arquivo: {text}")
            if choices[str(f['position'])]=='descricao':
                record['descricao']=' - '.join(filter(None,(record['descricao'],text)))
            elif choices[str(f['position'])]=='cartao_final':
                record.update(_native_card_holder=True,_native_card_last_four=f['value'],
                              _native_card_final_from_detail=True)
            elif choices[str(f['position'])]=='categoria':
                category, separator, child=f['value'].partition(' / ')
                record['categoria']=category
                if separator:
                    record['subcategoria']=child
            elif choices[str(f['position'])]=='parcela':
                record['_native_installment_label']=f['value']
        if db is not None:
            db.execute('INSERT OR REPLACE INTO import_history_readings VALUES(?,?,?,?)',(actor,scope,signature,json.dumps(choices)))

    def prepare(self, mapping, *, date_order=None, confirm_date_order=False):
        from file_imports import ImportFiles
        from spreadsheet_import import SpreadsheetImport
        from interchange_states import named_month_day
        import bank_report_import
        from bradesco_import import DAY_MONTH
        identity=self.card_identity_columns()
        roles=dict(ROLES)
        if self.purpose=='card':
            roles.update((INVOICE_MONTH_ROLE,))
        if (not isinstance(mapping,list) or len(mapping)!=len(self.headers)
                or any(not isinstance(role,str) or (role not in roles and role!=identity.get(index))
                       for index,role in enumerate(mapping))):
            raise ValueError('Escolha o significado ou Ignorar para todas as colunas.')
        counts=Counter(role for role in mapping if role not in ('ignore','complemento'))
        repeated=next((role for role,count in counts.items() if count>1),None)
        if repeated:
            names=[self.headers[i] or 'Coluna '+str(i+1) for i,role in enumerate(mapping) if role==repeated]
            columns=', '.join('“'+name+'”' for name in names)
            raise ValueError(f'As colunas {columns} estão atribuídas a {roles.get(repeated,repeated)}. Escolha uma delas para este campo.')
        positions={role:index for index,role in enumerate(mapping) if role not in ('ignore','complemento')}
        future_sheet=(self.purpose=='card' and 'data' not in positions
                      and 'parcela' in positions and key(self.headers[positions['parcela']])=='parcelafutura')
        missing=[label for role,label in [('data','Data'),('descricao','Descrição')] if role not in positions]
        if future_sheet:
            missing=[label for label in missing if label!='Data']
            if 'mes_fatura' not in positions:
                missing.append('Mês da fatura')
        if 'valor' not in positions and not {'debito','credito'}<=positions.keys():
            missing.append('Valor ou o par Débito e Crédito')
        if missing:
            if 'Descrição' in missing and 'complemento' in mapping:
                raise ValueError('Escolha “Descrição” na coluna com o texto principal do lançamento. “Descrição complementar” acrescenta detalhes.')
            raise ValueError('Falta identificar: '+', '.join(missing)+'. Revise o mapeamento desta aba.')
        if 'valor' in positions and {'debito','credito'}&positions.keys():
            raise ValueError('Escolha Valor ou as colunas Débito e Crédito, para não contar o mesmo valor duas vezes.')
        prepared_rows=[]
        source={}
        card_sections={}
        card_direction_errors={}
        invoice_footer=False
        seen_invoice_entry=False
        after_invoice_gap=False
        header_keys=[key(value) for value in self.headers]
        is_invoice=self.purpose=='card'
        split_invoice=is_invoice and 'valor' not in positions
        prepaid=self.prepaid_statement()
        if split_invoice:
            positions['valor']=len(mapping)
        cents_column=(is_invoice and not split_invoice and header_keys[positions['valor']] in INVOICE_CENTS_HEADERS)
        serial_dates=(is_invoice and self.excel_epoch and 'data' in positions and (
            cents_column or any('datasseriais' in key(value) for row in self.rows[:self.header_line-1] for value in row)))
        grouped_dates=(is_invoice and not future_sheet and any(
            re.search(r'data\s+s[oó]\s+na\s+(?:1[ªa]|primeira)\s+linha\s+do\s+dia',str(value or ''),re.I)
            for row in self.rows[:self.header_line-1] for value in row))
        numeric_text_day=re.compile(r'(\d{1,2})/(\d{1,2})/(\d{4})')
        if date_order not in (None,'dmy','mdy'):
            raise ValueError('Escolha dia/mês/ano ou mês/dia/ano.')
        evidence=set()
        if is_invoice and not future_sheet:
            index=positions['data']
            numeric_days=[match for row in self.rows[self.header_line:] if index<len(row)
                          and isinstance(row[index],str)
                          and (match:=numeric_text_day.fullmatch(row[index].strip()))]
            for match in numeric_days:
                first,second=map(int,match.groups()[:2])
                if 12<first<=31 and 1<=second<=12:
                    evidence.add('dmy')
                if 1<=first<=12<second<=31:
                    evidence.add('mdy')
            example=next((match[0] for match in numeric_days if match[1]!=match[2] and
                          1<=int(match[1])<=12 and 1<=int(match[2])<=12),None)
            if date_order is None:
                if confirm_date_order and len(evidence)!=1 and example:
                    raise DateOrderChoice(example)
                date_order=next(iter(evidence)) if len(evidence)==1 else None
        negative_purchases=is_invoice and any(
            re.fullmatch(r'(?:fatura\s*)?\(?\s*(?:compras|despesas)\s+em\s+negativo\s*\)?',str(cell or '').strip(),re.I)
            for row in self.rows[:self.header_line-1] for cell in row
        )
        heading_totals={'totaldafatura','totaldafaturaemreal','totaldafaturaembrl','resumodasdespesas',
                        'totalgeraldoscartoes','totaldestafatura','totalapagar','saldodevedorfinal','cashbackacumulado',
                        'totaldafaturaatual','totalfaturaanterior','totaldafaturaanterior'}
        heading_index=self.header_line-(1 if self.inferred_header else 2)
        heading=self.rows[heading_index] if is_invoice and heading_index>=0 else ()
        def section_name(heading):
            cells=[v for v in heading if bank_report_import.present(v)]
            return key(cells[0]) if len(cells)==1 and isinstance(cells[0],str) else None
        section=section_name(heading)
        holder=mapped_invoice_holder(heading) if section and not self.inferred_header else None
        group_day=None
        for line,row in enumerate(self.rows[self.header_line:],self.header_line+1):
            row=list(row)
            if is_invoice and not future_sheet:
                # A masked card holder is recognized only immediately above a matching table header.
                day_index=positions['data']
                day=row[day_index] if day_index<len(row) else None
                if isinstance(day,str) and re.fullmatch(r'\d{4}/\d{2}/\d{2}',day.strip()):
                    day=row[day_index]=day.strip().replace('/','-')
                if serial_dates and type(day) in (int,float) and 25000<=day<100000 and day==int(day):
                    from openpyxl.utils.datetime import from_excel
                    day=row[day_index]=from_excel(day,self.excel_epoch).date()
                if isinstance(day,str) and (match:=numeric_text_day.fullmatch(day.strip())):
                    first,second=map(int,match.groups()[:2])
                    order=date_order
                    if len(evidence)>1:
                        if 12<first<=31 and 1<=second<=12:
                            order='dmy'
                        elif 1<=first<=12<second<=31:
                            order='mdy'
                    if order=='mdy':
                        row[day_index]=day=f'{match[2]}/{match[1]}/{match[3]}'
                if normalized_day:=named_month_day(day):
                    day=row[day_index]=normalized_day
                if split_invoice and key(day)=='subtotaldocartao' and not any(row[positions['descricao']:positions['descricao']+1]):
                    prepared_rows.append([])
                    continue
                def cell(role):
                    index=positions[role]
                    return row[index] if index<len(row) else None
                populated=sum(map(bank_report_import.present,row))
                if prepaid and not bank_report_import.present(day) and key(cell('descricao')) in ('totais','total','saldoanterior','saldoinicial','saldofinal'):
                    prepared_rows.append([])
                    continue
                subtotal_labels={'subtotalcompras'}
                if self.source_table:
                    subtotal_labels.update(('totalcompras','totaloutros'))
                if section:
                    subtotal_labels.add('subtotal'+section)
                if holder and holder[1]:
                    subtotal_labels.add('subtotalcartao'+holder[1])
                if (not bank_report_import.present(day) and populated==2
                        and key(cell('descricao')) in subtotal_labels and bank_report_import.present(cell('valor'))):
                    prepared_rows.append([])
                    group_day=None
                    continue
                if line==self.header_line+1 and key(day)=='ddmmaaaa' and all(
                        re.fullmatch(r'\([^()]+\)',str(v).strip()) for v in row if bank_report_import.present(v)):
                    prepared_rows.append([])
                    continue
                separator=re.fullmatch(
                    r'(?:(?:segunda|terça|terca|quarta|quinta|sexta)(?:-feira)?|sábado|sabado|domingo),\s*(\d{2}/\d{2}/\d{4})',
                    str(day or '').strip(),re.I) if populated==1 else None
                if separator and not invoice_footer:
                    try:
                        d,m,y=map(int,separator[1].split('/'))
                        group_day=date(y,m,d)
                    except ValueError:
                        group_day=None
                    else:
                        prepared_rows.append([])
                        continue
                if (group_day and not bank_report_import.present(day) and bank_report_import.present(cell('descricao'))
                        and bank_report_import.present(cell('valor'))):
                    if key(cell('descricao')) not in heading_totals:
                        day=row[day_index]=group_day
                else:
                    group_day=None
                dated=isinstance(day,date) or isinstance(day,str) and (
                    bank_report_import.DATED_CELL.match(day.strip()) or DAY_MONTH.fullmatch(day.strip()))
                if (grouped_dates and dated and bank_report_import.present(cell('descricao'))
                        and bank_report_import.present(cell('valor'))):
                    group_day=day
                next_row=self.rows[line] if line<len(self.rows) else ()
                next_day=next_row[day_index] if day_index<len(next_row) else None
                page_total=(not dated and key(cell('descricao'))=='totaldapagina'
                            and re.fullmatch(r'Página \d+(?: de \d+)?',str(next_day or '').strip(),re.I))
                page_note=(populated==1 and key(day)=='comprasparceladasovalormostradoeodaparceladomes')
                if page_total or page_note:
                    group_day=None
                    prepared_rows.append([])
                    continue
                summary_keys=('totaldecompras','encargosetarifas','estornosecreditos')
                if (not dated and key(day)==summary_keys[0] and populated==2 and not bank_report_import.present(cell('descricao'))
                        and tuple(key(item[day_index]) if day_index<len(item) else ''
                                  for item in self.rows[line:line+2])==summary_keys[1:]):
                    invoice_footer=True
                summary_with_limits=(after_invoice_gap and populated==1 and key(day)=='resumo'
                    and line<len(self.rows) and day_index<len(self.rows[line])
                    and key(self.rows[line][day_index]) in ('limitetotal','limiteutilizado','limitedisponivel'))
                if not invoice_footer and source and (summary_with_limits or key(day) in heading_totals or
                        not bank_report_import.present(day) and populated<=2 and key(cell('descricao')) in heading_totals):
                    invoice_footer=True
                if invoice_footer:
                    if dated:
                        raise ValueError(f'Linha {line}: há outro lançamento após o resumo da fatura. Confira a tabela.')
                    prepared_rows.append([])
                    continue
                if not populated:
                    after_invoice_gap=seen_invoice_entry
                    prepared_rows.append([])
                    continue
                if (after_invoice_gap and populated==2 and key(day)=='pontosnociclo'
                        and not bank_report_import.present(cell('valor'))
                        and re.fullmatch(r'[0-9]+(?:[.,][0-9]{3})*',str(cell('descricao') or '').strip())):
                    prepared_rows.append([])
                    continue
                if line<len(self.rows) and populated==1:
                    next_header=self.rows[line]
                    next_holder=mapped_invoice_holder(row)
                    if next_holder and [key(v) for v in next_header[:len(header_keys)]]==header_keys:
                        holder=next_holder
                        after_invoice_gap=False
                        prepared_rows.append([])
                        continue
                    if self.inferred_header and not dated and isinstance(day,str):
                        next_day=next_header[day_index] if day_index<len(next_header) else None
                        if isinstance(next_day,date) or isinstance(next_day,str) and (
                                bank_report_import.DATED_CELL.match(next_day.strip()) or named_month_day(next_day)):
                            section=key(day)
                            prepared_rows.append([])
                            continue
                # Outside the table, a block of isolated prose in the date column
                # has no date or amount with which to begin a new transaction.
                if after_invoice_gap and populated==1 and isinstance(day,str) and not dated:
                    prepared_rows.append([])
                    continue
                after_invoice_gap=False
                if holder and key(day)=='totalpara'+key(holder[0]):
                    prepared_rows.append([])
                    continue
            if [key(v) for v in row[:len(header_keys)]]==header_keys:
                if is_invoice:
                    section=section_name(self.rows[line-2])
                prepared_rows.append([])
                continue
            nonempty=[str(v).strip() for v in row if v is not None and str(v).strip()]
            if len(nonempty)==1 and (re.fullmatch(r'Página \d+(?: de \d+)?',nonempty[0],re.I)
                                    or key(nonempty[0]) in ('fimdoextrato','fimdafatura')):
                prepared_rows.append([])
                continue
            if any(str(value or '').strip() for value in row[len(mapping):]):
                raise ValueError(f'Linha {line}: há dados sem cabeçalho. Confira o arquivo.')
            row=row[:len(mapping)]+[None]*max(0,len(mapping)-len(row))
            if cents_column:
                index=positions['valor']
                amount=row[index]
                if bank_report_import.present(amount):
                    integer=re.fullmatch(r'[+-]?\d+',str(amount).strip())
                    if integer:
                        row[index]=format(Decimal(integer[0]).scaleb(-2),'.2f')
                    else:
                        row[index]=None
                        card_direction_errors[line]='Confira o valor inteiro em centavos.'
            if split_invoice:
                split=ImportFiles.bank_split_row(dict(data=None if future_sheet else row[positions['data']],descricao=row[positions['descricao']],
                    debito=row[positions['debito']],credito=row[positions['credito']]),line)
                credit=split.get('tipo')=='receita'
                direction=key(row[positions['direcao']]) if 'direcao' in positions else ''
                if not split['valor'] or direction and direction not in (
                        bank_report_import.CREDIT_MARKERS if credit else bank_report_import.DEBIT_MARKERS):
                    card_direction_errors[line]='Confira as colunas Débito, Crédito e o indicador D/C nesta linha.'
                row.append(('-' if credit else '')+split['valor'] if split['valor'] else '')
            if any(isinstance(value,str) and len(value)>2048 for value in row):
                raise ValueError(f'Linha {line}: texto excessivo.')
            if is_invoice and key(row[positions['descricao']])=='saldoanterior':
                prepared_rows.append([])
                continue
            descriptions=[str(row[i]).strip() for i,role in enumerate(mapping)
                          if role in ('descricao','complemento') and row[i] is not None and str(row[i]).strip()]
            row[positions['descricao']]=' - '.join(descriptions)
            if is_invoice and not future_sheet and not seen_invoice_entry and dated and descriptions:
                try:
                    bank_report_import.declared_cents(row[positions['valor']])
                except (TypeError,ValueError):
                    pass
                else:
                    seen_invoice_entry=True
            if is_invoice and not split_invoice and 'direcao' in positions and bank_report_import.present(row[positions['valor']]):
                direction=key(row[positions['direcao']])
                try:
                    amount_value=row[positions['valor']]
                    cents=bank_report_import.declared_cents(amount_value)
                    embedded=(re.match(r'^([CD])\s*(?:R\$\s*)?\d|^[+-]?\s*[\d.,]+\s*([CD])$',amount_value.strip(),re.I)
                              if isinstance(amount_value,str) else None)
                    if embedded and (key(embedded[1] or embedded[2])=='d') != (direction in bank_report_import.DEBIT_MARKERS):
                        raise ValueError
                    # 1.0089 r22 (P_IMPORT_DC_NEGATIVO_01): Despesa negativa (padrão MDW) também é compra pelo valor absoluto.
                    if direction in bank_report_import.DEBIT_MARKERS:
                        signed=abs(cents)
                    elif direction in bank_report_import.CREDIT_MARKERS:
                        signed=-abs(cents)
                    else:
                        raise ValueError
                    row[positions['valor']]=format(Decimal(signed).scaleb(-2),'.2f')
                except (TypeError,ValueError):
                    card_direction_errors[line]='Confira o valor e o indicador de débito ou crédito da fatura.'
            elif negative_purchases and not split_invoice and bank_report_import.present(row[positions['valor']]):
                try:
                    signed=-bank_report_import.declared_cents(row[positions['valor']])
                    row[positions['valor']]=format(Decimal(signed).scaleb(-2),'.2f')
                except (TypeError,ValueError):
                    pass
            if 'valor' not in positions:
                split=ImportFiles.bank_split_row(dict(data=row[positions['data']],descricao=row[positions['descricao']],
                    debito=row[positions['debito']],credito=row[positions['credito']]),line)
                row.append(('-' if split.get('tipo')=='despesa' else '')+str(split.get('valor') or ''))
            source[line]=row
            if is_invoice and holder:
                card_sections[line]=holder
            prepared_rows.append(row)
        amount=positions.get('valor',len(mapping))
        cols=(positions.get('data'),positions['descricao'],amount,positions.get('cartao'),positions.get('parcela'))
        if self.purpose=='account':
            cols+=(positions.get('saldo'),positions.get('documento'))
            if 'direcao' in positions:
                cols+=(positions['direcao'],)
        profile=(self.header_line,'Mapeamento confirmado','invoice' if self.purpose=='card' else 'statement',cols,None)
        records=list(ImportFiles.mapped_bank_rows(prepared_rows,profile))[1:]
        if len(records)>ImportFiles.MAX_ROWS:
            raise ValueError('Limite de 2.000 lançamentos por arquivo.')
        if not records:
            raise ValueError('O arquivo não contém lançamentos para importar.')
        holder_endings=defaultdict(set)
        for line,record in records:
            holder=record.get('cartao')
            final=positions.get('cartao_final')
            last_four=bank_report_import.card_last_four(source[line][final]) if final is not None else None
            if holder:
                section_holder=card_sections.get(line)
                if not (section_holder and section_holder[1] and str(holder).strip()==section_holder[1]):
                    card_sections[line]=(str(holder).strip(),last_four)
        for name,last_four in card_sections.values():
            if last_four:
                holder_endings[key(name)].add(last_four)
        for line,record in records:
            if is_invoice:
                if 'mes_fatura' in positions:
                    try:
                        record['mes_fatura']=SpreadsheetImport.invoice_month(source[line][positions['mes_fatura']])
                    except ValueError as error:
                        record.update(_sheet_error=str(error),_sheet_error_field='invoice_month')
                elif self.source_invoice_month:
                    record['mes_fatura']=self.source_invoice_month
                if future_sheet:
                    record.update(_mapped_future_part=True,estado='previsto',registro='planejado')
                    if record.get('_invoice_non_purchase'):
                        record.update(_sheet_error='Confira o valor da parcela futura.',_sheet_error_field='amount')
                    elif not ImportFiles.native_installment_reference(record.get('_native_installment_label','')):
                        record.update(_sheet_error='Confira o número e o total da parcela futura no arquivo.',
                                      _sheet_error_field='installments')
                if line in card_direction_errors:
                    record.update(_sheet_error=card_direction_errors[line],_sheet_error_field='kind')
                day=record.get('data')
                if isinstance(day,str) and DAY_MONTH.fullmatch(day.strip()):
                    record['_invoice_day_month']=day.strip()
                if (not future_sheet and line not in card_direction_errors and record.get('_invoice_non_purchase')
                        and not record.get('_invoice_refund')):
                    description=record.get('descricao')
                    label=key(description)
                    if bank_report_import.is_payment(description) or label in (
                            'pagamentorecebido','pagamentoconfirmado','pagamentoefetuado','creditopagamento',
                            'pagamentofaturaanterior','pagamentodafaturaanterior'):
                        record['_card_adjustment_scope']='payment'
                    elif record.get('valor'):
                        record['_card_adjustment_scope']='credit'
                if line in card_sections:
                    name,last_four=card_sections[line]
                    record.update(cartao=name,_native_card_holder=True)
                    if last_four:
                        record['_native_card_last_four']=last_four
                        if len(holder_endings[key(name)])>1:
                            record['cartao']=f'{name} - {last_four}'
                            record['_native_card_holder_ambiguous']=True
                        card_type=positions.get('cartao_tipo')
                        type_name=source[line][card_type] if card_type is not None else ''
                        record['_sheet_notices'].append('Cartão no arquivo: '+(
                            str(type_name).strip()[:40]+' · ' if type_name else '')+'final '+last_four+'.')
            for role in ('pessoa','categoria','subcategoria','meio'):
                if role in positions:
                    record[role]=source[line][positions[role]]
            record['_sheet_notices'].append('Colunas identificadas pelo usuário. Confira a interpretação antes de importar.')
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
