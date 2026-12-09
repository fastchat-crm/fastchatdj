"""Política de privacidad propia, página de eliminación de datos y callback de eliminación de Meta."""
import base64
import hashlib
import hmac
import json
import os
import re
import time
from datetime import date
from unittest import mock

from django.apps import apps
from django.core.cache import cache
from django.core.checks import ERROR, run_checks
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, TestCase

from public import view_eliminacion_datos as vista
from seguridad import eliminacion_datos as ed
from seguridad import landing_config as lc
from whatsapp import estado_compartido

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETO = 'secreto-falso-de-prueba-0000000000'
OTRO_SECRETO = 'otro-secreto-falso-de-prueba-11111'
TERMINOS = '<p>TERMINOS-INVENTADOS-UNICOS</p>'
AHORA = 1800000000
ENTREN = re.compile(r'\bentren')
VOSEO = re.compile(r'\b(vos|podés|tenés|hacé|escribí|elegí|querés|sabés|usás|pedís|mirá|tocá|entrá|conectá|'
                   r'completá|revisá|activá|decís|sos|leé|pulsá)\b', re.IGNORECASE)
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def b64(datos):
    return base64.urlsafe_b64encode(datos).rstrip(b'=').decode()


def firmar(payload, secreto=SECRETO, crudo=None, fecha=True):
    if isinstance(payload, dict) and fecha:
        payload = dict({'issued_at': int(time.time())}, **payload)
    cuerpo = crudo if crudo is not None else b64(json.dumps(payload).encode())
    firma = hmac.new(secreto.encode(), cuerpo.encode(), hashlib.sha256).digest()
    return '{}.{}'.format(b64(firma), cuerpo)


def texto(html):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html))


def filas_por_modelo():
    conteo = {}
    for modelo in apps.get_models():
        if not modelo._meta.managed or modelo._meta.proxy:
            continue
        try:
            conteo[modelo._meta.label] = modelo.objects.count()
        except Exception:
            continue
    return conteo


class Base(TestCase):
    def parchear_minuto(self, minuto=7000):
        parche = mock.patch.object(vista, '_minuto', return_value=minuto)
        parche.start()
        self.addCleanup(parche.stop)

    def setUp(self):
        cache.clear()
        aislado = mock.patch.object(estado_compartido, '_conexion', side_effect=ConnectionError('sin Redis en pruebas'))
        aislado.start()
        self.addCleanup(aislado.stop)
        self.addCleanup(cache.clear)
        from seguridad.models import Configuracion
        Configuracion.objects.create(nombre_empresa='Empresa Inventada', terminosycondiciones=TERMINOS)
        self.cliente = Client()


class PaginasPublicasTest(Base):
    def test_las_tres_rutas_responden_sin_sesion(self):
        for ruta in ('/privacidad/', '/terminosycondiciones/', '/eliminacion-de-datos/'):
            respuesta = self.cliente.get(ruta)
            self.assertEqual(respuesta.status_code, 200, ruta)
            self.assertNotIn('sessionid', respuesta.cookies, ruta)
        self.assertEqual(self.cliente.head('/eliminacion-de-datos/').status_code, 200)

    def test_privacidad_y_terminos_son_distintos(self):
        privacidad = self.cliente.get('/privacidad/').content.decode()
        terminos = self.cliente.get('/terminosycondiciones/').content.decode()
        self.assertIn('TERMINOS-INVENTADOS-UNICOS', terminos)
        self.assertNotIn('TERMINOS-INVENTADOS-UNICOS', privacidad)
        self.assertIn('Política de Privacidad', privacidad)
        self.assertIn('Ley Orgánica de Protección de Datos Personales', privacidad)
        self.assertNotIn('Ley Orgánica de Protección de Datos Personales', terminos)
        self.assertIn('Última actualización: 01/12/2026', privacidad)

    def test_texto_de_fabrica_completo_y_sin_voseo(self):
        html = render_to_string('public/privacidad_texto.html')
        for marcador in ('[EMPRESA]', '[RUC]', '[DIRECCIÓN]', '[CORREO]'):
            self.assertIn(marcador, html)
        for pieza in ('LOPDP', 'href="/eliminacion-de-datos/"', 'No vendemos', '13 meses', '37 meses',
                      'Cookies', 'Cambios a esta política', 'Google (Gemini)', 'OpenAI', 'Anthropic (Claude)',
                      'DeepSeek', 'Huawei Cloud', 'MiniMax', 'Ollama', 'artículo 15', 'artículo 20', 'diez (10) días',
                      'Cada proveedor tiene sus propias condiciones sobre el uso de los datos que recibe por API; '
                      'puedes consultarlas en sus sitios o pedirnos la lista de proveedores activos en tu caso.',
                      'se envía al proveedor el texto necesario para cada tarea',
                      'Usamos conexiones cifradas (HTTPS)',
                      'Quinto Suplemento del Registro Oficial n.º 459 del 26 de mayo de 2021'):
            self.assertIn(pieza, html, pieza)
        for derecho in ('Acceso', 'Rectificación y actualización', 'Eliminación', 'Oposición', 'Portabilidad',
                        'Suspensión del tratamiento', 'No ser objeto de decisiones automatizadas'):
            self.assertIn('<strong>{}</strong>'.format(derecho), html)

    def test_no_afirma_que_los_datos_se_guardan_cifrados_ni_garantias_de_ia(self):
        for ruta in ('templates/public/privacidad_texto.html', 'templates/public/eliminacion_datos.html',
                     'templates/public/eliminacion_estado.html'):
            plano = texto(leer(ruta)).lower()
            self.assertIsNone(re.search(r'(guarda\w*|almacena\w*)\s+(\w+\s+){0,2}cifrad', plano), ruta)
            self.assertNotIn('no da esa autorización', plano, ruta)
            self.assertNotIn('nunca', plano, ruta)
            self.assertNotIn('garantiza', plano, ruta)
            self.assertIsNone(ENTREN.search(plano), ruta)
        self.assertEqual(texto(leer('templates/public/privacidad_texto.html')).count('lista de proveedores activos'), 1)
        for ruta in ('templates/public/privacidad_texto.html', 'templates/public/eliminacion_datos.html',
                     'templates/public/eliminacion_estado.html'):
            self.assertIsNone(VOSEO.search(texto(leer(ruta))), ruta)
            self.assertNotIn('<style', leer(ruta))
            self.assertNotIn('{#', leer(ruta))
            self.assertNotIn('<!--', leer(ruta))

    def test_texto_editable_se_sanea_y_reemplaza_al_de_fabrica(self):
        lc.guardar_politica_privacidad('<h2>Propia inventada</h2><script>alert(1)</script><a href="javascript:x()">x</a>',
                                       None)
        html = self.cliente.get('/privacidad/').content.decode()
        self.assertIn('<h2>Propia inventada</h2>', html)
        self.assertNotIn('alert(1)', html)
        self.assertNotIn('javascript:x()', html)
        self.assertNotIn('[RUC]', html)
        lc.guardar_politica_privacidad('<p><br></p>', None)
        self.assertIsNone(lc.politica_privacidad())
        self.assertIn('[RUC]', self.cliente.get('/privacidad/').content.decode())

    def test_eliminacion_explica_pasos_plazo_y_lo_que_se_conserva(self):
        html = self.cliente.get('/eliminacion-de-datos/').content.decode()
        for pieza in ('Apps y sitios web', 'quince (15) días', 'Qué se elimina', 'Qué se conserva',
                      'href="/privacidad/"', 'mailto:hllerenaa1h@gmail.com', 'Desde Facebook', 'Desde Instagram',
                      'Desde TikTok', 'Desde LinkedIn', 'Desde YouTube'):
            self.assertIn(pieza, html, pieza)
        self.assertNotIn('[CORREO]', html)

    def test_enlaces_del_pie(self):
        for ruta in ('/privacidad/', '/eliminacion-de-datos/', '/login/', '/register/'):
            html = self.cliente.get(ruta).content.decode()
            pie = html[html.rfind('<footer'):] if '<footer' in html else html[html.rfind('acceso-pie'):]
            for enlace in ('href="/privacidad/">Privacidad', 'href="/terminosycondiciones/">Términos',
                           'href="/eliminacion-de-datos/">Eliminación de datos'):
                self.assertEqual(pie.count(enlace), 1, (ruta, enlace))
        pie = leer('templates/public/landing/baselanding.html')
        self.assertEqual(pie.count('href="/eliminacion-de-datos/"'), 1)

    def test_sin_errores_de_configuracion(self):
        self.assertEqual([error for error in run_checks() if error.level >= ERROR], [])


@mock.patch('meta.credenciales.get_meta_app_secrets', return_value=[OTRO_SECRETO, SECRETO])
class CallbackMetaTest(Base):
    url = '/eliminacion-de-datos/meta/'

    def enviar(self, signed_request):
        return self.cliente.post(self.url, {'signed_request': signed_request})

    def test_acepta_la_firma_buena_y_solo_registra(self, _secretos):
        antes = filas_por_modelo()
        respuesta = self.enviar(firmar({'algorithm': 'HMAC-SHA256', 'user_id': '1234567890'}))
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(set(datos), {'url', 'confirmation_code'})
        self.assertTrue(datos['url'].endswith('/eliminacion-de-datos/estado/{}/'.format(datos['confirmation_code'])))
        despues = filas_por_modelo()
        cambios = {modelo: despues[modelo] - antes[modelo] for modelo in antes if despues.get(modelo) != antes[modelo]}
        self.assertEqual(cambios, {'seguridad.ParametroSistema': 1})
        from seguridad.models import ParametroSistema
        fila = ParametroSistema.objects.get(clave__startswith=ed.PREFIJO)
        self.assertNotIn('1234567890', fila.valor + fila.clave)
        self.assertNotIn(datos['confirmation_code'], fila.valor + fila.clave)
        self.assertFalse(fila.editable)
        self.assertEqual(json.loads(fila.valor)['usuario'], ed.huella_usuario('1234567890'))

    def test_codigos_no_enumerables(self, _secretos):
        codigos = [self.enviar(firmar({'algorithm': 'HMAC-SHA256', 'user_id': str(1000 + n)})).json()['confirmation_code']
                   for n in range(3)]
        self.assertEqual(len(set(codigos)), 3)
        for codigo in codigos:
            self.assertGreaterEqual(len(codigo), 22)
            self.assertFalse(codigo.isdigit())
        with self.settings(SECRET_KEY='otra-clave-inventada-para-la-prueba-0000'):
            self.assertNotEqual(ed.codigo_del_dia(ed.huella_usuario('1000'), date.today()), codigos[0])

    def reloj_fijo(self):
        parche = mock.patch.object(ed.time, 'time', return_value=AHORA)
        parche.start()
        self.addCleanup(parche.stop)

    def test_issued_at_vencido_futuro_o_ausente_se_rechaza(self, _secretos):
        self.reloj_fijo()
        ahora = AHORA
        casos = {
            'vencido': firmar({'algorithm': 'HMAC-SHA256', 'user_id': '7', 'issued_at': ahora - 86401}),
            'futuro': firmar({'algorithm': 'HMAC-SHA256', 'user_id': '7', 'issued_at': ahora + 301}),
            'sin issued_at': firmar({'algorithm': 'HMAC-SHA256', 'user_id': '7'}, fecha=False),
            'issued_at texto': firmar({'algorithm': 'HMAC-SHA256', 'user_id': '7', 'issued_at': str(ahora)}),
        }
        for nombre, valor in casos.items():
            self.assertEqual(self.enviar(valor).status_code, 400, nombre)
        for desfase in (-86399, -3601, 0, 250):
            respuesta = self.enviar(firmar({'algorithm': 'HMAC-SHA256', 'user_id': '7', 'issued_at': ahora + desfase}))
            self.assertEqual(respuesta.status_code, 200, desfase)

    def test_reintento_de_hace_23_horas_el_mismo_dia_no_crea_otra_fila(self, _secretos):
        from seguridad.models import ParametroSistema
        self.reloj_fijo()
        firmado = firmar({'algorithm': 'HMAC-SHA256', 'user_id': '2323', 'issued_at': AHORA - 23 * 3600})
        primera = self.enviar(firmado)
        segunda = self.enviar(firmado)
        self.assertEqual(primera.status_code, 200)
        self.assertEqual(primera.json(), segunda.json())
        self.assertEqual(ParametroSistema.objects.filter(clave__startswith=ed.PREFIJO).count(), 1)

    def test_mismo_usuario_el_mismo_dia_reutiliza_la_solicitud(self, _secretos):
        from seguridad.models import ParametroSistema
        firmado = lambda usuario: firmar({'algorithm': 'HMAC-SHA256', 'user_id': usuario})
        primera = self.enviar(firmado('1234567890')).json()
        segunda = self.enviar(firmado('1234567890')).json()
        self.assertEqual(primera, segunda)
        self.assertEqual(ParametroSistema.objects.filter(clave__startswith=ed.PREFIJO).count(), 1)
        otro = self.enviar(firmado('999')).json()
        self.assertNotEqual(otro['confirmation_code'], primera['confirmation_code'])
        self.assertEqual(ParametroSistema.objects.filter(clave__startswith=ed.PREFIJO).count(), 2)
        with mock.patch.object(ed, '_hoy', return_value=date(2030, 1, 2)):
            otro_dia = self.enviar(firmado('1234567890')).json()
        self.assertNotEqual(otro_dia['confirmation_code'], primera['confirmation_code'])
        self.assertEqual(ParametroSistema.objects.filter(clave__startswith=ed.PREFIJO).count(), 3)
        huellas = [json.loads(v)['usuario'] for v in
                   ParametroSistema.objects.filter(clave__startswith=ed.PREFIJO).values_list('valor', flat=True)]
        self.assertEqual(huellas.count(ed.huella_usuario('1234567890')), 2)
        for fila in ParametroSistema.objects.filter(clave__startswith=ed.PREFIJO):
            self.assertNotIn('1234567890', fila.valor + fila.clave)

    def test_rechazos(self, _secretos):
        bueno = {'algorithm': 'HMAC-SHA256', 'user_id': '1234567890'}
        malos = {
            'firma mala': firmar(bueno, secreto='secreto-que-no-es'),
            'algoritmo distinto': firmar({'algorithm': 'HMAC-SHA1', 'user_id': '1234567890'}),
            'sin algoritmo': firmar({'user_id': '1234567890'}),
            'payload roto': firmar(None, crudo=b64(b'{no es json')),
            'payload no objeto': firmar(None, crudo=b64(b'[1, 2]')),
            'sin usuario': firmar({'algorithm': 'HMAC-SHA256'}),
            'usuario raro': firmar({'algorithm': 'HMAC-SHA256', 'user_id': '../<script>'}),
            'sin punto': 'abc',
            'tres partes': 'a.b.c',
            'vacío': '',
            'base64 inválido': '!!!.???',
            'enorme': firmar({'algorithm': 'HMAC-SHA256', 'user_id': '1', 'x': 'a' * 5000}),
        }
        from seguridad.models import ParametroSistema
        for nombre, valor in malos.items():
            respuesta = self.enviar(valor)
            self.assertEqual(respuesta.status_code, 400, nombre)
            self.assertNotIn('confirmation_code', respuesta.json(), nombre)
        self.assertEqual(self.cliente.post(self.url, {}).status_code, 400)
        self.assertFalse(ParametroSistema.objects.filter(clave__startswith=ed.PREFIJO).exists())

    def test_sin_app_secret_rechaza(self, secretos):
        secretos.return_value = []
        self.assertEqual(self.enviar(firmar({'algorithm': 'HMAC-SHA256', 'user_id': '1'})).status_code, 400)

    def test_solo_post(self, _secretos):
        self.assertEqual(self.cliente.get(self.url).status_code, 405)

    def test_no_pide_csrf(self, _secretos):
        cliente = Client(enforce_csrf_checks=True)
        respuesta = cliente.post(self.url, {'signed_request': firmar({'algorithm': 'HMAC-SHA256', 'user_id': '9'})})
        self.assertEqual(respuesta.status_code, 200)

    def test_estado_no_expone_datos_y_responde_igual_a_codigos_invalidos(self, _secretos):
        datos = self.enviar(firmar({'algorithm': 'HMAC-SHA256', 'user_id': '1234567890'})).json()
        html = self.cliente.get('/eliminacion-de-datos/estado/{}/'.format(datos['confirmation_code'])).content.decode()
        self.assertIn('Recibida el', html)
        for dato in ('1234567890', ed.huella_usuario('1234567890')[:12], datos['confirmation_code']):
            self.assertNotIn(dato, html)
        invalidos = ['x', 'A' * 22, 'no-existe-este-codigo-00', '1']
        respuestas = [self.cliente.get('/eliminacion-de-datos/estado/{}/'.format(c)) for c in invalidos]
        for respuesta in respuestas:
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn('No encontramos esta solicitud', respuesta.content.decode())
            self.assertEqual(respuesta['X-Robots-Tag'], 'noindex')
        self.assertEqual(len({r.content for r in respuestas}), 1)

    def test_estado_hace_el_mismo_trabajo_con_codigos_mal_formados(self, _secretos):
        for codigo in ('x', 'A' * 22, '<script>'):
            with self.assertNumQueries(1):
                self.assertIsNone(ed.fecha_de_solicitud(codigo))

    def test_estado_tiene_limite_de_tasa(self, _secretos):
        with mock.patch.object(vista, '_minuto', return_value=5000):
            codigos = [self.cliente.get('/eliminacion-de-datos/estado/x/').status_code for _ in range(31)]
        self.assertEqual(codigos[:30], [200] * 30)
        self.assertEqual(codigos[30], 429)

    def test_callback_tiene_limite_propio_por_ip(self, _secretos):
        self.parchear_minuto()
        firmado = firmar({'algorithm': 'HMAC-SHA256', 'user_id': '42'})
        cliente = Client(REMOTE_ADDR='', HTTP_X_FORWARDED_FOR='198.51.100.7')
        codigos = [cliente.post(self.url, {'signed_request': firmado}).status_code for _ in range(61)]
        self.assertEqual(codigos[:60], [200] * 60)
        self.assertEqual(codigos[60], 429)
        otra = Client(REMOTE_ADDR='', HTTP_X_FORWARDED_FOR='198.51.100.8')
        self.assertEqual(otra.post(self.url, {'signed_request': firmado}).status_code, 200)
        self.assertEqual(cliente.get('/eliminacion-de-datos/estado/x/').status_code, 200)


    def test_solicitudes_para_el_administrador(self, _secretos):
        self.enviar(firmar({'algorithm': 'HMAC-SHA256', 'user_id': '555'}))
        lista = ed.solicitudes_recibidas()
        self.assertEqual(len(lista), 1)
        self.assertEqual(lista[0]['huella'], ed.huella_usuario('555')[:12])
        self.assertIsNotNone(lista[0]['recibida'])
        html = render_to_string('seguridad/configuracion/_legal.html', {'solicitudes_eliminacion': lista},
                                request=RequestFactory().get('/seguridad/configuracion/'))
        self.assertIn(lista[0]['huella'], html)
        self.assertIn('/eliminacion-de-datos/meta/', html)


class LimiteEstadoTest(Base):
    ruta = '/eliminacion-de-datos/estado/codigo-inventado-000000/'

    def pedir(self, ip_reenviada, remota=''):
        return Client(REMOTE_ADDR=remota, HTTP_X_FORWARDED_FOR=ip_reenviada).get(self.ruta).status_code

    def test_la_31_del_minuto_da_429_y_otra_ip_no_se_ve_afectada(self):
        with mock.patch.object(vista, '_minuto', return_value=1000):
            codigos = [self.pedir('203.0.113.5') for _ in range(31)]
            self.assertEqual(codigos[:30], [200] * 30)
            self.assertEqual(codigos[30], 429)
            self.assertEqual(self.pedir('203.0.113.6'), 200)
        with mock.patch.object(vista, '_minuto', return_value=1001):
            self.assertEqual(self.pedir('203.0.113.5'), 200)

    def test_la_ip_real_es_el_ultimo_valor_de_x_forwarded_for(self):
        with mock.patch.object(vista, '_minuto', return_value=2000):
            for _ in range(30):
                self.assertEqual(self.pedir('10.0.0.1, 203.0.113.9'), 200)
            self.assertEqual(self.pedir('10.0.0.2, 203.0.113.9'), 429)
            self.assertEqual(self.pedir('203.0.113.9, 203.0.113.10'), 200)
        peticion = RequestFactory().get('/', REMOTE_ADDR='192.0.2.1')
        self.assertEqual(vista.ip_real(peticion), '192.0.2.1')
        peticion = RequestFactory().get('/', REMOTE_ADDR='', HTTP_X_FORWARDED_FOR='a, b ,c ')
        self.assertEqual(vista.ip_real(peticion), 'c')

    def test_remote_addr_vacio_con_ips_distintas_no_comparte_contador(self):
        with mock.patch.object(vista, '_minuto', return_value=3000):
            for ip in ('198.51.100.%d' % n for n in range(40)):
                self.assertEqual(self.pedir(ip), 200, ip)

    def test_no_usa_ni_consume_el_rate_limit_de_core(self):
        self.parchear_minuto()
        with mock.patch('core.funciones.rate_limit', side_effect=AssertionError('no debe usarse')):
            for _ in range(5):
                self.assertEqual(self.pedir('203.0.113.50', remota='127.0.0.1'), 200)
        self.assertIsNone(cache.get('rate:127.0.0.1'))
        self.assertIsNone(cache.get('rate:'))
        self.assertNotIn('rate_limit', leer('public/view_eliminacion_datos.py'))
        self.assertEqual(cache.get(estado_compartido.PREFIJO + 'eliminacion_estado:203.0.113.50:{}'.format(
            vista._minuto())), 5)


class EditorLegalTest(Base):
    def enviar(self, datos):
        from autenticacion.models import Usuario
        from seguridad import perfiles
        from seguridad import view_configuracion_terminos as vt
        usuario = Usuario.objects.create(username='admin.prueba', is_superuser=True, is_staff=True, is_active=True)
        request = RequestFactory().post('/seguridad/terminosycondiciones/', data=dict({'action': 'change'}, **datos))
        request.user = usuario
        request.session = {perfiles.CLAVE_SESION: perfiles.ADMINISTRATIVO}
        request._messages = mock.MagicMock()
        with mock.patch.object(vt, 'addData'), mock.patch.object(vt, 'log'), \
                mock.patch.object(vt, 'salva_logs', side_effect=lambda *a: self.fail(a[-1])):
            return vt.confiTerminos(request)

    def test_guarda_la_privacidad_saneada_aparte_de_los_terminos(self):
        respuesta = self.enviar({'terminosycondiciones': TERMINOS,
                                 'politica_privacidad': '<p>Privacidad inventada</p><script>alert(1)</script>'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(json.loads(respuesta.content)[0]['error'])
        propia = lc.politica_privacidad()
        self.assertEqual(propia['html'], '<p>Privacidad inventada</p>')
        self.assertIsNotNone(propia['fecha'])
        from seguridad.models import Configuracion
        self.assertEqual(Configuracion.objects.get().terminosycondiciones, TERMINOS)

    def test_el_texto_de_fabrica_sin_cambios_no_se_copia(self):
        from seguridad.view_configuracion_terminos import privacidad_de_fabrica
        self.enviar({'terminosycondiciones': TERMINOS, 'politica_privacidad': privacidad_de_fabrica()})
        self.assertIsNone(lc.politica_privacidad())
        from seguridad.models import ParametroSistema
        self.assertFalse(ParametroSistema.objects.filter(clave=lc.CLAVE_PRIVACIDAD).exists())

    def test_sin_el_campo_no_toca_la_privacidad(self):
        lc.guardar_politica_privacidad('<p>Ya guardada</p>', None)
        self.enviar({'terminosycondiciones': TERMINOS})
        self.assertEqual(lc.politica_privacidad()['html'], '<p>Ya guardada</p>')
