"""Extensões do fluxo de notas de corretagem, instaladas uma vez na inicialização.

Antes da 1.0087 r38 estes módulos eram carregados por caminho a partir de
outputs/layouts-notas. A ordem abaixo é a mesma usada até a r36 e importa:
cada etapa envolve a função instalada pela etapa anterior.
"""
from threading import Lock

_lock = Lock()
_installed = False

ORDER = (
)


def install_all():
    """Instala as extensões na ordem fixa; chamadas repetidas não reinstalam."""
    global _installed
    from importlib import import_module
    with _lock:
        if _installed:
            return False
        for module, function in ORDER:
            getattr(import_module(module), function)()
        _installed = True
        return True
