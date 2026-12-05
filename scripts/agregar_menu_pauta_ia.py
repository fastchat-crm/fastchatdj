"""Agrega al menú lateral "Pauta con IA" (lote P2a). Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/agregar_menu_pauta_ia.py                       plan, no escribe
  python scripts/agregar_menu_pauta_ia.py --aplicar             respalda a JSON y aplica en una transacción
  python scripts/agregar_menu_pauta_ia.py --revertir RESPALDO   deja las entradas como estaban

Qué toca, y nada más (las entradas salen de `seguridad.etapas.ENTRADAS_PAUTA_IA`):
- Cliente: /whatsapp/campanas/pauta-ia/ ("Pauta con IA", orden 6, en la sección donde está /whatsapp/campanas/, debajo de
  "Resultados de pauta"). Roles: los que ya tienen /whatsapp/campanas/, menos los de asesores. No da acceso nuevo:
  `secure_module` compara por prefijo y la vista deja fuera a los asesores igual.
- Administrador: /seguridad/pauta-ia/ en la sección Plataforma (subtítulo "Resultados de clientes"), con el rol
  Administrador.
Usa la misma lógica, el mismo respaldo y la misma vuelta atrás que `scripts/agregar_menu_resultados.py` (no borra filas;
idempotente; si falta una sección o un rol, no aplica nada). Despliega el código ANTES de `--aplicar`. Pruebas:
scripts/test_agregar_menu_pauta_ia.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts import agregar_menu_resultados as base  # noqa: E402

DIRECTORIO_RESPALDO = base.DIRECTORIO_RESPALDO
PREFIJO = 'menu_pauta_ia'


def entradas():
    from seguridad.etapas import ENTRADAS_PAUTA_IA
    return ENTRADAS_PAUTA_IA


def preparar_django():
    base.preparar_django()


def main(argumentos=None):
    argumentos = sys.argv[1:] if argumentos is None else list(argumentos)
    preparar_django()
    if '--revertir' in argumentos:
        posicion = argumentos.index('--revertir') + 1
        if posicion >= len(argumentos):
            print('Falta la ruta del respaldo: --revertir RESPALDO')
            return 2
        ruta = argumentos[posicion]
        if base.revertir(ruta):
            print(f'REVERTIDO desde {ruta}.')
        return 0
    destino = base.plan(entradas())
    base.mostrar(destino)
    if '--aplicar' not in argumentos:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    ruta = base.aplicar(destino, DIRECTORIO_RESPALDO, PREFIJO)
    if ruta is None:
        print('\nNada que hacer: las dos entradas ya están en el menú y en los roles. No se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/agregar_menu_pauta_ia.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
