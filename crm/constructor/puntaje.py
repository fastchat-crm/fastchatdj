"""Puntaje de configuración del equipo (Constructor con IA, lote C0): un número de 0 a 100, una barra por parte y
hasta tres próximos pasos, cada uno con el enlace a la pantalla donde se arregla. Reglas fijas, sin IA y sin escribir
en la base. Ver .ai/docs/constructor_ia.md.

Alcance: el cliente es el dueño de la marca (`dueno_de_marca`, como `equipos_marca.marca_del_usuario` pero sin crear
nada). Se cuentan sus cuentas y, en los modelos sin cuenta, lo creado por él o por los miembros de sus cuentas
(`_equipo_del_dueno`). Nunca se mira el dato de otro cliente, tampoco para el superusuario. Solo cuenta filas: no sale
ningún id, clave, modelo ni costo.

Lo contado se guarda en caché `TTL_SEG` segundos por usuario, junto con la versión del dueño. Guardar o borrar un
modelo contado cambia esa versión (`conectar_senales`, desde `crm/apps.py`), así el puntaje se recalcula en la
siguiente visita. Si la caché falla, se calcula igual. Los enlaces se arman en cada petición con las pantallas que el
usuario puede abrir. "Conecta una red" lleva a la primera pantalla de cuentas que el usuario abre, de las seis redes
(`seguridad/redes.py`); respuestas rápidas y bienvenida, solo a las de las redes con conversaciones (`URLS_CUENTAS`).
"""
import logging

from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Max, Q

from seguridad.redes import REDES

logger = logging.getLogger(__name__)

TTL_SEG = 60
CLAVE_CACHE = 'constructor_puntaje:{}'
URL_CONSTRUCTOR = '/crm/constructor/'
CLAVE_VERSION = 'constructor_puntaje_version:{}'
MAX_PASOS = 3
URLS_CUENTAS = ('/whatsapp/sesiones/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/tiktok/')
URLS_CONECTAR = tuple(dict.fromkeys(red['url'] for red in REDES))
URLS_PIPELINE = ('/crm/pipeline/', '/whatsapp/pipeline/')
URLS_FLUJOS = ('/crm/departamentos_chatbots/', '/crm/entrenamiento/wizard/', '/crm/entrenamiento/')
URLS_AUTOMATIZAR = ('/automatizacion/', '/whatsapp/secuencias/')
TEXTO_VOZ = r'\S'

# Partes del puntaje: (clave, nombre, puntos, chequeos). Cada chequeo: (clave, peso dentro de la parte, meta, paso,
# pantallas, texto del botón). El avance del chequeo es min(valor, meta) / meta; los pesos de una parte suman 1.
PARTES = (
    ('perfil', 'Perfil de empresa', 15, (
        ('descripcion', 1 / 3, 1, 'Describe a qué se dedica tu empresa', ('/crm/perfil_empresa/',), 'Completar el perfil'),
        ('publico', 1 / 3, 1, 'Describe a tu público', ('/crm/perfil_empresa/',), 'Completar el perfil'),
        ('oferta', 1 / 3, 1, 'Agrega un producto o un servicio', ('/crm/perfil_empresa/',), 'Completar el perfil'),
    )),
    ('redes', 'Redes conectadas', 15, (
        ('conectada', 1, 1, 'Conecta una red', URLS_CONECTAR, 'Conectar una red'),
    )),
    ('pipeline', 'Pipeline de ventas', 10, (
        ('etapas', 1 / 2, 3, 'Arma un pipeline con 3 etapas', URLS_PIPELINE, 'Abrir el pipeline'),
        ('ganado', 1 / 2, 1, 'Marca la etapa de venta ganada', URLS_PIPELINE, 'Abrir el pipeline'),
    )),
    ('etiquetas', 'Etiquetas', 5, (
        ('etiquetas', 1, 3, 'Crea etiquetas para ordenar tus contactos', ('/whatsapp/etiquetas/',), 'Crear etiquetas'),
    )),
    ('respuestas', 'Respuestas rápidas', 10, (
        ('respuestas', 1, 5, 'Crea tus respuestas rápidas', URLS_CUENTAS, 'Abrir mis cuentas'),
    )),
    ('preguntas', 'Preguntas frecuentes', 10, (
        ('preguntas', 1, 5, 'Aprueba las preguntas frecuentes de tu asistente', ('/crm/entrenamiento/',),
         'Revisar preguntas'),
    )),
    ('bot', 'Bot', 15, (
        ('bienvenida', 1 / 2, 1, 'Escribe tu mensaje de bienvenida', URLS_CUENTAS, 'Abrir mis cuentas'),
        ('asignado', 1 / 2, 1, 'Activa un agente de IA o un flujo', URLS_FLUJOS, 'Elegir flujo o agente'),
    )),
    ('automatizaciones', 'Automatizaciones', 10, (
        ('activa', 1, 1, 'Activa una automatización o una secuencia', URLS_AUTOMATIZAR, 'Crear automatización'),
    )),
    ('marca', 'Marca y contenido', 10, (
        ('voz', 1 / 2, 1, 'Define la voz de tu marca', ('/crm/perfil_empresa/',), 'Definir la voz'),
        ('pieza', 1 / 2, 1, 'Prepara una pieza en el Planificador', ('/publicaciones/planificador/',),
         'Abrir el Planificador'),
    )),
)
TOTAL = sum(puntos for _clave, _nombre, puntos, _chequeos in PARTES)
# Paso de "Primeros pasos" (`funciones_inicio_v2.PASOS_GUIA`) → chequeos que piden lo mismo. Si la guía ya lo muestra
# como "Siguiente", el puntaje no lo repite.
CHEQUEOS_DE_LA_GUIA = {
    'canal': ('conectada',),
    'marca': ('descripcion', 'publico'),
    'asistente': ('asignado',),
    'contactos': ('etiquetas',),
    'difusion': ('activa',),
}


def dueno_de_marca(usuario):
    """Id del dueño de la marca que ve el usuario: él mismo si tiene cuentas propias o no trabaja en las de otro; si
    no, el dueño de la primera cuenta donde trabaja (la misma regla de `equipos_marca.marca_del_usuario`)."""
    from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
    if SesionWhatsApp.objects.filter(usuario=usuario, status=True).exists():
        return usuario.pk
    return (PerfilSesionWhatsApp.objects.filter(usuario=usuario, status=True, sesion__status=True)
            .exclude(sesion__usuario=usuario).order_by('id').values_list('sesion__usuario_id', flat=True).first()
            or usuario.pk)


def perfil_de_marca(usuario):
    """La marca del cliente, sin crearla. None si no existe."""
    from crm.models import PerfilNegocioIA
    return PerfilNegocioIA.objects.filter(usuario_id=dueno_de_marca(usuario), status=True).first()


def _equipo_del_dueno(dueno_id, ids):
    """El dueño y los miembros activos de sus cuentas: quienes crean, para ese cliente, lo que no lleva cuenta."""
    from whatsapp.models import PerfilSesionWhatsApp
    equipo = set(PerfilSesionWhatsApp.objects.filter(sesion_id__in=ids, status=True).values_list('usuario_id', flat=True))
    equipo.add(dueno_id)
    return equipo


def _mayor(consulta, campo):
    """El mayor número de filas de `consulta` agrupadas por `campo` (0 si no hay)."""
    return consulta.values(campo).annotate(n=Count('id')).aggregate(m=Max('n'))['m'] or 0


def contar(usuario):
    """Valores crudos de cada chequeo de `PARTES`, solo con datos del equipo del usuario. Solo lectura."""
    from automatizacion.models import Automatizacion
    from crm.models import AgentesIA, FaqAgente, MarcaEquipo
    from whatsapp.models import (EtiquetaContacto, PipelineVenta, PublicacionProgramada, ReglaComentario,
                                 RespuestaRapidaSesion, SecuenciaWhatsApp, SesionWhatsApp)
    from crm.models import PerfilNegocioIA
    dueno = dueno_de_marca(usuario)
    ids = list(SesionWhatsApp.objects.filter(usuario_id=dueno, status=True).values_list('pk', flat=True))
    equipo = _equipo_del_dueno(dueno, ids)
    perfil = PerfilNegocioIA.objects.filter(usuario_id=dueno, status=True).first()
    sesiones = SesionWhatsApp.objects.filter(pk__in=ids)

    valores = dict.fromkeys(('descripcion', 'publico', 'oferta', 'voz'), 0)
    if perfil:
        valores.update({
            'descripcion': int(bool((perfil.descripcion_empresa or '').strip())),
            'publico': int(bool((perfil.publico_objetivo or '').strip())),
            'oferta': int(perfil.productos.filter(status=True).exists() or perfil.servicios.filter(status=True).exists()),
            'voz': int(MarcaEquipo.objects.filter(perfil=perfil, status=True).filter(
                Q(tono__regex=TEXTO_VOZ) | Q(palabras_si__regex=TEXTO_VOZ) | Q(palabras_no__regex=TEXTO_VOZ)
                | Q(cierre__regex=TEXTO_VOZ)).exists()),
        })

    pipelines = (PipelineVenta.objects.filter(status=True, usuario_creacion_id__in=equipo)
                 .annotate(n=Count('etapas', filter=Q(etapas__status=True)),
                           g=Count('etapas', filter=Q(etapas__status=True, etapas__es_ganado=True))))
    mejor = max(((min(p.n, 3), int(p.g > 0)) for p in pipelines), default=(0, 0), key=lambda par: par[0] + 3 * par[1])

    agentes = AgentesIA.objects.filter(status=True).filter(
        Q(pk__in=sesiones.filter(agente_ia__isnull=False).values('agente_ia_id'))
        | (Q(perfil=perfil) if perfil else Q(pk__in=[])))
    valores.update({
        'conectada': int(sesiones.filter(activo=True, estado='conectado').exists()),
        'etapas': mejor[0],
        'ganado': mejor[1],
        'etiquetas': EtiquetaContacto.objects.filter(status=True, usuario_creacion_id__in=equipo).count(),
        'respuestas': _mayor(RespuestaRapidaSesion.objects.filter(status=True, sesion_id__in=ids), 'sesion_id'),
        'preguntas': _mayor(FaqAgente.objects.filter(status=True, estado='aprobada', agente__in=agentes), 'agente_id'),
        'bienvenida': int(sesiones.filter(mensaje_bienvenida__regex=TEXTO_VOZ).exists()),
        'asignado': int(sesiones.filter(Q(agente_ia__isnull=False, agente_ia__status=True)
                                        | Q(departamentos__status=True, departamentos__activo_tradicional=True)).exists()),
        'activa': int(Automatizacion.objects.filter(status=True, activo=True, usuario_id__in=equipo).exists()
                      or SecuenciaWhatsApp.objects.filter(status=True, activa=True,
                                                          usuario_creacion_id__in=equipo).exists()
                      or ReglaComentario.objects.filter(status=True, activa=True, sesion_id__in=ids).exists()),
        'pieza': int(PublicacionProgramada.objects.filter(status=True, destinos__status=True,
                                                          destinos__sesion_id__in=ids).exists()),
    })
    return valores


def _primera_abierta(urls, puede_abrir):
    return next((url for url in urls if puede_abrir(url)), '')


def armar(valores, puede_abrir, omitir=()):
    """Total, partes y pasos a partir de los valores de `contar`. `puede_abrir(url)` dice si el usuario tiene esa
    pantalla en su menú: un paso sin pantalla que abrir no se ofrece. Los chequeos de `omitir` cuentan en el puntaje
    pero no salen como paso."""
    partes, faltantes = [], []
    for orden, (clave, nombre, puntos, chequeos) in enumerate(PARTES):
        avance = 0.0
        for sub, peso, meta, paso, urls, boton in chequeos:
            valor = min(int(valores.get(sub) or 0), meta)
            avance += peso * valor / meta
            if valor < meta and sub not in omitir:
                url = _primera_abierta(urls, puede_abrir)
                if url:
                    faltantes.append({
                        'parte': clave, 'orden': orden, 'pierde': puntos * peso * (meta - valor) / meta,
                        'titulo': paso, 'detalle': f'Llevas {valor} de {meta}.' if meta > 1 else '',
                        'accion': {'texto': boton, 'url': url},
                    })
        obtenidos = round(puntos * avance)
        partes.append({'clave': clave, 'nombre': nombre, 'puntos': obtenidos, 'maximo': puntos,
                       'porcentaje': round(100 * obtenidos / puntos), 'completa': obtenidos == puntos})
    pasos, vistas = [], set()
    for falta in sorted(faltantes, key=lambda f: (-f['pierde'], f['orden'])):
        if falta['parte'] in vistas:
            continue
        vistas.add(falta['parte'])
        pasos.append({'titulo': falta['titulo'], 'detalle': falta['detalle'], 'accion': falta['accion']})
        if len(pasos) == MAX_PASOS:
            break
    total = sum(parte['puntos'] for parte in partes)
    return {'total': total, 'maximo': TOTAL, 'completo': total == TOTAL, 'partes': partes, 'pasos': pasos}


def _leer_cache(clave):
    try:
        return cache.get(clave)
    except Exception:
        logger.exception('No se pudo leer la caché del puntaje de configuración')
        return None


def _guardar_cache(clave, valor):
    try:
        cache.set(clave, valor, TTL_SEG)
    except Exception:
        logger.exception('No se pudo guardar la caché del puntaje de configuración')


def valores_del_usuario(usuario):
    """Valores de `contar` desde la caché si siguen vigentes (misma versión del dueño); si no, se cuentan de nuevo
    en un punto de guardado. Un fallo de la caché cuenta como caché vacía."""
    clave = CLAVE_CACHE.format(usuario.pk)
    guardado = _leer_cache(clave)
    if guardado and _leer_cache(CLAVE_VERSION.format(guardado['dueno'])) == guardado['version']:
        return guardado['valores']
    with transaction.atomic():
        dueno = dueno_de_marca(usuario)
        valores = contar(usuario)
    _guardar_cache(clave, {'dueno': dueno, 'version': _leer_cache(CLAVE_VERSION.format(dueno)), 'valores': valores})
    return valores


def puntaje_del_inicio(preparado, guia=None):
    """El puntaje listo para la tarjeta del inicio, o None si no hay datos o algo falla (el inicio sale sin ella y
    el error queda en el log). `preparado` es el de `seguridad.redes_inicio.preparar_inicio`; `guia`, la de
    "Primeros pasos": su "Siguiente" no se repite como paso."""
    if not preparado:
        return None
    from seguridad.redes_inicio import puede_abrir
    permitidas = preparado['permitidas']
    try:
        valores = valores_del_usuario(preparado['usuario'])
    except Exception:
        logger.exception('No se pudo calcular el puntaje de configuración del inicio')
        return None
    siguiente = (guia or {}).get('siguiente') or {}
    resultado = armar(valores, lambda url: puede_abrir(permitidas, url), CHEQUEOS_DE_LA_GUIA.get(siguiente.get('clave'), ()))
    # Tarjeta «Completar mi cuenta con IA» (lote 1 del Asistente): el Constructor sale del menú y se abre desde aquí,
    # solo si el rol tiene la pantalla.
    resultado['constructor'] = URL_CONSTRUCTOR if puede_abrir(permitidas, URL_CONSTRUCTOR) else ''
    return resultado


def invalidar(*duenos):
    """Cambia la versión de cada dueño: el puntaje en caché de su equipo deja de valer. Nunca rompe un guardado."""
    import time
    for dueno in {d for d in duenos if d}:
        try:
            cache.set(CLAVE_VERSION.format(dueno), time.time_ns(), None)
        except Exception:
            logger.exception('No se pudo invalidar el puntaje de configuración')


def _duenos_de_sesion(sesion_id):
    from whatsapp.models import SesionWhatsApp
    return SesionWhatsApp.objects.filter(pk=sesion_id).values_list('usuario_id', flat=True)


def _duenos_de_creador(usuario_id):
    """El creador y los dueños de las cuentas donde trabaja: lo creado sin cuenta puede valer para cualquiera de ellos."""
    from whatsapp.models import PerfilSesionWhatsApp
    return [usuario_id, *PerfilSesionWhatsApp.objects.filter(usuario_id=usuario_id, status=True)
            .values_list('sesion__usuario_id', flat=True)]


def _duenos_de_perfil(perfil_id):
    from crm.models import PerfilNegocioIA
    return PerfilNegocioIA.objects.filter(pk=perfil_id).values_list('usuario_id', flat=True)


def _duenos(instancia):
    nombre = type(instancia).__name__
    if nombre in ('SesionWhatsApp', 'PerfilNegocioIA'):
        return [instancia.usuario_id]
    if nombre in ('ProductoIA', 'ServicioIA', 'MarcaEquipo', 'AgentesIA'):
        return _duenos_de_perfil(instancia.perfil_id) if instancia.perfil_id else []
    if nombre == 'FaqAgente':
        from crm.models import AgentesIA
        perfil_id = AgentesIA.objects.filter(pk=instancia.agente_id).values_list('perfil_id', flat=True).first()
        return _duenos_de_perfil(perfil_id) if perfil_id else []
    if nombre in ('RespuestaRapidaSesion', 'ReglaComentario', 'PerfilSesionWhatsApp', 'DestinoPublicacion'):
        return _duenos_de_sesion(instancia.sesion_id)
    if nombre == 'Automatizacion':
        return _duenos_de_creador(instancia.usuario_id)
    if nombre == 'EtapaPipeline':
        from whatsapp.models import PipelineVenta
        creador = PipelineVenta.objects.filter(pk=instancia.pipeline_id).values_list('usuario_creacion_id', flat=True).first()
        return _duenos_de_creador(creador) if creador else []
    return _duenos_de_creador(instancia.usuario_creacion_id) if instancia.usuario_creacion_id else []


def _al_cambiar(sender, instance, **kwargs):
    try:
        invalidar(*_duenos(instance))
    except Exception:
        logger.exception('No se pudo invalidar el puntaje de configuración')


def conectar_senales():
    """Invalida el puntaje al guardar o borrar un modelo contado. Sin migración: solo señales de Django."""
    from django.db.models.signals import post_delete, post_save
    from automatizacion.models import Automatizacion
    from crm.models import AgentesIA, FaqAgente, MarcaEquipo, PerfilNegocioIA, ProductoIA, ServicioIA
    from whatsapp.models import (DestinoPublicacion, EtapaPipeline, EtiquetaContacto, PerfilSesionWhatsApp,
                                 PipelineVenta, ReglaComentario, RespuestaRapidaSesion, SecuenciaWhatsApp,
                                 SesionWhatsApp)
    for modelo in (SesionWhatsApp, PerfilSesionWhatsApp, PerfilNegocioIA, ProductoIA, ServicioIA, MarcaEquipo,
                   AgentesIA, FaqAgente, PipelineVenta, EtapaPipeline, EtiquetaContacto, RespuestaRapidaSesion,
                   Automatizacion, SecuenciaWhatsApp, ReglaComentario, DestinoPublicacion):
        for nombre, senal in (('guardar', post_save), ('borrar', post_delete)):
            senal.connect(_al_cambiar, sender=modelo, dispatch_uid=f'constructor_puntaje_{modelo.__name__}_{nombre}')
