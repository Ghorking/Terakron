"""r45/r47: juntar um ativo duplicado em outro, sem perder lançamentos, com prévia, histórico e desfazer.

Move todas as referências do ativo de origem para o de destino dentro de um savepoint. A conferência
(confirm != 'sim') devolve o antes e o depois de cada cadastro e desfaz tudo. Linhas que colidem com
dados do destino e não são repetições interrompem a junção. Cada junção confirmada fica registrada em
investment_asset_merges com as linhas movidas e as descartadas, o que permite desfazer.
"""
import json
try:
    from sqlcipher3 import dbapi2 as sqlite3
except ImportError:  # pragma: no cover
    import sqlite3
from finance_validation import FinanceValidationError

ASSET_COLUMNS = ('asset', 'asset_id', 'target_asset', 'source_asset')
# Linhas repetidas nestas tabelas podem ser descartadas quando o destino já tem o mesmo dado.
DEDUP_TABLES = {'investment_quotes', 'investment_asset_identifiers'}
LOG = 'investment_asset_merges'


def _exists(db, table):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def _references(db):
    found = []
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('investment_assets',?) ORDER BY name", (LOG,)):
        columns = [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]
        fks = {row[3] for row in db.execute(f'PRAGMA foreign_key_list("{table}")') if row[2] == 'investment_assets'}
        for column in columns:
            if column in fks or (column in ASSET_COLUMNS and table.startswith(('investment_', 'fund_', 'note_'))):
                found.append((table, column))
    return found


def _asset(db, asset_id, label):
    row = db.execute('SELECT id,name,kind,active FROM investment_assets WHERE id=?', (asset_id,)).fetchone()
    if not row or not row[3]:
        raise FinanceValidationError(f'Selecione um ativo vigente como {label}.', field='source' if label == 'origem' else 'target')
    return row


def _count(db, table, where, args):
    return db.execute(f'SELECT COUNT(*) FROM {table} WHERE {where}', args).fetchone()[0] if _exists(db, table) else 0


def stats(db, asset):
    """Resumo do cadastro para a prévia: quantidade atual, custo aplicado e operações."""
    quantity = 0.0
    if _exists(db, 'investment_positions'):
        for (value,) in db.execute('''SELECT p.quantity FROM investment_positions p
                WHERE p.asset=? AND p.day=(SELECT MAX(day) FROM investment_positions q WHERE q.asset=p.asset AND q.account=p.account)''', (asset,)):
            try: quantity += float(value)
            except (TypeError, ValueError): pass
    cost = db.execute('SELECT COALESCE(SUM(invested_cents),0) FROM investment_fund_applications WHERE asset=?', (asset,)).fetchone()[0] \
        if _exists(db, 'investment_fund_applications') else 0
    return dict(quantity=format(quantity, 'g'), cost_cents=cost,
                positions=_count(db, 'investment_positions', 'asset=?', (asset,)),
                applications=_count(db, 'investment_fund_debits', 'asset=?', (asset,)),
                disposals=_count(db, 'investment_disposals', 'asset=?', (asset,)),
                payouts=_count(db, 'investment_payouts', 'asset=?', (asset,)),
                quotes=_count(db, 'investment_quotes', 'asset=?', (asset,)),
                fixed_terms=bool(_count(db, 'investment_fixed_titles', 'asset=?', (asset,))))


def merge(db, source, target, confirm):
    try:
        source, target = int(source), int(target)
    except (TypeError, ValueError):
        raise FinanceValidationError('Selecione os dois ativos.', field='source')
    if source == target:
        raise FinanceValidationError('Escolha ativos diferentes para juntar.', field='target')
    src, dst = _asset(db, source, 'origem'), _asset(db, target, 'destino')
    before = {'source': stats(db, source), 'target': stats(db, target)}
    # r49: posição informada nas duas no mesmo conta: a mais recente substitui as demais (aviso na prévia).
    overlap = _exists(db, 'investment_positions') and bool(db.execute('SELECT 1 FROM investment_positions a JOIN investment_positions b ON a.account=b.account WHERE a.asset=? AND b.asset=? LIMIT 1', (source, target)).fetchone())
    moved, conflicts, log_moved, log_dropped = {}, [], [], []
    # Posições e seus custos se referem por chave composta: as chaves estrangeiras são conferidas no fim.
    db.execute('PRAGMA defer_foreign_keys=ON')
    db.execute('SAVEPOINT asset_merge')
    try:
        for table, column in _references(db):
            rows = [r[0] for r in db.execute(f'SELECT rowid FROM "{table}" WHERE "{column}"=?', (source,))]
            if not rows:
                continue
            db.execute('SAVEPOINT asset_merge_table')
            try:
                db.execute(f'UPDATE OR IGNORE "{table}" SET "{column}"=? WHERE "{column}"=?', (target, source))
            except sqlite3.IntegrityError as error:
                db.execute('ROLLBACK TO asset_merge_table'); db.execute('RELEASE asset_merge_table')
                conflicts.append(f'{table}: {error}')
                continue
            db.execute('RELEASE asset_merge_table')
            left = [r[0] for r in db.execute(f'SELECT rowid FROM "{table}" WHERE "{column}"=?', (source,))]
            if left and table in DEDUP_TABLES:
                names = [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]
                for rowid in left:
                    values = db.execute(f'SELECT * FROM "{table}" WHERE rowid=?', (rowid,)).fetchone()
                    log_dropped.append([table, dict(zip(names, values))])
                db.execute(f'DELETE FROM "{table}" WHERE "{column}"=?', (source,))
            elif left:
                conflicts.append(f'{table}: {len(left)} registro(s) coincidem com dados do destino na mesma conta e data')
            changed = sorted(set(rows) - set(left))
            if changed:
                log_moved.append([table, column, changed])
                moved[table] = moved.get(table, 0) + len(changed)
        broken = {row[0] for row in db.execute('PRAGMA foreign_key_check')}
        conflicts += [f'{table}: vínculo quebrado' for table in sorted(broken)]
        if conflicts:
            raise FinanceValidationError('Não foi possível juntar sem perder dados. Revise antes de juntar:\n' + '\n'.join(conflicts), field='target')
        db.execute("UPDATE investment_assets SET active=0,name=?,revision=revision+1 WHERE id=?",
                   (f'{src[1]} (juntado em {dst[1]} #{dst[0]})'[:250], source))
        db.execute('UPDATE investment_assets SET revision=revision+1 WHERE id=?', (target,))
        after = stats(db, target)
        merge_id = None
        if confirm == 'sim':
            db.execute(f'''CREATE TABLE IF NOT EXISTS {LOG}(id INTEGER PRIMARY KEY, day TEXT NOT NULL DEFAULT (date('now')),
                source INTEGER NOT NULL, target INTEGER NOT NULL, source_name TEXT NOT NULL, moved TEXT NOT NULL,
                dropped TEXT NOT NULL, undone_day TEXT)''')
            merge_id = db.execute(f'INSERT INTO {LOG}(source,target,source_name,moved,dropped) VALUES(?,?,?,?,?)',
                                  (source, target, src[1], json.dumps(log_moved), json.dumps(log_dropped, ensure_ascii=False))).lastrowid
    except Exception:
        db.execute('ROLLBACK TO asset_merge'); db.execute('RELEASE asset_merge')
        raise
    result = {'source': {'id': src[0], 'name': src[1], 'kind': src[2]},
              'target': {'id': dst[0], 'name': dst[1], 'kind': dst[2]},
              'before': before, 'after': after, 'position_overlap': overlap, 'moved': moved, 'total': sum(moved.values()),
              'confirmed': confirm == 'sim', 'merge_id': merge_id}
    if confirm != 'sim':
        db.execute('ROLLBACK TO asset_merge')
    db.execute('RELEASE asset_merge')
    return result


def history(db):
    if not _exists(db, LOG):
        return []
    return [dict(id=i, day=d, source=s, target=t, source_name=n, undone_day=u) for i, d, s, t, n, u in db.execute(
        f'SELECT id,day,source,target,source_name,undone_day FROM {LOG} ORDER BY id DESC LIMIT 50')]


def undo(db, merge_id):
    """Devolve ao cadastro de origem as linhas movidas e as descartadas, e o reativa com o nome original."""
    try:
        merge_id = int(merge_id)
    except (TypeError, ValueError):
        raise FinanceValidationError('Junção inválida.')
    row = db.execute(f'SELECT source,target,source_name,moved,dropped,undone_day FROM {LOG} WHERE id=?', (merge_id,)).fetchone() \
        if _exists(db, LOG) else None
    if not row:
        raise FinanceValidationError('Junção não encontrada.')
    source, target, name, moved, dropped, undone = row
    if undone:
        raise FinanceValidationError('Esta junção já foi desfeita.')
    if db.execute('SELECT 1 FROM investment_assets WHERE name=? AND id<>?', (name, source)).fetchone():
        raise FinanceValidationError('Já existe outro ativo com o nome original. Renomeie-o antes de desfazer.')
    db.execute('PRAGMA defer_foreign_keys=ON')
    db.execute('SAVEPOINT asset_unmerge')
    try:
        for table, column, rowids in json.loads(moved):
            for start in range(0, len(rowids), 500):
                part = rowids[start:start + 500]
                db.execute(f'UPDATE "{table}" SET "{column}"=? WHERE "{column}"=? AND rowid IN ({",".join("?" * len(part))})',
                           (source, target, *part))
        for table, values in json.loads(dropped):
            columns = ','.join(f'"{key}"' for key in values)
            db.execute(f'INSERT OR IGNORE INTO "{table}"({columns}) VALUES({",".join("?" * len(values))})', tuple(values.values()))
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise FinanceValidationError('Os dados mudaram desde a junção e não podem voltar sem conflito.')
        db.execute('UPDATE investment_assets SET active=1,name=?,revision=revision+1 WHERE id=?', (name, source))
        db.execute('UPDATE investment_assets SET revision=revision+1 WHERE id=?', (target,))
        db.execute(f"UPDATE {LOG} SET undone_day=date('now') WHERE id=?", (merge_id,))
    except Exception:
        db.execute('ROLLBACK TO asset_unmerge'); db.execute('RELEASE asset_unmerge')
        raise
    db.execute('RELEASE asset_unmerge')
    return {'undone': merge_id, 'source': source}


# r47: pares marcados como "Não são o mesmo" deixam de aparecer no aviso de possíveis duplicados.
def dismiss(db, source, target):
    try:
        pair = sorted((int(source), int(target)))
    except (TypeError, ValueError):
        raise FinanceValidationError('Selecione os dois ativos.')
    if pair[0] == pair[1]:
        raise FinanceValidationError('Escolha ativos diferentes.')
    db.execute('CREATE TABLE IF NOT EXISTS investment_asset_distinct(first INTEGER NOT NULL, second INTEGER NOT NULL, PRIMARY KEY(first,second))')
    db.execute('INSERT OR IGNORE INTO investment_asset_distinct VALUES(?,?)', pair)
    return {'saved': True}


def dismissed(db):
    if not _exists(db, 'investment_asset_distinct'):
        return []
    return [list(row) for row in db.execute('SELECT first,second FROM investment_asset_distinct')]
