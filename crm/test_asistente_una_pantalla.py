"""Lote 2 del Asistente IA, «el asistente en una pantalla» (`.ai/docs/propuesta_asistente_ia.md` §15):

- «Crear asistente»: la IA propone (o se completa a mano) y nada del asistente se guarda hasta «Crear».
- El editor: pestañas Personalidad y objetivo · Conocimiento (con las preguntas frecuentes) · Acciones · Canales y
  horario, con «Probar aquí» al lado; Prompt y Avanzado solo en el perfil Administrador.
- El perfil Normal no ve ni cambia el prompt, el modelo, la clave ni los parámetros (prueba de HTML y de guardado).

SQLite en memoria; la IA, el índice de conocimiento y el registro van simulados:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_asistente_una_pantalla
"""
import contextlib
import json
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402

from crm import funciones_asistente as fa  # noqa: E402
from seguridad import perfiles  # noqa: E402

LISTA = '/crm/entrenamiento/'
PROMPT_SECRETO = 'PROMPT-SECRETO {descripcion_agente} {question} {context}'
NEGOCIO = 'Óptica Mirada: vendemos lentes y armazones en Quito, de lunes a sábado de 9 a 18.'
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def cliente_http(usuario, perfil):
    cliente = Client()
    cliente.force_login(usuario)
    sesion = cliente.session
    sesion[perfiles.CLAVE_SESION] = perfil
    sesion.save()
    return cliente


class BorradorTest(SimpleTestCase):
    def test_normaliza_personalidad_textos_y_preguntas(self):
        borrador = fa.normalizar_borrador({
            'nombre': '  Sofía  ', 'personalidad_preset': 'inventada', 'objetivo': 'Vender\n lentes',
            'faqs': [{'pregunta': f'¿P{n}?', 'respuesta': f'R{n}'} for n in range(7)] + [{'pregunta': '', 'respuesta': 'x'}],
        })
        self.assertEqual((borrador['nombre'], borrador['personalidad_preset'], borrador['objetivo']),
                         ('Sofía', 'amable', 'Vender lentes'))
        self.assertEqual(len(borrador['faqs']), 5)

    def test_esto_es_lo_que_pasara(self):
        lineas = fa.que_pasara(fa.normalizar_borrador({'nombre': 'Sofía', 'personalidad_preset': 'vendedor',
                                                       'faqs': [{'pregunta': '¿Precio?', 'respuesta': 'Desde 20'}]}))
        self.assertIn('Se crea el asistente «Sofía» con la personalidad Vendedor.', lineas)
        self.assertTrue(any('1 pregunta frecuente quedan pendientes' in linea for linea in lineas))
        self.assertEqual(lineas[-1], 'No contesta en ninguna cuenta hasta que lo elijas en Canales y horario.')

    def test_a_mano_no_llama_a_la_ia(self):
        with mock.patch('crm.claves_defecto.clave_general_para_contenido') as clave:
            borrador, aviso = fa.borrador_asistente(SimpleNamespace(pk=1), 'Sofía', '', con_ia=False)
        clave.assert_not_called()
        self.assertEqual((borrador['nombre'], aviso), ('Sofía', ''))

    def test_sin_nombre_o_sin_negocio_para_la_ia_avisa(self):
        with self.assertRaises(fa.ErrorAsistente):
            fa.borrador_asistente(SimpleNamespace(pk=1), '', NEGOCIO)
        with self.assertRaises(fa.ErrorAsistente):
            fa.borrador_asistente(SimpleNamespace(pk=1), 'Sofía', 'corto')

    def test_con_la_ia_propone_y_sin_clave_sale_el_aviso(self):
        propuesta = {'nombre_bot': 'Sofi', 'personalidad_preset': 'vendedor', 'objetivo': 'Vender lentes',
                     'mensaje_bienvenida': 'Hola, soy Sofi', 'faqs': [{'pregunta': '¿Horario?', 'respuesta': '9 a 18'}]}
        perfil = SimpleNamespace(pk=1, nombre_empresa='Óptica Mirada')
        with mock.patch('crm.claves_defecto.clave_general_para_contenido', return_value=mock.Mock()), \
                mock.patch('crm.ia_disponible.autorizar', return_value=contextlib.nullcontext()), \
                mock.patch('agents_ai.ai_actions.base.invocar_json', return_value=(propuesta, 100, 'm')) as invocar:
            borrador, aviso = fa.borrador_asistente(perfil, 'Sofía', NEGOCIO)
        self.assertEqual(aviso, '')
        self.assertEqual((borrador['nombre_bot'], borrador['personalidad_preset'], borrador['faqs'][0]['respuesta']),
                         ('Sofi', 'vendedor', '9 a 18'))
        self.assertIn(NEGOCIO, invocar.call_args.args[0])
        with mock.patch('crm.claves_defecto.clave_general_para_contenido', return_value=None):
            borrador, aviso = fa.borrador_asistente(perfil, 'Sofía', NEGOCIO)
        self.assertEqual((aviso, borrador['faqs']), (fa.TEXTO_SIN_IA, []))

    def test_si_el_proveedor_falla_se_anota_y_avisa(self):
        from agents_ai.ai_actions.base import IAProveedorError
        clave = mock.Mock()
        with mock.patch('crm.claves_defecto.clave_general_para_contenido', return_value=clave), \
                mock.patch('crm.ia_disponible.autorizar', return_value=contextlib.nullcontext()), \
                mock.patch('agents_ai.ai_actions.base.invocar_json', side_effect=IAProveedorError('cuota')), \
                mock.patch('crm.topes_ia.registrar_error_de_clave') as registrar:
            _borrador, aviso = fa.borrador_asistente(SimpleNamespace(pk=1, nombre_empresa=''), 'Sofía', NEGOCIO)
        self.assertEqual(aviso, fa.TEXTO_IA_FALLO)
        registrar.assert_called_once()


class ConDatos(TestCase):
    def setUp(self):
        from autenticacion.models import Usuario
        from crm.models import AgentesIA, FaqAgente, PerfilNegocioIA
        from whatsapp.models import SesionWhatsApp
        cache.clear()
        self.addCleanup(cache.clear)
        self.jefe = Usuario.objects.create(username='jefe_l2', first_name='Jefe', is_superuser=True, is_staff=True)
        self.perfil = PerfilNegocioIA.objects.create(usuario=self.jefe, nombre_empresa='Óptica Mirada')
        self.agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Sofía', descripcion='Vender lentes',
                                               prompt_template=PROMPT_SECRETO, cfg_faiss_k=7)
        FaqAgente.objects.create(agente=self.agente, pregunta='¿Horario?', respuesta='9 a 18', estado='pendiente')
        SesionWhatsApp.objects.create(nombre='WA Ventas', usuario=self.jefe, session_id='l2-1', proveedor='baileys',
                                      modo_bot='ia', agente_ia=self.agente)
        SesionWhatsApp.objects.create(nombre='Meta Soporte', usuario=self.jefe, session_id='l2-2', proveedor='meta',
                                      modo_bot='tradicional', agente_ia=self.agente)
        self.normal = cliente_http(self.jefe, perfiles.CLIENTE)
        self.admin = cliente_http(self.jefe, perfiles.ADMINISTRATIVO)
        self.editor = f'{LISTA}?action=procedimiento&id={self.agente.pk}'

    def html(self, cliente, url):
        respuesta = cliente.get(url)
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        return respuesta.content.decode()

    def datos_del_formulario(self, **cambios):
        from django import forms as djforms
        from crm.forms import AgentesIAForm
        form = AgentesIAForm(instance=self.agente)
        datos = {'action': 'changeagente', 'pk': str(self.agente.pk)}
        for nombre, campo in form.fields.items():
            if nombre in ('apikey',) or nombre in fa.CAMPOS_AVANZADOS or nombre == 'descripcion':
                continue
            valor = form[nombre].value()
            if isinstance(campo, djforms.BooleanField):
                if valor:
                    datos[nombre] = 'on'
            elif valor is not None:
                datos[nombre] = valor
        return {**datos, **cambios}


class CrearAsistenteTest(ConDatos):
    def test_proponer_no_guarda_nada(self):
        from crm.models import AgentesIA, FaqAgente
        antes = (AgentesIA.objects.count(), FaqAgente.objects.count())
        respuesta = self.normal.post(LISTA, {'action': 'borrador_asistente', 'nombre': 'Rosa', 'negocio': NEGOCIO,
                                             'sin_ia': '1'}).json()
        self.assertTrue(respuesta['result'])
        self.assertEqual(respuesta['borrador']['nombre'], 'Rosa')
        self.assertEqual((AgentesIA.objects.count(), FaqAgente.objects.count()), antes)
        resumen = self.normal.post(LISTA, {'action': 'resumen_asistente',
                                           'borrador': json.dumps({'nombre': 'Rosa'})}).json()
        self.assertEqual(resumen['que_pasara'][0], 'Se crea el asistente «Rosa» con la personalidad Amable.')
        self.assertEqual((AgentesIA.objects.count(), FaqAgente.objects.count()), antes)

    def test_crear_guarda_el_asistente_y_sus_preguntas_pendientes(self):
        from crm.models import AgentesIA
        borrador = {'nombre': 'Rosa', 'nombre_bot': 'Rosi', 'personalidad_preset': 'formal', 'objetivo': 'Agendar citas',
                    'mensaje_bienvenida': 'Buenos días', 'negocio': NEGOCIO,
                    'faqs': [{'pregunta': '¿Dónde están?', 'respuesta': 'En Quito'}]}
        with mock.patch('crm.view_mientrenamiento.log'), \
                mock.patch('agents_ai.indexador_conocimiento.provisionar_e_indexar_inicial') as provisionar, \
                self.captureOnCommitCallbacks(execute=True):
            respuesta = self.normal.post(LISTA, {'action': 'crear_asistente', 'borrador': json.dumps(borrador)}).json()
        agente = AgentesIA.objects.get(nombre='Rosa')
        self.assertEqual(respuesta[0], {'error': False, 'to': f'{LISTA}?action=procedimiento&id={agente.pk}'})
        self.assertEqual((agente.nombre_bot, agente.personalidad_preset, agente.descripcion, agente.mensaje_bienvenida,
                          agente.contexto_estatico, agente.perfil_id),
                         ('Rosi', 'formal', 'Agendar citas', 'Buenos días', NEGOCIO, self.perfil.pk))
        self.assertEqual(list(agente.faqs.values_list('pregunta', 'estado')), [('¿Dónde están?', 'pendiente')])
        self.assertFalse(agente.sesionwhatsapp_set.exists())
        provisionar.assert_called_once_with(agente)

    def test_sin_nombre_no_crea(self):
        from crm.models import AgentesIA
        antes = AgentesIA.objects.count()
        respuesta = self.normal.post(LISTA, {'action': 'crear_asistente', 'borrador': json.dumps({})}).json()
        self.assertTrue(respuesta[0]['error'])
        self.assertEqual(AgentesIA.objects.count(), antes)

    def test_el_asistente_guiado_viejo_lleva_a_la_ventana(self):
        respuesta = self.normal.get('/crm/entrenamiento/wizard/')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, f'{LISTA}?crear=1'))
        html = self.html(self.normal, f'{LISTA}?crear=1')
        self.assertIn('id="modalCrearAsistente"', html)
        self.assertIn('data-abrir="1"', html)
        self.assertIn('Esto es lo que pasará', html)


class EditorEnUnaPantallaTest(ConDatos):
    def test_pestanas_canales_y_probar_aqui(self):
        html = self.html(self.normal, self.editor)
        for texto in ('Personalidad y objetivo', 'Conocimiento', 'Acciones', 'Canales y horario', 'Probar aquí',
                      'Preguntas frecuentes', 'Objetivo del asistente', 'WA Ventas', 'Meta Soporte',
                      'Atiende el menú del chat', 'id="iaProbar"', '/crm/entrenamiento/chat/'):
            self.assertIn(texto, html)
        self.assertNotIn('Prompt ★', html)

    def test_el_normal_no_ve_prompt_modelo_clave_ni_parametros(self):
        html = self.html(self.normal, self.editor)
        for prohibido in ('PROMPT-SECRETO', 'name="prompt_template"', 'agenteModeloLLM', 'name="apikey"',
                          'name="cfg_max_output_tokens"', 'name="cfg_faiss_k"', 'tokens LLM', 'id="at-auditor"'):
            self.assertNotIn(prohibido, html)

    def test_el_administrador_si_ve_prompt_y_avanzado(self):
        html = self.html(self.admin, self.editor)
        for texto in ('PROMPT-SECRETO', 'name="prompt_template"', 'name="cfg_faiss_k"', 'data-bs-target="#at-prompt"'):
            self.assertIn(texto, html)

    def test_guardar_desde_el_normal_conserva_prompt_y_parametros(self):
        with mock.patch('crm.view_mientrenamiento.log'):
            respuesta = self.normal.post(LISTA, self.datos_del_formulario(nombre='Sofía 2'))
        self.assertFalse(respuesta.json()[0]['error'], respuesta.content[:300])
        self.agente.refresh_from_db()
        self.assertEqual((self.agente.nombre, self.agente.prompt_template, self.agente.cfg_faiss_k,
                          self.agente.descripcion), ('Sofía 2', PROMPT_SECRETO, 7, 'Vender lentes'))
        with mock.patch('crm.view_mientrenamiento.log'):
            self.normal.post(LISTA, self.datos_del_formulario(descripcion='Agendar la prueba de vista'))
        self.agente.refresh_from_db()
        self.assertEqual(self.agente.descripcion, 'Agendar la prueba de vista')

    def test_el_normal_no_puede_pedir_el_prompt_al_servidor(self):
        respuesta = self.normal.post(LISTA, {'action': 'preview_prompt', 'id': self.agente.pk})
        self.assertEqual(respuesta.status_code, 403)

    def test_la_lista_del_normal_solo_ofrece_lo_que_entiende(self):
        html = self.html(self.normal, LISTA)
        self.assertNotIn('onclick="verContexto(', html)
        self.assertIn('onclick="duplicarAgente(', html)
        self.assertIn('onclick="verContexto(', self.html(self.admin, LISTA))

    def test_probar_aqui_lee_el_historial_de_la_prueba(self):
        from core.funciones import get_encrypt
        _ok, enc = get_encrypt(self.agente.pk)
        respuesta = self.normal.get(f'/crm/entrenamiento/chat/{enc}/?action=historial')
        self.assertEqual(respuesta.json(), {'result': True, 'mensajes': []})
