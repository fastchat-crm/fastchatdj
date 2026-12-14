import json
import os
import sys
import time
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction, models
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.contrib import messages
from django.template.loader import get_template

from core.custom_forms import FormError
from crm.funciones_asistente import (ACCIONES_SOLO_ADMINISTRADOR, MENSAJE_SOLO_ADMINISTRADOR, NOMBRE_MODO,
                                     ajustar_formulario_asistente, aplicar_canales, borrador_asistente,
                                     cambios_de_canales, canales_y_modo, filas_de_canales, leer_pedidos,
                                     que_pasara_canales,
                                     crear_asistente, normalizar_borrador, pestanas_asistente, que_pasara)
from seguridad.perfiles import ADMINISTRATIVO
from crm.lagunas_asistente import (descartar as descartar_laguna, lagunas_de, opciones_de_fuente,
                                   que_pasara as que_pasara_laguna, responder as responder_laguna)
from crm.acciones_asistente import (acciones_de, guardar_accion, herramientas_http_de,
                                    presentar as presentar_accion, probar as probar_accion,
                                    puede_cambiar as puede_cambiar_accion, sistemas_para_acciones, tipos_disponibles)
from crm.forms import PerfilNegocioIAForm, ProductoIAForm, ServicioIAForm, RespuestaEntrenadaIAForm, IndustriaForm, \
    ActividadEconomicaForm, AgentesIAForm, ApiKeyIAForm, claves_asignables
from crm.models import PerfilNegocioIA, ProductoIA, ServicioIA, RespuestaEntrenadaIA, Industria, ActividadEconomica, \
    AgentesIA, DetalleAgentesAI, ApiKeyIA, ReglaFinConversacion, AccionFinConversacion, ConsumoTokenIA, \
    AlertaConsumoIA, AuditoriaAgenteIA
from core.funciones import addData, secure_module, log, get_encrypt, paginador
from seguridad.redireccion import url_interna


_DEFAULT_MODEL_BY_PROVIDER = {
    2: 'gemini-2.5-flash',
    3: 'gpt-4o-mini',
    4: 'claude-haiku-4-5-20251001',
    5: 'gpt-oss:20b',
    6: 'deepseek-chat',
    7: 'DeepSeek-V3',
    8: 'llama3.1',
    9: 'MiniMax-M2',
    10: 'magnific-flux-2-pro',
}


TEMPERATURA_PRUEBA_MINIMAX = 0.1
TOKENS_PRUEBA_MINIMAX = 64


def _construir_llm_prueba(filtro, modelo_test, max_tokens=10):
    """LLM del botón Probar. Una key de imágenes de otro proveedor (Gemini) se prueba con un mensaje corto y pasa la
    guardia de chat solo aquí; las de MiniMax nunca llegan: se prueban con una generación (`_probar_apikey_imagen`)."""
    import contextlib
    from agents_ai.providers import get_provider
    from agents_ai.providers.capacidades import permitir_modelo_de_imagen
    try:
        proveedor = get_provider(filtro.proveedor)
    except ValueError:
        proveedor = get_provider('openai')
    minimax = filtro.proveedor == 9
    with permitir_modelo_de_imagen() if not minimax else contextlib.nullcontext():
        return proveedor.get_llm(
            apikey=filtro.descripcion,
            model_name=modelo_test,
            max_output_tokens=max(max_tokens, TOKENS_PRUEBA_MINIMAX) if minimax else max_tokens,
            temperature=TEMPERATURA_PRUEBA_MINIMAX if minimax else 0,
            base_url=(getattr(filtro, 'base_url', '') or None),
        )


ESTADOS_DE_PRUEBA = {'credencial': 'auth', 'cupo': 'quota', 'ritmo': 'ritmo', 'contenido': 'contenido',
                     'pasajero': 'pasajero', 'desconocido': 'error'}


def _resultado_de_prueba_fallida(filtro, ex, modelo_test):
    """Lo que devuelve el botón Probar cuando el proveedor falla: la clase del error en palabras simples y qué pasó
    con la clave. Decide el clasificador único (`crm.topes_ia.registrar_error_de_clave`): solo una credencial
    rechazada o el cupo agotado cambian el estado de la clave; un tiempo de espera agotado, un límite de ritmo o un
    filtro de contenido no la apagan. Nunca devuelve el texto crudo del proveedor. Si la prueba no llegó al
    proveedor (falta la Base URL, por ejemplo), lo dice y, como la clave es de quien la prueba, agrega el detalle del
    fallo con la clave tapada, que es lo que indica qué corregir."""
    from crm import errores_ia, topes_ia
    resultado = topes_ia.registrar_error_de_clave(filtro, ex, origen='probar')
    es_modelo = resultado.clase == errores_ia.DESCONOCIDO and resultado.clasificacion.motivo == 'modelo'
    sin_respuesta = topes_ia.sin_respuesta_del_proveedor(resultado)
    mensaje = topes_ia.texto_de_error(resultado, modelo_test, en_prueba=True)
    if sin_respuesta and not getattr(filtro, 'es_global', False):
        detalle = errores_ia.texto_seguro(ex, filtro.descripcion, largo=200)
        if detalle:
            mensaje = f'{mensaje} Detalle: {detalle}'
    es_permiso = resultado.clase == errores_ia.DESCONOCIDO and resultado.clasificacion.motivo == 'permiso'
    estado = ('model' if es_modelo else 'permiso' if es_permiso else 'incompleta' if sin_respuesta
              else ESTADOS_DE_PRUEBA.get(resultado.clase, 'error'))
    return {
        'clase': resultado.clase,
        'status': estado,
        'titulo': topes_ia.titulo_de_error(resultado),
        'message': mensaje,
        'activo': resultado.efecto != topes_ia.EFECTO_DESACTIVADA,
        'modelo_invalido': es_modelo,
    }


ESTADO_PRUEBA_IMAGEN = {'autenticacion': 'auth', 'saldo': 'quota', 'cuota': 'ritmo', 'contenido': 'contenido',
                        'conexion': 'pasajero', 'configuracion': 'incompleta', 'parametros': 'incompleta',
                        'tope': 'quota'}
AVISO_IMAGEN_EN_LOTE = ('No se prueba en lote: cada prueba genera una imagen de pago (≈0,0035 USD). '
                        'Usa Probar en su fila.')


def _es_clave_de_imagen_minimax(filtro, modelo_test):
    from agents_ai.providers.capacidades import es_modelo_imagen
    return filtro.proveedor in (9, 10) and es_modelo_imagen(modelo_test)


def _probar_apikey_imagen(filtro, modelo_test):
    """Prueba de una key de imágenes de MiniMax: UNA generación mínima (≈0,0035 USD, se registra en el consumo), nunca
    un chat. Devuelve el mismo formato que la prueba de chat (estado, clase, título y si sigue activa). Si sale la
    imagen, reactiva la key como la prueba de chat; un fallo no la toca (la generación real pasa sus fallos por el
    clasificador)."""
    from agents_ai.generacion_imagen import CLASE_POR_CATEGORIA, ErrorImagen, solicitar_imagen
    from crm import costos_ia
    from crm import errores_ia, topes_ia
    base = {'id': filtro.id, 'alias': filtro.alias or filtro.get_proveedor_display(),
            'proveedor': filtro.get_proveedor_display(), 'modelo': modelo_test}
    _t0 = time.time()
    try:
        jpeg = solicitar_imagen(filtro, PROMPT_PRUEBA_IMAGEN, '1:1')
    except ErrorImagen as ex:
        clase = CLASE_POR_CATEGORIA.get(ex.categoria, '')
        if clase == errores_ia.CONTENIDO:
            titulo = 'Imagen bloqueada por el filtro del proveedor'
        else:
            titulo = errores_ia.ETIQUETAS.get(clase) or topes_ia.TITULO_SIN_RESPUESTA
        return {**base, 'ok': False, 'status': ESTADO_PRUEBA_IMAGEN.get(ex.categoria, 'error'), 'clase': clase,
                'titulo': titulo, 'message': str(ex), 'activo': bool(filtro.estado), 'es_imagen': True,
                'prompt': PROMPT_PRUEBA_IMAGEN, 'respuesta': '', 'ms': int((time.time() - _t0) * 1000)}
    lat = int((time.time() - _t0) * 1000)
    try:
        from agents_ai.generacion_imagen import registrar_consumo
        with transaction.atomic():
            registrar_consumo(filtro, origen='otro')
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Prueba de imagen: no se pudo registrar el consumo de la key %s', filtro.id)
    if not filtro.estado:
        filtro.estado = True
        filtro.msgerror = None
        filtro.save()
    return {**base, 'ok': True, 'status': 'ok', 'activo': True, 'aviso_costo': True, 'es_imagen': True,
            'prompt': PROMPT_PRUEBA_IMAGEN, 'respuesta': 'Imagen generada', 'ms': lat, 'miniatura': _miniatura(jpeg),
            'message': f'Generación de imagen OK. La prueba generó una imagen de pago (≈{costos_ia.texto_precio_imagen(modelo_test)} USD), ya sumada al consumo.'}


def _resultado_imagen_sin_probar(filtro, modelo_test):
    """«Probar todas» no genera imágenes de pago: la key de imágenes queda anotada sin probar."""
    return {'id': filtro.id, 'alias': filtro.alias or filtro.get_proveedor_display(),
            'proveedor': filtro.get_proveedor_display(), 'modelo': modelo_test, 'ok': False, 'omitida': True,
            'status': 'incompleta', 'clase': '', 'titulo': 'Sin probar', 'message': AVISO_IMAGEN_EN_LOTE,
            'activo': bool(filtro.estado)}


PROMPT_PRUEBA = 'Responde solo: ok'
PROMPT_PRUEBA_IMAGEN = 'Una taza de café sobre una mesa de madera, foto de producto'
LADO_MINIATURA_PRUEBA = 256
LARGO_RESPUESTA_PRUEBA = 300


def _detalle_de_respuesta(respuesta):
    """(texto, tokens de entrada, tokens de salida) de la respuesta de la prueba; vacío o 0 si el proveedor no los da."""
    contenido = getattr(respuesta, 'content', '')
    if isinstance(contenido, str) and '</think>' in contenido:
        contenido = contenido.rsplit('</think>', 1)[1]
    texto = contenido.strip()[:LARGO_RESPUESTA_PRUEBA] if isinstance(contenido, str) else ''
    uso = getattr(respuesta, 'usage_metadata', None)
    if isinstance(uso, dict) and (uso.get('input_tokens') or uso.get('output_tokens')):
        entrada, salida = uso.get('input_tokens'), uso.get('output_tokens')
    else:
        meta = getattr(respuesta, 'response_metadata', None)
        uso = meta.get('token_usage') if isinstance(meta, dict) else None
        uso = uso if isinstance(uso, dict) else {}
        entrada, salida = uso.get('prompt_tokens'), uso.get('completion_tokens')
    return texto, entrada if isinstance(entrada, int) else 0, salida if isinstance(salida, int) else 0


def _miniatura(jpeg):
    """La imagen de la prueba reducida a JPEG de 256 px como data URL, solo para mostrarla en la ventana: no se guarda en
    disco ni en la galería de nadie. '' si no se puede leer."""
    import base64
    import io
    from PIL import Image
    try:
        with Image.open(io.BytesIO(jpeg)) as img:
            img = img.convert('RGB')
            img.thumbnail((LADO_MINIATURA_PRUEBA, LADO_MINIATURA_PRUEBA))
            salida = io.BytesIO()
            img.save(salida, format='JPEG', quality=80)
    except Exception:
        return ''
    return 'data:image/jpeg;base64,' + base64.b64encode(salida.getvalue()).decode('ascii')


def _probar_apikey_simple(filtro, generar_imagen=True):
    """Prueba de una key. Una key de imágenes de MiniMax genera una imagen de pago en vez de un chat; con
    `generar_imagen=False` («Probar todas») no se prueba y se anota sin probar."""
    modelo_test = (filtro.modelo or '').strip() or _DEFAULT_MODEL_BY_PROVIDER.get(filtro.proveedor, 'gpt-4o-mini')
    if _es_clave_de_imagen_minimax(filtro, modelo_test):
        if not generar_imagen:
            return _resultado_imagen_sin_probar(filtro, modelo_test)
        return _probar_apikey_imagen(filtro, modelo_test)
    _t0 = time.time()
    try:
        llm = _construir_llm_prueba(filtro, modelo_test, max_tokens=10)
        _t0 = time.time()
        respuesta = llm.invoke(PROMPT_PRUEBA)
        lat = int((time.time() - _t0) * 1000)
        texto, entrada, salida = _detalle_de_respuesta(respuesta)
        if not filtro.estado:
            filtro.estado = True
            filtro.msgerror = None
            filtro.save()
        return {
            'id': filtro.id, 'alias': filtro.alias or filtro.get_proveedor_display(),
            'proveedor': filtro.get_proveedor_display(), 'modelo': modelo_test,
            'ok': True, 'status': 'ok', 'message': f'Conectividad OK ({lat} ms).',
            'prompt': PROMPT_PRUEBA, 'respuesta': texto, 'ms': lat, 'tokens_entrada': entrada, 'tokens_salida': salida,
        }
    except Exception as ex:
        fallo = _resultado_de_prueba_fallida(filtro, ex, modelo_test)
        return {
            'id': filtro.id, 'alias': filtro.alias or filtro.get_proveedor_display(),
            'proveedor': filtro.get_proveedor_display(), 'modelo': modelo_test,
            'ok': False, 'status': fallo['status'], 'clase': fallo['clase'], 'message': fallo['message'],
            'titulo': fallo['titulo'], 'activo': fallo['activo'],
            'prompt': PROMPT_PRUEBA, 'respuesta': '', 'ms': int((time.time() - _t0) * 1000),
        }


def _reindexar_weaviate_tras_bajas(agente):
    """Tras el commit: el RAG Weaviate (prioritario sobre FAISS) deja de servir los documentos desactivados."""
    try:
        from agents_ai import indexador_conocimiento as _idx
        _idx.reindexar_agente(agente)
    except Exception as ex:
        import logging
        logging.getLogger(__name__).warning("No se pudo reindexar Weaviate del agente %s tras bajas: %s", agente.id, ex)


def guardar_detalles_agente(agente, detalles_data, archivos):
    # ¿Algún detalle de archivo o texto cambió? Entonces se reconstruye el conocimiento UNA vez al final
    # (cada save() con reconstrucción rehacía la extracción y los embeddings de TODOS los documentos).
    # Va en el finally: si una iteración falla, lo ya guardado con reconstruir=False igual se reconstruye.
    hay_conocimiento = False
    hubo_bajas = False
    try:
        # Lista para guardar los IDs de los detalles que deben mantenerse activos
        ids_activos = []

        for detalle_data in detalles_data:
            detalle_id = detalle_data.get('id')
            # Buscar el detalle existente o crear uno nuevo
            detalle = DetalleAgentesAI.objects.filter(pk=detalle_id,
                                                      agente=agente).first() if detalle_id else DetalleAgentesAI()

            tipo_anterior = detalle.tipo if detalle.pk else None
            detalle.agente = agente
            detalle.tipo = detalle_data.get('tipo', 1)
            detalle.descripcion = detalle_data.get('descripcion', '').strip()
            detalle.status = True  # Siempre True para los que estamos procesando

            if detalle.tipo == 1:  # ENLACE
                enlace = detalle_data.get('enlace', '').strip()
                if enlace:
                    detalle.enlace = enlace
                    detalle.tipo_dato_enlace = detalle_data.get('tipo_dato_enlace', 1)
                    detalle.archivo = None  # Limpiar archivo si existía

                    # Campos específicos para enlaces
                    detalle.requiere_token = detalle_data.get('requiere_token', False)
                    detalle.token_autorizacion = detalle_data.get('token_autorizacion', '').strip() if detalle_data.get('requiere_token') else None
                    detalle.usar_cache = detalle_data.get('usar_cache', False)
                    detalle.tiempo_cache_horas = detalle_data.get('tiempo_cache_horas', 1)
                detalle.save()
                ids_activos.append(detalle.id)
                if tipo_anterior in (2, 3):
                    hubo_bajas = True  # era archivo o texto y pasó a enlace: su texto debe salir del conocimiento

            elif detalle.tipo == 2:  # ARCHIVO
                archivo_key = f'detalle_archivo_{detalle_data.get("id_frontend")}'
                if archivo_key in archivos:
                    detalle.archivo = archivos[archivo_key]
                    detalle.enlace = None  # Limpiar enlace si existía
                    detalle.tipo_dato_enlace = 1  # Valor por defecto

                    # Limpiar campos específicos de enlaces
                    detalle.requiere_token = False
                    detalle.token_autorizacion = None
                    detalle.usar_cache = False
                    detalle.tiempo_cache_horas = 1
                detalle.save(reconstruir=False)
                ids_activos.append(detalle.id)
                hay_conocimiento = True

            elif detalle.tipo == 3:  # TEXTO
                detalle.enlace = None
                detalle.archivo = None
                detalle.tipo_dato_enlace = 1

                # Limpiar campos específicos de enlaces
                detalle.requiere_token = False
                detalle.token_autorizacion = None
                detalle.usar_cache = False
                detalle.tiempo_cache_horas = 1
                detalle.save(reconstruir=False)
                ids_activos.append(detalle.id)
                hay_conocimiento = True

        # Actualizar a status=False los detalles que no están en ids_activos
        bajas = DetalleAgentesAI.objects.filter(agente=agente).exclude(id__in=ids_activos)
        hubo_bajas = hubo_bajas or bajas.filter(status=True, tipo__in=(2, 3)).exists()
        bajas.update(status=False)
        if hubo_bajas:
            transaction.on_commit(lambda: _reindexar_weaviate_tras_bajas(agente))

        return True
    except Exception as ex:
        line = sys.exc_info()[-1].tb_lineno
        print(f"Error en línea {line}: {str(ex)}")
        return False
    finally:
        # Con los estados ya finales: los documentos desactivados salen del contexto estático y de FAISS.
        if hay_conocimiento or hubo_bajas:
            try:
                DetalleAgentesAI.reconstruir_conocimiento(agente, hubo_bajas=hubo_bajas)
            except Exception as ex:
                print(f"Error reconstruyendo el conocimiento del agente {agente.id}: {ex}")

# Acciones de claves, modelos, costos y consumo de IA: solo el Administrador de la plataforma (decisión del dueño: el
# cliente no ve claves, modelos, precios, costos ni consumo; propuestas/modelo_perfiles.md). El cliente que las pida
# recibe 403 aunque arme el POST o el GET a mano.
ACCIONES_IA_INFRAESTRUCTURA = frozenset({
    'listar_modelos', 'guardar_modelo_key', 'addapikey', 'changeapikey', 'deleteapikey', 'testapikey',
    'testapikey_masivo', 'reactivarapikey', 'limpiar_error_apikey', 'alerta_consumo_save', 'alerta_consumo_get',
    'optimizar_defaults_agentes', 'preview_optimizar_agentes', 'consumo_apikey', 'consumo_detalle', 'uso_webservice',
    'regenerar_ws_token', 'generar_agente_ia',
})
MENSAJE_IA_INFRAESTRUCTURA = 'Las claves, los modelos y el consumo de IA los administra la plataforma.'
MENSAJES_IA_INFRAESTRUCTURA = {
    'generar_agente_ia': 'Crea tu agente con «Crear agente (rápido)»: responde con la IA de la plataforma, sin claves.',
}
SIN_IA_INFRAESTRUCTURA = {'modelo': '', 'provider': '', 'tokens_entrada': 0, 'tokens_salida': 0, 'tokens_total': 0,
                          'tokens': 0}
MENSAJE_ERROR_IA = 'No se pudo completar la prueba con la IA. Si sigue pasando, avisa al administrador de la plataforma.'


def ve_ia_infraestructura(usuario):
    """True si el usuario es Administrador de la plataforma (superusuario o grupo Administrador)."""
    from seguridad.perfiles import es_administrador_plataforma
    return es_administrador_plataforma(usuario)


def _sin_ia_para(request, datos):
    """`datos` sin tokens, modelo ni proveedor si quien pide no es Administrador de la plataforma."""
    if not ve_ia_infraestructura(request.user):
        datos.update({clave: valor for clave, valor in SIN_IA_INFRAESTRUCTURA.items() if clave in datos})
    return datos


def _error_ia(request, mensaje):
    """El detalle de un fallo de la IA (proveedor, modelo, trozos de la clave) solo para el Administrador."""
    return mensaje if ve_ia_infraestructura(request.user) else MENSAJE_ERROR_IA


def _sin_selector_de_clave(form, request):
    """Perfil Normal sin claves ni modelos (propuestas/modelo_perfiles.md): la pantalla ya no manda el selector de
    claves. Si no viene en el POST, o quien guarda no es Administrador de la plataforma, el campo sale del formulario
    y el agente conserva las claves que ya tenía."""
    if 'apikey' not in request.POST or not ve_ia_infraestructura(request.user):
        form.fields.pop('apikey', None)


def _equipo_para_alertas(usuario):
    """Personas que pueden recibir las alertas de consumo: el equipo exclusivo del dueño de su organización (nunca
    alguien que también atiende cuentas de otro dueño); el superusuario en el perfil Administrador, todas."""
    from autenticacion.models import Usuario as UsuarioModel
    from whatsapp.permisos_sesion import ve_todo
    usuarios = UsuarioModel.objects.filter(is_active=True)
    if ve_todo(usuario):
        return usuarios
    from crm.permisos_departamento import dueno_de, equipo_exclusivo_del_dueno
    return usuarios.filter(pk__in=equipo_exclusivo_del_dueno(dueno_de(usuario)))


@login_required
@secure_module
def entrenamiento_ia_view(request):
    data = {
        'titulo': 'Asistente',
        'descripcion': 'Quién contesta por ti y en qué cuentas',
        'ruta': request.path,
    }
    addData(request, data)
    from seguridad.redes import puede_abrir_ruta
    data['puede_asistente_guiado'] = puede_abrir_ruta(request.user, '/crm/entrenamiento/wizard/')

    try:
        perfil, creado = PerfilNegocioIA.objects.get_or_create(usuario=request.user)

        if request.method == 'POST':
            res_json = []
            _reindex_pendiente = None
            action = request.POST['action']
            if action in ACCIONES_IA_INFRAESTRUCTURA and not ve_ia_infraestructura(request.user):
                return JsonResponse({'error': True, 'result': False,
                                     'message': MENSAJES_IA_INFRAESTRUCTURA.get(action, MENSAJE_IA_INFRAESTRUCTURA)},
                                    status=403)
            if action in ACCIONES_SOLO_ADMINISTRADOR and data.get('perfil_activo') != ADMINISTRATIVO:
                return JsonResponse({'error': True, 'result': False, 'message': MENSAJE_SOLO_ADMINISTRADOR}, status=403)
            if action == 'listar_modelos':
                # Catálogo de modelos EN VIVO desde la API del proveedor (para el
                # combo del form de API Key). Read-only + E/S de red → se resuelve
                # FUERA de la transacción a propósito. Cae a la lista estática si
                # no hay key o el proveedor no responde.
                from agents_ai.providers import listar_modelos_disponibles
                try:
                    _prov = int(request.POST.get('proveedor') or 0)
                except (TypeError, ValueError):
                    _prov = 0
                _key = (request.POST.get('api_key') or '').strip()
                # Si viene key_id (desde la config del agente) resolvemos la key en
                # el server para no exponerla en la página.
                _kid = request.POST.get('key_id')
                if not _key and _kid:
                    try:
                        _ak = ApiKeyIA.objects.get(pk=int(_kid), perfil=perfil)
                        _key = _ak.descripcion or ''
                        if not _prov:
                            _prov = _ak.proveedor
                    except (ApiKeyIA.DoesNotExist, ValueError, TypeError):
                        pass
                _refresh = request.POST.get('force_refresh') == 'true'
                try:
                    _modelos = listar_modelos_disponibles(_prov, _key, force_refresh=_refresh)
                except Exception:
                    return JsonResponse({'error': True, 'message': 'Could not load models.', 'modelos': []})
                return JsonResponse({
                    'error': False,
                    'modelos': [{'value': v, 'label': l} for v, l in _modelos],
                })
            if action == 'rag_reindex':
                # Reindexar las fuentes del panel al RAG Weaviate. E/S de red →
                # fuera de la transacción. Devuelve el conteo para refrescar la UI.
                from agents_ai import indexador_conocimiento as _idx
                try:
                    _ag = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                except (AgentesIA.DoesNotExist, KeyError, ValueError):
                    return JsonResponse({'error': True, 'message': 'Agente no encontrado.'})
                _r = _idx.reindexar_agente(_ag)
                _errores = _r.get('errores') or []
                if _r.get('ok') and _r.get('indexados'):
                    _m = f"RAG actualizado: {_r.get('indexados')} fragmentos indexados."
                    _err_flag = False
                elif _r.get('necesita_gemini'):
                    _m = "Agrega una API Key Gemini activa al perfil para los embeddings del RAG."
                    _err_flag = True
                elif _errores:
                    _m = "No se pudo indexar al RAG: " + (_errores[0].get('error') or 'error desconocido') + "."
                    _err_flag = True
                elif _r.get('ok'):
                    _m = "Sin fragmentos nuevos: verifica que Weaviate esté activo y que las fuentes tengan texto."
                    _err_flag = True
                else:
                    _m = f"No se pudo indexar: {_r.get('error', 'error desconocido')}."
                    _err_flag = True
                try:
                    from agents_ai import weaviate_rag as _wv2
                    _fuentes = _wv2.resumen_fuentes(_ag.id)
                except Exception:
                    _fuentes = []
                return JsonResponse({
                    'error': _err_flag,
                    'message': _m,
                    'indexados': _r.get('indexados', 0),
                    'total_tenant': _r.get('total_tenant'),
                    'fuentes': _fuentes,
                })
            if action == 'guardar_modelo_key':
                # Guardar el modelo LLM elegido en la API Key del agente (desde la
                # pestaña de configuración). Update directo, sin transacción grande.
                try:
                    _kid = int(request.POST.get('key_id') or 0)
                except (ValueError, TypeError):
                    return JsonResponse({'error': True, 'message': 'API Key inválida.'})
                _modelo = (request.POST.get('modelo') or '').strip()
                from agents_ai.providers.capacidades import no_responde_chat
                if no_responde_chat(_modelo):
                    return JsonResponse({'error': True, 'message': 'Un modelo de imágenes o de video no responde chats: elige un modelo de texto para el agente.'})
                _n = ApiKeyIA.objects.filter(pk=_kid, perfil=perfil).update(modelo=_modelo)
                if not _n:
                    return JsonResponse({'error': True, 'message': 'API Key no encontrada.'})
                return JsonResponse({'error': False, 'message': 'Modelo guardado: ' + (_modelo or '(default del proveedor)') + '.', 'modelo': _modelo})
            if action == 'subir_documento':
                # Subir un documento y embeberlo al RAG del agente (su nodo Weaviate).
                # Multipart; se guarda como DetalleAgentesAI(tipo=2) y se reindexa.
                from agents_ai import indexador_conocimiento as _idx
                try:
                    _ag = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                except (AgentesIA.DoesNotExist, KeyError, ValueError):
                    return JsonResponse({'error': True, 'message': 'Agente no encontrado.'})
                _f = request.FILES.get('archivo')
                if not _f:
                    return JsonResponse({'error': True, 'message': 'No se recibió ningún archivo.'})
                _ext = os.path.splitext(_f.name)[1].lower().lstrip('.')
                if _ext not in ('pdf', 'csv', 'xlsx', 'xls', 'json', 'txt', 'docx'):
                    return JsonResponse({'error': True, 'message': 'Tipo .' + _ext + ' no permitido. Usa PDF, Excel, CSV, DOCX, JSON o TXT.'})
                if _f.size > 20 * 1024 * 1024:
                    return JsonResponse({'error': True, 'message': 'El archivo supera 20 MB.'})
                _det = DetalleAgentesAI(agente=_ag, tipo=2, status=True)
                _det.archivo = _f
                _det.save()
                _r = _idx.reindexar_agente(_ag)
                try:
                    from agents_ai import weaviate_rag as _wv4
                    _fuentes = _wv4.resumen_fuentes(_ag.id)
                except Exception:
                    _fuentes = []
                if _r.get('necesita_gemini'):
                    return JsonResponse({'error': True, 'message': 'Documento subido, pero falta una API Key Gemini activa en el perfil para indexarlo al RAG.', 'fuentes': _fuentes})
                _errores = _r.get('errores') or []
                if _errores:
                    return JsonResponse({
                        'error': True,
                        'message': 'Documento "' + _f.name + '" subido, pero falló la indexación al RAG: ' + (_errores[0].get('error') or 'error desconocido') + '. El archivo quedó guardado; revísalo en "Ver data".',
                        'total_tenant': _r.get('total_tenant'),
                        'fuentes': _fuentes,
                    })
                if not _r.get('indexados'):
                    return JsonResponse({
                        'error': True,
                        'message': 'Documento "' + _f.name + '" subido, pero no se indexó ningún fragmento. Verifica que Weaviate esté activo y que el archivo tenga texto extraíble (revísalo en "Ver data").',
                        'total_tenant': _r.get('total_tenant'),
                        'fuentes': _fuentes,
                    })
                return JsonResponse({'error': False, 'message': 'Documento "' + _f.name + '" subido e indexado (' + str(_r.get('indexados')) + ' fragmentos).', 'total_tenant': _r.get('total_tenant'), 'fuentes': _fuentes})
            try:
                with transaction.atomic():
                    if action == 'addagente':
                        form = AgentesIAForm(request.POST, request.FILES, request=request)
                        _sin_selector_de_clave(form, request)
                        ajustar_formulario_asistente(form, request.POST, data.get('perfil_activo') == ADMINISTRATIVO)
                        if form.is_valid():
                            form.instance.perfil = perfil
                            agente = form.save()

                            # Provisionar el tenant Weaviate del agente nuevo para
                            # que nazca con la infraestructura RAG lista. No es fatal.
                            from agents_ai import indexador_conocimiento as _idx
                            _idx.provisionar_tenant(agente.id)

                            # Procesar los detalles si existen. Tolerar valor
                            # vacío o JSON inválido — un agente sin detalles
                            # cargados es válido (se setean luego).
                            _det_raw = (request.POST.get('detalles_json') or '').strip()
                            if _det_raw:
                                try:
                                    detalles_data = json.loads(_det_raw)
                                except json.JSONDecodeError:
                                    detalles_data = []
                                if detalles_data:
                                    guardar_detalles_agente(agente, detalles_data, request.FILES)

                            log(f"Registro un agente IA {agente.__str__()}", request, "add", obj=agente.id)
                            if url_interna(request, request.POST.get('redirect_to'), por_defecto=''):
                                res_json.append({
                                    'error': False,
                                    'msg_to': True,
                                    'to': url_interna(request, request.POST.get('redirect_to'), por_defecto=''),
                                    'msg_title': 'Agente creado',
                                    'msg_body': f'{agente.nombre} fue registrado correctamente.',
                                })
                            else:
                                res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'changeagente':
                        filtro = AgentesIA.objects.get(pk=int(request.POST['pk']), perfil=perfil)
                        form = AgentesIAForm(request.POST, request.FILES, instance=filtro, request=request)
                        _sin_selector_de_clave(form, request)
                        ajustar_formulario_asistente(form, request.POST, data.get('perfil_activo') == ADMINISTRATIVO)
                        if form.is_valid() and filtro:
                            agente = form.save()

                            # Guardar el modelo LLM elegido en la Configuración del
                            # agente sobre su API Key (el modelo se administra aquí,
                            # no en el editor de API Keys). Solo si viene no-vacío,
                            # para no borrarlo si el form se envía antes de cargar.
                            _km = request.POST.get('apikey_modelo_key_id')
                            _mm = (request.POST.get('apikey_modelo') or '').strip()
                            from agents_ai.providers.capacidades import no_responde_chat
                            if _km and _mm and not no_responde_chat(_mm) and ve_ia_infraestructura(request.user):
                                try:
                                    ApiKeyIA.objects.filter(pk=int(_km), perfil=perfil).update(modelo=_mm)
                                except (ValueError, TypeError):
                                    pass

                            # Eliminar detalles existentes y crear los nuevos.
                            # Tolerar valor vacío o JSON inválido del front.
                            _det_raw = (request.POST.get('detalles_json') or '').strip()
                            if _det_raw:
                                try:
                                    detalles_data = json.loads(_det_raw)
                                except json.JSONDecodeError:
                                    detalles_data = []
                                if detalles_data:
                                    guardar_detalles_agente(agente, detalles_data, request.FILES)

                            log(f"Edito un agente IA {agente.__str__()}", request, "change", obj=agente.id)
                            if url_interna(request, request.POST.get('redirect_to'), por_defecto=''):
                                res_json.append({
                                    'error': False,
                                    'msg_to': True,
                                    'to': url_interna(request, request.POST.get('redirect_to'), por_defecto=''),
                                    'msg_title': 'Agente actualizado',
                                    'msg_body': f'{agente.nombre} se guardó correctamente.',
                                })
                            else:
                                res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'borrador_asistente':
                        # «Crear asistente» (lote 2): la IA propone y nada del asistente se guarda todavía.
                        borrador, aviso = borrador_asistente(perfil, request.POST.get('nombre'),
                                                             request.POST.get('negocio'),
                                                             con_ia=request.POST.get('sin_ia') != '1')
                        return JsonResponse({'result': True, 'borrador': borrador, 'aviso': aviso,
                                             'que_pasara': que_pasara(borrador)})
                    elif action in ('laguna_previa', 'laguna_guardar', 'laguna_descartar'):
                        # «Preguntas que no supo responder» de la pestaña Conocimiento (lote 5).
                        agente = AgentesIA.objects.get(pk=int(request.POST['agente']), perfil=perfil)
                        if action == 'laguna_previa':
                            return JsonResponse({'result': True,
                                                 'que_pasara': que_pasara_laguna(agente, request.user, request.POST)})
                        destino = f'{request.path}?action=procedimiento&id={agente.id}&pestana=conocimiento'
                        if action == 'laguna_descartar':
                            cuantas = descartar_laguna(agente, request.user, request.POST)
                            log(f"Descartó una pregunta sin respuesta ({cuantas} respuestas) del asistente {agente}",
                                request, "change", obj=agente.id)
                            return JsonResponse([{'error': False, 'to': destino}], safe=False)
                        aviso = responder_laguna(agente, request.user, request.POST)
                        log(f"Respondió una pregunta sin respuesta del asistente {agente}: "
                            f"{request.POST.get('pregunta', '')[:200]}", request, "add", obj=agente.id)
                        if request.POST.get('como') == 'fuente':
                            _reindex_pendiente = agente
                        res_json = {'error': False, 'message': aviso, 'to': destino}
                    elif action in ('accion_guardar', 'accion_estado', 'accion_quitar', 'accion_probar'):
                        # «Acciones» del asistente (lote 4).
                        agente = AgentesIA.objects.get(pk=int(request.POST['agente']), perfil=perfil)
                        es_admin = data.get('perfil_activo') == ADMINISTRATIVO
                        if action == 'accion_guardar':
                            accion = guardar_accion(agente, request.POST, request.user, es_admin)
                            log(f"Guardó la acción «{accion.nombre_amigable}» del asistente {agente}", request, "change",
                                obj=agente.id)
                            return JsonResponse([{'error': False, 'to': f'{request.path}?action=procedimiento&id='
                                                                        f'{agente.id}&pestana=acciones'}], safe=False)
                        accion = acciones_de(agente).filter(pk=int(request.POST['id'])).first()
                        if accion is None:
                            raise ValueError('Esa acción ya no existe. Recarga la página.')
                        if action == 'accion_probar':
                            try:
                                valores = json.loads(request.POST.get('valores') or '{}')
                            except json.JSONDecodeError:
                                valores = {}
                            resultado = probar_accion(accion, valores if isinstance(valores, dict) else {},
                                                      request.user, de_verdad=request.POST.get('de_verdad') == '1',
                                                      es_administrador=es_admin)
                            return JsonResponse({'result': True, **resultado})
                        if action == 'accion_estado':
                            accion.activo = request.POST.get('activa') == '1'
                            accion.save(update_fields=['activo'])
                            estado = 'encendió' if accion.activo else 'apagó'
                            log(f"{estado.capitalize()} la acción «{accion.nombre_amigable}» del asistente {agente}",
                                request, "change", obj=agente.id)
                        else:
                            if not puede_cambiar_accion(accion, request.user, es_admin):
                                raise ValueError('Esta acción la configuró el administrador: aquí se enciende, se '
                                                 'apaga y se prueba.')
                            accion.status = False
                            accion.save(request)
                            log(f"Quitó la acción «{accion.nombre_amigable}» del asistente {agente}", request, "del",
                                obj=agente.id)
                        return JsonResponse([{'error': False, 'to': f'{request.path}?action=procedimiento&id='
                                                                    f'{agente.id}&pestana=acciones'}], safe=False)
                    elif action in ('canales_previa', 'canales_guardar'):
                        # «Canales y horario» (lote 3): qué cuentas usan el asistente y con qué modo.
                        agente = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        cambios = cambios_de_canales(agente, request.user, leer_pedidos(request.POST.get('canales')))
                        lineas = que_pasara_canales(cambios)
                        if action == 'canales_previa':
                            return JsonResponse({'result': True, 'que_pasara': lineas, 'cambios': len(cambios)})
                        aplicar_canales(cambios)
                        log(f"Canales del asistente {agente}: {' '.join(lineas)}"[:900], request, "change", obj=agente.id)
                        return JsonResponse([{'error': False, 'message': 'Canales guardados.', 'que_pasara': lineas}],
                                            safe=False)
                    elif action == 'resumen_asistente':
                        # El dueño editó la propuesta: «Esto es lo que pasará» al día, sin guardar nada.
                        try:
                            borrador = json.loads(request.POST.get('borrador') or '{}')
                        except json.JSONDecodeError:
                            borrador = {}
                        borrador = normalizar_borrador(borrador if isinstance(borrador, dict) else {})
                        return JsonResponse({'result': True, 'que_pasara': que_pasara(borrador)})
                    elif action == 'crear_asistente':
                        try:
                            borrador = json.loads(request.POST.get('borrador') or '{}')
                        except json.JSONDecodeError:
                            raise ValueError('La propuesta llegó incompleta. Vuelve a intentarlo.')
                        agente = crear_asistente(perfil, borrador if isinstance(borrador, dict) else {})
                        log(f"Creó el asistente {agente} desde «Crear asistente»", request, "add", obj=agente.id)
                        return JsonResponse([{'error': False,
                                              'to': f'{request.path}?action=procedimiento&id={agente.id}'}], safe=False)
                    elif action == 'deleteagente':
                        filtro = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        filtro.status = False
                        filtro.save(request)
                        log(f"Elimino un agente {filtro.__str__()}", request, "del", obj=filtro.id)
                        messages.success(request, f"Registro Eliminado")
                        res_json = {"error": False}
                    elif action == 'eval_pregunta_save':
                        from crm.models import PreguntaEvaluacionAgente
                        agente = AgentesIA.objects.get(pk=int(request.POST['agente_id']), perfil=perfil)
                        texto_pregunta = (request.POST.get('pregunta') or '').strip()
                        if not texto_pregunta:
                            res_json.append({'error': True, 'message': 'La pregunta no puede estar vacía.'})
                        else:
                            PreguntaEvaluacionAgente.objects.create(
                                agente=agente, pregunta=texto_pregunta,
                                criterio=(request.POST.get('criterio') or '').strip(),
                            )
                            res_json.append({'error': False})
                    elif action == 'eval_pregunta_delete':
                        from crm.models import PreguntaEvaluacionAgente
                        filtro = PreguntaEvaluacionAgente.objects.get(
                            pk=int(request.POST['id']), agente__perfil=perfil)
                        filtro.status = False
                        filtro.save(request)
                        res_json.append({'error': False})
                    elif action == 'eval_ejecutar':
                        agente = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        from agents_ai.providers.capacidades import solo_chat
                        apikey_obj = solo_chat(agente.apikey.filter(estado=True, status=True)).exclude(descripcion='').first()
                        if not apikey_obj:
                            res_json.append({'error': True, 'message': 'El agente no tiene una API Key activa.'})
                        else:
                            from crm.funciones_evaluacion_agente import ejecutar_evaluacion
                            evaluacion = ejecutar_evaluacion(agente, apikey_obj)
                            if evaluacion is None:
                                res_json.append({'error': True, 'message': 'El agente no tiene preguntas de evaluación. Agrega al menos una.'})
                            else:
                                log(f"Evaluación del agente {agente.nombre}: {evaluacion.score}/10", request, "change", obj=agente.id)
                                res_json.append(_sin_ia_para(request, {
                                    'error': False,
                                    'score': float(evaluacion.score),
                                    'aprobadas': evaluacion.aprobadas,
                                    'total': evaluacion.total_preguntas,
                                    'tokens': evaluacion.tokens_total,
                                    'resultados': evaluacion.resultados,
                                }))
                    elif action == 'reprocesar_rag':
                        filtro = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        apikey_obj = (
                            filtro.apikey.filter(estado=True, proveedor__in=(2, 3, 8)).first()
                            or filtro.apikey_activa()
                        )
                        if not apikey_obj or not apikey_obj.descripcion:
                            res_json.append({'error': True, 'message': 'El agente no tiene una API Key activa para reprocesar.'})
                        else:
                            from agents_ai.rag.reproceso import reprocesar_agente
                            resultado = reprocesar_agente(filtro, apikey_obj)
                            log(f"Reproceso RAG del agente {filtro.nombre}", request, "change", obj=filtro.id)
                            res_json.append({
                                'error': False,
                                'ok': resultado['ok'],
                                'modo': resultado['modo'],
                                'chunks_total': resultado['chunks_total'],
                                'etapas': resultado['etapas'],
                            })
                    elif action == 'duplicar_agente':
                        import shutil
                        from crm.models import FaqAgente, HerramientaAgente
                        import copy as _copy
                        original = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        orig_id = original.pk
                        apikeys_orig = list(original.apikey.all())

                        nuevo = _copy.copy(original)
                        nuevo.pk = None
                        nuevo.nombre = f"{original.nombre} (copia)"[:250]
                        nuevo.vectorstore_path = None
                        nuevo.vectorstore_enlaces_path = None
                        nuevo.save()
                        nuevo.apikey.set(apikeys_orig)
                        # save() con pk=None re-aplica el preset de personalidad —
                        # restaurar los 5 campos de persona tal como estaban en el original.
                        nuevo.nombre_bot = original.nombre_bot
                        nuevo.personalidad = original.personalidad
                        nuevo.tono = original.tono
                        nuevo.estilo_escritura = original.estilo_escritura
                        nuevo.temperature = original.temperature
                        nuevo.save(update_fields=['nombre_bot', 'personalidad', 'tono',
                                                  'estilo_escritura', 'temperature'])

                        # Hijos vía bulk_create — NO dispara los save() custom,
                        # así la copia no re-embebe nada (cero tokens).
                        detalles = []
                        for d in original.detalleagentesai_set.filter(status=True):
                            d.pk = None
                            d.agente = nuevo
                            detalles.append(d)
                        if detalles:
                            DetalleAgentesAI.objects.bulk_create(detalles)

                        faqs = []
                        for f in original.faqs.filter(status=True):
                            f.pk = None
                            f.agente = nuevo
                            faqs.append(f)
                        if faqs:
                            FaqAgente.objects.bulk_create(faqs)

                        herramientas = []
                        for h in HerramientaAgente.objects.filter(agente=original, status=True):
                            h.pk = None
                            h.agente = nuevo
                            herramientas.append(h)
                        if herramientas:
                            HerramientaAgente.objects.bulk_create(herramientas)

                        regla_orig = ReglaFinConversacion.objects.filter(agente=original, status=True).first()
                        if regla_orig:
                            acciones_orig = list(regla_orig.acciones.filter(status=True))
                            regla_orig.pk = None
                            regla_orig.agente = nuevo
                            regla_orig.sesion = None
                            regla_orig.save()
                            acciones = []
                            for a in acciones_orig:
                                a.pk = None
                                a.regla = regla_orig
                                acciones.append(a)
                            if acciones:
                                AccionFinConversacion.objects.bulk_create(acciones)

                        # Vectorstores: copytree — cero tokens de embeddings.
                        base_vs = os.path.join(settings.MEDIA_ROOT, 'vectorstores')
                        campos_vs = []
                        if original.vectorstore_path:
                            src = os.path.join(settings.MEDIA_ROOT, original.vectorstore_path)
                            dst = os.path.join(base_vs, f'agente_{nuevo.pk}')
                            if os.path.exists(os.path.join(src, 'index.faiss')):
                                shutil.copytree(src, dst, dirs_exist_ok=True)
                                nuevo.vectorstore_path = os.path.relpath(dst, settings.MEDIA_ROOT)
                                campos_vs.append('vectorstore_path')
                        if original.vectorstore_enlaces_path:
                            src = os.path.join(settings.MEDIA_ROOT, original.vectorstore_enlaces_path)
                            dst = os.path.join(base_vs, f'agente_api_{nuevo.pk}')
                            if os.path.exists(os.path.join(src, 'index.faiss')):
                                shutil.copytree(src, dst, dirs_exist_ok=True)
                                nuevo.vectorstore_enlaces_path = os.path.relpath(dst, settings.MEDIA_ROOT)
                                campos_vs.append('vectorstore_enlaces_path')
                        src_mem = os.path.join(base_vs, f'agente_{orig_id}_memoria')
                        if os.path.exists(os.path.join(src_mem, 'index.faiss')):
                            shutil.copytree(src_mem, os.path.join(base_vs, f'agente_{nuevo.pk}_memoria'), dirs_exist_ok=True)
                        if campos_vs:
                            nuevo.save(update_fields=campos_vs)

                        log(f"Duplico el agente {original.nombre} → {nuevo.nombre}", request, "add", obj=nuevo.id)
                        messages.success(request, f"Agente duplicado como \"{nuevo.nombre}\" — conocimiento copiado sin gastar tokens.")
                        res_json.append({'error': False, 'reload': True, 'nuevo_id': nuevo.pk})
                    elif action == 'addapikey':
                        form = ApiKeyIAForm(request.POST, request.FILES, request=request)
                        if form.is_valid():
                            form.instance.perfil = perfil
                            agente = form.save()

                            # Procesar los detalles si existen (tolerar vacío).
                            _det_raw = (request.POST.get('detalles_json') or '').strip()
                            if _det_raw:
                                try:
                                    detalles_data = json.loads(_det_raw)
                                except json.JSONDecodeError:
                                    detalles_data = []
                                if detalles_data:
                                    guardar_detalles_agente(agente, detalles_data, request.FILES)

                            log(f"Registro un api key IA {agente.__str__()}", request, "add", obj=agente.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'changeapikey':
                        filtro = claves_asignables(request.user).get(pk=int(request.POST['pk']))
                        form = ApiKeyIAForm(request.POST, request.FILES, instance=filtro, request=request)
                        if form.is_valid() and filtro:
                            form.save()
                            log(f"Edito un api key IA {form.instance.__str__()}", request, "change", obj=form.instance.id)
                            res_json.append({'error': False, "reload": True})
                        else:
                            raise FormError(form)
                    elif action == 'deleteapikey':
                        filtro = claves_asignables(request.user).get(pk=int(request.POST['id']))
                        filtro.status = False
                        filtro.save(request)
                        log(f"Elimino un api key IA {filtro.__str__()}", request, "del", obj=filtro.id)
                        messages.success(request, f"Registro Eliminado")
                        res_json = {"error": False}
                    elif action == 'preview_procesamiento':
                        # Devuelve el INVENTARIO de lo que va a procesar, sin ejecutarlo,
                        # para que el usuario vea en el modal de confirmacion que tiene cargado.
                        filtro = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        detalles_archivo = list(filtro.detalleagentesai_set.filter(
                            status=True, tipo=2, archivo__isnull=False
                        ))
                        detalles_texto = list(filtro.detalleagentesai_set.filter(
                            status=True, tipo=3
                        ).exclude(descripcion__isnull=True).exclude(descripcion=''))
                        archivos_info = []
                        total_bytes = 0
                        for det in detalles_archivo:
                            try:
                                nombre = os.path.basename(det.archivo.name)
                                tam = det.archivo.size if det.archivo else 0
                            except Exception:
                                nombre, tam = '(sin nombre)', 0
                            total_bytes += tam
                            archivos_info.append({
                                'nombre': nombre,
                                'size_kb': round(tam / 1024, 1),
                                'detalle_id': det.id,
                            })
                        textos_info = []
                        total_chars_texto = 0
                        for det in detalles_texto:
                            n = len(det.descripcion or '')
                            total_chars_texto += n
                            textos_info.append({
                                'detalle_id': det.id,
                                'chars': n,
                                'preview': (det.descripcion or '')[:120] + ('…' if n > 120 else ''),
                            })
                        res_json = {
                            'error': False,
                            'agente_nombre': filtro.nombre,
                            'archivos': archivos_info,
                            'textos': textos_info,
                            'total_archivos': len(archivos_info),
                            'total_textos': len(textos_info),
                            'total_bytes': total_bytes,
                            'total_kb': round(total_bytes / 1024, 1),
                            'total_chars_texto': total_chars_texto,
                            'contexto_actual_chars': len(filtro.contexto_estatico or ''),
                            'tiene_vectorstore': bool(filtro.vectorstore_path),
                            'se_va_a_construir_faiss': (total_bytes + total_chars_texto) > 40_000,
                        }

                    elif action == 'preview_prompt':
                        # Devuelve el prompt final renderizado con datos de ejemplo,
                        # para que el usuario vea EXACTAMENTE que recibe el LLM en runtime.
                        from langchain_core.prompts import PromptTemplate as _PT
                        from core.constantes import PROMPT_TEMPLATES as _PTS
                        filtro = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        _tpl_text = filtro.prompt_template or _PTS.get('es', '')
                        try:
                            tpl = _PT.from_template(_tpl_text + '\n')
                            _vars_requeridas = list(tpl.input_variables or [])
                        except Exception as _ex:
                            res_json = {'error': True, 'message': f'Template invalido: {_ex}'}
                        else:
                            # Construir contexto de ejemplo a partir de lo que realmente tiene
                            _ctx_muestra = (filtro.contexto_estatico or '')[:2000]
                            if not _ctx_muestra:
                                _ctx_muestra = '[Sin contexto estatico configurado — se usaria FAISS en runtime]'
                            _pregunta_demo = (request.POST.get('pregunta_demo') or '').strip() or '¿Cuales son sus horarios?'
                            _vars_todas = {
                                'question':           _pregunta_demo,
                                'context':            _ctx_muestra,
                                'descripcion_agente': filtro.descripcion or '',
                                'contexto_extra':     '[Historial previo de la conversacion]',
                                'nombre_bot':         getattr(filtro, 'nombre_bot', '') or 'Asistente',
                                'personalidad':       getattr(filtro, 'personalidad', '') or '(sin personalidad)',
                                'tono':               getattr(filtro, 'tono', '') or 'amigable',
                                'estilo_escritura':   getattr(filtro, 'estilo_escritura', '') or '(estilo natural, mensajes cortos)',
                                'nombre_empresa':     getattr(getattr(filtro, 'perfil', None), 'nombre_empresa', '') or 'Mi Empresa',
                                'productos':          '- Producto de ejemplo A\n- Producto de ejemplo B',
                                'servicios':          '- Servicio de ejemplo A\n- Servicio de ejemplo B',
                                'contacto_nombre':    'Juan Perez',
                                'hora_local':         'martes 15:30',
                                'primera_vez_hoy':    'false',
                                'estado_animo':       'neutral',
                                'guia_animo':         'tono natural',
                                'historial_contacto': '[Sin historial previo]',
                            }
                            _kwargs = {k: v for k, v in _vars_todas.items() if k in _vars_requeridas}
                            _faltantes = [v for v in _vars_requeridas if v not in _vars_todas]
                            try:
                                _rendered = tpl.format(**_kwargs)
                            except Exception as _ex:
                                res_json = {'error': True, 'message': f'Error renderizando: {_ex}'}
                            else:
                                # Herramientas activas (no entran al prompt, pero son parte del
                                # contexto del LLM via bind_tools — las listamos para info).
                                _herramientas = list(filtro.herramientas.filter(status=True, activo=True).values('nombre', 'descripcion')) if hasattr(filtro, 'herramientas') else []
                                regla = getattr(filtro, 'regla_fin', None)
                                res_json = {
                                    'error': False,
                                    'prompt_rendered': _rendered,
                                    'vars_usadas': list(_kwargs.keys()),
                                    'vars_no_usadas_en_template': [v for v in _vars_todas.keys() if v not in _vars_requeridas],
                                    'vars_faltantes_template_requiere_pero_no_existe': _faltantes,
                                    'herramientas_activas': _herramientas,
                                    'cierre_activo': bool(regla and regla.activo),
                                    'chars_prompt':  len(_rendered),
                                    'pregunta_demo': _pregunta_demo,
                                }

                    elif action == 'procesaragente':
                        filtro = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        # El mismo proceso que DetalleAgentesAI.save(), en una sola función compartida
                        _resultado = DetalleAgentesAI.reconstruir_conocimiento(filtro)
                        if _resultado['modo'] == 'vacio':
                            res_json = {"error": True, "message": "No hay archivos ni textos cargados en este agente."}
                        else:
                            if _resultado['modo'] == 'faiss' and _resultado['faiss_ok']:
                                _msg_faiss = f"✅ Procesado: {_resultado['chars']:,} chars. Documento grande → FAISS + contexto estático."
                            elif _resultado['modo'] == 'faiss':
                                from crm.ia_disponible import ultimo_corte_de_indexacion
                                _corte_ix = ultimo_corte_de_indexacion(perfil.pk)
                                _msg_faiss = (f"⚠️ Procesado: {_resultado['chars']:,} chars. Documento grande: el contexto estático "
                                              f"quedó listo, pero no se pudo armar FAISS. "
                                              + (_corte_ix or "Revisa las API Keys con embeddings del agente."))
                            else:
                                _msg_faiss = f"✅ Procesado: {_resultado['chars']:,} chars. Contexto estático listo (sin FAISS)."

                            # El puente al RAG Weaviate (embeddings Gemini + red) se
                            # ejecuta FUERA de la transacción, tras el commit, para no
                            # mantener la transacción abierta durante la E/S de red.
                            _reindex_pendiente = filtro
                            res_json = {"error": False, "message": _msg_faiss, "reload": True}
                    elif action == 'agente_regla_fin_guardar':
                        agente = AgentesIA.objects.get(id=request.POST['pk'], perfil=perfil)
                        regla, _ = ReglaFinConversacion.objects.get_or_create(agente=agente)
                        regla.activo = request.POST.get('activo') == 'true'
                        regla.usar_senal_llm = request.POST.get('usar_senal_llm') == 'true'
                        regla.frases_cierre = request.POST.get('frases_cierre', '').strip() or None
                        regla.save()
                        return JsonResponse({'error': False})

                    elif action == 'agente_regla_fin_accion_add':
                        agente = AgentesIA.objects.get(id=request.POST['pk'], perfil=perfil)
                        regla, _ = ReglaFinConversacion.objects.get_or_create(agente=agente)
                        tipo = request.POST.get('tipo', 'ninguna')
                        destino = request.POST.get('destino', '').strip() or None
                        plantilla_mensaje = request.POST.get('plantilla_mensaje', '').strip() or None
                        accion = AccionFinConversacion.objects.create(
                            regla=regla, tipo=tipo,
                            destino=destino, plantilla_mensaje=plantilla_mensaje,
                        )
                        return JsonResponse({
                            'error': False,
                            'accion': {
                                'id': accion.id,
                                'tipo': accion.get_tipo_display(),
                                'destino': accion.destino or '',
                            }
                        })

                    elif action == 'agente_regla_fin_accion_delete':
                        accion = AccionFinConversacion.objects.get(id=request.POST['accion_id'],
                                                                   regla__agente__perfil=perfil)
                        accion.delete()
                        return JsonResponse({'error': False})

                    elif action == 'alerta_consumo_save':
                        pk = int(request.POST['id'])
                        apikey = ApiKeyIA.objects.get(pk=pk, perfil=perfil)
                        alerta, _ = AlertaConsumoIA.objects.get_or_create(apikey=apikey)
                        alerta.umbral_diario  = int(request.POST.get('umbral_diario',  0) or 0)
                        alerta.umbral_mensual = int(request.POST.get('umbral_mensual', 0) or 0)
                        alerta.save()
                        ids_usuarios = json.loads(request.POST.get('notificar_a', '[]'))
                        alerta.notificar_a.set(_equipo_para_alertas(request.user).filter(pk__in=[int(i) for i in ids_usuarios if str(i).isdigit()]))
                        log(f"Alertas de consumo configuradas para ApiKey {apikey}", request, "change", obj=apikey.id)
                        return JsonResponse({'error': False})

                    elif action == 'reactivarapikey':
                        filtro = ApiKeyIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        filtro.estado = True
                        filtro.msgerror = None
                        filtro.save()
                        log(f"API Key reactivada {filtro}", request, "change", obj=filtro.id)
                        res_json = {"error": False, "reload": True}
                    elif action == 'limpiar_error_apikey':
                        filtro = ApiKeyIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        filtro.msgerror = None
                        filtro.save(update_fields=['msgerror'])
                        log(f"Error limpiado de API Key {filtro}", request, "change", obj=filtro.id)
                        return JsonResponse({'error': False})
                    elif action == 'auditoria_generar':
                        from agents_ai.ai_actions import auditor_crm
                        agente = AgentesIA.objects.get(pk=int(request.POST['agente_id']), perfil=perfil)
                        dias = int(request.POST.get('dias', 30) or 30)
                        auditoria = auditor_crm.generar(agente, usuario=request.user, dias=dias)
                        if auditoria.estado == 'error':
                            res_json = {'error': True,
                                        'message': _error_ia(request, auditoria.error_mensaje or 'Fallo la auditoria')}
                        else:
                            res_json = _sin_ia_para(request, {
                                'error': False,
                                'auditoria_id': auditoria.id,
                                'tokens': auditoria.tokens_usados,
                                'modelo': auditoria.modelo_usado,
                                'razonamiento': auditoria.razonamiento,
                                'sugerencias': auditoria.sugerencias,
                                'metricas': auditoria.metricas,
                            })
                    elif action == 'auditoria_aplicar':
                        from agents_ai.ai_actions import auditor_crm
                        auditoria = AuditoriaAgenteIA.objects.select_related('agente__perfil').get(
                            pk=int(request.POST['auditoria_id']), agente__perfil=perfil,
                        )
                        campo = request.POST.get('campo')
                        if campo not in ('prompt_template', 'contexto_estatico'):
                            raise ValueError('Campo no soportado')
                        auditor_crm.aplicar(auditoria, campo, usuario=request.user)
                        log(f"Aplicada sugerencia IA ({campo}) del agente {auditoria.agente}", request, "change", obj=auditoria.agente.id)
                        # Recargar agente para devolver el valor recién aplicado
                        auditoria.agente.refresh_from_db(fields=[campo])
                        res_json = {
                            'error': False, 'campo': campo, 'estado': auditoria.estado,
                            'nuevo_valor': getattr(auditoria.agente, campo) or '',
                        }
                    elif action == 'auditoria_revertir':
                        from agents_ai.ai_actions import auditor_crm
                        auditoria = AuditoriaAgenteIA.objects.select_related('agente__perfil').get(
                            pk=int(request.POST['auditoria_id']), agente__perfil=perfil,
                        )
                        auditor_crm.revertir(auditoria, usuario=request.user)
                        log(f"Revertida auditoria IA del agente {auditoria.agente}", request, "change", obj=auditoria.agente.id)
                        auditoria.agente.refresh_from_db(fields=['prompt_template', 'contexto_estatico'])
                        res_json = {
                            'error': False, 'estado': auditoria.estado,
                            'prompt_template': auditoria.agente.prompt_template or '',
                            'contexto_estatico': auditoria.agente.contexto_estatico or '',
                        }
                    elif action == 'auditoria_aplicar_faq':
                        from agents_ai.ai_actions import auditor_crm
                        auditoria = AuditoriaAgenteIA.objects.select_related('agente__perfil').get(
                            pk=int(request.POST['auditoria_id']), agente__perfil=perfil,
                        )
                        creadas = auditor_crm.aplicar_faq(auditoria, usuario=request.user)
                        log(f"Importadas {creadas} FAQ(s) pendientes del auditor — agente {auditoria.agente}",
                            request, "add", obj=auditoria.agente.id)
                        res_json = {'error': False, 'creadas': creadas}
                    elif action == 'regenerar_ws_token':
                        filtro = ApiKeyIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        filtro.regenerar_webservice_token()
                        log(f"WebService token regenerado para API Key {filtro.pk}", request, "change", obj=filtro.pk)
                        return JsonResponse({'error': False, 'token': filtro.webservice_token, 'message': 'Token regenerado.'})

                    elif action == 'generar_agente_ia':
                        # Wrapper HTTP: la logica IA vive en
                        # `agents_ai/ai_actions/agentes_crm.py`.
                        from agents_ai.ai_actions import IAActionError
                        from agents_ai.ai_actions import agentes_crm
                        from agents_ai.providers.capacidades import solo_chat
                        try:
                            apikey_obj = solo_chat(ApiKeyIA.objects.filter(perfil=perfil)).get(pk=int(request.POST['id']))
                        except (ApiKeyIA.DoesNotExist, ValueError, KeyError):
                            return JsonResponse({'error': True, 'message': 'API Key no encontrada.'})
                        try:
                            resultado = agentes_crm.generar(
                                descripcion=request.POST.get('descripcion'),
                                tono=request.POST.get('tono') or 'amigable',
                                idioma=request.POST.get('idioma') or 'es',
                                apikey_obj=apikey_obj,
                                perfil=perfil,
                                request=request,
                            )
                        except IAActionError as ex:
                            return JsonResponse({'error': True, 'message': str(ex)})
                        except Exception as ex:
                            return JsonResponse({'error': True, 'message': f'Fallo generando agente: {str(ex)[:400]}'})

                        log(
                            f"Agente IA creado por asistente — {resultado['nombre']} asignado a API Key {apikey_obj}",
                            request, "add", obj=resultado['agente_id'],
                        )
                        return JsonResponse({
                            'error': False,
                            'agente_id': resultado['agente_id'],
                            'nombre': resultado['nombre'],
                            'descripcion': resultado['descripcion'],
                            'prompt_template': resultado['prompt_template'],
                            'contexto_estatico': resultado['contexto_estatico'],
                            'anotar_listas': resultado['anotar_listas'],
                            'message': f'✅ Agente "{resultado["nombre"]}" creado y asignado a {apikey_obj}.',
                            'reload': True,
                        })

                    elif action == 'testapikey':
                        from crm.view_chat_agente import _billing_info_por_proveedor
                        filtro = ApiKeyIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        # Usa el modelo real configurado en la ApiKey — así el test refleja
                        # la quota/plan del modelo que realmente se usa en producción.
                        modelo_test = (filtro.modelo or '').strip() or _DEFAULT_MODEL_BY_PROVIDER.get(filtro.proveedor, 'gpt-4o-mini')
                        billing_info = _billing_info_por_proveedor(filtro.proveedor)
                        prompt_prueba = 'Responde solo con la palabra: ok'
                        if _es_clave_de_imagen_minimax(filtro, modelo_test):
                            # Una key de imágenes nunca responde chats: se prueba generando una imagen.
                            res = _probar_apikey_imagen(filtro, modelo_test)
                            res_json = {'error': False, 'message': res['message'], 'activo': res['activo'],
                                        'billing': billing_info}
                            if not res['ok']:
                                res_json.update(fallo=True, clase=res['clase'], titulo=res['titulo'])
                            return JsonResponse(res_json, safe=False)
                        try:
                            llm = _construir_llm_prueba(filtro, modelo_test, max_tokens=20)
                            _t0 = time.time()
                            _resp = llm.invoke(prompt_prueba)
                            _lat_ms = int((time.time() - _t0) * 1000)
                            _respuesta_txt = (getattr(_resp, 'content', '') or '').strip() or '(respuesta vacía)'
                            # Tokens consumidos en la prueba
                            _meta = getattr(_resp, 'response_metadata', {}) or {}
                            _usage = (
                                getattr(_resp, 'usage_metadata', None)
                                or _meta.get('usage_metadata')
                                or _meta.get('token_usage')
                                or {}
                            )
                            _te = _usage.get('input_tokens') or _usage.get('prompt_token_count') or _usage.get('prompt_tokens') or 0
                            _ts = _usage.get('output_tokens') or _usage.get('candidates_token_count') or _usage.get('completion_tokens') or 0
                            # Éxito real — reactivar si estaba desactivada
                            if not filtro.estado:
                                filtro.estado = True
                                filtro.msgerror = None
                                filtro.save()
                            res_json = {
                                "error": False,
                                "message": f"✅ API Key válida y funcional con el modelo '{modelo_test}'.",
                                "activo": True,
                                "billing": billing_info,
                                "prueba": {
                                    "prompt": prompt_prueba,
                                    "respuesta": _respuesta_txt[:500],
                                    "modelo": modelo_test,
                                    "tokens_entrada": int(_te or 0),
                                    "tokens_salida": int(_ts or 0),
                                    "tokens_total": int((_te or 0) + (_ts or 0)),
                                    "latencia_ms": _lat_ms,
                                },
                            }
                        except Exception as ex:
                            fallo = _resultado_de_prueba_fallida(filtro, ex, modelo_test)
                            res_json = {
                                "error": False,
                                "message": fallo['message'],
                                "activo": fallo['activo'],
                                "fallo": True,
                                "clase": fallo['clase'],
                                "titulo": fallo['titulo'],
                                "billing": billing_info,
                            }
                            if fallo['clase'] == 'cupo':
                                res_json["quota_exceeded"] = True
                            if fallo['modelo_invalido']:
                                res_json["modelo_invalido"] = True

                    elif action == 'testapikey_masivo':
                        resultados = []
                        keys_qs = ApiKeyIA.objects.filter(perfil=perfil, status=True).exclude(descripcion='').order_by('id')
                        for k in keys_qs:
                            try:
                                resultados.append(_probar_apikey_simple(k, generar_imagen=False))
                            except Exception as ex:
                                resultados.append({
                                    'id': k.id, 'alias': k.alias or k.get_proveedor_display(),
                                    'proveedor': k.get_proveedor_display(), 'modelo': (k.modelo or '(default)'),
                                    'ok': False, 'status': 'error', 'message': str(ex)[:200],
                                })
                        ok_count = sum(1 for r in resultados if r['ok'])
                        sin_probar = sum(1 for r in resultados if r.get('omitida'))
                        res_json = {
                            'error': False,
                            'total': len(resultados),
                            'ok_count': ok_count,
                            'fail_count': len(resultados) - ok_count - sin_probar,
                            'resultados': resultados,
                        }

                    elif action == 'herramienta_save':
                        from crm.forms import HerramientaAgenteForm
                        from crm.models import HerramientaAgente as _HA
                        from django.core.exceptions import ValidationError as _VE
                        agente = AgentesIA.objects.get(pk=int(request.POST['agente_id']), perfil=perfil)
                        pk = request.POST.get('pk')
                        instancia = _HA.objects.get(pk=int(pk), agente=agente) if pk else None
                        form = HerramientaAgenteForm(request.POST, instance=instancia, request=request)
                        if not form.is_valid():
                            raise FormError(form)
                        obj = form.save(commit=False)
                        obj.agente = agente
                        # Parámetros (schema dinámico) y headers desde JSON del front
                        try:
                            obj.parametros = json.loads(request.POST.get('parametros_json', '[]'))
                        except Exception:
                            raise ValueError('Parámetros inválidos (JSON malformado).')
                        try:
                            obj.headers = json.loads(request.POST.get('headers_json', '{}'))
                        except Exception:
                            raise ValueError('Headers inválidos (JSON malformado).')
                        try:
                            obj.clean()
                        except _VE as ve:
                            mensajes = '; '.join(f"{k}: {', '.join(v)}" for k, v in ve.message_dict.items()) if hasattr(ve, 'message_dict') else str(ve)
                            raise ValueError(mensajes)
                        obj.save()
                        log(f"{'Edito' if pk else 'Creo'} herramienta '{obj.nombre}' del agente {agente.nombre}",
                            request, "change" if pk else "add", obj=obj.id)
                        return JsonResponse({'error': False, 'id': obj.id})

                    elif action == 'herramienta_delete':
                        from crm.models import HerramientaAgente as _HA
                        filtro = _HA.objects.get(pk=int(request.POST['id']), agente__perfil=perfil)
                        filtro.status = False
                        filtro.save(request)
                        log(f"Elimino herramienta {filtro.nombre}", request, "del", obj=filtro.id)
                        return JsonResponse({'error': False})

                    elif action == 'herramienta_toggle_activo':
                        from crm.models import HerramientaAgente as _HA
                        filtro = _HA.objects.get(pk=int(request.POST['id']), agente__perfil=perfil)
                        filtro.activo = not filtro.activo
                        filtro.save(update_fields=['activo'])
                        return JsonResponse({'error': False, 'activo': filtro.activo})

                    elif action == 'optimizar_defaults_agentes':
                        # Baja los parametros token-hungry de los agentes que todavia
                        # usan los defaults viejos, sin tocar agentes tuneados a mano.
                        # Filtros por valor viejo exacto → si el usuario subio o bajo
                        # manualmente el valor, lo respetamos.
                        _reglas = [
                            ('cfg_history_turns',    10,   5),
                            ('cfg_user_snippet',     300,  150),
                            ('cfg_ai_snippet',       800,  400),
                            ('cfg_max_static_chars', 2000, 1200),
                            ('faqs_en_prompt',       10,   5),
                        ]
                        qs_base = AgentesIA.objects.filter(perfil=perfil, status=True)
                        resumen = []
                        total_agentes_tocados = set()
                        for campo, viejo, nuevo in _reglas:
                            ids_a_cambiar = list(qs_base.filter(**{campo: viejo}).values_list('id', flat=True))
                            actualizados = qs_base.filter(id__in=ids_a_cambiar).update(**{campo: nuevo})
                            total_agentes_tocados.update(ids_a_cambiar)
                            resumen.append({
                                'campo':        campo,
                                'valor_viejo':  viejo,
                                'valor_nuevo':  nuevo,
                                'actualizados': actualizados,
                            })
                        log(f"Optimizar agentes: {len(total_agentes_tocados)} agentes ajustados a defaults nuevos",
                            request, "change", obj=0)
                        return JsonResponse({
                            'error':           False,
                            'message':         f'{len(total_agentes_tocados)} agente(s) optimizados.',
                            'agentes_tocados': len(total_agentes_tocados),
                            'total_agentes':   qs_base.count(),
                            'detalle':         resumen,
                        })

                    elif action == 'ejecutar_prompt_agente':
                        # Invoca el LLM de verdad con la pregunta del usuario usando
                        # el mismo pipeline que runtime (consultar / consultar_con_listas).
                        # Devuelve: prompt_real, respuesta, tokens, latencia, sin_datos.
                        from django.utils import timezone as _tz
                        from types import SimpleNamespace
                        from agents_ai.agente_consultor import AgenteConsultor
                        from crm.models import ConsumoTokenIA as _CT
                        from core.constantes import PROMPT_TEMPLATES as _PTS_EJ

                        try:
                            agente_id = int(request.POST.get('id') or 0)
                            agente = AgentesIA.objects.get(pk=agente_id, perfil=perfil)
                        except AgentesIA.DoesNotExist:
                            return JsonResponse({'error': True, 'message': 'Agente no encontrado.'})

                        pregunta = (request.POST.get('pregunta') or '').strip()
                        if not pregunta:
                            return JsonResponse({'error': True, 'message': 'Escribe una pregunta.'})

                        apikey_obj = agente.apikey_activa()
                        if not apikey_obj:
                            return JsonResponse({'error': True, 'message': 'El agente no tiene API Key activa.'})

                        vs_path = os.path.join(settings.MEDIA_ROOT, agente.vectorstore_path) if agente.vectorstore_path else None
                        vs_enlaces_path = (
                            os.path.join(settings.MEDIA_ROOT, agente.vectorstore_enlaces_path)
                            if agente.vectorstore_enlaces_path else None
                        )
                        fake_conv = SimpleNamespace(id=f"sim-ejec-{agente.id}-{request.user.id}", contacto=None)

                        try:
                            consultor = AgenteConsultor(
                                vectorstore_path=vs_path, vectorstore_enlaces_path=vs_enlaces_path,
                                provider=apikey_obj.proveedor, apikey=apikey_obj.descripcion,
                                model_name=(apikey_obj.modelo or None),
                                conversacion=fake_conv,
                                prompt_template_text=(agente.prompt_template or '').strip() or _PTS_EJ.get('es', ''),
                                contexto_estatico=agente.contexto_estatico or None,
                                perfil=agente.perfil, agente=agente,
                                base_url=(getattr(apikey_obj, 'base_url', '') or None),
                            )
                            # Prompt que realmente va al LLM (mismo cálculo que simular_prompt)
                            contexto_real, _sd = consultor._construir_contexto(pregunta, "")
                            prompt_real = consultor._formatear_prompt(pregunta, contexto_real, agente.descripcion or '', "")

                            t0 = _tz.now()
                            if agente.requiere_tools():
                                resultado = consultor.consultar_con_listas(pregunta, agente.descripcion or '')
                            else:
                                resultado = consultor.consultar(pregunta, agente.descripcion or '')
                            latencia_ms = int((_tz.now() - t0).total_seconds() * 1000)
                        except Exception as ex:
                            return JsonResponse({'error': True, 'message': _error_ia(request, f'Fallo invocando el agente: {ex}')})

                        # Registrar consumo (igual que chat real)
                        if resultado.tokens_total > 0:
                            try:
                                _CT.objects.create(
                                    apikey=apikey_obj, agente=agente,
                                    tokens_entrada=resultado.tokens_entrada,
                                    tokens_salida=resultado.tokens_salida,
                                    tokens_total=resultado.tokens_total,
                                    modelo=consultor.model_name,
                                    origen='simular_prompt',
                                    prompt_preview=(pregunta or '')[:300],
                                )
                            except Exception:
                                pass

                        respuesta_prompt = {
                            'error':           False,
                            'prompt_real':     prompt_real,
                            'chars_prompt':    len(prompt_real),
                            'contexto':        contexto_real,
                            'chars_contexto':  len(contexto_real),
                            'respuesta':       resultado.respuesta,
                            'sin_datos':       resultado.sin_datos,
                            'fin_detectado':   resultado.fin_detectado,
                            'tokens_entrada':  resultado.tokens_entrada,
                            'tokens_salida':   resultado.tokens_salida,
                            'tokens_total':    resultado.tokens_total,
                            'latencia_ms':     latencia_ms,
                            'faqs_usadas':     list(consultor._faq_ids_usadas or []),
                            'modelo':          consultor.model_name,
                            'provider':        apikey_obj.proveedor,
                            'tiene_faiss':     bool(vs_path),
                        }
                        return JsonResponse(_sin_ia_para(request, respuesta_prompt))

                    elif action == 'herramienta_simular':
                        from django.utils import timezone as _tz
                        from types import SimpleNamespace
                        from agents_ai.agente_consultor import AgenteConsultor
                        from crm.models import LogHerramientaAgente as _Log, HerramientaAgente as _HA

                        agente_id = int(request.POST.get('agente_id') or 0)
                        agente = AgentesIA.objects.get(pk=agente_id, perfil=perfil)
                        # Validar que tenga al menos una herramienta activa
                        if not agente.herramientas.filter(activo=True, status=True).exists():
                            return JsonResponse({'error': True, 'message': 'El agente no tiene herramientas activas para simular.'})

                        mensaje = (request.POST.get('mensaje') or '').strip()
                        if not mensaje:
                            return JsonResponse({'error': True, 'message': 'Escribe un mensaje.'})

                        apikey_obj = agente.apikey_activa()
                        if not apikey_obj:
                            return JsonResponse({'error': True, 'message': 'El agente no tiene una API Key activa.'})

                        vs_path = os.path.join(settings.MEDIA_ROOT, agente.vectorstore_path) if agente.vectorstore_path else None
                        vs_enlaces_path = None
                        try:
                            if agente.vectorstore_enlaces_path:
                                vs_enlaces_path = os.path.join(settings.MEDIA_ROOT, agente.vectorstore_enlaces_path)
                        except Exception:
                            pass

                        session_id = f"sim-herr-{agente.id}-{request.user.id}"
                        fake_conv = SimpleNamespace(id=session_id, contacto=None, contacto_id=None)

                        before = _tz.now()
                        try:
                            consultor = AgenteConsultor(
                                vectorstore_path=vs_path, vectorstore_enlaces_path=vs_enlaces_path,
                                provider=apikey_obj.proveedor, apikey=apikey_obj.descripcion,
                                model_name=(apikey_obj.modelo or None),
                                conversacion=fake_conv,
                                prompt_template_text=(agente.prompt_template or '').strip() or PROMPT_TEMPLATES.get('es', ''),
                                contexto_estatico=agente.contexto_estatico or None,
                                perfil=agente.perfil, agente=agente,
                                base_url=(getattr(apikey_obj, 'base_url', '') or None),
                            )
                            resultado = consultor.consultar_con_listas(mensaje, agente.descripcion)
                        except Exception as ex:
                            return JsonResponse({'error': True, 'message': _error_ia(request, f'Fallo invocando el agente: {ex}')})

                        # Capturar invocaciones de HerramientaAgente disparadas durante este turno
                        logs_qs = _Log.objects.filter(
                            herramienta__agente=agente, fecha__gte=before,
                        ).select_related('herramienta').order_by('fecha')[:10]
                        traza = []
                        for lg in logs_qs:
                            traza.append({
                                'herramienta': lg.herramienta.nombre_amigable,
                                'slug': lg.herramienta.nombre,
                                'url': lg.request_url,
                                'params': lg.request_params or {},
                                'status': lg.response_status,
                                'duracion_ms': lg.duracion_ms,
                                'exito': lg.exito,
                                'error': lg.error_mensaje,
                                'response_preview': (lg.response_body or '')[:400],
                            })

                        return JsonResponse(_sin_ia_para(request, {
                            'error': False,
                            'respuesta': resultado.respuesta,
                            'tokens_total': resultado.tokens_total,
                            'traza': traza,
                        }))

                    elif action == 'herramienta_simular_reset':
                        from agents_ai.memoria_django import DjangoChatMessageHistory
                        agente_id = int(request.POST.get('agente_id') or 0)
                        agente = AgentesIA.objects.get(pk=agente_id, perfil=perfil)
                        session_id = f"sim-herr-{agente.id}-{request.user.id}"
                        DjangoChatMessageHistory(session_id=session_id).clear()
                        return JsonResponse({'error': False})

                    # ── Preguntas Frecuentes (FaqAgente) ──────────────────────
                    elif action == 'faq_save':
                        from crm.forms import FaqAgenteForm
                        from crm.models import FaqAgente as _FA
                        from django.utils import timezone as _tz
                        agente = AgentesIA.objects.get(pk=int(request.POST['agente_id']), perfil=perfil)
                        pk = request.POST.get('pk')
                        instancia = _FA.objects.get(pk=int(pk), agente=agente) if pk else None
                        form = FaqAgenteForm(request.POST, instance=instancia, request=request)
                        if not form.is_valid():
                            raise FormError(form)
                        obj = form.save(commit=False)
                        obj.agente = agente
                        if not pk:
                            obj.origen = 'manual'
                        # Registrar aprobación
                        if obj.estado == 'aprobada' and (instancia is None or instancia.estado != 'aprobada'):
                            obj.fecha_aprobacion = _tz.now()
                            obj.usuario_aprobacion = request.user
                        obj.save()
                        log(f"{'Edito' if pk else 'Creo'} FAQ del agente {agente.nombre}",
                            request, "change" if pk else "add", obj=obj.id)
                        return JsonResponse({'error': False, 'id': obj.id})

                    elif action == 'faq_delete':
                        from crm.models import FaqAgente as _FA
                        filtro = _FA.objects.get(pk=int(request.POST['id']), agente__perfil=perfil)
                        filtro.status = False
                        filtro.save(request)
                        return JsonResponse({'error': False})

                    elif action == 'faq_aprobar':
                        from crm.models import FaqAgente as _FA
                        from django.utils import timezone as _tz
                        filtro = _FA.objects.get(pk=int(request.POST['id']), agente__perfil=perfil)
                        filtro.estado = 'aprobada'
                        filtro.fecha_aprobacion = _tz.now()
                        filtro.usuario_aprobacion = request.user
                        filtro.save(update_fields=['estado', 'fecha_aprobacion', 'usuario_aprobacion'])
                        return JsonResponse({'error': False})

                    elif action == 'faq_desactivar':
                        from crm.models import FaqAgente as _FA
                        filtro = _FA.objects.get(pk=int(request.POST['id']), agente__perfil=perfil)
                        filtro.estado = 'desactivada'
                        filtro.save(update_fields=['estado'])
                        return JsonResponse({'error': False})

                    elif action == 'faq_bulk_aprobar':
                        from crm.models import FaqAgente as _FA
                        from django.utils import timezone as _tz
                        agente = AgentesIA.objects.get(pk=int(request.POST['agente_id']), perfil=perfil)
                        ids_raw = request.POST.get('ids', '')
                        ids = [int(i) for i in ids_raw.split(',') if i.strip().isdigit()]
                        qs = _FA.objects.filter(id__in=ids, agente=agente, estado='pendiente')
                        count = qs.update(
                            estado='aprobada',
                            fecha_aprobacion=_tz.now(),
                            usuario_aprobacion=request.user,
                        )
                        log(f"Aprobadas {count} FAQ(s) en bulk — agente {agente.nombre}",
                            request, "change", obj=agente.id)
                        return JsonResponse({'error': False, 'count': count})

                    elif action == 'reconstruir_enlaces':
                        # Invalida el cache de fetch_contexto_apis y ejecuta una
                        # consulta real a cada URL para mostrar diagnóstico al usuario.
                        from django.core.cache import cache
                        agente = AgentesIA.objects.get(pk=int(request.POST['id']), perfil=perfil)
                        detalles_enlace = agente.detalleagentesai_set.filter(status=True, tipo=1, enlace__isnull=False)
                        if not detalles_enlace.exists():
                            return JsonResponse({'error': True, 'message': 'Este agente no tiene enlaces API configurados.'})

                        # Invalidar cache de cada fuente
                        for d in detalles_enlace:
                            cache.delete(f'agente_api_{agente.id}_detalle_{d.id}')

                        # Diagnóstico por URL
                        enlaces_info = []
                        for d in detalles_enlace:
                            info = {'id': d.id, 'url': d.enlace, 'tipo_dato': d.get_tipo_dato_enlace_display(),
                                    'observacion': d.descripcion or ''}
                            try:
                                import requests as _r
                                headers = {'Accept': 'application/json, text/plain, */*'}
                                if d.requiere_token and d.token_autorizacion:
                                    headers['Authorization'] = f'Bearer {d.token_autorizacion}'
                                resp = _r.get(d.enlace, headers=headers, timeout=30)
                                info['status_http'] = resp.status_code
                                info['bytes'] = len(resp.content)
                                if resp.status_code == 200 and d.tipo_dato_enlace == 3:
                                    try:
                                        j = resp.json()
                                        if isinstance(j, dict):
                                            if 'listCatalogo' in j:
                                                info['items_detectados'] = len(j['listCatalogo'])
                                                info['estructura'] = 'listCatalogo'
                                            elif 'data' in j and isinstance(j['data'], list):
                                                info['items_detectados'] = len(j['data'])
                                                info['estructura'] = 'data[]'
                                            else:
                                                info['estructura'] = 'json_generico'
                                        elif isinstance(j, list):
                                            info['items_detectados'] = len(j)
                                            info['estructura'] = 'lista_raiz'
                                    except Exception as je:
                                        info['error_parse'] = str(je)[:200]
                            except Exception as e:
                                info['error'] = str(e)[:300]
                            enlaces_info.append(info)

                        # Generar el bloque de contexto (para mostrar preview)
                        try:
                            contexto_apis = agente.fetch_contexto_apis(forzar_refresco=True)
                        except Exception as e:
                            return JsonResponse({
                                'error': True,
                                'message': f'❌ Error obteniendo datos: {str(e)[:400]}',
                                'enlaces': enlaces_info,
                            })

                        log(f"Refrescó conocimiento API del agente {agente.nombre}", request, "change", obj=agente.id)
                        return JsonResponse({
                            'error': False,
                            'chars_contexto_apis': len(contexto_apis or ''),
                            'preview': (contexto_apis or '')[:3000],
                            'enlaces': enlaces_info,
                        })

                    elif action == 'faq_aprender_ahora':
                        # Ejecuta aprender_conversaciones.py manualmente para este agente
                        from cron_jobs.aprender_conversaciones import procesar_conversaciones
                        agente = AgentesIA.objects.get(pk=int(request.POST['agente_id']), perfil=perfil)
                        try:
                            resultado = procesar_conversaciones(agente=agente, limite=500)
                            log(f"Ejecutó aprendizaje manual — agente {agente.nombre}: {resultado}",
                                request, "add", obj=agente.id)
                            return JsonResponse({'error': False, **resultado})
                        except Exception as ex:
                            return JsonResponse({'error': True, 'message': _error_ia(request, str(ex))})

                    elif action == 'faq_prioridad':
                        from crm.models import FaqAgente as _FA
                        filtro = _FA.objects.get(pk=int(request.POST['id']), agente__perfil=perfil)
                        filtro.prioridad = max(0, min(100, int(request.POST.get('prioridad') or 0)))
                        filtro.save(update_fields=['prioridad'])
                        return JsonResponse({'error': False, 'prioridad': filtro.prioridad})

                    elif action == 'herramienta_ia_asistida':
                        # Wrapper HTTP: la logica IA vive en
                        # `agents_ai/ai_actions/herramientas_crm.py`.
                        from agents_ai.ai_actions import IAActionError
                        from agents_ai.ai_actions import herramientas_crm
                        try:
                            agente_id = int(request.POST.get('agente_id') or 0)
                            agente = AgentesIA.objects.get(pk=agente_id, perfil=perfil)
                            resultado = herramientas_crm.generar(
                                frase=request.POST.get('frase'),
                                agente=agente,
                                request=request,
                            )
                        except IAActionError as ex:
                            return JsonResponse({'error': True, 'message': str(ex)})
                        except Exception as ex:
                            return JsonResponse({'error': True,
                                                 'message': _error_ia(request, f'No pude generar la configuración: {ex}')})
                        return JsonResponse({'error': False, 'config': resultado['config']})

            except ValueError as ex:
                res_json.append({'error': True, "message": str(ex)})
            except FormError as ex:
                res_json.append(ex.dict_error)
            except Exception as ex:
                line = sys.exc_info()[-1].tb_lineno
                res_json.append({'error': True, "message": f"Intente Nuevamente: {ex}"})
            if _reindex_pendiente is not None:
                # Reindexado RAG post-commit (fuera de la transacción). No rompe:
                # reindexar_agente nunca lanza y degrada si Weaviate/Gemini no están.
                from agents_ai import indexador_conocimiento as _idx
                _res_w = _idx.reindexar_agente(_reindex_pendiente)
                if _res_w.get('ok') and _res_w.get('indexados'):
                    _msg_w = f" · RAG Weaviate: {_res_w.get('indexados')} fragmentos indexados (total tenant: {_res_w.get('total_tenant', 0)})."
                elif _res_w.get('necesita_gemini'):
                    _msg_w = " · ⚠️ RAG no activado: agrega una API Key Gemini al perfil para generar embeddings."
                elif _res_w.get('ok'):
                    _msg_w = f" · ⚠️ RAG sin indexar (0 fragmentos): {_res_w.get('aviso') or 'verifica que Weaviate esté activo y que las fuentes tengan texto'}."
                else:
                    _msg_w = f" · ⚠️ RAG no indexado: {_res_w.get('error', 'sin detalle')}."
                if isinstance(res_json, dict):
                    res_json['message'] = (res_json.get('message', '') or '') + _msg_w
            return JsonResponse(res_json, safe=False)
        else:
            if 'action' in request.GET:
                data["action"] = action = request.GET['action']
                if action in ACCIONES_IA_INFRAESTRUCTURA and not ve_ia_infraestructura(request.user):
                    return JsonResponse({'result': False, 'error': True, 'message': MENSAJE_IA_INFRAESTRUCTURA}, status=403)
                if action == 'procedimiento':
                    # Pagina dedicada para crear/editar agente IA (8 tabs, un solo POST).
                    # Reemplaza el viejo modal `?action=changeagente` y `?action=addagente`.
                    try:
                        from core.constantes import PERSONALIDAD_PRESETS
                        from agents_ai.providers.capacidades import solo_chat
                        pk = request.GET.get('id')
                        filtro = None
                        if pk:
                            filtro = AgentesIA.objects.get(pk=int(pk), perfil=perfil)
                        data['filtro'] = filtro
                        data['form'] = form = AgentesIAForm(instance=filtro)
                        form.fields['apikey'].queryset = solo_chat(ApiKeyIA.objects.filter(perfil=perfil, status=True))
                        data['personalidad_presets'] = PERSONALIDAD_PRESETS
                        data['action'] = 'changeagente' if filtro else 'addagente'
                        # Plantilla de prompt recomendada disponible en la pestaña
                        # Prompt; para agentes nuevos se precarga como valor inicial.
                        from agents_ai.prompts_recomendados import PROMPT_RECOMENDADO
                        data['prompt_recomendado'] = PROMPT_RECOMENDADO
                        if not filtro:
                            form.fields['prompt_template'].initial = PROMPT_RECOMENDADO
                        if filtro:
                            data['detalles_existentes'] = filtro.obtener_detalles_agente()
                            data['regla_fin'] = getattr(filtro, 'regla_fin', None)
                            data['acciones_fin'] = data['regla_fin'].acciones.filter(status=True) if data['regla_fin'] else []
                            # Acciones del asistente (lote 4) aparte de las herramientas HTTP de siempre.
                            _es_admin = data.get('perfil_activo') == ADMINISTRATIVO
                            data['herramientas'] = herramientas_http_de(filtro)
                            data['acciones'] = [presentar_accion(h, _es_admin, request.user) for h in acciones_de(filtro)]
                            data['sistemas_accion'] = list(sistemas_para_acciones(request.user, _es_admin))
                            data['tipos_accion'] = tipos_disponibles(bool(data['sistemas_accion']))
                            # Etiquetar y mover el negocio (lote 7): con las etiquetas y embudos de la organización.
                            from automatizacion.reglas import dueno_y_equipo, etiquetas_de, opciones_de_etapa
                            _equipo = dueno_y_equipo(request.user.pk)[1]
                            data['etiquetas_accion'] = list(etiquetas_de(_equipo).values('id', 'nombre'))
                            data['etapas_accion'] = opciones_de_etapa(_equipo)
                            # Catálogo de departamentos para el botón
                            # "Regenerar desde depto" en el tab Herramientas.
                            from crm.models import DepartamentoChatBot
                            data['deptos_disponibles_regen'] = DepartamentoChatBot.objects.filter(
                                status=True,
                            ).order_by('nombre')
                            # «Preguntas que no supo responder» (lote 5), con la paginación del sistema.
                            data['lagunas_pag'] = _lagunas_pag = {}
                            _lagunas = lagunas_de(filtro, request.user)
                            paginador(request, _lagunas, 10, _lagunas_pag,
                                      f'&action=procedimiento&id={filtro.id}&pestana=conocimiento',
                                      parametro='pagina_lagunas')
                            data['lagunas_total'] = len(_lagunas)
                            data['lagunas_datos'] = [{'clave': g['clave'], 'pregunta': g['pregunta'],
                                                      'sugerencia': g['sugerencia'], 'de_quien': g['de_quien']}
                                                     for g in _lagunas_pag.get('listado') or []]
                            data['fuentes_texto'] = opciones_de_fuente(filtro)
                            _faqs_qs = filtro.faqs.filter(status=True)
                            data['faqs_contadores'] = {
                                'pendiente':   _faqs_qs.filter(estado='pendiente').count(),
                                'aprobada':    _faqs_qs.filter(estado='aprobada').count(),
                                'desactivada': _faqs_qs.filter(estado='desactivada').count(),
                            }
                            data['faqs'] = _faqs_qs.select_related(
                                'conversacion_origen', 'mensaje_origen', 'auditoria_origen',
                            ).order_by('-prioridad', '-fecha_registro')
                            data['contadores'] = data['faqs_contadores']
                            data['estado_filtro'] = ''
                            data['agente'] = filtro
                            try:
                                from agents_ai import weaviate_rag as _wv
                                data['rag_index_count'] = _wv.contar(filtro.id)
                                data['rag_fuentes'] = _wv.resumen_fuentes(filtro.id)
                            except Exception:
                                data['rag_index_count'] = None
                                data['rag_fuentes'] = []
                            _ak = filtro.apikey_activa()
                            if _ak:
                                data['agente_apikey'] = {'id': _ak.id, 'proveedor': _ak.proveedor, 'modelo': _ak.modelo or ''}
                        data['titulo_pagina'] = f'Asistente «{filtro}»' if filtro else 'Nuevo asistente'
                        data['ruta_post'] = request.path
                        if filtro:
                            # Pestaña «Canales y horario» y panel «Probar aquí» (lote 2).
                            data['canales'] = canales_y_modo(
                                filtro.sesionwhatsapp_set.filter(status=True).order_by('proveedor', 'nombre'))
                            ok_chat, enc_chat = get_encrypt(filtro.id)
                            data['chat_url'] = f'/crm/entrenamiento/chat/{enc_chat}/' if ok_chat else ''
                            data['puede_conexiones'] = puede_abrir_ruta(request.user, '/whatsapp/sesiones/')
                            data['filas_canales'] = filas_de_canales(filtro, request.user)
                            data['modos_cuenta'] = list(NOMBRE_MODO.items())
                        return render(request, 'crm/entrenamiento/agente/form_pagina.html', data)
                    except AgentesIA.DoesNotExist:
                        messages.error(request, "Agente no encontrado")
                        return redirect(request.path)
                elif action == 'auditoria_historial':
                    try:
                        pk = int(request.GET['id'])
                        agente = AgentesIA.objects.get(pk=pk, perfil=perfil)
                        historial = AuditoriaAgenteIA.objects.filter(agente=agente).order_by('-fecha')[:20]
                        data_rows = []
                        for a in historial:
                            data_rows.append(_sin_ia_para(request, {
                                'id': a.id,
                                'fecha': a.fecha.strftime('%d/%m/%Y %H:%M'),
                                'estado': a.get_estado_display(),
                                'estado_raw': a.estado,
                                'modelo': a.modelo_usado or '',
                                'tokens': a.tokens_usados,
                                'usuario': str(a.usuario) if a.usuario else '',
                                'resumen': (a.razonamiento or '')[:150],
                            }))
                        return JsonResponse({'result': True, 'historial': data_rows})
                    except Exception as ex:
                        return JsonResponse({'result': False, 'message': str(ex)})
                elif action == 'auditoria_detalle':
                    try:
                        pk = int(request.GET['id'])
                        auditoria = AuditoriaAgenteIA.objects.select_related('agente__perfil').get(pk=pk, agente__perfil=perfil)
                        return JsonResponse(_sin_ia_para(request, {
                            'result': True,
                            'auditoria_id': auditoria.id,
                            'estado': auditoria.estado,
                            'estado_display': auditoria.get_estado_display(),
                            'razonamiento': auditoria.razonamiento or '',
                            'sugerencias': auditoria.sugerencias or {},
                            'metricas': auditoria.metricas or {},
                            'snapshot_prompt': auditoria.snapshot_prompt or '',
                            'snapshot_contexto': auditoria.snapshot_contexto or '',
                            'aplicaciones': auditoria.aplicaciones or {},
                            'fecha': auditoria.fecha.strftime('%d/%m/%Y %H:%M'),
                            'tokens': auditoria.tokens_usados,
                            'modelo': auditoria.modelo_usado or '',
                        }))
                    except Exception as ex:
                        return JsonResponse({'result': False, 'message': _error_ia(request, str(ex))})
                elif action == 'vercontexto':
                    try:
                        pk = int(request.GET['id'])
                        filtro = AgentesIA.objects.get(pk=pk, perfil=perfil)
                        contexto = filtro.contexto_estatico or ''
                        prompt_tpl = filtro.prompt_template or ''

                        # ── FAQs aprobadas (top-N se inyectan al prompt) ──
                        # Cascada del Centro de IA: NULL en el agente = heredar.
                        from crm.ia_config import parametros_efectivos
                        _params_ia = parametros_efectivos(agente=filtro)
                        top_n = int(_params_ia.get('faqs_en_prompt') or 0)
                        faqs_aprob_qs = filtro.faqs.filter(status=True, estado='aprobada').order_by('-prioridad', '-fecha_registro')
                        faqs_aprob_total = faqs_aprob_qs.count()
                        faqs_top = list(faqs_aprob_qs[:top_n].values(
                            'id', 'pregunta', 'respuesta', 'prioridad', 'hits', 'origen'
                        ))
                        faqs_pend = filtro.faqs.filter(status=True, estado='pendiente').count()

                        # Construir el bloque FAQ tal como se inyecta en el prompt
                        bloque_faq = ''
                        if faqs_top:
                            lineas = ['## Preguntas frecuentes ##']
                            for f in faqs_top:
                                p = (f['pregunta'] or '').strip().replace('\n', ' ')[:300]
                                r = (f['respuesta'] or '').strip().replace('\n', ' ')[:500]
                                if p and r:
                                    lineas.append(f"Q: {p}\nA: {r}")
                            lineas.append('## fin FAQ ##')
                            bloque_faq = '\n'.join(lineas)

                        # ── Herramientas (tool-calling) ───────────────────
                        herramientas_data = list(
                            filtro.herramientas.filter(status=True).order_by('-activo', 'nombre')
                            .values('id', 'nombre', 'nombre_amigable', 'descripcion',
                                    'metodo', 'url', 'ubicacion_params', 'parametros',
                                    'activo', 'timeout')
                        )
                        herramientas_activas = sum(1 for h in herramientas_data if h['activo'])

                        # ── Prompt preview: muestra el prompt exacto que recibe el LLM
                        # (con FAQ anteponido al contexto, igual que en _construir_contexto)
                        contexto_con_faq = contexto
                        if bloque_faq:
                            contexto_con_faq = f"{bloque_faq}\n\n{contexto}" if contexto else bloque_faq
                        prompt_preview = ''
                        try:
                            _ctx_for_preview = contexto_con_faq[:5000] + ('\n…[truncado]…' if len(contexto_con_faq) > 5000 else '')
                            # Sustituimos TODAS las variables que inyecta `_formatear_prompt` del consultor,
                            # asi el preview refleja exactamente lo que el LLM recibira en runtime —
                            # incluyendo persona (nombre_bot, personalidad, tono, estilo) que antes quedaban
                            # como placeholder crudo en el preview.
                            _substituciones = {
                                '{context}':            _ctx_for_preview,
                                '{descripcion_agente}': filtro.descripcion or '',
                                '{contexto_extra}':     '[Historial de la conversación irá aquí]',
                                '{question}':           '[Pregunta del usuario irá aquí]',
                                '{nombre_bot}':         getattr(filtro, 'nombre_bot', '') or 'Asistente',
                                '{personalidad}':       getattr(filtro, 'personalidad', '') or '(sin personalidad definida)',
                                '{tono}':               getattr(filtro, 'tono', '') or 'amigable',
                                '{estilo_escritura}':   getattr(filtro, 'estilo_escritura', '') or '(estilo natural, mensajes cortos)',
                                '{contacto_nombre}':    'Juan Perez',
                                '{hora_local}':         'martes 15:30',
                                '{primera_vez_hoy}':    'false',
                                '{estado_animo}':       'neutral',
                                '{guia_animo}':         'tono natural',
                                '{historial_contacto}': '[Sin historial persistente]',
                            }
                            prompt_preview = prompt_tpl
                            for placeholder, valor in _substituciones.items():
                                prompt_preview = prompt_preview.replace(placeholder, valor)
                        except Exception:
                            prompt_preview = prompt_tpl

                        detalles = list(filtro.detalleagentesai_set.filter(status=True).values(
                            'tipo', 'archivo', 'enlace', 'descripcion'
                        ))
                        return JsonResponse({
                            "result": True,
                            "nombre": filtro.nombre,
                            "descripcion": filtro.descripcion or '',
                            "chars_contexto": len(contexto),
                            "chars_prompt": len(prompt_tpl),
                            "contexto": contexto,
                            "prompt_preview": prompt_preview,
                            "tiene_faiss": bool(filtro.vectorstore_path),
                            "modo": "estatico" if contexto and not filtro.vectorstore_path else ("faiss" if filtro.vectorstore_path else "sin_datos"),
                            "detalles_count": len(detalles),
                            "detalles": detalles,
                            # ── Nuevo: FAQs activas en el agente ───────────
                            "faqs_top_n": top_n,
                            "faqs_top": faqs_top,
                            "faqs_aprobadas_total": faqs_aprob_total,
                            "faqs_pendientes": faqs_pend,
                            "faqs_bloque_preview": bloque_faq,
                            # ── Nuevo: Herramientas tool-calling ───────────
                            "herramientas": herramientas_data,
                            "herramientas_activas": herramientas_activas,
                            "herramientas_total": len(herramientas_data),
                            # ── Enlaces API externas ─────────────────────
                            "num_enlaces_api": filtro.detalleagentesai_set.filter(status=True, tipo=1, enlace__isnull=False).count(),
                            # ── Config efectiva del agente (para el flujo de lectura) ──
                            # Valores ya resueltos por la cascada del Centro de IA,
                            # no los crudos: un NULL significa heredar, no cero.
                            "cfg_history_turns": _params_ia.get('cfg_history_turns'),
                            "cfg_max_context_chars": _params_ia.get('cfg_max_context_chars'),
                            "cfg_faiss_k": _params_ia.get('cfg_faiss_k'),
                        })
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                if action == 'preview_optimizar_agentes':
                    # Preview: muestra agente por agente qué cambiaría al ejecutar
                    # la optimizacion de defaults. No modifica nada en DB.
                    _reglas = [
                        ('cfg_history_turns',    10,   5),
                        ('cfg_user_snippet',     300,  150),
                        ('cfg_ai_snippet',       800,  400),
                        ('cfg_max_static_chars', 2000, 1200),
                        ('faqs_en_prompt',       10,   5),
                    ]
                    qs_base = AgentesIA.objects.filter(perfil=perfil, status=True).order_by('nombre')
                    filas = []
                    total_cambios = 0
                    for ag in qs_base:
                        cambios_ag = []
                        for campo, viejo, nuevo in _reglas:
                            actual = getattr(ag, campo, None)
                            cambiara = (actual == viejo)
                            if cambiara:
                                total_cambios += 1
                            cambios_ag.append({
                                'campo':    campo,
                                'antes':    actual,
                                'despues':  nuevo if cambiara else actual,
                                'cambia':   cambiara,
                            })
                        filas.append({
                            'id':       ag.id,
                            'nombre':   ag.nombre or '(sin nombre)',
                            'cambios':  cambios_ag,
                            'n_cambios': sum(1 for c in cambios_ag if c['cambia']),
                        })
                    agentes_con_cambios = sum(1 for f in filas if f['n_cambios'] > 0)
                    return JsonResponse({
                        'result':               True,
                        'filas':                filas,
                        'total_agentes':        len(filas),
                        'agentes_con_cambios':  agentes_con_cambios,
                        'total_cambios':        total_cambios,
                        'reglas':               [
                            {'campo': c, 'viejo': v, 'nuevo': n} for c, v, n in _reglas
                        ],
                    })
                if action == 'simular_prompt':
                    # Construye el prompt REAL que se enviaría al LLM para la
                    # pregunta dada, usando el mismo pipeline que runtime
                    # (_construir_contexto + _formatear_prompt de AgenteConsultor).
                    # NO invoca al LLM — solo arma el payload y lo devuelve.
                    try:
                        from types import SimpleNamespace
                        from agents_ai.agente_consultor import AgenteConsultor
                        from core.constantes import PROMPT_TEMPLATES as _PTS_SIM

                        pk = int(request.GET['id'])
                        pregunta = (request.GET.get('pregunta') or '').strip()
                        if not pregunta:
                            return JsonResponse({'result': False, 'message': 'Ingresa una pregunta de ejemplo.'})

                        agente = AgentesIA.objects.get(pk=pk, perfil=perfil)
                        apikey_obj = agente.apikey_activa()
                        if not apikey_obj:
                            return JsonResponse({'result': False, 'message': 'El agente no tiene API Key activa — necesaria para cargar el vectorstore.'})

                        vs_path = os.path.join(settings.MEDIA_ROOT, agente.vectorstore_path) if agente.vectorstore_path else None
                        vs_enlaces_path = (
                            os.path.join(settings.MEDIA_ROOT, agente.vectorstore_enlaces_path)
                            if agente.vectorstore_enlaces_path else None
                        )
                        prompt_tpl = (agente.prompt_template or '').strip() or _PTS_SIM.get('es', '')

                        fake_conv = SimpleNamespace(id=f"sim-prompt-{agente.id}-{request.user.id}", contacto=None)
                        consultor = AgenteConsultor(
                            vectorstore_path=vs_path, vectorstore_enlaces_path=vs_enlaces_path,
                            provider=apikey_obj.proveedor, apikey=apikey_obj.descripcion,
                            model_name=(apikey_obj.modelo or None),
                            conversacion=fake_conv,
                            prompt_template_text=prompt_tpl,
                            contexto_estatico=agente.contexto_estatico or None,
                            perfil=agente.perfil, agente=agente,
                            base_url=(getattr(apikey_obj, 'base_url', '') or None),
                        )

                        contexto, sin_datos = consultor._construir_contexto(pregunta, "")
                        prompt_final = consultor._formatear_prompt(pregunta, contexto, agente.descripcion or '', "")

                        return JsonResponse(_sin_ia_para(request, {
                            'result':         True,
                            'prompt_real':    prompt_final,
                            'contexto':       contexto,
                            'chars_prompt':   len(prompt_final),
                            'chars_contexto': len(contexto),
                            'sin_datos':      sin_datos,
                            'faqs_usadas':    list(consultor._faq_ids_usadas or []),
                            'modelo':         apikey_obj.modelo or consultor.model_name,
                            'provider':       apikey_obj.proveedor,
                            'tiene_faiss':    bool(vs_path),
                        }))
                    except Exception as ex:
                        return JsonResponse({'result': False, 'message': _error_ia(request, f'Error al simular: {ex}')})
                if action == 'herramienta_form':
                    try:
                        from crm.forms import HerramientaAgenteForm
                        from crm.models import HerramientaAgente as _HA
                        agente_id = int(request.GET.get('agente_id') or 0)
                        agente = AgentesIA.objects.get(pk=agente_id, perfil=perfil)
                        pk = request.GET.get('id')
                        herramienta = _HA.objects.get(pk=int(pk), agente=agente) if pk else None
                        form = HerramientaAgenteForm(instance=herramienta)
                        data_ctx = dict(data)
                        data_ctx['form'] = form
                        data_ctx['herramienta'] = herramienta
                        data_ctx['agente'] = agente
                        # Pasar el valor Python crudo — json_script en el template se encarga de serializar
                        data_ctx['parametros_init'] = herramienta.parametros if herramienta else []
                        data_ctx['headers_init'] = herramienta.headers if herramienta else {}
                        template = get_template("crm/entrenamiento/herramienta/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data_ctx)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                if action == 'herramienta_lista':
                    try:
                        agente_id = int(request.GET.get('agente_id') or 0)
                        agente = AgentesIA.objects.get(pk=agente_id, perfil=perfil)
                        data_ctx = dict(data)
                        data_ctx['agente'] = agente
                        data_ctx['herramientas'] = agente.herramientas.filter(status=True).order_by('nombre')
                        # Catálogo de departamentos del usuario para el modal
                        # "Regenerar desde depto" del editor de herramientas.
                        from crm.models import DepartamentoChatBot
                        data_ctx['deptos_disponibles_regen'] = DepartamentoChatBot.objects.filter(
                            status=True,
                        ).order_by('nombre')
                        template = get_template("crm/entrenamiento/herramienta/lista.html")
                        return JsonResponse({"result": True, 'data': template.render(data_ctx)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                if action == 'herramienta_templates':
                    try:
                        from crm.herramienta_templates import HERRAMIENTA_TEMPLATES
                        return JsonResponse({'result': True, 'templates': HERRAMIENTA_TEMPLATES})
                    except Exception as ex:
                        return JsonResponse({'result': False, 'message': str(ex)})
                if action == 'herramienta_logs_lista':
                    try:
                        from crm.models import HerramientaAgente as _HA, LogHerramientaAgente as _HL
                        from django.utils.dateparse import parse_date
                        from django.db.models import Count, Avg, Sum
                        import datetime
                        agente_id = int(request.GET.get('agente_id') or 0)
                        agente = AgentesIA.objects.get(pk=agente_id, perfil=perfil)
                        herramienta_id = request.GET.get('herramienta_id') or ''
                        estado = (request.GET.get('estado') or '').strip()
                        hoy = datetime.date.today()
                        fi = parse_date(request.GET.get('fecha_inicio') or '') or (hoy - datetime.timedelta(days=6))
                        ff = parse_date(request.GET.get('fecha_fin') or '') or hoy
                        qs = _HL.objects.filter(
                            herramienta__agente=agente,
                            fecha__date__gte=fi, fecha__date__lte=ff,
                        ).select_related('herramienta', 'conversacion__contacto')
                        if herramienta_id and str(herramienta_id).isdigit():
                            qs = qs.filter(herramienta_id=int(herramienta_id))
                        if estado == 'ok':
                            qs = qs.filter(exito=True)
                        elif estado == 'error':
                            qs = qs.filter(exito=False)
                        total = qs.count()
                        qs = qs.order_by('-fecha')[:200]
                        resumen = _HL.objects.filter(
                            herramienta__agente=agente,
                            fecha__date__gte=fi, fecha__date__lte=ff,
                        ).aggregate(
                            total=Count('id'),
                            exitos=Count('id', filter=models.Q(exito=True)),
                            errores=Count('id', filter=models.Q(exito=False)),
                            duracion_prom=Avg('duracion_ms'),
                        )
                        data_ctx = dict(data)
                        data_ctx['agente'] = agente
                        data_ctx['logs'] = qs
                        data_ctx['total_matches'] = total
                        data_ctx['resumen'] = resumen
                        data_ctx['herramientas'] = agente.herramientas.filter(status=True).order_by('nombre')
                        data_ctx['f_herramienta_id'] = str(herramienta_id)
                        data_ctx['f_estado'] = estado
                        data_ctx['f_fecha_inicio'] = str(fi)
                        data_ctx['f_fecha_fin'] = str(ff)
                        template = get_template("crm/entrenamiento/herramienta/logs.html")
                        return JsonResponse({"result": True, 'data': template.render(data_ctx)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                if action == 'herramienta_log_detalle':
                    try:
                        from crm.models import LogHerramientaAgente as _HL
                        log_id = int(request.GET.get('id') or 0)
                        lg = _HL.objects.select_related(
                            'herramienta__agente__perfil', 'conversacion__contacto'
                        ).get(pk=log_id, herramienta__agente__perfil=perfil)
                        contacto = ''
                        if lg.conversacion and lg.conversacion.contacto:
                            c = lg.conversacion.contacto
                            contacto = f"{c} ({getattr(c, 'numero_telefono', '') or ''})"
                        return JsonResponse({
                            'result': True,
                            'id': lg.id,
                            'fecha': lg.fecha.strftime('%d/%m/%Y %H:%M:%S') if lg.fecha else '',
                            'herramienta': lg.herramienta.nombre_amigable,
                            'slug': lg.herramienta.nombre,
                            'metodo': lg.herramienta.metodo,
                            'url': lg.request_url,
                            'params': lg.request_params or {},
                            'status': lg.response_status,
                            'exito': lg.exito,
                            'duracion_ms': lg.duracion_ms,
                            'response_body': lg.response_body or '',
                            'error_mensaje': lg.error_mensaje or '',
                            'contacto': contacto,
                            'conversacion_id': lg.conversacion_id or None,
                        })
                    except Exception as ex:
                        return JsonResponse({'result': False, 'message': str(ex)})
                if action == 'faq_lista':
                    try:
                        agente_id = int(request.GET.get('agente_id') or 0)
                        agente = AgentesIA.objects.get(pk=agente_id, perfil=perfil)
                        estado_filtro = (request.GET.get('estado') or '').strip()
                        qs = agente.faqs.filter(status=True)
                        if estado_filtro in ('pendiente', 'aprobada', 'desactivada'):
                            qs = qs.filter(estado=estado_filtro)
                        qs = qs.select_related('conversacion_origen', 'mensaje_origen', 'auditoria_origen').order_by('-prioridad', '-fecha_registro')
                        contadores = {
                            'pendiente':   agente.faqs.filter(status=True, estado='pendiente').count(),
                            'aprobada':    agente.faqs.filter(status=True, estado='aprobada').count(),
                            'desactivada': agente.faqs.filter(status=True, estado='desactivada').count(),
                        }
                        data_ctx = dict(data)
                        data_ctx['agente'] = agente
                        data_ctx['faqs'] = qs
                        data_ctx['estado_filtro'] = estado_filtro
                        data_ctx['contadores'] = contadores
                        template = get_template("crm/entrenamiento/faq/lista.html")
                        return JsonResponse({"result": True, 'data': template.render(data_ctx)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                if action == 'faq_form':
                    try:
                        from crm.forms import FaqAgenteForm
                        from crm.models import FaqAgente as _FA
                        agente_id = int(request.GET.get('agente_id') or 0)
                        agente = AgentesIA.objects.get(pk=agente_id, perfil=perfil)
                        pk = request.GET.get('id')
                        faq = _FA.objects.get(pk=int(pk), agente=agente) if pk else None
                        form = FaqAgenteForm(instance=faq)
                        data_ctx = dict(data)
                        data_ctx['form'] = form
                        data_ctx['faq'] = faq
                        data_ctx['agente'] = agente
                        template = get_template("crm/entrenamiento/faq/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data_ctx)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                if action == 'addapikey':
                    try:
                        data["form"] = ApiKeyIAForm()
                        template = get_template("crm/entrenamiento/apikey/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'changeapikey':
                    try:
                        pk = int(request.GET['id'])
                        filtro = claves_asignables(request.user).get(pk=pk)
                        data["filtro"] = filtro
                        data["form"] = ApiKeyIAForm(instance=filtro)
                        template = get_template("crm/entrenamiento/apikey/form.html")
                        return JsonResponse({"result": True, 'data': template.render(data)})
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})
                elif action == 'eval_datos':
                    try:
                        from crm.models import PreguntaEvaluacionAgente, EvaluacionAgente
                        filtro = AgentesIA.objects.get(pk=int(request.GET['id']), perfil=perfil)
                        preguntas = list(
                            PreguntaEvaluacionAgente.objects
                            .filter(agente=filtro, status=True)
                            .values('id', 'pregunta', 'criterio')
                        )
                        historial = [
                            {
                                'id': e.id,
                                'fecha': e.fecha_registro.strftime('%d/%m/%Y %H:%M') if e.fecha_registro else '',
                                'score': float(e.score),
                                'aprobadas': e.aprobadas,
                                'total': e.total_preguntas,
                            }
                            for e in EvaluacionAgente.objects.filter(agente=filtro, status=True)[:10]
                        ]
                        ultima = EvaluacionAgente.objects.filter(agente=filtro, status=True).first()
                        return JsonResponse({
                            'result': True,
                            'agente': filtro.nombre,
                            'preguntas': preguntas,
                            'historial': historial,
                            'ultima_resultados': (ultima.resultados if ultima else []),
                        })
                    except Exception as ex:
                        return JsonResponse({'result': False, 'message': str(ex)})

                elif action == 'rag_inspeccionar':
                    try:
                        from django.core.cache import cache as _cache
                        filtro = AgentesIA.objects.get(pk=int(request.GET['id']), perfil=perfil)
                        q = (request.GET.get('q') or '').strip()
                        _errores_entrenamiento = _cache.get(f'entrenamiento_errores_{filtro.id}') or []

                        detalles = []
                        for d in filtro.detalleagentesai_set.filter(status=True):
                            detalles.append({
                                'id': d.id,
                                'tipo': d.get_tipo_display(),
                                'enlace': d.enlace or '',
                                'archivo': os.path.basename(d.archivo.name) if d.archivo else '',
                                'descripcion': (d.descripcion or '')[:160],
                            })

                        embeddings = None
                        apikey_obj = filtro.apikey_activa()
                        if apikey_obj:
                            try:
                                from agents_ai.providers import get_provider
                                embeddings = get_provider(apikey_obj.proveedor).get_embeddings(
                                    apikey_obj.descripcion,
                                    base_url=(getattr(apikey_obj, 'base_url', '') or None),
                                )
                            except Exception:
                                embeddings = None

                        def _inspeccionar_vs(path_abs):
                            resultado = {'chunks_total': 0, 'muestra': []}
                            if not (path_abs and os.path.exists(os.path.join(path_abs, 'index.faiss')) and embeddings):
                                return resultado
                            from itertools import islice
                            from agents_ai.consultor.retrieval import _get_vectorstore_cached
                            vs = _get_vectorstore_cached(path_abs, embeddings)
                            if vs is None:
                                return resultado
                            docstore_dict = getattr(getattr(vs, 'docstore', None), '_dict', {}) or {}
                            resultado['chunks_total'] = len(docstore_dict)
                            if q:
                                encontrados = vs.similarity_search(q, k=5)
                            else:
                                encontrados = list(islice(docstore_dict.values(), 10))
                            resultado['muestra'] = [
                                {
                                    'contenido': (getattr(doc, 'page_content', '') or '')[:600],
                                    'metadata': {k: str(v)[:120] for k, v in (getattr(doc, 'metadata', {}) or {}).items()},
                                }
                                for doc in encontrados
                            ]
                            return resultado

                        vs_path = os.path.join(settings.MEDIA_ROOT, filtro.vectorstore_path) if filtro.vectorstore_path else ''
                        conocimiento = _inspeccionar_vs(vs_path)

                        from agents_ai.memoria.rag_conversaciones import ruta_memoria_agente
                        memoria = _inspeccionar_vs(ruta_memoria_agente(filtro.id))

                        return JsonResponse({
                            'result': True,
                            'agente': filtro.nombre,
                            'busqueda': q,
                            'modo': 'FAISS' if filtro.vectorstore_path else ('Contexto estático' if filtro.contexto_estatico else 'Sin conocimiento'),
                            'contexto_estatico_chars': len(filtro.contexto_estatico or ''),
                            'faqs_aprobadas': filtro.faqs.filter(estado='aprobada', status=True).count(),
                            'fuentes': detalles,
                            'conocimiento': conocimiento,
                            'memoria': memoria,
                            'embeddings_ok': embeddings is not None,
                            'errores_entrenamiento': _errores_entrenamiento,
                        })
                    except Exception as ex:
                        return JsonResponse({'result': False, 'message': str(ex)})

                elif action == 'rag_ver_data':
                    try:
                        filtro = AgentesIA.objects.get(pk=int(request.GET['id']), perfil=perfil)
                    except (AgentesIA.DoesNotExist, KeyError, ValueError):
                        return JsonResponse({'result': False, 'message': 'Agente no encontrado.'})

                    from agents_ai import weaviate_rag as _wv
                    from agents_ai import indexador_conocimiento as _idx

                    weaviate_ok = True
                    weaviate_error = ''
                    total_tenant = 0
                    fuentes_por_source = {}
                    try:
                        _cli = _wv.get_client()
                        try:
                            if not _cli.is_ready():
                                weaviate_ok = False
                                weaviate_error = 'Weaviate respondió pero no está listo (not ready).'
                        finally:
                            _cli.close()
                    except Exception as _exc:
                        weaviate_ok = False
                        weaviate_error = str(_exc)

                    if weaviate_ok:
                        try:
                            total_tenant = _wv.contar(filtro.id)
                            for _f in _wv.resumen_fuentes(filtro.id):
                                fuentes_por_source[_f.get('source')] = _f.get('count', 0)
                        except Exception as _exc:
                            weaviate_error = str(_exc)

                    documentos = []
                    for d in filtro.detalleagentesai_set.filter(status=True).order_by('-id'):
                        if d.tipo == 2 and d.archivo:
                            nombre = os.path.basename(d.archivo.name)
                            try:
                                download_url = d.archivo.url
                            except Exception:
                                download_url = ''
                        elif d.tipo == 1:
                            nombre = d.enlace or '(enlace)'
                            download_url = ''
                        else:
                            nombre = 'Texto directo'
                            download_url = ''

                        texto = ''
                        if d.tipo in (2, 3):
                            try:
                                texto, _cat = _idx._extraer_detalle(d)
                            except Exception as _exc:
                                texto = ''
                        texto = texto or ''

                        documentos.append({
                            'id': d.id,
                            'tipo': d.get_tipo_display(),
                            'tipo_raw': d.tipo,
                            'nombre': nombre,
                            'download_url': download_url,
                            'texto_chars': len(texto),
                            'texto_preview': texto[:800],
                            'extraccion_ok': bool(texto.strip()) if d.tipo in (2, 3) else True,
                            'chunks': fuentes_por_source.get(f'panel_detalle_{d.id}', 0),
                        })

                    est = (filtro.contexto_estatico or '').strip()
                    return JsonResponse({
                        'result': True,
                        'agente': filtro.nombre,
                        'weaviate_ok': weaviate_ok,
                        'weaviate_error': weaviate_error,
                        'total_tenant': total_tenant,
                        'documentos': documentos,
                        'contexto_estatico_chars': len(est),
                        'contexto_estatico_preview': est[:800],
                        'contexto_estatico_chunks': fuentes_por_source.get('contexto_estatico', 0),
                    })

                elif action == 'consumo_apikey':
                    try:
                        from django.db.models import Sum, Count
                        from django.db.models.functions import TruncDate
                        from django.utils.dateparse import parse_date
                        import datetime

                        pk = int(request.GET['id'])
                        apikey = ApiKeyIA.objects.get(pk=pk, perfil=perfil)

                        # Rango de fechas — default últimos 30 días (usar date.today() sin conversión timezone)
                        hoy = datetime.date.today()
                        fecha_fin   = parse_date(request.GET.get('fecha_fin', ''))   or hoy
                        fecha_inicio = parse_date(request.GET.get('fecha_inicio', '')) or (hoy - datetime.timedelta(days=29))

                        qs = ConsumoTokenIA.objects.filter(
                            apikey=apikey,
                            fecha__date__gte=fecha_inicio,
                            fecha__date__lte=fecha_fin,
                        )
                        totales = qs.aggregate(
                            total_llamadas=Count('id'),
                            total_entrada=Sum('tokens_entrada'),
                            total_salida=Sum('tokens_salida'),
                            total_tokens=Sum('tokens_total'),
                        )
                        # Agrupar por fecha usando __date (sin conversión timezone)
                        por_dia_qs = (
                            qs.values('fecha__date')
                              .annotate(
                                  llamadas=Count('id'),
                                  entrada=Sum('tokens_entrada'),
                                  salida=Sum('tokens_salida'),
                                  total=Sum('tokens_total'),
                              )
                              .order_by('fecha__date')
                        )
                        por_dia = [
                            {'dia': str(r['fecha__date']), 'llamadas': r['llamadas'],
                             'entrada': r['entrada'] or 0, 'salida': r['salida'] or 0,
                             'total': r['total'] or 0}
                            for r in por_dia_qs
                        ]
                        por_agente = list(
                            qs.filter(agente__isnull=False)
                              .values('agente__nombre')
                              .annotate(
                                  llamadas=Count('id'),
                                  total=Sum('tokens_total'),
                              )
                              .order_by('-total')[:10]
                        )
                        por_origen_qs = (
                            qs.exclude(origen='').exclude(origen__isnull=True)
                              .values('origen')
                              .annotate(llamadas=Count('id'), total=Sum('tokens_total'))
                              .order_by('-total')
                        )
                        from agents_ai.consumo import costo_queryset_por_modelo
                        por_modelo = costo_queryset_por_modelo(qs)
                        costo_total = round(sum(f['costo_usd'] for f in por_modelo), 4)
                        ORIGEN_LABELS = dict(ConsumoTokenIA._meta.get_field('origen').choices)
                        return JsonResponse({
                            'result': True,
                            'apikey_alias': str(apikey),
                            'fecha_inicio': str(fecha_inicio),
                            'fecha_fin': str(fecha_fin),
                            'totales': {
                                'llamadas': totales['total_llamadas'] or 0,
                                'entrada': totales['total_entrada'] or 0,
                                'salida': totales['total_salida'] or 0,
                                'total': totales['total_tokens'] or 0,
                                'costo_usd': costo_total,
                            },
                            'por_modelo': por_modelo,
                            'por_dia': por_dia,
                            'por_agente': [
                                {'agente': r['agente__nombre'], 'llamadas': r['llamadas'], 'total': r['total'] or 0}
                                for r in por_agente
                            ],
                            'por_origen': [
                                {'origen': r['origen'], 'label': str(ORIGEN_LABELS.get(r['origen'], r['origen'])),
                                 'llamadas': r['llamadas'], 'total': r['total'] or 0}
                                for r in por_origen_qs
                            ],
                        })
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})

                elif action == 'consumo_detalle':
                    try:
                        from django.utils.dateparse import parse_date
                        import datetime
                        pk = int(request.GET['id'])
                        apikey = ApiKeyIA.objects.get(pk=pk, perfil=perfil)
                        qs = ConsumoTokenIA.objects.filter(apikey=apikey)
                        dia = request.GET.get('dia')
                        origen = request.GET.get('origen')
                        fecha_inicio = request.GET.get('fecha_inicio')
                        fecha_fin = request.GET.get('fecha_fin')
                        if dia:
                            d = parse_date(dia)
                            if d:
                                qs = qs.filter(fecha__date=d)
                        else:
                            hoy = datetime.date.today()
                            fi = parse_date(fecha_inicio or '') or (hoy - datetime.timedelta(days=29))
                            ff = parse_date(fecha_fin or '') or hoy
                            qs = qs.filter(fecha__date__gte=fi, fecha__date__lte=ff)
                        if origen:
                            qs = qs.filter(origen=origen)
                        registros = qs.order_by('-fecha')[:100].values(
                            'id', 'fecha', 'tokens_entrada', 'tokens_salida', 'tokens_total',
                            'modelo', 'origen', 'prompt_preview', 'agente__nombre',
                        )
                        from agents_ai.consumo import costo_usd as _costo_usd
                        ORIGEN_LABELS = dict(ConsumoTokenIA._meta.get_field('origen').choices)
                        return JsonResponse({
                            'result': True,
                            'registros': [
                                {
                                    'id': r['id'],
                                    'fecha': r['fecha'].strftime('%d/%m/%Y %H:%M:%S') if r['fecha'] else '',
                                    'tokens_entrada': r['tokens_entrada'] or 0,
                                    'tokens_salida': r['tokens_salida'] or 0,
                                    'tokens_total': r['tokens_total'] or 0,
                                    'modelo': r['modelo'] or '',
                                    'origen': r['origen'] or '',
                                    'origen_label': str(ORIGEN_LABELS.get(r['origen'], r['origen'] or '')),
                                    'prompt_preview': r['prompt_preview'] or '',
                                    'agente': r['agente__nombre'] or '',
                                    'costo_usd': _costo_usd(r['modelo'], r['tokens_entrada'], r['tokens_salida']),
                                }
                                for r in registros
                            ],
                            'total': qs.count(),
                        })
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})

                elif action == 'uso_webservice':
                    try:
                        from django.db.models import Sum, Count
                        from django.utils.dateparse import parse_date
                        from whatsapp.models import TrazaMensajeIA
                        import datetime, json as _json

                        pk = int(request.GET['id'])
                        apikey = ApiKeyIA.objects.get(pk=pk, perfil=perfil)
                        hoy = datetime.date.today()
                        fecha_fin = parse_date(request.GET.get('fecha_fin', '')) or hoy
                        fecha_inicio = parse_date(request.GET.get('fecha_inicio', '')) or (hoy - datetime.timedelta(days=29))

                        WS_ETAPAS = ('ws_request', 'ws_respuesta', 'ws_sin_agente', 'ws_error')
                        base_qs = TrazaMensajeIA.objects.filter(
                            apikey=apikey,
                            etapa__in=WS_ETAPAS,
                            fecha__date__gte=fecha_inicio,
                            fecha__date__lte=fecha_fin,
                        )

                        totales = {
                            'llamadas': base_qs.filter(etapa='ws_request').count(),
                            'exitosas': base_qs.filter(etapa='ws_respuesta').count(),
                            'errores':  base_qs.filter(etapa='ws_error').count(),
                            'sin_agente': base_qs.filter(etapa='ws_sin_agente').count(),
                        }

                        # Top IPs (desde ws_request, parseando detalle JSON)
                        ip_counter = {}
                        for t in base_qs.filter(etapa='ws_request').only('detalle'):
                            try:
                                d = _json.loads(t.detalle) if t.detalle else {}
                            except Exception:
                                continue
                            ip = (d.get('ip') or '').strip() or 'desconocida'
                            rec = ip_counter.setdefault(ip, {'ip': ip, 'llamadas': 0, 'ua': ''})
                            rec['llamadas'] += 1
                            if not rec['ua'] and d.get('user_agent'):
                                rec['ua'] = (d.get('user_agent') or '')[:80]
                        top_ips = sorted(ip_counter.values(), key=lambda r: -r['llamadas'])[:10]

                        # Últimas interacciones: emparejar ws_request ↔ ws_respuesta/ws_error por proximidad
                        eventos = list(
                            base_qs.order_by('-fecha', '-id').values(
                                'id', 'fecha', 'etapa', 'nivel', 'detalle', 'latencia_ms',
                            )[:80]
                        )
                        # Pares: cada respuesta/error se empareja con el request más cercano anterior (misma ip+session si posible)
                        requests_map = {}  # (ip, session_id) → último request no consumido
                        interacciones = []
                        for ev in sorted(eventos, key=lambda e: e['fecha']):
                            try:
                                det = _json.loads(ev['detalle']) if ev['detalle'] else {}
                            except Exception:
                                det = {}
                            key = (det.get('ip') or '', det.get('session_id') or '')
                            if ev['etapa'] == 'ws_request':
                                requests_map[key] = {'ev': ev, 'det': det}
                            else:
                                par = requests_map.pop(key, None)
                                if par is None:
                                    req_det = {}
                                    req_ev = None
                                else:
                                    req_det = par['det']
                                    req_ev = par['ev']
                                interacciones.append({
                                    '_ts': ev['fecha'],
                                    'fecha': ev['fecha'].strftime('%d/%m/%Y %H:%M:%S') if ev['fecha'] else '',
                                    'ip': det.get('ip') or req_det.get('ip') or '',
                                    'user_agent': (det.get('user_agent') or req_det.get('user_agent') or '')[:120],
                                    'session_id': det.get('session_id') or req_det.get('session_id') or '',
                                    'agente': det.get('agente_nombre') or req_det.get('agente_nombre') or '',
                                    'tipo': det.get('tipo') or req_det.get('tipo') or '',
                                    'modelo': det.get('modelo') or req_det.get('modelo') or '',
                                    'mensaje': (det.get('mensaje_preview') or req_det.get('mensaje_preview') or '')[:300],
                                    'respuesta': (det.get('respuesta_preview') or '')[:500],
                                    'tokens_total': (det.get('tokens') or {}).get('total') if isinstance(det.get('tokens'), dict) else 0,
                                    'tokens_entrada': (det.get('tokens') or {}).get('entrada') if isinstance(det.get('tokens'), dict) else 0,
                                    'tokens_salida': (det.get('tokens') or {}).get('salida') if isinstance(det.get('tokens'), dict) else 0,
                                    'latencia_ms': ev['latencia_ms'] or 0,
                                    'estado': ev['etapa'],  # ws_respuesta | ws_error | ws_sin_agente
                                    'error': det.get('exc') or det.get('code') or '',
                                })
                        interacciones.sort(key=lambda r: r['_ts'] or datetime.datetime.min, reverse=True)
                        interacciones = interacciones[:15]
                        for r in interacciones:
                            r.pop('_ts', None)

                        return JsonResponse({
                            'result': True,
                            'apikey_alias': str(apikey),
                            'fecha_inicio': str(fecha_inicio),
                            'fecha_fin': str(fecha_fin),
                            'totales': totales,
                            'top_ips': top_ips,
                            'interacciones': interacciones,
                            'trazabilidad_url': f'/whatsapp/trazas/?solo_webservice=1&apikey={apikey.pk}',
                        })
                    except Exception as ex:
                        return JsonResponse({"result": False, 'message': str(ex)})

                elif action == 'alerta_consumo_get':
                    try:
                        pk = int(request.GET['id'])
                        apikey = ApiKeyIA.objects.get(pk=pk, perfil=perfil)
                        try:
                            alerta = apikey.alerta_consumo
                            data_alerta = {
                                'umbral_diario': alerta.umbral_diario,
                                'umbral_mensual': alerta.umbral_mensual,
                                'notificar_a': list(alerta.notificar_a.values_list('id', flat=True)),
                            }
                        except Exception:
                            # DoesNotExist o tabla aún no migrada → devolver defaults
                            data_alerta = {'umbral_diario': 0, 'umbral_mensual': 0, 'notificar_a': []}
                        return JsonResponse(data_alerta)
                    except Exception as ex:
                        return JsonResponse({'umbral_diario': 0, 'umbral_mensual': 0, 'notificar_a': [], 'error': str(ex)})

            agentes = list(perfil.get_agentes())
            for a in agentes:
                ok, enc = get_encrypt(a.id)
                a.chat_url = f'/crm/entrenamiento/chat/{enc}/' if ok else ''
                keys = list(a.apikey.all())
                a.keys_total = len(keys)
                a.keys_activas = sum(1 for k in keys if k.estado)
                # estado: 'ok' → al menos una activa, 'err' → todas inactivas, 'warn' → sin keys
                if not keys:
                    a.estado_agente = 'warn'
                elif a.keys_activas > 0:
                    a.estado_agente = 'ok'
                else:
                    a.estado_agente = 'err'
                # ── Checks de configuración para el card ───────────────
                a.prompt_configurado = bool((a.prompt_template or '').strip())
                a.num_faqs_aprobadas = a.faqs.filter(status=True, estado='aprobada').count()
                a.num_faqs_pendientes = a.faqs.filter(status=True, estado='pendiente').count()
                a.num_herramientas_activas = a.herramientas.filter(status=True, activo=True).count()
                a.num_enlaces_api = a.detalleagentesai_set.filter(status=True, tipo=1, enlace__isnull=False).count()
                a.num_archivos = a.detalleagentesai_set.filter(status=True, tipo=2, archivo__isnull=False).count()
                a.num_textos = a.detalleagentesai_set.filter(status=True, tipo=3).exclude(descripcion__isnull=True).exclude(descripcion='').count()
                # ── Modelos en uso (del apikey, no del agente) ─────────
                modelos_en_uso = []
                for k in keys:
                    if not k.estado:
                        continue
                    mod = (getattr(k, 'modelo', '') or '').strip()
                    prov_lbl = k.get_proveedor_display() if hasattr(k, 'get_proveedor_display') else ''
                    if mod:
                        modelos_en_uso.append({'provider': prov_lbl, 'modelo': mod, 'alias': k.alias or prov_lbl})
                    else:
                        modelos_en_uso.append({'provider': prov_lbl, 'modelo': '(default)', 'alias': k.alias or prov_lbl})
                a.modelos_en_uso = modelos_en_uso
                # ── Sesiones que usan este agente (por canal) ──────────
                sesiones_ag = list(
                    a.sesionwhatsapp_set.filter(status=True, activo=True)
                    .order_by('proveedor', 'nombre')
                )
                a.num_sesiones = len(sesiones_ag)
                a.sesiones_uso = [
                    {'nombre': s.nombre or s.numero, 'canal': s.get_proveedor_display()}
                    for s in sesiones_ag
                ]
                # Columnas «Modo» y «Canales» de la lista (lote 1): todas las cuentas vivas con el asistente.
                a.resumen = canales_y_modo(a.sesionwhatsapp_set.filter(status=True).order_by('proveedor', 'nombre'))
            data['agentes'] = agentes
            data['pestanas'] = pestanas_asistente(request.user, 'asistentes')
            data['pestanas_titulo'] = 'Asistente'
            # «Crear asistente» en ventana (lote 2): `?crear=1` la abre (adonde lleva el asistente guiado viejo).
            from core.constantes import PERSONALIDAD_PRESETS
            data['abrir_crear'] = request.GET.get('crear') == '1'
            data['presets_asistente'] = [(clave, valor['label']) for clave, valor in PERSONALIDAD_PRESETS.items()
                                         if clave != 'personalizado']
            data['apis'] = perfil.get_apis()
            # Usuarios para modal de alertas: solo el equipo (el superusuario, todos), nunca los de otros clientes.
            data['usuarios_sistema'] = _equipo_para_alertas(request.user).order_by('first_name', 'last_name')
    except Exception as ex:
        error_line = sys.exc_info()[-1].tb_lineno
        messages.error(request, f"Error inesperado: {ex} - Línea {error_line}")
        return redirect('/panel/')

    return render(request, 'crm/entrenamiento/form.html', data)
