"""Franja «Historial de publicaciones» de Publicaciones (lote `historial_resumen_cerrable`): la vista del resumen muestra
las importaciones activas siempre (no cerrables) y las terminadas o con error solo 24 horas desde `terminada_en`
(cerrables); la plantilla trae el botón Cerrar. Estado compartido en memoria (nunca el Redis real):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_historial_resumen
"""
from datetime import timedelta

from django.template.loader import render_to_string

from whatsapp.test_historial_publicaciones import AHORA, Base


class ResumenCerrable(Base):
    def trabajo(self, sesion, estado, horas=None):
        from whatsapp.models import ImportacionHistorial
        return ImportacionHistorial.objects.create(
            sesion=sesion, red='instagram', estado=estado, iniciada_en=AHORA - timedelta(days=3),
            terminada_en=None if horas is None else AHORA - timedelta(hours=horas))

    def resumen(self):
        self.client.force_login(self.dueno)
        return {i['id']: i for i in self.client.get('/whatsapp/historial-publicaciones/').json()['importaciones']}

    def test_activas_siempre_visibles_y_no_cerrables(self):
        activas = [self.trabajo(self.ig, 'en_cola'), self.trabajo(self.fb, 'corriendo'),
                   self.trabajo(self.tt, 'pausa_cupo')]
        datos = self.resumen()
        self.assertEqual(sorted(datos), sorted(t.pk for t in activas))
        self.assertTrue(all(i['activa'] and i['cerrable'] is False for i in datos.values()))

    def test_terminadas_y_con_error_solo_24_horas_y_cerrables(self):
        visible = self.trabajo(self.ig, 'terminado', horas=23)
        self.trabajo(self.fb, 'terminado', horas=25)
        con_error = self.trabajo(self.tt, 'error', horas=1)
        self.trabajo(self.yt, 'error', horas=25)
        datos = self.resumen()
        self.assertEqual(sorted(datos), sorted([visible.pk, con_error.pk]))
        self.assertTrue(all(i['cerrable'] and not i['activa'] for i in datos.values()))

    def test_sin_nada_que_mostrar_la_lista_viene_vacia(self):
        self.trabajo(self.ig, 'terminado', horas=48)
        self.assertEqual(self.resumen(), {})

    def test_una_activa_nueva_reemplaza_a_la_terminada_de_la_misma_cuenta(self):
        self.trabajo(self.ig, 'terminado', horas=2)
        activa = self.trabajo(self.ig, 'corriendo')
        self.assertEqual(list(self.resumen()), [activa.pk])

    def test_plantilla_trae_cerrar_accesible_y_el_usuario(self):
        html = render_to_string('whatsapp/historial/_historial_resumen.html', {'user': self.dueno})
        self.assertIn('class="btn btn-secondary hist-cerrar" aria-label="Cerrar todo el historial"', html)
        self.assertIn('data-hist-cerrar-todo hidden', html)
        self.assertIn(f'data-hist-usuario="{self.dueno.pk}"', html)
        self.assertIn('historial_publicaciones.js?v1.3', html)

    def test_cada_importacion_trae_su_cuenta_para_el_cerrar(self):
        terminada = self.trabajo(self.fb, 'terminado', horas=1)
        self.assertEqual(self.resumen()[terminada.pk]['cuenta'], 'Facebook fb')
