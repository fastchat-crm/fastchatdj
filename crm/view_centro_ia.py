"""Centro de IA — administración centralizada de keys y parámetros.

Reemplaza el ir y venir por el panel de cada agente: acá se define, una sola
vez y para todo el perfil, qué API key vectoriza, cuál es la key por defecto de
cada proveedor y qué valores toman los parámetros de comportamiento que antes
había que repetir agente por agente.

La resolución de la cascada (agente → perfil → plataforma → default de código)
vive en `crm/ia_config.py`; esta vista solo la muestra y la edita.
"""
import logging

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render

from core.funciones import addData, log, secure_module
from crm import (topes_ia, view_centro_ia_claves, view_centro_ia_constructor, view_centro_ia_hermanas,
                 view_centro_ia_precios, view_centro_ia_usar_para, view_centro_ia_uso)
from seguridad.perfiles import es_administrador_plataforma
from crm.ia_config import (
    CAMPOS_HEREDABLES,
    CAMPOS_SOLO_CENTRO,
    configuracion_de_perfil,
    origen_parametros,
    parametros_efectivos,
    resolver_key_embeddings,
    resolver_key_embeddings_str,
)
from crm.models import (
    PROVEEDORES_CON_EMBEDDINGS,
    AgentesIA,
    ApiKeyIA,
    ConfiguracionIA,
    PerfilNegocioIA,
)

logger = logging.getLogger(__name__)

ACCIONES_PRECIOS = ('precios_topes', 'guardar_precio', 'eliminar_precio', 'cargar_precios_base', 'buscar_ambito',
                    'guardar_tope', 'eliminar_tope')

# Pestañas de la pantalla: clave -> (id del panel, icono, rótulo).
PESTANAS = {
    'claves': ('ciaClaves', 'fa fa-key', 'Claves y tokens'),
    'params': ('ciaParams', 'fa fa-sliders', 'Parámetros'),
    'limites': ('ciaLimites', 'fa fa-gauge-high', 'Límites de gasto'),
    'topes': ('ciaTopes', 'fa fa-user-tag', 'Topes por cliente y agente'),
    'vector': ('ciaVector', 'fa fa-cubes', 'Vectorización'),
    'optim': ('ciaOptim', 'fa fa-leaf', 'Optimización'),
    'uso': ('ciaUso', 'fa fa-chart-column', 'Uso y costos'),
    'alertas': ('ciaAlertas', 'fa fa-bell', 'Alertas de consumo'),
    'por_usuario': ('ciaPorUsuario', 'fa fa-user-clock', 'Consumo por usuario'),
    'precios': ('ciaPrecios', 'fa fa-tags', 'Precios y topes'),
    'constructor': ('ciaConstructor', 'fa fa-wand-magic-sparkles', 'Constructor con IA'),
}
PESTANAS_CENTRO = ('claves', 'params', 'limites', 'vector', 'optim', 'uso', 'por_usuario', 'alertas', 'precios')
PESTANAS_SOLO_ADMIN = ('uso', 'por_usuario', 'alertas', 'precios', 'topes', 'constructor')
# Configurar IA (2026-11-27): cada entrada del menú del Administrador (`seguridad/etapas.ENTRADAS_CONFIGURAR_IA`) abre
# esta pantalla con solo sus pestañas, su título y su descripción; /crm/centro-ia/ sigue con todas. Las acciones POST
# son las mismas: la pantalla se envía a sí misma (`request.path`) y el despachador no cambia.
# ruta -> (sección, título, descripción, pestañas en su orden)
SECCIONES = {
    '/crm/centro-ia/claves/': (
        'claves', 'Claves y proveedores',
        'Credenciales y claves por función',
        ('claves', 'vector')),
    '/crm/centro-ia/modelos/': (
        'modelos', 'Modelos y precios', 'El catálogo de modelos con su precio por millón de tokens', ('precios',)),
    '/crm/centro-ia/parametros/': (
        'parametros', 'Parámetros y límites',
        'Cómo responden los agentes y cuánto pueden gastar: topes globales, por clave, por cliente y por agente',
        ('params', 'limites', 'topes', 'constructor')),
    '/crm/centro-ia/uso/': (
        'uso', 'Uso y costos', 'El consumo y el costo de toda la plataforma, las alertas y dónde se va el gasto',
        ('uso', 'por_usuario', 'alertas', 'optim')),
}
CENTRO_COMPLETO = ('', 'Centro de IA', 'Keys, parámetros generales y vectorización de los agentes', PESTANAS_CENTRO)

# Rangos aceptados al guardar los parámetros generales. Mismos límites que el
# form del agente (`crm/forms.py:_CFG_RANGES`) para que no se contradigan.
RANGOS = {
    'faqs_en_prompt':         (0, 50),
    'cfg_faiss_k':            (1, 20),
    'cfg_faiss_fetch_k':      (5, 80),
    'cfg_max_context_chars':  (500, 16000),
    'cfg_max_static_chars':   (500, 10000),
    'cfg_history_turns':      (1, 30),
    'cfg_user_snippet':       (50, 1500),
    'cfg_ai_snippet':         (50, 4000),
    'cfg_max_output_tokens':  (200, 8000),
    'cfg_topic_anchor_chars': (50, 800),
    'cfg_max_static_amplia':  (4000, 20000),
}
RANGOS_FLOAT = {
    'cfg_umbral_distancia': (0.5, 3.0),
}
CAMPOS_BOOL = ('memoria_rag_activa',)


def _parametros_para_form(perfil_id):
    """Lista lista para el template: campo, valor efectivo, label y ayuda.

    Los textos salen del propio modelo (`verbose_name` / `help_text`) para no
    duplicarlos en el HTML y que no se desincronicen con el form del agente.
    """
    valores = parametros_efectivos(perfil_id=perfil_id)
    filas = []
    for campo in CAMPOS_HEREDABLES:
        try:
            f = ConfiguracionIA._meta.get_field(campo)
            label, ayuda = f.verbose_name, f.help_text
        except Exception:
            label, ayuda = campo, ''
        filas.append({
            'campo': campo,
            'valor': valores.get(campo),
            'label': label,
            'ayuda': ayuda,
            'es_bool': campo in CAMPOS_BOOL,
            'solo_centro': campo in CAMPOS_SOLO_CENTRO,
        })
    return filas


def _config_editable(perfil):
    """ConfiguracionIA propia del perfil, creándola si hace falta.

    Se crea con todos los campos en NULL: así el perfil hereda de los Parámetros
    IA de la plataforma hasta que el usuario sobreescriba algo. Crearla con
    valores concretos taparía el nivel de plataforma para siempre.
    """
    config, _ = ConfiguracionIA.objects.get_or_create(perfil=perfil)
    return config


def _resumen_keys(perfil):
    """Keys del perfil con las marcas que necesita la UI.

    `puede_embeddings` mira solo el proveedor —sirve para explicar por qué una
    key de Ollama nunca podrá vectorizar—, pero **no alcanza para ofrecerla**:
    una key desactivada por error de cuota o credencial inválida tampoco puede.
    Para eso está `usable_para_vectorizar`, que es lo que filtra el selector.
    """
    keys = list(ApiKeyIA.objects.filter(perfil=perfil, status=True).select_related('clave_respaldo').order_by('proveedor', '-id'))
    embed = resolver_key_embeddings(perfil.id)
    for k in keys:
        k.puede_embeddings = k.proveedor in PROVEEDORES_CON_EMBEDDINGS
        k.usable_para_vectorizar = k.puede_embeddings and k.estado
        k.es_la_de_embeddings = bool(embed and embed.id == k.id)
        k.tope_usado = topes_ia.consumo_de_clave(k) if k.tope_tokens else 0
        k.tope_pct = min(100, round(k.tope_usado * 100 / k.tope_tokens)) if k.tope_tokens else 0
        k.agotada = bool(k.tope_tokens) and k.tope_usado >= k.tope_tokens
        k.puede_default = not k.es_default and not k.etiqueta_capacidad
    return keys, embed


def _resumen_agentes(perfil, solo_activos=False):
    """Agentes del perfil con el detalle de qué parámetros heredan.

    `solo_activos` deja fuera a los que no tienen ninguna API key activa: no
    pueden responder ni vectorizar, así que ofrecerlos en el selector de
    vectorización solo genera un error garantizado. Es el mismo criterio con el
    que el panel de entrenamiento los marca en rojo.
    """
    agentes = list(AgentesIA.objects.filter(perfil=perfil, status=True).order_by('nombre'))
    salida = []
    for a in agentes:
        a.keys_activas = a.apikey.filter(estado=True, status=True).count()
        if solo_activos and not a.keys_activas:
            continue
        origen = origen_parametros(a)
        propios = [c for c, o in origen.items() if o == 'propio']
        a.params_propios = propios
        a.num_propios = len(propios)
        a.hereda_todo = not propios
        salida.append(a)
    return salida


@login_required
@secure_module
def centro_ia_view(request):
    _seccion, titulo, descripcion, _pestanas = SECCIONES.get(request.path, CENTRO_COMPLETO)
    data = {
        'titulo': titulo,
        'descripcion': descripcion,
        'ruta': request.path,
    }
    addData(request, data)


    perfil, _ = PerfilNegocioIA.objects.get_or_create(usuario=request.user)

    if request.method == 'POST':
        return _procesar_accion(request, perfil)

    config = _config_editable(perfil)
    keys, embed = _resumen_keys(perfil)

    # El perfil hereda de la plataforma mientras no tenga ningún campo propio.
    hereda_todo = all(
        getattr(config, campo, None) is None
        for campo in CAMPOS_HEREDABLES if campo not in CAMPOS_SOLO_CENTRO or hasattr(config, campo)
    )

    data['perfil'] = perfil
    data['config'] = config
    data['hereda_de_plataforma'] = hereda_todo
    data['parametros'] = _parametros_para_form(perfil.id)
    data['keys'] = keys
    data['tarjetas_perfil'] = view_centro_ia_claves.tarjetas_de_perfil(keys)
    data['key_embeddings'] = embed
    data['agentes'] = _resumen_agentes(perfil)
    # En vectorización solo los que pueden trabajar: sin key activa, reindexar
    # falla siempre.
    data['agentes_vectorizables'] = _resumen_agentes(perfil, solo_activos=True)
    data['agentes_sin_key'] = len(data['agentes']) - len(data['agentes_vectorizables'])
    data['proveedores_con_embeddings'] = PROVEEDORES_CON_EMBEDDINGS
    if es_administrador_plataforma(request.user):
        data.update(view_centro_ia_claves.contexto())

    # Parámetros de plataforma (ParametroSistema): el nivel que aplica cuando ni
    # el agente ni el perfil definen un valor propio. Se muestran junto a los del
    # perfil para que la cascada se vea de un vistazo en vez de en dos pantallas.
    from seguridad.models import ParametroSistema
    data['plataforma_comportamiento'] = list(
        ParametroSistema.objects.filter(status=True, grupo='comportamiento_ia').order_by('orden', 'clave')
    )
    data['plataforma_limites'] = list(
        ParametroSistema.objects.filter(status=True, grupo='limites').order_by('orden', 'clave')
    )
    data['es_admin_ia'] = es_administrador_plataforma(request.user)
    data.update(contexto_pestanas(request.path, data['es_admin_ia'], request.GET.get('tab')))
    if 'alertas' in data['pestanas']:
        data.update(view_centro_ia_uso.contexto_alertas())
    if 'constructor' in data['pestanas']:
        data.update(view_centro_ia_constructor.contexto())
    data['keys_con_tope'] = [k for k in keys if k.tope_tokens]
    return render(request, 'crm/centro_ia/index.html', data)


def contexto_pestanas(ruta, es_admin, pedida=None):
    """Sección y pestañas de la pantalla de `ruta` (las de solo administrador, solo si `es_admin`). La activa es la
    `pedida` (?tab=) si está entre ellas; si no, la primera."""
    seccion, _titulo, _descripcion, pestanas = SECCIONES.get(ruta, CENTRO_COMPLETO)
    pestanas = tuple(clave for clave in pestanas if es_admin or clave not in PESTANAS_SOLO_ADMIN)
    return {
        'seccion': seccion, 'pestanas': pestanas,
        'pestanas_menu': [(clave, *PESTANAS[clave]) for clave in pestanas],
        'tab': pedida if pedida in pestanas else (pestanas[0] if pestanas else ''),
    }


def _procesar_accion(request, perfil):
    action = request.POST.get('action')
    try:
        if action == 'guardar_parametros':
            return _guardar_parametros(request, perfil)
        if action == 'guardar_plataforma':
            return _guardar_plataforma(request, ('comportamiento_ia',))
        if action == 'guardar_limites':
            return _guardar_plataforma(request, ('limites',))
        if action == 'marcar_embeddings':
            return _marcar_flag(request, perfil, 'usar_para_embeddings')
        if action == 'marcar_default':
            return _marcar_flag(request, perfil, 'es_default')
        if action == 'revectorizar':
            return _revectorizar(request, perfil)
        if action == 'estado_conocimiento':
            return _estado_conocimiento(request, perfil)
        if action == 'explorar_agente':
            return _explorar_agente(request, perfil)
        if action == 'consultar_agente':
            return _consultar_agente(request, perfil)
        if action == 'guardar_key':
            return _guardar_key(request, perfil)
        if action == 'eliminar_key':
            return _eliminar_key(request, perfil)
        if action == 'probar_key':
            return _probar_key(request, perfil)
        if action == 'probar_video_estado':
            return _probar_video_estado(request, perfil)
        if action == 'probar_todas':
            return _probar_todas(request, perfil)
        if action == 'auditar_consumo':
            return _auditar_consumo(request, perfil)
        if action == 'aplicar_recomendacion':
            return _aplicar_recomendacion(request, perfil)
        if action == 'revisar_prompt':
            return _revisar_prompt(request, perfil)
        if action == 'form_key':
            return _form_key(request, perfil)
        if action in ('uso_costos', 'uso_vivo', 'uso_llamadas', 'traza_consumo'):
            return view_centro_ia_uso.uso_costos(request)
        if action == 'consumo_por_usuario':
            return view_centro_ia_uso.consumo_por_usuario(request)
        if action == 'consumo_por_usuario_vivo':
            return view_centro_ia_uso.consumo_por_usuario_vivo(request)
        if action == 'consumo_por_usuario_csv':
            return view_centro_ia_uso.consumo_por_usuario_csv(request)
        if action == 'guardar_alerta':
            return view_centro_ia_uso.guardar_alerta(request)
        if action in ACCIONES_PRECIOS:
            return view_centro_ia_claves.con_precios_faltantes(
                request, action, getattr(view_centro_ia_precios, action)(request))
        if action in view_centro_ia_claves.ACCIONES:
            return getattr(view_centro_ia_claves, action)(request)
        if action in view_centro_ia_hermanas.ACCIONES:
            return getattr(view_centro_ia_hermanas, action)(request)
        if action in view_centro_ia_constructor.ACCIONES:
            return view_centro_ia_constructor.procesar(request, action)
    except Exception as ex:
        logger.exception('Centro de IA: la acción "%s" falló', action)
        return JsonResponse({'error': True, 'message': f'Error al procesar la solicitud: {ex}'})

    return JsonResponse({'error': True, 'message': 'Acción no reconocida.'})


def _guardar_parametros(request, perfil):
    config = _config_editable(perfil)
    errores = {}
    cambios = []

    for campo in CAMPOS_HEREDABLES:
        if campo in CAMPOS_BOOL:
            setattr(config, campo, request.POST.get(campo) in ('on', 'true', '1', 'True'))
            cambios.append(campo)
            continue

        crudo = (request.POST.get(campo) or '').strip()
        if crudo == '':
            continue

        if campo in RANGOS_FLOAT:
            lo, hi = RANGOS_FLOAT[campo]
            try:
                valor = float(crudo.replace(',', '.'))
            except ValueError:
                errores[campo] = 'Debe ser un número.'
                continue
            if not (lo <= valor <= hi):
                errores[campo] = f'Rango permitido: {lo} a {hi}.'
                continue
        else:
            lo, hi = RANGOS.get(campo, (0, 10 ** 9))
            try:
                valor = int(crudo)
            except ValueError:
                errores[campo] = 'Debe ser un número entero.'
                continue
            if not (lo <= valor <= hi):
                errores[campo] = f'Rango permitido: {lo} a {hi}.'
                continue

        setattr(config, campo, valor)
        cambios.append(campo)

    if errores:
        return JsonResponse({
            'error': True,
            'message': 'Revisa los valores marcados.',
            'form': [errores],
        })

    config.save(request)
    return JsonResponse({
        'error': False,
        'message': 'Parámetros generales guardados. Los agentes que heredan ya usan estos valores.',
        'reload': True,
    })


def _guardar_plataforma(request, grupos):
    """Guarda los `ParametroSistema` de los grupos indicados.

    Filtrar por grupo es lo que impide que un POST de la pestaña de parámetros
    toque los topes de gasto, que viven en otra pestaña.
    """
    from .parametros_base import _guardar as guardar_parametros_sistema
    try:
        guardar_parametros_sistema(request, grupos)
    except ValueError as ex:
        return JsonResponse({'error': True, 'message': str(ex)})
    etiqueta = 'Límites de gasto' if 'limites' in grupos else 'Parámetros de la plataforma'
    log(f'Editó {etiqueta} desde el Centro de IA', request, 'change')
    return JsonResponse({'error': False, 'message': f'{etiqueta} guardados.', 'reload': True})


# ---------------------------------------------------------------------------
# API keys
# ---------------------------------------------------------------------------

CAMPOS_SECRETOS = ('descripcion', 'contrasena')


def _key_del_perfil(request, perfil, con_globales=False):
    """La key `pk` del perfil activo. Con `con_globales`, también una key global de la plataforma (perfil nulo), pero
    solo si quien llama es administrador de la plataforma: un cliente nunca la ve, prueba ni edita."""
    try:
        pk = int(request.POST.get('pk') or 0)
    except (TypeError, ValueError):
        return None
    key = ApiKeyIA.objects.filter(pk=pk, perfil=perfil, status=True).first()
    if key is None and con_globales and pk and es_administrador_plataforma(request.user):
        key = ApiKeyIA.objects.filter(pk=pk, perfil__isnull=True, es_global=True, status=True).first()
    return key


def _es_global(key):
    return bool(key and key.es_global and key.perfil_id is None)


def _form_global(form, key, mostrar_clave=False):
    """Formulario de una key global: el respaldo solo puede ser otra key global."""
    _ocultar_secretos(form, key, mostrar_clave)
    _respaldo_solo_global(form)
    return form


def _ocultar_secretos(form, key, mostrar_clave=False):
    """Al editar una key, un campo secreto vacío conserva el valor actual (`_conservar_secretos`). La contraseña de la
    conexión avanzada no se muestra. La clave API, con `mostrar_clave` (el formulario que se abre para editarla), se
    muestra completa para copiarla (pedido del dueño, 2026-12-10: secretos siempre visibles para quien puede editarla;
    `_key_del_perfil` ya limita a las claves propias y, las globales, al administrador de la plataforma)."""
    from django import forms as dj_forms
    for campo in CAMPOS_SECRETOS:
        actual = form.fields[campo]
        actual.required = False
        if campo == 'descripcion' and mostrar_clave:
            actual.widget.attrs.update({'autocomplete': 'off', 'spellcheck': 'false', 'data-cia-clave-valor': ''})
            actual.help_text = ''
            continue
        attrs = {k: v for k, v in actual.widget.attrs.items() if k != 'data-parsley-required'}
        actual.widget = dj_forms.PasswordInput(render_value=False, attrs={
            **attrs, 'autocomplete': 'new-password', 'placeholder': 'Déjalo vacío para conservar el actual'})
        actual.help_text = 'No se muestra. Vacío: se conserva.'


def _conservar_secretos(post, key):
    datos = post.copy()
    for campo in CAMPOS_SECRETOS:
        if not (datos.get(campo) or '').strip():
            datos[campo] = getattr(key, campo) or ''
    return datos


def _respaldo_solo_global(form):
    respaldo = form.fields['clave_respaldo']
    respaldo.queryset = respaldo.queryset.filter(es_global=True, perfil__isnull=True)


def _global_nueva(request, key):
    """Alta de una key global de la plataforma: solo el administrador de la plataforma, y solo si no es una edición."""
    return key is None and request.POST.get('global') == '1' and es_administrador_plataforma(request.user)


PROVEEDORES_CON_CONEXION = (7,)


def _form_key(request, perfil):
    """HTML del formulario de alta o edición, renderizado bajo demanda."""
    from django.template.loader import get_template
    from .forms import ApiKeyIAForm

    key = _key_del_perfil(request, perfil, con_globales=True) if request.POST.get('pk') else None
    form = ApiKeyIAForm(instance=key, request=request) if key else ApiKeyIAForm(request=request)
    global_nueva = _global_nueva(request, key)
    if _es_global(key):
        _form_global(form, key, mostrar_clave=True)
    elif key:
        _ocultar_secretos(form, key, mostrar_clave=True)
    elif global_nueva:
        _respaldo_solo_global(form)
    avanzada = bool(key and (key.proveedor in PROVEEDORES_CON_CONEXION or key.base_url or key.usuario))
    html = get_template('crm/centro_ia/_form_key.html').render(
        {'form': form, 'key': key, 'request': request, 'global_nueva': global_nueva, 'avanzada_abierta': avanzada,
         'usar_para': view_centro_ia_usar_para.contexto(request, key),
         'proveedores_con_conexion': ','.join(str(p) for p in PROVEEDORES_CON_CONEXION)}, request
    )
    respuesta = JsonResponse({'error': False, 'html': html, 'pk': key.id if key else ''})
    if key:
        from core.funciones import save_log_entry
        from crm.claves_defecto import ultimos
        fin = ultimos(key) or '----'
        save_log_entry(f'Vio la clave completa de la API key IA {key.pk} (termina en …{fin})', request, 'change',
                       obj=key)
        respuesta['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0, private'
        respuesta['Pragma'] = 'no-cache'
    return respuesta


def _guardar_key(request, perfil):
    from .forms import ApiKeyIAForm

    key = _key_del_perfil(request, perfil, con_globales=True) if request.POST.get('pk') else None
    global_ = _es_global(key)
    global_nueva = _global_nueva(request, key)
    datos = _conservar_secretos(request.POST, key) if key else request.POST
    form = ApiKeyIAForm(datos, instance=key, request=request) if key \
        else ApiKeyIAForm(datos, request=request)
    if global_:
        _form_global(form, key)
    elif key:
        _ocultar_secretos(form, key)
    elif global_nueva:
        _respaldo_solo_global(form)
        form.instance.es_global = True

    # El perfil se asigna ANTES de validar: `ApiKeyIA.clean()` lo mira, y el form
    # no expone ese campo. Asignarlo después dejaría la validación mirando una
    # instancia sin dueño. Una key global sigue sin perfil.
    if not (global_ or global_nueva):
        form.instance.perfil = perfil

    if form.is_valid() and global_ and _es_la_de_uso_general(key):
        from agents_ai.providers.capacidades import ModeloDeImagenEnChat, exigir_modelo_de_chat
        try:
            exigir_modelo_de_chat((form.cleaned_data.get('modelo') or '').strip())
        except ModeloDeImagenEnChat:
            form.add_error('modelo', 'Esta es la clave de uso general y responde conversaciones: no puede tener un '
                                     'modelo de imágenes ni de video. Elige otra clave de uso general antes de cambiarlo.')

    if not form.is_valid():
        errores = {campo: ' '.join(str(e) for e in lista) for campo, lista in form.errors.items()}
        return JsonResponse({
            'error': True,
            'message': 'Revisa los campos marcados.',
            'form': [errores],
        })

    guardada = form.save()
    log(f'{"Editó" if key else "Registró"} una API key IA{" global" if global_ or global_nueva else ""}: {guardada}',
        request, 'change' if key else 'add', obj=guardada.id)
    return JsonResponse({
        'error': False,
        'message': f'API key {"actualizada" if key else "registrada"}.',
        'reload': True,
    })


def _es_la_de_uso_general(key):
    """True si `key` es la clave de uso general elegida. Si la lectura falla, se asume que sí (falla cerrado)."""
    from crm import claves_defecto
    try:
        return claves_defecto.id_elegido(claves_defecto.GENERAL) == key.pk
    except Exception:
        logger.exception('Centro de IA: no se pudo leer la clave de uso general')
        return True


def _motivo_para_no_eliminar_global(key):
    """'' si la key global se puede eliminar; si no, el motivo. Si la lectura falla, no se elimina (falla cerrado)."""
    from crm import claves_defecto
    try:
        for funcion, nombre in claves_defecto.NOMBRE_FUNCION.items():
            if claves_defecto.id_elegido(funcion) == key.pk:
                return f'Es {nombre}: primero elige otra en «Qué clave se usa en cada cosa».'
        if ApiKeyIA.objects.filter(clave_respaldo=key, status=True).exists():
            return 'Es el respaldo de otra clave: quítala de ese respaldo antes de eliminarla.'
        if key.agentesia_set.filter(status=True).exists():
            return 'Hay asistentes que la usan: asígnales otra clave antes de eliminarla.'
        if key.configuraciones_que_usan.exists():
            return 'Es la clave de IA del sistema (Configuración del sitio): elige otra allí antes de eliminarla.'
        from django.db.models import Q
        from crm.models import ExpertoMarca
        if ExpertoMarca.objects.filter(Q(apikey=key) | Q(apikey_refina=key), status=True).exists():
            return 'La usan especialistas de Equipos de marca: cámbiales la clave antes de eliminarla.'
    except Exception:
        logger.exception('Centro de IA: no se pudo revisar si la clave global %s se puede eliminar', key.pk)
        return 'No se pudo revisar si la clave está en uso. Intenta de nuevo.'
    return ''


def _eliminar_key(request, perfil):
    key = _key_del_perfil(request, perfil, con_globales=True)
    if not key:
        return JsonResponse({'error': True, 'message': 'No se encontró la API key.'})
    motivo = _motivo_para_no_eliminar_global(key) if _es_global(key) else ''
    if motivo:
        return JsonResponse({'error': True, 'message': motivo})
    # Soft-delete: los registros de consumo la siguen referenciando.
    key.status = False
    key.save(request)
    log(f'Eliminó una API key IA: {key}', request, 'delete', obj=key.id)
    return JsonResponse({'error': False, 'message': 'API key eliminada.', 'reload': True})


def _probar_key(request, perfil):
    """Llama de verdad al proveedor con un prompt mínimo.

    Reutiliza `_probar_apikey_simple` del panel de entrenamiento, que pasa el
    fallo por el clasificador único (`crm/errores_ia.py`): solo una credencial
    rechazada o el cupo agotado cambian el estado de la key; un tiempo de espera
    agotado, un límite de ritmo o un filtro de contenido no la apagan.
    """
    key = _key_del_perfil(request, perfil, con_globales=True)
    if not key:
        return JsonResponse({'error': True, 'message': 'No se encontró la API key.'})
    from crm.claves_defecto import genera_video
    from .view_mientrenamiento import _probar_apikey_simple
    with _permiso_de_prueba(request, key):
        if genera_video(key):
            from crm import prueba_video
            return _respuesta_de_prueba(prueba_video.iniciar(key))
        return _respuesta_de_prueba(_probar_apikey_simple(key))


def _permiso_de_prueba(request, key):
    """«Probar» una clave de la plataforma es del Administrador de la plataforma
    (`ia_disponible.autorizar_administrador`); una clave del cliente sigue con el permiso de su petición."""
    import contextlib
    from crm import ia_disponible
    if ia_disponible.usa_la_plataforma(key):
        return ia_disponible.autorizar_administrador(request.user, request)
    return contextlib.nullcontext()


def _probar_video_estado(request, perfil):
    """Una consulta de la prueba de video en curso de una clave (`prueba_video.estado`): el navegador repite la llamada
    hasta que deja de venir `pendiente`."""
    key = _key_del_perfil(request, perfil, con_globales=True)
    if not key:
        return JsonResponse({'error': True, 'message': 'No se encontró la API key.'})
    from crm import prueba_video
    from crm.claves_defecto import genera_video
    if not genera_video(key):
        return JsonResponse({'error': True, 'message': 'Esta clave no es de video.'})
    with _permiso_de_prueba(request, key):
        return _respuesta_de_prueba(prueba_video.estado(key))


def _respuesta_de_prueba(res):
    return JsonResponse({
        'error': not res.get('ok'),
        'message': res.get('message') or '',
        'estado': res.get('status'),
        'clase': res.get('clase') or '',
        'titulo': res.get('titulo') or '',
        'activo': res.get('activo', True),
        'aviso_costo': bool(res.get('aviso_costo')),
        'modelo': res.get('modelo') or '',
        'prompt': res.get('prompt') or '',
        'respuesta': res.get('respuesta') or '',
        'ms': res.get('ms') or 0,
        'tokens_entrada': res.get('tokens_entrada') or 0,
        'tokens_salida': res.get('tokens_salida') or 0,
        'es_imagen': bool(res.get('es_imagen')),
        'es_video': bool(res.get('es_video')),
        'miniatura': res.get('miniatura') or '',
        'pendiente': bool(res.get('pendiente')),
        'segundos': res.get('segundos') or 0,
        'espera': res.get('espera') or 0,
        'enlace': res.get('enlace') or '',
        'reload': True,
    })


def _agente_del_perfil(request, perfil):
    try:
        pk = int(request.POST.get('agente_id') or 0)
    except (TypeError, ValueError):
        return None
    return AgentesIA.objects.filter(pk=pk, perfil=perfil, status=True).first()


def _estado_conocimiento(request, perfil):
    """Cuánto conocimiento vectorizado tiene cada agente en Weaviate.

    El tenant es **por agente** (`agente_<id>`), no por perfil, así que hay que
    consultar uno por uno. Cada consulta abre y cierra su cliente, por eso esto
    va bajo demanda y no al pintar la página.
    """
    from agents_ai.rag import weaviate as weaviate_rag

    filas = []
    for agente in AgentesIA.objects.filter(perfil=perfil, status=True).order_by('nombre'):
        try:
            total = weaviate_rag.contar(agente.id)
        except Exception as ex:
            logger.debug('No se pudo contar el tenant del agente %s: %s', agente.id, ex)
            total = None
        filas.append({
            'id': agente.id,
            'nombre': agente.nombre,
            'total': total,
            # None = no se pudo consultar (Weaviate caído); 0 = consultado y vacío.
            'sin_memoria': total == 0,
            'error': total is None,
            'tiene_key': agente.apikey.filter(estado=True, status=True).exists(),
        })

    sin_memoria = [f for f in filas if f['sin_memoria']]
    return JsonResponse({
        'error': False,
        'filas': filas,
        'sin_memoria_ids': [f['id'] for f in sin_memoria],
        'message': (f'{len(sin_memoria)} de {len(filas)} agentes no tienen conocimiento vectorizado.'
                    if sin_memoria else
                    f'Los {len(filas)} agentes tienen conocimiento vectorizado.'),
    })


def _explorar_agente(request, perfil):
    """Qué hay dentro del tenant de un agente, agrupado por fuente."""
    from agents_ai.rag import weaviate as weaviate_rag

    agente = _agente_del_perfil(request, perfil)
    if not agente:
        return JsonResponse({'error': True, 'message': 'No se encontró el agente.'})

    try:
        total = weaviate_rag.contar(agente.id)
        fuentes = weaviate_rag.resumen_fuentes(agente.id)
    except Exception as ex:
        logger.exception('No se pudo explorar el tenant del agente %s', agente.id)
        return JsonResponse({'error': True, 'message': f'No se pudo consultar Weaviate: {ex}'})

    return JsonResponse({
        'error': False,
        'agente': agente.nombre,
        'total': total,
        'fuentes': fuentes,
        'message': (f'{total} fragmento(s) en {len(fuentes)} fuente(s).' if total else
                    'Este agente todavía no tiene conocimiento vectorizado.'),
    })


def _consultar_agente(request, perfil):
    """Corre una búsqueda real contra el conocimiento del agente.

    Sirve para ver **qué recupera** el agente ante una pregunta concreta, que es
    lo que después termina en su prompt: si acá no aparece, el agente tampoco lo
    va a saber.
    """
    from agents_ai.rag import weaviate as weaviate_rag

    agente = _agente_del_perfil(request, perfil)
    if not agente:
        return JsonResponse({'error': True, 'message': 'No se encontró el agente.'})

    pregunta = (request.POST.get('pregunta') or '').strip()
    if not pregunta:
        return JsonResponse({'error': True, 'message': 'Escribe una pregunta para consultar.'})

    api_key = resolver_key_embeddings_str(perfil.id)
    if not api_key:
        return JsonResponse({
            'error': True,
            'message': 'No hay ninguna API key que pueda generar embeddings. '
                       'Marca una de Gemini u OpenAI en «Claves y tokens».',
        })

    try:
        k = max(1, min(int(request.POST.get('k') or 5), 20))
    except (TypeError, ValueError):
        k = 5

    # Un agente sin tenant devuelve lista vacía igual que uno que sí tiene
    # contenido pero no matchea. Son cosas distintas y la respuesta tiene que
    # decir cuál es: en el primer caso hay que vectorizar, en el segundo no.
    try:
        total = weaviate_rag.contar(agente.id)
    except Exception:
        total = None
    if total == 0:
        return JsonResponse({
            'error': False,
            'agente': agente.nombre,
            'pregunta': pregunta,
            'fragmentos': [],
            'sin_conocimiento': True,
            'message': 'Este agente no tiene nada vectorizado todavía. '
                       'Seleccionalo arriba y pulsa «Vectorizar seleccionados».',
        })

    try:
        resultados = weaviate_rag.buscar(agente.id, api_key, pregunta, k=k)
    except Exception as ex:
        logger.exception('Consulta a Weaviate falló para el agente %s', agente.id)
        return JsonResponse({'error': True, 'message': f'La consulta falló: {ex}'})

    fragmentos = []
    for r in (resultados or []):
        fragmentos.append({
            'texto': (r.get('content') or '')[:1200],
            'source': r.get('source') or '',
            'categoria': r.get('categoria') or '',
            'distancia': r.get('distancia') if r.get('distancia') is not None else r.get('distance'),
        })

    return JsonResponse({
        'error': False,
        'agente': agente.nombre,
        'pregunta': pregunta,
        'fragmentos': fragmentos,
        'message': (f'{len(fragmentos)} fragmento(s) recuperados.' if fragmentos else
                    f'El agente tiene {total} fragmento(s) indexados, pero ninguno responde a esa '
                    f'pregunta. Le falta ese contenido en el entrenamiento.'),
    })


def resumen_de_pruebas(resultados):
    """Resumen de «Probar todas» con las mismas palabras que la lista: «Activa» o «Con error». Una clave que no
    respondió por un límite de ritmo o un corte pasajero sigue activa; solo una credencial rechazada o el cupo
    agotado la dejan con error. Las keys de imágenes no se prueban en lote (cada prueba es una imagen de pago)."""
    omitidas = sum(1 for r in resultados if r.get('omitida'))
    resultados = [r for r in resultados if not r.get('omitida')]
    nota = ''
    if omitidas:
        nota = (' 1 clave de imágenes no se probó: cada prueba genera una imagen de pago; usa Probar en su fila.'
                if omitidas == 1 else
                f' {omitidas} claves de imágenes no se probaron: cada prueba genera una imagen de pago; usa Probar en '
                f'su fila.')
    return _resumen_sin_omitidas(resultados) + nota


def _resumen_sin_omitidas(resultados):
    total = len(resultados)
    responden = sum(1 for r in resultados if r.get('ok'))
    if not total:
        return 'No se probó ninguna clave.'
    if responden == total:
        return f'{responden} de {total} responden correctamente.'
    con_error = sum(1 for r in resultados if not r.get('ok') and not r.get('activo', True))
    sin_respuesta = total - responden - con_error
    partes = [f'{responden} de {total} responden.']
    if sin_respuesta:
        partes.append(f'{sin_respuesta} no respondió ahora y sigue activa.' if sin_respuesta == 1 else
                      f'{sin_respuesta} no respondieron ahora y siguen activas.')
    if con_error:
        partes.append(f'{con_error} quedó con error.' if con_error == 1 else f'{con_error} quedaron con error.')
    return ' '.join(partes)


def _probar_todas(request, perfil):
    """Prueba todas las keys del perfil, una por una.

    Cada una se reporta por separado: una que falle no interrumpe al resto, que
    es justo el caso de uso —saber de un vistazo cuáles están caídas—.
    """
    from .view_mientrenamiento import _probar_apikey_simple

    keys = (ApiKeyIA.objects
            .filter(perfil=perfil, status=True)
            .exclude(descripcion='')
            .order_by('proveedor', 'id'))
    if not keys:
        return JsonResponse({'error': True, 'message': 'No hay API keys para probar.'})

    resultados = []
    for key in keys:
        try:
            resultados.append(_probar_apikey_simple(key, generar_imagen=False))
        except Exception as ex:
            logger.exception('Centro de IA: falló la prueba de la key %s', key.id)
            resultados.append({
                'id': key.id,
                'alias': key.alias or key.get_proveedor_display(),
                'proveedor': key.get_proveedor_display(),
                'modelo': key.modelo or '(default)',
                'ok': False, 'status': 'error', 'message': str(ex)[:200], 'activo': key.estado,
            })

    ok_count = sum(1 for r in resultados if r.get('ok'))
    fallidas = len(resultados) - ok_count - sum(1 for r in resultados if r.get('omitida'))
    return JsonResponse({
        'error': False,
        'message': resumen_de_pruebas(resultados),
        'resultados': resultados,
        'ok_count': ok_count,
        'fail_count': fallidas,
    })


def _marcar_flag(request, perfil, campo):
    """Marca `usar_para_embeddings` o `es_default` en una key del perfil.

    El modelo desmarca sola a las hermanas del mismo ámbito, así que acá no hay
    que limpiar nada a mano.
    """
    try:
        pk = int(request.POST.get('pk') or 0)
    except (TypeError, ValueError):
        pk = 0
    key = ApiKeyIA.objects.filter(pk=pk, perfil=perfil, status=True).first()
    if not key:
        return JsonResponse({'error': True, 'message': 'No se encontró la API key.'})

    if campo == 'es_default' and key.etiqueta_capacidad:
        return JsonResponse({
            'error': True,
            'message': 'Una clave de imágenes no responde chats: no puede ser la predeterminada. '
                       'La de imágenes se elige en Claves por defecto.',
        })

    if campo == 'usar_para_embeddings' and key.proveedor not in PROVEEDORES_CON_EMBEDDINGS:
        return JsonResponse({
            'error': True,
            'message': f'{key.get_proveedor_display()} no ofrece un modelo de embeddings. '
                       f'Elige una key de Gemini u OpenAI para vectorizar.',
        })

    setattr(key, campo, True)
    key.save(request)

    if campo == 'usar_para_embeddings':
        mensaje = f'Ahora se vectoriza con {key.get_proveedor_display()}.'
    else:
        mensaje = f'{key.get_proveedor_display()} quedó como key por defecto.'
    return JsonResponse({'error': False, 'message': mensaje, 'reload': True})


def _revectorizar(request, perfil):
    """Reindexa el conocimiento de los agentes elegidos con una key concreta.

    Cada agente se reporta por separado: uno que falle no cancela los demás.
    """
    from agents_ai.indexador_conocimiento import reindexar_agente

    ids = [int(x) for x in request.POST.getlist('agentes[]') if str(x).isdigit()]
    if not ids:
        return JsonResponse({'error': True, 'message': 'Elige al menos un agente para vectorizar.'})

    api_key = ''
    key_id = (request.POST.get('apikey_id') or '').strip()
    if key_id.isdigit():
        key = ApiKeyIA.objects.filter(pk=int(key_id), perfil=perfil, status=True).first()
        if not key:
            return JsonResponse({'error': True, 'message': 'No se encontró la API key elegida.'})
        if key.proveedor not in PROVEEDORES_CON_EMBEDDINGS:
            return JsonResponse({
                'error': True,
                'message': f'{key.get_proveedor_display()} no ofrece embeddings. Elige una key de Gemini u OpenAI.',
            })
        # Una key desactivada (cuota agotada, credencial invalida) falla seguro:
        # mejor cortar acá con el motivo que dejar que reviente por cada agente.
        if not key.estado:
            motivo = (key.msgerror or '').strip()
            return JsonResponse({
                'error': True,
                'message': (f'La key de {key.get_proveedor_display()} está desactivada'
                            + (f': {motivo[:200]}' if motivo else '.')
                            + ' Probala desde «Claves y tokens» antes de vectorizar.'),
            })
        api_key = key.descripcion
    elif not resolver_key_embeddings(perfil.id):
        return JsonResponse({
            'error': True,
            'message': 'Este perfil no tiene ninguna API key que pueda vectorizar. '
                       'Marca una key de Gemini u OpenAI como "Usar para vectorizar".',
        })

    agentes = AgentesIA.objects.filter(id__in=ids, perfil=perfil, status=True).order_by('nombre')
    resultados = []
    for agente in agentes:
        try:
            res = reindexar_agente(agente, api_key=api_key)
        except Exception as ex:
            logger.exception('Centro de IA: falló la revectorización del agente %s', agente.id)
            res = {'ok': False, 'error': str(ex)}
        resultados.append({
            'agente': agente.nombre,
            'ok': bool(res.get('ok')),
            'indexados': res.get('indexados', 0),
            'total': res.get('total_tenant', 0),
            'mensaje': res.get('aviso') or res.get('error') or '',
        })

    exitosos = sum(1 for r in resultados if r['ok'])
    fallidos = len(resultados) - exitosos
    if fallidos:
        mensaje = f'{exitosos} agente(s) vectorizado(s), {fallidos} con problemas.'
    else:
        mensaje = f'{exitosos} agente(s) vectorizado(s) correctamente.'

    return JsonResponse({'error': False, 'message': mensaje, 'resultados': resultados})


# ---------------------------------------------------------------------------
# Optimización de consumo
# ---------------------------------------------------------------------------

def _auditar_consumo(request, perfil):
    """Auditoría de gasto de todos los agentes del perfil.

    El análisis es aritmética sobre `ConsumoTokenIA` y la cascada de parámetros:
    no llama al LLM ni gasta un token. Ver `agents_ai/optimizador.py`.
    """
    from agents_ai.optimizador import auditar_perfil

    try:
        dias = max(1, min(365, int(request.POST.get('dias') or 30)))
    except (TypeError, ValueError):
        dias = 30

    informe = auditar_perfil(perfil, dias=dias)

    agentes = []
    for i in informe['informes']:
        agentes.append({
            'id': i['agente'].id,
            'nombre': i['agente'].nombre,
            'llamadas': i['uso']['llamadas'],
            'entrada_promedio': i['uso']['entrada_promedio'],
            'salida_promedio': i['uso']['salida_promedio'],
            'costo_usd': round(i['uso']['costo_usd'], 4),
            'costo_mes_usd': round(i['uso']['costo_mes_usd'], 4),
            'modelo': i['uso']['modelo_principal'],
            'saturacion': i.get('saturacion'),
            'presupuesto_tokens': i['presupuesto']['total_tokens'],
            'piezas': [
                {'etiqueta': x['etiqueta'], 'tokens': x['tokens'], 'porcentaje': x['porcentaje']}
                for x in i['presupuesto']['piezas']
            ],
            'hallazgos': [
                {k: h[k] for k in ('codigo', 'severidad', 'titulo', 'detalle',
                                   'campo', 'actual', 'propuesto', 'aplicable')}
                | {'ahorro_mes_usd': round(h['ahorro_mes_usd'], 4)}
                for h in i['hallazgos']
            ],
        })

    return JsonResponse({
        'error': False,
        'dias': informe['dias'],
        'costo_usd': round(informe['costo_usd'], 4),
        'costo_mes_usd': round(informe['costo_mes_usd'], 4),
        'ahorro_mes_usd': round(informe['ahorro_mes_usd'], 4),
        'total_hallazgos': informe['hallazgos'],
        'agentes': agentes,
    })


def _aplicar_recomendacion(request, perfil):
    """Escribe en el agente un parámetro que la auditoría propuso."""
    from agents_ai.optimizador import aplicar_recomendacion

    agente = _agente_del_perfil(request, perfil)
    if not agente:
        return JsonResponse({'error': True, 'message': 'No se encontró el agente.'})

    campo = (request.POST.get('campo') or '').strip()
    valor = request.POST.get('valor')
    try:
        cambio = aplicar_recomendacion(agente, campo, valor, request)
    except ValueError as ex:
        return JsonResponse({'error': True, 'message': str(ex)})

    log(f'Optimizador de IA: {agente.nombre} — {campo} {cambio["anterior"]} → {cambio["nuevo"]}',
        request, "add")
    return JsonResponse({
        'error': False,
        'message': f'{campo} pasó de {cambio["anterior"]} a {cambio["nuevo"]} en «{agente.nombre}».',
        'anterior': cambio['anterior'],
        'nuevo': cambio['nuevo'],
    })


def _revisar_prompt(request, perfil):
    """Revisión del texto de las instrucciones con el LLM.

    Único punto de la auditoría que consume tokens, por eso es una acción
    separada y explícita en vez de correr sola con el resto.
    """
    from agents_ai.optimizador import revisar_texto_prompt

    agente = _agente_del_perfil(request, perfil)
    if not agente:
        return JsonResponse({'error': True, 'message': 'No se encontró el agente.'})

    resultado = revisar_texto_prompt(agente)
    if not resultado.get('ok'):
        return JsonResponse({'error': True, 'message': resultado.get('mensaje')})

    return JsonResponse({
        'error': False,
        'agente': agente.nombre,
        'sugerencias': resultado.get('sugerencias') or [],
        'mensaje': resultado.get('mensaje') or '',
        'chars_prompt': resultado.get('chars_prompt'),
        'tokens_usados': resultado.get('tokens_usados'),
    })
