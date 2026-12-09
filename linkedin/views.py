"""Pantallas de LinkedIn: páginas conectadas, inicio de sesión, elección de página y publicar. Los comentarios están en
la bandeja única (`/comentarios/linkedin/`, `whatsapp/view_bandeja.py`).

Las comunes son envoltorios de `whatsapp/view_cuentas_oauth.py`. `oauthPaginaView` aparece solo si el usuario
administra varias páginas: elige una y se conecta esa (los tokens esperan cifrados en Redis, ver
`servicio.conectar`). `nuevaPublicacionView` (`/publicaciones/linkedin/nueva/`, con el permiso de la llave
`/publicaciones/linkedin/`; la URL de antes, `/linkedin/publicaciones/`, solo redirige aquí) publica como la página texto,
imagen o video. Mensajes privados de páginas: la API
pública de LinkedIn no los ofrece, así que no hay bandeja de conversaciones de LinkedIn.
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables

from core.funciones import addData, log, secure_module
from seguridad.idioma import con_idioma
from whatsapp import bandeja, estado_compartido
from whatsapp import cuentas_oauth as co
from whatsapp import view_cuentas_oauth as comunes
from whatsapp import publicaciones_unificadas as pub

from . import servicio as li

logger = logging.getLogger(__name__)

RED = 'linkedin'
RUTA_PERMISO = '/whatsapp/sesiones/linkedin/'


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


@con_idioma
@login_required
@never_cache
def oauthPaginaView(request):
    return bandeja.con_guardia(request, RUTA_PERMISO, _elegir_pagina)


@sensitive_variables('datos')
def _elegir_pagina(request):
    if request.method == 'POST':
        datos = li.pendiente(request, consumir=True)
        if datos is None:
            messages.error(request, gettext(co.VUELTA_INVALIDA))
            return HttpResponseRedirect(RUTA_PERMISO)
        elegida = next((p for p in datos['paginas'] if p['id'] == request.POST.get('pagina')), None)
        if elegida is None:
            messages.error(request, gettext('Elige una de las páginas de la lista. Vuelve a pulsar "Conectar".'))
            return HttpResponseRedirect(RUTA_PERMISO)
        return comunes.guardar_y_volver(request, RED, {**elegida, 'datos': {}}, datos['tokens'])
    datos = li.pendiente(request)
    if datos is None:
        messages.error(request, gettext(co.VUELTA_INVALIDA))
        return HttpResponseRedirect(RUTA_PERMISO)
    data = {'titulo': gettext('Elige la página de LinkedIn'),
            'descripcion': gettext('Administras varias páginas: conecta una por vez'), 'ruta': request.path}
    addData(request, data)
    data['paginas'] = datos['paginas']
    return render(request, 'linkedin/elegir_pagina.html', data)


def _validar(datos, archivo, enlace=None):
    errores = {}
    texto = str(datos.get('texto') or '').strip()
    tipo = datos.get('tipo') or 'texto'
    if not texto or len(li.comentario_final(texto, enlace)) > li.LARGO_TEXTO:
        errores['texto'] = gettext('Escribe un texto de 1 a %(largo)s caracteres (con el enlace, si lo agregas).') % {
            'largo': li.LARGO_TEXTO}
    if tipo not in ('texto', 'imagen', 'video'):
        errores['tipo'] = gettext('Elige qué quieres publicar.')
    elif tipo != 'texto':
        permitidos, maximo = (li.TIPOS_IMAGEN, li.MAXIMO_IMAGEN) if tipo == 'imagen' else (li.TIPOS_VIDEO, li.MAXIMO_VIDEO)
        extension = archivo.name.rsplit('.', 1)[-1].lower() if archivo is not None and '.' in archivo.name else ''
        if archivo is None:
            errores['archivo'] = gettext('Elige el archivo que acompaña la publicación.')
        elif extension not in permitidos:
            errores['archivo'] = (gettext('Usa una imagen JPG, PNG o GIF.') if tipo == 'imagen'
                                  else gettext('LinkedIn solo acepta videos MP4.'))
        elif not archivo.size or archivo.size > maximo:
            plantilla = (gettext('La imagen debe pesar hasta %(mb)s MB.') if tipo == 'imagen'
                         else gettext('El video debe pesar hasta %(mb)s MB.'))
            errores['archivo'] = plantilla % {'mb': maximo // (1024 * 1024)}
    return texto, tipo, errores


@login_required
def publicacionesView(request):
    """`/linkedin/publicaciones/`, la URL por red de antes: solo redirige al formulario, `/publicaciones/linkedin/nueva/`."""
    return pub.redirigir_desde_red(request, RED, pub.url_formulario_red(RED))


@con_idioma
@login_required
@never_cache
def nuevaPublicacionView(request):
    """`/publicaciones/linkedin/nueva/`: el formulario de la red, con el permiso de su llave `/publicaciones/linkedin/`."""
    return bandeja.con_guardia(request, pub.url_publicaciones_red(RED), _formulario)


def _formulario(request):
    usuario = request.user
    lista = list(co.cuentas_del_equipo(usuario, RED))
    valor = (request.POST.get('cuenta') if request.method == 'POST' else request.GET.get('cuenta')) or ''
    cuenta = co.cuenta_del_equipo(usuario, RED, valor) if valor else (lista[0] if len(lista) == 1 else None)
    errores, enviados = {}, {}
    if request.method == 'POST':
        enviados = {'texto': request.POST.get('texto', ''), 'tipo': request.POST.get('tipo', 'texto'),
                    'enlace': request.POST.get('enlace', '')}
        archivo = request.FILES.get('archivo')
        enlace = co.enlace_elegido(usuario, request.POST.get('enlace'))
        texto, tipo, errores = _validar(request.POST, archivo, enlace)
        if request.POST.get('enlace') and enlace is None:
            errores['enlace'] = gettext('Ese enlace de captación no está entre los tuyos.')
        if cuenta is None:
            errores['cuenta'] = gettext('Elige la página donde se publica.')
        if not errores:
            respuesta = _publicar(request, cuenta, texto, archivo if tipo != 'texto' else None, tipo, enlace)
            if respuesta is not None:
                return respuesta
            errores['general'] = gettext('No se publicó.')
    data = {'titulo': gettext('Publicar en LinkedIn'), 'descripcion': gettext('Publica como tu página de empresa'),
            'ruta': request.path}
    addData(request, data)
    data.update({
        'cuentas': [{'id': s.pk, 'nombre': s.nombre, 'activa': cuenta is not None and s.pk == cuenta.pk}
                    for s in lista],
        'cuenta': cuenta, 'errores': errores, 'enviados': enviados, 'largo_texto': li.LARGO_TEXTO,
        'conexion': co.estado_conexion(RED, usuario, bandeja.rutas_del_usuario(usuario)),
        'formatos_imagen': ','.join(f'.{e}' for e in li.TIPOS_IMAGEN),
        'formatos_video': ','.join(f'.{e}' for e in li.TIPOS_VIDEO), 'enlaces': co.enlaces_de_captacion(usuario),
    })
    return render(request, 'linkedin/publicar.html', data)


def _publicar(request, cuenta, texto, archivo, tipo, enlace=None):
    config = getattr(cuenta, 'config_oauth', None)
    if config is None:
        messages.error(request, gettext(co.RECONECTAR))
        return None
    try:
        co.token_vigente(config)
        li.ServicioLinkedIn(config).publicar(texto, archivo, tipo, enlace)
    except co.ErrorRed as error:
        if error.reconectar:
            co.marcar_error(config, error.mensaje, reconectar=True)
        messages.error(request, gettext(error.mensaje))
        return None
    log(f'Publicación en LinkedIn ({tipo})', request, 'add', obj=cuenta.pk)
    from whatsapp.publicaciones_unificadas import clave_cache
    estado_compartido.delete(clave_cache(RED, cuenta))
    messages.success(request, gettext('Publicaste en %(nombre)s.') % {'nombre': cuenta.nombre} + (
        ' ' + gettext('LinkedIn todavía procesa el video: puede tardar unos minutos en verse.') if tipo == 'video'
        else ''))
    return HttpResponseRedirect(f'/publicaciones/linkedin/?cuenta={cuenta.pk}')
