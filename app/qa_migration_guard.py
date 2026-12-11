"""Conferência de migração, incluindo tabelas fora da lista histórica."""
import sqlite3
from migration_guard import MigrationGuard

def fixture():
 db=sqlite3.connect(':memory:');db.execute('CREATE TABLE card_schema(id INTEGER PRIMARY KEY,version INTEGER)');db.execute('INSERT INTO card_schema VALUES(1,8)')
 db.execute('CREATE TABLE budgets(id INTEGER PRIMARY KEY,cents INTEGER,description TEXT)');db.execute("INSERT INTO budgets VALUES(1,12345,'Plano QA')")
 db.execute('CREATE TABLE audit_log(id INTEGER PRIMARY KEY,data TEXT)');db.execute("INSERT INTO audit_log VALUES(1,'Original')")
 db.execute('CREATE TABLE extension_data(id INTEGER PRIMARY KEY,value BLOB)');db.execute('INSERT INTO extension_data VALUES(1,?)',(b'\x00\xff',));db.commit();return db
for action,label in [("UPDATE budgets SET cents=1",'budgets'),("UPDATE extension_data SET value=NULL",'extension_data'),("DELETE FROM audit_log",'audit_log'),("DROP TABLE budgets",'budgets')]:
 db=fixture();db.execute('BEGIN');before=MigrationGuard.capture(db);db.execute(action)
 try:MigrationGuard.verify(db,before)
 except RuntimeError as error:assert label in str(error),str(error)
 else:raise AssertionError('Corrupção não recusada: '+action)
 db.rollback();assert db.execute('SELECT cents FROM budgets').fetchone()==(12345,);db.close()
db=fixture();before=MigrationGuard.capture(db);db.execute('ALTER TABLE budgets ADD COLUMN archived INTEGER DEFAULT 0');db.execute('UPDATE card_schema SET version=14');db.execute("INSERT INTO audit_log VALUES(2,'Migração')");db.execute('CREATE TABLE new_feature(id INTEGER PRIMARY KEY)');MigrationGuard.verify(db,before)
print('APROVADO: valores/colunas anteriores protegidos em todas as tabelas, append de auditoria permitido, coluna/tabela nova e versão contratada aceitas; corrupção recusa e rollback preserva origem.')

for storage in ('VIRTUAL','STORED'):
 with fixture() as db:
  db.execute(f'CREATE TABLE extension_total(base INTEGER, total INTEGER GENERATED ALWAYS AS (base * 2) {storage})')
  db.execute('INSERT INTO extension_total(base) VALUES (240)')
  db.commit()
  before=MigrationGuard.capture(db)
  db.execute('BEGIN')
  db.execute('ALTER TABLE extension_total RENAME TO original_total')
  db.execute(f'CREATE TABLE extension_total(base INTEGER, total INTEGER GENERATED ALWAYS AS (base * 3) {storage})')
  db.execute('INSERT INTO extension_total(base) SELECT base FROM original_total')
  db.execute('DROP TABLE original_total')
  try:
   MigrationGuard.verify(db,before)
  except RuntimeError as error:
   assert 'extension_total' in str(error)
  else:
   raise AssertionError('Coluna calculada alterada durante a migração.')
  db.rollback()
  assert db.execute('SELECT * FROM extension_total').fetchall()==[(240,480)]
  MigrationGuard.verify(db,before)
print('APROVADO: a proteção de migração inclui colunas calculadas virtuais e persistidas, com retorno transacional válido.')
