"""Automatizaciones por dueño (A1, A3), «asignar asesor» (A2) y el punto de guardado de `disparar` (A7), según
`staging_diseno/propuestas/estudio_ghl_conversaciones_flujos_2026-12-05.md` §6. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py automatizacion.test_dueno
"""
import json
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection, transaction  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from automatizacion import motor  # noqa: E402
from automatizacion.models import (ACCION_AGREGAR_ETIQUETA, ACCION_ASIGNAR_ASESOR, ACCION_ENVIAR_WHATSAPP,  # noqa: E402
                                   ACCION_NOTIFICAR, EVENTO_CONTACTO_CREADO, EVENTO_CONVERSACION_INICIADA,
                                   EVENTO_ETIQUETA_AGREGADA, AccionAutomatizacion, Automatizacion,
                                   EjecucionAutomatizacion)
from crm.test_constructor_generar import crear_cliente  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def automatizacion(usuario, evento=EVENTO_CONTACTO_CREADO, tipo=ACCION_NOTIFICAR, **parametros):
    auto = Automatizacion.objects.create(usuario=usuario, nombre=f'{usuario.username} {evento}', evento=evento)
    accion = AccionAutomatizacion.objects.create(automatizacion=auto, tipo=tipo,
                                                 parametros=parametros or {'mensaje': 'Hola'})
    return auto, accion


def ejecuciones(auto):
    return EjecucionAutomatizacion.objects.filter(automatizacion=auto).count()


class _Base(TestCase):
    def setUp(self):
        from whatsapp.models import Contacto
        cache.clear()
        self.a = crear_cliente('auta')
        self.b = crear_cliente('autb')
        self.contacto_a = Contacto.objects.create(sesion=self.a.sesion, contacto_numero='593990000001',
                                                  from_number='593990000001')
        self.contacto_b = Contacto.objects.create(sesion=self.b.sesion, contacto_numero='593990000002',
                                                  from_number='593990000002')


class DispararPorDuenoTest(_Base):
    def test_evento_de_b_no_corre_la_automatizacion_de_a_y_si_la_de_b(self):
        auto_a, _ = automatizacion(self.a.dueno)
        auto_b, _ = automatizacion(self.b.dueno)
        creadas = motor.disparar(EVENTO_CONTACTO_CREADO, {'contacto_id': self.contacto_b.id}, usuario=self.b.dueno)
        self.assertEqual(creadas, 1)
        self.assertEqual((ejecuciones(auto_a), ejecuciones(auto_b)), (0, 1))

    def test_sin_dueno_no_corre_ninguna_y_avisa(self):
        auto_a, _ = automatizacion(self.a.dueno)
        auto_b, _ = automatizacion(self.b.dueno)
        with self.assertLogs('automatizacion.motor', level='WARNING') as registro:
            self.assertEqual(motor.disparar(EVENTO_CONTACTO_CREADO, {'contacto_id': self.contacto_b.id}), 0)
        self.assertIn('sin dueño', registro.output[0])
        self.assertEqual((ejecuciones(auto_a), ejecuciones(auto_b)), (0, 0))

    def test_la_de_un_miembro_corre_con_los_eventos_de_su_dueno_y_no_con_los_de_otro(self):
        auto_asesor, _ = automatizacion(self.a.asesor)
        motor.disparar(EVENTO_CONTACTO_CREADO, {}, usuario=self.b.dueno.pk)
        self.assertEqual(ejecuciones(auto_asesor), 0)
        motor.disparar(EVENTO_CONTACTO_CREADO, {}, usuario=self.a.dueno.pk)
        self.assertEqual(ejecuciones(auto_asesor), 1)

    def test_por_senal_la_etiqueta_y_la_conversacion_de_b_solo_corren_las_de_b(self):
        from whatsapp.models import ConversacionWhatsApp, EtiquetaContacto
        etiqueta_a, _ = automatizacion(self.a.dueno, evento=EVENTO_ETIQUETA_AGREGADA)
        etiqueta_b, _ = automatizacion(self.b.dueno, evento=EVENTO_ETIQUETA_AGREGADA)
        conversacion_a, _ = automatizacion(self.a.dueno, evento=EVENTO_CONVERSACION_INICIADA)
        conversacion_b, _ = automatizacion(self.b.dueno, evento=EVENTO_CONVERSACION_INICIADA)
        self.contacto_b.etiquetas.add(EtiquetaContacto.objects.create(nombre='VIP', usuario_creacion=self.b.dueno))
        ConversacionWhatsApp.objects.create(contacto=self.contacto_b)
        self.assertEqual([ejecuciones(a) for a in (etiqueta_a, etiqueta_b, conversacion_a, conversacion_b)],
                         [0, 1, 0, 1])


class AccionesPorDuenoTest(_Base):
    def test_agregar_etiqueta_usa_la_del_equipo_y_no_toca_contactos_de_otro(self):
        from whatsapp.models import EtiquetaContacto
        EtiquetaContacto.objects.create(nombre='VIP', usuario_creacion=self.b.dueno)  # la primera, de otro cliente
        propia = EtiquetaContacto.objects.create(nombre='VIP', usuario_creacion=self.a.supervisor)
        _, accion = automatizacion(self.a.dueno, tipo=ACCION_AGREGAR_ETIQUETA, etiqueta='vip')
        ok, _ = motor._accion_agregar_etiqueta(accion, {'contacto_id': self.contacto_a.id})
        self.assertTrue(ok)
        self.assertEqual(list(self.contacto_a.etiquetas.all()), [propia])
        ok, _ = motor._accion_agregar_etiqueta(accion, {'contacto_id': self.contacto_b.id})
        self.assertFalse(ok)
        self.assertEqual(list(self.contacto_b.etiquetas.all()), [])

    def test_agregar_etiqueta_no_encuentra_la_de_otro_cliente(self):
        from whatsapp.models import EtiquetaContacto
        EtiquetaContacto.objects.create(nombre='Solo de B', usuario_creacion=self.b.dueno)
        _, accion = automatizacion(self.a.dueno, tipo=ACCION_AGREGAR_ETIQUETA, etiqueta='Solo de B')
        ok, detalle = motor._accion_agregar_etiqueta(accion, {'contacto_id': self.contacto_a.id})
        self.assertFalse(ok)
        self.assertIn('No existe la etiqueta', detalle)
        self.assertEqual(list(self.contacto_a.etiquetas.all()), [])

    def test_notificar_solo_al_equipo_del_dueno(self):
        from seguridad.models import Notificacion
        _, a_otro = automatizacion(self.a.dueno, mensaje='Hola', usuario_id=self.b.dueno.pk)
        self.assertFalse(motor._accion_notificar(a_otro, {})[0])
        self.assertFalse(Notificacion.objects.filter(destinatario=self.b.dueno).exists())
        _, al_asesor = automatizacion(self.a.dueno, mensaje='Hola', usuario_id=self.a.asesor.pk)
        self.assertTrue(motor._accion_notificar(al_asesor, {})[0])
        self.assertTrue(Notificacion.objects.filter(destinatario=self.a.asesor).exists())

    def test_enviar_whatsapp_solo_desde_una_sesion_del_dueno(self):
        _, accion = automatizacion(self.a.dueno, tipo=ACCION_ENVIAR_WHATSAPP, mensaje='Hola')
        servicio = mock.Mock()
        servicio.send_text_message.return_value = {'ok': True}
        with mock.patch('whatsapp.services.get_whatsapp_service', return_value=servicio) as obtener:
            ok, _ = motor._accion_enviar_whatsapp(accion, {'contacto_id': self.contacto_b.id})
            self.assertFalse(ok)
            obtener.assert_not_called()
            ok, _ = motor._accion_enviar_whatsapp(accion, {'contacto_id': self.contacto_a.id})
        self.assertTrue(ok)
        obtener.assert_called_once_with(self.a.sesion)
        servicio.send_text_message.assert_called_once_with(self.a.sesion.session_id, '593990000001', 'Hola')


class AsignarAsesorTest(_Base):
    """A2: `candidatos_ordenados` devuelve pares (usuario, carga); antes se guardaba el par y fallaba siempre."""

    def test_asigna_al_primer_candidato_con_el_asignador_del_chat(self):
        from whatsapp.models import ConversacionWhatsApp
        conversacion = ConversacionWhatsApp.objects.create(contacto=self.contacto_a)
        _, accion = automatizacion(self.a.dueno, tipo=ACCION_ASIGNAR_ASESOR)
        with mock.patch('crm.helpers_asignacion.candidatos_ordenados', return_value=[(self.a.asesor, 0)]), \
                mock.patch('crm.helpers_asignacion.notificar_agente_asignado') as notificar:
            ok, detalle = motor._accion_asignar_asesor(accion, {'conversacion_id': conversacion.id})
        self.assertTrue(ok, detalle)
        conversacion.refresh_from_db()
        self.assertEqual(conversacion.asignado_a, self.a.asesor)
        self.assertFalse(conversacion.ai_activo)
        notificar.assert_called_once()

    def test_sin_candidatos_falla_con_mensaje_claro(self):
        from whatsapp.models import ConversacionWhatsApp
        conversacion = ConversacionWhatsApp.objects.create(contacto=self.contacto_a)
        _, accion = automatizacion(self.a.dueno, tipo=ACCION_ASIGNAR_ASESOR)
        with mock.patch('crm.helpers_asignacion.candidatos_ordenados', return_value=[]):
            self.assertEqual(motor._accion_asignar_asesor(accion, {'conversacion_id': conversacion.id}),
                             (False, 'No hay asesores disponibles.'))

    def test_no_asigna_conversaciones_de_otro_cliente(self):
        from whatsapp.models import ConversacionWhatsApp
        conversacion = ConversacionWhatsApp.objects.create(contacto=self.contacto_b)
        _, accion = automatizacion(self.a.dueno, tipo=ACCION_ASIGNAR_ASESOR)
        with mock.patch('crm.helpers_asignacion.candidatos_ordenados', return_value=[(self.a.asesor, 0)]):
            ok, _ = motor._accion_asignar_asesor(accion, {'conversacion_id': conversacion.id})
        self.assertFalse(ok)
        conversacion.refresh_from_db()
        self.assertIsNone(conversacion.asignado_a_id)


class PuntoDeGuardadoTest(_Base):
    """A7: un error de base dentro de `disparar` no deja inservible la transacción de quien lo llamó."""

    def test_error_de_base_no_rompe_la_transaccion_del_llamador(self):
        from autenticacion.models import Usuario
        automatizacion(self.a.dueno)

        def consulta_rota(**_kwargs):
            # En PostgreSQL un error de base aborta la transacción en curso; SQLite no, así que se marca a mano
            # (`set_rollback`) para reproducir lo que pasa en producción con ATOMIC_REQUESTS.
            transaction.set_rollback(True)
            with connection.cursor() as cursor:
                cursor.execute('SELECT * FROM tabla_que_no_existe')

        with transaction.atomic():
            with mock.patch.object(EjecucionAutomatizacion.objects, 'create', side_effect=consulta_rota):
                self.assertEqual(motor.disparar(EVENTO_CONTACTO_CREADO, {}, usuario=self.a.dueno), 0)
            self.assertTrue(Usuario.objects.filter(pk=self.a.dueno.pk).exists())


class EditorNotificarTest(_Base):
    def peticion(self, usuario, destino):
        auto, _ = automatizacion(self.a.dueno)
        request = RequestFactory().post('/automatizacion/', {
            'action': 'add_accion', 'automatizacion_id': auto.pk, 'tipo': ACCION_NOTIFICAR,
            'parametros': json.dumps({'usuario_id': str(destino), 'mensaje': 'Hola'})})
        request.user = usuario
        from automatizacion.view_automatizaciones import _guardar_accion
        return auto, json.loads(_guardar_accion(request).content)

    def test_no_se_guarda_un_destinatario_fuera_del_equipo(self):
        auto, respuesta = self.peticion(self.a.dueno, self.b.dueno.pk)
        self.assertTrue(respuesta['error'])
        self.assertEqual(auto.acciones.count(), 1)

    def test_el_selector_trae_el_equipo_del_dueno_de_la_regla_aunque_la_abra_un_superusuario(self):
        from autenticacion.models import Usuario
        from automatizacion.view_automatizaciones import _listar_acciones
        jefe = Usuario.objects.create(username='jefe_aut', is_staff=True, is_superuser=True)
        auto, _ = automatizacion(self.a.dueno)
        request = RequestFactory().post('/automatizacion/', {'action': 'listar_acciones', 'pk': auto.pk})
        request.user = jefe
        respuesta = json.loads(_listar_acciones(request).content)
        self.assertEqual({u['id'] for u in respuesta['notificables']},
                         {self.a.dueno.pk, self.a.supervisor.pk, self.a.asesor.pk})
        # Y el servidor acepta a quien ofrece el selector aunque guarde el superusuario.
        request = RequestFactory().post('/automatizacion/', {
            'action': 'add_accion', 'automatizacion_id': auto.pk, 'tipo': ACCION_NOTIFICAR,
            'parametros': json.dumps({'usuario_id': str(self.a.asesor.pk), 'mensaje': 'Hola'})})
        request.user = jefe
        from automatizacion.view_automatizaciones import _guardar_accion
        self.assertFalse(json.loads(_guardar_accion(request).content)['error'])

    def test_se_guarda_un_companero_del_equipo(self):
        auto, respuesta = self.peticion(self.a.dueno, self.a.supervisor.pk)
        self.assertFalse(respuesta['error'], respuesta)
        self.assertEqual(auto.acciones.count(), 2)
