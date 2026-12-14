"""Ventana del botón «Probar» de una clave (Configurar IA › Claves y proveedores y Agentes de IA): el título, el icono y
los botones dependen de la clase de error que manda el servidor, y el resumen de «Probar todas» usa las mismas
palabras que la lista («Activa» / «Con error»). Sin base de datos:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_probar_clave_ventana
"""
import json
import os
import re
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import RequestFactory, SimpleTestCase

from crm import view_centro_ia, view_mientrenamiento

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def _clave(estado=True):
    """Una clave de un cliente (`perfil_id`): desde la Revisión 2026-12-08, ronda 5, una clave sin perfil es de la
    plataforma y probarla es del Administrador (`view_centro_ia._permiso_de_prueba`)."""
    return SimpleNamespace(id=7, alias='Clave inventada', modelo='gpt-4o-mini', proveedor='openai', estado=estado,
                           perfil_id=1, get_proveedor_display=lambda: 'OpenAI')


class ResultadoDeProbarTest(SimpleTestCase):
    def fallo(self, clase, activo, titulo):
        return {'clase': clase, 'status': view_mientrenamiento.ESTADOS_DE_PRUEBA[clase], 'titulo': titulo,
                'message': f'Texto de {clase}.', 'activo': activo, 'modelo_invalido': False}

    def test_la_prueba_fallida_lleva_titulo_y_si_la_clave_sigue_activa(self):
        llm = mock.Mock()
        llm.invoke.side_effect = RuntimeError('fallo inventado')
        with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', return_value=llm), \
                mock.patch.object(view_mientrenamiento, '_resultado_de_prueba_fallida',
                                  return_value=self.fallo('ritmo', True, 'Límite de ritmo del proveedor')):
            res = view_mientrenamiento._probar_apikey_simple(_clave())
        self.assertEqual((res['ok'], res['clase'], res['titulo'], res['activo']),
                         (False, 'ritmo', 'Límite de ritmo del proveedor', True))

    def test_probar_una_clave_devuelve_clase_titulo_y_estado(self):
        peticion = RequestFactory().post('/crm/centro-ia/claves/', {'action': 'probar_key', 'pk': 7})
        casos = (({'ok': False, 'clase': 'credencial', 'titulo': 'Clave rechazada por el proveedor', 'activo': False,
                   'message': 'El proveedor rechazó la clave.', 'status': 'auth'},
                  ('credencial', 'Clave rechazada por el proveedor', False)),
                 ({'ok': False, 'clase': 'ritmo', 'titulo': 'Límite de ritmo del proveedor', 'activo': True,
                   'message': 'Espera un minuto.', 'status': 'ritmo'},
                  ('ritmo', 'Límite de ritmo del proveedor', True)))
        for resultado, esperado in casos:
            with self.subTest(clase=resultado['clase']), \
                    mock.patch.object(view_centro_ia, '_key_del_perfil', return_value=_clave()), \
                    mock.patch.object(view_mientrenamiento, '_probar_apikey_simple', return_value=resultado):
                dato = json.loads(view_centro_ia._probar_key(peticion, SimpleNamespace(id=1)).content)
            self.assertTrue(dato['error'])
            self.assertEqual((dato['clase'], dato['titulo'], dato['activo']), esperado)
            self.assertEqual(dato['message'], resultado['message'])


class ResumenDeProbarTodasTest(SimpleTestCase):
    def test_todas_responden(self):
        self.assertEqual(view_centro_ia.resumen_de_pruebas([{'ok': True}, {'ok': True}]), '2 de 2 responden correctamente.')

    def test_separa_las_que_siguen_activas_de_las_que_quedaron_con_error(self):
        resultados = [{'ok': True}, {'ok': False, 'activo': True}, {'ok': False, 'activo': True},
                      {'ok': False, 'activo': False}]
        self.assertEqual(view_centro_ia.resumen_de_pruebas(resultados),
                         '1 de 4 responden. 2 no respondieron ahora y siguen activas. 1 quedó con error.')
        self.assertEqual(view_centro_ia.resumen_de_pruebas([{'ok': False, 'activo': True}]),
                         '0 de 1 responden. 1 no respondió ahora y sigue activa.')
        self.assertEqual(view_centro_ia.resumen_de_pruebas([{'ok': False, 'activo': False}, {'ok': False, 'activo': False}]),
                         '0 de 2 responden. 2 quedaron con error.')

    def test_probar_todas_usa_el_resumen(self):
        fuente = leer('crm/view_centro_ia.py')
        cuerpo = fuente[fuente.index('def _probar_todas('):]
        self.assertIn("'message': resumen_de_pruebas(resultados),", cuerpo[:cuerpo.index('\ndef ')])
        self.assertNotIn("f'{ok_count} responden, {fallidas} con problemas.'", fuente)


class VentanasDelNavegadorTest(SimpleTestCase):
    def test_configurar_ia_usa_titulo_e_icono_de_la_clase(self):
        fuente = leer('crm/templates/crm/centro_ia/index.html')
        self.assertNotIn('La key no respondió', fuente)
        bloque = fuente[fuente.index("$('.cia-probar').on('click'"):fuente.index("$('.cia-marcar').on('click'")]
        self.assertIn("(ok ? 'cia-prueba-ok' : (r.activo === false ? 'cia-prueba-error' : 'cia-prueba-aviso'))", bloque)
        self.assertIn("textContent = ok ? 'Conexión exitosa' : 'No funciona';", bloque)
        self.assertIn("'Motivo: ' + [r.titulo || 'La clave no respondió', r.message].filter(Boolean).join('. ');", bloque)
        self.assertNotIn('innerHTML', bloque)
        self.assertIn("(res.activo === false ? 'cia-resultado-error' : 'cia-resultado-aviso')", fuente)
        version = re.search(r'/static/css/crm/centro_ia\.css\?v(\d+)\.(\d+)', fuente)
        self.assertIsNotNone(version, 'la plantilla carga centro_ia.css con su ?v')
        self.assertGreaterEqual(tuple(int(n) for n in version.groups()), (3, 7),
                                'al menos la versión de la hoja que trae .cia-resultado-aviso')
        css = leer('static/css/crm/centro_ia.css')
        self.assertIn('.cia-resultado-aviso {\n    background: #fffbeb;\n    color: #854d0e;\n}', css)

    def test_entrenamiento_no_ofrece_actualizar_plan_ante_una_clave_rechazada(self):
        fuente = leer('crm/templates/crm/entrenamiento/form.html')
        self.assertNotIn("title: 'API Key inválida'", fuente)
        self.assertNotIn('billingLinks', fuente)
        rechazo = fuente[fuente.index('} else if (!activo) {\n                    Swal.fire({'):]
        rechazo = rechazo[:rechazo.index('} else if (modeloInvalido)')]
        self.assertIn("title: res.titulo || 'La clave quedó desactivada',", rechazo)
        self.assertIn("enlacesProveedor(res.clase === 'cupo')", rechazo)
        modelo = fuente[fuente.index('} else if (modeloInvalido)'):fuente.index('} else if (res.fallo)')]
        self.assertIn('enlacesProveedor(false)', modelo)
        self.assertRegex(fuente, r"const plan = conPlan && bl\.billing_url;")


def _contraste(texto, fondo):
    def luminancia(color):
        valores = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        lineal = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in valores]
        return 0.2126 * lineal[0] + 0.7152 * lineal[1] + 0.0722 * lineal[2]
    claro, oscuro = sorted((luminancia(texto), luminancia(fondo)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


class ContrasteTest(SimpleTestCase):
    def test_el_aviso_se_lee(self):
        self.assertGreaterEqual(_contraste('#854d0e', '#fffbeb'), 4.5)


class ChequeosDelSistemaTest(SimpleTestCase):
    def test_django_no_reporta_errores(self):
        from django.core.checks import ERROR, run_checks
        self.assertEqual([m.id for m in run_checks() if m.level >= ERROR], [])
