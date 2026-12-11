"""Revisão atômica da ocorrência escolhida e das próximas ainda previstas."""

from finance_validation import FinanceValidationError
import json
from datetime import date
from copy import copy
from contextlib import nullcontext
from card_purchase_edits import CardPurchaseEdits
from card_invoices import CardInvoices
from card_calendar import BillingRules, anchored_month
from recurrences import Recurrences


class CardSeriesEdits:
    def __init__(self,accounts):
        self.accounts=accounts
        self.editor=CardPurchaseEdits(accounts)

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_series_edit_commands(
            command_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,result TEXT NOT NULL)''')
        for event in ('UPDATE','DELETE'):
            db.execute('CREATE TRIGGER IF NOT EXISTS card_series_edit_'+event.lower()+
                ' BEFORE '+event+" ON card_series_edit_commands BEGIN SELECT RAISE(ABORT,'Revisões da série preservam histórico.'); END")

    def _prepare(self,db,data):
        payload=self.editor.normalize(data)
        if payload['installments']!=1 or payload.get('first_installment',1)!=1:
            raise FinanceValidationError('Na edição das futuras, cada ocorrência fixa precisa ter uma parcela. Edite parcelamentos individualmente.')
        selected=self.editor._prepare(db,payload)
        link=db.execute('''SELECT x.series_id,x.number,s.frequency,s.interval FROM card_recurring_purchases x
            JOIN card_recurring_series s ON s.id=x.series_id WHERE x.purchase_id=?''',(payload['purchase_id'],)).fetchone()
        if not link:raise FinanceValidationError('Escolha uma ocorrência de série fixa para alterar as futuras.')
        rows=db.execute('''SELECT x.purchase_id,x.number,e.revision,e.realized_day,e.deleted
            FROM card_recurring_purchases x JOIN card_purchases p ON p.id=x.purchase_id
            JOIN lifecycle_entries e ON e.id=p.entry_id WHERE x.series_id=? AND x.number>=? ORDER BY x.number''',link[:2]).fetchall()
        config=db.execute('SELECT closing_day,due_day,closing_policy FROM cards WHERE id=?',(selected['card_id'],)).fetchone()
        rules=BillingRules(*config);anchor=date.fromisoformat(payload['day'])
        base=rules.cycle_for(anchor).due;chosen=date.fromisoformat(selected['allocations'][0]['due'])
        months=(chosen.year-base.year)*12+chosen.month-base.month
        changes=[(payload,selected)];skipped=0
        for pid,number,revision,realized,deleted in rows:
            if pid==payload['purchase_id']:continue
            if realized or deleted:
                skipped+=1;continue
            day=Recurrences.occurrence(anchor,link[2],link[3],number-link[1]+1)
            due=rules.cycle_for(day).due
            invoice=anchored_month(due,months,rules.due_day).strftime('%Y-%m')
            item=dict(data,purchase_id=pid,expected_revision=revision,state='planned',day=day.isoformat(),invoice_month=invoice)
            normalized=self.editor.normalize(item)
            changes.append((normalized,self.editor._prepare(db,normalized)))
        report=CardInvoices.build(db,selected['card_id'])
        projected={r['due']:dict(r) for r in report['invoices']}
        balance=report['balance_cents']
        blank=dict(opening_cents=0,purchase_cents=0,planned_cents=0,paid_cents=0,credit_cents=0,settlement_credit_cents=0)
        for item,before in changes:
            old=before['entry'];realized=item['state']=='confirmed'
            balance+=(old['cents'] if old['realized'] else 0)-(item['cents'] if realized else 0)
            for sign,allocations,field in ((-1,before['original_allocations'],'purchase_cents' if old['realized'] else 'planned_cents'),
                (1,before['allocations'],'purchase_cents' if realized else 'planned_cents')):
                for allocation in allocations:
                    row=projected.setdefault(allocation['due'],dict(due=allocation['due'],**blank));row[field]+=sign*allocation['cents']
        for row in projected.values():
            CardInvoices.update_totals(row)
        signature=self.editor.purchases.digest([data,changes,report,rows])
        quote=dict(preview_only=True,purchase_id=payload['purchase_id'],card_id=selected['card_id'],
            allocations=selected['allocations'],original_allocations=selected['original_allocations'],
            changed_count=len(changes),skipped_count=skipped,invoices=list(projected.values()),
            projected_balance_cents=balance,projected_available_cents=report['limit_cents']+balance,
            exceeds_limit=balance < -report['limit_cents'],signature=signature)
        return quote,changes

    @staticmethod
    def request(data):
        # Assinatura da prévia depende da intenção, não do botão de confirmação.
        return {k:v for k,v in data.items() if k not in ('command_key','request_key','expected_signature','confirmed','confirm_limit_exceeded')}

    def preview(self,data):
        with self.accounts.connect() as db:return self._prepare(db,self.request(data))[0]

    def save(self,data):
        key=self.editor.purchases.key(data.get('command_key'));intent=self.request(data);digest=self.editor.purchases.digest(intent)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            previous=db.execute('SELECT payload_hash,result FROM card_series_edit_commands WHERE command_key=?',(key,)).fetchone()
            if previous:
                if previous[0]!=digest:raise FinanceValidationError('Comando já usado para outra revisão da série.')
                return dict(json.loads(previous[1]),replayed=True)
            bound=copy(self.accounts);bound.connect=lambda:nullcontext(db);bound.mutation=lambda:nullcontext(db);bound.write_lock=nullcontext()
            service=CardSeriesEdits(bound);quote,changes=service._prepare(db,intent)
            if data.get('expected_signature')!=quote['signature']:raise FinanceValidationError('Uma ocorrência mudou. Confira a série novamente.')
            if data.get('confirmed') is not True:raise FinanceValidationError('Confirme a alteração das próximas previstas.')
            if quote['exceeds_limit'] and data.get('confirm_limit_exceeded') is not True:raise FinanceValidationError('Confirme o limite excedido.')
            for payload,before in changes:
                service.editor._write(db,payload,before,key+':'+str(payload['purchase_id']),self.editor.purchases.digest(payload),verify=False)
            actual=CardInvoices.build(db,quote['card_id'])
            if actual['balance_cents']!=quote['projected_balance_cents']:raise FinanceValidationError('Saldo divergente; nenhuma revisão foi salva.')
            expected={r['due']:(r['purchase_cents'],r['planned_cents'],r['paid_cents']) for r in quote['invoices'] if any(r[k] for k in ('purchase_cents','planned_cents','paid_cents'))}
            got={r['due']:(r['purchase_cents'],r['planned_cents'],r['paid_cents']) for r in actual['invoices'] if any(r[k] for k in ('purchase_cents','planned_cents','paid_cents'))}
            if expected!=got:raise FinanceValidationError('Faturas divergentes; nenhuma revisão foi salva.')
            result=dict(purchase_id=intent['purchase_id'],changed_count=quote['changed_count'],skipped_count=quote['skipped_count'])
            db.execute('INSERT INTO card_series_edit_commands VALUES(?,?,?)',(key,digest,json.dumps(result,sort_keys=True)))
            return dict(result,replayed=False)
