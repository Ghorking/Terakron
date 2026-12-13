"""Candidate same-origin beta access routes. A trusted HTTPS adapter is required."""

from public_errors import PUBLIC_ERRORS, record_failure, with_public_code
import json
import logging
import re

from beta_identity import AccessDenied,Passwords
from beta_password_reset import BetaPasswordReset
from beta_registration import RegistrationUnavailable, WorkspacePreparationFailed
from beta_writes import BalanceConfirmationRequired
from transactional_mail import MailUnavailable
from finance_validation import FinanceValidationError
from investment_records import IDENTIFIERS as ASSET_IDENTIFIERS


logger = logging.getLogger(__name__)


FORM_FIELDS = {
    'ticker': 'Código de negociação', 'isin': 'ISIN', 'cnpj': 'CNPJ do emissor ou fundo',
    'account_id': 'Conta', 'card_id': 'Cartão', 'destination_id': 'Conta de destino',
    'payment_account_id': 'Conta vinculada', 'description': 'Descrição', 'amount': 'Valor',
    'name': 'Nome', 'day': 'Data', 'purchased': 'Data da compra', 'expected_day': 'Data prevista',
    'initial_day': 'Data inicial', 'invoice_month': 'Mês da fatura', 'invoice_due': 'Vencimento da fatura',
    'kind': 'Natureza', 'state': 'Status', 'realize': 'Status', 'installments': 'Quantidade total de parcelas',
    'first_installment': 'Parcela inicial', 'member_id': 'Portador ou cartão virtual',
    'category_id': 'Categoria', 'contact_id': 'Contato', 'payment_method_id': 'Meio de pagamento',
    'closing_day': 'Dia de fechamento', 'due_day': 'Dia de vencimento', 'frequency': 'Periodicidade',
}

class EntryLimits:
    """Two global counters shared by workers through the encrypted identity DB."""

    def __init__(self, identity, *, register_per_minute=3, login_per_minute=30):
        self.identity = identity
        self.limits = {'register': register_per_minute, 'login': login_per_minute}
        if any(type(limit) is not int or limit < 1 for limit in self.limits.values()):
            raise ValueError('Limite de acesso inválido.')

    def admit(self, operation):
        limit = self.limits[operation]
        window = int(self.identity.clock()) // 60
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            row = db.execute('SELECT window,hits FROM beta_entry_limits WHERE operation=?', (operation,)).fetchone()
            if row and row[0] >= window:
                if row[1] >= limit:
                    return False
                db.execute('UPDATE beta_entry_limits SET hits=hits+1 WHERE operation=?', (operation,))
            else:
                db.execute('''INSERT INTO beta_entry_limits VALUES(?,?,1)
                              ON CONFLICT(operation) DO UPDATE SET window=excluded.window,hits=1''',
                           (operation, window))
        return True


class BetaAccessApp:
    ROUTES = {
        '/api/beta/register': ('register', {'email', 'password', 'accepted_notice', 'invite'}),
        '/api/beta/register-email': ('register-email', {'email','password','accepted_notice','invite','contact_email'}),
        '/api/beta/signup-request': ('signup-request', {'email','contact_email','accepted_notice'}),
        '/api/beta/signup-verify': ('signup-verify', {'flow','code'}),
        '/api/beta/signup-finish': ('signup-finish', {'flow','grant','password','confirmation'}),
        '/api/beta/release-notice': ('release-notice', set()),
        '/api/beta/profile': ('profile', set()),
        '/api/beta/support-create': ('support-create', {'subject','message','request_key'}),
        '/api/beta/support-queue': ('support-queue', {'cursor'}),
        '/api/beta/support-indicator': ('support-indicator', set()),
        '/api/beta/investment-access-status': ('investment-access-status', set()),
        '/api/beta/investment-access-lookup': ('investment-access-lookup', {'identifier'}),
        '/api/beta/investment-access-set': ('investment-access-set', {'user_id','enabled'}),
        '/api/beta/support-claim': ('support-claim', {'protocol'}),
        '/api/beta/support-status': ('support-status', {'protocol','status','expected_revision'}),
        '/api/beta/support-list': ('support-list', {'cursor'}),
        '/api/beta/closure-code': ('closure-code', set()),
        '/api/beta/closure-confirm': ('closure-confirm', {'code','accepted'}),
        '/api/beta/profile-save': ('profile-save',{'name','address','expected_revision'}),
        '/api/beta/login-review': ('login-review',set()),
        '/api/beta/login-decision': ('login-decision',{'request','decision'}),
        '/api/beta/login-exchange': ('login-exchange',{'ticket'}),
        '/api/beta/activity': ('activity',set()),
        '/api/beta/email-code': ('email-code', {'email','password'}),
        '/api/beta/email-confirm': ('email-confirm', {'code'}),
        '/api/beta/password-change': ('password-change',{'current_password','new_password','confirmation'}),
        '/api/beta/login': ('login', {'email', 'password'}),
        '/api/beta/factor-status': ('factor-status',set()),
        '/api/beta/factor-setup': ('factor-setup',{'password','method'}),
        '/api/beta/factor-disable': ('factor-disable',{'password'}),
        '/api/beta/factor-confirm': ('factor-confirm',{'flow','code','recovery'}),
        '/api/beta/factor-login': ('factor-login',{'challenge','code','recovery'}),
        '/api/beta/factor-trust-revoke': ('factor-trust-revoke',{'device_id'}),
        '/api/beta/recovery-code': ('recovery-code', {'email', 'code'}),
        '/api/beta/recovery-password': ('recovery-password', {'email', 'grant', 'password'}),
        '/api/beta/recovery-email-request': ('recovery-email-request',{'email'}),
        '/api/beta/recovery-email-verify': ('recovery-email-verify',{'email','temporary_password'}),
        '/api/beta/recovery-email-reset': ('recovery-email-reset',{'email','grant','password','confirmation'}),
        '/api/beta/logout': ('logout', set()),
    }

    def __init__(self, accounts, identity, registration, limits, writes=None, imports=None, email_verification=None,
                 temporary_owner=None, factors=None):
        self.accounts = accounts
        self.identity = identity
        self.registration = registration
        self.limits = limits
        self.writes = writes
        self.imports = imports
        self.email_verification=email_verification
        self.temporary_owner = temporary_owner
        self.factors=factors
        self.release_version = None

    @staticmethod
    def _unique(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise ValueError('Campo repetido.')
            result[name] = value
        return result

    @staticmethod
    def _read_body(stream, length):
        # Read no more than Content-Length, even if the WSGI stream returns partial chunks.
        first = stream.read(length)
        if not first or len(first) == length:
            return first
        data = bytearray(first)
        while len(data) < length:
            fragment = stream.read(length - len(data))
            if not fragment:
                break
            data.extend(fragment)
        return data

    @classmethod
    def _body(cls, env, fields, *, integer_fields=(), boolean_fields=(), list_fields=(), optional_ids=frozenset(),
              installment_credit=False, optional_strings=frozenset(), optional_objects=frozenset(),bulk_state=False,financial_form=False,
              receipt_upload=False):
        # C02: preferência de sugestões de investimento envia booleano (antes em notas_preferencia_proventos).
        if re.fullmatch(r'/api/workspaces/[0-9a-f-]{36}/invest-suggestions', env.get('PATH_INFO', '')):
            boolean_fields = (*boolean_fields, 'enabled')
        length = env.get('CONTENT_LENGTH', '')
        maximum = 3 * 1024 * 1024 if receipt_upload else 65536 if installment_credit or bulk_state else 16384 if 'items' in list_fields or 'registration_members' in optional_objects or {'subject','message'} <= fields else 4096
        if not re.fullmatch(r'[0-9]{1,20}', length) or int(length) == 0:
            raise FinanceValidationError('Nenhum conteúdo válido foi recebido. Atualize a página e tente novamente.', code='304')
        if int(length) > maximum:
            raise FinanceValidationError('A solicitação ultrapassa o tamanho permitido. Reduza o conteúdo e tente novamente.', code='302')
        stream = env.get('wsgi.input')
        if stream is None:
            raise ValueError('Corpo da requisição ausente.')
        raw = cls._read_body(stream, int(length))
        if len(raw) != int(length):
            raise FinanceValidationError('O envio chegou incompleto. Tente novamente.', code='304')
        try:
            body = json.loads(raw.decode('utf-8'), object_pairs_hook=cls._unique)
        except (ValueError, RecursionError):
            raise FinanceValidationError('O formato dos dados enviados é inválido. Atualize a página e tente novamente.', code='304') from None
        value_types = dict.fromkeys(integer_fields, int)
        value_types.update(dict.fromkeys(boolean_fields, bool))
        value_types.update(dict.fromkeys(list_fields, list))
        value_types.update(dict.fromkeys(optional_objects, dict))
        if installment_credit:
            value_types['allocations'] = list
        if type(body) is not dict or body.keys() - (fields | optional_ids | optional_strings | optional_objects):
            raise FinanceValidationError('Os campos enviados não correspondem a esta operação. Atualize a página e tente novamente.', code='304')
        if receipt_upload and 'asset_terms' in optional_objects and int(length)>4096:
            metadata={key:value for key,value in body.items() if key!='attachment'}
            if 'attachment' not in body or len(json.dumps(metadata,ensure_ascii=False).encode('utf-8'))>4096:
                raise FinanceValidationError('Os dados da compra excedem o limite permitido.',code='302')
        missing = fields - body.keys()
        invalid = {
            name for name, value in body.items()
            if not (name in optional_ids and value is None)
            and type(value) is not (int if name in optional_ids else value_types.get(name, str))
        }
        if missing or invalid:
            if financial_form:
                for field, label in FORM_FIELDS.items():
                    if field in missing:
                        raise FinanceValidationError(label + ': preencha este campo.', field)
                    if field in invalid:
                        raise FinanceValidationError(label + ': confira o formato informado.', field)
            raise ValueError('Campos da requisição inválidos.')
        return body

    def _cookie(self, token, max_age):
        return ('Set-Cookie', f'{self.accounts.COOKIE}={token}; Path=/; Max-Age={max_age}; '
                              'Secure; HttpOnly; SameSite=Strict')

    @staticmethod
    def _trusted_cookie(env):
        from second_factors import SecondFactors
        raw=env.get('HTTP_COOKIE','')
        if len(raw)>4096:return None
        values=[part.strip().partition('=')[2] for part in raw.split(';') if part.strip().partition('=')[0]==SecondFactors.TRUST_COOKIE]
        return values[0] if len(values)==1 and re.fullmatch(r'[A-Za-z0-9_-]{43}',values[0]) else None

    def __call__(self, env, start_response):
        from beta_card_diagnostics import BetaCardDiagnostics
        if env.get('PATH_INFO') == BetaCardDiagnostics.PATH:
            return BetaCardDiagnostics(self.identity).handle(
                env, start_response, self.accounts.host, self.accounts.session_token(env),
                getattr(self, 'release_version', 'local'))
        route = self.ROUTES.get(env.get('PATH_INFO'))
        write = None
        import_workspace = None
        import_match = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/imports/(preview|commit|candidates|payment-preview|payment|rules|rule-create|rule-edit|rule-deactivate|rule-automatic|rule-settings|ai-settings|ai-suggest|positions-preview)', env.get('PATH_INFO', ''))
        if self.imports is not None and env.get('REQUEST_METHOD') == 'POST' and import_match:
            import_workspace, action = import_match.groups()
            route = ('import', action.replace('-', '_'))
        note_match = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-notes/(preview|commit|settlement-preview|settlement|correction-preview|correction|daytrade-preview|daytrade-commit|ai-questions|ai-answers|attachment)', env.get('PATH_INFO', ''))
        if self.imports is not None and env.get('REQUEST_METHOD') == 'POST' and note_match:
            import_workspace, action = note_match.groups()
            route = ('import', 'note_' + action.replace('-', '_'))
        if self.writes is not None and env.get('REQUEST_METHOD') == 'POST':
            match = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/(investment-manual-(?:draft|open|edit|confirm|daytrade)|investment-fund-application-quote|investment-fund-settlement-preview|investment-fund-position|investment-disposal(?:-preview|-available)?|btc-note-preview|investment-payout(?:-preview)?|investment-income-forecast|investment-private-payment(?:-preview)?|investment-private-estimate-preview|investment-payment-reference|investment-payment-units|investment-operation-change(?:-preview)?|investment-note-edit(?:-preview)?|asset-add|asset-edit|asset-archive|asset-reclassify|payout-backfill|note-consolidate|asset-merge|asset-merge-undo|asset-not-duplicate|portfolio-link|position-add|position-edit|title-position-add|quote-add|title-position-edit|event-add|event-attachment|asset-nickname|corporate-event-remove|note-divergence-adjust|title-terms-edit|invest-suggestions|invest-tax-month|invest-gcap-save|invest-gcap-remove|payout-link|payout-unlink|accounts|account-edit|account-archive|account-types|account-type-(?:edit|archive)|account-type-migrate(?:-preview)?|attachment-(?:upload|remove)|budget|categories|category-tree|category-edit|category-removal(?:-preview)?|category-archive|contacts|contact-edit|contact-archive|payment-methods|payment-method-edit|payment-method-archive|category-defaults|cards|card-preview|card-(?:purchase|payment|realization|refund)(?:s|-preview)|card-(?:payment|plan|refund)-cancel(?:-preview)?|card-refund-installments(?:-preview)?|card-purchase-delete(?:-preview)?|card-purchase-edit(?:-preview)?|card-invoice-close(?:-preview)?|card-invoice-refund(?:-repair)?(?:-preview)?|(?:ledger|card)-bulk-conference|(?:ledger|card)-bulk-state(?:-preview)?|card-bulk-delete(?:-preview)?|import-undo(?:-preview|-restore)?|card-member-save|card-fixed(?:-series-edit(?:-preview)?|-preview|-save(?:-preview)?|-delete(?:-preview)?)?|card-conference|card-recurring(?:-preview)?|card-edit(?:-preview)?|planned|movements|movement-with-attachment|edit-entry-with-attachments|(?:edit|realize)-(?:entry|occurrence)|delete-entry|delete-occurrence|recurring|ledger-reversal(?:-preview|-edit|-cancel(?:-preview)?)?|recurrence-candidate-ignore|recurrence-settings)', env.get('PATH_INFO', ''))
            if match:
                action = {'accounts': 'account', 'movements': 'movement'}.get(match[2], match[2])
                route = ('write', self.writes.FIELDS[action])
                write = (match[1], action)
        if route is None:
            return self.accounts(env, start_response)
        status, result, extra = self._dispatch(env, *route, write=write, import_workspace=import_workspace)
        result = with_public_code(status, result, operation=route[0])
        payload = json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        start_response(status, [('Content-Type', 'application/json; charset=utf-8'),
                                ('Content-Length', str(len(payload))), ('Cache-Control', 'no-store'),
                                ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer'), *extra])
        return [payload]

    @classmethod
    def _import_body(cls, env, action):
        length = env.get('CONTENT_LENGTH', '')
        maximum = 13 * 1024 * 1024 if action in ('note_daytrade_preview','note_daytrade_commit') else 3 * 1024 * 1024 if action in ('preview','note_preview','note_commit','note_ai_questions','note_ai_answers','note_attachment') else 1024 * 1024 if action in ('commit','positions_preview') else 65536
        if (env.get('HTTP_TRANSFER_ENCODING') or not re.fullmatch(r'[0-9]{1,8}', length)
                or int(length) < 1):
            raise FinanceValidationError('O envio chegou sem tamanho válido. Reabra a importação e tente novamente.',code='204')
        if int(length) > maximum:
            raise FinanceValidationError('A solicitação excede o tamanho permitido. Divida o arquivo ou a seleção em lotes menores.',code='302')
        stream = env.get('wsgi.input')
        if stream is None:
            raise FinanceValidationError('Nenhum dado foi recebido. Selecione o arquivo novamente.',code='204')
        raw = cls._read_body(stream, int(length))
        if len(raw) != int(length):
            raise FinanceValidationError('O envio ficou incompleto. Confira a conexão e tente novamente.',code='204')
        try:
            body = json.loads(raw.decode('utf-8'), object_pairs_hook=cls._unique)
        except (ValueError,RecursionError):
            raise FinanceValidationError('O envio chegou em um formato inválido. Reabra a importação e tente novamente.',code='204') from None
        if type(body) is not dict:
            raise FinanceValidationError('O envio chegou em um formato inválido. Reabra a importação e tente novamente.',code='204')
        common_preview = {'filename','content','source'}
        if action in ('ai_settings','rule_settings'):
            required, optional, expected = set(), {'enabled'}, {'enabled':bool}
        elif action == 'ai_suggest':
            required, optional, expected = {'description','kind'}, set(), {'description':str,'kind':str}
        elif action == 'rules':
            required, optional, expected = set(),set(),{}
        elif action == 'rule_automatic':
            required, optional = {'rule_id','expected_revision','enabled'},set()
            expected = {'rule_id':int,'expected_revision':int,'enabled':bool}
        elif action == 'rule_create':
            required, optional, expected = {'rule'}, set(), {'rule':dict}
        elif action in ('rule_edit','rule_deactivate'):
            required, optional = {'rule_id','expected_revision'},set()
            expected = {'rule_id':int,'expected_revision':int}
            if action == 'rule_edit':
                required.add('rule');expected['rule']=dict
        elif action in ('note_ai_questions','note_ai_answers'):
            required, optional = {'account_id','content','note_index'}, {'pdf_password'}
            expected={'account_id':int,'content':str,'note_index':int,'pdf_password':str,'proposal':dict,'answers':dict}
            if action=='note_ai_answers':required |= {'proposal','answers'}
        elif action in ('note_daytrade_preview','note_daytrade_commit'):
            required, optional = {'account_id','documents'}, set()
            expected = {'account_id':int,'documents':list,'signature':str,'confirmed':bool,
                        'confirmed_ambiguity':bool,'balance_confirmations':dict}
            if action == 'note_daytrade_commit':
                required |= {'signature','confirmed'}
                optional |= {'confirmed_ambiguity','balance_confirmations'}
        elif action == 'note_attachment':
            required, optional = {'note_id','content'}, {'pdf_password'}
            expected = {'note_id':int,'content':str,'pdf_password':str}
        elif action in ('note_preview','note_commit'):
            required, optional = {'account_id','content'}, {'review_day_trades','conference','pdf_password','ai_repair'}
            expected = {'account_id':int,'content':str,'signature':str,'review_day_trades':bool,'conference':dict,'pdf_password':str,'ai_repair':dict}
            if action == 'note_commit':
                required.add('signature')
                optional.update(('cash_account_id','balance_confirmation','note_index','link_tracking','attach_note','note_filename'))
                expected.update(cash_account_id=int,balance_confirmation=str,note_index=int,link_tracking=bool,attach_note=bool,note_filename=str)
            else:
                optional.update(('list_notes','note_index','ai_assist','ticker_search'))
                expected['ticker_search']=dict
                expected['ai_assist']=bool
                expected['note_index']=int
                expected['list_notes'] = bool
        elif action in ('note_correction_preview','note_correction'):
            required, optional = {'note_id','action'}, {'include_linked'}
            expected = {'note_id':int,'action':str,'revision':str,'reason':str,
                        'confirm_reconciled':bool,'balance_confirmation':str,'include_linked':bool}
            if action=='note_correction':
                required |= {'revision','reason'}
                optional |= {'confirm_reconciled','balance_confirmation','daytrade_revision','confirm_daytrade_ambiguity'}
                expected.update(daytrade_revision=str,confirm_daytrade_ambiguity=bool)
        elif action in ('note_settlement_preview','note_settlement'):
            required, optional = {'note_id'}, {'after_movement'}
            expected = {'account_id':int,'note_id':int,'choice':str,'movement_id':int,'after_movement':int,'revision':str,'balance_confirmation':str}
            if action=='note_settlement':
                required |= {'account_id','choice','revision'}
                optional |= {'movement_id','balance_confirmation'}
            else:
                optional.add('account_id')
        elif action == 'positions_preview':
            # 1.0088 r31: prévia de posições iniciais em planilha; nada é gravado.
            required, optional = {'filename','content','account_id','day'}, set()
            expected = {'filename':str,'content':str,'account_id':int,'day':str}
        elif action == 'preview':
            required, optional = common_preview, {'corrections','previous_preview','default_account_id','default_card_id','default_invoice_month','invert_sign','import_profile','description_as_contact','include_forecast_hints','auto_fill_history','column_mapping','remember_columns'}
            optional.update(('create_rule','fragment_choices','sheet_name','sheet_names','sheet_options','date_order','prepaid_choices'))
            expected = {'filename':str,'content':str,'source':str,'corrections':list,
                        'create_rule':dict,'fragment_choices':dict,'sheet_name':str,'sheet_names':list,'sheet_options':dict,'date_order':str,'prepaid_choices':dict,
                        'previous_preview':str,'default_account_id':int,'default_card_id':int,'default_invoice_month':str,'invert_sign':bool,'import_profile':str,'description_as_contact':bool,'include_forecast_hints':bool,'auto_fill_history':bool,'column_mapping':list,'remember_columns':bool}
        elif action == 'commit':
            required, optional = {'preview_id','lines','allow_duplicates'}, {
                'confirm_reconciliation','existing_links','planning_realizations','conference_choices','confirm_card_limit','card_part_links','forecast_new_lines'}
            expected = {'preview_id':str,'lines':list,'allow_duplicates':bool,
                        'confirm_reconciliation':bool,'existing_links':list,
                        'planning_realizations':list,'conference_choices':list,'confirm_card_limit':bool,'card_part_links':list,'forecast_new_lines':list}
        elif action in ('payment_preview','payment'):
            required, optional = {'preview_id','line'}, {'source_id'}
            expected = {'preview_id':str,'line':int,'source_id':int,'signature':str,'confirm_bank_negative':bool}
            if action == 'payment':
                required |= {'source_id','signature','confirm_bank_negative'}
                optional = set()
        else:
            required, optional = {'preview_id','line'}, {'window_days'}
            expected = {'preview_id':str,'line':int,'window_days':int}
        if not required <= body.keys() <= required | optional:
            raise FinanceValidationError('O envio está com campos ausentes ou inesperados. Gere uma nova prévia e tente novamente.',code='204')
        if action == 'preview' and not isinstance(body['content'],str):
            raise FinanceValidationError('Não foi possível ler o arquivo selecionado. Escolha o arquivo novamente.',field='content',code='204')
        if (any(type(value) is not expected[name] and not (name in ('default_account_id','default_card_id') and value is None)
                       for name,value in body.items())
                or ('default_account_id' in body and body['default_account_id'] is not None and body['default_account_id'] < 1)
                or (action == 'commit' and (not body['lines'] or any(type(n) is not int for n in body['lines'])))
                or (action == 'commit' and len(body['lines']) > 2000)
                or (action == 'candidates' and ('window_days' in body and not 0 <= body['window_days'] <= 31))):
            raise FinanceValidationError('Confira a seleção e os dados da importação. Gere uma nova prévia se o problema continuar.',code='204')
        if action == 'preview' and len(body['content']) > 2 * 1024 * 1024 * 4 // 3 + 8:
            raise FinanceValidationError('Arquivo maior que 2 MB. Divida o arquivo em períodos menores.',field='content',code='302')
        if action in ('note_preview','note_commit') and (
                not 0 < body['account_id'] < 2**63 or
                action == 'note_commit' and not re.fullmatch('[0-9a-f]{64}', body['signature'])):
            raise FinanceValidationError('Selecione uma conta válida e confira a nota.', code='204')
        if action in ('note_daytrade_preview','note_daytrade_commit') and (
                not 0 < body['account_id'] < 2**63 or not 1 <= len(body['documents']) <= 20
                or action == 'note_daytrade_commit' and not re.fullmatch('[0-9a-f]{64}',body['signature'])):
            raise FinanceValidationError('Confira a conta e os arquivos do lote.', code='204')
        if action in ('note_ai_questions','note_ai_answers') and (
                not 0<body['account_id']<2**63 or not 1<=body['note_index']<=100
                or len(body['content'])>2*1024*1024*4//3+8
                or len(body.get('pdf_password',''))>256):
            raise FinanceValidationError('Confira a conta e o arquivo selecionados.',code='204')
        if action == 'note_attachment' and (not 0 < body['note_id'] < 2**63 or len(body.get('pdf_password','')) > 256):
            raise FinanceValidationError('Confira a nota e a senha do PDF.',code='204')
        if action.startswith('note_settlement') and any(
                not 0 < body[key] < 2**63 for key in ('note_id','account_id','movement_id','after_movement') if key in body):
            raise FinanceValidationError('Confira a nota, a conta e o lançamento.')
        if action.startswith('note_correction') and (
                not 0 < body['note_id'] < 2**63 or body['action'] not in ('delete','reverse')
                or (action=='note_correction' and (not re.fullmatch('[0-9a-f]{64}',body['revision'])
                                                   or not 3<=len(body['reason'].strip())<=200))):
            raise FinanceValidationError('Confira a nota, a ação e o motivo.')
        if action=='note_correction' and 'daytrade_revision' in body and not re.fullmatch('[0-9a-f]{64}',body['daytrade_revision']):
            raise FinanceValidationError('Confira novamente a distribuição das operações.')
        return body

    def _dispatch(self, env, operation, fields, *, write, import_workspace=None):
        host = self.accounts.host
        if (env.get('wsgi.url_scheme') != 'https' or env.get('HTTP_HOST') != host
                or env.get('HTTP_ORIGIN') != 'https://' + host
                or env.get('HTTP_SEC_FETCH_SITE') not in (None, 'same-origin')):
            return '403 Forbidden', {'error': 'Origem não permitida.'}, []
        if env.get('REQUEST_METHOD') != 'POST':
            return '405 Method Not Allowed', {'error': 'Método não permitido.'}, [('Allow', 'POST')]
        if (env.get('CONTENT_TYPE', '').split(';', 1)[0].strip().lower() != 'application/json'
                or env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING')):
            return '400 Bad Request', {'error': 'Requisição inválida.'}, []
        receipt_upload = bool(write and (write[1] in self.writes.ATTACHMENT_UPLOAD_ACTIONS or write[1]=='btc-note-preview' or
                              (write[1] in ('investment-fund-position','event-add','event-attachment','investment-disposal','investment-payout') and env.get('CONTENT_LENGTH','').isdigit()
                               and len(env['CONTENT_LENGTH'])<=20 and int(env['CONTENT_LENGTH'])>4096)))
        if receipt_upload:
            try:
                token = self.accounts.session_token(env)
                if not token:
                    raise AccessDenied('Acesso indisponível.')
                self.writes.finance.require_write_access(token, write[0])
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}, []
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_operation_failed', write[1], error,
                    'Envio de comprovante temporariamente indisponível.'), []
        try:
            if operation == 'import':
                if (env.get('CONTENT_TYPE', '').split(';', 1)[0].strip().lower() != 'application/json'
                        or env.get('QUERY_STRING')):
                    raise ValueError('Requisição inválida.')
                body = self._import_body(env, fields)
            else:
                body = None
            optional_ids = self.writes.optional_ids(write[1]) if write else frozenset()
            closing = bool(write and write[1] in ('card-invoice-close','card-invoice-close-preview'))
            if write and write[1] in ('card-payments','card-payment-preview'):
                optional_ids = optional_ids | {'plan_id'}
            confirm_balance = bool(write and write[1] in self.writes.CONFIRMABLE_BALANCE)
            integers = ('account_id', 'entry_id', 'expected_revision', 'interval', 'recurrence_id', 'number')
            booleans = ('accepted',) if operation=='closure-confirm' else ('enabled',) if operation=='investment-access-set' else ()
            if operation=='investment-access-set':
                integers += ('user_id',)
            from entry_templates import EntryTemplates
            if write and write[1] in EntryTemplates.ACTIONS|EntryTemplates.PREVIEWS:booleans+=('remember_template',)
            if operation in ('factor-confirm','factor-login'):booleans+=('recovery',)
            if write and write[1]=='contacts':booleans+=('match_existing',)
            if write and write[1]=='edit-entry':booleans+=('return_to_plan',)
            if write and write[1] == 'payment-method-archive':
                integers += ('method_id',)
                booleans += ('archived',)
            if write and write[1] == 'account-archive':
                booleans += ('active','expected_active')
            if write and write[1] == 'account-type-archive':
                booleans += ('archived',)
            if write and write[1] == 'delete-entry':
                booleans += ('deleted','confirm_reconciled')
            if write and write[1] in ('card-edit','card-edit-preview'):
                integers += ('card_id','payment_account_id','closing_day','due_day')
            if write and write[1] in ('card-purchase-delete','card-purchase-delete-preview'):
                integers += ('purchase_id',)
            if write and write[1] == 'recurring':
                booleans += ('first_paid', 'show_in_statement', 'variable_amount')
            if write and write[1] == 'budget':
                integers += ('category_id',)
            if write and write[1] == 'recurrence-settings':
                booleans += ('show_in_statement', 'variable_amount')
            if write and write[1] in ('category-removal','category-removal-preview'):
                integers += ('category_id','target_category_id')
            if write and write[1] in ('category-edit','category-archive'):
                integers += ('category_id',)
                if write[1] == 'category-archive': booleans += ('archived',)
            if write and write[1] in ('contact-edit','contact-archive'):
                integers += ('contact_id',)
                if write[1] == 'contact-archive': booleans += ('archived',)
            if write and write[1] == 'payment-method-edit': integers += ('method_id',)
            list_fields = ('kinds',) if write and write[1] in ('payment-methods','payment-method-edit') else ()
            if write and write[1]=='budget':
                list_fields += ('months',)
            if write and write[1]=='category-tree':
                list_fields += ('goals',)
            if write and write[1] in ('ledger-bulk-conference','card-bulk-conference'):
                list_fields = ('items',)
                booleans += ('reconciled',)
            if write and write[1] in ('card-bulk-state','card-bulk-state-preview'):
                list_fields = ('items',)
            if write and write[1]=='import-undo':
                booleans += ('include_edited',)
            if write and write[1] in ('card-bulk-delete','card-bulk-delete-preview'):
                integers += ('card_id',)
                list_fields = ('items',)
            if write and write[1]=='investment-note-edit':
                list_fields=('items',)
            if write and write[1] in ('ledger-bulk-state','ledger-bulk-state-preview'):
                list_fields=('items',)
                booleans+=('confirm_reconciled',)
            if write and write[1] in ('edit-occurrence','realize-occurrence'):
                booleans+=('apply_next',)
            if write and write[1] in ('cards', 'card-preview'):
                integers += ('payment_account_id', 'closing_day', 'due_day')
            if write and write[1] in ('card-purchase-edit','card-purchase-edit-preview'):
                integers += ('purchase_id','installments')
                booleans += ('confirm_limit_exceeded',)
            if write and write[1] in ('card-invoice-close','card-invoice-close-preview','card-invoice-refund','card-invoice-refund-preview'):
                integers += ('card_id',)
            if write and write[1] in ('card-invoice-refund-repair','card-invoice-refund-repair-preview'):
                integers += ('purchase_id',)
            if write and write[1]=='card-member-save':
                integers += ('card_id',)
                booleans += ('active',)
            if write and write[1] in ('card-recurring','card-recurring-preview'):
                integers += ('card_id','count','interval')
                booleans += ('realize',)
            if write and write[1] in ('card-fixed','card-fixed-preview'):
                integers += ('card_id','interval')
                booleans += ('realize',)
            if write and write[1] in ('card-fixed-series-edit','card-fixed-series-edit-preview','card-fixed-save','card-fixed-save-preview','card-fixed-delete','card-fixed-delete-preview'):
                integers += ('series_id','number')
                booleans += ('confirm_limit_exceeded',)
            if write and write[1]=='card-conference':
                integers += ('purchase_id',)
                booleans += ('reconciled',)
            purchase = bool(write and write[1] in ('card-purchases', 'card-purchase-preview'))
            if purchase:
                integers += ('card_id', 'installments')
                booleans += ('realize',)
            if write and write[1] in ('card-payments', 'card-payment-preview'):
                integers += ('card_id', 'source_id')
            installment_credit = bool(write and write[1] in ('card-refund-installments', 'card-refund-installments-preview'))
            if installment_credit or (write and write[1] in ('card-realizations', 'card-realization-preview', 'card-plan-cancel',
                                      'card-plan-cancel-preview', 'card-refunds', 'card-refund-preview')):
                integers += ('purchase_id',)
            if write and write[1] in ('card-payment-cancel', 'card-payment-cancel-preview'):
                integers += ('payment_id',)
                booleans += ('confirm_limit_exceeded',)
            if write and write[1] in ('card-refund-cancel', 'card-refund-cancel-preview'):
                integers += ('reversal_id',)
                booleans += ('confirm_limit_exceeded',)
            if write and write[1] in ('ledger-reversal-cancel', 'ledger-reversal-cancel-preview', 'ledger-reversal-edit'):
                integers += ('reversal_id',)
            if write and write[1]=='investment-operation-change':
                booleans += ('confirm_reconciled',)
            if write and write[1]=='investment-note-edit':
                booleans += ('post_irrf',)
            if write and write[1] in ('card-purchase-preview','card-purchases'):
                booleans += ('accept_earlier_invoice',)
            if write and write[1] in ('investment-operation-change-preview','investment-operation-change'):
                integers = tuple(name for name in integers if name!='entry_id')
            if write and write[1] in ('payout-link','payout-unlink'):
                integers += ('movement','account','asset','cents')
            if operation != 'import':
                body = self._body(env, fields, integer_fields=integers if write else ('user_id',) if operation=='investment-access-set' else ('expected_revision',) if operation in ('profile-save','support-status') else ('trust_days',) if operation=='factor-login' else (),
                                  boolean_fields=booleans,
                                  list_fields=list_fields,
                                  optional_ids=optional_ids, installment_credit=installment_credit,
                                  receipt_upload=receipt_upload,
                                  bulk_state=bool(write and write[1] in ('ledger-bulk-state','ledger-bulk-state-preview')),
                                  financial_form=write is not None,
                                  optional_objects={'registration_members'} if write and write[1] in ('card-preview','cards') else {'payment'} if closing else {'attachment'} if write and write[1]=='movement-with-attachment'
                                  else {'expected'} if write and write[1]=='title-position-edit'
                                  else {'receipt_changes'} if write and write[1]=='edit-entry-with-attachments'
                                  else {'fixed_terms','asset_terms','attachment'} if write and write[1]=='investment-fund-position'
                                  else {'attachment'} if write and write[1] in ('event-add','event-attachment','investment-disposal','investment-payout')
                                  else {'fixed_terms','asset_terms'} if write and write[1]=='investment-fund-settlement-preview'
                                  else {'values'} if write and write[1] in ('investment-operation-change-preview','investment-operation-change')
                                  else {'child_targets'} if write and write[1] in ('category-removal','category-removal-preview')
                                  else frozenset(),
                                  optional_strings=({'invite','promo'} if operation=='signup-request' else set()) | ({'nominal','amortization'} if write and write[1]=='investment-private-estimate-preview' else set()) | ({'average_price'} if write and write[1]=='position-add' else set()) | ({'average_price','remove','new_account'} if write and write[1]=='position-edit' else set()) | ({'event_type','ratio_from','ratio_to','target_asset','target_account','quantity','unit_cost','target_new'} if write and write[1]=='event-add' else set()) | ({'average_price','invested_amount','reference_quote','settlement_day','cash_choice','cash_candidate','settlement_revision','target_asset'} if write and write[1]=='investment-fund-position' else set()) | ({'target_asset'} if write and write[1]=='investment-fund-settlement-preview' else set()) | ({'kind'} if write and write[1]=='category-edit' else set()) | ({'ticket_type','login_email'} if operation=='support-create' else {'scope'} if operation=='support-queue' else set()) | ({'source_entry','source_revision'} if write and write[1]=='card-purchases' else set()) | ({'match_existing'} if write and write[1]=='contacts' else set()) | ({'initial_day'} if write and write[1] in ('card-preview','cards','card-edit','card-edit-preview') else set()) | ({'confirmation'} if operation=='recovery-password' else set()) | ({'balance_confirmation'} if confirm_balance else set()) |
                                      ({'cash_candidate'} if write and write[1] in ('investment-disposal','investment-payout','investment-private-payment') else set()) | ({'gross','irrf','iof','other_costs'} if write and write[1] in ('investment-disposal','investment-disposal-preview') else set()) |
                                      ({'payment_mode'} if closing else set()) |
                                      ({'scope','expected_monthly','expected_default','months','expected_schedule','kind','term_end','expected_term'} if write and write[1]=='budget' else set()) |
                                      ({'institution_code'} if write and write[1] in ('account','account-edit') else set()) |
                                      (ASSET_IDENTIFIERS|{'nickname'} if write and write[1] in ('asset-add','asset-edit') else set()) | ({'asset_class'} if write and write[1]=='asset-edit' else set()) |
                                      ({'return_to_plan'} if write and write[1]=='edit-entry' else set()) |
                                      ({'apply_next'} if write and write[1] in ('edit-occurrence','realize-occurrence') else set()) |
                                      ({'remember_template'} if write and write[1] in EntryTemplates.ACTIONS|EntryTemplates.PREVIEWS else set()) |
                                      ({'trust_days'} if operation=='factor-login' else set()) |
                                      ({'reason','confirm_reconciled'} if write and write[1]=='delete-entry' else set()) |
                                      ({'reason'} if write and write[1] in ('card-fixed-delete','card-fixed-delete-preview') else set()) |
                                      ({'invoice_month'} if write and write[1] in ('card-fixed-series-edit','card-fixed-series-edit-preview','card-fixed-save','card-fixed-save-preview') else {'first_paid','show_in_statement','variable_amount'} if write and write[1] == 'recurring' else self.writes.CARD_PURCHASE_EDIT_OPTIONS if write and write[1] in ('card-purchase-edit-preview','card-purchase-edit') else {'invoice_month','accept_earlier_invoice'} if write and write[1] in ('card-purchase-preview','card-purchases') else set()))
        except FinanceValidationError as error:
            if (operation == 'import' or receipt_upload) and error.code == '302':
                return '413 Content Too Large', error.response(), []
            return '400 Bad Request', error.response(), []
        except (ValueError, RecursionError):
            return '400 Bad Request', {'error': 'Requisição inválida. Atualize a página e tente novamente.'} if write else {'error': 'Requisição inválida.'}, []

        try:
            from session_approval import SessionApproval
            approvals=SessionApproval(self.identity)
            if operation.startswith('investment-access-'):
                from investment_access import InvestmentAccess
                service=InvestmentAccess(self.identity, self.email_verification.mailer if self.email_verification else None)
                token=self.accounts.session_token(env)
                if not token:raise AccessDenied('Sessão indisponível.')
                handler={'investment-access-status':service.status,'investment-access-lookup':service.lookup,'investment-access-set':service.set_access}[operation]
                return '200 OK',handler(token,**body),[]
            if operation.startswith('support-'):
                from support_tickets import SupportTickets, SupportRateLimited
                service=SupportTickets(self.identity)
                token=self.accounts.session_token(env)
                if not token:raise AccessDenied('Sessão indisponível.')
                try:
                    handler={'support-create':service.create,'support-list':service.list,'support-queue':service.operator_queue,'support-claim':service.claim,'support-indicator':service.indicator,'support-status':service.change_status}[operation]
                    result=handler(token,**body)
                except SupportRateLimited as error:
                    return '429 Too Many Requests',{'error':str(error)},[('Retry-After','3600')]
                return ('201 Created' if operation=='support-create' and not result['replayed'] else '200 OK'),result,[]
            if operation=='login-review':
                return '200 OK',approvals.inspect(self.accounts.session_token(env)),[]
            if operation=='login-decision':
                return '200 OK',approvals.inspect(self.accounts.session_token(env),**body),[]
            if operation=='login-exchange':
                result,token=approvals.exchange(body['ticket'])
                return '200 OK',result,[self._cookie(token,self.identity.IDLE)] if token else []
            def login_result(result,token,headers):
                ticket=approvals.begin(token,self.accounts.session_token(env),result['workspace'])
                if ticket:return '200 OK',{'approval_ticket':ticket},[]
                return '200 OK',result,headers
            if operation.startswith('factor-'):
                if self.factors is None:return '503 Service Unavailable',{'error':'Autenticação adicional indisponível.'},[]
                if operation!='factor-status' and not self.limits.admit('login'):return '429 Too Many Requests',{'error':'Tente novamente em instantes.'},[('Retry-After','60')]
                if operation=='factor-login':
                    result,session=self.factors.finish_login(**body)
                    trust=result.pop('_trusted_browser',None);headers=[self._cookie(session,self.identity.IDLE)]
                    if trust:headers.append(('Set-Cookie',f'{self.factors.TRUST_COOKIE}={trust["token"]}; Path=/; Max-Age={trust["seconds"]}; Secure; HttpOnly; SameSite=Strict'))
                    return login_result(result,session,headers)
                token=self.accounts.session_token(env)
                if not token:raise AccessDenied('Sessão indisponível.')
                method={'factor-status':'status','factor-setup':'begin_setup','factor-disable':'begin_disable','factor-confirm':'finish_flow','factor-trust-revoke':'revoke_trust'}[operation]
                return '200 OK',getattr(self.factors,method)(token,**body),[]
            if operation=='release-notice':
                token=self.accounts.session_token(env)
                if not token:raise AccessDenied('Sessão indisponível.')
                from release_news import ReleaseNews
                return '200 OK',{'show': ReleaseNews(self.identity).claim_notice(token,self.release_version)},[]
            if operation in ('closure-code','closure-confirm'):
                registry = getattr(self,'retirements',None)
                if registry is None or registry.confirmations is None:
                    return '503 Service Unavailable',{'error':'Encerramento indisponível neste ambiente.'},[]
                registry.read()
                token=self.accounts.session_token(env)
                if not token:
                    raise AccessDenied('Sessão indisponível.')
                from account_closure_confirmation import AccountClosureConfirmation
                from account_retirement import purge_private_identity,remove_closed_workspace
                closure=AccountClosureConfirmation(self.identity,self.email_verification.mailer)
                if operation=='closure-code':
                    return '200 OK',closure.request(token),[]
                with self.identity.transaction() as db:
                    user=closure.consume(db,token,body['code'],acknowledges_irrecoverable_data=body['accepted'])
                    if user is None:
                        return '400 Bad Request',{'error':'Código inválido ou expirado. Confira o e-mail ou solicite outro código.'},[]
                    workspace=db.execute('SELECT workspace FROM beta_registrations WHERE user_id=?',(user,)).fetchone()[0]
                    invite=db.execute('SELECT i.email,i.digest,i.expires_at FROM beta_invites i JOIN beta_users u ON u.email=i.email WHERE u.id=?',(user,)).fetchone()
                    purge_private_identity(db,workspace)
                    registry.record(workspace,registry.invite_stamp(*invite) if invite else None)
                try:
                    remove_closed_workspace(self.workspace_root,workspace)
                except (OSError,ValueError):
                    import logging
                    logging.getLogger(__name__).error('Limpeza da pasta de conta encerrada pendente de retomada.')
                    return '202 Accepted',{'result':'Sua conta foi encerrada.'},[self._cookie('',0)]
                return '200 OK',{'result':'Sua conta foi encerrada.'},[self._cookie('',0)]
            if operation=='profile-save':
                token=self.accounts.session_token(env)
                if not token or self.email_verification is None:raise AccessDenied('Sessão indisponível.')
                from profile_details import ProfileDetails
                return '200 OK',ProfileDetails(self.identity,self.email_verification).save(token,**body),[]
            if operation=='activity':
                token=self.accounts.session_token(env)
                if not token:raise AccessDenied('Sessão indisponível.')
                return '200 OK',self.identity.resume(token),[self._cookie(token,self.identity.IDLE)]
            if operation=='password-change':
                token=self.accounts.session_token(env)
                if not token or self.email_verification is None:raise AccessDenied('Sessão indisponível.')
                from profile_security import ProfileSecurity
                result=ProfileSecurity(self.identity,self.email_verification).change_password(token,**body)
                return '200 OK',result,[self._cookie('',0)]
            if operation in ('profile','email-code','email-confirm'):
                token=self.accounts.session_token(env)
                if not token or self.email_verification is None:raise AccessDenied('Sessão indisponível.')
                method={'profile':'profile','email-code':'request','email-confirm':'confirm'}[operation]
                result = getattr(self.email_verification,method)(token,**body)
                if operation=='profile':
                    registry=getattr(self,'retirements',None)
                    result['closure_available']=bool(registry and registry.confirmations)
                return '200 OK',result,[]
            if write:
                token = self.accounts.session_token(env)
                if not token:
                    raise AccessDenied('Sessão indisponível.')
                status = '200 OK' if write[1].endswith(('-preview', '-cancel', '-edit', '-archive')) or write[1] in ('budget', 'account-edit', 'edit-entry', 'edit-entry-with-attachments', 'attachment-remove', 'realize-entry', 'edit-occurrence', 'realize-occurrence', 'delete-entry', 'delete-occurrence') else '201 Created'
                return status, self.writes.execute(token, *write, body), []
            if operation == 'import':
                token = self.accounts.session_token(env)
                if not token:
                    raise AccessDenied('Sessão indisponível.')
                result = getattr(self.imports, fields)(token, import_workspace, body)
                return ('201 Created' if fields in ('commit','payment','note_commit') else '200 OK'), result, []
            if operation == 'logout':
                token = self.accounts.session_token(env)
                if token:
                    self.identity.logout(token)
                return '200 OK', {'resultado': 'sessão encerrada'}, [self._cookie('', 0)]
            recovering = operation in ('recovery-code', 'recovery-password','recovery-email-request','recovery-email-verify','recovery-email-reset')
            signup=operation.startswith('signup-')
            if not self.limits.admit('register' if operation in ('register-email','signup-request') else 'login' if recovering or signup else operation):
                return '429 Too Many Requests', {'error': 'Tente novamente em instantes.'}, [('Retry-After', '60')]
            if signup:
                if self.email_verification is None:
                    return '503 Service Unavailable',{'error':'Cadastro temporariamente indisponível. Tente mais tarde.'},[]
                from signup_flow import SignupFlow
                flow=SignupFlow(self.registration,self.email_verification.mailer)
                method={'signup-request':'request','signup-verify':'verify','signup-finish':'finish'}[operation]
                return '200 OK',getattr(flow,method)(**body),[]
            if operation in ('register','register-email'):
                return '409 Conflict',{'error':'Para criar uma conta, selecione Cadastre-se e confirme seu e-mail antes de definir a senha.'},[]
            if recovering:
                if operation.startswith('recovery-email-'):
                    from email_password_reset import EmailPasswordReset
                    recovery=EmailPasswordReset(self.identity,self.email_verification.mailer)
                    action={'recovery-email-request':'request','recovery-email-verify':'verify','recovery-email-reset':'reset'}[operation]
                    result=getattr(recovery,action)(**body)
                    return '200 OK',result,[self._cookie('',0)] if action=='reset' else []
                recovery = BetaPasswordReset(self.identity)
                if operation == 'recovery-code':
                    grant=recovery.verify_code(**body)
                    return '200 OK', {'grant':grant,'password_policy':'strong' if recovery.requires_strong(body['email']) else 'legacy'}, []
                recovery.reset(**body)
                return '200 OK', {'resultado':'senha redefinida'}, [self._cookie('', 0)]
            if self.factors is not None:
                result,token=self.factors.begin_login(**body,trusted_token=self._trusted_cookie(env))
                if token is None:
                    previous=self.accounts.session_token(env)
                    if previous:self.identity.logout(previous)
                    return '200 OK',result,[self._cookie('',0)]
                return login_result(result,token,[self._cookie(token,self.identity.IDLE)])
            token, workspace = self.identity.login_beta(**body)
            return login_result({'workspace':workspace},token,[self._cookie(token,self.identity.IDLE)])
        except AccessDenied:
            if operation=='login-exchange':return '403 Forbidden',{'error':'Novo acesso bloqueado ou pedido expirado.'},[]
            if operation in ('factor-confirm','factor-login'):
                return '403 Forbidden',{'error':'Código inválido, expirado ou já utilizado. Confira o método ou use um código de recuperação salvo.'},[]
            if operation.startswith('signup-'):
                return '403 Forbidden',{'error':'Cadastro indisponível ou expirado. Confira os dados ou comece novamente.'},[]
            if operation in ('register','register-email'):
                return '403 Forbidden', {'error': 'Convite indisponível. Confira o apelido e o código recebidos. Se já concluiu o cadastro, selecione Já tenho conta.'}, []
            if operation in ('recovery-code','recovery-password','recovery-email-request','recovery-email-verify','recovery-email-reset'):
                return '403 Forbidden', {'error': 'Recuperação indisponível. Confira o apelido e o código ou solicite um novo código.'}, []
            return '401 Unauthorized', {'error': 'Acesso indisponível.'}, []
        except BalanceConfirmationRequired as error:
            return '400 Bad Request', {'error': str(error), 'balance_confirmation':error.confirmation,
                                       'balance_warnings':error.warnings}, []
        except FinanceValidationError as error:
            return '400 Bad Request', error.response(), []
        except ValueError as error:
            if operation.startswith('support-'):return '400 Bad Request',{'error':str(error)},[]
            if operation.startswith('closure-'):return '400 Bad Request',{'error':str(error)},[]
            if operation.startswith('factor-'):return '400 Bad Request',{'error':str(error)},[]
            if operation.startswith('signup-'):
                return '400 Bad Request',{'error':str(error)},[]
            if operation in ('profile','profile-save','email-code','email-confirm','register-email','password-change'):
                return '400 Bad Request',{'error':str(error)},[]
            if operation in ('recovery-password','recovery-email-request','recovery-email-verify','recovery-email-reset'):
                return '400 Bad Request', {'error': str(error)}, []
            if operation == 'register':
                return '400 Bad Request', {'error': 'Confira o usuário. '+str(error)}, []
            if operation == 'recovery-code':
                return '400 Bad Request', {'error': 'Confira o apelido e o código de quatro dígitos.'}, []
            if operation == 'import':
                return '400 Bad Request', {'error': str(error)}, []
            if write:
                return '400 Bad Request', {'error': 'Não foi possível validar esta operação. Atualize a página e tente novamente.'}, []
            if operation=='login':
                return '400 Bad Request', {'error': 'Informe seu e-mail ou apelido e sua senha para entrar.'}, []
            return '400 Bad Request', {'error': 'A solicitação contém dados em formato inválido. Reabra a operação e confira os campos.'}, []
        except MailUnavailable as error:
            result = record_failure(logger, 'mail_operation_failed', operation, error, PUBLIC_ERRORS['903'])
            return '503 Service Unavailable', dict(result, code='903'), []
        except WorkspacePreparationFailed as error:
            return '503 Service Unavailable', record_failure(
                logger, 'workspace_preparation_failed', operation, error.__cause__ or error,
                'Não foi possível preparar sua conta. Informe a referência ao suporte.'), []
        except RegistrationUnavailable:
            return '409 Conflict', {'error': 'Não foi possível concluir o cadastro. Se ainda não tem conta, fale com quem emitiu o convite.'}, []
        except Exception as error:
            action = write[1] if write else 'import-' + fields if operation=='import' else operation
            event = 'card_registration_failed' if action in ('card-preview','cards') else 'financial_operation_failed' if write or operation=='import' else 'access_operation_failed'
            return '503 Service Unavailable', record_failure(logger,event,action,error,
                'O servidor encontrou uma falha interna. Informe a referência ao suporte.'), []



