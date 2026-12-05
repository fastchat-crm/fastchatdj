"""Ningún .py del repositorio guarda un token de bot de Telegram en claro. Sin base de datos.

    correr_pruebas.py core.test_sin_token_telegram
"""
import os
import re
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCLUIDOS = {'venv', '.git', 'node_modules', '__pycache__'}
PATRON = re.compile(r'\d{8,10}:[A-Za-z0-9_-]{35}')


def _hallazgos():
    """Rutas y líneas con el patrón; nunca el valor encontrado."""
    for carpeta, subcarpetas, archivos in os.walk(RAIZ):
        subcarpetas[:] = [d for d in subcarpetas if d not in EXCLUIDOS]
        for nombre in archivos:
            if not nombre.endswith('.py'):
                continue
            ruta = os.path.join(carpeta, nombre)
            with open(ruta, encoding='utf-8', errors='ignore') as archivo:
                for numero, linea in enumerate(archivo, 1):
                    if PATRON.search(linea):
                        yield f'{os.path.relpath(ruta, RAIZ)}:{numero}'


class SinTokenTelegramTest(unittest.TestCase):
    def test_ningun_py_tiene_un_token_de_telegram(self):
        self.assertEqual(list(_hallazgos()), [])

    def test_el_patron_reconoce_un_token(self):
        falso = '1234567890:' + 'A' * 35
        self.assertTrue(PATRON.search(f"api = '{falso}'"))
        self.assertFalse(PATRON.search("chats = ['1078235324']"))
