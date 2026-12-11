"""Dados opcionais do próprio cadastro, com controle de revisão."""
from transactional_mail import MailUnavailable
from beta_identity import AccessDenied

class ProfileDetails:
    def __init__(self,identity,verification):self.identity=identity;self.verification=verification
    def save(self,token,name,address,expected_revision):
        workspace=self.identity.resume(token)['workspace'];user=self.identity.authenticate(token,workspace,'read').user_id
        if not isinstance(name,str) or len(name)>120 or any(ord(c)<32 or ord(c)==127 for c in name):raise ValueError('Informe um nome de até120caracteres.')
        if not isinstance(address,str) or len(address)>500 or any((ord(c)<32 and c not in '\r\n') or ord(c)==127 for c in address):raise ValueError('Informe um endereço de até500caracteres.')
        if type(expected_revision) is not int or not 0<=expected_revision<2**31:raise ValueError('Revisão do cadastro inválida.')
        name=name.strip();address=address.replace('\r\n','\n').replace('\r','\n').strip();changed=False;recipient=None
        with self.identity.transaction() as db:
            self.identity.require_available(db)
            if self.identity.session_user(db,token)!=user:raise AccessDenied('Sessão indisponível.')
            row=db.execute('SELECT display_name,postal_address,profile_revision,contact_email,email_verified_at FROM beta_users WHERE id=? AND active=1',(user,)).fetchone()
            if not row:raise ValueError('Cadastro indisponível.')
            if (name,address)!=row[:2]:
                if expected_revision!=row[2]:raise ValueError('O cadastro mudou em outra janela. Reabra antes de salvar.')
                db.execute('UPDATE beta_users SET display_name=?,postal_address=?,profile_revision=profile_revision+1 WHERE id=?',(name,address,user));changed=True
                if row[4] is not None:recipient=row[3]
        delivered=False
        if changed and recipient:
            try:self.verification.mailer.send_notice(recipient,'profile');delivered=True
            except MailUnavailable:pass
        return dict(self.verification._profile(user),changed=changed,notification_sent=delivered,
                    result='Cadastro salvo.'+(' Aviso enviado ao seu e-mail.' if delivered else ' Confirme seu e-mail para receber avisos.' if not recipient else ' Não foi possível confirmar o envio do aviso por e-mail.') if changed else 'Nenhuma alteração foi feita.')
