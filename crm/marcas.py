"""Una sola puerta para saber con qué marca trabaja cada cosa (lote 0 de «varias marcas por cliente», estudio en
`staging_diseno/propuestas/estudio_varias_marcas_2026-12-21.md`).

Hoy cada cliente tiene una sola marca, su `PerfilNegocioIA` (OneToOne con el usuario dueño). Todo el código que necesita
la marca la pide aquí y nunca con su propia consulta: cuando lleguen varias marcas, con una por defecto y una por cuenta,
solo cambia este archivo. `crm/test_marcas.py` falla si alguien vuelve a resolverla por su lado.

- `marca_activa(usuario)`: la marca con la que trabaja una persona en las pantallas sin cuenta elegida (Mi marca, Crear
  con IA, Sugerir con IA). Es `equipos_marca.marca_del_usuario`: la suya si es dueño de cuentas o no trabaja en otras;
  si no, la del dueño de la primera cuenta donde trabaja.
- `marca_de_cliente(cliente_id)` y `marca_de_cuenta(sesion)`: la marca de un dueño de cuentas, para lo que ya está atado
  a una cuenta (cierre del reel, clips con IA, lectura de pauta). No crea nada.
"""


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
