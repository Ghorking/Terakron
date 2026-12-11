"""Stable public error families shared by the web endpoints."""

from finance_validation import CARD_INACTIVE, CARD_NOT_REGISTERED, CHOOSE_CARD
from pathlib import PurePath
from secrets import token_hex
from traceback import extract_tb


def record_failure(logger, event, action, error, message):
    reference = token_hex(8)
    location = extract_tb(error.__traceback__)[-1]
    logger.error('%s reference=%s action=%s exception=%s location=%s:%d',
                 event, reference, action, type(error).__name__, PurePath(location.filename).name, location.lineno)
    return {'error': message, 'reference': reference}

PUBLIC_ERRORS = {
    '101': 'E-mail, apelido ou senha incorretos. Confira os dados e tente novamente.',
    '102': 'Sua sessão expirou ou foi encerrada. Entre novamente.',
    '103': 'Esta conta não tem acesso a esta operação. Confira sua sessão e a área selecionada.',
    '104': 'Muitas tentativas em pouco tempo. Aguarde antes de tentar novamente.',
    '105': 'Código inválido, expirado ou já utilizado. Solicite outro código quando disponível.',
    '201': 'Confira os dados informados para esta operação.',
    '202': 'Revise o campo indicado.',
    '203': 'O registro mudou ou a operação entra em conflito com seu estado atual. Atualize e confira novamente.',
    '204': 'Revise o formato do arquivo e as informações indicadas na importação.',
    '205': CHOOSE_CARD,
    '206': CARD_NOT_REGISTERED,
    '207': CARD_INACTIVE,
    '301': 'O recurso pedido não foi encontrado. Volte ao menu e abra a função novamente.',
    '302': 'O arquivo ou a solicitação excede o tamanho permitido.',
    '303': 'Esta página não aceita o tipo de solicitação enviado. Atualize e tente novamente pelo aplicativo.',
    '304': 'Formato da solicitação incompatível. Confira o formato esperado e tente novamente.',
    '901': 'Não foi possível concluir a operação nesta tentativa. Se o problema continuar, informe o código ao suporte.',
    '902': 'Não foi possível conectar ao TeraKron. Confira a rede e tente novamente.',
    '903': 'O serviço de e-mail está indisponível. Aguarde e tente novamente.',
}

STATUS_CODES = {400:'201', 401:'102', 403:'103', 404:'301', 405:'303',
                409:'203', 413:'302', 415:'304', 422:'202', 429:'104'}


def with_public_code(status, result, *, operation=None):
    """Keep API details such as field and reference and add a public code."""
    if not isinstance(result, dict) or 'error' not in result:
        return result
    number = int(status.split()[0])
    code = result.get('code') or STATUS_CODES.get(number, '901')
    message = result['error']
    if number == 401:
        if operation == 'login':
            code = '101'
        message = PUBLIC_ERRORS[code]
    elif number == 403 and operation in ('factor-confirm', 'factor-login', 'signup-verify', 'recovery-email-verify', 'recovery-code', 'email-confirm'):
        code = '105'
    elif number == 429:
        message = PUBLIC_ERRORS[code]
    elif number == 400 and code == '201':
        code = '202' if result.get('field') else '204' if operation == 'import' else code
    if message in ('Acesso indisponível.', 'Serviço temporariamente indisponível.', 'Requisição inválida.', 'Recurso indisponível.'):
        message = PUBLIC_ERRORS[code]
    return {**result, 'code': code, 'error': message}
