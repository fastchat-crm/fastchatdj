"""«Mi marca» simple, como PostIA del CM (estudio en .ai/docs/estudio_posteos_ia_cm.md). Una pantalla única que edita las
MISMAS fuentes que lee la IA de contenido (`crm/equipos_marca_motor.py` datos_de_marca), sin tablas nuevas:

- `PerfilNegocioIA` del dueño: nombre, a qué se dedica, industria, actividad, ciudad, público, sitio web, productos y
  servicios.
- Colores principal y secundario: el tema de la organización (`crm/tema_resolucion.py`); el «acento» es el primer color
  de apoyo de `MarcaEquipo.preferencias['colores']`. Logo: `seguridad.Empresa.logo` del dueño. Los guarda
  `crm/equipos_marca_identidad.guardar_colores` (solo el dueño o un superusuario).
- Voz (tono, idioma, palabras que usa y evita, emojis, hashtags, cierre): `MarcaEquipo`, con `crm/equipos_marca.py`
  (dueño, supervisor o superusuario).

Aquí solo hay imagen (quitar el fondo del logo y detectar sus colores), armado de datos para la pantalla y el guardado
de la voz combinando lo que ya estaba. Sin `request` salvo donde la función existente lo exige. Los campos que todavía
no existen (foto de productos y servicios, tipografía) llegan con una migración de `crm`: `disponibles()` dice
cuáles hay y la pantalla muestra solo esos.
"""
import colorsys
import io
import os

import numpy as np
from django.core.exceptions import FieldDoesNotExist
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw, ImageFilter, ImageOps, UnidentifiedImageError

COLORES_DEFECTO = {'principal': '#1E4A8F', 'secundario': '#41BFBC', 'acento': '#E8BD31'}
EXTENSIONES_IMAGEN = ('png', 'jpg', 'jpeg', 'webp')
TAMANO_MAXIMO_IMAGEN = 25 * 1024 * 1024
LADO_MAXIMO_LOGO = 1600
TOLERANCIA_FONDO = 38
LETRAS = (
    ('moderna', 'Moderna'),
    ('impacto', 'Impacto'),
    ('elegante', 'Elegante'),
    ('juvenil', 'Juvenil'),
    ('corporativa', 'Corporativa'),
    ('editorial', 'Editorial'),
    ('fuerte', 'Fuerte'),
    ('manuscrita', 'Manuscrita'),
)
CAMPOS_NUEVOS = {
    'tipografia': ('PerfilNegocioIA', 'tipografia'),
    'foto_producto': ('ProductoIA', 'foto'),
    'foto_servicio': ('ServicioIA', 'foto'),
}
MAX_APOYO = 3


def campo_disponible(nombre_modelo, campo):
    from crm import models
    try:
        getattr(models, nombre_modelo)._meta.get_field(campo)
        return True
    except (FieldDoesNotExist, AttributeError):
        return False


def disponibles():
    """{clave: bool} de los campos nuevos de «Mi marca» que ya están en el modelo."""
    return {clave: campo_disponible(modelo, campo) for clave, (modelo, campo) in CAMPOS_NUEVOS.items()}


def validar_imagen(archivo):
    """ValueError con un texto claro si el archivo no es una imagen aceptada. El tope de TAMANO_MAXIMO_IMAGEN es solo de
    seguridad (pedido del dueño 2026-12-10: no frenar logos pesados): la imagen se achica a LADO_MAXIMO_LOGO y se guarda
    optimizada, así que lo guardado queda liviano aunque lo subido no lo sea."""
    if archivo is None:
        raise ValueError('Elige una imagen.')
    extension = os.path.splitext(getattr(archivo, 'name', '') or '')[1].lower().lstrip('.')
    if extension not in EXTENSIONES_IMAGEN:
        raise ValueError('Sube la imagen en PNG, JPG o WEBP.')
    if (getattr(archivo, 'size', 0) or 0) > TAMANO_MAXIMO_IMAGEN:
        raise ValueError('La imagen pesa más de 25 MB. Sube una más liviana.')


def abrir_imagen(archivo):
    validar_imagen(archivo)
    try:
        imagen = Image.open(io.BytesIO(archivo.read()))
        imagen.load()
    except (UnidentifiedImageError, OSError, ValueError):
        raise ValueError('No pude leer la imagen. Sube un PNG, JPG o WEBP.')
    return ImageOps.exif_transpose(imagen)


def quitar_fondo(imagen, tolerancia=TOLERANCIA_FONDO):
    """Quita un fondo liso (blanco o de un color) inundando desde los bordes; respeta la transparencia que ya traiga."""
    imagen = imagen.convert('RGBA')
    pixeles = np.asarray(imagen).copy()
    if (pixeles[..., 3] < 250).mean() > 0.02:
        return imagen
    borde = np.concatenate([pixeles[0, :, :3], pixeles[-1, :, :3], pixeles[:, 0, :3], pixeles[:, -1, :3]]).astype(int)
    referencia = np.median(borde, axis=0)
    diferencia = np.abs(pixeles[..., :3].astype(int) - referencia).sum(axis=2)
    parecido = np.where(diferencia <= tolerancia, 255, 0).astype(np.uint8)
    mascara = Image.fromarray(np.pad(parecido, 1, constant_values=255)).copy()
    ImageDraw.floodfill(mascara, (0, 0), 128)
    fondo = np.asarray(mascara)[1:-1, 1:-1] == 128
    alfa = Image.fromarray(np.where(fondo, 0, 255).astype(np.uint8), 'L').filter(ImageFilter.GaussianBlur(1.2))
    imagen.putalpha(alfa)
    return imagen


def _hex(color):
    return '#%02X%02X%02X' % tuple(int(v) for v in color)


def colores_de(imagen):
    """{'principal', 'secundario', 'acento'} del logo: principal = el color con más presencia, acento = el más vivo
    distinto; ignora blancos y grises muy claros."""
    muestra = imagen.convert('RGBA').copy()
    muestra.thumbnail((200, 200))
    pixeles = np.asarray(muestra).reshape(-1, 4)
    pixeles = pixeles[pixeles[:, 3] > 160][:, :3]
    if len(pixeles) < 20:
        return dict(COLORES_DEFECTO)
    claves = (pixeles // 28).astype(np.int32)
    ids = claves[:, 0] * 10000 + claves[:, 1] * 100 + claves[:, 2]
    _unicos, inverso, cuentas = np.unique(ids, return_inverse=True, return_counts=True)
    total = len(pixeles)
    elegidos = []
    for indice in np.argsort(-cuentas)[:40]:
        if cuentas[indice] < total * 0.02:
            break
        color = tuple(int(v) for v in pixeles[inverso == indice].mean(axis=0))
        _tono, luz, saturacion = colorsys.rgb_to_hls(*(v / 255 for v in color))
        if luz > 0.93 or (luz > 0.85 and saturacion < 0.15):
            continue
        if all(sum(abs(x - y) for x, y in zip(color, otro['color'])) > 90 for otro in elegidos):
            elegidos.append({'color': color, 'saturacion': saturacion})
    if not elegidos:
        return dict(COLORES_DEFECTO)
    principal = elegidos[0]['color']
    resto = elegidos[1:]
    vivos = sorted(resto, key=lambda otro: otro['saturacion'], reverse=True)
    acento = vivos[0]['color'] if vivos and vivos[0]['saturacion'] > 0.35 else None
    secundario = next((otro['color'] for otro in resto if otro['color'] != acento), None)
    tono, luz, saturacion = colorsys.rgb_to_hls(*(v / 255 for v in principal))
    if secundario is None:
        secundario = tuple(v * 255 for v in colorsys.hls_to_rgb(tono, min(0.88, luz + 0.35), saturacion * 0.7))
    if acento is None:
        acento = tuple(v * 255 for v in colorsys.hls_to_rgb((tono + 0.5) % 1, 0.55, max(0.65, saturacion)))
    return {'principal': _hex(principal), 'secundario': _hex(secundario), 'acento': _hex(acento)}


def preparar_logo(archivo):
    """(archivo PNG sin fondo y recortado listo para `Empresa.logo`, colores detectados). ValueError si no sirve."""
    imagen = quitar_fondo(abrir_imagen(archivo))
    recorte = imagen.getchannel('A').getbbox()
    if recorte:
        imagen = imagen.crop(recorte)
    imagen.thumbnail((LADO_MAXIMO_LOGO, LADO_MAXIMO_LOGO))
    salida = io.BytesIO()
    imagen.save(salida, format='PNG', optimize=True)
    return SimpleUploadedFile('logo.png', salida.getvalue(), content_type='image/png'), colores_de(imagen)


def tarjetas(filas, campo_precio):
    """Productos o servicios listos para pintar como tarjetas: fila, precio y foto si el campo ya existe."""
    salida = []
    for fila in filas:
        foto = getattr(fila, 'foto', None)
        salida.append({'fila': fila, 'precio': getattr(fila, campo_precio, None), 'foto_url': foto.url if foto else ''})
    return salida


def datos_pantalla(perfil, usuario):
    """Todo lo que pinta «Mi marca»: colores (con el acento = primer color de apoyo), logo, voz y permisos."""
    from crm import equipos_marca as eq
    from crm import equipos_marca_identidad as identidad
    marca_equipo, base = eq.equipo_de(perfil)
    colores = identidad.colores_de(perfil, marca_equipo)
    apoyo = colores['apoyo']
    logo = identidad.logo_de(perfil)
    return {
        'perfil': perfil,
        'hay_base': base is not None,
        'puede_editar': eq.puede_ajustar(usuario, perfil),
        'puede_colores': identidad.puede_colores(usuario, perfil),
        'colores': {'principal': colores['primario'], 'secundario': colores['secundario'],
                    'acento': apoyo[0] if apoyo else '', 'apoyo_extra': apoyo[1:MAX_APOYO]},
        'logo_url': logo.url if logo else '',
        'voz': {
            'tono': getattr(marca_equipo, 'tono', ''),
            'idioma': getattr(marca_equipo, 'idioma', '') or 'Español',
            'palabras_si': getattr(marca_equipo, 'palabras_si', ''),
            'palabras_no': getattr(marca_equipo, 'palabras_no', ''),
            'usar_emojis': getattr(marca_equipo, 'usar_emojis', True),
            'hashtags': getattr(marca_equipo, 'hashtags', ''),
            'cierre': getattr(marca_equipo, 'cierre', ''),
        },
        'disponibles': disponibles(),
        'letras': LETRAS,
    }


def guardar_voz(perfil, post, usuario):
    """Guarda la voz con las funciones del Equipo de marca. Lo que esta pantalla no muestra (estructura, llamada a la
    acción, largos y hashtags por red) se reenvía tal como estaba para no borrarlo."""
    from django.http import QueryDict
    from crm import equipos_marca as eq
    marca_equipo, base = eq.equipo_de(perfil)
    datos = QueryDict(mutable=True)
    datos.update({
        'descripcion_empresa': perfil.descripcion_empresa or '',
        'publico_objetivo': post.get('publico_objetivo', perfil.publico_objetivo or ''),
        'tono': post.get('tono', ''), 'idioma': post.get('idioma', '') or 'Español',
        'palabras_si': post.get('palabras_si', ''), 'palabras_no': post.get('palabras_no', ''),
        'usar_emojis': '1' if post.get('usar_emojis') in ('1', 'on', 'true') else '0',
    })
    eq.guardar_marca(perfil, base, datos, usuario)
    antes = eq.preferencias_de(marca_equipo, 'publicaciones')
    redes = antes.get('redes') if isinstance(antes.get('redes'), dict) else {}
    publicaciones = QueryDict(mutable=True)
    publicaciones.update({
        'estructura': antes.get('estructura', ''), 'llamada_a_la_accion': antes.get('llamada_a_la_accion', ''),
        'hashtags': post.get('hashtags', ''), 'cierre': post.get('cierre', ''),
    })
    for clave, _nombre in eq.REDES_TEXTO:
        red = redes.get(clave) if isinstance(redes.get(clave), dict) else {}
        publicaciones[f'largo_{clave}'] = red.get('largo', '')
        publicaciones[f'hashtags_{clave}'] = red.get('hashtags', '')
    eq.guardar_preferencias(perfil, base, 'publicaciones', publicaciones, usuario)


def marca_del_catalogo(form, marca):
    """La marca de un producto o servicio que se guarda en Mi marca: ninguna si es para todas las marcas (o si el
    cliente tiene una sola marca), la elegida si no."""
    if 'para_todas' not in form.fields or form.cleaned_data.get('para_todas'):
        return None
    return marca


def cuentas_de_la_marca(perfil, marca):
    """Las cuentas del dueño para «Cuentas de esta marca»: marcada si es de esta marca (en la por defecto, también las
    que no tienen marca) y el nombre de la otra marca si ya tiene una."""
    from crm import marcas
    filas = []
    for cuenta in marcas.cuentas_de(perfil).select_related('marca'):
        propia = cuenta.marca_id == marca.pk or (marca.por_defecto and cuenta.marca_id is None)
        otra = cuenta.marca.nombre if cuenta.marca_id and not propia and cuenta.marca.status else ''
        filas.append({'cuenta': cuenta, 'marcada': propia, 'otra': otra})
    return filas


def inicial_marca(marca):
    return {'nombre_empresa': marca.nombre, 'descripcion_empresa': marca.descripcion}


def inicial_material(marca):
    return {'industria': marca.industria_id, 'actividad': marca.actividad_id, 'publico_objetivo': marca.publico_objetivo,
            'sitio_web': marca.sitio_web, 'localidad': marca.localidad}



def pasos_de_la_marca(perfil, marca, cuentas_marca):
    """La guía «Arma tu marca en 4 pasos» de Mi marca: qué está hecho y cuál sigue."""
    from crm import equipos_marca as eq
    from crm import marcas
    voz = eq.marca_equipo_de(perfil, marca)
    lista = [
        {'numero': 1, 'titulo': 'Nombre y a qué se dedica', 'texto': 'Así la presenta la IA.', 'ancla': 'mm-form-marca',
         'hecho': bool(marca.nombre and marca.descripcion)},
        {'numero': 2, 'titulo': 'Logo y colores', 'texto': 'Van en cada arte.', 'ancla': 'mm-form-marca',
         'hecho': bool(marca.logo)},
        {'numero': 3, 'titulo': 'Sus cuentas', 'texto': 'Dónde publica esta marca.', 'ancla': 'mm-form-cuentas',
         'hecho': any(fila['marcada'] for fila in cuentas_marca)},
        {'numero': 4, 'titulo': 'Productos y tono', 'texto': 'Lo que vende y cómo habla.', 'ancla': 'mm-productos',
         'hecho': marcas.productos_de(marca).exists() or bool(getattr(voz, 'tono', ''))},
    ]
    pendientes = [paso['numero'] for paso in lista if not paso['hecho']]
    return {'lista': lista, 'siguiente': pendientes[0] if pendientes else None, 'completa': not pendientes,
            'hechos': len(lista) - len(pendientes)}
