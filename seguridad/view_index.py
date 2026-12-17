from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from core.funciones import addData, secure_module
from crm.constructor.puntaje import puntaje_del_inicio
from seguridad.bienvenida import URL_BIENVENIDA, ir_a_bienvenida, pasos_disponibles
from seguridad.funciones_inicio import resumen_del_inicio
from seguridad.guia_inicio import guia_del_inicio
from seguridad.models import *
from seguridad import panel_admin, panel_social
from seguridad.perfiles import ADMINISTRATIVO, perfil_activo
from seguridad.redes_inicio import cuentas_del_inicio, mis_redes_del_inicio, preparar_inicio, tarjeta_conectar_red
from whatsapp.funcionesWhatsappConversacion import conversaciones_por_caducar_por_sesion


@login_required
@secure_module
def index(request):
    data = {
        'titulo': 'Inicio',
        'modulo': 'Menu',
        'ruta': '/',
        'fecha': datetime.now(),
    }
    addData(request, data)
    persona = request.user

    if request.method == 'POST':
        return render(request, 'seguridad/index.html', data)

    # Perfil Administrador (pedido del dueño, 7-dic-2026: "2 panel, uno para perfil administrador y otro para perfil
    # cliente"): el panel de la plataforma (seguridad/panel_admin.py). `perfil_activo` ya validó que el usuario tiene
    # ese perfil; el panel nunca lanza, cada bloque que falla sale sin él.
    if perfil_activo(request) == ADMINISTRATIVO:
        data['panel_admin'] = panel_admin.panel(persona, confi=data.get('confi'), calcular_rutas=True)
        return render(request, 'seguridad/panel_admin/inicio.html', data)

    # Bienvenida de primer ingreso (seguridad/bienvenida.py): el dueño que todavía no la vio va a ella.
    if ir_a_bienvenida(persona, data.get('modulos_permitidos_id')):
        return redirect(URL_BIENVENIDA)

    # Sesiones del equipo y pantallas que el usuario abre, una sola vez para todo el inicio (seguridad/redes_inicio.py).
    # Si la lectura falla, el inicio sale sin lo que depende de ellas.
    inicio = preparar_inicio(persona, data)

    if not persona.es_administrativo():
        # "Mis cuentas": cada cuenta del equipo con su estado y su botón (seguridad/redes_inicio.py).
        data['conectar_red'] = tarjeta_conectar_red(inicio, data.get('confi'))
        data['cuentas'] = cuentas_del_inicio(inicio, data.get('confi'))
        data['mis_redes'] = mis_redes_del_inicio(data['cuentas'], inicio)
        data['PERFIL_EXISTE'] = False
        return render(request, 'seguridad/index.html', data)

    data['PERFIL_EXISTE'] = True
    # Guía "Pon en marcha tu espacio": pasos con su estado real en el equipo, solo los que el
    # usuario puede abrir (seguridad/guia_inicio.py). Si falla, el inicio sale sin ella.
    data['guia'] = guia_del_inicio(inicio, data.get('confi'))
    data['url_bienvenida'] = (URL_BIENVENIDA if data['guia'] and inicio and pasos_disponibles(persona, inicio['permitidas'])
                              else '')
    # Puntaje de configuración (Constructor con IA, lote C0): 0 a 100 y hasta tres próximos pasos hacia pantallas que
    # el usuario puede abrir, solo con datos de su cliente (crm/constructor/puntaje.py); no repite el "Siguiente" de la
    # guía. Si falla, el inicio sale sin él. Se pinta dentro de "Primeros pasos".
    data['puntaje'] = puntaje_del_inicio(inicio, data['guia'])
    # Bienvenida de primer ingreso: se muestra UNA sola vez y se marca vista.
    mostrar_bienvenida = not getattr(persona, 'bienvenida_vista', True)
    if mostrar_bienvenida:
        persona.bienvenida_vista = True
        persona.save(update_fields=['bienvenida_vista'])
    data['mostrar_bienvenida'] = mostrar_bienvenida

    data['publicaciones_atender'] = _publicaciones_atender(persona)
    # Conversaciones a punto de salirse de la ventana de 24 h de Meta (2-3 consultas por cuenta de WhatsApp API).
    alertas_por_caducar = conversaciones_por_caducar_por_sesion(persona, inicio['sesiones']) if inicio else []
    # Panel «A arriba + mosaico de B» (seguridad/panel_social.py): franja de lo urgente, borradores de la IA,
    # publicaciones con sus imágenes, quién escribió, estado de las seis redes y la semana del Planificador.
    from whatsapp.bandeja import rutas_del_usuario
    data['panel'] = panel_social.panel(
        persona, inicio, rutas_del_usuario(persona), data.get('confi'), por_caducar=alertas_por_caducar,
        atender=data['publicaciones_atender'], citas=_citas_proximas(persona), guia=data['guia'])
    # «Resumen» (línea Exducere, 17-dic-2026): cifras, pendientes y próximas publicaciones con lo que ya armó el panel,
    # sin consultas nuevas (seguridad/funciones_inicio.py).
    data['resumen'] = resumen_del_inicio(data['panel'])
    return render(request, 'seguridad/index.html', data)


def _citas_proximas(persona):
    """Citas de agenda en las próximas 24 h. Superusuario en el perfil Administrador (`ve_todo`) o permiso
    crm.puede_ver_citas_all dado a un usuario que no es superusuario (al superusuario `has_perm` le responde que sí
    siempre): todas; el resto, solo las de los recursos que tiene asignados."""
    ahora = timezone.now()
    try:
        from agenda.models import Turno
        from whatsapp.permisos_sesion import ve_todo
        if ve_todo(persona) or (not persona.is_superuser and persona.has_perm('crm.puede_ver_citas_all')):
            turnos_qs = Turno.objects.filter(status=True)
        else:
            turnos_qs = Turno.objects.filter(status=True, recurso__usuario=persona)
        return list(
            turnos_qs.filter(inicio__gte=ahora, inicio__lte=ahora + timedelta(hours=24))
            .exclude(estado__in=['cancelled', 'no_show'])
            .order_by('inicio')[:8]
        )
    except Exception:
        return []


def _publicaciones_atender(usuario):
    """Publicaciones planificadas con error o vencidas para el aviso del Panel (`view_planificador.para_atender`). Si
    algo falla, el Panel sale sin el aviso."""
    from whatsapp import bandeja
    from whatsapp.view_planificador import para_atender
    try:
        return para_atender(usuario, bandeja.rutas_del_usuario(usuario))
    except Exception:
        return None
