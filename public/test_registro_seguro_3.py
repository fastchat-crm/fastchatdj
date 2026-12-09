"""Registro seguro, tercera parte: orden para neutralizar claves = documento (vista previa y aplicar, con correo
simulado), clave fijada por el administrador validada y con cambio obligatorio, y tope de intentos en /changepass/.

    correr_pruebas.py public.test_registro_seguro_3
"""
import importlib.util
import json
import os
import tempfile

from django.contrib.auth.models import Group
from django.test import Client

from public import registro_seguro as rs
from public.test_registro_seguro import BaseRegistro, CLAVE, setUpModule, tearDownModule  # noqa: F401

SCRIPT = '/home/fastchat/staging_diseno/neutralizar_claves_documento.py'


def _script():
    spec = importlib.util.spec_from_file_location('neutralizar_claves_documento', SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class NeutralizarTest(BaseRegistro):
    def setUp(self):
        super().setUp()
        from autenticacion.models import Usuario
        from django.utils import timezone
        self.m = _script()
        grupo = Group.objects.create(name='Clientes prueba')
        crear = Usuario.objects.create_user
        self.nunca = crear(username='nunca', email='nunca@ejemplo.test', password='0102030405', documento='0102030405')
        self.nunca.groups.add(grupo)
        self.entro = crear(username='entro', email='entro@ejemplo.test', password='0203040506', documento='0203040506')
        Usuario.objects.filter(pk=self.entro.pk).update(last_login=timezone.now())
        self.jefe = crear(username='jefe', email='jefe@ejemplo.test', password='0304050607', documento='0304050607',
                          is_superuser=True, is_staff=True)
        self.sin_correo = crear(username='sincorreo', email='no-es-correo', password='0405060708', documento='0405060708')
        self.propia = crear(username='propia', email='propia@ejemplo.test', password=CLAVE, documento='0506070809')
        self.estado = os.path.join(tempfile.mkdtemp(), 'estado.json')
        self.enviados = []

    def enviar(self, usuario):
        self.enviados.append(usuario.pk)
        return 'https://enlace', True

    def recargar(self, usuario):
        usuario.refresh_from_db()
        return usuario

    def test_vista_previa_solo_totales(self):
        totales, por_grupo = self.m.resumen(self.m.afectadas())
        self.assertEqual(dict(totales), {'clave_documento': 4, 'nunca_ingresaron': 3, 'superusuarios': 1, 'del_panel': 1,
                                         'sin_correo_valido': 1})
        self.assertEqual(por_grupo['Clientes prueba'], 1)
        self.assertEqual(self.m.resumen(self.m.afectadas(solo_sin_ingreso=True))[0]['clave_documento'], 3)
        self.assertTrue(self.recargar(self.nunca).check_password('0102030405'))

    def test_aplicar_deja_sin_clave_manda_enlace_y_respeta_exclusiones(self):
        conteo = self.m.aplicar(estado=self.estado, enviar=self.enviar)
        self.assertEqual(sorted(self.enviados), sorted([self.nunca.pk, self.entro.pk]))
        self.assertEqual(conteo['tratadas'], 2)
        self.assertEqual(conteo['superusuarios_sin_tocar'], 1)
        self.assertEqual(conteo['sin_correo_valido_sin_tocar'], 1)
        self.assertFalse(self.recargar(self.nunca).has_usable_password())
        self.assertTrue(self.recargar(self.jefe).check_password('0304050607'))
        self.assertTrue(self.recargar(self.sin_correo).check_password('0405060708'))
        self.assertTrue(self.recargar(self.propia).check_password(CLAVE))
        self.enviados.clear()
        self.assertEqual(self.m.aplicar(estado=self.estado, enviar=self.enviar)['tratadas'], 0)
        self.assertEqual(self.enviados, [])

    def test_solo_sin_ingreso_y_tope_por_hora_reanudable(self):
        conteo = self.m.aplicar(solo_sin_ingreso=True, estado=self.estado, enviar=self.enviar)
        self.assertEqual(self.enviados, [self.nunca.pk])
        self.enviados.clear()
        conteo = self.m.aplicar(por_hora=1, tanda=50, estado=self.estado, enviar=self.enviar)
        self.assertEqual(conteo['tratadas'], 0)
        self.assertEqual(conteo['quedan_por_tope_horario'], 1)
        self.assertTrue(self.recargar(self.entro).check_password('0203040506'))
        with open(self.estado, 'w', encoding='utf-8') as archivo:
            json.dump({'envios': [0]}, archivo)
        self.assertEqual(self.m.aplicar(por_hora=1, estado=self.estado, enviar=self.enviar)['tratadas'], 1)
        self.assertEqual(self.enviados, [self.entro.pk])

    def test_con_enviar_real_usa_el_enlace_de_un_solo_uso(self):
        self.m.aplicar(solo_sin_ingreso=True, estado=self.estado)
        self.assertEqual(self.correo.call_args.args[1], 'email/clave_inicial.html')
        self.assertEqual(self.correo.call_args.args[3], ['nunca@ejemplo.test'])

    def test_la_salida_no_lleva_datos_personales(self):
        import contextlib
        import io
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            totales, por_grupo = self.m.resumen(self.m.afectadas())
            self.m._imprimir('Vista previa:', totales)
            self.m._imprimir('Por grupo:', por_grupo)
            self.m._imprimir('Resultado:', self.m.aplicar(estado=self.estado, enviar=self.enviar))
        texto = salida.getvalue()
        for dato in ('nunca', 'entro@', 'jefe', '0102030405', 'ejemplo.test'):
            self.assertNotIn(dato, texto.replace('nunca_ingresaron', ''))


class ClaveDelAdministradorTest(BaseRegistro):
    def setUp(self):
        super().setUp()
        from autenticacion.models import Usuario
        self.jefe = Usuario.objects.create_user(username='jefe', email='jefe@ejemplo.test', password=CLAVE,
                                                is_superuser=True, is_staff=True, bienvenida_vista=True)
        self.cliente_x = Usuario.objects.create_user(username='clix', email='clix@ejemplo.test', password='x',
                                                     documento='0607080910')
        self.admin = Client()
        self.admin.force_login(self.jefe)

    def test_clave_debil_rechazada_y_buena_obliga_cambio(self):
        for ruta in ('/autenticacion/personas/', '/autenticacion/usuario/'):
            mala = self.admin.post(ruta, {'action': 'change_password', 'pk': self.cliente_x.pk, 'password': '0607080910'})
            self.cliente_x.refresh_from_db()
            self.assertFalse(self.cliente_x.check_password('0607080910'), ruta)
            self.assertIn('documento', mala.content.decode(), ruta)
            self.admin.post(ruta, {'action': 'change_password', 'pk': self.cliente_x.pk, 'password': 'Otra-Clave-Larga-81'})
            self.cliente_x.refresh_from_db()
            self.assertTrue(self.cliente_x.check_password('Otra-Clave-Larga-81'), ruta)
            self.assertTrue(self.cliente_x.cambio_clave, ruta)

    def test_cambio_masivo_valida_y_obliga_cambio(self):
        from autenticacion.models import PerfilAdministrativo
        PerfilAdministrativo.objects.create(usuario=self.cliente_x)
        debil = json.loads(self.admin.post('/autenticacion/usuario/', {'action': 'change_password_masivo',
                                                                     'password': '123456'}).content)
        self.assertTrue(debil[0]['error'])
        self.cliente_x.refresh_from_db()
        self.assertFalse(self.cliente_x.check_password('123456'))
        self.admin.post('/autenticacion/usuario/', {'action': 'change_password_masivo', 'password': 'Clave-Masiva-2026'})
        self.cliente_x.refresh_from_db()
        self.assertTrue(self.cliente_x.check_password('Clave-Masiva-2026'))
        self.assertTrue(self.cliente_x.cambio_clave)


class IntentosClaveActualTest(BaseRegistro):
    def test_tope_de_intentos_con_la_clave_actual(self):
        from autenticacion.models import Usuario
        usuario = Usuario.objects.create_user(username='mia', email='mia@ejemplo.test', password=CLAVE)
        self.cliente.force_login(usuario)
        for _ in range(rs.INTENTOS_CLAVE_ACTUAL):
            cuerpo = json.loads(self.cliente.post('/changepass/', {'passActual': 'mala', 'passNew': 'Nueva-Clave-77',
                                                                   'passNew2': 'Nueva-Clave-77'}).content)
            self.assertEqual(cuerpo['error'], 'Tu contraseña actual no es correcta.')
        bloqueado = json.loads(self.cliente.post('/changepass/', {'passActual': CLAVE, 'passNew': 'Nueva-Clave-77',
                                                                  'passNew2': 'Nueva-Clave-77'}).content)
        self.assertIn('Demasiados intentos', bloqueado['error'])
        self.assertTrue(Usuario.objects.get(pk=usuario.pk).check_password(CLAVE))
