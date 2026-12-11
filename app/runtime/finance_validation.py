"""User-facing validation for financial forms."""

from unicodedata import normalize

INVALID_DATE = 'Informe uma data válida no formato DD/MM/AAAA.'
FUTURE_REALIZED = 'A data deve ser hoje ou anterior.'
INVALID_AMOUNT = 'Informe um valor válido com até duas casas decimais.'
POSITIVE_AMOUNT = 'Informe um valor maior que zero.'
MISSING_DESTINATION = 'Conta de destino: selecione a outra conta da transferência.'
DIFFERENT_ACCOUNTS = 'Conta de origem e conta de destino devem ser diferentes.'
INVALID_INSTALLMENTS = 'Informe a quantidade total de parcelas entre 1 e 1200.'
INVALID_FIRST_INSTALLMENT = 'A parcela inicial deve estar entre 1 e a quantidade total de parcelas.'
CARD_NOT_REGISTERED = 'Cartão de crédito não cadastrado. Cadastre o cartão em Cadastros → Cadastro de cartões e tente novamente.'
CARD_INACTIVE = 'O cartão de crédito está inativo. Reative o cartão em Cadastros → Cadastro de cartões para continuar.'
CHOOSE_CARD = 'Selecione o cartão de crédito para registrar a compra na fatura.'


class FinanceValidationError(ValueError):
    def __init__(self, message, field=None, *, code=None):
        super().__init__(message)
        self.field = field
        self.code = code

    def response(self):
        result = {'error': str(self)}
        if self.field:
            result['field'] = self.field
        if self.code:
            result['code'] = self.code
        return result


def check_unique_name(rows, name, message, current_id=None):
    names = dict(rows)
    if names.get(current_id) == name:
        return
    key = normalize('NFC', name).casefold()
    if any(identity != current_id and normalize('NFC', existing).casefold() == key for identity,existing in names.items()):
        raise FinanceValidationError(message, field='name')


def card_destination_error(*, registered, active, field):
    if not registered:
        return FinanceValidationError(CARD_NOT_REGISTERED, field=field, code='206')
    if not active:
        return FinanceValidationError(CARD_INACTIVE, field=field, code='207')
    return FinanceValidationError(CHOOSE_CARD, field=field, code='205')
