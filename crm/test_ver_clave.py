"""Ojo de "Editar clave" en Configurar IA › Claves y proveedores (`crm/view_centro_ia_ver_clave.py`): solo el
Administrador de la plataforma ve la clave completa, por POST con CSRF, con no-store y registro de auditoría sin la
clave. Base SQLite en memoria y claves falsas:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_ver_clave
"""
import os
import re
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.admin.models import LogEntry  # noqa: E402
from django.contrib.auth.models import Group  # noqa: E402
from django.test import Client, SimpleTestCase  # noqa: E402

from crm.models import ApiKeyIA, PerfilNegocioIA  # noqa: E402
from crm.test_claves_defecto import _cliente_http  # noqa: E402
from crm.test_claves_globales_editar import (Base as BaseClaves, SECRETO, SECRETO_OTRO, crear_usuario,  # noqa: E402
                                             setUpModule as _preparar, tearDownModule as _cerrar)
from seguridad import perfiles  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402

URL = '/crm/centro-ia/ver-clave/'
SECRETO_PROPIA = 'sk-PRUEBA-FALSA-PROPIA-ADMIN-7777-abcd'


def setUpModule():
    _preparar()


def tearDownModule():
    _cerrar()


class RedisFalso:
    """Lo que usa `estado_compartido` (get, set, delete, incrby, ttl, expire), en memoria: ninguna prueba toca el Redis
    real."""

    def __init__(self):
        self.datos, self.vence = {}, {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None, nx=False):
        if nx and clave in self.datos:
            return None
        self.datos[clave] = valor
        return True

    def delete(self, *claves):
        for clave in claves:
            self.datos.pop(clave, None)
            self.vence.pop(clave, None)

    def incrby(self, clave, cantidad):
        self.datos[clave] = int(self.datos.get(clave) or 0) + cantidad
        return self.datos[clave]

    def ttl(self, clave):
        return self.vence.get(clave, -1)

    def expire(self, clave, segundos):
        self.vence[clave] = segundos
        return True


def leer(relativa):
    with open(os.path.join(settings.BASE_DIR, relativa), encoding='utf-8') as archivo:
        return archivo.read()


class VerClaveTest(BaseClaves):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.asesor = crear_usuario('asesor_vc', is_staff=True)
        cls.asesor.groups.add(Group.objects.get_or_create(name='Asesores')[0])

    def setUp(self):
        self.redis = RedisFalso()
        aislar = mock.patch.object(estado_compartido, '_conexion', return_value=self.redis)
        aislar.start()
        self.addCleanup(aislar.stop)
        super().setUp()
        self.propia = ApiKeyIA.objects.create(perfil=self.perfil_admin, descripcion=SECRETO_PROPIA, alias='Propia',
                                              proveedor=3, modelo='gpt-4o-mini')

    def ver(self, usuario, pk, csrf=False, perfil=perfiles.ADMINISTRATIVO):
        cliente = Client(enforce_csrf_checks=csrf)
        if usuario is not None:
            cliente.force_login(usuario)
            sesion = cliente.session
            sesion[perfiles.CLAVE_SESION] = perfil
            sesion.save()
        return cliente.post(URL, {'pk': str(pk)})

    def test_el_administrador_ve_la_global_y_la_de_su_perfil_con_no_store(self):
        for clave, secreto in ((self.general, SECRETO), (self.imagen, 'sk-PRUEBA-FALSA-IMAGEN-NO-REAL-9999-qrst'),
                               (self.propia, SECRETO_PROPIA)):
            respuesta = self.ver(self.admin, clave.pk)
            self.assertEqual(respuesta.status_code, 200, clave.alias)
            self.assertEqual(respuesta.json(), {'error': False, 'clave': secreto})
            self.assertIn('no-store', respuesta['Cache-Control'])
            self.assertIn('private', respuesta['Cache-Control'])

    def test_la_clave_de_otro_cliente_da_403_aunque_sea_administrador(self):
        propia_cliente = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion='sk-falsa-cliente-4444-zzzz',
                                                 alias='Del cliente', proveedor=3, modelo='gpt-4o-mini')
        no_global = ApiKeyIA.objects.create(perfil=None, es_global=False, descripcion='sk-falsa-sin-dueno-5555-yyyy',
                                            alias='Sin dueño', proveedor=3, modelo='gpt-4o-mini')
        for clave, secreto in ((self.ajena, SECRETO_OTRO), (propia_cliente, 'sk-falsa-cliente-4444-zzzz'),
                               (no_global, 'sk-falsa-sin-dueno-5555-yyyy')):
            respuesta = self.ver(self.admin, clave.pk)
            self.assertEqual(respuesta.status_code, 403, clave.alias)
            self.assertEqual(respuesta.json()['error'], True)
            self.assertIn('no-store', respuesta['Cache-Control'])
            self.assertNotIn(secreto, respuesta.content.decode())
        self.assertFalse(LogEntry.objects.filter(change_message__startswith='Vio la clave').exists())

    def test_el_superusuario_en_perfil_cliente_recibe_403_y_no_ve_el_ojo(self):
        respuesta = self.ver(self.admin, self.general.pk, perfil=perfiles.CLIENTE)
        self.assertEqual(respuesta.status_code, 403)
        self.assertNotIn(SECRETO, respuesta.content.decode())
        cliente = Client()
        cliente.force_login(self.admin)
        sesion = cliente.session
        sesion[perfiles.CLAVE_SESION] = perfiles.CLIENTE
        sesion.save()
        r = cliente.post('/crm/centro-ia/', {'action': 'form_key', 'pk': str(self.propia.pk)})
        if r.status_code == 200 and r.get('Content-Type', '').startswith('application/json'):
            self.assertNotIn('data-cia-ver-ojo', r.json().get('html', ''))
        from crm import view_centro_ia_ver_clave
        from django.test import RequestFactory
        peticion = RequestFactory().post(URL)
        peticion.user, peticion.session = self.admin, {perfiles.CLAVE_SESION: perfiles.CLIENTE}
        self.assertFalse(view_centro_ia_ver_clave.puede_ver(peticion))
        peticion.session = {perfiles.CLAVE_SESION: perfiles.ADMINISTRATIVO}
        peticion._fc_perfil_activo = None
        self.assertTrue(view_centro_ia_ver_clave.puede_ver(peticion))

    def test_el_contador_vive_en_el_redis_falso_con_ttl_de_una_hora(self):
        self.assertIs(estado_compartido._conexion(), self.redis)
        self.ver(self.admin, self.general.pk)
        clave = estado_compartido.PREFIJO + f'centro_ia:ver_clave:{self.admin.pk}'
        self.assertEqual((self.redis.datos[clave], self.redis.vence[clave]), (1, 3600))

    def test_los_404_tambien_cuentan_para_el_limite(self):
        from crm import view_centro_ia_ver_clave as vista
        for pk in range(900001, 900001 + vista.MAXIMO_POR_HORA):
            self.assertEqual(self.ver(self.admin, pk).status_code, 404, pk)
        self.assertEqual(self.ver(self.admin, 900999).status_code, 429)
        frenada = self.ver(self.admin, self.general.pk)
        self.assertEqual(frenada.status_code, 429)
        self.assertNotIn(SECRETO, frenada.content.decode())
        self.assertFalse(LogEntry.objects.filter(change_message__startswith='Vio la clave').exists())

    def test_mas_de_30_vistas_por_hora_da_429_y_queda_registrado(self):
        from crm import view_centro_ia_ver_clave as vista
        self.assertEqual((vista.MAXIMO_POR_HORA, vista.VENTANA_SEG), (30, 3600))
        for _vez in range(vista.MAXIMO_POR_HORA):
            self.assertEqual(self.ver(self.admin, self.general.pk).status_code, 200)
        with self.assertLogs('crm.view_centro_ia_ver_clave', level='WARNING') as registro:
            for _vez in range(2):
                frenada = self.ver(self.admin, self.general.pk)
                self.assertEqual(frenada.status_code, 429)
                self.assertEqual(frenada.json(), {'error': True, 'message': vista.DEMASIADAS})
                self.assertIn('no-store', frenada['Cache-Control'])
        self.assertIn(f'centro_ia.ver_clave_frenada usuario={self.admin.pk} vistas=31', registro.output[0])
        self.assertEqual(LogEntry.objects.filter(change_message__startswith='Se frenó la vista de claves').count(), 1)
        self.assertEqual(LogEntry.objects.filter(change_message__startswith='Vio la clave').count(), 30)
        self.assertNotRegex(vista.DEMASIADAS, r'429|rate|limit|HTTP')
        self.assertEqual(self.ver(self.cliente, self.general.pk).status_code, 403)

    def test_normal_asesor_y_anonimo_reciben_403_sin_la_clave(self):
        for usuario in (self.cliente, self.otro, self.asesor, None):
            for clave in (self.general, self.ajena, self.propia):
                respuesta = self.ver(usuario, clave.pk, perfil=perfiles.CLIENTE)
                self.assertEqual(respuesta.status_code, 403, (usuario, clave.alias))
                self.assertIn('no-store', respuesta['Cache-Control'])
                for secreto in (SECRETO, SECRETO_OTRO, SECRETO_PROPIA):
                    self.assertNotIn(secreto, respuesta.content.decode())
        propia_del_cliente = self.ver(self.otro, self.ajena.pk)
        self.assertEqual(propia_del_cliente.status_code, 403)
        self.assertFalse(LogEntry.objects.filter(change_message__startswith='Vio la clave').exists())

    def test_sin_csrf_falla_y_get_no_funciona(self):
        sin_token = self.ver(self.admin, self.general.pk, csrf=True)
        self.assertEqual(sin_token.status_code, 403)
        self.assertNotIn(SECRETO, sin_token.content.decode())
        cliente = _cliente_http(self.admin)
        for metodo in (cliente.get, cliente.put, cliente.delete):
            respuesta = metodo(URL, {'pk': str(self.general.pk)})
            self.assertEqual(respuesta.status_code, 405)
            self.assertNotIn(SECRETO, respuesta.content.decode())
        self.assertFalse(LogEntry.objects.filter(change_message__startswith='Vio la clave').exists())

    def test_con_csrf_valido_funciona(self):
        cliente = _cliente_http(self.admin, enforce_csrf_checks=True)
        cliente.get('/crm/centro-ia/claves/')
        token = cliente.cookies[settings.CSRF_COOKIE_NAME].value
        respuesta = cliente.post(URL, {'pk': str(self.general.pk)}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(respuesta.json()['clave'], SECRETO)

    def test_ids_raros_borradas_o_inexistentes_dan_404(self):
        borrada = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-borrada-3333', alias='B',
                                          proveedor=9, modelo='MiniMax-M2', status=False)
        for pk in (borrada.pk, 999999, 'abc', '-1', '1 OR 1=1', '', '9' * 40):
            respuesta = self.ver(self.admin, pk)
            self.assertEqual(respuesta.status_code, 404, pk)
            self.assertNotIn('sk-falsa-borrada-3333', respuesta.content.decode())

    def test_auditoria_con_quien_que_clave_y_cuando_sin_la_clave(self):
        with self.assertLogs('crm.view_centro_ia_ver_clave', level='INFO') as registro:
            self.ver(self.admin, self.general.pk)
        entrada = LogEntry.objects.get(change_message__startswith='Vio la clave')
        self.assertEqual((entrada.user_id, entrada.object_id), (self.admin.pk, str(self.general.pk)))
        self.assertIsNotNone(entrada.action_time)
        self.assertIn(f'API key IA {self.general.pk} (termina en …wxyz)', entrada.change_message)
        self.assertEqual(entrada.content_type.model, 'apikeyia')
        texto = ' '.join(registro.output)
        self.assertIn(f'centro_ia.ver_clave usuario={self.admin.pk} clave={self.general.pk} ultimos=wxyz', texto)
        for valor in (entrada.change_message, entrada.object_repr, texto):
            self.assertNotIn(SECRETO, valor)
            self.assertNotIn(SECRETO[:-4], valor)

    def test_el_modal_no_lleva_la_clave_y_el_ojo_solo_es_del_administrador(self):
        admin = _cliente_http(self.admin)
        for clave, secreto in ((self.general, SECRETO), (self.propia, SECRETO_PROPIA)):
            html = admin.post('/crm/centro-ia/claves/', {'action': 'form_key', 'pk': str(clave.pk)}).json()['html']
            self.assertNotIn(secreto, html)
            self.assertNotIn(secreto[:-4], html)
            self.assertIn('data-cia-ver-ojo aria-label="Mostrar clave"', html)
            self.assertIn(f'data-pk="{clave.pk}" data-url="/crm/centro-ia/ver-clave/"', html)
            self.assertIn('<i class="fa fa-eye" aria-hidden="true"></i>', html)
            self.assertIn('class="btn btn-secondary d-none" data-cia-ver-copiar>', html)
            self.assertNotIn('data-cia-ver-valor', html)
            campo = re.search(r'<input[^>]*name="descripcion"[^>]*>', html).group(0)
            self.assertIn('type="password"', campo)
            self.assertNotIn('value=', campo)
            self.assertNotRegex(html, r'btn-outline|00cdff|bg-info|btn-info')
        nueva = admin.post('/crm/centro-ia/claves/', {'action': 'form_key', 'pk': '', 'global': '1'}).json()['html']
        self.assertNotIn('data-cia-ver-ojo', nueva)
        propia_cliente = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion='sk-falsa-cliente-4444-zzzz',
                                                 alias='Del cliente', proveedor=3, modelo='gpt-4o-mini')
        cliente = Client()
        cliente.force_login(self.cliente)
        sesion = cliente.session
        sesion[perfiles.CLAVE_SESION] = perfiles.CLIENTE
        sesion.save()
        respuesta = cliente.post('/crm/centro-ia/', {'action': 'form_key', 'pk': str(propia_cliente.pk)})
        if respuesta.status_code == 200 and respuesta.get('Content-Type', '').startswith('application/json'):
            html = respuesta.json().get('html', '')
            self.assertNotIn('data-cia-ver-ojo', html)
            self.assertNotIn('sk-falsa-cliente-4444-zzzz', html)
        pagina = cliente.get('/crm/centro-ia/')
        self.assertNotIn('data-cia-ver-ojo', pagina.content.decode())

    def test_guardar_despues_de_mostrarla_conserva_la_clave(self):
        self.assertEqual(self.ver(self.admin, self.general.pk).json()['clave'], SECRETO)
        admin = _cliente_http(self.admin)
        respuesta = admin.post('/crm/centro-ia/claves/', self.datos_edicion(self.general, alias='General editada'))
        self.assertFalse(respuesta.json()['error'], respuesta.json())
        self.general.refresh_from_db()
        self.assertEqual((self.general.descripcion, self.general.alias, self.general.contrasena),
                         (SECRETO, 'General editada', 'contrasena-falsa-123456'))

    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        from django.core.management.base import SystemCheckError
        errores = [m for m in run_checks() if m.is_serious()]
        if errores:
            raise SystemCheckError(errores)


class ArchivosTest(SimpleTestCase):
    def test_js_sin_innerhtml_ni_comentarios_y_plantillas_cargadas(self):
        js = leer('static/js/crm/centro_ia_ver_clave.js')
        self.assertNotIn('innerHTML', js)
        self.assertNotIn('.html(', js)
        self.assertNotRegex(js, r'(^|[^:\'"])//|/\*')
        for texto in ("'Mostrar clave'", "'Ocultar clave'", "'fa fa-eye'", "'fa fa-eye-slash'", 'hidden.bs.modal',
                      "p.campo.value = ''", "'X-CSRFToken'", "method: 'POST'", 'var SEGUNDOS = 30;',
                      "if (datos && p.campo.value === datos.valor) { p.campo.value = ''; }", "'#ciaGuardarKey'",
                      "p.campo.type = 'password';"):
            self.assertIn(texto, js)
        self.assertNotIn('console.', js)
        indice = leer('crm/templates/crm/centro_ia/index.html')
        self.assertIn('<script src="/static/js/crm/centro_ia_ver_clave.js?v1.1" defer></script>', indice)
        formulario = leer('crm/templates/crm/centro_ia/_form_key.html')
        self.assertNotRegex(formulario, r'btn-outline|<style|style="|\{#|<!--')
        self.assertEqual(formulario.count('class="btn btn-secondary'), 2)
        self.assertNotIn('btn-light', formulario)
        self.assertIn('/static/css/crm/centro_ia.css?v3.6', indice)
        hoja = leer('static/css/crm/centro_ia.css')
        self.assertIn('.cia-ver-clave .input-group > .btn {\n    min-height: var(--fc-btn-alto, 38px);\n}', hoja)
