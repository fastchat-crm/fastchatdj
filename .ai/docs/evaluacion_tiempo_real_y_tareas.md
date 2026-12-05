# Tiempo real y tareas en segundo plano: evaluación (2026-11-26)

Pregunta del dueño: «Mira si con Celery o Redis mejora, y evalúa si es necesario aún usar Daphne.» Análisis de solo
lectura hecho el 2026-11-26 entre las 22:30 y las 23:00 en el servidor de producción con `ps`, `systemctl`, `ss`,
`redis-cli` (solo lectura), `journalctl`, el registro de nginx, `sar` y `atop` (historial del 21 al 25-nov) y lectura del
código. No se leyó `settings.py` ni ningún secreto: caché, sesiones y channel layer se deducen del código y de Redis.

## 1. Respuesta corta

1. **Daphne: sigue haciendo falta un servidor ASGI para `/ws/`, y Daphne alcanza.** Usó como mucho 40 s de CPU en todo el
   25-nov y ~360 MB; a las 22:35 y a las 22:59 tenía 0 WebSockets abiertos. Cambiarlo por uvicorn no mejora nada de lo
   medido, y pasar todo el HTTP a ASGI añade riesgo sin ganancia (no hay vistas async ni respuestas en streaming).
2. **Celery: lo que mejora es tener un proceso de tareas permanente, no Celery en sí.** El mayor gasto de CPU del
   servidor son los ~5.950 arranques diarios de los crons de fastchat (≈40.000 s de CPU el 25-nov, ~70 % de toda la CPU
   usada ese día), cada uno cargando Django y torch para casi nada. Además la IA responde dentro del webhook (LLM + pausas
   de "humanización" + whisper) y Node corta a los 8 s. Un solo proceso Huey (o django-q2) sobre el Redis actual resuelve
   las dos cosas con menos piezas que Celery.
3. **Redis está mal aprovechado:** casi todo lo que ocupa (646 MB) es basura de Bull: 88 trabajos fallidos con 368 MB de
   adjuntos en base64 y 46.574 completados de 2025. Está casi todo en swap y sin `maxmemory`. Y la caché de Django no lo
   usa (según el código es LocMem, una por proceso), así que los candados con `cache.add` no funcionan entre workers.

Antes de todo eso hay arreglos baratos (sección 5) que quitan ~17.000 s de CPU al día y ~2 GB de RAM sin servicios nuevos.

## 2. Arquitectura actual, con lo medido

Servidor: 4 vCPU, 16 GB de RAM y swap de 4 GB **lleno** todos los días (sar 21–25-nov: 99,8–100 %, `swappiness` 10). CPU
media diaria 16 % (user 13 %, system 2,8 %, steal 3,5–5,7 %); la carga de hoy (5–6) se debe a sesiones de agentes.
Comparte máquina con ~12 apps (TurnAI, eticket, etruck, infima, biblioteca, tthh, lienzo, backcalendar, chatpdf,
callcenter con Asterisk, contenedores de voz y reranker). PostgreSQL 17: `max_connections` 100, ~40 ocupadas por otras apps.

| Pieza | Configuración | Medido |
|---|---|---|
| nginx (iniciado a mano) | `/` → `fastchatdj.sock`, `/ws/` → `daphne.sock`, `/static/` y `/media/` directos | registro combinado, sin tiempos de respuesta |
| gunicorn | 8 workers gthread × 6 hilos, `--timeout 3600`, `--max-requests 500` | 3,2 GB (cgroup); 411 MB PSS por worker (RSS ~650 MB, 163 MB en bibliotecas de torch/CUDA) |
| Daphne | 1 proceso, `--application-close-timeout 180` | 354–371 MB; ≤40 s de CPU el 25-nov; 0 WebSockets abiertos |
| Node/Baileys | cola Bull `webhook-queue` + outbox SQLite | 89–94 MB; 33 s de CPU el 25-nov |
| Redis 7.0.15 | sin `maxmemory`, `noeviction`, RDB `3600 1 300 100 60 10000`, sin AOF | 646 MB asignados: 29 MB en RAM y ~585 MB en swap; `dump.rdb` de 429 MB |
| Crons | 12 líneas en `crontab -l` (3 cada minuto) + `enviar_mensaje_despedida.timer` (10 min) | ~5.950 arranques/día de 530–600 MB y 5–7,4 s de CPU cada uno |
| Weaviate | Docker | 61 MB en RAM y 414 MB en swap |

Tráfico (`access.log.1`, del 19-nov 10:26 al 26-nov 22:35, compartido con otros sitios): 616–3.208 peticiones en un día
normal; los picos (689 en un minuto, 148 en un segundo) son 404 de un bot. Webhooks: Meta, 146 POST a `/whatsapp/webhook/`
(≈20/día, todos 200); Node, 106 POST a `/whatsapp/webhook_handler/`, 101 de ellos con 404 (una sesión de prueba e2e que ya
no existe; es la misma que deja `[outbox] drain ciclo {fail: 2}` cada 6 min). WebSockets: 10 peticiones a `/ws/` en 7,5
días (5 aceptadas); el journal de la unidad Daphne empieza hoy a las 14:23 y tiene 13 `WSCONNECT`.

CPU del 25-nov por nombre de proceso (atop, día completo): `python` 45.879 s (≈40.100 s de procesos de root ya terminados,
casi todos crons), postgres 2.057, weaviate 1.226, gunicorn de todas las apps 822, redis 374, **daphne 40, node 33**.
El total del día (~55.200 s) cuadra con el 16 % de sar.

## 3. Hallazgos con evidencia

**H1. Los crons son el mayor gasto del servidor.** Cada arranque vuelve a importar Django completo. Muestreando `ps` cada
segundo: 5–7 s de CPU y 530–601 MB de pico por script, ~9–10 s de vida. systemd da para la despedida 7,43 s de CPU de media
en 141 corridas del 25-nov (máximo 9,81 s). En un minuto normal coinciden 3 scripts (suma de RSS ~1,7 GB); a las 22:45
coincidieron 9 (3 de cada minuto, 4 de cada 5 y 2 de cada 15) y la suma llegó a 5.074 MB (cuenta dos veces las bibliotecas
compartidas). Las líneas de fastchat no usan `flock`; las de TurnAI sí (`/etc/cron.d/turnai`).

**H2. Todos los procesos de fastchat cargan torch sin usarlo.** `whatsapp/services.py:11` importa
`whatsapp/transcribe_whatsapp_audio.py`, que hace `import whisper` en la línea 4, y `services.py` lo importan vistas,
consumidores y crons. Torch y las bibliotecas de NVIDIA aparecen en `/proc/<pid>/maps` de gunicorn, de Daphne y de
`ejecutar_secuencias.py`, `reabrir_pospuestas.py` y `reconciliar_comentarios.py`. Medido aparte: `import whisper` cuesta
2,5 s de CPU y 495 MB. Además el modelo se carga una vez **por proceso** (`transcribe_whatsapp_audio.py:47-58`), así que
puede haber hasta 8 copias en gunicorn. En el servidor ya corre un contenedor `stt-whisper` (puerto 9003).
*Corrección del 2026-11-27, medida en una copia:* torch entra también por otro camino: `agents_ai/providers/gemini.py` →
langchain_core → `transformers`, que con `USE_TORCH` en AUTO importa torch. Solo con el import perezoso, `django.setup()`
más `import whatsapp.services` pasa de 6,96 a 6,46 s de CPU y de 622 a 564 MB. Si además el entorno trae `USE_TORCH=0`,
baja a 4,0 s y 170 MB. Por eso el arreglo 1a pone esa variable por defecto en `fastchatdj/__init__.py`.

**H3. La IA responde dentro de la petición del webhook.** `webhook_baileys_view.py:646-660` y `meta_webhook_view.py:352`
llaman en línea a `process_incoming_message`. Ahí ocurren: el LLM (`procesar_mensaje.py:979-1002`, con reintento por API
key en `:1099-1113`), `time.sleep` de lectura y escritura por cada burbuja (`:1016-1046`), la transcripción síncrona
(`:924`) y los nodos de espera de hasta 10 s (`crm/motor_flujo_chatbot.py:1774`). Node espera 8 s
(`fastchatnj/src/services/whatsappService.js:310`, `webhookOutbox.js:43`) y reintenta: 12 veces en Bull y hasta 50 en
el outbox. `fastchatnj/logs/app.log` registra 30 `timeout of 8000ms exceeded`. Node manda los adjuntos en base64 dentro del
webhook (campo `mediaData`, el mayor retenido mide 92 MB), así que cada reintento reenvía el archivo entero.

**H4. Los candados entre procesos no funcionan.** Según `whatsapp/estado_compartido.py:3`, la caché por defecto es
LocMemCache, una por proceso. La deduplicación de mensajes la usa (`procesar_mensaje.py:243`, `meta_webhook_view.py:974`),
y también `whatsapp/funciones_comentarios.py:467,581` y `agents_ai/agente_consultor.py:939`. Dos entregas simultáneas que
caen en workers distintos pasan las dos. La segunda capa, en BD, frena los reenvíos tardíos, no los simultáneos.

**H5. Trabajo largo en hilos sueltos o en la vista, sin reintento.** `core/decoradores.py:61-67` lanza un hilo por llamada
(`sync_contacts` y `transcribe_audio`, `whatsapp/services.py:232,258`). El correo masivo corre en un hilo con pausas de 2 y
30 s (`seguridad/view_mailing.py:280-313`), ~50 min por cada 1.000 correos. El reindexado de agentes corre dentro de la
vista (`crm/view_centro_ia.py:603-664`, `crm/view_rag.py:131`, `crm/view_mientrenamiento.py:230,290,1481`,
`crm/view_agente_wizard.py:83`). Si el worker se recicla (hoy hubo 19 reinicios, con `--graceful-timeout 120`), ese
trabajo se pierde. Los envíos a Meta y TikTok desde la bandeja son una llamada HTTP con timeout mientras el agente espera
(~1 s), y pueden seguir siendo síncronos. No hay llamadas a wkhtmltopdf, y WeasyPrint/xhtml2pdf no se usan desde vistas.
Las importaciones de Excel/CSV (`whatsapp/view_contacto.py`, `autenticacion/view_usuario.py`) corren en la vista.

**H6. Fiabilidad de los crons.** Los reclamos por fila evitan los envíos duplicados (`cron_jobs/ejecutar_campanas.py:196-209`,
`automatizacion/motor.py:387-406`, `enviar_mensajes_programados.py:52-54`, `ejecutar_secuencias.py:124-126`). Quedan tres
problemas. (a) El ritmo de una campaña se cuenta por corrida (`ejecutar_campanas.py:182`): dos corridas solapadas envían el
doble por minuto. (b) Si el proceso muere a mitad de lote, los `EnvioCampana` se quedan en `enviando` para siempre (solo se
devuelven en `:340`, en paradas controladas) y la campaña nunca se completa. (c) El panel solo muestra los fallos
registrados (`seguridad/funciones_inicio.py:374-380`), no avisa si un cron dejó de correr. La despedida (systemd) corre 141
veces al día, todas sin error.

**H7. Daphne está ocioso, pero sus consumidores no escalarían.** En cada evento se lee y compila la plantilla desde disco
(`whatsapp/consumers.py:13-16`) y `ChatConsumer` vuelve a pintar la conversación completa (`:123-132`). Todo el acceso a BD
de los consumidores pasa por **un único hilo** por proceso (`database_sync_to_async`, `asgiref/sync.py:441-444`), y en ese
hilo también se hacen llamadas HTTP a Node (`consumers.py:103-110`). Con uvicorn pasaría lo mismo: viene de Channels, no
de Daphne.

**H8. El hilo local nunca se limpia (`core/custom_middleware.py:63`).** Con las versiones instaladas (Django 4.2.15,
asgiref 3.8.1, Channels 4.2.2), bajo ASGI cada petición HTTP corre en un hilo propio que termina con ella
(`django/core/handlers/asgi.py:159`). Los consumidores usan el hilo único de H7, donde `RequestMiddleware` nunca corre: ahí
`get_current_request()` devuelve `None` y `ModeloBase.save` (`core/custom_models.py:125-133`) guarda sin usuario, no con
el último. El caso del "último usuario" sí se da en gunicorn gthread, porque cada hilo conserva la última petición hasta que
llega la siguiente. Conviene limpiarlo (`try/finally`) antes de tocar los servidores, pero no impide mantener Daphne.

**H9. Otros.** Con gthread, `--timeout 3600` vigila el proceso y no cada petición: un hilo colgado no se corta. Un análisis
AST encontró 101 llamadas `requests.*`, de las que 6 no tienen `timeout` (`core/apis.py:14,27,46`,
`core/funciones_adicionales.py:165,178`, `core/funciones_api.py:7`). gunicorn (journal desde el 20-nov): 0 `WORKER TIMEOUT`,
100 "Sesión no encontrada" (la sesión e2e) y 2 `UpdateError` de sesión, que son inofensivos. Daphne (journal desde el
26-nov 14:23): 0 errores y 19 reinicios limpios, por despliegues.

**H10. Redis.** Hay 46.672 claves. 46.662 son `bull:webhook-queue:<id>`: 46.574 completados entre el 2025-05-20 y el
2025-10-14, y 88 fallidos (4 de ellos, del 2025-11-05, suman 368 MB). Las otras 6 son `fastchatdj:estado:*` (tema y latido
de Node, con TTL). Bull ya borra los completados, pero conserva los fallidos (`removeOnFail: false`,
`whatsappService.js:300`). `dump.rdb` (429 MB) se reescribe ~26 veces al día (1.053 guardados en 40 días). La tasa de
aciertos, 1,4 % (24.151 de 1.721.824), no mide la caché de Django: los fallos vienen de los sondeos de Bull sobre colas
vacías. Hay 11 clientes: 3 de Node (uno bloqueado en `BRPOPLPUSH` y uno suscrito) y 7 workers de gunicorn
(`estado_compartido`); el Daphne de producción no tiene ninguno. 0 expulsiones y 0 rechazos. El channel layer es el Redis
clásico (`EVAL` 87 y `BZPOPMIN` 65 desde el arranque). Las sesiones están en BD (traza en
`django/contrib/sessions/backends/db.py:86-95`). `vm.overcommit_memory` vale 0; Redis recomienda 1 para el `fork` del guardado.

## 4. Respuestas

### 4.1 ¿Sigue haciendo falta Daphne?

Sí: gunicorn gthread no habla WebSocket, así que `/ws/` necesita un servidor ASGI. Comparación:

| Criterio | gunicorn + Daphne (hoy) | uvicorn solo para `/ws/` | uvicorn o Daphne para HTTP y `/ws/` |
|---|---|---|---|
| CPU y RAM medidas | Daphne: ≤40 s/día y ~360 MB | parecido: carga el mismo Django | ahorra los ~360 MB de Daphne; un solo Daphne usaría 1 núcleo |
| Vistas síncronas | nativas, en hilos gthread | sin cambio | todas pasan por `sync_to_async`: un hilo nuevo por petición, sin tope |
| Conexiones a BD | tope de 48 hilos (8 × 6) | sin cambio | sin tope natural; con picos de bots (148/s) harían falta `--limit-concurrency` o pgbouncer |
| Hilo local (H8) | gthread conserva la última petición | sin cambio | una por petición; igual hay que limpiarlo |
| Instalación | nada | instalar uvicorn (no está en el venv); `uvicorn.workers` está obsoleto, se usa `uvicorn-worker` | lo mismo, y volver a probar toda la app bajo ASGI |
| Aislamiento | un fallo en WS no tumba la web | igual | web y WS caen juntos |

Recomendación: **mantener gunicorn + Daphne**. Volver a evaluar uvicorn solo si hay cientos de WebSockets simultáneos, si
Daphne pasa de ~50 % de un núcleo de forma sostenida o si se quiere enviar las respuestas de IA token a token. Antes de eso,
corregir H7.

### 4.2 ¿Mejoraría Celery?

Sí conviene sacar trabajo de las peticiones y dejar de arrancar un proceso por cron, pero para este volumen Celery sobra:

| Opción | Procesos nuevos | Tareas periódicas | Reintentos / solapes | Ver fallos | Encaje |
|---|---|---|---|---|---|
| Celery + Redis | worker (prefork ×N) + beat | con beat | sí / sin candado propio; con `acks_late` o tareas a más de 1 h, Redis las reentrega | Flower (otro proceso) | sobra para ~20 webhooks/día |
| RQ | worker + rq-scheduler | proceso extra | `Retry` / no | panel aparte | bien para encolar, flojo para periódicas |
| **Huey + Redis** | **1 consumidor con hilos** | `@db_periodic_task(crontab)` | `retries` / `lock_task` | registro del servicio | **el mejor: un proceso reemplaza crons y tareas** |
| django-q2 | 1 clúster (centinela + N procesos) | `Schedule` en BD, editable en el admin | sí / sí | resultados y fallos en el admin | alternativa si se quiere manejar desde el admin |
| Redis Streams propio | 1 propio | hecho a mano | hecho a mano | hecho a mano | no: sería reinventar |
| Cron/systemd | 0 | sí | `flock` / no | `CronLogEjecucion`, journal | sirve con `flock` y torch perezoso; no resuelve H3 |

Qué se gana con un proceso permanente:
- Desaparecen los ~5.950 arranques diarios (≈27.000 s de CPU estimados, incluso sin torch) y los picos de memoria de los
  minutos múltiplos de 5 y de 10.
- El webhook guarda, avisa por WebSocket, encola y responde en menos de 1 s: sin cortes a los 8 s ni reintentos de Node.
- El modelo whisper queda en un solo proceso.

Qué cuesta: un servicio más (~150–250 MB estimados si el arranque ya no carga torch), una dependencia, y cuidar el orden de
los mensajes de una misma conversación (un candado por conversación en la tarea).

### 4.3 ¿Se aprovecha bien Redis?

No. Lo que conviene hacer:
1. Limpiar Bull con su API (`queue.clean`): los completados viejos, y los fallidos después de decidir si los 4 adjuntos de
   2025 importan. Cambiar `removeOnFail` a un tope (`{ age, count }`, que Bull 4.16.5 admite). Libera ~400 MB de swap y
   deja el RDB en pocos MB.
2. Después, poner `maxmemory` en 512 MB con `noeviction`: si se llena, falla una escritura en lugar de ocupar la RAM. Con
   colas dentro de Redis no conviene una política que expulse claves.
3. Si Redis pasa a ser cola de tareas, activar AOF `everysec`: con el RDB actual, una caída puede perder hasta 60 min de
   tareas.
4. Usar Redis como caché por defecto (o `estado_compartido.add` en los 5 `cache.add` de H4): eso arregla la deduplicación.
5. Sesiones en Redis: ahorran una consulta por petición, lo que no se nota con ~3.000 peticiones al día. Si se hace, usar
   `cached_db`, no solo caché.
6. Mientras Bull domine los números, la tasa de aciertos no sirve de métrica: medir la caché con un prefijo propio.

## 5. Recomendación, costo y riesgo

| # | Cambio | Costo | Riesgo | Beneficio |
|---|---|---|---|---|
| 1 | `flock -n` en las 12 líneas de fastchat del crontab | 15 min | muy bajo | sin solapes ni campañas a doble ritmo |
| 2 | `import whisper` dentro de `transcribe_audio` y `USE_TORCH=0` por defecto en `fastchatdj/__init__.py` | 30 min + probar un audio | bajo (solo afecta a la transcripción) | −2,9 s de CPU y −450 MB por arranque (medido: 6,96 → 4,0 s y 622 → 170 MB): ≈17.000 s de CPU/día; torch sale de gunicorn y Daphne |
| 3 | Deduplicación y candados en Redis (H4) | 1–2 h | bajo | deduplicación real entre procesos |
| 4 | Limpiar Bull y poner tope a `removeOnFail` | 1 h | bajo (copiar `dump.rdb` antes) | ~400 MB menos en Redis y en swap |
| 5 | Limpiar el hilo local con `try/finally` | 15 min | muy bajo | quita la causa de H8 |
| 6 | gunicorn con 4 workers × 8 hilos (después del 2) | 10 min | bajo-medio | ~1,6 GB de PSS menos hoy; 32 peticiones simultáneas sobran |
| 7 | Tiempos de respuesta en el log de nginx | 15 min | muy bajo | latencias reales por ruta |
| 8 | Proceso Huey: IA del webhook, correo masivo, reindexado | 2–3 días | medio | webhook en < 1 s; reintentos con registro |
| 9 | Crons → tareas periódicas, una a una | 2–3 días | medio | ≈27.000 s de CPU/día menos y sin picos de memoria |
| 10 | Cambiar Daphne | — | — | no recomendado ahora |

## 6. Plan por fases

Las fases son independientes y cada una se revierte por separado. Medir antes y después con lo mismo:
`journalctl -u enviar_mensaje_despedida | grep Consumed` (CPU exacta por corrida), `sar -u` y `sar -S` del día,
`systemctl status` de los servicios y `redis-cli INFO memory`.

**Fase 0 — Medir y limpiar (sin código).**
- nginx: `log_format` con `$request_time $upstream_response_time` y un `access_log` propio en el bloque de fastchat.
  Verificar: `nginx -t && nginx -s reload` (nginx corre fuera de systemd) y que el archivo nuevo traiga los tiempos.
  Revertir: quitar las dos líneas y recargar.
- Crontab: anteponer `flock -n /run/lock/fastchat-<script>.lock` a cada línea de fastchat, como hace TurnAI. Verificar: en el
  minuto :x0 no hay dos procesos del mismo script. Revertir: cargar la copia del crontab guardada antes.
- Redis: copiar `dump.rdb`, limpiar con Bull y poner tope a `removeOnFail` en Node. Verificar: `DBSIZE` en cientos y
  `used_memory` por debajo de 50 MB. Revertir: restaurar `dump.rdb` (requiere reiniciar Redis) y el valor anterior en Node.

**Fase 1 — Arreglos pequeños de código.**
- Import perezoso de whisper. Verificar: `grep -c torch /proc/<pid>/maps` da 0 en un cron y en un worker; el `Consumed` de
  la despedida baja de ~7,4 s a ~5 s; un audio de prueba se transcribe. Revertir: volver a poner la línea 4.
- `estado_compartido.add` (o caché en Redis) en los casos de H4 y `try/finally` en `RequestMiddleware`, con pruebas
  unitarias. Revertir: deshacer el cambio.
- gunicorn a 4 × 8. Verificar: memoria del servicio, 5xx y 499 en el log nuevo, y que Node no registre
  `timeout of 8000ms`. Revertir: volver a 8 × 6 en la unidad, `daemon-reload` y reiniciar.

**Fase 2 — Proceso de tareas (Huey sobre el Redis actual).**
- Servicio `fastchat-tareas` con `Restart=always` y `MemoryMax`, y AOF `everysec` en Redis.
- Primera tarea: la parte pesada de `process_incoming_message` (IA, burbujas, transcripción), detrás de un interruptor. El
  webhook guarda, avisa y encola. Un candado por conversación conserva el orden de los mensajes.
- Después, una a una, las tareas de cada minuto pasan a ser periódicas con `lock_task`; al activar cada una se comenta su
  línea del crontab. Luego el correo masivo y el reindexado, con el avance visible.
- Verificar: Node sin `timeout of 8000ms` ni reintentos; la cola de Huey cerca de 0; `CronLogEjecucion` sigue registrando;
  la CPU media de `sar` baja claramente. Revertir: apagar el interruptor, descomentar el crontab y detener el servicio.

**Fase 3 — Solo si crece el uso de WebSockets.** Corregir H7: pintar solo el mensaje nuevo, cachear la plantilla y sacar las
consultas del hilo único. Si aun así hace falta, uvicorn para `/ws/` en el mismo `daphne.sock`; para revertir basta con
volver a la unidad anterior.

## 7. Por confirmar

- `CACHES`, `CHANNEL_LAYERS`, `SESSION_ENGINE`, `CONN_MAX_AGE` y el orden de `MIDDLEWARE` (no se leyó `settings.py`). Lo
  deducido: caché por defecto LocMem (docstring de `estado_compartido.py`), channel layer en Redis clásico (por los comandos
  que se ven en Redis), sesiones en BD (por la traza) y `CONN_MAX_AGE` 0 (fastchat no tiene conexiones ociosas en PostgreSQL).
- La latencia real por ruta: el log de nginx no guarda tiempos (se resuelve en la fase 0).
- Si hay que conservar los 4 trabajos fallidos de 2025-11-05, que llevan adjuntos, antes de borrarlos.
- Qué vista responde los 146 POST de Meta a `/whatsapp/webhook/`: esa ruta no aparece en `whatsapp/urls.py`, donde la
  documentada es `/whatsapp/meta_webhook/` (2 POST). Comprobar que esos eventos se procesan.
- Si alguna sesión por QR recibe mensajes: en 7,5 días todos los webhooks de Node fueron para la sesión e2e inexistente.
- A quién pertenece el contenedor `stt-whisper` y si fastchat podría usarlo.
- Las líneas de `logs/app.log` no llevan fecha, así que no se sabe cuándo fueron los 30 cortes a los 8 s. Están al final del
  archivo, antes del paso al journal el 20-nov.
- Hoy había 3–4 Daphne de prueba de otras sesiones (puertos 8444–8448, ~0,6–0,7 GB cada uno). El del 8445 corre con el
  código de producción y está conectado al mismo Redis: confirmar que `previa_settings` usa otro prefijo de channel layer.
