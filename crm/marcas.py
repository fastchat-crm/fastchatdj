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
- `marca_de(perfil)`: la marca con que se trabaja ahora: la que eligió la pantalla para esta petición (`fijar` y
  `soltar`, hoy solo Mi marca con `?marca=`) o la por defecto. La voz, el manual, los especialistas, los colores y el
  logo la piden así, sin recibirla por parámetro.
"""
from contextvars import ContextVar

_ELEGIDA = ContextVar('marca_elegida', default=None)
_IDIOMA = ContextVar('idioma_elegido', default='')
IDIOMAS = ('Español', 'English', 'Português', 'Français', 'Italiano', 'Deutsch')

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


def fijar(marca):
    """Deja `marca` como la elegida en esta petición. Devuelve la ficha para `soltar`."""
    return _ELEGIDA.set(marca)


def soltar(ficha):
    if ficha is not None:
        _ELEGIDA.reset(ficha)


def elegida(perfil):
    """La marca elegida en esta petición si es de este cliente; si no, None."""
    marca = _ELEGIDA.get()
    if marca is not None and perfil is not None and marca.perfil_id == perfil.pk:
        return marca
    return None


def marca_de(perfil):
    """La marca con que se trabaja ahora para este cliente: la elegida en la petición o la por defecto."""
    return elegida(perfil) or marca_por_defecto(perfil)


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


TEXTO_SIN_NOMBRE = 'Escribe el nombre de la marca (hasta 200 caracteres).'
TEXTO_NOMBRE_REPETIDO = 'Ya tienes una marca con ese nombre.'
TEXTO_BAJA_POR_DEFECTO = 'Esta es tu marca por defecto. Elige otra como marca por defecto antes de darla de baja.'
CAMPOS_COPIA = ('descripcion', 'publico_objetivo', 'sitio_web', 'localidad', 'industria_id', 'actividad_id', 'colores',
                'tipografia')
CAMPOS_VOZ = ('equipo_id', 'version_vista', 'tono', 'palabras_si', 'palabras_no', 'hashtags', 'cierre', 'usar_emojis',
              'idioma', 'preferencias')


def marcas_de(perfil):
    """Las marcas vigentes del cliente, la por defecto primero (se crea si todavía no existe)."""
    from crm.models import Marca
    if marca_por_defecto(perfil) is None:
        return []
    return list(Marca.objects.filter(perfil=perfil, status=True).order_by('-por_defecto', 'nombre', 'id'))


def marca_del_cliente(perfil, marca_id):
    """La marca `marca_id` si es del cliente y está vigente; si no, None. Acepta lo que llega del navegador."""
    from crm.models import Marca
    texto = str(marca_id or '').strip()
    if perfil is None or not (texto.isascii() and texto.isdigit() and len(texto) <= 18):
        return None
    return Marca.objects.filter(pk=int(texto), perfil=perfil, status=True).first()


def cuentas_de(perfil):
    """Las cuentas conectadas del dueño de la marca, las que se pueden asignar a una de sus marcas."""
    from whatsapp.models import SesionWhatsApp
    return SesionWhatsApp.objects.filter(usuario_id=perfil.usuario_id, status=True).order_by('proveedor', 'nombre', 'id')


def _nombre_valido(perfil, nombre, excepto=None):
    from crm.models import Marca
    nombre = ' '.join(str(nombre or '').split())
    if not nombre or len(nombre) > LARGOS['nombre']:
        raise ValueError(TEXTO_SIN_NOMBRE)
    repetidas = Marca.objects.filter(perfil=perfil, status=True, nombre__iexact=nombre)
    if excepto is not None:
        repetidas = repetidas.exclude(pk=excepto.pk)
    if repetidas.exists():
        raise ValueError(TEXTO_NOMBRE_REPETIDO)
    return nombre


def crear_marca(perfil, nombre, usuario_id=None, copiar_de=None):
    """Una marca nueva del cliente, vacía o copiando la identidad y la voz de `copiar_de` (otra marca suya). Los
    productos y servicios no se copian: los que no tienen marca ya los ven todas."""
    from django.db import transaction
    from crm import equipos_marca as eq
    from crm.models import AjusteExpertoMarca, Marca, MarcaEquipo
    marca_por_defecto(perfil)
    nombre = _nombre_valido(perfil, nombre)
    if copiar_de is not None and copiar_de.perfil_id != perfil.pk:
        raise ValueError('Solo puedes copiar una de tus marcas.')
    with transaction.atomic():
        datos = {campo: getattr(copiar_de, campo) for campo in CAMPOS_COPIA} if copiar_de is not None else {}
        marca = Marca(perfil=perfil, nombre=nombre, por_defecto=False, **datos)
        if copiar_de is not None and copiar_de.logo:
            marca.logo = copiar_de.logo.name
        marca.save(usuario_id=usuario_id)
        voz = eq.marca_equipo_de(perfil, copiar_de) if copiar_de is not None else None
        if voz is not None:
            nueva = MarcaEquipo(perfil=perfil, marca=marca, **{campo: getattr(voz, campo) for campo in CAMPOS_VOZ})
            nueva.save(usuario_id=usuario_id)
            for ajuste in voz.ajustes.filter(status=True):
                AjusteExpertoMarca(marca_equipo=nueva, rol=ajuste.rol, activo=ajuste.activo,
                                   nivel_detalle=ajuste.nivel_detalle, instrucciones_extra=ajuste.instrucciones_extra,
                                   extras=ajuste.extras).save(usuario_id=usuario_id)
    return marca


def renombrar(marca, nombre, usuario_id=None):
    return guardar_identidad(marca, usuario_id, nombre=_nombre_valido(marca.perfil, nombre, excepto=marca))


def usar_por_defecto(marca, request):
    """Deja `marca` como la marca por defecto del cliente y copia su identidad al perfil, al tema y a la `Empresa`. La
    voz sin marca (la de antes de `crm.Marca`) queda con la marca por defecto anterior."""
    from django.db import transaction
    from crm.models import Marca, MarcaEquipo
    if marca.por_defecto:
        return marca
    usuario_id = getattr(getattr(request, 'user', None), 'id', None)
    with transaction.atomic():
        anterior = marca_por_defecto(marca.perfil)
        MarcaEquipo.objects.filter(perfil=marca.perfil, marca__isnull=True, status=True).update(marca=anterior)
        Marca.objects.filter(pk=anterior.pk).update(por_defecto=False)
        Marca.objects.filter(pk=marca.pk).update(por_defecto=True)
        marca.refresh_from_db()
        guardar_identidad(marca, usuario_id, **{campo: getattr(marca, campo) for campo, _o in CAMPOS_PERFIL})
        guardar_colores(marca, colores_guardados(marca), request)
        if marca.logo:
            guardar_logo(marca, marca.logo.name, usuario_id)
    return marca


def dar_de_baja(marca, usuario_id=None):
    """Da de baja una marca que no es la por defecto: sus cuentas vuelven a la marca por defecto y su voz se apaga."""
    from django.db import transaction
    from crm.models import MarcaEquipo
    from whatsapp.models import SesionWhatsApp
    if marca.por_defecto:
        raise ValueError(TEXTO_BAJA_POR_DEFECTO)
    with transaction.atomic():
        SesionWhatsApp.objects.filter(marca=marca).update(marca=None)
        for voz in MarcaEquipo.objects.filter(marca=marca, status=True):
            voz.status = False
            voz.save(usuario_id=usuario_id, update_fields=['status'])
        marca.status = False
        marca.save(usuario_id=usuario_id, update_fields=['status'])
    return marca


def asignar_cuentas(marca, ids_cuentas, usuario_id=None):
    """Las cuentas marcadas quedan con `marca`; las que tenía y ya no están marcadas vuelven a la marca por defecto.
    Solo cuentan las cuentas del dueño de la marca. Devuelve cuántas cuentas cambiaron."""
    from django.db import transaction
    pedidas = {str(valor) for valor in ids_cuentas or []}
    cambios = 0
    with transaction.atomic():
        for cuenta in cuentas_de(marca.perfil).select_for_update():
            destino = marca.pk if str(cuenta.pk) in pedidas else (None if cuenta.marca_id == marca.pk else cuenta.marca_id)
            if cuenta.marca_id != destino:
                cuenta.marca_id = destino
                cuenta.save(usuario_id=usuario_id, update_fields=['marca'])
                cambios += 1
    return cambios


def productos_de(marca):
    """Productos vigentes que ve una marca: los suyos y los que no tienen marca (los ven todas)."""
    from django.db.models import F, Q
    return (marca.perfil.productos.filter(Q(marca=marca) | Q(marca__isnull=True), status=True)
            .order_by(F('marca').asc(nulls_last=True), '-id'))


def servicios_de(marca):
    """Servicios vigentes que ve una marca: los suyos y los que no tienen marca."""
    from django.db.models import F, Q
    return (marca.perfil.servicios.filter(Q(marca=marca) | Q(marca__isnull=True), status=True)
            .order_by(F('marca').asc(nulls_last=True), '-id'))


def idioma_valido(valor):
    """El idioma pedido si está en `IDIOMAS` (sin importar mayúsculas); si no, ''."""
    texto = str(valor or '').strip().lower()
    return next((idioma for idioma in IDIOMAS if idioma.lower() == texto), '')


def idioma_elegido():
    """El idioma que eligió la pantalla para esta petición ('' si no eligió: vale el de la voz de la marca)."""
    return _IDIOMA.get()


def _marca_guardada(request, perfil):
    """La marca con que se guardó el borrador o la pieza que se reabre (`?borrador=` o `?pieza=`), si es del cliente."""
    from whatsapp.models import BorradorCrearIA, PublicacionProgramada
    borrador, pieza = request.GET.get('borrador'), request.GET.get('pieza')
    if borrador and str(borrador).isdigit():
        fila = BorradorCrearIA.objects.filter(pk=int(borrador), usuario=request.user, status=True).values('marca_id').first()
        return marca_del_cliente(perfil, (fila or {}).get('marca_id'))
    if pieza and str(pieza).isdigit():
        fila = PublicacionProgramada.objects.filter(pk=int(pieza), status=True).values('marca_id').first()
        return marca_del_cliente(perfil, (fila or {}).get('marca_id'))
    return None


def con_marca_de_la_peticion(vista):
    """Decorador de las pantallas que generan con la marca: fija para toda la petición la marca de `?marca=` (o la del
    borrador o la pieza que se reabre) y el idioma de `?idioma=` o del campo `idioma`. Una marca ajena o un valor raro
    no fija nada y vale la por defecto."""
    from functools import wraps

    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        perfil = marca_activa(request.user)[0] if request.user.is_authenticated else None
        pedida = request.POST.get('marca') or request.GET.get('marca')
        marca = marca_del_cliente(perfil, pedida) if pedida else (_marca_guardada(request, perfil) if perfil else None)
        ficha_marca = fijar(marca) if marca is not None else None
        ficha_idioma = _IDIOMA.set(idioma_valido(request.POST.get('idioma') or request.GET.get('idioma')))
        try:
            return vista(request, *args, **kwargs)
        finally:
            _IDIOMA.reset(ficha_idioma)
            soltar(ficha_marca)
    return envuelta


def marcar_pieza(pieza, usuario):
    """Deja en la pieza la marca con que se creó (la elegida en la petición o la por defecto)."""
    from whatsapp.models import PublicacionProgramada
    perfil = marca_activa(usuario)[0]
    marca = marca_de(perfil) if perfil is not None else None
    if pieza is not None and marca is not None:
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(marca=marca)
        pieza.marca = marca
    return pieza


def textos_de_la_marca(marca):
    """Textos listos para el arte desde el material de la marca: productos y servicios (título y precio), slogan
    (subtítulo) y llamada a la acción (botón). [{'etiqueta', 'campos': {titulo_arte, subtitulo, boton, precio}}]."""
    from crm import equipos_marca as eq
    from crm.funciones_manual_marca import manual_de
    if marca is None:
        return []
    opciones = []
    for fila, campo_precio, grupo in ((p, 'precio', 'Producto') for p in productos_de(marca)[:20]):
        opciones.append(_opcion_catalogo(fila, campo_precio, grupo))
    for fila in servicios_de(marca)[:20]:
        opciones.append(_opcion_catalogo(fila, 'precio_referencial', 'Servicio'))
    voz = eq.marca_equipo_de(marca.perfil, marca)
    slogan = str(manual_de(voz).get('slogan') or '').strip()
    if slogan:
        opciones.append({'etiqueta': f'Slogan: {slogan[:60]}', 'campos': {'subtitulo': slogan[:120]}})
    llamada = str(eq.preferencias_de(voz, 'publicaciones').get('llamada_a_la_accion') or '').strip()
    if llamada:
        opciones.append({'etiqueta': f'Botón: {llamada[:30]}', 'campos': {'boton': llamada[:30]}})
    return opciones


def _opcion_catalogo(fila, campo_precio, grupo):
    precio = getattr(fila, campo_precio, None)
    texto_precio = f'${precio:,.2f}'.replace(',', ' ').replace('.00', '') if precio else ''
    campos = {'titulo_arte': fila.nombre[:60]}
    if texto_precio:
        campos['precio'] = texto_precio[:30]
    return {'etiqueta': f'{grupo}: {fila.nombre[:50]}' + (f' · {texto_precio}' if texto_precio else ''), 'campos': campos}


def filtrar_por_marca(consulta, marca):
    """La consulta (borradores o piezas, con columna `marca`) solo con lo de `marca`; lo que no guardó marca cuenta como
    de la marca por defecto. Sin `marca`, la consulta tal cual."""
    from django.db.models import Q
    if marca is None:
        return consulta
    return consulta.filter(Q(marca=marca) | Q(marca__isnull=True)) if marca.por_defecto else consulta.filter(marca=marca)


def marca_propia_de_cuenta(sesion):
    """La `Marca` de una cuenta conectada: la asignada en «Cuentas de esta marca» si sigue vigente; si no, la marca por
    defecto de su dueño. None si el dueño no tiene perfil."""
    if sesion is None:
        return None
    if getattr(sesion, 'marca_id', None) and sesion.marca.status:
        return sesion.marca
    return marca_por_defecto(marca_de_cliente(sesion.usuario_id))


def marca_de_pieza(pieza, destinos=()):
    """La marca con que sale una pieza: la que guardó al crearse; si no tiene, la de la cuenta de su primer destino."""
    if pieza is not None and getattr(pieza, 'marca_id', None) and pieza.marca.status:
        return pieza.marca
    destinos = list(destinos or [])
    return marca_propia_de_cuenta(destinos[0].sesion) if destinos else None


class usando:
    """`with marcas.usando(marca):` fija la marca para lo que corre dentro (una tarea o una lectura que no pasa por una
    pantalla) y la suelta al salir. Con None no fija nada."""

    def __init__(self, marca):
        self.marca, self.ficha = marca, None

    def __enter__(self):
        self.ficha = fijar(self.marca) if self.marca is not None else None
        return self.marca

    def __exit__(self, *_error):
        soltar(self.ficha)
        return False
