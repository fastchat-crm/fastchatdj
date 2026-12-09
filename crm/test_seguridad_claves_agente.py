"""Pruebas del lote de seguridad de claves de IA (`lote_seguridad_claves_agente.patch`). El formulario de agentes, el
asistente de agentes y las acciones de claves de Entrenamiento solo aceptan por id las API keys que el usuario puede usar
(las de su perfil; el superusuario, todas). Una clave ajena o global enviada a mano se rechaza como si no existiera.
Base SQLite en memoria, sin red:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_seguridad_claves_agente
"""
import json
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth.models import AnonymousUser  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm.forms import AgentesIAForm, claves_asignables  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class ClavesDeAgenteTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = Usuario.objects.create(username='root', email='root@prueba.com', is_staff=True, is_superuser=True)
        cls.ana = Usuario.objects.create(username='ana', email='ana@prueba.com', is_staff=True)
        cls.beto = Usuario.objects.create(username='beto', email='beto@prueba.com', is_staff=True)
        cls.perfil_ana = PerfilNegocioIA.objects.create(usuario=cls.ana, nombre_empresa='Empresa Ana')
        cls.perfil_beto = PerfilNegocioIA.objects.create(usuario=cls.beto, nombre_empresa='Empresa Beto')
        cls.de_ana = cls.clave(cls.perfil_ana, 'ana')
        cls.de_beto = cls.clave(cls.perfil_beto, 'beto')
        cls.global_ = cls.clave(None, 'global')
        cls.inactiva = cls.clave(cls.perfil_ana, 'inactiva', status=False)

    @classmethod
    def clave(cls, perfil, alias, **extra):
        return ApiKeyIA.objects.create(perfil=perfil, descripcion='sk-prueba-falsa-0000', alias=alias, proveedor=2,
                                       **extra)

    def formulario(self, usuario, claves, instancia=None):
        peticion = SimpleNamespace(user=usuario)
        datos = {'nombre': 'Agente', 'apikey': [str(c.pk) for c in claves]}
        return AgentesIAForm(datos, instance=instancia, request=peticion)

    def test_cada_usuario_solo_puede_asignar_sus_claves(self):
        self.assertEqual(set(claves_asignables(self.ana)), {self.de_ana})
        self.assertEqual(set(claves_asignables(self.beto)), {self.de_beto})
        self.assertEqual(set(claves_asignables(self.root)), {self.de_ana, self.de_beto, self.global_})
        self.assertFalse(claves_asignables(AnonymousUser()).exists())

    def test_clave_ajena_por_id_se_rechaza(self):
        form = self.formulario(self.ana, [self.de_beto])
        self.assertFalse(form.is_valid())
        self.assertIn('apikey', form.errors)

    def test_clave_global_enviada_a_mano_se_rechaza(self):
        form = self.formulario(self.ana, [self.global_])
        self.assertFalse(form.is_valid())
        self.assertIn('apikey', form.errors)

    def test_mezcla_de_propia_y_ajena_se_rechaza(self):
        form = self.formulario(self.ana, [self.de_ana, self.de_beto])
        form.is_valid()
        self.assertIn('apikey', form.errors)

    def test_clave_inexistente_o_inactiva_se_rechaza(self):
        for pk in (999999, self.inactiva.pk):
            with self.subTest(pk=pk):
                form = AgentesIAForm({'nombre': 'A', 'apikey': [str(pk)]}, request=SimpleNamespace(user=self.ana))
                form.is_valid()
                self.assertIn('apikey', form.errors)

    def test_clave_propia_se_acepta(self):
        form = self.formulario(self.ana, [self.de_ana])
        form.is_valid()
        self.assertNotIn('apikey', form.errors)
        self.assertEqual(set(form.cleaned_data['apikey']), {self.de_ana})

    def test_agente_sin_claves_sigue_igual(self):
        form = self.formulario(self.ana, [])
        form.is_valid()
        self.assertNotIn('apikey', form.errors)

    def test_superusuario_puede_elegir_cualquiera(self):
        for clave in (self.de_ana, self.de_beto, self.global_):
            with self.subTest(clave=clave.alias):
                form = self.formulario(self.root, [clave])
                form.is_valid()
                self.assertNotIn('apikey', form.errors)

    def test_al_editar_se_conserva_la_global_que_ya_tenia_el_agente(self):
        agente = AgentesIA.objects.create(perfil=self.perfil_ana, nombre='Agente de Ana')
        agente.apikey.set([self.de_ana, self.global_])
        form = self.formulario(self.ana, [self.de_ana], instancia=agente)
        form.is_valid()
        self.assertNotIn('apikey', form.errors)
        self.assertEqual(set(form.cleaned_data['apikey']), {self.de_ana, self.global_})
        # y sigue sin poder agregar una ajena al editar
        form = self.formulario(self.ana, [self.de_ana, self.de_beto], instancia=agente)
        form.is_valid()
        self.assertIn('apikey', form.errors)

    def test_asistente_de_agentes_nunca_pone_la_clave_que_manda_el_cliente(self):
        """Desde el lote aislamiento_clientes el cliente no elige claves en el asistente: una `apikey_id` que mande se
        ignora (ni ajena, ni global, ni propia) y el agente responde con la IA de la plataforma."""
        from crm.view_agente_wizard import agente_wizard_view
        from seguridad import perfiles

        def enviar(usuario, clave):
            peticion = RequestFactory().post('/crm/entrenamiento/wizard/',
                                             {'nombre': 'Nuevo', 'apikey_id': str(clave.pk)})
            peticion.user = usuario
            # Solo se aísla el control de módulos y de perfil activo; la lógica de claves corre completa.
            with mock.patch.object(perfiles, 'respuesta_por_perfil', return_value=None), \
                    mock.patch.object(perfiles, 'RUTAS_LIBRES', (peticion.path,)):
                return agente_wizard_view(peticion)

        for clave in (self.de_beto, self.global_, self.de_ana):
            with self.subTest(clave=clave.alias):
                with mock.patch('agents_ai.indexador_conocimiento.provisionar_e_indexar_inicial'):
                    respuesta = enviar(self.ana, clave)
                self.assertEqual(respuesta.status_code, 200)
                agente = AgentesIA.objects.get(pk=json.loads(respuesta.content)['agente_id'])
                self.assertEqual(agente.perfil, self.perfil_ana)
                self.assertEqual(list(agente.apikey.all()), [])
