"""Conexiones de la plataforma: una aplicación propia por red (Meta, TikTok, LinkedIn y YouTube).

Además, la pestaña "WhatsApp QR (Baileys)", que no tiene app ni secretos: muestra el estado del servicio
Node con una consulta de solo lectura a su /health (`estado_baileys`), qué hace y cómo se usa. Así la
pantalla tiene todas las redes de `seguridad/redes.py`.

Decisión del dueño (2026-11-26): la plataforma tiene UNA app por red y los clientes solo conectan
su número o su cuenta. Este módulo dice qué hay y qué falta de cada app, guarda las credenciales
y las marcas de los trámites que no se pueden comprobar por API, arma los datos que se copian a
la consola de cada red y hace la comprobación de solo lectura. Lo usan
`seguridad/view_conexiones.py` (pantalla /seguridad/conexiones/) y, con `resumen_conexiones()`,
el inicio del administrador.

Dónde vive cada cosa:
- Meta: las credenciales siguen en `CredencialMetaApp`; se ven y se editan en la pestaña Meta ›
  Credenciales (`view_conexiones`, `CredencialMetaAppForm`). /seguridad/credencial-meta/ solo redirige aquí.
- TikTok, LinkedIn y YouTube se guardan en `ParametroSistema` con claves `conexion_<red>_<campo>`; los secretos van cifrados con `core/crypto.py`.
- Las marcas de trámites (`conexion_<red>_tramite_<clave>`) y el resultado de la última
  comprobación (`conexion_<red>_prueba`) son JSON sin secretos.

Reglas de seguridad de este módulo:
- Lo que sale hacia plantillas, JSON o registros nunca lleva un secreto: solo "guardado" y sus
  últimos 4 caracteres. `credenciales_de()` devuelve secretos y es solo para código del servidor.
- Las URLs que se muestran salen de `settings.URL_GENERAL` (o `BASE_URL_PRODUCCION`), nunca del
  encabezado Host de la petición.
- Los errores de red no se registran ni se devuelven con su texto: la URL de la consulta lleva
  el secreto de la app.

Documentación: .ai/docs/conexiones_plataforma.md.
"""
import json
import logging
import re
from datetime import date, datetime
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.urls import Resolver404, resolve

from seguridad.conexiones_consola import enlace_consola

logger = logging.getLogger(__name__)

URL_PANTALLA = '/seguridad/conexiones/'
URL_CREDENCIAL_META = URL_PANTALLA + '?red=meta&sub=credenciales'
PREFIJO = 'conexion_'
REDES = ('meta', 'tiktok', 'linkedin', 'youtube')

LISTA, INCOMPLETA, SIN_CONFIGURAR = 'lista', 'incompleta', 'sin_configurar'
# Estados que solo usa Meta, a partir del veredicto de `seguridad/estado_meta.py` (Sí / Casi / No / sin comprobar).
FUNCIONA_MANUAL, NO_FUNCIONA, POR_COMPROBAR = 'funciona_manual', 'no_funciona', 'por_comprobar'
TEXTO_ESTADO = {LISTA: 'Lista', INCOMPLETA: 'Incompleta', SIN_CONFIGURAR: 'Sin configurar',
                FUNCIONA_MANUAL: 'Casi lista', NO_FUNCIONA: 'No funciona', POR_COMPROBAR: 'Sin comprobar'}
PROVEEDORES_META = ('meta', 'instagram', 'messenger')
# Ayudas emergentes (icono de información) de los estados y términos de las redes, en palabras simples: qué es y qué
# hay que hacer. Las usan la Puesta en marcha del Resumen de la plataforma y Conexiones de la plataforma; las claves
# de AYUDA_ESTADO son los textos de las insignias de las dos pantallas.
AYUDA_ESTADO = {
    'Lista': 'Todo lo necesario está hecho y comprobado: los clientes ya pueden usarlo. No hay que hacer nada.',
    'Falta': 'Algo impide que los clientes lo usen. Lee lo que falta en la fila y pulsa su botón para resolverlo.',
    'Por revisar': 'No se puede saber si funciona sin una comprobación, como probar la conexión o esperar la respuesta '
                   'de la red. Abre el enlace de la fila y compruébalo.',
    'Casi lista': 'Lo principal ya funciona, pero falta algo para que los clientes conecten sus cuentas solos. En la '
                  'pestaña Estado de la red ves qué falta y el botón que lo resuelve.',
    'No funciona': 'Algo impide que la red funcione ahora mismo. En la pestaña Estado de la red ves el motivo y el '
                   'botón que lo resuelve.',
    'Sin comprobar': 'Todavía no se comprobó con la red. Abre su pestaña Estado y pulsa «Comprobar todo ahora».',
    'Incompleta': 'La app de la red tiene pasos obligatorios sin terminar y los clientes todavía no pueden conectar '
                  'sus cuentas. En la pestaña Estado de la red resuelve cada punto marcado como Falta.',
    'Sin configurar': 'La red todavía no tiene las credenciales de su app. Crea la app en la consola de la red y '
                      'registra el identificador y el secreto en la pestaña Credenciales.',
}
# (término, texto que lo delata en una frase, en minúsculas, ayuda), en el orden en que se muestran.
AYUDA_TERMINO = (
    ('Conexión de un clic', 'un clic',
     'El botón con el que cada cliente conecta su propia cuenta, sin pedírselo a un administrador. Se activa cuando '
     'Meta aprueba la app y están cargados el Config ID de Embedded Signup y la conexión guiada.'),
    ('Trámites', 'trámite',
     'Pasos que se hacen fuera de MensajerIA, en la consola de la red, y que la red no deja consultar. Cuando '
     'termines uno, márcalo en la pestaña Trámites de Conexiones de la plataforma.'),
    ('En revisión', 'en revisión',
     'La red está evaluando la solicitud. Solo queda esperar; cuando llegue la respuesta, márcala en la pestaña '
     'Trámites.'),
    ('Verificación del negocio', 'verificación del negocio',
     'Meta comprueba que la empresa dueña de la app existe: nombre, dirección, teléfono y sitio web. Se inicia en la '
     'consola de Meta (App settings > Basic > Verification) y se termina en el Business Manager.'),
    ('Acceso avanzado', 'acceso avanzado',
     'El permiso de Meta para usar la app con las cuentas de cualquier cliente, no solo con las del equipo de la '
     'app. Se pide por cada permiso en App Review y exige la verificación del negocio.'),
    ('App en modo Live', 'modo live',
     'La app de Meta publicada. Mientras está en modo de desarrollo solo conectan las personas con un rol en la app. '
     'Pásala a Live en la consola de Meta y marca el trámite.'),
    ('Config ID de Embedded Signup', 'config id',
     'El número de la ventana de Meta con la que el cliente conecta su número de WhatsApp. Crea esa configuración '
     'en la consola de Meta (Facebook Login for Business > Configurations) y pega el número en Credenciales Meta '
     'App.'),
    ('Conexión guiada', 'conexión guiada',
     'Deja que los clientes conecten su número de WhatsApp solos (Tech Provider). Enciéndela en Credenciales Meta '
     'App cuando Meta apruebe el acceso avanzado.'),
    ('URL de retorno', 'url de retorno',
     'La dirección a la que la red devuelve a la persona después de autorizar su cuenta. Cópiala de Datos para la '
     'consola y regístrala en la consola de la red; si no coincide, la conexión falla.'),
    ('Credenciales', 'credenciales',
     'El identificador y el secreto de la app de la red, que unen MensajerIA con ella. Se copian de la consola de '
     'la red y se registran en Credenciales.'),
    ('Webhook', 'webhook',
     'La dirección a la que la red avisa de cada mensaje nuevo. Si no está registrada en la app, los mensajes no '
     'llegan. Se comprueba en Probar conexión.'),
)

PENDIENTE, EN_REVISION, APROBADO, RECHAZADO = 'pendiente', 'en_revision', 'aprobado', 'rechazado'
OPCIONES_TRAMITE = {
    'revision': ((PENDIENTE, 'Sin solicitar'), (EN_REVISION, 'En revisión'), (APROBADO, 'Aprobado'),
                 (RECHAZADO, 'Rechazado')),
    'hecho': ((PENDIENTE, 'Pendiente'), (APROBADO, 'Hecho')),
}
ESTADO_DE_TRAMITE = {PENDIENTE: 'falta', EN_REVISION: 'revision', APROBADO: 'ok', RECHAZADO: 'rechazado'}
TEXTO_PASO = {'ok': 'Listo', 'falta': 'Falta', 'revision': 'En revisión', 'rechazado': 'Rechazado',
              'aviso': 'Revisar'}
# Clases de `badge` de Bootstrap con las que la plantilla pinta cada estado.
INSIGNIA_ESTADO = {LISTA: 'bg-success', INCOMPLETA: 'bg-warning text-dark', SIN_CONFIGURAR: 'bg-secondary',
                   FUNCIONA_MANUAL: 'bg-warning text-dark', NO_FUNCIONA: 'bg-danger', POR_COMPROBAR: 'bg-secondary'}
INSIGNIA_PASO = {'ok': 'bg-success', 'falta': 'bg-warning text-dark', 'revision': 'bg-info',
                 'rechazado': 'bg-danger', 'aviso': 'bg-warning text-dark'}
# Qué permite conectar cada grupo de datos de las credenciales de Meta, según lo que pide el código de cada flujo:
# `red_disponible` (WhatsApp API, Facebook e Instagram), `whatsapp/meta_oauth_view._creds_listas` (conexión guiada),
# `facebook/login_meta.credenciales_app` (páginas e Instagram, y anuncios, que sin el suyo usa el de páginas). Una
# tupla dentro de `datos` son alternativas: basta una.
FLUJOS_META = (
    {'clave': 'whatsapp', 'nombre': 'WhatsApp API', 'datos': ('app_id', 'app_secret'), 'obligatorio': True},
    {'clave': 'guiada', 'nombre': 'Conexión guiada de WhatsApp', 'datos': ('app_id', 'app_secret', 'config_id'),
     'obligatorio': True},
    {'clave': 'paginas', 'nombre': 'Páginas e Instagram', 'datos': ('app_id', 'app_secret', 'config_paginas'),
     'obligatorio': True},
    {'clave': 'anuncios', 'nombre': 'Anuncios', 'datos': ('app_id', 'app_secret', ('config_anuncios', 'config_paginas')),
     'obligatorio': False},
)
PARA_QUE_META = {
    'app_id': 'Necesario para todo: WhatsApp API, conexión guiada, Páginas e Instagram y anuncios.',
    'app_secret': 'Necesario para todo: WhatsApp API, conexión guiada, Páginas e Instagram y anuncios.',
    'config_id': 'Necesario para la conexión guiada de WhatsApp (Embedded Signup).',
    'config_paginas': 'Necesario para conectar Páginas e Instagram. Anuncios también lo usa si no tiene uno propio.',
    'config_anuncios': 'Conecta cuentas publicitarias con su propia configuración. Si falta, se usa el de páginas e '
                       'Instagram.',
    'business_id': 'Lo usa el diagnóstico de números de WhatsApp para encontrar la cuenta real del número y abrir '
                   'WhatsApp Manager.',
    'system_user_id': 'Al validar las credenciales, se comprueba que coincida con el dueño del token.',
    'system_user_token': 'Revisa los permisos con el usuario del sistema y valida el Business Manager y sus cuentas '
                         'de WhatsApp.',
}
# Estado de cada dato en la pestaña Credenciales de Meta: (texto, clase de `badge`, icono).
ESTADO_DATO = {'cargado': ('Cargado', 'bg-success', 'fa-circle-check'),
               'falta_base': ('Falta', 'bg-danger', 'fa-circle-xmark'),
               'falta': ('Falta', 'bg-warning text-dark', 'fa-circle-exclamation'),
               'opcional': ('Opcional · sin cargar', 'bg-light text-dark border', 'fa-circle-minus')}
ESTADO_FLUJO = {'listo': ('Listo', 'fa-circle-check'), 'falta': ('No disponible', 'fa-circle-xmark'),
                'opcional': ('Opcional, sin configurar', 'fa-circle-minus')}
# Pestañas internas de cada red (clave, nombre). "Estado" enlaza cada punto pendiente de la lista de
# comprobación con la pestaña donde se resuelve (`destino` del punto).
SUBPESTANAS = (('estado', 'Estado'), ('datos', 'Datos para la consola'), ('credenciales', 'Credenciales'),
               ('tramites', 'Trámites'), ('prueba', 'Probar conexión'), ('guia', 'Guía'))
# Meta no tiene Trámites ni Probar conexión: lo comprueba la pestaña Estado (`seguridad/estado_meta.py`) y lo que Meta
# no deja leer es una casilla dentro de Estado. Las direcciones viejas (?sub=tramites, ?sub=prueba) llevan a Estado.
SUBPESTANAS_META = (('estado', 'Estado'), ('credenciales', 'Credenciales'), ('permisos', 'Permisos'),
                    ('datos', 'Datos para la consola'), ('guia', 'Guía'))
SUBPESTANAS_RETIRADAS_META = ('tramites', 'prueba')
_NOMBRE_SUBPESTANA = dict(SUBPESTANAS + (('permisos', 'Permisos'),))
# Trámites que se resuelven en otra pestaña antes de marcarlos; el resto, en "Trámites".
_DESTINO_TRAMITE = {'urls_registradas': 'datos', 'prueba_manual': 'prueba'}

LARGO_NOTA = 300
LARGO_VISIBLE = 200
TIEMPO_MAXIMO = (3.05, 6)
URL_TIKTOK_WEBHOOK = 'https://business-api.tiktok.com/open_api/v1.3/business/webhook/list/'

PESTANA_BAILEYS = 'baileys'
URL_SALUD_BAILEYS = 'http://127.0.0.1:3000/health'
TIEMPO_SALUD_BAILEYS = (1.5, 2)
SUBPESTANAS_BAILEYS = (('estado', 'Estado'), ('que_hace', 'Qué hace'), ('uso', 'Cómo se usa'))

_IDENTIFICADOR = re.compile(r'[A-Za-z0-9._-]{4,128}')
_SECRETO = re.compile(r'[\x21-\x7e]{8,512}')
_APP_META = re.compile(r'[0-9]{5,25}')
_PROYECTO_GOOGLE = re.compile(r'[a-z][a-z0-9-]{4,28}[a-z0-9]')

FORMATO_IDENTIFICADOR = 'Usa entre 4 y 128 letras, números, puntos o guiones, sin espacios.'
FORMATO_SECRETO = 'El secreto debe tener entre 8 y 512 caracteres, sin espacios.'
FALLO_DE_RED = {
    'tiempo': 'La red no respondió a tiempo. Vuelve a probar en unos minutos.',
    'red': 'No se pudo conectar con la red. Revisa la salida a internet del servidor.',
}


class ErrorDeValidacion(Exception):
    """Datos rechazados. `errores` es {campo: mensaje} y nunca incluye el valor recibido."""

    def __init__(self, errores):
        super().__init__('Datos no válidos')
        self.errores = errores


def _campo(nombre, etiqueta, donde, secreto=False, grupo='principal', patron=None, formato=''):
    return {
        'nombre': nombre, 'etiqueta': etiqueta, 'donde': donde, 'secreto': secreto, 'grupo': grupo,
        'patron': patron or (_SECRETO if secreto else _IDENTIFICADOR),
        'formato': formato or (FORMATO_SECRETO if secreto else FORMATO_IDENTIFICADOR),
    }


def _tramite(clave, nombre, tipo, ayuda, obligatorio=True):
    return {'clave': clave, 'nombre': nombre, 'tipo': tipo, 'ayuda': ayuda, 'obligatorio': obligatorio}


def _dato(clave, etiqueta, donde, ruta=None, tipo='ruta', nota=''):
    return {'clave': clave, 'etiqueta': etiqueta, 'donde': donde, 'ruta': ruta, 'tipo': tipo, 'nota': nota}


PRUEBA_MANUAL = _tramite(
    'prueba_manual', 'Comprobación manual hecha', 'hecho',
    'Marca la fecha en que revisaste la lista de "Probar conexión" de esta pestaña.')

# Documentación oficial y paso a paso de cada credencial y cada trámite de Conexiones de la plataforma: el único
# lugar donde viven. Llave: (red, nombre del campo) o (red, 'tramite', clave del trámite). Cada URL se abrió y se
# confirmó el 2026-11-29 salvo las marcadas `general=True`: son la página general de la consola porque la página
# exacta no se pudo confirmar. Los pasos son cortos, en español y en el orden en que se hacen en la consola.
_META_BASICA = 'https://developers.facebook.com/docs/development/create-an-app/app-dashboard/basic-settings/'
_META_EMBEDDED = 'https://developers.facebook.com/docs/whatsapp/embedded-signup/implementation'
_META_SISTEMA = 'https://developers.facebook.com/docs/marketing-api/system-users/create-retrieve-update/'
_META_TOKEN = ('https://developers.facebook.com/docs/marketing-api/businessmanager/systemuser/'
               'install-apps-and-generate-tokens')
_META_NEGOCIO = 'https://business.facebook.com/latest/settings'
_META_LOGIN_EMPRESAS = 'https://developers.facebook.com/docs/facebook-login/facebook-login-for-business/'
PERMISOS_LOGIN_PAGINAS = (
    'pages_show_list', 'pages_messaging', 'pages_manage_metadata', 'pages_read_engagement', 'pages_read_user_content',
    'pages_manage_engagement', 'pages_manage_posts', 'instagram_basic', 'instagram_manage_messages',
    'instagram_manage_comments', 'instagram_content_publish', 'instagram_manage_insights')
PERMISOS_LOGIN_OPCIONALES = ('read_insights',)
PERMISOS_LOGIN_ANUNCIOS = ('ads_read',)
RUTA_RETORNO_PAGINAS = '/facebook/oauth/callback/'
_TIKTOK_APP = 'https://developers.tiktok.com/doc/getting-started-create-an-app'
_TIKTOK_NEGOCIO = 'https://business-api.tiktok.com/portal'
_LINKEDIN_AUTH = 'https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow'
_GOOGLE_CLIENTE = 'https://support.google.com/cloud/answer/15549257'
_GOOGLE_AUDIENCIA = 'https://support.google.com/cloud/answer/15549945'
_PASOS_PRUEBA_MANUAL = (
    'Abre la pestaña "Probar conexión" de esta red.',
    'Revisa en la consola cada punto de "Lo que la prueba no ve".',
    'Cuando todo esté bien, marca aquí la fecha.',
)


def _doc(url, *pasos, general=False):
    return {'doc_url': url, 'pasos': pasos, 'doc_general': general}


DOCUMENTACION = {
    ('meta', 'app_id'): _doc(
        _META_BASICA,
        'Entra a developers.facebook.com/apps y abre la app de la plataforma.',
        'Ve a App settings > Basic.',
        'Copia el número de "App ID".',
        'Pégalo en Credenciales > Editar credenciales.'),
    ('meta', 'app_secret'): _doc(
        _META_BASICA,
        'En App settings > Basic, junto a "App secret", pulsa Show.',
        'Escribe tu contraseña de Facebook cuando Meta la pida.',
        'Copia el secreto completo y pégalo en Credenciales > Editar credenciales.',
        'Si se filtra, pulsa Reset y pega el nuevo.'),
    ('meta', 'config_id'): _doc(
        _META_EMBEDDED,
        'En el panel de la app, agrega el producto Facebook Login for Business.',
        'Ve a Facebook Login for Business > Configurations y pulsa Create configuration.',
        'Elige la variante de WhatsApp Embedded Signup y los permisos whatsapp_business_management y '
        'whatsapp_business_messaging.',
        'Guarda y copia el Configuration ID de la lista.',
        'Pégalo en Credenciales > Editar credenciales.'),
    ('meta', 'config_paginas'): _doc(
        _META_LOGIN_EMPRESAS,
        'En Facebook Login for Business > Configurations crea una configuración "User access token" con los activos '
        'Pages e Instagram accounts.',
        'Marca ' + ', '.join(PERMISOS_LOGIN_PAGINAS[:5]) + ' y ' + PERMISOS_LOGIN_PAGINAS[5] + '.',
        'Marca también ' + ', '.join(PERMISOS_LOGIN_PAGINAS[6:10]) + ' e ' + PERMISOS_LOGIN_PAGINAS[10] + '.',
        'Marca ' + PERMISOS_LOGIN_PAGINAS[11] + '; ' + PERMISOS_LOGIN_OPCIONALES[0]
        + ' es opcional (vistas y alcance de Facebook).',
        'Guarda, copia el Configuration ID y pégalo en Credenciales > Editar credenciales, en "Config ID de páginas e Instagram".',
        'En Facebook Login for Business > Settings agrega en "Valid OAuth Redirect URIs" la URL de retorno de Facebook '
        'e Instagram de "Datos para la consola".'),
    ('meta', 'config_anuncios'): _doc(
        _META_LOGIN_EMPRESAS,
        'Crea otra configuración en Facebook Login for Business > Configurations, tipo "User access token".',
        'En los activos marca Ad accounts y en los permisos solo ' + PERMISOS_LOGIN_ANUNCIOS[0] + '.',
        'Guarda, copia el Configuration ID y pégalo en Credenciales > Editar credenciales, en "Config ID de anuncios".',
        'Si lo dejas vacío se usa la de páginas e Instagram, que entonces también necesita '
        + PERMISOS_LOGIN_ANUNCIOS[0] + ' y el activo Ad accounts.'),
    ('meta', 'business_id'): _doc(
        _META_NEGOCIO,
        'Entra a la configuración del negocio con una cuenta administradora del portafolio.',
        'Abre Información del negocio (Business info).',
        'Copia el número del ID del portafolio comercial.',
        'Pégalo en Credenciales > Editar credenciales.', general=True),
    ('meta', 'system_user_id'): _doc(
        _META_SISTEMA,
        'En la configuración del negocio ve a Usuarios > Usuarios del sistema.',
        'Pulsa Agregar, ponle un nombre y elige el rol Administrador.',
        'Abre el usuario creado y copia su ID.',
        'Pégalo en Credenciales > Editar credenciales.'),
    ('meta', 'system_user_token'): _doc(
        _META_TOKEN,
        'En Usuarios del sistema abre el usuario y pulsa Asignar activos: la app, las cuentas de WhatsApp y, si se usan, '
        'las páginas e Instagram, con control total.',
        'Pulsa Generar token (Generate new token) y elige la app de la plataforma.',
        'Marca whatsapp_business_management, whatsapp_business_messaging y business_management, y elige que no caduque.',
        'Páginas: ' + ', '.join(PERMISOS_LOGIN_PAGINAS[:6]) + ' y ' + PERMISOS_LOGIN_PAGINAS[6] + '.',
        'Instagram: ' + ', '.join(PERMISOS_LOGIN_PAGINAS[7:11]) + ' e ' + PERMISOS_LOGIN_PAGINAS[11] + '.',
        'Copia el token, que solo se muestra una vez, y pégalo en Credenciales > Editar credenciales.'),
    ('meta', 'tramite', 'urls_registradas'): _doc(
        'https://developers.facebook.com/docs/facebook-login/security/',
        'Copia la URL de retorno y el dominio de "Datos para la consola".',
        'En el panel de la app ve a Facebook Login for Business > Settings.',
        'Pega la URL en "Valid OAuth Redirect URIs" y el dominio en "Allowed domains".',
        'Guarda los cambios y márcalo aquí como hecho.'),
    ('meta', 'tramite', 'verificacion_negocio'): _doc(
        'https://developers.facebook.com/docs/development/release/business-verification',
        'En el panel de la app ve a App settings > Basic > Verification.',
        'Pulsa Start verification y elige el portafolio comercial dueño de la app.',
        'Sube los documentos legales del negocio que pide Meta.',
        'Cuando Meta responda, anota aquí el estado.'),
    ('meta', 'tramite', 'acceso_avanzado'): _doc(
        'https://developers.facebook.com/docs/graph-api/overview/access-levels/',
        'En el panel de la app ve a App Review > Permissions and Features.',
        'Busca cada permiso que usan tus clientes, por ejemplo whatsapp_business_messaging o pages_manage_posts.',
        'Pulsa Request advanced access y completa el uso, con el video que pide Meta.',
        'Anota aquí qué permisos quedaron aprobados.'),
    ('meta', 'tramite', 'app_publicada'): _doc(
        'https://developers.facebook.com/docs/development/build-and-test/app-modes/',
        'Revisa que la app tenga política de privacidad, ícono y categoría en App settings > Basic.',
        'En la barra superior del panel, cambia App Mode de Development a Live.',
        'Confirma el cambio y márcalo aquí como hecho.'),
    ('tiktok', 'client_key'): _doc(
        _TIKTOK_APP,
        'Entra a developers.tiktok.com e inicia sesión.',
        'Ve a Manage apps y crea la app, o abre la que ya tienes.',
        'En App details > Credentials copia el Client key.',
        'Pégalo aquí.'),
    ('tiktok', 'client_secret'): _doc(
        _TIKTOK_APP,
        'En App details > Credentials de tu app, muestra el Client secret.',
        'Cópialo completo.',
        'Pégalo aquí: se guarda cifrado.'),
    ('tiktok', 'business_app_id'): _doc(
        _TIKTOK_NEGOCIO,
        'Entra al portal de TikTok API for Business con tu cuenta de empresa.',
        'Ve a My Apps y abre o crea la app de mensajería.',
        'En App Detail > Basic Information copia el App ID.',
        'Pégalo aquí.', general=True),
    ('tiktok', 'business_secret'): _doc(
        _TIKTOK_NEGOCIO,
        'En App Detail > Basic Information de la app de mensajería, copia el Secret.',
        'Pégalo aquí: se guarda cifrado.',
        'Si TikTok aún no te dio acceso a la mensajería, deja este grupo vacío.', general=True),
    ('tiktok', 'tramite', 'urls_registradas'): _doc(
        'https://developers.tiktok.com/doc/login-kit-web',
        'Copia la URL de retorno de "Datos para la consola".',
        'En tu app de TikTok for Developers abre Login Kit y pégala en Redirect URI.',
        'En URL properties, verifica el dominio o el prefijo de URL del sitio.',
        'Guarda y márcalo aquí como hecho.'),
    ('tiktok', 'tramite', 'revision_app'): _doc(
        'https://developers.tiktok.com/doc/app-review-guidelines',
        'Completa el ícono, la descripción, la política de privacidad y los términos de la app.',
        'Agrega Login Kit y Content Posting API con sus permisos.',
        'Pulsa Submit for review y explica cómo se usa cada permiso.',
        'Cuando TikTok responda, anota aquí el estado.'),
    ('tiktok', 'tramite', 'auditoria_publicacion'): _doc(
        'https://developers.tiktok.com/doc/content-sharing-guidelines',
        'Lee las pautas: sin auditoría, lo que se publica sale en privado.',
        'Revisa que la plataforma cumpla las pautas de contenido de esa página.',
        'Pide la auditoría de Content Posting API desde tu app en TikTok for Developers.',
        'Cuando TikTok responda, anota aquí el estado.'),
    ('tiktok', 'tramite', 'mensajeria_beta'): _doc(
        _TIKTOK_NEGOCIO,
        'Entra al portal de TikTok API for Business.',
        'Pide acceso a Business Messaging API para tu app de mensajería.',
        'Cuando TikTok apruebe el acceso beta, anota aquí el estado.', general=True),
    ('tiktok', 'tramite', 'prueba_manual'): _doc(_TIKTOK_APP, *_PASOS_PRUEBA_MANUAL),
    ('linkedin', 'client_id'): _doc(
        _LINKEDIN_AUTH,
        'Entra a linkedin.com/developers/apps y crea la app ligada a la página de tu empresa, o abre la que tienes.',
        'Abre la pestaña Auth.',
        'Copia el Client ID.',
        'Pégalo aquí.'),
    ('linkedin', 'client_secret'): _doc(
        _LINKEDIN_AUTH,
        'En la pestaña Auth de la app, muestra el Primary Client Secret.',
        'Cópialo completo.',
        'Pégalo aquí: se guarda cifrado.'),
    ('linkedin', 'tramite', 'urls_registradas'): _doc(
        _LINKEDIN_AUTH,
        'Copia la URL de retorno de "Datos para la consola".',
        'En la pestaña Auth, en "Authorized redirect URLs for your app", pulsa el lápiz y agrégala.',
        'Guarda y márcalo aquí como hecho.'),
    ('linkedin', 'tramite', 'app_verificada'): _doc(
        'https://www.linkedin.com/help/linkedin/answer/a1665329',
        'En la pestaña Settings de la app pulsa Verify.',
        'Copia el enlace de verificación y envíaselo a un super administrador de la página.',
        'El administrador lo abre y lo aprueba: tiene 30 días.',
        'Anota aquí el estado.'),
    ('linkedin', 'tramite', 'nivel_desarrollo'): _doc(
        'https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review',
        'En la pestaña Products, pide acceso a Community Management API.',
        'Completa el formulario con el uso que darás a la API.',
        'Cuando LinkedIn apruebe el nivel Development, anota aquí el estado.'),
    ('linkedin', 'tramite', 'permisos_auth'): _doc(
        'https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access',
        'Abre la pestaña Auth de tu app.',
        'En "OAuth 2.0 scopes" revisa que estén los permisos de los productos aprobados.',
        'Si falta alguno, pídelo en la pestaña Products.',
        'Márcalo aquí como hecho.'),
    ('linkedin', 'tramite', 'prueba_manual'): _doc(_LINKEDIN_AUTH, *_PASOS_PRUEBA_MANUAL),
    ('linkedin', 'tramite', 'nivel_estandar'): _doc(
        'https://learn.microsoft.com/en-us/linkedin/marketing/increasing-access',
        'Usa el nivel Development hasta cumplir los requisitos de LinkedIn.',
        'En la pestaña Products, pide el nivel Standard de Community Management API.',
        'Completa la revisión con el video y los datos que pide.',
        'Anota aquí el estado.'),
    ('youtube', 'client_id'): _doc(
        _GOOGLE_CLIENTE,
        'En console.cloud.google.com crea o elige el proyecto de la plataforma.',
        'Configura la pantalla de consentimiento en Google Auth Platform: Branding y Audience.',
        'Ve a Google Auth Platform > Clients y pulsa Create client.',
        'Elige "Web application" y pega las URIs de redirección de "Datos para la consola".',
        'Crea el cliente y copia el Client ID.'),
    ('youtube', 'client_secret'): _doc(
        _GOOGLE_CLIENTE,
        'Al crear el cliente, Google muestra el Client secret: cópialo.',
        'Si ya no lo ves, abre el cliente en Clients y agrega un secreto nuevo.',
        'Pégalo aquí: se guarda cifrado.'),
    ('youtube', 'project_id'): _doc(
        'https://docs.cloud.google.com/resource-manager/docs/creating-managing-projects',
        'Abre console.cloud.google.com.',
        'Pulsa el selector de proyectos de la barra superior.',
        'Copia el valor de la columna ID del proyecto de la plataforma, no su nombre.',
        'Pégalo aquí.'),
    ('youtube', 'tramite', 'api_habilitada'): _doc(
        'https://developers.google.com/youtube/registering_an_application',
        'En la consola de Google Cloud, con el proyecto elegido, abre APIs & Services > Library.',
        'Busca "YouTube Data API v3".',
        'Pulsa Enable y márcalo aquí como hecho.'),
    ('youtube', 'tramite', 'marca'): _doc(
        'https://support.google.com/cloud/answer/15549049',
        'Ve a Google Auth Platform > Branding.',
        'Completa el nombre de la app, el correo de soporte y el logo.',
        'Agrega la página principal, la política de privacidad, los términos y el dominio en "Authorized domains".',
        'Guarda y márcalo aquí como hecho.'),
    ('youtube', 'tramite', 'permiso_youtube'): _doc(
        'https://support.google.com/cloud/answer/15549135',
        'Ve a Google Auth Platform > Data Access.',
        'Pulsa "Add or remove scopes".',
        'Agrega https://www.googleapis.com/auth/youtube.force-ssl.',
        'Guarda y márcalo aquí como hecho.'),
    ('youtube', 'tramite', 'urls_registradas'): _doc(
        'https://developers.google.com/identity/protocols/oauth2/web-server',
        'Copia las URIs de "Datos para la consola".',
        'En Google Auth Platform > Clients abre tu cliente web.',
        'Pégalas en "Authorized redirect URIs" y guarda.',
        'Márcalo aquí como hecho.'),
    ('youtube', 'tramite', 'usuarios_prueba'): _doc(
        _GOOGLE_AUDIENCIA,
        'Ve a Google Auth Platform > Audience.',
        'En "Test users" pulsa Add users.',
        'Agrega los correos que probarán la conexión, hasta 100.',
        'Márcalo aquí como hecho.'),
    ('youtube', 'tramite', 'prueba_manual'): _doc(
        'https://developers.google.com/youtube/registering_an_application', *_PASOS_PRUEBA_MANUAL),
    ('youtube', 'tramite', 'app_publicada'): _doc(
        _GOOGLE_AUDIENCIA,
        'Ve a Google Auth Platform > Audience.',
        'En "Publishing status" pulsa Publish app.',
        'Confirma el cambio a "In production" y márcalo aquí como hecho.'),
    ('youtube', 'tramite', 'verificacion_app'): _doc(
        'https://support.google.com/cloud/answer/13463073',
        'Ve a Google Auth Platform > Verification Center.',
        'Revisa que la marca, el dominio y los permisos estén completos.',
        'Envía la app a verificación y responde los correos de Google.',
        'Anota aquí el estado.'),
    ('youtube', 'tramite', 'auditoria_cuota'): _doc(
        'https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits',
        'Revisa en la consola cuánto usas de la cuota diaria de YouTube.',
        'Completa el formulario "YouTube API Services - Audit and Quota Extension".',
        'Responde la auditoría de cumplimiento que pide YouTube.',
        'Anota aquí el estado.'),
}
DOCUMENTACION.update({
    ('meta', 'permiso', 'app_review'): _doc(
        'https://developers.facebook.com/docs/app-review/submission-guide/',
        'En App Review > Permissions and Features pide el Acceso avanzado del permiso.',
        'Completa la verificación del negocio, Data Handling, App Settings y App Verification.',
        'Describe el uso y sube una grabación de pantalla del flujo: sin grabación, Meta no aprueba el permiso.',
        'Envía la revisión (Submit) y, cuando Meta lo apruebe, reconecta las cuentas.'),
    ('meta', 'permiso', 'niveles'): _doc(
        'https://developers.facebook.com/docs/graph-api/overview/access-levels/',
        'El Acceso estándar solo sirve a quienes tienen un rol en la app.',
        'Las cuentas de los clientes necesitan Acceso avanzado en cada permiso.',
        'El Acceso avanzado se pide por permiso en App Review y exige la verificación del negocio.'),
})
SIN_DOCUMENTACION = {'doc_url': '', 'pasos': (), 'doc_general': False}


def documentacion(red, nombre, tramite=False):
    """{'doc_url', 'pasos', 'doc_general'} de un campo o un trámite; vacío si no hay."""
    return DOCUMENTACION.get((red, 'tramite', nombre) if tramite else (red, nombre), SIN_DOCUMENTACION)

_DEFINICION = {
    'meta': {
        'nombre': 'Meta',
        'icono': 'fab fa-meta',
        'alcance': 'WhatsApp Cloud API, Instagram, Messenger y anuncios, con una sola app.',
        'consola': 'https://developers.facebook.com/apps/',
        'grupos': (),
        'campos': (),
        'tramites': (
            _tramite('urls_registradas', 'URL de retorno y dominios registrados', 'hecho',
                     'Facebook Login for Business > Settings: "Valid OAuth Redirect URIs" y '
                     '"Allowed domains". Meta no permite leerlo por API.'),
            _tramite('verificacion_negocio', 'Verificación del negocio aprobada', 'revision',
                     'Business Verification del negocio dueño de la app. Empieza en App settings > '
                     'Basic > Verification y se completa en el Business Manager.'),
            _tramite('acceso_avanzado', 'Acceso avanzado aprobado', 'revision',
                     'App Review > Permissions and Features > Request advanced access, para cada '
                     'permiso que usarán tus clientes. Anota en la nota cuáles quedaron aprobados.'),
            _tramite('app_publicada', 'App en modo Live', 'hecho',
                     'En modo Development solo conectan las personas con un rol en la app.'),
        ),
        'datos': (
            _dato('dominio', 'Dominio de la app', 'App settings > Basic > App domains', tipo='dominio'),
            _dato('sitio', 'Sitio con https', 'Facebook Login for Business > Settings > Allowed domains',
                  tipo='base'),
            _dato('privacidad', 'URL de la política de privacidad',
                  'App settings > Basic > Privacy Policy URL', '/privacidad/'),
            _dato('terminos', 'URL de las condiciones del servicio',
                  'App settings > Basic > Terms of Service URL', '/terminosycondiciones/'),
            _dato('oauth', 'URL de retorno de OAuth',
                  'Facebook Login for Business > Settings > Valid OAuth Redirect URIs',
                  '/whatsapp/meta/oauth/callback/'),
            _dato('oauth_paginas', 'URL de retorno de Facebook e Instagram',
                  'Facebook Login for Business > Settings > Valid OAuth Redirect URIs', RUTA_RETORNO_PAGINAS),
            _dato('webhook_whatsapp', 'URL del webhook de WhatsApp',
                  'WhatsApp > Configuration > Callback URL', '/whatsapp/meta_webhook/'),
            _dato('webhook_instagram', 'URL del webhook de Instagram',
                  'Instagram > API setup > Configure webhooks > Callback URL', '/instagram/webhook/'),
            _dato('webhook_messenger', 'URL del webhook de Messenger',
                  'Messenger API Setup > Configure webhooks > Callback URL', '/facebook/webhook/'),
            _dato('token', 'Token de verificación', 'Campo "Verify token", junto a cada Callback URL',
                  tipo='nota',
                  nota='Hoy lo define cada canal conectado: sirve el de cualquier número, cuenta de '
                       'Instagram o página que ya esté en Sesiones (se ve en su diagnóstico). Un '
                       'token propio de la plataforma llega en la segunda fase.'),
        ),
        'manual': (
            'En Facebook Login for Business > Settings, que la URL de retorno de esta pantalla esté en '
            '"Valid OAuth Redirect URIs".',
            'En App Review > Permissions and Features, que cada permiso que usan tus clientes diga '
            '"Advanced access".',
            'Desde Sesiones, conecta un número de prueba con una cuenta que no tenga rol en la app.',
        ),
        'guia': 'seguridad/conexiones/_guia_meta.html',
    },
    'tiktok': {
        'nombre': 'TikTok',
        'icono': 'fab fa-tiktok',
        'alcance': 'Inicio de sesión y publicación de videos; mensajes directos con el programa beta.',
        'consola': 'https://developers.tiktok.com/apps/',
        'grupos': (
            {'clave': 'principal', 'titulo': 'App de TikTok for Developers', 'obligatorio': True,
             'descripcion': 'Inicio de sesión de tus clientes (Login Kit) y publicación de videos y '
                            'fotos (Content Posting API).'},
            {'clave': 'mensajeria', 'titulo': 'App de TikTok API for Business', 'obligatorio': False,
             'descripcion': 'Mensajes directos y comentarios (Business Messaging API, en beta). Es otro '
                            'portal y otra app; déjalo vacío si aún no tienes acceso.'},
        ),
        'campos': (
            _campo('client_key', 'Client key', 'Manage apps > tu app > App details > Credentials'),
            _campo('client_secret', 'Client secret', 'Manage apps > tu app > App details > Credentials',
                   secreto=True),
            _campo('business_app_id', 'App ID', 'My Apps > App Detail > Basic Information',
                   grupo='mensajeria'),
            _campo('business_secret', 'Secret', 'My Apps > App Detail > Basic Information', secreto=True,
                   grupo='mensajeria'),
        ),
        'tramites': (
            _tramite('urls_registradas', 'Redirect URI y propiedades de URL registrados', 'hecho',
                     'Login Kit > Redirect URI, y el botón URL properties > Verify properties.'),
            _tramite('revision_app', 'Revisión de la app aprobada', 'revision',
                     'Sección App review > Submit for review. El estado en Production pasa a Live.'),
            _tramite('auditoria_publicacion', 'Auditoría de Content Posting API aprobada', 'revision',
                     'Sin la auditoría todo lo publicado queda privado y solo publican 5 usuarios '
                     'cada 24 horas.'),
            _tramite('mensajeria_beta', 'Acceso a Business Messaging API aprobado', 'revision',
                     'Programa beta del portal TikTok API for Business: mensajes directos.',
                     obligatorio=False),
            PRUEBA_MANUAL,
        ),
        'datos': (
            _dato('dominio', 'Dominio para verificar', 'URL properties > Verify properties > Domain',
                  tipo='dominio'),
            _dato('sitio', 'URL del sitio web', 'App details > Platforms > Web', '/'),
            _dato('privacidad', 'URL de la política de privacidad',
                  'App details > Basic information > Privacy Policy URL', '/privacidad/'),
            _dato('terminos', 'URL de las condiciones del servicio',
                  'App details > Basic information > Terms of Service URL', '/terminosycondiciones/'),
            _dato('oauth', 'URI de redirección', 'Products > Login Kit > Redirect URI',
                  '/tiktok/oauth/callback/'),
            _dato('webhook', 'URL del webhook', 'Callback URL de la app en el portal de TikTok',
                  '/tiktok/webhook/'),
            _dato('token', 'Token de verificación', 'No se usa', tipo='nota',
                  nota='TikTok no pide un token: firma cada aviso con el Client secret (encabezado '
                       'TikTok-Signature).'),
        ),
        'manual': (
            'En Manage apps, que el estado de la app en Production sea Live.',
            'En Login Kit, que el Redirect URI sea exactamente el de esta pantalla.',
            'En URL properties, que el dominio de esta pantalla aparezca verificado.',
            'Que los permisos (Scopes) aprobados incluyan los que vas a usar: user.info.basic y '
            'video.publish o video.upload.',
        ),
        'guia': 'seguridad/conexiones/_guia_tiktok.html',
    },
    'linkedin': {
        'nombre': 'LinkedIn',
        'icono': 'fab fa-linkedin',
        'alcance': 'Publicaciones (texto, imagen y video) y comentarios de páginas de empresa con Community '
                   'Management API. LinkedIn no da mensajes de página por API.',
        'consola': 'https://www.linkedin.com/developers/apps',
        'grupos': (
            {'clave': 'principal', 'titulo': 'App de LinkedIn Developers', 'obligatorio': True,
             'descripcion': 'Una app asociada a la Página de LinkedIn de tu empresa.'},
        ),
        'campos': (
            _campo('client_id', 'Client ID', 'My apps > tu app > pestaña Auth'),
            _campo('client_secret', 'Client Secret', 'My apps > tu app > pestaña Auth', secreto=True),
        ),
        'tramites': (
            _tramite('urls_registradas', 'URL de redirección autorizada registrada', 'hecho',
                     'Pestaña Auth > Authorized redirect URLs for your app.'),
            _tramite('app_verificada', 'App verificada por la Página de LinkedIn', 'revision',
                     'Pestaña Settings > Verify. La aprueba un superadministrador de la Página; el '
                     'enlace vence a los 30 días.'),
            _tramite('nivel_desarrollo', 'Community Management API: nivel Development aprobado',
                     'revision', 'Pestaña Products > Community Management API > Request access.'),
            _tramite('permisos_auth', 'Permisos de la app a la vista en Auth', 'hecho',
                     'Pestaña Auth > OAuth 2.0 scopes: rw_organization_admin, r_organization_social y '
                     'w_organization_social. Aparecen cuando LinkedIn aprueba el producto.'),
            PRUEBA_MANUAL,
            _tramite('nivel_estandar', 'Community Management API: nivel Standard aprobado', 'revision',
                     'Formulario de Standard tier en My Apps > Products, con el video de demostración de la '
                     'Guía. Sin él, solo se puede probar con tus propias páginas.'),
        ),
        'datos': (
            _dato('sitio', 'Sitio web de la organización', 'Formulario de acceso a Community Management API',
                  tipo='base'),
            _dato('privacidad', 'URL de la política de privacidad', 'Create app > Privacy policy URL',
                  '/privacidad/'),
            _dato('oauth', 'URL de redirección autorizada',
                  'Pestaña Auth > Authorized redirect URLs for your app', '/linkedin/oauth/callback/'),
            _dato('webhook', 'URL del webhook', 'No se registra en esta fase', tipo='nota',
                  nota='LinkedIn solo habilita la pestaña Webhooks a las apps con un caso de uso '
                       'aprobado y valida la URL cada 2 horas con el Client Secret. MensajerIA todavía '
                       'no responde esa validación.'),
        ),
        'manual': (
            'En la pestaña Auth, que el Client ID sea el guardado aquí y que la URL de redirección '
            'esté en "Authorized redirect URLs for your app".',
            'En la pestaña Products, que Community Management API figure como producto añadido.',
            'En la pestaña Settings, que la app aparezca verificada por la Página.',
            'En el perfil normal, Ajustes > Sesiones · LinkedIn > "Conectar": LinkedIn pide los permisos, '
            'eliges tu página y vuelves con la página conectada. Después publica un texto de prueba y '
            'responde un comentario.',
        ),
        'revision': {
            'uso': ('MensajerIA is a CRM for marketing teams. Page administrators connect their LinkedIn Page with '
                    'OAuth and, from MensajerIA, publish posts as the Page (text, image or video), see the Page '
                    'posts and read and reply to comments on them. rw_organization_admin lists the Pages the '
                    'member administers so they can choose one; r_organization_social reads the Page posts and '
                    'comments; w_organization_social publishes posts and replies as the Page. Every action is '
                    'started by the user; nothing is posted automatically. Tokens are stored encrypted and are '
                    'deleted when the user disconnects the Page.'),
            'video': (
                'El sitio público y la política de privacidad.',
                'Inicio de sesión en MensajerIA y Ajustes > Sesiones · LinkedIn > "Conectar".',
                'La pantalla de LinkedIn con el nombre de la app y los permisos, y "Allow".',
                'La elección de la página (si administras varias) y la vuelta con la página conectada.',
                'Publicaciones > LinkedIn: las publicaciones de la página.',
                'Nueva publicación: un texto con imagen y otro con video, y cómo se ven en LinkedIn.',
                'Comentarios > LinkedIn: leer un comentario y responderlo como la página.',
                'Desconectar la página.',
            ),
        },
        'guia': 'seguridad/conexiones/_guia_linkedin.html',
    },
    'youtube': {
        'nombre': 'YouTube',
        'icono': 'fab fa-youtube',
        'alcance': 'Videos y Shorts del canal, subida de videos y respuesta a comentarios con YouTube Data API '
                   'v3, desde un proyecto de Google Cloud. YouTube no da mensajes privados por API.',
        'consola': 'https://console.cloud.google.com/',
        'grupos': (
            {'clave': 'principal', 'titulo': 'Cliente de OAuth de Google', 'obligatorio': True,
             'descripcion': 'El cliente de tipo "Web application" del proyecto de Google Cloud.'},
            {'clave': 'proyecto', 'titulo': 'Proyecto de Google Cloud', 'obligatorio': False,
             'descripcion': 'Con él, los botones "Abrir en Google Cloud" abren la consola directo en tu proyecto. '
                            'Es un identificador público, no un secreto.'},
        ),
        'campos': (
            _campo('client_id', 'Client ID', 'Google Auth Platform > Clients > tu cliente web'),
            _campo('client_secret', 'Client secret',
                   'Google Auth Platform > Clients. Google lo muestra una sola vez, al crear el cliente.',
                   secreto=True),
            _campo('project_id', 'ID del proyecto', 'Selector de proyectos de la consola, columna ID',
                   grupo='proyecto', patron=_PROYECTO_GOOGLE,
                   formato='Usa el ID del proyecto: de 6 a 30 minúsculas, números o guiones, empezando por una letra.'),
        ),
        'tramites': (
            _tramite('api_habilitada', 'YouTube Data API v3 habilitada', 'hecho',
                     'API Library del proyecto > YouTube Data API v3 > Enable.'),
            _tramite('marca', 'Marca de la app configurada', 'hecho',
                     'Google Auth Platform > Branding: nombre sin "YouTube" ni "Google", correo de soporte, logo, '
                     'página principal, política de privacidad, condiciones y dominio autorizado.'),
            _tramite('permiso_youtube', 'Permiso youtube.force-ssl añadido', 'hecho',
                     'Google Auth Platform > Data Access > Add or remove scopes: '
                     'https://www.googleapis.com/auth/youtube.force-ssl.'),
            _tramite('urls_registradas', 'URI de redirección y dominio autorizado registrados', 'hecho',
                     'Google Auth Platform > Clients (Authorized redirect URIs) y Branding '
                     '(Authorized domains).'),
            _tramite('usuarios_prueba', 'Usuarios de prueba añadidos (solo en modo de prueba)', 'hecho',
                     'Google Auth Platform > Audience > Test users: hasta 100 cuentas de Google. En modo de prueba '
                     'el acceso vence a los 7 días.', obligatorio=False),
            PRUEBA_MANUAL,
            _tramite('app_publicada', 'App publicada en producción', 'hecho',
                     'Google Auth Platform > Audience > Publishing status: In production.'),
            _tramite('verificacion_app', 'Verificación de la app de Google aprobada', 'revision',
                     'Google Auth Platform > Verification Center, con el video y los textos de la Guía. Sin ella '
                     'sale la pantalla de "app no verificada" y hay un tope de 100 usuarios nuevos.'),
            _tramite('auditoria_cuota', 'Ampliación de cuota aprobada', 'revision',
                     'Solo si 10.000 unidades o 100 subidas diarias no alcanzan: exige la auditoría de '
                     'cumplimiento de YouTube.', obligatorio=False),
        ),
        'datos': (
            _dato('dominio', 'Dominio autorizado', 'Google Auth Platform > Branding > Authorized domains',
                  tipo='dominio',
                  nota='Google pide el dominio principal: si el sitio vive en un subdominio, escribe '
                       'solo el dominio registrado.'),
            _dato('sitio', 'Página principal de la app', 'Google Auth Platform > Branding > App home page',
                  '/'),
            _dato('privacidad', 'URL de la política de privacidad',
                  'Google Auth Platform > Branding > App privacy policy', '/privacidad/'),
            _dato('terminos', 'URL de las condiciones del servicio',
                  'Google Auth Platform > Branding > App ToS', '/terminosycondiciones/'),
            _dato('oauth', 'URI de redirección autorizado',
                  'Google Auth Platform > Clients > Authorized redirect URIs', '/youtube/oauth/callback/'),
            _dato('webhook', 'URL del webhook', 'No aplica', tipo='nota',
                  nota='Subir videos a YouTube no usa webhook: no hay ninguna URL que registrar.'),
        ),
        'manual': (
            'En API Library, que YouTube Data API v3 aparezca habilitada.',
            'En Google Auth Platform > Clients, que el cliente web tenga la URI de redirección de '
            'esta pantalla.',
            'En Data Access, que esté añadido https://www.googleapis.com/auth/youtube.force-ssl.',
            'En Audience, el estado de publicación ("Testing" con tus usuarios de prueba o "In production").',
            'En el perfil normal, Ajustes > Sesiones · YouTube > "Conectar": Google pide el permiso de YouTube, '
            'eliges el canal y vuelves con el canal conectado. Después mira Publicaciones > YouTube, sube un '
            'video privado y responde un comentario.',
        ),
        'revision': {
            'uso': ('MensajerIA is a CRM for marketing teams. A channel owner connects their YouTube channel with '
                    'OAuth to see their own videos and Shorts, upload videos they choose (they pick the privacy '
                    'status, declare made-for-kids, altered or synthetic content and paid product placement '
                    'before each upload), and read and reply to comments on their videos as the channel. '
                    'youtube.force-ssl is the narrowest scope that covers uploading and replying to comments. '
                    'Every action is started by the user; nothing is published or replied automatically. Tokens '
                    'are stored encrypted and are revoked with Google when the user disconnects.'),
            'video': (
                'El sitio público, la política de privacidad y las condiciones (con el enlace a los Términos de '
                'YouTube).',
                'Inicio de sesión en MensajerIA y Ajustes > Sesiones · YouTube > "Conectar".',
                'La pantalla de consentimiento de Google en inglés, con el nombre de la app y el permiso de '
                'YouTube, y la elección del canal.',
                'La vuelta a MensajerIA con el canal conectado.',
                'Publicaciones > YouTube: los videos en Videos y los Shorts en Reels.',
                'Subir video: privacidad, "hecho para niños", contenido sintético, promoción pagada y el aviso '
                'legal; después el video en YouTube Studio.',
                'Comentarios > YouTube: leer un comentario y responderlo como el canal.',
                'Desconectar el canal (revoca el acceso ante Google).',
            ),
        },
        'guia': 'seguridad/conexiones/_guia_youtube.html',
    },
}

SUSCRIPCIONES_META = (
    ('whatsapp_business_account', 'Webhook de WhatsApp', '/whatsapp/meta_webhook/', (), True),
    ('instagram', 'Webhook de Instagram', '/instagram/webhook/', ('/whatsapp/instagram_webhook/',), False),
    ('page', 'Webhook de Messenger', '/facebook/webhook/', ('/whatsapp/messenger_webhook/',), False),
)
SI, NO, SIN_COMPROBAR = 'si', 'no', 'sin_comprobar'
TEXTO_FUNCIONA = {SI: 'Funciona: Sí', NO: 'Funciona: No', SIN_COMPROBAR: 'No se pudo comprobar'}
SIN_CUENTA = 'Para probarla, conecta una cuenta primero.'
SIN_PROBAR = 'Todavía no se probó.'
FRENO_PRUEBA_SEG = 15
URL_TOKEN = {'youtube': 'https://oauth2.googleapis.com/token',
             'linkedin': 'https://www.linkedin.com/oauth/v2/accessToken'}
SECRETO_SIN_COMPROBAR = 'Funciona: Sí con las cuentas actuales; la clave secreta no se comprobó'
CODIGO_INVENTADO = 'prueba-de-conexion-codigo-invalido'
PRUEBA_AUTOMATICA = {
    'meta': 'Comprueba con Meta que los datos de la app son correctos y que la app está preparada para recibir los '
            'mensajes nuevos. Solo revisa: no cambia nada en la app.',
    'tiktok': 'Comprueba con TikTok que los datos de la app de mensajes son correctos y que la app está preparada '
              'para recibir los mensajes nuevos. Solo revisa la app de mensajes y no cambia nada.',
    'linkedin': 'Comprueba con LinkedIn que el Client ID y el secreto son correctos, sin entrar a ninguna cuenta. '
                'Después lee los datos de una cuenta conectada, primero una de la administración; si no puede renovar '
                'su acceso, esa cuenta queda marcada para que la vuelvas a conectar. No publica nada.',
    'youtube': 'Comprueba con Google que el Client ID y el secreto son correctos, sin entrar a ninguna cuenta. '
               'Después lee los datos de una cuenta de YouTube conectada, primero una de la administración, y gasta '
               'una parte mínima del límite diario de YouTube; si no puede renovar su acceso, esa cuenta queda '
               'marcada para que la vuelvas a conectar. No publica nada.',
}


def _clave(red, nombre):
    return f'{PREFIJO}{red}_{nombre}'


def _texto(valor, maximo):
    """Texto de una línea, sin caracteres de control, recortado a `maximo`."""
    limpio = ''.join(c if c.isprintable() else ' ' for c in str(valor or ''))
    return ' '.join(limpio.split())[:maximo]


def _fecha(valor):
    try:
        return date.fromisoformat(str(valor or ''))
    except ValueError:
        return None


def _momento(valor):
    try:
        return datetime.fromisoformat(str(valor or ''))
    except ValueError:
        return None


def _json(filas, clave):
    try:
        dato = json.loads(filas.get(clave) or '{}')
    except (TypeError, ValueError):
        return {}
    return dato if isinstance(dato, dict) else {}


def _descifrar(crudo):
    """(texto, legible). No es legible si el cifrado ya no abre (cambió la clave del sitio)."""
    from core.crypto import decrypt_text
    if not crudo:
        return '', True
    texto = decrypt_text(crudo) or ''
    if texto.startswith('gAAAAA') and len(texto) > 50:
        return '', False
    return texto, True


def _ultimos(secreto):
    return secreto[-4:] if len(secreto or '') >= 12 else ''


def _filas():
    """{clave: valor} de todas las filas `conexion_*` activas, en una sola consulta."""
    from seguridad.models import ParametroSistema
    consulta = ParametroSistema.objects.filter(clave__startswith=PREFIJO, status=True)
    return dict(consulta.values_list('clave', 'valor'))


def _guardar_fila(clave, valor, etiqueta):
    from seguridad.models import ParametroSistema
    fila = ParametroSistema.objects.filter(clave=clave).first() or ParametroSistema(clave=clave)
    fila.etiqueta = etiqueta[:150]
    fila.descripcion = 'Lo administra /seguridad/conexiones/. No lo edites a mano.'
    fila.grupo, fila.tipo, fila.editable, fila.status = 'general', 'texto', False, True
    fila.valor = valor
    fila.save()


def _leer():
    """(filas, credenciales de Meta) dentro de un punto de guardado.

    Así un fallo de lectura no deja abortada la transacción de la petición (ATOMIC_REQUESTS).
    """
    with transaction.atomic():
        return _filas(), _meta_actual()


def _meta_actual():
    """(fila, app_id, app_secret, origen) con la misma precedencia que `meta.credenciales`."""
    from seguridad.models import Configuracion, CredencialMetaApp
    fila = None
    confi = Configuracion.get_instancia()
    if confi and confi.pk:
        fila = CredencialMetaApp.objects.filter(configuracion=confi).first()
    if fila and fila.app_id:
        return fila, str(fila.app_id), fila.app_secret or '', 'pantalla'
    return (fila, getattr(settings, 'META_APP_ID', '') or '', getattr(settings, 'META_APP_SECRET', '') or '',
            'servidor')


def base_publica():
    """Dirección pública https del sitio según la configuración, o '' si no es válida."""
    for nombre in ('URL_GENERAL', 'BASE_URL_PRODUCCION'):
        base = str(getattr(settings, nombre, '') or '').strip().rstrip('/')
        try:
            partes = urlsplit(base)
            valida = (partes.scheme == 'https' and bool(partes.hostname) and '@' not in partes.netloc
                      and not partes.path and not partes.query and not partes.fragment)
        except ValueError:
            valida = False
        if valida:
            return base
    return ''


def _ruta_activa(ruta):
    """True si el sistema ya atiende esa ruta; False si está reservada para una fase posterior."""
    try:
        resolve(ruta)
        return True
    except Resolver404:
        return False


def credenciales_de(clave, filas=None):
    """Credenciales de plataforma de una red CON los secretos en claro.

    Solo para código del servidor que llama a la API de la red. Nunca pases el resultado a una
    plantilla, a un JSON de respuesta ni a un registro.
    """
    if clave == 'meta':
        _fila, app_id, app_secret, _origen = _meta_actual()
        return {'app_id': app_id, 'app_secret': app_secret}
    definicion = _DEFINICION.get(clave)
    if not definicion:
        return {}
    filas = _filas() if filas is None else filas
    datos = {}
    for campo in definicion['campos']:
        crudo = filas.get(_clave(clave, campo['nombre'])) or ''
        datos[campo['nombre']] = _descifrar(crudo)[0] if campo['secreto'] else crudo
    return datos


FORMATO_CONFIG_ID = 'El Config ID son solo números (de 5 a 25).'
CONFIGS_LOGIN = (('config_paginas', 'Config ID de páginas e Instagram'), ('config_anuncios', 'Config ID de anuncios'))


def configs_login_meta(filas=None):
    """{'config_paginas', 'config_anuncios'} tal como están guardados ('' si falta)."""
    filas = _filas() if filas is None else filas
    return {nombre: (filas.get(_clave('meta', nombre)) or '').strip() for nombre, _etiqueta in CONFIGS_LOGIN}


def config_login_meta(para, filas=None):
    """Config ID de Facebook Login for Business para 'paginas' o 'anuncios' ('' si falta). Anuncios sin el suyo usa el
    de páginas. Los carga la pestaña Meta › Credenciales (`guardar_config_login_meta`)."""
    guardados = configs_login_meta(filas)
    if para == 'anuncios':
        return guardados['config_anuncios'] or guardados['config_paginas']
    return guardados['config_paginas']


def config_id_valido(valor):
    return not valor or bool(_APP_META.fullmatch(valor))


def guardar_config_login_meta(paginas, anuncios):
    """Guarda los Config ID de páginas e Instagram y de anuncios. Vacío los borra. Devuelve los que cambiaron."""
    guardados = configs_login_meta()
    cambios = []
    for (nombre, etiqueta), valor in zip(CONFIGS_LOGIN, (paginas, anuncios)):
        valor = (valor or '').strip()
        if not config_id_valido(valor):
            raise ErrorDeValidacion({nombre: FORMATO_CONFIG_ID})
        if valor != guardados[nombre]:
            _guardar_fila(_clave('meta', nombre), valor, f'Conexión Meta: {etiqueta}')
            cambios.append(nombre)
    return cambios


def red_disponible(clave):
    """True si la red tiene completas sus credenciales de plataforma. No llama a la red ni lanza."""
    try:
        with transaction.atomic():
            datos = credenciales_de(clave)
        if clave == 'meta':
            return bool(datos.get('app_id') and datos.get('app_secret'))
        obligatorios = [c['nombre'] for c in _DEFINICION.get(clave, {}).get('campos', ())
                        if c['grupo'] == 'principal']
        return bool(obligatorios) and all(datos.get(nombre) for nombre in obligatorios)
    except Exception as ex:
        logger.warning('conexiones: no se pudo leer la disponibilidad de %s (%s)', clave, type(ex).__name__)
        return False


REDES_OAUTH_MODAL = (
    ('youtube', 'YouTube', 'fab fa-youtube', '/youtube/sesiones/'),
    ('linkedin', 'LinkedIn', 'fab fa-linkedin', '/linkedin/sesiones/'),
)


def redes_oauth_modal():
    """YouTube y LinkedIn en el modal «Enlazar una cuenta nueva»: con enlace a su pantalla si la plataforma ya tiene sus
    credenciales; si no, «Próximamente» sin enlace (pedido del dueño del 2026-12-04)."""
    return [{'clave': clave, 'nombre': nombre, 'icono': icono, 'url': url if red_disponible(clave) else ''}
            for clave, nombre, icono, url in REDES_OAUTH_MODAL]


def redes_configuradas(oauth=None):
    """Claves de la plataforma con sus credenciales completas (Meta y TikTok) más las redes de OAuth listas (`oauth`, de
    `listas_para_conectar`). Con esto el perfil cliente ve solo las redes que el administrador configuró
    (`redes.habilitadas_por_el_administrador`). No llama a las redes ni lanza."""
    listas = {clave for clave, estado in (oauth or {}).items() if estado.get('lista')}
    return listas | {clave for clave in ('meta', 'tiktok') if red_disponible(clave)}


def red_habilitada(clave):
    """True si el administrador habilitó y configuró la red `clave` (de `seguridad/redes.py`): su interruptor de
    Configuración del sitio encendido, si tiene, y las credenciales de la plataforma completas, si las usa
    (`redes.CREDENCIAL_DE_RED`). Es la regla de `redes.habilitadas_por_el_administrador` para el servidor. No llama a la
    red ni lanza: si algo falla, False."""
    from seguridad.redes import CREDENCIAL_DE_RED, POR_CLAVE
    try:
        canal = POR_CLAVE[clave]['canal']
        if canal:
            from seguridad.models import Configuracion
            from whatsapp.view_sesiones import canales_activos
            if not canales_activos(Configuracion.get_instancia()).get(canal):
                return False
        credencial = CREDENCIAL_DE_RED.get(clave)
        return credencial is None or red_disponible(credencial)
    except Exception as ex:
        logger.warning('conexiones: no se pudo revisar si %s está habilitada (%s)', clave, type(ex).__name__)
        return False


def aviso_red_no_habilitada(usuario, clave):
    """'' si `usuario` puede iniciar la conexión de la red `clave`; si no, el aviso que se le muestra. Lo piden las
    vistas que inician una conexión (OAuth, QR, alta manual o por token): quien no es superusuario solo conecta las
    redes que el administrador habilitó y configuró (propuestas/modelo_perfiles.md). El superusuario sigue pudiendo."""
    if getattr(usuario, 'is_superuser', False) or red_habilitada(clave):
        return ''
    from seguridad.redes import AVISO_NO_HABILITADA, POR_CLAVE
    return AVISO_NO_HABILITADA.format(nombre=POR_CLAVE[clave]['nombre'])


def listas_para_conectar(redes):
    """{clave: {'vista', 'lista'}} de las redes que se conectan por OAuth (`oauth` en seguridad/redes.py).

    `vista`: el sistema ya atiende su ruta de inicio de OAuth. `lista`: además, la plataforma tiene sus
    credenciales completas (`red_disponible`). Lo usa el paso "Conectar una red". Sin llamadas externas
    y sin leer credenciales de una red cuya ruta todavía no existe; no lanza.
    """
    estado = {}
    for red in redes:
        try:
            vista = _ruta_activa(red['oauth'])
        except Exception as ex:
            logger.warning('conexiones: no se pudo revisar la ruta de %s (%s)', red['clave'], type(ex).__name__)
            vista = False
        estado[red['clave']] = {'vista': vista, 'lista': vista and red_disponible(red['clave'])}
    return estado


def _valor_recibido(datos, nombre):
    valor = datos.get(nombre)
    return valor.strip() if isinstance(valor, str) else ''


def guardar_credenciales(clave, datos):
    """Valida y guarda las credenciales de una red propia. Devuelve los campos que cambiaron.

    Un secreto vacío conserva el guardado (salvo que ya no se pueda descifrar); para cambiarlo
    se escribe el nuevo. Al cambiar cualquier dato, la comprobación anterior deja de valer.
    """
    definicion = _DEFINICION.get(clave)
    if not definicion or not definicion['campos']:
        raise ErrorDeValidacion({'red': 'Esta red no guarda sus credenciales en esta pantalla.'})
    from core.crypto import encrypt_text
    filas = _filas()
    errores, nuevos = {}, {}
    for grupo in definicion['grupos']:
        campos = [c for c in definicion['campos'] if c['grupo'] == grupo['clave']]
        recibidos = {c['nombre']: _valor_recibido(datos, c['nombre']) for c in campos}
        guardados = {c['nombre']: filas.get(_clave(clave, c['nombre'])) or '' for c in campos}
        if not (grupo['obligatorio'] or any(recibidos.values()) or any(guardados.values())):
            continue
        for campo in campos:
            nombre, valor = campo['nombre'], recibidos[campo['nombre']]
            if not valor:
                if not (campo['secreto'] and guardados[nombre]):
                    errores[nombre] = f"Escribe el dato «{campo['etiqueta']}»."
                elif not _descifrar(guardados[nombre])[1]:
                    errores[nombre] = 'El secreto guardado ya no se puede leer. Pega el vigente de la consola.'
                continue
            if not campo['patron'].fullmatch(valor):
                errores[nombre] = campo['formato']
            elif campo['secreto'] and valor.startswith('gAAAAA'):
                errores[nombre] = 'Ese valor parece un secreto ya cifrado. Copia el secreto de la consola.'
            elif campo['secreto']:
                nuevos[nombre] = encrypt_text(valor)
            elif valor != guardados[nombre]:
                nuevos[nombre] = valor
    if errores:
        raise ErrorDeValidacion(errores)
    etiquetas = {c['nombre']: c['etiqueta'] for c in definicion['campos']}
    for nombre, valor in nuevos.items():
        _guardar_fila(_clave(clave, nombre), valor, f"Conexión {definicion['nombre']}: {etiquetas[nombre]}")
    if nuevos and filas.get(_clave(clave, 'prueba')):
        _guardar_fila(_clave(clave, 'prueba'), '', f"Conexión {definicion['nombre']}: última comprobación")
    return sorted(nuevos)


def guardar_tramite(clave, tramite, estado, fecha, nota):
    """Guarda la marca manual de un trámite. Devuelve (nombre del trámite, texto del estado). `nota` None conserva la
    guardada (la casilla de la pestaña Estado de Meta no tiene nota)."""
    definicion = _DEFINICION.get(clave) or {}
    definido = next((t for t in definicion.get('tramites', ()) if t['clave'] == tramite), None)
    if not definido:
        raise ErrorDeValidacion({'tramite': 'Ese trámite no existe en esta red.'})
    opciones = dict(OPCIONES_TRAMITE[definido['tipo']])
    errores = {}
    if estado not in opciones:
        errores['estado'] = 'Elige un estado de la lista.'
    fecha = fecha.strip() if isinstance(fecha, str) else ''
    if fecha:
        dia = _fecha(fecha)
        if not dia or dia.year < 2015:
            errores['fecha'] = 'Escribe una fecha válida.'
        elif dia > date.today():
            errores['fecha'] = 'La fecha no puede ser posterior a hoy.'
    if nota is None:
        nota = _json(_filas(), _clave(clave, 'tramite_' + tramite)).get('nota') or ''
    nota = nota if isinstance(nota, str) else ''
    if len(nota) > LARGO_NOTA * 4 or len(_texto(nota, LARGO_NOTA + 1)) > LARGO_NOTA:
        errores['nota'] = f'La nota admite hasta {LARGO_NOTA} caracteres.'
    if errores:
        raise ErrorDeValidacion(errores)
    if estado == PENDIENTE:
        fecha = ''
    elif not fecha:
        fecha = date.today().isoformat()
    dato = {'estado': estado, 'fecha': fecha, 'nota': _texto(nota, LARGO_NOTA),
            'actualizado': datetime.now().isoformat(timespec='seconds')}
    _guardar_fila(_clave(clave, 'tramite_' + tramite), json.dumps(dato, ensure_ascii=False),
                  f"Conexión {definicion['nombre']}: {definido['nombre']}")
    return definido['nombre'], opciones[estado]


def _paso(texto, estado, detalle=''):
    return {'texto': texto, 'estado': estado, 'detalle': _texto(detalle, LARGO_VISIBLE * 2)}


def _consultar(url, parametros):
    """GET de solo lectura. Devuelve (estado HTTP, JSON o None, fallo) sin exponer nunca la URL."""
    import requests
    try:
        respuesta = requests.get(url, params=parametros, timeout=TIEMPO_MAXIMO, allow_redirects=False,
                                 headers={'Accept': 'application/json'})
    except requests.Timeout:
        return None, None, 'tiempo'
    except requests.RequestException:
        return None, None, 'red'
    try:
        cuerpo = respuesta.json()
    except ValueError:
        cuerpo = None
    return respuesta.status_code, cuerpo, ''


def _error_meta(estado, cuerpo):
    error = cuerpo.get('error') if isinstance(cuerpo, dict) else None
    codigo = error.get('code') if isinstance(error, dict) else None
    if not isinstance(codigo, int) or isinstance(codigo, bool):
        codigo = None
    if codigo == 190:
        return 'Meta rechazó el identificador o el secreto de la app (error 190). Revísalos en App settings > Basic.'
    if codigo in (4, 17, 613):
        return f'Meta limitó las consultas de la app (error {codigo}). Espera unos minutos y vuelve a probar.'
    if codigo == 2 or (estado or 0) >= 500:
        return 'Meta tuvo un fallo temporal. Vuelve a probar en unos minutos.'
    if codigo == 10:
        return 'La app no tiene permiso para esta consulta (error 10).'
    if codigo is not None:
        return f'Meta respondió con el error {codigo}. Revisa el identificador y el secreto de la app.'
    return f'Meta respondió con el estado HTTP {estado}. Revisa el identificador y el secreto de la app.'


def _paso_webhook(nombre, registrada, activa, base, ruta, anteriores, obligatorio, campos=''):
    """Compara la URL que la red tiene registrada con la del sitio."""
    sin_registro = 'falta' if obligatorio else 'aviso'
    if not base:
        return _paso(nombre, 'aviso', 'No se pudo comparar: el sitio no tiene una dirección https configurada.')
    if not registrada:
        return _paso(nombre, sin_registro, f'No está registrado en la app. La URL es {base}{ruta}')
    if registrada == base + ruta:
        if activa is False:
            return _paso(nombre, sin_registro, 'Está registrado, pero la red lo tiene inactivo.')
        return _paso(nombre, 'ok', 'Registrado con la URL de este sitio.' + (f' Campos: {campos}.' if campos else ''))
    if registrada in [base + anterior for anterior in anteriores]:
        return _paso(nombre, 'ok', 'Registrado con la ruta anterior, que sigue funcionando. Cámbiala por '
                                   f'{base}{ruta} cuando puedas.')
    return _paso(nombre, sin_registro, f'La red lo envía a otra dirección: {_texto(registrada, LARGO_VISIBLE)}')


def _probar_meta(filas):
    _fila, app_id, app_secret, _origen = _meta_actual()
    titulo = 'Identificador y secreto de la app'
    if not (app_id and app_secret):
        return False, [_paso(titulo, 'falta', 'Falta el identificador o el secreto de la app.')]
    if not _APP_META.fullmatch(app_id):
        return False, [_paso(titulo, 'falta', 'El identificador de la app debe tener solo números.')]
    from meta.urls import build_graph_url
    estado, cuerpo, fallo = _consultar(build_graph_url(f'/{app_id}/subscriptions'),
                                       {'access_token': f'{app_id}|{app_secret}'})
    if fallo:
        return False, [_paso(titulo, 'falta', FALLO_DE_RED[fallo])]
    if estado != 200 or cuerpo is None:
        return False, [_paso(titulo, 'falta', _error_meta(estado, cuerpo))]
    pasos = [_paso(titulo, 'ok', 'Meta aceptó el identificador y el secreto de la app.')]
    lista = cuerpo.get('data') if isinstance(cuerpo, dict) else cuerpo
    registradas = {str(s.get('object')): s for s in (lista if isinstance(lista, list) else [])
                   if isinstance(s, dict)}
    base = base_publica()
    for objeto, nombre, ruta, anteriores, obligatorio in SUSCRIPCIONES_META:
        suscripcion = registradas.get(objeto) or {}
        campos = [c.get('name') if isinstance(c, dict) else c for c in (suscripcion.get('fields') or [])
                  if isinstance(c, (dict, str))]
        pasos.append(_paso_webhook(
            nombre, str(suscripcion.get('callback_url') or '').strip(), suscripcion.get('active'), base,
            ruta, anteriores, obligatorio, ', '.join(_texto(c, 40) for c in campos[:8] if c)))
    return True, pasos


def _probar_tiktok(filas):
    datos = credenciales_de('tiktok', filas)
    titulo = 'App ID y Secret de TikTok API for Business'
    if not (datos.get('business_app_id') and datos.get('business_secret')):
        return False, [_paso(titulo, 'falta', 'Carga el App ID y el Secret de la app de mensajería para probar.')]
    estado, cuerpo, fallo = _consultar(URL_TIKTOK_WEBHOOK, {
        'app_id': datos['business_app_id'], 'secret': datos['business_secret'], 'event_type': 'DIRECT_MESSAGE'})
    if fallo:
        return False, [_paso(titulo, 'falta', FALLO_DE_RED[fallo])]
    codigo = cuerpo.get('code') if isinstance(cuerpo, dict) else None
    if estado != 200 or str(codigo) != '0':
        if isinstance(codigo, int) and not isinstance(codigo, bool):
            return False, [_paso(titulo, 'falta', f'TikTok no aceptó el App ID o el Secret (código {codigo}).')]
        return False, [_paso(titulo, 'falta', f'TikTok respondió algo inesperado (estado HTTP {estado}).')]
    pasos = [_paso(titulo, 'ok', 'TikTok aceptó el App ID y el Secret.')]
    registro = cuerpo.get('data') if isinstance(cuerpo.get('data'), dict) else {}
    pasos.append(_paso_webhook('Webhook de mensajes directos', str(registro.get('callback_url') or '').strip(),
                               None, base_publica(), '/tiktok/webhook/', ('/whatsapp/tiktok_webhook/',), False))
    return True, pasos


def _clase_de_respuesta(clave, estado, cuerpo):
    """'ok', 'falta_cliente', 'falta_retorno' o '' (no concluyente) de la respuesta del endpoint de token a un código
    inventado. Google: `invalid_grant` dice que autenticó el cliente; `invalid_client`, que no (RFC 6749, § 5.2).
    LinkedIn: `invalid_grant` o `invalid_request` con "authorization code not found" dicen que aceptó el cliente;
    `invalid_client` o `invalid_client_id`, que no."""
    error = str(cuerpo.get('error') or '').lower()
    descripcion = str(cuerpo.get('error_description') or '').lower()
    if error in ('invalid_client', 'invalid_client_id', 'unauthorized_client'):
        return 'falta_cliente'
    if error == 'invalid_grant':
        return 'ok'
    if clave == 'youtube' and error == 'redirect_uri_mismatch':
        return 'falta_retorno'
    if clave == 'linkedin' and error == 'invalid_request' and 'authorization code not found' in descripcion:
        return 'ok'
    return ''


def _paso_secreto(clave, datos):
    """(paso, secreto comprobado). Comprobación indirecta del Client ID y el secreto: canjea un código inventado en el
    endpoint de token de la red (`URL_TOKEN`). No crea nada: el código no existe. El secreto solo cuenta como
    comprobado si la respuesta es concluyente (`_clase_de_respuesta`)."""
    import requests
    from whatsapp.cuentas_oauth import ErrorRed, url_retorno
    nombre = _DEFINICION[clave]['nombre'] if clave == 'linkedin' else 'Google'
    titulo = f'Client ID y secreto aceptados por {nombre} (comprobación indirecta)'
    try:
        retorno = url_retorno(clave)
    except ErrorRed as error:
        return _paso(titulo, 'aviso', error.mensaje), False
    try:
        respuesta = requests.post(URL_TOKEN[clave], timeout=TIEMPO_MAXIMO, allow_redirects=False, data={
            'grant_type': 'authorization_code', 'code': CODIGO_INVENTADO, 'redirect_uri': retorno,
            'client_id': datos['client_id'], 'client_secret': datos['client_secret']})
    except requests.Timeout:
        return _paso(titulo, 'aviso', FALLO_DE_RED['tiempo']), False
    except requests.RequestException:
        return _paso(titulo, 'aviso', FALLO_DE_RED['red']), False
    try:
        cuerpo = respuesta.json()
    except ValueError:
        cuerpo = {}
    clase = _clase_de_respuesta(clave, respuesta.status_code, cuerpo if isinstance(cuerpo, dict) else {})
    if clase == 'ok':
        return _paso(titulo, 'ok', f'{nombre} autenticó el Client ID y el secreto y rechazó el código de prueba, como '
                                   'se esperaba.'), True
    if clase == 'falta_cliente':
        return _paso(titulo, 'falta',
                     f'{nombre} no aceptó el Client ID o el secreto. Revísalos en Credenciales.'), False
    if clase == 'falta_retorno':
        return _paso(titulo, 'falta', 'La URL de retorno no está registrada en el cliente. Cópiala de "Datos para la '
                                      'consola".'), False
    return _paso(titulo, 'aviso', f'{nombre} respondió sin un error concluyente (estado HTTP {respuesta.status_code}): '
                                  'la clave secreta no se comprobó.'), False


def _paso_cuenta_oauth(clave):
    """(paso, hay cuenta). Consulta de solo lectura con una cuenta ya conectada (`comprobar()` del servicio de la red).
    Usa primero una cuenta de la administración y, si no hay, la de un cliente, y lo dice en el texto. Antes renueva su
    acceso si hace falta: si la red rechaza la renovación, esa cuenta queda marcada para reconectar, como en el uso
    normal."""
    from seguridad.perfiles import es_administrador_plataforma
    from whatsapp.cuentas_oauth import ErrorRed, enmascarar, modulo, token_vigente
    from whatsapp.models import ConfigOAuthRed
    titulo = 'Consulta de solo lectura con una cuenta conectada'
    candidatas = [c for c in (ConfigOAuthRed.objects.filter(red=clave, status=True, sesion__status=True,
                                                            sesion__activo=True)
                              .select_related('sesion__usuario').order_by('-ultima_sincronizacion', '-pk')[:20])
                  if c.access_token]
    if not candidatas:
        return _paso(titulo, 'aviso', SIN_CUENTA), False
    config = next((c for c in candidatas if c.sesion.usuario and es_administrador_plataforma(c.sesion.usuario)),
                  candidatas[0])
    propia = bool(config.sesion.usuario and es_administrador_plataforma(config.sesion.usuario))
    cuenta = _texto(config.cuenta_nombre or config.sesion.nombre or config.cuenta_id, 80)
    con = f"Se probó con la cuenta «{cuenta}»{' de la administración' if propia else ', de un cliente'}."
    try:
        token_vigente(config)
        servicio = modulo(clave, 'servicio')
        clase = servicio.ServicioLinkedIn if clave == 'linkedin' else servicio.ServicioYouTube
        datos = clase(config).comprobar()
    except ErrorRed as error:
        estado = 'falta' if error.reconectar or error.estado in (401, 403) else 'aviso'
        return _paso(titulo, estado, f'{enmascarar(error.mensaje)} {con}'), True
    except Exception as ex:
        logger.warning('conexiones: falló la consulta con la cuenta de %s (%s)', clave, type(ex).__name__)
        return _paso(titulo, 'aviso', f'No se pudo completar la consulta. Vuelve a probar en unos minutos. {con}'), True
    que = 'la página' if clave == 'linkedin' else 'el canal'
    return _paso(titulo, 'ok', f"{_DEFINICION[clave]['nombre']} respondió con {que} "
                               f"«{_texto(datos.get('nombre'), 80)}». {con}"), True


def _probar_oauth(clave, filas):
    """LinkedIn y YouTube: (correcta, pasos, resultado, extra). Primero la comprobación indirecta del Client ID y el
    secreto en el endpoint de token; después la consulta con una cuenta conectada. Funciona si la cuenta responde y
    nada falla; si el secreto no se pudo comprobar, el Sí lo aclara (`secreto_comprobado`). Sin cuenta conectada no se
    puede afirmar que funciona."""
    datos = credenciales_de(clave, filas)
    titulo = 'Client ID y secreto de la app'
    if not (datos.get('client_id') and datos.get('client_secret')):
        return False, [_paso(titulo, 'falta', 'Carga el Client ID y el secreto para probar.')], NO, {}
    pasos = [_paso(titulo, 'ok', 'Están cargados.')]
    secreto, comprobado = _paso_secreto(clave, datos)
    cuenta, _hay = _paso_cuenta_oauth(clave)
    pasos += [secreto, cuenta]
    extra = {'secreto_comprobado': comprobado}
    if any(p['estado'] == 'falta' for p in pasos):
        return False, pasos, NO, extra
    if cuenta['estado'] == 'ok':
        return True, pasos, SI, extra
    return False, pasos, SIN_COMPROBAR, extra


_PRUEBAS = {'meta': _probar_meta, 'tiktok': _probar_tiktok,
            'linkedin': lambda filas: _probar_oauth('linkedin', filas),
            'youtube': lambda filas: _probar_oauth('youtube', filas)}


def _resultado_de(correcta, pasos):
    """Meta y TikTok: Sí si la prueba pasó; no se pudo comprobar si la red no respondió; No en otro caso."""
    if correcta:
        return SI
    de_red = set(FALLO_DE_RED.values())
    return SIN_COMPROBAR if any(p['detalle'] in de_red for p in pasos) else NO


def freno_de_prueba(clave):
    """True si pasaron FRENO_PRUEBA_SEG desde la última prueba de esa red (cerrojo propio, `cache.add`, el mismo
    freno que "Verificar ahora"). Si la caché falla, no frena."""
    from django.core.cache import cache
    try:
        return bool(cache.add(f'conexiones:freno:{clave}', 1, FRENO_PRUEBA_SEG))
    except Exception:
        return True


def calcular_prueba(clave, filas=None):
    """La comprobación de solo lectura contra la API de la red, sin guardarla: el resultado sin secretos."""
    if clave not in _PRUEBAS:
        raise ErrorDeValidacion({'red': 'Esta red no tiene una comprobación automática.'})
    salida = _PRUEBAS[clave](_filas() if filas is None else filas)
    correcta, pasos = salida[0], salida[1]
    funciona = salida[2] if len(salida) > 2 else _resultado_de(correcta, pasos)
    return {'ok': bool(correcta), 'fecha': datetime.now().isoformat(timespec='seconds'), 'pasos': pasos,
            'resultado': funciona, **(salida[3] if len(salida) > 3 else {})}


def guardar_prueba(clave, resultado):
    _guardar_fila(_clave(clave, 'prueba'), json.dumps(resultado, ensure_ascii=False),
                  f"Conexión {_DEFINICION[clave]['nombre']}: última comprobación")


def probar_conexion(clave):
    """Comprobación de solo lectura contra la API de la red. Guarda y devuelve el resultado, sin secretos."""
    resultado = calcular_prueba(clave)
    guardar_prueba(clave, resultado)
    return resultado


ID_NUMERICO = r'\d{5,25}'
URL_PERMISOS_APP = 'https://developers.facebook.com/apps/{app_id}/app-review/permissions/'
URL_VERIFICACION_NEGOCIO = 'https://business.facebook.com/settings/security?business_id={business_id}'
URL_PANEL_APP = 'https://developers.facebook.com/apps/{app_id}/dashboard/'


def enlaces_tech_provider(app_id, business_id):
    """Enlaces directos a Meta para revisar si la app ya puede ser Tech Provider, solo con ids numéricos."""
    app_id, business_id = str(app_id or '').strip(), str(business_id or '').strip()
    enlaces = []
    if re.fullmatch(ID_NUMERICO, app_id):
        enlaces.append({'texto': 'Ver permisos en Meta', 'url': URL_PERMISOS_APP.format(app_id=app_id)})
    if re.fullmatch(ID_NUMERICO, business_id):
        enlaces.append({'texto': 'Ver verificación del negocio',
                        'url': URL_VERIFICACION_NEGOCIO.format(business_id=business_id)})
    if re.fullmatch(ID_NUMERICO, app_id):
        enlaces.append({'texto': 'Ver la app en Meta', 'url': URL_PANEL_APP.format(app_id=app_id)})
    return enlaces


def _credenciales_meta(meta, filas=None):
    fila, app_id, app_secret, origen = meta
    token = (getattr(fila, 'system_user_token', '') or '') if fila else ''
    login = configs_login_meta(filas)
    campos = [
        {'nombre': 'app_id', 'etiqueta': 'App ID', 'secreto': False, 'valor': app_id, 'guardado': bool(app_id)},
        {'nombre': 'app_secret', 'etiqueta': 'App Secret', 'secreto': True, 'guardado': bool(app_secret),
         'legible': True, 'ultimos': _ultimos(app_secret)},
        {'nombre': 'config_id', 'etiqueta': 'Embedded Signup Config ID', 'secreto': False,
         'valor': (getattr(fila, 'config_id', '') or '') if fila else '',
         'guardado': bool(fila and fila.config_id)},
        {'nombre': 'config_paginas', 'etiqueta': 'Config ID de páginas e Instagram', 'secreto': False,
         'valor': login['config_paginas'], 'guardado': bool(login['config_paginas'])},
        {'nombre': 'config_anuncios', 'etiqueta': 'Config ID de anuncios', 'secreto': False, 'opcional': True,
         'valor': login['config_anuncios'], 'guardado': bool(login['config_anuncios'])},
        {'nombre': 'business_id', 'etiqueta': 'Business Manager ID', 'secreto': False, 'opcional': True,
         'valor': (getattr(fila, 'business_id', '') or '') if fila else '',
         'guardado': bool(fila and fila.business_id)},
        {'nombre': 'system_user_id', 'etiqueta': 'System User ID', 'secreto': False, 'opcional': True,
         'valor': (getattr(fila, 'system_user_id', '') or '') if fila else '',
         'guardado': bool(fila and fila.system_user_id)},
        {'nombre': 'system_user_token', 'etiqueta': 'System User Token', 'secreto': True, 'opcional': True,
         'guardado': bool(token), 'legible': True, 'ultimos': _ultimos(token)},
    ]
    for campo in campos:
        campo.update(documentacion('meta', campo['nombre']))
    flujos = _estado_datos_meta(campos)
    return {
        'editable': False, 'url_edicion': URL_CREDENCIAL_META, 'origen': origen, 'flujos': flujos,
        'cargados': sum(1 for campo in campos if campo['guardado']), 'total_datos': len(campos),
        'grupos': [{'clave': 'principal', 'titulo': 'App de Meta for Developers', 'obligatorio': True,
                    'descripcion': 'Se ven, se validan y se editan en esta pestaña.',
                    'campos': campos}],
        'alguna': bool(app_id or app_secret), 'completas': bool(app_id and app_secret), 'ilegible': False,
        'config_id': bool(fila and fila.config_id), 'tech_provider': bool(fila and fila.es_tech_provider),
        'tech_provider_enlaces': enlaces_tech_provider(app_id, (getattr(fila, 'business_id', '') or '') if fila else ''),
        'config_paginas': bool(login['config_paginas']), 'config_anuncios': bool(login['config_anuncios']),
        'modificada': (getattr(fila, 'fecha_modificacion', None) or getattr(fila, 'fecha_registro', None))
        if fila else None,
    }


def _estado_datos_meta(campos):
    """Agrega a cada campo de Meta su estado (Cargado, Falta, Opcional · sin cargar) y para qué sirve, y devuelve qué
    flujo de FLUJOS_META está listo. Solo mira si cada dato está guardado; nunca el valor."""
    guardado = {campo['nombre']: campo['guardado'] for campo in campos}
    etiqueta = {campo['nombre']: campo['etiqueta'] for campo in campos}
    base = set(FLUJOS_META[0]['datos'])
    necesarios = {dato for flujo in FLUJOS_META if flujo['obligatorio'] for dato in flujo['datos']
                  if isinstance(dato, str)}
    for campo in campos:
        nombre = campo['nombre']
        if campo['guardado']:
            estado = 'cargado'
        elif nombre in necesarios:
            estado = 'falta_base' if nombre in base else 'falta'
        else:
            estado = 'opcional'
        texto, insignia, icono = ESTADO_DATO[estado]
        campo.update({'estado': estado, 'estado_texto': texto, 'insignia': insignia, 'icono': icono,
                      'para_que': PARA_QUE_META[nombre], 'opcional': nombre not in necesarios})
    flujos = []
    for flujo in FLUJOS_META:
        faltan = []
        for dato in flujo['datos']:
            opciones = (dato,) if isinstance(dato, str) else dato
            if not any(guardado[opcion] for opcion in opciones):
                faltan.append(' o '.join(etiqueta[opcion] for opcion in opciones))
        estado = 'listo' if not faltan else ('falta' if flujo['obligatorio'] else 'opcional')
        if not faltan:
            detalle = ''
            if flujo['clave'] == 'anuncios' and not guardado['config_anuncios']:
                detalle = 'Usa el Config ID de páginas e Instagram.'
        else:
            lista = ', '.join(faltan[:-1]) + (' y ' if len(faltan) > 1 else '') + faltan[-1]
            detalle = ('Falta ' if flujo['obligatorio'] else 'Necesita ') + lista + '.'
        texto, icono = ESTADO_FLUJO[estado]
        flujos.append({'clave': flujo['clave'], 'nombre': flujo['nombre'], 'estado': estado, 'estado_texto': texto,
                       'icono': icono, 'detalle': detalle, 'faltan': faltan})
    return flujos


def _credenciales_propias(clave, filas):
    definicion = _DEFINICION[clave]
    grupos, alguna, completas, ilegible = [], False, True, False
    for grupo in definicion['grupos']:
        campos = []
        for campo in definicion['campos']:
            if campo['grupo'] != grupo['clave']:
                continue
            crudo = filas.get(_clave(clave, campo['nombre'])) or ''
            vista = {'nombre': campo['nombre'], 'etiqueta': campo['etiqueta'], 'donde': campo['donde'],
                     'secreto': campo['secreto'], 'formato': campo['formato'], 'guardado': bool(crudo),
                     'legible': True, **documentacion(clave, campo['nombre'])}
            if campo['secreto']:
                texto, vista['legible'] = _descifrar(crudo)
                vista['ultimos'] = _ultimos(texto)
                ilegible = ilegible or not vista['legible']
            else:
                vista['valor'] = crudo
            campos.append(vista)
        completo = all(c['guardado'] and c['legible'] for c in campos)
        alguna = alguna or any(c['guardado'] for c in campos)
        if grupo['obligatorio']:
            completas = completas and completo
        grupos.append({**grupo, 'campos': campos, 'completo': completo})
    return {'editable': True, 'url_edicion': '', 'origen': 'pantalla', 'grupos': grupos, 'alguna': alguna,
            'completas': completas, 'ilegible': ilegible}


def _tramites(clave, filas):
    salida = []
    for definido in _DEFINICION[clave]['tramites']:
        dato = _json(filas, _clave(clave, 'tramite_' + definido['clave']))
        opciones = OPCIONES_TRAMITE[definido['tipo']]
        estado = dato.get('estado') if dato.get('estado') in dict(opciones) else PENDIENTE
        salida.append({
            **definido, 'estado': estado, 'estado_texto': dict(opciones)[estado],
            'paso': ESTADO_DE_TRAMITE[estado], 'insignia': INSIGNIA_PASO[ESTADO_DE_TRAMITE[estado]],
            'opciones': opciones,
            'fecha': _fecha(dato.get('fecha')), 'nota': _texto(dato.get('nota'), LARGO_NOTA),
            'actualizado': _momento(dato.get('actualizado')), **documentacion(clave, definido['clave'], tramite=True),
        })
    return salida


def _ultima_prueba(clave, filas, modificada=None):
    dato = _json(filas, _clave(clave, 'prueba'))
    momento = _momento(dato.get('fecha'))
    if not momento:
        return None
    pasos = []
    for paso in (dato.get('pasos') or []):
        if isinstance(paso, dict):
            estado = paso.get('estado') if paso.get('estado') in TEXTO_PASO else 'aviso'
            pasos.append({'texto': _texto(paso.get('texto'), LARGO_VISIBLE), 'estado': estado,
                          'estado_texto': TEXTO_PASO[estado], 'insignia': INSIGNIA_PASO[estado],
                          'detalle': _texto(paso.get('detalle'), LARGO_VISIBLE * 2)})
    vencida = bool(modificada and modificada.replace(tzinfo=None) > momento)
    resultado = dato.get('resultado') if dato.get('resultado') in TEXTO_FUNCIONA else (SI if dato.get('ok') else NO)
    fallido = next((p for p in pasos if p['estado'] == 'falta'), None)
    pendiente = next((p for p in pasos if p['estado'] == 'aviso'), None)
    falta = (fallido['detalle'] or fallido['texto']) if fallido else ''
    motivo = pendiente['detalle'] if resultado == SIN_COMPROBAR and pendiente else ''
    texto = SECRETO_SIN_COMPROBAR if resultado == SI and dato.get('secreto_comprobado') is False else \
        TEXTO_FUNCIONA[resultado]
    return {'ok': bool(dato.get('ok')), 'fecha': momento, 'pasos': pasos, 'vencida': vencida, 'resultado': resultado,
            'funciona_texto': texto, 'falta': falta, 'motivo': motivo,
            'doc_url': _doc_de_falla(clave, fallido) if resultado == NO else ''}


def _doc_de_falla(clave, paso):
    """Documentación del punto que falló: la de la URL de retorno si el problema es esa URL; si no, la de la primera
    credencial de la red."""
    texto = str((paso or {}).get('detalle', '')).lower()
    if 'url de retorno' in texto:
        return documentacion(clave, 'urls_registradas', tramite=True)['doc_url']
    primera = {'meta': 'app_id', 'tiktok': 'business_app_id', 'linkedin': 'client_id', 'youtube': 'client_id'}
    return documentacion(clave, primera.get(clave, ''))['doc_url']


def _item(texto, estado, detalle='', obligatorio=True, origen='automatico', destino='credenciales', tramite='',
          paso=''):
    return {'texto': texto, 'estado': estado, 'estado_texto': TEXTO_PASO[estado], 'insignia': INSIGNIA_PASO[estado],
            'detalle': detalle, 'obligatorio': obligatorio, 'origen': origen, 'destino': destino,
            'destino_texto': _NOMBRE_SUBPESTANA[destino], 'tramite': tramite, 'paso': paso or tramite or destino}


def _comprobacion(clave, credenciales, tramites, prueba):
    """Lista de comprobación de una red: qué está listo y qué falta."""
    if credenciales['completas']:
        items = [_item('Credenciales cargadas', 'ok', 'Identificador y secreto de la app guardados.')]
    elif credenciales['ilegible']:
        items = [_item('Credenciales cargadas', 'falta', 'Hay un secreto guardado que ya no se puede leer: reemplázalo.')]
    else:
        items = [_item('Credenciales cargadas', 'falta', 'Carga el identificador y el secreto de la app.')]
    if clave == 'meta':
        items.append(_item(
            'Configuración de Embedded Signup cargada', 'ok' if credenciales['config_id'] else 'falta',
            'El Config ID abre la conexión guiada de WhatsApp.' if credenciales['config_id']
            else 'Falta el Embedded Signup Config ID en Credenciales.', paso='embedded_signup'))
        items.append(_item(
            'Conexión guiada de WhatsApp activada', 'ok' if credenciales['tech_provider'] else 'falta',
            'Tus clientes conectan su número con un clic.' if credenciales['tech_provider']
            else 'Activa "Conexión guiada" en Credenciales cuando Meta apruebe el acceso avanzado.',
            paso='tech_provider'))
    for tramite in tramites:
        partes = []
        if tramite['fecha']:
            partes.append(tramite['fecha'].strftime('%d/%m/%Y'))
        if tramite['nota']:
            partes.append(tramite['nota'])
        items.append(_item(tramite['nombre'], tramite['paso'], ' · '.join(partes) or tramite['ayuda'],
                           tramite['obligatorio'], 'manual', _DESTINO_TRAMITE.get(tramite['clave'], 'tramites'),
                           tramite['clave']))
    if clave in _PRUEBAS:
        obligatoria = clave == 'meta'
        if not prueba:
            items.append(_item('Última comprobación correcta', 'falta', 'Todavía no se ha probado la conexión.',
                               obligatoria, destino='prueba'))
        elif prueba['vencida']:
            items.append(_item('Última comprobación correcta', 'falta',
                               'Las credenciales cambiaron después de la última prueba. Vuelve a probar.',
                               obligatoria, destino='prueba'))
        else:
            cuando = prueba['fecha'].strftime('%d/%m/%Y %H:%M')
            if prueba['resultado'] == SIN_COMPROBAR:
                items.append(_item('Última comprobación correcta', 'aviso',
                                   f"La prueba del {cuando} no pudo comprobarlo: {prueba['motivo'] or 'sin respuesta'}",
                                   obligatoria, destino='prueba'))
            else:
                items.append(_item('Última comprobación correcta', 'ok' if prueba['ok'] else 'falta',
                                   f'Probada el {cuando}.' if prueba['ok'] else f'La prueba del {cuando} falló.',
                                   obligatoria, destino='prueba'))
            for paso in prueba['pasos'][1:] if clave in ('meta', 'tiktok') else ():
                obligatorio = clave == 'meta' and paso['texto'] == SUSCRIPCIONES_META[0][1]
                items.append(_item(f"{paso['texto']} registrado", paso['estado'], paso['detalle'], obligatorio,
                                   destino='prueba', paso='webhook'))
    return items


def _datos(clave, base):
    dominio = (urlsplit(base).hostname or '') if base else ''
    filas = []
    for dato in _DEFINICION[clave]['datos']:
        fila = {'clave': dato['clave'], 'etiqueta': dato['etiqueta'], 'donde': dato['donde'],
                'nota': dato['nota'], 'valor': '', 'activa': None, 'copiable': dato['tipo'] != 'nota'}
        if dato['tipo'] == 'dominio':
            fila['valor'] = dominio
        elif dato['tipo'] == 'base':
            fila['valor'] = base
        elif dato['tipo'] == 'ruta' and base:
            fila['valor'] = base + dato['ruta']
            fila['activa'] = _ruta_activa(dato['ruta'])
        fila['copiable'] = fila['copiable'] and bool(fila['valor'])
        filas.append(fila)
    return filas


def _en_frase(texto):
    """`texto` para ir en medio de una frase: minúscula inicial, salvo siglas y nombres propios."""
    palabras = texto.split(' ', 2)
    if palabras[0][1:] != palabras[0][1:].lower() or (len(palabras) > 1 and palabras[1][:1].isupper()):
        return texto
    return texto[:1].lower() + texto[1:]


def _resumir(items, credenciales):
    obligatorios = [i for i in items if i['obligatorio']]
    hechos = [i for i in obligatorios if i['estado'] == 'ok']
    pendientes = [i for i in obligatorios if i['estado'] != 'ok']
    if not credenciales['alguna']:
        return SIN_CONFIGURAR, 'Todavía no hay credenciales de esta app.', len(hechos), len(obligatorios)
    if not pendientes:
        return LISTA, 'Credenciales, trámites y comprobación al día.', len(hechos), len(obligatorios)
    nombres = [_en_frase(i['texto']) for i in pendientes[:2]]
    resto = len(pendientes) - len(nombres)
    falta = ' y '.join(nombres) if not resto else ', '.join(nombres) + f' y {resto} más'
    return INCOMPLETA, f'Falta: {falta}.', len(hechos), len(obligatorios)


def cuentas_activas_meta():
    """Cuentas activas y conectadas de cada red de la app de Meta: {'meta': n, 'instagram': n, 'messenger': n}. Una
    consulta agregada, sin datos de ningún cliente. Si falla, {}."""
    try:
        from django.db.models import Count
        from whatsapp.models import SesionWhatsApp
        filas = (SesionWhatsApp.objects.filter(status=True, activo=True, estado='conectado',
                                               proveedor__in=PROVEEDORES_META)
                 .values('proveedor').annotate(total=Count('id')))
        return {f['proveedor']: f['total'] for f in filas}
    except Exception as ex:
        logger.warning('conexiones: no se pudieron contar las cuentas de Meta (%s)', type(ex).__name__)
        return {}


def terminos_con_ayuda(*textos):
    """Términos de AYUDA_TERMINO que aparecen en los textos (sin distinguir mayúsculas), en el orden del glosario:
    [{'termino', 'ayuda'}]."""
    junto = ' '.join(t for t in textos if t).lower()
    return [{'termino': termino, 'ayuda': ayuda} for termino, clave, ayuda in AYUDA_TERMINO if clave in junto]


def _red(clave, filas, meta, base=None, completa=False):
    """Estado de una red sin secretos. Con `completa`, todo lo que pinta la pestaña."""
    definicion = _DEFINICION[clave]
    credenciales = _credenciales_meta(meta, filas) if clave == 'meta' else _credenciales_propias(clave, filas)
    tramites = _tramites(clave, filas)
    prueba = _ultima_prueba(clave, filas, credenciales.get('modificada'))
    items = _comprobacion(clave, credenciales, tramites, prueba)
    estado, detalle, hechos, total = _resumir(items, credenciales)
    identificador = {'meta': meta[1], 'youtube': filas.get(_clave('youtube', 'project_id'), '')}.get(clave, '')
    permisos = _permisos_meta(filas, identificador) if clave == 'meta' else None
    estado_meta = _estado_meta(filas, credenciales, prueba, permisos, meta) if clave == 'meta' else None
    if estado_meta:
        estado, detalle = ESTADO_DE_VEREDICTO[estado_meta['veredicto']], estado_meta['texto']
    elif clave == 'meta':
        estado, detalle = POR_COMPROBAR, 'No se pudo calcular el estado de Meta. Vuelve a cargar la pantalla.'
    red = {'clave': clave, 'nombre': definicion['nombre'], 'icono': definicion['icono'], 'estado': estado,
           'estado_texto': TEXTO_ESTADO[estado], 'estado_ayuda': AYUDA_ESTADO[TEXTO_ESTADO[estado]],
           'insignia': INSIGNIA_ESTADO[estado], 'detalle': detalle,
           'url': f'{URL_PANTALLA}?red={clave}',
           'hechos': hechos, 'total': total, 'estado_meta': estado_meta}
    if not completa:
        return red
    datos = _datos(clave, base)
    for item in items:
        item['consola'] = enlace_consola(clave, item['paso'], identificador)
    general = enlace_consola(clave, 'general', identificador)
    retorno = next((d for d in datos if d['clave'] == 'oauth'), None)
    disponible = credenciales['completas'] if clave != 'tiktok' else any(
        g['clave'] == 'mensajeria' and g['completo'] for g in credenciales['grupos'])
    red.update({
        'alcance': definicion['alcance'], 'consola': general['url'] if general else definicion['consola'],
        'guia': definicion['guia'],
        'revision': definicion.get('revision'),
        'comprobacion': items, 'datos': datos, 'credenciales': credenciales, 'tramites': tramites,
        'subpestanas': SUBPESTANAS_META if clave == 'meta' else SUBPESTANAS,
        'permisos': permisos,
        'flujo_activo': bool(retorno and retorno['activa']),
        'prueba': {'automatica': clave in _PRUEBAS, 'descripcion': PRUEBA_AUTOMATICA.get(clave, ''),
                   'disponible': clave in _PRUEBAS and disponible, 'ultima': prueba,
                   'manual': definicion['manual']},
    })
    return red


ESTADO_DE_VEREDICTO = {'si': LISTA, 'casi': FUNCIONA_MANUAL, 'no': NO_FUNCIONA, 'sin_comprobar': POR_COMPROBAR,
                       'sin_configurar': SIN_CONFIGURAR}


def _estado_meta(filas, credenciales, prueba, permisos, meta):
    """Veredicto de Meta (`seguridad/estado_meta.py`): el único cálculo de si la plataforma está lista con Meta, el
    mismo para la pestaña, el inicio y la Puesta en marcha. Sin llamadas a Meta. None si falla."""
    try:
        from seguridad import estado_meta
        fila, app_id = meta[0], meta[1]
        return estado_meta.contexto(filas, credenciales, prueba, permisos, app_id,
                                    (getattr(fila, 'business_id', '') or '') if fila else '')
    except Exception as ex:
        logger.warning('conexiones: no se pudo calcular el estado de Meta (%s)', type(ex).__name__)
        return None


def _permisos_meta(filas, app_id):
    """Pestaña "Permisos" de Meta (`seguridad/permisos_meta.py`). Si falla, la pestaña sale sin datos."""
    try:
        from seguridad.permisos_meta import contexto
        return contexto(filas, app_id)
    except Exception as ex:
        logger.warning('conexiones: no se pudo armar la pestaña de permisos (%s)', type(ex).__name__)
        return None


def red_para_pantalla(clave):
    """Todo lo que pinta la pestaña de una red (sin secretos). Lanza si la red no existe."""
    if clave not in _DEFINICION:
        raise ErrorDeValidacion({'red': 'Esa red no existe.'})
    filas, meta = _leer()
    return _red(clave, filas, meta, base_publica(), completa=True)


def pestana_baileys():
    """Rótulo de la pestaña "WhatsApp QR (Baileys)", tomado de la lista única de redes. Sin consultas."""
    from seguridad.redes import POR_CLAVE, capacidades_de
    red = POR_CLAVE['whatsapp_qr']
    return {'clave': PESTANA_BAILEYS, 'nombre': red['nombre'], 'icono': red['icono'], 'resumen': red['resumen'],
            'nota': red['nota'], 'capacidades': capacidades_de(red), 'subpestanas': SUBPESTANAS_BAILEYS}


def _servicio_baileys(ok, detalle):
    return {'ok': ok, 'detalle': detalle, 'estado_texto': 'Responde' if ok else 'No responde',
            'insignia': 'bg-success' if ok else 'bg-danger'}


def _salud_baileys():
    """GET de solo lectura a /health del servicio Node, con tiempo máximo y sin seguir redirecciones."""
    import requests
    try:
        respuesta = requests.get(URL_SALUD_BAILEYS, timeout=TIEMPO_SALUD_BAILEYS, allow_redirects=False)
    except requests.Timeout:
        return _servicio_baileys(False, 'No respondió a tiempo (espera máxima de 2 segundos).')
    except requests.RequestException:
        return _servicio_baileys(False, 'No se pudo conectar con el servicio: puede estar detenido.')
    if respuesta.status_code != 200:
        return _servicio_baileys(False, f'Respondió con el código HTTP {respuesta.status_code}.')
    try:
        cuerpo = respuesta.json()
    except ValueError:
        cuerpo = None
    if not isinstance(cuerpo, dict) or cuerpo.get('status') != 'ok':
        return _servicio_baileys(False, 'Respondió, pero sin el estado "ok" que se esperaba.')
    return _servicio_baileys(True, 'Está en marcha y atiende en el puerto 3000 del servidor.')


def _latido_baileys():
    """Si el servicio avisó que está vivo en los últimos minutos (`node_esta_vivo`), o None si no se sabe."""
    try:
        from whatsapp.heartbeat_view import node_esta_vivo
        vivo = bool(node_esta_vivo())
    except Exception as ex:
        logger.warning('conexiones: no se pudo leer el latido de Baileys (%s)', type(ex).__name__)
        return None
    if vivo:
        return {'ok': True, 'detalle': 'Avisó que está vivo en los últimos 3 minutos.', 'estado_texto': 'Al día',
                'insignia': 'bg-success'}
    return {'ok': False, 'detalle': 'No llegó su aviso de vida en los últimos 3 minutos.', 'estado_texto': 'Sin aviso',
            'insignia': 'bg-warning text-dark'}


def estado_baileys(canal_activo=None):
    """Todo lo que pinta la pestaña "WhatsApp QR (Baileys)". Una consulta local con tiempo máximo; no lanza.

    No lee ni muestra secretos: /health no los pide. `canal_activo` es el interruptor de la plataforma
    (Configuración del sitio), o None si no se pudo leer.
    """
    estado = pestana_baileys()
    try:
        servicio = _salud_baileys()
    except Exception as ex:
        logger.warning('conexiones: falló la consulta de Baileys (%s)', type(ex).__name__)
        servicio = _servicio_baileys(False, 'No se pudo comprobar el servicio.')
    numeros = _numeros_baileys()
    funciona = SI if servicio['ok'] else NO
    estado.update(servicio=servicio, latido=_latido_baileys(), canal_activo=canal_activo, url_salud=URL_SALUD_BAILEYS,
                  comprobado=datetime.now(), ruta=f'{URL_PANTALLA}?red={PESTANA_BAILEYS}', numeros=numeros,
                  funciona=funciona, funciona_texto=TEXTO_FUNCIONA[funciona],
                  falta='' if servicio['ok'] else f"Servicio de WhatsApp QR (Node): {servicio['detalle']}")
    return estado


def _numeros_baileys():
    """Números de WhatsApp QR activos y conectados en la plataforma (una consulta), o None si no se pudo leer."""
    try:
        from whatsapp.models import SesionWhatsApp
        return SesionWhatsApp.objects.filter(status=True, activo=True, estado='conectado', proveedor='baileys').count()
    except Exception as ex:
        logger.warning('conexiones: no se pudieron contar los números de WhatsApp QR (%s)', type(ex).__name__)
        return None


def contexto_pantalla(activa=''):
    """Contexto de /seguridad/conexiones/: las redes completas, la pestaña activa y la dirección del sitio.

    La pestaña de Baileys solo lleva aquí su rótulo; su estado lo agrega la vista al pintar la página.
    """
    (filas, meta), base = _leer(), base_publica()
    redes = [_red(clave, filas, meta, base, completa=True) for clave in REDES]
    return {
        'redes': redes, 'baileys': pestana_baileys(),
        'activa': activa if activa in REDES or activa in ('guia', PESTANA_BAILEYS) else REDES[0],
        'listas': sum(1 for red in redes if red['estado'] == LISTA), 'total': len(redes),
        'base_publica': base, 'ruta': URL_PANTALLA, 'hoy': date.today().isoformat(), 'largo_nota': LARGO_NOTA,
    }


def resumen_conexiones():
    """Qué tiene la plataforma y qué no: una fila por red, sin secretos y sin llamadas externas.

    Devuelve [{'clave', 'nombre', 'estado' en {'lista', 'incompleta', 'sin_configurar'} (Meta, además,
    'funciona_manual', 'no_funciona' o 'por_comprobar'), 'detalle', 'url'}]. No lanza: si algo no se puede leer, la red sale como incompleta con el aviso.
    """
    filas = meta = None
    try:
        filas, meta = _leer()
    except Exception as ex:
        logger.warning('conexiones: no se pudo leer el resumen (%s)', type(ex).__name__)
    resumen = []
    for clave in REDES:
        fila = {'clave': clave, 'nombre': _DEFINICION[clave]['nombre'], 'estado': INCOMPLETA,
                'detalle': 'No se pudo leer el estado de esta red.', 'url': f'{URL_PANTALLA}?red={clave}'}
        if filas is not None:
            try:
                red = _red(clave, filas, meta)
                fila.update(estado=red['estado'], detalle=red['detalle'])
            except Exception as ex:
                logger.warning('conexiones: no se pudo resumir %s (%s)', clave, type(ex).__name__)
        resumen.append(fila)
    return resumen
