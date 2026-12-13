"""Pré-cadastro cifrado, sem conta ou workspace antes de provar o e-mail."""
from hashlib import sha256
from hmac import compare_digest,new as hmac_new
from secrets import token_urlsafe,randbelow
import re
from access_policy import CODE_VALIDITY_SECONDS
from beta_identity import AccessDenied
from beta_invites import BetaInvites,fictitious_email
from email_verification import real_email
from transactional_mail import MailUnavailable

class SignupFlow:
    TTL=CODE_VALIDITY_SECONDS
    GRANT_TTL=300
    COOLDOWN=60
    WINDOW=3600
    MAX_SENDS=5
    MAX_ATTEMPTS=5
    MAX_PENDING=128
    PUBLIC_SIGNUP = "public-email"

    def __init__(self,registration,mailer):
        self.registration=registration;self.identity=registration.identity;self.mailer=mailer

    @staticmethod
    def _token(value):
        if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',value):raise AccessDenied('Cadastro expirado. Comece novamente.')
        return sha256(value.encode()).hexdigest()

    def _code(self,digest,email,code):
        return hmac_new(self.identity.keys(),('signup-email\0'+digest+'\0'+email+'\0'+code).encode(),sha256).hexdigest()

    def request(self,email,contact_email,invite=None,accepted_notice=None,promo=None):
        import plan_limits
        email=fictitious_email(self.identity,email);contact_email=real_email(contact_email)
        promo=plan_limits.normalize_promo(promo)
        if accepted_notice!=self.registration.NOTICE_VERSION:raise ValueError('Confirme o aviso de cadastro vigente.')
        if invite is not None and (not isinstance(invite,str) or not re.fullmatch(r'[0-9]{4}|[A-Za-z0-9_-]{43}',invite)):raise ValueError('Confira o código do convite.')
        if not self.mailer.configured:raise MailUnavailable('Não foi possível enviar o e-mail. Tente novamente mais tarde.')
        flow=token_urlsafe(32);digest=self._token(flow);code=f'{randbelow(1000000):06d}'
        valid=False
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            if promo and not plan_limits.promo_available(db):raise ValueError(f'As {plan_limits.PROMO_SLOTS} vagas da promoção Natal2026 já foram preenchidas. Deixe o código em branco para continuar no plano Básico grátis.')
            now=self.identity.clock()
            row=db.execute('SELECT digest,expires_at,failed_attempts FROM beta_invites WHERE email=? AND consumed_at IS NULL AND revoked_at IS NULL',(email,)).fetchone()
            binding = self.PUBLIC_SIGNUP
            if invite is None:
                if db.execute('SELECT 1 FROM beta_invites WHERE email=?', (email,)).fetchone():
                    raise ValueError('Este apelido já foi reservado. Escolha outro ou use seu convite anterior.')
                valid = True
            elif row and row[1]>now and row[2]<self.MAX_ATTEMPTS:
                binding = row[0]
                expected=BetaInvites(self.identity)._pin_digest(email,invite) if row[0].startswith('pin:') else sha256(invite.encode()).hexdigest()
                valid=compare_digest(row[0],expected)
                if not valid:db.execute('UPDATE beta_invites SET failed_attempts=failed_attempts+1 WHERE email=?',(email,))
            if valid:
                if db.execute('SELECT 1 FROM beta_users WHERE email=? OR (contact_email=? AND email_verified_at IS NOT NULL)',(email,contact_email)).fetchone():raise ValueError('Não foi possível utilizar esse cadastro. Entre ou procure ajuda.')
                db.execute('DELETE FROM beta_signup_flows WHERE expires_at<=? AND (grant_expires IS NULL OR grant_expires<=?)',(now,now))
                # A troca de apelido também respeita o intervalo entre envios ao mesmo endereço.
                sent, total = db.execute(
                    'SELECT MAX(sent_at), COALESCE(SUM(send_count),0) FROM beta_signup_flows '
                    'WHERE contact_email=? AND email<>? AND send_window>?',
                    (contact_email,email,now-self.WINDOW)).fetchone()
                if sent is not None and now < sent + self.COOLDOWN:
                    raise ValueError('Aguarde antes de solicitar outro código.')
                if db.execute('SELECT 1 FROM beta_signup_flows WHERE email=? AND contact_email<>? AND grant_expires>?',
                              (email,contact_email,now)).fetchone():
                    raise ValueError('Este apelido está em confirmação. Escolha outro ou tente mais tarde.')
                previous=db.execute('SELECT sent_at,send_window,send_count FROM beta_signup_flows WHERE email=?',(email,)).fetchone()
                if previous and now<previous[0]+self.COOLDOWN:raise ValueError('Aguarde antes de solicitar outro código.')
                window,count=(now,0) if not previous or now>=previous[1]+self.WINDOW else previous[1:]
                if count + total >= self.MAX_SENDS:raise ValueError('Aguarde antes de solicitar outro código.')
                if not previous and db.execute('SELECT count(*) FROM beta_signup_flows').fetchone()[0]>=self.MAX_PENDING:raise ValueError('Cadastro temporariamente indisponível. Tente mais tarde.')
                db.execute('''INSERT INTO beta_signup_flows(email,contact_email,flow_digest,invite_digest,notice_version,code_digest,expires_at,sent_at,send_window,send_count,attempts,grant_digest,grant_expires,verified_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,0,NULL,NULL,NULL) ON CONFLICT(email) DO UPDATE SET
                    contact_email=excluded.contact_email,flow_digest=excluded.flow_digest,invite_digest=excluded.invite_digest,notice_version=excluded.notice_version,
                    code_digest=excluded.code_digest,expires_at=excluded.expires_at,sent_at=excluded.sent_at,send_window=excluded.send_window,send_count=excluded.send_count,
                    attempts=0,grant_digest=NULL,grant_expires=NULL,verified_at=NULL''',
                    (email,contact_email,digest,binding,accepted_notice,self._code(digest,contact_email,code),now+self.TTL,now,window,count+1))
                db.execute('UPDATE beta_signup_flows SET promo_code=? WHERE email=?',(promo,email))
        if not valid:raise ValueError('Convite indisponível. Confira o apelido e o código recebidos.')
        try:self.mailer.send_code(contact_email,code)
        except MailUnavailable:
            with self.identity.transaction() as db:db.execute('UPDATE beta_signup_flows SET code_digest=NULL WHERE flow_digest=?',(digest,))
            raise
        return dict(flow=flow,email=contact_email,expires_in=self.TTL,result='Enviamos um código para seu e-mail. Informe-o abaixo para continuar.')

    def verify(self,flow,code):
        digest=self._token(flow)
        if not isinstance(code,str) or not re.fullmatch(r'[0-9]{6}',code):raise ValueError('Informe o código de seis dígitos.')
        grant=None
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            now=self.identity.clock()
            row=db.execute('''SELECT f.contact_email,f.code_digest,f.expires_at,f.attempts
                FROM beta_signup_flows f LEFT JOIN beta_invites i ON i.email=f.email AND i.digest=f.invite_digest
                WHERE f.flow_digest=? AND (f.invite_digest=? OR
                    (i.expires_at>? AND i.revoked_at IS NULL AND i.consumed_at IS NULL))''',
                (digest,self.PUBLIC_SIGNUP,now)).fetchone()
            if row and row[1] and row[2]>now and row[3]<self.MAX_ATTEMPTS:
                if compare_digest(row[1],self._code(digest,row[0],code)):
                    grant=token_urlsafe(32)
                    db.execute('UPDATE beta_signup_flows SET code_digest=NULL,grant_digest=?,grant_expires=?,verified_at=? WHERE flow_digest=?',(self._token(grant),now+self.GRANT_TTL,now,digest))
                else:db.execute('UPDATE beta_signup_flows SET attempts=attempts+1 WHERE flow_digest=?',(digest,))
        if grant is None:raise ValueError('Código inválido, expirado ou já utilizado. Solicite outro se necessário.')
        return dict(grant=grant,result='E-mail confirmado. Crie sua senha para concluir o cadastro.')

    def finish(self,flow,grant,password,confirmation):
        from beta_identity import Passwords
        Passwords.validate_strong(password)
        if password!=confirmation:raise ValueError('A nova senha e a confirmação devem ser iguais.')
        digest=self._token(flow);grant_digest=self._token(grant)
        with self.identity.transaction() as db:
            row=db.execute('SELECT email,contact_email,notice_version FROM beta_signup_flows WHERE flow_digest=? AND grant_digest=? AND grant_expires>? AND verified_at IS NOT NULL',(digest,grant_digest,self.identity.clock())).fetchone()
        if not row:raise AccessDenied('Cadastro expirado. Confirme seu e-mail novamente.')
        def consume(db,email,contact_email):
            now=self.identity.clock()
            proof=db.execute('SELECT invite_digest,verified_at,promo_code FROM beta_signup_flows WHERE flow_digest=? AND grant_digest=? AND grant_expires>? AND email=? AND contact_email=? AND notice_version=? AND verified_at IS NOT NULL',(digest,grant_digest,now,email,contact_email,row[2])).fetchone()
            if not proof:return False
            if db.execute('SELECT 1 FROM beta_users WHERE contact_email=? AND email_verified_at IS NOT NULL',(contact_email,)).fetchone():raise ValueError('Não foi possível utilizar esse endereço.')
            if proof[0] == self.PUBLIC_SIGNUP:
                if db.execute('SELECT 1 FROM beta_invites WHERE email=?', (email,)).fetchone():
                    raise ValueError('Este apelido foi reservado. Reinicie o cadastro com outro apelido.')
            else:
                changed=db.execute('UPDATE beta_invites SET consumed_at=? WHERE email=? AND digest=? AND expires_at>? AND consumed_at IS NULL AND revoked_at IS NULL',(now,email,proof[0],now)).rowcount
                if changed!=1:return False
            db.execute('DELETE FROM beta_signup_flows WHERE flow_digest=?',(digest,))
            # 1.0089 r39: cadastro público recebe o plano Básico; Natal2026 vale para os 50 primeiros.
            return dict(public=proof[0]==self.PUBLIC_SIGNUP,promo=proof[2]) if proof[0]==self.PUBLIC_SIGNUP else True
        outcome={}
        workspace=self.registration.register(row[0],password,accepted_notice=row[2],invite=None,contact_email=row[1],_verified_signup=consume,_outcome=outcome)
        extra=''
        if outcome.get('promo_requested'):
            extra=' Promoção Natal2026 ativada: 1 ano do TeraKron completo.' if outcome.get('promo_granted') else ' As vagas da promoção Natal2026 se esgotaram durante o cadastro; sua conta começa no plano Básico grátis.'
        return dict(result='Cadastro concluído.'+extra+' Entre com seu e-mail e sua senha.',email=row[1],promo_granted=bool(outcome.get('promo_granted')))
