"""Respuestas automáticas vistas desde una publicación y descritas en palabras.

Pedido del dueño (2026-12-10): al llegar a Respuestas automáticas desde una publicación, saber qué reglas son solo de
esa publicación y cuáles generales de la cuenta también le aplican, y ver en cada regla si responde el comentario,
escribe por privado o las dos cosas.

- `token_publicacion` y `leer_token` llevan la publicación en la URL como un valor firmado (`core.funciones.get_encrypt`,
  el mismo de los ids en URL de la app): cuenta, id de la publicación y red. La cuenta se vuelve a comprobar contra las
  del usuario al leerlo.
- `contexto_publicacion` arma la cabecera (miniatura, texto, red y cuenta) y separa las reglas en propias y generales,
  en el orden en que las prueba el motor (`funciones_comentarios.orden_del_motor`).
- `describir` deja en cada regla lo que pinta su tarjeta: disparador, alcance, qué responde en público, qué escribe por
  privado y cuántas veces se usó.

Ver .ai/docs/instagram_comentarios.md § Respuestas automáticas por publicación.
"""
import re
from urllib.parse import urlencode

from django.utils import timezone

from core.funciones import get_decrypt, get_encrypt

URL_RESPUESTAS = '/respuestas-automaticas/'
REDES = ('instagram', 'facebook')
MEDIA_SOLO_MENCION = 'solo_menciones'
LARGO_VISTA = 140
LARGO_TEXTO_PUBLICACION = 220
PALABRAS_VISIBLES = 4
LARGO_ID = 120
TEXTO_PRECEDENCIA = ('Primero se prueban las de esta publicación; si ninguna coincide, las generales de la cuenta. '
                     'Gana la primera que coincide.')
FALTA_PALABRA = 'Escribe al menos una palabra clave o elige «Cualquier comentario».'


def token_publicacion(cuenta_id, media_id, red):
    """Valor firmado con la cuenta, la publicación y la red, para llevarla en la URL sin mostrar sus ids."""
    ok, token = get_encrypt({'c': int(cuenta_id), 'p': str(media_id), 'r': red})
    return token if ok else ''


def leer_token(token):
    """{'cuenta', 'publicacion', 'red'} del valor firmado o None si no es válido. No comprueba que la cuenta sea del
    usuario: eso lo hace `contexto_publicacion` con sus cuentas."""
    if not token or len(token) > 600:
        return None
    ok, datos = get_decrypt(token)
    if not ok or not isinstance(datos, dict):
        return None
    try:
        cuenta = int(datos.get('c'))
    except (TypeError, ValueError):
        return None
    publicacion = str(datos.get('p') or '')
    red = datos.get('r')
    if cuenta <= 0 or red not in REDES or not publicacion or len(publicacion) > LARGO_ID:
        return None
    return {'cuenta': cuenta, 'publicacion': publicacion, 'red': red}


def url_de_publicacion(cuenta_id, media_id, red, **extra):
    """Respuestas automáticas con esa publicación elegida; `crear=1` abre el formulario listo para ella."""
    consulta = {'red': red, 'pub': token_publicacion(cuenta_id, media_id, red), **extra}
    return f'{URL_RESPUESTAS}?{urlencode(consulta)}'


def _corto(texto, limite=LARGO_VISTA):
    texto = re.sub(r'\s+', ' ', texto or '').strip()
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + '…'


def texto_de_uso(usos, ultimo_uso, ahora=None):
    """«Se usó 3 veces · última hace 2 h» o «Todavía no se usó»."""
    from .comentarios_publicacion import hace
    if not usos:
        return 'Todavía no se usó'
    texto = 'Se usó 1 vez' if usos == 1 else f'Se usó {usos} veces'
    if ultimo_uso:
        texto += f' · última {hace(ultimo_uso, ahora or timezone.now())}'
    return texto


def alcance_de(regla, historias=frozenset()):
    if regla.media_id == MEDIA_SOLO_MENCION:
        return 'menciones'
    if regla.media_id and regla.media_id in historias:
        return 'historia'
    return 'publicacion' if regla.media_id else 'cuenta'


def describir(regla, historias=frozenset(), ahora=None):
    """Deja en la regla lo que pinta su tarjeta (atributos `vista_*`). No consulta la base."""
    alcance = alcance_de(regla, historias)
    palabras = regla.lista_keywords()
    if palabras:
        disparo = 'palabras'
    elif (regla.intencion or '').strip():
        disparo = 'ia'
    elif alcance == 'menciones':
        disparo = 'mencion'
    elif alcance == 'historia':
        disparo = 'historia'
    else:
        disparo = 'todos'
    publicas = regla.lista_respuestas_publicas() if alcance in ('cuenta', 'publicacion') else []
    regla.vista_alcance = alcance
    regla.vista_disparo = disparo
    regla.vista_palabras = palabras[:PALABRAS_VISIBLES]
    regla.vista_palabras_mas = max(0, len(palabras) - PALABRAS_VISIBLES)
    regla.vista_intencion = _corto(regla.intencion, 90)
    regla.vista_publica = _corto(publicas[0]) if publicas else ''
    regla.vista_variantes = max(0, len(publicas) - 1)
    regla.vista_dm = _corto(regla.mensaje_dm)
    regla.vista_apertura = _corto(regla.mensaje_apertura, 90) if regla.usa_apertura() else ''
    regla.vista_uso = texto_de_uso(regla.usos, regla.ultimo_uso, ahora)
    regla.vista_url_publicacion = (url_de_publicacion(regla.sesion_id, regla.media_id, regla.canal)
                                   if alcance == 'publicacion' and regla.canal in REDES else '')
    return regla


def validar_pasos(regla, cuando):
    """Error del paso «¿Cuándo?» del formulario ('' si está bien): con «Contiene palabras» hace falta una palabra o
    una intención para la IA; sin ellas la regla respondería a todos los comentarios."""
    if cuando == 'palabras' and not regla.lista_keywords() and not (regla.intencion or '').strip():
        return FALTA_PALABRA
    return ''


def separar(reglas, cuenta_id, canal, media_id):
    """(propias, generales) de una publicación, en el orden del motor. Las generales son las de comentarios de toda la
    cuenta (sin publicación, historia ni menciones)."""
    from .funciones_comentarios import orden_del_motor, regla_es_de_la_publicacion
    de_la_cuenta = [r for r in reglas if r.sesion_id == cuenta_id and r.canal == canal]
    propias = [r for r in de_la_cuenta if r.media_id == media_id or regla_es_de_la_publicacion(r.media_id, canal, media_id)
               or regla_es_de_la_publicacion(media_id, canal, r.media_id)]
    generales = [r for r in de_la_cuenta if not r.media_id]
    return sorted(propias, key=orden_del_motor), sorted(generales, key=orden_del_motor)


def contexto_publicacion(usuario, token, sesiones, reglas, crear=False):
    """Cabecera y reglas de la publicación del token, o None sin token. Con un token inválido, de una cuenta ajena o
    de una red que el rol no abre, devuelve {'invalido': True} sin decir si existe."""
    if not token:
        return None
    datos = leer_token(token)
    cuenta = None
    if datos:
        cuenta = next((s for s in sesiones if s.pk == datos['cuenta'] and getattr(s, 'canal_regla', '') == datos['red']),
                      None)
    if cuenta is None:
        return {'invalido': True}
    from .comentarios_publicacion import publicacion_de
    canal, media_id = datos['red'], datos['publicacion']
    publicacion = publicacion_de(usuario, cuenta, canal, media_id)
    propias, generales = separar(reglas, cuenta.pk, canal, media_id)
    texto = _corto(publicacion.get('texto'), LARGO_TEXTO_PUBLICACION)
    return {
        'invalido': False, 'token': token, 'red': canal, 'cuenta': cuenta, 'media_id': media_id,
        'publicacion': publicacion, 'texto': texto, 'propias': propias, 'generales': generales,
        'propias_activas': sum(1 for r in propias if r.activa),
        'generales_activas': sum(1 for r in generales if r.activa),
        'precedencia': TEXTO_PRECEDENCIA,
        'datos_js': {
            'cuenta_id': cuenta.pk, 'media_id': media_id, 'red': canal, 'cuenta': cuenta.nombre or cuenta.session_id,
            'nombre_red': publicacion.get('nombre_red') or '', 'imagen': publicacion.get('imagen') or '',
            'texto': _corto(publicacion.get('texto'), 110), 'nombre_tipo': publicacion.get('nombre_tipo') or 'Publicación',
            'crear': bool(crear), 'generales_activas': sum(1 for r in generales if r.activa),
        },
    }


def reglas_ligeras(usuario, redes):
    """Las reglas del usuario en esas redes con solo lo que hace falta para repartirlas en pestañas y contarlas
    (`clasificar` de Respuestas automáticas), sin sus resultados: una consulta liviana."""
    from .models import ReglaComentario
    if not redes:
        return []
    return list(ReglaComentario.objects.filter(status=True, canal__in=list(redes), sesion__usuario=usuario)
                .only('id', 'sesion_id', 'canal', 'media_id', 'orden', 'disparar_por_dm', 'disparar_por_mencion')
                .order_by('sesion', 'orden', 'id'))


def paginar_pestanas(pestanas, parametros, por_pagina):
    """({pestaña: lo que pinta `paginacion.html` (`page`, `paging`, `url_vars`, `parametro_pagina`, `listado`)}, ids
    de las reglas que se ven), con el paginador del sistema (`core.funciones.paginador`). Cada pestaña se pagina por
    su lado con `pagina_<pestaña>` y sus enlaces la dejan elegida (`pestana`) sin perder la red ni las páginas de las
    demás. Solo se pagina la lista de ids: los resultados se piden después para esas reglas."""
    from urllib.parse import urlencode
    from core.funciones import paginador
    paginas, ids = {}, set()
    for clave, reglas in pestanas.items():
        parametro = f'pagina_{clave}'
        filtros = [(k, v) for k in parametros if k not in (parametro, 'pestana') for v in parametros.getlist(k) if v]
        url_vars = '&' + urlencode(filtros + [('pestana', clave)])
        paginas[clave] = paginador(None, [r.pk for r in reglas], por_pagina, {}, url_vars, parametro=parametro,
                                   pagina=parametros.get(parametro) or 1)
        ids.update(paginas[clave]['listado'])
    return paginas, ids
