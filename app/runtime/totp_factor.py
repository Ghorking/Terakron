"""TOTP para aplicativo autenticador (RFC 4226/6238).

Não cria sessões nem persiste segredos. O coordenador deve guardar o segredo
somente na identidade cifrada e consumir o contador em transação atômica.
Referências: https://www.rfc-editor.org/rfc/rfc6238 e /rfc/rfc4226.
"""
import base64
import hashlib
import hmac
import math
import re
import secrets
from urllib.parse import quote, urlencode


class TotpFactor:
    PERIOD = 30
    DIGITS = 6
    SECRET_BYTES = 20

    @classmethod
    def new_secret(cls):
        return base64.b32encode(secrets.token_bytes(cls.SECRET_BYTES)).decode('ascii').rstrip('=')

    @classmethod
    def _decode(cls, secret):
        if not isinstance(secret, str) or not re.fullmatch(r'[A-Z2-7]{32}', secret):
            raise ValueError('Configuração do autenticador inválida.')
        return base64.b32decode(secret)

    @staticmethod
    def _hotp(key, counter, digits=6, algorithm='sha1'):
        if type(counter) is not int or not 0 <= counter < 2**64:
            raise ValueError('Contador inválido.')
        if digits not in (6, 8) or algorithm not in ('sha1', 'sha256', 'sha512'):
            raise ValueError('Parâmetros inválidos.')
        digest = hmac.new(key, counter.to_bytes(8, 'big'), getattr(hashlib, algorithm)).digest()
        offset = digest[-1] & 15
        number = int.from_bytes(digest[offset:offset + 4], 'big') & 0x7fffffff
        return str(number % 10**digits).zfill(digits)

    @classmethod
    def counter(cls, now):
        if type(now) not in (int, float) or not math.isfinite(now) or not 0 <= now < cls.PERIOD * 2**64:
            raise ValueError('Horário inválido.')
        return int(now // cls.PERIOD)

    @classmethod
    def matching_counter(cls, secret, code, now, *, last_counter=-1):
        """Retorna contador novo ou None; não aceita código já consumido.

        A persistência atômica de last_counter é responsabilidade do chamador.
        Tolerância fixa de um passo em cada direção, sem ampliar por entrada HTTP.
        """
        key = cls._decode(secret)
        current = cls.counter(now)
        if type(last_counter) is not int or last_counter < -1:
            raise ValueError('Contador anterior inválido.')
        if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code):
            return None
        matched = None
        for counter in (current - 1, current, current + 1):
            if not 0 <= counter < 2**64:
                continue
            valid = hmac.compare_digest(cls._hotp(key, counter), code)
            if valid and counter > last_counter:
                matched = counter  # Em colisão, consumir o maior contador aceito.
        return matched

    @classmethod
    def provisioning_uri(cls, secret, account):
        cls._decode(secret)
        if not isinstance(account, str) or not 1 <= len(account) <= 254 or any(ord(c) < 32 or ord(c) == 127 for c in account):
            raise ValueError('Identificação do autenticador inválida.')
        label = quote('TeraKron:' + account, safe='')
        return 'otpauth://totp/' + label + '?' + urlencode(dict(
            secret=secret, issuer='TeraKron', algorithm='SHA1', digits=cls.DIGITS, period=cls.PERIOD))
