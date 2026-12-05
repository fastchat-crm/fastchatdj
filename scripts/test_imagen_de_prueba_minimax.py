"""Pruebas de `scripts/imagen_de_prueba_minimax.py` sin red ni base de datos: MiniMax simulado y clave falsa.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_imagen_de_prueba_minimax
"""
import base64
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

import requests
from PIL import Image

from scripts import imagen_de_prueba_minimax as script

CLAVE = 'mm-clave-falsa-de-prueba-123'


def png(ancho, alto):
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (200, 120, 40)).save(salida, 'PNG')
    return base64.b64encode(salida.getvalue()).decode()


class Respuesta:
    def __init__(self, estado=200, datos=None):
        self.status_code, self.datos = estado, datos

    def json(self):
        if self.datos is None:
            raise ValueError('sin json')
        return self.datos


class Cliente:
    def __init__(self, respuesta=None, error=None):
        self.respuesta, self.error, self.llamadas = respuesta, error, []

    def post(self, url, **kwargs):
        self.llamadas.append((url, kwargs))
        if self.error:
            raise self.error
        return self.respuesta


class ImagenMinimaxTest(unittest.TestCase):
    def setUp(self):
        self.directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directorio, True)
        self.clave = os.path.join(self.directorio, 'clave.txt')
        with open(self.clave, 'w', encoding='utf-8') as archivo:
            archivo.write(CLAVE + '\n')
        os.chmod(self.clave, 0o600)
        self.salida = os.path.join(self.directorio, 'pieza.jpg')

    def correr(self, cliente, *extra, proporcion='4:5'):
        lineas = []
        codigo = script.main(['--archivo-clave', self.clave, '--prompt', 'Taza de café, sin texto', '--proporcion',
                              proporcion, '--salida', self.salida, *extra], cliente=cliente, salida_texto=lineas.append)
        texto = '\n'.join(lineas)
        self.assertNotIn(CLAVE, texto)
        return codigo, texto

    def test_4_5_pide_3_4_en_base64_y_recorta(self):
        cliente = Cliente(Respuesta(datos={'base_resp': {'status_code': 0}, 'data': {'image_base64': [png(900, 1200)]}}))
        codigo, texto = self.correr(cliente)
        self.assertEqual((codigo, texto), (0, f'OK 900x1125 {self.salida}'))
        url, kwargs = cliente.llamadas[0]
        self.assertEqual(url, 'https://api.minimax.io/v1/image_generation')
        self.assertEqual(kwargs['json'], {'model': 'image-01', 'prompt': 'Taza de café, sin texto', 'aspect_ratio': '3:4',
                                          'response_format': 'base64', 'n': 1})
        self.assertEqual(kwargs['headers']['Authorization'], f'Bearer {CLAVE}')
        self.assertEqual((kwargs['timeout'], kwargs['allow_redirects']), ((10, 120), False))
        with Image.open(self.salida) as imagen:
            self.assertEqual((imagen.format, imagen.size), ('JPEG', (900, 1125)))
            self.assertGreaterEqual(imagen.size[0] / imagen.size[1], 0.8)

    def test_1_1_y_png(self):
        self.salida = os.path.join(self.directorio, 'pieza.png')
        cliente = Cliente(Respuesta(datos={'base_resp': {'status_code': 0}, 'data': {'image_base64': [png(1024, 1024)]}}))
        self.assertEqual(self.correr(cliente, proporcion='1:1'), (0, f'OK 1024x1024 {self.salida}'))
        self.assertEqual(cliente.llamadas[0][1]['json']['aspect_ratio'], '1:1')
        with Image.open(self.salida) as imagen:
            self.assertEqual(imagen.format, 'PNG')

    def test_errores_sin_clave_en_la_salida(self):
        casos = (
            (Cliente(Respuesta(datos={'base_resp': {'status_code': 1004, 'status_msg': f'invalid key {CLAVE}'}})), 'ERROR autenticacion 1004'),
            (Cliente(Respuesta(datos={'base_resp': {'status_code': 1008}})), 'ERROR saldo 1008'),
            (Cliente(Respuesta(estado=500, datos={})), 'ERROR http 500'),
            (Cliente(Respuesta(datos={'base_resp': {'status_code': 0}, 'data': {'image_base64': []},
                                      'metadata': {'failed_count': 1}})), 'ERROR contenido bloqueada'),
            (Cliente(Respuesta(datos={'base_resp': {'status_code': 0}, 'data': {'image_base64': ['bm8gZXMgdW5hIGltYWdlbg==']}})),
             'ERROR respuesta imagen_ilegible'),
            (Cliente(error=requests.ConnectionError(f'https://api.minimax.io?key={CLAVE}')), 'ERROR red'),
        )
        for cliente, esperado in casos:
            self.assertEqual(self.correr(cliente), (1, esperado))
            self.assertFalse(os.path.exists(self.salida))

    def test_tiempo_de_espera_sin_reintentos(self):
        cliente = Cliente(error=requests.Timeout('lento'))
        self.assertEqual(self.correr(cliente), (1, 'ERROR tiempo'))
        self.assertEqual(len(cliente.llamadas), 1)

    def test_la_clave_se_lee_como_en_registrar_clave_ia(self):
        cliente = Cliente()
        enlace = os.path.join(self.directorio, 'enlace.txt')
        os.symlink(self.clave, enlace)
        casos = [(enlace, 'enlace'), (self.directorio, 'no_regular')]
        for nombre, contenido, codigo in (('grande.txt', 'x' * 5000, 'demasiado_grande'), ('espacios.txt', 'abc def', 'formato'),
                                          ('vacia.txt', '\n', 'vacia')):
            ruta = os.path.join(self.directorio, nombre)
            with open(ruta, 'w', encoding='utf-8') as archivo:
                archivo.write(contenido)
            os.chmod(ruta, 0o600)
            casos.append((ruta, codigo))
        for ruta, codigo in casos:
            self.clave = ruta
            self.assertEqual(self.correr(cliente), (1, f'ERROR clave {codigo}'), ruta)
        self.assertEqual(cliente.llamadas, [])

    def test_no_pisa_la_salida_ni_sigue_enlaces(self):
        datos = {'base_resp': {'status_code': 0}, 'data': {'image_base64': [png(900, 1200)]}}
        with open(self.salida, 'wb') as archivo:
            archivo.write(b'previo')
        cliente = Cliente(Respuesta(datos=datos))
        self.assertEqual(self.correr(cliente), (1, 'ERROR archivo ya_existe'))
        self.assertEqual(cliente.llamadas, [])
        with open(self.salida, 'rb') as archivo:
            self.assertEqual(archivo.read(), b'previo')
        self.assertEqual(self.correr(Cliente(Respuesta(datos=datos)), '--sobrescribir'), (0, f'OK 900x1125 {self.salida}'))
        objetivo = os.path.join(self.directorio, 'objetivo.jpg')
        with open(objetivo, 'wb') as archivo:
            archivo.write(b'intacto')
        self.salida = os.path.join(self.directorio, 'enlace.jpg')
        os.symlink(objetivo, self.salida)
        self.assertEqual(self.correr(Cliente(Respuesta(datos=datos))), (1, 'ERROR archivo ya_existe'))
        self.assertEqual(self.correr(Cliente(Respuesta(datos=datos)), '--sobrescribir'), (1, 'ERROR archivo enlace'))
        with open(objetivo, 'rb') as archivo:
            self.assertEqual(archivo.read(), b'intacto')
        self.assertTrue(os.path.islink(self.salida))
        self.assertTrue(script.guardar(base64.b64decode(png(10, 10)), '1:1', os.path.join(self.directorio, 'nueva.jpg')))
        with self.assertRaises(script.ErrorImagen):
            script.guardar(base64.b64decode(png(10, 10)), '1:1', os.path.join(self.directorio, 'nueva.jpg'))

    def test_la_clave_debe_tener_permisos_600(self):
        os.chmod(self.clave, 0o644)
        cliente = Cliente()
        self.assertEqual(self.correr(cliente), (1, 'ERROR clave permisos_no_600'))
        self.assertEqual(cliente.llamadas, [])
        os.remove(self.clave)
        self.assertEqual(self.correr(cliente), (1, 'ERROR clave no_existe'))


if __name__ == '__main__':
    unittest.main()
