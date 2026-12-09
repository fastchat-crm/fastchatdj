"""Biblioteca de equipos de marca para el administrador: `/crm/equipos-marca/` (Plataforma › IA de la plataforma).

Lista de bases (`equipos-marca/`, con importar, exportar y borrar) y una base con sus especialistas, identidad, marcas
que la usan e historial para deshacer (`equipos-marca/equipo/?equipo=<id>`). Solo superusuario o administrador de la
plataforma (`PANTALLAS_SOLO_ADMINISTRATIVAS` y `es_administrador_plataforma`). POST (`action`): crear_base, importar,
borrar_base; en la base: guardar_experto, guardar_identidad, publicar y restaurar; todos con CSRF y de vuelta con un
mensaje. Reglas en `crm/equipos_marca.py`. Ver .ai/docs/equipos_marca.md.
"""
import json
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils.text import slugify

from agents_ai.providers import MODELOS_DISPONIBLES
from core.funciones import addData, log, secure_module
from seguridad.perfiles import es_administrador_plataforma

from . import equipos_marca as eq
from . import equipos_marca_motor as motor
from .models import ExpertoMarca

URL_LISTA = '/crm/equipos-marca/'
URL_EQUIPO = '/crm/equipos-marca/equipo/'
PESTANAS = ('expertos', 'identidad', 'marcas', 'historial')
SUBPESTANAS = ('perfil', 'reglas', 'salida', 'ejemplos', 'modelo')
NO_ENCONTRADA = 'No se encontró esa base.'
SOLO_ADMIN = 'Esta pantalla es solo para el administrador de la plataforma.'


def _prohibido(mensaje):
    return JsonResponse({'error': True, 'message': mensaje}, status=403)


def _destino_equipo(base, pestana=None, experto=None, sub=None):
    consulta = {'equipo': base.pk}
    if pestana in PESTANAS:
        consulta['pestana'] = pestana
    if experto and eq.ROL_VALIDO.match(experto):
        consulta['experto'] = experto
    if sub in SUBPESTANAS:
        consulta['sub'] = sub
    return HttpResponseRedirect(f'{URL_EQUIPO}?{urlencode(consulta)}')


def _resumen_base(base):
    base.cantidad_marcas = eq.cantidad_marcas(base)
    base.cantidad_expertos = base.expertos.filter(status=True).count()
    return base


@login_required
@secure_module
def listado_view(request):
    if not es_administrador_plataforma(request.user):
        return _prohibido(SOLO_ADMIN)
    if request.method == 'POST':
        return _post_lista(request)
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    if request.GET.get('exportar'):
        return _exportar(request)
    data = {'titulo': 'Equipos de marca', 'descripcion': 'Bases de especialistas de IA para generar contenido',
            'ruta': request.path, 'bases': [_resumen_base(b) for b in eq.bases()]}
    addData(request, data)
    return render(request, 'crm/equipos_marca/listado.html', data)


def _exportar(request):
    base = eq.base_por_id(request.GET.get('exportar'))
    if base is None:
        messages.error(request, NO_ENCONTRADA)
        return HttpResponseRedirect(URL_LISTA)
    log(f'Exportó la base de equipo "{base.nombre}"', request, 'change', obj=base.pk)
    respuesta = HttpResponse(eq.exportar(base), content_type='application/json; charset=utf-8')
    respuesta['Content-Disposition'] = f'attachment; filename="equipo-{slugify(base.nombre) or base.pk}.json"'
    return respuesta


def _post_lista(request):
    accion = request.POST.get('action')
    try:
        if accion == 'crear_base':
            origen = eq.base_por_id(request.POST.get('copiar_de')) if request.POST.get('copiar_de') else None
            base = eq.copiar_base(origen, request.POST.get('nombre'), request.user)
            log(f'Creó la base de equipo "{base.nombre}"', request, 'add', obj=base.pk)
            messages.success(request, 'Base creada como borrador. Publícala cuando esté lista.')
            return _destino_equipo(base)
        if accion == 'importar':
            archivo = request.FILES.get('archivo')
            if archivo is None:
                raise eq.ErrorEquipo('Elige el archivo exportado de una base.')
            if archivo.size > eq.MAX_BYTES_IMPORTACION:
                raise eq.ErrorEquipo(f'El archivo pesa más de {eq.MAX_BYTES_IMPORTACION // 1024} KB.')
            base = eq.importar(archivo.read(eq.MAX_BYTES_IMPORTACION + 1), request.user, request.POST.get('nombre') or None)
            log(f'Importó la base de equipo "{base.nombre}"', request, 'add', obj=base.pk)
            messages.success(request, 'Base importada como borrador. Las claves de IA no se importan: elígelas en cada especialista.')
            return _destino_equipo(base)
        if accion == 'borrar_base':
            base = eq.base_por_id(request.POST.get('equipo'))
            if base is None:
                raise eq.ErrorEquipo(NO_ENCONTRADA)
            eq.borrar_base(base, request.user)
            log(f'Borró la base de equipo "{base.nombre}"', request, 'del', obj=base.pk)
            messages.success(request, 'Base borrada.')
            return HttpResponseRedirect(URL_LISTA)
        raise eq.ErrorEquipo('Acción no válida.')
    except eq.ErrorEquipo as ex:
        messages.error(request, str(ex))
        return HttpResponseRedirect(URL_LISTA)


def _opciones_clave(claves, elegida_id):
    return [{'id': c.pk, 'texto': eq.etiqueta_clave(c), 'elegida': c.pk == elegida_id} for c in claves]


def _ejemplos_para_formulario(experto):
    ejemplos = [e for e in (experto.ejemplos or []) if isinstance(e, dict)][:eq.MAX_EJEMPLOS]
    filas = [{'n': n, 'entrada': e.get('entrada', ''), 'salida': e.get('salida', '')} for n, e in enumerate(ejemplos)]
    if len(filas) < eq.MAX_EJEMPLOS:
        filas.append({'n': len(filas), 'entrada': '', 'salida': ''})
    return filas


@login_required
@secure_module
def equipo_view(request):
    if not es_administrador_plataforma(request.user):
        return _prohibido(SOLO_ADMIN)
    pk = request.POST.get('equipo') if request.method == 'POST' else request.GET.get('equipo')
    base = eq.base_por_id(pk)
    if base is None:
        messages.error(request, NO_ENCONTRADA)
        return HttpResponseRedirect(URL_LISTA)
    if request.method == 'POST':
        return _post_equipo(request, base)
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    claves = eq.claves_de_plataforma()
    expertos = eq.expertos_de(base)
    for experto in expertos:
        experto.form_ejemplos = _ejemplos_para_formulario(experto)
        experto.opciones_clave = _opciones_clave(claves, experto.apikey_id)
        experto.opciones_respaldo = _opciones_clave(claves, experto.apikey_refina_id)
    activo = request.GET.get('experto') if request.GET.get('experto') in {e.rol for e in expertos} else \
        (expertos[0].rol if expertos else '')
    pestana = request.GET.get('pestana') if request.GET.get('pestana') in PESTANAS else 'expertos'
    sub = request.GET.get('sub') if request.GET.get('sub') in SUBPESTANAS else 'perfil'
    marcas = eq.marcas_de(base)
    data = {
        'titulo': f'Equipo de «{base.nombre}»', 'ruta': request.path, 'base': _resumen_base(base), 'expertos': expertos,
        'descripcion': 'Cada especialista tiene su personalidad, sus límites y su modelo de IA',
        'marcas': marcas, 'revisiones': eq.revisiones_de(base), 'activo': activo, 'pestana': pestana, 'sub': sub,
        'estilos': ExpertoMarca.ESTILOS, 'detalles': ExpertoMarca.DETALLES, 'tipos': ExpertoMarca.TIPOS,
        'modelos': MODELOS_DISPONIBLES, 'sin_claves': not claves,
        'limite_texto': eq.LIMITE_TEXTO, 'limite_instrucciones': eq.LIMITE_INSTRUCCIONES_BASE,
        'limite_ejemplo': eq.LIMITE_EJEMPLO, 'estados': base.ESTADOS, 'max_pedido': motor.MAX_PEDIDO,
    }
    addData(request, data)
    return render(request, 'crm/equipos_marca/equipo.html', data)


def _probar(request, base):
    especialista = next((e for e in eq.especialistas_de(base, None) if e['rol'] == request.POST.get('experto')), None)
    if especialista is None:
        return JsonResponse({'error': True, 'message': 'No se encontró ese especialista.'})
    try:
        motor.exigir_largo_pedido(request.POST.get('pedido'))
        from crm import ia_disponible
        with ia_disponible.autorizar_administrador(request.user, request):
            resultado = motor.pedir(especialista, base, motor.MARCA_DE_EJEMPLO, request.POST.get('pedido'), perfil=None)
    except motor.ErrorMotor as ex:
        return JsonResponse({'error': True, 'message': str(ex)})
    log(f'Probó a {especialista["base"].nombre} de la base "{base.nombre}"', request, 'change', obj=base.pk)
    return JsonResponse({'error': False, 'respuesta': json.dumps(resultado.datos, ensure_ascii=False, indent=1),
                         'modelo': resultado.modelo, 'clave': eq.etiqueta_clave(resultado.clave),
                         'tokens': resultado.tokens_entrada + resultado.tokens_salida})


def _post_equipo(request, base):
    if request.POST.get('action') == 'probar_experto':
        return _probar(request, base)
    accion = request.POST.get('action')
    pestana, rol, sub = request.POST.get('pestana'), request.POST.get('experto'), request.POST.get('sub')
    try:
        if accion == 'guardar_experto':
            experto = base.expertos.filter(status=True, rol=request.POST.get('experto') or '').first()
            if experto is None:
                raise eq.ErrorEquipo('No se encontró ese especialista.')
            eq.guardar_especialista(base, experto, request.POST, request.user)
            log(f'Ajustó a {experto.nombre} en la base "{base.nombre}"', request, 'change', obj=base.pk)
            messages.success(request, f'Cambios de {experto.nombre} guardados: las marcas que usan la base ya los reciben.')
        elif accion == 'guardar_identidad':
            eq.guardar_identidad(base, request.POST, request.user)
            log(f'Cambió la identidad de la base "{base.nombre}"', request, 'change', obj=base.pk)
            messages.success(request, 'Identidad de la base guardada.')
        elif accion == 'publicar':
            eq.publicar_version(base, request.user)
            log(f'Publicó la versión {base.version} de la base "{base.nombre}"', request, 'change', obj=base.pk)
            messages.success(request, f'Versión {base.version} publicada: las marcas verán el aviso de base nueva.')
        elif accion == 'restaurar':
            revision = base.revisiones.filter(status=True, pk=_entero(request.POST.get('revision'))).first()
            if revision is None:
                raise eq.ErrorEquipo('No se encontró ese punto del historial.')
            eq.restaurar(base, revision, request.user)
            log(f'Volvió la base "{base.nombre}" a un punto anterior', request, 'change', obj=base.pk)
            messages.success(request, 'Listo: la base volvió a como estaba antes de ese cambio. Puedes deshacerlo desde el historial.')
        else:
            raise eq.ErrorEquipo('Acción no válida.')
    except eq.ErrorEquipo as ex:
        messages.error(request, str(ex))
    return _destino_equipo(base, pestana, rol, sub)


def _entero(texto):
    texto = str(texto or '').strip()
    return int(texto) if texto.isascii() and texto.isdigit() and len(texto) < 18 else 0
