"""Whisper y torch no se cargan al arrancar (whatsapp/transcribe_whatsapp_audio.py y
fastchatdj/__init__.py). Sin base de datos.

    correr_pruebas.py whatsapp.test_transcripcion_perezosa

Las comprobaciones de arranque corren en un proceso aparte: en el proceso de pruebas
otro módulo podría haber importado torch antes.
"""
import os
import subprocess
import sys
import types
from unittest import mock

from django.test import SimpleTestCase

from whatsapp import transcribe_whatsapp_audio as transcripcion

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ARRANQUE = """
import sys
import django
django.setup()
import whatsapp.services
print('whisper=%d torch=%d' % ('whisper' in sys.modules, 'torch' in sys.modules))
import whisper
print('al_transcribir_torch=%d' % ('torch' in sys.modules))
"""


def _proceso_limpio():
    entorno = {k: v for k, v in os.environ.items() if k not in ('USE_TORCH', 'TRANSFORMERS_VERBOSITY')}
    entorno['PYTHONDONTWRITEBYTECODE'] = '1'
    return subprocess.run([sys.executable, '-c', ARRANQUE], cwd=RAIZ, env=entorno,
                          capture_output=True, text=True, timeout=300)


class ArranqueSinTorchTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.resultado = _proceso_limpio()

    def test_el_proceso_termina_bien(self):
        self.assertEqual(self.resultado.returncode, 0, self.resultado.stderr[-2000:])

    def test_arrancar_no_carga_whisper_ni_torch(self):
        self.assertIn('whisper=0 torch=0', self.resultado.stdout, self.resultado.stderr[-2000:])

    def test_whisper_sigue_trayendo_torch_cuando_se_usa(self):
        self.assertIn('al_transcribir_torch=1', self.resultado.stdout, self.resultado.stderr[-2000:])

    def test_transformers_no_avisa_por_stderr(self):
        self.assertNotIn('None of PyTorch', self.resultado.stderr)


class TranscribirTest(SimpleTestCase):
    def setUp(self):
        transcripcion._MODELOS_WHISPER.clear()
        self.addCleanup(transcripcion._MODELOS_WHISPER.clear)

    def test_importa_whisper_al_transcribir_y_cachea_el_modelo(self):
        modelo = mock.Mock()
        modelo.transcribe.return_value = {'text': 'hola'}
        falso = types.ModuleType('whisper')
        falso.load_model = mock.Mock(return_value=modelo)
        with mock.patch.dict(sys.modules, {'whisper': falso}):
            self.assertEqual(transcripcion.transcribe_audio('a.wav', 'base', 'es'), 'hola')
            self.assertEqual(transcripcion.transcribe_audio('b.wav', 'base', 'es'), 'hola')
        falso.load_model.assert_called_once_with('base')
        modelo.transcribe.assert_called_with('b.wav', language='es')
