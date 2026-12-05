"""Texto de error que ve la persona (`core/errores_usuario.py`). Sin base de datos.

    correr_pruebas.py core.test_errores_usuario
"""
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from core.errores_usuario import MENSAJE_GENERAL, es_error_tecnico, mensaje_de_error


def _peticion(superusuario=False):
    return SimpleNamespace(method='POST', path='/whatsapp/contacto/', user=SimpleNamespace(pk=3, is_superuser=superusuario))


class MensajeDeErrorTest(SimpleTestCase):
    def test_los_avisos_de_negocio_pasan_tal_cual(self):
        for ex in (NameError('No se encontró la conversación.'), ValueError('La fecha seleccionada no puede ser anterior al día de hoy.')):
            self.assertEqual(mensaje_de_error(_peticion(), ex), str(ex))

    def test_validacion_muestra_el_primer_mensaje(self):
        self.assertEqual(mensaje_de_error(_peticion(), ValidationError('Etiqueta no encontrada.')), 'Etiqueta no encontrada.')

    def test_un_error_tecnico_se_cambia_por_un_texto_claro(self):
        for ex in (KeyError('pk'), AttributeError("'NoneType' object has no attribute 'id'"), TypeError('x'),
                   ValueError("invalid literal for int() with base 10: 'abc'"), ConnectionError('Errno 111')):
            with self.assertLogs('core.errores_usuario', level='ERROR'):
                texto = mensaje_de_error(_peticion(), ex)
            self.assertEqual(texto, MENSAJE_GENERAL)
            self.assertNotIn('NoneType', texto)

    def test_el_superusuario_ve_el_detalle_tecnico(self):
        with self.assertLogs('core.errores_usuario', level='ERROR'):
            texto = mensaje_de_error(_peticion(True), KeyError('pk'))
        self.assertTrue(texto.startswith(MENSAJE_GENERAL))
        self.assertIn('KeyError', texto)

    def test_el_error_tecnico_queda_en_el_log_con_la_ruta(self):
        with self.assertLogs('core.errores_usuario', level='ERROR') as registro:
            mensaje_de_error(_peticion(), KeyError('pk'))
        self.assertIn('/whatsapp/contacto/', registro.output[0])

    def test_texto_propio_y_forzar_tecnico(self):
        with self.assertLogs('core.errores_usuario', level='ERROR'):
            texto = mensaje_de_error(_peticion(), Exception('provider said: 500 upstream'), 'No pudimos generar la campaña.', tecnico=True)
        self.assertEqual(texto, 'No pudimos generar la campaña.')

    def test_valueerror_crudos_de_python_dan_el_texto_claro(self):
        for ex in (ValueError('Invalid isoformat string: abc'), ValueError('day is out of range for month'),
                   ValueError("time data 'x' does not match format '%Y'")):
            with self.assertLogs('core.errores_usuario', level='ERROR'):
                self.assertEqual(mensaje_de_error(_peticion(), ex), MENSAJE_GENERAL)

    def test_registro_inexistente_se_anota_como_aviso_sin_traza(self):
        from django.core.exceptions import ObjectDoesNotExist
        with self.assertLogs('core.errores_usuario', level='WARNING') as registro:
            self.assertEqual(mensaje_de_error(_peticion(), ObjectDoesNotExist('Contacto matching query does not exist.')), MENSAJE_GENERAL)
        self.assertEqual(registro.records[0].levelname, 'WARNING')
        self.assertIsNone(registro.records[0].exc_info)

    def test_clasificacion(self):
        self.assertFalse(es_error_tecnico(NameError('x')))
        self.assertFalse(es_error_tecnico(Exception('Falta el nombre.')))
        self.assertTrue(es_error_tecnico(Exception('SELECT * FROM x')))
