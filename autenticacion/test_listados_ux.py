"""Listados de Administrativos y Clientes (lote usuarios_personas_ux): orden por columnas en lista blanca, fecha de
ingreso con «Nuevo», filtro de acceso, acciones por AJAX, «Roles y permisos» y «Dar acceso como Cliente».

    correr_pruebas.py autenticacion.test_listados_ux
"""
import json
import re
from datetime import timedelta
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.test import Client, RequestFactory, TestCase
from django.utils import timezone

_entorno = {}
PERSONAS = '/autenticacion/personas/'
USUARIOS = '/autenticacion/usuario/'
RUTAS = (PERSONAS, USUARIOS)


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class Base(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        cache.clear()
        sin_redis = mock.patch('whatsapp.estado_compartido._conexion', side_effect=ConnectionError('sin redis'))
        sin_redis.start()
        self.addCleanup(sin_redis.stop)
        correo = mock.patch('core.email_config.send_html_mail')
        correo.start()
        self.addCleanup(correo.stop)
        self.Usuario = Usuario
        self.jefe = Usuario.objects.create_user(username='jefe', email='jefe@ejemplo.test', password='x',
                                                first_name='Jefe', last_name='Plataforma',
                                                is_superuser=True, is_staff=True)
        self.admin = self.cliente_para(self.jefe)

    def cliente_para(self, usuario):
        from seguridad import perfiles
        cliente = Client()
        cliente.force_login(usuario)
        sesion = cliente.session
        sesion[perfiles.CLAVE_SESION] = perfiles.ADMINISTRATIVO
        sesion.save()
        return cliente

    def crear(self, username, nombres, apellidos, dias, ambos=True, **extra):
        from autenticacion.models import PerfilAdministrativo, PerfilPersona
        usuario = self.Usuario.objects.create_user(username=username, email=username + '@ejemplo.test',
                                                   password='Clave-Larga-2026', first_name=nombres,
                                                   last_name=apellidos, **extra)
        self.Usuario.objects.filter(pk=usuario.pk).update(date_joined=timezone.now() - timedelta(days=dias))
        PerfilPersona.objects.create(usuario=usuario)
        if ambos:
            PerfilAdministrativo.objects.create(usuario=usuario)
        usuario.refresh_from_db()
        return usuario

    def pks(self, ruta, **params):
        if ruta == USUARIOS and 'ver' not in params:
            params['ver'] = 'todos'
        respuesta = self.admin.get(ruta, params)
        self.assertEqual(respuesta.status_code, 200, ruta)
        return [u.pk for u in respuesta.context['listado']], respuesta

    def post(self, ruta, cliente=None, **datos):
        respuesta = (cliente or self.admin).post(ruta, datos)
        cuerpo = json.loads(respuesta.content)
        return respuesta, (cuerpo[0] if isinstance(cuerpo, list) else cuerpo)


class OrdenTest(Base):
    def setUp(self):
        super().setUp()
        self.ana = self.crear('ana', 'Ana', 'Zapata', 1)
        self.bruno = self.crear('bruno', 'Bruno', '', 10)
        self.carla = self.crear('carla', 'Carla', 'Andrade', 3)
        self.diego = self.crear('diego', 'Diego', 'Mora', 40)

    def test_orden_por_defecto_ingreso_descendente(self):
        for ruta in RUTAS:
            pks, respuesta = self.pks(ruta)
            self.assertEqual(pks, [self.ana.pk, self.carla.pk, self.bruno.pk, self.diego.pk], ruta)
            self.assertFalse(respuesta.context['orden_explicito'])

    def test_cada_orden_ascendente_y_descendente(self):
        esperado = {
            ('ingreso', 'asc'): [self.diego, self.bruno, self.carla, self.ana],
            ('ingreso', 'desc'): [self.ana, self.carla, self.bruno, self.diego],
            ('nombres', 'asc'): [self.ana, self.bruno, self.carla, self.diego],
            ('nombres', 'desc'): [self.diego, self.carla, self.bruno, self.ana],
            ('apellidos', 'asc'): [self.carla, self.diego, self.ana, self.bruno],
            ('apellidos', 'desc'): [self.ana, self.diego, self.carla, self.bruno],
        }
        for ruta in RUTAS:
            for (orden, direccion), usuarios in esperado.items():
                pks, respuesta = self.pks(ruta, orden=orden, dir=direccion)
                self.assertEqual(pks, [u.pk for u in usuarios], (ruta, orden, direccion))
                html = respuesta.content.decode()
                self.assertIn('aria-current="true"', html)
                self.assertIn('▲' if direccion == 'asc' else '▼', html)
                self.assertIn('<input type="hidden" name="orden" value="{}">'.format(orden), html)

    def test_orden_anterior_orderby_sigue_funcionando(self):
        pks, _ = self.pks(PERSONAS, orderby='1')
        self.assertEqual(pks, [self.carla.pk, self.diego.pk, self.ana.pk, self.bruno.pk])

    def test_parametros_fuera_de_lista_blanca_dan_el_orden_por_defecto(self):
        defecto = [self.ana.pk, self.carla.pk, self.bruno.pk, self.diego.pk]
        for params in ({'orden': 'password', 'dir': 'asc'}, {'orden': 'nombres', 'dir': 'asc;DROP TABLE x'},
                       {'orden': '<script>alert(1)</script>', 'dir': 'desc'}, {'orden': '-date_joined'},
                       {'orden': 'last_name', 'dir': 'asc'}):
            for ruta in RUTAS:
                pks, respuesta = self.pks(ruta, **params)
                self.assertEqual(pks, defecto, (ruta, params))
                self.assertFalse(respuesta.context['orden_explicito'])
                self.assertNotIn('<script>alert(1)', respuesta.content.decode())
                self.assertNotIn('&orden=', respuesta.context['url_vars'])
                self.assertNotIn('&dir=', respuesta.context['url_vars'])

    def test_cabeceras_alternan_la_direccion(self):
        _, respuesta = self.pks(PERSONAS, orden='apellidos', dir='asc')
        cabeceras = {c['clave']: c for c in respuesta.context['cabeceras_orden']}
        self.assertTrue(cabeceras['apellidos']['activo'])
        self.assertTrue(cabeceras['apellidos']['href'].startswith('?orden=apellidos&dir=desc'))
        self.assertTrue(cabeceras['nombres']['href'].startswith('?orden=nombres&dir=asc'))
        self.assertTrue(cabeceras['ingreso']['href'].startswith('?orden=ingreso&dir=desc'))

    def test_fecha_de_ingreso_visible_y_nuevo_solo_ultimos_7_dias(self):
        for ruta in RUTAS:
            _, respuesta = self.pks(ruta)
            html = respuesta.content.decode()
            self.assertIn(self.ana.date_joined.strftime('%d/%m/%Y %H:%M'), html)
            self.assertIn(self.diego.date_joined.strftime('%d/%m/%Y %H:%M'), html)
            self.assertEqual(html.count('<span class="badge fc-etiqueta-nuevo">Nuevo</span>'), 2, ruta)
            self.assertEqual(html.count('fc-ingreso fc-ingreso-reciente'), 2, ruta)
            tarjeta_diego = html[html.index('diego@ejemplo.test') - 6000:html.index('diego@ejemplo.test')]
            self.assertNotIn('fc-etiqueta-nuevo', tarjeta_diego[tarjeta_diego.rindex('fc-ingreso'):])


class PaginacionTest(Base):
    def setUp(self):
        super().setUp()
        self.zetas = [self.crear('zeta{:02d}'.format(i), 'Zeta{:02d}'.format(i), 'Prueba', i % 9) for i in range(25)]
        self.crear('otro', 'Otro', 'Fuera', 0)

    def test_paginacion_conserva_orden_y_criterio(self):
        for ruta in RUTAS:
            pagina1, respuesta = self.pks(ruta, criterio='Zeta', orden='nombres', dir='desc')
            pagina2, _ = self.pks(ruta, criterio='Zeta', orden='nombres', dir='desc', page=2)
            self.assertEqual(len(pagina1), 20)
            self.assertEqual(pagina1 + pagina2, [u.pk for u in reversed(self.zetas)], ruta)
            html = respuesta.content.decode()
            ver = '&amp;ver=todos' if ruta == USUARIOS else ''
            self.assertIn('href="?page=2&amp;criterio=Zeta{}&amp;orden=nombres&amp;dir=desc"'.format(ver), html)
            self.assertIn('href="?orden=apellidos&amp;dir=asc&amp;criterio=Zeta{}"'.format(ver), html)
            self.assertTrue(respuesta.context['dict_url_vars'].startswith('dict_url_vars='), ruta)

    def test_editar_vuelve_al_mismo_orden_y_pagina(self):
        from core.funciones import get_decrypt
        _, respuesta = self.pks(PERSONAS, criterio='Zeta', orden='nombres', dir='desc', page=2)
        cifrado = respuesta.context['dict_url_vars'].split('=', 1)[1]
        guardado = json.loads(get_decrypt(cifrado)[1])[PERSONAS]
        self.assertEqual(guardado, '&criterio=Zeta&orden=nombres&dir=desc&page=2')


class AccesoTest(Base):
    def setUp(self):
        super().setUp()
        self.asesores = Group.objects.create(name='Asesores')
        self.marketing = Group.objects.create(name='Marketing')
        self.cliente_rol = Group.objects.create(name='Cliente')
        self.administrador = Group.objects.create(name='Administrador')
        self.solo_asesor = self.crear('solo', 'Solo', 'Asesor', 2, is_staff=False)
        self.solo_asesor.groups.add(self.asesores)
        self.mixto = self.crear('mixto', 'Mixto', 'Roles', 5, is_staff=True)
        self.mixto.groups.add(self.asesores, self.marketing)
        self.sin_rol = self.crear('sinrol', 'Sin', 'Rol', 6, is_staff=True)
        self.inactivo = self.crear('inactivo', 'Ina', 'Ctivo', 7, is_staff=False, is_active=False)

    def test_filtros_de_acceso(self):
        for ruta in RUTAS:
            self.assertEqual(self.pks(ruta, acceso='sin_acceso')[0], [self.solo_asesor.pk], ruta)
            self.assertEqual(set(self.pks(ruta, acceso='sin_rol')[0]), {self.sin_rol.pk, self.inactivo.pk}, ruta)
            self.assertEqual(self.pks(ruta, acceso='solo_asesores')[0], [self.solo_asesor.pk], ruta)
            self.assertEqual(len(self.pks(ruta, acceso='cualquiera')[0]), 4, ruta)

    def test_etiqueta_y_boton_directo_en_la_fila(self):
        for ruta in RUTAS:
            html = self.pks(ruta)[1].content.decode()
            self.assertEqual(html.count('Sin acceso al panel</span>'), 1, ruta)
            self.assertEqual(html.count('data-fc-accion="dar_acceso_cliente" data-pk="{}"'.format(self.solo_asesor.pk)), 1)
            self.assertEqual(html.count('data-fc-accion="dar_acceso_cliente"'), 1, ruta)

    def test_cambio_masivo_respeta_el_filtro_de_acceso(self):
        _, cuerpo = self.post(USUARIOS, action='change_password_masivo', password='Clave-Masiva-2026',
                              filtros_qs='?acceso=sin_acceso')
        self.assertFalse(cuerpo['error'])
        self.solo_asesor.refresh_from_db()
        self.mixto.refresh_from_db()
        self.assertTrue(self.solo_asesor.check_password('Clave-Masiva-2026'))
        self.assertFalse(self.mixto.check_password('Clave-Masiva-2026'))


class DarAccesoClienteTest(AccesoTest):
    def test_deja_staff_y_cliente_y_quita_asesores_si_era_el_unico(self):
        antes = LogEntry.objects.count()
        _, cuerpo = self.post(PERSONAS, action='dar_acceso_cliente', pk=self.solo_asesor.pk)
        self.assertFalse(cuerpo['error'], cuerpo)
        self.solo_asesor.refresh_from_db()
        self.assertTrue(self.solo_asesor.is_staff)
        self.assertFalse(self.solo_asesor.is_superuser)
        self.assertEqual(set(self.solo_asesor.groups.values_list('name', flat=True)), {'Cliente'})
        self.assertTrue(self.solo_asesor.perfilpersona_set.filter(status=True).exists())
        self.assertEqual(LogEntry.objects.count(), antes + 1)
        self.assertIn('como Cliente', LogEntry.objects.latest('id').change_message)

    def test_conserva_asesores_si_tenia_otros_roles(self):
        self.Usuario.objects.filter(pk=self.mixto.pk).update(is_staff=False)
        self.post(USUARIOS, action='dar_acceso_cliente', pk=self.mixto.pk)
        self.assertEqual(set(self.mixto.groups.values_list('name', flat=True)), {'Asesores', 'Marketing', 'Cliente'})

    def test_no_aplica_a_administracion_ni_sin_rol_cliente(self):
        self.mixto.groups.add(self.administrador)
        _, cuerpo = self.post(PERSONAS, action='dar_acceso_cliente', pk=self.mixto.pk)
        self.assertTrue(cuerpo['error'])
        self.cliente_rol.delete()
        _, cuerpo = self.post(PERSONAS, action='dar_acceso_cliente', pk=self.solo_asesor.pk)
        self.assertTrue(cuerpo['error'])
        self.assertIn('Cliente', cuerpo['message'])
        self.solo_asesor.refresh_from_db()
        self.assertFalse(self.solo_asesor.is_staff)


class RolesPermisosTest(Base):
    def setUp(self):
        super().setUp()
        from seguridad.models import GroupModulo, Modulo
        self.administrador = Group.objects.create(name='Administrador')
        self.marketing = Group.objects.create(name='Marketing')
        self.soporte = Group.objects.create(name='Soporte')
        modulos = [Modulo.objects.create(url=url, nombre=url) for url in RUTAS]
        for grupo in (self.administrador, self.soporte):
            GroupModulo.objects.get_or_create(group=grupo)[0].modulos.set(modulos)
        self.objetivo = self.crear('objetivo', 'Obje', 'Tivo', 2, is_staff=False)
        self.gestor = self.crear('gestor', 'Gestor', 'Admin', 20, is_staff=True)
        self.gestor.groups.add(self.administrador)
        self.soporte_usuario = self.crear('soporte', 'Sopo', 'Rte', 20, is_staff=True)
        self.soporte_usuario.groups.add(self.soporte)
        self.permiso = Permission.objects.get(codename='view_usuario')

    def test_modal_muestra_roles_y_permisos_en_espanol_con_buscador(self):
        for ruta in RUTAS:
            respuesta = self.admin.get(ruta, {'action': 'roles_permisos', 'pk': self.objetivo.pk})
            cuerpo = json.loads(respuesta.content)
            self.assertTrue(cuerpo['result'], ruta)
            self.assertIn('Marketing', cuerpo['data'])
            self.assertIn('data-fc-buscar-permiso', cuerpo['data'])
            self.assertIn('Ver ', cuerpo['data'])
            self.assertIn('name="is_staff"', cuerpo['data'])
            self.assertNotIn('is_superuser', cuerpo['data'])

    def test_guarda_roles_permisos_y_acceso_sin_dar_superusuario(self):
        antes = LogEntry.objects.count()
        _, cuerpo = self.post(USUARIOS, action='roles_permisos', pk=self.objetivo.pk, grupos=[self.marketing.pk],
                              permisos=[self.permiso.pk], is_staff='on', is_superuser='on')
        self.assertFalse(cuerpo['error'], cuerpo)
        self.objetivo.refresh_from_db()
        self.assertTrue(self.objetivo.is_staff)
        self.assertFalse(self.objetivo.is_superuser)
        self.assertEqual(list(self.objetivo.groups.all()), [self.marketing])
        self.assertEqual(list(self.objetivo.user_permissions.all()), [self.permiso])
        self.assertEqual(LogEntry.objects.count(), antes + 1)
        self.assertIn('roles agregados: Marketing', LogEntry.objects.latest('id').change_message)
        self.post(PERSONAS, action='roles_permisos', pk=self.objetivo.pk)
        self.objetivo.refresh_from_db()
        self.assertFalse(self.objetivo.is_staff)
        self.assertEqual(self.objetivo.groups.count(), 0)
        self.assertEqual(self.objetivo.user_permissions.count(), 0)

    def test_rol_administrador_pide_confirmacion(self):
        _, cuerpo = self.post(USUARIOS, action='roles_permisos', pk=self.objetivo.pk,
                              grupos=[self.administrador.pk], is_staff='on')
        self.assertTrue(cuerpo['error'])
        self.assertEqual(cuerpo['confirmar'], 'administrador')
        self.assertFalse(self.objetivo.groups.exists())
        _, cuerpo = self.post(USUARIOS, action='roles_permisos', pk=self.objetivo.pk,
                              grupos=[self.administrador.pk], is_staff='on', confirmar_administrador='1')
        self.assertFalse(cuerpo['error'])
        self.assertTrue(self.objetivo.groups.filter(pk=self.administrador.pk).exists())

    def test_nadie_se_quita_a_si_mismo_el_rol_ni_el_acceso(self):
        gestor = self.cliente_para(self.gestor)
        respuesta, cuerpo = self.post(USUARIOS, cliente=gestor, action='roles_permisos', pk=self.gestor.pk,
                                      grupos=[self.marketing.pk], is_staff='on')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(cuerpo['error'])
        self.assertIn('rol Administrador', cuerpo['message'])
        _, cuerpo = self.post(USUARIOS, cliente=gestor, action='roles_permisos', pk=self.gestor.pk,
                              grupos=[self.administrador.pk])
        self.assertTrue(cuerpo['error'])
        self.assertIn('acceso al panel', cuerpo['message'])
        self.gestor.refresh_from_db()
        self.assertTrue(self.gestor.is_staff)
        self.assertTrue(self.gestor.groups.filter(pk=self.administrador.pk).exists())

    def test_administrador_no_superusuario_no_cambia_a_un_superusuario(self):
        gestor = self.cliente_para(self.gestor)
        _, cuerpo = self.post(USUARIOS, cliente=gestor, action='roles_permisos', pk=self.jefe.pk,
                              grupos=[self.marketing.pk], is_staff='on')
        self.assertTrue(cuerpo['error'])
        self.assertFalse(self.jefe.groups.exists())

    def test_solo_el_administrador_de_la_plataforma(self):
        soporte = self.cliente_para(self.soporte_usuario)
        for ruta in RUTAS:
            for accion in ('roles_permisos', 'dar_acceso_cliente'):
                respuesta = soporte.post(ruta, {'action': accion, 'pk': self.objetivo.pk,
                                                'grupos': [self.administrador.pk], 'is_staff': 'on',
                                                'confirmar_administrador': '1'})
                self.assertEqual(respuesta.status_code, 403, (ruta, accion))
            respuesta = soporte.get(ruta, {'action': 'roles_permisos', 'pk': self.objetivo.pk})
            self.assertNotIn('data-fc-buscar-permiso', respuesta.content.decode())
        self.objetivo.refresh_from_db()
        self.assertFalse(self.objetivo.is_staff)
        self.assertFalse(self.objetivo.groups.exists())

    def test_la_compuerta_propia_niega_sin_pasar_por_la_vista(self):
        from autenticacion import gestion_listados
        peticion = RequestFactory().post(USUARIOS, {'action': 'roles_permisos', 'pk': self.objetivo.pk, 'is_staff': 'on'})
        peticion.user = self.soporte_usuario
        respuesta = gestion_listados.atender_post(peticion, 'roles_permisos', self.Usuario)
        self.assertEqual(respuesta.status_code, 403)
        self.objetivo.refresh_from_db()
        self.assertFalse(self.objetivo.is_staff)


class AccionesAjaxTest(Base):
    def setUp(self):
        super().setUp()
        self.persona = self.crear('persona', "Ana", "O'Brien", 2, is_staff=True)

    def test_acciones_de_fila_responden_json_sin_mensajes_en_cola(self):
        for ruta in RUTAS:
            respuesta, cuerpo = self.post(ruta, action='change_password', pk=self.persona.pk,
                                          password='Nueva-Clave-Segura-26')
            self.assertEqual(respuesta.status_code, 200, ruta)
            self.assertEqual(respuesta['Content-Type'], 'application/json')
            self.assertFalse(cuerpo['error'])
            self.assertIn('Contraseña de', cuerpo['message'])
            self.persona.refresh_from_db()
            self.assertTrue(self.persona.check_password('Nueva-Clave-Segura-26'))
            self.assertTrue(self.persona.cambio_clave)
            _, cuerpo = self.post(ruta, action='change_password', pk=self.persona.pk, password='12345678')
            self.assertTrue(cuerpo['error'])
            _, cuerpo = self.post(ruta, action='delete', id=self.persona.pk)
            self.assertEqual(cuerpo, {'error': False, 'message': 'Usuario desactivado.'})
            _, cuerpo = self.post(ruta, action='activate', id=self.persona.pk)
            self.assertFalse(cuerpo['error'])
            self.assertEqual(cuerpo['message'], 'Usuario activado.')
            siguiente = self.admin.get(ruta)
            self.assertEqual(list(siguiente.context['messages']), [], ruta)

    def test_la_clave_no_queda_en_el_registro(self):
        self.post(PERSONAS, action='change_password', pk=self.persona.pk, password='Nueva-Clave-Segura-26')
        self.assertFalse(LogEntry.objects.filter(change_message__contains='Nueva-Clave-Segura-26').exists())

    def test_plantillas_usan_ajax_y_conservan_enlace_de_clave(self):
        from public import registro_seguro
        self.Usuario.objects.filter(pk=self.persona.pk).update(password='!sin-clave')
        for ruta in RUTAS:
            html = self.pks(ruta)[1].content.decode()
            self.assertNotIn('onclick="cambiarcontrasena(', html)
            self.assertNotIn('onclick="eliminarajax(', html)
            self.assertNotIn('togglePassword', html)
            self.assertIn('data-enlace-clave="{}"'.format(self.persona.pk), html)
            self.assertIn('data-nombre="Ana O&#x27;Brien"', html)
            self.assertIn('<input type="text" name="password" id="fc-clave-nueva"', html)
            self.assertIn('data-fc-copiar="fc-clave-nueva"', html)
            self.assertIn('Mínimo {} caracteres'.format(registro_seguro.LARGO_MINIMO_CLAVE), html)
            scripts = re.findall(r'<script src="(/static/js/[^"]+)"', html)
            forms_js = scripts.index('/static/js/forms.js?version=5')
            self.assertEqual(scripts[forms_js + 1], '/static/js/autenticacion/enlace_clave.js?v1.0')
            self.assertEqual(scripts[forms_js + 2], '/static/js/autenticacion/listado_acciones.js?v1.1')
            self.assertIn('/static/css/autenticacion/listados.css?v1.0', html)
            self.assertIn('id="fc-listado-usuarios"', html)


class AdministrativosYPerfilesTest(Base):
    def setUp(self):
        from autenticacion.models import PerfilAdministrativo
        super().setUp()
        from seguridad.models import GroupModulo, Modulo
        self.administrador = Group.objects.create(name='Administrador')
        self.cliente_rol = Group.objects.create(name='Cliente')
        self.asesores = Group.objects.create(name='Asesores')
        GroupModulo.objects.get_or_create(group=self.administrador)[0].modulos.set(
            [Modulo.objects.create(url=url, nombre=url) for url in RUTAS])
        PerfilAdministrativo.objects.create(usuario=self.jefe)
        self.gestor = self.crear('gestor', 'Gestor', 'Admin', 20, is_staff=True)
        self.gestor.groups.add(self.administrador)
        self.cliente_panel = self.crear('clientepanel', 'Clara', 'Cliente', 4, is_staff=True)
        self.cliente_panel.groups.add(self.cliente_rol)
        self.asesor = self.crear('asesor', 'Ases', 'Or', 6, is_staff=True)
        self.asesor.groups.add(self.asesores)

    def test_administrativos_por_defecto_solo_administradores_reales(self):
        pks, respuesta = self.pks(USUARIOS, ver='')
        self.assertEqual(set(pks), {self.jefe.pk, self.gestor.pk})
        self.assertEqual(respuesta.context['ver'], 'administradores')
        self.assertEqual(set(self.pks(USUARIOS, ver='todos')[0]),
                         {self.jefe.pk, self.gestor.pk, self.cliente_panel.pk, self.asesor.pk})
        self.assertEqual(set(self.pks(USUARIOS, ver='<b>')[0]), {self.jefe.pk, self.gestor.pk})
        self.assertEqual(set(self.pks(USUARIOS, ver='', acceso='solo_asesores')[0]), {self.asesor.pk})

    def test_exportar_y_masivo_siguen_lo_que_se_ve(self):
        html = self.pks(USUARIOS, ver='')[1].content.decode()
        self.assertIn('?action=exportar_excel&ver=administradores', html)
        self.assertIn("window.location.search + '&ver=administradores'", html)
        _, cuerpo = self.post(USUARIOS, action='change_password_masivo', password='Clave-Masiva-2026',
                              filtros_qs='&ver=administradores')
        self.assertFalse(cuerpo['error'], cuerpo)
        for usuario, cambiada in ((self.gestor, True), (self.cliente_panel, False), (self.asesor, False)):
            usuario.refresh_from_db()
            self.assertEqual(usuario.check_password('Clave-Masiva-2026'), cambiada, usuario.username)

    def test_etiquetas_de_tipo_de_cuenta_sin_consultas_por_fila(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        html = self.pks(USUARIOS)[1].content.decode()
        for clase, texto in (('administrador', 'Administrador'), ('cliente', 'Cliente'), ('panel', 'Solo panel')):
            self.assertIn('<span class="badge fc-cuenta fc-cuenta-{}">{}</span>'.format(clase, texto), html)
        self.assertIn('<span class="fc-id">ID {}</span>'.format(self.asesor.pk), html)
        with CaptureQueriesContext(connection) as pocas:
            self.pks(USUARIOS)
        for i in range(6):
            self.crear('extra{}'.format(i), 'Extra', 'Fila', 8, is_staff=True).groups.add(self.asesores)
        with CaptureQueriesContext(connection) as muchas:
            self.pks(USUARIOS)
        self.assertEqual(len(muchas), len(pocas))

    def test_buscar_por_id(self):
        for ruta in RUTAS:
            self.assertEqual(self.pks(ruta, criterio=str(self.asesor.pk))[0], [self.asesor.pk], ruta)
            self.assertEqual(self.pks(ruta, criterio='#{}'.format(self.asesor.pk))[0], [self.asesor.pk], ruta)
            self.assertEqual(self.pks(ruta, criterio='9' * 30)[0], [], ruta)

    def test_crear_perfil_cliente_crea_perfil_persona_rol_y_acceso(self):
        from autenticacion.models import PerfilPersona
        PerfilPersona.objects.filter(usuario=self.asesor).update(status=False)
        _, cuerpo = self.post(USUARIOS, action='dar_acceso_cliente', pk=self.asesor.pk)
        self.assertFalse(cuerpo['error'], cuerpo)
        self.assertEqual(set(self.asesor.groups.values_list('name', flat=True)), {'Cliente'})
        self.assertEqual(PerfilPersona.objects.filter(usuario=self.asesor, status=True).count(), 1)
        self.assertEqual(PerfilPersona.objects.filter(usuario=self.asesor).count(), 1)

    def test_crear_perfil_administrador_solo_superusuario_y_con_confirmacion(self):
        gestor = self.cliente_para(self.gestor)
        _, cuerpo = self.post(PERSONAS, cliente=gestor, action='crear_perfil_administrador', pk=self.asesor.pk,
                              confirmar_administrador='1')
        self.assertTrue(cuerpo['error'])
        self.assertIn('superusuario', cuerpo['message'])
        _, cuerpo = self.post(USUARIOS, cliente=gestor, action='roles_permisos', pk=self.asesor.pk,
                              grupos=[self.administrador.pk], is_staff='on', confirmar_administrador='1')
        self.assertTrue(cuerpo['error'])
        self.assertFalse(self.asesor.groups.filter(pk=self.administrador.pk).exists())
        _, cuerpo = self.post(PERSONAS, action='crear_perfil_administrador', pk=self.asesor.pk)
        self.assertEqual(cuerpo.get('confirmar'), 'administrador')
        self.assertFalse(self.asesor.groups.filter(pk=self.administrador.pk).exists())
        antes = LogEntry.objects.count()
        _, cuerpo = self.post(PERSONAS, action='crear_perfil_administrador', pk=self.asesor.pk,
                              confirmar_administrador='1')
        self.assertFalse(cuerpo['error'], cuerpo)
        self.asesor.refresh_from_db()
        self.assertTrue(self.asesor.is_staff)
        self.assertFalse(self.asesor.is_superuser)
        self.assertTrue(self.asesor.groups.filter(pk=self.administrador.pk).exists())
        self.assertTrue(self.asesor.perfiladministrativo_set.filter(status=True).exists())
        self.assertEqual(LogEntry.objects.count(), antes + 1)

    def test_menu_ofrece_crear_perfiles_solo_cuando_faltan(self):
        html = self.pks(PERSONAS)[1].content.decode()
        self.assertIn('data-fc-accion="crear_perfil_cliente" data-pk="{}"'.format(self.asesor.pk), html)
        self.assertNotIn('data-fc-accion="crear_perfil_cliente" data-pk="{}"'.format(self.cliente_panel.pk), html)
        self.assertNotIn('data-fc-accion="crear_perfil_administrador" data-pk="{}"'.format(self.gestor.pk), html)
        self.assertIn('data-fc-accion="crear_perfil_administrador" data-pk="{}"'.format(self.asesor.pk), html)
        gestor_html = self.cliente_para(self.gestor).get(PERSONAS).content.decode()
        self.assertNotIn('data-fc-accion="crear_perfil_administrador"', gestor_html)


class BaseSeguridad(Base):
    def setUp(self):
        from autenticacion.models import PerfilAdministrativo, PerfilPersona
        from seguridad.models import GroupModulo, Modulo
        super().setUp()
        self.administrador = Group.objects.create(name='Administrador')
        self.marketing = Group.objects.create(name='Marketing')
        self.asesores = Group.objects.create(name='Asesores')
        GroupModulo.objects.get_or_create(group=self.administrador)[0].modulos.set(
            [Modulo.objects.create(url=url, nombre=url) for url in RUTAS])
        PerfilAdministrativo.objects.create(usuario=self.jefe)
        PerfilPersona.objects.create(usuario=self.jefe)
        self.gestor = self.crear('gestor', 'Gestor', 'Admin', 20, is_staff=True)
        self.gestor.groups.add(self.administrador, self.marketing)
        self.otro_admin = self.crear('0912345678', 'Otra', 'Admin', 30, is_staff=True)
        self.otro_admin.groups.add(self.administrador)
        self.cliente = self.crear('cliente', 'Cli', 'Ente', 5, is_staff=True)
        self.g = self.cliente_para(self.gestor)

    def estado(self, usuario):
        usuario = self.Usuario.objects.get(pk=usuario.pk)
        return (usuario.is_superuser, usuario.is_staff, usuario.is_active, usuario.username, usuario.email,
                usuario.password, usuario.foto.name if usuario.foto else '',
                sorted(usuario.groups.values_list('name', flat=True)),
                sorted(usuario.user_permissions.values_list('codename', flat=True)))

    def ficha(self, **cambios):
        datos = {'first_name': 'Gestor', 'last_name': 'Admin', 'tipo_documento': 'P', 'documento': '1234567',
                 'email': 'gestor@ejemplo.test', 'telefono': '0991234567'}
        datos.update(cambios)
        return datos


class SeguridadAccionesTest(BaseSeguridad):
    """Revisión de seguridad (v2): con un Administrador NO superusuario, las acciones antiguas de las dos vistas no
    pueden dar superusuario ni roles, ni tocar cuentas de administración, ni asignar permisos sensibles."""

    def test_editar_con_is_superuser_no_da_superusuario_ni_roles(self):
        antes_grupos = sorted(self.gestor.groups.values_list('name', flat=True))
        for ruta in RUTAS:
            _, cuerpo = self.post(ruta, cliente=self.g, **self.ficha(action='change', pk=self.gestor.pk,
                                                                     is_superuser='on', is_staff='on',
                                                                     groups=[self.administrador.pk]))
            self.assertFalse(cuerpo['error'], (ruta, cuerpo))
            self.gestor.refresh_from_db()
            self.assertFalse(self.gestor.is_superuser, ruta)
            self.assertEqual(sorted(self.gestor.groups.values_list('name', flat=True)), antes_grupos, ruta)

    def test_alta_con_is_superuser_no_crea_superusuario(self):
        self.post(USUARIOS, cliente=self.g, **self.ficha(action='add', pk=0, first_name='Nuevo', last_name='Intruso',
                                                         email='nuevo@ejemplo.test', documento='7654321',
                                                         is_superuser='on', groups=[self.administrador.pk]))
        nuevo = self.Usuario.objects.get(email='nuevo@ejemplo.test')
        self.assertFalse(nuevo.is_superuser)
        self.assertFalse(nuevo.groups.exists())

    def test_clientes_editar_con_rol_administrador_no_asigna_roles(self):
        _, cuerpo = self.post(PERSONAS, cliente=self.g, **self.ficha(action='change', pk=self.cliente.pk,
                                                                     first_name='Cli', last_name='Ente',
                                                                     email='cliente@ejemplo.test',
                                                                     groups=[self.administrador.pk]))
        self.assertFalse(cuerpo['error'], cuerpo)
        self.assertFalse(self.cliente.groups.exists())

    def test_editar_no_cambia_el_acceso_al_panel(self):
        self.Usuario.objects.filter(pk=self.cliente.pk).update(is_staff=False)
        self.post(PERSONAS, cliente=self.g, **self.ficha(action='change', pk=self.cliente.pk, first_name='Cli',
                                                         last_name='Ente', email='cliente@ejemplo.test'))
        self.cliente.refresh_from_db()
        self.assertFalse(self.cliente.is_staff)

    def test_changegroup_y_permisos_especiales_retirados(self):
        for ruta in RUTAS:
            antes = self.estado(self.cliente)
            for accion in ('changegroup', 'permisos_especiales'):
                respuesta = self.g.post(ruta, {'action': accion, 'pk': self.cliente.pk, 'groups': [self.administrador.pk],
                                               'permisos': ['crm.puede_ver_citas_all']})
                self.assertEqual(respuesta.status_code, 410, (ruta, accion))
                cuerpo = json.loads(self.g.get(ruta, {'action': accion, 'pk': self.cliente.pk, 'id': self.cliente.pk}).content)
                self.assertFalse(cuerpo['result'], (ruta, accion))
            self.assertEqual(self.estado(self.cliente), antes, ruta)
            respuesta = self.admin.post(ruta, {'action': 'changegroup', 'pk': self.cliente.pk,
                                               'groups': [self.administrador.pk]})
            self.assertEqual(respuesta.status_code, 410)
            self.assertFalse(self.cliente.groups.exists())

    def test_no_superusuario_no_toca_cuentas_de_administracion(self):
        acciones = [
            {'action': 'change_password', 'password': 'Clave-Tomada-2026'},
            {'action': 'change_username', 'username': 'tomada'},
            {'action': 'manage_profile', 'user_is_active': '', 'perfil_administrativo': '', 'perfil_cliente': ''},
            {'action': 'eliminar_foto'},
            {'action': 'enlace_clave'},
            {'action': 'roles_permisos', 'is_staff': ''},
            {'action': 'dar_acceso_cliente'},
            dict(self.ficha(action='change', email='tomada@ejemplo.test')),
        ]
        for objetivo in (self.jefe, self.otro_admin):
            antes = self.estado(objetivo)
            for ruta in RUTAS:
                for datos in acciones:
                    respuesta = self.g.post(ruta, dict(datos, pk=objetivo.pk))
                    self.assertEqual(respuesta.status_code, 403, (ruta, datos['action'], objetivo.username))
                for accion in ('delete', 'activate', 'crearperfiladm', 'crearperfilpersona', 'deleteperfiladm'):
                    respuesta = self.g.post(ruta, {'action': accion, 'id': objetivo.pk})
                    self.assertEqual(respuesta.status_code, 403, (ruta, accion, objetivo.username))
                for accion in ('change', 'manage_profile', 'change_username', 'roles_permisos'):
                    respuesta = self.g.get(ruta, {'action': accion, 'pk': objetivo.pk})
                    self.assertNotIn('name="password"', respuesta.content.decode())
                    if accion == 'change':
                        self.assertEqual(respuesta.status_code, 302, ruta)
                    else:
                        self.assertFalse(json.loads(respuesta.content)['result'], (ruta, accion))
            self.assertEqual(self.estado(objetivo), antes, objetivo.username)

    def test_superusuario_si_puede_y_nadie_se_desactiva_a_si_mismo(self):
        _, cuerpo = self.post(USUARIOS, action='change_password', pk=self.otro_admin.pk, password='Clave-De-Jefe-2026')
        self.assertFalse(cuerpo['error'], cuerpo)
        _, cuerpo = self.post(USUARIOS, cliente=self.g, action='delete', id=self.gestor.pk)
        self.assertTrue(cuerpo['error'])
        _, cuerpo = self.post(PERSONAS, cliente=self.g, action='manage_profile', pk=self.gestor.pk,
                              perfil_administrativo='on', perfil_cliente='on')
        self.assertTrue(cuerpo['error'])
        self.gestor.refresh_from_db()
        self.assertTrue(self.gestor.is_active)
        self.assertTrue(self.gestor.is_staff)

    def test_permisos_sensibles_solo_superusuario_y_se_conservan(self):
        sensible = Permission.objects.get(content_type__app_label='auth', codename='change_permission')
        ya_tenia = Permission.objects.get(content_type__app_label='seguridad', codename='view_modulo')
        normal = Permission.objects.get(codename='view_usuario')
        self.gestor.user_permissions.add(ya_tenia)
        _, cuerpo = self.post(USUARIOS, cliente=self.g, action='roles_permisos', pk=self.gestor.pk, is_staff='on',
                              grupos=[self.administrador.pk, self.marketing.pk], permisos=[sensible.pk, normal.pk])
        self.assertFalse(cuerpo['error'], cuerpo)
        self.assertEqual(set(self.gestor.user_permissions.all()), {normal, ya_tenia})
        cuerpo = json.loads(self.g.get(USUARIOS, {'action': 'roles_permisos', 'pk': self.cliente.pk}).content)
        self.assertNotIn('auth.change_permission', cuerpo['data'])
        self.assertIn('solo los cambia un superusuario', cuerpo['data'])
        self.post(USUARIOS, action='roles_permisos', pk=self.cliente.pk, is_staff='on', permisos=[sensible.pk])
        self.assertEqual(list(self.cliente.user_permissions.all()), [sensible])

    def test_cambio_masivo_de_un_no_superusuario_excluye_administradores(self):
        self.post(USUARIOS, cliente=self.g, action='change_password_masivo', password='Clave-Masiva-2026',
                  filtros_qs='&ver=todos')
        for usuario, cambiada in ((self.otro_admin, False), (self.jefe, False), (self.cliente, True)):
            usuario.refresh_from_db()
            self.assertEqual(usuario.check_password('Clave-Masiva-2026'), cambiada, usuario.username)

    def test_carga_excel_no_cambia_cuentas_de_administracion(self):
        import io
        import openpyxl
        from django.core.files.uploadedfile import SimpleUploadedFile
        libro = openpyxl.Workbook()
        hoja = libro.active
        hoja.append(['Apellidos', 'Nombres', 'Cedula', 'Telefono', 'Email'])
        hoja.append(['Tomada', 'Cuenta', self.otro_admin.username, '0990000000', 'atacante@ejemplo.test'])
        salida = io.BytesIO()
        libro.save(salida)
        archivo = SimpleUploadedFile('u.xlsx', salida.getvalue(),
                                     content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        antes = self.estado(self.otro_admin)
        _, cuerpo = self.post(USUARIOS, cliente=self.g, action='uploadUsers', archivo=archivo)
        self.assertTrue(cuerpo['error'], cuerpo)
        self.assertEqual(self.estado(self.otro_admin), antes)

    def test_filtro_por_rol_con_administradores_por_defecto(self):
        pks, _ = self.pks(USUARIOS, ver='', grupoid=self.marketing.pk)
        self.assertEqual(pks, [self.gestor.pk])

    def test_confirmacion_de_dar_acceso_dice_que_roles_conserva(self):
        mixto = self.crear('mixto', 'Mix', 'To', 3, is_staff=False)
        mixto.groups.add(self.asesores, self.marketing)
        solo = self.crear('solo', 'So', 'Lo', 3, is_staff=False)
        solo.groups.add(self.asesores)
        html = self.pks(PERSONAS)[1].content.decode()
        self.assertIn('data-pk="{}" data-nombre="Mix To" data-conserva="Asesores, Marketing"'.format(mixto.pk), html)
        self.assertIn('data-pk="{}" data-nombre="So Lo" data-conserva=""'.format(solo.pk), html)


class IdCanonicoTest(BaseSeguridad):
    """Re-revisión (v3): `pk`/`id` no canónicos (espacios, signo, salto de línea, guion bajo, dígitos Unicode o valor
    repetido) no deben llegar a `int()` de las ramas: la compuerta responde 400 y la cuenta no cambia."""

    def variantes(self, numero):
        texto = str(numero)
        return [' ' + texto, '+' + texto, texto + '\n', '0_' + texto,
                ''.join(chr(ord(c) + 0xFEE0) for c in texto), [texto, texto]]

    def test_ids_no_canonicos_contra_un_superusuario(self):
        antes = self.estado(self.jefe)
        acciones = [('change_password', 'pk', {'password': 'Clave-Tomada-2026'}),
                    ('delete', 'id', {}),
                    ('change_username', 'pk', {'username': 'tomada'}),
                    ('manage_profile', 'pk', {'user_is_active': ''}),
                    ('change', 'pk', self.ficha(email='tomada@ejemplo.test'))]
        for ruta in RUTAS:
            for accion, campo, extra in acciones:
                for valor in self.variantes(self.jefe.pk):
                    respuesta = self.g.post(ruta, dict(extra, action=accion, **{campo: valor}))
                    self.assertIn(respuesta.status_code, (400, 403), (ruta, accion, repr(valor)))
        self.assertEqual(self.estado(self.jefe), antes)

    def test_ids_no_canonicos_rechazados_tambien_para_un_superusuario(self):
        for valor in self.variantes(self.cliente.pk):
            respuesta = self.admin.post(PERSONAS, {'action': 'delete', 'id': valor})
            self.assertEqual(respuesta.status_code, 400, repr(valor))
        self.cliente.refresh_from_db()
        self.assertTrue(self.cliente.is_active)

    def test_ver_de_un_superusuario_bloqueado(self):
        for ruta in RUTAS:
            respuesta = self.g.get(ruta, {'action': 'ver', 'pk': self.jefe.pk})
            self.assertEqual(respuesta.status_code, 302, ruta)
            respuesta = self.g.get(ruta, {'action': 'ver', 'pk': ' {}'.format(self.jefe.pk)})
            self.assertEqual(respuesta.status_code, 400, ruta)
        self.assertEqual(self.admin.get(USUARIOS, {'action': 'ver', 'pk': self.gestor.pk}).status_code, 200)

    def test_vistas_sin_int_directo_de_ids(self):
        import re
        from pathlib import Path
        for nombre in ('view_usuario.py', 'view_persona.py'):
            codigo = (Path(__file__).parent / nombre).read_text()
            self.assertEqual(re.findall(r"int\(request\.(?:POST|GET)\[", codigo), [], nombre)
