"""Liquidação de uma nota confirmada, na mesma transação do lançamento no Extrato."""
from hashlib import sha256
import json

from account_dates import today_in_sao_paulo
from audit_trail import AuditTrail
from beta_writes import BetaWrites, BoundAccounts
from finance_validation import FinanceValidationError


def table_exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()


def queue_note_pdf(db, note_id, prepared):
    db.execute('''CREATE TABLE IF NOT EXISTS investment_note_pending_pdf(
        note_id INTEGER PRIMARY KEY REFERENCES investment_notes(id),
        name TEXT NOT NULL, mime TEXT NOT NULL, sha256 TEXT NOT NULL, content BLOB NOT NULL)''')
    db.execute('INSERT INTO investment_note_pending_pdf VALUES(?,?,?,?,?)', (note_id,*prepared))


def attach_pending_note_pdf(db, entry_id):
    if not table_exists(db, 'investment_note_pending_pdf') or not table_exists(db, 'investment_note_settlements'):
        return None
    row = db.execute('''SELECT p.note_id,p.name,p.mime,p.sha256,p.content,e.movement_id,e.transfer_id
        FROM investment_note_settlements s
        JOIN investment_note_pending_pdf p ON p.note_id=s.note_id
        JOIN lifecycle_entries e ON e.id=s.entry_id
        WHERE s.entry_id=? AND e.deleted=0''', (entry_id,)).fetchone()
    if not row:
        return None
    note_id,name,mime,digest,raw,movement,transfer = row
    if movement is None and transfer is None:
        return 'pending'
    from attachments import Attachments
    Attachments.migrate(db)
    parent=dict(movement_id=movement,transfer_id=transfer)
    column, identity=Attachments.parent(db,parent)
    existing=db.execute(f'SELECT id,deleted FROM attachments WHERE {column}=? AND sha256=?',
                        (identity,digest)).fetchone()
    if existing and existing[1]:
        raise ValueError('O mesmo PDF está removido no histórico de anexos desse lançamento.')
    if not existing:
        Attachments.insert(db,parent,(name,mime,digest,raw))
    db.execute('DELETE FROM investment_note_pending_pdf WHERE note_id=?',(note_id,))
    return 'attached'


def note_attachment_target(db, note_id):
    from investment_note_actions import correction

    if not table_exists(db, 'investment_notes'):
        raise ValueError('Nota confirmada não encontrada.')
    note = db.execute('SELECT number,broker,trading_day FROM investment_notes WHERE id=?', (note_id,)).fetchone()
    if note is None:
        raise ValueError('Nota confirmada não encontrada.')
    if correction(db, note_id):
        raise ValueError('Esta nota foi estornada.')
    if note[1] not in ('XP','BTG Pactual'):
        raise ValueError('Escolha uma nota de corretagem importada.')
    plan = settlement_plan(db, note_id, None)
    linked = plan.get('existing') or {}
    if linked.get('state') not in ('planned','realized'):
        raise ValueError('Confira o lançamento de liquidação no Histórico antes de anexar o PDF.')
    return dict(zip(('number','broker','trading_day'), note)), linked


def save_note_attachment(db, note_id, expected_note, prepared):
    from attachments import Attachments

    note, linked = note_attachment_target(db, note_id)
    if note != expected_note:
        raise ValueError('A nota mudou. Abra o histórico novamente.')
    entry_id = linked['entry_id']
    name, _, digest, _ = prepared
    if table_exists(db, 'investment_note_pending_pdf'):
        queued = db.execute('SELECT name,sha256 FROM investment_note_pending_pdf WHERE note_id=?', (note_id,)).fetchone()
        if queued and queued[0] != name and queued[1] != digest:
            raise ValueError('Já existe um PDF guardado para este lançamento.')
        if queued:
            return dict(pdf_status=attach_pending_note_pdf(db, entry_id), already_saved=True)
    if linked['state'] == 'realized':
        parent = Attachments.entry_parent(db, entry_id)
        column, identity = Attachments.parent(db, parent)
        Attachments.migrate(db)
        existing = db.execute(f'''SELECT deleted FROM attachments WHERE {column}=? AND (name=? OR sha256=?)
                                  ORDER BY deleted LIMIT 1''', (identity,name,digest)).fetchone()
        if existing:
            if existing[0]:
                raise ValueError('O PDF está removido. Restaure-o pelo histórico de anexos do lançamento.')
            return dict(pdf_status='attached', already_saved=True)
        Attachments.insert(db, parent, prepared)
        return dict(pdf_status='attached', already_saved=False)
    queue_note_pdf(db, note_id, prepared)
    return dict(pdf_status='pending', already_saved=False)


def settlement_plan(db, note_id, account_id, after_movement=None):
    note = None
    if table_exists(db, 'investment_notes'):
        note = db.execute('''SELECT account_id,broker,number,trading_day,settlement_day,net_cents,withholding_cents
            FROM investment_notes WHERE id=?''', (note_id,)).fetchone()
    if note is None:
        raise FinanceValidationError('Nota confirmada não encontrada.')
    from investment_note_actions import correction
    if correction(db,note_id):
        raise FinanceValidationError('A nota foi estornada. Consulte o histórico e os lançamentos do estorno.')
    portfolio, broker, number, trading_day, day, cents, withholding = note
    linked = None
    if table_exists(db, 'investment_portfolios'):
        linked = db.execute('''SELECT b.id FROM investment_portfolios p JOIN accounts b ON b.id=p.bank
            WHERE p.account=? AND b.active=1 AND b.account_type='checking' ''', (portfolio,)).fetchone()
    choices = [portfolio]
    if linked and linked[0]:
        choices.append(linked[0])
    accounts = [dict(id=i, name=name) for i, name in db.execute(
        'SELECT id,name FROM accounts WHERE id IN (' + ','.join('?' for _ in choices)
        + ') AND active=1 ORDER BY id', choices)]
    existing = None
    has_links = table_exists(db, 'investment_note_settlements')
    if has_links:
        row = db.execute('''SELECT s.account_id,s.entry_id,e.account_id,e.kind,e.cents,e.deleted,
                                   e.expected_day,e.realized_day,m.account_id,m.day,m.cents,m.deleted
                            FROM investment_note_settlements s
                            LEFT JOIN lifecycle_entries e ON e.id=s.entry_id
                            LEFT JOIN movements m ON m.id=e.movement_id
                            WHERE s.note_id=?''', (note_id,)).fetchone()
        if row:
            (linked_account, entry, entry_account, kind, amount, deleted, expected, realized,
             movement_account, movement_day, movement_cents, movement_deleted) = row
            if entry is None:
                state = 'zero'
            elif deleted or movement_deleted:
                state = 'deleted'
            elif entry_account != linked_account or kind != ('income' if cents>0 else 'expense') or amount != abs(cents):
                state = 'changed'
            elif realized is None:
                state = 'planned' if expected == day else 'changed'
            else:
                state = 'realized' if (movement_account,movement_day,movement_cents) == (linked_account,day,cents) else 'changed'
            existing = dict(account_id=linked_account, entry_id=entry, state=state)
    if account_id is None:
        available = {a['id'] for a in accounts}
        account_id = (existing['account_id'] if existing else
                      linked[0] if linked and linked[0] in available else portfolio)
    if account_id not in [a['id'] for a in accounts]:
        if not existing or existing['account_id'] != account_id:
            raise FinanceValidationError('Escolha a conta da carteira ou sua conta corrente vinculada.')
        # Uma troca de vínculo ou arquivamento posterior não invalida o histórico.
        historical = db.execute('SELECT name FROM accounts WHERE id=?', (account_id,)).fetchone()
        if historical:
            accounts.append(dict(id=account_id, name=historical[0]))
    unlinked = '''AND NOT EXISTS (SELECT 1 FROM investment_note_settlements s
        JOIN lifecycle_entries e ON e.id=s.entry_id WHERE e.movement_id=m.id)''' if has_links else ''
    if table_exists(db,'investment_fund_debits'):
        unlinked += ''' AND NOT EXISTS (SELECT 1 FROM investment_fund_debits f
            JOIN lifecycle_entries e ON e.id=f.entry_id WHERE e.movement_id=m.id)'''
    if cents>0:
        from investment_disposals import payout_condition
        unlinked += payout_condition(db,'m.id')
        for table in ('investment_disposals','investment_payouts'):
            if table_exists(db,table):
                unlinked += f''' AND NOT EXISTS (SELECT 1 FROM {table} d
                    JOIN lifecycle_entries e ON e.id=d.entry_id WHERE e.movement_id=m.id)'''
    matches = []
    if cents and existing is None:
        matches = [dict(id=i, description=description) for i, description in db.execute(
            '''SELECT m.id,m.description FROM movements m WHERE account_id=? AND day=? AND cents=?
               AND m.id>? AND m.deleted=0 AND m.transfer_id IS NULL ''' + unlinked + ' ORDER BY m.id LIMIT 51',
            (account_id, day, cents, after_movement or 0))]
    result = dict(note_id=note_id, account_id=account_id, accounts=accounts, broker=broker, number=number,
                  trading_day=trading_day, settlement_day=day, net_cents=cents, withholding_cents=withholding, matches=matches[:50],
                  more_matches=len(matches)>50, next_after_movement=matches[49]['id'] if len(matches)>50 else None,
                  after_movement=after_movement, future=day>today_in_sao_paulo().isoformat(), existing=existing)
    result['revision'] = sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result


def settle(db, context, data, check_balance):
    plan = settlement_plan(db, data['note_id'], data['account_id'], data.get('after_movement'))
    existing = plan['existing']
    if existing:
        if existing['account_id'] != data['account_id']:
            raise FinanceValidationError('Esta nota já tem uma liquidação em outra conta.')
        if existing['state'] in ('changed','deleted'):
            raise FinanceValidationError('O lançamento vinculado foi alterado ou excluído. Confira o histórico da nota e o Extrato antes de continuar.')
        if data['choice']=='link':
            linked = db.execute('SELECT movement_id FROM lifecycle_entries WHERE id=?',
                                (existing['entry_id'],)).fetchone()
            if not linked or linked[0] != data.get('movement_id'):
                raise FinanceValidationError('A nota já foi vinculada a outro lançamento. Confira a liquidação registrada.')
        return dict(**existing, already_saved=True)
    if plan['revision'] != data['revision']:
        raise FinanceValidationError('A conta, a data ou o extrato mudou. Confira a liquidação novamente.')
    choice = data['choice']
    movement_id = data.get('movement_id')
    if choice not in ('link','create') or (choice=='link') != (movement_id is not None):
        raise FinanceValidationError('Escolha criar um lançamento ou vincular um existente.')
    if choice=='link' and movement_id not in [m['id'] for m in plan['matches']]:
        raise FinanceValidationError('O lançamento escolhido não corresponde à liquidação.')
    account_id, cents, day = plan['account_id'], plan['net_cents'], plan['settlement_day']
    if choice=='create' and cents>0:
        from investment_disposals import occupied_credit
        if occupied_credit(db,account_id,day,cents,investment_only=True):
            raise FinanceValidationError('Já existe um crédito dessa liquidação vinculado a outra operação de investimento. Confira o Extrato.')
    cash = BoundAccounts(db, context.user_id, 'investment-note-settlement', writable=True)
    lifecycle = cash.entry_lifecycle
    before = BetaWrites._balances(db, (account_id,)) if not plan['future'] else None
    entry_id = None
    if choice=='link':
        entry_id = lifecycle.adopt(movement_id=movement_id)['id']
    elif cents:
        amount = abs(cents)
        operation = dict(account_id=account_id, description='Liquidação '+plan['broker']+' · Nota '+plan['number'],
                         kind='income' if cents>0 else 'expense', amount=f'{amount//100}.{amount%100:02d}')
        if plan['future']:
            entry_id = lifecycle.save(dict(operation, state=1, expected_day=day,
                                           request_key='invest-note-settle-'+str(plan['note_id'])))['id']
        else:
            movement_id = cash.add_movement(dict(operation, day=day))
            entry_id = lifecycle.adopt(movement_id=movement_id)['id']
    stored = db.execute('SELECT evidence FROM investment_note_review WHERE note_id=?', (plan['note_id'],)).fetchone() if table_exists(db, 'investment_note_review') else None
    irrf_entry_id = None
    manual = table_exists(db, 'investment_manual_confirmations') and db.execute(
        "SELECT 1 FROM investment_manual_confirmations WHERE note_id=?", (plan['note_id'],)).fetchone()
    review = json.loads(stored[0])['review'] if stored else {}
    tax = plan['withholding_cents']
    if tax and (manual or review.get('post_irrf') is True and review.get('deduct') is False):
        debit = dict(account_id=account_id, description='IRRF '+plan['broker']+' · Nota '+plan['number'],
                     kind='expense', amount=f'{tax//100}.{tax%100:02d}')
        if plan['future']:
            irrf_entry_id = lifecycle.save(dict(debit, state=1, expected_day=day,
                request_key='invest-note-irrf-'+str(plan['note_id'])))['id']
        else:
            irrf_entry_id = lifecycle.adopt(movement_id=cash.add_movement(dict(debit, day=day)))['id']
    if before is not None and ((choice=='create' and cents) or irrf_entry_id):
        check_balance(before, BetaWrites._balances(db, (account_id,)))
    if irrf_entry_id:
        db.execute('''CREATE TABLE IF NOT EXISTS investment_note_irrf_entries(
            note_id INTEGER PRIMARY KEY REFERENCES investment_notes(id),
            entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id))''')
        db.execute('INSERT INTO investment_note_irrf_entries VALUES(?,?)',(plan['note_id'],irrf_entry_id))
    if not table_exists(db,'investment_note_settlements'):
        db.execute('''CREATE TABLE investment_note_settlements(
            note_id INTEGER PRIMARY KEY REFERENCES investment_notes(id),
            account_id INTEGER NOT NULL REFERENCES accounts(id),
            entry_id INTEGER UNIQUE REFERENCES lifecycle_entries(id))''')
        AuditTrail.install(db,tables=('investment_note_settlements',))
    db.execute('INSERT INTO investment_note_settlements(note_id,account_id,entry_id) VALUES(?,?,?)',
               (plan['note_id'],account_id,entry_id))
    pdf_status=attach_pending_note_pdf(db,entry_id) if entry_id is not None else None
    from investment_payouts import complete_note_entry
    if entry_id is not None:
        complete_note_entry(db, entry_id, 'note_buy' if cents < 0 else 'note_sell')
    if irrf_entry_id:
        complete_note_entry(db, irrf_entry_id, 'note_irrf')
    return dict(account_id=account_id,entry_id=entry_id,already_saved=False,pdf_status=pdf_status)
