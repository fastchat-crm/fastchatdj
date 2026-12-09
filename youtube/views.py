"""Pantallas de YouTube: cuentas (canales), inicio de sesión con Google y subir video. Los comentarios están en la
bandeja única (`/comentarios/youtube/`, `whatsapp/view_bandeja.py`).

Las comunes son envoltorios de `whatsapp/view_cuentas_oauth.py`. `nuevaPublicacionView` (`/publicaciones/youtube/nueva/`,
con el permiso de la llave `/publicaciones/youtube/`; la URL de antes, `/youtube/publicaciones/`, solo redirige aquí) es
donde se sube un video: privacidad,
"hecho para niños", contenido sintético y promoción pagada son obligatorios y sin valor por defecto, con el
aviso legal de YouTube y la cuenta autora a la vista (Funcionalidad mínima obligatoria de YouTube).
"""
import logging
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext, gettext_lazy
from django.views.decorators.cache import never_cache

from core.funciones import addData, log, secure_module
from seguridad.idioma import con_idioma
from whatsapp import bandeja, estado_compartido
from whatsapp import cuentas_oauth as co
from whatsapp import view_cuentas_oauth as comunes
from whatsapp import publicaciones_unificadas as pub

from . import cuota
from .servicio import (LARGO_DESCRIPCION, LARGO_ETIQUETAS, LARGO_TITULO, MAXIMO_VIDEO, PRIVACIDADES, TIPOS_VIDEO,
                       ServicioYouTube)

logger = logging.getLogger(__name__)

RED = 'youtube'
RUTA_PERMISO = '/whatsapp/sesiones/youtube/'
OPCIONES_PRIVACIDAD = (('private', gettext_lazy('Privado')), ('unlisted', gettext_lazy('No listado')),
                       ('public', gettext_lazy('Público')))
SI_NO = (('no', gettext_lazy('No')), ('si', gettext_lazy('Sí')))


@con_idioma
@login_required
@secure_module
@never_cache
def cuentasView(request):
    return comunes.cuentas(request, RED)


@con_idioma
@login_required
@never_cache
def oauthInicioView(request):
    return bandeja.con_guardia(request, RUTA_PERMISO, comunes.oauth_inicio, RED)


@con_idioma
@login_required
@never_cache
def oauthCallbackView(request):
    return bandeja.con_guardia(request, RUTA_PERMISO, comunes.oauth_callback, RED)


def _validar(datos, archivo, enlace=None):
    """(metadatos, errores) del formulario de subida; los errores nunca repiten el valor recibido. Con `enlace` (de
    captación), su URL va al final de la descripción."""
    errores = {}
    titulo = ' '.join(str(datos.get('titulo') or '').split())
    descripcion = str(datos.get('descripcion') or '').strip()
    if enlace:
        descripcion = f"{descripcion}\n\n{enlace['url']}".strip()
    etiquetas = [e.strip() for e in str(datos.get('etiquetas') or '').split(',') if e.strip()]
    if not titulo or len(titulo) > LARGO_TITULO:
        errores['titulo'] = gettext('Escribe un título de 1 a %(largo)s caracteres.') % {'largo': LARGO_TITULO}
    elif re.search(r'[<>]', titulo):
        errores['titulo'] = gettext('YouTube no admite los signos < ni > en el título.')
    if len(descripcion.encode('utf-8')) > LARGO_DESCRIPCION:
        errores['descripcion'] = gettext('La descripción supera el máximo de YouTube (5.000 bytes).')
    elif re.search(r'[<>]', descripcion):
        errores['descripcion'] = gettext('YouTube no admite los signos < ni > en la descripción.')
    if len(','.join(etiquetas)) > LARGO_ETIQUETAS or any(re.search(r'[<>]', e) for e in etiquetas):
        errores['etiquetas'] = gettext('Las etiquetas suman más de 500 caracteres o llevan < o >.')
    privacidad = datos.get('privacidad')
    if privacidad not in PRIVACIDADES:
        errores['privacidad'] = gettext('Elige quién puede ver el video.')
    decisiones = {}
    for campo, texto in (('para_ninos', gettext('Indica si el video es para niños.')),
                         ('sintetico', gettext('Indica si el video tiene contenido alterado o sintético realista.')),
                         ('promocion', gettext('Indica si el video tiene promoción pagada.'))):
        if datos.get(campo) not in ('si', 'no'):
            errores[campo] = texto
        decisiones[campo] = datos.get(campo) == 'si'
    if archivo is None:
        errores['archivo'] = gettext('Elige el archivo del video.')
    else:
        extension = archivo.name.rsplit('.', 1)[-1].lower() if '.' in archivo.name else ''
        if extension not in TIPOS_VIDEO:
            errores['archivo'] = gettext('Formato no admitido. Usa MP4, MOV, M4V, WEBM, AVI, MPG, MKV o 3GP.')
        elif not archivo.size or archivo.size > MAXIMO_VIDEO:
            errores['archivo'] = gettext('El video debe pesar entre 1 byte y 100 MB.')
    metadatos = {'titulo': titulo, 'descripcion': descripcion, 'etiquetas': etiquetas, 'privacidad': privacidad,
                 'notificar': datos.get('notificar') == 'si', **decisiones}
    return metadatos, errores


@login_required
def publicacionesView(request):
    """`/youtube/publicaciones/`, la URL por red de antes: solo redirige al formulario, `/publicaciones/youtube/nueva/`."""
    return pub.redirigir_desde_red(request, RED, pub.url_formulario_red(RED))


@con_idioma
@login_required
@never_cache
def nuevaPublicacionView(request):
    """`/publicaciones/youtube/nueva/`: el formulario de la red, con el permiso de su llave `/publicaciones/youtube/`."""
    return bandeja.con_guardia(request, pub.url_publicaciones_red(RED), _formulario)


def _formulario(request):
    usuario = request.user
    lista = list(co.cuentas_del_equipo(usuario, RED))
    valor = (request.POST.get('cuenta') if request.method == 'POST' else request.GET.get('cuenta')) or ''
    cuenta = co.cuenta_del_equipo(usuario, RED, valor) if valor else (lista[0] if len(lista) == 1 else None)
    errores, enviados = {}, {}
    if request.method == 'POST':
        enviados = {clave: request.POST.get(clave, '') for clave in
                    ('titulo', 'descripcion', 'etiquetas', 'privacidad', 'para_ninos', 'sintetico', 'promocion',
                     'notificar', 'enlace')}
        enlace = co.enlace_elegido(usuario, request.POST.get('enlace'))
        metadatos, errores = _validar(request.POST, request.FILES.get('archivo'), enlace)
        if request.POST.get('enlace') and enlace is None:
            errores['enlace'] = gettext('Ese enlace de captación no está entre los tuyos.')
        if cuenta is None:
            errores['cuenta'] = gettext('Elige el canal donde se publica.')
        if not errores:
            respuesta = _subir(request, cuenta, request.FILES['archivo'], metadatos)
            if respuesta is not None:
                return respuesta
            errores['general'] = gettext('No se subió el video.')
    data = {'titulo': gettext('Subir video a YouTube'),
            'descripcion': gettext('El video se sube a tu canal con lo que decidas aquí'), 'ruta': request.path}
    addData(request, data)
    data.update({
        'cuentas': [{'id': s.pk, 'nombre': s.nombre, 'activa': cuenta is not None and s.pk == cuenta.pk}
                    for s in lista],
        'cuenta': cuenta, 'errores': errores, 'enviados': enviados, 'opciones_privacidad': OPCIONES_PRIVACIDAD,
        'si_no': SI_NO, 'cuota': cuota.uso(), 'subidas': cuota.uso(cuota.SUBIDAS),
        'conexion': co.estado_conexion(RED, usuario, bandeja.rutas_del_usuario(usuario)),
        'largo_titulo': LARGO_TITULO, 'largo_descripcion': LARGO_DESCRIPCION,
        'formatos': ','.join(f'.{e}' for e in TIPOS_VIDEO), 'enlaces': co.enlaces_de_captacion(usuario),
    })
    return render(request, 'youtube/publicar.html', data)


def _subir(request, cuenta, archivo, metadatos):
    config = getattr(cuenta, 'config_oauth', None)
    if config is None:
        messages.error(request, gettext(co.RECONECTAR))
        return None
    try:
        co.token_vigente(config)
        video = ServicioYouTube(config).subir(archivo, metadatos)
    except co.ErrorRed as error:
        if error.reconectar:
            co.marcar_error(config, error.mensaje, reconectar=True)
        messages.error(request, gettext(error.mensaje))
        return None
    except cuota.CuotaAgotada as agotada:
        messages.error(request, gettext(agotada.mensaje))
        return None
    log(f'Video subido a YouTube ({metadatos["privacidad"]})', request, 'add', obj=cuenta.pk)
    from whatsapp.publicaciones_unificadas import clave_cache
    estado_compartido.delete(clave_cache(RED, cuenta))
    privacidad = str(dict(OPCIONES_PRIVACIDAD).get(video.get('privacidad') or metadatos['privacidad'], '')).lower()
    messages.success(request, gettext('Video subido a %(nombre)s como %(privacidad)s. YouTube lo está procesando: '
                                      'puede tardar unos minutos en aparecer.')
                     % {'nombre': cuenta.nombre, 'privacidad': privacidad})
    return HttpResponseRedirect(f'/publicaciones/youtube/videos/?cuenta={cuenta.pk}')
