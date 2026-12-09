"""Semilla del menú como era antes del 2026-12-09 («Conexión y guía únicas»), para las pruebas de los scripts de menú ya
aplicados y de las reglas de `seguridad/etapas.py`, que se escribieron sobre ella. `seed_modulos` ya no siembra las
cuentas ni las guías por red: viven bajo `/whatsapp/sesiones/<red>/` y `/whatsapp/centro/<red>/`.
"""
SEMILLA_ANTERIOR = (
    ('/instagram/sesiones/', 'Cuentas · Instagram', 2), ('/facebook/sesiones/', 'Cuentas · Facebook', 2),
    ('/tiktok/sesiones/', 'Cuentas · TikTok', 2), ('/youtube/sesiones/', 'Cuentas · YouTube', 2),
    ('/linkedin/sesiones/', 'Cuentas · LinkedIn', 2), ('/instagram/centro/', 'Guía de Instagram', 4),
    ('/facebook/centro/', 'Guía de Facebook', 5), ('/tiktok/centro/', 'Guía de TikTok', 6),
    ('/crm/centro/', 'Guía del CRM e IA', 7),
)
NOMBRES_ANTERIORES = {'/whatsapp/sesiones/': 'Cuentas · WhatsApp', '/whatsapp/centro/': 'Guía de WhatsApp'}


def secciones_anteriores():
    """`seed_modulos.SECCIONES` con las cuentas y guías por red en su sección y los nombres de antes."""
    from seguridad.etapas import PLANIFICADOR
    from seguridad.management.commands.seed_modulos import SECCIONES
    secciones = []
    for seccion in SECCIONES:
        modulos = [(url, NOMBRES_ANTERIORES.get(url, nombre), orden) for url, nombre, orden in seccion['modulos']]
        if seccion['nombre'] == PLANIFICADOR:
            posicion = next((i for i, (url, _n, _o) in enumerate(modulos) if url == '/whatsapp/sesiones/'), 0) + 1
            modulos[posicion:posicion] = list(SEMILLA_ANTERIOR)
        secciones.append({**seccion, 'modulos': modulos})
    return secciones
