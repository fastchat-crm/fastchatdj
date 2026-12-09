"""`/publicaciones/acciones/`: ventana "Gestionar publicación" y sus acciones (ver `whatsapp/acciones_publicacion.py`).

GET `?cuenta=<id>&publicacion=<id>` devuelve la ventana dibujada; con `action=campanas`, solo el bloque "Campañas que
usan esta publicación" (`whatsapp/campanas_publicacion.py`). POST (con CSRF) `action` = `editar` (`texto`, y `titulo`
en YouTube), `ocultar`, `mostrar` o `eliminar` responde JSON {'error', 'message', 'aviso', 'publicacion'}. Una sola acción a la vez por publicación (candado en
`estado_compartido`, 409 si hay otra en curso); el rastro se registra apenas responde la red y, si después falla el CRM,
la respuesta es de éxito con `aviso`. La cuenta pasa por la
guardia de la pantalla por red de su red, como "Cifras de la publicación"; lo que no está a la vista da 404.
"""
import uuid

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.template.loader import render_to_string
from django.utils.translation import gettext
from django.views.decorators.http import require_http_methods

from seguridad.idioma import con_idioma

from . import acciones_publicacion as acciones
from . import bandeja
from . import campanas_publicacion as campanas
from . import cifras_publicacion as cifras
from . import publicaciones_unificadas as pub

ACCIONES_POST = ('editar', 'ocultar', 'mostrar', 'eliminar')
ESPEJO = {'ocultar': 'mostrar', 'mostrar': 'ocultar'}
YA_ESTA = {'ocultar': 'La publicación ya está oculta.', 'mostrar': 'La publicación ya se ve en la red.'}
CANDADO = 'publicaciones_acciones:candado'


def _no_encontrada():
    return JsonResponse({'error': True, 'message': gettext(acciones.NO_ENCONTRADA)}, status=404)


@con_idioma
@login_required
@require_http_methods(['GET', 'POST'])
def accionesPublicacionView(request):
    datos = request.POST if request.method == 'POST' else request.GET
    rutas = bandeja.rutas_del_usuario(request.user)
    cuenta = cifras.cuenta_visible(request.user, rutas, datos.get('cuenta'))
    media_id = (datos.get('publicacion') or '').strip()
    if cuenta is None or not media_id or len(media_id) > acciones.LARGO_ID:
        return _no_encontrada()
    red = pub.RED_DE_PROVEEDOR[cuenta.proveedor]
    vista = _actuar if request.method == 'POST' else _mostrar
    return bandeja.con_guardia(request, pub.url_publicaciones_red(red), vista, cuenta=cuenta, red=red,
                               media_id=media_id)


def _mostrar(request, cuenta, red, media_id):
    publicacion = acciones.buscar(request.user, cuenta, red, media_id)
    if publicacion is None:
        return _no_encontrada()
    if request.GET.get('action') == 'campanas':
        datos = campanas.de_publicacion(cuenta, red, publicacion, bandeja.rutas_del_usuario(request.user))
        return HttpResponse(render_to_string('whatsapp/publicaciones/_acciones_campanas.html', datos))
    datos = acciones.detalle(request.user, cuenta, red, publicacion)
    datos['panel'] = request.GET.get('panel') if request.GET.get('panel') in ('editar', 'eliminar', 'campanas') else ''
    datos['con_campanas'] = campanas.aplica(red)
    datos['csrf'] = get_token(request)
    return HttpResponse(render_to_string('whatsapp/publicaciones/_acciones.html', datos))


def _error(mensaje, status=400):
    return JsonResponse({'error': True, 'message': mensaje}, status=status)


def _actuar(request, cuenta, red, media_id):
    from .cuentas_oauth import puede_administrar
    accion = request.POST.get('action')
    if accion not in ACCIONES_POST:
        return _error(gettext('Acción no válida.'))
    if not puede_administrar(request.user, cuenta):
        return _error(gettext(acciones.SIN_PERMISO_CUENTA), status=403)
    candado, propio = f'{CANDADO}:{cuenta.pk}:{media_id}', uuid.uuid4().hex
    if not acciones.estado_compartido.add(candado, propio, acciones.CANDADO_SEG):
        return _error(gettext(acciones.EN_CURSO), status=409)
    try:
        return _actuar_con_candado(request, cuenta, red, media_id, accion)
    finally:
        if acciones.estado_compartido.get(candado) == propio:
            acciones.estado_compartido.delete(candado)


def _actuar_con_candado(request, cuenta, red, media_id, accion):
    publicacion = acciones.buscar(request.user, cuenta, red, media_id)
    if publicacion is None:
        return _no_encontrada()
    acciones.anotar([publicacion])
    disponible = next(a for a in publicacion['acciones'] if a['accion'] in (accion, ESPEJO.get(accion)))
    if disponible['accion'] != accion:
        return _error(gettext(YA_ESTA[accion]), status=409)
    if not disponible['permitida']:
        return _error(disponible['razon'], status=409)
    if acciones.pagina_ajena(cuenta, red, publicacion):
        return _error(gettext(acciones.OTRA_PAGINA), status=409)
    texto = titulo = ''
    descripcion = None
    if accion == 'editar':
        try:
            texto, titulo, descripcion = acciones.preparar_edicion(cuenta, red, publicacion, request.POST)
        except acciones.Rechazo as rechazo:
            return _error(rechazo.mensaje, status=rechazo.estado)
    objeto = acciones.id_fila(cuenta, red, publicacion)
    respuesta = acciones.llamar_red(red, cuenta, publicacion, accion, texto, titulo, descripcion=descripcion,
                                    privacidad=publicacion.get('privacidad_anterior', ''))
    acciones.registrar(request, cuenta, red, publicacion, accion, respuesta, objeto=objeto)
    if not respuesta['ok'] and not respuesta.get('ya_no_existe'):
        return _error(respuesta['mensaje'], status=502)
    nota = acciones.YA_NO_ESTABA if respuesta.get('ya_no_existe') else ''
    aviso = ''
    try:
        cambios = acciones.actualizar_crm(request, cuenta, red, publicacion, accion, texto, titulo, nota=nota,
                                          anterior=respuesta.get('anterior', ''))
    except Exception as ex:
        acciones.logger.warning('Acciones: la red aceptó %s en la cuenta %s pero el CRM falló: %s', accion, cuenta.pk,
                                type(ex).__name__)
        cambios = {'texto': titulo if red == 'youtube' else texto} if accion == 'editar' else {
            'eliminar': {'eliminada': True}, 'ocultar': {'oculta': True}, 'mostrar': {'oculta': False}}[accion]
        aviso = acciones.CRM_PENDIENTE.format(red=pub.NOMBRE_RED[red])
    cambios.pop('fila', None)
    publicacion.update(cambios)
    publicacion['acciones'] = acciones.acciones_de(publicacion)
    hechos = {'editar': gettext('Listo: el texto se cambió en %(red)s.'),
              'ocultar': gettext('Listo: la publicación quedó oculta en %(red)s.'),
              'mostrar': gettext('Listo: la publicación vuelve a verse en %(red)s.'),
              'eliminar': gettext('Listo: la publicación se eliminó de %(red)s.')}
    mensaje = hechos[accion] % {'red': pub.NOMBRE_RED[red]}
    if nota:
        mensaje = gettext('Ya no estaba en %(red)s: quedó marcada como eliminada en el CRM.') % {'red': pub.NOMBRE_RED[red]}
    return JsonResponse({'error': False, 'message': mensaje, 'aviso': aviso,
                         'publicacion': {'texto': publicacion['texto'], 'oculta': publicacion['oculta'],
                                         'eliminada': publicacion['eliminada'],
                                         'eliminada_texto': acciones.texto_eliminada(publicacion),
                                         'acciones': publicacion['acciones']}})
