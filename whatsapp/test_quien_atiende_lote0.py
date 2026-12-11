"""Lote 0 de Asistente IA (limpieza del motor) y paridad WhatsApp QR (Baileys) con WhatsApp Meta.

- Saludo después de decidir quién atiende: con `modo_bot='ninguno'` no sale; con el bot pausado no sale nada.
- Menú viejo de departamentos (`estado_mensaje`) retirado: en modo 'ia' con el bot pausado ya no contesta.
- Grupos (solo llegan por QR): el mensaje queda en la bandeja y el bot no contesta.
- El mismo menú del chat funciona igual por QR (texto numerado, títulos completos) y por Meta (botones).

SQLite en memoria, Redis falso y envíos simulados (ni Node ni Graph):

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_quien_atiende_lote0
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import motor_flujo_chatbot as motor_mod  # noqa: E402
from crm.models import ConexionNodoChatbot, DepartamentoChatBot, OpcionDepartamentoChatBot  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp import procesar_mensaje as pm  # noqa: E402
from whatsapp.models import (Contacto, ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp,  # noqa: E402
                             TrazaMensajeIA)
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

NUMERO = '593990000555@s.whatsapp.net'
GRUPO = '120363000000000000@g.us'
SALUDO = 'Hola, gracias por escribir a Óptica Mirada.'
MENU = '¿En qué te ayudamos?'
OPCION_1 = 'Información de matrículas 2026'
OPCION_2 = 'Hablar con un asesor de ventas'
RESPUESTA_2 = 'Te comunico con ventas.'


class RedisFalso:
    def __init__(self):
        self.datos = {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None, nx=False):
        if nx and clave in self.datos:
            return None
        self.datos[clave] = valor
        return True

    def delete(self, *claves):
        for clave in claves:
            self.datos.pop(clave, None)

    def eval(self, script, n, clave, valor):
        if self.datos.get(clave) == valor:
            self.datos.pop(clave)
            return 1
        return 0

    def __getattr__(self, nombre):
        return lambda *a, **k: None


class Servicio:
    """Servicio de envío falso: registra textos y menús interactivos; nada sale."""

    def __init__(self):
        self.textos = []
        self.botones = []

    def send_text_message(self, session_id, to, texto, *args, **kwargs):
        self.textos.append(texto)
        return {'success': True, 'message_id': f'out-{len(self.textos)}'}

    def send_interactive_buttons(self, session_id, to, cuerpo, botones, **kwargs):
        self.botones.append((cuerpo, [b['title'] for b in botones]))
        return {'success': True, 'message_id': f'btn-{len(self.botones)}'}

    def __getattr__(self, nombre):
        return lambda *a, **k: {'success': True}


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create_user(username='dueno_qa0', password='x', is_staff=True)
        cls.depto = DepartamentoChatBot.objects.create(nombre='Atención', palabras_clave='')
        crear = OpcionDepartamentoChatBot.objects.create
        cls.menu = crear(departamento=cls.depto, nombre='Menú principal', tipo_nodo='menu', es_inicio=True,
                         respuesta=MENU, config={'mensaje': MENU, 'opciones': [
                             {'etiqueta': OPCION_1, 'valor': 'matriculas', 'salida': 'a'},
                             {'etiqueta': OPCION_2, 'valor': 'ventas', 'salida': 'b'},
                         ]})
        cls.nodo_a = crear(departamento=cls.depto, nombre='Matrículas', tipo_nodo='fin',
                           respuesta='Las matrículas abren en enero.')
        cls.nodo_b = crear(departamento=cls.depto, nombre='Ventas', tipo_nodo='fin', respuesta=RESPUESTA_2)
        ConexionNodoChatbot.objects.create(nodo_origen=cls.menu, nodo_destino=cls.nodo_a, etiqueta='a')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.menu, nodo_destino=cls.nodo_b, etiqueta='b')
        cls.qr = cls.sesion('baileys', 'uuid-qa0-qr', '593990000001')
        cls.meta = cls.sesion('meta', 'uuid-qa0-meta', '593990000002')

    @classmethod
    def sesion(cls, proveedor, session_id, numero):
        sesion = SesionWhatsApp.objects.create(nombre=f'Cuenta {proveedor}', numero=numero, session_id=session_id,
                                               proveedor=proveedor, usuario=cls.dueno, estado='conectado',
                                               modo_bot='tradicional', mensaje_bienvenida=SALUDO)
        sesion.departamentos.add(cls.depto)
        SesionWhatsApp.objects.filter(pk=sesion.pk).update(departamento_default=cls.depto)
        return sesion

    def setUp(self):
        self.servicio = Servicio()
        self.redis = RedisFalso()
        for parche in (mock.patch.object(estado_compartido, '_conexion', return_value=self.redis),
                       mock.patch('whatsapp.services.get_whatsapp_service', return_value=self.servicio),
                       mock.patch.object(pm, 'get_whatsapp_service', return_value=self.servicio),
                       mock.patch('crm.helpers_asignacion.notificar_agente_asignado'),
                       mock.patch('crm.helpers_correo_flujo.send_html_mail'),
                       mock.patch('automatizacion.motor.disparar'),
                       mock.patch.object(motor_mod._time, 'sleep')):
            parche.start()
            self.addCleanup(parche.stop)

    def ajustar(self, sesion, **campos):
        SesionWhatsApp.objects.filter(pk=sesion.pk).update(**campos)

    def conversacion_pausada(self, sesion, numero=NUMERO):
        contacto = Contacto.objects.create(sesion=sesion, from_number=numero, contacto_numero=numero.split('@')[0])
        return ConversacionWhatsApp.objects.create(contacto=contacto, ai_activo=False)

    def entrante(self, sesion, mid, texto='hola', numero=NUMERO, mensaje=None):
        """Mensaje completo por el webhook (`process_incoming_message`, formato interno común)."""
        sesion = SesionWhatsApp.objects.get(pk=sesion.pk)
        # Sin 'timestamp': con uno entero el webhook arma una fecha con zona, que SQLite rechaza con USE_TZ=False.
        evento = {'id': mid, 'from': numero, 'pushName': 'Cliente', 'message': mensaje or {'conversation': texto}}
        return pm.process_incoming_message(sesion, evento, mock.Mock())

    def conversacion_de(self, sesion, numero=NUMERO):
        return ConversacionWhatsApp.objects.filter(contacto__sesion=sesion, contacto__from_number=numero).latest('id')

    def etapas(self, conv):
        return list(TrazaMensajeIA.objects.filter(conversacion=conv).values_list('etapa', flat=True))


class SaludoDespuesDelModo(Base):
    def test_modo_ninguno_no_saluda_ni_contesta(self):
        self.ajustar(self.qr, modo_bot='ninguno')
        self.entrante(self.qr, 'n-1')
        conv = self.conversacion_de(self.qr)
        self.assertEqual(self.servicio.textos, [])
        self.assertFalse(conv.bienvenida_enviado)
        self.assertTrue(MensajeWhatsApp.objects.filter(conversacion=conv, mensaje='hola').exists())
        self.assertIn('modo_bot_ninguno', self.etapas(conv))

    def test_bot_pausado_no_saluda_ni_contesta_en_ningun_modo(self):
        for i, modo in enumerate(('tradicional', 'hibrido', 'ia')):
            with self.subTest(modo=modo):
                self.servicio.textos = []
                numero = f'59399000056{i}@s.whatsapp.net'
                self.ajustar(self.qr, modo_bot=modo)
                conv = self.conversacion_pausada(self.qr, numero)
                self.entrante(self.qr, f'p-{modo}', numero=numero)
                conv.refresh_from_db()
                self.assertEqual(self.servicio.textos, [])
                self.assertFalse(conv.bienvenida_enviado)
                self.assertIn('motor_flujo_pausado', self.etapas(conv))

    def test_bot_pausado_tampoco_avisa_la_imagen_no_descargada(self):
        self.conversacion_pausada(self.qr)
        self.entrante(self.qr, 'img-1', mensaje={'imageMessage': {}})
        self.assertEqual(self.servicio.textos, [])

    def test_bot_activo_saluda_una_vez_y_luego_corre_el_flujo(self):
        self.entrante(self.qr, 's-1')
        self.assertEqual(self.servicio.textos[0], SALUDO)
        self.assertTrue(self.servicio.textos[1].startswith(MENU))
        self.entrante(self.qr, 's-2', texto='1')
        self.assertEqual(self.servicio.textos.count(SALUDO), 1)
        self.assertTrue(self.conversacion_de(self.qr).bienvenida_enviado)

    def test_modo_ia_sin_asistente_sigue_saludando(self):
        self.ajustar(self.qr, modo_bot='ia')
        self.entrante(self.qr, 'ia-1')
        self.assertEqual(self.servicio.textos, [SALUDO])


class MenuViejoRetirado(Base):
    def test_modo_ia_con_departamentos_y_bot_pausado_no_muestra_el_menu_viejo(self):
        self.ajustar(self.qr, modo_bot='ia', mensaje_bienvenida='')
        conv = self.conversacion_pausada(self.qr)
        self.assertEqual(conv.estado_mensaje, 'MENU_DEPARTAMENTOS')
        self.entrante(self.qr, 'mv-1', texto='1')
        self.assertEqual(self.servicio.textos, [])

    def test_modo_ia_sin_asistente_con_departamentos_no_muestra_el_menu_viejo(self):
        self.ajustar(self.qr, modo_bot='ia', mensaje_bienvenida='')
        self.entrante(self.qr, 'mv-2', texto='hola')
        self.entrante(self.qr, 'mv-3', texto='1')
        self.assertEqual(self.servicio.textos, [])

    def test_el_codigo_ya_no_lee_estado_mensaje(self):
        with open(pm.__file__, encoding='utf-8') as archivo:
            self.assertNotIn('estado_mensaje', archivo.read())


class GruposPorQR(Base):
    def test_grupo_queda_en_la_bandeja_sin_respuesta_del_bot(self):
        self.entrante(self.qr, 'g-1', numero=GRUPO)
        # `Contacto.save()` reescribe `from_number` como teléfono (`<id del grupo>@s.whatsapp.net`).
        conv = ConversacionWhatsApp.objects.get(contacto__sesion=self.qr, contacto__contacto_numero=GRUPO.split('@')[0])
        self.assertEqual(self.servicio.textos, [])
        self.assertTrue(MensajeWhatsApp.objects.filter(conversacion=conv, mensaje='hola').exists())
        self.assertFalse(conv.bienvenida_enviado)


class MismoMenuPorQRyMeta(Base):
    def test_qr_menu_en_texto_numerado_con_titulos_completos(self):
        self.ajustar(self.qr, mensaje_bienvenida='')
        self.entrante(self.qr, 'q-1')
        self.assertEqual(self.servicio.textos, [f'{MENU}\n1. {OPCION_1}\n2. {OPCION_2}'])
        self.assertEqual(self.servicio.botones, [])

    def test_meta_menu_con_botones_y_titulo_completo_para_que_meta_lo_acorte(self):
        self.ajustar(self.meta, mensaje_bienvenida='')
        self.entrante(self.meta, 'm-1')
        self.assertEqual(self.servicio.botones, [(MENU, [OPCION_1, OPCION_2])])

    def test_responder_con_numero_lleva_al_mismo_paso_en_qr_y_en_meta(self):
        for sesion in (self.qr, self.meta):
            with self.subTest(proveedor=sesion.proveedor):
                self.ajustar(sesion, mensaje_bienvenida='')
                self.servicio.textos = []
                self.entrante(sesion, f'{sesion.proveedor}-1')
                self.entrante(sesion, f'{sesion.proveedor}-2', texto='2')
                self.assertEqual(self.servicio.textos[-1], RESPUESTA_2)
