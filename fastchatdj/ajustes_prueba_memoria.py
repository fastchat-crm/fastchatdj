"""Ajustes para correr pruebas con base y estado en memoria: nunca tocan la base ni el Redis de producción.

SQLite en memoria (las pruebas que la usan aplican todas las migraciones al empezar), caché local, sesiones en la
base de prueba y ningún Redis: `whatsapp/estado_compartido.py` va siempre a la caché local
(`ESTADO_COMPARTIDO_SOLO_LOCAL`) y la capa de canales, `REDIS_HOST` y `REDIS_PORT` apuntan a un puerto cerrado
(127.0.0.1:1) por si algún cliente de Redis se crea igual. Lo comprueba `core/test_pruebas_sin_redis.py`. Uso, desde la
raíz del proyecto:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_cuentas_oauth youtube.tests linkedin.tests

Ver .ai/docs/linkedin_youtube.md § Pruebas.
"""
from fastchatdj.settings import *  # noqa: F401,F403

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
DATABASE_ROUTERS = []
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'pruebas-memoria'}}
CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer',
                              'CONFIG': {'hosts': [('127.0.0.1', 1)]}}}
REDIS_HOST = '127.0.0.1'
REDIS_PORT = 1
ESTADO_COMPARTIDO_SOLO_LOCAL = True
SESSION_ENGINE = 'django.contrib.sessions.backends.db'
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0
ALLOWED_HOSTS = ['testserver', '127.0.0.1', 'localhost']
SECRET_KEY = 'clave-solo-pruebas-no-secreta-fastchatdj-0000'
LOGGING_CONFIG = None
