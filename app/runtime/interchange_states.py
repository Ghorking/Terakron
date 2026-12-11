"""Metadados opcionais de realizados; conciliação exige aceite na confirmação."""
from datetime import date,datetime
import re
from unicodedata import normalize
from finance_validation import FinanceValidationError, INVALID_DATE
from account_dates import today_in_sao_paulo

STATE_COLUMNS=('estado','data_prevista','data_conferencia')
DATE_WITH_TIME = re.compile(
    r'(\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2}|\d{4}/\d{2}/\d{2})[ T]'
    r'(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:[.,]\d{1,9})?)?'
    r'(?:Z|[+-](?:[01]\d|2[0-3]):?[0-5]\d)?'
)

NAMED_MONTHS = {
    alias: month
    for month, names in enumerate((
        'jan janeiro january', 'fev fevereiro feb february', 'mar março march',
        'abr abril apr april', 'mai maio may', 'jun junho june', 'jul julho july',
        'ago agosto aug august', 'set setembro sep sept september',
        'out outubro oct october', 'nov novembro november', 'dez dezembro dec december',
    ), 1)
    for alias in names.split()
}
DAY_FIRST_MONTH_NAME = re.compile(
    r'(\d{1,2})(?:\s+(?:de\s+)?|[-/])([a-zç]+)\.?(?:\s+(?:de\s+)?|[-/])(\d{4})', re.I)
MONTH_FIRST_NAME = re.compile(r'([a-zç]+)\.?\s+(\d{1,2})(?:,\s*|\s+)(\d{4})', re.I)


def named_month_day(value):
    if not isinstance(value,str):
        return None
    text=normalize('NFC',value.strip()).casefold()
    if match := DAY_FIRST_MONTH_NAME.fullmatch(text):
        number,name,year=match.groups()
    elif match := MONTH_FIRST_NAME.fullmatch(text):
        name,number,year=match.groups()
    else:
        return None
    try:
        return date(int(year),NAMED_MONTHS[name],int(number))
    except (KeyError,ValueError):
        return None


def day(value,label,required=False,*,field=None):
    field = field or ('reconciled_day' if 'conferência' in label else 'expected_day')
    if value in (None,''):
        if required:raise FinanceValidationError('Informe '+label+'.',field)
        return None
    if isinstance(value,datetime):
        return value.date().isoformat()
    if isinstance(value,date):return value.isoformat()
    if not isinstance(value,str):raise FinanceValidationError(INVALID_DATE, field)
    value=value.strip()
    if timestamp := DATE_WITH_TIME.fullmatch(value):
        value=timestamp[1]
    if named := named_month_day(value):
        return named.isoformat()
    if re.fullmatch(r'\d{1,2}/\d{1,2}/\d{2}',value):value=value[:-2]+'20'+value[-2:]
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
            return date.fromisoformat(value).isoformat()
        if re.fullmatch(r'\d{4}/\d{2}/\d{2}',value):
            return date.fromisoformat(value.replace('/','-')).isoformat()
        return datetime.strptime(value,'%d/%m/%Y').date().isoformat()
    except ValueError:raise FinanceValidationError(INVALID_DATE, field) from None


def metadata(raw,actual_day):
    if not any(raw.get(key) not in (None,'') for key in STATE_COLUMNS):return None
    state=str(raw.get('estado') or '').strip().casefold()
    codes={'2':2,'confirmado':2,'3':3,'conciliado':3}
    if state not in codes:raise ValueError('Estado: este modelo importa realizados; use confirmado ou conciliado.')
    expected=day(raw.get('data_prevista'),'a data prevista') or actual_day
    proof=day(raw.get('data_conferencia'),'a data de conferência',codes[state]==3)
    if codes[state]==2 and proof:
        raise FinanceValidationError('Para manter a data de conferência, escolha o estado Conciliado.',
                                     'reconciled_day')
    if proof and (proof<actual_day or proof>today_in_sao_paulo().isoformat()):
        raise FinanceValidationError('A data de conferência deve ficar entre a realização e hoje.',
                                     'reconciled_day')
    return dict(state=codes[state],expected_day=expected,reconciled_day=proof)


def planning_metadata(raw):
    state=str(raw.get('estado') or '').strip().casefold()
    codes={'0':0,'a definir':0,'a_definir':0,'1':1,'previsto':1,'2':2,'confirmado':2}
    if state not in codes:raise ValueError('Planejamento: use a_definir, previsto ou confirmado; conciliado exige realização.')
    if raw.get('data_conferencia') not in (None,''):
        raise FinanceValidationError('Remova a data de conferência da previsão ou altere a situação.',
                                     'reconciled_day')
    try:
        primary=day(raw.get('data'),'a data prevista')
    except FinanceValidationError as error:
        raise FinanceValidationError(str(error), 'day') from None
    secondary=day(raw.get('data_prevista'),'a data prevista')
    if primary and secondary and primary!=secondary:raise FinanceValidationError('Para uma previsão, Data e Data prevista devem ser iguais ou uma delas deve ficar vazia.', 'expected_day')
    expected=primary or secondary
    if codes[state]!=0 and not expected:raise ValueError('Informe a data prevista para previsto ou confirmado.')
    return dict(state=codes[state],expected_day=expected,reconciled_day=None)
