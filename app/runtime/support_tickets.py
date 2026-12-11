"""Chamados do próprio titular, sem acesso aos lançamentos financeiros."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import secrets

from beta_identity import AccessDenied


class SupportRateLimited(ValueError):
    pass


class SupportTickets:
    PAGE_SIZE = 25
    HOURLY_LIMIT = 12

    def __init__(self, identity):
        self.identity = identity

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS beta_support_tickets(
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES beta_users(id) ON DELETE CASCADE,
            protocol TEXT NOT NULL UNIQUE, request_key TEXT NOT NULL, payload_hash TEXT NOT NULL,
            subject TEXT NOT NULL, message TEXT NOT NULL, ticket_type TEXT NOT NULL DEFAULT 'problem',
            status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','in_progress','awaiting_user','resolved','closed')),
            created INTEGER NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
            UNIQUE(user_id,request_key))''')
        if 'ticket_type' not in {r[1] for r in db.execute('PRAGMA table_info(beta_support_tickets)')}:
            db.execute("ALTER TABLE beta_support_tickets ADD COLUMN ticket_type TEXT NOT NULL DEFAULT 'problem'")
        if 'login_email' not in {r[1] for r in db.execute('PRAGMA table_info(beta_support_tickets)')}:
            db.execute("ALTER TABLE beta_support_tickets ADD COLUMN login_email TEXT NOT NULL DEFAULT ''")
        db.execute('CREATE INDEX IF NOT EXISTS beta_support_owner ON beta_support_tickets(user_id,id DESC)')
        db.execute('CREATE INDEX IF NOT EXISTS beta_support_recent ON beta_support_tickets(user_id,created)')
        db.execute('CREATE TABLE IF NOT EXISTS beta_support_operators(user_id INTEGER PRIMARY KEY REFERENCES beta_users(id) ON DELETE CASCADE)')
        db.execute('CREATE INDEX IF NOT EXISTS beta_support_status ON beta_support_tickets(status,id)')
        db.execute('''CREATE TABLE IF NOT EXISTS beta_support_assignments(
            ticket_id INTEGER PRIMARY KEY REFERENCES beta_support_tickets(id) ON DELETE CASCADE,
            operator_id INTEGER NOT NULL REFERENCES beta_users(id), assigned_at INTEGER NOT NULL)''')

    def actor(self, token):
        workspace = self.identity.resume(token)['workspace']
        return self.identity.authenticate(token,workspace,'read').user_id

    @classmethod
    def grant_verified_operator(cls,db,email):
        """Provisionamento local pelo operador do servidor, dentro de uma transação."""
        matches=db.execute("""SELECT id FROM beta_users WHERE active=1 AND email_verified_at IS NOT NULL
            AND lower(contact_email)=lower(?)""",(email.strip(),)).fetchall()
        if len(matches)!=1:
            raise ValueError('Não foi localizada uma conta ativa única com esse e-mail confirmado.')
        cls.install(db)
        db.execute('INSERT OR IGNORE INTO beta_support_operators(user_id) VALUES(?)',(matches[0][0],))
        return matches[0][0]

    def confirm_actor(self, db, token, expected):
        if self.identity.session_user(db,token) != expected:
            raise AccessDenied('Sessão indisponível.')

    @staticmethod
    def text(value, label, maximum, *, multiline=False):
        if not isinstance(value,str):
            raise ValueError(f'Informe {label}.')
        value = value.replace('\r\n','\n').replace('\r','\n').strip()
        if not 1 <= len(value) <= maximum or any(
                ord(letter)==127 or ord(letter)<32 and not (multiline and letter in '\n\t') for letter in value):
            raise ValueError(f'Informe {label} com até {maximum} caracteres.')
        return value

    def create(self, token, subject, message, request_key, ticket_type="problem", login_email=None):
        user = self.actor(token)
        subject = self.text(subject,'um assunto',120)
        message = self.text(message,'a descrição do problema',2000,multiline=True)
        if not isinstance(request_key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',request_key):
            raise ValueError('A identificação do envio mudou. Reabra o chamado e tente novamente.')
        if ticket_type not in ('problem','question','suggestion'):
            raise ValueError('Escolha um tipo de chamado válido.')
        payload = [subject,message] if ticket_type == 'problem' else [subject,message,ticket_type]
        if login_email is not None:
            login_email=self.text(login_email,'o e-mail de login',254).casefold()
            if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',login_email):
                raise ValueError('Informe um e-mail de login válido.')
            payload.append({'login_email':login_email})
        signature = sha256(json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        with self.identity.transaction() as db:
            self.confirm_actor(db,token,user)
            self.install(db)
            old = db.execute('''SELECT protocol,payload_hash,status,created FROM beta_support_tickets
                WHERE user_id=? AND request_key=?''',(user,request_key)).fetchone()
            if old:
                if old[1] != signature:
                    raise ValueError('Este envio já corresponde a outro chamado. Reabra para enviar um novo.')
                return dict(protocol=old[0],status=old[2],created=old[3],replayed=True)
            if login_email:
                alias,confirmed=db.execute('SELECT email,CASE WHEN email_verified_at IS NOT NULL THEN contact_email END FROM beta_users WHERE id=?',(user,)).fetchone()
                if confirmed and login_email not in (str(alias).casefold(),confirmed.casefold()):
                    raise ValueError('Confira o e-mail de login do seu cadastro.')
            now = int(self.identity.clock())
            recent = db.execute('SELECT count(*) FROM beta_support_tickets WHERE user_id=? AND created>=?',
                                (user,now-3600)).fetchone()[0]
            if recent >= self.HOURLY_LIMIT:
                raise SupportRateLimited('Você já enviou vários chamados nesta hora. Aguarde antes de abrir outro.')
            for _ in range(4):
                date = datetime.fromtimestamp(now,timezone.utc).strftime('%Y%m%d')
                protocol = f'TK-{date}-{secrets.token_hex(5).upper()}'
                if not db.execute('SELECT 1 FROM beta_support_tickets WHERE protocol=?',(protocol,)).fetchone():
                    break
            else:
                raise ValueError('Não foi possível gerar o protocolo. Tente novamente com o mesmo envio.')
            db.execute('''INSERT INTO beta_support_tickets(user_id,protocol,request_key,payload_hash,subject,message,created,ticket_type,login_email)
                VALUES(?,?,?,?,?,?,?,?,?)''',(user,protocol,request_key,signature,subject,message,now,ticket_type,login_email or ''))
            return dict(protocol=protocol,status='open',created=now,replayed=False)

    def list(self, token, cursor=''):
        user = self.actor(token)
        if not isinstance(cursor,str) or cursor and not re.fullmatch(r'[1-9][0-9]{0,18}',cursor):
            raise ValueError('Atualize a lista de chamados.')
        before = int(cursor) if cursor else 2**63-1
        if not 0 < before < 2**63:
            raise ValueError('Atualize a lista de chamados.')
        with self.identity.transaction() as db:
            self.confirm_actor(db,token,user)
            if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='beta_support_tickets'").fetchone():
                return dict(rows=[],next_cursor='')
            columns = {r[1] for r in db.execute('PRAGMA table_info(beta_support_tickets)')}
            kind = 'ticket_type' if 'ticket_type' in columns else "'problem'"
            rows = db.execute(f'''SELECT id,protocol,subject,message,status,created,revision,{kind} FROM beta_support_tickets
                WHERE user_id=? AND id<? ORDER BY id DESC LIMIT ?''',(user,before,self.PAGE_SIZE+1)).fetchall()
            public = [dict(protocol=row[1],subject=row[2],message=row[3],status=row[4],created=row[5],revision=row[6],ticket_type=row[7])
                      for row in rows[:self.PAGE_SIZE]]
            return dict(rows=public,next_cursor=str(rows[self.PAGE_SIZE-1][0]) if len(rows)>self.PAGE_SIZE else '')

    @staticmethod
    def is_operator(db,user):
        return bool(db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='beta_support_operators'").fetchone() and db.execute(
                'SELECT 1 FROM beta_support_operators WHERE user_id=?',(user,)).fetchone())

    def require_operator(self,db,user):
        if not self.is_operator(db,user):
            raise AccessDenied('Acesso restrito ao operador de suporte.')

    def indicator(self,token):
        with self.identity.transaction(write=False) as db:
            user=self.identity.session_user(db,token,touch=False)
            if not self.is_operator(db,user):return dict(operator=False)
            return dict(operator=True,open_count=db.execute("SELECT count(*) FROM beta_support_tickets WHERE status='open'").fetchone()[0])

    def claim(self,token,protocol):
        user=self.actor(token)
        with self.identity.transaction() as db:
            self.confirm_actor(db,token,user)
            self.require_operator(db,user)
            row=db.execute('SELECT id,status FROM beta_support_tickets WHERE protocol=?',(protocol,)).fetchone()
            if not row:raise ValueError('Chamado indisponível.')
            if row[1]=='in_progress' and db.execute('SELECT 1 FROM beta_support_assignments WHERE ticket_id=? AND operator_id=?',(row[0],user)).fetchone():
                return dict(protocol=protocol,status='in_progress')
            if row[1]!='open':raise ValueError('Este chamado já saiu da fila de novos.')
            db.execute('UPDATE beta_support_tickets SET status=?,revision=revision+1 WHERE id=?',('in_progress',row[0]))
            db.execute('INSERT INTO beta_support_assignments VALUES(?,?,?)',(row[0],user,int(self.identity.clock())))
            return dict(protocol=protocol,status='in_progress')

    def operator_queue(self, token, cursor='', scope='open'):
        user = self.actor(token)
        if scope not in ('open','assigned'):
            raise ValueError('Escolha a fila de novos ou seus atendimentos.')
        if not isinstance(cursor,str) or cursor and not re.fullmatch(r'[1-9][0-9]{0,17}',cursor):
            raise ValueError('Atualize a fila de chamados.')
        with self.identity.transaction() as db:
            self.confirm_actor(db,token,user)
            self.require_operator(db,user)
            total=db.execute("SELECT count(*) FROM beta_support_tickets WHERE status='open'").fetchone()[0]
            columns={r[1] for r in db.execute('PRAGMA table_info(beta_support_tickets)')}
            email_column='login_email' if 'login_email' in columns else "''"
            if scope=='assigned':
                where='JOIN beta_support_assignments a ON a.ticket_id=t.id WHERE a.operator_id=?'
                args=(user,)
            else:
                where="WHERE t.status='open'"
                args=()
            data=db.execute(f"""SELECT t.id,t.protocol,t.subject,t.message,t.ticket_type,t.created,{email_column},t.status,t.revision
                FROM beta_support_tickets t {where} AND t.id>? ORDER BY t.id LIMIT ?""",
                (*args,int(cursor or 0),self.PAGE_SIZE+1)).fetchall()
            return dict(open_count=total, rows=[dict(protocol=r[1],subject=r[2],message=r[3],ticket_type=r[4],created=r[5],login_email=r[6],status=r[7],revision=r[8])
                        for r in data[:self.PAGE_SIZE]],next_cursor=str(data[self.PAGE_SIZE-1][0]) if len(data)>self.PAGE_SIZE else '')

    def change_status(self, token, protocol, status, expected_revision):
        transitions={
            'in_progress':{'awaiting_user','resolved'},
            'awaiting_user':{'in_progress','resolved'},
            'resolved':{'in_progress','closed'},
        }
        user=self.actor(token)
        with self.identity.transaction() as db:
            self.confirm_actor(db,token,user)
            self.require_operator(db,user)
            row=db.execute('''SELECT t.id,t.status,t.revision FROM beta_support_tickets t
                JOIN beta_support_assignments a ON a.ticket_id=t.id
                WHERE t.protocol=? AND a.operator_id=?''',(protocol,user)).fetchone()
            if not row:
                raise ValueError('Escolha um chamado atribuído a você.')
            ticket,current,revision=row
            if current==status and revision==expected_revision+1:
                return dict(protocol=protocol,status=current,revision=revision)
            if revision!=expected_revision:
                raise ValueError('A situação mudou. Atualize o chamado antes de continuar.')
            if status not in transitions.get(current,set()):
                raise ValueError('Essa mudança de situação está indisponível para o chamado.')
            db.execute('UPDATE beta_support_tickets SET status=?,revision=revision+1 WHERE id=?',(status,ticket))
            return dict(protocol=protocol,status=status,revision=revision+1)
