"""Pruebas del detalle del tablero del planificador en un modal ancho (`?pestana=tablero&pieza=<id>` lo abre) y de las
imágenes en Fancybox: el modal se pinta solo para quien ve la pieza, quien no la ve recibe lo mismo que antes, las
acciones conservan sus URL, su CSRF y sus confirmaciones, el carrusel se agrupa en una galería y la historia conserva
su proporción. Base SQLite en memoria y nunca red real:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_ver_modal
"""
import io
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.test import Client, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, MedioPublicacion,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
URL = '/publicaciones/planificador/'
MEDIOS = tempfile.mkdtemp(prefix='planificador_ver_modal_')
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def imagen_bytes(ancho, alto):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (120, 60, 30)).save(salida, 'JPEG')
    return salida.getvalue()


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


@override_settings(MEDIA_ROOT=MEDIOS)
class VerModalTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram', cls.dueno)
        cls.fb = cls.sesion('Café Aurora', 'messenger', cls.dueno)
        cls.otra = cls.sesion('Otra marca', 'instagram', cls.ajeno)
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        for usuario in (cls.dueno, cls.ajeno):
            usuario.groups.add(grupo)

    @classmethod
    def sesion(cls, nombre, proveedor, usuario):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=usuario,
                                               session_id=f'{proveedor}-{nombre}')
        if proveedor == 'instagram':
            ConfigInstagram.objects.create(sesion=sesion, ig_user_id=f'1784{sesion.pk}', page_id='p', access_token='ficticio',
                                           webhook_verify_token='v')
        else:
            ConfigMessenger.objects.create(sesion=sesion, page_id=f'10{sesion.pk}', access_token='ficticio',
                                           webhook_verify_token='v')
        return sesion

    def setUp(self):
        cache.clear()

    def pieza(self, titulo, sesiones=None, tipo='publicacion', imagen=None, medios=(), creador=None, estado='borrador'):
        pieza = PublicacionProgramada(titulo=titulo, texto=f'Texto de {titulo}', tipo=tipo,
                                      programada_para=datetime.now() + timedelta(hours=3),
                                      usuario_creacion=creador or self.dueno)
        if imagen:
            pieza.imagen.save('imagen.jpg', ContentFile(imagen_bytes(*imagen)), save=False)
        pieza.save()
        for orden, medidas in enumerate(medios):
            medio = MedioPublicacion(publicacion=pieza, orden=orden, usuario_creacion=creador or self.dueno)
            medio.imagen.save('imagen.jpg', ContentFile(imagen_bytes(*medidas)), save=False)
            medio.save()
        for sesion in sesiones or (self.fb,):
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red=planificador.PROVEEDOR_RED[sesion.proveedor])
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, datetime.now() - timedelta(days=1)
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        return pieza

    def entrar(self, usuario=None, csrf=False):
        cliente = Client(enforce_csrf_checks=csrf)
        cliente.force_login(usuario or self.dueno)
        return cliente

    def tablero(self, usuario=None, **consulta):
        respuesta = self.entrar(usuario).get(URL, {'pestana': 'tablero', **consulta})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.content.decode()

    def modal(self, html):
        self.assertEqual(html.count('id="pl-modal-ver"'), 1)
        return html.split('id="pl-modal-ver"')[1]

    def test_el_dueno_ve_el_detalle_en_un_modal_ancho_que_abre_la_url(self):
        pieza = self.pieza('Brunch de sábado', imagen=(1080, 1350))
        html = self.tablero(pieza=pieza.pk)
        modal = self.modal(html)
        self.assertIn(f'data-pl-abierto="1" data-pl-pieza="{pieza.pk}"', modal[:400])
        self.assertIn('tabindex="-1" aria-labelledby="pl-panel-titulo" aria-hidden="true"', modal[:400])
        for marca in ('modal-dialog modal-xl modal-dialog-centered modal-dialog-scrollable modal-fullscreen-sm-down',
                      f'class="modal-content pl-panel pl-ver" id="pl-detalle" data-pl-pieza="{pieza.pk}"',
                      'class="modal-title h5 mb-1" id="pl-panel-titulo">Brunch de sábado</h2>',
                      'class="btn-close pl-cerrar" data-bs-dismiss="modal" aria-label="Cerrar"',
                      'class="col-12 col-lg-5"', 'class="col-12 col-lg-7 pl-ver-detalle"', 'Redes y cuentas'):
            self.assertIn(marca, modal, marca)
        self.assertNotIn('col-xl-4 order-xl-2', html)
        self.assertNotIn('pl-con-detalle', html)
        self.assertNotIn('<aside class="card pl-tarjeta pl-panel"', html)
        self.assertEqual(html.count('id="pl-detalle"'), 1)
        self.assertIn(f'href="?pestana=tablero&amp;pieza={pieza.pk}#pl-detalle"', html.split('id="pl-modal-ver"')[0])
        self.assertLess(modal.index('pl-ver-medios'), modal.index('value="aprobar"'))

    def test_sin_pieza_el_modal_queda_vacio_y_cerrado(self):
        self.pieza('Brunch de sábado')
        modal = self.modal(self.tablero())
        self.assertNotIn('data-pl-abierto', modal[:400])
        self.assertNotIn('pl-ver', modal.split('modal-dialog')[1].split('</div>')[0])
        self.assertNotIn('id="pl-detalle"', modal)

    def test_quien_no_ve_la_pieza_recibe_lo_mismo_que_antes(self):
        ajena = self.pieza('Pieza de otra marca', sesiones=(self.otra,), creador=self.ajeno)
        html = self.tablero(pieza=ajena.pk)
        self.assertNotIn('Pieza de otra marca', html)
        self.assertNotIn('id="pl-detalle"', html)
        self.assertNotIn('data-pl-abierto="1" data-pl-pieza', self.modal(html)[:400])
        respuesta = self.entrar().post(f'{URL}?pestana=tablero&pieza={ajena.pk}',
                                       {'action': 'aprobar', 'pieza': ajena.pk, 'pestana': 'tablero'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], URL)
        self.assertEqual(PublicacionProgramada.objects.get(pk=ajena.pk).estado, 'borrador')
        self.assertNotIn('Brunch', self.tablero(self.ajeno, pieza=self.pieza('Brunch propio').pk))

    def test_acciones_con_las_mismas_url_csrf_y_confirmaciones(self):
        pieza = self.pieza('Brunch de sábado')
        cliente = self.entrar(csrf=True)
        modal = self.modal(cliente.get(URL, {'pestana': 'tablero', 'pieza': pieza.pk}).content.decode())
        accion = f'action="{URL}?pestana=tablero&amp;pieza={pieza.pk}"'
        todos = re.findall(r'<form method="post" ' + re.escape(accion) + r'[^>]*>(.*?)</form>', modal, re.S)
        self.assertEqual(sum('value="cambiar_hora"' in f for f in todos), 1)
        formularios = [f for f in todos if 'value="cambiar_hora"' not in f]
        self.assertEqual(len(formularios), 2)
        for formulario in formularios:
            self.assertIn('name="csrfmiddlewaretoken"', formulario)
            self.assertIn(f'<input type="hidden" name="pieza" value="{pieza.pk}">', formulario)
            self.assertIn('<input type="hidden" name="pestana" value="tablero">', formulario)
        self.assertIn('value="aprobar"', formularios[0])
        self.assertIn('value="descartar"', formularios[1])
        self.assertIn(f'{accion} data-pl-confirmar="¿Descartar la pieza «Brunch de sábado»? No se publicará."', modal)
        self.assertIn(f'href="?pestana=tablero&amp;pieza={pieza.pk}&amp;editar={pieza.pk}" data-pl-modal="editar"', modal)
        self.assertIn(f'href="?pestana=tablero&amp;pieza={pieza.pk}&amp;editar={pieza.pk}&amp;ia=1" data-pl-modal="editar"', modal)
        self.assertEqual(cliente.post(f'{URL}?pestana=tablero&pieza={pieza.pk}',
                                      {'action': 'aprobar', 'pieza': pieza.pk, 'pestana': 'tablero'}).status_code, 403)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', formularios[0]).group(1)
        respuesta = cliente.post(f'{URL}?pestana=tablero&pieza={pieza.pk}',
                                 {'action': 'aprobar', 'pieza': pieza.pk, 'pestana': 'tablero', 'csrfmiddlewaretoken': token})
        self.assertEqual(respuesta['Location'], f'{URL}?pestana=tablero&pieza={pieza.pk}')
        self.assertEqual(PublicacionProgramada.objects.get(pk=pieza.pk).estado, 'programada')

    def test_lo_marcado_bloquea_aprobar_dentro_del_modal(self):
        pieza = self.pieza('Sin imagen para Instagram', sesiones=(self.ig,))
        modal = self.modal(self.tablero(pieza=pieza.pk))
        self.assertRegex(modal, r'<button type="submit" class="btn pl-btn btn-primary" disabled><i class="fa fa-check')
        self.assertIn('Corrige lo marcado en la revisión para poder aprobarla.', modal)
        self.assertIn('Revisión antes de publicar', modal)

    def test_carrusel_en_una_galeria_de_fancybox(self):
        pieza = self.pieza('Carrusel de temporada', sesiones=(self.ig,), tipo='carrusel', medios=((1080, 1350),) * 3)
        modal = self.modal(self.tablero(pieza=pieza.pk))
        enlaces = re.findall(r'<a class="pl-ampliar" href="(/media/[^"]+)" data-fancybox="pl-medios-%d" '
                             r'aria-label="Ampliar la imagen (\d) de 3">' % pieza.pk, modal)
        self.assertEqual([n for _u, n in enlaces], ['1', '2', '3'])
        self.assertEqual(modal.count('class="carousel-item'), 3)
        self.assertNotIn('data-caption', modal)

    def test_historia_en_fancybox_con_su_proporcion(self):
        pieza = self.pieza('Historia de temporada', tipo='historia', imagen=(1080, 1920))
        modal = self.modal(self.tablero(pieza=pieza.pk))
        self.assertIn('class="pl-ampliar pl-ampliar-historia" href="/media/', modal)
        self.assertIn(f'data-fancybox="pl-medios-{pieza.pk}" aria-label="Ampliar la imagen de Historia de temporada">'
                      '<img class="pl-imagen pl-imagen-historia"', modal)

    def test_el_calendario_abre_el_detalle_en_la_ventana(self):
        pieza = self.pieza('Brunch de sábado', imagen=(1080, 1350))
        html = self.entrar().get(URL, {'pestana': 'plan', 'pieza': pieza.pk}).content.decode()
        self.assertIn('id="pl-modal-ver"', html)
        self.assertIn(f'data-pl-abierto="1" data-pl-pieza="{pieza.pk}"', html)
        self.assertIn(f'data-fancybox="pl-medios-{pieza.pk}"', html)
        self.assertNotIn('<aside class="card pl-tarjeta pl-panel" aria-labelledby="pl-panel-titulo">', html)
        sin_pieza = self.entrar().get(URL, {'pestana': 'plan'}).content.decode()
        self.assertNotIn('id="pl-modal-ver"', sin_pieza)

    def test_plantillas_estilos_y_js(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])
        rutas = ['templates/whatsapp/planificador/_panel.html', 'templates/whatsapp/planificador/_medios.html',
                 'templates/whatsapp/planificador/planificador.html', 'static/css/whatsapp/planificador.css',
                 'static/js/whatsapp/planificador.js']
        for ruta in rutas:
            texto = leer(ruta)
            for prohibido in ('btn-outline', '<style', '{#', '<!--', '/*', '00cdff', 'bg-info', 'btn-info', '--bs-primary',
                              '{% static', 'innerHTML', 'sesión'):
                self.assertNotIn(prohibido, texto, f'{prohibido} en {ruta}')
            self.assertIsNone(re.search(r'(^|\s)//', texto), ruta)
            self.assertIsNone(re.search(r'\b(vos|podés|tenés|elegí|subí|cerrá|tocá)\b', texto), ruta)
        plantilla, js = leer(rutas[2]), leer(rutas[4])
        self.assertRegex(plantilla, r'/static/css/whatsapp/planificador\.css\?v\d+\.\d+')
        self.assertRegex(plantilla, r'/static/js/whatsapp/planificador\.js\?v\d+\.\d+')
        self.assertIn("Fancybox.bind('#pl-modal-ver [data-fancybox^=\"pl-medios-\"]', opciones(modal))", js)
        self.assertIn("evento.stopPropagation()", js)
        self.assertIn("'#pl-tablero a[href$=\"#pl-detalle\"]'", js)
        self.assertIn("'hidden.bs.modal', alCerrar", js)
        self.assertIn("Fancybox.bind('.pl-panel:not(.pl-ver) [data-fancybox^=\"pl-medios-\"]', opciones(null))", js)
        self.assertIn("marcar('');", js)
        base = leer('templates/base.html')
        self.assertIn('/static/fancyboxv4/fancybox.umd.js', base)
        self.assertLess(base.index('/static/fancyboxv4/fancybox.umd.js'), base.index('{% block jscript %}'))

    def test_la_confirmacion_de_descartar_vive_dentro_del_modal_y_esc_no_lo_cierra_debajo(self):
        js = leer('static/js/whatsapp/planificador.js')
        confirmar = js[:js.index('})();')]
        self.assertIn("target: formulario.closest('.modal') || 'body',", confirmar)
        self.assertLess(confirmar.index('target:'), confirmar.index('titleText: formulario.dataset.plConfirmar'))
        ver = js[js.index("var modal = document.getElementById('pl-modal-ver');"):]
        guardia = ver.index("modal.addEventListener('hide.bs.modal', function (evento) {")
        self.assertIn("if (modal.querySelector('.swal2-container')) {\n            evento.preventDefault();",
                      ver[guardia:guardia + 200])
        self.assertNotIn('Swal.isVisible', js)
        pieza = self.pieza('Brunch de sábado')
        modal = self.modal(self.tablero(pieza=pieza.pk))
        self.assertIn('class="row gx-3 gx-lg-4 gy-4"', modal)
        self.assertIn('data-pl-confirmar="¿Descartar la pieza «Brunch de sábado»? No se publicará."', modal)

    def test_la_documentacion_describe_el_modal(self):
        doc = leer('.ai/docs/planificador_contenido.md')
        for marca in ('#pl-modal-ver', '_medios.html', 'Fancybox', 'pl-medios-<id>', 'pl:volver', 'panel lateral',
                      '?pestana=tablero&pieza=<id>', 'Sin JavaScript'):
            self.assertIn(marca, doc, marca)
