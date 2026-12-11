from card_schedule import CardSchedule
from card_members import CardMembers
"""Excel de compras ativas do cartão, pronto para revisão e reimportação."""
from calendar import monthrange
from datetime import date

from statement_export import write_excel


class CardPurchaseExport:
    COLUMNS = ('data', 'tipo', 'conta', 'descricao', 'valor', 'cartao', 'parcelas',
               'categoria', 'subcategoria', 'estado', 'registro', 'id_externo', 'parcela_inicial', 'mes_fatura', 'titular',
               'data_prevista', 'data_conferencia', 'pessoa', 'meio')

    @classmethod
    def document(cls, db, card_id, *, format="xlsx", layout="detail", month=None):
        if format not in ("xlsx","csv"):raise ValueError("Escolha Excel ou CSV.")
        if type(card_id) is not int or not 1 <= card_id <= 2**63 - 1:
            raise ValueError('Cartão inválido.')
        card = db.execute('SELECT a.name FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=?', (card_id,)).fetchone()
        if not card:
            raise ValueError('Cartão não encontrado.')
        if layout=='spreadsheet':
            return cls.import_layout(db,card_id,card[0],spreadsheet=format=='xlsx',month=month)
        if month is not None:
            raise ValueError('Exportação por fatura exige o padrão de importação.')
        has_members = CardMembers.enabled(db)
        holder = "COALESCE(member.name,'')" if has_members else "''"
        members = '''LEFT JOIN card_purchase_members pm ON pm.purchase_id=p.id
                LEFT JOIN card_members member ON member.id=pm.member_id''' if has_members else ''
        rows = db.execute('''SELECT p.id,'''+CardSchedule.count_sql(db)+''',e.expected_day,e.realized_day,e.description,
                    e.cents,e.category_id,e.state,e.reconciled_day,COALESCE(contact.name,''),'''+holder+''',COALESCE(method.name,'')
                FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
                LEFT JOIN contacts contact ON contact.id=e.contact_id
                LEFT JOIN payment_methods method ON method.id=e.payment_method_id
                LEFT JOIN card_plan_cancellations x ON x.purchase_id=p.id '''+members+'''
                WHERE p.card_id=? AND e.deleted=0 AND x.purchase_id IS NULL
                ORDER BY COALESCE(e.realized_day,e.expected_day),p.id LIMIT 10001''', (card_id,)).fetchall()
        if len(rows) > 10000:
            raise ValueError('O cartão excede 10.000 compras ativas. Exporte períodos menores pelo extrato do cartão.')
        categories = {identity: (name, parent) for identity, name, parent in
                      db.execute('SELECT id,name,parent_id FROM categories')}
        from card_terms import CardTerms
        terms=CardTerms.all(db,[r[0] for r in rows])
        dues=dict(db.execute('SELECT i.purchase_id,min(i.due) FROM '+CardSchedule.sql(db)+' i JOIN card_purchases p ON p.id=i.purchase_id WHERE p.card_id=? GROUP BY i.purchase_id',(card_id,)))
        data = []
        for identity, installments, expected, realized, description, cents, category_id, state, proof_day, contact, member, method in rows:
            term=terms.get(identity,{})
            cents=term.get('original_cents',cents);installments=term.get('installment_total',installments)
            day = realized or expected
            if not day:
                continue
            category = categories.get(category_id)
            parent = categories.get(category[1]) if category and category[1] else None
            data.append((date.fromisoformat(day), 'despesa', card[0], str(description), abs(cents) / 100,
                         card[0], installments, parent[0] if parent else (category[0] if category else ''),
                         category[0] if parent else '', 'conciliado' if state==3 else 'confirmado' if realized else 'previsto',
                         'realizado' if realized else 'planejado',
                         f'terakron-card:{card_id}:{identity}',term.get('first_installment',1),(dues.get(identity) or '')[:7],
                         member,date.fromisoformat(expected) if expected else None,
                         date.fromisoformat(proof_day) if proof_day else None,contact,method))
        date_columns = (1, 16, 17)
        if format=='csv':
            import csv,io
            from statement_export import StatementExport
            stream=io.StringIO(newline='');writer=csv.writer(stream,delimiter=';',lineterminator='\r\n');writer.writerow(cls.COLUMNS)
            for row in data:
                values=list(row)
                for index in date_columns:
                    if values[index-1] is not None:
                        values[index-1]=values[index-1].strftime('%d/%m/%Y')
                values[4]=f'{values[4]:.2f}'.replace('.',',')
                writer.writerow([StatementExport.safe(value) for value in values])
            return dict(filename=f'compras_cartao_{card_id}.csv',content=stream.getvalue().encode('utf-8-sig'),mime='text/csv; charset=utf-8')
        content = write_excel(cls.COLUMNS, data, date_columns=date_columns, amount_column=5,
                              widths=(14,14,20,42,15,24,12,24,24,16,16,34,16,16,24,16,18,28,22))
        return dict(filename=f'compras_cartao_{card_id}.xlsx', content=content,
                    mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    @classmethod
    def import_layout(cls, db, card_id, name, *, spreadsheet, month=None):
        from card_import_parts import CardImportParts
        from card_terms import CardTerms
        from spreadsheet_export import SpreadsheetExport

        filters={alias:'' for alias in ('i.due','f.invoice_due','a.due')}
        params=(card_id,)
        stem=f'compras_cartao_{card_id}'
        if month is not None:
            start=date.fromisoformat(month+'-01')
            end=start.replace(day=monthrange(start.year,start.month)[1])
            filters={column:f' AND {column} BETWEEN ? AND ?' for column in filters}
            params+=(start.isoformat(),end.isoformat())
            stem+=f'_{month}'
        rows = db.execute('''SELECT p.id,i.number,i.due,i.cents,e.expected_day,e.realized_day,e.description,e.state,
                   '''+CardSchedule.count_sql(db)+''',
                   COALESCE(parent.name,category.name,''),CASE WHEN parent.id IS NULL THEN '' ELSE category.name END,
                   COALESCE(contact.name,''),COALESCE(method.name,''),COALESCE(member.name,'')
            FROM '''+CardSchedule.sql(db)+''' i JOIN card_purchases p ON p.id=i.purchase_id
            JOIN lifecycle_entries e ON e.id=p.entry_id
            LEFT JOIN card_purchase_members pm ON pm.purchase_id=p.id LEFT JOIN card_members member ON member.id=pm.member_id
            LEFT JOIN categories category ON category.id=e.category_id LEFT JOIN categories parent ON parent.id=category.parent_id
            LEFT JOIN contacts contact ON contact.id=e.contact_id LEFT JOIN payment_methods method ON method.id=e.payment_method_id
            LEFT JOIN card_plan_cancellations x ON x.purchase_id=p.id
            WHERE p.card_id=? AND e.deleted=0 AND x.purchase_id IS NULL'''+filters['i.due']+'''
            ORDER BY i.due,p.id,i.number LIMIT 10001''',params).fetchall()
        purchase_ids=list(dict.fromkeys(row[0] for row in rows))
        parts=CardImportParts.labels(db,purchase_ids)
        terms=CardTerms.all(db,purchase_ids)
        items=[]
        for pid,number,due,cents,expected,actual,description,state,count,category,child,contact,method,member in rows:
            term=terms.get(pid,{})
            if pid in parts and count==1 and term.get('installment_total',1)==1:
                display_number,total,_=parts[pid]
            else:
                display_number=number+term.get('first_installment',1)-1
                total=term.get('installment_total',count)
            items.append({'Venc. Fatura':due,'Data prevista':expected,'Data efetiva':actual,'Descrição':description,
                          'Categoria':category,'Subcategoria':child,'Contato':contact,'Forma':method,'Cartão':member,
                          'Tipo':'Despesa','Status':'Conciliado' if state==3 else 'Realizado' if actual else 'Previsto',
                          'Valor previsto':-cents,'Valor efetivo':-cents if actual else '',
                          'Conta':name,'ID Único':f'terakron-cartao:{card_id}:{pid}:{number}',
                          'Repetição':f'{display_number}/{total}' if total>1 else ''})
        for movement_id,day,due,cents,description,category,child in db.execute('''SELECT m.id,m.day,f.invoice_due,m.cents,m.description,
                CASE WHEN c.parent_id IS NULL THEN c.name ELSE parent.name END,
                CASE WHEN c.parent_id IS NULL THEN NULL ELSE c.name END
                FROM card_invoice_refunds f JOIN movements m ON m.id=f.movement_id
                LEFT JOIN categories c ON c.id=m.category_id LEFT JOIN categories parent ON parent.id=c.parent_id
                WHERE f.card_id=? AND m.deleted=0'''+filters['f.invoice_due']+'''
                ORDER BY f.invoice_due,m.id LIMIT 10001''',params):
            items.append({'Tipo':'Despesa','Status':'Realizado','Data prevista':day,'Data efetiva':day,
                'Venc. Fatura':due,'Valor previsto':cents,'Valor efetivo':cents,'Descrição':description,'Conta':name,'Categoria':category,'Subcategoria':child,
                'ID Único':f'terakron-estorno:{card_id}:{movement_id}'})
        linked = db.execute('''SELECT r.id,a.number,r.day,a.due,a.cents,e.description
            FROM card_refunds f JOIN card_purchases p ON p.id=f.purchase_id JOIN lifecycle_entries e ON e.id=p.entry_id
            JOIN reversals r ON r.id=f.reversal_id JOIN card_refund_allocations a ON a.reversal_id=r.id
            WHERE p.card_id=? AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id)'''+filters['a.due']+'''
            ORDER BY a.due,r.id,a.number LIMIT 10001''',params)
        for identity,number,day,due,cents,description in linked:
            items.append({'Tipo':'Despesa','Status':'Realizado','Data prevista':day,'Data efetiva':day,
                'Venc. Fatura':due,'Valor previsto':cents,'Valor efetivo':cents,'Descrição':'Crédito · '+description,
                'Conta':name,'ID Único':f'terakron-credito:{card_id}:{identity}:{number}'})
        if len(items)>10000:
            raise ValueError('O cartão excede 10.000 linhas no modelo de importação.')
        return SpreadsheetExport.document(stem,items,spreadsheet=spreadsheet)
