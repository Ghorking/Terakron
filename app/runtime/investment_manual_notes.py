"""Manual note drafts and revision history within the workspace transaction."""
from datetime import date
import json
import re
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256

from finance_validation import FinanceValidationError
from investment_notes import eligible_account


OPTIONAL_AT_CONFIRMATION = frozenset(("fees_cents", "expenses_cents", "withholding_cents"))
AMOUNTS = OPTIONAL_AT_CONFIRMATION | {"net_cents"}
FIELDS = AMOUNTS | {"account_id", "number", "trading_day", "settlement_day", "operations"}


def normalize(db, values):
    if not isinstance(values, dict) or not values.keys() <= FIELDS:
        raise FinanceValidationError("Confira os campos da nota manual.")
    account = values.get("account_id")
    if type(account) is not int:
        raise FinanceValidationError("Selecione uma conta de investimento.", field="account_id")
    eligible_account(db, account)
    number = values.get("number")
    if not isinstance(number, str) or not 1 <= len(number.strip()) <= 40:
        raise FinanceValidationError("Informe o número da nota.", field="number")
    note = dict.fromkeys(FIELDS)
    note.update(values, number=number.strip())
    for field in ("trading_day", "settlement_day"):
        value = note[field]
        if value is None and field == "settlement_day":
            continue
        try:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except (ValueError, TypeError):
            raise FinanceValidationError("Confira a data informada.", field=field) from None
    if note["settlement_day"] and note["settlement_day"] < note["trading_day"]:
        raise FinanceValidationError("A liquidação deve ser igual ou posterior ao pregão.", field="settlement_day")
    operations = note["operations"] if note["operations"] is not None else []
    if not isinstance(operations, list) or len(operations) > 20:
        raise FinanceValidationError("Informe até 20 operações por nota.")
    note["operations"] = [normalize_operation(db, item) for item in operations]
    return validate_amounts(note)


def normalize_operation(db, item):
    if not isinstance(item, dict) or item.keys() != {"asset_id", "side", "quantity", "price"}:
        raise FinanceValidationError("Confira os campos da operação.")
    asset, side, quantity, price = (item[k] for k in ("asset_id", "side", "quantity", "price"))
    if type(asset) is not int or side not in ("C", "V") or type(quantity) is not int or not 1 <= quantity <= 10**9:
        raise FinanceValidationError("Selecione o ativo, a operação e uma quantidade inteira positiva.")
    if not isinstance(price,str) or not re.fullmatch(r"[0-9]{1,9}(?:[.,][0-9]{1,8})?",price):
        raise FinanceValidationError("Informe um preço unitário válido.")
    price = Decimal(price.replace(",","."))
    gross = operation_cents(price, quantity)
    if not 1 <= gross <= 99_999_999_999:
        raise FinanceValidationError("Confira o valor bruto da operação.")
    asset_row = db.execute("SELECT kind FROM investment_assets WHERE id=? AND active=1", (asset,)).fetchone() if db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='investment_assets'").fetchone() else None
    if not asset_row or asset_row[0] not in ("Ação", "ETF", "FII", "FIAGRO", "BDR"):
        raise FinanceValidationError("Selecione um ativo elegível para operações à vista.")
    return dict(asset_id=asset, side=side, quantity=quantity, price=str(price))


def operation_cents(price, quantity):
    return int((Decimal(price) * quantity * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def financial_conference(note):
    if not note['settlement_day'] or note['net_cents'] is None or not note['operations']:
        return None
    gross = sum(operation_cents(op['price'],op['quantity']) * (1 if op['side']=='V' else -1)
                for op in note['operations'])
    declared = sum(note[field] or 0 for field in ('fees_cents','expenses_cents'))
    fees = gross - note['net_cents']
    balance = fees - declared
    unclassified = note['fees_cents'] is None or note['expenses_cents'] is None
    return dict(gross_cents=gross, declared_fees_cents=declared, fees_cents=fees,
                unclassified_cost_cents=max(0,balance), net_cents=note['net_cents'],
                valid=0 <= balance and fees <= 99_999_999_999 and (balance == 0 or unclassified))


def validate_amounts(note):
    for field in AMOUNTS:
        value = note[field]
        if value is not None and (type(value) is not int or abs(value) > 99_999_999_999 or (field != "net_cents" and value < 0)):
            raise FinanceValidationError("Confira o valor da nota.", field=field)
    return note


def day_trade_rows(note):
    from daytrade_multinota import propose

    # Manual operations already point to a registered asset. The matcher only
    # needs a stable instrument identifier, independent of its display name.
    operations = note.get("operations") or []
    trades = [dict(op, ticker=str(op["asset_id"]), market="vista") for op in operations]
    allocations = propose([dict(id=0, account_id=note["account_id"], broker="Manual",
                                trading_day=note["trading_day"], trades=trades)])["day_trade_quantities"]
    return [dict(asset_id=op["asset_id"], side=op["side"], line=index+1,
                 day_trade=allocations[(0,index)], regular=op["quantity"]-allocations[(0,index)])
            for index,op in enumerate(operations)]


def save_draft(db, values, actor, *, confirmed_missing=(), draft_id=None, revision=None):
    """Append a validated revision. The caller owns the surrounding write transaction."""
    note = normalize(db, values)
    missing = sorted(field for field, value in note.items() if value is None)
    if set(confirmed_missing) != set(missing):
        raise FinanceValidationError("Confirme os dados faltantes antes de salvar.")
    db.execute("""CREATE TABLE IF NOT EXISTS investment_manual_drafts (
        id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id),
        number TEXT NOT NULL COLLATE NOCASE, trading_day TEXT NOT NULL,
        UNIQUE(account_id, number, trading_day))""")
    db.execute("""CREATE TABLE IF NOT EXISTS investment_manual_draft_revisions (
        draft_id INTEGER NOT NULL REFERENCES investment_manual_drafts(id),
        revision INTEGER NOT NULL, payload TEXT NOT NULL, missing TEXT NOT NULL, actor TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        PRIMARY KEY(draft_id, revision))""")
    if draft_id is not None and (type(draft_id) is not int or draft_id < 1):
        raise FinanceValidationError("Identifique o rascunho que deseja editar.")
    identity = (note["account_id"], note["number"], note["trading_day"])
    existing = db.execute("SELECT id FROM investment_manual_drafts WHERE account_id=? AND number=? AND trading_day=?", identity).fetchone()
    if draft_id is None:
        if existing:
            raise FinanceValidationError("Já existe um rascunho para essa conta, número e pregão.")
        draft_id = db.execute("INSERT INTO investment_manual_drafts(account_id,number,trading_day) VALUES(?,?,?)", identity).lastrowid
        next_revision = 1
    else:
        current = db.execute("SELECT max(revision) FROM investment_manual_draft_revisions WHERE draft_id=?", (draft_id,)).fetchone()[0]
        if current is None or type(revision) is not int or current != revision:
            raise FinanceValidationError("Esse rascunho mudou. Abra a versão atual antes de editar.")
        if not existing or existing[0] != draft_id:
            raise FinanceValidationError("Conta, número e pregão identificam o rascunho.")
        next_revision = current + 1
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_manual_confirmations'").fetchone() and db.execute(
        "SELECT 1 FROM investment_manual_confirmations WHERE draft_id=?", (draft_id,)).fetchone():
        raise FinanceValidationError("Este rascunho já foi confirmado. Edite a nota pelo histórico.")
    db.execute("INSERT INTO investment_manual_draft_revisions(draft_id,revision,payload,missing,actor) VALUES(?,?,?,?,?)",
               (draft_id, next_revision, json.dumps(note, sort_keys=True), json.dumps(missing), actor))
    return {"id": draft_id, "revision": next_revision, "missing": missing, "day_trade_rows": day_trade_rows(note),
            "financial_conference": financial_conference(note)}

def load_draft(db, draft_id):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_manual_draft_revisions'").fetchone():
        return None
    row = db.execute("""SELECT revision,payload,missing FROM investment_manual_draft_revisions
        WHERE draft_id=? ORDER BY revision DESC LIMIT 1""", (draft_id,)).fetchone()
    if row is None:
        return None
    note = json.loads(row[1])
    return {"id": draft_id, "revision": row[0], "note": note, "missing": json.loads(row[2]),
            "day_trade_rows": day_trade_rows(note), "financial_conference": financial_conference(note)}

def confirmed_revision(record):
    from hashlib import sha256
    fields = ("account_id", "number", "trading_day", "settlement_day",
              "fees_cents", "withholding_cents", "net_cents")
    return sha256(json.dumps([record[k] for k in fields], ensure_ascii=False).encode()).hexdigest()


def existing_irrf_candidates(db, note_id, withholding_cents, *, entry_id=None):
    from investment_note_actions import correction
    from investment_settlement import table_exists

    if (type(note_id) is not int or not 0 < note_id < 2**63
            or type(withholding_cents) is not int or not 0 < withholding_cents <= 99_999_999_999):
        raise FinanceValidationError('Confira a nota e o valor do IRRF.')
    if not table_exists(db,'investment_note_settlements') or correction(db,note_id):
        return []
    row = db.execute('''SELECT s.account_id,n.settlement_day
        FROM investment_note_settlements s JOIN investment_notes n ON n.id=s.note_id
        WHERE n.id=? AND n.broker='Manual' AND n.withholding_cents=0''',(note_id,)).fetchone()
    if not row:
        return []
    filters = []
    for table in ('investment_note_settlements','investment_note_irrf_entries','investment_note_external_irrf','investment_fund_debits'):
        if table_exists(db,table):
            filters.append(f'NOT EXISTS (SELECT 1 FROM {table} l WHERE l.entry_id=e.id)')
    conditions = ' AND '.join(filters)
    id_filter = ' AND e.id=?' if entry_id is not None else ''
    return [dict(id=i,description=description,day=day,cents=cents,revision=rev) for i,description,day,cents,rev in db.execute(
        f'''SELECT e.id,m.description,m.day,m.cents,e.revision FROM lifecycle_entries e
        JOIN movements m ON m.id=e.movement_id
        WHERE m.account_id=? AND m.day=? AND e.cents=? AND e.account_id=m.account_id
          AND e.kind='expense' AND e.realized_day=m.day AND m.cents=-e.cents
          AND e.state IN (2,3) AND e.deleted=0 AND m.deleted=0 AND m.transfer_id IS NULL
          AND {conditions}{id_filter}
        ORDER BY m.id DESC LIMIT 20''',(*row,withholding_cents,*((entry_id,) if entry_id is not None else ())))]


def edit_confirmed(db, note_id, changes, revision, *, existing_irrf=None):
    from investment_note_actions import correction
    from investment_notes import note_history
    from investment_settlement import table_exists

    note = note_history(db, note_id=note_id)
    if not note or correction(db, note_id):
        raise FinanceValidationError("A nota não está disponível para edição.")
    if revision != confirmed_revision(note):
        raise FinanceValidationError("A nota mudou ou foi estornada. Reabra a conferência.")
    allowed = {"settlement_day", "net_cents", "withholding_cents"}
    if not isinstance(changes, dict) or not changes or not changes.keys() <= allowed:
        raise FinanceValidationError("Confira os dados que deseja corrigir.")
    values = {k: note[k] for k in ("account_id", "number", "trading_day", "settlement_day",
                                  "fees_cents", "withholding_cents", "net_cents")}
    values.update(changes)
    updated = normalize(db, values)
    if any(updated[k] is None for k in allowed):
        raise FinanceValidationError("Informe a liquidação, o líquido e o IRRF da nota confirmada.")
    # r71: a nota e o Extrato são do usuário. Divergência com o lançamento vinculado é aviso, não trava.
    warnings = []
    for table, field, expected_sign in (
        ("investment_note_settlements", "net_cents", 1),
        ("investment_note_irrf_entries", "withholding_cents", -1),
        ("investment_note_external_irrf", "withholding_cents", -1),
    ):
        if not table_exists(db, table):
            continue
        account_column = "l.account_id" if table == "investment_note_settlements" else "e.account_id"
        link = db.execute(f"""SELECT l.entry_id,{account_column},e.kind,e.cents,e.deleted,
                coalesce(e.realized_day,e.expected_day),e.account_id,e.movement_id,
                m.account_id,m.day,m.cents,m.deleted
            FROM {table} l LEFT JOIN lifecycle_entries e ON e.id=l.entry_id
            LEFT JOIN movements m ON m.id=e.movement_id WHERE l.note_id=?""", (note_id,)).fetchone()
        if not link or (updated[field], updated["settlement_day"]) == (note[field], note["settlement_day"]):
            continue
        entry, account, kind, cents, deleted, day, entry_account, movement, m_account, m_day, m_cents, m_deleted = link
        target = expected_sign * updated[field]
        if (entry is None or deleted) and target == 0:
            # 08/12/2026: IRRF zerado com o lançamento já excluído no Extrato não diverge (erro 201).
            continue
        signed = cents if kind == "income" else -(cents or 0)
        if (entry is None or deleted or account != entry_account or (signed, day) != (target, updated["settlement_day"])
                or movement is not None and (m_deleted or (m_account, m_day, m_cents) != (account, day, target))):
            warnings.append("A nota ficou diferente do lançamento vinculado no Extrato. Confira o valor e a data no Extrato, se quiser que fiquem iguais.")
    choices = (note.get("conference") or {}).get("review", {})
    manual = table_exists(db, "investment_manual_confirmations") and db.execute(
        "SELECT 1 FROM investment_manual_confirmations WHERE note_id=?", (note_id,)).fetchone()
    linked_tax = any(table_exists(db,table) and db.execute(
        f'SELECT 1 FROM {table} WHERE note_id=?',(note_id,)).fetchone()
        for table in ('investment_note_irrf_entries','investment_note_external_irrf'))
    requires_charge = (updated["withholding_cents"] != note["withholding_cents"] and updated["withholding_cents"]
        and (manual or choices.get("deduct") is False and choices.get("post_irrf") is True)
        and table_exists(db, "investment_note_settlements")
        and db.execute("SELECT 1 FROM investment_note_settlements WHERE note_id=?", (note_id,)).fetchone()
        and not linked_tax)
    if existing_irrf is not None:
        if (not requires_charge or not manual or type(existing_irrf) is not dict
                or existing_irrf.keys() != {'entry_id','revision'}
                or type(existing_irrf['entry_id']) is not int or not 0 < existing_irrf['entry_id'] < 2**63
                or type(existing_irrf['revision']) is not int
                or updated['settlement_day'] != note['settlement_day']):
            raise FinanceValidationError('Confira o débito escolhido e a data de liquidação.')
        matches = existing_irrf_candidates(db,note_id,updated['withholding_cents'],entry_id=existing_irrf['entry_id'])
        if not matches or matches[0]['revision'] != existing_irrf['revision']:
            raise FinanceValidationError('O débito escolhido mudou ou já está vinculado. Confira novamente.')
        db.execute('CREATE TABLE IF NOT EXISTS investment_note_external_irrf('
                   'note_id INTEGER PRIMARY KEY REFERENCES investment_notes(id),'
                   'entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id))')
        db.execute('INSERT INTO investment_note_external_irrf(note_id,entry_id) VALUES(?,?)',
                   (note_id,existing_irrf['entry_id']))
    elif requires_charge:
        warnings.append("Esta liquidação foi registrada sem lançamento de IRRF. Se houve a cobrança, lance-a no Extrato.")
    db.execute("""UPDATE investment_notes SET settlement_day=?,net_cents=?,withholding_cents=? WHERE id=?""",
               (updated["settlement_day"], updated["net_cents"], updated["withholding_cents"], note_id))
    return {"id": note_id, "revision": confirmed_revision(updated), "warnings": list(dict.fromkeys(warnings))}


def confirm_draft(db, draft_id, revision, actor, *, confirm_day_trade=False, confirmed_missing=()):
    from investment_notes import confirm_note
    from investment_settlement import table_exists

    if type(draft_id) is not int or type(revision) is not int:
        raise FinanceValidationError("Identifique a revisão do rascunho.")
    db.execute("""CREATE TABLE IF NOT EXISTS investment_manual_confirmations (
        draft_id INTEGER PRIMARY KEY REFERENCES investment_manual_drafts(id),
        note_id INTEGER NOT NULL UNIQUE, revision INTEGER NOT NULL)""")
    prior = db.execute("SELECT note_id,revision FROM investment_manual_confirmations WHERE draft_id=?", (draft_id,)).fetchone()
    if prior:
        if prior[1] != revision or not table_exists(db, "investment_notes") or not db.execute(
            "SELECT 1 FROM investment_notes WHERE id=?", (prior[0],)).fetchone():
            raise FinanceValidationError("Este rascunho já foi confirmado. Consulte o histórico.")
        return {"id": prior[0], "already_saved": True}
    draft = load_draft(db, draft_id)
    if not draft or draft["revision"] != revision:
        raise FinanceValidationError("Reabra a versão atual do rascunho antes de confirmar.")
    note = normalize(db, draft["note"])
    missing = set(draft["missing"])
    if missing - OPTIONAL_AT_CONFIRMATION or not note["operations"]:
        raise FinanceValidationError("Informe o líquido, a data de liquidação e pelo menos uma operação antes de confirmar.")
    if (not isinstance(confirmed_missing,(list,tuple))
            or any(type(field) is not str for field in confirmed_missing)
            or set(confirmed_missing) != missing):
        raise FinanceValidationError("Confirme quais taxas, despesas ou valores de IRRF foram deixados em branco.")
    if table_exists(db, "investment_notes") and db.execute(
        "SELECT 1 FROM investment_notes WHERE account_id=? AND number=? COLLATE NOCASE AND trading_day=?",
        (note["account_id"],note["number"],note["trading_day"])).fetchone():
        raise FinanceValidationError("Já existe uma nota com esse número, conta e pregão.", code="203")
    rows = day_trade_rows(note)
    if any(row["day_trade"] for row in rows) and confirm_day_trade is not True:
        raise FinanceValidationError("Confira e confirme as quantidades do day trade antes de confirmar a nota.")
    trades = []
    for op, row in zip(note["operations"],rows):
        asset = op["asset_id"]
        name, = db.execute("SELECT name FROM investment_assets WHERE id=?", (asset,)).fetchone()
        gross = operation_cents(op["price"],op["quantity"])
        trade = dict(asset_id=asset,security=name,side=op["side"],market="vista",quantity=op["quantity"],
                     unit_price=op["price"],gross_cents=gross)
        if row["day_trade"]:
            trade.update(day_trade_quantity=row["day_trade"],regular_quantity=row["regular"])
        trades.append(trade)
    conference = financial_conference(note)
    if not conference['valid']:
        raise FinanceValidationError("O líquido precisa fechar com compras, vendas e taxas. O IRRF informado será lançado separadamente.")
    fees = conference['fees_cents']
    total = sum(t["gross_cents"] for t in trades)
    allocated = cumulative = 0
    for trade in trades:
        cumulative += trade["gross_cents"]
        share = fees * cumulative // total
        trade["fee_cents"] = share - allocated
        allocated = share
    digest = sha256(f"terakron:manual:{draft_id}".encode()).hexdigest()
    result = confirm_note(db, dict(note, broker="Manual", trades=trades, difference_cents=0,
                                  document_sha256=digest, reported_net_cents=note["net_cents"], fees_cents=fees,
                                  withholding_cents=note["withholding_cents"] or 0), actor)
    db.execute("INSERT INTO investment_manual_confirmations VALUES(?,?,?)", (draft_id,result["id"],revision))
    return result


def apply_command(db, action, raw, actor):
    try:
        command = json.loads(raw)
        if not isinstance(command, dict):
            raise ValueError
        if action == "investment-manual-draft":
            if not {"values", "confirmed_missing"} <= command.keys() <= {"values", "confirmed_missing", "draft_id", "revision"}:
                raise ValueError
            if not isinstance(command["confirmed_missing"], list) or not all(isinstance(v, str) for v in command["confirmed_missing"]):
                raise ValueError
            return save_draft(db, actor=actor, **command)
        if action == "investment-manual-confirm" and {"draft_id", "revision"} <= command.keys() <= {"draft_id", "revision", "confirm_day_trade", "confirmed_missing"}:
            return confirm_draft(db, actor=actor, **command)
        if action == "investment-manual-open" and command.keys() == {"draft_id"} and type(command["draft_id"]) is int:
            return {"draft": load_draft(db, command["draft_id"])}
        if action == "investment-manual-open" and command.keys() == {"note_id","withholding_cents"}:
            return {"irrf_candidates": existing_irrf_candidates(db, **command)}
        if action == "investment-manual-edit" and {"note_id", "changes", "revision"} <= command.keys() <= {"note_id","changes","revision","existing_irrf"} and type(command["note_id"]) is int:
            return edit_confirmed(db, **command)
    except FinanceValidationError:
        raise
    except (ValueError, TypeError):
        pass
    raise FinanceValidationError("Confira os campos da nota manual.")
