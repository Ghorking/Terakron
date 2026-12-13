"""Decisão pura de estorno; não grava e não movimenta contas."""
import hashlib
import json
import re
from datetime import date
from finance_validation import FinanceValidationError, INVALID_DATE
from account_dates import today_in_sao_paulo


def reversal_blocks_change(movement, transfer):
    """SQL for trusted column expressions; historical returns stay immutable."""
    return f"""EXISTS(SELECT 1 FROM reversals r
        WHERE r.movement_id={movement} OR r.transfer_id={transfer}
        OR ((r.original_movement_id={movement} OR r.original_transfer_id={transfer})
            AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id)))"""


class ReversalPolicy:
    @staticmethod
    def reference(value):
        if not isinstance(value,str) or not re.fullmatch(r'[mt]:[1-9][0-9]{0,18}',value) or int(value[2:])>9223372036854775807:
            raise ValueError('Escolha um lançamento realizado ou uma transferência completa.')
        return value[0],int(value[2:])

    @staticmethod
    def signature(original,used):
        body=json.dumps([original,used],ensure_ascii=True,sort_keys=True,separators=(',',':'))
        return hashlib.sha256(body.encode()).hexdigest()

    @classmethod
    def plan(cls,original,used,request,today=None):
        today=today or today_in_sao_paulo()
        if not isinstance(request,dict):raise ValueError('Dados do estorno inválidos.')
        cls.reference(original.get('reference'))
        if original.get('deleted') or original.get('is_reversal') or not original.get('realized'):
            raise ValueError('Escolha um realizado ativo que não seja outro estorno.')
        cents=original.get('cents');amount=request.get('cents')
        if type(cents) is not int or cents<=0 or type(used) is not int or not 0<=used<=cents:
            raise ValueError('Histórico de estornos inconsistente.')
        if request.get('signature')!=cls.signature(original,used):
            raise FinanceValidationError('O lançamento ou os estornos mudaram. Abra uma nova prévia do estorno.',code='203')
        if request.get('confirmed') is not True:raise ValueError('Confirme o estorno antes de gravar.')
        if type(amount) is not int or not 0<amount<=cents-used:
            raise FinanceValidationError('O valor deve ser positivo e não ultrapassar o restante estornável.',field='amount')
        try:
            day=date.fromisoformat(request.get('day',''));original_day=date.fromisoformat(original['day'])
        except (TypeError,ValueError,KeyError):raise FinanceValidationError(INVALID_DATE,field='day') from None
        if request['day']!=day.isoformat() or not original_day<=day<=today:
            raise FinanceValidationError('A data deve ser igual ou posterior à do lançamento original e não futura.',field='day')
        description=request.get('description',('Estorno: '+original['description'])[:160])
        if not isinstance(description,str) or not 1<=len(description.strip())<=160:
            raise FinanceValidationError('Informe uma descrição de até 160 caracteres.',field='description')
        reason=request.get('reason','')
        if not isinstance(reason,str) or len(reason.strip())>200:raise ValueError('Motivo inválido.')
        kind=original.get('kind')
        if kind not in ('income','expense','transfer'):raise ValueError('Natureza inválida.')
        aid=original.get('account_id');destination=original.get('destination_id')
        if type(aid) is not int or aid<=0:raise ValueError('Conta inválida.')
        if kind=='transfer' and (type(destination) is not int or destination<=0 or destination==aid):
            raise ValueError('Transferência inconsistente.')
        return dict(kind={'expense':'income','income':'expense','transfer':'transfer'}[kind],
                    account_id=destination if kind=='transfer' else aid,
                    destination_id=aid if kind=='transfer' else None,
                    cents=amount,day=day.isoformat(),description=description.strip(),reason=reason.strip(),
                    category_id=None,economic_category_id=original.get('category_id'),economic_kind=kind,
                    state=2,reconciled_day=None)
