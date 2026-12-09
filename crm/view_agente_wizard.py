"""Wizard de creación rápida de un agente IA en 3 pasos.

Pensado para usuarios nuevos que no saben por dónde empezar. Llena lo
mínimo indispensable y delega los detalles avanzados al form completo
post-creación.

Pasos:
    1. Nombre + personalidad_preset (radio cards).
    2. Contexto del negocio (textarea libre — se guarda como contexto_estatico).
    3. Revisar y crear. El agente responde con la IA de la plataforma (`crm.topes_ia.claves_para`, clave de uso
       general). Solo el Administrador de la plataforma ve y puede elegir una API Key propia; el cliente no ve
       claves ni modelos (decisión del dueño), y una `apikey_id` que mande a mano se ignora.
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render

from core.constantes import PERSONALIDAD_PRESETS
from core.funciones import addData, secure_module, get_encrypt
from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA
from seguridad.perfiles import es_administrador_plataforma

logger = logging.getLogger(__name__)


@login_required
@secure_module
def agente_wizard_view(request):
    """GET: render wizard.  POST: crea el agente y redirige al form completo."""
    perfil = PerfilNegocioIA.objects.filter(usuario=request.user).first()
    if not perfil:
        messages.error(request, 'Configura tu perfil de empresa antes de crear un agente.')
        return redirect('/crm/perfil_empresa/')

    ve_ia = es_administrador_plataforma(request.user)

    if request.method == 'POST':
        nombre = (request.POST.get('nombre') or '').strip()
        preset = (request.POST.get('personalidad_preset') or 'amable').strip()
        contexto = (request.POST.get('contexto_negocio') or '').strip()
        apikey_id = (request.POST.get('apikey_id') or '') if ve_ia else ''

        errores = {}
        if not nombre:
            errores['nombre'] = 'Ponle un nombre al agente.'
        if preset not in PERSONALIDAD_PRESETS:
            errores['personalidad_preset'] = 'Elige una personalidad válida.'
        apikey_obj = None
        if apikey_id:
            # Solo las keys de su perfil (el superusuario, todas): un id ajeno responde como uno inexistente.
            from agents_ai.providers.capacidades import solo_chat
            from crm.forms import claves_asignables
            apikey_obj = solo_chat(claves_asignables(request.user)).filter(pk=apikey_id).first() if str(apikey_id).isdigit() else None
            if not apikey_obj:
                errores['apikey'] = 'La API Key seleccionada no existe.'

        if errores:
            return JsonResponse({'result': False, 'errores': errores}, status=400)

        # `descripcion` es required en el modelo. Si el usuario no la dio,
        # generamos una a partir del nombre — el preset llena el resto.
        descripcion = (request.POST.get('descripcion') or '').strip()
        if not descripcion:
            descripcion = f'Agente {nombre} listo para atender clientes por WhatsApp.'

        agente = AgentesIA(
            perfil=perfil,
            nombre=nombre,
            descripcion=descripcion,
            personalidad_preset=preset,
            # contexto_estatico = texto libre del paso 2 (se inyecta directo al
            # prompt, sin embeddings — ideal para FAQs cortas/menús/políticas).
            contexto_estatico=contexto or None,
        )
        # save() del modelo aplica el preset y rellena los 5 campos persona.
        agente.save()
        if apikey_obj:
            agente.apikey.add(apikey_obj)

        ok_enc, enc = get_encrypt(agente.id)
        chat_url = f'/crm/entrenamiento/chat/{enc}/' if ok_enc else ''

        # Provisiona el tenant RAG del agente e indexa el conocimiento inicial
        # (contexto_estatico). No fatal — el agente queda creado igual.
        try:
            from agents_ai import indexador_conocimiento as _idx
            _idx.provisionar_e_indexar_inicial(agente)
        except Exception as exc:
            logger.warning('Provisión/indexado RAG del agente %s falló: %s', agente.id, exc)

        return JsonResponse({
            'result': True,
            'agente_id': agente.id,
            'redirect': chat_url or f'/crm/entrenamiento/?action=procedimiento&id={agente.id}',
            'redirect_editor': f'/crm/entrenamiento/?action=procedimiento&id={agente.id}',
            'chat_url': chat_url,
            'mensaje': f'Listo, {nombre} creado. Probalo ahora mismo en el chat — lo avanzado lo afinas después en el editor.',
        })

    # GET — render wizard
    from agents_ai.providers.capacidades import solo_chat
    apikeys = (list(solo_chat(ApiKeyIA.objects.filter(perfil=perfil, status=True)).values('id', 'alias', 'proveedor'))
               if ve_ia else [])
    data = {
        'titulo': 'Crear Agente IA — modo rápido',
        'personalidad_presets': PERSONALIDAD_PRESETS,
        'apikeys': apikeys,
        've_ia_infraestructura': ve_ia,
    }
    addData(request, data)
    return render(request, 'crm/entrenamiento/agente/wizard.html', data)
