"""Auditoría de íconos: compara cada clase de ícono usada en plantillas, JS, Python y catálogos
JSON con las fuentes de íconos que carga la página donde se pinta.

Para cada plantilla se sigue la cadena de `{% extends %}` y de `{% include %}` hasta la página
completa y se leen sus `<link>` de CSS. De esos CSS se toman las reglas `.clase::before{content}`,
las de familia y peso de fuente y los `@font-face`, y del .ttf de cada fuente su mapa de
caracteres. Un ícono es bueno solo si, con sus clases, hay un `content` y la fuente que resulta
tiene ese glifo (en Iconoir, una máscara SVG). Así se detectan nombres que no existen (`fa-trash-o`
sin v4-shims), prefijos que no corresponden (`fas fa-whatsapp`), estilos sin glifo en la versión
gratuita (`far fa-gear`) y familias que la página no carga (`bi bi-x` sin Bootstrap Icons).

Sin Django ni dependencias, desde la raíz del proyecto:

    python scripts/auditar_iconos.py              # lista los íconos rotos (archivo:línea)
    python -m unittest scripts.test_auditar_iconos -v
"""
import ast
import difflib
import json
import os
import re
import struct
import sys
import warnings
from functools import lru_cache

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_POR_DEFECTO = 'base.html'
DIRECTORIOS_OMITIDOS = {
    '.git', 'venv', 'node_modules', 'media', 'logs', '__pycache__', 'migrations', '.omc', '.ai',
    '.claude', 'static', 'docs',
}
JS_DE_TERCEROS = re.compile(
    r'^static/(admin|fontawesome-6\.6\.0|fonts|assets/(plugins|js)|assets_riz/(libs|data)|lib|select2|sweetalert2|'
    r'datatables|dropify|codemirror|filepond|fancybox|fancyboxv4|gis|lightbox|owlcarousel|parsley|plyr|'
    r'smartwizard|snackbar|izitoast|calendar|calendariojs|dragula|django_select2|mptt|landing/assets|jsstore|'
    r'animate|alertsDialogsMobile|autocomplement|selectmultiple|smoke\.js-master|passy-js|input-cloak|'
    r'jQuery-Scanner-Detection-master|devtools-detect|device_info|editor_emoji_picker|pdfinvoice|summernote|'
    r'telinput|tz_detect|webpush|imae|js/i18n|js/jsencrypt)/'
    r'|^static/js/(jquery[^/]*|reconnecting-websocket[^/]*|pdfobject|sysend|dfp\.min|lista-icons-fontawesome)\.js$'
    r'|^static/[^/]+\.js$|\.min\.js$'
)
FAMILIAS = (
    ('fa', re.compile(r'^fa-[a-z0-9]+(?:-[a-z0-9]+)*$')),
    ('la', re.compile(r'^la-[a-z0-9]+(?:-[a-z0-9]+)*$')),
    ('icofont', re.compile(r'^icofont-[a-z0-9]+(?:-[a-z0-9]+)*$')),
    ('iconoir', re.compile(r'^iconoir-[a-z0-9]+(?:-[a-z0-9]+)*$')),
    ('bi', re.compile(r'^bi-[a-z0-9]+(?:-[a-z0-9]+)*$')),
)
PREFIJOS_DE_ESTILO = {
    'fa', 'fas', 'far', 'fab', 'fal', 'fat', 'fad', 'fass', 'fa-solid', 'fa-regular', 'fa-brands', 'fa-light',
    'fa-thin', 'fa-duotone', 'fa-sharp', 'fa-classic', 'la', 'las', 'lar', 'lab', 'bi',
}
MODIFICADORES_SIN_REGLA = {'fa-light', 'fa-thin', 'fa-duotone', 'fa-sharp-solid', 'fa-sharp-regular', 'fa-kit'}
CLASE = re.compile(r'^[A-Za-z_][A-Za-z0-9_-]*$')
SELECTOR_SIMPLE = re.compile(
    r'(?:\.(?P<clase>[A-Za-z0-9_-]+))'
    r'|(?:\[class(?P<op>[\^*])=(?P<q>["\']?)(?P<valor>[^"\'\]]+)(?P=q)\])'
)
PSEUDO_ANTES = re.compile(r'::?before$')
EXTERNA_CONOCIDA = (('bootstrap-icons', 'bi'),)
MAX_VARIANTES = 64


def _leer(ruta):
    with open(ruta, encoding='utf-8', errors='replace') as fh:
        return fh.read()


def relativa(ruta):
    return os.path.relpath(ruta, RAIZ).replace(os.sep, '/')


@lru_cache(maxsize=None)
def mapa_de_caracteres(ruta):
    """Códigos Unicode con glifo en un .ttf/.otf (tablas cmap de formato 4 y 12)."""
    with open(ruta, 'rb') as fh:
        datos = fh.read()
    tablas = struct.unpack('>H', datos[4:6])[0]
    inicio = None
    for i in range(tablas):
        etiqueta, _suma, desplazamiento, _largo = struct.unpack('>4sIII', datos[12 + 16 * i:28 + 16 * i])
        if etiqueta == b'cmap':
            inicio = desplazamiento
    if inicio is None:
        return frozenset()
    codigos = set()
    _version, subtablas = struct.unpack('>HH', datos[inicio:inicio + 4])
    for i in range(subtablas):
        _plataforma, _codificacion, desplazamiento = struct.unpack('>HHI', datos[inicio + 4 + 8 * i:inicio + 12 + 8 * i])
        sub = inicio + desplazamiento
        formato = struct.unpack('>H', datos[sub:sub + 2])[0]
        if formato == 4:
            segmentos = struct.unpack('>H', datos[sub + 6:sub + 8])[0] // 2
            finales = struct.unpack('>%dH' % segmentos, datos[sub + 14:sub + 14 + 2 * segmentos])
            base = sub + 16 + 2 * segmentos
            iniciales = struct.unpack('>%dH' % segmentos, datos[base:base + 2 * segmentos])
            deltas = struct.unpack('>%dh' % segmentos, datos[base + 2 * segmentos:base + 4 * segmentos])
            pos_rangos = base + 4 * segmentos
            rangos = struct.unpack('>%dH' % segmentos, datos[pos_rangos:pos_rangos + 2 * segmentos])
            for s in range(segmentos):
                if iniciales[s] == 0xFFFF:
                    continue
                for c in range(iniciales[s], finales[s] + 1):
                    if rangos[s] == 0:
                        glifo = (c + deltas[s]) & 0xFFFF
                    else:
                        pos = pos_rangos + 2 * s + rangos[s] + 2 * (c - iniciales[s])
                        glifo = struct.unpack('>H', datos[pos:pos + 2])[0]
                        if glifo:
                            glifo = (glifo + deltas[s]) & 0xFFFF
                    if glifo:
                        codigos.add(c)
        elif formato == 12:
            grupos = struct.unpack('>I', datos[sub + 12:sub + 16])[0]
            for g in range(grupos):
                desde, hasta, glifo = struct.unpack('>III', datos[sub + 16 + 12 * g:sub + 28 + 12 * g])
                codigos.update(range(desde + (1 if glifo == 0 else 0), hasta + 1))
    return frozenset(codigos)


_PARTE = r'(?:[^%s"\'()]|"[^"]*"|\'[^\']*\'|\((?:[^()"\']|"[^"]*"|\'[^\']*\'|\([^()]*\))*\))+'
_CORTES = {sep: re.compile(_PARTE % re.escape(sep)) for sep in (';', ',')}


def _cortar(texto, separador):
    """Parte `texto` por `separador` sin cortar dentro de comillas ni paréntesis (omite partes vacías)."""
    return _CORTES[separador].findall(texto) or ['']


def _bloques(css):
    """(preludio, cuerpo) de cada bloque de primer nivel, respetando comillas y llaves anidadas."""
    i, n, inicio = 0, len(css), 0
    significativo = re.compile(r'[{}"\';]')
    while i < n:
        m = significativo.search(css, i)
        if not m:
            return
        ch, i = m.group(), m.start()
        if ch in '"\'':
            fin = css.find(ch, i + 1)
            i = n if fin < 0 else fin + 1
            continue
        if ch == ';':
            inicio = i = i + 1
            continue
        if ch == '}':
            inicio = i = i + 1
            continue
        preludio, nivel, j = css[inicio:i].strip(), 1, i + 1
        while j < n and nivel:
            m2 = significativo.search(css, j)
            if not m2:
                j = n
                break
            c2, j = m2.group(), m2.start()
            if c2 in '"\'':
                fin = css.find(c2, j + 1)
                j = n if fin < 0 else fin + 1
                continue
            if c2 == '{':
                nivel += 1
            elif c2 == '}':
                nivel -= 1
            j += 1
        yield preludio, css[i + 1:j - 1]
        inicio = i = j


def _declaraciones(cuerpo):
    resultado = []
    for parte in _cortar(cuerpo, ';'):
        if ':' not in parte:
            continue
        nombre, valor = parte.split(':', 1)
        nombre, valor = nombre.strip().lower(), valor.strip()
        importante = bool(re.search(r'!\s*important\s*$', valor, re.I))
        if importante:
            valor = re.sub(r'!\s*important\s*$', '', valor, flags=re.I).strip()
        resultado.append((nombre, valor, importante))
    return resultado


def _peso(valor):
    valor = (valor or '').strip().lower()
    if valor in ('', 'normal', 'regular', 'inherit', 'initial'):
        return 400
    if valor == 'bold':
        return 700
    try:
        return int(float(valor))
    except ValueError:
        return 400


def _familia(valor):
    primera = _cortar(valor or '', ',')[0].strip()
    return primera.strip('"\'').strip().lower()


def _rangos_unicode(valor):
    rangos = []
    for parte in valor.split(','):
        parte = parte.strip().upper().replace('U+', '')
        if not parte:
            continue
        if '?' in parte:
            rangos.append((int(parte.replace('?', '0'), 16), int(parte.replace('?', 'F'), 16)))
        elif '-' in parte:
            desde, hasta = parte.split('-', 1)
            rangos.append((int(desde, 16), int(hasta, 16)))
        else:
            rangos.append((int(parte, 16), int(parte, 16)))
    return rangos


def _codigos_de_content(valor):
    """Códigos de un `content: "\\f1f8"`; None si no es una cadena (none, normal, attr())."""
    valor = valor.strip()
    if not valor or valor[0] not in '"\'' or valor[-1] != valor[0]:
        return None
    texto = valor[1:-1]
    codigos, i = [], 0
    while i < len(texto):
        if texto[i] == '\\':
            m = re.match(r'\\([0-9a-fA-F]{1,6})\s?', texto[i:])
            if m:
                codigos.append(int(m.group(1), 16))
                i += len(m.group(0))
                continue
            i += 1
            if i < len(texto):
                codigos.append(ord(texto[i]))
            i += 1
            continue
        codigos.append(ord(texto[i]))
        i += 1
    return codigos


class Regla:
    __slots__ = ('clases', 'prefijos', 'antes', 'especificidad', 'orden', 'declaraciones')

    def __init__(self, clases, prefijos, antes, orden, declaraciones):
        self.clases = clases
        self.prefijos = prefijos
        self.antes = antes
        self.especificidad = len(clases) + len(prefijos)
        self.orden = orden
        self.declaraciones = declaraciones

    def aplica(self, clases, cadena):
        if not self.clases <= clases:
            return False
        for operador, valor in self.prefijos:
            if operador == '^' and not cadena.startswith(valor):
                return False
            if operador == '*' and valor not in cadena:
                return False
        return True


@lru_cache(maxsize=None)
def _analizar_css(ruta):
    """Reglas de clase, `@font-face`, variables de :root e `@import` locales de un CSS (una sola vez por archivo)."""
    datos = {'reglas': [], 'caras': [], 'variables': {}, 'clases_definidas': set(), 'importes': []}
    css = re.sub(r'/\*.*?\*/', '', _leer(ruta), flags=re.S)
    for m in re.finditer(r'@import\s+(?:url\()?\s*["\']?([^"\')\s;]+)', css):
        if not re.match(r'^(https?:)?//', m.group(1)):
            datos['importes'].append(os.path.normpath(os.path.join(os.path.dirname(ruta), m.group(1).split('?')[0])))
    _procesar_css(css, ruta, datos)
    return datos


def _procesar_css(css, ruta, datos):
    for preludio, cuerpo in _bloques(css):
        menor = preludio.lower()
        if menor.startswith('@font-face'):
            cara = _cara(_declaraciones(cuerpo), ruta)
            if cara:
                datos['caras'].append(cara)
            continue
        if menor.startswith(('@media', '@supports', '@layer')):
            _procesar_css(cuerpo, ruta, datos)
            continue
        if menor.startswith('@') or not re.search(r'[.\[:]', preludio):
            continue
        declaraciones = [d for d in _declaraciones(cuerpo) if d[0] in (
            'font-family', 'font-weight', 'content', 'mask-image', '-webkit-mask-image') or d[0].startswith('--')]
        for selector in _cortar(preludio, ','):
            selector = selector.strip()
            if selector in (':root', ':host'):
                datos['variables'].update({n: v for n, v, _i in declaraciones if n.startswith('--')})
                continue
            antes = bool(PSEUDO_ANTES.search(selector))
            cuerpo_selector = PSEUDO_ANTES.sub('', selector)
            clases, prefijos, consumido = set(), [], 0
            for simple in SELECTOR_SIMPLE.finditer(cuerpo_selector):
                if simple.start() != consumido:
                    break
                consumido = simple.end()
                if simple.group('clase'):
                    clases.add(simple.group('clase'))
                else:
                    prefijos.append((simple.group('op'), simple.group('valor')))
            if not cuerpo_selector or consumido != len(cuerpo_selector):
                datos['clases_definidas'].update(re.findall(r'\.([A-Za-z0-9_-]+)', selector))
                continue
            datos['clases_definidas'].update(clases)
            if declaraciones:
                datos['reglas'].append((frozenset(clases), tuple(prefijos), antes, declaraciones))


def _cara(declaraciones, ruta_css):
    datos = {nombre: valor for nombre, valor, _imp in declaraciones}
    familia = _familia(datos.get('font-family', ''))
    if not familia:
        return None
    archivo, origen = None, None
    for url in re.findall(r'url\(\s*["\']?([^"\')]+)["\']?\s*\)', datos.get('src', '')):
        limpio = url.split('?')[0].split('#')[0]
        if re.match(r'^(https?:)?//', limpio) or limpio.startswith('data:'):
            continue
        completo = os.path.normpath(os.path.join(os.path.dirname(ruta_css), limpio))
        origen = origen or completo
        base = os.path.splitext(completo)[0]
        candidatos = [completo] if completo.lower().endswith(('.ttf', '.otf')) else [base + '.ttf', base + '.otf']
        archivo = next((c for c in candidatos if os.path.isfile(c)), None)
        if archivo:
            break
    return {
        'familia': familia, 'peso': _peso(datos.get('font-weight')), 'archivo': archivo, 'origen': origen,
        'rangos': _rangos_unicode(datos['unicode-range']) if 'unicode-range' in datos else [(0, 0x10FFFF)],
        'css': relativa(ruta_css),
    }


class HojaDeIconos:
    """Reglas de ícono y `@font-face` de un conjunto ordenado de CSS (el que carga una página)."""

    def __init__(self, rutas_css, externas=()):
        self.rutas = tuple(rutas_css)
        self.externas = tuple(externas)
        self.reglas, self.por_clase, self.caras, self.variables = [], {}, [], {}
        self.clases_definidas, self.faltantes, self._nombres = set(), [], {}
        vistos = set()
        for ruta in self.rutas:
            self._cargar(ruta, vistos)
        self.familias_externas = {familia for url in self.externas for marca, familia in EXTERNA_CONOCIDA if marca in url}

    def _cargar(self, ruta, vistos):
        if ruta in vistos:
            return
        vistos.add(ruta)
        if not os.path.isfile(ruta):
            self.faltantes.append(relativa(ruta))
            return
        datos = _analizar_css(ruta)
        for importado in datos['importes']:
            self._cargar(importado, vistos)
        self.caras += datos['caras']
        self.variables.update(datos['variables'])
        self.clases_definidas |= datos['clases_definidas']
        for clases, prefijos, antes, declaraciones in datos['reglas']:
            regla = Regla(clases, prefijos, antes, len(self.reglas), declaraciones)
            self.reglas.append(regla)
            for clase in clases or ('*',):
                self.por_clase.setdefault(clase, []).append(regla)
            if prefijos and clases:
                self.por_clase.setdefault('*', []).append(regla)

    def _candidatas(self, clases):
        vistas, resultado = set(), []
        for clase in list(clases) + ['*']:
            for regla in self.por_clase.get(clase, ()):
                if id(regla) not in vistas:
                    vistas.add(id(regla))
                    resultado.append(regla)
        return resultado

    def _cascada(self, reglas, propiedad, variables):
        mejor, clave_mejor = None, None
        for regla in reglas:
            for nombre, valor, importante in regla.declaraciones:
                if nombre != propiedad:
                    continue
                clave = (importante, regla.especificidad, regla.orden)
                if clave_mejor is None or clave >= clave_mejor:
                    mejor, clave_mejor = valor, clave
        return self._resolver_var(mejor, variables) if mejor is not None else None

    def _resolver_var(self, valor, variables):
        for _ in range(5):
            m = re.search(r'var\(\s*(--[A-Za-z0-9_-]+)\s*(?:,\s*([^()]*(?:\([^()]*\)[^()]*)*))?\)', valor)
            if not m:
                break
            reemplazo = variables.get(m.group(1), self.variables.get(m.group(1)))
            if reemplazo is None:
                reemplazo = (m.group(2) or '').strip()
            valor = valor[:m.start()] + reemplazo + valor[m.end():]
        return valor

    def resolver(self, clases_en_orden):
        """Lo que pintaría el navegador en `::before` de un elemento con esas clases."""
        clases = frozenset(clases_en_orden)
        cadena = ' '.join(clases_en_orden)
        aplicables = [r for r in self._candidatas(clases) if r.aplica(clases, cadena)]
        propias = [r for r in aplicables if not r.antes]
        antes = [r for r in aplicables if r.antes]
        variables = {}
        for regla in sorted(propias, key=lambda r: (r.especificidad, r.orden)):
            for nombre, valor, _imp in regla.declaraciones:
                if nombre.startswith('--'):
                    variables[nombre] = valor
        familia = self._cascada(propias, 'font-family', variables)
        peso = self._cascada(propias, 'font-weight', variables)
        familia_antes = self._cascada(antes, 'font-family', variables) or familia
        peso_antes = self._cascada(antes, 'font-weight', variables) or peso
        content = self._cascada(antes, 'content', variables)
        mascara = self._cascada(antes, 'mask-image', variables) or self._cascada(antes, '-webkit-mask-image', variables)
        return {
            'familia': _familia(familia_antes) if familia_antes else None,
            'peso': _peso(peso_antes),
            'content': content,
            'mascara': mascara,
        }

    def cara_para(self, familia, peso, codigo):
        caras = [c for c in self.caras if c['familia'] == familia]
        if not caras:
            return None, False
        pesos = sorted({c['peso'] for c in caras})
        if peso in pesos:
            elegido = peso
        elif 400 <= peso <= 500:
            orden = [p for p in pesos if peso <= p <= 500] + sorted([p for p in pesos if p < peso], reverse=True) + [
                p for p in pesos if p > 500]
            elegido = orden[0]
        elif peso < 400:
            orden = sorted([p for p in pesos if p <= peso], reverse=True) + [p for p in pesos if p > peso]
            elegido = orden[0]
        else:
            orden = [p for p in pesos if p >= peso] + sorted([p for p in pesos if p < peso], reverse=True)
            elegido = orden[0]
        for cara in reversed([c for c in caras if c['peso'] == elegido]):
            if not any(desde <= codigo <= hasta for desde, hasta in cara['rangos']):
                continue
            if cara['archivo'] is None:
                return cara, None
            if codigo in mapa_de_caracteres(cara['archivo']):
                return cara, True
        return caras[-1], False

    def evaluar(self, clases_en_orden):
        """('ok' | motivo, detalle) para un elemento con esas clases."""
        tokens = [t for t in clases_en_orden if t]
        if 'bi' in tokens or any(t.startswith('bi-') for t in tokens):
            if 'bi' in self.familias_externas:
                return 'ok', 'Bootstrap Icons desde CDN (no verificable sin red)'
        r = self.resolver(tokens)
        if r['mascara'] and r['mascara'] != 'none':
            return 'ok', 'máscara SVG'
        if r['content'] is None:
            return 'sin_regla', 'ningún CSS cargado define ese nombre'
        codigos = _codigos_de_content(r['content'])
        if not codigos or all(c in (0x20, 0xA0) for c in codigos):
            if any(t.startswith('iconoir-') for t in tokens):
                return 'cuadro', 'Iconoir sin máscara para ese nombre: se pinta un cuadro lleno'
            return 'sin_regla', 'el content resultante está vacío (%s)' % r['content']
        if not r['familia']:
            return 'sin_fuente', 'falta la clase de estilo (fa, fas, far, fab, la, las...): no se aplica fuente de íconos'
        cara, tiene = self.cara_para(r['familia'], r['peso'], codigos[0])
        if cara is None:
            return 'sin_fuente', 'la familia "%s" no tiene @font-face en los CSS cargados' % r['familia']
        if tiene is None:
            return 'ok', 'fuente sin .ttf local para verificar (%s)' % (cara['origen'] or cara['familia'])
        if not tiene:
            return 'sin_glifo', 'la fuente %s (peso %d) no tiene el glifo U+%04X' % (
                os.path.basename(cara['archivo'] or ''), r['peso'], codigos[0])
        return 'ok', '%s U+%04X' % (os.path.basename(cara['archivo']), codigos[0])

    def es_nombre(self, token):
        """Si el token es el nombre de un ícono (y no un modificador como fa-2x o fa-solid)."""
        if token in PREFIJOS_DE_ESTILO or token in MODIFICADORES_SIN_REGLA:
            return False
        familia = next((f for f, patron in FAMILIAS if patron.match(token)), None)
        if familia is None:
            return False
        reglas = self.por_clase.get(token)
        if reglas and not any(r.antes for r in reglas):
            return False
        if not reglas and token in self.clases_definidas:
            return False
        return True

    def nombres_validos(self, familia):
        """Nombres con `::before{content}` o máscara para una familia ('fa', 'la', ...)."""
        if familia not in self._nombres:
            patron = dict(FAMILIAS)[familia]
            self._nombres[familia] = sorted(
                {c for c, reglas in self.por_clase.items() if patron.match(c) and any(r.antes for r in reglas)})
        return self._nombres[familia]


class Proyecto:
    """Plantillas, contexto de cada una (los CSS de su página) y fuentes de íconos."""

    def __init__(self, raiz=RAIZ):
        self.raiz = raiz
        self.directorios = [os.path.join(raiz, 'templates')] + sorted(
            os.path.join(raiz, d, 'templates') for d in os.listdir(raiz)
            if os.path.isdir(os.path.join(raiz, d, 'templates')) and d not in DIRECTORIOS_OMITIDOS)
        self.plantillas = {}
        for directorio in self.directorios:
            for actual, carpetas, archivos in os.walk(directorio):
                carpetas[:] = [c for c in carpetas if c not in ('__pycache__',)]
                for archivo in archivos:
                    if archivo.endswith('.html'):
                        ruta = os.path.join(actual, archivo)
                        nombre = os.path.relpath(ruta, directorio).replace(os.sep, '/')
                        self.plantillas.setdefault(nombre, ruta)
        self._texto = {}
        self._hojas = {}
        self._incluida_por = None

    def texto(self, ruta):
        if ruta not in self._texto:
            self._texto[ruta] = _leer(ruta)
        return self._texto[ruta]

    def _sin_comentarios(self, texto):
        texto = re.sub(r'\{#.*?#\}', lambda m: '\n' * m.group().count('\n'), texto, flags=re.S)
        texto = re.sub(r'\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}', lambda m: '\n' * m.group().count('\n'), texto, flags=re.S)
        return re.sub(r'<!--.*?-->', lambda m: '\n' * m.group().count('\n'), texto, flags=re.S)

    def limpio(self, nombre):
        clave = ('limpio', nombre)
        if clave not in self._texto:
            self._texto[clave] = self._sin_comentarios(self.texto(self.plantillas[nombre]))
        return self._texto[clave]

    def padre(self, nombre):
        m = re.search(r'\{%\s*extends\s+["\']([^"\']+)["\']', self.limpio(nombre))
        return m.group(1) if m and m.group(1) in self.plantillas else None

    def incluidas(self, nombre):
        return [n for n in re.findall(r'\{%\s*include\s+["\']([^"\']+)["\']', self.limpio(nombre)) if n in self.plantillas]

    def css_enlazados(self, nombre):
        texto = self.limpio(nombre)
        locales, externas = [], []
        for etiqueta in re.findall(r'<link\b[^>]*>', texto, flags=re.S | re.I):
            if not re.search(r'stylesheet|\.css', etiqueta, re.I):
                continue
            m = re.search(r'href\s*=\s*["\']([^"\']+)["\']', etiqueta)
            if not m:
                continue
            href = m.group(1).strip()
            estatico = re.match(r"\{%\s*static\s+['\"]([^'\"]+)['\"]\s*%\}", href)
            if estatico:
                href = '/static/' + estatico.group(1)
            if re.match(r'^(https?:)?//', href):
                externas.append(href)
            elif href.startswith('/static/') and '{' not in href:
                ruta = os.path.join(self.raiz, href.split('?')[0].split('#')[0].lstrip('/'))
                if ruta.endswith('.css'):
                    locales.append(ruta)
        return locales, externas

    def cadena(self, nombre):
        cadena, actual = [], nombre
        while actual and actual not in cadena:
            cadena.append(actual)
            actual = self.padre(actual)
        return cadena

    def incluida_por(self):
        if self._incluida_por is None:
            self._incluida_por = {}
            for nombre in self.plantillas:
                for hija in self.incluidas(nombre):
                    self._incluida_por.setdefault(hija, set()).add(nombre)
        return self._incluida_por

    def paginas(self, nombre, vistos=None):
        """Plantillas de página completa (con <html>) en las que termina pintándose `nombre`."""
        vistos = vistos or set()
        if nombre in vistos:
            return set()
        vistos.add(nombre)
        raiz = self.cadena(nombre)[-1]
        if re.search(r'<html|<!doctype', self.texto(self.plantillas[raiz]), re.I):
            return {nombre}
        resultado = set()
        for padre in self.incluida_por().get(nombre, ()):
            resultado |= self.paginas(padre, vistos)
        return resultado

    def hoja_de_pagina(self, nombre):
        locales, externas = [], []
        for eslabon in reversed(self.cadena(nombre)):
            css, ext = self.css_enlazados(eslabon)
            locales += [c for c in css if c not in locales]
            externas += ext
        return self.hoja(tuple(locales), tuple(externas))

    def hoja(self, locales, externas=()):
        clave = (locales, externas)
        if clave not in self._hojas:
            self._hojas[clave] = HojaDeIconos(locales, externas)
        return self._hojas[clave]

    def hoja_por_defecto(self):
        return self.hoja_de_pagina(BASE_POR_DEFECTO)

    def hojas_de_plantilla(self, nombre):
        """{base: hoja} de cada página distinta donde se pinta la plantilla."""
        if ('hojas', nombre) not in self._texto:
            self._texto[('hojas', nombre)] = self._hojas_de_plantilla(nombre)
        return self._texto[('hojas', nombre)]

    def _hojas_de_plantilla(self, nombre):
        paginas = self.paginas(nombre)
        if not paginas:
            return {'%s (por defecto)' % BASE_POR_DEFECTO: self.hoja_por_defecto()}
        resultado = {}
        for pagina in sorted(paginas):
            raiz = self.cadena(pagina)[-1]
            hoja = self.hoja_de_pagina(pagina)
            if not hoja.rutas and not hoja.externas:
                continue
            resultado.setdefault(raiz, hoja)
        return resultado or {'%s (por defecto)' % BASE_POR_DEFECTO: self.hoja_por_defecto()}

    def scripts_de_plantillas(self):
        """{ruta relativa del JS: {plantilla, ...}} según los <script src> de cada plantilla."""
        resultado = {}
        for nombre in self.plantillas:
            texto = self.limpio(nombre)
            for src in re.findall(r'<script\b[^>]*\bsrc\s*=\s*["\']([^"\']+)["\']', texto, flags=re.I):
                estatico = re.match(r"\{%\s*static\s+['\"]([^'\"]+)['\"]\s*%\}", src)
                if estatico:
                    src = '/static/' + estatico.group(1)
                if src.startswith('/static/'):
                    resultado.setdefault(src.split('?')[0].lstrip('/'), set()).add(nombre)
        return resultado


def _expandir(valor):
    """Variantes estáticas de un atributo con etiquetas de plantilla ({% if %}, {{ x|yesno:'a,b' }}).

    Devuelve [(texto, dinamico)]; `dinamico` indica que alguna parte sale de una variable.
    """
    partes = re.split(r'(\{%.*?%\}|\{\{.*?\}\})', valor, flags=re.S)
    nodos, pila = [], []
    actual = nodos
    for parte in partes:
        if not parte:
            continue
        if parte.startswith('{%'):
            contenido = parte[2:-2].strip()
            palabra = contenido.split()[0] if contenido.split() else ''
            if palabra == 'if':
                bloque = {'ramas': [[]], 'tiene_else': False}
                actual.append(bloque)
                pila.append((actual, bloque))
                actual = bloque['ramas'][-1]
            elif palabra in ('elif', 'else') and pila:
                bloque = pila[-1][1]
                bloque['ramas'].append([])
                bloque['tiene_else'] = bloque['tiene_else'] or palabra == 'else'
                actual = bloque['ramas'][-1]
            elif palabra == 'endif' and pila:
                actual, _bloque = pila.pop()
            elif palabra in ('cycle', 'firstof'):
                literales = re.findall(r'"([^"]*)"|\'([^\']*)\'', contenido)
                opciones = [a or b for a, b in literales] or ['']
                actual.append({'ramas': [[o] for o in opciones], 'tiene_else': True})
            continue
        if parte.startswith('{{'):
            literales = [a or b for a, b in re.findall(r'"([^"]*)"|\'([^\']*)\'', parte)]
            opciones = []
            for literal in literales:
                opciones += literal.split(',') if 'yesno' in parte else [literal]
            ramas = [[o] for o in opciones if not re.search(r'[<>=]', o)]
            ramas.append([None])
            actual.append({'ramas': ramas, 'tiene_else': True})
            continue
        actual.append(parte)

    def variantes(lista):
        resultado = [('', False)]
        for nodo in lista:
            if isinstance(nodo, str):
                resultado = [(t + nodo, d) for t, d in resultado]
            elif nodo is None:
                resultado = [(t + ' ', True) for t, d in resultado]
            else:
                opciones = []
                for rama in nodo['ramas']:
                    opciones += variantes(rama)
                if not nodo['tiene_else']:
                    opciones.append(('', False))
                resultado = [(t + o, d or d2) for t, d in resultado for o, d2 in opciones][:MAX_VARIANTES]
        return resultado

    def normalizar(lista):
        salida = []
        for nodo in lista:
            if isinstance(nodo, dict):
                salida.append({'ramas': [normalizar(r) for r in nodo['ramas']], 'tiene_else': nodo['tiene_else']})
            else:
                salida.append(nodo)
        return salida

    return variantes(normalizar(nodos))


def _atributos_class(texto):
    """(desplazamiento, valor) de cada class="..." aunque tenga comillas dentro de {% %} o {{ }}."""
    for m in re.finditer(r'\bclass\s*=\s*(["\'])', texto):
        comilla, i, n = m.group(1), m.end(), len(texto)
        inicio = i
        while i < n:
            if texto.startswith('{%', i) or texto.startswith('{{', i):
                fin = texto.find('%}' if texto[i + 1] == '%' else '}}', i + 2)
                if fin < 0:
                    break
                i = fin + 2
                continue
            if texto[i] == comilla:
                break
            if texto[i] == '\n' and texto.count('\n', inicio, i) > 6:
                break
            i += 1
        if i < n and texto[i] == comilla:
            yield inicio, texto[inicio:i]


def _cadenas_js(texto):
    """(desplazamiento, contenido) de cada literal de cadena JS, saltando comentarios."""
    patron = re.compile(r'//[^\n]*|/\*.*?\*/|\'(?:[^\'\\\n]|\\.)*\'|"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`', re.S)
    for m in patron.finditer(texto):
        bruto = m.group()
        if bruto.startswith('/'):
            continue
        contenido = bruto[1:-1]
        if bruto[0] == '`':
            contenido = re.sub(r'\$\{[^}]*\}', ' {{ x }} ', contenido)
        yield m.start() + 1, contenido


def _cadenas_py(texto):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            arbol = ast.parse(texto)
    except SyntaxError:
        return
    lineas = texto.split('\n')
    desplazamientos = [0]
    for linea in lineas:
        desplazamientos.append(desplazamientos[-1] + len(linea) + 1)
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
            yield desplazamientos[nodo.lineno - 1] + nodo.col_offset, nodo.value


def _linea(texto, desplazamiento):
    return texto.count('\n', 0, desplazamiento) + 1


class Hallazgo:
    __slots__ = ('archivo', 'linea', 'clases', 'nombre', 'motivo', 'detalle', 'bases', 'sugerencia')

    def __init__(self, archivo, linea, clases, nombre, motivo, detalle, base, sugerencia):
        self.archivo, self.linea, self.clases, self.nombre = archivo, linea, clases, nombre
        self.motivo, self.detalle, self.bases, self.sugerencia = motivo, detalle, [base], sugerencia

    def __repr__(self):
        return '%s:%d  "%s"  %s (%s) en %s%s' % (
            self.archivo, self.linea, self.clases, self.motivo, self.detalle, ', '.join(self.bases),
            ('  -> %s' % self.sugerencia) if self.sugerencia else '')


class Auditoria:
    def __init__(self, raiz=RAIZ):
        self.proyecto = Proyecto(raiz)
        self.raiz = raiz
        self._shims = None

    def shims(self):
        if self._shims is None:
            self._shims = {}
            ruta = os.path.join(self.raiz, 'static', 'fontawesome-6.6.0', 'metadata', 'shims.json')
            if os.path.isfile(ruta):
                for viejo, prefijo, nuevo in json.loads(_leer(ruta)):
                    if isinstance(viejo, str):
                        self._shims['fa-' + viejo] = (prefijo or 'fas', 'fa-' + (nuevo or viejo))
        return self._shims

    def sugerir(self, hoja, tokens, nombre, motivo):
        familia = next((f for f, patron in FAMILIAS if patron.match(nombre)), None)
        estilo = [t for t in tokens if t in PREFIJOS_DE_ESTILO]
        resto = [t for t in tokens if t != nombre and t not in PREFIJOS_DE_ESTILO and not hoja.es_nombre(t)]
        if familia == 'fa':
            candidatos = []
            if nombre in self.shims():
                prefijo, nuevo = self.shims()[nombre]
                candidatos.append([prefijo, nuevo])
            for prefijo in ('fas', 'far', 'fab'):
                candidatos.append([prefijo, nombre])
            for parecido in difflib.get_close_matches(nombre, hoja.nombres_validos('fa'), n=3, cutoff=0.75):
                for prefijo in ('fas', 'far', 'fab'):
                    candidatos.append([prefijo, parecido])
            for prefijo, nuevo in candidatos:
                if prefijo == 'far' and estilo and estilo[0] in ('fas', 'fa-solid') and motivo != 'sin_regla':
                    continue
                if hoja.evaluar([prefijo, nuevo] + resto)[0] == 'ok':
                    return ' '.join([prefijo, nuevo] + resto)
            return None
        if familia == 'la':
            for prefijo in ('la', 'las', 'lar', 'lab'):
                if hoja.evaluar([prefijo, nombre] + resto)[0] == 'ok':
                    return ' '.join([prefijo, nombre] + resto)
            for parecido in difflib.get_close_matches(nombre, hoja.nombres_validos('la'), n=3, cutoff=0.75):
                if hoja.evaluar(['la', parecido] + resto)[0] == 'ok':
                    return ' '.join(['la', parecido] + resto)
            return None
        if familia in ('iconoir', 'icofont'):
            parecidos = difflib.get_close_matches(nombre, hoja.nombres_validos(familia), n=1, cutoff=0.7)
            return parecidos[0] if parecidos else None
        return None

    def _evaluar_clases(self, valor, archivo, linea, hojas, completo, hallazgos, vistos):
        for texto, dinamico in _expandir(valor):
            tokens = [t for t in texto.split() if CLASE.match(t)]
            for base, hoja in hojas.items():
                nombres = [t for t in tokens if hoja.es_nombre(t)]
                if not nombres:
                    continue
                otros = [t for t in tokens if t not in nombres]
                tiene_estilo = any(t in PREFIJOS_DE_ESTILO or t.startswith(('iconoir-', 'icofont-')) for t in tokens)
                for nombre in nombres:
                    clases = [t for t in tokens if t in otros or t == nombre]
                    if completo or tiene_estilo:
                        motivo, detalle = hoja.evaluar(clases)
                        if motivo == 'sin_fuente' and not completo and not tiene_estilo:
                            continue
                    else:
                        motivo, detalle = ('ok', '') if nombre in hoja.nombres_validos(
                            next(f for f, p in FAMILIAS if p.match(nombre))) or 'bi' in hoja.familias_externas else (
                            'sin_regla', 'ningún CSS cargado define ese nombre')
                    if motivo == 'sin_fuente' and dinamico:
                        continue
                    if motivo == 'ok':
                        continue
                    clave = (archivo, linea, nombre, ' '.join(clases))
                    if clave in vistos:
                        if base not in vistos[clave].bases:
                            vistos[clave].bases.append(base)
                        continue
                    vistos[clave] = Hallazgo(archivo, linea, ' '.join(clases), nombre, motivo, detalle, base,
                                             self.sugerir(hoja, clases, nombre, motivo))
                    hallazgos.append(vistos[clave])

    def _cadena_suelta(self, contenido):
        """Si un literal parece una lista de clases ('fa fa-check', 'fa-spin')."""
        contenido = contenido.strip()
        return bool(contenido) and len(contenido) < 200 and bool(re.match(r'^[A-Za-z0-9 _\-]+$', contenido))

    def auditar_plantilla(self, nombre, hallazgos, vistos):
        texto = self.proyecto.limpio(nombre)
        hojas = self.proyecto.hojas_de_plantilla(nombre)
        archivo = relativa(self.proyecto.plantillas[nombre])
        cubiertos = set()
        for desplazamiento, valor in _atributos_class(texto):
            cubiertos.update(range(desplazamiento, desplazamiento + len(valor)))
            self._evaluar_clases(valor, archivo, _linea(texto, desplazamiento), hojas, True, hallazgos, vistos)
        for script in re.finditer(r'<script\b[^>]*>(.*?)</script>', texto, flags=re.S | re.I):
            inicio = script.start(1)
            for desplazamiento, contenido in _cadenas_js(script.group(1)):
                absoluto = inicio + desplazamiento
                if absoluto in cubiertos or not self._cadena_suelta(contenido):
                    continue
                self._evaluar_clases(contenido, archivo, _linea(texto, absoluto), hojas, False, hallazgos, vistos)

    def _hojas_de_js(self, relativo, usos):
        hojas = {}
        for plantilla in sorted(usos.get(relativo, ())):
            hojas.update(self.proyecto.hojas_de_plantilla(plantilla))
        return hojas or {'%s (por defecto)' % BASE_POR_DEFECTO: self.proyecto.hoja_por_defecto()}

    def auditar_js(self, ruta, usos, hallazgos, vistos):
        relativo = relativa(ruta)
        texto = _leer(ruta)
        hojas = self._hojas_de_js(relativo, usos)
        for desplazamiento, contenido in _cadenas_js(texto):
            linea = _linea(texto, desplazamiento)
            for interno, valor in _atributos_class(contenido):
                self._evaluar_clases(valor, relativo, linea + contenido.count('\n', 0, interno), hojas, True, hallazgos, vistos)
            if self._cadena_suelta(contenido):
                self._evaluar_clases(contenido, relativo, linea, hojas, False, hallazgos, vistos)

    def auditar_py(self, ruta, hallazgos, vistos):
        relativo = relativa(ruta)
        texto = _leer(ruta)
        hojas = {'%s (por defecto)' % BASE_POR_DEFECTO: self.proyecto.hoja_por_defecto()}
        for desplazamiento, contenido in _cadenas_py(texto):
            linea = _linea(texto, desplazamiento)
            for interno, valor in _atributos_class(contenido):
                self._evaluar_clases(valor, relativo, linea + contenido.count('\n', 0, interno), hojas, True, hallazgos, vistos)
            if self._cadena_suelta(contenido):
                self._evaluar_clases(contenido, relativo, linea, hojas, False, hallazgos, vistos)

    def auditar_json(self, ruta, hallazgos, vistos):
        relativo = relativa(ruta)
        texto = _leer(ruta)
        hojas = {'%s (por defecto)' % BASE_POR_DEFECTO: self.proyecto.hoja_por_defecto()}
        for m in re.finditer(r'"(?:class|classIcon)"\s*:\s*"([^"]+)"', texto):
            self._evaluar_clases(m.group(1), relativo, _linea(texto, m.start()), hojas, True, hallazgos, vistos)

    def auditar_css(self, ruta, plantillas, hallazgos, vistos):
        """Reglas de CSS propio que pintan un glifo (`content` + fuente de íconos) en las páginas que las cargan."""
        texto = _leer(ruta)
        if re.search(r'@font-face\s*\{[^}]*(awesome|icofont)', texto, re.I):
            return
        texto = re.sub(r'/\*.*?\*/', lambda m: re.sub(r'[^\n]', ' ', m.group()), texto, flags=re.S)
        hojas = {}
        for plantilla in sorted(plantillas):
            hojas.update(self.proyecto.hojas_de_plantilla(plantilla))
        relativo = relativa(ruta)
        for m in re.finditer(r'([^{}]+)\{([^{}]*)\}', texto):
            datos = {nombre: valor for nombre, valor, _imp in _declaraciones(m.group(2))}
            familias = [_familia(f) for f in _cortar(datos.get('font-family', ''), ',')]
            codigos = _codigos_de_content(datos.get('content', ''))
            if not codigos or not any(p in f for f in familias for p in ('awesome', 'icofont')):
                continue
            peso, selector = _peso(datos.get('font-weight')), ' '.join(m.group(1).split())
            for base, hoja in hojas.items():
                caras = [hoja.cara_para(f, peso, codigos[0]) for f in familias]
                if any(tiene is not False for cara, tiene in caras if cara is not None):
                    continue
                cargadas = [f for f, (cara, _t) in zip(familias, caras) if cara is not None]
                motivo, detalle = ('sin_glifo', 'U+%04X no está en %s peso %d' % (codigos[0], cargadas[0], peso)) if cargadas \
                    else ('sin_fuente', 'ninguna de las familias %s está cargada' % ', '.join(familias))
                clave = (relativo, _linea(texto, m.start(2)), selector, datos['content'])
                if clave in vistos:
                    if base not in vistos[clave].bases:
                        vistos[clave].bases.append(base)
                    continue
                vistos[clave] = Hallazgo(relativo, clave[1], selector, datos['content'], motivo, detalle, base, None)
                hallazgos.append(vistos[clave])

    def archivos_js(self, usos):
        rutas = set()
        for relativo in usos:
            ruta = os.path.join(self.raiz, relativo)
            if os.path.isfile(ruta) and not JS_DE_TERCEROS.search(relativo):
                rutas.add(ruta)
        for carpeta in ('static/js', 'static/stylenew', 'static/validaciones', 'static/assets_riz/js'):
            for actual, _carpetas, archivos in os.walk(os.path.join(self.raiz, carpeta)):
                for archivo in archivos:
                    ruta = os.path.join(actual, archivo)
                    if archivo.endswith('.js') and not JS_DE_TERCEROS.search(relativa(ruta)):
                        rutas.add(ruta)
        return sorted(rutas)

    def archivos_py(self):
        for actual, carpetas, archivos in os.walk(self.raiz):
            carpetas[:] = sorted(c for c in carpetas if c not in DIRECTORIOS_OMITIDOS and not c.startswith('.'))
            for archivo in sorted(archivos):
                if archivo.endswith('.py') and not archivo.startswith('test_') and archivo != 'auditar_iconos.py':
                    yield os.path.join(actual, archivo)

    def ejecutar(self):
        hallazgos, vistos = [], {}
        for nombre in sorted(self.proyecto.plantillas):
            self.auditar_plantilla(nombre, hallazgos, vistos)
        usos = self.proyecto.scripts_de_plantillas()
        for ruta in self.archivos_js(usos):
            self.auditar_js(ruta, usos, hallazgos, vistos)
        for ruta in self.archivos_py():
            self.auditar_py(ruta, hallazgos, vistos)
        css = {}
        for nombre in self.proyecto.plantillas:
            for ruta in self.proyecto.css_enlazados(nombre)[0]:
                css.setdefault(ruta, set()).add(nombre)
        for ruta in sorted(css):
            if os.path.isfile(ruta):
                self.auditar_css(ruta, css[ruta], hallazgos, vistos)
        for ruta in self.catalogos_json():
            self.auditar_json(ruta, hallazgos, vistos)
        return hallazgos

    def catalogos_json(self):
        """Catálogos JSON de íconos que alguna plantilla o JS carga (selector de íconos del menú)."""
        textos = [self.proyecto.limpio(n) for n in self.proyecto.plantillas]
        textos += [_leer(r) for r in self.archivos_js(self.proyecto.scripts_de_plantillas())]
        rutas = set()
        for texto in textos:
            for relativo in re.findall(r'/(static/[A-Za-z0-9_./-]+\.json)', texto):
                ruta = os.path.join(self.raiz, relativo)
                if os.path.isfile(ruta) and '"class' in _leer(ruta):
                    rutas.add(ruta)
        return sorted(rutas)

    def fuentes_por_base(self):
        """{plantilla base: [(css, fuentes de íconos, archivos que faltan)]} de cada página completa."""
        resultado = {}
        for nombre in sorted(self.proyecto.plantillas):
            cadena = self.proyecto.cadena(nombre)
            if cadena[-1] != nombre or not re.search(r'<html|<!doctype', self.proyecto.texto(self.proyecto.plantillas[nombre]), re.I):
                continue
            hoja = self.proyecto.hoja_de_pagina(nombre)
            caras = sorted({(c['familia'], c['peso'], relativa(c['archivo']) if c['archivo'] else 'sin .ttf: %s' % c['origen'])
                            for c in hoja.caras if c['familia'] and any(
                                p in c['familia'] for p in ('awesome', 'icofont', 'line awesome', 'bootstrap-icons'))})
            resultado[nombre] = {'css': [relativa(r) for r in hoja.rutas], 'externas': list(hoja.externas),
                                 'fuentes': caras, 'faltan': hoja.faltantes}
        return resultado


def main(argumentos):
    auditoria = Auditoria()
    if '--fuentes' in argumentos:
        for base, datos in auditoria.fuentes_por_base().items():
            print(base)
            for familia, peso, archivo in datos['fuentes']:
                print('    %s %d  %s' % (familia, peso, archivo))
            for externa in datos['externas']:
                print('    externa: %s' % externa)
            for falta in datos['faltan']:
                print('    FALTA: %s' % falta)
        return 0
    hallazgos = auditoria.ejecutar()
    for hallazgo in sorted(hallazgos, key=lambda h: (h.archivo, h.linea, h.nombre)):
        print(hallazgo)
    print('%d íconos rotos' % len(hallazgos))
    return 1 if hallazgos else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
