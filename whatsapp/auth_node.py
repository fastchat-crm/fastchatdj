"""Autenticación de las llamadas Node → Django (webhook Baileys, lote y latido).

Node manda `X-API-Key: <NODE_SECRET_KEY>` en cada POST: la misma clave
compartida que Django usa para llamar a Node. La comparación es de tiempo
constante y falla cerrada si la clave no está configurada. Ver
docs/SEGURIDAD.md §2.13.
"""
import hmac
import logging

from django.conf import settings
from django.http import JsonResponse

logger = logging.getLogger(__name__)


def exigir_clave_node(request, origen):
    """None si la llamada trae la clave de Node; si no, la respuesta 401 lista para devolver.

    Se llama antes de leer el cuerpo. El aviso en el log lleva solo la IP del
    cliente: nunca el cuerpo ni la clave recibida.
    """
    esperada = getattr(settings, 'NODE_SECRET_KEY', '') or ''
    recibida = request.headers.get('X-API-Key') or request.META.get('HTTP_X_API_KEY') or ''
    if esperada and recibida and hmac.compare_digest(str(recibida).encode('utf-8'), str(esperada).encode('utf-8')):
        return None

    from core.funciones import get_client_ip
    logger.warning('%s: llamada rechazada sin X-API-Key válida (ip=%s)', origen, get_client_ip(request))
    return JsonResponse({'error': 'unauthorized'}, status=401)
