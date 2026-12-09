"""Ver la clave completa de una API key IA en "Editar clave" del Centro de IA: POST /crm/centro-ia/ver-clave/.

Solo el Administrador de la plataforma (`es_administrador_plataforma`) en perfil administrativo, con CSRF y por POST:
cualquier otro usuario, el anónimo y el superusuario en perfil cliente reciben 403 sin pasar por el inicio de sesión.
El alcance es el mismo del formulario "Editar clave" (`view_centro_ia._key_del_perfil` con globales): una clave global
o una del perfil del propio usuario; la de otro cliente da 403 y una que no existe, 404. Hasta `MAXIMO_POR_HORA`
vistas por usuario y hora (`whatsapp.estado_compartido`); al pasarlo, 429 y queda registrado el corte. La clave sale
solo en el cuerpo de esta respuesta, con Cache-Control: no-store; nunca va al HTML del formulario, al registro ni a los
mensajes de error. El modal la muestra en el mismo campo «Clave API» durante 30 segundos y la borra antes de guardar si
no se editó (`static/js/crm/centro_ia_ver_clave.js`): vacío sigue significando «se conserva». Cada vez que se muestra
queda en el registro de auditoría (LogEntry: quién, qué clave y sus 4 últimos caracteres, cuándo) y en el registro de
la aplicación como evento `centro_ia.ver_clave`. `ApiKeyIA.descripcion` la guarda cifrada y la entrega descifrada.
"""
import logging

from django.http import JsonResponse
from django.utils.cache import add_never_cache_headers
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_POST

from core.funciones import save_log_entry
from crm.claves_defecto import ultimos
from seguridad.perfiles import CLIENTE, es_administrador_plataforma, perfil_activo

logger = logging.getLogger(__name__)

MAXIMO_POR_HORA = 30
VENTANA_SEG = 3600
SIN_PERMISO = 'No tienes permiso para ver esta clave.'
NO_ENCONTRADA = 'No se encontró la clave.'
DEMASIADAS = 'Ya viste muchas claves en la última hora. Espera un rato y vuelve a intentarlo.'
FALLO = 'No se pudo mostrar la clave. Intenta de nuevo.'


def puede_ver(request):
    """True si quien pide es Administrador de la plataforma y no está en perfil cliente."""
    return es_administrador_plataforma(request.user) and perfil_activo(request) != CLIENTE


def _responder(datos, estado=200):
    respuesta = JsonResponse(datos, status=estado)
    add_never_cache_headers(respuesta)
    respuesta['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0, private'
    respuesta['Pragma'] = 'no-cache'
    return respuesta


def _dentro_del_limite(request):
    from whatsapp import estado_compartido
    vistas = estado_compartido.incr(f'centro_ia:ver_clave:{request.user.pk}', ttl=VENTANA_SEG)
    if vistas <= MAXIMO_POR_HORA:
        return True
    if vistas == MAXIMO_POR_HORA + 1:
        save_log_entry(f'Se frenó la vista de claves de IA: más de {MAXIMO_POR_HORA} en una hora', request, 'change')
    logger.warning('centro_ia.ver_clave_frenada usuario=%s vistas=%s', request.user.pk, vistas)
    return False


@require_POST
@csrf_protect
@sensitive_variables('valor')
def ver_clave_view(request):
    from crm.models import PerfilNegocioIA
    from crm.view_centro_ia import _key_del_perfil
    if not puede_ver(request):
        return _responder({'error': True, 'message': SIN_PERMISO}, 403)
    if not _dentro_del_limite(request):
        return _responder({'error': True, 'message': DEMASIADAS}, 429)
    texto = str(request.POST.get('pk') or '')
    if not (texto.isascii() and texto.isdigit() and len(texto) <= 12):
        return _responder({'error': True, 'message': NO_ENCONTRADA}, 404)
    perfil = PerfilNegocioIA.objects.filter(usuario=request.user).first()
    if perfil is not None:
        key = _key_del_perfil(request, perfil, con_globales=True)
    else:
        from crm.models import ApiKeyIA
        key = ApiKeyIA.objects.filter(pk=int(texto), perfil__isnull=True, es_global=True, status=True).first()
    if key is None:
        from crm.models import ApiKeyIA
        if ApiKeyIA.objects.filter(pk=int(texto), status=True).exists():
            return _responder({'error': True, 'message': SIN_PERMISO}, 403)
        return _responder({'error': True, 'message': NO_ENCONTRADA}, 404)
    try:
        valor = key.descripcion or ''
        fin = ultimos(key)
        save_log_entry(f'Vio la clave completa de la API key IA {key.pk} (termina en …{fin or "----"})', request,
                       'change', obj=key)
        logger.info('centro_ia.ver_clave usuario=%s clave=%s ultimos=%s global=%s', request.user.pk, key.pk,
                    fin or '----', bool(key.es_global and key.perfil_id is None))
    except Exception as ex:
        logger.error('centro_ia.ver_clave falló clave=%s (%s)', key.pk, type(ex).__name__)
        return _responder({'error': True, 'message': FALLO}, 500)
    return _responder({'error': False, 'clave': valor})
