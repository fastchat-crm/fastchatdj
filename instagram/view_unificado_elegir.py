"""`/instagram/unificado/oauth/elegir/`: «Elige qué conectar» cuando Meta asignó varias cuentas de Instagram.

GET muestra las cuentas en espera (`funciones_unificado.opciones`) y lo que pasará. POST con `action`:
- `conectar`: conecta las marcadas (`funciones_unificado.aplicar_elegidas`) y va al resultado;
- `cancelar`: borra lo que esperaba y vuelve a Redes conectadas › Instagram sin guardar nada.
Sin cuentas en espera (vencieron a los 10 minutos o ya se usaron) vuelve al tablero con el aviso. Detrás de
`bandeja.con_guardia` con el permiso de `/whatsapp/sesiones/instagram/`.
"""
import logging
import sys

from django.contrib import messages
from django.db import transaction
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables

from core.funciones import addData, log
from core.funciones_adicionales import salva_logs
from seguridad.idioma import con_idioma
from whatsapp import bandeja
from whatsapp import cuentas_oauth as co

from . import funciones_unificado as fu

logger = logging.getLogger(__name__)


@con_idioma
@login_required
@never_cache
def oauthUnificadoElegirView(request):

    @sensitive_variables('datos')
    def elegir(request):
        datos = fu.pendiente(request)
        if datos is None:
            messages.error(request, fu.VENCIDO)
            return HttpResponseRedirect(fu.URL_TABLERO)
        data = {'titulo': 'Conectar con Instagram', 'descripcion': 'Conexión con Instagram', 'ruta': request.path,
                'modo': 'elegir', 'volver': fu.URL_TABLERO, 'aviso': ''}
        if request.method == 'POST':
            action = request.POST.get('action')
            try:
                with transaction.atomic():
                    if action == 'conectar':
                        filas = fu.aplicar_elegidas(request, request.POST.getlist('cuenta'))
                        if filas is None:
                            messages.error(request, fu.VENCIDO)
                            return HttpResponseRedirect(fu.URL_TABLERO)
                        log(f'Conectar con Instagram (inicio unificado): {len(filas)} cuenta(s) elegida(s)', request,
                            'add')
                        request.session[fu.CLAVE_RESULTADO] = {'filas': filas}
                        return HttpResponseRedirect(fu.URL_RESULTADO)
                    elif action == 'cancelar':
                        fu.pendiente(request, consumir=True)
                        log('Conectar con Instagram (inicio unificado): cancelado antes de elegir', request, 'change')
                        messages.info(request, fu.CANCELADO_TEXTO)
                        return HttpResponseRedirect(fu.URL_TABLERO)
            except ValueError as ex:
                data['aviso'] = str(ex)
            except co.ErrorRed as fallo:
                logger.info('Conectar con Instagram (inicio unificado) rechazado al elegir (%s)', fallo.motivo or 'error')
                messages.error(request, fallo.mensaje)
                return HttpResponseRedirect(fu.URL_TABLERO)
            except Exception as ex:
                salva_logs(request, __file__, request.method, action, type(ex).__name__,
                           'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), co.enmascarar(ex))
                messages.error(request, 'No se pudo conectar. Intenta de nuevo.')
                return HttpResponseRedirect(fu.URL_TABLERO)
        addData(request, data)
        data['cuentas'] = fu.opciones(request.user, datos)
        return render(request, 'instagram/unificado.html', data)

    return bandeja.con_guardia(request, fu.RUTA_PERMISO, elegir)
