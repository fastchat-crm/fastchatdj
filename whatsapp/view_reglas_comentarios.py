"""Reglas comentario→DM — CRUD por canal (Instagram y Facebook hoy, TikTok cuando se apruebe)."""
import secrets

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import addData, paginador, secure_module, log
from .models import (
    PROVEEDOR_POR_CANAL,
    ComentarioSocial,
    EnlaceRastreado,
    EtiquetaContacto,
    ReglaComentario,
    SesionWhatsApp,
)

MAX_MINUTOS_SEGUIMIENTO = 23 * 60

NOMBRES_CANAL = {'instagram': 'Instagram', 'facebook': 'Facebook', 'tiktok': 'TikTok'}


def _aplicar_campos(regla, request):
    regla.nombre = (request.POST.get('nombre') or regla.nombre).strip()
    regla.keywords = (request.POST.get('keywords') or '').strip()
    regla.media_id = (request.POST.get('media_id') or '').strip()
    regla.respuesta_publica = (request.POST.get('respuesta_publica') or '').strip()
    regla.respuestas_publicas_extra = (request.POST.get('respuestas_publicas_extra') or '').strip()
    regla.mensaje_dm = (request.POST.get('mensaje_dm') or '').strip()
    regla.mensaje_apertura = (request.POST.get('mensaje_apertura') or '').strip()
    regla.boton_apertura = (request.POST.get('boton_apertura') or '').strip()[:20]
    regla.disparar_por_dm = request.POST.get('disparar_por_dm') == 'on'
    regla.intencion = (request.POST.get('intencion') or '').strip()
    regla.exigir_seguir = request.POST.get('exigir_seguir') == 'on'
    regla.mensaje_no_sigue = (request.POST.get('mensaje_no_sigue') or '').strip()
    regla.mensaje_seguimiento = (request.POST.get('mensaje_seguimiento') or '').strip()
    try:
        regla.minutos_seguimiento = int(request.POST.get('minutos_seguimiento') or 60)
    except (TypeError, ValueError):
        regla.minutos_seguimiento = 60
    regla.etiqueta_id = request.POST.get('etiqueta_id') or None
    regla.activa = request.POST.get('activa') == 'on'
    try:
        regla.orden = max(1, int(request.POST.get('orden') or 1))
    except (TypeError, ValueError):
        regla.orden = 1


def _leer_enlaces(request):
    """Botones con link del formulario → `([(orden, titulo, url)], error)`."""
    enlaces = []
    validar_url = URLValidator(schemes=['http', 'https'])
    for orden in (1, 2):
        titulo = (request.POST.get(f'link{orden}_titulo') or '').strip()
        url = (request.POST.get(f'link{orden}_url') or '').strip()
        if not titulo and not url:
            continue
        if not titulo or not url:
            return [], f'Al botón con link {orden} le falta el texto o la URL.'
        if len(titulo) > 20:
            return [], f'El texto del botón con link {orden} admite hasta 20 caracteres (límite de Meta).'
        try:
            validar_url(url)
        except ValidationError:
            return [], f'La URL del botón {orden} no es válida. Debe empezar con https://'
        enlaces.append((orden, titulo, url))
    return enlaces, ''


def _codigo_enlace():
    while True:
        codigo = secrets.token_urlsafe(6).replace('_', 'x').replace('-', 'z')
        if not EnlaceRastreado.objects.filter(codigo=codigo).exists():
            return codigo


def _guardar_enlaces(regla, enlaces):
    """Sincroniza los 2 botones con link de la regla (crea, edita o da de baja).
    Editar la URL conserva el código y los clics del botón."""
    nuevos = {orden: (titulo, url) for orden, titulo, url in enlaces}
    for orden in (1, 2):
        actual = regla.enlaces.filter(orden=orden, status=True).first()
        if orden in nuevos:
            titulo, url = nuevos[orden]
            if actual:
                actual.titulo, actual.url_destino = titulo, url
                actual.save()
            else:
                EnlaceRastreado(regla=regla, codigo=_codigo_enlace(), titulo=titulo,
                                url_destino=url, orden=orden).save()
        elif actual:
            actual.status = False
            actual.save()


def _validar(regla, enlaces=()):
    if not (regla.lista_respuestas_publicas() or regla.mensaje_dm or regla.etiqueta_id):
        return 'La regla necesita al menos una acción: respuesta pública, DM o etiqueta.'
    if regla.mensaje_apertura and not regla.boton_apertura:
        return 'El mensaje de apertura necesita el texto del botón.'
    if regla.boton_apertura and not regla.mensaje_apertura:
        return 'El botón necesita un mensaje de apertura que lo acompañe.'
    if regla.mensaje_apertura and not regla.mensaje_dm:
        return 'Con mensaje de apertura, completa el Mensaje DM: es lo que se envía al tocar el botón.'
    if len(regla.mensaje_apertura) > 640:
        return 'El mensaje de apertura admite hasta 640 caracteres (límite de Meta).'
    if regla.disparar_por_dm and not regla.lista_keywords():
        return 'Para responder también por DM la regla necesita palabras clave.'
    if regla.exigir_seguir and regla.canal != 'instagram':
        return 'Exigir que sigan la cuenta solo está disponible en Instagram.'
    if regla.exigir_seguir and not regla.mensaje_dm:
        return 'Para exigir que sigan la cuenta, completa el Mensaje DM: es lo que reciben al seguirte.'
    if enlaces and not regla.mensaje_dm:
        return 'Los botones con link van dentro del Mensaje DM: complétalo.'
    if enlaces and len(regla.mensaje_dm) > 640:
        return 'Con botones con link, el Mensaje DM admite hasta 640 caracteres (límite de Meta).'
    if regla.mensaje_seguimiento and not (regla.usa_apertura() or regla.exigir_seguir):
        return ('El seguimiento necesita el DM con botón (o exigir que sigan): Meta solo deja '
                'volver a escribir cuando la persona tocó el botón.')
    if regla.mensaje_seguimiento and not 1 <= regla.minutos_seguimiento <= MAX_MINUTOS_SEGUIMIENTO:
        return 'El seguimiento debe salir entre 1 minuto y 23 horas después (ventana de 24h de Meta).'
    return ''


def reglasComentariosView(request, canal='instagram'):
    nombre_canal = NOMBRES_CANAL.get(canal, canal)
    data = {
        'titulo': f'Reglas de comentarios {nombre_canal}',
        'descripcion': 'Automatización comentario→DM: responde y convierte comentarios en conversaciones',
        'ruta': request.path,
        'canal': canal,
        'nombre_canal': nombre_canal,
    }
    addData(request, data)

    if request.method == 'POST':
        action = request.POST.get('action')
        try:
            with transaction.atomic():
                if action == 'add':
                    nombre = (request.POST.get('nombre') or '').strip()
                    if not nombre:
                        return JsonResponse({'error': True, 'message': 'Nombre obligatorio.'})
                    sesion = SesionWhatsApp.objects.filter(
                        pk=int(request.POST['sesion_id']), usuario=request.user, status=True,
                    ).first()
                    if not sesion:
                        return JsonResponse({'error': True, 'message': 'Sesión no encontrada.'})
                    regla = ReglaComentario(sesion=sesion, canal=canal)
                    _aplicar_campos(regla, request)
                    enlaces, error = _leer_enlaces(request)
                    error = error or _validar(regla, enlaces)
                    if error:
                        return JsonResponse({'error': True, 'message': error})
                    regla.save()
                    _guardar_enlaces(regla, enlaces)
                    log(f'Regla de comentarios {regla.nombre} creada', request, 'add', obj=regla.id)
                    return JsonResponse({'error': False, 'reload': True})

                if action == 'change':
                    regla = ReglaComentario.objects.get(
                        pk=int(request.POST['pk']), status=True, sesion__usuario=request.user,
                    )
                    _aplicar_campos(regla, request)
                    enlaces, error = _leer_enlaces(request)
                    error = error or _validar(regla, enlaces)
                    if error:
                        return JsonResponse({'error': True, 'message': error})
                    regla.save()
                    _guardar_enlaces(regla, enlaces)
                    return JsonResponse({'error': False, 'reload': True})

                if action == 'delete':
                    regla = ReglaComentario.objects.get(
                        pk=int(request.POST['id']), status=True, sesion__usuario=request.user,
                    )
                    regla.status = False
                    regla.save()
                    return JsonResponse({'error': False})

                if action == 'toggle_activa':
                    regla = ReglaComentario.objects.get(
                        pk=int(request.POST['id']), status=True, sesion__usuario=request.user,
                    )
                    regla.activa = not regla.activa
                    regla.save()
                    return JsonResponse({'error': False, 'activa': regla.activa})

                if action == 'cargar_base':
                    sesion = SesionWhatsApp.objects.filter(
                        pk=int(request.POST['sesion_id']), usuario=request.user, status=True,
                    ).first()
                    if not sesion:
                        return JsonResponse({'error': True, 'message': 'Sesión no encontrada.'})

                    from .reglas_comentarios_base import crear_reglas_base
                    creadas, salteadas = crear_reglas_base(sesion, canal, request)
                    log(f'Reglas base de comentarios cargadas en {sesion.nombre}',
                        request, 'add', obj=sesion.id)

                    if creadas and salteadas:
                        mensaje = (f'{creadas} regla(s) creada(s). Las otras {salteadas} ya '
                                   f'existían y se dejaron como estaban.')
                    elif creadas:
                        mensaje = (f'{creadas} reglas listas. Editá los textos para que suenen '
                                   f'a tu negocio.')
                    else:
                        mensaje = 'Esta sesión ya tiene todas las reglas base cargadas.'
                    return JsonResponse({'error': False, 'message': mensaje, 'reload': True})

        except ReglaComentario.DoesNotExist:
            return JsonResponse({'error': True, 'message': 'Regla no encontrada.'})
        except Exception as ex:
            return JsonResponse({'error': True, 'message': f'Error: {ex}'})

    criterio = (request.GET.get('criterio') or '').strip()
    qs = ReglaComentario.objects.filter(
        status=True, canal=canal, sesion__usuario=request.user,
    ).select_related('sesion', 'etiqueta').prefetch_related('enlaces').annotate(
        total_clics=Coalesce(Subquery(
            EnlaceRastreado.objects.filter(regla=OuterRef('pk'), status=True)
            .values('regla').annotate(t=Sum('clics')).values('t'),
            output_field=IntegerField()), 0),
        total_dms=Coalesce(Subquery(
            ComentarioSocial.objects.filter(regla=OuterRef('pk'), dm_enviado=True)
            .values('regla').annotate(t=Count('id')).values('t'),
            output_field=IntegerField()), 0),
        total_ia=Coalesce(Subquery(
            ComentarioSocial.objects.filter(regla=OuterRef('pk'), via_regla='ia')
            .values('regla').annotate(t=Count('id')).values('t'),
            output_field=IntegerField()), 0),
    )
    url_vars = ''
    if criterio:
        qs = qs.filter(Q(nombre__icontains=criterio) | Q(keywords__icontains=criterio))
        data['criterio'] = criterio
        url_vars += f'&criterio={criterio}'
    listado = qs.order_by('sesion', 'orden', 'id')
    data['list_count'] = listado.count()
    data['url_vars'] = url_vars
    data['sesiones'] = SesionWhatsApp.objects.filter(
        usuario=request.user, status=True,
        proveedor=PROVEEDOR_POR_CANAL.get(canal, canal),
    ).order_by('nombre')
    data['etiquetas_disponibles'] = EtiquetaContacto.objects.filter(
        status=True, usuario_creacion=request.user,
    ).order_by('nombre')
    paginador(request, listado, 50, data, url_vars)
    return render(request, 'whatsapp/reglas_comentarios/listado.html', data)
