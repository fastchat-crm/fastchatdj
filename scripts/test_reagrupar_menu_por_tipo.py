"""Pruebas de `scripts/reagrupar_menu_por_tipo.py` con la base en memoria (nunca toca datos reales):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_reagrupar_menu_por_tipo

Parten del menú por etapas de producción (Planificación, Publicación, Seguimiento, Ajustes y Plataforma, ya con
bandeja, publicaciones y contactos unificados y el Centro de IA todavía en Ajustes), armado con las entradas de
`seed_modulos`.
"""
import contextlib
import io
import json
import os
import tempfile
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase, TestCase, override_settings  # noqa: E402

from scripts import reagrupar_menu_por_tipo as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

PLATAFORMA = 'Plataforma'
MENU_POR_ETAPAS = (
    ('Planificación', 'fa fa-lightbulb', 10, (
        '/crm/perfil_empresa/', '/whatsapp/segmentos/', '/whatsapp/etiquetas/', '/whatsapp/plantillas/')),
    ('Publicación', 'fa fa-paper-plane', 20, (
        '/publicaciones/', '/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/', '/whatsapp/secuencias/',
        '/whatsapp/enlaces/', '/whatsapp/campanas/')),
    ('Seguimiento', 'fa fa-comments', 30, (
        '/conversaciones/', '/comentarios/', '/contactos/', '/whatsapp/analytics/', '/agenda/citas/', '/objetos/',
        '/crm/pipeline/', '/whatsapp/supervision/', '/crm/cliente/')),
    ('Ajustes', 'fa fa-sliders', 40, (
        '/automatizacion/', '/crm/centro/', '/crm/entrenamiento/', '/crm/departamentos_chatbots/', '/facebook/centro/',
        '/instagram/centro/', '/tiktok/centro/', '/whatsapp/centro/', '/agenda/configuracion/',
        '/crm/entrenamiento/wizard/', '/crm/rag/', '/facebook/sesiones/', '/instagram/sesiones/', '/tiktok/sesiones/',
        '/youtube/sesiones/', '/linkedin/sesiones/', '/whatsapp/sesiones/', '/whatsapp/horarios/', '/crm/centro-ia/')),
)
NUEVAS = ('/publicaciones/todas/reels/', '/publicaciones/todas/videos/', '/publicaciones/todas/historias/')


def _semilla():
    """La semilla como la ve este script, anterior a las secciones de Administrador (lote secciones_admin_2): lo
    administrativo en una sola sección Plataforma. Y anterior al lote integrar_permisos_red (2026-12-08): las reglas de
    comentarios por red en Mensajes y publicaciones, sin Respuestas automáticas, y las URLs por red de antes fuera del
    menú en vez de sus llaves integradas."""
    from seguridad.management.commands.seed_modulos import FUERA_DEL_MENU
    from seguridad.semilla_anterior import secciones_anteriores
    SECCIONES = secciones_anteriores()
    from seguridad.perfiles import ADMINISTRATIVO
    from whatsapp.bandeja import llaves_de_red
    llaves = llaves_de_red()
    plataforma = {'nombre': PLATAFORMA, 'icono': 'fa fa-server', 'prioridad': 80,
                  'modulos': [m for s in SECCIONES if s.get('perfil') == ADMINISTRATIVO for m in s['modulos']]}
    secciones = []
    for seccion in [s for s in SECCIONES if s.get('perfil') != ADMINISTRATIVO] + [plataforma]:
        modulos = []
        for url, nombre, orden in seccion['modulos']:
            if url == '/respuestas-automaticas/':
                modulos += [('/instagram/reglas-comentarios/', 'Reglas de comentarios Instagram', 2),
                            ('/facebook/reglas-comentarios/', 'Reglas de comentarios Facebook', 3)]
            else:
                modulos.append((url, nombre, orden))
        secciones.append({**seccion, 'modulos': modulos})
    fuera = [(llaves.get(url, url), nombre, orden) for url, nombre, orden in FUERA_DEL_MENU
             if not url.startswith('/respuestas-automaticas/')]
    return secciones, fuera


def _accede(rol, ruta):
    """La misma comparación por prefijo que hace `secure_module` con los Modulo activos del rol."""
    from django.db import models
    from django.db.models import F, Value
    from seguridad.models import Modulo
    return Modulo.objects.filter(status=True, id__in=rol.modulos.values('id')).annotate(
        url_2=Value(ruta, output_field=models.CharField())).filter(url_2__istartswith=F('url')).exists()


class ReagruparMenuPorTipoTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad import etapas
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        secciones, fuera = _semilla()
        self.modulos = {}
        for seccion in secciones:
            for url, nombre, _orden in seccion['modulos']:
                if url not in NUEVAS:
                    self.modulos[url] = Modulo.objects.create(url=url, nombre=nombre, orden=9)
        for url, nombre, orden in fuera:
            self.modulos[url] = Modulo.objects.create(url=url, nombre=nombre, orden=orden)
        en_etapas = {url for _n, _i, _p, urls in MENU_POR_ETAPAS for url in urls}
        plataforma = [url for s in secciones if s['nombre'] == PLATAFORMA for url, _n, _o in s['modulos']
                      if url not in en_etapas and url not in etapas.ENTRADAS_POR_SCRIPT]
        # Antes del 2026-12-06 los endpoints de API estaban en Plataforma; los saca scripts/mover_menu_endpoints_api.py.
        plataforma.append(etapas.URL_ENDPOINTS_API)
        self.secciones = {}
        for nombre, icono, prioridad, urls in (*MENU_POR_ETAPAS, (PLATAFORMA, 'fa fa-server', 50, plataforma)):
            grupo = ModuloGrupo.objects.create(nombre=nombre, icono=icono, prioridad=prioridad)
            grupo.modulos.add(*(self.modulos[url] for url in urls))
            self.secciones[nombre] = grupo
        self.vieja = ModuloGrupo.objects.create(nombre='Configuración', icono='fa fa-cog', prioridad=90, status=False)
        self.vieja.modulos.add(self.modulos['/whatsapp/sesiones/'])
        self.roles = {}
        for nombre, urls in (('Administrador', list(self.modulos)),
                             ('Marketing', ['/publicaciones/', '/instagram/publicaciones/', '/whatsapp/campanas/']),
                             ('Asesores', ['/conversaciones/', '/whatsapp/conversaciones/', '/contactos/'])):
            self.roles[nombre] = GroupModulo.objects.get_or_create(group=Group.objects.create(name=nombre))[0]
            self.roles[nombre].modulos.add(*(self.modulos[url] for url in urls))
        self.directorio = tempfile.mkdtemp()
        parches = [mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio),
                   mock.patch.object(script, 'rutas_desplegadas', return_value=True)]
        for parche in parches:
            parche.start()
            self.addCleanup(parche.stop)

    def correr(self, *argumentos):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(list(argumentos))
        return codigo, salida.getvalue()

    def estado(self):
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        return {
            'secciones': {(g.id, g.nombre): (g.icono, g.prioridad, g.status, sorted(g.modulos.values_list('url', flat=True)))
                          for g in ModuloGrupo.objects.all()},
            'modulos': sorted(Modulo.objects.values_list('url', 'nombre', 'status', 'orden')),
            'roles': {gm.group.name: sorted(gm.modulos.values_list('url', flat=True)) for gm in GroupModulo.objects.all()},
        }

    def menu(self):
        """{sección activa: [urls de sus entradas activas en el orden del menú]}."""
        from seguridad.models import ModuloGrupo
        return {g.nombre: [m.url for m in g.modulos_activos().order_by('orden', 'id')]
                for g in ModuloGrupo.objects.filter(status=True).order_by('prioridad')}

    def test_la_vista_previa_no_escribe_y_muestra_movimientos_y_entradas_nuevas(self):
        antes = self.estado()
        codigo, texto = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('Modo vista previa', texto)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(os.listdir(self.directorio), [])
        for linea in ('Conversaciones (/conversaciones/): Seguimiento -> Mensajes y publicaciones',
                      'Publicaciones (/publicaciones/): Publicación -> Mensajes y publicaciones',
                      'Perfil de empresa (/crm/perfil_empresa/): Planificación -> Ajustes',
                      'Plantillas de WhatsApp (/whatsapp/plantillas/): Planificación -> Campañas',
                      'Cuentas · WhatsApp (/whatsapp/sesiones/): Ajustes -> Planificador',
                      'Automatizaciones (/automatizacion/): Ajustes -> Asistente IA',
                      'Analítica de mensajes (/whatsapp/analytics/): Seguimiento -> Analíticas',
                      'Objetos personalizados (/objetos/): Seguimiento -> Ajustes',
                      'Reglas de comentarios Instagram (/instagram/reglas-comentarios/): Publicación -> Mensajes y publicaciones',
                      'Centro de IA (/crm/centro-ia/): Ajustes -> Plataforma',
                      'Reels (/publicaciones/todas/reels/) -> Mensajes y publicaciones; se crea; roles que la reciben: '
                      'Administrador, Marketing',
                      'SECCIONES QUE SE DESACTIVAN (no se borran): Planificación, Publicación, Seguimiento'):
            self.assertIn(linea, texto)
        self.assertNotIn('Asesores', texto)
        # Plataforma 38: las de IA · Configuración e IA · Reportes de seed_modulos (2026-12-05) suman 3.
        self.assertIn('Se quedan en su sección: Ajustes 1, Plataforma 38', texto)
        propuesto = texto[texto.index('MENÚ PROPUESTO'):]
        self.assertLess(propuesto.index('rótulo "Administración"'), propuesto.index('  Plataforma ('))
        self.assertLess(propuesto.index('  Ajustes ('), propuesto.index('rótulo "Administración"'))

    def test_aplicar_deja_la_estructura_de_seed_modulos(self):
        from seguridad import etapas
        from seguridad.models import ModuloGrupo
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0, texto)
        secciones, _fuera = _semilla()
        menu = self.menu()
        self.assertEqual(list(menu), list(etapas.ORDEN))
        for seccion in secciones:
            # El Planificador y los Equipos de marca no estaban en el menú por etapas: los agregan sus propios scripts
            # (agregar_menu_planificador.py y agregar_menu_equipos_marca.py).
            esperadas = [url for url, _nombre, _orden in sorted(seccion['modulos'], key=lambda m: m[2])
                         if url not in etapas.ENTRADAS_POR_SCRIPT and url != etapas.URL_ENDPOINTS_API]
            # El script ordena con la semilla de hoy, que desde el lote integrar_permisos_red (2026-12-08) ya no tiene
            # las reglas por red: quedan al final de su sección.
            reglas = [url for url in esperadas if url.endswith('/reglas-comentarios/')]
            esperadas = [url for url in esperadas if url not in reglas] + reglas
            if seccion['nombre'] == PLATAFORMA:
                self.assertEqual(sorted(menu[PLATAFORMA]), sorted(esperadas + [etapas.URL_ENDPOINTS_API]))
            else:
                self.assertEqual(menu[seccion['nombre']], esperadas, seccion['nombre'])
            grupo = ModuloGrupo.objects.get(nombre=seccion['nombre'], status=True)
            self.assertEqual((grupo.icono, grupo.prioridad), (seccion['icono'], seccion['prioridad']))
        for nombre in ('Planificación', 'Publicación', 'Seguimiento'):
            self.assertFalse(ModuloGrupo.objects.get(pk=self.secciones[nombre].pk).status, nombre)
        self.assertEqual(ModuloGrupo.objects.get(pk=self.secciones['Ajustes'].pk).nombre, 'Ajustes')
        self.assertTrue(ModuloGrupo.objects.get(pk=self.secciones[PLATAFORMA].pk).status)
        self.assertEqual(list(self.vieja.modulos.values_list('url', flat=True)), ['/whatsapp/sesiones/'])
        archivos = os.listdir(self.directorio)
        self.assertEqual(len(archivos), 1)
        with open(os.path.join(self.directorio, archivos[0]), encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertTrue(respaldo['aplicado'])
        self.assertEqual(sorted(respaldo['creados']), sorted(NUEVAS))

    def test_las_entradas_nuevas_copian_el_permiso_de_publicaciones_sin_dar_acceso_nuevo(self):
        rutas = [*NUEVAS, '/publicaciones/instagram/reels/']
        antes = {nombre: [_accede(rol, ruta) for ruta in rutas] for nombre, rol in self.roles.items()}
        self.assertEqual(self.correr('--aplicar')[0], 0)
        for nombre, rol in self.roles.items():
            urls = set(rol.modulos.values_list('url', flat=True))
            self.assertEqual(set(NUEVAS) <= urls, nombre in ('Administrador', 'Marketing'), nombre)
            self.assertEqual([_accede(rol, ruta) for ruta in rutas], antes[nombre], nombre)

    def test_sin_publicaciones_activo_no_crea_entradas(self):
        from seguridad.models import Modulo
        Modulo.objects.filter(url='/publicaciones/').update(status=False)
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0, texto)
        self.assertIn('ninguna: /publicaciones/ no está activo en el menú', texto)
        self.assertFalse(Modulo.objects.filter(url__in=NUEVAS).exists())
        self.assertIn('/comentarios/', self.menu()['Mensajes y publicaciones'])
        self.assertNotIn('/publicaciones/', self.menu()['Mensajes y publicaciones'])

    def test_reactiva_la_entrada_que_ya_existia_y_al_revertir_la_deja_inactiva(self):
        from seguridad.models import Modulo
        reels = Modulo.objects.create(url='/publicaciones/todas/reels/', nombre='Reels', orden=7, status=False)
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0, texto)
        self.assertIn(f'se reactiva el módulo {reels.pk}', texto)
        self.assertEqual(Modulo.objects.filter(url='/publicaciones/todas/reels/').count(), 1)
        reels.refresh_from_db()
        self.assertEqual((reels.status, reels.orden), (True, 5))
        self.assertIn('/publicaciones/todas/reels/', self.menu()['Mensajes y publicaciones'])
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0, texto)
        self.assertNotIn('AVISO', texto)
        reels.refresh_from_db()
        self.assertEqual((reels.status, reels.orden), (False, 7))

    def test_correrlo_dos_veces_no_cambia_nada_la_segunda(self):
        self.assertEqual(self.correr('--aplicar')[0], 0)
        despues = self.estado()
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('Nada que aplicar', texto)
        self.assertIn('MOVIMIENTOS (entrada: sección actual -> sección nueva)\n  ninguno', texto)
        self.assertEqual(self.estado(), despues)
        self.assertEqual(len(os.listdir(self.directorio)), 1)

    def test_revertir_deja_el_menu_como_estaba(self):
        from seguridad.models import Modulo
        antes = self.estado()
        self.assertEqual(self.correr('--aplicar')[0], 0)
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0, texto)
        self.assertNotIn('AVISO', texto)
        despues = self.estado()
        nuevas = [fila for fila in despues['modulos'] if fila[0] in NUEVAS]
        self.assertEqual([fila[2] for fila in nuevas], [False, False, False])
        despues['modulos'] = [fila for fila in despues['modulos'] if fila[0] not in NUEVAS]
        creadas = {clave: valor for clave, valor in despues['secciones'].items() if clave not in antes['secciones']}
        self.assertEqual(sorted(nombre for _pk, nombre in creadas),
                         sorted(['Mensajes y publicaciones', 'Analíticas', 'Planificador', 'Contactos y ventas', 'Campañas',
                                 'Asistente IA']))
        self.assertFalse(any(status for _icono, _prioridad, status, _urls in creadas.values()))
        despues['secciones'] = {clave: valor for clave, valor in despues['secciones'].items() if clave not in creadas}
        self.assertEqual(despues, antes)
        self.assertFalse(Modulo.objects.filter(url__in=NUEVAS, status=True).exists())

    def menu_por_tipo_anterior(self):
        """El menú por tipo de antes del 2026-12-05 (el de producción): Mensajes (con Analytics y Supervisión), Contenido
        (Publicaciones 0, Comentarios 1, Reels a Historias 1 a 3, Planificador 4 y Resultados por red 5) y Conexiones."""
        from seguridad.models import Modulo, ModuloGrupo
        self.assertEqual(self.correr('--aplicar')[0], 0)
        os.remove(os.path.join(self.directorio, os.listdir(self.directorio)[0]))
        nuevas = {nombre: ModuloGrupo.objects.get(nombre=nombre, status=True)
                  for nombre in ('Mensajes y publicaciones', 'Analíticas', 'Planificador')}
        planificador = '/publicaciones/planificador/'
        a_mensajes = ['/conversaciones/', '/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/',
                      '/whatsapp/analytics/', '/whatsapp/supervision/']
        a_contenido = ['/publicaciones/', '/comentarios/', *NUEVAS, planificador, '/publicaciones/resultados/']
        a_conexiones = [m.url for m in nuevas['Planificador'].modulos.all() if m.url != planificador]
        for nombre, icono, prioridad, urls in (('Mensajes', 'fa fa-comments', 10, a_mensajes),
                                               ('Contenido', 'fa fa-photo-film', 20, a_contenido),
                                               ('Conexiones', 'fa fa-share-nodes', 50, a_conexiones)):
            grupo = ModuloGrupo.objects.create(nombre=nombre, icono=icono, prioridad=prioridad)
            grupo.modulos.add(*Modulo.objects.filter(url__in=urls))
        for grupo in nuevas.values():
            grupo.delete()
        anteriores = {'/conversaciones/': 0, '/instagram/reglas-comentarios/': 2, '/facebook/reglas-comentarios/': 3,
                      '/whatsapp/analytics/': 4, '/whatsapp/supervision/': 5, '/publicaciones/': 0, '/comentarios/': 1,
                      '/publicaciones/todas/reels/': 1, '/publicaciones/todas/videos/': 2,
                      '/publicaciones/todas/historias/': 3, planificador: 4, '/publicaciones/resultados/': 5,
                      '/whatsapp/sesiones/': 0, '/whatsapp/centro/': 2, '/instagram/centro/': 3, '/facebook/centro/': 4,
                      '/tiktok/centro/': 5, '/crm/centro/': 6, '/whatsapp/horarios/': 6}
        for url, orden in anteriores.items():
            Modulo.objects.filter(url=url).update(orden=orden)
        Modulo.objects.filter(url__in=[u for u in a_conexiones if u.endswith('/sesiones/') and u not in anteriores]).update(orden=1)
        Modulo.objects.filter(url=planificador).update(nombre='Planificador')
        for posicion, nombre in enumerate(('Mensajes', 'Contenido', 'Contactos y ventas', 'Campañas', 'Conexiones',
                                           'Asistente IA', 'Ajustes', PLATAFORMA), start=1):
            ModuloGrupo.objects.filter(nombre=nombre, status=True).update(prioridad=posicion * 10)

    def test_desde_el_menu_por_tipo_anterior_junta_mensajes_y_publicaciones_analiticas_y_planificador(self):
        from seguridad.models import ModuloGrupo
        self.menu_por_tipo_anterior()
        plataforma_antes = self.menu()[PLATAFORMA]
        roles_antes = self.estado()['roles']
        codigo, texto = self.correr()
        self.assertEqual(codigo, 0)
        for linea in ('Conversaciones (/conversaciones/): Mensajes -> Mensajes y publicaciones',
                      'Publicaciones (/publicaciones/): Contenido -> Mensajes y publicaciones',
                      'Analítica de mensajes (/whatsapp/analytics/): Mensajes -> Analíticas',
                      'Supervisión (/whatsapp/supervision/): Mensajes -> Analíticas',
                      'Resultados por red (/publicaciones/resultados/): Contenido -> Analíticas',
                      'Planificador (/publicaciones/planificador/): Contenido -> Planificador',
                      'Cuentas · WhatsApp (/whatsapp/sesiones/): Conexiones -> Planificador',
                      'Planificador (/publicaciones/planificador/): 4 -> 0',
                      'Publicaciones (/publicaciones/): 0 -> 4',
                      'Comentarios (/comentarios/): 1 -> 8',
                      'Resultados por red (/publicaciones/resultados/): 5 -> 0',
                      'Cuentas · WhatsApp (/whatsapp/sesiones/): 0 -> 1',
                      'SECCIONES QUE SE DESACTIVAN (no se borran): Mensajes, Contenido, Conexiones',
                      'Secciones que se crean: Mensajes y publicaciones, Analíticas, Planificador'):
            self.assertIn(linea, texto)
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0, texto)
        menu = self.menu()
        self.assertEqual(list(menu), ['Mensajes y publicaciones', 'Analíticas', 'Planificador', 'Contactos y ventas',
                                      'Campañas', 'Asistente IA', 'Ajustes', PLATAFORMA])
        self.assertEqual(menu['Mensajes y publicaciones'], [
            '/conversaciones/', '/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/', '/publicaciones/',
            '/publicaciones/todas/reels/', '/publicaciones/todas/videos/', '/publicaciones/todas/historias/',
            '/comentarios/'])
        self.assertEqual(menu['Analíticas'], ['/publicaciones/resultados/', '/whatsapp/analytics/',
                                              '/whatsapp/supervision/'])
        self.assertEqual(menu['Planificador'][:2], ['/publicaciones/planificador/', '/whatsapp/sesiones/'])
        self.assertEqual(menu['Planificador'][-2:], ['/crm/centro/', '/whatsapp/horarios/'])
        self.assertEqual(menu[PLATAFORMA], plataforma_antes)
        self.assertEqual(self.estado()['roles'], roles_antes)
        for nombre, icono, prioridad in (('Mensajes y publicaciones', 'fa fa-comments', 10),
                                         ('Analíticas', 'fa fa-chart-line', 20),
                                         ('Planificador', 'fa fa-calendar-days', 30)):
            grupo = ModuloGrupo.objects.get(nombre=nombre, status=True)
            self.assertEqual((grupo.icono, grupo.prioridad), (icono, prioridad))
        self.assertFalse(ModuloGrupo.objects.filter(nombre__in=['Mensajes', 'Contenido', 'Conexiones'], status=True).exists())
        self.assertEqual(ModuloGrupo.objects.get(nombre=PLATAFORMA, status=True).prioridad, 80)
        despues = self.estado()
        codigo, texto = self.correr('--aplicar')
        self.assertIn('Nada que aplicar', texto)
        self.assertEqual(self.estado(), despues)
        self.assertEqual(len(os.listdir(self.directorio)), 1)

    def test_revertir_vuelve_al_menu_por_tipo_anterior(self):
        self.menu_por_tipo_anterior()
        antes = self.estado()
        self.assertEqual(self.correr('--aplicar')[0], 0)
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0, texto)
        self.assertNotIn('AVISO', texto)
        despues = self.estado()
        creadas = {clave: valor for clave, valor in despues['secciones'].items() if clave not in antes['secciones']}
        self.assertEqual(sorted(nombre for _pk, nombre in creadas), ['Analíticas', 'Mensajes y publicaciones', 'Planificador'])
        self.assertFalse(any(status for _icono, _prioridad, status, _urls in creadas.values()))
        despues['secciones'] = {clave: valor for clave, valor in despues['secciones'].items() if clave not in creadas}
        self.assertEqual(despues, antes)

    def test_revertir_avisa_de_lo_que_otro_puso_en_el_menu_despues(self):
        from seguridad.models import Modulo, ModuloGrupo
        self.assertEqual(self.correr('--aplicar')[0], 0)
        ruta = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        extra = Modulo.objects.create(url='/whatsapp/nuevo/', nombre='Nueva pantalla')
        ModuloGrupo.objects.get(nombre='Ajustes', status=True).modulos.add(extra)
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0)
        self.assertIn('AVISO: Nueva pantalla (/whatsapp/nuevo/) entró al menú después del respaldo', texto)

    def test_lo_de_plataforma_sigue_en_plataforma(self):
        self.assertEqual(self.correr('--aplicar')[0], 0)
        plataforma = self.menu()[PLATAFORMA]
        for url in ('/seguridad/documentacion/', '/crm/centro-ia/', '/seguridad/resumen-plataforma/', '/crm/endpoints_api/'):
            self.assertIn(url, plataforma)

    def test_con_una_entrada_sin_regla_no_aplica(self):
        from seguridad.models import Modulo
        self.secciones['Ajustes'].modulos.add(Modulo.objects.create(url='/algo/nuevo/', nombre='Algo nuevo'))
        antes = self.estado()
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 2)
        self.assertIn('SIN REGLA', texto)
        self.assertIn('Algo nuevo (/algo/nuevo/)', texto)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(os.listdir(self.directorio), [])

    def test_revertir_sin_ruta_o_con_un_respaldo_sin_terminar(self):
        self.assertEqual(self.correr('--revertir')[0], 2)
        ruta = os.path.join(self.directorio, 'a_medias.json')
        with open(ruta, 'w', encoding='utf-8') as archivo:
            json.dump({'aplicado': False, 'secciones': []}, archivo)
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 2)
        self.assertIn('no corresponde a una aplicación terminada', texto)

    def test_no_aplica_si_las_rutas_no_estan_desplegadas(self):
        antes = self.estado()
        with mock.patch.object(script, 'rutas_desplegadas', return_value=False):
            codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 2)
        self.assertIn('Despliega primero el código', texto)
        self.assertEqual(self.estado(), antes)


@override_settings(ROOT_URLCONF='fastchatdj.urls')
class RutasTest(SimpleTestCase):
    def test_reels_videos_e_historias_resuelven_a_la_vista_unificada(self):
        self.assertTrue(script.rutas_desplegadas())
