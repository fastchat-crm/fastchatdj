"""Solicitudes de eliminación de datos que envía Meta (callback «User data deletion» de la app).

Solo se REGISTRAN: nada se borra de forma automática. El administrador las ve en Configuración del sitio →
pestaña Legal y las atiende a mano.

Dónde se guardan, sin esquema nuevo: una fila de `ParametroSistema` por usuario y día, grupo `general`, tipo
`texto` y `editable=False` (el editor genérico de parámetros no la toca). La clave es `eliminacion_meta_` más el
SHA-256 del código de confirmación, así el código no queda en claro en la base. El valor es JSON con la fecha de
recepción y la huella del usuario de Meta (`huella_usuario`: HMAC con la SECRET_KEY de Django), nunca el id en claro.

Código de confirmación: HMAC con la SECRET_KEY de la huella del usuario y el día. No se puede adivinar ni enumerar
sin la SECRET_KEY, y el mismo usuario el mismo día recibe el mismo código y la misma fila (Meta reintenta).

Firma: `signed_request` = `<firma_b64url>.<payload_b64url>`, firma HMAC-SHA256 del payload codificado con el
app_secret (se aceptan todos los de `meta.credenciales.get_meta_app_secrets`). Se compara en tiempo constante.
El payload debe traer `issued_at` (Meta lo envía siempre): se rechaza si falta, si tiene más de 24 horas o si
está más de cinco minutos en el futuro (un reintento del mismo día reutiliza la solicitud).
"""
import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import date, datetime

from django.utils.crypto import salted_hmac

PREFIJO = 'eliminacion_meta_'
GRUPO = 'general'
ETIQUETA = 'Legal · solicitud de eliminación de datos (Meta)'
DESCRIPCION = 'La registra el callback de eliminación de datos de Meta. Se atiende a mano: no borra datos. No editar.'
ALGORITMO = 'HMAC-SHA256'
MAX_SIGNED_REQUEST = 4096
LARGO_FIRMA = 32
BYTES_CODIGO = 16
MAX_LISTA = 50
VIGENCIA_SEGUNDOS = 86400
TOLERANCIA_FUTURO_SEGUNDOS = 300
LARGO_CODIGO = 22
_BASE64URL = re.compile(r'^[A-Za-z0-9_-]+={0,2}$')
_CODIGO = re.compile(r'^[A-Za-z0-9_-]{22}$')
_USUARIO = re.compile(r'^[A-Za-z0-9_-]{1,64}$')


class SolicitudInvalida(ValueError):
    """El signed_request no es válido. El mensaje no se muestra a quien llama."""


def _decodificar(parte):
    if not _BASE64URL.match(parte):
        raise SolicitudInvalida('base64url')
    try:
        return base64.urlsafe_b64decode(parte.rstrip('=') + '=' * (-len(parte.rstrip('=')) % 4))
    except (binascii.Error, ValueError):
        raise SolicitudInvalida('base64url')


def _firma(secreto, payload):
    return hmac.new(secreto.encode('utf-8'), payload.encode('ascii'), hashlib.sha256).digest()


def leer_signed_request(valor, secretos, ahora=None):
    """Devuelve el user_id de un signed_request firmado con alguno de `secretos` y vigente; si no, SolicitudInvalida."""
    if not isinstance(valor, str) or not valor or len(valor) > MAX_SIGNED_REQUEST:
        raise SolicitudInvalida('largo')
    partes = valor.split('.')
    if len(partes) != 2 or not all(partes):
        raise SolicitudInvalida('formato')
    firma_b64, payload_b64 = partes
    firma = _decodificar(firma_b64)
    _decodificar(payload_b64)
    if len(firma) != LARGO_FIRMA:
        raise SolicitudInvalida('firma')
    validos = [s for s in (secretos or []) if s]
    if not validos:
        raise SolicitudInvalida('sin secreto')
    coincide = False
    for secreto in validos:
        coincide = hmac.compare_digest(firma, _firma(secreto, payload_b64)) or coincide
    if not coincide:
        raise SolicitudInvalida('firma')
    try:
        datos = json.loads(_decodificar(payload_b64).decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise SolicitudInvalida('payload')
    if not isinstance(datos, dict) or str(datos.get('algorithm', '')).upper() != ALGORITMO:
        raise SolicitudInvalida('algoritmo')
    emitido = datos.get('issued_at')
    if isinstance(emitido, bool) or not isinstance(emitido, int):
        raise SolicitudInvalida('issued_at')
    ahora = int(time.time()) if ahora is None else ahora
    if ahora - emitido > VIGENCIA_SEGUNDOS or emitido - ahora > TOLERANCIA_FUTURO_SEGUNDOS:
        raise SolicitudInvalida('issued_at fuera de plazo')
    usuario = datos.get('user_id')
    if isinstance(usuario, int) and not isinstance(usuario, bool):
        usuario = str(usuario)
    if not isinstance(usuario, str) or not _USUARIO.match(usuario):
        raise SolicitudInvalida('user_id')
    return usuario


def huella_usuario(usuario):
    """Huella del user_id de Meta para buscarlo luego sin guardarlo en claro."""
    return salted_hmac('seguridad.eliminacion_datos', str(usuario), algorithm='sha256').hexdigest()


def _clave(codigo):
    return PREFIJO + hashlib.sha256(codigo.encode('utf-8')).hexdigest()[:48]


def _hoy():
    return date.today()


def codigo_del_dia(huella, dia):
    """Código de confirmación del usuario (por su huella) para ese día; no se puede calcular sin la SECRET_KEY."""
    firma = salted_hmac('seguridad.eliminacion_datos.codigo', '{}:{}'.format(huella, dia.isoformat()),
                        algorithm='sha256').digest()
    return base64.urlsafe_b64encode(firma).decode('ascii')[:LARGO_CODIGO]


def registrar_solicitud(usuario, request=None):
    """Registra la solicitud (una por usuario y día) y devuelve su código de confirmación."""
    from django.db import IntegrityError, transaction
    from seguridad.models import ParametroSistema
    huella = huella_usuario(usuario)
    codigo = codigo_del_dia(huella, _hoy())
    clave = _clave(codigo)
    if ParametroSistema.objects.filter(clave=clave).exists():
        return codigo
    valor = {'recibida': datetime.now().isoformat(timespec='seconds'), 'usuario': huella, 'estado': 'recibida'}
    fila = ParametroSistema(clave=clave, etiqueta=ETIQUETA, descripcion=DESCRIPCION, grupo=GRUPO,
                            tipo='texto', valor=json.dumps(valor), editable=False, orden=0)
    try:
        with transaction.atomic():
            fila.save(request=request)
    except IntegrityError:
        pass
    return codigo


def _fecha(valor):
    try:
        datos = json.loads(valor or '')
        return datetime.fromisoformat(str(datos.get('recibida')))
    except (TypeError, ValueError, AttributeError):
        return None


def fecha_de_solicitud(codigo):
    """Fecha en que se recibió la solicitud del código, o None. Hace el mismo trabajo con un código mal formado."""
    from seguridad.models import ParametroSistema
    if not isinstance(codigo, str) or not _CODIGO.match(codigo):
        codigo = secrets.token_urlsafe(BYTES_CODIGO)
    valor = ParametroSistema.objects.filter(clave=_clave(codigo), status=True).values_list('valor', flat=True).first()
    return _fecha(valor) if valor else None


def solicitudes_recibidas(limite=MAX_LISTA):
    """Últimas solicitudes para el administrador: [{'recibida', 'huella'}], la más nueva primero."""
    from seguridad.models import ParametroSistema
    filas = (ParametroSistema.objects.filter(clave__startswith=PREFIJO, status=True)
             .order_by('-fecha_registro', '-id').values_list('valor', flat=True)[:limite])
    resultado = []
    for valor in filas:
        try:
            datos = json.loads(valor or '')
        except ValueError:
            continue
        if isinstance(datos, dict):
            resultado.append({'recibida': _fecha(valor), 'huella': str(datos.get('usuario', ''))[:12]})
    return resultado
