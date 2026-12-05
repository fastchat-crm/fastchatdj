"""«Usar también para…» de una clave global de MiniMax (Configurar IA › Claves y proveedores): una misma clave de
MiniMax sirve para texto, imágenes y video, pero cada `ApiKeyIA` guarda un solo modelo. En vez de pegar la clave de
nuevo, se crea una clave HERMANA: otro registro global del mismo proveedor, con la misma clave, la misma Base URL y el
modelo de la otra función. No hay migración: es un registro más.

Solo el administrador de la plataforma, solo con claves globales de MiniMax y por el POST con CSRF de `centro_ia_view`.
Nada se crea sin aceptar: `simular_clave_hermana` devuelve «esto es lo que va a pasar» y una huella de un solo uso
guardada en la sesión (10 minutos); `confirmar_clave_hermana` la consume y crea el registro. La clave se copia en el
servidor, de un registro a otro: nunca se descifra para mostrarla ni viaja al navegador (solo sus 4 últimos
caracteres). El formulario de claves (`ApiKeyIAForm`) valida el registro nuevo con las mismas reglas de siempre. Si
se pide, la hermana queda además como la predeterminada de esa función, con la simulación y el guardado de
`crm/claves_defecto.py`. Si ya existe una hermana activa con ese modelo y esa clave, no se duplica.
"""
import hashlib
import logging
import secrets
import time

from django.db import transaction
from django.http import JsonResponse
from django.template.loader import render_to_string

from core.funciones import log
from crm import claves_defecto
from seguridad.perfiles import es_administrador_plataforma

logger = logging.getLogger(__name__)

ACCIONES = ('simular_clave_hermana', 'confirmar_clave_hermana')
CLAVE_SESION = 'clave_hermana_simulacion'
VIGENCIA_SEG = 600
PROVEEDOR_MINIMAX = 9
PREFIJO_ETIQUETA = '[MiniMax] '
FUNCIONES = {
    'texto': {'nombre': 'Texto (chat)', 'corto': 'texto', 'tipo': 'chat', 'defecto': claves_defecto.GENERAL,
              'modelo': 'MiniMax-M2', 'icono': 'fa-comments'},
    'imagenes': {'nombre': 'Imágenes', 'corto': 'imágenes', 'tipo': 'imagenes', 'defecto': claves_defecto.IMAGENES,
                 'modelo': 'image-01', 'icono': 'fa-image'},
    'video': {'nombre': 'Video', 'corto': 'video', 'tipo': 'video', 'defecto': claves_defecto.VIDEO,
              'modelo': 'MiniMax-H3-Lite', 'icono': 'fa-film'},
}
FUNCION_DE_TIPO = {datos['tipo']: funcion for funcion, datos in FUNCIONES.items()}
FUNCION_DE_DEFECTO = {datos['defecto']: funcion for funcion, datos in FUNCIONES.items()}


def funcion_de(clave):
    from agents_ai.providers.capacidades import tipo_de_modelo
    return FUNCION_DE_TIPO[tipo_de_modelo(clave.modelo)]


def puede_tener_hermanas(clave):
    return bool(clave.proveedor == PROVEEDOR_MINIMAX and clave.es_global and clave.perfil_id is None and clave.status
                and clave.estado)


def modelos_de(funcion):
    """[(modelo, texto)] de MiniMax para `funcion`, del catálogo de `agents_ai.providers`. En video, solo los modelos con
    prueba integrada (H3): Hailuo usa otra API."""
    from agents_ai.providers import MODELOS_DISPONIBLES
    from agents_ai.providers.capacidades import tipo_de_modelo
    from agents_ai.providers.minimax import modelo_compatible
    from agents_ai.generacion_video import soporta_prueba
    tipo = FUNCIONES[funcion]['tipo']
    return [(valor, texto.replace(PREFIJO_ETIQUETA, '', 1)) for valor, texto in MODELOS_DISPONIBLES
            if valor and texto.startswith(PREFIJO_ETIQUETA) and modelo_compatible(valor)
            and tipo_de_modelo(valor) == tipo and (tipo != 'video' or soporta_prueba(valor))]


def opciones():
    """Lo que el modal necesita para elegir función y modelo, sin ninguna clave."""
    return {funcion: {'nombre': datos['nombre'],
                      'modelos': [{'valor': valor, 'texto': texto} for valor, texto in modelos_de(funcion)]}
            for funcion, datos in FUNCIONES.items()}


def candidatas(claves):
    """{función de «Qué clave se usa en cada cosa»: [claves que se pueden «usar también para» ella]} a partir de las claves
    globales activas `claves`. Por cada clave de MiniMax (una por cada clave real distinta) que aún no tiene una hermana
    que sirva para la función, una opción con el modelo por defecto de la función. Sin la clave: solo sus 4 últimos."""
    por_secreto = {}
    for clave in sorted(claves, key=lambda c: c.pk):
        if puede_tener_hermanas(clave):
            por_secreto.setdefault(clave.descripcion, []).append(clave)
    resultado = {datos['defecto']: [] for datos in FUNCIONES.values()}
    for grupo in por_secreto.values():
        for funcion, datos in FUNCIONES.items():
            if any(not claves_defecto.problema(c, datos['defecto']) for c in grupo):
                continue
            origen = grupo[0]
            resultado[datos['defecto']].append({
                'pk': origen.pk, 'funcion': funcion, 'modelo': datos['modelo'],
                'etiqueta': f'Usar también para {datos["corto"]} · {origen.alias or origen.get_proveedor_display()}'
                            + (f' · …{claves_defecto.ultimos(origen)}' if claves_defecto.ultimos(origen) else '')})
    return resultado


def _costo_de_video(modelo):
    from agents_ai import generacion_video

    def texto(valor):
        return f'{valor:.2f}'.replace('.', ',')
    return {'segundo': texto(generacion_video.costo_estimado_usd(modelo, 1)),
            'clip': texto(generacion_video.costo_estimado_usd(modelo)), 'duracion': generacion_video.DURACION_PRUEBA}


def _rechazo():
    return JsonResponse({'error': True, 'message': 'Esta acción es solo del administrador de la plataforma.'},
                        status=403)


def _error(mensaje):
    return JsonResponse({'error': True, 'message': mensaje})


def _huella_secreto(clave):
    return hashlib.sha256((clave.descripcion or '').encode('utf-8')).hexdigest()


def _origen(pk):
    from crm.models import ApiKeyIA
    texto = (pk or '').strip()
    if not (texto.isascii() and texto.isdigit() and len(texto) <= 18):
        return None
    return ApiKeyIA.objects.filter(pk=int(texto), status=True, es_global=True, perfil__isnull=True,
                                   proveedor=PROVEEDOR_MINIMAX).first()


def _hermana_existente(origen, modelo):
    """La clave se guarda cifrada: se busca por su huella y se confirma comparando el texto en claro."""
    from crm.models import ApiKeyIA, huella_clave
    filas = ApiKeyIA.objects.filter(status=True, estado=True, es_global=True, perfil__isnull=True,
                                    proveedor=origen.proveedor, modelo=modelo,
                                    descripcion_huella=huella_clave(origen.descripcion)).order_by('id')
    return next((c for c in filas if c.descripcion == origen.descripcion), None)


def _alias(origen, funcion):
    base = (origen.alias or origen.get_proveedor_display()).strip()
    sufijo = f' · {FUNCIONES[funcion]["nombre"]}'
    return base[:100 - len(sufijo)] + sufijo


def _formulario(request, origen, funcion, modelo):
    """`ApiKeyIAForm` con los datos de la hermana: el mismo formulario y las mismas reglas que el alta a mano."""
    from crm.forms import ApiKeyIAForm
    from crm.view_centro_ia import _respaldo_solo_global
    datos = {'alias': _alias(origen, funcion), 'proveedor': str(origen.proveedor), 'modelo': modelo,
             'descripcion': origen.descripcion, 'base_url': origen.base_url or '', 'usuario': origen.usuario or '',
             'contrasena': origen.contrasena or '', 'estado': 'on', 'tope_tokens': '', 'tope_periodo': 'mes',
             'clave_respaldo': ''}
    form = ApiKeyIAForm(datos, request=request)
    _respaldo_solo_global(form)
    form.instance.es_global = True
    return form


def _primer_error(form):
    for lista in form.errors.values():
        for mensaje in lista:
            return str(mensaje)
    return 'Revisa los datos de la clave.'


def _validar(request, pk, funcion, modelo, usar):
    """(origen, formulario válido o None, hermana que ya existe o None). Si la hermana ya existe y se pide dejarla como
    predeterminada, no hay formulario: solo se marca. Lanza `ValueError` con el motivo para el administrador."""
    if funcion not in FUNCIONES:
        raise ValueError('Elige para qué función quieres usar la clave.')
    origen = _origen(pk)
    if origen is None:
        raise ValueError('No se encontró esa clave global de MiniMax.')
    if not origen.estado:
        raise ValueError('La clave de origen está desactivada: reactívala antes de usarla para otra función.')
    if modelo not in {valor for valor, _texto in modelos_de(funcion)}:
        raise ValueError('Elige un modelo de la lista.')
    defecto = FUNCIONES[funcion]['defecto']
    existente = _hermana_existente(origen, modelo)
    if existente is not None:
        if not usar:
            raise ValueError(f'Ya existe una clave activa con esa misma clave y el modelo {modelo} '
                             f'(#{existente.pk}): no hace falta crear otra.')
        motivo = claves_defecto.problema(existente, defecto)
        if motivo:
            raise ValueError(motivo)
        if claves_defecto.valor_actual(defecto) == str(existente.pk):
            raise ValueError(f'Esa clave ya es {claves_defecto.NOMBRE_FUNCION[defecto]}: no hay nada que cambiar.')
        return origen, None, existente
    form = _formulario(request, origen, funcion, modelo)
    if not form.is_valid():
        raise ValueError(_primer_error(form))
    if usar:
        motivo = claves_defecto.problema(form.instance, defecto)
        if motivo:
            raise ValueError(motivo)
    return origen, form, None


def simular_clave_hermana(request):
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    pk, funcion = request.POST.get('pk') or '', (request.POST.get('funcion') or '').strip()
    modelo, usar = (request.POST.get('modelo') or '').strip(), request.POST.get('usar') == '1'
    try:
        origen, form, existente = _validar(request, pk, funcion, modelo, usar)
    except ValueError as ex:
        return _error(str(ex))
    defecto = FUNCIONES[funcion]['defecto']
    antes = claves_defecto.valor_actual(defecto)
    destino = existente or form.instance
    resumen = {
        'origen': claves_defecto.describir(origen), 'modelo': modelo, 'alias': destino.alias,
        'existente': claves_defecto.describir(existente), 'funcion': FUNCIONES[funcion]['nombre'],
        'ultimos': claves_defecto.ultimos(origen), 'base_url': origen.base_url or '', 'usar': usar,
        'defecto': claves_defecto.simulacion(defecto, '', destino) if usar else None,
        'costo': _costo_de_video(modelo) if funcion == 'video' else None,
    }
    huella = secrets.token_urlsafe(24)
    request.session[CLAVE_SESION] = {
        'huella': huella, 'pk': origen.pk, 'funcion': funcion, 'modelo': modelo, 'usar': usar, 'antes': antes,
        'existente': existente.pk if existente else 0,
        'secreto': _huella_secreto(origen), 'usuario': request.user.id, 'expira': time.time() + VIGENCIA_SEG}
    nombre = FUNCIONES[funcion]['corto']
    if existente:
        titulo, boton = f'Dejar como predeterminada para {nombre}', 'Aceptar y dejarla'
    elif usar:
        titulo, boton = f'Usar también para {nombre} y dejarla como predeterminada', 'Aceptar y crear'
    else:
        titulo, boton = f'Usar también para {FUNCIONES[funcion]["nombre"].lower()}', 'Aceptar y crear'
    return JsonResponse({
        'error': False, 'huella': huella, 'titulo': titulo, 'boton': boton,
        'html': render_to_string('crm/centro_ia/_simulacion_hermana.html', {'resumen': resumen})})


def confirmar_clave_hermana(request):
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    pendiente = request.session.pop(CLAVE_SESION, None) or {}
    huella = (request.POST.get('huella') or '').encode('utf-8')
    if not (huella and secrets.compare_digest(str(pendiente.get('huella', '')).encode('utf-8'), huella)
            and pendiente.get('usuario') == request.user.id):
        return _error('La confirmación no es válida o ya se usó. Vuelve a revisar el cambio.')
    if time.time() > pendiente.get('expira', 0):
        return _error('La revisión venció. Vuelve a revisar el cambio.')
    funcion, modelo, usar = pendiente['funcion'], pendiente['modelo'], pendiente['usar']
    defecto = FUNCIONES[funcion]['defecto']
    try:
        origen, form, existente = _validar(request, str(pendiente['pk']), funcion, modelo, usar)
    except ValueError as ex:
        return _error(f'{ex} Vuelve a revisar el cambio.')
    if (_huella_secreto(origen) != pendiente['secreto'] or (existente.pk if existente else 0) != pendiente['existente']
            or (usar and claves_defecto.valor_actual(defecto) != pendiente['antes'])):
        return _error('La configuración cambió mientras la revisabas. Vuelve a revisar el cambio.')
    with transaction.atomic():
        from crm.models import ApiKeyIA
        ApiKeyIA.objects.select_for_update().get(pk=origen.pk)
        existente = _hermana_existente(origen, modelo)
        creada = existente is None
        if creada:
            if form is None:
                return _error('La configuración cambió mientras la revisabas. Vuelve a revisar el cambio.')
            destino = form.save()
        elif not usar:
            return _error(f'Ya existe una clave activa con esa misma clave y el modelo {modelo} (#{existente.pk}): '
                          'no hace falta crear otra.')
        else:
            destino = existente
            motivo = claves_defecto.problema(destino, defecto)
            if motivo:
                return _error(f'{motivo} Vuelve a revisar el cambio.')
        if usar:
            claves_defecto.guardar(defecto, str(destino.pk))
    registro = claves_defecto.describir(destino)['registro']
    nombre = FUNCIONES[funcion]['nombre'].lower()
    log(f'Configurar IA: {"creó la clave hermana" if creada else "usó la clave hermana existente"} {registro} a partir de '
        f'#{origen.pk} para {nombre}' + (f' y la dejó como {claves_defecto.NOMBRE_FUNCION[defecto]}' if usar else ''),
        request, 'add' if creada else 'change', obj=destino.pk)
    return JsonResponse({'error': False, 'reload': True,
                         'message': f'Listo: {"se creó" if creada else "ya existía"} {registro}' + (
                             f' y quedó como {claves_defecto.NOMBRE_FUNCION[defecto]}.' if usar else '.')})
