"""Validate revisions to supported BM&F futures executions."""
from collections import Counter
from fractions import Fraction

EDITABLE_CONTRACTS = {'WIN': (20, Fraction(5)), 'WDO': (1000, Fraction(1, 2))}


def futures_edit_terms(trade):
    return EDITABLE_CONTRACTS.get(trade['security'][:-3])


def reconcile_futures_edits(note, originals):
    factors = {}
    for execution in originals:
        trade = note['trades'][execution-1]
        terms = futures_edit_terms(trade)
        if terms is None:
            raise ValueError('A edição está disponível para os contratos WIN e WDO.')
        factor, tick = terms
        if Fraction(trade['unit_price']) % tick:
            raise ValueError(f"{trade['security']}: confira a variação mínima do preço em pontos.")
        factors[trade['security'], trade['futures_expiry']] = factor
    balances = Counter()
    references = {}
    for execution, trade in enumerate(note['trades'], 1):
        key = (trade['security'], trade['futures_expiry'])
        if key not in factors:
            continue
        sign = 1 if trade['side']=='V' else -1
        balances[key] += sign*trade['quantity']
        original = originals.get(execution, trade)
        basis = Fraction(original['unit_price']) - Fraction(
            sign*original['futures_adjustment_cents'], original['quantity']*factors[key])
        if basis != references.setdefault(key, basis):
            raise ValueError(f'{key[0]}: o preço de referência do ajuste não pôde ser conferido no PDF.')
    if any(balances.values()):
        raise ValueError('As compras e vendas precisam fechar em quantidade para cada contrato e vencimento.')
    for execution in originals:
        trade = note['trades'][execution-1]
        key = (trade['security'], trade['futures_expiry'])
        sign = 1 if trade['side']=='V' else -1
        amount = sign*trade['quantity']*factors[key]*(Fraction(trade['unit_price'])-references[key])
        rounded = (abs(amount)+Fraction(1,2))//1
        trade.update(futures_adjustment_cents=rounded if amount>=0 else -rounded,gross_cents=rounded)
    adjustment = sum(trade['futures_adjustment_cents'] for trade in note['trades'])
    charges = note['fees_cents'] + note['bmf_projected_irrf_cents']
    if sum(trade['gross_cents'] for trade in note['trades'])+charges > 2**53-1:
        raise ValueError('O valor da nota BM&F excede o limite desta conferência.')
    note.update(gross_cents=adjustment,calculated_net_cents=adjustment-charges,
                difference_cents=note['reported_net_cents']-adjustment+charges)
