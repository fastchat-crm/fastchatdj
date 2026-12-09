"""Aislamiento entre clientes en Asistente IA y Ajustes (lote aislamiento_clientes, 9-dic-2026). Dos clientes, A y B,
y un Administrador de la plataforma (grupo Administrador). Regla del dueño: el cliente no ve claves de IA, modelos,
costos ni consumo, y no toca los catálogos de la plataforma. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_aislamiento_clientes

- Perfil de empresa: industrias y actividades económicas (catálogos de la plataforma) solo las agrega el Administrador.
- Flujos de chatbot: el selector de grupos de agenda solo trae los de su organización.
- Agentes de IA: las acciones de claves, modelos y consumo responden 403 al cliente; borrar una acción de cierre de
  otro cliente es «no encontrado»; las alertas de consumo solo listan y aceptan personas de su equipo.
- Probar agente (`/crm/entrenamiento/chat/<id>/`): pide el permiso de Agentes de IA y al cliente no le muestra tokens,
  costo, modelo ni proveedor.
- Crear agente (rápido): el cliente no ve ni elige claves y el agente se crea sin clave propia (IA de la plataforma).
- Conocimiento: el error del proveedor de IA no le llega al cliente.
"""
import json
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

PERFIL = '/crm/perfil_empresa/'
ENTRENAMIENTO = '/crm/entrenamiento/'
WIZARD = '/crm/entrenamiento/wizard/'
FLUJOS = '/crm/departamentos_chatbots/'
RAG = '/crm/rag/'
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def dar_rol(usuario, nombre, *urls):
    from django.contrib.auth.models import Group
    from seguridad.models import GroupModulo, Modulo
    grupo, _ = Group.objects.get_or_create(name=nombre)
    rol, _ = GroupModulo.objects.get_or_create(group=grupo)
    for url in urls:
        rol.modulos.add(Modulo.objects.get_or_create(url=url, defaults={'nombre': url})[0])
    usuario.groups.add(grupo)


class DosClientes(TestCase):
    URLS = (PERFIL, ENTRENAMIENTO, WIZARD, FLUJOS, RAG)

    def setUp(self):
        from autenticacion.models import Usuario
        from crm.models import PerfilNegocioIA
        from whatsapp.models import SesionWhatsApp
        cache.clear()
        self.addCleanup(cache.clear)
        self.a = Usuario.objects.create(username='cliente_a', is_staff=True, first_name='Ana', email='ana@a.ec')
        self.b = Usuario.objects.create(username='cliente_b', is_staff=True, first_name='Beto', email='beto@b.ec')
        self.admin = Usuario.objects.create(username='admin_plataforma', is_staff=True, first_name='Admin')
        dar_rol(self.a, 'Cliente', *self.URLS)
        dar_rol(self.b, 'Cliente', *self.URLS)
        dar_rol(self.admin, 'Administrador', *self.URLS)
        self.sesion_a = SesionWhatsApp.objects.create(nombre='Cuenta A', usuario=self.a, session_id='ses-a')
        self.sesion_b = SesionWhatsApp.objects.create(nombre='Cuenta B', usuario=self.b, session_id='ses-b')
        self.perfil_a = PerfilNegocioIA.objects.create(usuario=self.a)
        self.perfil_b = PerfilNegocioIA.objects.create(usuario=self.b)
        self.cliente = Client()
        self.cliente.force_login(self.a)

    def como(self, usuario):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente

    def json_de(self, respuesta, estado=200):
        self.assertEqual(respuesta.status_code, estado, respuesta.content[:300])
        return json.loads(respuesta.content)


class CatalogosDelPerfilTest(DosClientes):
    def test_el_cliente_no_agrega_industrias_ni_actividades(self):
        from crm.models import ActividadEconomica, Industria
        for accion in ('add_new_industria', 'add_new_actividad'):
            respuesta = self.json_de(self.cliente.post(PERFIL, {'action': accion, 'nombre': 'Catálogo de A'}))
            self.assertTrue(respuesta[0]['error'], accion)
            self.assertIn('catálogos de la plataforma', respuesta[0]['message'])
            formulario = self.json_de(self.cliente.get(PERFIL, {'action': accion}), 403)
            self.assertFalse(formulario['result'])
        self.assertFalse(Industria.objects.filter(nombre='Catálogo de A').exists())
        self.assertFalse(ActividadEconomica.objects.filter(nombre='Catálogo de A').exists())

    def test_el_administrador_si_puede(self):
        from crm.models import Industria
        respuesta = self.json_de(self.como(self.admin).post(PERFIL, {'action': 'add_new_industria',
                                                                      'nombre': 'Industria nueva'}))
        self.assertFalse(respuesta[0]['error'], respuesta)
        self.assertTrue(Industria.objects.filter(nombre='Industria nueva').exists())


class FlujosGruposAgendaTest(DosClientes):
    def test_selector_de_grupos_de_agenda_solo_de_su_organizacion(self):
        from agenda.models import GrupoAgenda
        GrupoAgenda.objects.create(nombre='Agenda de A', usuario_creacion=self.a)
        GrupoAgenda.objects.create(nombre='Agenda de B', usuario_creacion=self.b)
        respuesta = self.cliente.get(FLUJOS, {'action': 'add', 'full': '1'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([g.nombre for g in respuesta.context['grupos_agenda']], ['Agenda de A'])
        self.assertNotContains(respuesta, 'Agenda de B')


class AgentesSinIaDeInfraestructuraTest(DosClientes):
    POST_INFRA = ('listar_modelos', 'guardar_modelo_key', 'addapikey', 'changeapikey', 'deleteapikey', 'testapikey',
                  'testapikey_masivo', 'reactivarapikey', 'limpiar_error_apikey', 'alerta_consumo_save',
                  'optimizar_defaults_agentes')
    GET_INFRA = ('addapikey', 'changeapikey', 'consumo_apikey', 'consumo_detalle', 'alerta_consumo_get',
                 'preview_optimizar_agentes', 'uso_webservice')

    def test_acciones_de_claves_modelos_y_consumo_responden_403_al_cliente(self):
        from crm.models import AgentesIA, ApiKeyIA
        antes = (ApiKeyIA.objects.count(), list(AgentesIA.objects.values()))
        for accion in self.POST_INFRA:
            respuesta = self.json_de(self.cliente.post(ENTRENAMIENTO, {'action': accion, 'id': 1, 'pk': 1,
                                                                        'proveedor': 3, 'api_key': 'sk-x'}), 403)
            self.assertEqual(respuesta['message'], 'Las claves, los modelos y el consumo de IA los administra la '
                                                   'plataforma.', accion)
        for accion in self.GET_INFRA:
            respuesta = self.json_de(self.cliente.get(ENTRENAMIENTO, {'action': accion, 'id': 1}), 403)
            self.assertFalse(respuesta['result'], accion)
        self.assertEqual((ApiKeyIA.objects.count(), list(AgentesIA.objects.values())), antes)

    def test_el_administrador_sigue_teniendo_las_acciones(self):
        with mock.patch('agents_ai.providers.listar_modelos_disponibles', return_value=[('m1', 'Modelo 1')]):
            respuesta = self.json_de(self.como(self.admin).post(ENTRENAMIENTO, {'action': 'listar_modelos',
                                                                                 'proveedor': 3, 'api_key': 'k'}))
        self.assertEqual(respuesta['modelos'], [{'value': 'm1', 'label': 'Modelo 1'}])

    def test_borrar_la_accion_de_cierre_de_otro_cliente_no_la_borra(self):
        from crm.models import AccionFinConversacion, AgentesIA, ReglaFinConversacion
        agente_b = AgentesIA.objects.create(perfil=self.perfil_b, nombre='Agente B', descripcion='B')
        accion_b = AccionFinConversacion.objects.create(regla=ReglaFinConversacion.objects.create(agente=agente_b),
                                                        tipo='ninguna')
        respuesta = self.json_de(self.cliente.post(ENTRENAMIENTO, {'action': 'agente_regla_fin_accion_delete',
                                                                    'accion_id': accion_b.pk}))
        self.assertTrue(respuesta[0]['error'] if isinstance(respuesta, list) else respuesta['error'])
        self.assertTrue(AccionFinConversacion.objects.filter(pk=accion_b.pk).exists())

    def test_borrar_su_propia_accion_de_cierre_funciona(self):
        from crm.models import AccionFinConversacion, AgentesIA, ReglaFinConversacion
        agente_a = AgentesIA.objects.create(perfil=self.perfil_a, nombre='Agente A', descripcion='A')
        accion_a = AccionFinConversacion.objects.create(regla=ReglaFinConversacion.objects.create(agente=agente_a),
                                                        tipo='ninguna')
        respuesta = self.json_de(self.cliente.post(ENTRENAMIENTO, {'action': 'agente_regla_fin_accion_delete',
                                                                    'accion_id': accion_a.pk}))
        self.assertEqual(respuesta, {'error': False})
        self.assertFalse(AccionFinConversacion.objects.filter(pk=accion_a.pk).exists())

    def test_la_pantalla_no_lista_personas_de_otros_clientes(self):
        respuesta = self.cliente.get(ENTRENAMIENTO)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(list(respuesta.context['usuarios_sistema']), [self.a])
        self.assertNotContains(respuesta, 'beto@b.ec')

    def test_alertas_de_consumo_solo_aceptan_a_su_equipo(self):
        from crm.models import AlertaConsumoIA, ApiKeyIA
        from crm.models import PerfilNegocioIA
        perfil_admin = PerfilNegocioIA.objects.create(usuario=self.admin)
        clave = ApiKeyIA.objects.create(perfil=perfil_admin, alias='Clave admin', proveedor=3, estado=True)
        respuesta = self.json_de(self.como(self.admin).post(ENTRENAMIENTO, {
            'action': 'alerta_consumo_save', 'id': clave.pk, 'umbral_diario': 10, 'umbral_mensual': 100,
            'notificar_a': json.dumps([self.admin.pk, self.b.pk])}))
        self.assertEqual(respuesta, {'error': False})
        self.assertEqual(list(AlertaConsumoIA.objects.get(apikey=clave).notificar_a.all()), [self.admin])

    def test_editar_agente_no_cambia_claves_ni_modelo_desde_el_cliente(self):
        from crm.view_mientrenamiento import _sin_selector_de_clave
        formulario = SimpleNamespace(fields={'apikey': object(), 'nombre': object()})
        _sin_selector_de_clave(formulario, SimpleNamespace(POST={'apikey': '7'}, user=self.a))
        self.assertNotIn('apikey', formulario.fields)
        formulario = SimpleNamespace(fields={'apikey': object()})
        _sin_selector_de_clave(formulario, SimpleNamespace(POST={'apikey': '7'}, user=self.admin))
        self.assertIn('apikey', formulario.fields)


class ProbarAgenteTest(DosClientes):
    def setUp(self):
        super().setUp()
        from core.funciones import get_encrypt
        from crm.models import AgentesIA
        self.agente_a = AgentesIA.objects.create(perfil=self.perfil_a, nombre='Agente A', descripcion='A')
        self.url_a = f'/crm/entrenamiento/chat/{get_encrypt(self.agente_a.id)[1]}/'

    def enviar(self, cliente):
        clave = SimpleNamespace(id=None, proveedor=3, descripcion='sk-prueba', modelo='modelo-secreto', base_url='',
                                alias='Clave')
        resultado = SimpleNamespace(respuesta='Hola, ¿en qué te ayudo?', tokens_total=10, tokens_entrada=6,
                                    tokens_salida=4, sin_datos=False, fin_detectado=False)
        consultor = mock.Mock(model_name='modelo-secreto', usar_weaviate=False)
        consultor.consultar.return_value = resultado
        with mock.patch('crm.models.AgentesIA.apikey_activa', return_value=clave), \
                mock.patch('crm.view_chat_agente.AgenteConsultor', return_value=consultor), \
                mock.patch('crm.ia_disponible.abrir_canal', return_value=(None, None)), \
                mock.patch('crm.ia_disponible.ajustar_canal'):
            return self.json_de(cliente.post(self.url_a, {'action': 'send', 'mensaje': 'Hola'}))

    def test_sin_el_permiso_de_agentes_no_abre_ni_su_propio_agente(self):
        from autenticacion.models import Usuario
        from core.funciones import get_encrypt
        from crm.models import AgentesIA, PerfilNegocioIA
        sin_rol = Usuario.objects.create(username='sin_rol', is_staff=True)
        agente = AgentesIA.objects.create(perfil=PerfilNegocioIA.objects.create(usuario=sin_rol), nombre='Propio',
                                          descripcion='X')
        respuesta = self.como(sin_rol).get(f'/crm/entrenamiento/chat/{get_encrypt(agente.id)[1]}/')
        self.assertNotEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'Propio', status_code=respuesta.status_code)

    def test_el_cliente_no_ve_tokens_costo_ni_modelo(self):
        respuesta = self.enviar(self.cliente)
        self.assertEqual(respuesta['respuesta'], 'Hola, ¿en qué te ayudo?')
        self.assertIsNone(respuesta['consumo'])
        self.assertIsNone(respuesta['traza'])
        self.assertNotIn('modelo-secreto', json.dumps(respuesta))
        pagina = self.cliente.get(self.url_a)
        self.assertEqual(pagina.status_code, 200)
        self.assertNotContains(pagina, 'tokContador" id')
        self.assertNotContains(pagina, 'id="tokContador"')

    def test_el_administrador_si_ve_la_traza(self):
        from core.funciones import get_encrypt
        from crm.models import AgentesIA, PerfilNegocioIA
        perfil = PerfilNegocioIA.objects.create(usuario=self.admin)
        agente = AgentesIA.objects.create(perfil=perfil, nombre='Agente admin', descripcion='X')
        self.url_a = f'/crm/entrenamiento/chat/{get_encrypt(agente.id)[1]}/'
        respuesta = self.enviar(self.como(self.admin))
        self.assertEqual(respuesta['traza']['modelo'], 'modelo-secreto')
        self.assertEqual(respuesta['consumo']['mensaje']['tokens_total'], 10)

    def test_agente_de_otro_cliente_no_abre(self):
        respuesta = self.como(self.b).get(self.url_a)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], '/crm/entrenamiento/')


class CrearAgenteRapidoTest(DosClientes):
    def test_el_cliente_crea_el_agente_sin_ver_ni_elegir_claves(self):
        from crm.models import AgentesIA, ApiKeyIA
        clave_a = ApiKeyIA.objects.create(perfil=self.perfil_a, alias='Clave propia de A', proveedor=3, estado=True)
        pagina = self.cliente.get(WIZARD)
        self.assertEqual(pagina.status_code, 200)
        self.assertEqual(pagina.context['apikeys'], [])
        self.assertNotContains(pagina, 'Clave propia de A')
        self.assertNotContains(pagina, 'name="apikey_id"')
        with mock.patch('agents_ai.indexador_conocimiento.provisionar_e_indexar_inicial'):
            respuesta = self.json_de(self.cliente.post(WIZARD, {'nombre': 'Vendedor', 'personalidad_preset': 'amable',
                                                                'contexto_negocio': 'Vendemos café',
                                                                'apikey_id': clave_a.pk}))
        self.assertTrue(respuesta['result'])
        agente = AgentesIA.objects.get(pk=respuesta['agente_id'])
        self.assertEqual(agente.perfil, self.perfil_a)
        self.assertEqual(list(agente.apikey.all()), [])

    def test_el_administrador_puede_elegir_su_clave(self):
        from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA
        perfil = PerfilNegocioIA.objects.create(usuario=self.admin)
        clave = ApiKeyIA.objects.create(perfil=perfil, alias='Clave admin', proveedor=3, estado=True)
        admin = self.como(self.admin)
        self.assertContains(admin.get(WIZARD), 'Clave admin')
        with mock.patch('agents_ai.indexador_conocimiento.provisionar_e_indexar_inicial'):
            respuesta = self.json_de(admin.post(WIZARD, {'nombre': 'Soporte', 'personalidad_preset': 'amable',
                                                         'apikey_id': clave.pk}))
        self.assertEqual(list(AgentesIA.objects.get(pk=respuesta['agente_id']).apikey.all()), [clave])


class ConocimientoSinErroresDelProveedorTest(DosClientes):
    def test_el_error_del_proveedor_no_le_llega_al_cliente(self):
        from crm.models import RagColeccion
        coleccion = RagColeccion.objects.create(perfil=self.perfil_a, nombre='Catálogo')
        fallo = {'error': True, 'message': 'Error generando embeddings: 401 clave sk-abc123 modelo text-embedding-3',
                 'indexadas': 0, 'fallidas': 1, 'total_chunks': 0}
        with mock.patch('agents_ai.rag.colecciones.indexar_coleccion', return_value=fallo):
            cliente = self.json_de(self.cliente.post(RAG, {'action': 'indexar', 'id': coleccion.pk}))
        self.assertTrue(cliente['error'])
        self.assertNotIn('sk-abc123', cliente['message'])
        self.assertIn('administrador de la plataforma', cliente['message'])

    def test_coleccion_de_otro_cliente_no_se_indexa(self):
        from crm.models import RagColeccion
        coleccion_b = RagColeccion.objects.create(perfil=self.perfil_b, nombre='Catálogo B')
        with mock.patch('agents_ai.rag.colecciones.indexar_coleccion') as indexar:
            respuesta = self.json_de(self.cliente.post(RAG, {'action': 'indexar', 'id': coleccion_b.pk}))
        indexar.assert_not_called()
        self.assertTrue(respuesta['error'])


class PruebasDeAgenteSinIaDeInfraestructuraTest(DosClientes):
    """Revisión M1 (lote 1 v2): simular prompt, auditoría, token del servicio web y generar agente con IA."""

    def setUp(self):
        super().setUp()
        from crm.models import AgentesIA
        self.agente_a = AgentesIA.objects.create(perfil=self.perfil_a, nombre='Agente A', descripcion='A')
        self.clave = SimpleNamespace(id=None, proveedor=3, descripcion='sk-prueba', modelo='modelo-secreto',
                                     base_url='', alias='Clave')

    def simular(self, cliente, falla=False):
        consultor = mock.Mock(model_name='modelo-secreto', _faq_ids_usadas=[])
        consultor._construir_contexto.return_value = ('contexto', False)
        consultor._formatear_prompt.return_value = 'prompt final'
        efecto = Exception('401 clave sk-abc123 modelo-secreto') if falla else None
        with mock.patch('crm.models.AgentesIA.apikey_activa', return_value=self.clave), \
                mock.patch('agents_ai.agente_consultor.AgenteConsultor', return_value=consultor, side_effect=efecto):
            return self.json_de(cliente.get(ENTRENAMIENTO, {'action': 'simular_prompt', 'id': self.agente_a.pk,
                                                            'pregunta': 'precio'}))

    def test_simular_prompt_sin_modelo_ni_error_crudo_para_el_cliente(self):
        respuesta = self.simular(self.cliente)
        self.assertTrue(respuesta['result'])
        self.assertEqual((respuesta['modelo'], respuesta['provider']), ('', ''))
        self.assertEqual(respuesta['prompt_real'], 'prompt final')
        error = self.simular(self.cliente, falla=True)
        self.assertFalse(error['result'])
        self.assertNotIn('sk-abc123', error['message'])
        self.assertIn('administrador de la plataforma', error['message'])

    def test_simular_prompt_el_administrador_ve_el_modelo(self):
        from crm.models import AgentesIA, PerfilNegocioIA
        self.agente_a = AgentesIA.objects.create(perfil=PerfilNegocioIA.objects.create(usuario=self.admin),
                                                 nombre='Agente admin', descripcion='X')
        respuesta = self.simular(self.como(self.admin))
        self.assertEqual(respuesta['modelo'], 'modelo-secreto')

    def test_auditoria_sin_tokens_ni_modelo_para_el_cliente(self):
        from crm.models import AuditoriaAgenteIA
        auditoria = AuditoriaAgenteIA.objects.create(agente=self.agente_a, estado='generado',
                                                     modelo_usado='modelo-secreto', tokens_usados=321)
        historial = self.json_de(self.cliente.get(ENTRENAMIENTO, {'action': 'auditoria_historial',
                                                                  'id': self.agente_a.pk}))
        self.assertEqual((historial['historial'][0]['modelo'], historial['historial'][0]['tokens']), ('', 0))
        detalle = self.json_de(self.cliente.get(ENTRENAMIENTO, {'action': 'auditoria_detalle', 'id': auditoria.pk}))
        self.assertEqual((detalle['modelo'], detalle['tokens']), ('', 0))
        self.assertNotIn('modelo-secreto', json.dumps(historial) + json.dumps(detalle))

    def test_token_del_servicio_web_y_generar_agente_son_de_la_plataforma(self):
        for accion in ('regenerar_ws_token', 'generar_agente_ia'):
            respuesta = self.json_de(self.cliente.post(ENTRENAMIENTO, {'action': accion, 'id': 1,
                                                                        'descripcion': 'x' * 20}), 403)
            self.assertFalse(respuesta['result'], accion)
            self.assertNotIn('token', respuesta)
        respuesta = self.json_de(self.cliente.post(ENTRENAMIENTO, {'action': 'generar_agente_ia', 'id': 1}), 403)
        self.assertIn('Crear agente (rápido)', respuesta['message'])

    def test_ayudantes_de_la_respuesta(self):
        from crm.view_mientrenamiento import MENSAJE_ERROR_IA, _error_ia, _sin_ia_para
        cliente, admin = SimpleNamespace(user=self.a), SimpleNamespace(user=self.admin)
        datos = {'respuesta': 'Listo', 'tokens_total': 77, 'tokens': 5, 'modelo': 'modelo-secreto', 'traza': []}
        self.assertEqual(_sin_ia_para(cliente, dict(datos)),
                         {'respuesta': 'Listo', 'tokens_total': 0, 'tokens': 0, 'modelo': '', 'traza': []})
        self.assertEqual(_sin_ia_para(admin, dict(datos)), datos)
        self.assertEqual(_error_ia(cliente, 'Fallo: sk-abc123'), MENSAJE_ERROR_IA)
        self.assertEqual(_error_ia(admin, 'Fallo: sk-abc123'), 'Fallo: sk-abc123')


class AlertasSinMiembroCompartidoTest(DosClientes):
    def test_un_miembro_compartido_con_otro_dueno_no_sale_en_las_alertas(self):
        from autenticacion.models import Usuario
        from crm.view_mientrenamiento import _equipo_para_alertas
        from whatsapp.models import PerfilSesionWhatsApp
        asesor = Usuario.objects.create(username='asesor_a', is_staff=True)
        compartido = Usuario.objects.create(username='cm_compartido', is_staff=True)
        PerfilSesionWhatsApp.objects.create(sesion=self.sesion_a, usuario=asesor, rol='asesor')
        for sesion in (self.sesion_a, self.sesion_b):
            PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=compartido, rol='asesor')
        self.assertEqual(set(_equipo_para_alertas(self.a)), {self.a, asesor})
        self.assertEqual(set(_equipo_para_alertas(self.b)), {self.b})
