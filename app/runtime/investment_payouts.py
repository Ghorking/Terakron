"""Record an asset payout and its single linked or newly created credit."""

from hashlib import sha256
import json

from account_dates import today_in_sao_paulo
from audit_trail import AuditTrail
from finance_validation import FinanceValidationError
from fund_registration import application_day, invested_cents
from investment_disposals import credit_matches, number, occupied_credit, settle_credit
from investment_settlement import table_exists


KINDS = {'dividend':'Dividendo','jcp':'Juros sobre capital próprio','yield':'Rendimento',
         'coupon':'Cupom de juros','amortization':'Amortização de cotas','btc':'Aluguel de ações (BTC)',
         'restitution':'Restituição de capital','btc_debit':'Aluguel de ações (BTC) · débito'}
INCOME_KINDS = ('dividend','jcp','yield','coupon','btc')
CHECK_KINDS = "CHECK(payout_type IN ('dividend','jcp','yield','amortization','coupon','btc','restitution','btc_debit'))"
DEBIT_KINDS = ('btc_debit',)
# r69: versões anteriores da restrição, ampliadas sem perder registros.
OLD_CHECKS = ("CHECK(payout_type IN ('dividend','jcp','yield','amortization','coupon','btc','restitution'))",
              "CHECK(payout_type IN ('dividend','jcp','yield','amortization','coupon','btc'))",
              "CHECK(payout_type IN ('dividend','jcp','yield','amortization','coupon'))",
              "CHECK(payout_type IN ('dividend','jcp','yield','amortization'))",
              "CHECK(payout_type IN ('dividend','jcp','yield'))")


def ensure_kinds(db):
    """Amplia a restrição de tipos da tabela existente preservando registros, índice e auditoria."""
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='investment_payouts'").fetchone()
    if not row or CHECK_KINDS in row[0]:
        return
    sql = row[0]
    for old in OLD_CHECKS:
        sql = sql.replace(old, CHECK_KINDS)
    if CHECK_KINDS not in sql:
        raise FinanceValidationError('Não foi possível preparar o registro de amortização. Nada foi alterado.')
    audited = AuditTrail.installed(db, 'investment_payouts')
    db.execute('ALTER TABLE investment_payouts RENAME TO investment_payouts_before_amortization')
    db.execute(sql)
    db.execute('INSERT INTO investment_payouts SELECT * FROM investment_payouts_before_amortization')
    db.execute('DROP TABLE investment_payouts_before_amortization')
    db.execute('CREATE INDEX IF NOT EXISTS investment_payout_by_payment ON investment_payouts(settlement_day,cash_account)')
    if audited:
        AuditTrail.install(db, tables=('investment_payouts',))


def validate_asset_kind(kind, asset_kind):
    from investment_records import PRIVATE_TITLES
    if kind=='coupon' and asset_kind not in ('CDB','Tesouro Direto','Outros ativos',*PRIVATE_TITLES):
        raise FinanceValidationError('Escolha um título de renda fixa para o cupom de juros.', field='asset')
    if kind in ('btc','btc_debit') and asset_kind in ('CDB','Tesouro Direto','Fundo',*PRIVATE_TITLES):
        raise FinanceValidationError('O aluguel de ações (BTC) vale para ações, FIIs, ETFs e BDRs.', field='asset')


def terms(kind, receipt):
    if not isinstance(kind,str) or kind not in KINDS:
        raise FinanceValidationError('Escolha o tipo de provento.',field='payout_type')
    if not isinstance(receipt,str) or len(receipt.strip())>80 or any(not char.isprintable() for char in receipt.strip()):
        raise FinanceValidationError('Informe uma referência de até 80 caracteres.',field='receipt')
    return receipt.strip()


def duplicate(db, asset, account, kind, payment_day, cents, receipt, *, excluding=0):
    return table_exists(db,'investment_payouts') and db.execute('''
        SELECT 1 FROM investment_payouts
        WHERE asset=? AND cash_account=? AND payout_type=? AND settlement_day=? AND cents=? AND receipt=? COLLATE NOCASE
          AND entry_id<>?''',(asset,account,kind,payment_day,cents,receipt,excluding)).fetchone()


def plan(db, data):
    kind=data['payout_type']
    receipt=terms(kind,data['receipt'])
    asset=number(data['asset'],'o ativo','asset')
    account=number(data['cash_account'],'a conta do crédito','cash_account')
    if not table_exists(db,'investment_assets'):
        raise FinanceValidationError('Cadastre o ativo antes de registrar o provento.',field='asset')
    asset_row=db.execute('SELECT name,kind FROM investment_assets WHERE id=?',(asset,)).fetchone()
    if not asset_row:
        raise FinanceValidationError('Escolha um ativo cadastrado.',field='asset')
    validate_asset_kind(kind,asset_row[1])
    cash_kind='expense' if kind in DEBIT_KINDS else 'income'
    cash=db.execute('''SELECT name FROM accounts WHERE id=? AND active=1
                        AND account_type IN ('checking','brokerage','investment')''',(account,)).fetchone()
    if not cash:
        raise FinanceValidationError('Escolha uma conta ativa para o crédito.',field='cash_account')
    today=today_in_sao_paulo()
    payment=application_day(data['settlement_day'],'settlement_day')
    event=application_day(data['day']) if data['day'] else min(payment,today)
    if event>today or payment<event:
        raise FinanceValidationError('Informe um evento até hoje e uma data de pagamento igual ou posterior à do evento.')
    try:
        cents=invested_cents(data['proceeds'])
    except FinanceValidationError:
        raise FinanceValidationError('Informe o valor líquido do provento.',field='proceeds') from None
    date=payment.isoformat()
    if duplicate(db,asset,account,kind,date,cents,receipt):
        raise FinanceValidationError('Este provento já consta no Histórico.')
    future=payment>today
    matches=credit_matches(db,account,date,cents,future,legacy_asset=asset,kind=cash_kind)
    if not matches and occupied_credit(db,account,date,cents,kind=cash_kind):
        raise FinanceValidationError('O crédito correspondente já está vinculado. Confira o Extrato e o ativo informado.')
    result=dict(asset=asset,asset_name=asset_row[0],cash_account=account,cash_name=cash[0],day=event.isoformat(),
                settlement_day=date,cents=cents,future=future,matches=matches,payout_type=kind,receipt=receipt)
    if cash_kind=='expense':
        result['cash_kind']='expense'
    # 1.0089 r2: outro provento do mesmo ativo, conta e pagamento (ex.: Rendimento e Dividendo do mesmo FII) é
    # provável duplicidade. Avisa antes de gravar, sem bloquear.
    same=db.execute('''SELECT payout_type,cents FROM investment_payouts WHERE asset=? AND cash_account=? AND settlement_day=?
                       ORDER BY entry_id''',(asset,account,date)).fetchall() if table_exists(db,'investment_payouts') else []
    if same:
        shown='/'.join(reversed(date.split('-')))
        listed='; '.join(f"{KINDS.get(k,k)} R$ {c//100:,}".replace(',','.')+f",{c%100:02d}" for k,c in same)
        result['warnings']=[f'Já há provento deste ativo nesta conta com pagamento em {shown} ({listed}). '
                            'Se for o mesmo pagamento, corrija o existente em vez de lançar outro.']
    result['revision']=sha256(json.dumps(result,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return result


def commit(db, data, accounts):
    preview=plan(db,data)
    label=KINDS[preview['payout_type']]
    entry_id,state,choice=settle_credit(data,preview,accounts,label,'invest-payout-')
    store_payout(db,entry_id,preview)
    complete_credit(db,entry_id,preview)
    if choice=='link' and table_exists(db,'investment_payout_links'):
        db.execute('''DELETE FROM investment_payout_links WHERE asset=? AND
            movement=(SELECT movement_id FROM lifecycle_entries WHERE id=?)''',(preview['asset'],entry_id))
    return dict(entry_id=entry_id,cash_state=state,cash_choice=choice)


# r65/r68: o crédito do provento sai completo. Categoria Investimento → subcategoria pelo tipo (Dividendos, JCP,
# Rendimentos...), contato = emissor do ativo (quem paga) e meio Crédito em conta. Só preenche o que estiver vazio.
CATEGORY_NAMES = {'dividend': ('Dividendos', 'Dividendo'), 'jcp': ('JCP', 'Juros sobre capital próprio', 'JSCP'),
                  'yield': ('Rendimentos', 'Rendimento'), 'coupon': ('Cupom de juros', 'Cupons', 'Juros'),
                  'amortization': ('Amortização', 'Amortizações'),
                  'btc': ('Aluguel BTC', 'Aluguel de ações', 'BTC'),
                  'restitution': ('Restituição de capital', 'Restituição'),
                  'btc_debit': ('Aluguel BTC', 'Aluguel de ações', 'BTC'),
                  # r72: liquidação das notas de corretagem no Extrato.
                  'note_buy': ('Aplicação', 'Aplicações', 'Compra'),
                  'note_sell': ('Venda/Resgate', 'Venda', 'Resgate'),
                  'note_irrf': ('IRRF', 'Imposto de renda', 'Impostos')}
PARENT_NAMES = ('Investimento', 'Investimentos')
PAYMENT_METHOD = 'Crédito em conta'


def payout_category(db, kind):
    if not table_exists(db, 'categories'):
        return None
    if kind in DEBIT_KINDS:
        return _category(db, kind, 'expense')
    return _category(db, kind, 'income')


def _category(db, kind, ck):
    columns = {row[1] for row in db.execute('PRAGMA table_info(categories)')}
    live = ' AND archived=0' if 'archived' in columns else ''
    if 'parent_id' not in columns:
        for name in CATEGORY_NAMES[kind]:
            row = db.execute(f"SELECT id FROM categories WHERE name=? COLLATE NOCASE AND kind=?{live} ORDER BY id LIMIT 1", (name, ck)).fetchone()
            if row:
                return row[0]
        return None
    # r72 (regra do Wilson): reaproveitar o que já existe. Acha a categoria por nome parecido, sem diferenciar
    # maiúsculas, acentos, plural ou um erro de digitação (ex.: Ivestimentos), e aceita a de Receitas e despesas.
    # Só cria quando não há nenhuma parecida.
    shared = set()
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='category_scopes'").fetchone():
        shared = {row[0] for row in db.execute('SELECT category_id FROM category_scopes')}
    rows = [(i, n, k, parent_id) for i, n, k, parent_id in db.execute(
        f"SELECT id,name,kind,parent_id FROM categories WHERE 1=1{live} ORDER BY id")]
    def fits(i, k, parent_id):
        return k == ck or (parent_id or i) in shared
    def find(names, parent_id):
        pool = [(i, n) for i, n, k, pid in rows if pid == parent_id and fits(i, k, pid)]
        for test in (lambda a, b: _fold(a) == _fold(b), similar):
            for name in names:
                for i, n in pool:
                    if test(n, name):
                        return i
        return None
    parent = find(PARENT_NAMES, None)
    if parent is None:
        parent = db.execute("INSERT INTO categories(name,kind) VALUES('Investimentos',?)", (ck,)).lastrowid
        rows.append((parent, 'Investimentos', ck, None))
    found = find(CATEGORY_NAMES[kind], parent)
    if found is not None:
        return found
    taken = db.execute("SELECT 1 FROM categories WHERE name=? COLLATE NOCASE AND kind=?", (CATEGORY_NAMES[kind][0], ck)).fetchone()
    if taken:  # o nome é único por tipo: há uma categoria com este nome em outro grupo; usa-a sem mover nada.
        return db.execute("SELECT id FROM categories WHERE name=? COLLATE NOCASE AND kind=? ORDER BY id LIMIT 1", (CATEGORY_NAMES[kind][0], ck)).fetchone()[0]
    return db.execute("INSERT INTO categories(name,kind,parent_id) VALUES(?,?,?)", (CATEGORY_NAMES[kind][0], ck, parent)).lastrowid


def _fold(text):
    import unicodedata
    text = ''.join(c for c in unicodedata.normalize('NFKD', str(text or '')) if not unicodedata.combining(c))
    text = ' '.join(text.lower().replace('/', ' ').split())
    return ' '.join(word[:-1] if len(word) > 3 and word.endswith('s') else word for word in text.split())


def similar(a, b):
    """Mesmo nome sem acento e plural, ou a um erro de digitação (uma letra a mais, a menos ou trocada)."""
    a, b = _fold(a), _fold(b)
    if a == b:
        return True
    if min(len(a), len(b)) < 6 or abs(len(a) - len(b)) > 1:
        return False
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1] <= 1


def payer_name(db, asset):
    ids = {}
    if table_exists(db, 'investment_asset_identifiers'):
        ids = dict(db.execute('SELECT field,value FROM investment_asset_identifiers WHERE asset=?', (asset,)))
    for field in ('issuer', 'emissor', 'administrator'):
        if (ids.get(field) or '').strip():
            return ids[field].strip()
    row = db.execute('SELECT name,kind FROM investment_assets WHERE id=?', (asset,)).fetchone()
    if not row:
        return None
    try:
        from b3_corporate_events import company_name, ticker_of
        code = ticker_of(row[0], ids)
        from b3_corporate_events import fund_name
        found = (fund_name(code[:4]) if row[1] == 'FII' else company_name(code[:4])) if code else None
        if found:
            return found
    except Exception:
        pass
    return row[0]


def named(db, table, name):
    if not name or not table_exists(db, table):
        return None
    hit = db.execute(f'SELECT id FROM {table} WHERE name=? COLLATE NOCASE', (name[:120],)).fetchone()
    return hit[0] if hit else db.execute(f'INSERT INTO {table}(name) VALUES(?)', (name[:120],)).lastrowid


def complete_credit(db, entry_id, preview):
    row = db.execute('SELECT movement_id FROM lifecycle_entries WHERE id=?', (entry_id,)).fetchone()
    columns = {r[1] for r in db.execute('PRAGMA table_info(movements)')}
    if not row or not row[0] or not {'category_id', 'payment_method_id', 'contact_id'} <= columns:
        return
    movement = row[0]
    current = db.execute('SELECT category_id,contact_id,payment_method_id FROM movements WHERE id=?', (movement,)).fetchone()
    category = payout_category(db, preview['payout_type']) if current[0] is None else None
    contact = named(db, 'contacts', payer_name(db, preview['asset'])) if current[1] is None else None
    debit = preview['payout_type'] in DEBIT_KINDS
    method = named(db, 'payment_methods', 'Débito em conta' if debit else PAYMENT_METHOD) if current[2] is None else None
    if method and table_exists(db, 'payment_method_kinds'):
        db.execute("INSERT OR IGNORE INTO payment_method_kinds(method_id,kind) VALUES(?,?)", (method, 'expense' if debit else 'income'))
    db.execute('''UPDATE movements SET category_id=COALESCE(category_id,?),contact_id=COALESCE(contact_id,?),
        payment_method_id=COALESCE(payment_method_id,?) WHERE id=?''', (category, contact, method, movement))
    db.execute('''UPDATE lifecycle_entries SET category_id=COALESCE(category_id,?),contact_id=COALESCE(contact_id,?),
        payment_method_id=COALESCE(payment_method_id,?) WHERE id=?''', (category, contact, method, entry_id))


def backfill(db, confirm):
    """r69: completa uma vez os proventos já registrados com categoria, contato e meio vazios (só o que está vazio)."""
    if confirm not in ('', 'sim'):
        return {'pending': 0, 'changed': 0, 'rows': []}
    rows = [] if not table_exists(db, 'investment_payouts') else db.execute('''SELECT p.entry_id,p.asset,p.payout_type,p.settlement_day,a.name,
        m.category_id IS NULL,m.contact_id IS NULL,m.payment_method_id IS NULL
        FROM investment_payouts p JOIN investment_assets a ON a.id=p.asset
        JOIN lifecycle_entries e ON e.id=p.entry_id JOIN movements m ON m.id=e.movement_id
        WHERE m.deleted=0 AND (m.category_id IS NULL OR m.contact_id IS NULL OR m.payment_method_id IS NULL)
        ORDER BY p.settlement_day''').fetchall()
    listing = [dict(day=r[3], asset=r[4], kind=KINDS.get(r[2], r[2]),
                    missing=[n for n, flag in zip(('categoria', 'contato', 'meio'), r[5:8]) if flag]) for r in rows]
    notes = note_rows(db)
    listing += [dict(day=r[2], asset='Nota ' + str(r[3]), kind=NOTE_LABELS[r[1]], missing=['categoria']) for r in notes]
    # r72: CNPJ vazio dos FIIs, pelo ISIN na CVM (só preenche o vazio).
    try:
        from fund_cnpj import backfill as cnpj_backfill
        funds = cnpj_backfill(db, '')
    except Exception:
        funds = []
    listing += [dict(day='', asset=r[1], kind='CNPJ do fundo ' + r[2], missing=['CNPJ']) for r in funds]
    if confirm != 'sim':
        return {'pending': len(rows) + len(notes) + len(funds), 'changed': 0, 'rows': listing[:200]}
    for entry, asset, kind, *_ in rows:
        complete_credit(db, entry, {'payout_type': kind, 'asset': asset})
    for entry, kind, *_ in notes:
        complete_note_entry(db, entry, kind)
    if funds:
        cnpj_backfill(db, 'sim')
    return {'pending': 0, 'changed': len(rows) + len(notes) + len(funds), 'rows': listing[:200]}


NOTE_LABELS = {'note_buy': 'Liquidação de nota · aplicação', 'note_sell': 'Liquidação de nota · venda',
               'note_irrf': 'IRRF de nota'}


def note_rows(db):
    """r72: lançamentos de liquidação e IRRF de notas de corretagem ainda sem categoria."""
    rows = []
    for table, irrf in (('investment_note_settlements', False), ('investment_note_irrf_entries', True)):
        if not table_exists(db, table) or not table_exists(db, 'investment_notes'):
            continue
        for entry, kind, day, number in db.execute(f'''SELECT e.id,e.kind,coalesce(e.realized_day,e.expected_day),n.number
                FROM {table} l JOIN lifecycle_entries e ON e.id=l.entry_id JOIN investment_notes n ON n.id=l.note_id
                LEFT JOIN movements m ON m.id=e.movement_id
                WHERE e.deleted=0 AND e.category_id IS NULL AND m.category_id IS NULL
                  AND e.kind IN ('income','expense') ORDER BY 3'''):
            rows.append((entry, 'note_irrf' if irrf else 'note_buy' if kind == 'expense' else 'note_sell', day, number))
    return rows


def complete_note_entry(db, entry_id, kind):
    """r72: classifica a liquidação da nota em Investimentos / Aplicação, Venda/Resgate ou IRRF, reaproveitando
    a categoria parecida que já existir. Só preenche quando o lançamento está sem categoria."""
    columns = {r[1] for r in db.execute('PRAGMA table_info(lifecycle_entries)')}
    if 'category_id' not in columns:
        return
    row = db.execute('SELECT movement_id,category_id,kind FROM lifecycle_entries WHERE id=?', (entry_id,)).fetchone()
    if not row or row[1] is not None or row[2] not in ('income', 'expense'):
        return
    if row[0] and db.execute('SELECT category_id FROM movements WHERE id=?', (row[0],)).fetchone()[0] is not None:
        return
    category = _category(db, kind, row[2])
    if category is None:
        return
    db.execute('UPDATE lifecycle_entries SET category_id=COALESCE(category_id,?) WHERE id=?', (category, entry_id))
    if row[0]:
        db.execute('UPDATE movements SET category_id=COALESCE(category_id,?) WHERE id=?', (category, row[0]))


def store_payout(db, entry_id, preview):
    if not table_exists(db,'investment_payouts'):
        db.execute('''CREATE TABLE investment_payouts(
            entry_id INTEGER PRIMARY KEY REFERENCES lifecycle_entries(id),
            asset INTEGER NOT NULL REFERENCES investment_assets(id),
            cash_account INTEGER NOT NULL REFERENCES accounts(id),
            payout_type TEXT NOT NULL '''+CHECK_KINDS+''',
            day TEXT NOT NULL, settlement_day TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents>0),
            receipt TEXT NOT NULL COLLATE NOCASE,
            UNIQUE(asset,cash_account,payout_type,settlement_day,cents,receipt))''')
        db.execute('CREATE INDEX investment_payout_by_payment ON investment_payouts(settlement_day,cash_account)')
        AuditTrail.install(db,tables=('investment_payouts',))
    if preview['payout_type'] in ('amortization','coupon','btc','restitution','btc_debit'):
        ensure_kinds(db)
    keys=('asset','cash_account','payout_type','day','settlement_day','cents','receipt')
    db.execute('INSERT INTO investment_payouts VALUES(?,?,?,?,?,?,?,?)',(entry_id,)+tuple(preview[key] for key in keys))


def list_rows(db, first, last, account, *, by_payment=False):
    if not table_exists(db,'investment_payouts'):
        return []
    reversed_join=('LEFT JOIN investment_operation_reversals r ON r.entry_id=p.entry_id'
                   if table_exists(db,'investment_operation_reversals') else '')
    reversed_flag='r.entry_id IS NOT NULL' if reversed_join else '0'
    key='p.settlement_day' if by_payment else 'p.day'
    records=[]
    for entry,asset,name,cash,day,settlement,cents,kind,state,deleted,changed,reversed_ in db.execute(f'''
        SELECT p.entry_id,p.asset,a.name,p.cash_account,p.day,p.settlement_day,p.cents,p.payout_type,e.state,e.deleted,
            (e.kind<>(CASE WHEN p.payout_type='btc_debit' THEN 'expense' ELSE 'income' END) OR e.account_id<>p.cash_account OR e.cents<>p.cents
             OR COALESCE(e.realized_day,e.expected_day,'')<>p.settlement_day),{reversed_flag}
        FROM investment_payouts p JOIN investment_assets a ON a.id=p.asset
        JOIN lifecycle_entries e ON e.id=p.entry_id {reversed_join}
        WHERE {key} BETWEEN ? AND ? AND (? IS NULL OR p.cash_account=?)
        ORDER BY {key} DESC,p.entry_id DESC''',(first,last,account,account)):
        status=('estornado' if reversed_ else 'crédito excluído' if deleted else 'crédito alterado' if changed
                else 'previsto' if state==1 else 'recebido')
        records.append(dict(entry_id=str(entry),asset=asset,name=name,account=cash,day=day,settlement=settlement,
                            cents=-cents if kind in DEBIT_KINDS else cents,label=KINDS[kind],payout_type=kind,status=status,reversed=bool(reversed_)))
    return records
