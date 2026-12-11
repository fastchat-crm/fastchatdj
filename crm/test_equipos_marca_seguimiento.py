"""Pruebas del seguimiento de Equipos de marca: consumo por marca y por especialista en Uso y costos, avisos reales al
probar (según el clasificador `crm/errores_ia.py`), largo del pedido igual a `MAX_PEDIDO`, aviso de consumo para el cliente,
"esto es lo que pasará" antes de probar, enlaces azules y catálogo de formatos por red. El modelo siempre está simulado
(`_llamar`): nunca hay red. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_equipos_marca_seguimiento
"""
import os
import re
from pathlib import Path
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.apps import apps  # noqa: E402
from django.conf import settings  # noqa: E402
from django.core import checks  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from crm import equipos_marca as eq, equipos_marca_motor as motor, formatos_redes, uso_ia  # noqa: E402
from crm.models import ApiKeyIA, ConsumoTokenIA, TopeConsumoIA  # noqa: E402
from crm.test_equipos_marca import (CLAVE_SECRETA, MI_MARCA, Base, Pantallas, setUpModule as _preparar,  # noqa: E402
                                    tearDownModule as _limpiar)

JSON_REDACTOR = '{"texto_facebook": "Hola", "texto_instagram": "Hola IG", "hashtags": ["#a"], "llamada_a_la_accion": "Ven"}'
LLAMAR = 'crm.equipos_marca_motor._llamar'
GENERAL = 'crm.claves_defecto.clave_general_para_contenido'
POR_DEFECTO = 'crm.claves_defecto.clave_por_defecto'


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


def error_http(codigo, texto, **cabeceras):
    clase = type('ErrorProveedor', (Exception,), {'status_code': codigo, 'headers': cabeceras})
    return clase(texto)


class ChequeosTest(Base):
    def test_django_pasa_sus_comprobaciones(self):
        errores = checks.run_checks(app_configs=[apps.get_app_config('crm')])
        self.assertEqual([e for e in errores if e.level >= checks.ERROR], [])


class UsoPorMarcaYEspecialistaTest(Base):
    def setUp(self):
        super().setUp()
        for perfil, rol, tokens in ((self.perfil, 'redactor', 300), (self.perfil, 'estratega', 100),
                                    (self.perfil_ajeno, 'redactor', 50), (None, 'revisor', 20), (None, '', 1000)):
            ConsumoTokenIA.objects.create(apikey=self.clave_plataforma, perfil=perfil, rol_experto=rol, modelo='gemini-2.5-flash',
                                          tokens_entrada=tokens, tokens_salida=0, tokens_total=tokens, origen='contenido',
                                          mensaje_usuario='PRIVADO-7781')

    def test_agrupa_por_marca_y_por_especialista(self):
        r = uso_ia.resumen_uso(uso_ia.leer_periodo({'periodo': '30'}))
        self.assertEqual({f['nombre']: f['tokens'] for f in r['por_marca']}, {'Café Aurora': 400, 'Otra marca': 50})
        self.assertEqual({f['nombre']: f['tokens'] for f in r['por_especialista']},
                         {'Redactor publicitario': 350, 'Estratega de marca': 100, 'Revisor de tono y cumplimiento': 20})
        self.assertEqual((r['marcas_mas'], r['especialistas_mas']), (0, 0))
        self.assertEqual(r['total']['tokens'], 1470)

    def test_ocho_consultas_sin_textos_y_la_tabla_sale_en_el_html(self):
        uso_ia.resumen_uso(uso_ia.leer_periodo({'periodo': '30'}))
        with CaptureQueriesContext(connection) as consultas:
            r = uso_ia.resumen_uso(uso_ia.leer_periodo({'periodo': '30'}))
        del_consumo = [c for c in consultas if 'FROM "crm_consumotokenia"' in c['sql']]
        self.assertEqual(len(del_consumo), 8)
        for consulta in consultas:
            self.assertNotIn('mensaje_usuario', consulta['sql'])
        html = render_to_string('crm/centro_ia/_uso_costos.html', {'u': r})
        self.assertIn('Por marca', html)
        self.assertIn('Por especialista', html)
        self.assertIn('Café Aurora', html)
        self.assertNotIn('PRIVADO-7781', html)

    def test_el_limite_avisa_cuantas_quedan_fuera(self):
        with mock.patch.object(uso_ia, 'LIMITE_MARCAS', 1), mock.patch.object(uso_ia, 'LIMITE_ESPECIALISTAS', 1):
            r = uso_ia.resumen_uso(uso_ia.leer_periodo({'periodo': '30'}))
        self.assertEqual((len(r['por_marca']), r['marcas_mas'], len(r['por_especialista']), r['especialistas_mas']), (1, 1, 1, 2))


class AvisosRealesTest(Base):
    def setUp(self):
        super().setUp()
        parche = mock.patch(GENERAL, return_value=self.clave_plataforma)
        parche.start()
        self.addCleanup(parche.stop)

    def especialista(self):
        marca_equipo = eq.marca_equipo_para_guardar(self.perfil, self.base)
        return {e['rol']: e for e in eq.especialistas_de(self.base, marca_equipo)}['redactor']

    def fallo(self, error, perfil='marca'):
        perfil = self.perfil if perfil == 'marca' else None
        ApiKeyIA.objects.filter(pk=self.clave_plataforma.pk).update(estado=True)
        self.clave_plataforma.refresh_from_db()
        cache.clear()
        with mock.patch(LLAMAR, side_effect=error):
            with self.assertRaises(motor.ErrorMotor) as caso:
                motor.pedir(self.especialista(), self.base, motor.MARCA_DE_EJEMPLO, 'Un texto', perfil=perfil)
        texto = str(caso.exception)
        self.assertNotIn(CLAVE_SECRETA, texto)
        return texto

    def test_cada_clase_del_clasificador_tiene_su_aviso_para_la_marca(self):
        casos = (
            (error_http(401, 'invalid api key'), motor.TEXTO_CLAVE_AVISO),
            (error_http(402, 'insufficient balance'), motor.TEXTO_CUPO),
            (error_http(429, 'too many requests', **{'retry-after': '30'}), motor.TEXTO_OCUPADA.format(espera='30 segundos')),
            (error_http(429, 'rate limit per minute', **{'retry-after': '240'}), motor.TEXTO_OCUPADA.format(espera='4 minutos')),
            (error_http(400, 'content_filter: blocked'), motor.TEXTO_CONTENIDO),
            (error_http(404, 'model_not_found: the model does not exist'), motor.TEXTO_CONFIGURACION),
            (error_http(403, 'forbidden'), motor.TEXTO_CONFIGURACION),
            (error_http(503, 'service unavailable'), motor.TEXTO_SIN_RESPUESTA),
            (RuntimeError('boom'), motor.TEXTO_SIN_RESPUESTA),
            (error_http(400, 'bad request: campo raro'), motor.TEXTO_NO_RECONOCIDO),
        )
        for error, esperado in casos:
            with self.subTest(error=str(error)):
                texto = self.fallo(error)
                self.assertEqual(texto, esperado)
                for interno in ('clave «', 'gemini', 'HTTP', 'Configurar IA'):
                    self.assertNotIn(interno, texto)

    def test_el_administrador_ve_la_clave_y_el_texto_de_configurar_ia(self):
        texto = self.fallo(error_http(402, 'insufficient balance'), perfil=None)
        self.assertIn('«Gemini plataforma', texto)
        self.assertIn('sin saldo o sin cupo', texto)
        texto = self.fallo(error_http(429, 'too many requests', **{'retry-after': '30'}), perfil=None)
        self.assertIn('bajar el ritmo', texto)

    def test_apagada_por_el_administrador_el_aviso_lo_dice(self):
        """Regla nueva (2026-12-07): sin fila la IA está encendida; el aviso de «activar la IA» ya no existe y nunca se le
        pide al administrador que se lo pida a sí mismo."""
        from django.test import RequestFactory
        from crm import claves_defecto, ia_disponible
        claves_defecto.guardar('cliente', 'apagada', self.perfil.pk)
        with mock.patch(LLAMAR) as llamar:
            with self.assertRaises(motor.ErrorMotor) as caso:
                motor.pedir(self.especialista(), self.base, motor.MARCA_DE_EJEMPLO, 'Un texto', perfil=self.perfil)
        self.assertEqual(str(caso.exception), ia_disponible.TEXTO_APAGADA)
        llamar.assert_not_called()
        peticion = RequestFactory().get('/')
        peticion.session = {}
        from types import SimpleNamespace
        peticion.user = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=True)
        self.assertEqual(ia_disponible.mensaje(caso.exception, peticion), ia_disponible.TEXTO_APAGADA_ADMIN)
        peticion.user = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=False,
                                        _fc_admin_plataforma=False)
        self.assertEqual(ia_disponible.mensaje(caso.exception, peticion), ia_disponible.TEXTO_APAGADA)

    def test_con_ia_encendida_el_aviso_dice_por_que_no_hay_clave(self):
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=100000, periodo='mes')
        casos = (
            ({POR_DEFECTO: None}, 'La plataforma todavía no tiene una clave de IA para uso general. Avisa al administrador '
                                  'de la plataforma.'),
            ({POR_DEFECTO: self.clave_plataforma, 'crm.topes_ia.sin_cupo': True}, motor.TEXTO_CUPO),
            ({POR_DEFECTO: self.clave_plataforma, 'crm.topes_ia.en_pausa_de_ritmo': True},
             motor.TEXTO_OCUPADA.format(espera='un minuto')),
            ({POR_DEFECTO: self.clave_plataforma}, 'La IA de la plataforma para uso general llegó a su límite de uso por '
                                                    'ahora. Inténtalo más tarde o avisa al administrador de la plataforma.'),
        )
        for parches, esperado in casos:
            with self.subTest(esperado=esperado):
                activos = [mock.patch(GENERAL, return_value=None), mock.patch(LLAMAR)]
                activos += [mock.patch(ruta, return_value=valor) for ruta, valor in parches.items()]
                for parche in activos:
                    parche.start()
                try:
                    with self.assertRaises(motor.ErrorMotor) as caso:
                        motor.pedir(self.especialista(), self.base, motor.MARCA_DE_EJEMPLO, 'Un texto', perfil=self.perfil)
                finally:
                    for parche in activos:
                        parche.stop()
                self.assertEqual(str(caso.exception), esperado)

    def test_el_tope_de_la_marca_y_el_de_la_plataforma_se_distinguen(self):
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=100, periodo='mes')
        ConsumoTokenIA.objects.create(apikey=self.clave_plataforma, perfil=self.perfil, tokens_total=500, origen='contenido')
        cache.clear()
        with mock.patch(LLAMAR) as llamar:
            with self.assertRaises(motor.ErrorMotor) as caso:
                motor.pedir(self.especialista(), self.base, motor.MARCA_DE_EJEMPLO, 'Un texto', perfil=self.perfil)
        self.assertRegex(str(caso.exception), r'^Tu cuenta llegó a su límite de uso de IA de este mes\. Se reinicia (mañana|el 1 de '
                                              r'\w+)\. Si necesitas más, avisa al administrador de la plataforma\.$')
        llamar.assert_not_called()
        from crm import topes_ia
        corte = topes_ia.ResultadoTopes(True, 'tope_diario', topes_ia.TEXTOS['tope_diario'], 'x')
        self.assertEqual(motor._texto_del_corte(corte, self.perfil),
                         'La IA de la plataforma llegó a su límite de uso de hoy. Inténtalo mañana.')
        self.assertEqual(motor._texto_del_corte(corte, None), topes_ia.TEXTOS['tope_diario'])

    def test_el_catalogo_de_formatos_va_en_el_sistema_y_no_en_los_datos(self):
        sistema, usuario = motor.armar_mensaje(self.especialista(), self.base, motor.MARCA_DE_EJEMPLO, 'Un texto', 'ab12')
        self.assertIn(formatos_redes.referencia(), sistema)
        self.assertNotIn('1080x1350', usuario)
        for nombre in ('Facebook', 'Instagram', 'LinkedIn', 'X', 'TikTok', 'YouTube'):
            self.assertIn(f'- {nombre}: ', sistema)


class CatalogoFormatosTest(Base):
    def test_seis_redes_con_largo_y_proporciones_validas(self):
        self.assertEqual([f['red'] for f in formatos_redes.FORMATOS], ['facebook', 'instagram', 'linkedin', 'x', 'tiktok', 'youtube'])
        for formato in formatos_redes.FORMATOS:
            self.assertGreater(formato['texto'], 0)
            self.assertTrue(formato['imagen'] and formato['video'])
            for proporcion, medida, *_ in formato['imagen'] + formato['video']:
                self.assertRegex(proporcion, r'^\d+(\.\d+)?:\d+$')
                self.assertRegex(medida, r'^\d+x\d+$')

    def test_coincide_con_los_limites_de_las_integraciones(self):
        from linkedin import servicio as linkedin
        from tiktok import api_contenido as tiktok
        from whatsapp import planificador
        from youtube import servicio as youtube
        por_red = {f['red']: f for f in formatos_redes.FORMATOS}
        self.assertEqual(por_red['instagram']['texto'], planificador.LIMITE_TEXTO_IG)
        self.assertEqual(por_red['instagram']['hashtags'], planificador.LIMITE_HASHTAGS_IG)
        self.assertEqual(por_red['linkedin']['texto'], linkedin.LARGO_TEXTO)
        self.assertEqual(por_red['tiktok']['texto'], tiktok.LARGO_TITULO)
        self.assertEqual((por_red['youtube']['titulo'], por_red['youtube']['texto']), (youtube.LARGO_TITULO, youtube.LARGO_DESCRIPCION))


class ProbarSeguimientoTest(Pantallas):
    def setUp(self):
        super().setUp()
        clave = mock.patch.object(settings._wrapped, 'SECRET_KEY', 'clave-ficticia-de-pruebas')
        clave.start()
        self.addCleanup(clave.stop)
        parche = mock.patch(GENERAL, return_value=self.clave_plataforma)
        parche.start()
        self.addCleanup(parche.stop)
        from seguridad.models import GroupModulo, Modulo
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url=MI_MARCA, nombre='Mi marca'))

    def test_el_campo_del_cliente_admite_max_pedido_y_avisa_el_consumo_sin_costos(self):
        html = self.entrar(self.dueno).get(MI_MARCA).content.decode()
        self.assertIn(f'maxlength="{motor.MAX_PEDIDO}" data-probar-pedido', html)
        self.assertNotIn('maxlength="1500" data-probar-pedido', html)
        self.assertIn('Cada prueba usa la IA de tu plan', html)
        self.assertIn('data-probar-confirmar="Mateo escribirá un borrador con los datos de tu marca.', html)
        panel = html[html.index('id="mm-especialistas"'):]
        for prohibido in ('US$', 'costo', 'Costo', 'gemini', 'Gemini', CLAVE_SECRETA, 'tokens'):
            self.assertNotIn(prohibido, panel)

    def test_el_campo_del_administrador_admite_max_pedido(self):
        from crm.test_equipos_marca_motor import perfiles_admin
        html = self.entrar(self.root, perfil=perfiles_admin()).get('/crm/equipos-marca/equipo/', {'equipo': self.base.pk}).content.decode()
        self.assertIn(f'maxlength="{motor.MAX_PEDIDO}" data-probar-pedido', html)
        self.assertIn('data-probar-confirmar="', html)

    def test_el_servidor_avisa_si_el_pedido_pasa_del_maximo_y_no_gasta_una_prueba(self):
        cache.clear()
        cliente = self.entrar(self.dueno)
        with mock.patch(LLAMAR, return_value=(JSON_REDACTOR, 1, 1)) as llamar:
            datos = cliente.post(MI_MARCA, {'action': 'probar', 'experto': 'redactor', 'pedido': 'x' * (motor.MAX_PEDIDO + 1)}).json()
            self.assertTrue(datos['error'])
            self.assertEqual(datos['message'], motor.TEXTO_PEDIDO_LARGO.format(maximo=motor.MAX_PEDIDO, largo=motor.MAX_PEDIDO + 1))
            llamar.assert_not_called()
            datos = cliente.post(MI_MARCA, {'action': 'probar', 'experto': 'redactor', 'pedido': 'x' * motor.MAX_PEDIDO}).json()
        self.assertFalse(datos['error'])
        self.assertIn('x' * motor.MAX_PEDIDO, llamar.call_args.args[4])
        self.assertTrue(motor.exigir_largo_pedido('a\r\n' * (motor.MAX_PEDIDO // 2)) is None)

    def test_el_administrador_tambien_recibe_el_aviso_de_largo(self):
        from crm.test_equipos_marca_motor import perfiles_admin
        cliente = self.entrar(self.root, perfil=perfiles_admin())
        with mock.patch(LLAMAR) as llamar:
            datos = cliente.post('/crm/equipos-marca/equipo/', {'action': 'probar_experto', 'equipo': self.base.pk, 'experto': 'redactor',
                                                               'pedido': 'x' * (motor.MAX_PEDIDO + 5)}).json()
        self.assertTrue(datos['error'])
        self.assertIn(str(motor.MAX_PEDIDO), datos['message'])
        llamar.assert_not_called()

    def test_un_aviso_real_llega_al_cliente_por_la_pantalla(self):
        cache.clear()
        with mock.patch(LLAMAR, side_effect=error_http(402, 'insufficient balance')):
            datos = self.entrar(self.dueno).post(MI_MARCA, {'action': 'probar', 'experto': 'redactor', 'pedido': 'Hola'}).json()
        self.assertEqual(datos['message'], motor.TEXTO_CUPO)


class EstiloTest(Base):
    def test_los_enlaces_de_mi_marca_son_azules_y_sin_celeste(self):
        raiz = Path(settings.BASE_DIR)
        css = (raiz / 'static/css/crm/equipos_marca.css').read_text()
        self.assertNotIn('fc-accion-texto', css)
        self.assertNotIn('#007a98', css.lower())
        self.assertNotIn('#00cdff', css.lower())
        self.assertIn('--em-enlace: #2563eb;', css)
        self.assertRegex(css, r'\.em-ver-base \{[^}]*color: var\(--em-enlace\);')
        self.assertRegex(css, r'\.em-aviso a \{[^}]*color: var\(--em-enlace\);')
        for nombre in ('equipo.html', 'listado.html', '_experto_panel.html'):
            plantilla = (raiz / 'templates/crm/equipos_marca' / nombre).read_text()
            self.assertNotRegex(plantilla, r'btn-outline|bg-info|text-info|<style|\{#|<!--')
            self.assertFalse(re.search(r'equipos_marca\.(css|js)\?v1\.1"', plantilla), nombre)
