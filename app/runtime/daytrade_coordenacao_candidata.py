"""Integração experimental para notas já gravadas; não instalar na aplicação."""
import hmac,json
from daytrade_lote_candidato import confer
import daytrade_operacao_candidata as operation

def confirmed_notes(db,account,broker,day):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_notes'").fetchone():return []
    rows,_=operation._snapshot(db,account,broker,day)
    has_review=bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_note_review'").fetchone())
    notes=[]
    has_number='number' in {column[1] for column in db.execute('PRAGMA table_info(investment_notes)')}
    from investment_notes import divergences
    gaps=divergences(db,{row[0] for row in rows})
    for note_id,encoded in rows:
        trades=json.loads(encoded)
        if trades and all(t.get('market')=='futuros' for t in trades):continue
        if any(t.get('market') not in ('vista','fracionario','opcao de compra','opcao de venda') for t in trades):
            raise ValueError('A nota anterior contém mercados que exigem conferência separada.')
        if not has_review:raise ValueError('As notas anteriores precisam de conferência financeira registrada.')
        record=db.execute('SELECT document_sha256,net_cents'+(',number' if has_number else '')+' FROM investment_notes WHERE id=?',(note_id,)).fetchone()
        evidence=db.execute('SELECT evidence FROM investment_note_review WHERE note_id=?',(note_id,)).fetchone()
        if not record or not evidence:raise ValueError('Nota anterior sem conferência financeira registrada.')
        stored=json.loads(evidence[0]);review=stored.get('review',{})
        notes.append(dict(id=note_id,number=record[2] if has_number else str(note_id),account_id=account,broker=broker,trading_day=day,document_sha256=record[0],
                          reported_net_cents=record[1],difference_cents=gaps.get(note_id,{}).get('difference_cents',0),rounded_average_lines=stored.get('rounded_average_lines',()),review=review,trades=trades))
    return notes

def plan(db,account,broker,day,token,workspace,catalogue_snapshot):
    # O catálogo é carregado e validado pelo servidor antes da transação.
    if day not in catalogue_snapshot:raise ValueError('Cadastro B3 ausente para o pregão.')
    notes=confirmed_notes(db,account,broker,day)
    classified=confer(notes,token,workspace,lambda requested:catalogue_snapshot[requested])
    revision=operation.plan(db,account,broker,day,token,workspace)['revision']
    return {'revision':revision,'classification':classified}

def apply(db,account,broker,day,token,workspace,catalogue_snapshot,revision,signature,confirmed,actor):
    if not db.in_transaction:raise ValueError('Operação deve estar em transação.')
    current=plan(db,account,broker,day,token,workspace,catalogue_snapshot)
    if not isinstance(signature,str) or not hmac.compare_digest(signature,current['classification']['signature']):
        raise ValueError('A conferência mudou; revise as notas novamente.')
    return operation.apply(db,account,broker,day,revision,confirmed,actor,token,workspace)
