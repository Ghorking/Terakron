"""Regressões HTTP/SQLCipher das séries fixas criadas na importação."""
from pathlib import Path


fixture = Path(__file__).with_name('qa_importacao_nativa_20261124.py')
setup, marker, _ = fixture.read_text(encoding='utf-8').partition('    edit_card = dict(')
assert marker
cases = r'''
    from unittest.mock import patch
    from card_fixed_series import CardFixedSeries
    from finance_validation import FinanceValidationError

    def preview(source, status, repetition, *, amount='24,90', **overrides):
        values = dict(repeticao_cartao=repetition, frequencia_cartao='month', intervalo_cartao='1', **overrides)
        result = post('/imports/preview', 200, **payload(source, 'csv', [
            ('data', 'descricao', 'tipo', 'valor', 'estado'),
            ('04/05/2026', source, 'despesa', amount, status),
        ]), default_card_id=card, corrections=[dict(line=2, values=values)])
        return result

    def commit(view, expected=201):
        return post('/imports/commit', expected, preview_id=view['preview_id'], lines=[2], allow_duplicates=False)

    def statement(month):
        return request(workspace+f'/card-statement/{card}', 200, query='month='+month)[0]

    def counts():
        with app.api.writes.finance.bound(cookie.split('=', 1)[1], logged['workspace']) as (db, _):
            return tuple(db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in
                         ('card_fixed_series', 'card_recurring_series', 'card_purchases', 'import_records'))

    assert preview('Recorrência com parcelas QA', 'realizado', 'fixed', parcelas='3')['rows'][0]['errors']
    view = preview('Serviço mensal QA', 'realizado', 'fixed')
    assert not view['rows'][0]['errors'], view
    before = counts()
    original = CardFixedSeries.create
    def fail_after_creating(service, data):
        original(service, data)
        raise FinanceValidationError('Falha fictícia após criar a recorrência.')
    with patch.object(CardFixedSeries, 'create', fail_after_creating):
        rejected = commit(view, 400)
        assert 'Falha fictícia' in rejected['error'], rejected
    assert counts() == before
    result = commit(view)
    assert commit(view) == result
    assert result['records'][0]['record_type'] == 'card_fixed_series', result
    assert counts() == (before[0]+1, before[1], before[2]+1, before[3]+1)
    assert any(row['description']=='Serviço mensal QA' and row['state']=='Confirmado' for row in statement('2026-05')['rows'])
    assert any(row['description']=='Serviço mensal QA' and row['state']=='Previsto' for row in statement('2027-01')['rows'])
    assert counts() == (before[0]+1, before[1], before[2]+1, before[3]+1)

    plan = preview('Recorrência prevista QA', 'previsto', 'fixed', amount='12,71')
    assert commit(plan)['records'][0]['planned']
    duplicate = preview('Recorrência prevista QA', 'previsto', 'fixed', amount='12,71')
    assert any('início da série fixa' in item for item in duplicate['rows'][0]['duplicates']), duplicate
    commit(duplicate, 400)

    finite = preview('Duas ocorrências QA', 'realizado', 'finite', amount='22,50', ocorrencias_cartao='2')
    assert commit(finite)['records'][0]['record_type']=='card_recurring_series'
    assert any(row['description']=='Duas ocorrências QA' and row['state']=='Previsto' for row in statement('2026-06')['rows'])
    assert not any(row['description']=='Duas ocorrências QA' for row in statement('2026-07')['rows'])
    print('APROVADO: importação de série fixa sem término e finita, reenvio, possível duplicata e reversão atômica.')

    series = result['records'][0]['series_id']
    omission = dict(request_key='excluir-ocorrencia-sem-motivo-qa', series_id=series, number=2)
    quote = post('/card-fixed-delete-preview', 200, **omission)
    post('/card-fixed-delete', 400, **omission, expected_signature='0'*64)
    assert any(row['description']=='Serviço mensal QA' for row in statement('2026-06')['rows'])
    command = dict(omission, expected_signature=quote['signature'])
    deleted = post('/card-fixed-delete', 201, **command)
    assert deleted['deleted'] and post('/card-fixed-delete', 201, **command)==deleted
    assert not any(row['description']=='Serviço mensal QA' for row in statement('2026-06')['rows'])
    assert any(row['description']=='Serviço mensal QA' and row['state']=='Previsto' for row in statement('2026-07')['rows'])
    legacy = dict(omission, request_key='excluir-cliente-anterior-qa', number=3, reason='Motivo legado fictício')
    legacy_quote = post('/card-fixed-delete-preview', 200, **legacy)
    post('/card-fixed-delete', 201, **legacy, expected_signature=legacy_quote['signature'])
    with app.api.writes.finance.bound(cookie.split('=', 1)[1], logged['workspace']) as (db, _):
        assert db.execute('SELECT number,reason FROM card_fixed_omissions WHERE series_id=? ORDER BY number',
                          (series,)).fetchall()==[(2,''),(3,'')]
    print('APROVADO: exclusão de ocorrência sem motivo, assinatura, reenvio, preservação das vizinhas e compatibilidade com o cliente anterior.')
'''
exec(compile(setup+cases, str(fixture), 'exec'))
