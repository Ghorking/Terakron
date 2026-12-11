"""Leitura de tabelas de extrato e fatura da Caixa com texto selecionável."""
import json
import os
from decimal import Decimal
from pathlib import Path
import re
import subprocess
import sys
import unicodedata


def fold(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', value.lower())
                   if not unicodedata.combining(c))


LIMIT = 2 * 1024 * 1024
DAY = r'\d{2}/\d{2}(?:/\d{4})?'
MONEY = r'(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}'
CARD = re.compile(rf'({DAY})\s+(.+?)\s+({MONEY})\s*([CD])$', re.I)
ACCOUNT = re.compile(rf'({DAY})\s+(\d+)\s+(.+?)\s+({MONEY})\s*([CD])\s+({MONEY})\s*([CD])$', re.I)
CARD_HEADERS = re.compile(r'\bdata\s+descricao\b.*\bcredito\s*/\s*debito\b')
ACCOUNT_HEADERS = re.compile(r'\bdata\s+mov\.?\s+n(?:r|[º°o])\.?\s+doc\.?\s+historico\s+valor\s+saldo\b')
ISSUER = re.compile(r'\b(?:cartoes\s+(?:da\s+)?caixa|caixa\s+economica\s+federal|internet\s+banking\s+caixa)\b')
ERROR = 'O PDF da Caixa precisa conter a tabela de lançamentos em texto selecionável. Confira o arquivo original.'
BTG_HEADER = re.compile(r'\bdata\s+descricao\s+(?P<debit>debito)\s+(?P<credit>credito)\s+saldo\b')
BTG_DATE = re.compile(r'^\s*(\d{2}/\d{2}/\d{4})\s+')
BTG_MOVEMENT = re.compile(rf'(?P<description>.+?)\s{{2,}}(?P<amount>-?{MONEY})\s{{2,}}(?P<balance>-?{MONEY})\s*$')
BTG_BALANCE = re.compile(rf'(?i)saldo (?:anterior|inicial|do dia|final)\s{{2,}}(-?{MONEY})\s*')
FUTURE_HEADINGS = ('proximas faturas','lancamentos futuros','lancamentos agendados','valores em transito')


def extract(raw, *, document='caixa', password=None):
    from finance_validation import FinanceValidationError
    if not raw.startswith(b'%PDF-'):
        raise ValueError('O arquivo enviado não é um PDF.')
    worker_mode = document
    worker_input = raw
    if password is not None:
        if document != 'sinacor' or not isinstance(password,str) or len(password)>256:
            raise FinanceValidationError('Confira a senha deste PDF.',field='pdf_password',code='pdf_password_invalid')
        worker_mode = 'sinacor-password'
        worker_input = json.dumps(password,ensure_ascii=True).encode('ascii') + b'\n' + raw
    try:
        env={name:os.environ[name] for name in ('SystemRoot','WINDIR','LANG','LC_ALL') if name in os.environ}
        # Notas extensas podem exigir duas leituras de texto por página. O prazo
        # continua limitado; extratos e faturas conservam o limite anterior.
        timeout = 30 if document == 'sinacor' else 12
        run = subprocess.run([sys.executable, '-I', '-B', str(Path(__file__).resolve()), worker_mode],
                             input=worker_input, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout,env=env)
    except subprocess.TimeoutExpired:
        raise ValueError('A leitura do PDF excedeu o tempo disponível. Exporte um período menor.') from None
    if run.returncode or len(run.stdout) > 4 * LIMIT:
        raise ValueError(text_error(document))
    result = json.loads(run.stdout)
    if result.get('code') in ('pdf_password_required','pdf_password_invalid'):
        raise FinanceValidationError(result['error'],field='pdf_password',code=result['code'])
    if 'error' in result:
        raise ValueError(result['error'])
    return result['pages']


def text_error(document):
    if document == 'sinacor':
        return 'A nota de corretagem precisa conter texto selecionável. Confira o PDF original.'
    if document == 'bank':
        return 'O extrato ou a fatura em PDF precisa conter texto selecionável. Confira o arquivo original.'
    return ERROR


def table_rows(pages, *, balance_summary=None, running_balances=None):
    intro = []
    for row in fold('\n'.join(pages)).splitlines():
        if CARD_HEADERS.search(row) or ACCOUNT_HEADERS.search(row):
            break
        intro.append(row)
    if not ISSUER.search('\n'.join(intro)):
        raise ValueError('PDF aceito apenas para extratos e faturas identificados da Caixa Econômica Federal.')
    kind = None
    results = []
    has_final_balance = False
    for page in pages:
        active = False
        section_ended = False
        offset = 0
        for raw in page.splitlines():
            line = fold(raw)
            header = CARD_HEADERS.search(line) or ACCOUNT_HEADERS.search(line)
            if header:
                current = 'invoice' if CARD_HEADERS.search(line) else 'statement'
                if kind and current != kind:
                    raise ValueError('O PDF contém extrato e fatura. Envie um documento por vez.')
                kind, active = current, True
                section_ended = False
                offset = header.start()
                continue
            # A fatura pode ter texto em uma coluna institucional à esquerda da tabela.
            fragment = raw.strip() if re.match(r'\s*\d{1,2}/\d{1,2}\b',raw) else raw[max(0,offset-2):].strip()
            if kind and (line.strip().startswith(FUTURE_HEADINGS) or fold(fragment).startswith(FUTURE_HEADINGS)):
                if not results:
                    raise ValueError('O PDF da Caixa não contém lançamentos efetivados na tabela identificada.')
                if has_final_balance:
                    return results
                active = False
                section_ended = True
                continue
            if not active:
                if kind and not section_ended and re.match(r'\s*\d{2}/\d{2}(?:/\d{4})?\s+.+\s+[0-9.,]+\s*[CD]\s*$',raw,re.I):
                    raise ValueError('Há lançamentos fora da tabela identificada da Caixa. Confira as páginas do PDF.')
                continue
            if not fragment:
                continue
            if fold(fragment).startswith(('valor total desta fatura','resumo da fatura')):
                active = False
                section_ended = True
                continue
            if not re.match(r'\d{1,2}/\d{1,2}\b',fragment):
                continue
            row = (CARD if kind=='invoice' else ACCOUNT).fullmatch(fragment)
            if not row:
                raise ValueError('Uma linha datada do PDF da Caixa não pôde ser lida. Confira a tabela antes de importar.')
            if kind == 'statement':
                day, _, description, amount, direction, balance, balance_direction = row.groups()
                if len(day)!=10:
                    raise ValueError('O extrato PDF da Caixa precisa informar o ano dos lançamentos.')
                summary=fold(description.strip())
                if summary in ('saldo anterior','saldo do dia','saldo final'):
                    has_final_balance = summary == 'saldo final' or has_final_balance
                    if balance_summary is not None and summary in ('saldo anterior','saldo final'):
                        # Anchor each balance before or after its neighboring transaction ordinal.
                        position=len(results)+1 if summary=='saldo anterior' else len(results)+2
                        signed_balance=('-' if balance_direction.upper()=='D' else '')+balance
                        if (Decimal(amount.replace('.','').replace(',','.'))
                                and (amount,direction.upper())!=(balance,balance_direction.upper())):
                            signed_balance=None
                        balance_summary.append((position,summary.replace(' ',''),signed_balance,''))
                    continue
                if running_balances is not None:
                    running_balances[len(results)+2]=('-' if balance_direction.upper()=='D' else '')+balance
            else:
                day, description, amount, direction = row.groups()
                # A coluna final está em reais, mesmo quando há uma coluna anterior em dólar.
                description = re.split(r'\s{2,}',description,maxsplit=1)[0].strip()
            results.append((kind,day,description,amount,direction.upper()))
            if len(results)>2000:
                raise ValueError('Limite de 2.000 linhas por arquivo.')
    if not results:
        raise ValueError(ERROR)
    return results


def btg_table_rows(pages):
    lines = [line for page in pages for line in page.splitlines()]
    intro=[]
    for line in lines:
        normalized=fold(line)
        if CARD_HEADERS.search(normalized) or ACCOUNT_HEADERS.search(normalized):
            if ISSUER.search('\n'.join(intro)):
                return None
            break
        if BTG_HEADER.search(normalized):
            break
        intro.append(normalized)
    if not any(re.search(r'\bbtg\b',fold(line)) for line in lines):
        return None
    if not any(BTG_HEADER.search(fold(line)) for line in lines):
        return None
    results = []
    columns = None
    running_balance = None

    def decimal(value):
        return Decimal(value.replace('.','').replace(',','.'))

    for line in lines:
        if columns is not None and fold(line.strip()).startswith(FUTURE_HEADINGS):
            break
        if header := BTG_HEADER.search(fold(line)):
            columns = header.start('debit'),header.start('credit')
            continue
        if columns is None or not (day := BTG_DATE.match(line)):
            continue
        description = line[day.end():]
        if balance_only := BTG_BALANCE.fullmatch(description):
            balance = decimal(balance_only[1])
            if running_balance is not None and running_balance!=balance:
                raise ValueError('Os lançamentos não conferem com o saldo informado no extrato BTG.')
            running_balance = balance
            continue
        row = BTG_MOVEMENT.fullmatch(description)
        if not row:
            raise ValueError('Uma linha datada do extrato BTG não pôde ser lida. Confira o PDF original.')
        amount = row['amount']
        amount_end = day.end()+row.end('amount')
        debit, credit = columns
        if not debit < amount_end <= credit+len('credito')+8:
            raise ValueError('Não foi possível conferir a coluna de débito ou crédito do extrato BTG.')
        direction = 'D' if amount_end <= credit else 'C'
        if direction=='C' and amount.startswith('-'):
            raise ValueError('O extrato BTG contém crédito com sinal negativo. Confira o PDF original.')
        balance = decimal(row['balance'])
        signed = decimal(amount.lstrip('-'))*(-1 if direction=='D' else 1)
        if running_balance is not None and running_balance+signed!=balance:
            raise ValueError('Os lançamentos não conferem com o saldo informado no extrato BTG.')
        running_balance = balance
        results.append(('statement',day[1],row['description'].strip(),amount.lstrip('-'),direction))
        if len(results)>2000:
            raise ValueError('Limite de 2.000 linhas por arquivo.')
    if not results:
        raise ValueError('O PDF do BTG não contém lançamentos na tabela identificada.')
    return results


def worker(document='caixa'):
    from io import BytesIO
    if sys.platform.startswith('linux'):
        import resource
        resource.setrlimit(resource.RLIMIT_CPU,(8,8))
        resource.setrlimit(resource.RLIMIT_AS,(256*1024**2,256*1024**2))
    sys.path.insert(0,str(Path(__file__).parent/'vendor'/'pypdf-caixa.zip'))
    from pypdf import PdfReader
    password = None
    if document=='sinacor-password':
        document='sinacor'
        password = json.loads(sys.stdin.buffer.readline(4096))
    reader = PdfReader(BytesIO(sys.stdin.buffer.read(LIMIT+1)))
    if reader.is_encrypted:
        if document=='sinacor':
            if password is None:
                return {'error':'Informe a senha deste PDF.','code':'pdf_password_required'}
            try:
                unlocked=bool(reader.decrypt(password))
            except (UnicodeError,ValueError):
                unlocked=False
            if not unlocked:
                return {'error':'Senha incorreta. Tente novamente.','code':'pdf_password_invalid'}
        else:
            subject = 'O PDF da Caixa' if document == 'caixa' else 'O PDF'
            return {'error':subject+' está protegido por senha. Abra-o no seu dispositivo e exporte uma cópia sem senha.'}
    if len(reader.pages)>40:
        advice = 'Exporte uma única fatura ou um período menor.' if document == 'caixa' else 'Selecione um documento menor.'
        return {'error':'O PDF excede 40 páginas. '+advice}
    pages = []
    total = 0
    for page in reader.pages:
        value = page.extract_text(extraction_mode='layout',layout_mode_space_vertically=False)
        if document=='sinacor':
            if re.search(r'Resumo dos Neg[oó]cios.*\d+-BOVESPA', value, re.I):
                value = separated_xp_tables(page, value)
            value = xp_detailed_page_number(page,value)
        total += len(value)
        if total>500_000 or not value.strip():
            return {'error':text_error(document)}
        pages.append(value)
    return {'pages':pages}


def separated_xp_tables(page, layout):
    """Read the PDF's drawing order when trade rows overlap the financial summary."""
    raw = page.extract_text()
    start = re.search(r'(?m)^\s*\d+-BOVESPA\s*$', raw)
    header = re.search(r'(?m)^\s*\d+-BOVESPA\b', layout)
    if not start or not header:
        return layout
    section = raw[start.start():].strip().split('NOTA DE NEGOCIA',1)
    if len(section) != 2:
        return layout
    trades = re.split(r'(?m)(?=^\d+-BOVESPA\s*$)', section[0].strip())
    prefix, _, summary = section[1].partition('Resumo dos Negócios')
    summary = summary.partition('Resumo Financeiro')[0]
    volume = re.search(r'([\d.]+,\d{2})\s*$', prefix)
    if not volume or 'Valor das operações' not in summary:
        return layout
    # Financial cells in this template are drawn as amount, label, optional D/C.
    cells = re.findall(r'(?m)^[ \t]*([\d.]+,\d{2})[ \t]*\n([^\n]+?)[ \t]*(?:\n([DC])(?=\n|$))?(?=\n|$)', summary)
    if not any(fold(label).startswith('liquido para ') for _,label,_ in cells):
        return layout
    lines = [layout[:header.start()], *(' '.join(t.split()) for t in trades if t.strip()), 'Resumo Financeiro']
    lines.append('Valor das operações '+volume[1])
    lines.extend(f'{label} {value} {side}'.strip() for value,label,side in cells)
    return '\n'.join(lines)


def xp_detailed_page_number(page,text):
    lines = [' '.join(fold(line).split()) for line in text.splitlines() if line.strip()]
    issuer = 'xp investimentos corretora de cambio'
    if not lines or lines[0]!='nota de negociacao' or not any(line.startswith(issuer) for line in lines):
        return text
    if any(re.fullmatch(r'xp investimentos corretora de cambio,? titulos e valores mobiliarios s\.a\. \d{1,3}',line) for line in lines):
        return text
    numbers = []
    width = float(page.mediabox.width)
    height = float(page.mediabox.height)

    def visit(text, transform, matrix, _font, _size):
        x = matrix[4]*transform[0]+matrix[5]*transform[2]+transform[4]
        y = matrix[4]*transform[1]+matrix[5]*transform[3]+transform[5]
        number = text.strip()
        if 0.925*width<x<0.939*width and 0.110*height<y<0.119*height and re.fullmatch(r'[1-9]\d{0,2}',number):
            numbers.append(number)

    page.extract_text(visitor_text=visit)
    return text+'\nFolha detalhada XP: '+numbers[0] if len(numbers)==1 else text


if __name__=='__main__':
    document = sys.argv[1] if len(sys.argv) == 2 else 'caixa'
    try:
        response=worker(document)
    except Exception:
        response={'error':text_error(document)}
    sys.stdout.buffer.write(json.dumps(response,ensure_ascii=True).encode('ascii'))

