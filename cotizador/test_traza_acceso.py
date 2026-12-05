"""Pruebas de acceso a la traza de consumo IA del cotizador (docs/SEGURIDAD.md §2.21): sin sesión
y con usuario normal se rechaza; el superusuario entra.

Sin base de datos: se sustituyen las consultas de `ConsumoTokenIA`, la plantilla y el bloqueo por
perfil de `secure_module`, y cualquier intento de abrir la base hace fallar la prueba. Solo se
miran códigos de estado. Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest cotizador.test_traza_acceso -v
"""
import importlib.util
import os
import unittest
from datetime import datetime, timezone as tz
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.cookie import CookieStorage
from django.db.backends.base.base import BaseDatabaseWrapper
from django.http import HttpResponse
from django.test import RequestFactory, override_settings
from django.urls import include, path

from cotizador import views
from crm.models import ConsumoTokenIA

urlpatterns = [path('cotizador/', include('cotizador.urls'))]


class Usuario:
    is_authenticated = True

    def __init__(self, superusuario=False, staff=False):
        self.is_superuser = superusuario
        self.is_staff = staff or superusuario
        self.pk = self.id = 3


class Consulta:
    """Sustituye el QuerySet de `ConsumoTokenIA`: vacío salvo `get()`."""

    def __init__(self, fila):
        self.fila = fila

    def select_related(self, *a):
        return self

    def order_by(self, *a):
        return self

    def filter(self, *a, **k):
        return self

    def only(self, *a):
        return self

    def __getitem__(self, corte):
        return []

    def __iter__(self):
        return iter([])

    def get(self, **k):
        return self.fila


CONSUMO = SimpleNamespace(
    id=5, fecha=datetime(2026, 11, 26, 12, 0, tzinfo=tz.utc), origen='', modelo='modelo-x', apikey=None,
    agente_id=None, conversacion_id=None, tokens_entrada=1, tokens_salida=1, tokens_total=2,
    mensaje_usuario='', prompt_preview='', prompt_full='', respuesta_full='', get_origen_display=lambda: '')

RUTAS = (
    ('pagina', views.traza_view, '/cotizador/traza/', ()),
    ('api', views.api_traza, '/cotizador/api/traza/', ()),
    ('detalle', views.api_traza_detalle, '/cotizador/api/traza/5/', (5,)),
)


class TrazaAccesoTest(unittest.TestCase):
    """`urlpatterns` de este módulo reemplaza a `fastchatdj/urls.py`, que al cargarse consulta la base
    (`db_table_exists`); `redirect` y `login_required` resuelven rutas con él."""

    def setUp(self):
        ajustes = override_settings(ROOT_URLCONF=__name__)
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        if importlib.util.find_spec('seguridad.perfiles') is not None:
            self.parchear(mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None))
        self.parchear(mock.patch.object(views, 'render', return_value=HttpResponse('pagina')))
        self.parchear(mock.patch.object(ConsumoTokenIA, 'objects', Consulta(CONSUMO)))
        for funcion, valor in (('costo_desde_consumo', 0.0), ('costo_referencia_usd', 0.0),
                               ('en_suscripcion', False), ('es_local', False)):
            self.parchear(mock.patch('crm.costos_ia.' + funcion, return_value=valor))
        self.fabrica = RequestFactory(SERVER_NAME='127.0.0.1')

    def tearDown(self):
        self.assertEqual(self.accesos_a_la_base, [], 'La vista intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def llamar(self, vista, ruta, args, usuario):
        request = self.fabrica.get(ruta)
        request.user = usuario
        request.session = {}
        request._messages = CookieStorage(request)
        return vista(request, *args)

    def test_sin_sesion_se_rechaza(self):
        esperado = {'pagina': 302, 'api': 401, 'detalle': 401}
        for nombre, vista, ruta, args in RUTAS:
            with self.subTest(ruta=ruta):
                respuesta = self.llamar(vista, ruta, args, AnonymousUser())
                self.assertEqual(respuesta.status_code, esperado[nombre])
                if nombre == 'pagina':
                    self.assertIn('next=', respuesta['Location'])

    def test_usuario_normal_o_staff_se_rechaza(self):
        esperado = {'pagina': 302, 'api': 403, 'detalle': 403}
        for usuario in (Usuario(), Usuario(staff=True)):
            for nombre, vista, ruta, args in RUTAS:
                with self.subTest(ruta=ruta, staff=usuario.is_staff):
                    respuesta = self.llamar(vista, ruta, args, usuario)
                    self.assertEqual(respuesta.status_code, esperado[nombre])
                    if nombre == 'pagina':
                        self.assertEqual(respuesta['Location'], '/panel/')

    def test_superusuario_entra(self):
        for nombre, vista, ruta, args in RUTAS:
            with self.subTest(ruta=ruta):
                self.assertEqual(self.llamar(vista, ruta, args, Usuario(superusuario=True)).status_code, 200)


if __name__ == '__main__':
    unittest.main()
