"""Série finita própria do cartão: primeira realização explícita, futuras previstas."""
from finance_validation import FinanceValidationError
from datetime import date
from copy import copy
from contextlib import nullcontext
from card_calendar import BillingRules
from card_purchases import CardPurchases
from recurrences import Recurrences
from audit_trail import AuditTrail


class CardRecurrences:
    def __init__(self,accounts):
        self.accounts=accounts
        self.purchases=CardPurchases(accounts)

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_recurring_series(
            id INTEGER PRIMARY KEY,card_id INTEGER NOT NULL REFERENCES cards(id),
            start TEXT NOT NULL,frequency TEXT NOT NULL,interval INTEGER NOT NULL CHECK(interval>0),
            count INTEGER NOT NULL CHECK(count BETWEEN 1 AND 1200),command_key TEXT NOT NULL UNIQUE,
            payload_hash TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_recurring_purchases(
            series_id INTEGER NOT NULL REFERENCES card_recurring_series(id),
            number INTEGER NOT NULL CHECK(number>0),purchase_id INTEGER NOT NULL UNIQUE REFERENCES card_purchases(id),
            PRIMARY KEY(series_id,number))''')
        for table in ('card_recurring_series','card_recurring_purchases'):
            for event in ('UPDATE','DELETE'):
                db.execute('CREATE TRIGGER IF NOT EXISTS '+table+'_'+event.lower()+' BEFORE '+event+' ON '+table+
                    " BEGIN SELECT RAISE(ABORT,'Série preserva identidade e histórico das ocorrências.'); END")
        AuditTrail.install(db)

    def normalize(self,data):
        count=data.get('count');interval=data.get('interval');frequency=data.get('frequency')
        if type(count) is not int or not 1<=count<=1200:raise FinanceValidationError('Informe entre 1 e 1200 ocorrências.')
        if type(interval) is not int or not 1<=interval<=120 or frequency not in Recurrences.FREQUENCIES:
            raise FinanceValidationError('Periodicidade inválida.')
        purchase=self.purchases.normalize(dict(data,installments=1,first_installment=1))
        return dict(purchase,count=count,interval=interval,frequency=frequency)

    def _preview(self,db,payload):
        rows=[];start=date.fromisoformat(payload['purchased'])
        self.purchases._preview(db,dict(payload,installments=1))
        config=db.execute('SELECT closing_day,due_day,closing_policy FROM cards WHERE id=?',(payload['card_id'],)).fetchone()
        rules=BillingRules(*config)
        for number in range(1,payload['count']+1):
            day,cycle=rules.recurring_cycle(start,payload['frequency'],payload['interval'],number,field='count')
            rows.append(dict(number=number,day=day.isoformat(),due=cycle.due.isoformat(),closing=cycle.closing.isoformat(),
                             cents=payload['cents'],realized=payload['realize'] and number==1))
        card=db.execute('''SELECT c.limit_cents,c.closing_day,c.due_day,c.closing_policy,
            a.cents+COALESCE((SELECT sum(cents) FROM movements WHERE account_id=a.id AND deleted=0),0),a.active
            FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=?''',(payload['card_id'],)).fetchone()
        return dict(preview_only=True,rows=rows,count=payload['count'],
            exceeds_limit=payload['realize'] and card[4]-payload['cents'] < -card[0],
            signature=self.purchases.digest([payload,card,rows]))

    def preview(self,data):
        payload=self.normalize(data)
        with self.accounts.connect() as db:return self._preview(db,payload)

    def create(self,data):
        payload=self.normalize(data);key=self.purchases.key(data.get('command_key'));digest=self.purchases.digest(payload)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            old=db.execute('SELECT id,payload_hash FROM card_recurring_series WHERE command_key=?',(key,)).fetchone()
            if old:
                if old[1]!=digest:raise FinanceValidationError('Confirmação reutilizada para outra série.')
                return dict(series_id=old[0],replayed=True,count=payload['count'])
            quote=self._preview(db,payload)
            if quote['signature']!=data.get('expected_signature'):raise FinanceValidationError('O cartão mudou. Confira a série novamente.')
            if data.get('confirmed') is not True:raise FinanceValidationError('Confirme a série e suas datas.')
            if quote['exceeds_limit'] and data.get('confirm_limit_exceeded') is not True:raise FinanceValidationError('Confirme o limite excedido.')
            sid=db.execute('''INSERT INTO card_recurring_series(card_id,start,frequency,interval,count,command_key,payload_hash)
                VALUES(?,?,?,?,?,?,?)''',(payload['card_id'],payload['purchased'],payload['frequency'],payload['interval'],payload['count'],key,digest)).lastrowid
            bound=copy(self.accounts);bound.connect=lambda:nullcontext(db);bound.mutation=lambda:nullcontext(db);bound.write_lock=nullcontext()
            worker=CardPurchases(bound)
            for row in quote['rows']:
                item=dict(card_id=payload['card_id'],description=payload['description'],purchased=row['day'],
                    amount=f"{payload['cents']//100}.{payload['cents']%100:02d}",installments=1,
                    realize=row['realized'],category_id=payload['category_id'],command_key=key+':'+str(row['number']))
                if 'member_id' in payload:item['member_id']=payload['member_id']
                for field in ('contact_id','payment_method_id'):
                    if field in payload:item[field]=payload[field]
                q=worker.preview(item)
                pid=worker.create(dict(item,expected_signature=q['signature'],confirm_plan=True,
                    confirm_realization=row['realized'],confirm_limit_exceeded=data.get('confirm_limit_exceeded',False)))['purchase_id']
                db.execute('INSERT INTO card_recurring_purchases VALUES(?,?,?)',(sid,row['number'],pid))
            if db.execute('SELECT count(*) FROM card_recurring_purchases WHERE series_id=?',(sid,)).fetchone()[0]!=payload['count']:
                raise FinanceValidationError('Série incompleta; nada foi salvo.')
            return dict(series_id=sid,count=payload['count'],replayed=False)
