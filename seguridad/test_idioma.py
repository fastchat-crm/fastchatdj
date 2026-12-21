"""Selector Español / English de las pantallas de la revisión de Meta (`seguridad/idioma.py`).

Corre con base y estado en memoria:
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python correr_pruebas.py seguridad.test_idioma
"""
import os
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import Group
from django.template import Context, Template
from django.test import Client, RequestFactory, TestCase
from django.utils import timezone, translation

from seguridad import idioma
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ETIQUETAS_SIN_PROCESAR = ('{{ _(', '{% trans', '{% blocktrans', '|escapejs }}', '|traducir')
APPS_CON_CATALOGO = ('seguridad', 'public', 'whatsapp', 'facebook', 'instagram', 'pwa')
RUTAS_CLIENTE = ('/whatsapp/sesiones/', '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/instagram/', '/conversaciones/',
                 '/facebook/conversaciones/', '/comentarios/', '/facebook/comentarios/', '/publicaciones/',
                 '/facebook/publicaciones/', '/whatsapp/plantillas/')


class SoloEspanolTest(TestCase):
    def test_apagado_siempre_espanol_y_sin_selector(self):
        self.assertFalse(idioma._MULTIDIOMA_ANTES)
        request = RequestFactory().get('/')
        request.COOKIES[idioma.COOKIE] = 'en'
        with mock.patch.object(idioma, 'MULTIDIOMA', False):
            self.assertEqual(idioma.idioma_pedido(request), 'es')
            vista = idioma.con_idioma(lambda r: (r.selector_idioma, r.idioma))
            self.assertEqual(vista(request), (False, 'es'))


def setUpModule():
    idioma._MULTIDIOMA_ANTES = idioma.MULTIDIOMA
    idioma.MULTIDIOMA = True


def tearDownModule():
    idioma.MULTIDIOMA = idioma._MULTIDIOMA_ANTES


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        estado = EstadoEnMemoria()
        for nombre in ('get', 'set', 'add', 'incr', 'delete', 'delete_many'):
            parche = mock.patch(f'whatsapp.estado_compartido.{nombre}', getattr(estado, nombre))
            parche.start()
            self.addCleanup(parche.stop)

    def cliente(self, codigo=None, usuario=None):
        cliente = Client()
        if codigo:
            cliente.cookies[idioma.COOKIE] = codigo
        if usuario:
            cliente.force_login(usuario)
        return cliente


class CambiarIdiomaTest(Base):
    def test_pone_la_cookie_y_vuelve_a_la_pagina_local(self):
        respuesta = self.cliente().get('/idioma/en/', {'next': '/login/'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], '/login/')
        self.assertEqual(respuesta.cookies[idioma.COOKIE].value, 'en')
        self.assertTrue(respuesta.cookies[idioma.COOKIE]['httponly'])
        self.assertEqual(respuesta.cookies[idioma.COOKIE]['samesite'], 'Lax')

    def test_vuelve_al_espanol(self):
        respuesta = self.cliente('en').get('/idioma/es/', {'next': '/privacidad/'})
        self.assertEqual(respuesta['Location'], '/privacidad/')
        self.assertEqual(respuesta.cookies[idioma.COOKIE].value, 'es')

    def test_no_redirige_fuera_del_dominio(self):
        for destino in ('https://otro-sitio.example/', '//otro-sitio.example/login/', '/\\otro-sitio.example',
                        'javascript:alert(1)', 'http://testserver.otro-sitio.example/'):
            with self.subTest(destino=destino):
                respuesta = self.cliente().get('/idioma/en/', {'next': destino})
                self.assertEqual(respuesta.status_code, 302)
                self.assertEqual(respuesta['Location'], '/')

    def test_referer_ajeno_tampoco(self):
        respuesta = self.cliente().get('/idioma/en/', HTTP_REFERER='https://otro-sitio.example/trampa/')
        self.assertEqual(respuesta['Location'], '/')

    def test_referer_propio_si(self):
        respuesta = self.cliente().get('/idioma/en/', HTTP_REFERER='http://testserver/eliminacion-de-datos/')
        self.assertEqual(respuesta['Location'], 'http://testserver/eliminacion-de-datos/')

    def test_codigo_desconocido_es_404(self):
        respuesta = self.cliente().get('/idioma/fr/', {'next': '/login/'})
        self.assertEqual(respuesta.status_code, 404)
        self.assertNotIn(idioma.COOKIE, respuesta.cookies)


class PaginasPublicasTest(Base):
    def test_paginas_publicas_sin_etiquetas_sin_procesar(self):
        for ruta in ('/login/', '/eliminacion-de-datos/', '/privacidad/', '/terminosycondiciones/',
                     '/eliminacion-de-datos/estado/codigo-inexistente/'):
            for codigo in ('en', None):
                with self.subTest(ruta=ruta, idioma=codigo):
                    html = self.cliente(codigo).get(ruta).content.decode()
                    for marca in ETIQUETAS_SIN_PROCESAR:
                        self.assertNotIn(marca, html)

    def test_login_en_ingles_con_la_cookie(self):
        html = self.cliente('en').get('/login/').content.decode()
        self.assertIn('<html lang="en">', html)
        self.assertIn('Use your MensajerIA username and password.', html)
        self.assertIn('>Log in<', html)
        self.assertNotIn('Inicia sesión', html)
        self.assertNotIn('fc-idioma', html)

    def test_login_en_espanol_sin_cookie(self):
        html = self.cliente().get('/login/').content.decode()
        self.assertIn('<html lang="es">', html)
        self.assertIn('Usa tu usuario y tu contraseña de MensajerIA.', html)
        self.assertNotIn('Use your MensajerIA username', html)
        self.assertNotIn('fc-idioma', html)

    def test_paginas_publicas_sin_selector_de_idioma(self):
        for ruta in ('/', '/login/', '/eliminacion-de-datos/', '/terminosycondiciones/'):
            for codigo in ('en', None):
                with self.subTest(ruta=ruta, idioma=codigo):
                    html = self.cliente(codigo).get(ruta).content.decode()
                    self.assertNotIn('fc-idioma', html)
                    self.assertNotIn('/idioma/es/?next=', html)
                    self.assertNotIn('/idioma/en/?next=', html)

    def test_cookie_desconocida_cuenta_como_espanol(self):
        html = self.cliente('fr').get('/login/').content.decode()
        self.assertIn('<html lang="es">', html)

    def test_eliminacion_de_datos(self):
        ingles = self.cliente('en').get('/eliminacion-de-datos/').content.decode()
        espanol = self.cliente().get('/eliminacion-de-datos/').content.decode()
        self.assertIn('<h1 class="legal-title">Data deletion</h1>', ingles)
        self.assertIn('What is deleted', ingles)
        self.assertIn('?subject=Data%20deletion', ingles)
        self.assertIn('<h1 class="legal-title">Eliminación de datos</h1>', espanol)
        self.assertIn('Qué se elimina', espanol)
        self.assertIn('?subject=Eliminaci%C3%B3n%20de%20datos', espanol)

    def test_privacidad(self):
        ingles = self.cliente('en').get('/privacidad/').content.decode()
        espanol = self.cliente().get('/privacidad/').content.decode()
        self.assertIn('Privacy Policy', ingles)
        self.assertIn('We do not sell or rent personal data.', ingles)
        self.assertIn('Política de Privacidad', espanol)
        self.assertIn('No vendemos ni alquilamos datos personales.', espanol)

    def test_estado_de_solicitud(self):
        respuesta = self.cliente('en').get('/eliminacion-de-datos/estado/codigo-inexistente/')
        self.assertIn('We could not find this request', respuesta.content.decode())

    def test_el_idioma_no_se_queda_activo_despues_de_la_vista(self):
        self.cliente('en').get('/login/')
        self.assertNotEqual(translation.get_language(), 'en')
        html = self.cliente().get('/login/').content.decode()
        self.assertIn('Inicia sesión', html)

    def test_respuesta_varia_por_cookie(self):
        respuesta = self.cliente('en').get('/login/')
        self.assertIn('Cookie', respuesta['Vary'])


class PantallasDelClienteTest(Base):
    @classmethod
    def setUpTestData(cls):
        from autenticacion.models import Usuario
        from seguridad.models import GroupModulo, Modulo
        from whatsapp.models import ComentarioSocial, ConfigMessenger, Contacto, ConversacionWhatsApp, SesionWhatsApp
        cls.dueno = Usuario.objects.create_user(username='duena.idioma', password='x', is_staff=True, first_name='Lucía')
        grupo = Group.objects.create(name='Clientes idioma')
        rol = GroupModulo.objects.get_or_create(group=grupo)[0]
        for orden, ruta in enumerate(RUTAS_CLIENTE):
            rol.modulos.add(Modulo.objects.create(url=ruta, nombre=ruta, orden=orden))
        cls.dueno.groups.add(grupo)
        cls.fb = SesionWhatsApp.objects.create(nombre='Página inventada', proveedor='messenger', estado='conectado',
                                               usuario=cls.dueno, session_id='messenger-idioma', modo_bot='ninguno')
        ConfigMessenger.objects.create(sesion=cls.fb, page_id='9000001', page_name='Página inventada', access_token='T',
                                       webhook_verify_token='v')
        contacto = Contacto.objects.create(sesion=cls.fb, from_number='7001', contacto_numero='7001',
                                           contacto_nombre='Cliente inventado', canal='facebook',
                                           fecha_ultimo_mensaje=timezone.now() - timedelta(hours=1))
        ConversacionWhatsApp.objects.create(contacto=contacto, estado_conversacion=0, proveedor_atencion='messenger',
                                            ai_activo=False)
        ComentarioSocial.objects.create(sesion=cls.fb, canal='facebook', comment_id='c-idioma', media_id='9000001_p1',
                                        autor_username='Autora inventada', autor_external_id='a1', texto='¿Abren hoy?',
                                        fecha_comentario=timezone.now() - timedelta(minutes=30))

    def setUp(self):
        super().setUp()
        from whatsapp import publicaciones_unificadas as pub
        parche = mock.patch.object(pub, 'publicaciones_en_vivo', side_effect=lambda cuentas, actualizar=False, plazo=None: {
            c.pk: {'publicaciones': []} for c in cuentas})
        parche.start()
        self.addCleanup(parche.stop)

    def pagina(self, ruta, codigo=None):
        respuesta = self.cliente(codigo, self.dueno).get(ruta, follow=True)
        self.assertEqual(respuesta.status_code, 200, ruta)
        return respuesta.content.decode()

    def test_conexiones(self):
        ingles, espanol = self.pagina('/whatsapp/sesiones/', 'en'), self.pagina('/whatsapp/sesiones/')
        self.assertIn('Connected networks', ingles)
        self.assertIn('Connect a network', ingles)
        self.assertIn('class="dropdown fc-idioma"', ingles)
        self.assertIn('Redes conectadas', espanol)
        self.assertNotIn('Connected networks', espanol)

    def test_cuentas_de_facebook(self):
        ingles, espanol = self.pagina('/whatsapp/sesiones/facebook/', 'en'), self.pagina('/whatsapp/sesiones/facebook/')
        self.assertIn('Connected networks', ingles)
        self.assertIn('Redes conectadas', espanol)

    def test_bandeja_de_mensajes(self):
        ingles, espanol = self.pagina('/conversaciones/facebook/', 'en'), self.pagina('/conversaciones/facebook/')
        self.assertIn('Search conversation...', ingles)
        self.assertIn('Reply to customer', ingles)
        self.assertIn('<html lang="en"', ingles)
        self.assertIn('Buscar conversación...', espanol)

    def test_bandeja_de_comentarios(self):
        ingles, espanol = self.pagina('/comentarios/facebook/', 'en'), self.pagina('/comentarios/facebook/')
        self.assertIn('Comment filters', ingles)
        self.assertIn('1 comment', ingles)
        self.assertIn('Filtros de comentarios', espanol)
        self.assertIn('1 comentario', espanol)

    def test_plantillas(self):
        ingles = self.pagina('/whatsapp/plantillas/', 'en')
        self.assertIn('What are WhatsApp templates for?', ingles)

    def test_pantalla_sin_selector_sigue_en_espanol(self):
        html = self.pagina('/notificaciones/', 'en')
        self.assertNotIn('fc-idioma-lista', html)
        self.assertIn('<html lang="es"', html)

    def test_ninguna_pantalla_decorada_deja_etiquetas_sin_procesar(self):
        rutas = ('/whatsapp/sesiones/', '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/instagram/', '/conversaciones/facebook/',
                 '/facebook/conversaciones/', '/comentarios/facebook/', '/facebook/comentarios/', '/publicaciones/facebook/',
                 '/facebook/publicaciones/', '/whatsapp/plantillas/', '/whatsapp/plantillas/?action=add')
        for ruta in rutas:
            for codigo in ('en', None):
                with self.subTest(ruta=ruta, idioma=codigo):
                    html = self.pagina(ruta, codigo)
                    for marca in ETIQUETAS_SIN_PROCESAR:
                        self.assertNotIn(marca, html)

    def test_bandeja_lleva_dropdown_y_lista_en_el_menu_del_avatar(self):
        html = self.pagina('/conversaciones/facebook/', 'en')
        self.assertIn('<div class="fc-idioma-chat"><div class="dropdown fc-idioma">', html)
        self.assertIn('<div class="fc-idioma-menu d-sm-none"><ul class="fc-idioma-lista fc-idioma-lista-fija"', html)

    def test_redirecciones_por_red_traducidas(self):
        html = self.pagina('/facebook/conversaciones/', 'en')
        self.assertIn('class="dropdown fc-idioma"', html)
        self.assertIn('Search conversation...', html)

    def test_textos_de_javascript(self):
        ingles, espanol = self.pagina('/comentarios/facebook/', 'en'), self.pagina('/comentarios/facebook/')
        self.assertIn('"Responder": "Reply"', ingles)
        self.assertIn('<script id="fc-textos-idioma" type="application/json">{}</script>', espanol)


class PlantillasTest(TestCase):
    def test_nada_que_traducir_dentro_de_verbatim(self):
        hallados = []
        for raiz, carpetas, archivos in os.walk(RAIZ):
            carpetas[:] = [c for c in carpetas if c not in ('venv', 'media', 'static', 'node_modules', '.git', '__pycache__')]
            for nombre in archivos:
                if not nombre.endswith('.html'):
                    continue
                ruta = os.path.join(raiz, nombre)
                with open(ruta, encoding='utf-8') as archivo:
                    texto = archivo.read()
                for bloque in re.findall(r'{%\s*verbatim\s*%}(.*?){%\s*endverbatim\s*%}', texto, re.S):
                    if re.search(r'\{\{\s*_\(|\{%\s*(?:trans|translate|blocktrans|blocktranslate)\b|\|traducir', bloque):
                        hallados.append(os.path.relpath(ruta, RAIZ))
        self.assertEqual(hallados, [])

    def test_textos_de_fct_y_fcf_estan_en_textos_js(self):
        faltan = set()
        patron = re.compile(r"""fc[TF]\((['"])(.*?)\1[,)]""")
        for carpeta in ('static/js', 'static/stylenew', 'templates', 'whatsapp/templates', 'facebook/templates',
                        'instagram/templates'):
            for raiz, _carpetas, archivos in os.walk(os.path.join(RAIZ, carpeta)):
                for nombre in archivos:
                    if nombre.endswith(('.js', '.html')):
                        with open(os.path.join(raiz, nombre), encoding='utf-8') as archivo:
                            faltan.update(m.group(2) for m in patron.finditer(archivo.read())
                                          if m.group(2) not in idioma.TEXTOS_JS)
        self.assertEqual(sorted(faltan), [])

    def test_css_del_selector(self):
        with open(os.path.join(RAIZ, 'static/css/core/selector_idioma.css'), encoding='utf-8') as archivo:
            css = archivo.read()
        self.assertIn('min-height: 44px;', css)
        self.assertRegex(css, r'@media \(min-width: 992px\) \{\s*\.fc-idioma-boton,\s*\.fc-idioma-opcion \{\s*min-height: 38px;')
        for prohibido in ('outline-', 'celeste', '#00cdff', '/*', 'transparent'):
            if prohibido == 'outline-':
                self.assertNotIn('btn-outline', css)
                continue
            self.assertNotIn(prohibido, css)
        for ruta in ('templates/base.html', 'templates/base_chat.html'):
            with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
                self.assertIn('/static/css/core/selector_idioma.css?v1.2', archivo.read(), ruta)
        for ruta in ('templates/public/seguridad/base_auth.html', 'templates/public/landing/baselanding.html',
                     'templates/public/eliminacion_datos.html', 'templates/public/terminosycondiciones.html'):
            with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
                self.assertNotIn('selector_idioma', archivo.read(), ruta)

    def test_funciones_js_seguras(self):
        from seguridad.templatetags.idioma import FUNCION_JS
        self.assertIn('Object.prototype.hasOwnProperty.call', FUNCION_JS)
        self.assertIn('window.fcF=', FUNCION_JS)
        self.assertIn('.replace(/%(s|1|2)/g,function(', FUNCION_JS)


class CatalogosTest(TestCase):
    def test_cada_app_tiene_po_y_mo(self):
        for app in APPS_CON_CATALOGO:
            for extension in ('po', 'mo'):
                with self.subTest(app=app, extension=extension):
                    self.assertTrue(os.path.isfile(os.path.join(RAIZ, app, 'locale', 'en', 'LC_MESSAGES', f'django.{extension}')))

    def test_traducciones_y_plurales(self):
        with translation.override('en'):
            self.assertEqual(translation.gettext('Redes conectadas'), 'Connected networks')
            self.assertEqual(translation.ngettext('%(n)s comentario', '%(n)s comentarios', 2) % {'n': 2}, '2 comments')
            self.assertEqual(translation.gettext('Ver publicación'), 'View post')
        self.assertEqual(translation.gettext('Redes conectadas'), 'Redes conectadas')

    def test_textos_js_estan_traducidos(self):
        with translation.override('en'):
            sin_traducir = [texto for texto in idioma.TEXTOS_JS if translation.gettext(texto) == texto
                            and texto not in ('Error', 'Video', 'Reel', 'Short', '%s hashtags')]
        self.assertEqual(sin_traducir, [])

    def test_filtro_traducir(self):
        plantilla = Template('{% load idioma %}{{ a|traducir }}|{{ b|traducir }}|{{ c|traducir }}')
        with translation.override('en'):
            self.assertEqual(plantilla.render(Context({'a': 'Conversaciones', 'b': 'Mi cuenta 7', 'c': None})),
                             'Conversations|Mi cuenta 7|None')

    def test_decorador_restaura_el_idioma_si_la_vista_falla(self):
        def vista(request):
            raise ValueError('falla')
        peticion = RequestFactory().get('/', HTTP_COOKIE='idioma=en')
        with self.assertRaises(ValueError):
            idioma.con_idioma(vista)(peticion)
        self.assertNotEqual(translation.get_language(), 'en')
