from beta_writes import BetaWrites

for data in ({'entry_id': 2**63, 'expected_revision': 1, 'deleted': True},
             {'entry_id': 1, 'expected_revision': 2**63, 'deleted': True},
             {'entry_id': 1, 'expected_revision': 1, 'deleted': 'true'}):
    try:
        BetaWrites._set_deleted_entry(None, None, data, None)
    except ValueError:
        continue
    raise AssertionError('Entrada inválida não foi recusada')
print('APROVADO: limites e tipos de exclusão inválidos recusados.')
