"""Pruebas de `core/tema_plantilla.py`. No necesitan Django:

    python -m unittest core.test_tema_plantilla -v
"""
import hashlib
import itertools
import os
import re
import unittest

from core import tema_organizacion as base
from core import tema_plantilla as t

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.path.join(RAIZ, 'static', 'assets_riz', 'css')
BARRIDO = ['#' + ''.join(c) for c in itertools.product(('00', '33', '66', '99', 'cc', 'ff'), repeat=3)]
EXTREMOS = ('#ffffff', '#000000', '#ffff00', '#00cdff', '#808080', '#767676', '#1e293b', '#95a0c5', '#22c55e')
INVALIDOS = (
    '#fff', 'red', '00cdff', '#00cdff;}body{display:none', '#00cdff\n', ' #00cdff', '#00cdff ', '#gggggg',
    '#00cdff00', 'rgb(0, 0, 0)', 'expression(alert(1))', '#00cdff</style><script>', '', None, 123, ['#00cdff'],
)


def _vendor(nombre):
    with open(os.path.join(VENDOR, nombre), encoding='utf-8') as fh:
        return fh.read()


class ValidacionTest(unittest.TestCase):
    def test_rechaza_todo_lo_que_no_sea_rrggbb(self):
        for valor in INVALIDOS:
            with self.assertRaises(ValueError, msg=repr(valor)):
                t.derivar(valor, '#95a0c5')
            with self.assertRaises(ValueError, msg=repr(valor)):
                t.derivar('#00cdff', valor)
            with self.assertRaises(ValueError, msg=repr(valor)):
                t.huella(valor, '#95a0c5')
            self.assertFalse(t.es_defecto(valor, '#95a0c5'))

    def test_mensaje_explica_el_formato(self):
        with self.assertRaisesRegex(ValueError, r'secundario.*#RRGGBB'):
            t.derivar('#00cdff', 'azul')

    def test_normaliza_a_minusculas(self):
        d = t.derivar('#7E22CE', '#9D174D')
        self.assertEqual((d['primario'], d['secundario']), ('#7e22ce', '#9d174d'))


class DefectoTest(unittest.TestCase):
    def test_los_colores_de_la_plantilla_no_generan_hoja(self):
        for p, s in (('#00cdff', '#95a0c5'), ('#00CDFF', '#95A0C5')):
            d = t.derivar(p, s)
            self.assertTrue(d['es_defecto'])
            self.assertTrue(t.es_defecto(p, s))
            self.assertEqual(t.css(d), '')
            self.assertEqual((d['ajustes'], d['contrastes']), ([], {}))

    def test_defecto_es_el_primario_y_secundario_del_vendor(self):
        raiz = re.search(r':root,\s*\[data-bs-theme=light\]\s*\{([^}]*)\}', _vendor('bootstrap.min.css')).group(1)
        self.assertRegex(raiz, r'--bs-primary:\s*{};'.format(t.DEFECTO['primario']))
        self.assertRegex(raiz, r'--bs-secondary:\s*{};'.format(t.DEFECTO['secundario']))

    def test_solo_el_primario_no_toca_el_secundario(self):
        d = t.derivar('#7e22ce', '#95a0c5')
        hoja = t.css(d)
        self.assertNotIn('secondary', hoja)
        self.assertNotIn('--fc-secundario', hoja)
        self.assertIn('--bs-primary:#7e22ce;', hoja)
        self.assertEqual(set(d['contrastes']), {'boton', 'enlace'})

    def test_solo_el_secundario_no_toca_el_primario(self):
        d = t.derivar('#00cdff', '#9d174d')
        hoja = t.css(d)
        for ausente in ('primary', '--fc-accion', '--fc-marca', '--chat-sobre-primario', 'startbar', 'link'):
            self.assertNotIn(ausente, hoja)
        self.assertIn('--bs-secondary:#9d174d;', hoja)
        self.assertEqual(set(d['contrastes']), {'secundario'})


class ContrasteTest(unittest.TestCase):
    """Cada pareja texto/fondo que usa la hoja llega a 4,5:1, en el barrido de 216 colores y en extremos."""

    def comprobar(self, color, tinte_propio):
        f = t._familia(color, tinte_propio)
        parejas = {
            'texto sobre el color': (f['sobre'], color),
            'texto sobre el hover': (f['sobre'], f['hover']),
            'texto sobre el activo': (f['sobre'], f['activo']),
            'texto del color sobre su tinte': (f['texto'], base.tinte(f['texto'], tinte_propio)),
            'énfasis sobre el suave': (f['enfasis'], f['suave']),
            'texto sobre la acción compatible': (f['texto_sobre'], f['texto']),
            'oscuro: texto sobre su suave': (f['texto_oscuro'], f['suave_oscuro']),
            'oscuro: texto de la acción': (f['texto_oscuro_sobre'], f['texto_oscuro']),
        }
        for fondo in t.FONDOS_CLAROS:
            parejas['texto sobre ' + fondo] = (f['texto'], fondo)
            parejas['hover del texto sobre ' + fondo] = (f['texto_hover'], fondo)
        for fondo in t.FONDOS_OSCUROS:
            parejas['oscuro: texto sobre ' + fondo] = (f['texto_oscuro'], fondo)
            parejas['oscuro: hover sobre ' + fondo] = (f['texto_oscuro_hover'], fondo)
        for texto in (f['texto'], f['texto_hover'], base.OSCURO):
            parejas['{} sobre la acción suave'.format(texto)] = (texto, f['accion_suave'])
        parejas['acento del chat sobre el tinte de 6 % del color'] = (f['texto'], base.tinte(color, base.TINTE_MINIMO))
        parejas['blanco sobre el acento del chat'] = (base.BLANCO, f['texto'])
        for nombre, (texto, fondo) in parejas.items():
            self.assertGreaterEqual(base.contraste(texto, fondo), base.AA_TEXTO, '{} {}: {}'.format(color, nombre, (texto, fondo)))
        self.assertGreaterEqual(base.contraste(f['hover'], color), 1.1, color)

    def test_barrido_y_extremos(self):
        for color in BARRIDO + list(EXTREMOS):
            self.comprobar(color, base.TINTE_MINIMO)
            self.comprobar(color, base.TINTE_SECUNDARIO)

    def test_el_texto_elige_blanco_u_oscuro(self):
        self.assertEqual(t._familia('#7e22ce', base.TINTE_MINIMO)['sobre'], base.BLANCO)
        self.assertEqual(t._familia('#f59e0b', base.TINTE_MINIMO)['sobre'], base.OSCURO)
        self.assertEqual(t._familia('#00cdff', base.TINTE_MINIMO)['sobre'], base.OSCURO)

    def test_como_fondo_va_tal_cual_y_como_texto_conserva_el_tono(self):
        for color in ('#f59e0b', '#00cdfe', '#22c55e', '#ff00ff'):
            d = t.derivar(color, '#9d174d')
            self.assertIn('--bs-primary:{};'.format(color), t.css(d))
            texto = d['valores']['p_texto']
            self.assertNotEqual(texto, color)
            self.assertAlmostEqual(base.tono(texto), base.tono(color), delta=3, msg=color)

    def test_color_que_ya_se_lee_no_cambia(self):
        f = t._familia('#7e22ce', base.TINTE_MINIMO)
        self.assertEqual(f['texto'], '#7e22ce')
        self.assertEqual(t.derivar('#7e22ce', '#9d174d')['ajustes'], [])

    def test_hover_de_boton(self):
        blanco = t._familia('#7e22ce', base.TINTE_MINIMO)
        self.assertLess(base.luminancia(blanco['hover']), base.luminancia('#7e22ce'))
        rojo = t._familia('#ff0000', base.TINTE_MINIMO)
        self.assertEqual(rojo['sobre'], base.NEGRO)
        self.assertGreater(base.luminancia(rojo['hover']), base.luminancia('#ff0000'))
        self.assertNotEqual(t._familia('#000000', base.TINTE_MINIMO)['hover'], '#000000')
        self.assertNotEqual(t._familia('#ffffff', base.TINTE_MINIMO)['hover'], '#ffffff')


class AjustesTest(unittest.TestCase):
    def test_avisa_el_texto_oscurecido_y_el_texto_oscuro_sobre_el_boton(self):
        d = t.derivar('#f59e0b', '#9d174d')
        self.assertEqual(len(d['ajustes']), 2)
        self.assertIn('#f59e0b', d['ajustes'][0])
        self.assertIn(d['valores']['p_texto'], d['ajustes'][0])
        self.assertIn('gris oscuro', d['ajustes'][1])

    def test_los_contrastes_son_los_de_la_hoja(self):
        d = t.derivar('#f59e0b', '#9d174d')
        self.assertAlmostEqual(d['contrastes']['boton'], base.contraste(base.OSCURO, '#f59e0b'))
        self.assertGreaterEqual(d['contrastes']['enlace'], base.AA_TEXTO)
        self.assertGreaterEqual(d['contrastes']['secundario'], base.AA_TEXTO)


class HojaTest(unittest.TestCase):
    PATRON_VALOR = re.compile(
        r'^(#[0-9a-f]{6}( !important)?|[0-9]{1,3}, [0-9]{1,3}, [0-9]{1,3}|1px solid #[0-9a-f]{6} !important'
        r'|rgba\([0-9]{1,3}, [0-9]{1,3}, [0-9]{1,3}, (\.[0-9]+|var\(--bs-text-opacity\))\)( !important)?'
        r'|0 1px 2px 0 rgba\([0-9]{1,3}, [0-9]{1,3}, [0-9]{1,3}, \.35\)'
        r'|url\("data:image/svg\+xml,%3csvg [^"<>{}]*"\))$')

    def declaraciones(self, hoja):
        for linea in hoja.splitlines():
            selector, cuerpo = re.fullmatch(r'([^{}]+)\{([^{}]*)\}', linea).groups()
            yield selector, [d.split(':', 1) for d in cuerpo.split(';') if d]

    def test_estructura_y_valores_cerrados(self):
        selectores = {selector for selector, _ in t.REGLAS}
        for p, s in (('#7e22ce', '#9d174d'), ('#f59e0b', '#0ea5e9'), ('#ffffff', '#000000')):
            hoja = t.css(t.derivar(p, s))
            self.assertNotIn('<', hoja)
            self.assertNotIn('expression', hoja)
            self.assertEqual(hoja.count('{'), hoja.count('}'))
            for selector, declaraciones in self.declaraciones(hoja):
                self.assertIn(selector, selectores)
                for propiedad, valor in declaraciones:
                    self.assertRegex(propiedad, r'^-?-?[a-z-]+$')
                    self.assertRegex(valor, self.PATRON_VALOR, '{} {}'.format(selector, propiedad))

    def test_cada_color_de_la_hoja_sale_de_la_derivacion(self):
        d = t.derivar('#f59e0b', '#0ea5e9')
        permitidos = set(d['valores'].values())
        hoja = t.css(d)
        self.assertTrue(set(re.findall(r'#[0-9a-f]{6}', hoja)) <= permitidos)

    def test_variables_que_usa_el_chat_y_la_compatibilidad(self):
        hoja = t.css(t.derivar('#f59e0b', '#0ea5e9'))
        raiz = hoja.splitlines()[0]
        for variable in ('--bs-primary', '--bs-primary-rgb', '--bs-primary-bg-subtle', '--bs-primary-text-emphasis',
                         '--chat-sobre-primario', '--chat-acento-texto', '--bs-link-color', '--bs-focus-ring-color',
                         '--bs-secondary', '--fc-accion', '--fc-accion-contraste', '--fc-accion-texto', '--fc-marca',
                         '--fc-secundario'):
            self.assertIn(variable + ':', raiz)
        self.assertIn('--chat-sobre-primario:#1f2937;', raiz)
        self.assertIn('--chat-acento-texto:#9d6507;', raiz)
        self.assertIn('--fc-accion:#f59e0b;', raiz)
        self.assertIn('--fc-accion-contraste:#1f2937;', raiz)
        self.assertIn('--fc-accion-texto:#9d6507;', raiz)
        oscuro = next(linea for linea in hoja.splitlines() if linea.startswith('[data-bs-theme=dark]{'))
        self.assertIn('--fc-accion-texto:', oscuro)
        self.assertNotIn('--fc-accion:', oscuro)
        self.assertIn('--bs-primary-rgb:245, 158, 11;', raiz)
        self.assertIn("stroke='%231f2937'", hoja)
        self.assertIn('[data-bs-theme=dark] .text-primary{', hoja)

    def test_rechaza_valores_alterados(self):
        d = t.derivar('#7e22ce', '#9d174d')
        for clave, valor in (('p_color', 'red;}body{display:none'), ('p_color', '#7e22ce;}'), ('p_sobre', '#FFFFFF'),
                             ('s_texto', None), ('p_suave', '#fff')):
            alterado = dict(d, valores=dict(d['valores'], **{clave: valor}))
            with self.assertRaises(ValueError, msg='{}={!r}'.format(clave, valor)):
                t.css(alterado)
        incompleto = dict(d, valores={k: v for k, v in d['valores'].items() if k != 'p_hover'})
        with self.assertRaises(KeyError):
            t.css(incompleto)

    def test_selectores_existen_en_el_vendor(self):
        """Si el vendor cambia sus selectores, las reglas de la hoja dejarían de aplicar."""
        vendor = re.sub(r'\s+', ' ', _vendor('app.min.css') + _vendor('bootstrap.min.css'))
        for selector, _ in t.REGLAS:
            for parte in selector.split(','):
                parte = parte.strip().replace(t._OSCURO + ' ', '')
                if parte in (':root', t._OSCURO) or parte in vendor:
                    continue
                for clase in re.findall(r'\.[a-z][a-z0-9-]*', parte):
                    self.assertIn(clase + ' ', vendor, selector)


def _bloques(css):
    return {selector.strip(): dict(d.strip().split(':', 1) for d in cuerpo.split(';') if d.strip())
            for selector, cuerpo in re.findall(r'([^{}]+)\{([^{}]*)\}', re.sub(r'/\*.*?\*/', '', css, flags=re.S))}


def _rgb(texto):
    return '#' + ''.join('{:02x}'.format(int(x)) for x in texto.split(','))


class CompatPorDefectoTest(unittest.TestCase):
    """Sin hoja de tema (paleta Original), `static/css/core/tokens_compat.css` da el texto de acento y los
    enlaces de Bootstrap: deben llegar a 4,5:1 donde se usan, sin tocar los fondos cian."""
    RUTA = os.path.join(RAIZ, 'static', 'css', 'core', 'tokens_compat.css')

    def setUp(self):
        with open(self.RUTA, encoding='utf-8') as fh:
            self.bloques = _bloques(fh.read())
        self.comun = self.bloques[':root,\n[data-bs-theme=light],\n[data-bs-theme=dark]']

    def test_texto_de_accion_claro(self):
        texto = self.comun['--fc-accion-texto'].strip()
        suave = base.mezclar(base.BLANCO, '#00cdff', 0.12)
        for fondo in t.FONDOS_CLAROS + ('#f3f4f6', suave):
            self.assertGreaterEqual(base.contraste(texto, fondo), base.AA_TEXTO, fondo)
        self.assertAlmostEqual(base.tono(texto), base.tono('#00cdff'), delta=1)

    def test_fondos_cian_sin_cambios(self):
        self.assertEqual(self.comun['--fc-accion'].strip(), 'var(--bs-primary)')
        self.assertEqual(self.comun['--fc-accion-suave'].strip(), 'rgba(0, 205, 255, 0.12)')
        self.assertEqual(self.comun['--fc-accion-contraste'].strip(), '#ffffff')

    def test_texto_de_accion_oscuro(self):
        texto = self.bloques['[data-bs-theme=dark]']['--fc-accion-texto'].strip()
        for fondo in t.FONDOS_OSCUROS:
            self.assertGreaterEqual(base.contraste(texto, fondo), base.AA_TEXTO, fondo)

    def test_enlaces_de_bootstrap_en_claro(self):
        claro = self.bloques['[data-bs-theme=light]']
        for nombre in ('--bs-link-color', '--bs-link-hover-color'):
            color = claro[nombre].strip()
            self.assertEqual(_rgb(claro[nombre + '-rgb']), color, nombre)
            for fondo in t.FONDOS_CLAROS:
                self.assertGreaterEqual(base.contraste(color, fondo), base.AA_TEXTO, (nombre, fondo))


class TextoDeAccionTest(unittest.TestCase):
    """En estas hojas `--fc-accion` es fondo o borde: el texto de acento usa `--fc-accion-texto`."""
    HOJAS = ('static/stylenew/panel_principal.css', 'static/css/seguridad/configuracion.css',
             'static/css/seguridad/inicio.css')
    TEXTO_CON_FONDO = re.compile(r'(?<![\w-])(?:color|fill):\s*var\(--fc-accion(?:-hover)?\s*[,)]')

    def test_ningun_texto_usa_el_color_de_fondo(self):
        for hoja in self.HOJAS:
            with open(os.path.join(RAIZ, hoja), encoding='utf-8') as fh:
                self.assertEqual(self.TEXTO_CON_FONDO.findall(fh.read()), [], hoja)


class HojaEnCacheTest(unittest.TestCase):
    def test_hoja_en_cache_es_la_misma_y_valida(self):
        t.hoja.cache_clear()
        self.assertEqual(t.hoja('#7e22ce', '#9d174d'), t.css(t.derivar('#7e22ce', '#9d174d')))
        self.assertIs(t.hoja('#7e22ce', '#9d174d'), t.hoja('#7e22ce', '#9d174d'))
        self.assertEqual(t.hoja.cache_info().hits, 2)
        self.assertEqual(t.hoja('#00cdff', '#95a0c5'), '')
        with self.assertRaises(ValueError):
            t.hoja('red;}', '#9d174d')


class HuellaYVersionTest(unittest.TestCase):
    def test_huella_determinista_y_sensible(self):
        h = t.huella('#7E22CE', '#9d174d')
        self.assertRegex(h, r'^[0-9a-f]{16}$')
        self.assertEqual(h, t.huella('#7e22ce', '#9D174D'))
        self.assertNotEqual(h, t.huella('#7e22ce', '#9d174e'))
        self.assertNotEqual(h, t.huella('#9d174d', '#7e22ce'))
        self.assertNotEqual(h, base.huella('#7e22ce', '#9d174d'))
        self.assertEqual(t.derivar('#7e22ce', '#9d174d')['huella'], h)

    ESPERADO = {
        2: {
            ('#7e22ce', '#9d174d'): '5abe1be85c01c752da1abb91497e849e2d53f2d8b82326583f5370e03ea4e05a',
            ('#f59e0b', '#0ea5e9'): 'df84757c93cdba08274e1e61a28e5d6dd8b0299ac19b9c08fb077334d556b377',
            ('#ffffff', '#000000'): '416e132bb86104fb482f643b9cba14807319a77d295a300527a1f22597fed3eb',
        },
    }

    def test_la_hoja_no_cambia_sin_subir_la_version(self):
        """La hoja de una huella se cachea un año: si cambias la derivación o las reglas, sube
        `VERSION` y agrega aquí las huellas sha256 del CSS de la versión nueva."""
        esperado = self.ESPERADO.get(t.VERSION)
        self.assertIsNotNone(esperado, 'Falta el CSS esperado de VERSION={}.'.format(t.VERSION))
        for (p, s), firma in esperado.items():
            actual = hashlib.sha256(t.css(t.derivar(p, s)).encode('utf-8')).hexdigest()
            self.assertEqual(actual, firma, 'Cambió la hoja de {} / {}: sube VERSION.'.format(p, s))


class PaletasTest(unittest.TestCase):
    def test_la_primera_es_la_plantilla_y_las_demas_se_leen_tal_cual(self):
        self.assertEqual((t.PALETAS[0]['id'], t.PALETAS[0]['primario'], t.PALETAS[0]['secundario']),
                         ('original', '#00cdff', '#95a0c5'))
        ids = [p['id'] for p in t.PALETAS]
        self.assertEqual(len(ids), len(set(ids)))
        for paleta in t.PALETAS[1:]:
            d = t.derivar(paleta['primario'], paleta['secundario'])
            self.assertEqual(d['ajustes'], [], paleta['id'])

    def test_paleta_de(self):
        self.assertEqual(t.paleta_de('#00cdff', '#95a0c5'), 'original')
        self.assertEqual(t.paleta_de('#1d4ed8', '#0f766e'), 'oceano')
        self.assertEqual(t.paleta_de('#123456', '#0f766e'), '')


class PaletaBaseChatTest(unittest.TestCase):
    def test_la_paleta_base_da_texto_legible_sobre_su_primario_en_el_chat(self):
        with open(os.path.join(RAIZ, 'static', 'css', 'core', 'tema_kuntur.css'), encoding='utf-8') as fh:
            raiz = re.search(r':root,\s*\[data-bs-theme=light\]\s*\{([^}]*)\}', fh.read()).group(1)
        variables = dict(re.findall(r'(--[\w-]+):\s*([^;]+);', raiz))

        def valor(nombre):
            crudo = variables[nombre].strip()
            while crudo.startswith('var('):
                crudo = variables[crudo[4:-1]].strip()
            return crudo

        primario = valor('--bs-primary')
        self.assertNotEqual(primario, t.DEFECTO['primario'])
        self.assertGreaterEqual(base.contraste(valor('--chat-sobre-primario'), primario), base.AA_TEXTO)
        acento = valor('--chat-acento-texto')
        self.assertGreaterEqual(base.contraste(acento, '#ffffff'), base.AA_TEXTO)
        self.assertGreaterEqual(base.contraste('#ffffff', acento), base.AA_TEXTO)
        with open(os.path.join(RAIZ, 'templates', 'base_chat.html'), encoding='utf-8') as fh:
            plantilla = fh.read()
        self.assertLess(plantilla.index('/static/css/whatsapp/chat_marca.css'), plantilla.index('/static/css/core/tema_kuntur.css'))


if __name__ == '__main__':
    unittest.main()
