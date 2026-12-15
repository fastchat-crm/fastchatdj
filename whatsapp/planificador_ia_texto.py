"""«Proponer con IA» en «Nueva pieza» (paso Contenido): de una idea corta, el Redactor del equipo de la marca propone
título, texto y hashtags con la voz de Mi marca (y, si se pide, una versión del texto por cada red elegida). No guarda
nada: la propuesta llega como borrador y solo llena los campos cuando la persona pulsa «Usar esta propuesta». Usa lo
mismo que «Editar con IA» (`crear_con_ia`: permiso de dueño o supervisor, tope por hora, equipo publicado) y el motor de
los equipos de marca (`crm.equipos_marca_motor.pedir`), que registra el consumo con el modelo real y respeta los topes y
la clave de uso general. La respuesta nunca trae modelo, tokens ni costo: eso lo ve solo el superusuario en el consumo
de IA. El texto respeta el límite más estricto de las redes elegidas (`planificador_redes.limites_texto`). Ver
.ai/docs/planificador_contenido.md § Nueva pieza.
"""
import re

from . import crear_con_ia, planificador, planificador_redes
from .crear_con_ia import ErrorIA

MAX_IDEA = 600
TEXTO_SIN_IDEA = 'Cuéntale a la IA qué quieres publicar: escribe una idea corta o el título de la pieza.'
TEXTO_PASARA = ('La IA escribirá un título, el texto y los hashtags con la voz de tu marca. No se cambia nada hasta que '
                'pulses «Usar esta propuesta». Cuenta para el tope de IA del mes.')
TIPOS = {'publicacion': 'una publicación del feed', 'carrusel': 'un carrusel de imágenes',
         'historia': 'una historia (el texto no se publica: solo propón el título)', 'reel': 'un reel',
         'video': 'un video'}
_HASHTAG = re.compile(r'(?<!\w)#\w+')


def _recortar(texto, limite):
    """El texto sin pasar de `limite` caracteres: corta en la última palabra completa."""
    if len(texto) <= limite:
        return texto
    corte = texto[:limite]
    espacio = corte.rfind(' ')
    return (corte[:espacio] if espacio > limite * 0.6 else corte).rstrip()


def _con_hashtags(texto, limite_hashtags):
    """El texto con a lo sumo `limite_hashtags` hashtags: quita los últimos que sobran."""
    if not limite_hashtags:
        return texto
    encontrados = list(_HASHTAG.finditer(texto))
    for coincidencia in reversed(encontrados[limite_hashtags:]):
        texto = texto[:coincidencia.start()] + texto[coincidencia.end():]
    return re.sub(r'[ \t]+\n', '\n', texto).strip()


def ajustar(texto, caracteres, hashtags):
    return _recortar(_con_hashtags(str(texto or '').replace('\r\n', '\n').strip(), hashtags), caracteres)


def _pedido(idea, titulo, texto, tipo, redes, adaptar, caracteres, hashtags):
    nombres = ', '.join(planificador_redes.nombre(r) for r in redes) or 'redes sociales'
    partes = [f'Idea de la pieza: {idea}', f'Es {TIPOS.get(tipo, TIPOS["publicacion"])}. Sale en: {nombres}.',
              'Devuelve además el campo "titulo": un título corto (hasta 80 caracteres) para reconocer la pieza en el '
              'calendario; no se publica.',
              f'El texto no puede pasar de {caracteres} caracteres'
              + (f' ni de {hashtags} hashtags.' if hashtags else '.')]
    if titulo and titulo != idea:
        partes.append(f'Título que la persona ya tiene: {titulo}')
    if texto:
        partes.append(f'Texto que la persona ya escribió (úsalo como base y mejóralo): {texto}')
    if adaptar:
        campos = ', '.join(f'"texto_{r}"' for r in redes)
        partes.append(f'Devuelve además un texto por red elegida en estos campos: {campos}. Cada uno adaptado a su red '
                      '(más profesional en LinkedIn, más breve y directo en TikTok, con la llamada a la acción de cada '
                      'red) y dentro de su límite de caracteres.')
    return '\n'.join(partes)


def _por_red(datos, redes, base, tipo, cuerpo):
    """El texto propio de cada red elegida que difiere del general, ajustado al límite de esa red."""
    propios = {}
    for red in redes:
        crudo = datos.get(f'texto_{red}') or (datos.get('texto_facebook') if red == 'facebook' else '')
        if not isinstance(crudo, str) or not crudo.strip() or crudo.strip() == cuerpo:
            continue
        caracteres, hashtags = planificador_redes.limites_texto([red], tipo)
        texto = ajustar(crudo, caracteres, hashtags)
        if texto and texto != base:
            propios[red] = texto
    return propios


def proponer(usuario, post):
    """Una propuesta {titulo, texto, hashtags, textos_red, caracteres, max_hashtags} para la idea de `post` (`idea`,
    `titulo`, `tipo`, `redes` separadas por coma y `adaptar`). Lanza `ErrorIA` o `ErrorMotor` (avisos en español)."""
    from crm import equipos_marca as eq
    from crm import equipos_marca_motor as motor
    idea = motor.limpiar_dato(post.get('idea'), MAX_IDEA)
    titulo = motor.limpiar_dato(post.get('titulo'), 120)
    escrito = motor.limpiar_dato(post.get('texto'), 1500)
    idea = idea or titulo or escrito
    if not idea:
        raise ErrorIA(TEXTO_SIN_IDEA)
    tipo = post.get('tipo') if post.get('tipo') in TIPOS else 'publicacion'
    redes = [r for r in dict.fromkeys((post.get('redes') or '').split(',')) if r in planificador.NOMBRE_RED]
    caracteres, max_hashtags = planificador_redes.limites_texto(redes, tipo)
    perfil, marca_equipo, base = crear_con_ia._marca_y_permiso(usuario, [])
    if crear_con_ia._contar_hora(perfil) > crear_con_ia.MAX_TURNOS_HORA:
        raise crear_con_ia.ErrorMuchosPorHora()
    especialistas = {e['rol']: e for e in eq.especialistas_de(base, marca_equipo)}
    if 'redactor' not in especialistas:
        raise ErrorIA(crear_con_ia.TEXTO_SIN_EQUIPO)
    marca = motor.datos_de_marca(perfil, marca_equipo)
    adaptar = post.get('adaptar') == '1' and bool(redes) and tipo != 'historia'
    datos = motor.pedir(especialistas['redactor'], base, marca,
                        _pedido(idea, titulo, escrito, tipo, redes, adaptar, caracteres, max_hashtags), perfil=perfil).datos
    cuerpo = principal = str(datos.get('texto_instagram') or datos.get('texto_facebook') or '').strip()
    etiquetas = [h.strip() for h in datos.get('hashtags') or [] if isinstance(h, str) and h.strip().startswith('#')]
    if max_hashtags:
        etiquetas = etiquetas[:max_hashtags]
    if etiquetas and not all(h in cuerpo for h in etiquetas[:3]):
        cuerpo = (cuerpo + '\n\n' + ' '.join(etiquetas)).strip()
    texto = '' if tipo == 'historia' else ajustar(cuerpo, caracteres, max_hashtags)
    nombre = str(datos.get('titulo') or datos.get('titulo_arte') or '').strip() or crear_con_ia._titulo(cuerpo or idea)
    return {'titulo': nombre[:80], 'texto': texto, 'hashtags': _HASHTAG.findall(texto),
            'textos_red': _por_red(datos, redes, texto, tipo, principal) if adaptar else {},
            'caracteres': caracteres,
            'max_hashtags': max_hashtags}
