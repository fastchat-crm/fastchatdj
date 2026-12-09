"""Pruebas de `scripts/menu_corto.py` (menú corto, Fase A) sobre una SQLite en memoria.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_menu_corto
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

from django.test import TestCase  # noqa: E402

from scripts import menu_corto as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

PLATAFORMA = 'Plataforma'
MOVIDAS = {
    '/instagram/reglas-comentarios/': ('Campañas', 'Mensajes y publicaciones'),
    '/facebook/reglas-comentarios/': ('Campañas', 'Mensajes y publicaciones'),
    '/whatsapp/analytics/': ('Ajustes', 'Analíticas'), '/whatsapp/supervision/': ('Ajustes', 'Analíticas'),
    '/objetos/': ('Contactos y ventas', 'Ajustes'),
}
NOMBRES_ANTES = {
    '/crm/entrenamiento/': 'Entrenamiento IA', '/crm/rag/': 'Conocimiento RAG', '/crm/departamentos_chatbots/': 'Flujos chatbot',
    '/whatsapp/centro/': 'Centro WhatsApp', '/autenticacion/personas/': 'Clientes',
    '/whatsapp/monitoreo/': 'Monitoreo webhook WhatsApp', '/whatsapp/sesiones/': 'Sesiones · WhatsApp',
    '/instagram/sesiones/': 'Sesiones · Instagram', '/facebook/sesiones/': 'Sesiones Facebook',
    '/tiktok/sesiones/': 'Sesiones · TikTok', '/youtube/sesiones/': 'Sesiones · YouTube', '/linkedin/sesiones/': 'Sesiones · LinkedIn',
    '/instagram/centro/': 'Centro Instagram', '/facebook/centro/': 'Centro Facebook', '/tiktok/centro/': 'Centro TikTok',
    '/crm/centro/': 'Centro CRM e IA', '/whatsapp/analytics/': 'Analytics',
}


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


class MenuCortoTest(TestCase):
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
                self.modulos[url] = Modulo.objects.create(url=url, nombre=NOMBRES_ANTES.get(url, nombre), orden=9)
        for url, nombre, orden in fuera:
            self.modulos[url] = Modulo.objects.create(url=url, nombre=nombre, orden=orden)
        self.secciones = {}
        for posicion, seccion in enumerate(secciones, start=1):
            grupo = ModuloGrupo.objects.create(nombre=seccion['nombre'], icono=etapas.ICONOS[seccion['nombre']], prioridad=posicion * 10)
            urls = []
            for url, _nombre, _orden in seccion['modulos']:
                origen = MOVIDAS.get(url, (None, None))[0]
                urls.append((url, origen or seccion['nombre']))
            self.secciones[seccion['nombre']] = grupo
        for url, destino in ((u, MOVIDAS[u][0]) for u in MOVIDAS):
            self.secciones[destino].modulos.add(self.modulos[url])
        for seccion in secciones:
            self.secciones[seccion['nombre']].modulos.add(*(
                self.modulos[url] for url, _n, _o in seccion['modulos'] if url not in MOVIDAS))
        self.roles = {}
        for nombre, urls in (('Administrador', list(self.modulos)), ('Asesores', ['/conversaciones/', '/whatsapp/analytics/', '/objetos/'])):
            self.roles[nombre] = GroupModulo.objects.get_or_create(group=Group.objects.create(name=nombre))[0]
            self.roles[nombre].modulos.add(*(self.modulos[url] for url in urls))
        self.directorio = tempfile.mkdtemp()
        parche = mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio)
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
            'modulos': sorted(Modulo.objects.values_list('id', 'url', 'nombre', 'status', 'orden')),
            'roles': {gm.group.name: sorted(gm.modulos.values_list('url', flat=True)) for gm in GroupModulo.objects.all()},
        }

    def menu(self):
        from seguridad.models import ModuloGrupo
        return {g.nombre: [m.url for m in g.modulos_activos().order_by('orden', 'id')]
                for g in ModuloGrupo.objects.filter(status=True).order_by('prioridad')}

    def respaldos(self):
        return sorted(os.listdir(self.directorio))

    def test_la_vista_previa_no_escribe_y_muestra_movimientos_nombres_y_ocultas(self):
        antes = self.estado()
        codigo, texto = self.correr()
        self.assertEqual(codigo, 0)
        self.assertIn('Modo vista previa', texto)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.respaldos(), [])
        for linea in ('Analytics (/whatsapp/analytics/): Ajustes -> Analíticas',
                      'Analytics -> Analítica de mensajes (/whatsapp/analytics/)',
                      'Objetos personalizados (/objetos/): Contactos y ventas -> Ajustes',
                      'Reglas de comentarios Instagram (/instagram/reglas-comentarios/): Campañas -> Mensajes y publicaciones',
                      'Entrenamiento IA -> Agentes de IA (/crm/entrenamiento/)',
                      'Clientes -> Clientes de la plataforma (/autenticacion/personas/)',
                      'SE OCULTAN DEL MENÚ POR CÓDIGO',
                      '/crm/entrenamiento/wizard/'):
            self.assertIn(linea, texto)

    def test_aplicar_mueve_ordena_y_renombra_sin_tocar_permisos_ni_urls(self):
        from seguridad import etapas
        antes = self.estado()
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0, texto)
        despues = self.estado()
        self.assertEqual(despues['roles'], antes['roles'])
        self.assertEqual([m[:2] for m in despues['modulos']], [m[:2] for m in antes['modulos']])
        self.assertEqual({m[3] for m in despues['modulos']}, {m[3] for m in antes['modulos']})
        menu = self.menu()
        for url, (_origen, destino) in MOVIDAS.items():
            self.assertIn(url, menu[destino])
        # El script ordena con la semilla de hoy, que desde el lote integrar_permisos_red (2026-12-08) ya no tiene las
        # reglas por red (son Respuestas automáticas): quedan al final de la sección, después de Comentarios.
        mensajes = menu['Mensajes y publicaciones']
        self.assertEqual(mensajes[:2], ['/conversaciones/', '/publicaciones/'])
        self.assertEqual(mensajes[-3:], ['/comentarios/', '/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/'])
        self.assertEqual(menu['Analíticas'], ['/publicaciones/resultados/', '/whatsapp/analytics/', '/whatsapp/supervision/'])
        self.assertEqual(menu['Planificador'][:2], ['/publicaciones/planificador/', '/whatsapp/sesiones/'])
        self.assertEqual(menu['Ajustes'], ['/crm/perfil_empresa/', '/agenda/configuracion/', '/objetos/'])
        nombres = {url: nombre for _pk, url, nombre, _s, _o in despues['modulos']}
        for url, nombre in etapas.RENOMBRES_BASE.items():
            self.assertEqual(nombres[url], nombre, url)
        self.assertEqual(len(self.respaldos()), 1)
        with open(os.path.join(self.directorio, self.respaldos()[0]), encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertTrue(respaldo['aplicado'])
        # Solo las entradas cuyo nombre de antes no es ya el nuevo (Enlaces y Plantillas de WhatsApp ya lo traen).
        nombres_antes = {url: nombre for _pk, url, nombre, _s, _o in antes['modulos']}
        self.assertEqual(len(respaldo['renombres']),
                         sum(nombres_antes[url] != nombre for url, nombre in etapas.RENOMBRES_BASE.items()))

    def test_si_ya_esta_aplicado_avisa_y_no_escribe(self):
        self.correr('--aplicar')
        aplicado = self.estado()
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('ya está aplicado', texto)
        self.assertEqual(self.estado(), aplicado)
        self.assertEqual(len(self.respaldos()), 1)

    def test_revertir_deja_el_menu_y_los_nombres_como_estaban(self):
        antes = self.estado()
        self.correr('--aplicar')
        ruta = os.path.join(self.directorio, self.respaldos()[0])
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0, texto)
        self.assertIn('REVERTIDO', texto)
        self.assertEqual(self.estado(), antes)

    def test_revertir_pide_un_respaldo_terminado_de_este_script(self):
        codigo, texto = self.correr('--revertir')
        self.assertEqual(codigo, 2)
        ruta = os.path.join(self.directorio, 'otro.json')
        with open(ruta, 'w', encoding='utf-8') as archivo:
            json.dump({'secciones': [], 'aplicado': True}, archivo)
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 2)
        self.assertIn('no corresponde', texto)

    def test_con_una_entrada_sin_regla_no_aplica(self):
        from seguridad.models import Modulo
        extra = Modulo.objects.create(url='/algo/nuevo/', nombre='Algo nuevo', orden=1)
        self.secciones['Ajustes'].modulos.add(extra)
        antes = self.estado()
        codigo, texto = self.correr('--aplicar')
        self.assertEqual(codigo, 2)
        self.assertIn('sin regla', texto.lower())
        self.assertEqual(self.estado(), antes)
