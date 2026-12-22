"""Panel del cliente «A arriba + mosaico de B» (`seguridad/panel_social.py`, `templates/seguridad/index.html`). Base en
memoria, sin red ni Redis:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_panel_social
"""
import os
import re
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.utils import timezone  # noqa: E402

from seguridad import panel_social as ps  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULOS = ('/whatsapp/sesiones/', '/whatsapp/conversaciones/', '/instagram/conversaciones/', '/facebook/conversaciones/',
           '/tiktok/conversaciones/', '/instagram/comentarios/', '/facebook/comentarios/', '/tiktok/comentarios/',
           '/publicaciones/', '/instagram/publicaciones/', '/facebook/publicaciones/')
URL_POR_RED = re.compile(r'href="/(?:tiktok|instagram|facebook|youtube|linkedin)/|href="/whatsapp/conversaciones')
PARTES = ('templates/seguridad/index.html', 'templates/seguridad/panel/_ahora.html', 'templates/seguridad/panel/_ia.html',
          'templates/seguridad/panel/_mosaico.html', 'templates/seguridad/panel/_foto.html',
          'templates/seguridad/panel/_te_escribieron.html', 'templates/seguridad/panel/_redes.html',
          'templates/seguridad/panel/_calendario.html', 'templates/seguridad/panel/_cuenta_nueva.html',
          'templates/seguridad/panel/_vista_previa.html', 'templates/seguridad/panel/_marca.html')


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class TextosTest(SimpleTestCase):
    def test_cifras_en_espanol(self):
        self.assertEqual([ps.cifra(v) for v in (None, 0, 1128, 9999, 12400, 8200000)],
                         ['', '0', '1.128', '9.999', '12,4 mil', '8,2 M'])
        self.assertEqual(ps.cifra(10000), '10 mil')

    def test_cuando(self):
        ahora = timezone.now().replace(hour=12, minute=0)
        self.assertEqual(ps.cuando_corto(ahora.replace(hour=9, minute=41), ahora), '09:41')
        self.assertEqual(ps.cuando_corto(ahora - timedelta(days=1), ahora), 'Ayer')
        self.assertEqual(ps.cuando_sale(ahora.replace(hour=17), ahora), 'hoy a las 17:00')
        self.assertEqual(ps.cuando_sale(ahora + timedelta(days=1), ahora), 'mañana a las 12:00')
        self.assertEqual(ps.hace(ahora - timedelta(hours=3), ahora), 'hace 3 h')

    def test_frase_segun_lo_mas_urgente(self):
        cuadros = [{'clave': 'por_vencer', 'total': 1}, {'clave': 'mensajes', 'total': 5}]
        self.assertEqual(ps._frase(cuadros, []), ('1 cliente', ' está por quedarse sin respuesta'))
        self.assertEqual(ps._frase(cuadros[1:], []), ('5 mensajes', ' esperan tu respuesta'))
        self.assertEqual(ps._frase([], [{'nombre': 'TikTok'}]), ('TikTok', ' necesita que la reconectes'))
        self.assertIsNone(ps._frase([], []))

    def test_el_aviso_dice_que_cuenta_se_desconecto(self):
        from types import SimpleNamespace
        cuenta = SimpleNamespace(nombre='Fastchat Página', numero='daddy_fischer90', proveedor='instagram')
        self.assertEqual(ps._cuenta_del_aviso(cuenta), 'Fastchat Página (@daddy_fischer90)')
        self.assertEqual(ps._cuenta_del_aviso(SimpleNamespace(nombre='marca', numero='@marca', proveedor='instagram')),
                         'marca')
        self.assertEqual(ps._cuenta_del_aviso(SimpleNamespace(nombre='', numero='', proveedor='messenger')),
                         'Cuenta sin nombre')
        ahora = timezone.now()
        fila = {'clave': 'facebook', 'nombre': 'Facebook', 'icono': 'fab fa-facebook', 'estado': 'caida',
                'desde': ahora - timedelta(days=2), 'cuenta_caida': 'Página A', 'otras_caidas': 2, 'boton': None,
                'nota': ''}
        aviso = ps.ahora_en_redes(None, None, {'lista': [fila]}, [], None, [], [], (), None, ahora)['avisos'][0]
        self.assertEqual(aviso['texto'], 'Facebook · Página A se desconectó hace 2 días.')
        self.assertEqual(aviso['detalle'], 'Mientras siga así no llegan mensajes ni sale lo programado. También hay 2 '
                                           'cuentas más de Facebook sin conexión.')
        fila.update(otras_caidas=1, estado='pendiente')
        aviso = ps.ahora_en_redes(None, None, {'lista': [fila]}, [], None, [], [], (), None, ahora)['avisos'][0]
        self.assertEqual(aviso['texto'], 'Facebook · Página A no terminó de conectarse.')
        self.assertEqual(aviso['detalle'], 'También hay otra cuenta de Facebook sin conexión.')

    def test_reglas_del_proyecto_en_plantillas_y_hoja(self):
        hoja = leer('static/css/seguridad/panel_social.css')
        self.assertNotIn('/*', hoja)
        self.assertIn('prefers-reduced-motion', hoja)
        self.assertNotRegex(hoja, r'btn-outline|#00cdff')
        for ruta in PARTES:
            texto = leer(ruta)
            self.assertNotRegex(texto, r'\{#|<!--|<style|\{% static', ruta)
            self.assertNotRegex(texto, r'btn-outline|👋|\b(vos|tenés|podés|querés|conectá|creá)\b', ruta)
            if ruta != 'templates/seguridad/index.html':
                self.assertNotIn('style=', texto, ruta)
        inicio = leer('templates/seguridad/index.html')
        self.assertIn('/static/css/seguridad/panel_social.css?v1.9', inicio)
        self.assertNotIn('modalGuiaFunciones', inicio)
        self.assertIn("{% include 'seguridad/_puntaje_inicio.html' %}", leer('templates/seguridad/_guia_inicio.html'))

    def test_las_ilustraciones_de_ejemplo_no_van_a_produccion(self):
        for ruta in PARTES + ('static/css/seguridad/panel_social.css', 'seguridad/panel_social.py'):
            self.assertNotRegex(leer(ruta), r'Café Aurora|latte\.svg|croissant\.svg', ruta)


class PanelTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        cache.clear()
        self.ahora = timezone.now()
        self.n = 0

    def usuario(self, nombre, modulos=MODULOS):
        from django.contrib.auth.models import Group
        from autenticacion.models import PerfilAdministrativo, Usuario
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name=f'Grupo {nombre}')
        lista = GroupModulo.objects.get_or_create(group=grupo)[0].modulos
        for url in modulos:
            lista.add(Modulo.objects.filter(url=url).first() or Modulo.objects.create(url=url, nombre=url))
        u = Usuario.objects.create(username=nombre, first_name=nombre.title(), is_staff=True, bienvenida_vista=True)
        u.groups.add(grupo)
        PerfilAdministrativo.objects.create(usuario=u)
        return u

    def sesion(self, u, proveedor, estado='conectado', nombre=None):
        from whatsapp.models import SesionWhatsApp
        self.n += 1
        sesion = SesionWhatsApp.objects.create(nombre=nombre or f'{proveedor} {u.username}', numero=f'n{self.n}',
                                               session_id=f's{self.n}', proveedor=proveedor, usuario=u, estado=estado)
        SesionWhatsApp.objects.filter(pk=sesion.pk).update(ultima_conexion=self.ahora - timedelta(hours=3))
        sesion.ultima_conexion = self.ahora - timedelta(hours=3)
        return sesion

    def mensaje(self, sesion, nombre='Ana Pérez', texto='¿Tienen envíos?', leido=False):
        from whatsapp.models import Contacto, ConversacionWhatsApp, MensajeWhatsApp
        self.n += 1
        contacto = Contacto.objects.create(sesion=sesion, contacto_numero=f'c{self.n}', from_number=f'c{self.n}@s',
                                           contacto_nombre=nombre)
        conversacion = ConversacionWhatsApp.objects.create(contacto=contacto)
        MensajeWhatsApp.objects.create(conversacion=conversacion, remitente=contacto.contacto_numero, mensaje=texto,
                                       fecha=self.ahora - timedelta(minutes=5), leido=leido)
        return conversacion

    def comentario(self, sesion, canal='instagram', estado='nuevo'):
        from whatsapp.models import ComentarioSocial
        self.n += 1
        ComentarioSocial.objects.create(sesion=sesion, canal=canal, comment_id=f'k{self.n}', media_id='m', texto='Hola',
                                        autor_username='alguien', fecha_comentario=self.ahora, estado=estado)

    def pieza(self, u, sesion, titulo, dias=1, estado='programada', ia=False, imagen=''):
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        pieza = PublicacionProgramada.objects.create(titulo=titulo, texto=titulo, estado=estado, generado_con_ia=ia,
                                                     programada_para=self.ahora + timedelta(days=dias, minutes=30),
                                                     usuario_creacion=u)
        if imagen:
            PublicacionProgramada.objects.filter(pk=pieza.pk).update(imagen=imagen)
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion,
                                          red='instagram' if sesion.proveedor == 'instagram' else 'facebook')
        return pieza

    def metrica(self, sesion, pid, me_gusta=10, miniatura='', red='instagram', dias=2):
        from whatsapp.models import MetricaPublicacionDia
        MetricaPublicacionDia.objects.create(
            sesion=sesion, red=red, publicacion_id=pid, fecha=self.ahora.date(), publicada_en=self.ahora - timedelta(days=dias),
            texto_corto=f'Texto {pid}', me_gusta=me_gusta, comentarios=3, compartidos=1, alcance=1500,
            miniatura=miniatura, enlace='https://www.instagram.com/p/x/')

    def con_datos(self, u, veces=1):
        wa = self.sesion(u, 'baileys', nombre='Ventas')
        ig = self.sesion(u, 'instagram', nombre='marca')
        tt = self.sesion(u, 'tiktok', estado='desconectado', nombre='marca.tt')
        for i in range(veces):
            self.mensaje(wa, f'Cliente {i}')
            self.mensaje(ig, f'Seguidora {i}')
            self.comentario(ig)
            self.pieza(u, ig, f'Pieza {i}', dias=1)
            self.pieza(u, ig, f'Borrador IA {i}', dias=2, estado='borrador', ia=True, imagen='planificador/u/ia.jpg')
            for j in range(3):
                self.metrica(ig, f'p{u.pk}-{i}-{j}', me_gusta=10 + j)
        return wa, ig, tt

    def entrar(self, u):
        cliente = Client()
        cliente.force_login(u)
        return cliente

    def panel(self, u):
        respuesta = self.entrar(u).get('/panel/')
        self.assertEqual(respuesta.status_code, 200)
        return respuesta, respuesta.content.decode()

    def test_composicion_con_datos(self):
        u = self.usuario('lucia')
        self.con_datos(u)
        respuesta, html = self.panel(u)
        panel = respuesta.context['panel']
        claves = [c['clave'] for c in panel['ahora']['cuadros']]
        self.assertEqual(claves, ['mensajes', 'comentarios', 'por_aprobar'])
        self.assertEqual(panel['ahora']['frase'], ('2 mensajes', ' esperan tu respuesta'))
        self.assertIn('<h1 class="fc-encabezado-titulo">Resumen</h1>', html)
        self.assertIn('Esto es lo que necesita tu atención hoy.', html)
        self.assertEqual([(c['clave'], c['total']) for c in respuesta.context['resumen']['cifras']],
                         [('mensajes', 2), ('comentarios', 1), ('programadas', 1), ('por_aprobar', 1)])
        self.assertIn('<b class="ps-cifra-total">2</b><span class="ps-cifra-texto">Conversaciones sin responder</span>', html)
        self.assertIn('<b>2 mensajes esperan tu respuesta</b>', html)
        self.assertRegex(html, r'TikTok · marca\.tt \(@n\d+\) se desconectó hace 3 h\.')
        self.assertIn('href="/whatsapp/sesiones/?red=tiktok&amp;criterio=', html)
        self.assertIn('La IA te propone 1 borrador para revisar', html)
        self.assertIn('Nada se publica hasta que tú lo apruebes', html)
        self.assertIn('href="/publicaciones/planificador/?pestana=tablero&amp;estado=revisar"', html)
        self.assertIn('Tus últimas publicaciones', html)
        self.assertIn('Tu mejor publicación', html)
        self.assertIn('Te escribieron', html)
        self.assertIn('Cliente 0', html)
        self.assertRegex(html, r'href="/conversaciones/\?conv=[^"]+"')
        self.assertIn('Tus redes', html)
        self.assertIn('2 de 6 conectadas', html)
        self.assertIn('Próximas publicaciones', html)
        self.assertIn('Borrador de la IA', html)
        self.assertIn('href="/publicaciones/planificador/?nueva=1"', html)
        from seguridad.redes import REDES
        self.assertEqual([r['clave'] for r in panel['redes']['lista']], list(dict.fromkeys(r['red'] for r in REDES)))
        self.assertIn('href="/whatsapp/sesiones/?red=linkedin"', html)
        orden = [html.index(t) for t in ('class="row g-3 ps-cifras"', 'id="ps-pendientes-titulo"', 'id="ps-proximas-titulo"',
                                         'La IA te propone', 'id="guia"', 'Tus últimas publicaciones', 'Te escribieron',
                                         'Tus redes')]
        self.assertEqual(orden, sorted(orden))

    def test_puntaje_dentro_de_primeros_pasos(self):
        u = self.usuario('lucia')
        self.con_datos(u)
        _respuesta, html = self.panel(u)
        detalle = html.split('id="primeros-pasos-detalle"', 1)[1]
        self.assertIn('Tu configuración', detalle)
        self.assertIn('Puntos por parte', detalle)

    def test_todo_al_dia_sin_cuadros_en_cero(self):
        u = self.usuario('marta')
        wa = self.sesion(u, 'baileys')
        self.mensaje(wa, leido=True)
        respuesta, html = self.panel(u)
        ahora = respuesta.context['panel']['ahora']
        self.assertEqual(ahora['cuadros'], [])
        self.assertTrue(ahora['tranquilo'])
        self.assertIn('<h3 class="ps-vacio-titulo">Todo al día</h3>', html)
        self.assertNotIn('class="ps-pendiente ', html)
        self.assertIn('ps-resumen-vacio', html)
        self.assertIsNotNone(ahora['que_hacer'])
        self.assertNotIn('La IA te propone', html)
        self.assertIn('Nadie espera tu respuesta', html)
        self.assertIn('Nada programado para los próximos 7 días', html)

    def test_cuenta_nueva_sin_redes(self):
        u = self.usuario('nueva')
        respuesta, html = self.panel(u)
        panel = respuesta.context['panel']
        self.assertTrue(panel['nueva'])
        self.assertIn('Conecta tu primera red', html)
        self.assertIn('Así se verá tu panel', html)
        self.assertIn('href="/whatsapp/sesiones/?conectar=whatsapp"', html)
        self.assertIn('Recomendada', html)
        for oculto in ('Ahora en tus redes', 'Tus últimas publicaciones', 'Te escribieron', 'Próximos 7 días'):
            self.assertNotIn(oculto, html)

    def test_cuenta_nueva_sin_permiso_de_conectar_no_ofrece_enlaces(self):
        u = self.usuario('invitado', modulos=('/publicaciones/',))
        _respuesta, html = self.panel(u)
        self.assertIn('Pide al responsable de tu equipo', html)
        self.assertNotIn('?conectar=', html)

    def test_aislamiento_entre_clientes(self):
        ana = self.usuario('ana')
        beto = self.usuario('beto')
        self.con_datos(ana)
        wa_beto = self.sesion(beto, 'baileys', nombre='Ventas Beto')
        self.mensaje(wa_beto, 'Secreto de Beto', 'Mensaje privado de Beto')
        respuesta, html = self.panel(ana)
        self.assertNotIn('Secreto de Beto', html)
        self.assertNotIn('Ventas Beto', html)
        self.assertEqual(respuesta.context['panel']['conteos']['total_mensajes'], 2)
        respuesta_beto, html_beto = self.panel(beto)
        panel_beto = respuesta_beto.context['panel']
        self.assertEqual(panel_beto['conteos']['total_mensajes'], 1)
        self.assertEqual(panel_beto['plan']['por_aprobar'], 0)
        self.assertIsNone(panel_beto['mosaico'])
        for ajeno in ('Cliente 0', 'Seguidora 0', 'Borrador IA 0', 'Texto p'):
            self.assertNotIn(ajeno, html_beto)

    def test_el_superusuario_en_perfil_cliente_solo_ve_su_equipo(self):
        ana = self.usuario('ana')
        self.con_datos(ana)
        jefe = self.usuario('jefe')
        jefe.is_superuser = True
        jefe.save(update_fields=['is_superuser'])
        self.sesion(jefe, 'baileys')
        self.sesion(jefe, 'instagram')
        from seguridad.funciones_inicio import sesiones_del_equipo
        datos = ps.panel(jefe, {'sesiones': sesiones_del_equipo(jefe), 'permitidas': set()}, None, None, ahora=self.ahora)
        self.assertEqual(datos['conteos']['total_mensajes'], 0)
        self.assertEqual(datos['conteos']['total_comentarios'], 0)
        self.assertEqual(datos['mosaico']['total'], 0)
        self.assertEqual(datos['plan']['por_aprobar'], 0)

    def test_publicacion_sin_miniatura_muestra_el_marcador_de_la_red(self):
        u = self.usuario('lucia')
        ig = self.sesion(u, 'instagram')
        self.metrica(ig, 'sin-foto', me_gusta=50)
        self.metrica(ig, 'caduca', me_gusta=5, miniatura='https://cdn.example/caduca.jpg')
        self.metrica(ig, 'propia', me_gusta=1)
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        pieza = PublicacionProgramada.objects.create(titulo='P', texto='t', programada_para=self.ahora, estado='publicada',
                                                     usuario_creacion=u)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(imagen='planificador/u/propia.jpg')
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=ig, red='instagram', estado='publicada',
                                          id_externo='propia')
        respuesta, html = self.panel(u)
        piezas = {p['texto']: p for p in [respuesta.context['panel']['mosaico']['grande']]
                  + respuesta.context['panel']['mosaico']['piezas']}
        self.assertEqual(piezas['Texto sin-foto']['imagen'], '')
        self.assertEqual(piezas['Texto caduca']['imagen'], 'https://cdn.example/caduca.jpg')
        self.assertTrue(piezas['Texto propia']['imagen'].endswith('planificador/u/propia.jpg'))
        self.assertIn('ps-foto-respaldo', html)
        self.assertIn('data-ar-mini', html)
        self.assertIn('/static/js/seguridad/actividad_redes.js?v1.0', html)
        self.assertIn('ar-sin-imagen', leer('static/css/seguridad/panel_social.css'))

    def test_lo_publicado_hoy_sin_foto_sale_primero_y_no_se_duplica_cuando_llega_la_foto(self):
        u = self.usuario('rosa')
        ig = self.sesion(u, 'instagram')
        self.metrica(ig, 'vieja', me_gusta=40)
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        pieza = PublicacionProgramada.objects.create(titulo='Hosting 2x1', texto='Hosting 2x1 hoy', estado='publicada',
                                                     programada_para=self.ahora, usuario_creacion=u)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(imagen='planificador/u/hoy.jpg')
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=ig, red='instagram', estado='publicada',
                                          id_externo='hoy-1', publicada_en=self.ahora - timedelta(hours=1))
        respuesta, html = self.panel(u)
        mosaico = respuesta.context['panel']['mosaico']
        nueva = mosaico['piezas'][0]
        self.assertEqual((nueva['texto'], nueva['sin_cifras']), ('Hosting 2x1 hoy', True))
        self.assertTrue(nueva['imagen'].endswith('planificador/u/hoy.jpg'))
        self.assertEqual(mosaico['total'], 2)
        self.assertIn('Cifras mañana', html)
        self.metrica(ig, 'hoy-1', me_gusta=3, dias=0)
        cache.clear()
        respuesta, _html = self.panel(u)
        mosaico = respuesta.context['panel']['mosaico']
        textos = [p['texto'] for p in [mosaico['grande']] + mosaico['piezas']]
        self.assertEqual(sorted(textos), ['Texto hoy-1', 'Texto vieja'])
        self.assertFalse(any(p.get('sin_cifras') for p in [mosaico['grande']] + mosaico['piezas']))

    def test_imagen_fresca_de_la_cache_de_publicaciones(self):
        from whatsapp import estado_compartido
        from whatsapp import publicaciones_unificadas as pub
        u = self.usuario('lucia')
        ig = self.sesion(u, 'instagram')
        self.metrica(ig, '1789', miniatura='https://cdn.example/vieja.jpg')
        estado_compartido.set(pub.clave_cache('instagram', ig),
                              {'publicaciones': [{'id': '1789', 'media_type': 'IMAGE', 'media_url': 'https://cdn.example/fresca.jpg'}]},
                              ttl=300)
        try:
            respuesta, _html = self.panel(u)
        finally:
            estado_compartido.delete(pub.clave_cache('instagram', ig))
        self.assertEqual(respuesta.context['panel']['mosaico']['grande']['imagen'], 'https://cdn.example/fresca.jpg')

    def test_sin_enlaces_a_pantallas_por_red(self):
        u = self.usuario('lucia')
        self.con_datos(u)
        self.sesion(u, 'messenger', estado='error')
        for html in (self.panel(u)[1], self.panel(self.usuario('vacia'))[1]):
            contenido = html.split('<div class="ps">', 1)[1].split('id="modalBienvenida"', 1)[0]
            self.assertEqual(URL_POR_RED.findall(contenido), [])

    def test_sin_permiso_de_bandeja_ni_planificador_esos_bloques_no_salen(self):
        u = self.usuario('asesora', modulos=('/whatsapp/sesiones/',))
        self.con_datos(u)
        respuesta, html = self.panel(u)
        panel = respuesta.context['panel']
        self.assertIsNone(panel['plan'])
        self.assertEqual(panel['ahora']['cuadros'], [])
        self.assertNotIn('Te escribieron', html)
        self.assertNotIn('Próximos 7 días', html)
        self.assertNotIn('Crear publicación', html)

    def test_un_bloque_que_falla_no_tumba_el_panel(self):
        u = self.usuario('lucia')
        self.con_datos(u)
        with mock.patch.object(ps, 'mosaico', side_effect=RuntimeError('caida')), \
                self.assertLogs('seguridad.panel_social', 'ERROR'):
            respuesta, html = self.panel(u)
        self.assertIsNone(respuesta.context['panel']['mosaico'])
        self.assertIn('id="ps-pendientes-titulo"', html)
        self.assertNotIn('Tus últimas publicaciones', html)

    def contar(self, u):
        cliente = self.entrar(u)
        cliente.get('/panel/')
        with CaptureQueriesContext(connection) as consultas:
            self.assertEqual(cliente.get('/panel/').status_code, 200)
        return len(consultas)

    def test_numero_de_consultas_fijo_y_acotado(self):
        from crm.models import PerfilNegocioIA
        poco = self.usuario('poco')
        self.con_datos(poco, veces=1)
        mucho = self.usuario('mucho')
        self.con_datos(mucho, veces=6)
        for u in (poco, mucho):
            PerfilNegocioIA.objects.create(usuario=u)
        n_poco, n_mucho = self.contar(poco), self.contar(mucho)
        self.assertEqual(n_poco, n_mucho)
        self.assertLessEqual(n_mucho, 80)

    MARCA_LISTA = {'nombre': 'Código Base', 'descripcion': 'Software a medida para pymes.', 'logo_url': '/media/logo.png',
                   'colores': ['#1d4ed8', '#f59e0b', '#10b981'], 'letra': 'Montserrat', 'tono': 'Cercano',
                   'hashtags': '', 'cierre': '', 'productos': 0, 'servicios': 0}

    def test_marca_sin_configurar_muestra_el_aviso_grande_con_lo_que_falta(self):
        u = self.usuario('nueva_marca', modulos=MODULOS + ('/crm/perfil_empresa/',))
        self.con_datos(u)
        respuesta, html = self.panel(u)
        marca = respuesta.context['panel']['marca']
        self.assertFalse(marca['completa'])
        self.assertEqual([p['clave'] for p in marca['partes'] if not p['lista']], ['logo', 'colores', 'nombre', 'descripcion'])
        self.assertIn('class="ps-marca-falta"', html)
        self.assertIn('Configura tu marca para que la IA cree tus publicaciones', html)
        self.assertIn('Te faltan 4 de 4', html)
        self.assertRegex(html, r'<a class="btn ps-marca-boton" href="/crm/perfil_empresa/">Configurar mi marca')
        self.assertNotIn('Editar mi marca', html)
        self.assertLess(html.index('ps-marca-falta'), html.index('id="ps-pendientes-titulo"'))

    def test_marca_sin_configurar_sin_acceso_a_mi_marca_no_ofrece_el_boton(self):
        u = self.usuario('asesor_marca')
        self.con_datos(u)
        _respuesta, html = self.panel(u)
        self.assertIn('class="ps-marca-falta"', html)
        self.assertNotIn('Configurar mi marca', html)
        self.assertNotIn('href="/crm/perfil_empresa/"', html)
        self.assertIn('Pide al responsable de tu equipo que complete la marca', html)

    def test_marca_configurada_tarjeta_compacta_con_sus_datos(self):
        u = self.usuario('marca_ok', modulos=MODULOS + ('/crm/perfil_empresa/',))
        self.con_datos(u)
        with mock.patch('whatsapp.funciones_crear_ia.resumen_marca', return_value=dict(self.MARCA_LISTA)):
            respuesta, html = self.panel(u)
        self.assertTrue(respuesta.context['panel']['marca']['completa'])
        self.assertNotIn('ps-marca-falta', html)
        self.assertIn('class="ps-tarjeta ps-marca"', html)
        self.assertIn('Código Base', html)
        self.assertIn('src="/media/logo.png" alt="Logo de Código Base"', html)
        self.assertIn('fill="#f59e0b"', html)
        self.assertIn('Montserrat', html)
        self.assertIn('Cercano', html)
        self.assertRegex(html, r'<a class="btn btn-light" href="/crm/perfil_empresa/">.*Editar mi marca</a>')
        self.assertRegex(html, r'<a class="btn ps-btn-ia" href="/publicaciones/generar-con-ia/">.*Crear un post con mi marca</a>')
        self.assertLess(html.index('id="ps-pendientes-titulo"'), html.index('ps-marca'))

    def test_los_colores_heredados_de_la_plataforma_cuentan_como_faltantes(self):
        from core import tema_plantilla
        u = self.usuario('heredados')
        base = [tema_plantilla.DEFECTO['primario'], tema_plantilla.DEFECTO['secundario']]
        with mock.patch('whatsapp.funciones_crear_ia.resumen_marca', return_value=dict(self.MARCA_LISTA, colores=base)):
            marca = ps.marca(u, None)
        self.assertFalse(marca['completa'])
        self.assertEqual([p['clave'] for p in marca['partes'] if not p['lista']], ['colores'])
        self.assertEqual(marca['url_editar'], '/crm/perfil_empresa/')
        with mock.patch('whatsapp.funciones_crear_ia.resumen_marca', return_value=None):
            self.assertEqual(ps.marca(u, None)['faltan'], 4)

    def test_generar_con_ia_es_la_accion_principal_solo_con_acceso(self):
        u = self.usuario('con_ia')
        self.con_datos(u)
        _respuesta, html = self.panel(u)
        saludo = html.split('class="ps-saludo-acciones"', 1)[1].split('</div>', 1)[0]
        self.assertIn('<a class="btn ps-btn-ia ps-btn-ia-latido" href="/publicaciones/generar-con-ia/">', saludo)
        self.assertIn('Generar con IA', saludo)
        self.assertIn('<a class="btn btn-light" href="/publicaciones/planificador/?nueva=1">', saludo)
        sin = self.usuario('sin_ia', modulos=('/whatsapp/sesiones/',))
        self.con_datos(sin)
        respuesta, html = self.panel(sin)
        self.assertEqual(respuesta.context['panel']['url_ia'], '')
        self.assertNotIn('/publicaciones/generar-con-ia/', html)
        self.assertNotIn('Generar con IA', html)
        self.assertNotIn('Crear un post con mi marca', html)

    def test_cuenta_nueva_tambien_pide_la_marca(self):
        u = self.usuario('nueva_sin_redes')
        _respuesta, html = self.panel(u)
        self.assertIn('Conecta tu primera red', html)
        self.assertIn('Configura tu marca para que la IA cree tus publicaciones', html)
        self.assertIn('ps-btn-ia-latido', html)
