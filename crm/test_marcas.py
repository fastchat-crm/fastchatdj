"""Lote 0 de «varias marcas por cliente» (`crm/marcas.py`): una sola puerta para saber qué marca usa cada cosa, con el
mismo resultado de antes, y una guardia para que nadie vuelva a resolver la marca por su lado. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_marcas
"""
import os
import re

from django.conf import settings
from django.test import SimpleTestCase

from crm import equipos_marca as eq, marcas
from crm.models import PerfilNegocioIA
from crm.test_equipos_marca import Base, setUpModule as _preparar, tearDownModule as _limpiar

PUERTA = {os.path.join('crm', 'marcas.py'), os.path.join('crm', 'equipos_marca.py')}
CONTENIDO = re.compile(r'^(crear_con_ia|crear_ia_\w+|funciones_crear_ia|funciones_borradores_ia|planificador\w*|reel\w*|'
                       r'pauta_\w+|arte_\w+|angulos_producto|video_producto|musica_crear_ia|efecto_video_ia|'
                       r'edicion_video\w*|funciones_edicion_video|cambio_video_ia|consumos_crear_ia|view_crear_con_ia|'
                       r'view_planificador)\.py$')


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


def _fuentes():
    raiz = str(settings.BASE_DIR)
    for carpeta in ('crm', 'whatsapp', 'seguridad', 'agents_ai', 'voz', 'automatizacion', 'instagram', 'facebook', 'meta',
                    'cron_jobs', 'cotizador'):
        for actual, _dirs, archivos in os.walk(os.path.join(raiz, carpeta)):
            if 'migrations' in actual or 'management' in actual:
                continue
            for nombre in archivos:
                if nombre.endswith('.py') and not nombre.startswith('test_'):
                    ruta = os.path.join(actual, nombre)
                    with open(ruta, encoding='utf-8') as archivo:
                        yield os.path.relpath(ruta, raiz), nombre, archivo.read()


class GuardiaTest(SimpleTestCase):
    def test_nadie_llama_a_marca_del_usuario_fuera_de_la_puerta(self):
        llamada = re.compile(r'\bmarca_del_usuario\(')
        fuera = [ruta for ruta, _nombre, texto in _fuentes() if ruta not in PUERTA and llamada.search(texto)]
        self.assertEqual(fuera, [], 'Pide la marca con crm.marcas.marca_activa')

    def test_el_contenido_con_ia_no_consulta_perfiles_por_su_cuenta(self):
        fuera = [ruta for ruta, nombre, texto in _fuentes()
                 if ruta.startswith('whatsapp') and CONTENIDO.match(nombre) and 'PerfilNegocioIA.objects' in texto]
        self.assertEqual(fuera, [], 'Pide la marca con crm.marcas (marca_activa, marca_de_cliente o marca_de_cuenta)')

    def test_la_guardia_ve_los_archivos_de_contenido(self):
        nombres = {nombre for ruta, nombre, _t in _fuentes() if ruta.startswith('whatsapp') and CONTENIDO.match(nombre)}
        for esperado in ('crear_con_ia.py', 'planificador.py', 'reel_clip.py', 'pauta_monitor.py', 'arte_compositor.py',
                         'funciones_borradores_ia.py', 'consumos_crear_ia.py'):
            self.assertIn(esperado, nombres)


class PuertaTest(Base):
    def test_marca_activa_da_lo_mismo_que_antes_para_cada_rol(self):
        for usuario in (self.dueno, self.supervisor, self.asesor, self.ajeno):
            self.assertEqual(marcas.marca_activa(usuario), eq.marca_del_usuario(usuario), usuario.username)
        self.assertEqual(marcas.marca_activa(self.supervisor), (self.perfil, 'supervisor'))
        self.assertEqual(marcas.marca_activa(self.asesor), (self.perfil, 'asesor'))
        self.assertEqual(marcas.marca_activa(self.ajeno), (self.perfil_ajeno, 'dueno'))

    def test_marca_de_cliente_y_de_cuenta_no_crean_nada(self):
        self.assertIsNone(marcas.marca_de_cliente(None))
        self.assertIsNone(marcas.marca_de_cliente(0))
        self.assertEqual(marcas.marca_de_cliente(self.dueno.pk), self.perfil)
        self.assertEqual(marcas.marca_de_cuenta(self.sesion), self.perfil)
        self.assertEqual(marcas.marca_de_cuenta(self.sesion_ajena), self.perfil_ajeno)
        antes = PerfilNegocioIA.objects.count()
        self.assertIsNone(marcas.marca_de_cliente(self.root.pk))
        self.assertIsNone(marcas.marca_de_cuenta(None))
        self.assertEqual(PerfilNegocioIA.objects.count(), antes)

    def test_una_marca_dada_de_baja_no_se_usa_en_las_cuentas(self):
        PerfilNegocioIA.objects.filter(pk=self.perfil.pk).update(status=False)
        self.assertIsNone(marcas.marca_de_cuenta(self.sesion))

    def test_los_consumidores_reciben_la_marca_del_dueno(self):
        from whatsapp import crear_con_ia, funciones_crear_ia, pauta_monitor, reel_clip
        for usuario in (self.dueno, self.supervisor, self.asesor):
            self.assertEqual(funciones_crear_ia.resumen_marca(usuario)['nombre'], 'Café Aurora', usuario.username)
        self.assertEqual(funciones_crear_ia.resumen_marca(self.ajeno)['nombre'], 'Otra marca')
        self.assertEqual(pauta_monitor.perfil_de(self.sesion), self.perfil)
        self.assertIn('principal', crear_con_ia.marca_para_arte(self.supervisor)['colores'])
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        from django.utils import timezone
        pieza = PublicacionProgramada.objects.create(titulo='Reel', tipo='reel', programada_para=timezone.now())
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.sesion, red='instagram')
        self.assertEqual(reel_clip.perfil_de_pieza(pieza), (self.dueno.pk, self.perfil))


class ModeloMarcaTest(Base):
    """Lote 1: la tabla `Marca` y las columnas `marca` (todas opcionales; vacías = la marca por defecto)."""

    def test_una_sola_marca_por_defecto_por_cliente(self):
        from django.db import IntegrityError, transaction
        from crm.models import Marca
        principal = Marca.objects.create(perfil=self.perfil, nombre='Café Aurora', por_defecto=True)
        Marca.objects.create(perfil=self.perfil, nombre='Aurora Pastelería')
        Marca.objects.create(perfil=self.perfil, nombre='Aurora Eventos')
        Marca.objects.create(perfil=self.perfil_ajeno, nombre='Otra marca', por_defecto=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Marca.objects.create(perfil=self.perfil, nombre='Otra por defecto', por_defecto=True)
        principal.status = False
        principal.save()
        Marca.objects.create(perfil=self.perfil, nombre='Nueva por defecto', por_defecto=True)
        self.assertEqual(self.perfil.marcas.filter(status=True).count(), 3)

    def test_la_voz_es_una_por_marca_y_una_sin_marca_por_cliente(self):
        from django.db import IntegrityError, transaction
        from crm.models import Marca, MarcaEquipo
        uno = Marca.objects.create(perfil=self.perfil, nombre='Uno', por_defecto=True)
        dos = Marca.objects.create(perfil=self.perfil, nombre='Dos')
        MarcaEquipo.objects.create(perfil=self.perfil, equipo=self.base)
        MarcaEquipo.objects.create(perfil=self.perfil, marca=uno, equipo=self.base)
        MarcaEquipo.objects.create(perfil=self.perfil, marca=dos, equipo=self.base)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MarcaEquipo.objects.create(perfil=self.perfil, marca=dos, equipo=self.base)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MarcaEquipo.objects.create(perfil=self.perfil, equipo=self.base)

    def test_las_columnas_nuevas_nacen_vacias(self):
        from django.utils import timezone
        from crm.models import ProductoIA, ServicioIA
        from whatsapp.models import BorradorCrearIA, PublicacionProgramada
        self.assertIsNone(self.sesion.marca)
        producto = ProductoIA.objects.create(perfil=self.perfil, nombre='Café', precio=5)
        servicio = ServicioIA.objects.create(perfil=self.perfil, nombre='Catación')
        borrador = BorradorCrearIA.objects.create(usuario=self.dueno, perfil=self.perfil)
        pieza = PublicacionProgramada.objects.create(titulo='Pieza', programada_para=timezone.now())
        for fila in (producto, servicio, borrador, pieza):
            self.assertIsNone(fila.marca_id, type(fila).__name__)

    def test_dar_de_baja_una_marca_no_borra_lo_que_apunta_a_ella(self):
        from crm.models import Marca, ProductoIA
        marca = Marca.objects.create(perfil=self.perfil, nombre='Uno')
        producto = ProductoIA.objects.create(perfil=self.perfil, marca=marca, nombre='Café', precio=5)
        self.sesion.marca = marca
        self.sesion.save()
        marca.status = False
        marca.save()
        producto.refresh_from_db()
        self.sesion.refresh_from_db()
        self.assertEqual((producto.marca_id, self.sesion.marca_id), (marca.pk, marca.pk))

    def test_el_logo_acepta_solo_imagenes(self):
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile
        from crm.models import Marca
        marca = Marca(perfil=self.perfil, nombre='Uno', logo=SimpleUploadedFile('logo.gif', b'GIF89a'))
        with self.assertRaises(ValidationError) as error:
            marca.full_clean()
        self.assertIn('logo', error.exception.message_dict)

    def test_los_nombres_de_restricciones_no_pasan_de_30_caracteres(self):
        from crm.models import Marca, MarcaEquipo
        for modelo in (Marca, MarcaEquipo):
            for restriccion in modelo._meta.constraints:
                self.assertLessEqual(len(restriccion.name), 30, restriccion.name)

    def test_la_puerta_sigue_dando_el_perfil_de_siempre(self):
        from crm.models import Marca
        Marca.objects.create(perfil=self.perfil, nombre='Café Aurora', por_defecto=True)
        self.assertEqual(marcas.marca_activa(self.supervisor), (self.perfil, 'supervisor'))
        self.assertEqual(marcas.marca_de_cuenta(self.sesion), self.perfil)


class MigracionMarcasTest(SimpleTestCase):
    """Corre en el árbol ya migrado: la migración del lote 1 solo crea `Marca` y agrega columnas opcionales; los modelos
    y las migraciones coinciden."""

    def test_los_modelos_coinciden_con_las_migraciones(self):
        import django.apps
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        detector = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(django.apps.apps))
        cambios = detector.changes(graph=cargador.graph)
        self.assertNotIn('crm', cambios)
        self.assertNotIn('whatsapp', cambios)

    def test_la_migracion_del_lote_1_solo_agrega(self):
        from django.db.migrations.loader import MigrationLoader
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        crea = [m for (app, _n), m in cargador.disk_migrations.items() if app == 'crm'
                and any(op.__class__.__name__ == 'CreateModel' and op.name == 'Marca' for op in m.operations)]
        self.assertEqual(len(crea), 1)
        permitidas = {'CreateModel', 'AddField', 'AlterField', 'AddConstraint'}
        lote = list(crea)
        lote += [m for (app, _n), m in cargador.disk_migrations.items() if app == 'whatsapp'
                 and any(op.__class__.__name__ == 'AddField' and op.name == 'marca' for op in m.operations)]
        self.assertEqual(len(lote), 2)
        for migracion in lote:
            for op in migracion.operations:
                self.assertIn(op.__class__.__name__, permitidas, (migracion.name, op))
                if op.__class__.__name__ == 'AddField':
                    self.assertTrue(op.field.null or op.field.has_default(), (migracion.name, op.name))


class MarcaPorDefectoTest(Base):
    """Lote 2: `Marca` es la fuente de verdad de la identidad y la marca por defecto se copia al perfil, al tema y a la
    `Empresa`, que siguen leyendo los agentes, la administración, el inicio y la bienvenida."""

    def setUp(self):
        super().setUp()
        import shutil
        import tempfile
        from django.test import override_settings
        medios = tempfile.mkdtemp(prefix='marcas_l2_')
        self.addCleanup(shutil.rmtree, medios, True)
        ajuste = override_settings(MEDIA_ROOT=medios)
        ajuste.enable()
        self.addCleanup(ajuste.disable)

    def _logo(self, nombre='logo.png'):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        salida = io.BytesIO()
        Image.new('RGBA', (40, 30), (30, 60, 140, 255)).save(salida, 'PNG')
        return SimpleUploadedFile(nombre, salida.getvalue(), content_type='image/png')

    def test_se_crea_una_sola_vez_con_la_identidad_que_ya_tenia(self):
        from crm import tema_resolucion as tema
        from crm.models import Marca
        from seguridad.models import Empresa
        PerfilNegocioIA.objects.filter(pk=self.perfil.pk).update(descripcion_empresa='Café de especialidad',
                                                                  publico_objetivo='Oficinistas', localidad='Quito',
                                                                  tipografia='elegante')
        tema._escribir_guardado(self.dueno.pk, '#1d4ed8', '#64748b', None)
        empresa = Empresa.objects.create(nombre='Aurora')
        empresa.responsables.add(self.dueno)
        empresa.logo = 'empresa/logo/aurora.png'
        empresa.save()
        self.perfil.refresh_from_db()
        marca = marcas.marca_por_defecto(self.perfil)
        self.assertEqual((marca.nombre, marca.descripcion, marca.publico_objetivo, marca.localidad, marca.tipografia),
                         ('Café Aurora', 'Café de especialidad', 'Oficinistas', 'Quito', 'elegante'))
        self.assertEqual(marcas.colores_guardados(marca), ('#1d4ed8', '#64748b'))
        self.assertEqual(marca.logo.name, 'empresa/logo/aurora.png')
        self.assertTrue(marca.por_defecto)
        self.assertEqual(marcas.marca_por_defecto(self.perfil), marca)
        self.assertEqual(Marca.objects.filter(perfil=self.perfil).count(), 1)
        self.assertIsNone(marcas.marca_por_defecto(None))

    def test_sin_colores_propios_sigue_a_la_plataforma(self):
        marca = marcas.marca_por_defecto(self.perfil)
        self.assertEqual(marca.colores, {})
        self.assertIsNone(marcas.colores_guardados(marca))
        self.assertEqual(marca.logo.name or '', '')

    def test_guardar_identidad_se_copia_al_perfil_solo_en_la_marca_por_defecto(self):
        from crm.models import Marca
        marca = marcas.marca_por_defecto(self.perfil)
        marcas.guardar_identidad(marca, self.dueno.pk, nombre='Aurora Café', descripcion='Tostadores', tipografia='impacto')
        self.perfil.refresh_from_db()
        self.assertEqual((self.perfil.nombre_empresa, self.perfil.descripcion_empresa, self.perfil.tipografia),
                         ('Aurora Café', 'Tostadores', 'impacto'))
        otra = Marca.objects.create(perfil=self.perfil, nombre='Aurora Pastelería')
        marcas.guardar_identidad(otra, self.dueno.pk, nombre='Pastelería', descripcion='Postres')
        self.perfil.refresh_from_db()
        self.assertEqual((self.perfil.nombre_empresa, self.perfil.descripcion_empresa), ('Aurora Café', 'Tostadores'))
        self.assertEqual(Marca.objects.get(pk=otra.pk).nombre, 'Pastelería')

    def test_colores_y_logo_se_copian_al_tema_y_a_la_empresa_sin_pisarse(self):
        from crm import tema_resolucion as tema
        from seguridad.models import Empresa
        marca = marcas.marca_por_defecto(self.perfil)
        vieja = marcas.marca_por_defecto(self.perfil)
        marcas.guardar_colores(marca, ('#1d4ed8', '#64748b'), None)
        self.assertEqual(tema._leer_guardado(self.dueno.pk), ('#1d4ed8', '#64748b'))
        marcas.guardar_logo(vieja, self._logo(), self.dueno.pk)
        marca.refresh_from_db()
        self.assertEqual(marcas.colores_guardados(marca), ('#1d4ed8', '#64748b'))
        empresa = Empresa.objects.get(responsables=self.dueno)
        self.assertEqual(empresa.logo.name, marca.logo.name)
        self.assertTrue(marca.logo.name.startswith('marca/logos/'))
        marcas.guardar_colores(marca, None, None)
        self.assertIsNone(tema._leer_guardado(self.dueno.pk))
        marca.refresh_from_db()
        self.assertEqual(marca.colores, {})

    def test_la_ia_y_el_arte_leen_la_marca_no_el_perfil(self):
        from crm import equipos_marca_identidad as identidad
        from crm import equipos_marca_motor as motor
        from crm.models import Marca
        from whatsapp import funciones_crear_ia, planificador
        marca = marcas.marca_por_defecto(self.perfil)
        Marca.objects.filter(pk=marca.pk).update(nombre='Solo en la marca', descripcion='Desde Marca', tipografia='fuerte',
                                                 colores={'primario': '#112233', 'secundario': '#445566'})
        datos = motor.datos_de_marca(self.perfil, None)
        self.assertEqual((datos.nombre, datos.descripcion), ('Solo en la marca', 'Desde Marca'))
        self.assertEqual(identidad.colores_de(self.perfil, None)['primario'], '#112233')
        resumen = funciones_crear_ia.resumen_marca(self.dueno)
        self.assertEqual((resumen['nombre'], resumen['letra_clave']), ('Solo en la marca', 'fuerte'))
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        from django.utils import timezone
        pieza = PublicacionProgramada.objects.create(titulo='Reel', tipo='reel', programada_para=timezone.now())
        destino = DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.sesion, red='instagram')
        self.assertEqual(planificador._marca_de(self.dueno.pk, [destino]), ('Solo en la marca', '#112233'))

    def test_la_administracion_de_empresas_lleva_el_logo_a_la_marca(self):
        from seguridad.models import Empresa
        marca = marcas.marca_por_defecto(self.perfil)
        empresa = Empresa.objects.create(nombre='Aurora')
        empresa.responsables.add(self.dueno)
        empresa.logo = 'empresa/logo/nuevo.png'
        empresa.save()
        marcas.al_cambiar_empresa(empresa, self.root.pk)
        marca.refresh_from_db()
        self.assertEqual(marca.logo.name, 'empresa/logo/nuevo.png')
        self.assertIsNone(marcas.marca_por_defecto(self.perfil_ajeno).logo.name or None)


class PantallasMarcaTest(MarcaPorDefectoTest):
    """Mi marca y la bienvenida guardan en la marca; el perfil queda igual que antes."""

    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        from crm.test_equipos_marca import crear_base_inicial  # noqa: F401
        grupo = Group.objects.create(name='Marketing marcas')
        rol, _ = GroupModulo.objects.get_or_create(group=grupo)
        rol.modulos.add(Modulo.objects.create(url='/crm/perfil_empresa/', nombre='Mi marca'))
        self.dueno.groups.add(grupo)

    def _post(self, datos):
        import json
        from django.test import Client
        cliente = Client()
        cliente.force_login(self.dueno)
        respuesta = cliente.post('/crm/perfil_empresa/', datos)
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)

    def test_mi_marca_guarda_en_la_marca_y_en_el_perfil(self):
        datos = {'action': 'guardar_tu_marca', 'nombre_empresa': 'Aurora Café', 'descripcion_empresa': 'Tostadores',
                 'color_principal': '#1d4ed8', 'color_secundario': '#64748b', 'logo': self._logo()}
        self.assertEqual(self._post(datos), [{'error': False, 'reload': True}])
        marca = marcas.marca_por_defecto(self.perfil)
        self.perfil.refresh_from_db()
        self.assertEqual((marca.nombre, marca.descripcion), ('Aurora Café', 'Tostadores'))
        self.assertEqual((self.perfil.nombre_empresa, self.perfil.descripcion_empresa), ('Aurora Café', 'Tostadores'))
        self.assertEqual(marcas.colores_guardados(marca), ('#1d4ed8', '#64748b'))
        self.assertTrue(marca.logo.name.startswith('marca/logos/'))
        self.assertEqual(self._post({'action': 'guardar_tipografia', 'tipografia': 'editorial'}),
                         [{'error': False, 'reload': True}])
        marca.refresh_from_db()
        self.perfil.refresh_from_db()
        self.assertEqual((marca.tipografia, self.perfil.tipografia), ('editorial', 'editorial'))
        datos = {'action': 'guardar_voz', 'publico_objetivo': 'Oficinistas', 'localidad': 'Quito', 'sitio_web': '',
                 'tono': 'Cercano', 'idioma': 'Español', 'palabras_si': '', 'palabras_no': '', 'hashtags': '',
                 'cierre': '', 'usar_emojis': '1'}
        self.assertEqual(self._post(datos), [{'error': False, 'reload': True, 'pestana': 'tono'}])
        marca.refresh_from_db()
        self.perfil.refresh_from_db()
        self.assertEqual((marca.publico_objetivo, marca.localidad), ('Oficinistas', 'Quito'))
        self.assertEqual((self.perfil.publico_objetivo, self.perfil.localidad, self.perfil.nombre_empresa),
                         ('Oficinistas', 'Quito', 'Aurora Café'))


class VariasMarcasTest(Base):
    """Lote 3a: crear, copiar, elegir la por defecto, dar de baja y asignar cuentas; la voz es una por marca."""

    def test_crear_una_marca_vacia_y_validar_el_nombre(self):
        nueva = marcas.crear_marca(self.perfil, '  Aurora   Pastelería ', self.dueno.pk)
        self.assertEqual((nueva.nombre, nueva.por_defecto, nueva.descripcion), ('Aurora Pastelería', False, ''))
        self.assertEqual([m.nombre for m in marcas.marcas_de(self.perfil)], ['Café Aurora', 'Aurora Pastelería'])
        for nombre in ('', '   ', 'x' * 201):
            with self.assertRaisesMessage(ValueError, marcas.TEXTO_SIN_NOMBRE):
                marcas.crear_marca(self.perfil, nombre)
        with self.assertRaisesMessage(ValueError, marcas.TEXTO_NOMBRE_REPETIDO):
            marcas.crear_marca(self.perfil, 'aurora pastelería')
        with self.assertRaisesMessage(ValueError, 'Solo puedes copiar una de tus marcas.'):
            marcas.crear_marca(self.perfil, 'Otra', copiar_de=marcas.marca_por_defecto(self.perfil_ajeno))

    def test_copiar_lleva_identidad_voz_y_ajustes(self):
        from crm.models import AjusteExpertoMarca
        principal = marcas.marca_por_defecto(self.perfil)
        marcas.guardar_identidad(principal, self.dueno.pk, descripcion='Café de especialidad', tipografia='elegante')
        voz = eq.marca_equipo_para_guardar(self.perfil, self.base)
        voz.tono, voz.hashtags = 'Cercano', '#CafeAurora'
        voz.save()
        AjusteExpertoMarca.objects.create(marca_equipo=voz, rol='redactor', instrucciones_extra='Frases cortas')
        copia = marcas.crear_marca(self.perfil, 'Aurora Eventos', self.dueno.pk, copiar_de=principal)
        self.assertEqual((copia.descripcion, copia.tipografia), ('Café de especialidad', 'elegante'))
        voz_copia = eq.marca_equipo_de(self.perfil, copia)
        self.assertNotEqual(voz_copia.pk, voz.pk)
        self.assertEqual((voz_copia.tono, voz_copia.hashtags, voz_copia.marca_id), ('Cercano', '#CafeAurora', copia.pk))
        self.assertEqual(voz_copia.ajustes.get().instrucciones_extra, 'Frases cortas')
        self.assertEqual(eq.marca_equipo_de(self.perfil).pk, voz.pk)

    def test_marca_del_cliente_solo_da_las_suyas(self):
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        ajena = marcas.marca_por_defecto(self.perfil_ajeno)
        self.assertEqual(marcas.marca_del_cliente(self.perfil, str(nueva.pk)), nueva)
        for valor in (ajena.pk, '', None, 'abc', '-1', '1 OR 1=1', '9' * 40, 999999):
            self.assertIsNone(marcas.marca_del_cliente(self.perfil, valor), valor)

    def test_usar_por_defecto_cambia_la_marca_que_ven_el_perfil_y_la_ia(self):
        from crm import tema_resolucion as tema
        from crm.models import Marca
        principal = marcas.marca_por_defecto(self.perfil)
        voz_vieja = eq.marca_equipo_para_guardar(self.perfil, self.base)
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería', self.dueno.pk)
        marcas.guardar_identidad(nueva, self.dueno.pk, descripcion='Postres')
        marcas.guardar_colores(nueva, ('#112233', '#445566'), None)
        voz_nueva = eq.marca_equipo_para_guardar(self.perfil, self.base, nueva)
        marcas.usar_por_defecto(nueva, None)
        self.assertEqual(list(Marca.objects.filter(perfil=self.perfil, por_defecto=True).values_list('pk', flat=True)),
                         [nueva.pk])
        self.perfil.refresh_from_db()
        self.assertEqual((self.perfil.nombre_empresa, self.perfil.descripcion_empresa), ('Aurora Pastelería', 'Postres'))
        self.assertEqual(tema._leer_guardado(self.dueno.pk), ('#112233', '#445566'))
        voz_vieja.refresh_from_db()
        self.assertEqual(voz_vieja.marca_id, principal.pk)
        self.assertEqual(eq.marca_equipo_de(self.perfil).pk, voz_nueva.pk)
        principal.refresh_from_db()
        self.assertEqual(eq.marca_equipo_de(self.perfil, principal).pk, voz_vieja.pk)
        self.assertEqual(marcas.marca_por_defecto(self.perfil), nueva)

    def test_dar_de_baja_devuelve_las_cuentas_a_la_marca_por_defecto(self):
        principal = marcas.marca_por_defecto(self.perfil)
        with self.assertRaisesMessage(ValueError, marcas.TEXTO_BAJA_POR_DEFECTO):
            marcas.dar_de_baja(principal)
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        voz = eq.marca_equipo_para_guardar(self.perfil, self.base, nueva)
        marcas.asignar_cuentas(nueva, [self.sesion.pk])
        marcas.dar_de_baja(nueva, self.dueno.pk)
        self.sesion.refresh_from_db()
        voz.refresh_from_db()
        self.assertIsNone(self.sesion.marca_id)
        self.assertFalse(voz.status)
        self.assertEqual([m.pk for m in marcas.marcas_de(self.perfil)], [principal.pk])
        otra = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        self.assertNotEqual(otra.pk, nueva.pk)

    def test_asignar_cuentas_solo_toca_las_del_dueno(self):
        from whatsapp.models import SesionWhatsApp
        segunda = SesionWhatsApp.objects.create(nombre='Aurora Postres', proveedor='facebook', estado='conectado',
                                                usuario=self.dueno, session_id='fb-aurora')
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        self.assertEqual(marcas.asignar_cuentas(nueva, [segunda.pk, self.sesion_ajena.pk, 'x']), 1)
        segunda.refresh_from_db()
        self.sesion_ajena.refresh_from_db()
        self.assertEqual((segunda.marca_id, self.sesion_ajena.marca_id), (nueva.pk, None))
        self.assertEqual(marcas.asignar_cuentas(nueva, [self.sesion.pk]), 2)
        segunda.refresh_from_db()
        self.sesion.refresh_from_db()
        self.assertEqual((segunda.marca_id, self.sesion.marca_id), (None, nueva.pk))
        self.assertEqual([c.pk for c in marcas.cuentas_de(self.perfil)], sorted([c.pk for c in (self.sesion, segunda)],
                         key=lambda pk: (SesionWhatsApp.objects.get(pk=pk).proveedor,)))

    def test_renombrar_valida_como_al_crear(self):
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        with self.assertRaisesMessage(ValueError, marcas.TEXTO_NOMBRE_REPETIDO):
            marcas.renombrar(nueva, 'café aurora')
        marcas.renombrar(nueva, 'Aurora Postres')
        nueva.refresh_from_db()
        self.assertEqual(nueva.nombre, 'Aurora Postres')


class PantallaVariasMarcasTest(Base):
    """Lote 3b: pestañas de marcas en Mi marca; cada acción trabaja sobre la marca de `?marca=`."""
    URL = '/crm/perfil_empresa/'

    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Marketing varias marcas')
        rol, _ = GroupModulo.objects.get_or_create(group=grupo)
        rol.modulos.add(Modulo.objects.create(url=self.URL, nombre='Mi marca'))
        for usuario in (self.dueno, self.supervisor, self.asesor, self.ajeno):
            usuario.groups.add(grupo)

    def cliente(self, usuario):
        from django.test import Client
        cliente = Client()
        cliente.force_login(usuario)
        return cliente

    def post(self, usuario, datos, marca=None):
        import json
        url = self.URL + (f'?marca={marca.pk}' if marca is not None else '')
        respuesta = self.cliente(usuario).post(url, datos)
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)

    def test_las_pestanas_muestran_las_marcas_y_nueva_marca_solo_a_quien_puede(self):
        html = self.cliente(self.dueno).get(self.URL).content.decode()
        self.assertIn('mm-marcas-pestanas', html)
        self.assertIn('Café Aurora', html)
        self.assertIn('#mm-modal-nueva-marca', html)
        self.assertIn('Cuentas de esta marca', html)
        self.assertIn('Café Aurora', html)
        self.assertNotIn('Otra marca', html)
        asesor = self.cliente(self.asesor).get(self.URL).content.decode()
        self.assertIn('mm-marcas-pestanas', asesor)
        self.assertNotIn('#mm-modal-nueva-marca', asesor)

    def test_crear_marca_lleva_a_su_pestana_y_se_edita_aparte(self):
        respuesta = self.post(self.dueno, {'action': 'crear_marca', 'nombre': 'Aurora Pastelería', 'copiar_de': ''})
        nueva = marcas.marcas_de(self.perfil)[1]
        self.assertEqual(respuesta, [{'error': False, 'to': f'{self.URL}?marca={nueva.pk}#mm-form-marca'}])
        html = self.cliente(self.dueno).get(self.URL, {'marca': nueva.pk}).content.decode()
        self.assertIn(f'href="{self.URL}?marca={nueva.pk}" aria-current="page"', html)
        self.assertIn('value="Aurora Pastelería"', html)
        datos = {'action': 'guardar_tu_marca', 'nombre_empresa': 'Aurora Postres', 'descripcion_empresa': 'Postres finos'}
        self.assertEqual(self.post(self.dueno, datos, nueva), [{'error': False, 'reload': True}])
        nueva.refresh_from_db()
        self.perfil.refresh_from_db()
        self.assertEqual((nueva.nombre, nueva.descripcion), ('Aurora Postres', 'Postres finos'))
        self.assertEqual(self.perfil.nombre_empresa, 'Café Aurora')
        self.assertEqual(marcas.marca_por_defecto(self.perfil).nombre, 'Café Aurora')

    def test_la_voz_y_la_letra_se_guardan_en_la_marca_elegida(self):
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        datos = {'action': 'guardar_voz', 'publico_objetivo': 'Familias', 'localidad': 'Cuenca', 'sitio_web': '',
                 'tono': 'Dulce', 'idioma': 'Español', 'palabras_si': '', 'palabras_no': '', 'hashtags': '#Postres',
                 'cierre': '', 'usar_emojis': '1'}
        self.assertEqual(self.post(self.dueno, datos, nueva), [{'error': False, 'reload': True, 'pestana': 'tono'}])
        self.assertEqual(self.post(self.dueno, {'action': 'guardar_tipografia', 'tipografia': 'manuscrita'}, nueva),
                         [{'error': False, 'reload': True}])
        nueva.refresh_from_db()
        self.assertEqual((nueva.publico_objetivo, nueva.localidad, nueva.tipografia), ('Familias', 'Cuenca', 'manuscrita'))
        self.assertEqual(eq.marca_equipo_de(self.perfil, nueva).tono, 'Dulce')
        self.assertIsNone(eq.marca_equipo_de(self.perfil))
        self.perfil.refresh_from_db()
        self.assertNotEqual(self.perfil.tipografia, 'manuscrita')
        self.assertIsNone(marcas.elegida(self.perfil))

    def test_una_marca_ajena_o_rara_en_la_url_usa_la_por_defecto(self):
        ajena = marcas.marca_por_defecto(self.perfil_ajeno)
        for valor in (ajena.pk, 'abc', '999999'):
            datos = {'action': 'guardar_tipografia', 'tipografia': 'impacto'}
            respuesta = self.cliente(self.dueno).post(f'{self.URL}?marca={valor}', datos)
            self.assertEqual(respuesta.status_code, 200)
        ajena.refresh_from_db()
        self.assertNotEqual(ajena.tipografia, 'impacto')
        self.assertEqual(marcas.marca_por_defecto(self.perfil).tipografia, 'impacto')

    def test_cuentas_por_defecto_y_baja(self):
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        self.assertEqual(self.post(self.dueno, {'action': 'asignar_cuentas', 'cuentas': [self.sesion.pk]}, nueva),
                         [{'error': False, 'reload': True}])
        self.sesion.refresh_from_db()
        self.assertEqual(self.sesion.marca_id, nueva.pk)
        html = self.cliente(self.dueno).get(self.URL).content.decode()
        self.assertIn('hoy en «Aurora Pastelería»', html)
        self.assertEqual(self.post(self.supervisor, {'action': 'usar_por_defecto'}, nueva), [{'error': False, 'reload': True}])
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.nombre_empresa, 'Aurora Pastelería')
        anterior = [m for m in marcas.marcas_de(self.perfil) if not m.por_defecto][0]
        self.assertEqual(self.post(self.dueno, {'action': 'baja_marca'}, nueva),
                         [{'error': True, 'message': marcas.TEXTO_BAJA_POR_DEFECTO}])
        self.assertEqual(self.post(self.dueno, {'action': 'baja_marca'}, anterior),
                         [{'error': False, 'to': self.URL}])
        self.assertEqual([m.pk for m in marcas.marcas_de(self.perfil)], [nueva.pk])

    def test_el_asesor_no_crea_ni_cambia_marcas(self):
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        for datos in ({'action': 'crear_marca', 'nombre': 'Intrusa'}, {'action': 'usar_por_defecto'},
                      {'action': 'baja_marca'}, {'action': 'asignar_cuentas', 'cuentas': [self.sesion.pk]}):
            respuesta = self.post(self.asesor, datos, nueva)
            self.assertTrue(respuesta[0]['error'], datos)
        self.assertEqual(len(marcas.marcas_de(self.perfil)), 2)
        self.assertTrue(marcas.marca_por_defecto(self.perfil).nombre, 'Café Aurora')
        self.sesion.refresh_from_db()
        self.assertIsNone(self.sesion.marca_id)

    def test_productos_de_cada_marca_y_para_todas(self):
        from crm.models import ProductoIA
        principal = marcas.marca_por_defecto(self.perfil)
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        self.post(self.dueno, {'action': 'addproducto', 'nombre': 'Torta', 'precio': '20'}, nueva)
        self.post(self.dueno, {'action': 'addproducto', 'nombre': 'Taza', 'precio': '5', 'para_todas': 'on'}, nueva)
        self.post(self.dueno, {'action': 'addproducto', 'nombre': 'Café molido', 'precio': '12'}, principal)
        filas = dict(ProductoIA.objects.filter(perfil=self.perfil).values_list('nombre', 'marca_id'))
        self.assertEqual(filas, {'Torta': nueva.pk, 'Taza': None, 'Café molido': principal.pk})
        self.assertEqual({p.nombre for p in marcas.productos_de(principal)}, {'Taza', 'Café molido'})
        self.assertEqual({p.nombre for p in marcas.productos_de(nueva)}, {'Torta', 'Taza'})
        html = self.cliente(self.dueno).get(self.URL, {'action': 'addproducto', 'marca': nueva.pk}).content.decode()
        self.assertIn('Para todas mis marcas', html)


class PasosDeLaMarcaTest(PantallaVariasMarcasTest):
    """La guía «Arma tu marca en 4 pasos»: lo hecho lleva check y el siguiente se resalta."""

    def test_los_pasos_avanzan_con_lo_que_se_guarda(self):
        from crm import funciones_marca
        from crm.models import ProductoIA
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        pasos = funciones_marca.pasos_de_la_marca(self.perfil, nueva, funciones_marca.cuentas_de_la_marca(self.perfil, nueva))
        self.assertEqual(([p['hecho'] for p in pasos['lista']], pasos['siguiente']), ([False, False, False, False], 1))
        marcas.guardar_identidad(nueva, self.dueno.pk, descripcion='Postres')
        marcas.asignar_cuentas(nueva, [self.sesion.pk])
        pasos = funciones_marca.pasos_de_la_marca(self.perfil, nueva, funciones_marca.cuentas_de_la_marca(self.perfil, nueva))
        self.assertEqual(([p['hecho'] for p in pasos['lista']], pasos['siguiente'], pasos['hechos']),
                         ([True, False, True, False], 2, 2))
        html = self.cliente(self.dueno).get(self.URL, {'marca': nueva.pk}).content.decode()
        self.assertIn('Arma «Aurora Pastelería» en 4 pasos', html)
        self.assertIn('2 de 4 listos', html)
        self.assertIn('mm-paso mm-paso-actual" href="#mm-form-marca"', html)
        marcas.guardar_logo(nueva, 'marca/logos/postres.png', self.dueno.pk)
        ProductoIA.objects.create(perfil=self.perfil, marca=nueva, nombre='Torta', precio=20)
        html = self.cliente(self.dueno).get(self.URL, {'marca': nueva.pk}).content.decode()
        self.assertIn('«Aurora Pastelería» está lista: la IA ya la usa.', html)
        self.assertNotIn('en 4 pasos', html)


class GenerarConMarcaTest(Base):
    """Lote 4: Generar con IA trabaja con la marca de `?marca=` y el idioma elegido."""
    CREAR = '/publicaciones/generar-con-ia/'

    def _peticion(self, usuario, metodo='get', **datos):
        from django.test import RequestFactory
        fabrica = RequestFactory()
        peticion = getattr(fabrica, metodo)(self.CREAR, datos)
        peticion.user = usuario
        return peticion

    def test_el_decorador_fija_marca_e_idioma_solo_durante_la_peticion(self):
        from crm import equipos_marca_motor as motor
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        vistos = {}

        @marcas.con_marca_de_la_peticion
        def vista(request):
            vistos['marca'] = marcas.marca_de(self.perfil)
            vistos['idioma'] = motor.datos_de_marca(self.perfil, None).idioma
            return 'ok'

        self.assertEqual(vista(self._peticion(self.dueno, marca=nueva.pk, idioma='english')), 'ok')
        self.assertEqual((vistos['marca'], vistos['idioma']), (nueva, 'English'))
        self.assertIsNone(marcas.elegida(self.perfil))
        self.assertEqual(marcas.idioma_elegido(), '')
        vista(self._peticion(self.supervisor, 'post', marca=nueva.pk, idioma='klingon'))
        self.assertEqual((vistos['marca'], vistos['idioma']), (nueva, 'Español'))
        ajena = marcas.marca_por_defecto(self.perfil_ajeno)
        vista(self._peticion(self.dueno, marca=ajena.pk))
        self.assertTrue(vistos['marca'].por_defecto)
        self.assertEqual(vistos['marca'].perfil_id, self.perfil.pk)

    def test_al_reabrir_un_borrador_vuelve_su_marca(self):
        from whatsapp.models import BorradorCrearIA
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        borrador = BorradorCrearIA.objects.create(usuario=self.dueno, perfil=self.perfil, marca=nueva)
        vistos = {}

        @marcas.con_marca_de_la_peticion
        def vista(request):
            vistos['marca'] = marcas.marca_de(self.perfil)

        vista(self._peticion(self.dueno, borrador=borrador.pk))
        self.assertEqual(vistos['marca'], nueva)
        vista(self._peticion(self.supervisor, borrador=borrador.pk))
        self.assertTrue(vistos['marca'].por_defecto)

    def test_contexto_url_textos_y_cuentas_de_otra_marca(self):
        import json
        from crm.models import ProductoIA
        from whatsapp import funciones_crear_ia
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        ProductoIA.objects.create(perfil=self.perfil, marca=nueva, nombre='Torta de chocolate', precio='25.50')
        ProductoIA.objects.create(perfil=self.perfil, nombre='Taza', precio='5')
        ProductoIA.objects.create(perfil=self.perfil, marca=marcas.marca_por_defecto(self.perfil), nombre='Café molido', precio='12')
        ficha = marcas.fijar(nueva)
        try:
            elegir = funciones_crear_ia.elegir_marca(self.dueno)
            grupos = funciones_crear_ia.cuentas_por_red(self.dueno)
        finally:
            marcas.soltar(ficha)
        self.assertEqual(elegir['url'], f'{self.CREAR}?marca={nueva.pk}')
        self.assertEqual([m.nombre for m in elegir['marcas']], ['Café Aurora', 'Aurora Pastelería'])
        textos = json.loads(elegir['textos'])
        etiquetas = [t['etiqueta'] for t in textos]
        self.assertIn('Producto: Torta de chocolate · $25.50', etiquetas)
        self.assertIn('Producto: Taza · $5', etiquetas)
        self.assertNotIn('Café molido', ' '.join(etiquetas))
        self.assertEqual(textos[0]['campos'], {'titulo_arte': 'Torta de chocolate', 'precio': '$25.50'})
        cuentas = [c for g in grupos for c in g['cuentas']]
        self.assertEqual(cuentas[0]['otra_marca'], 'tu marca por defecto')
        self.assertFalse(cuentas[0]['marcada'])
        marcas.asignar_cuentas(nueva, [self.sesion.pk])
        ficha = marcas.fijar(nueva)
        try:
            cuentas = [c for g in funciones_crear_ia.cuentas_por_red(self.dueno) for c in g['cuentas']]
        finally:
            marcas.soltar(ficha)
        self.assertEqual(cuentas[0]['otra_marca'], '')

    def test_la_pieza_y_el_borrador_guardan_su_marca(self):
        from django.utils import timezone
        from whatsapp import funciones_borradores_ia
        from whatsapp.models import BorradorCrearIA, PublicacionProgramada
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        pieza = PublicacionProgramada.objects.create(titulo='Post', programada_para=timezone.now())
        ficha = marcas.fijar(nueva)
        try:
            marcas.marcar_pieza(pieza, self.dueno)
            borrador = funciones_borradores_ia.asegurar(self.dueno, '', 'publicacion')
        finally:
            marcas.soltar(ficha)
        self.assertEqual(PublicacionProgramada.objects.get(pk=pieza.pk).marca, nueva)
        self.assertIsNotNone(borrador)
        self.assertIn(BorradorCrearIA.objects.get(pk=borrador.pk).marca_id, (None, nueva.pk))

    def test_la_pantalla_muestra_marca_idioma_y_textos(self):
        from django.contrib.auth.models import Group
        from django.test import Client
        from crm.models import ProductoIA
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Generar marcas')
        rol, _ = GroupModulo.objects.get_or_create(group=grupo)
        rol.modulos.add(Modulo.objects.create(url=self.CREAR, nombre='Generar con IA'),
                        Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.dueno.groups.add(grupo)
        nueva = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        ProductoIA.objects.create(perfil=self.perfil, marca=nueva, nombre='Torta', precio='20')
        cliente = Client()
        cliente.force_login(self.dueno)
        html = cliente.get(self.CREAR, {'marca': nueva.pk}).content.decode()
        self.assertIn('¿Para qué marca?', html)
        self.assertIn(f'<option value="{nueva.pk}" selected>Aurora Pastelería</option>', html)
        self.assertIn(f'data-ci-url="{self.CREAR}?marca={nueva.pk}"', html)
        self.assertIn('data-ci-idioma', html)
        self.assertIn('Usar de mi marca', html)
        self.assertIn('/static/js/whatsapp/crear_ia_marca.js?v1.1', html)


class MisPostsMarcaTest(Base):
    """Mis posts: cada tarjeta muestra su marca; se filtra por marca y se busca por nombre."""

    def setUp(self):
        super().setUp()
        from django.utils import timezone
        from whatsapp.models import BorradorCrearIA, DestinoPublicacion, PublicacionProgramada
        self.principal = marcas.marca_por_defecto(self.perfil)
        self.infra = marcas.crear_marca(self.perfil, 'InfraOpera')
        BorradorCrearIA.objects.create(usuario=self.dueno, perfil=self.perfil, titulo='Navidad ReadyFy viejo')
        BorradorCrearIA.objects.create(usuario=self.dueno, perfil=self.perfil, marca=self.infra, titulo='Navidad InfraOpera')
        pieza = PublicacionProgramada.objects.create(titulo='Promo drones', generado_con_ia=True, estado='borrador',
                                                     programada_para=timezone.now(), marca=self.infra)
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.sesion, red='instagram')

    def test_filtra_por_marca_busca_y_cada_tarjeta_trae_su_marca(self):
        from whatsapp import funciones_crear_ia
        todo = funciones_crear_ia.vista_mis_posts(self.dueno)
        self.assertEqual(todo['total'], 3)
        self.assertEqual({t['titulo']: t['marca'].nombre for t in todo['tarjetas']},
                         {'Navidad ReadyFy viejo': 'Café Aurora', 'Navidad InfraOpera': 'InfraOpera', 'Promo drones': 'InfraOpera'})
        self.assertEqual([m.nombre for m in todo['marcas']], ['Café Aurora', 'InfraOpera'])
        infra = funciones_crear_ia.vista_mis_posts(self.dueno, marca_id=str(self.infra.pk))
        self.assertEqual(sorted(t['titulo'] for t in infra['tarjetas']), ['Navidad InfraOpera', 'Promo drones'])
        principal = funciones_crear_ia.vista_mis_posts(self.dueno, marca_id=str(self.principal.pk))
        self.assertEqual([t['titulo'] for t in principal['tarjetas']], ['Navidad ReadyFy viejo'])
        navidad = funciones_crear_ia.vista_mis_posts(self.dueno, buscar='  navidad ')
        self.assertEqual(navidad['total'], 2)
        self.assertEqual(navidad['buscar'], 'navidad')
        ambos = funciones_crear_ia.vista_mis_posts(self.dueno, 'borradores', marca_id=str(self.infra.pk), buscar='navidad')
        self.assertEqual([t['titulo'] for t in ambos['tarjetas']], ['Navidad InfraOpera'])
        self.assertIn(f'marca_posts={self.infra.pk}', ambos['filtros'][0]['url'])
        self.assertIn('q=navidad', ambos['filtros'][0]['url'])
        ajena = marcas.marca_por_defecto(self.perfil_ajeno)
        self.assertEqual(funciones_crear_ia.vista_mis_posts(self.dueno, marca_id=str(ajena.pk))['total'], 3)

    def test_la_pantalla_muestra_buscador_marca_y_resultados(self):
        from django.contrib.auth.models import Group
        from django.test import Client
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Mis posts marcas')
        rol, _ = GroupModulo.objects.get_or_create(group=grupo)
        rol.modulos.add(Modulo.objects.create(url='/publicaciones/generar-con-ia/', nombre='Generar con IA'),
                        Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.dueno.groups.add(grupo)
        cliente = Client()
        cliente.force_login(self.dueno)
        html = cliente.get('/publicaciones/generar-con-ia/', {'vista': 'posts', 'marca_posts': self.infra.pk, 'q': 'drones'}).content.decode()
        self.assertIn('Buscar por nombre', html)
        self.assertIn(f'<option value="{self.infra.pk}" selected>InfraOpera</option>', html)
        self.assertIn('Promo drones', html)
        self.assertNotIn('Navidad ReadyFy viejo', html)
        self.assertIn('class="ci-post-marca"', html)
        self.assertIn('Quitar filtros', html)


class MarcaPorCuentaTest(Base):
    """Lo atado a una cuenta o a una pieza usa su marca: cierre del reel y lectura de pauta."""

    def test_marca_de_la_cuenta_y_de_la_pieza(self):
        from django.utils import timezone
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        principal = marcas.marca_por_defecto(self.perfil)
        infra = marcas.crear_marca(self.perfil, 'InfraOpera')
        self.assertEqual(marcas.marca_propia_de_cuenta(self.sesion), principal)
        marcas.asignar_cuentas(infra, [self.sesion.pk])
        self.sesion.refresh_from_db()
        self.assertEqual(marcas.marca_propia_de_cuenta(self.sesion), infra)
        pieza = PublicacionProgramada.objects.create(titulo='Reel', tipo='reel', programada_para=timezone.now())
        destino = DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.sesion, red='instagram')
        self.assertEqual(marcas.marca_de_pieza(pieza, [destino]), infra)
        pieza.marca = principal
        self.assertEqual(marcas.marca_de_pieza(pieza, [destino]), principal)
        self.assertIsNone(marcas.marca_propia_de_cuenta(None))

    def test_el_cierre_del_reel_usa_la_marca_de_la_pieza(self):
        from django.utils import timezone
        from whatsapp import planificador
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        infra = marcas.crear_marca(self.perfil, 'InfraOpera')
        marcas.guardar_colores(infra, ('#0b3a53', '#586878'), None)
        pieza = PublicacionProgramada.objects.create(titulo='Reel', tipo='reel', programada_para=timezone.now(), marca=infra)
        destino = DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.sesion, red='instagram')
        self.assertEqual(planificador._marca_de(self.dueno.pk, [destino], pieza), ('InfraOpera', '#0b3a53'))
        self.assertEqual(planificador._marca_de(self.dueno.pk, [destino])[0], 'Café Aurora')

    def test_usando_fija_y_suelta(self):
        infra = marcas.crear_marca(self.perfil, 'InfraOpera')
        with marcas.usando(infra):
            self.assertEqual(marcas.marca_de(self.perfil), infra)
        self.assertTrue(marcas.marca_de(self.perfil).por_defecto)
        with marcas.usando(None):
            self.assertTrue(marcas.marca_de(self.perfil).por_defecto)
