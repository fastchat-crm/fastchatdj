"""Relleno de la pauta de Meta de los últimos N días (`whatsapp/colector_metricas.py`). Por defecto solo muestra el
plan con las llamadas estimadas; no llama a ninguna red ni escribe.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/rellenar_metricas.py                          vista previa: cuentas publicitarias, días y llamadas
  python scripts/rellenar_metricas.py --dias 60                otro rango (1 a 90, por defecto 30)
  python scripts/rellenar_metricas.py --cuenta 42              solo la cuenta publicitaria de esa sesión (si es la dueña)
  python scripts/rellenar_metricas.py --aplicar [...]          lee y guarda (update_or_create: repetirlo no duplica)

Solo la pauta se puede rellenar hacia atrás: Instagram, Facebook y TikTok dan totales de hoy (el historial empieza el día
en que corre el colector) y la historia por día de YouTube y LinkedIn llega con sus permisos (lote P1c). Usa el mismo
candado de la pauta que el cron. Salida: 0 bien; 1 error inesperado; 3 ocupado.
"""
import argparse
import os
import sys

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIAS_POR_DEFECTO = 30


def leer_argumentos(argv=None):
    lector = argparse.ArgumentParser(description='Rellena la pauta de Meta de los últimos días.')
    lector.add_argument('--aplicar', action='store_true', help='Lee y guarda (sin esto, solo vista previa).')
    lector.add_argument('--dias', type=int, default=DIAS_POR_DEFECTO, help='Días hacia atrás (1 a 90).')
    lector.add_argument('--cuenta', type=int, action='append', default=[], help='Solo esta sesión (se puede repetir).')
    argumentos = lector.parse_args(argv)
    if not 1 <= argumentos.dias <= 90:
        lector.error('--dias va de 1 a 90.')
    return argumentos


def ejecutar(argumentos):
    from whatsapp import colector_metricas as colector
    candado = colector.Candado('pauta')
    if argumentos.aplicar and not candado.tomar():
        print('Otra corrida de la pauta está en curso: vuelve a intentarlo después.')
        return 3
    try:
        corrida = colector.Corrida(vista_previa=not argumentos.aplicar)
        corrida.candado = candado if argumentos.aplicar else None
        corrida.pauta(argumentos.cuenta or None, dias=argumentos.dias)
        for fila in corrida.resumen:
            print(' · '.join(f'{clave}={valor}' for clave, valor in fila.items()))
        if not argumentos.aplicar:
            estimadas = sum(int(f.get('llamadas_estimadas') or 0) for f in corrida.resumen)
            print(f'Vista previa: {len(corrida.resumen)} cuenta(s) publicitaria(s), {argumentos.dias} días, unas '
                  f'{estimadas} llamadas (tope {corrida.tope}). Para guardar: --aplicar.')
        else:
            print(f'Listo: {corrida.usadas} llamadas.')
        return 0
    except Exception as ex:
        print(f'Error inesperado: {type(ex).__name__}')
        return 1
    finally:
        candado.soltar()


def main(argv=None):
    sys.path.insert(0, PROYECTO)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()
    return ejecutar(leer_argumentos(argv))


if __name__ == '__main__':
    sys.exit(main())
