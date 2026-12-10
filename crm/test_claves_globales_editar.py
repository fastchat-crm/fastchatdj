"""«Probar» y «Editar» de las claves de la plataforma (Configurar IA › Claves y proveedores): solo el administrador de la
plataforma opera sobre una clave global; un cliente no la ve, no la prueba ni la edita, ni tampoco la de otro perfil.
El secreto nunca se muestra y vacío conserva el actual. Base SQLite en memoria; las claves son falsas y el proveedor se
simula:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_claves_globales_editar
"""
import json
import os
import re
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import claves_defecto, view_centro_ia, view_centro_ia_claves, view_mientrenamiento  # noqa: E402
from crm.models import ApiKeyIA, PerfilNegocioIA  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402

_entorno = {}
SECRETO = 'sk-PRUEBA-FALSA-GLOBAL-NO-REAL-0000-wxyz'
SECRETO_IMAGEN = 'sk-PRUEBA-FALSA-IMAGEN-NO-REAL-9999-qrst'
SECRETO_OTRO = 'sk-PRUEBA-FALSA-OTRO-PERFIL-5555-mnop'
CONTRASENA = 'contrasena-falsa-123456'
NO_ENCONTRADA = 'No se encontró la API key.'
OK = {'ok': True, 'status': 'ok', 'message': 'Conectividad OK (12 ms).'}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def crear_usuario(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('jefe_cge', is_superuser=True, is_staff=True)
        cls.cliente = crear_usuario('cliente_cge', is_staff=True)
        cls.otro = crear_usuario('otro_cge', is_staff=True)
        cls.perfil_admin = PerfilNegocioIA.objects.create(usuario=cls.admin, nombre_empresa='Plataforma')
        cls.perfil_cliente = PerfilNegocioIA.objects.create(usuario=cls.cliente, nombre_empresa='Cliente Demo')
        cls.perfil_otro = PerfilNegocioIA.objects.create(usuario=cls.otro, nombre_empresa='Otro Cliente')

    def setUp(self):
        cache.clear()
        self.general = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO, alias='General',
                                               proveedor=9, modelo='MiniMax-M2', contrasena=CONTRASENA)
        self.respaldo = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-respaldo-1111',
                                                alias='Respaldo', proveedor=9, modelo='MiniMax-M2')
        self.imagen = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO_IMAGEN,
                                              alias='Imágenes', proveedor=9, modelo='image-01')
        self.ajena = ApiKeyIA.objects.create(perfil=self.perfil_otro, descripcion=SECRETO_OTRO, alias='Ajena',
                                             proveedor=3, modelo='gpt-4o-mini')
        claves_defecto.guardar(claves_defecto.GENERAL, str(self.general.pk))
        claves_defecto.guardar(claves_defecto.IMAGENES, str(self.imagen.pk))
        cache.clear()

    def accion(self, usuario, datos):
        peticion = RequestFactory().post('/crm/centro-ia/claves/', datos)
        peticion.user, peticion.session, peticion._messages = usuario, {}, mock.MagicMock()
        perfil = PerfilNegocioIA.objects.get(usuario=usuario)
        with mock.patch.object(view_centro_ia, 'log'):
            respuesta = view_centro_ia._procesar_accion(peticion, perfil)
        return json.loads(respuesta.content)

    def datos_edicion(self, clave, **cambios):
        datos = {'action': 'guardar_key', 'pk': str(clave.pk), 'alias': clave.alias or '', 'proveedor': str(clave.proveedor),
                 'modelo': clave.modelo, 'descripcion': '', 'base_url': '', 'usuario': '', 'contrasena': '',
                 'estado': 'on', 'tope_tokens': '', 'tope_periodo': 'mes', 'clave_respaldo': ''}
        datos.update(cambios)
        return datos


class IdorTest(Base):
    def test_un_cliente_no_obtiene_la_ficha_de_una_global_ni_de_otro_perfil(self):
        for clave in (self.general, self.imagen, self.ajena):
            r = self.accion(self.cliente, {'action': 'form_key', 'pk': str(clave.pk)})
            self.assertEqual(r['pk'], '', clave.alias)
            self.assertIn('<input type="hidden" id="ciaKeyPk" value="">', r['html'])
            for texto in (SECRETO, SECRETO_IMAGEN, SECRETO_OTRO, CONTRASENA, f'value="{clave.alias}"'):
                self.assertNotIn(texto, r['html'])

    def test_un_cliente_no_prueba_una_global_ni_la_de_otro_perfil(self):
        with mock.patch.object(view_mientrenamiento, '_probar_apikey_simple', return_value=OK) as probar:
            for clave in (self.general, self.imagen, self.ajena):
                r = self.accion(self.cliente, {'action': 'probar_key', 'pk': str(clave.pk)})
                self.assertEqual((r['error'], r['message']), (True, NO_ENCONTRADA), clave.alias)
        probar.assert_not_called()

    def test_un_cliente_no_edita_una_global_ni_la_de_otro_perfil(self):
        for clave in (self.general, self.ajena):
            antes = ApiKeyIA.objects.filter(perfil=self.perfil_cliente).count()
            self.accion(self.cliente, self.datos_edicion(clave, alias='Robada', descripcion='sk-falsa-intrusa-0000'))
            clave.refresh_from_db()
            self.assertNotEqual(clave.alias, 'Robada')
            self.assertIn(clave.descripcion, (SECRETO, SECRETO_OTRO))
            self.assertEqual(clave.perfil_id, None if clave.es_global else self.perfil_otro.pk)
            self.assertLessEqual(ApiKeyIA.objects.filter(perfil=self.perfil_cliente).count(), antes + 1)
        self.assertFalse(ApiKeyIA.objects.filter(alias='Robada', es_global=True).exists())
        self.assertFalse(ApiKeyIA.objects.filter(alias='Robada', perfil=self.perfil_otro).exists())

    def test_el_administrador_no_toca_la_clave_de_otro_perfil(self):
        r = self.accion(self.admin, {'action': 'form_key', 'pk': str(self.ajena.pk)})
        self.assertEqual(r['pk'], '')
        self.assertNotIn(SECRETO_OTRO, r['html'])
        with mock.patch.object(view_mientrenamiento, '_probar_apikey_simple', return_value=OK) as probar:
            r = self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.ajena.pk)})
        self.assertEqual(r['message'], NO_ENCONTRADA)
        probar.assert_not_called()

    def test_un_cliente_no_elimina_una_global_ni_la_de_otro_perfil(self):
        for clave in (self.general, self.respaldo, self.ajena):
            r = self.accion(self.cliente, {'action': 'eliminar_key', 'pk': str(clave.pk)})
            self.assertEqual(r['message'], NO_ENCONTRADA)
            clave.refresh_from_db()
            self.assertTrue(clave.status)

    def test_un_miembro_del_grupo_de_administracion_si_opera_las_globales(self):
        with mock.patch.object(view_centro_ia, 'es_administrador_plataforma', return_value=True):
            r = self.accion(self.cliente, {'action': 'form_key', 'pk': str(self.general.pk)})
        self.assertEqual(r['pk'], self.general.pk)


class AdministradorTest(Base):
    def test_la_ficha_de_una_global_muestra_la_clave_completa_y_no_la_contrasena(self):
        from django.contrib.admin.models import LogEntry
        r = self.accion(self.admin, {'action': 'form_key', 'pk': str(self.general.pk)})
        self.assertFalse(r['error'])
        self.assertEqual(r['pk'], self.general.pk)
        html = r['html']
        campo = re.search(r'<input[^>]*name="descripcion"[^>]*>', html).group(0)
        self.assertIn('type="text"', campo)
        self.assertIn(f'value="{SECRETO}"', campo)
        self.assertIn('data-cia-clave-copiar><i class="fa fa-copy me-1" aria-hidden="true"></i>Copiar</button>', html)
        self.assertNotIn('fa-eye', html)
        self.assertNotIn(CONTRASENA, html)
        self.assertIn('type="password" name="contrasena"', html)
        self.assertNotIn('Termina en', html)
        entrada = LogEntry.objects.filter(change_message__startswith='Vio la clave completa').latest('pk')
        self.assertIn(f'API key IA {self.general.pk} (termina en …wxyz)', entrada.change_message)
        self.assertNotIn(SECRETO, entrada.change_message)
        self.assertIn(f'<option value="{self.respaldo.pk}">Respaldo (#{self.respaldo.pk})</option>', html)
        self.assertNotIn('Ajena', html)

    def test_editar_una_global_con_el_secreto_vacio_lo_conserva(self):
        r = self.accion(self.admin, self.datos_edicion(self.general, alias='General nueva', modelo='MiniMax-M3',
                                                       tope_tokens='5000', tope_periodo='dia',
                                                       clave_respaldo=str(self.respaldo.pk)))
        self.assertFalse(r['error'], r)
        self.general.refresh_from_db()
        self.assertEqual((self.general.alias, self.general.modelo, self.general.tope_tokens, self.general.tope_periodo,
                          self.general.clave_respaldo_id),
                         ('General nueva', 'MiniMax-M3', 5000, 'dia', self.respaldo.pk))
        self.assertEqual((self.general.descripcion, self.general.contrasena), (SECRETO, CONTRASENA))
        self.assertEqual((self.general.perfil_id, self.general.es_global), (None, True))
        self.assertNotIn(SECRETO, json.dumps(r))

    def test_editar_una_global_con_un_secreto_nuevo_lo_reemplaza(self):
        nuevo = 'sk-PRUEBA-FALSA-NUEVA-NO-REAL-7777-abcd'
        r = self.accion(self.admin, self.datos_edicion(self.general, descripcion=nuevo))
        self.assertFalse(r['error'], r)
        self.general.refresh_from_db()
        self.assertEqual((self.general.descripcion, self.general.perfil_id, self.general.es_global), (nuevo, None, True))
        self.assertEqual(claves_defecto.ultimos(self.general), 'abcd')

    def test_la_de_uso_general_no_acepta_un_modelo_de_imagenes(self):
        r = self.accion(self.admin, self.datos_edicion(self.general, modelo='image-01'))
        self.assertTrue(r['error'])
        self.assertIn('modelo de imágenes', r['form'][0]['modelo'])
        self.general.refresh_from_db()
        self.assertEqual(self.general.modelo, 'MiniMax-M2')

    def test_otra_global_si_puede_pasar_a_imagenes(self):
        r = self.accion(self.admin, self.datos_edicion(self.respaldo, modelo='image-01'))
        self.assertFalse(r['error'], r)
        self.respaldo.refresh_from_db()
        self.assertEqual(self.respaldo.modelo, 'image-01')

    def test_el_respaldo_de_una_global_debe_ser_global(self):
        propia = ApiKeyIA.objects.create(perfil=self.perfil_admin, descripcion='sk-falsa-propia-admin-2222',
                                         proveedor=9, modelo='MiniMax-M2')
        r = self.accion(self.admin, self.datos_edicion(self.general, clave_respaldo=str(propia.pk)))
        self.assertTrue(r['error'])
        self.general.refresh_from_db()
        self.assertIsNone(self.general.clave_respaldo_id)

    def test_probar_una_global_funciona_y_no_funciona(self):
        fallo = {'ok': False, 'status': 'auth', 'clase': 'credencial', 'titulo': 'Clave rechazada por el proveedor',
                 'message': 'El proveedor rechazó la clave.', 'activo': False}
        for resultado in (OK, fallo):
            with mock.patch.object(view_mientrenamiento, '_probar_apikey_simple', return_value=resultado) as probar:
                r = self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.general.pk)})
            self.assertEqual(probar.call_args[0][0].pk, self.general.pk)
            self.assertEqual(r['error'], not resultado['ok'])
            self.assertEqual(r['message'], resultado['message'])
            self.assertEqual(r['titulo'], resultado.get('titulo', ''))


class EliminarGlobalTest(Base):
    def test_no_se_elimina_una_global_en_uso(self):
        from crm.models import AgentesIA
        ApiKeyIA.objects.filter(pk=self.respaldo.pk).update(clave_respaldo=None)
        otra = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-otra-global-3333',
                                       proveedor=9, modelo='MiniMax-M3', clave_respaldo=self.respaldo)
        agente = AgentesIA.objects.create(perfil=self.perfil_otro, nombre='Asistente')
        con_agente = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-con-agente-4444',
                                             proveedor=9, modelo='MiniMax-M3')
        agente.apikey.set([con_agente])
        casos = ((self.general, 'uso general'), (self.imagen, 'imágenes'), (self.respaldo, 'respaldo'),
                 (con_agente, 'asistentes'))
        for clave, motivo in casos:
            r = self.accion(self.admin, {'action': 'eliminar_key', 'pk': str(clave.pk)})
            self.assertTrue(r['error'], clave.alias)
            self.assertIn(motivo, r['message'])
            clave.refresh_from_db()
            self.assertTrue(clave.status)
        r = self.accion(self.admin, {'action': 'eliminar_key', 'pk': str(otra.pk)})
        self.assertFalse(r['error'], r)
        otra.refresh_from_db()
        self.assertFalse(otra.status)

    def test_si_no_se_puede_revisar_no_se_elimina(self):
        with mock.patch.object(claves_defecto, 'id_elegido', side_effect=RuntimeError('base caída')):
            r = self.accion(self.admin, {'action': 'eliminar_key', 'pk': str(self.respaldo.pk)})
        self.assertTrue(r['error'])
        self.respaldo.refresh_from_db()
        self.assertTrue(self.respaldo.status)


class EliminarGlobalEnUsoTest(Base):
    def test_no_se_elimina_la_clave_de_ia_del_sistema(self):
        from seguridad.models import Configuracion
        confi = Configuracion.objects.first() or Configuracion.objects.create()
        Configuracion.objects.filter(pk=confi.pk).update(token_ia=self.respaldo)
        ApiKeyIA.objects.filter(pk=self.general.pk).update(clave_respaldo=None)
        r = self.accion(self.admin, {'action': 'eliminar_key', 'pk': str(self.respaldo.pk)})
        self.assertTrue(r['error'])
        self.assertIn('clave de IA del sistema', r['message'])
        self.respaldo.refresh_from_db()
        self.assertTrue(self.respaldo.status)

    def test_no_se_elimina_una_clave_de_especialistas_de_equipos_de_marca(self):
        from crm.models import EquipoMarca, ExpertoMarca
        ApiKeyIA.objects.filter(pk=self.general.pk).update(clave_respaldo=None)
        sola = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-sola-no-real-0909', alias='Sola',
                                       proveedor=9, modelo='MiniMax-M3')
        equipo = EquipoMarca.objects.create(nombre='Equipo de prueba')
        for campo, clave in (('apikey', self.respaldo), ('apikey_refina', sola)):
            ExpertoMarca.objects.create(equipo=equipo, nombre=f'Especialista {campo}', rol=campo, **{campo: clave})
            r = self.accion(self.admin, {'action': 'eliminar_key', 'pk': str(clave.pk)})
            self.assertTrue(r['error'], campo)
            self.assertIn('Equipos de marca', r['message'])
            clave.refresh_from_db()
            self.assertTrue(clave.status)
        ExpertoMarca.objects.filter(apikey_refina=sola).update(status=False)
        r = self.accion(self.admin, {'action': 'eliminar_key', 'pk': str(sola.pk)})
        self.assertFalse(r['error'], r)

    def test_el_aviso_de_parametros_no_es_celeste(self):
        import os
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates', 'crm', 'centro_ia', 'index.html')
        with open(ruta, encoding='utf-8') as archivo:
            fuente = archivo.read()
        self.assertNotIn('alert-info', fuente)
        self.assertIn('<div class="alert alert-secondary small">', fuente)

    def test_en_celular_el_boton_de_menu_no_se_encoge_y_el_selector_queda_en_icono(self):
        import os
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, 'static', 'base_adicional.css'), encoding='utf-8') as archivo:
            css = archivo.read()
        self.assertIn('.topbar .topbar-custom > .topbar-item:first-child > li:first-child {\n    flex: 0 0 auto;\n}', css)
        compacto = css[css.index('@media (max-width: 1023.98px)'):]
        self.assertIn('.topbar .wa-sesion-label,\n    .topbar .wa-sesion-chevron {\n        display: none;', compacto)


class VideoNuncaRespondeChatTest(Base):
    def video(self, perfil=None, **extra):
        return ApiKeyIA.objects.create(perfil=perfil, es_global=perfil is None, descripcion='sk-falsa-video-chat-1010',
                                       alias='Video', proveedor=9, modelo='MiniMax-H3', **extra)

    def test_la_clave_mas_nueva_del_cliente_es_de_video(self):
        from crm.ia_config import resolver_key_default
        chat = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion='sk-falsa-chat-cliente-1111',
                                       proveedor=3, modelo='gpt-4o-mini')
        self.video(perfil=self.perfil_cliente)
        self.assertEqual(resolver_key_default(self.perfil_cliente.id), chat)

    def test_la_global_mas_nueva_es_de_video_y_no_hay_clave_general(self):
        from crm.ia_config import resolver_key_default
        claves_defecto.guardar(claves_defecto.GENERAL, '')
        cache.clear()
        video = self.video()
        elegida = resolver_key_default(None)
        self.assertIsNotNone(elegida)
        self.assertNotEqual(elegida, video)
        self.assertEqual(elegida, self.respaldo)
        self.assertNotEqual(claves_defecto.clave_por_defecto(claves_defecto.GENERAL), video)

    def test_la_rotacion_y_los_respaldos_saltan_las_claves_de_video(self):
        from crm import topes_ia
        from crm.models import AgentesIA
        video = self.video()
        chat = ApiKeyIA.objects.create(perfil=self.perfil_otro, descripcion='sk-falsa-chat-agente-1212', proveedor=3,
                                       modelo='gpt-4o-mini')
        ApiKeyIA.objects.filter(pk=chat.pk).update(clave_respaldo=video)
        chat.refresh_from_db()
        agente = AgentesIA.objects.create(perfil=self.perfil_otro, nombre='Rota')
        agente.apikey.set([chat, video])
        claves = topes_ia.claves_para(agente)
        self.assertIn(chat, claves)
        self.assertNotIn(video, claves)
        with mock.patch.object(topes_ia, '_usable', side_effect=lambda c, ahora: c.pk != chat.pk):
            self.assertIsNone(topes_ia.clave_disponible(chat))

    def test_el_respaldo_debe_ser_del_mismo_tipo(self):
        video = self.video()
        chat = ApiKeyIA(perfil=None, es_global=True, proveedor=9, modelo='MiniMax-M3', clave_respaldo=video)
        self.assertIn('servir para lo mismo', chat.problema_respaldo())
        otro_video = ApiKeyIA(perfil=None, es_global=True, proveedor=9, modelo='MiniMax-H3-Lite', clave_respaldo=self.imagen)
        self.assertIn('servir para lo mismo', otro_video.problema_respaldo())
        self.assertEqual(ApiKeyIA(perfil=None, es_global=True, proveedor=9, modelo='MiniMax-Hailuo',
                                  clave_respaldo=video).problema_respaldo(), '')
        ApiKeyIA.objects.filter(pk=self.respaldo.pk).update(clave_respaldo=None)
        ApiKeyIA.objects.filter(pk=self.general.pk).update(clave_respaldo=self.respaldo)
        self.assertIn('video no responde chats', self.respaldo.problema_como_respaldo('MiniMax-H3'))

    def test_un_cliente_no_elige_modelos_de_video(self):
        html = self.accion(self.cliente, {'action': 'form_key', 'pk': ''})['html']
        self.assertNotIn('MiniMax-H3', html)
        self.assertIn('<option value="MiniMax-M3">', html)
        r = self.accion(self.cliente, {'action': 'guardar_key', 'pk': '', 'alias': 'Video cliente', 'proveedor': '9',
                                       'modelo': 'MiniMax-H3', 'descripcion': 'sk-falsa-video-cliente-1313',
                                       'estado': 'on', 'tope_periodo': 'mes'})
        self.assertTrue(r['error'])
        self.assertFalse(ApiKeyIA.objects.filter(alias='Video cliente').exists())


class EquiposDeMarcaSinVideoTest(Base):
    def test_clave_para_salta_la_global_de_video_mas_nueva(self):
        from crm import equipos_marca_claves
        from crm.models import EquipoMarca, ExpertoMarca
        claves_defecto.guardar(claves_defecto.GENERAL, '')
        cache.clear()
        video = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-video-equipo-1414',
                                        proveedor=9, modelo='MiniMax-H3')
        experto = ExpertoMarca.objects.create(equipo=EquipoMarca.objects.create(nombre='Equipo'), nombre='Redactor',
                                              rol='redactor')
        elegida = equipos_marca_claves.clave_para(experto)
        self.assertIsNotNone(elegida)
        self.assertNotEqual(elegida, video)
        self.assertNotEqual(elegida, self.imagen)
        ExpertoMarca.objects.filter(pk=experto.pk).update(apikey=video, apikey_refina=video)
        experto.refresh_from_db()
        self.assertNotEqual(equipos_marca_claves.clave_para(experto), video)

    def test_modelo_para_no_toma_un_modelo_de_video(self):
        from types import SimpleNamespace
        from crm import equipos_marca_motor
        self.assertEqual(equipos_marca_motor.modelo_para(SimpleNamespace(modelo='MiniMax-H3'), self.general), 'MiniMax-M2')
        self.assertEqual(equipos_marca_motor.modelo_para(SimpleNamespace(modelo='MiniMax-M3'), self.general), 'MiniMax-M3')

    def test_el_agente_no_guarda_un_modelo_de_video(self):
        import os
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, 'crm', 'view_mientrenamiento.py'), encoding='utf-8') as archivo:
            fuente = archivo.read()
        self.assertNotIn('es_modelo_imagen(_modelo)', fuente)
        self.assertNotIn('not es_modelo_imagen(_mm)', fuente)
        self.assertEqual(fuente.count('no_responde_chat(_modelo)') + fuente.count('not no_responde_chat(_mm)'), 2)


class EncabezadoYModalTest(TestCase):
    def leer(self, *partes):
        import os
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, *partes), encoding='utf-8') as archivo:
            return archivo.read()

    def test_el_buscador_y_el_menu_no_se_pisan(self):
        css = self.leer('static', 'base_adicional.css')
        self.assertIn('.topbar .topbar-custom > .topbar-item:first-child {\n    min-width: 72px;\n}', css)
        self.assertNotIn('.topbar .app-search {\n        display: none;', css)
        self.assertIn('@media (min-width: 768px) and (max-width: 1199.98px) {\n    .topbar .app-search form .form-control,', css)

    def test_cerrar_estandar_interruptor_tactil_y_registrar_clave(self):
        css = self.leer('static', 'css', 'crm', 'centro_ia.css')
        self.assertNotIn('#ciaModalKey .btn-close', css)
        self.assertNotIn("stroke='%23d1d5db'", css)
        self.assertNotIn('387561', css)
        etiqueta = css[css.index('.cia-interruptor label {'):]
        self.assertIn('min-height: var(--fc-control-alto, 38px);', etiqueta[:etiqueta.index('}')])
        index = self.leer('crm', 'templates', 'crm', 'centro_ia', 'index.html')
        self.assertNotIn('Registrar key', index)


class DetalleDePruebaTest(Base):
    def test_la_prueba_devuelve_prompt_respuesta_tiempo_y_tokens(self):
        from types import SimpleNamespace
        llm = mock.Mock()
        llm.invoke.return_value = SimpleNamespace(content=' ok ', usage_metadata={'input_tokens': 12, 'output_tokens': 2})
        with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', return_value=llm):
            r = self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.general.pk)})
        self.assertFalse(r['error'], r)
        self.assertEqual((r['prompt'], r['respuesta'], r['tokens_entrada'], r['tokens_salida'], r['modelo']),
                         (view_mientrenamiento.PROMPT_PRUEBA, 'ok', 12, 2, 'MiniMax-M2'))
        self.assertIsInstance(r['ms'], int)
        self.assertFalse(r['es_imagen'])
        llm.invoke.assert_called_once_with(view_mientrenamiento.PROMPT_PRUEBA)

    def test_tokens_de_otros_formatos_y_respuestas_raras(self):
        from types import SimpleNamespace
        detalle = view_mientrenamiento._detalle_de_respuesta
        self.assertEqual(detalle(SimpleNamespace(content='ok', usage_metadata=None,
                                                 response_metadata={'token_usage': {'prompt_tokens': 9, 'completion_tokens': 1}})),
                         ('ok', 9, 1))
        self.assertEqual(detalle(mock.Mock()), ('', 0, 0))
        self.assertEqual(detalle(SimpleNamespace(content='x' * 900))[0], 'x' * view_mientrenamiento.LARGO_RESPUESTA_PRUEBA)

    def test_la_fallida_lleva_el_prompt_y_el_motivo(self):
        llm = mock.Mock()
        llm.invoke.side_effect = RuntimeError('fallo inventado')
        fallo = {'clase': 'credencial', 'status': 'auth', 'titulo': 'Clave rechazada por el proveedor',
                 'message': 'El proveedor rechazó la clave.', 'activo': False}
        with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', return_value=llm), \
                mock.patch.object(view_mientrenamiento, '_resultado_de_prueba_fallida', return_value=fallo):
            r = self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.general.pk)})
        self.assertTrue(r['error'])
        self.assertEqual((r['titulo'], r['prompt'], r['respuesta']),
                         ('Clave rechazada por el proveedor', view_mientrenamiento.PROMPT_PRUEBA, ''))

    def test_la_de_imagenes_dice_imagen_generada(self):
        with mock.patch('agents_ai.generacion_imagen.solicitar_imagen'), \
                mock.patch('agents_ai.generacion_imagen.registrar_consumo'):
            r = self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.imagen.pk)})
        self.assertFalse(r['error'], r)
        self.assertEqual((r['es_imagen'], r['respuesta'], r['aviso_costo'], r['prompt']),
                         (True, 'Imagen generada', True, view_mientrenamiento.PROMPT_PRUEBA_IMAGEN))


def _jpeg_inventado():
    import io
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (1024, 1024), (120, 80, 40)).save(salida, format='JPEG')
    return salida.getvalue()


class PruebaDeImagenTest(Base):
    def test_genera_la_imagen_y_devuelve_solo_una_miniatura(self):
        import base64
        import io
        from PIL import Image
        with mock.patch('agents_ai.generacion_imagen.solicitar_imagen', return_value=_jpeg_inventado()) as generar, \
                mock.patch('agents_ai.generacion_imagen.registrar_consumo'):
            r = self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.imagen.pk)})
        self.assertFalse(r['error'], r)
        self.assertEqual(generar.call_args[0][1], 'Una taza de café sobre una mesa de madera, foto de producto')
        self.assertTrue(r['miniatura'].startswith('data:image/jpeg;base64,'))
        with Image.open(io.BytesIO(base64.b64decode(r['miniatura'].split(',', 1)[1]))) as img:
            self.assertLessEqual(max(img.size), view_mientrenamiento.LADO_MINIATURA_PRUEBA)
        self.assertEqual((r['respuesta'], r['modelo'], r['es_imagen']), ('Imagen generada', 'image-01', True))

    def test_una_miniatura_ilegible_no_rompe_la_prueba(self):
        self.assertEqual(view_mientrenamiento._miniatura(b'no es una imagen'), '')

    def test_la_ventana_solo_acepta_una_miniatura_jpeg_y_sin_innerhtml(self):
        import os
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates', 'crm', 'centro_ia', 'index.html')
        with open(ruta, encoding='utf-8') as archivo:
            fuente = archivo.read()
        bloque = fuente[fuente.index('function ciaMostrarPrueba('):fuente.index("document.getElementById('ciaModalPrueba').addEventListener")]
        self.assertIn("r.miniatura.indexOf('data:image/jpeg;base64,') === 0", bloque)
        self.assertIn('imagen.src = r.miniatura;', bloque)
        self.assertNotIn('innerHTML', bloque)
        self.assertIn('Si el proveedor rechaza la credencial, la clave se apaga para todos los clientes que la usan.', fuente)


class VideoTest(Base):
    def setUp(self):
        super().setUp()
        self.video = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-video-no-real-8888',
                                             alias='Video', proveedor=9, modelo='MiniMax-H3')

    def test_solo_se_marca_una_clave_con_modelo_de_video(self):
        self.assertEqual(claves_defecto.problema(self.video, claves_defecto.VIDEO), '')
        self.assertIn('no genera video', claves_defecto.problema(self.respaldo, claves_defecto.VIDEO))
        self.assertIn('no genera video', claves_defecto.problema(self.imagen, claves_defecto.VIDEO))
        self.assertIn('es de video', claves_defecto.problema(self.video, claves_defecto.GENERAL))
        self.assertIn('no genera imágenes', claves_defecto.problema(self.video, claves_defecto.IMAGENES))
        for modelo in ('MiniMax-H3', 'MiniMax-H3-Lite', 'MiniMax-H3-Highspeed', 'MiniMax-Hailuo'):
            self.assertIn('video', claves_defecto.capacidades(modelo))
            self.assertNotIn('imagenes', claves_defecto.capacidades(modelo))

    def test_simular_y_confirmar_la_clave_de_video(self):
        sesion = {}
        peticion = RequestFactory().post('/crm/centro-ia/', {'cambio': 'video', 'valor': str(self.respaldo.pk)})
        peticion.user, peticion.session = self.admin, sesion
        r = json.loads(view_centro_ia_claves.simular_clave_defecto(peticion).content)
        self.assertIn('no genera video', r['message'])
        peticion = RequestFactory().post('/crm/centro-ia/', {'cambio': 'video', 'valor': str(self.video.pk)})
        peticion.user, peticion.session = self.admin, sesion
        r = json.loads(view_centro_ia_claves.simular_clave_defecto(peticion).content)
        self.assertFalse(r['error'], r)
        self.assertIn('ninguna función genera videos', r['html'])
        peticion = RequestFactory().post('/crm/centro-ia/', {'huella': r['huella']})
        peticion.user, peticion.session = self.admin, sesion
        with mock.patch.object(view_centro_ia_claves, 'log'):
            r = json.loads(view_centro_ia_claves.confirmar_clave_defecto(peticion).content)
        self.assertFalse(r['error'], r)
        cache.clear()
        self.assertEqual(claves_defecto.clave_por_defecto(claves_defecto.VIDEO), self.video)
        r = self.accion(self.admin, {'action': 'eliminar_key', 'pk': str(self.video.pk)})
        self.assertIn('la clave de video', r['message'])

    def test_un_cliente_no_marca_la_clave_de_video(self):
        peticion = RequestFactory().post('/crm/centro-ia/', {'cambio': 'video', 'valor': str(self.video.pk)})
        peticion.user, peticion.session = self.cliente, {}
        self.assertEqual(view_centro_ia_claves.simular_clave_defecto(peticion).status_code, 403)

    def test_probar_la_de_video_no_llama_al_proveedor(self):
        respuesta = mock.Mock(status_code=200)
        respuesta.json.return_value = {'base_resp': {'status_code': 0}, 'task_id': 'tarea-inventada'}
        redis_falso = mock.Mock(get=mock.Mock(return_value=None), set=mock.Mock(return_value=True))
        with mock.patch.object(view_mientrenamiento, '_probar_apikey_simple') as probar, \
                mock.patch.object(estado_compartido, '_conexion', return_value=redis_falso), \
                mock.patch('requests.request', return_value=respuesta):
            r = self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.video.pk)})
        probar.assert_not_called()
        self.assertEqual((r['error'], r['pendiente']), (False, True))

    def test_la_pantalla_muestra_video(self):
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        bloque = html[html.index('id="ciaFunciones"'):html.index('Claves de la plataforma')]
        self.assertIn('<strong>Video</strong>', bloque)
        self.assertIn(f'data-cambio="video" data-valor="{self.video.pk}"', bloque)
        self.assertNotIn(f'data-cambio="video" data-valor="{self.respaldo.pk}"', bloque)
        self.assertIn(f'data-cambio="video" data-valor="{self.video.pk}">Usar para video', html)
        self.assertNotIn(f'cia-probar" data-pk="{self.video.pk}"', html)
        self.assertIn(f'cia-probar-video" data-pk="{self.video.pk}"', html)
        self.assertNotIn('llega con la integración', html)
        claves_defecto.guardar(claves_defecto.VIDEO, str(self.video.pk))
        cache.clear()
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        self.assertIn('Predeterminada para video', html)
        self.assertIn('<i class="fa fa-film me-1"></i>Video</span>', html)


class ModeloFueraDeListaTest(Base):
    def test_se_edita_una_global_con_un_modelo_que_no_esta_en_la_lista(self):
        huawei = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-huawei-no-real-7777',
                                         alias='Huawei', proveedor=7, modelo='deepseek-v4.1-flash',
                                         base_url='https://ejemplo.invalid/v1')
        r = self.accion(self.admin, {'action': 'form_key', 'pk': str(huawei.pk)})
        campo = re.search(r'<input[^>]*name="modelo"[^>]*>', r['html']).group(0)
        self.assertIn('value="deepseek-v4.1-flash"', campo)
        self.assertIn('data-cia-modelo-codigo', campo)
        self.assertIn('<option value="" selected>Elige de la lista o escribe el código abajo</option>', r['html'])
        r = self.accion(self.admin, self.datos_edicion(huawei, alias='Huawei nueva', base_url='https://ejemplo.invalid/v1'))
        self.assertFalse(r['error'], r)
        huawei.refresh_from_db()
        self.assertEqual((huawei.alias, huawei.modelo, huawei.descripcion),
                         ('Huawei nueva', 'deepseek-v4.1-flash', 'sk-falsa-huawei-no-real-7777'))

    def test_un_codigo_escrito_a_mano_se_guarda_y_se_usa(self):
        huawei = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-huawei-no-real-8888',
                                         alias='Huawei', proveedor=7, modelo='deepseek-v4.1-flash',
                                         base_url='https://ejemplo.invalid/v1')
        r = self.accion(self.admin, self.datos_edicion(huawei, modelo=' deepseek-v4.1-flash-1017 ',
                                                       base_url='https://ejemplo.invalid/v1'))
        self.assertFalse(r['error'], r)
        huawei.refresh_from_db()
        self.assertEqual(huawei.modelo, 'deepseek-v4.1-flash-1017')
        self.assertEqual(huawei.descripcion, 'sk-falsa-huawei-no-real-8888')
        from crm.view_mientrenamiento import _probar_apikey_simple
        with mock.patch('crm.view_mientrenamiento._construir_llm_prueba') as construir:
            construir.return_value.invoke.side_effect = RuntimeError('sin red')
            _probar_apikey_simple(huawei)
        self.assertEqual(construir.call_args.args[1], 'deepseek-v4.1-flash-1017')

    def test_un_codigo_con_caracteres_raros_se_rechaza(self):
        r = self.accion(self.admin, self.datos_edicion(self.respaldo, modelo='MiniMax-M2"><script>'))
        self.assertTrue(r['error'])
        self.assertIn('Escribe el código tal como lo da el proveedor', r['form'][0]['modelo'])
        self.respaldo.refresh_from_db()
        self.assertEqual(self.respaldo.modelo, 'MiniMax-M2')

    def test_un_modelo_de_video_escrito_a_mano_no_lo_asigna_un_cliente(self):
        propia = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion='sk-falsa-propia-video-0001',
                                         alias='Mía', proveedor=9, modelo='MiniMax-M2')
        r = self.accion(self.cliente, self.datos_edicion(propia, modelo='MiniMax-H3-Lite'))
        self.assertTrue(r['error'])
        self.assertIn('Los modelos de video solo los asigna el administrador', r['form'][0]['modelo'])
        propia.refresh_from_db()
        self.assertEqual(propia.modelo, 'MiniMax-M2')
        html = self.accion(self.cliente, {'action': 'form_key', 'pk': str(propia.pk)})['html']
        self.assertNotIn('<option value="MiniMax-H3-Lite"', html)


class EncabezadoTest(TestCase):
    def test_el_subtitulo_no_empuja_la_barra(self):
        import os
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, 'static', 'base_adicional.css'), encoding='utf-8') as archivo:
            css = archivo.read()
        self.assertIn('.topbar .topbar-custom .welcome-text h6 {\n    overflow: hidden;\n    white-space: nowrap;\n'
                      '    text-overflow: ellipsis;\n}', css)
        self.assertIn('.topbar .topbar-custom > .topbar-item:first-child {\n    flex: 1 1 auto;\n    min-width: 0;\n}', css)
        with open(os.path.join(raiz, 'templates', 'base.html'), encoding='utf-8') as archivo:
            self.assertIn('/static/base_adicional.css?2.0', archivo.read())
        self.assertEqual(view_centro_ia.SECCIONES['/crm/centro-ia/claves/'][2], 'Credenciales y claves por función')


def _contexto_index(usuario, perfil, es_admin):
    from types import SimpleNamespace
    from crm.view_centro_ia import _resumen_keys, contexto_pestanas
    ruta = '/crm/centro-ia/claves/'
    keys, embed = _resumen_keys(perfil)
    datos = {
        'request': SimpleNamespace(user=usuario, path=ruta, get_full_path=lambda: ruta, session={}),
        'grupos': [], 'modulos_id': [], 'ruta_val': ruta, 'group': '', 'fecha_session_expira': 3600,
        'csrf_token': 'prueba', 'keys': keys, 'key_embeddings': embed, 'agentes': [], 'agentes_vectorizables': [],
        'parametros': [], 'plataforma_comportamiento': [], 'plataforma_limites': [], 'es_admin_ia': es_admin,
        'tarjetas_perfil': view_centro_ia_claves.tarjetas_de_perfil(keys),
    }
    datos.update(contexto_pestanas(ruta, es_admin))
    if es_admin:
        datos.update(view_centro_ia_claves.contexto())
    return datos


class TarjetasDelPerfilTest(Base):
    def pantalla(self, usuario, perfil, es_admin):
        html = render_to_string('crm/centro_ia/index.html', _contexto_index(usuario, perfil, es_admin))
        return html[html.index('id="ciaClaves"'):html.index('id="ciaVector"') if 'id="ciaVector"' in html else None]

    def test_el_administrador_sin_claves_propias_ve_solo_las_de_la_plataforma(self):
        html = self.pantalla(self.admin, self.perfil_admin, True)
        self.assertNotIn('id="ciaClavesPerfil"', html)
        self.assertNotIn('Todavía no hay API keys', html)
        self.assertIn('Claves de la plataforma', html)
        self.assertIn('class="btn btn-sm btn-primary cia-nueva-global"', html)
        self.assertNotIn('<table', html)

    def test_el_administrador_con_claves_propias_las_ve_en_tarjetas(self):
        propia = ApiKeyIA.objects.create(perfil=self.perfil_admin, descripcion='sk-falsa-propia-admin-1234', alias='Propia',
                                         proveedor=3, modelo='gpt-4o-mini', es_default=True)
        html = self.pantalla(self.admin, self.perfil_admin, True)
        bloque = html[html.index('id="ciaClavesPerfil"'):]
        self.assertIn('Claves de este perfil', bloque)
        self.assertIn(f'cia-probar" data-pk="{propia.pk}">', bloque)
        self.assertIn(f'cia-editar-key" data-pk="{propia.pk}"', bloque)
        self.assertIn('Por defecto</span>', bloque)
        self.assertIn('••••••••1234', bloque)
        self.assertNotIn('sk-falsa-propia-admin-1234', html)
        self.assertNotIn('<table', html)

    def test_el_cliente_sin_claves_sigue_igual_y_con_claves_ve_tarjetas(self):
        html = self.pantalla(self.cliente, self.perfil_cliente, False)
        self.assertIn('Todavía no hay API keys', html)
        self.assertNotIn('Claves de la plataforma', html)
        propia = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion='sk-falsa-cliente-no-real-5678',
                                         alias='Mía', proveedor=2, modelo='gemini-2.5-flash')
        html = self.pantalla(self.cliente, self.perfil_cliente, False)
        self.assertIn(f'cia-probar" data-pk="{propia.pk}">', html)
        self.assertTrue('Vectoriza</span>' in html or 'Vectorizar con esta' in html)
        self.assertNotIn('/crm/centro-ia/uso/', html)
        self.assertNotIn('data-global', html)
        self.assertNotIn(SECRETO, html)
        self.assertNotIn('<table', html)


class SecretoDeClavePropiaTest(Base):
    def test_al_editar_una_clave_propia_se_ve_completa_y_vacio_la_conserva(self):
        propia = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion='sk-falsa-propia-no-real-0707-abcd',
                                         alias='Mía', proveedor=3, modelo='gpt-4o-mini', contrasena=CONTRASENA)
        html = self.accion(self.cliente, {'action': 'form_key', 'pk': str(propia.pk)})['html']
        self.assertIn('value="sk-falsa-propia-no-real-0707-abcd"', html)
        self.assertNotIn(CONTRASENA, html)
        ajena = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-global-ajena-0909',
                                        alias='Global', proveedor=3, modelo='gpt-4o-mini')
        r = self.accion(self.cliente, {'action': 'form_key', 'pk': str(ajena.pk)})
        self.assertNotIn('sk-falsa-global-ajena-0909', str(r))
        r = self.accion(self.cliente, self.datos_edicion(propia, alias='Mía nueva'))
        self.assertFalse(r['error'], r)
        propia.refresh_from_db()
        self.assertEqual((propia.alias, propia.descripcion, propia.contrasena, propia.perfil_id),
                         ('Mía nueva', 'sk-falsa-propia-no-real-0707-abcd', CONTRASENA, self.perfil_cliente.pk))


class RegistrarGlobalTest(Base):
    def datos_nueva(self, **cambios):
        datos = {'action': 'guardar_key', 'pk': '', 'alias': 'Nueva', 'proveedor': '9', 'modelo': 'MiniMax-M3',
                 'descripcion': 'sk-falsa-nueva-global-0101', 'base_url': '', 'usuario': '', 'contrasena': '',
                 'estado': 'on', 'tope_tokens': '', 'tope_periodo': 'mes', 'clave_respaldo': '', 'global': '1'}
        datos.update(cambios)
        return datos

    def test_el_administrador_registra_una_clave_de_la_plataforma(self):
        r = self.accion(self.admin, {'action': 'form_key', 'pk': '', 'global': '1'})
        self.assertIn('<input type="hidden" name="global" value="1">', r['html'])
        self.assertNotIn('Ajena', r['html'])
        r = self.accion(self.admin, self.datos_nueva())
        self.assertFalse(r['error'], r)
        nueva = ApiKeyIA.objects.get(alias='Nueva')
        self.assertEqual((nueva.es_global, nueva.perfil_id), (True, None))

    def test_un_cliente_no_registra_claves_de_la_plataforma(self):
        r = self.accion(self.cliente, {'action': 'form_key', 'pk': '', 'global': '1'})
        self.assertNotIn('name="global"', r['html'])
        r = self.accion(self.cliente, self.datos_nueva(alias='Intrusa'))
        self.assertFalse(r['error'], r)
        intrusa = ApiKeyIA.objects.get(alias='Intrusa')
        self.assertEqual((intrusa.es_global, intrusa.perfil_id), (False, self.perfil_cliente.pk))

    def test_con_pk_no_se_convierte_en_global(self):
        propia = ApiKeyIA.objects.create(perfil=self.perfil_admin, descripcion='sk-falsa-propia-0202', alias='Propia',
                                         proveedor=9, modelo='MiniMax-M2')
        r = self.accion(self.admin, {**self.datos_nueva(alias='Propia 2', descripcion='sk-falsa-propia-0202'),
                                     'pk': str(propia.pk)})
        self.assertFalse(r['error'], r)
        propia.refresh_from_db()
        self.assertEqual((propia.es_global, propia.perfil_id, propia.alias), (False, self.perfil_admin.pk, 'Propia 2'))


class ModelosDeVideoTest(Base):
    def test_el_formulario_ofrece_los_modelos_de_video_de_minimax(self):
        r = self.accion(self.admin, {'action': 'form_key', 'pk': '', 'global': '1'})
        for modelo in ('MiniMax-H3', 'MiniMax-H3-Lite', 'MiniMax-H3-Highspeed', 'MiniMax-Hailuo'):
            self.assertIn(f'<option value="{modelo}">', r['html'])
        r = self.accion(self.admin, {'action': 'guardar_key', 'pk': '', 'alias': 'Video nueva', 'proveedor': '9',
                                     'modelo': 'MiniMax-H3-Lite', 'descripcion': 'sk-falsa-video-0303', 'estado': 'on',
                                     'tope_periodo': 'mes', 'global': '1'})
        self.assertFalse(r['error'], r)
        video = ApiKeyIA.objects.get(alias='Video nueva')
        self.assertEqual(claves_defecto.problema(video, claves_defecto.VIDEO), '')

    def test_un_modelo_de_video_solo_con_minimax_y_nunca_en_una_key_de_chat(self):
        r = self.accion(self.admin, {'action': 'guardar_key', 'pk': '', 'alias': 'Huawei video', 'proveedor': '7',
                                     'modelo': 'MiniMax-H3', 'descripcion': 'sk-falsa-hv-0404', 'estado': 'on',
                                     'base_url': 'https://ejemplo.invalid/v1', 'tope_periodo': 'mes', 'global': '1'})
        self.assertTrue(r['error'])
        self.assertIn('solo se usa con MiniMax', r['form'][0]['modelo'])
        from crm.models import AgentesIA
        AgentesIA.objects.create(perfil=self.perfil_otro, nombre='Usa respaldo').apikey.set([self.respaldo])
        ApiKeyIA.objects.filter(pk=self.general.pk).update(clave_respaldo=None)
        r = self.accion(self.admin, self.datos_edicion(self.respaldo, modelo='MiniMax-H3'))
        self.assertTrue(r['error'])
        self.assertIn('video no responde chats', r['form'][0]['modelo'])

    def test_la_guardia_de_chat_rechaza_los_modelos_de_video(self):
        from agents_ai.providers import capacidades
        with self.assertRaises(capacidades.ModeloDeImagenEnChat) as error:
            capacidades.exigir_modelo_de_chat('MiniMax-H3')
        self.assertIn('es de video y no responde chats', str(error.exception))
        with capacidades.permitir_modelo_de_imagen(), self.assertRaises(capacidades.ModeloDeImagenEnChat):
            capacidades.exigir_modelo_de_chat('MiniMax-Hailuo')
        capacidades.exigir_modelo_de_chat('MiniMax-M3')
        self.assertEqual(capacidades.etiqueta_capacidad('MiniMax-H3'), 'Solo video')
        video = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-v-0505', proveedor=9,
                                        modelo='MiniMax-H3-Highspeed')
        self.assertNotIn(video.pk, capacidades.solo_chat(ApiKeyIA.objects.all()).values_list('pk', flat=True))

    def test_la_fila_de_video_siempre_sale_con_una_forma_de_asignarla(self):
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        bloque = html[html.index('<strong>Video</strong>'):html.index('Vectorizar el conocimiento')]
        self.assertIn('Sin clave', bloque)
        self.assertIn('Los clientes verán: «La plataforma todavía no tiene una clave de IA para video.', bloque)
        self.assertIn('Elegir clave', bloque)
        self.assertIn('class="dropdown-item cia-nueva-global"', bloque)
        self.assertIn('Registrar una clave de video', bloque)

    def test_la_migracion_solo_cambia_las_opciones_y_no_toca_la_base(self):
        from django.db import connection
        from django.db.migrations.loader import MigrationLoader
        loader = MigrationLoader(None, ignore_no_migrations=True)
        migracion = loader.get_migration('crm', '0074_apikeyia_modelo_video')
        self.assertEqual([o.describe() for o in migracion.operations], ['Alter field modelo on apikeyia'])
        antes = loader.project_state(('crm', '0073_consumo_ia_marca')).apps.get_model('crm', 'ApiKeyIA')._meta.get_field('modelo')
        despues = loader.project_state(('crm', '0074_apikeyia_modelo_video')).apps.get_model('crm', 'ApiKeyIA')._meta.get_field('modelo')
        self.assertEqual({v for v, _t in despues.choices} - {v for v, _t in antes.choices},
                         {'MiniMax-H3', 'MiniMax-H3-Lite', 'MiniMax-H3-Highspeed', 'MiniMax-Hailuo'})
        self.assertFalse(connection.schema_editor(collect_sql=True)._field_should_be_altered(antes, despues))


class FormularioPorSeccionesTest(Base):
    def test_secciones_interruptor_y_conexion_avanzada(self):
        r = self.accion(self.admin, {'action': 'form_key', 'pk': str(self.respaldo.pk)})
        html = r['html']
        for texto in ('Clave</h6>', 'Conexión avanzada', 'Límites</h6>', 'id="ciaErrorKey___all__"'):
            self.assertIn(texto, html)
        self.assertIn('class="cia-form-desplegar collapsed"', html)
        self.assertIn('class="collapse" id="ciaKeyAvanzada"', html)
        self.assertRegex(html, r'<input type="checkbox" name="estado" class="js-switch"[^>]*checked')
        for texto in ('style=', '<!--', '{#', 'btn-outline'):
            self.assertNotIn(texto, html)
        huawei = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-huawei-0606', proveedor=7,
                                         modelo='DeepSeek-V3', base_url='https://ejemplo.invalid/v1')
        html = self.accion(self.admin, {'action': 'form_key', 'pk': str(huawei.pk)})['html']
        self.assertIn('class="collapse show" id="ciaKeyAvanzada"', html)
        self.assertIn('data-conexion="7"', html)

    def test_la_pantalla_inicia_el_interruptor_con_switchery(self):
        import os
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates', 'crm', 'centro_ia', 'index.html')
        with open(ruta, encoding='utf-8') as archivo:
            fuente = archivo.read()
        self.assertIn('/static/assets/plugins/switchery/switchery.min.js', fuente)
        self.assertIn("new Switchery(el, { size: 'small', color: '#2563eb' });", fuente)
        self.assertIn("!el.getAttribute('data-switchery')", fuente)


class PantallaTest(Base):
    def test_cada_fila_tiene_probar_y_editar_y_la_de_imagenes_avisa_el_costo(self):
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        for clave in (self.general, self.respaldo, self.imagen):
            self.assertRegex(html, rf'class="btn btn-sm btn-(primary|light) cia-probar" data-pk="{clave.pk}"')
            self.assertIn(f'class="btn btn-sm btn-light cia-editar-key" data-pk="{clave.pk}"', html)
        self.assertIn(f'cia-probar" data-pk="{self.imagen.pk}" data-global="1" data-costo="1"', html)
        self.assertIn(f'cia-probar" data-pk="{self.general.pk}" data-global="1">', html)
        self.assertIn('cia-plataforma-acciones', html)
        for texto in (SECRETO, SECRETO_IMAGEN, SECRETO[:-4], 'btn-outline', 'style=', '<!--', '{#'):
            self.assertNotIn(texto, html)

    def test_tarjeta_con_franja_asignaciones_presupuesto_precio_y_costo(self):
        from crm.models import AgentesIA, ConsumoTokenIA, PrecioModeloIA
        PrecioModeloIA.objects.create(modelo='MiniMax-M2', precio_entrada='0.6100', precio_salida='2.2000')
        from crm import costos_ia
        costos_ia.limpiar_cache_precios()
        ApiKeyIA.objects.filter(pk=self.general.pk).update(tope_tokens=1000000, tope_periodo='mes')
        ApiKeyIA.objects.filter(pk=self.respaldo.pk).update(clave_respaldo=None, estado=False, msgerror='rechazada')
        ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-con-respaldo-6666', proveedor=9,
                                modelo='MiniMax-M3', clave_respaldo=self.general)
        AgentesIA.objects.create(perfil=self.perfil_otro, nombre='Uno').apikey.set([self.general])
        ConsumoTokenIA.objects.create(apikey=self.general, modelo='MiniMax-M2', tokens_entrada=1000000,
                                      tokens_salida=1000000, tokens_total=2000000)
        cache.clear()
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        fin = html.index(f'cia-probar" data-pk="{self.general.pk}"')
        tarjeta = html[html.rindex('<article', 0, fin):fin]
        self.assertIn('Predeterminada · respaldo de todas las conexiones', tarjeta)
        self.assertIn('fa fa-star cia-clave-estrella', tarjeta)
        self.assertIn('cia-chip cia-chip-ok', tarjeta)
        self.assertIn('••••••••wxyz', tarjeta)
        self.assertIn('Uso general</span>', tarjeta)
        self.assertIn('1 asistente</span>', tarjeta)
        self.assertIn('Respaldo de 1 clave</span>', tarjeta)
        self.assertIn('de 1.000.000 tokens', tarjeta)
        self.assertIn('USD 0,00061 por 1.000 tokens de entrada · 0,0022 de salida', tarjeta)
        self.assertIn('Costó <strong>USD 2,81</strong> por 2.000.000 tokens', tarjeta)
        self.assertIn('Predeterminada para imágenes', html)
        self.assertIn('Desactivada', html)
        self.assertIn('Se cobra por imagen generada.', html)
        self.assertIn('class="btn btn-sm btn-danger cia-borrar-key"', html)
        self.assertIn('href="/crm/centro-ia/uso/?tab=alertas"', html)
        self.assertNotIn('rechazada', html)

    def test_sin_precio_no_muestra_cero(self):
        from crm import costos_ia
        from crm.models import ConsumoTokenIA
        ConsumoTokenIA.objects.create(apikey=self.respaldo, modelo='MiniMax-M2', tokens_entrada=10, tokens_salida=5,
                                      tokens_total=15)
        with mock.patch.object(costos_ia, 'costo_usd', return_value=0.0):
            html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        self.assertIn('Sin precio cargado en Modelos y precios.', html)
        self.assertIn('15 tokens consumidos, sin precio para calcular el costo', html)
        self.assertNotIn('USD 0 ', html)

    def test_que_clave_se_usa_en_cada_cosa(self):
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        bloque = html[html.index('id="ciaFunciones"'):html.index('Claves de la plataforma')]
        self.assertIn('Uso general', bloque)
        self.assertIn('General · MiniMax-M2 · …wxyz', bloque)
        self.assertIn('Vectorizar el conocimiento', bloque)
        self.assertIn(f'class="dropdown-item cia-def-usar" data-cambio="general" data-valor="{self.respaldo.pk}"', bloque)
        self.assertIn(f'data-cambio="general" data-valor="{self.general.pk}" disabled', bloque)
        self.assertIn('data-cambio="imagenes" data-valor="">Quitar la asignación', bloque)
        self.assertEqual(bloque.count('Sin clave</div>'), 1)
        claves_defecto.guardar(claves_defecto.IMAGENES, '')
        cache.clear()
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        bloque = html[html.index('id="ciaFunciones"'):html.index('Claves de la plataforma')]
        self.assertEqual(bloque.count('cia-sin-asignar'), 2)
        self.assertIn('btn btn-sm btn-primary dropdown-toggle cia-funcion-cambiar', bloque)
        self.assertIn('Elegir clave', bloque)
        self.assertNotIn(SECRETO, html)

    def test_si_los_datos_de_la_tarjeta_fallan_la_pantalla_sigue(self):
        with mock.patch.object(view_centro_ia_claves, '_tarjetas', side_effect=RuntimeError('fallo inventado')):
            html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        self.assertIn(f'cia-probar" data-pk="{self.general.pk}"', html)
        self.assertIn('Qué clave se usa en cada cosa', html)
