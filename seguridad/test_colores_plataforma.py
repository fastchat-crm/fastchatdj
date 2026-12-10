"""Pruebas de la pestaña Colores de Configuración del sitio (colores de la plataforma).

Sin base de datos: la fila de `ParametroSistema`, la caché y la organización del usuario se
sustituyen por dobles. Con el Python del proyecto, dentro del árbol:

    python /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_colores_plataforma
"""
import json
import os
import re
from contextlib import nullcontext
from unittest import mock

from django.template.loader import render_to_string
from django.test import RequestFactory

from core import tema_plantilla as plantilla
from crm import tema_resolucion as tr
from seguridad import perfiles
from seguridad import view_configuracion as vc
from seguridad.forms import PESTANAS_CONFIGURACION_POR_ID
from seguridad.models import Configuracion
from seguridad.test_configuracion import SinBase, UsuarioFalso


class CacheLocal:
    def __init__(self):
        self.datos = {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ttl):
        self.datos[clave] = valor

    def add(self, clave, valor, ttl):
        return self.datos.setdefault(clave, valor) == valor


RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class BaseColores(SinBase):
    def setUp(self):
        super().setUp()
        self.confi = Configuracion(pk=1, nombre_empresa='MensajerIA', alias='M')
        objetos = mock.MagicMock()
        objetos.count.return_value = 1
        self.parchear(mock.patch.object(Configuracion, 'objects', objetos))
        self.parchear(mock.patch.object(Configuracion, 'get_instancia', return_value=self.confi))
        self.add_data = self.parchear(mock.patch.object(vc, 'addData'))
        self.log = self.parchear(mock.patch.object(vc, 'log'))
        self.parchear(mock.patch.object(vc, 'salva_logs', side_effect=lambda *a: self.fail('salva_logs: {}'.format(a[-1]))))
        self.parchear(mock.patch.object(perfiles, 'rutas_administrativas', return_value=perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS))
        self.parchear(mock.patch.object(vc.transaction, 'atomic', side_effect=lambda *a, **k: nullcontext()))
        self.plataforma = None
        self.organizaciones = {}
        self.escrituras = []
        cache = CacheLocal()
        for nombre, efecto in (
            ('_cache', lambda: cache),
            ('_leer_plataforma', lambda: self.plataforma),
            ('_escribir_plataforma', self._escribir_plataforma),
            ('_borrar_plataforma', self._borrar_plataforma),
            ('_invalidar_al_confirmar', tr.invalidar),
            ('_tiene_sesiones_propias', lambda uid: True),
            ('_leer_guardado', lambda dueno_id: self.organizaciones.get(dueno_id)),
        ):
            self.parchear(mock.patch.object(tr, nombre, side_effect=efecto))
        self.fabrica = RequestFactory(SERVER_NAME='127.0.0.1')

    def _escribir_plataforma(self, primario, secundario, request):
        self.escrituras.append((primario, secundario))
        self.plataforma = (primario, secundario)

    def _borrar_plataforma(self, request):
        self.escrituras.append(None)
        self.plataforma = None

    def peticion(self, datos, usuario=None, perfil=perfiles.ADMINISTRATIVO, metodo='post'):
        request = getattr(self.fabrica, metodo)('/seguridad/configuracion/', data=datos)
        request.user = usuario or UsuarioFalso()
        request.session = {perfiles.CLAVE_SESION: perfil}
        return request

    def guardar(self, primario, secundario, **kwargs):
        datos = {'action': 'colores_guardar', 'primario': primario, 'secundario': secundario}
        respuesta = vc.configuracion(self.peticion(datos, **kwargs))
        return respuesta, json.loads(respuesta.content)


class ColoresPlataformaTest(BaseColores):
    def test_la_pestana_existe_y_no_se_guarda_con_change(self):
        self.assertEqual(PESTANAS_CONFIGURACION_POR_ID['colores']['campos'], ())
        respuesta = vc.configuracion(self.peticion({'action': 'change', 'pestana': 'colores'}))
        self.assertTrue(json.loads(respuesta.content)[0]['error'])
        self.assertEqual(self.escrituras, [])

    def test_solo_el_superusuario_en_perfil_administrativo_guarda(self):
        sin_superusuario = UsuarioFalso(superusuario=False, grupos=(perfiles.GRUPO_ADMINISTRACION,))
        with mock.patch('core.funciones_menu.modulos_del_rol', return_value=[]), \
                mock.patch('core.funciones_menu.tiene_acceso', return_value=True):
            respuesta, cuerpo = self.guardar('#be185d', '#6d28d9', usuario=sin_superusuario)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(cuerpo['message'], vc.MENSAJE_SIN_PERMISO)
        respuesta, cuerpo = self.guardar('#be185d', '#6d28d9', perfil=perfiles.CLIENTE)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.escrituras, [])
        self.log.assert_not_called()

    def test_guardar_devuelve_la_pestana_fresca_y_la_hoja_nueva(self):
        respuesta, cuerpo = self.guardar(' #BE185D ', '#6d28d9')
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(cuerpo['error'])
        self.assertEqual(self.escrituras, [('#be185d', '#6d28d9')])
        self.assertEqual(cuerpo['tema_css_url'], tr.url_hoja('#be185d', '#6d28d9'))
        self.assertIn('value="#be185d"', cuerpo['html'])
        self.assertIn('src="/crm/tema/muestra/?p=be185d&amp;s=6d28d9"', cuerpo['html'])
        self.assertIn('toda la app los usa', cuerpo['message'])
        self.log.assert_called_once()
        self.assertIn('#be185d', self.log.call_args[0][0])

    def test_los_colores_de_la_organizacion_no_cambian_la_hoja_de_quien_guarda(self):
        self.organizaciones[UsuarioFalso().pk] = ('#1d4ed8', '#0f766e')
        respuesta, cuerpo = self.guardar('#be185d', '#6d28d9')
        self.assertEqual(cuerpo['tema_css_url'], tr.url_hoja('#be185d', '#6d28d9'))

    def test_volver_a_los_originales_borra_y_quita_la_hoja(self):
        self.plataforma = ('#be185d', '#6d28d9')
        respuesta, cuerpo = self.guardar('#00CDFF', '#95a0c5')
        self.assertFalse(cuerpo['error'])
        self.assertEqual(self.escrituras, [None])
        self.assertEqual(cuerpo['tema_css_url'], '')
        self.assertIn('colores originales', cuerpo['message'])
        self.assertIn('Son los colores originales de la plantilla', cuerpo['html'])

    def test_colores_invalidos_o_inyeccion_no_se_guardan(self):
        casos = (('#fff', '#6d28d9'), ('#be185d;}body{display:none', '#6d28d9'), ('#be185d', 'red'),
                 ('', ''), ('#be185d</style>', '#6d28d9'), ('expression(alert(1))', '#6d28d9'))
        for primario, secundario in casos:
            respuesta, cuerpo = self.guardar(primario, secundario)
            self.assertTrue(cuerpo['error'], (primario, secundario))
            self.assertTrue(set().union(*cuerpo['form']) <= {'primario', 'secundario'})
        respuesta, cuerpo = self.guardar('red', '#6d28d9')
        self.assertEqual(cuerpo['form'], [{'primario': 'Escríbelo como #RRGGBB, por ejemplo #00cdff.'}])
        self.assertEqual(self.escrituras, [])
        self.log.assert_not_called()

    def test_vista_previa_en_vivo_no_arma_la_pagina_ni_guarda(self):
        datos = {'action': 'colores_derivar', 'primario': '#F59E0B', 'secundario': '#9d174d'}
        respuesta = vc.configuracion(self.peticion(datos, metodo='get'))
        cuerpo = json.loads(respuesta.content)
        self.assertTrue(cuerpo['result'])
        self.assertEqual(len(cuerpo['ajustes']), 2)
        self.assertEqual(cuerpo['muestra_url'], '/crm/tema/muestra/?p=f59e0b&s=9d174d')
        self.add_data.assert_not_called()
        datos['secundario'] = 'red;}'
        cuerpo = json.loads(vc.configuracion(self.peticion(datos, metodo='get')).content)
        self.assertFalse(cuerpo['result'])
        self.assertIn('#RRGGBB', cuerpo['message'])
        self.assertEqual(self.escrituras, [])


class ParcialColoresTest(BaseColores):
    def pintar(self, puede_editar=True):
        return render_to_string('seguridad/configuracion/_colores_campos.html',
                                {'colores': tr.datos_plataforma(), 'puede_editar': puede_editar})

    def test_por_defecto_marca_la_paleta_original_y_no_avisa(self):
        html = self.pintar()
        self.assertRegex(html, r'id="cfg-paleta-original"[^>]* checked')
        self.assertIn('value="#00cdff"', html)
        self.assertRegex(html, r'data-cfg-colores-aviso hidden')
        self.assertRegex(html, r'data-cfg-colores-cuenta hidden')
        self.assertNotRegex(html, r'data-cfg-colores-original-nota hidden')
        self.assertEqual(html.count('<iframe'), 1)
        self.assertRegex(html, r'class="nav-link active" id="cfg-colores-tab-paletas"')
        self.assertRegex(html, r'class="tab-pane fade show active" id="cfg-colores-paletas"')
        self.assertEqual(html.count('role="tab"'), 3)

    def test_con_colores_propios_avisa_y_muestra_contrastes(self):
        self.plataforma = ('#f59e0b', '#9d174d')
        html = self.pintar()
        self.assertNotRegex(html, r'data-cfg-colores-aviso hidden')
        self.assertIn('no se lee como texto', html)
        self.assertRegex(html, r'data-contraste="boton">Texto del botón principal: <strong>\d+,\d{2}:1</strong>')
        self.assertNotRegex(html, r'id="cfg-paleta-[a-z]+"[^>]* checked')
        self.assertRegex(html, r'class="nav-link active" id="cfg-colores-tab-propios"')
        self.assertRegex(html, r'data-cfg-colores-cuenta>2<span class="visually-hidden"> avisos</span>')

    def test_solo_lectura_deshabilita_todo(self):
        html = self.pintar(puede_editar=False)
        self.assertTrue(html.lstrip().startswith('<fieldset class="cfg-fieldset" disabled>'))
        contexto = {'colores': tr.datos_plataforma(), 'puede_editar': False, 'ruta': '/seguridad/configuracion/'}
        pestana = render_to_string('seguridad/configuracion/_colores.html', contexto)
        self.assertNotIn('data-cfg-guardar', pestana)
        self.assertNotIn('data-cfg-colores-original', pestana.replace('data-cfg-colores-original-nota', ''))
        contexto['puede_editar'] = True
        pestana = render_to_string('seguridad/configuracion/_colores.html', contexto)
        self.assertIn('data-cfg-guardar', pestana)
        self.assertRegex(pestana, r'data-primario="#00cdff" data-secundario="#95a0c5" data-cfg-colores-original')
        self.assertIn('pestañas y chat.', pestana)

    def test_sin_estilos_en_linea_ni_comentarios(self):
        for nombre in ('_colores.html', '_colores_campos.html'):
            with open(os.path.join(RAIZ, 'templates', 'seguridad', 'configuracion', nombre), encoding='utf-8') as fh:
                fuente = fh.read()
            self.assertNotRegex(fuente, r'<style|style="|\{#|<!--')

    def test_los_valores_salen_escapados(self):
        datos = tr.datos_plataforma()
        datos['ajustes'] = ['<script>alert(1)</script>']
        html = render_to_string('seguridad/configuracion/_colores_campos.html', {'colores': datos, 'puede_editar': True})
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)

    def test_la_muestra_usa_los_colores_validados(self):
        self.plataforma = ('#be185d', '#6d28d9')
        html = self.pintar()
        self.assertEqual(re.findall(r'<iframe[^>]* src="([^"]+)"', html), ['/crm/tema/muestra/?p=be185d&amp;s=6d28d9'])
        self.assertEqual(plantilla.paleta_de('#be185d', '#6d28d9'), 'fucsia')
        self.assertRegex(html, r'id="cfg-paleta-fucsia"[^>]* checked')
