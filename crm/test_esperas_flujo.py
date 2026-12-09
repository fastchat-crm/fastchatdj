"""Esperas entre mensajes del flujo sin bloquear el worker (lote L6): el motor programa el siguiente paso
(`reanudar_en`) y termina el turno; `crm.reanudar_flujos` lo retoma cuando vence; si el cliente escribe antes, se envía
lo pendiente y luego su mensaje; cada espera la toma un solo proceso. SQLite en memoria, WhatsApp simulado, Redis falso
y `time.sleep` prohibido:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_esperas_flujo
"""
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.apps import apps  # noqa: E402
from django.core import checks  # noqa: E402
from django.db import migrations  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import TestCase  # noqa: E402
from django.utils import timezone  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import funciones_departamento_chatbot as fdc  # noqa: E402
from crm import motor_flujo_chatbot as motor_mod  # noqa: E402
from crm import reanudar_flujos  # noqa: E402
from crm.models import ConexionNodoChatbot, DepartamentoChatBot, EstadoFlujoChatbot, OpcionDepartamentoChatBot  # noqa: E402
from crm.motor_simulado import ejecutar_turno_prueba  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.models import Contacto, ConversacionWhatsApp, SesionWhatsApp  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
        assert "redis.call('get', KEYS[1]) == ARGV[1]" in script
        if self.datos.get(clave) == valor:
            self.datos.pop(clave)
            return 1
        return 0


class Servicio:
    def __init__(self):
        self.enviados = []

    def send_text_message(self, session_id, to, texto, *args, **kwargs):
        self.enviados.append(texto)
        return {'success': True}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create_user(username='dueno_l6', password='x', is_staff=True)
        cls.sesion = SesionWhatsApp.objects.create(nombre='Óptica Mirada', session_id='uuid-l6', proveedor='baileys',
                                                   usuario=cls.dueno, estado='conectado', modo_bot='tradicional')
        cls.depto = DepartamentoChatBot.objects.create(nombre='Ventas')
        cls.sesion.departamentos.add(cls.depto)
        crear = OpcionDepartamentoChatBot.objects.create
        cls.a = crear(departamento=cls.depto, nombre='Bienvenida', tipo_nodo='respuesta', es_inicio=True,
                      respuesta='Hola.', config={'mensaje': 'Hola.', 'espera_seg': 3})
        cls.b = crear(departamento=cls.depto, nombre='Precios', tipo_nodo='respuesta', respuesta='Desde $45.',
                      config={'mensaje': 'Desde $45.'})
        cls.c = crear(departamento=cls.depto, nombre='Fin', tipo_nodo='fin', respuesta='Gracias.')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.a, nodo_destino=cls.b, etiqueta='')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.b, nodo_destino=cls.c, etiqueta='')
        cls.contacto = Contacto.objects.create(sesion=cls.sesion, contacto_numero='59381', from_number='59381')

    def setUp(self):
        self.servicio = Servicio()
        self.redis = RedisFalso()
        for objetivo, atributo, valor in ((estado_compartido, '_conexion', self.redis),):
            p = mock.patch.object(objetivo, atributo, return_value=valor)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch('whatsapp.services.get_whatsapp_service', return_value=self.servicio)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(motor_mod._time, 'sleep', side_effect=AssertionError('el worker durmió'))
        p.start()
        self.addCleanup(p.stop)

    def nueva(self):
        conv = ConversacionWhatsApp.objects.create(contacto=self.contacto, ai_activo=True)
        return conv

    def primer_turno(self):
        conv = self.nueva()
        sesion = SesionWhatsApp.objects.get(pk=self.sesion.pk)
        motor_mod.procesar_mensaje_tradicional(sesion, conv, self.contacto, 'hola')
        return conv, EstadoFlujoChatbot.objects.get(conversacion=conv)


class Esperas(Base):
    def test_programa_y_no_bloquea(self):
        antes = timezone.now()
        conv, estado = self.primer_turno()
        self.assertEqual(self.servicio.enviados, ['Hola.'])
        self.assertEqual(estado.nodo_actual_id, self.b.id)
        self.assertTrue(antes + timedelta(seconds=2) < estado.reanudar_en <= timezone.now() + timedelta(seconds=3))

    def test_reanuda_cuando_vence(self):
        conv, estado = self.primer_turno()
        self.assertEqual(reanudar_flujos.reanudar_vencidos(), 0)
        self.assertEqual(reanudar_flujos.reanudar_vencidos(ahora=timezone.now() + timedelta(seconds=5)), 1)
        self.assertEqual(self.servicio.enviados, ['Hola.', 'Desde $45.', 'Gracias.'])
        estado.refresh_from_db()
        self.assertIsNone(estado.reanudar_en)
        self.assertEqual(reanudar_flujos.reanudar_vencidos(ahora=timezone.now() + timedelta(seconds=5)), 0)

    def test_cliente_escribe_durante_la_espera(self):
        conv, estado = self.primer_turno()
        motor_mod.procesar_mensaje_tradicional(SesionWhatsApp.objects.get(pk=self.sesion.pk), conv, self.contacto, '¿precio?')
        self.assertEqual(self.servicio.enviados[:3], ['Hola.', 'Desde $45.', 'Gracias.'])
        estado.refresh_from_db()
        self.assertIsNone(estado.reanudar_en)
        self.assertEqual(reanudar_flujos.reanudar_vencidos(ahora=timezone.now() + timedelta(seconds=5)), 0)
        self.assertEqual(self.servicio.enviados.count('Desde $45.'), 1)

    def test_un_solo_proceso_toma_la_espera(self):
        conv, estado = self.primer_turno()
        otra = EstadoFlujoChatbot.objects.get(pk=estado.pk)
        self.assertTrue(motor_mod.reclamar_espera(estado))
        self.assertFalse(motor_mod.reclamar_espera(otra))

    def test_no_reanuda_si_ya_no_corresponde(self):
        for cambio in ({'en_handoff': True}, {'finalizado': True}):
            conv, estado = self.primer_turno()
            EstadoFlujoChatbot.objects.filter(pk=estado.pk).update(**cambio)
        conv, estado = self.primer_turno()
        ConversacionWhatsApp.objects.filter(pk=conv.pk).update(ai_activo=False)
        enviados = len(self.servicio.enviados)
        reanudar_flujos.reanudar_vencidos(ahora=timezone.now() + timedelta(seconds=5))
        self.assertEqual(len(self.servicio.enviados), enviados)
        self.assertFalse(EstadoFlujoChatbot.objects.filter(reanudar_en__isnull=False).exists())

    def test_servicio_respeta_el_candado_sin_perder_la_espera(self):
        conv, estado = self.primer_turno()
        self.assertFalse(self.redis.datos)
        clave = estado_compartido.PREFIJO + f'flujo_conversacion_{conv.id}'
        self.redis.datos[clave] = '1'
        self.assertEqual(reanudar_flujos.reanudar_vencidos(ahora=timezone.now() + timedelta(seconds=5)), 0)
        estado.refresh_from_db()
        self.assertIsNotNone(estado.reanudar_en)
        del self.redis.datos[clave]
        self.assertEqual(reanudar_flujos.reanudar_vencidos(ahora=timezone.now() + timedelta(seconds=5)), 1)
        self.assertFalse(self.redis.datos)

    def test_un_proceso_no_borra_el_candado_de_otro(self):
        clave = estado_compartido.PREFIJO + 'flujo_conversacion_77'
        with motor_mod.candado_conversacion(77) as tomado:
            self.assertTrue(tomado)
            self.redis.datos[clave] = '"token-de-otro-proceso"'
        self.assertEqual(self.redis.datos.get(clave), '"token-de-otro-proceso"')
        with motor_mod.candado_conversacion(78) as tomado:
            self.assertTrue(tomado)
            self.assertNotEqual(self.redis.datos[estado_compartido.PREFIJO + 'flujo_conversacion_78'], '1')
        self.assertNotIn(estado_compartido.PREFIJO + 'flujo_conversacion_78', self.redis.datos)

    def test_ttl_y_espera_del_webhook(self):
        self.assertEqual(motor_mod.CANDADO_CONVERSACION_TTL_SEG, 120)
        self.assertEqual(motor_mod.CANDADO_ESPERA_WEBHOOK_SEG, 1)

    def test_webhook_espera_el_candado_y_procesa_igual(self):
        conv, estado = self.primer_turno()
        self.redis.datos[estado_compartido.PREFIJO + f'flujo_conversacion_{conv.id}'] = '1'
        with mock.patch.object(motor_mod, 'CANDADO_ESPERA_WEBHOOK_SEG', 0.3), \
                mock.patch.object(motor_mod._time, 'sleep') as dormir:
            motor_mod.procesar_mensaje_tradicional(SesionWhatsApp.objects.get(pk=self.sesion.pk), conv,
                                                   self.contacto, '¿precio?')
        self.assertTrue(dormir.called)
        self.assertIn('Desde $45.', self.servicio.enviados)

    def test_no_reanuda_cuenta_inactiva_o_en_otro_modo(self):
        for cambio in ({'activo': False}, {'status': False}, {'modo_bot': 'ia'}, {'modo_bot': 'ninguno'}):
            SesionWhatsApp.objects.filter(pk=self.sesion.pk).update(activo=True, status=True, modo_bot='tradicional')
            conv, estado = self.primer_turno()
            SesionWhatsApp.objects.filter(pk=self.sesion.pk).update(**cambio)
            enviados = len(self.servicio.enviados)
            reanudar_flujos.reanudar_vencidos(ahora=timezone.now() + timedelta(seconds=5))
            self.assertEqual(len(self.servicio.enviados), enviados, cambio)
        SesionWhatsApp.objects.filter(pk=self.sesion.pk).update(activo=True, status=True, modo_bot='tradicional')

    def test_reset_limpia_la_espera(self):
        conv, estado = self.primer_turno()
        estado.reset()
        self.assertIsNone(estado.reanudar_en)

    def test_paso_esperar_antiguo_tambien_se_programa(self):
        OpcionDepartamentoChatBot.objects.filter(pk=self.a.pk).update(tipo_nodo='esperar', config={'segundos': 2})
        conv, estado = self.primer_turno()
        self.assertEqual(self.servicio.enviados, [])
        self.assertEqual(estado.nodo_actual_id, self.b.id)
        self.assertIsNotNone(estado.reanudar_en)

    def test_tope_de_60_segundos(self):
        m = motor_mod.MotorFlujo.__new__(motor_mod.MotorFlujo)
        self.assertEqual(m._segundos_espera(SimpleNamespace(tipo_nodo='respuesta', config={'espera_seg': 600})), 60)
        self.assertEqual(m._segundos_espera(SimpleNamespace(tipo_nodo='respuesta', config={'espera_seg': 'x'})), 0)
        self.assertEqual(m._segundos_espera(SimpleNamespace(tipo_nodo='esperar', config={'segundos': 5})), 5)

    def test_bucle_se_detiene(self):
        vueltas = []
        with mock.patch.object(reanudar_flujos, 'reanudar_vencidos', side_effect=lambda: vueltas.append(1) or 1):
            reanudar_flujos.bucle(pausa=0, detener=lambda: len(vueltas) >= 3)
        self.assertEqual(len(vueltas), 3)

    def test_simulador_no_espera_y_lo_anota(self):
        r = ejecutar_turno_prueba(SesionWhatsApp.objects.get(pk=self.sesion.pk), self.dueno, 'hola', departamento=self.depto)
        self.assertEqual(r['respuestas'], ['Hola.', 'Desde $45.', 'Gracias.'])
        self.assertTrue(any('en la prueba no se espera' in t['label'] for t in r['timeline']))


class EditorYEntrega(TestCase):
    def test_formulario_y_lienzo(self):
        nodo = SimpleNamespace(tipo_nodo='respuesta', config={'espera_seg': 4}, variable_destino='', validacion_tipo='none')
        self.assertIn('espera 4 s', fdc._flags_nodo(nodo))
        html = render_to_string('crm/departamento_chatbots/_form_opcion.html', {
            'tipos_nodo_choices': OpcionDepartamentoChatBot.TIPOS_NODO,
            'opcion': SimpleNamespace(config={'espera_seg': 4}, tipo_nodo='respuesta')})
        self.assertTrue('name="espera_seg"' in html)
        self.assertTrue('value="4"' in html)

    def test_servicio_script_y_documentacion(self):
        servicio = leer('reanudar_flujos.service')
        self.assertIn('ExecStart=/home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/reanudar_flujos.py', servicio)
        self.assertIn('Restart=always', servicio)
        script = leer('cron_jobs/reanudar_flujos.py')
        self.assertIn("'--una-vez' in sys.argv", script)
        self.assertIn('## reanudar_flujos.py', leer('cron_jobs/README.md'))
        self.assertNotIn('_time.sleep(min(', leer('crm/motor_flujo_chatbot.py'))
        self.assertIn('EnvironmentFile=/etc/fastchatdj.env', servicio)
        readme = leer('cron_jobs/README.md')
        self.assertIn('* * * * * set -a; . /etc/fastchatdj.env; set +a; cd /home/fastchat/fastchatdj', readme)

    def test_migracion(self):
        loader = MigrationLoader(None, ignore_no_migrations=True)
        mig = loader.get_migration('crm', '0080_estadoflujo_reanudar_en')
        self.assertEqual([type(op) for op in mig.operations], [migrations.AddField])
        self.assertTrue(mig.operations[0].field.null)
        cambios = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(apps)).changes(graph=loader.graph)
        self.assertFalse([op for m in cambios.get('crm', []) for op in m.operations
                          if getattr(op, 'model_name', '') == 'estadoflujochatbot'])

    def test_checks(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])
