"""Protótipo puro P20: calendário e rateio, sem banco, saldo ou realização."""
from finance_validation import FinanceValidationError
import calendar
from dataclasses import dataclass
from datetime import date,timedelta


def integer(value,minimum,maximum,label):
    if type(value) is not int or not minimum<=value<=maximum:
        raise FinanceValidationError(label+' inválido.')
    return value


def iso_day(value):
    try:parsed=date.fromisoformat(value)
    except (ValueError,TypeError):raise FinanceValidationError('Data da compra inválida.') from None
    if parsed.isoformat()!=value:raise FinanceValidationError('Data da compra deve usar AAAA-MM-DD.')
    return parsed


def anchored_month(origin,offset,anchor):
    year,month=divmod(origin.year*12+origin.month-1+offset,12)
    if not 1<=year<=9999:raise FinanceValidationError('Calendário ultrapassa o limite de anos.')
    month+=1
    return date(year,month,min(anchor,calendar.monthrange(year,month)[1]))


@dataclass(frozen=True,slots=True)
class BillingRules:
    closing_day:int
    due_day:int
    on_closing_day:str

    def __post_init__(self):
        integer(self.closing_day,1,31,'Dia do fechamento')
        integer(self.due_day,1,31,'Dia do vencimento')
        if self.on_closing_day not in ('current','next'):
            raise FinanceValidationError('Escolha explicitamente a fatura para compras no fechamento.')

    def cycle_for(self,purchased):
        close=anchored_month(purchased,0,self.closing_day)
        if purchased>close or (purchased==close and self.on_closing_day=='next'):
            close=anchored_month(close,1,self.closing_day)
        return self.cycle(close)

    def cycle(self,closing):
        due=anchored_month(closing,0,self.due_day)
        if due<=closing:due=anchored_month(closing,1,self.due_day)
        return BillingCycle(closing,due)

    def recurring_cycle(self,start,frequency,interval,number,*,field):
        from recurrences import Recurrences
        try:
            day=Recurrences.occurrence(start,frequency,interval,number)
            return day,self.cycle_for(day)
        except (ValueError,OverflowError):
            raise FinanceValidationError('A série ultrapassa o calendário de faturas. Reduza o intervalo ou a quantidade de ocorrências.',field=field) from None


@dataclass(frozen=True,slots=True)
class BillingCycle:
    closing:date
    due:date

    @property
    def first_day_after_closing(self):
        try:return self.closing+timedelta(days=1)
        except OverflowError:raise FinanceValidationError('Calendário ultrapassa o limite de anos.') from None


@dataclass(frozen=True,slots=True)
class Installment:
    number:int
    count:int
    cents:int
    cycle:BillingCycle

    @property
    def label(self):return f'{self.number}/{self.count}'


class CardSchedule:
    MAX_INSTALLMENTS=1200  # Mesmo limite superior do calendário recorrente existente.
    MAX_CENTS=99999999999  # Limite monetário atual da interface.

    @classmethod
    def plan(cls,purchased,total_cents,count,rules):
        if not isinstance(rules,BillingRules):raise FinanceValidationError('Informe as regras do cartão.')
        purchase_day=iso_day(purchased)
        integer(total_cents,1,cls.MAX_CENTS,'Valor em centavos')
        integer(count,1,cls.MAX_INSTALLMENTS,'Quantidade de parcelas')
        if total_cents<count:raise FinanceValidationError('Cada parcela deve ter ao menos um centavo.', field='amount')
        first=rules.cycle_for(purchase_day);base,remainder=divmod(total_cents,count)
        rows=[]
        for index in range(count):
            close=anchored_month(first.closing,index,rules.closing_day)
            rows.append(Installment(index+1,count,base+(index<remainder),rules.cycle(close)))
        return tuple(rows)
