"""La clave de la API de ister.academicok.com sale de la variable de entorno ISTER_API_KEY, nunca del código:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py core.test_sin_clave_ister
"""
import os
import re
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.test import SimpleTestCase  # noqa: E402

from core import funciones_api  # noqa: E402

URL_CON_CLAVE = re.compile('ister' + r'\.academicok\.com[^\n]*[?&]key=[A-Za-z0-9_-]', re.IGNORECASE)


class ClaveIsterTest(SimpleTestCase):
    def test_ningun_py_lleva_una_url_de_ister_con_key(self):
        encontrados = []
        for carpeta, subcarpetas, archivos in os.walk(settings.BASE_DIR):
            subcarpetas[:] = [c for c in subcarpetas if c not in ('venv', 'media', 'static', 'node_modules', '.git',
                                                                    'logs', '__pycache__')]
            for nombre in archivos:
                if nombre.endswith('.py'):
                    ruta = os.path.join(carpeta, nombre)
                    with open(ruta, encoding='utf-8', errors='ignore') as archivo:
                        if URL_CON_CLAVE.search(archivo.read()):
                            encontrados.append(os.path.relpath(ruta, settings.BASE_DIR))
        self.assertEqual(encontrados, [])
        self.assertIn('urlEnlace = _url_ister(documento)', open(funciones_api.__file__, encoding='utf-8').read())

    def test_sin_la_variable_falla_con_un_error_claro_y_no_llama_a_la_api(self):
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch('requests.get') as pedir:
            os.environ.pop('ISTER_API_KEY', None)
            self.assertEqual(funciones_api.traerApiPersona('0102030405'), (False, 'Falta configurar ISTER_API_KEY'))
            with self.assertRaisesMessage(funciones_api.FaltaClaveIster, 'Falta configurar ISTER_API_KEY'):
                funciones_api._url_ister('0102030405')
        pedir.assert_not_called()

    def test_con_la_variable_arma_la_url_y_consulta(self):
        respuesta = mock.Mock()
        respuesta.json.return_value = {'result': 'ok', 'data': {'data': [{'nombres': 'Ana'}]}}
        with mock.patch.dict(os.environ, {'ISTER_API_KEY': 'clave-ficticia-de-prueba'}), \
                mock.patch('requests.get', return_value=respuesta) as pedir:
            self.assertEqual(funciones_api.traerApiPersona('0102030405'), (True, {'nombres': 'Ana'}))
        url = pedir.call_args.args[0]
        self.assertTrue(url.startswith('https://ister.academicok.com/api?a=apidatospersona&cedula=0102030405&'))
        self.assertTrue(url.endswith('key=clave-ficticia-de-prueba'))

    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)
