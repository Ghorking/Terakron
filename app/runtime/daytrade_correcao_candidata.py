"""Prévia e recomposição de day trade após correção; candidato isolado."""
import hashlib,hmac,json
from daytrade_multinota import propose
import daytrade_operacao_candidata as operation

def preview(db,note_id,base_revision,token,workspace):
    row=db.execute('SELECT account_id,broker,trading_day FROM investment_notes WHERE id=?',(note_id,)).fetchone()
    if not row:raise ValueError('Nota não encontrada; confira novamente.')
    account,broker,day=row
    rows,notes=operation._snapshot(db,account,broker,day)
    if note_id not in {n['id'] for n in notes}:raise ValueError('Nota não está ativa.')
    remaining=[n for n in notes if n['id']!=note_id]
    recomputed=propose(remaining);allocations=recomputed['day_trade_quantities']
    changes=[]
    for identity,encoded in rows:
        if identity==note_id:continue
        trades=json.loads(encoded)
        for index,trade in enumerate(trades):
            key=(identity,index)
            if key not in allocations:continue
            old=trade.get('day_trade_quantity',0);new=allocations[key]
            if old!=new:
                number=db.execute('SELECT number FROM investment_notes WHERE id=?',(identity,)).fetchone()
                ticker=(trade.get('instrument') or {}).get('ticker') or trade.get('security') or 'Ativo'
                changes.append(dict(note_id=identity,number=number[0] if number else str(identity),ticker=ticker,execution=index,from_day_trade=old,to_day_trade=new,quantity=trade['quantity']))
    payload=[workspace,note_id,base_revision,account,broker,day,rows,changes,recomputed['pending_confirmation']]
    signature=hmac.new(token.encode(),json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(),hashlib.sha256).hexdigest()
    return dict(revision=signature,changes=changes,pending_confirmation=bool(recomputed['pending_confirmation']))

def apply(db,note_id,base_revision,revision,token,workspace,actor,correct,*,confirmed_ambiguity=False):
    if not db.in_transaction:raise ValueError('A correção exige transação.')
    current=preview(db,note_id,base_revision,token,workspace)
    if not isinstance(revision,str) or not hmac.compare_digest(current['revision'],revision):
        raise ValueError('As notas mudaram; confira novamente.')
    if current['pending_confirmation'] and confirmed_ambiguity is not True:
        raise ValueError('Confirme a distribuição entre execuções antes de corrigir.')
    account,broker,day=db.execute('SELECT account_id,broker,trading_day FROM investment_notes WHERE id=?',(note_id,)).fetchone()
    result=correct()
    rows,_=operation._snapshot(db,account,broker,day)
    if note_id in {identity for identity,_ in rows}:raise ValueError('A correção da nota não foi concluída.')
    revised=operation.plan(db,account,broker,day,token,workspace)
    operation.apply(db,account,broker,day,revised['revision'],True,actor,token,workspace)
    rows,_=operation._snapshot(db,account,broker,day)
    saved={identity:json.loads(encoded) for identity,encoded in rows}
    for change in current['changes']:
        trade=saved[change['note_id']][change['execution']]
        if trade.get('day_trade_quantity')!=change['to_day_trade']:
            raise ValueError('A recomposição não corresponde à prévia.')
    return result
