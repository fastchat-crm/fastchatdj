import requests


def traerApiPersona(documento):
    try:
        urlEnlace = _url_ister(documento)
        respuesta = requests.get(urlEnlace).json()
        if 'data' in respuesta and respuesta['result'] == 'ok':
            if 'error' in respuesta['data']:
                raise NameError(f"Error al obtener datos")
            datosResp = respuesta['data']['data'][0]
            return True, datosResp
    except Exception as ex:
        return False, f"{ex}"


# PARA BUSCAR PERSONA EN ELEMENTO SELECT2 SEGUN EL TIPO DE BUSQUEDA QUE ENVIEN DESDE EL TEMPLATE
def _documento_enmascarado(documento):
    """Últimos 4 dígitos: distinguen homónimos en el selector sin mostrar la cédula completa."""
    documento = documento or ''
    return f'•••{documento[-4:]}' if documento else ''


def filtro_persona_select(request, idsexcluidas=None):
    from django.db.models import Q
    from autenticacion.models import Usuario
    # Superusuario en el perfil Administrador (`ve_todo`): cualquier usuario. Los demás, también el superusuario en el
    # perfil Normal: solo su equipo (dueño o miembros de sus sesiones) y ellos mismos, sin buscar por documento y con
    # el documento enmascarado (docs/SEGURIDAD.md 2.23).
    from whatsapp.permisos_sesion import ve_todo
    superusuario = ve_todo(request.user)
    idsexcluidas = list(idsexcluidas or [])
    try:
        idsagregados = request.GET.get('idsagregados', '')
        tipos = request.GET.get('tipo', '').split(', ')
        if idsagregados:
            idsagregados = idsagregados.split(',')
            idsexcluidas += [idl for idl in idsagregados]
        q = request.GET['q'].upper().strip()
        s = q.split(" ")
        filtro = Q(status=True)
        for idx, tipo in enumerate(tipos, start=1):
            if idx == 1:
                if tipo == "administrativos":
                    filtro = filtro & Q(perfiladministrativo__isnull=False)
                elif tipo == "clientes":
                    filtro = filtro & Q(perfilpersona__isnull=False)
            else:
                if tipo == "administrativos":
                    filtro = filtro | Q(perfiladministrativo__isnull=False)
                elif tipo == "clientes":
                    filtro = filtro | Q(perfilpersona__isnull=False)

        qspersona = Usuario.objects.filter(filtro).exclude(id__in=idsexcluidas).order_by('last_name')
        if not superusuario:
            from whatsapp.permisos_sesion import companeros_de_equipo
            qspersona = qspersona.filter(pk__in=companeros_de_equipo(request.user))
        por_documento = (Q(documento__icontains=q) | Q(documento__contains=q)) if superusuario else Q()
        if len(s) == 1:
            qspersona = qspersona.filter((Q(first_name__icontains=q) | Q(last_name__icontains=q) | por_documento),
                                         Q(status=True)).distinct()[:15]
        elif len(s) == 2:
            qspersona = qspersona.filter(Q(last_name__contains=q) | Q(first_name__icontains=q)).filter(status=True).distinct()[:15]
        elif len(s) == 3:
            qspersona = qspersona.filter(
                (Q(first_name__contains=s[0]+' '+s[1]) & Q(last_name__contains=s[2])) |
                (Q(first_name__contains=s[2]) & Q(last_name__contains=s[0]+' '+s[1]))).filter(status=True).distinct()[:15]
        else:
            qspersona = qspersona.filter(
                (Q(first_name__contains=s[0]+' '+s[1]) & Q(last_name__contains=s[2]+' '+s[3])) |
                (Q(first_name__contains=s[2]+' '+s[3]) & Q(last_name__contains=s[0]+' '+s[1]))).filter(status=True).distinct()[:15]
        resp = [{'id': qs.pk, 'text': f"{qs.full_name()}",
                 'documento': qs.documento if superusuario else _documento_enmascarado(qs.documento),
                 'foto': qs.get_foto()} for qs in qspersona]
        return resp
    except Exception as ex:
        pass

class FaltaClaveIster(Exception):
    """No está configurada la variable de entorno ISTER_API_KEY."""


def _url_ister(documento):
    """URL de la API de personas de ister.academicok.com con la clave de ISTER_API_KEY (variable de entorno, nunca en
    el código). Sin la variable lanza FaltaClaveIster."""
    import os
    from urllib.parse import urlencode
    clave = (os.environ.get('ISTER_API_KEY') or '').strip()
    if not clave:
        raise FaltaClaveIster('Falta configurar ISTER_API_KEY')
    parametros = urlencode({'a': 'apidatospersona', 'cedula': documento, 'key': clave})
    return 'https://ister.academicok.com/api?' + parametros
