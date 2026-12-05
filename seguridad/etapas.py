"""Secciones del menú lateral por tipo de cosa, más la sección administrativa Plataforma.

Pedido del dueño (2026-11-27): ordenar el menú "por lo que son las cosas y no por etapas": "en un grupo
poder identificar conversaciones, publicaciones, reels, historias… y otro para las conexiones", con lo de
administrador aparte. Quedan Mensajes, Contenido, Contactos y ventas, Campañas, Conexiones, Asistente IA y
Ajustes. El perfil Administrador (2026-11-27) no las ve: su menú es solo de administración, con una sección por
cada subtítulo de Plataforma (`secciones_administrativas`). El inicio del cliente sigue por etapas
(`ETAPAS_INICIO`). Este módulo es la única fuente de las reglas del menú: las usan
`scripts/reagrupar_menu_por_tipo.py`, la lista de `seed_modulos` (verificada en `seguridad/tests.py` y
`seguridad/test_menu_por_tipo.py`) y el menú de `templates/base.html`. Ver .ai/docs/perfiles.md §8.
"""
import re
from types import SimpleNamespace

from .perfiles import (INICIO_ADMINISTRATIVO, PANTALLAS_SOLO_ADMINISTRATIVAS, SECCION_ADMINISTRATIVA,
                       es_ruta_administrativa, rutas_administrativas)

MENSAJES = 'Mensajes'
CONTENIDO = 'Contenido'
CONTACTOS_Y_VENTAS = 'Contactos y ventas'
CAMPANAS = 'Campañas'
CONEXIONES = 'Conexiones'
ASISTENTE_IA = 'Asistente IA'
AJUSTES = 'Ajustes'

# (sección, icono, fragmentos de URL). Primero se revisa si la URL es administrativa (va a Plataforma);
# después gana la primera sección que tenga un fragmento contenido en la URL. Una URL que ninguna cubre queda
# sin sección y `scripts/reagrupar_menu_por_tipo.py` se niega a aplicar hasta que se agregue aquí.
SECCIONES_MENU = (
    (MENSAJES, 'fa fa-comments', (
        '/conversaciones', '/respuestas-automaticas/', '/reglas-comentarios/', '/whatsapp/analytics/', '/whatsapp/supervision/',
    )),
    # Comentarios va con Publicaciones (pedido del dueño, 2026-11-28: "esa URL debería estar en el grupo de
    # Publicaciones"): la lista es el segmento "Comentarios" de Publicaciones. En producción la mueve
    # `scripts/mover_menu_comentarios.py`. Las reglas de comentarios siguen en Mensajes.
    (CONTENIDO, 'fa fa-photo-film', ('/publicaciones/', '/comentarios/')),
    (CONTACTOS_Y_VENTAS, 'fa fa-address-book', (
        '/contactos/', '/whatsapp/contacto/', '/crm/cliente/', '/pipeline/', '/agenda/citas/', '/whatsapp/segmentos/',
        '/whatsapp/etiquetas/', '/cotizador/',
    )),
    (CAMPANAS, 'fa fa-bullhorn', (
        '/whatsapp/campanas/', '/whatsapp/secuencias/', '/whatsapp/enlaces/', '/whatsapp/plantillas/',
    )),
    (CONEXIONES, 'fa fa-share-nodes', (
        '/sesiones/', '/whatsapp/centro/', '/instagram/centro/', '/facebook/centro/', '/tiktok/centro/',
        '/crm/centro/', '/whatsapp/horarios/',
    )),
    (ASISTENTE_IA, 'fa fa-robot', (
        '/crm/entrenamiento', '/crm/rag/', '/crm/departamentos_chatbots/', '/automatizacion/',
        '/crm/mi-equipo-de-marca/', '/crm/constructor/',
    )),
    (AJUSTES, 'fa fa-sliders', (
        '/crm/perfil_empresa/', '/agenda/configuracion/', '/objetos/',
    )),
)
ICONO_PLATAFORMA = 'fa fa-server'
ORDEN = (MENSAJES, CONTENIDO, CONTACTOS_Y_VENTAS, CAMPANAS, CONEXIONES, ASISTENTE_IA, AJUSTES, SECCION_ADMINISTRATIVA)
ICONOS = {**{seccion: icono for seccion, icono, _ in SECCIONES_MENU}, SECCION_ADMINISTRATIVA: ICONO_PLATAFORMA}

# Reels, Videos e Historias (pedido del dueño, 2026-11-27): accesos del menú a los tipos de contenido de la vista
# unificada (`fastchatdj/urls.py`, `/publicaciones/<red>/<segmento>/`). Son Modulo propios para que salgan en
# Contenido, pero no dan acceso nuevo: `secure_module` compara por prefijo y `/publicaciones/` ya los cubre, y
# `scripts/reagrupar_menu_por_tipo.py` los da solo a los roles que tienen `/publicaciones/`.
# (url, nombre, orden dentro de Contenido; "Publicaciones" va con orden 0)
ENTRADAS_CONTENIDO = (
    ('/publicaciones/todas/reels/', 'Reels', 1),
    ('/publicaciones/todas/videos/', 'Videos', 2),
    ('/publicaciones/todas/historias/', 'Historias', 3),
)

# Planificador de contenido (lote 1, 2026-11-27): Contenido › Planificador. Tampoco da acceso nuevo: `/publicaciones/`
# lo cubre por prefijo. No va en ENTRADAS_CONTENIDO porque no es un tipo de la vista unificada; en producción lo
# agrega `scripts/agregar_menu_planificador.py`. Ver .ai/docs/planificador_contenido.md.
ENTRADA_PLANIFICADOR = ('/publicaciones/planificador/', 'Planificador', 4)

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
# Resultados por red y de pauta (lotes P1d/P1e, 2026-12-02): Contenido › Resultados por red, Campañas › Resultados de
# pauta y, para el Administrador, Plataforma › Resultados de clientes. Las del cliente no dan acceso nuevo
# (`/publicaciones/` y `/whatsapp/campanas/` las cubren por prefijo); las agrega `scripts/agregar_menu_resultados.py`.
# Ver .ai/docs/metricas_diarias.md § Pantallas. (url, nombre, orden, url hermana o None si va en Plataforma)
ENTRADAS_RESULTADOS = (
    ('/publicaciones/resultados/', 'Resultados por red', 5, '/publicaciones/'),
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
                       ENTRADA_CONSTRUCTOR[0],
                       *(url for url, *_resto in ENTRADAS_RESULTADOS), *(url for url, *_resto in ENTRADAS_PAUTA_IA))


def seccion_de_url(url, rutas_administrativas=PANTALLAS_SOLO_ADMINISTRATIVAS):
    """Sección del menú de una URL de módulo, o None si ninguna regla la cubre."""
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
        ('Publicaciones de Instagram', ('/instagram/publicaciones/',), 'Publicar en Instagram'),
        ('Publicaciones de Facebook', ('/facebook/publicaciones/',), 'Publicar en Facebook'),
        ('Secuencias', ('/whatsapp/secuencias/',), 'Crear una secuencia'),
        ('Enlaces de captación', ('/whatsapp/enlaces/',), 'Crear un enlace de captación'),
        ('Respuestas a comentarios', ('/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/'),
         'Configurar respuestas a comentarios'),
    )),
    ('seguimiento', SEGUIMIENTO, 'Lo que responde tu público y cómo avanzan tus ventas.', (
        ('Conversaciones', ('/conversaciones/', '/whatsapp/conversaciones/'), 'Responder conversaciones'),
        ('Comentarios', ('/comentarios/', '/instagram/comentarios/', '/facebook/comentarios/'), 'Responder comentarios'),
        ('Contactos', ('/contactos/', '/whatsapp/contacto/'), 'Ver tus contactos'),
        ('Pipeline de ventas', ('/crm/pipeline/',), 'Revisar el pipeline'),
        ('Citas', ('/agenda/citas/',), 'Ver las citas'),
        ('Reportes', ('/whatsapp/analytics/',), 'Ver los reportes'),
        ('Clientes', ('/crm/cliente/',), 'Ver tus clientes'),
        ('Conversaciones cerradas', ('/whatsapp/conversaciones-finalizadas/',), 'Ver conversaciones cerradas'),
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
NOMBRES_MENU = {URL_CONECTAR_REDES: 'Conectar redes'}

# Menú corto, Fase A (aprobado por el dueño, 2026-11-27: "Fase A ya, Fase B después"). Nombres con las mismas palabras
# en todo el producto: se pintan en el menú y `scripts/menu_corto.py` los guarda también en `Modulo.nombre`.
RENOMBRES_MENU = {
    '/crm/entrenamiento/': 'Agentes de IA',
    '/crm/rag/': 'Conocimiento',
    '/crm/departamentos_chatbots/': 'Flujos de chatbot',
    '/autenticacion/personas/': 'Clientes de la plataforma',
    '/whatsapp/monitoreo/': 'Monitoreo WhatsApp',
    '/whatsapp/enlaces/': 'Enlaces a WhatsApp',
    '/whatsapp/plantillas/': 'Plantillas de WhatsApp',
}
# Entradas de una red que se pintan sin su subtítulo, con la red en el nombre (pedido del dueño, 2026-12-04: "no
# entiendo por qué WhatsApp" bajo Campañas). Solo cambia el rótulo: se siguen viendo solo con esa red conectada
# (`entrada_visible` usa `red_de_url`, no el subtítulo).
SIN_SUBTITULO_RED = frozenset({'/whatsapp/enlaces/', '/whatsapp/plantillas/'})
# Nombres de las pantallas de cuentas por red (miga de pan y pantallas de permisos). No se pintan en el menú: ahí
# "Conectar redes" ocupa su lugar y, sin ella, cada red conserva su subtítulo.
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
# entrada); Crear agente (rápido), con el botón "Crear agente guiado" de Agentes de IA (solo si el rol lo tiene). Los dos
# árboles de Plataforma son de diagnóstico: se abren por su URL.
# El Centro de IA completo (/crm/centro-ia/) se reparte en las entradas de Configurar IA (ENTRADAS_CONFIGURAR_IA).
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
# (`scripts/agregar_menu_equipos_marca.py`): no está en esta tupla. Su prefijo va en el subtítulo CONFIGURAR_IA de
# SUBGRUPOS_MENU, entre '/crm/centro-ia/' y '/whatsapp/trazas/' (la sección sigue ese orden).
# (url, nombre, orden dentro de la sección)
CONFIGURAR_IA = 'Configurar IA'
ENTRADAS_CONFIGURAR_IA = (
    ('/crm/centro-ia/claves/', 'Claves y proveedores', 1),
    ('/crm/centro-ia/modelos/', 'Modelos y precios', 2),
    ('/crm/centro-ia/parametros/', 'Parámetros y límites', 3),
    ('/crm/centro-ia/uso/', 'Uso y costos', 4),
)

# Subtítulos de Plataforma por tema (pedido del dueño, 2026-11-27). Gana el primer subtítulo con un prefijo de la
# URL. Los de Ajustes (Mis redes, Asistente IA y Atención) pasaron a ser las secciones Conexiones, Asistente IA y
# Ajustes. En el perfil Administrador cada subtítulo es una sección del menú, en este orden y, dentro, sus entradas en
# el orden de sus prefijos (`secciones_administrativas`): es la consola de propuestas/modelo_perfiles.md (Configurar IA
# lleva la trazabilidad; la auditoría va a Técnico). Donde Plataforma se pinta entera, usan el mismo campo que los
# subtítulos de red (`red_menu`), así el buscador del menú (static/js/base-admin.js) también los oculta cuando no queda
# ninguna entrada debajo.
SUBGRUPOS_MENU = (
    ('Resumen', 'fa fa-gauge-high', ('/seguridad/resumen-plataforma/',)),
    ('Clientes y usuarios', 'fa fa-users', ('/autenticacion/personas/', '/autenticacion/usuario/', '/seguridad/empresas/',
                                            '/seguridad/grupo/')),
    ('Conexiones de la plataforma', 'fa fa-plug', ('/seguridad/conexiones/', '/seguridad/credencial-meta/',
                                                   '/whatsapp/tarifas/', '/crm/endpoints_api/')),
    (CONFIGURAR_IA, 'fa fa-microchip', ('/crm/centro-ia/', '/crm/equipos-marca/', '/whatsapp/trazas/')),
    ('Monitoreo', 'fa fa-heart-pulse', ('/whatsapp/monitoreo/', '/instagram/monitoreo/', '/facebook/monitoreo/',
                                        '/tiktok/monitoreo/')),
    ('Sitio', 'fa fa-globe', ('/seguridad/configuracion/', '/seguridad/terminosycondiciones/',
                              '/seguridad/administracion-mails/', '/seguridad/webpush-broadcast/',
                              '/seguridad/documentacion/')),
    ('Catálogos', 'fa fa-list', ('/area-geografica/', '/crm/industria/', '/crm/actividad_economica/')),
    ('Técnico', 'fa fa-screwdriver-wrench', ('/seguridad/modulogrupo/', '/seguridad/modulo/urls/',
                                             '/seguridad/arbol-de-url/', '/seguridad/arbol-de-grupos-url/',
                                             '/seguridad/databasebackup/', '/seguridad/auditoria/')),
    # Al final para no mover la posición de los subtítulos que ya existían (lotes P1d/P1e, 2026-12-02).
    ('Resultados de clientes', 'fa fa-chart-line', ('/seguridad/resultados-redes/', '/seguridad/resultados-pauta/',
                                                    '/seguridad/pauta-ia/')),
)
_SUBGRUPOS = tuple((posicion, {'clave': f'grupo-{posicion}', 'nombre': nombre, 'icono': icono}, prefijos)
                   for posicion, (nombre, icono, prefijos) in enumerate(SUBGRUPOS_MENU))
# Con "Conectar redes" en la sección, las sesiones de cada red no se listan aparte: se llega a ellas desde ahí
# (pedido del dueño, 2026-11-27). Solo decide el menú: permisos y URLs no cambian.
SESIONES_POR_RED = ('/instagram/sesiones/', '/facebook/sesiones/', '/tiktok/sesiones/', '/youtube/sesiones/',
                    '/linkedin/sesiones/')


def subgrupo_de_url(url):
    """(posición, subtítulo) del grupo de Plataforma de una entrada, o (None, None)."""
    url = (url or '').lower()
    for posicion, subgrupo, prefijos in _SUBGRUPOS:
        if any(url.startswith(prefijo) for prefijo in prefijos):
            return posicion, subgrupo
    return None, None

# Entradas multirred (decisión del dueño, 2026-11-27: un equipo que solo tiene WhatsApp no ve "Comentarios"
# ni "Publicaciones" vacías). Son genéricas (sin subtítulo de red), pero en el perfil normal solo se pintan
# si el equipo tiene alguna de sus redes. /conversaciones/ no está: se ve siempre. Gana el primer prefijo: Reels,
# Videos e Historias van antes que /publicaciones/, con las redes que entregan ese tipo de contenido
# (`whatsapp.publicaciones_unificadas.SEGMENTOS_DE_RED`, verificado en seguridad/test_menu_por_tipo.py).
# (prefijo de URL, claves de REDES_MENU que la justifican)
ENTRADAS_MULTIRED = (
    ('/comentarios/', ('instagram', 'facebook', 'tiktok', 'youtube', 'linkedin')),
    ('/publicaciones/todas/reels/', ('instagram', 'facebook', 'youtube')),
    ('/publicaciones/todas/videos/', ('instagram', 'facebook', 'youtube', 'linkedin')),
    ('/publicaciones/todas/historias/', ('instagram', 'facebook')),
    ('/publicaciones/planificador/', ('instagram', 'facebook')),
    ('/publicaciones/', ('instagram', 'facebook', 'youtube', 'linkedin')),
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


def presentar_entradas_menu(modulos, agrupar=True, visibles=None, ruta=None, subgrupos=True):
    """Entradas de una sección del menú listas para pintar (solo presentación, nada se guarda).

    En los dos perfiles, "Conectar redes" (`NOMBRES_MENU`) va primero y con ese nombre; si el usuario la ve
    (`visibles`: ids que pinta el menú; None = todas), las sesiones de cada red (SESIONES_POR_RED) no se listan.
    De las guías de red (GUIAS_DE_RED) solo queda la primera que el usuario ve, con el nombre "Guías de uso", sin
    subtítulo y marcada como activa en cualquiera de las cinco guías; su `buscar_menu` suma las que reemplaza.
    Las entradas de Plataforma van por los subtítulos de SUBGRUPOS_MENU, salvo con `subgrupos` en False (el menú del
    perfil Administrador, donde cada subtítulo ya es una sección). Con `agrupar` (perfil normal), las
    demás van primero las genéricas y luego las de cada red en el orden de REDES_MENU, con su subtítulo,
    conservando el orden de siempre dentro de cada grupo; sin `agrupar`, en el orden de siempre. Cada una lleva
    `red_menu` (subtítulo), `nombre_menu` (rótulo sin la red), `etiqueta_menu` (nombre completo para
    `aria-label`, p. ej. "Conversaciones · Instagram") y `buscar_menu` (texto para el buscador del menú: el
    nombre completo más el de la base, así "Conectar redes" también responde a "sesiones"). Con `ruta`, marca
    `activo_menu` en la entrada visible de URL más larga que la cubre (`ruta_del_menu`): en Reels no se marca
    también "Publicaciones".
    """
    entradas = [modulo for modulo in (modulos or []) if (modulo.url or '').lower() not in ENTRADAS_OCULTAS]
    if any((modulo.url or '').lower() == URL_CONECTAR_REDES and (visibles is None or modulo.id in visibles)
           for modulo in entradas):
        entradas = [modulo for modulo in entradas if (modulo.url or '').lower() not in SESIONES_POR_RED]
    guias = sorted((modulo for modulo in entradas if (modulo.url or '').lower() in GUIAS_DE_RED
                    and (visibles is None or modulo.id in visibles)),
                   key=lambda modulo: GUIAS_DE_RED.index(modulo.url.lower()))
    entradas = [modulo for modulo in entradas
                if (modulo.url or '').lower() not in GUIAS_DE_RED or (guias and modulo is guias[0])]
    for modulo in entradas:
        modulo.orden_subgrupo, subgrupo = subgrupo_de_url(modulo.url) if subgrupos else (None, None)
        red = (None if subgrupo or not agrupar or (modulo.url or '').lower() in SIN_SUBTITULO_RED
               else _REDES.get(red_de_url(modulo.url)))
        modulo.red_menu = subgrupo or red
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
    coinciden = [modulo for modulo in entradas if ruta_menu and modulo.url and (visibles is None or modulo.id in visibles)
                 and ruta_menu.startswith(modulo.url.lower())]
    largo = max((len(modulo.url) for modulo in coinciden), default=0)
    activos = {id(modulo) for modulo in coinciden if len(modulo.url) == largo}
    for modulo in entradas:
        modulo.activo_menu = id(modulo) in activos

    def orden(par):
        posicion, modulo = par
        subgrupo = -1 if modulo.orden_subgrupo is None else modulo.orden_subgrupo
        if modulo.url in NOMBRES_MENU:
            return subgrupo, -1, posicion
        red = (modulo.red_menu or {}).get('clave') if modulo.orden_subgrupo is None else None
        return subgrupo, _ORDEN_RED.get(red, 0), posicion
    return [modulo for _posicion, modulo in sorted(enumerate(entradas), key=orden)]


OTRAS_PANTALLAS = ('Otras pantallas', 'fa fa-ellipsis')


def _indice_de_prefijo(url, prefijos):
    """Posición del primer prefijo de `prefijos` que cubre `url` (o el final): el orden de las entradas en su sección."""
    url = (url or '').lower()
    return next((indice for indice, prefijo in enumerate(prefijos) if url.startswith(prefijo)), len(prefijos))


def secciones_administrativas(modulos, rutas=None):
    """Menú del perfil Administrador (pedido del dueño, 2026-11-27: "usuario perfil normal y perfil administrador
    tienen los mismos módulos, está mal eso"): solo administración, con una sección por subtítulo de Plataforma
    (SUBGRUPOS_MENU) en su orden y, dentro, en el orden de sus prefijos (a igual prefijo, el de `modulos`: las entradas
    del menú del usuario, ya ordenadas). Toma solo las administrativas; las de cliente no salen, aunque siguen
    permitidas. Las administrativas sin subtítulo van al final,
    en OTRAS_PANTALLAS. Las ocultas (ENTRADAS_OCULTAS) quedan en su sección para la miga de pan mientras la sección tenga
    alguna visible; una sección solo con ocultas no sale. Si una sección solo muestra el inicio del perfil (Resumen),
    lleva `enlace` y el menú la pinta como enlace directo, igual que "Panel" en el perfil Normal. Solo presentación: nada
    se guarda."""
    rutas = rutas_administrativas() if rutas is None else rutas
    por_posicion = {}
    for modulo in modulos or []:
        if es_ruta_administrativa(modulo.url, rutas):
            por_posicion.setdefault(subgrupo_de_url(modulo.url)[0], []).append(modulo)
    otras = {'nombre': OTRAS_PANTALLAS[0], 'icono': OTRAS_PANTALLAS[1]}
    secciones = []
    for posicion, subgrupo, prefijos in (*_SUBGRUPOS, (None, otras, ())):
        entradas = sorted(por_posicion.get(posicion, []), key=lambda modulo: _indice_de_prefijo(modulo.url, prefijos))
        visibles = [modulo for modulo in entradas if (modulo.url or '').lower() not in ENTRADAS_OCULTAS]
        if not visibles:
            continue
        enlace = visibles[0].url if len(visibles) == 1 and visibles[0].url == INICIO_ADMINISTRATIVO else ''
        secciones.append(SimpleNamespace(nombre=subgrupo['nombre'], icono=subgrupo['icono'], modulos_activos=entradas,
                                         enlace=enlace))
    return secciones
