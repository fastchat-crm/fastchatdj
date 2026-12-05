from datetime import date

from django.shortcuts import render
from core.funciones import addData
from seguridad.html_seguro import sanear_html
from seguridad.idioma import con_idioma
from seguridad.landing_config import contexto_landing, fecha_legal, politica_privacidad
from seguridad.models import *

FECHA_PRIVACIDAD_DEFECTO = date(2026, 12, 1)


@con_idioma
def terminosycondiciones(request):
    es_privacidad = 'privacidad' in request.path
    data = {
        'titulo': 'Política de Privacidad' if es_privacidad else 'Términos y Condiciones',
        'ruta': request.path,
        'fecha': datetime.now(),
    }
    addData(request, data)
    data.update(contexto_landing(data.get('confi')))
    confi = data.get('confi')
    if confi is not None:
        confi.terminosycondiciones = sanear_html(confi.terminosycondiciones)
        data['fecha'] = fecha_legal() or confi.fecha_modificacion or confi.fecha_registro
    if es_privacidad:
        propia = politica_privacidad()
        data['es_privacidad'] = True
        data['privacidad_propia'] = propia['html'] if propia else ''
        data['fecha'] = (propia and propia['fecha']) or FECHA_PRIVACIDAD_DEFECTO

    if request.method == 'POST':
        pass
    elif request.method == 'GET':
        if 'action' in request.GET:
            data["action"] = action = request.GET['action']
    return render(request, 'public/terminosycondiciones.html', data)
