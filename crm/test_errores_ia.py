"""Pruebas del clasificador de errores de los proveedores de IA (crm/errores_ia.py) y de su único punto de decisión
sobre una clave (crm/topes_ia.registrar_error_de_clave) en cada lugar que lo usa: mensajes entrantes, widget, servicio
web, chat de prueba, comentarios, Probar y Probar todas. Base SQLite en memoria (fastchatdj.ajustes_prueba_memoria);
las claves son falsas y ninguna prueba llama a un proveedor: las respuestas de ejemplo se arman a mano."""
import inspect
import json
import logging
import os
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import httpx  # noqa: E402
import openai  # noqa: E402
from django.core import checks  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.test import RequestFactory, SimpleTestCase, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm import errores_ia, topes_ia  # noqa: E402
from crm.errores_ia import CONTENIDO, CREDENCIAL, CUPO, DESCONOCIDO, PASAJERO, RITMO  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA  # noqa: E402

_entorno = {}
AHORA = datetime(2026, 11, 18, 15, 0, 0)
SECRETO = 'sk-PRUEBA-FALSA-NO-ES-REAL-0000-wxyz'
SECRETO_CLIENTE = 'sk-PRUEBA-FALSA-CLIENTE-1111-abcd'
PETICION = httpx.Request('POST', 'https://proveedor.invalid/v1/chat/completions')
DATOS_PRIVADOS = ('Plataforma principal', 'HUAWEI', 'Huawei', 'deepseek', 'ModelArts', 'gpt-4o', 'OpenAI', SECRETO,
                  SECRETO_CLIENTE, 'sk-', 'Error code', 'rate limit')


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()
    logging.disable(logging.CRITICAL)


def tearDownModule():
    logging.disable(logging.NOTSET)
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def de_openai(codigo, cuerpo, cabeceras=None, clase=openai.APIStatusError):
    """Un error del SDK de OpenAI (lo usan OpenAI, DeepSeek, Huawei MaaS y Ollama) con su respuesta HTTP real."""
    respuesta = httpx.Response(codigo, json=cuerpo, headers=cabeceras or {}, request=PETICION)
    return clase(f'Error code: {codigo} - {cuerpo}', response=respuesta, body=cuerpo.get('error', cuerpo))


def de_gemini(codigo, cuerpo, envuelto=True):
    """Un error del SDK de Google (google-genai) y, envuelto, como lo relanza langchain_google_genai."""
    from google.genai import errors
    clase = errors.ClientError if codigo < 500 else errors.ServerError
    original = clase(codigo, cuerpo)
    if not envuelto:
        return original
    from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError
    try:
        try:
            raise original
        except Exception as causa:
            raise ChatGoogleGenerativeAIError('Error calling model (ver causa)') from causa
    except Exception as final:
        return final


class ErrorDeClaude(Exception):
    """Misma forma que `anthropic.APIStatusError` (el SDK no está instalado aquí): status_code, response y body."""

    def __init__(self, codigo, cuerpo, cabeceras=None):
        super().__init__(f'Error code: {codigo} - {cuerpo}')
        self.status_code = codigo
        self.body = cuerpo
        self.response = httpx.Response(codigo, json=cuerpo, headers=cabeceras or {}, request=PETICION)


def gemini_429(quota_id, espera='34s', limite='15'):
    return {'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED', 'message': (
        'You exceeded your current quota, please check your plan and billing details. For more information on this '
        'error, head to: https://ai.google.dev/gemini-api/docs/rate-limits.\n* Quota exceeded for metric: '
        f'generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: {limite}\n'
        f'Please retry in {espera}.'), 'details': [
        {'@type': 'type.googleapis.com/google.rpc.QuotaFailure', 'violations': [{
            'quotaMetric': 'generativelanguage.googleapis.com/generate_content_free_tier_requests',
            'quotaId': quota_id, 'quotaValue': limite}]},
        {'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': espera}]}}


OPENAI = {
    'ritmo_rpm': (lambda: de_openai(429, {'error': {
        'message': 'Rate limit reached for gpt-4o-mini in organization org-x on requests per min (RPM): Limit 3, '
                   'Used 3, Requested 1. Please try again in 20s.',
        'type': 'requests', 'param': None, 'code': 'rate_limit_exceeded'}}, {'retry-after': '20'},
        openai.RateLimitError), RITMO),
    'ritmo_tpm_sin_cabecera': (lambda: de_openai(429, {'error': {
        'message': 'Rate limit reached for gpt-4o in organization org-x on tokens per min (TPM): Limit 30000, Used '
                   '29000, Requested 2500. Please try again in 3s.',
        'type': 'tokens', 'param': None, 'code': 'rate_limit_exceeded'}}, None, openai.RateLimitError), RITMO),
    'cupo_sin_saldo': (lambda: de_openai(429, {'error': {
        'message': 'You exceeded your current quota, please check your plan and billing details.',
        'type': 'insufficient_quota', 'param': None, 'code': 'insufficient_quota'}}, None, openai.RateLimitError),
        CUPO),
    'cupo_facturacion_inactiva': (lambda: de_openai(429, {'error': {
        'message': 'Your account is not active, please check your billing details on our website.',
        'type': 'billing_not_active', 'param': None, 'code': 'billing_not_active'}}, None, openai.RateLimitError),
        CUPO),
    'credencial': (lambda: de_openai(401, {'error': {
        'message': 'Incorrect API key provided: sk-abc***xyz. You can find your API key at '
                   'https://platform.openai.com/account/api-keys.',
        'type': 'invalid_request_error', 'param': None, 'code': 'invalid_api_key'}}, None,
        openai.AuthenticationError), CREDENCIAL),
    'pais_no_admitido_403': (lambda: de_openai(403, {'error': {
        'message': 'Country, region, or territory not supported', 'type': 'request_forbidden', 'param': None,
        'code': 'unsupported_country_region_territory'}}, None, openai.PermissionDeniedError), DESCONOCIDO),
    'contenido': (lambda: de_openai(400, {'error': {
        'message': 'Your request was rejected as a result of our safety system.', 'type': 'invalid_request_error',
        'param': None, 'code': 'content_policy_violation'}}, None, openai.BadRequestError), CONTENIDO),
    'contenido_azure': (lambda: de_openai(400, {'error': {
        'message': "The response was filtered due to the prompt triggering Azure OpenAI's content management "
                   'policy.', 'type': None, 'param': 'prompt', 'code': 'content_filter', 'status': 400,
        'innererror': {'code': 'ResponsibleAIPolicyViolation'}}}, None, openai.BadRequestError), CONTENIDO),
    'servidor_500': (lambda: de_openai(500, {'error': {
        'message': 'The server had an error while processing your request.', 'type': 'server_error'}}, None,
        openai.InternalServerError), PASAJERO),
    'saturado_503': (lambda: de_openai(503, {'error': {
        'message': 'The engine is currently overloaded, please try again later.', 'type': 'server_error'}}, None,
        openai.InternalServerError), PASAJERO),
    'tiempo_agotado': (lambda: openai.APITimeoutError(request=PETICION), PASAJERO),
    'sin_conexion': (lambda: openai.APIConnectionError(request=PETICION), PASAJERO),
    'modelo_inexistente': (lambda: de_openai(404, {'error': {
        'message': 'The model `gpt-9` does not exist or you do not have access to it.',
        'type': 'invalid_request_error', 'param': None, 'code': 'model_not_found'}}, None, openai.NotFoundError),
        DESCONOCIDO),
    'contexto_demasiado_largo': (lambda: de_openai(400, {'error': {
        'message': "This model's maximum context length is 128000 tokens.", 'type': 'invalid_request_error',
        'param': 'messages', 'code': 'context_length_exceeded'}}, None, openai.BadRequestError), DESCONOCIDO),
}

HUAWEI = {
    'ritmo_por_segundo': (lambda: de_openai(429, {
        'error_code': 'ModelArts.81101', 'error_msg': 'Too many requests, the rate limit is 1 times per second.'},
        None, openai.RateLimitError), RITMO),
    'ritmo_por_minuto': (lambda: de_openai(429, {
        'error_code': 'ModelArts.81101', 'error_msg': 'Too many requests, the rate limit is 60 times per minute.'},
        None, openai.RateLimitError), RITMO),
    'ritmo_tokens': (lambda: de_openai(429, {
        'error_code': 'ModelArts.81114',
        'error_msg': 'Too many requests, the rate limit is 100000 tokens per minute.'}, None,
        openai.RateLimitError), RITMO),
    'ritmo_pasarela': (lambda: de_openai(429, {
        'error_code': 'APIG.0308', 'error_msg': 'The throttling threshold has been reached: policy ip over '
                                                 'ratelimit,limit:200,time:1 minute'}, None,
        openai.RateLimitError), RITMO),
    'contenido_403': (lambda: de_openai(403, {
        'error_code': 'ModelArts.81011', 'error_msg': 'May contain sensitive information, please try again.'}, None,
        openai.PermissionDeniedError), CONTENIDO),
    'contenido_403_forma_openai': (lambda: de_openai(403, {'error': {
        'code': 'ModelArts.81011', 'message': 'Output text May contain sensitive information',
        'type': 'Forbidden'}}, None, openai.PermissionDeniedError), CONTENIDO),
    'credencial': (lambda: de_openai(401, {
        'error_code': 'ModelArts.81003', 'error_msg': 'Invalid authorization header.'}, None,
        openai.AuthenticationError), CREDENCIAL),
    'credencial_sin_cabecera_400': (lambda: de_openai(400, {
        'error_code': 'ModelArts.81002', 'error_msg': 'Failed to get the authorization header.'}, None,
        openai.BadRequestError), CREDENCIAL),
    'cuenta_en_mora_403': (lambda: de_openai(403, {
        'error_code': 'ModelArts.81112', 'error_msg': 'The resource is no longer available.'}, None,
        openai.PermissionDeniedError), CUPO),
    'cuenta_bloqueada_para_el_modelo_403': (lambda: de_openai(403, {
        'error_code': 'ModelArts.81017', 'error_msg': 'The account is blocked for this model version'}, None,
        openai.PermissionDeniedError), DESCONOCIDO),
    'modelo_inexistente': (lambda: de_openai(404, {
        'error_code': 'ModelArts.81009', 'error_msg': 'Invalid model.'}, None, openai.NotFoundError), DESCONOCIDO),
    'servidor_503': (lambda: de_openai(503, {
        'error_code': 'ModelArts.81104', 'error_msg': 'Backend server error.'}, None, openai.InternalServerError),
        PASAJERO),
    'tiempo_agotado_504': (lambda: de_openai(504, {
        'error_code': 'ModelArts.81110', 'error_msg': 'Server process timeout.'}, None, openai.InternalServerError),
        PASAJERO),
}

DEEPSEEK = {
    'cupo_402': (lambda: de_openai(402, {'error': {
        'message': 'Insufficient Balance', 'type': 'unknown_error', 'param': None,
        'code': 'invalid_request_error'}}), CUPO),
    'ritmo': (lambda: de_openai(429, {'error': {
        'message': 'Rate Limit Reached', 'type': 'rate_limit_error', 'param': None, 'code': None}}, None,
        openai.RateLimitError), RITMO),
    'credencial': (lambda: de_openai(401, {'error': {
        'message': 'Authentication Fails, Your api key: ****wxyz is invalid', 'type': 'authentication_error',
        'param': None, 'code': 'invalid_request_error'}}, None, openai.AuthenticationError), CREDENCIAL),
    'contenido': (lambda: de_openai(400, {'error': {
        'message': 'Content Exists Risk', 'type': 'invalid_request_error', 'param': None,
        'code': 'invalid_request_error'}}, None, openai.BadRequestError), CONTENIDO),
    'saturado_503': (lambda: de_openai(503, {'error': {
        'message': 'Server overloaded, please retry later', 'type': 'server_error'}}, None,
        openai.InternalServerError), PASAJERO),
}

GEMINI = {
    'ritmo_por_minuto': (lambda: de_gemini(429, gemini_429('GenerateRequestsPerMinutePerProjectPerModel-FreeTier')),
                         RITMO),
    'ritmo_por_minuto_sin_envolver': (lambda: de_gemini(
        429, gemini_429('GenerateContentInputTokensPerModelPerMinute'), envuelto=False), RITMO),
    'cupo_diario': (lambda: de_gemini(429, gemini_429('GenerateRequestsPerDayPerProjectPerModel-FreeTier',
                                                       espera='23s', limite='200')), CUPO),
    'ritmo_mensaje_clasico': (lambda: de_gemini(429, {'error': {
        'code': 429, 'status': 'RESOURCE_EXHAUSTED',
        'message': 'Resource has been exhausted (e.g. check quota).'}}), RITMO),
    'ritmo_codigo_nuevo': (lambda: de_gemini(429, {'error': {
        'code': 'rate_limit_exceeded', 'message': 'Per-minute request limit exceeded.'}}), RITMO),
    'cupo_diario_codigo_nuevo': (lambda: de_gemini(429, {'error': {
        'code': 'quota_exceeded', 'message': 'You exceeded your daily quota.'}}), CUPO),
    'cupo_prepago_402': (lambda: de_gemini(402, {'error': {
        'code': 'payment_required', 'message': 'The Prepay credit balance is depleted.'}}), CUPO),
    'cupo_prepago_429': (lambda: de_gemini(429, {'error': {
        'code': 429, 'status': 'RESOURCE_EXHAUSTED',
        'message': 'Your prepayment credits are depleted. Please go to AI Studio to manage your project and '
                   'billing.'}}), CUPO),
    'credencial_400': (lambda: de_gemini(400, {'error': {
        'code': 400, 'status': 'INVALID_ARGUMENT', 'message': 'API key not valid. Please pass a valid API key.',
        'details': [{'@type': 'type.googleapis.com/google.rpc.ErrorInfo', 'reason': 'API_KEY_INVALID',
                     'domain': 'googleapis.com'}]}}), CREDENCIAL),
    'credencial_filtrada_403': (lambda: de_gemini(403, {'error': {
        'code': 403, 'status': 'PERMISSION_DENIED',
        'message': 'Your API key was reported as leaked. Please use another API key.'}}), CREDENCIAL),
    'permiso_403': (lambda: de_gemini(403, {'error': {
        'code': 403, 'status': 'PERMISSION_DENIED',
        'message': 'Your project has been denied access. Please contact support.'}}), DESCONOCIDO),
    'contenido': (lambda: ValueError('The response was blocked due to SAFETY. block_reason: SAFETY'), CONTENIDO),
    'contenido_codigo_nuevo': (lambda: de_gemini(400, {'error': {
        'code': 'prohibited_content', 'message': 'Generation was blocked.'}}), CONTENIDO),
    'saturado_503': (lambda: de_gemini(503, {'error': {
        'code': 503, 'status': 'UNAVAILABLE', 'message': 'The model is overloaded. Please try again later.'}}),
        PASAJERO),
    'tiempo_agotado_504': (lambda: de_gemini(504, {'error': {
        'code': 504, 'status': 'DEADLINE_EXCEEDED', 'message': 'Deadline expired before operation could complete.'}}),
        PASAJERO),
    'modelo_inexistente': (lambda: de_gemini(404, {'error': {
        'code': 404, 'status': 'NOT_FOUND',
        'message': 'models/gemini-9 is not found for API version v1beta, or is not supported for generateContent.'}}),
        DESCONOCIDO),
}

CLAUDE = {
    'credencial': (lambda: ErrorDeClaude(401, {'type': 'error', 'error': {
        'type': 'authentication_error', 'message': 'invalid x-api-key'}, 'request_id': 'req_011C'}), CREDENCIAL),
    'ritmo': (lambda: ErrorDeClaude(429, {'type': 'error', 'error': {
        'type': 'rate_limit_error',
        'message': "This request would exceed your organization's rate limit of 50,000 input tokens per minute."},
        'request_id': 'req_011C'}, {'retry-after': '12'}), RITMO),
    'cupo_tope_de_gasto_429': (lambda: ErrorDeClaude(429, {'type': 'error', 'error': {
        'type': 'rate_limit_error', 'message': 'You have reached your API usage limits: monthly spend cap.',
        'details': {'error_code': 'enforced_spend_limit_reached'}}, 'request_id': 'req_018E'}), CUPO),
    'cupo_saldo_400': (lambda: ErrorDeClaude(400, {'type': 'error', 'error': {
        'type': 'invalid_request_error',
        'message': 'Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to '
                   'upgrade or purchase credits.'}, 'request_id': 'req_011C'}), CUPO),
    'cupo_facturacion_402': (lambda: ErrorDeClaude(402, {'type': 'error', 'error': {
        'type': 'billing_error', 'message': "There's an issue with your billing or payment information."},
        'request_id': 'req_011C'}), CUPO),
    'permiso_403': (lambda: ErrorDeClaude(403, {'type': 'error', 'error': {
        'type': 'permission_error',
        'message': 'Your API key does not have permission to use the specified resource.'},
        'request_id': 'req_011C'}), DESCONOCIDO),
    'saturado_529': (lambda: ErrorDeClaude(529, {'type': 'error', 'error': {
        'type': 'overloaded_error', 'message': 'Overloaded'}, 'request_id': 'req_011C'}), PASAJERO),
    'tiempo_agotado_504': (lambda: ErrorDeClaude(504, {'type': 'error', 'error': {
        'type': 'timeout_error', 'message': 'The request timed out while processing.'},
        'request_id': 'req_011C'}), PASAJERO),
    'servidor_500': (lambda: ErrorDeClaude(500, {'type': 'error', 'error': {
        'type': 'api_error', 'message': 'An unexpected error has occurred.'}, 'request_id': 'req_011C'}), PASAJERO),
    'contenido': (lambda: ErrorDeClaude(400, {'type': 'error', 'error': {
        'type': 'invalid_request_error', 'message': 'Output blocked by content filtering policy'},
        'request_id': 'req_011C'}), CONTENIDO),
    'modelo_inexistente': (lambda: ErrorDeClaude(404, {'type': 'error', 'error': {
        'type': 'not_found_error', 'message': 'model: claude-9'}, 'request_id': 'req_011C'}), DESCONOCIDO),
}

MUESTRAS = {
    CREDENCIAL: OPENAI['credencial'][0],
    CUPO: OPENAI['cupo_sin_saldo'][0],
    RITMO: lambda: de_openai(429, {'error_code': 'ModelArts.81101',
                                   'error_msg': 'Too many requests, the rate limit is 1 times per second.'},
                             {'retry-after': '7'}, openai.RateLimitError),
    CONTENIDO: HUAWEI['contenido_403'][0],
    PASAJERO: OPENAI['tiempo_agotado'][0],
    DESCONOCIDO: OPENAI['contexto_demasiado_largo'][0],
}
EFECTO_EN_GLOBAL = {CREDENCIAL: 'desactivada', CUPO: 'sin_cupo', RITMO: 'pausa_corta', CONTENIDO: 'sin_cambio',
                    PASAJERO: 'sin_cambio', DESCONOCIDO: 'sin_cambio'}
EFECTO_EN_CLIENTE = dict(EFECTO_EN_GLOBAL, **{CUPO: 'desactivada'})


class ClasificadorTest(SimpleTestCase):
    def comprobar(self, proveedor, casos):
        for nombre, (fabrica, esperada) in casos.items():
            with self.subTest(proveedor=proveedor, caso=nombre):
                self.assertEqual(errores_ia.clasificar(fabrica()).clase, esperada)

    def test_respuestas_de_openai(self):
        self.comprobar('openai', OPENAI)

    def test_respuestas_de_huawei_maas(self):
        self.comprobar('huawei', HUAWEI)

    def test_respuestas_de_deepseek(self):
        self.comprobar('deepseek', DEEPSEEK)

    def test_respuestas_de_gemini(self):
        self.comprobar('gemini', GEMINI)

    def test_respuestas_de_claude(self):
        self.comprobar('claude', CLAUDE)

    def test_hay_un_ejemplo_de_cada_clase_por_proveedor(self):
        for proveedor, casos in (('openai', OPENAI), ('huawei', HUAWEI), ('gemini', GEMINI), ('claude', CLAUDE)):
            self.assertEqual({esperada for _, esperada in casos.values()}, set(errores_ia.CLASES), proveedor)

    def test_el_codigo_http_real_manda_sobre_el_texto(self):
        con_texto_de_cupo = de_openai(503, {'error': {'message': 'quota service unavailable, invalid api key cache'}})
        self.assertEqual(errores_ia.clasificar(con_texto_de_cupo).clase, PASAJERO)
        con_401_en_el_texto = de_openai(429, {'error': {'message': 'limit hit on node 401', 'code': None}})
        self.assertEqual(errores_ia.clasificar(con_401_en_el_texto).clase, RITMO)
        self.assertEqual(errores_ia.codigo_http(de_gemini(429, gemini_429('X'))), 429)
        self.assertIsNone(errores_ia.codigo_http(openai.APITimeoutError(request=PETICION)))

    def test_respeta_la_espera_que_pide_el_proveedor(self):
        self.assertEqual(errores_ia.clasificar(OPENAI['ritmo_rpm'][0]()).espera_seg, 20)
        self.assertEqual(errores_ia.clasificar(OPENAI['ritmo_tpm_sin_cabecera'][0]()).espera_seg, 3)
        self.assertEqual(errores_ia.clasificar(GEMINI['ritmo_por_minuto'][0]()).espera_seg, 34)
        self.assertEqual(errores_ia.clasificar(CLAUDE['ritmo'][0]()).espera_seg, 12)
        en_milisegundos = de_openai(429, {'error': {'code': 'rate_limit_exceeded'}}, {'retry-after-ms': '1500'})
        self.assertEqual(errores_ia.clasificar(en_milisegundos).espera_seg, 1.5)
        con_fecha = de_openai(429, {'error': {'code': 'rate_limit_exceeded'}},
                              {'retry-after': 'Wed, 21 Oct 2015 07:28:00 GMT'})
        self.assertEqual(errores_ia.clasificar(con_fecha).espera_seg, 0)
        for texto, segundos in (('34s', 34), ('1m30s', 90), ('250ms', 0.25), ('7', 7), ('2 minutes', 120)):
            self.assertEqual(errores_ia._segundos(texto), segundos, texto)
        for basura in ('', 'pronto', None, True, float('inf'), 'nan', -3):
            self.assertIsNone(errores_ia._segundos(basura), basura)

    def test_la_cuota_diaria_es_cupo_del_dia_aunque_traiga_una_espera_corta(self):
        diaria = errores_ia.clasificar(GEMINI['cupo_diario'][0]())
        self.assertEqual((diaria.clase, diaria.periodo, diaria.espera_seg), (CUPO, 'dia', 23))
        self.assertEqual(errores_ia.clasificar(GEMINI['cupo_diario_codigo_nuevo'][0]()).periodo, 'dia')
        self.assertEqual(errores_ia.clasificar(OPENAI['cupo_sin_saldo'][0]()).periodo, '')
        por_dia_con_espera = de_openai(429, {'error': {
            'message': 'Rate limit reached on requests per day (RPD): Limit 200, Used 200. Please try again in 7m12s.',
            'code': 'rate_limit_exceeded'}})
        self.assertEqual(errores_ia.clasificar(por_dia_con_espera).clase, RITMO)
        por_dia_sin_espera = de_openai(429, {'error': {
            'message': 'Rate limit exceeded: free-models-per-day.', 'code': 429}})
        self.assertEqual(errores_ia.clasificar(por_dia_sin_espera).clase, CUPO)

    def test_ante_la_duda_un_429_es_ritmo(self):
        class SoloCodigo(Exception):
            status_code = 429
        for dudoso in (SoloCodigo('Too Many'), SoloCodigo(''), Exception('Error code: 429 - limit'),
                       de_openai(429, {'detail': 'slow down'}), httpx.Response(429, request=PETICION),
                       {'error': {'code': 429, 'message': 'Too Many Requests'}}):
            self.assertEqual(errores_ia.clasificar(dudoso).clase, RITMO, repr(dudoso))

    def test_el_texto_solo_decide_como_ultimo_recurso(self):
        casos = {
            '429 quota exceeded': CUPO, 'quota': CUPO, 'insufficient_quota': CUPO, '401 invalid api key': CREDENCIAL,
            'Error code: 429 - limit': RITMO, 'too many requests': RITMO,
            '403 ModelArts.81011 Output text May contain sensitive information': CONTENIDO,
            'Request timed out.': PASAJERO, 'Connection error.': PASAJERO, 'Error code: 502': PASAJERO,
            'Unexpected response, trace id req_7f429c1': DESCONOCIDO, 'request 104291 failed': DESCONOCIDO,
            'modelo m-a429b no existe': DESCONOCIDO, "name 'resultado' is not defined": DESCONOCIDO,
            '403 Forbidden': DESCONOCIDO, 'permission denied': DESCONOCIDO, '': DESCONOCIDO,
            '402 Insufficient Balance': CUPO, 'Error code: 401 - Incorrect API key provided': CREDENCIAL,
        }
        for texto, esperada in casos.items():
            self.assertEqual(errores_ia.clasificar(Exception(texto)).clase, esperada, texto)
            self.assertEqual(errores_ia.clasificar(texto).clase, esperada, texto)

    def test_un_401_o_un_402_sueltos_en_un_texto_no_bastan_para_tocar_la_clave(self):
        propios = (
            KeyError('401'), KeyError('402'), Exception('401'), Exception('Error code: 402'),
            Exception('duplicate key value violates unique constraint "whatsapp_traza_pkey" DETAIL: Key '
                      '(conversacion_id)=(401) already exists.'),
            RuntimeError('La herramienta falló: 401 Unauthorized del sistema del cliente'),
            ValueError('se esperaban 402 filas'),
        )
        for error in propios:
            clasificacion = errores_ia.clasificar(error)
            self.assertEqual((clasificacion.clase, clasificacion.codigo_http), (DESCONOCIDO, None), repr(error))
        con_respuesta = de_openai(401, {'error': {'message': 'Unauthorized'}}, None, openai.AuthenticationError)
        self.assertEqual(errores_ia.clasificar(con_respuesta).clase, CREDENCIAL)
        self.assertEqual(errores_ia.clasificar({'error': {'code': 402, 'message': 'pago pendiente'}}).clase, CUPO)

    def test_errores_de_red_sin_respuesta_son_pasajeros(self):
        for error in (TimeoutError('timed out'), ConnectionResetError(104, 'Connection reset by peer'),
                      httpx.ReadTimeout('lento'), httpx.ConnectError('sin ruta'), OSError('raro')):
            esperada = DESCONOCIDO if type(error) is OSError else PASAJERO
            self.assertEqual(errores_ia.clasificar(error).clase, esperada, repr(error))

    def test_nunca_lanza_y_lo_que_no_entiende_es_desconocido(self):
        class Roto(Exception):
            def __str__(self):
                raise RuntimeError('ni siquiera se deja leer')
        ciclo = Exception('a')
        ciclo.__cause__ = ciclo
        for entrada in (None, Roto(), ciclo, object(), 42, [], {}, {'error': None}, b'bytes'):
            self.assertEqual(errores_ia.clasificar(entrada).clase, DESCONOCIDO, repr(type(entrada)))

    def test_el_texto_seguro_tapa_la_clave(self):
        crudo = Exception(f'Incorrect API key provided: {SECRETO}. Authorization: Bearer {SECRETO} '
                          f'url=https://x.invalid/v1?key=AIzaSyFALSA_0123456789abcdef api_key: "{SECRETO_CLIENTE}"')
        for texto in (errores_ia.texto_seguro(crudo, SECRETO), errores_ia.texto_seguro(crudo),
                      errores_ia.resumen(errores_ia.clasificar(crudo), crudo, SECRETO)):
            for secreto in (SECRETO, SECRETO_CLIENTE, 'AIzaSyFALSA_0123456789abcdef', 'NO-ES-REAL'):
                self.assertNotIn(secreto, texto)
        self.assertLessEqual(len(errores_ia.texto_seguro('x' * 5000)), 300)
        self.assertNotIn('\n', errores_ia.texto_seguro('uno\ndos'))
        try:
            raise ValueError(SECRETO)
        except ValueError as ex:
            pila = errores_ia.pila_segura(ex)
        self.assertIn('test_errores_ia.py', pila)
        self.assertNotIn(SECRETO, pila)

    def test_la_traza_de_un_fallo_propio_no_arrastra_el_texto_del_proveedor(self):
        try:
            try:
                raise Exception(f'Error code: 401 - Incorrect API key provided: {SECRETO}')
            except Exception:
                raise RuntimeError(f'BD caída al guardar la key {SECRETO_CLIENTE}')
        except RuntimeError as propio:
            traza = errores_ia.traza_propia(propio, SECRETO_CLIENTE)
        self.assertIn('RuntimeError: BD caída al guardar la key ****', traza)
        self.assertIn('test_errores_ia.py', traza)
        for ajeno in (SECRETO, SECRETO_CLIENTE, 'Incorrect API key', 'During handling'):
            self.assertNotIn(ajeno, traza)
        self.assertEqual(errores_ia.traza_propia(None), 'NoneType: None')

    def test_el_modulo_no_depende_de_django_ni_de_los_sdk(self):
        fuente = inspect.getsource(errores_ia)
        for prohibido in ('import django', 'from django', 'import openai', 'import anthropic', 'from google',
                          'import httpx', 'import requests'):
            self.assertNotIn(prohibido, fuente)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create(username='jefe_ei', email='jefe_ei@ejemplo.com', is_superuser=True,
                                           is_staff=True)
        cls.cliente = Usuario.objects.create(username='cliente_ei', email='cliente_ei@ejemplo.com')
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.cliente, nombre_empresa='Cliente Demo')

    def setUp(self):
        cache.clear()
        avisos = mock.patch('whatsapp.trazas.notificar_superusers_error', return_value=True)
        self.avisar = avisos.start()
        self.addCleanup(avisos.stop)
        al_duenio = mock.patch('core.funciones.notificacion')
        self.al_duenio = al_duenio.start()
        self.addCleanup(al_duenio.stop)

    def global_(self, alias='Plataforma principal', descripcion=SECRETO, **extra):
        return ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=descripcion, alias=alias, proveedor=7,
                                       modelo='deepseek-v4.1-flash', **extra)

    def propia(self, alias='Clave del cliente', descripcion=SECRETO_CLIENTE, **extra):
        return ApiKeyIA.objects.create(perfil=self.perfil, descripcion=descripcion, alias=alias, proveedor=3,
                                       modelo='gpt-4o-mini', **extra)

    def agente(self, *claves, nombre='Asistente'):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre=nombre)
        agente.apikey.set(claves)
        return agente

    def estado(self, clave):
        clave.refresh_from_db()
        if not clave.estado:
            return 'desactivada'
        if topes_ia.sin_cupo(clave):
            return 'sin_cupo'
        return 'pausa_corta' if topes_ia.en_pausa_de_ritmo(clave) else 'sin_cambio'

    def sin_datos_privados(self, texto):
        for dato in DATOS_PRIVADOS:
            self.assertNotIn(dato, texto)

    def por_clase(self):
        for clase, fabrica in MUESTRAS.items():
            cache.clear()
            self.avisar.reset_mock()
            self.al_duenio.reset_mock()
            with self.subTest(clase=clase):
                yield clase, fabrica()


class EfectosTest(Base):
    def test_cada_clase_en_una_clave_global(self):
        for clase, error in self.por_clase():
            clave = self.global_(alias=f'Plataforma principal {clase}')
            resultado = topes_ia.registrar_error_de_clave(clave, error, origen='whatsapp', ahora=AHORA)
            self.assertEqual((resultado.clase, resultado.efecto), (clase, EFECTO_EN_GLOBAL[clase]))
            self.assertEqual(self.estado(clave), EFECTO_EN_GLOBAL[clase])
            self.assertEqual(self.avisar.call_count, 1 if clase in (CREDENCIAL, CUPO, RITMO) else 0)
            self.al_duenio.assert_not_called()
            if self.avisar.called:
                self.assertEqual(self.avisar.call_args.args[2], topes_ia.URL_CLAVES)

    def test_cada_clase_en_una_clave_de_cliente(self):
        for clase, error in self.por_clase():
            clave = self.propia(alias=f'Clave {clase}')
            resultado = topes_ia.registrar_error_de_clave(clave, error, origen='probar', ahora=AHORA)
            self.assertEqual((resultado.clase, resultado.efecto), (clase, EFECTO_EN_CLIENTE[clase]))
            self.assertEqual(self.estado(clave), EFECTO_EN_CLIENTE[clase])
            self.assertEqual(self.al_duenio.call_count, 1 if clase in (CREDENCIAL, CUPO, RITMO) else 0)
            self.assertEqual(self.avisar.call_count, 1 if clase in (CREDENCIAL, CUPO) else 0)

    def test_los_avisos_de_una_clave_de_cliente_llegan_a_su_duenio_desde_cualquier_punto(self):
        for origen in ('widget', 'api', 'comentarios', 'whatsapp'):
            for clase in (CREDENCIAL, CUPO, RITMO):
                cache.clear()
                self.avisar.reset_mock()
                self.al_duenio.reset_mock()
                with self.subTest(origen=origen, clase=clase):
                    clave = self.propia(alias='Mi OpenAI <b>')
                    for _ in range(3):
                        resultado = topes_ia.registrar_error_de_clave(clave, MUESTRAS[clase](), origen=origen,
                                                                      ahora=AHORA)
                        ApiKeyIA.objects.filter(pk=clave.pk).update(estado=True)
                        clave.refresh_from_db()
                    self.assertEqual(self.al_duenio.call_count, 1)
                    aviso = self.al_duenio.call_args.kwargs
                    self.assertEqual((aviso['destinatario'], aviso['url']), (self.cliente, '/crm/entrenamiento/'))
                    self.assertIn('«Mi OpenAI <b>»', aviso['titulo'])
                    esperado = (topes_ia.TEXTO_RITMO_AL_DUENIO if clase == RITMO
                                else topes_ia.texto_de_error(resultado))
                    self.assertEqual(aviso['cuerpo'], f'{esperado} Se detectó en: {topes_ia.ORIGENES[origen]}.')
                    self.sin_datos_privados(aviso['titulo'].replace('Mi OpenAI', '') + aviso['cuerpo'])
                    if clase == RITMO:
                        self.avisar.assert_not_called()
                        continue
                    self.assertEqual(self.avisar.call_count, 1)
                    titulo, cuerpo, url = self.avisar.call_args.args[:3]
                    self.assertIn('del cliente «Cliente Demo»', cuerpo)
                    self.assertIn('«Mi OpenAI &lt;b&gt;»', cuerpo)
                    self.assertIn('La corrige el cliente en su pantalla de claves; ya tiene el aviso.', cuerpo)
                    self.assertEqual(url, '')
                    for ajeno in ('Configurar IA', 'Vuelve a activarla', 'pide más capacidad', '<b>'):
                        self.assertNotIn(ajeno, titulo + cuerpo)

    def test_si_el_aviso_al_duenio_falla_el_efecto_se_mantiene_y_el_administrador_lo_sabe(self):
        clave = self.propia()
        self.al_duenio.side_effect = RuntimeError('sin campanita')
        resultado = topes_ia.registrar_error_de_clave(clave, MUESTRAS[CREDENCIAL](), origen='widget', ahora=AHORA)
        self.assertEqual((resultado.efecto, self.estado(clave)), ('desactivada', 'desactivada'))
        self.assertIn('no se le pudo avisar', self.avisar.call_args.args[1])
        self.al_duenio.side_effect = None
        ApiKeyIA.objects.filter(pk=clave.pk).update(estado=True)
        clave.refresh_from_db()
        topes_ia.registrar_error_de_clave(clave, MUESTRAS[CREDENCIAL](), origen='widget', ahora=AHORA)
        self.assertEqual(self.al_duenio.call_count, 2)

    def test_una_clave_sin_perfil_no_rompe_los_avisos(self):
        """Revisión 2026-12-08 (lote 2): una clave sin perfil (global o no) es de la plataforma también ante un error:
        con una credencial rechazada se desactiva y el aviso es el de una clave de la plataforma, al administrador."""
        clave = ApiKeyIA.objects.create(perfil=None, es_global=False, descripcion='sk-falsa-suelta-0000',
                                        alias='Suelta', proveedor=3)
        resultado = topes_ia.registrar_error_de_clave(clave, MUESTRAS[CREDENCIAL](), origen='api', ahora=AHORA)
        self.assertEqual((resultado.efecto, self.estado(clave)), ('desactivada', 'desactivada'))
        self.al_duenio.assert_not_called()
        self.assertEqual(self.avisar.call_args.args[0], topes_ia.AVISOS_DE_CLAVE_GLOBAL[CREDENCIAL][0])
        self.assertIn('«Suelta»', self.avisar.call_args.args[1])

    def test_una_clave_sin_perfil_sin_cupo_queda_en_pausa(self):
        """Revisión 2026-12-08 (lote 2): sin cupo, una clave sin perfil y no global queda en pausa hasta fin del período
        como una global (`sin_cupo` la ve); no se desactiva."""
        clave = ApiKeyIA.objects.create(perfil=None, es_global=False, descripcion='sk-falsa-suelta-cupo',
                                        alias='Suelta', proveedor=3)
        resultado = topes_ia.registrar_error_de_clave(clave, MUESTRAS[CUPO](), origen='whatsapp', ahora=AHORA)
        clave.refresh_from_db()
        self.assertEqual((resultado.efecto, clave.estado), (topes_ia.EFECTO_SIN_CUPO, True))
        self.assertTrue(topes_ia.sin_cupo(clave))

    def test_la_clave_propia_de_un_administrador_no_duplica_el_aviso(self):
        perfil = PerfilNegocioIA.objects.create(usuario=self.admin, nombre_empresa='Plataforma')
        clave = ApiKeyIA.objects.create(perfil=perfil, descripcion='sk-falsa-admin-0000', alias='Del jefe', proveedor=3)
        topes_ia.registrar_error_de_clave(clave, MUESTRAS[CREDENCIAL](), origen='chat_prueba', ahora=AHORA)
        self.assertEqual(self.al_duenio.call_args.kwargs['destinatario'], self.admin)
        self.assertEqual(self.al_duenio.call_args.kwargs['url'], topes_ia.URL_CLAVES)
        self.avisar.assert_not_called()

    def test_un_limite_de_ritmo_no_pausa_hasta_fin_de_periodo(self):
        from whatsapp import estado_compartido
        clave = self.global_()
        with mock.patch('whatsapp.estado_compartido.set', wraps=estado_compartido.set) as marcar:
            resultado = topes_ia.registrar_error_de_clave(clave, MUESTRAS[RITMO](), origen='whatsapp', ahora=AHORA)
        self.assertEqual((resultado.efecto, resultado.pausa_seg), ('pausa_corta', 7))
        marcar.assert_called_once_with(topes_ia._marca_ritmo(clave), 1, ttl=7)
        self.assertFalse(topes_ia.sin_cupo(clave))
        clave.refresh_from_db()
        self.assertTrue(clave.estado)
        self.assertFalse(clave.msgerror)

    def test_la_pausa_corta_respeta_retry_after_dentro_de_los_limites(self):
        self.assertEqual(topes_ia._pausa_de_ritmo(None), topes_ia.PAUSA_RITMO_SEG)
        self.assertEqual(topes_ia._pausa_de_ritmo(20), 20)
        self.assertEqual(topes_ia._pausa_de_ritmo(0.2), topes_ia.PAUSA_RITMO_MIN_SEG)
        self.assertEqual(topes_ia._pausa_de_ritmo(86400), topes_ia.PAUSA_RITMO_MAX_SEG)
        self.assertLessEqual(topes_ia.PAUSA_RITMO_MAX_SEG, 300)

    def test_en_pausa_corta_responde_el_respaldo_y_sin_respaldo_la_clave_sigue_respondiendo(self):
        respaldo = self.global_('Respaldo', descripcion='sk-falsa-respaldo-0000')
        principal = self.global_(clave_respaldo=respaldo)
        sola = self.propia('Sola')
        agente = self.agente(principal)
        self.assertEqual(topes_ia.claves_para(agente, AHORA), [principal, respaldo])
        topes_ia.registrar_error_de_clave(principal, MUESTRAS[RITMO](), origen='whatsapp', ahora=AHORA)
        topes_ia.registrar_error_de_clave(sola, MUESTRAS[RITMO](), origen='whatsapp', ahora=AHORA)
        self.assertEqual(topes_ia.claves_para(agente, AHORA), [respaldo, principal])
        self.assertEqual(topes_ia.clave_disponible(principal, AHORA), respaldo)
        self.assertEqual(topes_ia.claves_para(self.agente(sola, nombre='Uno'), AHORA), [sola])
        self.assertEqual(topes_ia.clave_disponible(sola, AHORA), sola)
        self.assertFalse(topes_ia.evaluar_topes(agente=self.agente(sola, nombre='Dos'), ahora=AHORA).cortar)
        cache.clear()
        self.assertEqual(topes_ia.claves_para(agente, AHORA), [principal, respaldo])

    def test_clave_disponible_excluye_las_ya_probadas(self):
        respaldo = self.propia('Respaldo', descripcion='sk-falsa-respaldo-1111')
        principal = self.propia(clave_respaldo=respaldo)
        self.assertEqual(topes_ia.clave_disponible(principal, AHORA), principal)
        self.assertEqual(topes_ia.clave_disponible(principal, AHORA, excluir={principal.id}), respaldo)
        self.assertIsNone(topes_ia.clave_disponible(principal, AHORA, excluir={principal.id, respaldo.id}))

    def test_el_cupo_diario_pausa_hasta_fin_del_dia_y_el_de_saldo_hasta_fin_del_periodo(self):
        from whatsapp import estado_compartido
        for fabrica, ttl in ((GEMINI['cupo_diario'][0], topes_ia.segundos_hasta_fin('dia', AHORA)),
                             (OPENAI['cupo_sin_saldo'][0], topes_ia.segundos_hasta_fin('mes', AHORA))):
            clave = self.global_(alias=f'Plataforma {ttl}')
            with mock.patch('whatsapp.estado_compartido.set', wraps=estado_compartido.set) as marcar:
                self.assertEqual(topes_ia.registrar_error_de_clave(clave, fabrica(), ahora=AHORA).efecto, 'sin_cupo')
            marcar.assert_called_once_with(topes_ia._marca_cupo(clave), 1, ttl=ttl)

    def test_un_aviso_por_clave_y_por_clase_sin_repetir(self):
        clave, otra = self.global_(), self.global_('Otra', descripcion='sk-falsa-otra-000000')
        for _ in range(3):
            topes_ia.registrar_error_de_clave(clave, MUESTRAS[RITMO](), origen='whatsapp', ahora=AHORA)
        self.assertEqual(self.avisar.call_count, 1)
        topes_ia.registrar_error_de_clave(otra, MUESTRAS[RITMO](), origen='widget', ahora=AHORA)
        self.assertEqual(self.avisar.call_count, 2)
        for _ in range(2):
            topes_ia.registrar_error_de_clave(clave, MUESTRAS[CUPO](), origen='api', ahora=AHORA)
        self.assertEqual(self.avisar.call_count, 3)
        for _ in range(2):
            topes_ia.registrar_error_de_clave(clave, MUESTRAS[CREDENCIAL](), origen='probar', ahora=AHORA)
        self.assertEqual(self.avisar.call_count, 4)
        for clase in (CONTENIDO, PASAJERO, DESCONOCIDO):
            topes_ia.registrar_error_de_clave(otra, MUESTRAS[clase](), origen='whatsapp', ahora=AHORA)
        self.assertEqual(self.avisar.call_count, 4)

    def test_ni_avisos_ni_motivo_ni_registro_llevan_la_clave(self):
        logging.disable(logging.NOTSET)
        self.addCleanup(logging.disable, logging.CRITICAL)
        clave = self.global_()
        con_clave = de_openai(401, {'error': {'message': f'Incorrect API key provided: {SECRETO}.',
                                              'code': 'invalid_api_key'}}, None, openai.AuthenticationError)
        with self.assertLogs('crm.topes_ia', level='WARNING') as registro:
            topes_ia.registrar_error_de_clave(clave, con_clave, origen='whatsapp', ahora=AHORA)
        clave.refresh_from_db()
        avisado = json.dumps([list(llamada.args) for llamada in self.avisar.call_args_list], ensure_ascii=False)
        for texto in (clave.msgerror, avisado, '\n'.join(registro.output)):
            self.assertNotIn(SECRETO, texto)
        self.assertIn('Clave rechazada por el proveedor (HTTP 401)', clave.msgerror)
        self.assertIn('#%d' % clave.id, avisado)

    def test_un_doble_fallo_no_deja_la_clave_en_el_registro(self):
        logging.disable(logging.NOTSET)
        self.addCleanup(logging.disable, logging.CRITICAL)
        clave = self.propia()
        con_clave = de_openai(401, {'error': {'message': f'Incorrect API key provided: {SECRETO_CLIENTE}.',
                                              'code': 'invalid_api_key'}}, None, openai.AuthenticationError)
        with self.assertLogs('crm.topes_ia', level='WARNING') as registro:
            try:
                raise con_clave
            except openai.AuthenticationError as del_proveedor:
                with mock.patch.object(topes_ia, '_guardar_estado', side_effect=RuntimeError('BD caída')):
                    resultado = topes_ia.registrar_error_de_clave(clave, del_proveedor, origen='api', ahora=AHORA)
        self.assertEqual(resultado.efecto, 'sin_cambio')
        completo = '\n'.join(f'{linea.getMessage()}\n{linea.exc_text or ""}' for linea in registro.records)
        self.assertIn('RuntimeError: BD caída', completo)
        self.assertIn('la clave no se toca', completo)
        for ajeno in (SECRETO_CLIENTE, 'Incorrect API key', 'During handling', 'AuthenticationError'):
            self.assertNotIn(ajeno, completo)
        self.assertTrue(all(linea.exc_info is None for linea in registro.records))

    def test_si_algo_propio_falla_la_clave_no_se_toca(self):
        clave = self.propia()
        with mock.patch.object(ApiKeyIA, 'save', side_effect=RuntimeError('BD caída')):
            resultado = topes_ia.registrar_error_de_clave(clave, MUESTRAS[CREDENCIAL](), origen='api', ahora=AHORA)
        self.assertEqual((resultado.clase, resultado.efecto), (CREDENCIAL, 'sin_cambio'))
        self.assertTrue(clave.estado)
        self.assertEqual(self.estado(clave), 'sin_cambio')
        with mock.patch('whatsapp.estado_compartido.set', side_effect=RuntimeError('Redis caído')):
            self.assertEqual(topes_ia.registrar_error_de_clave(clave, MUESTRAS[RITMO](), ahora=AHORA).efecto,
                             'pausa_corta')
        self.assertEqual(self.estado(clave), 'sin_cambio')
        with mock.patch('whatsapp.estado_compartido.get', side_effect=RuntimeError('Redis caído')):
            self.assertFalse(topes_ia.en_pausa_de_ritmo(clave))

    def test_reactivar_quita_tambien_la_pausa_de_ritmo(self):
        clave = self.global_()
        topes_ia.registrar_error_de_clave(clave, MUESTRAS[RITMO](), ahora=AHORA)
        topes_ia.registrar_error_de_clave(clave, MUESTRAS[CUPO](), ahora=AHORA)
        self.assertTrue(topes_ia.en_pausa_de_ritmo(clave) and topes_ia.sin_cupo(clave))
        topes_ia.reactivar_clave_global(clave)
        self.assertFalse(topes_ia.en_pausa_de_ritmo(clave) or topes_ia.sin_cupo(clave))

    def test_compatibilidad_de_error_de_clave_global(self):
        clave = self.global_()
        self.assertEqual(topes_ia.error_de_clave_global(clave, Exception('algo raro'), cupo=True, ahora=AHORA),
                         'sin_cupo')
        cache.clear()
        self.assertEqual(topes_ia.error_de_clave_global(clave, MUESTRAS[CONTENIDO](), ahora=AHORA), 'sin_cambio')
        self.assertEqual(topes_ia.error_de_clave_global(clave, MUESTRAS[PASAJERO](), cupo=False, ahora=AHORA),
                         'sin_cambio')
        self.assertEqual(self.estado(clave), 'sin_cambio')

    def test_el_texto_del_resultado_dice_la_clase_en_palabras_simples(self):
        textos = {}
        for clase, error in self.por_clase():
            for clave in (self.global_(alias=f'G {clase}'), self.propia(alias=f'C {clase}')):
                resultado = topes_ia.registrar_error_de_clave(clave, error, origen='probar', ahora=AHORA)
                texto = topes_ia.texto_de_error(resultado, 'modelo-de-prueba')
                textos[(clase, clave.es_global)] = texto
                self.sin_datos_privados(texto)
                self.assertNotIn('{', texto)
        self.assertEqual(len(set(textos.values())), 7)
        self.assertIn('vuelve a probar en 7 segundos', textos[(RITMO, True)])
        self.assertIn('queda en pausa', textos[(CUPO, True)])
        self.assertIn('se desactivó', textos[(CUPO, False)])
        self.assertIn('(HTTP 400)', textos[(DESCONOCIDO, True)])
        for clase in (RITMO, CONTENIDO, PASAJERO, DESCONOCIDO):
            self.assertIn('sigue activa', textos[(clase, False)])
        modelo = topes_ia.registrar_error_de_clave(self.propia(alias='M'), OPENAI['modelo_inexistente'][0]())
        self.assertIn('«mi-modelo» no existe', topes_ia.texto_de_error(modelo, 'mi-modelo'))
        permiso = topes_ia.registrar_error_de_clave(self.propia(alias='P'), CLAUDE['permiso_403'][0]())
        self.assertIn('negó el permiso', topes_ia.texto_de_error(permiso))
        self.assertEqual(topes_ia.titulo_de_error(permiso), 'Permiso negado por el proveedor')
        self.assertEqual(topes_ia.titulo_de_error(modelo), 'Modelo no disponible')
        self.assertIn('si se repite, revisa el modelo de la clave', textos[(DESCONOCIDO, False)])
        for viejo in ('clasificar', 'quedó registrado'):
            self.assertNotIn(viejo, ' '.join(textos.values()))

    def test_la_espera_larga_se_dice_en_minutos(self):
        for segundos, palabras in ((5, '5 segundos'), (60, '60 segundos'), (119, '119 segundos'), (120, '2 minutos'),
                                   (150, '3 minutos'), (300, '5 minutos')):
            self.assertEqual(topes_ia._espera_en_palabras(segundos), palabras)
        clave = self.propia()
        largo = de_openai(429, {'error': {'code': 'rate_limit_exceeded'}}, {'retry-after': '300'},
                          openai.RateLimitError)
        resultado = topes_ia.registrar_error_de_clave(clave, largo, origen='probar', ahora=AHORA)
        self.assertEqual(resultado.pausa_seg, 300)
        self.assertIn('vuelve a probar en 5 minutos.', topes_ia.texto_de_error(resultado))

    def test_en_probar_el_filtro_de_contenido_no_pide_otras_palabras(self):
        resultado = topes_ia.registrar_error_de_clave(self.propia(), MUESTRAS[CONTENIDO](), origen='probar')
        self.assertIn('prueba con otras palabras', topes_ia.texto_de_error(resultado))
        en_prueba = topes_ia.texto_de_error(resultado, en_prueba=True)
        self.assertNotIn('otras palabras', en_prueba)
        self.assertIn('sigue activa', en_prueba)

    def test_un_error_sin_respuesta_del_proveedor_no_dice_que_el_proveedor_respondio(self):
        clave = self.propia()
        propio = topes_ia.registrar_error_de_clave(
            clave, ValueError("El proveedor 'huawei' requiere una Base URL configurada en la API Key."))
        self.assertTrue(topes_ia.sin_respuesta_del_proveedor(propio))
        self.assertEqual(topes_ia.texto_de_error(propio), topes_ia.TEXTO_SIN_RESPUESTA)
        self.assertEqual(topes_ia.titulo_de_error(propio), 'La prueba no se completó')
        self.assertNotIn('devolvió', topes_ia.texto_de_error(propio))
        con_respuesta = topes_ia.registrar_error_de_clave(clave, MUESTRAS[DESCONOCIDO]())
        self.assertFalse(topes_ia.sin_respuesta_del_proveedor(con_respuesta))
        self.assertEqual(topes_ia.titulo_de_error(con_respuesta), 'Error no reconocido del proveedor')
        self.assertIn('El proveedor devolvió un error que no reconocemos (HTTP 400)',
                      topes_ia.texto_de_error(con_respuesta))


class WhatsAppTest(Base):
    def atender(self, clave, error, en_proveedor=True):
        from whatsapp import procesar_mensaje
        sesion, conversacion = mock.MagicMock(usuario=self.cliente), mock.MagicMock(id=77)
        agente = SimpleNamespace(id=9, nombre='Asistente')
        with mock.patch.object(procesar_mensaje, '_traza') as traza, \
                mock.patch.object(procesar_mensaje, 'notificar_superusers_error') as bug, \
                mock.patch.object(procesar_mensaje, 'notificacion') as al_cliente, \
                mock.patch('crm.topes_ia.pasar_a_persona') as derivar:
            decision = procesar_mensaje._atender_error_de_ia(
                error, clave, agente, sesion, conversacion, mock.MagicMock(), '593900000001',
                en_proveedor=en_proveedor, latencia_ms=12)
        return SimpleNamespace(decision=decision, traza=traza, bug=bug, al_cliente=al_cliente, derivar=derivar,
                               conversacion=conversacion)

    def test_cada_clase_con_la_clave_global(self):
        for clase, error in self.por_clase():
            clave = self.global_(alias=f'Plataforma principal {clase}')
            r = self.atender(clave, error)
            self.assertEqual(r.decision, 'derivada' if clase == CONTENIDO else 'seguir')
            self.assertEqual(self.estado(clave), EFECTO_EN_GLOBAL[clase])
            self.assertEqual(r.derivar.call_count, 1 if clase == CONTENIDO else 0)
            self.assertEqual(r.bug.call_count, 1 if clase == DESCONOCIDO else 0)
            r.al_cliente.assert_not_called()
            detalle = r.traza.call_args.kwargs['detalle']
            self.assertEqual((detalle['clase'], detalle['efecto']), (clase, EFECTO_EN_GLOBAL[clase]))
            self.assertNotIn(SECRETO, json.dumps(detalle, ensure_ascii=False))

    def test_cada_clase_con_una_clave_de_cliente(self):
        for clase, error in self.por_clase():
            clave = self.propia(alias=f'Clave {clase}')
            r = self.atender(clave, error)
            self.assertEqual(self.estado(clave), EFECTO_EN_CLIENTE[clase])
            r.al_cliente.assert_not_called()
            self.assertEqual(self.al_duenio.call_count, 1 if clase in (CREDENCIAL, CUPO, RITMO) else 0)
            if self.al_duenio.called:
                aviso = self.al_duenio.call_args.kwargs
                self.assertNotIn('Error code', aviso['cuerpo'])
                self.assertNotIn(SECRETO_CLIENTE, aviso['cuerpo'])
                self.assertEqual(aviso['destinatario'], self.cliente)

    def test_el_filtro_de_contenido_pasa_la_conversacion_a_una_persona(self):
        clave = self.global_()
        conversacion = mock.MagicMock(id=88, ai_activo=True)
        asesor = object()
        with mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=asesor) as asignar:
            self.assertIs(topes_ia.pasar_a_persona(conversacion, ahora=AHORA), asesor)
        asignar.assert_called_once_with(conversacion, motivo='ia_sin_respuesta', pausar_ia=True,
                                        avisar_si_ya_asignado=True)
        self.assertFalse(conversacion.ai_activo)
        self.avisar.assert_not_called()
        self.al_duenio.assert_not_called()
        self.assertEqual(self.estado(clave), 'sin_cambio')

    def test_el_corte_por_tope_sigue_asignando_como_antes(self):
        conversacion = mock.MagicMock(id=89, ai_activo=True)
        corte = topes_ia.ResultadoTopes(True, 'tope_diario', 'x', '20261118', 60)
        with mock.patch('crm.helpers_asignacion.auto_asignar_agente', return_value=None) as asignar, \
                mock.patch.object(topes_ia, '_avisar_sin_asesor') as al_duenio_de_la_cuenta, \
                mock.patch('django.db.transaction.on_commit'):
            self.assertIsNone(topes_ia.pasar_a_humano(corte, conversacion))
        asignar.assert_called_once_with(conversacion, motivo='tope_ia', pausar_ia=True)
        al_duenio_de_la_cuenta.assert_not_called()

    def conversacion_real(self, asesor=None):
        from whatsapp.models import Contacto, ConversacionWhatsApp, SesionWhatsApp
        sesion = SesionWhatsApp.objects.create(nombre='Cuenta demo', numero='593990000000', session_id='demo-ei',
                                               usuario=self.cliente, proveedor='meta', estado='conectado',
                                               mensaje_handoff='Te atenderá una persona de nuestro equipo.')
        contacto = Contacto.objects.create(sesion=sesion, contacto_numero='593900000001',
                                           numero_telefono='593900000001', contacto_nombre='Ana <Demo>')
        return ConversacionWhatsApp.objects.create(contacto=contacto, asignado_a=asesor, ai_activo=True)

    def derivar_de_verdad(self, conversacion, candidatos):
        """Atiende un filtro de contenido con `pasar_a_persona` y `auto_asignar_agente` reales: solo se simulan el
        envío por la red, el correo y la lista de asesores candidatos."""
        from crm import helpers_asignacion
        from whatsapp import procesar_mensaje
        servicio = mock.MagicMock()
        servicio.send_text_message.return_value = {'success': True}
        with mock.patch.object(procesar_mensaje, '_traza'), \
                mock.patch('whatsapp.services.get_whatsapp_service', return_value=servicio), \
                mock.patch('whatsapp.funcionesWhatsappConversacion.persistir_y_difundir_automatico'), \
                mock.patch('core.email_config.send_html_mail'), \
                mock.patch.object(helpers_asignacion, 'candidatos_ordenados', return_value=candidatos), \
                self.captureOnCommitCallbacks(execute=True):
            decision = procesar_mensaje._atender_error_de_ia(
                MUESTRAS[CONTENIDO](), self.global_(), SimpleNamespace(id=9, nombre='Asistente'),
                conversacion.contacto.sesion, conversacion, mock.MagicMock(), conversacion.contacto.from_number,
                en_proveedor=True)
        conversacion.refresh_from_db()
        al_contacto = [llamada.args[2] for llamada in servicio.send_text_message.call_args_list
                       if llamada.args[1] == conversacion.contacto.from_number]
        return decision, al_contacto

    def test_el_filtro_de_contenido_con_asesor_ya_asignado_le_avisa_y_escribe_al_contacto(self):
        from seguridad.models import Notificacion
        asesor = Usuario.objects.create(username='asesora_ei', email='asesora_ei@ejemplo.com', first_name='Lucía')
        conversacion = self.conversacion_real(asesor=asesor)
        decision, al_contacto = self.derivar_de_verdad(conversacion, candidatos=[])
        self.assertEqual(decision, 'derivada')
        self.assertFalse(conversacion.ai_activo)
        self.assertEqual(conversacion.asignado_a, asesor)
        avisos = list(Notificacion.objects.filter(destinatario=asesor))
        self.assertEqual(len(avisos), 1)
        self.assertIn('La IA no pudo responder un mensaje del contacto', avisos[0].cuerpo)
        self.assertNotIn('Transferido por el flujo del chatbot', avisos[0].cuerpo)
        self.assertEqual(al_contacto, ['Te atenderá una persona de nuestro equipo.'])
        self.al_duenio.assert_not_called()
        self.avisar.assert_not_called()

    def test_el_filtro_de_contenido_sin_asesor_asigna_uno_y_le_avisa(self):
        from seguridad.models import Notificacion
        asesor = Usuario.objects.create(username='asesor_ei', email='asesor_ei@ejemplo.com')
        conversacion = self.conversacion_real()
        decision, al_contacto = self.derivar_de_verdad(conversacion, candidatos=[(asesor, 0)])
        self.assertEqual((decision, conversacion.asignado_a, conversacion.ai_activo), ('derivada', asesor, False))
        self.assertIn('La IA no pudo responder un mensaje del contacto',
                      Notificacion.objects.get(destinatario=asesor).cuerpo)
        self.assertEqual(al_contacto, ['Te atenderá una persona de nuestro equipo.'])
        self.al_duenio.assert_not_called()

    def test_el_filtro_de_contenido_sin_nadie_a_quien_pasarla_avisa_al_duenio_de_la_cuenta(self):
        conversacion = self.conversacion_real()
        decision, al_contacto = self.derivar_de_verdad(conversacion, candidatos=[])
        self.assertEqual((decision, conversacion.asignado_a, conversacion.ai_activo), ('derivada', None, False))
        self.assertEqual(al_contacto, [topes_ia.TEXTO_ESPERA])
        self.assertEqual(self.al_duenio.call_count, 1)
        aviso = self.al_duenio.call_args.kwargs
        self.assertEqual(aviso['destinatario'], self.cliente)
        self.assertEqual(aviso['cuerpo'], 'La IA no pudo responder un mensaje de Ana &lt;Demo&gt; (593900000001) y la '
                                          'conversación quedó esperando a una persona.')
        self.assertIn('/conversaciones/?conv=', aviso['url'])
        self.avisar.assert_not_called()
        self.derivar_de_verdad(conversacion, candidatos=[])
        self.assertEqual(self.al_duenio.call_count, 1)

    def test_sin_poder_derivar_cae_al_texto_generico(self):
        from whatsapp import procesar_mensaje
        clave = self.global_()
        with mock.patch.object(procesar_mensaje, '_traza'), \
                mock.patch('crm.topes_ia.pasar_a_persona', side_effect=RuntimeError('sin asesores')):
            decision = procesar_mensaje._atender_error_de_ia(
                MUESTRAS[CONTENIDO](), clave, SimpleNamespace(id=9, nombre='A'), mock.MagicMock(),
                mock.MagicMock(id=5), mock.MagicMock(), '593900000001', en_proveedor=True)
        self.assertEqual(decision, 'cortar')
        self.assertEqual(self.estado(clave), 'sin_cambio')

    def test_un_fallo_propio_despues_de_la_respuesta_no_toca_la_clave(self):
        clave = self.propia()
        r = self.atender(clave, RuntimeError('401 unauthorized: invalid api key al guardar la burbuja'),
                         en_proveedor=False)
        self.assertEqual(r.decision, 'seguir')
        self.assertEqual(self.estado(clave), 'sin_cambio')
        self.assertEqual(r.traza.call_args.kwargs['detalle']['clase'], 'propio')
        r.bug.assert_called_once()
        self.avisar.assert_not_called()

    def test_el_bucle_de_mensajes_entrantes_usa_la_funcion_y_conserva_el_texto_generico(self):
        """Revisión 2026-12-08: `process_incoming_message` ahora solo corre `_process_incoming_message` en su propia copia
        del contexto (el permiso de la IA de la plataforma); el bucle se revisa en esa función."""
        from whatsapp import procesar_mensaje
        fuente = inspect.getsource(procesar_mensaje._process_incoming_message)
        self.assertIn('_decision = _atender_error_de_ia(', fuente)
        self.assertIn("derivada_por_contenido = _decision == 'derivada'", fuente)
        self.assertIn('if not respuesta_enviada and _keys_activas_qs and not derivada_por_contenido:', fuente)
        self.assertLess(fuente.index('_en_proveedor = True'), fuente.index('_en_proveedor = False'))
        self.assertLess(fuente.index('_en_proveedor = False'), fuente.index('dividir_en_burbujas'))
        for viejo in ('_es_error_api', 'apikey.estado = False', "'403'", 'str(ex)[:1500]'):
            self.assertNotIn(viejo, inspect.getsource(procesar_mensaje))
        self.assertIn("'Lo siento, en este momento no puedo procesar tu consulta. Por favor escribe *reintentar*",
                      fuente)


class WidgetTest(Base):
    def setUp(self):
        """Desde 2026-12-07 el chat web solo usa la clave de la plataforma en cuentas aprobadas: la del agente de estas
        pruebas lo está (fecha de corte posterior a su alta)."""
        super().setUp()
        from crm import claves_defecto
        claves_defecto.fijar_corte()

    def pedir(self, agente, efecto):
        from crm import chat_widget
        peticion = RequestFactory().post('/chat-widget/api/mensaje/', json.dumps(
            {'embed_key': 'clave-de-insercion', 'mensaje': 'hola', 'session_id': 's1'}),
            content_type='application/json')
        with mock.patch.object(chat_widget, '_resolver_embed_key', return_value={'a': agente.pk}), \
                mock.patch.object(chat_widget, '_origen_permitido', return_value=True), \
                mock.patch('crm.api_ia._procesar_texto', side_effect=efecto) as procesar:
            respuesta = chat_widget.widget_mensaje_view(peticion)
        return respuesta.status_code, json.loads(respuesta.content), procesar

    def test_cada_clase(self):
        codigos = {CONTENIDO: 422, DESCONOCIDO: 500}
        for clase, error in self.por_clase():
            clave = self.global_(alias=f'Plataforma principal {clase}')
            estado, datos, procesar = self.pedir(self.agente(clave, nombre=f'W {clase}'), error)
            self.assertEqual(estado, codigos.get(clase, 503))
            self.assertFalse(datos['ok'])
            self.sin_datos_privados(json.dumps(datos, ensure_ascii=False))
            self.assertEqual(self.estado(clave), EFECTO_EN_GLOBAL[clase])
            self.assertEqual(procesar.call_count, 1)

    def test_con_respaldo_el_visitante_recibe_la_respuesta(self):
        respaldo = self.propia('Respaldo', descripcion='sk-falsa-respaldo-2222')
        principal = self.propia(clave_respaldo=respaldo)
        buena = ('Hola, ¿en qué te ayudo?', {'entrada': 5, 'salida': 7, 'total': 12})
        for clase in (RITMO, PASAJERO, CUPO, CREDENCIAL):
            cache.clear()
            ApiKeyIA.objects.filter(pk=principal.pk).update(estado=True)
            with self.subTest(clase=clase):
                estado, datos, procesar = self.pedir(self.agente(principal, nombre=f'R {clase}'),
                                                     [MUESTRAS[clase](), buena])
                self.assertEqual((estado, datos['ok'], datos['respuesta']), (200, True, buena[0]))
                self.assertEqual([llamada.args[2] for llamada in procesar.call_args_list], [principal, respaldo])

    def test_el_filtro_de_contenido_no_prueba_el_respaldo(self):
        respaldo = self.propia('Respaldo', descripcion='sk-falsa-respaldo-3333')
        principal = self.propia(clave_respaldo=respaldo)
        estado, datos, procesar = self.pedir(self.agente(principal), [MUESTRAS[CONTENIDO](), AssertionError('no')])
        self.assertEqual((estado, datos['error']), (422, topes_ia.MENSAJE_CONTENIDO))
        self.assertEqual(procesar.call_count, 1)

    def test_un_error_propio_con_un_401_en_el_texto_no_apaga_la_clave(self):
        clave = self.propia()
        estado, datos, _ = self.pedir(self.agente(clave), KeyError('401'))
        self.assertEqual((estado, datos['ok']), (500, False))
        self.assertEqual(self.estado(clave), 'sin_cambio')
        self.al_duenio.assert_not_called()
        self.avisar.assert_not_called()

    def test_si_la_clave_del_cliente_se_apaga_en_el_widget_su_duenio_recibe_el_aviso(self):
        clave = self.propia(alias='Mi clave')
        estado, datos, _ = self.pedir(self.agente(clave), MUESTRAS[CREDENCIAL]())
        self.assertEqual((estado, self.estado(clave)), (503, 'desactivada'))
        aviso = self.al_duenio.call_args.kwargs
        self.assertEqual((aviso['destinatario'], aviso['url']), (self.cliente, '/crm/entrenamiento/'))
        self.assertIn('Se detectó en: widget web.', aviso['cuerpo'])
        self.sin_datos_privados(json.dumps(datos, ensure_ascii=False))


class ServicioWebTest(Base):
    def pedir(self, clave, efecto):
        from crm import api_ia
        peticion = RequestFactory().post('/api/ia/consultar/', {'mensaje': 'hola'},
                                         HTTP_AUTHORIZATION=f'Bearer {clave.webservice_token}')
        with mock.patch.object(api_ia, 'registrar_traza') as traza, \
                mock.patch.object(api_ia, '_procesar_texto', side_effect=efecto) as procesar:
            respuesta = api_ia.consultar_ia_view(peticion)
        return respuesta.status_code, json.loads(respuesta.content), procesar, traza

    def test_cada_clase(self):
        for clase, error in self.por_clase():
            clave = self.propia(alias=f'Clave {clase}')
            self.agente(clave, nombre=f'S {clase}')
            estado, datos, procesar, traza = self.pedir(clave, error)
            self.assertEqual((estado, datos['error'], datos['code']), (500, True, 'PROCESSING_ERROR'))
            self.sin_datos_privados(datos['message'])
            self.assertEqual(self.estado(clave), EFECTO_EN_CLIENTE[clase])
            self.assertEqual(procesar.call_count, 1)
            detalle = next(l.kwargs['detalle'] for l in traza.call_args_list if l.kwargs.get('etapa') == 'ws_error')
            self.assertEqual(detalle['clase'], clase)
            self.assertNotIn(SECRETO_CLIENTE, json.dumps(detalle, ensure_ascii=False))

    def test_con_respaldo_responde_la_siguiente_clave_y_el_contenido_no_la_prueba(self):
        respaldo = self.propia('Respaldo', descripcion='sk-falsa-respaldo-4444')
        principal = self.propia(clave_respaldo=respaldo)
        self.agente(principal, respaldo)
        buena = ('Listo', {'entrada': 1, 'salida': 1, 'total': 2})
        for clase in (PASAJERO, RITMO):
            cache.clear()
            with self.subTest(clase=clase):
                estado, datos, procesar, _ = self.pedir(principal, [MUESTRAS[clase](), buena])
                self.assertEqual(estado, 200, datos)
                self.assertEqual([llamada.args[2] for llamada in procesar.call_args_list], [principal, respaldo])
        cache.clear()
        estado, datos, procesar, _ = self.pedir(principal, [MUESTRAS[CONTENIDO](), AssertionError('no')])
        self.assertEqual((estado, datos['message']), (500, topes_ia.MENSAJE_CONTENIDO))
        self.assertEqual(procesar.call_count, 1)


class ChatDePruebaTest(Base):
    def test_cada_clase_con_la_clave_global_es_generico(self):
        from crm.view_chat_agente import _clasificar_error_llm, _detalle_de_error
        for clase, error in self.por_clase():
            clave = self.global_(alias=f'Plataforma principal {clase}')
            mensaje, activo, banderas = _clasificar_error_llm(error, apikey_obj=clave, modelo_str=clave.modelo)
            self.assertEqual(mensaje, topes_ia.MENSAJE_CONTENIDO if clase == CONTENIDO else topes_ia.MENSAJE_PLATAFORMA)
            self.assertEqual(activo, clase != CREDENCIAL)
            self.assertEqual(banderas['clase'], clase)
            self.sin_datos_privados(json.dumps([mensaje, banderas, _detalle_de_error(error, clave)],
                                               ensure_ascii=False))
            self.assertEqual(self.estado(clave), EFECTO_EN_GLOBAL[clase])

    def test_cada_clase_con_una_clave_de_cliente(self):
        from crm.view_chat_agente import _clasificar_error_llm, _detalle_de_error
        activos = {CREDENCIAL: False, CUPO: False}
        for clase, error in self.por_clase():
            clave = self.propia(alias=f'Clave {clase}')
            mensaje, activo, banderas = _clasificar_error_llm(error, apikey_obj=clave, modelo_str='gpt-4o-mini')
            self.assertEqual(activo, activos.get(clase))
            self.assertEqual(self.estado(clave), EFECTO_EN_CLIENTE[clase])
            self.assertIn('billing', banderas)
            self.assertNotIn(SECRETO_CLIENTE, mensaje + _detalle_de_error(error, clave))
            self.assertNotIn('Error code', mensaje)
        mensaje, activo, banderas = _clasificar_error_llm(OPENAI['modelo_inexistente'][0](), self.propia(alias='M'),
                                                          'gpt-9')
        self.assertTrue(activo and banderas['modelo_invalido'])
        self.assertIn('«gpt-9»', mensaje)
        mensaje, activo, banderas = _clasificar_error_llm(MUESTRAS[PASAJERO]())
        self.assertIsNone(activo)
        self.assertTrue(banderas['transitorio'])


class ComentariosTest(Base):
    def clasificar(self, clave, error):
        """Revisión 2026-12-08 (I2): sin agente ya no se clasifica con IA; la sesión de prueba trae un agente, como en
        producción."""
        from agents_ai.ai_actions import base, comentarios_social
        modelo = mock.MagicMock()
        modelo.invoke.side_effect = error
        regla = SimpleNamespace(id=1, intencion='pide el precio')
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Comentarios')
        with mock.patch.object(comentarios_social, '_apikey_de_sesion', return_value=(clave, agente)), \
                mock.patch.object(comentarios_social, 'get_prompt', return_value='prompt'), \
                mock.patch.object(base, 'build_llm', return_value=(modelo, 'modelo', SimpleNamespace(name='x'))):
            return comentarios_social.clasificar_comentario('¿cuánto cuesta?', [regla], SimpleNamespace(id=5),
                                                            'instagram')

    def test_cada_clase(self):
        for clase, error in self.por_clase():
            clave = self.global_(alias=f'Plataforma principal {clase}')
            self.assertEqual(self.clasificar(clave, error), (None, 0))
            self.assertEqual(self.estado(clave), EFECTO_EN_GLOBAL[clase])

    def test_el_error_del_proveedor_conserva_la_causa_y_tapa_la_clave(self):
        from agents_ai.ai_actions import base
        modelo = mock.MagicMock()
        modelo.invoke.side_effect = Exception(f'Incorrect API key provided: {SECRETO}')
        clave = self.global_()
        with mock.patch.object(base, 'build_llm', return_value=(modelo, 'modelo', SimpleNamespace(name='x'))):
            with self.assertRaises(base.IAProveedorError) as atrapado:
                base.invocar_json('prompt', apikey_obj=clave, origen='comentario')
        self.assertIsInstance(atrapado.exception, base.IAActionError)
        self.assertIs(atrapado.exception.__cause__, modelo.invoke.side_effect)
        self.assertNotIn(SECRETO, str(atrapado.exception))

    def test_una_respuesta_que_no_es_json_no_cuenta_contra_la_clave(self):
        from agents_ai.ai_actions import base, comentarios_social
        clave = self.global_()
        with mock.patch.object(comentarios_social, '_apikey_de_sesion', return_value=(clave, None)), \
                mock.patch.object(comentarios_social, 'get_prompt', return_value='prompt'), \
                mock.patch.object(comentarios_social, 'invocar_json',
                                  side_effect=base.IAActionError('401 no es JSON: invalid api key')):
            self.assertEqual(comentarios_social.clasificar_comentario('hola', [SimpleNamespace(id=1, intencion='x')],
                                                                      SimpleNamespace(id=6), 'facebook'), (None, 0))
        self.assertEqual(self.estado(clave), 'sin_cambio')


class ProbarTest(Base):
    def probar(self, clave, error):
        from crm import view_mientrenamiento
        modelo = mock.MagicMock()
        modelo.invoke.side_effect = error
        with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', return_value=modelo):
            return view_mientrenamiento._probar_apikey_simple(clave)

    def test_cada_clase(self):
        estados = {CREDENCIAL: 'auth', CUPO: 'quota', RITMO: 'ritmo', CONTENIDO: 'contenido', PASAJERO: 'pasajero',
                   DESCONOCIDO: 'error'}
        for clase, error in self.por_clase():
            clave = self.propia(alias=f'Clave {clase}')
            resultado = self.probar(clave, error)
            self.assertEqual((resultado['ok'], resultado['status'], resultado['clase']), (False, estados[clase], clase))
            self.assertEqual(self.estado(clave), EFECTO_EN_CLIENTE[clase])
            self.sin_datos_privados(resultado['message'])

    def test_un_tiempo_de_espera_agotado_ya_no_apaga_la_clave(self):
        clave = self.propia()
        for error in (OPENAI['tiempo_agotado'][0](), OPENAI['sin_conexion'][0](), OPENAI['saturado_503'][0](),
                      ValueError("El proveedor 'huawei' requiere una Base URL configurada en la API Key."),
                      RuntimeError('algo que nadie previó')):
            resultado = self.probar(clave, error)
            self.assertFalse(resultado['ok'])
            self.assertIn('La clave sigue activa', resultado['message'])
            self.assertEqual(self.estado(clave), 'sin_cambio')

    def test_si_la_prueba_no_llega_al_proveedor_dice_que_corregir(self):
        from crm import view_mientrenamiento
        clave = self.propia(descripcion='sk-falsa-sin-base-url-0000')
        sin_base_url = ValueError("El proveedor 'huawei' requiere una Base URL configurada en la API Key "
                                  "(sk-falsa-sin-base-url-0000).")
        resultado = self.probar(clave, sin_base_url)
        self.assertEqual((resultado['status'], resultado['clase']), ('incompleta', DESCONOCIDO))
        self.assertIn('el proveedor no llegó a responder', resultado['message'])
        self.assertIn("Detalle: El proveedor 'huawei' requiere una Base URL configurada", resultado['message'])
        self.assertNotIn('devolvió un error', resultado['message'])
        self.assertNotIn('sk-falsa-sin-base-url-0000', resultado['message'])
        fallo = view_mientrenamiento._resultado_de_prueba_fallida(clave, sin_base_url, 'deepseek-v4.1-flash')
        self.assertEqual((fallo['titulo'], fallo['activo']), ('La prueba no se completó', True))
        self.assertEqual(self.estado(clave), 'sin_cambio')
        con_respuesta = self.probar(clave, MUESTRAS[DESCONOCIDO]())
        self.assertEqual(con_respuesta['status'], 'error')
        self.assertNotIn('Detalle:', con_respuesta['message'])
        contenido = self.probar(clave, MUESTRAS[CONTENIDO]())
        self.assertNotIn('otras palabras', contenido['message'])
        permiso = view_mientrenamiento._resultado_de_prueba_fallida(clave, CLAUDE['permiso_403'][0](), 'x')
        self.assertEqual((permiso['titulo'], permiso['status']), ('Permiso negado por el proveedor', 'permiso'))

    def test_la_prueba_buena_reactiva_y_la_de_modelo_solo_avisa(self):
        clave = self.propia(estado=False, msgerror='fallo anterior')
        resultado = self.probar(clave, None)
        clave.refresh_from_db()
        self.assertTrue(resultado['ok'] and clave.estado)
        self.assertIsNone(clave.msgerror)
        resultado = self.probar(clave, OPENAI['modelo_inexistente'][0]())
        self.assertEqual(resultado['status'], 'model')
        self.assertIn('«gpt-4o-mini» no existe', resultado['message'])
        self.assertEqual(self.estado(clave), 'sin_cambio')

    def test_la_prueba_de_una_sola_clave_del_panel_de_entrenamiento(self):
        from crm import view_mientrenamiento
        clave = self.propia()
        fallo = view_mientrenamiento._resultado_de_prueba_fallida(clave, MUESTRAS[RITMO](), 'gpt-4o-mini')
        self.assertEqual((fallo['clase'], fallo['activo'], fallo['modelo_invalido']), (RITMO, True, False))
        self.assertEqual(fallo['titulo'], 'Límite de ritmo del proveedor')
        fallo = view_mientrenamiento._resultado_de_prueba_fallida(clave, MUESTRAS[CREDENCIAL](), 'gpt-4o-mini')
        self.assertFalse(fallo['activo'])
        fuente = inspect.getsource(view_mientrenamiento)
        rama = fuente[fuente.index("elif action == 'testapikey':"):fuente.index("elif action == 'testapikey_masivo':")]
        self.assertIn('_resultado_de_prueba_fallida(filtro, ex, modelo_test)', rama)
        for viejo in ('filtro.estado = False', 'is_quota', 'err_str'):
            self.assertNotIn(viejo, rama)
            self.assertNotIn(viejo, inspect.getsource(view_mientrenamiento._probar_apikey_simple))

    def test_el_guion_de_la_pantalla_muestra_el_fallo_sin_decir_conexion_exitosa(self):
        from django.template.loader import get_template
        fuente = open(get_template('crm/entrenamiento/form.html').origin.name, encoding='utf-8').read()
        self.assertLess(fuente.index('} else if (res.fallo) {'), fuente.index("title: 'Conexión exitosa'"))
        self.assertIn("ritmo: 'Límite de ritmo'", fuente)
        self.assertNotIn('quedaron desactivadas automaticamente', fuente)
        masivo = fuente[fuente.index('function testAllApiKeys(btn)'):fuente.index('function testApiKey(id, btn)')]
        for esperado in ("Responden: ' + res.ok_count", "No respondieron: ' + res.fail_count", "ok: 'Responde'",
                         "incompleta: 'Prueba incompleta'", "permiso: 'Permiso negado'", "error: 'No reconocido'",
                         "$('<small>').text(r.message || '')"):
            self.assertIn(esperado, masivo)
        for viejo in ('bg-success', 'Activas: ', 'Con fallas: ', 'Sin clasificar', "(r.message || '') + '</small>",
                      'invalida', 'invalido', 'text-success'):
            self.assertNotIn(viejo, masivo)


class ProbarTodasTest(Base):
    def peticion(self, datos):
        peticion = RequestFactory().post('/crm/centro-ia/', datos)
        peticion.user, peticion.session = self.cliente, {}
        return peticion

    def test_cada_clase_en_una_sola_pasada_y_ninguna_buena_se_apaga(self):
        from crm import view_centro_ia, view_mientrenamiento
        claves = {clase: self.propia(alias=f'Clave {clase}', descripcion=f'sk-falsa-{clase}-0000')
                  for clase in errores_ia.CLASES}
        buena = self.propia(alias='Buena', descripcion='sk-falsa-buena-0000')
        por_secreto = {clave.descripcion: clase for clase, clave in claves.items()}

        def construir(clave, modelo, max_tokens=10):
            llm = mock.MagicMock()
            if clave.descripcion in por_secreto:
                llm.invoke.side_effect = MUESTRAS[por_secreto[clave.descripcion]]()
            return llm
        with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', side_effect=construir):
            datos = json.loads(view_centro_ia._probar_todas(self.peticion({}), self.perfil).content)
        self.assertEqual((datos['ok_count'], datos['fail_count']), (1, 6))
        self.assertEqual(datos['message'], '1 de 7 responden. 4 no respondieron ahora y siguen activas. 2 quedaron con error.')
        por_id = {r['id']: r for r in datos['resultados']}
        for clase, clave in claves.items():
            self.assertEqual(por_id[clave.id]['clase'], clase)
            self.assertEqual(self.estado(clave), EFECTO_EN_CLIENTE[clase])
            self.sin_datos_privados(por_id[clave.id]['message'])
        self.assertTrue(por_id[buena.id]['ok'])
        self.assertEqual(ApiKeyIA.objects.filter(perfil=self.perfil, estado=True).count(), 5)

    def test_probar_una_clave_desde_el_centro_de_ia(self):
        from crm import view_centro_ia, view_mientrenamiento
        for clase, error in self.por_clase():
            clave = self.propia(alias=f'Clave {clase}')
            llm = mock.MagicMock()
            llm.invoke.side_effect = error
            with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', return_value=llm):
                datos = json.loads(view_centro_ia._probar_key(self.peticion({'pk': clave.pk}), self.perfil).content)
            self.assertTrue(datos['error'])
            self.sin_datos_privados(datos['message'])
            self.assertEqual(self.estado(clave), EFECTO_EN_CLIENTE[clase])


class EntrenamientoTest(Base):
    def test_solo_una_credencial_rechazada_desactiva_la_clave_al_vectorizar(self):
        from crm import models
        fuente = inspect.getsource(models)
        self.assertIn("registrar_error_de_clave(apikeyobj, emb_err, origen='entrenamiento')", fuente)
        self.assertNotIn("apikeyobj.estado = False", fuente)
        clave = self.propia()
        self.assertEqual(errores_ia.clasificar(GEMINI['credencial_400'][0]()).clase, CREDENCIAL)
        self.assertEqual(topes_ia.registrar_error_de_clave(clave, GEMINI['ritmo_por_minuto'][0](),
                                                           origen='entrenamiento', ahora=AHORA).efecto, 'pausa_corta')
        self.assertEqual(self.estado(clave), 'pausa_corta')


class ChecksTest(TestCase):
    def test_run_checks_sin_errores(self):
        errores = [m for m in checks.run_checks() if m.level >= checks.ERROR]
        self.assertEqual(errores, [])
