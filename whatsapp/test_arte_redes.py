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
from unittest import mock

from django.test import SimpleTestCase
from PIL import Image

from whatsapp import arte_compositor as arte
from whatsapp import crear_con_ia, planificador
from whatsapp.models import PublicacionProgramada
from whatsapp.test_planificador_ia_imagen import MINIMAX  # noqa: E402
from whatsapp.test_arte_compositor import CREAR, MARCA, TEXTOS, URL, AjustaTuArteTest, ruidosa, setUpModule, tearDownModule  # noqa: F401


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
        self.assertEqual(crear_con_ia.formatos_de('publicacion', 'instagram'), ('feed', 'cuadrado', 'historia'))
        self.assertEqual(crear_con_ia.formatos_de('historia', 'instagram'), ('historia',))
        self.assertEqual(crear_con_ia.formatos_de('historia', 'linkedin'), ())
        elegidos = crear_con_ia.formatos_elegidos(json.dumps({'instagram': 'cuadrado', 'facebook': 'raro'}),
                                                  'publicacion', ['instagram', 'facebook', 'youtube'])
        self.assertEqual(elegidos, {'instagram': ['cuadrado'], 'facebook': ['feed']})
        varios = crear_con_ia.formatos_elegidos(json.dumps({'instagram': ['historia']}), 'publicacion', ['instagram'])
        self.assertEqual(varios, {'instagram': ['feed', 'historia']})
        historia = [f for f in crear_con_ia.opciones_formatos('publicacion', ['instagram'])[0]['formatos'] if f['aparte']]
        self.assertEqual([f['clave'] for f in historia], ['historia'])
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
        return self.entrar(self.dueno).post(CREAR, {
            'action': 'arte_adaptar', 'imagen_ia': token, 'tipo': 'publicacion',
            'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva'}),
            'arte_diseno': json.dumps({'esquema': 'titular_arriba', 'posicion': 'arriba'}), **extra})

    def guardar(self, token, **extra):
        return self.entrar(self.dueno).post(CREAR, {
            'action': 'enviar', 'titulo': 'Servicios', 'texto': 'Conoce nuestros servicios.', 'tipo': 'publicacion',
            'cuentas': [self.sesion.pk], 'imagen_ia': token,
            'arte_diseno': json.dumps({'esquema': 'titular_arriba', 'posicion': 'arriba'}),
            'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva', 'posicion': 'arriba',
                                      'escena': 'Office'}),
            'programada_para': (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M'), **extra}).json()[0]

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
        self.assertFalse(respuesta['error'], respuesta)
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual(pieza.estado, 'borrador')
        nombre = planificador.imagen_de_red(pieza, 'instagram')
        self.assertTrue(nombre)
        with planificador.almacen_de_imagenes().open(nombre, 'rb') as archivo:
            self.assertEqual(Image.open(archivo).size, (1080, 1080))
        self.assertEqual(planificador.texto_de_red(pieza, 'instagram'), 'Solo para Instagram #software')
        self.assertEqual(pieza.datos_ia['arte']['formatos'], {'instagram': ['cuadrado']})
        self.assertIn('Solo para Instagram', json.dumps(planificador.huella(pieza)) + str(pieza.opciones_red))

    def test_el_formato_recomendado_no_duplica_la_imagen_ni_el_texto_igual(self):
        token = self.variante()
        self.guardar(token, formatos_red=json.dumps({'instagram': 'feed'}),
                     textos_red=json.dumps({'instagram': 'Conoce nuestros servicios.'}))
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual(planificador.imagen_de_red(pieza, 'instagram'), '')
        self.assertEqual(planificador.texto_de_red(pieza, 'instagram'), '')

    def test_editar_una_pieza_con_arte_reabre_los_pasos_con_lo_guardado(self):
        token = self.variante()
        self.guardar(token, formatos_red=json.dumps({'instagram': ['cuadrado']}))
        pieza = PublicacionProgramada.objects.get()
        html = self.entrar(self.dueno).get(f'{CREAR}?pieza={pieza.pk}').content.decode()
        self.assertIn(f'&quot;pieza&quot;: {pieza.pk}', html)
        self.assertIn('Servicios de software', html)
        self.assertIn('cuadrado', html)
        tablero = self.entrar(self.dueno).get(URL, {'pestana': 'tablero', 'pieza': pieza.pk}).content.decode()
        self.assertIn(f'href="{CREAR}?pieza={pieza.pk}"', tablero)
        respuesta = self.entrar(self.dueno).post(CREAR, {
            'action': 'arte_componer', 'imagen_ia': '', 'pieza': pieza.pk, 'tipo': 'publicacion',
            'datos_arte': json.dumps({'titulo_arte': 'Otro título'}),
            'arte_diseno': json.dumps({'esquema': 'franja_oferta', 'posicion': 'abajo'})})
        self.assertEqual((respuesta.status_code, respuesta['Content-Type']), (200, 'image/jpeg'))
        self.assertIsNone(crear_con_ia.arte_para_reabrir(PublicacionProgramada(datos_ia={})))

    def test_feed_e_historia_de_la_misma_cuenta_crean_una_pieza_hermana(self):
        token = self.variante()
        respuesta = self.guardar(token, formatos_red=json.dumps({'instagram': ['feed', 'historia']}))
        self.assertFalse(respuesta['error'], respuesta)
        pieza = PublicacionProgramada.objects.get(tipo='publicacion')
        hermana = PublicacionProgramada.objects.get(tipo='historia')
        self.assertTrue(pieza.datos_ia['grupo_ia'])
        self.assertEqual(hermana.datos_ia['grupo_ia'], pieza.datos_ia['grupo_ia'])
        self.assertEqual((hermana.estado, hermana.programada_para), ('borrador', pieza.programada_para))
        self.assertEqual([d.red for d in planificador.destinos_de(hermana)], ['instagram'])
        with hermana.imagen.open('rb') as archivo:
            self.assertEqual(Image.open(archivo).size, (1080, 1920))
        self.assertEqual(planificador.hermanas_de(pieza), [hermana])
        self.assertEqual(hermana.datos_ia['arte']['formatos'], {'instagram': ['feed', 'historia']})

    def test_volver_a_guardar_actualiza_la_hermana_sin_duplicarla(self):
        token = self.variante()
        self.guardar(token, formatos_red=json.dumps({'instagram': ['feed', 'historia']}))
        pieza = PublicacionProgramada.objects.get(tipo='publicacion')
        primera = PublicacionProgramada.objects.get(tipo='historia').imagen.name
        self.guardar('', pieza=pieza.pk, formatos_red=json.dumps({'instagram': ['feed', 'historia']}),
                     arte_diseno=json.dumps({'esquema': 'franja_oferta', 'posicion': 'abajo'}))
        self.assertEqual(PublicacionProgramada.objects.filter(tipo='historia', status=True).count(), 1)
        self.assertNotEqual(PublicacionProgramada.objects.get(tipo='historia').imagen.name, primera)

    def test_el_copy_de_una_red_fuera_de_limite_no_guarda_nada(self):
        token = self.variante()
        muchos = ' '.join(f'#tag{i}' for i in range(40))
        respuesta = self.guardar(token, formatos_red=json.dumps({'instagram': 'feed'}),
                                 textos_red=json.dumps({'instagram': 'Hola ' + muchos}))
        self.assertTrue(respuesta['error'])
        self.assertFalse(PublicacionProgramada.objects.exists())
        self.assertIn('Instagram', respuesta['message'])

    def zip(self, usuario, token, pares, **extra):
        return self.entrar(usuario).post(CREAR, {
            'action': 'descargar_zip', 'imagen_ia': token, 'tipo': 'publicacion', 'pares': json.dumps(pares),
            'datos_arte': json.dumps({'titulo_arte': 'Servicios de software', 'boton': 'Reserva'}),
            'arte_diseno': json.dumps({'posicion': 'arriba'}), 'texto': 'Copy general',
            'textos_red': json.dumps({'instagram': 'Copy de Instagram'}), **extra})

    def test_descargar_todo_arma_un_zip_con_cada_formato_y_el_copy(self):
        import zipfile
        token = self.variante()
        respuesta = self.zip(self.dueno, token, [['instagram', 'cuadrado'], ['instagram', 'feed'], ['facebook', 'enlace'],
                                                 ['instagram', 'enlace'], ['instagram', 'cuadrado'], 'basura'])
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/zip')
        self.assertIn('crear-con-ia.zip', respuesta['Content-Disposition'])
        archivo = zipfile.ZipFile(io.BytesIO(respuesta.content))
        self.assertEqual(sorted(archivo.namelist()), ['copy_facebook.txt', 'copy_instagram.txt',
                                                      'facebook_enlace_1200x630.jpg', 'instagram_cuadrado_1080x1080.jpg',
                                                      'instagram_feed_1080x1350.jpg'])
        self.assertEqual(Image.open(io.BytesIO(archivo.read('facebook_enlace_1200x630.jpg'))).size, (1200, 630))
        self.assertEqual(archivo.read('copy_instagram.txt').decode(), 'Copy de Instagram')
        self.assertEqual(archivo.read('copy_facebook.txt').decode(), 'Copy general')
        self.assertEqual(self.zip(self.supervisor, token, [['instagram', 'feed']]).status_code, 404)
        self.assertEqual(self.zip(self.dueno, token, []).json()['message'], crear_con_ia.TEXTO_ZIP_VACIO)
        with mock.patch.object(crear_con_ia, 'MAX_ARCHIVOS_ZIP', 1):
            self.assertEqual(self.zip(self.dueno, token, [['instagram', 'feed'], ['instagram', 'cuadrado']]).json()['message'],
                             crear_con_ia.TEXTO_ZIP_GRANDE)

    def test_mejor_calidad_genera_solo_la_horizontal_y_la_usa_en_esos_formatos(self):
        import zipfile
        token = self.variante()
        horizontal = Image.new('RGB', (1440, 816), (220, 30, 30))
        salida = io.BytesIO()
        horizontal.save(salida, 'JPEG')
        with mock.patch(MINIMAX, return_value=[salida.getvalue()]) as generador:
            datos = self.entrar(self.dueno).post(CREAR, {'action': 'ia_horizontal', 'escena': 'Office',
                                                        'estilo': 'fotografia', 'posicion': 'arriba'}).json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(generador.call_count, 1)
        self.assertEqual(generador.call_args.args[2], crear_con_ia.PROPORCION_HORIZONTAL)
        self.assertIn(crear_con_ia.COMPOSICION_HORIZONTAL, generador.call_args.args[1])
        nueva = datos['token']
        bases = crear_con_ia.bases_horizontales(self.dueno, json.dumps({'enlace': nueva, 'cuadrado': nueva,
                                                                        'horizontal': 'ajeno'}))
        self.assertEqual(set(bases), {'enlace'})
        self.assertEqual(crear_con_ia.bases_horizontales(self.supervisor, json.dumps({'enlace': nueva})), {})
        respuesta = self.zip(self.dueno, token, [['facebook', 'enlace'], ['instagram', 'cuadrado']],
                             horizontales=json.dumps({'enlace': nueva}))
        archivo = zipfile.ZipFile(io.BytesIO(respuesta.content))
        enlace = Image.open(io.BytesIO(archivo.read('facebook_enlace_1200x630.jpg'))).convert('RGB')
        cuadrado = Image.open(io.BytesIO(archivo.read('instagram_cuadrado_1080x1080.jpg'))).convert('RGB')
        rojo = enlace.getpixel((900, 500))
        self.assertGreater(rojo[0], 150)
        self.assertLess(rojo[2], 120)
        self.assertLess(cuadrado.getpixel((900, 900))[0], 120)

    def test_la_pantalla_trae_el_paso_de_redes(self):
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        for marca in ('¿Dónde lo vas a publicar?', 'data-ci-redes', 'data-ci-red-caja="instagram"', 'Copy para cada red',
                      'Volver a adaptar', 'Descargar todo', 'Enviar a publicación', '&quot;instagram&quot;',
                      'Mejor calidad en horizontales: crear imagen nueva con IA', 'data-ci-pasara-calidad'):
            self.assertIn(marca, html)


for _nombre in [n for n in dir(AjustaTuArteTest) if n.startswith("test_") and n not in RedesDelArteTest.__dict__]:
    setattr(RedesDelArteTest, _nombre, None)
