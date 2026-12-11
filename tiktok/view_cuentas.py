"""Cuentas TikTok antiguas (pre-registradas a mano para Business Messaging, beta): listado, diagnóstico, pausa y
baja. Ya no se registran cuentas aquí: el único botón, "Conectar TikTok", lleva al inicio de sesión de TikTok
(`/tiktok/oauth/inicio/`, `whatsapp/cuentas_oauth.estado_conexion`). Ver .ai/docs/tiktok_oauth.md."""
from urllib.parse import quote

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import addData, log, paginador, secure_module
from whatsapp.models import SesionWhatsApp
from whatsapp.permisos_sesion import ve_todo


@login_required
@secure_module
def cuentasView(request):
    if request.method == 'POST':
        return _procesar_accion(request)
    from whatsapp.view_cuentas_oauth import al_tablero
    tablero = al_tablero(request, 'tiktok')
    if tablero is not None:
        return tablero

    data = {
        'titulo': 'Sesiones TikTok',
        'descripcion': 'Conecta tu cuenta de TikTok con un clic',
        'ruta': request.path,
    }
    addData(request, data)

    qs = SesionWhatsApp.objects.filter(
        status=True, proveedor='tiktok', config_oauth__isnull=True
    ).select_related('config_tiktok', 'usuario')
    if not ve_todo(request.user):
        qs = qs.filter(usuario=request.user)

    url_vars = ''
    criterio = (request.GET.get('criterio') or '').strip()
    if criterio:
        qs = qs.filter(
            Q(nombre__icontains=criterio)
            | Q(config_tiktok__username__icontains=criterio)
        )
        data['criterio'] = criterio
        url_vars += f'&criterio={quote(criterio)}'

    listado = qs.order_by('nombre')
    data['list_count'] = listado.count()
    data['url_vars'] = url_vars
    paginador(request, listado, 25, data, url_vars)
    from whatsapp.bandeja import rutas_del_usuario
    from whatsapp.cuentas_oauth import estado_conexion
    data['conexion'] = estado_conexion('tiktok', request.user, rutas_del_usuario(request.user))
    return render(request, 'tiktok/cuentas/listado.html', data)


def _sesion_del_usuario(request, pk):
    qs = SesionWhatsApp.objects.filter(pk=pk, status=True, proveedor='tiktok')
    if not ve_todo(request.user):
        qs = qs.filter(usuario=request.user)
    return qs.select_related('config_tiktok').first()


def _procesar_accion(request):
    action = request.POST.get('action')
    try:
        if action == 'diagnostico':
            sesion = _sesion_del_usuario(request, int(request.POST.get('pk', 0)))
            if not sesion:
                return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
            from whatsapp.diagnostico_social import diagnosticar_conexion
            diag = diagnosticar_conexion(sesion)
            return JsonResponse({'error': False, 'diagnostico': diag})

        if action == 'toggle_activo':
            sesion = _sesion_del_usuario(request, int(request.POST.get('pk', 0)))
            if not sesion:
                return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
            sesion.activo = not sesion.activo
            sesion.save()
            estado = 'activada' if sesion.activo else 'suspendida'
            log(f'Cuenta TikTok {estado}', request, 'change', obj=sesion.id)
            return JsonResponse({'error': False, 'message': f'Cuenta {estado}.', 'reload': True})

        if action == 'delete':
            sesion = _sesion_del_usuario(request, int(request.POST.get('pk', 0)))
            if not sesion:
                return JsonResponse({'error': True, 'message': 'Cuenta no encontrada.'})
            sesion.status = False
            sesion.activo = False
            sesion.save()
            log('Cuenta TikTok eliminada', request, 'delete', obj=sesion.id)
            return JsonResponse({'error': False, 'message': 'Cuenta eliminada.'})

    except Exception as ex:
        from whatsapp.cuentas_oauth import enmascarar
        return JsonResponse({'error': True, 'message': f'Error: {enmascarar(ex)}'})

    return JsonResponse({'error': True, 'message': 'Acción no reconocida.'})
