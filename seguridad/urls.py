from django.urls import path, re_path

from .cambiar_sesion_view import cambiarSesionView, regresarSesionView
from .view_arbol_modulogrupo import arbol_modulo_grupo
from .view_bodega_videos import bodega_videos_view
from .view_auditoria import auditoria
from .view_configuracion import configuracion
from .view_configuracion_terminos import confiTerminos
from .view_conexiones import conexiones_view
from .view_resumen_plataforma import resumen_plataforma_view
from .view_credencial_meta import credencial_meta
from .view_databasebackup import databaseBackupView
from .view_empresa import empresaView
from .view_grupo import grupo
from .view_grupourls import grupoUrlsView
from .view_modulo import modulo
from .view_modulogrupo import modulo_grupo
from .view_modulos_sistema import modulossistemaView
from .view_perfil_activo import cambiarPerfilActivoView
from .docs.documentacion import documentacionView
from .view_mailing import mailingView
from .view_webpush_broadcast import webpush_broadcast

seguridad_urls = (
    {
        "nombre": "Administración del Sitio",
        "url": 'configuracion/',
        "vista": configuracion,
    },
    {
        "nombre": "Conexiones de la plataforma",
        "url": 'conexiones/',
        "vista": conexiones_view,
    },
    {
        "nombre": "Bodega de videos",
        "url": 'bodega-videos/',
        "vista": bodega_videos_view,
    },
    {
        "nombre": "Resumen de la plataforma",
        "url": 'resumen-plataforma/',
        "vista": resumen_plataforma_view,
    },
    {
        "nombre": "Terminos y Condiciones",
        "url": 'terminosycondiciones/',
        "vista": confiTerminos,
    },
    {
        "nombre": "Roles de Usuario",
        "url": 'grupo/',
        "vista": grupo,
    },
    {
        "nombre": "Administrar Sidebar",
        "url": 'modulogrupo/',
        "vista": modulo_grupo,
    },
    {
        "nombre": "Árbol de Urls",
        "url": 'arbol-de-url/',
        "vista": modulo,
    },
    {
        "nombre": "Árbol de Grupos",
        "url": 'arbol-de-grupos-url/',
        "vista": arbol_modulo_grupo
    },
    {
        "nombre": "Auditoría",
        "url": 'auditoria/',
        "vista": auditoria,
    },
    {
        "nombre": "Mantenimiento Urls",
        "url": 'modulo/urls/',
        "vista": modulossistemaView,
    },
    {
        "nombre": "Empresas",
        "url": 'empresas/',
        "vista": empresaView,
    },
    {
        "nombre": "Database Backup",
        "url": 'databasebackup/',
        "vista": databaseBackupView,
    },
    {
        "nombre": "Documentación",
        "url": 'documentacion/',
        "vista": documentacionView,
    },
    {
        "nombre": "Email Administration",
        "url": 'administracion-mails/',
        "vista": mailingView,
    },
    {
        "nombre": "Push broadcast",
        "url": 'webpush-broadcast/',
        "vista": webpush_broadcast,
    },
)

urlpatterns = [
    path('grupo/urls/<int:pk>/<slug:slug_name>/', grupoUrlsView),
    path('cambiar-sesion/', cambiarSesionView),
    path('regresar-sesion/', regresarSesionView),
    path('perfil-activo/', cambiarPerfilActivoView),
]

for u in seguridad_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))

# URLs por red de antes: solo redirigen a la pantalla unificada. Van fuera de `seguridad_urls` para que el
# detector de Módulos del sistema no las ofrezca como nuevas; los enlaces viejos siguen funcionando.
redirecciones_viejas = (
    ('credencial-meta/', credencial_meta),
)
for url_vieja, vista in redirecciones_viejas:
    urlpatterns.append(re_path(r'^{}$'.format(url_vieja), vista))
