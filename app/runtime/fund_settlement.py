"""Preview and record an investment application debit in the selected account."""
from hashlib import sha256
from decimal import Decimal
import json
import re

from account_dates import today_in_sao_paulo, validate_application_initial_day
from audit_trail import AuditTrail
from finance_validation import FinanceValidationError
from fund_registration import (application_average, application_day, invested_cents, record_application,
                               save_position, verify)
from fixed_income_application import fixed_asset, read_terms
from investment_application_assets import CASH_KINDS, identify_asset, read_asset_terms, record_terms
from investment_settlement import table_exists

LINK_TABLES = ('investment_note_settlements','investment_note_irrf_entries',
               'investment_note_external_irrf','investment_fund_debits','investment_disposals','investment_payouts')


def available_conditions(db, entry_expression):
    return ''.join(f' AND NOT EXISTS (SELECT 1 FROM {table} used WHERE used.entry_id={entry_expression})'
                   for table in LINK_TABLES if table_exists(db,table))


def occupied_debit(db, account, date, cents):
    eligible = available_conditions(db, 'e.id').removeprefix(' AND ')
    if not eligible:
        return False
    return bool(db.execute(f'''SELECT 1 FROM lifecycle_entries e
        WHERE e.account_id=? AND e.cents=? AND e.deleted=0 AND e.kind='expense'
          AND ((e.state=1 AND e.expected_day=?) OR (e.state<>1 AND e.realized_day=?))
          AND NOT ({eligible}) LIMIT 1''',(account,cents,date,date)).fetchone())


def page_asset(db, data):
    # r46: aplicação aberta na página de um ativo é gravada nesse mesmo ativo.
    raw=data.get('target_asset')
    if not raw:
        return None
    if not isinstance(raw,str) or not re.fullmatch(r'[1-9][0-9]{0,18}',raw):
        raise FinanceValidationError('Ativo da aplicação inválido.')
    if not db.execute('SELECT 1 FROM investment_assets WHERE id=? AND active=1',(int(raw),)).fetchone():
        raise FinanceValidationError('O ativo desta página não está mais ativo.')
    return int(raw)


def attach_terms(db, asset, fixed):
    # O ativo da página ganha as condições do título quando ainda não as tem e o título não pertence a outro ativo.
    if not table_exists(db,'investment_fixed_titles'):
        return
    key=json.dumps(fixed['key'],ensure_ascii=False,separators=(',',':'))
    if db.execute('SELECT 1 FROM investment_fixed_titles WHERE asset=? OR instrument_key=?',(asset,key)).fetchone():
        return
    terms={field:value for field,value in fixed.items() if field not in ('key','quantity','name')}
    db.execute('INSERT INTO investment_fixed_titles VALUES(?,?,?)',(asset,key,json.dumps(terms,ensure_ascii=False)))


def plan(db, data, token, workspace):
    manual = read_asset_terms(data) if 'asset_terms' in data else None
    fixed = read_terms(data) if 'fixed_terms' in data else None
    instrument = manual or fixed or verify(data.get('fund_proof'),token,workspace)
    raw_account = data['account']
    if not isinstance(raw_account,str) or not re.fullmatch(r'[1-9][0-9]{0,18}',raw_account):
        raise FinanceValidationError('Escolha a conta da aplicação.',field='account')
    account_id=int(raw_account)
    if account_id>=2**63:
        raise FinanceValidationError('Escolha a conta da aplicação.',field='account')
    account=db.execute("""SELECT name,initial_day FROM accounts WHERE id=? AND active=1
                         AND account_type IN ('checking','investment','brokerage')""",(account_id,)).fetchone()
    if not account:
        raise FinanceValidationError('Escolha uma conta de investimento ou corrente ativa.',field='account')
    day=application_day(data['day'])
    validate_application_initial_day(*account,day)
    settlement=application_day(data['settlement_day'],'settlement_day')
    if (fixed or manual) and day>today_in_sao_paulo():
        raise FinanceValidationError('Informe uma data da aplicação até hoje.',field='day')
    if settlement<day:
        raise FinanceValidationError('A liquidação deve ser na data da aplicação ou depois.',field='settlement_day')
    warnings=[]
    if fixed and fixed.get('expiry'):
        if fixed['expiry']<=day.isoformat():
            raise FinanceValidationError('O vencimento do título deve ser posterior à data da aplicação.',field='fixed_expiry')
        if fixed['expiry']==settlement.isoformat():
            shown='/'.join(reversed(fixed['expiry'].split('-')))
            warnings.append(f'A liquidação está igual ao vencimento do título ({shown}). Confira a data de liquidação no comprovante.')
    cents=invested_cents(data['invested_amount'])
    if manual and 'fees_cents' in manual:
        manual['principal_cents'] = cents
        cents += manual['fees_cents']
        if cents > 99999999999999:
            raise FinanceValidationError('O total com custos excede o limite por operação.', field='fees')
    target=page_asset(db,data)
    if fixed or manual:
        asset=target or (identify_asset(db,manual) if manual else fixed_asset(db,fixed))
        if asset and db.execute('SELECT 1 FROM investment_positions WHERE account=? AND asset=? AND day=?',
                                (account_id,asset,day.isoformat())).fetchone():
            raise FinanceValidationError('Já existe uma posição desse ativo na conta e data informadas. Confira a Carteira.')
    future=settlement>today_in_sao_paulo()
    date=settlement.isoformat()
    has_entries=table_exists(db,'lifecycle_entries')
    matches=[]
    if not future and table_exists(db,'movements'):
        join='LEFT JOIN lifecycle_entries e ON e.movement_id=m.id' if has_entries else ''
        unavailable=' AND (e.id IS NULL OR e.deleted=0)' + available_conditions(db,'e.id') if has_entries else ''
        for identity,description in db.execute(
                f'''SELECT m.id,m.description FROM movements m {join}
                    WHERE m.account_id=? AND m.day=? AND m.cents=? AND m.deleted=0 AND m.transfer_id IS NULL
                    {unavailable} ORDER BY m.id LIMIT 51''',(account_id,date,-cents)):
            matches.append(dict(id=f'movement:{identity}', description=description, state='realized'))
    if has_entries:
        unavailable=available_conditions(db,'e.id')
        occurrences=(' AND NOT EXISTS (SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id)'
                     if table_exists(db,'lifecycle_occurrences') else '')
        remaining=51-len(matches)
        if remaining:
            for identity,description in db.execute(
                    f'''SELECT e.id,e.description FROM lifecycle_entries e WHERE e.account_id=? AND e.kind='expense'
                        AND e.state=1 AND e.expected_day=? AND e.cents=? AND e.deleted=0
                        {unavailable}{occurrences} ORDER BY e.id LIMIT ?''',(account_id,date,cents,remaining)):
                matches.append(dict(id=f'entry:{identity}', description=description, state='planned'))
    if len(matches)>50:
        raise FinanceValidationError('Há muitos débitos compatíveis. Confira a conta, a data e o valor no Extrato.')
    if not matches and (manual or (fixed and data['fixed_terms']['kind']=='private')) and has_entries:
        if occupied_debit(db,account_id,date,cents):
            raise FinanceValidationError('O débito correspondente já está vinculado a uma aplicação ou nota. Confira o Extrato antes de salvar.')
    result=dict(account_id=account_id,account=account[0],day=date,application_day=day.isoformat(),
                fund=instrument['name'],cnpj=instrument.get('cnpj'),isin=instrument.get('isin'),
                cents=cents,future=future,matches=matches)
    if warnings:
        result['warnings']=warnings
    if fixed:
        result['fixed']=fixed
    if manual:
        result['manual']=manual
    result['revision']=sha256(json.dumps(result,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return result


def commit(db, data, token, workspace, accounts, check_balance):
    from beta_writes import BetaWrites
    preview=plan(db,data,token,workspace)
    if preview['revision']!=data.get('settlement_revision'):
        raise FinanceValidationError('O Extrato ou os dados da aplicação mudaram. Confira a liquidação novamente.')
    action=data.get('cash_choice')
    candidate=data.get('cash_candidate')
    matches={item['id']:item for item in preview['matches']}
    if action not in ('create','link') or (action=='link' and candidate not in matches):
        raise FinanceValidationError('Escolha um débito compatível ou confirme a criação no Extrato.')
    if action=='create' and (candidate or matches):
        raise FinanceValidationError('Já existe um débito compatível. Selecione o lançamento para vincular.')
    manual,fixed=preview.get('manual'),preview.get('fixed')
    instrument=manual or fixed
    if instrument:
        cost=preview['cents']
        quantity=Decimal(instrument['quantity']) if 'quantity' in instrument else Decimal(cost).scaleb(-2)
        position=dict(account=data['account'],day=data['day'],quantity=format(quantity,'f'))
        if instrument.get('debit_kind','purchase')=='purchase':
            position['average_price']=application_average(cost,quantity)
        asset=page_asset(db,data)
        if asset and fixed:
            attach_terms(db,asset,fixed)
        asset=asset or (identify_asset(db,manual,create=True) if manual else fixed_asset(db,fixed,create=True))
        saved=record_application(db,position,asset,cost,settlement=preview['day'])
        if manual:
            record_terms(db,data,asset,manual)
    else:
        saved=save_position(db,data,token,workspace)
    lifecycle=accounts.entry_lifecycle
    aid=preview['account_id']
    if action=='link':
        origin,raw_id=candidate.split(':')
        entry_id=int(raw_id) if origin=='entry' else lifecycle.adopt(movement_id=int(raw_id))['id']
        state=matches[candidate]['state']
    else:
        cents=preview['cents']
        operation=dict(account_id=aid,kind='expense',amount=f'{cents//100}.{cents%100:02d}',
                       description=((CASH_KINDS[instrument.get('debit_kind','purchase')]+' · '
                                     if instrument else 'Aplicação em fundo · ')+preview['fund'])[:150])
        if preview['future']:
            entry_id=lifecycle.save(dict(operation,state=1,expected_day=preview['day'],
                                         request_key='fund-cash-'+data['request_key']))['id']
            state='planned'
        else:
            before=BetaWrites._balances(db,(aid,))
            movement_id=accounts.add_movement(dict(operation,day=preview['day']))
            entry_id=lifecycle.adopt(movement_id=movement_id)['id']
            check_balance(before,BetaWrites._balances(db,(aid,)))
            state='realized'
    if not table_exists(db,'investment_fund_debits'):
        db.execute('''CREATE TABLE investment_fund_debits(
            account INTEGER NOT NULL, asset INTEGER NOT NULL, day TEXT NOT NULL,
            entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
            PRIMARY KEY(account,asset,day), FOREIGN KEY(account,asset,day)
            REFERENCES investment_fund_applications(account,asset,day))''')
        AuditTrail.install(db,tables=('investment_fund_debits',))
    db.execute('INSERT INTO investment_fund_debits VALUES(?,?,?,?)',
               (aid,saved['asset_id'],data['day'],entry_id))
    return dict(saved,entry_id=entry_id,cash_state=state,cash_choice=action)
