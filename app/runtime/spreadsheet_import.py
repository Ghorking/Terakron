"""Adaptador de planilhas de lançamentos; não grava dados nem cria cadastros."""
import re
import json
from hashlib import sha256
from finance_validation import FinanceValidationError, POSITIVE_AMOUNT
from decimal import Decimal,InvalidOperation,ROUND_HALF_UP
from unicodedata import normalize, combining
from interchange_states import day as parse_import_day


class SpreadsheetImport:
    IDENTIFIER_PREFIX = 'externo:'
    INVALID_AMOUNT = 'Informe um valor numérico válido. O importador arredonda as casas excedentes para centavos.'
    # Fingerprint of the historical export namespace, matched exactly for old backups.
    LEGACY_NAMESPACE_HASH = '45454f4ea0799891f0c0018e69a9278a6844fa93cd6daf7da7c041fb7ff20f5e'
    LEGACY_NAMESPACE_LENGTH = 3

    @classmethod
    def is_legacy_namespace(cls, namespace):
        return (isinstance(namespace, str) and len(namespace) == cls.LEGACY_NAMESPACE_LENGTH
                and sha256(namespace.encode('utf-8')).hexdigest() == cls.LEGACY_NAMESPACE_HASH)

    @classmethod
    def export_layout(cls, layout):
        return 'spreadsheet' if cls.is_legacy_namespace(layout) else layout

    @classmethod
    def canonical_identifier(cls, identifier):
        if not identifier:
            return identifier
        namespace, separator, suffix = identifier.partition(':')
        if separator and cls.is_legacy_namespace(namespace):
            return cls.IDENTIFIER_PREFIX + suffix
        return identifier

    @classmethod
    def identifiers_for_source(cls, db, source, candidates=None):
        from import_record_state import active_sql
        active = active_sql(db, 'import_records')
        if candidates is None:
            rows = db.execute(f'SELECT external_id FROM import_records WHERE source=? AND external_id IS NOT NULL AND {active}', (source,))
            return {cls.canonical_identifier(identifier) for identifier, in rows}
        candidates = set(filter(None, candidates))
        if not candidates:
            return set()
        known = {identifier for identifier, in db.execute(f'''
            SELECT external_id FROM import_records
            WHERE source=? AND external_id IN (SELECT value FROM json_each(?)) AND {active}
        ''', (source, json.dumps(sorted(candidates))))}
        legacy_candidates = {value[len(cls.IDENTIFIER_PREFIX):] for value in candidates-known
                             if value.startswith(cls.IDENTIFIER_PREFIX)}
        if legacy_candidates:
            cls.register_identifier_function(db)
            known.update(value for value, in db.execute(f'''
                SELECT canonical_import_id(external_id) FROM import_records
                WHERE source=? AND external_id IS NOT NULL AND substr(external_id,4,1)=':'
                  AND substr(external_id,5) IN (SELECT value FROM json_each(?))
                  AND canonical_import_id(external_id)<>external_id
                  AND {active}
            ''', (source,json.dumps(sorted(legacy_candidates)))))
        return known

    @classmethod
    def register_identifier_function(cls, db):
        db.create_function('canonical_import_id', 1, cls.canonical_identifier, deterministic=True)

    @classmethod
    def migrate_identifiers(cls, db, source=None):
        # Retain both audit rows when the two spellings already coexist.
        cls.register_identifier_function(db)
        statement = '''UPDATE import_records AS old
            SET external_id=canonical_import_id(old.external_id)
            WHERE substr(old.external_id,4,1)=':'
              AND canonical_import_id(old.external_id)<>old.external_id
              AND NOT EXISTS (SELECT 1 FROM import_records AS canonical
                WHERE canonical.source=old.source
                  AND canonical.external_id=canonical_import_id(old.external_id))'''
        if source is None:
            db.execute(statement)
        else:
            db.execute(statement + ' AND old.source=?', (source,))

    HEADERS=('Tipo','Status','Data prevista','Data efetiva','Venc. Fatura','Valor previsto','Valor efetivo','Descrição','Categoria','Subcategoria','Conta','Conta transferência','Centro','Contato','CPF/CNPJ','Razão social','Forma','Projeto','N. Documento','Observações','Data competência','ID Único','Tags','Cartão','Repetição','Meta de Economia','Data de criação')

    ENTRY_HEADERS=('Data','Descrição','Tipo','Valor','Conta','Cartão','Titular','Status','Categoria','Subcategoria','Contato','Forma','Conta transferência','Venc. Fatura','ID Único')
    ACCEPTED_ENTRY_HEADERS=ENTRY_HEADERS+('Parcelas','Parcela inicial','Data prevista','Mês da fatura')

    @classmethod
    def entry_header_names(cls,names):
        def folded(name):
            return ''.join(char for char in normalize('NFD',name) if not combining(char))
        aliases={folded(title.casefold()): title.casefold() for title in cls.ACCEPTED_ENTRY_HEADERS}
        return [aliases.get(folded(name),name) for name in names]

    @classmethod
    def is_entry_sheet(cls,names):
        if not {'descrição','cartão','status','data prevista','mes da fatura','mês da fatura'} & set(names):
            return False
        keys=set(cls.entry_header_names(names))
        return (len(keys)==len(names) and {'data','descrição','tipo','valor'}<=keys
                and keys<={h.casefold() for h in cls.ACCEPTED_ENTRY_HEADERS})

    MODEL_HEADERS=('', 'Data','Valor','Descrição','Conta','Conta transferência','Cartão','Categoria','Subcategoria','Contato','Centro','Projeto','Forma','N. Documento','Observações','Data Competência','Tags')

    @classmethod
    def is_model(cls,names):
        return tuple(cls.normalize_headers(names))==tuple(h.casefold() for h in cls.MODEL_HEADERS)

    @classmethod
    def normalize_headers(cls,names):
        if cls.is_entry_sheet(names):
            return cls.entry_header_names(names)
        result=['conta transferência' if name=='conta investimentos' else name for name in names]
        if len(result)==len(cls.MODEL_HEADERS) and (not result[0] or result[0].startswith('observações:')):result[0]=''
        return result

    @classmethod
    def recognizes(cls,names):
        normalized=tuple(cls.normalize_headers(names))
        expected=tuple(h.casefold() for h in cls.HEADERS)
        # Colunas opcionais podem faltar; nunca adivinhar cabeçalhos bancários.
        return cls.is_entry_sheet(names) or cls.is_model(names) or (len(normalized)==len(set(normalized)) and
            set(normalized)<=set(expected) and {'tipo','data prevista','valor previsto','conta'}<=set(normalized))

    @staticmethod
    def numeric_cell_amount(value):
        # Excel stores numeric cells as doubles even when the cell shows two decimals.
        number = Decimal(str(value))
        if not number.is_finite() or number.adjusted() > 8:
            return value, False
        rounded = number.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
        return format(rounded, '.2f'), rounded != number

    @classmethod
    def amount(cls,value):
        if isinstance(value,str):
            value=value.strip()
        if isinstance(value,bool) or value in (None,''):raise FinanceValidationError(cls.INVALID_AMOUNT, field='amount')
        text=str(value)
        if ',' in text:
            if not re.fullmatch(r'[+-]?(?:[0-9]+|[1-9][0-9]{0,2}(?:\.[0-9]{3})+),[0-9]+',text):
                raise FinanceValidationError(cls.INVALID_AMOUNT, field='amount')
            text=text.replace('.','').replace(',','.')
        if not re.fullmatch(r'[+-]?[0-9]+(?:\.[0-9]+)?',text):
            raise FinanceValidationError(cls.INVALID_AMOUNT, field='amount')
        number=Decimal(text)
        if number.adjusted()>8:raise FinanceValidationError(cls.INVALID_AMOUNT, field='amount')
        number=number.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        if not number:
            raise FinanceValidationError(POSITIVE_AMOUNT, field='amount')
        return number

    @classmethod
    def adapt_model(cls,raw,*,invert_sign=False):
        result=dict(data=raw.get('data'),valor=raw.get('valor'),conta_destino=raw.get('conta transferência'),descricao=raw.get('descrição'),conta=raw.get('conta'),cartao=raw.get('cartão'),
                    categoria=raw.get('categoria'),subcategoria=raw.get('subcategoria'),pessoa=raw.get('contato'),meio=raw.get('forma'),
                    estado='previsto',registro='planejado',_sheet_model=True)
        notices=['Modelo Planilha com histórico: Conta identifica banco/cartão; Cartão identifica o portador. Confira natureza, sinais e fatura antes de importar.']
        notices.append('campo Status ausente; assumido Previsto, sem realização automática.')
        other=str(raw.get('conta transferência') or '').strip()
        if other:
            result['tipo']='transferencia'
        try:
            raw_value=raw.get('valor')
            if isinstance(raw_value,str):
                raw_value=re.sub(r'^([+\-−]?)\s*R\$\s*',lambda match:match[1].replace('−','-'),raw_value.strip(),flags=re.I)
            value=cls.amount(raw_value)
            notices.append('Sinal do arquivo: '+('negativo (saída).' if value<0 else 'positivo (entrada).'))
            if invert_sign:
                value=-value
                notices.append('Inversão aplicada na prévia: '+('saída.' if value<0 else 'entrada.'))
            result['tipo']='transferencia' if other else 'expense' if value<0 else 'income'
            result['tipo']={'expense':'despesa','income':'receita'}.get(result['tipo'],result['tipo'])
            if other:
                if value>0:result.update(conta=other,conta_destino=raw.get('conta'))
                else:result['conta_destino']=other
            result['valor']=format(abs(value),'.2f')
        except (ValueError,InvalidOperation) as exc:
            result['_sheet_error']=str(exc)
            if isinstance(exc, FinanceValidationError):
                result['_sheet_error_field']=exc.field
        if any(raw.get(k) not in (None,'') for k in ('centro','projeto','n. documento','observações','data competência','tags')):
            notices.append('Campos complementares sem destino no aplicativo permanecem no arquivo original; não serão gravados silenciosamente.')
        result['_sheet_notices']=notices
        return result

    @classmethod
    def adapt(cls,raw,*,invert_sign=False):
        if cls.is_entry_sheet(raw.keys()):
            bank=str(raw.get('conta') or '').strip()
            card=str(raw.get('cartão') or '').strip()
            holder=str(raw.get('titular') or '').strip()
            legacy=dict(raw)
            legacy.update({'data prevista':raw['data'],'valor previsto':raw['valor'],'conta':card or bank,'cartão':holder})
            del legacy['data'],legacy['valor']
            result=cls.adapt(legacy)
            result['_entry_destination']='card' if card else 'bank' if bank else 'default'
            result['_entry_ambiguous']=bool(bank and card)
            if result['_entry_ambiguous']:
                result['conta']=''
                result['_sheet_notices'].append(
                    f'O arquivo informa Conta “{bank[:80]}” e Cartão “{card[:80]}”. Selecione o destino correto.')
            result.pop('_sheet_positive_expense',None)
            result['data_prevista']=raw.get('data prevista') or ''
            if result['registro']=='planejado' and result['data_prevista']:
                result['data']=result['data_prevista']
            result['parcelas']=raw.get('parcelas')
            result['parcela_inicial']=raw.get('parcela inicial')
            due = raw.get('venc. fatura')
            month=raw.get('mês da fatura')
            if (card or not bank) and (due not in (None,'') or month not in (None,'')):
                try:
                    due_month = parse_import_day(due, 'o vencimento da fatura', required=True)[:7] if due not in (None,'') else ''
                    stated = cls.invoice_month(month)
                    if stated and due_month and stated!=due_month:
                        raise ValueError('Competências divergentes.')
                    result['mes_fatura'] = stated or due_month
                except ValueError:
                    result['_entry_invoice_due_invalid'] = True
            return result
        if 'data' in raw and 'valor' in raw and 'tipo' not in raw:return cls.adapt_model(raw,invert_sign=invert_sign)
        notice=['confira conta(s), datas, valores e situação antes de importar.']
        result={'_spreadsheet_export':True}
        def optional(key):
            value=raw.get(key)
            return '' if str(value or '').strip().casefold() in ('','sem contato','sem forma pagto.','sem projeto') else value
        result.update(tipo=raw.get('tipo'),conta=raw.get('conta'),conta_destino=raw.get('conta transferência'),descricao=raw.get('descrição'),
                      categoria=raw.get('categoria'),subcategoria=raw.get('subcategoria'),pessoa=optional('contato'),meio=optional('forma'))
        result['cartao']=optional('cartão')
        result['parcelas']='1'
        result['id_externo']='externo:'+str(raw['id único']) if raw.get('id único') not in (None,'') else ''
        exported_purchase=str(raw.get('id único') or '').startswith('terakron-cartao:')
        repetition=str(raw.get('repetição') or '').strip().casefold()
        due=raw.get('venc. fatura')
        if exported_purchase or (result['cartao'] and due not in (None,'')):
            try:
                result['mes_fatura']=parse_import_day(due,'o vencimento da fatura',required=True)[:7]
            except ValueError:
                result['_entry_invoice_due_invalid']=True
        if exported_purchase:
            if re.fullmatch(r'[1-9][0-9]{0,3}/[1-9][0-9]{0,3}',repetition):
                number,total=map(int,repetition.split('/'))
                if 1<=number<=total<=1200 and total>1:
                    result['_native_installment_label']=repetition
        state=' '.join(str(raw.get('status') or '').casefold().split())
        state={
            'realizado':'confirmado',
            'confirmado · realizado':'confirmado',
            'realizado · confirmado':'confirmado',
            'conciliado · realizado':'conciliado',
            'conciliado · exige conferência':'conciliado',
            'previsto · não realizado':'previsto',
            'a definir · não realizado':'a_definir',
        }.get(state,state)
        if state not in ('confirmado','conciliado','confirmado · previsto','previsto','a definir','a_definir'):
            state='previsto'
            notice.append('Status ausente, não reconhecido ou vazio; assumido Previsto, sem realização automática. Confira a situação na prévia.')
        actual=state in ('confirmado','conciliado')
        canonical = {'confirmado · previsto':'confirmado','a definir':'a_definir','a_definir':'a_definir'}
        result.update(data=raw.get('data efetiva') if actual else raw.get('data prevista'),
                      data_prevista=raw.get('data prevista'),estado='confirmado' if actual else canonical.get(state,'previsto'),
                      registro='realizado' if actual else 'planejado')
        result['valor']=raw.get('valor efetivo') if actual else raw.get('valor previsto')
        if actual:
            if result['data'] in (None,''):
                result['data']=raw.get('data prevista')
                notice.append('data efetiva não informada; usada a Data prevista. Confira antes de importar.')
            if result['valor'] in (None,''):
                result['valor']=raw.get('valor previsto')
                notice.append('valor efetivo não informado; usado o Valor previsto. Confira antes de importar.')
        try:
            value=cls.amount(result['valor']);kind=str(result['tipo'] or '').strip().casefold()
            kind={'crédito':'receita','credito':'receita','débito':'despesa','debito':'despesa'}.get(kind,kind)
            result['tipo']=kind
            if kind=='despesa' and str(raw.get('id único') or '').startswith(('terakron-estorno:', 'terakron-credito:')):
                result['_sheet_positive_expense']=True
                result['_sheet_refund_due']=raw.get('venc. fatura')
            if kind not in ('receita','despesa','transferência','transferencia'):
                notice.append('Tipo não reconhecido. Escolha Receita, Despesa ou Transferência na revisão da linha; nenhuma natureza será presumida.')
            if kind=='receita' and value<0:raise ValueError('receita negativa exige revisão na origem.')
            if kind in ('transferência','transferencia'):
                other=raw.get('conta transferência')
                if not str(other or '').strip() or not str(raw.get('conta') or '').strip():raise ValueError('transferência exige Conta e Conta transferência na origem.')
                if value>0:result.update(conta=other,conta_destino=raw.get('conta'))
                else:result['conta_destino']=other
                notice.append('sinal determina a direção; positivo entra em Conta, negativo sai de Conta. Confira as duas contas e possíveis duplicatas.')
            result['valor']=format(abs(value),'.2f')
        except (ValueError,InvalidOperation) as exc:
            result['_sheet_error']=str(exc)
            if isinstance(exc, FinanceValidationError):
                result['_sheet_error_field']=exc.field
        if state=='conciliado':notice.append('O status Conciliado será importado como Confirmado/realizado, SEM conciliação: arquivo não informa data/prova de conferência. Concilie depois no app.')
        if any(raw.get(k) not in (None,'') for k in ('centro','cpf/cnpj','razão social','projeto','n. documento','observações','data competência','tags','meta de economia','data de criação')):
            notice.append('campos complementares sem correspondência não serão gravados; original preservado.')
        if result['cartao'] and repetition not in ('','único','unico') and not result.get('_native_installment_label'):
            notice.append('quantidade de parcelas ausente; esta linha será importada como uma parcela. Repetição não cria parcelas futuras automaticamente. Revise a quantidade se necessário.')
        if repetition not in ('','único','unico') and not result['cartao']:
            notice.append('repetição não cria série; somente esta linha será importada.')
        result['_sheet_notices']=notice
        return result

    @staticmethod
    def invoice_month(value):
        from datetime import date
        month = value.isoformat()[:7] if isinstance(value,date) else str(value or '').strip()
        # 1.0089 r22: vencimento completo (DD/MM/AAAA, padrão MDW 'Venc. Fatura') indica a fatura do mês.
        if full := re.fullmatch(r'[0-9]{1,2}/([0-9]{1,2})/([0-9]{4})', month):
            month = f'{full[2]}-{int(full[1]):02d}'
        if short := re.fullmatch(r'([0-9]{1,2})/([0-9]{2}|[0-9]{4})', month):
            number, year = short.groups()
            month = f'{year if len(year)==4 else "20"+year}-{int(number):02d}'
        if month and (not re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])',month) or month.startswith('0000')):
            raise FinanceValidationError('Informe um mês de fatura válido, como 03/26 ou 03/2026.',
                                         field='invoice_month',code='202')
        return month
