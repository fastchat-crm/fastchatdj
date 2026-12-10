"""Respuestas automáticas en un solo lugar: `/respuestas-automaticas/`.

Reúne en pestañas (Comentarios, Mensajes, Historias y menciones, Bienvenida) lo que ya existe: las reglas de Instagram y
Facebook (`ReglaComentario`, con las mismas acciones y alcance de siempre) y, de solo lectura, los flujos de WhatsApp con sus
palabras clave y los textos de bienvenida de cada cuenta. No agrega tablas. Crear, editar, pausar y borrar pasan por
`view_reglas_comentarios.reglasComentariosView`, con la red deducida de la cuenta o de la regla. Cada red pide su llave integrada
(`/respuestas-automaticas/instagram/`, `/respuestas-automaticas/facebook/`, regla B1 de `bandeja.py`): la entrada
`/respuestas-automaticas/` no concede ninguna, así nadie gana redes que su rol no tenía. La llave abierta en el navegador lleva a
esta pantalla con su red elegida (`respuestasAutomaticasRedView`), igual que las URLs por red de antes
(`/instagram/reglas-comentarios/`, `/facebook/reglas-comentarios/`), que solo redirigen. Ver
`.ai/docs/instagram_comentarios.md` § Respuestas automáticas unificadas.
"""
from django.contrib.auth.decorators import login_required
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
import json
from urllib.parse import urlencode

from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils import timezone

from core.funciones import addData, secure_module
from . import asistente_reglas as asistente
from . import bandeja
from .models import (
    PROVEEDOR_POR_CANAL,
    ComentarioSocial,
    EnlaceRastreado,
    EtiquetaContacto,
    HistoriaSocial,
    ReglaComentario,
    SesionWhatsApp,
)
from . import menu_bienvenida
from . import reglas_publicacion
from .view_reglas_comentarios import TEXTO_ACEPTACION, reglasComentariosView

CANAL_POR_PROVEEDOR = {proveedor: canal for canal, proveedor in PROVEEDOR_POR_CANAL.items() if canal in asistente.CANALES}
REDES_SOCIALES = ('instagram', 'messenger', 'tiktok', 'youtube', 'linkedin')
FILTROS_RED = ('todas', 'instagram', 'facebook', 'whatsapp')
CHIPS = (('todas', 'Todas', 'fa fa-layer-group'), ('instagram', 'Instagram', 'fab fa-instagram'),
         ('facebook', 'Facebook', 'fab fa-facebook'), ('whatsapp', 'WhatsApp', 'fab fa-whatsapp'))
RUTA_REGLAS_POR_RED = {red: bandeja.url_reglas_red(red) for red in bandeja.REDES_REGLAS}
RUTA_FLUJOS = '/crm/departamentos_chatbots/'
POR_PAGINA_REGLAS = 20
PESTANAS = ('comentarios', 'mensajes', 'historias', 'bienvenida')
RUTA_CUENTAS_WHATSAPP = '/whatsapp/sesiones/'
TEXTOS_BIENVENIDA = (
    ('mensaje_bienvenida', 'Saludo de bienvenida', 'Primer mensaje de una persona nueva'),
    ('mensaje_fuera_horario', 'Fuera de horario', 'Escribe fuera del horario de atención'),
    ('mensaje_despedida', 'Despedida', 'Se cierra la conversación'),
)


def redirigir_a_respuestas(request, red):
    """Las URLs de cada red (la llave y la de antes) llevan a la pantalla única, con la red elegida y la misma consulta."""
    consulta = {clave: valor for clave, valor in request.GET.items() if clave != 'red'}
    return HttpResponseRedirect(f'/respuestas-automaticas/?{urlencode({"red": red, **consulta})}')


def redes_permitidas(rutas):
    """Redes (instagram, facebook) cuyas reglas puede ver y editar el rol: las que tienen su llave."""
    return tuple(canal for canal in asistente.CANALES if bandeja.puede_abrir(rutas, RUTA_REGLAS_POR_RED[canal]))


def sesiones_sociales(usuario, redes):
    """Cuentas de Instagram y Facebook del usuario en las redes permitidas, con su red en `canal_regla`."""
    proveedores = [proveedor for proveedor, canal in CANAL_POR_PROVEEDOR.items() if canal in redes]
    filas = list(SesionWhatsApp.objects.filter(usuario=usuario, status=True, proveedor__in=proveedores)
                 .order_by('nombre', 'pk'))
    for sesion in filas:
        sesion.canal_regla = CANAL_POR_PROVEEDOR[sesion.proveedor]
    return filas


def canal_de_la_peticion(request):
    """Red (instagram o facebook) a la que apunta la petición. Con `pk` o `id` manda la regla; si además llega `sesion_id`,
    esa cuenta tiene que ser de la misma red. Sin regla, la red sale de la cuenta. Solo cuentas y reglas del usuario;
    None si no existe, es ajena o la cuenta y la regla son de redes distintas."""
    datos = request.POST if request.method == 'POST' else request.GET
    try:
        canal_cuenta = None
        if datos.get('sesion_id'):
            proveedor = (SesionWhatsApp.objects.filter(pk=int(datos['sesion_id']), usuario=request.user, status=True,
                                                       proveedor__in=list(CANAL_POR_PROVEEDOR))
                         .values_list('proveedor', flat=True).first())
            canal_cuenta = CANAL_POR_PROVEEDOR.get(proveedor)
            if canal_cuenta is None:
                return None
        clave = datos.get('pk') or datos.get('id')
        if clave:
            canal_regla = (ReglaComentario.objects.filter(pk=int(clave), status=True, sesion__usuario=request.user,
                                                          canal__in=asistente.CANALES).values_list('canal', flat=True).first())
            if canal_cuenta is not None and canal_cuenta != canal_regla:
                return None
            return canal_regla
        return canal_cuenta
    except (TypeError, ValueError):
        return None


def consulta_reglas(usuario, redes):
    """Reglas del usuario en las redes permitidas con resultados (usos, mensajes, clics, elegidas por la IA)."""
    return (ReglaComentario.objects
            .filter(status=True, canal__in=list(redes), sesion__usuario=usuario)
            .select_related('sesion', 'etiqueta').prefetch_related('enlaces')
            .annotate(
                total_clics=Coalesce(Subquery(EnlaceRastreado.objects.filter(regla=OuterRef('pk'), status=True)
                                              .values('regla').annotate(t=Sum('clics')).values('t'),
                                              output_field=IntegerField()), 0),
                total_dms=Coalesce(Subquery(ComentarioSocial.objects.filter(regla=OuterRef('pk'), dm_enviado=True)
                                            .values('regla').annotate(t=Count('id')).values('t'),
                                            output_field=IntegerField()), 0),
                total_ia=Coalesce(Subquery(ComentarioSocial.objects.filter(regla=OuterRef('pk'), via_regla='ia')
                                           .values('regla').annotate(t=Count('id')).values('t'),
                                           output_field=IntegerField()), 0))
            .order_by('sesion', 'orden', 'id'))


def clasificar(reglas, historias):
    """{pestaña: [reglas]}: una regla aparece en cada pestaña donde actúa."""
    pestanas = {'comentarios': [], 'mensajes': [], 'historias': []}
    for regla in reglas:
        de_historia = bool(regla.media_id) and regla.media_id in historias
        regla.de_historia = de_historia
        solo_menciones = regla.media_id == asistente.MEDIA_SOLO_MENCION
        if not (de_historia or solo_menciones):
            pestanas['comentarios'].append(regla)
        if regla.disparar_por_dm and not de_historia:
            pestanas['mensajes'].append(regla)
        if de_historia or solo_menciones or regla.disparar_por_mencion or regla.disparar_por_dm:
            pestanas['historias'].append(regla)
    return pestanas


def flujos_whatsapp(usuario, rutas):
    """Flujos de chatbot con sus palabras clave, solo lectura. Solo si el rol abre la pantalla de flujos."""
    if not bandeja.puede_abrir(rutas, RUTA_FLUJOS):
        return []
    from crm.permisos_departamento import departamentos_visibles
    filas = []
    for flujo in departamentos_visibles(usuario).filter(status=True).order_by('nombre'):
        palabras = flujo.get_palabras_clave()
        filas.append({'nombre': flujo.nombre, 'palabras': palabras, 'activo': bool(flujo.activo_tradicional),
                      'es_default': bool(flujo.es_default), 'url': f'{RUTA_FLUJOS}?criterio={flujo.nombre}'})
    return [f for f in filas if f['palabras'] or f['es_default']]


def bienvenida_whatsapp(usuario):
    """Textos de bienvenida, fuera de horario y despedida de las cuentas de WhatsApp del usuario, solo lectura."""
    filas = []
    for sesion in SesionWhatsApp.objects.filter(usuario=usuario, status=True).exclude(proveedor__in=REDES_SOCIALES).order_by('nombre', 'pk'):
        for campo, nombre, cuando in TEXTOS_BIENVENIDA:
            texto = (getattr(sesion, campo, '') or '').strip()
            if texto:
                filas.append({'cuenta': sesion.nombre or sesion.session_id, 'nombre': nombre, 'cuando': cuando, 'texto': texto})
    return filas


def datos_asistente_unificado(request, sesiones):
    if not sesiones:
        return None
    pedida = next((s for s in sesiones if str(s.pk) == (request.GET.get('cuenta') or '')), None)
    return {
        'plantillas': asistente.plantillas('instagram'),
        'limites': asistente.LIMITES_META,
        'canal': '',
        'mixto': True,
        'cuentas': [{'id': s.pk, 'nombre': s.nombre or s.session_id, 'canal': s.canal_regla} for s in sesiones],
        'abrir': request.GET.get('asistente') == '1',
        'cuenta': pedida.pk if pedida else None,
        'publicacion': asistente.publicacion_valida(request.GET.get('publicacion')),
        'url': request.path,
    }


def cuentas_bienvenida(sesiones):
    """Tarjetas de menú de bienvenida: una por cuenta de Instagram, con su borrador y su estado."""
    instagram = [s for s in sesiones if s.canal_regla == 'instagram']
    registros = {r.sesion_id: r for r in menu_bienvenida.MenuBienvenidaSocial.objects.filter(sesion__in=instagram, status=True)}
    filas = []
    for sesion in instagram:
        registro = registros.get(sesion.pk)
        filas.append({
            'id': sesion.pk, 'nombre': sesion.nombre or sesion.session_id, 'estado': menu_bienvenida.estado(registro),
            'publicado_en': getattr(registro, 'publicado_en', None), 'error': getattr(registro, 'error_publicacion', ''),
            'datos': {'id': sesion.pk, 'cuenta': sesion.nombre or sesion.session_id, 'estado': menu_bienvenida.estado(registro),
                      'preguntas': list(getattr(registro, 'preguntas', []) or []), 'menu': list(getattr(registro, 'menu', []) or [])},
        })
    return filas


def contexto_pantalla(request):
    rutas = bandeja.rutas_del_usuario(request.user)
    redes = redes_permitidas(rutas)
    chips = [{'clave': c, 'nombre': n, 'icono': i} for c, n, i in CHIPS if c not in asistente.CANALES or c in redes]
    red = request.GET.get('red') if request.GET.get('red') in {c['clave'] for c in chips} else 'todas'
    pestana_pedida = request.GET.get('pestana') if request.GET.get('pestana') in PESTANAS else ''
    for chip in chips:
        chip['url'] = '?' + urlencode({'red': chip['clave'], **({'pestana': pestana_pedida} if pestana_pedida else {})})
    sesiones = sesiones_sociales(request.user, redes)
    ahora = timezone.now()
    token = request.GET.get('pub')
    datos_pub = reglas_publicacion.leer_token(token) if token else None
    if token:
        reglas = list(consulta_reglas(request.user, redes).filter(sesion_id=datos_pub['cuenta'], canal=datos_pub['red'])
                      ) if datos_pub else []
        historias = set(HistoriaSocial.objects.filter(sesion__in=sesiones, status=True, id_externo__in=sorted(
            {r.media_id for r in reglas if r.media_id})).values_list('id_externo', flat=True))
        for regla in reglas:
            reglas_publicacion.describir(regla, historias, ahora)
            regla.de_historia = bool(regla.media_id) and regla.media_id in historias
        pestanas = {'comentarios': [], 'mensajes': [], 'historias': []}
    else:
        ligeras = reglas_publicacion.reglas_ligeras(request.user, [red] if red in asistente.CANALES else
                                                    ([] if red == 'whatsapp' else redes))
        historias = set(HistoriaSocial.objects.filter(sesion__in=sesiones, status=True, id_externo__in=sorted(
            {r.media_id for r in ligeras if r.media_id})).values_list('id_externo', flat=True))
        pestanas = clasificar(ligeras, historias)
        reglas = []
    contexto_pub = reglas_publicacion.contexto_publicacion(request.user, token, sesiones, reglas,
                                                          crear=request.GET.get('crear') == '1')
    paginas, ids = reglas_publicacion.paginar_pestanas(pestanas, request.GET, POR_PAGINA_REGLAS)
    completas = {r.pk: r for r in consulta_reglas(request.user, redes).filter(pk__in=sorted(ids))} if ids else {}
    por_pestana = {}
    for clave, paginacion in paginas.items():
        de_la_pagina = [completas[pk] for pk in paginacion['pagina'].object_list if pk in completas]
        for regla in de_la_pagina:
            reglas_publicacion.describir(regla, historias, ahora)
            regla.de_historia = bool(regla.media_id) and regla.media_id in historias
        por_pestana[clave] = {'reglas': de_la_pagina, 'total': len(pestanas[clave]),
                              'paginacion': paginacion if not token else None}
    con_whatsapp = red in ('todas', 'whatsapp')
    flujos = flujos_whatsapp(request.user, rutas) if con_whatsapp else []
    bienvenida = bienvenida_whatsapp(request.user) if con_whatsapp else []
    activa = pestana_pedida or PESTANAS[0]
    tipos = [
        {'clave': 'comentarios', 'nombre': 'Comentarios', 'icono': 'fa fa-comments', 'flujos': [], 'textos': [],
         **por_pestana['comentarios'],
         'ayuda': 'Alguien comenta una publicación con una palabra clave: respondemos en público y le escribimos por privado.'},
        {'clave': 'mensajes', 'nombre': 'Mensajes', 'icono': 'fa fa-inbox', 'flujos': flujos, 'textos': [],
         **por_pestana['mensajes'],
         'ayuda': 'Alguien escribe una palabra por mensaje directo y respondemos al momento. En WhatsApp esto vive en los flujos del chatbot.'},
        {'clave': 'historias', 'nombre': 'Historias y menciones', 'icono': 'fa fa-clock', 'flujos': [], 'textos': [],
         **por_pestana['historias'],
         'ayuda': 'Alguien responde una historia o menciona la cuenta en la suya y le escribimos por privado. Solo Instagram; las historias duran 24 horas.'},
        {'clave': 'bienvenida', 'nombre': 'Bienvenida', 'icono': 'fa fa-hand', 'reglas': [], 'total': 0, 'paginacion': None,
         'flujos': [], 'textos': bienvenida,
         'cuentas_instagram': cuentas_bienvenida(sesiones) if red in ('todas', 'instagram') else [],
         'ayuda': 'Lo que ve una persona al llegar por primera vez, fuera de horario o al despedirse.'},
    ]
    for tipo in tipos:
        tipo['activa'] = tipo['clave'] == activa
        tipo['cuenta'] = tipo['total'] + len(tipo['flujos']) + len(tipo['textos']) + len(tipo.get('cuentas_instagram') or [])
    cuentas = tipos[3]['cuentas_instagram']
    return {
        'red_inicial': red, 'chips': chips, 'tipos': tipos, 'contexto_pub': contexto_pub, 'pestana_activa': activa,
        'datos_publicacion': (contexto_pub or {}).get('datos_js'),
        'sesiones': sesiones, 'mostrar_instagram': True, 'con_red': True, 'canal': '',
        'datos_asistente': datos_asistente_unificado(request, sesiones),
        'etiquetas_disponibles': EtiquetaContacto.objects.filter(status=True, usuario_creacion=request.user).order_by('nombre'),
        'url_cuentas_whatsapp': RUTA_CUENTAS_WHATSAPP,
        'datos_bienvenida': {'cuentas': [c['datos'] for c in cuentas], 'limites': {'preguntas': menu_bienvenida.MAX_PREGUNTAS, 'menu': menu_bienvenida.MAX_MENU,
                             'pregunta': menu_bienvenida.MAX_PREGUNTA, 'titulo': menu_bienvenida.MAX_TITULO, 'boton': menu_bienvenida.MAX_BOTON,
                             'respuesta': menu_bienvenida.MAX_RESPUESTA}},
        'limites_bienvenida': {'preguntas': menu_bienvenida.MAX_PREGUNTAS, 'menu': menu_bienvenida.MAX_MENU, 'pregunta': menu_bienvenida.MAX_PREGUNTA,
                               'titulo': menu_bienvenida.MAX_TITULO, 'boton': menu_bienvenida.MAX_BOTON, 'respuesta': menu_bienvenida.MAX_RESPUESTA},
    }


def accion_bienvenida(request):
    """Guardar, publicar o vaciar el menú de bienvenida de una cuenta de Instagram del usuario."""
    accion = request.POST.get('action')
    if 'instagram' not in redes_permitidas(bandeja.rutas_del_usuario(request.user)):
        return JsonResponse({'error': True, 'message': 'Esta red no está en tu perfil.'}, status=403)
    try:
        sesion = SesionWhatsApp.objects.filter(pk=int(request.POST.get('sesion_id')), usuario=request.user, status=True,
                                               proveedor=PROVEEDOR_POR_CANAL['instagram']).first()
    except (TypeError, ValueError):
        sesion = None
    if sesion is None:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    from meta.instagram import InstagramService
    servicio = InstagramService()
    registro = menu_bienvenida.MenuBienvenidaSocial.objects.filter(sesion=sesion).select_related('sesion').first()
    if accion in ('bienvenida_guardar', 'bienvenida_publicar'):
        try:
            preguntas, menu = json.loads(request.POST.get('preguntas') or '[]'), json.loads(request.POST.get('menu') or '[]')
            if not isinstance(preguntas, list) or not isinstance(menu, list) or not all(isinstance(f, dict) for f in preguntas + menu):
                raise ValueError
        except ValueError:
            return JsonResponse({'error': True, 'message': 'No se entendieron las preguntas ni el menú.'})
        if accion == 'bienvenida_publicar' and request.POST.get('acepto') not in ('1', 'on'):
            return JsonResponse({'error': True, 'message': TEXTO_ACEPTACION})
        registro, error = menu_bienvenida.guardar(sesion, request.user, preguntas, menu)
        if error:
            return JsonResponse({'error': True, 'message': error})
        ok, mensaje = (True, 'Borrador guardado.') if accion == 'bienvenida_guardar' else menu_bienvenida.publicar(registro, servicio)
    elif accion == 'bienvenida_vaciar':
        if request.POST.get('acepto') not in ('1', 'on'):
            return JsonResponse({'error': True, 'message': TEXTO_ACEPTACION})
        if registro is None:
            return JsonResponse({'error': False, 'message': 'No había nada que quitar.', 'estado': 'sin_publicar'})
        ok, mensaje = menu_bienvenida.vaciar(registro, servicio)
    else:
        return JsonResponse({'error': True, 'message': 'Acción no válida.'})
    return JsonResponse({'error': not ok, 'message': mensaje, 'estado': menu_bienvenida.estado(registro)})


def responder(request):
    if request.method == 'POST' and (request.POST.get('action') or '').startswith('bienvenida_'):
        return accion_bienvenida(request)
    if request.method == 'POST' or request.GET.get('action') == 'publicaciones':
        canal = canal_de_la_peticion(request)
        if canal is None:
            return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
        if canal not in redes_permitidas(bandeja.rutas_del_usuario(request.user)):
            return JsonResponse({'error': True, 'message': 'Esta red no está en tu perfil.'}, status=403)
        return reglasComentariosView(request, canal)
    data = {'titulo': 'Respuestas automáticas', 'descripcion': 'Todo lo que se responde solo, en un lugar', 'ruta': request.path}
    addData(request, data)
    data.update(contexto_pantalla(request))
    return render(request, 'whatsapp/respuestas_automaticas/listado.html', data)


@login_required
@secure_module
def respuestasAutomaticasView(request):
    return responder(request)


@login_required
def respuestasAutomaticasRedView(request, red):
    return redirigir_a_respuestas(request, red)
