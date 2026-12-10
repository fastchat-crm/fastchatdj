"""«Usar para» del modal «Editar clave» (Configurar IA › Claves): una misma clave de un proveedor sirve para General,
Imágenes, Video y Vectorizar, cada una con su modelo.

- General, Imágenes y Video: cada `ApiKeyIA` guarda un solo modelo, así que se reutiliza el mecanismo de «Usar también
  para…» (`crm/view_centro_ia_hermanas.py`): una clave HERMANA global del mismo proveedor, con la misma clave, la misma
  conexión y el modelo elegido (si ya existe una activa con ese modelo y esa clave, se usa esa). Encender la función la
  deja como la clave por defecto de esa función (`claves_defecto.guardar`), solo si `claves_defecto.problema` no pone
  reparos. Apagarla quita la clave por defecto de esa función; no borra ninguna clave.
- Vectorizar: la marca `usar_para_embeddings` de una clave global (`crm.ia_config.resolver_key_embeddings`, paso 4).
  El modelo de embeddings no sale de la clave: la base de conocimiento vectoriza con Gemini y `gemini-embedding-001`
  (`agents_ai/rag/weaviate.py`), así que solo una clave de Gemini sirve y el modelo se muestra fijo.

Solo el administrador de la plataforma, solo claves globales y por el POST con CSRF de `centro_ia_view`. Nada cambia sin
aceptar: `simular_usar_para` devuelve «esto es lo que va a pasar» y una huella de un solo uso en la sesión (10 minutos);
`confirmar_usar_para` la consume y aplica. La clave se copia en el servidor de un registro a otro: nunca viaja al
navegador ni al registro (solo sus 4 últimos caracteres). Documentación: .ai/docs/claves_por_defecto.md.
"""
import secrets
import time

from django.db import transaction
from django.http import JsonResponse
from django.template.loader import render_to_string

from core.funciones import log
from crm import claves_defecto, view_centro_ia_hermanas as hermanas
from seguridad.perfiles import es_administrador_plataforma

ACCIONES = ('simular_usar_para', 'confirmar_usar_para')
CLAVE_SESION = 'usar_para_simulacion'
VIGENCIA_SEG = 600
VECTORIZAR = 'vectorizar'
PROVEEDOR_GEMINI = 2
PROVEEDOR_MAGNIFIC = 10
MODELO_EMBEDDINGS = 'gemini-embedding-001'
FUNCIONES = (
    (claves_defecto.GENERAL, 'General', 'fa-comments'),
    (claves_defecto.IMAGENES, 'Imágenes', 'fa-image'),
    (claves_defecto.VIDEO, 'Video', 'fa-film'),
    (VECTORIZAR, 'Vectorizar', 'fa-cubes'),
)
NOMBRES = {funcion: nombre for funcion, nombre, _icono in FUNCIONES}
TIPO = {claves_defecto.GENERAL: 'chat', claves_defecto.IMAGENES: 'imagenes', claves_defecto.VIDEO: 'video'}
FUNCION_HERMANA = {claves_defecto.GENERAL: 'texto', claves_defecto.IMAGENES: 'imagenes', claves_defecto.VIDEO: 'video'}
PREFIJO_CATALOGO = {2: '[Gemini] ', 3: '[OpenAI] ', 4: '[Claude] ', 5: '[Ollama] ', 6: '[DeepSeek] ',
                    7: '[Huawei MaaS] ', 8: '[Ollama Local] '}
TEXTO_ACTUALES = {PROVEEDOR_GEMINI: [('gemini-3.5-flash-lite', '3.5 Flash Lite — vigente'),
                                     ('gemini-flash-latest', 'Flash (última versión)')]}
RETIRADOS = {'gemini-2.5-flash', 'gemini-1.5-flash', 'gemini-1.5-flash-8b', 'gemini-1.5-pro'}
RETIRADO = ' · ya no disponible para cuentas nuevas'
SIN_MODELOS = {
    claves_defecto.GENERAL: '{p} no tiene modelos de texto en la plataforma.',
    claves_defecto.IMAGENES: '{p} no genera imágenes en la plataforma.',
    claves_defecto.VIDEO: '{p} no genera video en la plataforma.',
}


def _proveedor_del_modelo(modelo):
    if modelo.startswith('magnific-'):
        return PROVEEDOR_MAGNIFIC
    return PROVEEDOR_GEMINI if modelo.startswith('gemini-') else hermanas.PROVEEDOR_MINIMAX


def modelos(clave, funcion):
    """[(modelo, texto)] del proveedor de `clave` que sirven para `funcion`. Texto: los del catálogo que responden chats;
    imágenes y video: los de `claves_defecto.CAPACIDADES_MODELO`; MiniMax: los mismos de «Usar también para…». En
    Gemini van primero los de texto vigentes (`TEXTO_ACTUALES`, aún fuera de las opciones de `ApiKeyIA.modelo`) y los
    retirados para cuentas nuevas llevan el aviso en el texto."""
    from agents_ai.providers import MODELOS_DISPONIBLES
    from agents_ai.providers.capacidades import tipo_de_modelo
    if funcion == VECTORIZAR:
        return [(MODELO_EMBEDDINGS, f'{MODELO_EMBEDDINGS} · fijo')] if clave.proveedor == PROVEEDOR_GEMINI else []
    if clave.proveedor == hermanas.PROVEEDOR_MINIMAX:
        lista = hermanas.modelos_de(FUNCION_HERMANA[funcion])
    elif funcion == claves_defecto.GENERAL:
        prefijo = PREFIJO_CATALOGO.get(clave.proveedor)
        lista = list(TEXTO_ACTUALES.get(clave.proveedor, [])) + [
            (valor, texto.replace(prefijo, '', 1) + (RETIRADO if valor in RETIRADOS else ''))
            for valor, texto in MODELOS_DISPONIBLES
            if prefijo and valor and texto.startswith(prefijo) and tipo_de_modelo(valor) == 'chat']
    else:
        lista = [(modelo, modelo) for modelo, capacidad in claves_defecto.CAPACIDADES_MODELO.items()
                 if TIPO[funcion] in capacidad and _proveedor_del_modelo(modelo) == clave.proveedor]
    actual = (clave.modelo or '').strip()
    if actual and tipo_de_modelo(actual) == TIPO[funcion] and actual not in {valor for valor, _t in lista}:
        lista.append((actual, f'{actual} (actual)'))
    return lista


def _grupo(clave):
    """Las claves globales vivas con la misma clave y el mismo proveedor que `clave` (incluida ella)."""
    from crm.models import ApiKeyIA, huella_clave
    filas = ApiKeyIA.objects.filter(status=True, es_global=True, perfil__isnull=True, proveedor=clave.proveedor,
                                    descripcion_huella=huella_clave(clave.descripcion)).order_by('id')
    return [c for c in filas if c.descripcion == clave.descripcion] or [clave]


def _embeddings_de_la_plataforma():
    """La clave global con la que vectoriza un cliente sin clave propia de embeddings (`resolver_key_embeddings`, paso 4)."""
    from crm.models import PROVEEDORES_CON_EMBEDDINGS, ApiKeyIA
    return (ApiKeyIA.objects.filter(es_global=True, estado=True, status=True, proveedor__in=PROVEEDORES_CON_EMBEDDINGS)
            .order_by('-usar_para_embeddings', '-id').first())


def _sirve(funcion, grupo):
    """La clave del grupo que hoy sirve para `funcion`, o None."""
    if funcion == VECTORIZAR:
        return next((c for c in grupo if c.usar_para_embeddings and c.estado), None)
    elegida = claves_defecto.clave_elegida(funcion)
    return next((c for c in grupo if elegida and c.pk == elegida.pk), None)


def _motivo(clave, funcion, lista):
    from crm.forms import _NOMBRE_PROVEEDOR
    proveedor = _NOMBRE_PROVEEDOR.get(clave.proveedor, clave.get_proveedor_display())
    if not clave.estado:
        return 'La clave está desactivada: actívala para usarla.'
    if funcion == VECTORIZAR:
        return '' if lista else (f'La base de conocimiento vectoriza con Gemini ({MODELO_EMBEDDINGS}): una clave de '
                                 f'{proveedor} no sirve para eso.')
    return '' if lista else SIN_MODELOS[funcion].format(p=proveedor)


def filas(clave):
    """Una fila por función para el modal, sin la clave."""
    grupo = _grupo(clave)
    resultado = []
    for funcion, nombre, icono in FUNCIONES:
        lista = modelos(clave, funcion)
        sirve = _sirve(funcion, grupo)
        hoy = _embeddings_de_la_plataforma() if funcion == VECTORIZAR else claves_defecto.clave_elegida(funcion)
        hermana = next((c for c in grupo if funcion != VECTORIZAR and c.modelo in {v for v, _t in lista}), None)
        elegido = (sirve.modelo if sirve and funcion != VECTORIZAR else None) or (hermana.modelo if hermana else None)
        if elegido is None:
            elegido = clave.modelo if clave.modelo in {v for v, _t in lista} else (lista[0][0] if lista else '')
        motivo = _motivo(clave, funcion, lista)
        resultado.append({
            'funcion': funcion, 'nombre': nombre, 'icono': icono, 'encendida': sirve is not None,
            'sirve': claves_defecto.describir(sirve), 'hoy': None if sirve else claves_defecto.describir(hoy),
            'hoy_misma': bool(sirve is None and hoy and hoy.pk in {c.pk for c in grupo}),
            'modelos': [{'valor': v, 'texto': t} for v, t in lista], 'modelo': elegido, 'motivo': motivo,
            'bloqueada': bool(motivo) and sirve is None, 'fija': funcion == VECTORIZAR})
    return resultado


def contexto(request, key):
    """Datos de «Usar para» para `_form_key.html`: solo al editar una clave global y solo para el administrador."""
    if not (key and key.es_global and key.perfil_id is None and es_administrador_plataforma(request.user)):
        return None
    return {'filas': filas(key)}


def _error(mensaje, estado=200):
    return JsonResponse({'error': True, 'message': mensaje}, status=estado)


def _clave(pk):
    from crm.models import ApiKeyIA
    texto = str(pk or '').strip()
    if not (texto.isascii() and texto.isdigit() and len(texto) <= 18):
        return None
    return ApiKeyIA.objects.filter(pk=int(texto), status=True, es_global=True, perfil__isnull=True).first()


def _alias(origen, funcion):
    base = (origen.alias or origen.get_proveedor_display()).strip()
    for _f, nombre, _i in FUNCIONES:
        if base.endswith(f' · {nombre}'):
            base = base[:-len(f' · {nombre}')]
    sufijo = f' · {NOMBRES[funcion]}'
    return base[:100 - len(sufijo)] + sufijo


def _nueva_hermana(origen, funcion, modelo):
    """`ApiKeyIA` sin guardar con la misma clave y conexión que `origen` y el modelo `modelo`. Se valida como el alta del
    script de registro (`full_clean` sin el modelo, ya filtrado por `modelos()`)."""
    from django.core.exceptions import ValidationError
    from crm.models import ApiKeyIA
    nueva = ApiKeyIA(perfil=None, es_global=True, estado=True, es_default=False, usar_para_embeddings=False,
                     proveedor=origen.proveedor, modelo=modelo, descripcion=origen.descripcion,
                     base_url=origen.base_url or '', usuario=origen.usuario or '', contrasena=origen.contrasena or '',
                     alias=_alias(origen, funcion), tope_periodo='mes')
    try:
        nueva.full_clean(exclude=['modelo', 'webservice_token'])
    except ValidationError as ex:
        raise ValueError(' '.join(ex.messages) or 'Revisa los datos de la clave.') from None
    return nueva


def _validar(pk, funcion, modelo, encender):
    """Plan del cambio: {'clave', 'funcion', 'encender', 'destino' (existente o None), 'nueva' (sin guardar o None),
    'apagar' (claves a desmarcar)}. Lanza `ValueError` con el motivo para el administrador."""
    if funcion not in NOMBRES:
        raise ValueError('Elige una función de la lista.')
    clave = _clave(pk)
    if clave is None:
        raise ValueError('No se encontró esa clave global.')
    grupo = _grupo(clave)
    sirve = _sirve(funcion, grupo)
    plan = {'clave': clave, 'funcion': funcion, 'encender': encender, 'destino': None, 'nueva': None, 'apagar': []}
    if not encender:
        if sirve is None:
            raise ValueError(f'Esta clave no está en uso para {NOMBRES[funcion].lower()}: no hay nada que apagar.')
        plan['apagar'] = [c for c in grupo if c.usar_para_embeddings] if funcion == VECTORIZAR else [sirve]
        return plan
    lista = modelos(clave, funcion)
    motivo = _motivo(clave, funcion, lista)
    if motivo:
        raise ValueError(motivo)
    if funcion == VECTORIZAR:
        if sirve is not None:
            raise ValueError('Esta clave ya vectoriza: no hay nada que cambiar.')
        plan['destino'] = clave
        return plan
    if modelo not in {valor for valor, _t in lista}:
        raise ValueError('Elige un modelo de la lista.')
    existente = hermanas._hermana_existente(clave, modelo)
    if existente is not None:
        if sirve is not None and sirve.pk == existente.pk:
            raise ValueError(f'Esta clave ya se usa para {NOMBRES[funcion].lower()} con {modelo}: no hay nada que '
                             'cambiar.')
        destino = existente
    else:
        destino = _nueva_hermana(clave, funcion, modelo)
    motivo = claves_defecto.problema(destino, funcion)
    if motivo:
        raise ValueError(motivo)
    plan['destino' if existente else 'nueva'] = destino
    return plan


def _foto(plan):
    """Lo que tiene que seguir igual entre simular y confirmar."""
    funcion = plan['funcion']
    if funcion == VECTORIZAR:
        actual = _embeddings_de_la_plataforma()
        return str(actual.pk) if actual else ''
    return claves_defecto.valor_actual(funcion)


def _resumen(plan):
    funcion, destino = plan['funcion'], plan['destino'] or plan['nueva']
    resumen = {'funcion': funcion, 'nombre': NOMBRES[funcion], 'encender': plan['encender'],
               'origen': claves_defecto.describir(plan['clave']), 'modelo': getattr(destino, 'modelo', ''),
               'crea': plan['nueva'] is not None, 'alias': getattr(plan['nueva'], 'alias', ''),
               'ultimos': claves_defecto.ultimos(plan['clave']), 'vectorizar': funcion == VECTORIZAR}
    if funcion == VECTORIZAR:
        resumen.update(antes=claves_defecto.describir(_embeddings_de_la_plataforma()),
                       despues=claves_defecto.describir(destino), modelo=MODELO_EMBEDDINGS)
    else:
        resumen['defecto'] = claves_defecto.simulacion(funcion, '', destino if plan['encender'] else None)
    return resumen


def simular_usar_para(request):
    if not es_administrador_plataforma(request.user):
        return _error('Esta acción es solo del administrador de la plataforma.', 403)
    funcion, modelo = (request.POST.get('funcion') or '').strip(), (request.POST.get('modelo') or '').strip()
    encender = request.POST.get('encender') == '1'
    try:
        plan = _validar(request.POST.get('pk'), funcion, modelo, encender)
    except ValueError as ex:
        return _error(str(ex))
    huella = secrets.token_urlsafe(24)
    request.session[CLAVE_SESION] = {
        'huella': huella, 'pk': plan['clave'].pk, 'funcion': funcion, 'modelo': modelo, 'encender': encender,
        'antes': _foto(plan), 'usuario': request.user.id, 'expira': time.time() + VIGENCIA_SEG}
    nombre = NOMBRES[funcion].lower()
    titulo = f'Usar esta clave para {nombre}' if encender else f'Dejar de usar esta clave para {nombre}'
    return JsonResponse({'error': False, 'huella': huella, 'titulo': titulo,
                         'html': render_to_string('crm/centro_ia/_simulacion_usar_para.html',
                                                  {'resumen': _resumen(plan)})})


def _aplicar(plan):
    """Aplica el plan dentro de una transacción. Devuelve la clave que queda en uso (o la que se apagó)."""
    from crm.models import ApiKeyIA
    funcion = plan['funcion']
    ApiKeyIA.objects.select_for_update().get(pk=plan['clave'].pk)
    if not plan['encender']:
        if funcion == VECTORIZAR:
            ApiKeyIA.objects.filter(pk__in=[c.pk for c in plan['apagar']]).update(usar_para_embeddings=False)
        else:
            claves_defecto.guardar(funcion, '')
        return plan['apagar'][0]
    if funcion == VECTORIZAR:
        destino = plan['destino']
        destino.usar_para_embeddings = True
        destino.save(update_fields=['usar_para_embeddings'])
        return destino
    destino = plan['destino']
    if destino is None:
        destino = hermanas._hermana_existente(plan['clave'], plan['nueva'].modelo) or plan['nueva']
        if destino.pk is None:
            destino.save()
    claves_defecto.guardar(funcion, str(destino.pk))
    return destino


def confirmar_usar_para(request):
    if not es_administrador_plataforma(request.user):
        return _error('Esta acción es solo del administrador de la plataforma.', 403)
    pendiente = request.session.pop(CLAVE_SESION, None) or {}
    huella = (request.POST.get('huella') or '').encode('utf-8')
    if not (huella and secrets.compare_digest(str(pendiente.get('huella', '')).encode('utf-8'), huella)
            and pendiente.get('usuario') == request.user.id):
        return _error('La confirmación no es válida o ya se usó. Vuelve a revisar el cambio.')
    if time.time() > pendiente.get('expira', 0):
        return _error('La revisión venció. Vuelve a revisar el cambio.')
    try:
        plan = _validar(str(pendiente['pk']), pendiente['funcion'], pendiente['modelo'], pendiente['encender'])
    except ValueError as ex:
        return _error(f'{ex} Vuelve a revisar el cambio.')
    if _foto(plan) != pendiente['antes']:
        return _error('La configuración cambió mientras la revisabas. Vuelve a revisar el cambio.')
    creada = plan['nueva'] is not None
    with transaction.atomic():
        destino = _aplicar(plan)
    funcion, nombre = plan['funcion'], NOMBRES[plan['funcion']].lower()
    registro = claves_defecto.describir(destino)['registro']
    if plan['encender']:
        texto = (f'Configurar IA: {"creó la clave hermana" if creada else "usó la clave"} {registro} a partir de '
                 f'#{plan["clave"].pk} para {nombre}')
        mensaje = f'Listo: {registro} se usa para {nombre}.'
    else:
        texto = f'Configurar IA: dejó de usar {registro} para {nombre}'
        mensaje = f'Listo: {registro} ya no se usa para {nombre}.'
    log(texto, request, 'add' if creada else 'change', obj=destino.pk)
    clave = _clave(plan['clave'].pk)
    html = render_to_string('crm/centro_ia/_usar_para.html',
                            {'key': clave, 'usar_para': {'filas': filas(clave)}, 'aviso': mensaje}, request=request)
    return JsonResponse({'error': False, 'message': mensaje, 'html': html})
