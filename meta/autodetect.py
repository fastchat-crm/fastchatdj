"""Auto-detección de campos Meta a partir de App ID + Secret (+ opcional
System User Token).

Devuelve nombres de App, Business, System User ID, scopes, expiración del
token y — si Meta lo expone — el `config_id` del Embedded Signup de
WhatsApp Business.

Lo usa "Detectar desde Meta" en Conexiones de la plataforma › Meta › Credenciales
(`seguridad/view_conexiones.py`, acción `detectar_meta`). Lo que falta por hacer a mano va en
`detectado['pistas']`: una lista de pasos en texto plano, sin HTML, que la pantalla pinta con
`textContent`.
"""
from __future__ import annotations

import re

import requests

from meta.urls import build_graph_url


# Endpoints conocidos de Meta para listar las Embedded Signup configurations.
# El nombre cambia entre versiones del Graph; probamos ambos.
_ENDPOINTS_CONFIG = (
    '/whatsapp_business_solution_configurations',
    '/whatsapp_solution_configurations',
)


def auto_detectar_meta(app_id: str, app_secret: str, system_user_token: str = '') -> dict:
    """Consulta Graph API y devuelve campos detectables.

    Retorna `{'error': bool, 'message'?: str, 'detectado'?: dict}`.

    Sólo App ID + App Secret → nombre de app + owner_business + intento de
    listar Embedded Signup configurations.
    Con `system_user_token` → también `system_user_id`, scopes, expiración.
    """
    if not app_id or not app_secret:
        return {'error': True, 'message': 'Falta App ID o App Secret.'}

    app_token = f'{app_id}|{app_secret}'
    detectado = {
        'app_name': '',
        'business_id': '',
        'business_name': '',
        'system_user_id': '',
        'scopes': [],
        'expires_at': 0,
        'config_id': '',
        'config_options': [],   # lista de {id, name} si Meta devuelve varias
        'pistas': [],
    }

    try:
        r = requests.get(
            build_graph_url(f'/{app_id}'),
            params={'access_token': app_token, 'fields': 'id,name,namespace,category'},
            timeout=12,
        )
    except Exception as ex:
        return {'error': True, 'message': f'No pude llamar Graph API ({type(ex).__name__}). Revisa la conexión e inténtalo de nuevo.'}

    if r.status_code != 200:
        try:
            err = r.json().get('error', {}).get('message', r.text[:200])
        except Exception:
            err = r.text[:200]
        return {'error': True, 'message': f'Meta rechazó las credenciales: {err}'}

    payload = r.json() or {}
    detectado['app_name'] = payload.get('name', '') or ''

    # Owner business: el field cambia entre versiones. Probamos varios.
    for biz_field in ('business', 'owner_business'):
        try:
            br = requests.get(
                build_graph_url(f'/{app_id}'),
                params={'access_token': app_token, 'fields': f'{biz_field}{{id,name}}'},
                timeout=10,
            )
            if br.status_code == 200:
                biz = (br.json() or {}).get(biz_field) or {}
                if biz.get('id'):
                    detectado['business_id'] = str(biz['id'])
                    detectado['business_name'] = biz.get('name') or ''
                    break
        except Exception:
            pass

    # Fallback: con system_user_token, listamos /me/businesses.
    if not detectado['business_id'] and system_user_token:
        try:
            mb = requests.get(
                build_graph_url('/me/businesses'),
                params={'access_token': system_user_token, 'fields': 'id,name'},
                timeout=10,
            )
            if mb.status_code == 200:
                lista = (mb.json() or {}).get('data') or []
                if lista:
                    detectado['business_id'] = str(lista[0].get('id') or '')
                    detectado['business_name'] = lista[0].get('name') or ''
        except Exception:
            pass

    if not detectado['business_id'] and not system_user_token:
        detectado['pistas'] += [
            'Meta aceptó la app. Para detectar el Business Manager ID y el System User ID hace falta un System User Token.',
            'Créalo en business.facebook.com/settings/system-users: elige el usuario del sistema y pulsa Generate New Token.',
            'Elige esta app, marca business_management, whatsapp_business_management y whatsapp_business_messaging, y '
            'elige Never expires.',
            'Copia el token (Meta solo lo muestra una vez), pégalo en System User Token y vuelve a pulsar Detectar desde '
            'Meta.',
        ]

    if system_user_token:
        try:
            d = requests.get(
                build_graph_url('/debug_token'),
                params={
                    'input_token': system_user_token,
                    'access_token': app_token,
                }, timeout=12,
            )
            if d.status_code == 200:
                data = (d.json() or {}).get('data', {}) or {}
                detectado['system_user_id'] = str(data.get('user_id') or '')
                detectado['scopes'] = data.get('scopes') or []
                detectado['expires_at'] = int(data.get('expires_at') or 0)
                if not data.get('is_valid', False):
                    return {'error': True, 'message': 'El System User Token no es válido (Meta lo rechazó).'}
            else:
                return {'error': True, 'message': f'debug_token falló: {d.status_code}'}
        except Exception as ex:
            return {'error': True, 'message': f'Error validando System User Token ({type(ex).__name__}). Inténtalo de nuevo.'}

    # ── Embedded Signup config_id ──
    for ep in _ENDPOINTS_CONFIG:
        try:
            cr = requests.get(
                build_graph_url(f'/{app_id}{ep}'),
                params={'access_token': app_token, 'fields': 'id,name,description'},
                timeout=10,
            )
            if cr.status_code != 200:
                continue
            lista = (cr.json() or {}).get('data') or []
            if not lista:
                continue
            opts = []
            for item in lista:
                cid = str(item.get('id') or '').strip()
                if not cid:
                    continue
                opts.append({'id': cid, 'name': item.get('name') or '(sin nombre)'})
            if opts:
                detectado['config_options'] = opts
                if len(opts) == 1:
                    detectado['config_id'] = opts[0]['id']
                break
        except Exception:
            continue

    if not detectado['config_id'] and not detectado['config_options']:
        consola = (f'developers.facebook.com/apps/{app_id}/whatsapp-business/wa-embedded-signup/'
                   if re.fullmatch(r'\d{5,25}', app_id or '') else 'developers.facebook.com/apps')
        detectado['pistas'] += [
            'Meta no entrega el Embedded Signup Config ID por API (solo a los Tech Providers): cópialo a mano.',
            f'Abre {consola} (en algunas cuentas está en WhatsApp > Configuration).',
            'Si no hay ninguna, pulsa Create configuration: tipo WhatsApp Business App Onboarding; funciones cloud_api, '
            'marketing_messages_lite y conversions_api; permisos whatsapp_business_management, '
            'whatsapp_business_messaging y business_management.',
            'Copia el Configuration ID (un número de unas 16 cifras) y pégalo en Embedded Signup Config ID.',
        ]

    return {'error': False, 'detectado': detectado}
