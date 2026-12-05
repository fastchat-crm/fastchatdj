"""Reglas comentario→DM — CRUD por canal (Instagram y Facebook hoy, TikTok cuando se apruebe)."""
import os
import secrets

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, URLValidator
from django.db import transaction
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import addData, paginador, secure_module, log
from . import asistente_reglas as asistente
from .models import (
    PROVEEDOR_POR_CANAL,
    ComentarioSocial,
    EnlaceRastreado,
    EtiquetaContacto,
    ReglaComentario,
    SesionWhatsApp,
)

MAX_MINUTOS_SEGUIMIENTO = 23 * 60
MAX_TARJETA = 80
TEXTO_ACEPTACION = 'Antes de activar, revisa «esto es lo que pasará» y acéptalo.'
MAX_BYTES_IMAGEN = 3000 * 1024
EXTENSIONES_POR_FORMATO = {'JPEG': ('jpg', 'jpeg'), 'PNG': ('png',)}
TEXTO_IMAGEN = 'La imagen debe ser JPG o PNG de hasta 3 MB.'

NOMBRES_CANAL = {'instagram': 'Instagram', 'facebook': 'Facebook', 'tiktok': 'TikTok'}


def _aplicar_campos(regla, request):
    regla.nombre = (request.POST.get('nombre') or regla.nombre).strip()[:120]
    regla.keywords = (request.POST.get('keywords') or '').strip()
    regla.media_id = (request.POST.get('media_id') or '').strip()
    regla.respuesta_publica = (request.POST.get('respuesta_publica') or '').strip()
    regla.respuestas_publicas_extra = (request.POST.get('respuestas_publicas_extra') or '').strip()
    regla.mensaje_dm = (request.POST.get('mensaje_dm') or '').strip()
    regla.mensaje_apertura = (request.POST.get('mensaje_apertura') or '').strip()
    regla.boton_apertura = (request.POST.get('boton_apertura') or '').strip()[:20]
    regla.disparar_por_dm = request.POST.get('disparar_por_dm') == 'on'
    regla.disparar_por_mencion = request.POST.get('disparar_por_mencion') == 'on'
    regla.tarjeta_titulo = (request.POST.get('tarjeta_titulo') or '').strip()
    regla.tarjeta_subtitulo = (request.POST.get('tarjeta_subtitulo') or '').strip()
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


def _leer_imagen(request):
    """Imagen de la tarjeta subida → `(archivo o None, error)`. JPG o PNG real y de hasta 3 MB."""
    archivo = request.FILES.get('tarjeta_imagen')
    if not archivo:
        return None, ''
    try:
        FileExtensionValidator(['jpg', 'jpeg', 'png'])(archivo)
        if archivo.size > MAX_BYTES_IMAGEN:
            raise ValidationError(TEXTO_IMAGEN)
        forms.ImageField().clean(archivo)
        formato = getattr(getattr(archivo, 'image', None), 'format', '')
        extension = os.path.splitext(archivo.name or '')[1].lstrip('.').lower()
        if extension not in EXTENSIONES_POR_FORMATO.get(formato, ()):
            raise ValidationError(TEXTO_IMAGEN)
    except ValidationError:
        return None, TEXTO_IMAGEN
    archivo.seek(0)
    return archivo, ''


def _aplicar_imagen(regla, request, archivo):
    """Guarda la imagen nueva (borrando la anterior) o la quita si se pidió. Va después de validar todo."""
    if archivo:
        if regla.tarjeta_imagen:
            regla.tarjeta_imagen.delete(save=False)
        regla.tarjeta_imagen = archivo
    elif request.POST.get('quitar_imagen') == 'on' and regla.tarjeta_imagen:
        regla.tarjeta_imagen.delete(save=False)
        regla.tarjeta_imagen = ''


def _leer_enlaces(request):
    """Botones con link del formulario → `([(orden, titulo, url)], error)`."""
    enlaces = []
    validar_url = URLValidator(schemes=['https'])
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


def _validar(regla, enlaces=(), historias=frozenset(), con_imagen=False):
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
    ligada_a_historia = bool(regla.media_id) and regla.media_id in historias
    if regla.disparar_por_dm and not regla.lista_keywords() and not ligada_a_historia:
        return 'Para responder también por DM la regla necesita palabras clave.'
    if regla.disparar_por_mencion and regla.canal != 'instagram':
        return 'Responder a las menciones en historias solo está disponible en Instagram.'
    if regla.disparar_por_mencion and not regla.mensaje_dm:
        return 'Para responder a las menciones, completa el Mensaje DM.'
    if len(regla.tarjeta_titulo) > MAX_TARJETA or len(regla.tarjeta_subtitulo) > MAX_TARJETA:
        return f'El título y el subtítulo de la tarjeta admiten hasta {MAX_TARJETA} caracteres.'
    if (regla.tarjeta_subtitulo or regla.tarjeta_imagen or con_imagen) and not regla.tarjeta_titulo:
        return 'La tarjeta necesita un título.'
    if regla.tarjeta_titulo and not regla.mensaje_dm:
        return 'Con tarjeta, completa el Mensaje DM: se envía si Meta no acepta la tarjeta.'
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


def _sin_aceptacion(request):
    """Texto de error si falta la aceptación de «esto es lo que pasará»; '' si la hay. Se exige en el servidor."""
    return '' if request.POST.get('acepto') in ('1', 'on') else TEXTO_ACEPTACION


def _cuenta_propia(request, canal, valor):
    try:
        pk = int(valor)
    except (TypeError, ValueError):
        return None
    return SesionWhatsApp.objects.filter(
        pk=pk, usuario=request.user, status=True, proveedor=PROVEEDOR_POR_CANAL.get(canal, canal),
    ).only('id', 'nombre', 'proveedor', 'session_id', 'usuario_id').first()


def _publicaciones_asistente(request, canal):
    cuenta = _cuenta_propia(request, canal, request.GET.get('sesion_id')) if canal in asistente.CANALES else None
    if not cuenta:
        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
    publicaciones, error = asistente.publicaciones_de_cuenta(request.user, cuenta)
    historias = asistente.historias_vigentes(cuenta)
    if error:
        return JsonResponse({'error': True, 'message': error, 'historias': historias})
    return JsonResponse({'error': False, 'publicaciones': publicaciones, 'historias': historias})


def _datos_asistente(request, canal, sesiones):
    if canal not in asistente.CANALES:
        return None
    pedida = next((s for s in sesiones if str(s.pk) == (request.GET.get('cuenta') or '')), None)
    return {
        'plantillas': asistente.plantillas(canal),
        'limites': asistente.LIMITES_META,
        'canal': canal,
        'cuentas': [{'id': s.pk, 'nombre': s.nombre or s.session_id} for s in sesiones],
        'abrir': request.GET.get('asistente') == '1' and bool(sesiones),
        'cuenta': pedida.pk if pedida else None,
        'publicacion': asistente.publicacion_valida(request.GET.get('publicacion')),
        'url': request.path,
    }


def reglasComentariosView(request, canal='instagram'):
    if request.method == 'GET' and request.GET.get('action') == 'publicaciones':
        return _publicaciones_asistente(request, canal)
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
                        proveedor=PROVEEDOR_POR_CANAL.get(canal, canal),
                    ).first()
                    if not sesion:
                        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
                    regla = ReglaComentario(sesion=sesion, canal=canal)
                    _aplicar_campos(regla, request)
                    archivo, error = _leer_imagen(request)
                    enlaces, error_enlaces = _leer_enlaces(request)
                    error = error or error_enlaces
                    historias = asistente.ids_de_historias(sesion) if canal == 'instagram' else frozenset()
                    if request.POST.get('asistente') == '1' and canal in asistente.CANALES:
                        regla.orden = (asistente.ORDEN_PUBLICACION if regla.media_id and regla.media_id != asistente.MEDIA_SOLO_MENCION
                                       else asistente.ORDEN_TODAS)
                        if regla.media_id in historias:
                            regla.disparar_por_dm = True
                        if regla.media_id == asistente.MEDIA_SOLO_MENCION:
                            regla.disparar_por_mencion = True
                        error = error or asistente.validar(regla, enlaces, historias)
                    error = error or _validar(regla, enlaces, historias, bool(archivo))
                    if not error and regla.activa:
                        error = _sin_aceptacion(request)
                    if error:
                        return JsonResponse({'error': True, 'message': error})
                    _aplicar_imagen(regla, request, archivo)
                    regla.save()
                    _guardar_enlaces(regla, enlaces)
                    log(f'Regla de comentarios {regla.nombre} creada', request, 'add', obj=regla.id)
                    return JsonResponse({'error': False, 'reload': True})

                if action == 'change':
                    regla = ReglaComentario.objects.get(
                        pk=int(request.POST['pk']), status=True, sesion__usuario=request.user, canal=canal,
                    )
                    estaba_activa = regla.activa
                    _aplicar_campos(regla, request)
                    archivo, error = _leer_imagen(request)
                    enlaces, error_enlaces = _leer_enlaces(request)
                    error = error or error_enlaces
                    historias = asistente.ids_de_historias(regla.sesion) if canal == 'instagram' else frozenset()
                    error = error or _validar(regla, enlaces, historias, bool(archivo))
                    if not error and regla.activa and not estaba_activa:
                        error = _sin_aceptacion(request)
                    if error:
                        return JsonResponse({'error': True, 'message': error})
                    _aplicar_imagen(regla, request, archivo)
                    regla.save()
                    _guardar_enlaces(regla, enlaces)
                    return JsonResponse({'error': False, 'reload': True})

                if action == 'delete':
                    regla = ReglaComentario.objects.get(
                        pk=int(request.POST['id']), status=True, sesion__usuario=request.user, canal=canal,
                    )
                    regla.status = False
                    regla.save()
                    return JsonResponse({'error': False})

                if action == 'toggle_activa':
                    regla = ReglaComentario.objects.get(
                        pk=int(request.POST['id']), status=True, sesion__usuario=request.user, canal=canal,
                    )
                    if not regla.activa and _sin_aceptacion(request):
                        return JsonResponse({'error': True, 'message': TEXTO_ACEPTACION})
                    regla.activa = not regla.activa
                    regla.save()
                    return JsonResponse({'error': False, 'activa': regla.activa})

                if action == 'cargar_base':
                    sesion = SesionWhatsApp.objects.filter(
                        pk=int(request.POST['sesion_id']), usuario=request.user, status=True,
                        proveedor=PROVEEDOR_POR_CANAL.get(canal, canal),
                    ).first()
                    if not sesion:
                        return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})

                    if _sin_aceptacion(request):
                        return JsonResponse({'error': True, 'message': TEXTO_ACEPTACION})
                    from .reglas_comentarios_base import crear_reglas_base
                    creadas, salteadas = crear_reglas_base(sesion, canal, request)
                    log(f'Reglas base de comentarios cargadas en {sesion.nombre}',
                        request, 'add', obj=sesion.id)

                    if creadas and salteadas:
                        mensaje = (f'{creadas} regla(s) creada(s). Las otras {salteadas} ya '
                                   f'existían y se dejaron como estaban.')
                    elif creadas:
                        mensaje = (f'{creadas} reglas listas. Edita los textos para que suenen '
                                   f'a tu negocio.')
                    else:
                        mensaje = 'Esta cuenta ya tiene todas las reglas base cargadas.'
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
        qs = qs.filter(Q(nombre__icontains=criterio) | Q(keywords__icontains=criterio) | Q(media_id=criterio))
        data['criterio'] = criterio
        url_vars += f'&criterio={criterio}'
    listado = qs.order_by('sesion', 'orden', 'id')
    data['list_count'] = listado.count()
    data['url_vars'] = url_vars
    data['sesiones'] = SesionWhatsApp.objects.filter(
        usuario=request.user, status=True,
        proveedor=PROVEEDOR_POR_CANAL.get(canal, canal),
    ).order_by('nombre')
    data['datos_asistente'] = _datos_asistente(request, canal, list(data['sesiones']))
    data['etiquetas_disponibles'] = EtiquetaContacto.objects.filter(
        status=True, usuario_creacion=request.user,
    ).order_by('nombre')
    paginador(request, listado, 50, data, url_vars)
    return render(request, 'whatsapp/reglas_comentarios/listado.html', data)
