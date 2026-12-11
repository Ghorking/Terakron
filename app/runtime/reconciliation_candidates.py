"""P22A isolado: sugestões de correspondência, sem vincular ou conciliar."""
import hashlib
import json
import re
from calendar import monthrange
from collections import defaultdict
from itertools import islice
import database_backend as sqlite3
from datetime import date,timedelta
from difflib import SequenceMatcher
from movement_search import MovementSearch
from planning_search import PlanningSearch
from account_dates import today_in_sao_paulo


class ReconciliationCandidates:
    MAX_CANDIDATES=50
    DEFAULT_WINDOW_DAYS=3

    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def signature(value):
        return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=True,default=str).encode()).hexdigest()

    def find_choice(self, operation, choice, *, allow_cent_difference=False):
        report = self.suggest(operation, choice['window_days'], selected_reference=choice['reference'],
                              allow_cent_difference=allow_cent_difference)
        return next((row for row in report['candidates'] if row['signature']==choice['signature']),None)

    @staticmethod
    def cent_evidence(operation,forecast):
        day=forecast['expected_day']
        actual=operation['day']
        if day[:7]!=actual[:7] or abs((date.fromisoformat(day)-date.fromisoformat(actual)).days)>3:
            return None
        if operation.get('contact_id') and operation['contact_id']==forecast.get('contact_id'):
            return 'Mesmo contato'
        descriptions=[re.sub(r'\s*\([0-9]+/[0-9]+\)$','',MovementSearch.text(row['description']).strip())
                      for row in (operation,forecast)]
        if descriptions[0]!=descriptions[1]:
            return None
        generic={'pix','recebido','credito','importado','debito','pagamento','pagto','cobranca','transf',
                 'transferencia','ted','doc','automatico','compra','visa','cartao','dif','titul'}
        if any(len(word)>2 and word not in generic for word in re.findall(r'[a-z]+',descriptions[0])):
            return 'Mesma descrição'
        return None

    def import_forecast_hints(self, items):
        """Return possible lines without selecting a forecast or reserving it."""
        months=defaultdict(lambda:defaultdict(list))
        for item in items:
            op=item.get('operation')
            if (not op or item['errors'] or op.get('card_id') or op.get('planned') or not op.get('day')
                    or op['kind'] not in ('income','expense','transfer')):
                continue
            actual=date.fromisoformat(op['day'])
            month=(actual.year,actual.month)
            days=monthrange(*month)[1]
            key=(op['kind'],op.get('source_id',op.get('account_id')),op.get('destination_id'),item['cents'])
            window=self.DEFAULT_WINDOW_DAYS
            for day in range(max(1,actual.day-window),min(days,actual.day+window)+1):
                months[month][(*key,day)].append(item)
        hints={}
        search=PlanningSearch(self.accounts,MovementSearch.text)
        for (year,month),keys in months.items():
            start=date(year,month,1)
            end=date(year,month,monthrange(year,month)[1])
            with self.accounts.write_lock:
                for forecast in islice(search.dated_rows(start,end),search.MAX_ROWS):
                    day=int(forecast['expected_day'][-2:])
                    key=(forecast['kind'],forecast.get('source_id',forecast.get('account_id')),
                         forecast.get('destination_id'),abs(forecast['cents']),day)
                    for item in keys.get(key, ()):
                        hints[item['line']]=0
                    kind,source,destination,amount,_=key
                    for near in (amount-1,amount+1):
                        for item in keys.get((kind,source,destination,near,day), ()):
                            if item['line'] not in hints and self.cent_evidence(item['operation'],forecast):
                                hints[item['line']]=1
        return hints

    def suggest(self,operation,window_days=DEFAULT_WINDOW_DAYS,*,selected_reference=None,allow_cent_difference=False):
        if not isinstance(operation,dict) or operation.get('kind') not in ('income','expense','transfer') or operation.get('planned'):
            raise ValueError('Escolha uma operação realizada normalizada para comparar.')
        if type(window_days) is not int or not 0<=window_days<=31:
            raise ValueError('Selecione uma janela de 0 a 31 dias.')
        try:actual=date.fromisoformat(operation.get('day',''))
        except (ValueError,TypeError):raise ValueError('Data efetiva inválida.') from None
        if actual.isoformat()!=operation['day'] or actual>today_in_sao_paulo():raise ValueError('Use uma data efetiva de hoje ou anterior.')
        cents=self.accounts.parse_amount(operation.get('amount'))
        if cents<=0:raise ValueError('Informe um valor positivo.')
        kind=operation['kind'];transfer=kind=='transfer'
        aid=operation.get('source_id') if transfer else operation.get('account_id')
        destination=operation.get('destination_id') if transfer else None
        if type(aid) is not int or aid<1 or (transfer and (type(destination) is not int or destination<1 or destination==aid)):
            raise ValueError('Contas inválidas para comparação.')
        first=(actual-timedelta(days=min(window_days,(actual-date.min).days))).isoformat()
        last=(actual+timedelta(days=min(window_days,(date.max-actual).days))).isoformat()
        description=MovementSearch.text(operation.get('description','')).strip()
        candidates=[]
        prefix='t:' if transfer else 'm:'
        for_realized=selected_reference is None or selected_reference.startswith(prefix)
        for_planning=selected_reference is None or selected_reference.startswith('p:')
        selected_id=None
        if for_realized and selected_reference is not None:
            selected_id=int(selected_reference[len(prefix):])
            for_realized=0<selected_id<=2**63-1
        id_clause={'t:':' AND t.id=?','m:':' AND m.id=?'}[prefix] if selected_id is not None else ''
        id_args=(selected_id,) if selected_id is not None else ()
        rank_args=(actual.isoformat(),description,self.MAX_CANDIDATES+1)
        with self.accounts.write_lock,self.accounts.connect() as db:
            cursor=db.cursor();cursor.row_factory=sqlite3.Row
            db.create_function('candidate_description',1,MovementSearch.text,deterministic=True)
            if transfer:
                sql='''SELECT t.*,e.state AS lifecycle_state,e.revision AS lifecycle_revision,e.reconciled_day
                    FROM transfers t LEFT JOIN lifecycle_entries e ON e.transfer_id=t.id
                    WHERE t.deleted=0 AND t.source_id=? AND t.destination_id=? AND t.cents=? AND t.day BETWEEN ? AND ?'''+id_clause+'''
                    ORDER BY abs(julianday(t.day)-julianday(?)),
                             trim(candidate_description(t.description))<>?,t.day,t.id LIMIT ?'''
                values=(aid,destination,cents,first,last,*id_args,*rank_args)
            else:
                sql='''SELECT m.*,e.state AS lifecycle_state,e.revision AS lifecycle_revision,e.reconciled_day
                    FROM movements m LEFT JOIN lifecycle_entries e ON e.movement_id=m.id
                    WHERE m.deleted=0 AND m.transfer_id IS NULL AND m.account_id=? AND m.cents=? AND m.day BETWEEN ? AND ?'''+id_clause+'''
                    ORDER BY abs(julianday(m.day)-julianday(?)),
                             trim(candidate_description(m.description))<>?,m.day,m.id LIMIT ?'''
                values=(aid,cents if kind=='income' else -cents,first,last,*id_args,*rank_args)
            realized=[dict(r) for r in cursor.execute(sql,values)] if for_realized else []
            names={r[0]:r[1] for r in db.execute('SELECT id,name FROM accounts')}
        more=len(realized)>self.MAX_CANDIDATES
        for row in realized[:self.MAX_CANDIDATES]:
            candidates.append(self._candidate(prefix+str(row['id']),
                row['day'],row['description'],'realized',operation,cents,names,aid,destination,row))
        if for_planning:
            tolerance=int(allow_cent_difference)
            def amount(value):
                return f'{value//100}.{value%100:02d}'
            query=dict(start=[first],end=[last],account_id=[str(aid)],kind=[kind],
                       minimum=[amount(max(1,cents-tolerance))],maximum=[amount(cents+tolerance)])
            search=PlanningSearch(self.accounts,MovementSearch.text);search.PAGE_SIZE=self.MAX_CANDIDATES+1
            selection=selected_reference[2:] if selected_reference else None
            def approved_match(row,value):
                return value==cents or bool(self.cent_evidence(operation,row))
            report=search.report(query,'planned',comparison=(actual,aid,destination,description),selection=selection,
                                 comparison_filter=approved_match if tolerance else None)
            more=more or report['next'] is not None
            for row in report['rows']:
                planned_cents=abs(row['cents'])
                candidate=self._candidate('p:'+row['search_key'],row['day'],row['description'],
                    'planned',operation,planned_cents,names,aid,destination,row)
                if planned_cents!=cents:
                    candidate.update(actual_cents=cents,amount_difference_cents=cents-planned_cents)
                    candidate['reasons'][0]='Mesma natureza e conta · diferença de R$ 0,01'
                    evidence=self.cent_evidence(operation,row)
                    if evidence=='Mesmo contato':candidate['reasons'].append(evidence)
                    candidate['signature']=self.signature([row,operation['day'],cents,aid,destination,kind,evidence])
                candidates.append(candidate)
        candidates.sort(key=lambda r:(bool(r.get('amount_difference_cents')),r['distance_days'],-r['description_similarity'],r['status']!='realized',r['reference']))
        more=more or len(candidates)>self.MAX_CANDIDATES
        return dict(candidates=candidates[:self.MAX_CANDIDATES],more=more,
            ambiguous=len(candidates)>1 or more,requires_user_selection=bool(candidates),
            window_days=window_days,start=first,end=last,
            note='Sugestões não comprovam identidade. Nenhum vínculo, realização ou conciliação foi gravado.')

    def _candidate(self,reference,day,description,status,operation,cents,names,aid,destination,snapshot):
        distance=abs((date.fromisoformat(day)-date.fromisoformat(operation['day'])).days)
        left=MovementSearch.text(operation.get('description','')).strip();right=MovementSearch.text(description).strip()
        generated=left in ('credito importado','debito importado','transferencia importada','')
        similarity=0 if generated else round(SequenceMatcher(None,left,right).ratio(),4)
        reasons=['Mesma natureza, conta e valor' if destination is None else 'Mesmas contas de origem/destino e valor',
                 'Mesma data' if distance==0 else 'Data com diferença de '+str(distance)+' dia(s)']
        if similarity==1:reasons.append('Mesma descrição, sem diferenciar acentos/maiúsculas')
        return dict(reference=reference,status=status,day=day,description=description,cents=cents,
            account=names.get(aid,'Conta'),destination=names.get(destination) if destination else None,
            distance_days=distance,description_similarity=similarity,reasons=reasons,
            signature=self.signature(snapshot),already_reconciled=snapshot.get('lifecycle_state')==3,
            reconciled_day=snapshot.get('reconciled_day'))
