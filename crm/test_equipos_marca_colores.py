"""Pruebas de "Colores y logotipo" dentro de la pestaña Marca (lote A): una sola fuente de verdad (tema de la organización y
`Empresa.logo`), colores de apoyo en `preferencias`, validación en el servidor, contraste, permisos y lectura en Imágenes. SQLite
en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_equipos_marca_colores
"""
import io
import os
import re
import shutil
import tempfile

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import override_settings  # noqa: E402

from crm import equipos_marca as eq, equipos_marca_identidad as identidad, tema_resolucion  # noqa: E402
from crm.models import MarcaEquipo, PerfilNegocioIA  # noqa: E402
from crm.test_equipos_marca import (MARCA, Pantallas, setUpModule as _preparar, tearDownModule as _limpiar)  # noqa: E402
from seguridad.models import Empresa  # noqa: E402

MEDIOS = tempfile.mkdtemp(prefix='equipos_colores_')


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()
    shutil.rmtree(MEDIOS, ignore_errors=True)


def imagen(nombre='logo.png', formato='PNG', ancho=64, alto=64):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (20, 80, 160)).save(salida, formato)
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type='image/png')


@override_settings(MEDIA_ROOT=MEDIOS)
class ColoresYLogotipoTest(Pantallas):
    def setUp(self):
        super().setUp()
        cache.clear()

    def datos(self, **extra):
        datos = {'action': 'guardar_colores', 'pestana': 'marca', 'color_principal': '#1d4ed8', 'color_secundario': '#64748b'}
        datos.update(extra)
        return datos

    def guardar(self, usuario, **extra):
        return self.entrar(usuario).post(MARCA, self.datos(**extra))

    def test_la_pestana_muestra_los_colores_y_el_logotipo_actuales_sin_el_aviso_gris(self):
        html = self.entrar(self.dueno).get(MARCA).content.decode()
        self.assertIn('Colores y logotipo', html)
        self.assertIn('Color principal', html)
        self.assertIn('Colores de apoyo', html)
        self.assertRegex(html, r'type="color"[^>]*value="#[0-9a-f]{6}"')
        self.assertNotIn('se cambian en <a href="/crm/perfil_empresa/"', html)
        self.assertIn('Guardar colores y logotipo', html)

    def test_guardar_usa_la_misma_fuente_que_perfil_de_empresa(self):
        self.assertEqual(self.guardar(self.dueno).status_code, 302)
        self.assertEqual(tema_resolucion._leer_guardado(self.dueno.pk), ('#1d4ed8', '#64748b'))
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.tema['primario'], '#1d4ed8')
        self.assertEqual(tema_resolucion.colores_efectivos(self.dueno), ('#1d4ed8', '#64748b'))
        self.assertEqual(identidad.colores_de(self.perfil, None)['primario'], '#1d4ed8')

    def test_guardar_los_colores_que_hereda_equivale_a_restablecer(self):
        self.guardar(self.dueno)
        heredado = tema_resolucion._base_de_organizacion()
        self.guardar(self.dueno, color_principal=heredado[0], color_secundario=heredado[1])
        self.assertIsNone(tema_resolucion._leer_guardado(self.dueno.pk))

    def test_el_supervisor_los_ve_pero_solo_el_dueno_los_cambia(self):
        respuesta = self.guardar(self.supervisor)
        self.assertEqual(respuesta.status_code, 403)
        self.assertIsNone(tema_resolucion._leer_guardado(self.dueno.pk))
        self.assertFalse(PerfilNegocioIA.objects.filter(usuario=self.supervisor).exists())
        html = self.entrar(self.supervisor).get(MARCA).content.decode()
        self.assertIn('Color principal', html)
        self.assertNotIn('Guardar colores y logotipo', html)
        self.assertIn('Solo el dueño de la marca cambia los colores y el logotipo.', html)
        self.assertIn('Guardar colores y logotipo', self.entrar(self.dueno).get(MARCA).content.decode())

    def test_el_asesor_los_ve_pero_no_los_cambia(self):
        html = self.entrar(self.asesor).get(MARCA).content.decode()
        self.assertIn('Color principal', html)
        self.assertNotIn('Guardar colores y logotipo', html)
        respuesta = self.guardar(self.asesor)
        self.assertEqual(respuesta.status_code, 403)
        self.assertIsNone(tema_resolucion._leer_guardado(self.dueno.pk))
        self.assertFalse(MarcaEquipo.objects.exists())

    def test_el_interruptor_de_cada_agente_tiene_texto_y_el_apagado_se_dice(self):
        from crm.models import AjusteExpertoMarca
        eq.guardar_ajustes(self.perfil, self.base, {'activo_pauta': '', **{f'activo_{e.rol}': '1' for e in self.base.expertos.all() if e.rol != 'pauta'}}, self.dueno)
        html = self.entrar(self.dueno).get(MARCA, {'pestana': 'expertos'}).content.decode()
        self.assertIn('<span class="em-sw-si">Trabaja para tu marca</span><span class="em-sw-no">Apagado para tu marca</span></label>', html)
        self.assertNotIn('aria-label="Activar a', html)
        self.assertIn('Apagado para tu marca', html)
        self.assertTrue(AjusteExpertoMarca.objects.filter(rol='pauta', activo=False).exists())

    def test_interruptor_y_subpestanas_cumplen_44_px_en_celular(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static/css/crm/equipos_marca.css'), encoding='utf-8') as archivo:
            css = archivo.read()
        celular = css[css.rindex('@media (max-width: 575.98px)'):]
        self.assertIn('.em-interruptor .form-check-label', celular)
        self.assertRegex(celular, r'\.em-interruptor \.form-check-label \{[^}]*min-height: 44px')
        self.assertRegex(celular, r'\.em-subpestanas \{[^}]*flex-wrap: wrap')
        self.assertRegex(celular, r'\.em-subpestanas \.nav-link \{[^}]*min-height: 44px')
        self.assertIn('.em-sw-no', css)

    def test_las_pestanas_se_ven_en_dos_filas_en_celular(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static/css/crm/equipos_marca.css'), encoding='utf-8') as archivo:
            css = archivo.read()
        bloque = css[css.index('@media (max-width: 575.98px)'):]
        self.assertIn('flex-wrap: wrap', bloque)
        self.assertIn('min-height: 44px', bloque)

    def test_otra_marca_no_toca_la_del_dueno(self):
        self.guardar(self.ajeno, color_principal='#b91c1c')
        self.assertIsNone(tema_resolucion._leer_guardado(self.dueno.pk))
        self.assertEqual(tema_resolucion._leer_guardado(self.ajeno.pk)[0], '#b91c1c')
        self.guardar(self.dueno, perfil=self.perfil_ajeno.pk, color_principal='#0f766e')
        self.assertEqual(tema_resolucion._leer_guardado(self.ajeno.pk)[0], '#b91c1c')
        self.assertEqual(tema_resolucion._leer_guardado(self.dueno.pk)[0], '#0f766e')

    def test_valida_el_formato_en_el_servidor(self):
        for malo in ('rojo', '#12345', '#GGGGGG', '#1234567', 'red;}body{', '<script>', '', '#12345z', '#abc\n'):
            self.guardar(self.dueno, color_principal=malo)
            self.assertIsNone(tema_resolucion._leer_guardado(self.dueno.pk), malo)
        self.guardar(self.dueno, color_apoyo_0='azul')
        self.assertIsNone(tema_resolucion._leer_guardado(self.dueno.pk))

    def test_colores_de_apoyo_hasta_tres_en_la_lista_blanca(self):
        self.guardar(self.dueno, color_apoyo_0='#F59E0B', color_apoyo_1='#10b981', color_apoyo_2='#f59e0b')
        marca_equipo = MarcaEquipo.objects.get(perfil=self.perfil)
        self.assertEqual(marca_equipo.preferencias['colores']['apoyo'], ['#f59e0b', '#10b981'])
        self.assertEqual(identidad.colores_de(self.perfil, marca_equipo)['principales'],
                         ['#1d4ed8', '#64748b', '#f59e0b', '#10b981'])
        marca_equipo.preferencias = {'colores': {'apoyo': ['#aaaaaa', 'x" onload="x', '#bbbbbb', '#cccccc', '#dddddd']}}
        self.assertEqual(identidad.colores_de(self.perfil, marca_equipo)['apoyo'], ['#aaaaaa', '#bbbbbb', '#cccccc'])

    def test_guardar_los_colores_no_borra_las_otras_preferencias(self):
        eq.guardar_preferencias(self.perfil, self.base, 'video', {'gancho': 'Una pregunta'}, self.dueno)
        self.guardar(self.dueno, color_apoyo_0='#f59e0b')
        marca_equipo = MarcaEquipo.objects.get(perfil=self.perfil)
        self.assertEqual(eq.preferencias_de(marca_equipo, 'video')['gancho'], 'Una pregunta')
        eq.guardar_preferencias(self.perfil, self.base, 'imagenes', {'estilo': 'Elegante'}, self.dueno)
        marca_equipo.refresh_from_db()
        self.assertEqual(marca_equipo.preferencias['colores']['apoyo'], ['#f59e0b'])

    def test_avisa_si_el_contraste_con_blanco_es_bajo_y_aun_asi_guarda(self):
        cliente = self.entrar(self.dueno)
        respuesta = cliente.post(MARCA, self.datos(color_principal='#ffeb3b'), follow=True)
        textos = [str(m) for m in respuesta.context['messages']] if respuesta.context else []
        self.assertTrue(any('poco contraste' in t for t in textos), textos)
        self.assertEqual(tema_resolucion._leer_guardado(self.dueno.pk)[0], '#ffeb3b')
        respuesta = cliente.post(MARCA, self.datos(color_principal='#1e3a8a'), follow=True)
        textos = [str(m) for m in respuesta.context['messages']] if respuesta.context else []
        self.assertFalse(any('poco contraste' in t for t in textos))

    def test_logotipo_se_guarda_en_la_empresa_del_dueno_y_se_valida(self):
        self.assertIsNone(identidad.logo_de(self.perfil))
        self.entrar(self.dueno).post(MARCA, self.datos(logo=imagen()))
        logo = identidad.logo_de(self.perfil)
        self.assertTrue(logo)
        self.assertEqual(Empresa.objects.get().responsables.get(), self.dueno)
        html = self.entrar(self.dueno).get(MARCA).content.decode()
        self.assertIn('alt="Logotipo actual"', html)
        for malo in (SimpleUploadedFile('logo.gif', b'GIF89a', content_type='image/gif'),
                     SimpleUploadedFile('logo.png', b'esto no es una imagen', content_type='image/png'),
                     SimpleUploadedFile('logo.svg', b'<svg onload="x"/>', content_type='image/svg+xml'),
                     SimpleUploadedFile('logo.png', b'0' * (2 * 1024 * 1024 + 1), content_type='image/png')):
            antes = identidad.logo_de(self.perfil).name
            self.entrar(self.dueno).post(MARCA, self.datos(logo=malo))
            self.assertEqual(identidad.logo_de(self.perfil).name, antes)

    def test_el_supervisor_y_el_asesor_no_cambian_el_logotipo(self):
        self.assertEqual(self.entrar(self.supervisor).post(MARCA, self.datos(logo=imagen())).status_code, 403)
        self.assertFalse(identidad.logo_de(self.perfil))
        self.assertEqual(self.entrar(self.asesor).post(MARCA, self.datos(logo=imagen('otro.png'))).status_code, 403)
        self.assertFalse(Empresa.objects.exists())

    def test_imagenes_muestra_los_mismos_colores_en_solo_lectura(self):
        self.guardar(self.dueno, color_apoyo_0='#f59e0b')
        html = self.entrar(self.dueno).get(MARCA, {'pestana': 'imagenes'}).content.decode()
        bloque = html[html.index('Tus imágenes usan estos colores'):]
        bloque = bloque[:bloque.index('</fieldset>')]
        for color in ('#1d4ed8', '#64748b', '#f59e0b'):
            self.assertIn(f'value="{color}" disabled', bloque)
            self.assertIn(f'<code>{color}</code>', bloque)
        self.assertIn('href="?pestana=marca"', bloque)
        self.assertNotIn('name="color_principal"', bloque)

    def test_los_textos_no_se_pintan_sin_escapar_ni_hay_estilos_en_linea(self):
        html = self.entrar(self.dueno).get(MARCA).content.decode()
        self.assertNotIn('style=', html[html.index('Colores y logotipo'):html.index('Colores y logotipo') + 4000])
        self.assertIsNone(re.search(r'value="[^"#][^"]*"[^>]*data-color-texto', html))

    def test_exige_csrf(self):
        respuesta = self.entrar(self.dueno, csrf=True).post(MARCA, self.datos())
        self.assertEqual(respuesta.status_code, 403)
        self.assertIsNone(tema_resolucion._leer_guardado(self.dueno.pk))
