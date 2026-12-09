"""Registra una API key de IA global de la plataforma (`ApiKeyIA` sin perfil y con `es_global=True`) sin pasar por el
formulario del Centro de IA. Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/registrar_clave_ia.py --archivo-clave RUTA --proveedor 7 --modelo deepseek-v4.1-flash \\
      --base-url https://api-ap-southeast-1.modelarts-maas.com/v2 --alias "Huawei MaaS"   plan, no escribe
  ... --probar                       además prueba la key con una llamada mínima (no escribe)
  ... --aplicar                      crea la key
  ... --aplicar --probar             la prueba primero y solo la crea si responde
  ... --aplicar --reemplazar-clave   actualiza la global que ya tiene ese alias y proveedor

`--proveedor` acepta el número de `PROVEEDOR_CHOICES` o el nombre ("huawei", "HUAWEI MAAS", "deepseek"...).

MiniMax (`--proveedor 9`): texto (`--modelo MiniMax-M3`) o imágenes (`--modelo image-01`, una key "solo imágenes" según
`agents_ai/providers/capacidades.py`). Su base_url, si se da, debe ser https de un host oficial de MiniMax. Con `--probar`
una key de imágenes hace UNA generación 1:1 mínima (≈0,0035 USD) y muestra solo OK con las dimensiones, o el tipo y
el código del error; nunca la clave.

La clave:
- Se lee de `--archivo-clave`: un archivo regular (no un enlace simbólico) que solo su dueño puede leer (permisos 600
  o 400). Si el grupo u otros tienen cualquier permiso, no se lee. Una sola línea, sin espacios.
- Nunca se imprime: a lo sumo sus últimos 4 caracteres. Tampoco la ruta del archivo ni el campo `descripcion` (donde
  `ApiKeyIA` guarda la clave) de una key existente. Un error inesperado muestra su tipo y su texto con la clave y la
  ruta tapadas; el de la prueba, solo el tipo, el código HTTP y la categoría. Al guardar se apaga el registro SQL
  de depuración (`django.db.backends`), que llevaría la clave en los parámetros.

Qué crea, y nada más: una `ApiKeyIA` sin perfil, `es_global=True`, activa (`estado=True`), no predeterminada
(`es_default=False`), sin `usar_para_embeddings`, sin respaldo, sin tope y sin agentes. `save()` le genera el
`webservice_token`, que no se muestra. El alias lo ven todos los clientes en el selector "Key de respaldo" del Centro
de IA (`ApiKeyIAForm._limitar_respaldos`).

Validación, sin el formulario: `ApiKeyIA.full_clean()` sin el campo `modelo` (incluye `ApiKeyIA.clean()`) y las reglas
de `ApiKeyIAForm.clean()`: prefijo del modelo por proveedor (`crm.forms._PREFIJO_MODELO_POR_PROVEEDOR`; Huawei MaaS no
tiene), base_url obligatoria donde el formulario la exige (`_PROVEEDORES_REQUIEREN_BASE_URL`) y descartada en Gemini,
OpenAI, Claude y Ollama. El modelo no se compara con sus choices (`MODELOS_DISPONIBLES`): la columna es un varchar(100)
libre, el runtime pasa el texto tal cual al proveedor y el formulario rechazaría un modelo nuevo (agregarlo a la lista
cambia el estado del modelo y pide una migración). Además se exige https en la base_url (http solo en Ollama local).

Idempotente: si ya hay una global activa con ese alias (sin distinguir mayúsculas) y proveedor, no crea otra. Si su
clave, modelo, base_url y estado coinciden, no hay nada que aplicar; si no, avisa y solo la actualiza con
`--reemplazar-clave`, que cambia clave, modelo y base_url, la deja activa y borra `msgerror`, sin tocar predeterminada,
embeddings, respaldo, tope ni agentes.

`--probar` hace una llamada mínima ("Responde solo: OK", 10 tokens de salida) con
`crm.view_mientrenamiento._construir_llm_prueba`, el mismo constructor que usa el botón Probar
(`_probar_apikey_simple`): `get_provider(proveedor).get_llm(...)` con la clave, el modelo y la base_url de la key. Va
ANTES de guardar y sobre la key en memoria: si falla no se escribe nada, tampoco con `--aplicar`. No llama a
`_probar_apikey_simple` porque esa función guarda en la base (estado y msgerror) y devuelve el texto crudo del error.
Las keys globales no aparecen en el Centro de IA, así que esta es la forma de probarlas.

La vista previa muestra la URL final del chat y avisa:
- si la base termina en una versión distinta de /v1 (p. ej. /v2): `OpenAICompatProvider._resolver_base_url` agrega
  /v1, así que el chat iría a .../v2/v1/chat/completions;
- si `crm/costos_ia` cuenta el modelo a 0 USD (sin fila propia en `PrecioModeloIA`, un modelo que empieza con
  "deepseek" cae en la regla de suscripción);
- si ninguna global activa es predeterminada: `crm.ia_config.resolver_key_default` (clasificación de comentarios en una
  sesión sin agente o de un agente sin keys activas) elegiría la global más nueva, que sería esta.

Salida: 0 bien o nada que aplicar; 1 error inesperado; 2 datos inválidos o la key ya existe distinta; 3 la prueba
falló. Ver .ai/docs/agents_ai_entrenamiento.md § 8.5; pruebas en scripts/test_registrar_clave_ia.py.
"""
import argparse
import contextlib
import errno
import hmac
import logging
import os
import re
import stat
import sys
import time

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAMANO_MAXIMO_ARCHIVO = 4096
PROMPT_PRUEBA = 'Responde solo: OK'
TOKENS_PRUEBA = 10
SUFIJO_CHAT = '/chat/completions'
PROVEEDORES_SIN_BASE_URL = (2, 3, 4, 5)
PROVEEDORES_CON_HTTP = (8,)
CATEGORIAS = {
    'cuota': 'sin cupo o con límite de uso',
    'autenticacion': 'clave inválida o sin permisos',
    'modelo': 'el modelo o la ruta no existen (revisa la URL final de arriba)',
    'conexion': 'no hubo respuesta: conexión, DNS o tiempo de espera',
    'error': 'otro error del proveedor',
}


class ErrorEntrada(Exception):
    """Dato inválido. El mensaje se imprime tal cual: nunca lleva la clave ni la ruta del archivo."""


class _Lector(argparse.ArgumentParser):
    def error(self, message):
        raise ErrorEntrada('Falta el valor de una opción. Revisa el uso al inicio de scripts/registrar_clave_ia.py.')


def preparar_django():
    sys.path.insert(0, PROYECTO)
    os.chdir(PROYECTO)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def leer_argumentos(argv):
    lector = _Lector(add_help=False, allow_abbrev=False)
    for opcion in ('--archivo-clave', '--proveedor', '--modelo', '--base-url', '--alias'):
        lector.add_argument(opcion, default=None)
    for opcion in ('--aplicar', '--probar', '--reemplazar-clave'):
        lector.add_argument(opcion, action='store_true')
    argumentos, sobrantes = lector.parse_known_args(argv)
    if sobrantes:
        raise ErrorEntrada('Hay argumentos que no se reconocen (no se muestran, por si alguno fuera la clave).')
    faltan = [opcion for opcion, valor in (('--archivo-clave', argumentos.archivo_clave),
                                            ('--proveedor', argumentos.proveedor), ('--modelo', argumentos.modelo),
                                            ('--alias', argumentos.alias)) if not (valor or '').strip()]
    if faltan:
        raise ErrorEntrada('Faltan opciones obligatorias: ' + ', '.join(faltan) + '.')
    return argumentos


def _normalizar(texto):
    return re.sub(r'[\s_-]+', ' ', (texto or '').strip().lower())


def resolver_proveedor(valor):
    """Id de `PROVEEDOR_CHOICES` a partir del número, la etiqueta ("HUAWEI MAAS") o el nombre interno ("huawei")."""
    from agents_ai.providers import PROVEEDOR_ID_TO_NAME
    from crm.models import PROVEEDOR_CHOICES
    nombres = {}
    for pk, etiqueta in PROVEEDOR_CHOICES:
        nombres[str(pk)] = nombres[_normalizar(etiqueta)] = pk
        if pk in PROVEEDOR_ID_TO_NAME:
            nombres[_normalizar(PROVEEDOR_ID_TO_NAME[pk])] = pk
    pk = nombres.get(_normalizar(valor))
    if pk is None or pk not in PROVEEDOR_ID_TO_NAME:
        opciones = ', '.join(f'{pk} ({etiqueta})' for pk, etiqueta in PROVEEDOR_CHOICES)
        raise ErrorEntrada(f'Proveedor desconocido. Usa el número o el nombre de uno de estos: {opciones}.')
    return pk


def leer_clave(ruta):
    """(clave, permisos en octal) del archivo `ruta`: regular, solo legible por su dueño, una línea sin espacios.

    Abre sin seguir enlaces simbólicos y revisa el archivo ya abierto, así no puede cambiar entre la revisión y la
    lectura. Los mensajes de error no llevan la ruta."""
    try:
        descriptor = os.open(ruta, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ErrorEntrada('El archivo de la clave es un enlace simbólico: indica la ruta del archivo real.') from None
        motivo = {errno.ENOENT: 'no existe', errno.EACCES: 'no hay permiso para leerlo'}.get(
            exc.errno, os.strerror(exc.errno or 0))
        raise ErrorEntrada(f'No se pudo abrir el archivo de la clave: {motivo}.') from None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ErrorEntrada('El archivo de la clave no es un archivo regular.')
        permisos = stat.S_IMODE(info.st_mode)
        if permisos & 0o077:
            raise ErrorEntrada(f'El archivo de la clave tiene permisos {permisos:o}: el grupo u otros pueden leerlo o '
                               'cambiarlo. Déjalo con chmod 600 y vuelve a correr el script.')
        if info.st_size > TAMANO_MAXIMO_ARCHIVO:
            raise ErrorEntrada('El archivo de la clave es demasiado grande para tener solo una clave.')
        datos = os.read(descriptor, TAMANO_MAXIMO_ARCHIVO + 1)
    finally:
        os.close(descriptor)
    try:
        clave = datos.decode('utf-8').strip()
    except UnicodeDecodeError:
        raise ErrorEntrada('El archivo de la clave no es texto UTF-8.') from None
    if not clave:
        raise ErrorEntrada('El archivo de la clave está vacío.')
    if any(caracter.isspace() or not caracter.isprintable() for caracter in clave):
        raise ErrorEntrada('El archivo de la clave debe tener una sola línea con la clave, sin espacios.')
    return clave, f'{permisos:o}'


def enmascarar(clave):
    """A lo sumo los últimos 4 caracteres de la clave, y solo si es larga."""
    return f'****{clave[-4:]}' if len(clave) >= 12 else '****'


def _tapar(texto, secretos):
    """Tapa cada secreto (la clave y la ruta del archivo, y el nombre del archivo si es largo) en un texto."""
    for secreto in secretos:
        nombre = os.path.basename(secreto)
        for variante in (secreto, nombre if len(nombre) >= 8 else ''):
            if variante and len(variante) >= 4:
                texto = texto.replace(variante, '****')
    return texto


def _texto_validacion(exc):
    detalle = getattr(exc, 'message_dict', None) or {'': exc.messages}
    return '; '.join((f'{campo}: ' if campo and campo != '__all__' else '') + ' '.join(mensajes)
                     for campo, mensajes in detalle.items())


def construir_key(proveedor, modelo, base_url, alias, clave):
    """La `ApiKeyIA` en memoria, validada sin el formulario. Devuelve (key, avisos)."""
    from django.core.exceptions import ValidationError
    from django.core.validators import URLValidator
    from crm.forms import _NOMBRE_PROVEEDOR, _PREFIJO_MODELO_POR_PROVEEDOR, _PROVEEDORES_REQUIEREN_BASE_URL
    from crm.models import ApiKeyIA
    avisos = []
    modelo, base_url, alias = modelo.strip(), (base_url or '').strip(), alias.strip()
    nombre = _NOMBRE_PROVEEDOR.get(proveedor, 'el proveedor')
    if not re.fullmatch(r'\S{1,100}', modelo):
        raise ErrorEntrada('El modelo debe tener entre 1 y 100 caracteres, sin espacios.')
    if proveedor == 9 and base_url:
        from agents_ai.providers.minimax import base_permitida
        if not base_permitida(base_url):
            raise ErrorEntrada('La base_url de MiniMax debe ser https y de un host oficial (api.minimax.io).')
    prefijo = _PREFIJO_MODELO_POR_PROVEEDOR.get(proveedor)
    if prefijo and not modelo.startswith(prefijo):
        raise ErrorEntrada(f'El modelo no es compatible con {nombre}: debe empezar con "{prefijo}".')
    from agents_ai.providers.minimax import MODELOS_IMAGEN_MINIMAX, modelo_compatible
    if proveedor == 9 and not modelo_compatible(modelo):
        raise ErrorEntrada('El modelo no es compatible con MiniMax: debe empezar con "MiniMax-" o ser image-01.')
    if proveedor != 9 and modelo in MODELOS_IMAGEN_MINIMAX:
        raise ErrorEntrada(f'El modelo {modelo} solo se usa con MiniMax.')
    if proveedor in PROVEEDORES_SIN_BASE_URL and base_url:
        avisos.append(f'{nombre} no usa base_url (el formulario la descarta): se guarda vacía.')
        base_url = ''
    if proveedor in _PROVEEDORES_REQUIEREN_BASE_URL and not base_url:
        raise ErrorEntrada(f'{nombre} requiere la base_url del despliegue (--base-url).')
    if base_url:
        esquemas = ['http', 'https'] if proveedor in PROVEEDORES_CON_HTTP else ['https']
        try:
            URLValidator(schemes=esquemas)(base_url)
        except ValidationError:
            raise ErrorEntrada(f'La base_url no es una URL válida con {" o ".join(esquemas)}.') from None
    key = ApiKeyIA(perfil=None, es_global=True, estado=True, es_default=False, usar_para_embeddings=False,
                   proveedor=proveedor, modelo=modelo, base_url=base_url, alias=alias, descripcion=clave)
    try:
        key.full_clean(exclude=['modelo'])
    except ValidationError as exc:
        raise ErrorEntrada('La key no pasa la validación de ApiKeyIA: ' + _texto_validacion(exc)) from None
    return key, avisos


def url_final_de_chat(proveedor, base_url, modelo=''):
    """URL a la que la plataforma enviará el chat, o None si la arma el SDK del proveedor."""
    from agents_ai.providers import get_provider
    from agents_ai.providers.capacidades import no_responde_chat
    if no_responde_chat(modelo):
        return None
    resolver = getattr(get_provider(proveedor), '_resolver_base_url', None)
    return resolver(base_url or None) + SUFIJO_CHAT if resolver else None


def avisos_de_configuracion(key):
    from crm import costos_ia
    from crm.models import ApiKeyIA
    avisos = []
    url = url_final_de_chat(key.proveedor, key.base_url, key.modelo)
    base = key.base_url.rstrip('/')
    if url and re.search(r'/v\d+$', base) and url != base + SUFIJO_CHAT:
        avisos.append(f'la plataforma agrega /v1 a esa base_url: el chat irá a {url} y no a {base}{SUFIJO_CHAT}. '
                      'Si el proveedor publica el endpoint en esa base, hace falta cambiar _resolver_base_url en '
                      'agents_ai/providers/openai_compat.py antes de usar la key; o registra la base sin la versión '
                      'si el proveedor también sirve el modelo en /v1 (compruébalo con --probar).')
    if costos_ia.costo_usd(key.modelo, 1_000_000, 1_000_000) == 0:
        avisos.append(f'crm/costos_ia cuenta "{key.modelo}" a 0 USD (sin fila propia en PrecioModeloIA cae en la regla '
                      'de suscripción o local). Si no es así, carga su precio en Centro de IA > Precios y topes.')
    from agents_ai.providers.capacidades import no_responde_chat
    if (not no_responde_chat(key.modelo)
            and not ApiKeyIA.objects.filter(es_global=True, estado=True, status=True, es_default=True).exists()):
        avisos.append('ninguna key global activa está marcada por defecto: crm.ia_config.resolver_key_default '
                      '(clasificación de comentarios en una sesión sin agente, o de un agente sin keys activas) '
                      'elegiría la global más nueva, que sería esta.')
    return avisos


def buscar_existentes(proveedor, alias):
    from crm.models import ApiKeyIA
    return list(ApiKeyIA.objects.filter(es_global=True, perfil__isnull=True, status=True, proveedor=proveedor,
                                        alias__iexact=alias).order_by('id'))


def diferencias(existente, key):
    """Qué cambiaría en `existente` para quedar como `key`. Compara la clave sin imprimirla."""
    cambios = []
    if not hmac.compare_digest((existente.descripcion or '').encode('utf-8'), key.descripcion.encode('utf-8')):
        cambios.append('clave')
    if (existente.modelo or '') != key.modelo:
        cambios.append('modelo')
    if (existente.base_url or '') != key.base_url:
        cambios.append('base_url')
    if not existente.estado:
        cambios.append('estado (está inactiva)')
    return cambios


def decidir(existentes, key, reemplazar):
    """(acción, key existente o None, cambios). Acción: crear, igual, distinta, actualizar o ambigua."""
    if len(existentes) > 1:
        return 'ambigua', None, []
    if not existentes:
        return 'crear', None, []
    cambios = diferencias(existentes[0], key)
    if not cambios:
        return 'igual', existentes[0], []
    return ('actualizar' if reemplazar else 'distinta'), existentes[0], cambios


def mostrar_plan(key, clave, permisos, accion, existente, cambios, existentes):
    from agents_ai.providers import MODELOS_DISPONIBLES, PROVEEDOR_ID_TO_NAME
    fuera_de_lista = '' if key.modelo in dict(MODELOS_DISPONIBLES) else ' (no está en la lista del formulario; se guarda igual)'
    print(f'Proveedor: {key.proveedor} · {key.get_proveedor_display()} ({PROVEEDOR_ID_TO_NAME[key.proveedor]})')
    print(f'Modelo: {key.modelo}{fuera_de_lista}')
    print(f'Base URL: {key.base_url or "(la del proveedor)"}')
    url = url_final_de_chat(key.proveedor, key.base_url, key.modelo)
    if url:
        print(f'URL final del chat: {url}')
    from agents_ai.providers.capacidades import es_modelo_imagen
    if es_modelo_imagen(key.modelo):
        print('Tipo: solo imágenes (no responde chats; 1 imagen = 1.000 tokens de salida en consumo y topes).')
    print(f'Alias: {key.alias}')
    print(f'Clave: {enmascarar(clave)} (archivo con permisos {permisos})')
    print('Alcance: global (sin perfil), activa, no predeterminada, sin embeddings, sin respaldo, sin tope y sin agentes.')
    if accion == 'crear':
        print('Acción: se crea una key global nueva.')
    elif accion == 'igual':
        print(f'Acción: ninguna; la key global id {existente.id} ya tiene ese alias y proveedor y es igual a esta.')
    elif accion == 'distinta':
        print(f'Acción: ninguna; la key global id {existente.id} ya tiene ese alias y proveedor y cambiaría: '
              f'{", ".join(cambios)}. Para actualizarla: --aplicar --reemplazar-clave.')
    elif accion == 'actualizar':
        print(f'Acción: se actualiza la key global id {existente.id} ({", ".join(cambios)}); queda activa.')
    else:
        print(f'Acción: ninguna; hay {len(existentes)} keys globales activas con ese alias y proveedor '
              f'(ids {", ".join(str(e.id) for e in existentes)}). Resuélvelo a mano.')


def _categoria_error(exc, codigo):
    """Las categorías de `_probar_apikey_simple` (cuota, autenticación, modelo). Manda el código HTTP; el texto del
    error (nunca impreso) solo decide cuando no hay código o es otro 4xx."""
    por_codigo = {429: 'cuota', 401: 'autenticacion', 403: 'autenticacion', 404: 'modelo'}
    if codigo in por_codigo:
        return por_codigo[codigo]
    if codigo is not None and codigo >= 500:
        return 'error'
    texto = str(exc).lower()
    if any(marca in texto for marca in (
            'quota', 'rate limit', 'resource has been exhausted', 'too many requests', 'credit balance is too low')):
        return 'cuota'
    if any(marca in texto for marca in ('unauthenticated', 'permission denied', 'invalid x-api-key')) or (
            'api key' in texto and ('invalid' in texto or 'not valid' in texto)):
        return 'autenticacion'
    if ('not found' in texto and 'model' in texto) or 'does not exist' in texto:
        return 'modelo'
    nombre = type(exc).__name__
    if codigo is None and ('Connect' in nombre or 'Timeout' in nombre):
        return 'conexion'
    return 'error'


def _codigo_http(exc):
    """Código HTTP de la respuesta del proveedor, si la hubo (openai 1+: status_code; 0.x: http_status)."""
    actual, saltos = exc, 0
    while actual is not None and saltos < 4:
        for valor in (getattr(actual, 'status_code', None), getattr(actual, 'http_status', None),
                      getattr(getattr(actual, 'response', None), 'status_code', None)):
            if isinstance(valor, int):
                return valor
        actual, saltos = actual.__cause__ or actual.__context__, saltos + 1
    return None


def probar_imagen(key):
    """UNA generación mínima (1:1, un solo prompt corto) con el cliente de `agents_ai/generacion_imagen.py`. Solo
    imprime OK con las dimensiones, o el tipo y el código del error: nunca la clave ni el texto del proveedor."""
    import io
    from agents_ai.generacion_imagen import ErrorImagen, solicitar_imagen
    from PIL import Image
    inicio = time.monotonic()
    try:
        datos = solicitar_imagen(key, 'Un círculo rojo sobre fondo blanco', '1:1')
        with Image.open(io.BytesIO(datos)) as imagen:
            ancho, alto = imagen.size
    except ErrorImagen as exc:
        codigo = f' · código {exc.codigo}' if exc.codigo else ''
        return False, f'PRUEBA: FALLÓ · imagen · {exc.categoria}{codigo}.'
    except Exception as exc:
        return False, f'PRUEBA: FALLÓ · imagen · {type(exc).__name__}.'
    return True, f'PRUEBA: OK (imagen {ancho}x{alto}, {int((time.monotonic() - inicio) * 1000)} ms).'


def probar(key):
    """Llamada mínima por el constructor del botón Probar. Devuelve (ok, línea para imprimir sin datos crudos)."""
    from agents_ai.providers.capacidades import es_modelo_imagen, es_modelo_video
    if es_modelo_video(key.modelo):
        return False, 'Sin probar: la prueba de video llega con la integración.'
    if es_modelo_imagen(key.modelo):
        return probar_imagen(key)
    from crm.view_mientrenamiento import _construir_llm_prueba
    inicio = time.monotonic()
    try:
        _construir_llm_prueba(key, key.modelo, max_tokens=TOKENS_PRUEBA).invoke(PROMPT_PRUEBA)
    except Exception as exc:
        codigo = _codigo_http(exc)
        texto_codigo = f'HTTP {codigo}' if codigo else 'sin código HTTP'
        return False, f'PRUEBA: FALLÓ · {type(exc).__name__} · {texto_codigo} · {CATEGORIAS[_categoria_error(exc, codigo)]}.'
    return True, f'PRUEBA: OK ({int((time.monotonic() - inicio) * 1000)} ms).'


@contextlib.contextmanager
def _sin_registro_sql():
    registro = logging.getLogger('django.db.backends')
    nivel = registro.level
    registro.setLevel(logging.INFO)
    try:
        yield
    finally:
        registro.setLevel(nivel)


def aplicar(key, reemplazar):
    """Crea la key o, con `reemplazar`, actualiza la existente, en una transacción. Devuelve (key guardada, resultado)."""
    from django.core.exceptions import ValidationError
    from django.db import transaction
    with transaction.atomic(), _sin_registro_sql():
        accion, existente, _cambios = decidir(buscar_existentes(key.proveedor, key.alias), key, reemplazar)
        if accion == 'crear':
            key.save()
            return key, 'creada'
        if accion != 'actualizar':
            raise ErrorEntrada('La key cambió mientras corría el script; vuelve a ver el plan.')
        from agents_ai.providers.capacidades import no_responde_chat
        if no_responde_chat(key.modelo) and not no_responde_chat(existente.modelo) and (
                existente.agentesia_set.filter(status=True).exists() or existente.configuraciones_que_usan.exists()):
            raise ErrorEntrada('La key existente responde chats (agentes o API key de IA del sistema) y una key de '
                               'imágenes o de video no los responde: regístrala con otro alias.')
        problema = existente.problema_como_respaldo(key.modelo)
        if problema:
            raise ErrorEntrada(problema)
        existente.descripcion, existente.modelo, existente.base_url = key.descripcion, key.modelo, key.base_url
        existente.estado, existente.msgerror = True, None
        try:
            existente.full_clean(exclude=['modelo'])
        except ValidationError as exc:
            raise ErrorEntrada('La key no pasa la validación de ApiKeyIA: ' + _texto_validacion(exc)) from None
        existente.save()
        return existente, 'actualizada'


def ejecutar(argv, secretos):
    argumentos = leer_argumentos(argv)
    secretos.append(argumentos.archivo_clave)
    proveedor = resolver_proveedor(argumentos.proveedor)
    clave, permisos = leer_clave(argumentos.archivo_clave)
    secretos.append(clave)
    key, avisos = construir_key(proveedor, argumentos.modelo, argumentos.base_url, argumentos.alias, clave)
    existentes = buscar_existentes(key.proveedor, key.alias)
    accion, existente, cambios = decidir(existentes, key, argumentos.reemplazar_clave)
    mostrar_plan(key, clave, permisos, accion, existente, cambios, existentes)
    for aviso in avisos + avisos_de_configuracion(key):
        print('AVISO: ' + aviso)
    if argumentos.probar:
        from crm import ia_disponible
        with ia_disponible.autorizar_sistema('script_de_prueba'):
            ok, linea = probar(key)
        print(linea)
        if not ok:
            print('No se escribió nada.')
            return 3
    if not argumentos.aplicar:
        sugerencia = '' if argumentos.probar else ' (con --probar la prueba antes de guardar)'
        print(f'\nModo vista previa: no se escribió nada. Para aplicar: --aplicar{sugerencia}')
        return 0
    if accion == 'igual':
        print('\nNada que aplicar: la key global ya está registrada así.')
        return 0
    if accion in ('distinta', 'ambigua'):
        print('\nNo se aplicó: ' + ('usa --reemplazar-clave para actualizar la key existente.' if accion == 'distinta'
                                    else 'hay más de una key global con ese alias y proveedor.'))
        return 2
    guardada, resultado = aplicar(key, argumentos.reemplazar_clave)
    print(f'\nAPLICADO: key global id {guardada.id} {resultado} ({guardada.get_proveedor_display()} · '
          f'{guardada.modelo}, alias "{guardada.alias}").')
    from agents_ai.providers.capacidades import es_modelo_imagen
    if es_modelo_imagen(guardada.modelo):
        print('Para usarla: Configurar IA > Claves por defecto > Clave de imágenes.')
    return 0


def main(argv):
    secretos = []
    try:
        return ejecutar(argv, secretos)
    except ErrorEntrada as exc:
        print('ERROR: ' + _tapar(str(exc), secretos))
        return 2
    except Exception as exc:
        print(f'ERROR inesperado ({type(exc).__name__}): {_tapar(str(exc), secretos)[:300]}')
        return 1


if __name__ == '__main__':
    preparar_django()
    sys.exit(main(sys.argv[1:]))
