"""Pruebas de las pestañas "Uso y costos" y "Alertas de consumo" del Centro de IA (crm/uso_ia.py y
crm/view_centro_ia_uso.py). Base SQLite en memoria (fastchatdj.ajustes_prueba_memoria)."""
import json
import os
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth.models import Group  # noqa: E402
from django.db import connection  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import Client, RequestFactory, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import costos_ia, uso_ia, view_centro_ia_uso as vista  # noqa: E402
from crm.models import AlertaConsumoIA, ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA  # noqa: E402

_entorno = {}
SECRETO = 'TEXTO-PRIVADO-DEL-PROMPT-5521'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def crear(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ahora = datetime.now()
        cls.admin = crear('jefe', is_superuser=True, is_staff=True)
        cls.gerente = crear('gerente', is_staff=True)
        cls.gerente.groups.add(Group.objects.create(name='Administrador'))
        cls.cliente = crear('cliente', is_staff=True)
        cls.perfil_a = PerfilNegocioIA.objects.create(usuario=cls.admin)
        cls.perfil_c = PerfilNegocioIA.objects.create(usuario=cls.cliente)
        cls.k_openai = ApiKeyIA.objects.create(perfil=cls.perfil_c, descripcion='openai', alias='Clave OpenAI', proveedor=3)
        cls.k_ollama = ApiKeyIA.objects.create(perfil=cls.perfil_a, descripcion='ollama', alias='Clave Ollama', proveedor=5)
        cls.consumo(cls.k_openai, 'gpt-4o-mini', 1_000_000, 1_000_000, dias=0)
        cls.consumo(cls.k_openai, 'gpt-4o-mini', 500, 500, dias=2)
        cls.consumo(cls.k_ollama, 'qwen3:8b', 2000, 1000, dias=1)
        cls.consumo(cls.k_openai, 'gpt-4o-mini', 9999, 9999, dias=60)

    @classmethod
    def consumo(cls, clave, modelo, entrada, salida, dias):
        c = ConsumoTokenIA.objects.create(apikey=clave, modelo=modelo, tokens_entrada=entrada, tokens_salida=salida,
                                          tokens_total=entrada + salida, prompt_full=SECRETO, respuesta_full=SECRETO,
                                          mensaje_usuario=SECRETO, prompt_preview=SECRETO)
        ConsumoTokenIA.objects.filter(pk=c.pk).update(fecha=cls.ahora - timedelta(days=dias))
        return c

    def post(self, usuario, datos, enforce=False):
        peticion = RequestFactory().post('/crm/centro-ia/', datos)
        peticion._dont_enforce_csrf_checks = True
        peticion.user = usuario
        peticion.session = {}
        peticion._messages = mock.MagicMock()
        return peticion


class UsoTest(Base):
    def test_totales_y_costos_del_periodo(self):
        r = uso_ia.resumen_uso(30, self.ahora)
        self.assertEqual(r['total']['tokens'], 2_000_000 + 1000 + 3000)
        self.assertEqual(r['total']['llamadas'], 3)
        esperado = costos_ia.costo_usd('gpt-4o-mini', 1_000_500, 1_000_500)
        self.assertAlmostEqual(r['total']['costo'], round(esperado, 4), places=4)
        self.assertEqual(len(r['serie']), 30)
        self.assertEqual(r['serie'][-1]['tokens'], 2_000_000)

    def test_el_consumo_fuera_del_periodo_no_cuenta(self):
        self.assertEqual(uso_ia.resumen_uso(7, self.ahora)['total']['tokens'], 2_004_000)
        self.assertEqual(uso_ia.resumen_uso(90, self.ahora)['total']['tokens'], 2_004_000 + 19998)

    def test_periodo_invalido_usa_30_dias(self):
        for valor in ('x', '5', None, '-1', '9999'):
            self.assertEqual(uso_ia.resumen_uso(valor, self.ahora)['dias'], 30)

    def test_por_modelo_clave_y_cliente(self):
        r = uso_ia.resumen_uso(30, self.ahora)
        self.assertEqual([f['nombre'] for f in r['por_modelo']], ['gpt-4o-mini', 'qwen3:8b'])
        self.assertEqual(r['por_modelo'][1]['costo'], 0)
        self.assertEqual({f['nombre'] for f in r['por_clave']}, {'Clave OpenAI', 'Clave Ollama'})
        clientes = {f['nombre']: f['tokens'] for f in r['por_cliente']}
        self.assertEqual(clientes['Cliente'], 2_001_000)
        self.assertEqual(clientes['Jefe'], 3000)

    def test_limites_avisan_cuantos_quedan_fuera(self):
        with mock.patch.object(uso_ia, 'LIMITE_CLAVES', 1), mock.patch.object(uso_ia, 'LIMITE_MODELOS', 1):
            r = uso_ia.resumen_uso(30, self.ahora)
        self.assertEqual((len(r['por_clave']), r['claves_mas'], len(r['por_modelo']), r['modelos_mas']), (1, 1, 1, 1))

    def test_pocas_consultas_y_ninguna_trae_textos(self):
        with CaptureQueriesContext(connection) as consultas:
            uso_ia.resumen_uso(30, self.ahora)
        self.assertLessEqual(len(consultas), 5)
        for consulta in consultas:
            for campo in ('prompt_full', 'respuesta_full', 'mensaje_usuario', 'prompt_preview'):
                self.assertNotIn(campo, consulta['sql'])

    def test_el_html_no_muestra_textos(self):
        html = render_to_string('crm/centro_ia/_uso_costos.html', {'u': uso_ia.resumen_uso(30, self.ahora)})
        self.assertNotIn(SECRETO, html)
        self.assertIn('/whatsapp/trazas/', html)


class PermisosTest(Base):
    def test_uso_costos_solo_administrador(self):
        self.assertEqual(vista.uso_costos(self.post(self.cliente, {'action': 'uso_costos'})).status_code, 403)
        respuesta = vista.uso_costos(self.post(self.admin, {'action': 'uso_costos', 'dias': '7'}))
        self.assertEqual(respuesta.status_code, 200)
        cuerpo = json.loads(respuesta.content)
        self.assertEqual((cuerpo['dias'], len(cuerpo['serie'])), (7, 7))
        self.assertEqual(vista.uso_costos(self.post(self.gerente, {})).status_code, 200)

    def test_guardar_alerta_solo_administrador(self):
        datos = {'apikey': self.k_openai.pk, 'umbral_diario': '10', 'umbral_mensual': '20', 'notificar_a': [self.admin.pk]}
        self.assertEqual(vista.guardar_alerta(self.post(self.cliente, datos)).status_code, 403)
        self.assertFalse(AlertaConsumoIA.objects.exists())

    def test_post_sin_csrf_se_rechaza(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.admin)
        respuesta = cliente.post('/crm/centro-ia/', {'action': 'guardar_alerta', 'apikey': self.k_openai.pk})
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(AlertaConsumoIA.objects.exists())


class AlertasTest(Base):
    def guardar(self, **cambios):
        datos = {'apikey': self.k_openai.pk, 'umbral_diario': '100', 'umbral_mensual': '1000', 'notificar_a': [self.admin.pk]}
        datos.update(cambios)
        with mock.patch.object(vista, 'log') as auditoria:
            respuesta = vista.guardar_alerta(self.post(self.admin, datos))
        return json.loads(respuesta.content), auditoria

    def test_guarda_umbrales_y_destinatarios_y_audita(self):
        cuerpo, auditoria = self.guardar(notificar_a=[self.admin.pk, self.gerente.pk])
        self.assertFalse(cuerpo['error'])
        alerta = AlertaConsumoIA.objects.get(apikey=self.k_openai)
        self.assertEqual((alerta.umbral_diario, alerta.umbral_mensual), (100, 1000))
        self.assertEqual({u.pk for u in alerta.notificar_a.all()}, {self.admin.pk, self.gerente.pk})
        auditoria.assert_called_once()

    def test_edita_la_alerta_existente_sin_duplicarla(self):
        self.guardar()
        self.guardar(umbral_diario='0', umbral_mensual='500')
        self.assertEqual(AlertaConsumoIA.objects.filter(apikey=self.k_openai).count(), 1)
        self.assertEqual(AlertaConsumoIA.objects.get(apikey=self.k_openai).umbral_mensual, 500)

    def test_rechaza_valores_invalidos(self):
        casos = (
            {'umbral_diario': '-5'}, {'umbral_diario': 'abc'}, {'umbral_mensual': '1.5'}, {'umbral_mensual': '99999999999999'}, {'umbral_diario': '2147483648'},
            {'umbral_diario': '500', 'umbral_mensual': '100'}, {'notificar_a': []}, {'notificar_a': [self.cliente.pk]},
            {'notificar_a': ['x']}, {'apikey': '999999'}, {'apikey': 'abc'}, {'apikey': ''},
        )
        for caso in casos:
            cuerpo, auditoria = self.guardar(**caso)
            self.assertTrue(cuerpo['error'], caso)
            auditoria.assert_not_called()
        self.assertFalse(AlertaConsumoIA.objects.exists())

    def test_el_maximo_de_postgres_se_acepta_y_uno_mas_no(self):
        self.assertFalse(self.guardar(umbral_diario='2147483647', umbral_mensual='2147483647')[0]['error'])
        self.assertTrue(self.guardar(umbral_mensual='2147483648')[0]['error'])

    def test_sin_umbrales_se_puede_guardar_sin_destinatarios(self):
        cuerpo, _ = self.guardar(umbral_diario='0', umbral_mensual='0', notificar_a=[])
        self.assertFalse(cuerpo['error'])

    def test_contexto_de_la_pantalla(self):
        self.guardar()
        with CaptureQueriesContext(connection) as consultas:
            contexto = vista.contexto_alertas()
        self.assertLessEqual(len(consultas), 6)
        filas = {f['nombre']: f for f in contexto['alertas_claves']}
        self.assertEqual((filas['Clave OpenAI']['diario'], filas['Clave OpenAI']['mensual']), (100, 1000))
        self.assertEqual(filas['Clave Ollama']['diario'], 0)
        self.assertEqual({d['username'] for d in contexto['alertas_destinatarios']}, {'jefe', 'gerente'})
        self.assertEqual(filas['Clave OpenAI']['consumo_hoy'], 2_000_000)

    def test_la_plantilla_lleva_csrf_y_formulario_por_clave(self):
        contexto = vista.contexto_alertas()
        contexto.update(csrf_token='tokenprueba', request=mock.MagicMock(path='/crm/centro-ia/'))
        html = render_to_string('crm/centro_ia/_alertas.html', contexto)
        self.assertEqual(html.count('name="action" value="guardar_alerta"'), 2)
        self.assertEqual(html.count('name="csrfmiddlewaretoken"'), 2)
        self.assertNotIn(SECRETO, html)


class PuertaTest(Base):
    def _pantalla(self, es_admin):
        from types import SimpleNamespace
        ruta = '/crm/centro-ia/'
        contexto = {
            'request': SimpleNamespace(user=self.admin, path=ruta, get_full_path=lambda: ruta, session={}),
            'grupos': [], 'modulos_id': [], 'ruta_val': ruta, 'group': '', 'fecha_session_expira': 3600,
            'csrf_token': 'prueba', 'es_admin_ia': es_admin, 'keys': [], 'agentes': [], 'agentes_vectorizables': [],
            'parametros': [], 'plataforma_comportamiento': [], 'plataforma_limites': [],
        }
        if es_admin:
            contexto.update(vista.contexto_alertas())
        from crm.view_centro_ia import contexto_pestanas
        contexto.update(contexto_pestanas(ruta, es_admin))
        return render_to_string('crm/centro_ia/index.html', contexto)

    def test_las_pestanas_solo_salen_para_administradores(self):
        con, sin = self._pantalla(True), self._pantalla(False)
        for marca in ('id="ciaUso"', 'id="ciaAlertas"', 'data-bs-target="#ciaUso"', 'guardar_alerta'):
            self.assertIn(marca, con, marca)
            self.assertNotIn(marca, sin, marca)
        self.assertIn('id="ciaOptim"', sin)
