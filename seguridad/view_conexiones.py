"""Pantalla /seguridad/conexiones/: las apps de la plataforma, una pestaña por red.

Solo la abre y la opera un superusuario en perfil administrativo, en GET y en POST, también por
AJAX; la comprobación se hace aquí además de `secure_module`, para no depender de que la ruta esté
en la lista de pantallas administrativas. Todo POST exige el token CSRF. Las respuestas de error
son genéricas y ninguna respuesta, registro o entrada de auditoría lleva un secreto: la auditoría
dice qué campo cambió, no su valor. La lógica vive en `seguridad/conexiones.py`. Las credenciales de Meta
(`CredencialMetaApp`) se ven y se editan en la pestaña Meta › Credenciales con `CredencialMetaAppForm`; la ruta vieja
/seguridad/credencial-meta/ solo redirige aquí.
Documentación: .ai/docs/conexiones_plataforma.md.
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseRedirect, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from core.funciones import addData, log, secure_module
from seguridad import conexiones
from seguridad.perfiles import ADMINISTRATIVO, INICIO, perfil_activo

logger = logging.getLogger(__name__)

TITULO = 'Conexiones de la plataforma'
DESCRIPCION = 'Una app propia por red: comprueba si está lista y qué falta'
# Lo que se vuelve a pintar tras cada acción: (clave en la respuesta JSON, plantilla).
PARCIALES = (
    ('pestanas', 'seguridad/conexiones/_pestanas.html'),
    ('panel', 'seguridad/conexiones/_red.html'),
    ('general', 'seguridad/conexiones/_guia_general.html'),
)
MODAL_PERMISOS = 'seguridad/conexiones/_modal_permisos.html'
AUTO_ID_META = 'cx-meta-%s'
CONSULTAS_META = ('validar_meta', 'detectar_meta')
SECRETOS_META = {'app_secret': 'App Secret', 'system_user_token': 'System User Token',
                 'app_secrets_extra': 'App Secrets adicionales'}
SIN_CACHE = 'no-store, no-cache, must-revalidate, max-age=0, private'
SECRETO_DEL_SERVIDOR = 'Este secreto viene del archivo del servidor; cárgalo en Credenciales para verlo aquí.'
DETECTABLES_META = ('business_id', 'system_user_id', 'config_id')
PRUEBAS_POR_VENTANA = 5
MOSTRAR_POR_VENTANA = 10
SEGUNDOS_VISIBLE = 60
VENTANA_PRUEBAS_SEG = 600


def _error(mensaje, estado, **extra):
    return JsonResponse({'error': True, 'message': mensaje, **extra}, status=estado)


def _exigir_administrador(request):
    """None si quien pide es superusuario activo en perfil administrativo; si no, el rechazo."""
    usuario = request.user
    if (getattr(usuario, 'is_superuser', False) and getattr(usuario, 'is_active', False)
            and perfil_activo(request) == ADMINISTRATIVO):
        return None
    logger.warning('conexiones: acceso rechazado al usuario %s', getattr(usuario, 'pk', None))
    if request.method != 'GET' or getattr(request, 'is_ajax', False):
        return _error('No tienes acceso a esta acción.', 403)
    if getattr(usuario, 'is_superuser', False) and getattr(usuario, 'is_active', False):
        messages.error(request, 'Esa pantalla es del perfil administrativo. Cambia de perfil para abrirla.')
    else:
        messages.error(request, 'No tienes acceso.')
    return HttpResponseRedirect(INICIO)


def _hay_cupo(usuario, red, limite=None):
    """Límite de comprobaciones por usuario y red, compartido entre procesos (Redis). Si falla, niega."""
    try:
        from whatsapp import estado_compartido
        usadas = estado_compartido.incr(f'conexiones:prueba:{usuario.pk}:{red}', ttl=VENTANA_PRUEBAS_SEG)
    except Exception as ex:
        logger.error('conexiones: no se pudo contar la comprobación (%s)', type(ex).__name__)
        return False
    return usadas <= (limite or PRUEBAS_POR_VENTANA)


def _guardar_credenciales(request, red):
    cambiados = conexiones.guardar_credenciales(red, request.POST)
    if not cambiados:
        return 'No había cambios que guardar.', 'exito'
    log(f"Conexiones: actualizó las credenciales de {red} (campos: {', '.join(cambiados)})", request, 'change')
    return 'Credenciales guardadas.', 'exito'


def _credencial_meta():
    """(Configuracion, CredencialMetaApp guardada o nueva sin guardar); (None, None) sin Configuración del sitio."""
    from seguridad.models import Configuracion, CredencialMetaApp
    confi = Configuracion.get_instancia()
    if not confi or not confi.pk:
        return None, None
    return confi, CredencialMetaApp.objects.filter(configuracion=confi).first() or CredencialMetaApp(configuracion=confi)


def _form_meta():
    """Formulario de la pestaña Meta › Credenciales, sin secretos pintados; None si no se puede armar."""
    from seguridad.forms import CredencialMetaAppForm
    try:
        _confi, credencial = _credencial_meta()
        return CredencialMetaAppForm(instance=credencial, auto_id=AUTO_ID_META) if credencial else None
    except Exception as ex:
        logger.error('conexiones: no se pudo armar el formulario de Meta (%s)', type(ex).__name__)
        return None


def _unir_form_meta(redes, form):
    """Pone en cada fila de la tabla de Meta su campo del formulario (`control`) y, si tiene, su casilla "Quitar…",
    para editar en la misma tabla. Devuelve el formulario."""
    if form is None:
        return None
    for red in redes or ():
        if red.get('clave') != 'meta':
            continue
        for grupo in red.get('credenciales', {}).get('grupos', ()):
            for campo in grupo['campos']:
                if campo['nombre'] in form.fields:
                    campo['control'] = form[campo['nombre']]
                if f"quitar_{campo['nombre']}" in form.fields:
                    campo['quitar'] = form[f"quitar_{campo['nombre']}"]
    return form


def _guardar_meta(request, red):
    from seguridad.forms import CredencialMetaAppForm
    if red != 'meta':
        raise conexiones.ErrorDeValidacion({'red': 'Solo Meta se guarda con este formulario.'})
    _confi, credencial = _credencial_meta()
    if credencial is None:
        raise conexiones.ErrorDeValidacion({'app_id': 'Primero guarda la Configuración del sitio.'})
    form = CredencialMetaAppForm(request.POST, instance=credencial, request=request, auto_id=AUTO_ID_META)
    if not form.is_valid():
        raise conexiones.ErrorDeValidacion({campo: ' '.join(str(e) for e in errores)
                                            for campo, errores in form.errors.items()})
    cambiados = form.cambios()
    if not cambiados:
        return 'No había cambios que guardar.', 'exito'
    form.save()
    log(f"Conexiones: actualizó las credenciales de Meta (campos: {', '.join(cambiados)})", request, 'change',
        obj=credencial.pk)
    return 'Credenciales de Meta guardadas.', 'exito'


def _datos_meta_para_consultar(request, credencial):
    """Lo escrito en el formulario o, si está vacío, lo guardado. Los secretos no salen de la vista."""
    def dato(nombre):
        return (request.POST.get(nombre) or '').strip() or (getattr(credencial, nombre, '') or '').strip()
    return {nombre: dato(nombre) for nombre in ('app_id', 'app_secret', 'business_id', 'system_user_id',
                                                 'system_user_token', 'config_id')}


def _consultar_meta(request, accion):
    """Validar o detectar las credenciales de Meta sin guardarlas (`meta.validacion`, `meta.autodetect`)."""
    from meta.autodetect import auto_detectar_meta
    from meta.validacion import validar_credenciales
    _confi, credencial = _credencial_meta()
    datos = _datos_meta_para_consultar(request, credencial)
    if accion == 'validar_meta':
        checks = validar_credenciales(datos['app_id'], datos['app_secret'], datos['business_id'],
                                      datos['system_user_id'], datos['system_user_token'], datos['config_id'])
        correctos = sum(1 for check in checks if check['ok'])
        log(f'Conexiones: validó las credenciales de Meta ({correctos}/{len(checks)} correctas)', request, 'view')
        return JsonResponse({'error': False, 'red': 'meta', 'tono': 'exito' if correctos == len(checks) else 'aviso',
                             'message': f'{correctos} de {len(checks)} verificaciones correctas.',
                             'checks': [{'texto': str(c.get('label', '')), 'ok': bool(c.get('ok')),
                                         'detalle': str(c.get('detalle', '')), 'severidad': str(c.get('severidad', ''))}
                                        for c in checks]})
    resultado = auto_detectar_meta(datos['app_id'], datos['app_secret'], datos['system_user_token'])
    if resultado.get('error'):
        return _error(str(resultado.get('message') or 'Meta no respondió. Vuelve a intentarlo.'), 400)
    detectado = resultado.get('detectado') or {}
    log('Conexiones: detectó datos de Meta desde la consola', request, 'view')
    campos = {nombre: str(detectado.get(nombre) or '') for nombre in DETECTABLES_META if detectado.get(nombre)}
    return JsonResponse({'error': False, 'red': 'meta', 'tono': 'exito' if campos else 'aviso',
                         'message': 'Datos detectados: revísalos y pulsa Guardar.' if campos
                         else 'Meta aceptó las credenciales, pero no devolvió datos para completar.',
                         'campos': campos, 'pistas': [str(paso) for paso in detectado.get('pistas') or []],
                         'opciones_config': [{'id': str(o.get('id', '')), 'nombre': str(o.get('name', ''))}
                                             for o in detectado.get('config_options') or []]})


def _mostrar_secreto_meta(request):
    """Un secreto de Meta descifrado, solo para quien pidió verlo (el administrador, ya comprobado en la vista). Solo lo
    guardado en `CredencialMetaApp`: lo que viene del archivo del servidor nunca sale por aquí. Queda en la auditoría sin
    el valor y la respuesta no se guarda en ninguna caché. Nunca va en el HTML de la página."""
    campo = request.POST.get('campo', '')
    if campo not in SECRETOS_META:
        return _error('Ese dato no se puede mostrar.', 400)
    _confi, credencial = _credencial_meta()
    valor = (getattr(credencial, campo, '') or '') if credencial is not None and credencial.pk else ''
    if not valor.strip():
        _fila, _app_id, secreto_actual, origen = conexiones._meta_actual()
        if campo == 'app_secret' and origen == 'servidor' and secreto_actual:
            return _error(SECRETO_DEL_SERVIDOR, 400)
        return _error('No hay un valor guardado para mostrar.', 400)
    log(f'Conexiones: vio el secreto «{SECRETOS_META[campo]}» de Meta', request, 'view',
        obj=getattr(credencial, 'pk', None))
    respuesta = JsonResponse({'error': False, 'red': 'meta', 'campo': campo, 'valor': valor, 'segundos': SEGUNDOS_VISIBLE})
    respuesta['Cache-Control'] = SIN_CACHE
    respuesta['Pragma'] = 'no-cache'
    return respuesta


def _comprobar_tech_provider(request):
    """Fila "Conexión guiada activada (Tech Provider)": si la app ya puede encenderla (`permisos_meta.estado_tech_provider`).
    Solo textos fijos; no guarda nada."""
    from seguridad.permisos_meta import estado_tech_provider
    resultado = estado_tech_provider()
    log(f"Conexiones: comprobó con Meta si la app puede ser Tech Provider ({resultado['estado']})", request, 'view')
    tono = {'listo': 'exito', 'falta': 'aviso'}.get(resultado['estado'], 'aviso')
    return JsonResponse({'error': False, 'red': 'meta', 'tono': tono, 'message': resultado['texto'],
                         'estado': resultado['estado'], 'permisos': resultado['permisos'],
                         'verificacion': resultado['verificacion'], 'aviso': resultado['aviso']})


def _guardar_tramite(request, red):
    nombre, estado = conexiones.guardar_tramite(
        red, request.POST.get('tramite', ''), request.POST.get('estado', ''),
        request.POST.get('fecha', ''), request.POST.get('nota'))
    log(f'Conexiones: marcó «{nombre}» de {red} como «{estado}»', request, 'change')
    return 'Guardado.', 'exito'


def _probar(request, red):
    resultado = conexiones.probar_conexion(red)
    log(f"Conexiones: probó la conexión de {red} ({conexiones.TEXTO_FUNCIONA[resultado['resultado']]})",
        request, 'view')
    if resultado['resultado'] == conexiones.SI:
        return 'Funciona: la conexión está comprobada.', 'exito'
    if resultado['resultado'] == conexiones.SIN_COMPROBAR:
        return 'No se pudo comprobar: revisa el resultado.', 'aviso'
    return 'No funciona: revisa qué falta en el resultado.', 'aviso'


def _probar_permisos(request, red):
    if red != 'meta':
        raise conexiones.ErrorDeValidacion({'red': 'Los permisos solo se prueban en Meta.'})
    from seguridad.permisos_meta import probar_permisos
    resultado = probar_permisos()
    log(f"Conexiones: probó los permisos de Meta ({len(resultado['cuentas'])} cuentas)", request, 'view')
    if resultado['motivo']:
        return 'No se pudo comprobar: revisa el aviso de la pestaña.', 'aviso'
    return 'Permisos comprobados: revisa el resultado.', 'exito'


def _comprobar_meta(request, red):
    if red != 'meta':
        raise conexiones.ErrorDeValidacion({'red': 'Solo Meta se comprueba completa.'})
    from seguridad.estado_meta import comprobar_todo
    resultado = comprobar_todo()
    log(f"Conexiones: comprobó todo con Meta ({conexiones.TEXTO_FUNCIONA.get(resultado['resultado'], 'sin dato')})",
        request, 'view')
    if resultado['resultado'] == conexiones.SI:
        return 'Comprobado con Meta: revisa el resultado de cada línea.', 'exito'
    if resultado['resultado'] == conexiones.SIN_COMPROBAR:
        return 'Meta no respondió. Vuelve a intentarlo en unos minutos.', 'aviso'
    return 'Meta rechazó la app: revisa la primera línea.', 'aviso'


# Acciones que llaman a Meta y guardan en su propio `transaction.atomic()` corto (`estado_meta.comprobar_todo`): la vista
# no abre una transacción para ellas, así una consulta lenta no deja la base esperando (la vista lleva
# `non_atomic_requests` para salir de ATOMIC_REQUESTS; las demás acciones siguen en `transaction.atomic()`).
FUERA_DE_TRANSACCION = ('comprobar_meta',)
ACCIONES = {
    'comprobar_meta': _comprobar_meta,
    'guardar_credenciales': _guardar_credenciales,
    'guardar_meta': _guardar_meta,
    'guardar_tramite': _guardar_tramite,
    'probar': _probar,
    'probar_permisos': _probar_permisos,
}


def _accion(request):
    accion, red = request.POST.get('action', ''), request.POST.get('red', '')
    if accion == 'mostrar_meta' and red == 'meta':
        if not _hay_cupo(request.user, 'meta_secretos', MOSTRAR_POR_VENTANA):
            return _error('Mostraste varios secretos seguidos. Espera unos minutos antes de volver a mostrarlos.', 429)
        try:
            return _mostrar_secreto_meta(request)
        except Exception as ex:
            logger.error('conexiones: no se pudo mostrar un secreto de Meta (%s)', type(ex).__name__)
            return _error('No se pudo mostrar el secreto. Vuelve a intentarlo.', 500)
    if accion == 'tech_provider_meta' and red == 'meta':
        if not _hay_cupo(request.user, 'meta_credenciales'):
            return _error('Hiciste varias consultas seguidas. Espera unos minutos antes de volver a consultar.', 429)
        try:
            return _comprobar_tech_provider(request)
        except Exception as ex:
            logger.error('conexiones: falló la comprobación de Tech Provider (%s)', type(ex).__name__)
            return _error('No se pudo consultar a Meta. Vuelve a intentarlo.', 500)
    if accion in CONSULTAS_META and red == 'meta':
        if not _hay_cupo(request.user, 'meta_credenciales'):
            return _error('Hiciste varias consultas seguidas. Espera unos minutos antes de volver a consultar.', 429)
        try:
            return _consultar_meta(request, accion)
        except Exception as ex:
            logger.error('conexiones: falló la consulta %s de Meta (%s)', accion, type(ex).__name__)
            return _error('No se pudo consultar a Meta. Vuelve a intentarlo.', 500)
    if accion not in ACCIONES or red not in conexiones.REDES:
        return _error('No se reconoce la acción.', 400)
    if accion == 'comprobar_meta':
        from seguridad import estado_meta
        if not estado_meta.freno():
            return _error('Acabas de comprobar con Meta. Espera unos segundos antes de volver a comprobar.', 429)
        if not _hay_cupo(request.user, estado_meta.CUPO):
            return _error('Ya comprobaste varias veces seguidas. Espera unos minutos antes de volver a comprobar.', 429)
    if accion in ('probar', 'probar_permisos') and not _hay_cupo(request.user, red):
        return _error('Hiciste varias pruebas seguidas. Espera unos minutos antes de probar otra vez.', 429)
    if accion == 'probar_permisos':
        from seguridad.permisos_meta import freno
        if not freno():
            return _error('Acabas de probar los permisos. Espera unos segundos antes de volver a probar.', 429)
    if accion == 'probar' and not conexiones.freno_de_prueba(red):
        return _error('Acabas de probar esta red. Espera unos segundos antes de volver a probar.', 429)
    try:
        if accion in FUERA_DE_TRANSACCION:
            mensaje, tono = ACCIONES[accion](request, red)
        else:
            with transaction.atomic():
                mensaje, tono = ACCIONES[accion](request, red)
    except conexiones.ErrorDeValidacion as ex:
        return _error('Revisa los datos marcados.', 400, campos=ex.errores)
    except Exception as ex:
        logger.error('conexiones: falló la acción %s de %s (%s)', accion, red, type(ex).__name__)
        return _error('No se pudo completar la acción. Vuelve a intentarlo.', 500)
    respuesta = {'error': False, 'message': mensaje, 'tono': tono, 'red': red}
    try:
        contexto = conexiones.contexto_pantalla(red)
        contexto['red'] = next(r for r in contexto['redes'] if r['clave'] == red)
        contexto['csrf_token'] = get_token(request)
        contexto['form_meta'] = _unir_form_meta([contexto['red']], _form_meta()) if red == 'meta' else None
        respuesta.update(listas=contexto['listas'], total=contexto['total'])
        for clave, plantilla in PARCIALES:
            respuesta[clave] = render_to_string(plantilla, contexto)
        if accion == 'probar_permisos' and contexto['red'].get('permisos'):
            respuesta['modal'] = render_to_string(MODAL_PERMISOS, {'pm': contexto['red']['permisos']})
    except Exception as ex:
        logger.error('conexiones: no se pudo repintar %s (%s)', red, type(ex).__name__)
        respuesta['recargar'] = True
    return JsonResponse(respuesta)


def _pantalla(request):
    if request.GET.get('red') == 'meta' and request.GET.get('sub') in conexiones.SUBPESTANAS_RETIRADAS_META:
        return HttpResponseRedirect(conexiones.URL_PANTALLA + '?red=meta')
    data = {'titulo': TITULO, 'modulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': conexiones.URL_PANTALLA}
    addData(request, data)
    try:
        data.update(conexiones.contexto_pantalla(request.GET.get('red', '')))
        data['form_meta'] = _unir_form_meta(data.get('redes'), _form_meta())
    except Exception as ex:
        logger.error('conexiones: no se pudo armar la pantalla (%s)', type(ex).__name__)
        data['fallo_lectura'] = True
    else:
        canal = getattr(data.get('confi'), 'canal_whatsapp_qr_activo', None)
        data['baileys'] = conexiones.estado_baileys(None if canal is None else bool(canal))
        try:
            from meta.version import estado_version
            data['version_meta'] = estado_version()
        except Exception as ex:
            logger.error('conexiones: no se pudo leer la versión de Meta (%s)', type(ex).__name__)
    return render(request, 'seguridad/conexiones/panel.html', data)


@transaction.non_atomic_requests
@login_required
@require_http_methods(['GET', 'POST'])
@secure_module
@never_cache
@csrf_protect
@sensitive_variables()
@sensitive_post_parameters()
def conexiones_view(request):
    bloqueo = _exigir_administrador(request)
    if bloqueo is not None:
        return bloqueo
    if request.method == 'POST':
        return _accion(request)
    return _pantalla(request)
