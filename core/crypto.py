"""Cifrado simetrico (Fernet) para secretos en BD.

Clave derivada del SECRET_KEY de Django — mismo secreto que firma cookies.
Si el SECRET_KEY rota, los tokens cifrados ya guardados dejan de poder
descifrarse; en ese caso `decrypt_text` devuelve el valor tal cual (legacy /
fallback) para no romper el flujo y un log de warning.

Uso:
    from core.crypto import encrypt_text, decrypt_text, EncryptedTextField

    # En un model:
    access_token = EncryptedTextField(...)
    # Escrituras y lecturas son transparentes: en BD se guarda cifrado,
    # en Python se ve plaintext.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import re

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import models

logger = logging.getLogger(__name__)

_FERNET: Fernet | None = None


def _fernet() -> Fernet:
    global _FERNET
    if _FERNET is None:
        digest = hashlib.sha256(settings.SECRET_KEY.encode('utf-8')).digest()
        key = base64.urlsafe_b64encode(digest)
        _FERNET = Fernet(key)
    return _FERNET


def _looks_fernet(value: str) -> bool:
    """Heuristica: un token Fernet empieza con 'gAAAAA' (version byte 0x80
    codificado en base64url). Evita cifrar dos veces el mismo valor."""
    return isinstance(value, str) and value.startswith('gAAAAA') and len(value) > 50


def _es_token_valido(value) -> bool:
    """True solo si `value` es un token Fernet que se descifra con la clave actual. Lo demás (texto en claro que empieza
    por 'gAAAAA', caracteres no ASCII, tokens de otra SECRET_KEY) no cuenta como cifrado."""
    if not _looks_fernet(value):
        return False
    try:
        _fernet().decrypt(value.encode('ascii'))
    except (InvalidToken, ValueError, UnicodeError):
        return False
    return True


def _forma_de_token(value) -> bool:
    """True si `value` es un token Fernet bien formado (versión 0x80, 57 + 16·n bytes en base64url), sin mirar la firma.
    Un token de otra SECRET_KEY lo es; un texto que solo empieza por 'gAAAAA' o lleva caracteres no ASCII, no."""
    if not _looks_fernet(value) or not re.fullmatch(r'[A-Za-z0-9_-]+={0,2}', value):
        return False
    try:
        crudo = base64.urlsafe_b64decode(value.encode('ascii'))
    except (ValueError, UnicodeError, binascii.Error):
        return False
    return len(crudo) >= 73 and crudo[0] == 0x80 and (len(crudo) - 57) % 16 == 0


def encrypt_text(plain: str) -> str:
    if plain in (None, ''):
        return plain
    if _es_token_valido(plain) or _forma_de_token(plain):
        # Un token de otra SECRET_KEY no se vuelve a cifrar: si se vuelve a la clave anterior, se recupera.
        return plain
    return _fernet().encrypt(plain.encode('utf-8')).decode('ascii')


def decrypt_text(cipher: str) -> str:
    if cipher in (None, ''):
        return cipher
    if not _looks_fernet(cipher):
        # Legacy / plaintext — devolver tal cual sin log (es el caso normal
        # antes de la migracion que cifra datos existentes).
        return cipher
    try:
        return _fernet().decrypt(cipher.encode('ascii')).decode('utf-8')
    except (InvalidToken, ValueError, UnicodeError):
        logger.warning("decrypt_text: no se pudo descifrar (SECRET_KEY distinta o valor no válido). Devuelvo raw.")
        return cipher


class ClaveNoDescifrada(Exception):
    """La clave leída sigue siendo un token Fernet: no se descifró (SECRET_KEY distinta o código viejo). No es un fallo
    del proveedor: no se lo llama y la clave no se apaga (`crm.topes_ia.registrar_error_de_clave`)."""

    def __init__(self):
        super().__init__('La clave no se pudo descifrar.')


def descifrado_fallido(valor) -> bool:
    """True si un valor ya leído (descifrado) todavía parece un token Fernet."""
    return _looks_fernet(valor)


def exigir_descifrada(valor):
    """Devuelve `valor` o lanza `ClaveNoDescifrada` si no se descifró. Va antes de mandar una clave a un proveedor."""
    if descifrado_fallido(valor):
        raise ClaveNoDescifrada()
    return valor


_CLAVE_HUELLA: bytes | None = None


def huella_apikey(texto) -> str:
    """HMAC-SHA256 en hex de una clave de IA en claro, con una clave derivada de SECRET_KEY solo para esto; '' si está
    vacía. Sirve para buscar por clave sin guardarla: el cifrado Fernet no es determinista."""
    global _CLAVE_HUELLA
    if not texto:
        return ''
    if _CLAVE_HUELLA is None:
        _CLAVE_HUELLA = hashlib.sha256(b'apikeyia-huella:' + settings.SECRET_KEY.encode('utf-8')).digest()
    return hmac.new(_CLAVE_HUELLA, texto.encode('utf-8'), hashlib.sha256).hexdigest()


class EncryptedTextField(models.TextField):
    """TextField que cifra transparente con Fernet en BD.

    - Escritura: `get_prep_value` cifra (idempotente — no re-cifra).
    - Lectura:   `from_db_value` descifra (tolerante — devuelve raw si no
      es un token Fernet, para soportar filas legacy sin cifrar).
    - Usar en filtros `.filter(campo=...)` NO funciona porque el cifrado
      no es determinista. Este campo es solo para secretos (tokens, keys).
    """
    description = "TextField cifrado con Fernet."

    def from_db_value(self, value, expression, connection):
        return decrypt_text(value)

    def to_python(self, value):
        # Ya llega descifrado desde from_db_value; a traves del form es plaintext.
        return value

    def get_prep_value(self, value):
        if value is None:
            return value
        return encrypt_text(str(value))


class EncryptedJSONField(models.JSONField):
    """JSONField que guarda el valor cifrado con Fernet, como un string JSON en la misma columna (sin cambio de tipo).

    - Escritura: `get_prep_value` cifra `json.dumps(valor)`; un token ya cifrado (p. ej. de otra SECRET_KEY) se deja.
    - Lectura: `from_db_value` descifra el token; una fila vieja en claro (un dict) se devuelve tal cual, y se cifra
      la próxima vez que se guarde. Si el token no se descifra, devuelve el token: guardar de nuevo no lo pierde.
    - Como `EncryptedTextField`, no sirve para filtrar por contenido.
    """
    description = "JSONField cifrado con Fernet."

    def from_db_value(self, value, expression, connection):
        valor = super().from_db_value(value, expression, connection)
        if not _looks_fernet(valor):
            return valor
        plano = decrypt_text(valor)
        if plano == valor:
            return valor
        try:
            return json.loads(plano, cls=self.decoder)
        except ValueError:
            logger.warning("EncryptedJSONField: el valor descifrado no es JSON válido.")
            return valor

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None or hasattr(value, 'as_sql') or _forma_de_token(value):
            return value
        return encrypt_text(json.dumps(value, cls=self.encoder))
