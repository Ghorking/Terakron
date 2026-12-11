"""Exercita os vínculos com o extrato sem criar lançamentos financeiros."""
import sqlite3
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parent/'runtime'))
from investment_review import review,save_review
from investment_notes import FinanceValidationError
from investment_valuation import note_deltas

class Carteira(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.executescript("""
        CREATE TABLE investment_positions(account,asset,day,quantity);
        CREATE TABLE investment_quotes(asset,day,price,source);
        CREATE TABLE movements(id INTEGER PRIMARY KEY,account_id,day,cents,description,transfer_id,deleted);
        INSERT INTO movements VALUES(1,2,'2026-11-12',1200,'Dividendos ABCD3',NULL,0),(2,3,'2026-11-12',200,'Outro',NULL,0),(3,2,'2026-11-12',300,'Transferência',4,0);
        CREATE TABLE investment_assets(id INTEGER PRIMARY KEY,name,kind,active);
        INSERT INTO investment_assets VALUES(1,'Exemplo','Ação',1);
        CREATE TABLE investment_asset_identifiers(asset,field,value);
        INSERT INTO investment_asset_identifiers VALUES(1,'ticker','ABCD3');
        CREATE TABLE investment_notes(id,number,account_id,trading_day,fees_cents,withholding_cents,trades_json);
        INSERT INTO investment_notes VALUES(1,'100',2,'2026-11-12',30,4,'[{"security":"PAPEL ABCD3F ON","side":"C","market":"fracionario","quantity":7,"gross_cents":700}]');
        """)
    def read(self,section,account=2):
        return review(self.db,section,'2026-11',account,date(2026,12,1),'QA')
    def test_link(self):
        save_review(self.db,'invest-suggestions',dict(enabled=True),'QA')
        self.assertFalse(review(self.db,'automacoes','2026-11',2,date(2026,12,1),'vizinho')['enabled'])
        credit,=self.read('proventos')['credits']
        self.assertTrue(credit.pop('suggested'))
        for _ in range(2):save_review(self.db,'payout-link',dict(credit,asset=1))
        self.assertEqual(self.read('proventos')['credits'],[])
        self.assertEqual(self.read('ir')['payouts'][0]['cents'],1200)
        self.assertEqual(self.read('ir',3)['payouts'],[])
        with self.assertRaises(FinanceValidationError):save_review(self.db,'payout-link',dict(credit,cents=100,asset=1))
        save_review(self.db,'payout-unlink',dict(credit,asset=1))
        self.assertEqual(self.read('proventos')['payouts'],[])
        self.assertEqual(self.db.execute('SELECT count(*) FROM movements').fetchone(),(3,))
    def test_return(self):
        from investment_review import portfolio_return
        self.db.execute('ALTER TABLE investment_notes ADD COLUMN net_cents')
        self.db.execute('UPDATE investment_notes SET net_cents=-700')
        self.db.execute("INSERT INTO investment_positions VALUES(2,1,'2026-10-15','10')")
        self.db.execute("INSERT INTO investment_quotes VALUES(1,'2026-10-31','1','QA')")
        self.db.execute("INSERT INTO investment_quotes VALUES(1,'2026-11-30','2','QA')")
        r=portfolio_return(self.db,date(2026,11,1),date(2026,11,30),2)
        self.assertEqual((r['start'],r['end'],r['flow'],r['gain']),(1000,3400,700,1700))
        self.assertAlmostEqual(r['value'],1700/1420*100)
        self.assertEqual(self.read('historico')['operations'][0]['cents'],-700)
    def test_month(self):
        note,=self.read('ir')['notes']
        self.assertEqual((note['buys'],note['regular'],note['day_trade']),(700,4,0))
        self.assertEqual(note_deltas(self.db,'2026-11-30')[0][3],7)
        self.assertEqual(note_deltas(self.db,'2026-10-31'),[])
        with patch('investment_review._rate',side_effect=OSError):
            self.assertTrue(all(s['value'] is None for s in self.read('indices')['series']))
        with patch('investment_review._rate',return_value=-0.25):
            self.assertTrue(all(s['value']==-0.25 for s in self.read('indices')['series']))
    def test_asset_history_matches_unique_ticker_inside_note_description(self):
        result=review(self.db,'historico','2026-11',2,date(2026,12,1),'QA',asset=1)
        self.assertEqual([(r['number'],r['cents']) for r in result['operations']], [('100',-700)])
        self.assertEqual(result['operations'][0]['quantity'],7)
        self.db.execute("INSERT INTO investment_assets VALUES(2,'Outro','Ação',1)")
        self.db.execute("INSERT INTO investment_asset_identifiers VALUES(2,'ticker','ABCD3')")
        result=review(self.db,'historico','2026-11',2,date(2026,12,1),'QA',asset=1)
        self.assertEqual(result['operations'],[])
        result=review(self.db,'historico','2026-11',3,date(2026,12,1),'QA',asset=1)
        self.assertEqual(result['operations'],[])
    def test_asset_history_splits_day_trade_without_changing_gross_total(self):
        self.db.execute('UPDATE investment_notes SET trades_json=?',('''[{"security":"PAPEL ABCD3F ON","side":"C","market":"fracionario","quantity":7,"day_trade_quantity":2,"unit_price":"1.00","gross_cents":701,"fee_cents":3},{"security":"PAPEL ABCD3F ON","side":"V","market":"fracionario","quantity":3,"day_trade_quantity":2,"unit_price":"1.00","gross_cents":300,"fee_cents":2}]''',))
        rows=review(self.db,'historico','2026-11',2,date(2026,12,1),'QA',asset=1)['operations']
        self.assertEqual([(r['label'],r['quantity'],r['cents']) for r in rows],
                         [('Compra · Day trade',2,-200),('Compra',5,-501),('Venda · Day trade',2,200),('Venda',1,100)])
        self.assertEqual(sum(r['cents'] for r in rows),-401)
        general=self.read('historico')['operations']
        self.assertEqual([(r['label'],r['cents']) for r in general],[('Compra',-701),('Venda',300)])
if __name__=='__main__':unittest.main()

