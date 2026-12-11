"""Conferência atômica de lançamentos realizados selecionados."""
from datetime import date
from account_dates import today_in_sao_paulo
from card_purchases import CardPurchases
from card_purchase_edits import CardPurchaseEdits
from finance_validation import FinanceValidationError


def _br(day):
    return '/'.join(reversed(day.split('-'))) if day else ''


def conference_day(expected_day, realized_day, override=None):
    """1.0088 r40 (P_EXTRATO_CONCILIAR_DATA_PADRAO_01): sem data alternativa, concilia na maior
    entre a data prevista e a data de realização. A data alternativa do titular prevalece."""
    if override:
        return override
    days = [day for day in (expected_day, realized_day) if day]
    return max(days) if days else None


def apply_bulk_conference(accounts, db, data, *, cards):
    items = data['items']
    checked = data['reconciled']
    supplied_day = data['day']
    # Data futura é recusada adiante, por lançamento, para listar todos os afetados.
    try:
        override = date.fromisoformat(supplied_day).isoformat() if supplied_day != '' else None
    except (ValueError, TypeError):
        override = accounts.valid_day(supplied_day)
    if type(checked) is not bool or not isinstance(items,list) or not 1 <= len(items) <= 200:
        raise FinanceValidationError('Selecione de 1 a 200 lançamentos realizados.')
    reason = 'Conciliação em lote' if checked else 'Conciliação desfeita em lote'
    today = today_in_sao_paulo().isoformat()
    seen, planned, problems = set(), [], []
    for item in items:
        if not isinstance(item,dict) or set(item) != {'id','revision'}:
            raise FinanceValidationError('A seleção está incompleta. Atualize a lista e selecione os lançamentos novamente.')
        identity, revision = item['id'], item['revision']
        if type(identity) is not int or type(revision) is not int or not 0 < identity < 2**63 or identity in seen:
            raise FinanceValidationError('A seleção contém um lançamento inválido ou repetido. Atualize a lista e tente novamente.')
        seen.add(identity)
        if cards:
            purchase = CardPurchases(accounts).get(identity)
            if db.execute('SELECT 1 FROM card_fixed_instances WHERE purchase_id=?',(identity,)).fetchone():
                raise FinanceValidationError('Confira a ocorrência de cartão recorrente pelo extrato de origem.')
            entry = purchase['entry']
            description = purchase.get('description') or entry.get('description')
        else:
            entry = accounts.entry_lifecycle._get(db,identity)
            description = entry.get('description')
        if (entry['deleted'] or entry['revision'] != revision
                or entry['state'] != (2 if checked else 3) or not entry['realized_day']):
            raise FinanceValidationError('Um lançamento foi alterado ou não está no status exigido. Atualize a lista e confira a seleção.', code='203')
        if not cards:
            # r73: transferência é conciliada a partir de qualquer uma das duas contas (status único, pedido do Wilson).
            # 11/12/2026: pagamento de fatura também (status único, no Extrato do banco ou na fatura do cartão).
            # Compras de cartão seguem no extrato do cartão.
            payment = entry['transfer_id'] is not None and db.execute('SELECT 1 FROM card_payments WHERE transfer_id=?',(entry['transfer_id'],)).fetchone()
            if not payment and db.execute('SELECT 1 FROM cards WHERE account_id IN (?,?)',(entry['account_id'],entry.get('destination_id') or -1)).fetchone():
                raise FinanceValidationError('Compras de cartão são conciliadas no extrato do cartão (página Cartões).')
            # r72: estorno e lançamento estornado também são conciliados (só muda o status de conferência).
            if not entry['movement_id'] and entry['transfer_id'] is None:
                raise FinanceValidationError('Este lançamento ainda não foi realizado. Marque como realizado e concilie.')
        day = None
        if checked:
            day = conference_day(entry['expected_day'], entry['realized_day'], override)
            day = date.fromisoformat(day).isoformat()
            name = '“' + (description or 'Lançamento') + '”'
            if day > today:
                problems.append(f'{name}: a data {_br(day)} é futura; use hoje ou uma data anterior.')
            elif day < entry['realized_day']:
                problems.append(f'{name}: a data alternativa precisa ser igual ou posterior à realização em {_br(entry["realized_day"])}.')
        planned.append((identity, revision, day))
    if problems:
        # Lista todos os lançamentos com problema; nada é gravado até a seleção inteira estar válida.
        header = f'{len(problems)} lançamentos precisam de ajuste:\n' if len(problems) > 1 else ''
        raise FinanceValidationError(header + '\n'.join(problems), field='day')
    for identity, revision, day in planned:
        if cards:
            CardPurchaseEdits(accounts).conference(dict(purchase_id=identity, expected_revision=revision,
                reconciled=checked, day=day, reason=reason))
        else:
            db.execute('''UPDATE lifecycle_entries SET state=?,reconciled_day=?,reason=?,revision=revision+1
                WHERE id=? AND revision=?''',(3 if checked else 2,day if checked else None,reason,identity,revision))
    return dict(count=len(seen), reconciled=checked, days={str(identity): day for identity, _, day in planned} if checked else {})
