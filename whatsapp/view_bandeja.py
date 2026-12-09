"""Bandeja única: `/conversaciones/<red>/<estado>/` y `/comentarios/<red>/`.

Cada una es UNA vista que resuelve la red y el estado y delega en la vista de siempre
(`conversacionesSinGuardia`, `conversacionesFinalizadasSinGuardia`,
`conversacionesPendienteReconexionSinGuardia`, `comentariosSinGuardia`) detrás de la guardia de
`secure_module`, evaluada sobre la llave integrada que concede esa red y ese estado (regla B1: su propia URL,
`bandeja.llaves_de_red`). La entrada `/conversaciones/` (o `/comentarios/`) solo abre el menú y la raíz. Las acciones
(`action=...`) y el AJAX siguen en la vista delegada, con la ruta de la bandeja.
`/conversaciones/todas/<abiertas|caducadas|cerradas>/` mezcla todas las redes que el rol abre en ese estado;
cada fila se abre en la bandeja de su red y estado, que responde por el canal de esa conversación. Las cuentas en pausa
también entran (se leen, no se responden: `permisos_sesion.sesiones_legibles`). Entrada filtrada estable (botón
"Ingresar" de "Mis cuentas"): `/conversaciones/?cuenta=<id de sesión>[&red=<red>][&estado=<estado>]`.
Catálogo, permisos y barra: `whatsapp/bandeja.py`.
"""
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import render

from core.funciones import addData, decrypt_sesion_id, encrypt_sesion_id
from seguridad.idioma import con_idioma

from . import bandeja
from .funcionesWhatsappConversacion import sesion_pausada
from .view_comentarios import comentariosSinGuardia
from .view_conversaciones import conversacionesSinGuardia
from .view_conversaciones_finalizadas import conversacionesFinalizadasSinGuardia
from .view_conversaciones_pendiente_reconexion import conversacionesPendienteReconexionSinGuardia

CONSULTA_PERMITIDA = (
    'conv', 'sesion', 'criterio', 'fecha_desde', 'fecha_hasta', 'sentimiento', 'clasificacion',
    'asesor', 'sin_asesor', 'mis_conv', 'sin_responder', 'por_caducar', 'cuenta',
)
POR_PAGINA = 50
NO_DISPONIBLE = 'Esta red o estado ya no está disponible para ti. Recarga la página.'


def _es_navegacion(request):
    return request.method == 'GET' and request.headers.get('x-requested-with') != 'XMLHttpRequest'


def _redirigir(request, url, extra=()):
    """Redirección de corrección con solo los parámetros de navegación; en POST o AJAX, JSON 403."""
    if not _es_navegacion(request):
        return JsonResponse({'error': True, 'message': NO_DISPONIBLE}, status=403)
    consulta = urlencode([(k, v) for k, v in request.GET.items() if k in CONSULTA_PERMITIDA or k in extra])
    return HttpResponseRedirect(f'{url}?{consulta}' if consulta else url)


def _destino_pedido(request):
    """(red, estado) que piden `?conv=<token>` o `?sesion=<token>`, si el usuario los puede leer."""
    from .models import ConversacionWhatsApp
    from .permisos_sesion import sesiones_legibles
    conv_id = decrypt_sesion_id((request.GET.get('conv') or '').strip(), default=None)
    if conv_id:
        conversacion = ConversacionWhatsApp.objects.filter(pk=conv_id).select_related('contacto__sesion').first()
        destino = bandeja.destino_conversacion(request.user, conversacion)
        if destino:
            return destino
    sesion_id = decrypt_sesion_id((request.GET.get('sesion') or '').strip(), default=None)
    if sesion_id:
        proveedor = sesiones_legibles(request.user).filter(pk=sesion_id).values_list('proveedor', flat=True).first()
        red = bandeja.RED_DE_PROVEEDOR.get(proveedor)
        if red:
            return red, 'abiertas'
    return None


def _primer_estado(rutas, red, preferido=None):
    estados = [e for e in bandeja.estados_de_red(red) if bandeja.ruta_permiso_conversaciones(rutas, red, e)]
    if preferido in estados:
        return preferido
    return estados[0] if estados else None


def _vista_conversaciones(estado):
    if estado == 'cerradas':
        return conversacionesFinalizadasSinGuardia, {}
    if estado == 'por-reconectar':
        return conversacionesPendienteReconexionSinGuardia, {}
    if estado == 'caducadas':
        return conversacionesSinGuardia, {'forzar_caducada': True}
    return conversacionesSinGuardia, {}


@con_idioma
@login_required
def bandejaConversacionesView(request, red=None, estado=None):
    rutas = bandeja.rutas_del_usuario(request.user)
    redes = bandeja.redes_conversacion(request.user)
    if red is None and request.GET.get('cuenta'):
        return _entrar_por_cuenta(request, rutas)
    if red == bandeja.TODAS:
        return _todas(request, rutas, redes, estado)
    pedido = None
    if (red is None or _es_navegacion(request)) and ('conv' in request.GET or 'sesion' in request.GET):
        pedido = _destino_pedido(request)
    if red is None:
        pedida = request.GET.get('red')
        if not pedido and pedida in redes:
            pedido = (pedida, request.GET.get('estado') or 'abiertas')
        if not pedido and len(bandeja.redes_permitidas(rutas, redes, 'abiertas')) > 1:
            return _redirigir(request, bandeja.url_conversaciones(bandeja.TODAS, 'abiertas'))
        for red_candidata, estado_candidato in ([pedido] if pedido else []) + [(r, 'abiertas') for r in redes]:
            destino = _primer_estado(rutas, red_candidata, estado_candidato)
            if destino:
                return _redirigir(request, bandeja.url_conversaciones(red_candidata, destino))
        return _sin_canales(request, rutas, redes)
    if red not in redes and not (pedido and pedido[0] == red):
        return _redirigir(request, bandeja.PREFIJO_CONVERSACIONES) if redes else _sin_canales(request, rutas, redes)
    estados = bandeja.estados_de_red(red)
    if estado not in estados or not bandeja.ruta_permiso_conversaciones(rutas, red, estado):
        destino = _primer_estado(rutas, red)
        if destino:
            return _redirigir(request, bandeja.url_conversaciones(red, destino))
        estado = estado if estado in estados else 'abiertas'
    vista, extra = _vista_conversaciones(estado)
    return bandeja.con_guardia(request, bandeja.url_conversaciones_red(red, estado), vista,
                               canal_fijo=bandeja.CANAL_DE_RED[red], **extra)


def _cuenta_visible(usuario, valor):
    """(id, proveedor) de la sesión `valor` (id o token) si el usuario la puede leer (activa o en pausa); si no, None."""
    from .permisos_sesion import sesiones_legibles
    pk = decrypt_sesion_id((valor or '').strip(), default=None)
    if not pk:
        return None
    return sesiones_legibles(usuario).filter(pk=pk).values_list('id', 'proveedor').first()


def _entrar_por_cuenta(request, rutas):
    """`/conversaciones/?cuenta=<id>[&red=<red>][&estado=<estado>]`: la bandeja de esa cuenta.

    Una cuenta que el usuario no atiende, de otro equipo o inexistente, muestra la misma pantalla vacía.
    """
    cuenta = _cuenta_visible(request.user, request.GET.get('cuenta'))
    red = bandeja.RED_DE_PROVEEDOR.get(cuenta[1]) if cuenta else None
    pedida = request.GET.get('red')
    destino = None
    if red and (not pedida or pedida == red):
        destino = _primer_estado(rutas, red, request.GET.get('estado') or 'abiertas')
    if not destino:
        return _sin_canales(request, rutas, [], cuenta_no_disponible=True)
    return HttpResponseRedirect(f"{bandeja.url_conversaciones(red, destino)}?{urlencode({'sesion': encrypt_sesion_id(cuenta[0])})}")


def _todas(request, rutas, redes, estado):
    """Bandeja "Todas": solo las redes donde el rol abre ese estado (regla B1)."""
    if estado not in bandeja.ESTADOS_TODAS:
        return _redirigir(request, bandeja.url_conversaciones(bandeja.TODAS, 'abiertas'))
    permitidas = bandeja.redes_permitidas(rutas, redes, estado)
    if not permitidas:
        if estado != 'abiertas' and bandeja.redes_permitidas(rutas, redes, 'abiertas'):
            return _redirigir(request, bandeja.url_conversaciones(bandeja.TODAS, 'abiertas'))
        return _sin_canales(request, rutas, redes)
    if not _es_navegacion(request):
        return JsonResponse({'error': True, 'message': NO_DISPONIBLE}, status=403)
    return bandeja.con_guardia(request, bandeja.ruta_permiso_conversaciones(rutas, permitidas[0], estado),
                               _render_todas, estado=estado, redes=permitidas)


def _consultar_todas(usuario, estado, proveedores, cuenta, criterio, numero_pagina):
    """Una página de la bandeja "Todas", por última actividad, sin consultas por fila.

    Último texto y no leídos van por subconsulta, sin GROUP BY: la base las calcula solo para las filas
    de la página y el COUNT del paginador queda sin agregación.

    Abiertas y Caducadas aplican la ventana Meta de 24 horas igual que `conversacionesSinGuardia` (rama
    `load_conversations`): Caducadas parte del manager base (no `sin_expirar`), solo Meta y con el último
    mensaje del cliente de hace 24 horas o más; Abiertas excluye exactamente esas.
    """
    from datetime import timedelta
    from django.core.paginator import Paginator
    from django.db.models import F, Func, IntegerField, OuterRef, Q, Subquery
    from django.utils import timezone
    from .funcionesWhatsappConversacion import HORAS_VENTANA_META_CUSTOMER_SERVICE
    from .models import ConversacionWhatsApp, MensajeWhatsApp
    if estado == 'caducadas':
        base = ConversacionWhatsApp.objects.filter(estado_conversacion=0, conversacion_finalizada=False)
    else:
        base = ConversacionWhatsApp.objects.sin_expirar if estado == 'abiertas' else ConversacionWhatsApp.objects.expirado
    qs = base.filter(bandeja.filtro_bandeja_todas(usuario, proveedores, cuenta), contacto__status=True, status=True)
    if criterio:
        qs = qs.filter(Q(contacto__contacto_nombre__icontains=criterio) | Q(contacto__contacto_numero__icontains=criterio))
    if estado in ('abiertas', 'caducadas'):
        entrante = (MensajeWhatsApp.objects.filter(conversacion=OuterRef('pk'))
                    .exclude(remitente=OuterRef('contacto__sesion__numero')).order_by('-fecha').values('fecha')[:1])
        limite = timezone.now() - timedelta(hours=HORAS_VENTANA_META_CUSTOMER_SERVICE)
        qs = qs.annotate(fecha_ultimo_entrante=Subquery(entrante))
        if estado == 'caducadas':
            qs = qs.filter(contacto__sesion__proveedor='meta', fecha_ultimo_entrante__lte=limite)
        else:
            qs = qs.exclude(contacto__sesion__proveedor='meta', fecha_ultimo_entrante__lte=limite)
    ultimo = MensajeWhatsApp.objects.filter(conversacion=OuterRef('pk')).order_by('-fecha').values('mensaje')[:1]
    no_leidos = (MensajeWhatsApp.objects
                 .filter(conversacion=OuterRef('pk'), leido=False, remitente=OuterRef('contacto__contacto_numero'))
                 .order_by().annotate(total=Func(F('id'), function='COUNT')).values('total'))
    qs = (qs.select_related('contacto', 'contacto__sesion', 'asignado_a')
          .annotate(ultimo_texto=Subquery(ultimo), no_leidos=Subquery(no_leidos, output_field=IntegerField()))
          .order_by(F('contacto__fecha_ultimo_mensaje').desc(nulls_last=True), '-id'))
    return Paginator(qs, POR_PAGINA).get_page(numero_pagina)


def _cuentas(usuario, redes):
    """Cuentas del selector de "Todas": las que el usuario puede leer. Las que están en pausa lo dicen justo
    después de la red ("WhatsApp · en pausa · Ventas"), para que se lea aunque el selector corte el nombre."""
    from .permisos_sesion import sesiones_legibles
    filas = (sesiones_legibles(usuario).filter(proveedor__in=bandeja.proveedores_de(redes))
             .order_by('proveedor', 'nombre').values('id', 'nombre', 'numero', 'proveedor', 'activo'))
    return [{'id': f['id'], 'en_pausa': not f['activo'],
             'texto': ' · '.join(filter(None, (bandeja.NOMBRE_RED[bandeja.RED_DE_PROVEEDOR[f['proveedor']]],
                                               '' if f['activo'] else 'en pausa', f['nombre'] or f['numero'])))}
            for f in filas]


def _fila(conversacion, estado):
    red = bandeja.RED_DE_PROVEEDOR.get(conversacion.contacto.sesion.proveedor, 'whatsapp')
    return {
        'conversacion': conversacion, 'red': red, 'icono': bandeja.ICONO_RED[red], 'nombre_red': bandeja.NOMBRE_RED[red],
        'url': f"{bandeja.url_conversaciones(red, estado)}?{urlencode({'conv': encrypt_sesion_id(conversacion.id)})}",
        'caducada': estado == 'caducadas', 'en_pausa': sesion_pausada(conversacion.contacto.sesion),
    }


def _render_todas(request, estado, redes):
    valor = (request.GET.get('cuenta') or '').strip()
    cuenta = (decrypt_sesion_id(valor, default=None) or 0) if valor else None
    cuentas = _cuentas(request.user, redes)
    if 'cuenta' not in request.GET:
        cuenta = bandeja.cuenta_del_encabezado(request, cuentas)
    criterio = (request.GET.get('criterio') or '').strip()[:100]
    pagina = _consultar_todas(request.user, estado, bandeja.proveedores_de(redes), cuenta, criterio, request.GET.get('page'))
    conversaciones = list(pagina.object_list)
    if estado == 'abiertas':
        from .cierre_agradecimiento import anotar_lista
        anotar_lista(conversaciones)
    data = {'titulo': 'Conversaciones', 'modulo': 'Conversaciones', 'ruta': request.path, 'canal_fijo': ''}
    addData(request, data)
    data.update({
        'bandeja': bandeja.barra_todas(request, estado, redes, cuenta), 'pagina': pagina,
        'filas': [_fila(c, estado) for c in conversaciones], 'cuentas': cuentas,
        'cuenta_actual': cuenta, 'criterio': criterio, 'estado': estado,
    })
    return render(request, 'whatsapp/bandeja/todas.html', data)


def _sin_canales(request, rutas, redes, cuenta_no_disponible=False):
    """Raíz sin nada que abrir: sin sesiones visibles, con sesiones en redes que su rol no tiene, o con
    una cuenta que el usuario no atiende."""
    if not _es_navegacion(request):
        return JsonResponse({'error': True, 'message': NO_DISPONIBLE}, status=403)
    anteriores = (bandeja.url_conversaciones_red(r, e) for r in bandeja.REDES for e in bandeja.estados_de_red(r))
    permiso = bandeja.PREFIJO_CONVERSACIONES if bandeja.puede_abrir(rutas, bandeja.PREFIJO_CONVERSACIONES) else next(
        (u for u in anteriores if u and bandeja.puede_abrir(rutas, u)), bandeja.PREFIJO_CONVERSACIONES,
    )
    return bandeja.con_guardia(request, permiso, _render_sin_canales, sin_permiso=bool(redes),
                               cuenta_no_disponible=cuenta_no_disponible)


def _render_sin_canales(request, sin_permiso=False, cuenta_no_disponible=False):
    data = {'titulo': 'Conversaciones', 'modulo': 'Conversaciones', 'ruta': request.path, 'canal_fijo': ''}
    addData(request, data)
    data['bandeja'] = bandeja.barra_conversaciones(request, None, 'abiertas')
    data['sin_permiso'] = sin_permiso
    data['cuenta_no_disponible'] = cuenta_no_disponible
    return render(request, 'whatsapp/bandeja/sin_canales.html', data)


@con_idioma
@login_required
def bandejaComentariosView(request, red=None):
    rutas = bandeja.rutas_del_usuario(request.user)
    if red in bandeja.REDES_COMENTARIO_EN_VIVO:
        from .view_cuentas_oauth import comentarios
        return bandeja.con_guardia(request, bandeja.url_comentarios_red(red), _comentarios_en_vivo, red, comentarios)
    redes = bandeja.redes_comentario(request.user)
    opciones = [r for r in redes if bandeja.ruta_permiso_comentarios(rutas, r, redes)]
    if len(redes) > 1 and bandeja.ruta_permiso_comentarios(rutas, bandeja.TODAS, redes):
        opciones.insert(0, bandeja.TODAS)
    en_vivo = [r for r in bandeja.redes_comentario_en_vivo(request.user)
               if bandeja.puede_abrir(rutas, bandeja.url_comentarios_red(r))]
    if not opciones and en_vivo:
        return _redirigir(request, bandeja.url_comentarios(en_vivo[0]), ('cuenta',))
    destino = opciones[0] if opciones else bandeja.TODAS
    if red not in opciones and red != destino:
        return _redirigir(request, bandeja.url_comentarios(destino), ('estado',))
    ruta_permiso = bandeja.ruta_permiso_comentarios(rutas, red, redes)
    if not ruta_permiso:
        if redes:
            ruta_permiso = bandeja.url_comentarios_red(red) or bandeja.url_comentarios_red(redes[0])
        elif bandeja.puede_abrir(rutas, bandeja.PREFIJO_COMENTARIOS):
            ruta_permiso = bandeja.PREFIJO_COMENTARIOS
        else:
            ruta_permiso = next((u for u in map(bandeja.url_comentarios_red, bandeja.REDES_COMENTARIO)
                                 if bandeja.puede_abrir(rutas, u)), bandeja.PREFIJO_COMENTARIOS)
    canal = None if red == bandeja.TODAS else red
    return bandeja.con_guardia(request, ruta_permiso, comentariosSinGuardia, canal_fijo=canal)


def _comentarios_en_vivo(request, red, vista):
    """Comentarios de YouTube o LinkedIn dentro de la bandeja única, con la barra común de comentarios."""
    return vista(request, red, barra=bandeja.barra_comentarios(request, red))
