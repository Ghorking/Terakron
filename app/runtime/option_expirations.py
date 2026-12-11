"""Find confirmed brokerage-note positions with an official expiry today or tomorrow."""
from datetime import timedelta
from option_symbols import OPTION_SYMBOL


def expiring_options(db, today, account=None):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_notes'").fetchone():
        return []
    tomorrow = today + timedelta(days=1)
    from investment_note_actions import active_note
    active = active_note(db,'n.id')
    rows = db.execute(f'''
        SELECT n.account_id, a.name,
               json_extract(t.value, '$.instrument.ticker'),
               json_extract(t.value, '$.instrument.expiration_day'),
               json_extract(t.value, '$.instrument.option_type'),
               json_extract(t.value, '$.side'), json_extract(t.value, '$.quantity')
          FROM investment_notes n JOIN accounts a ON a.id=n.account_id
         CROSS JOIN json_each(n.trades_json) t
         WHERE {active} AND n.trading_day<=? AND (? IS NULL OR n.account_id=?)
           AND json_extract(t.value, '$.instrument.category')='Opção'
           AND json_extract(t.value, '$.market') IN ('opcao de compra','opcao de venda')
           AND json_extract(t.value, '$.instrument.expiration_day') IN (?,?)
           AND n.trading_day<=json_extract(t.value, '$.instrument.expiration_day')
        ''', (today.isoformat(), account, account, today.isoformat(), tomorrow.isoformat()))
    balances = {}
    for account_id, name, ticker, expiry, kind, side, quantity in rows:
        if not ticker or not OPTION_SYMBOL.fullmatch(ticker):
            continue
        if side not in ('C','V') or kind not in ('compra','venda') or type(quantity) is not int or quantity<=0:
            continue
        key = expiry, ticker, account_id, name, kind
        balances[key] = balances.get(key,0) + (quantity if side=='C' else -quantity)
    return [dict(expiration=expiry,ticker=ticker,account=account_id,account_name=name,
                 option_type=kind,quantity=quantity,status='hoje' if expiry==today.isoformat() else 'amanhã',
                 position_source='Notas de corretagem importadas')
            for (expiry,ticker,account_id,name,kind),quantity in sorted(balances.items()) if quantity]
