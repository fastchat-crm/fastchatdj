"""Datos del landing que se editan en Configuración → pestaña Landing, sin esquema nuevo.

Dónde se guardan:
- Cada dato es una fila de `ParametroSistema` con el valor en JSON: grupo `general`, tipo `texto` y
  `editable=False`, para que el editor genérico de parámetros (que solo guarda filas editables de
  los grupos que recibe) nunca las toque. Claves: `landing_imagen_<hueco>`, `landing_demo_url`,
  `landing_testimonios` y `landing_canales`.
- Las fotos van a MEDIA_ROOT/landing/ con nombre generado (`<hueco>-<16 hex>-<ancho>.webp`): una
  copia maestra sin metadatos (lado mayor de 2560 px como máximo) y los WebP en los anchos del
  contrato del flujo B (`/home/fastchat/staging_diseno/imagenes_landing/prompts.json`). Ningún
  nombre de archivo sale de datos del usuario.

Lectura sin caché: `contexto_landing` hace una consulta por petición y comprueba que los archivos
existan. Así no hay valores viejos entre procesos (la caché de Django es por proceso) ni enlaces a
archivos borrados del disco. Documentación: .ai/docs/configuracion_sitio.md.
"""
import io
import json
import os
import logging
import re
import secrets
from contextlib import contextmanager
from datetime import date
from urllib.parse import quote

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.validators import URLValidator, validate_email

logger = logging.getLogger(__name__)

GRUPO = 'general'
CARPETA = 'landing'
CLAVE_DEMO = 'landing_demo_url'
CLAVE_TESTIMONIOS = 'landing_testimonios'
CLAVE_CANALES = 'landing_canales'
CLAVE_LEGAL = 'legal_actualizado'
CLAVE_PRIVACIDAD = 'politica_privacidad'
DEMO_DEFECTO = ''
TIPOS_DEMO = (
    ('', 'Sin destino («Crear cuenta»)'),
    ('enlace', 'Un enlace'),
    ('whatsapp', 'WhatsApp de la empresa'),
    ('correo', 'Correo de la empresa'),
)
TEXTO_DEMO = 'Hola, quiero una demo de MensajerIA'
PREFIJO_PAIS = '593'
DESCRIPCION_FILA = 'Se edita en Configuración del sitio → pestaña Landing. No editar a mano.'

EXTENSIONES = ('jpg', 'jpeg', 'png', 'webp')
FORMATOS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp'}
LIMITE_MB = 8
LIMITE_BYTES = LIMITE_MB * 1024 * 1024
MAX_PIXELES = 40000000
LADO_MAESTRA = 2560
CALIDAD_WEBP = 82
MAX_ALT = 200
MAX_TESTIMONIOS = 12
MAX_TEXTO_TESTIMONIO = 600
MAX_DATO_TESTIMONIO = 80
TAMANO_FOTO_TESTIMONIO = (144, 144)
MINIMO_FOTO_TESTIMONIO = (96, 96)

IMAGENES = (
    {'clave': 'portada', 'grupo': 'portada', 'titulo': 'Portada', 'uso': 'Foto principal, junto al titular.',
     'proporcion': (4, 5), 'grande': (1280, 1600), 'pequena': (640, 800),
     'sizes': '(min-width: 1400px) 520px, (min-width: 992px) 40vw, 90vw',
     'alt': 'Cuatro compañeros de trabajo celebran con los puños en alto frente a una laptop junto a un gran ventanal.', 'foto': 'portada-equipo'},
    {'clave': 'ejemplo_campana', 'grupo': 'ejemplos', 'titulo': 'Una campaña que trae chats',
     'uso': 'Tarjeta de ejemplo, rotulada «Ejemplo».',
     'proporcion': (4, 3), 'grande': (1200, 900), 'pequena': (600, 450),
     'sizes': '(min-width: 1400px) 620px, (min-width: 768px) 46vw, 92vw',
     'alt': 'Una mujer de cabello rizado sonríe al mirar su teléfono mientras se sienta en una banca.', 'foto': 'ejemplo-campana'},
    {'clave': 'ejemplo_comentario', 'grupo': 'ejemplos', 'titulo': 'Un comentario que termina en mensaje privado',
     'uso': 'Tarjeta de ejemplo, rotulada «Ejemplo».',
     'proporcion': (4, 3), 'grande': (1200, 900), 'pequena': (600, 450),
     'sizes': '(min-width: 1400px) 620px, (min-width: 768px) 46vw, 92vw',
     'alt': 'Un hombre recostado en un sofá luminoso escribe en su teléfono.', 'foto': 'ejemplo-comentario'},
    {'clave': 'ejemplo_pipeline', 'grupo': 'ejemplos', 'titulo': 'Un prospecto que avanza en el pipeline',
     'uso': 'Tarjeta de ejemplo, rotulada «Ejemplo».',
     'proporcion': (4, 3), 'grande': (1200, 900), 'pequena': (600, 450),
     'sizes': '(min-width: 1400px) 620px, (min-width: 768px) 46vw, 92vw',
     'alt': 'Una mujer sonríe con audífonos con micrófono junto a una ventana con luz natural.', 'foto': 'ejemplo-pipeline'},
    {'clave': 'ejemplo_reporte', 'grupo': 'ejemplos', 'titulo': 'Un reporte que dice qué campaña vendió',
     'uso': 'Tarjeta de ejemplo, rotulada «Ejemplo».',
     'proporcion': (4, 3), 'grande': (1200, 900), 'pequena': (600, 450),
     'sizes': '(min-width: 1400px) 620px, (min-width: 768px) 46vw, 92vw',
     'alt': 'Dos colegas sonríen mientras revisan juntos un informe en una oficina.', 'foto': 'ejemplo-reporte'},
    {'clave': 'para_comunicadores', 'grupo': 'perfiles', 'titulo': 'Comunicadores', 'uso': 'Tarjeta de «Para quién es».',
     'proporcion': (4, 5), 'grande': (960, 1200), 'pequena': (480, 600),
     'sizes': '(min-width: 1400px) 300px, (min-width: 992px) 23vw, 46vw',
     'alt': 'Una mujer de cabello rizado sonríe mientras prepara su teléfono en un trípode para grabar un video.', 'foto': 'para-comunicadores'},
    {'clave': 'para_marketing', 'grupo': 'perfiles', 'titulo': 'Equipos de marketing', 'uso': 'Tarjeta de «Para quién es».',
     'proporcion': (4, 5), 'grande': (960, 1200), 'pequena': (480, 600),
     'sizes': '(min-width: 1400px) 300px, (min-width: 992px) 23vw, 46vw',
     'alt': 'Un equipo joven ríe alrededor de una mesa mientras una compañera se inclina sobre una laptop.', 'foto': 'para-marketing'},
    {'clave': 'para_agencias', 'grupo': 'perfiles', 'titulo': 'Agencias', 'uso': 'Tarjeta de «Para quién es».',
     'proporcion': (4, 5), 'grande': (960, 1200), 'pequena': (480, 600),
     'sizes': '(min-width: 1400px) 300px, (min-width: 992px) 23vw, 46vw',
     'alt': 'Tres personas trabajan con laptops alrededor de una mesa en una oficina luminosa.', 'foto': 'para-agencias'},
    {'clave': 'para_pauta', 'grupo': 'perfiles', 'titulo': 'Equipos de pauta', 'uso': 'Tarjeta de «Para quién es».',
     'proporcion': (4, 5), 'grande': (960, 1200), 'pequena': (480, 600),
     'sizes': '(min-width: 1400px) 300px, (min-width: 992px) 23vw, 46vw',
     'alt': 'Un hombre sonríe mientras revisa una tableta frente a varios monitores, junto a una ventana.', 'foto': 'para-pauta'},
)
IMAGENES_POR_CLAVE = {imagen['clave']: imagen for imagen in IMAGENES}
GRUPOS_IMAGENES = (
    ('portada', 'Portada', 'La foto grande junto al titular. Es lo primero que se ve.'),
    ('ejemplos', 'Ejemplos', 'Las cuatro tarjetas de «Lo que tu equipo resuelve en una semana normal».'),
    ('perfiles', 'Para quién es', 'Las cuatro tarjetas de «Para quienes publican, pautan y venden por chat».'),
)

CANALES = (
    ('whatsapp', 'WhatsApp'),
    ('instagram', 'Instagram'),
    ('messenger', 'Messenger'),
    ('tiktok', 'TikTok'),
    ('linkedin', 'LinkedIn'),
    ('youtube', 'YouTube'),
    ('meta_ads', 'Anuncios de Meta'),
)
ESTADOS_CANAL = (
    ('disponible', 'Disponible', ''),
    ('beta', 'Beta', 'Beta'),
    ('proximamente', 'Próximamente', 'Próximamente'),
)
ETIQUETA_ESTADO = {estado: etiqueta for estado, _, etiqueta in ESTADOS_CANAL}
CANALES_DEFECTO = {'tiktok': 'beta', 'linkedin': 'proximamente', 'youtube': 'proximamente'}

_NOMBRE_ARCHIVO = re.compile(r'^landing/[a-z0-9]+(?:-[a-z0-9]+)*\.(?:webp|jpg|png)$')
_ID_TESTIMONIO = re.compile(r'^[a-f0-9]{12}$')
_FILA_TESTIMONIO = re.compile(r'^\d{1,4}$')
_CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')


class ErrorLanding(ValueError):
    """Error de validación con mensaje general y, si aplica, errores por campo ({nombre: mensaje})."""

    def __init__(self, mensaje, campos=None):
        super().__init__(mensaje)
        self.campos = dict(campos or {})


def clave_imagen(hueco):
    return 'landing_imagen_{}'.format(hueco)


CLAVES = tuple(clave_imagen(imagen['clave']) for imagen in IMAGENES) + (CLAVE_DEMO, CLAVE_TESTIMONIOS, CLAVE_CANALES,
                                                                        CLAVE_LEGAL, CLAVE_PRIVACIDAD)
ETIQUETAS_FILA = dict(
    [(clave_imagen(imagen['clave']), 'Landing · foto: {}'.format(imagen['titulo'])[:150]) for imagen in IMAGENES]
    + [(CLAVE_DEMO, 'Landing · destino del botón de demo'), (CLAVE_TESTIMONIOS, 'Landing · testimonios'),
       (CLAVE_CANALES, 'Landing · estado de los canales'),
       (CLAVE_LEGAL, 'Legal · fecha de la última edición de términos y privacidad'),
       (CLAVE_PRIVACIDAD, 'Legal · texto de la política de privacidad')]
)


def normalizar_telefono(valor):
    """Teléfono de Ecuador sin el 593 ni el 0 inicial ('991234567'); '' si está vacío.

    Acepta espacios, guiones, paréntesis, 0 inicial y +593 o 593. Lanza ValueError si no queda un
    número de 8 o 9 dígitos.
    """
    texto = str(valor or '').strip()
    if not texto:
        return ''
    digitos = re.sub(r'\D', '', texto)
    if (texto.startswith('+') or len(digitos) >= 11) and digitos.startswith(PREFIJO_PAIS):
        digitos = digitos[len(PREFIJO_PAIS):]
    if digitos.startswith('0'):
        digitos = digitos[1:]
    if re.sub(r'[\d\s().+-]', '', texto) or not re.fullmatch(r'\d{8,9}', digitos):
        raise ValueError('Escribe un número de Ecuador, por ejemplo 099 123 4567 o +593 99 123 4567.')
    return '0' + digitos


def whatsapp_de(telefono):
    """Dígitos listos para wa.me ('593991234567') o '' si el teléfono falta o no es válido."""
    try:
        nacional = normalizar_telefono(telefono)
    except ValueError:
        return ''
    return PREFIJO_PAIS + nacional[1:] if nacional else ''


def _correo_valido(correo):
    try:
        validate_email(str(correo or '').strip())
    except ValidationError:
        return ''
    return str(correo).strip()


def _leer_valores():
    """Único punto de lectura sin bloqueo: {clave: valor crudo} de las filas activas."""
    from seguridad.models import ParametroSistema
    return dict(ParametroSistema.objects.filter(clave__in=CLAVES, status=True).values_list('clave', 'valor'))


def _leer_para_editar(clave):
    """Valor crudo de `clave` bloqueando la fila hasta el fin de la transacción (None si no existe)."""
    from seguridad.models import ParametroSistema
    fila = ParametroSistema.objects.select_for_update().filter(clave=clave, status=True).first()
    return fila.valor if fila else None


def _escribir(clave, valor, request):
    """Único punto de escritura: crea o actualiza la fila de `clave` con `valor` en JSON."""
    from seguridad.models import ParametroSistema
    fila = ParametroSistema.objects.select_for_update().filter(clave=clave).first()
    if fila is None:
        fila = ParametroSistema(clave=clave, grupo=GRUPO, tipo='texto', etiqueta=ETIQUETAS_FILA[clave],
                                descripcion=DESCRIPCION_FILA, orden=CLAVES.index(clave))
    fila.valor = json.dumps(valor, ensure_ascii=False)
    fila.editable = False
    fila.status = True
    fila.save(request=request)


@contextmanager
def _transaccion():
    from django.db import transaction
    with transaction.atomic():
        yield


def _al_confirmar(funcion):
    from django.db import transaction
    transaction.on_commit(funcion, robust=True)


def _json(crudo, defecto):
    if not crudo:
        return defecto
    try:
        valor = json.loads(crudo)
    except (TypeError, ValueError):
        return defecto
    return valor if isinstance(valor, type(defecto)) else defecto


def nombre_seguro(nombre):
    return isinstance(nombre, str) and bool(_NOMBRE_ARCHIVO.match(nombre))


def _existe(nombre):
    try:
        return nombre_seguro(nombre) and default_storage.exists(nombre)
    except Exception:
        return False


def _url(nombre):
    return default_storage.url(nombre)


def _entero(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return 0
    return numero if 0 < numero <= 10000 else 0


def _archivos_de(valor):
    if not isinstance(valor, dict):
        return []
    nombres = [valor.get('maestra'), valor.get('grande'), valor.get('pequena')]
    foto = valor.get('foto')
    if isinstance(foto, dict):
        nombres += [foto.get('maestra'), foto.get('archivo')]
    return [nombre for nombre in dict.fromkeys(nombres) if nombre_seguro(nombre)]


def borrar_archivos(nombres):
    """Borra del disco solo archivos con nombre generado por este módulo, dentro de landing/."""
    for nombre in nombres:
        if not nombre_seguro(nombre):
            continue
        try:
            default_storage.delete(nombre)
        except Exception as ex:
            logger.warning('No se pudo borrar %s: %s', nombre, ex)


def _foto(valor):
    """Datos de la foto subida de un hueco si sus dos WebP existen; None si no hay o falta un archivo."""
    if not isinstance(valor, dict):
        return None
    grande, pequena = valor.get('grande'), valor.get('pequena')
    medidas = [_entero(valor.get(k)) for k in ('ancho', 'alto', 'ancho_pequeno', 'alto_pequeno')]
    if not all(medidas) or not _existe(grande) or not _existe(pequena):
        return None
    ancho, alto, ancho_pequeno, alto_pequeno = medidas
    src, src_pequena = _url(grande), _url(pequena)
    if ancho_pequeno < ancho:
        srcset = '{} {}w, {} {}w'.format(src_pequena, ancho_pequeno, src, ancho)
    else:
        srcset = '{} {}w'.format(src, ancho)
    return {'src': src, 'src_pequena': src_pequena, 'srcset': srcset, 'ancho': ancho, 'alto': alto}


def _texto_linea(valor, maximo):
    return re.sub(r'\s+', ' ', _CONTROL.sub('', str(valor or ''))).strip()[:maximo]


def _alt_de(valor, imagen):
    alt = _texto_linea(valor.get('alt'), MAX_ALT) if isinstance(valor, dict) else ''
    return alt or imagen['alt']


def _seguro(funcion, defecto):
    try:
        return funcion()
    except Exception:
        logger.exception('Dato del landing ilegible; se usa el valor por defecto.')
        return defecto


def _imagenes_para_landing(valores):
    resultado = {}
    for imagen in IMAGENES:
        valor = _json(valores.get(clave_imagen(imagen['clave'])), {})
        foto = _seguro(lambda: _foto(valor), None)
        if foto:
            foto.update(alt=_alt_de(valor, imagen), sizes=imagen['sizes'])
        resultado[imagen['clave']] = foto
    return resultado


def _demo_guardado(valores):
    guardado = _json(valores.get(CLAVE_DEMO), {})
    url = guardado.get('url') if isinstance(guardado.get('url'), str) else ''
    tipo = guardado.get('tipo', 'enlace' if url else '')
    return (tipo if isinstance(tipo, str) and tipo in dict(TIPOS_DEMO) else ''), url


def demo_url(valores, whatsapp='', correo=''):
    """Destino del botón «Solicitar demo»; '' si no hay (el landing dice «Crear cuenta»)."""
    tipo, url = _demo_guardado(valores)
    if tipo == 'whatsapp':
        return 'https://wa.me/{}?text={}'.format(whatsapp, quote(TEXTO_DEMO)) if whatsapp else ''
    if tipo == 'correo':
        correo = _correo_valido(correo)
        return 'mailto:{}?subject={}'.format(correo, quote('Demo de MensajerIA')) if correo else ''
    if tipo == 'enlace':
        try:
            return validar_enlace(url, '')
        except ValueError:
            return ''
    return ''


def canales(valores):
    guardados = _json(valores.get(CLAVE_CANALES), {})
    resultado = {}
    for clave, _ in CANALES:
        estado = guardados.get(clave, CANALES_DEFECTO.get(clave, 'disponible'))
        if not isinstance(estado, str) or estado not in ETIQUETA_ESTADO:
            estado = CANALES_DEFECTO.get(clave, 'disponible')
        resultado[clave] = {'estado': estado, 'etiqueta': ETIQUETA_ESTADO[estado]}
    return resultado


def _testimonios_guardados(valores):
    lista = _json(valores.get(CLAVE_TESTIMONIOS), [])
    return [t for t in lista if isinstance(t, dict) and _ID_TESTIMONIO.match(str(t.get('id', '')))][:MAX_TESTIMONIOS]


def _foto_testimonio(testimonio):
    foto = testimonio.get('foto')
    if not isinstance(foto, dict) or not _existe(foto.get('archivo')):
        return ''
    return _url(foto['archivo'])


def _testimonio_limpio(testimonio):
    return {
        'id': testimonio['id'],
        'nombre': _texto_linea(testimonio.get('nombre'), MAX_DATO_TESTIMONIO),
        'cargo': _texto_linea(testimonio.get('cargo'), MAX_DATO_TESTIMONIO),
        'empresa': _texto_linea(testimonio.get('empresa'), MAX_DATO_TESTIMONIO),
        'texto': _CONTROL.sub('', str(testimonio.get('texto') or '')).strip()[:MAX_TEXTO_TESTIMONIO],
        'visible': testimonio.get('visible') is True,
        'foto': _seguro(lambda: _foto_testimonio(testimonio), ''),
    }


def _testimonios_para_landing(valores):
    visibles = []
    for testimonio in _testimonios_guardados(valores):
        limpio = _testimonio_limpio(testimonio)
        if limpio['visible'] and limpio['nombre'] and limpio['texto']:
            visibles.append({k: limpio[k] for k in ('texto', 'nombre', 'cargo', 'empresa', 'foto')})
    return visibles


def contexto_landing(confi=None):
    """Contexto de las páginas públicas (landing, acerca de, quiénes somos, términos). `confi` es la
    Configuracion que ya cargó addData: de ahí salen el WhatsApp y el correo. Nunca lanza: ante
    cualquier fallo (base caída, JSON roto, archivo borrado) devuelve los valores por defecto del flujo B."""
    valores = _seguro(_leer_valores, {})
    whatsapp = _seguro(lambda: whatsapp_de(getattr(confi, 'telefono', '')), '')
    correo = str(getattr(confi, 'email', '') or '')
    return {
        'landing_imagenes': _seguro(lambda: _imagenes_para_landing(valores), {i['clave']: None for i in IMAGENES}),
        'landing_demo_url': _seguro(lambda: demo_url(valores, whatsapp, correo), DEMO_DEFECTO),
        'landing_whatsapp': whatsapp,
        'testimonios': _seguro(lambda: _testimonios_para_landing(valores), []),
        'landing_canales': _seguro(lambda: canales(valores), canales({})),
    }


def _proporcion_texto(imagen):
    return '{}:{}'.format(*imagen['proporcion'])


def _medida_texto(tamano):
    return '{} × {} px'.format(*tamano)


def dato_imagen(imagen, valor):
    """Estado de un hueco para la tarjeta de Configuración."""
    valor = valor if isinstance(valor, dict) else {}
    foto = _seguro(lambda: _foto(valor), None)
    return {
        'clave': imagen['clave'],
        'titulo': imagen['titulo'],
        'uso': imagen['uso'],
        'proporcion_texto': _proporcion_texto(imagen),
        'proporcion_clase': '{}x{}'.format(*imagen['proporcion']),
        'recomendado': _medida_texto(imagen['grande']),
        'minimo': _medida_texto(imagen['pequena']),
        'alt': _texto_linea(valor.get('alt'), MAX_ALT) or imagen['alt'],
        'alt_defecto': imagen['alt'],
        'defecto_src': '/static/img/public/landing/{}-{}.webp'.format(imagen['foto'], imagen['pequena'][0]),
        'foto': foto,
        'archivo_perdido': bool(valor.get('grande')) and foto is None,
        'origen': valor.get('origen') if isinstance(valor.get('origen'), str) else '',
    }


def datos_pestana(confi=None):
    """Todo lo que pinta la pestaña Landing de Configuración, leído sin caché."""
    valores = _seguro(_leer_valores, {})
    demo_tipo, demo_enlace = _seguro(lambda: _demo_guardado(valores), ('', ''))
    imagenes = [dato_imagen(imagen, _json(valores.get(clave_imagen(imagen['clave'])), {})) for imagen in IMAGENES]
    estados = _seguro(lambda: canales(valores), canales({}))
    return {
        'grupos_imagenes': [
            {'clave': clave, 'titulo': titulo, 'descripcion': descripcion,
             'imagenes': [i for i in imagenes if IMAGENES_POR_CLAVE[i['clave']]['grupo'] == clave]}
            for clave, titulo, descripcion in GRUPOS_IMAGENES
        ],
        'demo_tipo': demo_tipo,
        'demo_url': demo_enlace,
        'tipos_demo': TIPOS_DEMO,
        'whatsapp': whatsapp_de(getattr(confi, 'telefono', '')),
        'correo': _correo_valido(getattr(confi, 'email', '')),
        'canales': [{'clave': clave, 'nombre': nombre, 'estado': estados[clave]['estado']} for clave, nombre in CANALES],
        'estados_canal': [(estado, nombre) for estado, nombre, _ in ESTADOS_CANAL],
        'testimonios': _seguro(lambda: [_testimonio_limpio(t) for t in _testimonios_guardados(valores)], []),
        'max_testimonios': MAX_TESTIMONIOS,
        'limite_mb': LIMITE_MB,
        'extensiones': ', '.join(e.upper() for e in ('jpg', 'png', 'webp')),
    }


def validar_enlace(valor, defecto):
    """Enlace configurable: https://, http://, tel:, mailto: o ruta interna. Vacío → `defecto`."""
    valor = str(valor or '').strip()
    if not valor:
        return defecto
    if len(valor) > 300:
        raise ValueError('El enlace es muy largo: usa uno de 300 caracteres o menos.')
    if _CONTROL.search(valor) or '\\' in valor:
        raise ValueError('El enlace tiene caracteres no permitidos.')
    if re.search(r'[\s"\'<>`]', valor):
        raise ValueError('El enlace no puede tener espacios, comillas ni los signos < >.')
    minusculas = valor.lower()
    if minusculas.startswith(('https://', 'http://')):
        try:
            URLValidator(schemes=['http', 'https'])(valor)
        except ValidationError:
            raise ValueError('El enlace no es una dirección web válida.')
        return valor
    if minusculas.startswith('mailto:'):
        direccion = valor[7:].split('?', 1)[0]
        try:
            validate_email(direccion)
        except ValidationError:
            raise ValueError('El correo del enlace no es válido. Ejemplo: mailto:ventas@tuempresa.com')
        return valor
    if minusculas.startswith('tel:'):
        numero = re.sub(r'[\s().-]', '', valor[4:])
        if not re.fullmatch(r'\+?\d{6,15}', numero):
            raise ValueError('El teléfono del enlace debe tener de 6 a 15 dígitos. Ejemplo: tel:+593991234567')
        return 'tel:' + numero
    if re.search(r'\s', valor):
        raise ValueError('El enlace no puede tener espacios.')
    if valor.startswith('/') and not valor.startswith('//'):
        return valor
    if re.fullmatch(r'#[A-Za-z][\w-]*', valor):
        return valor
    raise ValueError('Usa un enlace que empiece por https://, http://, tel:, mailto: o una ruta interna como /register/.')


def leer_imagen(archivo):
    """Abre y decodifica una foto subida. Devuelve (imagen RGB o RGBA ya enderezada, formato, perfil ICC).

    Valida extensión (nunca SVG), peso, formato real con Pillow y megapíxeles antes de decodificar.
    Lanza ErrorLanding con el motivo en palabras del usuario.
    """
    from PIL import Image, ImageOps
    if archivo is None:
        raise ErrorLanding('Elige una foto.')
    nombre = str(getattr(archivo, 'name', '') or '')
    extension = nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''
    if extension not in EXTENSIONES:
        raise ErrorLanding('Formato no permitido: sube una foto JPG, PNG o WebP.')
    peso = getattr(archivo, 'size', 0) or 0
    if peso <= 0:
        raise ErrorLanding('El archivo está vacío.')
    if peso > LIMITE_BYTES:
        raise ErrorLanding('La foto pesa {:.1f} MB y el máximo es {} MB.'.format(peso / 1048576, LIMITE_MB))
    try:
        archivo.seek(0)
        imagen = Image.open(archivo)
        formato = imagen.format
        ancho, alto = imagen.size
    except Image.DecompressionBombError:
        raise ErrorLanding('La foto es demasiado grande. Redúcela a menos de {} megapíxeles.'.format(MAX_PIXELES // 1000000))
    except Exception:
        raise ErrorLanding('El archivo no es una imagen válida o está dañado.')
    if formato not in FORMATOS:
        raise ErrorLanding('Formato no permitido: sube una foto JPG, PNG o WebP.')
    if ancho * alto > MAX_PIXELES:
        raise ErrorLanding('La foto mide {} × {} px: es demasiado grande. Redúcela a menos de {} megapíxeles.'.format(
            ancho, alto, MAX_PIXELES // 1000000))
    try:
        imagen.load()
    except Exception:
        raise ErrorLanding('El archivo no es una imagen válida o está dañado.')
    icc = imagen.info.get('icc_profile')
    try:
        imagen = ImageOps.exif_transpose(imagen)
    except Exception:
        pass
    con_alfa = imagen.mode in ('RGBA', 'LA', 'PA') or (imagen.mode == 'P' and 'transparency' in imagen.info)
    try:
        imagen = imagen.convert('RGBA' if con_alfa else 'RGB')
    except Exception:
        raise ErrorLanding('No pudimos leer los colores de la foto. Guárdala como JPG o PNG de 8 bits y vuelve a subirla.')
    return imagen, FORMATOS[formato], icc


def recortar(imagen, proporcion):
    """Recorte centrado a la proporción (ancho, alto)."""
    pw, ph = proporcion
    ancho, alto = imagen.size
    if ancho * ph > alto * pw:
        nuevo = alto * pw // ph
        izquierda = (ancho - nuevo) // 2
        return imagen.crop((izquierda, 0, izquierda + nuevo, alto))
    nuevo = ancho * ph // pw
    arriba = (alto - nuevo) // 2
    return imagen.crop((0, arriba, ancho, arriba + nuevo))


def tamano_sin_agrandar(recorte, objetivo, proporcion):
    """`objetivo` si el recorte alcanza; si no, el mayor tamaño exacto de la proporción que cabe."""
    ancho, alto = recorte.size
    if ancho >= objetivo[0] and alto >= objetivo[1]:
        return objetivo
    factor = min(ancho // proporcion[0], alto // proporcion[1])
    return proporcion[0] * factor, proporcion[1] * factor


def _bytes_imagen(imagen, formato, icc, **opciones):
    salida = io.BytesIO()
    if icc:
        opciones['icc_profile'] = icc
    if formato == 'JPEG' and imagen.mode != 'RGB':
        imagen = imagen.convert('RGB')
    imagen.save(salida, formato, **opciones)
    return salida.getvalue()


def _guardar_archivo(nombre, contenido):
    guardado = default_storage.save(nombre, ContentFile(contenido))
    if guardado != nombre:
        borrar_archivos([guardado])
        raise ErrorLanding('No se pudo guardar la foto. Intenta de nuevo.')
    return guardado


def procesar_imagen(archivo, base, proporcion, tamanos, minimo):
    """Valida la foto, la recorta al centro a `proporcion` y guarda la maestra y un WebP por tamaño.

    Devuelve {'maestra': nombre, 'variantes': [{'nombre', 'ancho', 'alto'}, ...]} en el orden de
    `tamanos` (sin agrandar nunca la foto). Si algo falla no deja archivos sueltos.
    """
    from PIL import Image
    imagen, extension, icc = leer_imagen(archivo)
    recorte = recortar(imagen, proporcion)
    if recorte.size[0] < minimo[0] or recorte.size[1] < minimo[1]:
        raise ErrorLanding(
            'La foto es muy pequeña: recortada a {}:{} queda en {} × {} px y se necesitan al menos {} × {} px.'.format(
                proporcion[0], proporcion[1], recorte.size[0], recorte.size[1], minimo[0], minimo[1]))
    ficha = '{}-{}'.format(base, secrets.token_hex(8))
    guardados = []
    try:
        maestra = imagen.copy()
        maestra.thumbnail((LADO_MAESTRA, LADO_MAESTRA), Image.Resampling.LANCZOS)
        formato = {'jpg': 'JPEG', 'png': 'PNG', 'webp': 'WEBP'}[extension]
        opciones = {'jpg': {'quality': 92}, 'png': {}, 'webp': {'quality': 90, 'method': 4}}[extension]
        nombre_maestra = '{}/{}-maestra.{}'.format(CARPETA, ficha, extension)
        guardados.append(_guardar_archivo(nombre_maestra, _bytes_imagen(maestra, formato, icc, **opciones)))
        variantes = []
        for objetivo in tamanos:
            tamano = tamano_sin_agrandar(recorte, objetivo, proporcion)
            nombre = '{}/{}-{}.webp'.format(CARPETA, ficha, tamano[0])
            if nombre not in guardados:
                variante = recorte if recorte.size == tamano else recorte.resize(tamano, Image.Resampling.LANCZOS)
                guardados.append(_guardar_archivo(
                    nombre, _bytes_imagen(variante, 'WEBP', icc, quality=CALIDAD_WEBP, method=4)))
            variantes.append({'nombre': nombre, 'ancho': tamano[0], 'alto': tamano[1]})
    except Exception:
        borrar_archivos(guardados)
        raise
    return {'maestra': nombre_maestra, 'variantes': variantes}


def _especificacion(hueco):
    imagen = IMAGENES_POR_CLAVE.get(str(hueco or ''))
    if imagen is None:
        raise ErrorLanding('Esa foto no existe en el landing.')
    return imagen


def _validar_alt(alt, campo):
    alt = _texto_linea(alt, MAX_ALT + 1)
    if not alt:
        raise ErrorLanding('Describe la foto en una frase.', {campo: 'Describe la foto en una frase para quien no puede verla.'})
    if len(alt) > MAX_ALT:
        raise ErrorLanding('El texto alternativo es muy largo.', {campo: 'Usa {} caracteres o menos.'.format(MAX_ALT)})
    return alt


def subir_imagen(hueco, archivo, alt, request, origen=None):
    """Publica la foto de un hueco: valida, genera los WebP, guarda la fila y, al confirmar, borra la anterior."""
    imagen = _especificacion(hueco)
    alt = _validar_alt(alt, 'alt-{}'.format(imagen['clave']))
    base = imagen['clave'].replace('_', '-')
    nuevos = procesar_imagen(archivo, base, imagen['proporcion'], (imagen['grande'], imagen['pequena']), imagen['pequena'])
    grande, pequena = nuevos['variantes']
    valor = {'maestra': nuevos['maestra'], 'grande': grande['nombre'], 'pequena': pequena['nombre'],
             'ancho': grande['ancho'], 'alto': grande['alto'],
             'ancho_pequeno': pequena['ancho'], 'alto_pequeno': pequena['alto'], 'alt': alt}
    if origen:
        valor['origen'] = origen
    try:
        with _transaccion():
            anterior = _json(_leer_para_editar(clave_imagen(imagen['clave'])), {})
            _escribir(clave_imagen(imagen['clave']), valor, request)
            viejos = [n for n in _archivos_de(anterior) if n not in _archivos_de(valor)]
            _al_confirmar(lambda: borrar_archivos(viejos))
    except Exception:
        borrar_archivos(_archivos_de(valor))
        raise
    return dato_imagen(imagen, valor)


def quitar_imagen(hueco, request):
    """Vuelve el hueco a la ilustración del landing; los archivos se borran al confirmar."""
    imagen = _especificacion(hueco)
    with _transaccion():
        anterior = _json(_leer_para_editar(clave_imagen(imagen['clave'])), {})
        if not anterior.get('grande'):
            raise ErrorLanding('Esa foto ya no estaba publicada.')
        valor = {'alt': _texto_linea(anterior.get('alt'), MAX_ALT)}
        _escribir(clave_imagen(imagen['clave']), valor, request)
        viejos = _archivos_de(anterior)
        _al_confirmar(lambda: borrar_archivos(viejos))
    return dato_imagen(imagen, valor)


def _dato_testimonio(post, prefijo, campo, maximo, errores, obligatorio=False, etiqueta=''):
    nombre = prefijo + campo
    if campo == 'texto':
        valor = _CONTROL.sub('', str(post.get(nombre) or '')).replace('\r\n', '\n').strip()
    else:
        valor = _texto_linea(post.get(nombre), maximo + 1)
    if obligatorio and not valor:
        errores[nombre] = 'Escribe {}.'.format(etiqueta)
    elif len(valor) > maximo:
        errores[nombre] = 'Usa {} caracteres o menos.'.format(maximo)
    return valor


def _testimonios_del_post(post, archivos, guardados):
    """Filas del formulario en el orden de `testimonios_orden`. Devuelve (filas, errores)."""
    claves = [c for c in dict.fromkeys(str(post.get('testimonios_orden') or '').split(',')) if _FILA_TESTIMONIO.match(c)]
    por_id = {t['id']: t for t in guardados}
    filas, errores = [], {}
    for fila in claves:
        prefijo = 'testimonio-{}-'.format(fila)
        datos = {campo: str(post.get(prefijo + campo) or '').strip() for campo in ('nombre', 'cargo', 'empresa', 'texto')}
        archivo = archivos.get(prefijo + 'foto')
        identificador = str(post.get(prefijo + 'id') or '')
        anterior = por_id.get(identificador) if _ID_TESTIMONIO.match(identificador) else None
        if not any(datos.values()) and archivo is None and anterior is None:
            continue
        foto_anterior = anterior.get('foto') if anterior and isinstance(anterior.get('foto'), dict) else None
        filas.append({
            'fila': fila,
            'id': anterior['id'] if anterior else secrets.token_hex(6),
            'nombre': _dato_testimonio(post, prefijo, 'nombre', MAX_DATO_TESTIMONIO, errores, True, 'el nombre'),
            'cargo': _dato_testimonio(post, prefijo, 'cargo', MAX_DATO_TESTIMONIO, errores),
            'empresa': _dato_testimonio(post, prefijo, 'empresa', MAX_DATO_TESTIMONIO, errores),
            'texto': _dato_testimonio(post, prefijo, 'texto', MAX_TEXTO_TESTIMONIO, errores, True, 'lo que dijo'),
            'visible': str(post.get(prefijo + 'visible') or '') in ('on', '1', 'true'),
            'archivo': archivo,
            'quitar_foto': str(post.get(prefijo + 'quitar_foto') or '') in ('on', '1', 'true'),
            'foto_anterior': foto_anterior,
        })
    if len(filas) > MAX_TESTIMONIOS:
        errores['testimonios'] = 'Puedes publicar hasta {} testimonios.'.format(MAX_TESTIMONIOS)
    return filas, errores


def registrar_actualizacion_legal(request, fecha=None):
    """Guarda la fecha en que se editó el texto legal (la muestra «Última actualización»)."""
    _escribir(CLAVE_LEGAL, {'fecha': (fecha or date.today()).isoformat()}, request)


def fecha_legal():
    """Fecha de la última edición del texto legal, o None si nunca se registró."""
    crudo = _json(_seguro(_leer_valores, {}).get(CLAVE_LEGAL), {}).get('fecha')
    try:
        return date.fromisoformat(str(crudo))
    except ValueError:
        return None


def politica_privacidad():
    """Texto propio de la política de privacidad ya saneado ({'html', 'fecha'}), o None si se usa el de fábrica."""
    from seguridad.html_seguro import sanear_html
    guardado = _json(_seguro(_leer_valores, {}).get(CLAVE_PRIVACIDAD), {})
    html = sanear_html(guardado.get('html'))
    if not re.sub(r'<[^>]*>|&nbsp;|\s', '', html):
        return None
    try:
        fecha = date.fromisoformat(str(guardado.get('fecha')))
    except ValueError:
        fecha = None
    return {'html': html, 'fecha': fecha}


def guardar_politica_privacidad(html, request, fecha=None):
    """Guarda el texto propio de la política (saneado) con su fecha; vacío vuelve al texto de fábrica."""
    from seguridad.html_seguro import sanear_html
    _escribir(CLAVE_PRIVACIDAD, {'html': sanear_html(html), 'fecha': (fecha or date.today()).isoformat()}, request)


def guardar_landing(post, archivos, request, confi=None):
    """Guarda los textos de la pestaña: textos alternativos, enlace de demo, estado de canales y testimonios.

    Valida todo antes de escribir; si algo falla lanza ErrorLanding con los errores por campo y no
    cambia nada. Las fotos de testimonios reemplazadas o quitadas se borran al confirmar.
    """
    valores = _leer_valores()
    errores = {}
    alts = {}
    for imagen in IMAGENES:
        campo = 'alt-{}'.format(imagen['clave'])
        if campo in post:
            alt = _texto_linea(post.get(campo), MAX_ALT + 1)
            if len(alt) > MAX_ALT:
                errores[campo] = 'Usa {} caracteres o menos.'.format(MAX_ALT)
            elif not alt and _foto(_json(valores.get(clave_imagen(imagen['clave'])), {})):
                errores[campo] = 'Describe la foto en una frase para quien no puede verla.'
            alts[imagen['clave']] = alt
    demo = None
    contacto = {'whatsapp': whatsapp_de(getattr(confi, 'telefono', '')), 'correo': getattr(confi, 'email', '')}
    if 'demo_tipo' in post or 'demo_url' in post:
        tipo = str(post.get('demo_tipo', 'enlace' if post.get('demo_url') else '') or '')
        url = ''
        try:
            url = validar_enlace(post.get('demo_url'), '')
        except ValueError as ex:
            errores['demo_url'] = str(ex)
        if tipo not in dict(TIPOS_DEMO):
            errores['demo_tipo'] = 'Elige un destino de la lista.'
        elif tipo == 'enlace' and not url and 'demo_url' not in errores:
            errores['demo_url'] = 'Escribe el enlace o elige otro destino.'
        elif tipo == 'whatsapp' and not contacto.get('whatsapp'):
            errores['demo_tipo'] = 'Falta el teléfono de la empresa: agrégalo en la pestaña Contacto o elige otro destino.'
        elif tipo == 'correo' and not _correo_valido(contacto.get('correo')):
            errores['demo_tipo'] = 'Falta el correo de la empresa: agrégalo en la pestaña Contacto o elige otro destino.'
        demo = {'tipo': tipo, 'url': url}
    estados = None
    if any('canal-{}'.format(clave) in post for clave, _ in CANALES):
        estados = {clave: dato['estado'] for clave, dato in canales(valores).items()}
        for clave, _ in CANALES:
            campo = 'canal-{}'.format(clave)
            if campo not in post:
                continue
            estado = str(post.get(campo) or '')
            if estado not in ETIQUETA_ESTADO:
                errores[campo] = 'Elige un estado de la lista.'
            estados[clave] = estado
    guardados = _testimonios_guardados(valores)
    filas, errores_filas = _testimonios_del_post(post, archivos, guardados) if 'testimonios_orden' in post else (None, {})
    errores.update(errores_filas)
    if errores:
        raise ErrorLanding('Revisa los campos marcados.', errores)

    nuevos_archivos = []
    testimonios = None
    try:
        if filas is not None:
            testimonios = []
            for fila in filas:
                foto = None if fila['quitar_foto'] else fila['foto_anterior']
                if fila['archivo'] is not None:
                    try:
                        nueva = procesar_imagen(fila['archivo'], 'testimonio', (1, 1), (TAMANO_FOTO_TESTIMONIO,),
                                                MINIMO_FOTO_TESTIMONIO)
                    except ErrorLanding as ex:
                        raise ErrorLanding('Revisa los campos marcados.', {'testimonio-{}-foto'.format(fila['fila']): str(ex)})
                    foto = {'maestra': nueva['maestra'], 'archivo': nueva['variantes'][0]['nombre']}
                    nuevos_archivos += _archivos_de({'foto': foto})
                testimonios.append({'id': fila['id'], 'nombre': fila['nombre'], 'cargo': fila['cargo'],
                                    'empresa': fila['empresa'], 'texto': fila['texto'], 'visible': fila['visible'],
                                    'foto': foto})
        with _transaccion():
            for clave, alt in alts.items():
                defecto = IMAGENES_POR_CLAVE[clave]['alt']
                actual = _json(_leer_para_editar(clave_imagen(clave)), {})
                if (alt or defecto) != (_texto_linea(actual.get('alt'), MAX_ALT) or defecto):
                    actual['alt'] = alt
                    _escribir(clave_imagen(clave), actual, request)
            if demo is not None:
                _escribir(CLAVE_DEMO, demo, request)
            if estados is not None:
                _escribir(CLAVE_CANALES, estados, request)
            if testimonios is not None:
                anteriores = _json(_leer_para_editar(CLAVE_TESTIMONIOS), [])
                _escribir(CLAVE_TESTIMONIOS, testimonios, request)
                vigentes = set(n for t in testimonios for n in _archivos_de({'foto': t['foto']}))
                viejos = [n for t in anteriores if isinstance(t, dict) for n in _archivos_de({'foto': t.get('foto')})
                          if n not in vigentes]
                _al_confirmar(lambda: borrar_archivos(viejos))
    except Exception:
        borrar_archivos(nuevos_archivos)
        raise
    return datos_pestana(confi)


ORIGEN_FABRICA = 'fabrica'


def ruta_foto_de_fabrica(imagen):
    from django.conf import settings
    return os.path.join(str(settings.BASE_DIR), 'static', 'img', 'public', 'landing', imagen['foto'] + '.webp')


def cargar_fotos_de_fabrica(aplicar=False, revertir=False, request=None):
    """Registra las 9 fotos de static/img/public/landing/ como fotos configuradas, por el mismo camino que la
    pantalla (`subir_imagen`, mismas claves y textos alternativos del landing.html oficial), marcadas con
    origen «fabrica». Sin `aplicar` solo informa. Idempotente: no toca huecos que ya tienen foto. Con
    `revertir` quita solo las que cargó esta función. Devuelve [(hueco, acción, detalle)]."""
    from django.core.files import File
    resultado = []
    for imagen in IMAGENES:
        clave = imagen['clave']
        actual = _json(_seguro(_leer_valores, {}).get(clave_imagen(clave)), {})
        vigente = _seguro(lambda: _foto(actual), None)
        de_fabrica = actual.get('origen') == ORIGEN_FABRICA and bool(actual.get('grande'))
        if revertir:
            if not de_fabrica:
                resultado.append((clave, 'omitir', 'no tiene una foto de fábrica cargada'))
                continue
            if aplicar:
                quitar_imagen(clave, request)
            resultado.append((clave, 'quitar', 'vuelve a la foto estática del landing'))
            continue
        if vigente:
            resultado.append((clave, 'omitir', 'ya tiene foto de fábrica' if de_fabrica else 'ya tiene una foto subida desde Configuración'))
            continue
        ruta = ruta_foto_de_fabrica(imagen)
        if not os.path.isfile(ruta):
            resultado.append((clave, 'error', 'no existe {}'.format(ruta)))
            continue
        if aplicar:
            with open(ruta, 'rb') as origen:
                subir_imagen(clave, File(origen, name=os.path.basename(ruta)), imagen['alt'], request, origen=ORIGEN_FABRICA)
        resultado.append((clave, 'cargar', os.path.basename(ruta)))
    return resultado
