"""Persistência P19C2 candidata; servidor real ainda não reiniciado/ativado."""
import hashlib
import json
import database_backend as sqlite3
from dataclasses import asdict
from datetime import date

from account_dates import initial_date_error_for
from audit_trail import AuditTrail
from entry_lifecycle import EntryLifecycle
from recurrence_schedule import RecurrenceSchedule, ScheduleRule, positive
from recurrences import Recurrences
from occurrence_dates import OccurrenceDates


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'))


class ProgrammingAudit(AuditTrail):
    TABLES = {table: ('recurrence_id', 'revision', 'rules', 'frozen_dates') for table in
              ('recurrence_programming', 'transfer_recurrence_programming')}


class RecurrenceProgramming:
    def __init__(self, accounts):
        self.accounts = accounts

    def settings(self, plan, transfer=False):
        prefix='transfer_recurrence' if transfer else 'recurrence'
        with self.accounts.connect() as db:
            stored=db.execute('SELECT rules FROM '+prefix+'_programming WHERE recurrence_id=?',(plan['id'],)).fetchone()
        return tuple(ScheduleRule(**r) for r in json.loads(stored[0])) if stored else (ScheduleRule(1,plan['start'],plan['frequency'],plan['interval']),)

    def rule_due(self, db, plan, number, transfer=False):
        prefix = 'transfer_recurrence' if transfer else 'recurrence'
        cursor = db.cursor()
        cursor.row_factory = sqlite3.Row
        stored = cursor.execute('SELECT * FROM '+prefix+'_programming WHERE recurrence_id=?',(plan['id'],)).fetchone()
        if not stored:
            return Recurrences.occurrence(date.fromisoformat(plan['start']),plan['frequency'],plan['interval'],number).isoformat()
        original = json.loads(stored['frozen_originals']).get(str(number)) if 'frozen_originals' in stored.keys() else None
        if original is not None:
            return original
        schedule = RecurrenceSchedule(tuple(ScheduleRule(**r) for r in json.loads(stored['rules'])),plan['count'])
        return schedule.scheduled_due(number)

    def current_due(self, db, plan, number, transfer=False):
        prefix = 'transfer_recurrence' if transfer else 'recurrence'
        if db.execute('SELECT 1 FROM '+prefix+'_programming WHERE recurrence_id=?',(plan['id'],)).fetchone():
            return self.snapshot(db,'transfer' if transfer else plan['kind'],plan['id'])['calendar'].due(number)
        row = db.execute('SELECT due FROM '+prefix+'_dates WHERE recurrence_id=? AND number=?',(plan['id'],number)).fetchone()
        return row[0] if row else self.rule_due(db,plan,number,transfer)

    def occurrences(self, plan, first, last, overrides, transfer=False):
        prefix = 'transfer_recurrence' if transfer else 'recurrence'
        with self.accounts.connect() as db:
            stored = db.execute('SELECT 1 FROM '+prefix+'_programming WHERE recurrence_id=?',(plan['id'],)).fetchone()
            if not stored:
                return list(OccurrenceDates.occurrences(plan,first,last,overrides,Recurrences.occurrence))
            spec = self.snapshot(db,'transfer' if transfer else plan['kind'],plan['id'])
        return [(r['number'],date.fromisoformat(r['due']),date.fromisoformat(r['scheduled_due']))
                for r in spec['calendar'].occurrences(first.isoformat(),last.isoformat())
                if r['number'] not in spec['undated']]

    @staticmethod
    def install(db):
        db.execute('CREATE TABLE IF NOT EXISTS recurrence_programming_schema(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL)')
        version = db.execute('SELECT version FROM recurrence_programming_schema WHERE id=1').fetchone()
        if version and version[0] != 1:
            raise ValueError('Versão de programação incompatível. Preserve o banco.')
        for table, parent in [('recurrence_programming', 'recurrences'),
                              ('transfer_recurrence_programming', 'transfer_recurrences')]:
            db.execute(f'''CREATE TABLE IF NOT EXISTS {table}(
                recurrence_id INTEGER PRIMARY KEY REFERENCES {parent}(id),
                revision INTEGER NOT NULL CHECK(revision>0),rules TEXT NOT NULL,
                frozen_dates TEXT NOT NULL)''')
        db.execute('CREATE TABLE IF NOT EXISTS recurrence_programming_commands(request_key TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,result TEXT NOT NULL)')
        db.execute('INSERT OR IGNORE INTO recurrence_programming_schema VALUES(1,1)')
        ProgrammingAudit.install(db)

    @staticmethod
    def identity(data):
        if not isinstance(data, dict):
            raise ValueError('Dados de programação inválidos.')
        kind = data.get('kind')
        if kind not in ('income', 'expense', 'transfer'):
            raise ValueError('Natureza de série inválida.')
        return kind, positive(data.get('recurrence_id'), 'Série'), positive(data.get('number'), 'Ocorrência')

    def snapshot(self, db, kind, rid):
        transfer = kind == 'transfer'
        parent = 'transfer_recurrences' if transfer else 'recurrences'
        prefix = 'transfer_recurrence' if transfer else 'recurrence'
        foreign = 'transfer_recurrence_id' if transfer else 'recurrence_id'
        actual = 'transfers' if transfer else 'movements'
        cursor = db.cursor()
        cursor.row_factory = sqlite3.Row
        def rows(sql, values=()):
            return [dict(r) for r in cursor.execute(sql, values)]
        version = db.execute('SELECT version FROM recurrence_programming_schema WHERE id=1').fetchone()
        if not version or version[0] != 1:
            raise ValueError('Versão de programação incompatível.')
        found = rows('SELECT * FROM ' + parent + ' WHERE id=?', (rid,))
        if not found:
            raise ValueError('Série não encontrada.')
        plan = found[0]
        revisions = rows('SELECT * FROM ' + prefix + '_revisions WHERE recurrence_id=? ORDER BY from_number', (rid,))
        saved = rows('SELECT * FROM ' + actual + ' WHERE ' + foreign + '=? ORDER BY occurrence_number', (rid,))
        dates = rows('SELECT * FROM ' + prefix + '_dates WHERE recurrence_id=? ORDER BY number', (rid,))
        canceled = rows('SELECT * FROM ' + prefix + '_cancellations WHERE recurrence_id=? ORDER BY number', (rid,))
        mapped = rows('SELECT e.*,o.number FROM lifecycle_occurrences o JOIN lifecycle_entries e ON e.id=o.entry_id WHERE o.' + foreign + '=? ORDER BY o.number', (rid,))
        stored = rows('SELECT * FROM ' + prefix + '_programming WHERE recurrence_id=?', (rid,))
        accounts = rows('SELECT id,name,initial_day,active FROM accounts ORDER BY id')
        signature = hashlib.sha256(encoded(dict(plan=plan,revisions=revisions,saved=saved,dates=dates,
            canceled=canceled,mapped=mapped,stored=stored,accounts=accounts)).encode()).hexdigest()
        rules = tuple(ScheduleRule(**r) for r in json.loads(stored[0]['rules'])) if stored else (
            ScheduleRule(1, plan['start'], plan['frequency'], plan['interval']),)
        frozen = json.loads(stored[0]['frozen_dates']) if stored else {}
        originals = json.loads(stored[0].get('frozen_originals','{}')) if stored else {}
        overrides = {int(k): v for k, v in frozen.items()}
        overrides.update({r['number']: r['due'] for r in dates})
        overrides.update({r['number']: r['expected_day'] for r in mapped if r['expected_day']})
        realized = {r['occurrence_number'] for r in saved}
        calendar = RecurrenceSchedule(rules, plan['count'], overrides=overrides, realized=realized,
            canceled={r['number'] for r in canceled if r['canceled']})
        return dict(plan=plan,revisions=revisions,calendar=calendar,signature=signature,
                    mapped=mapped,realized=realized,explicit_dates={r['number'] for r in dates},
                    canceled={r['number'] for r in canceled if r['canceled']},accounts={r['id']:r for r in accounts},
                    frozen_originals=originals,
                    undated={r['number'] for r in mapped if not r['expected_day'] and not r['realized_day']},
                    revision=stored[0]['revision'] if stored else 0, prefix=prefix, foreign=foreign)

    @staticmethod
    def dated_occurrences(spec, changed, number):
        # Datas são crescentes em cada trecho. Fronteiras financeiras, ajustes e
        # a ocorrência seguinte a cada exceção cobrem o menor vencimento por conta.
        boundaries = {number}
        boundaries.update(r.from_number for r in changed.rules if r.from_number >= number)
        boundaries.update(r['from_number'] for r in spec['revisions'] if r['from_number'] >= number)
        exceptions = set(spec['calendar'].overridden_numbers) | spec['realized'] | spec['undated']
        for n in exceptions:
            if n >= number:
                boundaries.update((n, n + 1))
        for n in sorted(boundaries):
            if changed.count is not None and n > changed.count:
                continue
            if n in spec['realized'] or n in spec['undated']:
                continue
            yield n, changed.due(n)

    @classmethod
    def dated_accounts(cls, spec, changed, number, transfer):
        for n, due in cls.dated_occurrences(spec, changed, number):
            details = Recurrences.effective(spec['plan'], n, spec['revisions'])
            individual = next((r for r in spec['mapped'] if r['number'] == n), None)
            if individual:
                ids = (individual['account_id'],individual['destination_id']) if transfer else (individual['account_id'],)
            else:
                ids = (details['source_id'],details['destination_id']) if transfer else (details['account_id'],)
            yield due, ids

    def future_revision_day(self, db, plan, number, identities, *, transfer=False):
        kind = 'transfer' if transfer else plan['kind']
        spec = self.snapshot(db, kind, plan['id'])
        calendar = spec['calendar']
        first = number + 1
        # A mapped canceled entry keeps its own date/accounts on restoration.
        preserved = {row['number'] for row in spec['mapped']
                     if row['deleted'] and calendar.is_canceled(row['number'])}
        earliest = min((due for position, due in self.dated_occurrences(spec, calendar, first)
                        if position not in preserved), default=None)
        if earliest:
            for identity in identities:
                initial = spec['accounts'][identity]['initial_day']
                if initial and earliest < initial:
                    raise initial_date_error_for(db, identity, earliest, initial, 'da próxima previsão')
        return earliest or calendar.scheduled_due(first)

    def earliest(self, db, aid):
        earliest = None
        for prefix, parent in [('recurrence','recurrences'),('transfer_recurrence','transfer_recurrences')]:
            transfer = prefix == 'transfer_recurrence'
            rows = db.execute('SELECT p.recurrence_id'+('' if transfer else ',r.kind')+' FROM '+prefix+'_programming p JOIN '+parent+' r ON r.id=p.recurrence_id').fetchall()
            for row in rows:
                spec = self.snapshot(db,'transfer' if transfer else row[1],row[0])
                for due, ids in self.dated_accounts(spec,spec['calendar'],1,transfer):
                    if aid in ids and (earliest is None or due < earliest):
                        earliest = due
        return earliest

    def reprogram_edited_day(self, db, kind, rid, number, due, *, changing_fields=False):
        spec = self.snapshot(db, kind, rid)
        calendar = spec['calendar']
        current_rule = next(rule for rule in reversed(calendar.rules) if rule.from_number <= number)
        reprogrammed = calendar.reprogram(number, due, current_rule.frequency, current_rule.interval)
        # An amount-only edit creates a row with its regular date, not a date exception.
        editable = [row for row in spec['mapped'] if row['number'] > number and not row['deleted']
                    and row['number'] not in spec['realized'] and row['expected_day']
                    and row['number'] not in spec['explicit_dates']
                    and row['expected_day'] == calendar.scheduled_due(row['number'])]
        shifts = {row['number']: reprogrammed.scheduled_due(row['number']) for row in editable}
        overrides = {n: shifts.get(n, reprogrammed.due(n)) for n in reprogrammed.overridden_numbers}
        changed = RecurrenceSchedule(reprogrammed.rules, reprogrammed.count, overrides=overrides,
                                     realized=spec['realized'], canceled=spec['canceled'])
        if not changing_fields:
            for new_due, ids in self.dated_accounts(spec, changed, number, kind == 'transfer'):
                for aid in ids:
                    account = spec['accounts'].get(aid)
                    if not account or not account['active']:
                        raise ValueError('Reative as contas da série antes de reprogramar.')
                    if account['initial_day'] and new_due < account['initial_day']:
                        raise initial_date_error_for(db, aid, new_due, account['initial_day'], 'do vencimento reprogramado')
        self._store_rules(db, spec, rid, changed)
        db.execute('DELETE FROM ' + spec['prefix'] + '_dates WHERE recurrence_id=? AND number=?', (rid,number))
        db.executemany('UPDATE lifecycle_entries SET expected_day=?,revision=revision+1 WHERE id=? AND expected_day IS NOT ?',
                       [(shifts[row['number']],row['id'],shifts[row['number']]) for row in editable])

    @staticmethod
    def _store_rules(db, spec, rid, changed):
        frozen = {str(n): spec['calendar'].due(n) for n in spec['realized']}
        originals = {str(n): spec['frozen_originals'].get(str(n),spec['calendar'].scheduled_due(n))
                     for n in spec['realized']}
        revision = spec['revision'] + 1
        table = spec['prefix'] + '_programming'
        if 'frozen_originals' not in {row[1] for row in db.execute(f'PRAGMA table_info({table})')}:
            db.execute(f"ALTER TABLE {table} ADD COLUMN frozen_originals TEXT NOT NULL DEFAULT '{{}}'")
        db.execute(f'''INSERT INTO {table}(recurrence_id,revision,rules,frozen_dates,frozen_originals)
            VALUES(?,?,?,?,?) ON CONFLICT(recurrence_id) DO UPDATE SET revision=excluded.revision,
            rules=excluded.rules,frozen_dates=excluded.frozen_dates,frozen_originals=excluded.frozen_originals''',
                   (rid,revision,encoded([asdict(r) for r in changed.rules]),encoded(frozen),encoded(originals)))
        return revision

    def _candidate(self, db, data):
        kind, rid, number = self.identity(data)
        spec = self.snapshot(db, kind, rid)
        if not spec['plan']['active']:
            raise ValueError('Série encerrada.')
        if spec['plan']['count'] == 1:
            raise ValueError('Agendamento avulso não possui próximas ocorrências.')
        if number in spec['undated']:
            raise ValueError('Defina a data desta ocorrência antes de reprogramar a série.')
        changed = spec['calendar'].reprogram(number, data.get('due'), data.get('frequency'), data.get('interval'))
        for due, ids in self.dated_accounts(spec,changed,number,kind=='transfer'):
            for aid in ids:
                account = spec['accounts'].get(aid)
                if not account or not account['active']:
                    raise ValueError('Reative as contas da série antes de reprogramar.')
                if not account['initial_day'] or due < account['initial_day']:
                    raise initial_date_error_for(db, aid, due, account['initial_day'], 'do vencimento reprogramado')
        stop = min(number + 11, changed.count) if changed.count is not None else number + 11
        sample = []
        for n in range(number, stop + 1):
            if n in spec['undated']:
                before = after = None
            else:
                before, after = spec['calendar'].due(n), changed.due(n)
            sample.append(dict(number=n,before=before,after=after,realized=n in spec['realized'],
                               canceled=changed.is_canceled(n),undated=n in spec['undated']))
        preview = dict(recurrence_id=rid,kind=kind,number=number,signature=spec['signature'],
                       revision=spec['revision'],rows=sample,sample_only=True,
                       next_boundary=next((r.from_number for r in changed.rules if r.from_number>number), None))
        return spec, changed, preview

    def preview(self, data):
        with self.accounts.write_lock, self.accounts.recurrences.atomic(), self.accounts.connect() as db:
            return self._candidate(db, data)[2]

    def save(self, data):
        self.identity(data)
        key = EntryLifecycle.command_key(data.get('request_key'))
        if data.get('confirm_scope') is not True:
            raise ValueError('Confirme explicitamente esta e as próximas ocorrências.')
        digest = hashlib.sha256(encoded(data).encode()).hexdigest()
        with self.accounts.write_lock, self.accounts.recurrences.atomic(), self.accounts.connect() as db:
            replay = db.execute('SELECT payload_hash,result FROM recurrence_programming_commands WHERE request_key=?', (key,)).fetchone()
            if replay:
                if replay[0] != digest:
                    raise ValueError('Identificador já usado para outra programação.')
                return json.loads(replay[1])
            spec, changed, result = self._candidate(db, data)
            if data.get('signature') != spec['signature']:
                raise ValueError('A série mudou em outra aba. Reabra a prévia.')
            if self.accounts.backups.create('antes-reprogramacao') is None:
                raise ValueError('Não foi possível preservar o banco antes de reprogramar.')
            rid, number = result['recurrence_id'], result['number']
            with self.accounts.audit.context(getattr(self.accounts._context, 'audit_actor', 'system'), 'recurrence-programming'):
                revision = self._store_rules(db, spec, rid, changed)
                db.execute('DELETE FROM ' + spec['prefix'] + '_dates WHERE recurrence_id=? AND number=?', (rid,number))
                db.execute('UPDATE lifecycle_entries SET expected_day=?,revision=revision+1 WHERE id=(SELECT entry_id FROM lifecycle_occurrences WHERE ' + spec['foreign'] + '=? AND number=?) AND realized_day IS NULL AND expected_day IS NOT ?',
                    (data['due'],rid,number,data['due']))
            result = dict(result,revision=revision,saved=True)
            db.execute('INSERT INTO recurrence_programming_commands VALUES(?,?,?)', (key,digest,encoded(result)))
            return result
