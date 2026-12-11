"""Endpoints y credenciales de API por dueño (lote endpoints/perfil, 2026-12-06): aislamiento entre organizaciones
(listar, editar, borrar, fusionar, nodos, asignar a un paso, ejecutar en el motor y en las herramientas del agente),
secretos cifrados que nunca vuelven al navegador, comando de dueños, SSRF y menú. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_endpoints_api_dueno
"""
import io
import json
import os
import tempfile
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, RequestFactory, TestCase  # noqa: E402

from crm.test_constructor_generar import crear_cliente  # noqa: E402

_entorno = {}
URL = '/crm/endpoints_api/'
TOKEN_A = 'tok-secreto-de-a-1234567890-WXYZ'
TOKEN_B = 'tok-secreto-de-b-0987654321-QRST'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def _valor_crudo(pk):
    with connection.cursor() as cursor:
        cursor.execute('SELECT secretos FROM crm_credencialapichatbot WHERE id = %s', [pk])
        return cursor.fetchone()[0]


class _Base(TestCase):
    def setUp(self):
        from django.contrib.auth.models import Group
        from crm.models import CredencialApiChatbot, DepartamentoChatBot, EndpointApiChatbot, OpcionDepartamentoChatBot
        from seguridad.models import GroupModulo, Modulo
        cache.clear()
        self.a = crear_cliente('epa' + self._testMethodName[5:14])
        self.b = crear_cliente('epb' + self._testMethodName[5:14])
        modulo = Modulo.objects.create(url=URL, nombre='Conexiones con otros sistemas (API)')
        flujos = Modulo.objects.create(url='/crm/departamentos_chatbots/', nombre='Flujos de chatbot')
        grupo = Group.objects.create(name='Clientes ' + self._testMethodName[:40])
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(modulo, flujos)
        for usuario in (self.a.dueno, self.a.supervisor, self.b.dueno):
            usuario.groups.add(grupo)
        self.cred_a = CredencialApiChatbot.objects.create(nombre='Cred A', tipo='bearer', secretos={'token': TOKEN_A},
                                                          usuario=self.a.dueno)
        self.cred_b = CredencialApiChatbot.objects.create(nombre='Cred B', tipo='bearer', secretos={'token': TOKEN_B},
                                                          usuario=self.b.dueno)
        self.ep_a = EndpointApiChatbot.objects.create(nombre='ERP A', base_url='https://8.8.8.8', credencial=self.cred_a,
                                                      usuario=self.a.dueno)
        self.ep_b = EndpointApiChatbot.objects.create(nombre='ERP B', base_url='https://1.1.1.1', credencial=self.cred_b,
                                                      usuario=self.b.dueno)
        self.ep_plataforma = EndpointApiChatbot.objects.create(nombre='EpPlatZz', base_url='https://9.9.9.9')
        self.depto_a = DepartamentoChatBot.objects.create(nombre='Flujo A', usuario_creacion=self.a.dueno)
        self.a.sesion.departamentos.add(self.depto_a)
        self.depto_b = DepartamentoChatBot.objects.create(nombre='Flujo B', usuario_creacion=self.b.dueno)
        self.b.sesion.departamentos.add(self.depto_b)
        self.nodo_a = OpcionDepartamentoChatBot.objects.create(departamento=self.depto_a, nombre='Consulta A',
                                                               tipo_nodo='http', endpoint=self.ep_a)
        self.nodo_b = OpcionDepartamentoChatBot.objects.create(departamento=self.depto_b, nombre='Consulta B',
                                                               tipo_nodo='http', endpoint=self.ep_b)

    def cliente(self, usuario, perfil=None):
        from seguridad import perfiles
        cliente = Client()
        cliente.force_login(usuario)
        sesion = cliente.session
        sesion[perfiles.CLAVE_SESION] = perfil or perfiles.CLIENTE
        sesion.save()
        return cliente

    def post(self, usuario, perfil=None, **datos):
        return self.cliente(usuario, perfil).post(URL, datos, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def get_json(self, usuario, **datos):
        return self.cliente(usuario).get(URL, datos, HTTP_X_REQUESTED_WITH='XMLHttpRequest').json()


class AislamientoTest(_Base):
    def test_listado_solo_de_su_organizacion(self):
        html = self.cliente(self.a.supervisor).get(URL).content.decode()
        self.assertIn('ERP A', html)
        self.assertIn('Cred A', html)
        for ajeno in ('ERP B', 'Cred B', 'EpPlatZz'):
            self.assertNotIn(ajeno, html)

    def test_superusuario_ve_todo_solo_en_el_perfil_administrador(self):
        from autenticacion.models import Usuario
        from seguridad import perfiles
        jefe = Usuario.objects.create(username='jefe_ep', is_superuser=True, is_staff=True)
        html = self.cliente(jefe, perfiles.ADMINISTRATIVO).get(URL).content.decode()
        for nombre in ('ERP A', 'ERP B', 'EpPlatZz', 'Cred A', 'Cred B'):
            self.assertIn(nombre, html)
        html = self.cliente(jefe).get(URL).content.decode()
        for nombre in ('ERP A', 'ERP B', 'EpPlatZz', 'Cred A', 'Cred B'):
            self.assertNotIn(nombre, html)

    def test_ids_ajenos_son_no_encontrado(self):
        from crm.models import CredencialApiChatbot, EndpointApiChatbot
        for accion in ('change', 'nodos'):
            self.assertFalse(self.get_json(self.a.dueno, action=accion, id=self.ep_b.pk)['result'], accion)
        self.assertFalse(self.get_json(self.a.dueno, action='change', id=self.ep_plataforma.pk)['result'])
        for accion in ('credencial_change', 'endpoints_credencial'):
            self.assertFalse(self.get_json(self.a.dueno, action=accion, id=self.cred_b.pk)['result'], accion)
        r = self.post(self.a.dueno, action='change', pk=self.ep_b.pk, nombre='Robado', base_url='https://8.8.4.4',
                      timeout_seg=5).json()
        self.assertEqual(r[0]['message'], 'No encontrado.')
        self.post(self.a.dueno, action='delete', id=self.ep_b.pk, force='1')
        self.post(self.a.dueno, action='credencial_change', pk=self.cred_b.pk, nombre='X', tipo='none', secretos='{}')
        self.post(self.a.dueno, action='credencial_delete', id=self.cred_b.pk, force='1')
        ep_b, cred_b = EndpointApiChatbot.objects.get(pk=self.ep_b.pk), CredencialApiChatbot.objects.get(pk=self.cred_b.pk)
        self.assertEqual((ep_b.nombre, ep_b.status, cred_b.nombre, cred_b.status), ('ERP B', True, 'Cred B', True))
        self.assertEqual(cred_b.secretos, {'token': TOKEN_B})

    def test_alta_a_nombre_del_dueno_y_credencial_ajena_rechazada(self):
        from crm.models import EndpointApiChatbot
        r = self.post(self.a.supervisor, action='add', nombre='Nuevo', base_url='https://8.8.4.4', timeout_seg=5,
                      credencial=self.cred_b.pk).json()
        self.assertTrue(r[0]['error'])
        self.assertFalse(EndpointApiChatbot.objects.filter(nombre='Nuevo').exists())
        r = self.post(self.a.supervisor, action='add', nombre='Nuevo', base_url='https://8.8.4.4', timeout_seg=5,
                      credencial=self.cred_a.pk).json()
        self.assertFalse(r[0]['error'], r)
        nuevo = EndpointApiChatbot.objects.get(nombre='Nuevo')
        self.assertEqual((nuevo.usuario_id, nuevo.credencial_id), (self.a.dueno.pk, self.cred_a.pk))

    def test_credencial_de_plataforma_se_conserva_pero_no_viaja_a_otra_url(self):
        from crm.models import CredencialApiChatbot, EndpointApiChatbot
        plataforma = CredencialApiChatbot.objects.create(nombre='Cred plat', tipo='bearer', secretos={'token': 'p' * 20})
        EndpointApiChatbot.objects.filter(pk=self.ep_a.pk).update(credencial=plataforma)
        r = self.post(self.a.dueno, action='change', pk=self.ep_a.pk, nombre='ERP A2', base_url='https://8.8.8.8',
                      timeout_seg=5, credencial=plataforma.pk).json()
        self.assertFalse(r[0]['error'], r)
        self.assertEqual(EndpointApiChatbot.objects.get(pk=self.ep_a.pk).credencial_id, plataforma.pk)
        r = self.post(self.a.dueno, action='change', pk=self.ep_a.pk, nombre='ERP A2', base_url='https://8.8.4.4',
                      timeout_seg=5, credencial=plataforma.pk).json()
        self.assertTrue(r[0]['error'])
        self.assertEqual(EndpointApiChatbot.objects.get(pk=self.ep_a.pk).base_url, 'https://8.8.8.8')

    def test_nodos_y_endpoints_de_credencial_solo_propios(self):
        r = self.get_json(self.a.dueno, action='nodos', id=self.ep_a.pk)
        self.assertEqual([n['nombre'] for n in r['nodos']], ['Consulta A'])
        r = self.get_json(self.a.dueno, action='endpoints_credencial', id=self.cred_a.pk)
        self.assertEqual([e['nombre'] for e in r['endpoints']], ['ERP A'])

    def test_fusionar_solo_dentro_de_su_organizacion(self):
        from crm.models import CredencialApiChatbot, EndpointApiChatbot
        dup_a = EndpointApiChatbot.objects.create(nombre='ERP A', base_url='https://8.8.8.8', credencial=self.cred_a,
                                                  usuario=self.a.dueno)
        mismo_b = EndpointApiChatbot.objects.create(nombre='ERP A', base_url='https://8.8.8.8', credencial=self.cred_a,
                                                    usuario=self.b.dueno)
        cred_b2 = CredencialApiChatbot.objects.create(nombre='Cred A', tipo='bearer', secretos={'token': TOKEN_A},
                                                      usuario=self.b.dueno)
        r = self.post(self.a.dueno, action='fusionar_duplicados').json()
        self.assertEqual((r['cred_fusionadas'], r['ep_fusionados']), (0, 1))
        self.assertFalse(EndpointApiChatbot.objects.get(pk=dup_a.pk).status)
        self.assertTrue(EndpointApiChatbot.objects.get(pk=mismo_b.pk).status)
        self.assertTrue(CredencialApiChatbot.objects.get(pk=cred_b2.pk).status)

    def test_superusuario_no_fusiona_entre_organizaciones(self):
        from autenticacion.models import Usuario
        from crm.models import CredencialApiChatbot, EndpointApiChatbot
        jefe = Usuario.objects.create(username='jefe_fus', is_superuser=True, is_staff=True)
        otro = EndpointApiChatbot.objects.create(nombre='ERP A', base_url='https://8.8.8.8', credencial=self.cred_a,
                                                 usuario=self.b.dueno)
        cred = CredencialApiChatbot.objects.create(nombre='Cred A', tipo='bearer', secretos={'token': TOKEN_A},
                                                   usuario=self.b.dueno)
        from seguridad import perfiles
        r = self.post(jefe, perfiles.ADMINISTRATIVO, action='fusionar_duplicados').json()
        self.assertEqual((r['cred_fusionadas'], r['ep_fusionados']), (0, 0))
        self.assertTrue(EndpointApiChatbot.objects.get(pk=otro.pk).status)
        self.assertTrue(CredencialApiChatbot.objects.get(pk=cred.pk).status)


class AsignarAPasoTest(_Base):
    def peticion(self, usuario, **datos):
        peticion = RequestFactory().post('/crm/departamentos_chatbots/', datos)
        peticion.user = usuario
        return peticion

    def test_selector_y_guard_del_editor(self):
        from crm.models import OpcionDepartamentoChatBot
        from crm.permisos_departamento import acceso_denegado_departamento, endpoints_asignables
        OpcionDepartamentoChatBot.objects.create(departamento=self.depto_a, nombre='Plat', tipo_nodo='http',
                                                 endpoint=self.ep_plataforma)
        visibles = set(endpoints_asignables(self.a.supervisor).values_list('nombre', flat=True))
        self.assertEqual(visibles, {'ERP A', 'EpPlatZz'})
        self.assertEqual(set(endpoints_asignables(self.b.dueno).values_list('nombre', flat=True)), {'ERP B'})
        guardar = 'editar_opcion'
        self.assertTrue(acceso_denegado_departamento(
            self.peticion(self.a.dueno, id=self.nodo_a.pk, http_endpoint_id=self.ep_b.pk), guardar))
        self.assertFalse(acceso_denegado_departamento(
            self.peticion(self.a.dueno, id=self.nodo_a.pk, http_endpoint_id=self.ep_a.pk), guardar))
        self.assertFalse(acceso_denegado_departamento(
            self.peticion(self.a.dueno, id=self.nodo_a.pk, http_endpoint_id=self.ep_plataforma.pk), guardar))
        self.assertTrue(acceso_denegado_departamento(
            self.peticion(self.b.dueno, id=self.nodo_b.pk, http_endpoint_id=self.ep_plataforma.pk), guardar))

    def test_sincronizar_arbol_no_toma_endpoint_ajeno(self):
        from crm.permisos_departamento import endpoints_visibles_request
        with mock.patch('core.custom_middleware.get_current_request',
                        return_value=SimpleNamespace(user=self.a.dueno)):
            self.assertIsNone(endpoints_visibles_request().filter(pk=self.ep_b.pk).first())
            self.assertEqual(endpoints_visibles_request().filter(pk=self.ep_a.pk).first(), self.ep_a)


class MotorTest(_Base):
    def motor(self, sesion):
        from crm.motor_flujo_chatbot import MotorFlujo
        motor = MotorFlujo.__new__(MotorFlujo)
        motor.session = sesion
        return motor

    def respuesta(self):
        return SimpleNamespace(status_code=200, json=lambda: {'ok': 1}, text='')

    def test_endpoint_ajeno_no_se_llama(self):
        self.nodo_a.endpoint = self.ep_b
        with mock.patch('core.red_segura.peticion_segura', return_value=self.respuesta()) as llamada:
            resultado = self.motor(self.a.sesion)._llamar_http(self.nodo_a, {}, {})
        self.assertEqual(resultado, ('error', None, 0, 'Nodo http sin endpoint configurado'))
        llamada.assert_not_called()

    def test_propio_y_de_plataforma_si(self):
        with mock.patch('core.red_segura.peticion_segura', return_value=self.respuesta()) as llamada:
            self.assertEqual(self.motor(self.a.sesion)._llamar_http(self.nodo_a, {}, {})[0], 'ok')
            self.assertEqual(llamada.call_args.kwargs['headers']['Authorization'], f'Bearer {TOKEN_A}')
            self.nodo_a.endpoint = self.ep_plataforma
            self.assertEqual(self.motor(self.a.sesion)._llamar_http(self.nodo_a, {}, {})[0], 'ok')

    def test_funcion_recibe_none_con_endpoint_ajeno(self):
        self.nodo_a.endpoint = self.ep_b
        recibido = {}
        motor = self.motor(self.a.sesion)
        motor.conversation, motor.estado = None, SimpleNamespace(variables={})
        motor._llamar_funcion(lambda conv, variables, cfg, endpoint=None: recibido.update(ep=endpoint), self.nodo_a, {})
        self.assertIsNone(recibido['ep'])

    def test_herramienta_del_agente_no_usa_endpoint_ajeno(self):
        from agents_ai.herramientas import builder
        conversacion = SimpleNamespace(contacto=SimpleNamespace(sesion=self.a.sesion))
        herramienta = SimpleNamespace(funcion_codigo='prueba_ep', url='ERP B')
        recibido = {}

        def funcion(conv, variables, cfg, endpoint=None):
            recibido['ep'] = endpoint
            return {'etiqueta': 'ok', 'status': 200, 'body': {}}
        registradas = {'prueba_ep': {'callable': funcion, 'requiere_endpoint': True}}
        with mock.patch('crm.funciones_chatbot.FUNCIONES_REGISTRADAS', registradas), \
                mock.patch('crm.models.LogHerramientaAgente.objects.create'):
            texto = builder._ejecutar_funcion_interna(herramienta, {}, conversacion=conversacion)
        self.assertNotIn('ep', recibido)
        self.assertIn('endpoint_no_configurado', texto)
        herramienta.url = 'ERP A'
        with mock.patch('crm.funciones_chatbot.FUNCIONES_REGISTRADAS', registradas), \
                mock.patch('crm.models.LogHerramientaAgente.objects.create'):
            builder._ejecutar_funcion_interna(herramienta, {}, conversacion=conversacion)
        self.assertEqual(recibido['ep'], self.ep_a)


class SsrfTest(_Base):
    def test_llamadas_a_destinos_internos_se_bloquean(self):
        from crm.motor_flujo_chatbot import ejecutar_http
        from crm.models import EndpointApiChatbot
        for url in ('http://127.0.0.1:8000', 'http://169.254.169.254', 'http://10.0.0.5', 'http://[::1]',
                    'http://localhost', 'file:///etc/passwd'):
            ep = EndpointApiChatbot(nombre='x', base_url=url, usuario=self.a.dueno)
            with mock.patch('requests.sessions.Session.send') as envio:
                etiqueta, _body, status, error = ejecutar_http(SimpleNamespace(endpoint=ep, config={}), {})
            self.assertEqual((etiqueta, status), ('error', 0), url)
            envio.assert_not_called()

    def test_el_formulario_no_guarda_destinos_internos(self):
        from crm.forms import EndpointApiChatbotForm
        form = EndpointApiChatbotForm({'nombre': 'x', 'base_url': 'http://169.254.169.254', 'timeout_seg': 5})
        self.assertFalse(form.is_valid())
        self.assertIn('base_url', form.errors)


class CifradoTest(_Base):
    def test_en_la_base_va_cifrado_y_se_lee_en_claro(self):
        from crm.models import CredencialApiChatbot
        crudo = _valor_crudo(self.cred_a.pk)
        self.assertNotIn(TOKEN_A, crudo)
        self.assertTrue(json.loads(crudo).startswith('gAAAAA'))
        self.assertEqual(CredencialApiChatbot.objects.get(pk=self.cred_a.pk).secretos, {'token': TOKEN_A})

    def test_fila_vieja_en_claro_se_cifra_con_la_migracion_y_al_guardar(self):
        from importlib import import_module
        from django.apps import apps
        from crm.models import CredencialApiChatbot
        with connection.cursor() as cursor:
            cursor.execute('UPDATE crm_credencialapichatbot SET secretos = %s WHERE id = %s',
                           [json.dumps({'token': TOKEN_A}), self.cred_a.pk])
        self.assertIn(TOKEN_A, _valor_crudo(self.cred_a.pk))
        self.assertEqual(CredencialApiChatbot.objects.get(pk=self.cred_a.pk).secretos, {'token': TOKEN_A})
        migracion = import_module('crm.migrations.0083_endpoints_api_dueno')
        editor = SimpleNamespace(connection=connection)
        migracion.cifrar_secretos(apps, editor)
        migracion.cifrar_secretos(apps, editor)
        self.assertNotIn(TOKEN_A, _valor_crudo(self.cred_a.pk))
        self.assertEqual(CredencialApiChatbot.objects.get(pk=self.cred_a.pk).secretos, {'token': TOKEN_A})
        with connection.cursor() as cursor:
            cursor.execute('UPDATE crm_credencialapichatbot SET secretos = %s WHERE id = %s',
                           [json.dumps({'token': TOKEN_B}), self.cred_b.pk])
        cred = CredencialApiChatbot.objects.get(pk=self.cred_b.pk)
        cred.save()
        self.assertNotIn(TOKEN_B, _valor_crudo(self.cred_b.pk))

    def test_el_formulario_muestra_los_secretos_a_su_dueno_y_vacio_conserva(self):
        from crm.models import CredencialApiChatbot
        textos = [self.cliente(self.a.dueno).get(URL).content.decode(),
                  json.dumps(self.get_json(self.a.dueno, action='credencial_change', id=self.cred_a.pk), ensure_ascii=False),
                  json.dumps(self.get_json(self.a.dueno, action='endpoints_credencial', id=self.cred_a.pk), ensure_ascii=False),
                  json.dumps(self.get_json(self.a.dueno, action='change', id=self.ep_a.pk), ensure_ascii=False)]
        for texto in (textos[0], textos[2], textos[3]):
            self.assertNotIn(TOKEN_A, texto)
        self.assertIn(TOKEN_A, textos[1])
        self.assertIn('data-copiar-secretos', textos[1])
        self.assertNotIn(TOKEN_B, textos[1])
        self.assertIn('/static/js/crm/credencial_secretos.js?v1.0', textos[0])
        ajeno = json.dumps(self.get_json(self.a.dueno, action='credencial_change', id=self.cred_b.pk), ensure_ascii=False)
        self.assertNotIn(TOKEN_B, ajeno)
        r = self.post(self.a.dueno, action='credencial_change', pk=self.cred_a.pk, nombre='Cred A2', tipo='bearer',
                      secretos='').json()
        self.assertFalse(r[0]['error'], r)
        cred = CredencialApiChatbot.objects.get(pk=self.cred_a.pk)
        self.assertEqual((cred.nombre, cred.secretos), ('Cred A2', {'token': TOKEN_A}))
        self.post(self.a.dueno, action='credencial_change', pk=self.cred_a.pk, nombre='Cred A2', tipo='bearer',
                  secretos='{"token": "nuevo-token-largo-9999"}')
        self.assertEqual(CredencialApiChatbot.objects.get(pk=self.cred_a.pk).secretos, {'token': 'nuevo-token-largo-9999'})
        r = self.post(self.a.dueno, action='credencial_change', pk=self.cred_a.pk, nombre='Cred A2', tipo='bearer',
                      secretos='no es json').json()
        self.assertTrue(r[0]['error'])

    def test_alta_de_credencial_a_nombre_del_dueno(self):
        from crm.models import CredencialApiChatbot
        self.post(self.a.supervisor, action='credencial_add', nombre='Nueva', tipo='bearer', secretos='{"token": "abc12345"}')
        nueva = CredencialApiChatbot.objects.get(nombre='Nueva')
        self.assertEqual((nueva.usuario_id, nueva.secretos), (self.a.dueno.pk, {'token': 'abc12345'}))


class ComandoDuenosTest(_Base):
    def correr(self, *argumentos):
        salida = io.StringIO()
        call_command('asignar_duenos_endpoints', *argumentos, stdout=salida)
        return salida.getvalue()

    def setUp(self):
        super().setUp()
        from autenticacion.models import Usuario
        from crm.models import CredencialApiChatbot, DepartamentoChatBot, EndpointApiChatbot, OpcionDepartamentoChatBot
        EndpointApiChatbot.objects.update(usuario=None)
        CredencialApiChatbot.objects.update(usuario=None)
        jefe = Usuario.objects.create(username='jefe_cmd' + self._testMethodName[5:14], is_superuser=True, is_staff=True)
        self.compartido = EndpointApiChatbot.objects.create(nombre='Compartido', base_url='https://8.8.4.4',
                                                            credencial=self.cred_a)
        OpcionDepartamentoChatBot.objects.create(departamento=self.depto_a, nombre='c1', tipo_nodo='http',
                                                 endpoint=self.compartido)
        OpcionDepartamentoChatBot.objects.create(departamento=self.depto_b, nombre='c2', tipo_nodo='http',
                                                 endpoint=self.compartido)
        self.suelto_cliente = EndpointApiChatbot.objects.create(nombre='Suelto', base_url='https://8.8.4.4',
                                                                usuario_creacion=self.a.supervisor)
        self.suelto_jefe = EndpointApiChatbot.objects.create(nombre='Del jefe', base_url='https://8.8.4.4',
                                                             usuario_creacion=jefe)
        sin_sesion = DepartamentoChatBot.objects.create(nombre='Sin sesión', usuario_creacion=self.b.supervisor)
        self.por_creador = EndpointApiChatbot.objects.create(nombre='Por creador', base_url='https://8.8.4.4')
        OpcionDepartamentoChatBot.objects.create(departamento=sin_sesion, nombre='c3', tipo_nodo='http',
                                                 endpoint=self.por_creador)

    def duenos(self):
        from crm.models import CredencialApiChatbot, EndpointApiChatbot
        return (dict(EndpointApiChatbot.objects.values_list('nombre', 'usuario_id')),
                dict(CredencialApiChatbot.objects.values_list('nombre', 'usuario_id')))

    def test_vista_previa_no_escribe_y_lista_los_de_plataforma(self):
        antes = self.duenos()
        texto = self.correr()
        self.assertEqual(self.duenos(), antes)
        self.assertIn('Vista previa: no se escribió nada', texto)
        plataforma = texto.split('Quedan de plataforma', 1)[1]
        for nombre in ('"Compartido": usado en flujos de 2 organizaciones', '"Del jefe"', '"EpPlatZz"',
                       '"Cred A": sus endpoints son de 2 dueños distintos'):
            self.assertIn(nombre, plataforma)
        self.assertNotIn('"ERP A"', plataforma)

    def test_aplicar_asigna_y_es_idempotente(self):
        self.correr('--aplicar')
        endpoints, credenciales = self.duenos()
        a, b = self.a.dueno.pk, self.b.dueno.pk
        self.assertEqual(endpoints, {'ERP A': a, 'ERP B': b, 'EpPlatZz': None, 'Compartido': None, 'Suelto': a,
                                     'Del jefe': None, 'Por creador': b})
        self.assertEqual(credenciales, {'Cred A': None, 'Cred B': b})
        self.correr('--aplicar')
        self.assertEqual(self.duenos(), (endpoints, credenciales))


class MenuTest(TestCase):
    def test_en_asistente_ia_y_no_administrativa(self):
        from seguridad import etapas, perfiles
        self.assertEqual(etapas.seccion_de_url(URL, perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS), etapas.ASISTENTE_IA)
        self.assertNotIn(URL, perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS)
        self.assertEqual(etapas.NOMBRES_MENU[URL], 'Conexiones con otros sistemas (API)')
        from seguridad.management.commands.seed_modulos import seccion_de_semilla
        self.assertIsNone(seccion_de_semilla(URL))

    def test_script_mueve_y_da_a_los_roles_con_flujos(self):
        from django.contrib.auth.models import Group
        from scripts import mover_menu_endpoints_api as script
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        endpoints = Modulo.objects.create(url=URL, nombre='Endpoints API', orden=3)
        flujos = Modulo.objects.create(url='/crm/departamentos_chatbots/', nombre='Flujos de chatbot', orden=4)
        plataforma = ModuloGrupo.objects.create(nombre='Plataforma', icono='fa fa-server', prioridad=80)
        plataforma.modulos.add(endpoints)
        asistente = ModuloGrupo.objects.create(nombre='Asistente IA', icono='fa fa-robot', prioridad=60)
        asistente.modulos.add(flujos)
        con_flujos = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Con flujos'))[0]
        con_flujos.modulos.add(flujos)
        sin_flujos = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Sin flujos'))[0]
        directorio = tempfile.mkdtemp()
        with mock.patch.object(script, 'DIRECTORIO_RESPALDO', directorio), mock.patch.object(script, 'preparar_django'):
            salida = io.StringIO()
            with mock.patch('sys.stdout', salida):
                script.main([])
            self.assertEqual(list(endpoints.modulogrupo_set.all()), [plataforma])
            self.assertIn('Modo vista previa', salida.getvalue())
            with mock.patch('sys.stdout', io.StringIO()):
                script.main(['--aplicar'])
            endpoints.refresh_from_db()
            self.assertEqual(list(endpoints.modulogrupo_set.all()), [asistente])
            self.assertEqual((endpoints.nombre, endpoints.orden), ('Conexiones con otros sistemas (API)', 4))
            self.assertTrue(con_flujos.modulos.filter(pk=endpoints.pk).exists())
            self.assertFalse(sin_flujos.modulos.filter(pk=endpoints.pk).exists())
            salida = io.StringIO()
            with mock.patch('sys.stdout', salida):
                script.main(['--aplicar'])
            self.assertIn('Nada que hacer', salida.getvalue())
