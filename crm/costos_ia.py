"""
Cálculo de COSTO en USD del consumo de tokens IA.

El sistema registra tokens (ConsumoTokenIA) pero no dinero. Aquí traducimos
tokens -> USD usando una tabla de precios por modelo (USD por 1.000.000 tokens),
separando precio de entrada (prompt) y de salida (respuesta).

⚠️ IMPORTANTE: este despliegue usa **Ollama Cloud (ollama.com) con API key**, que
NO cobra por tokens: es una **suscripción fija mensual** (Free $0 · Pro $20/mes ·
Max $100/mes) con límites de USO por GPU-time (sesión reset 5h, semanal reset 7d),
no un tope de tokens. Por eso los modelos bajo suscripción tienen costo_usd = 0 y
se valora el consumo con `costo_referencia_usd`. Las tarifas por millón de esta
tabla aplican a proveedores de PAGO POR TOKEN (OpenAI/Gemini/Claude). Si un modelo
no está en la tabla, se usa DEFAULT.
"""

# USD por 1.000.000 de tokens: (entrada, salida)
PRECIOS_USD_POR_MILLON = {
    # OpenAI
    'gpt-4o-mini':        (0.15,  0.60),
    'gpt-4o':             (2.50, 10.00),
    'gpt-4-turbo':        (10.00, 30.00),
    'gpt-4':              (30.00, 60.00),
    'gpt-4.1':            (2.00,  8.00),
    'gpt-4.1-mini':       (0.40,  1.60),
    'gpt-3.5-turbo':      (0.50,  1.50),
    'o1-mini':            (1.10,  4.40),
    # Anthropic (Claude)
    'claude-3-5-sonnet':  (3.00, 15.00),
    'claude-3-5-haiku':   (0.80,  4.00),
    'claude-3-opus':      (15.00, 75.00),
    'claude-sonnet-4':    (3.00, 15.00),
    'claude-haiku-4':     (1.00,  5.00),
    # Google (Gemini)
    'gemini-2.5-pro':     (1.25, 10.00),
    'gemini-2.5-flash':   (0.30,  2.50),
    'gemini-1.5-flash':   (0.075, 0.30),
    'gemini-1.5-pro':     (1.25,  5.00),
    # MiniMax (USD por millón), de https://platform.minimax.io/docs/guides/pricing (revisado el 2026-11-28).
    # Imágenes: 1 imagen = 1.000 tokens de salida, así image-01 e image-01-live (0,0035 USD por imagen) cuestan 3,50
    # por millón de salida. MiniMax-M3: la tarifa estándar hasta 512k tokens de entrada. MiniMax-M2 y MiniMax-Text-01
    # ya no salen en esa página: quedan en 0 para que Modelos y precios avise «Falta el precio» y el administrador
    # lo cargue. Una fila propia en PrecioModeloIA manda sobre estos valores.
    'image-01':           (0.00,  3.50),
    'image-01-live':      (0.00,  3.50),
    # Video (API v2, 768P): 1 segundo = 1.000 tokens de salida, así 0,04 USD por segundo (H3 Lite) cuestan 40,00 por
    # millón. Hailuo se cobra por video, no por segundo: no tiene precio aquí.
    'minimax-h3':           (0.00, 80.00),
    'minimax-h3-lite':      (0.00, 40.00),
    'minimax-h3-highspeed': (0.00, 60.00),
    'minimax-m3.1-flash': (0.15,  0.60),
    'minimax-m3':         (0.30,  1.20),
    'minimax-m2':         (0.00,  0.00),
    'minimax-text-01':    (0.00,  0.00),
    # Embeddings (solo entrada; salida = 0)
    'text-embedding-3-small': (0.02, 0.0),
    'text-embedding-3-large': (0.13, 0.0),
    'text-embedding-ada-002': (0.10, 0.0),

    # ── Modelos OPEN servidos vía Ollama Cloud (ollama.com) — PAGO por token.
    #    ⚠️ ESTIMACIONES: ajusta a tu tarifa real de ollama.com. (USD por millón)
    'gemma4:31b':         (0.20, 0.60),
    'gemma4':             (0.20, 0.60),
    'gemma3':             (0.15, 0.45),
    'gemma2':             (0.15, 0.45),
    'gemma':              (0.15, 0.45),
    'ministral-3:14b':    (0.10, 0.30),
    'ministral':          (0.10, 0.30),
    'mistral':            (0.15, 0.45),
    'mixtral':            (0.30, 0.90),
    'llama3':             (0.15, 0.45),
    'llama':              (0.15, 0.45),
    'qwen':               (0.15, 0.45),
    'deepseek':           (0.30, 0.90),
    'phi':                (0.10, 0.30),
    'gpt-oss:20b':        (0.15, 0.45),
    'gpt-oss':            (0.15, 0.45),
    'ollama':             (0.15, 0.45),
}

# ── PRECIO POR UNIDAD (imágenes y video) ── ⚠️ EDITABLE: USD por imagen o por segundo de video, según `unidad`.
# Se usan al guardar un `ConsumoTokenIA` con `unidad` 'imagen' o 'segundo' (el costo queda congelado en `costo_usd`).
# Una fila exacta del modelo en `PrecioModeloIA` manda sobre esta tabla (se cobra por los tokens de salida
# equivalentes: 1 imagen o 1 segundo = 1.000 tokens). Valores revisados el 2026-12-05:
# - MiniMax image-01 / image-01-live: 0,0035 por imagen (https://platform.minimax.io/docs/guides/pricing).
# - MiniMax H3 (API v2, 768P): 0,08 / 0,04 (Lite) / 0,06 (Highspeed) por segundo, misma página.
# - Hailuo se cobra por video: ESTIMACIÓN de 0,045 por segundo (≈ 0,27 por clip de 6 s a 768P); ajústala a tu tarifa.
# - Gemini 2.5 Flash Image: ~1.290 tokens de salida a 30 USD/millón ≈ 0,039 por imagen (ai.google.dev/pricing).
# - Magnific cobra en créditos del plan, también por API (docs.magnific.com/pricing.md, consultado 2026-12-10). Plan
#   Premium mensual: 20 USD por 240.000 créditos al año ≈ 0,001 USD por crédito (el caso más caro de los planes).
#   FLUX.2 Pro 1K = 50 créditos ≈ 0,05 USD por imagen (magnific.com/pricing). Kling 2.6 Pro ≈ 45 créditos por segundo
#   sin audio ≈ 0,045 USD/s (dato sin confirmar en la página oficial, que da 403): ajústalo a lo que descuente la cuenta.
# - Magnific Google Lyria (música, pista fija de 30 s): sin confirmar. La documentación no publica los créditos por pista
#   (docs.magnific.com/pricing, 2026-12-10). ESTIMACIÓN de 0,06 USD por pista (0,002 por segundo), lo que cobra Google por
#   30 s de Lyria; ajústala a lo que descuente la cuenta.
# - Magnific Seedance 2.5 Pro 720p (video con tu producto): POR CONFIRMAR. La documentación y docs.magnific.com/pricing no publican
#   los créditos por segundo (2026-12-16). ESTIMACIÓN de 0,10 USD por segundo; ajústalo a lo que descuente la cuenta tras la primera
#   prueba real (el audio nativo y los videos de referencia pueden cambiar el precio).
# - Magnific Seedream 4.5 Edit (vista con instrucciones de texto): POR CONFIRMAR, la documentación no publica los créditos
#   (docs.magnific.com/pricing, 2026-12-15). ESTIMACIÓN de 0,04 USD por imagen, sin dato publicado (FLUX.2 Pro cuesta 0,05);
#   ajústalo a lo que descuente la cuenta tras la primera prueba real.
# - Magnific Change Camera (cambio de ángulo del producto): POR CONFIRMAR. La documentación no publica los créditos por
#   imagen (docs.magnific.com, 2026-12-15). Se estima igual que FLUX.2 Pro (50 créditos ≈ 0,05 USD) y queda en
#   `PRECIOS_POR_CONFIRMAR` para que la pantalla del administrador lo marque como estimado; ajústalo a lo que descuente la
#   cuenta tras la primera prueba real.
PRECIOS_USD_POR_UNIDAD = {
    'image-01':                (0.0035, 'imagen'),
    'image-01-live':           (0.0035, 'imagen'),
    'gemini-2.5-flash-image':  (0.039,  'imagen'),
    'gemini-2.0-flash-preview-image-generation': (0.039, 'imagen'),
    'minimax-h3':              (0.08,   'segundo'),
    'minimax-h3-lite':         (0.04,   'segundo'),
    'minimax-h3-highspeed':    (0.06,   'segundo'),
    'minimax-hailuo':          (0.045,  'segundo'),
    'hailuo':                  (0.045,  'segundo'),
    'magnific-flux-2-pro':     (0.05,   'imagen'),
    'magnific-kling-v2-6-pro': (0.045,  'segundo'),
    'magnific-google-lyria':   (0.002,  'segundo'),
    'magnific-change-camera':  (0.05,   'imagen'),
    'magnific-seedream-v4-5-edit': (0.04, 'imagen'),
    'magnific-seedance-2-5-pro': (0.10, 'segundo'),
    'magnific-sound-effects':  (0.01,   'segundo'),
    'magnific-elevenlabs-voiceover': (0.003, 'segundo'),
    'magnific-vfx':            (0.017,  'segundo'),
}
PRECIOS_POR_CONFIRMAR = ('magnific-change-camera', 'magnific-seedream-v4-5-edit', 'magnific-seedance-2-5-pro', 'magnific-google-lyria', 'magnific-sound-effects', 'magnific-elevenlabs-voiceover', 'magnific-kling-v2-6-pro', 'minimax-hailuo', 'hailuo')
# Cómo se escribe y se muestra el precio de cada modelo de unidad. Una fila de `PrecioModeloIA` de un modelo de esta tabla
# guarda en `precio_entrada` los USD por UNIDAD DE PRESENTACIÓN (imagen, segundo de video, pista o vista), no por millón de
# tokens; `precio_salida` va en 0. La pista de Lyria dura 30 s fijos: se escribe por pista y se cuenta por segundo
# (precio / 30). Quitar la fila devuelve el modelo a la estimación de esta tabla.
PRESENTACION_UNIDAD = {'magnific-google-lyria': ('por pista', 30), 'magnific-change-camera': ('por vista', 1),
                       'magnific-seedream-v4-5-edit': ('por vista (con instrucciones)', 1),
                       'magnific-sound-effects': ('por segundo de sonido', 1),
                       'magnific-elevenlabs-voiceover': ('por bloque de 10 caracteres', 1),
                       'magnific-vfx': ('por segundo de video con efecto', 1)}
ROTULO_UNIDAD = {'imagen': 'por imagen', 'segundo': 'por segundo de video'}
# Páginas oficiales de precios por proveedor (id de `crm.models.PROVEEDOR_CHOICES`), para que el administrador revise lo que
# cobra cada uno. Revisadas con curl el 2026-12-15 (respondieron 200; las de Google, OpenAI y MiniMax redirigen a la página
# de precios nueva). Ollama (5 y 8) se paga por suscripción o es local y no lleva enlace. Huawei MaaS no publica una página
# de precios propia que se pueda verificar: va el calculador general de precios de Huawei Cloud.
REVISION_ENLACES = '2026-12-15'
ENLACES_PRECIOS = {
    2: 'https://ai.google.dev/gemini-api/docs/pricing',
    3: 'https://developers.openai.com/api/docs/pricing',
    4: 'https://platform.claude.com/docs/en/about-claude/pricing',
    6: 'https://api-docs.deepseek.com/quick_start/pricing',
    7: 'https://www.huaweicloud.com/intl/en-us/pricing/calculator.html',
    9: 'https://platform.minimax.io/docs/pricing/overview',
    10: 'https://docs.magnific.com/pricing',
}
UNIDADES_NO_TOKEN = ('imagen', 'segundo')

# Precio por defecto si el modelo no está en la tabla (conservador ~ gpt-4o-mini)
DEFAULT_USD_POR_MILLON = (0.15, 0.60)

LOCAL_PREFIJOS = ()
LOCAL_SUFIJOS = ('-local', ':local')

# ── MODELO DE FACTURACIÓN DE ESTE DESPLIEGUE ────────────────────────────────
# Ollama Cloud (ollama.com) se paga con SUSCRIPCIÓN FIJA MENSUAL: el costo
# marginal por token es $0 (ya está incluido en el plan). Por eso los modelos
# servidos bajo la suscripción tienen costo_usd = 0, y para valorar el consumo
# usamos `costo_referencia_usd` (lo que costaría en un modelo de pago por token).
# Ollama Cloud NO cobra por tokens: es tarifa PLANA con límites de USO (GPU-time),
# no un tope de tokens. Planes: Free $0 · Pro $20/mes (50x uso, 3 modelos) ·
# Max $100/mes. Límites por sesión (reset 5h) y semanales (reset 7 días).
SUSCRIPCION_MENSUAL_USD = 20.0  # ⚠️ EDITA según tu plan: Free=0 / Pro=20 / Max=100
SUSCRIPCION_PREFIJOS = (
    'gemma', 'ministral', 'mistral', 'mixtral', 'llama', 'qwen',
    'deepseek', 'phi', 'gpt-oss', 'ollama',
)

# Modelo de referencia para el "costo equivalente" (lo que costaría ese mismo
# consumo en un proveedor de pago por token). Editable.
MODELO_REFERENCIA = 'gpt-4o-mini'


def es_local(modelo: str) -> bool:
    """True solo si el modelo está explícitamente marcado como on-prem/local."""
    m = (modelo or '').strip().lower()
    if not m:
        return False
    if any(m.startswith(pre) for pre in LOCAL_PREFIJOS):
        return True
    if '127.0.0.1' in m or 'localhost' in m or any(m.endswith(suf) for suf in LOCAL_SUFIJOS):
        return True
    return False


def en_suscripcion(modelo: str) -> bool:
    """True si el modelo se sirve bajo la suscripción fija (costo por token $0)."""
    m = (modelo or '').strip().lower()
    return bool(m) and any(m.startswith(pre) for pre in SUSCRIPCION_PREFIJOS)


CLAVE_CACHE_PRECIOS = 'costos_ia:precios_base'
TTL_CACHE_PRECIOS_SEG = 60


def precios_en_base():
    """{modelo en minúsculas: (entrada, salida)} de `PrecioModeloIA` (los de suscripción valen (0, 0)), con caché
    de 60 s. Si la tabla no existe o falla la lectura devuelve {} y se usa la tabla fija de este archivo."""
    from django.core.cache import cache
    try:
        precios = cache.get(CLAVE_CACHE_PRECIOS)
        if precios is None:
            from django.db import transaction
            from crm.models import PrecioModeloIA
            with transaction.atomic():
                precios = {
                    fila.modelo.strip().lower(): (0.0, 0.0) if fila.suscripcion
                    else (float(fila.precio_entrada), float(fila.precio_salida))
                    for fila in PrecioModeloIA.objects.filter(status=True)}
            cache.set(CLAVE_CACHE_PRECIOS, precios, TTL_CACHE_PRECIOS_SEG)
        return precios
    except Exception:
        try:
            cache.set(CLAVE_CACHE_PRECIOS, {}, TTL_CACHE_PRECIOS_SEG)
        except Exception:
            pass
        return {}


def limpiar_cache_precios():
    try:
        from django.core.cache import cache
        cache.delete(CLAVE_CACHE_PRECIOS)
    except Exception:
        pass


def _tarifa_en_base(m: str, solo_exacto: bool = False):
    """Precio editable del modelo: coincidencia exacta o, si no, por el prefijo más largo; None si no hay fila."""
    precios = precios_en_base()
    if _fila_unidad(m)[0] is not None:
        return None
    if m in precios:
        return precios[m]
    if solo_exacto:
        return None
    mejor = None
    for clave, precio in precios.items():
        if clave not in PRECIOS_USD_POR_UNIDAD and m.startswith(clave) and (mejor is None or len(clave) > len(mejor[0])):
            mejor = (clave, precio)
    return mejor[1] if mejor else None


def _tarifa(modelo: str):
    """Devuelve (precio_in, precio_out) por millón para un nombre de modelo,
    tolerando sufijos de fecha/versión. Orden: precio editable exacto (`PrecioModeloIA`); locales y modelos bajo
    suscripción = (0, 0); tabla fija exacta; precio editable por prefijo; tabla fija por prefijo; default."""
    m = (modelo or '').strip().lower()
    if not m:
        return DEFAULT_USD_POR_MILLON
    exacto = _tarifa_en_base(m, solo_exacto=True)
    if exacto is not None:
        return exacto
    if es_local(m) or en_suscripcion(m):
        return (0.0, 0.0)
    if m in PRECIOS_USD_POR_MILLON:
        return PRECIOS_USD_POR_MILLON[m]
    por_prefijo = _tarifa_en_base(m)
    if por_prefijo is not None:
        return por_prefijo
    # match por prefijo más largo (el nombre de la tabla es prefijo del modelo real)
    mejor = None
    for clave, precio in PRECIOS_USD_POR_MILLON.items():
        if m.startswith(clave) and (mejor is None or len(clave) > len(mejor[0])):
            mejor = (clave, precio)
    return mejor[1] if mejor else DEFAULT_USD_POR_MILLON


def costo_usd(modelo: str, tokens_entrada: int, tokens_salida: int) -> float:
    """Costo REAL en USD de una llamada según el modelo usado."""
    p_in, p_out = _tarifa(modelo)
    ti = int(tokens_entrada or 0)
    to = int(tokens_salida or 0)
    return (ti * p_in + to * p_out) / 1_000_000.0


def costo_referencia_usd(tokens_entrada: int, tokens_salida: int,
                         modelo_ref: str = None) -> float:
    """Costo EQUIVALENTE: lo que costaría ese consumo en un modelo de pago
    conocido (por defecto MODELO_REFERENCIA). Sirve para comparar proveedores."""
    ref = (modelo_ref or MODELO_REFERENCIA)
    p_in, p_out = _tarifa_en_base(ref.strip().lower()) or PRECIOS_USD_POR_MILLON.get(ref, DEFAULT_USD_POR_MILLON)
    ti = int(tokens_entrada or 0)
    to = int(tokens_salida or 0)
    return (ti * p_in + to * p_out) / 1_000_000.0


def _fila_unidad(m):
    """(clave, (USD por unidad de la tabla, unidad)) de `PRECIOS_USD_POR_UNIDAD` para el modelo `m` (minúsculas): exacta o
    por el prefijo más largo; (None, None) si no es un modelo de unidad."""
    if m in PRECIOS_USD_POR_UNIDAD:
        return m, PRECIOS_USD_POR_UNIDAD[m]
    mejor = None
    for clave, valor in PRECIOS_USD_POR_UNIDAD.items():
        if m.startswith(clave) and (mejor is None or len(clave) > len(mejor[0])):
            mejor = (clave, valor)
    return mejor if mejor else (None, None)


def es_modelo_de_unidad(modelo):
    return _fila_unidad((modelo or '').strip().lower())[0] is not None


def _precio_propio(m, clave):
    """USD por unidad de presentación que escribió el administrador (fila de `PrecioModeloIA` del modelo o de su clave en la
    tabla), o None si no escribió ninguno."""
    precios = precios_en_base()
    for candidata in (m, clave):
        if candidata in precios:
            return precios[candidata][0]
    return None


def precio_por_unidad(modelo: str, unidad: str):
    """USD por imagen o por segundo de `modelo`: el que escribió el administrador en Modelos y precios (fila de
    `PrecioModeloIA`, con la caché de 60 s; en la pista de música se escribe por pista y aquí vuelve por segundo) o, si no
    escribió ninguno, el de `PRECIOS_USD_POR_UNIDAD` (exacto o por el prefijo más largo). None si no está o es de otra unidad."""
    m = (modelo or '').strip().lower()
    if not m or unidad not in UNIDADES_NO_TOKEN:
        return None
    clave, fila = _fila_unidad(m)
    if fila is None or fila[1] != unidad:
        return None
    propio = _precio_propio(m, clave)
    if propio is None:
        return fila[0]
    return propio / PRESENTACION_UNIDAD.get(clave, ('', 1))[1]


def precio_por_confirmar(modelo):
    """True si el precio de `modelo` es una estimación sin confirmar: está en `PRECIOS_POR_CONFIRMAR` y el administrador
    todavía no escribió el suyo."""
    m = (modelo or '').strip().lower()
    clave = _fila_unidad(m)[0]
    return clave in PRECIOS_POR_CONFIRMAR and _precio_propio(m, clave) is None


def _texto_precio(valor):
    return f'{float(valor):.4f}'.rstrip('0').rstrip('.') or '0'


def filas_unidad(propias=None):
    """Lo que pinta «Precios por unidad» en Modelos y precios: una fila por modelo de `PRECIOS_USD_POR_UNIDAD` con su
    unidad de presentación, el precio estimado como sugerencia, el precio que escribió el administrador (`propias`: {modelo en
    minúsculas: fila de PrecioModeloIA}), si sigue por confirmar y el enlace oficial."""
    propias = propias or {}
    filas = []
    for clave, (precio, unidad) in PRECIOS_USD_POR_UNIDAD.items():
        rotulo, divisor = PRESENTACION_UNIDAD.get(clave, (ROTULO_UNIDAD[unidad], 1))
        propia = propias.get(clave)
        filas.append({'modelo': clave, 'rotulo': rotulo, 'sugerido': _texto_precio(precio * divisor),
                      'precio': _texto_precio(propia.precio_entrada) if propia is not None else '',
                      'propio': propia is not None, 'id': propia.pk if propia is not None else '',
                      'por_confirmar': clave in PRECIOS_POR_CONFIRMAR and propia is None,
                      'enlace': enlace_precios(clave)})
    return filas


PREFIJOS_PROVEEDOR = (('magnific-', 10), ('minimax', 9), ('image-01', 9), ('hailuo', 9), ('gemini', 2), ('gpt-', 3),
                      ('o1', 3), ('text-embedding', 3), ('claude', 4), ('deepseek-chat', 6), ('deepseek-reasoner', 6))


def enlace_precios(modelo, proveedores=None):
    """Página oficial de precios del proveedor de `modelo`, o '' si no lleva (gratuito, local o por suscripción) o no se
    conoce. `proveedores` es {modelo en minúsculas: id de proveedor} de las claves reales (`ApiKeyIA`); sin él, o sin ese modelo,
    se adivina por el nombre."""
    m = (modelo or '').strip().lower()
    proveedor = (proveedores or {}).get(m)
    if proveedor is None:
        proveedor = next((pid for prefijo, pid in PREFIJOS_PROVEEDOR if m.startswith(prefijo)), None)
    return ENLACES_PRECIOS.get(proveedor, '')


def proveedores_de(modelos):
    """{modelo en minúsculas: id de proveedor} de las claves reales (`ApiKeyIA`) de esos modelos. {} si la lectura falla."""
    try:
        from crm.models import ApiKeyIA
        bajos = {(m or '').strip().lower() for m in modelos}
        return {k.modelo.strip().lower(): k.proveedor for k in ApiKeyIA.objects.filter(status=True).only('modelo', 'proveedor')
                if k.modelo.strip().lower() in bajos}
    except Exception:
        return {}


def texto_precio_imagen(modelo):
    """Precio estimado de una imagen de `modelo` con coma decimal («0,0035», «0,04») para los avisos; 0,0035 si el
    modelo no está en la tabla."""
    precio = precio_por_unidad(modelo, 'imagen') or 0.0035
    return f'{precio:.4f}'.rstrip('0').rstrip('.').replace('.', ',')


def costo_unidades(modelo: str, unidad: str, unidades, tokens_entrada: int = 0, tokens_salida: int = 0) -> float:
    """Costo USD de imágenes o segundos de video. En un modelo de `PRECIOS_USD_POR_UNIDAD` manda el precio por unidad (el
    que escribió el administrador o el de la tabla); en otro, una fila exacta de `PrecioModeloIA` manda por tokens; si el
    modelo no tiene precio, el cálculo por tokens equivalentes."""
    m = (modelo or '').strip().lower()
    precio = precio_por_unidad(m, unidad) if es_modelo_de_unidad(m) else (
        None if _tarifa_en_base(m, solo_exacto=True) is not None else precio_por_unidad(m, unidad))
    if precio is None or unidades is None:
        return costo_usd(modelo, tokens_entrada, tokens_salida)
    return float(unidades) * precio


def costo_desde_consumo(consumo) -> float:
    """Costo USD real de un registro ConsumoTokenIA (por imagen o segundo si el registro lo dice)."""
    unidad = getattr(consumo, 'unidad', '') or 'tokens'
    if unidad in UNIDADES_NO_TOKEN:
        return costo_unidades(getattr(consumo, 'modelo', ''), unidad, getattr(consumo, 'unidades', None),
                              getattr(consumo, 'tokens_entrada', 0), getattr(consumo, 'tokens_salida', 0))
    return costo_usd(getattr(consumo, 'modelo', ''),
                     getattr(consumo, 'tokens_entrada', 0),
                     getattr(consumo, 'tokens_salida', 0))
