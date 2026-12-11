"""Conferência experimental em memória de notas já lidas; não grava lançamentos."""
import copy,hashlib,hmac,json,re
from decimal import Decimal,InvalidOperation,ROUND_HALF_UP
from zipfile import BadZipFile
from daytrade_multinota import propose
from investment_notes import classified_trades

def confer(notes,token,workspace,catalogue):
    # Recebe somente notas preparadas e validadas pelo servidor, não objetos do navegador.
    if not isinstance(notes,list) or not notes or len(notes)>50:raise ValueError('Confira a quantidade de notas.')
    groups=[];unresolved=[];cached={}
    for note in notes:
        if not isinstance(note.get('document_sha256'),str) or not re.fullmatch('[0-9a-f]{64}',note['document_sha256']):raise ValueError('Origem do documento não conferida.')
        if type(note.get('difference_cents')) is not int or (note['difference_cents'] and (note['broker']!='XP' or abs(note['difference_cents'])>=100)):raise ValueError('A nota possui diferença financeira.')
        applied=note.get('review',{}).get('applied')
        if type(applied) is not int or applied<0 or type(note.get('reported_net_cents')) is not int or not note.get('trades'):raise ValueError('Nota ainda não conferida.')
        rounded_lines={tuple(line) for line in note.get('rounded_average_lines',())} if note['broker']=='XP' else set()
        for t in note['trades']:
            if t.get('market') not in ('vista','fracionario','opcao de compra','opcao de venda'):raise ValueError('Mercado exige conferência própria.')
            if t.get('side') not in ('C','V') or type(t.get('quantity')) is not int or t['quantity']<=0 or type(t.get('gross_cents')) is not int or type(t.get('fee_cents')) is not int or t['fee_cents']<0:raise ValueError('Operação inválida.')
            try:value=(Decimal(t['unit_price'])*t['quantity']*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP)
            except (InvalidOperation,TypeError,KeyError):raise ValueError('Preço ilegível.') from None
            if not value.is_finite():
                raise ValueError('Preço ilegível.')
            if value!=t['gross_cents']:
                price=Decimal(t['unit_price'])
                exact=price*t['quantity']*100
                half_step=Decimal('0.5').scaleb(price.as_tuple().exponent)*t['quantity']*100
                if ((t.get('page'),t.get('line')) not in rounded_lines or t['quantity']<2
                        or not exact-half_step<=t['gross_cents']<exact+half_step):
                    raise ValueError('Quantidade e preço divergem do valor da operação.')
        gross=sum(t['gross_cents']*(-1 if t['side']=='C' else 1) for t in note['trades'])
        fees=sum(t['fee_cents'] for t in note['trades'])
        if gross-fees-applied+note['difference_cents']!=note['reported_net_cents']:raise ValueError('Operações e despesas não fecham com o líquido.')
        trades=[]
        for t in note['trades']:
            instrument=t.get('instrument') or {};ticker=instrument.get('ticker') if instrument.get('source')=='COTAHIST' else None
            day=note['trading_day']
            if day not in cached:
                try:cached[day]=catalogue(day)
                except (OSError,ValueError,EOFError,BadZipFile):raise ValueError('Cadastro da B3 indisponível para o pregão; tente novamente.') from None
            row=cached[day].get(ticker) if ticker else None
            valid=bool(row and len(row) in (4,5,7) and row[3]=='COTAHIST')
            if valid and t.get('option_month'):
                from datetime import date
                valid=(len(row)==7 and row[4]=='Opção' and row[5]==t['market'].removeprefix('opcao de ')
                       and date.fromisoformat(row[6])>=date.fromisoformat(day)
                       and date.fromisoformat(row[6]).strftime('%m/%y')==t['option_month'] and row[2]==instrument.get('underlying_isin'))
            elif valid:valid=len(row)<6 and row[2]==instrument.get('isin')
            if not valid:ticker=None;unresolved.append((note['id'],t.get('security','')))
            trades.append(dict(market=t['market'],ticker=ticker,side=t['side'],quantity=t['quantity'],unit_price=t['unit_price'],option_month=t.get('option_month')))
        groups.append(dict(id=note['id'],account_id=note['account_id'],broker=note['broker'],trading_day=note['trading_day'],trades=trades))
    if unresolved:raise ValueError('Há ativos sem identificação oficial; confira-os antes de associar.')
    proposed=propose(groups);result=[]
    for note in notes:
        trades=copy.deepcopy(note['trades'])
        for index,t in enumerate(trades):
            qty=proposed['day_trade_quantities'].get((note['id'],index),0)
            t['day_trade_quantity']=qty;t['regular_quantity']=t['quantity']-qty
        result.append(dict(note_id=note['id'],number=note.get('number'),account_id=note['account_id'],broker=note['broker'],trading_day=note['trading_day'],document_sha256=note['document_sha256'],reported_net_cents=note['reported_net_cents'],difference_cents=note['difference_cents'],trades=trades,groups=classified_trades(trades)))
    evidence=dict(notes=result,pending_confirmation=proposed['pending_confirmation'])
    payload=json.dumps([workspace,evidence],sort_keys=True,ensure_ascii=False,separators=(',',':'))
    return dict(**evidence,signature=hmac.new(token.encode(),payload.encode(),hashlib.sha256).hexdigest())
