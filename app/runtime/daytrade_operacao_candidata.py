"""Protótipo isolado, somente para testes em SQLite fictício."""
import hashlib,hmac,json
from daytrade_multinota import propose

def _snapshot(db,account,broker,day):
    columns={row[1] for row in db.execute('PRAGMA table_info(investment_notes)')}
    if 'active' in columns:
        active='n.active=1'
    else:
        from investment_note_actions import active_note
        active=active_note(db,'n.id')
    rows=db.execute(f'SELECT n.id,n.trades_json FROM investment_notes n WHERE n.account_id=? AND n.broker=? AND n.trading_day=? AND {active} ORDER BY n.id',(account,broker,day)).fetchall()
    notes=[]
    for note_id,encoded in rows:
        trades=json.loads(encoded);parts=[]
        for t in trades:
            instrument=t.get('instrument') or {}
            parts.append(dict(market=t.get('market'),side=t.get('side'),quantity=t.get('quantity'),unit_price=t.get('unit_price'),
                ticker=instrument.get('ticker') if instrument.get('source')=='COTAHIST' else None,option_month=t.get('option_month')))
        notes.append(dict(id=note_id,account_id=account,broker=broker,trading_day=day,trades=parts))
    return rows,notes

def plan(db,account,broker,day,token,workspace):
    rows,notes=_snapshot(db,account,broker,day)
    message=json.dumps([workspace,account,broker,day,rows],ensure_ascii=False,separators=(',',':')).encode()
    proof=hmac.new(token.encode(),message,hashlib.sha256).hexdigest()
    return {'revision':proof,**propose(notes)}

def apply(db,account,broker,day,revision,confirmed,actor,token,workspace):
    if confirmed is not True:raise ValueError('Confirmação explícita necessária.')
    if not db.in_transaction:raise ValueError('Operação deve estar em transação.')
    rows,notes=_snapshot(db,account,broker,day);current=plan(db,account,broker,day,token,workspace)
    if not isinstance(revision,str) or not hmac.compare_digest(revision,current['revision']):raise ValueError('As notas mudaram; confira novamente.')
    from audit_trail import AuditTrail
    if not AuditTrail.installed(db,'investment_notes'):
        raise ValueError('Auditoria das notas indisponível; nenhuma alteração foi feita.')
    allocations=current['day_trade_quantities'];changes=[]
    for note_id,encoded in rows:
        trades=json.loads(encoded)
        if not any((note_id,i) in allocations for i in range(len(trades))):continue
        for i,trade in enumerate(trades):
            if (note_id,i) not in allocations:continue
            q=allocations[(note_id,i)]
            trade['day_trade_quantity']=q;trade['regular_quantity']=trade['quantity']-q
        updated=json.dumps(trades,ensure_ascii=False,separators=(',',':'))
        if updated!=encoded:changes.append((note_id,encoded,updated))
    from investment_manual_daytrade import require_unlinked
    for note_id in {note_id for note_id,_ in allocations}:
        require_unlinked(db,note_id)
    for note_id,before,after in changes:
        db.execute('UPDATE investment_notes SET trades_json=? WHERE id=?',(after,note_id))
        def quantities(encoded):
            return [dict(day_trade=t.get('day_trade_quantity'),regular=t.get('regular_quantity')) for t in json.loads(encoded)]
        old=json.dumps(dict(id=note_id,quantidades=quantities(before)),ensure_ascii=False,separators=(',',':'))
        new=json.dumps(dict(id=note_id,quantidades=quantities(after)),ensure_ascii=False,separators=(',',':'))
        db.execute("INSERT INTO audit_log(actor,action,entity,operation,before_data,after_data) VALUES(audit_actor(),'investment-daytrade-reclassify','investment_notes','update',?,?)",(old,new))
    return len(changes)
