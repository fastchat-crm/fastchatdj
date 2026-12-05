"""Pruebas de `scripts/probar_version_meta.py`: solo lectura, sin tokens en la salida, con Meta simulado.
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py meta.test_probar_version_meta
"""
import os
import unittest
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase, TestCase

from whatsapp.test_cuentas_oauth import base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Respuesta:
    def __init__(self, estado=200, datos=None, json_valido=True):
        self.status_code, self.datos, self.json_valido = estado, datos, json_valido

    def json(self):
        if not self.json_valido:
            raise ValueError('no es json')
        return self.datos


class Meta:
    def __init__(self, respuestas):
        self.respuestas, self.llamadas = respuestas, []

    def __call__(self, url, params=None, headers=None, timeout=None):
        self.llamadas.append({'url': url, 'params': params, 'headers': headers, 'timeout': timeout})
        resultado = self.respuestas.get(url.rsplit('/', 1)[-1])
        if isinstance(resultado, Exception):
            raise resultado
        return resultado


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigInstagram, ConfigMessenger, ConfigMeta, SesionWhatsApp
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)

        def sesion(proveedor, nombre, **extra):
            return SesionWhatsApp.objects.create(nombre=nombre, session_id=f'{proveedor}-{nombre}', proveedor=proveedor,
                                                 usuario=self.yo, estado='conectado', **extra)

        self.wa, self.ig, self.fb = sesion('meta', 'Ventas'), sesion('instagram', 'Marca'), sesion('messenger', 'Pagina')
        self.pausada = sesion('instagram', 'Pausada', activo=False)
        ConfigMeta.objects.create(sesion=self.wa, waba_id='w1', phone_number_id='111', access_token='TOKEN-WA-SECRETO')
        ConfigInstagram.objects.create(sesion=self.ig, ig_user_id='222', access_token='TOKEN-IG-SECRETO', username='marca')
        ConfigInstagram.objects.create(sesion=self.pausada, ig_user_id='444', access_token='TOKEN-PAUSADA', username='p')
        ConfigMessenger.objects.create(sesion=self.fb, page_id='333', access_token='TOKEN-FB-SECRETO', page_name='Pagina')
        from scripts import probar_version_meta
        self.script = probar_version_meta
        self.lineas = []

    def correr(self, meta, **opciones):
        return self.script.ejecutar(opciones.pop('version', 'v26.0'), salida=self.lineas.append, obtener=meta, pausa=0, **opciones)

    def test_prueba_cada_cuenta_activa_con_un_get_minimo(self):
        meta = Meta({'111': Respuesta(datos={'id': '111'}), '222': Respuesta(datos={'id': '222'}), '333': Respuesta(datos={'id': '333'})})
        self.assertEqual(self.correr(meta), (3, 0))
        self.assertEqual([c['url'] for c in meta.llamadas], [f'https://graph.facebook.com/v26.0/{i}' for i in ('111', '222', '333')])
        for llamada in meta.llamadas:
            self.assertEqual(llamada['params'], {'fields': 'id'})
            self.assertTrue(llamada['headers']['Authorization'].startswith('Bearer TOKEN-'))
            self.assertNotIn('TOKEN', llamada['url'])
            self.assertNotIn('access_token', llamada['params'])
        self.assertIn('Versión de Graph API probada: v26.0', self.lineas[0])
        self.assertEqual(self.lineas[-1], 'Resultado: 3 OK, 0 con error.')

    def test_la_salida_nunca_trae_tokens_ni_el_texto_crudo_del_error(self):
        meta = Meta({
            '111': Respuesta(400, {'error': {'code': 190, 'message': 'Invalid OAuth access token TOKEN-WA-SECRETO'}}),
            '222': Respuesta(400, {'error': {'code': 100, 'error_subcode': 33, 'message': 'texto crudo TOKEN-IG-SECRETO'}}),
            '333': RuntimeError('fallo con TOKEN-FB-SECRETO en la URL'),
        })
        self.assertEqual(self.correr(meta), (0, 3))
        salida = '\n'.join(self.lineas)
        self.assertNotIn('TOKEN', salida)
        self.assertNotIn('texto crudo', salida)
        self.assertIn('[ERROR] whatsapp  Ventas: código 190: Token inválido o vencido', salida)
        self.assertIn('código 100/33', salida)
        self.assertIn('sin respuesta (RuntimeError)', salida)

    def test_respuestas_raras_se_cuentan_como_error(self):
        meta = Meta({'111': Respuesta(502, None, json_valido=False), '222': Respuesta(200, {'sin_id': True}), '333': Respuesta(500, {})})
        self.assertEqual(self.correr(meta), (0, 3))
        self.assertIn('no es JSON (HTTP 502)', '\n'.join(self.lineas))

    def test_filtros_por_red_y_limite_y_cuentas_pausadas(self):
        meta = Meta({'222': Respuesta(datos={'id': '222'})})
        self.assertEqual(self.correr(meta, solo='instagram'), (1, 0))
        self.assertEqual([c['url'].rsplit('/', 1)[-1] for c in meta.llamadas], ['222'])

    def test_sin_cuentas_lo_dice(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.update(activo=False)
        self.assertEqual(self.correr(Meta({})), (0, 0))
        self.assertIn('No hay cuentas conectadas que probar.', self.lineas)

    def test_no_escribe_nada_en_la_base(self):
        from whatsapp.models import ConfigInstagram, ConfigMessenger, ConfigMeta, SesionWhatsApp
        antes = [m.objects.count() for m in (SesionWhatsApp, ConfigMeta, ConfigInstagram, ConfigMessenger)]
        fecha = SesionWhatsApp.objects.get(pk=self.ig.pk).fecha_modificacion
        self.correr(Meta({'111': Respuesta(datos={'id': '1'}), '222': Respuesta(datos={'id': '2'}), '333': Respuesta(datos={'id': '3'})}))
        despues = [m.objects.count() for m in (SesionWhatsApp, ConfigMeta, ConfigInstagram, ConfigMessenger)]
        self.assertEqual((antes, SesionWhatsApp.objects.get(pk=self.ig.pk).fecha_modificacion), (despues, fecha))


class FuenteTest(SimpleTestCase):
    def leer(self):
        with open(os.path.join(RAIZ, 'scripts/probar_version_meta.py'), encoding='utf-8') as archivo:
            return archivo.read()

    def test_solo_lectura(self):
        fuente = self.leer()
        for escritura in ('.save(', '.create(', '.update(', '.delete(', 'requests.post', 'requests.put', 'requests.delete', 'bulk_', 'get_or_create'):
            self.assertNotIn(escritura, fuente, escritura)

    def test_el_token_solo_va_en_el_encabezado(self):
        fuente = self.leer()
        self.assertIn("headers={'Authorization': f'Bearer {token}'}", fuente)
        self.assertNotIn("'access_token':", fuente)
        self.assertNotIn('print(token', fuente)

    def test_valida_la_version(self):
        from scripts import probar_version_meta as script
        self.assertEqual(script.main(['--version', 'latest']), 2)
        self.assertTrue(script.VERSION_VALIDA.match('v26.0'))
        self.assertFalse(script.VERSION_VALIDA.match('26.0'))


if __name__ == '__main__':
    unittest.main()
