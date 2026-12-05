"""Validación de firma HMAC, handshake del verify_token y extractores
de payload — comunes a los 3 webhooks Meta (WhatsApp Cloud, Instagram,
Messenger).

Movido desde `whatsapp/common_meta.py` (que ahora re-exporta de acá para
no romper imports legacy).
"""
from __future__ import annotations

import hashlib
import hmac
import logging

logger = logging.getLogger(__name__)


def _fail_closed() -> bool:
    """True si el modo estricto está activo (`META_WEBHOOK_FAIL_CLOSED=True`):
    sin `app_secret` no se acepta ningún evento (mejor un outage visible que
    procesar eventos spoofeados en silencio)."""
    try:
        from django.conf import settings
        # Por defecto cerrado, igual que TikTok (§2.15): sin App Secret se rechaza.
        return bool(getattr(settings, 'META_WEBHOOK_FAIL_CLOSED', True))
    except Exception:
        return False


def validar_firma_hmac(raw_body: bytes, signature_header: str, app_secret) -> bool:
    """Compara `X-Hub-Signature-256` contra HMAC(app_secret, body).

    `app_secret` acepta un str o una lista de secrets: instalaciones con más
    de una Meta App (una para WhatsApp Cloud, otra para Messenger/IG) reciben
    webhooks firmados con secrets distintos — la firma es válida si coincide
    con CUALQUIERA de los configurados (`get_meta_app_secrets`).
    Con secret(s) configurado(s): valida y rechaza firmas inválidas (fail-closed).
    Sin secret: por defecto acepta (permisivo para setup inicial) emitiendo
    warning; con `META_WEBHOOK_FAIL_CLOSED=True` rechaza (recomendado en prod).
    Si hay secret pero no llegó header de firma, rechazamos.
    """
    if isinstance(app_secret, (list, tuple, set)):
        secretos = [s for s in app_secret if s]
    else:
        secretos = [app_secret] if app_secret else []
    if not secretos:
        if _fail_closed():
            logger.error(
                "Webhook Meta RECHAZADO: app_secret no configurado y modo estricto "
                "activo (META_WEBHOOK_FAIL_CLOSED). Configura el App Secret."
            )
            return False
        logger.warning(
            "Webhook Meta aceptado SIN validar firma (app_secret no configurado) — "
            "activa META_WEBHOOK_FAIL_CLOSED=True en producción para cerrar el fail-open."
        )
        return True
    if not signature_header:
        return False
    try:
        for secreto in secretos:
            expected = 'sha256=' + hmac.new(
                secreto.encode('utf-8'),
                raw_body,
                hashlib.sha256,
            ).hexdigest()
            if hmac.compare_digest(expected, signature_header):
                return True
        return False
    except Exception:
        logger.exception("Error computando HMAC")
        return False


def responder_handshake(request, verify_token_esperado: str):
    """Maneja el handshake GET estándar de los webhooks Meta.

    Devuelve un tuple `(ok: bool, response_text: str | None, status: int)`.
    - Handshake válido → `(True, challenge, 200)`.
    - verify_token no matchea → `(False, 'forbidden', 403)`.
    - Sin parámetros suficientes → `(False, None, 0)` (caller decide).
    """
    mode = request.GET.get('hub.mode')
    token = request.GET.get('hub.verify_token')
    challenge = request.GET.get('hub.challenge')

    if not (mode and challenge is not None):
        return False, None, 0

    if mode != 'subscribe':
        return False, 'invalid_mode', 400
    if not token:
        return False, 'missing_verify_token', 400
    if token != verify_token_esperado:
        return False, 'forbidden', 403

    return True, challenge, 200


def extraer_phone_number_id(payload: dict) -> str | None:
    """Extrae `metadata.phone_number_id` del payload WA Cloud API."""
    try:
        for entry in payload.get('entry') or []:
            for change in entry.get('changes') or []:
                meta = (change.get('value') or {}).get('metadata') or {}
                if meta.get('phone_number_id'):
                    return meta['phone_number_id']
    except Exception:
        pass
    return None


def extraer_ig_user_id(payload: dict) -> str | None:
    """Extrae el IGSID del payload Instagram Graph API.

    `entry[].id` es el ig_user_id (cuenta Business); los `messaging[]`
    traen `sender.id` (IGSID del usuario) y `recipient.id` (IGSID del
    negocio, mismo que `entry.id`).
    """
    try:
        entries = payload.get('entry') or []
        for entry in entries:
            eid = entry.get('id')
            if eid:
                return eid
    except Exception:
        pass
    return None


def extraer_page_id(payload: dict) -> str | None:
    """Extrae el Page ID del payload Messenger (`entry[].id`)."""
    try:
        entries = payload.get('entry') or []
        for entry in entries:
            eid = entry.get('id')
            if eid:
                return eid
    except Exception:
        pass
    return None


def extraer_tipo_evento(payload: dict) -> str:
    """Detecta el `field` / tipo del evento para auditoría + ruteo."""
    try:
        entries = payload.get('entry') or []
        if not entries:
            return 'unknown'
        first = entries[0]
        # WA Cloud → entry.changes[0].field
        changes = first.get('changes') or []
        if changes:
            return changes[0].get('field') or 'unknown'
        # Messenger / IG → entry.messaging[0]
        messaging = first.get('messaging') or []
        if messaging:
            first_msg = messaging[0]
            if first_msg.get('message'):  return 'messages'
            if first_msg.get('postback'): return 'postback'
            if first_msg.get('reaction'): return 'reaction'
            if first_msg.get('read'):     return 'read'
            if first_msg.get('delivery'): return 'delivery'
            return 'messaging_other'
    except Exception:
        pass
    return 'unknown'
