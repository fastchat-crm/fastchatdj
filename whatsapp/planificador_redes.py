"""Cómo sale una pieza en cada red según su tipo («Nueva pieza» del Planificador, paso «Dónde»): el nombre con que la red
la muestra («Post en el feed», «Reel», «Video»...), la medida y los límites clave de texto. No inventa reglas: junta las
que ya existen: las fichas técnicas de Instagram y Facebook (`whatsapp/fichas_tecnicas.py`), los topes del Planificador
(`planificador.LIMITE_TEXTO`, LinkedIn, los videos de TikTok, LinkedIn y YouTube, los reels por red) y los de TikTok
(`tiktok/api_contenido.py`). Lo que no existe en el código (por ejemplo, la medida de una foto en TikTok) no se muestra.
`limites_texto` da el límite más estricto de varias redes para la IA y el contador. Ver
.ai/docs/planificador_contenido.md § Nueva pieza.
"""
from types import SimpleNamespace

from . import fichas_tecnicas, planificador
from .planificador import NOMBRE_RED

ETIQUETAS = {
    ('instagram', 'publicacion'): 'Post en el feed', ('instagram', 'carrusel'): 'Carrusel en el feed',
    ('instagram', 'historia'): 'Historia', ('instagram', 'reel'): 'Reel', ('instagram', 'video'): 'Reel',
    ('facebook', 'publicacion'): 'Publicación', ('facebook', 'carrusel'): 'Carrusel de fotos',
    ('facebook', 'historia'): 'Historia', ('facebook', 'reel'): 'Reel', ('facebook', 'video'): 'Reel',
    ('tiktok', 'publicacion'): 'Publicación de una foto', ('tiktok', 'carrusel'): 'Carrusel de fotos',
    ('tiktok', 'video'): 'Video',
    ('linkedin', 'publicacion'): 'Publicación', ('linkedin', 'video'): 'Video',
    ('youtube', 'video'): 'Video',
}
SHORT_SEGUNDOS = 180
NOTA_YOUTUBE = (f'YouTube lo trata como Short si es vertical o cuadrado y dura hasta {SHORT_SEGUNDOS // 60} min; '
                'si no, sale como video.')
NOTA_SIN_TEXTO = 'El texto no se publica: ponlo dentro de la imagen.'


def _medida(red, tipo):
    if red in planificador.REDES_REEL:
        if tipo in ('reel', 'video'):
            minimo, maximo = planificador.SEGUNDOS_REEL_RED[red]
            return f'Vertical 9:16 · {planificador._rango_segundos(minimo, maximo)}'
        ficha = fichas_tecnicas.ficha(red, tipo)
        return f'{ficha.ancho} × {ficha.alto} px' if ficha else ''
    if red == 'tiktok' and tipo == 'video':
        minimo, maximo = planificador.VIDEO_SEGUNDOS
        return f'{planificador._rango_segundos(minimo, maximo)} · hasta {planificador.MAXIMO_VIDEO_SUBIDO_MB} MB'
    if red == 'linkedin' and tipo == 'video':
        minimo, maximo = planificador.LINKEDIN_VIDEO_SEGUNDOS
        return f'MP4 · {planificador._rango_segundos(minimo, maximo)} · hasta 500 MB'
    if red == 'youtube':
        return f'Hasta {planificador.YOUTUBE_VIDEO_SEGUNDOS_SIN_VERIFICAR // 60} min si el canal no está verificado'
    return ''


def _texto(red, tipo):
    """(límite de caracteres, límite de hashtags, publica texto) de la red para ese tipo; 0 = sin límite propio."""
    tope = planificador.LIMITE_TEXTO
    if red in planificador.REDES_REEL:
        ficha = fichas_tecnicas.ficha(red, 'reel' if tipo == 'video' else tipo)
        if ficha is not None and not ficha.publica_texto:
            return 0, 0, False
        if red == 'instagram':
            return planificador.limites_ig(tipo if tipo != 'video' else 'reel') + (True,)
        return min(ficha.limite_texto, tope) if ficha else tope, 0, True
    if red == 'tiktok':
        from tiktok.api_contenido import LARGO_DESCRIPCION_FOTO, LARGO_TITULO
        return (LARGO_TITULO if tipo == 'video' else LARGO_DESCRIPCION_FOTO), 0, True
    if red == 'linkedin':
        return planificador.LIMITE_TEXTO_LINKEDIN, 0, True
    return tope, 0, True


def como_sale(red, tipo):
    """Cómo sale `tipo` en `red`: SimpleNamespace(etiqueta, medida, limite, limite_miles, hashtags, publica_texto, nota) o None si la red
    no recibe ese tipo."""
    etiqueta = ETIQUETAS.get((red, tipo))
    if etiqueta is None:
        return None
    limite, hashtags, publica = _texto(red, tipo)
    nota = NOTA_YOUTUBE if red == 'youtube' else '' if publica else NOTA_SIN_TEXTO
    return SimpleNamespace(etiqueta=etiqueta, medida=_medida(red, tipo), limite=limite,
                           limite_miles=planificador._miles(limite), hashtags=hashtags, publica_texto=publica, nota=nota)


def limites_texto(redes, tipo):
    """(caracteres, hashtags) más estrictos entre las `redes` que publican texto para ese `tipo`. Sin redes que lo
    publiquen, el tope del Planificador y sin tope de hashtags (0)."""
    limites = [como_sale(red, tipo) for red in redes]
    limites = [c for c in limites if c is not None and c.publica_texto]
    caracteres = min([c.limite for c in limites if c.limite] or [planificador.LIMITE_TEXTO])
    hashtags = min([c.hashtags for c in limites if c.hashtags] or [0])
    return caracteres, hashtags


def nombre(red):
    return NOMBRE_RED.get(red, red)


def formas_de(red):
    """Todas las formas en que sale una pieza en `red`, una por tipo que la red recibe: la lista que pinta el paso
    «Dónde» (la pantalla muestra la del tipo elegido)."""
    formas = []
    for tipo, _ in planificador.TIPOS_FORMULARIO:
        forma = como_sale(red, tipo)
        if forma is not None:
            forma.tipo = tipo
            formas.append(forma)
    return formas


def redes_con_texto(form, redes):
    """Las redes de las cuentas del formulario con su texto propio (el escrito o el ya guardado) para las pestañas de
    «Adaptar el texto a cada red»: SimpleNamespace(red, nombre, icono, valor, errores)."""
    return [SimpleNamespace(red=red, nombre=nombre(red), icono=planificador.ICONO_RED[red],
                            valor=form[f'texto_red_{red}'].value() or '', errores=form[f'texto_red_{red}'].errors)
            for red in dict.fromkeys(redes) if f'texto_red_{red}' in form.fields]
