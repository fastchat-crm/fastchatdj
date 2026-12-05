"""Campañas entre dos clientes: la plantilla y las etiquetas de otro cliente responden como inexistentes.

Corre sin base de datos con el arnés de test_campanas_post (modelos en memoria, cliente A y cliente B).
"""
import os
import re
import unittest

from whatsapp.test_campanas_post import CampanasDosClientesBase
from whatsapp.test_idor_contactos import DUENO_A, DUENO_B, INEXISTENTE


class PlantillaYEtiquetasTest(CampanasDosClientesBase):

    def test_plantilla_ajena_responde_como_inexistente(self):
        no_encontrada = {'error': True, 'message': 'Plantilla no encontrada.'}
        for como, ajena in ((DUENO_A, '40'), (DUENO_A, str(INEXISTENTE)), (DUENO_B, '30')):
            self.assertEqual(self.post(como, tipo='plantilla', plantilla_id=ajena), no_encontrada, (como, ajena))
        self.assertEqual(self.creadas, [])

    def test_plantilla_propia_se_guarda(self):
        self.assertFalse(self.post(tipo='plantilla', plantilla_id='30')['error'])
        self.assertFalse(self.post(DUENO_B, tipo='plantilla', plantilla_id='40')['error'])
        self.assertFalse(self.post()['error'])
        self.assertEqual([campana.datos['plantilla_id'] for campana in self.creadas], [30, 40, None])

    def test_etiqueta_ajena_da_error_de_validacion(self):
        invalida = {'error': True, 'message': 'Etiqueta no encontrada.'}
        for campo in ('etiquetas_incluir[]', 'etiquetas_excluir[]'):
            for como, ids in ((DUENO_A, ['500', '600']), (DUENO_A, ['500', str(INEXISTENTE)]), (DUENO_B, ['510'])):
                self.assertEqual(self.post(como, **{campo: ids}), invalida, (campo, como, ids))
        self.assertEqual(self.creadas, [])

    def test_etiquetas_del_equipo_se_guardan(self):
        self.assertFalse(self.post(**{'etiquetas_incluir[]': ['500', '510', '500'], 'etiquetas_excluir[]': ['510']})['error'])
        campana = self.creadas[0]
        incluidas, = campana.etiquetas_incluir.set.call_args.args
        excluidas, = campana.etiquetas_excluir.set.call_args.args
        self.assertEqual(sorted(etiqueta.pk for etiqueta in incluidas), [500, 510])
        self.assertEqual([etiqueta.pk for etiqueta in excluidas], [510])

    def test_sin_etiquetas_no_toca_las_relaciones(self):
        self.assertFalse(self.post()['error'])
        self.creadas[0].etiquetas_incluir.set.assert_not_called()
        self.creadas[0].etiquetas_excluir.set.assert_not_called()

    def test_add_es_la_unica_escritura_de_plantilla_y_etiquetas(self):
        """No existen editar ni duplicar campaña; si se agregan, tienen que pasar por la misma validación."""
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'view_campanas.py'), encoding='utf-8') as archivo:
            fuente = archivo.read()
        self.assertEqual(fuente.count('Campana.objects.create('), 1)
        self.assertEqual(re.findall(r'plantilla_id\s*=\s*(.+)', fuente), ["(plantillas.get(pk=int(request.POST['plantilla_id'])).pk"])
        self.assertEqual(re.findall(r'etiquetas_(?:incluir|excluir)\.set\((.+)\)', fuente), ['incluir', 'excluir'])
        self.assertNotRegex(fuente, r"action == '(editar|change|duplicar|copiar)")


if __name__ == '__main__':
    unittest.main()
