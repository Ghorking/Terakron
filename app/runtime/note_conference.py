"""Reconcile a single reviewed XP note in cents, preserving the printed evidence."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import json
import re
from zipfile import BadZipFile
import hmac
from hashlib import sha256
from investment_notes import classified_trades
from investment_records import ensure, save
from note_market import add_listed_funds, daily, resolve
from b3_settlement_days import next_settlement_day
from sinacor_cash_trades import CashNote, CashTrade, day_trade_quantities
from futures_trade_edits import reconcile_futures_edits

B3 = {'taxa de liquidacao','taxa de registro','emolumentos'}

def allocate(cents, weights):
    base = sum(weights)
    shares = [divmod(cents*w,base) for w in weights]
    parts = [n for n,_ in shares]
    for i in sorted(range(len(parts)),key=lambda i:-shares[i][1])[:cents-sum(parts)]:
        parts[i] += 1
    return parts

def settings(value):
    if not isinstance(value,dict) or set(value)-{'method','deduct','extra','extra_key','tickers','remember','adjust_fee','remember_fee','post_irrf','bmf_settlement_day','confirm_day_trade_split','confirm_ai_reading','trade_edits'}:
        raise ValueError('Confira as escolhas da nota.')
    if value.get('method','orders') not in ('orders','value') or type(value.get('remember',False))!=bool:
        raise ValueError('Confira o rateio.')
    if value.get('deduct') is not None and type(value['deduct'])!=bool:
        raise ValueError('Confira o IRRF.')
    if 'confirm_day_trade_split' in value and type(value['confirm_day_trade_split']) is not bool:
        raise ValueError('Confira a divisão de day trade.')
    if 'confirm_ai_reading' in value and type(value['confirm_ai_reading']) is not bool:
        raise ValueError('Confira a transcrição sugerida pela IA.')
    if 'post_irrf' in value and type(value['post_irrf']) is not bool:
        raise ValueError('Escolha se o IRRF deve ser lançado na conta.')
    if 'adjust_fee' in value and (not isinstance(value['adjust_fee'],str) or len(value['adjust_fee'])>80):
        raise ValueError('Selecione uma despesa lida do PDF.')
    if type(value.get('remember_fee',False))!=bool:
        raise ValueError('Confira a preferência de ajuste.')
    if 'extra' in value and (type(value['extra'])!=int or not 0<=value['extra']<=99_999_999 or value.get('extra_key') not in ('outras bovespa','outros','outras')):
        raise ValueError('Confira outras despesas em centavos.')
    codes=value.get('tickers',{})
    if not isinstance(codes,dict) or any(not isinstance(v,str) or len(v)>20 for v in codes.values()):
        raise ValueError('Confira a escolha de ticker.')
    if 'trade_edits' in value and not isinstance(value['trade_edits'], list):
        raise ValueError('Confira os ajustes das operações.')
    return value

def classify_edits(note):
    import investment_notes

    updated = []
    for trade in note['trades']:
        fields = {field: trade[field] for field in CashTrade.__dataclass_fields__}
        fields['unit_price'] = Decimal(fields['unit_price'])
        updated.append(CashTrade(**fields))
    cash = CashNote(note['broker'], note['number'], note['trading_day'], tuple(updated))
    classifier = getattr(investment_notes, 'same_day_quantities', None)
    if classifier:
        quantities, ambiguous = classifier(cash)
    else:
        ambiguous = []
        quantities = day_trade_quantities(cash, ambiguous)
    note.pop('partial_day_trade', None)
    if ambiguous:
        note['partial_day_trade'] = ambiguous
    for trade, paired in zip(note['trades'], quantities):
        trade.update(day_trade_quantity=paired, regular_quantity=trade['quantity']-paired)


def apply_trade_edits(note, edits):
    if not edits:
        return
    futures = note.get('market') == 'futuros'
    trades = note['trades']
    if len(edits) > len(trades):
        raise ValueError('Há mais ajustes do que operações nesta nota.')
    seen = set()
    evidence = []
    fields = ('quantity', 'unit_price', 'gross_cents')
    if futures:
        fields += ('futures_adjustment_cents',)
    for edit in edits:
        if not isinstance(edit, dict) or edit.keys() != {'execution', 'quantity', 'unit_price'}:
            raise ValueError('Informe a execução, a quantidade e o preço unitário.')
        index, quantity, price = (edit[key] for key in ('execution', 'quantity', 'unit_price'))
        if type(index) is not int or not 1 <= index <= len(trades) or index in seen:
            raise ValueError('Selecione uma execução válida e informe seus ajustes uma única vez.')
        seen.add(index)
        if type(quantity) is not int or not 1 <= quantity <= 999_999_999:
            raise ValueError('Informe uma quantidade inteira positiva.')
        if not isinstance(price, str) or not re.fullmatch(r'[0-9]{1,9}(?:\.[0-9]{1,8})?', price) or Decimal(price) <= 0:
            raise ValueError('Informe um preço unitário positivo com até oito casas decimais.')
        trade = trades[index-1]
        if quantity == trade['quantity'] and Decimal(price) == Decimal(trade['unit_price']):
            continue
        gross = int((Decimal(price)*quantity*100).to_integral_value(rounding=ROUND_HALF_UP))
        if not futures and not 0 < gross <= 2**53-1:
            raise ValueError('O valor desta operação está fora do limite da conferência.')
        original = {field: trade[field] for field in fields}
        trade.update(quantity=quantity, unit_price=format(Decimal(price).normalize(), 'f'), gross_cents=gross)
        evidence.append(dict(execution=index, page=trade['page'], line=trade['line'],
                             original=original, revised={field: trade[field] for field in fields}))
    if not evidence:
        return
    note['trade_edit_evidence'] = sorted(evidence, key=lambda row: row['execution'])
    if futures:
        reconcile_futures_edits(note,{row['execution']:row['original'] for row in evidence})
        for row in evidence:
            trade = trades[row['execution']-1]
            row['revised'] = {field:trade[field] for field in fields}
        note['trade_edit_gross_difference_cents'] = note['printed_subtotals']['ajuste day trade']-note['gross_cents']
        note['trade_edit_volume_difference_cents'] = 0
        return
    volume = sum(trade['gross_cents'] for trade in trades)
    if volume+sum(abs(note[key]) for key in ('fees_cents','withholding_cents','reported_net_cents')) > 2**53-1:
        raise ValueError('O valor da nota excede o limite desta conferência.')
    printed_volume = note['printed_subtotals'].get('valor das operacoes', volume)
    note['trade_edit_volume_difference_cents'] = printed_volume-volume
    note['gross_cents'] = sum(trade['gross_cents'] * (-1 if trade['side']=='C' else 1) for trade in trades)
    if 'trade_groups' in note:
        classify_edits(note)


def review(note, choices, token, workspace):
    choices={key:value for key,value in settings(choices).items() if key not in ('adjust_fee','remember_fee')}
    apply_trade_edits(note, choices.get('trade_edits', []))
    if note.get('market') == 'futuros':
        suggested=next_settlement_day(note['trading_day'])
        value=choices.get('bmf_settlement_day',suggested)
        if value:
            try:
                day=date.fromisoformat(value)
                if day.isoformat()!=value or day < date.fromisoformat(note['trading_day']):
                    raise ValueError
            except (ValueError,TypeError):
                raise ValueError('Informe uma data de liquidação BM&F igual ou posterior ao pregão.') from None
        note['settlement_day']=value or None
        note['bmf_suggested_settlement_day']=suggested
        note['review']=dict(choices={'bmf_settlement_day':value} if value is not None else {},
            pending=[], deduct=False, post_irrf=False, adjustment=None)
        if choices.get('trade_edits'):
            note['review']['choices']['trade_edits'] = choices['trade_edits']
        note.pop('signature',None)
        proof=json.dumps([workspace,note],ensure_ascii=False,sort_keys=True,separators=(',',':'))
        note['signature']=hmac.new(token.encode(),proof.encode(),sha256).hexdigest()
        return note
    original=note['printed_fees']
    if note.get('ai_repair') and 'extra' in choices:
        raise ValueError('A nota revisada com IA usa as despesas impressas no PDF.')
    fees=dict(original)
    if 'extra' in choices:
        key=choices['extra_key']
        if key not in fees:raise ValueError('Despesa ausente no PDF.')
        fees[key]=choices['extra']
    withheld=note['withholding_cents']
    deduct=choices.get('deduct') if withheld else False
    deduct_inferred=False
    if withheld:
        # Vale o que está impresso: se só uma das opções fecha com o líquido da nota, ela é a correta.
        closes=[flag for flag in (True,False)
                if note['reported_net_cents']==note['gross_cents']-sum(fees.values())-(withheld if flag else 0)]
        if len(closes)==1 and deduct is not closes[0]:
            deduct=closes[0]
            deduct_inferred=True
    raw_net=note['gross_cents']-sum(fees.values())-(withheld if deduct else 0)
    residual=note['reported_net_cents']-raw_net if deduct is not None else None
    adjustment=None
    selected='emolumentos'
    printed_gross=note['printed_subtotals'].get('valor liquido das operacoes',note['gross_cents'])
    auto_emoluments = not (note.get('rounded_average_lines') or note.get('trade_edit_evidence') or note.get('btg_sinacor'))
    if note.get('trade_edit_evidence'):
        note['trade_edit_gross_difference_cents'] = printed_gross-note['gross_cents']
    if not note.get('ai_repair') and auto_emoluments and residual and selected in fees and fees[selected]>=residual and printed_gross==note['gross_cents']:
        before=fees[selected]
        fees[selected]-=residual
        adjustment=dict(fee=selected,original=original[selected],before=before,applied=fees[selected],delta=-residual)
    post_irrf = choices.get('post_irrf') if withheld and deduct is False else False
    b3=sum(v for k,v in fees.items() if k in B3)
    other=sum(fees.values())-b3
    trades=note['trades']
    grouped={}
    catalog_available=True
    try:
        records=daily(note['trading_day'])
    except (OSError,ValueError,EOFError,BadZipFile):
        catalog_available=False
        records=add_listed_funds({},note['trading_day'])
    pending=[]
    for i,t in enumerate(trades):
        if t['market'] in ('vista','fracionario') or t.get('option_month'):
            identity=resolve(t,records,choices.get('tickers',{}).get(t['security']))
            if not catalog_available and not identity.get('ticker'):
                identity['catalog_unavailable']=True
            t['instrument']=identity
            if not identity.get('ticker') and t['security'] not in pending:pending.append(t['security'])
        symbol=t.get('instrument',{}).get('ticker') or t['security']
        grouped.setdefault((symbol,t.get('option_month'),t['side']),[]).append(i)
    groups=list(grouped.values())
    weights=[sum(trades[i]['gross_cents'] for i in ids) for ids in groups]
    method=choices.get('method','orders')
    for ids,market,oper in zip(groups,allocate(b3,weights),allocate(other,weights if method=='value' else [1]*len(groups))):
        fills=[trades[i]['gross_cents'] for i in ids]
        for i,b,o in zip(ids,allocate(market,fills),allocate(oper,fills)):
            trades[i].update(b3_cents=b,other_cents=o,fee_cents=b+o)
    applied=withheld if deduct else 0
    net=note['gross_cents']-sum(fees.values())-applied
    note.update(fees_cents=sum(fees.values()),calculated_net_cents=net,difference_cents=note['reported_net_cents']-net,
                review=dict(residual=residual,adjustment=adjustment,auto_emoluments=auto_emoluments,method=method,deduct=deduct,deduct_inferred=deduct_inferred,post_irrf=post_irrf,fees=fees,b3=b3,other=other,applied=applied,pending=pending,choices=choices))
    if 'trade_groups' in note:note['trade_groups']=classified_trades(trades)
    proof=json.dumps([workspace,note],ensure_ascii=False,sort_keys=True,separators=(',',':'))
    note['signature']=hmac.new(token.encode(),proof.encode(),sha256).hexdigest()
    return note

def bind_assets(db,note):
    ensure(db)
    ids={}
    for t in note['trades']:
        ref=t.get('instrument')
        if not ref or t.get('option_month'):continue
        ticker,isin=ref['ticker'],ref['isin']
        key=isin or 'ticker:'+ticker
        if key not in ids:
            matches={r[0] for r in db.execute('SELECT id FROM investment_assets WHERE name=? COLLATE NOCASE',(ticker,))}
            has=db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_asset_identifiers'").fetchone()
            if has:
                matches.update(r[0] for r in db.execute("SELECT asset FROM investment_asset_identifiers WHERE (field='isin' AND value=?) OR (field='ticker' AND value=?)",(isin,ticker)))
            if len(matches)>1:raise ValueError('Há mais de um cadastro para '+ticker+'. Revise os identificadores.')
            if matches:
                aid,=matches
                active=db.execute('SELECT active FROM investment_assets WHERE id=?',(aid,)).fetchone()[0]
                keys=dict(db.execute('SELECT field,value FROM investment_asset_identifiers WHERE asset=?',(aid,))) if has else {}
                if not active or (isin and keys.get('isin',isin)!=isin) or keys.get('ticker',ticker)!=ticker:
                    raise ValueError('Cadastro inativo ou divergente para '+ticker+'. Confira o ativo.')
            else:
                species=ref['species'].split()[0]
                # r41: FII, FIAGRO, FI-Infra, ETF e BDR pela categoria, espécie e nome de pregão da B3.
                from asset_classes import infer
                kind=infer(ticker,ref['species'],ref.get('issuer',''),ref.get('category') or '') or ('Fundo' if species in ('CI','F11') else 'Ação')
                save(db,'asset-add',dict(name=ticker,asset_class=kind,ticker=ticker,isin=isin))
                aid=db.execute('SELECT id FROM investment_assets WHERE name=?',(ticker,)).fetchone()[0]
            ids[key]=aid
        t['asset_id']=ids[key]

def link_existing(db,note,account):
    from investment_notes import previous_note
    prior=previous_note(db,note)
    if not prior or prior['match']!='same_pdf' or 'review' not in note or note['review']['pending']:
        raise ValueError('Confira a identidade da nota já cadastrada.')
    saved=json.loads(db.execute('SELECT trades_json FROM investment_notes WHERE id=? AND account_id=?',(prior['id'],account)).fetchone()[0])
    if len(saved)!=len(note['trades']):
        raise ValueError('A quantidade de execuções diverge da nota salva.')
    for old,new in zip(saved,note['trades']):
        if any(old.get(k)!=new.get(k) for k in ('side','security','quantity','unit_price','gross_cents','market','option_month')):
            raise ValueError('As execuções divergem da nota já cadastrada.')
    bind_assets(db,note)
    changed=False
    for old,new in zip(saved,note['trades']):
        if 'asset_id' not in new:continue
        if old.get('asset_id') and old['asset_id']!=new['asset_id']:
            raise ValueError('O ativo atual diverge do vínculo já salvo.')
        if not old.get('asset_id'):
            old.update(asset_id=new['asset_id'],instrument=new['instrument'])
            changed=True
    if changed:
        from investment_manual_daytrade import require_unlinked
        require_unlinked(db,prior['id'])
        db.execute('UPDATE investment_notes SET trades_json=? WHERE id=?',(json.dumps(saved,ensure_ascii=False),prior['id']))
    return dict(id=prior['id'],already_saved=True,tracking_linked=True)

def store_review(db,note,note_id,actor):
    db.execute('CREATE TABLE IF NOT EXISTS investment_note_review(note_id INTEGER PRIMARY KEY REFERENCES investment_notes(id), evidence TEXT NOT NULL)')
    evidence={k:note[k] for k in ('review','printed_fees','printed_subtotals','calculated_net_cents','reported_net_cents','withholding_cents','bmf_projected_irrf_cents','market','partial_day_trade','rounded_average_lines','trade_edit_evidence') if k in note}
    if note.get('ai_repair'):
        evidence['ai_assisted']=True
    db.execute('INSERT INTO investment_note_review VALUES(?,?)',(note_id,json.dumps(evidence,ensure_ascii=False)))
    if note.get('market') == 'futuros':
        return
    db.execute('CREATE TABLE IF NOT EXISTS investment_note_preferences(actor TEXT PRIMARY KEY,method TEXT NOT NULL)')
    if note['review']['choices'].get('remember'):
        db.execute('INSERT OR REPLACE INTO investment_note_preferences VALUES(?,?)',(actor,note['review']['method']))
    else:
        db.execute('DELETE FROM investment_note_preferences WHERE actor=?',(actor,))

# C02: IRRF BM&F deduzido de PDF convertido (antes em notas_bmf_conferencia). Vale o impresso: aceito por padrão,
# com aviso e opção de desmarcar; a escolha e a evidência ficam na conferência gravada.
_review_base = review
_store_review_base = store_review


def review(note, choices, token, workspace):
    if not isinstance(choices, dict):
        return _review_base(note, choices, token, workspace)
    selected = choices.get('confirm_bmf_irrf', True)
    if type(selected) is not bool:
        raise ValueError('Confira a hipótese de IRRF.')
    clean = {k: v for k, v in choices.items() if k != 'confirm_bmf_irrf'}
    if 'confirm_bmf_irrf' in choices and not note.get('bmf_irrf_inferred'):
        raise ValueError('Esta nota não possui hipótese de IRRF para confirmar.')
    result = _review_base(note, clean, token, workspace)
    if result.get('bmf_irrf_inferred'):
        result['review']['choices']['confirm_bmf_irrf'] = selected
        if not selected:
            result['review']['pending'].append('Confirme a hipótese de IRRF')
        result.pop('signature', None)
        proof = json.dumps([workspace, result], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        result['signature'] = hmac.new(token.encode(), proof.encode(), sha256).hexdigest()
    return result


def store_review(db, note, note_id, actor):
    result = _store_review_base(db, note, note_id, actor)
    if note.get('bmf_irrf_inferred'):
        row = db.execute('SELECT evidence FROM investment_note_review WHERE note_id=?', (note_id,)).fetchone()
        evidence = json.loads(row[0])
        evidence.update(bmf_irrf_inferred=True, bmf_printed_irrf_cents=note['bmf_printed_irrf_cents'])
        db.execute('UPDATE investment_note_review SET evidence=? WHERE note_id=?',
                   (json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(',', ':')), note_id))
    return result


# C02: ticker impresso nas notas BTG resolvido pelo COTAHIST (antes notas_btg_integracao.install).
_resolve_base = resolve


def resolve(trade, records, choice=None):
    import notas_btg_integracao
    return notas_btg_integracao.resolve(trade, records, choice, _resolve_base)


# C02: escolha "importar mesmo assim em outra conta" (antes notas_duplicada_confirmada).
_review_bmf = review


def review(note, choices, token, workspace):
    if not isinstance(choices, dict):
        return _review_bmf(note, choices, token, workspace)
    requested = choices.get('confirm_other_account', False)
    if type(requested) is not bool:
        raise ValueError('Confira a confirmação de outra conta.')
    clean = {k: v for k, v in choices.items() if k != 'confirm_other_account'}
    result = _review_bmf(note, clean, token, workspace)
    if requested:
        result['review']['choices']['confirm_other_account'] = True
        result.pop('signature', None)
        proof = json.dumps([workspace, result], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        result['signature'] = hmac.new(token.encode(), proof.encode(), sha256).hexdigest()
    return result

