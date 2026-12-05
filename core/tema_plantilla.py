"""Colores de la plantilla original (Rizz, `static/assets_riz/`) a partir de un primario y un secundario.

Módulo puro, sin Django: `python -m unittest core.test_tema_plantilla`. Reutiliza la validación, el
contraste WCAG y el oscurecido de `core/tema_organizacion.py`. Lo usa `crm/tema_resolucion.py` para
la hoja `/crm/tema/<huella>.css` (colores de la plataforma o de la organización) y para la vista
previa. Reglas en `.ai/docs/tema_organizacion.md`.

Con los colores de la plantilla (`DEFECTO`) no se arma ninguna hoja y todo se ve como siempre. Con
otros, la hoja redefine las variables de Bootstrap y los colores fijos del armazón, sin tocar el
vendor:
- Como fondo (botones, insignias, paginación, casillas, barra del menú) cada color va tal cual, con
  el texto encima en blanco, #1f2937 o negro: el primero que llegue a 4,5:1.
- Como texto (enlaces, `.text-primary`, botón con borde, menú activo, migas, `--fc-accion-texto`) va
  el mismo color si llega a 4,5:1 sobre los fondos claros de la plantilla; si no, el mismo tono más
  oscuro. En modo oscuro, el mismo tono más claro.
- `--fc-accion` es la superficie (el color tal cual, con `--fc-accion-contraste` encima), como en
  `static/css/core/tokens_compat.css`; el texto de acento va en `--fc-accion-texto`.
"""
import hashlib
import re
from functools import lru_cache

from core import tema_organizacion as base

VERSION = 2

DEFECTO = {'primario': '#00cdff', 'secundario': '#95a0c5'}

FONDOS_CLAROS = ('#ffffff', '#f7f9fb', '#f4f6f9')
FONDO_TARJETA_OSCURO = '#202221'
FONDOS_OSCUROS = ('#0f1411', FONDO_TARJETA_OSCURO, '#25282d')
TINTE_SUAVE = 0.10
TINTE_BORDE = 0.40
TINTES_ACCION_SUAVE = (0.12, 0.10, 0.08, base.TINTE_MINIMO)
PASOS = 400

PALETAS = (
    {'id': 'original', 'nombre': 'Original', 'primario': DEFECTO['primario'], 'secundario': DEFECTO['secundario']},
) + tuple(p for p in base.PALETAS if p['id'] != 'original')

_NOMBRE_TEXTO = {base.BLANCO: 'blanco', base.OSCURO: 'gris oscuro', base.NEGRO: 'negro'}
_USO_TEXTO = {
    'primario': 'En enlaces, textos y menú activo',
    'secundario': 'En textos y botones con borde',
}
_PATRON_RGB = re.compile(r'^[0-9]{1,3}, [0-9]{1,3}, [0-9]{1,3}$')
_FAMILIA = re.compile(r'\{([ps])_')

_MENU = '.startbar .startbar-menu .navbar-nav .nav-item .nav-link'
_MENU_ABIERTO = _MENU + '[data-bs-toggle=collapse][aria-expanded=true]'
_OSCURO = '[data-bs-theme=dark]'

_SVG_CHECK = ('url("data:image/svg+xml,%3csvg xmlns=\'http://www.w3.org/2000/svg\' viewBox=\'0 0 20 20\'%3e'
              '%3cpath fill=\'none\' stroke=\'{p_sobre_svg}\' stroke-linecap=\'round\' stroke-linejoin=\'round\' '
              'stroke-width=\'3\' d=\'m6 10 3 3 6-6\'/%3e%3c/svg%3e")')
_SVG_RADIO = ('url("data:image/svg+xml,%3csvg xmlns=\'http://www.w3.org/2000/svg\' viewBox=\'-4 -4 8 8\'%3e'
              '%3ccircle r=\'2\' fill=\'{p_sobre_svg}\'/%3e%3c/svg%3e")')
_SVG_GUION = ('url("data:image/svg+xml,%3csvg xmlns=\'http://www.w3.org/2000/svg\' viewBox=\'0 0 20 20\'%3e'
              '%3cpath fill=\'none\' stroke=\'{p_sobre_svg}\' stroke-linecap=\'round\' stroke-linejoin=\'round\' '
              'stroke-width=\'3\' d=\'M6 10h8\'/%3e%3c/svg%3e")')
_SVG_INTERRUPTOR = ('url("data:image/svg+xml,%3csvg xmlns=\'http://www.w3.org/2000/svg\' viewBox=\'-4 -4 8 8\'%3e'
                    '%3ccircle r=\'3\' fill=\'{p_sobre_svg}\'/%3e%3c/svg%3e")')


def _boton(x):
    return (
        ('--bs-btn-color', '{%s_sobre}' % x),
        ('--bs-btn-bg', '{%s_color}' % x),
        ('--bs-btn-border-color', '{%s_color}' % x),
        ('--bs-btn-hover-color', '{%s_sobre}' % x),
        ('--bs-btn-hover-bg', '{%s_hover}' % x),
        ('--bs-btn-hover-border-color', '{%s_hover}' % x),
        ('--bs-btn-focus-shadow-rgb', '{%s_color_rgb}' % x),
        ('--bs-btn-active-color', '{%s_sobre}' % x),
        ('--bs-btn-active-bg', '{%s_activo}' % x),
        ('--bs-btn-active-border-color', '{%s_activo}' % x),
        ('--bs-btn-disabled-color', '{%s_sobre}' % x),
        ('--bs-btn-disabled-bg', '{%s_color}' % x),
        ('--bs-btn-disabled-border-color', '{%s_color}' % x),
        ('box-shadow', '0 1px 2px 0 rgba({%s_color_rgb}, .35)' % x),
    )


def _contorno(x):
    return (
        ('--bs-btn-color', '{%s_texto}' % x),
        ('--bs-btn-border-color', '{%s_color}' % x),
        ('--bs-btn-hover-color', '{%s_sobre}' % x),
        ('--bs-btn-hover-bg', '{%s_color}' % x),
        ('--bs-btn-hover-border-color', '{%s_color}' % x),
        ('--bs-btn-focus-shadow-rgb', '{%s_color_rgb}' % x),
        ('--bs-btn-active-color', '{%s_sobre}' % x),
        ('--bs-btn-active-bg', '{%s_color}' % x),
        ('--bs-btn-active-border-color', '{%s_color}' % x),
        ('--bs-btn-disabled-color', '{%s_texto}' % x),
        ('--bs-btn-disabled-border-color', '{%s_color}' % x),
    )


def _texto(x, sufijo=''):
    return (('color', 'rgba({%s_texto%s_rgb}, var(--bs-text-opacity)) !important' % (x, sufijo)),)


REGLAS = (
    (':root', (
        ('--bs-primary', '{p_color}'),
        ('--bs-primary-rgb', '{p_color_rgb}'),
        ('--bs-primary-text-emphasis', '{p_enfasis}'),
        ('--bs-primary-bg-subtle', '{p_suave}'),
        ('--bs-primary-border-subtle', '{p_borde}'),
        ('--bs-link-color', '{p_texto}'),
        ('--bs-link-color-rgb', '{p_texto_rgb}'),
        ('--bs-link-hover-color', '{p_texto_hover}'),
        ('--bs-link-hover-color-rgb', '{p_texto_hover_rgb}'),
        ('--bs-focus-ring-color', 'rgba({p_color_rgb}, .25)'),
        ('--bs-secondary', '{s_color}'),
        ('--bs-secondary-rgb', '{s_color_rgb}'),
        ('--bs-secondary-text-emphasis', '{s_enfasis}'),
        ('--bs-secondary-bg-subtle', '{s_suave}'),
        ('--bs-secondary-border-subtle', '{s_borde}'),
        ('--bs-border-secondary', '{s_color}'),
        ('--fc-marca', '{p_color}'),
        ('--fc-marca-contraste', '{p_sobre}'),
        ('--fc-accion', '{p_color}'),
        ('--fc-accion-rgb', '{p_color_rgb}'),
        ('--fc-accion-hover', '{p_hover}'),
        ('--fc-accion-contraste', '{p_sobre}'),
        ('--fc-accion-suave', '{p_accion_suave}'),
        ('--fc-accion-texto', '{p_texto}'),
        ('--fc-foco', 'rgba({p_color_rgb}, .35)'),
        ('--fc-secundario', '{s_texto}'),
        ('--fc-secundario-rgb', '{s_texto_rgb}'),
        ('--fc-secundario-contraste', '{s_texto_sobre}'),
        ('--chat-sobre-primario', '{p_sobre}'),
        ('--chat-acento-texto', '{p_texto}'),
    )),
    ('.text-primary', _texto('p')),
    ('.text-secondary', _texto('s')),
    ('.btn-primary', _boton('p')),
    ('.btn-primary:hover', (('background', '{p_hover}'), ('border-color', '{p_hover}'))),
    ('.btn-secondary', _boton('s')),
    ('.btn-outline-primary', _contorno('p')),
    ('.btn-outline-secondary', _contorno('s')),
    ('.badge.bg-primary', (('--bs-badge-color', '{p_sobre}'),)),
    ('.badge.bg-secondary', (('--bs-badge-color', '{s_sobre}'),)),
    ('.nav-pills', (('--bs-nav-pills-link-active-color', '{p_sobre}'), ('--bs-nav-pills-link-active-bg', '{p_color}'))),
    ('.pagination', (
        ('--bs-pagination-active-color', '{p_sobre}'),
        ('--bs-pagination-active-bg', '{p_color}'),
        ('--bs-pagination-active-border-color', '{p_color}'),
    )),
    ('.list-group', (
        ('--bs-list-group-active-color', '{p_sobre}'),
        ('--bs-list-group-active-bg', '{p_color}'),
        ('--bs-list-group-active-border-color', '{p_color}'),
    )),
    ('.progress, .progress-stacked', (('--bs-progress-bar-color', '{p_sobre}'), ('--bs-progress-bar-bg', '{p_color}'))),
    ('.breadcrumb', (('--bs-breadcrumb-item-active-color', '{p_texto}'),)),
    ('.form-check-input:checked, .form-check-input[type=checkbox]:indeterminate',
     (('background-color', '{p_color}'), ('border-color', '{p_color}'))),
    ('.form-check-input:checked[type=checkbox]', (('--bs-form-check-bg-image', _SVG_CHECK),)),
    ('.form-check-input:checked[type=radio]', (('--bs-form-check-bg-image', _SVG_RADIO),)),
    ('.form-check-input[type=checkbox]:indeterminate', (('--bs-form-check-bg-image', _SVG_GUION),)),
    ('.form-switch .form-check-input:checked', (('--bs-form-switch-bg', _SVG_INTERRUPTOR),)),
    ('.form-control:focus, .form-select:focus, .form-check-input:focus', (('border-color', '{p_foco}'),)),
    ('.form-range::-webkit-slider-thumb', (('background-color', '{p_color}'),)),
    ('.form-range::-moz-range-thumb', (('background-color', '{p_color}'),)),
    ('.nav-tabs .nav-item.show .nav-link, .nav-tabs .nav-link.active',
     (('border-bottom', '1px solid {p_color} !important'),)),
    ('{m}.active, {m}:hover'.format(m=_MENU), (('color', '{p_texto}'),)),
    ('{m}.active::before, {m}:hover::before'.format(m=_MENU),
     (('border-color', '{p_color} !important'), ('background-color', '{p_color} !important'))),
    (_MENU_ABIERTO, (('background-color', 'rgba({p_color_rgb}, .05)'),)),
    ('{m}:after, {m} i, {m} span'.format(m=_MENU_ABIERTO), (('color', '{p_texto}'),)),
    (_MENU_ABIERTO + '::before', (('border-color', '{p_color}'), ('background-color', '{p_color}'))),
    (_OSCURO, (
        ('--bs-link-color', '{p_texto_oscuro}'),
        ('--bs-link-color-rgb', '{p_texto_oscuro_rgb}'),
        ('--bs-link-hover-color', '{p_texto_oscuro_hover}'),
        ('--bs-link-hover-color-rgb', '{p_texto_oscuro_hover_rgb}'),
        ('--bs-primary-text-emphasis', '{p_texto_oscuro}'),
        ('--bs-primary-bg-subtle', '{p_suave_oscuro}'),
        ('--bs-primary-border-subtle', '{p_borde_oscuro}'),
        ('--bs-secondary-text-emphasis', '{s_texto_oscuro}'),
        ('--bs-secondary-bg-subtle', '{s_suave_oscuro}'),
        ('--bs-secondary-border-subtle', '{s_borde_oscuro}'),
        ('--fc-accion-suave', '{p_suave_oscuro}'),
        ('--fc-accion-texto', '{p_texto_oscuro}'),
        ('--fc-secundario', '{s_texto_oscuro}'),
        ('--fc-secundario-rgb', '{s_texto_oscuro_rgb}'),
        ('--fc-secundario-contraste', '{s_texto_oscuro_sobre}'),
    )),
    (_OSCURO + ' .text-primary', _texto('p', '_oscuro')),
    (_OSCURO + ' .text-secondary', _texto('s', '_oscuro')),
    (_OSCURO + ' .btn-outline-primary',
     (('--bs-btn-color', '{p_texto_oscuro}'), ('--bs-btn-disabled-color', '{p_texto_oscuro}'))),
    (_OSCURO + ' .btn-outline-secondary',
     (('--bs-btn-color', '{s_texto_oscuro}'), ('--bs-btn-disabled-color', '{s_texto_oscuro}'))),
    (_OSCURO + ' .breadcrumb', (('--bs-breadcrumb-item-active-color', '{p_texto_oscuro}'),)),
    ('{o} {m}.active, {o} {m}:hover, {o} {a}:after, {o} {a} i, {o} {a} span'.format(o=_OSCURO, m=_MENU, a=_MENU_ABIERTO),
     (('color', '{p_texto_oscuro}'),)),
)


def _exigir(valor, campo):
    color = base.normalizar_hex(valor)
    if color is None:
        raise ValueError('El color {} no es válido: escríbelo como #RRGGBB, por ejemplo {}.'.format(
            campo, DEFECTO.get(campo, '#00cdff')))
    return color


def es_defecto(primario, secundario):
    return (base.normalizar_hex(primario), base.normalizar_hex(secundario)) == (DEFECTO['primario'], DEFECTO['secundario'])


def huella(primario, secundario):
    """Huella corta para la URL de la hoja: cambia con los colores y con `VERSION`."""
    texto = 'plantilla:{}:{}:{}'.format(VERSION, _exigir(primario, 'primario'), _exigir(secundario, 'secundario'))
    return hashlib.sha256(texto.encode('ascii')).hexdigest()[:16]


def _contraste_minimo(color, fondos):
    return min(base.contraste(color, fondo) for fondo in fondos)


def _fondos_texto(color, tinte_propio):
    return FONDOS_CLAROS + (base.tinte(color, tinte_propio),)


def _texto_en_claro(color, tinte_propio):
    """El color si llega a 4,5:1 sobre los fondos claros y sobre su propio tinte; si no, el mismo tono
    más oscuro que llega (`oscurecer_hasta` conserva tono y saturación)."""
    return base.oscurecer_hasta(
        color, lambda c: _contraste_minimo(c, _fondos_texto(c, tinte_propio)) >= base.AA_TEXTO)


def _texto_en_oscuro(color, fondos):
    """Para el modo oscuro: el tinte del 40 % (como Bootstrap) o, si no llega, uno más claro."""
    inicio = base.mezclar(color, base.BLANCO, 0.4)
    for paso in range(PASOS + 1):
        candidato = base.mezclar(inicio, base.BLANCO, paso / float(PASOS))
        if _contraste_minimo(candidato, fondos) >= base.AA_TEXTO:
            return candidato
    return base.BLANCO


def _fondo_al_pasar(fondo, sobre, proporcion):
    """Como Bootstrap: con texto blanco el fondo se oscurece; con texto oscuro, se aclara, así el
    texto siempre gana contraste. Si el cambio casi no se nota, se prueba el otro sentido (solo si el
    texto sigue llegando a 4,5:1) y luego el doble de mezcla."""
    hacia, contrario = (base.NEGRO, base.BLANCO) if sobre == base.BLANCO else (base.BLANCO, base.NEGRO)
    for mezcla in (proporcion, proporcion * 2):
        candidato = base.mezclar(fondo, hacia, mezcla)
        if base.contraste(candidato, fondo) >= base.DIFERENCIA_HOVER:
            return candidato
        otro = base.mezclar(fondo, contrario, mezcla)
        if base.contraste(sobre, otro) >= base.AA_TEXTO and base.contraste(otro, fondo) >= base.DIFERENCIA_HOVER:
            return otro
    return base.mezclar(fondo, hacia, proporcion * 2)


def _enfasis(color, suave):
    """`--bs-*-text-emphasis`: el color al 40 % sobre negro (como Bootstrap), con 4,5:1 sobre su suave."""
    return base.oscurecer_hasta(base.mezclar(color, base.NEGRO, 0.6),
                                lambda c: base.contraste(c, suave) >= base.AA_TEXTO)


def _accion_suave(accion, textos):
    """`--fc-accion-suave`: el tinte más visible (12 % a 6 %) sobre el que todos los `textos` llegan."""
    for proporcion in TINTES_ACCION_SUAVE:
        candidato = base.tinte(accion, proporcion)
        if all(base.contraste(t, candidato) >= base.AA_TEXTO for t in textos):
            return candidato
    return base.tinte(accion, base.TINTE_MINIMO)


def _familia(color, tinte_propio):
    sobre = base.texto_contraste(color)
    texto = _texto_en_claro(color, tinte_propio)
    texto_hover = base.mezclar(texto, base.NEGRO, 0.2)
    suave = base.tinte(color, TINTE_SUAVE)
    suave_oscuro = base.mezclar(FONDO_TARJETA_OSCURO, color, 0.2)
    texto_oscuro = _texto_en_oscuro(color, FONDOS_OSCUROS + (suave_oscuro,))
    return {
        'color': color,
        'sobre': sobre,
        'hover': _fondo_al_pasar(color, sobre, 0.15),
        'activo': _fondo_al_pasar(color, sobre, 0.2),
        'texto': texto,
        'texto_hover': texto_hover,
        'texto_sobre': base.texto_contraste(texto),
        'accion_suave': _accion_suave(texto, (texto, texto_hover, base.OSCURO)),
        'enfasis': _enfasis(color, suave),
        'suave': suave,
        'borde': base.tinte(color, TINTE_BORDE),
        'foco': base.mezclar(color, base.BLANCO, 0.2),
        'texto_oscuro': texto_oscuro,
        'texto_oscuro_hover': base.mezclar(texto_oscuro, base.BLANCO, 0.2),
        'texto_oscuro_sobre': base.texto_contraste(texto_oscuro),
        'suave_oscuro': suave_oscuro,
        'borde_oscuro': base.mezclar(color, base.NEGRO, 0.4),
    }


def _ajustes(campo, familia, tinte_propio):
    avisos = []
    color, texto, sobre = familia['color'], familia['texto'], familia['sobre']
    if texto != color:
        avisos.append(
            'Tu {} {} no se lee como texto sobre fondos claros ({}). {} usamos {}, del mismo tono ({}); '
            'en botones y fondos va tal cual.'.format(
                campo, color, base.ratio_texto(_contraste_minimo(color, _fondos_texto(color, tinte_propio))),
                _USO_TEXTO[campo], texto, base.ratio_texto(_contraste_minimo(texto, _fondos_texto(texto, tinte_propio)))))
    if sobre != base.BLANCO:
        avisos.append(
            'Sobre el {}, el texto va en {} ({}); en blanco quedaría en {}.'.format(
                campo, _NOMBRE_TEXTO[sobre], base.ratio_texto(base.contraste(sobre, color)),
                base.ratio_texto(base.contraste(base.BLANCO, color))))
    return avisos


def derivar(primario, secundario):
    """Colores de la hoja para un primario y un secundario. ValueError (mensaje para el usuario) si
    alguno no es #RRGGBB.

    Un color que queda en su valor de la plantilla no se toca: sus reglas no salen en la hoja y no
    tiene ajustes ni contrastes (`cambia`). Con los dos en su valor no se carga ninguna hoja.
    `ajustes` explica lo que cambió por legibilidad en los colores elegidos."""
    p = _exigir(primario, 'primario')
    s = _exigir(secundario, 'secundario')
    cambia = {'primario': p != DEFECTO['primario'], 'secundario': s != DEFECTO['secundario']}
    familias = {'p': _familia(p, base.TINTE_MINIMO), 's': _familia(s, base.TINTE_SECUNDARIO)}
    valores = {'{}_{}'.format(x, clave): valor for x, familia in familias.items() for clave, valor in familia.items()}
    ajustes = (_ajustes('primario', familias['p'], base.TINTE_MINIMO) if cambia['primario'] else []) + (
        _ajustes('secundario', familias['s'], base.TINTE_SECUNDARIO) if cambia['secundario'] else [])
    contrastes = {}
    if cambia['primario']:
        contrastes['boton'] = base.contraste(valores['p_sobre'], p)
        contrastes['enlace'] = _contraste_minimo(valores['p_texto'], FONDOS_CLAROS)
    if cambia['secundario']:
        contrastes['secundario'] = base.contraste(valores['s_sobre'], s)
    return {
        'primario': p,
        'secundario': s,
        'cambia': cambia,
        'valores': valores,
        'ajustes': ajustes,
        'contrastes': contrastes,
        'huella': huella(p, s),
        'es_defecto': not (cambia['primario'] or cambia['secundario']),
    }


def _validados(valores):
    """Cada valor vuelve a pasar por `normalizar_hex`; los tripletes y los colores de los SVG salen
    de esos valores ya validados. Así ningún dato alterado llega al CSS."""
    limpios = {}
    for clave, valor in valores.items():
        color = base.normalizar_hex(valor)
        if color is None or color != valor:
            raise ValueError('Color no válido para {}.'.format(clave))
        limpios[clave] = color
        limpios[clave + '_rgb'] = base.rgb_texto(color)
        limpios[clave + '_svg'] = '%23' + color[1:]
    for clave, valor in limpios.items():
        if clave.endswith('_rgb') and not _PATRON_RGB.fullmatch(valor):
            raise ValueError('Valor RGB no válido para {}.'.format(clave))
    return limpios


def css(derivado):
    """La hoja. Las reglas son constantes y solo los colores validados entran en ellas. Cada
    declaración sale solo si cambió el color que usa (`{p_...}` primario, `{s_...}` secundario); con
    los dos colores de la plantilla la hoja queda vacía."""
    valores = _validados(derivado['valores'])
    activas = {x for x, campo in (('p', 'primario'), ('s', 'secundario')) if derivado['cambia'][campo]}
    reglas = []
    for selector, declaraciones in REGLAS:
        cuerpo = ''.join('{}:{};'.format(propiedad, plantilla.format(**valores))
                         for propiedad, plantilla in declaraciones
                         if set(_FAMILIA.findall(plantilla)) <= activas)
        if cuerpo:
            reglas.append('{}{{{}}}'.format(selector, cuerpo))
    return '\n'.join(reglas) + '\n' if reglas else ''


@lru_cache(maxsize=64)
def hoja(primario, secundario):
    """`css(derivar(...))` con caché por proceso: es una función pura de dos colores ya validados, y la
    hoja se pide en cada página (también sin sesión cuando la plataforma tiene colores)."""
    return css(derivar(primario, secundario))


def paleta_de(primario, secundario):
    return next((p['id'] for p in PALETAS if (p['primario'], p['secundario']) == (primario, secundario)), '')
