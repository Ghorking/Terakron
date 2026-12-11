"""Conferência de nota à vista. Guarda a origem sem movimentar caixa ou posições."""

from base64 import b64decode
from collections import defaultdict
from binascii import Error as Base64Error
from dataclasses import asdict
from hashlib import sha256
import hmac
import json

from audit_trail import AuditTrail
from caixa_pdf import extract, LIMIT
from finance_validation import FinanceValidationError
from sinacor_cash_trades import day_trade_quantities, financial_summary, group_xp_note_pages, parse_xp_note, reconcile_cash_note


def classified_trades(trades):
    """Split each printed line once, preserving quantities, gross amounts and fees."""
    groups = {'day_trade': [], 'regular': []}
    for line, trade in enumerate(trades, start=1):
        size = trade['quantity']
        paired = trade.get('day_trade_quantity', 0)
        if not 0 <= paired <= size or size <= 0:
            raise FinanceValidationError('Confira as quantidades classificadas na nota.')
        for key, qty in (('day_trade', paired), ('regular', size-paired)):
            if not qty:
                continue
            part = dict(line=line, side=trade['side'], security=trade['security'],
                        option_month=trade.get('option_month',''), quantity=qty, unit_price=trade['unit_price'])
            if 'instrument' in trade:
                part['instrument']=trade['instrument']
            for field in ('gross_cents','fee_cents',*(k for k in ('b3_cents','other_cents') if k in trade)):
                total = trade[field]
                # Arredonda uma única parte. O restante recebe exatamente o saldo da linha.
                day_cents = (2 * total * paired + size) // (2 * size)
                part[field] = day_cents if key == 'day_trade' else total - day_cents
            if 'b3_cents' in part:
                part['fee_cents']=part['b3_cents']+part['other_cents']
            groups[key].append(part)
    return groups


def note_history(db, search='', before=None, note_id=None, *, number_query='', broker_query='', day_query='', net_query='', settlement_query=''):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_notes'").fetchone():
        return None if note_id is not None else {'rows': [], 'next': None}
    if note_id is not None:
        record = db.execute('''SELECT n.number,n.broker,n.trading_day,n.settlement_day,a.name,n.trades_json,
                                      n.account_id,n.net_cents,n.fees_cents,n.withholding_cents
            FROM investment_notes n JOIN accounts a ON a.id=n.account_id WHERE n.id=?''', (note_id,)).fetchone()
        if record is None:
            return None
        number, broker, trading_day, settlement_day, account, trades, account_id, net, fees, irrf = record
        result = dict(number=number, broker=broker, trading_day=trading_day, settlement_day=settlement_day,
                      account=account, account_id=account_id, net_cents=net, fees_cents=fees,
                      withholding_cents=irrf, trades=json.loads(trades))
        from investment_manual_notes import confirmed_revision
        result['edit_revision'] = confirmed_revision(result)
        if broker == 'Manual' and db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='investment_manual_confirmations'").fetchone():
            original = db.execute('''SELECT r.payload,r.missing FROM investment_manual_confirmations c
                JOIN investment_manual_draft_revisions r ON r.draft_id=c.draft_id AND r.revision=c.revision
                WHERE c.note_id=?''', (note_id,)).fetchone()
            if original:
                initial = json.loads(original[0])
                missing = json.loads(original[1])
                if irrf and 'withholding_cents' in missing:
                    missing.remove('withholding_cents')
                if missing:
                    result['manual_missing'] = missing
                    known = sum(initial[field] or 0 for field in ('fees_cents','expenses_cents'))
                    result['manual_unclassified_cost_cents'] = fees - known
        if any('day_trade_quantity' in trade for trade in result['trades']):
            result['trade_groups'] = classified_trades(result['trades'])
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_note_day_trade_irrf'").fetchone():
            row = db.execute('SELECT cents FROM investment_note_day_trade_irrf WHERE note_id=?', (note_id,)).fetchone()
            if row:
                result['day_trade_irrf_cents'] = row[0]
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_note_review'").fetchone():
            evidence=db.execute('SELECT evidence FROM investment_note_review WHERE note_id=?',(note_id,)).fetchone()
            if evidence:result['conference']=json.loads(evidence[0])
        from investment_note_actions import correction
        state = correction(db,note_id)
        if broker == 'Manual' and not state:
            from investment_settlement import table_exists
            if table_exists(db,'investment_note_external_irrf'):
                result['external_irrf_linked'] = db.execute(
                    'SELECT 1 FROM investment_note_external_irrf WHERE note_id=?',(note_id,)).fetchone() is not None
            if not irrf and table_exists(db,'investment_note_settlements'):
                result['manual_can_link_irrf'] = db.execute(
                    'SELECT 1 FROM investment_note_settlements s JOIN lifecycle_entries e ON e.id=s.entry_id '
                    'WHERE s.note_id=? AND e.deleted=0',(note_id,)).fetchone() is not None
        if state:
            result['reversed_day'] = state['day']
        divergence = divergences(db,{note_id}).get(note_id)
        if divergence:
            result['divergence'] = divergence
        return result
    clauses = []
    parameters = []
    if before is not None:
        clauses.append('id < ?')
        parameters.append(before)
    from card_statement import CardStatement
    search_text = CardStatement.search_text
    broker_query = search_text(broker_query)
    broker_search = search_text(search)
    if broker_search or broker_query:
        db.create_function('note_fold', 1, search_text, deterministic=True)
    if broker_search:
        clauses.append('''(instr(number, ?) > 0 OR instr(note_fold(broker), ?) > 0 OR EXISTS (SELECT 1 FROM json_each(trades_json) t WHERE instr(note_fold(json_extract(t.value,'$.security')),?)>0))''')
        parameters.extend([search,broker_search,broker_search])
    if day_query:
        day_query = CardStatement.date_query(day_query)
    if settlement_query:
        settlement_query = CardStatement.date_query(settlement_query)
    if net_query:
        net_query = CardStatement.money_query(net_query)
        db.create_function('note_money_search', 1, CardStatement.money_search, deterministic=True)
    for expression, query in (
        ('number', number_query),
        ('note_fold(broker)', broker_query),
        ("strftime('%d/%m/%Y', trading_day)", day_query),
        ("strftime('%d/%m/%Y', settlement_day)", settlement_query),
        ('note_money_search(net_cents)', net_query),
    ):
        if query:
            clauses.append(f'instr({expression}, ?) > 0')
            parameters.append(query)
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    records = db.execute('SELECT id,number,broker,trading_day,net_cents,settlement_day FROM investment_notes' + where
                         + ' ORDER BY id DESC LIMIT 51', parameters).fetchall()
    fields = ('id', 'number', 'broker', 'trading_day', 'net_cents', 'settlement_day')
    from investment_note_actions import table_exists
    reversed_ids = set()
    if table_exists(db,'investment_note_corrections'):
        reversed_ids = {r[0] for r in db.execute(
            "SELECT note_id FROM investment_note_corrections WHERE action='reverse' AND note_id IN (SELECT value FROM json_each(?))",
            (json.dumps([r[0] for r in records[:50]]),))}
    gaps = divergences(db, {r[0] for r in records[:50]})
    return {'rows': [dict(zip(fields,row), reversed=row[0] in reversed_ids,
                          divergence_cents=gaps[row[0]]['difference_cents'] if row[0] in gaps else None)
                     for row in records[:50]],
            'next': records[49][0] if len(records) > 50 else None}


def eligible_accounts(db, account_id=None):
    linked = db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='investment_portfolios'"
    ).fetchone()
    criterion = "account_type IN ('brokerage','investment')"
    if linked:
        criterion += " OR account_type='checking' AND EXISTS(SELECT 1 FROM investment_portfolios p WHERE p.account=accounts.id)"
    limit = ' AND id=?' if account_id is not None else ''
    values = (account_id,) if account_id is not None else ()
    rows = db.execute(f'SELECT id,name FROM accounts WHERE active=1 AND ({criterion}){limit} ORDER BY name,id', values)
    return [dict(id=identity,name=name) for identity,name in rows]


def eligible_account(db, account_id):
    if account_id is None or not eligible_accounts(db, account_id):
        raise FinanceValidationError('Selecione uma conta de investimento ativa.', field='account_id')


def extract_note_document(content, *, password=None):
    try:
        raw = b64decode(content, validate=True)
    except (ValueError, Base64Error):
        raise FinanceValidationError('Não foi possível ler o PDF selecionado.', field='content') from None
    if not 0 < len(raw) <= LIMIT:
        raise FinanceValidationError('Selecione um PDF de até 2 MB.', field='content', code='302')
    from note_text_cache import extract_cached
    return sha256(raw).hexdigest(), extract_cached(raw,password,extract)


def prepare_note(content, account_id, token, workspace, *, review_day_trades=False, password=None):
    digest, pages = extract_note_document(content,password=password)
    return prepare_note_pages(pages, digest, account_id, token, workspace, review_day_trades=review_day_trades)


def prepare_note_list(content, account_id, token, workspace, *, review_day_trades=False, note_index=None, password=None,
                      ai_assist=False, ai_repair=None):
    from note_ai_repair import candidates, enabled, repaired_pages, signed_joins
    from option_exercise_reference import ExerciseReviewRequired
    from sinacor_futures import is_xp_futures
    if (ai_assist or ai_repair is not None) and (note_index is None or not enabled()):
        raise FinanceValidationError('A assistência local não está disponível para esta seleção.')
    digest, pages = extract_note_document(content,password=password)
    groups = group_xp_note_pages(pages)
    results = []
    if note_index is not None and not 1 <= note_index <= len(groups):
        raise FinanceValidationError('A nota escolhida não está neste PDF.')
    for index, ((number, trading_day), note_pages) in enumerate(groups, start=1):
        if note_index is not None and note_index != index:
            continue
        fingerprint = digest
        if len(groups) > 1:
            identity = json.dumps([digest, number, trading_day], separators=(',',':'))
            fingerprint = sha256(identity.encode()).hexdigest()
        identity=[workspace,account_id,fingerprint,index]
        try:
            note = prepare_note_pages(note_pages, fingerprint, account_id, token, workspace,
                                      review_day_trades=review_day_trades)
        except ExerciseReviewRequired as error:
            if note_index is not None:
                raise
            results.append(dict(note_index=index,number=number,trading_day=trading_day,error=str(error),ai_available=False))
            continue
        except ValueError as error:
            eligible=enabled() and not is_xp_futures(note_pages) and bool(candidates(note_pages))
            repair=ai_repair
            if ai_assist and eligible:
                repair=signed_joins(note_pages,token,identity)
                if repair is False:
                    return [dict(note_index=index,number=number,trading_day=trading_day,error=str(error),ai_waiting=True)]
                if repair is None:
                    raise FinanceValidationError('A IA local não encontrou uma sugestão verificável. Confira o arquivo original.') from None
            if repair is not None and eligible:
                fixed=repaired_pages(note_pages,repair,token,identity)
                note=prepare_note_pages(fixed,fingerprint,account_id,token,workspace,review_day_trades=review_day_trades)
                printed=financial_summary(note_pages)
                gross=note['gross_cents']
                if (printed!=financial_summary(fixed)
                        or printed['printed_subtotals'].get('valor liquido das operacoes',gross)!=gross
                        or printed['reported_net_cents'] not in (gross-printed['fees_cents'],
                                                                gross-printed['fees_cents']-printed['withholding_cents'])):
                    raise FinanceValidationError('A transcrição sugerida não fechou com os valores impressos no PDF.') from None
                note['ai_repair']=repair
                results.append(dict(note,note_index=index))
                continue
            if note_index is not None:
                raise
            results.append(dict(note_index=index, number=number, trading_day=trading_day, error=str(error),ai_available=eligible))
        else:
            if ai_repair is not None or ai_assist:
                raise FinanceValidationError('O leitor do TeraKron já conseguiu ler esta nota.')
            results.append(dict(note, note_index=index))
    return results


def same_day_quantities(note):
    """Quantidade de day trade por linha: compras e vendas do mesmo ativo, mercado e vencimento na mesma nota.

    Devolve (quantidades, grupos ambíguos). Grupos com preços diferentes e sobra parcial ficam para conferência.
    """
    groups=defaultdict(lambda:{'C':[],'V':[]})
    result=[0]*len(note.trades)
    ambiguous=[]
    for index,trade in enumerate(note.trades):
        market='avista' if trade.market in ('vista','fracionario') else trade.market
        key=(market,' '.join(trade.security.upper().split()),trade.option_month)
        groups[key][trade.side].append(index)
    for (_,name,_),sides in groups.items():
        totals={side:sum(note.trades[i].quantity for i in indexes) for side,indexes in sides.items()}
        paired=min(totals.values())
        if not paired:
            if any('D' in note.trades[i].flags for indexes in sides.values() for i in indexes):
                raise ValueError(f'{name}: a contraparte day trade não está nesta nota; confira outras notas do mesmo pregão antes de classificar.')
            continue
        for side,indexes in sides.items():
            remaining=paired
            for index in indexes:
                take=min(note.trades[index].quantity,remaining)
                result[index]=take
                remaining-=take
            if totals[side]>paired and len(indexes)>1:
                prices={note.trades[index].unit_price for index in indexes}
                if len(prices)>1:
                    ambiguous.append(dict(security=name,side=side,lines=[i+1 for i in indexes]))
    return result,ambiguous


def prepare_note_pages(pages, digest, account_id, token, workspace, *, review_day_trades):
    from sinacor_futures import is_xp_futures, parse_futures_note
    if is_xp_futures(pages):
        if not review_day_trades:
            raise FinanceValidationError('Confira as operações de day trade da nota BM&F.')
        ((number, day), _), = group_xp_note_pages(pages)
        result = parse_futures_note(pages, day)
        result.update(account_id=account_id, broker='XP', number=number, trading_day=day,
                      settlement_day=None, document_sha256=digest)
        proof = json.dumps([workspace,result], ensure_ascii=False, sort_keys=True, separators=(',',':'))
        return dict(result, signature=hmac.new(token.encode(), proof.encode(), sha256).hexdigest())
    note = parse_xp_note(pages)
    # C02: compras e vendas do mesmo ativo na mesma nota definem o day trade (antes em notas_daytrade).
    quantities, ambiguous = same_day_quantities(note)
    has_day_trades = any(quantities)
    if has_day_trades and not review_day_trades:
        raise FinanceValidationError('Esta nota contém day trade e exige a conferência das quantidades por operação.')
    summary = financial_summary(pages)
    if summary.get('day_trade_irrf_cents') and not has_day_trades:
        raise FinanceValidationError('A nota informa IRRF de day trade, mas não foram identificadas compras e vendas correspondentes nesta nota.')
    if summary['settlement_day'] < note.trading_day:
        raise FinanceValidationError('A data de liquidação é anterior à data do pregão.')
    gross = sum(trade.gross_cents * (-1 if trade.side=='C' else 1) for trade in note.trades)
    calculated = gross - summary['fees_cents'] - summary['withholding_cents']
    if sum(trade.gross_cents for trade in note.trades)+sum(
            abs(summary[key]) for key in ('fees_cents','withholding_cents','reported_net_cents')) > 2**53-1:
        raise FinanceValidationError('O valor da nota excede o limite desta conferência.')
    settlement = reconcile_cash_note(note, fees_cents=summary['fees_cents'],
                                     withholding_cents=summary['withholding_cents'],
                                     reported_net_cents=calculated)
    trades = [dict(asdict(trade), unit_price=str(trade.unit_price), fee_cents=fee)
              for trade, fee in zip(note.trades, settlement.fees_by_trade)]
    if has_day_trades:
        for trade, paired in zip(trades, quantities):
            trade.update(day_trade_quantity=paired, regular_quantity=trade['quantity']-paired)
    result = dict(account_id=account_id,broker=note.broker,number=note.number,trading_day=note.trading_day,
                trades=trades,gross_cents=gross,calculated_net_cents=calculated,
                difference_cents=summary['reported_net_cents'] - calculated,
                document_sha256=digest,**summary)
    if note.rounded_average_lines:
        result['rounded_average_lines'] = note.rounded_average_lines
    if note.printed_volume_cents is not None:
        result['printed_subtotals']['valor das operacoes'] = note.printed_volume_cents
    if has_day_trades:
        result['trade_groups'] = classified_trades(trades)
    if ambiguous:
        result['partial_day_trade'] = ambiguous
    proof = json.dumps([workspace, result], ensure_ascii=False, sort_keys=True, separators=(',',':'))
    return dict(result, signature=hmac.new(token.encode(), proof.encode(), sha256).hexdigest())


def previous_note(db, note):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_notes'").fetchone():
        return None
    same_pdf = db.execute('SELECT id,account_id FROM investment_notes WHERE document_sha256=?',
                          (note['document_sha256'],)).fetchone()
    if same_pdf:
        return dict(id=same_pdf[0], match='same_pdf' if same_pdf[1]==note['account_id'] else 'other_account')
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_manual_confirmations'").fetchone():
        manual = db.execute('''SELECT n.id FROM investment_manual_confirmations m
            JOIN investment_notes n ON n.id=m.note_id
            WHERE n.account_id=? AND n.number=? COLLATE NOCASE AND n.trading_day=?''',
            (note['account_id'],note['number'],note['trading_day'])).fetchone()
        if manual:
            return dict(id=manual[0], match='same_number')
    key = tuple(note[field] for field in ('account_id','broker','number','trading_day'))
    other = db.execute('''SELECT id FROM investment_notes
        WHERE account_id=? AND broker=? AND number=? AND trading_day=?''', key).fetchone()
    if other:
        return dict(id=other[0], match='same_number')
    values = tuple(note[field] for field in ('settlement_day','reported_net_cents'))
    # Grouping the same printed note into another PDF changes the file hash.
    fields = ('side','security','quantity','unit_price','gross_cents','option_month')
    # r69: notas gravadas com as execuções juntas são comparadas na mesma forma.
    from note_consolidation import consolidate
    trades = [tuple(trade.get(field,'') for field in fields) for trade in consolidate(note['trades'])]
    for identity, stored_trades in db.execute('''SELECT id,trades_json FROM investment_notes
        WHERE account_id<>? AND broker=? AND number=? AND trading_day=?
          AND settlement_day=? AND net_cents=?''', (*key,*values)):
        if [tuple(trade.get(field,'') for field in fields) for trade in consolidate(json.loads(stored_trades))] == trades:
            return dict(id=identity, match='other_account')
    return None


def confirm_note(db, note, actor):
    if note.get('ai_repair') and not note.get('review',{}).get('choices',{}).get('confirm_ai_reading'):
        raise FinanceValidationError('Confirme a transcrição sugerida pela IA antes de importar.')
    if note.get('market') == 'futuros' and not note['settlement_day']:
        raise FinanceValidationError('Informe a data de liquidação da nota BM&F conforme o Extrato da corretora.')
    if note.get('trade_edit_evidence') and any(
            note[key] for key in ('difference_cents', 'trade_edit_gross_difference_cents',
                                  'trade_edit_volume_difference_cents')):
        raise FinanceValidationError('Os valores revisados não fecham com os totais impressos. Confira as operações.')
    # 07/12/2026: em divergência vale o que está impresso na nota. A importação não é bloqueada:
    # o líquido impresso é gravado e a diferença fica registrada para o titular conferir e ajustar.
    divergence = note.get('difference_cents') or 0
    if type(divergence) is not int:
        raise FinanceValidationError('Diferença da nota inválida.')
    has_notes = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_notes'").fetchone()
    db.execute('''CREATE TABLE IF NOT EXISTS investment_notes(
        id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id),
        broker TEXT NOT NULL, number TEXT NOT NULL, trading_day TEXT NOT NULL,
        settlement_day TEXT NOT NULL, document_sha256 TEXT NOT NULL, net_cents INTEGER NOT NULL,
        fees_cents INTEGER NOT NULL, withholding_cents INTEGER NOT NULL, trades_json TEXT NOT NULL,
        actor TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        UNIQUE(account_id,broker,number,trading_day), UNIQUE(document_sha256))''')
    if not has_notes:
        AuditTrail.install(db,tables=('investment_notes',))
    key = tuple(note[field] for field in ('account_id','broker','number','trading_day'))
    prior = previous_note(db, note)
    if prior:
        if prior['match'] == 'other_account':
            raise FinanceValidationError('Esta nota já foi confirmada em outra conta de investimento.',code='203')
        if prior['match'] == 'same_number':
            raise FinanceValidationError('Já existe uma nota com esse número, corretora e pregão nesta conta.',code='203')
        return dict(id=prior['id'], saved=True, already_saved=True)
    if note.get('partial_day_trade') and 'review' not in note:
        raise FinanceValidationError('Confira a distribuição das quantidades de day trade antes de importar.')
    if 'review' in note:
        if note.get('partial_day_trade') and not note['review']['choices'].get('confirm_day_trade_split'):
            raise FinanceValidationError('Confirme a distribuição das quantidades de day trade antes de importar.')
        if note['review']['pending'] or note['review']['deduct'] is None:
            raise FinanceValidationError('Confira os tickers e a escolha do IRRF antes de importar.')
        from note_conference import bind_assets, store_review
        bind_assets(db,note)
    values = tuple(note[field] for field in ('settlement_day','document_sha256','reported_net_cents',
                                             'fees_cents','withholding_cents'))
    from investment_note_actions import table_exists
    last_id = db.execute('SELECT coalesce(max(id),0) FROM investment_notes').fetchone()[0]
    if table_exists(db,'investment_note_corrections'):
        last_id = max(last_id, db.execute('SELECT coalesce(max(note_id),0) FROM investment_note_corrections').fetchone()[0])
    new_id = db.execute('''INSERT INTO investment_notes(id,account_id,broker,number,trading_day,settlement_day,
        document_sha256,net_cents,fees_cents,withholding_cents,trades_json,actor)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
        (last_id+1,*key,*values,json.dumps(note['trades'],ensure_ascii=False,separators=(',',':')),actor)).lastrowid
    if 'day_trade_irrf_cents' in note:
        db.execute('''CREATE TABLE IF NOT EXISTS investment_note_day_trade_irrf(
            note_id INTEGER PRIMARY KEY REFERENCES investment_notes(id), cents INTEGER NOT NULL CHECK(cents>=0))''')
        db.execute('INSERT INTO investment_note_day_trade_irrf VALUES(?,?)',(new_id,note['day_trade_irrf_cents']))
    if 'review' in note:store_review(db,note,new_id,actor)
    if divergence:
        record_divergence(db,new_id,note,actor)
    return dict(id=new_id,saved=True,already_saved=False,divergence_cents=divergence)


def record_divergence(db, note_id, note, actor):
    """Guarda a diferença entre o líquido calculado e o impresso (que prevalece)."""
    db.execute('''CREATE TABLE IF NOT EXISTS investment_note_divergences(
        note_id INTEGER PRIMARY KEY REFERENCES investment_notes(id),
        calculated_net_cents INTEGER NOT NULL, reported_net_cents INTEGER NOT NULL,
        difference_cents INTEGER NOT NULL, actor TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')))''')
    db.execute('INSERT OR REPLACE INTO investment_note_divergences(note_id,calculated_net_cents,reported_net_cents,difference_cents,actor) VALUES(?,?,?,?,?)',
               (note_id,note['reported_net_cents']-note['difference_cents'],note['reported_net_cents'],note['difference_cents'],actor))


def adjust_divergence(db, note_id, actor):
    """Lança a diferença registrada na corretagem da nota: o líquido impresso continua igual
    e as taxas passam a fechar com ele. O rateio segue o valor de cada operação."""
    if type(note_id) is not int:
        raise FinanceValidationError('Nota não encontrada.')
    divergence = divergences(db, {note_id}).get(note_id)
    if not divergence:
        raise FinanceValidationError('Esta nota não tem diferença a ajustar.')
    from investment_note_actions import correction
    if correction(db, note_id):
        raise FinanceValidationError('A nota foi estornada ou excluída. Não há o que ajustar.')
    from investment_manual_daytrade import require_unlinked
    require_unlinked(db, note_id)
    fees, stored = db.execute('SELECT fees_cents,trades_json FROM investment_notes WHERE id=?', (note_id,)).fetchone()
    trades = json.loads(stored)
    delta = -divergence['difference_cents']
    if not trades or fees + delta < 0:
        raise FinanceValidationError('A diferença deixaria a corretagem negativa. Confira as operações da nota.')
    from note_conference import allocate
    weights = [max(int(trade.get('gross_cents') or 0), 0) for trade in trades]
    if not sum(weights):
        weights = [1] * len(trades)
    parts = [part if delta >= 0 else -part for part in allocate(abs(delta), weights)]
    for trade, part in zip(trades, parts):
        if trade.get('fee_cents', 0) + part < 0 or ('other_cents' in trade and trade['other_cents'] + part < 0):
            raise FinanceValidationError('A diferença deixaria a corretagem de uma operação negativa. Confira as operações da nota.')
    for trade, part in zip(trades, parts):
        trade['fee_cents'] = trade.get('fee_cents', 0) + part
        if 'other_cents' in trade:
            trade['other_cents'] += part
    db.execute('UPDATE investment_notes SET fees_cents=?,trades_json=? WHERE id=?',
               (fees + delta, json.dumps(trades, ensure_ascii=False, separators=(',', ':')), note_id))
    db.execute('''CREATE TABLE IF NOT EXISTS investment_note_divergence_adjustments(
        note_id INTEGER NOT NULL, difference_cents INTEGER NOT NULL, fees_before_cents INTEGER NOT NULL,
        fees_after_cents INTEGER NOT NULL, actor TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')))''')
    db.execute('INSERT INTO investment_note_divergence_adjustments(note_id,difference_cents,fees_before_cents,fees_after_cents,actor) VALUES(?,?,?,?,?)',
               (note_id, divergence['difference_cents'], fees, fees + delta, actor))
    db.execute('DELETE FROM investment_note_divergences WHERE note_id=?', (note_id,))
    return dict(id=note_id, fees_cents=fees + delta, adjusted_cents=delta)


def divergences(db, note_ids=None):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_note_divergences'").fetchone():
        return {}
    rows = db.execute('SELECT note_id,difference_cents,calculated_net_cents,reported_net_cents FROM investment_note_divergences').fetchall()
    return {r[0]:dict(difference_cents=r[1],calculated_net_cents=r[2],reported_net_cents=r[3])
            for r in rows if note_ids is None or r[0] in note_ids}

# C02: estado dos PDFs da nota e da liquidação no histórico (antes em notas_historico_pdf).
_note_history_rows = note_history


def note_history(db, *args, **kwargs):
    result = _note_history_rows(db, *args, **kwargs)
    if not isinstance(result, dict) or 'rows' not in result or not result['rows']:
        return result
    ids = json.dumps([row['id'] for row in result['rows']])
    tables = {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
        "('investment_note_pending_pdf','investment_note_settlements','lifecycle_entries','attachments')")}
    pending = attached = set()
    if 'investment_note_pending_pdf' in tables:
        pending = {row[0] for row in db.execute(
            'SELECT note_id FROM investment_note_pending_pdf WHERE note_id IN (SELECT value FROM json_each(?))', (ids,))}
    if {'investment_note_settlements', 'lifecycle_entries', 'attachments'} <= tables:
        attached = {row[0] for row in db.execute(
            """SELECT DISTINCT s.note_id FROM investment_note_settlements s
               JOIN lifecycle_entries e ON e.id=s.entry_id AND e.deleted=0
               JOIN attachments a ON
                 ((e.movement_id IS NOT NULL AND a.movement_id=e.movement_id)
                   OR (e.transfer_id IS NOT NULL AND a.transfer_id=e.transfer_id))
               WHERE s.note_id IN (SELECT value FROM json_each(?))
                 AND a.deleted=0 AND lower(a.mime)='application/pdf'""", (ids,))}
    for row in result['rows']:
        row['pdf_status'] = 'attached' if row['id'] in attached else 'pending' if row['id'] in pending else None
    return result

# C02: nota BM&F com IRRF deduzido só é importada depois da confirmação (antes em notas_bmf_conferencia).
_confirm_note_base = confirm_note


def confirm_note(db, note, *args, **kwargs):
    if note.get('bmf_irrf_inferred') and not note.get('review', {}).get('choices', {}).get('confirm_bmf_irrf'):
        raise FinanceValidationError('Confira a hipótese de IRRF antes de importar.')
    return _confirm_note_base(db, note, *args, **kwargs)


# C02: notas SINACOR do BTG Pactual (antes notas_btg_integracao.install).
_group_xp_note_pages_base = group_xp_note_pages
_prepare_xp_note_pages = prepare_note_pages


def group_xp_note_pages(pages, *, physical=False):
    import notas_btg_integracao
    return notas_btg_integracao.groups(pages, _group_xp_note_pages_base, physical=physical)


def prepare_note_pages(pages, digest, account_id, token, workspace, *, review_day_trades):
    import notas_btg_integracao
    return notas_btg_integracao.prepare(pages, digest, account_id, token, workspace, _prepare_xp_note_pages,
                                        review_day_trades=review_day_trades)


# C02: duplicidade com confirmação explícita para importar em outra conta (antes notas_duplicada_confirmada).
_previous_note_base = previous_note


def previous_note(db, note):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_notes'").fetchone():
        return None
    accepted = note.get('review', {}).get('choices', {}).get('confirm_other_account') is True
    same = db.execute('SELECT id,account_id FROM investment_notes WHERE document_sha256=? ORDER BY (account_id=?) DESC,id',
                      (note['document_sha256'], note['account_id'])).fetchone()
    if same and not (same[1] != note['account_id'] and accepted):
        return dict(id=same[0], match='same_pdf' if same[1] == note['account_id'] else 'other_account')
    key = tuple(note[f] for f in ('account_id', 'broker', 'number', 'trading_day'))
    own = db.execute('SELECT id FROM investment_notes WHERE account_id=? AND broker=? AND number=? AND trading_day=?', key).fetchone()
    if own:
        return dict(id=own[0], match='same_number')
    if accepted:
        return None
    fields = ('side', 'security', 'quantity', 'unit_price', 'gross_cents', 'option_month')
    trades = [tuple(t.get(f, '') for f in fields) for t in note['trades']]
    for identity, stored in db.execute('SELECT id,trades_json FROM investment_notes WHERE account_id<>? AND broker=? AND number=? '
                                       'AND trading_day=? AND settlement_day=? AND net_cents=?',
                                       (*key, note['settlement_day'], note['reported_net_cents'])):
        if [tuple(t.get(f, '') for f in fields) for t in json.loads(stored)] == trades:
            return dict(id=identity, match='other_account')
    return None

