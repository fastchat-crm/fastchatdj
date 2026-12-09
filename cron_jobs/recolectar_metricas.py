"""
cron_jobs/recolectar_metricas.py

Colector diario de métricas por red y de pauta (`whatsapp/colector_metricas.py`). Diseño:
staging_diseno/propuestas/reportes_y_pauta.md § 4 y .ai/docs/metricas_diarias.md.

Uso (desde la raíz del proyecto, con el venv):
  python cron_jobs/recolectar_metricas.py --organico               fotos de publicaciones de IG, FB, TikTok, YouTube y LinkedIn
  python cron_jobs/recolectar_metricas.py --pauta                  insights de Meta de los últimos 3 días cerrados y, al
                                                                    final, las alertas de Pauta con IA (sin IA ni Meta)
  python cron_jobs/recolectar_metricas.py --retencion              borra fotos de más de 13 meses y el resto de más de 37
                                                                    (nunca el historial importado ni sus series diarias,
                                                                    salvo lo de YouTube de `youtube/retencion.py`)
  python cron_jobs/recolectar_metricas.py --importadas             cifras y miniatura del historial importado de más de
                                                                    90 días, cada publicación una vez por semana, por tandas
                                                                    (YouTube: todo lo guardado, con título y descripción)
  ... --cuenta ID [--cuenta ID ...]                                 solo esas cuentas (SesionWhatsApp)
  ... --vista-previa                                                no llama a ninguna red ni escribe: dice qué haría

Un candado por tarea en Redis (`colector_metricas.Candado`, `metricas:colector:candado:<tarea>`, TTL de 15 minutos renovado
mientras corre): si otra corrida tiene esa tarea, la salta (salida 3) y sigue con las otras.
Salida: 0 bien; 1 error inesperado; 3 ocupado.

Crontab (NO instalado; lo instala el dueño después de la corrida manual):
  30 4 * * * cd /home/fastchat/fastchatdj && venv/bin/python cron_jobs/recolectar_metricas.py --organico >> /var/log/fastchat_crons.log 2>&1
  45 4 * * * cd /home/fastchat/fastchatdj && venv/bin/python cron_jobs/recolectar_metricas.py --pauta >> /var/log/fastchat_crons.log 2>&1
  30 5 * * * cd /home/fastchat/fastchatdj && venv/bin/python cron_jobs/recolectar_metricas.py --retencion >> /var/log/fastchat_crons.log 2>&1
  15 5 * * * cd /home/fastchat/fastchatdj && venv/bin/python cron_jobs/recolectar_metricas.py --importadas >> /var/log/fastchat_crons.log 2>&1
"""
import argparse
import os
import sys

PROCESO = 'Colector de métricas'


def leer_argumentos(argv=None):
    lector = argparse.ArgumentParser(description='Colector diario de métricas por red y de pauta.')
    lector.add_argument('--organico', action='store_true', help='Fotos de publicaciones de las redes.')
    lector.add_argument('--pauta', action='store_true', help='Insights de Meta de los últimos días cerrados.')
    lector.add_argument('--retencion', action='store_true', help='Borra las métricas viejas.')
    lector.add_argument('--importadas', action='store_true', help='Cifras del historial importado de más de 90 días.')
    lector.add_argument('--cuenta', type=int, action='append', default=[], help='Solo esta cuenta (se puede repetir).')
    lector.add_argument('--vista-previa', action='store_true', help='No llama a las redes ni escribe.')
    argumentos = lector.parse_args(argv)
    if not (argumentos.organico or argumentos.pauta or argumentos.retencion or argumentos.importadas):
        lector.error('Indica --organico, --pauta, --retencion o --importadas.')
    return argumentos


def imprimir(resumen):
    for fila in resumen:
        print(' · '.join(f'{clave}={valor}' for clave, valor in fila.items()))


def revisar_hallazgos(cuentas, hoy, registrar):
    """Pauta con IA (lote P2a): al terminar la pauta, calcula las alertas con reglas fijas (`whatsapp/pauta_monitor.py`).
    Sin IA y sin llamar a Meta. Con su propio try/except: si falla, la colecta ya guardada no se pierde."""
    try:
        from whatsapp import pauta_monitor
        resumen = pauta_monitor.revisar_cuentas(cuentas, hoy)
    except Exception as ex:
        registrar(f'pauta: no se pudieron calcular las alertas de Pauta con IA ({type(ex).__name__})', False)
        return
    errores = [f for f in resumen if f.get('error')]
    registrar(f'pauta: alertas de Pauta con IA en {len(resumen)} cuenta(s) publicitaria(s), '
              f'{sum(f["hallazgos"] for f in resumen)} hallazgo(s), {len(errores)} con error', not errores)


def ejecutar(argumentos, registrar=print):
    """Corre lo pedido y devuelve el código de salida. `registrar(texto, exito)` deja el rastro (logCron en el cron).
    Cada tarea toma su propio candado (`colector_metricas.Candado`): una tarea ocupada no frena a las otras."""
    from whatsapp import colector_metricas as colector
    tareas = [tarea for tarea in ('organico', 'pauta', 'retencion', 'importadas') if getattr(argumentos, tarea, False)]
    salida = 0
    corrida = colector.Corrida(vista_previa=argumentos.vista_previa)
    for tarea in tareas:
        candado = colector.Candado(tarea)
        if not argumentos.vista_previa and not candado.tomar():
            registrar(f'Otra corrida de {tarea} está en curso: esta tarea sale sin hacer nada.', False)
            salida = max(salida, 3)
            continue
        try:
            antes = len(corrida.resumen)
            corrida.candado = None if argumentos.vista_previa else candado
            if tarea == 'organico':
                corrida.organico(argumentos.cuenta or None)
            elif tarea == 'pauta':
                corrida.pauta(argumentos.cuenta or None)
                if not argumentos.vista_previa:
                    revisar_hallazgos(argumentos.cuenta or None, corrida.hoy, registrar)
            elif tarea == 'importadas':
                from whatsapp import historial_publicaciones as historial
                filas = historial.refrescar_importadas(vista_previa=argumentos.vista_previa,
                                                       candado=None if argumentos.vista_previa else candado,
                                                       cuentas=argumentos.cuenta or None)
                imprimir(filas)
                if not argumentos.vista_previa:
                    avisos = [f for f in filas if f.get('estado') != 'completo']
                    registrar(f'importadas: cuentas {len(filas)}, publicaciones leídas '
                              f'{sum(f["leidas"] for f in filas)}, con aviso {len(avisos)}', not avisos)
                continue
            else:
                borradas = colector.retencion(vista_previa=argumentos.vista_previa,
                                              candado=None if argumentos.vista_previa else candado)
                print(('Se borrarían: ' if argumentos.vista_previa else 'Borradas: ') +
                      ', '.join(f'{modelo} {total}' for modelo, total in borradas.items()))
            filas = corrida.resumen[antes:]
            imprimir(filas)
            if not argumentos.vista_previa and tarea != 'retencion':
                avisos = [f for f in filas if f.get('estado') != 'completo']
                registrar(f'{tarea}: cuentas {len(filas)}, con aviso {len(avisos)}, llamadas acumuladas {corrida.usadas}', True)
        except colector.CandadoPerdido:
            registrar(f'{tarea}: se perdió el candado mientras corría; se cortó antes de seguir escribiendo.', False)
            salida = 1
        except Exception as ex:
            registrar(f'{tarea}: error inesperado {type(ex).__name__}', False)
            salida = 1
        finally:
            candado.soltar()
    if argumentos.vista_previa:
        estimadas = sum(int(f.get('llamadas_estimadas') or 0) for f in corrida.resumen)
        print(f'Vista previa: {len(corrida.resumen)} cuenta(s), unas {estimadas} llamadas (tope {corrida.tope}). '
              'No se llamó a ninguna red ni se escribió nada.')
    return salida


def run(argv=None):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()
    from core.funciones import logCron
    argumentos = leer_argumentos(argv)
    return ejecutar(argumentos, registrar=lambda texto, exito: logCron(PROCESO, texto, exito=exito))


if __name__ == '__main__':
    sys.exit(run())
