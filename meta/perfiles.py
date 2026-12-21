"""Verificadores de perfil contra Graph API — uno por canal Meta.

Cada función pingea Graph API con las credenciales guardadas en su Config*
y persiste los datos visibles del perfil (username/page_name/display_phone)
+ ultima_sincronizacion. Devuelve `(ok: bool, info: dict)` para que la
vista pueda armar la respuesta JSON sin lógica adicional.

Movido desde `whatsapp/sesiones_common.py`. El módulo legacy re-exporta
estos nombres para no romper imports existentes.
"""
from __future__ import annotations

import requests

from meta.urls import build_graph_url, build_instagram_url

VIA_INSTAGRAM = 'instagram'


def _pedido_get(access_token, path, campos, via='', timeout=10):
    """GET de lectura con el token de la cuenta. Con Instagram Login (`via='instagram'`) va a graph.instagram.com con
    `Authorization: Bearer`; si no, a graph.facebook.com con `access_token` en la consulta, como siempre."""
    if via == VIA_INSTAGRAM:
        return requests.get(build_instagram_url(path), params={'fields': campos},
                            headers={'Authorization': f'Bearer {access_token}'}, timeout=timeout)
    return requests.get(build_graph_url(path), params={'access_token': access_token, 'fields': campos},
                        timeout=timeout)


def validar_instagram_desde_graph(session, config_ig, timeout=10):
    """Pinguea Graph API contra `ig_user_id` para validar credenciales IG (con Instagram Login, graph.instagram.com).
    Devuelve `(ok, info_dict)`. Persiste username/ultima_sincronizacion si OK.
    """
    from django.utils import timezone as _tz
    if not (config_ig and config_ig.access_token and config_ig.ig_user_id):
        return False, {'message': 'Faltan credenciales Instagram (access_token / ig_user_id).'}
    try:
        r = _pedido_get(config_ig.access_token, f'/{config_ig.ig_user_id}', 'username,name,profile_picture_url',
                        via=getattr(config_ig, 'via', ''), timeout=timeout)
    except Exception as e:
        return False, {'message': f'Error de conexion con Instagram Graph ({type(e).__name__}).'}
    if r.status_code != 200:
        return False, {'message': f'Meta respondio {r.status_code}: {r.text[:400]}'}
    data = r.json()
    if data.get('username') and data['username'] != config_ig.username:
        config_ig.username = data['username']
        config_ig.ultima_sincronizacion = _tz.now()
        config_ig.save(update_fields=['username', 'ultima_sincronizacion'])
    else:
        config_ig.ultima_sincronizacion = _tz.now()
        config_ig.save(update_fields=['ultima_sincronizacion'])
    return True, {
        'message': f'Instagram conectado: @{data.get("username", "?")}',
        'username': data.get('username'),
        'name':     data.get('name'),
        'profile_picture_url': data.get('profile_picture_url'),
    }


def validar_messenger_desde_graph(session, config_fb, timeout=10):
    """Pinguea Graph API contra `page_id` para validar credenciales Messenger.
    Devuelve `(ok, info_dict)`. Persiste page_name/ultima_sincronizacion si OK.
    """
    from django.utils import timezone as _tz
    if not (config_fb and config_fb.access_token and config_fb.page_id):
        return False, {'message': 'Faltan credenciales Messenger (access_token / page_id).'}
    try:
        r = requests.get(
            build_graph_url(f'/{config_fb.page_id}'),
            params={
                'access_token': config_fb.access_token,
                'fields': 'name,category,fan_count,verification_status',
            },
            timeout=timeout,
        )
    except Exception as e:
        return False, {'message': f'Error de conexion con Messenger Graph ({type(e).__name__}).'}
    if r.status_code != 200:
        return False, {'message': f'Meta respondio {r.status_code}: {r.text[:400]}'}
    data = r.json()
    if data.get('name') and data['name'] != config_fb.page_name:
        config_fb.page_name = data['name']
        config_fb.ultima_sincronizacion = _tz.now()
        config_fb.save(update_fields=['page_name', 'ultima_sincronizacion'])
    else:
        config_fb.ultima_sincronizacion = _tz.now()
        config_fb.save(update_fields=['ultima_sincronizacion'])
    return True, {
        'message': f'Messenger conectado: {data.get("name", "Page")}',
        'name':                data.get('name'),
        'category':            data.get('category'),
        'fan_count':           data.get('fan_count'),
        'verification_status': data.get('verification_status'),
    }


def _graph_get_usuario(access_token, objeto_id, listas_campos, timeout=4, via=''):
    """GET /{objeto_id} probando sets de campos en orden (el set completo puede
    fallar por permisos). Devuelve `(data|None, error:str)` con el error crudo
    de Graph (código + mensaje) para diagnóstico. `via='instagram'`: graph.instagram.com."""
    ultimo_error = ''
    for campos in listas_campos:
        try:
            r = _pedido_get(access_token, f'/{objeto_id}', campos, via=via, timeout=timeout)
        except Exception as e:
            return None, f'Error de conexión con Graph ({type(e).__name__}).'
        if r.status_code == 200:
            return r.json(), ''
        try:
            err = (r.json().get('error') or {})
            ultimo_error = f"HTTP {r.status_code} — código {err.get('code')}"
            if err.get('error_subcode'):
                ultimo_error += f'.{err.get("error_subcode")}'
            ultimo_error += f": {err.get('message', '')}"
        except Exception:
            ultimo_error = f'HTTP {r.status_code}: {r.text[:200]}'
        ultimo_error = ultimo_error[:400]
    return None, ultimo_error


def diagnosticar_token(access_token, timeout=4, via=''):
    """GET /me con el token: dice a qué página/cuenta pertenece y si sigue
    vivo. Complemento del error 100 al pedir un PSID — distingue 'token de
    otra página / token muerto' de 'falta de permisos de la app'. Con
    `via='instagram'` pregunta a graph.instagram.com (`user_id`, `username`)."""
    if not access_token:
        return 'sin access_token configurado'
    login_instagram = via == VIA_INSTAGRAM
    try:
        r = _pedido_get(access_token, '/me', 'user_id,username' if login_instagram else 'id,name', via=via,
                        timeout=timeout)
    except Exception as e:
        return f'no se pudo verificar el token ({type(e).__name__}).'
    if r.status_code == 200:
        data = r.json()
        if login_instagram:
            return f"token válido, pertenece a: @{data.get('username', '?')} (id {data.get('user_id', '?')})"
        return f"token válido, pertenece a: {data.get('name', '?')} (id {data.get('id', '?')})"
    try:
        err = (r.json().get('error') or {})
        return f"token inválido — código {err.get('code')}: {err.get('message', '')}"[:300]
    except Exception:
        return f'token inválido — HTTP {r.status_code}'


def obtener_perfil_usuario_messenger(config_fb, psid, timeout=4):
    """User Profile API de Messenger para un PSID.

    Messenger solo expone nombre y foto del usuario (`first_name`, `last_name`,
    `profile_pic`) — NO hay username, email ni teléfono en esta API.
    Devuelve dict {'ok', 'error', 'nombre', 'username', 'foto', 'raw'}.
    """
    if not (config_fb and config_fb.access_token and psid):
        return {'ok': False, 'error': 'Sin ConfigMessenger/access_token o PSID vacío.',
                'nombre': '', 'username': '', 'foto': '', 'raw': {}}
    data, error = _graph_get_usuario(
        config_fb.access_token, psid,
        ('first_name,last_name,profile_pic', 'name,profile_pic'),
        timeout=timeout,
    )
    if not data:
        # Fallback: con la app en modo desarrollo / sin Advanced Access de
        # pages_messaging, GET /{psid} devuelve 100.33 para usuarios sin rol
        # en la app. El endpoint de Conversations de la página sí expone el
        # nombre del participante con acceso estándar.
        nombre_conv = _nombre_desde_conversations(config_fb, psid, timeout=timeout)
        if nombre_conv:
            return {
                'ok':       True,
                'error':    '',
                'nombre':   nombre_conv,
                'username': '',
                'foto':     '',
                'raw':      {'name': nombre_conv, 'fuente': 'conversations_fallback'},
            }
        return {'ok': False, 'error': error, 'nombre': '', 'username': '', 'foto': '', 'raw': {}}
    nombre = (data.get('name')
              or ' '.join(x for x in (data.get('first_name'), data.get('last_name')) if x)).strip()
    return {
        'ok':       True,
        'error':    '',
        'nombre':   nombre,
        'username': '',
        'foto':     data.get('profile_pic') or '',
        'raw':      data,
    }


def _nombre_desde_conversations(config_fb, psid, timeout=4):
    """GET /{page_id}/conversations?user_id={psid}&fields=participants — devuelve
    el nombre del participante que no es la página, o '' si no se pudo."""
    try:
        r = requests.get(
            build_graph_url(f'/{config_fb.page_id}/conversations'),
            params={
                'access_token': config_fb.access_token,
                'user_id': psid,
                'fields': 'participants',
            },
            timeout=timeout,
        )
    except Exception:
        return ''
    if r.status_code != 200:
        return ''
    try:
        for conv in (r.json().get('data') or []):
            for p in ((conv.get('participants') or {}).get('data') or []):
                if str(p.get('id')) == str(psid) and p.get('name'):
                    return p['name'].strip()
                if str(p.get('id')) != str(config_fb.page_id) and p.get('name'):
                    return p['name'].strip()
    except Exception:
        return ''
    return ''


def obtener_perfil_usuario_instagram(config_ig, igsid, timeout=4):
    """User Profile API de Instagram Messaging para un IGSID.

    Expone `name`, `username`, `profile_pic` y (según permisos de la app)
    `follower_count`, `is_user_follow_business`, `is_business_follow_user`.
    NO hay email ni teléfono. Si el set completo falla (permisos), reintenta
    con el set mínimo. Devuelve dict {'ok', 'error', 'nombre', 'username', 'foto', 'raw'}.
    """
    if not (config_ig and config_ig.access_token and igsid):
        return {'ok': False, 'error': 'Sin ConfigInstagram/access_token o IGSID vacío.',
                'nombre': '', 'username': '', 'foto': '', 'raw': {}}
    data, error = _graph_get_usuario(
        config_ig.access_token, igsid,
        ('name,username,profile_pic,follower_count,is_user_follow_business,is_business_follow_user',
         'name,username,profile_pic'),
        timeout=timeout, via=getattr(config_ig, 'via', ''),
    )
    if not data:
        return {'ok': False, 'error': error, 'nombre': '', 'username': '', 'foto': '', 'raw': {}}
    username = data.get('username') or ''
    nombre = (data.get('name') or '').strip()
    if nombre and username:
        nombre = f'{nombre} (@{username})'
    elif username:
        nombre = f'@{username}'
    return {
        'ok':       True,
        'error':    '',
        'nombre':   nombre,
        'username': username,
        'foto':     data.get('profile_pic') or '',
        'raw':      data,
    }


def sincronizar_meta_desde_graph(session, config, timeout=10):
    """Consulta Graph API con `config.access_token + phone_number_id` y persiste
    `display_phone_number` / `quality_rating` / `messaging_limit_tier` /
    `ultima_sincronizacion`. Si obtiene `display_phone_number` válido, también
    actualiza `session.numero` y marca la sesión como `'conectado'`.

    Devuelve `(ok: bool, payload: dict)`.
    """
    from django.utils import timezone as _tz

    if not (config and config.access_token and config.phone_number_id):
        return False, {'message': 'Faltan credenciales Meta (access_token / phone_number_id).'}
    try:
        r = requests.get(
            build_graph_url(f'/{config.phone_number_id}'),
            headers={'Authorization': f'Bearer {config.access_token}'},
            params={'fields': 'display_phone_number,verified_name,quality_rating,messaging_limit_tier'},
            timeout=timeout,
        )
    except Exception as e:
        return False, {'message': f'Error de conexion con Meta: {str(e)}'}
    if r.status_code != 200:
        return False, {'message': f'Meta respondio {r.status_code}: {r.text[:400]}'}
    data = r.json()
    config.display_phone_number = data.get('display_phone_number') or config.display_phone_number
    config.quality_rating = (data.get('quality_rating') or 'UNKNOWN').upper()
    if data.get('messaging_limit_tier'):
        config.messaging_limit_tier = data.get('messaging_limit_tier')
    if data.get('verified_name'):
        config.verified_name = data.get('verified_name')
    config.ultima_sincronizacion = _tz.now()
    config.save(update_fields=[
        'display_phone_number', 'quality_rating',
        'messaging_limit_tier', 'verified_name', 'ultima_sincronizacion',
    ])
    numero_sincronizado = None
    if config.display_phone_number:
        numero_limpio = ''.join(c for c in config.display_phone_number if c.isdigit())
        updates = set()
        if numero_limpio and session.numero != numero_limpio:
            session.numero = numero_limpio
            updates.add('numero')
        if session.estado != 'conectado':
            session.estado = 'conectado'
            updates.add('estado')
        if updates:
            session.save(update_fields=list(updates))
        numero_sincronizado = numero_limpio or None
    return True, {
        'message': 'Conexion con Meta verificada correctamente.',
        'display_phone_number': config.display_phone_number,
        'quality_rating': config.get_quality_rating_display(),
        'messaging_limit_tier': config.get_messaging_limit_tier_display() if config.messaging_limit_tier else None,
        'verified_name': data.get('verified_name'),
        'numero': numero_sincronizado,
    }
