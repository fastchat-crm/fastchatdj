"""Pruebas del botón Editar en las tarjetas del tablero del planificador (antes, la lista de Piezas): sale solo cuando la
pieza se puede editar y el usuario puede tocarla; el modal abierto desde el tablero y la vuelta al tablero (vista y
filtros) tras guardar.
Base SQLite en memoria y nunca red real:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_lista
"""
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
from urllib.parse import urlencode

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, PerfilSesionWhatsApp,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
URL = '/publicaciones/planificador/'
MEDIOS = tempfile.mkdtemp(prefix='planificador_lista_pruebas_')
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def boton_editar(pk):
    return f'editar={pk}" data-pl-modal="editar" data-pl-pieza="{pk}"'


@override_settings(MEDIA_ROOT=MEDIOS)
class ListaPiezasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.asesor = Usuario.objects.create(username='asesor', email='asesor@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram')
        cls.fb = cls.sesion('Café Aurora', 'messenger')
        PerfilSesionWhatsApp.objects.create(sesion=cls.ig, usuario=cls.asesor, rol='asesor')
        PerfilSesionWhatsApp.objects.create(sesion=cls.fb, usuario=cls.asesor, rol='asesor')
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        for usuario in (cls.dueno, cls.asesor):
            usuario.groups.add(grupo)

    @classmethod
    def sesion(cls, nombre, proveedor):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=cls.dueno,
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

    def pieza(self, titulo, estado='borrador', destino='pendiente', creador=None, error_codigo='', intentos=0):
        pieza = PublicacionProgramada.objects.create(titulo=titulo, texto='Brunch de sábado', tipo='publicacion',
                                                     programada_para=datetime.now() + timedelta(hours=3),
                                                     usuario_creacion=creador or self.dueno)
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.fb, red='facebook', estado=destino,
                                          error_codigo=error_codigo, intentos=intentos)
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, datetime.now() - timedelta(days=1)
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        return pieza

    def entrar(self, usuario):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente

    def lista(self, cliente, **filtros):
        respuesta = cliente.get(URL, {'pestana': 'tablero', **filtros})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.content.decode()

    def test_editar_sale_en_borrador_programada_y_error_pero_no_en_publicada_ni_publicando(self):
        borrador = self.pieza('Borrador de brunch')
        programada = self.pieza('Programada de brunch', 'programada')
        error = self.pieza('Con error de brunch', 'error', 'error', error_codigo='formato')
        publicada = self.pieza('Publicada de brunch', 'publicada', 'publicada')
        publicando = self.pieza('Publicando de brunch', 'publicando', 'publicando')
        cliente = self.entrar(self.dueno)
        html = ''.join(self.lista(cliente, estado=e) for e in ('revisar', 'programada', 'arreglar', 'publicada', 'publicando'))
        for pieza in (borrador, programada, error):
            self.assertIn(boton_editar(pieza.pk), html, pieza.titulo)
        for pieza in (publicada, publicando):
            self.assertNotIn(boton_editar(pieza.pk), html, pieza.titulo)
            self.assertIn(f'&amp;pieza={pieza.pk}#pl-detalle"', html)
        self.assertRegex(html, r'class="dropdown-item" href="[^"]*' + re.escape(boton_editar(borrador.pk)))

    def test_editar_no_sale_para_quien_no_puede_tocar_la_pieza(self):
        ajena = self.pieza('Borrador del dueño')
        propia = self.pieza('Borrador del asesor', creador=self.asesor)
        programada = self.pieza('Programada del dueño', 'programada')
        html = self.lista(self.entrar(self.asesor))
        self.assertIn(boton_editar(propia.pk), html)
        self.assertNotIn(boton_editar(ajena.pk), html)
        self.assertNotIn(boton_editar(programada.pk), html)
        self.assertIn('Borrador del dueño', html)

    def test_editar_abre_el_modal_con_el_formulario_que_vuelve_al_tablero(self):
        pieza = self.pieza('Brunch de sábado')
        cliente = self.entrar(self.dueno)
        filtros = {'estado': 'revisar', 'q': 'Brunch'}
        html = self.lista(cliente, **filtros)
        consulta = urlencode({'pestana': 'tablero', **filtros})
        enlace = f'href="?{consulta.replace("&", "&amp;")}&amp;{boton_editar(pieza.pk)}'
        self.assertIn(enlace, html)
        respuesta = cliente.get(f'{URL}?{consulta}&editar={pieza.pk}')
        self.assertEqual(respuesta.status_code, 200)
        pagina, modal = respuesta.content.decode().split('id="pl-modal-pieza"')
        self.assertIn('data-pl-abierto="1"', modal[:800])
        self.assertIn(f'data-pl-pieza="{pieza.pk}"', modal[:800])
        self.assertIn('value="guardar"', modal)
        self.assertIn(f'action="{URL}?{consulta.replace("&", "&amp;")}"', modal)
        self.assertIn('id="pl-tablero"', pagina)
        self.assertNotIn('id="pl-detalle"', pagina)
        self.assertNotIn('value="guardar"', cliente.get(URL, {'pestana': 'tablero', 'pieza': pieza.pk}).content.decode())

    def datos(self, pieza, **extra):
        datos = {'action': 'guardar', 'pieza': pieza.pk, 'titulo': 'Brunch de domingo', 'texto': 'Reserva tu mesa',
                 'tipo': 'publicacion', 'cuentas': [self.fb.pk],
                 'programada_para': (datetime.now() + timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')}
        datos.update(extra)
        return datos

    def test_al_guardar_desde_el_tablero_vuelve_al_tablero_con_sus_filtros(self):
        pieza = self.pieza('Brunch de sábado', 'programada')
        cliente = self.entrar(self.dueno)
        consulta = urlencode({'pestana': 'tablero', 'estado': 'programada', 'red': 'facebook', 'tipo': 'publicacion', 'q': 'Brunch'})
        respuesta = cliente.post(f'{URL}?{consulta}', self.datos(pieza))
        self.assertEqual(respuesta.status_code, 302)
        vuelta = urlencode({'pestana': 'tablero', 'estado': 'revisar', 'red': 'facebook', 'tipo': 'publicacion', 'q': 'Brunch'})
        self.assertEqual(respuesta['Location'], f'{URL}?{vuelta}&pieza={pieza.pk}')
        guardada = PublicacionProgramada.objects.get(pk=pieza.pk)
        self.assertEqual((guardada.titulo, guardada.estado), ('Brunch de domingo', 'borrador'))
        siguiente = cliente.get(respuesta['Location']).content.decode()
        self.assertIn('id="pl-tablero"', siguiente)
        self.assertIn('Pieza guardada como borrador', siguiente)
        con_detalle = cliente.post(f'{URL}?pestana=tablero&red=facebook&pieza={pieza.pk}', self.datos(pieza, titulo='Otra vez'))
        self.assertEqual(con_detalle['Location'], f'{URL}?pestana=tablero&estado=revisar&red=facebook&pieza={pieza.pk}')

    def test_desde_el_calendario_sigue_volviendo_al_calendario(self):
        pieza = self.pieza('Brunch de sábado')
        respuesta = self.entrar(self.dueno).post(URL, self.datos(pieza))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], f'{URL}?pieza={pieza.pk}')
        self.assertIn('id="pl-plan"', self.entrar(self.dueno).get(respuesta['Location']).content.decode())
        aprobar = self.entrar(self.dueno).post(URL, {'action': 'aprobar', 'pieza': pieza.pk, 'pestana': 'plan'})
        self.assertEqual(aprobar['Location'], f'{URL}?pestana=plan&pieza={pieza.pk}')

    def test_si_no_se_guarda_el_modal_sigue_en_el_tablero(self):
        pieza = self.pieza('Brunch de sábado')
        consulta = urlencode({'pestana': 'tablero', 'estado': 'revisar'})
        respuesta = self.entrar(self.dueno).post(f'{URL}?{consulta}', self.datos(pieza, titulo=''))
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn(f'data-pl-volver="?{consulta.replace("&", "&amp;")}"', html)
        self.assertIn(f'action="{URL}?{consulta.replace("&", "&amp;")}"', html)
        self.assertEqual(PublicacionProgramada.objects.get(pk=pieza.pk).titulo, 'Brunch de sábado')

    def test_motivo_corto_en_la_tarjeta_con_error(self):
        self.pieza('Cenas de empresa', 'error', 'error', error_codigo='formato')
        html = self.lista(self.entrar(self.dueno), estado='error')
        self.assertRegex(html, r'<ul class="pl-pieza-fallos"[^>]*>\s*<li id="pl-fallo-\d+">\s*<span class="pl-fallo-texto"><strong><i [^>]*></i>[^<]*:</strong> Formato rechazado')

    def test_estilos_compactos_y_sin_prohibidos(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])
        rutas = [os.path.join(RAIZ, r) for r in ('templates/whatsapp/planificador/planificador.html',
                                                  'static/css/whatsapp/planificador.css', 'static/js/whatsapp/planificador.js')]
        textos = [open(ruta, encoding='utf-8').read() for ruta in rutas]
        for ruta, texto in zip(rutas, textos):
            for prohibido in ('btn-outline', '<style', '{#', '<!--', '/*', '00cdff', 'bg-info', 'btn-info', '--bs-primary'):
                self.assertNotIn(prohibido, texto, f'{prohibido} en {ruta}')
        plantilla, css, _ = textos
        self.assertRegex(plantilla, r'planificador\.css\?v\d+\.\d+')
        self.assertRegex(plantilla, r'planificador\.js\?v\d+\.\d+')
        compacto = css.split('@media (min-width: 992px) {\n    .pl-filtros {')[1].split('\n}\n')[0]
        self.assertIn('min-height: 38px;', compacto)
        self.assertIn('font-size: .9375rem;', compacto)
        for viejo in ('pl-tabla-piezas', 'pl-franja', 'pl-alerta'):
            self.assertNotIn(viejo, plantilla + css)
        from core.funciones import RUTAS_SIN_BOTONES_FC
        self.assertIn(URL, RUTAS_SIN_BOTONES_FC)
