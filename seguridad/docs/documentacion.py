"""Documentación de la plataforma (/seguridad/documentacion/).

Se arma con los documentos vivos del repositorio (`seguridad/funciones_documentacion.py`) y la pestaña «Tareas
programadas (cron)», solo del superusuario (`seguridad/funciones_tareas_programadas.py`). Páginas por `?pagina=`.
"""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from core.funciones import addData, secure_module
from seguridad.funciones_documentacion import contexto_pagina


@login_required
@secure_module
def documentacionView(request):
    data = {'titulo': 'Documentación', 'modulo': 'Documentación', 'ruta': request.path}
    addData(request, data)
    plantilla, contexto = contexto_pagina(
        request.GET.get('pagina', ''),
        request.GET.get('q', ''),
        request.user.is_superuser,
        refrescar=request.GET.get('refrescar') == '1',
    )
    data.update(contexto)
    return render(request, plantilla, data)
