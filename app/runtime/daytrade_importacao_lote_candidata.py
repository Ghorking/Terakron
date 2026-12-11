"""Ensaio de lote atômico com notas já validadas pelo servidor; não implantado."""
import copy,hashlib,hmac,json
from collections import defaultdict
from daytrade_lote_candidato import confer
from daytrade_coordenacao_candidata import confirmed_notes
import daytrade_operacao_candidata as operation

def preview(db,drafts,token,workspace,catalogue_snapshot):
    if not isinstance(drafts,list) or not 1<=len(drafts)<=50:raise ValueError('Confira o lote.')
    grouped=defaultdict(list);identities=set()
    for index,note in enumerate(drafts):
        scope=(note['account_id'],note['broker'],note['trading_day'])
        key=(*scope,note['number'])
        if key in identities:raise ValueError('Nota repetida no lote.')
        identities.add(key);draft=copy.deepcopy(note);draft['id']='rascunho-'+str(index);grouped[scope].append(draft)
    result=[]
    for (account,broker,day),items in sorted(grouped.items()):
        if day not in catalogue_snapshot:raise ValueError('Cadastro B3 ausente para o pregão.')
        existing=confirmed_notes(db,account,broker,day)
        classified=confer([*existing,*items],token,workspace,lambda requested:catalogue_snapshot[requested])
        result.append(dict(scope=[account,broker,day],classification=classified))
    raw=json.dumps([workspace,drafts,result],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return {'groups':result,'signature':hmac.new(token.encode(),raw,hashlib.sha256).hexdigest()}

def confirm(db,drafts,token,workspace,catalogue_snapshot,signature,confirmed,insert_note,actor,confirmed_ambiguity=False):
    if not db.in_transaction or confirmed is not True:raise ValueError('A confirmação deve ocorrer em transação.')
    proposed=preview(db,drafts,token,workspace,catalogue_snapshot)
    if not isinstance(signature,str) or not hmac.compare_digest(signature,proposed['signature']):raise ValueError('O lote mudou; confira novamente.')
    if any(group['classification']['pending_confirmation'] for group in proposed['groups']) and confirmed_ambiguity is not True:
        raise ValueError('Confirme a distribuição parcial entre execuções antes de importar.')
    ids={}
    for index,note in enumerate(drafts):
        saved=insert_note(db,note)
        if not isinstance(saved,dict) or saved.get('already_saved') is not False or type(saved.get('id')) is not int:
            raise ValueError('Nota já cadastrada ou gravação não confirmada; confira o lote.')
        ids['rascunho-'+str(index)]=saved['id']
    for group in proposed['groups']:
        account,broker,day=group['scope'];revision=operation.plan(db,account,broker,day,token,workspace)['revision']
        operation.apply(db,account,broker,day,revision,True,actor,token,workspace)
        expected={ids.get(n['note_id'],n['note_id']):[t['day_trade_quantity'] for t in n['trades']] for n in group['classification']['notes']}
        rows,_=operation._snapshot(db,account,broker,day)
        actual={note_id:[t.get('day_trade_quantity',0) for t in json.loads(encoded)] for note_id,encoded in rows if note_id in expected}
        if actual!=expected:raise ValueError('A classificação mudou; o lote não pode ser gravado.')
    return [ids['rascunho-'+str(i)] for i in range(len(drafts))]
