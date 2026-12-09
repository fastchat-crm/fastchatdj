from django.apps import AppConfig
from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import post_save


class SeguridadConfig(AppConfig):
    name = 'seguridad'
    verbose_name = "Seguridad"

    def ready(self):
        from django.contrib.auth.models import Group
        from seguridad.signals import create_authgroup, todas_las_cuentas_al_iniciar_sesion
        post_save.connect(create_authgroup, sender=Group)
        user_logged_in.connect(todas_las_cuentas_al_iniciar_sesion, dispatch_uid='seguridad.todas_las_cuentas_al_iniciar_sesion')
