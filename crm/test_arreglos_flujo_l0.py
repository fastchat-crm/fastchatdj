"""Arreglos de flujos del lote 0 (estudio GHL 2026-12-05, §6.C): F1+F8 modo híbrido, F2 liberar el handoff cuando el
bot vuelve a atender, F3 handoff sin asesor disponible. SQLite en memoria, WhatsApp simulado y Redis falso:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_arreglos_flujo_l0
"""
import os
from datetime import timedelta
from html.parser import HTMLParser
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import RequestFactory, TestCase  # noqa: E402
from django.utils import timezone  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import motor_flujo_chatbot as motor_mod  # noqa: E402
from crm import reanudar_flujos  # noqa: E402
from crm.models import ConexionNodoChatbot, DepartamentoChatBot, EstadoFlujoChatbot, OpcionDepartamentoChatBot  # noqa: E402
from seguridad.models import Notificacion  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp import procesar_mensaje as pm  # noqa: E402
from whatsapp.models import (Contacto, ConversacionWhatsApp, HorarioAtencion, MensajeWhatsApp,  # noqa: E402
                             PerfilSesionWhatsApp, SesionWhatsApp, TrazaMensajeIA)
from whatsapp.test_bandeja_pausadas import ConDatos  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

PREGUNTA = '¿Cómo te llamas?'
NUMERO = '593990000777@s.whatsapp.net'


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
    def __init__(self):
        self.enviados = []

    def send_text_message(self, session_id, to, texto, *args, **kwargs):
        self.enviados.append(texto)
        return {'success': True, 'message_id': f'out-{len(self.enviados)}'}

    def __getattr__(self, nombre):
        return lambda *a, **k: {'success': True}


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create_user(username='dueno_fl0', password='x', is_staff=True)
        cls.ana = Usuario.objects.create_user(username='ana_fl0', password='x', is_staff=True, first_name='Ana')
        cls.sesion = SesionWhatsApp.objects.create(nombre='Óptica Mirada', numero='593990000000', session_id='uuid-fl0',
                                                   proveedor='baileys', usuario=cls.dueno, estado='conectado',
                                                   modo_bot='tradicional', horas_reactivar_bot=12)
        cls.depto = DepartamentoChatBot.objects.create(nombre='Ventas', palabras_clave='lentes\ncotizar')
        cls.sesion.departamentos.add(cls.depto)
        SesionWhatsApp.objects.filter(pk=cls.sesion.pk).update(departamento_default=cls.depto)
        crear = OpcionDepartamentoChatBot.objects.create
        cls.pregunta = crear(departamento=cls.depto, nombre='Nombre', tipo_nodo='pregunta', es_inicio=True,
                             respuesta=PREGUNTA, config={'pregunta': PREGUNTA}, variable_destino='nombre')
        cls.handoff = crear(departamento=cls.depto, nombre='Pasar a asesor', tipo_nodo='handoff',
                            respuesta='Te paso con un asesor.')
        cls.sin = crear(departamento=cls.depto, nombre='Sin asesores', tipo_nodo='fin', respuesta='Déjanos tu correo.')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.pregunta, nodo_destino=cls.handoff, etiqueta='')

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

    def modo(self, modo):
        SesionWhatsApp.objects.filter(pk=self.sesion.pk).update(modo_bot=modo)

    def contacto(self, numero=NUMERO):
        return Contacto.objects.get_or_create(sesion=self.sesion, from_number=numero,
                                              defaults={'contacto_numero': numero.split('@')[0]})[0]

    def conversacion(self, mensajes_previos=0, **campos):
        contacto = self.contacto()
        conv = ConversacionWhatsApp.objects.create(contacto=contacto, ai_activo=campos.pop('ai_activo', True),
                                                   bienvenida_enviado=True, **campos)
        for i in range(mensajes_previos):
            MensajeWhatsApp.objects.create(conversacion=conv, remitente=contacto.from_number, mensaje=f'previo {i}',
                                           fecha=timezone.now() - timedelta(minutes=30 - i))
        return conv

    def turno(self, conv, texto):
        """Un turno del motor como lo llama el webhook: el entrante ya está guardado."""
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=conv.contacto.from_number, mensaje=texto,
                                       fecha=timezone.now())
        sesion = SesionWhatsApp.objects.get(pk=self.sesion.pk)
        conv.refresh_from_db()
        return motor_mod.procesar_mensaje_tradicional(sesion, conv, conv.contacto, texto)

    def entrante(self, texto, mid):
        """Mensaje completo por el webhook (`process_incoming_message`, formato Baileys)."""
        sesion = SesionWhatsApp.objects.get(pk=self.sesion.pk)
        # Sin 'timestamp': con uno entero el webhook arma una fecha con zona, que SQLite rechaza con USE_TZ=False.
        evento = {'id': mid, 'from': NUMERO, 'pushName': 'Cliente',
                  'message': {'conversation': texto}}
        return pm.process_incoming_message(sesion, evento, mock.Mock())

    def estado(self, conv):
        return EstadoFlujoChatbot.objects.get(conversacion=conv)

    def en_handoff(self, conv):
        return EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=self.depto, nodo_actual=self.handoff,
                                                 en_handoff=True)

    def con_asesor(self):
        PerfilSesionWhatsApp.objects.create(sesion=self.sesion, usuario=self.ana, rol='asesor')


class Hibrido(Base):
    """F1: en 'hibrido' el motor salía sin hacer nada (`!= 'tradicional'`) y todo lo contestaba la IA."""

    def setUp(self):
        super().setUp()
        self.modo('hibrido')

    def test_primer_mensaje_corre_el_flujo(self):
        r = self.turno(self.conversacion(), 'hola')
        self.assertTrue(r.manejado)
        self.assertEqual(self.servicio.enviados, [PREGUNTA])

    def test_flujo_en_curso_sigue_aunque_no_sea_el_primer_mensaje(self):
        self.con_asesor()
        conv = self.conversacion()
        self.turno(conv, 'hola')
        r = self.turno(conv, 'Rosa')
        self.assertTrue(r.manejado and r.handoff)
        self.assertEqual(self.estado(conv).variables.get('nombre'), 'Rosa')

    def test_sin_flujo_ni_palabra_clave_contesta_la_ia(self):
        conv = self.conversacion(mensajes_previos=2)
        r = self.turno(conv, '¿abren el domingo?')
        self.assertFalse(r.manejado)
        self.assertEqual(self.servicio.enviados, [])

    def test_palabra_clave_o_menu_arrancan_el_flujo(self):
        for texto in ('Quiero COTIZAR unos lentes', 'menu'):
            with self.subTest(texto=texto):
                self.servicio.enviados = []
                r = self.turno(self.conversacion(mensajes_previos=2), texto)
                self.assertTrue(r.manejado)
                self.assertEqual(self.servicio.enviados, [PREGUNTA])

    def test_flujo_terminado_devuelve_la_palabra_a_la_ia(self):
        conv = self.conversacion(mensajes_previos=2)
        EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=self.depto, finalizado=True)
        self.assertFalse(self.turno(conv, 'gracias').manejado)

    def test_espera_se_reanuda_en_hibrido(self):
        conv = self.conversacion()
        EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=self.depto, nodo_actual=self.sin,
                                          reanudar_en=timezone.now() - timedelta(seconds=1))
        reanudar_flujos.reanudar_vencidos(ahora=timezone.now())
        self.assertEqual(self.servicio.enviados, ['Déjanos tu correo.'])

    def test_webhook_primer_mensaje_lo_atiende_el_flujo(self):
        respuesta = self.entrante('hola', 'MID-H1')
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b'"modo": "hibrido"', respuesta.content)
        self.assertEqual(self.servicio.enviados, [PREGUNTA])

    def test_webhook_sin_disparador_pasa_a_la_ia(self):
        conv = self.conversacion(mensajes_previos=2)
        self.entrante('¿abren el domingo?', 'MID-H2')
        self.assertNotIn(PREGUNTA, self.servicio.enviados)
        self.assertTrue(TrazaMensajeIA.objects.filter(conversacion=conv, etapa='hibrido_fallback_ia').exists())


class GuardarDepartamentosHibrido(Base):
    """F8: el modal de la cuenta no guardaba departamentos en 'hibrido'."""

    def test_hibrido_guarda_departamentos_y_entrada(self):
        from whatsapp import view_sesiones
        otro = DepartamentoChatBot.objects.create(nombre='Soporte', usuario_creacion=self.dueno)
        self.depto.usuario_creacion = self.dueno
        self.depto.save(update_fields=['usuario_creacion'])
        req = RequestFactory().post('/whatsapp/sesiones/', {
            'id': self.sesion.pk, 'nombre': 'Óptica Mirada', 'modo_bot': 'hibrido',
            'departamentos': [self.depto.pk, otro.pk], 'departamento_default': otro.pk})
        req.user = self.dueno
        with mock.patch.object(view_sesiones, 'log'):
            respuesta = view_sesiones._accion_editar(req)
        self.assertIn(b'"error": false', respuesta.content)
        sesion = SesionWhatsApp.objects.get(pk=self.sesion.pk)
        self.assertEqual((sesion.modo_bot, sesion.departamento_default_id), ('hibrido', otro.pk))
        self.assertEqual(set(sesion.departamentos.values_list('id', flat=True)), {self.depto.pk, otro.pk})


class Formulario(HTMLParser):
    """Lo que el navegador enviaría al guardar el formulario tal como se abre."""

    def __init__(self):
        super().__init__()
        self.datos, self._select, self._textarea, self._opcion = {}, None, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'input' and a.get('name'):
            if a.get('type') in ('checkbox', 'radio'):
                if 'checked' in a:
                    self.datos.setdefault(a['name'], []).append(a.get('value', 'on'))
            else:
                self.datos.setdefault(a['name'], []).append(a.get('value', ''))
        elif tag == 'select':
            self._select = a.get('name')
            self._primera = None
        elif tag == 'option' and self._select:
            valor = a.get('value', '')
            if self._primera is None:
                self._primera = valor
            if 'selected' in a:
                self.datos.setdefault(self._select, []).append(valor)
        elif tag == 'textarea':
            self._textarea = a.get('name')
            self.datos.setdefault(self._textarea, []).append('')

    def handle_endtag(self, tag):
        if tag == 'select' and self._select:
            if self._select not in self.datos and self._primera is not None:
                self.datos[self._select] = [self._primera]
            self._select = None
        elif tag == 'textarea':
            self._textarea = None

    def handle_data(self, data):
        if self._textarea:
            self.datos[self._textarea][-1] += data


class ModalModificarHibrido(Base):
    """El modal «Modificar» no ofrecía «Híbrido»: al abrir una cuenta híbrida quedaba elegida «Sin bot» y guardar sin
    cambios la dejaba sin bot."""

    def setUp(self):
        super().setUp()
        self.modo('hibrido')
        self.depto.usuario_creacion = self.dueno
        self.depto.save(update_fields=['usuario_creacion'])

    def abrir(self):
        import json
        from whatsapp import view_sesiones
        from django.contrib.sessions.backends.db import SessionStore
        req = RequestFactory().get('/whatsapp/sesiones/', {'pk': self.sesion.pk})
        req.user, req.session = self.dueno, SessionStore()
        cuerpo = json.loads(view_sesiones._get_partial(req, 'editar_modal').content)
        self.assertTrue(cuerpo['ok'])
        return cuerpo['html']

    def guardar(self, datos):
        from whatsapp import view_sesiones
        req = RequestFactory().post('/whatsapp/sesiones/', datos)
        req.user = self.dueno
        with mock.patch.object(view_sesiones, 'log'):
            return view_sesiones._accion_editar(req)

    def test_abrir_deja_hibrido_elegido_y_guardar_conserva_el_modo(self):
        html = self.abrir()
        self.assertIn('<option value="hibrido" selected>Flujo y después IA</option>', html)
        self.assertIn("Primero el flujo del departamento; lo que el flujo no resuelve lo contesta el agente IA.", html)
        formulario = Formulario()
        formulario.feed(html)
        datos = formulario.datos
        self.assertEqual(datos['modo_bot'], ['hibrido'])
        self.assertEqual(datos['departamentos'], [str(self.depto.pk)])
        datos['id'] = [str(self.sesion.pk)]
        datos['action'] = ['editar']
        respuesta = self.guardar(datos)
        self.assertIn(b'"error": false', respuesta.content)
        sesion = SesionWhatsApp.objects.get(pk=self.sesion.pk)
        self.assertEqual((sesion.modo_bot, sesion.departamento_default_id), ('hibrido', self.depto.pk))
        self.assertEqual(list(sesion.departamentos.values_list('id', flat=True)), [self.depto.pk])

    def test_modo_desconocido_se_rechaza(self):
        respuesta = self.guardar({'id': self.sesion.pk, 'nombre': 'Óptica Mirada', 'modo_bot': 'otro'})
        self.assertIn(b'"error": true', respuesta.content)
        self.assertEqual(SesionWhatsApp.objects.get(pk=self.sesion.pk).modo_bot, 'hibrido')


class LiberarHandoff(Base):
    """F2: botón Bot, quitar el asesor, cierre, reapertura y reactivación por horas ponían `ai_activo=True` pero
    dejaban `en_handoff=True`: el flujo quedaba mudo para siempre."""

    def test_motor_libera_si_el_bot_ya_esta_activo(self):
        conv = self.conversacion(mensajes_previos=1)
        self.en_handoff(conv)
        r = self.turno(conv, 'hola')
        self.assertFalse(r.handoff)
        self.assertEqual(self.servicio.enviados, [PREGUNTA])
        self.assertFalse(self.estado(conv).en_handoff)

    def test_motor_sigue_callado_con_el_bot_pausado(self):
        conv = self.conversacion(ai_activo=False)
        self.en_handoff(conv)
        r = self.turno(conv, 'hola')
        self.assertTrue(r.handoff and not r.manejado)
        self.assertEqual(self.servicio.enviados, [])
        self.assertTrue(self.estado(conv).en_handoff)

    def test_ayudante(self):
        conv = self.conversacion()
        self.assertFalse(motor_mod.liberar_handoff(conv))
        self.en_handoff(conv)
        self.assertTrue(motor_mod.liberar_handoff(conv))
        estado = self.estado(conv)
        self.assertEqual((estado.en_handoff, estado.finalizado), (False, True))

    def test_reactivacion_por_horas(self):
        conv = self.conversacion(ai_activo=False, asignado_a=self.ana)
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=NUMERO, mensaje='gracias',
                                       fecha=timezone.now() - timedelta(hours=13))
        self.en_handoff(conv)
        self.entrante('hola de nuevo', 'MID-F2A')
        conv.refresh_from_db()
        self.assertTrue(conv.ai_activo)
        self.assertFalse(self.estado(conv).en_handoff)
        self.assertEqual(self.servicio.enviados, [PREGUNTA])
        self.assertTrue(TrazaMensajeIA.objects.filter(conversacion=conv,
                                                      detalle__contains='bot_reactivado_por_inactividad').exists())

    def test_reapertura_de_resuelta(self):
        conv = self.conversacion(ai_activo=False, estado_atencion='resuelta')
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=NUMERO, mensaje='ok', fecha=timezone.now())
        self.en_handoff(conv)
        self.entrante('otra consulta', 'MID-F2B')
        self.assertFalse(self.estado(conv).en_handoff)
        self.assertEqual(self.servicio.enviados, [PREGUNTA])

    def test_cerrar_la_conversacion(self):
        conv = self.conversacion(ai_activo=False)
        self.en_handoff(conv)
        with mock.patch.object(ConversacionWhatsApp, 'resumir_conversacion'):
            self.assertTrue(conv.cerrar(enviar_despedida=False))
        self.assertFalse(self.estado(conv).en_handoff)


class LiberarHandoffBandeja(ConDatos):
    """F2 en la bandeja: botón Bot y quitar el asesor."""
    ABIERTAS = '/conversaciones/whatsapp/abiertas/'

    def setUp(self):
        super().setUp()
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(activo=True)

    def estado(self, conv):
        return EstadoFlujoChatbot.objects.create(conversacion=conv, en_handoff=True)

    def test_boton_bot_activa_y_libera(self):
        estado = self.estado(self.abierta)
        respuesta = self.publicar(self.ABIERTAS, action='toggle-bot', id=self.abierta.pk)
        self.assertEqual((respuesta['error'], respuesta['ai_activo']), (False, True))
        estado.refresh_from_db()
        self.assertFalse(estado.en_handoff)

    def test_boton_bot_al_pausar_no_toca_el_handoff(self):
        ConversacionWhatsApp.objects.filter(pk=self.abierta.pk).update(ai_activo=True)
        estado = self.estado(self.abierta)
        respuesta = self.publicar(self.ABIERTAS, action='toggle-bot', id=self.abierta.pk)
        self.assertIs(respuesta['ai_activo'], False)
        estado.refresh_from_db()
        self.assertTrue(estado.en_handoff)

    def test_quitar_el_asesor_libera(self):
        estado = self.estado(self.del_asesor)
        respuesta = self.publicar(self.ABIERTAS, action='asignar-conversacion', pk=self.del_asesor.pk, asignado_a='')
        self.assertIs(respuesta['error'], False)
        estado.refresh_from_db()
        self.assertFalse(estado.en_handoff)


class HandoffSinAsesor(Base):
    """F3: el nodo handoff fijaba `en_handoff` aunque no hubiera asesor: el cliente quedaba sin bot y sin persona."""

    def correr(self, texto='Rosa'):
        conv = self.conversacion()
        EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=self.depto, nodo_actual=self.pregunta)
        r = self.turno(conv, texto)
        conv.refresh_from_db()
        return r, conv, self.estado(conv)

    def test_sin_asesor_no_apaga_el_bot_y_avisa(self):
        r, conv, estado = self.correr()
        self.assertFalse(r.handoff)
        self.assertFalse(estado.en_handoff)
        self.assertTrue(estado.finalizado)
        self.assertIsNone(conv.asignado_a_id)
        self.assertTrue(conv.ai_activo)
        self.assertEqual(self.servicio.enviados, [motor_mod.MENSAJE_SIN_ASESORES])
        self.assertTrue(Notificacion.objects.filter(destinatario=self.dueno, titulo__contains=f'#{conv.id}').exists())
        self.servicio.enviados = []
        self.assertTrue(self.turno(conv, 'hola?').manejado)
        self.assertEqual(self.servicio.enviados, [PREGUNTA])

    def test_fuera_de_horario_usa_el_mensaje_de_la_cuenta(self):
        SesionWhatsApp.objects.filter(pk=self.sesion.pk).update(mensaje_fuera_horario='Abrimos mañana a las 9.')
        hoy = timezone.now().astimezone(timezone.get_current_timezone()).weekday()
        for dia in range(7):
            if abs(dia - hoy) > 1 and abs(dia - hoy) < 6:
                HorarioAtencion.objects.create(sesion=self.sesion, dia_semana=dia,
                                               hora_inicio='09:00', hora_fin='10:00')
        _, _, estado = self.correr()
        self.assertEqual(self.servicio.enviados, ['Abrimos mañana a las 9.'])
        self.assertFalse(estado.en_handoff)

    def test_en_horario_no_usa_el_mensaje_de_fuera_de_horario(self):
        SesionWhatsApp.objects.filter(pk=self.sesion.pk).update(mensaje_fuera_horario='Abrimos mañana a las 9.')
        self.correr()
        self.assertEqual(self.servicio.enviados, [motor_mod.MENSAJE_SIN_ASESORES])

    def test_sigue_por_la_salida_sin_asesores(self):
        ConexionNodoChatbot.objects.create(nodo_origen=self.handoff, nodo_destino=self.sin, etiqueta='sin_asesores')
        r, conv, estado = self.correr()
        self.assertEqual(self.servicio.enviados, ['Déjanos tu correo.'])
        self.assertFalse(estado.en_handoff)
        self.assertTrue(Notificacion.objects.filter(destinatario=self.dueno, titulo__contains=f'#{conv.id}').exists())

    def test_con_asesor_pasa_a_la_persona(self):
        self.con_asesor()
        r, conv, estado = self.correr()
        self.assertTrue(r.handoff and estado.en_handoff)
        self.assertEqual(conv.asignado_a_id, self.ana.id)
        self.assertFalse(conv.ai_activo)
        self.assertIn('Te paso con un asesor.', self.servicio.enviados)
