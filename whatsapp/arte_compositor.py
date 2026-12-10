"""Compositor del arte del Planificador («Ajusta tu arte», lote 2 del nuevo Crear con IA).

La IA de imagen nunca escribe letras: aquí se ponen encima título, subtítulo, botón, precio y logo. Funciones puras
con Pillow (sin `request` ni base de datos): reciben la imagen, los textos, el diseño y la marca, y devuelven el arte.
La lógica de maqueta y contraste sigue a PostIA del CM (`docs/posteos-ia/app/compositor.py` y `formatos.py`), con los
porcentajes y los esquemas de `.ai/docs/diagramacion_redes_ecuador_2026.md`.

Reglas:
- 6 posiciones de texto y 7 del logo; márgenes del 6,5 % del lado menor; zonas que tapan historias y TikTok.
- Contraste mínimo 4,5:1: si no se alcanza, velo automático (o franja con el color de la marca, si se elige).
- El texto nunca se corta: el título baja de tamaño hasta un mínimo; si aún no cabe, el subtítulo y luego el botón
  salen del arte (`info['quitados']`) y, en último caso, las palabras del título que sobran van en `info['sobra']`
  para el texto del post.
- El logo pasa a su versión blanca sobre fondos oscuros; en reels y TikTok no lleva logo fijo.
- La imagen se ajusta al lienzo recortando al centro (sin costados difuminados).
"""
import io
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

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
LOGO_POR_RED = {'facebook': 'inf_der', 'instagram': 'inf_der', 'linkedin': 'sup_izq', 'tiktok': 'ninguno'}
FONDOS = {'auto': 'Automático', 'franja': 'Franja de color', 'sin_velo': 'Sin velo'}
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
    try:
        diseno['zoom'] = round(min(max(float(crudo.get('zoom') or 1), 1.0), 2.5), 2)
    except (TypeError, ValueError):
        diseno['zoom'] = 1.0
    return diseno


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


def llenar(imagen, ancho, alto, zoom=1.0):
    """La imagen al tamaño pedido, recortada al centro (cover) y con el acercamiento elegido."""
    salida = ImageOps.fit(imagen.convert('RGB'), (ancho, alto), Image.LANCZOS, centering=(0.5, 0.5))
    zoom = min(max(float(zoom or 1), 1.0), 2.5)
    if zoom > 1.01:
        cw, ch = int(ancho / zoom), int(alto / zoom)
        izquierda, arriba = (ancho - cw) // 2, (alto - ch) // 2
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


def _dibujar(lienzo, bloque, caja, y0, alinear, color, letra, paleta, fondo):
    dibujo = ImageDraw.Draw(lienzo)

    def x_de(ancho):
        if alinear == 'left':
            return caja.x
        return caja.x + (caja.w - ancho) / 2 if alinear == 'center' else caja.x2 - ancho

    y = y0
    if bloque['titulo']:
        f_titulo = fuente(letra, 'titulo', bloque['tamano'])
        for i, linea in enumerate(bloque['titulo']):
            dibujo.text((x_de(f_titulo.getlength(linea)), y + i * bloque['tamano'] * bloque['interlinea']), linea,
                        font=f_titulo, fill=color)
        y += bloque['alto_t'] + bloque['hueco1']
    if bloque['sub']:
        f_sub = fuente(letra, 'texto', bloque['t_sub'])
        for i, linea in enumerate(bloque['sub']):
            dibujo.text((x_de(f_sub.getlength(linea)), y + i * bloque['t_sub'] * 1.32), linea, font=f_sub, fill=color)
        y += bloque['alto_s']
    if bloque['boton']:
        y += bloque['hueco2']
        fondo_b = paleta['acento']
        if contraste(luminancia(fondo_b), fondo) < 1.6:
            fondo_b = BLANCO if fondo < 0.4 else paleta['principal']
        x_b = x_de(bloque['ancho_b'])
        dibujo.rounded_rectangle((x_b, y, x_b + bloque['ancho_b'], y + bloque['alto_b']), radius=bloque['alto_b'] / 2,
                                 fill=fondo_b)
        dibujo.text((x_b + bloque['ancho_b'] / 2, y + bloque['alto_b'] / 2), bloque['boton'],
                    font=fuente(letra, 'boton', bloque['t_sub'] * 0.92), fill=mejor_texto(luminancia(fondo_b)),
                    anchor='mm')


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
    esquema = ESQUEMAS[diseno['esquema']]
    colores = (marca or {}).get('colores') or {}
    paleta = {clave: hex_a_rgb(colores.get(clave), defecto) for clave, defecto in COLORES_DEFECTO.items()}
    paleta['oscuro'] = OSCURO
    color_marca = paleta[diseno['color']]
    letra = diseno['letra']
    logo = (marca or {}).get('logo')
    logo = logo.convert('RGBA') if isinstance(logo, Image.Image) else None
    mq = maquetar(ancho, alto, diseno['posicion'], diseno['logo'], zona, hay_logo=logo is not None)
    lienzo = Image.new('RGB', (ancho, alto), BLANCO)
    solido = bool(esquema.get('solido'))
    if solido:
        ImageDraw.Draw(lienzo).rectangle((0, 0, ancho, alto), fill=color_marca)
        mq.franja, mq.texto_sobre, mq.logo_sobre = Caja(0, 0, ancho, alto), 'franja', 'franja'
    else:
        if mq.franja:
            ImageDraw.Draw(lienzo).rectangle(mq.franja.tupla(), fill=color_marca)
        caja_imagen = mq.imagen
        if isinstance(fondo, Image.Image):
            lienzo.paste(llenar(fondo, int(caja_imagen.w), int(caja_imagen.h), diseno['zoom']),
                         (int(caja_imagen.x), int(caja_imagen.y)))
        else:
            ImageDraw.Draw(lienzo).rectangle(caja_imagen.tupla(), fill=paleta['secundario'])
    info = {'quitados': [], 'sobra': '', 'posicion': diseno['posicion'], 'velo': 0.0}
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
        _dibujar(lienzo, bloque, caja, y, mq.alinear, color_texto, letra, paleta, fondo_lum)
    precio = (textos.get('precio') or '').strip()
    if precio and not solido:
        _precio(lienzo, mq, precio, paleta, letra)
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
    if guias:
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
}
HORIZONTAL_DESDE = 1.3


def diseno_para_formato(diseno, formato, red=''):
    """El diseño ajustado a un formato y a una red: el logo «Auto» toma la posición más usada en esa red
    (`LOGO_POR_RED`, estudio de diagramación) y un lienzo horizontal pasa al esquema split 50/50 con el texto a la
    izquierda, que es como lo arma LinkedIn, en vez de estirar una maqueta vertical."""
    diseno = diseno_limpio(diseno)
    datos = FORMATOS.get(formato) or FORMATOS['feed']
    if diseno['logo'] == 'auto' and red in LOGO_POR_RED:
        diseno['logo'] = LOGO_POR_RED[red]
    if datos['ancho'] / datos['alto'] >= HORIZONTAL_DESDE and diseno['posicion'] != 'sin_texto':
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
