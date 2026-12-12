"""Read-only monthly book wealth; one bounded monthly aggregate, no forecasts."""
from datetime import date,timedelta
import re
from account_dates import today_in_sao_paulo


class WealthHistory:
    @staticmethod
    def report(db,month,account_id='',*,today=None,start_month='',include_monthly=False,include_account_sides=False):
        today=today if today is not None else today_in_sao_paulo()
        if not isinstance(month,str) or not re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])',month):raise ValueError('Informe um mês válido.')
        end=date.fromisoformat(month+'-01')
        if end>today.replace(day=1):raise ValueError('A evolução realizada não admite mês futuro.')
        if not isinstance(account_id,str) or (account_id and not re.fullmatch(r'[1-9][0-9]{0,17}(?:,[1-9][0-9]{0,17})*',account_id)):
            raise ValueError('Seleção de contas inválida.')
        ids=tuple(dict.fromkeys(int(part) for part in account_id.split(',') if part))
        identity=ids[0] if len(ids)==1 else None
        final_index=end.year*12+end.month-1
        first_index=max(12,final_index-11)
        if start_month:
            if not re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])', start_month):
                raise ValueError('Informe o mês inicial.')
            initial = date.fromisoformat(start_month + '-01')
            first_index = initial.year * 12 + initial.month - 1
            if first_index > final_index:
                raise ValueError('O mês inicial deve ser anterior ou igual ao mês final.')
            if final_index - first_index >= 120:
                raise ValueError('Selecione até 120 meses.')
        def month_day(index):
            year,part=divmod(index,12);return date(year,part+1,1)
        start=month_day(first_index)
        cutoff=min(month_day(final_index+1),today+timedelta(days=1))
        own=not db.in_transaction
        if own:db.execute('BEGIN')
        try:
            scope_args=ids
            placeholders=','.join('?' for _ in ids)
            account_where=f' WHERE a.id IN ({placeholders})' if ids else ''
            movement_where=f' AND account_id IN ({placeholders})' if ids else ''
            account_rows = db.execute(
                '''SELECT a.id,a.name,a.cents,a.initial_day,a.active,c.id IS NOT NULL AND a.cents=0
                   FROM accounts a LEFT JOIN cards c ON c.account_id=a.id'''
                + account_where + ' ORDER BY name COLLATE NOCASE', scope_args)
            accounts = [
                dict(id=i, name=n, initial_cents=c, initial_day=d, active=bool(active), zero_card=bool(zero_card))
                for i, n, c, d, active, zero_card in account_rows
            ]
            if ids and len(ids)!=len(accounts):raise ValueError('Conta indisponível.')
            prior = dict(db.execute(
                'SELECT account_id,COALESCE(sum(cents),0) FROM movements WHERE deleted=0 AND day<?'
                + movement_where + ' GROUP BY account_id', (start.isoformat(), *scope_args)))
            deltas = {
                (month_key, account_key): cents
                for month_key, account_key, cents in db.execute(
                    'SELECT substr(day,1,7),account_id,sum(cents) FROM movements '
                    'WHERE deleted=0 AND day>=? AND day<?'
                    + movement_where + ' GROUP BY substr(day,1,7),account_id',
                    (start.isoformat(), cutoff.isoformat(), *scope_args))
            }
            rows=[]
            accounts_with_history=set(prior)
            pending=any(not a['initial_day'] and not a['zero_card'] for a in accounts)
            for index in range(first_index,final_index+1):
                day=month_day(index);key=day.strftime('%Y-%m');limit=min(month_day(index+1),cutoff)
                for account in accounts:
                    identity_key=account['id']
                    if (key,identity_key) in deltas:
                        accounts_with_history.add(identity_key)
                        prior[identity_key]=prior.get(identity_key,0)+deltas[key,identity_key]
                eligible=[a for a in accounts if (a['initial_day'] and a['initial_day']<limit.isoformat())
                          or (a['zero_card'] and a['id'] in accounts_with_history)]
                known=bool(eligible) and not pending
                balances=[a['initial_cents']+prior.get(a['id'],0) for a in eligible]
                cents=sum(balances) if known else None
                rows.append(dict(month=key,day=(limit-timedelta(days=1)).isoformat(),cents=cents,covered=known,partial=limit<month_day(index+1),accounts_count=len(eligible)))
                if include_account_sides:
                    rows[-1].update(positive_cents=sum(b for b in balances if b>0),
                                    negative_cents=sum(b for b in balances if b<0))
            if include_monthly:
                from budgets import Budgets
                contributions=Budgets._contributions(db)
                flows={
                    (month_key,kind):cents for month_key,kind,cents in db.execute(
                        contributions + ' SELECT substr(day,1,7),kind,sum(cents) FROM contributions'
                        + (' WHERE account_id IN ('+','.join(':a'+str(i) for i in range(len(ids)))+')' if ids else '')
                        + ' GROUP BY 1,2',
                        dict(start=start.isoformat(),end=(cutoff-timedelta(days=1)).isoformat(),**{'a'+str(i):v for i,v in enumerate(ids)}))
                }
                for row in rows:
                    for kind in ('income','expense'):
                        key=(row['month'],kind)
                        row[kind]=flows.get(key,0) if row['covered'] else flows.get(key)
            for account in accounts:
                del account['zero_card']
            return dict(rows=rows,account_id=identity,account_ids=list(ids),accounts=accounts,scope='selection' if len(ids)>1 else 'account' if identity else 'consolidated',
                        basis='Saldos registrados em contas, incluindo cartões e contas inativas com histórico. Somente operações realizadas; transferências internas se neutralizam no consolidado. Não inclui valorização de ativos ainda não registrada nas contas.',
                        warning='Há contas sem data inicial; o patrimônio não pode ser calculado com segurança.' if pending else '')
        finally:
            if own:db.rollback()


def composition(db, month, start_month='', today=None):
    """P_RELATORIO_PATRIMONIO_01 (11/12/2026): patrimônio mensal por natureza.
    Contas (bancos e caixa das corretoras), faturas em aberto (saldo das contas de cartão) e
    investimentos (posições registradas, sem cotação de mercado). Mês sem cobertura fica sem total."""
    today = today if today is not None else today_in_sao_paulo()
    ids = [row[0] for row in db.execute('SELECT id FROM accounts ORDER BY id')]
    card_ids = {row[0] for row in db.execute('SELECT DISTINCT account_id FROM cards WHERE account_id IS NOT NULL')} \
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='cards'").fetchone() else set()
    def side(selection):
        if not selection:
            return None
        return WealthHistory.report(db, month, ','.join(map(str, selection)), today=today, start_month=start_month)['rows']
    accounts, cards = side([i for i in ids if i not in card_ids]), side([i for i in ids if i in card_ids])
    base = accounts or cards or WealthHistory.report(db, month, today=today, start_month=start_month)['rows']
    points = None
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_assets'").fetchone():
        from investment_valuation import valuation_points
        points = valuation_points(db, [row['day'] for row in base], include_sides=True)
    rows = []
    for index, row in enumerate(base):
        bank = accounts[index]['cents'] if accounts else 0
        # Cartão ainda sem movimento no mês não tem fatura em aberto.
        card = (cards[index]['cents'] if cards[index]['cents'] is not None or cards[index]['accounts_count'] else 0) if cards else 0
        if points:
            point = points[index]
            invest = None if point.get('missing') else point['positive_cents'] + point['negative_cents']
        else:
            invest = 0
        values = (bank, card, invest)
        rows.append(dict(month=row['month'], partial=row['partial'], accounts_cents=bank, cards_cents=card,
                         investments_cents=invest, net_cents=None if None in values else sum(values)))
    return dict(rows=rows, basis='Contas: bancos e caixa das corretoras. Faturas em aberto: saldo das contas de cartão. '
                'Investimentos: posições registradas pelo custo e preços cadastrados, sem cotação de mercado do dia.')