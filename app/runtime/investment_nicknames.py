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

def display_map(db):
    """Nome exibido (com a classe) -> apelido, para trocar o nome nas listas sem alterar os dados gravados."""
    if not _exists(db):
        return {}
    from investment_records import asset_display_name
    return {asset_display_name(kind, name): nickname for name, kind, nickname in db.execute(
        f'SELECT a.name,a.kind,n.nickname FROM {TABLE} n JOIN investment_assets a ON a.id=n.asset')}


def rename_rows(db, rows, field='name'):
    names = display_map(db)
    if not names:
        return rows
    for row in rows:
        nickname = names.get(row.get(field))
        if nickname:
            row['full_name'] = row[field]
            row[field] = nickname
    return rows

def by_asset(db, assets):
    """Ativo -> (nome gravado, apelido), só para os ativos com apelido."""
    assets = sorted(a for a in assets if type(a) is int)
    if not assets or not _exists(db):
        return {}
    marks = ','.join('?' * len(assets))
    return {asset: (name, nickname) for asset, name, nickname in db.execute(
        f'SELECT n.asset,a.name,n.nickname FROM {TABLE} n JOIN investment_assets a ON a.id=n.asset WHERE n.asset IN ({marks})', assets)}


def shorten(item, name, nickname):
    """No Extrato, troca o nome longo do ativo pelo apelido só na exibição; a descrição gravada não muda."""
    text = item.get('description') or ''
    position = text.lower().find((name or '').lower())
    if not name or position < 0:
        return
    item['full_description'] = text
    item['description'] = text[:position] + nickname + text[position + len(name):]