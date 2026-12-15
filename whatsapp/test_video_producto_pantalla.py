"""Pruebas de la pantalla «Tu producto en el video»: el bloque en el video con IA y en el reel, los botones de cámara en palabras
simples (sin nombres técnicos), el aviso deshabilitado cuando la clave de video no es de Magnific y la versión de los estáticos.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_video_producto_pantalla
"""
from crm.models import ApiKeyIA
from whatsapp import video_producto
from whatsapp.test_crear_ia_carrusel_reel import CREAR, setUpModule, tearDownModule  # noqa: F401
from whatsapp.test_video_producto import ConClaveDeMagnific


class PantallaTest(ConClaveDeMagnific):
    def bloques(self, html):
        partes = html.split('data-vp="')[1:]
        return {p.split('"', 1)[0]: p.split('data-vp-fin', 1)[0] for p in partes}

    def test_el_bloque_esta_en_el_video_y_en_el_reel_con_botones_en_palabras_simples(self):
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        bloques = self.bloques(html)
        self.assertEqual(sorted(bloques), ['ci', 'ct-r'])
        self.assertIn('data-vp-destino="generar_video"', html)
        self.assertIn('data-vp-destino="reel"', html)
        for zona in bloques.values():
            for palabra in ('Tu producto en el video', 'Fija', 'Acercarse', 'Alejarse', 'Girar alrededor', 'Paneo a la izquierda',
                            'Paneo a la derecha', 'Subir', 'Seguir al producto', 'Cámara en mano', 'Con sonido',
                            'Esto es lo que pasará', '5 s', '10 s', '15 s'):
                self.assertIn(palabra, zona)
            for tecnico in ('pushIn', 'orbitRight', 'camera_motion', 'craneUp', 'headTracking', 'seedance', 'Seedance',
                            'magnific', 'Magnific', 'USD'):
                self.assertNotIn(tecnico, zona)
            self.assertNotIn('data-vp-sin-motor', zona)
        self.assertIn('/static/js/whatsapp/crear_ia_producto_video.js?v', html)
        self.assertIn('/static/css/whatsapp/crear_ia_producto_video.css?v', html)
        self.assertIn('Hacer un video con estas vistas', html)

    def test_con_otra_clave_de_video_el_bloque_sale_deshabilitado_con_su_aviso(self):
        self.clave_actual = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-video-0000111122223333',
                                                    alias='MiniMax video', proveedor=9, modelo='MiniMax-H3')
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        self.assertEqual(html.count('data-vp-sin-motor'), 2)
        self.assertIn(video_producto.TEXTO_CLAVE_NO_SIRVE, html)

    def test_el_costo_solo_sale_para_el_superusuario_y_solo_con_monto(self):
        self.dueno.is_superuser = True
        self.dueno.save()
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        self.assertIn('data-vp-ve-costos', html)
        self.assertIn('data-vp-precio="0.1"', html)
