"""Acciones de las pestañas "Uso y costos", "Consumo por usuario" y "Alertas de consumo" del Centro de IA.

Solo las atiende un administrador de la plataforma (además del permiso de la pantalla) y todas llegan por el
POST con CSRF de `centro_ia_view`. Documentación: .ai/docs/centro_ia_uso_alertas.md.
"""
import csv
from datetime import datetime

from django.db.models import Q, Sum
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string

from core.funciones import log
from crm import claves_defecto, consumo_usuarios, trazas_consumo, uso_ia
from seguridad.perfiles import GRUPO_ADMINISTRACION, es_administrador_plataforma

TOPE_UMBRAL = 2_147_483_647
LIMITE_CLAVES_ALERTA = 200


def _rechazo():
    return JsonResponse({'error': True, 'message': 'Esta acción es solo del administrador de la plataforma.'}, status=403)


def uso_costos(request):
    """Acciones de la pestaña: `uso_costos` (todo el período), `uso_vivo` (la franja «Hoy en vivo», cada
    `uso_ia.REFRESCO_SEG` s), `uso_llamadas` (otra página de «Llamadas y trazas») y `traza_consumo` (lo que se envió y
    respondió en una llamada)."""
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    action = request.POST.get('action')
    if action == 'uso_vivo':
        html = render_to_string('crm/centro_ia/_uso_vivo.html', {'v': uso_ia.en_vivo()})
        return JsonResponse({'error': False, 'html': html})
    if action == 'traza_consumo':
        texto = (request.POST.get('id') or '').strip()
        traza = trazas_consumo.detalle(int(texto)) if texto.isascii() and texto.isdigit() and len(texto) <= 18 else None
        if traza is None:
            return JsonResponse({'error': True, 'message': 'No se encontró esa llamada.'})
        return JsonResponse({'error': False, 'html': render_to_string('crm/centro_ia/_traza_consumo.html', {'t': traza})})
    if action == 'uso_llamadas':
        datos = uso_ia.llamadas(uso_ia.leer_periodo(request.POST), request.POST.get('pagina'))
        return JsonResponse({'error': False, 'html': render_to_string('crm/centro_ia/_uso_llamadas.html', {
            'filas': datos['pagina'].object_list, 'paginacion': datos})})
    resumen = uso_ia.resumen_uso(uso_ia.leer_periodo(request.POST))
    html = render_to_string('crm/centro_ia/_uso_costos.html', {'u': resumen, 'v': uso_ia.en_vivo()})
    periodo = resumen['periodo']
    return JsonResponse({'error': False, 'html': html, 'serie': resumen['serie'], 'por_hora': resumen['por_hora'],
                         'periodo': periodo['periodo'], 'desde': periodo['desde'].isoformat(),
                         'hasta': periodo['hasta'].isoformat(), 'refresco_seg': uso_ia.REFRESCO_SEG})


def consumo_por_usuario(request):
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    datos = consumo_usuarios.resumen(consumo_usuarios.leer_filtros(request.POST))
    html = render_to_string('crm/centro_ia/_consumo_usuarios.html', {'c': datos}, request=request)
    return JsonResponse({'error': False, 'html': html})


def consumo_por_usuario_vivo(request):
    """Refresco en vivo (cada `REFRESCO_SEG` s mientras la pestaña está visible): solo los resultados, sin el
    formulario de filtros, para no pisar lo que el usuario está escribiendo."""
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    datos = consumo_usuarios.resultados(consumo_usuarios.leer_filtros(request.POST))
    html = render_to_string('crm/centro_ia/_consumo_usuarios_resultados.html', {'c': datos})
    return JsonResponse({'error': False, 'html': html, 'total': datos['total'], 'hoy': datos['hoy']['total'],
                         'incluye_hoy': datos['filtros']['incluye_hoy']})


def _celda_csv(valor):
    texto = str(valor)
    return "'" + texto if texto[:1] in ('=', '+', '-', '@', '\t', '\r') else texto


def consumo_por_usuario_csv(request):
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    filtros = consumo_usuarios.leer_filtros(request.POST)
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    respuesta['Content-Disposition'] = (
        f'attachment; filename="consumo_ia_{filtros["desde"]:%Y%m%d}_{filtros["hasta"]:%Y%m%d}.csv"')
    respuesta.write('\ufeff')
    escritor = csv.writer(respuesta)
    for fila in consumo_usuarios.filas_csv(filtros):
        escritor.writerow([_celda_csv(v) for v in fila])
    log(f'Exportó el consumo de IA por usuario del {filtros["desde"]} al {filtros["hasta"]}', request, 'add')
    return respuesta


def destinatarios_posibles():
    from autenticacion.models import Usuario
    return list(Usuario.objects.filter(status=True, is_active=True).filter(
        Q(is_superuser=True) | Q(groups__name=GRUPO_ADMINISTRACION)).distinct().order_by('first_name', 'username')
        .values('id', 'first_name', 'last_name', 'username'))


def contexto_alertas():
    from crm.models import ApiKeyIA, ConsumoTokenIA
    ahora = datetime.now()
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    inicio_mes = hoy.replace(day=1)
    claves = list(ApiKeyIA.objects.filter(status=True).select_related('alerta_consumo').prefetch_related(
        'alerta_consumo__notificar_a').order_by('proveedor', 'id')[:LIMITE_CLAVES_ALERTA])
    ids = [c.id for c in claves]
    del_mes = dict(ConsumoTokenIA.objects.filter(apikey_id__in=ids, fecha__gte=inicio_mes)
                   .values_list('apikey_id').annotate(t=Sum('tokens_total')))
    de_hoy = dict(ConsumoTokenIA.objects.filter(apikey_id__in=ids, fecha__gte=hoy)
                  .values_list('apikey_id').annotate(t=Sum('tokens_total')))
    filas = []
    for clave in claves:
        alerta = getattr(clave, 'alerta_consumo', None)
        avisar = {u.id for u in alerta.notificar_a.all()} if alerta else set()
        filas.append({
            'id': clave.id, 'nombre': claves_defecto.nombre_visible(clave),
            'proveedor': clave.get_proveedor_display(), 'modelo': clave.modelo,
            'diario': alerta.umbral_diario if alerta else 0, 'mensual': alerta.umbral_mensual if alerta else 0,
            'avisar': avisar, 'consumo_hoy': de_hoy.get(clave.id, 0), 'consumo_mes': del_mes.get(clave.id, 0),
            'aviso_diario': alerta.ultimo_aviso_diario if alerta else None,
            'aviso_mensual': alerta.ultimo_aviso_mensual if alerta else None,
        })
    return {'alertas_claves': filas, 'alertas_destinatarios': destinatarios_posibles()}


def _entero(valor, etiqueta):
    texto = (valor or '').strip() or '0'
    if not (texto.isascii() and texto.isdigit()):
        raise ValueError(f'{etiqueta}: escribe un número entero de 0 en adelante.')
    numero = int(texto)
    if numero > TOPE_UMBRAL:
        raise ValueError(f'{etiqueta}: el valor máximo es {TOPE_UMBRAL:,}.'.replace(',', '.'))
    return numero


def guardar_alerta(request):
    from crm.models import AlertaConsumoIA, ApiKeyIA
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    clave_id = (request.POST.get('apikey') or '').strip()
    clave = ApiKeyIA.objects.filter(pk=int(clave_id), status=True).first() if clave_id.isascii() and clave_id.isdigit() and len(clave_id) <= 18 else None
    if clave is None:
        return JsonResponse({'error': True, 'message': 'No se encontró la clave.'})
    try:
        diario = _entero(request.POST.get('umbral_diario'), 'Umbral diario')
        mensual = _entero(request.POST.get('umbral_mensual'), 'Umbral mensual')
    except ValueError as ex:
        return JsonResponse({'error': True, 'message': str(ex)})
    if diario and mensual and mensual < diario:
        return JsonResponse({'error': True, 'message': 'El umbral mensual no puede ser menor que el diario.'})
    validos = {u['id'] for u in destinatarios_posibles()}
    pedidos = set()
    for valor in request.POST.getlist('notificar_a'):
        if not (valor.isascii() and valor.isdigit() and int(valor) in validos):
            return JsonResponse({'error': True, 'message': 'Uno de los destinatarios no es válido.'})
        pedidos.add(int(valor))
    if (diario or mensual) and not pedidos:
        return JsonResponse({'error': True, 'message': 'Elige a quién avisar: sin destinatarios no se envía nada.'})
    alerta, _ = AlertaConsumoIA.objects.get_or_create(apikey=clave)
    alerta.umbral_diario, alerta.umbral_mensual = diario, mensual
    alerta.save(update_fields=['umbral_diario', 'umbral_mensual'])
    alerta.notificar_a.set(pedidos)
    log(f'Umbrales de consumo de la clave {claves_defecto.nombre_visible(clave)}: diario {diario}, mensual {mensual}, '
        f'{len(pedidos)} destinatario(s)', request, 'change', obj=clave.id)
    return JsonResponse({'error': False, 'message': 'Alerta guardada.'})
