"""Pruebas de `crm/tema_resolucion.py` y de las vistas de la hoja y de la muestra, sin base de
datos: se sustituyen las consultas, la caché y el guardado. Con el Python del proyecto:

    python -m unittest crm.test_tema_resolucion -v
"""
import json
import sys
import types
import unittest
from unittest import mock

from core import tema_plantilla as plantilla
from crm import tema_resolucion as tr

OWNER, MIEMBRO, OTRO_DUENO, MIEMBRO_DE_DOS, NUEVO, ADMIN = 1, 2, 3, 4, 5, 9
urlpatterns = []


class CacheFalsa:
    def __init__(self):
        self.datos = {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ttl):
        self.datos[clave] = valor

    def add(self, clave, valor, ttl):
        if clave in self.datos:
            return False
        self.datos[clave] = valor
        return True

    def delete(self, clave):
        self.datos.pop(clave, None)


class Usuario:
    def __init__(self, pk, is_superuser=False, is_authenticated=True):
        self.pk = pk
        self.is_superuser = is_superuser
        self.is_authenticated = is_authenticated


class Peticion:
    def __init__(self, usuario, method='GET'):
        self.user = usuario
        self.method = method


ANONIMO = Usuario(None, is_authenticated=False)


class EscenarioTest(unittest.TestCase):
    """OWNER y OTRO_DUENO tienen sesiones; MIEMBRO atiende una sesión de OWNER;
    MIEMBRO_DE_DOS atiende sesiones de los dos (su membresía más antigua es la de OWNER);
    NUEVO no tiene sesiones ni membresías; ADMIN es superusuario y miembro de OWNER."""

    def setUp(self):
        self.cache = CacheFalsa()
        self.sesiones_propias = {OWNER, OTRO_DUENO}
        self.membresias = {MIEMBRO: OWNER, MIEMBRO_DE_DOS: OWNER, ADMIN: OWNER}
        self.guardado = {}
        self.lecturas = []
        self.escrituras = []
        self.borrados = []
        self.plataforma = None
        self.lecturas_plataforma = 0
        self.escrituras_plataforma = []
        for nombre, efecto in (
            ('_cache', lambda: self.cache),
            ('_tiene_sesiones_propias', lambda uid: uid in self.sesiones_propias),
            ('_dueno_por_membresia', lambda uid: self.membresias.get(uid)),
            ('_leer_guardado', self._leer),
            ('_escribir_guardado', self._escribir),
            ('_borrar_guardado', self._borrar),
            ('_leer_plataforma', self._leer_plataforma),
            ('_escribir_plataforma', self._escribir_plataforma),
            ('_borrar_plataforma', self._borrar_plataforma),
            ('_invalidar_al_confirmar', tr.invalidar),
        ):
            parche = mock.patch.object(tr, nombre, side_effect=efecto)
            parche.start()
            self.addCleanup(parche.stop)

    def _leer(self, dueno_id):
        self.lecturas.append(dueno_id)
        return self.guardado.get(dueno_id)

    def _escribir(self, dueno_id, primario, secundario, request):
        self.escrituras.append((dueno_id, primario, secundario))
        self.guardado[dueno_id] = (primario, secundario)

    def _borrar(self, dueno_id, request):
        self.borrados.append(dueno_id)
        self.guardado.pop(dueno_id, None)

    def _leer_plataforma(self):
        self.lecturas_plataforma += 1
        return self.plataforma

    def _escribir_plataforma(self, primario, secundario, request):
        self.escrituras_plataforma.append((primario, secundario))
        self.plataforma = (primario, secundario)

    def _borrar_plataforma(self, request):
        self.escrituras_plataforma.append(None)
        self.plataforma = None


class DuenoTest(EscenarioTest):
    def test_dueno_con_sesiones_es_su_propio_dueno(self):
        self.assertEqual(tr.calcular_dueno(OWNER), OWNER)

    def test_miembro_resuelve_al_dueno_de_su_sesion(self):
        self.assertEqual(tr.calcular_dueno(MIEMBRO), OWNER)

    def test_miembro_de_dos_equipos_resuelve_al_de_su_membresia_mas_antigua(self):
        self.assertEqual(tr.calcular_dueno(MIEMBRO_DE_DOS), OWNER)

    def test_dueno_que_ademas_es_miembro_de_otro_sigue_siendo_dueno(self):
        self.membresias[OTRO_DUENO] = OWNER
        self.assertEqual(tr.calcular_dueno(OTRO_DUENO), OTRO_DUENO)

    def test_cuenta_nueva_es_su_propio_dueno(self):
        self.assertEqual(tr.calcular_dueno(NUEVO), NUEVO)

    def test_anonimo_no_tiene_dueno(self):
        self.assertIsNone(tr.dueno_del_tema(ANONIMO))
        self.assertIsNone(tr.dueno_del_tema(None))

    def test_dueno_queda_en_cache(self):
        self.assertEqual(tr.dueno_del_tema(Usuario(MIEMBRO)), OWNER)
        self.membresias[MIEMBRO] = OTRO_DUENO
        self.assertEqual(tr.dueno_del_tema(Usuario(MIEMBRO)), OWNER)


class TemaYContextoTest(EscenarioTest):
    def test_sin_tema_propio_no_hay_hoja(self):
        self.assertIsNone(tr.tema_de_usuario(Usuario(OWNER)))
        self.assertEqual(tr.contexto_tema(Peticion(Usuario(OWNER))), {})

    def test_miembro_ve_el_tema_de_su_dueno(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        tema = tr.tema_de_usuario(Usuario(MIEMBRO))
        self.assertEqual((tema['primario'], tema['secundario']), ('#1d4ed8', '#93c5fd'))
        url = tr.contexto_tema(Peticion(Usuario(MIEMBRO)))['tema_css_url']
        self.assertEqual(url, '/crm/tema/{}.css'.format(plantilla.huella('#1d4ed8', '#93c5fd')))
        self.assertEqual(tr.contexto_tema(Peticion(Usuario(OWNER))), {'tema_css_url': url})

    def test_otra_organizacion_no_ve_ese_tema(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        self.assertEqual(tr.contexto_tema(Peticion(Usuario(OTRO_DUENO))), {})

    def test_anonimo_no_recibe_hoja(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        self.assertEqual(tr.contexto_tema(Peticion(ANONIMO)), {})

    def test_contexto_nunca_rompe_la_pagina(self):
        with mock.patch.object(tr, '_tiene_sesiones_propias', side_effect=RuntimeError('BD caída')):
            with self.assertLogs(tr.logger, level='ERROR'):
                self.assertEqual(tr.contexto_tema(Peticion(Usuario(OWNER))), {})

    def test_colores_quedan_en_cache(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        tr.contexto_tema(Peticion(Usuario(OWNER)))
        tr.contexto_tema(Peticion(Usuario(MIEMBRO)))
        tr.contexto_tema(Peticion(Usuario(OWNER)))
        self.assertEqual(self.lecturas, [OWNER])

    def test_sin_tema_tambien_queda_en_cache(self):
        tr.contexto_tema(Peticion(Usuario(OWNER)))
        tr.contexto_tema(Peticion(Usuario(OWNER)))
        self.assertEqual(self.lecturas, [OWNER])


class GuardarTest(EscenarioTest):
    def test_dueno_guarda_y_su_equipo_lo_ve_enseguida(self):
        self.assertEqual(tr.contexto_tema(Peticion(Usuario(MIEMBRO))), {})
        tema = tr.guardar_tema(Peticion(Usuario(OWNER), 'POST'), '#F59E0B', '#ffff00')
        self.assertEqual(self.escrituras, [(OWNER, '#f59e0b', '#ffff00')])
        self.assertFalse(tema['es_base'])
        self.assertEqual(len(tema['ajustes']), 4)
        url = tr.contexto_tema(Peticion(Usuario(MIEMBRO)))['tema_css_url']
        self.assertIn(plantilla.huella('#f59e0b', '#ffff00'), url)

    def test_miembro_no_puede_guardar(self):
        with self.assertRaisesRegex(PermissionError, 'Solo el dueño'):
            tr.guardar_tema(Peticion(Usuario(MIEMBRO), 'POST'), '#1d4ed8', '#93c5fd')
        self.assertEqual(self.escrituras, [])

    def test_miembro_no_puede_restablecer(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        with self.assertRaises(PermissionError):
            tr.restablecer_tema(Peticion(Usuario(MIEMBRO), 'POST'))
        self.assertEqual(self.borrados, [])

    def test_anonimo_no_puede_guardar(self):
        with self.assertRaises(PermissionError):
            tr.guardar_tema(Peticion(ANONIMO, 'POST'), '#1d4ed8', '#93c5fd')

    def test_superusuario_puede_guardar_en_la_organizacion_que_resuelve(self):
        tr.guardar_tema(Peticion(Usuario(ADMIN, is_superuser=True), 'POST'), '#1d4ed8', '#93c5fd')
        self.assertEqual(self.escrituras, [(OWNER, '#1d4ed8', '#93c5fd')])

    def test_permiso_no_usa_la_cache_del_dueno(self):
        tr.dueno_del_tema(Usuario(NUEVO))
        self.membresias[NUEVO] = OWNER
        with self.assertRaises(PermissionError):
            tr.guardar_tema(Peticion(Usuario(NUEVO), 'POST'), '#1d4ed8', '#93c5fd')

    def test_color_invalido_no_guarda(self):
        for primario, secundario in (('#fff', '#00cdff'), ('#007b99', 'red;}body{x:y'), ('', '')):
            with self.assertRaises(ValueError):
                tr.guardar_tema(Peticion(Usuario(OWNER), 'POST'), primario, secundario)
        self.assertEqual(self.escrituras, [])

    def test_guardar_la_paleta_base_equivale_a_restablecer(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        tema = tr.guardar_tema(Peticion(Usuario(OWNER), 'POST'), '#00CDFF', '#95A0C5')
        self.assertTrue(tema['es_base'])
        self.assertEqual(self.escrituras, [])
        self.assertEqual(self.borrados, [OWNER])
        self.assertEqual(tr.contexto_tema(Peticion(Usuario(OWNER))), {})

    def test_restablecer_borra_e_invalida(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        self.assertIn('tema_css_url', tr.contexto_tema(Peticion(Usuario(MIEMBRO))))
        tr.restablecer_tema(Peticion(Usuario(OWNER), 'POST'))
        self.assertEqual(self.borrados, [OWNER])
        self.assertEqual(tr.contexto_tema(Peticion(Usuario(MIEMBRO))), {})

    def test_invalida_solo_al_confirmar_la_transaccion(self):
        pendientes = []
        with mock.patch.object(tr, '_invalidar_al_confirmar', side_effect=pendientes.append):
            self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
            tr.contexto_tema(Peticion(Usuario(OWNER)))
            tr.guardar_tema(Peticion(Usuario(OWNER), 'POST'), '#15803d', '#86efac')
            self.assertIn(plantilla.huella('#1d4ed8', '#93c5fd'), tr.contexto_tema(Peticion(Usuario(OWNER)))['tema_css_url'])
        self.assertEqual(pendientes, [OWNER])
        tr.invalidar(pendientes[0])
        self.assertIn(plantilla.huella('#15803d', '#86efac'), tr.contexto_tema(Peticion(Usuario(OWNER)))['tema_css_url'])


class _PerfilFalso:
    """Doble de `crm.models.PerfilNegocioIA` con lo que usa el guardado."""
    filas = {}
    guardados = []

    def __init__(self, usuario_id=None, tema=None):
        self.usuario_id = usuario_id
        self.tema = tema

    def save(self, *args, **kwargs):
        copia = dict(self.tema) if isinstance(self.tema, dict) else self.tema
        _PerfilFalso.guardados.append((self.usuario_id, copia, kwargs.get('update_fields')))
        _PerfilFalso.filas[self.usuario_id] = self


class _ListaFalsa(list):
    def first(self):
        return self[0] if self else None


class _ConsultaFalsa:
    def __init__(self, usuario_id):
        self.usuario_id = usuario_id

    def first(self):
        return _PerfilFalso.filas.get(self.usuario_id)

    def values_list(self, campo, flat=False):
        fila = _PerfilFalso.filas.get(self.usuario_id)
        return _ListaFalsa([getattr(fila, campo)] if fila else [])


class _ManagerFalso:
    def filter(self, usuario_id):
        return _ConsultaFalsa(usuario_id)

    def get_or_create(self, usuario_id):
        if usuario_id in _PerfilFalso.filas:
            return _PerfilFalso.filas[usuario_id], False
        perfil = _PerfilFalso(usuario_id, {})
        perfil.save()
        return perfil, True


_PerfilFalso.objects = _ManagerFalso()


class ColoresDeValorTest(unittest.TestCase):
    def test_vacio_es_sin_tema(self):
        for valor in (None, {}, '', []):
            self.assertIsNone(tr._colores_de_valor(valor), repr(valor))

    def test_valido_se_normaliza(self):
        valor = {'primario': '#1D4ED8', 'secundario': '#0f766e', 'paleta': 'oceano'}
        self.assertEqual(tr._colores_de_valor(valor), ('#1d4ed8', '#0f766e'))

    def test_invalido_se_ignora(self):
        for valor in ({'primario': 'red;}body{x:y', 'secundario': '#0f766e'}, {'primario': '#1d4ed8'},
                      {'primario': '#1d4ed8', 'secundario': None}, ['#1d4ed8', '#0f766e'], '#1d4ed8'):
            self.assertIsNone(tr._colores_de_valor(valor), repr(valor))


class GuardadoEnPerfilTest(unittest.TestCase):
    """`PerfilNegocioIA.tema`: {"primario", "secundario", "paleta"}; None y {} = sin tema."""

    def setUp(self):
        _PerfilFalso.filas = {}
        _PerfilFalso.guardados = []
        modulo = types.ModuleType('crm.models')
        modulo.PerfilNegocioIA = _PerfilFalso
        parche = mock.patch.dict(sys.modules, {'crm.models': modulo})
        parche.start()
        self.addCleanup(parche.stop)

    def test_none_vacio_o_sin_perfil_son_sin_tema(self):
        for valor in (None, {}):
            _PerfilFalso.filas = {OWNER: _PerfilFalso(OWNER, valor)}
            self.assertIsNone(tr._leer_guardado(OWNER), repr(valor))
        _PerfilFalso.filas = {}
        self.assertIsNone(tr._leer_guardado(OWNER))

    def test_lee_y_normaliza(self):
        _PerfilFalso.filas = {OWNER: _PerfilFalso(OWNER, {'primario': '#1D4ED8', 'secundario': '#0f766e', 'paleta': 'oceano'})}
        self.assertEqual(tr._leer_guardado(OWNER), ('#1d4ed8', '#0f766e'))

    def test_valor_invalido_se_ignora_y_se_registra(self):
        for valor in ({'primario': 'red;}', 'secundario': '#0f766e'}, {'primario': '#1d4ed8'}, ['#1d4ed8'], 'x'):
            _PerfilFalso.filas = {OWNER: _PerfilFalso(OWNER, valor)}
            with self.assertLogs(tr.logger, level='WARNING'):
                self.assertIsNone(tr._leer_guardado(OWNER), repr(valor))

    def test_escribe_solo_el_campo_tema_del_perfil_existente(self):
        _PerfilFalso.filas = {OWNER: _PerfilFalso(OWNER, None)}
        tr._escribir_guardado(OWNER, '#1D4ED8', '#0f766e', None)
        self.assertEqual(_PerfilFalso.guardados, [
            (OWNER, {'primario': '#1d4ed8', 'secundario': '#0f766e', 'paleta': 'oceano'}, ['tema'])])

    def test_paleta_vacia_si_los_colores_no_son_de_una_sugerida(self):
        _PerfilFalso.filas = {OWNER: _PerfilFalso(OWNER, {})}
        tr._escribir_guardado(OWNER, '#123456', '#0f766e', None)
        self.assertEqual(_PerfilFalso.guardados[0][1]['paleta'], '')

    def test_crea_el_perfil_si_el_dueno_no_tiene(self):
        tr._escribir_guardado(OWNER, '#1d4ed8', '#0f766e', None)
        self.assertEqual(_PerfilFalso.guardados, [
            (OWNER, {}, None),
            (OWNER, {'primario': '#1d4ed8', 'secundario': '#0f766e', 'paleta': 'oceano'}, ['tema']),
        ])
        self.assertEqual(tr._leer_guardado(OWNER), ('#1d4ed8', '#0f766e'))

    def test_escribir_vuelve_a_validar(self):
        for primario, secundario in (('#fff', '#0f766e'), ('#1d4ed8', 'red;}'), (None, None)):
            with self.assertRaises(ValueError):
                tr._escribir_guardado(OWNER, primario, secundario, None)
        self.assertEqual(_PerfilFalso.guardados, [])

    def test_borrar_deja_vacio_y_no_guarda_si_no_hay_nada(self):
        _PerfilFalso.filas = {
            OWNER: _PerfilFalso(OWNER, {'primario': '#1d4ed8', 'secundario': '#0f766e', 'paleta': 'oceano'}),
            MIEMBRO: _PerfilFalso(MIEMBRO, None),
        }
        tr._borrar_guardado(OWNER, None)
        tr._borrar_guardado(MIEMBRO, None)
        tr._borrar_guardado(NUEVO, None)
        self.assertEqual(_PerfilFalso.guardados, [(OWNER, {}, ['tema'])])
        self.assertIsNone(tr._leer_guardado(OWNER))


class CacheVersionadaTest(EscenarioTest):
    def test_version_estable_hasta_invalidar(self):
        primera = tr._version(OWNER)
        self.assertEqual(tr._version(OWNER), primera)
        tr.invalidar(OWNER)
        self.assertNotEqual(tr._version(OWNER), primera)

    def test_lectura_lenta_con_el_valor_viejo_no_queda_fijada(self):
        self.guardado[OWNER] = ('#1d4ed8', '#0f766e')
        clave_vieja = tr._clave_tema(OWNER, tr._version(OWNER))
        self.guardado[OWNER] = ('#15803d', '#57534e')
        tr.invalidar(OWNER)
        self.cache.set(clave_vieja, ['#1d4ed8', '#0f766e'], tr.TTL_TEMA)
        self.assertEqual(tr.colores_guardados(OWNER), ('#15803d', '#57534e'))

    def test_invalidar_un_dueno_no_toca_a_otro(self):
        self.guardado[OTRO_DUENO] = ('#be185d', '#6d28d9')
        tr.colores_guardados(OTRO_DUENO)
        tr.invalidar(OWNER)
        tr.colores_guardados(OTRO_DUENO)
        self.assertEqual(self.lecturas, [OTRO_DUENO])


class PantallaTest(EscenarioTest):
    def test_dueno_sin_tema_ve_la_plantilla_y_puede_editar(self):
        datos = tr.datos_pantalla(Usuario(OWNER))
        self.assertTrue(datos['puede_editar'])
        self.assertFalse(datos['propio'])
        self.assertFalse(datos['hereda_plataforma'])
        self.assertEqual((datos['primario'], datos['secundario']), ('#00cdff', '#95a0c5'))
        self.assertTrue(datos['json']['es_defecto'])
        self.assertEqual((datos['ajustes'], datos['contrastes']), ([], {}))
        self.assertEqual(datos['muestra_url'], '/crm/tema/muestra/?p=00cdff&s=95a0c5')
        self.assertEqual(datos['paletas'], plantilla.PALETAS)

    def test_miembro_ve_los_colores_del_dueno_sin_poder_editar(self):
        self.guardado[OWNER] = ('#f59e0b', '#9d174d')
        datos = tr.datos_pantalla(Usuario(MIEMBRO))
        self.assertFalse(datos['puede_editar'])
        self.assertTrue(datos['propio'])
        self.assertEqual(datos['primario'], '#f59e0b')
        self.assertEqual(len(datos['ajustes']), 2)
        self.assertEqual(set(datos['contrastes']), {'boton', 'enlace', 'secundario'})

    def test_la_pantalla_lee_la_base_sin_cache(self):
        self.guardado[OWNER] = ('#1d4ed8', '#0f766e')
        url_cacheada = tr.contexto_tema(Peticion(Usuario(OWNER)))['tema_css_url']
        self.guardado[OWNER] = ('#15803d', '#57534e')
        self.assertEqual(tr.contexto_tema(Peticion(Usuario(OWNER)))['tema_css_url'], url_cacheada)
        datos = tr.datos_pantalla(Usuario(OWNER))
        self.assertEqual((datos['primario'], datos['secundario']), ('#15803d', '#57534e'))

    def test_si_falla_devuelve_none(self):
        with mock.patch.object(tr, '_tiene_sesiones_propias', side_effect=RuntimeError('BD caída')):
            with self.assertLogs(tr.logger, level='ERROR'):
                self.assertIsNone(tr.datos_pantalla(Usuario(OWNER)))

    def test_respuesta_derivada(self):
        r = tr.respuesta_derivada('#F59E0B', '#5d6480')
        self.assertTrue(r['result'])
        self.assertEqual(set(r), {'result', 'ajustes', 'contrastes', 'es_defecto', 'muestra_url'})
        self.assertEqual(len(r['ajustes']), 2)
        self.assertIn('#f59e0b', r['ajustes'][0])
        self.assertRegex(r['contrastes']['boton'], r'^\d+,\d{2}:1$')
        self.assertEqual(r['muestra_url'], '/crm/tema/muestra/?p=f59e0b&s=5d6480')
        self.assertFalse(r['es_defecto'])
        with self.assertRaises(ValueError):
            tr.respuesta_derivada('#00cdff', 'azul')


class PrecedenciaTest(EscenarioTest):
    """Organización si su dueño eligió; si no, plataforma; si no, la plantilla sin hoja."""

    def url(self, usuario):
        return tr.contexto_tema(Peticion(usuario)).get('tema_css_url')

    def test_sin_nada_no_hay_hoja_para_nadie(self):
        for usuario in (Usuario(OWNER), Usuario(MIEMBRO), Usuario(NUEVO), ANONIMO):
            self.assertIsNone(self.url(usuario))

    def test_la_plataforma_llega_a_todos_los_que_no_eligieron(self):
        self.plataforma = ('#be185d', '#6d28d9')
        esperado = tr.url_hoja('#be185d', '#6d28d9')
        for usuario in (Usuario(OWNER), Usuario(MIEMBRO), Usuario(NUEVO), ANONIMO):
            self.assertEqual(self.url(usuario), esperado)

    def test_la_organizacion_gana_a_la_plataforma_solo_en_su_equipo(self):
        self.plataforma = ('#be185d', '#6d28d9')
        self.guardado[OWNER] = ('#1d4ed8', '#0f766e')
        self.assertEqual(self.url(Usuario(MIEMBRO)), tr.url_hoja('#1d4ed8', '#0f766e'))
        self.assertEqual(self.url(Usuario(OTRO_DUENO)), tr.url_hoja('#be185d', '#6d28d9'))
        self.assertEqual(self.url(ANONIMO), tr.url_hoja('#be185d', '#6d28d9'))

    def test_organizacion_con_la_paleta_original_ve_la_plantilla_aunque_la_plataforma_cambie(self):
        self.plataforma = ('#be185d', '#6d28d9')
        tema = tr.guardar_tema(Peticion(Usuario(OWNER), 'POST'), '#00cdff', '#95a0c5')
        self.assertFalse(tema['es_base'])
        self.assertEqual(self.escrituras, [(OWNER, '#00cdff', '#95a0c5')])
        self.assertIsNone(self.url(Usuario(MIEMBRO)))
        self.assertIsNotNone(self.url(Usuario(OTRO_DUENO)))

    def test_guardar_los_colores_de_la_plataforma_es_restablecer(self):
        self.plataforma = ('#be185d', '#6d28d9')
        self.guardado[OWNER] = ('#1d4ed8', '#0f766e')
        tema = tr.guardar_tema(Peticion(Usuario(OWNER), 'POST'), '#BE185D', '#6d28d9')
        self.assertTrue(tema['es_base'])
        self.assertEqual((self.escrituras, self.borrados), ([], [OWNER]))

    def test_plataforma_con_los_colores_de_la_plantilla_no_carga_hoja(self):
        self.plataforma = ('#00cdff', '#95a0c5')
        self.assertIsNone(self.url(Usuario(OWNER)))
        self.assertIsNone(tr.tema_de_usuario(ANONIMO))

    def test_guardar_plataforma_valida_escribe_o_borra_e_invalida(self):
        self.assertIsNone(self.url(Usuario(OWNER)))
        tema = tr.guardar_plataforma(Peticion(Usuario(ADMIN, is_superuser=True), 'POST'), '#BE185D', '#6d28d9')
        self.assertFalse(tema['es_defecto'])
        self.assertEqual(self.url(Usuario(OWNER)), tr.url_hoja('#be185d', '#6d28d9'))
        tema = tr.guardar_plataforma(Peticion(Usuario(ADMIN, is_superuser=True), 'POST'), '#00CDFF', '#95a0c5')
        self.assertTrue(tema['es_defecto'])
        self.assertEqual(self.escrituras_plataforma, [('#be185d', '#6d28d9'), None])
        self.assertIsNone(self.url(Usuario(OWNER)))
        for primario, secundario in (('#fff', '#000000'), ('#be185d', 'red;}body{x:y'), ('', '')):
            with self.assertRaises(ValueError):
                tr.guardar_plataforma(Peticion(Usuario(ADMIN, is_superuser=True), 'POST'), primario, secundario)
        self.assertEqual(len(self.escrituras_plataforma), 2)

    def test_la_plataforma_queda_en_cache_hasta_invalidar(self):
        self.plataforma = ('#be185d', '#6d28d9')
        for usuario in (Usuario(OWNER), Usuario(MIEMBRO), ANONIMO):
            self.url(usuario)
        self.assertEqual(self.lecturas_plataforma, 1)
        self.plataforma = ('#15803d', '#57534e')
        self.assertEqual(self.url(ANONIMO), tr.url_hoja('#be185d', '#6d28d9'))
        tr.invalidar(tr.PLATAFORMA)
        self.assertEqual(self.url(ANONIMO), tr.url_hoja('#15803d', '#57534e'))

    def test_sin_cache_lee_la_base(self):
        self.plataforma = ('#be185d', '#6d28d9')
        self.url(Usuario(OWNER))
        self.plataforma = ('#15803d', '#57534e')
        self.assertEqual(tr.colores_efectivos_sin_cache(Usuario(OWNER)), ('#15803d', '#57534e'))
        self.guardado[OWNER] = ('#1d4ed8', '#0f766e')
        self.assertEqual(tr.colores_efectivos_sin_cache(Usuario(MIEMBRO)), ('#1d4ed8', '#0f766e'))
        self.assertEqual(tr.colores_efectivos_sin_cache(ANONIMO), ('#15803d', '#57534e'))

    def test_pantalla_de_la_organizacion_hereda_la_plataforma(self):
        self.plataforma = ('#be185d', '#6d28d9')
        datos = tr.datos_pantalla(Usuario(OWNER))
        self.assertEqual((datos['primario'], datos['secundario'], datos['propio'], datos['hereda_plataforma']),
                         ('#be185d', '#6d28d9', False, True))

    def test_datos_de_la_pestana_de_la_plataforma(self):
        datos = tr.datos_plataforma()
        self.assertEqual((datos['primario'], datos['secundario'], datos['propio'], datos['es_defecto']),
                         ('#00cdff', '#95a0c5', False, True))
        self.plataforma = ('#f59e0b', '#9d174d')
        datos = tr.datos_plataforma()
        self.assertEqual((datos['primario'], datos['propio']), ('#f59e0b', True))
        self.assertEqual(len(datos['ajustes']), 2)
        self.assertEqual(datos['muestra_url'], '/crm/tema/muestra/?p=f59e0b&s=9d174d')

    def test_datos_de_la_plataforma_no_rompen_si_falla_la_base(self):
        with mock.patch.object(tr, '_leer_plataforma', side_effect=RuntimeError('BD caída')):
            with self.assertLogs(tr.logger, level='ERROR'):
                datos = tr.datos_plataforma()
        self.assertTrue(datos['es_defecto'])


class _ParametroFalso:
    """Doble de `seguridad.models.ParametroSistema` con lo que usa el guardado de la plataforma."""
    filas = {}
    guardados = []

    def __init__(self, clave=None, grupo='general', tipo='texto', etiqueta='', descripcion='', valor=None,
                 editable=True, status=True):
        self.clave, self.grupo, self.tipo, self.etiqueta = clave, grupo, tipo, etiqueta
        self.descripcion, self.valor, self.editable, self.status = descripcion, valor, editable, status

    def save(self, *args, **kwargs):
        _ParametroFalso.guardados.append((self.clave, self.valor, self.editable, self.status, self.grupo,
                                          'request' in kwargs))
        _ParametroFalso.filas[self.clave] = self


class _ConsultaParametro:
    def __init__(self, filtros):
        self.filtros = filtros

    def _fila(self):
        fila = _ParametroFalso.filas.get(self.filtros.get('clave'))
        if fila is None or ('status' in self.filtros and fila.status != self.filtros['status']):
            return None
        return fila

    def select_for_update(self):
        return self

    def filter(self, **filtros):
        return _ConsultaParametro(dict(self.filtros, **filtros))

    def first(self):
        return self._fila()

    def values_list(self, campo, flat=False):
        fila = self._fila()
        return _ListaFalsa([getattr(fila, campo)] if fila else [])


_ParametroFalso.objects = _ConsultaParametro({})


class PlataformaGuardadoTest(unittest.TestCase):
    """Fila `colores_plataforma` de `ParametroSistema`: JSON validado, `editable=False`, grupo general."""

    def setUp(self):
        _ParametroFalso.filas = {}
        _ParametroFalso.guardados = []
        modulo = types.ModuleType('seguridad.models')
        modulo.ParametroSistema = _ParametroFalso
        parche = mock.patch.dict(sys.modules, {'seguridad.models': modulo})
        parche.start()
        self.addCleanup(parche.stop)

    def fila(self, valor, status=True):
        _ParametroFalso.filas = {tr.CLAVE_PLATAFORMA: _ParametroFalso(tr.CLAVE_PLATAFORMA, valor=valor, status=status)}

    def test_sin_fila_vacia_o_inactiva_no_hay_colores(self):
        self.assertIsNone(tr._leer_plataforma())
        for valor in (None, ''):
            self.fila(valor)
            self.assertIsNone(tr._leer_plataforma())
        self.fila(json.dumps({'primario': '#be185d', 'secundario': '#6d28d9'}), status=False)
        self.assertIsNone(tr._leer_plataforma())

    def test_lee_y_normaliza(self):
        self.fila(json.dumps({'primario': '#BE185D', 'secundario': '#6d28d9'}))
        self.assertEqual(tr._leer_plataforma(), ('#be185d', '#6d28d9'))

    def test_valor_invalido_se_ignora_y_se_registra(self):
        for valor in ('no es json', json.dumps(['#be185d', '#6d28d9']), json.dumps({'primario': 'red;}', 'secundario': '#6d28d9'}),
                      json.dumps({'primario': '#be185d'})):
            self.fila(valor)
            with self.assertLogs(tr.logger, level='WARNING'):
                self.assertIsNone(tr._leer_plataforma(), valor)

    def test_primer_guardado_crea_la_fila_no_editable(self):
        tr._escribir_plataforma('#BE185D', '#6d28d9', object())
        fila = _ParametroFalso.filas[tr.CLAVE_PLATAFORMA]
        self.assertEqual(json.loads(fila.valor), {'primario': '#be185d', 'secundario': '#6d28d9'})
        self.assertEqual((fila.grupo, fila.tipo, fila.editable, fila.status), ('general', 'texto', False, True))
        self.assertEqual(fila.etiqueta, tr.ETIQUETA_PLATAFORMA)
        self.assertTrue(_ParametroFalso.guardados[-1][-1])
        self.assertEqual(tr._leer_plataforma(), ('#be185d', '#6d28d9'))

    def test_guardar_actualiza_y_reactiva_la_fila(self):
        self.fila('', status=False)
        tr._escribir_plataforma('#15803d', '#57534e', None)
        self.assertEqual(len(_ParametroFalso.filas), 1)
        self.assertEqual(tr._leer_plataforma(), ('#15803d', '#57534e'))

    def test_escribir_vuelve_a_validar(self):
        for primario, secundario in (('#fff', '#000000'), ('#be185d', 'red;}'), (None, None)):
            with self.assertRaises(ValueError):
                tr._escribir_plataforma(primario, secundario, None)
        self.assertEqual(_ParametroFalso.guardados, [])

    def test_borrar_deja_el_valor_vacio_y_no_guarda_si_no_hay_nada(self):
        tr._borrar_plataforma(None)
        self.assertEqual(_ParametroFalso.guardados, [])
        self.fila(json.dumps({'primario': '#be185d', 'secundario': '#6d28d9'}))
        tr._borrar_plataforma(None)
        self.assertEqual(_ParametroFalso.guardados[-1][:2], (tr.CLAVE_PLATAFORMA, ''))
        self.assertIsNone(tr._leer_plataforma())


try:
    import django
except ImportError:
    django = None


@unittest.skipIf(django is None, 'Django no está instalado en este Python')
class TransaccionYCacheCompartidaTest(unittest.TestCase):
    def test_invalida_al_confirmar_y_no_rompe_si_la_cache_falla(self):
        with mock.patch('django.db.transaction.on_commit') as on_commit:
            tr._invalidar_al_confirmar(OWNER)
        on_commit.assert_called_once()
        self.assertIs(on_commit.call_args.kwargs.get('robust'), True)

    def test_la_cache_es_la_compartida_entre_procesos(self):
        from whatsapp import estado_compartido
        self.assertIs(tr._cache(), estado_compartido)


@unittest.skipIf(django is None, 'Django no está instalado en este Python')
class VistaHojaTest(EscenarioTest):
    """Configura un Django mínimo en memoria: nunca carga fastchatdj/settings.py."""

    @classmethod
    def setUpClass(cls):
        from django.conf import settings
        if not settings.configured:
            settings.configure(DEFAULT_CHARSET='utf-8', USE_TZ=True)
        django.setup()
        from crm import view_tema_organizacion
        cls.vista = view_tema_organizacion

    def _pedir(self, usuario, huella, method='GET'):
        from django.test import RequestFactory
        peticion = getattr(RequestFactory(), method.lower())('/crm/tema/{}.css'.format(huella))
        peticion.user = usuario
        with mock.patch.object(self.vista, 'tema_de_usuario', side_effect=tr.tema_de_usuario):
            return self.vista.tema_css_view(peticion, huella)

    def test_hoja_con_huella_vigente_se_cachea_un_anio_en_privado(self):
        self.guardado[OWNER] = ('#7e22ce', '#ffff00')
        huella = plantilla.huella('#7e22ce', '#ffff00')
        respuesta = self._pedir(Usuario(MIEMBRO), huella)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'text/css; charset=utf-8')
        self.assertEqual(respuesta['Cache-Control'], 'private, max-age=31536000, immutable')
        self.assertEqual(respuesta['X-Content-Type-Options'], 'nosniff')
        css = respuesta.content.decode()
        self.assertEqual(css, plantilla.css(plantilla.derivar('#7e22ce', '#ffff00')))
        self.assertTrue(css.startswith(':root{--bs-primary:#7e22ce;'))

    def test_huella_vieja_responde_el_tema_vigente_sin_cache(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        respuesta = self._pedir(Usuario(OWNER), plantilla.huella('#7e22ce', '#ffff00'))
        self.assertEqual(respuesta['Cache-Control'], 'private, no-store')
        self.assertIn('--bs-primary:#1d4ed8;', respuesta.content.decode())

    def test_el_tema_sale_del_usuario_y_no_de_la_url(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        respuesta = self._pedir(Usuario(OTRO_DUENO), plantilla.huella('#1d4ed8', '#93c5fd'))
        self.assertEqual(respuesta.content, b'')
        self.assertEqual(respuesta['Cache-Control'], 'private, no-store')

    def test_anonimo_recibe_la_hoja_de_la_plataforma_y_nunca_la_de_una_organizacion(self):
        self.guardado[OWNER] = ('#1d4ed8', '#93c5fd')
        respuesta = self._pedir(ANONIMO, plantilla.huella('#1d4ed8', '#93c5fd'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.content, b'')
        self.plataforma = ('#be185d', '#6d28d9')
        tr.invalidar(tr.PLATAFORMA)
        respuesta = self._pedir(ANONIMO, plantilla.huella('#be185d', '#6d28d9'))
        self.assertTrue(respuesta.content.decode().startswith(':root{--bs-primary:#be185d;'))
        self.assertEqual(respuesta['Cache-Control'], 'private, max-age=31536000, immutable')

    def test_dato_guardado_invalido_da_hoja_vacia_y_no_un_error(self):
        self.guardado[OWNER] = ('red;}body{x:y', '#0f766e')
        with self.assertLogs(self.vista.logger, level='ERROR'):
            respuesta = self._pedir(Usuario(OWNER), 'abc')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.content, b'')

    def test_solo_get(self):
        respuesta = self._pedir(Usuario(OWNER), 'abc', method='POST')
        self.assertEqual(respuesta.status_code, 405)


@unittest.skipIf(django is None, 'Django no está instalado en este Python')
class VistaMuestraTest(unittest.TestCase):
    """La muestra de la vista previa: colores de la URL validados, sin guardar nada."""

    @classmethod
    def setUpClass(cls):
        from django.conf import settings
        if not settings.configured:
            settings.configure(DEFAULT_CHARSET='utf-8', USE_TZ=True)
        django.setup()
        from crm import view_tema_organizacion
        cls.vista = view_tema_organizacion

    def pedir(self, vista, consulta, usuario=None):
        from django.test import RequestFactory
        peticion = RequestFactory().get('/crm/tema/muestra/', consulta)
        peticion.user = usuario or Usuario(OWNER)
        contextos = []

        def pintar(plantilla_html, contexto):
            contextos.append((plantilla_html, contexto))
            return 'muestra'

        with mock.patch.object(self.vista, 'render_to_string', side_effect=pintar):
            respuesta = getattr(self.vista, vista)(peticion)
        return respuesta, contextos

    def test_muestra_con_colores_validos_enlaza_su_hoja_y_se_puede_enmarcar(self):
        respuesta, contextos = self.pedir('tema_muestra_view', {'p': 'BE185D', 's': '6d28d9'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['X-Frame-Options'], 'SAMEORIGIN')
        self.assertEqual(contextos[0][0], 'crm/tema/muestra.html')
        self.assertEqual(contextos[0][1]['hoja_url'],
                         '/crm/tema/muestra/hoja.css?p=be185d&s=6d28d9&v={}'.format(plantilla.VERSION))

    def test_muestra_con_los_colores_de_la_plantilla_no_carga_hoja(self):
        respuesta, contextos = self.pedir('tema_muestra_view', {'p': '00cdff', 's': '95a0c5'})
        self.assertIsNone(contextos[0][1]['hoja_url'])

    def test_muestra_rechaza_lo_que_no_sea_rrggbb(self):
        for p, s in (('fff', '000000'), ('be185d;}', '6d28d9'), ('', ''), ('be185d', '6d28d9\n'), ('#be185d', '6d28d9')):
            respuesta, contextos = self.pedir('tema_muestra_view', {'p': p, 's': s})
            self.assertEqual(respuesta.status_code, 400, (p, s))
            self.assertEqual(contextos, [])

    def test_hoja_de_la_muestra(self):
        respuesta, _ = self.pedir('tema_muestra_css_view', {'p': 'be185d', 's': '6d28d9', 'v': '1'})
        self.assertEqual(respuesta.content.decode(), plantilla.css(plantilla.derivar('#be185d', '#6d28d9')))
        self.assertEqual(respuesta['Cache-Control'], 'private, max-age=31536000, immutable')
        self.assertEqual(respuesta['X-Content-Type-Options'], 'nosniff')
        respuesta, _ = self.pedir('tema_muestra_css_view', {'p': 'red;}', 's': '6d28d9'})
        self.assertEqual(respuesta.content, b'')

    def test_muestra_exige_sesion(self):
        from django.apps import apps
        from django.test import override_settings
        if not apps.is_installed('django.contrib.auth'):
            self.skipTest('Necesita la configuración completa de Django (correr_pruebas.py).')
        with override_settings(ALLOWED_HOSTS=['testserver'], ROOT_URLCONF=__name__, LOGIN_URL='/login/'):
            respuesta, contextos = self.pedir('tema_muestra_view', {'p': 'be185d', 's': '6d28d9'}, usuario=ANONIMO)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(contextos, [])


if __name__ == '__main__':
    unittest.main()
