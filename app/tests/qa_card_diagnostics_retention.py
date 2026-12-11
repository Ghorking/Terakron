"""Operator-only expiry and export checks using fictitious identities."""
from contextlib import contextmanager,redirect_stdout
from io import BytesIO,StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import patch

stage = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(stage),str(stage/'runtime')]
from beta_card_diagnostics import BetaCardDiagnostics
from exportar_diagnostico import main

db = sqlite3.connect(':memory:')
db.execute('PRAGMA foreign_keys=ON')
db.executescript("""CREATE TABLE beta_users(id INTEGER PRIMARY KEY);
    INSERT INTO beta_users VALUES(1),(2);
    CREATE TABLE ledger_test(id INTEGER PRIMARY KEY,cents INTEGER);
    INSERT INTO ledger_test VALUES(1,625);""")
BetaCardDiagnostics.install(db)
now = 2_000_000_000
boundary = now-7*86400
events = [(1,'a'*32,boundary),(1,'b'*32,boundary+1),(2,'c'*32,boundary-1),(2,'d'*32,now-1)]
db.executemany("""INSERT INTO beta_card_diagnostics(user_id,attempt,action,version,clicked)
    VALUES (?,?,'conferir_previa','1.0056',?)""",events)
db.commit()

@contextmanager
def transaction(*,existing):
    assert existing
    with db:
        yield db

identity = SimpleNamespace(clock=lambda:now,transaction=transaction)
with TemporaryDirectory() as folder, patch.dict(sys.modules), patch('beta_identity.BetaIdentity',return_value=identity) as open_identity:
    state = Path(folder)
    fixture = {'serve_beta_guests':SimpleNamespace(startup=lambda:(state,None,b'fixture',None))}
    sys.modules.update(fixture)
    with patch.object(sys,'argv',['diag','homologacao','--expurgar-vencidos']):
        try:main()
        except SystemExit as error:assert error.code==1
        else:raise AssertionError('A manutenção não pode criar uma identidade ausente.')
    open_identity.assert_not_called()
    assert not list(state.iterdir())
    (state/'identity.sqlite3').touch()
    with patch.object(sys,'argv',['diag','homologacao','1','--expurgar-vencidos']):
        try:main()
        except SystemExit as error:assert error.code==2
        else:raise AssertionError('Não deve combinar exportação e expurgo.')
    for expected in (2,0):
        with patch.object(sys,'argv',['diag','homologacao','--expurgar-vencidos']),redirect_stdout(StringIO()) as output:
            main()
        assert output.getvalue()==f'Diagnósticos vencidos removidos: {expected}.\n'
    export = SimpleNamespace(buffer=BytesIO())
    with patch.object(sys,'argv',['diag','homologacao','2']),patch.object(sys,'stdout',export):
        main()
    [event] = list(map(json.loads,export.buffer.getvalue().splitlines()))
    assert event['tentativa']=='d'*32
assert db.execute('SELECT count(*) FROM beta_card_diagnostics').fetchone()==(2,)
assert db.execute('SELECT id,cents FROM ledger_test').fetchone()==(1,625)
print('APROVADO: expurgo por idade, exportação por usuário, repetição sem efeito e lançamentos preservados.')

