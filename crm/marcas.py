"""Una sola puerta para saber con qué marca trabaja cada cosa y para guardar su identidad (lotes 0 y 2 de «varias marcas
por cliente», estudio en `staging_diseno/propuestas/estudio_varias_marcas_2026-12-21.md`).

El cliente es `PerfilNegocioIA` (claves, topes, consumo, agentes); su identidad de marca vive en `Marca` (`crm/models.py`).
Hoy cada cliente usa solo su marca por defecto, que se crea sola la primera vez que se pide, con la identidad que ya
tenía (perfil, tema del dueño y logo de su `Empresa`). Desde ahí `Marca` es la fuente de verdad: quien guarda lo hace con
`guardar_identidad`, `guardar_colores` o `guardar_logo`, y la marca por defecto se copia al perfil, al tema y a la
`Empresa`, que siguen leyendo los agentes del chat, la administración, el inicio y la bienvenida. `crm/test_marcas.py`
falla si alguien vuelve a resolver la marca por su lado.

- `marca_activa(usuario)`: (perfil, rol) con que trabaja una persona en las pantallas sin cuenta elegida (Mi marca,
  Crear con IA, Sugerir con IA). Es `equipos_marca.marca_del_usuario`.
- `marca_de_cliente(cliente_id)` y `marca_de_cuenta(sesion)`: el perfil de un dueño de cuentas, para lo que ya está
  atado a una cuenta (cierre del reel, clips con IA, lectura de pauta). No crean nada.
- `marca_por_defecto(perfil)`: la `Marca` por defecto del cliente.
"""

CAMPOS_PERFIL = (('nombre', 'nombre_empresa'), ('descripcion', 'descripcion_empresa'),
                 ('publico_objetivo', 'publico_objetivo'), ('sitio_web', 'sitio_web'), ('localidad', 'localidad'),
                 ('industria_id', 'industria_id'), ('actividad_id', 'actividad_id'), ('tipografia', 'tipografia'))
LARGOS = {'nombre': 200, 'localidad': 100, 'tipografia': 20}


def marca_activa(usuario):
    """(perfil, rol) de la marca con la que trabaja `usuario`; rol: dueno, supervisor o asesor. El perfil es None si el
    dueño de sus cuentas todavía no tiene marca."""
    from crm import equipos_marca as eq
    return eq.marca_del_usuario(usuario)


def marca_de_cliente(cliente_id):
    """`PerfilNegocioIA` vigente del dueño de cuentas `cliente_id`, o None."""
    if not cliente_id:
        return None
    from crm.models import PerfilNegocioIA
    return PerfilNegocioIA.objects.filter(usuario_id=cliente_id, status=True).first()


def marca_de_cuenta(sesion):
    """La marca de una cuenta conectada (`SesionWhatsApp`): hoy, la de su dueño."""
    return marca_de_cliente(getattr(sesion, 'usuario_id', None))


def _empresa_de(usuario_id):
    from seguridad.models import Empresa
    return Empresa.objects.filter(responsables=usuario_id, status=True).order_by('pk').first()


def _texto(campo, valor):
    texto = '' if valor is None else str(valor)
    return texto[:LARGOS[campo]] if campo in LARGOS else texto


def _desde_el_perfil(perfil):
    """La identidad que el cliente ya tenía antes de existir `Marca`, con los nombres de `Marca`."""
    from crm import tema_resolucion as tema
    datos = {campo: (getattr(perfil, origen, None) if campo.endswith('_id') else _texto(campo, getattr(perfil, origen, None)))
             for campo, origen in CAMPOS_PERFIL}
    guardado = tema._colores_de_valor(perfil.tema)
    datos['colores'] = dict(perfil.tema) if guardado else {}
    empresa = _empresa_de(perfil.usuario_id)
    datos['logo'] = empresa.logo.name if empresa is not None and empresa.logo else ''
    return datos


def marca_por_defecto(perfil):
    """La `Marca` por defecto del cliente, o None sin perfil. La primera vez la crea con la identidad que ya tenía."""
    if perfil is None:
        return None
    from django.db import IntegrityError, transaction
    from crm.models import Marca
    marca = Marca.objects.filter(perfil=perfil, por_defecto=True, status=True).first()
    if marca is not None:
        return marca
    try:
        with transaction.atomic():
            return Marca.objects.create(perfil=perfil, por_defecto=True, **_desde_el_perfil(perfil))
    except IntegrityError:
        return Marca.objects.filter(perfil=perfil, por_defecto=True, status=True).first()


def actualizar_desde_el_perfil(perfil, usuario_id=None):
    """Para lo que todavía escribe directo en el perfil o en la `Empresa` (formularios viejos y la administración de
    empresas): copia esa identidad a la marca por defecto."""
    marca = marca_por_defecto(perfil)
    if marca is None:
        return None
    datos = _desde_el_perfil(perfil)
    cambios = [campo for campo, valor in datos.items()
               if (marca.logo.name or '' if campo == 'logo' else getattr(marca, campo)) != valor]
    for campo in cambios:
        setattr(marca, campo, datos[campo])
    if cambios:
        marca.save(usuario_id=usuario_id, update_fields=cambios)
    return marca


def colores_guardados(marca):
    """(primario, secundario) propios de la marca, o None si sigue los de la plataforma."""
    from crm import tema_resolucion as tema
    return tema._colores_de_valor(marca.colores) if marca is not None else None


def guardar_identidad(marca, usuario_id=None, **valores):
    """Guarda en `marca` los campos de identidad que llegan (los de `CAMPOS_PERFIL`) y, si es la marca por defecto, los
    copia al perfil del cliente."""
    campos = [campo for campo, _origen in CAMPOS_PERFIL if campo in valores]
    if not campos:
        return marca
    for campo in campos:
        valor = valores[campo]
        setattr(marca, campo, valor if campo.endswith('_id') else _texto(campo, valor))
    marca.save(usuario_id=usuario_id, update_fields=campos)
    if marca.por_defecto:
        perfil = marca.perfil
        origenes = dict(CAMPOS_PERFIL)
        for campo in campos:
            setattr(perfil, origenes[campo], getattr(marca, campo))
        perfil.save(usuario_id=usuario_id, update_fields=[origenes[campo] for campo in campos])
    return marca


def guardar_colores(marca, par, request):
    """Principal y secundario propios de la marca (`par`, ya derivados) o None para seguir los de la plataforma. La
    marca por defecto también los deja en el tema del dueño (`crm/tema_resolucion.py`)."""
    from core import tema_plantilla as plantilla
    from crm import tema_resolucion as tema
    if par is None:
        marca.colores = {}
    else:
        guardado = tema._colores_de_valor({'primario': par[0], 'secundario': par[1]})
        if guardado is None:
            raise ValueError('Los colores deben tener el formato #RRGGBB.')
        marca.colores = {'primario': guardado[0], 'secundario': guardado[1], 'paleta': plantilla.paleta_de(*guardado)}
    marca.save(request=request, update_fields=['colores'])
    if marca.por_defecto:
        dueno_id = marca.perfil.usuario_id
        if par is None:
            tema._borrar_guardado(dueno_id, request)
        else:
            tema._escribir_guardado(dueno_id, par[0], par[1], request)
    return marca


def guardar_colores_del_dueno(dueno_id, par, request):
    """Colores de la marca por defecto del dueño `dueno_id` (la bienvenida); crea su perfil si todavía no tiene."""
    from crm.models import PerfilNegocioIA
    perfil, _ = PerfilNegocioIA.objects.get_or_create(usuario_id=dueno_id)
    return guardar_colores(marca_por_defecto(perfil), par, request)


def guardar_logo(marca, archivo, usuario_id=None):
    """Guarda el logo de la marca. El de la marca por defecto también queda como logo de la `Empresa` del dueño (el
    mismo archivo), que se crea si no existe."""
    from seguridad.models import Empresa
    marca.logo = archivo
    marca.save(usuario_id=usuario_id, update_fields=['logo'])
    if marca.por_defecto:
        perfil = marca.perfil
        empresa = _empresa_de(perfil.usuario_id)
        if empresa is None:
            nombre = marca.nombre or perfil.usuario.get_full_name() or perfil.usuario.username
            empresa = Empresa(nombre=nombre[:100])
            empresa.save()
            empresa.responsables.add(perfil.usuario)
        empresa.logo = marca.logo.name
        empresa.save()
    return marca


def al_cambiar_empresa(empresa, usuario_id=None):
    """La administración de empresas cambió una `Empresa`: sus responsables cuya primera empresa es esta toman su logo
    en la marca por defecto."""
    from crm.models import PerfilNegocioIA
    for perfil in PerfilNegocioIA.objects.filter(usuario__in=empresa.responsables.all(), status=True):
        if _empresa_de(perfil.usuario_id) == empresa:
            actualizar_desde_el_perfil(perfil, usuario_id)
