"""Bounded ledger state changes; preview and one outer transaction for the batch."""
import hashlib,json
from account_dates import initial_date_error_for
from finance_validation import FinanceValidationError, INVALID_DATE
from investment_entry_lock import is_locked as investment_locked

INVESTMENT_SKIP = 'Gerado por investimento. Ignorado; altere pela operação no investimento.'


class BulkLedgerStatus:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def validate_account_dates(db, accounts, effective, label):
        for account_id, active, initial_day in accounts:
            if not active:
                raise ValueError('Conta inativa.')
            if initial_day and effective < initial_day:
                raise initial_date_error_for(db, account_id, effective, initial_day, label)

    def preview(self,data):
        items=data['items'];target=data['target'];reason=data['reason'];confirmed=data['confirm_reconciled'];day=data['day']
        if not isinstance(items,list) or not 1<=len(items)<=200:raise ValueError('Selecione de 1 a 200 lançamentos.')
        if target not in ('realized','canceled','planned') or type(confirmed) is not bool:raise ValueError('Mudança de status inválida.')
        if not isinstance(reason,str) or len(reason.strip())>200 or target in ('canceled','planned') and len(reason.strip())<3:raise ValueError('Informe um motivo de 3 a 200 caracteres para esta alteração.')
        if not isinstance(day,str):raise FinanceValidationError(INVALID_DATE,field='day')
        if day:self.accounts.entry_lifecycle.day(day,'a data efetiva',True,past=True,field='day')
        plans=[];rows=[];snapshots=[];seen=set()
        account_cache={}
        with self.accounts.connect() as db:
            for index,item in enumerate(items):
                label='Item '+str(index+1)
                try:
                    if type(item) is not dict:raise ValueError('Seleção inválida.')
                    if set(item)=={'entry_id','revision'}:
                        entry=self.accounts.entry_lifecycle.get(item['entry_id'])
                        reference=entry.get('occurrence')
                        if reference:
                            entry=self.accounts.occurrence_lifecycle.peek(reference['kind'],reference['recurrence_id'],reference['number'])
                    elif set(item)=={'occurrence_kind','recurrence_id','number','revision'}:
                        reference=dict(kind=item['occurrence_kind'],recurrence_id=item['recurrence_id'],number=item['number'])
                        entry=self.accounts.occurrence_lifecycle.peek(reference['kind'],reference['recurrence_id'],reference['number'])
                    else:raise ValueError('Seleção sem operação de origem. Use o fluxo próprio da projeção.')
                    if reference:
                        identity=('occurrence',reference['kind'],reference['recurrence_id'],reference['number'])
                    else:identity=('entry',entry['id'])
                    if identity in seen:raise ValueError('A mesma operação foi selecionada duas vezes, inclusive pelas contas de origem e destino.')
                    seen.add(identity);label=entry['description']
                    if type(item['revision']) is not int or item['revision']!=entry['revision'] or entry['deleted']:raise ValueError('O lançamento mudou. Atualize a lista.')
                    if entry.get('id') is not None and investment_locked(db,entry['id']):
                        rows.append(dict(description=label,state=entry.get('label',''),eligible=False,skipped=INVESTMENT_SKIP,investment=True))
                        snapshots.append(dict(entry=entry,investment=True))
                        continue
                    if entry['id'] is None and entry['realized']:raise ValueError('Este histórico exige o fluxo individual de origem.')
                    ids=[v for v in (entry['account_id'],entry['destination_id']) if v is not None]
                    accounts=[]
                    for identity in ids:
                        if identity not in account_cache:
                            account_cache[identity]=db.execute('''SELECT a.id,a.active,a.initial_day,
                                EXISTS(SELECT 1 FROM cards c WHERE c.account_id=a.id)
                                FROM accounts a WHERE a.id=?''',(identity,)).fetchone()
                        account=account_cache[identity]
                        if account is None or account[3]:raise ValueError('Use o fluxo próprio do cartão.')
                        accounts.append(account[:3])
                    state_label = 'Confirmado · previsto' if entry['state']==2 and not entry['realized'] else entry['label']
                    already_realized = target == 'realized' and entry['realized']
                    already_planned = target == 'planned' and not entry['realized'] and entry['state'] == 1
                    if already_realized or already_planned:
                        detail = 'Já realizado. Sem alteração.' if already_realized else 'Já previsto. Sem alteração.'
                        rows.append(dict(description=label,state=state_label,eligible=False,skipped=detail))
                        snapshots.append(dict(entry=entry,accounts=accounts))
                        continue
                    if db.execute('SELECT 1 FROM reversals WHERE ? IN(movement_id,original_movement_id) OR ? IN(transfer_id,original_transfer_id)',(entry['movement_id'],entry['transfer_id'])).fetchone():raise ValueError('Este lançamento tem estorno vinculado. Use o fluxo individual.')
                    effective=day or entry['expected_day']
                    if target=='realized':
                        self.accounts.entry_lifecycle.day(effective,'a data efetiva',True,past=True)
                        self.validate_account_dates(db, accounts, effective, 'efetiva')
                    elif target=='planned':
                        if reference and not entry['occurrence']['active']:
                            raise ValueError('A série foi encerrada.')
                        if not entry['realized'] or entry['state'] not in (2,3):
                            raise ValueError('Selecione um lançamento realizado.')
                        effective=entry['expected_day'] or entry['realized_day']
                        self.accounts.entry_lifecycle.day(effective,'a data prevista',True)
                        self.validate_account_dates(db, accounts, effective, 'prevista')
                        if entry['state']==3 and not confirmed:
                            raise ValueError('Confirme desfazer a conciliação para voltar a previsto.')
                    elif entry['state']==3 and not confirmed:raise ValueError('Confirme desfazer a conciliação dos itens conciliados para cancelar.')
                    if reference and not reference.get('active',entry.get('occurrence',{}).get('active',True)) and not entry['realized']:raise ValueError('A série foi encerrada.')
                    plans.append(dict(entry=entry,reference=reference,day=effective,accounts=ids))
                    snapshots.append(dict(entry=entry,accounts=accounts))
                    rows.append(dict(description=label,state=state_label,day=effective,cents=entry['cents'],kind=entry['kind'],eligible=True))
                except (ValueError,TypeError,KeyError) as error:
                    rows.append(dict(description=label,eligible=False,error=str(error)))
                    snapshots.append(dict(error=str(error),item=item))
        signature=hashlib.sha256(json.dumps([items,target,reason.strip(),confirmed,day,snapshots],sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        return dict(rows=rows,count=len(rows),can_commit=bool(plans) and all('error' not in row for row in rows),
                    signature=signature,target=target),plans

    def apply(self,writes,db,data,key,confirm_balance):
        report,plans=self.preview(data)
        if not report['can_commit']:
            if all(row.get('investment') for row in report['rows']):
                raise ValueError('Os lançamentos selecionados foram gerados por investimento. Altere-os pela operação no investimento.')
            if all('skipped' in row for row in report['rows']):
                raise ValueError('Todos os lançamentos selecionados já estão no status escolhido.')
            raise ValueError('Há itens impedidos. Revise a prévia; nenhum lançamento foi alterado.')
        if data['expected_signature']!=report['signature']:raise ValueError('A seleção mudou. Confira novamente antes de gravar.')
        ids=tuple(sorted({identity for plan in plans for identity in plan['accounts']}))
        before=writes._balances(db,ids)
        for index,plan in enumerate(plans):
            entry,reference=plan['entry'],plan['reference']
            if data['target']=='planned':
                writes._set_deleted_entry(db,self.accounts,dict(
                    entry_id=entry['id'],expected_revision=entry['revision'],deleted=True,
                    confirm_reconciled=data['confirm_reconciled'],reason=data['reason']),
                    lambda *_:None,track_balance=False)
                if reference:
                    if entry['kind']=='transfer':
                        db.execute('UPDATE transfers SET transfer_recurrence_id=NULL,occurrence_number=NULL WHERE id=? AND deleted=1',
                                   (entry['transfer_id'],))
                    else:
                        db.execute('UPDATE movements SET recurrence_id=NULL,occurrence_number=NULL WHERE id=? AND deleted=1',
                                   (entry['movement_id'],))
                # The archived realization remains; preserve the forecast and recurrence identity.
                db.execute('''UPDATE lifecycle_entries SET state=1,deleted=0,expected_day=?,
                    realized_day=NULL,reconciled_day=NULL,movement_id=NULL,transfer_id=NULL,
                    reason=?,revision=revision+1 WHERE id=?''',
                    (plan['day'],data['reason'].strip(),entry['id']))
            elif data['target']=='canceled':
                if entry['id'] is None:self.accounts.occurrence_cancellations.change(dict(reference,canceled=True))
                else:writes._set_deleted_entry(db,self.accounts,dict(entry_id=entry['id'],expected_revision=entry['revision'],deleted=True,confirm_reconciled=data['confirm_reconciled'],reason=data['reason']),lambda *_:None,track_balance=False)
            else:
                payload=dict(account_id=entry['account_id'],destination_id=entry['destination_id'],kind=entry['kind'],description=entry['description'],amount=f"{entry['cents']//100}.{entry['cents']%100:02d}",day=plan['day'],expected_revision=entry['revision'],category_id=entry['category_id'],contact_id=entry['contact_id'],payment_method_id=entry['payment_method_id'])
                command=hashlib.sha256((key+':'+str(index)).encode()).hexdigest()
                if reference:
                    payload.update(occurrence_kind=reference['kind'],recurrence_id=reference['recurrence_id'],number=reference['number'],occurrence_signature=entry['occurrence_signature'])
                    writes._save_occurrence(db,self.accounts,payload,command,realize=True,confirm_balance=lambda *_:None,track_balance=False)
                else:
                    payload['entry_id']=entry['id']
                    writes._edit_entry(db,self.accounts.entry_lifecycle,payload,command,realize=True,
                                       confirm_balance=lambda *_:None,track_balance=False)
        confirm_balance(before,writes._balances(db,ids))
        return dict(count=len(plans),target=data['target'])
