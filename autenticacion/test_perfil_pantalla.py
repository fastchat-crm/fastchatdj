"""Pantalla «Mi perfil» (/perfilpanel/): pestañas, formularios con CSRF, permisos y reglas de la plantilla.

Corre con la base en memoria; nunca toca la base ni los archivos de producción:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py autenticacion.test_perfil_pantalla
"""
import json
import re
import shutil
import tempfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

RUTA = '/perfilpanel/'
RAIZ = Path(settings.BASE_DIR)
PLANTILLA = RAIZ / 'templates' / 'autenticacion' / 'perfil.html'
HOJA = RAIZ / 'static' / 'css' / 'autenticacion' / 'perfil.css'
GUION = RAIZ / 'static' / 'js' / 'autenticacion' / 'perfil.js'
PESTANAS = ('datos', 'seguridad', 'preferencias', 'actividad')
PNG = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89'
       b'\x00\x00\x00\rIDATx\x9ccPM~\xfd\x1f\x00\x04\x97\x02sV\xdd\xaf|\x00\x00\x00\x00IEND\xaeB`\x82')
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><script>alert(1)</script></svg>'
FOTO_NO_ADMITIDA = 'Ese archivo no es una imagen JPG, PNG o WebP. Elige otra imagen.'
FOTO_MUY_PESADA = 'La imagen pesa más de 5 MB. Elige una más liviana.'
CINCO_MB = 5 * 1024 * 1024
CLAVE = 'Aurora-2026-segura'

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()
    _entorno['media'] = tempfile.mkdtemp(prefix='perfil_pruebas_')


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(_entorno['media'], ignore_errors=True)


def _activo(html):
    return re.findall(r'<section class="tab-pane fade show active"\s+id="pf-([a-z]+)"', html)


def _imagen(formato, **opciones):
    from PIL import Image
    salida = BytesIO()
    Image.new('RGB', (8, 8), (37, 99, 235)).save(salida, formato, **opciones)
    return salida.getvalue()


def _archivos(carpeta):
    return sorted(str(ruta) for ruta in Path(carpeta).rglob('*') if ruta.is_file())


class BasePerfil(TestCase):
    @classmethod
    def setUpTestData(cls):
        from area_geografica.models import Ciudad, Pais, Provincia
        from autenticacion.models import Usuario
        cls.pais = Pais.objects.create(nombre='Ecuador', codigotelefono='593')
        cls.provincia = Provincia.objects.create(pais=cls.pais, nombre='Pichincha')
        cls.ciudad = Ciudad.objects.create(provincia=cls.provincia, nombre='Quito')
        cls.otra_ciudad = Ciudad.objects.create(provincia=cls.provincia, nombre='Cayambe')
        cls.usuario = Usuario(username='valeria_pf', first_name='Valeria', last_name='Paredes', is_staff=True,
                              email='valeria@ejemplo.test', telefono='991234567', ciudad=cls.ciudad,
                              direccion='Av. de Prueba 123')
        cls.usuario.set_password(CLAVE)
        cls.usuario.save()
        cls.ajena = Usuario.objects.create(username='ajena_pf', first_name='Otra', last_name='Persona', is_staff=True)

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.cliente = Client(enforce_csrf_checks=True)
        self.cliente.force_login(self.usuario)

    def ficha(self, cliente=None):
        cliente = cliente or self.cliente
        respuesta = cliente.get(RUTA)
        self.assertEqual(respuesta.status_code, 200)
        return cliente.cookies['csrftoken'].value

    def publicar(self, datos, cliente=None, **extra):
        cliente = cliente or self.cliente
        datos = dict(datos, csrfmiddlewaretoken=self.ficha(cliente))
        respuesta = cliente.post(RUTA, datos, **extra)
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        cuerpo = json.loads(respuesta.content)
        return cuerpo[0] if isinstance(cuerpo, list) else cuerpo

    def sesion_de(self, usuario, dias=7, clave=None):
        from seguridad.models import SessionUser
        clave = clave or ('k%s%s' % (usuario.pk, Session.objects.count())).ljust(32, 'x')
        sesion = Session.objects.create(session_key=clave, session_data='e30:x',
                                        expire_date=timezone.now() + timedelta(days=dias))
        return SessionUser.objects.create(user=usuario, session=sesion, dispositivo='Chrome en Windows',
                                          ip='203.0.113.9', codigounico='abc', areageografica='Quito, Ecuador')

    def push_de(self, usuario, navegador='chrome'):
        from webpush.models import PushInformation, SubscriptionInfo
        sub = SubscriptionInfo.objects.create(browser=navegador, endpoint='https://push.ejemplo.test/%s' % navegador,
                                              auth='a', p256dh='p')
        return PushInformation.objects.create(user=usuario, subscription=sub)


class AccesoTest(BasePerfil):
    def test_sin_iniciar_sesion_redirige_al_ingreso(self):
        respuesta = Client().get(RUTA)
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('login', respuesta['Location'])
        self.assertIn('next=/perfilpanel/', respuesta['Location'])

    def test_post_sin_iniciar_sesion_redirige_y_no_cambia_nada(self):
        respuesta = Client().post(RUTA, {'action': 'changepass', 'clave_actual': CLAVE, 'clave': 'otra-clave-1'})
        self.assertEqual(respuesta.status_code, 302)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(CLAVE))

    def test_post_sin_ficha_csrf_se_rechaza(self):
        for accion in ('changeperfil', 'changepass', 'updatephoto', 'delete_session_user', 'probar_push'):
            respuesta = self.cliente.post(RUTA, {'action': accion, 'clave_actual': CLAVE, 'clave': 'otra-clave-1'})
            self.assertEqual(respuesta.status_code, 403, accion)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(CLAVE))


class PestanasTest(BasePerfil):
    def test_cada_pestana_abre_la_suya_y_solo_una(self):
        for clave in PESTANAS:
            respuesta = self.cliente.get(RUTA, {'pestana': clave})
            self.assertEqual(respuesta.status_code, 200, clave)
            html = respuesta.content.decode()
            self.assertEqual(_activo(html), [clave])
            self.assertEqual(respuesta.context['pestana_activa'], clave)
            self.assertEqual(len(re.findall(r'class="nav-link active" id="pf-tab-%s"' % clave, html)), 1)
            self.assertEqual(html.count('aria-selected="true"'), 1)

    def test_sin_pestana_o_con_una_desconocida_abre_mis_datos(self):
        for parametros in ({}, {'pestana': 'inventada'}, {'pestana': '<script>'}):
            respuesta = self.cliente.get(RUTA, parametros)
            self.assertEqual(_activo(respuesta.content.decode()), ['datos'], parametros)
            self.assertNotIn('<script>"', respuesta.content.decode())

    def test_la_pantalla_conserva_todas_las_funciones(self):
        self.sesion_de(self.usuario)
        self.sesion_de(self.usuario, dias=-3)
        self.push_de(self.usuario)
        html = self.cliente.get(RUTA).content.decode()
        for accion in ('changeperfil', 'changepass', 'updatephoto'):
            self.assertIn('value="%s"' % accion, html)
        for formulario in ('frmPersonInformation', 'frmPass', 'formUpdatePhoto'):
            self.assertRegex(html, r'id="%s"[^>]*>\s*<input type="hidden" name="csrfmiddlewaretoken"' % formulario)
        for nombre in ('first_name', 'last_name', 'fecha_nacimiento', 'telefono', 'pais', 'provincia', 'ciudad',
                       'direccion', 'clave_actual', 'clave', 'foto'):
            self.assertIn('name="%s"' % nombre, html)
        for marca in ('data-pf-cerrar=', 'data-pf-quitar-push=', 'data-pf-quitar-todos', 'data-pf-probar',
                      'data-pf-activar', 'data-bs-target="#modalUpdatePhoto"', 'Ver ingresos vencidos (1)',
                      'Valeria Paredes', '@valeria_pf', '+593 991234567',
                      'Esto es lo que pasará', 'id="email_notificacion"'):
            self.assertIn(marca, html)
        self.assertRegex(html, r'(?i)<dd>Quito, Pichincha, Ecuador</dd>')
        self.assertIn('/static/css/autenticacion/perfil.css?v1.1', html)
        self.assertIn('/static/js/autenticacion/perfil.js?v1.2', html)

    def test_la_cabecera_no_repite_el_resumen_en_celular(self):
        html = self.cliente.get(RUTA).content.decode()
        self.assertRegex(html, r'<div class="col-12 col-xl-7 d-none d-md-block">\s*<dl class="row g-2 mb-0 pf-resumen">')
        self.assertEqual(html.count('pf-resumen'), 1)

    def test_las_marcas_de_dato_necesario_coinciden_con_lo_que_se_exige(self):
        html = self.cliente.get(RUTA).content.decode()
        formulario = html[html.index('id="frmPersonInformation"'):html.index('data-pf-enviar>Guardar cambios')]
        necesarios = ['Nombre', 'Apellidos', 'Fecha de nacimiento', 'País', 'Provincia', 'Ciudad']
        self.assertEqual(re.findall(r'data-pf-necesario="([^"]+)"', formulario), necesarios)
        marcados = re.findall(r'<label class="form-label" for="id_[a-z_]+">([^<]+)<span class="pf-obligatorio" '
                              r'aria-hidden="true">\*</span></label>', formulario)
        self.assertEqual(marcados, necesarios)
        self.assertEqual(re.findall(r'<label class="form-label" for="id_[a-z_]+">([^<]+)</label>', formulario),
                         ['Teléfono', 'Dirección'])
        self.assertNotIn('style=', formulario)

    def test_el_correo_se_lee_como_texto_fijo_y_no_viaja_en_el_formulario(self):
        html = self.cliente.get(RUTA).content.decode()
        formulario = html[html.index('id="frmPersonInformation"'):html.index('data-pf-enviar>Guardar cambios')]
        self.assertIn('<p class="pf-fijo">valeria@ejemplo.test</p>', formulario)
        self.assertNotIn('readonly', formulario)
        self.assertNotIn('name="email"', formulario)

    def test_los_avisos_por_correo_muestran_su_estado_sin_un_control_apagado(self):
        from autenticacion.models import Usuario
        html = self.cliente.get(RUTA, {'pestana': 'preferencias'}).content.decode()
        self.assertIn('<span class="pf-insignia pf-insignia-exito" id="email_notificacion">Activados</span>', html)
        Usuario.objects.filter(pk=self.usuario.pk).update(notificar_por_correo=False)
        html = self.cliente.get(RUTA, {'pestana': 'preferencias'}).content.decode()
        self.assertIn('<span class="pf-insignia" id="email_notificacion">Desactivados</span>', html)
        self.assertNotIn('disabled', html[html.index('id="pf-preferencias"'):html.index('id="pf-actividad"')])

    def test_dispositivos_vigentes_y_vencidos_van_separados(self):
        vigente, vencido = self.sesion_de(self.usuario), self.sesion_de(self.usuario, dias=-3)
        self.sesion_de(self.ajena)
        contexto = self.cliente.get(RUTA, {'pestana': 'seguridad'}).context
        self.assertEqual([s['id'] for s in contexto['dispositivos_vigentes']], [vigente.id])
        self.assertEqual([s['id'] for s in contexto['dispositivos_vencidos']], [vencido.id])
        self.assertEqual(len(contexto['active_sessions']), 2)


class FormulariosTest(BasePerfil):
    def test_guardar_datos_personales(self):
        dato = self.publicar({'action': 'changeperfil', 'first_name': 'valeria andrea', 'last_name': 'paredes',
                              'telefono': '987654321', 'ciudad': self.otra_ciudad.pk,
                              'fecha_nacimiento': '1991-04-12', 'direccion': 'Calle Nueva 45',
                              'email': 'intruso@ejemplo.test'})
        self.assertEqual(dato, {'error': False, 'reload': True})
        self.usuario.refresh_from_db()
        self.assertEqual((self.usuario.first_name, self.usuario.telefono, self.usuario.ciudad_id),
                         ('Valeria Andrea', '987654321', self.otra_ciudad.pk))
        self.assertEqual(str(self.usuario.fecha_nacimiento), '1991-04-12')
        self.assertEqual(self.usuario.email, 'valeria@ejemplo.test')

    def test_guardar_datos_incompletos_devuelve_error_y_no_guarda(self):
        dato = self.publicar({'action': 'changeperfil', 'first_name': 'X', 'last_name': 'Y', 'telefono': '1',
                              'ciudad': '', 'fecha_nacimiento': '', 'direccion': ''})
        self.assertTrue(dato['error'])
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.first_name, 'Valeria')

    def test_cambiar_contrasena_valida_la_actual_y_que_sea_distinta(self):
        dato = self.publicar({'action': 'changepass', 'clave_actual': 'equivocada', 'clave': 'Nueva-clave-2027'})
        self.assertEqual(dato, {'error': True, 'message': 'Contraseña actual incorrecta'})
        dato = self.publicar({'action': 'changepass', 'clave_actual': CLAVE, 'clave': CLAVE})
        self.assertTrue(dato['error'])
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(CLAVE))

    def test_cambiar_contrasena_obliga_a_iniciar_sesion_de_nuevo(self):
        dato = self.publicar({'action': 'changepass', 'clave_actual': CLAVE, 'clave': 'Nueva-clave-2027'})
        self.assertEqual(dato, {'error': False, 'reload': True})
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('Nueva-clave-2027'))
        respuesta = self.cliente.get(RUTA)
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('login', respuesta['Location'])

    def test_cambiar_foto(self):
        with override_settings(MEDIA_ROOT=_entorno['media']):
            dato = self.publicar({'action': 'updatephoto', 'foto': SimpleUploadedFile('retrato.png', PNG, 'image/png')})
            self.assertEqual(dato, {'error': False, 'reload': True})
            self.usuario.refresh_from_db()
            self.assertTrue(self.usuario.foto.name.endswith('.png'))
            self.assertTrue(Path(self.usuario.foto.path).is_file())
            self.assertTrue(Path(self.usuario.foto.path).is_relative_to(_entorno['media']))
            dato = self.publicar({'action': 'updatephoto'})
            self.assertEqual(dato, {'error': True, 'message': 'No se ha seleccionado ninguna imagen'})


class FotoRevisadaEnElServidorTest(BasePerfil):
    def subir(self, nombre, contenido, tipo):
        return self.publicar({'action': 'updatephoto', 'foto': SimpleUploadedFile(nombre, contenido, tipo)})

    def test_acepta_jpeg_png_y_webp_y_guarda_el_archivo_completo(self):
        casos = (('retrato.jpg', _imagen('JPEG'), 'image/jpeg', '.jpg'), ('retrato.png', _imagen('PNG'), 'image/png', '.png'),
                 ('retrato.webp', _imagen('WEBP'), 'image/webp', '.webp'))
        with override_settings(MEDIA_ROOT=_entorno['media']):
            for nombre, contenido, tipo, extension in casos:
                self.assertEqual(self.subir(nombre, contenido, tipo), {'error': False, 'reload': True}, nombre)
                self.usuario.refresh_from_db()
                self.assertTrue(self.usuario.foto.name.endswith(extension), self.usuario.foto.name)
                self.assertEqual(Path(self.usuario.foto.path).read_bytes(), contenido, nombre)

    def test_acepta_la_foto_de_varias_tomas_de_un_celular_como_jpeg(self):
        from PIL import Image
        contenido = _imagen('MPO', save_all=True, append_images=[Image.new('RGB', (8, 8), (220, 38, 38))])
        self.assertEqual(Image.open(BytesIO(contenido)).format, 'MPO')
        with override_settings(MEDIA_ROOT=_entorno['media']):
            self.assertEqual(self.subir('IMG_2041.JPG', contenido, 'image/jpeg'), {'error': False, 'reload': True})
            self.usuario.refresh_from_db()
            self.assertTrue(self.usuario.foto.name.endswith('.jpg'), self.usuario.foto.name)

    def test_rechaza_svg_y_todo_lo_que_no_sea_jpeg_png_o_webp_sin_guardar_nada(self):
        casos = (('dibujo.svg', SVG, 'image/svg+xml'), ('dibujo.png', SVG, 'image/png'), ('retrato.jpg', SVG, 'image/jpeg'),
                 ('pagina.jpg', b'<html><script>alert(1)</script></html>', 'image/jpeg'),
                 ('animacion.gif', _imagen('GIF'), 'image/gif'), ('escaneo.tiff', _imagen('TIFF'), 'image/tiff'),
                 ('mapa.bmp', _imagen('BMP'), 'image/bmp'), ('informe.pdf', b'%PDF-1.4\n%%EOF', 'application/pdf'),
                 ('vacio.png', b'', 'image/png'), ('cortada.png', PNG[:20], 'image/png'))
        with override_settings(MEDIA_ROOT=_entorno['media']):
            antes = _archivos(_entorno['media'])
            for nombre, contenido, tipo in casos:
                self.assertEqual(self.subir(nombre, contenido, tipo), {'error': True, 'message': FOTO_NO_ADMITIDA}, nombre)
            self.usuario.refresh_from_db()
            self.assertFalse(self.usuario.foto)
            self.assertEqual(_archivos(_entorno['media']), antes)

    def test_la_extension_guardada_sale_del_contenido_y_no_del_nombre(self):
        casos = (('retrato.svg', _imagen('PNG'), 'image/svg+xml', '.png'),
                 ('retrato.html', _imagen('PNG') + b'<script>alert(1)</script>', 'text/html', '.png'),
                 ('retrato.png', _imagen('JPEG'), 'image/png', '.jpg'), ('retrato', _imagen('WEBP'), 'application/octet-stream', '.webp'),
                 ('retrato.php.JPG', _imagen('JPEG'), 'image/jpeg', '.jpg'))
        with override_settings(MEDIA_ROOT=_entorno['media']):
            for nombre, contenido, tipo, extension in casos:
                self.assertEqual(self.subir(nombre, contenido, tipo), {'error': False, 'reload': True}, nombre)
                self.usuario.refresh_from_db()
                guardado = Path(self.usuario.foto.path)
                self.assertEqual(guardado.suffix, extension, nombre)
                self.assertNotRegex(guardado.name, r'(?i)\.(svg|html?|php)', nombre)

    def test_rechaza_mas_de_5_mb_y_acepta_hasta_5_mb(self):
        imagen = _imagen('PNG')
        with override_settings(MEDIA_ROOT=_entorno['media']):
            pesada = imagen + bytes(CINCO_MB + 1 - len(imagen))
            self.assertEqual(self.subir('pesada.png', pesada, 'image/png'), {'error': True, 'message': FOTO_MUY_PESADA})
            self.usuario.refresh_from_db()
            self.assertFalse(self.usuario.foto)
            justa = imagen + bytes(CINCO_MB - len(imagen))
            self.assertEqual(len(justa), CINCO_MB)
            self.assertEqual(self.subir('justa.png', justa, 'image/png'), {'error': False, 'reload': True})
            self.usuario.refresh_from_db()
            self.assertEqual(Path(self.usuario.foto.path).stat().st_size, CINCO_MB)

    def test_un_archivo_pesado_que_no_es_imagen_recibe_el_aviso_de_peso(self):
        with override_settings(MEDIA_ROOT=_entorno['media']):
            dato = self.subir('volcado.svg', SVG + bytes(CINCO_MB), 'image/svg+xml')
        self.assertEqual(dato, {'error': True, 'message': FOTO_MUY_PESADA})

    def test_rechaza_la_foto_de_mas_de_4000_px_por_lado_con_un_mensaje_claro(self):
        from PIL import Image
        from autenticacion.view_perfil import FOTO_LADO_MAXIMO

        def png(ancho, alto):
            salida = BytesIO()
            Image.new('L', (ancho, alto), 0).save(salida, 'PNG')
            return salida.getvalue()

        self.assertEqual(FOTO_LADO_MAXIMO, 4000)
        with override_settings(MEDIA_ROOT=_entorno['media']):
            antes = _archivos(_entorno['media'])
            for ancho, alto in ((4001, 10), (10, 4500)):
                dato = self.subir('enorme.png', png(ancho, alto), 'image/png')
                self.assertEqual(dato, {'error': True, 'message': f'La imagen mide {ancho} × {alto} px y el máximo es '
                                                                  f'4000 px por lado. Redúcela o elige otra más pequeña.'})
            self.assertEqual(_archivos(_entorno['media']), antes)
            self.assertEqual(self.subir('justa.png', png(4000, 10), 'image/png'), {'error': False, 'reload': True})

    def test_la_pantalla_dice_lo_mismo_que_revisa_el_servidor(self):
        from autenticacion import view_perfil
        self.assertEqual(view_perfil.FOTO_PESO_MAXIMO, CINCO_MB)
        self.assertEqual((view_perfil.FOTO_NO_ADMITIDA, view_perfil.FOTO_MUY_PESADA), (FOTO_NO_ADMITIDA, FOTO_MUY_PESADA))
        self.assertEqual(sorted(set(view_perfil.FOTO_FORMATOS.values())), ['.jpg', '.png', '.webp'])
        plantilla, guion = PLANTILLA.read_text(encoding='utf-8'), GUION.read_text(encoding='utf-8')
        self.assertIn('accept="image/jpeg,image/png,image/webp"', plantilla)
        self.assertIn('JPG, PNG o WebP de hasta 5 MB', plantilla)
        self.assertNotIn('image/*', plantilla)
        self.assertIn("var PESO_MAXIMO_FOTO = 5 * 1024 * 1024;", guion)
        self.assertIn("var TIPOS_DE_FOTO = ['image/jpeg', 'image/png', 'image/webp'];", guion)
        for mensaje in (FOTO_NO_ADMITIDA, FOTO_MUY_PESADA):
            self.assertIn("'%s'" % mensaje, guion)


class DispositivosYPushTest(BasePerfil):
    def test_cerrar_sesion_en_otro_dispositivo(self):
        from seguridad.models import SessionUser
        otra = self.sesion_de(self.usuario)
        dato = self.publicar({'action': 'delete_session_user', 'id': otra.id})
        self.assertEqual((dato['error'], dato['reload'], dato['logout']), (False, True, False))
        self.assertEqual(dato['message'], 'Se cerró la sesión en ese dispositivo.')
        self.assertFalse(SessionUser.objects.filter(pk=otra.id).exists())
        self.assertFalse(Session.objects.filter(pk=otra.session_id).exists())

    def test_este_dispositivo_sale_por_el_cierre_normal_y_no_por_la_accion(self):
        from seguridad.models import SessionUser
        self.ficha()
        propia = SessionUser.objects.create(user=self.usuario, codigounico='x', dispositivo='Este equipo',
                                            session=Session.objects.get(session_key=self.cliente.session.session_key))
        otra = self.sesion_de(self.usuario)
        html = self.cliente.get(RUTA, {'pestana': 'seguridad'}).content.decode()
        self.assertIn('Este dispositivo', html)
        self.assertRegex(html, r'<a class="btn btn-danger btn-sm" href="/[a-z/]*logout/" data-pf-salir>Cerrar sesión</a>')
        self.assertNotIn('data-pf-cerrar="%s"' % propia.id, html)
        self.assertIn('data-pf-cerrar="%s"' % otra.id, html)

    def test_no_se_puede_cerrar_la_sesion_de_otra_persona(self):
        from seguridad.models import SessionUser
        ajena = self.sesion_de(self.ajena)
        dato = self.publicar({'action': 'delete_session_user', 'id': ajena.id})
        self.assertEqual(dato, {'error': True, 'message': 'No se encontró ese dispositivo.'})
        self.assertTrue(SessionUser.objects.filter(pk=ajena.id).exists())

    def test_quitar_un_dispositivo_push_propio_y_no_el_ajeno(self):
        from webpush.models import PushInformation
        propio, ajeno = self.push_de(self.usuario), self.push_de(self.ajena, 'firefox')
        dato = self.publicar({'action': 'delete_push_subscription', 'id': ajeno.id})
        self.assertEqual(dato, {'error': True, 'message': 'No se encontró ese dispositivo.'})
        dato = self.publicar({'action': 'delete_push_subscription', 'id': propio.id})
        self.assertFalse(dato['error'])
        self.assertEqual(list(PushInformation.objects.values_list('id', flat=True)), [ajeno.id])

    def test_quitar_todos_los_dispositivos_push_solo_borra_los_propios(self):
        from webpush.models import PushInformation
        self.push_de(self.usuario)
        self.push_de(self.usuario, 'safari')
        ajeno = self.push_de(self.ajena, 'firefox')
        dato = self.publicar({'action': 'delete_all_push_subscriptions'})
        self.assertEqual((dato['error'], dato['reload']), (False, True))
        self.assertEqual(list(PushInformation.objects.values_list('id', flat=True)), [ajeno.id])

    def test_enviar_una_prueba_push_solo_al_usuario(self):
        self.push_de(self.usuario)
        with mock.patch('pwa.notificaciones.enviar_push_usuario', return_value=True) as envio:
            dato = self.publicar({'action': 'probar_push', 'titulo': 'Notificación de prueba', 'cuerpo': 'Hola'})
        self.assertFalse(dato['error'])
        self.assertEqual(dato['message'], 'Enviamos la prueba a tus dispositivos.')
        self.assertEqual(envio.call_args.args[0], self.usuario)
        self.assertEqual(envio.call_args.kwargs['head'], 'Notificación de prueba')

    def test_la_prueba_push_sin_dispositivos_no_da_exito_ni_envia(self):
        self.push_de(self.ajena, 'firefox')
        with mock.patch('pwa.notificaciones.enviar_push_usuario', return_value=True) as envio:
            dato = self.publicar({'action': 'probar_push'})
        self.assertTrue(dato['error'])
        self.assertIn('Todavía no hay dispositivos que reciban avisos.', dato['message'])
        envio.assert_not_called()

    def test_la_prueba_push_fallida_dice_el_motivo_sin_detalles_internos(self):
        self.push_de(self.usuario)
        with mock.patch('pwa.notificaciones.enviar_push_usuario', return_value=False):
            dato = self.publicar({'action': 'probar_push'})
        self.assertEqual((dato['error'], dato['message']),
                         (True, 'No se pudo enviar la prueba a tus dispositivos. Vuelve a intentarlo en unos minutos.'))
        with mock.patch('pwa.notificaciones.enviar_push_usuario', side_effect=RuntimeError('clave VAPID interna')), \
                self.assertLogs('autenticacion.view_perfil', 'ERROR'):
            dato = self.publicar({'action': 'probar_push'})
        self.assertTrue(dato['error'])
        self.assertNotIn('VAPID', dato['message'])

    def test_el_guion_muestra_el_mensaje_del_servidor_y_no_dice_suscriptos(self):
        self.assertIn('var mensaje = dato.message || (dato.error', GUION.read_text(encoding='utf-8'))
        for archivo in ('autenticacion/view_perfil.py', 'seguridad/view_webpush_broadcast.py',
                        'templates/seguridad/webpush_broadcast/listado.html'):
            self.assertNotIn('suscriptos', (Path(settings.BASE_DIR) / archivo).read_text(encoding='utf-8'), archivo)


class ReglasDeLaPlantillaTest(SimpleTestCase):
    def test_plantilla_sin_comentarios_estilos_ni_rutas_relativas(self):
        fuente = PLANTILLA.read_text(encoding='utf-8')
        for prohibido in ('<!--', '{#', '{% comment', '<style', ' style="', '{% static', '{% load static',
                          'btn-outline', 'bg-info', 'btn-info', 'btn-success', 'onclick=', '<script>'):
            self.assertNotIn(prohibido, fuente, prohibido)
        self.assertEqual(re.findall(r'(?:href|src)="(?!/static/|\{\{|\{%|#)([^"]+)"', fuente), [])
        self.assertEqual(set(re.findall(r'class="btn (btn-[a-z]+)', fuente)), {'btn-primary', 'btn-light', 'btn-danger'})

    def test_textos_sin_voseo_y_con_el_vocabulario_acordado(self):
        for archivo in (PLANTILLA, GUION):
            fuente = archivo.read_text(encoding='utf-8')
            visible = re.sub(r'<[^>]+>|\{%[^%]*%\}|\{\{[^}]*\}\}', ' ', fuente)
            sin_permitidas = re.sub(r'(?i)(iniciar|cerrar|cerró la|se cerró la) sesión', ' ', visible)
            self.assertNotRegex(sin_permitidas, r'(?i)\bsesi[oó]n(es)?\b', archivo.name)
            self.assertNotRegex(visible, r'(?i)\bcanal(es)?\b', archivo.name)
            self.assertNotRegex(visible, r'(?i)\b(revocá|podés|tenés|querés|hacé|elegí|usá|activá|completá|revisá)\b')

    def test_hoja_y_guion_sin_comentarios_ni_celeste(self):
        hoja, guion = HOJA.read_text(encoding='utf-8'), GUION.read_text(encoding='utf-8')
        self.assertNotIn('/*', hoja)
        self.assertNotIn('!important', hoja)
        for prohibido in ('#00cdff', '--bs-primary', '--fc-accion', '--bs-info', 'backdrop-filter', 'gradient'):
            self.assertNotIn(prohibido, hoja.lower(), prohibido)
        self.assertNotIn('/*', guion)
        self.assertEqual(re.findall(r'^\s*//', guion, re.M), [])
        self.assertNotIn('innerHTML = \'<', guion)

    def test_el_guion_no_usa_el_envio_generico_que_secuestra_el_selector_de_perfil(self):
        fuente = PLANTILLA.read_text(encoding='utf-8')
        self.assertNotIn('/static/js/forms.js', fuente)
        self.assertNotIn('feather', fuente)

    def test_cerrar_sesion_en_este_dispositivo_pregunta_antes(self):
        guion = GUION.read_text(encoding='utf-8')
        self.assertIn("raiz.querySelectorAll('[data-pf-salir]')", guion)
        self.assertRegex(guion, r"evento\.preventDefault\(\);\s+confirmar\('¿Cerrar sesión en este dispositivo\?'")

    def test_la_prueba_push_no_culpa_a_la_falta_de_dispositivos_cuando_si_los_hay(self):
        guion = GUION.read_text(encoding='utf-8')
        self.assertNotIn('No se envió la prueba: activa primero', guion)
        self.assertIn("if (!raiz.querySelector('[data-pf-quitar-push]')) {", guion)
        self.assertIn('No se pudo enviar la prueba a tus dispositivos.', guion)

    def test_en_celular_las_filas_no_sangran_el_boton_y_el_foco_no_es_celeste(self):
        hoja = HOJA.read_text(encoding='utf-8')
        celular = hoja[hoja.index('@media (max-width: 575.98px)'):hoja.index('@media (max-width: 359.98px)')]
        self.assertIn('.pf-fila-cuerpo {\n        flex: 1 1 calc(100% - 48px);', celular)
        self.assertNotIn('margin-left', celular)
        self.assertIn('.pf .form-control:not(.is-invalid):focus,\n.pf .form-select:not(.is-invalid):focus {\n'
                      '    border-color: var(--pf-acento);', hoja)
        self.assertNotIn('pf-interruptor', hoja)
        self.assertNotIn('[readonly]', hoja)


class ChequeosDelSistemaTest(SimpleTestCase):
    def test_django_no_reporta_errores(self):
        from django.core.checks import ERROR, run_checks
        self.assertEqual([mensaje.id for mensaje in run_checks() if mensaje.level >= ERROR], [])
