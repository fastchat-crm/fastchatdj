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
