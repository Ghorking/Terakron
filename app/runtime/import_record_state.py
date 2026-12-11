"""Estado financeiro dos registros de importação sem apagar o recibo histórico."""


def active_sql(db, alias='r'):
    if alias not in ('r', 'import_records'):
        raise ValueError('Alias de importação inválido.')
    tables=set()
    # Compile only the known relations, reading no rows. Enumerating the whole
    # schema on every identifier lookup defeats the indexed lookup's bound.
    for name in ('import_batches','movements','transfers','lifecycle_entries',
                 'card_purchases','card_plan_cancellations'):
        try:
            db.execute(f'SELECT 1 FROM {name} LIMIT 0')
        except Exception as error:
            if not str(error).startswith('no such table:'):
                raise
        else:
            tables.add(name)
    if not {'import_batches', 'movements', 'transfers', 'lifecycle_entries'} <= tables:
        return '1'  # Fixtures antigas e leitores sem catálogo financeiro.
    receipt = f"""COALESCE((SELECT json_extract(j.value,'$.record_type')
        FROM import_batches b,json_each(b.result,'$.records') j
        WHERE b.id={alias}.batch_id AND json_extract(j.value,'$.line')={alias}.line LIMIT 1),'')"""
    purchase = '0'
    finite_series = '1'
    if 'card_purchases' in tables:
        canceled = (f'AND NOT EXISTS(SELECT 1 FROM card_plan_cancellations x WHERE x.purchase_id=p.id)'
                    if 'card_plan_cancellations' in tables else '')
        purchase = f'''EXISTS(SELECT 1 FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
            WHERE p.id={alias}.record_id AND e.deleted=0 {canceled})'''
        if 'card_recurring_purchases' in tables:
            finite_series = f'''EXISTS(SELECT 1 FROM card_recurring_purchases rp
                JOIN card_purchases p ON p.id=rp.purchase_id JOIN lifecycle_entries e ON e.id=p.entry_id
                WHERE rp.series_id={alias}.record_id AND e.deleted=0 {canceled})'''
    return f'''(CASE
        WHEN {receipt}='card_purchase' THEN {purchase}
        WHEN {alias}.kind='card_recurring_series' THEN {finite_series}
        WHEN {alias}.kind='card_fixed_series' THEN 1
        WHEN {alias}.kind LIKE 'planned_%' THEN EXISTS(
            SELECT 1 FROM lifecycle_entries e WHERE e.id={alias}.record_id AND e.deleted=0)
        WHEN {alias}.kind='transfer' THEN EXISTS(
            SELECT 1 FROM transfers t WHERE t.id={alias}.record_id AND t.deleted=0)
        WHEN {alias}.kind IN ('income','expense','invoice_refund') THEN EXISTS(
            SELECT 1 FROM movements m WHERE m.id={alias}.record_id AND m.deleted=0)
        ELSE 1 END)'''


def release_deleted_identifier(db, source, external):
    """Permite novo dono do ID, mantendo o ID anterior e o recibo como auditoria.

    O chamador mantém a transação de importação e já recusou IDs ainda ativos.
    O marcador torna a liberação explícita sem remover nenhum lançamento.
    """
    if not external:
        return
    deleted = db.execute(f'''SELECT 1 FROM import_records r
        WHERE r.source=? AND r.external_id=? AND NOT {active_sql(db)} LIMIT 1''',
        (source, external)).fetchone()
    if not deleted:
        return
    columns = {row[1] for row in db.execute('PRAGMA table_info(import_records)')}
    if 'external_superseded' not in columns:
        db.execute('ALTER TABLE import_records ADD COLUMN external_superseded INTEGER NOT NULL DEFAULT 0')
        db.execute('DROP INDEX IF EXISTS import_external_id')
        db.execute('''CREATE UNIQUE INDEX import_external_id ON import_records(source,external_id)
            WHERE external_id IS NOT NULL AND external_superseded=0''')
    db.execute(f'''UPDATE import_records AS r SET external_superseded=1
        WHERE source=? AND external_id=? AND NOT {active_sql(db)}''', (source, external))
