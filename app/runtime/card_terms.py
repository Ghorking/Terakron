"""Parcela inicial: somente parcelas restantes entram na dívida e na projeção."""
from finance_validation import FinanceValidationError, INVALID_FIRST_INSTALLMENT, INVALID_INSTALLMENTS
import json


class CardTerms:
    @staticmethod
    def original_amount(cents, count, mode):
        if mode == 'total':
            return cents
        if mode != 'installment':
            raise FinanceValidationError('Escolha total da compra ou valor de cada parcela.', field='amount_mode')
        if type(count) is not int or not 2 <= count <= 1200:
            raise FinanceValidationError(INVALID_INSTALLMENTS if count != 1 else
                'Informe pelo menos duas parcelas para usar o valor de cada parcela.', field='installments')
        total = cents * count
        if total > 99_999_999_999:
            raise FinanceValidationError('Valor total da compra fora do limite permitido.', field='amount')
        return total

    @staticmethod
    def check_opening_overlap(db, card_id, account_id, day, initial_day, payload, first_due, *, preserve_schedule=False, field='purchased'):
        if not initial_day or day >= initial_day:
            return
        from account_dates import initial_date_error_for
        if not (payload.get('invoice_month') or preserve_schedule):
            error = initial_date_error_for(db,account_id,day,initial_day,'da compra')
            raise FinanceValidationError(str(error)+' Informe a primeira parcela em aberto e a fatura correspondente.',
                                         field=field)

        initial_cents, allocated, last_due = db.execute('''SELECT a.cents,
            (SELECT COALESCE(sum(d.cents),0) FROM card_opening_dues d WHERE d.card_id=c.id),
            (SELECT max(d.day) FROM card_opening_dues d WHERE d.card_id=c.id)
            FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=?''',(card_id,)).fetchone()
        if initial_cents >= 0:
            detail = 'O cartão está sem dívida inicial. Confira a data da compra e o saldo informado na abertura.'
        elif allocated != -initial_cents:
            detail = 'Distribua a dívida inicial por vencimento antes de incluir a compra.'
        elif first_due < initial_day or first_due <= last_due:
            detail = 'Informe uma fatura posterior às faturas que já compõem a dívida inicial.'
        else:
            return
        error = initial_date_error_for(db, account_id, day, initial_day, 'da compra')
        raise FinanceValidationError(f'{error} {detail}', field='invoice_month')

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_purchase_terms(
            purchase_id INTEGER PRIMARY KEY REFERENCES card_purchases(id),
            first_number INTEGER NOT NULL CHECK(first_number>=1),
            total_count INTEGER NOT NULL CHECK(total_count>=first_number AND total_count<=1200),
            original_cents INTEGER NOT NULL CHECK(original_cents>0),invoice_month TEXT)''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS card_terms_insert BEFORE INSERT ON card_purchase_terms
            WHEN EXISTS(SELECT 1 FROM card_purchase_commands WHERE purchase_id=NEW.purchase_id)
              OR NOT EXISTS(SELECT 1 FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
                WHERE p.id=NEW.purchase_id AND p.installments=NEW.total_count-NEW.first_number+1
                AND e.cents=(NEW.original_cents/NEW.total_count)*(NEW.total_count-NEW.first_number+1)
                    +max(0,NEW.original_cents%NEW.total_count-NEW.first_number+1))
            BEGIN SELECT RAISE(ABORT,'Parcela inicial deve preservar a dívida restante da compra.'); END''')
        for event in ('UPDATE','DELETE'):
            db.execute('CREATE TRIGGER IF NOT EXISTS card_terms_'+event.lower()+
                ' BEFORE '+event+" ON card_purchase_terms BEGIN SELECT RAISE(ABORT,'Termos originais preservam histórico.'); END")

    @staticmethod
    def normalize(payload, first):
        total=payload['installments'];original=payload['cents']
        if type(first) is not int or not 1<=first<=total:
            raise FinanceValidationError(INVALID_FIRST_INSTALLMENT, field='first_installment')
        if first==1:return payload
        base,extra=divmod(original,total)
        if base<1:raise FinanceValidationError('Cada parcela precisa ter ao menos um centavo.', field='amount')
        remaining=total-first+1
        return dict(payload,installments=remaining,cents=base*remaining+max(0,extra-first+1),
                    first_installment=first,installment_total=total,original_cents=original)

    @staticmethod
    def all(db, identities):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='card_purchase_terms'").fetchone():return {}
        identities=tuple(set(identities))
        if not identities:return {}
        from card_schedule import CardSchedule
        revised=CardSchedule.revised(db)
        result={}
        for offset in range(0,len(identities),500):
            batch=identities[offset:offset+500]
            placeholders=','.join('?' for _ in batch)
            result.update((pid,dict(first_installment=first,installment_total=count,original_cents=cents))
                          for pid,first,count,cents in db.execute(
                              'SELECT purchase_id,first_number,total_count,original_cents FROM card_purchase_terms '
                              'WHERE purchase_id IN ('+placeholders+')',batch))
            if not revised:
                continue
            # Revisões confirmadas prevalecem; uma revisão pode voltar à parcela 1.
            for pid,raw in db.execute('''SELECT v.purchase_id,v.after_json FROM card_edit_versions v
                JOIN card_edit_commands c ON c.edit_id=v.id WHERE v.purchase_id IN ('''+placeholders+''') AND v.id=(SELECT max(v2.id)
                FROM card_edit_versions v2 JOIN card_edit_commands c2 ON c2.edit_id=v2.id
                WHERE v2.purchase_id=v.purchase_id)''',batch):
                value=json.loads(raw)
                result[pid]=dict(first_installment=value.get('first_installment',1),
                    installment_total=value.get('installment_total',value['installments']),
                    original_cents=value.get('original_cents',value['cents']))
        return result

    @classmethod
    def get(cls,db,purchase_id):
        return cls.all(db,[purchase_id]).get(purchase_id,{})

    @staticmethod
    def duplicate_amounts(cents, terms):
        """Os arquivos podem trazer tanto o total original quanto as parcelas restantes."""
        values=dict.fromkeys((abs(cents),terms.get('original_cents',abs(cents))))
        return tuple(f'{value//100}.{value%100:02d}' for value in values)

    @staticmethod
    def with_invoice(payload,data):
        value=data.get('invoice_month','')
        if not value:return payload
        import re
        from datetime import date
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}',value):raise FinanceValidationError('Mês da fatura inválido.', field='invoice_month')
        try:
            date.fromisoformat(value+'-01')
        except ValueError:
            raise FinanceValidationError('Mês da fatura inválido.', field='invoice_month') from None
        if data.get('accept_earlier_invoice') is True:
            # 11/12/2026: o titular confirmou lançar numa fatura anterior à da compra (aviso, não bloqueio).
            return dict(payload,invoice_month=value,accept_earlier_invoice=True)
        return dict(payload,invoice_month=value)

    @staticmethod
    def invoice(allocations,payload,rules):
        month=payload.get('invoice_month')
        if not month:return allocations
        from datetime import date
        from card_calendar import anchored_month
        first=date.fromisoformat(allocations[0]['due'])
        target=date.fromisoformat(month+'-01')
        offset=(target.year-first.year)*12+target.month-first.month
        if offset<0 and not payload.get('accept_earlier_invoice'):
            # 11/12/2026: só recusa fatura anterior à da própria compra e sugere o mesmo mês do ano seguinte.
            hint=target.replace(year=target.year+1)
            tip=' Você quis dizer '+hint.strftime('%m/%Y')+'?' if (hint.year-first.year)*12+hint.month-first.month>=0 else ''
            raise FinanceValidationError('A fatura '+target.strftime('%m/%Y')+' é anterior à fatura da data da compra ('+first.strftime('%m/%Y')+').'+tip+' Escolha outra fatura ou use a fatura calculada.', field='invoice_month')
        result=[]
        for item in allocations:
            cycle=rules.cycle(anchored_month(date.fromisoformat(item['closing']),offset,rules.closing_day))
            result.append(dict(item,closing=cycle.closing.isoformat(),due=cycle.due.isoformat()))
        return result
