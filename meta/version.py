"""Estado de la versión de Graph API que usa el servidor, para mostrarlo al administrador.

Compara la versión efectiva (`meta.urls.GRAPH_API_VERSION`, que sale de la clave META_API_VERSION de las credenciales o,
si falta, de `VERSION_POR_DEFECTO`) con la recomendada. Los retiros solo se escriben cuando Meta los publicó:
v20.0 el 24 de septiembre de 2026, v21.0 el 21 de enero de 2027 y v25.0 el 29 de julio de 2028. De las demás no se
inventa fecha.
"""
import re
from datetime import date

from .urls import GRAPH_API_VERSION, VERSION_POR_DEFECTO

RETIROS = {
    'v20.0': date(2026, 9, 24),
    'v21.0': date(2027, 1, 21),
    'v25.0': date(2028, 7, 29),
}
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre')
_FORMATO = re.compile(r'^v(\d+)\.(\d+)$')


def _numeros(version):
    encontrado = _FORMATO.match(str(version or '').strip())
    return (int(encontrado.group(1)), int(encontrado.group(2))) if encontrado else None


def _fecha_texto(fecha):
    return f'{fecha.day} de {MESES[fecha.month - 1]} de {fecha.year}'


def estado_version(efectiva=None, recomendada=None, hoy=None):
    """Dict con `efectiva`, `recomendada`, `antigua`, `clase` (alert de Bootstrap), `icono` y `mensaje`."""
    efectiva = str(efectiva or GRAPH_API_VERSION)
    recomendada = str(recomendada or VERSION_POR_DEFECTO)
    hoy = hoy or date.today()
    resultado = {'efectiva': efectiva, 'recomendada': recomendada, 'antigua': False,
                 'clase': 'alert-secondary', 'icono': 'fa-circle-info'}
    actual, ideal = _numeros(efectiva), _numeros(recomendada)
    if actual is None or ideal is None:
        resultado.update(clase='alert-warning', icono='fa-triangle-exclamation', antigua=True,
                         mensaje=f'No se pudo leer la versión configurada ({efectiva}). Debe verse como {recomendada}. '
                                 'Pide a quien administra el servidor que revise la clave META_API_VERSION de las credenciales.')
        return resultado
    if actual < ideal:
        retiro = RETIROS.get(efectiva)
        if retiro and retiro <= hoy:
            cuando = f'Meta ya la retiró el {_fecha_texto(retiro)}.'
        elif retiro:
            cuando = f'Meta la retira el {_fecha_texto(retiro)}.'
        else:
            cuando = 'Meta la va a retirar.'
        resultado.update(clase='alert-warning', icono='fa-triangle-exclamation', antigua=True,
                         mensaje=f'La versión configurada ({efectiva}) es antigua. {cuando} La recomendada es {recomendada}. '
                                 'Se cambia en la clave META_API_VERSION de las credenciales del servidor y se reinicia el servicio.')
    elif actual > ideal:
        resultado['mensaje'] = (f'La versión configurada ({efectiva}) es más nueva que la recomendada ({recomendada}) y no se ha probado aquí. '
                                'Si algo falla, vuelve a la recomendada.')
    else:
        resultado['mensaje'] = f'La versión configurada ({efectiva}) es la recomendada.'
    return resultado
