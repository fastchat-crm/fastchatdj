"""Pantalla /seguridad/resumen-plataforma/: resumen de la plataforma para el perfil administrativo.

Solo cantidades de lo que hacen los demás; nunca el texto de un mensaje. "Entrar como" lo ve solo un
superusuario y lleva a la suplantación que ya existe (`cambiar-sesion/`). La lógica vive en
`seguridad/resumen_plataforma.py`; el bloque "Puesta en marcha", en `seguridad/puesta_en_marcha.py`.
Documentación: .ai/docs/resumen_plataforma.md.
"""
import logging

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from core.funciones import addData, secure_module
from seguridad import puesta_en_marcha, resumen_plataforma
from seguridad.perfiles import ADMINISTRATIVO, perfil_activo

logger = logging.getLogger(__name__)

TITULO = 'Resumen de la plataforma'
DESCRIPCION = 'Usuarios, cuentas conectadas, datos, errores y estados de toda la plataforma'
PESTANAS = ('resumen', 'usuarios', 'cuentas', 'redes')


def _puesta_en_marcha(request, data):
    """El bloque "Puesta en marcha", solo en el perfil Administrador. Si algo falla, la pantalla sigue sin él."""
    if perfil_activo(request) != ADMINISTRATIVO:
        return None
    try:
        return puesta_en_marcha.calcular(data.get('confi'), data.get('servicios'), bool(request.user.is_superuser))
    except Exception as ex:
        logger.error('resumen_plataforma: falló la puesta en marcha (%s)', type(ex).__name__)
        return None


@login_required
@require_GET
@secure_module
@never_cache
def resumen_plataforma_view(request):
    data = {'titulo': TITULO, 'modulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': resumen_plataforma.URL_PANTALLA}
    addData(request, data)
    data.update(resumen_plataforma.resumen())
    data['puede_suplantar'] = bool(request.user.is_superuser)
    data['puesta_en_marcha'] = _puesta_en_marcha(request, data)
    activa = request.GET.get('pestana', 'resumen')
    data['activa'] = activa if activa in PESTANAS else 'resumen'
    return render(request, 'seguridad/resumen_plataforma/panel.html', data)
