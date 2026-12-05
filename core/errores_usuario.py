import json
import logging
import re

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import DatabaseError
from django.http import Http404

logger = logging.getLogger(__name__)

MENSAJE_GENERAL = 'No pudimos completar esta acción. Inténtalo de nuevo en unos minutos. Si el problema sigue, avisa a tu administrador.'

TIPOS_TECNICOS = (
    KeyError, AttributeError, TypeError, IndexError, LookupError, ImportError, OSError, RuntimeError,
    ZeroDivisionError, UnicodeError, json.JSONDecodeError, DatabaseError, ObjectDoesNotExist, Http404,
)
TIPOS_DE_NEGOCIO = (NameError, ValidationError, PermissionDenied)
MODULOS_TECNICOS = ('requests', 'urllib', 'urllib3', 'http', 'socket', 'ssl', 'MySQLdb', 'pymysql', 'psycopg2', 'redis', 'aiohttp')
PATRON_TECNICO = re.compile(
    r'invalid literal|could not convert|not enough values|too many values|time data|unsupported operand|'
    r'object is not|has no attribute|Traceback|\bSELECT\b|\bINSERT\b|\bUPDATE\b|\bFOREIGN KEY\b|Errno|'
    r'matching query does not exist|NoneType|unexpected keyword|positional argument|<class |0x[0-9a-f]{6,}|'
    r'isoformat|out of range|does not match format|unconverted data|\binvalid\b|\bmust be\b|\bcannot\b|can\'t|'
    r'not supported|not in list|\bexpected\b|\bmissing\b|\bunable\b|\bfailed\b|\bnot found\b|\bnot allowed\b|'
    r'codec|ConversionSyntax|\bargument\b|\bmodule\b|\bobject\b',
    re.IGNORECASE,
)


def es_error_tecnico(ex):
    if isinstance(ex, TIPOS_DE_NEGOCIO):
        return False
    if isinstance(ex, TIPOS_TECNICOS):
        return True
    if (type(ex).__module__ or '').split('.')[0] in MODULOS_TECNICOS:
        return True
    return bool(PATRON_TECNICO.search(str(ex)))


def mensaje_de_error(request, ex, texto=MENSAJE_GENERAL, tecnico=None):
    """Texto que se muestra cuando una acción falla.

    Los avisos de negocio (los que la propia pantalla escribió para la persona) pasan tal cual. Un error técnico se
    registra en el log y la persona recibe un texto claro; el detalle técnico solo lo ve el superusuario.
    """
    if not (es_error_tecnico(ex) if tecnico is None else tecnico):
        return str(ex.messages[0]) if isinstance(ex, ValidationError) and getattr(ex, 'messages', None) else str(ex)
    usuario = getattr(request, 'user', None)
    argumentos = (getattr(request, 'method', ''), getattr(request, 'path', ''), getattr(usuario, 'pk', None))
    if isinstance(ex, (ObjectDoesNotExist, Http404)):
        logger.warning('Error mostrado como aviso general: %s %s usuario=%s (%s)', *argumentos, type(ex).__name__)
    else:
        logger.error('Error mostrado como aviso general: %s %s usuario=%s', *argumentos, exc_info=ex)
    if getattr(usuario, 'is_superuser', False):
        from whatsapp.cuentas_oauth import enmascarar
        return f'{texto} Detalle técnico: {type(ex).__name__}: {enmascarar(ex)}'
    return texto
