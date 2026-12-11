"""Filtros de apresentação sem alterar os saldos reais do extrato."""
from datetime import date


def filter_statement(statement,categories,start=None,end=None,category=None):
    try:
        start=date.fromisoformat(start).isoformat() if start else None
        end=date.fromisoformat(end).isoformat() if end else None
    except (ValueError,TypeError):
        raise ValueError('Informe datas válidas para o período.') from None
    if start and end and start>end:
        raise ValueError('A data inicial deve ser anterior ou igual à final.')
    ids=None
    if category and category!='none':
        try:
            cid=int(category)
        except (ValueError,TypeError):
            raise ValueError('Categoria inválida.') from None
        if not any(c['id']==cid for c in categories):
            raise ValueError('Categoria não encontrada.')
        ids={cid}|{c['id'] for c in categories if c['parent_id']==cid}
    all_rows=statement['rows']
    period=[r for r in all_rows if (not start or r['day']>=start) and (not end or r['day']<=end)]
    previous=sum(r['cents'] for r in all_rows if start and r['day']<start)
    summary=dict(previous=previous,income=0,expense=0,transfer_in=0,transfer_out=0,initial=0)
    day_end={}
    for row in period:
        day_end[row['day']]=row['balance']
        if row['opening']:
            summary['initial']+=row['cents']
        elif row.get('transfer_id'):
            summary['transfer_in' if row['cents']>0 else 'transfer_out']+=abs(row['cents'])
        else:
            summary['income' if row['cents']>0 else 'expense']+=abs(row['cents'])
    summary['final']=previous+sum(r['cents'] for r in period)
    if statement['pending']:
        summary['previous']=summary['final']=None
    visible=[]
    for row in period:
        if category:
            if row['opening'] or row.get('transfer_id'):
                continue
            if category=='none' and row.get('economic_category_id',row.get('category_id')) is not None:
                continue
            if ids is not None and row.get('economic_category_id',row.get('category_id')) not in ids:
                continue
        visible.append(dict(row))
    for i,row in enumerate(visible):
        row['closing']=i==len(visible)-1 or visible[i+1]['day']!=row['day']
        row['closing_balance']=day_end[row['day']]
    matched=[r for r in visible if not r['opening']]
    return dict(pending=statement['pending'],rows=visible,summary=summary,category_filtered=bool(category),matched_count=len(matched),matched_net=sum(r['cents'] for r in matched),start=start,end=end)
