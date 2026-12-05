"""Carga las 9 fotos del landing (static/img/public/landing/) como fotos configuradas en Configuración → Landing.

Usa el mismo camino que la pantalla (`seguridad.landing_config.subir_imagen`): mismas filas de
ParametroSistema, mismo procesamiento WebP en media/landing/ y los textos alternativos del landing.html
oficial. Marca cada foto con origen «fabrica». No toca huecos que ya tienen una foto, así que se puede
correr varias veces. Documentación: .ai/docs/configuracion_sitio.md.

Uso (desde la raíz del proyecto, con el entorno del servicio cargado):
    python scripts/cargar_fotos_landing.py                       vista previa, no escribe nada
    python scripts/cargar_fotos_landing.py --aplicar             carga las fotos
    python scripts/cargar_fotos_landing.py --revertir            vista previa de lo que se quitaría
    python scripts/cargar_fotos_landing.py --revertir --aplicar  quita solo las fotos de fábrica
"""
import argparse
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')


def main():
    parser = argparse.ArgumentParser(description='Carga o quita las fotos de fábrica del landing.')
    parser.add_argument('--aplicar', action='store_true', help='Guardar los cambios (sin esto solo es vista previa).')
    parser.add_argument('--revertir', action='store_true', help='Quitar las fotos que cargó este script.')
    opciones = parser.parse_args()

    import django
    django.setup()
    from seguridad.landing_config import cargar_fotos_de_fabrica

    resultado = cargar_fotos_de_fabrica(aplicar=opciones.aplicar, revertir=opciones.revertir)
    for hueco, accion, detalle in resultado:
        print('{:<20} {:<7} {}'.format(hueco, accion, detalle))
    cambios = sum(1 for _, accion, _ in resultado if accion in ('cargar', 'quitar'))
    errores = sum(1 for _, accion, _ in resultado if accion == 'error')
    modo = 'aplicado' if opciones.aplicar else 'vista previa, nada guardado (usa --aplicar)'
    print('{} cambio(s), {} error(es): {}.'.format(cambios, errores, modo))
    return 1 if errores else 0


if __name__ == '__main__':
    sys.exit(main())
