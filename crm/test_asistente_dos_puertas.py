"""Lote 1 del Asistente IA, «Dos puertas» (`.ai/docs/propuesta_asistente_ia.md` §13):

- Lista de asistentes con Modo, Canales y Actualizado (`crm/funciones_asistente.canales_y_modo`).
- Pestañas: Asistente (Asistentes · Sistemas conectados) y Automatizaciones (Menús del chat · Reglas); cada una es la
  pantalla de siempre en su URL y solo sale si el rol la abre.
- Las URL que salen del menú abren su pestaña, su página o redirigen (prueba por URL).
- `scripts/menu_asistente_dos_puertas.py`: vista previa sin escribir, aplicar con respaldo, revertir; roles y
  `Modulo.status` sin cambios.
- Tarjeta «Completar mi cuenta con IA» del Inicio, solo si el rol tiene el Constructor.

SQLite en memoria (nada toca la base real):

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_asistente_dos_puertas
"""
import os
import shutil
import tempfile
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402

from crm import funciones_asistente as fa  # noqa: E402

ASISTENTE = '/crm/entrenamiento/'
WIZARD = '/crm/entrenamiento/wizard/'
RAG = '/crm/rag/'
SISTEMAS = '/crm/endpoints_api/'
MENUS = '/crm/departamentos_chatbots/'
REGLAS = '/automatizacion/'
CONSTRUCTOR = '/crm/constructor/'
TODAS = (ASISTENTE, WIZARD, RAG, SISTEMAS, MENUS, REGLAS, CONSTRUCTOR)
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def cuenta(modo_bot='ia', activo=True, proveedor='baileys', nombre='Ventas'):
    return SimpleNamespace(modo_bot=modo_bot, activo=activo, proveedor=proveedor, nombre=nombre, numero='')


class CanalesYModoTest(SimpleTestCase):
    def test_piloto_si_contesta_en_alguna_cuenta_encendida(self):
        for modo in ('ia', 'hibrido'):
            with self.subTest(modo=modo):
                resumen = fa.canales_y_modo([cuenta(modo)])
                self.assertEqual(resumen['modo'], 'Piloto automático')
                self.assertTrue(resumen['piloto'])

    def test_apagado_si_solo_menu_bot_apagado_o_cuenta_en_pausa(self):
        for sesion, texto in ((cuenta('tradicional'), 'Atiende el menú del chat'), (cuenta('ninguno'), 'Bot apagado'),
                              (cuenta('ia', activo=False), 'Cuenta en pausa')):
            with self.subTest(texto=texto):
                resumen = fa.canales_y_modo([sesion])
                self.assertEqual(resumen['modo'], 'Apagado')
                self.assertEqual(resumen['canales'][0]['atencion'], texto)

    def test_sin_cuentas_apagado_y_sin_canales(self):
        self.assertEqual(fa.canales_y_modo([]), {'modo': 'Apagado', 'piloto': False, 'sugerir': False, 'canales': []})

    def test_un_canal_por_cuenta_con_su_red(self):
        resumen = fa.canales_y_modo([cuenta('tradicional', proveedor='meta', nombre='Soporte'),
                                     cuenta('ia', proveedor='instagram', nombre='@tienda')])
        self.assertEqual([(c['nombre'], c['proveedor'], c['contesta']) for c in resumen['canales']],
                         [('Soporte', 'meta', False), ('@tienda', 'instagram', True)])
        self.assertEqual(resumen['modo'], 'Piloto automático')


def dar_rol(usuario, nombre, *urls):
    from django.contrib.auth.models import Group
    from seguridad.models import GroupModulo, Modulo
    grupo, _ = Group.objects.get_or_create(name=nombre)
    rol, _ = GroupModulo.objects.get_or_create(group=grupo)
    for url in urls:
        rol.modulos.add(Modulo.objects.get_or_create(url=url, defaults={'nombre': url})[0])
    usuario.groups.add(grupo)


class ConDatos(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from automatizacion.models import Automatizacion
        from crm.models import AgentesIA, DepartamentoChatBot, PerfilNegocioIA
        from whatsapp.models import SesionWhatsApp
        cache.clear()
        self.addCleanup(cache.clear)
        self.ana = Usuario.objects.create(username='ana_dp', is_staff=True, first_name='Ana')
        dar_rol(self.ana, 'Cliente', *TODAS)
        perfil = PerfilNegocioIA.objects.create(usuario=self.ana)
        self.sofia = AgentesIA.objects.create(perfil=perfil, nombre='Sofía ventas', descripcion='Vende lentes')
        self.soporte = AgentesIA.objects.create(perfil=perfil, nombre='Soporte', descripcion='Ayuda')
        ventas = SesionWhatsApp.objects.create(nombre='WA Ventas', usuario=self.ana, session_id='dp-1',
                                               proveedor='baileys', modo_bot='ia', agente_ia=self.sofia)
        SesionWhatsApp.objects.create(nombre='WA Soporte', usuario=self.ana, session_id='dp-2', proveedor='meta',
                                      modo_bot='tradicional', agente_ia=self.soporte)
        ventas.departamentos.add(DepartamentoChatBot.objects.create(nombre='Menú principal', usuario_creacion=self.ana))
        Automatizacion.objects.create(usuario=self.ana, nombre='Pedir reseña', evento='contacto_creado')
        self.cliente = Client()
        self.cliente.force_login(self.ana)

    def pagina(self, url):
        respuesta = self.cliente.get(url)
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        return respuesta.content.decode()


class ListaDeAsistentesTest(ConDatos):
    def test_lista_con_modo_canales_y_actualizado(self):
        html = self.pagina(ASISTENTE)
        for texto in ('Asistentes', 'Modo', 'Canales', 'Actualizado', 'Sofía ventas', 'WA Ventas', 'WA Soporte',
                      'Piloto automático', 'Apagado', 'Crear asistente'):
            self.assertIn(texto, html)
        self.assertNotIn('Agentes AI', html)

    def test_pestanas_del_asistente_con_sus_totales(self):
        pestanas = fa.pestanas_asistente(self.ana, 'asistentes')
        self.assertEqual([(p['nombre'], p['url'], p['total'], p['activa']) for p in pestanas],
                         [('Asistentes', ASISTENTE, 2, True), ('Sistemas conectados', SISTEMAS, 0, False)])

    def test_sin_el_permiso_la_pestana_no_sale(self):
        from autenticacion.models import Usuario
        beto = Usuario.objects.create(username='beto_dp', is_staff=True)
        dar_rol(beto, 'Solo asistente', ASISTENTE)
        self.assertEqual([p['clave'] for p in fa.pestanas_asistente(beto, 'asistentes')], ['asistentes'])


class PestanasDeAutomatizacionesTest(ConDatos):
    def test_reglas_y_menus_comparten_las_pestanas(self):
        reglas = self.pagina(REGLAS)
        menus = self.pagina(MENUS)
        for html in (reglas, menus):
            self.assertIn('Menús del chat', html)
            self.assertIn(f'href="{REGLAS}"', html)
            self.assertIn(f'href="{MENUS}"', html)
        self.assertIn('Nuevo menú del chat', menus)
        self.assertEqual([(p['clave'], p['total'], p['activa']) for p in fa.pestanas_automatizaciones(self.ana, 'menus')],
                         [('menus', 1, True), ('reglas', 1, False)])

    def test_la_pestana_activa_se_marca(self):
        self.assertIn(f'class="nav-link active" href="{MENUS}"', self.pagina(MENUS))
        self.assertIn(f'class="nav-link active" href="{REGLAS}"', self.pagina(REGLAS))
        self.assertIn(f'class="nav-link active" href="{SISTEMAS}"', self.pagina(SISTEMAS))


class UrlsQueSalenDelMenuTest(ConDatos):
    def test_cada_una_abre_su_pestana_su_pagina_o_redirige(self):
        respuesta = self.cliente.get(RAG)
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, ASISTENTE))
        respuesta = self.cliente.get(WIZARD)
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, f'{ASISTENTE}?crear=1'))
        self.assertIn('Sistemas conectados', self.pagina(SISTEMAS))
        self.assertIn('Menús del chat', self.pagina(MENUS))
        self.assertEqual(self.cliente.get(CONSTRUCTOR).status_code, 200)


class TarjetaDelConstructorTest(SimpleTestCase):
    def puntaje(self, permitidas):
        from crm.constructor import puntaje
        with mock.patch.object(puntaje, 'valores_del_usuario', return_value={}):
            return puntaje.puntaje_del_inicio({'usuario': None, 'permitidas': set(permitidas)})

    def test_sale_solo_si_el_rol_tiene_el_constructor(self):
        con = self.puntaje({CONSTRUCTOR})
        self.assertEqual(con['constructor'], CONSTRUCTOR)
        html = render_to_string('seguridad/_puntaje_inicio.html', {'puntaje': con})
        self.assertIn('Completar mi cuenta con IA', html)
        self.assertIn(f'href="{CONSTRUCTOR}"', html)
        sin = self.puntaje({ASISTENTE})
        self.assertEqual(sin['constructor'], '')
        self.assertNotIn('Completar mi cuenta con IA', render_to_string('seguridad/_puntaje_inicio.html', {'puntaje': sin}))


class ScriptDelMenuTest(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from seguridad.models import Modulo, ModuloGrupo
        self.directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directorio, True)
        self.seccion = ModuloGrupo.objects.create(nombre='Asistente IA', icono='fa fa-robot', prioridad=5, perfil='cliente')
        nombres = {ASISTENTE: 'Agentes de IA', WIZARD: 'Crear agente (rápido)', RAG: 'Conocimiento',
                   SISTEMAS: 'Conexiones con otros sistemas (API)', MENUS: 'Flujos de chatbot',
                   REGLAS: 'Automatizaciones', CONSTRUCTOR: 'Constructor con IA'}
        self.modulos = {url: Modulo.objects.create(url=url, nombre=nombre) for url, nombre in nombres.items()}
        self.seccion.modulos.add(*self.modulos.values())
        self.otra = ModuloGrupo.objects.create(nombre='Automatización e IA', icono='fa fa-bolt', prioridad=9,
                                               perfil='cliente', status=False)
        self.otra.modulos.add(self.modulos[MENUS])
        cliente = Usuario.objects.create(username='cliente_menu', is_staff=True)
        dar_rol(cliente, 'Cliente', *TODAS)
        asesor = Usuario.objects.create(username='asesor_menu', is_staff=True)
        dar_rol(asesor, 'Asesores', CONSTRUCTOR)

    def estado(self):
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        return {
            'secciones': {g.id: sorted(g.modulos.values_list('url', flat=True)) for g in ModuloGrupo.objects.all()},
            'roles': {r.id: sorted(r.modulos.values_list('id', flat=True)) for r in GroupModulo.objects.all()},
            'modulos': sorted(Modulo.objects.values_list('id', 'status', 'url')),
            'nombre': Modulo.objects.get(url=ASISTENTE).nombre,
        }

    def script(self):
        import importlib
        import sys
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sys.path.insert(0, os.path.join(raiz, 'scripts'))
        self.addCleanup(sys.path.remove, os.path.join(raiz, 'scripts'))
        return importlib.import_module('menu_asistente_dos_puertas')

    def test_vista_previa_no_escribe_y_muestra_cada_rol(self):
        script = self.script()
        antes = self.estado()
        destino = script.plan()
        self.assertEqual(sorted(m.url for m in destino['salen']), sorted((WIZARD, RAG, SISTEMAS, MENUS, CONSTRUCTOR)))
        self.assertEqual([m.url for m in destino['despues']], [ASISTENTE, REGLAS])
        self.assertEqual(script.entradas_por_rol(destino['despues'], destino), {'Cliente': ['Asistente', 'Automatizaciones']})
        self.assertEqual(script.entradas_por_rol(destino['antes'])['Asesores'], ['Constructor con IA'])
        self.assertEqual(self.estado(), antes)

    def test_aplicar_y_revertir_sin_tocar_roles_ni_status(self):
        script = self.script()
        antes = self.estado()
        ruta = script.aplicar(script.plan(), self.directorio)
        despues = self.estado()
        self.assertEqual(despues['secciones'][self.seccion.id], sorted((ASISTENTE, REGLAS)))
        self.assertEqual(despues['secciones'][self.otra.id], [MENUS])
        self.assertEqual(despues['nombre'], 'Asistente')
        self.assertEqual((despues['roles'], despues['modulos']), (antes['roles'], antes['modulos']))
        self.assertIsNone(script.aplicar(script.plan(), self.directorio))
        self.assertEqual(len(os.listdir(self.directorio)), 1)
        self.assertTrue(script.revertir(ruta))
        self.assertEqual(self.estado(), antes)
