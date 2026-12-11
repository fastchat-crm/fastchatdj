"""El texto de una clave de IA nunca sale como nombre: ni en «Uso y costos», ni en «Alertas de consumo», ni en el
registro de umbrales, ni en ninguna pantalla o acción de lectura del Centro de IA. Sin alias, el nombre es
«proveedor · modelo · …1234». Base SQLite en memoria y claves falsas:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_uso_ia_sin_clave
"""
import logging
import os
import re
from datetime import datetime

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.admin.models import LogEntry  # noqa: E402
from django.core import checks  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import claves_defecto, uso_ia, view_centro_ia, view_centro_ia_uso  # noqa: E402
from crm.models import ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA  # noqa: E402
from seguridad import perfiles  # noqa: E402

_entorno = {}
SECRETO = 'sk-PRUEBA-FALSA-USO-NO-REAL-0000-9z8y'
SECRETO_PROPIA = 'sk-PRUEBA-FALSA-PROPIA-NO-REAL-1111-abcd'
SECRETOS = (SECRETO, SECRETO_PROPIA)


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class Captura(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.mensajes = []

    def emit(self, registro):
        self.mensajes.append(self.format(registro))


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create(username='jefe_uso', first_name='Jefe', email='jefe_uso@ejemplo.com',
                                           is_superuser=True, is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.admin, nombre_empresa='Plataforma')
        cls.global_ = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO, proveedor=3,
                                              modelo='gpt-4o-mini')
        cls.propia = ApiKeyIA.objects.create(perfil=cls.perfil, descripcion=SECRETO_PROPIA, proveedor=4)
        for clave in (cls.global_, cls.propia):
            ConsumoTokenIA.objects.create(apikey=clave, modelo='gpt-4o-mini', tokens_entrada=10, tokens_salida=5,
                                          tokens_total=15)

    def setUp(self):
        cache.clear()
        self.captura = Captura()
        raiz = logging.getLogger()
        self._nivel = raiz.level
        raiz.addHandler(self.captura)
        raiz.setLevel(logging.DEBUG)

    def tearDown(self):
        raiz = logging.getLogger()
        raiz.removeHandler(self.captura)
        raiz.setLevel(self._nivel)

    def sin_secretos(self, texto, donde):
        for secreto in SECRETOS:
            self.assertNotIn(secreto, texto, donde)

    def cliente(self):
        cliente = Client()
        cliente.force_login(self.admin)
        sesion = cliente.session
        sesion[perfiles.CLAVE_SESION] = perfiles.ADMINISTRATIVO
        sesion.save()
        return cliente

    @property
    def nombre_global(self):
        return f'{self.global_.get_proveedor_display()} · gpt-4o-mini · …9z8y'

    @property
    def nombre_propia(self):
        return f'{self.propia.get_proveedor_display()} · modelo por defecto · …abcd'


class NombreSeguroTest(Base):
    def test_sin_alias_es_proveedor_modelo_y_ultimos_4(self):
        self.assertEqual(claves_defecto.nombre_visible(self.global_), self.nombre_global)
        self.assertEqual(claves_defecto.nombre_visible(self.propia), self.nombre_propia)

    def test_con_alias_es_el_alias(self):
        self.global_.alias = 'Plataforma OpenAI'
        self.assertEqual(claves_defecto.nombre_visible(self.global_), 'Plataforma OpenAI')

    def test_una_clave_corta_no_muestra_ni_los_ultimos(self):
        self.assertEqual(claves_defecto.nombre_seguro('', 'OPEN IA', 'gpt-4o', 'sk-corta'), 'OPEN IA · gpt-4o')
        self.assertEqual(claves_defecto.nombre_seguro(' ', 'OPEN IA', '', None), 'OPEN IA · modelo por defecto')


class UsoYAlertasTest(Base):
    def test_panel_de_uso_por_clave(self):
        ahora = datetime.now()
        resumen = uso_ia.resumen_uso(uso_ia.leer_periodo({'periodo': '30'}, ahora.date()), ahora)
        self.assertEqual({f['nombre'] for f in resumen['por_clave']}, {self.nombre_global, self.nombre_propia})
        self.sin_secretos(repr(resumen), 'resumen_uso')
        self.sin_secretos(render_to_string('crm/centro_ia/_uso_costos.html', {'u': resumen}), '_uso_costos.html')

    def test_alertas_de_consumo(self):
        filas = view_centro_ia_uso.contexto_alertas()['alertas_claves']
        self.assertEqual({f['nombre'] for f in filas}, {self.nombre_global, self.nombre_propia})
        self.sin_secretos(repr(filas), 'contexto_alertas')

    def test_el_registro_de_umbrales_no_lleva_la_clave(self):
        r = self.cliente().post('/crm/centro-ia/uso/', {'action': 'guardar_alerta', 'apikey': str(self.global_.pk),
                                                        'umbral_diario': '0', 'umbral_mensual': '0'})
        self.assertFalse(r.json()['error'], r.content)
        mensajes = list(LogEntry.objects.values_list('change_message', flat=True))
        self.assertTrue(any(self.nombre_global in m for m in mensajes), mensajes)
        self.sin_secretos(' '.join(mensajes), 'LogEntry')
        self.sin_secretos('\n'.join(self.captura.mensajes), 'logging')


class PantallasDelCentroTest(Base):
    def test_ninguna_pantalla_ni_pestana_muestra_la_clave(self):
        cliente = self.cliente()
        rutas = ['/crm/centro-ia/', *view_centro_ia.SECCIONES]
        for ruta in rutas:
            pestanas = view_centro_ia.SECCIONES.get(ruta, view_centro_ia.CENTRO_COMPLETO)[3]
            for consulta in ('', *(f'?tab={p}' for p in pestanas)):
                r = cliente.get(ruta + consulta)
                self.assertEqual(r.status_code, 200, ruta + consulta)
                self.sin_secretos(r.content.decode('utf-8'), ruta + consulta)
        self.sin_secretos('\n'.join(self.captura.mensajes), 'logging')

    def test_las_acciones_de_lectura_no_devuelven_la_clave(self):
        cliente = self.cliente()
        acciones = [{'action': 'uso_costos', 'dias': '30'}, {'action': 'form_key'},
                    {'action': 'form_key', 'pk': str(self.global_.pk)}, {'action': 'form_key', 'pk': str(self.propia.pk)}]
        for datos in acciones:
            r = cliente.post('/crm/centro-ia/uso/' if datos['action'] == 'uso_costos' else '/crm/centro-ia/claves/',
                             datos)
            self.assertEqual(r.status_code, 200, datos)
            self.assertFalse(r.json()['error'], datos)
            texto = r.content.decode('utf-8')
            if datos.get('pk'):
                html = r.json()['html']
                campo = re.search(r'<input[^>]*name="descripcion"[^>]*>', html).group(0)
                self.assertIn('data-cia-clave-valor', campo, datos)
                self.assertIn('no-store', r['Cache-Control'], datos)
                texto = html.replace(campo, '')
            self.sin_secretos(texto, str(datos))
        self.sin_secretos('\n'.join(self.captura.mensajes), 'logging')


class ChequeosTest(TestCase):
    def test_run_checks_sin_errores(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])
