"""Lote 5 del Asistente IA, «Conocimiento con lagunas» (`.ai/docs/propuesta_asistente_ia.md` §18):

- Lagunas: respuestas del asistente que dicen que no tiene el dato y respuestas que un asesor marcó como incorrectas,
  con la pregunta del cliente, agrupadas por pregunta y con la respuesta del asesor como propuesta. Sin tabla nueva.
- Se ven solo las conversaciones que el usuario puede ver: en el perfil Normal, las de su organización.
- Responder: «Esto es lo que pasará» sin escribir nada; luego pregunta frecuente pendiente o texto de conocimiento, y
  la pregunta sale de la lista (traza `laguna_resuelta`). Descartar: traza `laguna_descartada`. Igual en QR y Meta.
- La pestaña muestra lo pendiente con números y pagina con la paginación del sistema.

SQLite en memoria:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_asistente_lagunas
"""
import os
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, TestCase  # noqa: E402
from django.utils import timezone  # noqa: E402

from crm import lagunas_asistente as lagunas  # noqa: E402
from seguridad import perfiles  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.test_quien_atiende_lote0 import RedisFalso  # noqa: E402

LISTA = '/crm/entrenamiento/'
PREGUNTA = '¿Hacen envíos a Quito?'
RESPUESTA_ASESOR = 'Sí, enviamos a Quito con Servientrega en 48 horas.'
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
        from crm.models import AgentesIA, PerfilNegocioIA
        cache.clear()
        self.addCleanup(cache.clear)
        for parche in (mock.patch.object(estado_compartido, '_conexion', return_value=RedisFalso()),
                       mock.patch('agents_ai.weaviate_rag.contar', return_value=0),
                       mock.patch('agents_ai.weaviate_rag.resumen_fuentes', return_value=[]),
                       mock.patch('crm.models.DetalleAgentesAI.reconstruir_conocimiento'),
                       mock.patch('agents_ai.indexador_conocimiento.reindexar_agente', return_value={'ok': True}),
                       mock.patch('crm.view_mientrenamiento.log')):
            parche.start()
            self.addCleanup(parche.stop)
        self.jefe = Usuario.objects.create(username='jefe_l5', first_name='Jefe', is_superuser=True, is_staff=True)
        self.ana = Usuario.objects.create(username='ana_l5', first_name='Ana', is_staff=True)
        self.otro = Usuario.objects.create(username='otro_l5', first_name='Otro', is_staff=True)
        perfil = PerfilNegocioIA.objects.create(usuario=self.jefe, nombre_empresa='Óptica Mirada')
        self.agente = AgentesIA.objects.create(perfil=perfil, nombre='Sofía', descripcion='Vender lentes')
        perfil_otro = PerfilNegocioIA.objects.create(usuario=self.otro, nombre_empresa='Otra')
        self.agente_otro = AgentesIA.objects.create(perfil=perfil_otro, nombre='Ajeno', descripcion='x')
        self.cuentas = {proveedor: self.cuenta(proveedor, self.jefe) for proveedor in ('baileys', 'meta')}
        self.ajena = self.cuenta('baileys', self.otro, sufijo='otro')
        self.momento = timezone.now() - timedelta(days=2)
        self.normal = cliente_http(self.jefe, perfiles.CLIENTE)
        self.admin = cliente_http(self.jefe, perfiles.ADMINISTRATIVO)

    def cuenta(self, proveedor, usuario, sufijo=''):
        from whatsapp.models import SesionWhatsApp
        return SesionWhatsApp.objects.create(
            nombre=f'Cuenta {proveedor} {sufijo}'.strip(), numero=f'59399{len(proveedor)}{len(sufijo)}0001',
            session_id=f'l5-{proveedor}-{sufijo}', proveedor=proveedor, usuario=usuario, estado='conectado',
            modo_bot='ia', agente_ia=self.agente)

    def conversacion(self, sesion, pregunta=PREGUNTA, respuesta='No tengo esa información.', asesor=None, n=0):
        from whatsapp.models import Contacto, ConversacionWhatsApp, MensajeWhatsApp
        numero = f'5939870{sesion.pk:03d}{n:02d}'
        contacto = Contacto.objects.create(sesion=sesion, from_number=numero, contacto_numero=numero)
        conv = ConversacionWhatsApp.objects.create(contacto=contacto, ai_activo=True)
        hora = self.momento + timedelta(minutes=n)
        pregunta_msg = MensajeWhatsApp.objects.create(conversacion=conv, remitente=numero, mensaje=pregunta,
                                                      fecha=hora)
        bot = MensajeWhatsApp.objects.create(conversacion=conv, remitente=sesion.numero, mensaje=respuesta,
                                             fecha=hora + timedelta(seconds=5), ia_generado=True)
        if asesor:
            MensajeWhatsApp.objects.create(conversacion=conv, remitente=sesion.numero, mensaje=asesor,
                                           fecha=hora + timedelta(minutes=1), agente=self.ana)
        return conv, pregunta_msg, bot

    def lagunas_http(self, cliente):
        respuesta = cliente.get(f'{LISTA}?action=procedimiento&id={self.agente.pk}')
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        return respuesta


class DeteccionTest(ConDatos):
    def test_reconoce_cuando_no_supo_y_no_cuando_responde(self):
        for texto in ('No tengo esa información.', 'Uy, ese dato no lo tengo a mano, ¿te ayudo con otra cosa?',
                      'Déjame, lo consulto y te aviso enseguida.', 'No cuento con esa información ahora.'):
            self.assertTrue(lagunas.parece_que_no_supo(texto), texto)
        for texto in ('Lamentablemente no contamos con milkshakes en el menú.', 'No se preocupe, llega mañana.',
                      'Sí, tenemos lentes con filtro azul desde 45 dólares.'):
            self.assertFalse(lagunas.parece_que_no_supo(texto), texto)

    def test_agrupa_la_misma_pregunta_de_qr_y_meta_con_la_respuesta_del_asesor(self):
        self.conversacion(self.cuentas['baileys'], asesor=RESPUESTA_ASESOR)
        self.conversacion(self.cuentas['meta'], pregunta='hacen envios a quito', n=1,
                          respuesta='Ese dato no lo tengo a mano.')
        self.conversacion(self.cuentas['meta'], pregunta='¿Tienen lentes de sol?', n=2,
                          respuesta='Sí, desde 30 dólares.')
        grupos = lagunas.lagunas_de(self.agente, self.jefe)
        self.assertEqual(len(grupos), 1)
        grupo = grupos[0]
        self.assertEqual((grupo['veces'], grupo['sugerencia'], grupo['de_quien']),
                         (2, RESPUESTA_ASESOR, 'respuesta del asesor'))
        self.assertEqual(grupo['cuentas'], ['Cuenta meta · WhatsApp API', 'Cuenta baileys · WhatsApp QR'])

    def test_una_respuesta_marcada_mal_por_un_asesor_es_laguna_con_su_correccion(self):
        from crm.models import FeedbackMensajeBot
        _conv, _pregunta, bot = self.conversacion(self.cuentas['meta'], pregunta='¿Atienden los domingos?',
                                                  respuesta='Sí, todos los días.')
        FeedbackMensajeBot.objects.create(mensaje=bot, es_correcto=False, correccion='Los domingos no atendemos.',
                                          pregunta_original='¿Atienden los domingos?', agente=self.agente)
        grupo = lagunas.lagunas_de(self.agente, self.jefe)[0]
        self.assertEqual((grupo['pregunta'], grupo['sugerencia'], grupo['de_quien']),
                         ('¿Atienden los domingos?', 'Los domingos no atendemos.', 'corrección del asesor'))


class ResponderTest(ConDatos):
    def setUp(self):
        super().setUp()
        _conv, self.pregunta_qr, self.bot_qr = self.conversacion(self.cuentas['baileys'], asesor=RESPUESTA_ASESOR)
        self.conv_meta, self.pregunta_meta, self.bot_meta = self.conversacion(self.cuentas['meta'], n=1)
        self.ids = f'{self.bot_qr.pk},{self.bot_meta.pk}'

    def pedir(self, accion, **datos):
        cuerpo = {'action': accion, 'agente': self.agente.pk, 'ids': self.ids, 'pregunta': PREGUNTA,
                  'respuesta': RESPUESTA_ASESOR, 'como': 'faq', **datos}
        return self.normal.post(LISTA, cuerpo).json()

    def test_que_pasara_no_escribe_nada(self):
        from crm.models import FaqAgente
        from whatsapp.models import TrazaMensajeIA
        r = self.pedir('laguna_previa')
        self.assertTrue(r['result'])
        self.assertIn(f'Se crea la pregunta frecuente «{PREGUNTA}» con tu respuesta, pendiente de aprobar.',
                      r['que_pasara'])
        self.assertIn('Esta pregunta sale de la lista (las 2 veces que el asistente no supo responderla).',
                      r['que_pasara'])
        self.assertEqual((FaqAgente.objects.count(), TrazaMensajeIA.objects.count()), (0, 0))
        r = self.pedir('laguna_previa', respuesta='  ')
        self.assertTrue(r[0]['error'])

    def test_responder_crea_la_pregunta_frecuente_pendiente_y_sale_de_la_lista(self):
        from crm.models import FaqAgente
        from whatsapp.models import TrazaMensajeIA
        r = self.pedir('laguna_guardar')
        self.assertFalse(r['error'])
        self.assertIn('pestana=conocimiento', r['to'])
        faq = FaqAgente.objects.get(agente=self.agente)
        self.assertEqual((faq.pregunta, faq.respuesta, faq.estado, faq.origen, faq.mensaje_origen_id,
                          faq.conversacion_origen_id),
                         (PREGUNTA, RESPUESTA_ASESOR, 'pendiente', 'conversacion', self.pregunta_meta.pk,
                          self.conv_meta.pk))
        self.assertEqual(set(TrazaMensajeIA.objects.filter(etapa='laguna_resuelta').values_list('mensaje_id',
                                                                                                flat=True)),
                         {self.bot_qr.pk, self.bot_meta.pk})
        self.assertEqual(lagunas.lagunas_de(self.agente, self.jefe), [])
        self.assertTrue(self.pedir('laguna_guardar')[0]['error'])

    def test_responder_en_un_texto_de_conocimiento(self):
        from crm.models import DetalleAgentesAI, FaqAgente
        texto = DetalleAgentesAI.objects.create(agente=self.agente, tipo=3, descripcion='Envíos y entregas')
        r = self.pedir('laguna_previa', como='fuente', fuente=texto.pk)
        self.assertIn(f'Se agrega «{PREGUNTA}» y tu respuesta al texto «Envíos y entregas».', r['que_pasara'])
        self.assertFalse(self.pedir('laguna_guardar', como='fuente', fuente=texto.pk)['error'])
        texto.refresh_from_db()
        self.assertTrue(texto.descripcion.endswith(f'Pregunta: {PREGUNTA}\nRespuesta: {RESPUESTA_ASESOR}'))
        self.assertFalse(FaqAgente.objects.exists())

    def test_responder_en_un_texto_nuevo(self):
        from crm.models import DetalleAgentesAI
        self.assertFalse(self.pedir('laguna_guardar', como='fuente', fuente='nueva')['error'])
        nuevo = DetalleAgentesAI.objects.get(agente=self.agente, tipo=3)
        self.assertTrue(nuevo.descripcion.startswith('Respuestas a preguntas de clientes'))

    def test_descartar_la_saca_sin_crear_nada(self):
        from crm.models import FaqAgente
        r = self.pedir('laguna_descartar')
        self.assertFalse(r[0]['error'])
        self.assertEqual(lagunas.lagunas_de(self.agente, self.jefe), [])
        self.assertFalse(FaqAgente.objects.exists())


class AlcanceTest(ConDatos):
    def test_el_normal_solo_ve_y_resuelve_las_de_su_organizacion(self):
        self.conversacion(self.cuentas['baileys'])
        _conv, _p, ajeno = self.conversacion(self.ajena, pregunta='¿Venden repuestos?', n=1)
        normal = self.lagunas_http(self.normal).content.decode()
        self.assertIn(PREGUNTA, normal)
        self.assertNotIn('¿Venden repuestos?', normal)
        self.assertIn('¿Venden repuestos?', self.lagunas_http(self.admin).content.decode())
        r = self.normal.post(LISTA, {'action': 'laguna_descartar', 'agente': self.agente.pk, 'ids': ajeno.pk}).json()
        self.assertTrue(r[0]['error'])
        r = self.normal.post(LISTA, {'action': 'laguna_descartar', 'agente': self.agente_otro.pk,
                                     'ids': ajeno.pk}).json()
        self.assertTrue(r[0]['error'])


class PantallaTest(ConDatos):
    def test_la_pestana_muestra_lo_pendiente_con_numeros_y_pagina(self):
        from crm.models import FaqAgente
        for n in range(12):
            self.conversacion(self.cuentas['baileys' if n % 2 else 'meta'], pregunta=f'¿Pregunta número {n}?', n=n)
        FaqAgente.objects.create(agente=self.agente, pregunta='a', respuesta='b', estado='pendiente')
        respuesta = self.lagunas_http(self.normal)
        html = respuesta.content.decode()
        for texto in ('Por revisar', '<strong>12</strong> preguntas que no supo responder',
                      '<strong>1</strong> pregunta frecuente por aprobar', 'Preguntas que no supo responder',
                      'title="Por revisar: preguntas sin responder y preguntas frecuentes por aprobar">13<',
                      'Esto es lo que pasará', 'pagina_lagunas=2'):
            self.assertIn(texto, html)
        self.assertEqual(html.count('data-laguna-responder'), 10)
        segunda = self.normal.get(f'{LISTA}?action=procedimiento&id={self.agente.pk}&pagina_lagunas=2')
        self.assertEqual(segunda.content.decode().count('data-laguna-responder'), 2)

    def test_sin_lagunas_lo_dice(self):
        html = self.lagunas_http(self.normal).content.decode()
        self.assertIn('No hay preguntas sin responder en los últimos 90 días.', html)
        self.assertIn('<strong>0</strong> preguntas que no supo responder', html)
