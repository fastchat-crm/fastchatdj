"""Decorador `core.funciones.rate_limit`: contador por vista, por IP y por ventana en `whatsapp.estado_compartido`
(compartido entre workers), con la IP real del último valor de X-Forwarded-For. Redis falso, nunca el real:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py core.test_rate_limit
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.http import JsonResponse  # noqa: E402
from django.test import RequestFactory, SimpleTestCase  # noqa: E402

from core.funciones import rate_limit  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402


class RedisFalso:
    def __init__(self):
        self.datos, self.vence = {}, {}

    def incrby(self, clave, cantidad):
        self.datos[clave] = int(self.datos.get(clave) or 0) + cantidad
        return self.datos[clave]

    def ttl(self, clave):
        return self.vence.get(clave, -1)

    def expire(self, clave, segundos):
        self.vence[clave] = segundos
        return True


@rate_limit(limit=3, seconds=60)
def vista_a(request):
    return JsonResponse({'ok': 'a'})


@rate_limit(limit=3, seconds=60)
def vista_b(request):
    return JsonResponse({'ok': 'b'})


class RateLimitTest(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.redis = RedisFalso()
        aislar = mock.patch.object(estado_compartido, '_conexion', return_value=self.redis)
        aislar.start()
        self.addCleanup(aislar.stop)
        reloj = mock.patch('time.time', return_value=1_800_000_010.0)
        reloj.start()
        self.addCleanup(reloj.stop)
        self.fabrica = RequestFactory()

    def pedir(self, vista, ip='203.0.113.7', xff=None, remoto=''):
        extra = {'REMOTE_ADDR': remoto}
        if xff is not None:
            extra['HTTP_X_FORWARDED_FOR'] = xff
        elif ip:
            extra['HTTP_X_FORWARDED_FOR'] = ip
        return vista(self.fabrica.post('/x/', **extra)).status_code

    def test_el_limite_se_cumple(self):
        self.assertEqual([self.pedir(vista_a) for _ in range(5)], [200, 200, 200, 429, 429])

    def test_dos_vistas_no_comparten_contador(self):
        for _ in range(3):
            self.assertEqual(self.pedir(vista_a), 200)
        self.assertEqual(self.pedir(vista_a), 429)
        self.assertEqual([self.pedir(vista_b) for _ in range(3)], [200, 200, 200])
        claves = sorted(self.redis.datos)
        self.assertEqual(len(claves), 2)
        self.assertTrue(any('core.test_rate_limit.vista_a:203.0.113.7:' in c for c in claves), claves)
        self.assertTrue(any('core.test_rate_limit.vista_b:203.0.113.7:' in c for c in claves), claves)

    def test_dos_ip_no_comparten_contador(self):
        for _ in range(3):
            self.pedir(vista_a, ip='203.0.113.7')
        self.assertEqual(self.pedir(vista_a, ip='203.0.113.7'), 429)
        self.assertEqual(self.pedir(vista_a, ip='198.51.100.9'), 200)

    def test_con_varios_saltos_toma_el_ultimo_que_agrega_nginx(self):
        for falsa in ('1.1.1.1', '2.2.2.2', '3.3.3.3'):
            self.assertEqual(self.pedir(vista_a, xff=f'{falsa}, 203.0.113.7'), 200)
        self.assertEqual(self.pedir(vista_a, xff='9.9.9.9, 8.8.8.8 , 203.0.113.7'), 429)
        self.assertEqual(self.pedir(vista_a, xff='203.0.113.7, 198.51.100.9'), 200)
        self.assertTrue(all(':203.0.113.7:' in c or ':198.51.100.9:' in c for c in self.redis.datos))

    def test_sin_x_forwarded_for_usa_remote_addr(self):
        for _ in range(3):
            self.assertEqual(self.pedir(vista_a, ip='', remoto='192.0.2.5'), 200)
        self.assertEqual(self.pedir(vista_a, ip='', remoto='192.0.2.5'), 429)
        self.assertEqual(self.pedir(vista_a, ip='', remoto='192.0.2.6'), 200)

    def test_llave_con_ventana_y_ttl_y_la_ventana_siguiente_empieza_de_cero(self):
        for _ in range(3):
            self.pedir(vista_a)
        clave = estado_compartido.PREFIJO + 'rate:core.test_rate_limit.vista_a:203.0.113.7:30000000'
        self.assertEqual((self.redis.datos[clave], self.redis.vence[clave]), (3, 60))
        with mock.patch('time.time', return_value=1_800_000_070.0):
            self.assertEqual(self.pedir(vista_a), 200)

    def test_si_redis_falla_cae_a_la_cache_local_y_sigue_limitando(self):
        with mock.patch.object(estado_compartido, '_conexion', side_effect=ConnectionError('sin Redis')):
            self.assertEqual([self.pedir(vista_b) for _ in range(4)], [200, 200, 200, 429])

    def test_las_vistas_reales_conservan_su_limite_y_su_nombre(self):
        from crm import api_ia, chat_widget
        self.assertEqual(api_ia.consultar_ia_view.__name__, 'consultar_ia_view')
        self.assertEqual(chat_widget.widget_mensaje_view.__name__, 'widget_mensaje_view')
        self.assertTrue(getattr(api_ia.consultar_ia_view, 'csrf_exempt', False))
        self.assertTrue(getattr(chat_widget.widget_mensaje_view, 'csrf_exempt', False))

    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)

    def test_nginx_de_produccion_agrega_la_ip_con_proxy_add_x_forwarded_for(self):
        ruta = os.path.join(settings.BASE_DIR, 'fastchatdj.conf')
        if os.path.exists(ruta):
            with open(ruta, encoding='utf-8') as archivo:
                self.assertIn('X-Forwarded-For $proxy_add_x_forwarded_for', archivo.read())
