"""Seed del sidebar: BORRA (delete real) todo el catalogo y lo recrea.

Comportamiento (RESET destructivo):
  1. Elimina con `.delete()` TODOS los `GroupModulo`, `ModuloGrupo` y `Modulo`.
  2. Crea desde cero los `Modulo` y `ModuloGrupo` definidos en `SECCIONES`, mas
     los `Modulo` de `FUERA_DEL_MENU` (con permiso, sin seccion).
  3. Crea (o reutiliza) el grupo `Administrador` y le asigna TODOS los modulos
     via `GroupModulo`.

Las secciones son las del menú por tipo (Mensajes, Contenido, Contactos y ventas,
Campañas, Conexiones, Asistente IA, Ajustes) y Plataforma, con las mismas reglas
de `seguridad/etapas.py` y el orden de entradas de la estructura aprobada (lo
verifican `seguridad/tests.py` y `seguridad/test_menu_por_tipo.py`). Mensajes
lleva las conversaciones de la bandeja única (`/conversaciones/`), Contenido la vista
unificada `/publicaciones/` con sus comentarios (`/comentarios/`), Reels, Videos,
Historias y el Planificador (`/publicaciones/planificador/`), Contactos y ventas
`/contactos/` y Plataforma las cuatro entradas de Configurar IA
(`etapas.ENTRADAS_CONFIGURAR_IA`); las bandejas, las publicaciones y los contactos por red de antes
van en `FUERA_DEL_MENU`: conservan permiso y URL, pero no salen en el menú.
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

from seguridad.etapas import (AJUSTES, ASISTENTE_IA, CAMPANAS, CONEXIONES, CONTACTOS_Y_VENTAS, CONTENIDO,
                              ENTRADA_EQUIPO_MARCA, ENTRADA_EQUIPOS_ADMIN, ENTRADA_PLANIFICADOR, ENTRADAS_CONFIGURAR_IA, ENTRADAS_CONTENIDO, ICONOS,
                              MENSAJES)
from seguridad.models import Modulo, ModuloGrupo, GroupModulo
from seguridad.perfiles import GRUPO_ADMINISTRACION, SECCION_ADMINISTRATIVA


ADMIN_GROUP_NAME = GRUPO_ADMINISTRACION


SECCIONES = [
    {
        'nombre':    MENSAJES,
        'icono':     ICONOS[MENSAJES],
        'prioridad': 10,
        'modulos': [
            ('/conversaciones/',              'Conversaciones',                   0),
            ('/instagram/reglas-comentarios/', 'Reglas de comentarios Instagram', 2),
            ('/facebook/reglas-comentarios/',  'Reglas de comentarios Facebook',  3),
            ('/whatsapp/analytics/',          'Analytics',                        4),
            ('/whatsapp/supervision/',        'Supervisión',                      5),
        ],
    },
    {
        'nombre':    CONTENIDO,
        'icono':     ICONOS[CONTENIDO],
        'prioridad': 20,
        'modulos': [
            ('/publicaciones/',   'Publicaciones',   0),
            ('/comentarios/',     'Comentarios',     1),
            *ENTRADAS_CONTENIDO,
            ENTRADA_PLANIFICADOR,
        ],
    },
    {
        'nombre':    CONTACTOS_Y_VENTAS,
        'icono':     ICONOS[CONTACTOS_Y_VENTAS],
        'prioridad': 30,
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
        'prioridad': 40,
        'modulos': [
            ('/whatsapp/campanas/',            'Campañas masivas',                 0),
            ('/whatsapp/secuencias/',          'Secuencias',                       1),
            ('/whatsapp/enlaces/',             'Enlaces de captación',             2),
            ('/whatsapp/plantillas/',          'Plantillas Meta',                  3),
        ],
    },
    {
        'nombre':    CONEXIONES,
        'icono':     ICONOS[CONEXIONES],
        'prioridad': 50,
        'modulos': [
            ('/whatsapp/sesiones/',   'Cuentas · WhatsApp',     0),
            ('/instagram/sesiones/',  'Cuentas · Instagram',    1),
            ('/facebook/sesiones/',   'Cuentas · Facebook',     1),
            ('/tiktok/sesiones/',     'Cuentas · TikTok',       1),
            ('/youtube/sesiones/',    'Cuentas · YouTube',      1),
            ('/linkedin/sesiones/',   'Cuentas · LinkedIn',     1),
            ('/whatsapp/centro/',     'Guía de WhatsApp',       2),
            ('/instagram/centro/',    'Guía de Instagram',      3),
            ('/facebook/centro/',     'Guía de Facebook',       4),
            ('/tiktok/centro/',       'Guía de TikTok',         5),
            ('/crm/centro/',          'Guía del CRM e IA',      6),
            ('/whatsapp/horarios/',   'Horarios de atención',   6),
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
    {
        'nombre':    SECCION_ADMINISTRATIVA,
        'icono':     ICONOS[SECCION_ADMINISTRATIVA],
        'prioridad': 80,
        'modulos': [
            ('/autenticacion/usuario/',           'Administrativos',             0),
            ('/seguridad/configuracion/',         'Configuración del sitio',     0),
            ('/seguridad/credencial-meta/',       'Credenciales Meta App',       0),
            ('/seguridad/resumen-plataforma/',    'Resumen de la plataforma',    0),
            ('/seguridad/conexiones/',            'Conexiones de la plataforma', 0),
            ('/crm/centro-ia/',                   'Centro de IA',                1),
            *ENTRADAS_CONFIGURAR_IA,
            ENTRADA_EQUIPOS_ADMIN,
            ('/area-geografica/pais/',            'País',                        0),
            ('/seguridad/modulogrupo/',           'Secciones del sidebar',       0),
            ('/autenticacion/personas/',          'Clientes de la plataforma',   1),
            ('/seguridad/modulo/urls/',           'Mantenimiento URLs',          1),
            ('/area-geografica/provincia/',       'Provincia',                   1),
            ('/whatsapp/tarifas/',                'Tarifas Meta',                1),
            ('/seguridad/terminosycondiciones/',  'Términos y condiciones',      1),
            ('/seguridad/administracion-mails/',  'Administración de correos',   2),
            ('/area-geografica/ciudad/',          'Ciudad',                      2),
            ('/seguridad/empresas/',              'Empresas',                    2),
            ('/seguridad/arbol-de-url/',          'Árbol de URLs',               2),
            ('/crm/endpoints_api/',               'Endpoints API',               3),
            ('/seguridad/webpush-broadcast/',     'Push broadcast',              3),
            ('/seguridad/grupo/',                 'Roles de usuario',            3),
            ('/seguridad/documentacion/',         'Documentación',               4),
            ('/crm/industria/',                   'Industria',                   4),
            ('/whatsapp/trazas/',                 'Trazas IA',                   4),
            ('/seguridad/arbol-de-grupos-url/',   'Árbol de grupos',             4),
            ('/crm/actividad_economica/',         'Actividad económica',         5),
            ('/seguridad/auditoria/',             'Auditoría',                   5),
            ('/tiktok/monitoreo/',                'Monitoreo TikTok',            5),
            ('/seguridad/databasebackup/',        'Backup BD',                   6),
            ('/facebook/monitoreo/',              'Monitoreo Facebook',          8),
            ('/instagram/monitoreo/',             'Monitoreo Instagram',        10),
            ('/whatsapp/monitoreo/',              'Monitoreo WhatsApp',         13),
        ],
    },
]

# Modulo con permiso que no va en ninguna sección del menú: las bandejas, las publicaciones y los contactos por
# red de antes. Las reemplazan /conversaciones/ y /comentarios/ (bandeja única, Mensajes), /publicaciones/
# (Contenido) y /contactos/ (Contactos y ventas), pero sus URL siguen vivas (marcadores, notificaciones, enlaces de
# cada tarjeta) y `secure_module` las protege por prefijo, así que conservan su Modulo y su permiso. Mismas listas
# que `ANTERIORES` de `scripts/unificar_menu_bandeja.py`, `scripts/unificar_menu_publicaciones.py` y
# `scripts/unificar_menu_contactos.py`.
FUERA_DEL_MENU = [
            ('/whatsapp/conversaciones/',                       'Conversaciones · WhatsApp',                      6),
            ('/instagram/conversaciones/',                      'Conversaciones · Instagram',                     3),
            ('/facebook/conversaciones/',                       'Conversaciones Facebook',                        3),
            ('/tiktok/conversaciones/',                         'Conversaciones · TikTok',                        3),
            ('/whatsapp/conversaciones-finalizadas/',           'Conversaciones cerradas',                       11),
            ('/instagram/conversaciones-finalizadas/',          'Conversaciones finalizadas Instagram',           4),
            ('/facebook/conversaciones-finalizadas/',           'Conversaciones finalizadas Facebook',            4),
            ('/tiktok/conversaciones-finalizadas/',             'Conversaciones finalizadas TikTok',              4),
            ('/whatsapp/conversaciones-pendiente-reconexion/',  'Pendientes de reconexión',                      12),
            ('/instagram/conversaciones-pendiente-reconexion/', 'Conversaciones pendiente reconexión Instagram',  6),
            ('/whatsapp/conversaciones-caducadas/',             'Conversaciones caducadas',                       5),
            ('/instagram/comentarios/',                         'Comentarios · Instagram',                        7),
            ('/facebook/comentarios/',                          'Comentarios Facebook',                           5),
            ('/tiktok/comentarios/',                            'Comentarios · TikTok',                           7),
            ('/instagram/publicaciones/',                       'Publicaciones Instagram',                        9),
            ('/facebook/publicaciones/',                        'Publicaciones Facebook',                         9),
            ('/youtube/comentarios/',                           'Comentarios · YouTube',                          7),
            ('/linkedin/comentarios/',                          'Comentarios · LinkedIn',                         7),
            ('/youtube/publicaciones/',                         'Publicaciones · YouTube',                        9),
            ('/linkedin/publicaciones/',                        'Publicaciones · LinkedIn',                       9),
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
                nombre=sec['nombre'], icono=sec['icono'], prioridad=sec['prioridad'],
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
