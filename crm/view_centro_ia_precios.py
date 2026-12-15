"""Acciones de la pestaña "Precios y topes" del Centro de IA: precios por modelo y topes por cliente y por agente.

Solo las atiende un administrador de la plataforma (además del permiso de la pantalla) y llegan por el POST con CSRF de
`centro_ia_view`. Los precios los lee `crm/costos_ia.py`; los topes, `crm/topes_ia.py`.
Documentación: .ai/docs/precios_topes_ia.md.
"""
import logging
import re
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.http import JsonResponse
from django.template.loader import render_to_string

from core.funciones import log
from crm import costos_ia, topes_ia
from seguridad.perfiles import es_administrador_plataforma

logger = logging.getLogger(__name__)
LIMITE_FILAS = 200
LIMITE_BUSQUEDA = 15
PRECIO_MAXIMO = Decimal('10000')
TOPE_MAXIMO = 10 ** 13
NOMBRE_MODELO = re.compile(r'^[\w.:/\- ]{1,100}$')
AMBITOS = ('cliente', 'agente')
# Configurar IA (2026-11-27): "Modelos y precios" pide solo los precios y "Parámetros y límites" solo los
# topes; el Centro de IA completo, las dos partes con sus pestañas.
PARTES = ('precios', 'topes')


def _rechazo():
    return JsonResponse({'error': True, 'message': 'Esta acción es solo del administrador de la plataforma.'}, status=403)


def _error(mensaje):
    return JsonResponse({'error': True, 'message': mensaje})


def _ok(mensaje):
    return JsonResponse({'error': False, 'message': mensaje})


def _precio(valor, etiqueta, unidad='por millón de tokens', obligatorio=False):
    texto = (valor or '').strip().replace(',', '.') or ('' if obligatorio else '0')
    if not texto:
        raise ValueError(f'{etiqueta}: escribe el precio en USD {unidad}, por ejemplo 0.05.')
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        raise ValueError(f'{etiqueta}: escribe un número, por ejemplo 0.15.')
    if not numero.is_finite() or numero < 0:
        raise ValueError(f'{etiqueta}: no puede ser negativo.')
    if numero > PRECIO_MAXIMO:
        raise ValueError(f'{etiqueta}: el máximo es {PRECIO_MAXIMO} USD {unidad}.')
    if -numero.as_tuple().exponent > 4:
        raise ValueError(f'{etiqueta}: use como máximo 4 decimales.')
    return numero


def _entero_positivo(valor, etiqueta, maximo):
    texto = (valor or '').strip()
    if not (texto.isascii() and texto.isdigit()) or not 0 < int(texto) <= maximo:
        raise ValueError(f'{etiqueta}: escribe un entero entre 1 y {maximo:,}.'.replace(',', '.'))
    return int(texto)


def _id(valor):
    texto = (valor or '').strip()
    return int(texto) if texto.isascii() and texto.isdigit() and len(texto) <= 18 else None


def contexto(parte=''):
    from crm.models import PrecioModeloIA, TopeConsumoIA
    topes = [] if parte == 'precios' else list(TopeConsumoIA.objects.filter(status=True).select_related(
        'perfil__usuario', 'agente').order_by('-id')[:LIMITE_FILAS])
    filas = []
    for tope in topes:
        usado = topes_ia.consumo_de_tope(tope)
        filas.append({'tope': tope, 'tipo': 'Agente' if tope.agente_id else 'Cliente',
                      'nombre': tope.agente.nombre if tope.agente_id else _nombre_perfil(tope.perfil),
                      'usado': usado, 'pct': min(100, round(usado * 100 / tope.tope_tokens)) if tope.tope_tokens else 0})
    todas = [] if parte == 'topes' else list(PrecioModeloIA.objects.filter(status=True).order_by('modelo')[:LIMITE_FILAS])
    propias = {p.modelo.strip().lower(): p for p in todas if costos_ia.es_modelo_de_unidad(p.modelo)}
    precios = [p for p in todas if p.modelo.strip().lower() not in propias]
    proveedores = costos_ia.proveedores_de([p.modelo for p in precios])
    for fila in precios:
        fila.enlace = costos_ia.enlace_precios(fila.modelo, proveedores)
    unidades = [] if parte == 'topes' else costos_ia.filas_unidad(propias)
    return {'precios': precios, 'unidades': unidades, 'revision_enlaces': costos_ia.REVISION_ENLACES, 'filas_topes': filas,
            'precio_maximo': PRECIO_MAXIMO, 'parte': parte}


def _nombre_perfil(perfil):
    return perfil.nombre_empresa or getattr(perfil.usuario, 'username', '') or f'Cliente {perfil.id}'


def precios_topes(request):
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    parte = request.POST.get('parte')
    parte = parte if parte in PARTES else ''
    html = render_to_string('crm/centro_ia/_precios_topes.html', contexto(parte), request=request)
    return JsonResponse({'error': False, 'html': html})


def guardar_precio(request):
    from crm.models import PrecioModeloIA
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    modelo = (request.POST.get('modelo') or '').strip()
    if not NOMBRE_MODELO.match(modelo):
        return _error('Modelo: escribe el nombre del modelo (letras, números, punto, guion, dos puntos y barra).')
    if 'precio' in request.POST:
        # «Precios por unidad»: USD por imagen, segundo, pista o vista (ver `costos_ia.PRESENTACION_UNIDAD`); desde que se
        # escribe, el modelo deja de estar «por confirmar».
        clave = modelo.lower()
        if clave not in costos_ia.PRECIOS_USD_POR_UNIDAD:
            return _error('Ese modelo no se cobra por unidad: usa la tabla de precios por millón de tokens.')
        unidad = costos_ia.PRESENTACION_UNIDAD.get(
            clave, (costos_ia.ROTULO_UNIDAD[costos_ia.PRECIOS_USD_POR_UNIDAD[clave][1]],))[0]
        try:
            precio = _precio(request.POST.get('precio'), 'Precio', unidad, obligatorio=True)
        except ValueError as ex:
            return _error(str(ex))
        fila = PrecioModeloIA.objects.filter(status=True, modelo__iexact=clave).first() or PrecioModeloIA(modelo=clave)
        fila.precio_entrada, fila.precio_salida, fila.suscripcion = precio, Decimal('0'), False
        fila.notas = f'USD {unidad} (precio escrito por el administrador)'
        fila.save(request=request)
        costos_ia.limpiar_cache_precios()
        log(f'Precio del modelo {fila.modelo}: {precio} USD {unidad}', request, 'change', obj=fila.id)
        return _ok('Precio guardado.')
    try:
        entrada = _precio(request.POST.get('precio_entrada'), 'Precio de entrada')
        salida = _precio(request.POST.get('precio_salida'), 'Precio de salida')
    except ValueError as ex:
        return _error(str(ex))
    notas = (request.POST.get('notas') or '').strip()
    if len(notas) > 255:
        return _error('Notas: máximo 255 caracteres.')
    fila = PrecioModeloIA.objects.filter(status=True, modelo__iexact=modelo).first() or PrecioModeloIA(modelo=modelo)
    fila.precio_entrada, fila.precio_salida, fila.notas = entrada, salida, notas
    fila.suscripcion = request.POST.get('suscripcion') in ('on', 'true', '1')
    fila.save(request=request)
    costos_ia.limpiar_cache_precios()
    log(f'Precio del modelo {fila.modelo}: entrada {entrada}, salida {salida}', request, 'change', obj=fila.id)
    return _ok('Precio guardado.')


def eliminar_precio(request):
    from crm.models import PrecioModeloIA
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    fila = PrecioModeloIA.objects.filter(status=True, pk=_id(request.POST.get('pk')) or 0).first()
    if fila is None:
        return _error('No se encontró el precio.')
    fila.status = False
    fila.save(request=request)
    costos_ia.limpiar_cache_precios()
    log(f'Quitó el precio del modelo {fila.modelo}', request, 'del', obj=fila.id)
    return _ok('Precio quitado: ese modelo vuelve a la tabla fija.')


def cargar_precios_base(request):
    from crm.models import PrecioModeloIA
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    existentes = {m.strip().lower() for m in PrecioModeloIA.objects.filter(status=True).values_list('modelo', flat=True)}
    nuevos = [PrecioModeloIA(modelo=modelo, precio_entrada=Decimal(str(entrada)), precio_salida=Decimal(str(salida)))
              for modelo, (entrada, salida) in costos_ia.PRECIOS_USD_POR_MILLON.items()
              if modelo.lower() not in existentes]
    PrecioModeloIA.objects.bulk_create(nuevos)
    costos_ia.limpiar_cache_precios()
    log(f'Cargó {len(nuevos)} precios de la tabla fija', request, 'add')
    return _ok(f'Se cargaron {len(nuevos)} precios de la tabla actual.')


def buscar_ambito(request):
    """Clientes o agentes que coinciden con el texto: solo id y nombre, hasta 15."""
    from crm.models import AgentesIA, PerfilNegocioIA
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    tipo = request.POST.get('tipo')
    texto = (request.POST.get('q') or '').strip()[:60]
    if tipo not in AMBITOS or len(texto) < 2:
        return _error('Escribe al menos 2 letras y elige si buscas un cliente o un agente.')
    if tipo == 'agente':
        filas = AgentesIA.objects.filter(status=True, nombre__icontains=texto).order_by('nombre')[:LIMITE_BUSQUEDA]
        resultados = [{'id': f.id, 'nombre': f.nombre} for f in filas]
    else:
        filas = (PerfilNegocioIA.objects.filter(status=True).filter(
            Q(nombre_empresa__icontains=texto) | Q(usuario__username__icontains=texto)).select_related('usuario')
            .order_by('nombre_empresa', 'id')[:LIMITE_BUSQUEDA])
        resultados = [{'id': f.id, 'nombre': _nombre_perfil(f)} for f in filas]
    return JsonResponse({'error': False, 'resultados': resultados})


def guardar_tope(request):
    from crm.models import AgentesIA, PerfilNegocioIA, TopeConsumoIA
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    tipo, periodo = request.POST.get('tipo'), request.POST.get('periodo')
    if tipo not in AMBITOS:
        return _error('Elige si el tope es de un cliente o de un agente.')
    if periodo not in ('dia', 'mes'):
        return _error('Período: elige día o mes.')
    try:
        tope = _entero_positivo(request.POST.get('tope_tokens'), 'Tope de tokens', TOPE_MAXIMO)
    except ValueError as ex:
        return _error(str(ex))
    objetivo_id = _id(request.POST.get('objetivo')) or 0
    modelo = AgentesIA if tipo == 'agente' else PerfilNegocioIA
    objetivo = modelo.objects.filter(status=True, pk=objetivo_id).first()
    if objetivo is None:
        return _error('Busca y elige el cliente o el agente.')
    campo = 'agente' if tipo == 'agente' else 'perfil'
    fila = TopeConsumoIA.objects.filter(status=True, periodo=periodo, **{campo: objetivo}).first() \
        or TopeConsumoIA(periodo=periodo, **{campo: objetivo})
    fila.tope_tokens = tope
    fila.activo = request.POST.get('activo', 'on') in ('on', 'true', '1')
    fila.save(request=request)
    log(f'Tope de {tope} tokens por {periodo} para {tipo} {objetivo.id}', request, 'change', obj=fila.id)
    if campo == 'perfil' and periodo == 'mes' and fila.activo and _aprobar_con_tope(objetivo.pk):
        log(f'Aprobó la cuenta #{objetivo.pk} para la IA de la plataforma al ponerle un tope mensual propio', request,
            'change', obj=objetivo.pk)
        return _ok(TEXTO_APROBADA_CON_TOPE)
    return _ok('Tope guardado.')


TEXTO_APROBADA_CON_TOPE = ('Tope guardado. La cuenta estaba por aprobar: con su tope mensual propio queda aprobada para '
                           'la IA de la plataforma.')


def _aprobar_con_tope(perfil_id):
    """Un tope mensual propio en una cuenta por aprobar la aprueba de forma explícita (`claves_defecto.APROBAR`): así su
    tope es ese en todos los canales, también el chat web, y no queda a medias. True si estaba por aprobar."""
    from crm import claves_defecto
    try:
        if claves_defecto.aprobada(perfil_id):
            return False
        claves_defecto.guardar(claves_defecto.APROBAR, [perfil_id])
        return True
    except Exception:
        logger.exception('Topes: no se pudo aprobar la cuenta %s al ponerle un tope mensual propio', perfil_id)
        return False


def eliminar_tope(request):
    from crm.models import TopeConsumoIA
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    fila = TopeConsumoIA.objects.filter(status=True, pk=_id(request.POST.get('pk')) or 0).first()
    if fila is None:
        return _error('No se encontró el tope.')
    fila.status = False
    fila.save(request=request)
    log('Quitó un tope de consumo de IA', request, 'del', obj=fila.id)
    return _ok('Tope quitado.')
