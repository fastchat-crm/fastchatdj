"""Pantalla "Costos por cliente" (/seguridad/costos-clientes/): solo un superusuario en el perfil Administrador.

Cualquier otro (incluido el superusuario en el perfil Normal) recibe 403. Datos en `whatsapp/costos_clientes.py`.
`?action=detalle&cliente=<id>` devuelve el detalle por cuenta para el modal; `?action=csv` descarga lo que se ve.
"""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_GET

from core.funciones import addData, secure_module

from . import costos_clientes as costos
from .view_resultados import _csv

URL = '/seguridad/costos-clientes/'
PLANTILLA = 'whatsapp/costos_clientes/informe.html'
TITULO = 'Costos por cliente'


def _permitido(request):
    from seguridad.perfiles import ADMINISTRATIVO, perfil_activo
    return bool(request.user.is_superuser) and perfil_activo(request) == ADMINISTRATIVO


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def costos_clientes(request):
    if not _permitido(request):
        data = {'titulo': TITULO, 'ruta': URL, 'prohibido': True}
        addData(request, data)
        return render(request, PLANTILLA, data, status=403)
    clave, desde, hasta = costos.rango(request.GET.get('rango'), request.GET.get('desde'), request.GET.get('hasta'))
    consulta = f'rango={clave}' + (f'&desde={desde.isoformat()}&hasta={hasta.isoformat()}' if clave == 'personalizado' else '')
    if request.GET.get('action') == 'detalle':
        cliente = _entero(request.GET.get('cliente'))
        return render(request, 'whatsapp/costos_clientes/_detalle.html',
                      {'detalle': costos.detalle(cliente, desde, hasta) if cliente else None, 'desde': desde,
                       'hasta': hasta})
    datos = costos.informe(desde, hasta)
    if request.GET.get('action') == 'csv':
        return _csv(f'costos_por_cliente_{desde.isoformat()}_{hasta.isoformat()}',
                    ['Cliente', 'Envíos de plantillas', 'Marketing USD', 'Utilidad USD', 'Autenticación USD',
                     'Campañas USD', 'Chat USD', 'Reconexión USD', 'Plantillas USD', 'IA USD', 'IA imágenes USD', 'IA video USD',
                     'Total USD', 'Participación %', 'Periodo anterior USD', 'Tendencia %'],
                    [[f['nombre'], f['envios'], f['categorias']['MARKETING']['total'],
                      f['categorias']['UTILITY']['total'], f['categorias']['AUTHENTICATION']['total'],
                      f['origenes']['campana']['total'], f['origenes']['chat']['total'],
                      f['origenes']['reconexion']['total'], f['wa'], f['ia'], f['ia_imagenes'], f['ia_video'],
                      f['total'],
                      f['participacion'], f['anterior'], '' if f['tendencia'] is None else f['tendencia']]
                     for f in datos['filas']])
    data = {'titulo': TITULO, 'ruta': URL, 'informe': datos, 'rangos': costos.RANGOS, 'rango': clave,
            'consulta': consulta, 'redes_sin_costo': costos.redes_sin_costo()}
    addData(request, data)
    return render(request, PLANTILLA, data)


costosClientesView = login_required(require_GET(secure_module(costos_clientes)))
