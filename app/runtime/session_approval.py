"""Aprovação de um novo navegador pela sessão que já estava ativa."""
import secrets
import threading
from beta_identity import AccessDenied


class SessionApproval:
    # 1.0088 r39 (P_ACESSO_APROVACAO_SESSAO_PRESA_01): só pede autorização a um navegador
    # realmente aberto. Conta como aberto quem teve atividade ou consultou pedidos de acesso
    # (a aba visível consulta a cada 15 s) nos últimos LIVE segundos. Sessões antigas de abas
    # fechadas sem sair deixam de travar o login. A presença fica em memória e não prolonga a sessão.
    LIVE = 120
    _presence = {}
    _presence_lock = threading.Lock()

    @classmethod
    def _seen(cls, digest, now=None):
        with cls._presence_lock:
            if now is not None:
                cls._presence[digest] = now
                if len(cls._presence) > 5000:
                    for key in sorted(cls._presence, key=cls._presence.get)[:2500]:
                        cls._presence.pop(key, None)
                return now
            return cls._presence.get(digest, 0)

    def __init__(self, identity):
        self.identity = identity

    def begin(self, token, previous, workspace):
        identity = self.identity
        with identity.transaction() as db:
            uid = identity.session_user(db, token, touch=False)
            now = identity.clock()
            digest = identity.token_digest(token)
            db.execute('DELETE FROM beta_login_approvals WHERE expires<=?', (now,))
            sessions = db.execute('''SELECT digest,last_seen FROM beta_sessions
                WHERE user_id=? AND digest<>? AND last_seen>? AND last_seen<=?
                ORDER BY last_seen DESC,created DESC,digest''',
                                  (uid,digest,now-identity.IDLE,now)).fetchall()
            existing = [(row[0],) for row in sessions
                        if row[1] > now-self.LIVE or self._seen(row[0]) > now-self.LIVE]
            old = identity.token_digest(previous) if previous else None
            renewing_browser = any(row[0] == old for row in sessions)
            if not existing or renewing_browser:
                if renewing_browser:
                    db.execute('UPDATE beta_login_approvals SET anchor=? WHERE user_id=? AND anchor=?',
                               (digest, uid, old))
                if old:
                    db.execute('DELETE FROM beta_sessions WHERE digest=? AND user_id=?',(old,uid))
                return None
            ticket = secrets.token_urlsafe(32)
            request = secrets.token_hex(12)
            db.execute('DELETE FROM beta_sessions WHERE digest=?',(digest,))
            db.execute('INSERT INTO beta_login_approvals VALUES(?,?,?,?,?,?,?,?)',
                       (request,identity.token_digest(ticket),uid,existing[0][0],workspace,now+180,'pending',now))
            return ticket

    def inspect(self, token, request=None, decision=None):
        identity = self.identity
        with identity.transaction(write=request is not None) as db:
            uid = identity.session_user(db,token,touch=False)
            now = identity.clock()
            anchor = identity.token_digest(token)
            if request is None:
                self._seen(anchor, now)
                row=db.execute("SELECT request FROM beta_login_approvals WHERE user_id=? AND anchor=? AND expires>? AND state='pending' ORDER BY created LIMIT 1",(uid,anchor,now)).fetchone()
                return {'request':row[0] if row else None}
            if decision not in ('allow','deny'):raise ValueError('Decisão inválida.')
            db.execute("UPDATE beta_login_approvals SET state=? WHERE request=? AND user_id=? AND anchor=? AND expires>? AND state='pending'",(decision,request,uid,anchor,now))
            return {}

    def _claim(self,db,digest,now):
        identity=self.identity
        identity.require_available(db)
        row=db.execute("""SELECT a.state,a.workspace,a.user_id FROM beta_login_approvals a
                JOIN beta_sessions s ON s.digest=a.anchor AND s.user_id=a.user_id
                JOIN beta_users u ON u.id=a.user_id AND u.active=1
                JOIN beta_memberships m ON m.user_id=u.id AND m.workspace=a.workspace
                WHERE a.ticket=? AND a.expires>? AND s.last_seen>? AND s.last_seen<=?""",(digest,now,now-identity.IDLE,now)).fetchone()
        if not row or row[0]=='deny':raise AccessDenied('Novo acesso recusado ou expirado.')
        return row

    def exchange(self,ticket):
        identity=self.identity
        digest=identity.token_digest(ticket)
        with identity.transaction(write=False) as db:
            if self._claim(db,digest,identity.clock())[0]=='pending':
                return {'waiting':True},None
        with identity.transaction() as db:
            now=identity.clock()
            row=self._claim(db,digest,now)
            if row[0]=='pending':return {'waiting':True},None
            db.execute('DELETE FROM beta_login_approvals WHERE ticket=?',(digest,))
            token=secrets.token_urlsafe(32)
            db.execute('INSERT INTO beta_sessions VALUES(?,?,?,?)',(identity.token_digest(token),row[2],now,now))
            identity.session_user(db,token,touch=False)
            return {'workspace':row[1]},token
