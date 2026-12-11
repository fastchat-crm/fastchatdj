"""Pruebas de notas internas con @mención, actividades del pipeline, semáforo, alta multicanal y migraciones 0076 y 0077
(`whatsapp/notas_actividades.py`, `whatsapp/view_notas_actividades.py`, `chat_ficha`) con la base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_notas_actividades
"""
import os
import re
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.template.loader import render_to_string
from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone

from whatsapp import notas_actividades as na
from whatsapp.test_cuentas_oauth import base_en_memoria


def en_perfil_administrador(cliente):
    """El superusuario ve todas las cuentas solo en el perfil Administrador (`permisos_sesion.ve_todo`)."""
    from seguridad.perfiles import ADMINISTRATIVO, CLAVE_SESION
    sesion = cliente.session
    sesion[CLAVE_SESION] = ADMINISTRATIVO
    sesion.save()


RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class SemaforoTest(SimpleTestCase):
    def test_colores_y_textos(self):
        ahora = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
        self.assertEqual(na.semaforo(None, ahora), ('gris', 'Sin próximo paso'))
        self.assertEqual(na.semaforo(ahora - timedelta(minutes=1), ahora), ('rojo', 'Vencida'))
        self.assertEqual(na.semaforo(ahora + timedelta(hours=2), ahora), ('naranja', 'Vence hoy'))
        self.assertEqual(na.semaforo(ahora + timedelta(days=1), ahora), ('verde', 'A tiempo'))
        self.assertTrue(all(na.semaforo(v, ahora)[1] for v in (None, ahora, ahora + timedelta(days=3))))


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import (Contacto, ConversacionEnPipeline, ConversacionWhatsApp, EtapaPipeline, MensajeWhatsApp,
                                     PerfilSesionWhatsApp, PipelineVenta, SesionWhatsApp)
        mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True, first_name='Marta')
        self.colega = Usuario.objects.create_user(username='luis', password='x', is_staff=True, first_name='Luis')
        self.ajeno = Usuario.objects.create_user(username='ajeno', password='x', is_staff=True)
        self.sin_staff = Usuario.objects.create_user(username='sinstaff', password='x')
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Ficha con pipeline')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(Modulo.objects.create(url='/whatsapp/pipeline/', nombre='Pipeline'))
        self.yo.groups.add(grupo)
        self.wa = SesionWhatsApp.objects.create(nombre='WA', session_id='wa-1', proveedor='meta', usuario=self.yo, estado='conectado', numero='593990000001')
        self.ig = SesionWhatsApp.objects.create(nombre='IG', session_id='ig-1', proveedor='instagram', usuario=self.yo, estado='conectado')
        self.otra = SesionWhatsApp.objects.create(nombre='Otra', session_id='wa-2', proveedor='meta', usuario=self.ajeno, estado='conectado', numero='593990000002')
        PerfilSesionWhatsApp.objects.create(sesion=self.wa, usuario=self.colega, rol='asesor')
        self.c = Contacto.objects.create(sesion=self.wa, contacto_numero='593981110001', from_number='593981110001', contacto_nombre='Ana')
        self.ci = Contacto.objects.create(sesion=self.ig, contacto_numero='ig-1', from_number='ig-1', contacto_nombre='Diego', canal='instagram')
        self.co = Contacto.objects.create(sesion=self.otra, contacto_numero='593981110009', from_number='593981110009', contacto_nombre='Ajeno')
        self.conv, _ = ConversacionWhatsApp.obtener_o_crear_activa(self.c)
        self.conv_ig, _ = ConversacionWhatsApp.obtener_o_crear_activa(self.ci)
        self.conv_ajena, _ = ConversacionWhatsApp.obtener_o_crear_activa(self.co)
        self.ahora = timezone.now()
        MensajeWhatsApp.objects.create(conversacion=self.conv, remitente='593981110001', mensaje='Hola', tipo='texto', fecha=self.ahora - timedelta(minutes=30))
        MensajeWhatsApp.objects.create(conversacion=self.conv, remitente='593990000001', mensaje='Buenas', tipo='texto', fecha=self.ahora - timedelta(minutes=10))
        pipeline = PipelineVenta.objects.create(nombre='Ventas', es_default=True, usuario_creacion=self.yo)
        self.e1 = EtapaPipeline.objects.create(pipeline=pipeline, nombre='Nuevo', orden=1)
        self.e2 = EtapaPipeline.objects.create(pipeline=pipeline, nombre='Ganado', orden=9, es_ganado=True)
        self.card = ConversacionEnPipeline.objects.create(conversacion=self.conv, etapa=self.e1, usuario_creacion=self.yo)
        pipeline_ajeno = PipelineVenta.objects.create(nombre='Ajeno', usuario_creacion=self.ajeno)
        et = EtapaPipeline.objects.create(pipeline=pipeline_ajeno, nombre='X', orden=1)
        self.card_ajena = ConversacionEnPipeline.objects.create(conversacion=self.conv_ajena, etapa=et)
        self.client.force_login(self.yo)

    def post(self, ruta, datos=None, cliente=None):
        return (cliente or self.client).post(ruta, datos or {})

    def vence(self, **delta):
        base = self.ahora if timezone.is_naive(self.ahora) else timezone.localtime(self.ahora)
        return (base + timedelta(**delta)).strftime('%Y-%m-%dT%H:%M')

    def test_las_migraciones_0076_y_0077_se_aplican_con_sus_indices(self):
        from django.db import connection
        tablas = connection.introspection.table_names()
        self.assertIn('whatsapp_notainterna', tablas)
        self.assertIn('whatsapp_actividadpipeline', tablas)
        with connection.cursor() as cursor:
            indices = {nombre for t in ('whatsapp_notainterna', 'whatsapp_actividadpipeline')
                       for nombre, i in connection.introspection.get_constraints(cursor, t).items() if i['index']}
        for nombre in ('whatsapp_nota_conv_fecha', 'whatsapp_nota_contacto_fecha', 'whatsapp_actividad_card_pend',
                       'whatsapp_actividad_resp_pend'):
            self.assertIn(nombre, indices)
        from importlib import import_module
        self.assertEqual(import_module('whatsapp.migrations.0076_notainterna').Migration.dependencies[-1],
                         ('whatsapp', '0075_planificador_contenido'))
        self.assertEqual(import_module('whatsapp.migrations.0077_actividadpipeline').Migration.dependencies[-1],
                         ('whatsapp', '0076_notainterna'))

    def test_las_comprobaciones_de_django_no_dan_errores_y_los_nombres_miden_30_o_menos(self):
        from django.core.checks import ERROR, run_checks
        from whatsapp.models import ActividadPipeline, NotaInterna
        errores = [e for e in run_checks() if e.level >= ERROR and e.obj in (NotaInterna, ActividadPipeline)]
        self.assertEqual(errores, [])
        for modelo in (NotaInterna, ActividadPipeline):
            for indice in modelo._meta.indexes:
                self.assertLessEqual(len(indice.name), 30, indice.name)
        from importlib import import_module
        for migracion in ('0076_notainterna', '0077_actividadpipeline'):
            for operacion in import_module(f'whatsapp.migrations.{migracion}').Migration.operations:
                for indice in operacion.options.get('indexes', []):
                    self.assertLessEqual(len(indice.name), 30, indice.name)

    def test_nota_con_mencion_valida_se_guarda_y_se_escapa(self):
        from whatsapp.models import NotaInterna
        respuesta = self.post(f'/whatsapp/notas/{self.conv.pk}/', {'texto': 'Revisar <script>alert(1)</script> @luis', 'menciones': str(self.colega.pk)})
        self.assertEqual(respuesta.status_code, 200)
        nota = NotaInterna.objects.get()
        self.assertEqual((nota.usuario_creacion_id, nota.contacto_id), (self.yo.pk, self.c.pk))
        self.assertEqual(list(nota.menciones.all()), [self.colega])
        html = respuesta.json()['html']
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)

    def test_mencion_fuera_del_equipo_vacia_o_larga_no_guardan_nada(self):
        from whatsapp.models import NotaInterna
        casos = ({'texto': 'Hola', 'menciones': str(self.ajeno.pk)}, {'texto': '   '}, {'texto': 'x' * 2001},
                 {'texto': 'Hola', 'menciones': f'{self.colega.pk},{self.ajeno.pk}'})
        for datos in casos:
            self.assertEqual(self.post(f'/whatsapp/notas/{self.conv.pk}/', datos).status_code, 400, datos)
        self.assertEqual(NotaInterna.objects.count(), 0)

    def test_alcance_de_notas_y_actividades(self):
        from whatsapp.models import ActividadPipeline, NotaInterna
        otro = Client()
        for usuario in (self.ajeno, self.sin_staff):
            otro.force_login(usuario)
            self.assertEqual(self.post(f'/whatsapp/notas/{self.conv.pk}/', {'texto': 'Hola'}, otro).status_code, 404)
            self.assertEqual(otro.get(f'/whatsapp/notas/{self.conv.pk}/').status_code, 404)
        self.assertEqual(self.post(f'/whatsapp/notas/{self.conv_ajena.pk}/', {'texto': 'Hola'}).status_code, 404)
        self.assertEqual(NotaInterna.objects.count(), 0)
        datos = {'tipo': 'llamar', 'vence_en': self.vence(hours=1)}
        self.assertEqual(self.post(f'/whatsapp/actividades/{self.card_ajena.pk}/crear/', datos).status_code, 400)
        otro.force_login(self.ajeno)
        self.assertEqual(self.post(f'/whatsapp/actividades/{self.card.pk}/crear/', datos, otro).status_code, 400)
        self.assertEqual(ActividadPipeline.objects.count(), 0)

    def test_todo_post_exige_csrf(self):
        estricto = Client(enforce_csrf_checks=True)
        estricto.force_login(self.yo)
        self.assertEqual(estricto.post(f'/whatsapp/notas/{self.conv.pk}/', {'texto': 'Hola'}).status_code, 403)
        self.assertEqual(estricto.post(f'/whatsapp/actividades/{self.card.pk}/crear/', {}).status_code, 403)
        self.assertEqual(estricto.post(f'/whatsapp/pipeline/alta/{self.conv_ig.pk}/').status_code, 403)

    def test_una_nota_nunca_sale_al_cliente_ni_es_un_mensaje(self):
        from whatsapp.models import MensajeWhatsApp
        antes = MensajeWhatsApp.objects.count()
        with mock.patch('requests.post') as envio, mock.patch('requests.request') as envio2, \
                mock.patch('whatsapp.services.get_whatsapp_service') as servicio:
            self.post(f'/whatsapp/notas/{self.conv.pk}/', {'texto': 'Solo para el equipo'})
            mensajes = MensajeWhatsApp.objects.filter(conversacion=self.conv).order_by('fecha')
            html = render_to_string('whatsapp/conversaciones/mensajes_partial.html', {'conversacion': self.conv, 'mensajes': mensajes})
        envio.assert_not_called()
        envio2.assert_not_called()
        servicio.assert_not_called()
        self.assertEqual(MensajeWhatsApp.objects.count(), antes)
        self.assertEqual(html.count('Solo para el equipo'), 1)
        self.assertIn('Nota interna · solo tu equipo', html)
        permitidos = {'whatsapp/models.py', 'whatsapp/notas_actividades.py', 'whatsapp/view_notas_actividades.py',
                      'whatsapp/historial_contacto.py', 'whatsapp/templatetags/chat_ficha.py'}
        usan = set()
        for carpeta, _d, archivos in os.walk(os.path.join(RAIZ, 'whatsapp')):
            for archivo in archivos:
                ruta = os.path.relpath(os.path.join(carpeta, archivo), RAIZ)
                if archivo.endswith('.py') and 'migrations' not in ruta and not archivo.startswith('test_'):
                    if 'NotaInterna' in leer(ruta):
                        usan.add(ruta)
        self.assertLessEqual(usan, permitidos)

    def test_la_nota_sale_en_el_chat_en_su_lugar_y_una_sola_vez(self):
        from whatsapp.models import NotaInterna
        nota = NotaInterna.objects.create(conversacion=self.conv, contacto=self.c, texto='Nota del medio', usuario_creacion=self.yo)
        NotaInterna.objects.filter(pk=nota.pk).update(fecha_registro=self.ahora - timedelta(minutes=20))
        NotaInterna.objects.create(conversacion=self.conv, contacto=self.c, texto='Nota final', usuario_creacion=self.yo)
        from whatsapp.models import MensajeWhatsApp
        html = render_to_string('whatsapp/conversaciones/mensajes_partial.html',
                                {'conversacion': self.conv, 'mensajes': MensajeWhatsApp.objects.filter(conversacion=self.conv).order_by('fecha')})
        self.assertLess(html.index('Hola'), html.index('Nota del medio'))
        self.assertLess(html.index('Nota del medio'), html.index('Buenas'))
        self.assertLess(html.index('Buenas'), html.index('Nota final'))
        self.assertEqual(html.count('Nota del medio'), 1)

    def test_actividad_crear_validar_y_marcar_hecha(self):
        from whatsapp.models import ActividadPipeline
        respuesta = self.post(f'/whatsapp/actividades/{self.card.pk}/crear/',
                              {'tipo': 'llamar', 'vence_en': self.vence(hours=2), 'titulo': 'Confirmar precio', 'responsable': str(self.colega.pk)})
        self.assertEqual(respuesta.status_code, 200)
        actividad = ActividadPipeline.objects.get()
        self.assertEqual((actividad.responsable_id, actividad.usuario_creacion_id, actividad.hecha), (self.colega.pk, self.yo.pk, False))
        malos = ({'tipo': 'bailar', 'vence_en': self.vence(hours=1)}, {'tipo': 'tarea', 'vence_en': 'mañana'},
                 {'tipo': 'tarea', 'vence_en': self.vence(hours=1), 'responsable': str(self.ajeno.pk)},
                 {'tipo': 'tarea', 'vence_en': self.vence(hours=1), 'titulo': 'x' * 201},
                 {'tipo': 'reunion', 'vence_en': self.vence(hours=1), 'turno': '999999'})
        for datos in malos:
            self.assertEqual(self.post(f'/whatsapp/actividades/{self.card.pk}/crear/', datos).status_code, 400, datos)
        self.assertEqual(ActividadPipeline.objects.count(), 1)
        self.assertEqual(self.post(f'/whatsapp/actividades/{actividad.pk}/hecha/').status_code, 200)
        actividad.refresh_from_db()
        self.assertTrue(actividad.hecha)
        self.assertEqual(actividad.hecha_por_id, self.yo.pk)
        otro = Client()
        otro.force_login(self.ajeno)
        self.assertEqual(self.post(f'/whatsapp/actividades/{actividad.pk}/hecha/', cliente=otro).status_code, 404)

    def test_semaforo_de_las_tarjetas_en_una_sola_consulta(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from whatsapp.models import ActividadPipeline, ConversacionEnPipeline
        otra_card = ConversacionEnPipeline.objects.create(conversacion=self.conv_ig, etapa=self.e1)
        ActividadPipeline.objects.create(card=self.card, tipo='llamar', vence_en=self.ahora + timedelta(days=2))
        ActividadPipeline.objects.create(card=self.card, tipo='tarea', vence_en=self.ahora - timedelta(days=1), hecha=True)
        ActividadPipeline.objects.create(card=self.card, tipo='escribir', vence_en=self.ahora + timedelta(hours=1))
        with CaptureQueriesContext(connection) as consultas:
            filas = {c.pk: c.proximo_paso for c in na.semaforo_de_cards(ConversacionEnPipeline.objects.filter(pk__in=[self.card.pk, otra_card.pk]))}
        self.assertEqual(len(consultas), 1)
        self.assertIsNone(filas[otra_card.pk])
        self.assertAlmostEqual(filas[self.card.pk].timestamp(), (self.ahora + timedelta(hours=1)).timestamp(), delta=1)
        self.assertEqual(na.semaforo(filas[otra_card.pk])[0], 'gris')

    def test_alta_en_el_pipeline_desde_cualquier_red_sin_duplicar(self):
        from whatsapp.models import ConversacionEnPipeline, HistorialEtapaPipeline
        self.assertEqual(self.post(f'/whatsapp/pipeline/alta/{self.conv_ig.pk}/').status_code, 200)
        card = ConversacionEnPipeline.objects.get(conversacion=self.conv_ig)
        self.assertEqual(card.etapa_id, self.e1.pk)
        self.assertEqual(HistorialEtapaPipeline.objects.filter(card=card).count(), 1)
        self.post(f'/whatsapp/pipeline/alta/{self.conv_ig.pk}/')
        self.assertEqual(ConversacionEnPipeline.objects.filter(conversacion=self.conv_ig).count(), 1)
        self.assertEqual(self.post(f'/whatsapp/pipeline/alta/{self.conv_ajena.pk}/').status_code, 404)

    def test_la_ficha_muestra_el_proximo_paso_con_texto_y_la_nota_entra_al_historial(self):
        from whatsapp import historial_contacto as hc
        from whatsapp.models import ActividadPipeline, NotaInterna
        html = self.client.get(f'/whatsapp/ficha-contacto/{self.conv.pk}/').json()['html']
        self.assertIn('Sin próximo paso', html)
        self.assertIn('fch-semaforo-rojo', html)
        ActividadPipeline.objects.create(card=self.card, tipo='llamar', titulo='Llamar a Ana', vence_en=self.ahora + timedelta(days=3), responsable=self.yo)
        html = self.client.get(f'/whatsapp/ficha-contacto/{self.conv.pk}/', {'fresca': '1'}).json()['html']
        for texto in ('A tiempo', 'Llamar a Ana', 'fch-semaforo-verde', 'Hecho'):
            self.assertIn(texto, html)
        NotaInterna.objects.create(conversacion=self.conv, contacto=self.c, texto='Pidió descuento', usuario_creacion=self.yo)
        eventos = hc.historial(self.c, self.yo)['eventos']
        self.assertIn('nota', {e['clase'] for e in eventos})
        sin_pipeline = self.client.get(f'/whatsapp/ficha-contacto/{self.conv_ig.pk}/').json()['html']
        self.assertIn('Añadir al pipeline', sin_pipeline)


    def test_la_nota_desde_el_redactor_devuelve_su_html_escapado_y_los_companeros(self):
        respuesta = self.post(f'/whatsapp/notas/{self.conv.pk}/', {'texto': 'Ojo <b>precio</b> @luis', 'menciones': str(self.colega.pk)}).json()
        self.assertIn('fch-nota-chat', respuesta['nota_html'])
        self.assertIn('&lt;b&gt;precio&lt;/b&gt;', respuesta['nota_html'])
        self.assertNotIn('<b>', respuesta['nota_html'])
        self.assertEqual({c['usuario'] for c in respuesta['companeros']}, {'yo', 'luis'})
        self.assertNotIn('nota_html', self.client.get(f'/whatsapp/notas/{self.conv.pk}/').json())

    def test_el_redactor_tiene_los_dos_modos_y_envia_la_nota_por_su_ruta(self):
        listado = leer('whatsapp/templates/whatsapp/conversaciones/listado.html')
        self.assertIn('data-fch-modo="mensaje"', listado)
        self.assertIn('data-fch-modo="nota"', listado)
        self.assertIn('window.fchModoNota && window.fchModoNota()', listado)
        self.assertLess(listado.index('window.fchModoNota && window.fchModoNota()'), listado.index("const texto = form.find('input[name=\"mensaje\"]')"))
        js = leer('static/js/whatsapp/ficha_contacto.js')
        self.assertIn("'/whatsapp/notas/' + conversacion + '/'", js)
        self.assertNotIn("'/whatsapp/conversaciones", js)

    def test_las_tarjetas_del_kanban_llevan_semaforo_con_texto(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ActividadPipeline, ConversacionEnPipeline
        jefe = Usuario.objects.create_user(username='jefe', password='x', is_staff=True, is_superuser=True)
        self.client.force_login(jefe)
        en_perfil_administrador(self.client)
        ganada = ConversacionEnPipeline.objects.create(conversacion=self.conv_ig, etapa=self.e2, usuario_creacion=self.yo)
        ActividadPipeline.objects.create(card=self.card, tipo='llamar', vence_en=self.ahora - timedelta(days=1))
        respuesta = self.client.get('/whatsapp/pipeline/')
        self.assertEqual(respuesta.status_code, 200)
        tarjetas = {c.pk: c for col in respuesta.context['columnas'] for c in col['cards']}
        self.assertEqual(tarjetas[self.card.pk].sem, ('rojo', 'Vencida'))
        self.assertIsNone(tarjetas[ganada.pk].sem)
        html = respuesta.content.decode()
        self.assertIn('pipe-semaforo-rojo', html)
        self.assertIn('Vencida', html)
        self.assertIn('Añadir oportunidad', html)
        ActividadPipeline.objects.all().delete()
        html = self.client.get('/whatsapp/pipeline/').content.decode()
        self.assertIn('Sin próximo paso', html)

    def test_buscar_conversaciones_para_una_oportunidad_respeta_el_alcance(self):
        respuesta = self.client.get('/whatsapp/pipeline/conversaciones/')
        nombres = {c['nombre']: c['red'] for c in respuesta.json()['conversaciones']}
        self.assertEqual(nombres, {'Diego': 'Instagram'})
        self.assertEqual(self.client.get('/whatsapp/pipeline/conversaciones/', {'q': 'dieg'}).json()['conversaciones'][0]['nombre'], 'Diego')
        self.assertEqual(self.client.get('/whatsapp/pipeline/conversaciones/', {'q': 'Ajeno'}).json()['conversaciones'], [])
        otro = Client()
        otro.force_login(self.sin_staff)
        self.assertEqual(otro.get('/whatsapp/pipeline/conversaciones/').status_code, 404)

    def test_el_kanban_ya_usa_los_botones_compartidos_y_el_redactor_los_carga(self):
        from core.funciones import RUTAS_SIN_BOTONES_FC
        self.assertNotIn('/whatsapp/pipeline/', RUTAS_SIN_BOTONES_FC)
        self.assertNotIn('/crm/pipeline/', RUTAS_SIN_BOTONES_FC)
        listado = leer('whatsapp/templates/whatsapp/conversaciones/listado.html')
        self.assertIn('class="fch-modo fc-botones"', listado)
        self.assertIn("var adjunto = porId('archivo');", leer('static/js/whatsapp/ficha_contacto.js'))
        self.assertIn('class="fch-menciones fc-botones d-none"', listado)

    def test_anadir_oportunidad_usa_la_accion_existente_y_la_plantilla_lo_ofrece_en_cada_columna(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConversacionEnPipeline
        jefe = Usuario.objects.create_user(username='jefe2', password='x', is_staff=True, is_superuser=True)
        self.client.force_login(jefe)
        en_perfil_administrador(self.client)
        respuesta = self.client.post('/whatsapp/pipeline/', {'action': 'agregar_card', 'conversacion_id': self.conv_ig.pk, 'etapa_id': self.e1.pk})
        self.assertFalse(respuesta.json()['error'])
        self.assertEqual(ConversacionEnPipeline.objects.filter(conversacion=self.conv_ig, etapa=self.e1).count(), 1)
        html = self.client.get('/whatsapp/pipeline/').content.decode()
        self.assertEqual(html.count('data-pipe-nueva='), 2)
        self.assertIn('pipeline_oportunidad.js?v1.3', html)


class ArchivosTest(SimpleTestCase):
    def test_reglas_de_la_casa_en_lo_nuevo(self):
        for ruta in ('whatsapp/templates/whatsapp/conversaciones/_notas_conversacion.html',
                     'whatsapp/templates/whatsapp/conversaciones/_ficha_contacto.html'):
            contenido = leer(ruta)
            for prohibido in ('{#', '<!--', 'style="', '<style', '|safe', 'btn-outline'):
                self.assertNotIn(prohibido, contenido, (ruta, prohibido))
        css = leer('static/css/whatsapp/ficha_contacto.css')
        self.assertNotIn('/*', css)
        self.assertNotIn('#00cdff', css.lower())
        js = leer('static/js/whatsapp/ficha_contacto.js')
        self.assertNotRegex(js, r'(^|[^:\'"])//|/\*')
        self.assertIn('X-CSRFToken', js)
        for ruta in ('static/js/whatsapp/pipeline_oportunidad.js', 'static/js/whatsapp/ficha_contacto.js'):
            self.assertNotRegex(leer(ruta), r'(^|[^:\'"])//|/\*')
        self.assertNotIn('innerHTML', leer('static/js/whatsapp/pipeline_oportunidad.js'))
        self.assertNotIn('btn-outline', leer('whatsapp/templates/whatsapp/pipeline/listado.html'))
