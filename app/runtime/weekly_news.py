"""Seleção editorial do boletim e horário de envio em São Paulo."""
from datetime import datetime
import re
from zoneinfo import ZoneInfo


def scheduled_slot(instant):
    local = datetime.fromtimestamp(instant, ZoneInfo('America/Sao_Paulo'))
    if local.weekday() in (2, 6) and (local.hour, local.minute) == (18, 0):
        return local.date().isoformat()
    return None


def version_key(version):
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]+\.[0-9]{4}', version):
        raise ValueError('Versão inválida no histórico do boletim.')
    return tuple(map(int, version.split('.')))


def highlights(history, previous, current):
    """Prioridade editorial 1 vem primeiro. Em empate prevalece a mudança recente."""
    start = version_key(previous) if previous else None
    end = version_key(current)
    ranked = []
    for release, changes in history.items():
        key = version_key(release)
        if key > end or (start is not None and key <= start) or (start is None and key != end):
            continue
        for change in changes:
            priority, text = change['priority'], change['text']
            if type(priority) is not int or priority < 1 or not isinstance(text, str) or not 1 <= len(text.strip()) <= 240:
                raise ValueError('Mudança inválida no histórico do boletim.')
            if re.search(r'(?<!\d)\d+\.\d{4}(?!\d)', text):
                raise ValueError('Retire a numeração da versão do texto do boletim.')
            ranked.append((priority, -key[0], -key[1], text.strip()))
    return list(dict.fromkeys(item[-1] for item in sorted(ranked, key=lambda item: item[:3])))[:5]
