"""Pipeline voz: STT (Whisper) -> LLM (Gemini via ApiKeyIA) -> TTS (Piper).

Se carga lazy en la primera llamada para no pegarle al arranque de Django.
Mantiene modelos en memoria (singletons modulares) porque Whisper y Piper
tardan ~2-5s en cargar. Compartirlos entre llamadas es la victoria facil.
"""
from __future__ import annotations

import audioop
import io
import logging
import os
import threading
import wave
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

SAMPLE_RATE_TELEFONICO = 8000
PROVEEDOR_GEMINI = 2

_whisper = None
_piper = None
_llm = None
_llm_modelo = ''
_llm_clave = None
_CANDADO_LLM = threading.Lock()
ESPERA_CANDADO_SEG = 25
TIEMPO_MAXIMO_LLM_SEG = 20


def _cargar_whisper():
    global _whisper
    if _whisper is not None:
        return _whisper
    from faster_whisper import WhisperModel
    size = os.getenv('VOZ_WHISPER_SIZE', 'small')
    device = os.getenv('VOZ_WHISPER_DEVICE', 'cpu')
    compute = os.getenv('VOZ_WHISPER_COMPUTE', 'int8')
    logger.info('[voz] cargando Whisper %s (%s/%s)', size, device, compute)
    _whisper = WhisperModel(size, device=device, compute_type=compute)
    return _whisper


def _cargar_piper():
    global _piper
    if _piper is not None:
        return _piper
    try:
        from piper import PiperVoice
    except ImportError:
        logger.warning('[voz] piper-tts no instalado')
        return None
    model_path = os.getenv('VOZ_PIPER_MODEL', 'media/piper/es_MX-ald-medium.onnx')
    if not Path(model_path).exists():
        logger.warning('[voz] modelo Piper no existe en %s', model_path)
        return None
    logger.info('[voz] cargando Piper %s', model_path)
    _piper = PiperVoice.load(model_path)
    return _piper


def _elegir_clave(perfil_id=None):
    """La clave Gemini de la voz, ya pasada por el control único (`exigir_clave`). Revisión 2026-12-08 (ronda 5): nunca la
    última clave Gemini de cualquier cuenta; con `perfil_id`, la clave propia de esa cuenta o, si no tiene, una de la
    plataforma (sin perfil); sin cuenta, solo una de la plataforma. `VOZ_APIKEY_ALIAS` filtra por alias. Una de la
    plataforma necesita el permiso de la cuenta en cada turno. Revisión 2026-12-08 (lote 3): lee la base y verifica
    FUERA del candado de la voz (`pensar`)."""
    from django.db.models import F, Q
    from agents_ai.providers.autorizacion import exigir_clave
    from agents_ai.providers.capacidades import solo_chat
    from crm.models import ApiKeyIA

    alias = os.getenv('VOZ_APIKEY_ALIAS', '').strip()
    qs = solo_chat(ApiKeyIA.objects.filter(proveedor=PROVEEDOR_GEMINI, estado=True, status=True))
    qs = qs.filter(Q(perfil_id=perfil_id) | Q(perfil__isnull=True)) if perfil_id else qs.filter(perfil__isnull=True)
    if alias:
        qs = qs.filter(alias=alias)
    obj = qs.order_by(F('perfil_id').asc(nulls_last=True), '-id').first()
    if obj is None:
        raise RuntimeError('No hay ApiKeyIA Gemini activa (proveedor=2) para esta cuenta ni de la plataforma.')
    exigir_clave(obj.descripcion, obj)
    return obj


def _configurar(obj):
    """El modelo Gemini configurado con la clave `obj` (ya elegida y verificada por `_elegir_clave`): `genai.configure`
    es global al proceso, así que se llama dentro del candado de la voz y solo si la clave cambió. Sin base ni red."""
    global _llm, _llm_modelo, _llm_clave
    if _llm is not None and _llm_clave is not None and _llm_clave.pk == obj.pk:
        return _llm, _llm_modelo
    from agents_ai.providers.autorizacion import exigir_clave
    import google.generativeai as genai
    genai.configure(api_key=exigir_clave(obj.descripcion, obj))
    _llm_clave = obj
    _llm_modelo = obj.modelo or 'gemini-1.5-flash'
    _llm = genai.GenerativeModel(_llm_modelo)
    logger.info('[voz] LLM listo alias=%s modelo=%s', obj.alias, _llm_modelo)
    return _llm, _llm_modelo


def _cargar_llm(perfil_id=None):
    """El modelo Gemini de la voz para la cuenta `perfil_id` (`_elegir_clave` + `_configurar`)."""
    return _configurar(_elegir_clave(perfil_id))


def transcribir_pcm(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE_TELEFONICO) -> str:
    whisper = _cargar_whisper()
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    buf.seek(0)
    segments, _ = whisper.transcribe(buf, language='es', beam_size=1)
    return ' '.join(s.text for s in segments).strip()


def pensar(texto_usuario: str, historial: Optional[list[tuple[str, str]]] = None, perfil_id=None) -> str:
    """Prompt minimo para llamada telefonica. Historial = lista (rol, texto). `perfil_id`: la cuenta del agente de la
    llamada (elige su clave en `_cargar_llm`). Revisión 2026-12-08 (ronda final): `genai.configure` es global al proceso
    y `GenerativeModel` de google-generativeai 0.8 no recibe su propia clave, así que elegir y configurar la clave y
    generar van bajo `_CANDADO_LLM`: dos llamadas a la vez de cuentas distintas no se cruzan la clave. Revisión
    2026-12-08 (lote 2): nadie espera el candado más de `ESPERA_CANDADO_SEG` (si no lo consigue, la frase neutra) y la
    llamada al proveedor tiene `TIEMPO_MAXIMO_LLM_SEG`: un proveedor colgado no deja a las demás llamadas esperando.
    Revisión 2026-12-08 (lote 3): elegir la clave (base y verificación) va antes y fuera del candado; dentro solo quedan
    configurar (sin base ni red) y generar, con su tiempo máximo."""
    historial = historial or []
    contexto = '\n'.join(
        f"{'Cliente' if rol == 'cliente' else 'Asistente'}: {t}"
        for rol, t in historial[-6:]
    )
    prompt = (
        'Eres asistente telefonico de una empresa. Responde en espanol, '
        'maximo 2 oraciones, natural para ser escuchado por telefono.\n\n'
        f'{contexto}\nCliente: {texto_usuario}\nAsistente:'
    )
    try:
        clave = _elegir_clave(perfil_id)
    except Exception as exc:
        logger.exception('[voz] LLM no disponible: %s', exc)
        return 'Disculpa, no puedo procesar tu consulta ahora. Gracias por llamar.'
    if not _CANDADO_LLM.acquire(timeout=ESPERA_CANDADO_SEG):
        logger.error('[voz] el LLM sigue ocupado tras %s s; esta llamada no espera más', ESPERA_CANDADO_SEG)
        return 'Disculpa, no puedo procesar tu consulta ahora. Gracias por llamar.'
    try:
        try:
            llm, _ = _configurar(clave)
        except Exception as exc:
            logger.exception('[voz] LLM no disponible: %s', exc)
            return 'Disculpa, no puedo procesar tu consulta ahora. Gracias por llamar.'
        try:
            resp = llm.generate_content(prompt, request_options={'timeout': TIEMPO_MAXIMO_LLM_SEG})
            return resp.text.strip()
        except Exception as exc:
            logger.exception('[voz] LLM fallo: %s', exc)
            return 'Disculpa, tuve un problema. Puedes repetir?'
    finally:
        _CANDADO_LLM.release()


def _piper_a_pcm(texto: str, target_rate: int) -> tuple[bytes, int]:
    """Piper -> PCM 16-bit mono al sample_rate pedido. Retorna (bytes, rate)."""
    piper = _cargar_piper()
    if piper is None:
        return b'', target_rate

    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        piper.synthesize(texto, wf)
    buf.seek(0)

    with wave.open(buf, 'rb') as wf_in:
        src_rate = wf_in.getframerate()
        src_width = wf_in.getsampwidth()
        pcm = wf_in.readframes(wf_in.getnframes())

    if src_width != 2:
        pcm = audioop.lin2lin(pcm, src_width, 2)
    if src_rate != target_rate:
        pcm, _ = audioop.ratecv(pcm, 2, 1, src_rate, target_rate, None)
    return pcm, target_rate


def sintetizar_ulaw(texto: str) -> bytes:
    """Sintetiza texto a mu-law 8kHz (formato Twilio)."""
    pcm, _ = _piper_a_pcm(texto, SAMPLE_RATE_TELEFONICO)
    if not pcm:
        return b''
    return audioop.lin2ulaw(pcm, 2)


def sintetizar_pcm(texto: str, sample_rate: int = 16000) -> bytes:
    """Sintetiza texto a PCM 16-bit mono al sample_rate pedido (para browser)."""
    pcm, _ = _piper_a_pcm(texto, sample_rate)
    return pcm
