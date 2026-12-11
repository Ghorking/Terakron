"""Autenticação de proprietário único para uso em loopback."""
import hashlib
import hmac
import re
import secrets
import database_backend as sqlite3
import time
from contextlib import closing
from threading import RLock
from datetime import datetime


class AuthenticationError(ValueError):
    pass


class RateLimitError(AuthenticationError):
    pass


class Auth:
    IDLE_SECONDS = 30 * 60
    MAX_SECONDS = 8 * 60 * 60
    REMEMBER_SECONDS = 30 * 24 * 60 * 60

    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()
        self.sessions = {}
        self.attempts = []
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS owner (id INTEGER PRIMARY KEY CHECK(id=1), email TEXT NOT NULL, password TEXT NOT NULL, recovery TEXT NOT NULL)')
            columns={r[1] for r in db.execute('PRAGMA table_info(owner)')}
            if 'name' not in columns or 'address' not in columns:
                db.commit()
                self.backup()
            if 'name' not in columns:
                db.execute("ALTER TABLE owner ADD COLUMN name TEXT NOT NULL DEFAULT ''")
            if 'address' not in columns:
                db.execute("ALTER TABLE owner ADD COLUMN address TEXT NOT NULL DEFAULT ''")
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='remembered_sessions'").fetchone():
                db.commit()
                self.backup()
                db.execute('CREATE TABLE remembered_sessions (digest TEXT PRIMARY KEY,expires REAL NOT NULL)')

    def backup(self):
        directory=self.path.parent.parent/'backups'/'acesso'
        directory.mkdir(parents=True,exist_ok=True)
        destination=directory/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'-'+secrets.token_hex(4)+'.sqlite3')
        sqlite3.encrypted_copy(self.path,destination)

    @staticmethod
    def validate_profile(name,address):
        if not isinstance(name,str) or not 1<=len(name.strip())<=120:
            raise AuthenticationError('Informe seu nome, com até 120 caracteres.')
        if not isinstance(address,str) or not 1<=len(address.strip())<=500:
            raise AuthenticationError('Informe seu endereço, com até 500 caracteres.')
        return name.strip(),address.strip()

    def profile(self):
        with closing(sqlite3.connect(self.path)) as db:
            row=db.execute('SELECT email,name,address FROM owner WHERE id=1').fetchone()
            if not row:
                raise AuthenticationError('Acesso ainda não configurado.')
            return dict(email=row[0],name=row[1],address=row[2],complete=bool(row[1].strip() and row[2].strip()))

    def update_profile(self,name,address):
        name,address=self.validate_profile(name,address)
        with self.lock:
            if not self.owner():
                raise AuthenticationError('Acesso ainda não configurado.')
            self.backup()
            with closing(sqlite3.connect(self.path)) as db,db:
                db.execute('UPDATE owner SET name=?,address=? WHERE id=1',(name,address))

    def owner(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute('SELECT email,password,recovery FROM owner WHERE id=1').fetchone()

    @staticmethod
    def email(value):
        if not isinstance(value,str) or len(value)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value.strip()):
            raise AuthenticationError('Informe um e-mail válido.')
        return value.strip().casefold()

    @staticmethod
    def validate_password(value):
        if not isinstance(value,str) or not 12 <= len(value) <= 256:
            raise AuthenticationError('Use uma senha de 12 a 256 caracteres.')

    @staticmethod
    def hash_password(value, salt=None):
        salt = salt or secrets.token_bytes(16)
        digest = hashlib.scrypt(value.encode('utf-8'),salt=salt,n=2**15,r=8,p=3,maxmem=64*1024*1024).hex()
        return 'scrypt$32768$8$3$'+salt.hex()+'$'+digest

    @classmethod
    def verify(cls, value, encoded):
        if not isinstance(value,str) or len(value)>256:
            return False
        return hmac.compare_digest(cls.hash_password(value,bytes.fromhex(encoded.split('$')[4])),encoded)

    @staticmethod
    def recovery_hash(code):
        return hashlib.sha256(code.encode('utf-8')).hexdigest()

    def throttle(self):
        now=time.monotonic()
        self.attempts=[t for t in self.attempts if now-t<300]
        if len(self.attempts)>=10:
            raise RateLimitError('Muitas tentativas. Aguarde 5 minutos e tente novamente.')
        self.attempts.append(now)

    def setup(self,email,password,name,address):
        with self.lock:
            if self.owner():
                raise AuthenticationError('O acesso já foi configurado. Use Entrar.')
            email=self.email(email)
            self.validate_password(password)
            name,address=self.validate_profile(name,address)
            code=secrets.token_urlsafe(32)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute('INSERT INTO owner(id,email,password,recovery,name,address) VALUES (1,?,?,?,?,?)',(email,self.hash_password(password),self.recovery_hash(code),name,address))
            return code

    def login(self,email,password,remember=False):
        with self.lock:
            if type(remember) is not bool:
                raise AuthenticationError('Opção de acesso inválida.')
            self.throttle()
            row=self.owner()
            if not row or not isinstance(email,str) or email.strip().casefold()!=row[0] or not self.verify(password,row[1]):
                raise AuthenticationError('E-mail ou senha incorretos.')
            self.attempts.clear()
            now=time.monotonic()
            self.sessions={k:v for k,v in self.sessions.items() if now-v[1]<self.IDLE_SECONDS and now-v[0]<self.MAX_SECONDS}
            token=secrets.token_urlsafe(32)
            if remember:
                with closing(sqlite3.connect(self.path)) as db,db:
                    db.execute('DELETE FROM remembered_sessions WHERE expires<=?',(time.time(),))
                    db.execute('INSERT INTO remembered_sessions VALUES (?,?)',(self.recovery_hash(token),time.time()+self.REMEMBER_SECONDS))
            else:
                self.sessions[token]=(now,now)
            return token

    def session(self,token):
        with self.lock:
            if not isinstance(token,str) or not 32<=len(token)<=128:
                return False
            value=self.sessions.get(token)
            now=time.monotonic()
            if not value or now-value[0]>=self.MAX_SECONDS or now-value[1]>=self.IDLE_SECONDS:
                self.sessions.pop(token,None)
                with closing(sqlite3.connect(self.path)) as db:
                    row=db.execute('SELECT expires FROM remembered_sessions WHERE digest=?',(self.recovery_hash(token),)).fetchone()
                return bool(row and row[0]>time.time())
            self.sessions[token]=(value[0],now)
            return True

    def logout(self,token):
        with self.lock:
            self.sessions.pop(token,None)
            if isinstance(token,str) and 32<=len(token)<=128:
                with closing(sqlite3.connect(self.path)) as db,db:
                    db.execute('DELETE FROM remembered_sessions WHERE digest=?',(self.recovery_hash(token),))

    def recover(self,email,code,password):
        with self.lock:
            self.throttle()
            row=self.owner()
            if not row or not isinstance(email,str) or email.strip().casefold()!=row[0] or not isinstance(code,str) or len(code)>200 or not hmac.compare_digest(self.recovery_hash(code.strip()),row[2]):
                raise AuthenticationError('E-mail ou código de recuperação incorretos.')
            self.validate_password(password)
            replacement=secrets.token_urlsafe(32)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute('UPDATE owner SET password=?,recovery=? WHERE id=1',(self.hash_password(password),self.recovery_hash(replacement)))
                db.execute('DELETE FROM remembered_sessions')
            self.sessions.clear()
            self.attempts.clear()
            return replacement
