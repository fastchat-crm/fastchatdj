"""Modal «Traer historial» (lote `historial_ux`): la tarjeta de la cuenta ya no trae el formulario, solo el botón que abre
un único modal de la página (`whatsapp/historial/_historial_modal.html`, incluido una vez en el tablero); la vista
manda el nombre de la cuenta para el título y la validación en el servidor no cambia. Estado compartido en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_historial_ux
"""
from django.template.loader import get_template, render_to_string

from whatsapp.test_historial_publicaciones import Base


class ModalTraerHistorial(Base):
    def test_tarjeta_solo_trae_el_boton_que_abre_el_modal(self):
        html = render_to_string('whatsapp/historial/_historial_cuenta.html', {'sesion': self.ig})
        self.assertIn('aria-haspopup="dialog" data-hist-abrir', html)
        for viejo in ('data-hist-form', 'data-hist-desde', 'data-hist-lanzar', 'data-hist-pasos', 'data-hist-cancelar'):
            self.assertNotIn(viejo, html)

    def test_modal_de_la_plantilla_con_pie_y_pantalla_completa_en_celular(self):
        html = render_to_string('whatsapp/historial/_historial_modal.html', {})
        self.assertIn('class="modal fade hist-modal" id="hist-modal" tabindex="-1" aria-labelledby="hist-modal-titulo"', html)
        self.assertIn('modal-dialog modal-dialog-centered modal-dialog-scrollable modal-fullscreen-sm-down', html)
        self.assertIn('<button type="button" class="btn btn-primary" data-hist-lanzar>', html)
        self.assertIn('<button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancelar</button>', html)
        self.assertIn('<button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Cerrar"></button>', html)
        for parte in ('data-hist-atajos', 'data-hist-desde', 'data-hist-hasta', 'data-hist-error', 'data-hist-pasos',
                      'Esto es lo que pasará', 'role="region" tabindex="0"'):
            self.assertIn(parte, html)

    def test_tablero_incluye_un_solo_modal_y_las_versiones_nuevas(self):
        fuente = get_template('whatsapp/sesiones/tablero.html').template.source
        self.assertEqual(fuente.count("{% include 'whatsapp/historial/_historial_modal.html' %}"), 1)
        self.assertIn('historial_publicaciones.css?v1.3', fuente)
        self.assertIn('historial_publicaciones.js?v1.3', fuente)
        self.assertIn('historial_publicaciones.css?v1.3', get_template('whatsapp/publicaciones/listado.html').template.source)

    def test_estado_trae_el_nombre_para_el_titulo_del_modal(self):
        self.client.force_login(self.dueno)
        datos = self.client.get(f'/whatsapp/historial-publicaciones/{self.ig.pk}/').json()
        self.assertEqual(datos['cuenta'], 'Instagram @ig')
        self.assertEqual(self.client.get(f'/whatsapp/historial-publicaciones/{self.li.pk}/').json()['cuenta'], 'LinkedIn li')

    def test_la_validacion_en_el_servidor_no_cambia(self):
        from whatsapp.models import ImportacionHistorial
        self.client.force_login(self.dueno)
        url = f'/whatsapp/historial-publicaciones/{self.ig.pk}/traer/'
        self.assertEqual(self.client.post(url, {'desde': '2026-12-02', 'hasta': '2026-12-01'}).json(),
                         {'error': True, 'message': 'La fecha desde no puede ser posterior a la fecha hasta.'})
        self.assertFalse(ImportacionHistorial.objects.exists())
        respuesta = self.client.post(url, {'desde': '2026-11-01', 'hasta': '2026-12-01'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['cuenta'], 'Instagram @ig')
