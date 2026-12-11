"""Cadastro de classe pelo registro CVM e preservação do fundo já identificado."""
from io import BytesIO
import sqlite3
from unittest.mock import patch
from zipfile import ZipFile

from fund_registration import find_cvm, issue, registered, save_position
from investment_income_calendar import FUND_CLASSES as CALENDAR_CLASSES
from investment_records import save, snapshot
from investment_valuation import valuation_points

for category,expected in (('Ações','Fundo de ações'), ('Cambial','Fundo cambial'), ('FMP-FGTS','FMP-FGTS'),
                          ('Multimercado','Fundo multimercado'), ('Renda Fixa','Fundo de renda fixa'),
                          ('','Fundo'), ('Categoria desconhecida','Fundo')):
    fixture=BytesIO()
    with ZipFile(fixture,'w') as archive:
        head='CNPJ_Classe;ID_Registro_Fundo;Denominacao_Social;Situacao;Classificacao\n'
        row='12.345.678/0001-95;1;Exemplo QA;EM FUNCIONAMENTO NORMAL;'+category+'\n'
        archive.writestr('registro_classe.csv',(head+row).encode('latin1'))
    with patch('fund_registration.registry_payload',return_value=fixture.getvalue()):
        found=find_cvm('12345678000195')
    assert found['asset_class']==expected and expected in CALENDAR_CLASSES
    with sqlite3.connect(':memory:') as db:
        db.execute("CREATE TABLE accounts(id INTEGER PRIMARY KEY,name,active,account_type)")
        db.execute("INSERT INTO accounts VALUES(1,'Conta QA',1,'investment')")
        fields=dict(account=1, day='2026-12-01', quantity='4',average_price='10',fund_proof=issue(found,'token','local'))
        asset=save_position(db, fields,'token','local')['asset_id']
        save(db,'quote-add',dict(asset=asset, day=fields['day'],price='12',source='QA'))
        assert registered(db,'cnpj',found['cnpj'])['asset_class']==expected
        point,=valuation_points(db,[fields['day']],include_holdings=True)
        assert point['holdings'][0]['cents']==4800 and point['holdings'][0]['cost_cents']==4000
        db.execute("UPDATE investment_assets SET kind='Fundo' WHERE id=?",(asset,))
        assert save_position(db,dict(fields,day='2026-12-02'),'token','local')['asset_id']==asset
        assets=snapshot(db)['assets']
        assert len(assets)==1 and assets[0]['kind']=='Fundo'
print('APROVADO: cinco categorias da CVM, fallback, posição, custo, cotação e classe antiga preservada.')
