"""Cronograma explícito de dívida anterior: não gera despesa ou pagamento."""
from finance_validation import FinanceValidationError
from dataclasses import dataclass
from card_calendar import CardSchedule, integer, iso_day


@dataclass(frozen=True, slots=True)
class OpeningDue:
    day: str
    cents: int
    overdue_at_opening: bool


@dataclass(frozen=True, slots=True)
class OpeningDebtPlan:
    debt_cents: int
    credit_cents: int
    dues: tuple[OpeningDue, ...]
    unallocated_cents: int
    budget_cents: int = 0

    @property
    def projection_complete(self):
        return self.unallocated_cents == 0

    @classmethod
    def prepare(cls, initial_cents, initial_day, dues):
        integer(initial_cents, -CardSchedule.MAX_CENTS, CardSchedule.MAX_CENTS, 'Saldo inicial')
        first = iso_day(initial_day).isoformat() if initial_day is not None else None
        if not isinstance(dues, (list, tuple)) or len(dues) > CardSchedule.MAX_INSTALLMENTS:
            raise FinanceValidationError('Informe um cronograma válido para a dívida anterior.')
        debt = max(0, -initial_cents)
        seen = set()
        result = []
        for item in dues:
            if not isinstance(item, dict):
                raise FinanceValidationError('Informe data e valor de cada vencimento.')
            day = iso_day(item.get('day')).isoformat()
            cents = integer(item.get('cents'), 1, CardSchedule.MAX_CENTS, 'Valor do vencimento')
            if day in seen:
                raise FinanceValidationError('Agrupe os valores do saldo anterior que vencem no mesmo dia.')
            seen.add(day)
            # Dívida anterior pode conter fatura já vencida antes do saldo inicial.
            # Isso é informação histórica; não cria movimento anterior ao início.
            result.append(OpeningDue(day, cents, bool(first and day < first)))
        allocated = sum(row.cents for row in result)
        if allocated > debt:
            raise FinanceValidationError('O cronograma excede a dívida inicial informada.')
        return cls(debt, max(0, initial_cents), tuple(sorted(result, key=lambda row: row.day)),
                   debt - allocated)
