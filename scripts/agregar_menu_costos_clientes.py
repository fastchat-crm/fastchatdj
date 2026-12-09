"""Agrega al menú lateral "Costos por cliente". Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/agregar_menu_costos_clientes.py                       plan, no escribe
  python scripts/agregar_menu_costos_clientes.py --aplicar             respalda a JSON y aplica en una transacción
  python scripts/agregar_menu_costos_clientes.py --revertir RESPALDO   deja la entrada como estaba

Qué toca, y nada más: /seguridad/costos-clientes/ ("Costos por cliente", orden 3) en la sección Plataforma, subtítulo
"Resultados de clientes" (`seguridad.etapas.SUBGRUPOS_MENU`), con el rol Administrador. La pantalla además exige
superusuario en el perfil Administrador (`whatsapp/view_costos_clientes.py`). Usa la misma lógica, el mismo respaldo y
la misma vuelta atrás que `scripts/agregar_menu_resultados.py` (no borra filas; idempotente; si falta la sección o el
rol, no aplica nada). Despliega el código ANTES de `--aplicar`.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts import agregar_menu_resultados as base  # noqa: E402

DIRECTORIO_RESPALDO = base.DIRECTORIO_RESPALDO
PREFIJO = 'menu_costos_clientes'
ENTRADAS = (('/seguridad/costos-clientes/', 'Costos por cliente', 3, None),)


def main(argumentos=None):
    argumentos = sys.argv[1:] if argumentos is None else list(argumentos)
    base.preparar_django()
    if '--revertir' in argumentos:
        posicion = argumentos.index('--revertir') + 1
        if posicion >= len(argumentos):
            print('Falta la ruta del respaldo: --revertir RESPALDO')
            return 2
        ruta = argumentos[posicion]
        if base.revertir(ruta):
            print(f'REVERTIDO desde {ruta}.')
        return 0
    destino = base.plan(ENTRADAS)
    base.mostrar(destino)
    if '--aplicar' not in argumentos:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    ruta = base.aplicar(destino, DIRECTORIO_RESPALDO, PREFIJO)
    if ruta is None:
        print('\nNada que hacer: la entrada ya está en el menú y en el rol. No se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_menu_costos_clientes.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
