"""Campañas › Cuentas publicitarias (`/whatsapp/campanas/cuentas-publicitarias/`). Lógica en
`whatsapp/cuentas_publicitarias.py`.

GET: botón "Conectar cuenta publicitaria" (lleva a `/facebook/oauth/inicio/?desde=pauta&cuenta=<id>`) y la lista de las
cuentas publicitarias conectadas en las cuentas de WhatsApp API del usuario, con su resumen de 30 días. POST
`action=actualizar|desconectar` con `cuenta` (id de la cuenta de WhatsApp): solo sobre las cuentas propias, y vuelve
con `?aviso=` (PRG). Los asesores reciben 403, igual que en "Resultados de pauta".
"""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from core.funciones import addData, secure_module
from seguridad.etapas import URL_CONECTAR_REDES
from seguridad.idioma import con_idioma

from . import cuentas_publicitarias as cp
from .permisos_sesion import es_solo_asesor

PLANTILLA = 'whatsapp/campanas/cuentas_publicitarias.html'
AVISOS = ('desconectada', 'actualizada', 'no_encontrada')


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _accion(request):
    accion = request.POST.get('action')
    cuenta = _entero(request.POST.get('cuenta'))
    if accion == 'desconectar':
        aviso = 'desconectada' if cp.desconectar(request, cuenta) else 'no_encontrada'
        return HttpResponseRedirect(f'{cp.URL}?aviso={aviso}')
    if accion == 'actualizar':
        sesion = cp.cuenta_propia(request.user, cuenta)
        if sesion is None or not sesion.config_meta.ad_account_id:
            return HttpResponseRedirect(f'{cp.URL}?aviso=no_encontrada')
        cp.resumen(sesion, refrescar=True)
        return HttpResponseRedirect(f'{cp.URL}?aviso=actualizada')
    return HttpResponseRedirect(cp.URL)


def cuentas_publicitarias(request):
    data = {'titulo': 'Cuentas publicitarias', 'ruta': request.path}
    if es_solo_asesor(request.user):
        data['prohibido'] = True
        addData(request, data)
        return render(request, PLANTILLA, data, status=403)
    if request.method == 'POST':
        return _accion(request)
    cuentas = cp.cuentas_whatsapp(request.user)
    aviso = request.GET.get('aviso')
    data.update({
        'cuentas_whatsapp': cuentas, 'conectadas': cp.conectadas(request.user),
        'aviso': aviso if aviso in AVISOS else '', 'url_conexiones': URL_CONECTAR_REDES,
        'url_resultados': '/whatsapp/campanas/resultados-pauta/',
    })
    addData(request, data)
    return render(request, PLANTILLA, data)


cuentasPublicitariasView = con_idioma(login_required(never_cache(secure_module(cuentas_publicitarias))))
