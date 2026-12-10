"""Árbol de URLs y árbol de grupos (`seguridad/funciones_arbol_url.py`): filtros por perfil y rol, y mover un módulo
de sección desde /seguridad/arbol-de-grupos-url/ (se rompió el 2026-12-09: la plantilla pedía un JavaScript que ya no
existía). Base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_arbol_url
"""
import json
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.http import QueryDict  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

from seguridad import funciones_arbol_url as arbol  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, base_en_memoria  # noqa: E402

URLS_SISTEMA = (
    {'nombre': 'Prueba', 'url': 'prueba/', 'sub_urls': (
        {'nombre': 'Panel', 'url': 'panel/'}, {'nombre': 'Ajustes', 'url': 'ajustes/'},
        {'nombre': 'Plataforma', 'url': 'plataforma/'}, {'nombre': 'Sin módulo', 'url': 'suelta/'})},
    {'nombre': 'Otra', 'url': 'otra/', 'sub_urls': ({'nombre': 'Lista', 'url': 'lista/'},)},
)


class BaseArbol(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        estado = EstadoEnMemoria()
        for nombre in ('get', 'set', 'add', 'delete'):
            parche = mock.patch.object(estado_compartido, nombre, getattr(estado, nombre))
            parche.start()
            self.addCleanup(parche.stop)
        self.panel = Modulo.objects.create(nombre='Panel', url='/prueba/panel/', orden=1, perfil='ambos')
        self.ajustes = Modulo.objects.create(nombre='Ajustes', url='/prueba/ajustes/', orden=2, perfil='cliente')
        self.plataforma = Modulo.objects.create(nombre='Plataforma', url='/prueba/plataforma/', orden=1,
                                                perfil='administrativo')
        self.lista = Modulo.objects.create(nombre='Lista', url='/otra/lista/', orden=3, perfil='cliente')
        self.apagado = Modulo.objects.create(nombre='Apagado', url='/otra/lista/', orden=9, perfil='administrativo',
                                             status=False)
        self.normal = ModuloGrupo.objects.create(nombre='Normal', icono='fa fa-home', prioridad=1, perfil='cliente')
        self.normal.modulos.add(self.panel, self.ajustes, self.lista, self.apagado)
        self.admin_sec = ModuloGrupo.objects.create(nombre='Técnico', icono='fa fa-server', prioridad=2,
                                                    perfil='administrativo')
        self.admin_sec.modulos.add(self.plataforma)
        self.vieja = ModuloGrupo.objects.create(nombre='Vieja', icono='fa fa-home', prioridad=3, status=False)
        self.vieja.modulos.add(self.lista)
        self.cliente_rol = Group.objects.create(name='Cliente')
        self.soporte_rol = Group.objects.create(name='Soporte')
        self.baja_rol = Group.objects.create(name='Dado de baja')
        for grupo, modulos in ((self.cliente_rol, (self.panel, self.ajustes, self.lista)),
                               (self.soporte_rol, (self.panel, self.plataforma, self.apagado)),
                               (self.baja_rol, (self.ajustes,))):
            rol, _ = GroupModulo.objects.get_or_create(group=grupo)
            rol.modulos.add(*modulos)
        GroupModulo.objects.filter(group=self.baja_rol).update(status=False)

    @staticmethod
    def filtros(**valores):
        consulta = QueryDict(mutable=True)
        for clave, valor in valores.items():
            consulta[clave] = str(valor)
        return arbol.leer_filtros(consulta)


class FiltrosTest(BaseArbol):
    def test_leer_filtros_descarta_valores_que_no_existen(self):
        filtros = self.filtros(perfil='otro', rol='abc', criterio='  pan ')
        self.assertEqual((filtros['perfil'], filtros['rol'], filtros['criterio']), ('', 0, 'pan'))
        self.assertFalse(arbol.hay_filtros(self.filtros()))
        self.assertEqual(self.filtros(perfil='ambos', rol=self.cliente_rol.id)['perfil'], 'ambos')

    def test_roles_por_modulo_solo_roles_y_modulos_activos(self):
        roles = arbol.roles_por_modulo()
        self.assertEqual([r['nombre'] for r in roles[self.panel.id]], ['Cliente', 'Soporte'])
        self.assertEqual([r['nombre'] for r in roles[self.ajustes.id]], ['Cliente'])
        self.assertNotIn(self.apagado.id, roles)
        self.assertEqual([r['nombre'] for r in arbol.roles_disponibles()], ['Cliente', 'Soporte'])

    def test_arbol_urls_sin_filtros_muestra_todo_con_perfil_y_roles(self):
        apps = arbol.arbol_urls(self.filtros(), URLS_SISTEMA)
        entradas = {e.url: e for e in apps[0].entradas}
        self.assertEqual(list(entradas), ['/prueba/panel/', '/prueba/ajustes/', '/prueba/plataforma/', '/prueba/suelta/'])
        self.assertEqual([p['nombre'] for p in entradas['/prueba/panel/'].perfiles], ['Ambos'])
        self.assertEqual([r['nombre'] for r in entradas['/prueba/panel/'].roles], ['Cliente', 'Soporte'])
        self.assertEqual(entradas['/prueba/suelta/'].modulos, [])
        lista = apps[1].entradas[0]
        self.assertEqual([m['id'] for m in lista.modulos], [self.lista.id])

    def test_arbol_urls_filtra_por_perfil_exacto(self):
        apps = arbol.arbol_urls(self.filtros(perfil='cliente'), URLS_SISTEMA)
        self.assertEqual([e.url for app in apps for e in app.entradas], ['/prueba/ajustes/', '/otra/lista/'])
        apps = arbol.arbol_urls(self.filtros(perfil='administrativo'), URLS_SISTEMA)
        self.assertEqual([e.url for app in apps for e in app.entradas], ['/prueba/plataforma/'])
        self.assertEqual([app.nombre for app in apps], ['Prueba'])

    def test_arbol_urls_filtra_por_rol_aplicacion_y_texto(self):
        apps = arbol.arbol_urls(self.filtros(rol=self.soporte_rol.id), URLS_SISTEMA)
        self.assertEqual([e.url for app in apps for e in app.entradas], ['/prueba/panel/', '/prueba/plataforma/'])
        apps = arbol.arbol_urls(self.filtros(rol=self.baja_rol.id), URLS_SISTEMA)
        self.assertEqual(apps, [])
        apps = arbol.arbol_urls(self.filtros(app='otra/'), URLS_SISTEMA)
        self.assertEqual([app.nombre for app in apps], ['Otra'])
        apps = arbol.arbol_urls(self.filtros(criterio='SUELTA'), URLS_SISTEMA)
        self.assertEqual([e.url for app in apps for e in app.entradas], ['/prueba/suelta/'])

    def test_arbol_urls_no_modifica_el_diccionario(self):
        antes = json.dumps(URLS_SISTEMA, sort_keys=True)
        arbol.arbol_urls(self.filtros(perfil='cliente'), URLS_SISTEMA)
        self.assertEqual(json.dumps(URLS_SISTEMA, sort_keys=True), antes)

    def test_arbol_grupos_sin_filtros_solo_secciones_y_modulos_activos(self):
        bloques, para_mover = arbol.arbol_grupos(self.filtros())
        self.assertEqual([b.nombre for b in bloques], ['Normal', 'Técnico'])
        self.assertEqual([e.nombre for e in bloques[0].entradas], ['Panel', 'Ajustes', 'Lista'])
        self.assertEqual(bloques[0].perfil['nombre'], 'Cliente')
        self.assertEqual(bloques[0].entradas[0].perfil['nombre'], 'Ambos')
        self.assertEqual([s['nombre'] for s in para_mover], ['Normal', 'Técnico'])

    def test_arbol_grupos_filtra_por_perfil_de_la_seccion_y_por_rol(self):
        bloques, para_mover = arbol.arbol_grupos(self.filtros(perfil='administrativo'))
        self.assertEqual([b.nombre for b in bloques], ['Técnico'])
        self.assertEqual(len(para_mover), 2)
        bloques, _ = arbol.arbol_grupos(self.filtros(rol=self.soporte_rol.id))
        self.assertEqual([(b.nombre, [e.nombre for e in b.entradas]) for b in bloques],
                         [('Normal', ['Panel']), ('Técnico', ['Plataforma'])])
        self.assertEqual(bloques[0].total, 3)
        bloques, _ = arbol.arbol_grupos(self.filtros(rol=self.cliente_rol.id, perfil='administrativo'))
        self.assertEqual(bloques, [])

    def test_arbol_grupos_con_consultas_fijas(self):
        with self.assertNumQueries(3):
            arbol.arbol_grupos(self.filtros(rol=self.cliente_rol.id))

    def test_leer_cambios_descarta_ids_invalidos_y_rechaza_json_roto(self):
        cambios = arbol.leer_cambios(['{"pk_destino": 2, "pk_modulo": 5, "orden": 1}',
                                      '{"pk_destino": 0, "pk_modulo": 5, "orden": 1}', '{"pk_destino": "x"}'])
        self.assertEqual(cambios, [{'pk_destino': 2, 'pk_modulo': 5, 'orden': 1}])
        for roto in ('no es json', '[1]'):
            with self.assertRaises(ValueError):
                arbol.leer_cambios(['{"pk_destino": 2, "pk_modulo": 5, "orden": 1}', roto])


class PantallasTest(BaseArbol):
    def setUp(self):
        super().setUp()
        from autenticacion.models import PerfilAdministrativo, Usuario
        admin = Usuario.objects.create(username='admin_arbol_url', is_superuser=True, is_staff=True,
                                       bienvenida_vista=True)
        PerfilAdministrativo.objects.create(usuario=admin)
        self.admin = admin
        self.cliente = Client()
        self.cliente.force_login(admin)

    def test_arbol_de_grupos_pinta_filtros_y_mover(self):
        respuesta = self.cliente.get('/seguridad/arbol-de-grupos-url/', {'rol': self.soporte_rol.id})
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertNotIn('listado_arbol.js', html)
        self.assertIn('/static/js/seguridad/arbol_modulos.js', html)
        self.assertIn('id="am-form-mover"', html)
        self.assertIn('id="am-secciones"', html)
        self.assertIn(f'<option value="{self.soporte_rol.id}" selected>Soporte</option>', html)
        self.assertIn(f'data-seccion="{self.admin_sec.id}"', html)
        self.assertNotIn('>Ajustes</span>', html)
        self.assertTrue(os.path.exists('static/js/seguridad/arbol_modulos.js'))

    def test_arbol_de_url_pinta_perfil_roles_y_filtros(self):
        respuesta = self.cliente.get('/seguridad/arbol-de-url/', {'perfil': 'administrativo'})
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn('<option value="administrativo" selected>Administrador</option>', html)
        self.assertNotIn('Sin módulo', html.split('am-filtros', 2)[-1])

    def test_mover_cambia_las_tablas_y_audita(self):
        from seguridad.models import GroupModulo, ModuloGrupo
        roles_antes = sorted(GroupModulo.objects.get(group=self.cliente_rol).modulos.values_list('id', flat=True))
        with mock.patch('seguridad.view_arbol_modulogrupo.log') as log:
            respuesta = self.cliente.post('/seguridad/arbol-de-grupos-url/', {
                'action': 'cambiar_lugar_grupo',
                'c_modulos': [json.dumps({'pk_destino': self.admin_sec.id, 'pk_modulo': self.ajustes.id, 'orden': 5})]})
        self.assertRedirects(respuesta, '/seguridad/arbol-de-grupos-url/', fetch_redirect_response=False)
        self.assertEqual(set(ModuloGrupo.objects.filter(modulos=self.ajustes, status=True).values_list('id', flat=True)),
                         {self.admin_sec.id})
        self.ajustes.refresh_from_db()
        self.assertEqual(self.ajustes.orden, 5)
        self.assertEqual(self.ajustes.usuario_modificacion_id, self.admin.id)
        log.assert_called_once()
        self.assertIn('Ajustes', log.call_args[0][0])
        self.assertIn('Técnico', log.call_args[0][0])
        self.assertEqual(log.call_args[1]['obj'], self.ajustes.id)
        self.assertEqual(sorted(GroupModulo.objects.get(group=self.cliente_rol).modulos.values_list('id', flat=True)),
                         roles_antes)

    def test_mover_sin_cambios_o_a_seccion_inactiva_no_audita(self):
        with mock.patch('seguridad.view_arbol_modulogrupo.log') as log:
            self.cliente.post('/seguridad/arbol-de-grupos-url/', {'action': 'cambiar_lugar_grupo', 'c_modulos': [
                json.dumps({'pk_destino': self.normal.id, 'pk_modulo': self.panel.id, 'orden': 1}),
                json.dumps({'pk_destino': self.vieja.id, 'pk_modulo': self.panel.id, 'orden': 1}),
                json.dumps({'pk_destino': self.normal.id, 'pk_modulo': self.apagado.id, 'orden': 1})]})
        log.assert_not_called()
        self.assertTrue(self.normal.modulos.filter(pk=self.panel.pk).exists())

    def test_json_roto_no_guarda_nada_del_lote(self):
        from seguridad.models import ModuloGrupo
        valido = json.dumps({'pk_destino': self.admin_sec.id, 'pk_modulo': self.ajustes.id, 'orden': 5})
        with mock.patch('seguridad.view_arbol_modulogrupo.log') as log:
            respuesta = self.cliente.post('/seguridad/arbol-de-grupos-url/', {
                'action': 'cambiar_lugar_grupo', 'c_modulos': [valido, '{roto']})
        self.assertEqual(respuesta.status_code, 302)
        log.assert_not_called()
        self.assertEqual(set(ModuloGrupo.objects.filter(modulos=self.ajustes, status=True).values_list('id', flat=True)),
                         {self.normal.id})
