"""Optional TOTP/email factors with bounded, single-use login and setup proofs."""
import hashlib,hmac,re,secrets
from beta_identity import AccessDenied
from totp_factor import TotpFactor
from transactional_mail import MailUnavailable


class SecondFactors:
    TTL=300
    MAX_ATTEMPTS=5
    TRUST_COOKIE='__Host-terakron_trusted'

    def __init__(self,identity,mailer):self.identity,self.mailer=identity,mailer

    @staticmethod
    def install(db):
        db.execute("""CREATE TABLE IF NOT EXISTS beta_second_factors(user_id INTEGER PRIMARY KEY REFERENCES beta_users(id),
            method TEXT NOT NULL CHECK(method IN('totp','email')),secret TEXT,last_counter INTEGER NOT NULL DEFAULT -1,
            revision TEXT NOT NULL,enabled_at REAL NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS beta_factor_flows(digest TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES beta_users(id),
            session_digest TEXT NOT NULL,purpose TEXT NOT NULL CHECK(purpose IN('setup','disable')),method TEXT NOT NULL,
            secret TEXT,code_digest TEXT,email TEXT,expires REAL NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,
            created REAL NOT NULL,revision TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS beta_factor_challenges(digest TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES beta_users(id),
            workspace TEXT NOT NULL,method TEXT NOT NULL,code_digest TEXT,expires REAL NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,created REAL NOT NULL,revision TEXT NOT NULL,password_stamp TEXT NOT NULL,email TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS beta_factor_backups(user_id INTEGER NOT NULL REFERENCES beta_users(id),
            digest TEXT NOT NULL,used REAL,PRIMARY KEY(user_id,digest))""")
        db.execute('CREATE TABLE IF NOT EXISTS beta_factor_mail_budget(user_id INTEGER PRIMARY KEY REFERENCES beta_users(id),window REAL NOT NULL,hits INTEGER NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS beta_trusted_browsers(digest TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES beta_users(id),created REAL NOT NULL,expires REAL NOT NULL,password_stamp TEXT NOT NULL,revision TEXT NOT NULL)')

    @staticmethod
    def _admit_email(db,uid,now):
        row=db.execute('SELECT window,hits FROM beta_factor_mail_budget WHERE user_id=?',(uid,)).fetchone()
        if not row or now>=row[0]+3600:
            db.execute('INSERT INTO beta_factor_mail_budget VALUES(?,?,1) ON CONFLICT(user_id) DO UPDATE SET window=excluded.window,hits=1',(uid,now));return True
        if row[1]>=5:return False
        db.execute('UPDATE beta_factor_mail_budget SET hits=hits+1 WHERE user_id=?',(uid,));return True

    @staticmethod
    def digest(token):
        if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',token):raise AccessDenied('Código ou solicitação indisponível.')
        return hashlib.sha256(token.encode()).hexdigest()

    def code_digest(self,purpose,token,code):
        return hmac.new(self.identity.keys(),(purpose+'\0'+token+'\0'+code).encode(),hashlib.sha256).hexdigest()

    def status(self,token):
        with self.identity.transaction() as db:
            uid=self.identity.session_user(db,token)
            factor=db.execute('SELECT method FROM beta_second_factors WHERE user_id=?',(uid,)).fetchone()
            email=db.execute('SELECT contact_email,email_verified_at FROM beta_users WHERE id=?',(uid,)).fetchone()
            remaining=db.execute('SELECT count(*) FROM beta_factor_backups WHERE user_id=? AND used IS NULL',(uid,)).fetchone()[0]
            current=db.execute('SELECT revision FROM beta_second_factors WHERE user_id=?',(uid,)).fetchone()
            password=db.execute('SELECT salt,password_hash FROM beta_users WHERE id=?',(uid,)).fetchone()
            stamp=hashlib.sha256(password[0]+password[1]).hexdigest()
            devices=[dict(id=digest,created=created,expires=expires) for digest,created,expires in db.execute('SELECT digest,created,expires FROM beta_trusted_browsers WHERE user_id=? AND expires>? AND password_stamp=? AND revision=? ORDER BY created DESC LIMIT 51',(uid,self.identity.clock(),stamp,current[0] if current else ''))]
            return dict(method=factor[0] if factor else None,email_available=bool(email[0] and email[1] is not None and self.mailer.configured),backup_codes_remaining=remaining,sms_available=False,trusted_devices=devices[:50],trusted_devices_more=len(devices)>50)

    def revoke_trust(self,token,device_id):
        if not isinstance(device_id,str) or (device_id!='all' and not re.fullmatch(r'[a-f0-9]{64}',device_id)):raise ValueError('Navegador inválido.')
        with self.identity.transaction() as db:
            uid=self.identity.session_user(db,token)
            count=db.execute('DELETE FROM beta_trusted_browsers WHERE user_id=?'+('' if device_id=='all' else ' AND digest=?'),(uid,) if device_id=='all' else (uid,device_id)).rowcount
        return dict(revoked=count)

    def _trusted(self,db,token,uid,stamp,revision,now):
        try:digest=self.digest(token)
        except AccessDenied:return False
        return bool(db.execute('SELECT 1 FROM beta_trusted_browsers WHERE digest=? AND user_id=? AND created<=? AND expires>? AND password_stamp=? AND revision=?',(digest,uid,now,now,stamp,revision)).fetchone())

    def _password_proof(self,token,password):
        with self.identity.transaction() as db:
            uid=self.identity.session_user(db,token)
            email=db.execute('SELECT email FROM beta_users WHERE id=?',(uid,)).fetchone()[0]
        proof,_=self.identity.verify_beta_password(email,password)
        if proof['user_id']!=uid:raise AccessDenied('Confirme sua senha atual.')
        return proof

    @staticmethod
    def _check_stamp(db,proof):
        row=db.execute('SELECT salt,password_hash,active FROM beta_users WHERE id=?',(proof['user_id'],)).fetchone()
        if not row or not row[2] or not hmac.compare_digest(hashlib.sha256(row[0]+row[1]).hexdigest(),proof['password_stamp']):raise AccessDenied('Credenciais alteradas; comece novamente.')

    def begin_setup(self,token,password,method):
        if method not in ('totp','email'):raise ValueError('Escolha aplicativo autenticador ou e-mail.')
        return self._begin_flow(token,password,'setup',method)

    def begin_disable(self,token,password):return self._begin_flow(token,password,'disable',None)

    def _begin_flow(self,token,password,purpose,method):
        proof=self._password_proof(token,password);uid=proof['user_id'];now=self.identity.clock()
        flow=secrets.token_urlsafe(32);digest=self.digest(flow);secret=None;email=None;code=None;revision=''
        with self.identity.transaction() as db:
            if self.identity.session_user(db,token)!=uid:raise AccessDenied('Sessão indisponível.')
            self._check_stamp(db,proof)
            current=db.execute('SELECT method,secret,last_counter,revision FROM beta_second_factors WHERE user_id=?',(uid,)).fetchone()
            if purpose=='setup' and current:raise ValueError('Desative o método atual antes de configurar outro.')
            if purpose=='disable' and not current:raise ValueError('A autenticação adicional já está desativada.')
            recent=db.execute('SELECT 1 FROM beta_factor_flows WHERE user_id=? AND created>?',(uid,now-30)).fetchone()
            if recent:raise ValueError('Aguarde 30 segundos antes de solicitar outro código.')
            db.execute('DELETE FROM beta_factor_flows WHERE user_id=? OR expires<=?',(uid,now))
            if purpose=='disable':method,secret,_,revision=current
            elif method=='totp':secret=TotpFactor.new_secret()
            if method=='email':
                row=db.execute('SELECT contact_email,email_verified_at FROM beta_users WHERE id=?',(uid,)).fetchone()
                if (not row[0] or row[1] is None) and purpose=='setup':raise ValueError('Confirme seu e-mail antes de usar este método.')
                if not self.mailer.configured and purpose=='setup':raise MailUnavailable('Envio indisponível; o método não foi ativado.')
                email=row[0]
                if self.mailer.configured and self._admit_email(db,uid,now):code=str(secrets.randbelow(1000000)).zfill(6)
                elif purpose=='setup':raise ValueError('Limite de cinco envios de autenticação por hora atingido. Tente mais tarde.')
            db.execute('INSERT INTO beta_factor_flows VALUES(?,?,?,?,?,?,?,?,?,0,?,?)',
                (digest,uid,self.identity.token_digest(token),purpose,method,secret,self.code_digest(purpose,flow,code) if code else None,email,now+self.TTL,now,revision))
        sent=False
        if code and self.mailer.configured:
            try:self.mailer.send_factor_code(email,code,purpose);sent=True
            except MailUnavailable:
                if purpose=='setup':
                    with self.identity.transaction() as db:db.execute('DELETE FROM beta_factor_flows WHERE digest=?',(digest,))
                    raise
        result=dict(flow=flow,method=method,purpose=purpose,expires_seconds=self.TTL,mail_sent=sent)
        if method=='totp' and purpose=='setup':result.update(secret=secret,uri=TotpFactor.provisioning_uri(secret,'TeraKron'))
        return result

    def _consume_backup(self,db,uid,code,now):
        if not isinstance(code,str):return False
        code=code.strip().replace('-','').upper()
        if not re.fullmatch(r'[A-F0-9]{16}',code):return False
        digest=self.code_digest('backup',str(uid),code)
        return db.execute('UPDATE beta_factor_backups SET used=? WHERE user_id=? AND digest=? AND used IS NULL',(now,uid,digest)).rowcount==1

    def _new_backups(self,db,uid):
        codes=[secrets.token_hex(8).upper() for _ in range(10)]
        db.execute('DELETE FROM beta_factor_backups WHERE user_id=?',(uid,))
        db.executemany('INSERT INTO beta_factor_backups(user_id,digest) VALUES(?,?)',[(uid,self.code_digest('backup',str(uid),c)) for c in codes])
        return ['-'.join(c[i:i+4] for i in range(0,16,4)) for c in codes]

    def finish_flow(self,token,flow,code,recovery=False):
        if type(recovery) is not bool:raise ValueError('Opção de recuperação inválida.')
        digest=self.digest(flow);now=self.identity.clock();result=None
        with self.identity.transaction() as db:
            uid=self.identity.session_user(db,token)
            row=db.execute('SELECT purpose,method,secret,code_digest,email,expires,attempts,revision FROM beta_factor_flows WHERE digest=? AND user_id=? AND session_digest=?',(digest,uid,self.identity.token_digest(token))).fetchone()
            if row and now<row[5] and row[6]<self.MAX_ATTEMPTS:
                purpose,method,secret,expected,email,_,_,revision=row
                current=db.execute('SELECT method,secret,last_counter,revision FROM beta_second_factors WHERE user_id=?',(uid,)).fetchone()
                valid_state=(purpose=='setup' and current is None) or (purpose=='disable' and current and current[3]==revision)
                checked=False;counter=None
                if valid_state and recovery and purpose=='disable':checked=self._consume_backup(db,uid,code,now)
                elif valid_state and not recovery:
                    if method=='totp':
                        counter=TotpFactor.matching_counter(secret,code,now,last_counter=current[2] if current else -1);checked=counter is not None
                    else:
                        address=db.execute('SELECT contact_email,email_verified_at FROM beta_users WHERE id=?',(uid,)).fetchone()
                        checked=bool(expected and address and address[0]==email and address[1] is not None and isinstance(code,str) and re.fullmatch(r'[0-9]{6}',code) and hmac.compare_digest(expected,self.code_digest(purpose,flow,code)))
                if checked:
                    if purpose=='setup':
                        db.execute('INSERT INTO beta_second_factors VALUES(?,?,?,?,?,?)',(uid,method,secret,counter if counter is not None else -1,secrets.token_hex(16),now))
                        backups=self._new_backups(db,uid);result=dict(enabled=True,method=method,backup_codes=backups)
                    else:
                        db.execute('DELETE FROM beta_second_factors WHERE user_id=?',(uid,));db.execute('DELETE FROM beta_factor_backups WHERE user_id=?',(uid,));result=dict(enabled=False,method=None)
                    db.execute('DELETE FROM beta_factor_flows WHERE user_id=?',(uid,));db.execute('DELETE FROM beta_factor_challenges WHERE user_id=?',(uid,))
                    db.execute('DELETE FROM beta_trusted_browsers WHERE user_id=?',(uid,))
                    db.execute('DELETE FROM beta_sessions WHERE user_id=? AND digest<>?',(uid,self.identity.token_digest(token)))
                else:db.execute('UPDATE beta_factor_flows SET attempts=attempts+1 WHERE digest=?',(digest,))
            elif row:db.execute('DELETE FROM beta_factor_flows WHERE digest=?',(digest,))
        if result is None:raise AccessDenied('Código inválido, expirado ou já utilizado. Confira a solicitação.')
        return result

    def _issue(self,db,uid,workspace,now):
        allowed=db.execute("SELECT 1 FROM beta_registrations r JOIN beta_memberships m ON m.user_id=r.user_id AND m.workspace=r.workspace JOIN beta_users u ON u.id=r.user_id WHERE r.user_id=? AND r.workspace=? AND r.state='ready' AND u.active=1",(uid,workspace)).fetchone()
        if not allowed:raise AccessDenied('Acesso indisponível.')
        token=secrets.token_urlsafe(32);db.execute('INSERT INTO beta_sessions VALUES(?,?,?,?)',(self.identity.token_digest(token),uid,now,now));return token

    def begin_login(self,email,password,*,trusted_token=None):
        proof,workspace=self.identity.verify_beta_password(email,password);uid=proof['user_id'];now=self.identity.clock()
        pending=None;session=None;code=None;recipient=None
        with self.identity.transaction() as db:
            self.identity.require_available(db);self._check_stamp(db,proof)
            factor=db.execute('SELECT method,revision FROM beta_second_factors WHERE user_id=?',(uid,)).fetchone()
            if factor is None or self._trusted(db,trusted_token,uid,proof['password_stamp'],factor[1],now):
                session=self._issue(db,uid,workspace,now)
                db.execute('DELETE FROM beta_factor_challenges WHERE user_id=?',(uid,))
            else:
                if db.execute('SELECT 1 FROM beta_factor_challenges WHERE user_id=? AND created>?',(uid,now-60)).fetchone():raise ValueError('Aguarde um minuto antes de começar outra confirmação.')
                db.execute('DELETE FROM beta_factor_challenges WHERE user_id=? OR expires<=?',(uid,now))
                challenge=secrets.token_urlsafe(32);digest=self.digest(challenge)
                if factor[0]=='email':
                    row=db.execute('SELECT contact_email,email_verified_at FROM beta_users WHERE id=?',(uid,)).fetchone()
                    if row[0] and row[1] is not None and self.mailer.configured and self._admit_email(db,uid,now):
                        recipient=row[0];code=str(secrets.randbelow(1000000)).zfill(6)
                db.execute('INSERT INTO beta_factor_challenges VALUES(?,?,?,?,?,?,0,?,?,?,?)',(digest,uid,workspace,factor[0],self.code_digest('login',challenge,code) if code else None,now+self.TTL,now,factor[1],proof['password_stamp'],recipient))
                pending=dict(second_factor=True,challenge=challenge,method=factor[0],expires_seconds=self.TTL)
                if factor[0]=='email':pending['mail_sent']=False
        if code:
            try:self.mailer.send_factor_code(recipient,code,'login')
            except MailUnavailable:
                # Keep the password-validated challenge so a saved recovery code remains usable.
                pending['mail_sent']=False
            else:pending['mail_sent']=True
        return (pending,None) if pending else (dict(workspace=workspace),session)

    def finish_login(self,challenge,code,recovery=False,trust_days=0):
        if type(recovery) is not bool:raise ValueError('Opção de recuperação inválida.')
        if type(trust_days) is not int or trust_days!=0 and not 30<=trust_days<=90:raise ValueError('Escolha um prazo de 30 a 90 dias ou deixe sem confiança.')
        digest=self.digest(challenge);now=self.identity.clock();session=None;workspace=None;trusted=None
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            row=db.execute('SELECT user_id,workspace,method,code_digest,expires,attempts,revision,password_stamp,email FROM beta_factor_challenges WHERE digest=?',(digest,)).fetchone()
            if row and now<row[4] and row[5]<self.MAX_ATTEMPTS:
                uid,workspace,method,expected,_,_,revision,stamp,email=row
                factor=db.execute('SELECT method,secret,last_counter,revision FROM beta_second_factors WHERE user_id=?',(uid,)).fetchone()
                self._check_stamp(db,dict(user_id=uid,password_stamp=stamp))
                checked=False;counter=None
                if factor and factor[3]==revision:
                    if recovery:checked=self._consume_backup(db,uid,code,now)
                    elif method=='totp':counter=TotpFactor.matching_counter(factor[1],code,now,last_counter=factor[2]);checked=counter is not None
                    else:
                        address=db.execute('SELECT contact_email,email_verified_at FROM beta_users WHERE id=?',(uid,)).fetchone()
                        checked=bool(expected and address and address[0]==email and address[1] is not None and isinstance(code,str) and re.fullmatch(r'[0-9]{6}',code) and hmac.compare_digest(expected,self.code_digest('login',challenge,code)))
                if checked:
                    if counter is not None:db.execute('UPDATE beta_second_factors SET last_counter=? WHERE user_id=?',(counter,uid))
                    db.execute('DELETE FROM beta_factor_challenges WHERE digest=?',(digest,));session=self._issue(db,uid,workspace,now)
                    if trust_days:
                        trusted=secrets.token_urlsafe(32)
                        db.execute('DELETE FROM beta_trusted_browsers WHERE user_id=? AND expires<=?',(uid,now))
                        db.execute('INSERT INTO beta_trusted_browsers VALUES(?,?,?,?,?,?)',(self.digest(trusted),uid,now,now+trust_days*86400,stamp,revision))
                else:db.execute('UPDATE beta_factor_challenges SET attempts=attempts+1 WHERE digest=?',(digest,))
            elif row:db.execute('DELETE FROM beta_factor_challenges WHERE digest=?',(digest,))
        if session is None:raise AccessDenied('Código inválido, expirado ou já utilizado. Confira o método escolhido.')
        result=dict(workspace=workspace)
        if trusted:result['_trusted_browser']=dict(token=trusted,seconds=trust_days*86400)
        return result,session
