"""XSS almacenado en las notificaciones: cada origen escapa los datos que escribe un usuario o llegan de fuera (alias de
una clave, nombres de contacto, de sesión, de agente, textos de Meta o de Node) y el listado pinta el cuerpo con una
lista blanca (`seguridad.html_seguro.sanear_notificacion`) en vez de `|safe`. Base SQLite en memoria y Redis falso:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_xss_notificaciones
"""
import os
import re
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.template import Context, Template  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from seguridad.models import Notificacion  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402

MALO = '<img src=x onerror=alert(1)>'
ESCAPADO = '&lt;img src=x onerror=alert(1)&gt;'
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(relativa):
    with open(os.path.join(settings.BASE_DIR, relativa), encoding='utf-8') as archivo:
        return archivo.read()


class RedisFalso:
    def __init__(self):
        self.datos, self.vence = {}, {}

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

    def incrby(self, clave, cantidad):
        self.datos[clave] = int(self.datos.get(clave) or 0) + cantidad
        return self.datos[clave]

    def ttl(self, clave):
        return self.vence.get(clave, -1)

    def expire(self, clave, segundos):
        self.vence[clave] = segundos
        return True


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create(username='admin_xss', email='admin@ejemplo.com', is_superuser=True,
                                           is_staff=True)

    def setUp(self):
        cache.clear()
        self.redis = RedisFalso()
        for parche in (mock.patch.object(estado_compartido, '_conexion', return_value=self.redis),
                       mock.patch('pwa.notificaciones.enviar_push_usuario', create=True)):
            parche.start()
            self.addCleanup(parche.stop)

    def ultima(self):
        return Notificacion.objects.order_by('-pk').first()


class AlertasConsumoTest(Base):
    def test_alias_malicioso_queda_escapado_y_el_listado_no_lo_ejecuta(self):
        from crm.alertas_consumo import _verificar
        from crm.models import AlertaConsumoIA, ApiKeyIA, ConsumoTokenIA
        clave = ApiKeyIA.objects.create(perfil=None, descripcion='sk-falsa-xss-0000-abcd', alias=MALO, proveedor=3)
        alerta = AlertaConsumoIA.objects.create(apikey=clave, umbral_diario=10, umbral_mensual=10)
        alerta.notificar_a.add(self.admin)
        ConsumoTokenIA.objects.create(apikey=clave, tokens_total=1500)
        _verificar(clave)
        notificaciones = list(Notificacion.objects.filter(destinatario=self.admin).order_by('pk'))
        self.assertEqual(len(notificaciones), 2)
        for notif in notificaciones:
            self.assertNotIn('<img', notif.cuerpo)
            self.assertIn(f'La API key <strong>{ESCAPADO}</strong> consumió <strong>1,500 tokens</strong>', notif.cuerpo)
            self.assertIn('<strong>10 tokens</strong>', notif.cuerpo)
        cliente = Client()
        cliente.force_login(self.admin)
        html = cliente.get('/notificaciones/').content.decode()
        self.assertNotIn(MALO, html)
        self.assertNotRegex(html, r'<img[^>]*onerror')
        self.assertIn(ESCAPADO, html)
        self.assertIn(f'<strong>{ESCAPADO}</strong>', html)


class ListadoTest(Base):
    def test_una_notificacion_vieja_con_html_crudo_se_limpia_al_pintarla(self):
        Notificacion.objects.create(
            destinatario=self.admin, titulo=f'Título {MALO}', tipo=4,
            cuerpo=(f'{MALO}<strong>Clave</strong> <em>ok</em><br><a href="javascript:alert(2)">mal</a> '
                    f'<a href="/crm/entrenamiento/">bien</a><script>robar()</script><svg onload=alert(3)></svg>'
                    f'<code>llm_error</code><small>x</small>'))
        cliente = Client()
        cliente.force_login(self.admin)
        html = cliente.get('/notificaciones/').content.decode()
        cuerpo = re.search(r'<div class="notif-cuerpo">(.*?)</div>', html, re.S).group(1)
        for prohibido in ('<img', 'onerror', '<script', 'robar()', 'javascript:', '<svg', 'onload'):
            self.assertNotIn(prohibido, cuerpo)
        for permitido in ('<strong>Clave</strong>', '<em>ok</em>', '<br>', '<code>llm_error</code>', '<small>x</small>',
                          'href="/crm/entrenamiento/"', 'rel="noopener noreferrer nofollow"'):
            self.assertIn(permitido, cuerpo)
        self.assertNotRegex(html, r'<img[^>]*onerror')
        self.assertIn('Título &lt;img src=x onerror=alert(1)&gt;', html)

    def test_la_campanita_muestra_texto_plano_sin_entidades_dobles(self):
        plantilla = Template('{% load templatefunctions %}{{ c|texto_notificacion|truncatechars:80 }}')
        salida = plantilla.render(Context({'c': f'Café &amp; Té <strong>{ESCAPADO}</strong>'}))
        self.assertEqual(salida, 'Café &amp; Té &lt;img src=x onerror=alert(1)&gt;')
        self.assertNotIn('&amp;amp;', salida)
        for ruta in ('templates/base.html', 'templates/base_chat.html'):
            self.assertIn('notif.cuerpo|texto_notificacion|truncatechars', leer(ruta), ruta)
            self.assertNotRegex(leer(ruta), r'notif\.cuerpo\|safe|notif\.titulo\|safe')

    def test_el_push_lleva_texto_plano(self):
        llamadas = []
        with mock.patch('pwa.notificaciones.enviar_push_usuario', create=True,
                        side_effect=lambda *a, **k: llamadas.append(k)):
            Notificacion.objects.create(destinatario=self.admin, titulo='Aviso',
                                        cuerpo=f'La sesión <strong>{ESCAPADO} &amp; Co</strong> se cayó.')
        self.assertEqual(llamadas[0]['body'], f'La sesión {MALO} & Co se cayó.')


class OrigenesTest(Base):
    def test_automatizacion_escapa_el_mensaje_interpolado(self):
        from automatizacion import motor
        # La acción es del propio admin: «notificar» solo llega al dueño de la automatización o a su equipo.
        accion = SimpleNamespace(parametros={'mensaje': 'Llegó {{contacto.nombre}}', 'usuario_id': self.admin.pk,
                                             'titulo': 'Automatización'},
                                 automatizacion=SimpleNamespace(usuario_id=self.admin.pk))
        with mock.patch.object(motor, '_interpolar', return_value=f'Llegó {MALO}'):
            ok, _texto = motor._accion_notificar(accion, {})
        self.assertTrue(ok)
        self.assertEqual(self.ultima().cuerpo, f'Llegó {ESCAPADO}')

    def test_correo_de_flujo_escapa_el_contacto_y_el_mensaje(self):
        from crm import helpers_correo_flujo as flujo
        conv = SimpleNamespace(id=7, contacto=SimpleNamespace(contacto_nombre=MALO, from_number='593990000000'))
        for mensaje in ('', f'Cotiza {MALO}'):
            flujo._crear_notificaciones_internas([self.admin], conv, 'Cotización', 'Nodo', '/x/', mensaje)
            cuerpo = self.ultima().cuerpo
            self.assertNotIn('<img', cuerpo)
            self.assertIn(ESCAPADO, cuerpo)

    def test_recordatorio_cancelado_escapa_contacto_servicio_y_recurso(self):
        from datetime import datetime
        from agenda import respuestas_recordatorio as respuestas
        turno = SimpleNamespace(
            contacto=SimpleNamespace(contacto_nombre=MALO, from_number='593'),
            servicio=SimpleNamespace(nombre=f'Servicio {MALO}'), inicio=datetime(2026, 12, 1, 10, 0),
            recurso=SimpleNamespace(nombre=f'Recurso {MALO}', grupo_agenda=SimpleNamespace(responsable=self.admin)))
        respuestas._notificar_cancelacion(turno)
        cuerpo = self.ultima().cuerpo
        self.assertNotIn('<img', cuerpo)
        self.assertIn(f'El cliente <strong>{ESCAPADO}</strong>', cuerpo)
        self.assertIn(f'Servicio {ESCAPADO} con Recurso {ESCAPADO}', cuerpo)

    def test_cita_nueva_escapa_en_la_notificacion_y_el_push_va_en_texto(self):
        from datetime import datetime
        from agenda import notificaciones
        turno = SimpleNamespace(
            id=5, inicio=datetime(2026, 12, 1, 10, 0), servicio=SimpleNamespace(nombre=f'S {MALO}'), notas='',
            contacto=SimpleNamespace(contacto_nombre=MALO, contacto_numero='593'),
            recurso=SimpleNamespace(nombre='R', grupo_agenda=SimpleNamespace(nombre='G', responsable=self.admin)))
        with mock.patch.object(notificaciones, 'enviar_not_push') as push, \
                mock.patch.object(notificaciones, 'send_html_mail', create=True):
            notificaciones.notificar_turno_creado(turno)
        cuerpo = self.ultima().cuerpo
        self.assertNotIn('<img', cuerpo)
        self.assertIn(f'Contacto: {ESCAPADO}.', cuerpo)
        self.assertIn(MALO, push.call_args.args[2])

    def test_alerta_de_sesion_escapa_el_detalle_y_el_correo_sigue_en_texto(self):
        from whatsapp import alertas_sesion
        sesion = SimpleNamespace(id=31, usuario_id=self.admin.pk, usuario=self.admin, nombre=f'Tienda {MALO}',
                                 numero='', session_id='s1')
        self.assertTrue(alertas_sesion.enviar_alerta_sesion(sesion, 'transitorio', f'Node dijo {MALO}'))
        notif = self.ultima()
        self.assertNotIn('<img', notif.cuerpo)
        self.assertIn(f'Detalle: Node dijo {ESCAPADO}', notif.cuerpo)
        self.assertIn(MALO, notif.titulo)
        self.assertTrue(all(k.startswith(estado_compartido.PREFIJO) for k in self.redis.datos))
        self.assertEqual(alertas_sesion._titulo_y_cuerpo(sesion, 'transitorio', MALO)[1].count(MALO), 1)

    def test_alerta_de_meta_escapa_tipo_descripcion_y_numero(self):
        from whatsapp import meta_webhook_view as meta
        config = SimpleNamespace(display_phone_number=f'+593 {MALO}', phone_number_id='1', waba_id='w',
                                 account_status_detalle='', save=lambda **k: None)
        with mock.patch.object(meta, 'notificar_superusers_error') as notificar:
            meta._procesar_account_alert({'alert_severity': 'CRITICAL', 'alert_type': MALO,
                                          'alert_description': f'Detalle {MALO}'}, config)
        cuerpo = notificar.call_args.kwargs['cuerpo']
        self.assertNotIn('<img', cuerpo)
        self.assertEqual(cuerpo.count(ESCAPADO), 3)

    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)


class FuenteTest(SimpleTestCase):
    """Los orígenes que arman el cuerpo dentro de flujos largos (webhooks y procesamiento de mensajes): cada dato de
    fuera va dentro de escape(...)."""

    def test_cada_dato_de_fuera_va_escapado_en_el_cuerpo(self):
        casos = {
            'whatsapp/procesar_mensaje.py': ('escape(session.agente_ia.nombre)', 'escape(agente.nombre)',
                                             'escape(from_number)', 'escape(error_seguro[:300])'),
            'whatsapp/webhook_baileys_view.py': ('escape(session.nombre or session.session_id)', 'escape(motivo_bloqueo)',
                                                 'escape(event_data.get("mensaje"))'),
            'whatsapp/meta_webhook_view.py': ("cuerpo=escape(f'La plantilla", "cuerpo=escape(f'El número",
                                              "cuerpo=escape(f'La cuenta del número", "cuerpo=escape(f'Número"),
            'whatsapp/funcionesWhatsappConversacion.py': ('cuerpo=escape(',),
            'crm/helpers_asignacion.py': ('cuerpo=escape(cuerpo)',),
            'crm/topes_ia.py': ('«{escape(nombre)}»', '{escape(resultado.motivo)}', 'Agente: {escape(nombre)}'),
            'crm/alertas_consumo.py': ('cuerpo=format_html(',),
        }
        for ruta, fragmentos in casos.items():
            fuente = leer(ruta)
            for fragmento in fragmentos:
                self.assertIn(fragmento, fuente, ruta)
        procesar = leer('whatsapp/procesar_mensaje.py')
        for crudo in ("<strong>{agente.nombre}</strong>", "<strong>{from_number}</strong>",
                      "<strong>{session.agente_ia.nombre}</strong>"):
            self.assertNotIn(crudo, procesar)
        self.assertNotIn("<strong>{session.nombre or session.session_id}</strong>", leer('whatsapp/webhook_baileys_view.py'))
        self.assertNotIn('{apikey.alias or apikey}</strong>', leer('crm/alertas_consumo.py'))

    def test_ninguna_plantilla_pinta_una_notificacion_con_safe(self):
        listado = leer('templates/seguridad/notificaciones/listado.html')
        self.assertIn('{{ notificacion.cuerpo|cuerpo_notificacion }}', listado)
        self.assertIn('{% load templatefunctions %}', listado)
        for carpeta, subcarpetas, archivos in os.walk(settings.BASE_DIR):
            subcarpetas[:] = [c for c in subcarpetas if c not in ('venv', 'media', 'static', 'node_modules', '.git')]
            for nombre in archivos:
                if nombre.endswith('.html'):
                    texto = leer(os.path.relpath(os.path.join(carpeta, nombre), settings.BASE_DIR))
                    self.assertNotRegex(texto, r'notif(icacion)?\.(cuerpo|titulo)\s*\|\s*safe', nombre)
