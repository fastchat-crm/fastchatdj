"""Publicaciones que me gustan (lote A de aprendizaje de marca, `crm/funciones_referencias.py`): pegar o elegir del
historial de las cuentas de la marca, hasta 8, y la IA de texto las recibe como ejemplos. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_referencias
"""
from crm import equipos_marca as eq
from crm import funciones_referencias as referencias
from crm import marcas
from crm.test_equipos_marca import Base, setUpModule as _preparar, tearDownModule as _limpiar


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


class ReferenciasTest(Base):
    def importada(self, sesion, texto, me_gusta=0, comentarios=0, numero=1):
        from whatsapp.models import PublicacionImportada
        return PublicacionImportada.objects.create(sesion=sesion, red='instagram', publicacion_id=f'{sesion.pk}-{numero}',
                                                   texto=texto, me_gusta=me_gusta, comentarios=comentarios)

    def test_pegar_valida_y_respeta_el_tope(self):
        marca = marcas.marca_por_defecto(self.perfil)
        for red, texto, aviso in (('general', '  ', referencias.TEXTO_VACIO), ('myspace', 'Hola', referencias.TEXTO_RED),
                                  ('instagram', 'x' * (referencias.LARGO_TEXTO + 1), referencias.TEXTO_LARGO)):
            with self.assertRaisesMessage(ValueError, aviso):
                referencias.agregar(marca, red, texto)
        for n in range(referencias.MAXIMO):
            referencias.agregar(marca, 'instagram', f'Post {n}', 'buen gancho')
        with self.assertRaisesMessage(ValueError, referencias.TEXTO_LLENO):
            referencias.agregar(marca, 'instagram', 'Uno más')
        self.assertEqual([r.orden for r in referencias.de_la_marca(marca)], list(range(1, referencias.MAXIMO + 1)))

    def test_el_historial_solo_trae_cuentas_de_la_marca_y_ordena_por_interaccion(self):
        principal = marcas.marca_por_defecto(self.perfil)
        otra = marcas.crear_marca(self.perfil, 'Aurora Pastelería')
        poco = self.importada(self.sesion, 'Post con poca interacción', me_gusta=2, numero=1)
        mucho = self.importada(self.sesion, 'Post estrella', me_gusta=50, comentarios=9, numero=2)
        self.importada(self.sesion, '', me_gusta=999, numero=3)
        ajena = self.importada(self.sesion_ajena, 'Post de otro cliente', me_gusta=500, numero=4)
        self.assertEqual([c.pk for c in referencias.candidatas(principal)], [mucho.pk, poco.pk])
        self.assertEqual(list(referencias.candidatas(otra)), [])
        with self.assertRaisesMessage(ValueError, referencias.TEXTO_NO_ES_DE_LA_MARCA):
            referencias.agregar_del_historial(principal, ajena.pk)
        with self.assertRaisesMessage(ValueError, referencias.TEXTO_NO_ES_DE_LA_MARCA):
            referencias.agregar_del_historial(otra, mucho.pk)
        for valor in ('', 'abc', '1 OR 1=1', '9' * 40):
            with self.assertRaisesMessage(ValueError, referencias.TEXTO_NO_ES_DE_LA_MARCA):
                referencias.agregar_del_historial(principal, valor)
        referencia = referencias.agregar_del_historial(principal, mucho.pk, 'el que más funcionó')
        self.assertEqual((referencia.origen, referencia.red, referencia.texto), ('historial', 'instagram', 'Post estrella'))
        with self.assertRaisesMessage(ValueError, referencias.TEXTO_REPETIDA):
            referencias.agregar_del_historial(principal, mucho.pk)
        self.assertEqual([c.pk for c in referencias.candidatas(principal)], [poco.pk])
        marcas.asignar_cuentas(otra, [self.sesion.pk])
        self.assertEqual(list(referencias.candidatas(principal)), [])
        self.assertEqual([c.pk for c in referencias.candidatas(otra)], [mucho.pk, poco.pk])

    def test_quitar_solo_desde_su_marca(self):
        principal = marcas.marca_por_defecto(self.perfil)
        ajena = marcas.marca_por_defecto(self.perfil_ajeno)
        referencia = referencias.agregar(principal, 'facebook', 'Post')
        with self.assertRaisesMessage(ValueError, referencias.TEXTO_NO_ENCONTRADA):
            referencias.quitar(ajena, referencia.pk)
        referencias.quitar(principal, referencia.pk)
        self.assertEqual(list(referencias.de_la_marca(principal)), [])

    def test_la_ia_de_texto_recibe_las_referencias_y_la_de_imagen_no(self):
        from crm import equipos_marca_motor as motor
        principal = marcas.marca_por_defecto(self.perfil)
        referencias.agregar(principal, 'instagram', '¿Ya probaste nuestro café de altura? ' + 'x' * 900)
        referencias.agregar(principal, 'linkedin', 'Segundo ejemplo')
        datos = motor.datos_de_marca(self.perfil, None)
        self.assertEqual([r['red'] for r in datos.referencias], ['Instagram', 'LinkedIn'])
        self.assertEqual(len(datos.referencias[0]['texto']), referencias.LARGO_EJEMPLO)
        especialistas = {e['rol']: e for e in eq.especialistas_de(self.base, None)}
        _sistema, usuario = motor.armar_mensaje(especialistas['redactor'], self.base, datos, 'Un post de café')
        self.assertIn('Publicación de referencia 1 (Instagram)', usuario)
        self.assertIn('no copies sus frases', usuario)
        _sistema, usuario = motor.armar_mensaje(especialistas['director_arte'], self.base, datos, 'Una imagen')
        self.assertNotIn('Publicación de referencia', usuario)

    def test_la_pantalla_agrega_elige_y_quita(self):
        import json
        from django.contrib.auth.models import Group
        from django.test import Client
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Referencias')
        rol, _ = GroupModulo.objects.get_or_create(group=grupo)
        rol.modulos.add(Modulo.objects.create(url='/crm/perfil_empresa/', nombre='Mi marca'))
        for usuario in (self.dueno, self.asesor):
            usuario.groups.add(grupo)
        principal = marcas.marca_por_defecto(self.perfil)
        estrella = self.importada(self.sesion, 'Post estrella', me_gusta=50)
        dueno, asesor = Client(), Client()
        dueno.force_login(self.dueno)
        asesor.force_login(self.asesor)
        html = dueno.get('/crm/perfil_empresa/').content.decode()
        self.assertIn('href="#mm-referencias"', html)
        self.assertIn('Post estrella', html)
        self.assertIn('0 de 8', html)
        url = f'/crm/perfil_empresa/?marca={principal.pk}'
        respuesta = json.loads(dueno.post(url, {'action': 'agregar_referencia', 'red': 'facebook', 'texto': 'Mi post favorito'}).content)
        self.assertFalse(respuesta[0]['error'])
        respuesta = json.loads(dueno.post(url, {'action': 'importar_referencia', 'importada': estrella.pk}).content)
        self.assertFalse(respuesta[0]['error'])
        self.assertEqual([r.texto for r in referencias.de_la_marca(principal)], ['Mi post favorito', 'Post estrella'])
        respuesta = json.loads(asesor.post(url, {'action': 'agregar_referencia', 'texto': 'Intruso'}).content)
        self.assertTrue(respuesta[0]['error'])
        primera = referencias.de_la_marca(principal).first()
        respuesta = json.loads(dueno.post(url, {'action': 'quitar_referencia', 'id': primera.pk}).content)
        self.assertFalse(respuesta[0]['error'])
        self.assertEqual(referencias.de_la_marca(principal).count(), 1)
