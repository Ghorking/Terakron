from category_scope import supports
"""Account import against the beta's authorized workspace transaction."""

from datetime import date, datetime, time, timedelta
from pathlib import Path
import json

from beta_writes import BoundAccounts
from card_schedule import CardSchedule
from cards import Cards
from contacts import Contacts
from file_imports import ImportFiles, Imports
from import_preview_store import ImportPreviewStore


def encode_cell(value):
    if isinstance(value, datetime):
        return {"datetime": value.isoformat()}
    if isinstance(value, date):
        return {"date": value.isoformat()}
    if isinstance(value, (time, timedelta)):
        return str(value)
    raise TypeError(f"Tipo inesperado na prévia: {type(value).__name__}")


def decode_cell(value):
    if set(value) == {"datetime"}:
        return datetime.fromisoformat(value["datetime"])
    if set(value) == {"date"}:
        return date.fromisoformat(value["date"])
    return value


class ImportAccounts(BoundAccounts):
    def list(self):
        with self.connect() as db:
            return [dict(id=identity, name=name, active=bool(active), initial_day=day, card_id=card)
                    for identity, name, active, day, card in db.execute("""
                        SELECT a.id,a.name,a.active,a.initial_day,c.id
                        FROM accounts a LEFT JOIN cards c ON c.account_id=a.id
                        ORDER BY a.name COLLATE NOCASE
                    """)]


class WorkspaceImports(Imports):
    MAX_HISTORY_MATCHES = 12000

    def __init__(self, db, user_id, token, *, writable):
        accounts = ImportAccounts(db, user_id, "import-accounts", writable=writable)
        accounts.contacts = Contacts(accounts)
        super().__init__(accounts)
        self.store = ImportPreviewStore(db, token)
        self.rule_actor = user_id

    def catalog(self):
        result = super().catalog()
        result['cards'] = Cards(self.accounts).list()
        with self.accounts.connect() as db:
            result['card_members']=[dict(id=i,card_id=c,name=n,active=bool(active)) for i,c,n,active in db.execute('SELECT id,card_id,name,active FROM card_members')]
        return result

    def check_preview_capacity(self, previous, session):
        # The store checks the session and replaces the row in the same write.
        return previous if self.store.valid_token(previous) else None

    def save_preview(self, preview, previous):
        payload = json.dumps(preview, default=encode_cell, ensure_ascii=False).encode("utf-8")
        return self.store.save(payload, previous=previous)

    def load_preview(self, token, session):
        payload = self.store.load(token)
        if payload is None:
            raise ValueError("Prévia expirada ou indisponível. Gere uma nova prévia.")
        return json.loads(payload, object_hook=decode_cell)

    def finish_preview(self, db, token):
        self.store.discard(token)

    def remember_receipt(self, db, batch_id, user_id):
        db.execute('''CREATE TABLE IF NOT EXISTS import_receipt_actors(
            batch_id TEXT PRIMARY KEY REFERENCES import_batches(id), actor_id INTEGER NOT NULL)''')
        db.execute('INSERT OR IGNORE INTO import_receipt_actors(batch_id,actor_id) VALUES(?,?)',
                   (batch_id,user_id))

    def recover_receipt(self, db, batch_id, session, user_id):
        if not self.store.valid_token(batch_id):
            return None
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_receipt_actors'").fetchone():
            row = db.execute('''SELECT b.result FROM import_batches b
                LEFT JOIN import_receipt_actors r ON r.batch_id=b.id
                WHERE b.id=? AND (b.session_hash=? OR r.actor_id=?)''',
                (batch_id,self.session_hash(session),user_id)).fetchone()
        else:
            row = db.execute('SELECT result FROM import_batches WHERE id=? AND session_hash=?',
                             (batch_id,self.session_hash(session))).fetchone()
        return json.loads(row[0]) if row else None

    def known_external_ids(self, source, external_ids):
        from spreadsheet_import import SpreadsheetImport
        with self.accounts.connect() as db:
            return SpreadsheetImport.identifiers_for_source(db, source, external_ids)

    def duplicate_matches(self, existing, op):
        _, month = self.batch_key(op)
        if not op.get('card_id') or not month:
            matches = super().duplicate_matches(existing, op)
            if op.get('kind')=='income' and not op.get('planned') and any(
                    label.startswith('planejamento ') for label in matches):
                from investment_income_forecasts import matching_forecast
                with self.accounts.connect() as db:
                    candidate = matching_forecast(db,dict(movement=0,account=op['account_id'],day=op['day'],
                        cents=self.accounts.parse_amount(op['amount']),memo=op['description']))
                if candidate:
                    return [label for label in matches if label!=f'planejamento {candidate[0]}']
            return matches
        keys = [(self.fingerprint(op), month), (self.comparison_key(op), month)]
        if op.get('reviewed_installment_cents'):
            cents = op['reviewed_installment_cents']
            installment = dict(op, amount=f'{cents//100}.{cents%100:02d}')
            keys.extend(((self.fingerprint(installment), month), (self.comparison_key(installment), month)))
        matches=list(dict.fromkeys(label for key in keys for label in existing.get(key, ())))
        detailed={label.partition(', parcela ')[0] for label in matches
                  if label.startswith('compra de cartão ') and ', parcela ' in label}
        return [label for label in matches if label.partition(': ')[0] not in detailed]

    def matching_existing(self, source, items):
        valid = [row for row in items if not row["errors"]]
        if not valid:
            return {}
        wanted = set()
        bank_fingerprints = set()
        card_fingerprints = set()
        movements, transfers, forecasts, cards, refunds = set(),set(),set(),set(),set()
        exported_installments = {}
        described_installments = {}
        described_slots = 0

        def amount(cents):
            cents = abs(cents)
            return f"{cents // 100}.{cents % 100:02d}"

        for row in valid:
            op = row['operation']
            kind, day = op['kind'],op['day']
            account = op.get('account_id',op.get('source_id'))
            cents = self.accounts.parse_amount(op['amount'])
            destination = op.get('destination_id')
            comparison, month = self.batch_key(op)
            if op.get('card_id') and month:
                wanted.update(((row['fingerprint'],month),(comparison,month)))
                card_fingerprints.add((row['fingerprint'],op['card_id'],month,kind))
                if op.get('reviewed_installment_cents'):
                    installment = dict(op, amount=amount(op['reviewed_installment_cents']))
                    installment_fingerprint = self.fingerprint(installment)
                    wanted.update(((installment_fingerprint,month),(self.comparison_key(installment),month)))
                    card_fingerprints.add((installment_fingerprint,op['card_id'],month,kind))
                if kind=='expense':
                    cards.add((day,account,month))
            else:
                wanted.update((row['fingerprint'],comparison))
                bank_fingerprints.add(row['fingerprint'])
            if kind=='invoice_refund':
                refunds.add((day,account,cents,month))
            elif not op.get('card_id'):
                if kind=='transfer':
                    transfers.add((day,account,destination,cents))
                else:
                    movements.add((day,account,cents if kind=='income' else -cents))
                forecasts.add((day,account,destination,kind,cents))
            external = str(row.get('raw',{}).get('id_externo') or '')
            if op.get('card_id') and op.get('first_invoice_due') and external.startswith('externo:terakron-cartao:'):
                exported_installments[(op['account_id'],op['day'],op['first_invoice_due'],op['amount'],
                                       op['description'].strip().casefold())] = (row['fingerprint'],month)
            for due,slot_cents,name,part,total,_ in self.described_slots(op, row.get('raw', {})):
                described_slots += 1
                if described_slots > self.MAX_HISTORY_MATCHES:
                    raise ValueError('Há muitas parcelas para conferir. Divida o arquivo em períodos menores.')
                key = (account,day,due,slot_cents)
                described_installments.setdefault(key, []).append((
                    name,part,total,op.get('member_id'),row['fingerprint'],month,
                ))
        matches = {}

        def collect(operation, label, month=None):
            for key in (self.fingerprint(operation),self.comparison_key(operation)):
                if month is not None:
                    key = (key, month)
                if key in wanted:matches.setdefault(key, []).append(label)

        def rows(db, sql, params):
            result = db.execute(sql, (*params, self.MAX_HISTORY_MATCHES + 1)).fetchall()
            if len(result) > self.MAX_HISTORY_MATCHES:
                raise ValueError("Há muitos registros para conferir. Divida o arquivo em períodos menores.")
            return result

        def values_query(width):
            return 'SELECT '+','.join(f"json_extract(value,'$[{n}]')" for n in range(width))+' FROM json_each(?)'

        triples=values_query(3)
        card_dates=values_query(3)
        with self.accounts.connect() as db:
            schedule = CardSchedule.sql(db) if cards or card_fingerprints else None
            if refunds:
                for identity, aid, day, description, cents, month in rows(db, f"""
                    SELECT m.id,m.account_id,m.day,m.description,m.cents,substr(f.invoice_due,1,7)
                    FROM card_invoice_refunds f JOIN movements m ON m.id=f.movement_id
                    WHERE m.deleted=0 AND (m.day,m.account_id,m.cents,substr(f.invoice_due,1,7)) IN ({values_query(4)})
                    ORDER BY m.id LIMIT ?
                """, (json.dumps(list(refunds)),)):
                    collect(dict(kind='invoice_refund',account_id=aid,day=day,description=description,
                                 amount=amount(cents)),f'crédito de estorno {identity}',month)
            for identity, aid, day, description, cents, transfer_id in rows(db, f"""
                SELECT m.id,m.account_id,m.day,m.description,m.cents,m.transfer_id FROM movements m
                    LEFT JOIN transfers t ON t.id=m.transfer_id
                    WHERE m.deleted=0 AND (m.transfer_id IS NULL OR t.deleted=0)
                      AND (m.day,m.account_id,m.cents) IN ({triples})
                  AND NOT EXISTS(SELECT 1 FROM lifecycle_entries e JOIN card_purchases p ON p.entry_id=e.id
                              WHERE e.movement_id=m.id)
                  AND NOT EXISTS(SELECT 1 FROM card_invoice_refunds f WHERE f.movement_id=m.id)
                ORDER BY m.deleted,m.day DESC,m.id DESC LIMIT ?
            """, (json.dumps(list(movements)),)):
                collect(dict(kind="income" if cents > 0 else "expense", account_id=aid,
                             day=day, description=description, amount=amount(cents)),
                        f"transferência {transfer_id}" if transfer_id is not None else f"lançamento {identity}")

            for identity, origin, target, day, description, cents, deleted in rows(db, f"""
                SELECT id,source_id,destination_id,day,description,cents,deleted FROM transfers
                WHERE deleted=0 AND (day,source_id,destination_id,cents) IN ({values_query(4)})
                ORDER BY day DESC,id DESC LIMIT ?
            """, (json.dumps(list(transfers)),)):
                collect(dict(kind="transfer", source_id=origin, destination_id=target, day=day,
                             description=description, amount=amount(cents)),
                        f"transferência {identity}" + (" excluída" if deleted else ""))

            for identity, kind, aid, target, description, cents, day in rows(db, f"""
                WITH requested(day,account,destination,kind,cents) AS ({values_query(5)})
                SELECT e.id,e.kind,e.account_id,e.destination_id,e.description,e.cents,e.expected_day
                FROM requested w JOIN lifecycle_entries e ON e.account_id=w.account
                    AND e.expected_day IS w.day AND e.destination_id IS w.destination
                    AND e.kind=w.kind AND e.cents=w.cents
                WHERE e.realized_day IS NULL AND e.deleted=0
                  AND NOT EXISTS(SELECT 1 FROM card_purchases p WHERE p.entry_id=e.id)
                  AND NOT EXISTS (SELECT 1 FROM lifecycle_occurrences o
                      LEFT JOIN recurrences r ON r.id=o.recurrence_id
                      LEFT JOIN transfer_recurrences t ON t.id=o.transfer_recurrence_id
                      WHERE o.entry_id=e.id AND COALESCE(r.active,t.active,0)=0)
                ORDER BY e.id LIMIT ?
            """, (json.dumps(list(forecasts)),)):
                collect(dict(kind=kind, account_id=aid, destination_id=target, day=day,
                             description=description, amount=amount(cents)), f"planejamento {identity}")

            card_rows=rows(db,f"""
                WITH requested(day,account,month) AS ({card_dates})
                SELECT p.id,c.account_id,w.day,e.description,e.cents,e.deleted,x.purchase_id,w.month
                FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
                JOIN cards c ON c.id=p.card_id LEFT JOIN card_plan_cancellations x ON x.purchase_id=p.id
                JOIN requested w ON w.account=c.account_id AND w.day=COALESCE(e.realized_day,e.expected_day)
                WHERE e.deleted=0 AND x.purchase_id IS NULL AND EXISTS(SELECT 1 FROM {schedule} i WHERE i.purchase_id=p.id
                    AND i.due>=w.month||'-01' AND i.due<=w.month||'-31')
                ORDER BY p.id,w.month LIMIT ?
            """,(json.dumps(list(cards)),)) if cards else []
            from card_terms import CardTerms
            terms=CardTerms.all(db,[row[0] for row in card_rows])
            for identity,aid,day,description,cents,deleted,canceled,month in card_rows:
                display_day = '/'.join(reversed(day.split('-')))
                display_amount = amount(cents).replace('.', ',')
                state = ' cancelada' if deleted or canceled else ''
                label=f'compra de cartão {identity}{state}: {description} · {display_day} · −R$ {display_amount}'
                for candidate in CardTerms.duplicate_amounts(cents,terms.get(identity,{})):
                    collect(dict(kind='expense',account_id=aid,day=day,description=description,amount=candidate),label,month)

            if cards:
                from card_fixed_series import CardFixedSeries
                if CardFixedSeries.enabled(db):
                    fixed=rows(db, f"""
                        WITH requested(day,account,month) AS ({card_dates})
                        SELECT s.id,c.account_id,w.month
                        FROM requested w JOIN cards c ON c.account_id=w.account
                        JOIN card_fixed_series s ON s.card_id=c.id AND s.start=w.day
                        WHERE NOT EXISTS(SELECT 1 FROM card_fixed_instances i WHERE i.series_id=s.id AND i.number=1)
                          AND NOT EXISTS(SELECT 1 FROM card_fixed_omissions i WHERE i.series_id=s.id AND i.number=1)
                        ORDER BY s.id,w.month LIMIT ?
                    """, (json.dumps(list(cards)),))
                    for identity,aid,month in fixed:
                        first=CardFixedSeries.scheduled(db,identity,1)
                        if first['due'][:7]==month:
                            collect(dict(kind='expense',account_id=aid,day=first['purchased'],description=first['description'],
                                         amount=amount(first['cents'])),f'início da série fixa {identity}',month)

            if exported_installments:
                for pid, account_id, day, due, description, cents, part in rows(db, '''
                    SELECT p.id,c.account_id,COALESCE(e.realized_day,e.expected_day),i.due,e.description,i.cents,i.number
                    FROM '''+schedule+''' i JOIN card_purchases p ON p.id=i.purchase_id
                    JOIN lifecycle_entries e ON e.id=p.entry_id JOIN cards c ON c.id=p.card_id
                    WHERE e.deleted=0 AND NOT EXISTS(SELECT 1 FROM card_plan_cancellations x WHERE x.purchase_id=p.id)
                      AND (COALESCE(e.realized_day,e.expected_day),c.account_id,substr(i.due,1,7)) IN ('''+card_dates+''')
                    ORDER BY p.id,i.number LIMIT ?''',(json.dumps(list(cards)),)):
                    key = exported_installments.get((account_id,day,due,amount(cents),description.strip().casefold()))
                    if key:
                        matches.setdefault(key,[]).append(f'compra de cartão {pid}, parcela {part} da fatura {due}')

            if described_installments:
                count = CardSchedule.count_sql(db)
                installments = rows(db, f"""
                    WITH wanted(account, day, due, cents) AS ({values_query(4)})
                    SELECT p.id,c.account_id,w.day,i.due,e.description,i.cents,i.number,
                           {count},pm.member_id,e.deleted,x.purchase_id
                    FROM wanted w
                    JOIN cards c ON c.account_id=w.account
                    JOIN card_purchases p ON p.card_id=c.id
                    JOIN lifecycle_entries e ON e.id=p.entry_id AND COALESCE(e.realized_day,e.expected_day)=w.day
                    JOIN {schedule} i ON i.purchase_id=p.id AND i.due=w.due AND i.cents=w.cents
                    LEFT JOIN card_purchase_members pm ON pm.purchase_id=p.id
                    LEFT JOIN card_plan_cancellations x ON x.purchase_id=p.id
                    WHERE e.deleted=0 AND x.purchase_id IS NULL
                    ORDER BY p.id,i.number LIMIT ?
                """, (json.dumps(list(described_installments)),))
                from card_import_parts import CardImportParts
                part_labels = CardImportParts.labels(db, (record[0] for record in installments))
                for pid, aid, day, due, description, cents, part, count, member, deleted, canceled in installments:
                    current = terms.get(pid, {})
                    total_count = current.get('installment_total', count)
                    settled_name = ImportFiles.described_installment_reference(description)
                    name = self.name_key(settled_name[0] if settled_name else description)
                    for incoming, number, total, holder, fingerprint, reviewed_month in described_installments[(aid, day, due, cents)]:
                        actual_part, actual_count, actual_name = part, total_count, name
                        if count==total_count==1:
                            if pid in part_labels:
                                actual_part,actual_count,source_title = part_labels[pid]
                                actual_name = self.name_key(source_title)
                            elif due[:7]!=reviewed_month and settled_name:
                                _,actual_part,actual_count = settled_name
                        if (incoming, number, total) != (actual_name, actual_part, actual_count):
                            continue
                        if holder is not None and member is not None and holder != member:
                            continue
                        state = ' cancelada' if deleted or canceled else ''
                        display_due = '/'.join(reversed(due.split('-')))
                        label = f'compra de cartão {pid}{state}, parcela {actual_part}/{actual_count} da fatura {display_due}'
                        matches.setdefault((fingerprint,reviewed_month), []).append(label)

            from import_record_state import active_sql
            active_record = active_sql(db)
            for key, line, batch in rows(db, f"""
                SELECT fingerprint,line,batch_id FROM import_records r
                WHERE source=? AND fingerprint IN (SELECT value FROM json_each(?)) AND {active_record}
                ORDER BY batch_id,line LIMIT ?
            """, (source, json.dumps(sorted(bank_fingerprints)))):
                matches.setdefault(key, []).append(f"registro {line} do lote {batch}")
            if card_fingerprints:
                imported = rows(db, f"""
                    WITH requested(fingerprint,card,month,kind) AS ({values_query(4)})
                    SELECT r.fingerprint,w.month,r.line,r.batch_id
                    FROM requested w JOIN import_records r ON r.fingerprint=w.fingerprint AND r.source=?
                    WHERE {active_record} AND ((w.kind='expense' AND r.kind IN ('expense','planned_expense') AND EXISTS(
                        SELECT 1 FROM card_purchases p JOIN {schedule} i ON i.purchase_id=p.id
                        WHERE p.id=r.record_id AND p.card_id=w.card
                          AND i.due>=w.month||'-01' AND i.due<=w.month||'-31'))
                       OR (w.kind='invoice_refund' AND r.kind='invoice_refund' AND EXISTS(
                        SELECT 1 FROM card_invoice_refunds f WHERE f.movement_id=r.record_id
                          AND f.card_id=w.card AND substr(f.invoice_due,1,7)=w.month)))
                    ORDER BY r.batch_id,r.line,w.month LIMIT ?
                """, (json.dumps(list(card_fingerprints)), source))
                for key, month, line, batch in imported:
                    matches.setdefault((key,month), []).append(f"registro {line} do lote {batch}")
        return matches


class BetaImports:
    PREVIEW_FIELDS = frozenset(("filename", "content", "source", "corrections",
                                "create_rule",
                                "previous_preview", "default_account_id", "default_card_id", "default_invoice_month",
                                "invert_sign", "import_profile", "description_as_contact", "include_forecast_hints", "auto_fill_history", "column_mapping", "remember_columns", "sheet_name", "sheet_names", "sheet_options", "fragment_choices", "date_order", "prepaid_choices"))
    COMMIT_FIELDS = frozenset(("preview_id", "lines", "allow_duplicates",
                               "confirm_reconciliation", "existing_links",
                               "planning_realizations", "conference_choices", "confirm_card_limit", "card_part_links",
                               "forecast_new_lines"))

    def __init__(self, finance):
        self.finance = finance

    def rule_settings(self, token, workspace, data):
        from import_rules import ImportRules
        with self.finance.bound(token,workspace,write=bool(data)) as (db,context):
            if data:ImportRules.configure(db,context.user_id,data['enabled'])
            return {'enabled':ImportRules.enabled(db,context.user_id)}

    def ai_settings(self, token, workspace, data):
        from import_ai import ImportAI
        with self.finance.bound(token, workspace, write=bool(data)) as (db, context):
            if data:
                ImportAI.configure(db, context.user_id, data['enabled'])
            return {'enabled':ImportAI.enabled(db, context.user_id)}

    def ai_suggest(self, token, workspace, data):
        """Read-only personal suggestion; saving and financial validation stay separate."""
        from import_ai import ImportAI
        if (set(data) != {'description','kind'} or data['kind'] not in ('income','expense')
                or not isinstance(data['description'],str) or not data['description'].strip()
                or len(data['description'])>160):
            raise ValueError('Informe a descrição e a natureza do lançamento.')
        with self.finance.bound(token, workspace) as (db, context):
            enabled=ImportAI.enabled(db,context.user_id)
            result={'enabled':enabled,'suggestion':None}
            if not enabled:
                return result
            importer=WorkspaceImports(db,context.user_id,token,writable=False)
            categories={c['id']:c for c in importer.catalog()['categories'] if c.get('active',True)}
            allowed={i for i,c in categories.items() if supports(c,data['kind'])}
            suggestion=ImportAI.suggest(db,context.user_id,data['description'],allowed)
            if suggestion:
                category=categories[suggestion['category_id']]
                parent=categories.get(category.get('parent_id'))
                result['suggestion']=dict(suggestion,label=' / '.join(
                    [parent['name'],category['name']] if parent else [category['name']]))
            return result

    def preview(self, token, workspace, data):
        if not isinstance(data, dict) or set(data) - self.PREVIEW_FIELDS:
            raise ValueError("Dados de prévia inválidos.")
        # Reject unauthorized calls before decoding Excel. Parsing does not hold
        # the shared identity lock. The write boundary revalidates access.
        self.finance.require_write_access(token, workspace)
        from import_native_columns import ImportColumns
        filename=data.get('filename')
        suffix=Path(filename).suffix.lower() if isinstance(filename,str) else ''
        tabular=suffix in ('.csv','.xls','.xlsx')
        profile=data.get('import_profile','')
        automatic=(tabular and profile in ('account-auto','card-auto')
                   and self.ai_settings(token,workspace,{})['enabled'])
        table=None
        try:
            prepared = Imports(None).prepare_preview(data)
        except ValueError as error:
            message=str(error)
            structural=any(marker in message for marker in (
                'Cabeçalho inválido:', 'CSV não reconhecido', 'O Excel precisa de',
                'Use o modelo Excel do TeraKron', 'Outra tabela financeira',
                'mais de uma aba', 'contém outra tabela financeira', 'mais de uma tabela',
                'não identifiquei um cabeçalho', 'não tem cabeçalho'))
            if automatic and structural:
                return self.preview_recognized_structure(token,workspace,data,original_error=error)
            if not any(marker in message for marker in (
                    'Cabeçalho inválido:', 'CSV não reconhecido', 'O Excel precisa de',
                    'Use o modelo Excel do TeraKron')):
                raise
            table=ImportColumns.inspect(data,analyze_sheets=self.ai_settings(token,workspace,{})['enabled'])
        else:
            if automatic:
                records=prepared[1]
                native=any(row.get('_identified_bank') or row.get('_sheet_model') or row.get('_spreadsheet_export')
                           or row.get('_ofx_source') or row.get('_source_model') for _,row in records)
                if not native:
                    recognized=self.preview_recognized_structure(token,workspace,data,allow_unknown=True)
                    if recognized is not None:
                        return recognized
            table=ImportColumns.recognized_extras(data,prepared)
            if table is None and 'column_mapping' in data:
                raise ValueError('O arquivo já tem formato reconhecido e não oferece colunas adicionais para mapear. Gere a prévia sem remapeamento.')
        from import_ai import ImportAI
        with self.finance.bound(token, workspace, write=True) as (db, context):
            ai_enabled=ImportAI.enabled(db,context.user_id)
            mapping=None
            if table is not None:
                mapping=data.get('column_mapping')
                if mapping is None:
                    mapping=ImportColumns.saved(db,context.user_id,table.signature)
                    if mapping is not None:
                        try:
                            table.validate_mapping(mapping)
                        except ValueError:
                            return dict(table.proposal(analyze_samples=ai_enabled), error='A identificação salva precisa ser revisada para este formato.')
                if mapping is None:
                    return table.proposal(analyze_samples=ai_enabled)
                if data.get('invert_sign'):
                    raise ValueError('Confira os sinais nas colunas identificadas antes de aplicar inversão.')
                prepared=table.prepare(mapping)
            ImportPreviewStore.install(db)
            importer = WorkspaceImports(db, context.user_id, token, writable=True)
            result=importer.preview(data, token, prepared=prepared)
            result['ai_enabled']=ai_enabled
            if result['ai_enabled']:
                ai_model=ImportAI.model(db,context.user_id)
                categories={c['id']:c for c in importer.catalog()['categories'] if c.get('active',True)}
                for row in result['rows']:
                    if row.get('classification') or row.get('rule_suggestion') or row.get('errors') or row.get('kind') not in ('income','expense'):
                        continue
                    allowed={i for i,c in categories.items() if supports(c,row['kind'])}
                    suggestion=ImportAI.predict(ai_model,row.get('description',''),allowed)
                    if suggestion:
                        category=categories[suggestion['category_id']]
                        parent=categories.get(category.get('parent_id'))
                        row['ai_suggestion']=dict(suggestion,category=parent['name'] if parent else category['name'],subcategory=category['name'] if parent else '')
            if table is not None:
                if data.get('remember_columns') and 'column_mapping' in data:
                    ImportColumns.save(db,context.user_id,table.signature,mapping)
                result['column_mapping_info']=dict(table.proposal(),selected=mapping)
            return result

    def preview_recognized_structure(self, token, workspace, data, *, original_error=None, allow_unknown=False):
        from import_column_mapping import DateOrderChoice, ImportColumns, SheetChoice, TableChoice
        names=data.get('sheet_names', [data.get('sheet_name')])
        multiple='sheet_names' in data
        if multiple and (not isinstance(names,list) or not 1<=len(names)<=32
                or any(not isinstance(n,str) or not n for n in names) or len(set(names))!=len(names)):
            raise ValueError('Selecione abas diferentes para continuar.')
        per_sheet=data.get('sheet_options',{})
        if not isinstance(per_sheet,dict) or any(n not in names or not isinstance(v,dict) for n,v in per_sheet.items()):
            raise ValueError('Opções de aba inválidas.')
        import hashlib
        digest=hashlib.sha256()
        combined=[]
        with self.finance.bound(token, workspace, write=True) as (db, context):
            for index,name in enumerate(names):
                options=per_sheet.get(name,{}) if multiple else data
                try:
                    table=ImportColumns.inspect(dict(data,sheet_name=name),analyze=True)
                except SheetChoice as choice:
                    return dict(sheet_selection_required=True,sheets=choice.names)
                except TableChoice as choice:
                    return dict(table_selection_required=True,tables=choice.tables,
                                table_sheet=choice.sheet, period_blocks='row_start' in choice.tables[0])
                except ValueError as error:
                    if str(error)!='Não identifiquei um cabeçalho único. Confira a tabela e seus nomes de colunas.':
                        raise
                    if allow_unknown:
                        return None
                    if original_error and not options.get('column_mapping'):
                        raise error from original_error
                    raise
                mapping=options.get('column_mapping')
                if mapping is None:
                    mapping=table.learned(db,context.user_id)
                    if mapping is None:
                        mapping=ImportColumns.saved(db,context.user_id,table.signature)
                if mapping is None:
                    from import_ai import ImportAI
                    proposal=table.proposal(analyze_samples=True)
                    if all(column.get('recognized') for column in proposal['columns']):
                        mapping=[column['suggested'] for column in proposal['columns']]
                    else:
                        return dict(proposal, sheet_context=name) if multiple else proposal
                if data.get('invert_sign'):
                    raise ValueError('Confira os sinais nas colunas identificadas antes de aplicar inversão.')
                mapping=table.resolve_card_mapping(mapping)
                try:
                    prepared=table.prepare(mapping,date_order=options.get('date_order'),confirm_date_order=True)
                except DateOrderChoice as choice:
                    return dict(date_order_required=True,example=choice.example,sheet_context=name if multiple else None)
                except ValueError as exc:
                    if multiple:
                        raise ValueError(f'Aba {name}. {exc}') from exc
                    raise
                if table.purpose=='card':
                    table.invoice_date_reference(prepared[1],data.get('default_invoice_month'))
                    from prepaid_import import review as review_prepaid
                    pending=review_prepaid(table,mapping,prepared[1],options.get('prepaid_choices'))
                    if pending:
                        return dict(pending,sheet_context=name) if multiple else pending
                from import_ai import ImportAI
                review=table.review_fragments(prepared[1],mapping,options.get('fragment_choices'),
                    db=db if ImportAI.enabled(db,context.user_id) else None,actor=context.user_id,
                    destination=data.get('default_card_id') or data.get('default_account_id'))
                if review:
                    return dict(review, sheet_context=name) if multiple else review
                for _,record in prepared[1]:
                    record['_ai_mapped_table']=True
                if table.source_table:
                    sheet=name.split(':')[-1]
                    for line,record in prepared[1]:
                        record.update(_source_sheet=f'{sheet} · {table.source_table}',_source_line=line)
                if multiple:
                    digest.update(hashlib.sha256(prepared[0]).digest())
                    for line,record in prepared[1]:
                        record.setdefault('_source_sheet',name)
                        record['_source_line']=line
                        combined.append((index*10001+line,record))
                    if len(combined)>ImportFiles.MAX_ROWS:
                        raise ValueError('Selecione até 2.000 lançamentos por prévia.')
                    if options.get('remember_columns') and 'column_mapping' in options:
                        ImportColumns.save(db,context.user_id,table.signature,mapping)
                        table.remember_layout(db,context.user_id,mapping)
            if multiple:
                prepared=(digest.digest(),combined)
            result=self.render_preview(db,context.user_id,token,data,prepared)
            if not multiple:
                if data.get('remember_columns') and 'column_mapping' in data:
                    ImportColumns.save(db,context.user_id,table.signature,mapping)
                    table.remember_layout(db,context.user_id,mapping)
                result['column_mapping_info']=dict(table.proposal(),selected=mapping)
            return result

    @staticmethod
    def render_preview(db,actor,token,data,prepared):
        from import_ai import ImportAI

        ImportPreviewStore.install(db)
        importer=WorkspaceImports(db,actor,token,writable=True)
        result=importer.preview(data,token,prepared=prepared)
        result['ai_enabled']=ImportAI.enabled(db,actor)
        if result['ai_enabled']:
            ai_model=ImportAI.model(db,actor)
            categories={c['id']:c for c in importer.catalog()['categories'] if c.get('active',True)}
            for row in result['rows']:
                if row.get('classification') or row.get('rule_suggestion') or row.get('errors') or row.get('kind') not in ('income','expense'):
                    continue
                allowed={i for i,c in categories.items() if supports(c,row['kind'])}
                suggestion=ImportAI.predict(ai_model,row.get('description',''),allowed)
                if suggestion:
                    category=categories[suggestion['category_id']]
                    parent=categories.get(category.get('parent_id'))
                    row['ai_suggestion']=dict(suggestion,category=parent['name'] if parent else category['name'],subcategory=category['name'] if parent else '')
        return result

    def rules(self, token, workspace, data):
        from dataclasses import asdict
        from import_rules import ImportRules
        with self.finance.bound(token, workspace) as (db, context):
            return {'rules':[asdict(rule) for rule in ImportRules.read(db,context.user_id,include_inactive=True).rules]}

    def rule_edit(self, token, workspace, data):
        from import_rules import ImportRules, ImportRule, card_rule_scope
        with self.finance.bound(token, workspace, write=True) as (db, context):
            importer = WorkspaceImports(db,context.user_id,token,writable=True)
            definition = data['rule']
            current = next((rule for rule in ImportRules.read(db,context.user_id).rules if rule.id==data['rule_id']),None)
            if not current or current.revision != data['expected_revision']:
                raise ValueError('A regra mudou ou está desativada. Atualize a lista.')
            if not isinstance(definition,dict):
                raise ValueError('Informe os campos da regra.')
            decision = definition.get('card_decision')
            if decision is not None and not isinstance(decision,str) or card_rule_scope(decision)!=card_rule_scope(current.card_decision):
                raise ValueError('O tratamento deve continuar no tipo original de linha da fatura.')
            proposed = ImportRule(current.id,definition.get('phrase',''),definition.get('description',''),
                definition.get('contact_id'),definition.get('category_id'),definition.get('action','fill'),
                definition.get('kind') or None,definition.get('destination_id') or None,
                definition.get('payment_method_id') or None)
            if not current.card_decision and proposed.action!='ignore':
                catalog=importer.catalog()
                category=next((item for item in catalog['categories'] if item['id']==proposed.category_id),{})
                ImportRules.resolve(proposed,catalog,{'kind':proposed.kind or category.get('kind','expense')})
            identity = ImportRules.create(db,context.user_id,definition,definition.get('phrase',''),
                rule_id=current.id,expected_revision=current.revision)
            return {'id':identity}

    def rule_create(self, token, workspace, data):
        """11/12/2026: cria uma regra direto em Regras de preenchimento, sem depender de uma linha importada."""
        from import_rules import ImportRules, ImportRule
        with self.finance.bound(token, workspace, write=True) as (db, context):
            importer = WorkspaceImports(db,context.user_id,token,writable=True)
            definition = data.get('rule')
            if not isinstance(definition,dict):
                raise ValueError('Informe os campos da regra.')
            definition = {k:v for k,v in definition.items() if k!='card_decision'}
            proposed = ImportRule(0,definition.get('phrase',''),definition.get('description',''),
                definition.get('contact_id'),definition.get('category_id'),definition.get('action','fill'),
                definition.get('kind') or None,definition.get('destination_id') or None,
                definition.get('payment_method_id') or None)
            if proposed.action!='ignore':
                catalog=importer.catalog()
                category=next((item for item in catalog['categories'] if item['id']==proposed.category_id),{})
                ImportRules.resolve(proposed,catalog,{'kind':proposed.kind or category.get('kind','expense')})
            identity = ImportRules.create(db,context.user_id,definition,definition.get('phrase',''))
            return {'id':identity}
    def rule_deactivate(self, token, workspace, data):
        from import_rules import ImportRules
        with self.finance.bound(token, workspace, write=True) as (db, context):
            ImportRules.deactivate(db,context.user_id,data['rule_id'],data['expected_revision'])
            return {'id':data['rule_id'],'active':False}

    def rule_automatic(self, token, workspace, data):
        from import_rules import ImportRules
        with self.finance.bound(token, workspace, write=True) as (db, context):
            ImportRules.set_automatic(db,context.user_id,data['rule_id'],data['expected_revision'],data['enabled'])
            return {'id':data['rule_id'],'automatic':data['enabled']}

    def note_attachment(self, token, workspace, data):
        from investment_settlement import note_attachment_target, save_note_attachment
        from note_pdf_attachment import prepare_note_attachment

        self.finance.require_write_access(token, workspace)
        note_id = data['note_id']
        with self.finance.connection(token, workspace) as db:
            note, _ = note_attachment_target(db, note_id)
        name = f"nota-{note['number']}-{note['trading_day']}.pdf"
        prepared = prepare_note_attachment(note, data['content'], name,
                                           password=data.get('pdf_password'), verify_broker=True)
        with self.finance.bound(token, workspace, write=True) as (db, context):
            BoundAccounts(db, context.user_id, 'investment-note-attachment', writable=True)
            return save_note_attachment(db, note_id, note, prepared)

    def note_settlement_preview(self, token, workspace, data):
        from investment_settlement import settlement_plan
        with self.finance.connection(token, workspace) as db:
            db.execute('BEGIN')
            return settlement_plan(db, data['note_id'], data.get('account_id'), data.get('after_movement'))

    def note_settlement(self, token, workspace, data):
        from investment_settlement import settle
        from beta_writes import BetaWrites
        payload = dict(data)
        confirmation = payload.pop('balance_confirmation', '')
        def check_balance(before, after):
            BetaWrites(self.finance)._confirm_balance(token, workspace, 'note-settlement',
                                                     payload, before, after, confirmation)
        with self.finance.bound(token, workspace, write=True) as (db, context):
            return settle(db, context, payload, check_balance)

    def note_correction_preview(self, token, workspace, data):
        from investment_note_actions import preview
        from daytrade_correcao_candidata import preview as daytrade_preview
        with self.finance.bound(token, workspace, write=False) as (db, context):
            db.execute('BEGIN')
            accounts = BoundAccounts(db, context.user_id, 'investment-note-correction')
            result=preview(db, accounts, data['note_id'], data['action'], include_linked=data.get('include_linked',False))
            result['daytrade_impact']=daytrade_preview(db,data['note_id'],result['revision'],token,workspace)
            return result

    def note_correction(self, token, workspace, data):
        from investment_note_actions import apply,preview,correction
        from daytrade_correcao_candidata import preview as daytrade_preview,apply as daytrade_apply
        from beta_writes import BetaWrites
        payload = dict(data)
        confirmation = payload.pop('balance_confirmation', '')
        daytrade_revision=payload.pop('daytrade_revision',None)
        confirm_ambiguity=payload.pop('confirm_daytrade_ambiguity',False)
        def check_balance(before, after):
            BetaWrites(self.finance)._confirm_balance(token, workspace, 'note-correction',
                                                      payload, before, after, confirmation)
        with self.finance.bound(token, workspace, write=True) as (db, context):
            accounts = BoundAccounts(db, context.user_id, 'investment-note-correction', writable=True)
            prior=correction(db,payload['note_id'])
            if prior:
                return apply(db,accounts,payload,check_balance)
            base=preview(db,accounts,payload['note_id'],payload['action'],include_linked=payload.get('include_linked',False))
            if base['revision']!=payload['revision']:
                raise ValueError('A nota ou seus lançamentos mudaram. Confira novamente.')
            impact=daytrade_preview(db,payload['note_id'],base['revision'],token,workspace)
            if impact['changes']:
                return daytrade_apply(db,payload['note_id'],base['revision'],daytrade_revision,token,workspace,context.user_id,
                    lambda:apply(db,accounts,payload,check_balance),confirmed_ambiguity=confirm_ambiguity)
            return apply(db, accounts, payload, check_balance)

    def note_ai_questions(self, token, workspace, data):
        from investment_notes import eligible_account
        from ia_perguntas_jobs import request
        self.finance.require_write_access(token,workspace)
        with self.finance.bound(token,workspace) as (db,_):eligible_account(db,data['account_id'])
        return request(data['content'],data.get('pdf_password'),data['account_id'],data['note_index'],token,workspace)

    def note_ai_answers(self, token, workspace, data):
        from investment_notes import eligible_account,extract_note_document,group_xp_note_pages
        from ia_servico_candidata import answer
        self.finance.require_write_access(token,workspace)
        with self.finance.bound(token,workspace) as (db,_):eligible_account(db,data['account_id'])
        context=workspace+':'+str(data['account_id'])+':'+str(data['note_index'])
        result=answer(data['content'],data.get('pdf_password'),token,context,data['proposal'],data['answers'])
        _,pages=extract_note_document(data['content'],password=data.get('pdf_password'))
        groups=group_xp_note_pages(pages)
        if data['note_index']>len(groups):raise ValueError('Nota não encontrada no PDF.')
        day=groups[data['note_index']-1][0][1]
        tickers=[entry for entry in result['accepted'] if entry['role']=='ticker']
        if tickers:
            from note_market import daily
            from zipfile import BadZipFile
            try:records=daily(day)
            except (OSError,ValueError,EOFError,BadZipFile):records={}
            for entry in tickers:
                item=records.get(entry['value'])
                entry['b3_confirmed']=bool(item and len(item)>=4 and item[3]=='COTAHIST')
        return result

    def note_daytrade_preview(self, token, workspace, data):
        import sys
        from note_market import daily
        from daytrade_servico_previa_candidata import preview
        import notas_btg_integracao as adapter  # C02: leitor SINACOR importado direto
        return preview(self.finance,token,workspace,data['account_id'],data['documents'],daily,btg_adapter=adapter)

    def note_daytrade_commit(self, token, workspace, data):
        import sys
        from note_market import daily
        from daytrade_servico_confirmacao_candidata import commit
        import notas_btg_integracao as adapter  # C02: leitor SINACOR importado direto
        return commit(self.finance,token,workspace,data['account_id'],data['documents'],daily,
                      data['signature'],data['confirmed'],
                      confirmed_ambiguity=data.get('confirmed_ambiguity',False),
                      balance_confirmations=data.get('balance_confirmations'),btg_adapter=adapter)

    def positions_preview(self, token, workspace, data):
        """1.0088 r31: lê a planilha de posições iniciais e confere com o cadastro, sem gravar."""
        from position_import import preview
        try:
            day = date.fromisoformat(data['day']).isoformat()
        except ValueError:
            raise ValueError('Informe a data da posição.') from None
        if day != data['day'] or data['account_id'] < 1:
            raise ValueError('Informe a conta e a data da posição.')
        self.finance.require_write_access(token, workspace)
        with self.finance.connection(token, workspace) as db:
            if not db.execute("SELECT 1 FROM accounts WHERE id=? AND active=1 AND account_type IN ('checking','investment','brokerage')",
                              (data['account_id'],)).fetchone():
                raise ValueError('Selecione uma conta de investimento ativa.')
            return preview(db, data['filename'], data['content'], data['account_id'], day)

    def note_preview(self, token, workspace, data):
        """C02: confere duplicidade depois das escolhas (antes notas_duplicada_revisao) e mostra a conta da nota
        já cadastrada ou a confirmação de outra conta (antes notas_duplicada_confirmada)."""
        from investment_notes import _previous_note_base
        result = self._note_preview_base(token, workspace, data)
        if 'ticker_search' in data:
            return result
        items = result.get('notes', []) if isinstance(result, dict) and 'notes' in result else [result]
        with self.finance.bound(token, workspace) as (db, context):
            for note in items:
                if isinstance(note, dict) and not note.get('error') and not note.get('previous_note'):
                    prior = _previous_note_base(db, note)
                    if prior and prior.get('match') == 'other_account':
                        note['previous_note'] = prior
        with self.finance.bound(token, workspace) as (db, context):
            for note in items:
                if not isinstance(note, dict):
                    continue
                prior = note.get('previous_note')
                if prior and prior.get('match') == 'other_account':
                    row = db.execute('SELECT a.name FROM investment_notes n JOIN accounts a ON a.id=n.account_id WHERE n.id=?',
                                     (prior['id'],)).fetchone()
                    prior['account_name'] = row[0] if row else None
                    if note.get('review', {}).get('choices', {}).get('confirm_other_account') is True:
                        note['other_account_confirmed'] = prior['account_name'] or 'outra conta'
                        note['previous_note'] = None
        return result

    def note_commit(self, token, workspace, data):
        """C02: importar em outra conta exige a escolha explícita e prepara a base (antes notas_duplicada_confirmada)."""
        choices = data.get('conference') or {}
        if isinstance(choices, dict) and choices.get('confirm_other_account') is True:
            from hmac import compare_digest
            import investment_notes as notes
            import note_conference as conference
            from notas_duplicada_upgrade import ensure
            self.finance.require_write_access(token, workspace)
            kwargs = dict(review_day_trades=data.get('review_day_trades', False), password=data.get('pdf_password'))
            if 'note_index' in data:
                result, = notes.prepare_note_list(data['content'], data['account_id'], token, workspace,
                                                  note_index=data['note_index'], ai_repair=data.get('ai_repair'), **kwargs)
            else:
                result = notes.prepare_note(data['content'], data['account_id'], token, workspace, **kwargs)
            conference.review(result, choices, token, workspace)
            if not compare_digest(data.get('signature', ''), result['signature']):
                raise ValueError('A conta ou o arquivo mudou. Confira a nota novamente.')
            ensure(self.finance, token, workspace, result)
        return self._note_commit_base(token, workspace, data)

    def _note_preview_base(self, token, workspace, data):
        from investment_notes import eligible_account, prepare_note, prepare_note_list, previous_note, note_history
        from investment_records import current_cash_account

        self.finance.require_write_access(token, workspace)
        account = data['account_id']
        with self.finance.connection(token, workspace) as db:
            eligible_account(db, account)
        list_notes = data.get('list_notes',False)
        reader = prepare_note_list if list_notes else prepare_note
        extra = {'note_index':data['note_index']} if list_notes and 'note_index' in data else {}
        search = data.get('ticker_search')
        if search is not None and (
                not list_notes or 'note_index' not in extra or data.get('ai_assist')
                or type(search) is not dict or search.keys() != {'security','query'}
                or not isinstance(search['security'],str) or not 1 <= len(search['security']) <= 240
                or not isinstance(search['query'],str) or not 2 <= len(search['query'].strip()) <= 80):
            raise ValueError('Selecione a operação da nota e informe o ticker ou o emissor.')
        if data.get('ai_assist') or 'ai_repair' in data:
            if not list_notes or 'note_index' not in extra or 'conference' not in data:
                raise ValueError('Selecione a nota e abra a conferência antes de usar IA.')
            extra.update(ai_assist=data.get('ai_assist',False),ai_repair=data.get('ai_repair'))
        prepared = reader(data['content'], account, token, workspace, review_day_trades=data.get('review_day_trades',False), password=data.get('pdf_password'), **extra)
        notes = prepared if list_notes else [prepared]
        self.finance.require_write_access(token, workspace)
        if search is not None:
            from note_market import daily, search_tickers
            from zipfile import BadZipFile

            note, = notes
            trade = next((row for row in note.get('trades',()) if row['security']==search['security']
                          and row['market'] in ('vista','fracionario') and not row.get('option_month')),None)
            if trade is None:
                raise ValueError('A operação à vista não está disponível nesta nota.')
            try:
                records = daily(note['trading_day'])
            except (OSError, ValueError, EOFError, BadZipFile):
                raise ValueError('O catálogo da B3 está indisponível para este pregão. Tente novamente.') from None
            return {'matches':search_tickers(trade,records,search['query']), 'trading_day':note['trading_day']}
        with self.finance.bound(token, workspace) as (db, context):
            eligible_account(db, account)
            cash_account = current_cash_account(db, account)
            for note in notes:
                if 'error' not in note:
                    previous = previous_note(db, note)
                    if 'conference' in data:
                        from note_conference import review
                        choices=dict(data['conference'])
                        if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_note_preferences'").fetchone():
                            pref=db.execute('SELECT method FROM investment_note_preferences WHERE actor=?',(context.user_id,)).fetchone()
                            if pref:
                                choices.setdefault('method',pref[0])
                                choices.setdefault('remember',True)
                        review(note,choices,token,workspace)
                    if previous and previous['match'] != 'other_account' and 'conference' in data:
                        saved_note = note_history(db, note_id=previous['id'])
                        note['saved_note'] = saved_note
                        if (previous['match'] == 'same_pdf' and 'review' in note
                                and not note['review']['pending']):
                            note['tracking_pending'] = any(
                                not trade.get('option_month') and trade.get('instrument', {}).get('ticker') and not old.get('asset_id')
                                for trade, old in zip(note['trades'], saved_note['trades']))
                    note.update(previous_note=previous, cash_account_id=cash_account['bank_id'] or account,
                                cash_account_name=cash_account['bank_name'] or cash_account['name'])
        return {'notes': notes} if list_notes else notes[0]

    def _note_commit_base(self, token, workspace, data):
        from hmac import compare_digest
        from investment_notes import confirm_note, eligible_account, prepare_note, prepare_note_list

        self.finance.require_write_access(token, workspace)
        account = data['account_id']
        review_day_trades = data.get('review_day_trades',False)
        if 'note_index' in data:
            result, = prepare_note_list(data['content'], account, token, workspace,
                                        review_day_trades=review_day_trades, note_index=data['note_index'],password=data.get('pdf_password'),
                                        ai_repair=data.get('ai_repair'))
        else:
            result = prepare_note(data['content'], account, token, workspace, review_day_trades=review_day_trades,password=data.get('pdf_password'))
        if 'conference' in data:
            from note_conference import review
            review(result,data['conference'],token,workspace)
        if not compare_digest(data['signature'], result['signature']):
            raise ValueError('A conta ou o arquivo mudou. Confira a nota novamente.')
        prepared_pdf = None
        if data.get('attach_note'):
            if 'cash_account_id' not in data or data.get('link_tracking') or not result['reported_net_cents']:
                raise ValueError('O anexo exige um lançamento de liquidação com valor.')
            from note_pdf_attachment import prepare_note_attachment
            prepared_pdf = prepare_note_attachment(result, data['content'], data.get('note_filename') or 'nota-corretagem.pdf',
                                                   password=data.get('pdf_password'))
        with self.finance.bound(token, workspace, write=True) as (db, context):
            eligible_account(db, account)
            BoundAccounts(db, context.user_id, 'investment-note-confirm', writable=True)
            if data.get('link_tracking'):
                if result.get('trade_edit_evidence'):
                    raise ValueError('O vínculo de uma nota existente exige as execuções já confirmadas.')
                if result.get('ai_repair'):
                    raise ValueError('O vínculo de uma nota existente exige a leitura normal do PDF.')
                from note_conference import link_existing
                return link_existing(db,result,account)
            if 'cash_account_id' in data and result.get('review', {}).get('post_irrf', False) is None:
                raise ValueError('Escolha se o IRRF deve ser lançado na conta.')
            saved = confirm_note(db, result, context.user_id)
            if 'cash_account_id' not in data:
                return saved
            from investment_settlement import settlement_plan, settle, queue_note_pdf
            from beta_writes import BetaWrites
            from investment_note_actions import correction
            if correction(db,saved['id']):
                return dict(saved, settlement_state='reversed')
            plan = settlement_plan(db, saved['id'], None)
            if plan['existing']:
                return dict(saved, settlement_state=plan['existing']['state'])
            if plan['account_id'] != data['cash_account_id']:
                raise ValueError('A conta de liquidação mudou. Confira a nota novamente.')
            if prepared_pdf and not saved['already_saved']:
                queue_note_pdf(db, saved['id'], prepared_pdf)
            if saved['already_saved'] or plan['matches']:
                return dict(saved, settlement_state='review', pdf_status='pending' if prepared_pdf and not saved['already_saved'] else None)
            intent = dict(note_id=saved['id'], account_id=plan['account_id'], choice='create', revision=plan['revision'])
            def check_balance(before, after):
                BetaWrites(self.finance)._confirm_balance(token, workspace, 'note-import-liquid',
                    {'document':result['document_sha256'], 'account':plan['account_id']},
                    before, after, data.get('balance_confirmation',''))
            settled = settle(db, context, intent, check_balance)
            state = 'zero' if not plan['net_cents'] else 'planned' if plan['future'] else 'realized'
            return dict(saved, settlement_state=state, pdf_status=settled.get('pdf_status'))

    def commit(self, token, workspace, data):
        if not isinstance(data, dict) or set(data) - self.COMMIT_FIELDS:
            raise ValueError("Dados de confirmação inválidos.")
        if "confirm_card_limit" in data and type(data["confirm_card_limit"]) is not bool:
            raise ValueError("Confirmação do limite do cartão inválida.")
        with self.finance.bound(token, workspace, write=True) as (db, context):
            ImportPreviewStore.install(db)
            importer = WorkspaceImports(db, context.user_id, token, writable=True)
            from import_ai import ImportAI
            training_preview=None
            try:
                training_preview=importer.load_preview(data['preview_id'],token)
            except ValueError:
                # The commit handler still validates/replays an existing receipt.
                pass
            from budget_notices import BudgetNotices
            before_goals=BudgetNotices.import_before(importer.accounts,training_preview,data.get('lines'))
            result = importer.commit(data, token)
            from account_dates import today_in_sao_paulo
            from investment_income_forecasts import reconcile
            reconcile(db,importer.accounts,today_in_sao_paulo())
            notices=[notice for before in before_goals for notice in BudgetNotices.collect(db,importer.accounts,context.user_id,before)]
            if notices:result=dict(result,goal_notices=notices)
            importer.remember_receipt(db, result['batch_id'], context.user_id)
            if training_preview and ImportAI.enabled(db,context.user_id):
                selected=set(data['lines'])
                for row in training_preview['rows']:
                    operation=row.get('operation',{})
                    if row['line'] in selected and not row.get('errors') and operation.get('kind') in ('income','expense') and operation.get('category_id'):
                        ImportAI.confirm(db,context.user_id,str(result['batch_id'])+':'+str(row['line']),
                                         str(row.get('raw',{}).get('descricao') or operation.get('description','')),
                                         operation['category_id'])
            return result

    def candidates(self, token, workspace, data):
        with self.finance.bound(token, workspace) as (db, context):
            importer = WorkspaceImports(db, context.user_id, token, writable=False)
            return importer.candidates(data, token)

    @staticmethod
    def payment_evidence(importer, token, data):
        preview = importer.load_preview(data['preview_id'], token)
        item = next((row for row in preview['rows'] if row['line']==data['line']),None)
        if not item or 'payment' not in item:
            raise ValueError('Selecione um pagamento Bradesco identificado na prévia.')
        return item['payment']

    def payment_preview(self, token, workspace, data):
        from card_payment_imports import CardPaymentImports
        with self.finance.bound(token,workspace) as (db,context):
            importer = WorkspaceImports(db,context.user_id,token,writable=False)
            evidence = self.payment_evidence(importer,token,data)
            return CardPaymentImports(importer.accounts).review(db,evidence,data.get('source_id'))

    def payment(self, token, workspace, data):
        from card_payment_imports import CardPaymentImports
        with self.finance.bound(token,workspace,write=True) as (db,context):
            importer = WorkspaceImports(db,context.user_id,token,writable=True)
            evidence = self.payment_evidence(importer,token,data)
            return CardPaymentImports(importer.accounts).confirm(db,evidence,data)

    def result(self, token, workspace, preview_id):
        with self.finance.bound(token, workspace) as (db, context):
            importer = WorkspaceImports(db, context.user_id, token, writable=False)
            return importer.recover_receipt(db, preview_id, token, context.user_id)
