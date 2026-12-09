"""Bandeja de tres paneles: ficha editable con permisos por rol y pruebas de IDOR, bandera del país, cierre sugerido
cuando el cliente solo agradece (reglas, IA simulada, cierre automático) y consultas sin N+1. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_bandeja_tres_paneles
"""
import json
import os
import re
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.utils import timezone  # noqa: E402

from whatsapp import banderas  # noqa: E402
from whatsapp import cierre_agradecimiento as ca  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria, estado_en_memoria  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
RUTAS_DUENA = ('/conversaciones/', '/whatsapp/conversaciones/', '/instagram/conversaciones/', '/whatsapp/contacto/',
               '/instagram/contactos/', '/whatsapp/pipeline/', '/crm/cliente/', '/agenda/citas/',
               '/whatsapp/sesiones/')
RUTAS_ASESOR = ('/conversaciones/', '/whatsapp/conversaciones/', '/instagram/conversaciones/', '/whatsapp/sesiones/')

EJEMPLOS = (
    ('gracias', True), ('Gracias!', True), ('muchas gracias', True), ('Muchísimas gracias 🙏', True),
    ('ok, gracias', True), ('Ok gracias', True), ('listo', True), ('Listo, gracias', True), ('graciasss', True),
    ('mil gracias por todo', True), ('gracias por la info', True), ('Gracias por su atención', True),
    ('perfecto, muchas gracias', True), ('🙏', True), ('👍', True), ('🙏🏻🙏🏻', True), ('❤️', True),
    ('gracias 😊', True), ('Thanks!', True), ('thank you so much', True), ('thx', True), ('ok thanks', True),
    ('chao', True), ('Adiós, gracias', True), ('hasta luego', True), ('nos vemos, gracias', True), ('bye', True),
    ('Excelente, gracias por la ayuda', True), ('Genial, gracias!!', True), ('dale gracias', True),
    ('no, gracias', True), ('eso es todo, gracias', True), ('Gracias, que tengas buen día', True),
    ('Gracias, bendiciones', True), ('jajaja gracias', True), ('ok 👍', True), ('Saludos', True),
    ('gracias Ana', True), ('perfecto', True), ('ok', True), ('Entendido, gracias', True),
    ('gracias, ¿y el precio?', False), ('Gracias pero no me llegó el pedido', False),
    ('ok gracias, mañana te confirmo', False), ('gracias, ¿tienen envío a Quito?', False),
    ('¿cuánto cuesta?', False), ('Gracias. Quiero dos más', False), ('gracias, te escribo luego', False),
    ('Gracias, necesito la factura', False), ('gracias por nada', False), ('Hola, buenas tardes', False),
    ('buenas noches', False), ('gracias, ya hice la transferencia', False), ('listo, ya pagué', False),
    ('Gracias, ¿me ayudas con otra cosa?', False), ('😡', False), ('🤔', False), ('gracias pero sigue sin funcionar', False),
    ('Thanks, but when will it arrive', False), ('thank you, can you send the invoice', False),
    ('ok, espero su respuesta', False), ('gracias, todavía no me responden', False),
    ('Muchas gracias, ahora quisiera agendar una cita para el viernes', False),
    ('Gracias por la información, voy a revisar con mi esposa y les confirmo', False), ('si', False),
    ('Buenos días, tengo una consulta', False), ('gracias, mándame el catálogo', False),
    ('Ya está, gracias. Una pregunta más', False), ('gracias...', True), ('Gracias, aún no llega', False),
)
APARTE = (
    ('Muchas gracias señorita, muy amable', True), ('ok perfecto gracias', True), ('Graciaaas 😊😊', True),
    ('Listo muchas gracias por su ayuda', True), ('mil gracias!!! 🙌', True), ('ty!', True), ('Cheers', True),
    ('Gracias, igualmente', True), ('ok, entendido', True), ('vale, gracias', True),
    ('gracias, cuál es el horario', False), ('Gracias. Y cuánto demora el envío', False),
    ('ok pero necesito factura', False), ('Gracias, aunque el producto llegó dañado', False),
    ('Gracias! Me pasas el número de cuenta', False), ('thanks, what about the price', False),
    ('ok, después te llamo', False), ('gracias, me confirmas mañana', False), ('Buenas, sigo esperando', False),
    ('gracias, cancelo el pedido', False),
)


PARES = (
    ('¿Te reservo la cita para el jueves a las 10?', 'dale, gracias', False),
    ('¿Quieres que te envíe la cotización?', 'sí, gracias', False),
    ('¿Te parece bien el martes?', 'perfecto, gracias', False),
    ('Te agendo para mañana a las 9, ¿confirmas?', 'ok gracias', False),
    ('¿Deseas que lo separemos?', 'listo, gracias', False),
    ('Puedo apartarte la talla M, ¿te la aparto?', 'dale', False),
    ('¿Algo más en que te podamos ayudar?', 'no, gracias', True),
    ('¿Te puedo ayudar con otra cosa?', 'no, eso es todo, gracias', True),
    ('Is there anything else I can help you with?', 'no thanks', True),
    ('¿Necesitas algo más?', 'nada más, gracias', True),
    ('¿Algo más?', 'sí, una pregunta más', False),
    ('¿Te envío el link de pago?', 'ok gracias', False),
    ('¿Confirmamos tu pedido?', 'sí gracias', False),
    ('Would you like me to book it?', 'yes thanks', False),
    ('¿Lo agendo?', '👍', False),
    ('¿Te lo mando por correo?', 'perfecto 🙏', False),
    ('Te confirmo mañana el horario.', 'ok, gracias', False),
    ('Quedó reservada tu cita para el jueves.', 'gracias!', True),
    ('Listo, tu pedido sale hoy.', 'muchas gracias', True),
    ('Te enviamos la factura a tu correo.', 'gracias', False),
    ('Tu cita quedó para el jueves a las 10.', 'perfecto, gracias', True),
    ('Cualquier duda nos escribes.', 'listo, gracias', True),
    ('Ya está el reembolso.', 'mil gracias 🙏', True),
    ('Your order has shipped.', 'thanks!', True),
    ('Te aparto la talla M hasta las 6.', 'ok gracias', False),
    ('¿Te sirvió la información?', 'sí, gracias', True),
    ('Gracias por escribirnos, ¿hay algo más?', 'no gracias', True),
    ('¿Me confirmas tu dirección?', 'gracias', False),
    ('¿Quieres pagar con tarjeta o transferencia?', 'ok', False),
    ('¿Prefieres envío o retiro?', 'gracias', False),
    ('Te escribo cuando llegue el producto.', 'gracias', False),
    ('¿Te ayudo en algo más?', 'nop, todo bien gracias', True),
    ('¿Algo más?', 'no, pero quiero otra talla', False),
    ('¿Desea agendar una visita?', 'ok, gracias', False),
)

PROMESAS = (
    ('Te envío la cotización en un momento', 'gracias', False),
    ('Te puedo enviar el catálogo', 'ok gracias', False),
    ('Te mando la ubicación', 'gracias!', False),
    ('Te paso el número del técnico enseguida', 'gracias', False),
    ('Te aviso cuando llegue el pedido', 'ok, gracias', False),
    ('Te llamo en 10 minutos', 'dale gracias', False),
    ('Déjame revisar el stock', 'gracias', False),
    ('Lo consulto con bodega y te confirmo', 'perfecto gracias', False),
    ('En breve te escribe un asesor', 'gracias', False),
    ('Ahorita te comparto el link', 'gracias 🙏', False),
    ('Puedo enviarte fotos del producto', 'ok gracias', False),
    ("I'll send you the invoice shortly", 'thanks', False),
    ('Let me check with the team', 'thank you', False),
    ('We will get back to you tomorrow', 'thanks!', False),
    ('Te lo reviso y te escribo', 'listo gracias', False),
    ('Mañana te confirmamos la entrega', 'gracias', False),
    ('Permíteme verificar tu pago', 'gracias', False),
    ('Le envío la factura por correo', 'muchas gracias', False),
    ('Listo, ya te lo envié', 'gracias', True),
    ('Ahí tienes la cotización.', 'gracias', True),
    ('Ya te envié el catálogo por correo', 'mil gracias', True),
    ('Aquí tienes la ubicación', 'gracias!', True),
    ('Te dejé el link arriba', 'ok gracias', True),
    ('Here is your invoice', 'thanks', True),
    ('I sent you the tracking number', 'thank you so much', True),
    ('Listo, ya quedó registrado tu pago', 'genial, gracias', True),
    ('Tu pedido ya fue despachado', 'gracias', True),
)

FUTURAS = (
    ('Mañana a primera hora te llamamos', 'gracias', False),
    ('En unos minutos le llega el correo', 'gracias', False),
    ('Te contactamos el lunes', 'ok gracias', False),
    ('Le escribiremos cuando esté listo', 'muchas gracias', False),
    ('Le confirmaremos la hora por este medio', 'gracias', False),
    ('Te estaremos avisando', 'gracias!', False),
    ('Recibirás un correo con el detalle', 'gracias', False),
    ('Más tarde te pasamos el presupuesto', 'dale gracias', False),
    ('Te respondemos en un rato', 'ok, gracias', False),
    ('Les compartimos la propuesta la próxima semana', 'gracias', False),
    ('Luego le devolvemos la llamada', 'gracias', False),
    ("You'll receive a confirmation email shortly", 'thanks', False),
    ('Quedó registrado para mañana a las 10', 'gracias', True),
    ('Tu cita quedó confirmada para el jueves', 'perfecto, gracias', True),
    ('Ya te llegó el correo con la factura', 'gracias', True),
    ('Ya te lo envié, revisa tu correo', 'mil gracias', True),
    ('Listo, tu pedido quedó pagado', 'gracias 🙏', True),
    ('Te llamamos ayer y quedó todo resuelto', 'gracias', True),
)


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def medir(ejemplos):
    cuenta = {'vp': 0, 'fp': 0, 'fn': 0, 'vn': 0, 'duda': 0}
    for texto, esperado in ejemplos:
        nivel = ca.clasificar_texto(texto)
        if nivel == ca.DUDA:
            cuenta['duda'] += 1
        elif nivel == ca.AGRADECE:
            cuenta['vp' if esperado else 'fp'] += 1
        else:
            cuenta['fn' if esperado else 'vn'] += 1
    return cuenta


class ReglasTest(SimpleTestCase):
    def test_conjunto_de_ejemplos_sin_falsos_positivos(self):
        self.assertGreaterEqual(len(EJEMPLOS) + len(APARTE), 60)
        for nombre, ejemplos in (('ejemplos', EJEMPLOS), ('aparte', APARTE)):
            cuenta = medir(ejemplos)
            with self.subTest(nombre):
                self.assertEqual(cuenta['fp'], 0, cuenta)
                self.assertEqual(cuenta['fn'], 0, cuenta)
        self.assertEqual(medir(EJEMPLOS), {'vp': 39, 'fp': 0, 'fn': 0, 'vn': 28, 'duda': 3})
        self.assertEqual(medir(APARTE), {'vp': 9, 'fp': 0, 'fn': 0, 'vn': 9, 'duda': 2})

    def test_pares_pregunta_nuestra_y_respuesta_del_cliente(self):
        self.assertGreaterEqual(len(PARES), 30)
        cuenta = {'vp': 0, 'fp': 0, 'fn': 0, 'vn': 0, 'duda': 0}
        for nuestro, cliente, esperado in PARES:
            nivel = ca.clasificar_turno(nuestro, cliente)
            if nivel == ca.DUDA:
                cuenta['duda'] += 1
            elif nivel == ca.AGRADECE:
                cuenta['vp' if esperado else 'fp'] += 1
            else:
                cuenta['fn' if esperado else 'vn'] += 1
        self.assertEqual(cuenta, {'vp': 12, 'fp': 0, 'fn': 1, 'vn': 21, 'duda': 0})
        self.assertEqual(ca.clasificar_turno('¿Te reservo la cita para el jueves a las 10?', 'dale, gracias'), ca.NO)

    def test_promesas_nuestras_no_son_cierre(self):
        self.assertGreaterEqual(len(PROMESAS), 25)
        cuenta = {'vp': 0, 'fp': 0, 'fn': 0, 'vn': 0, 'duda': 0}
        for nuestro, cliente, esperado in PROMESAS:
            nivel = ca.clasificar_turno(nuestro, cliente)
            if nivel == ca.DUDA:
                cuenta['duda'] += 1
            elif nivel == ca.AGRADECE:
                cuenta['vp' if esperado else 'fp'] += 1
            else:
                cuenta['fn' if esperado else 'vn'] += 1
        self.assertEqual(cuenta, {'vp': 9, 'fp': 0, 'fn': 0, 'vn': 18, 'duda': 0})
        self.assertTrue(ca.es_pregunta_u_oferta('I’ll send it shortly'))

    def test_acciones_futuras_nuestras_no_son_cierre(self):
        self.assertGreaterEqual(len(FUTURAS), 15)
        cuenta = {'vp': 0, 'fp': 0, 'fn': 0, 'vn': 0, 'duda': 0}
        for nuestro, cliente, esperado in FUTURAS:
            nivel = ca.clasificar_turno(nuestro, cliente)
            if nivel == ca.DUDA:
                cuenta['duda'] += 1
            elif nivel == ca.AGRADECE:
                cuenta['vp' if esperado else 'fp'] += 1
            else:
                cuenta['fn' if esperado else 'vn'] += 1
        self.assertEqual(cuenta, {'vp': 6, 'fp': 0, 'fn': 0, 'vn': 12, 'duda': 0})
        total = {'vp': 0, 'fp': 0}
        for nuestro, cliente, esperado in PARES + PROMESAS + FUTURAS:
            if ca.clasificar_turno(nuestro, cliente) == ca.AGRADECE:
                total['vp' if esperado else 'fp'] += 1
        for texto, esperado in EJEMPLOS + APARTE:
            if ca.clasificar_texto(texto) == ca.AGRADECE:
                total['vp' if esperado else 'fp'] += 1
        self.assertEqual(total, {'vp': 75, 'fp': 0})

    def test_casos_trampa(self):
        for texto in ('gracias, ¿y el precio?', 'Gracias pero no me llegó el pedido', 'ok gracias, mañana te confirmo',
                      'gracias por nada', '🤔', 'x' * 200):
            self.assertEqual(ca.clasificar_texto(texto), ca.NO, texto)
        self.assertEqual(ca.clasificar_texto('gracias', tipo='audio'), ca.NO)
        self.assertEqual(ca.clasificar_texto('Gracias por todo, la verdad me ayudó mucho con el pedido de ayer y ' * 2 + '...'), ca.NO)
        self.assertEqual(ca.clasificar_texto('ok'), ca.DUDA)


class BanderasTest(SimpleTestCase):
    def test_prefijos(self):
        casos = {'593987654321': 'ec', '+1 809 555 1234': 'do', '12025550123': 'us', '5215512345678': 'mx',
                 '34612345678': 'es', '0057 300 123 4567': 'co', '+51 987 654 321': 'pe', '390612345678': 'it'}
        for numero, iso in casos.items():
            self.assertEqual(banderas.pais_de_numero(numero)['iso'], iso, numero)
        self.assertEqual(banderas.pais_de_numero('593987654321')['nombre'], 'Ecuador')
        for numero in ('', '1234', '27123456789012345', '99912345678', 'abc'):
            self.assertIsNone(banderas.pais_de_numero(numero), numero)

    def test_contacto_de_red_social_no_inventa(self):
        sesion_ig = mock.Mock(proveedor='instagram')
        sesion_wa = mock.Mock(proveedor='meta')
        psid = mock.Mock(sesion=sesion_ig, numero_telefono='17841400000000000', contacto_numero='17841400000000000', telefono_contacto='')
        self.assertIsNone(banderas.pais_de_contacto(psid))
        self.assertEqual(banderas.telefono_visible(psid), '')
        escrito = mock.Mock(sesion=sesion_ig, numero_telefono='+593987654321', contacto_numero='17841400000000000', telefono_contacto='')
        self.assertEqual(banderas.pais_de_contacto(escrito)['iso'], 'ec')
        wa = mock.Mock(sesion=sesion_wa, numero_telefono='573001234567', contacto_numero='573001234567', telefono_contacto='')
        self.assertEqual(banderas.pais_de_contacto(wa)['iso'], 'co')
        manual = mock.Mock(sesion=sesion_ig, numero_telefono='17841400000000000', contacto_numero='17841400000000000',
                           telefono_contacto='+51 987 654 321')
        self.assertEqual(banderas.pais_de_contacto(manual)['iso'], 'pe')
        self.assertEqual(banderas.telefono_visible(manual), '+51 987 654 321')


class ConDatos(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from autenticacion.models import Usuario
        from seguridad.models import GroupModulo, Modulo
        from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
        cls.ahora = timezone.now()
        grupos = {}
        for nombre, rutas in (('duenas', RUTAS_DUENA), ('asesores', RUTAS_ASESOR)):
            grupo = Group.objects.create(name=f'Tres paneles {nombre}')
            rol = GroupModulo.objects.get_or_create(group=grupo)[0]
            for orden, ruta in enumerate(rutas):
                rol.modulos.add(Modulo.objects.create(url=ruta, nombre=ruta, orden=orden))
            grupos[nombre] = grupo

        def usuario(nombre, grupo):
            creado = Usuario.objects.create_user(username=nombre, password='x', is_staff=True, first_name=nombre.title())
            creado.groups.add(grupos[grupo])
            return creado

        cls.duena = usuario('duena3p', 'duenas')
        cls.asesor = usuario('asesor3p', 'asesores')
        cls.ajeno = usuario('ajeno3p', 'duenas')
        cls.wa = SesionWhatsApp.objects.create(nombre='Ventas 3p', numero='593990000301', proveedor='meta', usuario=cls.duena,
                                               estado='conectado', session_id='meta-3p', modo_bot='ninguno')
        cls.ig = SesionWhatsApp.objects.create(nombre='tienda.3p', numero='tienda.3p', proveedor='instagram', usuario=cls.duena,
                                               estado='conectado', session_id='ig-3p', modo_bot='ninguno')
        cls.otra = SesionWhatsApp.objects.create(nombre='Ajena 3p', numero='593990000309', proveedor='meta', usuario=cls.ajeno,
                                                 estado='conectado', session_id='meta-3p-ajena', modo_bot='ninguno')
        PerfilSesionWhatsApp.objects.create(sesion=cls.wa, usuario=cls.asesor, rol='asesor')

    def setUp(self):
        cache.clear()
        self.estado = estado_en_memoria(self)
        self.client.force_login(self.duena)

    def conversacion(self, sesion, numero, nombre, mensajes, asignado=None, canal='whatsapp'):
        from whatsapp.models import Contacto, ConversacionWhatsApp, MensajeWhatsApp
        ultimo_cliente = [texto for de, texto, _ in mensajes if de == 'c']
        contacto = Contacto.objects.create(sesion=sesion, from_number=numero, contacto_numero=numero, contacto_nombre=nombre,
                                           numero_telefono=numero, canal=canal,
                                           ultimo_mensaje=ultimo_cliente[-1] if ultimo_cliente else '',
                                           fecha_ultimo_mensaje=self.ahora - timedelta(hours=3))
        conv = ConversacionWhatsApp.objects.create(contacto=contacto, estado_conversacion=0, asignado_a=asignado,
                                                   proveedor_atencion=sesion.proveedor, ai_activo=False)
        for i, (de, texto, estado) in enumerate(mensajes):
            MensajeWhatsApp.objects.create(conversacion=conv, remitente=numero if de == 'c' else sesion.numero, mensaje=texto,
                                           tipo='texto', fecha=self.ahora - timedelta(hours=3, minutes=len(mensajes) - i),
                                           estado_envio=estado)
        return conv

    def agradecida(self, numero='593981000001', nombre='Lucia Gracias', **extra):
        return self.conversacion(self.wa, numero, nombre, [('c', 'Hola, ¿tienen talla M?', ''),
                                                           ('n', 'Sí, ya salió tu pedido en la talla M.', 'leido'),
                                                           ('c', '¡Muchas gracias! 🙏', '')], **extra)


class CierreSugeridoTest(ConDatos):
    def evaluar(self, conv):
        conv.refresh_from_db()
        return ca.evaluar(conv, usar_ia=False)

    def test_sugiere_cuando_solo_agradece(self):
        resultado = self.evaluar(self.agradecida())
        self.assertTrue(resultado['sugerir'])
        self.assertEqual(resultado['origen'], 'regla')

    def test_nunca_con_pregunta_pendiente_o_mensaje_sin_entregar(self):
        casos = {
            'pregunta del cliente sin responder': [('n', 'Hola', 'leido'), ('c', '¿Cuánto cuesta?', ''), ('c', 'gracias', '')],
            'pregunta nuestra despues': [('n', 'Listo', 'leido'), ('c', 'gracias', ''), ('n', '¿Algo más en que te ayude?', 'leido')],
            'mensaje nuestro pendiente': [('n', 'Te envío el pdf', 'pendiente'), ('c', 'gracias', '')],
            'mensaje nuestro fallido': [('n', 'Te envío el pdf', 'fallido'), ('c', 'gracias', '')],
            'sin respuesta nuestra': [('c', 'gracias', '')],
            'trampa': [('n', 'Listo', 'leido'), ('c', 'gracias, ¿y el precio?', '')],
        }
        for i, (nombre, mensajes) in enumerate(casos.items()):
            conv = self.conversacion(self.wa, f'59398100010{i}', nombre, mensajes)
            self.assertFalse(self.evaluar(conv)['sugerir'], nombre)

    def test_nunca_con_oportunidad_abierta_o_cita_por_confirmar(self):
        from agenda.models import GrupoAgenda, Recurso, Servicio, Turno
        from whatsapp.models import ConversacionEnPipeline, EtapaPipeline, PipelineVenta
        pipeline = PipelineVenta.objects.create(nombre='Ventas', usuario_creacion=self.duena)
        abierta = EtapaPipeline.objects.create(pipeline=pipeline, nombre='Propuesta', orden=1)
        ganada = EtapaPipeline.objects.create(pipeline=pipeline, nombre='Ganada', orden=2, es_ganado=True)
        con_oportunidad = self.agradecida('593981000201', 'Con oportunidad')
        ConversacionEnPipeline.objects.create(conversacion=con_oportunidad, etapa=abierta)
        self.assertFalse(self.evaluar(con_oportunidad)['sugerir'])
        ganada_conv = self.agradecida('593981000202', 'Ya compro')
        ConversacionEnPipeline.objects.create(conversacion=ganada_conv, etapa=ganada)
        self.assertTrue(self.evaluar(ganada_conv)['sugerir'])
        con_cita = self.agradecida('593981000203', 'Con cita')
        grupo = GrupoAgenda.objects.create(nombre='Agenda')
        servicio = Servicio.objects.create(grupo_agenda=grupo, nombre='Prueba', duracion_min=30)
        inicio = self.ahora + timedelta(days=1)
        recurso = Recurso.objects.create(grupo_agenda=grupo, nombre='Sala')
        Turno.objects.create(recurso=recurso, servicio=servicio, contacto=con_cita.contacto, inicio=inicio, fin=inicio + timedelta(minutes=30),
                             estado='pending')
        self.assertFalse(self.evaluar(con_cita)['sugerir'])

    def test_lista_sin_consultas_por_conversacion(self):
        from whatsapp.models import ConversacionWhatsApp
        pocas = [self.agradecida(f'5939810003{i:02d}', f'Pocas {i}') for i in range(3)]
        lista = list(ConversacionWhatsApp.objects.filter(pk__in=[c.pk for c in pocas]).select_related('contacto__sesion'))
        with CaptureQueriesContext(connection) as con_pocas:
            ca.anotar_lista(lista)
        muchas = pocas + [self.agradecida(f'5939810004{i:02d}', f'Muchas {i}') for i in range(12)]
        lista = list(ConversacionWhatsApp.objects.filter(pk__in=[c.pk for c in muchas]).select_related('contacto__sesion'))
        with CaptureQueriesContext(connection) as con_muchas:
            ca.anotar_lista(lista)
        self.assertEqual(len(con_pocas), len(con_muchas))
        self.assertLessEqual(len(con_muchas), 3)
        self.assertTrue(all(c.cierre_sugerido for c in lista))
        sin_candidatas = list(ConversacionWhatsApp.objects.filter(pk__in=[c.pk for c in muchas]).select_related('contacto__sesion'))
        for conv in sin_candidatas:
            conv.contacto.ultimo_mensaje = 'Quiero saber el precio'
        with CaptureQueriesContext(connection) as ninguna:
            ca.anotar_lista(sin_candidatas)
        self.assertEqual(len(ninguna), 0)

    def test_marca_en_la_lista_y_misma_cantidad_de_consultas(self):
        def contar(total):
            with CaptureQueriesContext(connection) as capturadas:
                respuesta = self.client.get('/conversaciones/whatsapp/abiertas/', {'load_conversations': '1', 'sesion': self.wa.pk}, **AJAX)
            self.assertEqual(respuesta.status_code, 200)
            html = json.loads(respuesta.content)['html']
            self.assertEqual(html.count('ci-cierre-sugerido'), total)
            return len(capturadas), html
        for i in range(2):
            self.agradecida(f'5939810005{i:02d}', f'Lista {i}')
        contar(2)
        pocas, html = contar(2)
        self.assertIn('iti__flag iti__ec fc-bandera', html)
        self.assertIn('aria-label="Ecuador"', html)
        for i in range(2, 10):
            self.agradecida(f'5939810005{i:02d}', f'Lista {i}')
        muchas, _ = contar(10)
        self.assertEqual(pocas, muchas)

    def test_hilo_aviso_y_mantener_abierta(self):
        conv = self.agradecida()
        url = f'/whatsapp/cierre-sugerido/{conv.pk}/'
        datos = self.client.get(url).json()
        self.assertTrue(datos['sugerir'])
        respuesta = self.client.post(url + 'mantener/', {'mensaje_id': datos['mensaje_id']})
        self.assertEqual(respuesta.status_code, 200)
        conv.refresh_from_db()
        self.assertEqual(conv.agradece_mantener_id, datos['mensaje_id'])
        self.assertEqual(self.estado.datos, {})
        cache.clear()
        self.assertFalse(self.client.get(url).json()['sugerir'])
        from whatsapp.models import MensajeWhatsApp
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=self.wa.numero, mensaje='¡Con gusto!', tipo='texto',
                                       fecha=self.ahora - timedelta(minutes=30), estado_envio='leido')
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=conv.contacto.contacto_numero, mensaje='Gracias de nuevo',
                                       tipo='texto', fecha=self.ahora - timedelta(minutes=20))
        conv.contacto.ultimo_mensaje = 'Gracias de nuevo'
        conv.contacto.save()
        self.assertTrue(self.client.get(url).json()['sugerir'])
        self.assertEqual(self.client.post(url + 'mantener/', {'mensaje_id': '999999'}).status_code, 400)

    def test_cierre_sugerido_aislado_por_cuenta(self):
        conv = self.agradecida()
        ajena = self.conversacion(self.otra, '593981000601', 'Ajena', [('n', 'Listo', 'leido'), ('c', 'gracias', '')])
        self.client.force_login(self.ajeno)
        self.assertEqual(self.client.get(f'/whatsapp/cierre-sugerido/{conv.pk}/').status_code, 404)
        self.assertEqual(self.client.post(f'/whatsapp/cierre-sugerido/{conv.pk}/mantener/', {'mensaje_id': '1'}).status_code, 404)
        self.client.force_login(self.duena)
        self.assertEqual(self.client.get(f'/whatsapp/cierre-sugerido/{ajena.pk}/').status_code, 404)


class IATest(ConDatos):
    def dudosa(self):
        conv = self.conversacion(self.wa, '593981000701', 'Duda', [('c', 'Me mandas la ubicación', ''),
                                                                  ('n', 'Claro, aquí está.', 'leido'), ('c', 'ok', '')])
        conv.refresh_from_db()
        return conv

    def test_sin_ia_se_queda_con_la_regla(self):
        conv = self.dudosa()
        with mock.patch.object(ca, 'clave_ia_para', return_value=(None, None)), \
                mock.patch('agents_ai.ai_actions.base.invocar_json') as invocar:
            resultado = ca.evaluar(conv, usar_ia=True)
        self.assertFalse(resultado['sugerir'])
        invocar.assert_not_called()

    def test_la_ia_nunca_corre_en_peticiones_web_sino_en_el_cron(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        conv = self.dudosa()
        agente, clave = mock.Mock(perfil=None), mock.Mock()
        with mock.patch.object(ca, 'clave_ia_para', return_value=(agente, clave)), \
                mock.patch('agents_ai.ai_actions.base.invocar_json', return_value=({'solo_agradece': True}, 90, 'm')) as invocar:
            self.assertFalse(self.client.get(f'/whatsapp/cierre-sugerido/{conv.pk}/').json()['sugerir'])
            lista = self.client.get('/conversaciones/whatsapp/abiertas/', {'load_conversations': '1', 'sesion': self.wa.pk}, **AJAX)
            self.assertNotIn('ci-cierre-sugerido', json.loads(lista.content)['html'])
            invocar.assert_not_called()
            self.assertEqual(ca.clasificar_dudosas(), 1)
            self.assertEqual(ca.clasificar_dudosas(), 0)
        self.assertEqual(invocar.call_count, 1)
        self.assertTrue(self.client.get(f'/whatsapp/cierre-sugerido/{conv.pk}/').json()['sugerir'])
        lista = self.client.get('/conversaciones/whatsapp/abiertas/', {'load_conversations': '1', 'sesion': self.wa.pk}, **AJAX)
        self.assertIn('ci-cierre-sugerido', json.loads(lista.content)['html'])

    def test_ia_clasifica_una_sola_vez_por_mensaje_y_registra_consumo(self):
        conv = self.dudosa()
        agente, clave = mock.Mock(perfil=mock.sentinel.perfil), mock.Mock()
        with mock.patch.object(ca, 'clave_ia_para', return_value=(agente, clave)), \
                mock.patch('agents_ai.ai_actions.base.invocar_json', return_value=({'solo_agradece': True}, 90, 'm')) as invocar:
            primera = ca.evaluar(conv, usar_ia=True)
            segunda = ca.evaluar(conv, usar_ia=True)
        self.assertTrue(primera['sugerir'])
        self.assertEqual(primera['origen'], 'ia')
        self.assertTrue(segunda['sugerir'])
        self.assertEqual(invocar.call_count, 1)
        _prompt, argumentos = invocar.call_args
        self.assertEqual(argumentos['origen'], ca.ORIGEN_CONSUMO)
        self.assertIs(argumentos['conversacion'], conv)
        self.assertIs(argumentos['perfil'], mock.sentinel.perfil)
        self.assertIn('Cliente: ok', invocar.call_args[0][0])
        self.assertEqual(ca.anotar_lista([conv])[0].cierre_sugerido, True)

    def test_tiempo_maximo_y_nunca_reclasifica(self):
        import time
        conv = self.dudosa()
        mensajes = ca._ultimos_mensajes([conv.pk])[conv.pk]

        def lenta(*args, **kwargs):
            time.sleep(1)
            return {'solo_agradece': True}, 1, 'm'

        with mock.patch.object(ca, 'clave_ia_para', return_value=(mock.Mock(perfil=None), mock.Mock())), \
                mock.patch('agents_ai.ai_actions.base.invocar_json', side_effect=lenta) as invocar:
            inicio = time.monotonic()
            self.assertIsNone(ca.clasificar_con_ia(conv, mensajes[0], mensajes, tiempo_maximo=0.2))
            self.assertLess(time.monotonic() - inicio, 0.9)
            self.assertIsNone(ca.clasificar_con_ia(conv, mensajes[0], mensajes, tiempo_maximo=0.2))
            self.assertEqual(invocar.call_count, 1)
            conv.refresh_from_db()
            self.assertEqual((conv.agradece_mensaje_id, conv.agradece_veredicto), (mensajes[0].pk, ca.VEREDICTO_FALLO))
            self.assertGreater(conv.agradece_reintentar_en, timezone.now() + timedelta(minutes=110))
            conv.agradece_reintentar_en = timezone.now() - timedelta(minutes=1)
            self.assertIsNone(ca.clasificar_con_ia(conv, mensajes[0], mensajes, tiempo_maximo=0.2))
        self.assertEqual(invocar.call_count, 2)

    def test_corrida_de_ia_con_corte_por_clave_y_presupuesto(self):
        import time
        from agents_ai.ai_actions.base import IAProveedorError
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        for i in range(3):
            self.conversacion(self.wa, f'59398100071{i}', f'Duda {i}', [('c', 'Me mandas la ubicación', ''),
                              ('n', 'Claro, aquí está.', 'leido'), ('c', 'ok', '')])
        clave = mock.Mock(pk=77)
        with mock.patch.object(ca, 'clave_ia_para', return_value=(mock.Mock(perfil=None), clave)), \
                mock.patch('crm.topes_ia.registrar_error_de_clave'), \
                mock.patch('agents_ai.ai_actions.base.invocar_json', side_effect=IAProveedorError('caída')) as invocar:
            self.assertEqual(ca.clasificar_dudosas(), 0)
            self.assertEqual(invocar.call_count, 1)
            self.assertEqual(ca.clasificar_dudosas(), 0)
            self.assertEqual(invocar.call_count, 2)
            self.assertEqual(ca.clasificar_dudosas(), 0)
            self.assertEqual(invocar.call_count, 3)
            self.assertEqual(ca.clasificar_dudosas(), 0)
            self.assertEqual(invocar.call_count, 3)
        self.assertEqual(ConversacionWhatsApp.objects.filter(agradece_veredicto=ca.VEREDICTO_FALLO).count(), 3)
        ConversacionWhatsApp.objects.update(agradece_mensaje_id=None, agradece_veredicto='', agradece_reintentar_en=None)

        def lenta(*args, **kwargs):
            time.sleep(1)
            return {'solo_agradece': True}, 1, 'm'

        with mock.patch.object(ca, 'clave_ia_para', return_value=(mock.Mock(perfil=None), mock.Mock(pk=78))), \
                mock.patch('agents_ai.ai_actions.base.invocar_json', side_effect=lenta) as invocar:
            inicio = time.monotonic()
            ca.clasificar_dudosas(presupuesto_seg=0.3)
            self.assertLess(time.monotonic() - inicio, 0.9)
        self.assertEqual(invocar.call_count, 1)

    def test_el_cierre_automatico_nunca_llama_a_la_ia(self):
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        self.dudosa()
        with mock.patch.object(ca, 'clave_ia_para', return_value=(mock.Mock(perfil=None), mock.Mock())) as clave, \
                mock.patch('agents_ai.ai_actions.base.invocar_json') as invocar, \
                mock.patch.object(ConversacionWhatsApp, 'cerrar', autospec=True, return_value=True):
            ca.cerrar_agradecidas()
        invocar.assert_not_called()
        clave.assert_not_called()

    def test_error_de_autenticacion_corta_la_clave(self):
        from agents_ai.ai_actions.base import IAProveedorError
        error = IAProveedorError('Error invocando LLM (openai): 401 Unauthorized')
        self.assertTrue(ca._es_de_autenticacion(error))
        self.assertFalse(ca._es_de_autenticacion(IAProveedorError('timeout')))
        conv = self.dudosa()
        mensajes = ca._ultimos_mensajes([conv.pk])[conv.pk]
        caidas = set()
        clave = mock.Mock(pk=91)
        with mock.patch.object(ca, 'clave_ia_para', return_value=(mock.Mock(perfil=None), clave)), \
                mock.patch('crm.topes_ia.registrar_error_de_clave'), \
                mock.patch('agents_ai.ai_actions.base.invocar_json', side_effect=error):
            self.assertIsNone(ca.clasificar_con_ia(conv, mensajes[0], mensajes, claves_caidas=caidas))
        self.assertEqual(caidas, {91})

    def test_sin_cierre_automatico_no_se_gasta_ia(self):
        self.dudosa()
        with mock.patch.object(ca, 'clave_ia_para', return_value=(mock.Mock(perfil=None), mock.Mock())), \
                mock.patch('agents_ai.ai_actions.base.invocar_json') as invocar:
            self.assertEqual(ca.clasificar_dudosas(), 0)
        invocar.assert_not_called()

    def test_error_del_proveedor_queda_registrado_y_no_sugiere(self):
        from agents_ai.ai_actions.base import IAProveedorError
        conv = self.dudosa()
        clave = mock.Mock()
        with mock.patch.object(ca, 'clave_ia_para', return_value=(mock.Mock(), clave)), \
                mock.patch('agents_ai.ai_actions.base.invocar_json', side_effect=IAProveedorError('caída')), \
                mock.patch('crm.topes_ia.registrar_error_de_clave') as registrar:
            self.assertFalse(ca.evaluar(conv, usar_ia=True)['sugerir'])
        registrar.assert_called_once()

    def test_clave_respeta_claves_y_topes(self):
        from crm import claves_defecto, topes_ia
        conv = mock.Mock()
        agente = mock.Mock(perfil_id=7)
        conv.contacto.sesion.agente_ia = agente
        clave = mock.Mock()
        corte = mock.Mock(cortar=True)
        with mock.patch.object(claves_defecto, 'clave_general_para_agente', return_value=clave), \
                mock.patch.object(topes_ia, 'clave_disponible', return_value=clave), \
                mock.patch.object(topes_ia, 'evaluar_topes', return_value=corte) as topes:
            self.assertEqual(ca.clave_ia_para(conv), (None, None))
        topes.assert_called_once_with(agente=agente, conversacion=conv, claves=[clave], perfil_id=7)
        with mock.patch.object(claves_defecto, 'clave_general_para_agente', return_value=None):
            self.assertEqual(ca.clave_ia_para(conv), (None, None))


class CierreAutomaticoTest(ConDatos):
    def test_apagado_por_defecto_no_cierra(self):
        from whatsapp.models import ConversacionWhatsApp
        self.agradecida()
        with mock.patch.object(ConversacionWhatsApp, 'cerrar', autospec=True, return_value=True) as cerrar:
            self.assertEqual(ca.cerrar_agradecidas(), 0)
        cerrar.assert_not_called()

    def test_carrera_mensaje_nuevo_entre_la_evaluacion_y_el_cierre(self):
        from whatsapp.models import ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        conv = self.agradecida()
        original = ca.cerrar_si_sigue_igual

        def webhook_entre_medias(conversacion, *args, **kwargs):
            MensajeWhatsApp.objects.create(conversacion=conversacion, remitente=conversacion.contacto.contacto_numero,
                                           mensaje='Espera, una pregunta más', tipo='texto', fecha=self.ahora)
            return original(conversacion, *args, **kwargs)

        with mock.patch.object(ca, 'cerrar_si_sigue_igual', side_effect=webhook_entre_medias), \
                mock.patch.object(ConversacionWhatsApp, 'cerrar', autospec=True, return_value=True) as cerrar:
            self.assertEqual(ca.cerrar_agradecidas(), 0)
        cerrar.assert_not_called()
        conv.refresh_from_db()
        self.assertEqual(conv.estado_conversacion, 0)

    def test_mantener_abierta_lo_respeta_el_cron_en_otro_proceso(self):
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        conv = self.agradecida()
        url = f'/whatsapp/cierre-sugerido/{conv.pk}/'
        self.client.post(url + 'mantener/', {'mensaje_id': self.client.get(url).json()['mensaje_id']})
        cache.clear()
        lista = self.client.get('/conversaciones/whatsapp/abiertas/', {'load_conversations': '1', 'sesion': self.wa.pk}, **AJAX)
        self.assertNotIn('ci-cierre-sugerido', json.loads(lista.content)['html'])
        with mock.patch.object(ConversacionWhatsApp, 'cerrar', autospec=True, return_value=True) as cerrar:
            self.assertEqual(ca.cerrar_agradecidas(), 0)
        cerrar.assert_not_called()

    def test_encendido_cierra_tras_el_margen_y_deja_rastro(self):
        from whatsapp.models import ConversacionWhatsApp, NotaInterna, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True, horas_cierre_agradecimiento=2)
        conv = self.agradecida()
        reciente = self.agradecida('593981000801', 'Reciente')
        reciente.mensajes.update(fecha=self.ahora - timedelta(minutes=30))
        reciente.contacto.__class__.objects.filter(pk=reciente.contacto_id).update(fecha_ultimo_mensaje=self.ahora - timedelta(minutes=30))
        mantenida = self.agradecida('593981000802', 'Mantenida')
        ca.mantener_abierta(mantenida, mantenida.mensajes.order_by('-fecha').first().pk)
        registro = []
        with mock.patch.object(ConversacionWhatsApp, 'cerrar', autospec=True, return_value=True) as cerrar:
            cerradas = ca.cerrar_agradecidas(registrar=lambda texto, exito=True: registro.append(texto))
        self.assertEqual(cerradas, 1)
        self.assertEqual([llamada.args[0].pk for llamada in cerrar.call_args_list], [conv.pk])
        self.assertEqual(cerrar.call_args.kwargs, {'enviar_despedida': True, 'respetar_bloqueo_cierre': True})
        self.assertTrue(NotaInterna.objects.filter(conversacion=conv, texto=ca.TEXTO_RASTRO).exists())
        self.assertIn('cerrada automáticamente: el cliente agradeció', registro[0])

    def test_no_cierra_si_llego_un_mensaje_o_se_mantuvo_abierta_tras_evaluar(self):
        from whatsapp.models import ConversacionWhatsApp, MensajeWhatsApp, NotaInterna, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        conv = self.agradecida()
        conv.refresh_from_db()
        ultimo = conv.mensajes.order_by('-fecha', '-id').first()
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=conv.contacto.contacto_numero, mensaje='Una cosa más',
                                       tipo='texto', fecha=self.ahora)
        with mock.patch.object(ConversacionWhatsApp, 'cerrar', autospec=True, return_value=True) as cerrar:
            self.assertFalse(ca.cerrar_si_sigue_igual(conv, ultimo.pk, ultimo.pk))
            nuevo = conv.mensajes.order_by('-fecha', '-id').first()
            ca.mantener_abierta(conv, nuevo.pk)
            self.assertFalse(ca.cerrar_si_sigue_igual(conv, nuevo.pk, nuevo.pk))
            ConversacionWhatsApp.objects.filter(pk=conv.pk).update(estado_conversacion=1)
            self.assertFalse(ca.cerrar_si_sigue_igual(conv, nuevo.pk, ultimo.pk))
            ConversacionWhatsApp.objects.filter(pk=conv.pk).update(estado_conversacion=0)
            SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=False)
            self.assertFalse(ca.cerrar_si_sigue_igual(conv, nuevo.pk, ultimo.pk))
            SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
            self.assertTrue(ca.cerrar_si_sigue_igual(conv, nuevo.pk, ultimo.pk))
        self.assertEqual(cerrar.call_count, 1)
        self.assertEqual(NotaInterna.objects.filter(conversacion=conv, texto=ca.TEXTO_RASTRO).count(), 1)

    def test_el_interruptor_no_se_apaga_si_el_formulario_no_lo_trae(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        self.client.post('/whatsapp/sesiones/', {'action': 'editar', 'id': self.wa.pk, 'nombre': 'Ventas 3p', 'modo_bot': 'ninguno'}, **AJAX)
        self.assertTrue(SesionWhatsApp.objects.get(pk=self.wa.pk).cerrar_al_agradecer)
        self.client.post('/whatsapp/sesiones/', {'action': 'editar', 'id': self.wa.pk, 'nombre': 'Ventas 3p', 'modo_bot': 'ninguno',
                                                 'cierre_agradecer_en_formulario': '1'}, **AJAX)
        self.assertFalse(SesionWhatsApp.objects.get(pk=self.wa.pk).cerrar_al_agradecer)

    def test_no_cierra_asignada_ni_con_flujo_esperando_ni_tras_una_oferta(self):
        from crm.models import DepartamentoChatBot, EstadoFlujoChatbot, OpcionDepartamentoChatBot
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        asignada = self.agradecida('593981000901', 'Asignada', asignado=self.asesor)
        con_flujo = self.agradecida('593981000902', 'Con flujo')
        oferta = self.conversacion(self.wa, '593981000903', 'Oferta', [('c', 'Quiero una cita', ''),
                                   ('n', '¿Te reservo la cita para el jueves a las 10?', 'leido'), ('c', 'dale, gracias', '')])
        departamento = DepartamentoChatBot.objects.create(nombre='Ventas')
        nodo = OpcionDepartamentoChatBot.objects.create(departamento=departamento, nombre='¿Qué talla?', tipo_nodo='pregunta')
        EstadoFlujoChatbot.objects.create(conversacion=con_flujo, nodo_actual=nodo, finalizado=False)
        oferta.refresh_from_db()
        self.assertFalse(ca.evaluar(oferta)['sugerir'])
        asignada.refresh_from_db()
        self.assertTrue(ca.evaluar(asignada)['sugerir'])
        with mock.patch.object(ConversacionWhatsApp, 'cerrar', autospec=True, return_value=True) as cerrar:
            self.assertEqual(ca.cerrar_agradecidas(), 0)
        cerrar.assert_not_called()

    def test_despedida_enviado_se_guarda_apenas_sale(self):
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(mensaje_despedida='¡Gracias por escribirnos!')
        conv = self.agradecida()
        conv.refresh_from_db()
        servicio = mock.MagicMock()
        servicio.send_text_message.return_value = {'success': True, 'message_id': 'wamid.1'}
        with mock.patch('whatsapp.services.get_whatsapp_service', return_value=servicio), \
                mock.patch.object(ConversacionWhatsApp, 'resumir_conversacion'), \
                mock.patch('crm.models.ReglaFinConversacion.para_sesion', return_value=None), \
                mock.patch.object(ConversacionWhatsApp, 'save', side_effect=RuntimeError('falla al guardar el cierre')):
            with self.assertRaises(RuntimeError):
                conv.cerrar(enviar_despedida=True)
        servicio.send_text_message.assert_called_once()
        conv.refresh_from_db()
        self.assertTrue(conv.despedida_enviado)
        self.assertFalse(conv.conversacion_finalizada)

    def test_marca_reciente_en_curso_y_despedida_segun_despedida_enviado(self):
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        conv = self.agradecida()
        conv.refresh_from_db()
        ultimo = conv.mensajes.order_by('-fecha', '-id').first()
        ConversacionWhatsApp.objects.filter(pk=conv.pk).update(agradece_cierre_en=timezone.now() - timedelta(minutes=2))
        with mock.patch.object(ConversacionWhatsApp, 'cerrar', autospec=True, return_value=True) as cerrar:
            self.assertFalse(ca.cerrar_si_sigue_igual(conv, ultimo.pk, ultimo.pk))
            cerrar.assert_not_called()
            ConversacionWhatsApp.objects.filter(pk=conv.pk).update(agradece_cierre_en=timezone.now() - timedelta(minutes=30))
            self.assertTrue(ca.cerrar_si_sigue_igual(conv, ultimo.pk, ultimo.pk))
        self.assertIs(cerrar.call_args.kwargs['enviar_despedida'], True)

    def test_cierre_fuera_del_bloqueo_y_sin_segunda_despedida_si_falla(self):
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(cerrar_al_agradecer=True)
        conv = self.agradecida()
        conv.refresh_from_db()
        ultimo = conv.mensajes.order_by('-fecha', '-id').first()
        base = len(connection.savepoint_ids)
        dentro = []

        def falla_tras_enviar(instancia, **kwargs):
            dentro.append((len(connection.savepoint_ids), kwargs['enviar_despedida']))
            if len(dentro) == 1:
                ConversacionWhatsApp.objects.filter(pk=instancia.pk).update(despedida_enviado=True)
                raise RuntimeError('se cayó después de enviar la despedida')
            return True

        with mock.patch.object(ConversacionWhatsApp, 'cerrar', autospec=True, side_effect=falla_tras_enviar):
            with self.assertRaises(RuntimeError):
                ca.cerrar_si_sigue_igual(conv, ultimo.pk, ultimo.pk)
            conv.refresh_from_db()
            self.assertIsNotNone(conv.agradece_cierre_en)
            ConversacionWhatsApp.objects.filter(pk=conv.pk).update(agradece_cierre_en=timezone.now() - timedelta(minutes=30))
            self.assertTrue(ca.cerrar_si_sigue_igual(conv, ultimo.pk, ultimo.pk))
        self.assertEqual(dentro, [(base, True), (base, False)])

    def test_ajuste_solo_lo_cambia_el_dueno_y_valida_el_margen(self):
        from whatsapp.models import SesionWhatsApp
        base = {'action': 'editar', 'id': self.wa.pk, 'nombre': 'Ventas 3p', 'modo_bot': 'ninguno'}
        base['cierre_agradecer_en_formulario'] = '1'
        respuesta = self.client.post('/whatsapp/sesiones/', {**base, 'cerrar_al_agradecer': 'on', 'horas_cierre_agradecimiento': '99'}, **AJAX)
        self.assertTrue(json.loads(respuesta.content)[0]['error'])
        self.client.post('/whatsapp/sesiones/', {**base, 'cerrar_al_agradecer': 'on', 'horas_cierre_agradecimiento': '4'}, **AJAX)
        self.wa.refresh_from_db()
        self.assertEqual((self.wa.cerrar_al_agradecer, self.wa.horas_cierre_agradecimiento), (True, 4))
        self.client.force_login(self.asesor)
        self.client.post('/whatsapp/sesiones/', {**base, 'horas_cierre_agradecimiento': '9'}, **AJAX)
        self.assertEqual(SesionWhatsApp.objects.get(pk=self.wa.pk).horas_cierre_agradecimiento, 4)


class FichaTest(ConDatos):
    def setUp(self):
        super().setUp()
        parche = mock.patch('core.funciones.log')
        self.log = parche.start()
        self.addCleanup(parche.stop)
        self.conv = self.agradecida()
        self.conv_ig = self.conversacion(self.ig, '17841400000000123', 'sofia.ig', [('c', 'hola', '')], canal='instagram')

    def campo(self, conv, campo, valor, cliente=None):
        return (cliente or self.client).post(f'/whatsapp/ficha-contacto/{conv.pk}/campo/', {'campo': campo, 'valor': valor})

    def ficha(self, conv, **consulta):
        respuesta = self.client.get(f'/whatsapp/ficha-contacto/{conv.pk}/', consulta)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()['html']

    def test_ficha_de_la_duena_con_bloques_editables_y_bandera(self):
        html = self.ficha(self.conv)
        for texto in ('data-fch-campo="nombre"', 'data-fch-asesor', 'Asesor3P', 'Registrar cliente',
                      'iti__flag iti__ec', 'aria-label="Ecuador"', 'Historial resumido', 'Ver ficha completa',
                      f'/whatsapp/contacto/?id={self.conv.contacto_id}', 'Añadir al pipeline', 'Citas'):
            self.assertIn(texto, html)
        self.assertNotIn('data-fch-campo="telefono"', html)
        self.assertIn('data-fch-campo="telefono"', self.ficha(self.conv_ig))

    def test_bloques_segun_rol_del_asesor(self):
        self.client.force_login(self.asesor)
        html = self.ficha(self.conv)
        for oculto in ('data-fch-campo="nombre"', 'data-fch-asesor', 'Añadir al pipeline', 'Registrar cliente', 'Citas'):
            self.assertNotIn(oculto, html)
        respuesta = self.campo(self.conv, 'nombre', 'Otro nombre')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('Tu rol no puede editar contactos', respuesta.json()['message'])

    def test_guardar_nombre_con_auditoria_e_invalidacion_de_cache(self):
        self.ficha(self.conv)
        with CaptureQueriesContext(connection) as fresca:
            self.ficha(self.conv, fresca='1')
        with CaptureQueriesContext(connection) as cacheada:
            self.ficha(self.conv)
        self.assertLess(len(cacheada), len(fresca))
        self.assertFalse([q for q in cacheada.captured_queries if 'whatsapp_etiquetacontacto' in q['sql']])
        respuesta = self.campo(self.conv, 'nombre', '  Lucía   Pérez ')
        self.assertEqual(respuesta.json(), {'error': False, 'campo': 'nombre', 'valor': 'Lucía Pérez'})
        self.conv.contacto.refresh_from_db()
        self.assertEqual(self.conv.contacto.contacto_nombre, 'Lucía Pérez')
        self.assertIn('Lucía Pérez', self.ficha(self.conv))
        self.assertIn('nombre «Lucia Gracias» → «Lucía Pérez»', self.log.call_args[0][0])
        self.assertEqual(self.campo(self.conv, 'nombre', '   ').status_code, 400)
        self.assertEqual(self.campo(self.conv, 'status', '0').status_code, 400)

    def test_telefono_solo_en_redes_sociales_y_validado(self):
        respuesta = self.campo(self.conv, 'telefono', '+593 99 999 9999')
        self.assertEqual(respuesta.status_code, 400)
        self.conv.contacto.refresh_from_db()
        self.assertEqual(self.conv.contacto.numero_telefono, '593981000001')
        self.assertEqual(self.campo(self.conv_ig, 'telefono', '12ab').status_code, 400)
        self.assertEqual(self.campo(self.conv_ig, 'telefono', '+593 (98) 765-4321').json()['valor'], '+593987654321')
        self.conv_ig.contacto.refresh_from_db()
        self.assertEqual(self.conv_ig.contacto.contacto_numero, '17841400000000123')
        self.assertEqual(self.conv_ig.contacto.numero_telefono, '17841400000000123')
        self.assertEqual(self.conv_ig.contacto.telefono_contacto, '+593987654321')
        self.assertIn('aria-label="Ecuador"', self.ficha(self.conv_ig, fresca='1'))
        self.assertEqual(self.campo(self.conv_ig, 'telefono', '').json()['valor'], '')
        self.conv_ig.contacto.refresh_from_db()
        self.assertEqual((self.conv_ig.contacto.telefono_contacto, self.conv_ig.contacto.numero_telefono), ('', '17841400000000123'))

    def test_telefono_de_red_social_nunca_cambia_el_identificador(self):
        from crm.models import Cliente
        from whatsapp.models import Contacto
        heredado = self.conversacion(self.ig, '17841400000000777', 'canal heredado', [('c', 'hola', '')], canal='whatsapp')
        contacto = heredado.contacto
        contacto.save()
        contacto.refresh_from_db()
        identidad = (contacto.from_number, contacto.contacto_numero, contacto.numero_telefono)
        vecino = Contacto.objects.create(sesion=self.ig, from_number='593987654321', contacto_numero='593987654321',
                                         contacto_nombre='Vecino', numero_telefono='593987654321', canal='instagram')
        Cliente.objects.create(cedula='0911111111', nombres='Vecino', email='vecino@correo.com', contacto_origen=vecino,
                               usuario_creacion=self.duena, sesion_origen=self.ig)
        self.assertEqual(self.campo(heredado, 'telefono', '+593 98 765 4321').status_code, 200)
        self.assertEqual(self.campo(heredado, 'nombre', 'Nombre nuevo').status_code, 200)
        contacto = Contacto.objects.get(pk=contacto.pk)
        self.assertEqual((contacto.from_number, contacto.contacto_numero, contacto.numero_telefono), identidad)
        contacto.save()
        contacto.refresh_from_db()
        self.assertEqual((contacto.from_number, contacto.contacto_numero, contacto.numero_telefono), identidad)
        vecino.refresh_from_db()
        self.assertEqual(vecino.from_number, '593987654321')
        respuesta = self.campo(heredado, 'correo', 'otro@correo.com')
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(Cliente.objects.get(contacto_origen=vecino).email, 'vecino@correo.com')
        servicio = mock.MagicMock()
        servicio.send_text_message.return_value = {'success': True}
        with mock.patch('whatsapp.view_conversaciones.get_whatsapp_service', return_value=servicio), \
                mock.patch('whatsapp.services.get_whatsapp_service', return_value=servicio):
            self.client.post('/conversaciones/instagram/abiertas/', {'action': 'send', 'pk': heredado.pk, 'mensaje': 'Hola'}, **AJAX)
        self.assertTrue(servicio.mock_calls)
        self.assertIn(identidad[0], str(servicio.mock_calls))
        self.assertNotIn('593987654321', str(servicio.mock_calls))

    def test_correo_en_el_cliente_del_crm(self):
        from crm.models import Cliente
        respuesta = self.campo(self.conv, 'correo', 'lucia@correo.com')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('todavía no es cliente', respuesta.json()['message'])
        cliente = Cliente.objects.create(cedula='0102030405', nombres='Lucía', contacto_origen=self.conv.contacto,
                                         usuario_creacion=self.duena, sesion_origen=self.wa)
        self.assertEqual(self.campo(self.conv, 'correo', 'no-es-correo').status_code, 400)
        self.assertEqual(self.campo(self.conv, 'correo', 'lucia@correo.com').status_code, 200)
        cliente.refresh_from_db()
        self.assertEqual(cliente.email, 'lucia@correo.com')
        self.assertIn('lucia@correo.com', self.ficha(self.conv))

    def test_etiquetas_crear_reusar_y_quitar(self):
        from whatsapp.models import EtiquetaContacto
        ajena = EtiquetaContacto.objects.create(nombre='De otro', usuario_creacion=self.ajeno)
        self.assertEqual(self.campo(self.conv, 'etiqueta_agregar', 'Cliente VIP').status_code, 200)
        self.assertEqual(self.campo(self.conv, 'etiqueta_agregar', 'cliente vip').status_code, 200)
        etiquetas = list(self.conv.contacto.etiquetas.all())
        self.assertEqual([e.nombre for e in etiquetas], ['Cliente VIP'])
        self.assertEqual(EtiquetaContacto.objects.filter(nombre__iexact='cliente vip').count(), 1)
        self.assertEqual(self.campo(self.conv, 'etiqueta_agregar', str(ajena.pk)).status_code, 400)
        self.assertEqual(self.campo(self.conv, 'etiqueta_quitar', str(ajena.pk)).status_code, 400)
        self.assertEqual(self.campo(self.conv, 'etiqueta_quitar', str(etiquetas[0].pk)).status_code, 200)
        self.assertFalse(self.conv.contacto.etiquetas.exists())

    def test_idor_contacto_de_otra_cuenta_y_conversacion_de_otro_asesor(self):
        ajena = self.conversacion(self.otra, '593981000901', 'Ajena', [('c', 'hola', '')])
        for campo, valor in (('nombre', 'Hackeado'), ('etiqueta_agregar', 'x'), ('correo', 'a@b.co')):
            self.assertEqual(self.campo(ajena, campo, valor).status_code, 404)
        self.assertEqual(self.client.get(f'/whatsapp/ficha-contacto/{ajena.pk}/').status_code, 404)
        ajena.contacto.refresh_from_db()
        self.assertEqual(ajena.contacto.contacto_nombre, 'Ajena')
        self.client.force_login(self.ajeno)
        self.assertEqual(self.campo(self.conv, 'nombre', 'Hackeado').status_code, 404)
        de_la_duena = self.conversacion(self.wa, '593981000902', 'De la duena', [('c', 'hola', '')], asignado=self.duena)
        self.client.force_login(self.asesor)
        self.assertEqual(self.client.get(f'/whatsapp/ficha-contacto/{de_la_duena.pk}/').status_code, 404)
        self.assertEqual(self.campo(de_la_duena, 'nombre', 'Hackeado').status_code, 404)
        self.conv.contacto.refresh_from_db()
        self.assertEqual(self.conv.contacto.contacto_nombre, 'Lucia Gracias')

    def test_telefono_escrito_llega_a_las_lecturas(self):
        from crm import funciones_cliente
        from whatsapp import api_rest, contactos_unificados, historial_contacto
        from whatsapp.banderas import telefono_para_mostrar
        self.assertEqual(self.campo(self.conv_ig, 'telefono', '+593 98 765 4321').status_code, 200)
        contacto = self.conv_ig.contacto.__class__.objects.select_related('sesion').get(pk=self.conv_ig.contacto_id)
        self.assertEqual(telefono_para_mostrar(contacto), '+593987654321')
        self.assertEqual(telefono_para_mostrar(self.conv.contacto), '593981000001')
        serializado = api_rest._ser_contacto(contacto)
        self.assertEqual(serializado['numero'], '17841400000000123')
        self.assertEqual(serializado['telefono_contacto'], '+593987654321')
        fila = contactos_unificados.fila(contacto, {'instagram': 'instagram'}, [])
        self.assertEqual(fila['detalle'], '+593987654321')
        with open(funciones_cliente.__file__, encoding='utf-8') as archivo:
            self.assertIn('telefono = _str(telefono_para_mostrar(contacto))', archivo.read())
        mismo = self.conversacion(self.wa, '593987654321', 'Misma persona por WhatsApp', [('c', 'hola', '')])
        relacionados = {c.pk for c in historial_contacto.contactos_relacionados(contacto, self.duena)}
        self.assertNotIn(mismo.contacto_id, relacionados)
        self.assertEqual((contacto.from_number, contacto.contacto_numero), ('17841400000000123', '17841400000000123'))

    def test_csrf_y_metodo(self):
        estricto = Client(enforce_csrf_checks=True)
        estricto.force_login(self.duena)
        self.assertEqual(self.campo(self.conv, 'nombre', 'Sin token', cliente=estricto).status_code, 403)
        self.assertEqual(estricto.post(f'/whatsapp/cierre-sugerido/{self.conv.pk}/mantener/', {'mensaje_id': '1'}).status_code, 403)
        self.assertEqual(self.client.get(f'/whatsapp/ficha-contacto/{self.conv.pk}/campo/').status_code, 405)

    def test_hilo_lleva_la_bandera_para_la_cabecera(self):
        respuesta = self.client.get('/conversaciones/whatsapp/abiertas/', {'action': 'ver_mensajes', 'pk': self.conv.pk}, **AJAX)
        html = json.loads(respuesta.content)['html']
        self.assertIn('data-pais-iso="ec" data-pais-nombre="Ecuador"', html)


class MigracionTest(SimpleTestCase):
    def test_migracion_igual_al_modelo(self):
        from django.db.migrations.loader import MigrationLoader
        from whatsapp.models import SesionWhatsApp
        estado = MigrationLoader(None, ignore_no_migrations=True).project_state(('whatsapp', '0091_cierre_al_agradecer'))
        modelo = estado.models[('whatsapp', 'sesionwhatsapp')]
        for nombre in ('cerrar_al_agradecer', 'horas_cierre_agradecimiento'):
            self.assertEqual(modelo.fields[nombre].deconstruct()[1:], SesionWhatsApp._meta.get_field(nombre).deconstruct()[1:])
        from whatsapp.models import Contacto, ConversacionWhatsApp
        for modelo_real, campos in ((ConversacionWhatsApp, ('agradece_mensaje_id', 'agradece_veredicto', 'agradece_mantener_id',
                                                            'agradece_cierre_en', 'agradece_reintentar_en')),
                                    (Contacto, ('telefono_contacto',))):
            de_migracion = estado.models[('whatsapp', modelo_real._meta.model_name)]
            for nombre in campos:
                self.assertEqual(de_migracion.fields[nombre].deconstruct()[1:], modelo_real._meta.get_field(nombre).deconstruct()[1:])


class ArchivosTest(SimpleTestCase):
    def test_reglas_de_la_casa(self):
        plantillas = ('whatsapp/templates/whatsapp/conversaciones/_ficha_contacto.html',
                      'whatsapp/templates/whatsapp/conversaciones/conversacion_item.html')
        for ruta in plantillas:
            contenido = leer(ruta)
            for prohibido in ('{#', '<!--', '<style', '|safe', 'btn-outline', '{% static'):
                self.assertNotIn(prohibido, contenido, (ruta, prohibido))
        self.assertNotIn('style="', leer(plantillas[0]))
        css = leer('static/css/whatsapp/ficha_contacto.css')
        js = leer('static/js/whatsapp/ficha_contacto.js')
        self.assertNotIn('/*', css)
        self.assertNotRegex(js, r'(^|[^:\'"])//|/\*')
        self.assertNotIn('btn-outline', js)
        self.assertIn("window.localStorage.getItem(CLAVE_PLEGADA)", js)
        modulo = leer('whatsapp/cierre_agradecimiento.py')
        self.assertNotIn('from django.core.cache import cache', modulo)
        self.assertNotIn('estado_compartido', modulo)
        self.assertIn('agradece_mantener_id=int(mensaje_id)', modulo)
        self.assertEqual(js.count('try {'), 2)
        self.assertNotRegex(css + js + leer(plantillas[0]), r'\bvos\b|ten[eé]s\b|pod[eé]s\b|quer[eé]s\b')
        for ruta in ('listado', 'listado_expirado', 'listado_pendiente_reconexion'):
            contenido = leer(f'whatsapp/templates/whatsapp/conversaciones/{ruta}.html')
            self.assertIn('/static/telinput/css/intlTelInput.min.css?v1.0', contenido)
        modal = leer('whatsapp/templates/whatsapp/sesiones/_modal_editar.html')
        self.assertIn('Cerrar automáticamente estas conversaciones', modal)
        self.assertRegex(leer('whatsapp/templates/whatsapp/conversaciones/_ficha_contacto.html'),
                         r'btn btn-secondary btn-sm" data-fch-cancelar')

    def test_textos_js_dados_de_alta(self):
        from seguridad import idioma
        textos = set(re.findall(r"fcT\('(.*?)'\)", leer('static/js/whatsapp/ficha_contacto.js')))
        self.assertTrue(textos)
        self.assertEqual(sorted(textos - set(idioma.TEXTOS_JS)), [])

    def test_la_ia_es_el_ultimo_paso_del_cron(self):
        cron = leer('cron_jobs/enviar_mensaje_despedida.py')
        self.assertGreater(cron.index('clasificar_dudosas()'), cron.index('_cerrar_lote(higienicas'))
        self.assertGreater(cron.index('clasificar_dudosas()'), cron.index('cerrar_agradecidas(registrar'))
        self.assertGreater(cron.index('clasificar_dudosas()'), cron.index("'Sin conversaciones pendientes de cerrar'"))
        self.assertEqual(ca.TIEMPO_MAXIMO_IA_SEG, 15)
        self.assertLessEqual(ca.PRESUPUESTO_IA_SEG, 90)
        self.assertNotIn('usar_ia=True', leer('whatsapp/cierre_agradecimiento.py').split('def cerrar_agradecidas')[1])

    def test_documentado(self):
        doc = leer('.ai/docs/conversaciones.md')
        for texto in ('Bandeja de tres paneles', 'cierre_agradecimiento', 'ficha_edicion', 'banderas.py'):
            self.assertIn(texto, doc)
