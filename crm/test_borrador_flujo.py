"""Borrador del flujo como "departamento sombra" (lote L3): la copia no aparece en ningún lugar del sistema, nunca recibe
mensajes reales, se publica conservando los id reales con "esto es lo que pasará", se descarta o se borra en cascada sin
dejar huérfanos, y la migración 0078 solo agrega columnas nulas o con valor por defecto y una tabla nueva.
SQLite en memoria, Redis falso:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_borrador_flujo
"""
import json
import os
import re
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.apps import apps  # noqa: E402
from django.contrib import admin  # noqa: E402
from django.contrib.messages.storage.fallback import FallbackStorage  # noqa: E402
from django.contrib.sessions.backends.db import SessionStore  # noqa: E402
from django.core import checks  # noqa: E402
from django.db import migrations  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import borrador_flujo as bf  # noqa: E402
from crm import funciones_departamento_chatbot as fdc  # noqa: E402
from crm import helpers_asignacion, helpers_correo_flujo  # noqa: E402
from crm import motor_flujo_chatbot as motor_mod  # noqa: E402
from crm import view_departamento_chatbot as vista  # noqa: E402
from crm.models import (ConexionNodoChatbot, DepartamentoChatBot, EstadoFlujoChatbot, OpcionDepartamentoChatBot,  # noqa: E402
                        VersionFlujoChatbot, con_borradores)
from crm.motor_simulado import ejecutar_turno_prueba  # noqa: E402
from crm.permisos_departamento import acceso_denegado_departamento, departamentos_visibles  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.forms import SesionWhatsAppForm  # noqa: E402
from whatsapp.models import Contacto, ConversacionWhatsApp, SesionWhatsApp  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class RedisFalso:
    def __getattr__(self, nombre):
        return lambda *a, **k: None


class Servicio:
    def __init__(self):
        self.enviados = []

    def send_text_message(self, *args, **kwargs):
        self.enviados.append(args[2] if len(args) > 2 else kwargs.get('texto'))
        return {'success': True}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create_user(username='dueno_l3', password='x', is_staff=True)
        cls.ajeno = Usuario.objects.create_user(username='ajeno_l3', password='x', is_staff=True)
        cls.jefe = Usuario.objects.create_user(username='jefe_l3', password='x', is_staff=True, is_superuser=True)
        cls.sesion = SesionWhatsApp.objects.create(nombre='Óptica Mirada', session_id='uuid-l3', proveedor='baileys',
                                                   usuario=cls.dueno, estado='conectado')
        cls.real = DepartamentoChatBot.objects.create(nombre='Ventas', mensaje_saludo='Hola', es_default=True,
                                                      usuario_creacion=cls.dueno)
        cls.sesion.departamentos.add(cls.real)
        SesionWhatsApp.objects.filter(pk=cls.sesion.pk).update(departamento_default=cls.real)
        crear = OpcionDepartamentoChatBot.objects.create
        cls.inicio = crear(departamento=cls.real, nombre='Bienvenida', tipo_nodo='respuesta', es_inicio=True,
                           respuesta='Bienvenido.', boton_id='op_bien')
        cls.menu = crear(departamento=cls.real, nombre='Menú', tipo_nodo='menu', respuesta='¿Qué buscas?')
        cls.viejo = crear(departamento=cls.real, nombre='Promo vieja', tipo_nodo='respuesta', respuesta='Promo.')
        cls.fin = crear(departamento=cls.real, nombre='Fin', tipo_nodo='fin', respuesta='Gracias.')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.inicio, nodo_destino=cls.menu, etiqueta='')
        ConexionNodoChatbot.objects.create(nodo_origen=cls.menu, nodo_destino=cls.viejo, etiqueta='promo')
        cls.dada_de_baja = ConexionNodoChatbot.objects.create(nodo_origen=cls.menu, nodo_destino=cls.fin,
                                                              etiqueta='salir', status=False)

    def setUp(self):
        parche = mock.patch.object(estado_compartido, '_conexion', return_value=RedisFalso())
        parche.start()
        self.addCleanup(parche.stop)
        self.rf = RequestFactory()
        self.real.refresh_from_db()

    def borrador(self):
        return bf.crear_borrador(self.real)

    def nodos_copia(self, copia):
        with con_borradores():
            return {n.origen_id or n.nombre: n for n in OpcionDepartamentoChatBot.objects.filter(departamento=copia)}

    def peticion(self, metodo, usuario, **datos):
        req = getattr(self.rf, metodo)('/crm/departamentos_chatbots/', datos)
        req.user = usuario
        req.session = SessionStore()
        req.session.save()
        req._messages = FallbackStorage(req)
        return req


class CopiaInvisible(Base):
    def test_gestores_por_defecto_no_ven_la_copia(self):
        antes = (DepartamentoChatBot.objects.count(), OpcionDepartamentoChatBot.objects.count(),
                 ConexionNodoChatbot.objects.count())
        copia = self.borrador()
        self.assertEqual((DepartamentoChatBot.objects.count(), OpcionDepartamentoChatBot.objects.count(),
                          ConexionNodoChatbot.objects.count()), antes)
        self.assertFalse(DepartamentoChatBot.objects.filter(pk=copia.pk).exists())
        with con_borradores():
            self.assertTrue(DepartamentoChatBot.objects.filter(pk=copia.pk).exists())
            self.assertEqual(OpcionDepartamentoChatBot.objects.filter(departamento=copia).count(), 4)
            self.assertEqual(ConexionNodoChatbot.objects.filter(nodo_origen__departamento=copia).count(), 2)
        self.assertEqual(DepartamentoChatBot.todos.filter(pk=copia.pk).count(), 1)

    def test_copia_sin_cuentas_ni_default(self):
        copia = self.borrador()
        self.assertFalse(copia.sesionwhatsapp_set.exists() if hasattr(copia, 'sesionwhatsapp_set') else False)
        self.assertFalse(SesionWhatsApp.objects.filter(departamentos=copia).exists())
        self.assertFalse(copia.es_default)
        self.assertEqual(list(self.sesion.departamentos.all()), [self.real])

    def test_copia_vinculada_por_error_igual_no_aparece_en_la_cuenta(self):
        copia = self.borrador()
        self.sesion.departamentos.through.objects.create(sesionwhatsapp_id=self.sesion.id, departamentochatbot_id=copia.id)
        self.assertEqual(list(self.sesion.departamentos.all()), [self.real])

    def test_listado_y_permisos(self):
        copia = self.borrador()
        self.assertEqual(list(departamentos_visibles(self.dueno)), [self.real])
        self.assertNotIn(copia, list(departamentos_visibles(self.jefe)))
        with con_borradores():
            self.assertIn(copia, list(departamentos_visibles(self.dueno)))
            self.assertNotIn(copia, list(departamentos_visibles(self.ajeno)))
            req = self.peticion('post', self.ajeno, action='guardar_opcion', departamento_id=copia.pk)
            self.assertTrue(acceso_denegado_departamento(req, 'guardar_opcion'))

    def test_formulario_de_cuenta(self):
        copia = self.borrador()
        form = SesionWhatsAppForm(instance=self.sesion)
        self.assertNotIn(copia, list(form.fields['departamentos'].queryset))
        self.assertNotIn(copia, list(form.fields['departamento_default'].queryset))

    def test_admin(self):
        copia = self.borrador()
        req = self.peticion('get', self.jefe)
        for modelo in (DepartamentoChatBot, OpcionDepartamentoChatBot):
            qs = admin.site._registry[modelo].get_queryset(req)
            self.assertFalse(qs.filter(**({'pk': copia.pk} if modelo is DepartamentoChatBot else {'departamento_id': copia.pk})).exists())

    def test_exportar_duplicar_y_lienzo_del_real(self):
        copia = self.borrador()
        ids_copia = set(OpcionDepartamentoChatBot.todos.filter(departamento=copia).values_list('id', flat=True))
        exportado = json.dumps(fdc._exportar_flujo_completo(self.real), default=str)
        for i in ids_copia:
            self.assertFalse(re.search(rf'"id": {i}[,}}]', exportado))
        lienzo = fdc._serializar_para_canvas(self.real)
        self.assertFalse({n['id'] for n in lienzo['nodos']} & ids_copia)

    def test_agente_ia_y_explicacion(self):
        from agents_ai.ai_actions.dpchatbots_crm import explicacion_esta_actualizada
        copia = self.borrador()
        self.assertFalse(DepartamentoChatBot.objects.filter(pk=copia.pk, status=True).exists())
        self.assertFalse(explicacion_esta_actualizada(copia))
        self.assertIn('DepartamentoChatBot.objects.filter(pk=dpto_id, status=True)', leer('agents_ai/ai_actions/agentes_crm.py'))

    def test_inicio_y_reportes_cuentan_solo_reales(self):
        self.borrador()
        self.assertEqual(DepartamentoChatBot.objects.filter(status=True).count(), 1)
        listado = departamentos_visibles(self.dueno).filter(status=True)
        self.assertEqual(listado.count(), 1)


class MotorIgnoraLaCopia(Base):
    def motor(self, estado):
        contacto = Contacto.objects.create(sesion=self.sesion, contacto_numero='59398', from_number='59398')
        conv = estado.conversacion if estado else ConversacionWhatsApp.objects.create(contacto=contacto)
        return conv

    def test_departamentos_activos_y_default(self):
        copia = self.borrador()
        self.sesion.departamentos.through.objects.create(sesionwhatsapp_id=self.sesion.id, departamentochatbot_id=copia.id)
        SesionWhatsApp.objects.filter(pk=self.sesion.pk).update(departamento_default=copia)
        sesion = SesionWhatsApp.objects.get(pk=self.sesion.pk)
        m = motor_mod.MotorFlujo.__new__(motor_mod.MotorFlujo)
        m.session, m.texto = sesion, 'hola'
        self.assertEqual(m._departamentos_activos(), [self.real])
        self.assertEqual(m._elegir_departamento(), self.real)

    def test_estado_que_apunta_a_una_copia_se_reinicia(self):
        copia = self.borrador()
        contacto = Contacto.objects.create(sesion=self.sesion, contacto_numero='59397', from_number='59397')
        conv = ConversacionWhatsApp.objects.create(contacto=contacto)
        with con_borradores():
            nodo_copia = OpcionDepartamentoChatBot.objects.filter(departamento=copia).first()
        EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=copia, nodo_actual=nodo_copia)
        sesion = SesionWhatsApp.objects.get(pk=self.sesion.pk)
        sesion.modo_bot = 'tradicional'
        servicio = Servicio()
        with mock.patch('whatsapp.services.get_whatsapp_service', return_value=servicio):
            motor_mod.procesar_mensaje_tradicional(sesion, conv, contacto, 'hola')
        estado = EstadoFlujoChatbot.objects.get(conversacion=conv)
        self.assertEqual(estado.departamento_id, self.real.id)
        self.assertIn('Bienvenido.', servicio.enviados)

    def test_asignacion_y_correo_ignoran_la_copia(self):
        copia = self.borrador()
        sesion = SesionWhatsApp.objects.get(pk=self.sesion.pk)
        contacto = Contacto.objects.create(sesion=sesion, contacto_numero='59396', from_number='59396')
        conv = ConversacionWhatsApp.objects.create(contacto=contacto)
        EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=copia)
        self.assertEqual(helpers_asignacion._resolver_departamento(conv), self.real)
        self.assertEqual(helpers_correo_flujo._resolver_departamento(conv), self.real)

    def test_prueba_sin_efectos_no_usa_la_copia(self):
        self.borrador()
        r = ejecutar_turno_prueba(SesionWhatsApp.objects.get(pk=self.sesion.pk), self.dueno, 'hola')
        self.assertIn('Bienvenido.', r['respuestas'])
        self.assertEqual(r['estado']['departamento_id'], self.real.id)


class PublicarYDescartar(Base):
    def editar_copia(self, copia):
        with con_borradores():
            nodos = self.nodos_copia(copia)
            nodos[self.inicio.id].respuesta = '¡Bienvenido a Óptica Mirada!'
            nodos[self.inicio.id].save()
            OpcionDepartamentoChatBot.objects.filter(pk=nodos[self.viejo.id].pk).update(status=False)
            nuevo = OpcionDepartamentoChatBot.objects.create(departamento=copia, nombre='Horario', tipo_nodo='horario')
            ConexionNodoChatbot.objects.create(nodo_origen=nodos[self.menu.id], nodo_destino=nuevo, etiqueta='hora')
            ConexionNodoChatbot.objects.create(nodo_origen=nodos[self.menu.id], nodo_destino=nodos[self.fin.id],
                                               etiqueta='salir')
        return nuevo

    def test_el_real_no_cambia_mientras_se_edita(self):
        version = self.real.version_flujo
        copia = self.borrador()
        self.editar_copia(copia)
        self.assertEqual(OpcionDepartamentoChatBot.objects.get(pk=self.inicio.pk).respuesta, 'Bienvenido.')
        self.assertTrue(OpcionDepartamentoChatBot.objects.get(pk=self.viejo.pk).status)
        self.real.refresh_from_db()
        self.assertEqual(self.real.version_flujo, version)

    def test_resumen_y_publicar_conservan_ids(self):
        version = self.real.version_flujo
        copia = self.borrador()
        self.editar_copia(copia)
        contacto = Contacto.objects.create(sesion=self.sesion, contacto_numero='59395', from_number='59395')
        conv = ConversacionWhatsApp.objects.create(contacto=contacto)
        EstadoFlujoChatbot.objects.create(conversacion=conv, departamento=self.real, nodo_actual=self.viejo)
        resumen = bf.resumen_cambios(copia)
        self.assertEqual([n['nombre'] for n in resumen['nuevos']], ['Horario'])
        self.assertEqual([n['nombre'] for n in resumen['modificados']], ['Bienvenida'])
        self.assertIn('mensaje', resumen['modificados'][0]['campos'])
        self.assertEqual([n['nombre'] for n in resumen['borrados']], ['Promo vieja'])
        self.assertEqual((resumen['en_curso'], resumen['en_paso_borrado']), (1, 1))
        self.assertTrue(any('en_horario' in a for a in resumen['avisos']))
        self.assertFalse(resumen['conflicto'])
        bf.publicar(copia)
        inicio = OpcionDepartamentoChatBot.objects.get(pk=self.inicio.pk)
        self.assertEqual((inicio.respuesta, inicio.boton_id), ('¡Bienvenido a Óptica Mirada!', 'op_bien'))
        self.assertFalse(OpcionDepartamentoChatBot.todos.get(pk=self.viejo.pk).status)
        self.assertTrue(OpcionDepartamentoChatBot.objects.filter(departamento=self.real, nombre='Horario').exists())
        self.assertIsNone(EstadoFlujoChatbot.objects.get(conversacion=conv).nodo_actual_id)
        reactivada = ConexionNodoChatbot.todos.get(pk=self.dada_de_baja.pk)
        self.assertTrue(reactivada.status)
        self.assertFalse(ConexionNodoChatbot.objects.filter(nodo_destino=self.viejo, status=True).exists())
        self.real.refresh_from_db()
        self.assertEqual(self.real.version_flujo, version + 1)
        foto = VersionFlujoChatbot.objects.get(departamento=self.real)
        self.assertEqual(foto.numero, version + 1)
        self.assertEqual(len(foto.grafo['nodos']), 4)
        self.assertFalse(DepartamentoChatBot.todos.filter(borrador_de=self.real).exists())
        self.assertFalse(OpcionDepartamentoChatBot.todos.filter(departamento_id=copia.pk).exists())

    def test_conflicto_si_el_real_cambio(self):
        copia = self.borrador()
        self.inicio.respuesta = 'Cambio en vivo'
        self.inicio.save()
        self.assertTrue(bf.resumen_cambios(copia)['conflicto'])
        with self.assertRaises(bf.ConflictoBorrador):
            bf.publicar(copia)
        self.assertEqual(OpcionDepartamentoChatBot.objects.get(pk=self.inicio.pk).respuesta, 'Cambio en vivo')

    def test_descartar_y_cascada(self):
        copia = self.borrador()
        bf.descartar(copia)
        self.assertFalse(DepartamentoChatBot.todos.filter(pk=copia.pk).exists())
        self.assertFalse(OpcionDepartamentoChatBot.todos.filter(departamento_id=copia.pk).exists())
        copia = self.borrador()
        DepartamentoChatBot.todos.filter(pk=self.real.pk).delete()
        self.assertFalse(DepartamentoChatBot.todos.filter(pk=copia.pk).exists())

    def test_crear_dos_veces_devuelve_la_misma(self):
        self.assertEqual(self.borrador().pk, self.borrador().pk)
        with self.assertRaises(ValueError):
            bf.crear_borrador(DepartamentoChatBot.todos.get(borrador_de=self.real))


class Vista(Base):
    def test_acciones_por_la_vista(self):
        with mock.patch.object(vista, 'log'):
            r = json.loads(vista.departamentoChatbotsView(self.peticion('post', self.jefe, action='crear_borrador', id=self.real.pk)).content)
            self.assertFalse(r['error'])
            r = json.loads(vista.departamentoChatbotsView(self.peticion('get', self.jefe, action='resumen_borrador', id=self.real.pk)).content)
            self.assertTrue(r['result'])
            r = json.loads(vista.departamentoChatbotsView(self.peticion('post', self.jefe, action='publicar_borrador', id=self.real.pk)).content)
            self.assertFalse(r['error'])
            vista.departamentoChatbotsView(self.peticion('post', self.jefe, action='crear_borrador', id=self.real.pk))
            r = json.loads(vista.departamentoChatbotsView(self.peticion('post', self.jefe, action='descartar_borrador', id=self.real.pk)).content)
            self.assertFalse(r['error'])
        self.assertFalse(DepartamentoChatBot.todos.filter(borrador_de=self.real).exists())

    def test_ajeno_no_abre_ni_publica(self):
        copia = self.borrador()
        for accion in ('crear_borrador', 'publicar_borrador', 'descartar_borrador'):
            resp = vista.departamentoChatbotsView(self.peticion('post', self.ajeno, action=accion, id=self.real.pk))
            self.assertIn(resp.status_code, (403, 404), accion)
        self.assertTrue(DepartamentoChatBot.todos.filter(pk=copia.pk).exists())

    def test_borrar_departamento_borra_la_copia(self):
        copia = self.borrador()
        with mock.patch.object(vista, 'log'):
            vista.departamentoChatbotsView(self.peticion('post', self.jefe, action='delete', id=self.real.pk))
        self.assertFalse(DepartamentoChatBot.todos.filter(pk=copia.pk).exists())

    def test_editor_muestra_la_copia_con_marcas(self):
        copia = self.borrador()
        with con_borradores():
            OpcionDepartamentoChatBot.objects.create(departamento=copia, nombre='Nuevo paso', tipo_nodo='fin')
        resp = vista.departamentoChatbotsView(self.peticion('get', self.jefe, action='editor', id=self.real.pk))
        html = resp.content.decode()
        self.assertTrue('Borrador guardado' in html)
        self.assertTrue('"cambio": "nuevo"' in html)
        self.assertTrue(f'name="departamento_id" value="{copia.pk}"' in html)
        self.assertTrue(f'data-departamento="{self.real.pk}"' in html)

    def test_editor_sin_borrador(self):
        resp = vista.departamentoChatbotsView(self.peticion('get', self.jefe, action='editor', id=self.real.pk))
        html = resp.content.decode()
        self.assertTrue('Editar en borrador' in html)
        self.assertTrue('así atiende el bot' in html)


class MigracionYCodigo(TestCase):
    def test_migracion_sin_tocar_datos(self):
        loader = MigrationLoader(None, ignore_no_migrations=True)
        mig = loader.get_migration('crm', '0078_borrador_flujo')
        tipos = {type(op) for op in mig.operations}
        self.assertTrue(tipos <= {migrations.AddField, migrations.CreateModel, migrations.AddConstraint, migrations.RunPython})
        for op in mig.operations:
            if isinstance(op, migrations.RunPython):
                self.assertIs(op.code, migrations.RunPython.noop)
        for op in mig.operations:
            if isinstance(op, migrations.AddField):
                self.assertTrue(op.field.null or op.field.has_default(), op.name)
        cambios = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(apps)).changes(graph=loader.graph)
        nombres = {getattr(op, 'model_name', getattr(op, 'name', '')).lower() for m in cambios.get('crm', []) for op in m.operations}
        self.assertFalse(nombres & {'departamentochatbot', 'opciondepartamentochatbot', 'conexionnodochatbot',
                                    'versionflujochatbot'})

    def test_js_sin_innerhtml_ni_comentarios(self):
        js = leer('static/js/dpchat_borrador.js')
        self.assertNotIn('innerHTML', js)
        self.assertNotRegex(js, r'(^|\s)//|/\*')

    def test_checks(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])


class RevisionL3(Base):
    def test_doble_publicacion_da_conflicto_claro(self):
        copia = self.borrador()
        bf.publicar(copia)
        with self.assertRaisesRegex(bf.ConflictoBorrador, 'ya se publicó o se descartó'):
            bf.publicar(copia)
        with mock.patch.object(vista, 'log'):
            resp = vista.departamentoChatbotsView(self.peticion('post', self.jefe, action='publicar_borrador', id=self.real.pk))
        self.assertEqual(resp.status_code, 409)
        self.assertIn('ya se publicó o se descartó', json.loads(resp.content)['message'])

    def test_publicar_bloquea_los_pasos_reales(self):
        fuente = leer('crm/borrador_flujo.py')
        self.assertIn('OpcionDepartamentoChatBot.todos.select_for_update().filter(departamento=real)', fuente)

    def test_real_dado_de_baja_no_se_edita(self):
        copia = self.borrador()
        DepartamentoChatBot.todos.filter(pk=self.real.pk).update(status=False)
        with con_borradores():
            req = self.peticion('get', self.jefe, id=copia.pk)
            self.assertEqual(vista._real_y_copia(req, copia.pk), (None, None))

    def test_contexto_solo_en_el_handler(self):
        from crm.models import _incluir_borradores_flujo
        vistos = []
        original = vista.addData
        with mock.patch.object(vista, 'addData', side_effect=lambda r, d: (vistos.append(_incluir_borradores_flujo.get()), original(r, d))):
            vista.departamentoChatbotsView(self.peticion('get', self.jefe, action='editor', id=self.real.pk))
        self.assertEqual(vistos, [False])
        self.assertFalse(_incluir_borradores_flujo.get())

    def test_fusionar_endpoints_sube_la_version_y_cubre_la_copia(self):
        from crm.models import EndpointApiChatbot
        from crm.view_endpoint_api import _fusionar_duplicados
        canon = EndpointApiChatbot.objects.create(nombre='Stock', base_url='https://a.test')
        dup = EndpointApiChatbot.objects.create(nombre='Stock', base_url='https://a.test')
        OpcionDepartamentoChatBot.objects.filter(pk=self.menu.pk).update(endpoint=dup)
        copia = self.borrador()
        self.real.refresh_from_db()
        version = self.real.version_flujo
        _fusionar_duplicados(self.peticion('post', self.jefe))
        self.real.refresh_from_db()
        self.assertGreater(self.real.version_flujo, version)
        self.assertFalse(OpcionDepartamentoChatBot.todos.filter(endpoint=dup, status=True).exists())
        self.assertTrue(OpcionDepartamentoChatBot.todos.filter(departamento=copia, endpoint=canon).exists())

    def test_sincronizar_y_bajas_por_update_suben_la_version(self):
        self.assertIn('marcar_cambio_en_vivo(departamento.id)', leer('crm/funciones_departamento_chatbot.py'))
        self.assertRegex(leer('crm/view_departamento_chatbot.py'),
                         r"update\(status=False\)\n\s+borrador_flujo\.marcar_cambio_en_vivo\(filtro\.id\)")


class RevisionL3b(Base):
    def test_interbloqueo_al_publicar_da_conflicto(self):
        from django.db import OperationalError
        copia = self.borrador()
        with mock.patch.object(bf, '_diff', side_effect=OperationalError('deadlock detected')):
            with self.assertRaisesRegex(bf.ConflictoBorrador, 'alguien está editando este flujo'):
                bf.publicar(copia)
        self.assertTrue(DepartamentoChatBot.todos.filter(pk=copia.pk).exists())
        with mock.patch.object(bf, '_diff', side_effect=OperationalError('deadlock detected')), \
                mock.patch.object(vista, 'log'):
            resp = vista.departamentoChatbotsView(self.peticion('post', self.jefe, action='publicar_borrador', id=self.real.pk))
        self.assertEqual(resp.status_code, 409)

    def test_reversa_de_0078_borra_las_copias(self):
        from django.apps import apps as apps_reales
        import importlib
        mig = importlib.import_module('crm.migrations.0078_borrador_flujo')
        operacion = mig.Migration.operations[-1]
        self.assertIsInstance(operacion, migrations.RunPython)
        self.assertIs(operacion.code, migrations.RunPython.noop)
        copia = self.borrador()
        mig.borrar_copias_de_borrador(apps_reales, None)
        self.assertFalse(DepartamentoChatBot.todos.filter(pk=copia.pk).exists())
        self.assertFalse(OpcionDepartamentoChatBot.todos.filter(departamento_id=copia.pk).exists())
        self.assertTrue(DepartamentoChatBot.todos.filter(pk=self.real.pk).exists())

