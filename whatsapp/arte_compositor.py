"""Compositor del arte del Planificador («Ajusta tu arte», lote 2 del nuevo Crear con IA).

La IA de imagen nunca escribe letras: aquí se ponen encima título, subtítulo, botón, precio y logo. Funciones puras
con Pillow (sin `request` ni base de datos): reciben la imagen, los textos, el diseño y la marca, y devuelven el arte.
La lógica de maqueta y contraste sigue a PostIA del CM (`/home/fastchat/staging_diseno/posteos-ia/app/compositor.py` y `formatos.py`), con los
porcentajes y los esquemas de `.ai/docs/diagramacion_redes_ecuador_2026.md`.

Reglas:
- 6 posiciones de texto y 7 del logo; márgenes del 6,5 % del lado menor; zonas que tapan historias y TikTok.
- Contraste mínimo 4,5:1: si no se alcanza, velo automático (o franja con el color de la marca, si se elige).
- El texto nunca se corta: el título baja de tamaño hasta un mínimo; si aún no cabe, el subtítulo y luego el botón
  salen del arte (`info['quitados']`) y, en último caso, las palabras del título que sobran van en `info['sobra']`
  para el texto del post.
- El logo pasa a su versión blanca sobre fondos oscuros; en reels y TikTok no lleva logo fijo.
- La imagen se ajusta al lienzo recortando al centro (sin costados difuminados).
- Modo libre (`diseno['libre']`, editor de «Ajusta tu arte»): cada elemento (título, subtítulo, botón, precio, logo) va
  en la caja que la persona movió o agrandó, en fracciones del lienzo; la imagen va a sangre completa y el texto se
  ajusta a su caja con la misma letra y el mismo contraste mínimo (placa de color o placa translúcida). `info['cajas']`
  trae las cajas usadas, también en el modo automático, para empezar a editar desde donde estaba cada cosa. Un color
  propio por elemento (`color`; en el botón también `fondo`) es una clave de `COLORES_ELEMENTO` (paleta de la marca,
  blanco o negro), nunca un hex libre; si contrasta poco se avisa en `info['poco_contraste']` sin bloquear.
  `orden` (entero 0–20) decide qué elemento se dibuja encima («Traer al frente» / «Enviar atrás») y `negrita` cambia
  el peso del título o el subtítulo.
"""
import io
import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

DIR_FUENTES = Path(__file__).resolve().parent.parent / 'static' / 'fonts' / 'arte'
OSCURO = (20, 22, 26)
BLANCO = (255, 255, 255)
CONTRASTE_MINIMO = 4.5
MARGEN = 0.065
CALIDAD_JPEG = 90

LIENZOS = {
    'publicacion': (1080, 1350, ''),
    'historia': (1080, 1920, 'historia'),
    'reel': (1080, 1920, 'tiktok'),
    'video': (1080, 1920, 'tiktok'),
}
ZONAS_SEGURAS = {
    'historia': {'arriba': 250 / 1920, 'abajo': 340 / 1920, 'derecha': 0},
    'tiktok': {'arriba': 150 / 1920, 'abajo': 420 / 1920, 'derecha': 150 / 1080},
}

POSICIONES = ('arriba', 'abajo', 'izquierda', 'centro', 'sin_texto', 'derecha')
LOGOS = {'auto': 'Auto', 'sup_izq': 'Sup. izq.', 'sup_der': 'Sup. der.', 'inf_izq': 'Inf. izq.',
         'inf_centro': 'Inf. centro', 'inf_der': 'Inf. der.', 'ninguno': 'Sin logo'}
LOGO_AUTO = {'arriba': 'inf_der', 'abajo': 'inf_der', 'izquierda': 'sup_izq', 'derecha': 'sup_der',
             'centro': 'inf_centro', 'sin_texto': 'inf_der'}
LOGO_POR_RED = {'facebook': 'inf_der', 'instagram': 'inf_der', 'linkedin': 'sup_izq', 'tiktok': 'ninguno',
                'youtube': 'inf_der', 'pinterest': 'inf_der', 'x': 'inf_der'}
FONDOS = {'auto': 'Automático', 'franja': 'Franja de color', 'sin_velo': 'Sin fondo'}
COLORES = ('principal', 'secundario', 'acento', 'oscuro')
COLORES_DEFECTO = {'principal': '#1E3A8A', 'secundario': '#0EA5E9', 'acento': '#F59E0B'}

LETRAS = {
    'moderna': {'nombre': 'Moderna', 'titulo': 'Poppins-Bold.ttf', 'texto': 'Poppins-Regular.ttf',
                'boton': 'Poppins-Bold.ttf', 'interlinea': 1.08},
    'impacto': {'nombre': 'Impacto', 'titulo': 'Anton-Regular.ttf', 'texto': 'Lato-Regular.ttf',
                'boton': 'Lato-Bold.ttf', 'mayusculas': True, 'interlinea': 1.04},
    'elegante': {'nombre': 'Elegante', 'titulo': 'DMSerifDisplay-Regular.ttf', 'texto': 'Lato-Regular.ttf',
                 'boton': 'Lato-Bold.ttf', 'interlinea': 1.06},
    'corporativa': {'nombre': 'Corporativa', 'titulo': ('Montserrat[wght].ttf', 800),
                    'texto': ('Montserrat[wght].ttf', 400), 'boton': ('Montserrat[wght].ttf', 700), 'interlinea': 1.08},
    'editorial': {'nombre': 'Editorial', 'titulo': ('PlayfairDisplay[wght].ttf', 800), 'texto': 'Lato-Regular.ttf',
                  'boton': 'Lato-Bold.ttf', 'interlinea': 1.06},
    'fuerte': {'nombre': 'Fuerte', 'titulo': 'ArchivoBlack-Regular.ttf', 'texto': 'Lato-Regular.ttf',
               'boton': 'Lato-Bold.ttf', 'interlinea': 1.06},
    'manuscrita': {'nombre': 'Manuscrita', 'titulo': 'Pacifico-Regular.ttf', 'texto': 'Poppins-Regular.ttf',
                   'boton': 'Poppins-Bold.ttf', 'interlinea': 1.25},
    'juvenil': {'nombre': 'Juvenil', 'titulo': 'BebasNeue-Regular.ttf', 'texto': 'Poppins-Regular.ttf',
                'boton': 'Poppins-Bold.ttf', 'mayusculas': True, 'interlinea': 0.98},
}

ESQUEMAS = {
    'titular_arriba': {'nombre': 'Titular arriba', 'uso': 24, 'posicion': 'arriba', 'logo': 'inf_der',
                       'fondo': 'auto'},
    'franja_oferta': {'nombre': 'Franja de oferta', 'uso': 16, 'posicion': 'abajo', 'logo': 'inf_der',
                      'fondo': 'franja'},
    'split': {'nombre': 'Split 50/50', 'uso': 14, 'posicion': 'izquierda', 'logo': 'sup_izq', 'fondo': 'franja'},
    'foto_sin_texto': {'nombre': 'Foto sin texto', 'uso': 12, 'posicion': 'sin_texto', 'logo': 'inf_der',
                       'fondo': 'auto'},
    'gancho_vertical': {'nombre': 'Gancho arriba', 'uso': 12, 'posicion': 'arriba', 'logo': 'ninguno',
                        'fondo': 'auto'},
    'portada_tipografica': {'nombre': 'Portada tipográfica', 'uso': 10, 'posicion': 'centro', 'logo': 'inf_izq',
                            'fondo': 'franja', 'solido': True},
    'tipografico_centrado': {'nombre': 'Tipográfico centrado', 'uso': 7, 'posicion': 'centro',
                             'logo': 'inf_centro', 'fondo': 'franja', 'solido': True},
    'grilla_productos': {'nombre': 'Grilla de productos', 'uso': 5, 'posicion': 'arriba', 'logo': 'inf_centro',
                         'fondo': 'auto', 'necesita_productos': True},
}

DISENO_DEFECTO = {'esquema': 'titular_arriba', 'posicion': 'arriba', 'logo': 'auto', 'color': 'principal',
                  'letra': 'moderna', 'fondo': 'auto', 'zoom': 1.0}

ELEMENTOS_LIBRES = ('titulo', 'subtitulo', 'boton', 'precio', 'logo')
ALINEACIONES = ('left', 'center', 'right')
LADO_MINIMO_LIBRE = 0.03
LIBRE_DEFECTO = {
    'titulo': {'x': 0.07, 'y': 0.07, 'w': 0.86, 'h': 0.2, 'alinear': 'left', 'oculto': False},
    'subtitulo': {'x': 0.07, 'y': 0.29, 'w': 0.86, 'h': 0.09, 'alinear': 'left', 'oculto': False},
    'boton': {'x': 0.07, 'y': 0.41, 'w': 0.4, 'h': 0.07, 'alinear': 'center', 'oculto': False},
    'precio': {'x': 0.74, 'y': 0.72, 'w': 0.19, 'h': 0.15, 'alinear': 'center', 'oculto': False},
    'logo': {'x': 0.71, 'y': 0.88, 'w': 0.22, 'h': 0.07, 'alinear': 'right', 'oculto': False},
}
COLORES_ELEMENTO = ('principal', 'secundario', 'acento', 'apoyo_1', 'apoyo_2', 'blanco', 'negro')
ELEMENTOS_CON_COLOR = ('titulo', 'subtitulo', 'boton', 'precio')
ELEMENTOS_CON_PLACA = ('titulo', 'subtitulo', 'precio')
ELEMENTOS_CON_NEGRITA = ('titulo', 'subtitulo')
ORDEN_MAXIMO = 20
PLACAS = {'sin': 'Sin fondo', 'marca': 'Marca', 'blanco': 'Blanco', 'negro': 'Negro', 'translucido': 'Translúcido'}
ALFA_TRANSLUCIDO = 0.55
CONTRASTE_AVISO = 3.0
ALFA_SOMBRA = 0.8
SOMBRAS = {'auto': 'Automática', 'suave': 'Suave', 'fuerte': 'Fuerte', 'sin': 'Sin sombra'}
FUERZA_SOMBRA = {'suave': 0.5, 'fuerte': 1.25}
OPACIDAD_MINIMA = 20
OPACIDAD_MINIMA_FRANJA = 30
ANCLAJE_DE_ALINEAR = {'left': 'izq', 'center': 'centro', 'right': 'der'}
ALINEAR_DE_ANCLAJE = {v: k for k, v in ANCLAJE_DE_ALINEAR.items()}


@dataclass
class Caja:
    x: float
    y: float
    w: float
    h: float

    @property
    def x2(self):
        return self.x + self.w

    @property
    def y2(self):
        return self.y + self.h

    def corta(self, otra):
        return not (self.x2 <= otra.x or otra.x2 <= self.x or self.y2 <= otra.y or otra.y2 <= self.y)

    def tupla(self):
        return int(round(self.x)), int(round(self.y)), int(round(self.x2)), int(round(self.y2))


@dataclass
class Maqueta:
    ancho: int
    alto: int
    margen: int
    imagen: Caja
    texto: Caja = None
    alinear: str = 'left'
    vertical: str = 'top'
    franja: Caja = None
    texto_sobre: str = 'imagen'
    velo: str = None
    logo: Caja = None
    logo_anclaje: str = 'der'
    logo_sobre: str = 'imagen'
    seguras: list = field(default_factory=list)
    util: Caja = None


def lienzo_de(tipo):
    """(ancho, alto, zona segura) del arte final de un tipo de pieza."""
    return LIENZOS.get(tipo, LIENZOS['publicacion'])


def diseno_limpio(crudo):
    """El diseño que manda el navegador, validado contra las opciones conocidas; lo desconocido toma el valor por
    defecto. Nunca lanza."""
    crudo = crudo if isinstance(crudo, dict) else {}
    diseno = dict(DISENO_DEFECTO)
    esquema = crudo.get('esquema')
    if esquema in ESQUEMAS and not ESQUEMAS[esquema].get('necesita_productos'):
        diseno['esquema'] = esquema
    if crudo.get('posicion') in POSICIONES:
        diseno['posicion'] = crudo['posicion']
    if crudo.get('logo') in LOGOS:
        diseno['logo'] = crudo['logo']
    if crudo.get('color') in COLORES:
        diseno['color'] = crudo['color']
    if crudo.get('letra') in LETRAS:
        diseno['letra'] = crudo['letra']
    if crudo.get('fondo') in FONDOS:
        diseno['fondo'] = crudo['fondo']
    franja = _opacidad(crudo.get('franja_opacidad'), OPACIDAD_MINIMA_FRANJA)
    if franja is not None and franja < 100:
        diseno['franja_opacidad'] = franja
    try:
        diseno['zoom'] = round(min(max(float(crudo.get('zoom') or 1), 1.0), 2.5), 2)
    except (TypeError, ValueError):
        diseno['zoom'] = 1.0
    if not math.isfinite(diseno['zoom']):
        diseno['zoom'] = 1.0
    libre = libre_limpio(crudo.get('libre'))
    if libre:
        diseno['libre'] = libre
    encuadre = encuadre_limpio(crudo.get('encuadre'))
    if encuadre:
        diseno['encuadre'] = encuadre
    return diseno


def encuadre_limpio(crudo):
    """El encuadre de la imagen de fondo: desplazamiento {'x', 'y'} entre -0,5 y 0,5 sobre lo que sobra de la imagen
    ampliada (0 = centrada). None si no hay o no se puede leer; nunca lanza."""
    if not isinstance(crudo, dict):
        return None
    try:
        x, y = float(crudo.get('x') or 0), float(crudo.get('y') or 0)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    x, y = round(min(max(x, -0.5), 0.5), 4), round(min(max(y, -0.5), 0.5), 4)
    return {'x': x, 'y': y} if (x or y) else None


def _opacidad(valor, minima):
    """Un porcentaje entero de `minima` a 100, o None si no se puede leer."""
    if isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numero):
        return None
    return int(round(min(max(numero, minima), 100)))


def libre_limpio(crudo):
    """Las cajas del modo libre que manda el navegador: solo elementos conocidos, fracciones finitas acotadas al lienzo,
    tamaño mínimo y alineación válida. Lo que no se puede leer se descarta; nunca lanza."""
    if not isinstance(crudo, dict):
        return {}
    salida = {}
    for elemento in ELEMENTOS_LIBRES:
        datos = crudo.get(elemento)
        if not isinstance(datos, dict):
            continue
        try:
            x, y, w, h = (float(datos.get(clave)) for clave in ('x', 'y', 'w', 'h'))
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(v) for v in (x, y, w, h)):
            continue
        w = min(max(w, LADO_MINIMO_LIBRE), 1.0)
        h = min(max(h, LADO_MINIMO_LIBRE), 1.0)
        x = min(max(x, 0.0), 1.0 - w)
        y = min(max(y, 0.0), 1.0 - h)
        alinear = datos.get('alinear') if datos.get('alinear') in ALINEACIONES else LIBRE_DEFECTO[elemento]['alinear']
        salida[elemento] = {'x': round(x, 4), 'y': round(y, 4), 'w': round(w, 4), 'h': round(h, 4),
                            'alinear': alinear, 'oculto': datos.get('oculto') is True}
        if elemento in ELEMENTOS_CON_COLOR and datos.get('color') in COLORES_ELEMENTO:
            salida[elemento]['color'] = datos['color']
        if elemento == 'boton' and datos.get('fondo') in COLORES_ELEMENTO:
            salida[elemento]['fondo'] = datos['fondo']
        if elemento in ELEMENTOS_CON_PLACA and datos.get('placa') in PLACAS:
            salida[elemento]['placa'] = datos['placa']
        if elemento in ELEMENTOS_CON_PLACA and datos.get('sombra') in SOMBRAS and datos.get('sombra') != 'auto':
            salida[elemento]['sombra'] = datos['sombra']
        opacidad = _opacidad(datos.get('opacidad'), OPACIDAD_MINIMA)
        if elemento in ELEMENTOS_CON_PLACA and opacidad is not None and opacidad < 100:
            salida[elemento]['opacidad'] = opacidad
        if elemento in ELEMENTOS_CON_NEGRITA and isinstance(datos.get('negrita'), bool):
            salida[elemento]['negrita'] = datos['negrita']
        orden = datos.get('orden')
        if isinstance(orden, int) and not isinstance(orden, bool) and 0 <= orden <= ORDEN_MAXIMO:
            salida[elemento]['orden'] = orden
    return salida


def orden_de_dibujo(libre):
    """Los elementos del modo libre en el orden en que se dibujan (el primero queda al fondo): por `orden` de cada
    caja («Traer al frente» / «Enviar atrás» del editor) y, sin `orden`, en el de `ELEMENTOS_LIBRES`."""
    libre = libre if isinstance(libre, dict) else {}

    def clave(elemento):
        indice = ELEMENTOS_LIBRES.index(elemento)
        orden = (libre.get(elemento) or {}).get('orden')
        return (orden if isinstance(orden, int) else indice, indice)

    return sorted(ELEMENTOS_LIBRES, key=clave)


def rol_de_texto(elemento, datos):
    """Rol de letra del título o el subtítulo en el modo libre: el título es negrita salvo `negrita: False` (usa la
    letra del texto) y el subtítulo es regular salvo `negrita: True` (usa la letra del botón, que es negrita)."""
    negrita = (datos or {}).get('negrita')
    if elemento == 'titulo':
        return 'texto' if negrita is False else 'titulo'
    return 'boton' if negrita is True else 'texto'


def hex_a_rgb(valor, defecto='#000000'):
    valor = str(valor or defecto).strip().lstrip('#')
    if len(valor) == 3:
        valor = ''.join(c * 2 for c in valor)
    try:
        return tuple(int(valor[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return hex_a_rgb(defecto)


def _lineal(color):
    color = np.asarray(color, dtype=np.float32) / 255.0
    return np.where(color <= 0.03928, color / 12.92, ((color + 0.055) / 1.055) ** 2.4)


def luminancia(color):
    r, g, b = _lineal(color[:3])
    return float(0.2126 * r + 0.7152 * g + 0.0722 * b)


def contraste(l1, l2):
    alto, bajo = max(l1, l2), min(l1, l2)
    return (alto + 0.05) / (bajo + 0.05)


def mejor_texto(fondo):
    return BLANCO if contraste(1.0, fondo) >= contraste(luminancia(OSCURO), fondo) else OSCURO


def _lum_zona(imagen, caja):
    x0, y0, x1, y1 = caja.tupla()
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(imagen.width, x1), min(imagen.height, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return np.array([0.5])
    zona = imagen.crop((x0, y0, x1, y1)).convert('RGB')
    zona.thumbnail((96, 96))
    lin = _lineal(np.asarray(zona))
    return (0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]).ravel()


@lru_cache(maxsize=256)
def _cargar(archivo, tamano, peso):
    fuente = ImageFont.truetype(str(DIR_FUENTES / archivo), max(8, int(tamano)))
    if peso:
        try:
            fuente.set_variation_by_axes([peso])
        except (OSError, ValueError):
            return fuente
    return fuente


def fuente(letra, rol, tamano):
    especificacion = LETRAS.get(letra, LETRAS['moderna'])[rol]
    archivo, peso = especificacion if isinstance(especificacion, tuple) else (especificacion, None)
    return _cargar(archivo, int(tamano), peso)


def _forma(ancho, alto):
    proporcion = ancho / alto
    if proporcion < 0.7:
        return 'vertical'
    if proporcion < 0.92:
        return 'retrato'
    if proporcion <= 1.1:
        return 'cuadrado'
    return 'horizontal'


def _lado(posicion_logo):
    if posicion_logo.endswith('izq'):
        return 'izq'
    return 'der' if posicion_logo.endswith('der') else 'centro'


def maquetar(ancho, alto, posicion='arriba', logo='auto', zona='', hay_logo=True):
    """Las cajas del arte (imagen, texto, franja, logo y zonas seguras) en píxeles para ese lienzo."""
    forma = _forma(ancho, alto)
    margen = round(max(MARGEN * min(ancho, alto), 20))
    seguras = ZONAS_SEGURAS.get(zona, {'arriba': 0, 'abajo': 0, 'derecha': 0})
    s_arriba, s_abajo, s_derecha = seguras['arriba'] * alto, seguras['abajo'] * alto, seguras['derecha'] * ancho
    x0 = margen
    y0 = max(margen, s_arriba + margen * 0.5)
    x1 = ancho - max(margen, s_derecha + margen * 0.3) if s_derecha else ancho - margen
    y1 = alto - max(margen, s_abajo + margen * 0.5) if s_abajo else alto - margen
    cw, ch = x1 - x0, y1 - y0
    posicion = posicion if posicion in POSICIONES else 'arriba'
    mq = Maqueta(ancho=ancho, alto=alto, margen=margen, imagen=Caja(0, 0, ancho, alto))
    if s_arriba or s_abajo:
        mq.seguras = [Caja(0, 0, ancho, s_arriba), Caja(0, alto - s_abajo, ancho, s_abajo)]
        if s_derecha:
            mq.seguras.append(Caja(ancho - s_derecha, alto * 0.31, s_derecha, alto * 0.47))
    if posicion == 'arriba':
        alto_t = ch * (0.52 if forma == 'horizontal' else 0.40)
        ancho_t = cw * (0.72 if forma == 'horizontal' else 1)
        mq.texto, mq.vertical, mq.velo = Caja(x0, y0, ancho_t, alto_t), 'top', 'top'
    elif posicion == 'abajo':
        if forma == 'vertical':
            alto_t = ch * 0.34
            mq.texto, mq.vertical, mq.velo = Caja(x0, y1 - alto_t, cw, alto_t), 'bottom', 'bottom'
        else:
            alto_f = alto * (0.36 if forma == 'horizontal' else 0.30)
            mq.imagen = Caja(0, 0, ancho, alto - alto_f)
            mq.franja = Caja(0, alto - alto_f, ancho, alto_f)
            mq.texto = Caja(x0, alto - alto_f + margen * 0.55, cw, alto_f - margen * 1.55)
            mq.vertical, mq.texto_sobre = 'center', 'franja'
    elif posicion in ('izquierda', 'derecha'):
        if forma == 'vertical':
            ancho_t = cw * 0.80
            x_t = x0 if posicion == 'izquierda' else x1 - ancho_t
            mq.texto = Caja(x_t, y0 + ch * 0.26, ancho_t, ch * 0.46)
            mq.vertical, mq.velo = 'center', 'left' if posicion == 'izquierda' else 'right'
            mq.alinear = 'left' if posicion == 'izquierda' else 'right'
        else:
            ancho_f = ancho * (0.47 if forma == 'horizontal' else 0.46)
            if posicion == 'izquierda':
                mq.franja, mq.imagen = Caja(0, 0, ancho_f, alto), Caja(ancho_f, 0, ancho - ancho_f, alto)
                mq.texto = Caja(x0, y0, ancho_f - x0 - margen * 0.6, ch)
            else:
                mq.franja, mq.imagen = Caja(ancho - ancho_f, 0, ancho_f, alto), Caja(0, 0, ancho - ancho_f, alto)
                mq.texto = Caja(ancho - ancho_f + margen * 0.6, y0, x1 - (ancho - ancho_f + margen * 0.6), ch)
            mq.vertical, mq.texto_sobre = 'center', 'franja'
    elif posicion == 'centro':
        mq.texto = Caja(x0 + cw * 0.05, y0 + ch * 0.22, cw * 0.90, ch * 0.56)
        mq.alinear, mq.vertical, mq.velo = 'center', 'center', 'full'
    if logo == 'auto':
        logo = 'ninguno' if zona == 'tiktok' else LOGO_AUTO[posicion]
    if hay_logo and logo != 'ninguno':
        ancho_l = ancho * (0.17 if forma == 'horizontal' else 0.22)
        alto_l = alto * (0.11 if forma == 'horizontal' else 0.05 if forma == 'vertical' else 0.07)
        if posicion == 'sin_texto':
            ancho_l, alto_l = ancho_l * 0.75, alto_l * 0.75
        anclaje = _lado(logo)
        x_l = {'izq': x0, 'centro': (ancho - ancho_l) / 2, 'der': x1 - ancho_l}[anclaje]
        y_l = y0 if logo.startswith('sup') else y1 - alto_l
        if mq.franja and posicion in ('izquierda', 'derecha'):
            fx0 = mq.franja.x + (x0 if posicion == 'izquierda' else margen * 0.6)
            fx1 = mq.franja.x2 - (margen * 0.6 if posicion == 'izquierda' else ancho - x1)
            x_l = {'izq': fx0, 'centro': (fx0 + fx1 - ancho_l) / 2, 'der': fx1 - ancho_l}[anclaje]
        if mq.franja and posicion == 'abajo' and logo.startswith('inf'):
            y_l = mq.franja.y + (mq.franja.h - alto_l) / 2
        mq.logo, mq.logo_anclaje = Caja(x_l, y_l, ancho_l, alto_l), anclaje
        if mq.franja and mq.logo.corta(mq.franja) and mq.franja.x <= mq.logo.x and mq.logo.x2 <= mq.franja.x2 + 1:
            mq.logo_sobre = 'franja'
        _evitar_choque(mq, posicion)
    mq.util = Caja(max(mq.imagen.x, x0), max(mq.imagen.y, y0), min(mq.imagen.x2, x1) - max(mq.imagen.x, x0),
                   min(mq.imagen.y2, y1) - max(mq.imagen.y, y0))
    return mq


def _evitar_choque(mq, posicion):
    """Si el logo cae sobre el bloque de texto, el texto cede espacio: nunca se tapan."""
    texto, logo, margen = mq.texto, mq.logo, mq.margen
    if not texto or not logo or not texto.corta(logo):
        return
    if mq.franja and posicion == 'abajo' and logo.y > mq.franja.y - 1:
        if mq.logo_anclaje == 'der':
            texto.w = logo.x - margen * 0.5 - texto.x
        elif mq.logo_anclaje == 'izq':
            nuevo = logo.x2 + margen * 0.5
            texto.w -= nuevo - texto.x
            texto.x = nuevo
        else:
            texto.h = logo.y - margen * 0.3 - texto.y
        return
    if logo.y + logo.h / 2 < texto.y + texto.h / 2:
        nuevo = logo.y2 + margen * 0.45
        texto.h -= nuevo - texto.y
        texto.y = nuevo
    else:
        texto.h = min(texto.h, logo.y - margen * 0.45 - texto.y)


def llenar(imagen, ancho, alto, zoom=1.0, encuadre=None):
    """La imagen al tamaño pedido, recortada (cover) y con el acercamiento elegido; `encuadre` ({'x', 'y'} de -0,5 a
    0,5) corre el recorte sobre lo que sobra de la imagen, sin él queda centrada."""
    ex = (encuadre or {}).get('x') or 0.0
    ey = (encuadre or {}).get('y') or 0.0
    centro = (min(max(0.5 + ex, 0.0), 1.0), min(max(0.5 + ey, 0.0), 1.0))
    salida = ImageOps.fit(imagen.convert('RGB'), (ancho, alto), Image.LANCZOS, centering=centro)
    zoom = min(max(float(zoom or 1), 1.0), 2.5)
    if zoom > 1.01:
        cw, ch = int(ancho / zoom), int(alto / zoom)
        izquierda, arriba = int((ancho - cw) * centro[0]), int((alto - ch) * centro[1])
        salida = salida.crop((izquierda, arriba, izquierda + cw, arriba + ch)).resize((ancho, alto), Image.LANCZOS)
    return salida


def _velo(lienzo, mq, color, alfa):
    ancho, alto = lienzo.size
    texto = mq.texto
    filas = np.arange(alto, dtype=np.float32)[:, None]
    columnas = np.arange(ancho, dtype=np.float32)[None, :]
    difuso = max(texto.h * 0.7, mq.margen * 2.5)
    if mq.velo == 'top':
        mascara = np.clip(1 - (filas - texto.y2) / difuso, 0, 1) * np.ones((1, ancho))
    elif mq.velo == 'bottom':
        mascara = np.clip(1 - (texto.y - filas) / difuso, 0, 1) * np.ones((1, ancho))
    elif mq.velo == 'left':
        mascara = np.clip(1 - (columnas - texto.x2) / difuso, 0, 1) * np.ones((alto, 1))
    elif mq.velo == 'right':
        mascara = np.clip(1 - (texto.x - columnas) / difuso, 0, 1) * np.ones((alto, 1))
    else:
        mascara = np.full((alto, ancho), 0.85, dtype=np.float32)
    limite = np.zeros((alto, ancho), dtype=np.float32)
    x0, y0, x1, y1 = mq.imagen.tupla()
    limite[max(0, y0):y1, max(0, x0):x1] = 1
    capa = Image.fromarray((mascara * limite * alfa * 255).astype(np.uint8), 'L')
    salida = lienzo.copy()
    salida.paste(Image.new('RGB', lienzo.size, color), (0, 0), capa)
    return salida


def _envolver(texto, letra_fuente, ancho, max_lineas):
    palabras = texto.split()
    if not palabras:
        return []
    lineas, actual = [], ''
    for palabra in palabras:
        if letra_fuente.getlength(palabra) > ancho:
            return None
        prueba = (actual + ' ' + palabra).strip()
        if letra_fuente.getlength(prueba) <= ancho:
            actual = prueba
        else:
            lineas.append(actual)
            actual = palabra
    lineas.append(actual)
    return lineas if len(lineas) <= max_lineas else None


def _medir(textos, letra, caja, base):
    """El tamaño mayor en que título, subtítulo y botón caben en la caja sin cortarse."""
    config = LETRAS.get(letra, LETRAS['moderna'])
    titulo = (textos.get('titulo') or '').strip()
    if config.get('mayusculas'):
        titulo = titulo.upper()
    subtitulo = (textos.get('subtitulo') or '').strip()
    boton = (textos.get('boton') or '').strip()
    interlinea = config.get('interlinea', 1.08)
    quitados = []
    for _intento in range(3):
        tamano, minimo = base, base * 0.36
        while tamano >= minimo:
            f_titulo = fuente(letra, 'titulo', tamano)
            l_titulo = _envolver(titulo, f_titulo, caja.w, 4) if titulo else []
            if l_titulo is not None:
                t_sub = max(min(tamano * 0.42, base * 0.30), base * 0.20)
                f_sub = fuente(letra, 'texto', t_sub)
                l_sub = _envolver(subtitulo, f_sub, caja.w, 3) if subtitulo else []
                if l_sub is not None:
                    f_boton = fuente(letra, 'boton', t_sub * 0.92)
                    alto_b = t_sub * 2.15 if boton else 0
                    ancho_b = (f_boton.getlength(boton) + alto_b * 1.3) if boton else 0
                    asc, desc = f_titulo.getmetrics()
                    alto_t = (len(l_titulo) - 1) * tamano * interlinea + asc + desc if l_titulo else 0
                    s_asc, s_desc = f_sub.getmetrics()
                    alto_s = (len(l_sub) - 1) * t_sub * 1.32 + s_asc + s_desc if l_sub else 0
                    hueco1 = tamano * 0.28 if (l_titulo and l_sub) else 0
                    hueco2 = tamano * 0.42 if ((l_titulo or l_sub) and boton) else 0
                    total = alto_t + hueco1 + alto_s + hueco2 + alto_b
                    if total <= caja.h and ancho_b <= caja.w:
                        return {'titulo': l_titulo, 'sub': l_sub, 'boton': boton, 'tamano': tamano, 't_sub': t_sub,
                                'alto_t': alto_t, 'alto_s': alto_s, 'hueco1': hueco1, 'hueco2': hueco2,
                                'alto_b': alto_b, 'ancho_b': ancho_b, 'total': total, 'interlinea': interlinea,
                                'quitados': quitados, 'sobra': ''}
            tamano *= 0.94
        if subtitulo:
            quitados.append('subtitulo')
            subtitulo = ''
        elif boton:
            quitados.append('boton')
            boton = ''
        else:
            break
    tamano = base * 0.36
    f_titulo = fuente(letra, 'titulo', tamano)
    palabras, lineas, sobra = titulo.split(), [], []
    while palabras:
        lineas = _envolver(' '.join(palabras), f_titulo, caja.w, 4)
        if lineas is not None:
            break
        sobra.insert(0, palabras.pop())
    asc, desc = f_titulo.getmetrics()
    alto_t = (len(lineas or []) - 1) * tamano * interlinea + asc + desc
    return {'titulo': lineas or [], 'sub': [], 'boton': '', 'tamano': tamano, 't_sub': 0, 'alto_t': alto_t,
            'alto_s': 0, 'hueco1': 0, 'hueco2': 0, 'alto_b': 0, 'ancho_b': 0, 'total': alto_t,
            'interlinea': interlinea, 'quitados': quitados + (['titulo'] if sobra else []), 'sobra': ' '.join(sobra)}


def sombra_texto(lienzo, trazos, color_texto, tamano, fuerza=1.0):
    """Sombra bajo el texto («Sin fondo» o la que eligió la persona): oscura bajo un texto claro y clara bajo uno oscuro,
    desenfocada y un poco corrida; `fuerza` la aclara (suave) o la marca más (fuerte). `trazos` = [((x, y), texto,
    fuente)]. Pinta sobre `lienzo` en el sitio."""
    if not trazos:
        return
    mascara = Image.new('L', lienzo.size, 0)
    dibujo = ImageDraw.Draw(mascara)
    corrido = max(1, round(tamano * 0.03))
    borde = max(1, round(tamano * 0.07))
    for (x, y), texto, letra_fuente in trazos:
        dibujo.text((x + corrido, y + corrido), texto, font=letra_fuente, fill=255, stroke_width=borde, stroke_fill=255)
    mascara = mascara.filter(ImageFilter.GaussianBlur(max(2.0, tamano * 0.07)))
    mascara = mascara.point(lambda valor: int(min(255, valor * 1.6 * fuerza) * min(1.0, ALFA_SOMBRA * fuerza)))
    color = (0, 0, 0) if color_texto == BLANCO else (255, 255, 255)
    lienzo.paste(Image.new('RGB', lienzo.size, color), (0, 0), mascara)


def _dibujar(lienzo, bloque, caja, y0, alinear, color, letra, paleta, fondo, sombra=False):
    def x_de(ancho):
        if alinear == 'left':
            return caja.x
        return caja.x + (caja.w - ancho) / 2 if alinear == 'center' else caja.x2 - ancho

    if sombra:
        trazos, y = [], y0
        if bloque['titulo']:
            f_titulo = fuente(letra, 'titulo', bloque['tamano'])
            trazos += [((x_de(f_titulo.getlength(linea)), y + i * bloque['tamano'] * bloque['interlinea']), linea,
                        f_titulo) for i, linea in enumerate(bloque['titulo'])]
            y += bloque['alto_t'] + bloque['hueco1']
        if bloque['sub']:
            f_sub = fuente(letra, 'texto', bloque['t_sub'])
            trazos += [((x_de(f_sub.getlength(linea)), y + i * bloque['t_sub'] * 1.32), linea, f_sub)
                       for i, linea in enumerate(bloque['sub'])]
        sombra_texto(lienzo, trazos, color, bloque['tamano'])
    dibujo = ImageDraw.Draw(lienzo)
    y = y0
    cajas = {}
    if bloque['titulo']:
        f_titulo = fuente(letra, 'titulo', bloque['tamano'])
        ancho_t = max(f_titulo.getlength(linea) for linea in bloque['titulo'])
        cajas['titulo'] = Caja(x_de(ancho_t), y, ancho_t, bloque['alto_t'])
        for i, linea in enumerate(bloque['titulo']):
            dibujo.text((x_de(f_titulo.getlength(linea)), y + i * bloque['tamano'] * bloque['interlinea']), linea,
                        font=f_titulo, fill=color)
        y += bloque['alto_t'] + bloque['hueco1']
    if bloque['sub']:
        f_sub = fuente(letra, 'texto', bloque['t_sub'])
        ancho_s = max(f_sub.getlength(linea) for linea in bloque['sub'])
        cajas['subtitulo'] = Caja(x_de(ancho_s), y, ancho_s, bloque['alto_s'])
        for i, linea in enumerate(bloque['sub']):
            dibujo.text((x_de(f_sub.getlength(linea)), y + i * bloque['t_sub'] * 1.32), linea, font=f_sub, fill=color)
        y += bloque['alto_s']
    if bloque['boton']:
        y += bloque['hueco2']
        fondo_b = paleta['acento']
        if contraste(luminancia(fondo_b), fondo) < 1.6:
            fondo_b = BLANCO if fondo < 0.4 else paleta['principal']
        x_b = x_de(bloque['ancho_b'])
        cajas['boton'] = Caja(x_b, y, bloque['ancho_b'], bloque['alto_b'])
        dibujo.rounded_rectangle((x_b, y, x_b + bloque['ancho_b'], y + bloque['alto_b']), radius=bloque['alto_b'] / 2,
                                 fill=fondo_b)
        dibujo.text((x_b + bloque['ancho_b'] / 2, y + bloque['alto_b'] / 2), bloque['boton'],
                    font=fuente(letra, 'boton', bloque['t_sub'] * 0.92), fill=mejor_texto(luminancia(fondo_b)),
                    anchor='mm')
    return cajas


def _precio(lienzo, mq, precio, paleta, letra):
    ancho, alto = mq.ancho, mq.alto
    radio = min(ancho, alto) * 0.095
    util = mq.util or mq.imagen
    ocupado = [c for c in (mq.texto, mq.logo) if c] + list(mq.seguras)
    candidatos = [(util.x + radio, util.y2 - radio), (util.x2 - radio, util.y + radio),
                  (util.x2 - radio, util.y2 - radio), (util.x + radio, util.y + radio),
                  (util.x2 - radio, (util.y + util.y2) / 2), (util.x + radio, (util.y + util.y2) / 2)]
    libres = [(x, y) for x, y in candidatos
              if not any(Caja(x - radio, y - radio, 2 * radio, 2 * radio).corta(o) for o in ocupado)]
    if not libres:
        radio *= 0.75
        libres = [min(candidatos, key=lambda p: sum(Caja(p[0] - radio, p[1] - radio, 2 * radio, 2 * radio).corta(o)
                                                   for o in ocupado))]
    cx, cy = libres[0]
    dibujo = ImageDraw.Draw(lienzo)
    fondo = paleta['acento']
    dibujo.ellipse((cx - radio, cy - radio, cx + radio, cy + radio), fill=fondo)
    tamano = radio * 0.62
    while tamano > 10 and fuente(letra, 'boton', tamano).getlength(precio) > radio * 1.55:
        tamano *= 0.92
    dibujo.text((cx, cy), precio, font=fuente(letra, 'boton', tamano), fill=mejor_texto(luminancia(fondo)), anchor='mm')
    return Caja(cx - radio, cy - radio, 2 * radio, 2 * radio)


def luminancia_logo(logo):
    """Luminancia del color promedio de lo visible del logo (pesado por su transparencia)."""
    datos = np.asarray(logo.convert('RGBA').resize((64, 64)), dtype=np.float32)
    peso = datos[..., 3:4] / 255.0
    if float(peso.sum()) < 1:
        return 0.0
    promedio = (datos[..., :3] * peso).sum(axis=(0, 1)) / float(peso.sum())
    return luminancia(tuple(promedio))


def logo_blanco(logo):
    """El logo en blanco, con la misma transparencia, para fondos oscuros."""
    alfa = logo.getchannel('A')
    blanco = Image.new('RGBA', logo.size, (255, 255, 255, 0))
    blanco.putalpha(alfa)
    return blanco


def _guias(imagen, mq):
    salida = imagen.convert('RGBA')
    capa = Image.new('RGBA', salida.size, (0, 0, 0, 0))
    dibujo = ImageDraw.Draw(capa)
    for zona in mq.seguras:
        dibujo.rectangle(zona.tupla(), fill=(229, 72, 77, 60), outline=(229, 72, 77, 200), width=3)
    margen = mq.margen
    dibujo.rectangle((margen, margen, mq.ancho - margen, mq.alto - margen), outline=(214, 51, 108, 230), width=3)
    if mq.texto:
        dibujo.rectangle(mq.texto.tupla(), outline=(47, 85, 228, 230), width=3)
    return Image.alpha_composite(salida, capa).convert('RGB')


def componer(fondo, textos, diseno, marca, ancho=1080, alto=1350, zona='', guias=False, logo_blanco_forzado=None):
    """El arte final (Image RGB) y un dict `info` con `quitados` (lo que no cupo) y `sobra` (palabras del título que
    pasan al texto del post). `fondo`: Image o None; `marca`: {'colores': {principal, secundario, acento},
    'logo': Image RGBA o None}."""
    diseno = diseno_limpio(diseno)
    if diseno.get('libre'):
        return componer_libre(fondo, textos, diseno, marca, ancho, alto, zona, guias, logo_blanco_forzado)
    esquema = ESQUEMAS[diseno['esquema']]
    paleta = _paleta(marca)
    color_marca = paleta[diseno['color']]
    letra = diseno['letra']
    logo = _logo_de(marca)
    mq = maquetar(ancho, alto, diseno['posicion'], diseno['logo'], zona, hay_logo=logo is not None)
    lienzo = Image.new('RGB', (ancho, alto), BLANCO)
    solido = bool(esquema.get('solido'))
    sin_fondo = diseno['fondo'] == 'sin_velo' and not solido
    if sin_fondo and mq.franja is not None:
        mq.imagen, mq.franja, mq.texto_sobre, mq.logo_sobre = Caja(0, 0, ancho, alto), None, 'imagen', 'imagen'
    if solido:
        ImageDraw.Draw(lienzo).rectangle((0, 0, ancho, alto), fill=color_marca)
        mq.franja, mq.texto_sobre, mq.logo_sobre = Caja(0, 0, ancho, alto), 'franja', 'franja'
    else:
        franja_opacidad = diseno.get('franja_opacidad') or 100
        if mq.franja and franja_opacidad >= 100:
            ImageDraw.Draw(lienzo).rectangle(mq.franja.tupla(), fill=color_marca)
        caja_imagen = mq.imagen if franja_opacidad >= 100 or not mq.franja else Caja(0, 0, ancho, alto)
        if isinstance(fondo, Image.Image):
            ajustada = llenar(fondo, int(caja_imagen.w), int(caja_imagen.h), diseno['zoom'], diseno.get('encuadre'))
            lienzo.paste(ajustada, (int(caja_imagen.x), int(caja_imagen.y)))
        else:
            ImageDraw.Draw(lienzo).rectangle(caja_imagen.tupla(), fill=paleta['secundario'])
        if mq.franja and franja_opacidad < 100:
            capa = Image.new('RGBA', lienzo.size, (0, 0, 0, 0))
            ImageDraw.Draw(capa).rectangle(mq.franja.tupla(), fill=(*color_marca[:3], int(255 * franja_opacidad / 100)))
            lienzo = Image.alpha_composite(lienzo.convert('RGBA'), capa).convert('RGB')
    info = {'quitados': [], 'sobra': '', 'posicion': diseno['posicion'], 'velo': 0.0, 'desborda': [], 'inseguros': []}
    cajas = {}
    caja = mq.texto
    tiene_texto = caja is not None and any((textos.get(c) or '').strip() for c in ('titulo', 'subtitulo', 'boton'))
    sobre = mq.texto_sobre
    if tiene_texto and sobre == 'imagen' and diseno['fondo'] == 'franja':
        margen = mq.margen
        bloque_color = {'top': Caja(0, 0, ancho, caja.y2 + margen * 0.6),
                        'bottom': Caja(0, caja.y - margen * 0.6, ancho, alto - caja.y + margen * 0.6),
                        'left': Caja(0, caja.y - margen * 0.8, caja.x2 + margen * 0.6, caja.h + margen * 1.6),
                        'right': Caja(caja.x - margen * 0.6, caja.y - margen * 0.8, ancho - caja.x + margen * 0.6,
                                      caja.h + margen * 1.6)}.get(mq.velo)
        dibujo = ImageDraw.Draw(lienzo)
        if bloque_color:
            dibujo.rectangle(bloque_color.tupla(), fill=color_marca)
        else:
            dibujo.rounded_rectangle(Caja(caja.x - margen * 0.5, caja.y - margen * 0.5, caja.w + margen,
                                          caja.h + margen).tupla(), radius=margen * 0.4, fill=color_marca)
        sobre = 'franja'
    if tiene_texto:
        base = min(ancho, alto) * (0.115 if ancho / alto <= 1.1 else 0.13)
        bloque = _medir(textos, letra, caja, base)
        info['quitados'], info['sobra'] = bloque['quitados'], bloque['sobra']
        if mq.vertical == 'top':
            y = caja.y
        elif mq.vertical == 'center':
            y = caja.y + (caja.h - bloque['total']) / 2
        else:
            y = caja.y2 - bloque['total']
        ocupada = Caja(caja.x, y, caja.w, bloque['total'])
        if sobre == 'franja':
            color_texto = mejor_texto(luminancia(color_marca))
        else:
            lums = _lum_zona(lienzo, ocupada)
            color_texto = mejor_texto(float(np.median(lums)))
            peor = float(np.percentile(lums, 92 if color_texto == BLANCO else 8))
            if diseno['fondo'] != 'sin_velo' and contraste(luminancia(color_texto), peor) < CONTRASTE_MINIMO:
                color_velo = (0, 0, 0) if color_texto == BLANCO else (255, 255, 255)
                for alfa in (0.35, 0.5, 0.62, 0.74, 0.82):
                    prueba = _velo(lienzo, mq, color_velo, alfa)
                    peor = float(np.percentile(_lum_zona(prueba, ocupada), 92 if color_texto == BLANCO else 8))
                    if contraste(luminancia(color_texto), peor) >= CONTRASTE_MINIMO or alfa == 0.82:
                        lienzo, info['velo'] = prueba, alfa
                        break
        fondo_lum = (luminancia(color_marca) if sobre == 'franja'
                     else float(np.median(_lum_zona(lienzo, ocupada))))
        cajas.update(_dibujar(lienzo, bloque, caja, y, mq.alinear, color_texto, letra, paleta, fondo_lum,
                              sombra=sin_fondo and sobre == 'imagen'))
    precio = (textos.get('precio') or '').strip()
    if precio and not solido:
        cajas['precio'] = _precio(lienzo, mq, precio, paleta, letra)
    if mq.logo and logo is not None:
        caja_logo = mq.logo
        fondo_logo = (luminancia(color_marca) if mq.logo_sobre == 'franja'
                      else float(np.median(_lum_zona(lienzo, caja_logo))))
        usar_blanco = (bool(logo_blanco_forzado) if logo_blanco_forzado is not None
                       else contraste(1.0, fondo_logo) > contraste(luminancia_logo(logo), fondo_logo))
        version = logo_blanco(logo) if usar_blanco else logo
        info['logo_blanco'] = usar_blanco
        ajustado = ImageOps.contain(version, (int(caja_logo.w), int(caja_logo.h)), Image.LANCZOS)
        x_logo = {'izq': caja_logo.x, 'centro': caja_logo.x + (caja_logo.w - ajustado.width) / 2,
                  'der': caja_logo.x2 - ajustado.width}[mq.logo_anclaje]
        y_logo = caja_logo.y + (caja_logo.h - ajustado.height) / 2
        lienzo.paste(ajustado, (int(x_logo), int(y_logo)), ajustado)
        cajas['logo'] = Caja(x_logo, y_logo, ajustado.width, ajustado.height)
    alinear = {'titulo': mq.alinear, 'subtitulo': mq.alinear, 'boton': mq.alinear, 'precio': 'center',
               'logo': ALINEAR_DE_ANCLAJE.get(mq.logo_anclaje, 'right')}
    info['cajas'] = {elemento: _fraccion(c, ancho, alto, alinear[elemento]) for elemento, c in cajas.items()}
    if guias:
        lienzo = _guias(lienzo, mq)
    return lienzo, info


def _paleta(marca):
    colores = (marca or {}).get('colores') or {}
    paleta = {clave: hex_a_rgb(colores.get(clave), defecto) for clave, defecto in COLORES_DEFECTO.items()}
    paleta['oscuro'] = OSCURO
    return paleta


def color_de_elemento(clave, marca):
    """RGB de un color elegido para un elemento del modo libre (`COLORES_ELEMENTO`: la paleta de la marca, sus colores
    de apoyo, blanco o negro), o None si la marca no tiene ese color de apoyo."""
    if clave == 'blanco':
        return BLANCO
    if clave == 'negro':
        return OSCURO
    colores = (marca or {}).get('colores') or {}
    if clave in COLORES_DEFECTO:
        return hex_a_rgb(colores.get(clave), COLORES_DEFECTO[clave])
    if clave and clave.startswith('apoyo_'):
        apoyo = colores.get('apoyo') or []
        indice = int(clave.split('_')[1]) - 1
        return hex_a_rgb(apoyo[indice]) if 0 <= indice < len(apoyo) and apoyo[indice] else None
    return None


def _logo_de(marca):
    logo = (marca or {}).get('logo')
    return logo.convert('RGBA') if isinstance(logo, Image.Image) else None


def _fraccion(caja, ancho, alto, alinear, oculto=False):
    """La caja en fracciones del lienzo (como la guarda el modo libre), con un respiro de 2 px y dentro del lienzo."""
    x0, y0 = max(0.0, caja.x - 2), max(0.0, caja.y - 2)
    x1, y1 = min(float(ancho), caja.x2 + 2), min(float(alto), caja.y2 + 2)
    return {'x': round(x0 / ancho, 4), 'y': round(y0 / alto, 4), 'w': round(max(x1 - x0, 1) / ancho, 4),
            'h': round(max(y1 - y0, 1) / alto, 4), 'alinear': alinear, 'oculto': oculto}


def _a_pixeles(datos, ancho, alto):
    return Caja(datos['x'] * ancho, datos['y'] * alto, datos['w'] * ancho, datos['h'] * alto)


def _ajustar(texto, letra, rol, caja, interlinea, max_lineas):
    """(líneas, tamaño, alto, cabe) del mayor tamaño de letra con que el texto entra en la caja; si no entra ni con el
    mínimo, se dibuja con el mínimo y `cabe` es False."""
    minimo = max(10, int(caja.w * 0.035))
    mejor = None
    bajo, alto_max = minimo, max(minimo, int(caja.h))
    while bajo <= alto_max:
        medio = (bajo + alto_max) // 2
        f = fuente(letra, rol, medio)
        lineas = _envolver(texto, f, caja.w, max_lineas)
        if lineas:
            asc, desc = f.getmetrics()
            alto = (len(lineas) - 1) * medio * interlinea + asc + desc
            if alto <= caja.h:
                mejor = (lineas, medio, alto, True)
                bajo = medio + 1
                continue
        alto_max = medio - 1
    if mejor:
        return mejor
    f = fuente(letra, rol, minimo)
    lineas = _envolver(texto, f, caja.w, 40) or [texto]
    asc, desc = f.getmetrics()
    return lineas, minimo, (len(lineas) - 1) * minimo * interlinea + asc + desc, False


def _placa(lienzo, caja, color, alfa, radio):
    capa = Image.new('RGBA', lienzo.size, (0, 0, 0, 0))
    ImageDraw.Draw(capa).rounded_rectangle(caja.tupla(), radius=radio, fill=(*color[:3], int(255 * alfa)))
    return Image.alpha_composite(lienzo.convert('RGBA'), capa).convert('RGB')


def _texto_legible(lienzo, ocupada, fondo_diseno, color_marca, margen):
    """(lienzo, color del texto, luminancia del fondo) para un texto suelto del modo libre: sobre la «Franja de color»
    va en una placa con el color de la marca; en «Automático», si el contraste no llega a 4,5:1, una placa translúcida
    oscura o clara que sube hasta alcanzarlo; «Sin fondo» no pone placa (el texto lleva sombra)."""
    placa = Caja(ocupada.x - margen * 0.4, ocupada.y - margen * 0.3, ocupada.w + margen * 0.8, ocupada.h + margen * 0.6)
    if fondo_diseno == 'franja':
        lienzo = _placa(lienzo, placa, color_marca, 1.0, margen * 0.35)
        return lienzo, mejor_texto(luminancia(color_marca)), luminancia(color_marca)
    lums = _lum_zona(lienzo, ocupada)
    color_texto = mejor_texto(float(np.median(lums)))
    peor = float(np.percentile(lums, 92 if color_texto == BLANCO else 8))
    if fondo_diseno != 'sin_velo' and contraste(luminancia(color_texto), peor) < CONTRASTE_MINIMO:
        color_velo = (0, 0, 0) if color_texto == BLANCO else (255, 255, 255)
        for alfa in (0.35, 0.5, 0.62, 0.74, 0.82):
            prueba = _placa(lienzo, placa, color_velo, alfa, margen * 0.35)
            peor = float(np.percentile(_lum_zona(prueba, ocupada), 92 if color_texto == BLANCO else 8))
            if contraste(luminancia(color_texto), peor) >= CONTRASTE_MINIMO or alfa == 0.82:
                lienzo = prueba
                break
    return lienzo, color_texto, float(np.median(_lum_zona(lienzo, ocupada)))


def color_de_placa(placa, color_marca, opacidad=None):
    """(RGB, alfa) del fondo propio de un texto del modo libre; None para «Sin fondo» o sin elección («Auto»). Con
    `opacidad` (porcentaje que eligió la persona) el alfa se multiplica por ella."""
    propia = {'marca': (color_marca, 1.0), 'blanco': (BLANCO, 1.0), 'negro': (OSCURO, 1.0),
              'translucido': ((0, 0, 0), ALFA_TRANSLUCIDO)}.get(placa)
    if propia is None or not opacidad:
        return propia
    return propia[0], propia[1] * opacidad / 100


def _sombra_elegida(datos, por_defecto):
    """(dibujar, fuerza) de la sombra de un texto: la que eligió la persona o, en «Automática», la de siempre."""
    sombra = datos.get('sombra') or 'auto'
    if sombra == 'sin':
        return False, 1.0
    if sombra in FUERZA_SOMBRA:
        return True, FUERZA_SOMBRA[sombra]
    return por_defecto, 1.0


def _x_alineado(caja, ancho, alinear):
    if alinear == 'left':
        return caja.x
    return caja.x + (caja.w - ancho) / 2 if alinear == 'center' else caja.x2 - ancho


def _ajustar_una_linea(texto, letra, rol, ancho_max, alto_max):
    tamano = max(8.0, alto_max)
    while tamano > 8 and fuente(letra, rol, tamano).getlength(texto) > ancho_max:
        tamano *= 0.92
    return tamano


def _fondo_pastilla(paleta, lum_zona):
    fondo = paleta['acento']
    if contraste(luminancia(fondo), lum_zona) < 1.6:
        fondo = BLANCO if lum_zona < 0.4 else paleta['principal']
    return fondo


def componer_libre(fondo, textos, diseno, marca, ancho, alto, zona='', guias=False, logo_blanco_forzado=None):
    """El arte del modo libre: la imagen a sangre completa (o el color de la marca en los esquemas tipográficos) y cada
    elemento en su caja de `diseno['libre']`; un elemento con contenido y sin caja toma la de `LIBRE_DEFECTO`. Devuelve
    (Image RGB, info) con `cajas`, `desborda` (texto que no entra en su caja ni con la letra mínima) e `inseguros`
    (elementos en una zona que tapa la red)."""
    esquema = ESQUEMAS[diseno['esquema']]
    paleta = _paleta(marca)
    color_marca = paleta[diseno['color']]
    letra = diseno['letra']
    config = LETRAS.get(letra, LETRAS['moderna'])
    logo = _logo_de(marca)
    mq = maquetar(ancho, alto, diseno['posicion'], 'ninguno', zona, hay_logo=False)
    lienzo = Image.new('RGB', (ancho, alto), BLANCO)
    solido = bool(esquema.get('solido'))
    if solido:
        ImageDraw.Draw(lienzo).rectangle((0, 0, ancho, alto), fill=color_marca)
    elif isinstance(fondo, Image.Image):
        lienzo.paste(llenar(fondo, ancho, alto, diseno['zoom'], diseno.get('encuadre')), (0, 0))
    else:
        ImageDraw.Draw(lienzo).rectangle((0, 0, ancho, alto), fill=paleta['secundario'])
    titulo = (textos.get('titulo') or '').strip()
    if config.get('mayusculas'):
        titulo = titulo.upper()
    contenido = {'titulo': titulo, 'subtitulo': (textos.get('subtitulo') or '').strip(),
                 'boton': (textos.get('boton') or '').strip(), 'precio': (textos.get('precio') or '').strip(),
                 'logo': logo is not None and diseno['logo'] != 'ninguno'}
    info = {'quitados': [], 'sobra': '', 'posicion': diseno['posicion'], 'velo': 0.0, 'libre': True, 'cajas': {},
            'desborda': [], 'inseguros': [], 'poco_contraste': []}
    libre = diseno['libre']
    for elemento in orden_de_dibujo(libre):
        if not contenido[elemento]:
            continue
        datos = libre.get(elemento) or dict(LIBRE_DEFECTO[elemento])
        info['cajas'][elemento] = datos
        if datos['oculto']:
            continue
        caja = _a_pixeles(datos, ancho, alto)
        if any(caja.corta(segura) for segura in mq.seguras if segura.h > 0 and segura.w > 0):
            info['inseguros'].append(elemento)
        if elemento in ('titulo', 'subtitulo'):
            rol = rol_de_texto(elemento, datos)
            interlinea = config.get('interlinea', 1.08) if elemento == 'titulo' else 1.32
            lineas, tamano, alto_txt, cabe = _ajustar(contenido[elemento], letra, rol, caja, interlinea,
                                                      4 if elemento == 'titulo' else 5)
            if not cabe:
                info['desborda'].append(elemento)
            f = fuente(letra, rol, tamano)
            ancho_txt = max(f.getlength(linea) for linea in lineas)
            y = caja.y + max(0.0, (caja.h - alto_txt) / 2)
            ocupada = Caja(_x_alineado(caja, ancho_txt, datos['alinear']), y, ancho_txt, alto_txt)
            elegido = color_de_elemento(datos.get('color'), marca)
            placa = datos.get('placa')
            propia = color_de_placa(placa, color_marca, datos.get('opacidad'))
            if propia is not None:
                margen = mq.margen
                lienzo = _placa(lienzo, Caja(ocupada.x - margen * 0.4, ocupada.y - margen * 0.3, ocupada.w + margen * 0.8,
                                             ocupada.h + margen * 0.6), propia[0], propia[1], margen * 0.35)
                color_texto = elegido or mejor_texto(float(np.median(_lum_zona(lienzo, ocupada))))
            elif placa == 'sin':
                color_texto = elegido or mejor_texto(float(np.median(_lum_zona(lienzo, ocupada))))
            elif elegido is None:
                lienzo, color_texto, _lum = _texto_legible(lienzo, ocupada, diseno['fondo'], color_marca, mq.margen)
            else:
                if diseno['fondo'] == 'franja':
                    lienzo, _c, _l = _texto_legible(lienzo, ocupada, 'franja', color_marca, mq.margen)
                color_texto = elegido
            if elegido is not None and contraste(luminancia(elegido),
                                                 float(np.median(_lum_zona(lienzo, ocupada)))) < CONTRASTE_AVISO:
                info['poco_contraste'].append(elemento)
            trazos = [((_x_alineado(caja, f.getlength(linea), datos['alinear']), y + i * tamano * interlinea), linea, f)
                      for i, linea in enumerate(lineas)]
            dibujar, fuerza = _sombra_elegida(datos, placa == 'sin' or (propia is None and placa is None
                                                                        and diseno['fondo'] == 'sin_velo' and not solido))
            if dibujar:
                sombra_texto(lienzo, trazos, color_texto, tamano, fuerza)
            dibujo = ImageDraw.Draw(lienzo)
            for posicion_linea, linea, letra_fuente in trazos:
                dibujo.text(posicion_linea, linea, font=letra_fuente, fill=color_texto)
        elif elemento == 'boton':
            fondo_b = (color_de_elemento(datos.get('fondo'), marca)
                       or _fondo_pastilla(paleta, float(np.median(_lum_zona(lienzo, caja)))))
            texto_b = color_de_elemento(datos.get('color'), marca) or mejor_texto(luminancia(fondo_b))
            if contraste(luminancia(texto_b), luminancia(fondo_b)) < CONTRASTE_AVISO:
                info['poco_contraste'].append(elemento)
            tamano = _ajustar_una_linea(contenido['boton'], letra, 'boton', caja.w * 0.82, caja.h * 0.5)
            dibujo = ImageDraw.Draw(lienzo)
            dibujo.rounded_rectangle(caja.tupla(), radius=min(caja.h, caja.w) / 2, fill=fondo_b)
            dibujo.text((caja.x + caja.w / 2, caja.y + caja.h / 2), contenido['boton'],
                        font=fuente(letra, 'boton', tamano), fill=texto_b, anchor='mm')
        elif elemento == 'precio':
            placa = datos.get('placa')
            propia = (color_de_placa(placa, color_marca, datos.get('opacidad'))
                      or (None if placa == 'sin' else (paleta['acento'], (datos.get('opacidad') or 100) / 100)))
            tamano = _ajustar_una_linea(contenido['precio'], letra, 'boton', caja.w * 0.72, caja.h * 0.42)
            letra_precio = fuente(letra, 'boton', tamano)
            if propia is not None:
                capa = Image.new('RGBA', lienzo.size, (0, 0, 0, 0))
                ImageDraw.Draw(capa).ellipse(caja.tupla(), fill=(*propia[0][:3], int(255 * propia[1])))
                lienzo = Image.alpha_composite(lienzo.convert('RGBA'), capa).convert('RGB')
            lum_fondo = float(np.median(_lum_zona(lienzo, caja)))
            texto_p = color_de_elemento(datos.get('color'), marca) or mejor_texto(lum_fondo)
            if contraste(luminancia(texto_p), lum_fondo) < CONTRASTE_AVISO:
                info['poco_contraste'].append(elemento)
            centro = (caja.x + caja.w / 2, caja.y + caja.h / 2)
            if propia is None:
                ancho_p = letra_precio.getlength(contenido['precio'])
                sombra_texto(lienzo, [((centro[0] - ancho_p / 2, centro[1] - tamano * 0.6), contenido['precio'],
                                       letra_precio)], texto_p, tamano)
            ImageDraw.Draw(lienzo).text(centro, contenido['precio'], font=letra_precio, fill=texto_p, anchor='mm')
        else:
            fondo_logo = float(np.median(_lum_zona(lienzo, caja)))
            usar_blanco = (bool(logo_blanco_forzado) if logo_blanco_forzado is not None
                           else contraste(1.0, fondo_logo) > contraste(luminancia_logo(logo), fondo_logo))
            info['logo_blanco'] = usar_blanco
            version = logo_blanco(logo) if usar_blanco else logo
            ajustado = ImageOps.contain(version, (max(1, int(caja.w)), max(1, int(caja.h))), Image.LANCZOS)
            x_logo = _x_alineado(caja, ajustado.width, datos['alinear'])
            lienzo.paste(ajustado, (int(x_logo), int(caja.y + (caja.h - ajustado.height) / 2)), ajustado)
    if guias:
        mq.texto = None
        lienzo = _guias(lienzo, mq)
    return lienzo, info


def abrir(crudo):
    """Image desde bytes (JPEG o PNG), con la orientación EXIF aplicada; None si no se puede leer."""
    try:
        imagen = Image.open(io.BytesIO(crudo))
        imagen.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    return ImageOps.exif_transpose(imagen)


FORMATOS = {
    'feed': {'nombre': 'Feed 4:5', 'ancho': 1080, 'alto': 1350, 'zona': ''},
    'cuadrado': {'nombre': 'Cuadrado 1:1', 'ancho': 1080, 'alto': 1080, 'zona': ''},
    'enlace': {'nombre': 'Enlace 1,91:1', 'ancho': 1200, 'alto': 630, 'zona': ''},
    'horizontal': {'nombre': 'Horizontal 1,91:1', 'ancho': 1200, 'alto': 627, 'zona': ''},
    'vertical': {'nombre': 'Vertical 4:5', 'ancho': 1080, 'alto': 1350, 'zona': ''},
    'historia': {'nombre': 'Historia 9:16', 'ancho': 1080, 'alto': 1920, 'zona': 'historia'},
    'tiktok': {'nombre': 'Vertical 9:16', 'ancho': 1080, 'alto': 1920, 'zona': 'tiktok'},
    'video_horizontal': {'nombre': 'Horizontal 16:9', 'ancho': 1920, 'alto': 1080, 'zona': ''},
    'youtube_miniatura': {'nombre': 'Miniatura 16:9', 'ancho': 1280, 'alto': 720, 'zona': ''},
    'youtube_shorts': {'nombre': 'Shorts 9:16', 'ancho': 1080, 'alto': 1920, 'zona': 'tiktok'},
    'whatsapp_estado': {'nombre': 'Estado 9:16', 'ancho': 1080, 'alto': 1920, 'zona': 'historia'},
    'pinterest': {'nombre': 'Pin 2:3', 'ancho': 1000, 'alto': 1500, 'zona': ''},
    'x_horizontal': {'nombre': 'Imagen 16:9', 'ancho': 1600, 'alto': 900, 'zona': ''},
}
HORIZONTAL_DESDE = 1.3


def diseno_para_formato(diseno, formato, red=''):
    """El diseño ajustado a un formato y a una red: el logo «Auto» toma la posición más usada en esa red
    (`LOGO_POR_RED`, estudio de diagramación) y un lienzo horizontal pasa al esquema split 50/50 con el texto a la
    izquierda, que es como lo arma LinkedIn, en vez de estirar una maqueta vertical. En modo libre se conservan las
    cajas de la persona (en fracciones, valen para cualquier lienzo) y no se cambia el esquema."""
    diseno = diseno_limpio(diseno)
    datos = FORMATOS.get(formato) or FORMATOS['feed']
    if diseno['logo'] == 'auto' and red in LOGO_POR_RED:
        diseno['logo'] = LOGO_POR_RED[red]
    if (datos['ancho'] / datos['alto'] >= HORIZONTAL_DESDE and diseno['posicion'] != 'sin_texto'
            and not diseno.get('libre')):
        diseno.update(esquema='split', posicion='izquierda', fondo='franja')
    return diseno


def componer_formato(fondo_crudo, textos, diseno, marca, formato, red='', escala=1.0, guias=False):
    """(bytes JPEG, info) del arte en el lienzo de `formato` (`FORMATOS`) para `red`; la imagen se recorta al centro
    del lienzo nuevo, sin costados difuminados."""
    datos = FORMATOS.get(formato) or FORMATOS['feed']
    escala = min(max(float(escala or 1), 0.2), 1.0)
    fondo = abrir(fondo_crudo) if fondo_crudo else None
    arte, info = componer(fondo, textos, diseno_para_formato(diseno, formato, red), marca,
                          int(datos['ancho'] * escala), int(datos['alto'] * escala), datos['zona'], guias)
    salida = io.BytesIO()
    arte.save(salida, 'JPEG', quality=CALIDAD_JPEG, optimize=True)
    return salida.getvalue(), info


def componer_jpeg(fondo_crudo, textos, diseno, marca, tipo='publicacion', escala=1.0, guias=False):
    """(bytes JPEG, info) del arte para un tipo de pieza; `escala` < 1 da una vista previa más liviana con la misma
    maqueta (todo es proporcional al lienzo)."""
    ancho, alto, zona = lienzo_de(tipo)
    escala = min(max(float(escala or 1), 0.25), 1.0)
    fondo = abrir(fondo_crudo) if fondo_crudo else None
    arte, info = componer(fondo, textos, diseno, marca, int(ancho * escala), int(alto * escala), zona, guias)
    salida = io.BytesIO()
    arte.save(salida, 'JPEG', quality=CALIDAD_JPEG, optimize=True)
    return salida.getvalue(), info
