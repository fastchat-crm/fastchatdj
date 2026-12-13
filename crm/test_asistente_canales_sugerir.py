"""Lote 3 del Asistente IA, «Canales y modo Sugerir» (`.ai/docs/propuesta_asistente_ia.md` §16):

- «Canales y horario» escribe en las cuentas: qué cuentas usan el asistente y con qué modo (Responder solo, Sugerir,
  Apagado), con «Esto es lo que pasará» antes de guardar y solo en las cuentas del usuario.
- Modo Sugerir: el asistente deja un borrador en la conversación y nada sale al cliente (ni saludo, ni menú, ni
  «escribiendo…»), igual con QR (Baileys) que con Meta. El asesor lo usa o lo descarta; al enviar desde la plataforma
  el bot no se pausa, y una respuesta desde el teléfono tampoco.
- Conexión de redes sociales muestra «Asistente: X · modo» o «Sin asistente».

SQLite en memoria, Redis falso, la IA y los envíos simulados:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_asistente_canales_sugerir
"""
import json
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402

from agents_ai.agente_consultor import ConsultaResultado  # noqa: E402
from crm import funciones_asistente as fa  # noqa: E402
from seguridad import perfiles  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp import funciones_atencion as atencion  # noqa: E402
from whatsapp import procesar_mensaje as pm  # noqa: E402
from whatsapp import webhook_baileys_view as baileys_mod  # noqa: E402
from whatsapp.test_quien_atiende_lote0 import RedisFalso, Servicio  # noqa: E402

LISTA = '/crm/entrenamiento/'
BANDEJA = '/conversaciones/whatsapp/abiertas/'
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
NUMERO = '593990000444@s.whatsapp.net'
RESPUESTA = 'Los lentes con filtro azul van desde 45 dólares.'
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def cuenta(modo_bot, agente_id=None, sugerir=False):
    return SimpleNamespace(pk=1, modo_bot=modo_bot, agente_ia_id=agente_id, sugerir=sugerir)


class DestinoTest(SimpleTestCase):
    """Qué queda en la cuenta: (agente, modo_bot, sugerir). El menú del chat de la cuenta nunca se pierde."""

    def destino(self, sesion, usa, modo):
        agente = SimpleNamespace(id=7)
        with mock.patch.object(fa, 'es_sugerir', side_effect=lambda s: s.sugerir):
            return fa._destino(sesion, agente, usa, modo)

    def test_encender_respeta_el_menu_de_la_cuenta(self):
        self.assertEqual(self.destino(cuenta('ninguno'), True, fa.MODO_SOLO), (7, 'ia', False))
        self.assertEqual(self.destino(cuenta('tradicional'), True, fa.MODO_SUGERIR), (7, 'hibrido', True))
        self.assertEqual(self.destino(cuenta('hibrido', 7, True), True, fa.MODO_SOLO), (7, 'hibrido', False))

    def test_apagar_deja_el_menu_si_lo_habia(self):
        self.assertEqual(self.destino(cuenta('ia', 7), True, fa.MODO_CUENTA_APAGADO), (7, 'ninguno', False))
        self.assertEqual(self.destino(cuenta('hibrido', 7), True, fa.MODO_CUENTA_APAGADO), (7, 'tradicional', False))

    def test_quitar_la_cuenta_y_no_tocar_la_de_otro_asistente(self):
        self.assertEqual(self.destino(cuenta('ia', 7, True), False, fa.MODO_SUGERIR), (None, 'ninguno', False))
        self.assertEqual(self.destino(cuenta('ia', 3, True), False, fa.MODO_SOLO), (3, 'ia', True))


class ConDatos(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA
        from whatsapp.models import SesionWhatsApp
        cache.clear()
        self.addCleanup(cache.clear)
        self.redis = RedisFalso()
        self.servicio = Servicio()
        for parche in (mock.patch.object(estado_compartido, '_conexion', return_value=self.redis),
                       mock.patch('whatsapp.services.get_whatsapp_service', return_value=self.servicio),
                       mock.patch.object(pm, 'get_whatsapp_service', return_value=self.servicio),
                       mock.patch('whatsapp.view_conversaciones.get_whatsapp_service', return_value=self.servicio),
                       mock.patch('crm.helpers_asignacion.notificar_agente_asignado'),
                       mock.patch('automatizacion.motor.disparar')):
            parche.start()
            self.addCleanup(parche.stop)
        self.jefe = Usuario.objects.create(username='jefe_l3', first_name='Jefe', is_superuser=True, is_staff=True)
        self.otro = Usuario.objects.create(username='otro_l3', is_staff=True)
        self.perfil = PerfilNegocioIA.objects.create(usuario=self.jefe, nombre_empresa='Óptica Mirada')
        self.sofia = AgentesIA.objects.create(perfil=self.perfil, nombre='Sofía', descripcion='Vender lentes')
        self.soporte = AgentesIA.objects.create(perfil=self.perfil, nombre='Soporte', descripcion='Garantías')
        self.clave = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-prueba', alias='k', proveedor=3,
                                             estado=True)
        crear = SesionWhatsApp.objects.create
        self.qr = crear(nombre='QR Ventas', numero='593990000101', session_id='l3-qr', proveedor='baileys',
                        usuario=self.jefe, estado='conectado', modo_bot='tradicional', mensaje_bienvenida='¡Hola!')
        self.meta = crear(nombre='Meta Ventas', numero='593990000102', session_id='l3-meta', proveedor='meta',
                          usuario=self.jefe, estado='conectado', modo_bot='ia', agente_ia=self.soporte)
        self.ajena = crear(nombre='Cuenta ajena', numero='593990000103', session_id='l3-ajena', proveedor='baileys',
                           usuario=self.otro, estado='conectado', modo_bot='ninguno')
        self.normal = Client()
        self.normal.force_login(self.jefe)
        sesion_http = self.normal.session
        sesion_http[perfiles.CLAVE_SESION] = perfiles.CLIENTE
        sesion_http.save()

    def post(self, action, pedidos, agente=None):
        return self.normal.post(LISTA, {'action': action, 'id': (agente or self.sofia).pk,
                                        'canales': json.dumps(pedidos)})

    def refrescar(self):
        for sesion in (self.qr, self.meta, self.ajena):
            sesion.refresh_from_db()


class CanalesTest(ConDatos):
    def test_la_vista_previa_no_escribe_y_cuenta_lo_que_pasara(self):
        r = self.post('canales_previa', {str(self.qr.pk): {'usa': True, 'modo': 'sugerir'},
                                         str(self.meta.pk): {'usa': True, 'modo': 'solo'}}).json()
        self.assertEqual(r['cambios'], 2)
        texto = ' '.join(r['que_pasara'])
        self.assertIn('«QR Ventas» empieza a usar «Sofía».', texto)
        self.assertIn('el asesor lo revisa y lo envía', texto)
        self.assertIn('el menú del chat sigue atendiendo primero', texto)
        self.assertIn('«Meta Ventas» deja de usar «Soporte» y pasa a usar «Sofía».', texto)
        self.refrescar()
        self.assertEqual((self.qr.agente_ia_id, self.qr.modo_bot, fa.es_sugerir(self.qr)), (None, 'tradicional', False))
        self.assertEqual(self.meta.agente_ia_id, self.soporte.pk)

    def test_guardar_escribe_en_las_cuentas_y_se_ve_en_conexiones(self):
        with mock.patch('crm.view_mientrenamiento.log'):
            r = self.post('canales_guardar', {str(self.qr.pk): {'usa': True, 'modo': 'sugerir'},
                                              str(self.meta.pk): {'usa': True, 'modo': 'solo'},
                                              str(self.ajena.pk): {'usa': True, 'modo': 'solo'}}).json()
        self.assertFalse(r[0]['error'])
        self.refrescar()
        self.assertEqual((self.qr.agente_ia_id, self.qr.modo_bot, fa.es_sugerir(self.qr)), (self.sofia.pk, 'hibrido', True))
        self.assertEqual((self.meta.agente_ia_id, self.meta.modo_bot, fa.es_sugerir(self.meta)), (self.sofia.pk, 'ia', False))
        self.assertEqual((self.ajena.agente_ia_id, self.ajena.modo_bot), (None, 'ninguno'))
        self.assertEqual((self.qr.modo_del_asistente(), self.meta.modo_del_asistente()), ('Sugerir', 'Responder solo'))
        resumen = fa.canales_y_modo(self.sofia.sesionwhatsapp_set.filter(status=True))
        self.assertEqual(resumen['modo'], 'Piloto automático')
        self.assertTrue(self.post('canales_previa', {str(self.qr.pk): {'usa': True, 'modo': 'sugerir'}}).json()['cambios'] == 0)

    def test_apagar_y_quitar(self):
        with mock.patch('crm.view_mientrenamiento.log'):
            self.post('canales_guardar', {str(self.qr.pk): {'usa': True, 'modo': 'sugerir'}})
            self.post('canales_guardar', {str(self.qr.pk): {'usa': True, 'modo': 'apagado'}})
        self.refrescar()
        self.assertEqual((self.qr.modo_bot, fa.es_sugerir(self.qr), self.qr.modo_del_asistente()),
                         ('tradicional', False, 'Apagado'))
        with mock.patch('crm.view_mientrenamiento.log'):
            self.post('canales_guardar', {str(self.qr.pk): {'usa': False, 'modo': 'solo'}})
        self.refrescar()
        self.assertIsNone(self.qr.agente_ia_id)

    def test_el_editor_lista_las_cuentas_con_su_modo(self):
        html = self.normal.get(f'{LISTA}?action=procedimiento&id={self.soporte.pk}').content.decode()
        for texto in ('id="iaCanales"', 'QR Ventas', 'Meta Ventas', 'Responder solo', 'Sugerir', 'Apagado',
                      'Esto es lo que pasará', 'WhatsApp QR', 'WhatsApp API'):
            self.assertIn(texto, html)
        self.assertNotIn('Cuenta ajena', html)

    def test_conexiones_muestra_el_asistente_o_el_aviso(self):
        from whatsapp.models import SesionWhatsApp
        plantilla = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                      'whatsapp/templates/whatsapp/sesiones/_card.html'), encoding='utf-8').read()
        self.assertIn('{{ sesion.modo_del_asistente }}', plantilla)
        self.assertIn('Sin asistente: no responde', plantilla)
        sin = SesionWhatsApp(pk=999, modo_bot='ia')
        self.assertEqual(sin.modo_del_asistente(), 'Responder solo')


class SugerirTest(ConDatos):
    def setUp(self):
        super().setUp()
        for sesion in (self.qr, self.meta):
            sesion.agente_ia = self.sofia
            sesion.modo_bot = 'ia'
            sesion.save(update_fields=['agente_ia', 'modo_bot'])
            fa.poner_sugerir(sesion, True)
        self.sofia.apikey.add(self.clave)
        consultor = mock.Mock()
        consultor.return_value.consultar.return_value = ConsultaResultado(RESPUESTA, tokens_entrada=10,
                                                                          tokens_salida=5, tokens_total=15)
        consultor.return_value.model_name = 'falso'
        for parche in (mock.patch('crm.topes_ia.tiene_claves', return_value=True),
                       mock.patch('crm.ia_disponible.permitir_mensajes', return_value=(None, None)),
                       mock.patch('crm.topes_ia.claves_o_corte',
                                  return_value=([self.clave], SimpleNamespace(cortar=False))),
                       mock.patch('agents_ai.agente_consultor.AgenteConsultor', consultor)):
            parche.start()
            self.addCleanup(parche.stop)

    def entrante(self, sesion, texto='¿Precio de lentes?', mid='in-1'):
        from whatsapp.models import SesionWhatsApp
        evento = {'id': mid, 'from': NUMERO, 'pushName': 'Cliente', 'message': {'conversation': texto}}
        pm.process_incoming_message(SesionWhatsApp.objects.get(pk=sesion.pk), evento, mock.Mock())
        from whatsapp.models import ConversacionWhatsApp
        return ConversacionWhatsApp.objects.filter(contacto__sesion=sesion).latest('id')

    def test_en_qr_y_en_meta_nada_sale_y_queda_el_borrador(self):
        from whatsapp.models import MensajeWhatsApp
        for sesion in (self.qr, self.meta):
            with self.subTest(proveedor=sesion.proveedor):
                self.servicio.textos = []
                conv = self.entrante(sesion, mid=f'in-{sesion.proveedor}')
                self.assertEqual(self.servicio.textos, [])
                self.assertEqual(atencion.borrador_asistente(conv), RESPUESTA)
                self.assertFalse(MensajeWhatsApp.objects.filter(conversacion=conv, ia_generado=True).exists())
                conv.refresh_from_db()
                self.assertTrue(conv.ai_activo)

    def test_el_asesor_envia_desde_la_bandeja_y_el_bot_no_se_pausa(self):
        conv = self.entrante(self.qr)
        respuesta = self.normal.post(BANDEJA, {'action': 'send', 'pk': conv.pk, 'mensaje': RESPUESTA}, **AJAX)
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        conv.refresh_from_db()
        self.assertTrue(conv.ai_activo)
        self.assertEqual(atencion.borrador_asistente(conv), '')
        self.assertEqual(self.servicio.textos, [RESPUESTA])

    def test_descartar_y_respuesta_desde_el_telefono(self):
        conv = self.entrante(self.qr)
        r = self.normal.post(BANDEJA, {'action': 'descartar-borrador', 'id': conv.pk}, **AJAX)
        self.assertFalse(r.json()['error'])
        self.assertEqual(atencion.borrador_asistente(conv), '')
        conv = self.entrante(self.qr, texto='¿Y armazones?', mid='in-2')
        self.assertEqual(self.normal.get(BANDEJA, {'action': 'borrador-asistente', 'pk': conv.pk}, **AJAX).json(),
                         {'result': True, 'texto': RESPUESTA, 'propuestas': []})
        canal = mock.Mock(group_send=mock.AsyncMock())
        baileys_mod.process_sent_message(self.qr, {'id': 'TEL-9', 'from': NUMERO, 'fromMe': True,
                                                   'message': {'conversation': 'Te llamo'}, 'origen': 'telefono'}, canal)
        conv.refresh_from_db()
        self.assertTrue(conv.ai_activo)
        self.assertEqual(atencion.borrador_asistente(conv), '')

    def test_sin_sugerir_el_asistente_responde_solo(self):
        fa.poner_sugerir(self.meta, False)
        conv = self.entrante(self.meta)
        self.assertEqual(self.servicio.textos[-1], RESPUESTA)
        self.assertEqual(atencion.borrador_asistente(conv), '')


class ServicioEnBorradorTest(SimpleTestCase):
    def test_no_envia_nada_y_delega_lo_demas(self):
        real = mock.Mock()
        servicio = atencion.EnvioEnBorrador(real)
        self.assertTrue(servicio.send_text_message('s', 'n', 'hola')['borrador'])
        servicio.send_presence_update('s', 'n')
        servicio.sync_transcribe_audio('audio')
        real.send_text_message.assert_not_called()
        real.send_presence_update.assert_not_called()
        real.sync_transcribe_audio.assert_called_once_with('audio')

    def test_la_bandeja_tiene_la_sugerencia_junto_al_redactor(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        plantilla = open(os.path.join(raiz, 'whatsapp/templates/whatsapp/conversaciones/listado.html'),
                         encoding='utf-8').read()
        self.assertLess(plantilla.index('id="sugerencia-asistente"'), plantilla.index('id="footer-mensaje-input"'))
        self.assertIn("window.sugerenciaAsistente.mostrar(response.conversacion_id, response.borrador_asistente || '', "
                      "response.propuestas_asistente || [])",
                      plantilla)
        self.assertIn('/static/js/whatsapp/sugerencia_asistente.js', plantilla)
