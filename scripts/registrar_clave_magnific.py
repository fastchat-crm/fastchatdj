"""Registra la clave de Magnific como clave global de la plataforma (`ApiKeyIA` sin perfil, proveedor 10) y, si se pide,
la deja como clave de imágenes y/o de video de la plataforma (`crm/claves_defecto.py`). Pedido del dueño (2026-12-09):
«regístrala, que funcione Magnific como proveedor así como las otras». Por defecto solo muestra el plan; no escribe.

La clave NUNCA va en un archivo ni en un argumento: se lee solo de la variable de entorno `MAGNIFIC_API_KEY`. En
pantalla y en el respaldo solo aparecen sus últimos 4 caracteres. El modelo base sale de `MAGNIFIC_MODELO` (acepta el
nombre del catálogo, `magnific-flux-2-pro` / `magnific-kling-v2-6-pro`, o el de la API, `text-to-image/flux-2-pro` /
`image-to-video/kling-v2-6-pro`); por defecto FLUX.2 Pro (imágenes).

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  MAGNIFIC_API_KEY='…' python scripts/registrar_clave_magnific.py --usar-para imagenes,video            plan
  MAGNIFIC_API_KEY='…' python scripts/registrar_clave_magnific.py --usar-para imagenes,video --probar   + prueba
  MAGNIFIC_API_KEY='…' python scripts/registrar_clave_magnific.py --usar-para imagenes,video --probar --aplicar
  python scripts/registrar_clave_magnific.py --revertir RESPALDO

Qué hace:
- Una `ApiKeyIA` global por modelo (cada una guarda un solo modelo, como las «hermanas» de MiniMax): la de imágenes
  (FLUX.2 Pro) y, con `video` en `--usar-para` o si el modelo base es de video, la de video (Kling 2.6 Pro). Si ya hay
  una global activa de Magnific con ese modelo, la actualiza (clave nueva, activa) en vez de crear otra. Se guarda con
  `save()`, el mismo camino del formulario del Centro de IA, así que la clave queda cifrada.
- `--usar-para`: la deja como clave de la plataforma para esas funciones (`claves_defecto.guardar`), solo si
  `claves_defecto.problema` no pone reparos (video solo con un modelo de video).
- `--probar`: antes de escribir, una consulta mínima a la API que no genera nada (`verificar_clave`); si falla,
  muestra la categoría y el código, y no guarda.
- `--revertir`: desactiva las claves creadas, vuelve a poner las claves por defecto anteriores y deja las actualizadas
  con su estado anterior. La clave anterior de una actualizada no se guarda en el respaldo (sería guardar un secreto):
  para volver a ella hay que pegarla de nuevo en el Centro de IA.
El respaldo va a DIRECTORIO_RESPALDO con permisos 600.
"""
import contextlib
import json
import logging
import os
import re
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/clave_magnific'
VARIABLE_CLAVE = 'MAGNIFIC_API_KEY'
VARIABLE_MODELO = 'MAGNIFIC_MODELO'
PROVEEDOR = 10
FUNCIONES = ('imagenes', 'video')
ALIAS = {'imagenes': 'Magnific · imágenes', 'video': 'Magnific · video'}
CLAVE_VALIDA = re.compile(r'^\S{8,300}$')


class ErrorEntrada(Exception):
    pass


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def modelos_por_funcion():
    from agents_ai.providers import magnific
    return {'imagenes': magnific.MODELO_IMAGEN, 'video': magnific.MODELO_VIDEO}


def resolver_modelo(texto):
    """Modelo del catálogo para `texto` (nombre del catálogo o de la API); vacío = FLUX.2 Pro."""
    from agents_ai.providers import magnific
    equivalencias = {'': magnific.MODELO_IMAGEN, magnific.MODELO_IMAGEN: magnific.MODELO_IMAGEN,
                     magnific.MODELO_VIDEO: magnific.MODELO_VIDEO, 'text-to-image/flux-2-pro': magnific.MODELO_IMAGEN,
                     'flux-2-pro': magnific.MODELO_IMAGEN, 'image-to-video/kling-v2-6-pro': magnific.MODELO_VIDEO,
                     'kling-v2-6-pro': magnific.MODELO_VIDEO}
    modelo = equivalencias.get((texto or '').strip())
    if modelo is None:
        raise ErrorEntrada(f'{VARIABLE_MODELO} no es un modelo de Magnific integrado: usa text-to-image/flux-2-pro o '
                           'image-to-video/kling-v2-6-pro.')
    return modelo


def leer_clave(entorno=os.environ):
    clave = (entorno.get(VARIABLE_CLAVE) or '').strip()
    if not clave:
        raise ErrorEntrada(f'Falta la variable de entorno {VARIABLE_CLAVE}.')
    if not clave.isascii() or not CLAVE_VALIDA.match(clave):
        raise ErrorEntrada(f'{VARIABLE_CLAVE} no parece una clave: solo letras, números y signos sin espacios ni '
                           f'puntos suspensivos, de 8 a 300 caracteres. Pega la clave completa del panel de Magnific.')
    return clave


def enmascarar(clave):
    return '…' + clave[-4:]


def leer_argumentos(argv):
    opciones = {'aplicar': '--aplicar' in argv, 'probar': '--probar' in argv, 'revertir': None, 'usar_para': []}
    for nombre in ('--usar-para', '--revertir'):
        if nombre in argv:
            posicion = argv.index(nombre) + 1
            if posicion >= len(argv):
                raise ErrorEntrada(f'Falta el valor de {nombre}.')
            opciones[nombre.lstrip('-').replace('-', '_')] = argv[posicion]
    if opciones['usar_para']:
        pedidas = [f.strip() for f in str(opciones['usar_para']).split(',') if f.strip()]
        malas = [f for f in pedidas if f not in FUNCIONES]
        if malas:
            raise ErrorEntrada(f'--usar-para acepta {", ".join(FUNCIONES)}; no entiendo: {", ".join(malas)}.')
        opciones['usar_para'] = list(dict.fromkeys(pedidas))
    return opciones


def plan(clave, modelo_base, usar_para):
    """[(funcion, modelo, existente o None, accion)] con accion 'crear', 'actualizar' o 'sin cambios'."""
    from agents_ai.providers.capacidades import tipo_de_modelo
    from crm.models import ApiKeyIA
    por_funcion = modelos_por_funcion()
    funciones = list(dict.fromkeys([tipo_de_modelo(modelo_base)] + list(usar_para)))
    filas = []
    for funcion in funciones:
        modelo = por_funcion[funcion]
        existente = (ApiKeyIA.objects.filter(status=True, es_global=True, perfil__isnull=True, proveedor=PROVEEDOR,
                                             modelo=modelo).order_by('id').first())
        if existente is None:
            accion = 'crear'
        elif existente.descripcion != clave or not existente.estado:
            accion = 'actualizar'
        else:
            accion = 'sin cambios'
        filas.append((funcion, modelo, existente, accion))
    return filas


def por_defecto_actual(funcion):
    from crm import claves_defecto
    from seguridad.models import ParametroSistema
    return str(ParametroSistema.valor_de(claves_defecto.PARAMETRO[funcion], '') or '')


@contextlib.contextmanager
def sin_registro_sql():
    registro = logging.getLogger('django.db.backends')
    nivel = registro.level
    registro.setLevel(logging.INFO)
    try:
        yield
    finally:
        registro.setLevel(nivel)


def aplicar(clave, filas, usar_para, directorio=None):
    """Crea o actualiza las claves y fija las de la plataforma. Devuelve la ruta del respaldo."""
    from django.core.exceptions import ValidationError
    from django.db import transaction
    from crm import claves_defecto
    from crm.models import ApiKeyIA
    respaldo = {'creadas': [], 'actualizadas': [], 'por_defecto_antes': {}, 'ultimos4': clave[-4:]}
    with transaction.atomic(), sin_registro_sql():
        guardadas = {}
        for funcion, modelo, existente, accion in filas:
            if accion == 'crear':
                key = ApiKeyIA(perfil=None, es_global=True, estado=True, es_default=False, usar_para_embeddings=False,
                               proveedor=PROVEEDOR, modelo=modelo, base_url='', alias=ALIAS[funcion], descripcion=clave)
                try:
                    key.full_clean(exclude=['modelo'])
                except ValidationError as exc:
                    raise ErrorEntrada(f'La clave no pasa la validación de ApiKeyIA ({len(exc.messages)} errores).') from None
                key.save()
                respaldo['creadas'].append(key.pk)
            elif accion == 'actualizar':
                key = ApiKeyIA.objects.select_for_update().get(pk=existente.pk)
                respaldo['actualizadas'].append({'id': key.pk, 'estado_antes': bool(key.estado)})
                key.descripcion, key.estado, key.msgerror = clave, True, None
                key.save()
            else:
                key = existente
            guardadas[funcion] = key
        for funcion in usar_para:
            key = guardadas[funcion]
            problema = claves_defecto.problema(key, funcion)
            if problema:
                raise ErrorEntrada(f'No se puede usar para {funcion}: {problema}')
            respaldo['por_defecto_antes'][funcion] = por_defecto_actual(funcion)
            claves_defecto.guardar(funcion, str(key.pk))
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'clave_magnific_{datetime.now():%Y%m%d_%H%M%S_%f}.json')
    with open(ruta, 'w') as archivo:
        json.dump(respaldo, archivo)
    os.chmod(ruta, 0o600)
    return ruta


def revertir(ruta):
    from django.db import transaction
    from crm import claves_defecto
    from crm.models import ApiKeyIA
    with open(ruta) as archivo:
        datos = json.load(archivo)
    if not isinstance(datos.get('creadas'), list) or not isinstance(datos.get('por_defecto_antes'), dict):
        raise ErrorEntrada('El respaldo no tiene el formato esperado: no se cambió nada.')
    with transaction.atomic():
        for funcion, valor in datos['por_defecto_antes'].items():
            if funcion in FUNCIONES:
                claves_defecto.guardar(funcion, str(valor or ''))
        ApiKeyIA.objects.filter(pk__in=[pk for pk in datos['creadas'] if isinstance(pk, int)],
                                proveedor=PROVEEDOR).update(status=False, estado=False)
        for fila in datos.get('actualizadas') or []:
            ApiKeyIA.objects.filter(pk=int(fila['id']), proveedor=PROVEEDOR).update(estado=bool(fila['estado_antes']))
    return len(datos['creadas']), len(datos.get('actualizadas') or [])


TAREA_INEXISTENTE = '00000000-0000-0000-0000-000000000000'


def verificar_clave(clave):
    """Prueba barata de una clave NUEVA, antes de guardarla y sin generar nada: consulta una tarea que no existe. 200 o
    404 = la clave entra; 401/403 = 'autenticacion'. No pasa por `exigir_clave` porque todavía no es una `ApiKeyIA` de
    la plataforma (por eso este script es una excepción en `crm/test_control_ia_plataforma.EXCEPCIONES`). Supuesto
    pendiente de confirmar con una clave real: Magnific responde 404 a una tarea desconocida de una clave válida."""
    import requests
    from agents_ai.providers import magnific
    ruta = magnific.RUTAS[magnific.MODELO_IMAGEN][1]
    try:
        respuesta = requests.get(f'{magnific.URL_API}/{ruta}/{TAREA_INEXISTENTE}', timeout=magnific.TIEMPO_ESPERA,
                                 allow_redirects=False,
                                 headers={magnific.CABECERA_CLAVE: clave, 'Accept': 'application/json'})
    except requests.RequestException:
        raise magnific.ErrorMagnific('conexion') from None
    if respuesta.status_code in (200, 404):
        return True
    raise magnific.ErrorMagnific(magnific.CATEGORIA_POR_HTTP.get(respuesta.status_code, 'error'), respuesta.status_code)


def probar(clave):
    from agents_ai.providers import magnific
    try:
        verificar_clave(clave)
    except magnific.ErrorMagnific as error:
        codigo = f', código {error.codigo}' if error.codigo else ''
        raise ErrorEntrada(f'La prueba falló ({error.categoria}{codigo}): no se guardó nada.') from None


def ejecutar(argv, entorno=os.environ):
    opciones = leer_argumentos(argv)
    if opciones['revertir']:
        creadas, actualizadas = revertir(opciones['revertir'])
        print(f'Listo: {creadas} claves creadas desactivadas, {actualizadas} actualizadas con su estado anterior y '
              'claves por defecto como estaban.')
        return
    clave = leer_clave(entorno)
    modelo_base = resolver_modelo(entorno.get(VARIABLE_MODELO, ''))
    filas = plan(clave, modelo_base, opciones['usar_para'])
    print(f'Clave de Magnific: {enmascarar(clave)} · modelo base: {modelo_base}')
    for funcion, modelo, existente, accion in filas:
        donde = f' (id {existente.pk})' if existente else ''
        print(f'  {funcion}: {modelo} → {accion}{donde}')
    for funcion in opciones['usar_para']:
        print(f'  Clave de la plataforma para {funcion}: hoy id «{por_defecto_actual(funcion) or "ninguna"}» → esta.')
    if opciones['probar']:
        probar(clave)
        print('Prueba: la API de Magnific aceptó la clave.')
    if not opciones['aplicar']:
        print('Vista previa: no se cambió nada. Para aplicarlo, agrega --aplicar.')
        return
    ruta = aplicar(clave, filas, opciones['usar_para'])
    print(f'Listo. Respaldo: {ruta}')


def main(argv):
    preparar_django()
    secreto = (os.environ.get(VARIABLE_CLAVE) or '').strip()
    try:
        ejecutar(argv)
    except ErrorEntrada as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        texto = str(error).replace(secreto, '[clave]') if secreto else str(error)
        raise SystemExit(f'Error inesperado ({type(error).__name__}): {texto[:300]}') from None


if __name__ == '__main__':
    main(sys.argv[1:])
