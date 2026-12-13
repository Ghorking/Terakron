"""Candidate WSGI read endpoint. No listener, login, writes or deployment.

The hosting adapter must supply a trusted scheme/Host and reject duplicate Host
headers. Forwarded headers from clients are deliberately not trusted here.
"""
from spreadsheet_import import SpreadsheetImport
from public_errors import record_failure, with_public_code
import json
import logging
import re
from urllib.parse import parse_qsl
from account_queries import StatementFilterError
from beta_identity import AccessDenied,BetaIdentity

logger = logging.getLogger(__name__)


class AccountReadApp:
    COOKIE = '__Host-teracron_session'
    CATALOGS = ('account-types', 'categories', 'contacts', 'payment-methods')

    def __init__(self, queries, canonical_host='terakron.com.br', *, session_idle_seconds=BetaIdentity.IDLE):
        if not re.fullmatch(r'[a-z0-9.-]+', canonical_host):
            raise ValueError('Host inválido.')
        self.queries = queries
        self.host = canonical_host
        self.session_idle_seconds = session_idle_seconds

    def __call__(self, env, start_response):
        status, result = self.dispatch(env)
        headers = []
        if status=='200 OK' and env.get('PATH_INFO')=='/api/beta/session':
            token=self.session_token(env)
            headers.append(('Set-Cookie',f'{self.COOKIE}={token}; Path=/; Max-Age={self.session_idle_seconds}; Secure; HttpOnly; SameSite=Strict'))
        if status == '200 OK' and isinstance(result, dict) and isinstance(result.get('content'), bytes):
            payload = result['content']
            media = result['mime']
            headers.append(('Content-Disposition', f'attachment; filename="{result["filename"]}"'))
        else:
            result = with_public_code(status, result)
            payload = json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            media = 'application/json; charset=utf-8'
        start_response(status, [('Content-Type', media),
                                ('Content-Length', str(len(payload))),
                                ('Cache-Control', 'no-store'),
                                ('X-Content-Type-Options', 'nosniff'),
                                ('Referrer-Policy', 'no-referrer'), *headers])
        return [payload]

    def dispatch(self, env):
        if env.get('wsgi.url_scheme') != 'https' or env.get('HTTP_HOST') != self.host:
            return '403 Forbidden', {'error': 'Origem não permitida.'}
        if env.get('HTTP_ORIGIN') not in (None, 'https://' + self.host):
            return '403 Forbidden', {'error': 'Origem não permitida.'}
        if env.get('HTTP_SEC_FETCH_SITE') not in (None, 'same-origin', 'none'):
            return '403 Forbidden', {'error': 'Origem não permitida.'}
        if env.get('PATH_INFO','').startswith('/api/beta/temporary-owner-'):
            return '404 Not Found', {'error':'O acesso temporário por link foi retirado. Use o login normal.'}
        if env.get('REQUEST_METHOD') != 'GET':
            return '405 Method Not Allowed', {'error': 'Método não permitido.'}
        path = env.get('PATH_INFO', '')
        receipt_list = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/entry-attachments/([1-9][0-9]{0,18})', path)
        receipt = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/attachments/([0-9a-f]{32})', path)
        if receipt_list or receipt:
            if env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0'):
                return '400 Bad Request', {'error':'Parâmetros não permitidos.'}
            token = self.session_token(env)
            if not token:
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            try:
                if receipt_list:
                    identity = int(receipt_list[2])
                    lookup = getattr(self.queries, 'attachment_list', None)
                    result = lookup(token, receipt_list[1], identity) if lookup and identity <= 2**63-1 else None
                    if result is not None:
                        result = {'rows':result}
                else:
                    download = getattr(self.queries, 'attachment_download', None)
                    result = download(token, *receipt.groups()) if download else None
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except Exception as error:
                action='entry-attachments' if receipt_list else 'attachment'
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', action, error,
                    'Comprovante temporariamente indisponível.')
            if result is None:
                return '404 Not Found', {'error':'Comprovante indisponível.'}
            return '200 OK', result
        notes = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-notes(?:/([1-9][0-9]{0,17}))?', path)
        if notes:
            from investment_notes import note_history
            token = self.session_token(env)
            if not token:
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            try:
                columns = {'number_query', 'broker_query', 'day_query', 'settlement_query', 'net_query'}
                pairs = parse_qsl(env.get('QUERY_STRING',''), keep_blank_values=True,
                                  strict_parsing=True, max_num_fields=2 + len(columns))
                args = dict(pairs)
                before = args.get('before')
                search = args.get('q','').strip()
                filters = {key: args[key].strip() for key in columns & args.keys()}
                if (len(args) != len(pairs) or args.keys() - ({'q', 'before'} | columns) or (notes[2] and args)
                        or (before is not None and not re.fullmatch(r'[1-9][0-9]{0,17}', before))
                        or len(search) > 100 or any(len(value) > 160 for value in filters.values())
                        or env.get('HTTP_TRANSFER_ENCODING')
                        or env.get('CONTENT_LENGTH','') not in ('','0')):
                    raise ValueError
            except ValueError:
                return '400 Bad Request', {'error':'Parâmetros de busca inválidos.'}
            try:
                with self.queries.finance.connection(token, notes[1]) as db:
                    db.execute('BEGIN')
                    result = note_history(db, search, int(before) if before else None,
                                          int(notes[2]) if notes[2] else None, **filters)
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger,'financial_query_failed','investment-notes',error,
                    'Histórico de notas temporariamente indisponível.')
            return ('200 OK', result) if result is not None else ('404 Not Found', {'error':'Nota não encontrada.'})
        index_report=re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/report-index/(1|433)/(\d{4}-\d{2})/(\d{4}-\d{2})',path)
        if index_report:
            from calendar import monthrange
            from datetime import date
            from time import time
            from account_dates import today_in_sao_paulo
            from report_indexes import monthly_index
            token=self.session_token(env)
            if not token:
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            try:
                with self.queries.finance.connection(token,index_report[1]):
                    pass
                first,last=(date.fromisoformat(v+'-01') for v in index_report.groups()[2:])
                end=min(today_in_sao_paulo(),last.replace(day=monthrange(last.year,last.month)[1]))
                return '200 OK',monthly_index(int(index_report[2]),first,end,int(time())//3600)
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except ValueError:
                return '400 Bad Request', {'error':'Confira o período da série.'}
            except Exception as error:
                return '503 Service Unavailable',record_failure(logger,'financial_query_failed','report-index',error,'Série do Banco Central indisponível.')
        ledger_report = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/report-ledger/([0-9]{4}-(?:0[1-9]|1[0-2]))',path)
        if ledger_report:
            token=self.session_token(env)
            if not token:
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            try:
                filters=self.statement_filters(env.get('QUERY_STRING',''))
                if filters.keys()-{'account_id','include_planned'}:
                    raise ValueError('Confira os filtros.')
                return '200 OK',self.queries.statement(token,ledger_report[1],ledger_report[2],**filters,order='asc',report_rows=True)
            except (AccessDenied,FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except (ValueError,StatementFilterError) as error:
                return '400 Bad Request', {'error':str(error)}
        candidates = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/recurrence-candidates', path)
        if candidates:
            # P_PREV_CONFIRMAR_CANDIDATOS_01: consulta somente leitura das recorrências encontradas no histórico.
            from account_dates import today_in_sao_paulo
            from recurrence_detection import detect
            try:
                token = self.session_token(env)
                if not token:
                    raise AccessDenied('Acesso indisponível.')
                if env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0'):
                    raise ValueError('Parâmetros não permitidos.')
                with self.queries.finance.connection(token, candidates[1]) as db:
                    db.execute('BEGIN')
                    found = detect(db, today_in_sao_paulo())
                    ids = sorted({item['account_id'] for item in found})
                    names = dict(db.execute(f"SELECT id,name FROM accounts WHERE id IN ({','.join('?'*len(ids))})", ids)) if ids else {}
                return '200 OK', {'candidates': found[:50], 'total': len(found),
                                  'accounts': [{'id': i, 'name': names.get(i, '')} for i in ids]}
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except ValueError as error:
                return '400 Bad Request', {'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger,'financial_query_failed','recurrence-candidates',error,
                    'Consulta de recorrências temporariamente indisponível.')
        series_route = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/recurrence-series', path)
        if series_route:
            # 1.0088 r38: opções das séries recorrentes existentes (somente leitura).
            from recurrence_settings import series
            try:
                token = self.session_token(env)
                if not token:
                    raise AccessDenied('Acesso indisponível.')
                if env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0'):
                    raise ValueError('Parâmetros não permitidos.')
                with self.queries.finance.connection(token, series_route[1]) as db:
                    db.execute('BEGIN')
                    found = series(db)
                return '200 OK', {'series': found}
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except ValueError as error:
                return '400 Bad Request', {'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger,'financial_query_failed','recurrence-series',error,
                    'Consulta das séries temporariamente indisponível.')
        balance = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-balance/(\d{4}-\d{2})', path)
        if balance:
            from account_dates import today_in_sao_paulo
            from investment_valuation import monthly_balance_sheet
            try:
                token = self.session_token(env)
                if not token:
                    raise AccessDenied('Acesso indisponível.')
                if env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0'):
                    raise ValueError('Informe somente o mês do balanço.')
                with self.queries.finance.connection(token, balance[1]) as db:
                    db.execute('BEGIN')
                    result = monthly_balance_sheet(db, balance[2], today_in_sao_paulo())
                return '200 OK', result
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except ValueError as error:
                return '400 Bad Request', {'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger,'financial_query_failed','investment-balance',error,
                    'Balanço patrimonial temporariamente indisponível.')
        reference = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-market-reference',path)
        if reference:
            try:
                from investment_market_reference import lookup as market_lookup
                token=self.session_token(env)
                if not token:
                    raise AccessDenied('Sessão indisponível.')
                pairs=parse_qsl(env.get('QUERY_STRING',''),keep_blank_values=True,strict_parsing=True,max_num_fields=4)
                filters=dict(pairs)
                if len(filters)!=len(pairs):
                    raise ValueError('Confira os filtros de mercado.')
                with self.queries.finance.connection(token,reference[1]) as db:
                    if filters.get('kind')=='cdb':
                        from fixed_income_application import registered_cdb
                        if filters.keys()!={'kind','identifier'}:
                            raise ValueError('Informe somente o código do CDB.')
                        return '200 OK',registered_cdb(db,filters['identifier'])
                return '200 OK',market_lookup(filters)
            except (AccessDenied,FileNotFoundError):
                return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except ValueError as error:
                return '400 Bad Request',{'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable',record_failure(logger,'financial_query_failed','investment-market-reference',error,
                    'Fonte de mercado indisponível. Tente novamente ou consulte o comprovante.')
        lookup = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-fund-lookup',path)
        if lookup:
            from fund_registration import find_cvm, issue, normalize, registered
            try:
                token = self.session_token(env)
                if not token:
                    raise AccessDenied('Sessão indisponível.')
                fields = parse_qsl(env.get('QUERY_STRING',''),strict_parsing=True,max_num_fields=1)
                if len(fields)!=1 or fields[0][0]!='identifier' or not 1<=len(fields[0][1])<=18:
                    raise ValueError('Informe o CNPJ ou o ISIN do fundo.')
                field, value = normalize(fields[0][1])
                workspace = lookup[1]
                with self.queries.finance.connection(token,workspace) as db:
                    fund = registered(db,field,value)
                if not fund and field=='cnpj':
                    fund = find_cvm(value)
                if not fund and field=='isin':
                    from fund_isin import find_isin
                    fund = find_isin(value)
                if not fund:
                    return '200 OK', {'fund': None, 'message': 'ISIN sem correspondência confirmada. Se tiver o CNPJ do fundo, tente por ele.'
                        if field=='isin' else 'Fundo não encontrado na CVM. Confira o CNPJ e a classe de cotas.'}
                return '200 OK', {'fund':fund, 'fund_proof':issue(fund,token,workspace)}
            except (AccessDenied,FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except ValueError as error:
                return '400 Bad Request', {'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger,'financial_query_failed','investment-fund-lookup',error,
                    'Consulta ao cadastro de fundos indisponível. Tente novamente.')
        fund = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-fund-quote/([1-9][0-9]{0,17})', path)
        if fund:
            from account_dates import today_in_sao_paulo
            from fund_quotes import QuoteSelectionRequired, portfolio_fund_quote, registered_fund
            try:
                token = self.session_token(env)
                if not token:
                    raise AccessDenied('Sessão indisponível.')
                pairs = parse_qsl(env.get('QUERY_STRING', ''), keep_blank_values=True, strict_parsing=True, max_num_fields=3)
                filters = dict(pairs)
                if (len(filters) != len(pairs) or filters.keys() - {'ate','classe','subclasse'}
                        or any(len(value) > 100 for value in filters.values()) or env.get('HTTP_TRANSFER_ENCODING')
                        or env.get('CONTENT_LENGTH','') not in ('','0')):
                    raise ValueError('Confira os filtros da consulta de cota.')
                with self.queries.finance.connection(token, fund[1]) as db:
                    cnpj = registered_fund(db, int(fund[2]))
                return '200 OK', portfolio_fund_quote(cnpj, filters, today_in_sao_paulo())
            except QuoteSelectionRequired as choice:
                return '200 OK', {'selecionar':choice.field, 'opcoes':choice.choices}
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except ValueError as error:
                return '400 Bad Request', {'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', 'investment-fund-quote', error,
                    'Consulta de cota indisponível. Tente novamente.')
        income = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-income-suggestions/([0-9]{4}-[0-9]{2})',path)
        if income:
            from account_dates import today_in_sao_paulo
            from investment_income_discovery import context, find
            token=self.session_token(env)
            if not token:
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            try:
                params=parse_qsl(env.get('QUERY_STRING',''),strict_parsing=True,max_num_fields=1)
                account=None
                if params:
                    key,value=params[0]
                    if key!='account' or not re.fullmatch(r'[1-9][0-9]{0,17}',value):
                        raise ValueError('Confira a conta.')
                    account=int(value)
                with self.queries.finance.bound(token,income[1]) as (db,_):
                    snapshot=context(db,income[2],today_in_sao_paulo(),account)
                return '200 OK',find(snapshot)
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except ValueError:
                return '400 Bad Request', {'error':'Confira os filtros do período.'}
            except Exception as error:
                return '503 Service Unavailable',record_failure(logger,'financial_query_failed','investment-income-suggestions',error,
                    'A consulta dos proventos está temporariamente indisponível.')
        detail = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-review/(caixa|indices|ir|ir-apuracao|ir-anual|gcap|automacoes|proventos|proventos-historico|proventos-b3|historico|custos-posicao|resultado-vendas|vencimentos|rentabilidade|relatorio-anual)/([0-9]{4}-[0-9]{2})',path)
        if detail:
            from account_dates import today_in_sao_paulo
            from investment_review import review
            token=self.session_token(env)
            if not token:
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            try:
                params=parse_qsl(env.get('QUERY_STRING',''),strict_parsing=True,max_num_fields=3)
                accepted={'account','asset','months'} if detail[2]=='rentabilidade' else {'account','ex'} if detail[2]=='ir-anual' else (
                    {'account','asset'} if detail[2] in ('historico','proventos-b3','proventos-historico','custos-posicao','resultado-vendas') else {'account'})
                values={}
                for key,value in params:
                    if key not in accepted or key in values or not re.fullmatch(r'[1-9][0-9]{0,17}',value):
                        raise ValueError('Confira os filtros.')
                    values[key]=int(value)
                account=values.get('account')
                with self.queries.finance.bound(token,detail[1]) as (db,ctx):
                    if detail[2]=='rentabilidade':
                        from datetime import date
                        from investment_asset_return import comparison
                        if not values.get('asset'):
                            raise ValueError('Informe o ativo.')
                        return '200 OK',comparison(db,values['asset'],account,date.fromisoformat(detail[3]+'-01'),
                                                   today_in_sao_paulo(),values.get('months',12))
                    if detail[2]=='ir-anual':
                        from investment_tax import annual
                        return '200 OK',annual(db,int(detail[3][:4]),account,today_in_sao_paulo(),by_payment=not values.get('ex'))
                    if detail[2]=='gcap':
                        from investment_gcap import report as gcap_report
                        return '200 OK',gcap_report(db,int(detail[3][:4]))
                    if detail[2]=='ir-apuracao':
                        from investment_tax import report
                        return '200 OK',report(db,int(detail[3][:4]),account,today_in_sao_paulo())
                    if detail[2]=='vencimentos':
                        from option_expirations import expiring_options
                        return '200 OK', {'options':expiring_options(db,today_in_sao_paulo(),account)}
                    return '200 OK',review(db,detail[2],detail[3],account,today_in_sao_paulo(),ctx.user_id,asset=values.get('asset'))
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except ValueError:
                return '400 Bad Request', {'error':'Confira os filtros do período.'}
        valuation = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-history', path)
        if valuation:
            from account_dates import today_in_sao_paulo
            from investment_valuation import monthly_valuation
            token = self.session_token(env)
            if not token:
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            try:
                pairs = parse_qsl(env.get('QUERY_STRING',''), keep_blank_values=True,
                                  strict_parsing=True, max_num_fields=5)
                query = dict(pairs)
                if (len(query) != len(pairs) or query.keys() - {'asset','account','start','end','market'}
                        or ('market' in query and query['market'] != '1')
                        or any(not re.fullmatch(r'[1-9][0-9]{0,17}', query[key])
                               for key in ('asset','account') if key in query)
                        or env.get('HTTP_TRANSFER_ENCODING')
                        or env.get('CONTENT_LENGTH','') not in ('','0')):
                    raise ValueError('Confira os filtros da consulta de investimentos.')
                with self.queries.finance.connection(token, valuation[1]) as db:
                    db.execute('BEGIN')
                    return '200 OK', monthly_valuation(db, today_in_sao_paulo(),
                        int(query['asset']) if 'asset' in query else None,
                        account_id=int(query['account']) if 'account' in query else None,
                        start_month=query.get('start'), end_month=query.get('end'), show_market=query.get('market')=='1')
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            except ValueError as error:
                return '400 Bad Request', {'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger,'financial_query_failed','investment-history',error,
                    'Evolução dos investimentos temporariamente indisponível.')
        cash_account=re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/investment-cash-account/([1-9][0-9]{0,17})',path)
        if cash_account:
            from investment_records import current_cash_account
            token=self.session_token(env)
            if not token:
                return '401 Unauthorized', {'error':'Acesso indisponível.'}
            try:
                if env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0'):
                    raise ValueError('Informe somente a conta da operação.')
                with self.queries.finance.connection(token,cash_account[1]) as db:
                    db.execute('BEGIN')
                    result=current_cash_account(db,int(cash_account[2]))
                return '200 OK',result
            except (AccessDenied,FileNotFoundError):
                return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except ValueError as error:
                return '400 Bad Request',{'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', 'cash-account', error,
                    'Consulta da conta vinculada temporariamente indisponível.')
        investments=re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/(investments|investment-note-accounts)',path)
        if investments:
            action=investments[2]
            token=self.session_token(env)
            if not token:return '401 Unauthorized',{'error':'Entre novamente.'}
            if action=='investment-note-accounts' and (
                env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0')
            ):
                return '400 Bad Request', {'error':'Parâmetros não permitidos.'}
            try:
                with self.queries.finance.bound(token,investments[1]) as (db,context):
                    if action=='investment-note-accounts':
                        from investment_notes import eligible_accounts
                        return '200 OK',eligible_accounts(db)
                    from investment_records import snapshot
                    return '200 OK',snapshot(db)
            except (AccessDenied,FileNotFoundError):return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', action, error,
                    'Consulta de investimentos temporariamente indisponível.')
        templates=re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/entry-templates',path)
        if templates:
            try:
                pairs=parse_qsl(env.get('QUERY_STRING',''),keep_blank_values=True,strict_parsing=True)
                if len(pairs)!=2 or {k for k,_ in pairs}!={'scope','q'}:raise ValueError('Informe a busca e o tipo de lançamento.')
                query=dict(pairs);token=self.session_token(env)
                if not token:raise AccessDenied('Sessão indisponível.')
                return '200 OK',self.queries.entry_templates(token,templates[1],query['scope'],query['q'])
            except (AccessDenied,FileNotFoundError):return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except ValueError as error:return '400 Bad Request',{'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', 'entry-templates', error,
                    'Modelos temporariamente indisponíveis.')
        if path=='/api/beta/session':
            if env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0'):
                return '400 Bad Request',{'error':'Parâmetros não permitidos.'}
            token=self.session_token(env)
            if token is None:return '401 Unauthorized',{'error':'Acesso indisponível.'}
            try:return '200 OK',self.queries.session(token)
            except (AccessDenied,FileNotFoundError):return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'session_query_failed', 'session', error,
                    'Consulta temporariamente indisponível.')
        schedule=re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/budget-schedule/([0-9]{4})/([1-9][0-9]{0,18})',path)
        if schedule:
            query=env.get('QUERY_STRING','')
            if query not in ('','kind=income','kind=expense') or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0') or int(schedule[3])>2**63-1:
                return '400 Bad Request',{'error':'Parâmetros não permitidos.'}
            token=self.session_token(env)
            if not token:return '401 Unauthorized',{'error':'Acesso indisponível.'}
            try:return '200 OK',self.queries.budget_schedule(token,schedule[1],schedule[2],int(schedule[3]),query[5:] or None)
            except (AccessDenied,FileNotFoundError):return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except ValueError as error:return '400 Bad Request',{'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', 'budget-schedule', error,
                    'Meta por meses temporariamente indisponível.')
        fixed=re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/card-fixed-entry/([1-9][0-9]{0,17})/([1-9][0-9]{0,9})',path)
        if fixed:
            if env.get('QUERY_STRING') or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0'):
                return '400 Bad Request',{'error':'Parâmetros não permitidos.'}
            token=self.session_token(env)
            if token is None:return '401 Unauthorized',{'error':'Acesso indisponível.'}
            try:return '200 OK',self.queries.card_fixed_entry(token,fixed[1],int(fixed[2]),int(fixed[3]))
            except (AccessDenied,FileNotFoundError):return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except ValueError as error:return '400 Bad Request',{'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', 'card-fixed-entry', error,
                    'Consulta temporariamente indisponível.')
        budget_suggestion=re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/budget-suggestion/([0-9]{4}-[0-9]{2})',path)
        if budget_suggestion:
            try:
                pairs=parse_qsl(env.get('QUERY_STRING',''),keep_blank_values=True,strict_parsing=True,max_num_fields=2)
                values=dict(pairs)
                if len(values)!=len(pairs) or values.keys()-{'category_id','kind'} or values.get('kind') not in (None,'income','expense') or 'category_id' not in values or not pairs or pairs[0][0]!='category_id' or not re.fullmatch(r'[1-9][0-9]{0,17}',pairs[0][1]) or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0'):raise ValueError('Parâmetros não permitidos.')
                token=self.session_token(env)
                if token is None:raise AccessDenied('Acesso indisponível.')
                return '200 OK',self.queries.budget_suggestion(token,budget_suggestion[1],budget_suggestion[2],int(pairs[0][1]),kind=values.get('kind'))
            except (AccessDenied,FileNotFoundError):return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except ValueError as error:return '400 Bad Request',{'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', 'budget-suggestion', error,
                    'Consulta temporariamente indisponível.')
        dashboard = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/(dashboard|dashboard-recent)',path)
        if dashboard:
            from datetime import date
            token=self.session_token(env)
            if not token:return '401 Unauthorized',{'error':'Acesso indisponível.'}
            try:
                recent=dashboard[2]=='dashboard-recent'
                allowed={'account','card','category','subcategory','contact'} if recent else set()
                dates={'start','end'}
                pairs=parse_qsl(env.get('QUERY_STRING',''),keep_blank_values=True,strict_parsing=True,max_num_fields=2+len(allowed))
                values=dict(pairs)
                if (len(pairs)!=len(values) or not dates<=values.keys() or values.keys()-(allowed|dates) or
                    any(not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',values[key]) for key in dates) or
                    env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0')):
                    raise ValueError('Informe uma data inicial e uma data final válidas.')
                try:
                    start,end=(date.fromisoformat(values[key]) for key in ('start','end'))
                except ValueError:
                    raise ValueError('Informe uma data inicial e uma data final válidas.') from None
                if recent:
                    filters={key:values[key] for key in values.keys()&allowed}
                    if any(not re.fullmatch(r'0|[1-9][0-9]{0,17}',value) or
                           (value=='0' and key in {'account','card'}) for key,value in filters.items()):
                        raise ValueError('Filtro de lançamento inválido.')
                    return '200 OK',self.queries.dashboard_recent(token,dashboard[1],start,end,
                        **{key:int(value) for key,value in filters.items()})
                return '200 OK',self.queries.dashboard(token,dashboard[1],start,end)
            except (AccessDenied,FileNotFoundError):return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except ValueError as error:return '400 Bad Request',{'error':str(error)}
            except Exception as error:
                return '503 Service Unavailable',record_failure(logger,'financial_query_failed',dashboard[2],error,
                    'Análises financeiras temporariamente indisponíveis.')
        analysis = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/(wealth-history|card-cycle/([1-9][0-9]{0,17}))', path)
        if analysis:
            try:
                pairs=parse_qsl(env.get('QUERY_STRING',''),keep_blank_values=True,strict_parsing=True,max_num_fields=3)
                values=dict(pairs)
                allowed={'day'} if analysis[3] else {'month','account_id','start_month'}
                if len(pairs)!=len(values) or values.keys()-allowed or env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH','') not in ('','0'):raise ValueError('Parâmetros não permitidos.')
                token=self.session_token(env)
                if token is None:raise AccessDenied('Acesso indisponível.')
                if analysis[3]:result=self.queries.card_cycle(token,analysis[1],int(analysis[3]),values.get('day',''))
                else:result=self.queries.wealth_history(token,analysis[1],values.get('month',''),values.get('account_id',''),values.get('start_month',''))
                return '200 OK',result
            except (AccessDenied,FileNotFoundError):return '401 Unauthorized',{'error':'Acesso indisponível.'}
            except ValueError as error:return '400 Bad Request',{'error':str(error)}
            except Exception as error:
                action='card-cycle' if analysis[3] else 'wealth-history'
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', action, error,
                    'Consulta temporariamente indisponível.')
        import_match = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/imports/result', path)
        if import_match:
            if env.get('QUERY_STRING'):
                try:
                    pairs = parse_qsl(env.get('QUERY_STRING', ''), keep_blank_values=True,
                                      strict_parsing=True, max_num_fields=1)
                except ValueError:
                    return '400 Bad Request', {'error': 'Parâmetros não permitidos.'}
                if len(pairs) != 1 or pairs[0][0] != 'preview_id' or not re.fullmatch(r'[A-Za-z0-9_-]{32}', pairs[0][1]):
                    return '400 Bad Request', {'error': 'Parâmetros não permitidos.'}
                preview_id = pairs[0][1]
            else:
                return '400 Bad Request', {'error': 'Lote inválido.'}
            if env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH', '') not in ('', '0'):
                return '400 Bad Request', {'error': 'Parâmetros não permitidos.'}
            token = self.session_token(env)
            if token is None:
                return '401 Unauthorized', {'error': 'Acesso indisponível.'}
            try:
                result = self.queries.import_result(token, import_match.group(1), preview_id)
                if result is None:
                    return '404 Not Found', {'error': 'Lote não encontrado.'}
                return '200 OK', result
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error': 'Acesso indisponível.'}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', 'import-result', error,
                    'Consulta temporariamente indisponível.')
        search_match = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/(movement-search|audit)', path)
        if search_match:
            workspace, resource = search_match.groups()
            name = 'movement_search' if resource == 'movement-search' else 'audit'
            query = getattr(self.queries, name, None)
            if query is None:
                return '404 Not Found', {'error': 'Recurso indisponível.'}
            try:
                if name == 'movement_search':
                    from planning_search import MOVEMENT_COLUMN_FILTERS
                    pairs = parse_qsl(env.get('QUERY_STRING', ''), keep_blank_values=True,
                                      strict_parsing=True, max_num_fields=18+len(MOVEMENT_COLUMN_FILTERS))
                    if len(pairs) != len({key for key, _ in pairs}):
                        raise ValueError()
                    allowed = {'scope','q','start','end','account_id','contact_id','method_id',
                               'movement_id','category_id','kind','state','minimum','maximum',
                               'before_day','before_id','before_key',*MOVEMENT_COLUMN_FILTERS}
                    if any(key not in allowed for key, _ in pairs):
                        raise ValueError()
                    filters = {}
                    for key, value in pairs:
                        filters[key] = [value]
                    if env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH', '') not in ('', '0'):
                        raise ValueError()
                else:
                    params = env.get('QUERY_STRING', '')
                    if params:
                        pairs = parse_qsl(params, keep_blank_values=True, strict_parsing=True,
                                          max_num_fields=1)
                        if len(pairs) != 1 or pairs[0][0] != 'before':
                            raise ValueError()
                        if not re.fullmatch(r'[1-9][0-9]{0,18}', pairs[0][1]):
                            raise ValueError()
                        before = int(pairs[0][1])
                        if before > 2**63 - 1:
                            raise ValueError()
                    else:
                        before = None
                token = self.session_token(env)
                if token is None:
                    return '401 Unauthorized', {'error': 'Acesso indisponível.'}
                result = query(token, workspace, filters) if name == 'movement_search' else query(token, workspace, before)
                return '200 OK', result
            except ValueError as error:
                return '400 Bad Request', {'error': str(error) or 'Parâmetros não permitidos.'}
            except (AccessDenied, FileNotFoundError):
                return '401 Unauthorized', {'error': 'Acesso indisponível.'}
            except Exception as error:
                return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', resource, error,
                    'Consulta temporariamente indisponível.')
        occurrence = r'occurrence/(income|expense|transfer)/([1-9][0-9]{0,17})/([1-9][0-9]{0,8})'
        resources = '|'.join(('accounts', 'planned', 'cards', 'deleted', 'import-history', *self.CATALOGS,
                              r'(?:statement|budget|budget-details|export|excel)/([0-9]{4}-[0-9]{2})', occurrence,
                              r'(?:card-invoices|card-purchases|card-purchase|card-payments|card-purchase-credits|card-export|card-statement|card-members)/([1-9][0-9]{0,18})'))
        match = re.fullmatch(r'/api/workspaces/([0-9a-f-]{36})/(' + resources + ')', path)
        if not match:
            return '404 Not Found', {'error': 'Recurso indisponível.'}
        workspace, resource, month, kind, series_id, number, card_id = match.groups()
        name = ('occurrence' if kind else resource.split('/')[0].replace('-', '_') if month
                else resource.split('/')[0].replace('-', '_') if card_id else
                {'accounts': 'list', 'planned': 'plans', 'cards': 'cards', 'deleted': 'deleted',
                 'import-history': 'import_history'}.get(resource, 'catalog'))
        query = getattr(self.queries, name, None)
        if query is None:
            return '404 Not Found', {'error': 'Recurso indisponível.'}
        params = env.get('QUERY_STRING', '')
        try:
            history = name in ('card_purchases', 'card_payments', 'card_purchase_credits')
            if params and name not in ('statement', 'export', 'excel', 'budget_details', 'card_statement','card_export','import_history','card_purchase','card_invoices') and not history:
                raise ValueError()
            if name == 'card_purchase':
                if params not in ('','schedule=1'):
                    raise ValueError()
                filters = {'schedule':True} if params else {}
            elif name == 'card_invoices':
                pairs = parse_qsl(params, keep_blank_values=True, strict_parsing=True, max_num_fields=1)
                filters = {}
                if pairs:
                    key,value = pairs[0]
                    if key != 'after_month' or not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])',value):
                        raise ValueError()
                    filters['after_month'] = value
            elif name == 'import_history':
                pairs = parse_qsl(params, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
                filters = dict(pairs)
                scope = filters.get('scope','ledger')
                identifier = {'card':'card_id','ledger':'account_id'}.get(scope)
                if len(pairs)!=len(filters) or not identifier or filters.keys()-{'scope',identifier}:
                    raise ValueError()
                if identifier in filters:
                    value=filters[identifier]
                    if not re.fullmatch(r'[1-9][0-9]{0,18}',value) or int(value)>2**63-1:
                        raise ValueError()
                    filters[identifier]=int(value)
            elif name=='card_export':
                pairs=parse_qsl(params,keep_blank_values=True,strict_parsing=True,max_num_fields=3)
                values=dict(pairs)
                if len(pairs)!=len(values) or values.keys()-{'format','layout','month'}:raise ValueError()
                if 'layout' in values:values['layout'] = SpreadsheetImport.export_layout(values['layout'])
                if values.get('format','xlsx') not in ('xlsx','csv') or values.get('layout','detail') not in ('detail','spreadsheet'):raise ValueError()
                filters={'format':values.get('format','xlsx')}
                if 'layout' in values:filters['layout']=values['layout']
                if 'month' in values:
                    if values.get('layout')!='spreadsheet' or not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])',values['month']):raise ValueError()
                    filters['month']=values['month']
            elif name == 'card_statement':
                text_filters = ('kind_query','amount_query','balance_query','installment_query','card_query','category_query','contact_query')
                pairs=parse_qsl(params,keep_blank_values=True,strict_parsing=True,max_num_fields=8+len(text_filters))
                values=dict(pairs)
                if len(pairs)!=len(values) or values.keys()-{'month','offset','q','state','order','include_planned','day_query','due_query',*text_filters} or not re.fullmatch(r'[0-9]{4}-[0-9]{2}',values.get('month','')): raise ValueError()
                raw=values.get('offset','0')
                if not re.fullmatch(r'[0-9]{1,6}',raw) or int(raw)>100000: raise ValueError()
                filters=dict(month=values['month'],offset=int(raw))
                q=values.get('q','');state=values.get('state','');order=values.get('order','asc')
                if len(q)>160 or state not in ('','planned','confirmed','reconciled') or order not in ('asc','desc','chronological','chronological_desc'):raise ValueError()
                planned=values.get('include_planned','0')
                if planned not in ('0','1'):raise ValueError()
                for key in ('day_query','due_query'):
                    value = values.get(key, '')
                    if not re.fullmatch(r'(?:[0-9/]{0,10}|[0-9]{4}-[0-9]{2}-[0-9]{2})', value):
                        raise ValueError()
                    filters[key] = value
                for key in text_filters:
                    value = values.get(key, '')
                    if len(value) > 160:
                        raise ValueError()
                    filters[key] = value
                filters.update(q=q,state=state,order=order,include_planned=planned=='1')
            elif name in ('card_purchases','card_payments'):
                columns = {'day_query','description_query','state_query','installment_query','amount_query'} if name == 'card_purchases' else {'origin_query','invoice_query','amount_query'}
                pairs = parse_qsl(params, keep_blank_values=True, strict_parsing=True,max_num_fields=1+len(columns))
                filters = dict(pairs)
                if (len(pairs)!=len(filters) or filters.keys()-{'before',*columns}
                        or any(len(value)>160 for value in filters.values())):
                    raise ValueError()
                if 'before' in filters:
                    before=filters['before']
                    if not re.fullmatch(r'[1-9][0-9]{0,18}',before) or int(before)>2**63-1:
                        raise ValueError()
                    filters['before']=int(before)
            elif history and params:
                pairs = parse_qsl(params, keep_blank_values=True, strict_parsing=True, max_num_fields=1)
                if len(pairs) != 1:
                    raise ValueError()
                key, value = pairs[0]
                if key != 'before' or not re.fullmatch(r'[1-9][0-9]{0,18}', value) or int(value) > 2**63 - 1:
                    raise ValueError()
                filters = {'before':int(value)}
            else:
                if name in ('export','excel'):
                    pairs=parse_qsl(params,keep_blank_values=True,strict_parsing=True,max_num_fields=12)
                    values=dict(pairs)
                    if len(pairs)!=len(values):raise ValueError()
                    layout=values.pop('layout',None)
                    layout = SpreadsheetImport.export_layout(layout)
                    if layout is not None and layout not in ('detail','spreadsheet'):raise ValueError()
                    from urllib.parse import urlencode
                    filters=self.statement_filters(urlencode(values))
                    if layout is not None:filters['layout']=layout
                else:
                    filters = self.budget_filters(params) if name == 'budget_details' else self.statement_filters(params)
        except ValueError:
            return '400 Bad Request', {'error': 'Parâmetros não permitidos.'}
        if env.get('HTTP_TRANSFER_ENCODING') or env.get('CONTENT_LENGTH', '') not in ('', '0'):
            return '400 Bad Request', {'error': 'Parâmetros não permitidos.'}
        token = self.session_token(env)
        if token is None:
            return '401 Unauthorized', {'error': 'Acesso indisponível.'}
        try:
            if name == 'catalog':
                result = query(token, workspace, resource)
            elif month:
                result = query(token, workspace, month, **filters)
            elif kind:
                result = query(token, workspace, kind, int(series_id), int(number))
            elif card_id:
                result = query(token, workspace, int(card_id), **filters)
            elif name == 'import_history':
                result = query(token, workspace, **filters)
            else:
                result = query(token, workspace)
        except StatementFilterError as error:
            return '400 Bad Request', {'error': str(error)}
        except (AccessDenied, FileNotFoundError):
            return '401 Unauthorized', {'error': 'Acesso indisponível.'}
        except ValueError:
            return '400 Bad Request', {'error':'Os parâmetros da consulta são inválidos. Confira os filtros e o período selecionado.'}
        except Exception as error:
            return '503 Service Unavailable', record_failure(logger, 'financial_query_failed', name, error,
                'Consulta temporariamente indisponível.')
        return '200 OK', result

    @staticmethod
    def budget_filters(params):
        pairs = parse_qsl(params, keep_blank_values=True, strict_parsing=True, max_num_fields=4)
        values = dict(pairs)
        if len(pairs) != len(values) or values.keys() - {'category', 'kind', 'offset', 'scope'}:
            raise ValueError()
        category = values.get('category', '')
        kind = values.get('kind')
        scope = values.get('scope')
        if scope is not None and (scope != 'direct' or category == 'none'):
            raise ValueError()
        if category == 'none':
            if kind not in ('expense', 'income'):
                raise ValueError()
        elif not re.fullmatch(r'[1-9][0-9]{0,18}', category) or int(category) > 2**63-1 or kind not in (None,'income','expense'):
            raise ValueError()
        else:
            category = int(category)
        offset = values.get('offset', '0')
        if not re.fullmatch(r'0|[1-9][0-9]{0,8}', offset):
            raise ValueError()
        return dict(category=category, kind=kind, offset=int(offset), direct=scope == 'direct')

    @staticmethod
    def statement_filters(params):
        filters = {}
        text_fields = ('description', 'column_date', 'column_account', 'column_status', 'column_category', 'column_amount', 'column_balance', 'column_contact')
        for name, value in parse_qsl(params, keep_blank_values=True, strict_parsing=True, max_num_fields=12):
            if name in filters or name not in ('account_id', 'category', 'order', 'include_planned', *text_fields):
                raise ValueError()
            if name in text_fields:
                if not 1 <= len(value.strip()) <= 160:
                    raise ValueError()
                filters[name] = value.strip()
            elif name == 'include_planned':
                if value not in ('0','1'): raise ValueError()
                filters[name] = value == '1'
            elif name == 'order':
                if value not in ('asc', 'desc'):
                    raise ValueError()
                filters[name] = value
            elif name == 'category' and value == 'none':
                filters[name] = value
            elif re.fullmatch(r'[1-9][0-9]{0,18}', value) and int(value) <= 2**63 - 1:
                filters[name] = int(value)
            else:
                raise ValueError()
        return filters

    def session_token(self, env):
        cookie = env.get('HTTP_COOKIE', '')
        if len(cookie) > 4096:
            return None
        values = []
        for part in cookie.split(';'):
            name, sep, value = part.strip().partition('=')
            if sep and name == self.COOKIE:
                values.append(value)
        if len(values) != 1 or not re.fullmatch(r'[A-Za-z0-9_-]{43}', values[0]):
            return None
        return values[0]
