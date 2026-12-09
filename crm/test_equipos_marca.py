"""Pruebas de "Equipos de marca" (lote A): migración 0072, permisos y alcance por marca, herencia en vivo, historial,
importar y exportar, pantallas del administrador y de la marca, y los scripts de base inicial y de menú. SQLite en
memoria, nunca red real:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_equipos_marca
"""
import io
import json
import os
import tempfile
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth.models import Group  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.db import IntegrityError, transaction  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import equipos_marca as eq, equipos_marca_base as inicial  # noqa: E402
from crm.models import (AjusteExpertoMarca, ApiKeyIA, ConsumoTokenIA, EquipoMarca, ExpertoMarca, MarcaEquipo,  # noqa: E402
                        PerfilNegocioIA, RevisionEquipoMarca, TopeConsumoIA)
from seguridad import perfiles  # noqa: E402
from seguridad.models import GroupModulo, Modulo, ModuloGrupo  # noqa: E402
from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp  # noqa: E402

_entorno = {}
LISTA = '/crm/equipos-marca/'
EQUIPO = '/crm/equipos-marca/equipo/'
MARCA = '/crm/mi-equipo-de-marca/'
CLAVE_SECRETA = 'sk-SECRETA-1234567890-abcdWXYZ'


def eq_pestanas():
    from crm.view_mi_equipo_marca import PESTANAS
    return PESTANAS


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def crear_base_inicial(**extra):
    base = EquipoMarca.objects.create(nombre=inicial.NOMBRE_BASE, descripcion=inicial.DESCRIPCION_BASE,
                                      instrucciones=inicial.INSTRUCCIONES_BASE, estado='publicada', version=3,
                                      predeterminada=True, **extra)
    for orden, datos in enumerate(inicial.EXPERTOS, 1):
        ExpertoMarca.objects.create(equipo=base, orden=orden, **datos)
    return base


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = Usuario.objects.create(username='root', email='root@ejemplo.com', is_staff=True, is_superuser=True)
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.supervisor = Usuario.objects.create(username='supervisor', email='sup@ejemplo.com', is_staff=True)
        cls.asesor = Usuario.objects.create(username='asesor', email='ase@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.sesion = SesionWhatsApp.objects.create(nombre='Café Aurora', proveedor='instagram', estado='conectado',
                                                   usuario=cls.dueno, session_id='ig-aurora')
        cls.sesion_ajena = SesionWhatsApp.objects.create(nombre='Otra marca', proveedor='instagram', estado='conectado',
                                                         usuario=cls.ajeno, session_id='ig-otra')
        PerfilSesionWhatsApp.objects.create(sesion=cls.sesion, usuario=cls.supervisor, rol='supervisor')
        PerfilSesionWhatsApp.objects.create(sesion=cls.sesion, usuario=cls.asesor, rol='asesor')
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.dueno, nombre_empresa='Café Aurora')
        cls.perfil_ajeno = PerfilNegocioIA.objects.create(usuario=cls.ajeno, nombre_empresa='Otra marca')
        cls.clave_plataforma = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=CLAVE_SECRETA,
                                                       alias='Gemini plataforma', proveedor=2)
        cls.clave_propia = ApiKeyIA.objects.create(perfil=cls.perfil, descripcion='sk-propia-0000111122223333',
                                                   alias='Mi clave', proveedor=3)
        cls.clave_ajena = ApiKeyIA.objects.create(perfil=cls.perfil_ajeno, descripcion='sk-ajena-9999888877776666',
                                                  alias='Clave ajena', proveedor=3)

    def setUp(self):
        cache.clear()
        self.base = crear_base_inicial()


class MigracionTest(TestCase):
    def test_la_migracion_coincide_con_los_modelos_y_solo_crea_las_cinco_tablas(self):
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        detector = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(django.apps.apps))
        cambios = detector.changes(graph=cargador.graph)
        self.assertNotIn('crm', cambios)
        migracion = cargador.get_migration('crm', '0072_equipos_marca')
        crear = [op for op in migracion.operations if op.__class__.__name__ == 'CreateModel']
        self.assertEqual(sorted(op.name for op in crear),
                         ['AjusteExpertoMarca', 'EquipoMarca', 'ExpertoMarca', 'MarcaEquipo', 'RevisionEquipoMarca'])
        otras = {op.__class__.__name__ for op in migracion.operations} - {'CreateModel', 'AddConstraint'}
        self.assertEqual(otras, set())
        self.assertEqual(migracion.dependencies[-1], ('crm', '0071_apikeyia_proveedor_minimax'))


class ModelosTest(Base):
    def test_una_sola_base_predeterminada_y_un_solo_equipo_por_marca(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            EquipoMarca.objects.create(nombre='Otra', predeterminada=True)
        MarcaEquipo.objects.create(perfil=self.perfil, equipo=self.base)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MarcaEquipo.objects.create(perfil=self.perfil, equipo=self.base)

    def test_un_rol_no_se_repite_en_la_base_pero_se_puede_volver_a_crear_si_se_desactivo(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ExpertoMarca.objects.create(equipo=self.base, rol='redactor', nombre='X', cargo='Y')
        ExpertoMarca.objects.filter(equipo=self.base, rol='redactor').update(status=False)
        ExpertoMarca.objects.create(equipo=self.base, rol='redactor', nombre='X', cargo='Y')

    def test_los_nombres_de_restricciones_no_pasan_de_30_caracteres(self):
        for modelo in (EquipoMarca, ExpertoMarca, MarcaEquipo, AjusteExpertoMarca, RevisionEquipoMarca):
            for restriccion in modelo._meta.constraints:
                self.assertLessEqual(len(restriccion.name), 30, restriccion.name)

    def test_la_base_inicial_no_fija_modelos(self):
        self.assertEqual({e['modelo'] for e in inicial.EXPERTOS}, {''})

    def test_la_base_inicial_tiene_siete_especialistas_con_limites(self):
        self.assertEqual(len(inicial.EXPERTOS), 7)
        for datos in inicial.EXPERTOS:
            self.assertTrue(datos['limites'], datos['rol'])
            self.assertTrue(eq.ROL_VALIDO.match(datos['rol']))
            self.assertTrue(eq.ICONO_VALIDO.match(datos['icono']), datos['icono'])


class PermisosTest(Base):
    def test_cada_usuario_ve_su_marca_y_su_rol(self):
        self.assertEqual(eq.marca_del_usuario(self.dueno), (self.perfil, 'dueno'))
        self.assertEqual(eq.marca_del_usuario(self.supervisor), (self.perfil, 'supervisor'))
        self.assertEqual(eq.marca_del_usuario(self.asesor), (self.perfil, 'asesor'))
        self.assertEqual(eq.marca_del_usuario(self.ajeno), (self.perfil_ajeno, 'dueno'))

    def test_quien_ajusta_es_el_dueno_o_el_supervisor_de_esa_marca(self):
        self.assertTrue(eq.puede_ajustar(self.dueno, self.perfil))
        self.assertTrue(eq.puede_ajustar(self.supervisor, self.perfil))
        self.assertTrue(eq.puede_ajustar(self.root, self.perfil))
        self.assertFalse(eq.puede_ajustar(self.asesor, self.perfil))
        self.assertFalse(eq.puede_ajustar(self.ajeno, self.perfil))
        self.assertFalse(eq.puede_ajustar(self.supervisor, self.perfil_ajeno))
        self.assertFalse(eq.puede_ajustar(self.dueno, None))

    def test_usa_la_regla_de_aprobacion_del_planificador(self):
        with mock.patch('whatsapp.planificador.ids_vista_completa', return_value=set()) as regla:
            self.assertFalse(eq.puede_ajustar(self.supervisor, self.perfil))
        regla.assert_called_once_with(self.supervisor)

    def test_una_cuenta_pausada_del_dueno_igual_deja_ajustar_al_supervisor(self):
        PerfilSesionWhatsApp.objects.filter(usuario=self.supervisor).update(status=False)
        self.assertFalse(eq.puede_ajustar(self.supervisor, self.perfil))


class HerenciaTest(Base):
    def test_el_cambio_en_la_base_llega_a_la_marca_sin_pisar_sus_ajustes(self):
        marca_equipo = eq.marca_equipo_para_guardar(self.perfil, self.base)
        AjusteExpertoMarca.objects.create(marca_equipo=marca_equipo, rol='redactor', nivel_detalle='breve',
                                          instrucciones_extra='Siempre menciona el café de origen.')
        antes = {e['rol']: e for e in eq.especialistas_de(self.base, marca_equipo)}
        self.assertEqual(antes['redactor']['nivel_detalle'], 'breve')
        self.assertTrue(antes['redactor']['personalizado'])
        self.assertFalse(antes['revisor']['personalizado'])
        self.assertEqual(antes['revisor']['nivel_detalle'], 'normal')
        ExpertoMarca.objects.filter(equipo=self.base, rol='redactor').update(personalidad='Nueva personalidad de la base.')
        ExpertoMarca.objects.filter(equipo=self.base, rol='revisor').update(nivel_detalle='detallado')
        despues = {e['rol']: e for e in eq.especialistas_de(self.base, marca_equipo)}
        self.assertEqual(despues['redactor']['base'].personalidad, 'Nueva personalidad de la base.')
        self.assertEqual(despues['redactor']['nivel_detalle'], 'breve')
        self.assertEqual(despues['redactor']['instrucciones_extra'], 'Siempre menciona el café de origen.')
        self.assertEqual(despues['revisor']['nivel_detalle'], 'detallado')

    def test_sin_registro_propio_la_marca_recibe_la_predeterminada(self):
        marca_equipo, base = eq.equipo_de(self.perfil)
        self.assertIsNone(marca_equipo)
        self.assertEqual(base, self.base)
        self.assertFalse(MarcaEquipo.objects.exists())

    def test_apagar_un_especialista_solo_lo_apaga_para_esa_marca(self):
        marca_equipo = eq.marca_equipo_para_guardar(self.perfil, self.base)
        AjusteExpertoMarca.objects.create(marca_equipo=marca_equipo, rol='pauta', activo=False)
        otra = eq.marca_equipo_para_guardar(self.perfil_ajeno, self.base)
        estado = {e['rol']: e['activo'] for e in eq.especialistas_de(self.base, marca_equipo)}
        estado_otra = {e['rol']: e['activo'] for e in eq.especialistas_de(self.base, otra)}
        self.assertFalse(estado['pauta'])
        self.assertTrue(estado_otra['pauta'])


class AjustesDeMarcaTest(Base):
    def post(self, **extra):
        datos = {}
        for e in inicial.EXPERTOS:
            datos[f'activo_{e["rol"]}'] = '1'
            datos[f'detalle_{e["rol"]}'] = e['nivel_detalle']
        datos.update(extra)
        return datos

    def test_guardar_ajustes_crea_solo_lo_que_difiere_de_la_base(self):
        eq.guardar_ajustes(self.perfil, self.base, self.post(detalle_redactor='detallado', extra_analista='Usa dólares.',
                                                             activo_pauta=''), self.dueno)
        ajustes = {a.rol: a for a in AjusteExpertoMarca.objects.filter(status=True)}
        self.assertEqual(sorted(ajustes), ['analista', 'pauta', 'redactor'])
        self.assertEqual(ajustes['redactor'].nivel_detalle, 'detallado')
        self.assertFalse(ajustes['pauta'].activo)
        eq.guardar_ajustes(self.perfil, self.base, self.post(), self.dueno)
        self.assertFalse(AjusteExpertoMarca.objects.filter(status=True).exists())

    def test_el_asesor_no_puede_guardar_ni_la_voz_ni_los_ajustes(self):
        for funcion in (eq.guardar_ajustes, eq.guardar_marca):
            with self.assertRaises(eq.SinPermisoEquipo):
                funcion(self.perfil, self.base, self.post(), self.asesor)
        self.assertFalse(MarcaEquipo.objects.exists())

    def test_el_supervisor_guarda_la_voz(self):
        eq.guardar_marca(self.perfil, self.base, {'tono': 'Cercano', 'idioma': 'Español', 'usar_emojis': '1',
                                                'descripcion_empresa': 'Cafetería de especialidad.', 'publico_objetivo': 'Jóvenes.'},
                         self.supervisor)
        marca_equipo = MarcaEquipo.objects.get(perfil=self.perfil)
        self.assertEqual((marca_equipo.tono, marca_equipo.usar_emojis), ('Cercano', True))
        self.perfil.refresh_from_db()
        self.assertEqual((self.perfil.descripcion_empresa, self.perfil.publico_objetivo), ('Cafetería de especialidad.', 'Jóvenes.'))
        self.assertEqual(marca_equipo.equipo, self.base)
        self.assertEqual(marca_equipo.version_vista, self.base.version)

    def test_personalidad_limites_y_ejemplos_de_la_marca_se_suman_sin_tocar_la_base(self):
        base_antes = self.base.expertos.get(rol='redactor').limites
        eq.guardar_ajustes(self.perfil, self.base, self.post(
            personalidad_redactor='Más sereno.', limites_redactor='No nombra a la competencia.',
            ej_entrada_redactor_0='Pedido', ej_salida_redactor_0='Respuesta', ej_entrada_redactor_1=''), self.dueno)
        marca_equipo = MarcaEquipo.objects.get(perfil=self.perfil)
        e = {x['rol']: x for x in eq.especialistas_de(self.base, marca_equipo)}['redactor']
        self.assertTrue(e['personalizado'])
        self.assertEqual(e['extras']['limites'], 'No nombra a la competencia.')
        self.assertEqual(e['extras']['ejemplos'], [{'entrada': 'Pedido', 'salida': 'Respuesta'}])
        self.assertEqual(len(e['ejemplos_marca']), 2)
        self.assertEqual(e['base'].limites, base_antes)
        with self.assertRaises(eq.ErrorEquipo):
            eq.guardar_ajustes(self.perfil, self.base, self.post(limites_redactor='x' * 501), self.dueno)
        with self.assertRaises(eq.ErrorEquipo):
            eq.guardar_ajustes(self.perfil, self.base, self.post(ej_salida_redactor_1='x' * 501), self.dueno)

    def test_preferencias_de_publicaciones_video_e_imagenes(self):
        eq.guardar_preferencias(self.perfil, self.base, 'publicaciones', {
            'estructura': 'Gancho, detalle y llamada.', 'llamada_a_la_accion': 'Escríbenos', 'hashtags': '#Aurora', 'cierre': 'Hasta pronto',
            'largo_instagram': 'largo', 'hashtags_instagram': '#cafe #quito', 'largo_facebook': ''}, self.dueno)
        eq.guardar_preferencias(self.perfil, self.base, 'video', {'gancho': 'Una pregunta', 'duracion': '30', 'estilo': 'Dinámico'}, self.dueno)
        eq.guardar_preferencias(self.perfil, self.base, 'imagenes', {'estilo': 'Minimalista', 'evitar': 'Logos ajenos'}, self.dueno)
        marca_equipo = MarcaEquipo.objects.get(perfil=self.perfil)
        self.assertEqual((marca_equipo.hashtags, marca_equipo.cierre), ('#Aurora', 'Hasta pronto'))
        pub = eq.preferencias_de(marca_equipo, 'publicaciones')
        self.assertEqual(pub['redes']['instagram'], {'largo': 'largo', 'hashtags': '#cafe #quito'})
        self.assertEqual(eq.preferencias_de(marca_equipo, 'video')['duracion'], '30')
        self.assertEqual(eq.preferencias_de(marca_equipo, 'imagenes')['evitar'], 'Logos ajenos')
        for seccion, malo in (('publicaciones', {'largo_instagram': 'enorme'}), ('video', {'duracion': '7'}), ('imagenes', {'estilo': 'x' * 101}),
                              ('publicaciones', {'estructura': 'x' * 501}), ('otra', {})):
            with self.assertRaises(eq.ErrorEquipo, msg=str(malo)):
                eq.guardar_preferencias(self.perfil, self.base, seccion, malo, self.dueno)
        with self.assertRaises(eq.SinPermisoEquipo):
            eq.guardar_preferencias(self.perfil, self.base, 'video', {'gancho': 'x'}, self.asesor)
        eq.guardar_preferencias(self.perfil, self.base, 'video', {'gancho': 'Otro'}, self.dueno)
        marca_equipo.refresh_from_db()
        self.assertEqual(eq.preferencias_de(marca_equipo, 'imagenes')['estilo'], 'Minimalista')

    def test_valida_largo_y_opciones(self):
        with self.assertRaises(eq.ErrorEquipo):
            eq.guardar_ajustes(self.perfil, self.base, self.post(extra_redactor='x' * 501), self.dueno)
        with self.assertRaises(eq.ErrorEquipo):
            eq.guardar_ajustes(self.perfil, self.base, self.post(detalle_redactor='enorme'), self.dueno)
        with self.assertRaises(eq.ErrorEquipo):
            eq.guardar_marca(self.perfil, self.base, {'tono': 'x' * 61}, self.dueno)

    def test_un_rol_que_no_es_de_su_base_se_ignora(self):
        eq.guardar_ajustes(self.perfil, self.base, self.post(activo_inventado='', extra_inventado='hola'), self.dueno)
        self.assertFalse(AjusteExpertoMarca.objects.filter(rol='inventado').exists())

    def test_lo_apagado_en_la_base_no_se_puede_encender_ni_ajustar(self):
        ExpertoMarca.objects.filter(equipo=self.base, rol='pauta').update(activo=False)
        eq.guardar_ajustes(self.perfil, self.base, self.post(activo_pauta='1', extra_pauta='x'), self.dueno)
        self.assertFalse(AjusteExpertoMarca.objects.filter(rol='pauta', status=True).exists())


class HistorialTest(Base):
    def datos_experto(self, **extra):
        e = self.base.expertos.get(rol='redactor')
        datos = {'nombre': e.nombre, 'cargo': e.cargo, 'resumen_salida': e.resumen_salida, 'personalidad': e.personalidad,
                 'proposito': e.proposito, 'limites': e.limites, 'estructura_salida': e.estructura_salida, 'estilo': e.estilo,
                 'nivel_detalle': e.nivel_detalle, 'tipo_modelo': e.tipo_modelo, 'modelo': e.modelo, 'activo': '1'}
        datos.update(extra)
        return datos

    def guardar(self, **extra):
        experto = self.base.expertos.get(rol='redactor')
        eq.guardar_especialista(self.base, experto, self.datos_experto(**extra), self.root)
        self.base.refresh_from_db()

    def test_cada_cambio_guarda_una_foto_y_sube_la_version(self):
        self.guardar(limites='No inventa nada.')
        self.assertEqual(self.base.version, 4)
        revision = RevisionEquipoMarca.objects.get()
        self.assertIn('Mateo', revision.nota)
        self.assertEqual(revision.snapshot['version'], 3)
        self.assertEqual(revision.usuario_creacion, self.root)

    def test_en_borrador_el_cambio_no_sube_la_version(self):
        EquipoMarca.objects.filter(pk=self.base.pk).update(estado='borrador', predeterminada=False)
        self.base.refresh_from_db()
        self.guardar(limites='No inventa nada.')
        self.assertEqual(self.base.version, 3)

    def test_restaurar_deja_la_base_como_estaba_y_se_puede_deshacer(self):
        original = self.base.expertos.get(rol='redactor').limites
        self.guardar(limites='Texto nuevo.')
        revision = RevisionEquipoMarca.objects.get()
        eq.restaurar(self.base, revision, self.root)
        self.assertEqual(self.base.expertos.get(rol='redactor').limites, original)
        self.assertEqual(RevisionEquipoMarca.objects.count(), 2)
        reciente = RevisionEquipoMarca.objects.order_by('-id').first()
        eq.restaurar(self.base, reciente, self.root)
        self.assertEqual(self.base.expertos.get(rol='redactor').limites, 'Texto nuevo.')

    def test_restaurar_trae_de_vuelta_un_especialista_quitado_y_no_toca_las_marcas(self):
        marca_equipo = eq.marca_equipo_para_guardar(self.perfil, self.base)
        AjusteExpertoMarca.objects.create(marca_equipo=marca_equipo, rol='redactor', instrucciones_extra='Mío.')
        eq.guardar_revision(self.base, 'Antes de quitar a Gabriel', self.root)
        ExpertoMarca.objects.filter(equipo=self.base, rol='revisor').update(status=False)
        eq.restaurar(self.base, RevisionEquipoMarca.objects.order_by('id').first(), self.root)
        self.assertTrue(self.base.expertos.filter(rol='revisor', status=True).exists())
        self.assertEqual(AjusteExpertoMarca.objects.get(rol='redactor', status=True).instrucciones_extra, 'Mío.')

    def test_restaurar_no_trae_claves_de_marca_ni_apagadas(self):
        experto = self.base.expertos.get(rol='redactor')
        revision = eq.guardar_revision(self.base, 'Foto', self.root)
        for clave in (self.clave_propia, self.clave_ajena):
            revision.snapshot['expertos'][0]['apikey'] = clave.pk
            eq.restaurar(self.base, revision, self.root)
            self.assertIsNone(self.base.expertos.get(rol=revision.snapshot['expertos'][0]['rol']).apikey)
        ApiKeyIA.objects.filter(pk=self.clave_plataforma.pk).update(estado=False)
        revision.snapshot['expertos'][0]['apikey'] = self.clave_plataforma.pk
        eq.restaurar(self.base, revision, self.root)
        self.assertIsNone(self.base.expertos.get(rol=revision.snapshot['expertos'][0]['rol']).apikey)
        ApiKeyIA.objects.filter(pk=self.clave_plataforma.pk).update(estado=True)
        eq.restaurar(self.base, revision, self.root)
        self.assertEqual(self.base.expertos.get(rol=revision.snapshot['expertos'][0]['rol']).apikey, self.clave_plataforma)

    def test_se_conservan_las_ultimas_quince(self):
        for n in range(eq.MAX_REVISIONES + 4):
            eq.guardar_revision(self.base, f'Cambio {n}', self.root)
        self.assertEqual(len(eq.revisiones_de(self.base)), eq.MAX_REVISIONES)
        self.assertEqual(eq.revisiones_de(self.base)[0].nota, f'Cambio {eq.MAX_REVISIONES + 3}')

    def test_una_revision_de_otra_base_no_sirve(self):
        otra = EquipoMarca.objects.create(nombre='Otra')
        revision = eq.guardar_revision(otra, 'Ajena', self.root)
        with self.assertRaises(eq.ErrorEquipo):
            eq.restaurar(self.base, revision, self.root)

    def test_guardar_valida_claves_y_largos(self):
        experto = self.base.expertos.get(rol='redactor')
        for extra in ({'apikey': str(self.clave_propia.pk)}, {'apikey': '77777'}, {'limites': 'x' * 2001},
                      {'estilo': 'loco'}, {'nombre': ''}, {'modelo': 'a b; drop'}):
            with self.assertRaises(eq.ErrorEquipo, msg=str(extra)):
                eq.guardar_especialista(self.base, experto, self.datos_experto(**extra), self.root)
        self.assertFalse(RevisionEquipoMarca.objects.exists())
        eq.guardar_especialista(self.base, experto, self.datos_experto(apikey=str(self.clave_plataforma.pk),
                                                                      apikey_refina=''), self.root)
        self.assertEqual(self.base.expertos.get(rol='redactor').apikey, self.clave_plataforma)

    def test_identidad_exige_siempre_una_predeterminada_publicada(self):
        datos = {'nombre': 'Nuevo nombre', 'estado': 'publicada', 'predeterminada': '1', 'descripcion': '', 'instrucciones': 'Reglas.'}
        eq.guardar_identidad(self.base, datos, self.root)
        self.assertEqual(self.base.nombre, 'Nuevo nombre')
        for cambio in ({'predeterminada': ''}, {'estado': 'borrador'}, {'instrucciones': 'x' * 4001}):
            with self.assertRaises(eq.ErrorEquipo, msg=str(cambio)):
                eq.guardar_identidad(self.base, {**datos, **cambio}, self.root)

    def test_marcar_otra_como_predeterminada_pasa_la_marca_de_una_a_otra(self):
        otra = EquipoMarca.objects.create(nombre='Otra', estado='publicada')
        eq.guardar_identidad(otra, {'nombre': 'Otra', 'estado': 'publicada', 'predeterminada': '1'}, self.root)
        self.base.refresh_from_db()
        self.assertFalse(self.base.predeterminada)
        self.assertTrue(EquipoMarca.objects.get(pk=otra.pk).predeterminada)

    def test_publicar_sube_la_version_y_la_marca_ve_el_aviso(self):
        marca_equipo = eq.marca_equipo_para_guardar(self.perfil, self.base)
        eq.publicar_version(self.base, self.root)
        marca_equipo.refresh_from_db()
        self.assertEqual(self.base.version, 4)
        self.assertLess(marca_equipo.version_vista, self.base.version)
        eq.marcar_vista(self.perfil, self.dueno)
        marca_equipo.refresh_from_db()
        self.assertEqual(marca_equipo.version_vista, 4)
        with self.assertRaises(eq.SinPermisoEquipo):
            eq.marcar_vista(self.perfil, self.asesor)

    def test_borrar_base_no_borra_la_predeterminada_ni_la_que_usa_una_marca(self):
        with self.assertRaises(eq.ErrorEquipo):
            eq.borrar_base(self.base, self.root)
        otra = eq.copiar_base(self.base, 'Copia', self.root)
        MarcaEquipo.objects.create(perfil=self.perfil, equipo=otra)
        with self.assertRaises(eq.ErrorEquipo):
            eq.borrar_base(otra, self.root)
        MarcaEquipo.objects.all().update(status=False)
        eq.borrar_base(otra, self.root)
        otra.refresh_from_db()
        self.assertFalse(otra.status)
        self.assertFalse(otra.expertos.filter(status=True).exists())

    def test_copiar_una_base_no_copia_las_claves(self):
        ExpertoMarca.objects.filter(equipo=self.base, rol='redactor').update(apikey=self.clave_plataforma)
        copia = eq.copiar_base(self.base, 'Copia', self.root)
        self.assertEqual(copia.expertos.count(), 7)
        self.assertEqual(copia.estado, 'borrador')
        self.assertFalse(copia.predeterminada)
        self.assertFalse(copia.expertos.exclude(apikey=None).exists())


class ImportarExportarTest(Base):
    def valido(self):
        return json.loads(eq.exportar(self.base))

    def bytes(self, datos):
        return json.dumps(datos).encode()

    def test_exportar_no_lleva_claves_ni_marcas(self):
        ExpertoMarca.objects.filter(equipo=self.base, rol='redactor').update(apikey=self.clave_plataforma)
        eq.marca_equipo_para_guardar(self.perfil, self.base)
        texto = eq.exportar(self.base)
        for prohibido in (CLAVE_SECRETA, 'apikey', 'Café Aurora', 'marca_equipo'):
            self.assertNotIn(prohibido, texto)
        self.assertEqual(len(json.loads(texto)['expertos']), 7)

    def test_ida_y_vuelta_crea_una_base_borrador_igual(self):
        nueva = eq.importar(eq.exportar(self.base).encode(), self.root, 'Importada')
        self.assertEqual((nueva.nombre, nueva.estado, nueva.predeterminada, nueva.version), ('Importada', 'borrador', False, 1))
        self.assertEqual([(e.rol, e.limites) for e in eq.expertos_de(nueva)],
                         [(e.rol, e.limites) for e in eq.expertos_de(self.base)])
        self.assertFalse(nueva.expertos.exclude(apikey=None).exists())

    def test_rechaza_lo_que_no_cumple_el_esquema(self):
        valido = self.valido()

        def con(cambio):
            datos = json.loads(json.dumps(valido))
            cambio(datos)
            return self.bytes(datos)

        malos = {
            'no json': b'esto no es json',
            'no utf8': b'\xff\xfe\x00',
            'lista': b'[1, 2]',
            'formato': con(lambda d: d.update(formato='otro')),
            'version': con(lambda d: d.update(version_formato=99)),
            'sin expertos': con(lambda d: d.update(expertos=[])),
            'demasiados': con(lambda d: d.update(expertos=[{**d['expertos'][0], 'rol': f'r{n}'} for n in range(21)])),
            'rol repetido': con(lambda d: d['expertos'][1].update(rol=d['expertos'][0]['rol'])),
            'rol raro': con(lambda d: d['expertos'][0].update(rol='Rol Con Espacios')),
            'icono': con(lambda d: d['expertos'][0].update(icono='"><script>alert(1)</script>')),
            'icono equipo': con(lambda d: d['equipo'].update(icono='fa fa-x" onclick="x')),
            'estilo': con(lambda d: d['expertos'][0].update(estilo='loco')),
            'tipo': con(lambda d: d['expertos'][0].update(tipo_modelo='audio')),
            'largo': con(lambda d: d['expertos'][0].update(limites='x' * 2001)),
            'nombre largo': con(lambda d: d['expertos'][0].update(nombre='x' * 41)),
            'sin nombre': con(lambda d: d['equipo'].update(nombre='')),
            'texto no es texto': con(lambda d: d['expertos'][0].update(personalidad=['a'])),
            'ejemplos': con(lambda d: d['expertos'][0].update(ejemplos=[{'entrada': 'a', 'salida': 'b'}] * 6)),
            'ejemplo malo': con(lambda d: d['expertos'][0].update(ejemplos=['texto'])),
            'modelo': con(lambda d: d['expertos'][0].update(modelo='a b; rm -rf')),
            'orden': con(lambda d: d['expertos'][0].update(orden=-1)),
            'orden bool': con(lambda d: d['expertos'][0].update(orden=True)),
            'enorme': b'{' + b' ' * eq.MAX_BYTES_IMPORTACION + b'}',
        }
        antes = EquipoMarca.objects.count()
        for nombre, contenido in malos.items():
            with self.assertRaises(eq.ErrorEquipo, msg=nombre):
                eq.importar(contenido, self.root)
        self.assertEqual(EquipoMarca.objects.count(), antes)

    def test_ignora_claves_y_campos_que_no_conoce(self):
        datos = self.valido()
        datos['expertos'][0]['apikey'] = self.clave_plataforma.pk
        datos['expertos'][0]['status'] = False
        datos['equipo']['predeterminada'] = True
        nueva = eq.importar(self.bytes(datos), self.root)
        self.assertIsNone(nueva.expertos.get(rol=datos['expertos'][0]['rol']).apikey)
        self.assertFalse(nueva.predeterminada)


class Pantallas(Base):
    def setUp(self):
        super().setUp()
        grupo_admin = Group.objects.create(name=perfiles.GRUPO_ADMINISTRACION)
        self.root.groups.add(grupo_admin)
        centro = Modulo.objects.create(url='/crm/entrenamiento/', nombre='Agentes de IA')
        rol, _ = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Marketing'))
        rol.modulos.add(centro, Modulo.objects.create(url='/crm/mi-equipo-de-marca/', nombre='Mi marca y mis agentes de contenido'))
        for usuario in (self.dueno, self.supervisor, self.asesor, self.ajeno):
            usuario.groups.add(rol.group)

    def entrar(self, usuario, csrf=False, perfil=None):
        cliente = Client(enforce_csrf_checks=csrf)
        cliente.force_login(usuario)
        if perfil:
            sesion = cliente.session
            sesion[perfiles.CLAVE_SESION] = perfil
            sesion.save()
        return cliente

    def admin(self, csrf=False):
        return self.entrar(self.root, csrf, perfiles.ADMINISTRATIVO)


class PantallasAdministradorTest(Pantallas):
    def test_solo_el_administrador_abre_la_biblioteca(self):
        for usuario in (self.dueno, self.supervisor, self.asesor):
            cliente = self.entrar(usuario)
            for url in (LISTA, EQUIPO + f'?equipo={self.base.pk}'):
                respuesta = cliente.get(url)
                self.assertNotEqual(respuesta.status_code, 200, f'{usuario} {url}')
                self.assertNotIn('Base de marca y contenido'.encode(), respuesta.content)
            respuesta = cliente.post(LISTA, {'action': 'borrar_base', 'equipo': self.base.pk})
            self.assertEqual(respuesta.status_code, 403)
        self.assertTrue(EquipoMarca.objects.get(pk=self.base.pk).status)

    def test_la_biblioteca_lista_las_bases_y_abre_el_equipo(self):
        cliente = self.admin()
        html = cliente.get(LISTA).content.decode()
        self.assertIn('Base de marca y contenido', html)
        self.assertIn('Predeterminada', html)
        self.assertIn('/static/css/crm/equipos_marca.css?v', html)
        for pestana in ('expertos', 'identidad', 'marcas', 'historial'):
            respuesta = cliente.get(EQUIPO, {'equipo': self.base.pk, 'pestana': pestana, 'experto': 'revisor', 'sub': 'modelo'})
            self.assertEqual(respuesta.status_code, 200, pestana)
        html = respuesta.content.decode()
        for nombre in ('Valeria', 'Mateo', 'Camila', 'Sofía', 'Andrés', 'Lucía', 'Gabriel'):
            self.assertIn(nombre, html)
        self.assertIn('Ejecutar prueba', html)
        self.assertNotIn('Disponible con el motor', html)

    def test_una_base_inexistente_o_con_id_raro_vuelve_a_la_lista(self):
        cliente = self.admin()
        for valor in ('99999', 'abc', '-1', '1 OR 1=1', '9' * 40):
            respuesta = cliente.get(EQUIPO, {'equipo': valor})
            self.assertEqual(respuesta.status_code, 302, valor)
            self.assertEqual(respuesta['Location'], LISTA)

    def test_guardar_un_especialista_deja_historial_y_los_textos_se_escapan(self):
        cliente = self.admin()
        malo = '<script>alert("x")</script>'
        datos = HistorialTest.datos_experto(self=mock.Mock(base=self.base), personalidad=malo, limites='No inventa.')
        respuesta = cliente.post(EQUIPO, {**datos, 'action': 'guardar_experto', 'equipo': self.base.pk, 'experto': 'redactor',
                                          'pestana': 'expertos', 'sub': 'reglas'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('sub=reglas', respuesta['Location'])
        self.assertEqual(self.base.expertos.get(rol='redactor').personalidad, malo)
        html = cliente.get(EQUIPO, {'equipo': self.base.pk}).content.decode()
        self.assertNotIn(malo, html)
        self.assertIn('&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;', html)
        self.assertIn('Volver a antes', html)

    def test_la_clave_nunca_sale_completa(self):
        ExpertoMarca.objects.filter(equipo=self.base, rol='redactor').update(apikey=self.clave_plataforma)
        html = self.admin().get(EQUIPO, {'equipo': self.base.pk}).content.decode()
        self.assertIn('Gemini plataforma', html)
        self.assertNotIn(CLAVE_SECRETA, html)
        self.assertNotIn(CLAVE_SECRETA[:-4], html)
        self.assertNotIn('sk-propia-0000111122223333', html)
        self.assertNotIn('Clave ajena', html)

    def test_todo_post_exige_csrf(self):
        cliente = self.admin(csrf=True)
        for url in (LISTA, EQUIPO):
            self.assertEqual(cliente.post(url, {'action': 'borrar_base', 'equipo': self.base.pk}).status_code, 403)
        self.assertTrue(EquipoMarca.objects.get(pk=self.base.pk).status)

    def test_crear_importar_exportar_y_borrar_desde_la_lista(self):
        cliente = self.admin()
        respuesta = cliente.post(LISTA, {'action': 'crear_base', 'nombre': 'Base de prueba', 'copiar_de': self.base.pk})
        self.assertEqual(respuesta.status_code, 302)
        nueva = EquipoMarca.objects.get(nombre='Base de prueba')
        self.assertEqual(nueva.expertos.count(), 7)
        exportada = cliente.get(LISTA, {'exportar': self.base.pk})
        self.assertEqual(exportada['Content-Type'], 'application/json; charset=utf-8')
        self.assertIn('attachment; filename="equipo-', exportada['Content-Disposition'])
        archivo = SimpleUploadedFile('equipo.json', exportada.content, content_type='application/json')
        cliente.post(LISTA, {'action': 'importar', 'archivo': archivo, 'nombre': 'Importada'})
        self.assertTrue(EquipoMarca.objects.filter(nombre='Importada', estado='borrador').exists())
        malo = SimpleUploadedFile('malo.json', b'no es json')
        cliente.post(LISTA, {'action': 'importar', 'archivo': malo})
        self.assertEqual(EquipoMarca.objects.filter(status=True).count(), 3)
        cliente.post(LISTA, {'action': 'borrar_base', 'equipo': nueva.pk})
        nueva.refresh_from_db()
        self.assertFalse(nueva.status)

    def test_importar_un_archivo_enorme_se_rechaza_sin_leerlo_entero(self):
        enorme = SimpleUploadedFile('enorme.json', b'{' + b' ' * (eq.MAX_BYTES_IMPORTACION + 10) + b'}')
        self.admin().post(LISTA, {'action': 'importar', 'archivo': enorme})
        self.assertEqual(EquipoMarca.objects.filter(status=True).count(), 1)

    def test_la_biblioteca_de_marcas_solo_muestra_cantidades(self):
        eq.guardar_marca(self.perfil, self.base, {'tono': 'Secreto de marca', 'palabras_si': 'palabra-privada'}, self.dueno)
        html = self.admin().get(EQUIPO, {'equipo': self.base.pk, 'pestana': 'marcas'}).content.decode()
        self.assertIn('Café Aurora', html)
        self.assertNotIn('Secreto de marca', html)
        self.assertNotIn('palabra-privada', html)

    def test_sin_estilos_prohibidos_ni_comentarios(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        rutas = [os.path.join(raiz, 'templates/crm/equipos_marca', n) for n in ('listado.html', 'equipo.html', '_experto_panel.html', 'marca.html')]
        rutas += [os.path.join(raiz, 'static/css/crm/equipos_marca.css'), os.path.join(raiz, 'static/js/crm/equipos_marca.js')]
        for ruta in rutas:
            with open(ruta, encoding='utf-8') as archivo:
                texto = archivo.read()
            for prohibido in ('btn-outline', '<style', 'style="', '{#', '<!--', '/*', '00cdff', 'btn-info', 'btn-dark', '{% static',
                              '|safe', 'mark_safe', 'display: grid'):
                self.assertNotIn(prohibido, texto, f'{prohibido} en {ruta}')
            if not ruta.endswith('.css'):
                self.assertNotIn('1f2937', texto, ruta)

    def test_la_barra_usa_los_colores_del_tema_oscuro(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, 'static/css/crm/equipos_marca.css'), encoding='utf-8') as archivo:
            hoja = archivo.read()
        self.assertNotIn('--fc-btn-secundario', hoja)
        with open(os.path.join(raiz, 'static/css/core/componentes.css'), encoding='utf-8') as archivo:
            oscuro = archivo.read().split('[data-bs-theme=dark] {', 1)[1].split('}', 1)[0]
        for token in ('--fc-btn-secundario:', '--fc-btn-secundario-hover:', '--fc-btn-secundario-activo:',
                      '--fc-btn-secundario-texto:'):
            self.assertIn(token, oscuro)
        for selector, color in (('[data-bs-theme=dark] .em-etiqueta-gris {', 'var(--bs-body-color)'),
                                ('[data-bs-theme=dark] .em-etiqueta-azul {', 'var(--fc-info-hover)')):
            bloque = hoja.split(selector, 1)[1].split('}', 1)[0]
            self.assertIn(color, bloque, selector)
            self.assertNotRegex(bloque, r'#[0-9a-fA-F]{3,6}', selector)
        self.assertIn('.em-etiqueta-gris {\n    background: #eceff4;\n    color: #1f2937;\n}', hoja)
        self.assertIn('.em-etiqueta-azul {\n    background: #dbe7ff;\n    color: #1e40af;\n}', hoja)

    def test_los_avisos_usan_los_colores_del_tema_oscuro(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, 'static/css/crm/equipos_marca.css'), encoding='utf-8') as archivo:
            hoja = archivo.read()
        for selector, color in (('[data-bs-theme=dark] .em-aviso {', 'var(--bs-body-color)'),
                                ('[data-bs-theme=dark] .em-aviso-azul {', 'var(--fc-info-hover)'),
                                ('[data-bs-theme=dark] .em-probar .em-resultado-error {', 'var(--fc-error-hover)')):
            bloque = hoja.split(selector, 1)[1].split('}', 1)[0]
            self.assertIn(color, bloque, selector)
            self.assertNotRegex(bloque, r'#[0-9a-fA-F]{3,6}', selector)
        for nombre in ('listado.html', 'equipo.html', 'marca.html'):
            with open(os.path.join(raiz, 'templates/crm/equipos_marca', nombre), encoding='utf-8') as archivo:
                self.assertIn('/static/css/crm/equipos_marca.css?v1.7', archivo.read(), nombre)


class PantallaMarcaTest(Pantallas):
    def post(self, usuario, **datos):
        return self.entrar(usuario).post(MARCA, datos)

    def test_cada_usuario_ve_solo_su_marca(self):
        eq.guardar_marca(self.perfil, self.base, {'tono': 'Tono de Aurora'}, self.dueno)
        eq.guardar_marca(self.perfil_ajeno, self.base, {'tono': 'Tono de la otra'}, self.ajeno)
        html_dueno = self.entrar(self.dueno).get(MARCA).content.decode()
        html_ajeno = self.entrar(self.ajeno).get(MARCA).content.decode()
        self.assertIn('Tono de Aurora', html_dueno)
        self.assertNotIn('Tono de la otra', html_dueno)
        self.assertIn('Tono de la otra', html_ajeno)
        self.assertNotIn('Tono de Aurora', html_ajeno)
        html_asesor = self.entrar(self.asesor).get(MARCA, {'perfil': self.perfil_ajeno.pk, 'marca': self.perfil_ajeno.pk}).content.decode()
        self.assertIn('Tono de Aurora', html_asesor)
        self.assertNotIn('Tono de la otra', html_asesor)

    def test_el_asesor_ve_todo_en_solo_lectura_y_no_puede_guardar(self):
        html = self.entrar(self.asesor).get(MARCA).content.decode()
        self.assertIn('Solo el dueño de la marca o un supervisor', html)
        self.assertNotIn('Guardar voz de marca', html)
        self.assertNotIn('Guardar ajustes de especialistas', html)
        self.assertIn('<fieldset class="row g-3" disabled>', html)
        for accion in ('guardar_marca', 'guardar_publicaciones', 'guardar_video', 'guardar_imagenes', 'guardar_ajustes', 'entendido'):
            respuesta = self.post(self.asesor, action=accion, tono='Hackeado', extra_redactor='hackeado')
            self.assertEqual(respuesta.status_code, 403, accion)
        self.assertFalse(MarcaEquipo.objects.exists())
        self.assertFalse(AjusteExpertoMarca.objects.exists())

    def test_dueno_y_supervisor_guardan_y_se_registra_en_su_marca(self):
        for usuario in (self.dueno, self.supervisor):
            respuesta = self.post(usuario, action='guardar_marca', tono=f'Tono de {usuario.username}', idioma='Español')
            self.assertEqual(respuesta.status_code, 302)
            self.assertEqual(MarcaEquipo.objects.get(perfil=self.perfil, status=True).tono, f'Tono de {usuario.username}')
        self.assertFalse(MarcaEquipo.objects.filter(perfil=self.perfil_ajeno).exists())
        datos = {f'activo_{e["rol"]}': '1' for e in inicial.EXPERTOS}
        self.post(self.supervisor, action='guardar_ajustes', extra_redactor='Menciona el origen del café.', **datos)
        ajuste = AjusteExpertoMarca.objects.get(status=True)
        self.assertEqual((ajuste.rol, ajuste.marca_equipo.perfil), ('redactor', self.perfil))

    def test_un_id_de_otra_marca_en_el_post_no_cambia_nada_ajeno(self):
        eq.guardar_marca(self.perfil_ajeno, self.base, {'tono': 'Tono de la otra'}, self.ajeno)
        self.post(self.dueno, action='guardar_marca', tono='Tono de Aurora', perfil=self.perfil_ajeno.pk,
                  marca_equipo=MarcaEquipo.objects.get(perfil=self.perfil_ajeno).pk)
        self.assertEqual(MarcaEquipo.objects.get(perfil=self.perfil_ajeno).tono, 'Tono de la otra')
        self.assertEqual(MarcaEquipo.objects.get(perfil=self.perfil).tono, 'Tono de Aurora')

    def test_el_cliente_no_ve_nada_de_ia_de_infraestructura(self):
        ExpertoMarca.objects.filter(equipo=self.base, rol='redactor').update(apikey=self.clave_plataforma)
        ConsumoTokenIA.objects.create(apikey=self.clave_propia, tokens_total=2500, origen='otro')
        TopeConsumoIA.objects.create(perfil=self.perfil, tope_tokens=10000, periodo='mes')
        cliente = self.entrar(self.dueno)
        for pestana in eq_pestanas():
            html = cliente.get(MARCA, {'pestana': pestana}).content.decode()
            html = html[html.index('<div class="em">'):html.index('</main>') if '</main>' in html else None]
            for prohibido in ('Gemini', 'Mi clave', 'Clave ajena', CLAVE_SECRETA, 'sk-propia', 'Clave de IA', 'Modelo', 'gemini-2.5',
                              'Consumo', 'consumo', 'apikey', 'proveedor', 'Disponible con el motor'):
                self.assertNotIn(prohibido, html, f'{prohibido} en {pestana}')
        respuesta = cliente.get(MARCA, {'pestana': 'consumo'})
        self.assertNotIn(b'2.500', respuesta.content)

    def test_las_cinco_pestanas_del_cliente(self):
        html = self.entrar(self.dueno).get(MARCA).content.decode()
        self.assertIn('Mi marca y mis agentes de contenido', html)
        for pestana in ('Marca', 'Publicaciones', 'Video', 'Imágenes', 'Especialistas'):
            self.assertIn(f'</i>{pestana}</button>', html)
        for pestana in eq_pestanas():
            self.assertEqual(self.entrar(self.dueno).get(MARCA, {'pestana': pestana}).status_code, 200)

    def test_guardar_desde_las_pestanas_de_publicaciones_video_e_imagenes(self):
        cliente = self.entrar(self.dueno)
        cliente.post(MARCA, {'action': 'guardar_publicaciones', 'estructura': 'Gancho y llamada', 'largo_instagram': 'corto',
                             'hashtags_instagram': '#aurora'})
        cliente.post(MARCA, {'action': 'guardar_video', 'gancho': 'Una pregunta', 'duracion': '60'})
        cliente.post(MARCA, {'action': 'guardar_imagenes', 'estilo': 'Elegante'})
        marca_equipo = MarcaEquipo.objects.get(perfil=self.perfil)
        self.assertEqual(eq.preferencias_de(marca_equipo, 'publicaciones')['redes']['instagram']['hashtags'], '#aurora')
        self.assertEqual(eq.preferencias_de(marca_equipo, 'video')['duracion'], '60')
        html = cliente.get(MARCA, {'pestana': 'imagenes'}).content.decode()
        self.assertIn('value="Elegante" maxlength', html)
        self.assertEqual(self.entrar(self.ajeno).get(MARCA, {'pestana': 'imagenes'}).content.decode().count('value="Elegante" maxlength'), 0)

    def test_la_descripcion_y_el_publico_son_los_del_perfil_de_empresa(self):
        PerfilNegocioIA.objects.filter(pk=self.perfil.pk).update(descripcion_empresa='Cafetería de barrio', publico_objetivo='Vecinos')
        html = self.entrar(self.dueno).get(MARCA).content.decode()
        self.assertIn('Cafetería de barrio', html)
        self.assertIn('Vecinos', html)
        self.post(self.dueno, action='guardar_marca', descripcion_empresa='Nueva descripción', publico_objetivo='Todos')
        self.assertEqual(PerfilNegocioIA.objects.get(pk=self.perfil.pk).descripcion_empresa, 'Nueva descripción')

    def test_los_textos_de_la_marca_se_escapan(self):
        malo = '<img src=x onerror=alert(1)>'
        eq.guardar_marca(self.perfil, self.base, {'tono': malo, 'palabras_si': malo}, self.dueno)
        datos = {f'activo_{e["rol"]}': '1' for e in inicial.EXPERTOS}
        self.post(self.dueno, action='guardar_ajustes', extra_redactor=malo, **datos)
        html = self.entrar(self.dueno).get(MARCA, {'pestana': 'expertos'}).content.decode()
        self.assertNotIn(malo, html)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', html)

    def test_aviso_de_base_nueva_y_entendido(self):
        eq.guardar_marca(self.perfil, self.base, {'tono': 'Cercano'}, self.dueno)
        self.assertNotIn('Tus agentes de contenido se actualizaron', self.entrar(self.dueno).get(MARCA).content.decode())
        eq.publicar_version(self.base, self.root)
        self.assertIn('Tus agentes de contenido se actualizaron (versión 4)', self.entrar(self.dueno).get(MARCA).content.decode())
        self.post(self.dueno, action='entendido')
        self.assertNotIn('Tus agentes de contenido se actualizaron', self.entrar(self.dueno).get(MARCA).content.decode())

    def test_sin_base_publicada_o_sin_perfil_explica_y_no_falla(self):
        EquipoMarca.objects.all().update(status=False)
        html = self.entrar(self.dueno).get(MARCA).content.decode()
        self.assertIn('Todavía no hay un equipo disponible', html)
        respuesta = self.post(self.dueno, action='guardar_marca', tono='x')
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(MarcaEquipo.objects.exists())
        sin_perfil = Usuario.objects.create(username='nuevo', email='n@ejemplo.com', is_staff=True)
        sin_perfil.groups.add(Group.objects.get(name='Marketing'))
        otra = SesionWhatsApp.objects.create(nombre='X', proveedor='instagram', estado='conectado', usuario=Usuario.objects.create(
            username='sinperfil', email='sp@ejemplo.com', is_staff=True), session_id='ig-x')
        PerfilSesionWhatsApp.objects.create(sesion=otra, usuario=sin_perfil, rol='asesor')
        html = self.entrar(sin_perfil).get(MARCA).content.decode()
        self.assertIn('Tu marca aún no tiene perfil de empresa', html)

    def test_sin_el_modulo_no_entra(self):
        fuera = Usuario.objects.create(username='fuera', email='f@ejemplo.com', is_staff=True)
        respuesta = self.entrar(fuera).get(MARCA)
        self.assertIn(respuesta.status_code, (302, 403))
        self.assertNotIn('Cuéntanos de tu marca'.encode(), respuesta.content)

    def test_todo_post_exige_csrf(self):
        respuesta = self.entrar(self.dueno, csrf=True).post(MARCA, {'action': 'guardar_marca', 'tono': 'x'})
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(MarcaEquipo.objects.exists())


class ScriptsTest(Pantallas):
    def setUp(self):
        super().setUp()
        EquipoMarca.objects.all().delete()

    def test_siembra_con_vista_previa_aplicar_idempotencia_y_revertir(self):
        from scripts import sembrar_equipo_marca as script
        destino = script.plan()
        salida = io.StringIO()
        with mock.patch('sys.stdout', salida):
            script.mostrar(destino)
        self.assertIn('Valeria', salida.getvalue())
        self.assertEqual(EquipoMarca.objects.count(), 0)
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = script.aplicar(destino, carpeta)
            base = EquipoMarca.objects.get(status=True)
            self.assertEqual((base.estado, base.version, base.predeterminada, base.expertos.count()), ('publicada', 1, True, 7))
            self.assertEqual(json.load(open(ruta))['aplicado'], True)
            self.assertIsNone(script.aplicar(script.plan(), carpeta))
            self.assertEqual(EquipoMarca.objects.count(), 1)
            self.assertEqual(len(os.listdir(carpeta)), 1)
            MarcaEquipo.objects.create(perfil=self.perfil, equipo=base)
            with self.assertRaises(SystemExit):
                script.revertir(ruta)
            MarcaEquipo.objects.all().update(status=False)
            self.assertTrue(script.revertir(ruta))
        base.refresh_from_db()
        self.assertFalse(base.status)
        self.assertFalse(base.expertos.filter(status=True).exists())

    def test_siembra_con_otra_predeterminada_no_la_pisa(self):
        from scripts import sembrar_equipo_marca as script
        EquipoMarca.objects.create(nombre='Otra', estado='publicada', predeterminada=True)
        with tempfile.TemporaryDirectory() as carpeta:
            script.aplicar(script.plan(), carpeta)
        self.assertFalse(EquipoMarca.objects.get(nombre=inicial.NOMBRE_BASE).predeterminada)
        self.assertTrue(EquipoMarca.objects.get(nombre='Otra').predeterminada)

    def preparar_menu(self):
        centro_ia = Modulo.objects.create(url='/crm/centro-ia/', nombre='Centro de IA')
        asistente = ModuloGrupo.objects.create(nombre='Asistente IA', icono='fa fa-robot', prioridad=60)
        asistente.modulos.add(Modulo.objects.get(url='/crm/entrenamiento/'))
        plataforma = ModuloGrupo.objects.create(nombre='Plataforma', icono='fa fa-server', prioridad=80)
        plataforma.modulos.add(centro_ia)
        marketing = GroupModulo.objects.get(group__name='Marketing')
        admin = GroupModulo.objects.get_or_create(group=Group.objects.get(name=perfiles.GRUPO_ADMINISTRACION))[0]
        admin.modulos.add(centro_ia, Modulo.objects.get(url='/crm/entrenamiento/'))
        Modulo.objects.filter(url='/crm/mi-equipo-de-marca/').delete()
        return asistente, plataforma, marketing, admin

    def test_menu_vista_previa_aplicar_idempotencia_y_revertir(self):
        from scripts import agregar_menu_equipos_marca as script
        asistente, plataforma, marketing, admin = self.preparar_menu()
        destinos = script.plan()
        salida = io.StringIO()
        with mock.patch('sys.stdout', salida):
            script.mostrar(destinos)
        self.assertIn('/crm/mi-equipo-de-marca/', salida.getvalue())
        self.assertFalse(Modulo.objects.filter(url__in=('/crm/mi-equipo-de-marca/', '/crm/equipos-marca/')).exists())
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = script.aplicar(destinos, carpeta)
            marca = Modulo.objects.get(url='/crm/mi-equipo-de-marca/')
            biblioteca = Modulo.objects.get(url='/crm/equipos-marca/')
            self.assertEqual((marca.nombre, marca.orden, biblioteca.nombre), ('Mi marca y mis agentes de contenido', 6, 'Equipos de marca'))
            self.assertEqual(list(marca.modulogrupo_set.all()), [asistente])
            self.assertEqual(list(biblioteca.modulogrupo_set.all()), [plataforma])
            self.assertTrue(marketing.modulos.filter(pk=marca.pk).exists())
            self.assertTrue(admin.modulos.filter(pk=marca.pk).exists())
            self.assertTrue(admin.modulos.filter(pk=biblioteca.pk).exists())
            self.assertFalse(marketing.modulos.filter(pk=biblioteca.pk).exists())
            self.assertIsNone(script.aplicar(script.plan(), carpeta))
            self.assertEqual(len(os.listdir(carpeta)), 1)
            self.assertTrue(script.revertir(ruta))
        for modulo in (marca, biblioteca):
            modulo.refresh_from_db()
            self.assertFalse(modulo.status)
            self.assertFalse(modulo.modulogrupo_set.exists())
            self.assertFalse(modulo.groupmodulo_set.exists())

    def test_menu_no_aplica_si_falta_la_seccion_o_el_rol(self):
        from scripts import agregar_menu_equipos_marca as script
        with self.assertRaises(SystemExit):
            script.aplicar(script.plan(), tempfile.gettempdir())

    def test_los_scripts_no_cambian_la_estructura_del_menu_por_tipo(self):
        from seguridad import etapas
        self.assertEqual(etapas.seccion_de_url('/crm/mi-equipo-de-marca/'), etapas.ASISTENTE_IA)
        self.assertEqual(etapas.seccion_de_url('/crm/equipos-marca/'), perfiles.SECCION_ADMINISTRATIVA)
        self.assertEqual(etapas.seccion_de_url('/crm/equipos-marca/equipo/'), perfiles.SECCION_ADMINISTRATIVA)
        from seguridad.management.commands.seed_modulos import seccion_de_semilla
        self.assertEqual(seccion_de_semilla('/crm/equipos-marca/')['nombre'], seccion_de_semilla('/crm/centro-ia/')['nombre'])
        self.assertTrue(perfiles.es_ruta_administrativa('/crm/equipos-marca/equipo/'))
        self.assertFalse(perfiles.es_ruta_administrativa('/crm/mi-equipo-de-marca/'))
