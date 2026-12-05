"""Consola del Constructor con IA: pestaña "Constructor con IA" de Configurar IA › Parámetros y límites (solo el
Administrador de la plataforma). Lote C1b.

Elige la clave del constructor (por defecto, la de uso general), los topes por cliente al mes (preparaciones completas y
cambios de parte) y el tope global del constructor en tokens al mes, y muestra el uso del mes por cliente con tokens y
costo. Todo se guarda en `ParametroSistema` (las claves de `crm/constructor/generar.py`), sin migración. Ver
.ai/docs/constructor_ia.md.
"""
import logging
from collections import defaultdict

from django.db import transaction
from django.db.models import Q, Sum
from django.http import JsonResponse

from core.funciones import log
from crm.constructor import generar

logger = logging.getLogger(__name__)

ACCIONES = ('constructor_guardar',)
MAX_CUPO = 1000
MAX_TOKENS = 10 ** 12
ETIQUETAS = {
    generar.PARAM_CLAVE: 'Constructor con IA: clave',
    generar.PARAM_PREPARACIONES: 'Constructor con IA: preparaciones completas por cliente al mes',
    generar.PARAM_CAMBIOS: 'Constructor con IA: cambios de parte por cliente al mes',
    generar.PARAM_TOPE_GLOBAL: 'Constructor con IA: tope global de tokens al mes',
}


def claves_disponibles():
    """[(clave, etiqueta)] de las claves globales de chat que puede usar el constructor. Nunca la clave en sí."""
    from crm import claves_defecto
    from crm.models import ApiKeyIA
    globales = (ApiKeyIA.objects.filter(status=True, estado=True, es_global=True, perfil__isnull=True)
                .order_by('proveedor', '-id')[:claves_defecto.LIMITE_CLAVES])
    return [(clave, claves_defecto.describir(clave)['etiqueta']) for clave in globales
            if not claves_defecto.problema(clave, claves_defecto.GENERAL)]


def uso_del_mes(ahora=None):
    """Uso del constructor en el mes por cliente: preparaciones y cambios de parte con IA, tokens y costo en USD."""
    from crm import claves_defecto, costos_ia
    from crm.models import ConsumoTokenIA, PaqueteConstructor, PerfilNegocioIA
    inicio = generar._inicio_mes(ahora)
    filas = defaultdict(lambda: {'preparaciones': 0, 'cambios': 0, 'tokens': 0, 'costo': 0.0})
    consumos = (ConsumoTokenIA.objects.filter(origen=generar.ORIGEN, fecha__gte=inicio)
                .values('perfil_id', 'modelo')
                .annotate(entrada=Sum('tokens_entrada'), salida=Sum('tokens_salida'), total=Sum('tokens_total')))
    for consumo in consumos:
        fila = filas[consumo['perfil_id']]
        fila['tokens'] += consumo['total'] or 0
        fila['costo'] += costos_ia.costo_usd(consumo['modelo'] or '', consumo['entrada'] or 0, consumo['salida'] or 0)
    for perfil_id, entrada in (PaqueteConstructor.objects
                               .filter(Q(fecha_registro__gte=inicio) | Q(fecha_modificacion__gte=inicio))
                               .values_list('perfil_id', 'entrada')):
        for uso in (entrada or {}).get('uso') or []:
            if str(uso.get('fecha', '')) >= inicio.isoformat():
                clave = {'preparacion': 'preparaciones', 'cambio': 'cambios'}.get(uso.get('tipo'))
                if clave:
                    filas[perfil_id][clave] += 1
    perfiles = PerfilNegocioIA.objects.select_related('usuario').in_bulk([p for p in filas if p])
    resultado = [dict(fila, cliente=claves_defecto.nombre_cliente(perfiles[perfil_id]) if perfil_id in perfiles
                      else 'Sin cliente') for perfil_id, fila in filas.items()]
    resultado.sort(key=lambda fila: (-fila['tokens'], fila['cliente']))
    return {'filas': resultado, 'tokens': sum(f['tokens'] for f in resultado),
            'costo': sum(f['costo'] for f in resultado)}


def contexto():
    """Datos de la pestaña, solo para el Administrador."""
    from crm import claves_defecto
    try:
        elegida = generar._clave_de_la_consola()
        general = claves_defecto.clave_por_defecto(claves_defecto.GENERAL)
        datos = {
            'claves': claves_disponibles(), 'elegida_id': elegida.pk if elegida else None,
            'general': claves_defecto.describir(general)['etiqueta'] if general else '',
            'preparaciones': generar._parametro(generar.PARAM_PREPARACIONES, generar.PREPARACIONES_DEFECTO),
            'cambios': generar._parametro(generar.PARAM_CAMBIOS, generar.CAMBIOS_DEFECTO),
            'tope_global': generar._parametro(generar.PARAM_TOPE_GLOBAL, 0),
            'uso': uso_del_mes(), 'max_cupo': MAX_CUPO,
        }
        datos['uso']['porcentaje'] = (min(100, round(100 * datos['uso']['tokens'] / datos['tope_global']))
                                      if datos['tope_global'] else None)
    except Exception:
        logger.exception('Constructor con IA: no se pudo armar la consola')
        datos = {'error': True}
    return {'constructor_consola': datos}


def _entero(texto, maximo, campo):
    texto = str(texto or '').strip()
    if not (texto.isascii() and texto.isdigit()) or int(texto) > maximo:
        raise ValueError(f'{campo}: escribe un número entero entre 0 y {maximo:,}.'.replace(',', '.'))
    return int(texto)


def _guardar_fila(clave, valor, tipo):
    from seguridad.models import ParametroSistema
    fila = ParametroSistema.objects.filter(clave=clave).first() or ParametroSistema(clave=clave)
    fila.etiqueta = ETIQUETAS[clave]
    fila.descripcion = 'Lo administra Configurar IA › Constructor con IA (crm/view_centro_ia_constructor.py).'
    fila.grupo, fila.tipo, fila.editable, fila.status = 'general', tipo, False, True
    fila.valor, fila.valor_default = valor, ''
    fila.save()


def procesar(request, action):
    from seguridad.perfiles import es_administrador_plataforma
    if not es_administrador_plataforma(request.user):
        return JsonResponse({'error': True, 'message': 'Solo el administrador de la plataforma cambia el constructor.'},
                            status=403)
    try:
        preparaciones = _entero(request.POST.get('preparaciones'), MAX_CUPO, 'Preparaciones completas')
        cambios = _entero(request.POST.get('cambios'), MAX_CUPO, 'Cambios de parte')
        tope = _entero(request.POST.get('tope_global'), MAX_TOKENS, 'Tope global')
        clave = str(request.POST.get('clave') or '').strip()
        if clave and clave not in {str(c.pk) for c, _etiqueta in claves_disponibles()}:
            raise ValueError('Esa clave no está disponible para el constructor: elige una clave global de chat activa.')
    except ValueError as ex:
        return JsonResponse({'error': True, 'message': str(ex)})
    with transaction.atomic():
        _guardar_fila(generar.PARAM_CLAVE, clave, 'entero')
        _guardar_fila(generar.PARAM_PREPARACIONES, str(preparaciones), 'entero')
        _guardar_fila(generar.PARAM_CAMBIOS, str(cambios), 'entero')
        _guardar_fila(generar.PARAM_TOPE_GLOBAL, str(tope), 'entero')
    log(f'Configuró el Constructor con IA: clave {"propia #" + clave if clave else "de uso general"}, '
        f'{preparaciones} preparaciones, {cambios} cambios, tope global {tope}', request, 'change')
    return JsonResponse({'error': False, 'message': 'Guardado. Vale desde la próxima preparación.'})
