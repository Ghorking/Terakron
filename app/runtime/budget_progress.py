"""Read-only goal states derived from the existing budget report, in cents."""
from decimal import Decimal, ROUND_HALF_UP


def progress(kind, target, actual, *, attention_percent=80):
    if kind not in ('income','expense') or type(actual) is not int:
        raise ValueError('Dados de acompanhamento inválidos.')
    if target is not None and (type(target) is not int or target<0):
        raise ValueError('Meta inválida.')
    if type(attention_percent) is not int or not 1<=attention_percent<100:
        raise ValueError('Percentual de atenção inválido.')
    result=dict(kind=kind,target_cents=target,actual_cents=actual,percent=None,
                attention_percent=attention_percent,basis='registered_actual')
    if target is None:
        state='no_goal'
    elif target==0:
        # Zero is an explicit spending ceiling, not an absent setting.
        state='exceeded' if kind=='expense' and actual>0 else 'zero_goal'
    else:
        result['percent']=str((Decimal(actual)*100/Decimal(target)).quantize(Decimal('.1'),rounding=ROUND_HALF_UP))
        state=('exceeded' if actual>target else 'reached' if actual==target
               else 'near' if actual*100>=target*attention_percent else 'below')
    result['state']=state
    result['tone']=('warning' if kind=='expense' and state in ('near','reached','exceeded')
                    else 'positive' if kind=='income' and state in ('reached','exceeded') else 'neutral')
    return result


def annotate(report):
    """Annotate categories independently. Never sum parents with their children."""
    for root in report['rows']:
        for row in (root,*root.get('children',())):
            row['goal_progress']=progress(row['kind'],row['planned'],row['actual'])
    return report
