"""Confere os quatro tipos de mensagem sem contato com SMTP real."""
from unittest.mock import patch
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import base64
from transactional_mail import TransactionalMail,MailUnavailable
from mail_brand import LOGO,SLOGAN,html_message

class SMTP:
    messages=[]
    def __init__(self,*a,**k):pass
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def login(self,*args):pass
    def send_message(self,msg,**kwargs):self.messages.append(msg);return {}
class Sources(HTMLParser):
    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        if 'src' in d:assert tag=='img' and d['src']=='cid:terakron-logo'
        assert not any(k.lower().startswith('on') for k,v in attrs)
        assert tag not in ('script','iframe','form')
mail=TransactionalMail(dict(host='smtp.hostinger.com',port=465,security='tls',username='terakron@terakron.com.br',password='qa-not-a-real-password'))
with patch('smtplib.SMTP_SSL',SMTP):
    mail.send_code('marca-qa@terakron.com.br','001234')
    mail.send_recovery('marca-qa@terakron.com.br','A'*32+'aA1!')
    mail.send_notice('marca-qa@terakron.com.br','profile')
    mail.send_notice('marca-qa@terakron.com.br','password')
for msg in SMTP.messages:
    plain=msg.get_body(preferencelist=('plain',)).get_content();markup=msg.get_body(preferencelist=('html',)).get_content()
    assert SLOGAN in plain and SLOGAN in markup and 'TeraKron' in plain
    assert 'suporte@terakron.com.br' in plain and 'suporte@terakron.com.br' in markup
    Sources().feed(markup)
    image=[p for p in msg.walk() if p.get_content_type()=='image/png'];assert len(image)==1
    assert image[0]['Content-ID']=='<terakron-logo>' and image[0].get_payload(decode=True)==LOGO.read_bytes()
    assert 'qa-not-a-real-password' not in msg.as_string()
assert '48 horas' in SMTP.messages[0].get_body(preferencelist=('plain',)).get_content()
assert '48 horas' in SMTP.messages[1].get_body(preferencelist=('plain',)).get_content()
markup=html_message('Olá,\n\nEste é um exemplo de apresentação da mensagem.\nO código mostrado nesta prévia não é válido: 000000.\n\nEquipe TeraKron')
preview=markup.replace('cid:terakron-logo','data:image/png;base64,'+base64.b64encode(LOGO.read_bytes()).decode())
with TemporaryDirectory(prefix='terakron-mail-brand-qa-') as scratch:
    output=Path(scratch)/'email-marca.html'
    output.write_text(preview,encoding='utf8')
    assert output.read_text(encoding='utf8')==preview
assert '&lt;script&gt;' in html_message('<script>não executar</script>')
with patch('mail_brand.LOGO',Path('arquivo-de-marca-inexistente-qa.png')):
    try:mail.send_code('marca-qa@terakron.com.br','001234')
    except MailUnavailable as error:assert 'arquivo-de-marca' not in str(error)
    else:raise AssertionError('Falha de asset não foi tratada')
print('APROVADO: confirmação,recuperação e dois avisos com marca/slogan,logo oficial CID,alternativa texto,48h onde aplicável,sem imagem remota/rastreamento/script ou credencialSMTP na mensagem.')
