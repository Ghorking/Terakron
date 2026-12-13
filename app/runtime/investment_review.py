"""Monthly investment evidence from the workspace ledger and confirmed notes."""
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
import json
import math
import re
import time
from urllib.request import urlopen

from finance_validation import FinanceValidationError
from investment_records import asset_class_label, asset_display_name

SERIES = (('CDI', 4391), ('Selic', 4390), ('IPCA', 433), ('Poupança · aniversário dia 1', 195))
PAYOUT = re.compile(r'\b(dividendos?|jcp|jscp|proventos?|rendimentos?|juros sobre (?:o )?capital)\b',re.I)

def exists(db, table):
    return db.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?',('table',table)).fetchone() is not None

@lru_cache(maxsize=256)
def _rate(code, first, last, cache_hour):
    url = (f'https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados?formato=json'
           f'&dataInicial={first:%d/%m/%Y}&dataFinal={last:%d/%m/%Y}')
    with urlopen(url, timeout=6) as response:
        rows = json.loads(response.read(65537))
    for row in rows:
        day=datetime.strptime(row['data'],'%d/%m/%Y').date()
        if first <= day <= last and (code != 195 or day.day == 1):
            value=float(row['valor'])
            if math.isfinite(value):
                return value
    return None

def benchmarks(first,last):
    def fetch(series):
        name,code=series
        try:
            value=_rate(code,first,last,int(time.time()//3600))
            return dict(name=name,code=code,value=value,status='Publicado' if value is not None else 'Sem publicação')
        except (OSError,ValueError,TypeError,KeyError):
            return dict(name=name,code=code,value=None,status='Fonte indisponível')
    with ThreadPoolExecutor(max_workers=4) as workers:
        return list(workers.map(fetch,SERIES))

def preference(db,actor):
    if exists(db,'investment_suggestion_preferences'):
        row=db.execute('SELECT enabled FROM investment_suggestion_preferences WHERE actor=?',(actor,)).fetchone()
        return bool(row and row[0])
    return False

def save_review(db,action,v,actor=None):
    if action=='invest-suggestions':
        if type(v['enabled']) is not bool:
            raise FinanceValidationError('Confira a preferência.')
        if not actor: raise FinanceValidationError('Usuário indisponível.')
        db.execute('CREATE TABLE IF NOT EXISTS investment_suggestion_preferences(actor TEXT PRIMARY KEY,enabled INTEGER NOT NULL)')
        db.execute('INSERT INTO investment_suggestion_preferences VALUES(?,?) ON CONFLICT(actor) DO UPDATE SET enabled=excluded.enabled',(actor,int(v['enabled'])))
        return {'saved':True}
    row = db.execute('SELECT account_id,day,cents,description FROM movements WHERE id=? AND cents>0 AND deleted=0 AND transfer_id IS NULL',(v['movement'],)).fetchone()
    if not row or list(row)!=[v['account'],v['day'],v['cents'],v['memo']]:
        raise FinanceValidationError('O crédito mudou. Atualize a consulta.')
    db.execute('CREATE TABLE IF NOT EXISTS investment_payout_links(movement INTEGER PRIMARY KEY REFERENCES movements(id),asset INTEGER NOT NULL REFERENCES investment_assets(id))')
    if action=='payout-unlink':
        db.execute('DELETE FROM investment_payout_links WHERE movement=? AND asset=?',(v['movement'],v['asset']))
    else:
        from investment_disposals import used_movement
        if used_movement(db,v['movement']):
            raise FinanceValidationError('O crédito já está vinculado a uma operação de investimento.')
        if not db.execute('SELECT 1 FROM investment_assets WHERE id=? AND active=1',(v['asset'],)).fetchone():
            raise FinanceValidationError('Escolha um ativo vigente.')
        prior=db.execute('SELECT asset FROM investment_payout_links WHERE movement=?',(v['movement'],)).fetchone()
        if prior and prior[0]!=v['asset']:
            raise FinanceValidationError('O crédito já está vinculado a outro ativo.')
        db.execute('INSERT OR IGNORE INTO investment_payout_links VALUES(?,?)',(v['movement'],v['asset']))
    return {'saved':True}

def portfolio_return(db,first,last,account):
    """Modified Dietz for invested assets with known opening/closing valuations and flows."""
    from investment_valuation import valuation_points
    if not exists(db,'investment_assets'):
        return {'reason':'Sem posição inicial para comparar.'}
    args=(first.isoformat(),last.isoformat(),account,account)
    if db.execute("SELECT 1 FROM investment_positions WHERE day BETWEEN ? AND ? AND (? IS NULL OR account=?) LIMIT 1",args).fetchone():
        return {'reason':'O período contém uma posição informada sem o valor do fluxo correspondente.'}
    opening,closing=valuation_points(db,[(first-timedelta(days=1)).isoformat(),last.isoformat()],account_id=account,include_holdings=True)
    start=opening['cents']
    if not start or start<0 or closing['missing'] or opening['missing']:
        return {'reason':'A comparação requer posição inicial positiva e cotações das posições nos dois fechamentos.'}
    final=closing['cents'] or 0
    from investment_valuation import match_security, registered_securities
    flows=[]
    ids=None
    if exists(db,'investment_notes'):
        from investment_note_actions import active_note
        active = active_note(db)
        for day,net,trades in db.execute(f"SELECT trading_day,net_cents,trades_json FROM investment_notes WHERE {active} AND trading_day BETWEEN ? AND ? AND (? IS NULL OR account_id=?)",args):
            # Every security in a note must be included in the position calculation.
            if ids is None:
                ids=registered_securities(db)
            if any(not match_security(t,ids) for t in json.loads(trades)):
                return {'reason':'Há operações sem correspondência única na carteira.'}
            flows.append((day,-net))
    if exists(db,'investment_payout_links'):
        flows.extend(db.execute("""SELECT m.day,-m.cents FROM investment_payout_links l JOIN movements m ON m.id=l.movement
            WHERE m.deleted=0 AND m.transfer_id IS NULL AND m.cents>0 AND m.day BETWEEN ? AND ? AND (? IS NULL OR m.account_id=?)""",args))
    from investment_payouts import list_rows
    flows.extend((row['settlement'],-row['cents']) for row in list_rows(db,first.isoformat(),last.isoformat(),account,by_payment=True)
                 if row['status']=='recebido')
    if exists(db,'investment_disposals'):
        excluded=(' AND NOT EXISTS(SELECT 1 FROM investment_operation_reversals r WHERE r.entry_id=d.entry_id)'
                  if exists(db,'investment_operation_reversals') else '')
        flows.extend(db.execute('''SELECT day,-cents FROM investment_disposals
            d WHERE day BETWEEN ? AND ? AND (? IS NULL OR account=?)'''+excluded,args))
    days=(last-first).days+1
    net=sum(value for _,value in flows)
    weight=sum(Decimal(value)*(last-date.fromisoformat(day)).days/days for day,value in flows)
    denominator=start+weight
    if denominator<=0:
        return {'reason':'Capital ponderado insuficiente para calcular o retorno.'}
    return {'value':float(Decimal(100)*(final-start-net)/denominator),'start':start,'end':final,'flow':net,'gain':final-start-net}

def review(db,section,month,account,today,actor=None,*,asset=None):
    first=date.fromisoformat(month+'-01')
    if first>today or first.year<1900:
        raise ValueError('Confira o período.')
    last=min(today,first.replace(day=monthrange(first.year,first.month)[1]))
    if asset is not None:
        first=date(1900,1,1)
    args=(first.isoformat(),last.isoformat(),account,account)
    if section=='resultado-vendas':
        from investment_tax import collect, simulate
        if asset is None:
            raise ValueError('Informe o ativo.')
        sales, trades, _, _ = simulate(collect(db, last.isoformat(), account, asset_id=asset))
        accounts = {}
        # 1.0089 r40 (P_ATIVO_RESUMO_FINANCEIRO_01): resultado de day trade por conta, ao lado das vendas.
        for trade in trades:
            row = accounts.setdefault(trade['account'], dict(proceeds=0, cost=0, gain=0, sales=0))
            row['daytrade'] = row.get('daytrade', 0) + int(trade.get('result') or 0)
            row['daytrades'] = row.get('daytrades', 0) + 1
        for sale in sales:
            row = accounts.setdefault(sale['account'], dict(proceeds=0, cost=0, gain=0, sales=0))
            row['sales'] += 1
            for key in ('proceeds', 'cost', 'gain'):
                if sale[key] is None:
                    row[key] = None
                elif row[key] is not None:
                    row[key] += sale[key]
        return {'as_of': last.isoformat(), 'accounts': accounts}
    if section=='custos-posicao':
        from investment_valuation import valuation_points
        if asset is None:
            raise ValueError('Informe o ativo.')
        point, = valuation_points(db, [last.isoformat()], asset_id=asset, account_id=account,
                                  include_holdings=True, include_costs=False)
        return {'as_of': last.isoformat(), 'positions': [
            {key: row[key] for key in ('account', 'quantity', 'cost_cents')}
            for row in point['holdings'] if row['asset'] == asset]}
    if section=='caixa':
        has_portfolios=exists(db,'investment_portfolios')
        join='LEFT JOIN investment_portfolios p ON p.account=a.id' if has_portfolios else ''
        name='COALESCE(p.name,a.name)' if has_portfolios else 'a.name'
        eligible=["a.account_type IN ('brokerage','investment')"]
        if has_portfolios:
            eligible.append('p.account IS NOT NULL')
        if exists(db,'investment_positions'):
            eligible.append('EXISTS (SELECT 1 FROM investment_positions q WHERE q.account=a.id AND q.day<=:day)')
        rows=db.execute(f'''SELECT a.id,{name},CASE WHEN NULLIF(a.initial_day,'') IS NOT NULL THEN
            a.cents+COALESCE((SELECT SUM(m.cents) FROM movements m
            WHERE m.account_id=a.id AND m.deleted=0 AND m.day<=:day),0) END
            FROM accounts a {join} WHERE ({' OR '.join(eligible)})
            AND (:account IS NULL OR a.id=:account) AND COALESCE(a.initial_day,'')<=:day
            ORDER BY 2 COLLATE NOCASE,a.id''',dict(account=account,day=last.isoformat()))
        accounts=[dict(id=i,name=n,cents=c) for i,n,c in rows]
        total=sum(row['cents'] for row in accounts) if all(row['cents'] is not None for row in accounts) else None
        return dict(day=last.isoformat(),accounts=accounts,total=total)
    if section=='indices':
        return {'series':benchmarks(first,last),'portfolio':portfolio_return(db,first,last,account)}
    if section=='proventos-b3':
        from b3_corporate_events import events
        return events(db,today,only_asset=asset)
    if section=='relatorio-anual':
        # 1.0089 r15 (P_LOTE19_41/42): vendas e resgates por ativo (bruto, custos, líquido) e proventos por ativo e tipo, no ano.
        year=date.fromisoformat(month+'-01').year
        start,end=f'{year}-01-01',f'{year}-12-31'
        sales={}
        if exists(db,'investment_disposals'):
            has_costs=exists(db,'investment_disposal_costs')
            has_rev=exists(db,'investment_operation_reversals')
            cost_cols='c.gross_cents,c.irrf_cents,c.iof_cents,c.other_costs_cents' if has_costs else 'NULL,0,0,0'
            cost_join='LEFT JOIN investment_disposal_costs c ON c.entry_id=d.entry_id' if has_costs else ''
            rev=' AND NOT EXISTS (SELECT 1 FROM investment_operation_reversals r WHERE r.entry_id=d.entry_id)' if has_rev else ''
            for asset_id,name,operation,quantity,cents,gross,irrf,iof,other in db.execute(f'''
                SELECT d.asset,a.name,d.operation,d.quantity,d.cents,{cost_cols}
                FROM investment_disposals d JOIN investment_assets a ON a.id=d.asset JOIN lifecycle_entries e ON e.id=d.entry_id
                {cost_join}
                WHERE e.deleted=0 AND d.day BETWEEN ? AND ? AND (? IS NULL OR d.account=?){rev}
                ORDER BY a.name COLLATE NOCASE''',(start,end,account,account)):
                row=sales.setdefault((asset_id,operation),dict(asset=asset_id,name=name,operation=operation,count=0,quantity='0',
                                                               gross_cents=0,irrf_cents=0,iof_cents=0,other_costs_cents=0,net_cents=0))
                row['count']+=1
                import decimal as _decimal
                row['quantity']=format((_decimal.Decimal(row['quantity'])+_decimal.Decimal(quantity)).normalize(),'f')
                row['gross_cents']+=gross if gross is not None else cents
                row['irrf_cents']+=irrf or 0;row['iof_cents']+=iof or 0;row['other_costs_cents']+=other or 0
                row['net_cents']+=cents
        from investment_payouts import list_rows
        payouts={}
        for row in list_rows(db,start,min(end,today.isoformat()),account,by_payment=True):
            if row['status']!='recebido':
                continue
            item=payouts.setdefault((row['asset'],row['payout_type']),dict(asset=row['asset'],name=row['name'],payout_type=row['payout_type'],count=0,cents=0))
            item['count']+=1;item['cents']+=row['cents']
        return {'year':year,'disposals':list(sales.values()),'payouts':sorted(payouts.values(),key=lambda r:(r['name'].lower(),r['payout_type']))}
    if section=='proventos-historico':
        from investment_payouts import KINDS, list_rows
        start=date.fromisoformat(month+'-01')  # 1.0089 r15: com filtro de ativo, first vai a 1900
        absolute_month=start.year*12+start.month-1
        months={}
        for offset in range(-11,1):
            year,index=divmod(absolute_month+offset,12)
            months[f'{year:04d}-{index+1:02d}']=dict.fromkeys(KINDS,0)
        for row in list_rows(db,next(iter(months))+'-01',last.isoformat(),account,by_payment=True):
            # 1.0089 r15 (P_LOTE19_05): filtro opcional por ativo para a página do ativo.
            if row['status']=='recebido' and (asset is None or str(row.get('asset'))==str(asset)):
                months[row['settlement'][:7]][row['payout_type']]+=row['cents']
        return {'points':[dict(month=k,values=v) for k,v in months.items()]}
    enabled=preference(db,actor)
    if section=='automacoes':
        return {'enabled':enabled}
    linked=exists(db,'investment_payout_links')
    payouts=[]
    if linked:
        query_db=db.execute("""SELECT m.id,m.account_id,m.day,m.cents,m.description,l.asset,a.name
            FROM investment_payout_links l JOIN movements m ON m.id=l.movement JOIN investment_assets a ON a.id=l.asset
            WHERE m.deleted=0 AND m.transfer_id IS NULL AND m.cents>0 AND m.day BETWEEN ? AND ? AND (? IS NULL OR m.account_id=?)
            ORDER BY m.day,m.id""",args)
        payouts=[dict(zip(('movement','account','day','cents','memo','asset','name'),r)) for r in query_db]
    if section=='historico':
        from investment_payouts import list_rows
        operations=[dict(day=r['day'],label='Provento',name=r['name'],cents=r['cents'],account=r['account'])
                    for r in payouts if asset is None or r['asset']==asset]
        for row in list_rows(db,first.isoformat(),last.isoformat(),account):
            if asset is not None and row['asset']!=asset:
                continue
            if row['status']!='recebido':
                row['label']+=' · '+row['status']
            operations.append(row)
        reversed_entries={row[0] for row in db.execute('SELECT entry_id FROM investment_operation_reversals')} if (
            exists(db,'investment_operation_reversals')) else set()
        if exists(db,'investment_disposals'):
            from investment_disposals import LABELS
            disposal_costs={row[0]:dict(gross=row[1],irrf=row[2],iof=row[3],other=row[4]) for row in db.execute(
                'SELECT entry_id,gross_cents,irrf_cents,iof_cents,other_costs_cents FROM investment_disposal_costs')} if exists(db,'investment_disposal_costs') else {}
            from investment_records import PRIVATE_TITLES
            for day,name,kind,quantity,cents,settlement,state,deleted,changed,operation,entry,identity,holder in db.execute('''
                SELECT d.day,a.name,a.kind,d.quantity,d.cents,d.settlement_day,e.state,e.deleted,
                    (e.account_id<>d.cash_account OR e.kind<>'income' OR e.cents<>d.cents OR
                        COALESCE(e.realized_day,e.expected_day,'')<>d.settlement_day),d.operation,d.entry_id,d.asset,d.account
                FROM investment_disposals d JOIN investment_assets a ON a.id=d.asset
                JOIN lifecycle_entries e ON e.id=d.entry_id
                WHERE d.day BETWEEN ? AND ? AND (? IS NULL OR d.account=?)
                ORDER BY d.day,d.id''',args):
                if asset is not None and identity!=asset:
                    continue
                name, kind = asset_display_name(kind,name), asset_class_label(kind)
                label=LABELS[operation]
                label+=(' · estornada' if operation=='sale' else ' · estornado') if entry in reversed_entries else (
                    ' · crédito excluído' if deleted else ' · crédito alterado' if changed else ' · liquidação prevista' if state==1 else '')
                operations.append(dict(day=day,label=label,name=name,cents=cents,settlement=settlement,
                                       quantity=quantity,principal=kind in ('CDB',*PRIVATE_TITLES),
                                       entry_id=str(entry),reversed=entry in reversed_entries,account=holder,
                                       delta=None if entry in reversed_entries or quantity is None else -abs(float(quantity))))
                if entry in disposal_costs:
                    operations[-1]['costs']=disposal_costs[entry]
        if exists(db,'investment_fund_debits'):
            from investment_application_assets import CASH_KINDS
            terms=exists(db,'investment_receipt_terms')
            receipt_field="json_extract(t.terms,'$.debit_kind')" if terms else 'NULL'
            receipt_join='LEFT JOIN investment_receipt_terms t USING(account,asset,day)' if terms else ''
            file_field="json_extract(t.terms,'$.attachment_id')" if terms else 'NULL'
            file_cases=[f'WHEN EXISTS (SELECT 1 FROM {table} f WHERE f.id={file_field} AND f.deleted=0) THEN {file_field}'
                        for table in ('attachments','investment_purchase_receipts') if terms and exists(db,table)]
            visible_file=('CASE '+' '.join(file_cases)+' END') if file_cases else 'NULL'
            for day,name,cents,settlement,state,deleted,debit_kind,entry,identity,kind,file_id,quantity,holder in db.execute(f'''
                SELECT p.day,a.name,p.invested_cents,p.settlement_day,e.state,e.deleted,{receipt_field},d.entry_id,p.asset,a.kind,{visible_file},
                    (SELECT q.quantity FROM investment_positions q WHERE q.account=p.account AND q.asset=p.asset AND q.day=p.day),p.account
                FROM investment_fund_applications p JOIN investment_fund_debits d USING(account,asset,day)
                JOIN investment_assets a ON a.id=p.asset JOIN lifecycle_entries e ON e.id=d.entry_id
                {receipt_join}
                WHERE p.day BETWEEN ? AND ? AND (? IS NULL OR p.account=?)
                ORDER BY p.day,p.asset''',args):
                if asset is not None and identity!=asset:
                    continue
                name = asset_display_name(kind,name)
                label=CASH_KINDS.get(debit_kind,'Aplicação')
                label+=' · estorno concluído' if entry in reversed_entries else (
                    ' · débito excluído' if deleted else ' · liquidação prevista' if state==1 else '')
                cash_only=debit_kind in ('margin','adjustment','fees')
                operations.append(dict(day=day,label=label,name=name,cents=-cents,settlement=settlement,
                                       entry_id=str(entry),reversed=entry in reversed_entries,account=holder,
                                       quantity=None if cash_only else quantity,
                                       delta=None if cash_only or entry in reversed_entries or quantity is None else abs(float(quantity))))
                if file_id and not deleted:
                    operations[-1]['attachment_id']=file_id
        if exists(db,'investment_notes'):
            from investment_note_actions import active_note
            active = active_note(db)
            if asset is not None:
                from investment_valuation import registered_securities, match_security
                identifiers=registered_securities(db)
            merged={}
            for ident,num,day,raw,is_active,holder,settlement in db.execute(f"SELECT id,number,trading_day,trades_json,{active},account_id,{'settlement_day' if any(c[1]=='settlement_day' for c in db.execute('PRAGMA table_info(investment_notes)')) else 'trading_day'} FROM investment_notes WHERE trading_day BETWEEN ? AND ? AND (? IS NULL OR account_id=?) ORDER BY trading_day,id",args):
                for trade in json.loads(raw):
                    if asset is not None:
                        matched=match_security(trade,identifiers)
                        if matched is None or matched[0]!=asset:
                            continue
                    if asset is not None and trade.get('day_trade_quantity'):
                        from investment_notes import classified_trades
                        groups=classified_trades([trade])
                        legs=[(part,kind) for kind in ('day_trade','regular') for part in groups[kind]]
                    else:
                        legs=[(trade,'regular')]
                    for leg,kind in legs:
                        buy=leg['side']=='C'
                        label='Compra' if buy else 'Venda'
                        if kind=='day_trade':
                            label+=' · Day trade'
                        if not is_active:
                            label+=' estornada'
                        amount=leg.get('quantity')
                        # r66: execuções do mesmo ativo e operação na mesma nota aparecem como um lançamento só
                        # (quantidade somada e valor total; o preço médio sai de valor/quantidade). Os dados gravados não mudam.
                        merge_key=(ident,label,leg['security'])
                        same=merged.get(merge_key)
                        if same is not None and amount is not None and same['quantity'] is not None:
                            from decimal import Decimal as _D
                            same['quantity']=str(_D(str(same['quantity']))+_D(str(amount)))
                            same['cents']+=leg['gross_cents']*(-1 if buy else 1)
                            same['fee_cents']+=leg.get('fee_cents',0)
                            if same['delta'] is not None:same['delta']+=(1 if buy else -1)*abs(float(amount))
                            same['executions']=same.get('executions',1)+1
                            continue
                        operations.append(dict(note=ident,number=num,day=day,settlement=settlement,label=label,account=holder,
                            name=leg['security'],quantity=amount,fee_cents=leg.get('fee_cents',0),
                            cents=leg['gross_cents']*(-1 if buy else 1),
                            delta=None if not is_active or amount is None else (1 if buy else -1)*abs(float(amount))))
                        merged[merge_key]=operations[-1]
        if asset is not None:
            # 07/12/2026: extrato de quantidade. O saldo vem dos mesmos eventos da Carteira
            # (posições informadas, aplicações, notas, resgates e eventos corporativos).
            from bisect import bisect_right
            from decimal import Decimal
            from investment_valuation import position_events
            holdings,closing={},{}
            for event in position_events(db,last.isoformat(),account,asset)[0]:
                day,rank,holder,_,units=event[:5]
                units=Decimal(str(units))
                previous=holdings.get(holder,Decimal(0))
                holdings[holder]=units if rank==1 else previous+units
                closing[day]=sum(holdings.values(),Decimal(0))
                if rank==1 and day>=first.isoformat():
                    operations.append(dict(day=day,label='Posição informada',name='',quantity=str(units),account=holder,
                                           cents=None,snapshot=True,unpriced_adjustment=units!=previous,delta=None))
            days=sorted(closing)
            for row in operations:
                index=bisect_right(days,row['day'])
                row['balance_day']=float(closing[days[index-1]]) if index else 0.0
        # 1.0089 r11 (P_LOTE15_13): 📎 também nas vendas/resgates e proventos com comprovante no lançamento.
        _attach_entry_receipts(db,operations)
        operations.sort(key=lambda r:r['day'],reverse=True)
        from investment_nicknames import rename_rows  # 1.0089 r7: apelido no histórico
        rename_rows(db,operations)
        unpriced_transfer = False
        if asset is not None and account is not None and exists(db,'investment_corporate_events'):
            # The portfolio's units moved internally, but a single account has an
            # additional inflow/outflow whose market value at transfer was not recorded.
            unpriced_transfer = db.execute('''SELECT 1 FROM investment_corporate_events
                WHERE event_type='transfer' AND asset=? AND day<=? AND (account=? OR target_account=?)
                LIMIT 1''',(asset,last.isoformat(),account,account)).fetchone() is not None
        return {'operations':operations,'as_of':last.isoformat(),'unpriced_transfer':unpriced_transfer}
    if section=='ir':
        notes=[]
        if exists(db,'investment_notes'):
            from investment_note_actions import active_note
            active = active_note(db,'n.id')
            dt=exists(db,'investment_note_day_trade_irrf')
            proj='coalesce(d.cents,0)' if dt else '0'
            join='LEFT JOIN investment_note_day_trade_irrf d ON d.note_id=n.id' if dt else ''
            for ident,num,day,cost,ret,day_ret,trades in db.execute(f"""SELECT n.id,n.number,n.trading_day,n.fees_cents,n.withholding_cents,{proj},n.trades_json
                FROM investment_notes n {join} WHERE {active} AND n.trading_day BETWEEN ? AND ? AND (? IS NULL OR n.account_id=?) ORDER BY n.trading_day,n.id""",args):
                trades=json.loads(trades)
                notes.append(dict(id=ident,number=num,day=day,fees=cost,regular=ret-day_ret,day_trade=day_ret,
                    buys=sum(t['gross_cents'] for t in trades if t['side']=='C'),sales=sum(t['gross_cents'] for t in trades if t['side']=='V')))
        from investment_payouts import list_rows
        confirmed=list_rows(db,first.isoformat(),last.isoformat(),account,by_payment=True)
        return {'notes':notes,'payouts':payouts+[row for row in confirmed if row['status']=='recebido']}
    candidates=[]
    if exists(db,'movements'):
        exclusion='AND NOT EXISTS (SELECT 1 FROM investment_payout_links l WHERE l.movement=m.id)' if linked else ''
        for table in ('investment_disposals','investment_payouts','investment_note_settlements'):
            if exists(db,table):
                exclusion+=f''' AND NOT EXISTS (SELECT 1 FROM {table} d
                    JOIN lifecycle_entries e ON e.id=d.entry_id WHERE e.movement_id=m.id)'''
        for row in db.execute(f"""SELECT m.id,m.account_id,m.day,m.cents,m.description FROM movements m
              WHERE m.deleted=0 AND m.cents>0 AND m.transfer_id IS NULL AND m.day BETWEEN ? AND ? AND (? IS NULL OR m.account_id=?)
              {exclusion} ORDER BY m.day DESC,m.id DESC""",args):
            item=dict(zip(('movement','account','day','cents','memo'),row))
            item['suggested']=bool(enabled and PAYOUT.search(row[-1] or ''))
            candidates.append(item)
    from investment_payouts import list_rows
    month_end=first.replace(day=monthrange(first.year,first.month)[1])
    registered=list_rows(db,first.isoformat(),month_end.isoformat(),account,by_payment=True)
    return dict(payouts=payouts,registered_payouts=registered,credits=candidates,enabled=enabled)


def _attach_entry_receipts(db, operations):
    """Preenche attachment_id das linhas com entry_id (comprovante comum do lançamento ou do previsto)."""
    wanted=[int(r['entry_id']) for r in operations if r.get('entry_id') and not r.get('attachment_id') and str(r['entry_id']).isdigit()]
    if not wanted:
        return
    found={}
    names={n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('attachments','investment_purchase_receipts')")}
    for start in range(0,len(wanted),400):
        chunk=wanted[start:start+400];marks=','.join('?'*len(chunk))
        if 'attachments' in names:
            for entry,ident in db.execute(f"""SELECT e.id,(SELECT f.id FROM attachments f WHERE f.deleted=0 AND
                    ((e.movement_id IS NOT NULL AND f.movement_id=e.movement_id) OR (e.transfer_id IS NOT NULL AND f.transfer_id=e.transfer_id))
                    ORDER BY f.created_at LIMIT 1) FROM lifecycle_entries e WHERE e.id IN ({marks})""",chunk):
                if ident:found[entry]=ident
        if 'investment_purchase_receipts' in names:
            for entry,ident in db.execute(f'SELECT entry_id,id FROM investment_purchase_receipts WHERE deleted=0 AND entry_id IN ({marks})',chunk):
                found.setdefault(entry,ident)
    for row in operations:
        ident=found.get(int(row['entry_id'])) if row.get('entry_id') and str(row['entry_id']).isdigit() else None
        if ident and not row.get('attachment_id'):
            row['attachment_id']=ident
