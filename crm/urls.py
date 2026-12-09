from django.urls import path, re_path

from . import api_captura_local
from .view_actividad_economica import actividadEconomicaView
from .view_agente_wizard import agente_wizard_view
from .view_chat_agente import chat_agente_view
from .view_constructor import constructor_view
from .view_cliente import clienteView
from .view_endpoint_api import endpoint_api_view
from .view_equipos_marca import equipo_view as equipo_marca_view, listado_view as equipos_marca_view
from .view_fichas_tecnicas import fichas_view as fichas_tecnicas_view
from .view_industria import industriaView
from .view_mi_equipo_marca import mi_equipo_view
from .view_mientrenamiento import entrenamiento_ia_view
from .view_departamento_chatbot import departamentoChatbotsView
from .view_perfilempresa import perfil_empresa
from .view_prueba_chatbot import probar_chatbot_view
from .view_rag import ragColeccionView
from .view_centro_ia import centro_ia_view
from .view_centro_ia_ver_clave import ver_clave_view
from .view_tema_organizacion import tema_css_view, tema_muestra_view, tema_muestra_css_view
from whatsapp.view_pipeline import pipelineView
from whatsapp.rutas_viejas import a_la_ruta_nueva

crm_urls = (
    {
        "nombre": "Centro de IA",
        "url": 'centro-ia/',
        "vista": centro_ia_view,
    },
    # Configurar IA (2026-11-27): la misma vista con solo las pestañas de cada sección (`view_centro_ia.SECCIONES`).
    {
        "nombre": "Claves y proveedores",
        "url": 'centro-ia/claves/',
        "vista": centro_ia_view,
    },
    {
        "nombre": "Modelos y precios",
        "url": 'centro-ia/modelos/',
        "vista": centro_ia_view,
    },
    {
        "nombre": "Parámetros y límites",
        "url": 'centro-ia/parametros/',
        "vista": centro_ia_view,
    },
    {
        "nombre": "Uso y costos",
        "url": 'centro-ia/uso/',
        "vista": centro_ia_view,
    },
    {
        "nombre": "Pipeline de ventas",
        "url": 'pipeline/',
        "vista": pipelineView,
    },
    {
        "nombre": "Mensajeria Instantanea",
        "url": 'departamentos_chatbots/',
        "vista": departamentoChatbotsView,
    },
    {
        "nombre": "Clientes",
        "url": 'cliente/',
        "vista": clienteView,
    },
    {
        "nombre": "Endpoints API",
        "url": 'endpoints_api/',
        "vista": endpoint_api_view,
    },
    {
        "nombre": "Crear Agente Rápido",
        "url": 'entrenamiento/wizard/',
        "vista": agente_wizard_view,
    },
    {
        "nombre": "Entrenamiento IA",
        "url": 'entrenamiento/',
        "vista": entrenamiento_ia_view,
    },
    {
        "nombre": "Conocimiento RAG",
        "url": 'rag/',
        "vista": ragColeccionView,
    },
    {
        "nombre": "Constructor con IA",
        "url": 'constructor/',
        "vista": constructor_view,
    },
    {
        "nombre": "Perfil Empresa",
        "url": 'perfil_empresa/',
        "vista": perfil_empresa,
    },
    {
        "nombre": "Equipos de marca",
        "url": 'equipos-marca/',
        "vista": equipos_marca_view,
    },
    {
        "nombre": "Fichas técnicas por red",
        "url": 'equipos-marca/fichas/',
        "vista": fichas_tecnicas_view,
    },
    {
        "nombre": "Equipo de una marca (base)",
        "url": 'equipos-marca/equipo/',
        "vista": equipo_marca_view,
    },
    {
        "nombre": "Mi marca y mis agentes de contenido",
        "url": 'mi-equipo-de-marca/',
        "vista": mi_equipo_view,
    },
    {
        "nombre": "Industria",
        "url": 'industria/',
        "vista": industriaView,
    },
    {
        "nombre": "Actividad Economica",
        "url": 'actividad_economica/',
        "vista": actividadEconomicaView,
    },
)

urlpatterns = []

for u in crm_urls:
    urlpatterns.append(re_path(r'^{}$'.format(u["url"]), u["vista"]))

# URLs de antes que pasaron al conector único (whatsapp/rutas_viejas.py): solo redirigen.
redirecciones_viejas = (
    ('centro/', a_la_ruta_nueva),
)
for url_vieja, vista in redirecciones_viejas:
    urlpatterns.append(re_path(r'^{}$'.format(url_vieja), vista))

# Chat de prueba para un agente IA (ID encriptado en la URL)
urlpatterns.append(
    path('entrenamiento/chat/<str:agente_enc_id>/', chat_agente_view, name='chat_agente')
)

# Chat de prueba (dry-run) del flujo tradicional de una sesión WhatsApp
urlpatterns.append(
    path('departamentos_chatbots/prueba/<str:sesion_enc_id>/',
         probar_chatbot_view, name='probar_chatbot')
)

# Endpoint stub para tools de captura del agente IA (ver migrar_nodos_a_tools).
# El LLM hace POST acá con el dato capturado y este endpoint le hace echo
# para cerrar el ciclo de function-calling.
urlpatterns.append(
    path('api/captura_local/', api_captura_local.captura_local,
         name='crm_api_captura_local')
)

# Clave completa de una API key IA en "Editar clave" (solo el Administrador de la plataforma, POST con CSRF). Fuera de
# crm_urls: no es un módulo del menú.
urlpatterns.append(
    path('centro-ia/ver-clave/', ver_clave_view, name='centro_ia_ver_clave')
)

# Hoja CSS con los colores de la organización del usuario o de la plataforma, y muestra para la
# vista previa (ver .ai/docs/tema_organizacion.md). Fuera de crm_urls: no son módulos del menú y las
# necesitan también los miembros del equipo.
urlpatterns.append(
    path('tema/<slug:huella>.css', tema_css_view, name='tema_organizacion_css')
)
urlpatterns.append(
    path('tema/muestra/', tema_muestra_view, name='tema_muestra')
)
urlpatterns.append(
    path('tema/muestra/hoja.css', tema_muestra_css_view, name='tema_muestra_css')
)