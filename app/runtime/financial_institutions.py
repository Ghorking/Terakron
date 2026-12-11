"""Public institution directory and explicit account affiliations."""

from functools import lru_cache
import json
from pathlib import Path

from finance_validation import FinanceValidationError


DIRECTORY_FILE = Path(__file__).with_name('beta_static') / 'financial-institutions.json'


@lru_cache(maxsize=1)
def directory():
    return {item['id']: item['name'] for item in
            json.loads(DIRECTORY_FILE.read_text(encoding='utf-8'))['institutions']}


def install(db):
    db.execute('''CREATE TABLE IF NOT EXISTS account_institutions(
        account_id INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
        institution_code TEXT NOT NULL
    )''')


def link(db, account_id, code):
    if type(code) is not str or (code and code not in directory()):
        raise FinanceValidationError('Selecione uma instituição financeira da lista.')
    if code:
        db.execute('''INSERT INTO account_institutions(account_id,institution_code) VALUES (?,?)
            ON CONFLICT(account_id) DO UPDATE SET institution_code=excluded.institution_code''',
                   (account_id, code))
    else:
        db.execute('DELETE FROM account_institutions WHERE account_id=?', (account_id,))
