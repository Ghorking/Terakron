"""Calendário da Câmara B3 para sugerir a liquidação de futuros."""
from datetime import date, timedelta

# Calendário oficial B3 (Listado), incluindo o comunicado de 02/12/2026.
# https://www.b3.com.br/pt_br/solucoes/plataformas/puma-trading-system/para-participantes-e-traders/calendario-de-negociacao/feriados/
CLOSED = {
    2026: frozenset(('01-01', '02-16', '02-17', '04-03', '04-21', '05-01',
                     '06-04', '09-07', '10-12', '11-02', '11-20', '12-24', '12-25', '12-31')),
    2027: frozenset(('01-01', '02-08', '02-09', '03-26', '04-21', '05-01',
                     '05-27', '09-07', '10-12', '11-02', '11-15', '11-20', '12-24', '12-25', '12-31')),
}


def next_settlement_day(trading_day):
    day = date.fromisoformat(trading_day) + timedelta(days=1)
    while day.year in CLOSED:
        if day.weekday() < 5 and day.isoformat()[5:] not in CLOSED[day.year]:
            return day.isoformat()
        day += timedelta(days=1)
    return None
