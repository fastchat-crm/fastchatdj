"""Estado y lanzamiento de la importación del historial de publicaciones de una cuenta (barra de avance y botón "Traer
historial" de `whatsapp/historial/_historial_cuenta.html`). Diseño: .ai/docs/historial_publicaciones.md.

- GET  /whatsapp/historial-publicaciones/<id>/        JSON con la última importación de la cuenta, si se puede lanzar y
  `fechas` (hoy, atajos y "Esto es lo que pasará"); con `?desde=AAAA-MM-DD&hasta=AAAA-MM-DD`, lo que pasará con esas
  fechas o el motivo por el que no sirven.
- POST /whatsapp/historial-publicaciones/<id>/traer/  encola una importación entre `desde` y `hasta` (obligatorias,
  validadas aquí: `historial.validar_fechas`).
- GET  /whatsapp/historial-publicaciones/             resumen para Publicaciones: la última importación de cada cuenta
  del equipo que está activa o terminó (bien o con error) en las últimas `HORAS_RESUMEN` horas
  (`_historial_resumen.html`); `cerrable` dice si la persona la puede cerrar (las activas no).

Alcance: la cuenta debe ser del equipo del usuario (dueño o miembro activo: `permisos_sesion.sesiones_del_usuario`);
si no, 404 igual que si no existiera. Lanzar es solo del dueño o un supervisor de la cuenta
(`cuentas_oauth.puede_administrar`): un invitado (asesor) ve el avance y recibe 403 al lanzar. Las respuestas no llevan
tokens ni respuestas crudas de las redes.
"""
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from core.funciones import log

from . import historial_publicaciones as historial

QUE_ENTREGA = {
    'instagram': 'Instagram entrega solo sus 10.000 publicaciones más recientes: si la cuenta tiene más, las más '
                 'antiguas no llegan.',
    'facebook': 'Facebook entrega unas 600 publicaciones por año del muro de la página: si hubo más, alguna puede '
                'faltar.',
    'tiktok': 'TikTok entrega solo los videos públicos: los privados o solo para amigos no llegan.',
    'youtube': 'YouTube entrega los videos de la lista de subidas del canal.',
    'linkedin': 'LinkedIn entrega las publicaciones de la página; no documenta un tope.',
}
METRICAS_SERIE_TEXTO = {
    'instagram': 'alcance',
    'facebook': 'vistas, alcance, interacciones y seguidores nuevos',
    'linkedin': 'impresiones, alcance, clics, reacciones, comentarios, compartidos y seguidores nuevos',
}
SIN_FILTRO_DE_FECHA = ('youtube', 'linkedin')
HORAS_RESUMEN = 24
AVISO_HASTA_INSTAGRAM = ('Se le pide a Instagram que empiece en la fecha hasta; si Meta no lo respeta, se leen también '
                         'las publicaciones más nuevas, sin guardarlas, y tarda un poco más.')


def _cuenta(usuario, sesion_id):
    from .models import SesionWhatsApp
    from .permisos_sesion import sesiones_del_usuario
    return (SesionWhatsApp.objects.filter(pk=sesion_id, status=True, pk__in=sesiones_del_usuario(usuario))
            .select_related('usuario').first())


def nombre_con_red(sesion):
    """'Instagram @cuenta': título del modal "Traer historial" y nombre en los «Cerrar» de la franja."""
    red = historial.NOMBRE_RED.get(historial.REDES.get(sesion.proveedor), '')
    return f'{red} {historial.nombre_cuenta(sesion)}'.strip()


def _puede_lanzar(usuario, sesion):
    from .cuentas_oauth import puede_administrar
    return puede_administrar(usuario, sesion)


def _paso_serie(red, desde, hasta, hoy):
    """Qué cifras diarias de la cuenta se guardan en ese rango: lo que la red da hacia atrás (`historial.SERIES`)."""
    nombre = historial.NOMBRE_RED[red]
    if red not in historial.SERIES:
        return historial.MOTIVO_SIN_SERIE.get(red, '')
    primero = max(desde, hoy - timedelta(days=historial.SERIES[red]['atras']))
    ultimo = min(hasta, hoy - timedelta(days=1))
    if primero > ultimo:
        return historial.motivo_serie_fuera(red, desde, hoy)
    paso = (f'Después se guardan las cifras diarias de la cuenta ({METRICAS_SERIE_TEXTO[red]}) '
            f'{historial.texto_fechas(primero, ultimo)}.')
    if primero > desde:
        paso += f' {nombre} solo las da de {historial.SERIES[red]["cuanto"]}.'
    return paso


def que_pasara(sesion, desde, hasta, hoy=None):
    """"Esto es lo que pasará" con las fechas elegidas (días ya validados), en español y sin prometer de más."""
    hoy = hoy or historial.hoy()
    red = historial.REDES.get(sesion.proveedor)
    nombre = historial.NOMBRE_RED.get(red, '')
    pasos = [f'Se traerán las publicaciones de {nombre} {historial.nombre_cuenta(sesion)} publicadas '
             f'{historial.texto_fechas(desde, hasta)}, con su texto, fecha y hora, enlace, miniatura y cifras de hoy '
             f'(no las que tenían en aquel momento).']
    if red in QUE_ENTREGA:
        pasos.append(QUE_ENTREGA[red])
    if red == 'instagram' and hasta < hoy:
        pasos.append(AVISO_HASTA_INSTAGRAM)
    if red in SIN_FILTRO_DE_FECHA and hasta < hoy:
        pasos.append(f'{nombre} no permite pedir por fechas: para llegar a ellas se leen también las publicaciones más '
                     f'nuevas, sin guardarlas, y tarda un poco más.')
    serie = _paso_serie(red, desde, hasta, hoy) if red else ''
    if serie:
        pasos.append(serie)
    pasos += ['Corre en segundo plano, por tandas pequeñas: puedes cerrar esta pantalla.',
              'Las publicaciones que ya estaban guardadas se actualizan, no se duplican.',
              'No se publica, borra ni cambia nada en la red.']
    if red == 'youtube':
        pasos.append('Usa como máximo la mitad de la cuota diaria de YouTube; si llega, sigue al día siguiente.')
    return pasos


def _fechas(sesion, desde_texto=None, hasta_texto=None):
    """Lo que necesita el formulario: hoy, el mínimo, los atajos, las fechas (las pedidas o el atajo por defecto) y
    "Esto es lo que pasará" con ellas, o el motivo por el que no sirven."""
    hoy = historial.hoy()
    atajos = historial.atajos(hoy)
    if desde_texto is None and hasta_texto is None:
        defecto = next(a for a in atajos if a['valor'] == historial.ATAJO_POR_DEFECTO)
        desde_texto, hasta_texto = defecto['desde'], defecto['hasta']
    desde, hasta, motivo = historial.validar_fechas(desde_texto, hasta_texto, hoy)
    return {'hoy': hoy.isoformat(), 'minimo': historial.FECHA_MINIMA.isoformat(),
            'maximo_anios': historial.ANIOS_MAXIMOS_RANGO, 'atajos': atajos,
            'desde': str(desde_texto or ''), 'hasta': str(hasta_texto or ''), 'error': motivo,
            'que_pasara': [] if motivo else que_pasara(sesion, desde, hasta, hoy)}


def _respuesta(usuario, sesion, desde_texto=None, hasta_texto=None):
    from .models import ImportacionHistorial
    trabajo = ImportacionHistorial.objects.filter(sesion=sesion, status=True).select_related('sesion').order_by('-id').first()
    return {'error': False, 'importable': historial.importable(sesion), 'cuenta': nombre_con_red(sesion),
            'puede_lanzar': _puede_lanzar(usuario, sesion) and historial.importable(sesion),
            'importacion': historial.avance_guardado(trabajo) if trabajo is not None else None,
            'fechas': _fechas(sesion, desde_texto, hasta_texto)}


@login_required
@require_GET
def estado(request, sesion_id):
    sesion = _cuenta(request.user, sesion_id)
    if sesion is None:
        return JsonResponse({'error': True, 'message': 'No encontramos esa cuenta.'}, status=404)
    if 'desde' in request.GET or 'hasta' in request.GET:
        return JsonResponse(_respuesta(request.user, sesion, request.GET.get('desde', ''), request.GET.get('hasta', '')))
    return JsonResponse(_respuesta(request.user, sesion))


@login_required
@require_GET
def resumen(request):
    from django.db.models import Q
    from .models import ImportacionHistorial
    from .permisos_sesion import sesiones_del_usuario
    desde = historial.ahora() - timedelta(hours=HORAS_RESUMEN)
    ultimas = {}
    for trabajo in (ImportacionHistorial.objects.filter(status=True, sesion__status=True,
                                                        sesion_id__in=sesiones_del_usuario(request.user))
                    .filter(Q(estado__in=historial.ACTIVOS) | Q(terminada_en__gte=desde))
                    .select_related('sesion').order_by('sesion_id', '-id')):
        ultimas.setdefault(trabajo.sesion_id, trabajo)
    return JsonResponse({'error': False, 'importaciones': [
        {**historial.avance_guardado(t), 'cerrable': t.estado not in historial.ACTIVOS, 'cuenta': nombre_con_red(t.sesion)}
        for t in ultimas.values()]})


@login_required
@require_POST
def traer(request, sesion_id):
    sesion = _cuenta(request.user, sesion_id)
    if sesion is None:
        return JsonResponse({'error': True, 'message': 'No encontramos esa cuenta.'}, status=404)
    if not _puede_lanzar(request.user, sesion):
        return JsonResponse({'error': True, 'message': 'Solo el dueño o un supervisor de la cuenta puede traer el historial.'},
                            status=403)
    desde, hasta, motivo = historial.validar_fechas(request.POST.get('desde'), request.POST.get('hasta'))
    if motivo:
        return JsonResponse({'error': True, 'message': motivo}, status=400)
    if not historial.importable(sesion):
        return JsonResponse({'error': True, 'message': 'Esta cuenta no tiene publicaciones que traer.'}, status=400)
    trabajo, creada = historial.encolar(sesion, historial.RANGO_FECHAS, usuario=request.user, desde=desde, hasta=hasta)
    if not creada:
        return JsonResponse({**_respuesta(request.user, sesion), 'error': True, 'message': historial.MOTIVO_EN_CURSO},
                            status=409)
    log(f'Historial de publicaciones pedido ({historial.texto_fechas(desde, hasta)}) para la cuenta {sesion.id}',
        request, 'add', obj=sesion.id)
    return JsonResponse({**_respuesta(request.user, sesion), 'message': 'Listo: la importación quedó en cola.'})
