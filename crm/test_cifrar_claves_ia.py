"""Clave API y contraseña de `ApiKeyIA` cifradas en la base (crm 0075 y 0076). Base SQLite en memoria y claves falsas:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_cifrar_claves_ia
"""
import hashlib
import hmac
import importlib
import os
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django import forms  # noqa: E402
from django.conf import settings  # noqa: E402
from django.contrib import admin  # noqa: E402
from django.core import checks  # noqa: E402
from django.db import connection  # noqa: E402
from django.db.migrations.executor import MigrationExecutor  # noqa: E402
from django.test import TestCase, TransactionTestCase, override_settings  # noqa: E402

from cryptography.fernet import Fernet  # noqa: E402

from agents_ai import generacion_imagen, generacion_video  # noqa: E402
from agents_ai.providers import get_provider  # noqa: E402
from core import crypto  # noqa: E402
from core.crypto import ClaveNoDescifrada, EncryptedTextField, decrypt_text, descifrado_fallido, encrypt_text  # noqa: E402
from crm import claves_defecto, topes_ia, view_centro_ia_hermanas  # noqa: E402
from crm.forms import ApiKeyIAForm  # noqa: E402
from crm.models import ApiKeyIA, claves_sin_descifrar, huella_clave  # noqa: E402

_entorno = {}
SECRETO = 'sk-PRUEBA-FALSA-CIFRADO-NO-REAL-0000-wxyz'
OTRO = 'sk-PRUEBA-FALSA-OTRA-CLAVE-NO-REAL-1111-abcd'
CONTRASENA = 'contrasena-falsa-9876'
ANTES = ('crm', '0075_apikeyia_cifrar_claves')
DESPUES = ('crm', '0076_apikeyia_cifrar_datos')
INICIAL = ('crm', '0074_apikeyia_modelo_video')
datos = importlib.import_module('crm.migrations.0076_apikeyia_cifrar_datos')
PREFIJO_RARO = 'gAAAAA' + 'ñ' * 60
AJENO = Fernet(Fernet.generate_key()).encrypt(b'clave-de-otra-secret-key').decode('ascii')


def huella_esperada(texto):
    clave = hashlib.sha256(b'apikeyia-huella:' + settings.SECRET_KEY.encode('utf-8')).digest()
    return hmac.new(clave, texto.encode('utf-8'), hashlib.sha256).hexdigest()


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def crudo(pk, campo='descripcion'):
    with connection.cursor() as cursor:
        cursor.execute(f'SELECT {campo} FROM crm_apikeyia WHERE id = %s', [pk])
        return cursor.fetchone()[0]


def escribir_crudo(pk, **valores):
    with connection.cursor() as cursor:
        for campo, valor in valores.items():
            cursor.execute(f'UPDATE crm_apikeyia SET {campo} = %s WHERE id = %s', [valor, pk])


def clave(**extra):
    valores = {'proveedor': 9, 'modelo': 'image-01', 'descripcion': SECRETO, 'perfil': None, 'es_global': True,
               'alias': 'Plataforma'}
    valores.update(extra)
    return ApiKeyIA.objects.create(**valores)


class CifradoEnBaseTest(TestCase):
    def test_la_clave_y_la_contrasena_quedan_cifradas_y_se_leen_en_claro(self):
        k = clave(contrasena=CONTRASENA)
        for campo, claro in (('descripcion', SECRETO), ('contrasena', CONTRASENA)):
            valor = crudo(k.pk, campo)
            self.assertNotEqual(valor, claro)
            self.assertNotIn(claro, valor)
            self.assertTrue(valor.startswith('gAAAAA'))
        leida = ApiKeyIA.objects.get(pk=k.pk)
        self.assertEqual(leida.descripcion, SECRETO)
        self.assertEqual(leida.contrasena, CONTRASENA)
        self.assertEqual(ApiKeyIA.objects.filter(pk=k.pk).values_list('descripcion', flat=True).get(), SECRETO)

    def test_la_huella_es_un_hmac_con_clave_derivada_y_sigue_a_la_clave(self):
        k = clave()
        self.assertEqual(ApiKeyIA.objects.get(pk=k.pk).descripcion_huella, huella_esperada(SECRETO))
        self.assertNotEqual(huella_clave(SECRETO), hashlib.sha256(SECRETO.encode('utf-8')).hexdigest())
        k.descripcion = OTRO
        k.save(update_fields=['descripcion'])
        self.assertEqual(ApiKeyIA.objects.get(pk=k.pk).descripcion_huella, huella_clave(OTRO))
        self.assertEqual(huella_clave(''), '')
        self.assertEqual(huella_clave(None), '')

    def test_una_clave_vacia_queda_vacia_y_exclude_vacio_la_sigue_quitando(self):
        llena, vacia = clave(), clave(descripcion='', alias='Vacía')
        self.assertEqual(crudo(vacia.pk), '')
        self.assertEqual(ApiKeyIA.objects.get(pk=vacia.pk).descripcion_huella, '')
        self.assertIsNone(crudo(llena.pk, 'contrasena'))
        ids = set(ApiKeyIA.objects.exclude(descripcion='').exclude(descripcion__isnull=True).values_list('id', flat=True))
        self.assertEqual(ids, {llena.pk})

    def test_filtrar_por_el_valor_ya_no_sirve_y_por_la_huella_si(self):
        k = clave()
        self.assertFalse(ApiKeyIA.objects.filter(descripcion=SECRETO).exists())
        self.assertEqual(list(ApiKeyIA.objects.filter(descripcion_huella=huella_clave(SECRETO))), [k])

    def test_una_clave_de_255_caracteres_cabe_cifrada(self):
        larga = 'k' * 255
        k = clave(descripcion=larga)
        self.assertGreater(len(crudo(k.pk)), 255)
        self.assertEqual(ApiKeyIA.objects.get(pk=k.pk).descripcion, larga)
        self.assertEqual(ApiKeyIA._meta.get_field('descripcion').get_internal_type(), 'TextField')

    def test_las_lecturas_por_relacion_tambien_descifran(self):
        respaldo = clave(alias='Respaldo')
        k = clave(descripcion=OTRO, clave_respaldo=respaldo)
        self.assertEqual(ApiKeyIA.objects.filter(pk=k.pk).values('clave_respaldo__descripcion').get(),
                         {'clave_respaldo__descripcion': SECRETO})

    def test_ultimos_4_ver_clave_y_formulario_igual_que_antes(self):
        k = ApiKeyIA.objects.get(pk=clave().pk)
        self.assertEqual(claves_defecto.ultimos(k), 'wxyz')
        self.assertNotIn(SECRETO, str(claves_defecto.describir(k)))
        form = ApiKeyIAForm(instance=k, ver=True)
        self.assertIsInstance(form.fields['descripcion'].widget, forms.TextInput)
        self.assertIsInstance(form.fields['contrasena'].widget, forms.TextInput)
        self.assertEqual(form.fields['descripcion'].max_length, 255)
        self.assertEqual(form.initial['descripcion'], SECRETO)
        html = str(form['descripcion'])
        self.assertIn('type="text"', html)
        self.assertIn('maxlength="255"', html)
        self.assertIn('maxlength="100"', str(form['contrasena']))

    def test_str_y_admin_no_muestran_la_clave(self):
        k = clave(contrasena=CONTRASENA)
        self.assertNotIn(SECRETO, str(k))
        self.assertNotIn(CONTRASENA, str(k))
        modelo_admin = admin.site._registry.get(ApiKeyIA)
        if modelo_admin is not None:
            visibles = {*modelo_admin.get_list_display(None), *modelo_admin.get_fields(None, k)}
            self.assertFalse(visibles & {'descripcion', 'contrasena'})


class HermanaExistenteTest(TestCase):
    def test_encuentra_la_hermana_con_la_misma_clave_y_no_otra(self):
        origen = clave()
        hermana = clave(modelo='MiniMax-H3-Lite', alias='Video')
        clave(modelo='MiniMax-H3-Lite', descripcion=OTRO, alias='Otra')
        self.assertEqual(view_centro_ia_hermanas._hermana_existente(origen, 'MiniMax-H3-Lite'), hermana)
        self.assertIsNone(view_centro_ia_hermanas._hermana_existente(origen, 'MiniMax-H3'))

    def test_si_la_hermana_cambia_de_clave_ya_no_es_hermana(self):
        origen = clave()
        hermana = clave(modelo='MiniMax-H3-Lite', alias='Video')
        hermana.descripcion = OTRO
        hermana.save()
        self.assertIsNone(view_centro_ia_hermanas._hermana_existente(origen, 'MiniMax-H3-Lite'))

    def test_una_huella_que_no_corresponde_no_basta(self):
        origen = clave()
        falsa = clave(modelo='MiniMax-H3-Lite', descripcion=OTRO, alias='Otra')
        escribir_crudo(falsa.pk, descripcion_huella=huella_clave(SECRETO))
        self.assertIsNone(view_centro_ia_hermanas._hermana_existente(origen, 'MiniMax-H3-Lite'))


class ChequeosTest(TestCase):
    def test_run_checks_sin_errores(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])

    def test_el_modelo_y_las_migraciones_de_apikeyia_coinciden(self):
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        from django.apps import apps
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        cambios = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(apps)).changes(
            graph=cargador.graph, trim_to_apps={'crm'})
        operaciones = [op for m in cambios.get('crm', []) for op in m.operations
                       if getattr(op, 'model_name', getattr(op, 'name', '')).lower() == 'apikeyia']
        self.assertEqual(operaciones, [])


class MigracionDeDatosTest(TransactionTestCase):
    """0076 con `MigrationExecutor` sobre la base SQLite en memoria de la prueba (nunca la real)."""

    def migrar(self, destino):
        ejecutor = MigrationExecutor(connection)
        ejecutor.loader.build_graph()
        ejecutor.migrate([destino])
        return ejecutor

    def filas_en_claro(self):
        """Dos claves guardadas como antes del cambio: texto en claro y sin huella."""
        a, b = clave(contrasena=CONTRASENA), clave(descripcion='', alias='Vacía')
        escribir_crudo(a.pk, descripcion=SECRETO, contrasena=CONTRASENA, descripcion_huella='')
        escribir_crudo(b.pk, descripcion='', descripcion_huella='')
        return a, b

    def tearDown(self):
        self.migrar(DESPUES)

    def test_cifra_llena_la_huella_es_idempotente_y_la_reversa_descifra(self):
        self.migrar(ANTES)
        a, b = self.filas_en_claro()
        self.assertEqual(crudo(a.pk), SECRETO)

        ejecutor = self.migrar(DESPUES)
        cifrada, contrasena = crudo(a.pk), crudo(a.pk, 'contrasena')
        self.assertTrue(cifrada.startswith('gAAAAA'))
        self.assertTrue(contrasena.startswith('gAAAAA'))
        self.assertEqual(crudo(a.pk, 'descripcion_huella'), huella_clave(SECRETO))
        self.assertEqual((crudo(b.pk), crudo(b.pk, 'descripcion_huella'), crudo(b.pk, 'contrasena')), ('', '', None))
        self.assertEqual(ApiKeyIA.objects.get(pk=a.pk).descripcion, SECRETO)

        estado = ejecutor.loader.project_state(DESPUES)
        with connection.schema_editor() as editor:
            datos.cifrar(estado.apps, editor)
        self.assertEqual((crudo(a.pk), crudo(a.pk, 'contrasena')), (cifrada, contrasena))

        self.migrar(ANTES)
        self.assertEqual((crudo(a.pk), crudo(a.pk, 'contrasena')), (SECRETO, CONTRASENA))
        self.assertEqual(crudo(b.pk), '')
        with connection.schema_editor() as editor:
            datos.descifrar(ejecutor.loader.project_state(ANTES).apps, editor)
        self.assertEqual(crudo(a.pk), SECRETO)

    def test_una_fila_con_parte_cifrada_y_parte_en_claro(self):
        self.migrar(ANTES)
        a, _b = self.filas_en_claro()
        escribir_crudo(a.pk, descripcion=encrypt_text(SECRETO))
        self.migrar(DESPUES)
        self.assertEqual(ApiKeyIA.objects.get(pk=a.pk).descripcion, SECRETO)
        self.assertEqual(ApiKeyIA.objects.get(pk=a.pk).contrasena, CONTRASENA)
        self.assertTrue(crudo(a.pk, 'contrasena').startswith('gAAAAA'))
        self.assertEqual(crudo(a.pk, 'descripcion_huella'), huella_clave(SECRETO))

    def test_un_token_que_no_se_puede_descifrar_detiene_todo_sin_cambios(self):
        self.migrar(ANTES)
        a, b = self.filas_en_claro()
        escribir_crudo(b.pk, descripcion=AJENO)
        with self.assertRaises(RuntimeError) as error:
            self.migrar(DESPUES)
        self.assertNotIn(AJENO, str(error.exception))
        self.assertEqual((crudo(a.pk), crudo(a.pk, 'descripcion_huella')), (SECRETO, ''))
        self.assertNotIn(DESPUES, MigrationExecutor(connection).loader.applied_migrations)
        escribir_crudo(b.pk, descripcion='')

    def test_un_texto_que_solo_empieza_por_gAAAAA_se_cifra(self):
        self.migrar(ANTES)
        a, _b = self.filas_en_claro()
        parecido = 'gAAAAA' + 'x' * 80
        escribir_crudo(a.pk, descripcion=PREFIJO_RARO, contrasena=parecido)
        self.migrar(DESPUES)
        self.assertNotEqual(crudo(a.pk), PREFIJO_RARO)
        self.assertNotEqual(crudo(a.pk, 'contrasena'), parecido)
        leida = ApiKeyIA.objects.get(pk=a.pk)
        self.assertEqual((leida.descripcion, leida.contrasena), (PREFIJO_RARO, parecido))
        self.assertEqual(leida.descripcion_huella, huella_clave(PREFIJO_RARO))

    def test_la_reversa_no_recorta_un_texto_que_no_cabe(self):
        a = clave(contrasena=CONTRASENA)
        escribir_crudo(a.pk, descripcion=encrypt_text('k' * 256))
        cifrada = crudo(a.pk)
        with self.assertRaises(RuntimeError) as error:
            self.migrar(ANTES)
        self.assertIn(f'ApiKeyIA {a.pk}', str(error.exception))
        self.assertEqual((crudo(a.pk), crudo(a.pk, 'contrasena')[:6]), (cifrada, 'gAAAAA'))
        self.assertIn(DESPUES, MigrationExecutor(connection).loader.applied_migrations)
        escribir_crudo(a.pk, descripcion=encrypt_text(SECRETO))

    def test_vuelta_completa_hasta_0074_y_de_nuevo(self):
        a = clave(contrasena=CONTRASENA)
        self.migrar(INICIAL)
        with connection.cursor() as cursor:
            columnas = [c.name for c in connection.introspection.get_table_description(cursor, 'crm_apikeyia')]
        self.assertNotIn('descripcion_huella', columnas)
        self.assertEqual((crudo(a.pk), crudo(a.pk, 'contrasena')), (SECRETO, CONTRASENA))
        self.migrar(DESPUES)
        self.assertTrue(crudo(a.pk).startswith('gAAAAA'))
        self.assertEqual(ApiKeyIA.objects.get(pk=a.pk).descripcion, SECRETO)
        self.assertEqual(ApiKeyIA.objects.get(pk=a.pk).descripcion_huella, huella_clave(SECRETO))


class ValoresRarosTest(TestCase):
    """M1: un valor con forma de token que no se descifra nunca se guarda en claro ni rompe la lectura."""

    def test_encrypt_text_solo_deja_pasar_un_token_bien_formado(self):
        for valor in (PREFIJO_RARO, 'gAAAAA' + 'x' * 80, 'gAAAAA' + 'A' * 100):
            cifrado = encrypt_text(valor)
            self.assertNotEqual(cifrado, valor)
            self.assertEqual(decrypt_text(cifrado), valor)
        propio = encrypt_text(SECRETO)
        self.assertEqual(encrypt_text(propio), propio)
        self.assertEqual(encrypt_text(AJENO), AJENO)

    def test_decrypt_text_devuelve_tal_cual_lo_que_no_descifra(self):
        for valor in (PREFIJO_RARO, 'gAAAAA' + 'x' * 80, AJENO):
            self.assertEqual(decrypt_text(valor), valor)

    def test_guardar_un_valor_raro_no_tumba_las_lecturas(self):
        k = clave(descripcion=PREFIJO_RARO, contrasena=PREFIJO_RARO)
        self.assertTrue(crudo(k.pk).isascii())
        self.assertNotEqual(crudo(k.pk), PREFIJO_RARO)
        self.assertEqual(ApiKeyIA.objects.get(pk=k.pk).descripcion, PREFIJO_RARO)
        self.assertIn(k, list(ApiKeyIA.objects.filter(status=True)))

    def test_un_valor_raro_ya_guardado_en_claro_tampoco_tumba_las_lecturas(self):
        k = clave()
        escribir_crudo(k.pk, descripcion=PREFIJO_RARO, contrasena=PREFIJO_RARO)
        self.assertEqual(ApiKeyIA.objects.get(pk=k.pk).descripcion, PREFIJO_RARO)
        self.assertEqual(len(list(ApiKeyIA.objects.filter(status=True))), 1)


class ClaveNoDescifradaTest(TestCase):
    """M2: una clave que sigue cifrada al leerla no se manda al proveedor ni se apaga como credencial mala."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.k = clave(proveedor=3, modelo='gpt-4o-mini', alias='Ajena')
        escribir_crudo(self.k.pk, descripcion=AJENO)
        self.k = ApiKeyIA.objects.get(pk=self.k.pk)

    def test_descifrado_fallido(self):
        self.assertTrue(descifrado_fallido(self.k.descripcion))
        self.assertFalse(descifrado_fallido(SECRETO))
        self.assertFalse(descifrado_fallido(''))
        self.assertFalse(descifrado_fallido(None))

    def test_los_providers_no_construyen_el_cliente(self):
        for proveedor in (2, 3, 4, 9):
            with self.assertRaises(ClaveNoDescifrada):
                get_provider(proveedor).get_llm(self.k.descripcion, 'gpt-4o-mini', 100)
            with self.assertRaises(ClaveNoDescifrada):
                get_provider(proveedor).get_embeddings(apikey=self.k.descripcion)

    def test_imagenes_y_video_no_llaman_al_proveedor(self):
        self.k.proveedor, self.k.modelo = 9, 'image-01'
        with mock.patch('requests.post') as post, mock.patch('requests.request') as pedir:
            with self.assertRaises(generacion_imagen.ErrorImagen) as imagen:
                generacion_imagen.solicitar_imagenes(self.k, 'una taza')
            with self.assertRaises(generacion_video.ErrorVideo) as video:
                generacion_video._pedir('GET', self.k, 'query/video_generation')
        self.assertEqual((imagen.exception.categoria, video.exception.categoria),
                         ('clave_no_descifrada', 'clave_no_descifrada'))
        post.assert_not_called()
        pedir.assert_not_called()
        self.assertNotIn('clave_no_descifrada', generacion_imagen.CLASE_POR_CATEGORIA)

    def test_un_401_con_la_clave_sin_descifrar_no_la_apaga(self):
        error = Exception('Error code: 401 - Incorrect API key provided')
        for falla in (error, ClaveNoDescifrada()):
            r = topes_ia.registrar_error_de_clave(self.k, falla, origen='prueba', forzar='credencial')
            self.assertEqual((r.clase, r.efecto), ('desconocido', topes_ia.EFECTO_SIN_CAMBIO))
        self.assertTrue(ApiKeyIA.objects.get(pk=self.k.pk).estado)

    def test_un_401_con_la_clave_descifrada_si_la_apaga(self):
        buena = clave(proveedor=3, modelo='gpt-4o-mini', alias='Buena', descripcion=OTRO)
        r = topes_ia.registrar_error_de_clave(buena, Exception('Error code: 401 - Incorrect API key provided'),
                                              origen='prueba', forzar='credencial')
        self.assertEqual(r.efecto, topes_ia.EFECTO_DESACTIVADA)
        self.assertFalse(ApiKeyIA.objects.get(pk=buena.pk).estado)


class HuellaSinSaveTest(TestCase):
    """B1: la huella sigue a la clave también en update, bulk_update y bulk_create."""

    def test_update(self):
        k = clave()
        self.assertEqual(ApiKeyIA.objects.filter(pk=k.pk).update(descripcion=OTRO), 1)
        leida = ApiKeyIA.objects.get(pk=k.pk)
        self.assertEqual((leida.descripcion, leida.descripcion_huella), (OTRO, huella_clave(OTRO)))
        self.assertTrue(crudo(k.pk).startswith('gAAAAA'))
        from django.db.models import F
        with self.assertRaises(TypeError):
            ApiKeyIA.objects.filter(pk=k.pk).update(descripcion=F('alias'))

    def test_update_por_un_manager_relacionado(self):
        respaldo = clave(alias='Respaldo')
        clave(clave_respaldo=respaldo, alias='Principal')
        respaldo.respaldo_de.update(descripcion=OTRO)
        self.assertEqual(ApiKeyIA.objects.get(alias='Principal').descripcion_huella, huella_clave(OTRO))

    def test_bulk_create_y_bulk_update(self):
        nuevas = ApiKeyIA.objects.bulk_create([ApiKeyIA(proveedor=3, descripcion=SECRETO, alias='a'),
                                               ApiKeyIA(proveedor=3, descripcion=OTRO, alias='b')])
        self.assertEqual({k.descripcion_huella for k in ApiKeyIA.objects.all()}, {huella_clave(SECRETO), huella_clave(OTRO)})
        a = ApiKeyIA.objects.get(alias='a')
        a.descripcion = OTRO
        ApiKeyIA.objects.bulk_update([a], ['descripcion'])
        self.assertEqual(ApiKeyIA.objects.get(alias='a').descripcion_huella, huella_clave(OTRO))
        self.assertEqual(len(nuevas), 2)


class ChequeoSinDescifrarTest(TestCase):
    """B5: cuenta sin mostrar valores."""

    def test_cuenta_cada_caso(self):
        bien, ajena, en_claro, sin_huella = clave(), clave(alias='x'), clave(alias='y'), clave(alias='z')
        clave(descripcion='', alias='vacía')
        escribir_crudo(ajena.pk, descripcion=AJENO)
        escribir_crudo(en_claro.pk, descripcion=SECRETO)
        escribir_crudo(sin_huella.pk, descripcion_huella='')
        cuenta = claves_sin_descifrar()
        self.assertEqual(cuenta, {'filas': 5, 'no_se_descifran': 1, 'en_claro': 1, 'huella_distinta': 1})
        self.assertNotIn(SECRETO, repr(cuenta))
        self.assertTrue(bien.pk)


class RotarSecretKeyTest(TestCase):
    """MEDIA 1 (v3): guardar con otra SECRET_KEY no vuelve a cifrar el token; al volver a la clave anterior se recupera.
    Vale para todo EncryptedTextField (WhatsApp, Meta, TikTok, LinkedIn, YouTube)."""

    def tearDown(self):
        crypto._FERNET = crypto._CLAVE_HUELLA = None

    def con_otra_clave(self):
        crypto._FERNET = crypto._CLAVE_HUELLA = None
        return override_settings(SECRET_KEY='otra-secret-key-de-prueba-B-0123456789abcdef')

    def test_save_con_la_clave_b_y_volver_a_la_a(self):
        k = clave(contrasena=CONTRASENA)
        cifrada, huella = crudo(k.pk), crudo(k.pk, 'descripcion_huella')
        with self.con_otra_clave():
            leida = ApiKeyIA.objects.get(pk=k.pk)
            self.assertTrue(descifrado_fallido(leida.descripcion))
            leida.alias = 'Editada con la clave B'
            leida.save()
            self.assertEqual(crudo(k.pk), cifrada)
            self.assertEqual(crudo(k.pk, 'descripcion_huella'), huella)
        crypto._FERNET = crypto._CLAVE_HUELLA = None
        vuelta = ApiKeyIA.objects.get(pk=k.pk)
        self.assertEqual((vuelta.descripcion, vuelta.contrasena, vuelta.alias),
                         (SECRETO, CONTRASENA, 'Editada con la clave B'))

    def test_cualquier_campo_cifrado(self):
        campo = EncryptedTextField()
        token = campo.get_prep_value('token-de-whatsapp-de-prueba')
        with self.con_otra_clave():
            self.assertEqual(campo.get_prep_value(campo.from_db_value(token, None, None)), token)
        crypto._FERNET = None
        self.assertEqual(campo.from_db_value(token, None, None), 'token-de-whatsapp-de-prueba')


class LlamadasDirectasTest(TestCase):
    """BAJA 1 (v3): los sitios que arman el cliente a mano tampoco mandan una clave sin descifrar."""

    def clave_ajena(self, proveedor=2):
        return SimpleNamespace(id=1, pk=1, proveedor=proveedor, modelo='', descripcion=AJENO, estado=True, alias='x')

    def test_validar_apikey(self):
        from agents_ai.ai_actions.base import validar_apikey
        with self.assertRaises(ClaveNoDescifrada):
            validar_apikey(self.clave_ajena())
        self.assertEqual(validar_apikey(SimpleNamespace(descripcion=SECRETO, estado=True)), SECRETO)

    def test_imagen_del_chat_de_prueba(self):
        from crm import view_chat_agente
        with mock.patch.object(view_chat_agente, '_leer_base64') as leer:
            with self.assertRaises(ClaveNoDescifrada):
                view_chat_agente._analizar_imagen('/no/existe.jpg', 'x.jpg', '', self.clave_ajena(), 'gemini', None)
        leer.assert_not_called()

    def test_imagen_del_webservice(self):
        from crm import api_ia
        archivo = mock.MagicMock()
        with self.assertRaises(ClaveNoDescifrada):
            api_ia._procesar_imagen('hola', archivo, None, self.clave_ajena(), 'gemini', 'gemini-2.5-flash')
        archivo.read.assert_not_called()

    def test_auditor(self):
        from agents_ai.agentes import auditor
        for proveedor in (2, 3, 4):
            with mock.patch('langchain_google_genai.ChatGoogleGenerativeAI') as gemini, \
                    mock.patch('langchain_community.chat_models.ChatOpenAI') as openai:
                with self.assertRaises(ClaveNoDescifrada):
                    auditor._invocar_llm(self.clave_ajena(proveedor), 'prompt')
            gemini.assert_not_called()
            openai.assert_not_called()

    def test_voz(self):
        from voz import services
        k = clave(proveedor=2, modelo='gemini-2.5-flash', alias='Voz')
        escribir_crudo(k.pk, descripcion=AJENO)
        services._llm = None
        with mock.patch('google.generativeai.configure') as configurar:
            with self.assertRaises(ClaveNoDescifrada):
                services._cargar_llm()
        configurar.assert_not_called()
        self.assertIsNone(services._llm)


class HuellaConClaveSinDescifrarTest(TestCase):
    """BAJA 1 (v4): con una clave que sigue cifrada, save, update, bulk_update y bulk_create no tocan la huella."""

    def test_save_update_y_bulk(self):
        k = clave()
        huella = huella_clave(SECRETO)
        ApiKeyIA.objects.filter(pk=k.pk).update(descripcion=AJENO)
        self.assertEqual(crudo(k.pk, 'descripcion_huella'), huella)
        leida = ApiKeyIA.objects.get(pk=k.pk)
        self.assertTrue(descifrado_fallido(leida.descripcion))
        leida.save(update_fields=['descripcion'])
        self.assertEqual(crudo(k.pk, 'descripcion_huella'), huella)
        ApiKeyIA.objects.bulk_update([leida], ['descripcion'])
        self.assertEqual(crudo(k.pk, 'descripcion_huella'), huella)
        nueva, = ApiKeyIA.objects.bulk_create([ApiKeyIA(proveedor=3, descripcion=AJENO, alias='nueva')])
        self.assertEqual(ApiKeyIA.objects.get(alias='nueva').descripcion_huella, '')


class FormaDeTokenTest(TestCase):
    """BAJA 2 (v4): solo cuenta como token un base64url limpio; con otros caracteres se cifra."""

    def test_caracteres_fuera_de_base64url(self):
        self.assertTrue(crypto._forma_de_token(AJENO))
        for sucio in (AJENO[:40] + '!' + AJENO[40:], AJENO[:40] + ' ' + AJENO[40:], AJENO[:40] + '.' + AJENO[40:],
                      AJENO + '===', AJENO.replace('-', '+')[:len(AJENO)] if '-' in AJENO else AJENO[:40] + '+' + AJENO[40:]):
            self.assertFalse(crypto._forma_de_token(sucio), sucio[:8])
            self.assertNotEqual(encrypt_text(sucio), sucio)
            self.assertEqual(decrypt_text(encrypt_text(sucio)), sucio)
