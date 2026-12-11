"""Secciones del menú lateral por tipo de cosa (perfil Normal) y el menú del perfil Administrador.

Pedido del dueño (2026-11-27): ordenar el menú "por lo que son las cosas y no por etapas": "en un grupo
poder identificar conversaciones, publicaciones, reels, historias… y otro para las conexiones", con lo de
administrador aparte. Desde el 2026-12-05 (decisión del dueño) quedan Mensajes y publicaciones, Analíticas, Planificador,
Contactos y ventas, Campañas, Asistente IA y Ajustes. El perfil Administrador (2026-11-27) no las ve: su menú es solo de administración y,
desde el lote secciones_admin_2 (2026-12-08, "secciones reales en la BD"), sale de las secciones guardadas con perfil
Administrador (`ModuloGrupo.perfil`, `secciones_administrativas`), que se manejan en Administrar Sidebar; la única copia
fija es la semilla (`seed_modulos`). El inicio del cliente sigue por etapas
(`ETAPAS_INICIO`). Este módulo es la única fuente de las reglas del menú: las usan
`scripts/reagrupar_menu_por_tipo.py`, la lista de `seed_modulos` (verificada en `seguridad/tests.py` y
`seguridad/test_menu_por_tipo.py`) y el menú de `templates/base.html`. Ver .ai/docs/perfiles.md §8.
"""
import re
from types import SimpleNamespace

from .perfiles import ADMINISTRATIVO, PANTALLAS_SOLO_ADMINISTRATIVAS, SECCION_ADMINISTRATIVA, es_ruta_administrativa

MENSAJES_Y_PUBLICACIONES = 'Mensajes y publicaciones'
ANALITICAS = 'Analíticas'
PLANIFICADOR = 'Planificador'
CONTACTOS_Y_VENTAS = 'Contactos y ventas'
CAMPANAS = 'Campañas'
ASISTENTE_IA = 'Asistente IA'
AJUSTES = 'Ajustes'

# (sección, icono, fragmentos de URL). Primero se revisa si la URL es administrativa (va a Plataforma);
# después gana la primera sección que tenga un fragmento contenido en la URL. Una URL que ninguna cubre queda
# sin sección y `scripts/reagrupar_menu_por_tipo.py` se niega a aplicar hasta que se agregue aquí. Este orden solo decide
# qué regla gana; el del menú es ORDEN.
# Decisión del dueño (2026-12-05): Mensajes y Contenido se juntan en "Mensajes y publicaciones"; la analítica de
# mensajes, la supervisión y Resultados por red van a "Analíticas"; y "Planificador" reemplaza a Conexiones, con la
# Planificación de contenido primero y después la conexión de redes, las guías y los horarios. Analíticas y Planificador
# van antes que Mensajes y publicaciones para que '/publicaciones/resultados/' y '/publicaciones/planificador/' no los tome
# '/publicaciones/'. Resultados de pauta sigue en Campañas. En producción lo aplica `scripts/reagrupar_menu_por_tipo.py`.
SECCIONES_MENU = (
    (ANALITICAS, 'fa fa-chart-line', ('/whatsapp/analytics/', '/whatsapp/supervision/', '/publicaciones/resultados/')),
    (PLANIFICADOR, 'fa fa-calendar-days', (
        '/publicaciones/planificador/', '/sesiones/', '/whatsapp/centro/', '/instagram/centro/', '/facebook/centro/',
        '/tiktok/centro/', '/crm/centro/', '/whatsapp/horarios/',
    )),
    # Comentarios va con Publicaciones (pedido del dueño, 2026-11-28); las reglas de comentarios, con las conversaciones.
    (MENSAJES_Y_PUBLICACIONES, 'fa fa-comments', (
        '/conversaciones', '/respuestas-automaticas/', '/reglas-comentarios/', '/publicaciones/', '/comentarios/',
    )),
    (CONTACTOS_Y_VENTAS, 'fa fa-address-book', (
        '/contactos/', '/whatsapp/contacto/', '/crm/cliente/', '/pipeline/', '/agenda/citas/', '/whatsapp/segmentos/',
        '/whatsapp/etiquetas/', '/cotizador/',
    )),
    (CAMPANAS, 'fa fa-bullhorn', (
        '/whatsapp/campanas/', '/whatsapp/secuencias/', '/whatsapp/enlaces/', '/whatsapp/plantillas/',
    )),
    (ASISTENTE_IA, 'fa fa-robot', (
        '/crm/entrenamiento', '/crm/rag/', '/crm/departamentos_chatbots/', '/automatizacion/',
        '/crm/mi-equipo-de-marca/', '/crm/constructor/', '/crm/endpoints_api/',
    )),
    (AJUSTES, 'fa fa-sliders', (
        '/crm/perfil_empresa/', '/agenda/configuracion/', '/objetos/',
    )),
)
ICONO_PLATAFORMA = 'fa fa-server'
ORDEN = (MENSAJES_Y_PUBLICACIONES, ANALITICAS, PLANIFICADOR, CONTACTOS_Y_VENTAS, CAMPANAS, ASISTENTE_IA, AJUSTES,
         SECCION_ADMINISTRATIVA)
ICONOS = {**{seccion: icono for seccion, icono, _ in SECCIONES_MENU}, SECCION_ADMINISTRATIVA: ICONO_PLATAFORMA}

# Reels, Videos e Historias (pedido del dueño, 2026-11-27): accesos del menú a los tipos de contenido de la vista
# unificada (`fastchatdj/urls.py`, `/publicaciones/<red>/<segmento>/`). Son Modulo propios para que salgan en
# Mensajes y publicaciones, pero no dan acceso nuevo: `secure_module` compara por prefijo y `/publicaciones/` ya los cubre, y
# `scripts/reagrupar_menu_por_tipo.py` los da solo a los roles que tienen `/publicaciones/`.
# (url, nombre, orden dentro de Mensajes y publicaciones: después de Conversaciones (0), las reglas de comentarios (2 y 3) y
# Respuestas automáticas (3), "Publicaciones" va con 4 y "Comentarios" con 8, al final)
ENTRADAS_CONTENIDO = (
    ('/publicaciones/todas/reels/', 'Reels', 5),
    ('/publicaciones/todas/videos/', 'Videos', 6),
    ('/publicaciones/todas/historias/', 'Historias', 7),
)

# Planificador de contenido (lote 1, 2026-11-27): desde el 2026-12-05, Planificador › Planificación de contenido, primera
# entrada de la sección (orden 0, antes de la conexión de redes). Tampoco da acceso nuevo: `/publicaciones/` lo cubre por
# prefijo. No va en ENTRADAS_CONTENIDO porque no es un tipo de la vista unificada; en producción lo agrega
# `scripts/agregar_menu_planificador.py`. Ver .ai/docs/planificador_contenido.md.
ENTRADA_PLANIFICADOR = ('/publicaciones/planificador/', 'Planificación de contenido', 0)
# Calendario de publicaciones (2026-12-06): Mensajes y publicaciones › Calendario de publicaciones, junto a Publicaciones
# (orden 4). No da acceso nuevo: `/publicaciones/` la cubre por prefijo; la agrega
# `scripts/agregar_menu_calendario_publicaciones.py`. Ver .ai/docs/calendario_publicaciones.md.
ENTRADA_CALENDARIO_PUBLICACIONES = ('/publicaciones/calendario/', 'Calendario de publicaciones', 4)

# Equipos de marca (lote A, 2026-11-27): Asistente IA › Mi marca y mis agentes (la marca) y Plataforma › IA de la plataforma ›
# Equipos de marca (la biblioteca del administrador). Estas rutas no cuelgan de ningún permiso existente: las agrega
# `scripts/agregar_menu_equipos_marca.py` (da la de la marca a los roles que ya tienen /crm/entrenamiento/). Ver
# .ai/docs/equipos_marca.md.
ENTRADA_EQUIPO_MARCA = ('/crm/mi-equipo-de-marca/', 'Mi marca y mis agentes de contenido', 6)
ENTRADA_EQUIPOS_ADMIN = ('/crm/equipos-marca/', 'Equipos de marca', 5)
# Constructor con IA (lote C1b, 2026-12-02): Asistente IA › Constructor con IA, primera entrada de la sección. La ruta no
# cuelga de ningún permiso existente: la agrega `scripts/agregar_menu_constructor.py` a los roles que ya tienen
# /crm/entrenamiento/. Ver .ai/docs/constructor_ia.md.
ENTRADA_CONSTRUCTOR = ('/crm/constructor/', 'Constructor con IA', 0)
# Resultados por red y de pauta (lotes P1d/P1e, 2026-12-02): Analíticas › Resultados por red (primera de la sección;
# estaba en Contenido hasta el 2026-12-05), Campañas › Resultados de pauta y, para el Administrador, Plataforma › Resultados de clientes. Las del
# cliente no dan acceso nuevo (`/publicaciones/` y `/whatsapp/campanas/` las cubren por prefijo, la url hermana); las
# agrega `scripts/agregar_menu_resultados.py`. Ver .ai/docs/metricas_diarias.md § Pantallas.
# (url, nombre, orden, url hermana o None si va en Plataforma)
ENTRADAS_RESULTADOS = (
    ('/publicaciones/resultados/', 'Resultados por red', 0, '/publicaciones/'),
    ('/whatsapp/campanas/resultados-pauta/', 'Resultados de pauta', 5, '/whatsapp/campanas/'),
    ('/seguridad/resultados-redes/', 'Resultados por red', 0, None),
    ('/seguridad/resultados-pauta/', 'Resultados de pauta', 1, None),
)
# Pauta con IA (lote P2a, 2026-12-02): Campañas › Pauta con IA, debajo de Resultados de pauta, y Plataforma › Resultados de
# clientes › Pauta con IA. La del cliente no da acceso nuevo (`/whatsapp/campanas/` la cubre por prefijo); las agrega
# `scripts/agregar_menu_pauta_ia.py`. Mismo formato que ENTRADAS_RESULTADOS.
ENTRADAS_PAUTA_IA = (
    ('/whatsapp/campanas/pauta-ia/', 'Pauta con IA', 6, '/whatsapp/campanas/'),
    ('/seguridad/pauta-ia/', 'Pauta con IA', 2, None),
)
ENTRADAS_POR_SCRIPT = (ENTRADA_PLANIFICADOR[0], ENTRADA_EQUIPO_MARCA[0], ENTRADA_EQUIPOS_ADMIN[0],
                       ENTRADA_CONSTRUCTOR[0], ENTRADA_CALENDARIO_PUBLICACIONES[0],
                       *(url for url, *_resto in ENTRADAS_RESULTADOS), *(url for url, *_resto in ENTRADAS_PAUTA_IA))


def seccion_de_url(url, rutas_administrativas=PANTALLAS_SOLO_ADMINISTRATIVAS):
    """Sección del menú de una URL de módulo, o None si ninguna regla la cubre. Para una ruta administrativa devuelve
    SECCION_ADMINISTRATIVA como marcador: "va en alguna sección de Administrador; la base decide cuál" (los scripts
    viejos la buscan por ese nombre hasta el lote 4; `arbol_modulos.calcular_plan` la lee como marcador)."""
    url = (url or '').lower()
    if es_ruta_administrativa(url, rutas_administrativas):
        return SECCION_ADMINISTRATIVA
    for seccion, _icono, fragmentos in SECCIONES_MENU:
        if any(fragmento in url for fragmento in fragmentos):
            return seccion
    return None


# Etapas del inicio del cliente (el menú ya no va por etapas): títulos e iconos de sus bloques.
PLANIFICACION = 'Planificación'
PUBLICACION = 'Publicación'
SEGUIMIENTO = 'Seguimiento'
ICONOS_ETAPAS = {PLANIFICACION: 'fa fa-lightbulb', PUBLICACION: 'fa fa-paper-plane', SEGUIMIENTO: 'fa fa-comments'}

# Inicio del cliente. Cada enlace es (texto, URLs alternativas, acción): se usa la primera URL que
# esté en el menú del usuario (p. ej. la bandeja unificada /conversaciones/ antes que la de WhatsApp)
# y la acción del primer enlace disponible es la acción principal de la etapa.
ETAPAS_INICIO = (
    ('planificacion', PLANIFICACION, 'Tu marca, tu público y lo que preparas antes de publicar.', (
        ('Segmentos de tu público', ('/whatsapp/segmentos/',), 'Definir tu público'),
        ('Perfil de tu marca', ('/crm/perfil_empresa/',), 'Revisar el perfil de tu marca'),
        ('Plantillas de Meta', ('/whatsapp/plantillas/',), 'Preparar una plantilla'),
        ('Etiquetas', ('/whatsapp/etiquetas/',), 'Organizar tus etiquetas'),
    )),
    ('publicacion', PUBLICACION, 'Lo que sale hacia tu público: campañas, publicaciones y respuestas automáticas.', (
        ('Campañas', ('/whatsapp/campanas/',), 'Crear una campaña'),
        ('Publicaciones de Instagram', ('/publicaciones/instagram/',), 'Publicar en Instagram'),
        ('Publicaciones de Facebook', ('/publicaciones/facebook/',), 'Publicar en Facebook'),
        ('Secuencias', ('/whatsapp/secuencias/',), 'Crear una secuencia'),
        ('Enlaces de captación', ('/whatsapp/enlaces/',), 'Crear un enlace de captación'),
        ('Respuestas a comentarios', ('/respuestas-automaticas/instagram/', '/respuestas-automaticas/facebook/'),
         'Configurar respuestas a comentarios'),
    )),
    ('seguimiento', SEGUIMIENTO, 'Lo que responde tu público y cómo avanzan tus ventas.', (
        ('Conversaciones', ('/conversaciones/', '/conversaciones/whatsapp/abiertas/'), 'Responder conversaciones'),
        ('Comentarios', ('/comentarios/', '/comentarios/instagram/', '/comentarios/facebook/'), 'Responder comentarios'),
        ('Contactos', ('/contactos/', '/whatsapp/contacto/'), 'Ver tus contactos'),
        ('Pipeline de ventas', ('/crm/pipeline/',), 'Revisar el pipeline'),
        ('Citas', ('/agenda/citas/',), 'Ver las citas'),
        ('Reportes', ('/whatsapp/analytics/',), 'Ver los reportes'),
        ('Clientes', ('/crm/cliente/',), 'Ver tus clientes'),
        ('Conversaciones cerradas', ('/conversaciones/whatsapp/cerradas/',), 'Ver conversaciones cerradas'),
    )),
)


# Menú por redes (pedido del dueño, 2026-11-26: "depende de qué redes yo decidí conectar"). En el
# perfil normal, las entradas propias de una red solo aparecen si el usuario ve algún canal de esa
# red, y cada sección las agrupa por red. Lo genérico (etiquetas, segmentos, campañas, analíticas,
# clientes, embudo, agenda, automatizaciones, IA, bandeja unificada) no es de ninguna red y se ve
# siempre (salvo las entradas multirred, ver ENTRADAS_MULTIRED), igual que el tablero de sesiones, donde
# se conecta cualquier red, y que las guías de uso (GUIAS_USO). Ver perfiles.md §12.
# (clave, nombre, icono, proveedores de SesionWhatsApp, prefijos de URL de sus entradas)
REDES_MENU = (
    ('whatsapp', 'WhatsApp', 'fab fa-whatsapp', ('baileys', 'meta'), (
        '/whatsapp/conversaciones', '/whatsapp/contacto/', '/whatsapp/plantillas/', '/whatsapp/secuencias/',
        '/whatsapp/enlaces/',
    )),
    ('instagram', 'Instagram', 'fab fa-instagram', ('instagram',), ('/instagram/',)),
    ('facebook', 'Facebook', 'fab fa-facebook', ('messenger',), ('/facebook/',)),
    ('tiktok', 'TikTok', 'fab fa-tiktok', ('tiktok',), ('/tiktok/',)),
    ('youtube', 'YouTube', 'fab fa-youtube', ('youtube',), ('/youtube/',)),
    ('linkedin', 'LinkedIn', 'fab fa-linkedin', ('linkedin',), ('/linkedin/',)),
)
URL_CONECTAR_REDES = '/whatsapp/sesiones/'
# Guías de uso (pedido del dueño, 2026-11-28: "debería salir todas las guías de uso; solo sale WhatsApp"). Una sola
# entrada de Conexiones, sin subtítulo de red y visible con cualquier red conectada, abre la pantalla con una pestaña por
# guía (`whatsapp/view_centro.py`). Cada guía sigue siendo un Modulo con su permiso y su URL, que abre su pestaña. El
# menú pinta como "Guías de uso" la primera guía de red que el usuario ve, en este orden, y no lista las demás; la del
# CRM e IA nunca es la entrada (ENTRADAS_OCULTAS): se abre como pestaña. En las cinco, el menú marca esa entrada, y el
# título y la miga de pan "Guías de uso" los pone la vista: no van en NOMBRES_MENU, porque `addData` cambia con ese
# diccionario el título de lo que se pinte en la ruta, también el del aviso 403 de quien no tiene la guía.
GUIAS_DE_RED = ('/whatsapp/centro/', '/instagram/centro/', '/facebook/centro/', '/tiktok/centro/')
GUIAS_USO = (*GUIAS_DE_RED, '/crm/centro/')
NOMBRE_GUIAS_USO = 'Guías de uso'
# Endpoints y credenciales de API de los flujos (2026-12-06): del cliente, en Asistente IA junto a Flujos de chatbot;
# `scripts/mover_menu_endpoints_api.py` los saca de Plataforma.
URL_ENDPOINTS_API = '/crm/endpoints_api/'
# "Conexión de redes sociales" (decisión del dueño, 2026-12-05; antes "Conectar redes").
NOMBRES_MENU = {URL_CONECTAR_REDES: 'Conexión de redes sociales', URL_ENDPOINTS_API: 'Conexiones con otros sistemas (API)'}

# Menú corto, Fase A (aprobado por el dueño, 2026-11-27: "Fase A ya, Fase B después"). Nombres con las mismas palabras
# en todo el producto: se pintan en el menú y `scripts/menu_corto.py` los guarda también en `Modulo.nombre`.
# /crm/entrenamiento/ ya no se renombra aquí: se llama «Asistente» en `Modulo.nombre` (lote 1 del Asistente,
# `scripts/menu_asistente_dos_puertas.py`; decisión del dueño, 10-dic-2026).
RENOMBRES_MENU = {
    '/crm/rag/': 'Conocimiento',
    '/crm/departamentos_chatbots/': 'Flujos de chatbot',
    '/autenticacion/personas/': 'Clientes de la plataforma',
    '/whatsapp/monitoreo/': 'Monitoreo WhatsApp',
    '/whatsapp/enlaces/': 'Enlaces a WhatsApp',
    '/whatsapp/plantillas/': 'Plantillas de WhatsApp',
    # En la sección Analíticas (2026-12-05) "Analytics" no decía de qué; la pantalla mide mensajes y conversaciones.
    '/whatsapp/analytics/': 'Analítica de mensajes',
    '/publicaciones/planificador/': ENTRADA_PLANIFICADOR[1],
}
# Contactos y ventas (pedido del dueño, 2026-12-06: "está como que mucho, y prioriza el pipeline de ventas"): en el menú
# quedan Pipeline de ventas, Contactos y Citas. Clientes, Segmentos y Etiquetas se abren como pestañas de Contactos
# (`pestanas_contactos`, solo las que el rol puede abrir); el menú marca "Contactos" en las cuatro. Salen del menú solo si
# el usuario ve "Contactos" (como las cuentas por red con "Conexión de redes sociales"): sin ella no quedarían a un clic.
# Solo decide el menú: permisos, URLs y miga de pan no cambian.
URL_PIPELINE = '/crm/pipeline/'
URL_CONTACTOS = '/contactos/'
PESTANAS_CONTACTOS = (
    (URL_CONTACTOS, 'Contactos', 'fa fa-address-book'),
    ('/crm/cliente/', 'Clientes', 'fa fa-id-card'),
    ('/whatsapp/segmentos/', 'Segmentos', 'fa fa-filter'),
    ('/whatsapp/etiquetas/', 'Etiquetas', 'fa fa-tags'),
)
PESTANAS_FUERA_DEL_MENU = tuple(url for url, _nombre, _icono in PESTANAS_CONTACTOS[1:])
# Entradas que van primero en su sección, en este orden, antes que las demás (`presentar_entradas_menu`): en Planificador,
# la Planificación de contenido y después la conexión de redes (decisión del dueño, 2026-12-05); en Contactos y ventas,
# Pipeline de ventas, Contactos y Citas (2026-12-06). El orden vale dentro de cada sección: las de otra no se mezclan.
ENTRADAS_PRIMERAS = (ENTRADA_PLANIFICADOR[0], URL_CONECTAR_REDES, URL_PIPELINE, URL_CONTACTOS, '/agenda/citas/')
# Entradas de una red que se pintan sin su subtítulo, con la red en el nombre (pedido del dueño, 2026-12-04: "no
# entiendo por qué WhatsApp" bajo Campañas). Solo cambia el rótulo: se siguen viendo solo con esa red conectada
# (`entrada_visible` usa `red_de_url`, no el subtítulo).
SIN_SUBTITULO_RED = frozenset({'/whatsapp/enlaces/', '/whatsapp/plantillas/'})
# Nombres de las pantallas de cuentas por red (miga de pan y pantallas de permisos). No se pintan en el menú: ahí
# "Conexión de redes sociales" ocupa su lugar y, sin ella, cada red conserva su subtítulo.
RENOMBRES_CUENTAS = {
    '/whatsapp/sesiones/': 'Cuentas · WhatsApp',
    '/instagram/sesiones/': 'Cuentas · Instagram',
    '/facebook/sesiones/': 'Cuentas · Facebook',
    '/tiktok/sesiones/': 'Cuentas · TikTok',
    '/youtube/sesiones/': 'Cuentas · YouTube',
    '/linkedin/sesiones/': 'Cuentas · LinkedIn',
}
# Nombres de las guías en las pantallas de permisos y en los avisos: cada una es un permiso aparte. Tampoco se pintan
# en el menú: ahí, en el título y en la miga de pan las cinco son "Guías de uso".
RENOMBRES_GUIAS = {
    '/whatsapp/centro/': 'Guía de WhatsApp',
    '/instagram/centro/': 'Guía de Instagram',
    '/facebook/centro/': 'Guía de Facebook',
    '/tiktok/centro/': 'Guía de TikTok',
    '/crm/centro/': 'Guía del CRM e IA',
}
RENOMBRES_BASE = {**RENOMBRES_MENU, **RENOMBRES_CUENTAS, **RENOMBRES_GUIAS}
# Entradas que salen del menú sin perder la pantalla, el permiso ni la miga de pan (`modulos_del_menu`: ocultar del
# menú no quita el permiso ni bloquea la URL). Cada una queda a un clic: Reels, Videos e Historias, como pestañas de
# Publicaciones; Configuración de agenda, con su botón en Citas; Horarios de atención, en la tarjeta de cada cuenta; la
# guía del CRM e IA, como pestaña de Guías de uso (`whatsapp/view_centro.guias_disponibles`, solo las que el rol tiene;
# las de Instagram, Facebook y TikTok tampoco se listan, pero por GUIAS_DE_RED: la primera que el usuario ve es la
# entrada); Crear agente (rápido), con el botón «Crear asistente» del Asistente (solo si el rol lo tiene). Los dos
# árboles de Plataforma son de diagnóstico: se abren por su URL.
# El Centro de IA completo (/crm/centro-ia/) se reparte en las entradas de IA · Configuración e IA · Reportes
# (ENTRADAS_CONFIGURAR_IA).
# Objetos personalizados: oculto hasta conectarlo a la ficha del contacto y a la IA (decisión del dueño, 2026-11-28).
# Secuencias: oculta hasta unificarla con los flujos (decisión del dueño, 2026-11-28; no hay ninguna creada). Se abre
# desde Segmentos, Enlaces de captación y la guía de WhatsApp.
# Credenciales Meta App: una sola pantalla de credenciales (pedido del dueño, 2026-12-02); se editan en Conexiones de la
# plataforma › Meta › Credenciales y /seguridad/credencial-meta/ solo redirige allí. Se queda en el subtítulo
# "Conexiones de la plataforma" para la miga de pan.
ENTRADAS_OCULTAS = (
    '/publicaciones/todas/reels/', '/publicaciones/todas/videos/', '/publicaciones/todas/historias/',
    '/agenda/configuracion/', '/whatsapp/horarios/',
    '/crm/centro/',
    '/crm/entrenamiento/wizard/',
    '/seguridad/arbol-de-url/', '/seguridad/arbol-de-grupos-url/',
    '/crm/centro-ia/', '/objetos/', '/whatsapp/secuencias/',
    '/seguridad/credencial-meta/',
)
_REDES = {clave: {'clave': clave, 'nombre': nombre, 'icono': icono} for clave, nombre, icono, _, _ in REDES_MENU}
_ORDEN_RED = {clave: posicion for posicion, (clave, *_resto) in enumerate(REDES_MENU, start=1)}

# Configurar IA (pedido del dueño, 2026-11-27: verlo "como en MoAI"): una entrada por pantalla del Centro de IA. Las
# cuatro abren `crm/view_centro_ia.py` con solo sus pestañas; el Centro de IA completo (/crm/centro-ia/) sigue vivo
# pero sale del menú (ENTRADAS_OCULTAS). En producción las agrega `scripts/agregar_menu_configurar_ia.py` y
# `seed_modulos` las crea en instalaciones nuevas. En el menú van por su `orden`. "Equipos de marca"
# (`ENTRADA_EQUIPOS_ADMIN`, /crm/equipos-marca/, orden 5) es la quinta, pero la agrega su propio script
# (`scripts/agregar_menu_equipos_marca.py`): no está en esta tupla.
# IA · Configuración e IA · Reportes (decisión del dueño, 2026-12-05): Configurar IA se parte en dos secciones del
# Administrador. Configuración: claves, modelos, parámetros, Equipos de marca y sus Fichas técnicas por red. Reportes: Uso
# y costos y, como entradas propias, sus pestañas Consumo por usuario y Alertas de consumo (`?tab=`, la misma pantalla
# /crm/centro-ia/uso/), y Trazas IA. Las entradas con `?tab=` no dan acceso nuevo: `secure_module` compara la ruta por
# prefijo y la de estos Modulo nunca es prefijo de ninguna, así que el acceso sigue siendo el de /crm/centro-ia/.
# `scripts/agregar_menu_configurar_ia.py` solo agrega una entrada `?tab=` si la pantalla ya tiene esa pestaña.
# (url, nombre, orden dentro de la sección)
CONFIGURAR_IA = 'IA · Configuración'
REPORTES_IA = 'IA · Reportes'
ENTRADAS_CONFIGURAR_IA = (
    ('/crm/centro-ia/claves/', 'Claves y proveedores', 1),
    ('/crm/centro-ia/modelos/', 'Modelos y precios', 2),
    ('/crm/centro-ia/parametros/', 'Parámetros y límites', 3),
    ('/crm/centro-ia/uso/', 'Uso y costos', 4),
    ('/crm/centro-ia/uso/?tab=por_usuario', 'Consumo por usuario', 5),
    ('/crm/centro-ia/uso/?tab=alertas', 'Alertas de consumo', 6),
    ('/crm/equipos-marca/fichas/', 'Fichas técnicas por red', 6),
)

# Con "Conexión de redes sociales" en la sección, las sesiones de cada red no se listan aparte: se llega a ellas desde ahí
# (pedido del dueño, 2026-11-27). Solo decide el menú: permisos y URLs no cambian.
SESIONES_POR_RED = ('/instagram/sesiones/', '/facebook/sesiones/', '/tiktok/sesiones/', '/youtube/sesiones/',
                    '/linkedin/sesiones/')


# Entradas multirred (decisión del dueño, 2026-11-27: un equipo que solo tiene WhatsApp no ve "Comentarios"
# ni "Publicaciones" vacías). Son genéricas (sin subtítulo de red), pero en el perfil normal solo se pintan
# si el equipo tiene alguna de sus redes. /conversaciones/ no está: se ve siempre. Gana el primer prefijo: Reels,
# Videos e Historias van antes que /publicaciones/, con las redes que entregan ese tipo de contenido
# (`whatsapp.publicaciones_unificadas.SEGMENTOS_DE_RED`, verificado en seguridad/test_menu_por_tipo.py).
# (prefijo de URL, claves de REDES_MENU que la justifican)
ENTRADAS_MULTIRED = (
    ('/comentarios/', ('instagram', 'facebook', 'tiktok', 'youtube', 'linkedin')),
    ('/publicaciones/todas/reels/', ('instagram', 'facebook', 'youtube')),
    ('/publicaciones/todas/videos/', ('instagram', 'facebook', 'tiktok', 'youtube', 'linkedin')),
    ('/publicaciones/todas/historias/', ('instagram', 'facebook')),
    ('/publicaciones/planificador/', ('instagram', 'facebook', 'tiktok')),
    ('/publicaciones/', ('instagram', 'facebook', 'tiktok', 'youtube', 'linkedin')),
    ('/contactos/', ('whatsapp', 'instagram', 'facebook', 'tiktok')),
)


def red_de_url(url):
    """Red a la que pertenece una entrada del menú, o None si es genérica (las guías de uso lo son)."""
    url = (url or '').lower()
    if url in GUIAS_USO:
        return None
    for clave, _nombre, _icono, _proveedores, prefijos in REDES_MENU:
        if any(url.startswith(prefijo) for prefijo in prefijos):
            return clave
    return None


def entrada_visible(url, redes):
    """Si el menú del perfil normal pinta una entrada con las redes del equipo (`redes_visibles`): la de una
    red, si el equipo la tiene; la multirred, si tiene alguna de las suyas; la genérica, siempre. Solo
    decide el menú: el permiso y la URL no cambian."""
    red = red_de_url(url)
    if red:
        return red in redes
    url = (url or '').lower()
    for prefijo, suyas in ENTRADAS_MULTIRED:
        if url.startswith(prefijo):
            return any(clave in redes for clave in suyas)
    return True


def redes_visibles(usuario):
    """Redes con al menos una cuenta del equipo del usuario (`permisos_sesion.sesiones_del_usuario`:
    dueño o miembro, pausadas incluidas, porque pausar una cuenta no quita el acceso a sus datos).
    Una sola consulta, sin importar cuántas entradas tenga el menú."""
    from whatsapp.models import SesionWhatsApp
    from whatsapp.permisos_sesion import sesiones_del_usuario
    proveedores = set(
        SesionWhatsApp.objects.filter(pk__in=sesiones_del_usuario(usuario)).values_list('proveedor', flat=True).distinct()
    )
    return {clave for clave, _nombre, _icono, propios, _prefijos in REDES_MENU if proveedores.intersection(propios)}


def _nombre_sin_red(nombre, red):
    """'Sesiones · Instagram' -> 'Sesiones' bajo el subtítulo Instagram; también quita un 'de', 'en' o
    'para' que quede al final ('Comentarios de Instagram' -> 'Comentarios'). Si queda vacío, el original."""
    nombre = nombre or ''
    if not nombre.lower().endswith(red.lower()):
        return nombre
    recortado = nombre[:-len(red)].rstrip(' ·-–')
    recortado = re.sub(r'\s+(?:de|en|para)$', '', recortado, flags=re.IGNORECASE).rstrip(' ·-–')
    return recortado or nombre


_RUTA_DE_CONTENIDO = re.compile(r'^/publicaciones/[^/]+/({})/'.format(
    '|'.join(re.escape(url.rstrip('/').rsplit('/', 1)[1]) for url, _nombre, _orden in ENTRADAS_CONTENIDO)))


def ruta_del_menu(ruta):
    """Ruta con la que el menú elige la entrada activa: `/publicaciones/<red>/<tipo>/` cuenta como la entrada de ese
    tipo de contenido (`/publicaciones/todas/<tipo>/`, ENTRADAS_CONTENIDO) sea cual sea la red."""
    ruta = (ruta or '').lower()
    tipo = _RUTA_DE_CONTENIDO.match(ruta)
    return f'/publicaciones/todas/{tipo.group(1)}/' if tipo else ruta


def presentar_entradas_menu(modulos, agrupar=True, visibles=None, ruta=None):
    """Entradas de una sección del menú listas para pintar (solo presentación, nada se guarda).

    En los dos perfiles, la Planificación de contenido y "Conexión de redes sociales" (`ENTRADAS_PRIMERAS`) van primero y la
    segunda con el nombre de `NOMBRES_MENU`; si el usuario la ve
    (`visibles`: ids que pinta el menú; None = todas), las sesiones de cada red (SESIONES_POR_RED) no se listan.
    De las guías de red (GUIAS_DE_RED) solo queda la primera que el usuario ve, con el nombre "Guías de uso", sin
    subtítulo y marcada como activa en cualquiera de las cinco guías; su `buscar_menu` suma las que reemplaza.
    Con `agrupar` (perfil normal), las
    demás van primero las genéricas y luego las de cada red en el orden de REDES_MENU, con su subtítulo,
    conservando el orden de siempre dentro de cada grupo; sin `agrupar`, en el orden de siempre. Cada una lleva
    `red_menu` (subtítulo), `nombre_menu` (rótulo sin la red), `etiqueta_menu` (nombre completo para
    `aria-label`, p. ej. "Conversaciones · Instagram") y `buscar_menu` (texto para el buscador del menú: el
    nombre completo más el de la base, así "Conexión de redes sociales" también responde a "sesiones"). Con `ruta`, marca
    `activo_menu` en la entrada visible de URL más larga que la cubre (`ruta_del_menu`): en Reels no se marca
    también "Publicaciones".
    """
    entradas = [modulo for modulo in (modulos or []) if (modulo.url or '').lower() not in ENTRADAS_OCULTAS]
    if any((modulo.url or '').lower() == URL_CONECTAR_REDES and (visibles is None or modulo.id in visibles)
           for modulo in entradas):
        entradas = [modulo for modulo in entradas if (modulo.url or '').lower() not in SESIONES_POR_RED]
    contactos = next((modulo for modulo in entradas if (modulo.url or '').lower() == URL_CONTACTOS
                      and (visibles is None or modulo.id in visibles)), None)
    if contactos:
        entradas = [modulo for modulo in entradas if (modulo.url or '').lower() not in PESTANAS_FUERA_DEL_MENU]
    guias =sorted((modulo for modulo in entradas if (modulo.url or '').lower() in GUIAS_DE_RED
                    and (visibles is None or modulo.id in visibles)),
                   key=lambda modulo: GUIAS_DE_RED.index(modulo.url.lower()))
    entradas = [modulo for modulo in entradas
                if (modulo.url or '').lower() not in GUIAS_DE_RED or (guias and modulo is guias[0])]
    for modulo in entradas:
        red = (None if not agrupar or (modulo.url or '').lower() in SIN_SUBTITULO_RED
               else _REDES.get(red_de_url(modulo.url)))
        modulo.red_menu = red
        if modulo.url in NOMBRES_MENU:
            modulo.nombre_menu = modulo.etiqueta_menu = NOMBRES_MENU[modulo.url]
        elif guias and modulo is guias[0]:
            modulo.nombre_menu = modulo.etiqueta_menu = NOMBRE_GUIAS_USO
        elif (modulo.url or '').lower() in RENOMBRES_MENU:
            modulo.nombre_menu = modulo.etiqueta_menu = RENOMBRES_MENU[(modulo.url or '').lower()]
        elif red:
            modulo.nombre_menu = _nombre_sin_red(modulo.nombre, red['nombre'])
            modulo.etiqueta_menu = f"{modulo.nombre_menu} · {red['nombre']}"
        else:
            modulo.nombre_menu = modulo.etiqueta_menu = modulo.nombre
        modulo.buscar_menu = modulo.etiqueta_menu if modulo.etiqueta_menu == modulo.nombre else (
            f'{modulo.etiqueta_menu} {modulo.nombre}')
    if guias:
        guias[0].buscar_menu = ' '.join([NOMBRE_GUIAS_USO, *(modulo.nombre for modulo in guias)])

    ruta_menu = ruta_del_menu(ruta)
    if guias and ruta_menu in GUIAS_USO:
        ruta_menu = guias[0].url.lower()
    if contactos and any(ruta_menu.startswith(url) for url in PESTANAS_FUERA_DEL_MENU):
        ruta_menu = URL_CONTACTOS
    coinciden = [modulo for modulo in entradas if ruta_menu and modulo.url and (visibles is None or modulo.id in visibles)
                 and ruta_menu.startswith(modulo.url.lower())]
    largo = max((len(modulo.url) for modulo in coinciden), default=0)
    activos = {id(modulo) for modulo in coinciden if len(modulo.url) == largo}
    for modulo in entradas:
        modulo.activo_menu = id(modulo) in activos

    def orden(par):
        posicion, modulo = par
        if (modulo.url or '').lower() in ENTRADAS_PRIMERAS:
            return ENTRADAS_PRIMERAS.index(modulo.url.lower()) - len(ENTRADAS_PRIMERAS), posicion
        return _ORDEN_RED.get((modulo.red_menu or {}).get('clave'), 0), posicion
    return [modulo for _posicion, modulo in sorted(enumerate(entradas), key=orden)]


def armar_secciones_administrativas(secciones, visibles=None):
    """Menú del perfil Administrador a partir de sus secciones (función pura; nada se guarda).

    `secciones`: las secciones activas con perfil Administrador, ya en el orden del menú, cada una con `nombre`, `icono`
    y `modulos` (sus módulos activos ordenados por `orden`, `id`). `visibles`: ids de módulo del usuario (None = todos).
    Dentro de cada sección quedan los módulos del usuario; las ocultas (ENTRADAS_OCULTAS) se quedan para la miga de pan
    mientras la sección tenga alguna visible; una sección sin visibles no sale. Una sección con una sola pantalla (sin
    contar las ocultas) lleva `enlace` y el menú la pinta como enlace directo (decisión del dueño, 2026-12-08: como Resumen, igual que
    "Panel" en el perfil Normal). Devuelve SimpleNamespace con `nombre`, `icono`, `modulos_activos` y `enlace`, la misma
    forma que leen `templates/base.html`, `migas.seccion_del_modulo` y `arbol_modulos`."""
    menu = []
    for seccion in secciones:
        propios = [modulo for modulo in seccion.modulos if visibles is None or modulo.id in visibles]
        mostradas = [modulo for modulo in propios if (modulo.url or '').lower() not in ENTRADAS_OCULTAS]
        if not mostradas:
            continue
        todas = [modulo for modulo in seccion.modulos if (modulo.url or '').lower() not in ENTRADAS_OCULTAS]
        enlace = mostradas[0].url if len(todas) == 1 else ''
        menu.append(SimpleNamespace(nombre=seccion.nombre, icono=seccion.icono, modulos_activos=propios, enlace=enlace))
    return menu


def secciones_administrativas(modulos_id):
    """Menú del perfil Administrador (pedido del dueño, 2026-11-27: "usuario perfil normal y perfil administrador
    tienen los mismos módulos, está mal eso"): las secciones activas con perfil Administrador por `prioridad` e `id`,
    con sus módulos activos por `orden` e `id`, filtradas por `modulos_id` (ver `armar_secciones_administrativas`).
    Las secciones de cliente no salen, aunque sus pantallas siguen permitidas. Una consulta más un prefetch."""
    from django.db.models import F, Prefetch

    from .models import Modulo, ModuloGrupo
    secciones = ModuloGrupo.objects.filter(status=True, perfil=ADMINISTRATIVO).order_by(
        F('prioridad').asc(nulls_last=True), 'id').prefetch_related(
        Prefetch('modulos', queryset=Modulo.objects.filter(status=True).order_by('orden', 'id'), to_attr='activos'))
    return armar_secciones_administrativas(
        [SimpleNamespace(nombre=s.nombre, icono=s.icono, modulos=s.activos) for s in secciones],
        {pk for pk in modulos_id or () if pk})
