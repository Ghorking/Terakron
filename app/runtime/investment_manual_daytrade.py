"""Conferência explícita entre notas confirmadas, com recomposição reversível."""
from hashlib import sha256
import json

from daytrade_multinota import propose
from finance_validation import FinanceValidationError


TABLE = "investment_manual_daytrade_links"


def registered(db, table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()


def linked(db, note_id):
    if registered(db, TABLE):
        return db.execute(f"""SELECT first_note,second_note,allocations FROM {TABLE}
            WHERE ? IN (first_note,second_note)""", (note_id,)).fetchone()


def require_unlinked(db, note_id):
    if linked(db, note_id):
        raise FinanceValidationError("Desfaça a associação em Day trade entre notas antes de alterar esta classificação.")


def read_note(db, note_id):
    if type(note_id) is not int or not registered(db, "investment_notes"):
        raise FinanceValidationError("Nota confirmada não encontrada.")
    from investment_note_actions import active_note
    row = db.execute(f"""SELECT id,account_id,broker,number,trading_day,trades_json
        FROM investment_notes WHERE id=? AND {active_note(db)}""", (note_id,)).fetchone()
    if not row:
        raise FinanceValidationError("Nota confirmada não encontrada ou estornada.")
    fields = ("id","account_id","broker","number","trading_day","trades")
    note = dict(zip(fields,row))
    note["trades"] = json.loads(note["trades"])
    note["manual"] = bool(registered(db,"investment_manual_confirmations") and db.execute(
        "SELECT 1 FROM investment_manual_confirmations WHERE note_id=?", (note_id,)).fetchone())
    return note


def public_note(note):
    return {key:note[key] for key in ("id","broker","number","manual")}


def companions(db, note_id):
    note = read_note(db,note_id)
    existing = linked(db,note_id)
    if existing:
        other = existing[1] if existing[0]==note_id else existing[0]
        return {"notes":[public_note(read_note(db,other))],"associated":True,"revision":link_revision(existing)}
    from investment_note_actions import active_note
    peer_filter = ""
    args = [note["account_id"],note["trading_day"],note_id]
    if not note["manual"]:
        manual_candidate = (
            " OR EXISTS(SELECT 1 FROM investment_manual_confirmations m WHERE m.note_id=investment_notes.id)"
            if registered(db,"investment_manual_confirmations") else "")
        peer_filter = f"AND (lower(broker)=lower(?){manual_candidate})"
        args.append(note["broker"])
    free = f"AND NOT EXISTS(SELECT 1 FROM {TABLE} l WHERE investment_notes.id IN (l.first_note,l.second_note))" if registered(db,TABLE) else ""
    candidates = db.execute(f"""SELECT id FROM investment_notes WHERE account_id=? AND trading_day=?
        AND id<>? AND {active_note(db)} {peer_filter} {free} ORDER BY id DESC LIMIT 100""",
        args)
    return {"notes":[public_note(read_note(db,row[0])) for row in candidates],"associated":False}


def link_revision(row):
    return sha256(json.dumps(list(row),ensure_ascii=False).encode()).hexdigest()


def checked_pair(db, first, second):
    if first == second:
        raise FinanceValidationError("Selecione duas notas diferentes.")
    notes = sorted([read_note(db,first),read_note(db,second)],key=lambda note:note["id"])
    a,b = notes
    if (a["account_id"],a["trading_day"]) != (b["account_id"],b["trading_day"]):
        raise FinanceValidationError("Escolha notas da mesma conta e pregão.")
    if not (a["manual"] or b["manual"]) and a["broker"].casefold()!=b["broker"].casefold():
        raise FinanceValidationError("Associe notas da mesma corretora.")
    return notes


def preview(db, first, second):
    from investment_valuation import match_security, registered_securities
    from investment_settlement import table_exists
    notes = checked_pair(db,first,second)
    for note in notes:
        require_unlinked(db,note["id"])
    identifiers = registered_securities(db) if table_exists(db,"investment_assets") else {}
    inputs = []
    for note in notes:
        trades = []
        for trade in note["trades"]:
            quantity = trade["quantity"]-trade.get("day_trade_quantity",0)
            asset = match_security(trade,identifiers)
            trades.append(dict(trade,quantity=quantity,ticker=str(asset[0]) if asset and quantity>0 else None))
        inputs.append(dict(note,broker="associação confirmada",trades=trades))
    allocations = {}
    for first_side, second_side in (("C","V"),("V","C")):
        directional = [dict(adapter,trades=[dict(trade,ticker=trade["ticker"] if trade["side"]==side else None)
                                            for trade in adapter["trades"]])
                       for adapter,side in zip(inputs,(first_side,second_side))]
        allocations.update(propose(directional)["day_trade_quantities"])
    changes = []
    for note in notes:
        for index, trade in enumerate(note["trades"]):
            added = allocations.get((note["id"],index),0)
            if added:
                existing = trade.get("day_trade_quantity",0)
                changes.append(dict(note_id=note["id"],number=note["number"],line=index+1,
                    asset=trade["security"],side=trade["side"],added=added,day_trade=existing+added,
                    regular=trade["quantity"]-existing-added))
    if not changes:
        raise FinanceValidationError("As notas não têm compra e venda disponíveis para o mesmo ativo à vista.")
    signature = sha256(json.dumps([notes,changes],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return {"changes":changes,"revision":signature}


def write_quantities(db,notes,changes,undo=False):
    from audit_trail import AuditTrail
    if not AuditTrail.installed(db,"investment_notes"):
        raise FinanceValidationError("A auditoria das notas precisa estar ativa.")
    for note in notes:
        before=[];after=[]
        for change in changes:
            if change["note_id"] != note["id"]:
                continue
            trade=note["trades"][change["line"]-1]
            current=trade.get("day_trade_quantity",0)
            if undo and current != change["day_trade"]:
                raise FinanceValidationError("A execução mudou. Confira a nota antes de desfazer a associação.")
            quantity=current+(-change["added"] if undo else change["added"])
            before.append(dict(line=change["line"],day_trade=current))
            trade.update(day_trade_quantity=quantity,regular_quantity=trade["quantity"]-quantity)
            after.append(dict(line=change["line"],day_trade=quantity))
        db.execute("UPDATE investment_notes SET trades_json=? WHERE id=?",
                   (json.dumps(note["trades"],ensure_ascii=False),note["id"]))
        db.execute("""INSERT INTO audit_log(actor,action,entity,operation,before_data,after_data)
            VALUES(audit_actor(),?,'investment_notes','update',?,?)""",
            ("investment-manual-daytrade-undo" if undo else "investment-manual-daytrade-link",
             json.dumps(dict(id=note["id"],quantities=before)),json.dumps(dict(id=note["id"],quantities=after))))


def command(db, raw):
    try:
        data=json.loads(raw)
    except (TypeError,ValueError):
        raise FinanceValidationError("Confira a associação de day trade.") from None
    if not isinstance(data,dict) or type(data.get("note_id")) is not int:
        raise FinanceValidationError("Selecione a nota que deseja conferir.")
    action=data.get("action")
    note_id=data["note_id"]
    if action=="list" and data.keys()=={"action","note_id"}:
        return companions(db,note_id)
    if action=="undo" and data.keys()=={"action","note_id","revision"}:
        row=linked(db,note_id)
        if not row:
            raise FinanceValidationError("A associação já foi desfeita.")
        if data["revision"]!=link_revision(row):
            raise FinanceValidationError("A associação mudou. Reabra a conferência antes de desfazer.")
        first,second,raw_changes=row
        write_quantities(db,checked_pair(db,first,second),json.loads(raw_changes),undo=True)
        db.execute(f"DELETE FROM {TABLE} WHERE first_note=?", (first,))
        return {"undone":True}
    other=data.get("other_id")
    if action not in ("preview","confirm") or type(other) is not int:
        raise FinanceValidationError("Selecione a outra nota.")
    plan=preview(db,note_id,other)
    if action=="preview":
        return plan
    if data.get("revision")!=plan["revision"]:
        raise FinanceValidationError("As notas mudaram. Confira novamente a distribuição.")
    notes=checked_pair(db,note_id,other)
    db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE}(
        first_note INTEGER PRIMARY KEY REFERENCES investment_notes(id),
        second_note INTEGER NOT NULL UNIQUE REFERENCES investment_notes(id),
        allocations TEXT NOT NULL, CHECK(first_note<second_note))""")
    write_quantities(db,notes,plan["changes"])
    db.execute(f"INSERT INTO {TABLE} VALUES(?,?,?)",(notes[0]["id"],notes[1]["id"],json.dumps(plan["changes"])))
    return {"associated":True}
