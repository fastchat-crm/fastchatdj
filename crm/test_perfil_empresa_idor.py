"""IDOR en Perfil de empresa (`crm/view_perfilempresa.py`): productos, servicios y respuestas de otro cliente se
responden como «no encontrado» y no cambian; los propios se editan y borran como siempre. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_perfil_empresa_idor
"""
import json
import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

URL = '/crm/perfil_empresa/'
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def dar_modulo(usuario, url):
    """Rol con el módulo `url`, como lo arma Seguridad → Roles."""
    from django.contrib.auth.models import Group
    from seguridad.models import GroupModulo, Modulo
    grupo = Group.objects.create(name=f'rol-{usuario.pk}-{url}')
    rol, _ = GroupModulo.objects.get_or_create(group=grupo)
    rol.modulos.add(Modulo.objects.create(url=url, nombre=url))
    usuario.groups.add(grupo)


class PerfilEmpresaIdorTest(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from crm.models import PerfilNegocioIA, ProductoIA, RespuestaEntrenadaIA, ServicioIA
        cache.clear()
        self.a = Usuario.objects.create(username='cliente_a', is_staff=True)
        self.b = Usuario.objects.create(username='cliente_b', is_staff=True)
        for usuario in (self.a, self.b):
            dar_modulo(usuario, URL)
        perfil_a = PerfilNegocioIA.objects.create(usuario=self.a)
        perfil_b = PerfilNegocioIA.objects.create(usuario=self.b)
        self.filas = {}
        for dueno, perfil in (('a', perfil_a), ('b', perfil_b)):
            self.filas[dueno] = {
                'producto': ProductoIA.objects.create(perfil=perfil, nombre=f'Producto {dueno}', precio=10),
                'servicio': ServicioIA.objects.create(perfil=perfil, nombre=f'Servicio {dueno}'),
                'respuesta': RespuestaEntrenadaIA.objects.create(
                    perfil=perfil, pregunta_clave=f'Pregunta {dueno}', respuesta_configurada=f'Respuesta {dueno}'),
            }
        self.cliente = Client()
        self.cliente.force_login(self.a)

    def post(self, datos):
        respuesta = self.cliente.post(URL, datos)
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)

    def datos_de(self, tipo, nombre):
        if tipo == 'respuesta':
            return {'pregunta_clave': nombre, 'respuesta_configurada': nombre, 'tono': 'formal'}
        return {'nombre': nombre, 'descripcion': nombre, 'precio': '12.50', 'precio_referencial': '12.50'}

    def test_editar_borrar_y_abrir_lo_de_otro_cliente_es_no_encontrado(self):
        for tipo, fila in self.filas['b'].items():
            modelo = type(fila)
            antes = list(modelo.objects.filter(pk=fila.pk).values())
            cambio = self.post({'action': f'change{tipo}', 'pk': fila.pk, **self.datos_de(tipo, 'HACKEADO')})
            self.assertEqual(cambio, [{'error': True, 'message': 'Registro no encontrado.'}], tipo)
            borrado = self.post({'action': f'delete{tipo}', 'id': fila.pk})
            self.assertEqual(borrado, [{'error': True, 'message': 'Registro no encontrado.'}], tipo)
            abrir = json.loads(self.cliente.get(URL, {'action': f'change{tipo}', 'id': fila.pk}).content)
            self.assertEqual(abrir, {'result': False, 'message': 'Registro no encontrado.'}, tipo)
            self.assertEqual(list(modelo.objects.filter(pk=fila.pk).values()), antes, tipo)

    def test_un_id_que_no_existe_tambien_es_no_encontrado(self):
        self.assertEqual(self.post({'action': 'deleteproducto', 'id': 999999}),
                         [{'error': True, 'message': 'Registro no encontrado.'}])

    def test_lo_propio_se_abre_edita_y_borra(self):
        for tipo, fila in self.filas['a'].items():
            modelo = type(fila)
            abrir = json.loads(self.cliente.get(URL, {'action': f'change{tipo}', 'id': fila.pk}).content)
            self.assertTrue(abrir['result'], (tipo, abrir))
            cambio = self.post({'action': f'change{tipo}', 'pk': fila.pk, **self.datos_de(tipo, 'Nuevo nombre')})
            self.assertEqual(cambio, [{'error': False, 'reload': True}], tipo)
            campo = 'pregunta_clave' if tipo == 'respuesta' else 'nombre'
            self.assertEqual(getattr(modelo.objects.get(pk=fila.pk), campo), 'Nuevo nombre', tipo)
            self.assertEqual(self.post({'action': f'delete{tipo}', 'id': fila.pk}), {'error': False}, tipo)
            self.assertFalse(modelo.objects.get(pk=fila.pk).status, tipo)

    def test_una_fila_propia_ya_borrada_no_se_edita(self):
        fila = self.filas['a']['producto']
        fila.status = False
        fila.save()
        cambio = self.post({'action': 'changeproducto', 'pk': fila.pk, **self.datos_de('producto', 'Revive')})
        self.assertEqual(cambio, [{'error': True, 'message': 'Registro no encontrado.'}])
        self.assertEqual(type(fila).objects.get(pk=fila.pk).nombre, 'Producto a')
