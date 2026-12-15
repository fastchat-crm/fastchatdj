"""Acciones de «Claves por defecto» de Configurar IA: la clave de uso general, la de imágenes, la IA de la plataforma de
cada cliente (apagada, solo texto o completa; sin elección, encendida por defecto), el tope mensual por defecto de los
clientes sin tope propio, la reactivación de una clave global en pausa y el aviso «Falta el precio de este modelo» de
Modelos y precios.

Solo las atiende un administrador de la plataforma y llegan por el POST con CSRF de `centro_ia_view`. Nada cambia sin
confirmar: `simular_clave_defecto` devuelve «esto es lo que va a pasar» y una huella de un solo uso guardada en la
sesión (10 minutos); `confirmar_clave_defecto` la consume y aplica lo simulado. Ninguna respuesta ni registro lleva la
clave: solo alias, proveedor, modelo y, en pantalla, sus 4 últimos caracteres. Documentación:
.ai/docs/claves_por_defecto.md.
"""
import json
import logging
import secrets
import time
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Sum
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.utils import timezone

from core.funciones import log
from crm import claves_defecto, ia_disponible, topes_ia, view_centro_ia_hermanas, view_centro_ia_usar_para
from crm.view_centro_ia_usar_para import confirmar_usar_para, simular_usar_para  # noqa: F401
from seguridad.perfiles import es_administrador_plataforma

logger = logging.getLogger(__name__)

ACCIONES = ('simular_clave_defecto', 'confirmar_clave_defecto', 'reactivar_clave_global',
            *view_centro_ia_usar_para.ACCIONES)
CLAVE_SESION = 'claves_defecto_simulacion'
VIGENCIA_SEG = 600
NOMBRES = {**claves_defecto.NOMBRE_FUNCION, **claves_defecto.NOMBRE_TOPE,
           claves_defecto.APROBAR: 'la aprobación para la IA de la plataforma'}
MAX_APROBAR = 200
PROVEEDORES_SIN_PRECIO = (5, 8)
DIAS_SIN_PRECIO = 90
LIMITE_SIN_PRECIO = 20


ICONOS_PROVEEDOR = {2: 'fa-gem', 3: 'fa-circle-nodes', 4: 'fa-feather', 5: 'fa-server', 6: 'fa-water', 7: 'fa-cloud',
                    8: 'fa-server', 9: 'fa-bolt'}
FUNCIONES_PANTALLA = (
    (claves_defecto.GENERAL, 'Uso general', 'fa-comments', 'Chats, redacción, resúmenes y funciones del sistema.'),
    (claves_defecto.IMAGENES, 'Imágenes', 'fa-image', 'Generar imágenes.'),
    (claves_defecto.VIDEO, 'Video', 'fa-film', 'Generar videos.'),
)


def contexto():
    datos = claves_defecto.contexto_pantalla()
    cd = datos['claves_defecto']
    try:
        with transaction.atomic():
            _tarjetas(cd)
    except Exception:
        logger.exception('Configurar IA: no se pudieron calcular los datos de las tarjetas de claves globales')
    cd['funciones'] = _funciones(cd, _hermanas_posibles())
    cd['hermana_opciones'] = view_centro_ia_hermanas.opciones()
    return datos


def _numero(valor):
    return f'{int(valor or 0):,}'.replace(',', '.')


def _usd(valor, decimales):
    texto = f'{valor:.{decimales}f}'.rstrip('0').rstrip('.')
    return texto.replace('.', ',') if texto not in ('', '-0') else '0'


def datos_de_tarjetas(claves):
    """{id: datos de su tarjeta} para una lista de `ApiKeyIA`: capacidad, tope usado, precio por 1.000 tokens, costo
    histórico, asistentes y claves que respalda. Consultas fijas (no una por clave). Nunca la clave."""
    from agents_ai import generacion_video
    from crm import costos_ia, prueba_video
    from crm.models import AgentesIA, ApiKeyIA, ConsumoTokenIA
    ids = [c.pk for c in claves]
    if not ids:
        return {}
    agentes = dict(AgentesIA.objects.filter(status=True, apikey__in=ids).order_by().values_list('apikey')
                   .annotate(n=Count('id', distinct=True)))
    respaldos = dict(ApiKeyIA.objects.filter(status=True, clave_respaldo__in=ids).order_by().values_list('clave_respaldo')
                     .annotate(n=Count('id')))
    costos, tokens = {}, {}
    for fila in ConsumoTokenIA.objects.filter(apikey_id__in=ids).order_by().values('apikey_id', 'modelo').annotate(
            entrada=Sum('tokens_entrada'), salida=Sum('tokens_salida'), total=Sum('tokens_total')):
        clave_id = fila['apikey_id']
        costos[clave_id] = costos.get(clave_id, 0) + costos_ia.costo_usd(fila['modelo'], fila['entrada'] or 0,
                                                                         fila['salida'] or 0)
        tokens[clave_id] = tokens.get(clave_id, 0) + (fila['total'] or 0)
    datos = {}
    for clave in claves:
        imagen = claves_defecto.genera_imagenes(clave)
        video = claves_defecto.genera_video(clave)
        modelo = (clave.modelo or '').strip()
        usado = topes_ia.consumo_de_clave(clave) if clave.tope_tokens else 0
        entrada_1k = costos_ia.costo_usd(modelo, 1000, 0) if modelo and not (imagen or video) else 0
        salida_1k = costos_ia.costo_usd(modelo, 0, 1000) if modelo and not (imagen or video) else 0
        datos[clave.pk] = dict(
            icono='fa-image' if imagen else ('fa-film' if video else ICONOS_PROVEEDOR.get(clave.proveedor, 'fa-key')),
            es_imagen=imagen, es_modelo_video=video,
            cuesta_probar=clave.proveedor in (9, 10) and imagen,
            costo_video=prueba_video.texto_costo(modelo) if clave.proveedor in (9, 10) and video else '',
            segundos_video=generacion_video.segundos_de_prueba(modelo) if video else '',
            proveedor_nombre='Magnific' if clave.proveedor == 10 else ('MiniMax' if clave.proveedor == 9 else clave.get_proveedor_display()),
            prueba_video_soportada=clave.proveedor in (9, 10) and video and generacion_video.soporta_prueba(modelo),
            puede_hermana=view_centro_ia_hermanas.puede_tener_hermanas(clave),
            funcion_hermana=view_centro_ia_hermanas.funcion_de(clave),
            verificada=bool(clave.estado and not clave.msgerror),
            tope=_numero(clave.tope_tokens) if clave.tope_tokens else '', tope_usado=_numero(usado),
            tope_pct=min(100, round(usado * 100 / clave.tope_tokens)) if clave.tope_tokens else 0,
            agotada=bool(clave.tope_tokens) and usado >= clave.tope_tokens,
            tope_periodo=clave.get_tope_periodo_display().lower(),
            precio_entrada=_usd(entrada_1k, 5) if entrada_1k or salida_1k else '',
            precio_salida=_usd(salida_1k, 5) if entrada_1k or salida_1k else '',
            costo=_usd(costos.get(clave.pk, 0), 4), con_costo=costos.get(clave.pk, 0) > 0,
            tokens=_numero(tokens.get(clave.pk, 0)),
            con_consumo=bool(tokens.get(clave.pk)),
            agentes=agentes.get(clave.pk, 0), respaldos=respaldos.get(clave.pk, 0),
        )
    return datos


def _tarjetas(cd):
    """Suma a cada clave global de la pantalla los datos de su tarjeta."""
    from crm.models import ApiKeyIA
    filas = cd['globales']
    datos = datos_de_tarjetas(list(ApiKeyIA.objects.filter(pk__in=[f['id'] for f in filas])))
    for fila in filas:
        if fila['id'] in datos:
            fila.update(datos[fila['id']], clientes=cd.get('clientes_encendidos', 0) if fila['es_general'] else 0)


def tarjetas_de_perfil(keys):
    """Las keys del perfil (ya marcadas por `view_centro_ia._resumen_keys`) con el mismo formato de tarjeta que las de la
    plataforma. A prueba de fallos: si los datos extra fallan, la tarjeta sale con lo básico."""
    try:
        with transaction.atomic():
            datos = datos_de_tarjetas(keys)
    except Exception:
        logger.exception('Centro de IA: no se pudieron calcular los datos de las tarjetas del perfil')
        datos = {}
    tarjetas = []
    for k in keys:
        fila = claves_defecto.describir(k)
        fila.update(activa=k.estado, sin_cupo=False, es_default=k.es_default,
                    es_la_de_embeddings=getattr(k, 'es_la_de_embeddings', False),
                    puede_vectorizar=getattr(k, 'usable_para_vectorizar', False)
                    and not getattr(k, 'es_la_de_embeddings', False),
                    puede_default=getattr(k, 'puede_default', False))
        fila.update(datos.get(k.pk, {}))
        tarjetas.append(fila)
    return tarjetas


def _hermanas_posibles():
    """Las claves que se pueden «usar también para» cada función (`view_centro_ia_hermanas.candidatas`). A prueba de fallos:
    ante cualquier error, ninguna."""
    from crm.models import ApiKeyIA
    try:
        with transaction.atomic():
            globales = list(ApiKeyIA.objects.filter(status=True, estado=True, es_global=True, perfil__isnull=True,
                                                    proveedor=view_centro_ia_hermanas.PROVEEDOR_MINIMAX)
                            .order_by('id')[:claves_defecto.LIMITE_CLAVES])
        return view_centro_ia_hermanas.candidatas(globales)
    except Exception:
        logger.exception('Configurar IA: no se pudieron calcular las claves que se pueden usar también para otra función')
        return {}


def _funciones(cd, hermanas=None):
    """Una fila por función de «Qué clave se usa en cada cosa»: la clave asignada o «Sin clave» (con lo que verán los
    clientes), sus opciones y las claves que se pueden usar también para ella."""
    datos = {
        claves_defecto.GENERAL: (cd.get('general'), cd.get('opciones_general') or [], cd.get('regla_de_siempre'),
                                 cd.get('general_no_sirve')),
        claves_defecto.IMAGENES: (cd.get('imagenes'), cd.get('opciones_imagenes') or [], None,
                                  cd.get('imagenes_no_sirve')),
        claves_defecto.VIDEO: (cd.get('video'), cd.get('opciones_video') or [], None, cd.get('video_no_sirve')),
    }
    filas = []
    for clave, nombre, icono, detalle in FUNCIONES_PANTALLA:
        asignada, opciones, regla, no_sirve = datos[clave]
        verian = '' if asignada or regla else ia_disponible.texto(
            ia_disponible.Estado(ia_disponible.CLAVE_NO_SIRVE if no_sirve else ia_disponible.SIN_CLAVE, clave))
        filas.append({'cambio': clave, 'nombre': nombre, 'icono': icono, 'detalle': detalle, 'asignada': asignada,
                      'opciones': opciones, 'regla': regla, 'no_sirve': no_sirve, 'verian': verian,
                      'hermanas': (hermanas or {}).get(clave, []),
                      'clientes': cd.get('clientes_encendidos', 0) if clave == claves_defecto.GENERAL else 0})
    return filas


def _rechazo():
    return JsonResponse({'error': True, 'message': 'Esta acción es solo del administrador de la plataforma.'}, status=403)


def _error(mensaje):
    return JsonResponse({'error': True, 'message': mensaje})


def _id(valor):
    texto = (valor or '').strip()
    return int(texto) if texto.isascii() and texto.isdigit() and len(texto) <= 18 else None


def _perfil(perfil_id):
    from crm.models import PerfilNegocioIA
    return PerfilNegocioIA.objects.select_related('usuario').filter(pk=perfil_id).first() if perfil_id else None


def _validar(cambio, crudo, perfil_id=None):
    """(clave elegida o None, perfil o None). Lanza `ValueError` con el motivo."""
    from crm.models import ApiKeyIA
    if cambio == claves_defecto.CLIENTE:
        perfil = _perfil(perfil_id)
        if perfil is None:
            raise ValueError('No se encontró ese cliente.')
        if crudo not in claves_defecto.NIVELES:
            raise ValueError('Valor no válido para la IA de la plataforma.')
        return None, perfil
    if cambio == claves_defecto.APROBAR:
        ids = _ids_por_aprobar(crudo)
        if not ids:
            raise ValueError('Elige al menos una cuenta por aprobar.')
        return None, None
    if cambio in claves_defecto.TOPES:
        if not (crudo.isascii() and crudo.isdigit()) or int(crudo) > claves_defecto.TOPE_MAXIMO:
            raise ValueError(claves_defecto.ERROR_TOPE[cambio])
        return None, None
    if cambio not in claves_defecto.FUNCIONES:
        raise ValueError('Cambio no reconocido.')
    if crudo == '':
        return None, None
    pk = _id(crudo)
    if pk is None:
        raise ValueError('Elige una clave de la lista.')
    clave = ApiKeyIA.objects.filter(pk=pk).first()
    motivo = claves_defecto.problema(clave, cambio)
    if motivo:
        raise ValueError(motivo)
    return clave, None


def _ids_por_aprobar(crudo):
    """Los ids pedidos (separados por comas) que son cuentas por aprobar hoy, sin repetir y ordenados."""
    pedidos = {int(t) for t in str(crudo or '').split(',')[:MAX_APROBAR] if t.strip().isascii() and t.strip().isdigit()}
    filas = claves_defecto.clientes_ia().get('filas', [])
    return sorted(f['id'] for f in filas if f['por_aprobar'] and f['id'] in pedidos)


def simular_clave_defecto(request):
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    cambio, crudo = request.POST.get('cambio') or '', (request.POST.get('valor') or '').strip()
    if cambio in claves_defecto.TOPES:
        crudo = ''.join(c for c in crudo if c not in '. ,')
    perfil_id = _id(request.POST.get('perfil'))
    try:
        clave, perfil = _validar(cambio, crudo, perfil_id)
    except ValueError as ex:
        return _error(str(ex))
    antes = claves_defecto.valor_actual(cambio, perfil_id)
    if cambio in claves_defecto.TOPES:
        crudo = str(int(crudo))
    if cambio == claves_defecto.APROBAR:
        crudo = ','.join(str(i) for i in _ids_por_aprobar(crudo))
    if antes == crudo:
        return _error('Ese ya es el valor actual: no hay nada que cambiar.')
    resumen = claves_defecto.simulacion(cambio, _valor(cambio, crudo), clave, perfil)
    huella = secrets.token_urlsafe(24)
    request.session[CLAVE_SESION] = {'huella': huella, 'cambio': cambio, 'valor': crudo, 'antes': antes,
                                     'perfil': perfil_id, 'usuario': request.user.id,
                                     'expira': time.time() + VIGENCIA_SEG}
    return JsonResponse({'error': False, 'titulo': resumen['titulo'], 'huella': huella,
                         'html': render_to_string('crm/centro_ia/_simulacion_clave.html', {'resumen': resumen})})


def _valor(cambio, crudo):
    return [int(i) for i in crudo.split(',') if i] if cambio == claves_defecto.APROBAR else crudo


def _texto(cambio, valor):
    if cambio == claves_defecto.CLIENTE:
        return claves_defecto.NIVELES.get(valor, valor).lower()
    if cambio == claves_defecto.APROBAR:
        return f'las cuentas #{valor.replace(",", ", #")}' if valor else 'ninguna cuenta'
    if cambio in claves_defecto.TOPES:
        return claves_defecto.texto_de_tope(cambio, int(valor) if str(valor).isdigit() else 0)
    if not valor:
        return 'sin elegir'
    from crm.models import ApiKeyIA
    descripcion = claves_defecto.describir(ApiKeyIA.objects.filter(pk=int(valor)).first())
    return descripcion['registro'] if descripcion else f'#{valor}'


def confirmar_clave_defecto(request):
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    pendiente = request.session.pop(CLAVE_SESION, None) or {}
    huella = (request.POST.get('huella') or '').encode('utf-8')
    if not (huella and secrets.compare_digest(str(pendiente.get('huella', '')).encode('utf-8'), huella)
            and pendiente.get('usuario') == request.user.id):
        return _error('La confirmación no es válida o ya se usó. Vuelve a revisar el cambio.')
    if time.time() > pendiente.get('expira', 0):
        return _error('La revisión venció. Vuelve a revisar el cambio.')
    cambio, valor, perfil_id = pendiente['cambio'], pendiente['valor'], pendiente.get('perfil')
    if claves_defecto.valor_actual(cambio, perfil_id) != pendiente['antes']:
        return _error('La configuración cambió mientras la revisabas. Vuelve a revisar el cambio.')
    try:
        _clave, perfil = _validar(cambio, valor, perfil_id)
    except ValueError as ex:
        return _error(f'{ex} Vuelve a revisar el cambio.')
    if cambio == claves_defecto.APROBAR and _ids_por_aprobar(valor) != _valor(cambio, valor):
        return _error('Alguna de esas cuentas ya no está por aprobar. Vuelve a revisar el cambio.')
    claves_defecto.guardar(cambio, _valor(cambio, valor), perfil_id)
    if cambio == claves_defecto.CLIENTE:
        nombre = f'la IA de la plataforma del cliente #{perfil.pk} ({claves_defecto.nombre_cliente(perfil)})'
    else:
        nombre = NOMBRES[cambio]
    log(f'Configurar IA: cambió {nombre} de {_texto(cambio, pendiente["antes"])} a {_texto(cambio, valor)}',
        request, 'change')
    return JsonResponse({'error': False, 'message': f'Listo: se actualizó {nombre}.', 'reload': True})


def reactivar_clave_global(request):
    """Quita la pausa por cupo de una clave global y la vuelve a activar."""
    from crm.models import ApiKeyIA
    if not es_administrador_plataforma(request.user):
        return _rechazo()
    pk = _id(request.POST.get('pk'))
    clave = ApiKeyIA.objects.filter(pk=pk, status=True, es_global=True, perfil__isnull=True).first() if pk else None
    if clave is None:
        return _error('No se encontró esa clave global.')
    topes_ia.reactivar_clave_global(clave)
    log(f'Configurar IA: reactivó la clave global {claves_defecto.describir(clave)["registro"]}', request, 'change')
    return JsonResponse({'error': False, 'message': 'Listo: la clave volvió a estar activa.', 'reload': True})


def modelos_sin_precio():
    """Modelos con consumo en los últimos 90 días, sin fila en Modelos y precios y que hoy cuentan 0 USD sin ser locales ni
    de Ollama (suscripción). Una consulta agregada más la de precios."""
    from crm import costos_ia
    from crm.models import ConsumoTokenIA, PrecioModeloIA
    desde = timezone.now() - timedelta(days=DIAS_SIN_PRECIO)
    with transaction.atomic():
        filas = list(ConsumoTokenIA.objects.filter(fecha__gte=desde).exclude(modelo='')
                     .exclude(apikey__proveedor__in=PROVEEDORES_SIN_PRECIO)
                     .values('modelo').annotate(tokens=Sum('tokens_total')).order_by('-tokens')[:200])
        con_precio = {m.strip().lower() for m in PrecioModeloIA.objects.filter(status=True).values_list('modelo', flat=True)}
    faltan = []
    for fila in filas:
        modelo = (fila['modelo'] or '').strip()
        if (modelo.lower() in con_precio or costos_ia.es_local(modelo)
                or costos_ia.costo_usd(modelo, 1_000_000, 1_000_000) > 0):
            continue
        faltan.append({'modelo': modelo, 'tokens': fila['tokens'] or 0, 'enlace': costos_ia.enlace_precios(modelo)})
    return faltan[:LIMITE_SIN_PRECIO]


def con_precios_faltantes(request, action, respuesta):
    """Antepone el aviso «Falta el precio de este modelo» al HTML de Modelos y precios. A prueba de fallos: ante
    cualquier error devuelve la respuesta tal cual."""
    if action != 'precios_topes' or request.POST.get('parte') == 'topes' or getattr(respuesta, 'status_code', 0) != 200:
        return respuesta
    try:
        datos = json.loads(respuesta.content)
        faltan = modelos_sin_precio() if not datos.get('error') and 'html' in datos else []
        if not faltan:
            return respuesta
        datos['html'] = render_to_string('crm/centro_ia/_precios_faltantes.html', {'faltan': faltan},
                                         request=request) + datos['html']
        return JsonResponse(datos)
    except Exception:
        logger.exception('Configurar IA: no se pudo calcular el aviso de modelos sin precio')
        return respuesta
