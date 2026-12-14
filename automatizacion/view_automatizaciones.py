"""Automatizaciones — `/automatizacion/`."""
import json
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from core.funciones import addData, log, paginador, secure_module
from crm.funciones_asistente import pestanas_automatizaciones

from .motor import dueno_de_usuario, equipo_del_dueno

from .models import (
    ACCION_ESPERAR,
    ACCION_NOTIFICAR,
    ESTADO_CANCELADA,
    UNIDAD_CHOICES,
    AccionAutomatizacion,
    Automatizacion,
    EjecucionAutomatizacion,
)
from .reglas import ACCION_MOVER_NEGOCIO, ErrorRegla, dueno_y_equipo, encender_plantilla, entero, etapas_de, \
    menus_de, opciones_de_etapa, opciones_de_menu, plantillas_para, probar, probar_plantilla, que_pasara, resumen_paso
from .reglas import ACCIONES as ACCION_CHOICES
from .reglas import CAMPOS as CAMPOS_POR_EVENTO
from .reglas import EVENTOS as EVENTO_CHOICES
from .reglas import OPERADORES as OPERADOR_CHOICES

# Operadores que no llevan valor a comparar: preguntan por presencia.
OPERADORES_SIN_VALOR = ('existe', 'vacio')
POR_PAGINA = 24
EJECUCIONES_POR_PAGINA = 25
PARAMETRO_EJECUCIONES = 'pagina_ejecuciones'


def automatizaciones_visibles(request):
    from whatsapp.permisos_sesion import ve_todo
    qs = Automatizacion.objects.filter(status=True)
    if not ve_todo(request.user):
        qs = qs.filter(usuario=request.user)
    return qs


def _automatizacion(request, pk):
    return automatizaciones_visibles(request).filter(pk=pk).first()


@login_required
@secure_module
def automatizacionesView(request):
    if request.method == 'POST':
        return _procesar_accion(request)
    if request.GET.get('action') == 'reglas_listas':
        # Lote 7: las reglas listas para usar se cargan aparte para no sumar consultas al listado.
        from django.template.loader import render_to_string
        return JsonResponse({'result': True, 'html': render_to_string(
            'automatizacion/_reglas_listas_tarjetas.html', {'plantillas': plantillas_para(request.user.pk)},
            request=request)})

    data = {
        'titulo': 'Automatizaciones',
        'descripcion': 'Menús del chat y reglas que trabajan solas',
        'ruta': request.path,
    }
    addData(request, data)

    pendientes = Q(ejecuciones__estado__in=['pendiente', 'esperando'], ejecuciones__status=True)
    pasos = AccionAutomatizacion.objects.filter(status=True).order_by('orden', 'id')
    consulta = (
        automatizaciones_visibles(request)
        .annotate(pendientes=Count('ejecuciones', filter=pendientes))
        .prefetch_related(Prefetch('acciones', queryset=pasos, to_attr='pasos'))
        .order_by('-activo', 'nombre', 'id')
    )
    pagina_ejecuciones = request.GET.get(PARAMETRO_EJECUCIONES)
    paginador(request, consulta, POR_PAGINA, data,
              '&' + urlencode({PARAMETRO_EJECUCIONES: pagina_ejecuciones}) if pagina_ejecuciones else '')
    automatizaciones = data['listado']
    etiquetas_operador = dict(OPERADOR_CHOICES)
    eventos = dict(EVENTO_CHOICES)
    for a in automatizaciones:
        a.resumen_pasos = ' → '.join(resumen_paso(paso) for paso in a.pasos) or 'Sin acciones'
        # Lote 7: «Esto es lo que pasará» en palabras y el nombre del disparador (también los nuevos).
        a.que_pasara = que_pasara(a, a.pasos)
        a.evento_texto = eventos.get(a.evento, a.evento)
        # Texto legible de las condiciones para mostrarlo en la tarjeta.
        a.condiciones_texto = [
            '{} {} {}'.format(
                c.get('campo', ''),
                etiquetas_operador.get(c.get('operador'), c.get('operador', '')),
                c.get('valor', ''),
            ).strip()
            for c in (a.condiciones or [])
        ]
        a.condiciones_json = json.dumps(a.condiciones or [])

    data['automatizaciones'] = automatizaciones
    # Pestañas de Automatizaciones (lote 1 del Asistente): «Menús del chat» (el lienzo de siempre) y «Reglas».
    data['pestanas'] = pestanas_automatizaciones(request.user, 'reglas')
    data['pestanas_titulo'] = 'Automatizaciones'
    # Lote 7: etapas de los embudos de la organización para el paso «Mover el negocio».
    _dueno, _equipo = dueno_y_equipo(request.user.pk)
    data['etapas_regla'] = opciones_de_etapa(_equipo)
    data['menus_regla'] = opciones_de_menu(_dueno, _equipo)
    data['eventos'] = EVENTO_CHOICES
    data['tipos_accion'] = ACCION_CHOICES
    data['unidades'] = UNIDAD_CHOICES
    data['operadores'] = OPERADOR_CHOICES
    data['operadores_sin_valor'] = list(OPERADORES_SIN_VALOR)
    data['campos_por_evento'] = json.dumps({
        evento: [{'campo': c, 'label': l} for c, l in campos]
        for evento, campos in CAMPOS_POR_EVENTO.items()
    })

    # Objetos personalizados con sus campos, para la acción «crear registro».
    from objetos.view_objetos import objetos_visibles
    data['objetos_custom'] = json.dumps([
        {
            'slug': o.slug,
            'nombre': o.nombre_singular,
            'campos': [
                {'nombre': c.nombre, 'etiqueta': c.etiqueta, 'requerido': c.requerido}
                for c in o.campos_activos()
            ],
        }
        for o in objetos_visibles(request).order_by('nombre_plural')
    ])
    ejecuciones = {}
    paginador(
        request,
        EjecucionAutomatizacion.objects
        .filter(automatizacion__in=automatizaciones_visibles(request), status=True)
        .select_related('automatizacion').order_by('-id'),
        EJECUCIONES_POR_PAGINA, ejecuciones, f'&page={data["page"].number}' if data['listado'] else '',
        parametro=PARAMETRO_EJECUCIONES,
    )
    data['ejecuciones'] = ejecuciones
    return render(request, 'automatizacion/listado.html', data)


def _procesar_accion(request):
    action = request.POST.get('action')
    try:
        with transaction.atomic():
            if action == 'add':
                return _guardar(request)
            if action == 'change':
                return _guardar(request, editar=True)
            if action == 'delete':
                return _borrar(request)
            if action == 'toggle':
                return _toggle(request)
            if action == 'listar_acciones':
                return _listar_acciones(request)
            if action == 'add_accion':
                return _guardar_accion(request)
            if action == 'delete_accion':
                return _borrar_accion(request)
            if action == 'mover_accion':
                return _mover_accion(request)
            if action == 'cancelar_ejecucion':
                return _cancelar_ejecucion(request)
            if action == 'plantilla_encender':
                # Lote 7: enciende una regla lista para usar (la crea con los datos de la organización o la reactiva).
                try:
                    regla = encender_plantilla(request.user, (request.POST.get('clave') or '').strip(), request)
                except ErrorRegla as ex:
                    return JsonResponse({'error': True, 'message': str(ex)})
                log(f'Regla lista encendida: {regla.nombre}', request, 'add', obj=regla.id)
                return JsonResponse({'error': False, 'message': f'«{regla.nombre}» encendida.', 'reload': True})
            if action == 'regla_probar':
                # Lote 7: con un mensaje de ejemplo dice si la regla se activaría y qué haría. No toca nada.
                texto = request.POST.get('texto') or ''
                if request.POST.get('clave'):
                    resultado = probar_plantilla(request.user.pk, request.POST['clave'], texto)
                    if resultado is None:
                        return JsonResponse({'error': True, 'message': 'Esa regla lista ya no existe.'})
                    return JsonResponse({'error': False, **resultado})
                automatizacion = _automatizacion(request, entero(request.POST.get('pk')))
                if not automatizacion:
                    return JsonResponse({'error': True, 'message': 'No se encontró la regla.'})
                return JsonResponse({'error': False, **probar(automatizacion, texto)})
    except Exception as ex:
        return JsonResponse({'error': True, 'message': f'Error al procesar la solicitud: {ex}'})

    return JsonResponse({'error': True, 'message': 'Acción no reconocida.'})


def _leer_condiciones(request):
    """Normaliza las condiciones que manda el armador de la UI.

    Descarta las filas sin campo (el usuario agregó una y la dejó vacía) y las
    que necesitan un valor y no lo tienen — una condición `igual` sin valor
    compararía contra cadena vacía y filtraría todo en silencio.
    """
    crudo = (request.POST.get('condiciones') or '').strip()
    if not crudo:
        return None
    try:
        datos = json.loads(crudo)
    except json.JSONDecodeError:
        return None
    if not isinstance(datos, list):
        return None

    limpias = []
    for c in datos:
        if not isinstance(c, dict):
            continue
        campo = (c.get('campo') or '').strip()
        operador = (c.get('operador') or 'igual').strip()
        valor = c.get('valor')
        valor = '' if valor is None else str(valor).strip()
        if not campo:
            continue
        if operador not in dict(OPERADOR_CHOICES):
            continue
        if operador not in OPERADORES_SIN_VALOR and not valor:
            continue
        limpias.append({'campo': campo, 'operador': operador, 'valor': valor})
    return limpias or None


def _guardar(request, editar=False):
    nombre = (request.POST.get('nombre') or '').strip()
    evento = (request.POST.get('evento') or '').strip()
    descripcion = (request.POST.get('descripcion') or '').strip()

    if not nombre:
        return JsonResponse({'error': True, 'message': 'El nombre es obligatorio.'})
    if evento not in dict(EVENTO_CHOICES):
        return JsonResponse({'error': True, 'message': 'Elige un disparador válido.'})

    if editar:
        automatizacion = _automatizacion(request, int(request.POST.get('pk') or 0))
        if not automatizacion:
            return JsonResponse({'error': True, 'message': 'No se encontró la automatización.'})
    else:
        automatizacion = Automatizacion(usuario=request.user)

    automatizacion.nombre = nombre
    automatizacion.evento = evento
    automatizacion.descripcion = descripcion
    automatizacion.condiciones = _leer_condiciones(request)
    automatizacion.save(request)

    log(f'Automatización {"actualizada" if editar else "creada"}: {nombre}',
        request, 'change' if editar else 'add', obj=automatizacion.id)
    return JsonResponse({
        'error': False,
        'message': 'Automatización guardada. Agregale acciones para que haga algo.',
        'automatizacion_id': automatizacion.id,
        'reload': True,
    })


def _borrar(request):
    automatizacion = _automatizacion(request, int(request.POST.get('pk') or 0))
    if not automatizacion:
        return JsonResponse({'error': True, 'message': 'No se encontró la automatización.'})
    automatizacion.status = False
    automatizacion.save(request)
    return JsonResponse({'error': False, 'message': 'Automatización eliminada.', 'reload': True})


def _toggle(request):
    automatizacion = _automatizacion(request, int(request.POST.get('pk') or 0))
    if not automatizacion:
        return JsonResponse({'error': True, 'message': 'No se encontró la automatización.'})
    automatizacion.activo = not automatizacion.activo
    automatizacion.save(request)
    estado = 'activada' if automatizacion.activo else 'pausada'
    return JsonResponse({'error': False, 'message': f'Automatización {estado}.', 'reload': True})


def _serializar_accion(accion):
    return {
        'id': accion.id,
        'tipo': accion.tipo,
        'tipo_label': dict(ACCION_CHOICES).get(accion.tipo, accion.tipo),
        'resumen': resumen_paso(accion),
        'parametros': accion.parametros or {},
        'orden': accion.orden,
    }


def _listar_acciones(request):
    automatizacion = _automatizacion(request, int(request.POST.get('pk') or 0))
    if not automatizacion:
        return JsonResponse({'error': True, 'message': 'No se encontró la automatización.'})
    return JsonResponse({
        'error': False,
        'nombre': automatizacion.nombre,
        'acciones': [_serializar_accion(a) for a in automatizacion.acciones_activas()],
        'notificables': _notificables(automatizacion),
    })


def _notificables(automatizacion):
    """Destinatarios posibles de «notificar»: el dueño de la automatización y su equipo (los mismos que acepta
    `_guardar_accion`), también cuando un superusuario edita la regla de un cliente."""
    from autenticacion.models import Usuario
    return [
        {'id': u.pk, 'nombre': u.get_full_name() or u.username}
        for u in Usuario.objects.filter(pk__in=_equipo_de(automatizacion), is_active=True)
        .order_by('first_name', 'username')
    ]


def _equipo_de(automatizacion):
    return equipo_del_dueno(dueno_de_usuario(automatizacion.usuario_id))


def _guardar_accion(request):
    automatizacion = _automatizacion(request, int(request.POST.get('automatizacion_id') or 0))
    if not automatizacion:
        return JsonResponse({'error': True, 'message': 'No se encontró la automatización.'})

    tipo = (request.POST.get('tipo') or '').strip()
    if tipo not in dict(ACCION_CHOICES):
        return JsonResponse({'error': True, 'message': 'Elige un tipo de acción válido.'})

    try:
        parametros = json.loads(request.POST.get('parametros') or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': True, 'message': 'No se pudieron leer los parámetros de la acción.'})

    if tipo == ACCION_ESPERAR:
        try:
            cantidad = int(parametros.get('cantidad') or 0)
        except (TypeError, ValueError):
            cantidad = 0
        if cantidad <= 0:
            return JsonResponse({'error': True, 'message': 'La espera tiene que ser mayor a cero.'})

    if tipo == ACCION_MOVER_NEGOCIO:
        equipo = _equipo_de(automatizacion)
        etapas = etapas_de(equipo)
        if not etapas.filter(pk=entero(parametros.get('etapa_id'))).exists():
            return JsonResponse({'error': True, 'message': 'Elige una etapa de tus embudos.'})
        if parametros.get('desde_etapa_id') and not etapas.filter(pk=entero(parametros.get('desde_etapa_id'))).exists():
            return JsonResponse({'error': True, 'message': 'Elige una etapa de origen de tus embudos.'})

    if tipo == 'iniciar_menu' and parametros.get('departamento_id'):
        dueno = dueno_de_usuario(automatizacion.usuario_id)
        if not menus_de(dueno, equipo_del_dueno(dueno)).filter(pk=entero(parametros.get('departamento_id'))).exists():
            return JsonResponse({'error': True, 'message': 'Elige un menú del chat de tu organización.'})

    if tipo == ACCION_NOTIFICAR:
        try:
            destino = int(parametros.get('usuario_id') or 0)
        except (TypeError, ValueError):
            destino = 0
        if destino not in _equipo_de(automatizacion):
            return JsonResponse({'error': True, 'message': 'Elige a una persona de tu equipo para notificar.'})

    ultima = automatizacion.acciones_activas().order_by('-orden').first()
    accion = AccionAutomatizacion(
        automatizacion=automatizacion,
        tipo=tipo,
        parametros=parametros,
        orden=(ultima.orden + 1) if ultima else 0,
    )
    accion.save(request)
    return JsonResponse({'error': False, 'message': 'Acción agregada.'})


def _borrar_accion(request):
    accion = AccionAutomatizacion.objects.filter(
        pk=int(request.POST.get('pk') or 0), status=True,
        automatizacion__in=automatizaciones_visibles(request),
    ).first()
    if not accion:
        return JsonResponse({'error': True, 'message': 'No se encontró la acción.'})
    accion.status = False
    accion.save(request)
    return JsonResponse({'error': False, 'message': 'Acción eliminada.'})


def _mover_accion(request):
    """Sube o baja un paso intercambiándolo con su vecino.

    Se reescriben los dos `orden` en vez de sumar o restar uno: los valores
    pueden tener huecos si se borraron pasos, y un `orden ± 1` los dejaría
    empatados o saltearía posiciones.
    """
    accion = AccionAutomatizacion.objects.filter(
        pk=int(request.POST.get('pk') or 0), status=True,
        automatizacion__in=automatizaciones_visibles(request),
    ).select_related('automatizacion').first()
    if not accion:
        return JsonResponse({'error': True, 'message': 'No se encontró la acción.'})

    direccion = (request.POST.get('direccion') or '').strip()
    if direccion not in ('subir', 'bajar'):
        return JsonResponse({'error': True, 'message': 'Dirección inválida.'})

    pasos = list(accion.automatizacion.acciones_activas())
    try:
        i = next(idx for idx, p in enumerate(pasos) if p.pk == accion.pk)
    except StopIteration:
        return JsonResponse({'error': True, 'message': 'No se encontró la acción en la lista.'})

    j = i - 1 if direccion == 'subir' else i + 1
    if j < 0 or j >= len(pasos):
        return JsonResponse({'error': False, 'message': 'La acción ya está en el extremo.'})

    pasos[i], pasos[j] = pasos[j], pasos[i]
    for posicion, paso in enumerate(pasos):
        if paso.orden != posicion:
            AccionAutomatizacion.objects.filter(pk=paso.pk).update(orden=posicion)

    return JsonResponse({'error': False, 'message': 'Orden actualizado.'})


def _cancelar_ejecucion(request):
    ejecucion = EjecucionAutomatizacion.objects.filter(
        pk=int(request.POST.get('pk') or 0), status=True,
        automatizacion__in=automatizaciones_visibles(request),
    ).first()
    if not ejecucion:
        return JsonResponse({'error': True, 'message': 'No se encontró la ejecución.'})
    ejecucion.estado = ESTADO_CANCELADA
    ejecucion.save(request)
    return JsonResponse({'error': False, 'message': 'Ejecución cancelada.', 'reload': True})
