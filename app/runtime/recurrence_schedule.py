"""P19: calendário em memória, integrado às fontes candidatas do aplicativo.

Identidade é o número da ocorrência. Regras novas não recriam a série,
não realizam pagamentos e não alteram os objetos recebidos.
"""
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from recurrences import Recurrences


def positive(value, label):
    if type(value) is not int or value < 1:
        raise ValueError(label + ' deve ser um inteiro positivo.')
    return value


def day(value):
    if not isinstance(value, str):
        raise ValueError('Informe uma data no formato AAAA-MM-DD.')
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError('Informe uma data válida.') from None
    if parsed.isoformat() != value:
        raise ValueError('Informe uma data no formato AAAA-MM-DD.')
    return parsed


@dataclass(frozen=True)
class ScheduleRule:
    from_number: int
    start: str
    frequency: str
    interval: int

    def __post_init__(self):
        positive(self.from_number, 'Ocorrência')
        day(self.start)
        if not isinstance(self.frequency, str) or self.frequency not in Recurrences.FREQUENCIES:
            raise ValueError('Frequência inválida.')
        if type(self.interval) is not int or not 1 <= self.interval <= 120:
            raise ValueError('Intervalo deve estar entre 1 e 120.')

    def due(self, number):
        positive(number, 'Ocorrência')
        if number < self.from_number:
            raise ValueError('Ocorrência anterior a esta regra.')
        try:
            return Recurrences.occurrence(day(self.start), self.frequency,
                                          self.interval, number - self.from_number + 1)
        except (ValueError, OverflowError):
            raise ValueError('A programação ultrapassa as datas suportadas.') from None


class RecurrenceSchedule:
    """Fotografia imutável das datas de uma única série de qualquer natureza.

    overrides inclui ajustes individuais e datas de planejamentos vinculados.
    realized inclui registros excluídos: sua identidade continua reservada.
    canceled mantém exclusões individuais sem renumerar as demais parcelas.
    """
    MAX_ROWS = 20000

    def __init__(self, rules, count=None, *, overrides=None, realized=(), canceled=()):
        if count is not None and (type(count) is not int or not 1 <= count <= 1200):
            raise ValueError('Quantidade deve estar entre 1 e 1.200 ou sem término.')
        rules = tuple(rules)
        if not rules or any(not isinstance(r, ScheduleRule) for r in rules):
            raise ValueError('Configure a programação da série.')
        if rules[0].from_number != 1 or any(
                a.from_number >= b.from_number for a, b in zip(rules, rules[1:])):
            raise ValueError('As regras devem começar em 1 e seguir a ordem das ocorrências.')
        for index, rule in enumerate(rules):
            if count is not None and rule.from_number > count:
                raise ValueError('Regra fora da quantidade de ocorrências.')
            end = rules[index + 1].from_number - 1 if index + 1 < len(rules) else count
            if end is not None:
                rule.due(end)
            if index and rules[index - 1].due(rule.from_number - 1) >= day(rule.start):
                raise ValueError('A nova frequência deve preservar a ordem dos vencimentos da série.')
        self._rules = rules
        self._starts = tuple(r.from_number for r in rules)
        self._count = count
        exceptions = dict(overrides or {})
        for number, value in exceptions.items():
            self._validate_number(number)
            day(value)
        realized, canceled = tuple(realized), tuple(canceled)
        for number in realized + canceled:
            self._validate_number(number)
        self._realized = frozenset(realized)
        self._canceled = frozenset(canceled)
        if self._realized & self._canceled:
            raise ValueError('Ocorrência realizada não pode ser cancelamento de previsão.')
        for number in self._realized:
            exceptions.setdefault(number, self.scheduled_due(number))
        self._overrides = MappingProxyType(exceptions)

    @classmethod
    def from_plan(cls, plan, **kwargs):
        return cls((ScheduleRule(1, plan['start'], plan['frequency'], plan['interval']),),
                   plan['count'], **kwargs)

    @property
    def rules(self):
        return self._rules

    @property
    def count(self):
        return self._count

    @property
    def overridden_numbers(self):
        return frozenset(self._overrides)

    def is_canceled(self, number):
        self._validate_number(number)
        return number in self._canceled

    def _validate_number(self, number):
        positive(number, 'Ocorrência')
        if self._count is not None and number > self._count:
            raise ValueError('Ocorrência fora da quantidade da série.')

    def scheduled_due(self, number):
        self._validate_number(number)
        return self._rules[bisect_right(self._starts, number) - 1].due(number).isoformat()

    def due(self, number):
        self._validate_number(number)
        return self._overrides[number] if number in self._overrides else self.scheduled_due(number)

    def reprogram(self, number, due, frequency, interval):
        self._validate_number(number)
        if number in self._realized:
            raise ValueError('Ocorrência já realizada. Escolha uma previsão.')
        if number in self._canceled:
            raise ValueError('Restaure a ocorrência antes de reprogramar.')
        rule = ScheduleRule(number, due, frequency, interval)
        # Uma revisão posterior explícita permanece como limite deste trecho.
        rules = tuple(r for r in self._rules if r.from_number != number) + (rule,)
        overrides = dict(self._overrides)
        overrides.pop(number, None)  # A data escolhida é a nova âncora desta ocorrência.
        return type(self)(sorted(rules, key=lambda r: r.from_number), self._count,
                          overrides=overrides, realized=self._realized, canceled=self._canceled)

    def occurrences(self, start, end):
        first, last = day(start), day(end)
        if last < first or (last - first).days >= 366:
            raise ValueError('Selecione um intervalo de até 366 dias.')
        numbers = set()
        for index, rule in enumerate(self._rules):
            anchor = day(rule.start)
            if rule.frequency in ('day', 'week'):
                offset = max(0, (first - anchor).days) // (rule.interval * (7 if rule.frequency == 'week' else 1))
            else:
                offset = max(0, (first.year - anchor.year) * 12 + first.month - anchor.month) // (rule.interval * (12 if rule.frequency == 'year' else 1))
            number = rule.from_number + offset
            stop = self._rules[index + 1].from_number - 1 if index + 1 < len(self._rules) else self._count
            while stop is None or number <= stop:
                try:
                    value = rule.due(number)
                except ValueError:
                    break  # Fim do calendário representável, não truncamento por volume.
                if value > last:
                    break
                if value >= first and number not in self._overrides:
                    numbers.add(number)
                number += 1
                if len(numbers) > self.MAX_ROWS:
                    raise ValueError('Há muitas ocorrências. Reduza o intervalo.')
        for number, value in self._overrides.items():
            if start <= value <= end:
                numbers.add(number)
                if len(numbers) > self.MAX_ROWS:
                    raise ValueError('Há muitas ocorrências. Reduza o intervalo.')
        return sorted((dict(number=n, due=self.due(n), scheduled_due=self.scheduled_due(n),
                            realized=n in self._realized, canceled=n in self._canceled)
                       for n in numbers), key=lambda row: (row['due'], row['number']))
