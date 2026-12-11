"""Conferência somente leitura do exercício físico. Não gera lançamentos."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, localcontext
from functools import lru_cache
from pathlib import Path
import gzip,json,re,unicodedata

Q=r'(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)'
P=Q+r',[0-9]{2,8}'
ROW=re.compile(rf'^\d+-BOVESPA\s+([CV])\s+EXERC(?:ICIO)?\s+OPC(?:AO)?\s+(COMPRA|VENDA)\s+(0[1-9]|1[0-2])/(\d{{2}})\s+([A-Z0-9]+)\s+.+?\s+[@D#2]+\s+({Q})\s+({P})\s+({P})\s+([DC])$',re.I)

@lru_cache(maxsize=4)
def official_records(day):
    try: dt=date.fromisoformat(day)
    except (ValueError,TypeError):return {}
    if dt.isoformat()!=day:return {}
    path=Path(__file__).with_name('b3-exercicios-'+day+'.json.gz')
    if not path.exists():return {}
    with gzip.open(path,'rt',encoding='utf8') as f:data=json.load(f)
    if data.get('day')!=day:return {}
    return data['records']

class ExerciseReviewRequired(ValueError):
    """A nota pode ser conferida, mas não assinada para gravação."""

def inspect_row(line,day,records=None):
    line=''.join(c for c in unicodedata.normalize('NFKD',line) if not unicodedata.combining(c)).upper()
    m=ROW.fullmatch(line.strip()) if len(line)<=1000 else None
    if not m:return {'reason':'Não foi possível conferir todos os campos da linha.'}
    side,kind,month,year,code,qty,unit,total,sign=m.groups()
    if max(map(len,(qty,unit,total)))>18:return {'reason':'Quantidade ou valor fora do intervalo.'}
    decimal=lambda v:Decimal(v.replace('.','').replace(',','.'))
    quantity=int(qty.replace('.',''));price=decimal(unit);gross=decimal(total)
    with localcontext() as ctx:
        ctx.prec=48
        expected=(quantity*price).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    if (not quantity or price<=0 or gross<=0 or gross.as_tuple().exponent!=-2 or sign!=('D' if side=='C' else 'C') or expected!=gross):
        return {'reason':'Quantidade, preço, valor bruto ou sinal divergem na linha.'}
    out=dict(printed=code,side=side,quantity=quantity,unit_price=str(price),gross_cents=int(gross*100))
    r=(official_records(day) if records is None else records).get(code)
    if not r:return dict(out,reason='Vínculo com a ação ainda não confirmado no cadastro deste pregão.')
    ticker,underlying,opt,expiry,strike,isin,*ids=r
    if (opt!=('CALL' if kind=='COMPRA' else 'PUT') or date.fromisoformat(expiry).strftime('%m/%y')!=month+'/'+year
        or Decimal(strike)!=price or not day or expiry<day):
        return dict(out,reason='Tipo, vencimento ou preço diverge do cadastro do pregão.')
    return dict(out,option=ticker,underlying=underlying,underlying_isin=isin,expiry=expiry,kind=opt,identifiers=ids)

def br(value):
    return f'{value:,.2f}'.translate(str.maketrans(',.','.,'))

def describe(line,day):
    data=inspect_row(line,day)
    if 'reason' in data:return data['reason']
    verb='Compra' if data['side']=='C' else 'Venda'
    quantity=f"{data['quantity']:,}".replace(',','.')
    return (f"Cadastro B3 do pregão: {data['printed']} corresponde à série {data['option']}. "
            f"{verb} de {quantity} {data['underlying']} a R$ {br(Decimal(data['unit_price']))} "
            f"(bruto de R$ {br(Decimal(data['gross_cents'])/100)}).")
