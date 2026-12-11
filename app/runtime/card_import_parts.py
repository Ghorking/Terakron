"""Identity and creation of independent installments from an imported invoice."""
import re

from finance_validation import FinanceValidationError


class CardImportParts:
    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS card_import_parts (
            purchase_id INTEGER PRIMARY KEY REFERENCES card_purchases(id),
            batch_id TEXT NOT NULL REFERENCES import_batches(id),
            source_line INTEGER NOT NULL,
            number INTEGER NOT NULL,
            total INTEGER NOT NULL,
            source_title TEXT NOT NULL,
            UNIQUE(batch_id, source_line, number),
            CHECK (number BETWEEN 1 AND total AND total BETWEEN 2 AND 1200)
        )''')
        for action in ('UPDATE', 'DELETE'):
            db.execute(f'''CREATE TRIGGER IF NOT EXISTS card_import_parts_{action.lower()}
                BEFORE {action} ON card_import_parts
                BEGIN SELECT RAISE(ABORT, 'A origem das parcelas importadas preserva o histórico.'); END''')

    @staticmethod
    def labels(db, purchase_ids):
        ids = tuple(set(purchase_ids))
        if not ids or not db.execute('SELECT 1 FROM sqlite_schema WHERE name=?', ('card_import_parts',)).fetchone():
            return {}
        result = {}
        for offset in range(0,len(ids),500):
            batch = ids[offset:offset+500]
            placeholders = ','.join('?' for _ in batch)
            result.update((pid,(number,total,title)) for pid,number,total,title in db.execute(
                'SELECT purchase_id,number,total,source_title FROM card_import_parts WHERE purchase_id IN ('+placeholders+')',
                batch))
        return result

    @staticmethod
    def schedule(db,purchase_id):
        from card_schedule import CardSchedule
        calendar=CardSchedule.sql(db)
        count=CardSchedule.count_sql(db)
        fields=('display_number','total','due','cents')
        rows=db.execute(f'''SELECT part.number,part.total,i.due,i.cents
            FROM card_import_parts source
            JOIN card_import_parts part ON part.batch_id=source.batch_id AND part.source_line=source.source_line
            JOIN card_purchases p ON p.id=part.purchase_id
            JOIN lifecycle_entries e ON e.id=p.entry_id
            JOIN {calendar} i ON i.purchase_id=p.id AND i.number=1
            WHERE source.purchase_id=? AND e.deleted=0 AND {count}=1
            ORDER BY part.number''',(purchase_id,))
        return [dict(zip(fields,row)) for row in rows]

    @staticmethod
    def can_compare(operation):
        return bool(operation.get('imported_part') and operation.get('member_id') is not None
                    and not operation.get('planned') and not operation.get('future_invoice_slots')
                    and operation.get('lifecycle',{}).get('state')!=3)

    @staticmethod
    def choices(data, selected):
        values=data.get('card_part_links',[])
        if not isinstance(values,list) or len(values)>len(selected):
            raise FinanceValidationError('Escolhas de parcelas previstas inválidas.')
        result={}
        references=set()
        selected=set(selected)
        for value in values:
            if not isinstance(value,dict) or value.keys()!={'line','reference','signature'}:
                raise FinanceValidationError('Escolha novamente a previsão da parcela.')
            line,reference,signature=(value['line'],value['reference'],value['signature'])
            if type(line) is not int or line not in selected or line in result:
                raise FinanceValidationError('Escolha uma previsão por linha selecionada.')
            if (not isinstance(reference,str) or not re.fullmatch(r'card-part:[1-9][0-9]{0,18}',reference)
                    or not isinstance(signature,str) or not re.fullmatch(r'[a-f0-9]{64}',signature)):
                raise FinanceValidationError('Escolha novamente a previsão da parcela.')
            if reference in references:
                raise FinanceValidationError('A mesma previsão foi escolhida para mais de uma linha.')
            references.add(reference)
            result[line]=value
        return result

    @classmethod
    def forecast_candidates(cls, db, operation, cents, normalized_title, name_key):
        """Restrict reuse to independent forecasts with recorded provenance."""
        if (not cls.can_compare(operation) or
                not db.execute("SELECT 1 FROM sqlite_schema WHERE name='card_import_parts'").fetchone()):
            return [],False
        part=operation['imported_part']
        member=operation['member_id']
        from card_schedule import CardSchedule
        calendar=CardSchedule.sql(db)
        count=CardSchedule.count_sql(db)
        rows=db.execute(f'''SELECT p.id,e.revision,e.description,part.source_title,a.name
            FROM card_purchases p
            JOIN cards c ON c.id=p.card_id
            JOIN accounts a ON a.id=c.account_id
            JOIN lifecycle_entries e ON e.id=p.entry_id
            JOIN card_purchase_members member ON member.purchase_id=p.id
            JOIN card_import_parts part ON part.purchase_id=p.id
            JOIN {calendar} i ON i.purchase_id=p.id AND i.number=1
            WHERE c.account_id=? AND p.card_id=? AND member.member_id=? AND {count}=1
              AND e.deleted=0 AND e.realized_day IS NULL AND e.movement_id IS NULL AND e.state=1
              AND e.expected_day=? AND i.due=? AND i.cents=? AND part.number=? AND part.total=?
              AND EXISTS(SELECT 1 FROM card_import_parts origin
                         WHERE origin.batch_id=part.batch_id AND origin.source_line=part.source_line
                           AND origin.number<part.number)
            ORDER BY p.id LIMIT 51''', (operation['account_id'],operation['card_id'],member,
              operation['day'],operation['first_invoice_due'],cents,*part)).fetchall()
        if len(rows)>50:
            return [],True
        from card_terms import CardTerms
        terms=CardTerms.all(db,[row[0] for row in rows])
        candidates=[row for row in rows if name_key(row[3])==normalized_title and
                    terms.get(row[0],{}).get('installment_total',1)==1]
        return (candidates,False) if len(candidates)<=1 else ([],True)

    @staticmethod
    def realize(accounts, operation, match, token, line, confirm_limit):
        from card_realizations import CardRealizations
        service=CardRealizations(accounts)
        payload=dict(purchase_id=match['purchase_id'],expected_revision=match['revision'],realized_day=operation['day'])
        quote=service.preview(payload)
        allocations=quote['allocations']
        if (quote['calendar_changed'] or len(allocations)!=1 or allocations[0]['due']!=match['invoice_due']
                or allocations[0]['cents']!=match['cents']):
            raise FinanceValidationError('A previsão mudou de fatura ou de valor. Compare a linha novamente.')
        service.realize(dict(payload,command_key=f'import_{token}_{line}_reuse',expected_signature=quote['signature'],
                             confirm_realization=True,confirm_limit_exceeded=confirm_limit))
        return match['purchase_id']

    @staticmethod
    def record(db, purchase_id, token, source_line, description, number, total):
        db.execute('INSERT INTO card_import_parts VALUES(?,?,?,?,?,?)',
                   (purchase_id, token, source_line, number, total, description))

    @staticmethod
    def create_forecasts(db, service, op, token, source_line, description):
        start, total = op['imported_part']
        future = []
        for number, (due, cents) in enumerate(op['future_invoice_slots'], start+1):
            suffix = f' {number}/{total}'
            title = description[:160-len(suffix)].rstrip() + suffix
            args = dict(card_id=op['card_id'], purchased=op['day'], description=title,
                        amount=f'{cents//100}.{cents%100:02d}', installments=1, invoice_month=due[:7],
                        realize=False, category_id=op.get('category_id'))
            args.update({key:op[key] for key in ('member_id','contact_id','payment_method_id')
                         if op.get(key) is not None})
            quote = service.preview(args)
            allocation = quote['allocations'][0]
            if (allocation['due'],allocation['cents']) != (due,cents):
                raise FinanceValidationError('Uma fatura das parcelas futuras mudou. Confira a prévia novamente.')
            saved = service.create(dict(args, command_key=f'import_{token}_{source_line}_part_{number}',
                                        confirm_plan=True, expected_signature=quote['signature']))
            part_id = saved['purchase_id']
            db.execute('INSERT INTO card_import_parts VALUES(?,?,?,?,?,?)',
                       (part_id, token, source_line, number, total, description))
            future.append(dict(purchase_id=part_id, number=number, total=total, due=due, cents=cents))
        return future
