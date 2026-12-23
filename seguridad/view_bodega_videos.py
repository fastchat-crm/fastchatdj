"""Pantalla /seguridad/bodega-videos/: Bodega de videos para las autorizaciones de cada red.

Solo la abre y la opera un superusuario en perfil administrativo, en GET y en POST, también por AJAX; la comprobación
se hace aquí además de `secure_module`, como en Conexiones de la plataforma. Acciones por `action`: GET `formulario`
(la ventana de subir, editar o reemplazar) y POST `subir`, `editar`, `reemplazar` y `dar_de_baja`, con respuestas
JSON. Dar de baja es borrado lógico y no toca el archivo. La lógica vive en `seguridad/bodega_videos.py`.
Documentación: .ai/docs/bodega_videos.md.
"""
import logging
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from core.funciones import addData, log, paginador, secure_module
from seguridad import bodega_videos as bodega
from seguridad.funciones_bodega_videos import registrar_reemplazo
from seguridad.models import VideoAutorizacion
from seguridad.perfiles import ADMINISTRATIVO, INICIO, perfil_activo

logger = logging.getLogger(__name__)

FORMULARIOS = {'subir': bodega.SubidaForm, 'editar': bodega.EdicionForm, 'reemplazar': bodega.ReemplazoForm}
TITULOS_VENTANA = {'subir': 'Subir video', 'editar': 'Editar video', 'reemplazar': 'Reemplazar archivo'}


def _error(mensaje, estado, **extra):
    return JsonResponse({'error': True, 'message': mensaje, **extra}, status=estado)


def _exigir_administrador(request):
    """None si quien pide es superusuario activo en perfil administrativo; si no, el rechazo."""
    usuario = request.user
    if (getattr(usuario, 'is_superuser', False) and getattr(usuario, 'is_active', False)
            and perfil_activo(request) == ADMINISTRATIVO):
        return None
    logger.warning('bodega_videos: acceso rechazado al usuario %s', getattr(usuario, 'pk', None))
    if request.method != 'GET' or getattr(request, 'is_ajax', False):
        return _error('No tienes acceso a esta acción.', 403)
    if getattr(usuario, 'is_superuser', False) and getattr(usuario, 'is_active', False):
        messages.error(request, 'Esa pantalla es del perfil administrativo. Cambia de perfil para abrirla.')
    else:
        messages.error(request, 'No tienes acceso.')
    return HttpResponseRedirect(INICIO)


def _video(valor):
    try:
        return VideoAutorizacion.objects.filter(status=True, pk=int(valor)).first()
    except (TypeError, ValueError):
        return None


def _errores(form):
    return {campo: [str(e) for e in lista] for campo, lista in form.errors.items()}


def _formulario(request):
    modo = request.GET.get('modo', 'subir')
    if modo not in FORMULARIOS:
        return _error('No se reconoce la acción.', 400)
    video = None
    if modo != 'subir':
        video = _video(request.GET.get('id'))
        if video is None:
            return _error('No se encontró el video.', 404)
    form = FORMULARIOS[modo](instance=video)
    contexto = {'form': form, 'modo': modo, 'video': video, 'titulo_ventana': TITULOS_VENTANA[modo],
                'sugerencias': bodega.sugerencias_permisos(), 'acepta': bodega.ACEPTA,
                'maximo_mb': bodega.MAXIMO_BYTES // (1000 * 1024), 'maximo_bytes': bodega.MAXIMO_BYTES}
    return JsonResponse({'error': False, 'html': render_to_string('seguridad/bodega_videos/_formulario.html',
                                                                  contexto, request=request)})


def _guardar_con_archivo(request, form, accion, mensaje):
    with transaction.atomic():
        video = form.save(commit=False)
        video.save(request=request)
        bodega.completar_datos_archivo(video, request.FILES['archivo'].name)
        video.save(request=request, update_fields=['nombre_original', 'peso_bytes', 'duracion_seg'])
        log(mensaje.format(titulo=video.titulo), request, accion, obj=video.pk)
    return video


def _accion(request):
    accion = request.POST.get('action', '')
    if accion not in ('subir', 'editar', 'reemplazar', 'dar_de_baja'):
        return _error('No se reconoce la acción.', 400)
    video = None
    if accion != 'subir':
        video = _video(request.POST.get('id'))
        if video is None:
            return _error('No se encontró el video.', 404)
    if accion == 'dar_de_baja':
        video.status = False
        video.save(request=request)
        log(f'Dio de baja el video "{video.titulo}" de la bodega (el archivo se conserva)', request, 'del',
            obj=video.pk)
        return JsonResponse({'error': False, 'message': 'Video dado de baja. El archivo sigue en el servidor.'})
    if accion in ('subir', 'reemplazar') and 'archivo' not in request.FILES:
        return _error('Revisa los datos marcados.', 400, campos={'archivo': ['Elige el archivo del video.']})
    form = FORMULARIOS[accion](request.POST, request.FILES, instance=video)
    if not form.is_valid():
        return _error('Revisa los datos marcados.', 400, campos=_errores(form))
    reemplazado = form.cleaned_data.get('reemplaza_a')
    try:
        with transaction.atomic():
            if accion == 'subir':
                video = _guardar_con_archivo(request, form, 'add', 'Subió el video "{titulo}" a la bodega')
                mensaje = 'Video guardado en la bodega.'
            elif accion == 'reemplazar':
                _guardar_con_archivo(request, form, 'change', 'Reemplazó el archivo del video "{titulo}"')
                mensaje = 'Archivo reemplazado. El enlace cambió: copia el nuevo.'
            else:
                form.save(commit=False).save(request=request)
                log(f'Editó el video "{video.titulo}" de la bodega', request, 'change', obj=video.pk)
                mensaje = 'Cambios guardados.'
            if reemplazado is not None:
                registrar_reemplazo(reemplazado, video, request.user)
                log(f'Marcó el video "{reemplazado.titulo}" como reemplazado por "{video.titulo}"', request, 'change',
                    obj=reemplazado.pk)
                mensaje += f' «{reemplazado.titulo}» quedó como Reemplazado.'
    except ValueError as ex:
        return _error(str(ex), 400)
    except Exception as ex:
        logger.error('bodega_videos: falló la acción %s (%s)', accion, type(ex).__name__)
        return _error('No se pudo completar la acción. Vuelve a intentarlo.', 500)
    return JsonResponse({'error': False, 'message': mensaje})


def _pantalla(request):
    data = {'titulo': bodega.TITULO, 'modulo': bodega.TITULO, 'descripcion': bodega.DESCRIPCION,
            'ruta': bodega.URL_PANTALLA}
    addData(request, data)
    red, estado, texto = request.GET.get('red', ''), request.GET.get('estado', ''), request.GET.get('q', '')
    base = bodega.base_publica(request)
    filtros = [(clave, valor) for clave in request.GET if clave != 'page' for valor in request.GET.getlist(clave) if valor]
    paginador(request, bodega.filtrar(red, estado, texto), bodega.POR_PAGINA, data,
              '&' + urlencode(filtros) if filtros else '')
    data.update({
        'filas': [bodega.fila(video, base) for video in data['listado']], 'total': data['paging']['total'],
        'redes': VideoAutorizacion.REDES, 'estados': VideoAutorizacion.ESTADOS,
        'filtro_red': red, 'filtro_estado': estado, 'filtro_texto': texto.strip()[:100],
        'filtrado': bool(red or estado or texto.strip()),
    })
    return render(request, 'seguridad/bodega_videos/panel.html', data)


@login_required
@require_http_methods(['GET', 'POST'])
@secure_module
@never_cache
@csrf_protect
def bodega_videos_view(request):
    bloqueo = _exigir_administrador(request)
    if bloqueo is not None:
        return bloqueo
    if request.method == 'POST':
        return _accion(request)
    if request.GET.get('action') == 'formulario':
        return _formulario(request)
    return _pantalla(request)
