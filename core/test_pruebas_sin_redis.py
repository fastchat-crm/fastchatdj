"""Con `fastchatdj.ajustes_prueba_memoria` ninguna prueba llega al Redis real: `whatsapp.estado_compartido` no crea
cliente (`ESTADO_COMPARTIDO_SOLO_LOCAL`) y todo lo que arma un cliente con los ajustes apunta a 127.0.0.1:1:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py core.test_pruebas_sin_redis
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.test import SimpleTestCase  # noqa: E402

from whatsapp import estado_compartido  # noqa: E402


class SinRedisTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_los_ajustes_de_prueba_apuntan_a_un_puerto_cerrado(self):
        self.assertTrue(settings.ESTADO_COMPARTIDO_SOLO_LOCAL)
        self.assertEqual((settings.REDIS_HOST, int(settings.REDIS_PORT)), ('127.0.0.1', 1))
        self.assertEqual(settings.CHANNEL_LAYERS['default']['CONFIG']['hosts'], [('127.0.0.1', 1)])
        self.assertEqual(settings.CHANNEL_LAYERS['default']['BACKEND'], 'channels.layers.InMemoryChannelLayer')
        self.assertEqual(settings.CACHES['default']['BACKEND'], 'django.core.cache.backends.locmem.LocMemCache')

    def test_conexion_no_crea_ningun_cliente_de_redis(self):
        import redis
        with mock.patch.object(redis, 'Redis', side_effect=AssertionError('se creó un cliente de Redis')) as cliente, \
                mock.patch.object(redis.Redis, 'from_url', side_effect=AssertionError('from_url'), create=True):
            with self.assertRaises(estado_compartido.SoloLocal):
                estado_compartido._conexion()
            self.assertIsInstance(estado_compartido.SoloLocal('x'), ConnectionError)
            cliente.assert_not_called()

    def test_la_api_funciona_con_la_cache_local_sin_avisos_de_fallo(self):
        import redis
        conectar = mock.patch('redis.connection.Connection.connect',
                              side_effect=AssertionError('conexión a Redis'))
        conectar.start()
        self.addCleanup(conectar.stop)
        with self.assertNoLogs('whatsapp.estado_compartido', level='ERROR'):
            self.assertTrue(estado_compartido.add('prueba:sin_redis', 1, ttl=60))
            self.assertFalse(estado_compartido.add('prueba:sin_redis', 2, ttl=60))
            self.assertEqual(estado_compartido.get('prueba:sin_redis'), 1)
            self.assertEqual(estado_compartido.incr('prueba:contador', ttl=60), 1)
            self.assertEqual(estado_compartido.incr('prueba:contador', ttl=60), 2)
            estado_compartido.set('prueba:valor', {'a': 1}, ttl=60)
            self.assertEqual(estado_compartido.get('prueba:valor'), {'a': 1})
            estado_compartido.delete_many(['prueba:valor', 'prueba:sin_redis'])
            self.assertIsNone(estado_compartido.get('prueba:valor'))
        self.assertTrue(redis)

    def test_el_cliente_de_publicacion_apunta_al_puerto_cerrado(self):
        from whatsapp import redis_publish
        opciones = redis_publish.redis_client.connection_pool.connection_kwargs
        self.assertEqual((opciones['host'], int(opciones['port'])), ('127.0.0.1', 1))

    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)
