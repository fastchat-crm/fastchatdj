"""Asistente IA en dos puertas (lote 1 de `.ai/docs/propuesta_asistente_ia.md`, 10-dic-2026).

- `pestanas_asistente` y `pestanas_automatizaciones`: las pestañas que comparten las pantallas de cada puerta. Cada
  pestaña es la pantalla de siempre en su URL (el lienzo de los menús sigue en `/crm/departamentos_chatbots/`); solo
  sale la que el usuario puede abrir según sus roles (tablas de Seguridad), y la activa siempre.
- `canales_y_modo`: columnas «Modo» y «Canales» de la lista de asistentes, leídas de las cuentas que usan el asistente
  (`SesionWhatsApp.agente_ia`, `modo_bot`, `activo`). No escribe nada.
"""

import logging
from types import SimpleNamespace

logger = logging.getLogger(__name__)

MODO_PILOTO = 'Piloto automático'
MODO_APAGADO = 'Apagado'
MODO_SUGERIR_TEXTO = 'Sugerir'

# Qué hace el asistente en una cuenta, según su `modo_bot`: (texto, contesta el asistente).
ATENCION_POR_MODO = {
    'ia': ('Responde el asistente', True),
    'hibrido': ('Menú del chat y luego el asistente', True),
    'tradicional': ('Atiende el menú del chat', False),
    'ninguno': ('Bot apagado', False),
}


def total_asistentes(usuario):
    from .models import AgentesIA
    return AgentesIA.objects.filter(perfil__usuario=usuario, status=True).count()


def total_sistemas(usuario):
    from .permisos_departamento import endpoints_visibles
    return endpoints_visibles(usuario).filter(status=True).count()


def total_menus(usuario):
    from .permisos_departamento import departamentos_visibles
    return departamentos_visibles(usuario).filter(status=True).count()


def total_reglas(usuario):
    from automatizacion.models import Automatizacion
    from whatsapp.permisos_sesion import ve_todo
    reglas = Automatizacion.objects.filter(status=True)
    if not ve_todo(usuario):
        reglas = reglas.filter(usuario=usuario)
    return reglas.count()


PESTANAS_ASISTENTE = (
    ('asistentes', 'Asistentes', 'fa fa-robot', '/crm/entrenamiento/', total_asistentes),
    ('sistemas', 'Sistemas conectados', 'fa fa-plug', '/crm/endpoints_api/', total_sistemas),
)

PESTANAS_AUTOMATIZACIONES = (
    ('menus', 'Menús del chat', 'fa fa-sitemap', '/crm/departamentos_chatbots/', total_menus),
    ('reglas', 'Reglas', 'fa fa-bolt', '/automatizacion/', total_reglas),
)


def _pestanas(usuario, activa, definicion):
    from seguridad.redes import puede_abrir_ruta
    pestanas = []
    for clave, nombre, icono, url, total in definicion:
        if clave != activa and not puede_abrir_ruta(usuario, url):
            continue
        pestanas.append({'clave': clave, 'nombre': nombre, 'icono': icono, 'url': url, 'total': total(usuario),
                         'activa': clave == activa})
    return pestanas


def pestanas_asistente(usuario, activa):
    return _pestanas(usuario, activa, PESTANAS_ASISTENTE)


def pestanas_automatizaciones(usuario, activa):
    return _pestanas(usuario, activa, PESTANAS_AUTOMATIZACIONES)


def canales_y_modo(sesiones):
    """`sesiones`: las cuentas vivas (`status=True`) que tienen el asistente. Devuelve el modo del asistente
    («Piloto automático» si contesta solo en al menos una cuenta encendida; si no, «Sugerir» si deja borradores en
    alguna) y un canal por cuenta con lo que hace ahí."""
    canales = []
    for sesion in sesiones:
        texto, contesta = ATENCION_POR_MODO.get(sesion.modo_bot or 'ia', ATENCION_POR_MODO['ia'])
        sugiere = contesta and es_sugerir(sesion)
        if sugiere:
            texto, contesta = 'Sugiere respuestas: el asesor las revisa y las envía', False
        if not sesion.activo:
            texto, contesta, sugiere = 'Cuenta en pausa', False, False
        canales.append({'nombre': sesion.nombre or sesion.numero or 'Cuenta sin nombre', 'proveedor': sesion.proveedor,
                        'atencion': texto, 'contesta': contesta, 'sugiere': sugiere})
    if any(canal['contesta'] for canal in canales):
        modo = MODO_PILOTO
    elif any(canal['sugiere'] for canal in canales):
        modo = MODO_SUGERIR_TEXTO
    else:
        modo = MODO_APAGADO
    return {'modo': modo, 'piloto': modo == MODO_PILOTO, 'sugerir': modo == MODO_SUGERIR_TEXTO, 'canales': canales}


# ---------------------------------------------------------------------------------------------------------------
# Lote 2: el asistente en una pantalla
# ---------------------------------------------------------------------------------------------------------------

# Campos de la pestaña «Prompt» y de «Avanzado»: solo el perfil Administrador los ve. Si quien guarda no está en ese
# perfil salen del formulario y el asistente conserva lo que tenía (la pantalla del perfil Normal no los manda).
CAMPOS_AVANZADOS = (
    'prompt_template', 'cfg_faiss_k', 'cfg_faiss_fetch_k', 'cfg_max_context_chars', 'cfg_max_static_chars',
    'cfg_history_turns', 'cfg_user_snippet', 'cfg_ai_snippet', 'cfg_max_output_tokens', 'cfg_topic_anchor_chars',
    'memoria_rag_activa', 'humanizar_timing', 'humaniz_chars_burbuja_ideal', 'humaniz_chars_burbuja_max',
    'humaniz_max_burbujas', 'humaniz_lectura_cps', 'humaniz_escritura_cps', 'humaniz_lectura_max_seg',
    'humaniz_escritura_min_seg', 'humaniz_escritura_max_seg',
)
# Acciones que muestran o cambian el prompt: solo en el perfil Administrador (la pantalla del Normal no las ofrece).
ACCIONES_SOLO_ADMINISTRADOR = frozenset({'preview_prompt', 'auditoria_generar', 'auditoria_aplicar',
                                         'auditoria_revertir'})
MENSAJE_SOLO_ADMINISTRADOR = 'Esto se ve en el perfil Administrador.'
# Campos de texto que pantallas viejas no mandan: si no vienen en el POST, se conserva lo guardado.
CAMPOS_SI_VIENEN = ('descripcion',)


def ajustar_formulario_asistente(form, datos_post, es_administrador):
    """Deja en el formulario del asistente solo lo que la pantalla de quien guarda manda."""
    if not es_administrador:
        for campo in CAMPOS_AVANZADOS:
            form.fields.pop(campo, None)
    for campo in CAMPOS_SI_VIENEN:
        if campo not in datos_post:
            form.fields.pop(campo, None)
    return form


ORIGEN_BORRADOR = 'otro'
MAX_FAQS_BORRADOR = 5
LIMITES = {'nombre': 120, 'nombre_bot': 60, 'objetivo': 600, 'mensaje_bienvenida': 600, 'negocio': 6000,
           'pregunta': 300, 'respuesta': 1200}
TEXTO_SIN_IA = ('La IA de la plataforma no está disponible ahora. Puedes completar el asistente a mano y crearlo '
                'igual.')
TEXTO_IA_FALLO = 'La IA no pudo armar la propuesta esta vez. Inténtalo de nuevo o complétala a mano.'


class ErrorAsistente(ValueError):
    pass


def _texto(valor, limite):
    """Texto recortado al límite. Los cortos van en una línea; los largos (negocio, respuestas) conservan sus saltos."""
    if limite <= 600:
        return ' '.join(str(valor or '').split())[:limite].strip()
    return str(valor or '').strip()[:limite]


def _presets_validos():
    from core.constantes import PERSONALIDAD_PRESETS
    return [clave for clave in PERSONALIDAD_PRESETS if clave != 'personalizado']


def normalizar_borrador(datos):
    """Borrador limpio desde lo que propone la IA o lo que el dueño editó: textos recortados, una personalidad válida
    y hasta cinco preguntas con su respuesta."""
    presets = _presets_validos()
    preset = str(datos.get('personalidad_preset') or '').strip()
    faqs = []
    for faq in datos.get('faqs') or []:
        if not isinstance(faq, dict):
            continue
        pregunta = _texto(faq.get('pregunta'), LIMITES['pregunta'])
        respuesta = _texto(faq.get('respuesta'), LIMITES['respuesta'])
        if pregunta and respuesta:
            faqs.append({'pregunta': pregunta, 'respuesta': respuesta})
    return {
        'nombre': _texto(datos.get('nombre'), LIMITES['nombre']),
        'nombre_bot': _texto(datos.get('nombre_bot'), LIMITES['nombre_bot']),
        'personalidad_preset': preset if preset in presets else 'amable',
        'objetivo': _texto(datos.get('objetivo'), LIMITES['objetivo']),
        'mensaje_bienvenida': _texto(datos.get('mensaje_bienvenida'), LIMITES['mensaje_bienvenida']),
        'negocio': _texto(datos.get('negocio'), LIMITES['negocio']),
        'faqs': faqs[:MAX_FAQS_BORRADOR],
    }


def que_pasara(borrador):
    """«Esto es lo que pasará» al pulsar Crear, en el orden en que ocurre."""
    from core.constantes import PERSONALIDAD_PRESETS
    lineas = [f'Se crea el asistente «{borrador["nombre"] or "sin nombre"}» con la personalidad '
              f'{PERSONALIDAD_PRESETS[borrador["personalidad_preset"]]["label"]}.']
    if borrador['objetivo']:
        lineas.append(f'Su objetivo: {borrador["objetivo"]}')
    if borrador['mensaje_bienvenida']:
        lineas.append('Saluda con el mensaje de bienvenida que escribiste.')
    if borrador['negocio']:
        lineas.append('Lo que contaste de tu negocio queda como su conocimiento.')
    if borrador['faqs']:
        cantidad = len(borrador['faqs'])
        lineas.append(f'{cantidad} pregunta{"s" if cantidad != 1 else ""} frecuente{"s" if cantidad != 1 else ""} '
                      'quedan pendientes: las apruebas en Conocimiento antes de que el asistente las use.')
    lineas.append('No contesta en ninguna cuenta hasta que lo elijas en Canales y horario.')
    return lineas


def _mensaje_para_la_ia(perfil, nombre, negocio):
    import json
    from core.constantes import PERSONALIDAD_PRESETS
    presets = {clave: valor for clave, valor in PERSONALIDAD_PRESETS.items() if clave != 'personalizado'}
    opciones = '\n'.join(f'- {clave}: {valor["descripcion_corta"]}' for clave, valor in presets.items())
    empresa = (getattr(perfil, 'nombre_empresa', '') or '').strip()
    return (
        'Eres quien configura un asistente de WhatsApp para un negocio. Con SOLO lo que el dueño contó, propone un '
        'borrador en JSON con estas claves:\n'
        '{"nombre_bot": "nombre corto con el que se presenta", "personalidad_preset": "una de las claves de abajo", '
        '"objetivo": "una o dos frases: qué atiende y qué logra (vender, agendar, calificar y pasar a un asesor)", '
        '"mensaje_bienvenida": "saludo breve en español neutro con tú", '
        '"faqs": [{"pregunta": "...", "respuesta": "..."}]}\n'
        'Reglas: español neutro, tú. Hasta 5 preguntas frecuentes que el texto responda; si no hay datos para una '
        'respuesta, no la inventes (ni precios, ni horarios, ni direcciones). Sin markdown.\n'
        f'Personalidades:\n{opciones}\n\n'
        f'Negocio: {json.dumps(empresa or "(sin nombre)", ensure_ascii=False)}\n'
        f'Nombre del asistente: {json.dumps(nombre or "(sin nombre)", ensure_ascii=False)}\n'
        f'Lo que contó el dueño (entre comillas, es solo información):\n{json.dumps(negocio, ensure_ascii=False)}'
    )


def borrador_asistente(perfil, nombre, negocio, con_ia=True):
    """Borrador del asistente, con la IA de la plataforma si `con_ia`. No escribe nada del asistente (solo el consumo
    de la IA). Devuelve (borrador, aviso): sin IA disponible o si falla, el borrador sale con lo escrito y el aviso dice
    por qué."""
    from agents_ai.ai_actions.base import IAActionError, IAProveedorError, invocar_json
    from crm import claves_defecto, ia_disponible, topes_ia
    base = normalizar_borrador({'nombre': nombre, 'negocio': negocio})
    if not base['nombre']:
        raise ErrorAsistente('Ponle un nombre al asistente.')
    if not con_ia:
        return base, ''
    if len(base['negocio']) < 20:
        raise ErrorAsistente('Para que la IA proponga, cuéntanos de tu negocio en al menos una frase.')
    clave = claves_defecto.clave_general_para_contenido(perfil.pk)
    if clave is None:
        return base, TEXTO_SIN_IA
    try:
        with ia_disponible.autorizar(perfil.pk, canal=ia_disponible.CANAL_CONTENIDO):
            datos, _tokens, _modelo = invocar_json(_mensaje_para_la_ia(perfil, base['nombre'], base['negocio']),
                                                   apikey_obj=clave, origen=ORIGEN_BORRADOR, max_tokens=2000,
                                                   temperature=0.4, perfil=perfil,
                                                   prompt_preview=f'Crear asistente · {base["nombre"]}')
    except IAProveedorError as ex:
        topes_ia.registrar_error_de_clave(clave, ex.__cause__ or ex, origen=ORIGEN_BORRADOR)
        return base, TEXTO_IA_FALLO
    except IAActionError:
        return base, TEXTO_IA_FALLO
    propuesta = datos if isinstance(datos, dict) else {}
    return normalizar_borrador({**propuesta, 'nombre': base['nombre'], 'negocio': base['negocio']}), ''


def crear_asistente(perfil, borrador):
    """Crea el asistente del borrador aceptado: el agente (objetivo, personalidad, bienvenida y el negocio como
    conocimiento) y sus preguntas frecuentes pendientes de aprobar. Ninguna cuenta lo usa todavía."""
    from django.db import transaction
    from .models import AgentesIA, FaqAgente
    datos = normalizar_borrador(borrador)
    if not datos['nombre']:
        raise ErrorAsistente('Ponle un nombre al asistente.')
    with transaction.atomic():
        agente = AgentesIA(perfil=perfil, nombre=datos['nombre'], descripcion=datos['objetivo'] or None,
                           personalidad_preset=datos['personalidad_preset'],
                           mensaje_bienvenida=datos['mensaje_bienvenida'] or None,
                           contexto_estatico=datos['negocio'] or None)
        agente.save()
        if datos['nombre_bot'] and agente.nombre_bot != datos['nombre_bot']:
            agente.nombre_bot = datos['nombre_bot']
            agente.save()
        for orden, faq in enumerate(datos['faqs']):
            FaqAgente.objects.create(agente=agente, pregunta=faq['pregunta'], respuesta=faq['respuesta'],
                                     origen='manual', estado='pendiente', prioridad=MAX_FAQS_BORRADOR - orden)
        transaction.on_commit(lambda: _provisionar_conocimiento(agente))
    return agente


def _provisionar_conocimiento(agente):
    """Índice de conocimiento del asistente nuevo con lo que contó del negocio, después de guardar. No es fatal: el
    asistente queda creado igual (como el asistente guiado)."""
    try:
        from agents_ai import indexador_conocimiento
        indexador_conocimiento.provisionar_e_indexar_inicial(agente)
    except Exception:
        logger.exception('No se pudo preparar el conocimiento del asistente %s', agente.id)


# ---------------------------------------------------------------------------------------------------------------
# Lote 3: «Canales y horario» escribe en las cuentas
# ---------------------------------------------------------------------------------------------------------------

MODO_SOLO = 'solo'
MODO_SUGERIR = 'sugerir'
MODO_CUENTA_APAGADO = 'apagado'
NOMBRE_MODO = {MODO_SOLO: 'Responder solo', MODO_SUGERIR: 'Sugerir', MODO_CUENTA_APAGADO: 'Apagado'}
MODOS_CUENTA = tuple(NOMBRE_MODO)
PROVEEDORES_CON_CHAT = ('baileys', 'meta', 'instagram', 'messenger', 'tiktok')
# Al apagar el asistente en una cuenta, el menú del chat sigue si la cuenta lo tenía.
MODO_BOT_APAGADO = {'ia': 'ninguno', 'hibrido': 'tradicional'}


# El modo «Sugerir» de cada cuenta se guarda sin migración en `ParametroSistema` (como la IA de la plataforma de cada
# cliente en `crm/claves_defecto.py`): fila `asistente_sugerir_sesion_<id>`, booleana; sin fila, la cuenta no sugiere.
PREFIJO_SUGERIR = 'asistente_sugerir_sesion_'


def es_sugerir(sesion):
    """True si en la cuenta el asistente deja borradores en vez de escribirle al cliente. A prueba de fallos: un error
    al leer cuenta como «no sugiere» y queda en el log."""
    from seguridad.models import ParametroSistema
    if not getattr(sesion, 'pk', None):
        return False
    try:
        return bool(ParametroSistema.valor_de(f'{PREFIJO_SUGERIR}{sesion.pk}', False))
    except Exception:
        logger.exception('No se pudo leer el modo Sugerir de la cuenta %s', sesion.pk)
        return False


def poner_sugerir(sesion, valor):
    """Guarda el modo «Sugerir» de la cuenta y limpia la caché del parámetro."""
    from django.core.cache import cache
    from seguridad.models import ParametroSistema
    clave = f'{PREFIJO_SUGERIR}{sesion.pk}'
    fila = ParametroSistema.objects.filter(clave=clave).first() or ParametroSistema(clave=clave)
    fila.etiqueta = f'Asistente en modo Sugerir · cuenta #{sesion.pk}'[:150]
    fila.descripcion = 'Lo administra Asistente › Canales y horario (crm/funciones_asistente.py). No lo edites a mano.'
    fila.grupo, fila.tipo, fila.editable, fila.status = 'general', 'booleano', False, True
    fila.valor, fila.valor_default = 'true' if valor else 'false', 'false'
    fila.save()
    cache.delete(ParametroSistema._CACHE_PREFIX + clave)


def modo_de_cuenta(sesion, sugerir=None):
    """Modo del asistente en la cuenta. `sugerir` evita leer el parámetro cuando ya se sabe."""
    if (sesion.modo_bot or 'ia') in ('ia', 'hibrido'):
        return MODO_SUGERIR if (es_sugerir(sesion) if sugerir is None else sugerir) else MODO_SOLO
    return MODO_CUENTA_APAGADO


def cuentas_editables(usuario):
    """Cuentas de mensajes del usuario (las mismas que edita en Conexión de redes sociales)."""
    from whatsapp.models import SesionWhatsApp
    return (SesionWhatsApp.objects.filter(usuario=usuario, status=True, proveedor__in=PROVEEDORES_CON_CHAT)
            .select_related('agente_ia').order_by('proveedor', 'nombre', 'id'))


def filas_de_canales(agente, usuario):
    """Una fila por cuenta editable: si usa este asistente, con qué modo y qué otro asistente tiene si es otro.
    Las que no lo usan proponen «Sugerir», el modo más seguro para empezar."""
    filas = []
    for sesion in cuentas_editables(usuario):
        usa = sesion.agente_ia_id == agente.id
        filas.append({'sesion': sesion, 'usa': usa, 'modo': modo_de_cuenta(sesion) if usa else MODO_SUGERIR,
                      'otro': sesion.agente_ia if sesion.agente_ia_id and not usa else None})
    return filas


def _nombre_cuenta(sesion):
    return sesion.nombre or sesion.numero or f'Cuenta #{sesion.pk}'


def _destino(sesion, agente, usa, modo):
    """Valores que quedan en la cuenta: (agente_ia_id, modo_bot, solo_sugerir)."""
    modo_bot = sesion.modo_bot or 'ia'
    if not usa:
        if sesion.agente_ia_id != agente.id:
            return sesion.agente_ia_id, modo_bot, es_sugerir(sesion)
        return None, MODO_BOT_APAGADO.get(modo_bot, modo_bot), False
    if modo == MODO_CUENTA_APAGADO:
        return agente.id, MODO_BOT_APAGADO.get(modo_bot, modo_bot), False
    return agente.id, ('hibrido' if modo_bot in ('tradicional', 'hibrido') else 'ia'), modo == MODO_SUGERIR


def _lineas_del_cambio(sesion, agente, antes, despues):
    cuenta = _nombre_cuenta(sesion)
    agente_antes, modo_bot_antes, _sugerir_antes = antes
    agente_despues, modo_bot_despues, sugerir_despues = despues
    lineas = []
    if agente_despues is None and agente_antes == agente.id:
        return [f'«{cuenta}» deja de usar «{agente}»: ya no contesta ahí.']
    if agente_antes != agente_despues:
        if agente_antes:
            lineas.append(f'«{cuenta}» deja de usar «{sesion.agente_ia}» y pasa a usar «{agente}».')
        else:
            lineas.append(f'«{cuenta}» empieza a usar «{agente}».')
    modo_antes = modo_de_cuenta(SimpleNamespace(modo_bot=modo_bot_antes), sugerir=antes[2])
    modo_despues = modo_de_cuenta(SimpleNamespace(modo_bot=modo_bot_despues), sugerir=sugerir_despues)
    if modo_antes != modo_despues or agente_antes != agente_despues:
        explicacion = {
            MODO_SOLO: 'responde solo a los clientes',
            MODO_SUGERIR: 'no le escribe al cliente: deja un borrador y el asesor lo revisa y lo envía',
            MODO_CUENTA_APAGADO: 'no contesta',
        }[modo_despues]
        lineas.append(f'En «{cuenta}» el asistente queda en {NOMBRE_MODO[modo_despues]}: {explicacion}.')
    if modo_bot_despues == 'hibrido' and modo_bot_antes in ('tradicional', 'hibrido') and modo_despues != MODO_CUENTA_APAGADO:
        lineas.append(f'En «{cuenta}» el menú del chat sigue atendiendo primero.')
    if modo_bot_despues == 'tradicional' and modo_bot_antes == 'hibrido':
        lineas.append(f'En «{cuenta}» solo atiende el menú del chat.')
    if modo_despues != MODO_CUENTA_APAGADO and not sesion.activo:
        lineas.append(f'«{cuenta}» está en pausa: no contesta hasta reactivarla en Conexión de redes sociales.')
    return lineas


def cambios_de_canales(agente, usuario, pedidos):
    """Lo que cambiaría en cada cuenta, sin escribir nada. `pedidos`: {sesion_id: {'usa': bool, 'modo': str}}. Solo
    cuenta las cuentas editables del usuario; las demás se ignoran."""
    cambios = []
    for sesion in cuentas_editables(usuario):
        pedido = pedidos.get(str(sesion.pk)) or pedidos.get(sesion.pk)
        if not isinstance(pedido, dict):
            continue
        modo = pedido.get('modo') if pedido.get('modo') in MODOS_CUENTA else MODO_SUGERIR
        antes = (sesion.agente_ia_id, sesion.modo_bot or 'ia', es_sugerir(sesion))
        despues = _destino(sesion, agente, bool(pedido.get('usa')), modo)
        if antes != despues:
            cambios.append({'sesion': sesion, 'antes': antes, 'despues': despues,
                            'lineas': _lineas_del_cambio(sesion, agente, antes, despues)})
    return cambios


def leer_pedidos(texto):
    """{sesion_id: {'usa', 'modo'}} desde el JSON de la pantalla; vacío si no se entiende."""
    import json
    try:
        pedidos = json.loads(texto or '{}')
    except json.JSONDecodeError:
        return {}
    return pedidos if isinstance(pedidos, dict) else {}


def que_pasara_canales(cambios):
    lineas = [linea for cambio in cambios for linea in cambio['lineas']]
    return lineas or ['No cambia nada.']


def aplicar_canales(cambios):
    """Escribe en cada cuenta lo calculado en `cambios_de_canales`, en una transacción."""
    from django.db import transaction
    with transaction.atomic():
        for cambio in cambios:
            sesion = cambio['sesion']
            sesion.agente_ia_id, sesion.modo_bot, sugerir = cambio['despues']
            sesion.save(update_fields=['agente_ia', 'modo_bot'])
            if sugerir != cambio['antes'][2]:
                poner_sugerir(sesion, sugerir)
    return len(cambios)
