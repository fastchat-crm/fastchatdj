"""Pruebas de «Precios por unidad» y de los enlaces oficiales de precios en Modelos y precios: el precio por imagen, por
segundo, por pista o por vista se escribe en `PrecioModeloIA` (USD por unidad de presentación), manda sobre la tabla fija,
quita la marca «por confirmar» y solo lo guarda el administrador de la plataforma.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_precios_unidad
"""
from crm import costos_ia, view_centro_ia_precios as vista
from crm.models import ApiKeyIA, PrecioModeloIA
from crm.test_precios_topes import Base, setUpModule, tearDownModule  # noqa: F401


class PrecioPorUnidadTest(Base):
    def test_sin_precio_propio_manda_la_tabla_y_los_modelos_estimados_salen_por_confirmar(self):
        self.assertEqual(costos_ia.precio_por_unidad('magnific-flux-2-pro', 'imagen'), 0.05)
        self.assertEqual(costos_ia.precio_por_unidad('magnific-flux-2-pro', 'segundo'), None)
        for modelo in ('magnific-change-camera', 'magnific-google-lyria', 'magnific-kling-v2-6-pro', 'hailuo'):
            self.assertTrue(costos_ia.precio_por_confirmar(modelo), modelo)
        self.assertFalse(costos_ia.precio_por_confirmar('magnific-flux-2-pro'))

    def test_el_precio_que_escribe_el_administrador_manda_y_quita_por_confirmar(self):
        estado, datos = self.llamar(vista.guardar_precio, {'modelo': 'magnific-change-camera', 'precio': '0,08'})
        self.assertFalse(datos['error'], datos)
        fila = PrecioModeloIA.objects.get(modelo='magnific-change-camera', status=True)
        self.assertEqual((str(fila.precio_entrada), str(fila.precio_salida)), ('0.0800', '0.0000'))
        self.assertEqual(costos_ia.precio_por_unidad('magnific-change-camera', 'imagen'), 0.08)
        self.assertFalse(costos_ia.precio_por_confirmar('magnific-change-camera'))
        self.assertAlmostEqual(costos_ia.costo_unidades('magnific-change-camera', 'imagen', 3, 0, 3000), 0.24)
        self.llamar(vista.guardar_precio, {'modelo': 'magnific-change-camera', 'precio': '0.1'})
        self.assertEqual(PrecioModeloIA.objects.filter(modelo='magnific-change-camera', status=True).count(), 1)
        self.assertEqual(costos_ia.precio_por_unidad('magnific-change-camera', 'imagen'), 0.1)

    def test_la_pista_se_escribe_por_pista_y_se_cuenta_por_segundo(self):
        self.llamar(vista.guardar_precio, {'modelo': 'magnific-google-lyria', 'precio': '0.09'})
        self.assertAlmostEqual(costos_ia.precio_por_unidad('magnific-google-lyria', 'segundo'), 0.003)
        self.assertAlmostEqual(costos_ia.costo_unidades('magnific-google-lyria', 'segundo', 30, 0, 1000), 0.09)
        fila = [f for f in costos_ia.filas_unidad({'magnific-google-lyria': PrecioModeloIA.objects.get(modelo='magnific-google-lyria')})
                if f['modelo'] == 'magnific-google-lyria'][0]
        self.assertEqual((fila['rotulo'], fila['sugerido'], fila['precio'], fila['por_confirmar']), ('por pista', '0.06', '0.09', False))

    def test_una_fila_de_un_modelo_de_unidad_no_se_lee_como_precio_por_millon(self):
        self.llamar(vista.guardar_precio, {'modelo': 'image-01', 'precio': '0.01'})
        self.assertEqual(costos_ia.costo_unidades('image-01', 'imagen', 2, 0, 2000), 0.02)
        self.assertEqual(costos_ia._tarifa_en_base('image-01'), None)
        self.assertEqual(costos_ia._tarifa('image-01'), (0.0, 3.5))

    def test_quitar_la_fila_devuelve_la_estimacion(self):
        self.llamar(vista.guardar_precio, {'modelo': 'magnific-kling-v2-6-pro', 'precio': '0.2'})
        fila = PrecioModeloIA.objects.get(modelo='magnific-kling-v2-6-pro', status=True)
        self.llamar(vista.eliminar_precio, {'pk': fila.pk})
        self.assertEqual(costos_ia.precio_por_unidad('magnific-kling-v2-6-pro', 'segundo'), 0.045)
        self.assertTrue(costos_ia.precio_por_confirmar('magnific-kling-v2-6-pro'))

    def test_validaciones_y_permiso(self):
        for datos in ({'modelo': 'gpt-4o-mini', 'precio': '1'}, {'modelo': 'image-01', 'precio': ''},
                      {'modelo': 'image-01', 'precio': 'abc'}, {'modelo': 'image-01', 'precio': '-1'},
                      {'modelo': 'image-01', 'precio': '10001'}, {'modelo': 'image-01', 'precio': '0.00001'}):
            self.assertTrue(self.llamar(vista.guardar_precio, datos)[1]['error'], datos)
        self.assertFalse(PrecioModeloIA.objects.exists())
        estado, datos = self.llamar(vista.guardar_precio, {'modelo': 'image-01', 'precio': '0.01'}, self.comun)
        self.assertEqual(estado, 403)
        self.assertFalse(PrecioModeloIA.objects.exists())


class EnlacesOficialesTest(Base):
    def test_cada_proveedor_de_pago_tiene_su_enlace_https_y_los_locales_no(self):
        for proveedor in (2, 3, 4, 6, 7, 9, 10):
            self.assertTrue(costos_ia.ENLACES_PRECIOS[proveedor].startswith('https://'), proveedor)
        self.assertNotIn(5, costos_ia.ENLACES_PRECIOS)
        self.assertNotIn(8, costos_ia.ENLACES_PRECIOS)
        self.assertIn('docs.magnific.com/pricing', costos_ia.enlace_precios('magnific-flux-2-pro'))
        self.assertIn('minimax', costos_ia.enlace_precios('image-01'))
        self.assertIn('ai.google.dev', costos_ia.enlace_precios('gemini-2.5-flash'))
        self.assertIn('openai', costos_ia.enlace_precios('gpt-4o-mini'))
        self.assertIn('claude', costos_ia.enlace_precios('claude-sonnet-4'))
        self.assertEqual(costos_ia.enlace_precios('gemma3'), '')
        self.assertEqual(costos_ia.enlace_precios('llama3'), '')

    def test_el_proveedor_sale_de_la_clave_real_cuando_el_nombre_es_ambiguo(self):
        ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='x', alias='h', proveedor=7, modelo='DeepSeek-V3')
        proveedores = costos_ia.proveedores_de(['DeepSeek-V3', 'otro'])
        self.assertEqual(proveedores, {'deepseek-v3': 7})
        self.assertIn('huaweicloud', costos_ia.enlace_precios('DeepSeek-V3', proveedores))

    def test_la_pantalla_muestra_precios_por_unidad_estado_y_enlace_solo_a_quien_corresponde(self):
        PrecioModeloIA.objects.create(modelo='gpt-4o-mini', precio_entrada=1, precio_salida=2)
        PrecioModeloIA.objects.create(modelo='gemma3', precio_entrada=1, precio_salida=2)
        self.llamar(vista.guardar_precio, {'modelo': 'magnific-flux-2-pro', 'precio': '0.07'})
        estado, datos = self.llamar(vista.precios_topes, {'parte': 'precios'})
        html = datos['html']
        self.assertIn('Precios por unidad', html)
        for rotulo in ('por imagen', 'por pista', 'por vista', 'por segundo de video'):
            self.assertIn(rotulo, html)
        self.assertIn('Por confirmar', html)
        self.assertIn('Confirmado por ti', html)
        self.assertIn('target="_blank" rel="noopener noreferrer">Ver precios oficiales', html)
        self.assertIn('https://docs.magnific.com/pricing', html)
        self.assertIn('https://developers.openai.com/api/docs/pricing', html)
        fila_gemma = html.split('gemma3')[1].split('</tr>')[0]
        self.assertNotIn('Ver precios oficiales', fila_gemma)
        self.assertEqual(html.count('name="precio"'), len(costos_ia.PRECIOS_USD_POR_UNIDAD))
