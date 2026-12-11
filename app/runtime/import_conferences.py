"""Candidato P22D: conferência explícita e atômica de correspondência escolhida."""
import json
import re
from conference_decisions import ConferenceDecisions
from reconciliation_candidates import ReconciliationCandidates
from import_existing_links import ImportExistingLinks
from import_planning_realizations import ImportPlanningRealizations


class ImportConferences:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def choices(data,selected):
        values=data.get('conference_choices',[])
        if not isinstance(values,list) or len(values)>len(selected):raise ValueError('Conferências inválidas.')
        choices={}
        for value in values:
            if not isinstance(value,dict) or set(value)!={'line','reference','signature','window_days','checked','reconciled_day'}:raise ValueError('Conferência inválida.')
            line=value['line'];ref=value['reference']
            if type(line) is not int or line not in selected or line in choices:raise ValueError('Confira somente linhas selecionadas, sem repetição.')
            if not isinstance(ref,str) or not re.fullmatch(r'(?:[mt]:[1-9][0-9]*|p:(?:e:[1-9][0-9]*|[rt]:[1-9][0-9]*:[1-9][0-9]*))',ref):raise ValueError('Correspondência inválida.')
            if value['checked'] is not True:raise ValueError('Confirme explicitamente a conferência.')
            if type(value['window_days']) is not int or not 0<=value['window_days']<=31:raise ValueError('Janela inválida.')
            if not isinstance(value['signature'],str) or not re.fullmatch(r'[0-9a-f]{64}',value['signature']):raise ValueError('Fotografia inválida.')
            ConferenceDecisions.day(value['reconciled_day'],'Data da conferência')
            choices[line]=value
        return choices

    def execute(self,db,operation,choice,source,used,token,line,*,allow_cent_difference=False):
        match=ReconciliationCandidates(self.accounts).find_choice(operation,choice,allow_cent_difference=allow_cent_difference)
        decision=ConferenceDecisions.validate(choice,operation,match)
        linker=ImportExistingLinks(self.accounts)
        if decision['realize']:
            record_id,entry_id,match=ImportPlanningRealizations(self.accounts).realize(db,operation,choice,used,token,line,
                conference=decision,allow_cent_difference=allow_cent_difference)
        else:
            # O fluxo sem conferência continua recusando estado3 do arquivo.
            # Esta cópia é usada somente após validar o aceite explícito acima.
            core=dict(operation);core.pop('lifecycle',None)
            record_id,match=linker.validate(db,core,choice,source,used)
            service=self.accounts.entry_lifecycle
            entry=service.adopt(**{'transfer_id' if operation['kind']=='transfer' else 'movement_id':record_id})
            entry_id=entry['id']
            if not match['already_reconciled']:
                payload={k:entry[k] for k in ('kind','account_id','destination_id','description','category_id','contact_id','payment_method_id','expected_day','realized_day')}
                payload.update(entry_id=entry_id,expected_revision=entry['revision'],amount=f"{entry['cents']//100}.{entry['cents']%100:02d}",
                    state=3,checked=True,reconciled_day=decision['reconciled_day'],request_key='import_conference_'+token+'_'+str(line))
                service.save(payload)
        audit=dict(batch_id=token,line=line,reference=choice['reference'],signature=choice['signature'],
            window_days=choice['window_days'],record_id=record_id,entry_id=entry_id,kind=operation['kind'],
            realized=decision['realize'],existing_day=match['day'],realized_day=decision['realized_day'],reconciled_day=decision['reconciled_day'])
        db.execute("INSERT INTO audit_log(actor,action,entity,operation,after_data) VALUES(audit_actor(),audit_action(),'import_conferences','insert',?)",(json.dumps(audit,ensure_ascii=True),))
        return record_id,entry_id,decision
