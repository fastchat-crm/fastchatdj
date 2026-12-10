"""Pruebas de la ficha y el historial del contacto junto al chat (`whatsapp/historial_contacto.py`,
`whatsapp/view_ficha_contacto.py`, el divisor "Nuevo") con la base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_ficha_historial
"""
import os
import re
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from whatsapp import historial_contacto as hc
from whatsapp.test_cuentas_oauth import base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import (Contacto, ConversacionEnPipeline, ConversacionWhatsApp, EtapaPipeline, EtiquetaContacto,
                                     HistorialEtapaPipeline, MensajeWhatsApp, PipelineVenta, SesionWhatsApp)
        mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.ajeno = Usuario.objects.create_user(username='ajeno', password='x', is_staff=True)
        self.sin_staff = Usuario.objects.create_user(username='sinstaff', password='x')
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Ficha con pipeline y citas')
        rol = GroupModulo.objects.get_or_create(group=grupo)[0]
        for orden, ruta in enumerate(('/whatsapp/pipeline/', '/agenda/citas/')):
            rol.modulos.add(Modulo.objects.create(url=ruta, nombre=ruta, orden=orden))
        self.yo.groups.add(grupo)
        self.wa = SesionWhatsApp.objects.create(nombre='WA', session_id='wa-1', proveedor='meta', usuario=self.yo, estado='conectado', numero='593990000001')
        self.ig = SesionWhatsApp.objects.create(nombre='IG', session_id='ig-1', proveedor='instagram', usuario=self.yo, estado='conectado')
        self.otra = SesionWhatsApp.objects.create(nombre='Otra', session_id='wa-2', proveedor='meta', usuario=self.ajeno, estado='conectado', numero='593990000002')
        self.c_wa = Contacto.objects.create(sesion=self.wa, contacto_numero='593981110001', from_number='593981110001', contacto_nombre='Ana',
                                            numero_telefono='593981110001', meta_user_id='EC.1')
        self.c_ig = Contacto.objects.create(sesion=self.ig, contacto_numero='ig-1', from_number='ig-1', contacto_nombre='Ana IG', meta_user_id='EC.1')
        self.c_ajeno = Contacto.objects.create(sesion=self.otra, contacto_numero='593981110001', from_number='593981110001',
                                               contacto_nombre='Ana de otro', numero_telefono='593981110001', meta_user_id='EC.1')
        self.conv, _ = ConversacionWhatsApp.obtener_o_crear_activa(self.c_wa)
        self.conv_ig, _ = ConversacionWhatsApp.obtener_o_crear_activa(self.c_ig)
        self.conv_ajena, _ = ConversacionWhatsApp.obtener_o_crear_activa(self.c_ajeno)
        ahora = timezone.now()
        self.ahora = ahora

        def mensaje(conv, de, texto, minutos, leido=True):
            return MensajeWhatsApp.objects.create(conversacion=conv, remitente=de, mensaje=texto, tipo='texto',
                                                  fecha=ahora - timedelta(minutes=minutos), leido=leido)

        self.m1 = mensaje(self.conv, '593981110001', 'Hola, precio?', 60)
        self.m2 = mensaje(self.conv, '593990000001', 'Cuesta 120', 50)
        self.m3 = mensaje(self.conv_ig, 'ig-1', 'Lo vi en Instagram', 40)
        mensaje(self.conv_ajena, '593981110001', 'SECRETO-DE-OTRO-EQUIPO', 30)
        pipeline = PipelineVenta.objects.create(nombre='Ventas', usuario_creacion=self.yo)
        self.nuevo = EtapaPipeline.objects.create(pipeline=pipeline, nombre='Nuevo', orden=1)
        self.propuesta = EtapaPipeline.objects.create(pipeline=pipeline, nombre='Propuesta enviada', orden=2)
        self.card = ConversacionEnPipeline.objects.create(conversacion=self.conv, etapa=self.propuesta, valor_estimado=1200)
        h = HistorialEtapaPipeline.objects.create(card=self.card, etapa_anterior=self.nuevo, etapa_nueva=self.propuesta, usuario=self.yo)
        HistorialEtapaPipeline.objects.filter(pk=h.pk).update(fecha=ahora - timedelta(minutes=45))
        etiqueta = EtiquetaContacto.objects.create(nombre='Cliente VIP', usuario_creacion=self.yo)
        self.c_wa.etiquetas.add(etiqueta)
        from whatsapp import origen_campana
        origen_campana.registrar_toque(self.c_wa, 'instagram', 'anuncio', fecha=ahora - timedelta(minutes=70), anuncio_id='123', titular='Taller de pauta')

    def pedir(self, usuario, nombre, conv, **consulta):
        if usuario is not None:
            self.client.force_login(usuario)
        return self.client.get(f'/whatsapp/{nombre}/{conv.pk}/', consulta)

    def test_la_ficha_muestra_datos_etiquetas_etapa_y_origen_al_dueno(self):
        respuesta = self.pedir(self.yo, 'ficha-contacto', self.conv)
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.json()['html']
        for texto in ('Ana', 'Cliente VIP', 'Propuesta enviada', 'Taller de pauta', 'Sin citas próximas'):
            self.assertIn(texto, html)

    def test_alcance_ficha_e_historial_solo_de_conversaciones_del_equipo(self):
        for nombre in ('ficha-contacto', 'historial-contacto'):
            self.assertEqual(self.pedir(self.ajeno, nombre, self.conv).status_code, 404, nombre)
            self.assertEqual(self.pedir(self.sin_staff, nombre, self.conv).status_code, 404, nombre)
            self.assertEqual(self.pedir(self.yo, nombre, self.conv_ajena).status_code, 404, nombre)
        self.client.force_login(self.yo)
        self.assertEqual(self.client.post(f'/whatsapp/ficha-contacto/{self.conv.pk}/').status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.get(f'/whatsapp/ficha-contacto/{self.conv.pk}/').status_code, 302)

    def test_el_historial_mezcla_fuentes_en_orden_y_no_trae_nada_de_otro_equipo(self):
        eventos = hc.historial(self.c_wa, self.yo)['eventos']
        fechas = [e['fecha'] for e in eventos]
        self.assertEqual(fechas, sorted(fechas, reverse=True))
        self.assertEqual(sorted({e['clase'] for e in eventos}), ['campana', 'etapa', 'mensaje'])
        textos = ' '.join(e['detalle'] for e in eventos)
        self.assertIn('Lo vi en Instagram', textos)
        self.assertNotIn('SECRETO', textos)
        self.assertIn('Nuevo → Propuesta enviada', textos)
        self.assertEqual(len(eventos), 5)

    def test_los_contactos_relacionados_respetan_el_alcance(self):
        pks = {c.pk for c in hc.contactos_relacionados(self.c_wa, self.yo)}
        self.assertEqual(pks, {self.c_wa.pk, self.c_ig.pk})
        self.assertEqual({c.pk for c in hc.contactos_relacionados(self.c_ajeno, self.ajeno)}, {self.c_ajeno.pk})

    def test_paginacion_por_fecha(self):
        with mock.patch.object(hc, 'LIMITE', 2):
            pagina = hc.historial(self.c_wa, self.yo, limite=2)
        self.assertEqual(len(pagina['eventos']), 2)
        self.assertIsNotNone(pagina['siguiente'])
        resto = hc.historial(self.c_wa, self.yo, antes=pagina['siguiente'], limite=2)
        fechas = [e['fecha'] for e in pagina['eventos'] + resto['eventos']]
        self.assertEqual(fechas, sorted(fechas, reverse=True))
        self.assertEqual(len(fechas), len(set(fechas)))
        completo = hc.historial(self.c_wa, self.yo, limite=40)
        self.assertIsNone(completo['siguiente'])
        respuesta = self.pedir(self.yo, 'historial-contacto', self.conv, antes=pagina['siguiente'].isoformat())
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()['error'])

    def test_el_divisor_nuevo_va_antes_del_primer_mensaje_sin_leer_del_cliente(self):
        from whatsapp.models import MensajeWhatsApp
        MensajeWhatsApp.objects.filter(pk=self.m2.pk).update(leido=False)
        MensajeWhatsApp.objects.create(conversacion=self.conv, remitente='593981110001', mensaje='Primero sin leer', tipo='texto',
                                       fecha=self.ahora - timedelta(minutes=5), leido=False)
        MensajeWhatsApp.objects.create(conversacion=self.conv, remitente='593981110001', mensaje='Segundo sin leer', tipo='texto',
                                       fecha=self.ahora - timedelta(minutes=4), leido=False)
        mensajes = MensajeWhatsApp.objects.filter(conversacion=self.conv).order_by('fecha')
        html = render_to_string('whatsapp/conversaciones/mensajes_partial.html', {'conversacion': self.conv, 'mensajes': mensajes})
        self.assertEqual(html.count('fch-divisor'), 1)
        self.assertLess(html.index('fch-divisor'), html.index('Primero sin leer'))
        self.assertLess(html.index('Cuesta 120'), html.index('fch-divisor'))
        self.assertIn(f'data-conversacion="{self.conv.pk}"', html)

    def test_sin_mensajes_del_cliente_sin_leer_no_hay_divisor(self):
        from whatsapp.models import MensajeWhatsApp
        MensajeWhatsApp.objects.filter(pk=self.m2.pk).update(leido=False)
        mensajes = MensajeWhatsApp.objects.filter(conversacion=self.conv).order_by('fecha')
        html = render_to_string('whatsapp/conversaciones/mensajes_partial.html', {'conversacion': self.conv, 'mensajes': mensajes})
        self.assertNotIn('fch-divisor', html)


class ArchivosTest(SimpleTestCase):
    def test_reglas_de_la_casa(self):
        for ruta in ('whatsapp/templates/whatsapp/conversaciones/_ficha_contacto.html',
                     'whatsapp/templates/whatsapp/conversaciones/_historial_contacto.html'):
            contenido = leer(ruta)
            for prohibido in ('{#', '<!--', 'style="', '<style', '|safe'):
                self.assertNotIn(prohibido, contenido, (ruta, prohibido))
        css = leer('static/css/whatsapp/ficha_contacto.css')
        self.assertNotIn('/*', css)
        self.assertNotIn('!important', css)
        self.assertNotIn('#00cdff', css.lower())
        js = leer('static/js/whatsapp/ficha_contacto.js')
        self.assertNotRegex(js, r'(^|[^:\'"])//|/\*')
        self.assertGreaterEqual(js.count('innerHTML = r.html'), 1)
        for plantilla in ('listado', 'listado_expirado', 'listado_pendiente_reconexion'):
            contenido = leer(f'whatsapp/templates/whatsapp/conversaciones/{plantilla}.html')
            self.assertIn('ficha_contacto.js?v1.5', contenido, plantilla)
            self.assertIn('ficha_contacto.css?v1.5', contenido, plantilla)
            self.assertEqual(contenido.count('id="fch-abrir"'), 1, plantilla)
            self.assertIn('/static/css/core/componentes.css?v1.6', contenido, plantilla)
            self.assertIn('<span class="fc-botones d-inline-block">', contenido, plantilla)
        self.assertNotIn('ficha_contacto', leer('static/js/whatsapp/historial_cliente.js'))
        self.assertNotIn('btn-outline', js)
        self.assertIn('btn btn-primary', js)
        self.assertIn("panel.className = 'fch-panel fc-botones'", js)
