"""Pantallas comunes de las cuentas de YouTube, LinkedIn y TikTok conectadas por OAuth.

Las vistas de `youtube/` y `linkedin/` son envoltorios de estas, como las de comentarios de Instagram:
- `cuentas`: `/whatsapp/sesiones/<red>/` (con `secure_module` en el envoltorio). Lista las cuentas del equipo, el
  botón "Conectar" (o "Falta configurar" / "Sin acceso") y las acciones `probar` y `desconectar`.
- `oauth_inicio` y `oauth_callback`: `/<red>/oauth/inicio/` y `/<red>/oauth/callback/`, detrás de
  `bandeja.con_guardia` con el permiso de `/whatsapp/sesiones/<red>/` (la regla de `secure_module`, sin módulo propio). Con
  `?ventana=<id>` en el inicio, la vuelta cierra la ventana emergente (`whatsapp/ventana_conectar.py`).
- `comentarios`: `/<red>/comentarios/` y `/comentarios/<red>/` (bandeja única). Comentarios en vivo desde la
  API de la red (no se guardan) y respuesta pública, con la cuenta autora a la vista.

Alcance: cuentas del equipo del usuario (`cuentas_oauth.cuentas_del_equipo`); una cuenta ajena o inexistente
responde igual. Lógica y seguridad de OAuth: `whatsapp/cuentas_oauth.py`. Ver .ai/docs/linkedin_youtube.md.
"""
import logging
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy
from django.views.decorators.debug import sensitive_variables

from core.funciones import addData
from seguridad.conexiones import aviso_red_no_habilitada

from . import bandeja, estado_compartido, ventana_conectar
from . import cuentas_oauth as co

logger = logging.getLogger(__name__)

CANCELADO = ('access_denied', 'user_cancelled_login', 'user_cancelled_authorize')
ERROR_SIN_APROBAR = 'unauthorized_scope_error'
LARGO_RESPUESTA = 1250
DIAS_AVISO_VENCIMIENTO = 7
QUITAR_PERMISO = {
    'linkedin': gettext_lazy('LinkedIn > Configuración > Privacidad de datos > Servicios permitidos.'),
    'youtube': gettext_lazy('Cuenta de Google > Seguridad > Apps de terceros con acceso.'),
    'tiktok': gettext_lazy('TikTok > Perfil > Configuración y privacidad > Seguridad > Apps y servicios.'),
}
MODERACIONES = (('', gettext_lazy('Publicados')), ('heldForReview', gettext_lazy('Retenidos para revisión')))
TTL_PUBLICACIONES_SEG = 300
ESTADOS = {
    'conectado': ('Conectada', 'fa fa-circle-check text-success'),
    'desconectado': ('Hay que reconectarla', 'fa fa-circle-xmark text-danger'),
    'error': ('Con error', 'fa fa-circle-xmark text-danger'),
    'pendiente': ('Sin terminar de conectar', 'fa fa-circle-exclamation text-warning'),
}
TEXTOS = {
    'youtube': {
        'cuentas': gettext_lazy('Canales de YouTube'),
        'descripcion': gettext_lazy('Conecta tus canales para ver tus videos y Shorts, subir videos y responder '
                                    'comentarios'),
        'cuenta': gettext_lazy('canal'), 'cuentas_plural': 'canales', 'publicar': gettext_lazy('Subir video'),
        'vacio': gettext_lazy('Todavía no conectas ningún canal de YouTube.'),
        'como': gettext_lazy('Al pulsar "Conectar" entras con tu cuenta de Google y eliges el canal. MensajerIA solo '
                             'pide permiso para administrar tus videos y comentarios de YouTube.'),
    },
    'linkedin': {
        'cuentas': gettext_lazy('Páginas de LinkedIn'),
        'descripcion': gettext_lazy('Conecta las páginas de empresa que administras para publicar y responder '
                                    'comentarios'),
        'cuenta': gettext_lazy('página'), 'cuentas_plural': 'páginas', 'publicar': gettext_lazy('Nueva publicación'),
        'vacio': gettext_lazy('Todavía no conectas ninguna página de LinkedIn.'),
        'como': gettext_lazy('Al pulsar "Conectar" entras con tu usuario de LinkedIn y eliges una página de empresa '
                             'que administras. LinkedIn no permite leer ni enviar mensajes privados de una página: '
                             'aquí se publica y se responden comentarios.'),
    },
    'tiktok': {
        'cuentas': 'Cuentas de TikTok',
        'descripcion': 'Conecta tu cuenta de TikTok para ver tus videos y publicar videos desde MensajerIA',
        'cuenta': 'cuenta', 'cuentas_plural': 'cuentas', 'publicar': 'Publicar video',
        'vacio': 'Todavía no conectas ninguna cuenta de TikTok.',
        'como': 'Al pulsar "Conectar" entras con tu cuenta de TikTok y autorizas a MensajerIA a ver tu perfil y tus '
                'videos y a publicar videos. Los mensajes directos usan otra conexión (Business Messaging, en beta).',
    },
}


URL_TABLERO = '/whatsapp/sesiones/'


def al_tablero(request, red):
    """Redirección de `/whatsapp/sesiones/<red>/` (y `/tiktok/conectar/`) al tablero único filtrado por la red, o None.

    Pedido del dueño (2026-12-06: "esas URLs que te dije que ya no"): las cuentas de cada red se ven y se administran
    en "Redes conectadas" (`/whatsapp/sesiones/?red=<red>`), con las mismas acciones en el menú de cada tarjeta, que
    siguen enviando su POST a la pantalla de la red. Solo redirige la navegación (GET sin `action` ni AJAX) y solo si
    el usuario puede abrir el tablero (la regla de `secure_module`): quien no lo tiene sigue en la pantalla de la red,
    así nadie pierde ni gana acceso. El administrador de la plataforma abre la pantalla de la red con `?avanzado=1`
    (conexión con token y "Modificar" de Instagram y Facebook). Es 302 y no 301: depende de quién la pide.
    """
    from seguridad.perfiles import es_administrador_plataforma
    if request.method != 'GET' or 'action' in request.GET or request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return None
    if request.GET.get('avanzado') and es_administrador_plataforma(request.user):
        return None
    if not bandeja.puede_abrir(bandeja.rutas_del_usuario(request.user), URL_TABLERO):
        return None
    consulta = {'red': red}
    if request.GET.get('criterio'):
        consulta['criterio'] = request.GET['criterio']
    return HttpResponseRedirect(f'{URL_TABLERO}?{urlencode(consulta)}')


def ruta_cuentas(red):
    """Pantalla de cuentas de la red. En TikTok la lista antigua de `/whatsapp/sesiones/tiktok/` no muestra las cuentas OAuth."""
    return '/tiktok/conectar/' if red == 'tiktok' else f'/whatsapp/sesiones/{red}/'


def _volver(red, **consulta):
    consulta = {clave: valor for clave, valor in consulta.items() if valor not in (None, '')}
    return HttpResponseRedirect(ruta_cuentas(red) + (f'?{urlencode(consulta)}' if consulta else ''))


def _fila(sesion, usuario, rutas, red):
    config = getattr(sesion, 'config_oauth', None)
    estado = sesion.estado if sesion.estado in ESTADOS else 'pendiente'
    if not sesion.activo:
        texto, clase = 'En pausa', 'fa fa-circle-pause text-secondary'
    else:
        texto, clase = ESTADOS[estado]
    administra = co.puede_administrar(usuario, sesion)
    consulta = urlencode({'cuenta': sesion.pk})
    vence = config.token_expira_en if config is not None and config.access_token and not config.refresh_token else None
    vence_pronto = vence is not None and vence - timezone.now() <= timedelta(days=DIAS_AVISO_VENCIMIENTO)
    datos = (getattr(config, 'datos', None) or {}) if config else {}
    from . import publicaciones_unificadas as pub
    publica = bandeja.puede_abrir(rutas, pub.url_publicaciones_red(red))
    fila = {
        'id': sesion.pk, 'nombre': sesion.nombre or co.NOMBRE_RED[red], 'usuario': getattr(config, 'cuenta_usuario', ''),
        'imagen': datos.get('imagen') or datos.get('avatar') or '',
        'estado': estado, 'estado_texto': texto, 'estado_clase': clase,
        'error': getattr(config, 'ultimo_error', '') if config else '',
        'revisada': getattr(config, 'ultima_sincronizacion', None),
        'responsable': sesion.usuario_id == usuario.pk, 'administra': administra,
        'vence': vence, 'vence_pronto': vence_pronto,
        'url_publicaciones': f'{pub.url_publicaciones_red(red)}?{consulta}' if publica else '',
        'url_publicar': f'{pub.url_formulario_red(red)}?{consulta}' if publica else '',
        'url_comentarios': f'{bandeja.url_comentarios(red)}?{consulta}' if bandeja.puede_abrir(rutas, bandeja.url_comentarios_red(red)) else '',
    }
    if red == 'tiktok':
        from .view_planificador import URL as URL_PLANIFICADOR
        fila['url_publicar'] = (f'{URL_PLANIFICADOR}?nueva=1&tipo=video' if bandeja.puede_abrir(rutas, URL_PLANIFICADOR)
                                else '')
        fila['url_comentarios'] = ''
    return fila


def cuentas(request, red):
    if request.method == 'POST':
        return _accion(request, red)
    tablero = al_tablero(request, red)
    if tablero is not None:
        return tablero
    usuario = request.user
    rutas = bandeja.rutas_del_usuario(usuario)
    filas = [_fila(sesion, usuario, rutas, red) for sesion in co.cuentas_del_equipo(usuario, red)]
    textos = TEXTOS[red]
    data = {'titulo': textos['cuentas'], 'descripcion': textos['descripcion'], 'ruta': request.path}
    addData(request, data)
    cuota = None
    if red == 'youtube':
        from youtube.cuota import uso
        cuota = uso()
    data.update({
        'red': red, 'nombre_red': co.NOMBRE_RED[red], 'icono_red': co.ICONO_RED[red], 'textos': textos,
        'cuentas': filas, 'conexion': co.estado_conexion(red, usuario, rutas), 'cuota': cuota,
    })
    return render(request, 'whatsapp/cuentas_oauth/cuentas.html', data)


def _accion(request, red):
    accion = request.POST.get('action')
    sesion = co.cuenta_del_equipo(request.user, red, request.POST.get('cuenta'))
    if sesion is None:
        messages.error(request, gettext('No encontramos esa cuenta en tu equipo.'))
        return _volver(red)
    if accion == 'desconectar':
        if not co.puede_administrar(request.user, sesion):
            messages.error(request, gettext('Solo el responsable de la cuenta o un supervisor puede desconectarla.'))
            return _volver(red)
        nombre = sesion.nombre
        revocada = co.desconectar(request, sesion)
        if red == 'youtube':
            messages.success(request, gettext('Desconectaste %(nombre)s. MensajerIA borró su acceso a la cuenta y los '
                                              'datos de YouTube que tenía guardados.') % {'nombre': nombre})
        else:
            messages.success(request, gettext('Desconectaste %(nombre)s. MensajerIA borró su acceso a la cuenta.')
                             % {'nombre': nombre})
        if not revocada:
            messages.info(request, gettext('Para quitar el permiso también en %(red)s: %(donde)s')
                          % {'red': co.NOMBRE_RED[red], 'donde': QUITAR_PERMISO[red]})
        return _volver(red)
    if accion == 'probar':
        config = getattr(sesion, 'config_oauth', None)
        if config is None:
            messages.error(request, gettext(co.RECONECTAR))
            return _volver(red)
        try:
            co.token_vigente(config)
            datos = co.modulo(red, 'servicio').Servicio(config).comprobar()
        except co.ErrorRed as error:
            if error.reconectar:
                co.marcar_error(config, error.mensaje, reconectar=True)
            else:
                co.marcar_error(config, error.mensaje)
            messages.error(request, gettext(error.mensaje))
            return _volver(red)
        except Exception as ex:
            logger.warning('Comprobación de %s falló: %s', red, type(ex).__name__)
            messages.error(request, gettext('No se pudo comprobar la cuenta. Vuelve a intentarlo en unos minutos.'))
            return _volver(red)
        config.ultimo_error = ''
        config.ultima_sincronizacion = timezone.now()
        if datos.get('nombre'):
            config.cuenta_nombre = datos['nombre'][:200]
        if str(datos.get('imagen') or '').startswith('https://'):
            config.datos = {**(config.datos or {}), 'imagen': str(datos['imagen'])[:1000]}
        config.save()
        if sesion.estado != 'conectado':
            sesion.estado = 'conectado'
            sesion.save()
        messages.success(request, gettext('%(nombre)s: la conexión funciona.') % {'nombre': sesion.nombre})
        return _volver(red)
    messages.error(request, gettext('Acción no reconocida.'))
    return _volver(red)


def oauth_inicio(request, red):
    """Con `?ventana=<id>` la conexión va en una ventana emergente (`whatsapp/ventana_conectar.py`)."""
    if request.method == 'GET':
        ventana_conectar.marcar(request)
    return ventana_conectar.entregar(request, _oauth_inicio(request, red))


def oauth_callback(request, red):
    return ventana_conectar.entregar(request, _oauth_callback(request, red))


@sensitive_variables('credenciales')
def _oauth_inicio(request, red):
    if request.method != 'GET':
        return _volver(red)
    try:
        credenciales = co.credenciales(red)
        retorno = co.url_retorno(red)
    except co.ErrorRed as error:
        messages.error(request, error.mensaje)
        return _volver(red)
    aviso = aviso_red_no_habilitada(request.user, red)
    if aviso:
        messages.error(request, aviso)
        return _volver(red)
    oauth = co.modulo(red, 'oauth')
    state, reto = co.iniciar(request, red, oauth.usar_pkce())
    return HttpResponseRedirect(oauth.url_autorizacion(credenciales, retorno, state, reto))


@sensitive_variables('credenciales', 'tokens', 'code', 'verificador')
def _oauth_callback(request, red):
    if request.method != 'GET':
        return _volver(red)
    error = str(request.GET.get('error') or '')
    if error:
        request.session.pop(f'oauth_red_{red}', None)
        if red == 'linkedin' and error == ERROR_SIN_APROBAR:
            from linkedin.oauth import NO_APROBADO, permisos_pedidos
            from seguridad.fallos_permisos import registrar_no_aprobado
            registrar_no_aprobado('linkedin', permisos_pedidos(), request.user.pk)
            messages.error(request, gettext(NO_APROBADO))
        elif error in CANCELADO:
            messages.warning(request, gettext('Cancelaste la conexión con %(red)s. No se guardó nada.')
                             % {'red': co.NOMBRE_RED[red]})
        else:
            messages.error(request, gettext('%(red)s no autorizó la conexión. Vuelve a intentarlo.')
                           % {'red': co.NOMBRE_RED[red]})
        return _volver(red)
    code = str(request.GET.get('code') or '')
    try:
        verificador = co.validar_vuelta(request, red, str(request.GET.get('state') or ''))
        if not code or len(code) > 2048:
            raise co.ErrorRed(co.VUELTA_INVALIDA, motivo='code')
        if not co.marcar_code(red, code):
            raise co.ErrorRed(co.CODE_USADO, motivo='code_usado')
        credenciales = co.credenciales(red)
        tokens = co.modulo(red, 'oauth').canjear(credenciales, code, verificador, co.url_retorno(red))
        if red == 'tiktok':
            tokens = {**tokens, **co.marcas_de_app(credenciales)}
        return co.modulo(red, 'servicio').conectar(request, tokens)
    except co.ErrorRed as fallo:
        logger.info('OAuth de %s rechazado (%s)', red, fallo.motivo or 'error')
        messages.error(request, gettext(fallo.mensaje))
        return _volver(red)


def guardar_y_volver(request, red, cuenta, tokens):
    """Guarda la cuenta elegida y vuelve a la pantalla de cuentas con el aviso. Lo usan los `conectar`."""
    try:
        sesion = co.guardar_cuenta(request, red, cuenta, tokens)
    except co.ErrorRed as fallo:
        messages.error(request, gettext(fallo.mensaje))
        return _volver(red)
    messages.success(request, gettext('Conectaste %(nombre)s.') % {'nombre': sesion.nombre})
    return _volver(red)


def _publicaciones_en_cache(red, config):
    """Publicaciones recientes de la cuenta (para elegir una en Comentarios), 5 minutos en Redis."""
    clave = f'cuentas_oauth:publicaciones:{red}:{config.sesion_id}'
    guardado = estado_compartido.get(clave)
    if isinstance(guardado, list):
        return guardado
    respuesta = co.modulo(red, 'servicio').Servicio(config).listar_publicaciones(limite=10)
    if not respuesta.get('success'):
        raise co.ErrorRed(respuesta.get('error') or 'La red no entregó las publicaciones.')
    lista = [{'id': p['id'], 'texto': (p.get('caption') or '')[:120], 'comentarios': p.get('comments_count')}
             for p in respuesta.get('publicaciones') or []]
    estado_compartido.set(clave, lista, TTL_PUBLICACIONES_SEG)
    return lista


def comentarios(request, red, barra=None):
    usuario = request.user
    lista_cuentas = list(co.cuentas_del_equipo(usuario, red))
    valor = (request.GET.get('cuenta') or request.POST.get('cuenta') or '').strip()
    cuenta = co.cuenta_del_equipo(usuario, red, valor) if valor else (lista_cuentas[0] if lista_cuentas else None)
    publicacion = (request.GET.get('publicacion') or request.POST.get('publicacion') or '').strip()[:200]
    if request.method == 'POST':
        return _responder(request, red, cuenta, publicacion, barra)
    textos = TEXTOS[red]
    data = {'titulo': gettext('Comentarios'), 'descripcion': gettext('Comentarios de tus %(cuentas)s de %(red)s') % {
        'cuentas': gettext(textos['cuentas_plural']), 'red': co.NOMBRE_RED[red]}, 'ruta': request.path}
    moderacion = str(request.GET.get('estado') or '') if red == 'youtube' else ''
    moderacion = moderacion if moderacion in dict(MODERACIONES) else ''
    addData(request, data)
    contexto = {
        'red': red, 'nombre_red': co.NOMBRE_RED[red], 'icono_red': co.ICONO_RED[red], 'textos': textos,
        'cuentas': [{'id': s.pk, 'nombre': s.nombre, 'activa': cuenta is not None and s.pk == cuenta.pk}
                    for s in lista_cuentas],
        'cuenta': cuenta, 'publicacion': publicacion, 'hilos': [], 'publicaciones': [], 'siguiente': '',
        'error': '', 'cuenta_no_disponible': bool(valor) and cuenta is None, 'bandeja': barra,
        'conexion': co.estado_conexion(red, usuario, bandeja.rutas_del_usuario(usuario)),
        'accion': request.path, 'largo_respuesta': LARGO_RESPUESTA,
        'moderacion': moderacion, 'moderaciones': MODERACIONES if red == 'youtube' else (),
        'reconectar_comentarios': False,
    }
    config = getattr(cuenta, 'config_oauth', None) if cuenta else None
    if config is not None:
        contexto['reconectar_comentarios'] = bool(config.faltan_permisos_comentarios)
        try:
            co.token_vigente(config)
            servicio = co.modulo(red, 'servicio').Servicio(config)
            if red == 'linkedin' and not publicacion:
                contexto['publicaciones'] = _publicaciones_en_cache(red, config)
            elif not contexto['reconectar_comentarios']:
                opciones = {'moderacion': moderacion} if red == 'youtube' else {}
                resultado = servicio.comentarios(publicacion or None, request.GET.get('pagina') or None, **opciones)
                contexto['hilos'], contexto['siguiente'] = resultado['hilos'], resultado['siguiente']
        except co.ErrorRed as error:
            contexto['error'] = gettext(error.mensaje)
        except Exception as ex:
            from youtube.cuota import CuotaAgotada
            if not isinstance(ex, CuotaAgotada):
                logger.warning('Comentarios de %s fallaron: %s', red, type(ex).__name__)
                contexto['error'] = gettext('No se pudieron traer los comentarios. Vuelve a intentarlo en unos '
                                            'minutos.')
            else:
                contexto['error'] = gettext(ex.mensaje)
    data.update(contexto)
    return render(request, 'whatsapp/cuentas_oauth/comentarios.html', data)


def _responder(request, red, cuenta, publicacion, barra):
    destino = request.path + '?' + urlencode({k: v for k, v in (('cuenta', getattr(cuenta, 'pk', '')),
                                                                ('publicacion', publicacion)) if v})
    texto = str(request.POST.get('texto') or '').strip()
    comentario = str(request.POST.get('comentario') or '').strip()
    if request.POST.get('action') != 'responder' or cuenta is None:
        messages.error(request, gettext('No encontramos esa cuenta en tu equipo.'))
        return HttpResponseRedirect(destino)
    if not texto or len(texto) > LARGO_RESPUESTA:
        messages.error(request, gettext('Escribe una respuesta de 1 a %(largo)s caracteres.') % {
            'largo': LARGO_RESPUESTA})
        return HttpResponseRedirect(destino)
    config = getattr(cuenta, 'config_oauth', None)
    if config is None:
        messages.error(request, gettext(co.RECONECTAR))
        return HttpResponseRedirect(destino)
    try:
        co.token_vigente(config)
        co.modulo(red, 'servicio').Servicio(config).responder(comentario, texto, publicacion)
    except co.ErrorRed as error:
        if error.reconectar:
            co.marcar_error(config, error.mensaje, reconectar=True)
        messages.error(request, gettext(error.mensaje))
        return HttpResponseRedirect(destino)
    except Exception as ex:
        from youtube.cuota import CuotaAgotada
        if isinstance(ex, CuotaAgotada):
            messages.error(request, gettext(ex.mensaje))
        else:
            logger.warning('Respuesta en %s falló: %s', red, type(ex).__name__)
            messages.error(request, gettext('No se pudo publicar la respuesta. Vuelve a intentarlo en unos minutos.'))
        return HttpResponseRedirect(destino)
    from core.funciones import log
    log(f'Respuesta pública a un comentario de {co.NOMBRE_RED[red]}', request, 'add', obj=cuenta.pk)
    messages.success(request, gettext('Respondiste como %(nombre)s. La respuesta ya es pública.')
                     % {'nombre': cuenta.nombre})
    return HttpResponseRedirect(destino)
