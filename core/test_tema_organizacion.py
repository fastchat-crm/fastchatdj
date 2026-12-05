"""Pruebas de `core/tema_organizacion.py`. No necesitan Django:

    python -m unittest core.test_tema_organizacion -v
"""
import os
import re
import unittest

from core import tema_organizacion as t

EXTREMOS = {
    'blanco': '#ffffff',
    'negro': '#000000',
    'amarillo': '#ffff00',
    'cian_marca': '#00cdff',
    'gris_medio': '#808080',
    'azul_noche': '#1e293b',
    'base': '#007b99',
}


def _parejas_aa(tema):
    v = tema['variables']
    return {
        'enlace sobre blanco': (v['--fc-accion'], t.BLANCO),
        'texto del botón': (v['--fc-accion-contraste'], v['--fc-accion']),
        'texto del botón al pasar': (v['--fc-accion-contraste'], v['--fc-accion-hover']),
        'enlace al pasar': (v['--fc-accion-hover'], t.BLANCO),
        'enlace sobre suave': (v['--fc-accion'], v['--fc-accion-suave']),
        'enlace sobre tinte de 6 %': (v['--fc-accion'], t.tinte(v['--fc-accion'], 0.06)),
        'hover sobre suave': (v['--fc-accion-hover'], v['--fc-accion-suave']),
        'texto oscuro sobre suave': (t.OSCURO, v['--fc-accion-suave']),
        'secundario como texto sobre blanco': (v['--fc-secundario'], t.BLANCO),
        'secundario sobre su tinte de 10 %': (v['--fc-secundario'], t.tinte(v['--fc-secundario'], 0.10)),
        'texto sobre secundario': (v['--fc-secundario-contraste'], v['--fc-secundario']),
    }


class ValidacionHexTest(unittest.TestCase):
    def test_acepta_y_normaliza_a_minusculas(self):
        self.assertEqual(t.normalizar_hex('#00CDFF'), '#00cdff')
        self.assertEqual(t.normalizar_hex('#a1B2c3'), '#a1b2c3')
        self.assertTrue(t.es_hex_valido('#000000'))

    def test_rechaza_todo_lo_demas(self):
        for valor in ('#fff', 'ffffff', '#ffffff\n', ' #ffffff', '#ffffff ', '#gggggg', '#ffffff0',
                      'red', 'rgb(0,0,0)', '#ffffff;}body{color:red', '', None, 123, ['#ffffff'],
                      '＃ffffff', '#ｆｆｆｆｆｆ'):
            self.assertIsNone(t.normalizar_hex(valor), repr(valor))
            self.assertFalse(t.es_hex_valido(valor), repr(valor))

    def test_derivar_con_color_invalido_explica_el_formato(self):
        with self.assertRaisesRegex(ValueError, 'primario.*#RRGGBB'):
            t.derivar_tema('#fff', '#00cdff')
        with self.assertRaisesRegex(ValueError, 'secundario.*#RRGGBB'):
            t.derivar_tema('#007b99', 'azul')

    def test_rgb_a_hex_valida_canales(self):
        self.assertEqual(t.rgb_a_hex(0, 123, 153), '#007b99')
        for malo in ((256, 0, 0), (-1, 0, 0), (1.5, 0, 0), (True, 0, 0)):
            with self.assertRaises(ValueError):
                t.rgb_a_hex(*malo)


class ContrasteWcagTest(unittest.TestCase):
    def test_luminancia_extremos(self):
        self.assertAlmostEqual(t.luminancia('#ffffff'), 1.0, places=6)
        self.assertAlmostEqual(t.luminancia('#000000'), 0.0, places=6)

    def test_valores_conocidos(self):
        self.assertAlmostEqual(t.contraste('#ffffff', '#000000'), 21.0, places=6)
        self.assertAlmostEqual(t.contraste('#00cdff', '#00cdff'), 1.0, places=6)
        self.assertAlmostEqual(t.contraste('#007b99', '#ffffff'), 4.89, places=2)
        self.assertAlmostEqual(t.contraste('#00cdff', '#1f2937'), 7.81, places=2)
        self.assertAlmostEqual(t.contraste('#00cdff', '#ffffff'), 1.88, places=2)
        self.assertAlmostEqual(t.contraste('#767676', '#ffffff'), 4.54, places=2)

    def test_es_simetrico(self):
        self.assertEqual(t.contraste('#007b99', '#ffffff'), t.contraste('#ffffff', '#007b99'))

    def test_ratio_texto_trunca_y_usa_coma(self):
        self.assertEqual(t.ratio_texto(4.4999), '4,49:1')
        self.assertEqual(t.ratio_texto(4.5), '4,50:1')
        self.assertEqual(t.ratio_texto(21), '21,00:1')


class MezclaYOscurecidoTest(unittest.TestCase):
    def test_mezclar_extremos(self):
        self.assertEqual(t.mezclar('#007b99', '#ffffff', 0), '#007b99')
        self.assertEqual(t.mezclar('#007b99', '#ffffff', 1), '#ffffff')
        self.assertEqual(t.mezclar('#000000', '#ffffff', 0.5), '#808080')
        with self.assertRaises(ValueError):
            t.mezclar('#000000', '#ffffff', 1.5)

    def test_oscurecer_no_toca_lo_que_ya_cumple(self):
        self.assertEqual(t.oscurecer_hasta('#007b99'), '#007b99')
        self.assertEqual(t.oscurecer_hasta('#000000'), '#000000')

    def test_oscurecer_cian_conserva_tono_y_es_el_mas_claro_que_cumple(self):
        resultado = t.oscurecer_hasta('#00cdff')
        self.assertEqual(resultado, '#007b99')
        self.assertTrue(t.legible_como_texto(resultado))
        self.assertAlmostEqual(t.tono(resultado), t.tono('#00cdff'), delta=1.5)
        r, g, b = t.hex_a_rgb(resultado)
        un_poco_mas_claro = t.rgb_a_hex(r, min(g + 2, 255), min(b + 2, 255))
        self.assertFalse(t.legible_como_texto(un_poco_mas_claro))

    def test_oscurecer_blanco_da_un_gris_que_cumple_sobre_su_tinte(self):
        self.assertEqual(t.oscurecer_hasta('#ffffff'), '#717171')

    def test_oscurecer_con_otro_criterio(self):
        self.assertEqual(t.oscurecer_hasta('#ffffff', lambda c: t.contraste(c, t.BLANCO) >= 4.5), '#767676')

    def test_color_que_cumple_sobre_blanco_pero_no_sobre_su_tinte_tambien_se_oscurece(self):
        self.assertGreaterEqual(t.contraste('#0d6efd', t.BLANCO), 4.5)
        self.assertFalse(t.legible_como_texto('#0d6efd'))
        self.assertTrue(t.legible_como_texto(t.oscurecer_hasta('#0d6efd')))

    def test_oscurecer_amarillo_conserva_tono(self):
        resultado = t.oscurecer_hasta('#ffff00')
        self.assertTrue(t.legible_como_texto(resultado))
        self.assertAlmostEqual(t.tono(resultado), 60.0, delta=1.5)

    def test_tinte_equivale_a_rgba_sobre_blanco(self):
        self.assertEqual(t.tinte('#007b99', 1), '#007b99')
        self.assertEqual(t.tinte('#007b99', 0), '#ffffff')
        self.assertEqual(t.tinte('#000000', 0.06), '#f0f0f0')


class TextoContrasteTest(unittest.TestCase):
    def test_elige_blanco_u_oscuro(self):
        self.assertEqual(t.texto_contraste('#007b99'), t.BLANCO)
        self.assertEqual(t.texto_contraste('#000000'), t.BLANCO)
        self.assertEqual(t.texto_contraste('#00cdff'), t.OSCURO)
        self.assertEqual(t.texto_contraste('#ffffff'), t.OSCURO)
        self.assertEqual(t.texto_contraste('#ffff00'), t.OSCURO)

    def test_tono_medio_cae_a_negro(self):
        self.assertLess(t.contraste(t.BLANCO, '#808080'), t.AA_TEXTO)
        self.assertLess(t.contraste(t.OSCURO, '#808080'), t.AA_TEXTO)
        self.assertEqual(t.texto_contraste('#808080'), t.NEGRO)

    def test_siempre_cumple_aa_en_todo_el_rango_de_grises_y_primarios(self):
        muestras = ['#{0:02x}{0:02x}{0:02x}'.format(v) for v in range(0, 256, 5)]
        muestras += ['#{:02x}{:02x}{:02x}'.format(r, g, b)
                     for r in range(0, 256, 51) for g in range(0, 256, 51) for b in range(0, 256, 51)]
        for fondo in muestras:
            self.assertGreaterEqual(t.contraste(t.texto_contraste(fondo), fondo), t.AA_TEXTO, fondo)


class DerivarTemaTest(unittest.TestCase):
    def test_extremos_cumplen_aa_en_cada_pareja(self):
        for nombre, color in EXTREMOS.items():
            for secundario in EXTREMOS.values():
                tema = t.derivar_tema(color, secundario)
                for pareja, (texto, fondo) in _parejas_aa(tema).items():
                    self.assertGreaterEqual(
                        t.contraste(texto, fondo), t.AA_TEXTO,
                        '{} / {}: {} ({} sobre {})'.format(nombre, secundario, pareja, texto, fondo))

    def test_barrido_de_colores_cumple_aa(self):
        for r in range(0, 256, 51):
            for g in range(0, 256, 51):
                for b in range(0, 256, 51):
                    color = '#{:02x}{:02x}{:02x}'.format(r, g, b)
                    tema = t.derivar_tema(color, color)
                    for pareja, (texto, fondo) in _parejas_aa(tema).items():
                        self.assertGreaterEqual(t.contraste(texto, fondo), t.AA_TEXTO, color + ' ' + pareja)

    def test_devuelve_exactamente_las_8_variables_validas(self):
        tema = t.derivar_tema('#00cdff', '#ffff00')
        self.assertEqual(tuple(tema['variables'].keys()), t.VARIABLES)
        for nombre, valor in tema['variables'].items():
            if nombre.endswith('-rgb'):
                self.assertRegex(valor, r'^\d{1,3}, \d{1,3}, \d{1,3}$')
            else:
                self.assertTrue(t.es_hex_valido(valor), nombre)

    def test_rgb_corresponde_al_color(self):
        v = t.derivar_tema('#007b99', '#5d6480')['variables']
        self.assertEqual(v['--fc-accion-rgb'], '0, 123, 153')
        self.assertEqual(v['--fc-secundario-rgb'], '93, 100, 128')

    def test_paleta_base_queda_igual_y_sin_avisos(self):
        tema = t.derivar_tema('#007b99', '#5d6480')
        self.assertEqual(tema['ajustes'], [])
        self.assertEqual(tema['variables']['--fc-accion'], '#007b99')
        self.assertEqual(tema['variables']['--fc-accion-contraste'], t.BLANCO)
        self.assertEqual(tema['variables']['--fc-secundario'], '#5d6480')
        self.assertEqual(tema['variables']['--fc-secundario-contraste'], t.BLANCO)
        self.assertTrue(tema['es_base'])

    def test_cian_como_primario_se_ajusta_al_color_de_accion_base_y_avisa(self):
        tema = t.derivar_tema('#00CDFF', '#5d6480')
        self.assertEqual(tema['primario'], '#00cdff')
        self.assertEqual(tema['variables']['--fc-accion'], '#007b99')
        self.assertEqual(len(tema['ajustes']), 1)
        ajuste = tema['ajustes'][0]
        self.assertEqual(ajuste['campo'], 'primario')
        self.assertEqual(ajuste['usado'], tema['variables']['--fc-accion'])
        self.assertIn('#00cdff', ajuste['mensaje'])
        self.assertIn(ajuste['usado'], ajuste['mensaje'])
        self.assertIn('enlaces y botones', ajuste['mensaje'])
        self.assertFalse(tema['es_base'])

    def test_cian_como_secundario_se_oscurece_porque_tambien_es_texto(self):
        tema = t.derivar_tema('#007b99', '#00cdff')
        self.assertEqual([a['campo'] for a in tema['ajustes']], ['secundario'])
        usado = tema['variables']['--fc-secundario']
        self.assertTrue(t.legible_como_texto(usado, t.TINTE_SECUNDARIO))
        self.assertAlmostEqual(t.tono(usado), t.tono('#00cdff'), delta=1.5)
        self.assertEqual(tema['variables']['--fc-secundario-contraste'], t.BLANCO)
        self.assertIn('botones secundarios', tema['ajustes'][0]['mensaje'])

    def test_blanco_y_amarillo_se_oscurecen_en_los_dos_colores(self):
        for color in ('#ffffff', '#ffff00'):
            tema = t.derivar_tema(color, color)
            self.assertEqual([a['campo'] for a in tema['ajustes']], ['primario', 'secundario'], color)
            self.assertTrue(t.legible_como_texto(tema['variables']['--fc-accion']))
            self.assertTrue(t.legible_como_texto(tema['variables']['--fc-secundario'], t.TINTE_SECUNDARIO))

    def test_negro_como_primario_tiene_hover_visible(self):
        v = t.derivar_tema('#000000', '#000000')['variables']
        self.assertEqual(v['--fc-accion'], '#000000')
        self.assertNotEqual(v['--fc-accion-hover'], '#000000')
        self.assertGreaterEqual(t.contraste(v['--fc-accion'], v['--fc-accion-hover']), t.DIFERENCIA_HOVER)
        self.assertEqual(v['--fc-secundario-contraste'], t.BLANCO)

    def test_hover_es_distinguible(self):
        for color in list(EXTREMOS.values()) + [p['primario'] for p in t.PALETAS]:
            v = t.derivar_tema(color, '#00cdff')['variables']
            self.assertGreaterEqual(
                t.contraste(v['--fc-accion'], v['--fc-accion-hover']), t.DIFERENCIA_HOVER, color)

    def test_contrastes_son_los_peores_casos(self):
        tema = t.derivar_tema('#007b99', '#5d6480')
        v = tema['variables']
        self.assertAlmostEqual(tema['contrastes']['enlace'], t.contraste(v['--fc-accion'], v['--fc-accion-suave']))
        self.assertGreaterEqual(min(tema['contrastes'].values()), t.AA_TEXTO)

    def test_suave_es_un_tinte_claro(self):
        for color in EXTREMOS.values():
            v = t.derivar_tema(color, '#00cdff')['variables']
            self.assertGreater(t.luminancia(v['--fc-accion-suave']), 0.7, color)


class PaletasTest(unittest.TestCase):
    def test_entre_6_y_8_con_ids_unicos(self):
        self.assertTrue(6 <= len(t.PALETAS) <= 8)
        ids = [p['id'] for p in t.PALETAS]
        self.assertEqual(len(ids), len(set(ids)))
        for p in t.PALETAS:
            self.assertRegex(p['id'], r'^[a-z]+$')
            self.assertTrue(p['nombre'])

    def test_cumplen_aa_sin_ajustes(self):
        for p in t.PALETAS:
            tema = t.derivar_tema(p['primario'], p['secundario'])
            self.assertEqual(tema['ajustes'], [], p['id'])
            self.assertEqual(tema['variables']['--fc-accion'], p['primario'], p['id'])
            for pareja, (texto, fondo) in _parejas_aa(tema).items():
                self.assertGreaterEqual(t.contraste(texto, fondo), t.AA_TEXTO, p['id'] + ' ' + pareja)

    def test_la_primera_es_la_base(self):
        primera = t.PALETAS[0]
        self.assertTrue(t.es_base(primera['primario'], primera['secundario']))
        self.assertEqual(t.paleta_por_id('oceano')['primario'], '#1d4ed8')
        self.assertIsNone(t.paleta_por_id('no-existe'))


class BaseCoincideConTokensTest(unittest.TestCase):
    RUTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        'static', 'css', 'core', 'tokens.css')

    def test_las_8_variables_base_son_las_de_tokens_css(self):
        if not os.path.exists(self.RUTA):
            self.skipTest('static/css/core/tokens.css todavía no existe')
        with open(self.RUTA, encoding='utf-8') as fh:
            css = fh.read()
        derivadas = t.derivar_tema(t.BASE['primario'], t.BASE['secundario'])['variables']
        for variable in t.VARIABLES:
            encontrado = re.search(r'{}:\s*([^;]+);'.format(re.escape(variable)), css)
            self.assertIsNotNone(encontrado, variable)
            self.assertEqual(encontrado.group(1).strip().lower(), derivadas[variable], variable)


ESPERADO_V1_BASE = (
    ':root{--fc-accion:#007b99;--fc-accion-rgb:0, 123, 153;--fc-accion-hover:#006982;'
    '--fc-accion-contraste:#ffffff;--fc-accion-suave:#f0f7f9;--fc-secundario:#5d6480;'
    '--fc-secundario-rgb:93, 100, 128;--fc-secundario-contraste:#ffffff;}\n'
)
ESPERADO_V1_CLAROS = (
    ':root{--fc-accion:#007b99;--fc-accion-rgb:0, 123, 153;--fc-accion-hover:#006982;'
    '--fc-accion-contraste:#ffffff;--fc-accion-suave:#f0f7f9;--fc-secundario:#717100;'
    '--fc-secundario-rgb:113, 113, 0;--fc-secundario-contraste:#ffffff;}\n'
)
ESPERADO_V1_EXTREMOS = (
    ':root{--fc-accion:#000000;--fc-accion-rgb:0, 0, 0;--fc-accion-hover:#333333;'
    '--fc-accion-contraste:#ffffff;--fc-accion-suave:#e0e0e0;--fc-secundario:#6e6e6e;'
    '--fc-secundario-rgb:110, 110, 110;--fc-secundario-contraste:#ffffff;}\n'
)


class TinteSecundarioCoincideConTokensTest(unittest.TestCase):
    """`.text-secondary` va sobre `--bs-secondary-bg-subtle`: ese tinte de tokens.css no puede ser
    más oscuro que el que garantiza TINTE_SECUNDARIO, o el texto secundario bajaría de 4,5:1."""

    def test_tinte_de_tokens_no_supera_el_garantizado(self):
        if not os.path.exists(BaseCoincideConTokensTest.RUTA):
            self.skipTest('static/css/core/tokens.css todavía no existe')
        with open(BaseCoincideConTokensTest.RUTA, encoding='utf-8') as fh:
            css = fh.read()
        encontrado = re.search(
            r'--bs-secondary-bg-subtle:\s*color-mix\(in srgb, var\(--fc-secundario\) ([0-9]+)%, #fff\)', css)
        self.assertIsNotNone(encontrado, '--bs-secondary-bg-subtle cambió de forma: revisa TINTE_SECUNDARIO')
        self.assertLessEqual(int(encontrado.group(1)), round(t.TINTE_SECUNDARIO * 100))


class VersionAlgoritmoTest(unittest.TestCase):
    """La hoja de una huella se cachea un año (immutable): si la derivación cambia sin subir
    VERSION_ALGORITMO, los navegadores siguen con el CSS viejo. Si esta prueba falla porque
    cambiaste la derivación, sube VERSION_ALGORITMO y agrega aquí el CSS de la versión nueva."""

    ESPERADO = {
        1: {
            ('#007b99', '#5d6480'): ESPERADO_V1_BASE,
            ('#00cdff', '#ffff00'): ESPERADO_V1_CLAROS,
            ('#000000', '#ffffff'): ESPERADO_V1_EXTREMOS,
        },
    }

    def test_css_publicado_no_cambia_sin_subir_la_version(self):
        esperado = self.ESPERADO.get(t.VERSION_ALGORITMO)
        self.assertIsNotNone(esperado, 'Falta el CSS esperado de VERSION_ALGORITMO={}.'.format(t.VERSION_ALGORITMO))
        for (primario, secundario), css in esperado.items():
            self.assertEqual(t.css_de_tema(t.derivar_tema(primario, secundario)['variables']), css,
                             'Cambió la derivación de {} / {}: sube VERSION_ALGORITMO.'.format(primario, secundario))


class CssYHuellaTest(unittest.TestCase):
    def test_css_tiene_solo_root_y_las_8_variables(self):
        css = t.css_de_tema(t.derivar_tema('#00cdff', '#ffff00')['variables'])
        self.assertTrue(css.startswith(':root{'))
        self.assertTrue(css.endswith('}\n'))
        self.assertEqual(css.count('{'), 1)
        self.assertEqual(css.count('}'), 1)
        self.assertEqual(re.findall(r'(--fc-[a-z-]+):', css), list(t.VARIABLES))
        self.assertNotIn('<', css)

    def test_css_rechaza_valores_alterados(self):
        base = t.derivar_tema('#007b99', '#00cdff')['variables']
        alterados = [
            ('--fc-accion', 'red;}body{display:none'),
            ('--fc-accion', '#007b99;}'),
            ('--fc-accion-rgb', '0, 123, 999'),
            ('--fc-accion-rgb', '0,123,153;}'),
            ('--fc-accion-rgb', '\u0663, 0, 0'),
            ('--fc-secundario-contraste', None),
        ]
        for nombre, valor in alterados:
            variables = dict(base)
            variables[nombre] = valor
            with self.assertRaises(ValueError, msg='{}={!r}'.format(nombre, valor)):
                t.css_de_tema(variables)
        incompleto = dict(base)
        del incompleto['--fc-accion-suave']
        with self.assertRaises(ValueError):
            t.css_de_tema(incompleto)

    def test_huella_determinista_y_sensible(self):
        h = t.huella('#007B99', '#00cdff')
        self.assertRegex(h, r'^[0-9a-f]{16}$')
        self.assertEqual(h, t.huella('#007b99', '#00CDFF'))
        self.assertNotEqual(h, t.huella('#007b99', '#00cdfe'))
        self.assertNotEqual(h, t.huella('#00cdff', '#007b99'))
        self.assertEqual(t.derivar_tema('#007b99', '#00cdff')['huella'], h)


if __name__ == '__main__':
    unittest.main()
