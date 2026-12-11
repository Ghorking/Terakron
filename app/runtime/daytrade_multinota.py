"""Candidato isolado: propor associação sem modificar notas ou lançamentos."""
from collections import defaultdict


def propose(notes):
    groups=defaultdict(lambda:{'C':[],'V':[]})
    result={}
    seen=set()
    for note in notes:
        identity=note['id']
        if identity in seen:raise ValueError('Nota repetida na conferência.')
        seen.add(identity)
        for index,trade in enumerate(note['trades']):
            if trade['market'] not in ('vista','fracionario','opcao de compra','opcao de venda'):continue
            ticker=trade.get('ticker')
            if not ticker:continue
            quantity=trade['quantity'];side=trade['side']
            if type(quantity) is not int or quantity<=0 or side not in ('C','V'):raise ValueError('Operação inválida.')
            market='avista' if trade['market'] in ('vista','fracionario') else trade['market']
            key=(note['account_id'],note['broker'].casefold().strip(),note['trading_day'],market,ticker.upper(),trade.get('option_month'))
            groups[key][side].append((identity,index,quantity,str(trade.get('unit_price',''))))
            result[(identity,index)]=0
    ambiguous=[]
    for key,sides in groups.items():
        matched=min(sum(x[2] for x in sides['C']),sum(x[2] for x in sides['V']))
        if not matched:continue
        cross_note=len({x[0] for side in sides.values() for x in side})>1
        partial_multiple=any(sum(row[2] for row in rows)>matched and len(rows)>1 for rows in sides.values())
        if cross_note and partial_multiple:
            ambiguous.append({'key':key,'reason':'A ordem das execuções entre notas não está comprovada para distribuir a quantidade parcial.'})
        for side,rows in sides.items():
            rest=matched
            for note_id,index,quantity,price in rows:
                part=min(rest,quantity);result[(note_id,index)]=part;rest-=part
    return {'day_trade_quantities':result,'pending_confirmation':ambiguous}
