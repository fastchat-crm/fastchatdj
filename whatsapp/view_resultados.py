"""Pantallas "Resultados por red" y "Resultados de pauta" (lotes P1d y P1e). Datos en `whatsapp/resultados.py`.

Rutas: el cliente las abre en Analíticas (`/publicaciones/resultados/`, en Contenido hasta el 2026-12-05) y Campañas (`/whatsapp/campanas/resultados-pauta/`);
el Administrador, en Plataforma (`/seguridad/resultados-redes/` y `/seguridad/resultados-pauta/`), con un selector de
cliente. El alcance siempre sale de `permisos_sesion.sesiones_de_reportes`: en perfil Normal, solo las cuentas propias
(también para un superusuario); un filtro `cuenta` o `cuenta_publicitaria` ajeno no encuentra nada. Los asesores
reciben 403. En "Resultados de pauta", conectar o volver a conectar lleva a Campañas › Cuentas publicitarias
(`whatsapp/view_cuentas_publicitarias.py`). `?action=csv` descarga lo que se ve, con las celdas que empiezan como fórmula escapadas. El cliente ve el
gasto de su pauta; ninguna de las dos pantallas muestra claves ni costos de IA.
"""
import csv

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render

from core.funciones import addData, secure_module
from seguridad.etapas import URL_CONECTAR_REDES
from seguridad.idioma import con_idioma
from youtube import retencion as retencion_youtube

from . import resultados as res
from .permisos_sesion import clientes_con_cuentas, es_solo_asesor, sesiones_de_reportes

PLANTILLA_RED = 'whatsapp/resultados/red.html'
PLANTILLA_PAUTA = 'whatsapp/resultados/pauta.html'
DESCRIPCION_PAUTA = 'Gasto de tus anuncios de Meta y los chats y ventas que trajeron'
URL_RED, URL_PAUTA = '/publicaciones/resultados/', '/whatsapp/campanas/resultados-pauta/'
URL_RED_ADMIN, URL_PAUTA_ADMIN = '/seguridad/resultados-redes/', '/seguridad/resultados-pauta/'
URL_CUENTAS_PUBLICITARIAS = '/whatsapp/campanas/cuentas-publicitarias/'
SIN_ACCESO = 'Los resultados los ven el dueño de las cuentas y sus supervisores.'


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _alcance(request):
    """(sesiones, contexto común) o (None, respuesta 403) para un asesor."""
    from seguridad.perfiles import ADMINISTRATIVO, es_administrador_plataforma, perfil_activo
    admin = perfil_activo(request) == ADMINISTRATIVO and es_administrador_plataforma(request.user)
    if not admin and es_solo_asesor(request.user):
        return None, {'prohibido': True}
    cliente = _entero(request.GET.get('cliente')) if admin else None
    clientes = clientes_con_cuentas() if admin else []
    if admin and cliente not in {pk for pk, _ in clientes}:
        cliente = None
    sesiones = list(sesiones_de_reportes(request.user, request, cliente))
    return sesiones, {'es_admin': admin, 'clientes': clientes, 'cliente': cliente, 'url_conectar': URL_CONECTAR_REDES}


def _csv(nombre, encabezados, filas):
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    respuesta['Content-Disposition'] = f'attachment; filename="{nombre}.csv"'
    respuesta.write('﻿')
    escritor = csv.writer(respuesta)
    escritor.writerow([res.escapar_csv(e) for e in encabezados])
    for fila in filas:
        escritor.writerow([res.escapar_csv(valor) for valor in fila])
    return respuesta


def _prohibido(request, plantilla, titulo):
    data = {'titulo': titulo, 'ruta': request.path, 'prohibido': True, 'mensaje': SIN_ACCESO}
    addData(request, data)
    return render(request, plantilla, data, status=403)


def resultados_red(request):
    sesiones, comun = _alcance(request)
    if sesiones is None:
        return _prohibido(request, PLANTILLA_RED, 'Resultados por red')
    organicas = [s for s in sesiones if s.proveedor in res.RED_DE_PROVEEDOR]
    redes_disponibles = [(r, res.NOMBRE_RED[r]) for r in res.REDES if any(res.RED_DE_PROVEEDOR[s.proveedor] == r for s in organicas)]
    red = request.GET.get('red') if request.GET.get('red') in dict(redes_disponibles) else ''
    cuenta = _entero(request.GET.get('cuenta'))
    elegidas = [s for s in organicas if (not red or res.RED_DE_PROVEEDOR[s.proveedor] == red) and (not cuenta or s.pk == cuenta)]
    dias = res.dias_de(request.GET.get('dias'))
    orden = request.GET.get('orden') if request.GET.get('orden') in dict(res.ORDENES) else 'vistas'
    publicaciones = res.publicaciones(elegidas, dias, orden)
    if request.GET.get('action') == 'csv':
        if request.GET.get('que') == 'redes':
            resumen = res.resumen_red(elegidas, dias)
            return _csv('resultados_por_red', ['Red', 'Cuentas', *[e for _, e in res.METRICAS[:5]], 'Historial desde'],
                        [[f['nombre'], f['cuentas'], *[c['valor'] if c['valor'] is not None else c['texto'] for c in f['celdas']],
                          f['desde']] for f in resumen['redes']])
        return _csv('publicaciones', ['Red', 'Cuenta', 'Tipo', 'Texto', 'Enlace', 'Foto del', *[e for _, e in res.METRICAS]],
                    [[p['nombre_red'], p['cuenta'], p['tipo'], p['texto'], p['enlace'], p['foto'].isoformat(),
                      *[p['celdas'][c]['valor'] if p['celdas'][c]['valor'] is not None else p['celdas'][c]['texto']
                        for c, _ in res.METRICAS]] for p in publicaciones])
    resumen = res.resumen_red(elegidas, dias)
    data = {'titulo': 'Resultados por red', 'ruta': request.path, **comun, 'resumen': resumen,
            'publicaciones': publicaciones, 'matriz': res.matriz_capacidades(), 'metricas': res.METRICAS,
            'redes_disponibles': redes_disponibles, 'cuentas': [(s.pk, s.nombre or f'Cuenta {s.pk}') for s in organicas],
            'filtros': {'red': red, 'cuenta': cuenta, 'dias': dias, 'orden': orden}, 'dias_permitidos': res.DIAS_PERMITIDOS,
            'ordenes': res.ORDENES, 'sin_cuentas': not organicas,
            'colecta': res.estado_colecta(sesiones) if comun['es_admin'] else [],
            'grafico': resumen['grafico'], 'texto_rango': f"{res.fecha_larga(resumen['desde'])} al {res.fecha_larga(resumen['hasta'])}",
            'aviso_youtube': retencion_youtube.aviso_resultados(elegidas, dias)}
    addData(request, data)
    return render(request, PLANTILLA_RED, data)


def _aviso_pauta_ia(request, sesiones, act, comun):
    """{'nuevas', 'url'} del aviso "Tienes N alertas nuevas" de Pauta con IA (lote P2a), o None sin alertas nuevas."""
    from .view_pauta_ia import URL_ADMIN, URL_CLIENTE, nuevas_de
    nuevas = nuevas_de(sesiones, act) if act else 0
    if not nuevas:
        return None
    url = f'{URL_ADMIN}?cliente={comun["cliente"]}&cuenta_publicitaria={act}' if comun['es_admin'] else f'{URL_CLIENTE}?cuenta_publicitaria={act}'
    return {'nuevas': nuevas, 'url': url}


def resultados_pauta(request):
    sesiones, comun = _alcance(request)
    if sesiones is None:
        return _prohibido(request, PLANTILLA_PAUTA, 'Resultados de pauta')
    acts, ajenas, sin_token = res.cuentas_publicitarias(sesiones)
    act = request.GET.get('cuenta_publicitaria') if request.GET.get('cuenta_publicitaria') in acts else (acts[0] if acts else '')
    dias = res.dias_de(request.GET.get('dias'))
    resumen = res.resumen_pauta(sesiones, act, dias) if act else None
    if request.GET.get('action') == 'csv' and resumen:
        anuncios = request.GET.get('que') == 'anuncios'
        filas = resumen['anuncios'] if anuncios else resumen['campanas']
        return _csv('pauta_anuncios' if anuncios else 'pauta_campanas',
                    ['Anuncio' if anuncios else 'Campaña', f"Gasto {resumen['moneda']}", 'Chats', 'Chats según Meta', 'Ventas',
                     'Costo por chat', 'Costo por venta', f"Ventas {resumen['moneda']}", 'Ventas en otra moneda'],
                    [[f['nombre'], f['gasto'], f['chats'], '' if f['chats_meta'] is None else f['chats_meta'], f['ventas'],
                      f['costo_chat'], f['costo_venta'], f['valor'], f['otras']] for f in filas])
    data = {'titulo': 'Resultados de pauta', 'descripcion': DESCRIPCION_PAUTA, 'ruta': request.path, **comun,
            'url_conectar': URL_CUENTAS_PUBLICITARIAS,
            'resumen': resumen, 'act': act,
            'acts': acts, 'ajenas': ajenas, 'invalidas': res.cuentas_invalidas(sesiones), 'sin_token': sin_token, 'aviso': res.aviso_pauta(act, sesiones) if act else None,
            'filtros': {'dias': dias}, 'dias_permitidos': res.DIAS_PERMITIDOS,
            'grafico': resumen['grafico'] if resumen else {'dias': [], 'gasto': [], 'chats': []},
            'pauta_ia': _aviso_pauta_ia(request, sesiones, act, comun),
            'texto_rango': f"{res.fecha_larga(resumen['desde'])} al {res.fecha_larga(resumen['hasta'])}" if resumen else ''}
    addData(request, data)
    return render(request, PLANTILLA_PAUTA, data)


resultadosRedView = con_idioma(login_required(secure_module(resultados_red)))
resultadosPautaView = login_required(secure_module(resultados_pauta))
