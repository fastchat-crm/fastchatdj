"""Ventana "Cifras de la publicación" de `/publicaciones/` (pedido del dueño: «poderle dar click en los iconos y
mostrar la info»).

`GET /publicaciones/cifras/?cuenta=<id de SesionWhatsApp>&publicacion=<id>&pestana=<reacciones|vistas|compartidas>`
(`view_publicaciones_unificadas.cifrasPublicacionView`) devuelve el cuerpo de la ventana ya dibujado, con las tres
pestañas y la pedida activa. La cuenta tiene el alcance de la pantalla (`publicaciones_unificadas.cuentas_visibles`) y su
red debe abrirla el rol (`redes_abiertas`, regla B1); la petición pasa por la misma guardia que la pantalla por red. Una
cuenta ajena, inexistente o de una red que el rol no abre, o una publicación que no está entre las de la cuenta ni en sus
fotos diarias, da 404 "Publicación no encontrada." sin decir cuál de las dos cosas falló.

- Reacciones: el total. En Facebook, además, cuántas de cada tipo y quiénes reaccionaron (las primeras
  `POR_PAGINA_PERSONAS`), en una sola llamada a Graph (`/{id}?fields=reactions...`), guardada `TTL_REACCIONES` segundos
  en Redis (`estado_compartido`). Instagram, YouTube y LinkedIn solo dan el total (`NOTA_SOLO_TOTAL`).
- Vistas y Compartidas: la evolución de las fotos diarias (`MetricaPublicacionDia`) de los últimos `DIAS` días, con
  barras hechas con clases de altura (`cif-nivel-0` a `cif-nivel-10`), sin librería de gráficos.
- Un error de Meta (acceso vencido, falta de permiso, límite) se muestra como una frase en español; nunca un 500.

Ver .ai/docs/instagram_comentarios.md § Publicaciones en un solo lugar.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext

from meta.errores_token import texto_error_graph, texto_error_token

from . import estado_compartido
from . import publicaciones_unificadas as pub

logger = logging.getLogger(__name__)

URL = '/publicaciones/cifras/'
PESTANAS = ('reacciones', 'vistas', 'compartidas')
PESTANA_POR_DEFECTO = 'reacciones'
DIAS = 14
NIVELES = 10
PLAZO = 6
TTL_REACCIONES = 300
TTL_ERROR = 60
POR_PAGINA_PERSONAS = 25
LARGO_ID = 120
MAXIMO_ID = 2 ** 31 - 1
NO_ENCONTRADA = 'Publicación no encontrada.'
TIPOS_REACCION = (
    ('LIKE', 'Me gusta', 'fa fa-thumbs-up'),
    ('LOVE', 'Me encanta', 'fa fa-heart'),
    ('CARE', 'Me importa', 'fa fa-hand-holding-heart'),
    ('HAHA', 'Me divierte', 'fa fa-face-laugh-squint'),
    ('WOW', 'Me asombra', 'fa fa-face-surprise'),
    ('SAD', 'Me entristece', 'fa fa-face-sad-tear'),
    ('ANGRY', 'Me enoja', 'fa fa-face-angry'),
)
NOTA_SOLO_TOTAL = {
    'instagram': 'Instagram solo entrega el total de me gusta; no dice quién los dio.',
    'youtube': 'YouTube solo entrega el total de me gusta; no dice quién los dio.',
    'linkedin': 'LinkedIn solo entrega el total de reacciones; no dice quién reaccionó.',
    'tiktok': 'TikTok solo entrega el total de me gusta; no dice quién los dio.',
}
SIN_FOTOS = 'Todavía no hay fotos diarias de esta publicación; se toman una vez al día.'
NADIE_DICE_QUIEN_COMPARTE = 'Las redes no dicen quién compartió una publicación: solo entregan el total.'
FALTA_PERMISO_VISTAS = {
    'instagram': ('Meta no entregó las vistas: a esta cuenta le falta el permiso instagram_manage_insights. Vuelve a '
                  'conectarla en Conectar redes aceptando todos los permisos.'),
    'facebook': ('Meta no entregó las vistas: a esta página le falta el permiso read_insights. Vuelve a conectarla en '
                 'Conectar redes aceptando todos los permisos.'),
}
SIN_VISTAS = 'La red no entregó las vistas de esta publicación en sus fotos diarias.'
SIN_CONEXION = 'Esta cuenta no tiene guardada su conexión con Meta. Vuelve a conectarla en Conectar redes.'
FALTA_PERMISO_REACCIONES = ('A esta página le falta un permiso de Meta (pages_read_engagement) para ver quién reaccionó. '
                            'Vuelve a conectarla en Conectar redes aceptando todos los permisos.')
ESPERAR = 'Meta pide esperar unos minutos antes de seguir. Inténtalo de nuevo en un rato.'
SIN_DETALLE = 'Facebook no entregó el detalle de las reacciones. Inténtalo de nuevo en unos minutos.'
ERROR_GENERAL = 'No pudimos preparar las cifras de esta publicación. Inténtalo de nuevo en unos minutos.'


def numero_valido(valor):
    """Id de cuenta de `?cuenta=` o None, con las mismas reglas que la pantalla."""
    valor = (valor or '').strip()
    numero = int(valor) if valor.isascii() and valor.isdigit() and len(valor) <= 10 else 0
    return numero if 0 < numero <= MAXIMO_ID else None


def cuenta_visible(usuario, rutas, valor):
    """La cuenta pedida si la pantalla la muestra al usuario y su red la abre el rol; si no, None."""
    cuenta_id = numero_valido(valor)
    if cuenta_id is None:
        return None
    cuenta = (pub.cuentas_visibles(usuario).filter(pk=cuenta_id)
              .only('id', 'nombre', 'proveedor', 'session_id', 'usuario_id').first())
    if cuenta is None or not pub.redes_abiertas(rutas, [pub.RED_DE_PROVEEDOR.get(cuenta.proveedor)]):
        return None
    return cuenta


def hoy():
    return timezone.localdate() if settings.USE_TZ else timezone.now().date()


def fotos(cuenta, media_id, dia=None):
    """Fotos diarias de la publicación de los últimos `DIAS` días, de la más antigua a la más reciente."""
    from .models import MetricaPublicacionDia
    dia = dia or hoy()
    return list(
        MetricaPublicacionDia.objects
        .filter(sesion_id=cuenta.pk, publicacion_id=media_id, fecha__gt=dia - timedelta(days=DIAS))
        .order_by('fecha', 'id')
        .values('fecha', 'tipo', 'publicada_en', 'texto_corto', 'enlace', 'miniatura', 'me_gusta', 'comentarios',
                'compartidos', 'guardados', 'vistas', 'alcance', 'faltan')
    )


def buscar(usuario, cuenta, red, media_id):
    """(publicación normalizada o None, causa del error de la red o ''): la publicación sale de la misma caché de la
    pantalla (`publicaciones_en_vivo`, que solo pide a la red si no la tiene)."""
    resultado = pub.publicaciones_en_vivo([cuenta], plazo=PLAZO).get(cuenta.pk) or {}
    if 'error' in resultado:
        return None, str(resultado['error'])
    for publicacion in resultado.get('publicaciones') or []:
        if isinstance(publicacion, dict) and str(publicacion.get('id') or '') == media_id:
            return pub.normalizar(red, cuenta, publicacion, usuario, str(resultado.get('pagina') or '')), ''
    return None, ''


def desde_foto(red, cuenta, foto, media_id):
    """La publicación con lo que guardó su última foto diaria, cuando ya no está entre las más recientes de la cuenta."""
    return {'id': media_id, 'red': red, 'nombre_red': pub.NOMBRE_RED[red], 'icono_red': pub.ICONO_RED[red],
            'cuenta_nombre': pub.nombre_cuenta(cuenta), 'fecha': foto.get('publicada_en'), 'texto': foto.get('texto_corto') or '',
            'imagen': pub._https(foto.get('miniatura')), 'enlace': pub._https(foto.get('enlace')),
            'reacciones': foto.get('me_gusta'), 'comentarios': foto.get('comentarios'),
            'compartidos': foto.get('compartidos')}


def motivo_meta(error, generico=SIN_DETALLE):
    """Frase en español para un error de Graph; nunca el texto crudo (puede traer la URL con el token)."""
    if texto_error_token(error):
        return texto_error_token(error)
    codigo = error.get('code') if isinstance(error, dict) else None
    if isinstance(codigo, int) and (codigo == 10 or 200 <= codigo < 300):
        return texto_error_graph(error, gettext(FALTA_PERMISO_REACCIONES))
    if codigo in (4, 17, 32, 613):
        return texto_error_graph(error, gettext(ESPERAR))
    return texto_error_graph(error, gettext(generico)) if isinstance(error, dict) else gettext(generico)


def _total(bloque):
    total = ((bloque or {}).get('summary') or {}).get('total_count') if isinstance(bloque, dict) else None
    return total if isinstance(total, int) and not isinstance(total, bool) else None


def campos_reacciones():
    tipos = ','.join(f'reactions.type({tipo}).limit(0).summary(total_count).as(reaccion_{tipo.lower()})'
                     for tipo, _nombre, _icono in TIPOS_REACCION)
    return f'reactions.limit({POR_PAGINA_PERSONAS}).summary(total_count){{name,type}},{tipos}'


def reacciones_facebook(cuenta, media_id):
    """{'total', 'tipos', 'personas', 'hay_mas'} o {'error': frase}. Una llamada a Graph, guardada en Redis."""
    clave = f'publicaciones_cifras:reacciones:{cuenta.pk}:{cuenta.session_id}:{media_id}'
    guardado = estado_compartido.get(clave)
    if isinstance(guardado, dict) and ('tipos' in guardado or 'error' in guardado):
        return guardado
    config = pub.configuraciones([cuenta]).get(cuenta.pk)
    if config is None:
        return {'error': gettext(SIN_CONEXION)}
    try:
        respuesta = pub._servicio('facebook', config)._graph_request(
            'get', media_id, config, params={'fields': campos_reacciones()}, timeout=10) or {}
    except Exception as ex:
        logger.warning('Reacciones de la cuenta %s: %s', cuenta.pk, type(ex).__name__)
        respuesta = {'success': False, 'error': None}
    if not respuesta.get('success'):
        error = respuesta.get('error')
        logger.info('Graph no entregó las reacciones de la cuenta %s: código %s', cuenta.pk,
                    error.get('code') if isinstance(error, dict) else None)
        resultado = {'error': motivo_meta(error)}
        estado_compartido.set(clave, resultado, TTL_ERROR)
        return resultado
    datos = respuesta.get('data') or {}
    nombres = {tipo: (nombre, icono) for tipo, nombre, icono in TIPOS_REACCION}
    tipos = [{'tipo': tipo, 'nombre': nombre, 'icono': icono, 'total': _total(datos.get(f'reaccion_{tipo.lower()}'))}
             for tipo, nombre, icono in TIPOS_REACCION]
    personas = []
    lista = (datos.get('reactions') or {}).get('data') if isinstance(datos.get('reactions'), dict) else None
    for fila in lista or []:
        if not isinstance(fila, dict):
            continue
        tipo = str(fila.get('type') or '').upper()
        nombre, icono = nombres.get(tipo, (tipo.capitalize() or 'Reacción', 'fa fa-heart'))
        personas.append({'nombre': str(fila.get('name') or '').strip() or 'Alguien', 'tipo': nombre, 'icono': icono})
    total = _total(datos.get('reactions'))
    resultado = {'total': total, 'tipos': tipos, 'personas': personas,
                 'hay_mas': total is not None and total > len(personas)}
    estado_compartido.set(clave, resultado, TTL_REACCIONES)
    return resultado


def serie(lista, campo):
    """Una fila por foto: el valor del día, lo que sumó desde la foto anterior y el nivel de su barra (0 a `NIVELES`)."""
    valores = [foto.get(campo) for foto in lista]
    maximo = max([v for v in valores if v is not None] or [0])
    filas, anterior = [], None
    for foto, valor in zip(lista, valores):
        filas.append({
            'fecha': foto['fecha'], 'valor': valor,
            'sumo': valor - anterior if valor is not None and anterior is not None else None,
            'nivel': round(valor * NIVELES / maximo) if valor is not None and maximo else 0,
            'alcance': foto.get('alcance'), 'guardados': foto.get('guardados'),
        })
        if valor is not None:
            anterior = valor
    return filas


def ultimo(lista, campo):
    return next((foto.get(campo) for foto in reversed(lista) if foto.get(campo) is not None), None)


def contexto(usuario, cuenta, red, media_id, pestana=PESTANA_POR_DEFECTO):
    """Lo que dibuja la ventana, o None si la publicación no es de la cuenta (ni en la red ni en sus fotos)."""
    publicacion, error_red = buscar(usuario, cuenta, red, media_id)
    lista = fotos(cuenta, media_id)
    if publicacion is None and lista:
        publicacion = desde_foto(red, cuenta, lista[-1], media_id)
    if publicacion is None:
        if not error_red:
            return None
        return {'error_red': error_red, 'pestana': pestana}
    reacciones = publicacion.get('reacciones')
    compartidos = publicacion.get('compartidos')
    detalle = reacciones_facebook(cuenta, media_id) if red == 'facebook' else None
    if detalle and detalle.get('total') is not None:
        reacciones = detalle['total']
    faltan = set(lista[-1].get('faltan') or []) if lista else set()
    vistas = serie(lista, 'vistas')
    nota_vistas = ''
    if lista and all(fila['valor'] is None for fila in vistas):
        nota_vistas = FALTA_PERMISO_VISTAS.get(red, SIN_VISTAS) if 'vistas' in faltan else SIN_VISTAS
    return {
        'pestana': pestana if pestana in PESTANAS else PESTANA_POR_DEFECTO,
        'publicacion': publicacion, 'red': red, 'hay_fotos': bool(lista), 'dias': DIAS,
        'reacciones': {
            'total': reacciones if reacciones is not None else ultimo(lista, 'me_gusta'),
            'nombre': 'me gusta' if red in ('instagram', 'youtube', 'tiktok') else 'reacciones',
            'detalle': detalle, 'nota': NOTA_SOLO_TOTAL.get(red, ''),
            'limite': POR_PAGINA_PERSONAS,
        },
        'vistas': {
            'total': ultimo(lista, 'vistas') if lista else publicacion.get('vistas'), 'alcance': ultimo(lista, 'alcance'),
            'guardados': ultimo(lista, 'guardados'), 'serie': vistas, 'nota': nota_vistas,
            'con_alcance': any(f['alcance'] is not None for f in vistas),
            'con_guardados': any(f['guardados'] is not None for f in vistas),
        },
        'compartidas': {
            'total': compartidos if compartidos is not None else ultimo(lista, 'compartidos'),
            'serie': serie(lista, 'compartidos'), 'nota': NADIE_DICE_QUIEN_COMPARTE,
        },
    }
