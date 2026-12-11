"""Escopo futuro sem término: regras efetivas e compras próprias na mesma transação."""
from finance_validation import FinanceValidationError
from contextlib import nullcontext
from copy import copy
from datetime import date
import json
from card_fixed_series import CardFixedSeries
from card_purchase_edits import CardPurchaseEdits
from card_invoices import CardInvoices
from card_calendar import BillingRules, anchored_month
from recurrences import Recurrences


class CardFixedEdits:
    def __init__(self,accounts):
        self.accounts=accounts;self.fixed=CardFixedSeries(accounts);self.editor=CardPurchaseEdits(accounts)

    @staticmethod
    def intent(data):
        return {k:v for k,v in data.items() if k not in ('command_key','request_key','expected_signature','confirmed','confirm_limit_exceeded')}

    def _prepare(self,db,data):
        sid=data.get('series_id');number=data.get('number');revision=data.get('expected_revision')
        if type(sid) is not int or sid<1 or type(number) is not int or not 1<=number<=2**31-1 or type(revision) is not int or revision<0:
            raise FinanceValidationError('Série, ocorrência ou revisão inválida.')
        mapped=db.execute('SELECT purchase_id FROM card_fixed_instances WHERE series_id=? AND number=?',(sid,number)).fetchone()
        source=self.fixed.scheduled(db,sid,number)
        existing=self.editor.purchases.get(mapped[0]) if mapped else None
        if existing:
            if existing['entry']['deleted'] or existing['entry']['revision']!=revision:raise FinanceValidationError('A ocorrência mudou. Reabra a edição.')
            if existing['remaining_installments']!=1:raise FinanceValidationError('Edite individualmente a ocorrência que foi parcelada.')
        else:
            self.fixed.row(db,sid,number)
            if revision!=0:raise FinanceValidationError('A ocorrência mudou. Reabra a edição.')
        raw=dict(data,member_id=data.get('member_id',existing.get('member_id') if existing else source.get('member_id')))
        for field in ('contact_id','payment_method_id'):
            if field not in raw and (existing['entry'] if existing else source).get(field) is not None:raw[field]=(existing['entry'] if existing else source)[field]
        base=self.editor.normalize(dict(raw,purchase_id=existing['id'] if existing else 1,expected_revision=revision or 1,installments=1,first_installment=1))
        if existing:selected=self.editor._prepare(db,base)
        else:
            q,item=self.fixed.entry_preview(raw)
            selected=dict(entry=None,purchase_id=None,card_id=source['card_id'],allocations=q['allocations'],original_allocations=[])
        cid=source['card_id'];config=db.execute('SELECT closing_day,due_day,closing_policy FROM cards WHERE id=?',(cid,)).fetchone()
        rules=BillingRules(*config);anchor=date.fromisoformat(data['day']);normal=rules.cycle_for(anchor).due
        chosen=date.fromisoformat(selected['allocations'][0]['due']);offset=(chosen.year-normal.year)*12+chosen.month-normal.month
        if not 0<=offset<=1200:raise FinanceValidationError('O deslocamento da fatura deve ficar entre 0 e 1200 meses.')
        segments=self.fixed.segments(db,sid)
        current=next(r for r in reversed(segments) if r['number']<=number)
        template=dict(card_id=cid,description=base['description'],cents=base['cents'],category_id=base['category_id'],
            member_id=raw.get('member_id'),installments=1,realize=False,purchased=data['day'],invoice_offset=offset,
            frequency=current['frequency'],interval=current['interval'])
        for field in ('contact_id','payment_method_id'):
            if base.get(field) is not None:template[field]=base[field]
        segment=dict(number=number,start=data['day'],frequency=current['frequency'],interval=current['interval'],template=template)
        proposed=[r for r in segments if r['number']<number]+[segment]
        changes=[(base,selected)] if existing else []
        candidates=db.execute('''SELECT x.purchase_id,x.number,e.revision FROM card_fixed_instances x
            JOIN card_purchases p ON p.id=x.purchase_id JOIN lifecycle_entries e ON e.id=p.entry_id
            WHERE x.series_id=? AND x.number>? AND e.realized_day IS NULL AND e.deleted=0 ORDER BY x.number LIMIT 1201''',(sid,number)).fetchall()
        if len(candidates)>1200:raise FinanceValidationError('Há mais de 1200 previsões materializadas. Revise a série em lotes menores.')
        for pid,n,rev in candidates:
            purchase=self.editor.purchases.get(pid)
            if purchase['remaining_installments']!=1:raise FinanceValidationError('Uma ocorrência futura foi parcelada. Resolva seu parcelamento individual antes da alteração em série.')
            day=Recurrences.occurrence(anchor,segment['frequency'],segment['interval'],n-number+1)
            cycle=self.fixed.cycle(rules,day,template)
            payload=self.editor.normalize(dict(raw,purchase_id=pid,expected_revision=rev,installments=1,first_installment=1,
                day=day.isoformat(),state='planned',invoice_month=cycle.due.strftime('%Y-%m')))
            changes.append((payload,self.editor._prepare(db,payload)))
        horizon_start=chosen.replace(day=1)
        horizon=(horizon_start.isoformat(),anchored_month(horizon_start,12,1).isoformat())
        report=CardInvoices.build(db,cid,virtual_period=horizon)
        virtual=self.fixed.forecasts(db,cid,report['fixed_projection_start'],report['fixed_projection_end'],
            overrides={sid:proposed},exclude={(sid,number)} if not existing and data['state']=='confirmed' else ())
        projected=CardInvoices.build(db,cid,virtual_rows=virtual,virtual_period=horizon)
        rows={r['due']:dict(r) for r in projected['invoices']}
        blank=dict(opening_cents=0,purchase_cents=0,planned_cents=0,paid_cents=0,credit_cents=0,settlement_credit_cents=0)
        balance=report['balance_cents']
        for payload,before in changes:
            e=before['entry'];realized=payload['state']=='confirmed'
            balance+=(e['cents'] if e['realized'] else 0)-(payload['cents'] if realized else 0)
            for sign,allocations,field in ((-1,before['original_allocations'],'purchase_cents' if e['realized'] else 'planned_cents'),
                (1,before['allocations'],'purchase_cents' if realized else 'planned_cents')):
                for a in allocations:
                    row=rows.setdefault(a['due'],dict(due=a['due'],**blank));row[field]+=sign*a['cents']
        if not existing and data['state']=='confirmed':
            balance-=base['cents']
            for a in selected['allocations']:
                row=rows.setdefault(a['due'],dict(due=a['due'],**blank));row['purchase_cents']+=a['cents']
        for row in rows.values():
            CardInvoices.update_totals(row)
        signature=self.editor.purchases.digest([data,source,existing,segments,changes,report,virtual])
        quote=dict(preview_only=True,signature=signature,card_id=cid,allocations=selected['allocations'],
            original_allocations=selected['original_allocations'],invoices=list(rows.values()),projected_balance_cents=balance,
            projected_available_cents=report['limit_cents']+balance,exceeds_limit=balance < -report['limit_cents'],
            open_ended_scope=True,changed_count=len(changes),projection_start=report['fixed_projection_start'],
            projection_end=report['fixed_projection_end'])
        return quote,changes,segment,existing

    def preview(self,data):
        with self.accounts.connect() as db:return self._prepare(db,self.intent(data))[0]

    def save(self,data):
        key=self.editor.purchases.key(data.get('command_key'));intent=self.intent(data);digest=self.editor.purchases.digest(intent)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            previous=db.execute('SELECT payload_hash,result FROM card_fixed_commands WHERE command_key=?',(key,)).fetchone()
            if previous:
                if previous[0]!=digest:raise FinanceValidationError('Comando reutilizado para outra revisão.')
                return dict(json.loads(previous[1]),replayed=True)
            bound=copy(self.accounts);bound.connect=lambda:nullcontext(db);bound.mutation=lambda:nullcontext(db);bound.write_lock=nullcontext()
            service=CardFixedEdits(bound);q,changes,segment,existing=service._prepare(db,intent)
            if data.get('expected_signature')!=q['signature'] or data.get('confirmed') is not True:raise FinanceValidationError('A série mudou. Confira e confirme novamente.')
            if q['exceeds_limit'] and data.get('confirm_limit_exceeded') is not True:raise FinanceValidationError('Confirme o limite excedido.')
            created=None
            if not existing and data['state']=='confirmed':
                eq,_=service.fixed.entry_preview(intent)
                created=service.fixed.save_entry(dict(intent,command_key=key+':chosen',expected_signature=eq['signature'],confirmed=True,
                    confirm_limit_exceeded=data.get('confirm_limit_exceeded',False)))['purchase_id']
            context=bound._context;old=getattr(context,'card_fixed_write_series',0);context.card_fixed_write_series=data['series_id']
            try:
                rid=db.execute('INSERT INTO card_fixed_revisions(series_id,from_number,start,frequency,interval,template) VALUES(?,?,?,?,?,?)',
                    (data['series_id'],segment['number'],segment['start'],segment['frequency'],segment['interval'],json.dumps(segment['template'],sort_keys=True))).lastrowid
                db.execute('DELETE FROM card_fixed_rules WHERE series_id=? AND from_number>=?',(data['series_id'],segment['number']))
                db.execute('INSERT INTO card_fixed_rules VALUES(?,?,?)',(data['series_id'],segment['number'],rid))
            finally:context.card_fixed_write_series=old
            for payload,before in changes:
                service.editor._write(db,payload,before,key+':'+str(payload['purchase_id']),self.editor.purchases.digest(payload),verify=False)
            actual=CardInvoices.build(db,q['card_id'],virtual_period=(q['projection_start'],q['projection_end']))
            if actual['balance_cents']!=q['projected_balance_cents']:raise FinanceValidationError('Saldo divergente; nada foi salvo.')
            def vector(rows):
                return {r['due']:(r['purchase_cents'],r['planned_cents'],r['paid_cents']) for r in rows
                        if any(r[k] for k in ('purchase_cents','planned_cents','paid_cents'))}
            if vector(actual['invoices'])!=vector(q['invoices']):raise FinanceValidationError('Projeção divergente; nada foi salvo.')
            result=dict(series_id=data['series_id'],number=data['number'],purchase_id=existing['id'] if existing else created)
            db.execute('INSERT INTO card_fixed_commands VALUES(?,?,?)',(key,digest,json.dumps(result,sort_keys=True)))
            return dict(result,replayed=False)
