"""CANDIDATO ISOLADO: realizar previsão escolhida, somente QA fictício."""
import json
import re
from reconciliation_candidates import ReconciliationCandidates


class ImportPlanningRealizations:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def choices(data,selected):
        values=data.get('planning_realizations',[])
        if not isinstance(values,list) or len(values)>len(selected):raise ValueError('Realizações escolhidas inválidas.')
        result={}
        for value in values:
            if not isinstance(value,dict) or set(value)!={'line','reference','signature','window_days'}:raise ValueError('Realização escolhida inválida.')
            line=value['line']
            if type(line) is not int or line not in selected or line in result:raise ValueError('Realize somente linhas selecionadas, sem repetição.')
            if not isinstance(value['reference'],str) or not re.fullmatch(r'p:(?:e:[1-9][0-9]*|[rt]:[1-9][0-9]*:[1-9][0-9]*)',value['reference']):raise ValueError('Escolha uma previsão datada válida.')
            if not isinstance(value['signature'],str) or not re.fullmatch(r'[0-9a-f]{64}',value['signature']):raise ValueError('Fotografia da previsão inválida.')
            if type(value['window_days']) is not int or not 0<=value['window_days']<=31:raise ValueError('Janela da realização inválida.')
            result[line]=value
        return result

    def realize(self,db,operation,choice,used,token,line,*,conference=None,allow_cent_difference=False):
        if conference is not None and (conference.get('realize') is not True or conference.get('state')!=3):raise ValueError('Conferência da previsão inválida.')
        if operation.get('planned') or conference is None and operation.get('lifecycle',{}).get('state')==3:raise ValueError('Realizar previsão nesta etapa não concilia. Revise a linha para Confirmado.')
        reference=choice['reference']
        if reference in used:raise ValueError('Duas linhas não podem realizar a mesma previsão.')
        match=ReconciliationCandidates(self.accounts).find_choice(operation,choice,
            allow_cent_difference=allow_cent_difference)
        if not match or match['status']!='planned':raise ValueError('A previsão mudou ou foi realizada/cancelada. Compare novamente.')
        parts=reference.split(':');service=self.accounts.entry_lifecycle
        if parts[1]=='e':current=service._get(db,int(parts[2]))
        else:current=self.accounts.occurrence_lifecycle.peek(operation['kind'],int(parts[2]),int(parts[3]))
        if current['realized'] or current['deleted'] or not current['expected_day']:raise ValueError('Escolha uma previsão datada e ainda não realizada.')
        payload={k:current[k] for k in ('kind','account_id','destination_id','description','category_id','contact_id','payment_method_id','expected_day')}
        effective=match.get('actual_cents',current['cents'])
        payload.update(amount=f"{effective//100}.{effective%100:02d}",state=2,realized_day=operation['day'],reconciled_day=None,
                       expected_revision=current['revision'],confirm_realization=True,request_key='import_plan_'+token+'_'+str(line))
        if conference is not None:payload.update(state=3,checked=True,reconciled_day=conference['reconciled_day'])
        if parts[1]=='e':result=service.save(dict(payload,entry_id=current['id']),realization=conference is None)
        else:
            payload.update(occurrence_kind=operation['kind'],recurrence_id=int(parts[2]),number=int(parts[3]),occurrence_signature=current['occurrence_signature'],apply_next=False)
            result=self.accounts.occurrence_lifecycle.save(payload,realization=conference is None)
        if 'actual_cents' in match:
            evidence=dict(batch_id=token,line=line,entry_id=result['id'],reference=reference,
                          expected_day=current['expected_day'],realized_day=operation['day'],
                          planned_cents=current['cents'],actual_cents=effective)
            db.execute("""INSERT INTO audit_log(actor,action,entity,operation,after_data)
                VALUES(audit_actor(),audit_action(),'import_planning_realizations','insert',?)""",
                (json.dumps(evidence),))
        used.add(reference)
        return result['transfer_id'] if operation['kind']=='transfer' else result['movement_id'],result['id'],match
