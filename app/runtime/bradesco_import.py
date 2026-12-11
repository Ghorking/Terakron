"""Read the native table structures found in Bradesco's statement and invoice exports."""
from datetime import date
import re
from unicodedata import normalize


STATEMENT = ('data', 'historico', 'docto', 'credito(r$)', 'debito(r$)', 'saldo(r$)')
INVOICE = ('data', 'historico', 'valor(us$)', 'valor(r$)')
DAY_MONTH = re.compile(r'(\d{1,2})/(\d{1,2})')
HOLDER = re.compile(r"([^\W\d_]+(?:[ '\u2019-]+[^\W\d_]+)*)(?:\s+-\s+(\d{4}))?")
PARTY_PREFIX = re.compile(
    r'^(?:remetente|remet|rem|destinat[aá]rio|dest|des)[\s.:]+(?P<name>.+)$',
    re.IGNORECASE,
)
PARTY_DATE = re.compile(r'\s+(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])$')
PARTY_WITHOUT_PREFIX = {'pagtocobranca', 'pagamentocobranca', 'compravisa', 'contaluz', 'contagas'}


def label(value):
    if not isinstance(value, str):
        return ''
    return ''.join(c for c in normalize('NFKD', value.casefold().strip())
                   if not ('\u0300' <= c <= '\u036f') and not c.isspace() and c not in '.:')


def header(row):
    fields = tuple((index, label(value)) for index, value in enumerate(row)
                   if value is not None and str(value).strip())
    names = tuple(name for _, name in fields)
    statement_columns=tuple((index,name) for index,name in fields if name in STATEMENT)
    if tuple(name for _,name in statement_columns)==STATEMENT:
        return 'statement', tuple(index for index,_ in statement_columns)
    if names[:len(INVOICE)]==INVOICE and not set(INVOICE).intersection(names[len(INVOICE):]):
        return 'invoice', tuple(index for index,_ in fields[:len(INVOICE)])
    return None


def scan(rows):
    for number, row in enumerate(rows, 1):
        if match := header(row):
            return number, match[0]
    return None


def is_payment(description):
    return label(description) in {
        'pagamento', 'pagamentodefatura', 'pagamentodafatura',
        'pagtopordebemc/c', 'pagtopordebitoemconta', 'pagamentopordebitoemconta',
    }


def table_rows(rows, start, kind, limit, *, summary_values=None, balance_summary=None):
    """Yield source line, native columns, contact or holder, and statement detail provenance."""
    columns = None
    previous_holder = holder = None
    pending_statement = None
    remaining = iter(enumerate(rows,start))
    for number, row in remaining:
        if number - start >= limit:
            raise ValueError('O relatório tem linhas demais. Exporte um período menor do banco.')
        match = header(row)
        if pending_statement is not None:
            source_line, movement = pending_statement
            pending_statement = None
            detail = None if match else statement_detail(row, columns)
            contact = statement_contact(detail, movement[1]) if detail else None
            yield source_line, movement, contact, detail, number if detail else None
            if contact:
                continue
        if match:
            if match[0] != kind or kind == 'statement' and columns is not None:
                raise ValueError('O arquivo tem mais de uma tabela bancária. Envie um extrato ou uma fatura por arquivo.')
            columns = match[1]
            if previous_holder:
                holder = previous_holder
            previous_holder = None
            continue
        if not any(present(value) for value in row):
            continue
        previous_holder = invoice_holder(row) if kind == 'invoice' else None
        if columns is None or previous_holder:
            continue
        def cell(index):
            return row[index] if index < len(row) else None
        if kind == 'invoice' and label(cell(0)) == 'totaldafaturaemreal':
            if summary_values is not None:
                summary_values['totaldafaturaemreal'] = [cell(columns[-1])]
                for index, (_, item) in enumerate(remaining):
                    if index>=32 or (item and label(item[0])=='taxas'):
                        break
                    if len(item)>1 and label(item[0]) in ('saldoanterior','(-)pagamentos/creditos'):
                        summary_values.setdefault(label(item[0]), []).append(item[1])
            return
        day, description, *values = (cell(index) for index in columns)
        summary = label(description)
        if kind == 'statement':
            _, credit, debit, balance = values
            if summary == 'total' and not present(day):
                return  # The bank's future entries and balance report begin after this total.
            if summary == 'totaldodia' and not present(day):
                continue
            if summary in ('saldo', 'saldoanterior', 'saldofinal', 'saldododia') or summary.startswith('saldoem'):
                if present(credit) or present(debit):
                    raise ValueError(f'Linha {number}: o total do extrato contém um valor de lançamento.')
                if balance_summary is not None and summary in ('saldoanterior','saldofinal'):
                    balance_summary.append((number,summary,balance,''))
                continue
            if not present(day) and not present(credit) and not present(debit):
                continue
            if present(day) and (present(credit) or present(debit)):
                pending_statement = number, (day, description, *values)
                continue
        elif not present(day) and not present(description):
            continue
        elif isinstance(day, str) and not re.search(r'\d',day) and not present(description):
            continue
        elif summary == 'saldoanterior' and summary_values is None:
            continue
        yield number, (day, description, *values), holder, None, None
    if pending_statement is not None:
        yield (*pending_statement, None, None, None)


def statement_detail(row, columns):
    """Read the adjacent history-only row, excluding statement summaries."""
    history_column = columns[1]
    if history_column >= len(row) or any(index<len(row) and present(row[index]) for index in columns if index!=history_column):
        return None
    text = row[history_column]
    if not isinstance(text, str) or len(text) > 2048:
        return None
    text = ' '.join(text.split())
    normalized = label(text)
    if (not text or normalized in {'total', 'totaldodia', 'saldo', 'saldoanterior', 'saldofinal', 'saldododia', 'lancamentosfuturos'}
            or normalized.startswith(('saldoem', 'extratodeconta'))):
        return None
    return text


def statement_contact(text, movement_description):
    if prefix := PARTY_PREFIX.fullmatch(text):
        name = PARTY_DATE.sub('', prefix['name']).strip()
    elif label(movement_description) in PARTY_WITHOUT_PREFIX:
        name = text
    else:
        return None
    normalized = label(name)
    if (normalized in {'total', 'totaldodia', 'saldo', 'saldoanterior', 'saldofinal', 'saldododia', 'lancamentosfuturos'}
            or normalized.startswith(('saldoem', 'extratodeconta'))):
        return None
    return name if any(character.isalpha() for character in name) else None


def present(value):
    return value is not None and str(value).strip() != ''


def invoice_holder(row):
    if not row or not isinstance(row[0],str) or any(present(v) for v in row[1:3]):
        return None
    heading = row[0].strip()
    if not heading.isupper() or label(heading).startswith(('total','saldo','resumo')):
        return None
    match = HOLDER.fullmatch(heading)
    if match and (match[2] or any(separator in match[1] for separator in " '\u2019-")):
        return ' '.join(match[1].split()), match[2]
    return None


def invoice_day(value, invoice_month):
    match = DAY_MONTH.fullmatch(value) if isinstance(value, str) else None
    if not match or not invoice_month:
        return value
    day, month = map(int, match.groups())
    year, month_of_invoice = map(int, invoice_month.split('-'))
    return date(year - (month > month_of_invoice), month, day).isoformat()


def invoice_day_key(value):
    """Compare calendar days in an invoice before the user chooses its month."""
    if isinstance(value,str) and (short := DAY_MONTH.fullmatch(value.strip())):
        return tuple(map(int,short.groups()))
    from interchange_states import day
    try:
        return day(value,'a data',required=True)
    except ValueError:
        return None
