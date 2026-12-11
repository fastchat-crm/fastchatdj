"""Pruebas de los calendarios: la semana del Planificador igual a la maqueta del landing (tarjetas por estado y red,
"Borrador IA", franja de la IA solo con borradores de la IA, día vacío con "+", mes con las mismas tarjetas) y el
Calendario de publicaciones (`/publicaciones/calendario/`): colector + historias + Planificador sin duplicar, filtros,
aislamiento entre clientes, consultas fijas y nunca una llamada a las redes. Base SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_calendarios
"""
import os
import re
import shutil
import tempfile
from datetime import date, datetime, time, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase, override_settings  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import calendario_publicaciones as datos  # noqa: E402
from whatsapp import calendario_semana, planificador  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, HistoriaSocial,  # noqa: E402
                             MetricaPublicacionDia, PublicacionProgramada, SesionWhatsApp)

_entorno = {}
URL_PLAN = '/publicaciones/planificador/'
URL_CAL = '/publicaciones/calendario/'
MEDIOS = tempfile.mkdtemp(prefix='calendarios_pruebas_')


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def sin_red():
    return mock.patch('requests.sessions.Session.request', side_effect=AssertionError('llamó a la red'))


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        cls.dueno = Usuario.objects.create(username='aurora', email='aurora@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram', cls.dueno)
        cls.fb = cls.sesion('Café Aurora', 'messenger', cls.dueno)
        cls.tt = cls.sesion('Café Aurora TikTok', 'tiktok', cls.dueno)
        cls.otra = cls.sesion('Otra marca', 'instagram', cls.ajeno)
        grupo = Group.objects.create(name='Marketing')
        modulos = GroupModulo.objects.get_or_create(group=grupo)[0].modulos
        for url, nombre in (('/publicaciones/', 'Publicaciones'), ('/instagram/comentarios/', 'Comentarios IG'),
                            ('/instagram/publicaciones/', 'IG'), ('/facebook/publicaciones/', 'FB'),
                            ('/tiktok/publicaciones/', 'TikTok')):
            modulos.add(Modulo.objects.create(url=url, nombre=nombre))
        for usuario in (cls.dueno, cls.ajeno):
            usuario.groups.add(grupo)

    @classmethod
    def sesion(cls, nombre, proveedor, usuario):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=usuario,
                                               session_id=f'{proveedor}-{nombre}')
        if proveedor == 'instagram':
            ConfigInstagram.objects.create(sesion=sesion, ig_user_id=f'1784{sesion.pk}', page_id='p', access_token='ficticio',
                                           webhook_verify_token='v')
        elif proveedor == 'messenger':
            ConfigMessenger.objects.create(sesion=sesion, page_id=f'10{sesion.pk}', access_token='ficticio',
                                           webhook_verify_token='v')
        return sesion

    def setUp(self):
        cache.clear()

    def entrar(self, usuario=None):
        cliente = Client()
        cliente.force_login(usuario or self.dueno)
        return cliente


@override_settings(MEDIA_ROOT=MEDIOS)
class SemanaPlanificadorTest(Base):
    def setUp(self):
        super().setUp()
        hoy = date.today()
        self.lunes = hoy - timedelta(days=hoy.weekday()) + timedelta(days=7)

    def pieza(self, titulo, dia, hora, estado='borrador', sesiones=None, ia=False, destino=None, error_codigo='',
              usuario=None):
        pieza = PublicacionProgramada.objects.create(
            titulo=titulo, texto=f'Texto de {titulo}', programada_para=datetime.combine(self.lunes + timedelta(days=dia), hora),
            usuario_creacion=usuario or self.dueno, generado_con_ia=ia)
        for sesion in sesiones or (self.ig,):
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red=planificador.PROVEEDOR_RED[sesion.proveedor],
                                              estado=destino or 'pendiente', error_codigo=error_codigo)
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, datetime.now()
            pieza.save()
        return pieza

    def semana(self, usuario=None, **consulta):
        respuesta = self.entrar(usuario).get(URL_PLAN, {'pestana': 'plan', 'semana': f'{self.lunes:%Y-%m-%d}', **consulta})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def test_semana_es_la_vista_por_defecto_y_se_parece_a_la_maqueta(self):
        self.pieza('Menú de la semana en carrusel', 0, time(8, 0), 'programada', sesiones=(self.ig, self.fb))
        self.pieza('Coffee breaks para empresas', 1, time(17, 0))
        self.pieza('Así se prepara el cold brew', 1, time(12, 30), 'programada')
        self.pieza('Brunch de domingo', 3, time(18, 0), ia=True)
        self.pieza('Promo fallida', 4, time(7, 30), 'error', destino='error', error_codigo='permiso')
        respuesta = self.semana()
        self.assertEqual(respuesta.context['vista'], 'semana')
        html = respuesta.content.decode()
        self.assertIn('class="cs-semana"', html)
        self.assertEqual(len(re.findall(r'class="cs-dia[" ]', html)), 7)
        self.assertIn(f'Planificador · {calendario_semana.titulo_semana(self.lunes)}', html)
        for texto in ('Programada', 'Por aprobar', 'Borrador IA', 'Con error', 'fab fa-instagram', 'fab fa-facebook-f',
                      'cs-post-ia', 'cs-post-ok', 'cs-post-aviso', 'Generar con IA', 'href="/publicaciones/generar-con-ia/"', 'Ver lo publicado',
                      'class="cs-mono cs-post-hora">08:00<'):
            self.assertIn(texto, html, texto)
        martes = respuesta.context['cal'].dias[1]
        self.assertEqual([t.titulo for t in martes.tarjetas], ['Así se prepara el cold brew', 'Coffee breaks para empresas'])
        self.assertTrue(respuesta.context['cal'].dias[5].fin_de_semana)
        self.assertNotIn('pl-calendario', html)
        sin_vista = self.entrar().get(URL_PLAN, {'pestana': 'plan'})
        self.assertEqual(sin_vista.context['vista'], 'semana')

    def test_franja_de_la_ia_solo_con_borradores_de_la_ia(self):
        self.pieza('Normal', 2, time(10, 0))
        self.assertNotIn('Revisar borradores', self.semana().content.decode())
        self.pieza('Idea uno', 3, time(9, 0), ia=True)
        self.pieza('Idea dos', 3, time(11, 0), ia=True)
        self.pieza('Idea aprobada', 3, time(12, 0), 'programada', ia=True)
        html = self.semana().content.decode()
        self.assertIn('La IA propone 2 publicaciones para el jueves.', html)
        self.assertIn('nada se publica sin aprobación', html)
        self.assertIn(f'href="{URL_PLAN}?pestana=tablero&amp;estado=revisar">Revisar borradores', html)

    def test_semana_vacia_con_mas_y_sugerir(self):
        respuesta = self.semana()
        html = respuesta.content.decode()
        self.assertEqual(html.count('cs-dia-vacio'), 7)
        self.assertIn('Sin piezas', html)
        self.assertIn(f'nueva=1&amp;fecha={self.lunes:%Y-%m-%d}" data-pl-modal="nueva"', html)
        self.assertIn(f'href="/publicaciones/generar-con-ia/?dia={self.lunes:%Y-%m-%d}"', html)
        self.assertIn('Sugerir con IA', html)
        self.assertNotIn('Revisar borradores', html)
        pasada = self.entrar().get(URL_PLAN, {'pestana': 'plan', 'semana': f'{self.lunes - timedelta(days=21):%Y-%m-%d}'})
        self.assertNotIn('nueva=1&amp;fecha=', pasada.content.decode())

    def test_nueva_pieza_con_la_fecha_del_dia(self):
        dia = self.lunes + timedelta(days=2)
        respuesta = self.entrar().get(URL_PLAN, {'pestana': 'plan', 'nueva': '1', 'fecha': f'{dia:%Y-%m-%d}'})
        self.assertTrue(respuesta.context['valor_fecha'].startswith(f'{dia:%Y-%m-%d}T10:00'))
        ayer = date.today() - timedelta(days=1)
        respuesta = self.entrar().get(URL_PLAN, {'pestana': 'plan', 'nueva': '1', 'fecha': f'{ayer:%Y-%m-%d}'})
        self.assertFalse(respuesta.context['valor_fecha'].startswith(f'{ayer:%Y-%m-%d}'))

    def test_clic_abre_el_detalle_en_la_ventana(self):
        pieza = self.pieza('Detalle', 2, time(10, 0))
        html = self.semana().content.decode()
        self.assertIn(f'&amp;pieza={pieza.pk}"', html)
        detalle = self.semana(pieza=pieza.pk).content.decode()
        self.assertIn('id="pl-modal-ver"', detalle)
        self.assertIn('data-pl-abierto="1"', detalle)

    def test_mes_con_las_mismas_tarjetas(self):
        self.pieza('En el mes', 2, time(10, 0), 'programada')
        respuesta = self.entrar().get(URL_PLAN, {'pestana': 'plan', 'vista': 'mes', 'mes': f'{self.lunes + timedelta(days=2):%Y-%m}'})
        html = respuesta.content.decode()
        self.assertIn('class="cs-mes"', html)
        self.assertIn('cs-post-compacta', html)
        self.assertIn('En el mes', html)

    def test_aislamiento_entre_clientes(self):
        self.pieza('De otra marca', 2, time(10, 0), sesiones=(self.otra,), usuario=self.ajeno)
        self.pieza('Mía', 2, time(11, 0))
        html = self.semana().content.decode()
        self.assertIn('Mía', html)
        self.assertNotIn('De otra marca', html)

    def test_consultas_fijas(self):
        self.pieza('Una', 0, time(9, 0))
        self.semana()
        with CaptureQueriesContext(connection) as pocas:
            self.semana()
        for numero in range(5):
            self.pieza(f'Más {numero}', numero % 7, time(10 + numero, 0), 'programada', sesiones=(self.ig, self.fb), ia=numero == 2)
        with CaptureQueriesContext(connection) as muchas:
            self.semana()
        self.assertEqual(len(pocas), len(muchas))


@override_settings(MEDIA_ROOT=MEDIOS)
class CalendarioPublicadoTest(Base):
    def setUp(self):
        super().setUp()
        hoy = date.today()
        self.lunes = hoy - timedelta(days=hoy.weekday())

    def momento(self, dia, hora=9, minuto=15):
        return datetime.combine(self.lunes + timedelta(days=dia), time(hora, minuto))

    def foto(self, sesion, red, pid, dia, tipo='feed', me_gusta=10, fecha=None, texto=''):
        return MetricaPublicacionDia.objects.create(
            sesion=sesion, red=red, publicacion_id=pid, fecha=fecha or date.today(), tipo=tipo,
            publicada_en=self.momento(dia), texto_corto=texto or f'Texto {pid}', enlace=f'https://red.ejemplo/{pid}',
            miniatura=f'https://cdn.ejemplo/{pid}.jpg', me_gusta=me_gusta, comentarios=2, vistas=None)

    def publicada(self, titulo, sesion, id_externo, dia, tipo='publicacion'):
        pieza = PublicacionProgramada.objects.create(titulo=titulo, tipo=tipo, programada_para=self.momento(dia),
                                                     usuario_creacion=self.dueno, estado='publicada')
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red=planificador.PROVEEDOR_RED[sesion.proveedor],
                                          estado='publicada', id_externo=id_externo, publicada_en=self.momento(dia, 9, 16),
                                          enlace_publicado=f'https://red.ejemplo/{id_externo}')
        return pieza

    def datos_base(self):
        self.foto(self.ig, 'instagram', 'm1', 1, me_gusta=5, fecha=date.today() - timedelta(days=1))
        self.foto(self.ig, 'instagram', 'm1', 1, me_gusta=40)
        self.foto(self.ig, 'instagram', 'r1', 2, tipo='reels')
        self.foto(self.tt, 'tiktok', 'tt1', 3, tipo='video')
        self.foto(self.otra, 'instagram', 'ajena', 1, texto='Publicación ajena')
        HistoriaSocial.objects.create(sesion=self.fb, red='facebook', id_externo='h1', permalink='https://red.ejemplo/h1',
                                      fecha_publicacion=self.momento(4, 20, 0), fecha_vencimiento=self.momento(5, 20, 0))
        self.publicada('Menú navideño', self.ig, 'm1', 1, tipo='carrusel')
        self.publicada('Solo del Planificador', self.fb, 'p9', 0)

    def calendario(self, usuario=None, **consulta):
        with sin_red():
            respuesta = self.entrar(usuario).get(URL_CAL, consulta)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def tarjetas(self, respuesta):
        return [t for d in respuesta.context['cal'].dias for t in d.tarjetas]

    def test_une_colector_historias_y_planificador_sin_duplicar(self):
        self.datos_base()
        respuesta = self.calendario()
        tarjetas = self.tarjetas(respuesta)
        titulos = [t.titulo for t in tarjetas]
        self.assertEqual(titulos.count('Menú navideño'), 1)
        self.assertNotIn('Texto m1', titulos)
        self.assertIn('Solo del Planificador', titulos)
        self.assertIn('Historia', titulos)
        self.assertIn('Texto tt1', titulos)
        self.assertNotIn('Publicación ajena', titulos)
        menu = next(t for t in tarjetas if t.titulo == 'Menú navideño')
        self.assertEqual((menu.hora, menu.insignia, menu.estado.texto), ('09:15', 'Desde MensajerIA', 'Carrusel'))
        self.assertIn(f'{menu.fecha_texto} · 09:15', respuesta.content.decode())
        self.assertEqual([c.valor for c in menu.cifras], ['40', '2'])
        reel = next(t for t in tarjetas if t.titulo == 'Texto r1')
        self.assertEqual(reel.estado.texto, 'Reel')
        html = respuesta.content.decode()
        self.assertIn('data-cv-url="/comentarios/instagram/"', html)
        self.assertIn('id="cv-ventana"', html)
        self.assertIn('Desde MensajerIA', html)
        self.assertIn('Publicado · ', html)

    def test_filtros_y_redes_sin_conectar(self):
        self.datos_base()
        solo_ig = [t.titulo for t in self.tarjetas(self.calendario(red='instagram'))]
        self.assertEqual(sorted(solo_ig), ['Menú navideño', 'Texto r1'])
        self.assertEqual([t.titulo for t in self.tarjetas(self.calendario(tipo='historia'))], ['Historia'])
        por_cuenta = [t.titulo for t in self.tarjetas(self.calendario(cuenta=str(self.tt.pk)))]
        self.assertEqual(por_cuenta, ['Texto tt1'])
        ajena = self.tarjetas(self.calendario(cuenta=str(self.otra.pk)))
        self.assertNotIn('Publicación ajena', [t.titulo for t in ajena])
        html = self.calendario().content.decode()
        self.assertEqual(html.count('Sin conectar'), 2)
        self.assertIn('fab fa-youtube', html)
        self.assertIn('fab fa-linkedin-in', html)

    def test_mes_y_semana_vacia(self):
        self.datos_base()
        mes = self.calendario(vista='mes', mes=f'{self.lunes:%Y-%m}')
        self.assertIn('class="cs-mes"', mes.content.decode())
        vacia = self.calendario(semana=f'{self.lunes - timedelta(days=70):%Y-%m-%d}')
        self.assertEqual(self.tarjetas(vacia), [])
        self.assertIn('Sin publicaciones', vacia.content.decode())

    def test_aislamiento_entre_clientes(self):
        self.datos_base()
        titulos = [t.titulo for t in self.tarjetas(self.calendario(self.ajeno))]
        self.assertEqual(titulos, ['Publicación ajena'])

    def test_sin_permiso_de_publicaciones(self):
        from django.contrib.auth.models import Group
        intruso = Usuario.objects.create(username='intruso', email='intruso@ejemplo.com', is_staff=True)
        intruso.groups.add(Group.objects.create(name='Vacío'))
        with sin_red():
            respuesta = self.entrar(intruso).get(URL_CAL)
        self.assertNotEqual(respuesta.status_code, 200)

    def test_consultas_fijas_y_sin_red(self):
        self.foto(self.ig, 'instagram', 'a1', 1)
        self.calendario()
        with CaptureQueriesContext(connection) as pocas:
            self.calendario()
        self.datos_base()
        for numero in range(6):
            self.foto(self.ig, 'instagram', f'x{numero}', numero % 7)
        with CaptureQueriesContext(connection) as muchas:
            self.calendario()
        self.assertEqual(len(pocas), len(muchas))

    def test_una_sola_funcion_de_datos(self):
        self.datos_base()
        desde, hasta = calendario_semana.limites([self.lunes + timedelta(days=i) for i in range(7)])
        with sin_red():
            items = datos.publicaciones_de_rango(self.dueno, desde, hasta, {'red': 'instagram'})
        self.assertEqual([(i.id_externo, i.desde_mensajeria) for i in items], [('m1', True), ('r1', False)])


class AyudantesTest(SimpleTestCase):
    def test_titulo_y_rango(self):
        self.assertEqual(calendario_semana.titulo_semana(date(2026, 12, 7)), '7 al 13 de diciembre')
        self.assertEqual(calendario_semana.titulo_semana(date(2026, 11, 30)), '30 de noviembre al 6 de diciembre')
        rango = calendario_semana.rango('semana', '2026-12-10', date(2026, 12, 6))
        self.assertEqual((rango.valor, rango.anterior, rango.siguiente), ('2026-12-07', '2026-11-30', '2026-12-14'))
        self.assertEqual(calendario_semana.rango('semana', 'malo', date(2026, 12, 6)).valor, '2026-11-30')

    def test_tipos_del_colector(self):
        self.assertEqual(datos._tipo('instagram', 'REELS'), 'reel')
        self.assertEqual(datos._tipo('instagram', 'carousel_album'), 'carrusel')
        self.assertEqual(datos._tipo('tiktok', ''), 'video')
        self.assertEqual(datos._corto(12345), '12.3 k')


class DiaCargadoTest(SimpleTestCase):
    def test_un_dia_con_muchas_piezas_muestra_tres_en_el_mes_y_el_resto_en_mas(self):
        from types import SimpleNamespace as N
        from whatsapp import calendario_semana as cs
        dia = date(2026, 12, 10)
        tarjetas = [N(fecha=dia, hora=f'{h:02d}:00', titulo=f'P{h}') for h in range(8, 20)]
        mes = cs.armar_dias([dia], tarjetas, dia, mes=12)[0]
        self.assertEqual([t.titulo for t in mes.visibles], ['P8', 'P9', 'P10'])
        self.assertEqual(len(mes.resto), 9)
        semana = cs.armar_dias([dia], tarjetas, dia)[0]
        self.assertEqual(len(semana.visibles), cs.VISIBLES_SEMANA)
        self.assertEqual(len(semana.resto), 12 - cs.VISIBLES_SEMANA)

    def test_mas_del_dia_abre_un_modal_con_todas_las_tarjetas_del_dia(self):
        from types import SimpleNamespace as N
        from django.template.loader import render_to_string
        from whatsapp import calendario_semana as cs
        dia = date(2026, 12, 10)
        tarjetas = [N(fecha=dia, hora=f'{h:02d}:00', titulo=f'P{h}', url='#', redes=[], estado=N(color='gris', texto='Publicada'))
                    for h in range(8, 20)]
        celda = cs.armar_dias([dia], tarjetas, dia, mes=12)[0]
        html = render_to_string('whatsapp/calendario/_mas_del_dia.html', {'dia': celda})
        self.assertIn('data-cs-mas', html)
        self.assertIn('+9 más', html)
        self.assertIn('<dialog class="cs-mas-modal"', html)
        self.assertNotIn('<details', html)
        self.assertEqual(html.count('class="cs-post '), 12)
        self.assertIn('12 publicaciones', html)
