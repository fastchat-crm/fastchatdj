"""Pruebas de la pantalla del Constructor con IA (lote C1b): `/crm/constructor/` con sus pestañas y su despachador,
IDOR, asesor sin permiso, el perfil Normal sin clave, modelo, tokens ni costos en el HTML, textos del cliente escapados,
la consola del administrador en Configurar IA, el tope global, el script del menú y el monto con punto de miles. IA
siempre simulada. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_constructor_vista
"""
import contextlib
import io
import json
import os
import tempfile
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth.models import Group  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402

from crm.constructor import esquemas, generar  # noqa: E402
from crm.constructor.acceso import TEXTO_SIN_PERMISO  # noqa: E402
from crm.test_constructor_generar import RedisFalso, crear_cliente, falsa_ia  # noqa: E402
from seguridad import perfiles  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402

URL = '/crm/constructor/'
CONSOLA = '/crm/centro-ia/parametros/'
SECRETOS = ('modelo-secreto-x', 'sk-no-se-usa', 'tokens', 'Tokens', 'USD', 'costo', 'Costo', 'deepseek')
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class _Base(TestCase):
    def setUp(self):
        cache.clear()
        parche = mock.patch.object(estado_compartido, '_conexion', return_value=RedisFalso())
        parche.start()
        self.addCleanup(parche.stop)
        rol, _ = GroupModulo.objects.get_or_create(group=Group.objects.create(name=f'Marketing {self._testMethodName}'))
        rol.modulos.add(Modulo.objects.create(url=URL, nombre='Constructor con IA'),
                        Modulo.objects.create(url='/crm/entrenamiento/', nombre='Agentes de IA'))
        self.rol = rol
        self.c = crear_cliente(self._testMethodName[5:20])
        self.otro = crear_cliente('otro' + self._testMethodName[5:15])
        for usuario in (self.c.dueno, self.c.supervisor, self.c.asesor, self.otro.dueno):
            usuario.groups.add(rol.group)

    def entrar(self, usuario):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente

    def preparar_plantilla(self, usuario=None, rubro='restaurante'):
        return self.entrar(usuario or self.c.dueno).post(URL, {'action': 'preparar', 'rubro': rubro, 'fuente': 'texto',
                                                               'texto': '', 'modo': 'plantilla'})

    def borrador(self, perfil=None):
        from crm.models import PaqueteConstructor
        return PaqueteConstructor.objects.filter(perfil=perfil or self.c.perfil, estado='borrador').order_by('-id').first()

    def mensajes(self, respuesta):
        return [str(m) for m in respuesta.context['messages']] if respuesta.context else []


class PantallaTest(_Base):
    def test_tres_pestanas_y_la_entrevista_precargada(self):
        self.c.perfil.publico_objetivo = 'Oficinistas del centro'
        self.c.perfil.localidad = 'Quito'
        self.c.perfil.save()
        respuesta = self.entrar(self.c.dueno).get(URL)
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        for texto in ('Tu negocio', 'Revisión', 'Historial', 'Responder 6 preguntas', 'Usar solo la plantilla',
                      'Te quedan 3 preparaciones completas y 20 cambios de parte este mes.',
                      'Cafetería de especialidad en el centro En Quito.', 'Oficinistas del centro'):
            self.assertIn(texto, html)
        self.assertIn('La plataforma todavía no tiene una clave de IA para uso general.', html)
        self.assertRegex(html, r'name="modo" value="ia" class="btn btn-primary" disabled')
        for pestana in ('revision', 'historial'):
            self.assertEqual(self.entrar(self.c.dueno).get(URL, {'pestana': pestana}).context['pestana'], pestana)
        self.assertEqual(self.entrar(self.c.dueno).get(URL, {'pestana': 'otra'}).context['pestana'], 'negocio')

    def test_revision_con_esto_es_lo_que_pasara_y_casillas(self):
        from whatsapp.models import RespuestaRapidaSesion
        RespuestaRapidaSesion.objects.create(sesion=self.c.sesion, titulo='Horario', cuerpo='Abrimos a las 8')
        self.preparar_plantilla()
        html = self.entrar(self.c.dueno).get(URL, {'pestana': 'revision'}).content.decode()
        for texto in ('Esto es lo que pasará', 'Se crearán 10 cosas y no cambiará nada de lo tuyo.', 'Hay 1 cambio sobre lo tuyo sin marcar', 'Nada responderá a tus clientes',
                      'Nuevo', 'Cambia', 'Antes', 'Abrimos a las 8', 'Después', 'Plantilla de Restaurante',
                      'Volver a generar esta parte', 'Aplicar lo marcado', 'Guardar y seguir después',
                      'Descartar el borrador', 'Etapas: Consulta → Menú enviado'):
            self.assertIn(texto, html)
        cambio = self.borrador().elementos.get(accion='cambiar')
        self.assertRegex(html, rf'name="marcados" value="{cambio.pk}" id="[^"]+">')
        self.assertNotRegex(html, r'btn-outline')

    def test_textos_del_cliente_salen_escapados(self):
        ataque = '<script>alert("x")</script><img src=x onerror=alert(1)>'
        self.c.perfil.descripcion_empresa = ataque
        self.c.perfil.save()
        self.c.sesion.nombre = ataque
        self.c.sesion.save()
        self.preparar_plantilla()
        self.borrador().elementos.filter(tipo='respuesta_sesion').update(
            evidencia={'fuente': 'texto', 'cita': ataque, 'donde': 'Lo que escribiste'})
        for pestana in ('negocio', 'revision'):
            html = self.entrar(self.c.dueno).get(URL, {'pestana': pestana}).content.decode()
            self.assertNotIn('<script>alert', html)
            self.assertNotIn('<img src=x', html)
            self.assertIn('&lt;script&gt;alert', html)

    def test_perfil_normal_sin_clave_modelo_tokens_ni_costos(self):
        invocar, _llamadas = falsa_ia()
        with mock.patch('agents_ai.ai_actions.base.invocar_json', side_effect=invocar), \
                mock.patch.object(generar, 'clave_para', return_value=(SimpleNamespace(pk=77, descripcion='sk-no-se-usa'),
                                                                       None)):
            respuesta = self.entrar(self.c.dueno).post(URL, {
                'action': 'preparar', 'rubro': 'restaurante', 'fuente': 'texto', 'modo': 'ia',
                'texto': 'Somos un café. Nos escriben, mandamos el menú y confirmamos con un anticipo.'})
            self.assertEqual(respuesta.status_code, 302)
            for pestana in ('negocio', 'revision', 'historial'):
                html = self.entrar(self.c.dueno).get(URL, {'pestana': pestana}).content.decode()
                cuerpo = html.split('class="cons"', 1)[1]
                for secreto in SECRETOS:
                    self.assertNotIn(secreto, cuerpo, f'{pestana}: {secreto}')
        self.assertEqual(generar.cupo(self.c.perfil)['usadas']['preparacion'], 1)

    def test_sin_perfil_de_empresa_el_asesor_ve_el_aviso(self):
        from crm.models import PerfilNegocioIA
        PerfilNegocioIA.objects.filter(pk=self.c.perfil.pk).update(status=False)
        html = self.entrar(self.c.asesor).get(URL).content.decode()
        self.assertIn('Tu marca aún no tiene perfil de empresa', html)


class DespachadorTest(_Base):
    def test_preparar_marcar_regenerar_aplicar_y_deshacer(self):
        from whatsapp.models import EtiquetaContacto
        cliente = self.entrar(self.c.dueno)
        respuesta = self.preparar_plantilla()
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, URL + '?pestana=revision'))
        paquete = self.borrador()
        evento = paquete.elementos.get(tipo='etiqueta', propuesta__nombre='Evento')
        marcados = [str(pk) for pk in paquete.elementos.filter(marcado=True).exclude(pk=evento.pk)
                    .values_list('pk', flat=True)]
        cliente.post(URL, {'action': 'marcar', 'paquete': paquete.pk, 'marcados': marcados})
        evento.refresh_from_db()
        self.assertFalse(evento.marcado)
        respuesta = cliente.post(URL, {'action': 'regenerar:respuestas', 'paquete': paquete.pk, 'marcados': marcados,
                                       'indicacion_respuestas': 'menos formal'}, follow=True)
        self.assertTrue(any(m.startswith('Volvimos a preparar esta parte.') for m in self.mensajes(respuesta)))
        self.assertEqual(paquete.elementos.filter(status=True, parte='respuestas').first().generacion, 2)
        marcados = [str(pk) for pk in paquete.elementos.filter(status=True, marcado=True).exclude(pk=evento.pk)
                    .values_list('pk', flat=True)]
        respuesta = cliente.post(URL, {'action': 'aplicar', 'paquete': paquete.pk, 'marcados': marcados})
        self.assertEqual(respuesta['Location'], URL + '?pestana=historial')
        paquete.refresh_from_db()
        self.assertEqual(paquete.estado, 'aplicado')
        self.assertFalse(EtiquetaContacto.objects.filter(nombre='Evento').exists())
        self.assertTrue(EtiquetaContacto.objects.filter(nombre='Reserva', status=True).exists())
        html = cliente.get(URL, {'pestana': 'historial'}).content.decode()
        self.assertIn('Esto es lo que pasará si la deshaces', html)
        self.assertIn('Se quitarán 10, volverán a como estaban 0 y se quedarán 0.', html)
        cliente.post(URL, {'action': 'deshacer', 'paquete': paquete.pk})
        paquete.refresh_from_db()
        self.assertEqual(paquete.estado, 'deshecho')
        self.assertFalse(EtiquetaContacto.objects.filter(status=True).exists())

    def test_descartar_y_accion_desconocida(self):
        cliente = self.entrar(self.c.dueno)
        self.preparar_plantilla()
        paquete = self.borrador()
        respuesta = cliente.post(URL, {'action': 'inventada', 'paquete': paquete.pk}, follow=True)
        self.assertIn('Acción no válida.', self.mensajes(respuesta))
        cliente.post(URL, {'action': 'descartar', 'paquete': paquete.pk})
        paquete.refresh_from_db()
        self.assertEqual(paquete.estado, 'descartado')

    def test_preparar_con_error_conserva_lo_escrito(self):
        respuesta = self.entrar(self.c.dueno).post(URL, {'action': 'preparar', 'rubro': 'tienda', 'fuente': 'texto',
                                                         'texto': 'Ropa de niños en Quito.', 'modo': 'ia'})
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn('Ropa de niños en Quito.', html)
        self.assertIn('La plataforma todavía no tiene una clave de IA para uso general.', html)
        self.assertIn('Usar solo la plantilla', ' '.join(self.mensajes(respuesta)))
        self.assertIsNone(self.borrador())

    def test_solo_plantilla_con_texto_corto_usa_la_plantilla(self):
        for fuente, datos in (('texto', {'texto': 'Café'}), ('entrevista', {'respuesta_1': ''})):
            respuesta = self.entrar(self.c.dueno).post(URL, dict({'action': 'preparar', 'rubro': 'restaurante',
                                                                  'fuente': fuente, 'modo': 'plantilla'}, **datos))
            self.assertEqual(respuesta.status_code, 302, fuente)
            paquete = self.borrador()
            self.assertEqual((paquete.fuente, paquete.elementos.filter(status=True).count()), ('plantilla', 11), fuente)
        respuesta = self.entrar(self.c.dueno).post(URL, {'action': 'preparar', 'rubro': 'restaurante', 'fuente': 'texto',
                                                         'texto': 'Café', 'modo': 'ia'})
        self.assertEqual(respuesta.status_code, 200)

    def test_idor_con_el_paquete_de_otro_cliente(self):
        from whatsapp.models import EtiquetaContacto
        self.preparar_plantilla(self.otro.dueno)
        ajeno = self.borrador(self.otro.perfil)
        for accion in ('aplicar', 'marcar', 'descartar', 'regenerar:ventas', 'deshacer'):
            respuesta = self.entrar(self.c.dueno).post(URL, {'action': accion, 'paquete': ajeno.pk}, follow=True)
            self.assertIn('No encontramos ese borrador.', self.mensajes(respuesta), accion)
        inexistente = self.entrar(self.c.dueno).post(URL, {'action': 'aplicar', 'paquete': 999999}, follow=True)
        self.assertIn('No encontramos ese borrador.', self.mensajes(inexistente))
        ajeno.refresh_from_db()
        self.assertEqual(ajeno.estado, 'borrador')
        self.assertEqual(ajeno.elementos.filter(status=True).count(), 11)
        self.assertFalse(EtiquetaContacto.objects.exists())

    def test_asesor_ve_pero_no_aplica(self):
        self.preparar_plantilla()
        paquete = self.borrador()
        cliente = self.entrar(self.c.asesor)
        html = cliente.get(URL, {'pestana': 'revision'}).content.decode()
        self.assertIn('Solo el dueño de la cuenta o un supervisor', html)
        self.assertNotIn('Aplicar lo marcado', html)
        marcas = dict(paquete.elementos.values_list('pk', 'marcado'))
        for datos in ({'action': 'aplicar', 'paquete': paquete.pk}, {'action': 'descartar', 'paquete': paquete.pk},
                      {'action': 'marcar', 'paquete': paquete.pk}, {'action': 'inventada'},
                      {'action': 'preparar', 'rubro': 'tienda', 'fuente': 'texto', 'modo': 'plantilla'}):
            respuesta = cliente.post(URL, datos)
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, URL + '?pestana=revision'),
                             datos['action'])
            self.assertNotIn('application/json', respuesta['Content-Type'])
            mensajes = self.mensajes(cliente.get(respuesta['Location']))
            self.assertIn(TEXTO_SIN_PERMISO, mensajes, datos['action'])
            self.assertFalse(any(m.startswith(('Guardamos', 'Acción no válida')) for m in mensajes), datos['action'])
        paquete.refresh_from_db()
        self.assertEqual(paquete.estado, 'borrador')
        self.assertEqual(dict(paquete.elementos.values_list('pk', 'marcado')), marcas)
        self.assertEqual(self.borrador(), paquete)
        self.assertEqual(self.entrar(self.c.supervisor).post(URL, {
            'action': 'aplicar', 'paquete': paquete.pk,
            'marcados': list(paquete.elementos.filter(marcado=True).values_list('pk', flat=True))}).status_code, 302)
        paquete.refresh_from_db()
        self.assertEqual(paquete.estado, 'aplicado')


class ConsolaTest(_Base):
    def setUp(self):
        super().setUp()
        from autenticacion.models import Usuario
        from crm.models import ApiKeyIA
        self.root = Usuario.objects.create(username='root_c1b', is_staff=True, is_superuser=True)
        self.root.groups.add(Group.objects.get_or_create(name=perfiles.GRUPO_ADMINISTRACION)[0])
        self.clave = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-consola-0000111122223333',
                                             alias='Constructor', proveedor=7, modelo='deepseek-v4.1-flash')

    def admin(self):
        cliente = self.entrar(self.root)
        sesion = cliente.session
        sesion[perfiles.CLAVE_SESION] = perfiles.ADMINISTRATIVO
        sesion.save()
        return cliente

    def test_pestana_de_la_consola_con_uso_del_mes(self):
        from crm.models import ConsumoTokenIA
        ConsumoTokenIA.objects.create(apikey=self.clave, perfil=self.c.perfil, origen='constructor', modelo='deepseek-v4.1-flash',
                                      tokens_entrada=1000, tokens_salida=500, tokens_total=1500)
        respuesta = self.admin().get(CONSOLA, {'tab': 'constructor'})
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        for texto in ('ciaConstructor', 'Clave y topes del constructor', 'Usar la de uso general', 'Uso del mes',
                      'Empresa ' + self.c.perfil.usuario.username[:-6], '1500'):
            self.assertIn(texto, html)
        self.assertNotIn('sk-falsa-consola-0000111122223333', html)

    def test_guardar_y_validar(self):
        from seguridad.models import ParametroSistema
        cliente = self.admin()
        respuesta = cliente.post(CONSOLA, {'action': 'constructor_guardar', 'clave': str(self.clave.pk),
                                           'preparaciones': '5', 'cambios': '30', 'tope_global': '200000'})
        self.assertEqual(json.loads(respuesta.content)['error'], False)
        valores = dict(ParametroSistema.objects.filter(clave__startswith='constructor_').values_list('clave', 'valor'))
        self.assertEqual(valores, {'constructor_clave': str(self.clave.pk), 'constructor_preparaciones_mes': '5',
                                   'constructor_cambios_parte_mes': '30', 'constructor_tope_tokens_mes': '200000'})
        cache.clear()
        self.assertEqual(generar.cupo(self.c.perfil)['maximos'], {'preparacion': 5, 'cambio': 30})
        for malo in ({'preparaciones': '-1'}, {'cambios': 'abc'}, {'tope_global': '1e9'}, {'clave': '999999'}):
            datos = dict({'action': 'constructor_guardar', 'clave': '', 'preparaciones': '3', 'cambios': '20',
                          'tope_global': '0'}, **malo)
            self.assertTrue(json.loads(cliente.post(CONSOLA, datos).content)['error'], malo)

    def test_el_cliente_no_guarda_la_consola(self):
        respuesta = self.entrar(self.c.dueno).post(CONSOLA, {'action': 'constructor_guardar', 'preparaciones': '99',
                                                             'cambios': '99', 'tope_global': '0'})
        self.assertEqual(respuesta.status_code, 403)
        from seguridad.models import ParametroSistema
        self.assertFalse(ParametroSistema.objects.filter(clave__startswith='constructor_').exists())

    def test_tope_global_del_mes_corta_la_ia(self):
        from crm import claves_defecto
        from crm.models import ConsumoTokenIA, TopeConsumoIA
        from seguridad.models import ParametroSistema
        claves_defecto.guardar('cliente', 'texto', self.c.perfil.pk)
        TopeConsumoIA.objects.create(perfil=self.c.perfil, tope_tokens=10 ** 9, periodo='mes')
        claves_defecto.guardar('general', str(self.clave.pk))
        cache.clear()
        self.assertEqual(generar.clave_para(self.c.perfil)[1], None)
        ParametroSistema.objects.create(clave=generar.PARAM_TOPE_GLOBAL, etiqueta='Tope', tipo='entero', valor='1000')
        ConsumoTokenIA.objects.create(apikey=self.clave, perfil=self.otro.perfil, origen='constructor', tokens_total=1000)
        cache.clear()
        self.assertEqual(generar.clave_para(self.c.perfil), (None, generar.TEXTO_TOPE_GLOBAL))


class MenuTest(_Base):
    def test_script_vista_previa_aplicar_y_revertir(self):
        from scripts import agregar_menu_constructor as script
        from seguridad import etapas
        from seguridad.models import ModuloGrupo
        Modulo.objects.filter(url=URL).delete()
        seccion = ModuloGrupo.objects.create(nombre='Asistente IA', icono='fa fa-robot', prioridad=60)
        seccion.modulos.add(Modulo.objects.get(url='/crm/entrenamiento/'))
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            script.mostrar(script.plan())
        self.assertIn('se crea "Constructor con IA"', salida.getvalue())
        self.assertFalse(Modulo.objects.filter(url=URL).exists())
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = script.aplicar(script.plan(), carpeta)
            modulo = Modulo.objects.get(url=URL)
            self.assertEqual((modulo.nombre, modulo.orden, modulo.status), ('Constructor con IA', 0, True))
            self.assertTrue(seccion.modulos.filter(pk=modulo.pk).exists())
            self.assertTrue(self.rol.modulos.filter(pk=modulo.pk).exists())
            self.assertIsNone(script.aplicar(script.plan(), carpeta))
            self.assertTrue(script.revertir(ruta))
        modulo.refresh_from_db()
        self.assertFalse(modulo.status)
        self.assertFalse(self.rol.modulos.filter(pk=modulo.pk).exists())
        self.assertEqual(etapas.seccion_de_url(URL), etapas.ASISTENTE_IA)
        self.assertIn(URL, etapas.ENTRADAS_POR_SCRIPT)
        self.assertFalse(perfiles.es_ruta_administrativa(URL))


class MontosTest(SimpleTestCase):
    def test_punto_y_coma_de_miles_y_decimales(self):
        casos = {'$1.000': '1000.00', '$1,000': '1000.00', '$1.000.000': '1000000.00', '$12,50': '12.50',
                 '$12.5': '12.50', '$1.234,56': '1234.56', '$1,234.56': '1234.56', '25 dólares': '25.00'}
        for texto, esperado in casos.items():
            self.assertEqual(esquemas.precios_de(texto), [esperado], texto)
        self.assertEqual(esquemas.validar_parte('respuestas', [{'titulo': 'P', 'cuerpo': 'Vale $1.000'}], {'1000.00'})[0][0]
                         ['titulo'], 'P')
