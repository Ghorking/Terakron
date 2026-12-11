"""Build a branded release message without opening an SMTP connection."""
from email.message import EmailMessage
from html import escape
import re
from urllib.parse import urlsplit

from mail_brand import LOGO, NAME, SLOGAN

SENDER = 'terakron@terakron.com.br'


def build_release_message(recipient, version, changes, unsubscribe_url, *, image=None, image_alt=''):
    """Return multipart text/HTML with an optional inline PNG illustration."""
    if not isinstance(recipient, str) or not re.fullmatch(r'[^\s@,<>]+@[^\s@,<>]+', recipient):
        raise ValueError('Informe um destinatário válido.')
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]+\.[0-9]{4}', version):
        raise ValueError('Informe uma versão válida.')
    if not isinstance(changes, (list, tuple)) or not 1 <= len(changes) <= 8 or any(
        not isinstance(item, str) or not 1 <= len(item.strip()) <= 240 for item in changes
    ):
        raise ValueError('Informe de uma a oito novidades curtas.')
    link = urlsplit(unsubscribe_url)
    if (link.scheme, link.netloc, link.path) != ('https', 'terakron.com.br', '/novidades/descadastro') or not link.query or link.fragment:
        raise ValueError('Informe um link de descadastro do TeraKron.')
    if image is not None and (not isinstance(image, bytes) or not image.startswith(b'\x89PNG\r\n\x1a\n')
                              or len(image) > 800_000 or not image_alt.strip()):
        raise ValueError('Informe uma ilustração PNG e um texto alternativo.')

    message = EmailMessage()
    title = 'Novidades do TeraKron'
    message['From'] = f'{NAME} <{SENDER}>'
    message['To'] = recipient
    message['Subject'] = title
    message['List-Unsubscribe'] = '<' + unsubscribe_url + '>'
    items = [item.strip() for item in changes]
    message.set_content(title + '\n' + SLOGAN + '\n\n' + '\n'.join('- ' + item for item in items)
                        + '\n\nDeixar de receber novidades: ' + unsubscribe_url + '\n')
    list_html = ''.join('<li style="margin-bottom:10px">' + escape(item) + '</li>' for item in items)
    illustration = ''
    if image is not None:
        illustration = ('<p><img src="cid:release-illustration" width="480" style="display:block;max-width:100%;height:auto"'
                        + ' alt="' + escape(image_alt, quote=True) + '"></p>')
    message.add_alternative(
        '<!doctype html><html lang="pt-BR"><head><meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        '<body style="margin:0;background:#eef4ef;color:#182f28;font:16px/1.6 Arial,sans-serif">'
        '<div style="max-width:560px;margin:20px auto;padding:24px;background:#fff;color:#182f28;border:1px solid #cddbd3">'
        '<img src="cid:terakron-logo" width="175" alt="TeraKron" style="display:block;max-width:100%;height:auto">'
        '<p style="margin:6px 0 20px">' + escape(SLOGAN) + '</p><h1 style="font-size:21px">' + escape(title)
        + '</h1><ul style="padding-left:20px">' + list_html + '</ul>' + illustration
        + '<p style="border-top:1px solid #cddbd3;padding-top:14px"><a style="color:#086748" href="'
        + escape(unsubscribe_url, quote=True) + '">Deixar de receber novidades</a></p></div></body></html>', subtype='html')
    rich = message.get_body(preferencelist=('html',))
    rich.add_related(LOGO.read_bytes(), maintype='image', subtype='png', cid='<terakron-logo>',
                     disposition='inline', filename='terakron-logo.png')
    if image is not None:
        rich.add_related(image, maintype='image', subtype='png', cid='<release-illustration>',
                         disposition='inline', filename='novidades.png')
    return message
