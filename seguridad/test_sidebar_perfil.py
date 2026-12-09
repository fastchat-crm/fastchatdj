"""Pruebas de Administrar Sidebar (/seguridad/modulogrupo/, `seguridad/view_modulogrupo.py`) sobre una SQLite en memoria:
filtro Perfil, etiqueta de perfil por pantalla, pestaña "Fuera del menú" y lectura segura de `c_modulos`.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_sidebar_perfil
"""
import html as html_lib
import json
import os
import re
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

from seguridad.perfiles import ADMINISTRATIVO, CLIENTE, SECCION_ADMINISTRATIVA  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

URL = '/seguridad/modulogrupo/'


class SidebarPerfilBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from seguridad.models import Modulo, ModuloGrupo
        cache.clear()
        for nombre in ('log', 'salva_logs'):
            parche = mock.patch(f'seguridad.view_modulogrupo.{nombre}')
            parche.start()
            self.addCleanup(parche.stop)

        def modulo(url, nombre, status=True):
            return Modulo.objects.create(url=url, nombre=nombre, orden=1, status=status)

        def seccion(nombre, prioridad, *modulos, status=True):
            grupo = ModuloGrupo.objects.create(nombre=nombre, icono='fa fa-folder', prioridad=prioridad, status=status)
            grupo.modulos.add(*modulos)
            return grupo

        # Plataforma: administrativa por su perfil de sección (migración 0015); /seguridad/grupo/ además está en el piso.
        self.plataforma = seccion(SECCION_ADMINISTRATIVA, 1, modulo('/seguridad/grupo/', 'Roles'),
                                  modulo('/plataforma/propia/', 'Pantalla de Plataforma'))
        ModuloGrupo.objects.filter(pk=self.plataforma.pk).update(perfil=ADMINISTRATIVO)
        self.mensajes = seccion('Mensajes', 2, modulo('/whatsapp/conversaciones/', 'Conversaciones'))
        self.mixta = seccion('Mixta', 3, modulo('/crm/contactos/', 'Contactos'),
                             modulo('/seguridad/auditoria/', 'Auditoría'))
        # La única pantalla administrativa está apagada: la sección es solo de Cliente.
        self.con_apagada = seccion('Agenda', 4, modulo('/agenda/', 'Agenda'),
                                   modulo('/seguridad/empresas/', 'Empresas', status=False))
        # Sección borrada: su pantalla activa queda fuera del menú.
        seccion('Vieja', 5, modulo('/whatsapp/bandeja-vieja/', 'Bandeja vieja de WhatsApp'), status=False)
        modulo('/seguridad/credencial-meta/', 'Credenciales Meta App')
        modulo('/instagram/bandeja/', 'Bandeja de Instagram')
        modulo('/apagada/', 'Pantalla apagada', status=False)

        self.admin = Usuario.objects.create_user(username='admin_sidebar', password='x', is_staff=True,
                                                 is_superuser=True)
        self.cliente = Client()
        self.cliente.force_login(self.admin)
        sesion = self.cliente.session
        sesion['perfil_activo'] = ADMINISTRATIVO
        sesion.save()

    def listar(self, **params):
        respuesta = self.cliente.get(URL, params)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    @staticmethod
    def nombres(respuesta):
        return [seccion.nombre for seccion in respuesta.context['listado']]


class FiltroPerfilTest(SidebarPerfilBase):
    def test_todos_lista_todas_las_secciones_activas(self):
        respuesta = self.listar()
        self.assertEqual(self.nombres(respuesta), [SECCION_ADMINISTRATIVA, 'Mensajes', 'Mixta', 'Agenda'])
        self.assertEqual(respuesta.context['perfil_filtro'], '')
        self.assertNotIn('perfil=', respuesta.context['url_vars'])

    def test_administrador_lista_secciones_con_alguna_pantalla_administrativa_activa(self):
        respuesta = self.listar(perfil=ADMINISTRATIVO)
        self.assertEqual(self.nombres(respuesta), [SECCION_ADMINISTRATIVA, 'Mixta'])

    def test_cliente_lista_secciones_con_alguna_pantalla_de_cliente_activa(self):
        respuesta = self.listar(perfil=CLIENTE)
        self.assertEqual(self.nombres(respuesta), ['Mensajes', 'Mixta', 'Agenda'])

    def test_valor_desconocido_se_trata_como_todos(self):
        respuesta = self.listar(perfil='<script>')
        self.assertEqual(len(self.nombres(respuesta)), 4)
        self.assertEqual(respuesta.context['perfil_filtro'], '')
        html = respuesta.content.decode()
        self.assertIn('<option value="" selected>Todos</option>', html)
        self.assertNotIn('perfil=&lt;script&gt;', ''.join(re.findall(r'href="[^"]*"', html)))

    def test_el_filtro_se_combina_con_el_buscador(self):
        respuesta = self.listar(perfil=CLIENTE, criterio='mix')
        self.assertEqual(self.nombres(respuesta), ['Mixta'])
        self.assertEqual(respuesta.context['url_vars'], f'&criterio=mix&perfil={CLIENTE}')

    def test_select_conserva_la_opcion_elegida(self):
        html = self.listar(perfil=ADMINISTRATIVO).content.decode()
        self.assertIn(f'<option value="{ADMINISTRATIVO}" selected>Administrador</option>', html)
        self.assertIn(f'<option value="{CLIENTE}">Cliente</option>', html)


class EtiquetaPerfilTest(SidebarPerfilBase):
    def test_cada_pantalla_lleva_su_etiqueta(self):
        respuesta = self.listar()
        mixta = next(s for s in respuesta.context['listado'] if s.nombre == 'Mixta')
        self.assertEqual({p.url: p.perfil_nombre for p in mixta.pantallas_del_filtro},
                         {'/crm/contactos/': 'Cliente', '/seguridad/auditoria/': 'Administrador'})
        plataforma = next(s for s in respuesta.context['listado'] if s.nombre == SECCION_ADMINISTRATIVA)
        # Pantalla administrativa solo por estar en la sección Plataforma (no está en la lista fija).
        self.assertEqual({p.url: p.perfil for p in plataforma.pantallas_del_filtro}['/plataforma/propia/'],
                         ADMINISTRATIVO)
        html = respuesta.content.decode()
        self.assertIn('<span class="badge fc-perfil fc-perfil-administrativo ms-1">Administrador</span>', html)
        self.assertIn('<span class="badge fc-perfil fc-perfil-cliente ms-1">Cliente</span>', html)

    def test_columna_perfil_de_cada_seccion_sale_de_modulogrupo_perfil(self):
        # Lote sidebar_columna_perfil (2026-12-09): la columna dice el perfil guardado en la sección, no la regla
        # calculada por pantalla. «Mixta» tiene una pantalla administrativa pero es de Cliente.
        html = self.listar().content.decode()
        self.assertIn('<th class="text-center" data-priority="2">Perfil</th>', html)
        celdas = dict(re.findall(r'<td class="text-center">([^<]+?)\s*<span class="badge fc-perfil fc-perfil-\w+ '
                                 r'fc-perfil-junto ms-1">[^<]+</span>\s*</td>\s*<td class="text-center" '
                                 r'data-perfil-seccion="(\w+)">', html))
        self.assertEqual(celdas, {SECCION_ADMINISTRATIVA: ADMINISTRATIVO, 'Mensajes': CLIENTE, 'Mixta': CLIENTE,
                                  'Agenda': CLIENTE})
        self.assertIn(f'data-perfil-seccion="{ADMINISTRATIVO}">\n                                <span class="badge '
                      f'fc-perfil fc-perfil-administrativo">Administrador</span>', html)
        self.assertIn(f'data-perfil-seccion="{CLIENTE}">\n                                <span class="badge '
                      f'fc-perfil fc-perfil-cliente">Cliente</span>', html)
        self.assertEqual(html.count('data-perfil-seccion='), 4)
        # En celular, si la columna Perfil no cabe, la misma etiqueta sale junto al nombre (modulogrupo_perfil.css).
        self.assertEqual(html.count('fc-perfil-junto'), 4)
        self.assertIn('/static/css/seguridad/modulogrupo_perfil.css?v1.1', html)

    def test_con_filtro_el_acordeon_muestra_solo_las_pantallas_activas_de_ese_perfil(self):
        respuesta = self.listar(perfil=CLIENTE)
        agenda = next(s for s in respuesta.context['listado'] if s.nombre == 'Agenda')
        self.assertEqual([p.url for p in agenda.pantallas_del_filtro], ['/agenda/'])
        self.assertEqual(len(agenda.pantallas), 2)
        self.assertIn('(1 de 2)', respuesta.content.decode())

    def test_las_rutas_administrativas_se_calculan_una_vez_por_pedido(self):
        from seguridad import perfiles
        with mock.patch('seguridad.view_modulogrupo.rutas_administrativas',
                        side_effect=perfiles.rutas_administrativas) as rutas:
            self.listar(perfil=CLIENTE)
        self.assertEqual(rutas.call_count, 1)


class FueraDelMenuTest(SidebarPerfilBase):
    def urls_fuera(self, respuesta):
        return [p.url for p in respuesta.context['fuera_del_menu']]

    def test_lista_solo_pantallas_activas_sin_seccion_activa(self):
        respuesta = self.listar()
        self.assertEqual(sorted(self.urls_fuera(respuesta)),
                         ['/instagram/bandeja/', '/seguridad/credencial-meta/', '/whatsapp/bandeja-vieja/'])
        html = respuesta.content.decode()
        self.assertIn('Pantallas activas que no aparecen en ninguna sección del menú.', html)
        self.assertIn('Credenciales Meta App', html)
        self.assertNotIn('Pantalla apagada', html)

    def test_respeta_el_filtro_perfil(self):
        self.assertEqual(self.urls_fuera(self.listar(perfil=ADMINISTRATIVO)), ['/seguridad/credencial-meta/'])
        self.assertEqual(sorted(self.urls_fuera(self.listar(perfil=CLIENTE))),
                         ['/instagram/bandeja/', '/whatsapp/bandeja-vieja/'])

    def test_sin_resultados_muestra_aviso(self):
        from seguridad.models import Modulo
        Modulo.objects.filter(url='/seguridad/credencial-meta/').update(status=False)
        html = self.listar(perfil=ADMINISTRATIVO).content.decode()
        self.assertIn('No hay pantallas fuera del menú con este perfil.', html)


class PaginacionPerfilTest(SidebarPerfilBase):
    def test_la_paginacion_conserva_el_perfil(self):
        from seguridad.models import Modulo, ModuloGrupo
        pantalla = Modulo.objects.create(url='/crm/embudo/', nombre='Embudo', orden=1)
        for numero in range(25):
            ModuloGrupo.objects.create(nombre=f'Extra {numero:02d}', icono='fa fa-folder',
                                       prioridad=100 + numero).modulos.add(pantalla)
        primera = self.listar(perfil=CLIENTE)
        self.assertEqual(len(primera.context['listado']), 20)
        self.assertIn(f'?page=2&amp;perfil={CLIENTE}', primera.content.decode())
        segunda = self.listar(perfil=CLIENTE, page=2)
        # 3 secciones propias de Cliente + 25 extra = 28: la segunda página trae 8, todas de Cliente.
        self.assertEqual(len(segunda.context['listado']), 8)
        self.assertNotIn(SECCION_ADMINISTRATIVA, self.nombres(segunda))
        self.assertIn(f'?page=1&amp;perfil={CLIENTE}', segunda.content.decode())


class LeerPantallaTest(SidebarPerfilBase):
    """POST add y change: cada `c_modulos` se lee como JSON y se valida; nunca se evalúa como código."""

    def valores_del_formulario(self):
        """Los `c_modulos` tal como los pinta form.html (árbol de URLs del sistema)."""
        html = self.cliente.get(URL, {'action': 'add'}).content.decode()
        valores = [html_lib.unescape(v) for v in re.findall(r'name="c_modulos"\s+value=\'([^\']*)\'', html)]
        self.assertTrue(valores)
        return valores

    def post(self, action, c_modulos, **extra):
        datos = {'action': action, 'nombre': 'Sección de prueba', 'icono': 'fa fa-folder', 'prioridad': '9',
                 'c_modulos': c_modulos, **extra}
        respuesta = self.cliente.post(URL, datos)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.json()

    def test_add_acepta_el_formato_real_del_formulario(self):
        from seguridad.models import ModuloGrupo
        valores = self.valores_del_formulario()[:3]
        # Las primeras del árbol son catálogos del piso de seguridad: solo pueden ir en una sección de Administrador.
        respuesta = self.post('add', valores, perfil='administrativo')
        self.assertEqual(len(respuesta), 1)
        self.assertFalse(respuesta[0]['error'], respuesta)
        grupo = ModuloGrupo.objects.get(nombre='Sección de prueba')
        self.assertEqual(sorted(grupo.modulos.values_list('url', flat=True)),
                         sorted(json.loads(v)['url'] for v in valores))

    def test_change_acepta_json_y_conserva_el_orden_de_las_que_ya_existen(self):
        # Desde el lote secciones_admin_2 el `orden` del árbol solo se usa al crear una pantalla nueva: reescribirlo en
        # las que ya existen desordenaba el menú.
        valores = [json.dumps({'nombre': 'Conversaciones', 'url': '/whatsapp/conversaciones/', 'orden': 7}),
                   json.dumps({'nombre': 'Nueva', 'url': '/whatsapp/nueva-pantalla/', 'orden': 7})]
        respuesta = self.post('change', valores, pk=str(self.mensajes.pk))
        self.assertFalse(respuesta[0]['error'], respuesta)
        self.assertEqual(self.mensajes.modulos.get(url='/whatsapp/conversaciones/').orden, 1)
        self.assertEqual(self.mensajes.modulos.get(url='/whatsapp/nueva-pantalla/').orden, 7)

    def test_codigo_en_c_modulos_no_se_ejecuta_y_no_se_guarda_nada(self):
        from seguridad.models import Modulo, ModuloGrupo
        maliciosos = [
            "__import__('os').system('x')",
            "__import__('seguridad.models').models.Modulo.objects.create(url='/hack/', nombre='h')",
        ]
        for malicioso in maliciosos:
            with self.subTest(malicioso=malicioso), mock.patch('os.system') as sistema:
                respuesta = self.post('add', [malicioso])
                sistema.assert_not_called()
                self.assertEqual(respuesta, [{'error': True, 'message': respuesta[0]['message']}])
                self.assertIn('formato no válido', respuesta[0]['message'])
        self.assertFalse(Modulo.objects.filter(url='/hack/').exists())
        self.assertFalse(ModuloGrupo.objects.filter(nombre='Sección de prueba').exists())

    def test_change_con_valor_invalido_deshace_todo(self):
        valido = json.dumps({'nombre': 'Conversaciones', 'url': '/whatsapp/conversaciones/', 'orden': 7})
        respuesta = self.post('change', [valido, "__import__('os').system('x')"], pk=str(self.mensajes.pk),
                              nombre='Nombre nuevo')
        self.assertTrue(respuesta[0]['error'])
        self.mensajes.refresh_from_db()
        self.assertEqual(self.mensajes.nombre, 'Mensajes')
        self.assertEqual(self.mensajes.modulos.get(url='/whatsapp/conversaciones/').orden, 1)

    def test_rechaza_formatos_que_no_son_una_pantalla(self):
        from seguridad.view_modulogrupo import leer_pantalla
        invalidos = [
            '', '{roto', '[]', '"texto"', '7', 'null',
            "{'nombre': 'Conversaciones', 'url': '/whatsapp/conversaciones/', 'orden': 1}",
            json.dumps({'nombre': 'A', 'url': '/a/'}),
            json.dumps({'nombre': 'A', 'url': 'a/', 'orden': 1}),
            json.dumps({'nombre': 'A', 'url': ['/a/'], 'orden': 1}),
            json.dumps({'nombre': '', 'url': '/a/', 'orden': 1}),
            json.dumps({'nombre': 'A', 'url': '/a/', 'orden': '1'}),
            json.dumps({'nombre': 'A', 'url': '/a/', 'orden': True}),
            json.dumps({'nombre': 'A', 'url': '/a/', 'orden': 1.5}),
            json.dumps({'nombre': 'A', 'url': '/a/', 'orden': -1}),
            json.dumps({'nombre': 'A', 'url': '/' + 'a' * 100, 'orden': 1}),
            '[' * 100000,
        ]
        for valor in invalidos:
            with self.subTest(valor=valor[:60]), self.assertRaises(ValueError):
                leer_pantalla(valor)
        self.assertEqual(leer_pantalla('{"nombre": "A", "url": "/a/", "orden": 3, "extra": 1}'),
                         {'nombre': 'A', 'url': '/a/', 'orden': 3})
        respuesta = self.post('add', [json.dumps({'nombre': 'A', 'url': '/a/', 'orden': '1'})])
        self.assertTrue(respuesta[0]['error'])
