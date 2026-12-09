"""Pruebas del puntaje de configuración (Constructor con IA, lote C0): `crm/constructor/puntaje.py`, la tarjeta
`templates/seguridad/_puntaje_inicio.html` y su lugar en `/panel/`. Reglas por parte, pasos solo hacia pantallas que el
usuario puede abrir, dos clientes sin mezclar datos, caché y nada escrito al calcular. Base SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_constructor_puntaje
"""
import os
import re

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402

from crm.constructor import puntaje  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAS = lambda url: True  # noqa: E731
NINGUNA = lambda url: False  # noqa: E731
COMPLETO = {'descripcion': 1, 'publico': 1, 'oferta': 1, 'conectada': 1, 'etapas': 3, 'ganado': 1, 'etiquetas': 7,
            'respuestas': 5, 'preguntas': 9, 'bienvenida': 1, 'asignado': 1, 'activa': 1, 'voz': 1, 'pieza': 1}
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def por_clave(resultado):
    return {parte['clave']: parte for parte in resultado['partes']}


class ReglasTest(SimpleTestCase):
    def test_las_partes_suman_cien_como_en_el_diseno(self):
        self.assertEqual(puntaje.TOTAL, 100)
        self.assertEqual([(clave, puntos) for clave, _n, puntos, _c in puntaje.PARTES], [
            ('perfil', 15), ('redes', 15), ('pipeline', 10), ('etiquetas', 5), ('respuestas', 10), ('preguntas', 10),
            ('bot', 15), ('automatizaciones', 10), ('marca', 10)])
        for clave, _nombre, _puntos, chequeos in puntaje.PARTES:
            self.assertAlmostEqual(sum(chequeo[1] for chequeo in chequeos), 1, msg=clave)

    def test_cuenta_vacia_cero_y_tres_pasos(self):
        resultado = puntaje.armar({}, TODAS)
        self.assertEqual((resultado['total'], resultado['maximo'], resultado['completo']), (0, 100, False))
        self.assertEqual([paso['titulo'] for paso in resultado['pasos']], [
            'Conecta una red', 'Crea tus respuestas rápidas', 'Aprueba las preguntas frecuentes de tu asistente'])
        self.assertEqual(resultado['pasos'][0]['accion'], {'texto': 'Conectar una red', 'url': '/whatsapp/sesiones/'})

    def test_completo_es_cien_sin_pasos(self):
        resultado = puntaje.armar(COMPLETO, TODAS)
        self.assertEqual((resultado['total'], resultado['completo'], resultado['pasos']), (100, True, []))
        self.assertTrue(all(parte['completa'] and parte['porcentaje'] == 100 for parte in resultado['partes']))

    def test_avance_parcial_por_parte(self):
        valores = {'descripcion': 1, 'publico': 1, 'etiquetas': 2, 'respuestas': 2, 'etapas': 3, 'conectada': 1}
        partes = por_clave(puntaje.armar(valores, TODAS))
        self.assertEqual((partes['perfil']['puntos'], partes['etiquetas']['puntos'], partes['respuestas']['puntos'],
                          partes['pipeline']['puntos'], partes['redes']['puntos']), (10, 3, 4, 5, 15))
        self.assertEqual(puntaje.armar(valores, TODAS)['total'], 37)

    def test_un_paso_por_parte_con_lo_que_mas_resta_y_su_avance(self):
        valores = dict(COMPLETO, respuestas=2, etiquetas=0, voz=0)
        pasos = puntaje.armar(valores, TODAS)['pasos']
        self.assertEqual([(p['titulo'], p['detalle']) for p in pasos], [
            ('Crea tus respuestas rápidas', 'Llevas 2 de 5.'),
            ('Crea etiquetas para ordenar tus contactos', 'Llevas 0 de 3.'),
            ('Define la voz de tu marca', '')])
        dos_del_bot = puntaje.armar(dict(COMPLETO, bienvenida=0, asignado=0), TODAS)['pasos']
        self.assertEqual([p['titulo'] for p in dos_del_bot], ['Escribe tu mensaje de bienvenida'])

    def test_sin_la_pantalla_el_paso_no_se_ofrece_pero_la_parte_cuenta(self):
        resultado = puntaje.armar({}, NINGUNA)
        self.assertEqual((resultado['total'], resultado['pasos'], len(resultado['partes'])), (0, [], 9))
        solo_etiquetas = puntaje.armar({}, lambda url: url == '/whatsapp/etiquetas/')
        self.assertEqual([p['accion']['url'] for p in solo_etiquetas['pasos']], ['/whatsapp/etiquetas/'])

    def test_usa_la_primera_pantalla_que_el_usuario_puede_abrir(self):
        pasos = puntaje.armar(dict(COMPLETO, asignado=0), lambda url: url == '/crm/entrenamiento/')['pasos']
        self.assertEqual(pasos[0]['accion']['url'], '/crm/entrenamiento/')


class TarjetaTest(SimpleTestCase):
    def pintar(self, resultado):
        return render_to_string('seguridad/_puntaje_inicio.html', {'puntaje': resultado})

    def test_sin_puntaje_no_hay_tarjeta(self):
        self.assertEqual(self.pintar(None).strip(), '')

    def test_numero_barras_y_pasos_con_enlace(self):
        html = self.pintar(puntaje.armar({'descripcion': 1, 'publico': 1, 'oferta': 1, 'conectada': 1}, TODAS))
        self.assertIn('<b>30</b> de 100', html)
        self.assertIn('value="30" max="100"', html)
        self.assertEqual(html.count('class="puntaje-progreso"'), 9)
        self.assertEqual(html.count('class="btn btn-primary puntaje-paso-boton"'), 3)
        self.assertIn('href="/whatsapp/sesiones/"', html)
        self.assertIn('Próximos pasos', html)

    def test_completo_y_sin_pantallas(self):
        self.assertIn('Tu cuenta tiene todo lo necesario', self.pintar(puntaje.armar(COMPLETO, TODAS)))
        html = self.pintar(puntaje.armar({}, NINGUNA))
        self.assertIn('Pide acceso al administrador de tu equipo', html)
        self.assertNotIn('Próximos pasos', html)

    def test_reglas_del_proyecto_en_plantilla_y_hoja(self):
        plantilla = leer('templates/seguridad/_puntaje_inicio.html')
        hoja = leer('static/css/seguridad/puntaje_inicio.css')
        for texto in (plantilla, hoja):
            self.assertNotRegex(texto, r'<!--|\{#|/\*|style=|<style|outline|btn-info|#0dcaf0|#00cdff|cyan')
        self.assertIn('class="row', plantilla)
        self.assertNotRegex(hoja, r'display:\s*grid;\s*grid-template')
        textos = plantilla + ''.join(c[3] + c[5] for _c, _n, _p, chequeos in puntaje.PARTES for c in chequeos)
        self.assertNotRegex(textos, r'\b(vos|podés|tenés|querés|hacé|conectá|creá|escribí|definí|armá)\b')

    def test_normal_sin_ids_ni_infraestructura_de_ia(self):
        html = self.pintar(puntaje.armar({}, TODAS)).lower()
        for prohibido in ('token', 'clave', 'modelo', 'costo', 'gpt', 'openai', 'data-id', '?id=', 'pk'):
            self.assertNotIn(prohibido, html, prohibido)

    def test_el_inicio_carga_la_tarjeta_y_su_hoja(self):
        inicio = leer('templates/seguridad/index.html')
        guia = leer('templates/seguridad/_guia_inicio.html')
        self.assertIn('/static/css/seguridad/puntaje_inicio.css?v1.0', inicio)
        self.assertIn("'seguridad/_guia_inicio.html'", inicio)
        self.assertLess(guia.index('id="primeros-pasos-detalle"'), guia.index("'seguridad/_puntaje_inicio.html'"))
        self.assertIn("data['puntaje'] = puntaje_del_inicio(inicio, data['guia'])", leer('seguridad/view_index.py'))
        self.assertIn('conectar_senales_puntaje()', leer('crm/apps.py'))


class ConteoTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from automatizacion.models import Automatizacion
        from autenticacion.models import Usuario
        from crm.models import AgentesIA, FaqAgente, PerfilNegocioIA, ServicioIA
        from whatsapp.models import (EtapaPipeline, EtiquetaContacto, PerfilSesionWhatsApp, PipelineVenta,
                                     RespuestaRapidaSesion, SesionWhatsApp)
        cls.ana = Usuario.objects.create(username='ana_c0', is_staff=True)
        cls.asesor = Usuario.objects.create(username='asesor_c0', is_staff=True)
        cls.beto = Usuario.objects.create(username='beto_c0', is_staff=True)
        cls.jefe = Usuario.objects.create(username='jefe_c0', is_staff=True, is_superuser=True)
        cls.sesion_ana = SesionWhatsApp.objects.create(nombre='Ana WA', proveedor='baileys', estado='conectado',
                                                       usuario=cls.ana, session_id='ana-c0',
                                                       mensaje_bienvenida='Hola, gracias por escribir')
        cls.sesion_beto = SesionWhatsApp.objects.create(nombre='Beto WA', proveedor='baileys', estado='desconectado',
                                                        usuario=cls.beto, session_id='beto-c0')
        PerfilSesionWhatsApp.objects.create(sesion=cls.sesion_ana, usuario=cls.asesor)
        perfil = PerfilNegocioIA.objects.create(usuario=cls.ana, descripcion_empresa='Cafetería de especialidad',
                                                publico_objetivo='Oficinistas del centro')
        ServicioIA.objects.create(perfil=perfil, nombre='Catering')
        PerfilNegocioIA.objects.create(usuario=cls.beto, descripcion_empresa='  ')
        agente = AgentesIA.objects.create(perfil=perfil, nombre='Asistente Ana')
        FaqAgente.objects.bulk_create([FaqAgente(agente=agente, pregunta=f'P{n}', respuesta='R', estado='aprobada')
                                       for n in range(4)] + [FaqAgente(agente=agente, pregunta='P', respuesta='R')])
        pipe = PipelineVenta.objects.create(nombre='Ventas', usuario_creacion=cls.asesor)
        for orden, nombre in enumerate(('Nuevo', 'Propuesta', 'Ganado')):
            EtapaPipeline.objects.create(pipeline=pipe, nombre=nombre, orden=orden, es_ganado=nombre == 'Ganado')
        otra = PipelineVenta.objects.create(nombre='Ajeno', usuario_creacion=cls.beto)
        EtapaPipeline.objects.create(pipeline=otra, nombre='Solo', orden=0)
        for nombre in ('VIP', 'Nuevo', 'Mayorista'):
            EtiquetaContacto.objects.create(nombre=nombre, usuario_creacion=cls.ana)
        EtiquetaContacto.objects.create(nombre='Ajena', usuario_creacion=cls.beto)
        for n in range(6):
            RespuestaRapidaSesion.objects.create(sesion=cls.sesion_beto, titulo=f'R{n}', cuerpo='Texto')
        RespuestaRapidaSesion.objects.create(sesion=cls.sesion_ana, titulo='Horario', cuerpo='De 8 a 18')
        Automatizacion.objects.create(usuario=cls.beto, nombre='Ajena', evento='contacto_creado')
        cls.sesion_jefe = SesionWhatsApp.objects.create(nombre='Jefe WA', proveedor='baileys', estado='conectado',
                                                        usuario=cls.jefe, session_id='jefe-c0')
        EtiquetaContacto.objects.create(nombre='Propia del jefe', usuario_creacion=cls.jefe)

    def setUp(self):
        cache.clear()

    def test_cada_cliente_ve_solo_lo_suyo(self):
        ana = puntaje.contar(self.ana)
        self.assertEqual(ana, {
            'descripcion': 1, 'publico': 1, 'oferta': 1, 'voz': 0, 'conectada': 1, 'etapas': 3, 'ganado': 1,
            'etiquetas': 3, 'respuestas': 1, 'preguntas': 4, 'bienvenida': 1, 'asignado': 0, 'activa': 0, 'pieza': 0})
        beto = puntaje.contar(self.beto)
        self.assertEqual(beto, {
            'descripcion': 0, 'publico': 0, 'oferta': 0, 'voz': 0, 'conectada': 0, 'etapas': 1, 'ganado': 0,
            'etiquetas': 1, 'respuestas': 6, 'preguntas': 0, 'bienvenida': 0, 'asignado': 0, 'activa': 1, 'pieza': 0})

    def test_el_miembro_del_equipo_ve_el_puntaje_de_su_equipo(self):
        self.assertEqual(puntaje.contar(self.asesor), puntaje.contar(self.ana))
        self.assertEqual(puntaje.perfil_de_marca(self.asesor).usuario_id, self.ana.pk)

    def test_el_superusuario_cuenta_solo_lo_suyo(self):
        valores = puntaje.contar(self.jefe)
        self.assertEqual({clave: valor for clave, valor in valores.items() if valor}, {'conectada': 1, 'etiquetas': 1})

    def test_el_asesor_de_dos_clientes_no_mezcla_lo_que_lleva_cuenta(self):
        from whatsapp.models import PerfilSesionWhatsApp
        antes_ana = puntaje.contar(self.ana)
        PerfilSesionWhatsApp.objects.create(sesion=self.sesion_beto, usuario=self.asesor)
        self.assertEqual(puntaje.contar(self.ana), antes_ana)
        self.assertEqual(puntaje.contar(self.asesor), antes_ana)
        beto = puntaje.contar(self.beto)
        self.assertEqual((beto['respuestas'], beto['bienvenida'], beto['conectada'], beto['preguntas']), (6, 0, 0, 0))
        self.assertEqual(puntaje.contar(self.ana)['respuestas'], 1)

    def test_el_flujo_apagado_no_cuenta_como_bot(self):
        from crm.models import DepartamentoChatBot
        apagado = DepartamentoChatBot.objects.create(nombre='Ventas', activo_tradicional=False)
        self.sesion_ana.departamentos.add(apagado)
        self.assertEqual(puntaje.contar(self.ana)['asignado'], 0)
        encendido = DepartamentoChatBot.objects.create(nombre='Soporte')
        self.sesion_ana.departamentos.add(encendido)
        self.assertEqual(puntaje.contar(self.ana)['asignado'], 1)

    def test_calcular_no_escribe_ni_crea_la_marca(self):
        from crm.models import PerfilNegocioIA
        antes = PerfilNegocioIA.objects.count()
        with self.assertNumQueries(len(self._consultas(self.jefe))):
            puntaje.contar(self.jefe)
        self.assertEqual(PerfilNegocioIA.objects.count(), antes)
        self.assertIsNone(puntaje.perfil_de_marca(self.jefe))
        for sql in self._consultas(self.ana):
            self.assertRegex(sql.lstrip().upper(), r'^(SELECT|SAVEPOINT|RELEASE)')

    def _consultas(self, usuario):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as capturadas:
            puntaje.contar(usuario)
        return [consulta['sql'] for consulta in capturadas.captured_queries]

    def test_cache_por_usuario(self):
        preparado = {'usuario': self.ana, 'permitidas': {'/whatsapp/sesiones/'}}
        primero = puntaje.puntaje_del_inicio(preparado)
        with self.assertNumQueries(0):
            segundo = puntaje.puntaje_del_inicio(preparado)
        self.assertEqual(primero, segundo)
        self.assertEqual(puntaje.TTL_SEG, 60)
        self.assertEqual(cache.get(puntaje.CLAVE_CACHE.format(self.ana.pk))['valores'], puntaje.contar(self.ana))
        self.assertIsNone(cache.get(puntaje.CLAVE_CACHE.format(self.beto.pk)))
        self.assertNotEqual(puntaje.puntaje_del_inicio({'usuario': self.beto, 'permitidas': set()})['total'],
                            primero['total'])

    def test_guardar_un_modelo_contado_invalida_el_puntaje_del_equipo(self):
        from whatsapp.models import EtiquetaContacto, RespuestaRapidaSesion
        de_ana = {'usuario': self.ana, 'permitidas': set()}
        del_asesor = {'usuario': self.asesor, 'permitidas': set()}
        de_beto = {'usuario': self.beto, 'permitidas': set()}
        for preparado in (de_ana, del_asesor, de_beto):
            puntaje.puntaje_del_inicio(preparado)
        RespuestaRapidaSesion.objects.create(sesion=self.sesion_ana, titulo='Pago', cuerpo='Transferencia')
        self.assertEqual(puntaje.valores_del_usuario(self.ana)['respuestas'], 2)
        self.assertEqual(puntaje.valores_del_usuario(self.asesor)['respuestas'], 2)
        with self.assertNumQueries(0):
            puntaje.valores_del_usuario(self.beto)
        EtiquetaContacto.objects.create(nombre='Creada por el asesor', usuario_creacion=self.asesor)
        self.assertEqual(puntaje.valores_del_usuario(self.ana)['etiquetas'], 4)

    def test_si_la_cache_falla_se_calcula_igual(self):
        from unittest import mock
        with mock.patch.object(puntaje.cache, 'get', side_effect=ConnectionError('sin redis')), \
                mock.patch.object(puntaje.cache, 'set', side_effect=ConnectionError('sin redis')), \
                self.assertLogs('crm.constructor.puntaje', 'ERROR'):
            resultado = puntaje.puntaje_del_inicio({'usuario': self.ana, 'permitidas': set()})
            puntaje.invalidar(self.ana.pk)
        self.assertEqual(resultado['total'], puntaje.armar(puntaje.contar(self.ana), NINGUNA)['total'])

    def test_no_repite_el_siguiente_de_la_guia(self):
        preparado = {'usuario': self.ana, 'permitidas': {'/crm/departamentos_chatbots/', '/crm/entrenamiento/'}}
        sin_guia = [p['titulo'] for p in puntaje.puntaje_del_inicio(preparado)['pasos']]
        self.assertIn('Activa un agente de IA o un flujo', sin_guia)
        guia = {'siguiente': {'clave': 'asistente'}}
        con_guia = [p['titulo'] for p in puntaje.puntaje_del_inicio(preparado, guia)['pasos']]
        self.assertNotIn('Activa un agente de IA o un flujo', con_guia)
        self.assertEqual(puntaje.puntaje_del_inicio(preparado, guia)['total'],
                         puntaje.puntaje_del_inicio(preparado)['total'])

    def test_si_falla_el_inicio_sale_sin_tarjeta(self):
        from unittest import mock
        self.assertIsNone(puntaje.puntaje_del_inicio(None))
        with mock.patch.object(puntaje, 'contar', side_effect=RuntimeError('caida')), \
                self.assertLogs('crm.constructor.puntaje', 'ERROR'):
            self.assertIsNone(puntaje.puntaje_del_inicio({'usuario': self.ana, 'permitidas': set()}))


class PanelTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from autenticacion.models import PerfilAdministrativo, Usuario
        from seguridad.models import GroupModulo, Modulo
        from whatsapp.models import EtiquetaContacto, SesionWhatsApp
        grupo = Group.objects.create(name='Clientes C0')
        modulos = GroupModulo.objects.get_or_create(group=grupo)[0].modulos
        for url, nombre in (('/whatsapp/sesiones/', 'Cuentas'), ('/whatsapp/etiquetas/', 'Etiquetas'),
                            ('/crm/perfil_empresa/', 'Perfil de empresa')):
            modulos.add(Modulo.objects.filter(url=url).first() or Modulo.objects.create(url=url, nombre=nombre))
        cls.ana = Usuario.objects.create(username='ana_panel', first_name='Ana', is_staff=True, bienvenida_vista=True)
        cls.beto = Usuario.objects.create(username='beto_panel', first_name='Beto', is_staff=True, bienvenida_vista=True)
        for usuario in (cls.ana, cls.beto):
            usuario.groups.add(grupo)
            PerfilAdministrativo.objects.create(usuario=usuario)
        SesionWhatsApp.objects.create(nombre='Ana WA', proveedor='baileys', estado='conectado', usuario=cls.ana,
                                      session_id='ana-panel')
        for nombre in ('VIP', 'Nuevo', 'Mayorista'):
            EtiquetaContacto.objects.create(nombre=nombre, usuario_creacion=cls.ana)

    def setUp(self):
        cache.clear()

    def entrar(self, usuario):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente

    def test_el_inicio_muestra_el_puntaje_de_cada_cliente(self):
        ana = self.entrar(self.ana).get('/panel/')
        self.assertEqual(ana.status_code, 200)
        self.assertEqual(ana.context['puntaje']['total'], 20)
        html = ana.content.decode()
        self.assertIn('Tu configuración', html)
        self.assertIn('<b>20</b> de 100', html)
        self.assertEqual(set(re.findall(r'class="btn btn-primary puntaje-paso-boton" href="([^"]+)"|'
                                        r'href="([^"]+)" class="btn btn-primary puntaje-paso-boton"', html)),
                         {('', '/crm/perfil_empresa/'), ('', '/whatsapp/sesiones/')})
        beto = self.entrar(self.beto).get('/panel/')
        self.assertEqual(beto.context['puntaje']['total'], 0)
        self.assertIn('<b>0</b> de 100', beto.content.decode())
