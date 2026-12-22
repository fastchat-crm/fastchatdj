"""«Mi marca» simple (`crm/view_perfilempresa.py`, `crm/funciones_marca.py`): edita las mismas fuentes que lee la IA de
contenido (PerfilNegocioIA, tema de la organización, MarcaEquipo y Empresa.logo), sin tablas nuevas. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_mi_marca
"""
import io
import json
import shutil
import tempfile

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings

from crm import equipos_marca as eq, equipos_marca_identidad as identidad, funciones_marca, tema_resolucion
from crm.test_equipos_marca import Pantallas, setUpModule as _preparar, tearDownModule as _limpiar

URL = '/crm/perfil_empresa/'
MEDIOS = tempfile.mkdtemp(prefix='mi_marca_')


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()
    shutil.rmtree(MEDIOS, ignore_errors=True)


def logo_con_fondo_blanco(nombre='logo.png'):
    from PIL import Image, ImageDraw
    imagen = Image.new('RGB', (120, 80), (255, 255, 255))
    dibujo = ImageDraw.Draw(imagen)
    dibujo.rectangle((20, 20, 70, 60), fill=(30, 60, 140))
    dibujo.rectangle((75, 25, 100, 55), fill=(230, 180, 20))
    salida = io.BytesIO()
    imagen.save(salida, 'PNG')
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type='image/png')


class ImagenTest(SimpleTestCase):
    def test_quita_el_fondo_blanco_y_detecta_los_colores(self):
        from PIL import Image
        archivo, colores = funciones_marca.preparar_logo(logo_con_fondo_blanco())
        imagen = Image.open(io.BytesIO(archivo.read()))
        self.assertEqual(imagen.mode, 'RGBA')
        self.assertLess(imagen.size[0], 120)
        self.assertEqual(imagen.getpixel((0, 0))[3] < 40, True)
        self.assertRegex(colores['principal'], r'^#[0-9A-F]{6}$')
        self.assertEqual(colores['principal'], '#1E3C8C')
        self.assertTrue(colores['acento'].startswith('#E'))

    def test_rechaza_lo_que_no_es_imagen_o_pesa_mucho(self):
        with self.assertRaisesMessage(ValueError, 'PNG, JPG o WEBP'):
            funciones_marca.preparar_logo(SimpleUploadedFile('logo.gif', b'GIF89a', content_type='image/gif'))
        with self.assertRaisesMessage(ValueError, 'No pude leer la imagen'):
            funciones_marca.preparar_logo(SimpleUploadedFile('logo.png', b'no es imagen', content_type='image/png'))
        grande = SimpleUploadedFile('logo.png', b'0' * (funciones_marca.TAMANO_MAXIMO_IMAGEN + 1), content_type='image/png')
        with self.assertRaisesMessage(ValueError, 'más de 25 MB'):
            funciones_marca.preparar_logo(grande)

    def test_los_campos_nuevos_ya_estan_migrados(self):
        self.assertEqual(funciones_marca.disponibles(), {'tipografia': True, 'foto_producto': True, 'foto_servicio': True})


@override_settings(MEDIA_ROOT=MEDIOS)
class MiMarcaTest(Pantallas):
    def setUp(self):
        super().setUp()
        cache.clear()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        rol = GroupModulo.objects.get(group=Group.objects.get(name='Marketing'))
        rol.modulos.add(Modulo.objects.create(url=URL, nombre='Mi marca'))

    def post(self, usuario, datos):
        respuesta = self.entrar(usuario).post(URL, datos)
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)

    def test_la_pantalla_es_tu_marca_con_material_y_sin_lo_que_aun_no_existe(self):
        html = self.entrar(self.dueno).get(URL).content.decode()
        for texto in ('Mi marca', 'Solo una vez', 'Nombre de la empresa', '¿A qué se dedica?', 'Si trae fondo blanco, se lo quitamos.',
                      'Material de la empresa', 'Productos y servicios', 'Logos y manual', 'Tono y contacto',
                      'name="color_principal"', 'name="color_apoyo_0"', '/static/js/crm/mi_marca.js?v1.1',
                      '/static/css/crm/mi_marca.css?v1.6', 'href="#mm-ia"', 'Cómo escribe la IA', 'href="#mm-especialistas"'):
            self.assertIn(texto, html)
        self.assertIn('href="#mm-tipografia"', html)
        with open('crm/templates/crm/perfil/view.html', encoding='utf-8') as archivo:
            self.assertNotIn('<style', archivo.read())

    def test_guardar_tu_marca_usa_las_fuentes_de_la_ia(self):
        datos = {'action': 'guardar_tu_marca', 'nombre_empresa': 'Café Aurora', 'descripcion_empresa': 'Café de especialidad',
                 'color_principal': '#1d4ed8', 'color_secundario': '#64748b', 'color_apoyo_0': '#f59e0b',
                 'logo': logo_con_fondo_blanco()}
        self.assertEqual(self.post(self.dueno, datos), [{'error': False, 'reload': True}])
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.descripcion_empresa, 'Café de especialidad')
        self.assertEqual(tema_resolucion._leer_guardado(self.dueno.pk), ('#1d4ed8', '#64748b'))
        marca_equipo = eq.marca_equipo_de(self.perfil)
        self.assertEqual(identidad.colores_de(self.perfil, marca_equipo)['apoyo'], ['#f59e0b'])
        logo = identidad.logo_de(self.perfil)
        self.assertTrue(logo and logo.name.endswith('.png'))
        from crm import equipos_marca_motor as motor
        datos_ia = motor.datos_de_marca(self.perfil, marca_equipo)
        self.assertEqual(datos_ia.descripcion, 'Café de especialidad')
        self.assertIn('#f59e0b', datos_ia.colores)

    def test_detectar_colores_no_guarda(self):
        respuesta = self.entrar(self.dueno).post(URL, {'action': 'detectar_colores', 'logo': logo_con_fondo_blanco()})
        datos = json.loads(respuesta.content)
        self.assertTrue(datos['result'])
        self.assertEqual(set(datos['colores']), {'principal', 'secundario', 'acento'})
        self.assertIsNone(identidad.logo_de(self.perfil))

    def test_guardar_voz_va_a_marca_equipo_sin_borrar_lo_demas(self):
        marca_equipo = eq.marca_equipo_para_guardar(self.perfil, self.base)
        marca_equipo.preferencias = {'publicaciones': {'estructura': 'Gancho y cierre', 'llamada_a_la_accion': 'Escríbenos',
                                                       'redes': {'instagram': {'largo': 'corto', 'hashtags': '#ig'}}}}
        marca_equipo.save()
        datos = {'action': 'guardar_voz', 'publico_objetivo': 'Oficinistas', 'localidad': 'Quito', 'sitio_web': '',
                 'tono': 'Cercano', 'idioma': 'Español', 'palabras_si': 'artesanal', 'palabras_no': 'barato',
                 'hashtags': '#CafeAurora', 'cierre': 'Escríbenos al +593 99 000 0000', 'usar_emojis': '1'}
        self.assertEqual(self.post(self.dueno, datos), [{'error': False, 'reload': True, 'pestana': 'tono'}])
        marca_equipo.refresh_from_db()
        self.perfil.refresh_from_db()
        self.assertEqual((marca_equipo.tono, marca_equipo.hashtags, marca_equipo.cierre), ('Cercano', '#CafeAurora',
                                                                                         'Escríbenos al +593 99 000 0000'))
        publicaciones = marca_equipo.preferencias['publicaciones']
        self.assertEqual(publicaciones['estructura'], 'Gancho y cierre')
        self.assertEqual(publicaciones['redes']['instagram'], {'largo': 'corto', 'hashtags': '#ig'})
        self.assertEqual((self.perfil.publico_objetivo, self.perfil.localidad), ('Oficinistas', 'Quito'))

    def test_el_asesor_ve_la_marca_del_dueno_pero_no_la_cambia(self):
        html = self.entrar(self.asesor).get(URL).content.decode()
        self.assertIn('Café Aurora', html)
        self.assertIn('Solo el dueño de la marca o un supervisor puede cambiarla.', html)
        respuesta = self.post(self.asesor, {'action': 'guardar_tu_marca', 'nombre_empresa': 'HACK', 'descripcion_empresa': 'x'})
        self.assertTrue(respuesta[0]['error'])
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.nombre_empresa, 'Café Aurora')

    def test_un_color_mal_escrito_no_guarda_nada(self):
        datos = {'action': 'guardar_tu_marca', 'nombre_empresa': 'Café Aurora', 'descripcion_empresa': 'No debe quedar',
                 'color_principal': 'rojo', 'color_secundario': '#64748b'}
        respuesta = self.post(self.dueno, datos)
        self.assertTrue(respuesta[0]['error'])
        self.assertIn('#RRGGBB', respuesta[0]['message'])
        self.assertIsNone(tema_resolucion._leer_guardado(self.dueno.pk))
        self.perfil.refresh_from_db()
        self.assertNotEqual(self.perfil.descripcion_empresa, 'No debe quedar')

    def test_el_supervisor_cambia_la_voz_pero_no_los_colores(self):
        datos = {'action': 'guardar_tu_marca', 'nombre_empresa': 'Café Aurora', 'descripcion_empresa': 'Nueva',
                 'color_principal': '#111111', 'color_secundario': '#222222'}
        respuesta = self.post(self.supervisor, datos)
        self.assertEqual(respuesta, [{'error': False, 'reload': True}])
        self.assertIsNone(tema_resolucion._leer_guardado(self.dueno.pk))
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.descripcion_empresa, 'Nueva')

    def test_la_foto_de_productos_y_servicios_se_guarda(self):
        from crm.models import ProductoIA, ServicioIA
        datos = {'action': 'addproducto', 'nombre': 'Café molido', 'descripcion': 'Bolsa de 500 g', 'precio': '12.50',
                 'foto': logo_con_fondo_blanco('cafe.png')}
        self.assertEqual(self.post(self.dueno, datos), [{'error': False, 'reload': True}])
        producto = ProductoIA.objects.get(perfil=self.perfil, nombre='Café molido')
        self.assertTrue(producto.foto.name.startswith('marca/productos/') and producto.foto.name.endswith('.png'))
        datos = {'action': 'changeproducto', 'pk': producto.pk, 'nombre': 'Café molido', 'descripcion': 'Bolsa de 1 kg',
                 'precio': '20', 'foto': logo_con_fondo_blanco('cafe_kilo.png')}
        self.assertEqual(self.post(self.dueno, datos), [{'error': False, 'reload': True}])
        producto.refresh_from_db()
        self.assertIn('cafe_kilo', producto.foto.name)
        self.assertEqual(producto.descripcion, 'Bolsa de 1 kg')
        datos = {'action': 'addservicio', 'nombre': 'Catación', 'descripcion': 'Para grupos', 'precio_referencial': '30',
                 'foto': logo_con_fondo_blanco('catacion.png')}
        self.assertEqual(self.post(self.dueno, datos), [{'error': False, 'reload': True}])
        self.assertTrue(ServicioIA.objects.get(perfil=self.perfil, nombre='Catación').foto.name.startswith('marca/servicios/'))

    def test_una_foto_con_formato_no_permitido_no_guarda_el_producto(self):
        from crm.models import ProductoIA
        datos = {'action': 'addproducto', 'nombre': 'Taza', 'precio': '5',
                 'foto': SimpleUploadedFile('taza.gif', b'GIF89a', content_type='image/gif')}
        respuesta = self.entrar(self.dueno).post(URL, datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(ProductoIA.objects.filter(perfil=self.perfil, nombre='Taza').exists())

    def test_el_formulario_de_productos_no_ofrece_marcas_de_otros_clientes(self):
        from crm import marcas
        from crm.forms import ProductoIAForm, ServicioIAForm
        from crm.models import ProductoIA
        ajena = marcas.marca_por_defecto(self.perfil_ajeno)
        for formulario in (ProductoIAForm, ServicioIAForm):
            self.assertNotIn('marca', formulario().fields)
        html = self.entrar(self.dueno).get(URL, {'action': 'addproducto'}).content.decode()
        self.assertNotIn(ajena.nombre, html)
        datos = {'action': 'addproducto', 'nombre': 'Taza', 'precio': '5', 'marca': ajena.pk}
        self.assertEqual(self.post(self.dueno, datos), [{'error': False, 'reload': True}])
        self.assertIsNone(ProductoIA.objects.get(perfil=self.perfil, nombre='Taza').marca_id)
