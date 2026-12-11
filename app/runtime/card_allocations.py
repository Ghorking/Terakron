"""Projeção econômica por parcela; sem persistência ou marcação de realizado."""
from finance_validation import FinanceValidationError
from dataclasses import dataclass
from card_calendar import CardSchedule, integer


@dataclass(frozen=True, slots=True)
class PurchaseAllocation:
    purchase_ref: str
    category_id: int | None
    number: int
    count: int
    cents: int
    closing: str
    due: str

    @property
    def month(self):
        # Competência da fatura representada pelo mês do vencimento.
        return self.due[:7]


@dataclass(frozen=True, slots=True)
class PurchaseProjection:
    reference: str
    total_cents: int
    allocations: tuple[PurchaseAllocation, ...]

    @classmethod
    def prepare(cls, reference, purchased, total_cents, count, rules, category_id=None):
        if not isinstance(reference, str) or not reference.strip() or len(reference) > 160:
            raise FinanceValidationError('Referência da compra inválida.')
        if category_id is not None:
            integer(category_id, 1, 2**63-1, 'Categoria')
        schedule = CardSchedule.plan(purchased, total_cents, count, rules)
        allocations = tuple(PurchaseAllocation(
            reference.strip(), category_id, row.number, row.count, row.cents,
            row.cycle.closing.isoformat(), row.cycle.due.isoformat(),
        ) for row in schedule)
        return cls(reference.strip(), total_cents, allocations)


class AllocationProjection:
    """Cada compra aparece uma vez; pagamentos não são entradas desta projeção."""

    @staticmethod
    def monthly(purchases):
        seen = set()
        totals = {}
        for purchase in purchases:
            if not isinstance(purchase, PurchaseProjection):
                raise FinanceValidationError('Informe somente projeções de compras.')
            if purchase.reference in seen:
                raise FinanceValidationError('Compra repetida na projeção.')
            seen.add(purchase.reference)
            for row in purchase.allocations:
                key = row.month, row.category_id
                totals[key] = totals.get(key, 0) + row.cents
        return totals
