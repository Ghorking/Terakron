"""1.0089 r5: apelido do ativo (nome prático de duas ou três palavras), sugerido e editável pelo usuário."""
import re
from finance_validation import FinanceValidationError

TABLE = 'investment_asset_nicknames'
LIMIT = 40
NOISE = {
    'FUNDO', 'FUNDOS', 'DE', 'DO', 'DA', 'DOS', 'DAS', 'E', 'EM', 'INVESTIMENTO', 'INVESTIMENTOS', 'COTAS', 'COTA',
    'FI', 'FIC', 'FICFI', 'FIF', 'FIM', 'FIA', 'FIRF', 'FII', 'CLASSE', 'SUBCLASSE', 'UNICA', 'ÚNICA',
    'RESPONSABILIDADE', 'LIMITADA', 'LTDA', 'S.A.', 'SA', 'S/A', 'LP', 'CP', 'IE', 'RL', 'MULTIMERCADO', 'RENDA',
    'FIXA', 'VARIAVEL', 'VARIÁVEL', 'CREDITO', 'CRÉDITO', 'PRIVADO', 'LONGO', 'PRAZO', 'REFERENCIADO', 'DI',
    'ACOES', 'AÇÕES', 'IMOBILIARIO', 'IMOBILIÁRIO', 'NO', 'NA', 'EXTERIOR', 'INVESTIDOR', 'QUALIFICADO',
    'PROFISSIONAL', 'MASTER', 'PREVIDENCIARIO', 'PREVIDENCIÁRIO', 'ABERTO', 'FECHADO', '-', '–', '/'}


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone()


def suggest(name):
    """Sugere até três palavras significativas do nome; nomes curtos ficam como estão."""
    name = (name or '').strip()
    if len(name) <= 24:
        return ''
    words = [w for w in re.split(r'\s+', name) if w]
    kept = [w for w in words if w.upper().strip('.,') not in NOISE and not re.fullmatch(r'[\d.,/-]+', w)]
    picked = ' '.join(w.capitalize() if w.isupper() and len(w) > 3 else w for w in kept[:3])
    return picked[:LIMIT] if picked and picked.lower() != name.lower() else ''


def store(db, asset_id, value):
    db.execute(f'CREATE TABLE IF NOT EXISTS {TABLE}(asset INTEGER PRIMARY KEY REFERENCES investment_assets(id), nickname TEXT NOT NULL)')
    value = (value or '').strip()
    if not value:
        db.execute(f'DELETE FROM {TABLE} WHERE asset=?', (asset_id,))
        return
    if len(value) > LIMIT:
        raise FinanceValidationError(f'Apelido: informe até {LIMIT} caracteres.', field='nickname')
    db.execute(f'INSERT INTO {TABLE} VALUES(?,?) ON CONFLICT(asset) DO UPDATE SET nickname=excluded.nickname', (asset_id, value))


def attach(db, assets):
    saved = dict(db.execute(f'SELECT asset,nickname FROM {TABLE}').fetchall()) if _exists(db) else {}
    for asset in assets:
        asset['nickname'] = saved.get(asset['id'], '')
        asset['nickname_suggestion'] = '' if asset['nickname'] else suggest(asset['name'])