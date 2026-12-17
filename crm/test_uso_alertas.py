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


def periodo(valor, ahora, **extra):
    return uso_ia.leer_periodo({'periodo': valor, **extra}, ahora.date())


class UsoTest(Base):
    def test_totales_y_costos_del_periodo(self):
        r = uso_ia.resumen_uso(periodo('30', self.ahora), self.ahora)
        self.assertEqual(r['total']['tokens'], 2_000_000 + 1000 + 3000)
        self.assertEqual(r['total']['llamadas'], 3)
        esperado = costos_ia.costo_usd('gpt-4o-mini', 1_000_500, 1_000_500)
        self.assertAlmostEqual(r['total']['costo'], esperado, places=5)
        self.assertEqual(len(r['serie']), 30)
        self.assertEqual(r['serie'][-1]['tokens'], 2_000_000)
        self.assertFalse(r['por_hora'])

    def test_el_consumo_fuera_del_periodo_no_cuenta(self):
        self.assertEqual(uso_ia.resumen_uso(periodo('7', self.ahora), self.ahora)['total']['tokens'], 2_004_000)
        hoy = self.ahora.date()
        rango = periodo('rango', self.ahora, desde=(hoy - timedelta(days=89)).isoformat(), hasta=hoy.isoformat())
        self.assertEqual(uso_ia.resumen_uso(rango, self.ahora)['total']['tokens'], 2_004_000 + 19998)

    def test_periodo_invalido_usa_30_dias(self):
        for valor in ('x', '5', None, '-1', '9999'):
            p = periodo(valor, self.ahora)
            self.assertEqual((p['periodo'], (p['hasta'] - p['desde']).days), ('30', 29))

    def test_rango_invertido_se_ordena_y_se_limita_a_un_anio(self):
        p = periodo('rango', self.ahora, desde='2026-03-10', hasta='2026-03-01')
        self.assertEqual((p['desde'].isoformat(), p['hasta'].isoformat()), ('2026-03-01', '2026-03-10'))
        p = periodo('rango', self.ahora, desde='2020-01-01', hasta='2026-03-01')
        self.assertEqual((p['hasta'] - p['desde']).days, 365)

    def test_mes_anterior(self):
        p = uso_ia.leer_periodo({'periodo': 'mes_anterior'}, datetime(2026, 3, 15).date())
        self.assertEqual((p['desde'].isoformat(), p['hasta'].isoformat()), ('2026-02-01', '2026-02-28'))

    def test_un_dia_va_por_hora(self):
        r = uso_ia.resumen_uso(periodo('hoy', self.ahora), self.ahora)
        self.assertTrue(r['por_hora'])
        self.assertEqual(len(r['serie']), 24)
        self.assertEqual(r['serie'][self.ahora.hour]['tokens'], 2_000_000)
        self.assertEqual(r['serie'][0]['fecha'], '00:00')

    def test_por_modelo_clave_y_cliente_ordenados_por_costo(self):
        r = uso_ia.resumen_uso(periodo('30', self.ahora), self.ahora)
        self.assertEqual([f['nombre'] for f in r['por_modelo']], ['gpt-4o-mini', 'qwen3:8b'])
        self.assertEqual(r['por_modelo'][1]['costo'], 0)
        self.assertEqual(r['por_modelo'][0]['porcentaje'], 100.0)
        self.assertEqual({f['nombre'] for f in r['por_clave']}, {'Clave OpenAI', 'Clave Ollama'})
        clientes = {f['nombre']: f['tokens'] for f in r['por_cliente']}
        self.assertEqual(clientes['Cliente'], 2_001_000)
        self.assertEqual(clientes['Jefe'], 3000)

    def test_limites_avisan_cuantos_quedan_fuera(self):
        with mock.patch.object(uso_ia, 'LIMITE_CLAVES', 1), mock.patch.object(uso_ia, 'LIMITE_MODELOS', 1):
            r = uso_ia.resumen_uso(periodo('30', self.ahora), self.ahora)
        self.assertEqual((len(r['por_clave']), r['claves_mas'], len(r['por_modelo']), r['modelos_mas']), (1, 1, 1, 1))

    def test_pocas_consultas_y_ninguna_trae_textos(self):
        with CaptureQueriesContext(connection) as consultas:
            uso_ia.resumen_uso(periodo('30', self.ahora), self.ahora)
        self.assertLessEqual(len(consultas), 8)
        for consulta in consultas:
            for campo in ('prompt_full', 'respuesta_full', 'mensaje_usuario', 'prompt_preview'):
                self.assertNotIn(campo, consulta['sql'])

    def test_el_html_no_muestra_textos(self):
        html = render_to_string('crm/centro_ia/_uso_costos.html', {
            'u': uso_ia.resumen_uso(periodo('30', self.ahora), self.ahora), 'v': uso_ia.en_vivo(self.ahora)})
        self.assertNotIn(SECRETO, html)
        self.assertIn('/whatsapp/trazas/', html)
        for marca in ('Por uso', 'Por usuario', 'Hoy en vivo', 'cia-traza-ver', 'value="mes_anterior"', 'value="rango"'):
            self.assertIn(marca, html)


class UnidadesTest(Base):
    """Imágenes y video se cuentan por unidad y con el costo guardado en cada llamada, no por tokens."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.k_img = ApiKeyIA.objects.create(perfil=cls.perfil_a, descripcion='mag', alias='Magnific', proveedor=3,
                                            modelo='magnific-flux-2-pro')
        for imagenes, accion, ventana in ((2, 'generar_imagen', '/publicaciones/generar-con-ia/'),
                                          (1, 'editar_imagen', '/publicaciones/generar-con-ia/')):
            ConsumoTokenIA.objects.create(apikey=cls.k_img, modelo='magnific-flux-2-pro', tokens_salida=1000 * imagenes,
                                          tokens_total=1000 * imagenes, unidad='imagen', unidades=imagenes,
                                          origen='contenido_imagen', accion=accion, ventana=ventana)
        ConsumoTokenIA.objects.create(apikey=cls.k_img, modelo='magnific-kling-v2-6-pro', tokens_salida=5000,
                                      tokens_total=5000, unidad='segundo', unidades=5, origen='otro',
                                      accion='generar_video')
        viejo = ConsumoTokenIA.objects.create(apikey=cls.k_img, modelo='image-01', tokens_salida=3000,
                                              tokens_total=3000, origen='otro')
        ConsumoTokenIA.objects.filter(pk=viejo.pk).update(costo_usd=None, accion='')
        ConsumoTokenIA.objects.create(apikey=cls.k_openai, modelo='gpt-4o-mini', tokens_entrada=100, tokens_salida=100,
                                      tokens_total=200, origen='contenido', rol_experto='redactor',
                                      ventana='/publicaciones/generar-con-ia/')

    def resumen(self):
        return uso_ia.resumen_uso(periodo('hoy', self.ahora), self.ahora)

    def test_el_costo_es_el_guardado_por_imagen_y_por_segundo(self):
        modelos = {f['nombre']: f for f in self.resumen()['por_modelo']}
        flux = modelos['magnific-flux-2-pro']
        self.assertAlmostEqual(flux['costo'], 0.15, places=6)
        self.assertEqual((flux['imagenes'], flux['tokens'], flux['unidades_txt']), (3, 0, '3 imágenes'))
        kling = modelos['magnific-kling-v2-6-pro']
        self.assertAlmostEqual(kling['costo'], 0.225, places=6)
        self.assertEqual(kling['unidades_txt'], '5 s de video')
        viejo = modelos['image-01']
        self.assertEqual((viejo['imagenes'], viejo['tokens'], viejo['estimadas']), (3, 0, 1))
        self.assertAlmostEqual(viejo['costo'], 3 * 0.0035, places=6)
        self.assertEqual(flux['costo_txt'], '0,1500')

    def test_la_tarjeta_y_el_grafico_suman_el_costo_real(self):
        r = self.resumen()
        texto = costos_ia.costo_usd('gpt-4o-mini', 1_000_100, 1_000_100)
        self.assertAlmostEqual(r['total']['costo'], texto + 0.15 + 0.225 + 0.0105, places=5)
        self.assertAlmostEqual(sum(p['costo'] for p in r['serie']), r['total']['costo'], places=5)
        self.assertEqual((r['total']['imagenes'], r['total']['segundos']), (6, 5))
        self.assertEqual(r['total']['estimadas'], 1)

    def test_por_uso_separa_las_funciones(self):
        usos = {f['nombre']: f for f in self.resumen()['por_uso']}
        self.assertEqual(usos[uso_ia.USOS['imagen']]['imagenes'], 5)
        self.assertEqual(usos[uso_ia.USOS['editar_imagen']]['imagenes'], 1)
        self.assertEqual(usos[uso_ia.USOS['video']]['segundos'], 5)
        self.assertEqual(usos[uso_ia.USOS['texto_generar']]['tokens'], 200)
        self.assertEqual(usos[uso_ia.USOS['sin_origen']]['tokens'], 2_000_000)
        self.assertAlmostEqual(sum(f['porcentaje'] for f in self.resumen()['por_uso']), 100, delta=0.5)

    def test_uso_de_reglas(self):
        casos = (
            (('whatsapp', 'whatsapp', 'tokens', 'gemini-2.5-flash', '', ''), 'chat'),
            (('contenido', 'contenido', 'tokens', 'x', '/crm/equipos-marca/', 'redactor'), 'texto_equipo'),
            (('contenido', 'contenido', 'tokens', 'x', '/crm/perfil_empresa/', 'estratega'), 'llenar_marca'),
            (('resumidor', '', 'tokens', 'gemma4:31b', '', ''), 'resumen'),
            (('dpchatbot_explicar', '', 'tokens', 'x', '', ''), 'asistentes'),
            (('otro', 'otro', 'tokens', 'x', '', ''), 'otro'),
        )
        for argumentos, esperado in casos:
            self.assertEqual(uso_ia.uso_de(*argumentos)[0], esperado, argumentos)

    def test_audio_efectos_y_angulos_tienen_su_propio_uso_y_su_unidad(self):
        casos = (
            (('contenido', 'generar_musica', 'segundo', 'magnific-lyria', '/publicaciones/generar-con-ia/', ''), 'musica'),
            (('contenido', 'generar_efecto_sonido', 'segundo', 'x', '', ''), 'sonido'),
            (('contenido', 'generar_voz_en_off', 'segundo', 'x', '', ''), 'voz'),
            (('contenido', 'generar_efecto_video', 'segundo', 'x', '', ''), 'efecto_video'),
            (('contenido', 'cambiar_angulo', 'imagen', 'x', '', ''), 'angulo'),
            (('contenido', 'generar_video', 'segundo', 'x', '', ''), 'video'),
        )
        for argumentos, esperado in casos:
            self.assertEqual(uso_ia.uso_de(*argumentos)[0], esperado, argumentos)
        fila = {'tokens': 0, 'imagenes': 0, 'segundos': 30}
        self.assertEqual(uso_ia.texto_unidades(fila, uso_ia.USOS['musica']), '30 s de audio')
        self.assertEqual(uso_ia.texto_unidades(fila, uso_ia.USOS['voz']), '30 bloques de 10 caracteres')
        self.assertEqual(uso_ia.texto_unidades(fila, uso_ia.USOS['video']), '30 s de video')
        self.assertEqual(uso_ia.texto_unidades({**fila, 'nombre': uso_ia.USOS['sonido']}), '30 s de audio')
        from agents_ai.providers import magnific
        self.assertEqual(uso_ia.texto_unidades({**fila, 'nombre': magnific.MODELO_MUSICA}), '30 s de audio')
        self.assertEqual(uso_ia.texto_unidades({**fila, 'nombre': 'kling-v2'}), '30 s de video')

    def test_por_usuario_y_ultimas_llamadas(self):
        r = self.resumen()
        self.assertTrue(r['por_usuario'])
        self.assertEqual(r['llamadas'][0]['uso'], uso_ia.USOS['texto_generar'])
        self.assertLessEqual(len(r['llamadas']), uso_ia.LIMITE_LLAMADAS)
        self.assertIn('id', r['llamadas'][0])

    def test_en_vivo(self):
        with CaptureQueriesContext(connection) as consultas:
            v = uso_ia.en_vivo(self.ahora + timedelta(seconds=5))
        self.assertLessEqual(len(consultas), 3)
        self.assertEqual(v['hoy']['llamadas'], 6)
        self.assertGreater(v['hoy']['costo'], 0.38)
        self.assertEqual(v['ultima']['modelo'], 'gpt-4o-mini')
        self.assertEqual(v['ultima']['hace'], 'hace unos segundos')


class TrazaTest(Base):
    def test_limpiar_oculta_secretos_imagenes_y_recorta(self):
        from crm import trazas_consumo
        texto = ('Authorization: Bearer abcdefghijklmnop123 api_key=MISECRETO99 clave sk-proj-ABCDEFGHIJKLMNOP '
                 'AIzaSyA1234567890abcdefghijk data:image/png;base64,' + 'A' * 400)
        limpio = trazas_consumo.limpiar(texto)
        for secreto in ('abcdefghijklmnop123', 'MISECRETO99', 'sk-proj-ABCDEFGHIJKLMNOP', 'AIzaSyA1234567890', 'AAAA'):
            self.assertNotIn(secreto, limpio)
        self.assertIn('[imagen image/png en base64', limpio)
        largo = 'hola mundo ' * 2500
        self.assertIn('[… recortado', trazas_consumo.limpiar(largo))
        self.assertLess(len(trazas_consumo.limpiar(largo)), 20_100)
        self.assertEqual(trazas_consumo.limpiar('A' * 3000), '[datos en base64, 2 KB]')

    def test_al_guardar_se_limpia_la_traza(self):
        c = ConsumoTokenIA.objects.create(apikey=self.k_openai, modelo='gpt-4o-mini', prompt_full='x-api-key: CLAVEMALA1',
                                          respuesta_full='una respuesta larga ' * 1500)
        c.refresh_from_db()
        self.assertNotIn('CLAVEMALA1', c.prompt_full)
        self.assertLess(len(c.respuesta_full), 20_100)

    def test_accion_traza_solo_administrador(self):
        c = ConsumoTokenIA.objects.create(apikey=self.k_openai, modelo='gpt-4o-mini', tokens_entrada=10,
                                          prompt_full='[Sistema]\nHola PEDIDO-777', respuesta_full='RESPUESTA-888')
        self.assertEqual(vista.uso_costos(self.post(self.cliente, {'action': 'traza_consumo', 'id': c.pk})).status_code, 403)
        cuerpo = json.loads(vista.uso_costos(self.post(self.admin, {'action': 'traza_consumo', 'id': c.pk})).content)
        self.assertFalse(cuerpo['error'])
        self.assertIn('PEDIDO-777', cuerpo['html'])
        self.assertIn('RESPUESTA-888', cuerpo['html'])
        for malo in ('abc', '', '99999999', '1' * 30):
            self.assertTrue(json.loads(vista.uso_costos(self.post(self.admin, {'action': 'traza_consumo', 'id': malo})).content)['error'])

    def test_traza_sin_texto_lo_explica(self):
        c = ConsumoTokenIA.objects.create(apikey=self.k_openai, modelo='gpt-4o-mini')
        cuerpo = json.loads(vista.uso_costos(self.post(self.admin, {'action': 'traza_consumo', 'id': c.pk})).content)
        self.assertIn('no guardó', cuerpo['html'])

    def test_uso_vivo(self):
        self.assertEqual(vista.uso_costos(self.post(self.cliente, {'action': 'uso_vivo'})).status_code, 403)
        cuerpo = json.loads(vista.uso_costos(self.post(self.admin, {'action': 'uso_vivo'})).content)
        self.assertIn('Hoy en vivo', cuerpo['html'])


class PermisosTest(Base):
    def test_uso_costos_solo_administrador(self):
        self.assertEqual(vista.uso_costos(self.post(self.cliente, {'action': 'uso_costos'})).status_code, 403)
        respuesta = vista.uso_costos(self.post(self.admin, {'action': 'uso_costos', 'periodo': '7'}))
        self.assertEqual(respuesta.status_code, 200)
        cuerpo = json.loads(respuesta.content)
        self.assertEqual((cuerpo['periodo'], len(cuerpo['serie'])), ('7', 7))
        rango = json.loads(vista.uso_costos(self.post(self.admin, {
            'action': 'uso_costos', 'periodo': 'rango', 'desde': '2026-01-01', 'hasta': '2026-01-01'})).content)
        self.assertEqual((rango['por_hora'], len(rango['serie']), rango['desde']), (True, 24, '2026-01-01'))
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
