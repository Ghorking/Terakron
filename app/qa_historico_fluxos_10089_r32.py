"""Conferência do histórico para o resumo financeiro com notas fictícias."""
from datetime import date
import sqlite3

from audit_trail import AuditTrail
from investment_notes import confirm_note
from investment_records import save
from investment_review import review
from types import SimpleNamespace
from hashlib import sha256

def main():
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE accounts(id INTEGER PRIMARY KEY, active INTEGER, account_type TEXT)')
        db.executemany("INSERT INTO accounts VALUES(?,1,'investment')",[(1,),(2,)])
        AuditTrail.register(db,SimpleNamespace(audit_actor='teste',audit_action='teste'))
        save(db,'asset-add',dict(name='Fictício FII',asset_class='FII'))
        for account,number,day in [(1,'123','2025-03-31'),(2,'456','2025-03-31'),(1,'789','2026-04-01')]:
            trades=[dict(security='Fictício FII',asset_id=1,market='vista',side='C',quantity=1,
                         gross_cents=4950,fee_cents=50) for _ in range(2)]
            note=dict(account_id=account,broker='XP',number=number,trading_day=day,settlement_day=day,
                      document_sha256=sha256(number.encode()).hexdigest(),reported_net_cents=-10000,
                      fees_cents=100,withholding_cents=0,trades=trades)
            confirm_note(db,note,'teste')
        from investment_corporate_events import save as corporate_event
        from investment_valuation import valuation_points
        save(db,'asset-add',dict(name='Fundo teste B',asset_class='FII'))
        for number,side,quantity,gross,fees,day in [
                ('701','C',10,20000,200,'2025-05-01'),('702','V',4,10000,180,'2025-05-02')]:
            trade=dict(security='Fundo teste B',asset_id=2,market='vista',side=side,quantity=quantity,
                       gross_cents=gross,fee_cents=fees)
            confirm_note(db,dict(account_id=1,broker='XP',number=number,trading_day=day,settlement_day=day,
                         document_sha256=sha256(number.encode()).hexdigest(),reported_net_cents=(gross if side=='V' else -gross)-fees,
                         fees_cents=fees,withholding_cents=0,trades=[trade]),'teste')
        corporate_event(db,dict(event_type='transfer',account='1',target_account='2',asset='2',
                                day='2025-05-03',quantity='2'))
        item,=valuation_points(db,['2025-05-31'],asset_id=2,include_holdings=True)
        assert {r['account']:r['cost_cents'] for r in item['holdings']}=={1:8080,2:4040},item
        def without_fees(account):
            return review(db,'custos-posicao','2025-05',account,date(2026,5,1),asset=2)['positions']
        assert {r['account']:r['cost_cents'] for r in without_fees(None)}=={1:8000,2:4000}
        assert without_fees(2)==[dict(account=2,quantity='2',cost_cents=4000)]
        # Resultado realizado: a compra custou 20,20 por unidade e somente quatro foram vendidas.
        def realized(month,account=None):
            return review(db,'resultado-vendas',month,account,date(2026,5,1),asset=2)['accounts']
        def transfer_status(account,month='2025-05'):
            return review(db,'historico',month,account,date(2026,5,1),asset=2)['unpriced_transfer']
        assert transfer_status(1) and transfer_status(2)
        assert not transfer_status(None) and not transfer_status(1,'2025-04')
        assert realized('2025-04')=={}
        assert realized('2025-05')=={1:dict(sales=1,proceeds=9820,cost=8080,gain=1740)}
        assert realized('2025-05',2)=={}
        # Duas vendas manuais do mesmo ativo, na mesma data, precisam de créditos distintos.
        db.executescript('''
            CREATE TABLE investment_disposals(id INTEGER PRIMARY KEY, account INTEGER, asset INTEGER,
                day TEXT, quantity TEXT, cents INTEGER, entry_id INTEGER);
            INSERT INTO investment_disposals VALUES(1,2,2,'2025-06-01','1',2500,7001),
                (2,2,2,'2025-06-01','1',1800,7002);
        ''')
        assert realized('2025-06',2)=={2:dict(sales=2,proceeds=4300,cost=4040,gain=260)}
        save(db,'position-add',dict(account='2',asset='2',day='2025-07-01',quantity='8'))
        db.execute("INSERT INTO investment_disposals VALUES(3,2,2,'2025-07-02','1',2500,7003)")
        assert realized('2025-07',2)=={2:dict(sales=3,proceeds=6800,cost=None,gain=None)}
        db.execute('DROP TABLE investment_disposals')
        save(db,'position-add',dict(account='1',asset='1',day='2025-04-01',quantity='2'))
        save(db,'position-add',dict(account='1',asset='1',day='2026-02-01',quantity='3'))
        rows=review(db,'historico','2026-03',1,date(2026,5,1),asset=1)
        assert rows['as_of']=='2026-03-31'
        buy,=[op for op in rows['operations'] if op.get('note')]
        assert buy['settlement']=='2025-03-31'
        assert (buy['account'],buy['number'],buy['cents'],buy['fee_cents'],buy['executions'])==(1,'123',-9900,100,2)
        snapshots=[op['unpriced_adjustment'] for op in rows['operations'] if op.get('snapshot')]
        assert snapshots==[True,False],snapshots
        assert len([o for o in review(db,'historico','2026-03',None,date(2026,5,1),asset=1)['operations'] if o.get('note')])==2
        print('APROVADO: notas confirmadas, rateio acumulado sem duplicação, conta, corte histórico e posição informada.')
if __name__=='__main__':
    main()

