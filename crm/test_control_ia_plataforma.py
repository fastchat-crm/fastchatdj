"""Pruebas del control único de las claves de la plataforma (agents_ai/providers/autorizacion.py y los permisos de
crm/ia_disponible.py) y de los hallazgos de la tercera revisión (2026-12-08): respaldo global de una clave propia (B1),
reserva del chat web por clave (B2), imagen y audio del chat de prueba (B3), Constructor con la clave de la consola (I1),
clasificación de comentarios (I2), IP del visitante del chat web (I3) y los menores. Incluye el inventario de todos los
sitios del árbol que llaman a un proveedor: falla si aparece uno nuevo que no pase por el control.
Base SQLite en memoria; claves falsas; nunca un proveedor real ni el Redis real."""
import ast
import json
import os
from datetime import datetime
from pathlib import Path
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import RequestFactory, SimpleTestCase, TestCase  # noqa: E402

from agents_ai.providers import autorizacion  # noqa: E402
from autenticacion.models import Usuario  # noqa: E402
from crm import claves_defecto, ia_disponible, topes_ia  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA  # noqa: E402
from seguridad.models import ParametroSistema  # noqa: E402

_entorno = {}
RAIZ = Path(__file__).resolve().parent.parent
SECRETO = 'sk-PRUEBA-FALSA-CONTROL-0000-abcd'
CONSTRUCTORES = {'ChatOpenAI', 'ChatAnthropic', 'ChatGoogleGenerativeAI', 'GoogleGenerativeAIEmbeddings',
                 'OpenAIEmbeddings', 'ChatOllama', 'OllamaEmbeddings', 'GenerativeModel', 'configure', 'OpenAI',
                 'Anthropic'}
METODOS = {'get_llm', 'get_embeddings', 'list_models', 'get_llm_cached', 'get_embeddings_cached'}
HTTP = {'post', 'get', 'request', 'put'}
CLIENTES_HTTP = {'requests', 'cliente', 'httpx'}
HOSTS = ('minimax', 'api.openai.com', 'anthropic.com', 'generativelanguage', 'deepseek', 'ollama.com',
         'api.magnific.com', 'magnific.URL_API')
EXCEPCIONES = {
    'agents_ai/sample.py': 'ejemplo suelto que nadie importa; usa las claves del entorno, no una ApiKeyIA',
    'scripts/imagen_de_prueba_minimax.py': 'script independiente sin Django: la clave sale de un archivo que pasa el '
                                           'Administrador en el servidor, no de la base',
    'scripts/registrar_clave_magnific.py': 'script del Administrador: verifica una clave NUEVA de Magnific (variable de '
                                           'entorno) antes de guardarla; todavía no es una ApiKeyIA de la plataforma',
}
PROVEEDORES_ENVUELTOS = ('agents_ai/providers/',)
SITIOS_CONOCIDOS = {
    'agents_ai/agentes/auditor.py', 'agents_ai/ai_actions/base.py', 'agents_ai/generacion_imagen.py',
    'agents_ai/generacion_video.py', 'agents_ai/rag/weaviate.py', 'crm/api_ia.py', 'crm/view_chat_agente.py',
    'scripts/demo_voz_ia.py', 'voz/services.py', 'agents_ai/providers/__init__.py', 'agents_ai/providers/claude.py',
    'agents_ai/providers/gemini.py', 'agents_ai/providers/ollama.py', 'agents_ai/providers/ollama_local.py',
    'agents_ai/providers/openai.py', 'agents_ai/providers/openai_compat.py', 'agents_ai/providers/magnific.py',
    'agents_ai/providers/gemini_imagen.py',
}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def _fuentes():
    excluidos = {'venv', 'migrations', '__pycache__', '.omc', 'node_modules', 'static', 'media', 'logs'}
    for base, dirs, archivos in os.walk(RAIZ):
        dirs[:] = [d for d in dirs if d not in excluidos]
        for nombre in archivos:
            if nombre.endswith('.py') and not nombre.startswith('test') and nombre != 'tests.py':
                ruta = Path(base) / nombre
                yield str(ruta.relative_to(RAIZ)), ruta.read_text(encoding='utf-8')


def _nombre(llamada):
    return llamada.func.attr if isinstance(llamada.func, ast.Attribute) else getattr(llamada.func, 'id', '')


def _guardas(arboles):
    """Funciones que llaman a `exigir_clave` (p. ej. `ai_actions.base.validar_apikey`): llamarlas cuenta como pasar por
    el control."""
    nombres = {'exigir_clave'}
    for arbol in arboles.values():
        for nodo in ast.walk(arbol):
            if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                    isinstance(n, ast.Call) and _nombre(n) == 'exigir_clave' for n in ast.walk(nodo)):
                nombres.add(nodo.name)
    return nombres


def inventario():
    """[(archivo, línea, función, llamada, tipo, cubierta)] de todos los sitios que llaman a un proveedor: construyen un
    cliente de chat o de embeddings (`CONSTRUCTORES`), piden a un `BaseProvider` (`METODOS`, envueltos por
    `BaseProvider.__init_subclass__`) o hacen una petición HTTP en un módulo que habla con un proveedor (`HOSTS`).
    Cubierta: la función que la contiene pasa antes por el control (`exigir_clave` o una función que lo llama) o es un
    método de un provider (envuelto)."""
    arboles = {}
    for ruta, fuente in _fuentes():
        try:
            arboles[ruta] = (ast.parse(fuente), any(h in fuente for h in HOSTS))
        except SyntaxError:
            continue
    guardas = _guardas({r: a for r, (a, _h) in arboles.items()})
    sitios = []
    for ruta, (arbol, con_host) in arboles.items():
        def visitar(nodo, funcion, clase):
            for hijo in ast.iter_child_nodes(nodo):
                if isinstance(hijo, ast.ClassDef):
                    visitar(hijo, funcion, hijo)
                    continue
                if isinstance(hijo, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    visitar(hijo, hijo, clase)
                    continue
                if isinstance(hijo, ast.Call):
                    nombre, tipo = _nombre(hijo), None
                    if nombre in CONSTRUCTORES:
                        tipo = 'cliente'
                    elif nombre in METODOS:
                        tipo = 'metodo'
                    elif (nombre in HTTP and con_host and isinstance(hijo.func, ast.Attribute)
                          and getattr(hijo.func.value, 'id', '') in CLIENTES_HTTP):
                        tipo = 'http'
                    if tipo:
                        alcance = funcion if funcion is not None else arbol
                        antes = any(isinstance(n, ast.Call) and _nombre(n) in guardas and n.lineno <= hijo.lineno
                                    for n in ast.walk(alcance))
                        envuelto = (ruta.startswith(PROVEEDORES_ENVUELTOS) and clase is not None and funcion is not None
                                    and funcion.name in ('get_llm', 'get_embeddings', 'list_models'))
                        sitios.append((ruta, hijo.lineno, getattr(funcion, 'name', '<módulo>'), nombre, tipo,
                                       tipo == 'metodo' or antes or envuelto))
                visitar(hijo, funcion, clase)
        visitar(arbol, None, None)
    return sitios


class InventarioTest(SimpleTestCase):
    def test_todo_sitio_que_llama_a_un_proveedor_pasa_por_el_control_unico(self):
        sitios = inventario()
        sin_control = [s for s in sitios if not s[5] and s[0] not in EXCEPCIONES]
        self.assertEqual(sin_control, [], 'Un sitio nuevo llama a un proveedor sin pasar por '
                                          'agents_ai.providers.autorizacion.exigir_clave')
        archivos = {s[0] for s in sitios if s[4] != 'metodo'} - set(EXCEPCIONES)
        self.assertEqual(archivos - SITIOS_CONOCIDOS, set(), 'Sitio nuevo: revisa que pase por el control y agrégalo')
        self.assertTrue({'crm/api_ia.py', 'voz/services.py', 'agents_ai/generacion_video.py'} <= archivos)

    def test_las_excepciones_siguen_sin_usarse_desde_el_codigo(self):
        for ruta, fuente in _fuentes():
            if ruta in EXCEPCIONES:
                continue
            self.assertNotIn('agents_ai.sample', fuente, ruta)
            self.assertNotIn('imagen_de_prueba_minimax import', fuente, ruta)

    def test_solo_ia_disponible_da_permisos(self):
        for ruta, fuente in _fuentes():
            if ruta in ('crm/ia_disponible.py', 'agents_ai/providers/autorizacion.py'):
                continue
            for marca in ('autorizacion.conceder', 'autorizacion.fijar', 'autorizacion.Permiso', '_PERMISO.set'):
                self.assertNotIn(marca, fuente, ruta)

    def test_cada_provider_registrado_corta_la_clave_de_la_plataforma_sin_permiso(self):
        from agents_ai.providers import _PROVIDERS
        with mock.patch.object(autorizacion, '_es_texto_de_plataforma', return_value=True):
            for proveedor in _PROVIDERS.values():
                with self.assertRaises(autorizacion.SinPermisoDePlataforma, msg=proveedor.name):
                    proveedor.get_llm(SECRETO, proveedor.default_model(), 10)
                with self.assertRaises(autorizacion.SinPermisoDePlataforma, msg=proveedor.name):
                    proveedor.get_embeddings(SECRETO)
                if 'list_models' in type(proveedor).__dict__:
                    with self.assertRaises(autorizacion.SinPermisoDePlataforma, msg=proveedor.name):
                        proveedor.list_models(SECRETO)


def crear_usuario(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('jefe_ctl', is_superuser=True, is_staff=True)
        cls.comun = crear_usuario('comun_ctl', is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.comun, nombre_empresa='Cliente Control')

    def setUp(self):
        cache.clear()
        claves_defecto.fijar_corte()

    def global_(self, alias, modelo='deepseek-v4.1-flash', proveedor=7, **extra):
        return ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=f'{SECRETO}-{alias}', alias=alias,
                                       proveedor=proveedor, modelo=modelo, **extra)

    def propia(self, alias, perfil=None, **extra):
        return ApiKeyIA.objects.create(perfil=perfil or self.perfil, es_global=False, descripcion=f'{SECRETO}-p-{alias}',
                                       alias=alias, proveedor=3, modelo='gpt-4o-mini', **extra)

    def por_aprobar(self, tope_prueba='0'):
        claves_defecto.guardar(claves_defecto.TOPE_PRUEBA, tope_prueba)
        cache.clear()
        return mock.patch.object(claves_defecto, 'aprobada', return_value=False)


class ControlUnicoTest(Base):
    def test_clave_de_la_plataforma_sin_permiso_se_corta_y_se_registra_sin_el_secreto(self):
        clave = self.global_('g')
        with self.assertLogs('agents_ai.providers.autorizacion', 'WARNING') as registro:
            with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                autorizacion.exigir_clave(clave.descripcion, clave)
        self.assertNotIn(SECRETO, ' '.join(registro.output))
        self.assertTrue(autorizacion.es_de_plataforma(clave.descripcion))
        self.assertEqual(autorizacion.exigir_clave(self.propia('p').descripcion), f'{SECRETO}-p-p')

    def test_permiso_del_cliente_pasa_y_se_verifica_en_cada_uso(self):
        clave = self.global_('g')
        with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_MENSAJES):
            self.assertEqual(autorizacion.exigir_clave(clave.descripcion, clave), clave.descripcion)
            claves_defecto.guardar(claves_defecto.CLIENTE, claves_defecto.APAGADA, self.perfil.pk)
            cache.clear()
            with self.assertRaises(autorizacion.SinPermisoDePlataforma) as error:
                autorizacion.exigir_clave(clave.descripcion, clave)
        self.assertEqual(error.exception.estado.causa, ia_disponible.APAGADA)
        with self.assertRaises(autorizacion.SinPermisoDePlataforma):
            autorizacion.exigir_clave(clave.descripcion, clave)

    def test_cuenta_por_aprobar_con_prueba_en_cero_no_usa_la_plataforma_por_ningun_canal(self):
        clave = self.global_('g')
        with self.por_aprobar('0'):
            for canal in ia_disponible.CANALES_DEL_CLIENTE:
                with ia_disponible.autorizar(self.perfil.pk, canal=canal):
                    with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                        autorizacion.exigir_clave(clave.descripcion, clave)

    def test_permiso_vencido_no_vale(self):
        clave = self.global_('g')
        with ia_disponible.autorizar(self.perfil.pk), mock.patch.object(autorizacion.time, 'monotonic',
                                                                         return_value=10 ** 9):
            with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                autorizacion.exigir_clave(clave.descripcion, clave)

    def test_la_cache_de_clientes_no_salta_el_control(self):
        from agents_ai.providers import _llm_cache, get_llm_cached, get_provider
        clave = self.global_('g')
        proveedor = get_provider('openai')
        with ia_disponible.autorizar(self.perfil.pk), mock.patch.object(type(proveedor), 'get_llm',
                                                                        return_value=object()):
            get_llm_cached(proveedor, clave.descripcion, 'gpt-4o-mini', 10)
        with self.assertRaises(autorizacion.SinPermisoDePlataforma):
            get_llm_cached(proveedor, clave.descripcion, 'gpt-4o-mini', 10)
        _llm_cache.clear()

    def test_administrador_solo_si_lo_es_y_sistema_con_motivo_y_limite(self):
        clave = self.global_('g')
        peticion = RequestFactory().get('/')
        peticion.session = {}
        with ia_disponible.autorizar_administrador(self.comun, peticion):
            with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                autorizacion.exigir_clave(clave.descripcion, clave)
        with ia_disponible.autorizar_administrador(self.admin, peticion):
            autorizacion.exigir_clave(clave.descripcion, clave)
        with self.assertRaises(ValueError):
            ia_disponible.autorizar_sistema('cualquiera')
        for _vez in range(ia_disponible.PERMISOS_SISTEMA_DIA):
            with ia_disponible.autorizar_sistema('script_de_prueba'):
                autorizacion.exigir_clave(clave.descripcion, clave)
        with ia_disponible.autorizar_sistema('script_de_prueba'):
            with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                autorizacion.exigir_clave(clave.descripcion, clave)

    def test_canal_con_presupuesto_exige_reserva_salvo_para_embeddings(self):
        clave = self.global_('g')
        with mock.patch.object(claves_defecto, 'aprobada', return_value=True):
            with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_WIDGET):
                with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                    autorizacion.exigir_clave(clave.descripcion, clave)
                autorizacion.exigir_clave(clave.descripcion, clave, uso='embeddings')
            reserva = {'abierta': True, 'canal': ia_disponible.CANAL_WIDGET, 'perfil_id': self.perfil.pk,
                       'reservado': 0, 'llaves': {}}
            with ia_disponible.autorizar(self.perfil.pk, canal=ia_disponible.CANAL_WIDGET, reserva=reserva):
                autorizacion.exigir_clave(clave.descripcion, clave)
                ia_disponible.ajustar_canal(reserva, 0)
                with self.assertRaises(autorizacion.SinPermisoDePlataforma):
                    autorizacion.exigir_clave(clave.descripcion, clave)

    def test_el_middleware_da_el_permiso_de_la_cuenta_del_usuario(self):
        clave = self.global_('g')
        vistos = []

        def vista(peticion):
            try:
                autorizacion.exigir_clave(clave.descripcion, clave)
                vistos.append('ok')
            except autorizacion.SinPermisoDePlataforma as error:
                vistos.append(error.estado.causa if error.estado else error.motivo)
            return None
        peticion = RequestFactory().get('/')
        peticion.session, peticion.user = {}, self.comun
        ia_disponible.MiddlewarePermisoIA(vista)(peticion)
        otro = crear_usuario('sin_cuenta_ctl')
        peticion.user = otro
        ia_disponible.MiddlewarePermisoIA(vista)(peticion)
        with self.por_aprobar('0'):
            peticion.user = self.comun
            ia_disponible.MiddlewarePermisoIA(vista)(peticion)
        self.assertEqual(vistos, ['ok', ia_disponible.SIN_CUENTA, ia_disponible.TOPE_CLIENTE])

    def test_el_error_del_control_no_toca_la_clave(self):
        clave = self.global_('g')
        resultado = topes_ia.registrar_error_de_clave(clave, autorizacion.SinPermisoDePlataforma())
        clave.refresh_from_db()
        self.assertEqual((resultado.efecto, clave.estado), (topes_ia.EFECTO_SIN_CAMBIO, True))


class RespaldoGlobalTest(Base):
    """B1: la clave de la plataforma como respaldo de una propia solo entra si la cuenta puede usar la plataforma."""

    def test_el_formulario_del_cliente_no_ofrece_claves_de_la_plataforma(self):
        from crm.forms import ApiKeyIAForm
        global_ = self.global_('g')
        propia = self.propia('otra')
        peticion = RequestFactory().get('/')
        peticion.user = self.comun
        opciones = set(ApiKeyIAForm(request=peticion).fields['clave_respaldo'].queryset.values_list('pk', flat=True))
        self.assertIn(propia.pk, opciones)
        self.assertNotIn(global_.pk, opciones)
        peticion.user = self.admin
        self.assertIn(global_.pk, set(ApiKeyIAForm(request=peticion).fields['clave_respaldo'].queryset
                                      .values_list('pk', flat=True)))

    def test_cuenta_por_aprobar_sin_ia_no_responde_con_el_respaldo_global(self):
        global_ = self.global_('g')
        propia = self.propia('agotada', tope_tokens=1, clave_respaldo=global_)
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Bot')
        agente.apikey.add(propia, global_)
        with mock.patch.object(topes_ia, 'clave_agotada', side_effect=lambda c, ahora=None: c.pk == propia.pk):
            with self.por_aprobar('0'):
                self.assertEqual(topes_ia.claves_para(agente), [])
                self.assertIsNone(topes_ia.clave_disponible(propia))
                self.assertEqual(topes_ia._claves_activas(agente), [propia])
            cache.clear()
            with mock.patch.object(claves_defecto, 'aprobada', return_value=True):
                self.assertEqual(topes_ia.claves_para(agente), [global_])
                self.assertEqual(topes_ia.clave_disponible(propia), global_)


class ChatWebTest(Base):
    """B2 e I3: reserva antes de cada clave de la plataforma, ajuste en `finally`, IP real del visitante."""

    def _peticion(self, agente):
        from crm import chat_widget
        cuerpo = json.dumps({'embed_key': 'x', 'mensaje': 'Hola', 'session_id': 's1'})
        peticion = RequestFactory().post('/', cuerpo, content_type='application/json', REMOTE_ADDR='',
                                         HTTP_X_FORWARDED_FOR='9.9.9.9, 7.7.7.7')
        return chat_widget, peticion

    def test_la_clave_de_la_plataforma_detras_de_una_propia_se_reserva_y_se_ajusta(self):
        global_ = self.global_('g')
        propia = self.propia('falla')
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Web')
        chat_widget, peticion = self._peticion(agente)
        llamadas = []

        def procesar(mensaje, agente_, clave, *args, **kwargs):
            llamadas.append(clave.pk)
            if clave.pk == propia.pk:
                raise RuntimeError('fallo pasajero')
            autorizacion.exigir_clave(clave.descripcion, clave)
            return 'Respuesta', {'total': 123, 'entrada': 100, 'salida': 23}
        reserva = {'abierta': True, 'canal': 'widget', 'perfil_id': self.perfil.pk, 'reservado': 5000, 'llaves': {}}
        with mock.patch.object(chat_widget, '_resolver_embed_key', return_value={'a': agente.pk}), \
                mock.patch.object(chat_widget, '_origen_permitido', return_value=True), \
                mock.patch.object(topes_ia, 'claves_para', return_value=[propia, global_]), \
                mock.patch.object(topes_ia, 'evaluar_topes', return_value=topes_ia.SIN_CORTE), \
                mock.patch.object(claves_defecto, 'aprobada', return_value=True), \
                mock.patch.object(ia_disponible, 'reservar_canal', return_value=('', reserva)) as reservar, \
                mock.patch.object(ia_disponible, 'ajustar_canal', wraps=ia_disponible.ajustar_canal) as ajustar, \
                mock.patch('crm.api_ia._procesar_texto', side_effect=procesar):
            datos = json.loads(chat_widget.widget_mensaje_view(peticion).content)
        self.assertEqual((datos['ok'], datos['respuesta']), (True, 'Respuesta'))
        self.assertEqual(llamadas, [propia.pk, global_.pk])
        self.assertEqual(reservar.call_count, 1)
        self.assertEqual(reservar.call_args[0][2], '7.7.7.7')
        self.assertGreater(reservar.call_args[1]['tokens'], ia_disponible.RESERVA_MINIMA)
        self.assertIn(mock.call(reserva, 123), ajustar.call_args_list)
        self.assertFalse(reserva['abierta'])

    def test_sin_presupuesto_no_llama_con_la_clave_de_la_plataforma(self):
        global_ = self.global_('g')
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Web')
        chat_widget, peticion = self._peticion(agente)
        with mock.patch.object(chat_widget, '_resolver_embed_key', return_value={'a': agente.pk}), \
                mock.patch.object(chat_widget, '_origen_permitido', return_value=True), \
                mock.patch.object(topes_ia, 'claves_para', return_value=[global_]), \
                mock.patch.object(topes_ia, 'evaluar_topes', return_value=topes_ia.SIN_CORTE), \
                mock.patch.object(ia_disponible, 'reservar_canal', return_value=('Sin IA', None)), \
                mock.patch('crm.api_ia._procesar_texto') as procesar:
            datos = json.loads(chat_widget.widget_mensaje_view(peticion).content)
        self.assertEqual((datos['respuesta'], datos['sin_ia']), ('Sin IA', True))
        procesar.assert_not_called()


class ChatDePruebaTest(Base):
    """B3 y menor: imagen y audio del chat de prueba reservan; una excepción devuelve la reserva."""

    def test_imagen_con_la_clave_de_la_plataforma_reserva_o_no_se_procesa(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from crm import view_chat_agente
        global_ = self.global_('g', modelo='gpt-4o-mini', proveedor=3)
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Prueba')
        peticion = RequestFactory().post('/', {'tipo': 'imagen', 'texto': 'Hola',
                                               'archivo': SimpleUploadedFile('a.jpg', b'x', 'image/jpeg')})
        peticion.user = self.comun
        manejar = ia_disponible.con_canal(view_chat_agente._handle_media)
        with mock.patch.object(AgentesIA, 'apikey_activa', return_value=global_), \
                mock.patch.object(ia_disponible, 'reservar_canal', return_value=('Sin IA de prueba', None)), \
                mock.patch.object(view_chat_agente, '_analizar_imagen') as analizar:
            datos = json.loads(manejar(peticion, agente, 'sid').content)
        self.assertEqual((datos['error'], datos['message']), (True, 'Sin IA de prueba'))
        analizar.assert_not_called()
        reserva = {'abierta': True, 'canal': ia_disponible.CANAL_PRUEBA, 'perfil_id': self.perfil.pk,
                   'reservado': 7000, 'llaves': {}}
        peticion = RequestFactory().post('/', {'tipo': 'imagen', 'archivo': SimpleUploadedFile('a.jpg', b'x', 'image/jpeg')})
        peticion.user = self.comun
        with mock.patch.object(AgentesIA, 'apikey_activa', return_value=global_), \
                mock.patch.object(claves_defecto, 'aprobada', return_value=True), \
                mock.patch.object(ia_disponible, 'reservar_canal', return_value=('', reserva)), \
                mock.patch.object(ia_disponible, 'ajustar_canal', wraps=ia_disponible.ajustar_canal) as ajustar, \
                mock.patch.object(view_chat_agente, '_analizar_imagen', side_effect=RuntimeError('caído')):
            datos = json.loads(manejar(peticion, agente, 'sid').content)
        self.assertTrue(datos['error'])
        self.assertEqual(ajustar.call_args_list, [mock.call(reserva, 0)])
        self.assertFalse(reserva['abierta'])

    def test_la_reserva_estimada_crece_con_el_contexto_y_la_salida(self):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Grande', cfg_max_output_tokens=8000)
        corta = ia_disponible.reserva_estimada(agente)
        self.assertGreater(corta, 8000)
        self.assertEqual(ia_disponible.reserva_estimada(agente, 'x' * 30000), corta + 10000)


class ConstructorTest(Base):
    """I1: con la clave de la consola, el tope de prueba vale aunque la clave general falte."""

    def test_tope_de_prueba_corta_con_la_clave_de_la_consola_y_sin_clave_general(self):
        from crm.constructor import generar
        consola = self.global_('consola')
        with mock.patch.object(generar, '_clave_de_la_consola', return_value=consola), self.por_aprobar('0'):
            clave, aviso = generar.clave_para(self.perfil)
        self.assertIsNone(clave)
        self.assertEqual(aviso, ia_disponible.TEXTO_PRUEBA)


class ComentariosTest(Base):
    """I2: la clasificación usa la clave de la plataforma solo con el permiso de la cuenta y le carga el consumo."""

    def _sesion(self, agente):
        from types import SimpleNamespace
        return SimpleNamespace(id=1, agente_ia=agente)

    def test_sin_agente_no_clasifica_y_por_aprobar_sin_ia_tampoco(self):
        from agents_ai.ai_actions import comentarios_social as cs
        global_ = self.global_('g')
        claves_defecto.guardar(claves_defecto.GENERAL, str(global_.pk))
        regla = mock.Mock(id=1, intencion='pide precio')
        with mock.patch.object(cs, 'invocar_json') as invocar:
            self.assertEqual(cs.clasificar_comentario('precio?', [regla], self._sesion(None), 'facebook'), (None, 0))
            agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Com')
            with self.por_aprobar('0'):
                self.assertEqual(cs.clasificar_comentario('precio?', [regla], self._sesion(agente), 'facebook'),
                                 (None, 0))
        invocar.assert_not_called()

    def test_con_permiso_clasifica_dentro_del_permiso_y_carga_a_la_cuenta(self):
        from agents_ai.ai_actions import comentarios_social as cs
        global_ = self.global_('g')
        claves_defecto.guardar(claves_defecto.GENERAL, str(global_.pk))
        cache.clear()
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Com')
        regla = mock.Mock(id=1, intencion='pide precio')

        def invocar(prompt, apikey_obj, **kwargs):
            autorizacion.exigir_clave(apikey_obj.descripcion, apikey_obj)
            self.assertEqual(kwargs['perfil'], self.perfil)
            return {'regla_id': 1, 'confianza': 0.9}, 10, 'm'
        with mock.patch.object(claves_defecto, 'aprobada', return_value=True), \
                mock.patch.object(cs, 'invocar_json', side_effect=invocar):
            self.assertEqual(cs.clasificar_comentario('precio?', [regla], self._sesion(agente), 'facebook'), (regla, 0.9))


class MenoresTest(Base):
    def test_el_cero_del_tope_de_prueba_dice_sin_ia_hasta_aprobar(self):
        from crm import view_centro_ia_claves as vista
        self.assertEqual(claves_defecto.texto_de_tope(claves_defecto.TOPE_PRUEBA, 0), 'sin IA hasta aprobar')
        self.assertEqual(claves_defecto.texto_de_tope(claves_defecto.TOPE, 0), 'sin tope')
        self.assertEqual(vista._texto(claves_defecto.TOPE_PRUEBA, '0'), 'sin IA hasta aprobar')
        self.assertIn('sin IA hasta que las apruebes', claves_defecto.ERROR_TOPE[claves_defecto.TOPE_PRUEBA])
        resumen = claves_defecto.simulacion(claves_defecto.TOPE_PRUEBA, '0', None)
        self.assertEqual(resumen['titulo'], 'El tope mensual de prueba: sin IA hasta aprobar')
        self.assertEqual(resumen['aviso_cero'], '')
        self.assertTrue(claves_defecto.simulacion(claves_defecto.TOPE_DIA_PRUEBA, '0', None)['aviso_cero'])

    def test_un_tope_mensual_propio_aprueba_la_cuenta_por_aprobar(self):
        from crm import view_centro_ia_precios as precios
        peticion = RequestFactory().post('/', {'tipo': 'cliente', 'periodo': 'mes', 'tope_tokens': '90000',
                                               'objetivo': str(self.perfil.pk)})
        peticion.user = self.admin
        with mock.patch.object(claves_defecto, 'aprobada', return_value=False):
            datos = json.loads(precios.guardar_tope(peticion).content)
        self.assertIn('queda aprobada', datos['message'])
        cache.clear()
        self.assertEqual(claves_defecto.nivel_guardado(self.perfil.pk), claves_defecto.COMPLETA)

    def test_fijar_corte_corrige_una_fila_vacia_o_inactiva(self):
        ParametroSistema.objects.filter(clave=claves_defecto.PARAMETRO_CORTE).update(valor='', status=False)
        cache.clear()
        self.assertIsNone(claves_defecto.fecha_corte())
        claves_defecto.fijar_corte(datetime(2026, 12, 1, 8, 0))
        self.assertIsNotNone(claves_defecto.fecha_corte())
        fila = ParametroSistema.objects.get(clave=claves_defecto.PARAMETRO_CORTE)
        self.assertEqual((fila.status, fila.editable), (True, False))
        claves_defecto.fijar_corte(datetime(2030, 1, 1))
        self.assertEqual(ParametroSistema.objects.get(clave=claves_defecto.PARAMETRO_CORTE).valor, fila.valor)
