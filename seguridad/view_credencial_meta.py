"""Ruta vieja de las credenciales de Meta (/seguridad/credencial-meta/).

Desde el 2026-12-02 (pedido del dueño: "hay 2 ventanas de credenciales") se ven y se editan en Conexiones de la
plataforma › Meta › Credenciales (`seguridad/view_conexiones.py`). Esta ruta queda solo para no romper enlaces viejos:
GET responde 302 a esa pestaña. Un POST no guarda nada: así el formulario, la validación y el cifrado viven en un solo
lugar, con el permiso, el CSRF y la auditoría de Conexiones. Responde 410 con el aviso y la nueva dirección, en el
formato JSON que esperaba el formulario viejo.
"""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.funciones import secure_module
from seguridad.conexiones import URL_CREDENCIAL_META

MOVIDA = ('Las credenciales de Meta ahora se editan en Conexiones de la plataforma › Meta › Credenciales. Recarga y '
          'guárdalas ahí.')


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
@secure_module
@never_cache
def credencial_meta(request):
    if request.method == 'POST':
        return JsonResponse([{'error': True, 'message': MOVIDA, 'to': URL_CREDENCIAL_META}], safe=False, status=410)
    return HttpResponseRedirect(URL_CREDENCIAL_META)
