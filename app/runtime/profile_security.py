"""Alteração autenticada de senha; notificação não desfaz alteração concluída."""
from beta_identity import AccessDenied,Passwords
from transactional_mail import MailUnavailable

class ProfileSecurity:
    def __init__(self,identity,verification):self.identity=identity;self.verification=verification
    def change_password(self,token,current_password,new_password,confirmation):
        self.verification.profile(token)
        Passwords.validate_strong(new_password)
        if new_password!=confirmation:raise ValueError('A nova senha e a confirmação devem ser iguais.')
        if current_password==new_password:raise ValueError('Escolha uma senha diferente da atual.')
        try:recipient=self.identity.change_password(token,current_password,new_password)
        except AccessDenied:
            self.identity.resume(token)
            raise ValueError('Confira a senha atual ou tente mais tarde.') from None
        delivered=False
        if recipient:
            try:self.verification.mailer.send_notice(recipient,'password');delivered=True
            except MailUnavailable:pass
        return dict(changed=True,notification_sent=delivered,result='Senha alterada. Todas as sessões foram encerradas.'+(' Aviso enviado ao seu e-mail.' if delivered else ' Confirme seu e-mail para receber avisos.' if not recipient else ' Não foi possível confirmar o envio do aviso por e-mail.'))
