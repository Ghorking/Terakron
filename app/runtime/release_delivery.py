"""Bounded release mail dispatcher. The production operator owns publication verification."""
import re

from release_mail import build_release_message
from release_news import ReleaseNews


class ReleaseDelivery:
    def __init__(self, identity, transport):
        self.identity = identity
        self.news = ReleaseNews(identity)
        self.transport = transport

    @staticmethod
    def install(db):
        db.execute("""CREATE TABLE IF NOT EXISTS beta_release_deliveries(
            version TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES beta_users(id),
            status TEXT NOT NULL CHECK(status IN ('reserved','sent','uncertain')),
            updated_at REAL NOT NULL, PRIMARY KEY(version,user_id))""")
        if 'digest_day' not in {row[1] for row in db.execute('PRAGMA table_info(beta_release_deliveries)')}:
            db.execute('ALTER TABLE beta_release_deliveries ADD COLUMN digest_day TEXT')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS beta_release_day_user '
                   'ON beta_release_deliveries(digest_day,user_id) WHERE digest_day IS NOT NULL')

    def _targets(self, version, limit, day=None):
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            return db.execute("""SELECT id,contact_email,
                (SELECT version FROM beta_release_deliveries h WHERE h.user_id=b.id
                 ORDER BY CAST(h.version AS NUMERIC) DESC LIMIT 1) FROM beta_users b
                WHERE active=1 AND contact_email IS NOT NULL AND email_verified_at IS NOT NULL
                  AND release_news_opted_out=0
                  AND EXISTS(SELECT 1 FROM beta_registrations r WHERE r.user_id=b.id AND r.state='ready')
                  AND NOT EXISTS(SELECT 1 FROM beta_release_deliveries d WHERE d.user_id=b.id AND
                      (d.version=? OR d.digest_day=? OR (? IS NOT NULL AND CAST(d.version AS NUMERIC)>CAST(? AS NUMERIC))))
                ORDER BY id LIMIT ?""",(version,day,day,version,limit)).fetchall()

    def _reserve(self, version, user_id, email, day=None):
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            cursor = db.execute("""INSERT OR IGNORE INTO beta_release_deliveries
                (version,user_id,status,updated_at,digest_day)
                SELECT ?,id,'reserved',?,? FROM beta_users b
                WHERE id=? AND active=1 AND contact_email=? AND email_verified_at IS NOT NULL
                  AND release_news_opted_out=0
                  AND EXISTS(SELECT 1 FROM beta_registrations r WHERE r.user_id=b.id AND r.state='ready')""",
                (version,self.identity.clock(),day,user_id,email))
            return cursor.rowcount == 1

    def _finish(self, version, user_id, status):
        with self.identity.transaction() as db:
            db.execute("""UPDATE beta_release_deliveries SET status=?,updated_at=?
                WHERE version=? AND user_id=? AND status='reserved'""",
                (status,self.identity.clock(),version,user_id))

    def dispatch(self, version, changes, *, publication_check, limit=25, image=None, image_alt='', day=None, history=None):
        if not isinstance(version,str) or not re.fullmatch(r'[0-9]+\.[0-9]{4}',version):
            raise ValueError('Versão inválida.')
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Limite de destinatários inválido.')
        if publication_check(version) is not True:
            raise ValueError('Envio exige publicação verificada em produção.')
        result=dict(sent=0,uncertain=0,skipped=0)
        for user_id,email,previous in self._targets(version,limit,day):
            items = changes
            if history is not None:
                from weekly_news import highlights
                items = highlights(history, previous, version)
                if not items:
                    continue
            message=build_release_message(email,version,items,self.news.link(user_id,email),
                                           image=image,image_alt=image_alt)
            if publication_check(version) is not True:
                raise ValueError('A versão ativa mudou durante o envio.')
            if not self._reserve(version,user_id,email,day):
                result['skipped']+=1
                continue
            try:
                self.transport(message,email)
            except Exception:
                # SMTP may have accepted the message before a network failure.
                # Do not resend an uncertain or interrupted delivery automatically.
                self._finish(version,user_id,'uncertain')
                result['uncertain']+=1
                break
            self._finish(version,user_id,'sent')
            result['sent']+=1
        return result
