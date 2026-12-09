"""Carga la tarjeta oficial de precios de Meta (WhatsApp) en "Tarifas Meta". Por defecto solo muestra el plan.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/cargar_tarifas_meta.py                          vista previa, no escribe
  python scripts/cargar_tarifas_meta.py --aplicar                aplica en una transacción
  python scripts/cargar_tarifas_meta.py --archivo RUTA.json      usa otro archivo (por defecto, el más reciente de
                                                                 whatsapp/datos/tarifas_meta_*.json)

Crea una fila por país (ISO-2) y categoría por tarjeta, cierra la anterior cuando cambia el precio y no toca las filas
cargadas a mano salvo que coincidan en país, categoría y fecha de vigencia. Lógica y reglas en
`whatsapp/tarifas_oficiales.py`; ver .ai/docs/plantillas_meta.md § Tarifas oficiales.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts import agregar_menu_resultados as base  # noqa: E402


def main(argumentos=None):
    argumentos = sys.argv[1:] if argumentos is None else list(argumentos)
    base.preparar_django()
    from whatsapp import tarifas_oficiales as oficiales
    ruta = None
    if '--archivo' in argumentos:
        posicion = argumentos.index('--archivo') + 1
        if posicion >= len(argumentos):
            print('Falta la ruta: --archivo RUTA.json')
            return 2
        ruta = argumentos[posicion]
    ruta = ruta or oficiales.archivo_mas_reciente()
    datos = oficiales.leer(ruta) if ruta else None
    if not datos:
        print('No hay archivo de tarifas en whatsapp/datos/.')
        return 2
    print(f"Archivo: {ruta}\nFuente: {datos.get('url')} (descargada el {datos.get('fecha_descarga')})")
    print('Tarjetas: ' + ', '.join(t['vigencia_desde'] for t in datos['tarjetas']))
    plan = oficiales.planificar(datos)
    for linea in oficiales.lineas_vista_previa(plan):
        print('  ' + linea)
    conteo = oficiales.resumen(plan)
    print(f"\nResumen: crear {conteo['crear']}, cerrar {conteo['cerrar']}, sin cambios {conteo['sin_cambios']}, "
          f"manuales afectadas {conteo['manuales']}, oficiales a corregir {conteo['actualizar']}.")
    if '--aplicar' not in argumentos:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    if not any(conteo[c] for c in ('crear', 'cerrar', 'manuales', 'actualizar')):
        print('\nNada que hacer: las tarifas ya están cargadas.')
        return 0
    oficiales.aplicar(plan)
    print('\nAPLICADO.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
