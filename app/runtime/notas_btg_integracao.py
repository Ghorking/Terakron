"""Integração das notas SINACOR do BTG Pactual ao fluxo de notas."""
from dataclasses import asdict
from hashlib import sha256
import hmac,json,re
from datetime import datetime

import notas_btg_sinacor as btg

def header(page):
    lines=page.splitlines()
    if not any('btg pactual ctvm' in btg.fold(line) for line in lines[:10]):return None
    pos=next((i for i,line in enumerate(lines) if 'nota de corretagem' in btg.fold(line) and 'data pregao' in btg.fold(line)),None)
    if pos is None or pos+1>=len(lines):raise ValueError('Cabeçalho da nota não reconhecido.')
    m=re.search(r'(\d{4,15})\s+(\d{1,3})\s+(\d{2}/\d{2}/\d{4})',lines[pos+1])
    if not m:raise ValueError('Número, folha ou pregão ausente.')
    return (m[1],datetime.strptime(m[3],'%d/%m/%Y').date().isoformat()),int(m[2])

# C02: antes install() trocava funções de investment_notes e note_conference; agora esses módulos
# chamam groups/prepare/resolve abaixo, passando a função base.
def groups(pages, base, *, physical=False):
    if not pages or header(pages[0]) is None:return base(pages,physical=physical)
    output=[];seen=set()
    for index,page in enumerate(pages):
        h=header(page)
        if h is None:raise ValueError('Mistura de leiautes ou emissor não identificado.')
        key,n=h
        if not output or output[-1][0]!=key:
            if key in seen:raise ValueError('Folhas da nota não estão juntas.')
            output.append((key,[]));seen.add(key)
        if n!=len(output[-1][1])+1:raise ValueError('Sequência das folhas da nota incompleta.')
        output[-1][1].append(index if physical else page)
    return output

def prepare(pages,digest,account_id,token,workspace,base,*,review_day_trades):
    if header(pages[0]) is None:return base(pages,digest,account_id,token,workspace,review_day_trades=review_day_trades)
    from investment_notes import classified_trades, same_day_quantities as quantities
    from sinacor_cash_trades import CashNote,reconcile_cash_note
    parsed=btg.parse(pages);number,day=parsed['identity'];cash=CashNote('BTG Pactual',number,day,tuple(parsed['trades']))
    day_qty,ambiguous=quantities(cash)
    if any(day_qty) and not review_day_trades:raise ValueError('Confira as quantidades de day trade.')
    charges=sum(parsed['fees'].values());irrf=parsed['irrf'];gross=parsed['gross']
    recon=reconcile_cash_note(cash,fees_cents=charges,withholding_cents=0,reported_net_cents=gross-charges)
    trades=[dict(asdict(t),unit_price=str(t.unit_price),fee_cents=fee,day_trade_quantity=q,regular_quantity=t.quantity-q) for t,fee,q in zip(cash.trades,recon.fees_by_trade,day_qty)]
    result=dict(account_id=account_id,broker='BTG Pactual',number=number,trading_day=day,trades=trades,
         gross_cents=gross,calculated_net_cents=gross-charges,difference_cents=parsed['net']-(gross-charges),
         document_sha256=digest,printed_fees=parsed['fees'],printed_subtotals=parsed['subtotals'],settlement_day=parsed['settlement_day'],
         reported_net_cents=parsed['net'],fees_cents=charges,withholding_cents=irrf,btg_sinacor=True)
    if any(day_qty):result['trade_groups']=classified_trades(trades)
    if ambiguous:result['partial_day_trade']=ambiguous
    proof=json.dumps([workspace,result],ensure_ascii=False,sort_keys=True,separators=(',',':'))
    return dict(result,signature=hmac.new(token.encode(),proof.encode(),sha256).hexdigest())

def resolve(trade,records,choice,base):
    symbol=trade.get('security','').strip().upper()
    if trade.get('market')=='vista' and re.fullmatch(r'[A-Z][A-Z0-9]{3}\d{1,2}',symbol) and symbol in records:
        row=records[symbol]
        if len(row) in (4,5) and row[3]=='COTAHIST' and (not choice or choice.strip().upper()==symbol):
            return dict(ticker=symbol,issuer=row[0],species=row[1],isin=row[2],source=row[3],manual=bool(choice),category=row[4] if len(row)>4 else '')
    return base(trade,records,choice)
