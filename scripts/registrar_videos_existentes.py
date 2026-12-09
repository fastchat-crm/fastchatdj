"""Registra en la Bodega de videos los cuatro videos de Meta que ya están en media/videos_meta/<carpeta>/, sin moverlos
ni copiarlos: cada fila apunta a la ruta actual del archivo. Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado, después de migrar seguridad 0012):
  python scripts/registrar_videos_existentes.py              plan, no escribe
  python scripts/registrar_videos_existentes.py --aplicar    crea las filas que falten

Idempotente: un archivo que ya tiene fila en la bodega (activa o dada de baja) no se vuelve a registrar. Título,
permisos, descripción y guion salen de staging_diseno/propuestas/meta_app_review.md y de la tabla de
staging_diseno/videos_meta/README.md; el estado queda en Ensayo. Ver .ai/docs/bodega_videos.md.
"""
import glob
import os
import sys

CARPETA = 'videos_meta'
GUION_WHATSAPP = ('1. Abrir /login/ con la sesión cerrada y entrar con el usuario de prueba.\n'
                  '2. Ir a /whatsapp/sesiones/ → "Agregar conexión" → WhatsApp → "Continuar".\n'
                  '3. Diálogo de Meta (Embedded Signup): iniciar sesión; elegir el portafolio, la cuenta de WhatsApp '
                  'Business y el número; mostrar los permisos y aceptar.\n'
                  '4. Mostrar la tarjeta del número conectado.\n'
                  '5. Desde el teléfono de prueba, escribir al número. En /conversaciones/whatsapp/, mostrar que llega.\n'
                  '6. Responder y pulsar Enviar.\n'
                  '7. Mostrar en el teléfono que la respuesta llegó.')
VIDEOS = (
    {
        'archivo': 'vista_previa_whatsapp_business_messaging.mp4',
        'titulo': 'Vista previa · Mensajes de WhatsApp',
        'permisos': 'whatsapp_business_messaging',
        'descripcion': ('Primera vista previa del video de whatsapp_business_messaging: cómo MensajerIA recibe y '
                        'responde mensajes de WhatsApp desde un número oficial. Sirve para revisar ritmo, encuadre y '
                        'subtítulos antes del video definitivo; no es para enviar.'),
        'donde_se_usa': 'Meta › App Review › whatsapp_business_messaging › Screencast',
        'guion': GUION_WHATSAPP,
    },
    {
        'archivo': 'ensayo_video1_whatsapp_messaging.mp4',
        'titulo': 'Video 1 · Enviar y recibir mensajes de WhatsApp',
        'permisos': 'whatsapp_business_messaging',
        'descripcion': ('Redes conectadas y la ventana de WhatsApp oficial; se activa el número con el interruptor; en '
                        'Conversaciones llega un mensaje entrante y el agente lo responde. Demuestra que MensajerIA '
                        'envía y recibe mensajes con whatsapp_business_messaging.'),
        'donde_se_usa': 'Meta › App Review › whatsapp_business_messaging › Screencast',
        'guion': GUION_WHATSAPP,
    },
    {
        'archivo': 'ensayo_video2_whatsapp_management.mp4',
        'titulo': 'Video 2 · Administrar WhatsApp Business: plantillas',
        'permisos': 'whatsapp_business_management',
        'descripcion': ('Tarjeta del número con los datos leídos de Meta; en Plantillas se crea «welcome» (inglés, '
                        'Utility) y se envía a revisión de Meta. Demuestra whatsapp_business_management (business_'
                        'management sale de paso, pero no se pide).'),
        'donde_se_usa': 'Meta › App Review › whatsapp_business_management › Screencast',
        'guion': ('1. Hacer los pasos 1 a 4 del video 1 (inicio de sesión y conexión del número).\n'
                  '2. Abrir la tarjeta del número y mostrar los datos leídos de Meta.\n'
                  '3. Ir a /whatsapp/plantillas/, crear una plantilla y enviarla a revisión.\n'
                  '4. Mostrarla en estado pendiente o aprobada.'),
    },
    {
        'archivo': 'ensayo_video5_publishing.mp4',
        'titulo': 'Video 5 · Publicar en Facebook e Instagram desde el Planificador',
        'permisos': 'pages_manage_posts, instagram_content_publish',
        'descripcion': ('En el Planificador se crea una pieza con el logo de MensajerIA y el texto «Testing MensajerIA '
                        'publishing — this post will be removed.» para Facebook e Instagram, se guarda y se aprueba; '
                        'a los 4 minutos queda publicada. Demuestra pages_manage_posts e instagram_content_publish.'),
        'donde_se_usa': 'Meta › App Review › pages_manage_posts e instagram_content_publish › Screencast',
        'guion': ('1. Iniciar sesión y conectar la página con el diálogo de Meta.\n'
                  '2. En /publicaciones/planificador/, crear una pieza con texto y foto, con Facebook e Instagram como '
                  'destino, guardarla y aprobarla.\n'
                  '3. Mostrarla publicada en Facebook, en Instagram y en /publicaciones/facebook/.'),
    },
)


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def ruta_relativa(media_root, nombre):
    """videos_meta/<carpeta>/<nombre> del primer archivo que exista, o None."""
    encontrados = sorted(glob.glob(os.path.join(media_root, CARPETA, '*', nombre)))
    return os.path.relpath(encontrados[0], media_root).replace(os.sep, '/') if encontrados else None


def plan(media_root):
    """[(datos, ruta relativa o None, ya registrado)] sin escribir."""
    from seguridad.models import VideoAutorizacion
    resultado = []
    for datos in VIDEOS:
        ruta = ruta_relativa(media_root, datos['archivo'])
        registrado = bool(ruta) and VideoAutorizacion.objects.filter(archivo=ruta).exists()
        resultado.append((datos, ruta, registrado))
    return resultado


def aplicar(media_root):
    """Crea las filas que falten. Devuelve los títulos creados."""
    from django.db import transaction
    from seguridad.bodega_videos import duracion_de
    from seguridad.models import VideoAutorizacion
    creados = []
    with transaction.atomic():
        for datos, ruta, registrado in plan(media_root):
            if ruta is None or registrado:
                continue
            completa = os.path.join(media_root, ruta)
            video = VideoAutorizacion(titulo=datos['titulo'], red='meta', permisos=datos['permisos'],
                                      descripcion=datos['descripcion'], donde_se_usa=datos['donde_se_usa'],
                                      guion=datos['guion'], estado='ensayo', nombre_original=datos['archivo'],
                                      archivo=ruta, peso_bytes=os.path.getsize(completa),
                                      duracion_seg=duracion_de(completa))
            video.save()
            creados.append(datos['titulo'])
    return creados


def mostrar(filas):
    for datos, ruta, registrado in filas:
        if ruta is None:
            print(f'- {datos["archivo"]}: NO ESTÁ en media/{CARPETA}/; se omite.')
        elif registrado:
            print(f'- {datos["archivo"]}: ya está en la bodega ({ruta}); no se toca.')
        else:
            print(f'- {datos["archivo"]}: se registra como "{datos["titulo"]}" ({ruta}), red Meta, '
                  f'permisos {datos["permisos"]}, estado Ensayo.')


def main():
    preparar_django()
    from django.conf import settings
    filas = plan(settings.MEDIA_ROOT)
    mostrar(filas)
    if '--aplicar' not in sys.argv:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return
    creados = aplicar(settings.MEDIA_ROOT)
    print(f'\nAPLICADO. Filas nuevas: {len(creados)}.')


if __name__ == '__main__':
    main()
