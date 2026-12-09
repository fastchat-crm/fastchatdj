"""Sesiones › Equipo: `guardar_usuarios` y el buscador `buscarpersonas` solo alcanzan a las personas del equipo del
usuario (`companeros_de_equipo`); la administración de la plataforma, a cualquier cuenta activa. Un id ajeno, que no
existe o mal escrito se ignora igual, sin datos de nadie en la respuesta. Base SQLite en memoria; `log` simulado.

    correr_pruebas.py whatsapp.test_idor_usuarios_sesion
"""
import json
from unittest import mock

from django.contrib.auth.models import Group
from django.test import RequestFactory, TestCase

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class BaseEquipo(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
        registro = mock.patch('whatsapp.view_sesiones.log')
        registro.start()
        self.addCleanup(registro.stop)

        def persona(nombre, **extra):
            return Usuario.objects.create_user(username=nombre, password='x', first_name=nombre.title(),
                                               last_name='Prueba', email=f'{nombre}@ejemplo.test', is_staff=True,
                                               documento=f'09{len(nombre):08d}', telcelular='0990000000', **extra)

        def sesion(nombre, dueno):
            return SesionWhatsApp.objects.create(nombre=nombre, session_id=f'meta-{nombre}', proveedor='meta',
                                                 usuario=dueno, estado='conectado')
        self.dueno = persona('dueno')
        self.companero = persona('companero')
        self.ajeno = persona('ajeno')
        self.otro_dueno = persona('otrodueno')
        self.inactivo = persona('inactivo', is_active=False)
        self.ventas = sesion('ventas', self.dueno)
        self.soporte = sesion('soporte', self.dueno)
        self.de_otro = sesion('otra', self.otro_dueno)
        PerfilSesionWhatsApp.objects.create(sesion=self.soporte, usuario=self.companero, rol='asesor')
        PerfilSesionWhatsApp.objects.create(sesion=self.soporte, usuario=self.inactivo, rol='asesor')
        PerfilSesionWhatsApp.objects.create(sesion=self.de_otro, usuario=self.ajeno, rol='asesor')
        self.fabrica = RequestFactory()

    def guardar(self, usuario, ids, sesion=None):
        from whatsapp.view_sesiones import _accion_guardar_usuarios
        peticion = self.fabrica.post('/whatsapp/sesiones/', {
            'action': 'guardar_usuarios', 'pk': str((sesion or self.ventas).pk),
            'usuarios': ids if isinstance(ids, str) else json.dumps(ids), 'rol': 'asesor'})
        peticion.user = usuario
        return json.loads(_accion_guardar_usuarios(peticion).content)

    def buscar(self, usuario, q):
        from whatsapp.view_sesiones import _buscar_personas
        peticion = self.fabrica.get('/whatsapp/sesiones/', {'action': 'buscarpersonas', 'q': q})
        peticion.user = usuario
        return json.loads(_buscar_personas(peticion).content)

    def en_ventas(self):
        from whatsapp.models import PerfilSesionWhatsApp
        return set(PerfilSesionWhatsApp.objects.filter(sesion=self.ventas, status=True).values_list('usuario_id', flat=True))


class GuardarUsuariosTest(BaseEquipo):
    def test_suma_al_companero_de_equipo(self):
        cuerpo = self.guardar(self.dueno, [str(self.companero.pk)])
        self.assertTrue(cuerpo['result'])
        self.assertEqual([u['id'] for u in cuerpo['usuarios']], [self.companero.pk])
        self.assertEqual(self.en_ventas(), {self.companero.pk})
        self.assertEqual(cuerpo['usuarios'][0]['documento'], '')
        self.assertNotIn(self.companero.documento, json.dumps(cuerpo))

    def test_ajeno_inexistente_o_inactivo_se_ignoran_sin_datos(self):
        cuerpo = self.guardar(self.dueno, [self.ajeno.pk, 999999, self.inactivo.pk])
        self.assertEqual(cuerpo, {'result': True, 'usuarios': []})
        self.assertEqual(self.en_ventas(), set())
        texto = json.dumps(cuerpo)
        for dato in (self.ajeno.email, self.ajeno.documento, self.ajeno.telcelular):
            self.assertNotIn(dato, texto)

    def test_ajeno_y_companero_juntos_solo_entra_el_companero(self):
        cuerpo = self.guardar(self.dueno, [self.ajeno.pk, self.companero.pk])
        self.assertEqual([u['id'] for u in cuerpo['usuarios']], [self.companero.pk])
        self.assertNotIn(self.ajeno.email, json.dumps(cuerpo))
        self.assertEqual(self.en_ventas(), {self.companero.pk})

    def test_ids_no_canonicos_se_ignoran(self):
        raros = [' %d' % self.companero.pk, '0%d' % self.companero.pk, '+%d' % self.companero.pk,
                 '%d.0' % self.companero.pk, float(self.companero.pk), True, [self.companero.pk],
                 {'id': self.companero.pk}, None, -self.companero.pk, 0, '']
        self.assertEqual(self.guardar(self.dueno, raros), {'result': True, 'usuarios': []})
        self.assertEqual(self.en_ventas(), set())
        for crudo in ('no-es-json', '{"a": 1}', '"%d"' % self.companero.pk):
            self.assertEqual(self.guardar(self.dueno, crudo), {'result': True, 'usuarios': []}, crudo)

    def test_repetidos_entran_una_vez(self):
        cuerpo = self.guardar(self.dueno, [self.companero.pk, str(self.companero.pk), self.companero.pk])
        self.assertEqual(len(cuerpo['usuarios']), 1)

    def test_sesion_ajena_sigue_rechazada(self):
        cuerpo = self.guardar(self.dueno, [self.companero.pk], sesion=self.de_otro)
        self.assertFalse(cuerpo['result'])
        self.assertNotIn('usuarios', cuerpo)

    def test_administracion_de_la_plataforma_suma_a_cualquier_cuenta_activa(self):
        from autenticacion.models import Usuario
        from whatsapp.models import SesionWhatsApp
        jefe = Usuario.objects.create_user(username='jefe', password='x', is_staff=True, is_superuser=True)
        propia = SesionWhatsApp.objects.create(nombre='jefe', session_id='meta-jefe', proveedor='meta', usuario=jefe,
                                               estado='conectado')
        cuerpo = self.guardar(jefe, [self.ajeno.pk, self.inactivo.pk], sesion=propia)
        self.assertEqual([u['id'] for u in cuerpo['usuarios']], [self.ajeno.pk])
        administradora = Usuario.objects.create_user(username='admin', password='x', is_staff=True)
        Group.objects.get_or_create(name='Administrador')[0].user_set.add(administradora)
        suya = SesionWhatsApp.objects.create(nombre='adm', session_id='meta-adm', proveedor='meta',
                                             usuario=administradora, estado='conectado')
        self.assertEqual([u['id'] for u in self.guardar(administradora, [self.companero.pk], sesion=suya)['usuarios']],
                         [self.companero.pk])

    def test_tope_por_envio(self):
        from whatsapp.view_sesiones import MAXIMO_USUARIOS_POR_ENVIO, ids_canonicos
        self.assertEqual(len(ids_canonicos(list(range(1, 500)))), MAXIMO_USUARIOS_POR_ENVIO)
        self.assertEqual(ids_canonicos('12'), [])

    def test_lista_enorme_no_cuesta_mas(self):
        import time
        from whatsapp.view_sesiones import MAXIMO_USUARIOS_POR_ENVIO, ids_canonicos
        inicio = time.monotonic()
        ids = ids_canonicos(list(range(1, 200001)))
        self.assertLess(time.monotonic() - inicio, 1.0)
        self.assertEqual(ids, list(range(1, MAXIMO_USUARIOS_POR_ENVIO + 1)))
        self.assertEqual(ids_canonicos(['x'] * 300000 + [5]), [])


class BuscarPersonasTest(BaseEquipo):
    def test_cliente_solo_ve_su_equipo_y_sin_documento(self):
        cuerpo = self.buscar(self.dueno, 'Prueba')
        ids = {r['id'] for r in cuerpo['results']}
        self.assertEqual(ids, {self.dueno.pk, self.companero.pk})
        self.assertTrue(all(r['documento'] == '' for r in cuerpo['results']))
        self.assertEqual(self.buscar(self.dueno, 'Ajeno')['results'], [])
        self.assertEqual(self.buscar(self.dueno, self.companero.documento)['results'], [])
        self.assertEqual({r['id'] for r in self.buscar(self.dueno, '')['results']}, {self.dueno.pk, self.companero.pk})

    def test_miembro_ve_a_su_equipo(self):
        ids = {r['id'] for r in self.buscar(self.ajeno, 'Prueba')['results']}
        self.assertEqual(ids, {self.ajeno.pk, self.otro_dueno.pk})

    def test_administracion_ve_todo_y_busca_por_documento(self):
        from autenticacion.models import Usuario
        jefe = Usuario.objects.create_user(username='jefe', password='x', is_staff=True, is_superuser=True)
        cuerpo = self.buscar(jefe, self.ajeno.documento)
        self.assertIn(self.ajeno.pk, {r['id'] for r in cuerpo['results']})
        self.assertIn(self.ajeno.documento, {r['documento'] for r in cuerpo['results']})
        self.assertNotIn(self.inactivo.pk, {r['id'] for r in self.buscar(jefe, 'Inactivo')['results']})


class OtrasAccionesConIdsTest(BaseEquipo):
    def relacion(self, sesion, usuario):
        from whatsapp.models import PerfilSesionWhatsApp
        return PerfilSesionWhatsApp.objects.get(sesion=sesion, usuario=usuario)

    def accion(self, nombre, usuario, **datos):
        from whatsapp import view_sesiones
        peticion = self.fabrica.post('/whatsapp/sesiones/', dict(action=nombre, **datos))
        peticion.user = usuario
        peticion.session = {}
        return json.loads(getattr(view_sesiones, f'_accion_{nombre}')(peticion).content)

    def test_rol_permiso_y_quitar_solo_en_sesiones_propias(self):
        ajena = self.relacion(self.de_otro, self.ajeno)
        self.assertTrue(self.accion('cambiar_rol_usuario', self.dueno, id=str(ajena.pk), rol='supervisor')['error'])
        self.assertTrue(self.accion('toggle_asignacion_masiva', self.dueno, id=str(ajena.pk), valor='1')['error'])
        self.assertTrue(self.accion('eliminar_usuario', self.dueno, id=str(ajena.pk))['error'])
        ajena.refresh_from_db()
        self.assertEqual((ajena.rol, ajena.puede_asignar_masivo_asesores, ajena.status), ('asesor', False, True))
        propia = self.relacion(self.soporte, self.companero)
        self.assertFalse(self.accion('cambiar_rol_usuario', self.dueno, id=str(propia.pk), rol='supervisor')['error'])
