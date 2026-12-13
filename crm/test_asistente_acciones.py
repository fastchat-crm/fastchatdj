"""Lote 4 del Asistente IA, «Acciones» (`.ai/docs/propuesta_asistente_ia.md` §17):

- Acciones del asistente sin migración (`HerramientaAgente` con `funcion_codigo='accion:<tipo>'`): pasar a un humano,
  crear un lead, agendar, consultar y enviar a un sistema conectado. Las técnicas solo en el perfil Administrador.
- En «Probar» solo se simulan; en modo «Sugerir» las que escriben quedan como propuesta que el asesor aprueba o
  descarta en la bandeja; si no, se hacen de verdad. Igual con QR (Baileys) que con Meta.
- `pasar_a_humano` asigna solo si no hay asesor, pausa el bot y el menú; sin asesores no pausa.
- El editor: el perfil Normal no ve las herramientas HTTP ni datos técnicos.

SQLite en memoria; la IA, los envíos y el HTTP simulados:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_asistente_acciones
"""
import json
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

from crm import acciones_asistente as acciones  # noqa: E402
from crm import funciones_asistente as fa  # noqa: E402
from seguridad import perfiles  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp import funciones_atencion as atencion  # noqa: E402
from whatsapp.test_quien_atiende_lote0 import RedisFalso, Servicio  # noqa: E402

LISTA = '/crm/entrenamiento/'
BANDEJA = '/conversaciones/whatsapp/abiertas/'
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def cliente_http(usuario, perfil):
    cliente = Client()
    cliente.force_login(usuario)
    sesion = cliente.session
    sesion[perfiles.CLAVE_SESION] = perfil
    sesion.save()
    return cliente


class ConDatos(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from crm.models import AgentesIA, CredencialApiChatbot, EndpointApiChatbot, PerfilNegocioIA
        from whatsapp.models import Contacto, ConversacionWhatsApp, SesionWhatsApp
        cache.clear()
        self.addCleanup(cache.clear)
        self.servicio = Servicio()
        for parche in (mock.patch.object(estado_compartido, '_conexion', return_value=RedisFalso()),
                       mock.patch('whatsapp.services.get_whatsapp_service', return_value=self.servicio),
                       mock.patch('whatsapp.view_conversaciones.get_whatsapp_service', return_value=self.servicio),
                       mock.patch('crm.helpers_asignacion.notificar_agente_asignado'),
                       mock.patch('automatizacion.motor.disparar')):
            parche.start()
            self.addCleanup(parche.stop)
        self.jefe = Usuario.objects.create(username='jefe_l4', first_name='Jefe', is_superuser=True, is_staff=True)
        self.ana = Usuario.objects.create(username='ana_l4', first_name='Ana', is_staff=True)
        self.perfil = PerfilNegocioIA.objects.create(usuario=self.jefe, nombre_empresa='Óptica Mirada')
        self.agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Sofía', descripcion='Vender lentes')
        credencial = CredencialApiChatbot.objects.create(nombre='Token', tipo='bearer', usuario=self.jefe,
                                                         secretos={'token': 'secreto-123'})
        self.sistema = EndpointApiChatbot.objects.create(nombre='Pedidos', base_url='https://pedidos.mirada.test',
                                                         credencial=credencial, usuario=self.jefe)
        self.otro_sistema = EndpointApiChatbot.objects.create(nombre='Ajeno', base_url='https://otra.com',
                                                              usuario=self.ana)
        self.cuentas = {}
        self.convs = {}
        for proveedor in ('baileys', 'meta'):
            sesion = SesionWhatsApp.objects.create(nombre=f'Cuenta {proveedor}', numero=f'59399000{len(proveedor)}1',
                                                   session_id=f'l4-{proveedor}', proveedor=proveedor, usuario=self.jefe,
                                                   estado='conectado', modo_bot='ia', agente_ia=self.agente)
            numero = f'5939870001{len(proveedor)}@s.whatsapp.net'
            contacto = Contacto.objects.create(sesion=sesion, from_number=numero, contacto_numero=numero[:12])
            self.cuentas[proveedor] = sesion
            self.convs[proveedor] = ConversacionWhatsApp.objects.create(contacto=contacto, ai_activo=True)
        self.normal = cliente_http(self.jefe, perfiles.CLIENTE)
        self.admin = cliente_http(self.jefe, perfiles.ADMINISTRATIVO)

    def accion(self, tipo, es_admin=False, **datos):
        return acciones.guardar_accion(self.agente, {'tipo': tipo, **datos}, self.jefe, es_admin)

    def asesor(self, sesion):
        from whatsapp.models import PerfilSesionWhatsApp
        PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=self.ana, rol='asesor')


class GuardarAccionTest(ConDatos):
    def test_normal_agrega_las_sencillas(self):
        pasar = self.accion('pasar_a_humano', frases='asesor, reclamo')
        self.assertEqual((pasar.funcion_codigo, pasar.nombre, pasar.url, pasar.activo),
                         ('accion:pasar_a_humano', 'pasar_a_humano', '', True))
        self.assertIn('asesor, reclamo', pasar.descripcion)
        self.assertIn(acciones.NOTA_SUGERIR, acciones.que_pasara(pasar))
        with self.assertRaises(acciones.ErrorAccion):
            self.accion('pasar_a_humano')

    def test_normal_conecta_su_sistema_y_no_uno_ajeno_ni_de_la_plataforma(self):
        from crm.models import EndpointApiChatbot
        propio = self.accion('consultar_sistema', nombre='Mi pedido', sistema_id=self.sistema.pk,
                             campos='Número de pedido, cédula del cliente', ruta='/pedidos/{número de pedido}')
        self.assertEqual((propio.headers['sistema_id'], propio.headers['ruta'], propio.headers['campos'],
                          propio.headers['creada_en']),
                         (self.sistema.pk, '/pedidos/{numero_de_pedido}', ['numero_de_pedido', 'cedula_del_cliente'],
                          'normal'))
        self.assertIn('Le pide al cliente: Número de pedido, cédula del cliente.', acciones.que_pasara(propio))
        tarjeta = acciones.presentar(propio, False, self.jefe)
        self.assertEqual((tarjeta['editable'], tarjeta['ruta'], tarjeta['campos']),
                         (True, '/pedidos/{Número de pedido}', 'Número de pedido, cédula del cliente'))
        sin_ruta = self.accion('enviar_a_sistema', nombre='Registro', sistema_id=self.sistema.pk, campos='nombre')
        self.assertEqual((sin_ruta.headers['ruta'], sin_ruta.headers['metodo']), ('', 'POST'))
        with self.assertRaises(acciones.ErrorAccion):
            self.accion('consultar_sistema', nombre='Otro', sistema_id=self.sistema.pk, campos='nombre',
                        ruta='/pedidos/{código}')
        plataforma = EndpointApiChatbot.objects.create(nombre='Plataforma', base_url='https://plataforma.test')
        for sistema in (self.otro_sistema, plataforma):
            with self.subTest(sistema=sistema.nombre), self.assertRaises(acciones.ErrorAccion):
                self.accion('enviar_a_sistema', nombre=f'Envío {sistema.nombre}', sistema_id=sistema.pk,
                            campos='nombre')
        self.assertEqual([s.pk for s in acciones.sistemas_para_acciones(self.jefe, False)], [self.sistema.pk])
        self.assertEqual(acciones.tipos_disponibles(False), [(c, i['nombre']) for c, i in acciones.TIPOS.items()
                                                              if not i['tecnica']])
        de_plataforma = self.accion('consultar_sistema', es_admin=True, nombre='Tarifas', sistema_id=plataforma.pk)
        with self.assertRaises(acciones.ErrorAccion):
            self.accion('consultar_sistema', id=de_plataforma.pk, sistema_id=self.sistema.pk)

    def test_normal_edita_las_suyas_y_no_las_del_administrador(self):
        suya = self.accion('consultar_sistema', nombre='Pedido', sistema_id=self.sistema.pk, campos='número')
        editada = self.accion('consultar_sistema', id=suya.pk, nombre='Estado del pedido', sistema_id=self.sistema.pk,
                              campos='número, cédula', ruta='/pedidos/{número}')
        self.assertEqual((editada.pk, editada.nombre_amigable, editada.headers['ruta'], editada.headers['campos'],
                          editada.headers['creada_en']),
                         (suya.pk, 'Estado del pedido', '/pedidos/{numero}', ['numero', 'cedula'], 'normal'))
        with self.assertRaises(acciones.ErrorAccion):
            self.accion('enviar_a_sistema', id=suya.pk, sistema_id=self.sistema.pk, campos='x')
        del_admin = self.accion('consultar_sistema', es_admin=True, nombre='Stock', sistema_id=self.sistema.pk,
                                ruta='/stock/{codigo}', campos='codigo')
        self.assertEqual(del_admin.headers['creada_en'], 'administrador')
        self.assertFalse(acciones.presentar(del_admin, False, self.jefe)['editable'])
        self.assertEqual(acciones.presentar(del_admin, False, self.jefe)['ruta'], '')
        with self.assertRaises(acciones.ErrorAccion):
            self.accion('consultar_sistema', id=del_admin.pk, sistema_id=self.sistema.pk, campos='codigo')
        self.accion('consultar_sistema', es_admin=True, id=suya.pk, sistema_id=self.sistema.pk, campos='numero')
        suya.refresh_from_db()
        self.assertEqual(suya.headers['creada_en'], 'normal')

    def test_admin_conecta_un_sistema_propio_con_sus_datos(self):
        consulta = self.accion('consultar_sistema', es_admin=True, nombre='Estado del pedido',
                               sistema_id=self.sistema.pk, ruta='/pedidos/{numero}', campos='numero, cedula')
        self.assertEqual((consulta.nombre, consulta.headers['metodo'], consulta.headers['campos']),
                         ('consultar_sistema_estado_del_pedido', 'GET', ['numero', 'cedula']))
        self.assertEqual([p['nombre'] for p in consulta.parametros], ['numero', 'cedula'])
        self.assertNotIn(acciones.NOTA_SUGERIR, acciones.que_pasara(consulta))
        with self.assertRaises(acciones.ErrorAccion):
            self.accion('enviar_a_sistema', es_admin=True, nombre='x', sistema_id=self.sistema.pk, campos='¿?, 123')
        from crm.models import HerramientaAgente
        self.assertEqual(HerramientaAgente.objects.filter(agente=self.agente).count(), 1)

    def test_el_constructor_de_herramientas_lleva_a_la_accion_y_en_probar_simula(self):
        from agents_ai.herramientas.builder import build_tool_desde_herramienta
        herramienta = build_tool_desde_herramienta(self.accion('crear_lead'), conversacion=None)
        respuesta = herramienta.invoke({'interes': 'lentes de sol'})
        self.assertTrue(respuesta.startswith('SIMULACIÓN'))
        from whatsapp.models import ConversacionEnPipeline
        self.assertFalse(ConversacionEnPipeline.objects.exists())


class EjecutarTest(ConDatos):
    def test_pasar_a_humano_asigna_y_pausa_sin_asesores_no(self):
        from crm.models import EstadoFlujoChatbot
        accion = self.accion('pasar_a_humano')
        conv = self.convs['baileys']
        respuesta = acciones.ejecutar_accion(accion, {'motivo': 'quiere precio'}, conv)
        conv.refresh_from_db()
        self.assertIn('No hay asesores', respuesta)
        self.assertTrue(conv.ai_activo)
        self.asesor(self.cuentas['baileys'])
        EstadoFlujoChatbot.objects.create(conversacion=conv)
        respuesta = acciones.ejecutar_accion(accion, {'motivo': 'quiere precio'}, conv)
        conv.refresh_from_db()
        self.assertIn('Ana', respuesta)
        self.assertEqual((conv.asignado_a_id, conv.ai_activo), (self.ana.pk, False))
        self.assertTrue(EstadoFlujoChatbot.objects.get(conversacion=conv).en_handoff)
        atencion.devolver_al_bot(conv)
        conv.refresh_from_db()
        self.assertTrue(conv.ai_activo)
        self.assertFalse(EstadoFlujoChatbot.objects.get(conversacion=conv).en_handoff)

    def test_crear_lead_en_la_primera_etapa(self):
        from whatsapp.models import ConversacionEnPipeline, EtapaPipeline, PipelineVenta
        pipeline = PipelineVenta.objects.create(nombre='Ventas', es_default=True, usuario_creacion=self.jefe)
        EtapaPipeline.objects.create(pipeline=pipeline, nombre='Nuevo lead', orden=0)
        accion = self.accion('crear_lead')
        respuesta = acciones.ejecutar_accion(accion, {'interes': 'lentes'}, self.convs['meta'])
        self.assertIn('Nuevo lead', respuesta)
        self.assertEqual(ConversacionEnPipeline.objects.filter(conversacion=self.convs['meta']).count(), 1)
        self.assertIn('ya estaba', acciones.ejecutar_accion(accion, {}, self.convs['meta']))

    def test_consultar_un_sistema_propio_y_no_uno_ajeno(self):
        from crm.models import LogHerramientaAgente
        consulta = self.accion('consultar_sistema', es_admin=True, nombre='Pedido', sistema_id=self.sistema.pk,
                               ruta='/pedidos/{numero}', campos='numero')
        with mock.patch('crm.motor_flujo_chatbot.ejecutar_http', return_value=('ok', {'estado': 'enviado'}, 200, '')) \
                as http:
            respuesta = acciones.ejecutar_accion(consulta, {'numero': 'A 12'}, self.convs['baileys'])
        nodo = http.call_args.args[0]
        self.assertEqual((nodo.endpoint, nodo.config['path'], nodo.config['metodo']), (self.sistema, '/pedidos/A%2012', 'GET'))
        self.assertIn('enviado', respuesta)
        self.assertTrue(LogHerramientaAgente.objects.filter(herramienta=consulta, exito=True).exists())
        consulta.headers = {**consulta.headers, 'sistema_id': self.otro_sistema.pk}
        consulta.save()
        with mock.patch('crm.motor_flujo_chatbot.ejecutar_http') as http:
            self.assertIn('no está disponible', acciones.ejecutar_accion(consulta, {'numero': '1'}, self.convs['meta']))
        http.assert_not_called()

    def test_agendar_sin_agenda_lo_dice(self):
        self.assertIn('no tiene agenda',
                      acciones.ejecutar_accion(self.accion('agendar_cita'), {'servicio': 'Examen', 'fecha': '2026-12-20'},
                                               self.convs['baileys']))


class SugerirTest(ConDatos):
    def test_en_sugerir_queda_propuesta_en_qr_y_meta_y_el_asesor_la_aprueba(self):
        accion = self.accion('pasar_a_humano')
        for proveedor in ('baileys', 'meta'):
            with self.subTest(proveedor=proveedor):
                sesion, conv = self.cuentas[proveedor], self.convs[proveedor]
                fa.poner_sugerir(sesion, True)
                self.asesor(sesion)
                respuesta = acciones.ejecutar_accion(accion, {'motivo': 'reclamo'}, conv)
                conv.refresh_from_db()
                self.assertTrue(respuesta.startswith('PROPUESTA'))
                self.assertEqual((conv.asignado_a_id, conv.ai_activo), (None, True))
                propuestas = atencion.propuestas_pendientes(conv)
                self.assertEqual(len(propuestas), 1)
                self.assertIn('reclamo', propuestas[0]['texto'])
                with mock.patch('whatsapp.view_conversaciones.log'):
                    r = self.normal.post(BANDEJA, {'action': 'resolver-propuesta', 'id': conv.pk,
                                                   'propuesta': propuestas[0]['id'], 'aprobar': '1'}, **AJAX).json()
                self.assertFalse(r['error'])
                conv.refresh_from_db()
                self.assertEqual(conv.asignado_a_id, self.ana.pk)
                self.assertEqual(atencion.propuestas_pendientes(conv), [])

    def test_enviar_creada_en_el_normal_queda_como_propuesta(self):
        sesion, conv = self.cuentas['meta'], self.convs['meta']
        fa.poner_sugerir(sesion, True)
        envio = self.accion('enviar_a_sistema', nombre='Registro', sistema_id=self.sistema.pk,
                            campos='nombre completo')
        with mock.patch('crm.motor_flujo_chatbot.ejecutar_http') as http:
            respuesta = acciones.ejecutar_accion(envio, {'nombre_completo': 'Ana Torres'}, conv)
        http.assert_not_called()
        self.assertTrue(respuesta.startswith('PROPUESTA'))
        self.assertIn('Ana Torres', atencion.propuestas_pendientes(conv)[0]['texto'])
        with mock.patch('crm.motor_flujo_chatbot.ejecutar_http', return_value=('ok', {'id': 9}, 201, '')) as http:
            atencion.resolver_propuesta(conv, atencion.propuestas_pendientes(conv)[0]['id'], True)
        self.assertEqual(http.call_args.args[0].config['body'], {'nombre_completo': 'Ana Torres'})

    def test_descartar_no_hace_nada_y_consultar_si_corre(self):
        sesion, conv = self.cuentas['baileys'], self.convs['baileys']
        fa.poner_sugerir(sesion, True)
        self.asesor(sesion)
        acciones.ejecutar_accion(self.accion('pasar_a_humano'), {'motivo': 'x'}, conv)
        propuesta = atencion.propuestas_pendientes(conv)[0]
        self.assertEqual(atencion.resolver_propuesta(conv, propuesta['id'], False), 'Propuesta descartada.')
        conv.refresh_from_db()
        self.assertIsNone(conv.asignado_a_id)
        with self.assertRaises(ValueError):
            atencion.resolver_propuesta(conv, propuesta['id'], True)
        consulta = self.accion('consultar_sistema', es_admin=True, nombre='Pedido', sistema_id=self.sistema.pk,
                               campos='numero')
        with mock.patch('crm.motor_flujo_chatbot.ejecutar_http', return_value=('ok', {'ok': 1}, 200, '')) as http:
            self.assertTrue(acciones.ejecutar_accion(consulta, {'numero': '7'}, conv).startswith('OK'))
        http.assert_called_once()

    def test_la_bandeja_trae_las_propuestas(self):
        sesion, conv = self.cuentas['meta'], self.convs['meta']
        fa.poner_sugerir(sesion, True)
        acciones.ejecutar_accion(self.accion('crear_lead'), {'interes': 'armazones'}, conv)
        datos = self.normal.get(BANDEJA, {'action': 'borrador-asistente', 'pk': conv.pk}, **AJAX).json()
        self.assertEqual(len(datos['propuestas']), 1)
        self.assertIn('armazones', datos['propuestas'][0]['texto'])


class PantallaTest(ConDatos):
    def editor(self, cliente):
        respuesta = cliente.get(f'{LISTA}?action=procedimiento&id={self.agente.pk}')
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        return respuesta.content.decode()

    def test_el_normal_ve_acciones_sin_datos_tecnicos(self):
        from crm.models import HerramientaAgente
        self.accion('consultar_sistema', es_admin=True, nombre='Estado del pedido', sistema_id=self.sistema.pk,
                    ruta='/pedidos/{numero}', campos='numero')
        HerramientaAgente.objects.create(agente=self.agente, nombre='saldo', nombre_amigable='Saldo viejo',
                                         descripcion='x', url='https://interna.ejemplo.com/saldo')
        html = self.editor(self.normal)
        for texto in ('Lo que el asistente puede hacer', 'Estado del pedido', 'Esto es lo que pasará', 'Saldo viejo',
                      'Agregar acción', 'Pasar a un humano', 'href="/crm/endpoints_api/?criterio=Pedidos"',
                      'Configurar «Pedidos»', 'data-accion-estado="0"', 'value="consultar_sistema"',
                      'Sistemas conectados</a>'):
            self.assertIn(texto, html)
        for prohibido in ('/pedidos/{numero}', 'pedidos.mirada.test', 'interna.ejemplo.com', 'Herramientas HTTP (avanzado)',
                          'id="sim-chat"', 'secreto-123', 'id="probarDeVerdad"'):
            self.assertNotIn(prohibido, html)
        admin = self.editor(self.admin)
        for texto in ('Herramientas HTTP (avanzado)', 'value="consultar_sistema"', 'pedidos.mirada.test',
                      'id="accionRuta"', 'id="probarDeVerdad"'):
            self.assertIn(texto, admin)

    def test_el_normal_enciende_y_apaga_las_de_sistemas_y_enlaza_solo_su_sistema(self):
        from crm.models import EndpointApiChatbot
        propio = self.accion('consultar_sistema', nombre='Pedido', sistema_id=self.sistema.pk, campos='numero')
        del_admin = self.accion('consultar_sistema', es_admin=True, nombre='Stock', sistema_id=self.sistema.pk,
                                campos='codigo')
        self.assertEqual(acciones.enlace_del_sistema(propio, self.jefe),
                         {'nombre': 'Pedidos', 'url': '/crm/endpoints_api/?criterio=Pedidos'})
        plataforma = EndpointApiChatbot.objects.create(nombre='Plataforma', base_url='https://plataforma.test')
        de_plataforma = self.accion('enviar_a_sistema', es_admin=True, nombre='Registro', sistema_id=plataforma.pk,
                                    campos='nombre')
        self.assertIsNone(acciones.enlace_del_sistema(de_plataforma, self.jefe))
        self.assertIsNone(acciones.presentar(self.accion('crear_lead'), False, self.jefe)['sistema'])
        with mock.patch('crm.view_mientrenamiento.log'):
            r = self.normal.post(LISTA, {'action': 'accion_estado', 'agente': self.agente.pk, 'id': propio.pk,
                                         'activa': '0'}).json()
            self.assertFalse(r[0]['error'])
            for ajena in (de_plataforma, del_admin):
                r = self.normal.post(LISTA, {'action': 'accion_quitar', 'agente': self.agente.pk,
                                             'id': ajena.pk}).json()
                self.assertTrue(r[0]['error'])
            r = self.normal.post(LISTA, {'action': 'accion_estado', 'agente': self.agente.pk, 'id': del_admin.pk,
                                         'activa': '0'}).json()
            self.assertFalse(r[0]['error'])
            r = self.normal.post(LISTA, {'action': 'accion_quitar', 'agente': self.agente.pk, 'id': propio.pk}).json()
            self.assertFalse(r[0]['error'])
        propio.refresh_from_db()
        de_plataforma.refresh_from_db()
        del_admin.refresh_from_db()
        self.assertEqual((propio.activo, propio.status, de_plataforma.status, del_admin.status, del_admin.activo),
                         (False, False, True, True, False))
        self.assertFalse(acciones.presentar(de_plataforma, False, self.jefe)['editable'])

    def test_guardar_probar_apagar_y_quitar_desde_la_pantalla(self):
        from crm.models import HerramientaAgente
        with mock.patch('crm.view_mientrenamiento.log'):
            r = self.normal.post(LISTA, {'action': 'accion_guardar', 'agente': self.agente.pk,
                                         'tipo': 'pasar_a_humano', 'frases': 'asesor'}).json()
            self.assertFalse(r[0]['error'])
            accion = HerramientaAgente.objects.get(agente=self.agente, funcion_codigo='accion:pasar_a_humano')
            r = self.normal.post(LISTA, {'action': 'accion_guardar', 'agente': self.agente.pk,
                                         'tipo': 'consultar_sistema', 'sistema_id': self.otro_sistema.pk}).json()
            self.assertTrue(r[0]['error'])
            r = self.normal.post(LISTA, {'action': 'accion_guardar', 'agente': self.agente.pk, 'nombre': 'Pedido',
                                         'tipo': 'consultar_sistema', 'sistema_id': self.sistema.pk,
                                         'campos': 'numero'}).json()
            self.assertFalse(r[0]['error'])
            prueba = self.normal.post(LISTA, {'action': 'accion_probar', 'agente': self.agente.pk, 'id': accion.pk,
                                              'valores': json.dumps({'motivo': 'quiere precio'})}).json()
            self.assertEqual(prueba['que_pasaria'], ['Pasar la conversación a un asesor (motivo: quiere precio).'])
            r = self.normal.post(LISTA, {'action': 'accion_probar', 'agente': self.agente.pk, 'id': accion.pk,
                                         'de_verdad': '1'}).json()
            self.assertTrue(r[0]['error'])
            self.normal.post(LISTA, {'action': 'accion_estado', 'agente': self.agente.pk, 'id': accion.pk, 'activa': '0'})
            accion.refresh_from_db()
            self.assertFalse(accion.activo)
            self.normal.post(LISTA, {'action': 'accion_quitar', 'agente': self.agente.pk, 'id': accion.pk})
        accion.refresh_from_db()
        self.assertFalse(accion.status)

    def test_consultar_de_verdad_solo_desde_probar_y_confirmado(self):
        consulta = self.accion('consultar_sistema', es_admin=True, nombre='Pedido', sistema_id=self.sistema.pk,
                               campos='numero')
        with mock.patch('crm.motor_flujo_chatbot.ejecutar_http', return_value=('ok', {'estado': 'listo'}, 200, '')) \
                as http:
            sin = self.admin.post(LISTA, {'action': 'accion_probar', 'agente': self.agente.pk, 'id': consulta.pk,
                                          'valores': json.dumps({'numero': '5'})}).json()
            con = self.admin.post(LISTA, {'action': 'accion_probar', 'agente': self.agente.pk, 'id': consulta.pk,
                                          'valores': json.dumps({'numero': '5'}), 'de_verdad': '1'}).json()
            normal = self.normal.post(LISTA, {'action': 'accion_probar', 'agente': self.agente.pk, 'id': consulta.pk,
                                              'valores': json.dumps({'numero': '5'}), 'de_verdad': '1'}).json()
        self.assertTrue(normal[0]['error'])
        self.assertEqual((sin['de_verdad'], sin['resultado']), (False, ''))
        self.assertTrue(con['de_verdad'])
        self.assertIn('listo', con['resultado'])
        http.assert_called_once()
