from finance_validation import FinanceValidationError, INVALID_AMOUNT, INVALID_INSTALLMENTS, POSITIVE_AMOUNT
from card_classifications import CardClassifications
"""Revisão própria e auditável da compra; mantém identidade e calendários antigos."""
import json
from contextlib import contextmanager
from card_purchases import CardPurchases
from card_invoices import CardInvoices
from card_calendar import BillingRules, iso_day
from card_allocations import PurchaseProjection
from audit_trail import AuditTrail


class CardPurchaseEdits:
    def __init__(self, accounts):
        self.accounts = accounts
        self.purchases = CardPurchases(accounts)

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_edit_versions(
            id INTEGER PRIMARY KEY,purchase_id INTEGER NOT NULL REFERENCES card_purchases(id),
            revision INTEGER NOT NULL,installments INTEGER NOT NULL CHECK(installments BETWEEN 1 AND 1200),
            before_json TEXT NOT NULL,after_json TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,UNIQUE(purchase_id,revision))''')
        db.execute('''CREATE TABLE IF NOT EXISTS card_edit_installments(
            edit_id INTEGER NOT NULL REFERENCES card_edit_versions(id),purchase_id INTEGER NOT NULL REFERENCES card_purchases(id),
            number INTEGER NOT NULL CHECK(number>0),cents INTEGER NOT NULL CHECK(cents>0),
            closing TEXT NOT NULL,due TEXT NOT NULL,PRIMARY KEY(edit_id,number))''')
        db.execute('CREATE INDEX IF NOT EXISTS card_edit_due ON card_edit_installments(due,purchase_id)')
        db.execute('''CREATE TABLE IF NOT EXISTS card_edit_commands(
            command_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,edit_id INTEGER NOT NULL UNIQUE REFERENCES card_edit_versions(id))''')
        for table in ('card_edit_versions','card_edit_installments','card_edit_commands'):
            for event in ('UPDATE','DELETE'):
                db.execute('CREATE TRIGGER IF NOT EXISTS '+table+'_immutable_'+event.lower()+
                    ' BEFORE '+event+' ON '+table+" BEGIN SELECT RAISE(ABORT,'Revisões da compra preservam histórico.'); END")
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_edit_allocation_guard BEFORE INSERT ON card_edit_installments
            WHEN EXISTS(SELECT 1 FROM card_edit_commands WHERE edit_id=NEW.edit_id)
              OR NEW.purchase_id IS NOT (SELECT purchase_id FROM card_edit_versions WHERE id=NEW.edit_id)
            BEGIN SELECT RAISE(ABORT,'Calendário da revisão já confirmado ou compra inválida.'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_edit_complete BEFORE INSERT ON card_edit_commands
            WHEN NOT EXISTS(SELECT 1 FROM card_edit_versions v JOIN card_purchases p ON p.id=v.purchase_id
                JOIN lifecycle_entries e ON e.id=p.entry_id WHERE v.id=NEW.edit_id AND e.revision=v.revision
                AND e.deleted=0 AND v.installments=(SELECT count(*) FROM card_edit_installments i WHERE i.edit_id=v.id)
                AND e.cents=(SELECT sum(cents) FROM card_edit_installments i WHERE i.edit_id=v.id))
            BEGIN SELECT RAISE(ABORT,'Revisão exige identidade, valor e calendário completos.'); END''')
        # Manter todas as exceções antigas e acrescentar somente o escopo próprio.
        for name, table, condition in (
            ('card_entry_update_guard','lifecycle_entries',
             'card_purchase_edit_entry()=OLD.id AND OLD.account_id IS NEW.account_id AND OLD.kind IS NEW.kind '
             'AND OLD.destination_id IS NEW.destination_id AND OLD.deleted IS NEW.deleted '
             'AND NEW.revision=OLD.revision+1 AND NEW.transfer_id IS NULL'),
            ('card_movement_guard_update','movements',
             'card_purchase_edit_movement()=OLD.id AND OLD.account_id IS NEW.account_id '
             'AND OLD.transfer_id IS NULL AND NEW.transfer_id IS NULL AND OLD.deleted=0')):
            sql=db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",(name,)).fetchone()
            if not sql:raise ValueError('Guarda financeira ausente: '+name)
            old=sql[0]
            # Instalação idempotente: não acrescentar a mesma exceção duas vezes.
            if 'card_purchase_edit_' in old:continue
            at=old.upper().index(' BEGIN ')
            patched=old[:at]+' AND NOT ('+condition+')'+old[at:]
            db.execute('DROP TRIGGER '+name)
            db.execute(patched)
        name='reversal_protect_movements_update'
        sql=db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",(name,)).fetchone()
        if sql and 'card_purchase_edit_movement' not in sql[0]:
            fields=[row[1] for row in db.execute('PRAGMA table_info(movements)') if row[1]!='description']
            same=' AND '.join('OLD.'+field+' IS NEW.'+field for field in fields)
            at=sql[0].upper().index(' BEGIN ')
            patched=sql[0][:at]+' AND NOT(card_purchase_edit_movement()=OLD.id AND '+same+')'+sql[0][at:]
            db.execute('DROP TRIGGER '+name);db.execute(patched)
        name='lifecycle_invalidate_movements'
        sql=db.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",(name,)).fetchone()
        if sql and 'card_purchase_edit_movement' not in sql[0]:
            at=sql[0].upper().index(' BEGIN ')
            when=sql[0].upper().index(' WHEN ')+6
            patched=sql[0][:when]+'('+sql[0][when:at]+') AND card_purchase_edit_movement()!=OLD.id'+sql[0][at:]
            db.execute('DROP TRIGGER '+name);db.execute(patched)
        from card_terms import CardTerms
        CardTerms.install(db)
        from card_recurrences import CardRecurrences
        CardRecurrences.install(db)
        from card_series_edits import CardSeriesEdits
        CardSeriesEdits.install(db)
        from card_fixed_series import CardFixedSeries
        CardFixedSeries.install(db)
        from card_closing import CardClosing
        CardClosing.install(db)
        from card_members import CardMembers
        CardMembers.install(db)
        db.execute('UPDATE card_schema SET version=14 WHERE id=1 AND version IN (9,10,11,12,13)')
        from card_editing import CardEditing
        CardEditing.install(db)
        from card_invoice_refunds import CardInvoiceRefunds
        CardInvoiceRefunds.install(db)
        db.execute('UPDATE card_schema SET version=17 WHERE id=1 AND version=16')
        AuditTrail.install(db)

    def normalize(self, data):
        pid=data.get('purchase_id'); revision=data.get('expected_revision')
        if type(pid) is not int or not 1<=pid<=2**63-1 or type(revision) is not int or revision<1:
            raise FinanceValidationError('Selecione compra e revisão válidas.')
        state=data.get('state')
        if state not in ('planned','confirmed'):raise FinanceValidationError('Escolha previsão ou compra confirmada.')
        description=data.get('description')
        if not isinstance(description,str) or not 1<=len(description.strip())<=160:raise FinanceValidationError('Informe descrição de até 160 caracteres.', field='description')
        try:
            day=iso_day(data.get('day')).isoformat()
        except FinanceValidationError:
            raise FinanceValidationError(INVALID_DATE,field='day') from None
        if state=='confirmed':self.accounts.valid_day(day)
        count=data.get('installments')
        if type(count) is not int or not 1<=count<=1200:raise FinanceValidationError(INVALID_INSTALLMENTS, field='installments')
        amount=data.get('amount')
        import re
        if not isinstance(amount,str) or not re.fullmatch(
                r'(?:[0-9]+(?:[.,][0-9]{1,2})?|[1-9][0-9]{0,2}(?:\.[0-9]{3})+,[0-9]{1,2})',
                amount.strip()):
            raise FinanceValidationError(INVALID_AMOUNT, field='amount')
        cents=self.accounts.parse_amount(amount)
        if cents<=0:raise FinanceValidationError(POSITIVE_AMOUNT, field='amount')
        from card_terms import CardTerms
        cents = CardTerms.original_amount(cents, count, data.get('amount_mode', 'total'))
        category=data.get('category_id')
        if category is not None and (type(category) is not int or category<1):raise FinanceValidationError('Categoria inválida.', field='category_id')
        payload=dict(purchase_id=pid,expected_revision=revision,state=state,description=description.strip(),day=day,
                    installments=count,cents=cents,category_id=category)
        if 'member_id' in data:payload['member_id']=data['member_id']
        payload.update(CardClassifications.normalize(data,preserve_null=True))
        return CardTerms.with_invoice(CardTerms.normalize(payload,data.get('first_installment',1)),data)

    def _prepare(self,db,payload):
        purchase=self.purchases.get(payload['purchase_id']);entry=purchase['entry']
        if entry['deleted'] or entry['revision']!=payload['expected_revision']:raise FinanceValidationError('A compra mudou. Reabra a edição.')
        card=db.execute('''SELECT c.account_id,c.closing_day,c.due_day,c.closing_policy,a.active,CASE WHEN a.cents<>0 THEN a.initial_day END
            FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=?''',(purchase['card_id'],)).fetchone()
        if not card or not card[4]:raise FinanceValidationError('Cartão inativo.')
        self.accounts.check_category(db,payload['category_id'],'expense',entry['category_id'])
        CardClassifications.validate(db,payload,entry)
        from card_members import CardMembers
        member=payload.get('member_id',purchase.get('member_id'))
        if CardMembers.enabled(db) and member!=purchase.get('member_id'):CardMembers.validate(db,purchase['card_id'],member)
        if entry['state']==3:raise FinanceValidationError('Desfaça a conciliação antes de editar a compra.')
        realized=payload['state']=='confirmed'
        rules=BillingRules(card[1],card[2],card[3])
        from card_terms import CardTerms
        # Mudanças de descrição ou situação preservam as parcelas quando a data e a fatura são mantidas.
        same_calendar=(payload['cents']==entry['cents'] and payload['installments']==purchase.get('remaining_installments',purchase['installments'])
                       and payload['day']==(entry['realized_day'] or entry['expected_day'])
                       and (not payload.get('invoice_month') or payload['invoice_month']==purchase['allocations'][0]['due'][:7]))
        if same_calendar:allocations=purchase['allocations']
        else:
            plan=PurchaseProjection.prepare('edit',payload['day'],payload['cents'],payload['installments'],
                rules,payload['category_id'])
            allocations=[dict(number=r.number,cents=r.cents,closing=r.closing,due=r.due) for r in plan.allocations]
            allocations=CardTerms.invoice(allocations,payload,rules)
        CardTerms.check_opening_overlap(db,purchase['card_id'],card[0],payload['day'],card[5],
                                        payload,allocations[0]['due'],preserve_schedule=same_calendar,field='day')
        allocations=[dict(a,display_number=a['number']+payload.get('first_installment',1)-1) for a in allocations]
        credits=db.execute('''SELECT r.id,r.cents FROM card_refunds f JOIN reversals r ON r.id=f.reversal_id
            WHERE f.purchase_id=? AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id)''',(purchase['id'],)).fetchall()
        if credits and (not same_calendar or realized!=entry['realized']
                        or payload['category_id']!=entry['category_id']
                        or any(payload.get(k,entry.get(k))!=entry.get(k) for k in CardClassifications.FIELDS)):
            raise FinanceValidationError('A compra possui créditos vinculados. Cancele esses créditos pelo fluxo próprio antes de alterar valor, data, parcelas, situação ou categoria.')
        return dict(purchase=purchase,purchase_id=purchase['id'],card_id=purchase['card_id'],entry=entry,
            allocations=allocations,original_allocations=purchase['allocations'],credits=credits)

    def _preview(self,db,payload):
        prepared=self._prepare(db,payload);purchase=prepared['purchase'];entry=prepared['entry']
        allocations=prepared['allocations'];credits=prepared['credits'];realized=payload['state']=='confirmed'
        report=CardInvoices.build(db,purchase['card_id']);projected={r['due']:dict(r) for r in report['invoices']}
        blank=dict(opening_cents=0,purchase_cents=0,planned_cents=0,paid_cents=0,credit_cents=0,settlement_credit_cents=0)
        for sign,items,field in ((-1,purchase['allocations'],'purchase_cents' if entry['realized'] else 'planned_cents'),
                                (1,allocations,'purchase_cents' if realized else 'planned_cents')):
            for a in items:
                r=projected.setdefault(a['due'],dict(due=a['due'],**blank));r[field]+=sign*a['cents']
        for r in projected.values():
            CardInvoices.update_totals(r)
        balance=report['balance_cents']+(entry['cents'] if entry['realized'] else 0)-(payload['cents'] if realized else 0)
        return dict(preview_only=True,purchase_id=purchase['id'],card_id=purchase['card_id'],entry=entry,
            allocations=allocations,original_allocations=purchase['allocations'],invoices=list(projected.values()),
            expected_day=entry['expected_day'],description=payload['description'],cents=payload['cents'],
            category_id=payload['category_id'],calendar_changed=allocations!=purchase['allocations'],
            projected_balance_cents=balance,projected_available_cents=report['limit_cents']+balance,
            exceeds_limit=balance < -report['limit_cents'],payments_preserved=any(r['paid_cents'] for r in report['invoices']),
            signature=self.purchases.digest([payload,purchase,report,credits,allocations]))

    def preview(self,data):
        if data.get('scope','individual') not in ('individual','future'):raise FinanceValidationError('Escopo inválido.')
        if data.get('scope')=='future':
            from card_series_edits import CardSeriesEdits
            return CardSeriesEdits(self.accounts).preview(data)
        payload=self.normalize(data)
        with self.accounts.connect() as db:return self._preview(db,payload)

    def conference(self,data):
        """Conferência explícita altera somente o comprovante, nunca a realização."""
        pid=data.get('purchase_id');revision=data.get('expected_revision');checked=data.get('reconciled')
        if type(pid) is not int or type(revision) is not int or type(checked) is not bool:
            raise FinanceValidationError('Compra ou conferência inválida.')
        reason=data.get('reason')
        if not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise FinanceValidationError('Informe o motivo da conferência.')
        day=data.get('day')
        if checked:self.accounts.valid_day(day)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            p=self.purchases.get(pid);e=p['entry']
            if e['deleted'] or not e['realized'] or e['revision']!=revision:
                raise FinanceValidationError('A compra mudou ou não está realizada. Reabra a conferência.')
            if e['state'] != (2 if checked else 3):
                raise FinanceValidationError('A compra já está na situação selecionada. Atualize a fatura.',
                                             code='203')
            if checked and day < e['realized_day']:
                realized = '/'.join(e['realized_day'].split('-')[::-1])
                raise FinanceValidationError(
                    f'Informe uma data de conferência igual ou posterior à realização ({realized}).',
                    field='day',
                )
            db.execute('''UPDATE lifecycle_entries SET state=?,reconciled_day=?,reason=?,revision=revision+1
                WHERE id=? AND revision=?''',(3 if checked else 2,day if checked else None,reason.strip(),e['id'],revision))
            return dict(purchase_id=pid,reconciled=checked)

    def replay(self,db,key,digest):
        row=db.execute('''SELECT c.payload_hash,v.purchase_id,v.id FROM card_edit_commands c
            JOIN card_edit_versions v ON v.id=c.edit_id WHERE command_key=?''',(key,)).fetchone()
        if not row:return None
        if row[0]!=digest:raise FinanceValidationError('Comando reutilizado com outros dados.')
        return dict(purchase_id=row[1],edit_id=row[2],replayed=True)

    @contextmanager
    def scope(self,entry,movement):
        context=self.accounts._context
        names=('card_purchase_edit_entry','card_purchase_edit_movement','card_purchase_write')
        old=[getattr(context,n,0) for n in names]
        for n,v in zip(names,(entry,movement or 0,True)):setattr(context,n,v)
        try:yield
        finally:
            for n,v in zip(names,old):setattr(context,n,v)

    def save(self,data,command_payload=None):
        if data.get('scope','individual') not in ('individual','future'):raise FinanceValidationError('Escopo inválido.')
        if data.get('scope')=='future':
            from card_series_edits import CardSeriesEdits
            return CardSeriesEdits(self.accounts).save(data)
        payload=self.normalize(data);key=self.purchases.key(data.get('command_key'))
        digest=self.purchases.digest(payload if command_payload is None else command_payload)
        with self.accounts.write_lock,self.accounts.mutation() as db:
            replay=self.replay(db,key,digest)
            if replay:return replay
            q=self._preview(db,payload)
            if data.get('expected_signature')!=q['signature']:raise FinanceValidationError('A fatura mudou. Confira a prévia novamente.')
            if data.get('confirmed') is not True:raise FinanceValidationError('Confirme a revisão da compra.')
            if q['exceeds_limit'] and data.get('confirm_limit_exceeded') is not True:raise FinanceValidationError('Confirme o limite excedido antes de salvar.')
            return self._write(db,payload,q,key,digest)

    def _write(self,db,payload,q,key,digest,verify=True):
        e=q['entry'];realized=payload['state']=='confirmed';mid=e['movement_id'];links=CardClassifications.validate(db,payload,e)
        with self.scope(e['id'],mid):
            if mid:
                if realized:
                    db.execute('UPDATE movements SET description=?,day=?,cents=?,category_id=?,contact_id=?,payment_method_id=? WHERE id=?',
                        (payload['description'],payload['day'],-payload['cents'],payload['category_id'],links['contact_id'],links['payment_method_id'],mid))
                else:db.execute('UPDATE movements SET deleted=1 WHERE id=?',(mid,));mid=None
            elif realized:
                mid=db.execute('INSERT INTO movements(account_id,description,day,cents,category_id,contact_id,payment_method_id) VALUES(?,?,?,?,?,?,?)',
                    (e['account_id'],payload['description'],payload['day'],-payload['cents'],payload['category_id'],links['contact_id'],links['payment_method_id'])).lastrowid
            db.execute('''UPDATE lifecycle_entries SET description=?,cents=?,category_id=?,contact_id=?,payment_method_id=?,state=?,
                expected_day=?,realized_day=?,movement_id=?,reconciled_day=NULL,revision=revision+1,
                reason='Revisão explícita da compra de cartão.' WHERE id=?''',
                (payload['description'],payload['cents'],payload['category_id'],links['contact_id'],links['payment_method_id'],2 if realized else 1,
                 e['expected_day'] if realized else payload['day'],payload['day'] if realized else None,mid,e['id']))
        from card_members import CardMembers
        member=payload.get('member_id',self.purchases.get(q['purchase_id']).get('member_id'))
        if CardMembers.enabled(db) and member is not None:
            with self.scope(e['id'],mid):CardMembers.attach(db,q['purchase_id'],member)
        version=db.execute('''INSERT INTO card_edit_versions(purchase_id,revision,installments,before_json,after_json)
            VALUES(?,?,?,?,?)''',(q['purchase_id'],e['revision']+1,payload['installments'],
            json.dumps(dict(entry=e,allocations=q['original_allocations']),sort_keys=True),json.dumps(payload,sort_keys=True))).lastrowid
        for a in q['allocations']:
            db.execute('INSERT INTO card_edit_installments VALUES(?,?,?,?,?,?)',
                (version,q['purchase_id'],a['number'],a['cents'],a['closing'],a['due']))
        if db.execute('SELECT revision,cents FROM lifecycle_entries WHERE id=?',(e['id'],)).fetchone()!=(e['revision']+1,payload['cents']):
            raise FinanceValidationError('Revisão financeira divergente; nada foi salvo.')
        db.execute('INSERT INTO card_edit_commands VALUES(?,?,?)',(key,digest,version))
        actual=CardInvoices.build(db,q['card_id']) if verify else None
        if verify and actual['balance_cents']!=q['projected_balance_cents']:raise FinanceValidationError('Saldo divergente após revisão; nada foi salvo.')
        return dict(purchase_id=q['purchase_id'],edit_id=version,replayed=False)
