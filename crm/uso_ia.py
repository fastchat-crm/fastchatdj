"""Uso y costos de la IA en toda la plataforma, para el Centro de IA (solo Administrador).

El costo es el congelado en cada llamada (`ConsumoTokenIA.costo_usd`: imágenes por imagen, video por segundo, texto por
tokens); solo las filas viejas sin él se calculan con `crm/costos_ia.py` y se cuentan como «estimadas». Las unidades
son las reales: tokens para texto, imágenes y segundos de video. Desgloses por día u hora, modelo, clave, cliente dueño
de la clave, marca, especialista, uso (función del sistema) y usuario, cada uno con llamadas, unidades, US$ y % del
total. El resumen nunca lee los textos del prompt ni de la respuesta: la traza de una llamada la da
`crm/trazas_consumo.py`, aparte. Documentación: .ai/docs/centro_ia_uso_alertas.md.
"""
from datetime import datetime, timedelta

from django.db.models import BooleanField, Count, ExpressionWrapper, Q, Sum
from django.db.models.functions import ExtractHour, TruncDate

from crm import claves_defecto, consumo_usuarios, costos_ia
from crm.equipos_marca_base import EXPERTOS
from core.funciones import paginador

PERIODO_POR_DEFECTO = '30'
REFRESCO_SEG = 15
LIMITE_CLAVES = 20
LIMITE_CLIENTES = 50
LIMITE_MODELOS = 20
LIMITE_MARCAS = 50
LIMITE_ESPECIALISTAS = 20
LIMITE_USUARIOS = 50
LIMITE_LLAMADAS = 50
TOKENS_POR_UNIDAD = 1000
CARGOS = {e['rol']: e['cargo'] for e in EXPERTOS}
SIN_CLIENTE = 'Claves globales de la plataforma'
SIN_COSTO = Q(costo_usd__isnull=True)
SUMAS = {'llamadas': Count('id'), 'entrada': Sum('tokens_entrada'), 'salida': Sum('tokens_salida'),
         'cantidad': Sum('unidades'), 'congelado': Sum('costo_usd'), 'sin_costo': Count('id', filter=SIN_COSTO),
         'entrada_sin': Sum('tokens_entrada', filter=SIN_COSTO), 'salida_sin': Sum('tokens_salida', filter=SIN_COSTO),
         'cantidad_sin': Sum('unidades', filter=SIN_COSTO)}
CAMPOS = ('llamadas', 'entrada', 'salida', 'tokens', 'imagenes', 'segundos', 'costo', 'equivalente', 'estimadas')
CHAT = ('whatsapp', 'chat_crm', 'webservice', 'widget', 'chatbot', 'dpchatbot')
ASISTENTES = ('plantilla', 'herramienta', 'constructor', 'dpchatbot_wizard', 'dpchatbot_chat', 'dpchatbot_explicar',
              'simular_prompt')
USOS = {
    'chat': 'Texto / chat (agentes y respuestas)',
    'texto_generar': 'Texto en Generar con IA y Planificador',
    'texto_equipo': 'Texto de equipos de marca',
    'llenar_marca': 'Mi marca (llenar y probar especialistas)',
    'imagen': 'Generación de imagen',
    'editar_imagen': 'Edición de imagen',
    'video': 'Generación de video',
    'efecto_video': 'Efectos de video con IA',
    'musica': 'Música con IA',
    'sonido': 'Efectos de sonido con IA',
    'voz': 'Voz en off con IA',
    'angulo': 'Ángulos del producto',
    'resumen': 'Resúmenes y sentimiento',
    'auditor': 'Auditoría de agentes',
    'asistentes': 'Asistentes de configuración (plantillas, herramientas, chatbots)',
    'analisis_imagen': 'Análisis de imagen',
    'comentario': 'Clasificación de comentarios',
    'otro': 'Otros',
    'sin_origen': 'Sin identificar (registros antiguos)',
}


POR_ACCION = {'generar_musica': 'musica', 'generar_efecto_sonido': 'sonido', 'generar_voz_en_off': 'voz',
              'generar_efecto_video': 'efecto_video', 'cambiar_angulo': 'angulo'}


def leer_periodo(datos, hoy=None):
    """Período validado de un QueryDict o dict (mismos nombres que «Consumo por usuario»). Por defecto, 30 días."""
    hoy = hoy or datetime.now().date()
    periodo, desde, hasta = consumo_usuarios.periodo_de(datos or {}, hoy, PERIODO_POR_DEFECTO)
    return {'periodo': periodo, 'desde': desde, 'hasta': hasta, 'hoy': hoy, 'incluye_hoy': desde <= hoy <= hasta,
            'por_hora': desde == hasta}


def uso_de(origen, accion, unidad, modelo, ventana='', rol=''):
    """(clave, rótulo) de la función del sistema que gastó, deducida de las columnas del registro."""
    origen, accion, ventana = origen or '', accion or '', ventana or ''
    if accion == 'editar_imagen':
        return 'editar_imagen', USOS['editar_imagen']
    if accion in POR_ACCION:
        return POR_ACCION[accion], USOS[POR_ACCION[accion]]
    if unidad == 'segundo' or accion == 'generar_video':
        return 'video', USOS['video']
    if (unidad == 'imagen' or accion == 'generar_imagen' or origen == 'contenido_imagen'
            or costos_ia.precio_por_unidad(modelo, 'imagen') is not None):
        return 'imagen', USOS['imagen']
    if accion.startswith('llenar_marca') or '/perfil_empresa' in ventana or '/mi-equipo-de-marca' in ventana:
        return 'llenar_marca', USOS['llenar_marca']
    if origen == 'contenido' or rol:
        if '/generar-con-ia' in ventana or '/planificador' in ventana or '/crear-con-ia' in ventana:
            return 'texto_generar', USOS['texto_generar']
        return 'texto_equipo', USOS['texto_equipo']
    if origen in CHAT:
        return 'chat', USOS['chat']
    if origen in ('resumidor', 'sentimiento'):
        return 'resumen', USOS['resumen']
    if origen in ASISTENTES:
        return 'asistentes', USOS['asistentes']
    if origen == 'auditor':
        return 'auditor', USOS['auditor']
    if origen == 'imagen':
        return 'analisis_imagen', USOS['analisis_imagen']
    if origen == 'comentario':
        return 'comentario', USOS['comentario']
    if not origen:
        return 'sin_origen', USOS['sin_origen']
    return 'otro', USOS['otro']


def nombre_especialista(rol):
    return CARGOS.get(rol, (rol or '').replace('_', ' ').capitalize())


def _unidad_real(modelo, unidad, salida, unidades):
    """(unidad, cantidad): los registros viejos de un modelo de imágenes guardaban tokens (1 imagen = 1.000)."""
    unidad = unidad or 'tokens'
    if unidad == 'tokens' and costos_ia.precio_por_unidad(modelo, 'imagen') is not None:
        return 'imagen', (salida or 0) / TOKENS_POR_UNIDAD
    return unidad, float(unidades or 0)


def _medida(fila):
    """Llamadas, tokens (solo texto), imágenes, segundos, US$ y equivalente de una fila agregada por modelo y unidad."""
    modelo = fila.get('modelo') or ''
    entrada, salida = int(fila['entrada'] or 0), int(fila['salida'] or 0)
    unidad, cantidad = _unidad_real(modelo, fila.get('unidad'), salida, fila['cantidad'])
    costo = float(fila['congelado'] or 0)
    if fila['sin_costo']:
        if unidad in costos_ia.UNIDADES_NO_TOKEN and fila['cantidad_sin'] is not None:
            costo += costos_ia.costo_unidades(modelo, unidad, fila['cantidad_sin'], fila['entrada_sin'] or 0,
                                              fila['salida_sin'] or 0)
        else:
            costo += costos_ia.costo_usd(modelo, fila['entrada_sin'] or 0, fila['salida_sin'] or 0)
    texto = unidad not in costos_ia.UNIDADES_NO_TOKEN
    return {
        'llamadas': int(fila['llamadas'] or 0), 'entrada': entrada if texto else 0, 'salida': salida if texto else 0,
        'tokens': entrada + salida if texto else 0, 'imagenes': cantidad if unidad == 'imagen' else 0,
        'segundos': cantidad if unidad == 'segundo' else 0, 'costo': costo,
        'equivalente': costos_ia.costo_referencia_usd(entrada, salida) if texto else costo,
        'estimadas': int(fila['sin_costo'] or 0),
    }


def costo_fila(consumo):
    return costos_ia.costo_desde_consumo(consumo)


def medida_de_registro(consumo):
    """La medida de un solo `ConsumoTokenIA` (para la traza)."""
    return _medida({'modelo': consumo.modelo, 'unidad': consumo.unidad, 'entrada': consumo.tokens_entrada,
                    'salida': consumo.tokens_salida, 'cantidad': consumo.unidades, 'llamadas': 1,
                    'congelado': consumo.costo_usd, 'sin_costo': 1 if consumo.costo_usd is None else 0,
                    'entrada_sin': consumo.tokens_entrada, 'salida_sin': consumo.tokens_salida,
                    'cantidad_sin': consumo.unidades})


def _sumar(destino, medida):
    for campo in CAMPOS:
        destino[campo] = destino.get(campo, 0) + medida[campo]
    return destino


def _miles(numero):
    return f'{int(round(numero)):,}'.replace(',', '.')


def texto_usd(valor):
    """US$ con coma decimal: 4 decimales bajo 1 dólar (para que 0,0035 no se vea como 0,00), 2 desde 1 dólar."""
    valor = float(valor or 0)
    texto = f'{valor:,.2f}' if valor >= 1 or valor == 0 else f'{valor:,.4f}'
    return texto.replace(',', '_').replace('.', ',').replace('_', '.')


def _texto_segundos(segundos, uso):
    """`uso` es el rótulo de `USOS` o, en las filas agrupadas por modelo, el nombre del modelo."""
    from agents_ai.providers import magnific
    if uso in (USOS['musica'], USOS['sonido'], magnific.MODELO_MUSICA, magnific.MODELO_EFECTO):
        return f"{_miles(segundos)} s de audio"
    if uso in (USOS['voz'], magnific.MODELO_VOZ):
        return f"{_miles(segundos)} {'bloque' if round(segundos) == 1 else 'bloques'} de 10 caracteres"
    return f"{_miles(segundos)} s de video"


def texto_unidades(fila, uso=None):
    """Tokens, imágenes y segundos de una fila. `uso` (el rótulo de `USOS`, o el `nombre` de una fila agrupada por uso)
    dice si los segundos son de video o de audio, o bloques de 10 caracteres en la voz en off."""
    uso = uso or fila.get('nombre')
    partes = []
    if fila.get('tokens'):
        partes.append(f"{_miles(fila['tokens'])} tokens")
    imagenes = fila.get('imagenes') or 0
    if imagenes:
        partes.append(f"{_miles(imagenes)} {'imagen' if round(imagenes) == 1 else 'imágenes'}")
    segundos = fila.get('segundos') or 0
    if segundos:
        partes.append(_texto_segundos(segundos, uso))
    return ' · '.join(partes) or '0 tokens'


def _vacio(nombre=''):
    return {'nombre': nombre, **{c: 0 for c in CAMPOS}}


def _cerrar(fila, total_costo):
    fila['costo'] = round(fila['costo'], 6)
    fila['equivalente'] = round(fila['equivalente'], 6)
    fila['costo_txt'] = texto_usd(fila['costo'])
    fila['equivalente_txt'] = texto_usd(fila['equivalente'])
    fila['unidades_txt'] = texto_unidades(fila)
    fila['porcentaje'] = round(fila['costo'] * 100 / total_costo, 1) if total_costo else 0
    return fila


def _ordenar(grupos, limite, total_costo):
    filas = sorted((_cerrar(g, total_costo) for g in grupos.values()),
                   key=lambda f: (-f['costo'], -f['llamadas'], str(f['nombre'])))
    return filas[:limite], max(len(filas) - limite, 0)


def _nombre_usuario(nombre, apellido, usuario):
    return f'{nombre or ""} {apellido or ""}'.strip() or usuario or ''


def _consulta(periodo):
    from crm.models import ConsumoTokenIA
    inicio = datetime.combine(periodo['desde'], datetime.min.time())
    fin = datetime.combine(periodo['hasta'] + timedelta(days=1), datetime.min.time())
    return ConsumoTokenIA.objects.filter(fecha__gte=inicio, fecha__lt=fin)


def _agrupar(qs, campos, clave, nombre, grupos=None):
    grupos = {} if grupos is None else grupos
    for fila in qs.values(*campos, 'modelo', 'unidad').annotate(**SUMAS).order_by():
        _sumar(grupos.setdefault(clave(fila), _vacio(nombre(fila))), _medida(fila))
    return grupos


def _serie(base, periodo):
    if periodo['por_hora']:
        cubetas = [(h, f'{h:02d}:00') for h in range(24)]
        filas = base.annotate(cubeta=ExtractHour('fecha'))
    else:
        dias = (periodo['hasta'] - periodo['desde']).days + 1
        cubetas = [(periodo['desde'] + timedelta(days=i), '') for i in range(dias)]
        cubetas = [(d, d.isoformat()) for d, _ in cubetas]
        filas = base.annotate(cubeta=TruncDate('fecha'))
    total, por_cubeta, por_modelo = _vacio(), {}, {}
    for fila in filas.values('cubeta', 'modelo', 'unidad').annotate(**SUMAS).order_by():
        medida = _medida(fila)
        _sumar(total, medida)
        cubeta = fila['cubeta']
        if isinstance(cubeta, datetime):
            cubeta = cubeta.date()
        _sumar(por_cubeta.setdefault(cubeta, _vacio()), medida)
        nombre = fila['modelo'] or 'Sin modelo'
        _sumar(por_modelo.setdefault(nombre, _vacio(nombre)), medida)
    serie = []
    for cubeta, rotulo in cubetas:
        datos = por_cubeta.get(cubeta, _vacio())
        serie.append({'fecha': rotulo, 'costo': round(datos['costo'], 6), 'llamadas': datos['llamadas'],
                      'tokens': datos['tokens'], 'imagenes': round(datos['imagenes'], 3),
                      'segundos': round(datos['segundos'], 3)})
    return total, serie, por_modelo


def llamadas(periodo, pagina=1, total=None):
    """La página pedida de las llamadas del período (de a `LIMITE_LLAMADAS`, la más reciente primero, sin textos)
    para la pestaña «Llamadas y trazas»: un COUNT (o el `total` ya contado del resumen) y la página con LIMIT/OFFSET.
    Lo que pinta `crm/centro_ia/_uso_llamadas.html` con el paginador del sistema (`core.funciones.paginador`,
    `paginacion.html` con el parámetro `pagina`; `centro_ia_uso.js` toma sus enlaces y pide la página por AJAX)."""
    base = _consulta(periodo)
    return _hoja_de_llamadas(base, base.count() if total is None else total, pagina)


def _hoja_de_llamadas(base, total, pagina):
    hoja = paginador(None, range(total), LIMITE_LLAMADAS, {}, parametro='pagina', pagina=pagina or 1)
    filas = _llamadas(base, LIMITE_LLAMADAS, (hoja['page'].number - 1) * LIMITE_LLAMADAS) if total else []
    hoja['listado'] = filas
    if filas:
        hoja['page'].object_list = filas
    return hoja


def _llamadas(base, limite=LIMITE_LLAMADAS, desde=0):
    """Las llamadas del período (sin textos) de la más reciente a la más antigua, `limite` desde `desde`, para abrir su
    traza."""
    campos = ('id', 'fecha', 'modelo', 'unidad', 'unidades', 'tokens_entrada', 'tokens_salida', 'costo_usd', 'origen',
              'accion', 'ventana', 'rol_experto', 'usuario_id', 'usuario__first_name', 'usuario__last_name',
              'usuario__username')
    filas = []
    for f in base.order_by('-fecha', '-id').values(*campos)[desde:desde + limite]:
        medida = _medida({'modelo': f['modelo'], 'unidad': f['unidad'], 'entrada': f['tokens_entrada'],
                          'salida': f['tokens_salida'], 'cantidad': f['unidades'], 'llamadas': 1,
                          'congelado': f['costo_usd'], 'sin_costo': 1 if f['costo_usd'] is None else 0,
                          'entrada_sin': f['tokens_entrada'], 'salida_sin': f['tokens_salida'],
                          'cantidad_sin': f['unidades']})
        usuario = _nombre_usuario(f['usuario__first_name'], f['usuario__last_name'], f['usuario__username']) if (
            f['usuario_id']) else ('Sistema' if f['accion'] else 'Sin dato')
        uso = uso_de(f['origen'], f['accion'], f['unidad'], f['modelo'], f['ventana'], f['rol_experto'])[1]
        filas.append({'id': f['id'], 'fecha': f['fecha'], 'usuario': usuario, 'modelo': f['modelo'] or 'Sin modelo',
                      'uso': uso, 'unidades_txt': texto_unidades(medida, uso), 'costo_txt': texto_usd(medida['costo']),
                      'estimado': bool(medida['estimadas'])})
    return filas


def en_vivo(ahora=None):
    """Gasto de hoy (desde la medianoche local), de la última hora y la última llamada. Tres consultas."""
    from crm.models import ConsumoTokenIA
    ahora = ahora or datetime.now()
    medianoche = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    resultado = {}
    for nombre, desde in (('hoy', medianoche), ('hora', ahora - timedelta(hours=1))):
        total = _vacio()
        for fila in ConsumoTokenIA.objects.filter(fecha__gte=desde).values('modelo', 'unidad').annotate(
                **SUMAS).order_by():
            _sumar(total, _medida(fila))
        resultado[nombre] = _cerrar(total, total['costo'])
    ultima = _llamadas(ConsumoTokenIA.objects.filter(fecha__gte=ahora - timedelta(days=30)), 1)
    if ultima:
        ultima = ultima[0]
        segundos = max(0, int((ahora - ultima['fecha']).total_seconds()))
        ultima['hace'] = ('hace unos segundos' if segundos < 60 else f'hace {segundos // 60} min' if segundos < 3600
                          else f'hace {segundos // 3600} h' if segundos < 86400 else f'hace {segundos // 86400} d')
    resultado['ultima'] = ultima or None
    resultado['generado'] = ahora
    resultado['refresco_seg'] = REFRESCO_SEG
    return resultado


def resumen_uso(periodo=None, ahora=None):
    """Pantalla «Uso y costos» del período (dict de `leer_periodo`). Ocho consultas agregadas."""
    from crm.models import PROVEEDOR_CHOICES
    ahora = ahora or datetime.now()
    periodo = periodo or leer_periodo({}, ahora.date())
    base = _consulta(periodo)
    total, serie, por_modelo = _serie(base, periodo)
    total_costo = total['costo']

    proveedores = dict(PROVEEDOR_CHOICES)
    por_clave = _agrupar(
        base, ('apikey_id', 'apikey__alias', 'apikey__descripcion', 'apikey__proveedor', 'apikey__modelo'),
        lambda f: f['apikey_id'],
        lambda f: f"Clave {f['apikey_id']}" if f['apikey_id'] is None else claves_defecto.nombre_seguro(
            f['apikey__alias'], proveedores.get(f['apikey__proveedor'], ''), f['apikey__modelo'],
            f['apikey__descripcion']))
    por_cliente = _agrupar(
        base, ('apikey__perfil__usuario_id', 'apikey__perfil__usuario__first_name',
               'apikey__perfil__usuario__last_name', 'apikey__perfil__usuario__username'),
        lambda f: f['apikey__perfil__usuario_id'],
        lambda f: SIN_CLIENTE if f['apikey__perfil__usuario_id'] is None else _nombre_usuario(
            f['apikey__perfil__usuario__first_name'], f['apikey__perfil__usuario__last_name'],
            f['apikey__perfil__usuario__username']))
    por_marca = _agrupar(
        base.filter(perfil__isnull=False), ('perfil_id', 'perfil__nombre_empresa', 'perfil__usuario__first_name',
                                            'perfil__usuario__last_name', 'perfil__usuario__username'),
        lambda f: f['perfil_id'],
        lambda f: (f['perfil__nombre_empresa'] or '').strip() or _nombre_usuario(
            f['perfil__usuario__first_name'], f['perfil__usuario__last_name'], f['perfil__usuario__username'])
        or f"Marca {f['perfil_id']}")
    por_especialista = _agrupar(base.exclude(rol_experto=''), ('rol_experto',), lambda f: f['rol_experto'],
                                lambda f: nombre_especialista(f['rol_experto']))
    por_uso = _agrupar(base, ('origen', 'accion', 'ventana', 'rol_experto'),
                       lambda f: uso_de(f['origen'], f['accion'], f['unidad'], f['modelo'], f['ventana'],
                                        f['rol_experto'])[0],
                       lambda f: uso_de(f['origen'], f['accion'], f['unidad'], f['modelo'], f['ventana'],
                                        f['rol_experto'])[1])
    antiguo = ExpressionWrapper(Q(usuario__isnull=True, accion=''), output_field=BooleanField())
    por_usuario = _agrupar(
        base.annotate(antiguo=antiguo),
        ('usuario_id', 'usuario__first_name', 'usuario__last_name', 'usuario__username', 'antiguo'),
        lambda f: f['usuario_id'] if f['usuario_id'] is not None else ('sin_dato' if f['antiguo'] else 'sistema'),
        lambda f: _nombre_usuario(f['usuario__first_name'], f['usuario__last_name'], f['usuario__username'])
        if f['usuario_id'] is not None else ('Sin dato' if f['antiguo'] else 'Sistema'))

    modelos, modelos_mas = _ordenar(por_modelo, LIMITE_MODELOS, total_costo)
    llamadas_pagina1 = _hoja_de_llamadas(base, total['llamadas'], 1)
    claves, claves_mas = _ordenar(por_clave, LIMITE_CLAVES, total_costo)
    clientes, clientes_mas = _ordenar(por_cliente, LIMITE_CLIENTES, total_costo)
    marcas, marcas_mas = _ordenar(por_marca, LIMITE_MARCAS, total_costo)
    especialistas, especialistas_mas = _ordenar(por_especialista, LIMITE_ESPECIALISTAS, total_costo)
    usos, _ = _ordenar(por_uso, len(USOS), total_costo)
    usuarios, usuarios_mas = _ordenar(por_usuario, LIMITE_USUARIOS, total_costo)
    return {
        'periodo': periodo, 'periodos': consumo_usuarios.PERIODOS, 'total': _cerrar(total, total_costo),
        'serie': serie, 'por_hora': periodo['por_hora'],
        'por_modelo': modelos, 'modelos_mas': modelos_mas, 'por_clave': claves, 'claves_mas': claves_mas,
        'por_cliente': clientes, 'clientes_mas': clientes_mas, 'por_marca': marcas, 'marcas_mas': marcas_mas,
        'por_especialista': especialistas, 'especialistas_mas': especialistas_mas, 'por_uso': usos,
        'por_usuario': usuarios, 'usuarios_mas': usuarios_mas, 'llamadas': llamadas_pagina1['listado'],
        'llamadas_paginacion': llamadas_pagina1,
        'desde': periodo['desde'], 'hasta': periodo['hasta'], 'suscripcion_usd': costos_ia.SUSCRIPCION_MENSUAL_USD,
        'limite_llamadas': LIMITE_LLAMADAS,
    }
