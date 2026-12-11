"""Preview and apply a brokerage note correction in one workspace transaction."""
from hashlib import sha256
import json

from account_dates import today_in_sao_paulo
from audit_trail import AuditTrail
from beta_writes import BetaWrites, BoundAccounts
from finance_validation import FinanceValidationError
from investment_settlement import table_exists


def correction(db, note_id):
    if table_exists(db, 'investment_note_corrections'):
        row = db.execute("""SELECT action,day,number,request_revision,entries,actor
            FROM investment_note_corrections WHERE note_id=?""", (note_id,)).fetchone()
        if row:
            action, day, number, revision, entries, actor = row
            return dict(note_id=note_id, action=action, day=day, number=number,
                        revision=revision, entries=json.loads(entries), actor=actor)


def active_note(db, column='investment_notes.id'):
    if not table_exists(db, 'investment_note_corrections'):
        return '1=1'
    return f"""NOT EXISTS(SELECT 1 FROM investment_note_corrections c
               WHERE c.note_id={column} AND c.action='reverse')"""


def reserved_entry(db, entry_id):
    return table_exists(db, 'investment_note_corrections') and db.execute("""
        SELECT 1 FROM investment_note_corrections c, json_each(c.entries) e
        WHERE json_extract(e.value,'$.entry_id')=?
          AND json_extract(e.value,'$.effect') IN ('exclude','cancel-forecast')
        LIMIT 1""", (entry_id,)).fetchone()


def linked_entries(db, note_id, broker, number, action, accounts, include_linked):
    entries = []
    for table, label in (('investment_note_settlements', 'Liquidação'),
                         ('investment_note_irrf_entries', 'IRRF'),
                         ('investment_note_external_irrf', 'IRRF')):
        if not table_exists(db, table):
            continue
        row = db.execute(f"""SELECT e.id,e.account_id,a.name,e.description,e.cents,e.kind,
            coalesce(e.realized_day,e.expected_day),e.state,e.deleted,e.revision,e.movement_id
            FROM {table} s JOIN lifecycle_entries e ON e.id=s.entry_id
            JOIN accounts a ON a.id=e.account_id WHERE s.note_id=?""", (note_id,)).fetchone()
        if not row:
            continue
        identity, account, name, description, amount, kind, day, state, deleted, revision, movement = row
        # Adoption creates/updates a lifecycle entry, but never inserts the original movement.
        created = table == 'investment_note_irrf_entries'
        if table == 'investment_note_settlements' and table_exists(db, 'audit_log'):
            created = db.execute("""SELECT 1 FROM audit_log WHERE
              action='investment-note-settlement' AND operation='insert'
              AND ((entity='movements' AND json_extract(after_data,'$.id')=?)
                OR (entity='lifecycle_entries' AND json_extract(after_data,'$.id')=?
                  AND json_extract(after_data,'$.movement_id') IS NULL))
              AND json_extract(after_data,'$.description')=? LIMIT 1""",
                (movement, identity, f'{label} {broker} · Nota {number}')).fetchone() is not None
        if deleted:
            effect = 'already-excluded'
        elif not created and not include_linked:
            effect = 'keep-linked'
        elif action == 'delete':
            effect = 'exclude'
        elif movement is None and state in (0, 1):
            effect = 'cancel-forecast'
        else:
            effect = 'reverse'
        entry = dict(entry_id=identity, account_id=account, account=name, description=description,
                     label=label, cents=amount if kind=='income' else -amount, day=day,
                     state=state, expected_revision=revision, effect=effect, preexisting=not created)
        if effect == 'reverse':
            if movement is None:
                raise FinanceValidationError('Confira o lançamento vinculado no Extrato antes de estornar.')
            details = accounts.reversals._preview(db, f'm:{movement}')
            entry.update(reference=details['original']['reference'], reversal_signature=details['signature'],
                         remaining_cents=details['remaining_cents'])
        entries.append(entry)
    return entries


def preview(db, accounts, note_id, action, *, include_linked=False):
    from investment_manual_daytrade import require_unlinked
    require_unlinked(db,note_id)
    if action not in ('delete','reverse'):
        raise FinanceValidationError('Escolha excluir ou estornar a nota.')
    if correction(db, note_id):
        raise FinanceValidationError('Esta nota já foi excluída ou estornada.', code='203')
    note = db.execute("""SELECT number,broker,trading_day,settlement_day,document_sha256,net_cents,trades_json
        FROM investment_notes WHERE id=?""", (note_id,)).fetchone() if table_exists(db, 'investment_notes') else None
    if not note:
        raise FinanceValidationError('Nota importada não encontrada.')
    number, broker, trading_day, settlement_day, document, net, trades = note
    entries = linked_entries(db, note_id, broker, number, action, accounts, include_linked)
    day = today_in_sao_paulo().isoformat()
    result = dict(note_id=note_id, number=number, broker=broker, action=action, day=day, entries=entries,
                  trading_day=trading_day, settlement_day=settlement_day, net_cents=net,
                  trade_count=len(json.loads(trades)))
    result['revision'] = sha256(json.dumps([result,document,trades],sort_keys=True).encode()).hexdigest()
    return result


def apply(db, accounts, data, check_balance):
    note_id, action = data['note_id'], data['action']
    prior = correction(db, note_id)
    if prior and (prior['action'],prior['revision'],prior['actor']) == (action,data['revision'],accounts._context.audit_actor):
        return prior
    plan = preview(db, accounts, note_id, action, include_linked=data.get("include_linked",False))
    if data['revision'] != plan['revision']:
        raise FinanceValidationError('A nota ou seus lançamentos mudaram. Confira novamente.', code='203')
    reason = data['reason'].strip()
    if not 3 <= len(reason) <= 200:
        raise FinanceValidationError('Informe o motivo com 3 a 200 caracteres.')
    db.execute("""CREATE TABLE IF NOT EXISTS investment_note_corrections (
        note_id INTEGER PRIMARY KEY, action TEXT NOT NULL CHECK (action IN ('delete','reverse')),
        day TEXT NOT NULL, number TEXT NOT NULL, request_revision TEXT NOT NULL,
        entries TEXT NOT NULL, reason TEXT NOT NULL, actor TEXT NOT NULL)""")
    AuditTrail.install(db, tables=('investment_note_corrections',))
    ids = {entry['account_id'] for entry in plan['entries']}
    before = BetaWrites._balances(db, ids)
    for entry in plan['entries']:
        effect = entry['effect']
        if effect in ('exclude','cancel-forecast'):
            if entry['state']==3 and data.get('confirm_reconciled') is not True:
                raise FinanceValidationError('Confirme o desfazimento da conciliação dos lançamentos exibidos.')
            BetaWrites._set_deleted_entry(db, accounts,
                dict(entry_id=entry['entry_id'], expected_revision=entry['expected_revision'], deleted=True,
                     reason=reason, confirm_reconciled=data.get('confirm_reconciled',False)),
                check_balance, track_balance=False)
        elif effect=='reverse' and entry['remaining_cents']:
            amount=entry['remaining_cents']
            reversal = accounts.reversals.save(dict(reference=entry['reference'],
                amount=f'{amount//100}.{amount%100:02d}', day=plan['day'], reason=reason,
                signature=entry['reversal_signature'], confirmed=True,
                request_key=f'note-reversal-{note_id}-{entry["entry_id"]}'))
            entry['reversal_id']=reversal['id']
    check_balance(before, BetaWrites._balances(db, ids))
    db.execute("""INSERT INTO investment_note_corrections VALUES(?,?,?,?,?,?,?,audit_actor())""",
        (note_id, action, plan['day'], plan['number'], plan['revision'],
         json.dumps(plan['entries'],ensure_ascii=False),reason))
    if action=='delete':
        for table in ('investment_note_pending_pdf','investment_note_review','investment_note_day_trade_irrf',
                      'investment_note_irrf_entries','investment_note_external_irrf','investment_note_settlements',
                      'investment_note_divergences'):
            if table_exists(db, table):
                db.execute(f'DELETE FROM {table} WHERE note_id=?', (note_id,))
        db.execute('DELETE FROM investment_notes WHERE id=?', (note_id,))
    return correction(db, note_id)
