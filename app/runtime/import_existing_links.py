"""Vínculo explícito de linhas a realizados, sem criar ou reclassificar dinheiro."""
import json
import re
from reconciliation_candidates import ReconciliationCandidates


class ImportExistingLinks:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def choices(data,selected):
        values=data.get('existing_links',[])
        if not isinstance(values,list) or len(values)>len(selected):raise ValueError('Vínculos inválidos.')
        result={}
        for value in values:
            if not isinstance(value,dict) or set(value)!={'line','reference','signature','window_days'}:raise ValueError('Vínculo inválido.')
            line=value['line']
            if type(line) is not int or line not in selected or line in result:raise ValueError('Vincule somente linhas selecionadas, sem repetição.')
            if not isinstance(value['reference'],str) or not re.fullmatch(r'[mt]:[1-9][0-9]*',value['reference']):raise ValueError('Escolha um realizado existente; previsões exigem outra etapa.')
            if not isinstance(value['signature'],str) or not re.fullmatch(r'[0-9a-f]{64}',value['signature']):raise ValueError('Fotografia do realizado inválida. Compare novamente.')
            if type(value['window_days']) is not int or not 0<=value['window_days']<=31:raise ValueError('Janela do vínculo inválida.')
            result[line]=value
        return result

    def validate(self,db,operation,choice,source,used):
        if operation.get('planned') or operation.get('lifecycle',{}).get('state')==3:
            raise ValueError('O vínculo não realiza previsão nem altera conciliação. Revise o estado da linha.')
        reference=choice['reference']
        if reference in used:raise ValueError('Duas linhas não podem usar o mesmo realizado no lote.')
        match=ReconciliationCandidates(self.accounts).find_choice(operation,choice)
        if not match or match['status']!='realized':raise ValueError('O realizado mudou ou deixou de corresponder. Compare novamente antes de confirmar.')
        record_id=int(reference[2:])
        if db.execute('SELECT 1 FROM import_records WHERE source=? AND kind=? AND record_id=?',(source,operation['kind'],record_id)).fetchone():
            raise ValueError('Este realizado já foi importado ou vinculado nesta fonte. Desmarque a linha.')
        if operation['kind']=='transfer':
            legs=db.execute('SELECT account_id,cents,day,deleted FROM movements WHERE transfer_id=? ORDER BY account_id',(record_id,)).fetchall()
            cents=self.accounts.parse_amount(operation['amount'])
            expected=sorted([(operation['source_id'],-cents,match['day'],0),(operation['destination_id'],cents,match['day'],0)])
            if legs!=expected:raise ValueError('As pontas da transferência divergem. Não é possível vincular.')
        used.add(reference)
        return record_id,match

    @staticmethod
    def audit(db,token,line,kind,record_id,choice,match):
        value=dict(batch_id=token,line=line,kind=kind,record_id=record_id,reference=choice['reference'],
                   signature=choice['signature'],window_days=choice['window_days'],existing_day=match['day'])
        db.execute("INSERT INTO audit_log(actor,action,entity,operation,after_data) VALUES(audit_actor(),audit_action(),'import_links','insert',?)",(json.dumps(value,ensure_ascii=True),))
