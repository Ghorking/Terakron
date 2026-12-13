"""1.0089 r22 (P_IMPORT_SINAL_MDW_CARTAO_01): sugestões para planilhas no padrão MDW.

A coluna Tipo (Despesa/Receita ou D/C) indica o sentido do lançamento; Data efetiva e Valor
efetivo são a data e o valor quando a planilha não traz colunas Data/Valor reconhecidas.
Só preenche colunas que ficaram sem sugestão; nada é gravado e o usuário confirma na revisão.
"""
import re
import unicodedata


def _key(value):
    text = unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]', '', text)


def apply(headers, rows, meanings):
    from bank_report_import import CREDIT_MARKERS, DEBIT_MARKERS
    keys = [_key(h) for h in headers]
    for index, name in enumerate(keys):
        if meanings[index] or name not in ('tipo', 'tipodelancamento', 'natureza') or 'direcao' in meanings:
            continue
        values = [row[index] for row in rows[:40]
                  if index < len(row) and row[index] is not None and str(row[index]).strip()]
        if values and all(_key(v) in DEBIT_MARKERS + CREDIT_MARKERS for v in values):
            meanings[index] = 'direcao'
    for header, role in (('dataefetiva', 'data'), ('valorefetivo', 'valor')):
        if role in meanings or header not in keys or (role == 'valor' and {'debito', 'credito'} & set(meanings)):
            continue
        index = keys.index(header)
        if not meanings[index]:
            meanings[index] = role
    return meanings
