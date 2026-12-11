"""Para ou reinicia a unidade web e o socket do ambiente escolhido."""
import argparse
import subprocess


UNITS = {
    'homologacao': 'terakron-beta-qa',
    'producao': 'terakron-beta-publica',
}
ACTIONS = {'parar': ('stop', 'inactive'), 'reiniciar': ('restart', 'active')}
SYSTEMCTL = '/usr/bin/systemctl'


def control(environment, action, *, run=subprocess.run):
    base = UNITS[environment]
    socket, service = (f'{base}.{unit}' for unit in ('socket','service'))
    operation, expected = ACTIONS[action]
    units = (socket, service)

    def property_value(unit, name):
        result = run([SYSTEMCTL, 'show', '--no-pager', f'--property={name}', '--value', unit],
                     check=True, timeout=15, text=True, stdout=subprocess.PIPE)
        return result.stdout.strip()

    for unit in units:
        if property_value(unit, 'LoadState') != 'loaded':
            raise RuntimeError(f'A unidade {unit} está indisponível no servidor.')
    run([SYSTEMCTL, operation, *units], check=True, timeout=60)
    states = {unit: property_value(unit, 'ActiveState') for unit in units}
    if any(state != expected for state in states.values()):
        raise RuntimeError('Estado inesperado após a operação. ' +
                           ', '.join(f'{unit} = {state}' for unit,state in states.items()))
    return states


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ambiente', choices=UNITS)
    parser.add_argument('acao', choices=ACTIONS)
    options = parser.parse_args()
    try:
        states = control(options.ambiente, options.acao)
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        parser.exit(1, f'Não foi possível confirmar a operação no ambiente {options.ambiente}. {exc}\n')
    for unit,state in states.items():
        print(f'{unit} = {state}')


if __name__ == '__main__':
    main()
