"""Contactos y ventas (2026-12-06): menú con Pipeline de ventas, Contactos y Citas; desde el 2026-12-10 sin la fila de
pestañas Contactos · Clientes · Segmentos · Etiquetas (repetía el menú lateral); y el tablero del pipeline con sus
acciones. Sin base de datos.

    correr_pruebas.py seguridad.test_menu_contactos_ventas
"""
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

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


class SinPestanasDelMenuTest(SimpleTestCase):
    """Pedido del dueño (2026-12-10): la fila de pestañas Contactos · Clientes · Segmentos · Etiquetas repetía el menú
    lateral (desde el 2026-12-09 el menú sale de las tablas y las cuatro están ahí). Se quitó; el título queda solo en la
    barra superior y las pestañas propias de una pantalla (Listado y Calendario de Citas) siguen."""

    def test_ninguna_pantalla_pinta_la_fila_de_pestanas(self):
        for relativa in (*PANTALLAS.values(), 'whatsapp/templates/whatsapp/contactos/vacio.html',
                         'agenda/templates/agenda/citas/listado.html'):
            texto = leer(relativa)
            for prohibido in ('_pestanas.html', 'contactos_pestanas.css', 'cv-pestanas', '{% static', 'btn-outline'):
                self.assertNotIn(prohibido, texto, relativa)
        for relativa in ('whatsapp/templates/whatsapp/contactos/_pestanas.html', 'static/css/whatsapp/contactos_pestanas.css'):
            self.assertFalse(os.path.exists(os.path.join(RAIZ, relativa)), relativa)
        self.assertNotIn('def pestanas_contactos', leer('seguridad/templatetags/templatefunctions.py'))

    def test_sin_titulo_repetido_bajo_la_barra_superior(self):
        for relativa, titulo in (('whatsapp/templates/whatsapp/segmentos/listado.html', 'Segmentos'),
                                 ('whatsapp/templates/whatsapp/etiquetas/listado.html', 'Etiquetas'),
                                 ('agenda/templates/agenda/citas/listado.html', 'Citas')):
            self.assertNotIn(f'<h4 class="mb-0">{titulo}</h4>', leer(relativa), relativa)

    def test_citas_conserva_sus_pestanas_en_la_tarjeta(self):
        texto = leer('agenda/templates/agenda/citas/listado.html')
        self.assertIn('nav nav-tabs card-header-tabs', texto)
        self.assertIn('?action=listado', texto)
        self.assertIn('?action=calendario', texto)
        self.assertNotIn('border-top-0 rounded-top-0', texto)


class PipelineConservaSusAccionesTest(SimpleTestCase):
    def setUp(self):
        self.html = ''.join(leer(f'whatsapp/templates/whatsapp/pipeline/{nombre}.html')
                            for nombre in ('listado', '_columna', '_cards', '_card', '_cifras'))

    def test_ids_y_datos_que_usa_el_script(self):
        for marca in ('id="selPipeline"', 'id="filtroBusqueda"', 'id="kanbanWrap"', 'id="pipeMobileTabs"',
                      'id="pipeAddStageBtn"', 'id="pipeQuickInput"', 'data-pipe-red=""', 'data-pipe-red="whatsapp"',
                      'data-pipe-red="instagram"', 'data-pipe-red="messenger"', 'data-pipe-nueva="{{ col.etapa.id }}"',
                      'data-card="{{ card.id }}"', 'data-etapa="{{ col.etapa.id }}"', 'data-red="{{ card.canal_slug }}"',
                      'draggable="true"', 'class="pipe-nueva-panel d-none"', 'pipe-semaforo-{{ card.sem.0 }}',
                      'id="modalEditarPipeline"', 'id="modalNuevoPipeline"', 'id="modalGenerarIA"', 'id="modalEditarEtapa"',
                      'id="modalDetalle"', 'id="modalAyudaPipeline"', 'id="modalVerCard"', 'id="modalNuevaEtapa"',
                      'pipeEliminarCard(', 'pipeVerCard(', "'editar_card_form'",
                      "'delete_pipeline'", "'delete_etapa'", 'pipeline_oportunidad.js?v1.3', 'pipeline.css?v3.1',
                      'pipeline_tablero.js?v1.0', 'data-pipe-mas', 'data-total="{{ col.n }}"'):
            self.assertIn(marca, self.html, marca)
        self.assertIn("'mover_card'", leer('static/js/whatsapp/pipeline_tablero.js'))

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
