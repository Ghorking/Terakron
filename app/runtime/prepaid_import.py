"""Reconcile the direction of prepaid card movements against the statement."""
import re
from hashlib import sha256

from bank_report_import import declared_cents
from import_column_mapping import key
from interchange_states import day


def description_direction(description):
    words=' '.join(key(word) for word in re.findall(r'\w+',str(description or '')))
    if re.match(r'^(?:estorno|reembolso|devolucao|cashback|recarga|credito)\b',words):
        return 'credit'
    if re.match(r'^(?:compra|debito|saque|tarifa|anuidade)\b',words):
        return 'debit'
    return None


def review(table, mapping, records, answer):
    if not table.prepaid_statement():
        return None
    positions={role:index for index,role in enumerate(mapping)}
    def cell(line,role):
        index=positions.get(role)
        row=table.rows[line-1]
        return row[index] if index is not None and index<len(row) else None

    def balance(line):
        try:
            return declared_cents(cell(line,'saldo'))
        except (TypeError,ValueError):
            return None

    record_lines={line for line,_ in records}
    days=[]
    for _,record in records:
        try:
            days.append(day(record['data'],'data',True))
        except ValueError:
            continue
    ascending=all(a<=b for a,b in zip(days,days[1:]))
    descending=not ascending and all(a>=b for a,b in zip(days,days[1:]))
    choices={}
    signature=sha256(table.raw+repr(mapping).encode('utf8')).hexdigest()
    if answer is not None:
        if not isinstance(answer,dict) or answer.get('signature')!=signature or not isinstance(answer.get('lines'),dict):
            raise ValueError('O arquivo ou o mapeamento mudou. Confira os movimentos do pré-pago novamente.')
        choices=answer['lines']
    conflicts=[]
    for line,record in records:
        if record.get('_sheet_error'):
            continue
        try:
            cents=abs(declared_cents(record['valor']))
        except (TypeError,ValueError):
            continue
        if not cents:
            continue
        adjacent=line+1 if descending else line-1
        before=None
        if (ascending or descending) and table.header_line<adjacent<=len(table.rows):
            if adjacent in record_lines or key(cell(adjacent,'descricao')) in ('saldoanterior','saldoinicial'):
                before=balance(adjacent)
        after=balance(line)
        delta=after-before if after is not None and before is not None else None
        description=record['descricao']
        expected=description_direction(description)
        if 'credito' in positions and 'debito' in positions:
            mapped='credit' if cell(line,'credito') and declared_cents(cell(line,'credito')) else 'debit'
        else:
            mapped='credit' if record.get('_invoice_non_purchase') else 'debit'
        direction=expected or mapped
        signed=cents if direction=='credit' else -cents
        if (expected and expected!=mapped) or (delta is not None and delta!=signed):
            conflict=dict(line=line,description=description,cents=cents,before=before,after=after,
                          expected=expected,mapped=mapped)
            # Only equivalent purchases from the same mapped table share an answer.
            if (mapped=='debit' and expected!='credit' and delta==cents
                    and 'debito' in positions and key(table.headers[positions['debito']]) in ('compra','compras')
                    and not re.search(r'estorno|reembolso|devolucao|cashback|recarga',key(description))):
                conflict['purchase_balance_increase']=True
            conflicts.append(conflict)
            decision=choices.get(str(line))
            if decision is None:
                continue
            if decision not in ('credit','debit','skip'):
                raise ValueError('Escolha crédito, saída ou conferir depois.')
            if decision=='skip':
                record['_prepaid_deferred']=True
                continue
            direction=decision
            if before is not None and after is not None:
                projected=before+(cents if direction=='credit' else -cents)
                record['_prepaid_difference']=projected-after
        elif not expected:
            # A merchant name alone does not establish the purpose of an incoming credit.
            continue
        for name in ('_invoice_non_purchase','_invoice_refund','_card_adjustment_scope'):
            record.pop(name,None)
        if direction=='credit':
            record.update(_invoice_non_purchase=True,_invoice_refund=True)
            record['_prepaid_credit_label']=('Recarga' if key(description).startswith('recarga') else
                                             'Estorno' if expected=='credit' and key(description).startswith(('estorno','devolucao','reembolso'))
                                             else 'Crédito')
    if any(str(row['line']) not in choices for row in conflicts):
        return dict(prepaid_review_required=True,signature=signature,conflicts=conflicts)
    return None
