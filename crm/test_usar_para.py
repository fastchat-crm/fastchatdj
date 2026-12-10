"""«Usar para» del modal «Editar clave» (`crm/view_centro_ia_usar_para.py`): una misma clave global sirve para General,
Imágenes, Video y Vectorizar, cada una con su modelo; solo el administrador de la plataforma, con simulación y
confirmación, y nunca con la clave en la respuesta ni en el registro. Base SQLite en memoria y claves falsas:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_usar_para
"""
import os
import re

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.admin.models import LogEntry  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.test import SimpleTestCase, TestCase  # noqa: E402

from crm import claves_defecto, view_centro_ia_usar_para as usar_para  # noqa: E402
from crm.ia_config import resolver_key_embeddings  # noqa: E402
from crm.models import ApiKeyIA, PerfilNegocioIA  # noqa: E402
from crm.test_claves_defecto import _cliente_http  # noqa: E402
from crm.test_claves_globales_editar import crear_usuario, setUpModule as _preparar, tearDownModule as _cerrar  # noqa: E402

URL = '/crm/centro-ia/claves/'
SECRETO_GEMINI = 'AIza-PRUEBA-FALSA-GEMINI-NO-REAL-0000-Qn9g'
SECRETO_HUAWEI = 'hw-PRUEBA-FALSA-HUAWEI-NO-REAL-1111-abcd'
SECRETO_MINIMAX = 'mm-PRUEBA-FALSA-MINIMAX-NO-REAL-2222-efgh'
SECRETOS = (SECRETO_GEMINI, SECRETO_HUAWEI, SECRETO_MINIMAX)


def setUpModule():
    _preparar()


def tearDownModule():
    _cerrar()


class UsarParaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario('jefe_up', is_superuser=True, is_staff=True)
        cls.cliente = crear_usuario('cliente_up', is_staff=True)
        PerfilNegocioIA.objects.create(usuario=cls.admin, nombre_empresa='Plataforma')
        cls.perfil_cliente = PerfilNegocioIA.objects.create(usuario=cls.cliente, nombre_empresa='Cliente Demo')

    def setUp(self):
        cache.clear()
        self.huawei = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO_HUAWEI,
                                              alias='Huawei MaaS', proveedor=7, modelo='DeepSeek-V3',
                                              base_url='https://maas.ejemplo.com/v1')
        self.gemini = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO_GEMINI, alias='Gemini',
                                              proveedor=2, modelo='gemini-2.5-flash-image')
        claves_defecto.guardar(claves_defecto.GENERAL, str(self.huawei.pk))
        claves_defecto.guardar(claves_defecto.IMAGENES, str(self.gemini.pk))
        self.http = _cliente_http(self.admin)

    def post(self, datos, cliente=None):
        return (cliente or self.http).post(URL, datos)

    def simular(self, clave, funcion, modelo='', encender=True, cliente=None):
        return self.post({'action': 'simular_usar_para', 'pk': str(clave.pk), 'funcion': funcion, 'modelo': modelo,
                          'encender': '1' if encender else ''}, cliente)

    def usar(self, clave, funcion, modelo='', encender=True):
        simulada = self.simular(clave, funcion, modelo, encender).json()
        self.assertFalse(simulada['error'], simulada)
        confirmada = self.post({'action': 'confirmar_usar_para', 'huella': simulada['huella']}).json()
        self.assertFalse(confirmada['error'], confirmada)
        return simulada, confirmada

    def fila(self, html, funcion):
        inicio = html.index(f'data-funcion="{funcion}"')
        fin = html.find('data-cia-usar-fila', inicio + 1)
        return html[inicio:fin if fin != -1 else len(html)]

    def sin_secretos(self, texto):
        for secreto in SECRETOS:
            self.assertNotIn(secreto, texto)
            self.assertNotIn(secreto[:-4], texto)

    def test_el_modal_muestra_las_cuatro_funciones_con_su_estado_y_sin_la_clave(self):
        html = self.post({'action': 'form_key', 'pk': str(self.gemini.pk)}).json()['html']
        self.sin_secretos(html[html.index('id="ciaUsarPara"'):])
        self.assertIn('id="ciaUsarPara"', html)
        self.assertIn('<div class="form-check cia-usar-switch">', html)
        self.assertNotIn('role="switch"', html)
        self.assertIn('<div class="col-12 col-md-5 d-none" data-cia-usar-caja-modelo>', self.fila(html, 'general'))
        self.assertIn('<div class="col-12 col-md-5" data-cia-usar-caja-modelo>', self.fila(html, 'imagenes'))
        self.assertLess(html.index('</form>'), html.index('id="ciaUsarPara"'))
        general = self.fila(html, 'general')
        self.assertNotIn(' checked', general)
        self.assertIn('<option value="gemini-3.5-flash-lite" selected>', general)
        self.assertIn('<option value="gemini-flash-latest">', general)
        self.assertIn('2.5 Flash — rápido y económico (default) · ya no disponible para cuentas nuevas', general)
        self.assertNotIn('gemini-2.5-flash-image', general)
        self.assertIn('Hoy: Huawei MaaS · DeepSeek-V3', general)
        imagenes = self.fila(html, 'imagenes')
        self.assertIn('data-cia-usar-switch checked', imagenes)
        self.assertIn(f'En uso</span> #{self.gemini.pk} · gemini-2.5-flash-image', imagenes)
        for modelo in ('gemini-3-pro-image', 'gemini-3.1-flash-image', 'gemini-3.1-flash-lite-image'):
            self.assertIn(f'<option value="{modelo}">', imagenes)
        video = self.fila(html, 'video')
        self.assertIn('data-cia-usar-switch disabled', video)
        self.assertIn('Gemini no genera video en la plataforma.', video)
        vectorizar = self.fila(html, 'vectorizar')
        self.assertIn('<option value="gemini-embedding-001" selected>gemini-embedding-001 · fijo</option>', vectorizar)
        self.assertNotIn('data-cia-usar-switch disabled', vectorizar)
        self.assertIn('Ya vectoriza por ser la clave de Gemini más reciente. Enciende para fijarla.', vectorizar)
        self.assertNotRegex(html, r'btn-outline|style=|<style|\{#|<!--')

    def test_encender_general_crea_la_hermana_y_la_deja_por_defecto_solo_al_aceptar(self):
        simulada = self.simular(self.gemini, claves_defecto.GENERAL, 'gemini-3.5-flash-lite').json()
        self.assertFalse(simulada['error'], simulada)
        self.assertIn('Clave nueva', simulada['html'])
        self.assertIn('Gemini · General', simulada['html'])
        self.assertIn('Huawei MaaS · DeepSeek-V3', simulada['html'])
        self.sin_secretos(simulada['html'])
        self.assertEqual(ApiKeyIA.objects.filter(proveedor=2).count(), 1)
        self.assertEqual(claves_defecto.valor_actual(claves_defecto.GENERAL), str(self.huawei.pk))
        confirmada = self.post({'action': 'confirmar_usar_para', 'huella': simulada['huella']}).json()
        self.assertFalse(confirmada['error'], confirmada)
        hermana = ApiKeyIA.objects.get(proveedor=2, modelo='gemini-3.5-flash-lite')
        self.assertEqual((hermana.descripcion, hermana.es_global, hermana.perfil_id, hermana.estado, hermana.alias),
                         (SECRETO_GEMINI, True, None, True, 'Gemini · General'))
        self.assertEqual(claves_defecto.clave_elegida(claves_defecto.GENERAL), hermana)
        self.assertEqual(claves_defecto.clave_elegida(claves_defecto.IMAGENES), self.gemini)
        self.assertIn('data-cia-usar-switch checked', self.fila(confirmada['html'], 'general'))
        self.sin_secretos(confirmada['html'] + confirmada['message'])
        entrada = LogEntry.objects.filter(change_message__contains='creó la clave hermana').get()
        self.assertIn(f'a partir de #{self.gemini.pk} para general', entrada.change_message)
        self.sin_secretos(entrada.change_message + entrada.object_repr)
        repetida = self.post({'action': 'confirmar_usar_para', 'huella': simulada['huella']}).json()
        self.assertTrue(repetida['error'])

    def test_una_misma_clave_sirve_para_general_imagenes_y_vectorizar_a_la_vez(self):
        self.usar(self.gemini, claves_defecto.GENERAL, 'gemini-3.5-flash-lite')
        self.usar(self.gemini, usar_para.VECTORIZAR)
        general = claves_defecto.clave_elegida(claves_defecto.GENERAL)
        imagenes = claves_defecto.clave_elegida(claves_defecto.IMAGENES)
        self.assertEqual((general.descripcion, imagenes.descripcion), (SECRETO_GEMINI, SECRETO_GEMINI))
        self.assertEqual((general.modelo, imagenes.modelo), ('gemini-3.5-flash-lite', 'gemini-2.5-flash-image'))
        self.gemini.refresh_from_db()
        self.assertTrue(self.gemini.usar_para_embeddings)
        self.assertEqual(resolver_key_embeddings(self.perfil_cliente.pk), self.gemini)
        html = self.post({'action': 'form_key', 'pk': str(general.pk)}).json()['html']
        for funcion in (claves_defecto.GENERAL, claves_defecto.IMAGENES, usar_para.VECTORIZAR):
            self.assertIn('data-cia-usar-switch checked', self.fila(html, funcion), funcion)

    def test_una_hermana_existente_se_reutiliza_sin_duplicar(self):
        texto = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO_GEMINI, alias='Gemini texto',
                                        proveedor=2, modelo='gemini-2.5-pro')
        simulada, _confirmada = self.usar(self.gemini, claves_defecto.GENERAL, 'gemini-2.5-pro')
        self.assertNotIn('Clave nueva', simulada['html'])
        self.assertEqual(ApiKeyIA.objects.filter(proveedor=2).count(), 2)
        self.assertEqual(claves_defecto.clave_elegida(claves_defecto.GENERAL), texto)

    def test_apagar_quita_la_funcion_sin_borrar_la_clave(self):
        self.usar(self.gemini, claves_defecto.IMAGENES, encender=False)
        self.assertIsNone(claves_defecto.clave_elegida(claves_defecto.IMAGENES))
        self.gemini.refresh_from_db()
        self.assertTrue(self.gemini.status and self.gemini.estado)
        self.usar(self.gemini, usar_para.VECTORIZAR)
        self.usar(self.gemini, usar_para.VECTORIZAR, encender=False)
        self.gemini.refresh_from_db()
        self.assertFalse(self.gemini.usar_para_embeddings)
        otra = self.simular(self.gemini, claves_defecto.IMAGENES, encender=False).json()
        self.assertEqual(otra['message'], 'Esta clave no está en uso para imágenes: no hay nada que apagar.')

    def test_capacidades_y_motivos(self):
        casos = (
            (self.gemini, claves_defecto.VIDEO, 'MiniMax-H3', 'Gemini no genera video en la plataforma.'),
            (self.gemini, claves_defecto.GENERAL, 'gemini-2.5-flash-image', 'Elige un modelo de la lista.'),
            (self.gemini, claves_defecto.IMAGENES, 'image-01', 'Elige un modelo de la lista.'),
            (self.huawei, claves_defecto.IMAGENES, 'gemini-2.5-flash-image',
             'Huawei MaaS no genera imágenes en la plataforma.'),
            (self.huawei, usar_para.VECTORIZAR, '', 'La base de conocimiento vectoriza con Gemini'),
            (self.gemini, 'otra', '', 'Elige una función de la lista.'),
        )
        for clave, funcion, modelo, motivo in casos:
            respuesta = self.simular(clave, funcion, modelo).json()
            self.assertTrue(respuesta['error'], (funcion, modelo))
            self.assertIn(motivo, respuesta['message'], (funcion, modelo))
        self.gemini.estado = False
        self.gemini.save()
        apagada = self.simular(self.gemini, claves_defecto.GENERAL, 'gemini-3.5-flash-lite').json()
        self.assertEqual(apagada['message'], 'La clave está desactivada: actívala para usarla.')
        self.assertEqual(ApiKeyIA.objects.filter(proveedor=2).count(), 1)
        self.assertEqual(claves_defecto.valor_actual(claves_defecto.GENERAL), str(self.huawei.pk))

    def test_minimax_ofrece_sus_modelos_de_video(self):
        minimax = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO_MINIMAX, alias='MiniMax',
                                          proveedor=9, modelo='MiniMax-M2')
        video = [valor for valor, _texto in usar_para.modelos(minimax, claves_defecto.VIDEO)]
        self.assertIn('MiniMax-H3-Lite', video)
        self.assertNotIn('MiniMax-Hailuo', video)
        self.assertEqual(usar_para.modelos(minimax, usar_para.VECTORIZAR), [])
        self.usar(minimax, claves_defecto.VIDEO, 'MiniMax-H3-Lite')
        elegida = claves_defecto.clave_elegida(claves_defecto.VIDEO)
        self.assertEqual((elegida.descripcion, elegida.modelo), (SECRETO_MINIMAX, 'MiniMax-H3-Lite'))

    def test_solo_el_administrador_y_solo_claves_globales(self):
        cliente = _cliente_http(self.cliente)
        for accion in usar_para.ACCIONES:
            respuesta = cliente.post(URL, {'action': accion, 'pk': str(self.gemini.pk), 'funcion': 'general',
                                           'modelo': 'gemini-3.5-flash-lite', 'encender': '1', 'huella': 'x'})
            if respuesta.get('Content-Type', '').startswith('application/json'):
                self.assertEqual(respuesta.status_code, 403, accion)
                self.assertTrue(respuesta.json()['error'])
            self.sin_secretos(respuesta.content.decode())
        propia = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion='AIza-falsa-propia-3333-ijkl',
                                         proveedor=2, modelo='gemini-3.5-flash-lite')
        ajena = self.simular(propia, claves_defecto.GENERAL, 'gemini-3.5-flash-lite').json()
        self.assertEqual(ajena['message'], 'No se encontró esa clave global.')
        html = self.post({'action': 'form_key', 'pk': str(propia.pk)}).json()['html']
        self.assertNotIn('ciaUsarPara', html)
        self.assertEqual(ApiKeyIA.objects.filter(proveedor=2, es_global=True).count(), 1)

    def test_si_la_configuracion_cambia_entre_simular_y_aceptar_no_se_aplica(self):
        simulada = self.simular(self.gemini, claves_defecto.GENERAL, 'gemini-3.5-flash-lite').json()
        claves_defecto.guardar(claves_defecto.GENERAL, '')
        confirmada = self.post({'action': 'confirmar_usar_para', 'huella': simulada['huella']}).json()
        self.assertTrue(confirmada['error'])
        self.assertIn('cambió mientras la revisabas', confirmada['message'])
        self.assertFalse(ApiKeyIA.objects.filter(proveedor=2, modelo='gemini-3.5-flash-lite').exists())


def leer(relativa):
    with open(os.path.join(settings.BASE_DIR, relativa), encoding='utf-8') as archivo:
        return archivo.read()


class ArchivosTest(SimpleTestCase):
    def test_js_plantillas_y_versiones(self):
        js = leer('static/js/crm/centro_ia_usar_para.js')
        self.assertNotRegex(js, r'(^|[^:\'"])//|/\*')
        self.assertNotIn('console.', js)
        for texto in ("'simular_usar_para'", "'confirmar_usar_para'", 'csrfmiddlewaretoken', 'location.reload()'):
            self.assertIn(texto, js)
        indice = leer('crm/templates/crm/centro_ia/index.html')
        self.assertIn('<script src="/static/js/crm/centro_ia_usar_para.js?v1.1" defer></script>', indice)
        self.assertIn('<button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancelar</button>', indice)
        self.assertIn('<button type="button" class="btn btn-primary" id="ciaGuardarKey">Guardar</button>', indice)
        for nombre in ('_usar_para.html', '_simulacion_usar_para.html', '_form_key.html'):
            plantilla = leer(f'crm/templates/crm/centro_ia/{nombre}')
            self.assertNotRegex(plantilla, r'btn-outline|btn-light|btn-sm|<style|style="|\{#|<!--|\{% static', nombre)
        hoja = leer('static/css/crm/centro_ia.css')
        self.assertNotRegex(hoja, r'/\*')
        self.assertIn('.cia-usar-fila .form-select {\n    min-height: var(--fc-control-alto, 38px);', hoja)
        self.assertIsNone(re.search(r'#ciaModalKey \.btn-close', hoja))
