"""Pruebas de `scripts/ejemplo_objetos.py` (datos de ejemplo de Objetos personalizados) sobre una SQLite en memoria.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_ejemplo_objetos
"""
import contextlib
import io
import json
import os
import shutil
import tempfile
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase  # noqa: E402

from scripts import ejemplo_objetos as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402


class EjemploObjetosTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        self.usuario = Usuario.objects.create_user(username='usuario_secreto_xyz', password='x', is_staff=True)
        self.otro = Usuario.objects.create_user(username='otro_usuario_abc', password='x', is_staff=True)
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.directorio = os.path.join(self.base, 'nuevo', 'objetos')

    def aplicar(self, usuario=None):
        return script.aplicar(usuario or self.usuario, self.directorio)

    def archivos(self):
        return os.listdir(self.directorio) if os.path.isdir(self.directorio) else []

    def test_las_definiciones_pasan_la_validacion_y_cumplen_el_pedido(self):
        definiciones = script.ejemplos()
        self.assertTrue(1 <= len(definiciones) <= 2)
        for definicion in definiciones:
            self.assertEqual(script.revisar(definicion), [])
            self.assertTrue(definicion['singular'].endswith('(ejemplo)'))
            self.assertTrue(definicion['plural'].endswith('(ejemplo)'))
            self.assertTrue(4 <= len(definicion['registros']) <= 6)

    def test_vista_previa_no_escribe(self):
        from objetos.models import CampoPersonalizado, ObjetoPersonalizado, RegistroPersonalizado
        salida = io.StringIO()
        with mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio), \
                mock.patch.object(script, 'preparar_django'), contextlib.redirect_stdout(salida):
            script.main(['--usuario', 'usuario_secreto_xyz'])
        self.assertIn('vista previa', salida.getvalue())
        self.assertEqual(ObjetoPersonalizado.objects.count(), 0)
        self.assertEqual(CampoPersonalizado.objects.count(), 0)
        self.assertEqual(RegistroPersonalizado.objects.count(), 0)
        self.assertFalse(os.path.exists(self.directorio))

    def test_no_imprime_el_nombre_de_usuario(self):
        salida = io.StringIO()
        with mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio), \
                mock.patch.object(script, 'preparar_django'), contextlib.redirect_stdout(salida):
            script.main(['--usuario', 'usuario_secreto_xyz', '--aplicar'])
        self.assertNotIn('usuario_secreto_xyz', salida.getvalue())
        self.assertIn('APLICADO', salida.getvalue())

    def test_aplicar_crea_objetos_campos_y_registros_validos(self):
        from objetos.models import ObjetoPersonalizado, RegistroPersonalizado
        ruta = self.aplicar()
        self.assertTrue(os.path.isfile(ruta))
        respaldo = json.load(open(ruta, encoding='utf-8'))
        self.assertTrue(respaldo['aplicado'])
        self.assertEqual(respaldo['usuario_id'], self.usuario.pk)
        objetos = ObjetoPersonalizado.objects.filter(usuario=self.usuario, status=True)
        self.assertEqual(sorted(respaldo['objetos']), sorted(objetos.values_list('pk', flat=True)))
        self.assertEqual(objetos.count(), len(script.ejemplos()))
        for objeto in objetos:
            self.assertTrue(objeto.nombre_singular.endswith('(ejemplo)'))
            self.assertTrue(objeto.campos_activos().exists())
            registros = RegistroPersonalizado.objects.filter(objeto=objeto, status=True)
            self.assertTrue(4 <= registros.count() <= 6)
            for registro in registros:
                _limpios, errores = objeto.validar_datos(registro.datos)
                self.assertEqual(errores, {})
            self.assertEqual(registros.first().usuario_creacion_id, self.usuario.pk)
        self.assertEqual(len(respaldo['registros']), RegistroPersonalizado.objects.count())

    def test_no_crea_contactos_ni_asociaciones(self):
        from objetos.models import AsociacionRegistro
        from whatsapp.models import Contacto
        self.aplicar()
        self.assertEqual(Contacto.objects.count(), 0)
        self.assertEqual(AsociacionRegistro.objects.count(), 0)

    def test_idempotente(self):
        from objetos.models import ObjetoPersonalizado, RegistroPersonalizado
        self.aplicar()
        total_objetos = ObjetoPersonalizado.objects.count()
        total_registros = RegistroPersonalizado.objects.count()
        archivos = self.archivos()
        self.assertIsNone(self.aplicar())
        self.assertEqual(ObjetoPersonalizado.objects.count(), total_objetos)
        self.assertEqual(RegistroPersonalizado.objects.count(), total_registros)
        self.assertEqual(self.archivos(), archivos)

    def test_otro_usuario_tiene_sus_propios_ejemplos_con_slug_distinto(self):
        from objetos.models import ObjetoPersonalizado
        self.aplicar()
        self.assertIsNotNone(self.aplicar(self.otro))
        slugs = list(ObjetoPersonalizado.objects.values_list('slug', flat=True))
        self.assertEqual(len(slugs), len(set(slugs)))
        self.assertEqual(ObjetoPersonalizado.objects.filter(usuario=self.otro).count(), len(script.ejemplos()))

    def test_error_a_mitad_no_deja_nada(self):
        from objetos.models import ObjetoPersonalizado, RegistroPersonalizado
        original = RegistroPersonalizado.save
        llamadas = []

        def falla(self_, *a, **k):
            llamadas.append(1)
            if len(llamadas) == 3:
                raise RuntimeError('falla simulada')
            return original(self_, *a, **k)

        with mock.patch.object(RegistroPersonalizado, 'save', falla), self.assertRaises(RuntimeError):
            self.aplicar()
        self.assertEqual(ObjetoPersonalizado.objects.count(), 0)
        self.assertEqual(RegistroPersonalizado.objects.count(), 0)
        self.assertEqual(self.archivos(), [])

    def test_no_dispara_automatizaciones_y_deja_la_senal_conectada(self):
        from automatizacion.models import (ACCION_ENVIAR_WHATSAPP, EVENTO_REGISTRO_CREADO, AccionAutomatizacion,
                                           Automatizacion, EjecucionAutomatizacion)
        from objetos.models import ObjetoPersonalizado, RegistroPersonalizado
        # La regla es del mismo dueño que los registros: una automatización solo corre con eventos de su organización.
        regla = Automatizacion.objects.create(usuario=self.usuario, nombre='Regla', evento=EVENTO_REGISTRO_CREADO,
                                              activo=True)
        AccionAutomatizacion.objects.create(automatizacion=regla, tipo=ACCION_ENVIAR_WHATSAPP, parametros={})
        self.aplicar()
        self.assertEqual(EjecucionAutomatizacion.objects.count(), 0)
        objeto = ObjetoPersonalizado.objects.filter(usuario=self.usuario).first()
        RegistroPersonalizado.objects.create(objeto=objeto, datos={})
        self.assertEqual(EjecucionAutomatizacion.objects.count(), 1)

    def test_revertir_borra_exactamente_lo_creado(self):
        from objetos.models import CampoPersonalizado, ObjetoPersonalizado, RegistroPersonalizado
        propio = ObjetoPersonalizado.objects.create(
            usuario=self.usuario, nombre_singular='Propio', nombre_plural='Propios', slug='propios')
        CampoPersonalizado.objects.create(objeto=propio, nombre='a', etiqueta='A')
        RegistroPersonalizado.objects.create(objeto=propio, datos={'a': 'x'})
        ruta = self.aplicar()
        resultado = script.revertir(ruta)
        self.assertEqual(resultado['objetos'], len(script.ejemplos()))
        self.assertEqual(list(ObjetoPersonalizado.objects.values_list('pk', flat=True)), [propio.pk])
        self.assertEqual(CampoPersonalizado.objects.count(), 1)
        self.assertEqual(RegistroPersonalizado.objects.count(), 1)
        self.assertIsNotNone(self.aplicar())

    def test_revertir_conserva_lo_que_el_usuario_agrego(self):
        from objetos.models import ObjetoPersonalizado, RegistroPersonalizado
        ruta = self.aplicar()
        objeto = ObjetoPersonalizado.objects.filter(usuario=self.usuario).order_by('pk').first()
        agregado = RegistroPersonalizado.objects.create(objeto=objeto, datos={'x': 1})
        resultado = script.revertir(ruta)
        self.assertEqual(resultado['objetos_conservados'], 1)
        self.assertEqual(resultado['objetos'], len(script.ejemplos()) - 1)
        self.assertEqual(list(RegistroPersonalizado.objects.values_list('pk', flat=True)), [agregado.pk])
        self.assertTrue(ObjetoPersonalizado.objects.filter(pk=objeto.pk).exists())

    def test_revertir_un_respaldo_no_aplicado_no_borra(self):
        from objetos.models import ObjetoPersonalizado
        ruta = self.aplicar()
        respaldo = json.load(open(ruta, encoding='utf-8'))
        respaldo['aplicado'] = False
        json.dump(respaldo, open(ruta, 'w', encoding='utf-8'))
        self.assertIsNone(script.revertir(ruta))
        self.assertEqual(ObjetoPersonalizado.objects.count(), len(script.ejemplos()))

    def test_revertir_ignora_ids_ajenos_al_respaldo(self):
        from objetos.models import ObjetoPersonalizado
        ruta = self.aplicar()
        ajeno = ObjetoPersonalizado.objects.create(
            usuario=self.usuario, nombre_singular='Ajeno', nombre_plural='Ajenos', slug='ajenos')
        respaldo = json.load(open(ruta, encoding='utf-8'))
        respaldo['objetos'].append(ajeno.pk)
        json.dump(respaldo, open(ruta, 'w', encoding='utf-8'))
        script.revertir(ruta)
        self.assertTrue(ObjetoPersonalizado.objects.filter(pk=ajeno.pk).exists())
