"""Contactos y ventas (2026-12-06): menú con Pipeline de ventas, Contactos y Citas; Clientes, Segmentos y Etiquetas como
pestañas de Contactos; y el tablero del pipeline con sus acciones. Sin base de datos.

    correr_pruebas.py seguridad.test_menu_contactos_ventas
"""
import os
import re
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.template import Context, Template  # noqa: E402
from django.test import SimpleTestCase  # noqa: E402

from seguridad import arbol_modulos, etapas, migas  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PESTANAS = ['/contactos/', '/crm/cliente/', '/whatsapp/segmentos/', '/whatsapp/etiquetas/']
PANTALLAS = {
    '/contactos/': 'whatsapp/templates/whatsapp/contactos/listado.html',
    '/crm/cliente/': 'templates/crm/cliente/listado.html',
    '/whatsapp/segmentos/': 'whatsapp/templates/whatsapp/segmentos/listado.html',
    '/whatsapp/etiquetas/': 'whatsapp/templates/whatsapp/etiquetas/listado.html',
}


def leer(relativa):
    with open(os.path.join(RAIZ, relativa), encoding='utf-8') as archivo:
        return archivo.read()


def _seccion(nombre):
    from seguridad.management.commands.seed_modulos import SECCIONES
    seccion = next(s for s in SECCIONES if s['nombre'] == nombre)
    return [SimpleNamespace(id=pk, url=url, nombre=n, orden=o)
            for pk, (url, n, o) in enumerate(sorted(seccion['modulos'], key=lambda m: m[2]), start=1)]


class MenuContactosYVentasTest(SimpleTestCase):
    def pintadas(self, modulos, visibles=None, ruta=None, agrupar=True):
        return etapas.presentar_entradas_menu(modulos, agrupar, visibles, ruta)

    def test_tres_entradas_con_el_pipeline_primero(self):
        for agrupar in (True, False):
            entradas = self.pintadas(_seccion(etapas.CONTACTOS_Y_VENTAS), agrupar=agrupar)
            self.assertEqual([m.nombre_menu for m in entradas], ['Pipeline de ventas', 'Contactos', 'Citas'])

    def test_las_otras_secciones_conservan_su_orden(self):
        self.assertEqual([m.url for m in self.pintadas(_seccion(etapas.PLANIFICADOR))][:2],
                         ['/publicaciones/planificador/', '/whatsapp/sesiones/'])
        for url in ('/crm/pipeline/', '/contactos/', '/agenda/citas/'):
            self.assertEqual(etapas.seccion_de_url(url), etapas.CONTACTOS_Y_VENTAS, url)
        for nombre in (etapas.MENSAJES_Y_PUBLICACIONES, etapas.ANALITICAS, etapas.CAMPANAS, etapas.ASISTENTE_IA,
                       etapas.AJUSTES):
            modulos = _seccion(nombre)
            with mock.patch.object(etapas, 'ENTRADAS_PRIMERAS', etapas.ENTRADAS_PRIMERAS[:2]):
                antes = [m.url for m in self.pintadas([SimpleNamespace(**vars(m)) for m in modulos])]
            self.assertEqual([m.url for m in self.pintadas(modulos)], antes, nombre)

    def test_las_pestanas_salen_del_menu_sin_perder_permiso_ni_miga(self):
        self.assertNotIn('/crm/cliente/', etapas.ENTRADAS_OCULTAS)
        for url in etapas.PESTANAS_FUERA_DEL_MENU:
            seccion = etapas.seccion_de_url(url)
            self.assertEqual(seccion, etapas.CONTACTOS_Y_VENTAS, url)
            textos = [m['texto'] for m in migas.construir(url, [{'url': url, 'nombre': 'X'}], seccion, 'X')]
            self.assertIn(seccion, textos, url)
        for archivo in ('seguridad/perfiles.py', 'core/funciones.py'):
            self.assertNotIn('PESTANAS_FUERA_DEL_MENU', leer(archivo), archivo)

    def test_sin_contactos_visible_las_pestanas_siguen_en_el_menu(self):
        modulos = _seccion(etapas.CONTACTOS_Y_VENTAS)
        sin_contactos = [m.id for m in modulos if m.url != '/contactos/']
        urls = [m.url for m in self.pintadas(modulos, visibles=sin_contactos)]
        for url in etapas.PESTANAS_FUERA_DEL_MENU:
            self.assertIn(url, urls)
        sin_modulo = [m for m in _seccion(etapas.CONTACTOS_Y_VENTAS) if m.url != '/contactos/']
        self.assertIn('/crm/cliente/', [m.url for m in self.pintadas(sin_modulo)])

    def test_contactos_queda_activa_en_las_cuatro_pantallas(self):
        for ruta in ('/contactos/todas/', '/crm/cliente/', '/crm/cliente/?criterio=ana', '/whatsapp/segmentos/',
                     '/whatsapp/etiquetas/'):
            activas = [m.nombre_menu for m in self.pintadas(_seccion(etapas.CONTACTOS_Y_VENTAS), ruta=ruta) if m.activo_menu]
            self.assertEqual(activas, ['Contactos'], ruta)
        activas = [m.nombre_menu for m in self.pintadas(_seccion(etapas.CONTACTOS_Y_VENTAS), ruta='/crm/pipeline/')
                   if m.activo_menu]
        self.assertEqual(activas, ['Pipeline de ventas'])

    def test_el_arbol_de_modulos_dice_donde_se_abren(self):
        modulo = SimpleNamespace(id=1, url='/whatsapp/etiquetas/', nombre='Etiquetas', orden=5)
        self.assertEqual(arbol_modulos._motivo_oculta(modulo, {'/contactos/'}), 'Pestaña de Contactos')


class PestanasContactosTest(SimpleTestCase):
    def pintar(self, ruta, permitidas):
        request = SimpleNamespace(path=ruta, user=SimpleNamespace(is_superuser=permitidas is None))
        with mock.patch('seguridad.redes.urls_permitidas', return_value=permitidas):
            html = Template("{% include 'whatsapp/contactos/_pestanas.html' %}").render(
                Context({'request': request, 'ruta_val': ruta}))
        return re.findall(r'<a href="([^"]+)" class="nav-link fw-medium text-nowrap( active)?"', html)

    def test_todas_en_orden_y_la_abierta_marcada(self):
        self.assertEqual(self.pintar('/whatsapp/segmentos/', None),
                         [(url, ' active' if url == '/whatsapp/segmentos/' else '') for url in PESTANAS])

    def test_solo_las_que_el_rol_puede_abrir(self):
        self.assertEqual(self.pintar('/contactos/todas/', ['/contactos/', '/whatsapp/etiquetas/']),
                         [('/contactos/', ' active'), ('/whatsapp/etiquetas/', '')])
        self.assertEqual(self.pintar('/crm/cliente/', ['/crm/cliente/']), [])

    def test_las_cuatro_pantallas_la_incluyen_con_su_hoja(self):
        for relativa in PANTALLAS.values():
            texto = leer(relativa)
            self.assertIn("{% include 'whatsapp/contactos/_pestanas.html' %}", texto, relativa)
            self.assertIn('/static/css/whatsapp/contactos_pestanas.css?v1.0', texto, relativa)
            self.assertNotIn('{% static', texto, relativa)
        parcial = leer('whatsapp/templates/whatsapp/contactos/_pestanas.html')
        self.assertIn('nav nav-tabs', parcial)
        for prohibido in ('{#', '<!--', 'style="', '<style'):
            self.assertNotIn(prohibido, parcial)
        self.assertNotIn('/*', leer('static/css/whatsapp/contactos_pestanas.css'))


class PipelineConservaSusAccionesTest(SimpleTestCase):
    def setUp(self):
        self.html = leer('whatsapp/templates/whatsapp/pipeline/listado.html')

    def test_ids_y_datos_que_usa_el_script(self):
        for marca in ('id="selPipeline"', 'id="filtroBusqueda"', 'id="kanbanWrap"', 'id="pipeMobileTabs"',
                      'id="pipeAddStageBtn"', 'id="pipeQuickInput"', 'data-pipe-red=""', 'data-pipe-red="whatsapp"',
                      'data-pipe-red="instagram"', 'data-pipe-red="messenger"', 'data-pipe-nueva="{{ col.etapa.id }}"',
                      'data-card="{{ card.id }}"', 'data-etapa="{{ col.etapa.id }}"', 'data-red="{{ card.canal_slug }}"',
                      'draggable="true"', 'class="pipe-nueva-panel d-none"', 'pipe-semaforo-{{ card.sem.0 }}',
                      'id="modalEditarPipeline"', 'id="modalNuevoPipeline"', 'id="modalGenerarIA"', 'id="modalEditarEtapa"',
                      'id="modalDetalle"', 'id="modalAyudaPipeline"', 'id="modalVerCard"', 'id="modalNuevaEtapa"',
                      "'mover_card'", 'pipeEliminarCard(', 'pipeVerCard(', "'editar_card_form'",
                      "'delete_pipeline'", "'delete_etapa'", 'pipeline_oportunidad.js?v1.2', 'pipeline.css?v3.0'):
            self.assertIn(marca, self.html, marca)

    def test_un_boton_verde_por_estado_y_ningun_estilo_suelto(self):
        self.assertEqual(self.html.count('k-btn-crear'), 2)
        self.assertEqual(self.html.count('data-pipe-nuevo-negocio'), 1)
        for prohibido in ('style="', '<style', 'btn-outline', 'btn-light', 'pipe-btn', '{#', '<!--', 'Movelas'):
            self.assertNotIn(prohibido, self.html, prohibido)
        css = leer('static/css/whatsapp/pipeline.css')
        self.assertNotIn('/*', css)
        self.assertNotIn(':root', css)
        self.assertNotIn('font-family: -apple-system', css)
        for azul_viejo in ('#2383e2', '#1a73c9', '#2563eb', 'box-shadow'):
            self.assertNotIn(azul_viejo, css, azul_viejo)

    def test_el_script_marca_la_red_y_abre_la_primera_columna(self):
        js = leer('static/js/whatsapp/pipeline_oportunidad.js')
        self.assertIn("otro.classList.toggle('active', otro === chip)", js)
        self.assertIn("aria-pressed", js)
        self.assertIn('[data-pipe-nuevo-negocio]', js)
        self.assertIn("'--col-color'", js)
        self.assertNotRegex(js, r'(^|[^:\'"])//|/\*')
        self.assertNotIn('innerHTML', js)
