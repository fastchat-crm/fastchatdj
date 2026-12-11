import json
from django.db.models import Q
from django.views import View

from area_geografica.models import Provincia, Ciudad, Pais
from autenticacion.models import Usuario
from django.http import JsonResponse, HttpResponse


# Acciones que pueden invocarse sin sesión (formularios públicos de registro y
# catálogos geográficos). El resto expone datos de usuarios (PII) y exige login.
# `duplicado`, `duplicado-documento` y `consultarcedulaadmin` ya no son públicas (auditoría 2026-12-05, M5):
# ninguna página sin sesión las usa y permitían enumerar usuarios y cédulas. `duplicado-mail` tampoco (registro
# seguro, 2026-12-07): el registro responde igual si el correo ya tiene cuenta y esta consulta lo delataba.
ACCIONES_PUBLICAS = {
    'consultar-prefijo-celular-por-pais',
    'consultar-area-geografica',
}
# Públicas que dicen si existe una cuenta: límite por IP sin sesión (registro.js consulta una vez por cambio).
ACCIONES_LIMITADAS = {'duplicado-mail'}
# Dicen si una cédula o un usuario tiene cuenta y ninguna plantilla ni JS las usa: solo superusuario (los clientes
# del panel son staff, así que `is_staff` no protege).
ACCIONES_SOLO_SUPERUSUARIO = {'consultarcedulaadmin', 'duplicado', 'duplicado-documento'}
LIMITE_ANONIMO = (20, 60)  # consultas, segundos


def _supera_limite(request):
    from core.funciones import get_client_ip
    from whatsapp import estado_compartido
    limite, segundos = LIMITE_ANONIMO
    return estado_compartido.incr(f'ajax:publica:ip:{get_client_ip(request) or ""}', ttl=segundos) > limite


def _puede_ver_dato_de(request, pk):
    """True si quien consulta puede ver username/documento del usuario `pk`:
    el superusuario en el perfil Administrador (`ve_todo`), o el propio usuario."""
    from whatsapp.permisos_sesion import ve_todo
    if ve_todo(request.user):
        return True
    try:
        return int(pk) == request.user.pk
    except (TypeError, ValueError):
        return False


class ConsultasAjax(View):
    def get(self, request, *args, **kwargs):
        try:
            accion = kwargs['accion']

            if accion not in ACCIONES_PUBLICAS and not request.user.is_authenticated:
                return JsonResponse({'state': False, 'error': 'No autorizado.'}, status=403)
            if accion in ACCIONES_SOLO_SUPERUSUARIO and not request.user.is_superuser:
                return JsonResponse({'state': False, 'error': 'No autorizado.'}, status=403)
            if accion in ACCIONES_LIMITADAS and not request.user.is_authenticated and _supera_limite(request):
                return JsonResponse({'state': False, 'error': 'Demasiadas consultas. Intenta en un momento.'},
                                    status=429)

            if accion == 'consultar-prefijo-celular-por-pais':
                id = request.GET['id'].lower()
                model = (request.GET.get('model') or '').lower()
                if model == 'ciudad':
                    pais = Ciudad.objects.get(id=id).provincia.pais
                else:
                    pais = Pais.objects.get(id=id)
                codigo = pais.codigotelefono or ""
                if len(codigo) > 0 and not codigo.startswith("+"):
                    codigo = "+{}".format(codigo)
                return JsonResponse({"prefijo": codigo})

            if accion == 'consultar-area-geografica':
                id = request.GET['id'].lower()
                carga = request.GET['carga'].lower()
                seleccionado = json.loads(request.GET.get('seleccionado') or '{}')

                provinciasHtml = ''
                ciudadesHtml = ''

                provinciaSelected = int(seleccionado.get("provinciaSelected") or 0)
                ciudadSelected = int(seleccionado.get("ciudadSelected") or 0)

                if carga == 'pais':
                    provincias = Provincia.objects.filter(status=True, pais_id=id).order_by('nombre')
                    for p in provincias:
                        provinciasHtml += '<option value="{}" {}>{}</option>'.format(p.id, "", p.nombre)
                    if provinciaSelected and provincias.filter(id=provinciaSelected).exists():
                        ciudades = Ciudad.objects.filter(status=True, provincia_id=provinciaSelected).order_by('nombre')
                        for p in ciudades:
                            ciudadesHtml += '<option value="{}" {}>{}</option>'.format(p.id,
                                                                                         "",
                                                                                         p.nombre)

                if carga == 'provincia':
                    ciudades = Ciudad.objects.filter(status=True, provincia_id=id).order_by('nombre')
                    for p in ciudades:
                        ciudadesHtml += '<option value="{}" {}>{}</option>'.format(p.id,
                                                                                     "",
                                                                                     p.nombre)

                return JsonResponse({"provinciasHtml": provinciasHtml, "ciudadesHtml": ciudadesHtml})


            if accion == 'consultarusername':
                username = request.GET['username'].lower()
                pk = request.GET.get('pk', '0') or 0
                val = ''
                buscado = '"{}"'.format(username)
                if Usuario.objects.filter(username=username).exclude(pk=pk).exists():
                    # `val` (username actual del registro `pk`) solo para el
                    # superusuario o el propio usuario: si no, sirve para
                    # recorrer usernames de cualquier cuenta por id.
                    if _puede_ver_dato_de(request, pk):
                        val = Usuario.objects.get(pk=pk).username if Usuario.objects.filter(pk=pk).exists() else ""
                    state = True
                else:
                    state = False
                response = JsonResponse({'state': state, 'val': val, 'buscado': buscado})
                return HttpResponse(response.content)

            if accion == 'buscarusuarios':
                # Devuelve documento + nombre de cualquier usuario activo: solo
                # superusuario. Ninguna pantalla lo usa hoy.
                if not request.user.is_superuser:
                    return JsonResponse({'state': False, 'error': 'No autorizado.'}, status=403)
                q = request.GET["q"]
                modelo = Usuario.objects.filter(Q(is_active=True) & (Q(first_name__icontains=q) |
                                                                     Q(last_name__icontains=q) |
                                                                     Q(documento__icontains=q) |
                                                                     Q(username__icontains=q)))
                resp = {
                    "results": [
                        {'id': str(cr.pk), 'text': cr.__str__()} for
                        cr in modelo
                    ]
                }
                return JsonResponse(resp, safe=False)

            if accion == 'consultarcedula':
                documento = request.GET['documento']
                pk = request.GET.get('pk', '0') or 0
                val = ''
                buscado = '"{}"'.format(documento)
                if Usuario.objects.filter(documento=documento).exclude(pk=pk).exists():
                    # Mismo criterio que `consultarusername`: el documento de
                    # otra cuenta no se devuelve (es su contraseña inicial).
                    if _puede_ver_dato_de(request, pk):
                        val = Usuario.objects.get(pk=pk).documento if Usuario.objects.filter(
                            pk=pk).exists() else ""
                    state = True
                else:
                    state = False
                response = JsonResponse({'state': state, 'val': val, 'buscado': buscado})
                return HttpResponse(response.content)

            if accion == 'consultarcedulaadmin':
                cedula = request.GET['cedula']
                if Usuario.objects.filter(documento=cedula).exists():
                    state = True
                else:
                    state = False
                response = JsonResponse({'state': state})
                return HttpResponse(response.content)

            if accion == 'duplicado':
                username = (request.GET.get('username') or '').strip()
                if not username:
                    return JsonResponse({'state': False, 'error': 'Falta el parámetro username.'}, status=400)
                c = Usuario.objects.filter(username=username.lower()).count()
                if c > 0:
                    respuesta = True
                else:
                    respuesta = False
                response = JsonResponse({'respuesta': respuesta})
                return HttpResponse(response.content)

            if accion == 'duplicado-mail':
                email = (request.GET.get('mail') or '').strip()
                if not email:
                    return JsonResponse({'state': False, 'error': 'Falta el parámetro mail.'}, status=400)
                if request.user.is_authenticated:
                    model = Usuario.objects.filter(email=email, is_active=True).exclude(
                        email=request.user.email)
                else:
                    model = Usuario.objects.filter(email=email, is_active=True)
                if model.exists():
                    state = True
                else:
                    state = False
                response = JsonResponse({'respuesta': state})
                return HttpResponse(response.content)

            if accion == 'duplicado-documento':
                documento = (request.GET.get('documento') or '').strip()
                if not documento:
                    return JsonResponse({'state': False, 'error': 'Falta el parámetro documento.'}, status=400)
                if request.user.is_authenticated:
                    model = Usuario.objects.filter(documento=documento, is_active=True).exclude(documento=request.user.documento)
                else:
                    model = Usuario.objects.filter(documento=documento, is_active=True)
                if model.exists():
                    state = True
                else:
                    state = False
                response = JsonResponse({'respuesta': state})
                return HttpResponse(response.content)

            return JsonResponse({'state': False, 'error': 'Acción desconocida.'}, status=404)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('ConsultasAjax GET falló')
            return JsonResponse({'state': False, 'error': 'Error al procesar la solicitud.'}, status=500)

    def post(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'state': False, 'error': 'No autorizado.'}, status=403)
        return JsonResponse({'state': False, 'error': 'Acción no soportada.'}, status=404)
