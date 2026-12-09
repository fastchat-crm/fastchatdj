"""Panel: actividad en Instagram y Facebook (`seguridad/actividad_redes.py`). Base en memoria, sin red:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_actividad_redes
"""
import os
from datetime import date, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.template.loader import render_to_string  # noqa: E402
from django.test import SimpleTestCase, TestCase  # noqa: E402
from django.utils import timezone  # noqa: E402

from seguridad import actividad_redes as ar  # noqa: E402
from whatsapp import bandeja  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class HorasTest(SimpleTestCase):
    def test_solo_las_opciones(self):
        self.assertEqual([ar.horas_pedidas(v) for v in ('6', '24', '48', '7', 'x', None)], [6, 24, 48, 24, 24, 24])

    def test_plantilla_y_estilos(self):
        self.assertIn('/static/js/seguridad/actividad_redes.js?v1.0', leer('templates/seguridad/index.html'))
        plantilla = leer('templates/seguridad/_actividad_redes.html')
        for prohibido in ('{#', '<!--', 'style=', 'outline'):
            self.assertNotIn(prohibido, plantilla)
        self.assertNotIn('/*', leer('static/css/seguridad/actividad_redes.css'))


class ActividadTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import Contacto, ConversacionWhatsApp, SesionWhatsApp
        self.ahora = timezone.now()
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)
        self.ig = SesionWhatsApp.objects.create(nombre='Marca', session_id='ig-marca', proveedor='instagram', usuario=self.yo,
                                                estado='conectado')
        self.ajena = SesionWhatsApp.objects.create(nombre='Ajena', session_id='ig-ajena', proveedor='instagram',
                                                   usuario=self.otro, estado='conectado')
        self.contacto = Contacto.objects.create(sesion=self.ig, contacto_numero='u9', from_number='u9@s', contacto_nombre='Ana',
                                                canal='instagram', external_id='u9')
        self.conversacion = ConversacionWhatsApp.objects.create(contacto=self.contacto)
        self.n = 0

    def comentario(self, horas, estado='nuevo', sesion=None, texto='¡Me encanta!'):
        from whatsapp.models import ComentarioSocial
        self.n += 1
        return ComentarioSocial.objects.create(sesion=sesion or self.ig, canal='instagram', comment_id=f'c{self.n}',
                                               media_id='m1', autor_username=f'persona{self.n}', texto=texto,
                                               fecha_comentario=self.ahora - timedelta(hours=horas), estado=estado)

    def mensaje(self, horas, historia=None):
        from whatsapp.models import InteraccionHistoria, MensajeWhatsApp
        m = MensajeWhatsApp.objects.create(conversacion=self.conversacion, remitente='u9', mensaje='hola',
                                           fecha=self.ahora - timedelta(hours=horas))
        if historia:
            InteraccionHistoria.objects.create(mensaje=m, tipo=historia, id_historia='st1')
        return m

    def metrica(self, pub, dia, publicada_dias, me_gusta, sesion=None):
        from whatsapp.models import MetricaPublicacionDia
        return MetricaPublicacionDia.objects.create(
            sesion=sesion or self.ig, red='instagram', publicacion_id=pub, fecha=dia, texto_corto=f'Texto {pub}',
            publicada_en=self.ahora - timedelta(days=publicada_dias), me_gusta=me_gusta, comentarios=2, compartidos=1,
            alcance=50, miniatura='https://cdn/x.jpg', enlace='https://instagram.com/p/x')

    def rutas(self):
        return mock.patch.object(bandeja, 'ruta_permiso_comentarios', return_value='/instagram/comentarios/'), \
            mock.patch.object(bandeja, 'ruta_permiso_conversaciones', return_value='/instagram/conversaciones/')

    def actividad(self, horas=24):
        a, b = self.rutas()
        with a, b:
            return ar.actividad(self.yo, set(), horas, self.ahora)

    def test_sin_cuentas_de_instagram_ni_facebook_no_sale(self):
        from autenticacion.models import Usuario
        nadie = Usuario.objects.create_user(username='nadie', password='x', is_staff=True)
        self.assertIsNone(ar.actividad(nadie, set(), 24, self.ahora))

    def test_cuenta_lo_de_las_ultimas_horas_y_solo_de_sus_cuentas(self):
        self.comentario(1)
        self.comentario(2, estado='respondido')
        self.comentario(30)
        self.comentario(1, sesion=self.ajena)
        self.mensaje(1, historia='respuesta')
        self.mensaje(3, historia='mencion')
        self.mensaje(5)
        self.mensaje(40)
        a = self.actividad(24)
        self.assertEqual((a['comentarios'], a['sin_responder'], a['respuestas_historia'], a['menciones'], a['mensajes'], a['chats']),
                         (2, 1, 1, 1, 3, 1))
        self.assertEqual([c['autor'] for c in a['recientes']], ['persona1', 'persona2'])
        self.assertEqual(self.actividad(48)['comentarios'], 3)
        self.assertEqual(self.actividad(6)['mensajes'], 3)

    def test_publicaciones_de_la_semana_con_la_ultima_foto(self):
        hoy = self.ahora.date()
        self.metrica('p1', hoy - timedelta(days=1), 2, 10)
        self.metrica('p1', hoy, 2, 15)
        self.metrica('p2', hoy, 1, 4)
        self.metrica('vieja', hoy, 9, 99)
        self.metrica('ajena', hoy, 1, 77, sesion=self.ajena)
        a = self.actividad()
        self.assertEqual([(p['texto'], p['me_gusta']) for p in a['publicaciones']], [('Texto p2', 4), ('Texto p1', 15)])
        self.assertEqual(a['suma'], {'me_gusta': 19, 'comentarios': 4, 'compartidos': 2})
        self.assertEqual(a['publicaciones'][0]['url_comentarios'], f'/comentarios/instagram/?criterio=p2&sesion={self.ig.pk}')

    def test_la_imagen_propia_del_planificador_gana_a_la_de_meta(self):
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        pieza = PublicacionProgramada.objects.create(titulo='P', texto='t', tipo='publicacion', programada_para=self.ahora,
                                                     estado='publicada', usuario_creacion=self.yo)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(imagen='planificador/u1/2026/12/propia.jpg')
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.ig, red='instagram', estado='publicada', id_externo='p1')
        self.metrica('p1', self.ahora.date(), 1, 3)
        self.metrica('p2', self.ahora.date(), 1, 3)
        miniaturas = {p['texto']: p['miniatura'] for p in self.actividad()['publicaciones']}
        self.assertTrue(miniaturas['Texto p1'].endswith('planificador/u1/2026/12/propia.jpg'))
        self.assertEqual(miniaturas['Texto p2'], 'https://cdn/x.jpg')
        html = render_to_string('seguridad/_actividad_redes.html', {'a': self.actividad()})
        self.assertIn('data-ar-mini', html)
        self.assertIn('/static/js/seguridad/actividad_redes.js?v1.0', html)

    def test_enlaces_solo_si_el_rol_abre_la_bandeja(self):
        a = self.actividad()
        self.assertEqual((a['url_comentarios'], a['url_sin_responder'], a['url_conversaciones']),
                         ('/comentarios/todas/', '/comentarios/todas/?estado=nuevo', '/conversaciones/todas/abiertas/'))
        with mock.patch.object(bandeja, 'ruta_permiso_comentarios', return_value=None), \
                mock.patch.object(bandeja, 'ruta_permiso_conversaciones', return_value=None):
            sin = ar.actividad(self.yo, set(), 24, self.ahora)
        self.assertEqual((sin['url_comentarios'], sin['url_conversaciones']), ('', ''))

    def test_la_tarjeta_se_pinta(self):
        self.comentario(1, texto='¿Tienen envíos?')
        self.metrica('p1', self.ahora.date(), 1, 12)
        html = render_to_string('seguridad/_actividad_redes.html', {'a': self.actividad()})
        self.assertIn('Actividad en Instagram y Facebook', html)
        self.assertIn('¿Tienen envíos?', html)
        self.assertIn('Sin responder', html)
        self.assertIn('href="?horas=6#ar-titulo"', html)
        self.assertIn('aria-current="true">24 horas<', html)
        self.assertIn('Texto p1', html)
        self.assertIn('Ver todos los comentarios', html)

    def test_si_falla_no_rompe_el_panel(self):
        with mock.patch.object(ar, '_actividad', side_effect=RuntimeError('x')):
            self.assertIsNone(ar.actividad(self.yo, set(), 24, self.ahora))
