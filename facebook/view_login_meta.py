"""Pantallas de "Conectar con Facebook" (lógica y reglas en `facebook/login_meta.py`).

- `/facebook/oauth/inicio/`: lleva al diálogo de Meta. `desde` = facebook, instagram, anuncios o pauta (estos dos con
  `cuenta`; pauta vuelve a Campañas › Cuentas publicitarias).
- `/facebook/oauth/callback/`: URL de retorno fija registrada en Meta. Valida, canjea y lista; no guarda nada.
- `/facebook/oauth/elegir/`: "Elige qué conectar" (GET) y la aceptación (POST).
- `/facebook/oauth/resultado/`: lo que se conectó, una sola vez.

Con `?ventana=<id>` en el inicio (Redes conectadas), el inicio de sesión va en una ventana emergente: la vuelta la
cierra y la página de origen sigue en "Elige qué conectar" o muestra el aviso (`whatsapp/ventana_conectar.py`).

Cada una corre detrás de `bandeja.con_guardia` con el permiso de la pantalla de origen (`/whatsapp/sesiones/facebook/`,
`/whatsapp/sesiones/instagram/`, `/whatsapp/sesiones/` o `/whatsapp/campanas/cuentas-publicitarias/`): la misma regla de
`secure_module` que la conexión manual.
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables

from core.funciones import addData
from seguridad.conexiones import aviso_red_no_habilitada
from seguridad.estado_meta import marcar_conexion
from whatsapp import bandeja, ventana_conectar
from whatsapp import cuentas_oauth as co
from seguridad.idioma import con_idioma

from . import login_meta as lm

logger = logging.getLogger(__name__)

CANCELADO = ('access_denied', 'user_denied', 'user_cancelled_login', 'user_cancelled_authorize')
TITULOS = {
    'facebook': 'Conectar con Facebook', 'instagram': 'Conectar con Facebook',
    'anuncios': 'Conectar cuenta publicitaria', 'pauta': 'Conectar cuenta publicitaria',
}


GUARDADAS = ('conectada', 'actualizada')
RUTAS_DE_CUENTAS = ('/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/instagram/')


def _volver(desde):
    origen = lm.origen(desde)
    return f"/whatsapp/sesiones/?red={origen['red']}" if origen['ruta'] in RUTAS_DE_CUENTAS else origen['ruta']


def _pantalla(request, desde, modo, **contexto):
    data = {'titulo': TITULOS.get(desde, TITULOS['facebook']), 'descripcion': 'Conexión con Meta',
            'ruta': request.path}
    addData(request, data)
    volver = _volver(desde)
    data.update({'modo': modo, 'desde': desde, 'volver': volver, 'para': lm.origen(desde)['para'], **contexto})
    return render(request, 'facebook/login_meta.html', data)


def _error(request, desde, mensaje, reintentar=True):
    """La pantalla de error; en la ventana emergente, el aviso va a la página de origen (`ventana_conectar`)."""
    if ventana_conectar.activa(request):
        messages.error(request, mensaje)
        return HttpResponseRedirect(_volver(desde))
    from seguridad.perfiles import es_administrador_plataforma
    configurar = mensaje == lm.SIN_CONFIGURAR and es_administrador_plataforma(request.user)
    return _pantalla(request, desde, 'error', mensaje=mensaje, reintentar=reintentar and not configurar,
                     configurar='/seguridad/conexiones/?red=meta&sub=credenciales' if configurar else '')


def _desde(valor):
    return valor if valor in lm.ORIGENES else 'facebook'


@con_idioma
@login_required
@never_cache
def oauthInicioView(request):
    desde = _desde(request.GET.get('desde'))
    ventana_conectar.marcar(request)
    return ventana_conectar.entregar(request, bandeja.con_guardia(request, lm.origen(desde)['ruta'], _inicio, desde))


def _inicio(request, desde):
    aviso = aviso_red_no_habilitada(request.user, lm.origen(desde)['red'])
    if aviso:
        return _error(request, desde, aviso, reintentar=False)
    cuenta = None
    if lm.origen(desde)['para'] == 'anuncios':
        sesion = lm.cuenta_whatsapp(request.user, request.GET.get('cuenta'))
        if sesion is None:
            return _error(request, desde, lm.CUENTA_WHATSAPP, reintentar=False)
        cuenta = sesion.pk
    try:
        return HttpResponseRedirect(lm.iniciar(request, desde, cuenta))
    except co.ErrorRed as error:
        return _error(request, desde, error.mensaje, reintentar=False)


@con_idioma
@login_required
@never_cache
def oauthCallbackView(request):
    datos = lm.leer_state(str(request.GET.get('state') or ''))
    desde = _desde((datos or {}).get('d'))
    return ventana_conectar.entregar(request, bandeja.con_guardia(request, lm.origen(desde)['ruta'], _callback, desde))


@sensitive_variables('code', 'token')
def _callback(request, desde):
    error = str(request.GET.get('error') or request.GET.get('error_reason') or '')
    if error:
        request.session.pop(lm.CLAVE_STATE, None)
        return _error(request, desde, lm.CANCELADO if error in CANCELADO else lm.NO_AUTORIZADO)
    code = str(request.GET.get('code') or '')
    try:
        vuelta = lm.validar_state(request, str(request.GET.get('state') or ''))
        if not code or len(code) > 2048:
            raise co.ErrorRed(lm.VENCIDO, motivo='code')
        if not co.marcar_code('facebook', code):
            raise co.ErrorRed(lm.CODE_USADO, motivo='code_usado')
        para = lm.origen(vuelta['desde'])['para']
        token = lm.canjear(code, para)
        if para == 'anuncios':
            lm.guardar_pendiente(request, vuelta, anuncios=lm.anuncios_de(token), token=token)
        else:
            lm.guardar_pendiente(request, vuelta, paginas=lm.paginas_de(token))
    except co.ErrorRed as fallo:
        logger.info('Conectar con Facebook rechazado (%s)', fallo.motivo or 'error')
        return _error(request, desde, fallo.mensaje)
    return HttpResponseRedirect('/facebook/oauth/elegir/')


@con_idioma
@login_required
@never_cache
def oauthElegirView(request):
    datos = lm.pendiente(request)
    if datos is None:
        return _error(request, 'facebook', lm.VENCIDO)
    return bandeja.con_guardia(request, lm.origen(datos['desde'])['ruta'], _elegir, datos)


def _opciones(request, datos):
    preferida = 'instagram' if datos['desde'] == 'instagram' else 'messenger'
    filas = []
    for pagina in datos['paginas']:
        ig = pagina.get('instagram')
        fila = {'id': pagina['id'], 'nombre': pagina['nombre'] or pagina['id'],
                'situacion': lm.situacion(request.user, 'messenger', pagina['id']), 'instagram': None}
        fila['marcada'] = preferida == 'messenger' and fila['situacion'] != lm.OTRA
        if ig:
            situacion = lm.situacion(request.user, 'instagram', ig['id'])
            fila['instagram'] = {'id': ig['id'], 'usuario': ig['usuario'], 'situacion': situacion,
                                 'marcada': preferida == 'instagram' and situacion != lm.OTRA}
        filas.append(fila)
    return filas


@sensitive_variables('datos')
def _elegir(request, datos):
    anuncios = lm.origen(datos['desde'])['para'] == 'anuncios'
    cuenta = lm.cuenta_whatsapp(request.user, datos.get('cuenta')) if anuncios else None
    if request.method == 'POST':
        return _aceptar(request, datos, cuenta)
    if anuncios:
        if cuenta is None:
            lm.pendiente(request, consumir=True)
            return _error(request, datos['desde'], lm.CUENTA_WHATSAPP, reintentar=False)
        return _pantalla(request, datos['desde'], 'elegir', anuncios=datos['anuncios'], cuenta=cuenta,
                         actual=cuenta.config_meta.ad_account_id or '')
    return _pantalla(request, datos['desde'], 'elegir', paginas=_opciones(request, datos))


def _aceptar(request, datos, cuenta):
    desde = datos['desde']
    anuncios = lm.origen(desde)['para'] == 'anuncios'
    if anuncios:
        elegida = str(request.POST.get('cuenta_publicitaria') or '')
        if not any(c['id'] == elegida for c in datos['anuncios']):
            return _pantalla(request, desde, 'elegir', anuncios=datos['anuncios'], cuenta=cuenta,
                             actual=getattr(getattr(cuenta, 'config_meta', None), 'ad_account_id', '') or '',
                             aviso=lm.NADA_ELEGIDO)
    else:
        ids_fb = {p['id'] for p in datos['paginas']}
        ids_ig = {p['instagram']['id'] for p in datos['paginas'] if p.get('instagram')}
        elegidas_fb = set(request.POST.getlist('pagina')) & ids_fb
        elegidas_ig = set(request.POST.getlist('instagram')) & ids_ig
        if not (elegidas_fb or elegidas_ig):
            return _pantalla(request, desde, 'elegir', paginas=_opciones(request, datos), aviso=lm.NADA_ELEGIDO)
    datos = lm.pendiente(request, consumir=True)
    if datos is None:
        return _error(request, desde, lm.VENCIDO)
    try:
        if anuncios:
            filas = lm.aplicar_anuncios(request, datos, elegida)
        else:
            filas = lm.aplicar_paginas(request, datos, elegidas_fb, elegidas_ig)
    except co.ErrorRed as fallo:
        return _error(request, desde, fallo.mensaje, reintentar=False)
    if any(f.get('estado') in GUARDADAS for f in filas):
        marcar_conexion('login', request.user)
    request.session[lm.CLAVE_RESULTADO] = {'desde': desde, 'filas': filas}
    return HttpResponseRedirect('/facebook/oauth/resultado/')


@con_idioma
@login_required
@never_cache
def oauthResultadoView(request):
    resultado = request.session.pop(lm.CLAVE_RESULTADO, None)
    if not isinstance(resultado, dict):
        return HttpResponseRedirect('/whatsapp/sesiones/')
    desde = _desde(resultado.get('desde'))
    filas = [f for f in resultado.get('filas') or [] if isinstance(f, dict)]
    return bandeja.con_guardia(request, lm.origen(desde)['ruta'], _pantalla, desde, 'resultado', filas=filas,
                               conectadas=sum(1 for f in filas if f.get('estado') != 'rechazada'))
