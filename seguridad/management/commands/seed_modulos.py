"""Seed del sidebar: BORRA (delete real) todo el catalogo y lo recrea.

Comportamiento (RESET destructivo):
  1. Elimina con `.delete()` TODOS los `GroupModulo`, `ModuloGrupo` y `Modulo`.
  2. Crea desde cero los `Modulo` y `ModuloGrupo` definidos en `SECCIONES`, mas
     los `Modulo` de `FUERA_DEL_MENU` (con permiso, sin seccion: las llaves por red y los contactos por red).
  3. Crea (o reutiliza) el grupo `Administrador` y le asigna TODOS los modulos
     via `GroupModulo`.

Las secciones son las del menú por tipo (Mensajes y publicaciones, Analíticas, Planificador,
Contactos y ventas, Campañas, Asistente IA, Ajustes; 2026-12-05) y las diez del perfil Administrador
(perfil `administrativo`, prioridad 81-90; lote secciones_admin_2, 2026-12-08), con las mismas
reglas de `seguridad/etapas.py` y el orden de entradas de la estructura aprobada (lo
verifican `seguridad/tests.py` y `seguridad/test_menu_por_tipo.py`). Mensajes y publicaciones
lleva las conversaciones de la bandeja única (`/conversaciones/`), la vista unificada
`/publicaciones/` con Reels, Videos, Historias y sus comentarios (`/comentarios/`); Analíticas,
Resultados por red (`/publicaciones/resultados/`), la analítica de mensajes y la supervisión;
Planificador, la Planificación de contenido (`/publicaciones/planificador/`, primero), las
cuentas, las guías y los horarios; Contactos y ventas `/contactos/`, e IA · Configuración e IA · Reportes las
entradas de Configurar IA (`etapas.ENTRADAS_CONFIGURAR_IA`). Mensajes y publicaciones lleva también Respuestas
automáticas (`/respuestas-automaticas/`). Las llaves por red (regla B1) y los contactos por red van en `FUERA_DEL_MENU`:
dan permiso, pero no salen en el menú.
Ver .ai/docs/perfiles.md.

ADVERTENCIA: los demas roles pierden sus URLs asignadas; hay que
re-asignarlas desde /seguridad/arbol-de-grupos-url/.

Flags:
  --dry-run   No escribe, solo reporta el plan.

Uso:
    python manage.py seed_modulos
    python manage.py seed_modulos --dry-run
"""
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction

from seguridad.etapas import (AJUSTES, ANALITICAS, ASISTENTE_IA, CAMPANAS, CONFIGURAR_IA, CONTACTOS_Y_VENTAS,
                              ENTRADA_EQUIPO_MARCA, ENTRADA_EQUIPOS_ADMIN, ENTRADA_PLANIFICADOR, ENTRADAS_CONFIGURAR_IA,
                              ENTRADAS_CONTENIDO, ENTRADAS_PAUTA_IA, ENTRADAS_RESULTADOS, ICONOS, MENSAJES_Y_PUBLICACIONES,
                              PLANIFICADOR, REPORTES_IA)
from seguridad.models import Modulo, ModuloGrupo, GroupModulo
from seguridad.perfiles import ADMINISTRATIVO, CLIENTE, GRUPO_ADMINISTRACION


ADMIN_GROUP_NAME = GRUPO_ADMINISTRACION


SECCIONES = [
    {
        'nombre':    MENSAJES_Y_PUBLICACIONES,
        'icono':     ICONOS[MENSAJES_Y_PUBLICACIONES],
        'prioridad': 10,
        'modulos': [
            ('/conversaciones/',              'Conversaciones',                   0),
            ('/respuestas-automaticas/',      'Respuestas automáticas',           2),
            ('/publicaciones/',               'Publicaciones',                    4),
            *ENTRADAS_CONTENIDO,
            ('/comentarios/',                 'Comentarios',                      8),
        ],
    },
    {
        'nombre':    ANALITICAS,
        'icono':     ICONOS[ANALITICAS],
        'prioridad': 20,
        'modulos': [
            ENTRADAS_RESULTADOS[0][:3],  # Resultados por red (/publicaciones/resultados/), orden 0
            ('/whatsapp/analytics/',          'Analítica de mensajes',            1),
            ('/whatsapp/supervision/',        'Supervisión',                      2),
        ],
    },
    {
        'nombre':    PLANIFICADOR,
        'icono':     ICONOS[PLANIFICADOR],
        'prioridad': 30,
        'modulos': [
            ENTRADA_PLANIFICADOR,
            ('/whatsapp/sesiones/',   'Cuentas · WhatsApp',     1),
            ('/instagram/sesiones/',  'Cuentas · Instagram',    2),
            ('/facebook/sesiones/',   'Cuentas · Facebook',     2),
            ('/tiktok/sesiones/',     'Cuentas · TikTok',       2),
            ('/youtube/sesiones/',    'Cuentas · YouTube',      2),
            ('/linkedin/sesiones/',   'Cuentas · LinkedIn',     2),
            ('/whatsapp/centro/',     'Guía de WhatsApp',       3),
            ('/instagram/centro/',    'Guía de Instagram',      4),
            ('/facebook/centro/',     'Guía de Facebook',       5),
            ('/tiktok/centro/',       'Guía de TikTok',         6),
            ('/crm/centro/',          'Guía del CRM e IA',      7),
            ('/whatsapp/horarios/',   'Horarios de atención',   7),
        ],
    },
    {
        'nombre':    CONTACTOS_Y_VENTAS,
        'icono':     ICONOS[CONTACTOS_Y_VENTAS],
        'prioridad': 40,
        'modulos': [
            ('/contactos/',           'Contactos',               0),
            ('/crm/cliente/',         'Clientes',                1),
            ('/crm/pipeline/',        'Pipeline de ventas',      2),
            ('/agenda/citas/',        'Citas',                   3),
            ('/whatsapp/segmentos/',  'Segmentos',               4),
            ('/whatsapp/etiquetas/',  'Etiquetas',               5),
        ],
    },
    {
        'nombre':    CAMPANAS,
        'icono':     ICONOS[CAMPANAS],
        'prioridad': 50,
        'modulos': [
            ('/whatsapp/campanas/',            'Campañas masivas',                 0),
            ('/whatsapp/secuencias/',          'Secuencias',                       1),
            ('/whatsapp/enlaces/',             'Enlaces a WhatsApp',               2),
            ('/whatsapp/plantillas/',          'Plantillas de WhatsApp',           3),
        ],
    },
    {
        'nombre':    ASISTENTE_IA,
        'icono':     ICONOS[ASISTENTE_IA],
        'prioridad': 60,
        'modulos': [
            ('/crm/entrenamiento/',           'Agentes de IA',          1),
            ('/crm/entrenamiento/wizard/',    'Crear agente (rápido)',  2),
            ('/crm/rag/',                     'Conocimiento',           3),
            ('/crm/departamentos_chatbots/',  'Flujos de chatbot',       4),
            ('/crm/endpoints_api/',           'Conexiones con otros sistemas (API)', 4),
            ('/automatizacion/',              'Automatizaciones',       5),
            ENTRADA_EQUIPO_MARCA,
        ],
    },
    {
        'nombre':    AJUSTES,
        'icono':     ICONOS[AJUSTES],
        'prioridad': 70,
        'modulos': [
            ('/crm/perfil_empresa/',    'Perfil de empresa',        0),
            ('/agenda/configuracion/',  'Configuración de agenda',  1),
            ('/objetos/',               'Objetos personalizados',   2),
        ],
    },
    # Secciones del perfil Administrador (lote secciones_admin_2, 2026-12-08: "secciones reales en la BD"). Son los
    # diez subtítulos que antes tenía Plataforma, con perfil Administrador, prioridad 81-90 y el orden de entradas del
    # menú aprobado (staging_diseno/propuestas/secciones_admin_bd.md §1.2). Toda URL de estas secciones tiene que estar
    # cubierta por el piso `perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS` (lo prueba seguridad/test_secciones_admin.py).
    *(
        {'nombre': nombre, 'icono': icono, 'prioridad': prioridad, 'perfil': ADMINISTRATIVO, 'modulos': list(modulos)}
        for nombre, icono, prioridad, modulos in (
            ('Resumen', 'fa fa-gauge-high', 81, (
                ('/seguridad/resumen-plataforma/',    'Resumen de la plataforma',    0),
            )),
            ('Clientes y usuarios', 'fa fa-users', 82, (
                ('/autenticacion/personas/',          'Clientes de la plataforma',   0),
                ('/autenticacion/usuario/',           'Administrativos',             1),
                ('/seguridad/empresas/',              'Empresas',                    2),
                ('/seguridad/grupo/',                 'Roles de usuario',            3),
            )),
            ('Conexiones de la plataforma', 'fa fa-plug', 83, (
                ('/seguridad/conexiones/',            'Conexiones de la plataforma', 0),
                ('/whatsapp/tarifas/',                'Tarifas Meta',                1),
                ('/seguridad/bodega-videos/',         'Bodega de videos',            2),
            )),
            (CONFIGURAR_IA, 'fa fa-microchip', 84, (
                ('/crm/centro-ia/',                   'Centro de IA',                1),
                *(e for e in ENTRADAS_CONFIGURAR_IA if not e[0].startswith('/crm/centro-ia/uso/')),
                ENTRADA_EQUIPOS_ADMIN,
            )),
            (REPORTES_IA, 'fa fa-chart-pie', 85, (
                *(e for e in ENTRADAS_CONFIGURAR_IA if e[0].startswith('/crm/centro-ia/uso/')),
                ('/whatsapp/trazas/',                 'Trazas IA',                   7),
            )),
            ('Monitoreo', 'fa fa-heart-pulse', 86, (
                ('/whatsapp/monitoreo/',              'Monitoreo WhatsApp',          1),
                ('/instagram/monitoreo/',             'Monitoreo Instagram',         2),
                ('/facebook/monitoreo/',              'Monitoreo Facebook',          3),
                ('/tiktok/monitoreo/',                'Monitoreo TikTok',            4),
            )),
            ('Sitio', 'fa fa-globe', 87, (
                ('/seguridad/configuracion/',         'Configuración del sitio',     0),
                ('/seguridad/terminosycondiciones/',  'Términos y condiciones',      1),
                ('/seguridad/administracion-mails/',  'Administración de correos',   2),
                ('/seguridad/webpush-broadcast/',     'Push broadcast',              3),
                ('/seguridad/documentacion/',         'Documentación',               4),
            )),
            ('Catálogos', 'fa fa-list', 88, (
                ('/area-geografica/pais/',            'País',                        0),
                ('/area-geografica/provincia/',       'Provincia',                   1),
                ('/area-geografica/ciudad/',          'Ciudad',                      2),
                ('/crm/industria/',                   'Industria',                   4),
                ('/crm/actividad_economica/',         'Actividad económica',         5),
            )),
            ('Técnico', 'fa fa-screwdriver-wrench', 89, (
                ('/seguridad/modulogrupo/',           'Secciones del sidebar',       0),
                ('/seguridad/modulo/urls/',           'Mantenimiento URLs',          1),
                ('/seguridad/arbol-de-url/',          'Árbol de URLs',               2),
                ('/seguridad/arbol-de-grupos-url/',   'Árbol de grupos',             4),
                ('/seguridad/databasebackup/',        'Backup BD',                   6),
                ('/seguridad/auditoria/',             'Auditoría',                   7),
            )),
            ('Resultados de clientes', 'fa fa-chart-line', 90, (
                *(entrada[:3] for entrada in (*ENTRADAS_RESULTADOS, *ENTRADAS_PAUTA_IA) if entrada[3] is None),
                ('/seguridad/costos-clientes/',       'Costos por cliente',          3),
            )),
        )
    ),
]


def seccion_de_semilla(url):
    """Sección de Administrador de la semilla donde va `url` (el prefijo más largo entre sus entradas), o None. Función
    pura: la usan los scripts que necesitan saber en qué sección de Administrador va una pantalla."""
    url = (url or '').strip().lower()
    largo, elegida = 0, None
    for seccion in SECCIONES:
        if seccion.get('perfil', CLIENTE) != ADMINISTRATIVO:
            continue
        for entrada, _nombre, _orden in seccion['modulos']:
            entrada = entrada.lower()
            if url.startswith(entrada) and len(entrada) > largo:
                largo, elegida = len(entrada), seccion
    return elegida


# Modulo con permiso que no va en ninguna sección del menú: las llaves por red de la regla B1 (lote
# integrar_permisos_red, 2026-12-08: `/conversaciones/<red>/<estado>/`, `/comentarios/<red>/`, `/publicaciones/<red>/`,
# `/respuestas-automaticas/<red>/`, catálogo `whatsapp.bandeja.llaves_de_red`, con el nombre de
# `bandeja.nombre_de_llave`) y los contactos por red, que siguen siendo su propia llave porque `/contactos/<red>/` es de
# solo lectura. Las URLs por red de antes ya no se siembran: solo redirigen. Mismas listas que
# `scripts/integrar_permisos_red.py` y `ANTERIORES` de `scripts/unificar_menu_contactos.py`.
def _llaves_de_red():
    from whatsapp.bandeja import llaves_de_red, nombre_de_llave
    return [(llave, nombre_de_llave(llave), 0) for llave in llaves_de_red()]


FUERA_DEL_MENU = [
            # Credenciales Meta App: una sola pantalla de credenciales en Conexiones de la plataforma; esta solo redirige.
            ('/seguridad/credencial-meta/',                     'Credenciales Meta App',                          0),
            *_llaves_de_red(),
            ('/whatsapp/contacto/',                             'Contactos',                                     14),
            ('/facebook/contactos/',                            'Contactos Facebook',                             6),
            ('/instagram/contactos/',                           'Contactos Instagram',                            8),
            ('/tiktok/contactos/',                              'Contactos TikTok',                               6),
]


class Command(BaseCommand):
    help = ('Borra (delete real) todos los Modulos, ModuloGrupos y GroupModulos, '
            'los recrea desde SECCIONES y asigna todo al grupo Administrador.')

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true',
                            help='No escribe cambios, solo reporta.')

    def handle(self, *args, **opts):
        dry = opts['dry_run']

        total_urls = sum(len(s['modulos']) for s in SECCIONES) + len(FUERA_DEL_MENU)
        self.stdout.write(self.style.MIGRATE_HEADING(
            f'Sembrando {len(SECCIONES)} secciones / {total_urls} URLs [DELETE total]...'
        ))
        if dry:
            self.stdout.write(self.style.WARNING('DRY RUN - no se escribe nada.'))
            self._plan()
            return

        with transaction.atomic():
            self._borrar_todo()
            modulos_por_url = self._crear_modulos()
            self._crear_secciones(modulos_por_url)
            self._asignar_administrador(modulos_por_url)

        self.stdout.write(self.style.SUCCESS('Listo.'))

    def _plan(self):
        for s in SECCIONES:
            self.stdout.write(f"  [{s['prioridad']:>3}] {s['nombre']} ({s['icono']})")
            for url, nombre, orden in s['modulos']:
                self.stdout.write(f"      {orden:>3}. {nombre:<28} {url}")
        self.stdout.write('  Fuera del menú (con permiso, sin sección):')
        for url, nombre, orden in FUERA_DEL_MENU:
            self.stdout.write(f"      {orden:>3}. {nombre:<28} {url}")

    def _borrar_todo(self):
        """Delete real de todo el catalogo del sidebar y sus asignaciones."""
        n_gm, _ = GroupModulo.objects.all().delete()
        n_sec, _ = ModuloGrupo.objects.all().delete()
        n_mod, _ = Modulo.objects.all().delete()
        self.stdout.write(
            f'  Eliminados: {n_gm} asignacion(es) de rol, {n_sec} seccion(es), '
            f'{n_mod} modulo(s).'
        )

    def _crear_modulos(self):
        """Crea cada Modulo del mapa desde cero. Devuelve {url: modulo}."""
        out = {}
        for sec in SECCIONES:
            for url, nombre, orden in sec['modulos']:
                out[url] = Modulo.objects.create(url=url, nombre=nombre, orden=orden)
        for url, nombre, orden in FUERA_DEL_MENU:
            out[url] = Modulo.objects.create(url=url, nombre=nombre, orden=orden)
        self.stdout.write(f'  Modulos creados: {len(out)}.')
        return out

    def _crear_secciones(self, modulos_por_url):
        """Crea cada ModuloGrupo del mapa con su M2M exacto."""
        for sec in SECCIONES:
            mg = ModuloGrupo.objects.create(
                nombre=sec['nombre'], icono=sec['icono'], prioridad=sec['prioridad'], perfil=sec.get('perfil', CLIENTE),
            )
            mg.modulos.set([modulos_por_url[url] for (url, _, _) in sec['modulos']])
        self.stdout.write(f'  Secciones creadas: {len(SECCIONES)}.')

    def _asignar_administrador(self, modulos_por_url):
        """Grupo Administrador recibe TODOS los modulos del mapa."""
        group, was_created = Group.objects.get_or_create(name=ADMIN_GROUP_NAME)
        if was_created:
            self.stdout.write(self.style.WARNING(
                f'  Grupo "{ADMIN_GROUP_NAME}" no existia, se creo.'
            ))
        gm, _ = GroupModulo.objects.get_or_create(group=group)
        if not gm.status:
            gm.status = True
            gm.save()
        modulos = list(modulos_por_url.values())
        gm.modulos.set(modulos)
        self.stdout.write(
            f'  Grupo "{ADMIN_GROUP_NAME}" asignado a {len(modulos)} modulo(s).'
        )
