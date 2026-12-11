"""Projeções em centavos; consulta não confirma nem altera lançamentos."""
from datetime import date,timedelta


class Projections:
    MAX_DAYS=366

    def __init__(self,accounts):self.accounts=accounts

    def report(self,start,end,account_id=None):
        try:first,last=date.fromisoformat(start),date.fromisoformat(end)
        except (ValueError,TypeError):raise ValueError('Informe início e fim válidos para a projeção.') from None
        if last<first or (last-first).days>=self.MAX_DAYS:
            raise ValueError('Selecione um período de até 366 dias, em ordem crescente.')
        start,end=first.isoformat(),last.isoformat()
        if account_id is not None and (type(account_id) is not int or not any(a['id']==account_id for a in self.accounts.list())):
            raise ValueError('Conta inválida para a projeção.')
        with self.accounts.write_lock:
            statement=self.accounts.statement(account_id)
            actual=statement['rows'];forecasts=[]
            month=first.replace(day=1)
            while month<=last:
                key=month.isoformat()[:7]
                for service in (self.accounts.recurrences,self.accounts.transfer_recurrences):
                    for row in service.scheduled(key):
                        if row['realized'] or row['canceled'] or not row['active'] or not start<=row['due']<=end:continue
                        ids=(row['source_id'],row['destination_id']) if row['kind']=='transfer' else (row['account_id'],)
                        if account_id is not None and account_id not in ids:continue
                        delta=row['cents']*(-1 if row['kind']=='expense' else 1)
                        if row['kind']=='transfer':delta=0 if account_id is None else row['cents']*(-1 if account_id==row['source_id'] else 1)
                        forecasts.append(dict(row,projected_cents=delta))
                if month.year==9999 and month.month==12:break
                month=date(month.year+(month.month==12),month.month%12+1,1)
            names={r['id']:r['name'] for r in self.accounts.list()}
            with self.accounts.connect() as db:
                enabled=bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_purchases'").fetchone())
                card_plans={eid:(pid,cid) for eid,pid,cid in db.execute('SELECT entry_id,id,card_id FROM card_purchases')} if enabled else {}
            for row in self.accounts.entry_lifecycle.forecasts(start,end,account_id):
                delta=row['cents']*(-1 if row['kind']=='expense' else 1)
                if row['kind']=='transfer':delta=0 if account_id is None else row['cents']*(-1 if account_id==row['account_id'] else 1)
                account=names.get(row['account_id'],'')
                if row['kind']=='transfer':account+=' → '+names.get(row['destination_id'],'')
                extra=dict(card_purchase=True,purchase_id=card_plans[row['id']][0],card_id=card_plans[row['id']][1]) if row['id'] in card_plans else {}
                forecasts.append(dict(row,entry_id=row['id'],due=row['expected_day'],source_id=row['account_id'],account=account,active=True,account_active=True,canceled=False,number=None,count=None,projected_cents=delta,**extra))
            if enabled:
                from card_payments import CardPayments
                with self.accounts.connect() as db:
                    for cid,default_source,card in db.execute('''SELECT c.id,
                        CASE WHEN u.card_id IS NULL THEN c.payment_account_id END,c.account_id
                        FROM cards c LEFT JOIN card_payment_account_opt_out u ON u.card_id=c.id'''):
                        for day,bank,cents,scheduled,invoice_due in CardPayments.forecast_parts(
                                db,cid,start,(last+timedelta(days=1)).isoformat(),default_source):
                            if account_id is not None and account_id not in (bank,card):continue
                            delta=0 if account_id is None else cents*(-1 if account_id==bank else 1)
                            label='Pagamento previsto' if scheduled else 'Projeção de fatura'
                            forecasts.append(dict(id=-cid,card_id=cid,card_invoice=True,kind='transfer',account_id=bank,source_id=bank,
                                destination_id=card,description=label+' · '+names[card],account=names[bank]+' → '+names[card],
                                due=day,invoice_due=invoice_due,cents=cents,projected_cents=delta,category_id=None,
                                active=True,account_active=True,canceled=False,
                                realized=False,number=None,count=None,label=label))
            forecasts.sort(key=lambda r:(r['due'],r['kind'],r['id']))
            previous=sum(r['cents'] for r in actual if r['day']<start)
            changes={start:[0,0],end:[0,0]}
            for r in actual:
                if start<=r['day']<=end:changes.setdefault(r['day'],[0,0])[0]+=r['cents']
            for r in forecasts:changes.setdefault(r['due'],[0,0])[1]+=r['projected_cents']
            realized=previous;predicted=previous;daily=[]
            for day,(actual_delta,forecast_delta) in sorted(changes.items()):
                realized+=actual_delta;predicted+=actual_delta+forecast_delta
                daily.append(dict(day=day,actual=None if statement['pending'] else realized,projected=None if statement['pending'] else predicted))
            return dict(start=start,end=end,pending=statement['pending'],previous=None if statement['pending'] else previous,
                        actual_final=None if statement['pending'] else realized,projected_final=None if statement['pending'] else predicted,
                        forecast_net=sum(r['projected_cents'] for r in forecasts),forecasts=forecasts,daily=daily,
                        note='Projeção considera planejamentos ainda não realizados com data no período, inclusive compromissos confirmados. Faturas de cartão projetam transferência da conta vinculada no vencimento, incluindo parcelas previstas; não registram pagamento. Créditos permanecem na fatura escolhida, sem redistribuição automática. Dívida inicial sem data não projeta vencimento. Itens sem data ficam na lista A definir. Pendências anteriores permanecem na data original. Filtro de categoria não altera saldos. Transferências se anulam em Todas as contas.')
