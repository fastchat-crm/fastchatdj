"""Catálogo de formatos por red social: largo máximo del texto y proporciones de imagen y video que acepta cada red.

Son datos de referencia (noviembre de 2026; se actualizan aquí si una red cambia sus límites) que el motor de Equipos de
marca pone en las indicaciones de cada especialista (`equipos_marca_motor.armar_mensaje`), para que propongan textos e
imágenes que la red acepte. No validan nada al publicar: eso lo hace cada integración con sus propios límites, y los de
Instagram, LinkedIn, TikTok y YouTube coinciden con `whatsapp/planificador.py`, `linkedin/servicio.py`,
`tiktok/api_contenido.py` y `youtube/servicio.py` (lo comprueba `crm/test_equipos_marca_seguimiento.py`).
Ver .ai/docs/equipos_marca.md § Motor.
"""

FORMATOS = (
    {'red': 'facebook', 'nombre': 'Facebook', 'texto': 63206, 'titulo': 0, 'hashtags': 0,
     'imagen': (('1:1', '1080x1080'), ('4:5', '1080x1350'), ('1.91:1', '1200x630')),
     'video': (('9:16', '1080x1920', 'reels e historias'), ('1:1', '1080x1080', 'publicación'))},
    {'red': 'instagram', 'nombre': 'Instagram', 'texto': 2200, 'titulo': 0, 'hashtags': 30,
     'imagen': (('4:5', '1080x1350'), ('1:1', '1080x1080'), ('3:4', '1080x1440'), ('1.91:1', '1080x566')),
     'video': (('9:16', '1080x1920', 'reels e historias'),)},
    {'red': 'linkedin', 'nombre': 'LinkedIn', 'texto': 3000, 'titulo': 0, 'hashtags': 0,
     'imagen': (('1.91:1', '1200x627'), ('1:1', '1200x1200'), ('4:5', '1080x1350')),
     'video': (('16:9', '1920x1080', 'horizontal'), ('1:1', '1080x1080', 'cuadrado'), ('9:16', '1080x1920', 'vertical'))},
    {'red': 'x', 'nombre': 'X', 'texto': 280, 'titulo': 0, 'hashtags': 0,
     'imagen': (('16:9', '1600x900'), ('1:1', '1080x1080')),
     'video': (('16:9', '1920x1080', 'horizontal'), ('1:1', '1080x1080', 'cuadrado'))},
    {'red': 'tiktok', 'nombre': 'TikTok', 'texto': 2200, 'titulo': 0, 'hashtags': 0,
     'imagen': (('9:16', '1080x1920'),),
     'video': (('9:16', '1080x1920', 'vertical'),)},
    {'red': 'youtube', 'nombre': 'YouTube', 'texto': 5000, 'titulo': 100, 'hashtags': 0,
     'imagen': (('16:9', '1280x720'),),
     'video': (('16:9', '1920x1080', 'video'), ('9:16', '1080x1920', 'shorts'))},
)


def _numero(valor):
    return f'{valor:,}'.replace(',', '.')


def linea(formato):
    """Una red en una línea: «Instagram: texto hasta 2.200 caracteres, hasta 30 hashtags; imagen 4:5 (1080x1350)…»."""
    partes = [f'texto hasta {_numero(formato["texto"])} caracteres']
    if formato['titulo']:
        partes.insert(0, f'título hasta {_numero(formato["titulo"])} caracteres')
        partes[1] = f'descripción hasta {_numero(formato["texto"])} caracteres'
    if formato['hashtags']:
        partes.append(f'hasta {formato["hashtags"]} hashtags')
    imagenes = ', '.join(f'{p} ({m})' for p, m in formato['imagen'])
    videos = ', '.join(f'{p} ({m}, {uso})' for p, m, uso in formato['video'])
    return f'{formato["nombre"]}: {", ".join(partes)}; imagen {imagenes}; video {videos}.'


def referencia():
    """Todas las redes, una por línea, para las indicaciones del especialista."""
    return '\n'.join(f'- {linea(f)}' for f in FORMATOS)
