"""Pantallas comunes de las cuentas de YouTube y LinkedIn conectadas por OAuth.

Las vistas de `youtube/` y `linkedin/` son envoltorios de estas, como las de comentarios de Instagram:
- `cuentas`: `/<red>/sesiones/` (con `secure_module` en el envoltorio). Lista las cuentas del equipo, el
  botón "Conectar" (o "Falta configurar" / "Sin acceso") y las acciones `probar` y `desconectar`.
- `oauth_inicio` y `oauth_callback`: `/<red>/oauth/inicio/` y `/<red>/oauth/callback/`, detrás de
  `bandeja.con_guardia` con el permiso de `/<red>/sesiones/` (la regla de `secure_module`, sin módulo propio).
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
from django.views.decorators.debug import sensitive_variables

from core.funciones import addData
from seguridad.conexiones import aviso_red_no_habilitada

from . import bandeja, estado_compartido
from . import cuentas_oauth as co

logger = logging.getLogger(__name__)

CANCELADO = ('access_denied', 'user_cancelled_login', 'user_cancelled_authorize')
LARGO_RESPUESTA = 1250
DIAS_AVISO_VENCIMIENTO = 7
TTL_PUBLICACIONES_SEG = 300
ESTADOS = {
    'conectado': ('Conectada', 'fa fa-circle-check text-success'),
    'desconectado': ('Hay que reconectarla', 'fa fa-circle-xmark text-danger'),
    'error': ('Con error', 'fa fa-circle-xmark text-danger'),
    'pendiente': ('Sin terminar de conectar', 'fa fa-circle-exclamation text-warning'),
}
TEXTOS = {
    'youtube': {
        'cuentas': 'Canales de YouTube',
        'descripcion': 'Conecta tus canales para ver tus videos y Shorts, subir videos y responder comentarios',
        'cuenta': 'canal', 'cuentas_plural': 'canales', 'publicar': 'Subir video',
        'vacio': 'Todavía no conectas ningún canal de YouTube.',
        'como': 'Al pulsar "Conectar" entras con tu cuenta de Google y eliges el canal. MensajerIA solo pide permiso '
                'para administrar tus videos y comentarios de YouTube.',
    },
    'linkedin': {
        'cuentas': 'Páginas de LinkedIn',
        'descripcion': 'Conecta las páginas de empresa que administras para publicar y responder comentarios',
        'cuenta': 'página', 'cuentas_plural': 'páginas', 'publicar': 'Nueva publicación',
        'vacio': 'Todavía no conectas ninguna página de LinkedIn.',
        'como': 'Al pulsar "Conectar" entras con tu usuario de LinkedIn y eliges una página de empresa que '
                'administras. LinkedIn no permite leer ni enviar mensajes privados de una página: aquí se publica '
                'y se responden comentarios.',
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


def ruta_cuentas(red):
    """Pantalla de cuentas de la red. En TikTok la lista antigua de `/tiktok/sesiones/` no muestra las cuentas OAuth."""
    return '/tiktok/conectar/' if red == 'tiktok' else f'/{red}/sesiones/'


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
    return {
        'id': sesion.pk, 'nombre': sesion.nombre or co.NOMBRE_RED[red], 'usuario': getattr(config, 'cuenta_usuario', ''),
        'imagen': ((getattr(config, 'datos', None) or {}).get('imagen') or '') if config else '',
        'estado': estado, 'estado_texto': texto, 'estado_clase': clase,
        'error': getattr(config, 'ultimo_error', '') if config else '',
        'revisada': getattr(config, 'ultima_sincronizacion', None),
        'responsable': sesion.usuario_id == usuario.pk, 'administra': administra,
        'vence': vence, 'vence_pronto': vence_pronto,
        'url_publicaciones': f'/publicaciones/{red}/?{consulta}' if bandeja.puede_abrir(rutas, f'/{red}/publicaciones/') else '',
        'url_publicar': f'/{red}/publicaciones/?{consulta}' if bandeja.puede_abrir(rutas, f'/{red}/publicaciones/') else '',
        'url_comentarios': f'/comentarios/{red}/?{consulta}' if bandeja.puede_abrir(rutas, f'/{red}/comentarios/') else '',
    }


def cuentas(request, red):
    if request.method == 'POST':
        return _accion(request, red)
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
        messages.error(request, 'No encontramos esa cuenta en tu equipo.')
        return _volver(red)
    if accion == 'desconectar':
        if not co.puede_administrar(request.user, sesion):
            messages.error(request, 'Solo el responsable de la cuenta o un supervisor puede desconectarla.')
            return _volver(red)
        revocada = co.desconectar(request, sesion)
        messages.success(request, f'Desconectaste {sesion.nombre}. MensajerIA borró su acceso a la cuenta.')
        if not revocada:
            messages.info(request, f'Para quitar el permiso también en {co.NOMBRE_RED[red]}: ' + (
                'LinkedIn > Configuración > Privacidad de datos > Servicios permitidos.' if red == 'linkedin'
                else 'Cuenta de Google > Seguridad > Apps de terceros con acceso.'))
        return _volver(red)
    if accion == 'probar':
        config = getattr(sesion, 'config_oauth', None)
        if config is None:
            messages.error(request, co.RECONECTAR)
            return _volver(red)
        try:
            co.token_vigente(config)
            datos = co.modulo(red, 'servicio').Servicio(config).comprobar()
        except co.ErrorRed as error:
            if error.reconectar:
                co.marcar_error(config, error.mensaje, reconectar=True)
            else:
                co.marcar_error(config, error.mensaje)
            messages.error(request, error.mensaje)
            return _volver(red)
        except Exception as ex:
            logger.warning('Comprobación de %s falló: %s', red, type(ex).__name__)
            messages.error(request, 'No se pudo comprobar la cuenta. Vuelve a intentarlo en unos minutos.')
            return _volver(red)
        config.ultimo_error = ''
        config.ultima_sincronizacion = timezone.now()
        if datos.get('nombre'):
            config.cuenta_nombre = datos['nombre'][:200]
        config.save()
        if sesion.estado != 'conectado':
            sesion.estado = 'conectado'
            sesion.save()
        messages.success(request, f'{sesion.nombre}: la conexión funciona.')
        return _volver(red)
    messages.error(request, 'Acción no reconocida.')
    return _volver(red)


@sensitive_variables('credenciales')
def oauth_inicio(request, red):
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
def oauth_callback(request, red):
    if request.method != 'GET':
        return _volver(red)
    error = str(request.GET.get('error') or '')
    if error:
        request.session.pop(f'oauth_red_{red}', None)
        if error in CANCELADO:
            messages.warning(request, f'Cancelaste la conexión con {co.NOMBRE_RED[red]}. No se guardó nada.')
        else:
            messages.error(request, f'{co.NOMBRE_RED[red]} no autorizó la conexión. Vuelve a intentarlo.')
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
        return co.modulo(red, 'servicio').conectar(request, tokens)
    except co.ErrorRed as fallo:
        logger.info('OAuth de %s rechazado (%s)', red, fallo.motivo or 'error')
        messages.error(request, fallo.mensaje)
        return _volver(red)


def guardar_y_volver(request, red, cuenta, tokens):
    """Guarda la cuenta elegida y vuelve a la pantalla de cuentas con el aviso. Lo usan los `conectar`."""
    try:
        sesion = co.guardar_cuenta(request, red, cuenta, tokens)
    except co.ErrorRed as fallo:
        messages.error(request, fallo.mensaje)
        return _volver(red)
    messages.success(request, f'Conectaste {sesion.nombre}.')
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
    data = {'titulo': 'Comentarios', 'descripcion': f'Comentarios de tus {textos["cuentas_plural"]} de {co.NOMBRE_RED[red]}',
            'ruta': request.path}
    addData(request, data)
    contexto = {
        'red': red, 'nombre_red': co.NOMBRE_RED[red], 'icono_red': co.ICONO_RED[red], 'textos': textos,
        'cuentas': [{'id': s.pk, 'nombre': s.nombre, 'activa': cuenta is not None and s.pk == cuenta.pk}
                    for s in lista_cuentas],
        'cuenta': cuenta, 'publicacion': publicacion, 'hilos': [], 'publicaciones': [], 'siguiente': '',
        'error': '', 'cuenta_no_disponible': bool(valor) and cuenta is None, 'bandeja': barra,
        'conexion': co.estado_conexion(red, usuario, bandeja.rutas_del_usuario(usuario)),
        'accion': request.path, 'largo_respuesta': LARGO_RESPUESTA,
    }
    config = getattr(cuenta, 'config_oauth', None) if cuenta else None
    if config is not None:
        try:
            co.token_vigente(config)
            servicio = co.modulo(red, 'servicio').Servicio(config)
            if red == 'linkedin' and not publicacion:
                contexto['publicaciones'] = _publicaciones_en_cache(red, config)
            else:
                resultado = servicio.comentarios(publicacion or None, request.GET.get('pagina') or None)
                contexto['hilos'], contexto['siguiente'] = resultado['hilos'], resultado['siguiente']
        except co.ErrorRed as error:
            contexto['error'] = error.mensaje
        except Exception as ex:
            from youtube.cuota import CuotaAgotada
            if not isinstance(ex, CuotaAgotada):
                logger.warning('Comentarios de %s fallaron: %s', red, type(ex).__name__)
                contexto['error'] = 'No se pudieron traer los comentarios. Vuelve a intentarlo en unos minutos.'
            else:
                contexto['error'] = ex.mensaje
    data.update(contexto)
    return render(request, 'whatsapp/cuentas_oauth/comentarios.html', data)


def _responder(request, red, cuenta, publicacion, barra):
    destino = request.path + '?' + urlencode({k: v for k, v in (('cuenta', getattr(cuenta, 'pk', '')),
                                                                ('publicacion', publicacion)) if v})
    texto = str(request.POST.get('texto') or '').strip()
    comentario = str(request.POST.get('comentario') or '').strip()
    if request.POST.get('action') != 'responder' or cuenta is None:
        messages.error(request, 'No encontramos esa cuenta en tu equipo.')
        return HttpResponseRedirect(destino)
    if not texto or len(texto) > LARGO_RESPUESTA:
        messages.error(request, f'Escribe una respuesta de 1 a {LARGO_RESPUESTA} caracteres.')
        return HttpResponseRedirect(destino)
    config = getattr(cuenta, 'config_oauth', None)
    if config is None:
        messages.error(request, co.RECONECTAR)
        return HttpResponseRedirect(destino)
    try:
        co.token_vigente(config)
        co.modulo(red, 'servicio').Servicio(config).responder(comentario, texto, publicacion)
    except co.ErrorRed as error:
        if error.reconectar:
            co.marcar_error(config, error.mensaje, reconectar=True)
        messages.error(request, error.mensaje)
        return HttpResponseRedirect(destino)
    except Exception as ex:
        from youtube.cuota import CuotaAgotada
        if isinstance(ex, CuotaAgotada):
            messages.error(request, ex.mensaje)
        else:
            logger.warning('Respuesta en %s falló: %s', red, type(ex).__name__)
            messages.error(request, 'No se pudo publicar la respuesta. Vuelve a intentarlo en unos minutos.')
        return HttpResponseRedirect(destino)
    from core.funciones import log
    log(f'Respuesta pública a un comentario de {co.NOMBRE_RED[red]}', request, 'add', obj=cuenta.pk)
    messages.success(request, f'Respondiste como {cuenta.nombre}. La respuesta ya es pública.')
    return HttpResponseRedirect(destino)
