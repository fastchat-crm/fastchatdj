"""Pruebas de los contactos unificados (`whatsapp/contactos_unificados.py` y
`whatsapp/view_contactos_unificados.py`) con la base en memoria. Con los ajustes del repositorio:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_contactos_unificados
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import RequestFactory, SimpleTestCase, TestCase

from whatsapp import contactos_unificados as cu
from whatsapp import view_contactos_unificados as vista
from whatsapp.test_cuentas_oauth import base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAS_LAS_RUTAS = ('/whatsapp/contacto/', '/instagram/contactos/', '/facebook/contactos/', '/tiktok/contactos/')


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class CatalogoTest(SimpleTestCase):
    def test_url_y_redes_abiertas_por_la_pantalla_por_red(self):
        self.assertEqual(cu.url_contactos('todas'), '/contactos/todas/')
        self.assertEqual(cu.url_contactos('instagram', cuenta=4, criterio=''), '/contactos/instagram/?cuenta=4')
        self.assertEqual(cu.redes_abiertas(None, ['tiktok', 'whatsapp']), ['whatsapp', 'tiktok'])
        self.assertEqual(cu.redes_abiertas((), ['whatsapp', 'instagram']), [])
        self.assertEqual(cu.redes_abiertas(('/contactos/',), ['whatsapp']), [])
        self.assertEqual(cu.redes_abiertas(('/facebook/contactos/',), ['whatsapp', 'facebook']), ['facebook'])
        self.assertEqual(cu.proveedores_de(['whatsapp', 'facebook']), ['baileys', 'meta', 'messenger'])

    def test_barra_con_todas_solo_si_hay_dos_o_mas_redes(self):
        dos = cu.barra('todas', ['whatsapp', 'instagram'], ['whatsapp', 'instagram'], [], None, '', {'whatsapp': 2, 'instagram': 3})
        self.assertEqual([c['clave'] for c in dos['redes']], ['todas', 'whatsapp', 'instagram'])
        self.assertEqual(dos['redes'][0]['total'], 5)
        una = cu.barra('whatsapp', ['whatsapp'], ['whatsapp'], [], None, '', {'whatsapp': 2})
        self.assertEqual((una['redes'], una['red_unica']), ([], 'whatsapp'))


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import Contacto, PerfilSesionWhatsApp, SesionWhatsApp
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.ajeno = Usuario.objects.create_user(username='ajeno', password='x', is_staff=True)
        self.miembro = Usuario.objects.create_user(username='miembro', password='x', is_staff=True)

        def sesion(proveedor, dueno, nombre, **extra):
            return SesionWhatsApp.objects.create(nombre=nombre, session_id=f'{proveedor}-{nombre}', proveedor=proveedor,
                                                 usuario=dueno, **extra)

        self.wa = sesion('baileys', self.yo, 'Ventas')
        self.ig = sesion('instagram', self.yo, 'Marca')
        self.fb = sesion('messenger', self.yo, 'Pagina')
        self.tk = sesion('tiktok', self.yo, 'Tienda')
        self.wa_ajena = sesion('baileys', self.ajeno, 'Otro')
        self.ig_ajena = sesion('instagram', self.ajeno, 'OtroIG')
        self.wa_inactiva = sesion('meta', self.yo, 'Vieja', activo=False)
        PerfilSesionWhatsApp.objects.create(sesion=self.ig_ajena, usuario=self.miembro, rol='asesor')

        def contacto(sesion, nombre, numero, **extra):
            return Contacto.objects.create(sesion=sesion, contacto_nombre=nombre, contacto_numero=numero, from_number=numero, **extra)

        self.c_wa = contacto(self.wa, 'Ana Perez', '593990000001')
        self.c_ig = contacto(self.ig, 'Beto Marca', 'ig-1')
        self.c_fb = contacto(self.fb, 'Carla Pagina', 'ps-1')
        self.c_tk = contacto(self.tk, 'Dani Tienda', 'tk-1')
        self.c_ajeno = contacto(self.wa_ajena, 'Ana Ajena', '593990000999')
        self.c_ig_ajeno = contacto(self.ig_ajena, 'Eva Ajena', 'ig-9')
        self.c_borrado = contacto(self.wa, 'Ana Borrada', '593990000002', status=False)
        self.c_sesion_inactiva = contacto(self.wa_inactiva, 'Ana Vieja', '593990000003')

    def nombres(self, consulta):
        return sorted(consulta.values_list('contacto_nombre', flat=True))

    def test_el_alcance_es_el_historial_del_usuario_y_nada_mas(self):
        todas = cu.contactos_de(self.yo, list(cu.REDES))
        self.assertEqual(self.nombres(todas), ['Ana Perez', 'Ana Vieja', 'Beto Marca', 'Carla Pagina', 'Dani Tienda'])
        self.assertEqual(self.nombres(cu.contactos_de(self.ajeno, list(cu.REDES))), ['Ana Ajena', 'Eva Ajena'])

    def test_un_miembro_ve_solo_la_sesion_donde_participa(self):
        self.assertEqual(self.nombres(cu.contactos_de(self.miembro, list(cu.REDES))), ['Eva Ajena'])
        self.assertEqual(cu.redes_con_cuentas(self.miembro), ['instagram'])

    def test_el_filtro_por_red_solo_restringe(self):
        completo = set(cu.contactos_de(self.yo, list(cu.REDES)).values_list('pk', flat=True))
        for red in cu.REDES:
            filtrado = set(cu.contactos_de(self.yo, [red]).values_list('pk', flat=True))
            self.assertLessEqual(filtrado, completo)
        self.assertEqual(self.nombres(cu.contactos_de(self.yo, ['instagram'])), ['Beto Marca'])
        self.assertEqual(self.nombres(cu.contactos_de(self.yo, ['whatsapp'])), ['Ana Perez', 'Ana Vieja'])

    def test_el_filtro_por_cuenta_y_la_busqueda_no_amplian_el_alcance(self):
        self.assertEqual(self.nombres(cu.contactos_de(self.yo, ['whatsapp'], cuenta=self.wa)), ['Ana Perez'])
        self.assertEqual(self.nombres(cu.contactos_de(self.yo, ['whatsapp'], cuenta=self.wa_ajena)), [])
        self.assertEqual(self.nombres(cu.contactos_de(self.yo, list(cu.REDES), criterio='ana')), ['Ana Perez', 'Ana Vieja'])
        self.assertEqual(self.nombres(cu.contactos_de(self.yo, list(cu.REDES), criterio='9999')), [])
        self.assertEqual(self.nombres(cu.contactos_de(self.yo, list(cu.REDES), criterio='593990000001')), ['Ana Perez'])
        self.assertEqual(cu.cuentas_de(self.yo, ['instagram']), [self.ig])

    def test_las_redes_del_equipo_salen_de_las_sesiones_activas_visibles(self):
        self.assertEqual(cu.redes_con_cuentas(self.yo), ['whatsapp', 'instagram', 'facebook', 'tiktok'])

    def _pedir(self, usuario, ruta='/contactos/todas/', red='todas', rutas=None, **consulta):
        peticion = RequestFactory().get(ruta, consulta)
        peticion.user = usuario
        captura = {}

        def pintar(_peticion, plantilla, data):
            captura.update(plantilla=plantilla, data=data)
            return mock.Mock(status_code=200)

        def sin_guardia(peticion_, _ruta, funcion, *args, **kwargs):
            captura['ruta_permiso'] = _ruta
            return funcion(peticion_, *args, **kwargs)

        with mock.patch.object(vista.bandeja, 'rutas_del_usuario', return_value=rutas), \
                mock.patch.object(vista.bandeja, 'con_guardia', side_effect=sin_guardia), \
                mock.patch.object(vista, 'render', side_effect=pintar), \
                mock.patch.object(vista, 'addData'):
            respuesta = vista.contactosUnificadosView.__wrapped__.__wrapped__(peticion, red=red)
        return respuesta, captura

    def test_la_vista_lista_solo_lo_del_alcance_y_pagina(self):
        _respuesta, captura = self._pedir(self.yo)
        self.assertEqual(captura['plantilla'], 'whatsapp/contactos/listado.html')
        self.assertEqual([f['nombre'] for f in captura['data']['filas']], ['Ana Perez', 'Ana Vieja', 'Beto Marca', 'Carla Pagina', 'Dani Tienda'])
        self.assertEqual([f['pausada'] for f in captura['data']['filas']], [False, True, False, False, False])
        self.assertEqual(captura['data']['total'], 5)
        _respuesta, captura = self._pedir(self.ajeno)
        self.assertEqual({f['nombre'] for f in captura['data']['filas']}, {'Ana Ajena', 'Eva Ajena'})

    def test_paginacion_de_21_en_21(self):
        from whatsapp.models import Contacto
        Contacto.objects.bulk_create([Contacto(sesion=self.wa, contacto_nombre=f'Zeta {n:02d}', contacto_numero=f'5939{n:06d}', from_number=f'5939{n:06d}')
                                      for n in range(30)])
        _respuesta, captura = self._pedir(self.yo, red='whatsapp')
        self.assertEqual((len(captura['data']['filas']), captura['data']['total']), (21, 32))
        self.assertEqual(captura['data']['pagina'].paginator.num_pages, 2)
        _respuesta, captura = self._pedir(self.yo, red='whatsapp', page='2')
        self.assertEqual(len(captura['data']['filas']), 11)
        _respuesta, captura = self._pedir(self.yo, red='whatsapp', page='99')
        self.assertEqual(captura['data']['pagina'].number, 2)

    def test_red_que_el_rol_no_abre_no_se_ofrece_ni_amplia(self):
        _respuesta, captura = self._pedir(self.yo, rutas=('/facebook/contactos/', '/instagram/contactos/'))
        self.assertEqual({f['red'] for f in captura['data']['filas']}, {'instagram', 'facebook'})
        self.assertEqual([c['clave'] for c in captura['data']['barra']['redes']], ['todas', 'instagram', 'facebook'])
        respuesta, captura = self._pedir(self.yo, red='whatsapp', rutas=('/facebook/contactos/', '/instagram/contactos/'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], '/contactos/')

    def test_todas_con_una_sola_red_abierta_redirige_a_esa_red(self):
        respuesta, _captura = self._pedir(self.miembro, red='todas')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/contactos/'))
        raiz = RequestFactory().get('/contactos/', {'criterio': 'eva', 'otro': 'x'})
        raiz.user = self.miembro
        with mock.patch.object(vista.bandeja, 'rutas_del_usuario', return_value=None):
            respuesta = vista.contactosUnificadosView.__wrapped__.__wrapped__(raiz, red=None)
        self.assertEqual(respuesta['Location'], '/contactos/instagram/?criterio=eva')

    def test_cuenta_ajena_o_invalida_da_lista_vacia_con_aviso(self):
        for valor in (str(self.wa_ajena.pk), 'abc', '99999999999'):
            _respuesta, captura = self._pedir(self.yo, cuenta=valor)
            self.assertEqual(captura['data']['filas'], [], valor)
            self.assertTrue(captura['data']['cuenta_no_disponible'], valor)
        _respuesta, captura = self._pedir(self.yo, cuenta=str(self.ig.pk))
        self.assertEqual([f['nombre'] for f in captura['data']['filas']], ['Beto Marca'])

    def test_sin_redes_abiertas_sale_la_pantalla_vacia(self):
        _respuesta, captura = self._pedir(self.yo, ruta='/contactos/', red=None, rutas=())
        self.assertEqual(captura['plantilla'], 'whatsapp/contactos/vacio.html')
        self.assertTrue(captura['data']['sin_permiso'])

    def test_cada_contacto_lleva_a_su_pantalla_por_red(self):
        _respuesta, captura = self._pedir(self.yo)
        urls = {f['nombre']: f['url'] for f in captura['data']['filas']}
        self.assertEqual(urls['Ana Perez'], f'/whatsapp/contacto/?id={self.c_wa.pk}')
        self.assertEqual(urls['Carla Pagina'], f'/facebook/contactos/?id={self.c_fb.pk}')
        self.assertEqual(urls['Dani Tienda'], f'/tiktok/contactos/?id={self.c_tk.pk}')

    def test_la_guardia_exige_la_pantalla_por_red(self):
        _respuesta, captura = self._pedir(self.yo, red='instagram')
        self.assertEqual(captura['ruta_permiso'], '/instagram/contactos/')

    def test_la_ruta_resuelve_a_la_vista(self):
        from django.urls import resolve
        for ruta in ('/contactos/', '/contactos/todas/', '/contactos/tiktok/'):
            self.assertEqual(resolve(ruta).func.__name__, 'contactosUnificadosView', ruta)


class PlantillasTest(SimpleTestCase):
    def test_sin_comentarios_ni_estilos_en_linea(self):
        for ruta in ('whatsapp/templates/whatsapp/contactos/listado.html', 'whatsapp/templates/whatsapp/contactos/_barra.html',
                     'whatsapp/templates/whatsapp/contactos/vacio.html'):
            contenido = leer(ruta)
            for prohibido in ('{#', '<!--', 'style="', '<style', '|safe', 'tenés', 'podés'):
                self.assertNotIn(prohibido, contenido, (ruta, prohibido))
        hoja = leer('static/css/whatsapp/contactos_unificados.css')
        self.assertNotIn('/*', hoja)
        self.assertNotIn('!important', hoja)
        for verde in ('#25d366', '37, 211, 102', '#1fb855'):
            self.assertNotIn(verde, hoja)


class MenuTest(SimpleTestCase):
    def test_la_entrada_es_multired_y_va_en_contactos_y_ventas(self):
        from seguridad import etapas
        self.assertTrue(etapas.entrada_visible('/contactos/', {'whatsapp'}))
        self.assertFalse(etapas.entrada_visible('/contactos/', {'youtube'}))
        self.assertTrue(any('/contactos/' in prefijos for nombre, _i, prefijos in etapas.SECCIONES_MENU if nombre == etapas.CONTACTOS_Y_VENTAS))
        self.assertIsNone(etapas.red_de_url('/contactos/'))
