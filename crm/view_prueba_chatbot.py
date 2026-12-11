"""
crm/view_prueba_chatbot.py

Prueba del chatbot TRADICIONAL (motor de flujo por departamentos) de una cuenta, sin efectos reales: no envía nada,
no crea contactos, conversaciones ni mensajes, no asigna ni avisa a asesores y no llama APIs. Cada mensaje corre en
`crm.motor_simulado.ejecutar_turno_prueba`, dentro de una transacción que se revierte; el estado de la prueba
(paso actual y variables) vive en la sesión de Django del usuario.

URL: /crm/departamentos_chatbots/prueba/<sesion_enc_id>/ (ID de SesionWhatsApp encriptado con get_encrypt).
Solo el superusuario, el dueño de la cuenta o un miembro de su equipo en la cuenta (`PerfilSesionWhatsApp`), y con
el módulo de departamentos del chatbot en su rol (`@secure_module`, la URL cuelga de /crm/departamentos_chatbots/).
Acciones POST:
    action=send    → mensaje (y boton_id opcional) → JSON con respuestas[] y la traza del flujo
    action=reset   → borra el estado de la prueba guardado en la sesión
"""
from __future__ import annotations

import logging

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render

from core.funciones import addData, get_decrypt, secure_module
from crm.motor_simulado import ejecutar_turno_prueba
from whatsapp.models import SesionWhatsApp

logger = logging.getLogger(__name__)


def _clave_estado(sesion_id: int) -> str:
    return f'prueba_flujo_{sesion_id}'


def _obtener_sesion_para_usuario(sesion_enc_id: str, user) -> SesionWhatsApp | None:
    try:
        sesion_id = int(get_decrypt(sesion_enc_id)[1])
    except Exception:
        return None
    from whatsapp.permisos_sesion import ve_todo
    qs = SesionWhatsApp.objects.filter(pk=sesion_id, status=True)
    if not ve_todo(user):
        qs = qs.filter(
            Q(usuario=user) | Q(perfilsesionwhatsapp__usuario=user, perfilsesionwhatsapp__status=True)
        ).distinct()
    return qs.first()


def _resumen_estado(resultado: dict) -> dict:
    estado = resultado.get('estado') or {}
    variables = dict(estado.get('variables') or {})
    return {
        'nodo_actual': resultado.get('nodo_actual'),
        'variables': {k: v for k, v in variables.items() if not str(k).startswith('__')},
        'intentos': estado.get('intentos') or 0,
        'finalizado': bool(estado.get('finalizado')),
        'en_handoff': bool(estado.get('en_handoff')),
        'esperando_depto': bool(variables.get('__esperando_depto')),
    }


@login_required
@secure_module
def probar_chatbot_view(request, sesion_enc_id):
    sesion = _obtener_sesion_para_usuario(sesion_enc_id, request.user)
    if not sesion:
        if request.method == 'POST':
            return JsonResponse({'error': True, 'message': 'No tienes acceso a esta cuenta.'}, status=404)
        return redirect('/crm/departamentos_chatbots/')
    clave = _clave_estado(sesion.id)

    if request.method == 'POST':
        action = request.POST.get('action', 'send')
        if action == 'reset':
            request.session.pop(clave, None)
            return JsonResponse({'error': False})
        if action != 'send':
            return JsonResponse({'error': True, 'message': 'Acción no reconocida.'})
        texto = (request.POST.get('mensaje') or '').strip()
        boton_id = (request.POST.get('boton_id') or '').strip()
        if not texto and not boton_id:
            return JsonResponse({'error': True, 'message': 'Escribe un mensaje antes de enviar.'})
        resultado = ejecutar_turno_prueba(sesion, request.user, texto, request.session.get(clave), boton_id=boton_id)
        request.session[clave] = resultado.get('estado') or {}
        return JsonResponse({
            'error': False,
            'respuestas': resultado.get('respuestas') or [],
            'enviados': resultado.get('enviados') or [],
            'handoff': resultado.get('handoff', False),
            'finalizado': resultado.get('finalizado', False),
            'error_motor': resultado.get('error_motor', ''),
            'traza': {
                'latencia_ms': resultado.get('latencia_ms', 0),
                'estado': _resumen_estado(resultado),
                'timeline': resultado.get('timeline') or [],
            },
        })

    request.session.pop(clave, None)
    data = {
        'titulo': 'Probar el flujo del chatbot',
        'descripcion': f'Cuenta: {sesion.nombre or sesion.numero}',
        'ruta': request.path,
        'sesion': sesion,
    }
    addData(request, data)
    return render(request, 'crm/departamento_chatbots/prueba.html', data)
