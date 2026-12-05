from django.apps import AppConfig


class CrmConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'crm'

    def ready(self):
        from . import funciones_chatbot  # noqa: F401
        from . import funciones_agenda  # noqa: F401
        from . import funciones_cliente  # noqa: F401
        from .borrador_flujo import conectar_senales
        conectar_senales()
        from .constructor.puntaje import conectar_senales as conectar_senales_puntaje
        conectar_senales_puntaje()
