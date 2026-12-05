"""Modales de participantes y de anuncios de una sesión: los datos van como texto, nunca concatenados en HTML.

Dos bajos de la revisión de seguridad: `_modal_usuarios.html` concatenaba el nombre del usuario (y su documento,
correo, teléfono y foto, también en el buscador de personas) y `_modal_ads_config.html` el nombre de la cuenta de
anuncios (y moneda, gasto, mensajes y la tabla de campañas de Meta). Pruebas sobre la plantilla, sin base de datos.
"""
import os
import re
import unittest


class ModalesDeSesionesTest(unittest.TestCase):
    """Los modales de participantes y de anuncios no concatenan datos dentro de HTML: van como texto."""

    @staticmethod
    def leer(nombre):
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates/whatsapp/sesiones', nombre)
        with open(ruta, encoding='utf-8') as archivo:
            return archivo.read()

    def test_participantes_de_la_sesion(self):
        modal = self.leer('_modal_usuarios.html')
        datos = r'(?:user|repo|item)\.(?:nombre|documento|email|telcelular|foto|text)\b'
        self.assertIsNone(re.search(r"<[^'\n]*'\s*\+\s*\(?" + datos, modal))
        self.assertIsNone(re.search(datos + r"[^'\n]*\+\s*'[^'\n]*<", modal))
        for fragmento in ("$('<b>').text(user.nombre || '')", "$('<span>').text(user.documento || '')",
                          "$('<span>').text(repo.text || '')", "$('<span>').text(item.text)",
                          ".attr('href', 'mailto:' + user.email)", "var nombreHtml = $('<div class=\"d-flex align-items-center\">').append($foto, $info).prop('outerHTML');"):
            self.assertIn(fragmento, modal)

    def test_anuncios_de_la_sesion(self):
        modal = self.leer('_modal_ads_config.html')
        self.assertIn("return $('<span>').text(valor == null ? '' : String(valor)).html();", modal)
        self.assertIn("if (r.name) det.push('<b>' + textoHtml(r.name) + '</b>');", modal)
        self.assertIn("'<tr><td>' + textoHtml(c.nombre || '')", modal)
        self.assertIsNone(re.search(r'\+\s*\(?(?:r|c)\.[a-z_]+', modal))

    def test_probar_y_campanas_no_siguen_si_no_se_guardo(self):
        """Si `ads_guardar_config` rechaza la cuenta publicitaria (no se pudo leer con ese token), "Probar" y "Traer
        campañas" no llaman a `ads_probar` ni a `ads_campanas` con la configuración vieja: muestran el error del guardado."""
        modal = self.leer('_modal_ads_config.html')
        for siguiente in ('ads_probar', 'ads_campanas'):
            cadena = re.search(r"post\('ads_guardar_config',.*?post\('" + siguiente + r"'", modal, re.S)
            self.assertIsNotNone(cadena, siguiente)
            self.assertIn('}).then(function (g) {\n        if (g.error) { return g; }\n        return post(\'' + siguiente, cadena.group(0))
            despues = modal[cadena.end():cadena.end() + 600]
            self.assertIn("if (r.error)", despues)
            self.assertIn("mostrarResultado('err'", despues)



if __name__ == '__main__':
    unittest.main()
