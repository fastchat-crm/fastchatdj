"""Carga inicial del origen de campaña (`ToqueCampana`) con lo que ya está guardado. Por defecto solo muestra el plan.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado, DESPUÉS de aplicar la migración
whatsapp 0073 y de respaldar la base):
  python scripts/cargar_origen_campana.py                       plan, no escribe
  python scripts/cargar_origen_campana.py --aplicar             respalda a JSON y crea los toques
  python scripts/cargar_origen_campana.py --revertir RESPALDO   da de baja (status=False) los toques que creó

Fuentes, en este orden y con su fecha original:
1. `Contacto.referral_meta` (primer referral de Meta del contacto), con la fecha de alta del contacto.
2. Conversaciones con datos de anuncio (`ad_id`, `ctwa_clid` o `referral_payload_json`), con su fecha de alta.
3. `UsoEnlaceCrecimiento` (primer uso de un enlace de captación por contacto).
4. `ComentarioSocial` que pasó a conversación (la publicación de origen).
5. `ConversacionWhatsApp.campana_origen`, si está (hoy casi nunca: ver funciones_campanas_reporte.py).
Solo contactos activos. `origen_campana.registrar_toque` no repite un toque igual de las 24 horas cercanas, así que
correrlo dos veces no duplica nada. Si el contacto ya tiene un toque con el mismo anuncio (la fuente 1 describe lo
mismo que la 2), la fuente 2 lo salta, sin ventana de tiempo. No toca ninguna tabla existente. Procesa por lotes
(LOTE filas) con commit en cada uno. El respaldo (solo los ids que esta carga creó, no los de los ganchos en vivo)
va a DIRECTORIO_RESPALDO y se reescribe dentro de cada lote: si el proceso muere se puede revertir lo ya confirmado.
Ver .ai/docs/origen_campana.md.
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/origen_campana'
LOTE = 200


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def fuentes():
    """[(nombre, queryset, función que registra un elemento)] sin ejecutar nada."""
    from django.db.models import Q
    from whatsapp import origen_campana as oc
    from whatsapp.models import ComentarioSocial, Contacto, ConversacionWhatsApp, UsoEnlaceCrecimiento
    return [
        ('referral del contacto',
         Contacto.objects.filter(status=True).exclude(referral_meta__isnull=True).select_related('sesion'),
         lambda c: oc.desde_referral(c, None, c.referral_meta, c.sesion, fecha=c.fecha_registro)
         if isinstance(c.referral_meta, dict) and c.referral_meta else None),
        ('anuncio de la conversación',
         ConversacionWhatsApp.objects.filter(contacto__status=True).filter(
             Q(ad_id__isnull=False) | Q(ctwa_clid__isnull=False) | Q(referral_payload_json__isnull=False))
         .select_related('contacto', 'contacto__sesion'),
         lambda v: _registrar_anuncio_de_conversacion(oc, v)),
        ('enlace de captación',
         UsoEnlaceCrecimiento.objects.filter(status=True, contacto__status=True).select_related('enlace', 'enlace__sesion', 'contacto'),
         lambda u: oc.desde_enlace_captacion(u.contacto, u.enlace, fecha=u.fecha_registro)),
        ('comentario que pasó a mensaje',
         ComentarioSocial.objects.filter(status=True, conversacion__isnull=False, conversacion__contacto__status=True)
         .select_related('conversacion', 'conversacion__contacto', 'sesion'),
         lambda m: oc.desde_comentario(m, m.conversacion.contacto, m.conversacion)),
        ('campaña propia',
         ConversacionWhatsApp.objects.filter(contacto__status=True, campana_origen__isnull=False)
         .select_related('contacto', 'contacto__sesion', 'campana_origen'),
         lambda v: oc.desde_campana_propia(v, v.campana_origen, fecha=v.fecha_registro)),
    ]


def plan():
    return [(nombre, consulta.count()) for nombre, consulta, _registrar in fuentes()]


def _escribir(ruta, respaldo):
    temporal = ruta + '.tmp'
    with open(temporal, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def ruta_respaldo(directorio=DIRECTORIO_RESPALDO):
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'origen_campana_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def _registrar_anuncio_de_conversacion(oc, v):
    referral = v.referral_payload_json if isinstance(v.referral_payload_json, dict) and v.referral_payload_json else {
        'ad_id': v.ad_id, 'ctwa_clid': v.ctwa_clid, 'source_url': v.referral_source_url, 'headline': v.referral_headline}
    anuncio = oc.anuncio_de_referral(referral)
    if anuncio:
        from whatsapp.models import ToqueCampana
        if ToqueCampana.objects.filter(status=True, contacto=v.contacto, anuncio_id=anuncio).exists():
            return None
    return oc.desde_referral(v.contacto, v, referral, v.contacto.sesion, fecha=v.fecha_registro)


def aplicar(directorio=DIRECTORIO_RESPALDO, lote=LOTE):
    """Crea los toques por lotes, con commit cada `lote` filas. Devuelve (ruta del respaldo, cuántos creó).

    El respaldo guarda solo los ids que esta carga creó (los que devuelve `registrar_toque` con `creado_ahora`), nunca
    los que crean los ganchos en vivo, y se reescribe dentro de cada lote antes de confirmarlo: si el proceso muere,
    lo ya confirmado queda en el respaldo y se puede revertir.
    """
    from django.db import transaction
    ruta = ruta_respaldo(directorio)
    respaldo = {'fecha': datetime.now().isoformat(timespec='seconds'), 'aplicado': False, 'creados': []}
    _escribir(ruta, respaldo)
    for _nombre, consulta, registrar in fuentes():
        pendientes = list(consulta.order_by('pk').values_list('pk', flat=True))
        for inicio in range(0, len(pendientes), lote):
            ids = pendientes[inicio:inicio + lote]
            with transaction.atomic():
                for elemento in consulta.filter(pk__in=ids).order_by('pk'):
                    toque = registrar(elemento)
                    if toque is not None and getattr(toque, 'creado_ahora', False):
                        respaldo['creados'].append(toque.pk)
                _escribir(ruta, respaldo)
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta, len(respaldo['creados'])


def revertir(ruta):
    """Da de baja (status=False) los toques que creó ese respaldo, aunque la carga no haya terminado."""
    from whatsapp.models import ToqueCampana
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('creados'):
        print('Ese respaldo no tiene toques creados: no hay nada que revertir.')
        return 0
    return ToqueCampana.objects.filter(pk__in=respaldo['creados'], status=True).update(status=False)


USO = 'Uso: python scripts/cargar_origen_campana.py [--aplicar | --revertir RUTA_DEL_RESPALDO]'


def main(argumentos=None):
    argumentos = sys.argv[1:] if argumentos is None else argumentos
    if '--revertir' in argumentos:
        posicion = argumentos.index('--revertir') + 1
        if posicion >= len(argumentos) or argumentos[posicion].startswith('--'):
            print('Falta la ruta del respaldo.\n' + USO)
            return 2
        preparar_django()
        ruta = argumentos[posicion]
        print(f'REVERTIDO desde {ruta}: {revertir(ruta)} toques dados de baja.')
        return 0
    preparar_django()
    for nombre, cantidad in plan():
        print(f'{nombre}: {cantidad} candidatos')
    if '--aplicar' not in argumentos:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    ruta, creados = aplicar()
    print(f'\nAPLICADO: {creados} toques nuevos. Respaldo: {ruta}')
    print('Revertir: python scripts/cargar_origen_campana.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
