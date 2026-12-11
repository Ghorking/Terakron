"""Marca oficial em mensagens sem buscar recursos remotos ou rastrear abertura."""
from html import escape
from pathlib import Path

NAME = 'TeraKron'
SLOGAN = 'Organize. Proteja. Cresça.'
LOGO = Path(__file__).with_name('mail_assets') / 'logotipo.png'

def html_message(body):
    lines = ''.join('<p style="margin:0 0 14px">'+escape(p).replace('\n','<br>')+'</p>'
                    for p in body.split('\n\n') if p)
    return ('<!doctype html><html lang="pt-BR"><head><meta name="viewport" content="width=device-width,initial-scale=1"></head>'
            '<body style="margin:0;background:#f2f7f4;color:#183c32;font:16px/1.6 Arial,sans-serif">'
            '<div style="max-width:560px;margin:20px auto;padding:24px;background:#fff;border:1px solid #d8e5dd;border-radius:10px">'
            '<img src="cid:terakron-logo" width="175" alt="TeraKron" style="max-width:100%;height:auto;display:block">'
            '<p style="font-size:13px;color:#54685f;margin:6px 0 24px">'+escape(SLOGAN)+'</p>'
            +lines+'<p style="font-size:13px;border-top:1px solid #d8e5dd;padding-top:16px">'
            'Preciso de ajuda: <a style="color:#08744d" href="mailto:suporte@terakron.com.br">suporte@terakron.com.br</a>'
            '</p></div></body></html>')

def apply_brand(message, body):
    text=body+'\n\n'+NAME+'\n'+SLOGAN+'\nPreciso de ajuda: suporte@terakron.com.br\n'
    message.set_content(text)
    message.add_alternative(html_message(body),subtype='html')
    message.get_payload()[-1].add_related(LOGO.read_bytes(),maintype='image',subtype='png',cid='<terakron-logo>',disposition='inline',filename='terakron-logo.png')
