"""Não chama systemctl. Verifica os comandos e os estados com um gerenciador em memória."""
from subprocess import CompletedProcess
from controlar_servico_terakron import control, SYSTEMCTL


class Manager:
    def __init__(self):
        self.states = {unit: 'active' for unit in (
            'terakron-beta-qa.service', 'terakron-beta-qa.socket',
            'terakron-beta-publica.service', 'terakron-beta-publica.socket',
            'outro-py.service')}
        self.applied = []
        self.failed = None

    def run(self, args, *, check, timeout, text=False, stdout=None):
        assert check and timeout <= 60 and args[0] == SYSTEMCTL, args
        command = args[1]
        if command == 'show':
            unit = args[-1]
            assert text and '--value' in args
            if '--property=LoadState' in args:
                value = 'loaded' if unit in self.states else 'not-found'
            else:
                assert '--property=ActiveState' in args
                value = self.states[unit]
            return CompletedProcess(args,0,value+'\n')
        self.applied.append(args[1:])
        for unit in args[2:]:
            self.states[unit] = 'failed' if unit == self.failed else ('inactive' if command=='stop' else 'active')
        return CompletedProcess(args,0)


def rejects(callback, message):
    try:
        callback()
    except RuntimeError as error:
        assert message in str(error), error
    else:
        raise AssertionError('Operação sem confirmação indevidamente aceita.')


manager = Manager()
expected = ['terakron-beta-qa.socket','terakron-beta-qa.service']
assert control('homologacao','parar',run=manager.run) == dict.fromkeys(expected,'inactive')
assert manager.applied == [['stop',*expected]]
assert [manager.states[unit] for unit in ('terakron-beta-publica.socket','terakron-beta-publica.service','outro-py.service')]==['active']*3
print('APROVADO: parar homologação atinge apenas a unidade e seu socket.')

production = ['terakron-beta-publica.socket','terakron-beta-publica.service']
for unit in production:
    manager.states[unit] = 'inactive'
assert control('producao','reiniciar',run=manager.run) == dict.fromkeys(production,'active')
assert manager.applied[-1] == ['restart',*production]
assert all(manager.states[unit]=='inactive' for unit in expected)
assert manager.states['outro-py.service']=='active'
manager.failed = production[1]
rejects(lambda: control('producao','reiniciar',run=manager.run),'failed')
del manager.states[expected[0]]
operations = list(manager.applied)
rejects(lambda: control('homologacao','parar',run=manager.run),'indisponível')
assert manager.applied == operations
print('APROVADO: reinício seleciona somente o ambiente, confirma as duas unidades e sinaliza falha ou unidade ausente.')
