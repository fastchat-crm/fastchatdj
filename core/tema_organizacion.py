"""Colores por organización: validación, contraste WCAG y derivación de las variables CSS.

Módulo puro, sin Django: se prueba con `python -m unittest core.test_tema_organizacion`.
Lo usa `crm/tema_resolucion.py`. Diseño y reglas en `.ai/docs/tema_organizacion.md`.

Solo un color que pase `normalizar_hex` (^#[0-9a-fA-F]{6}$) llega al CSS. Todo lo demás
(texto de contraste, hover, suave, triplete RGB) se calcula aquí a partir de esos dos
colores, y `css_de_tema` vuelve a validar cada valor antes de escribirlo.

`static/css/core/tokens.css` usa los dos colores también como texto: `--fc-accion` en
enlaces, en la pestaña activa sobre `--fc-accion-suave` y en el menú sobre un tinte de 6 %;
`--fc-secundario` en `.btn-outline-secondary` sobre blanco y en `.text-secondary` sobre
`--bs-secondary-bg-subtle` (tinte de 10 %). Por eso la acción tiene que llegar a 4,5:1 sobre
su propio tinte de 6 % y el secundario sobre el suyo de 10 % (y con eso, los dos sobre blanco).
"""
import colorsys
import hashlib
import math
import re

VERSION_ALGORITMO = 1

BLANCO = '#ffffff'
OSCURO = '#1f2937'
NEGRO = '#000000'
AA_TEXTO = 4.5
DIFERENCIA_HOVER = 1.15
TINTE_MINIMO = 0.06
TINTE_SECUNDARIO = 0.10
TINTES_SUAVE = (0.12, 0.10, 0.08, TINTE_MINIMO)
PASOS_OSCURECER = 400

BASE = {'primario': '#007b99', 'secundario': '#5d6480'}

PATRON_HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
_PATRON_RGB = re.compile(r'^[0-9]{1,3}, [0-9]{1,3}, [0-9]{1,3}$')

VARIABLES = (
    '--fc-accion',
    '--fc-accion-rgb',
    '--fc-accion-hover',
    '--fc-accion-contraste',
    '--fc-accion-suave',
    '--fc-secundario',
    '--fc-secundario-rgb',
    '--fc-secundario-contraste',
)

PALETAS = (
    {'id': 'original', 'nombre': 'Original', 'primario': '#007b99', 'secundario': '#5d6480'},
    {'id': 'oceano', 'nombre': 'Océano', 'primario': '#1d4ed8', 'secundario': '#0f766e'},
    {'id': 'bosque', 'nombre': 'Bosque', 'primario': '#15803d', 'secundario': '#57534e'},
    {'id': 'ciruela', 'nombre': 'Ciruela', 'primario': '#7e22ce', 'secundario': '#9d174d'},
    {'id': 'carmesi', 'nombre': 'Carmesí', 'primario': '#b91c1c', 'secundario': '#44403c'},
    {'id': 'ambar', 'nombre': 'Ámbar', 'primario': '#b45309', 'secundario': '#7c2d12'},
    {'id': 'grafito', 'nombre': 'Grafito', 'primario': '#334155', 'secundario': '#0e7490'},
    {'id': 'fucsia', 'nombre': 'Fucsia', 'primario': '#be185d', 'secundario': '#6d28d9'},
)

_USO = {
    'primario': 'En enlaces y botones',
    'secundario': 'En botones secundarios y etiquetas',
}


def normalizar_hex(valor):
    """`#rrggbb` en minúsculas si `valor` cumple el patrón estricto; si no, None.

    `fullmatch` y no `match`: con `match`, `$` aceptaría un salto de línea final.
    """
    if not isinstance(valor, str) or not PATRON_HEX.fullmatch(valor):
        return None
    return valor.lower()


def es_hex_valido(valor):
    return normalizar_hex(valor) is not None


def _exigir_hex(valor, campo=None):
    color = normalizar_hex(valor)
    if color is None:
        if campo:
            raise ValueError(
                'El color {} no es válido: usa el formato #RRGGBB, por ejemplo #007b99.'.format(campo))
        raise ValueError('Color no válido: usa el formato #RRGGBB.')
    return color


def hex_a_rgb(color):
    c = _exigir_hex(color)
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def rgb_a_hex(r, g, b):
    for canal in (r, g, b):
        if not isinstance(canal, int) or isinstance(canal, bool) or not 0 <= canal <= 255:
            raise ValueError('Cada canal RGB debe ser un entero entre 0 y 255.')
    return '#{:02x}{:02x}{:02x}'.format(r, g, b)


def rgb_texto(color):
    """Triplete para `rgba(var(--fc-accion-rgb), .1)`: "0, 123, 153"."""
    return '{}, {}, {}'.format(*hex_a_rgb(color))


def _lineal(canal):
    s = canal / 255.0
    if s <= 0.04045:
        return s / 12.92
    return ((s + 0.055) / 1.055) ** 2.4


def luminancia(color):
    """Luminancia relativa WCAG 2.x, de 0 (negro) a 1 (blanco)."""
    r, g, b = hex_a_rgb(color)
    return 0.2126 * _lineal(r) + 0.7152 * _lineal(g) + 0.0722 * _lineal(b)


def contraste(color_a, color_b):
    """Razón de contraste WCAG entre dos colores, de 1 a 21."""
    la, lb = luminancia(color_a), luminancia(color_b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def ratio_texto(valor):
    """Razón para mostrar: truncada (nunca redondea 4,499 a 4,50) y con coma decimal."""
    return '{:.2f}:1'.format(math.floor(valor * 100) / 100).replace('.', ',')


def mezclar(color, otro, proporcion_otro):
    """Mezcla lineal en sRGB: `proporcion_otro` = 0 devuelve `color`; 1 devuelve `otro`."""
    if not 0 <= proporcion_otro <= 1:
        raise ValueError('La proporción de mezcla debe estar entre 0 y 1.')
    a, b = hex_a_rgb(color), hex_a_rgb(otro)
    return rgb_a_hex(*(int(x * (1 - proporcion_otro) + y * proporcion_otro + 0.5) for x, y in zip(a, b)))


def tinte(color, proporcion):
    """`proporcion` del color sobre blanco: el mismo resultado que `rgba(color, proporcion)`."""
    return mezclar(color, BLANCO, 1 - proporcion)


def tono(color):
    """Tono HSV en grados (0-360)."""
    r, g, b = hex_a_rgb(color)
    return colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)[0] * 360


def contraste_como_texto(color, tinte_fondo=TINTE_MINIMO):
    """Contraste del color como texto sobre su propio tinte (el fondo claro más oscuro que usa)."""
    return contraste(color, tinte(color, tinte_fondo))


def legible_como_texto(color, tinte_fondo=TINTE_MINIMO):
    return contraste_como_texto(color, tinte_fondo) >= AA_TEXTO


def _legible_como_secundario(color):
    return legible_como_texto(color, TINTE_SECUNDARIO)


def oscurecer_hasta(color, cumple=legible_como_texto):
    """El color más claro del mismo tono que cumple `cumple`; si ya cumple, el mismo.

    Escala los tres canales por el mismo factor: conserva el tono y la saturación HSV
    y solo baja el brillo (#00cdff al 60 % es #007b99). El negro cumple siempre.
    """
    c = _exigir_hex(color)
    if cumple(c):
        return c
    r, g, b = hex_a_rgb(c)
    for paso in range(1, PASOS_OSCURECER + 1):
        factor = 1 - paso / float(PASOS_OSCURECER)
        candidato = rgb_a_hex(int(r * factor + 0.5), int(g * factor + 0.5), int(b * factor + 0.5))
        if cumple(candidato):
            return candidato
    return NEGRO


def texto_contraste(fondo, minimo=AA_TEXTO):
    """Blanco u oscuro (#1f2937), el que llegue a `minimo` sobre `fondo`.

    En los tonos medios donde ninguno de los dos llega (luminancia ~0,18-0,27) usa negro:
    con blanco y negro siempre hay al menos 4,58:1.
    """
    f = _exigir_hex(fondo)
    for candidato in (BLANCO, OSCURO, NEGRO):
        if contraste(candidato, f) >= minimo:
            return candidato
    return max((BLANCO, NEGRO), key=lambda c: contraste(c, f))


def _hover(accion):
    """Un 15 % más oscuro; si casi no se nota (colores muy oscuros), un 20 % más claro.

    El hover es fondo del botón con texto blanco y color del enlace al pasar sobre blanco:
    la versión clara solo se usa si sigue cumpliendo 4,5:1.
    """
    oscuro = mezclar(accion, NEGRO, 0.15)
    if contraste(oscuro, accion) >= DIFERENCIA_HOVER:
        return oscuro
    claro = mezclar(accion, BLANCO, 0.2)
    if contraste(claro, BLANCO) >= AA_TEXTO:
        return claro
    return oscuro


def _suave(accion, textos):
    """El tinte más visible (12 % a 6 %) sobre el que cada color de `textos` cumple 4,5:1.

    Como `accion` ya cumple sobre su tinte de 6 %, siempre hay uno.
    """
    for proporcion in TINTES_SUAVE:
        candidato = tinte(accion, proporcion)
        if all(contraste(t, candidato) >= AA_TEXTO for t in textos):
            return candidato
    return tinte(accion, TINTE_MINIMO)


def _ajuste(campo, original, usado, tinte_fondo):
    antes = contraste_como_texto(original, tinte_fondo)
    despues = contraste_como_texto(usado, tinte_fondo)
    return {
        'campo': campo,
        'original': original,
        'usado': usado,
        'contraste_original': antes,
        'contraste_usado': despues,
        'mensaje': (
            'Tu color {} {} no alcanza 4,5:1 como texto sobre fondos claros (queda en {}). '
            '{} usamos {}, el mismo tono más oscuro ({}).'
        ).format(campo, original, ratio_texto(antes), _USO[campo], usado, ratio_texto(despues)),
    }


def es_base(primario, secundario):
    return (normalizar_hex(primario), normalizar_hex(secundario)) == (BASE['primario'], BASE['secundario'])


def huella(primario, secundario):
    """Huella corta del tema para la URL de la hoja (cambia si cambia el algoritmo)."""
    p = _exigir_hex(primario, 'primario')
    s = _exigir_hex(secundario, 'secundario')
    texto = '{}:{}:{}'.format(VERSION_ALGORITMO, p, s)
    return hashlib.sha256(texto.encode('ascii')).hexdigest()[:16]


def derivar_tema(primario, secundario):
    """Las 8 variables CSS de una organización a partir de sus dos colores.

    Lanza ValueError (mensaje para el usuario) si algún color no es #RRGGBB.
    `ajustes` explica cada color que el sistema oscureció por legibilidad.
    """
    p = _exigir_hex(primario, 'primario')
    s = _exigir_hex(secundario, 'secundario')
    accion = oscurecer_hasta(p)
    secundario_usado = oscurecer_hasta(s, _legible_como_secundario)
    ajustes = [_ajuste(campo, original, usado, tinte_fondo)
               for campo, original, usado, tinte_fondo in (
                   ('primario', p, accion, TINTE_MINIMO),
                   ('secundario', s, secundario_usado, TINTE_SECUNDARIO))
               if usado != original]
    accion_contraste = texto_contraste(accion)
    hover = _hover(accion)
    suave = _suave(accion, (accion, hover, OSCURO))
    secundario_contraste = texto_contraste(secundario_usado)
    variables = {
        '--fc-accion': accion,
        '--fc-accion-rgb': rgb_texto(accion),
        '--fc-accion-hover': hover,
        '--fc-accion-contraste': accion_contraste,
        '--fc-accion-suave': suave,
        '--fc-secundario': secundario_usado,
        '--fc-secundario-rgb': rgb_texto(secundario_usado),
        '--fc-secundario-contraste': secundario_contraste,
    }
    return {
        'primario': p,
        'secundario': s,
        'variables': variables,
        'ajustes': ajustes,
        'contrastes': {
            'enlace': contraste(accion, suave),
            'boton': contraste(accion_contraste, accion),
            'secundario': contraste(secundario_contraste, secundario_usado),
        },
        'huella': huella(p, s),
        'es_base': es_base(p, s),
    }


def css_de_tema(variables):
    """`:root{...}` con las 8 variables, validando cada valor otra vez antes de escribirlo."""
    partes = []
    for nombre in VARIABLES:
        valor = variables.get(nombre)
        if nombre.endswith('-rgb'):
            if not isinstance(valor, str) or not _PATRON_RGB.fullmatch(valor) \
                    or any(int(x) > 255 for x in valor.split(', ')):
                raise ValueError('Valor RGB no válido para {}.'.format(nombre))
        elif normalizar_hex(valor) is None:
            raise ValueError('Color no válido para {}.'.format(nombre))
        partes.append('{}:{};'.format(nombre, valor.lower()))
    return ':root{' + ''.join(partes) + '}\n'


def paleta_por_id(paleta_id):
    return next((p for p in PALETAS if p['id'] == paleta_id), None)
