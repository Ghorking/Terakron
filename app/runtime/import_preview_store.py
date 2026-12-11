"""Temporary import previews in the authenticated workspace database."""

import hashlib
import re
import secrets
import time


class ImportPreviewStore:
    TTL = 15 * 60
    MAX_OPEN = 20
    MAX_PREVIEW_BYTES = 8 * 1024 * 1024
    MAX_WORKSPACE_BYTES = 16 * 1024 * 1024
    TOKEN = re.compile(r"[A-Za-z0-9_-]{32}")

    @staticmethod
    def install(db):
        db.execute("""CREATE TABLE IF NOT EXISTS web_import_previews (
            id TEXT PRIMARY KEY,
            session_hash TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            payload BLOB NOT NULL
        )""")

    def __init__(self, db, session_token, *, clock=time.time):
        self.db = db
        self.session_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
        self.clock = clock

    @classmethod
    def valid_token(cls, token):
        return isinstance(token, str) and cls.TOKEN.fullmatch(token) is not None

    def load(self, token):
        if not self.valid_token(token):
            return None
        # A comparação é somente leitura; a primeira prévia cria a tabela.
        if not self.db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='web_import_previews'"
        ).fetchone():
            return None
        row = self.db.execute(
            "SELECT payload FROM web_import_previews "
            "WHERE id=? AND session_hash=? AND expires_at>?",
            (token, self.session_hash, int(self.clock())),
        ).fetchone()
        return row[0] if row else None

    def save(self, payload, *, previous=None):
        """Save within the caller's serialized workspace write transaction."""
        if not isinstance(payload, bytes) or not 0 < len(payload) <= self.MAX_PREVIEW_BYTES:
            raise ValueError("A prévia excede o limite. Divida o arquivo em partes menores.")
        if not self.db.in_transaction:
            raise RuntimeError("A prévia requer uma transação de escrita no ambiente.")

        now = int(self.clock())
        self.db.execute("DELETE FROM web_import_previews WHERE expires_at<=?", (now,))
        replaced = previous if self.valid_token(previous) else ""
        count, size = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(length(payload)), 0) FROM web_import_previews "
            "WHERE NOT (id=? AND session_hash=?)",
            (replaced, self.session_hash),
        ).fetchone()
        if count >= self.MAX_OPEN or size + len(payload) > self.MAX_WORKSPACE_BYTES:
            raise ValueError("Há muitas prévias abertas neste ambiente. Aguarde a expiração e tente novamente.")

        token = secrets.token_urlsafe(24)
        self.db.execute(
            "INSERT INTO web_import_previews(id, session_hash, expires_at, payload) VALUES (?, ?, ?, ?)",
            (token, self.session_hash, now + self.TTL, payload),
        )
        self.discard(replaced)
        return token

    def discard(self, token):
        """Discard within the same transaction as the confirmed batch."""
        if self.valid_token(token):
            if not self.db.in_transaction:
                raise RuntimeError("A remoção requer uma transação de escrita no ambiente.")
            self.db.execute(
                "DELETE FROM web_import_previews WHERE id=? AND session_hash=?",
                (token, self.session_hash),
            )
