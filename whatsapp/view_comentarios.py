"""Bandeja de comentarios de redes sociales (Instagram, Facebook y TikTok).

Lista en orden de llegada, como bandeja de mensajes, dentro del grupo de Publicaciones (segmento "Comentarios").
Cada fila abre la ventana "Publicación y comentarios" (`whatsapp/comentarios_publicacion.py`): la publicación a un
lado y su hilo al otro, para responder en público, ocultar o escribir al autor por mensaje directo y convertirlo
en conversación del pipeline normal. `GET ?action=hilo` es el punto de lectura de esa ventana; los POST con
`action` son las acciones de siempre.
"""
import re
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext

from core.funciones import addData, log

from . import comentarios_publicacion as ventana
from . import publicaciones_unificadas as pub
from .funciones_comentarios import (
    enviar_dm_comentario,
    ocultar_comentario,
    responder_comentario,
)
from .models import (
    CANALES_COMENTARIO,
    CANALES_CON_ACCIONES,
    PROVEEDOR_POR_CANAL,
    ComentarioSocial,
)
from .bandeja import PREFIJO_CONVERSACIONES, TODAS, abre_conversaciones, barra_comentarios, rutas_del_usuario
from .permisos_sesion import sesiones_vista_completa

POR_PAGINA = 30
ESTADOS = (('', 'Todos', 'todos'), ('nuevo', 'Nuevos', 'nuevo'), ('respondido', 'Respondidos', 'respondido'),
           ('oculto', 'Ocultos', 'oculto'))


def comentariosSinGuardia(request, canal_fijo=None):
    """Bandeja de comentarios; sin `canal_fijo` mezcla todas las redes. Sin `secure_module`: solo la llama la bandeja
    única (`view_bandeja.py`), con su guardia."""
    sesiones = sesiones_vista_completa(request.user)

    if request.method == 'POST':
        return _procesar_accion(request, sesiones)
    if request.GET.get('action') == 'hilo':
        return ventana.respuesta_hilo(request, sesiones, canal_fijo)

    nombre_canal = dict(CANALES_COMENTARIO).get(canal_fijo)
    data = {
        'titulo': f'Comentarios de {nombre_canal}' if nombre_canal else 'Comentarios',
        'descripcion': 'Lo que comentan en tus publicaciones, en orden de llegada',
        'ruta': request.path,
        'canal_fijo': canal_fijo,
    }
    addData(request, data)

    qs = ComentarioSocial.objects.filter(
        status=True, sesion__in=sesiones
    ).select_related('sesion', 'regla')
    if canal_fijo:
        qs = qs.filter(canal=canal_fijo)
        sesiones = sesiones.filter(proveedor=PROVEEDOR_POR_CANAL.get(canal_fijo, canal_fijo))

    filtros = {}
    criterio = (request.GET.get('criterio') or '').strip()
    if criterio:
        qs = qs.filter(
            Q(texto__icontains=criterio)
            | Q(autor_username__icontains=criterio)
            | Q(media_id__icontains=criterio)
        )
        data['criterio'] = filtros['criterio'] = criterio

    medios = [m for m in (request.GET.get('medios') or '').split(',') if m.strip()][:10]
    medios = [m.strip()[:120] for m in medios if re.fullmatch(r'[0-9A-Za-z_]+', m.strip())]
    if medios:
        qs = qs.filter(media_id__in=medios)
        filtros['medios'] = ','.join(medios)
        data['medios_filtro'] = medios

    sesion_id = (request.GET.get('sesion') or '').strip()
    if 'sesion' not in request.GET and not medios:
        from .bandeja import cuenta_del_encabezado
        sesion_id = str(cuenta_del_encabezado(
            request, [s for s in sesiones if s.proveedor in PROVEEDOR_POR_CANAL.values()]) or '')
    if sesion_id.isascii() and sesion_id.isdigit() and len(sesion_id) <= 10:
        qs = qs.filter(sesion_id=int(sesion_id))
        data['sesion_filtro'] = filtros['sesion'] = int(sesion_id)

    qs = ventana.con_ultima_actividad(ventana.solo_hilos(qs))
    conteos = qs.aggregate(
        todos=Count('id'), nuevo=Count('id', filter=ventana.PENDIENTES),
        respondido=Count('id', filter=ventana.RESPONDIDOS), oculto=Count('id', filter=Q(estado='oculto')),
    )
    estado = (request.GET.get('estado') or '').strip()
    if estado not in [clave for clave, _nombre, _total in ESTADOS]:
        estado = ''
    data['estado'] = estado
    data['estados'] = [
        {'clave': clave, 'nombre': nombre, 'total': conteos[total] or 0, 'activo': clave == estado,
         'url': request.path + _consulta(filtros, estado=clave)}
        for clave, nombre, total in ESTADOS
    ]
    if estado:
        qs = qs.filter({'nuevo': ventana.PENDIENTES, 'respondido': ventana.RESPONDIDOS}.get(estado, Q(estado=estado)))
        filtros['estado'] = estado

    pagina = Paginator(ventana.orden_por_actividad(qs), POR_PAGINA).get_page(request.GET.get('page'))
    comentarios = list(pagina.object_list)
    rutas = rutas_del_usuario(request.user)
    url_conversaciones = PREFIJO_CONVERSACIONES if abre_conversaciones(rutas) else ''
    ahora = timezone.now()
    previas = ventana.vistas_previas(request.user, comentarios)
    data['pagina'] = pagina
    de_la_pagina = ventana.datos_de_pagina(comentarios)
    data['filas'] = [ventana.fila(c, previas, ahora, url_conversaciones, request.user, de_la_pagina) for c in comentarios]
    data['list_count'] = pagina.paginator.count
    data['hay_filtros'] = bool(filtros)
    if 'sesion' in request.GET and 'sesion' not in filtros:
        filtros['sesion'] = ''
    data['consulta_pagina'] = urlencode(filtros) + '&' if filtros else ''
    data['paginacion'] = {'pagina': pagina, 'consulta': data['consulta_pagina'], 'parametro': 'page'}
    data['sesiones_sociales'] = sesiones.filter(
        proveedor__in=('instagram', 'messenger', 'tiktok')
    ).order_by('nombre')
    data['bandeja'] = barra_comentarios(request, canal_fijo)
    data['barra'] = {
        'segmentos': pub.segmentos_desde_comentarios(request.user, rutas, canal_fijo or TODAS),
        'segmento_comentarios': {'clave': 'comentarios', 'nombre': 'Comentarios', 'icono': 'fa fa-comments',
                                 'url': request.path, 'activo': True, 'nuevos': None},
    }
    data['ventana_url'] = request.path
    return render(request, 'whatsapp/comentarios/listado.html', data)


def _consulta(filtros, **cambios):
    """'?a=1&b=2' con los filtros de la lista y los cambios pedidos (los vacíos se quitan); '' si no queda nada."""
    consulta = {clave: valor for clave, valor in {**filtros, **cambios}.items() if valor not in (None, '')}
    return f'?{urlencode(consulta)}' if consulta else ''


def _procesar_accion(request, sesiones):
    action = request.POST.get('action')
    try:
        comentario = ComentarioSocial.objects.get(
            pk=int(request.POST.get('pk', 0)), status=True, sesion__in=sesiones
        )
    except (ComentarioSocial.DoesNotExist, ValueError, TypeError):
        return JsonResponse({'error': True, 'message': gettext('Comentario no encontrado.')})

    if comentario.canal not in CANALES_CON_ACCIONES:
        return JsonResponse({'error': True, 'message': gettext('Esta red todavía no permite esta acción.')})

    if action == 'responder':
        texto = (request.POST.get('texto') or '').strip()
        if not texto:
            return JsonResponse({'error': True, 'message': gettext('Escribe la respuesta.')})
        res = responder_comentario(comentario, texto, request.user)
        if not res.get('success'):
            return JsonResponse({'error': True, 'message': f"{gettext('No se pudo responder.')} {ventana.motivo_claro(action, res.get('error'))}"})
        log(f'Comentario {comentario.comment_id} respondido', request, 'change', obj=comentario.id)
        mensaje = (gettext('Respuesta publicada en el mismo hilo: Facebook no permite responder directamente a una respuesta.')
                   if res.get('en_hilo') else gettext('Respuesta publicada.'))
        return JsonResponse({'error': False, 'message': mensaje, 'reload': True})

    if action == 'ocultar':
        res = ocultar_comentario(comentario, True)
        if not res.get('success'):
            return JsonResponse({'error': True, 'message': f"{gettext('No se pudo ocultar.')} {ventana.motivo_claro(action, res.get('error'))}"})
        log(f'Comentario {comentario.comment_id} oculto', request, 'change', obj=comentario.id)
        return JsonResponse({'error': False, 'message': gettext('Comentario oculto.'), 'reload': True})

    if action == 'mostrar':
        res = ocultar_comentario(comentario, False)
        if not res.get('success'):
            return JsonResponse({'error': True, 'message': f"{gettext('No se pudo mostrar.')} {ventana.motivo_claro(action, res.get('error'))}"})
        log(f'Comentario {comentario.comment_id} visible', request, 'change', obj=comentario.id)
        return JsonResponse({'error': False, 'message': gettext('Comentario visible de nuevo.'), 'reload': True})

    if action == 'enviar_dm':
        texto = (request.POST.get('texto') or '').strip()
        if not texto:
            return JsonResponse({'error': True, 'message': gettext('Escribe el mensaje directo.')})
        res = enviar_dm_comentario(comentario, texto, request.user)
        if not res.get('success'):
            return JsonResponse({'error': True, 'message': f"{gettext('No se pudo enviar el mensaje directo.')} {ventana.motivo_claro(action, res.get('error'))}"})
        log(f'DM enviado desde comentario {comentario.comment_id}', request, 'change', obj=comentario.id)
        return JsonResponse({
            'error': False,
            'message': gettext('Mensaje directo enviado. Cuando el autor responda, la conversación aparecerá en Conversaciones.'),
            'reload': True,
        })

    return JsonResponse({'error': True, 'message': gettext('Acción no reconocida.')})
