"""`/api/enviar-mensaje/`: deshabilitada, responde 410 (docs/SEGURIDAD.md §2.18).

No pedía autenticación: con `idSesion`, `numero` y `mensaje` cualquiera enviaba WhatsApp
desde el número de cualquier cliente a sus contactos y averiguaba qué números eran
contactos de una sesión. La única clave que se podía reutilizar, la de la API v1
(`whatsapp/api_rest.py`, `X-API-Key` = `NODE_SECRET_KEY`), es de la plataforma y no tiene
dueño: no permite comprobar que `idSesion` sea de quien llama. Por eso la vista no lee el
cuerpo ni consulta la base, y responde lo mismo con o sin clave, exista o no la sesión.
`csrf_exempt` se mantiene para que los clientes de API reciban este 410 y no un 403 de CSRF.
"""
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

RUTA_API_V1 = '/whatsapp/api/v1/mensajes/enviar/'


@csrf_exempt
def enviar_mensaje_view(request):
    return JsonResponse(
        {
            'status': 'error',
            'message': 'Este endpoint ya no está disponible. Para enviar mensajes usa la API v1: '
                       'POST {} con la cabecera X-API-Key.'.format(RUTA_API_V1),
            'api_v1': RUTA_API_V1,
        },
        status=410,
    )
