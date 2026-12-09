"""«Elegir clave» de «Qué clave se usa en cada cosa» (Configurar IA › Claves y proveedores): además de las claves que ya
sirven para la función, ofrece «Usar también para…» con una clave global de MiniMax que todavía no la cubre, y al elegirla
crea la hermana con el modelo por defecto de la función (copiando la clave en el servidor) y la deja como predeterminada,
todo después de mostrar «esto es lo que pasará». Base SQLite en memoria, claves falsas y sin red:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_elegir_video_hermana
"""
import json
import os
import re
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core import checks  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from crm import claves_defecto, test_clave_varios_usos as base, view_centro_ia_claves, view_centro_ia_hermanas  # noqa: E402
from crm.models import ApiKeyIA  # noqa: E402

setUpModule, tearDownModule = base.setUpModule, base.tearDownModule
SECRETO = base.SECRETO


class Comun(base.Base):
    def pedir(self, sesion, funcion='video', modelo='MiniMax-H3-Lite', pk=None, usar='1', usuario=None):
        return self.accion(usuario or self.admin, {'action': 'simular_clave_hermana', 'pk': str(pk or self.imagen.pk),
                                                   'funcion': funcion, 'modelo': modelo, 'usar': usar}, sesion)

    def aceptar(self, sesion, huella, usuario=None):
        return self.accion(usuario or self.admin, {'action': 'confirmar_clave_hermana', 'huella': huella}, sesion)

    def filas(self):
        return {f['cambio']: f for f in view_centro_ia_claves.contexto()['claves_defecto']['funciones']}

    def hermanas_de(self, cambio):
        return self.filas()[cambio]['hermanas']


class SelectorTest(Comun):
    def test_la_clave_de_imagenes_se_ofrece_para_video_y_para_texto_con_su_etiqueta(self):
        video = self.hermanas_de('video')
        self.assertEqual(len(video), 1)
        self.assertEqual((video[0]['pk'], video[0]['funcion'], video[0]['modelo']),
                         (self.imagen.pk, 'video', 'MiniMax-H3-Lite'))
        self.assertEqual(video[0]['etiqueta'], 'Usar también para video · Mi MiniMax · …wxyz')
        texto = self.hermanas_de('general')
        self.assertEqual((texto[0]['funcion'], texto[0]['modelo']), ('texto', 'MiniMax-M2'))
        self.assertEqual(texto[0]['etiqueta'], 'Usar también para texto · Mi MiniMax · …wxyz')
        self.assertEqual(self.hermanas_de('imagenes'), [])

    def test_no_se_ofrece_donde_la_misma_clave_ya_tiene_una_hermana_que_sirve(self):
        self.video()
        self.assertEqual(self.hermanas_de('video'), [])
        self.assertEqual(len(self.hermanas_de('general')), 1)

    def test_una_clave_de_otro_proveedor_que_no_sirve_para_video_no_aparece(self):
        ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-openai-0000-1111', alias='OpenAI',
                                proveedor=3, modelo='gpt-4o-mini')
        ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='AIza-falsa-gemini-0000-2222', alias='Gemini',
                                proveedor=2, modelo='gemini-2.5-flash')
        for cambio in ('video', 'general', 'imagenes'):
            etiquetas = ' '.join(h['etiqueta'] for h in self.hermanas_de(cambio))
            self.assertNotIn('OpenAI', etiquetas)
            self.assertNotIn('Gemini', etiquetas)
        self.assertEqual([h['pk'] for h in self.hermanas_de('video')], [self.imagen.pk])

    def test_no_aparecen_claves_de_cliente_desactivadas_ni_eliminadas(self):
        ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion='sk-falsa-cliente-0000-3333', alias='Cliente',
                                proveedor=9, modelo='image-01')
        ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-apagada-0000-4444', alias='Apagada',
                                proveedor=9, modelo='image-01', estado=False)
        ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-borrada-0000-5555', alias='Borrada',
                                proveedor=9, modelo='image-01', status=False)
        self.assertEqual([h['pk'] for h in self.hermanas_de('video')], [self.imagen.pk])

    def test_dos_claves_con_la_misma_clave_real_se_ofrecen_una_sola_vez(self):
        ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO, alias='Copia', proveedor=9,
                                modelo='image-01-live')
        self.assertEqual([h['pk'] for h in self.hermanas_de('video')], [self.imagen.pk])

    def test_dos_claves_distintas_se_ofrecen_por_separado(self):
        otra = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-segunda-0000-6666',
                                       alias='Segunda', proveedor=9, modelo='MiniMax-M3')
        self.assertEqual([h['pk'] for h in self.hermanas_de('video')], [self.imagen.pk, otra.pk])

    def test_el_selector_muestra_las_opciones_y_las_hermanas_sin_la_clave(self):
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        bloque = html[html.index('id="ciaFunciones"'):html.index('Claves de la plataforma')]
        self.assertIn('class="dropdown-item cia-def-hermana"', bloque)
        self.assertIn(f'data-pk="{self.imagen.pk}" data-funcion="video" data-modelo="MiniMax-H3-Lite"', bloque)
        self.assertIn('Usar también para video · Mi MiniMax · …wxyz', bloque)
        self.assertNotIn('Ninguna clave global activa sirve para esto', bloque.split('<strong>Video</strong>')[1])
        self.assertIn('Registrar una clave de video', bloque)
        for texto in (SECRETO, 'contrasena-falsa', 'usuario-falso'):
            self.assertNotIn(texto, html)

    def test_sin_ninguna_opcion_sigue_el_aviso_y_el_registro(self):
        ApiKeyIA.objects.filter(pk=self.imagen.pk).update(estado=False)
        html = render_to_string('crm/centro_ia/_claves_plataforma.html', view_centro_ia_claves.contexto())
        bloque = html[html.index('id="ciaFunciones"'):html.index('Claves de la plataforma')]
        self.assertIn('Ninguna clave global activa sirve para esto', bloque)
        self.assertNotIn('cia-def-hermana', bloque)


class ElegirTest(Comun):
    def test_simular_muestra_que_se_crea_el_modelo_la_predeterminada_y_el_costo_sin_crear_nada(self):
        sesion = {}
        r = self.pedir(sesion)
        self.assertFalse(r['error'], r)
        self.assertEqual(ApiKeyIA.objects.filter(status=True).count(), 1)
        self.assertIsNone(claves_defecto.clave_elegida(claves_defecto.VIDEO))
        self.assertEqual((r['titulo'], r['boton']), ('Usar también para video y dejarla como predeterminada',
                                                     'Aceptar y crear'))
        html = r['html']
        for texto in ('Hasta entonces no cambia nada', 'MiniMax-H3-Lite', 'Y como predeterminada', 'Video',
                      '0,04 USD por segundo', 'unos 0,16 USD', '…wxyz'):
            self.assertIn(texto, html)
        for texto in (SECRETO, 'contrasena-falsa', 'usuario-falso', 'sk-PRUEBA'):
            self.assertNotIn(texto, html)
            self.assertNotIn(texto, json.dumps(r))
            self.assertNotIn(texto, json.dumps(sesion))

    def test_elegir_la_de_imagenes_para_video_crea_la_hermana_y_la_deja_predeterminada(self):
        sesion = {}
        r = self.aceptar(sesion, self.pedir(sesion)['huella'])
        self.assertFalse(r['error'], r)
        hermana = ApiKeyIA.objects.get(modelo='MiniMax-H3-Lite', status=True)
        self.assertEqual((hermana.descripcion, hermana.proveedor, hermana.es_global, hermana.perfil_id, hermana.base_url,
                          hermana.estado), (SECRETO, 9, True, None, base.BASE_PROPIA, True))
        self.assertEqual(claves_defecto.clave_elegida(claves_defecto.VIDEO), hermana)
        self.assertEqual(ApiKeyIA.objects.filter(status=True).count(), 2)
        self.assertIn('quedó como la clave de video', r['message'])
        self.assertNotIn(SECRETO, json.dumps(r))
        self.imagen.refresh_from_db()
        self.assertEqual(self.imagen.modelo, 'image-01')

    def test_tambien_para_texto_con_el_modelo_por_defecto(self):
        sesion = {}
        self.aceptar(sesion, self.pedir(sesion, funcion='texto', modelo='MiniMax-M2')['huella'])
        hermana = ApiKeyIA.objects.get(modelo='MiniMax-M2', status=True)
        self.assertEqual(claves_defecto.clave_elegida(claves_defecto.GENERAL), hermana)

    def test_si_la_hermana_ya_existe_no_se_duplica_y_solo_se_marca(self):
        existente = self.video()
        sesion = {}
        r = self.pedir(sesion)
        self.assertFalse(r['error'], r)
        self.assertEqual(r['titulo'], 'Dejar como predeterminada para video')
        self.assertIn('Ya existe', r['html'])
        self.assertNotIn('Un registro nuevo', r['html'])
        self.assertNotIn(SECRETO, r['html'])
        self.assertIsNone(claves_defecto.clave_elegida(claves_defecto.VIDEO))
        r = self.aceptar(sesion, r['huella'])
        self.assertFalse(r['error'], r)
        self.assertIn('ya existía', r['message'])
        self.assertEqual(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite', status=True).count(), 1)
        self.assertEqual(claves_defecto.clave_elegida(claves_defecto.VIDEO), existente)

    def test_si_la_hermana_ya_es_la_predeterminada_no_hay_nada_que_cambiar(self):
        existente = self.video()
        claves_defecto.guardar(claves_defecto.VIDEO, str(existente.pk))
        r = self.pedir({})
        self.assertTrue(r['error'])
        self.assertIn('nada que cambiar', r['message'])

    def test_sin_dejarla_predeterminada_una_hermana_existente_sigue_siendo_un_error(self):
        self.video()
        r = self.pedir({}, usar='0')
        self.assertTrue(r['error'])
        self.assertIn('Ya existe', r['message'])

    def test_dos_revisiones_abiertas_a_la_vez_no_duplican_la_hermana(self):
        sesion_1, sesion_2 = {}, {}
        huella_1 = self.pedir(sesion_1)['huella']
        huella_2 = self.pedir(sesion_2)['huella']
        self.assertFalse(self.aceptar(sesion_1, huella_1)['error'])
        r = self.aceptar(sesion_2, huella_2)
        self.assertTrue(r['error'])
        self.assertEqual(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite', status=True).count(), 1)

    def test_si_la_hermana_aparece_entre_la_revision_y_el_alta_se_reutiliza(self):
        sesion = {}
        huella = self.pedir(sesion)['huella']
        original = view_centro_ia_hermanas._hermana_existente
        llamadas = []

        def aparece_dentro_de_la_transaccion(origen, modelo):
            llamadas.append(1)
            if len(llamadas) == 2:
                return self.video()
            return original(origen, modelo)

        with mock.patch.object(view_centro_ia_hermanas, '_hermana_existente', side_effect=aparece_dentro_de_la_transaccion):
            r = self.aceptar(sesion, huella)
        self.assertFalse(r['error'], r)
        self.assertIn('ya existía', r['message'])
        self.assertEqual(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite', status=True).count(), 1)
        self.assertEqual(claves_defecto.clave_elegida(claves_defecto.VIDEO).modelo, 'MiniMax-H3-Lite')

    def test_la_huella_es_de_un_solo_uso_y_nada_se_aplica_sin_aceptar(self):
        sesion = {}
        huella = self.pedir(sesion)['huella']
        self.assertTrue(self.aceptar(dict(sesion), 'otra')['error'])
        self.assertFalse(self.aceptar(sesion, huella)['error'])
        self.assertTrue(self.aceptar(sesion, huella)['error'])
        self.assertEqual(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite', status=True).count(), 1)

    def test_si_cambia_la_clave_de_origen_mientras_revisas_no_se_aplica(self):
        sesion = {}
        huella = self.pedir(sesion)['huella']
        ApiKeyIA.objects.filter(pk=self.imagen.pk).update(descripcion='sk-falsa-otra-clave-9999')
        self.assertTrue(self.aceptar(sesion, huella)['error'])
        self.assertFalse(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').exists())
        self.assertIsNone(claves_defecto.clave_elegida(claves_defecto.VIDEO))

    def test_si_cambia_la_predeterminada_mientras_revisas_no_se_aplica(self):
        sesion = {}
        huella = self.pedir(sesion)['huella']
        otra = self.video(modelo='MiniMax-H3')
        claves_defecto.guardar(claves_defecto.VIDEO, str(otra.pk))
        self.assertTrue(self.aceptar(sesion, huella)['error'])
        self.assertFalse(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').exists())


class PermisosTest(Comun):
    def test_un_usuario_que_no_es_administrador_recibe_403_y_no_cambia_nada(self):
        peticion = self.peticion(self.cliente, {'pk': str(self.imagen.pk), 'funcion': 'video',
                                                'modelo': 'MiniMax-H3-Lite', 'usar': '1', 'huella': 'x'})
        self.assertEqual(view_centro_ia_hermanas.simular_clave_hermana(peticion).status_code, 403)
        self.assertEqual(view_centro_ia_hermanas.confirmar_clave_hermana(peticion).status_code, 403)
        r = self.pedir({}, usuario=self.cliente)
        self.assertTrue(r['error'])
        self.assertFalse(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').exists())
        self.assertIsNone(claves_defecto.clave_elegida(claves_defecto.VIDEO))

    def test_el_administrador_de_una_confirmacion_no_la_usa_otro_usuario(self):
        sesion = {}
        huella = self.pedir(sesion)['huella']
        r = self.aceptar(sesion, huella, usuario=self.cliente)
        self.assertTrue(r['error'])
        self.assertFalse(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').exists())

    def test_la_clave_de_un_cliente_no_sirve_de_origen(self):
        propia = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion=SECRETO, proveedor=9, modelo='image-01')
        self.assertTrue(self.pedir({}, pk=propia.pk)['error'])

    def test_el_post_pasa_por_el_dispatcher_con_csrf_del_centro_de_ia(self):
        fuente = base.leer('crm/view_centro_ia.py')
        self.assertIn('view_centro_ia_hermanas.ACCIONES', fuente)
        self.assertEqual(view_centro_ia_hermanas.ACCIONES, ('simular_clave_hermana', 'confirmar_clave_hermana'))


class EstaticosTest(TestCase):
    def test_el_js_pide_la_simulacion_y_no_aplica_nada_hasta_aceptar(self):
        js = base.leer('static/js/crm/centro_ia_varios_usos.js')
        bloque = js.split('.cia-def-hermana', 1)[1].split('lista.addEventListener', 1)[0]
        self.assertIn("action: 'simular_clave_hermana'", bloque)
        self.assertIn("usar: '1'", bloque)
        self.assertNotIn('confirmar_clave_hermana', bloque)
        self.assertIsNone(re.search(r'(^|\s)//|/\*', js))
        self.assertNotIn('console.', js)
        self.assertEqual(js.count("action: 'confirmar_clave_hermana'"), 1)

    def test_plantillas_y_css_sin_comentarios_style_outline_ni_celeste(self):
        for ruta in ('crm/templates/crm/centro_ia/_claves_plataforma.html',
                     'crm/templates/crm/centro_ia/_simulacion_hermana.html'):
            texto = base.leer(ruta)
            for prohibido in ('<style', '<!--', '{#', 'outline', 'bg-info', '00cdff'):
                self.assertNotIn(prohibido, texto, (ruta, prohibido))
        css = base.leer('static/css/crm/centro_ia.css')
        self.assertIsNone(re.search(r'/\*', css))
        indice = base.leer('crm/templates/crm/centro_ia/index.html')
        self.assertIn('/static/js/crm/centro_ia_varios_usos.js?v1.1', indice)
        self.assertIn('/static/css/crm/centro_ia.css?v3.6', indice)

    def test_run_checks_sin_errores(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])
