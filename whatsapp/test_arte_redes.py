"""Pruebas del paso «Elige tus redes» (lote 3 del nuevo Crear con IA): el arte se vuelve a componer en el lienzo de cada
formato (no se estira ni se difumina), con el logo de cada red (estudio de diagramación), el copy por red respeta los
límites de cada red y «Enviar a publicación» deja la pieza «Por aprobar» con la imagen y el texto de cada red en
`opciones_red`. La IA siempre está simulada.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_arte_redes
"""
import io
import json
from datetime import datetime, timedelta

from django.test import SimpleTestCase
from PIL import Image

from whatsapp import arte_compositor as arte
from whatsapp import crear_con_ia, planificador
from whatsapp.models import PublicacionProgramada
from whatsapp.test_arte_compositor import MARCA, TEXTOS, URL, AjustaTuArteTest, ruidosa, setUpModule, tearDownModule  # noqa: F401


def jpeg_de(imagen):
    salida = io.BytesIO()
    imagen.save(salida, 'JPEG')
    return salida.getvalue()


class FormatosTest(SimpleTestCase):
    def test_cada_formato_sale_en_su_medida(self):
        base = jpeg_de(ruidosa())
        for formato, datos in arte.FORMATOS.items():
            jpeg, _info = arte.componer_formato(base, TEXTOS, {}, MARCA, formato, 'facebook')
            self.assertEqual(Image.open(io.BytesIO(jpeg)).size, (datos['ancho'], datos['alto']), formato)

    def test_el_logo_auto_toma_el_de_cada_red_y_el_horizontal_pasa_a_split(self):
        self.assertEqual(arte.diseno_para_formato({'logo': 'auto'}, 'feed', 'instagram')['logo'], 'inf_der')
        self.assertEqual(arte.diseno_para_formato({'logo': 'auto'}, 'tiktok', 'tiktok')['logo'], 'ninguno')
        self.assertEqual(arte.diseno_para_formato({'logo': 'auto'}, 'cuadrado', 'linkedin')['logo'], 'sup_izq')
        self.assertEqual(arte.diseno_para_formato({'logo': 'inf_izq'}, 'feed', 'linkedin')['logo'], 'inf_izq')
        horizontal = arte.diseno_para_formato({'esquema': 'titular_arriba', 'posicion': 'arriba'}, 'horizontal',
                                              'linkedin')
        self.assertEqual((horizontal['esquema'], horizontal['posicion']), ('split', 'izquierda'))
        sin_texto = arte.diseno_para_formato({'posicion': 'sin_texto'}, 'enlace', 'facebook')
        self.assertEqual(sin_texto['posicion'], 'sin_texto')

    def test_formatos_por_tipo_y_eleccion_validada(self):
        self.assertEqual(crear_con_ia.formatos_de('publicacion', 'instagram'), ('feed', 'cuadrado'))
        self.assertEqual(crear_con_ia.formatos_de('historia', 'instagram'), ('historia',))
        self.assertEqual(crear_con_ia.formatos_de('historia', 'linkedin'), ())
        elegidos = crear_con_ia.formatos_elegidos(json.dumps({'instagram': 'cuadrado', 'facebook': 'raro'}),
                                                  'publicacion', ['instagram', 'facebook', 'youtube'])
        self.assertEqual(elegidos, {'instagram': 'cuadrado', 'facebook': 'feed'})
        opciones = crear_con_ia.opciones_formatos('publicacion', ['linkedin'])
        self.assertEqual([f['clave'] for f in opciones[0]['formatos']], ['horizontal', 'cuadrado', 'vertical'])
        self.assertTrue(opciones[0]['formatos'][0]['recomendado'])

    def test_solo_lleva_imagen_propia_la_red_cuyo_arte_cambia(self):
        diseno = {'posicion': 'arriba', 'logo': 'auto'}
        self.assertFalse(crear_con_ia.necesita_imagen_propia(diseno, 'instagram', 'feed'))
        self.assertTrue(crear_con_ia.necesita_imagen_propia(diseno, 'instagram', 'cuadrado'))
        self.assertTrue(crear_con_ia.necesita_imagen_propia(diseno, 'linkedin', 'vertical'))
        self.assertFalse(crear_con_ia.necesita_imagen_propia({'logo': 'inf_izq'}, 'linkedin', 'vertical'))


class RedesDelArteTest(AjustaTuArteTest):
    def adaptar(self, token, **extra):
        return self.entrar(self.dueno).post(URL, {
            'action': 'arte_adaptar', 'imagen_ia': token, 'tipo': 'publicacion',
            'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva'}),
            'arte_diseno': json.dumps({'esquema': 'titular_arriba', 'posicion': 'arriba'}), **extra})

    def guardar(self, token, **extra):
        return self.entrar(self.dueno).post(URL, {
            'action': 'guardar', 'titulo': 'Servicios', 'texto': 'Conoce nuestros servicios.', 'tipo': 'publicacion',
            'cuentas': [self.sesion.pk], 'imagen_ia': token,
            'arte_diseno': json.dumps({'esquema': 'titular_arriba', 'posicion': 'arriba'}),
            'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva', 'posicion': 'arriba',
                                      'escena': 'Office'}),
            'programada_para': (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M'), **extra})

    def test_adaptar_da_la_vista_y_la_descarga_en_la_medida_del_formato(self):
        token = self.variante()
        vista = self.adaptar(token, red='instagram', formato='cuadrado')
        self.assertEqual(vista.status_code, 200)
        self.assertEqual(Image.open(io.BytesIO(vista.content)).size, (540, 540))
        completo = self.adaptar(token, red='instagram', formato='cuadrado', completo='1')
        self.assertEqual(Image.open(io.BytesIO(completo.content)).size, (1080, 1080))
        self.assertIn('attachment', completo['Content-Disposition'])
        self.assertEqual(self.adaptar(token, red='instagram', formato='horizontal').status_code, 404)
        self.assertEqual(self.adaptar('otro', red='instagram', formato='feed').status_code, 404)

    def test_enviar_deja_por_aprobar_con_la_imagen_y_el_texto_de_cada_red(self):
        token = self.variante()
        respuesta = self.guardar(token, formatos_red=json.dumps({'instagram': 'cuadrado'}),
                                 textos_red=json.dumps({'instagram': 'Solo para Instagram #software'}))
        self.assertEqual(respuesta.status_code, 302)
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual(pieza.estado, 'borrador')
        nombre = planificador.imagen_de_red(pieza, 'instagram')
        self.assertTrue(nombre)
        with planificador.almacen_de_imagenes().open(nombre, 'rb') as archivo:
            self.assertEqual(Image.open(archivo).size, (1080, 1080))
        self.assertEqual(planificador.texto_de_red(pieza, 'instagram'), 'Solo para Instagram #software')
        self.assertEqual(pieza.datos_ia['arte']['formatos'], {'instagram': 'cuadrado'})
        self.assertIn('Solo para Instagram', json.dumps(planificador.huella(pieza)) + str(pieza.opciones_red))

    def test_el_formato_recomendado_no_duplica_la_imagen_ni_el_texto_igual(self):
        token = self.variante()
        self.guardar(token, formatos_red=json.dumps({'instagram': 'feed'}),
                     textos_red=json.dumps({'instagram': 'Conoce nuestros servicios.'}))
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual(planificador.imagen_de_red(pieza, 'instagram'), '')
        self.assertEqual(planificador.texto_de_red(pieza, 'instagram'), '')

    def test_el_copy_de_una_red_fuera_de_limite_no_guarda_nada(self):
        token = self.variante()
        muchos = ' '.join(f'#tag{i}' for i in range(40))
        respuesta = self.guardar(token, formatos_red=json.dumps({'instagram': 'feed'}),
                                 textos_red=json.dumps({'instagram': 'Hola ' + muchos}))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(PublicacionProgramada.objects.exists())
        self.assertIn('Instagram', respuesta.content.decode())

    def test_la_pantalla_trae_el_paso_de_redes(self):
        html = self.entrar(self.dueno).get(URL, {'nueva': '1'}).content.decode()
        for marca in ('Elige tus redes', 'data-pc-redes', 'data-pc-formatos-red', 'data-pc-textos-red',
                      'Adaptar mi arte', '/static/js/whatsapp/planificador_redes.js?v1.0',
                      '/static/css/whatsapp/planificador_redes.css?v1.0', '&quot;instagram&quot;'):
            self.assertIn(marca, html)


for _nombre in [n for n in dir(AjustaTuArteTest) if n.startswith("test_") and n not in RedesDelArteTest.__dict__]:
    setattr(RedesDelArteTest, _nombre, None)
