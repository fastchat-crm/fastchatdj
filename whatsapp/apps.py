from django.apps import AppConfig


class WhatsappConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'whatsapp'

    def ready(self):
        from . import signals  # noqa: F401
        from .cuentas_oauth import instalar_filtro_sin_secretos
        instalar_filtro_sin_secretos()
