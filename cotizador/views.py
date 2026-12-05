"""
Vistas del cotizador médico web.

- `cotizador_view`: página pública con las tarjetas comparativas.
- `api_cotizar`: endpoint JSON que devuelve los planes con primas (Básico/Plus)
  calculadas por el motor tarifario, para una edad/género (o lista de integrantes).
- `api_cliente_cedula`: edad y sexo por cédula (con clave del widget y límites) para autocompletar.

El cotizador, el chatbot y (a futuro) WhatsApp comparten el MISMO motor tarifario.
"""
import json
import re
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_exempt

from core.funciones import secure_module
from crm.models import PerfilNegocioIA
from .models import Plan
from . import motor_tarifario as M


def _empresa_default_id():
    """Empresa por defecto del cotizador: la primera (por id) que tenga planes
    cargados y ademas un agente IA activo, para que cotizador + chatbot queden
    ambos operativos. Si ninguna tiene agente, cae a la primera con planes."""
    from crm.models import AgentesIA
    empresas = list(
        Plan.objects.filter(status=True).order_by('empresa_id')
        .values_list('empresa_id', flat=True).distinct()
    )
    if not empresas:
        return None
    con_agente = set(
        AgentesIA.objects.filter(status=True, perfil_id__in=empresas)
        .values_list('perfil_id', flat=True)
    )
    for eid in empresas:
        if eid in con_agente:
            return eid
    return empresas[0]


def _agente_cotizador(empresa_id, agente_id=None):
    """Resuelve el agente del chatbot del cotizador (docs/SEGURIDAD.md §2.21).

    Solo agentes activos de una empresa con planes activos. `agente_id` (via ?agente_id=) se
    acepta si además tiene activa una herramienta 'cotizar*'; si es ajeno, no existe o no la
    tiene, se usa el agente por defecto sin distinguir el motivo. Por defecto: el agente de la
    empresa con herramienta 'cotizar*' o, si no hay, el primero activo.
    """
    from crm.models import AgentesIA
    try:
        empresa_id = int(empresa_id)
    except (TypeError, ValueError):
        return None
    if not Plan.objects.filter(empresa_id=empresa_id, status=True).exists():
        return None
    qs = AgentesIA.objects.filter(status=True, perfil_id=empresa_id)
    con_cotizar = (qs.filter(herramientas__nombre__istartswith='cotizar', herramientas__status=True)
                   .distinct().order_by('id'))
    elegido = None
    if agente_id:
        try:
            elegido = con_cotizar.filter(pk=int(agente_id)).first()
        except (TypeError, ValueError):
            elegido = None
    return elegido or con_cotizar.first() or qs.order_by('id').first()


def cotizador_view(request):
    """La clave del widget se firma con origen = `URL_GENERAL`: copiada en otro sitio no sirve."""
    from django.conf import settings
    from crm.chat_widget import generar_embed_key
    empresa_id = request.GET.get('empresa_id') or _empresa_default_id()
    agente = _agente_cotizador(empresa_id, request.GET.get('agente_id'))
    origen = str(getattr(settings, 'URL_GENERAL', '') or '').strip().rstrip('/')
    return render(request, 'cotizador/cotizador.html', {
        'empresa_id': empresa_id,
        'chat_embed_key': generar_embed_key(agente.id, origins=[origen] if origen else None) if agente else '',
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def api_cotizar(request):
    """Devuelve los planes de la empresa con prima Básico/Plus para los integrantes.

    Body/params: edad, genero ('M'/'F'), [empresa_id], o integrantes=[{edad,genero},...].
    """
    if request.method == "POST":
        try:
            data = json.loads(request.body or "{}")
        except ValueError:
            data = {}
    else:
        data = request.GET

    empresa_id = data.get("empresa_id")
    if str(empresa_id).strip().lower() in ('', 'none', 'null', 'undefined'):
        empresa_id = None
    empresa_id = empresa_id or _empresa_default_id()
    if not empresa_id:
        return JsonResponse({"error": "No hay planes cargados."}, status=404)

    integrantes = data.get("integrantes")
    if not integrantes:
        edad = data.get("edad")
        if edad in (None, ""):
            return JsonResponse({"error": "Falta edad (o integrantes)."}, status=400)
        integrantes = [{"edad": int(edad), "genero": (data.get("genero") or "M")}]

    try:
        empresa = PerfilNegocioIA.objects.get(id=int(empresa_id))
    except (PerfilNegocioIA.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"error": "Empresa no encontrada."}, status=404)

    planes_out = []
    for plan in Plan.objects.filter(empresa=empresa, status=True).order_by('orden', 'nombre_comercial'):
        item = {
            "plan": plan.nombre_comercial,
            "codigo": plan.codigo,
            "suma_asegurada": str(plan.suma_asegurada or ''),
            "modalidad": plan.get_modalidad_display() if plan.modalidad else '',
            "tipo_cobertura": plan.get_tipo_cobertura_display() if plan.tipo_cobertura else '',
            "nivel_referencia": plan.nivel_referencia or '',
            "deducible": str(plan.deducible_anual or 0),
        }
        for var in ("basico", "plus"):
            try:
                r = M.cotizar(plan, integrantes, var)
                item[f"prima_{var}"] = str(r.prima_total)
            except M.TarifaNoEncontrada:
                item[f"prima_{var}"] = None
        item["coberturas"] = list(
            plan.coberturas.filter(status=True)
            .order_by('orden')
            .values("categoria", "concepto", "valor")[:10]
        )
        planes_out.append(item)

    return JsonResponse({
        "empresa_id": empresa.id,
        "integrantes": integrantes,
        "planes": planes_out,
    })


_CEDULA_VALIDA = re.compile(r'^\d{10}(\d{3})?$')
_LIMITE_IP = (10, 600)
_LIMITE_CEDULA = (5, 3600)
_ERROR_CEDULA = {"ok": False, "error": "No pudimos consultar esa cédula. Ingresa la edad y el género a mano."}


def _normalizar_cliente(d) -> dict | None:
    """Edad y sexo de la respuesta de cualquier API de cédula; None si no trae una edad válida.

    Solo eso: el cotizador no necesita nombres, fecha de nacimiento, correo ni teléfono, y la
    respuesta es pública (docs/SEGURIDAD.md §2.21).
    """
    if not isinstance(d, dict):
        return None
    base = d.get("data") if isinstance(d.get("data"), dict) else d
    try:
        edad = int(base.get("edad") or base.get("driverAge"))
    except (TypeError, ValueError):
        return None
    if not 0 < edad < 120:
        return None
    sexo = str(base.get("sexo") or base.get("gender") or "M").upper()[:1]
    return {"ok": True, "data": {"edad": edad, "sexo": "F" if sexo == "F" else "M"}}


def _clave_widget_valida(request) -> bool:
    """La clave firmada del widget que entrega la página del cotizador (`X-Embed-Key`)."""
    from crm.chat_widget import _origen_permitido, _resolver_embed_key
    payload = _resolver_embed_key(request.headers.get('X-Embed-Key') or '')
    return bool(payload) and _origen_permitido(payload, request)


def _supera_limite(clave, limite, segundos) -> bool:
    from whatsapp import estado_compartido
    return estado_compartido.incr(clave, ttl=segundos) > limite


@require_http_methods(["GET"])
def api_cliente_cedula(request, cedula):
    """Edad y sexo por cédula para autocompletar el cotizador público (docs/SEGURIDAD.md §2.21).

    Exige la clave del widget de la página, limita por IP (10 cada 10 min) y por cédula (5 por
    hora) en Redis, y responde lo mismo si la cédula no existe que si falla el proveedor.
    Intenta primero el endpoint de Broktech y, si falla, Cotimédica como respaldo.
    """
    import hashlib
    import os
    import requests
    from requests.auth import HTTPBasicAuth
    from core.funciones import get_client_ip

    if not _clave_widget_valida(request):
        return JsonResponse({"ok": False, "error": "Consulta no autorizada."}, status=403)
    cedula = (cedula or '').strip()
    if not _CEDULA_VALIDA.match(cedula):
        return JsonResponse(_ERROR_CEDULA, status=404)
    huella = hashlib.sha256(cedula.encode('utf-8')).hexdigest()[:32]
    if (_supera_limite('cotizador:cedula:ip:{}'.format(get_client_ip(request) or ''), *_LIMITE_IP)
            or _supera_limite('cotizador:cedula:doc:{}'.format(huella), *_LIMITE_CEDULA)):
        return JsonResponse({"ok": False, "error": "Demasiadas consultas. Intenta más tarde o ingresa "
                                                   "la edad y el género a mano."}, status=429)

    user = os.environ.get("VIDANUEVA_USER", "broktech")
    pwd = os.environ.get("VIDANUEVA_PASS", "")
    if pwd:
        try:
            r = requests.post(
                "https://broktech.com.ec/endpoints/vidanueva/cliente-cedula/",
                json={"cedula": cedula}, auth=HTTPBasicAuth(user, pwd),
                headers={"Content-Type": "application/json"}, timeout=20,
            )
            if r.status_code == 200 and "json" in (r.headers.get("content-type", "")):
                norm = _normalizar_cliente(r.json())
                if norm:
                    return JsonResponse(norm)
        except Exception:
            pass
    try:
        r = requests.get("https://fguerrero.mgaseguros.ec/cotimedica-api/v1/", params={"cedula": cedula, "action": "cliente"}, timeout=25)
        norm = _normalizar_cliente(r.json())
        if norm:
            return JsonResponse(norm)
    except Exception:
        pass
    return JsonResponse(_ERROR_CEDULA, status=404)


def documentacion_view(request):
    """Página estática que explica cómo funciona el cotizador y qué tecnologías usa."""
    return render(request, 'cotizador/documentacion.html')


# ===========================================================================
# TRAZA / OBSERVABILIDAD DE CONSUMO IA
# Muestra por cada request al LLM: qué prompt se ejecutó, tokens in/out,
# modelo, origen y COSTO en USD (crm.costos_ia). Más totales día/mes.
# ===========================================================================
def _solo_superusuario(api=False):
    """La traza muestra el consumo IA de todos los equipos (mensajes, prompts, respuestas y
    costos): solo superusuario (docs/SEGURIDAD.md §2.21). Las rutas de API responden JSON
    401/403 en vez de redirigir."""
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            usuario = request.user
            if not usuario.is_authenticated:
                if api:
                    return JsonResponse({'ok': False, 'error': 'Inicia sesión para ver estos datos.'}, status=401)
                return redirect_to_login(request.get_full_path())
            if not usuario.is_superuser:
                if api:
                    return JsonResponse({'ok': False, 'error': 'Solo la administración de la plataforma '
                                                               'puede ver estos datos.'}, status=403)
                messages.error(request, 'Esta pantalla es exclusiva de la administración de la plataforma.')
                return redirect('/panel/')
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador


@login_required
@_solo_superusuario()
@secure_module
def traza_view(request):
    """Página HTML de la traza de consumo (tabla + totales, auto-refresh vía api_traza)."""
    return render(request, 'cotizador/traza.html')


@_solo_superusuario(api=True)
@secure_module
def api_traza(request):
    """JSON con los últimos consumos de tokens + costo USD y totales día/mes."""
    from django.conf import settings
    from django.utils import timezone
    from crm.models import ConsumoTokenIA
    from crm import costos_ia

    limite = int(request.GET.get('limit') or 60)
    limite = max(1, min(limite, 200))

    ahora = timezone.now()
    if settings.USE_TZ:
        ahora = timezone.localtime(ahora)
    hoy = ahora.date()
    inicio_mes = hoy.replace(day=1)

    def _fmt_fecha(dt):
        if settings.USE_TZ and timezone.is_aware(dt):
            dt = timezone.localtime(dt)
        return dt.strftime('%Y-%m-%d %H:%M:%S')

    # Últimos N registros (detalle)
    qs = (ConsumoTokenIA.objects
          .select_related('agente', 'apikey')
          .order_by('-fecha')[:limite])
    filas = []
    for c in qs:
        costo = costos_ia.costo_desde_consumo(c)
        costo_ref = costos_ia.costo_referencia_usd(c.tokens_entrada, c.tokens_salida)
        filas.append({
            'id': c.id,
            'fecha': _fmt_fecha(c.fecha),
            'origen': c.get_origen_display() if c.origen else (c.origen or '—'),
            'origen_key': c.origen or '',
            'modelo': c.modelo or '—',
            'agente': c.agente.nombre if c.agente_id else '—',
            'prompt_preview': c.prompt_preview or '',
            'tokens_in': c.tokens_entrada,
            'tokens_out': c.tokens_salida,
            'tokens_total': c.tokens_total,
            'costo_usd': round(costo, 6),
            'costo_ref_usd': round(costo_ref, 6),
            'incluido': costos_ia.en_suscripcion(c.modelo) or costos_ia.es_local(c.modelo),
        })

    # Totales del día y del mes (iterando; costo depende del modelo por fila)
    def _acumular(desde):
        tot = {'requests': 0, 'tokens': 0, 'costo': 0.0, 'costo_ref': 0.0, 'por_modelo': {}, 'por_origen': {}}
        for c in ConsumoTokenIA.objects.filter(fecha__date__gte=desde).only(
                'modelo', 'origen', 'tokens_entrada', 'tokens_salida', 'tokens_total'):
            costo = costos_ia.costo_desde_consumo(c)
            costo_ref = costos_ia.costo_referencia_usd(c.tokens_entrada, c.tokens_salida)
            tot['requests'] += 1
            tot['tokens'] += c.tokens_total or 0
            tot['costo'] += costo
            tot['costo_ref'] += costo_ref
            m = c.modelo or '—'
            o = c.get_origen_display() if c.origen else '—'
            pm = tot['por_modelo'].setdefault(m, {'tokens': 0, 'costo': 0.0, 'costo_ref': 0.0, 'requests': 0})
            pm['tokens'] += c.tokens_total or 0; pm['costo'] += costo; pm['costo_ref'] += costo_ref; pm['requests'] += 1
            po = tot['por_origen'].setdefault(o, {'tokens': 0, 'costo': 0.0, 'costo_ref': 0.0, 'requests': 0})
            po['tokens'] += c.tokens_total or 0; po['costo'] += costo; po['costo_ref'] += costo_ref; po['requests'] += 1
        tot['costo'] = round(tot['costo'], 6)
        tot['costo_ref'] = round(tot['costo_ref'], 6)
        for d in (tot['por_modelo'], tot['por_origen']):
            for v in d.values():
                v['costo'] = round(v['costo'], 6)
                v['costo_ref'] = round(v['costo_ref'], 6)
        return tot

    mes = _acumular(inicio_mes)
    hoy_t = _acumular(hoy)
    suscripcion = float(getattr(costos_ia, 'SUSCRIPCION_MENSUAL_USD', 0.0) or 0.0)
    amortizado = round(suscripcion / mes['requests'], 6) if mes['requests'] else 0.0
    ahorro_mes = round(mes['costo_ref'] - suscripcion, 6)  # equivalente nube - lo que pagas fijo

    return JsonResponse({
        'ok': True,
        'generado': ahora.strftime('%Y-%m-%d %H:%M:%S'),
        'facturacion': {
            'tipo': 'suscripcion_fija',
            'suscripcion_mensual_usd': round(suscripcion, 2),
            'costo_amortizado_por_request_usd': amortizado,
            'equivalente_nube_mes_usd': mes['costo_ref'],
            'ahorro_vs_nube_mes_usd': ahorro_mes,
            'modelo_referencia': getattr(costos_ia, 'MODELO_REFERENCIA', ''),
        },
        'hoy': hoy_t,
        'mes': mes,
        'ultimos': filas,
    })


@_solo_superusuario(api=True)
@secure_module
def api_traza_detalle(request, cid):
    """Detalle COMPLETO de un request de consumo: qué enviamos (mensaje + prompt
    ensamblado), qué retornó el LLM, tokens y costo."""
    from django.conf import settings
    from django.utils import timezone
    from crm.models import ConsumoTokenIA
    from crm import costos_ia

    try:
        c = ConsumoTokenIA.objects.select_related('agente', 'apikey', 'conversacion').get(pk=cid)
    except ConsumoTokenIA.DoesNotExist:
        return JsonResponse({'ok': False, 'error': 'No encontrado'}, status=404)

    f = c.fecha
    if settings.USE_TZ and timezone.is_aware(f):
        f = timezone.localtime(f)

    proveedor_map = {2: 'Gemini', 3: 'OpenAI', 4: 'Claude', 5: 'Ollama'}
    prov = ''
    try:
        prov = proveedor_map.get(getattr(c.apikey, 'proveedor', None), '')
    except Exception:
        prov = ''

    return JsonResponse({
        'ok': True,
        'id': c.id,
        'fecha': f.strftime('%Y-%m-%d %H:%M:%S'),
        'origen': c.get_origen_display() if c.origen else (c.origen or '—'),
        'modelo': c.modelo or '—',
        'proveedor': prov or '—',
        'agente': c.agente.nombre if c.agente_id else '—',
        'conversacion': str(c.conversacion) if c.conversacion_id else '',
        'tokens_in': c.tokens_entrada,
        'tokens_out': c.tokens_salida,
        'tokens_total': c.tokens_total,
        'costo_usd': round(costos_ia.costo_desde_consumo(c), 6),
        'costo_ref_usd': round(costos_ia.costo_referencia_usd(c.tokens_entrada, c.tokens_salida), 6),
        'incluido': costos_ia.en_suscripcion(c.modelo) or costos_ia.es_local(c.modelo),
        # Lo "todito":
        'mensaje_usuario': c.mensaje_usuario or '',
        'prompt_preview': c.prompt_preview or '',
        'prompt_full': c.prompt_full or '',
        'respuesta_full': c.respuesta_full or '',
        'tiene_full': bool(c.prompt_full or c.respuesta_full),
    })
