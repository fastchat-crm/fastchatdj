"""Pruebas de `scripts/reconstruir_indices_rag.py` con la base en memoria, MEDIA_ROOT y carpeta de respaldos
temporales (nunca /home/fastchat/respaldos) y embeddings falsos: la vista previa no escribe nada, `--aplicar` respalda
antes de reemplazar, conserva las correcciones humanas, `--agente` limita y una segunda corrida no repite trabajo:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_reconstruir_indices_rag
"""
import hashlib
import os
import shutil
import tempfile
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.db import connection  # noqa: E402
from django.test import TestCase, override_settings  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from langchain_community.vectorstores import FAISS  # noqa: E402
from langchain_core.documents import Document  # noqa: E402
from langchain_core.embeddings import Embeddings  # noqa: E402

from agents_ai.rag import indice_atomico  # noqa: E402
from autenticacion.models import Usuario  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, DetalleAgentesAI, PerfilNegocioIA  # noqa: E402
from scripts import reconstruir_indices_rag as script  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class EmbeddingsFalsos(Embeddings):
    def _vector(self, texto):
        v = [0.0] * 16
        for palabra in texto.lower().split():
            v[int(hashlib.md5(palabra.encode()).hexdigest(), 16) % 16] += 1.0
        norma = sum(x * x for x in v) ** 0.5 or 1.0
        return [x / norma for x in v]

    def embed_documents(self, textos):
        return [self._vector(t) for t in textos]

    def embed_query(self, texto):
        return self._vector(texto)


def _foto(raiz):
    """Árbol de archivos con tamaño y mtime, enlaces incluidos."""
    foto = {}
    for carpeta, dirs, archivos in os.walk(raiz):
        for nombre in dirs + archivos:
            ruta = os.path.join(carpeta, nombre)
            st = os.lstat(ruta)
            foto[os.path.relpath(ruta, raiz)] = (st.st_size, st.st_mtime_ns,
                                                 os.readlink(ruta) if os.path.islink(ruta) else None)
    return foto


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = Usuario.objects.create(username='dueno_ri', email='ri@ejemplo.com', is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.usuario, nombre_empresa='Tienda Inventada')

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='reconstruir_rag_')
        self.media = os.path.join(self.tmp, 'media')
        self.respaldos = os.path.join(self.tmp, 'respaldos')
        os.makedirs(self.media)
        self.ajustes = override_settings(MEDIA_ROOT=self.media)
        self.ajustes.enable()
        # crm/models.py importa `fastchatdj.settings` directo (no django.conf): override_settings no lo alcanza.
        from crm import models as crm_models
        self.media_modelos = mock.patch.object(crm_models.settings, 'MEDIA_ROOT', self.media)
        self.media_modelos.start()
        proveedor = SimpleNamespace(name='2', get_embeddings=lambda apikey, base_url=None: EmbeddingsFalsos())
        self.parche = mock.patch('agents_ai.rag.vectorstore.get_provider', return_value=proveedor)
        self.parche.start()
        self.agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Agente viejo')
        self.clave = ApiKeyIA.objects.create(perfil=self.perfil, descripcion='sk-prueba-falsa-ri', alias='Gemini',
                                             proveedor=2, modelo='gemini-2.0-flash')
        self.agente.apikey.set([self.clave])
        self.activo = DetalleAgentesAI(agente=self.agente, tipo=3,
                                       descripcion=' '.join(f'Producto {i} cuesta {i} dólares.' for i in range(300)))
        self.activo.save(reconstruir=False)
        self.baja = DetalleAgentesAI(agente=self.agente, tipo=3, descripcion='PROMO VENCIDA', status=False)
        self.baja.save(reconstruir=False)
        # Índice viejo: fragmentos de 2.000, uno de un detalle desactivado y una corrección humana.
        ruta = os.path.join(self.media, 'vectorstores', f'agente_{self.agente.id}')
        docs = [Document(page_content=self.activo.descripcion[:2000], metadata={'detalle_id': self.activo.id}),
                Document(page_content='PROMO VENCIDA ' * 20, metadata={'detalle_id': self.baja.id}),
                Document(page_content='Pregunta: ¿abren domingo?\nRespuesta correcta: sí, de 9 a 13.',
                         metadata={'source': 'feedback_humano', 'tipo': 'correccion'}),
                Document(page_content='Nota cargada a mano sin detalle', metadata={'source': 'otro'})]
        FAISS.from_documents(docs, EmbeddingsFalsos()).save_local(ruta)
        AgentesIA.objects.filter(pk=self.agente.pk).update(
            vectorstore_path=os.path.relpath(ruta, self.media), contexto_estatico='resumen del auditor')
        self.ruta = ruta
        self.salida = []

    def tearDown(self):
        self.parche.stop()
        self.media_modelos.stop()
        self.ajustes.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def correr(self, *argv):
        self.salida = []
        return script.ejecutar(['--respaldo-dir', self.respaldos, *argv], salida=self.salida.append)

    def texto(self):
        return '\n'.join(self.salida)


class VistaPreviaTest(Base):
    def test_no_escribe_nada(self):
        antes = _foto(self.tmp)
        with CaptureQueriesContext(connection) as consultas:
            codigo = self.correr()
        self.assertEqual(codigo, 0)
        escrituras = [q['sql'] for q in consultas.captured_queries
                      if q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))]
        self.assertEqual(escrituras, [])
        self.assertEqual(_foto(self.tmp), antes)
        self.assertFalse(os.path.exists(self.respaldos))
        self.assertIn('VISTA PREVIA', self.texto())
        self.assertIn('fragmentación vieja', self.texto())
        self.assertIn('1 fragmento(s) de detalles desactivados', self.texto())
        self.assertIn('Plan: respaldar y reconstruir', self.texto())
        self.assertIn('sin manifiesto (índice anterior a este cambio)', self.texto())
        self.assertIn('1 corrección(es) humana(s) y 1 otro(s) sin detalle (se conservan)', self.texto())
        self.assertNotIn('sk-prueba-falsa-ri', self.texto())

    def test_no_llama_al_proveedor(self):
        with mock.patch('agents_ai.rag.vectorstore.get_provider', side_effect=AssertionError('embebió')):
            self.assertEqual(self.correr(), 0)

    def test_agente_inexistente(self):
        self.assertEqual(self.correr('--agente', '999999'), 2)
        self.assertIn('No existe un agente activo con ID 999999', self.texto())


class AplicarTest(Base):
    def test_respalda_y_reconstruye(self):
        self.assertEqual(self.correr('--aplicar', '--agente', str(self.agente.id)), 0)
        respaldos = [os.path.join(c, a) for c, _, archivos in os.walk(self.respaldos) for a in archivos]
        self.assertEqual(sorted(os.path.basename(r) for r in respaldos), ['index.faiss', 'index.pkl'])
        self.assertTrue(all(f'agente_{self.agente.id}' in r for r in respaldos))
        self.assertTrue(os.path.islink(self.ruta))
        vs, _ = indice_atomico.cargar_faiss(self.ruta, EmbeddingsFalsos())
        docs = list(vs.docstore._dict.values())
        self.assertTrue(all(len(d.page_content) <= 700 for d in docs if d.metadata.get('detalle_id')))
        self.assertFalse(any('PROMO VENCIDA' in d.page_content for d in docs))
        self.assertEqual(sum(1 for d in docs if d.metadata.get('tipo') == 'correccion'), 1)
        self.assertEqual(sum(1 for d in docs if d.page_content == 'Nota cargada a mano sin detalle'), 1)
        self.agente.refresh_from_db()
        self.assertEqual(self.agente.contexto_estatico, 'resumen del auditor')
        self.assertEqual(self.agente.vectorstore_path, os.path.relpath(self.ruta, self.media))
        manifiesto = indice_atomico.leer_manifiesto(self.ruta)
        self.assertEqual((manifiesto['proveedor'], manifiesto['apikey_id']), (2, self.clave.id))

    def test_reconstruye_con_el_permiso_de_la_cuenta_del_agente(self):
        """Revisión 2026-12-08 (ronda 5, E): la reconstrucción corre con `ia_disponible.autorizar(perfil del agente,
        CANAL_VECTORIZAR)`, así con la clave de embeddings de la plataforma vale lo mismo que en el cron que vectoriza."""
        from agents_ai.providers import autorizacion
        from crm.models import DetalleAgentesAI
        vistos = []

        def construir(*args, **kwargs):
            permiso = autorizacion.permiso_actual()
            vistos.append((permiso.perfil_id, permiso.canal) if permiso else None)
            return None
        with mock.patch.object(DetalleAgentesAI, 'construir_indice', side_effect=construir):
            self.assertEqual(self.correr('--aplicar', '--agente', str(self.agente.id)), 2)
        self.assertEqual(vistos, [(self.perfil.pk, 'vectorizar')])
        self.assertIsNone(autorizacion.permiso_actual())

    def test_idempotente(self):
        self.correr('--aplicar')
        foto = _foto(self.tmp)
        self.assertEqual(self.correr('--aplicar'), 0)
        self.assertIn('Estado: al día', self.texto())
        self.assertIn('0 índice(s) por reconstruir, 0 reconstruido(s)', self.texto())
        self.assertEqual(_foto(self.tmp), foto)

    def test_sin_key_con_embeddings_no_toca_el_indice(self):
        self.agente.apikey.clear()
        antes = _foto(self.media)
        self.assertEqual(self.correr('--aplicar'), 2)
        self.assertIn('no tiene una key con embeddings', self.texto())
        self.assertEqual(_foto(self.media), antes)

    def test_agente_filtra(self):
        otro = AgentesIA.objects.create(perfil=self.perfil, nombre='Otro agente')
        self.correr('--agente', str(otro.id))
        self.assertIn('Otro agente', self.texto())
        self.assertNotIn('Agente viejo', self.texto())

    def test_respaldo_por_defecto_fuera_de_las_pruebas(self):
        self.assertEqual(script.leer_argumentos([]).respaldo_dir, '/home/fastchat/respaldos/rag')
        self.assertFalse(script.leer_argumentos([]).aplicar)
