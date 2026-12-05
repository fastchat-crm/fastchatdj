"""Enlaces a la consola de cada proveedor, uno por paso de la lista de comprobación de /seguridad/conexiones/.

Es el único lugar donde viven esas URL. `enlace_consola(red, paso, identificador)` devuelve la página de la
consola donde se hace el paso (o la general de la red si el paso no tiene una propia), con la ruta de menús
que hay que seguir dentro. El resultado se valida antes de pintarlo: https, sin usuario, clave ni puerto, y
de un dominio de la lista cerrada de ese proveedor (`DOMINIOS`). Si algo no cumple, devuelve None.

Solo lleva identificadores públicos: el App ID de Meta (el mismo que la consola muestra en su barra) y el
ID del proyecto de Google Cloud. Nunca un secreto ni un token. El servidor no llama a ninguna consola: son
enlaces que abre la persona en otra pestaña.

Fuentes oficiales consultadas el 2026-11-28 (solo se usan rutas que aparecen en ellas):
- Meta: https://developers.facebook.com/docs/development/create-an-app/app-dashboard/ (entrada
  developers.facebook.com/apps; Basic, Advanced, App Review, Publish, App Mode),
  https://developers.facebook.com/docs/development/release/business-verification (el trámite empieza en
  el App Dashboard: Settings > Basic > Verification), https://developers.facebook.com/docs/whatsapp/cloud-api/get-started
  (https://business.facebook.com/latest/settings y el menú WhatsApp: API Setup, Configuration, Tech
  Provider onboarding). Meta no publica rutas profundas por app: se abre el panel de la app
  (developers.facebook.com/apps/<App ID>/, la dirección de la propia consola) y el paso dice el menú.
- TikTok: https://developers.tiktok.com/doc/getting-started-create-an-app (https://developers.tiktok.com/apps/,
  URL properties, App review, Login Kit > Redirect URI) y
  https://developers.tiktok.com/doc/content-sharing-guidelines (formulario de auditoría
  https://developers.tiktok.com/application/content-posting-api). El portal de TikTok API for Business vive
  en https://business-api.tiktok.com/portal. La dirección de una app usa su número interno, no el Client key,
  así que los enlaces de TikTok van a la lista de apps.
- LinkedIn: https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow
  (https://www.linkedin.com/developers/apps y las pestañas Auth, Products y Settings). La dirección de una
  app usa su número interno, no el Client ID: los enlaces van a My apps.
- Google: https://support.google.com/cloud/answer/15549049 (auth/branding, auth/verification),
  https://support.google.com/cloud/answer/15549135 (auth/scopes, auth/clients, apis/library),
  https://support.google.com/cloud/answer/15549945 (auth/audience),
  https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits (formulario
  https://support.google.com/youtube/contact/yt_api_form) y
  https://docs.cloud.google.com/apis/docs/enable-disable-apis (parámetro ?project= de la consola, publicado
  solo en el host console.cloud.google.com: los enlaces con proyecto usan ese host; sin proyecto se deja el
  host console.developers.google.com que publica la ayuda de Google Auth Platform).

Los pasos de `PASOS_EN_PLATAFORMA` se cierran dentro de la plataforma (la prueba de conexión y la casilla
Tech Provider de Credenciales): su acción principal es la subpestaña interna y la consola queda como enlace
secundario.
"""
import re
from urllib.parse import quote, urlsplit

DOMINIOS = {
    'meta': frozenset({'developers.facebook.com'}),
    'tiktok': frozenset({'developers.tiktok.com', 'business-api.tiktok.com'}),
    'linkedin': frozenset({'www.linkedin.com'}),
    'youtube': frozenset({'console.cloud.google.com', 'console.developers.google.com', 'support.google.com'}),
}
IDENTIFICADOR_PUBLICO = {
    'meta': re.compile(r'[0-9]{5,25}'),
    'youtube': re.compile(r'[a-z][a-z0-9-]{4,28}[a-z0-9]'),
}

_META_APPS = 'https://developers.facebook.com/apps/'
_TIKTOK_APPS = 'https://developers.tiktok.com/apps/'
_TIKTOK_AUDITORIA = 'https://developers.tiktok.com/application/content-posting-api'
_TIKTOK_NEGOCIO = 'https://business-api.tiktok.com/portal'
_LINKEDIN_APPS = 'https://www.linkedin.com/developers/apps'
_GOOGLE = 'https://console.developers.google.com/auth/'
_GOOGLE_INICIO = 'https://console.cloud.google.com/'
_GOOGLE_BIBLIOTECA = 'https://console.cloud.google.com/apis/library'
_GOOGLE_CUOTA = 'https://support.google.com/youtube/contact/yt_api_form'

PASOS_EN_PLATAFORMA = frozenset({'prueba', 'tech_provider'})
PROVEEDOR = {'meta': 'Meta', 'tiktok': 'TikTok', 'linkedin': 'LinkedIn', 'youtube': 'Google Cloud'}


def _destino(url, ruta, con_id=False, proveedor=''):
    return {'url': url, 'ruta': ruta, 'con_id': con_id, 'proveedor': proveedor}


_WEBHOOKS_META = ('WhatsApp > Configuration (Callback URL), Instagram > API setup > Configure webhooks y Messenger '
                  'API Setup > Configure webhooks')
_ENLACES = {
    'meta': {
        'general': _destino(_META_APPS, 'Panel de la app', True),
        'credenciales': _destino(_META_APPS, 'App settings > Basic: App ID y App Secret', True),
        'embedded_signup': _destino(_META_APPS, 'Facebook Login for Business > Configurations: Config ID', True),
        'tech_provider': _destino(_META_APPS, 'WhatsApp > Tech Provider onboarding', True),
        'urls_registradas': _destino(_META_APPS, 'Facebook Login for Business > Settings: "Valid OAuth Redirect '
                                                 'URIs" y "Allowed domains"', True),
        'verificacion_negocio': _destino(_META_APPS, 'App settings > Basic > Verification', True),
        'acceso_avanzado': _destino(_META_APPS, 'App Review > Permissions and Features > Request advanced '
                                                'access', True),
        'app_publicada': _destino(_META_APPS, 'Interruptor App Mode de la barra superior (Development o Live) '
                                              'o la sección Publish', True),
        'prueba': _destino(_META_APPS, _WEBHOOKS_META, True),
        'webhook': _destino(_META_APPS, _WEBHOOKS_META, True),
    },
    'tiktok': {
        'general': _destino(_TIKTOK_APPS, 'Manage apps'),
        'credenciales': _destino(_TIKTOK_APPS, 'Manage apps > tu app > App details > Credentials'),
        'urls_registradas': _destino(_TIKTOK_APPS, 'Manage apps > tu app > Login Kit > Redirect URI y el botón '
                                                   'URL properties > Verify properties'),
        'revision_app': _destino(_TIKTOK_APPS, 'Manage apps > tu app > App review > Submit for review'),
        'auditoria_publicacion': _destino(_TIKTOK_AUDITORIA, 'Formulario de auditoría de Content Posting API'),
        'mensajeria_beta': _destino(_TIKTOK_NEGOCIO, 'TikTok API for Business > My Apps > App Detail'),
        'prueba_manual': _destino(_TIKTOK_APPS, 'Manage apps > tu app: estado en Production, Login Kit, URL '
                                                'properties y Scopes'),
        'prueba': _destino(_TIKTOK_NEGOCIO, 'TikTok API for Business > My Apps > App Detail > Basic Information'),
        'webhook': _destino(_TIKTOK_NEGOCIO, 'TikTok API for Business > My Apps > App Detail'),
    },
    'linkedin': {
        'general': _destino(_LINKEDIN_APPS, 'My apps'),
        'credenciales': _destino(_LINKEDIN_APPS, 'My apps > tu app > pestaña Auth'),
        'urls_registradas': _destino(_LINKEDIN_APPS, 'My apps > tu app > pestaña Auth > Authorized redirect URLs '
                                                     'for your app'),
        'app_verificada': _destino(_LINKEDIN_APPS, 'My apps > tu app > pestaña Settings > Verify'),
        'nivel_desarrollo': _destino(_LINKEDIN_APPS, 'My apps > tu app > pestaña Products > Community Management '
                                                     'API > Request access'),
        'permisos_auth': _destino(_LINKEDIN_APPS, 'My apps > tu app > pestaña Auth > OAuth 2.0 scopes'),
        'prueba_manual': _destino(_LINKEDIN_APPS, 'My apps > tu app: pestañas Auth, Products y Settings'),
        'nivel_estandar': _destino(_LINKEDIN_APPS, 'My apps > tu app > pestaña Products > Community Management '
                                                   'API > Standard tier'),
    },
    'youtube': {
        'general': _destino(_GOOGLE_INICIO, 'Selector de proyectos > tu proyecto', True),
        'credenciales': _destino(_GOOGLE + 'clients', 'Google Auth Platform > Clients > tu cliente web', True),
        'api_habilitada': _destino(_GOOGLE_BIBLIOTECA, 'API Library > busca YouTube Data API v3 > Enable', True),
        'marca': _destino(_GOOGLE + 'branding', 'Google Auth Platform > Branding', True),
        'permiso_youtube': _destino(_GOOGLE + 'scopes', 'Google Auth Platform > Data Access > Add or remove scopes',
                                    True),
        'urls_registradas': _destino(_GOOGLE + 'clients', 'Google Auth Platform > Clients > Authorized redirect URIs '
                                                          '(el dominio va en Branding > Authorized domains)', True),
        'usuarios_prueba': _destino(_GOOGLE + 'audience', 'Google Auth Platform > Audience > Test users', True),
        'prueba_manual': _destino(_GOOGLE + 'clients', 'Google Auth Platform > Clients, Data Access y Audience', True),
        'app_publicada': _destino(_GOOGLE + 'audience', 'Google Auth Platform > Audience > Publishing status', True),
        'verificacion_app': _destino(_GOOGLE + 'verification', 'Google Auth Platform > Verification Center', True),
        'auditoria_cuota': _destino(_GOOGLE_CUOTA, 'Formulario "YouTube API Services - Audit and Quota Extension"',
                                    proveedor='Google'),
    },
}


def identificador_valido(red, identificador):
    """El identificador público si tiene el formato de esa red; si no, ''."""
    patron = IDENTIFICADOR_PUBLICO.get(red)
    texto = str(identificador or '').strip()
    return texto if patron and patron.fullmatch(texto) else ''


def url_permitida(red, url):
    """True si `url` es https, sin usuario, clave ni puerto, y de un dominio permitido para `red`."""
    try:
        partes = urlsplit(str(url or ''))
        puerto = partes.port
    except ValueError:
        return False
    return (partes.scheme == 'https' and partes.hostname in DOMINIOS.get(red, ()) and puerto is None
            and partes.username is None and partes.password is None and not partes.fragment)


def enlace_consola(red, paso, identificador=''):
    """{'url', 'proveedor', 'ruta', 'directo', 'en_plataforma'} de la página donde se hace `paso`, o None.

    Con un identificador público válido, el enlace va a esa app o proyecto (`directo`); sin él, a la página
    general. `en_plataforma` indica que el paso se completa dentro de la plataforma. Si el resultado no pasa
    `url_permitida`, devuelve None y la plantilla no pinta el botón.
    """
    enlaces = _ENLACES.get(red)
    if not enlaces:
        return None
    destino = enlaces.get(paso) or enlaces['general']
    url, directo = destino['url'], False
    propio = identificador_valido(red, identificador) if destino['con_id'] else ''
    if propio and red == 'meta':
        url, directo = f'{url}{quote(propio, safe="")}/', True
    elif propio and red == 'youtube':
        if url.startswith(_GOOGLE):
            url = _GOOGLE_INICIO + 'auth/' + url[len(_GOOGLE):]
        url, directo = f'{url}?project={quote(propio, safe="")}', True
    if not url_permitida(red, url):
        return None
    return {'url': url, 'proveedor': destino['proveedor'] or PROVEEDOR[red], 'ruta': destino['ruta'],
            'directo': directo, 'en_plataforma': paso in PASOS_EN_PLATAFORMA}
