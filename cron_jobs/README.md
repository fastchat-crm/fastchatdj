# cron_jobs — tareas programadas

Todos los crons del sistema viven en esta carpeta y este es su **único** documento.

## ¿Por qué existen?

Django solo reacciona a peticiones HTTP: cuando alguien entra a una página o llega un
webhook. **Nadie ejecuta código "a las 3 de la tarde" por sí solo.** Todo lo que el
sistema promete hacer *más tarde* (enviar una campaña programada, el paso 2 de una
secuencia, un recordatorio de cita 24h antes, cerrar chats muertos) queda guardado en
la base de datos como "pendiente"… y estos scripts son el motor que revisa el reloj y
lo ejecuta. **Sin conectarlos, esas funciones se ven en pantalla pero nunca envían nada.**

## Resumen: para qué es cada uno

| Script | En una frase | Si NO lo conectas | Frecuencia |
|---|---|---|---|
| `ejecutar_campanas.py` | Envía las campañas masivas que creas en `/whatsapp/campanas/` | Las campañas quedan en "programada" para siempre | Cada 1 min |
| `enviar_mensajes_programados.py` | Envía los mensajes individuales agendados a fecha/hora desde la ficha del contacto | Los mensajes agendados nunca salen | Cada 1 min |
| `ejecutar_secuencias.py` | Envía los pasos de las secuencias drip de `/whatsapp/secuencias/` cuando vence su espera | Los inscritos nunca reciben la serie de mensajes | Cada 5 min |
| `procesar_automatizaciones.py` | Hace avanzar las automatizaciones de `/automatizacion/`: ejecuta las acciones pendientes y retoma las que estaban en un paso `esperar` | Las automatizaciones con espera **nunca terminan**: quedan dormidas para siempre | Cada 1 min |
| `enviar_recordatorios_turnos.py` | Recuerda las citas de agenda N horas antes (con confirmar/cancelar por respuesta) | Clientes sin recordatorio → más ausencias | Cada 15 min |
| `enviar_mensaje_reconexion.py` | Da un empujón al cliente que dejó de responder antes de que venza la ventana 24h | Leads tibios mueren; recuperarlos costará plantilla paga | Cada 15 min |
| `enviar_mensaje_despedida.py` | Cierra ordenadamente conversaciones expiradas o muertas (dispara resumen + sentimiento) | Bandejas infladas de zombies y sin resúmenes IA | Cada 10 min |
| `reabrir_pospuestas.py` | Devuelve a la bandeja las conversaciones pospuestas (snooze) cuando llega su hora | Lo pospuesto nunca reaparece; el cliente queda esperando | Cada 5 min |
| `reconciliar_comentarios.py` | Respaldo del webhook de Instagram/Facebook: responde y manda el DM de las reglas a los comentarios de las últimas 24h de los que Meta no avisó | Una parte de los comentarios (colapsados, cuentas nuevas, filtrados) nunca recibe respuesta ni DM | Cada 10 min |
| `enviar_seguimientos_comentarios.py` | Manda el mensaje de seguimiento de las reglas de comentarios a quien tocó el botón y no volvió a escribir | El seguimiento configurado en la regla nunca sale | Cada 5 min |
| `reconectar_sesiones.py` | Levanta sesiones Baileys caídas sin intervención manual | Una caída de red deja el número mudo hasta que alguien lo note | Cada 5 min |
| `reanudar_flujos.py` | Envía el siguiente mensaje del chatbot cuando vence una espera ("Esperar N segundos antes del siguiente mensaje") | El flujo se queda parado en la espera hasta que el cliente vuelva a escribir | Servicio en bucle de 1 s + respaldo cada 1 min |
| `resumir_pendientes.py` | Reintenta el resumen + sentimiento de las conversaciones cerradas que quedaron sin él. Primer eslabón de la cadena de aprendizaje | Sin resumen no hay sentimiento, sin sentimiento `aprender_conversaciones` descarta la conversación y `aprender_weaviate` no tiene qué indexar: el agente nunca aprende de lo que ya conversó | 1 vez/día 3:00am |
| `aprender_weaviate.py` | Indexa en el RAG de Weaviate los resúmenes de las conversaciones cerradas, para que el agente recupere casos reales y no solo lo que se cargó a mano | El conocimiento del agente se congela el día que lo entrenaron | 1 vez/día 3:30am |
| `aprender_conversaciones.py` | Minería nocturna: genera FAQs desde chats exitosos + resumen por contacto (gasta tokens LLM) | El bot no aprende solo; todo es curación manual | 1 vez/día 3am |
| `publicar_programadas.py` | Publica en Facebook e Instagram las piezas aprobadas del Planificador (`/publicaciones/planificador/`) cuando llega su hora y borra las imágenes publicadas hace más de 30 días | Las piezas aprobadas quedan en "programada" y vencen sin salir | Cada minuto (desde el 2026-12-04) |
| `armar_reels.py` | Arma de a uno, en todo el servidor, los videos de los reels que el cliente puso en cola en el Planificador, y borra los MP4 vencidos (30 días después de publicados, 24 horas después de descartados) | Los reels quedan "en cola" y nunca tienen video | Cada 1 min |
| `sondear_generaciones_ia.py` | Termina los videos con IA de «Generar con IA» aunque la persona haya recargado o se haya ido: los descarga, registra el consumo una vez, los deja en su borrador y avisa con la campana y un push | Si la persona se va, el video se genera (y se cobra al volver) pero no llega al borrador ni hay aviso; después de 2 h se pierde | Cada 1 min |
| `recolectar_metricas.py` | Guarda cada noche las métricas de las publicaciones (IG, FB, TikTok, YouTube, LinkedIn) y el gasto de la pauta de Meta para "Resultados por red" y "Resultados de pauta"; borra lo vencido | Las pantallas de resultados no tienen historial: lo de un día no se puede recuperar después (las redes solo dan totales de hoy) | Diario 04:30, 04:45, 05:15 y 05:30 |
| `importar_historial.py` | Trae en segundo plano el historial de publicaciones de una cuenta al conectarla o con "Traer historial", por tandas y reanudable | Las importaciones quedan "en cola" y el historial no se guarda | Cada 1 min |
| `actualizar_tarifas_meta.py` | Baja la tarjeta oficial de precios de Meta y actualiza «Tarifas Meta» (lo mismo que el botón «Actualizar desde Meta») | Las tarifas solo cambian cuando alguien pulsa el botón; el costo estimado de las plantillas usa la tarjeta vieja | Diario 06:10 |
| `renovar_tokens_instagram.py` | Renueva el token de 60 días de las cuentas de Instagram conectadas con «Conectar con Instagram» (Instagram Login) cuando vencen en 15 días o menos | El token vence a los 60 días: la cuenta deja de mandar, leer y publicar hasta volver a conectarla | 1 vez/día 04:20 |
| `enviar_correo_prueba.py` | Diagnóstico manual del SMTP | — (no se programa) | Manual |

Regla de dedo: **los 3 primeros son el marketing**, los 5 siguientes son **la higiene
de la operación**, y `aprender_conversaciones` es **la mejora continua**. Si solo vas a
conectar unos pocos: `ejecutar_campanas`, `enviar_mensajes_programados` y
`enviar_mensaje_despedida` son el mínimo para que lo visible en la UI funcione.

## Qué está programado de verdad

La pantalla **Documentación › Tareas programadas (cron)** (`/seguridad/documentacion/?pagina=cron`, solo superusuario)
lee en vivo el crontab del usuario que corre la app y las unidades de systemd que ejecutan un script de esta carpeta, y
muestra por script el horario en palabras, la frase de la tabla de arriba, el candado `flock`, el log y sus últimos
avisos en `/var/log/fastchat_crons.log`; también los scripts sin programar y las líneas cuyo script ya no existe. La
frase de cada script sale de la tabla «Resumen»: al agregar un cron, sumarle su fila con el nombre entre comillas
invertidas. Las marcas «no instalado» de las secciones de abajo cuentan cómo se entregó cada script; al 2026-12-10 el
crontab de root ya tenía `recolectar_metricas.py` (las cuatro tareas), `importar_historial.py`,
`actualizar_tarifas_meta.py`, `publicar_programadas.py` (cada minuto) y `armar_reels.py`.

## Cómo conectarlos

Cada script se ejecuta como `python cron_jobs/<script>.py` — bootstrapean Django solos,
no necesitan el servidor corriendo, solo el virtualenv y la BD accesibles.

**Linux (crontab):**

```
* * * * *    cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/ejecutar_campanas.py
* * * * *    cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/enviar_mensajes_programados.py
* * * * *    cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/procesar_automatizaciones.py
*/5 * * * *  cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/ejecutar_secuencias.py
*/5 * * * *  cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/reabrir_pospuestas.py
*/5 * * * *  cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/reconectar_sesiones.py
*/5 * * * *  cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/enviar_seguimientos_comentarios.py
*/10 * * * * cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/enviar_mensaje_despedida.py
*/10 * * * * cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/reconciliar_comentarios.py
*/15 * * * * cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/enviar_recordatorios_turnos.py
*/15 * * * * cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/enviar_mensaje_reconexion.py
0 3 * * *    cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/aprender_conversaciones.py
0  3 * * *   cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/resumir_pendientes.py
30 3 * * *   cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/aprender_weaviate.py
```

### Estado real en el servidor de producción (2026-07-28)

Auditoría del servidor: de los 9 crons de esta carpeta **solo 2 estaban
conectados**, y con la cadencia cambiada. `ejecutar_campanas.py` no estaba
programado en ningún lado — una campaña creada se habría quedado en `enviando`
para siempre. Se instalaron los 7 faltantes ese día, con el backlog en cero
(0 campañas, 0 programados pendientes, 0 secuencias, 0 turnos por recordar), que
era el momento de menor riesgo para encenderlos sin ráfaga de envíos.

Cómo quedó:

- **crontab de root** — los 8 scripts de la tabla de arriba con sus frecuencias
  documentadas, cada uno con `cd /home/fastchat/fastchatdj` y redirigiendo a
  `/var/log/fastchat_crons.log` (rotación semanal × 4 en
  `/etc/logrotate.d/fastchat_crons`; sin eso el log del cron de 1 minuto crece
  sin techo).
- **`enviar_mensaje_despedida.py` NO va en el crontab**: corre por systemd
  (`enviar_mensaje_despedida.timer` → `.service`, unidades versionadas en la raíz
  del repo). Estaba en `OnUnitActiveSec=30s` — 20× más seguido de lo necesario —
  y se bajó a `10min`, la frecuencia documentada.
- `enviar_mensajes_programados.py` corría cada 10 min vía
  `/home/crons/mensajes_programados.sh`; pasó a cada 1 min como dice la tabla
  (con 10 min perdía la precisión de minuto de la hora agendada). El `.sh` quedó
  fuera del crontab, reemplazado por la línea directa.

**Ojo al encender `aprender_conversaciones.py` por primera vez:** procesa un
batch de `limite=200` conversaciones por corrida y consume tokens de IA. Al
instalarlo había **942 conversaciones finalizadas sin procesar**, así que las
primeras ~5 noches trabajan el backlog acumulado. Genera `FaqAgente` en estado
`pendiente` (revisión humana), no publica nada solo.

**Windows (Task Scheduler):** una tarea básica por script — Acción: iniciar programa
`C:\ruta\venv\Scripts\python.exe`, Argumentos: `cron_jobs\<script>.py`, Iniciar en:
`C:\DESARROLLO_PROYECTOS\fastchat\fastchatdj`, con el disparador repitiendo cada N
minutos según la tabla.

Todos son **seguros de correr en paralelo y de correr tarde**: usan claims atómicos
anti-doble-envío y semántica catch-up (lo pendiente sale al reanudar, no se pierde).
Toda ejecución se registra vía `logCron`.

Reglas comunes: todos respetan `sesion.activo`, y los envíos salientes respetan
`Contacto.opt_out` / `whatsapp_invalido` (salvo lo transaccional, ver recordatorios
de turnos).

---

## ejecutar_campanas.py

**Objetivo:** despachar las campañas masivas (texto o plantilla Meta) sin gatillar
rate limits ni reventar el tier del número.

**Qué hace en cada tick:**
1. Arranca campañas `programada` cuya fecha llegó → materializa un `EnvioCampana` por contacto de la audiencia (filtrada por canal + etiquetas, excluyendo `opt_out` y `whatsapp_invalido`).
2. Para cada campaña `enviando`: respeta la ventana horaria, calcula el tope diario de la sesión (`Campana.limite_diario`; 0 = automático por `messaging_limit_tier` de Meta) y envía hasta `throttle_por_minuto` mensajes.
3. Errores síncronos con código 131030/131050 marcan al contacto inválido / opt-out.
4. Cada envío de **plantilla** exitoso registra su consumo llamando a `registrar_envio_plantilla_masiva(...)` (`funcionesWhatsappConversacion.py`) → fila en `EnvioPlantillaMeta` con `origen='campana'` y costo congelado según la tarifa vigente del país del destinatario. Así el gasto de campañas suma en `/whatsapp/tarifas/`. Los envíos de solo texto (Baileys) no generan costo Meta y no se registran.
5. Sin pendientes → campaña `completada`.

**Anti-ban en sesiones QR (Baileys)** — helpers en `whatsapp/alertas_sesion.py`:
- **Reglas de fastchat al arrancar** (`validar_campana_baileys`, también al programar/enviar desde la vista): el texto debe incluir `{nombre}`, el número debe llevar ≥7 días vinculado (`diasVinculada` de `GET /antiban/<id>`), solo entran contactos que ya nos escribieron (`solo_contactos_que_escribieron`, mensaje entrante con `remitente` = el contacto) y la audiencia debe ser ≤ `contactosFriosRestantes`. Si no cumple, la campaña vuelve a `borrador` con el motivo en `error_detalle` (se ve en el listado). Si Node no responde, queda `programada` y se reintenta el siguiente tick.
- **Código del rechazo de Node** (`res['codigo']`): temporales (`cuota_diaria`, `cuota_contactos_frios`, `tope_por_contacto`, `texto_repetido`, `lista_sucia`, `rate_limit`, `restringido`) → el envío vuelve a `pendiente`, los reservados sin intentar también, y la campaña pasa a `pausada` con el motivo visible y se **reanuda sola** al día siguiente (00:05 hora de Ecuador; marca `campana_reanudar_<id>` en caché, paso 0 de cada tick). `numero_inexistente` → envío `fallido` + `marcar_numero_invalido` (mismo mecanismo que el 131030 de Meta). `baneado` → pausa sin reanudación. `cola_llena` (cola de Node llena) → el envío vuelve a `pendiente` sin contar el intento, se corta la ronda y la campaña sigue `enviando`. `envio_incierto` (timeout de 30 s en Node, o `ReadTimeout` de Django al enviar) → el mensaje pudo haber salido: el envío queda `saltado` con "Entrega no confirmada" en `error` y **nunca** vuelve a `pendiente` (sin reenvío automático).
- **Pausa de la sesión** (`wa_envios_pausados_<sesion_id>`: cuota del día, restricción, baneo, conflicto 440, QR): la campaña se pausa sin tocar Node. Sesión sin conexión (caída en curso o `desconectado`/`error`), o error sin `codigo` con la sesión caída → el envío vuelve a `pendiente` sin contar el intento y la campaña queda `pausada` con el motivo; se reanuda sola cuando la sesión vuelve a `conectado`.
- `tope_por_contacto` salta solo ese envío (`saltado` con el motivo) sin pausar; `texto_repetido`/`lista_sucia` saltan el envío tras 3 rechazos (`MAX_RECHAZOS_ENVIO`) para no ciclar a diario.
- Pausar/reanudar a mano desde la vista borra la reanudación automática.

**Frecuencia:** cada 1 minuto (`* * * * *`) — el throttle por minuto depende de esta cadencia.

**Si no corre:** las campañas quedan en `programada`/`enviando` sin avanzar; no se pierde nada, retoma al volver.

## ejecutar_secuencias.py

**Objetivo:** despachar los pasos vencidos de las secuencias drip (`SecuenciaWhatsApp`
/ `PasoSecuencia` / `InscripcionSecuencia`, UI en `/whatsapp/secuencias/`).

**Qué hace:** toma inscripciones `activa` con `proximo_envio <= ahora` e
`intentos < 3` (excluye opt-out, números inválidos y sesiones inactivas), envía el
paso pendiente y agenda el siguiente (`proximo_envio = ahora + espera_horas` del
próximo paso). Sin más pasos → `completada`.

**Anti doble envío:** claim atómico del avance de paso
(`UPDATE ... WHERE estado='activa' AND paso_actual=<n>`); en fallo revierte el
avance e incrementa `intentos` (al tercer fallo → estado `error`).

**Meta:** ventana 24h manejada con backoff de 6 h vía cache
(`seq_meta_bloqueado_<id>`) sin consumir `intentos`.

**Baileys (anti-ban):** con la sesión pausada (`alertas_sesion.envios_pausados`)
el paso se pospone hasta el fin de la pausa sin llamar a Node ni consumir
`intentos`. Si Node rechaza con un código temporal (`cuota_diaria`,
`rate_limit`, `restringido`, …) el paso se reprograma (15 min para
`rate_limit`, día siguiente para el resto) sin penalizar; `cuota_diaria`,
`restringido` y `baneado` pausan además toda la sesión. `numero_inexistente`
marca el contacto inválido y cierra la inscripción en `error`. Con la sesión
sin conexión (o un error sin `codigo` con la sesión caída) el paso espera 15 min
sin penalizar y sigue solo al reconectar. `cola_llena` se
reintenta en la corrida siguiente sin penalizar; `envio_incierto` (o timeout de
Django) da el paso por enviado para no duplicarlo y lo deja en el log como
"Entrega no confirmada".

**Salida al responder:** no la maneja el cron — cuando el contacto escribe,
`procesar_mensaje.py` cancela sus inscripciones con `salir_al_responder=True`
(`whatsapp/funciones_secuencias.py::cancelar_por_respuesta`). La inscripción
automática por etiqueta disparadora vive en el signal m2m de
`Contacto.etiquetas` (`whatsapp/signals.py`).

**Frecuencia:** cada 5 minutos (`*/5 * * * *`) — las esperas son en horas, no
necesita precisión de minuto.

**Si no corre:** los pasos se acumulan y salen al reanudar (la condición es
`proximo_envio <= ahora`, no una ventana).

## enviar_mensajes_programados.py

**Objetivo:** enviar los `MensajeWhatsAppProgramado` (mensajes individuales agendados
a fecha/hora: seguimientos, recordatorios manuales).

**Qué hace:** toma los pendientes vencidos (`enviado=False`, `intentos < 3`, fecha/hora ≤ ahora)
de sesiones Baileys activas, excluyendo contactos con `opt_out` o `whatsapp_invalido`;
envía texto (con simulación de escritura) y el archivo adjunto si existe.

**Anti doble envío:** antes de enviar hace un claim atómico
(`UPDATE ... WHERE enviado=False` → `enviado=True`); si otro proceso concurrente ya lo
tomó, el update devuelve 0 filas y se salta. Si el envío falla, revierte el flag e
incrementa `intentos`; al tercer fallo el mensaje deja de reintentarse (queda visible
con `enviado=False` e `intentos=3` para revisión manual). Si el texto salió pero el
adjunto falló, se mantiene `enviado=True` (no se duplica el texto) y el adjunto perdido
queda en el log.

**Meta:** soportado. Se pasa la conversación para que aplique la ventana de 24 h — si
está vencida, el envío queda en espera (reintento cada 6 h o cuando el cliente vuelva
a escribir) sin consumir `intentos` hasta el próximo intento real; la alternativa
inmediata es enviar una plantilla aprobada desde el chat.

**Frecuencia:** cada 1 minuto (`* * * * *`) para respetar la hora agendada con precisión de minuto.

**Si no corre:** los mensajes se acumulan y salen todos juntos al reanudar (el filtro incluye fechas pasadas).

## enviar_mensaje_reconexion.py

**Objetivo:** recuperar conversaciones que se enfriaron — si el cliente dejó de
responder, darle un empujón ANTES de que venza la ventana de 24 h (después ya solo se
puede con plantilla pagada).

**Condiciones para enviar (todas):**
1. Conversación abierta, no finalizada, `reconexion_enviada=False`.
2. Sesión activa con `reconexion_activa=True` y `mensaje_reconexion` configurado.
3. El último mensaje es NUESTRO (saliente) y lleva **más de 1 hora** sin respuesta.
4. El último mensaje DEL CLIENTE fue hace **menos de 24 horas** (ventana viva).
5. El contacto no está en baja (`opt_out=False`) ni marcado inválido.

Envía un solo nudge por silencio: marca `reconexion_enviada=True` y no repite hasta
que el cliente vuelva a escribir (el webhook resetea el flag).

**Frecuencia:** cada 15 minutos (`*/15 * * * *`) — con cadencia horaria el umbral de "1 hora" puede estirarse hasta 2 h reales.

**Si no corre:** conversaciones tibias mueren sin reintento y recuperar al cliente pasa a costar una plantilla.

## enviar_mensaje_despedida.py

**Objetivo:** cerrar ordenadamente las conversaciones, en dos modos (2026-07-13):

1. **Expiración clásica** (sesiones con `min_sesion > 0`): `fecha_hora_expira`
   vencida → cierra CON despedida y respetando asignación humana, como siempre.
2. **Cierre higiénico** (sesiones con `min_sesion = 0` → `fecha_hora_expira=None`,
   el modo "solo cierra el asesor"): conversaciones con más de
   `Configuracion.dias_cierre_higienico` días sin mensajes (default 3; 0 = nunca)
   → cierra SIN despedida, incluso si están asignadas (3 días muertas), para que
   corran resumen + sentimiento + reglas de fin y el inbox no acumule zombies.
   `bloquear_cierre=True` sigue exceptuando.
3. **Cliente agradeció** (2026-12-07, solo cuentas con `cerrar_al_agradecer`
   encendido en el modal de editar la cuenta; apagado por defecto): el último
   mensaje del cliente solo agradece o se despide, no hay pregunta sin responder,
   oportunidad abierta, cita por confirmar ni mensaje nuestro sin entregar, y
   pasaron `horas_cierre_agradecimiento` (2 por defecto) sin mensajes nuevos →
   cierra con la despedida de siempre (sin ella si la cuenta está en pausa) y deja
   la nota interna "Cerrada automáticamente: el cliente agradeció". Respeta
   `bloquear_cierre` y "Mantener abierta", y cierra con la conversación bloqueada
   tras comprobar que no llegó ningún mensaje desde la evaluación (transacción
   corta; el resumen y la despedida van fuera del bloqueo y un reintento no
   reenvía la despedida). No toca conversaciones con asesor ni con un flujo
   esperando respuesta; hasta 50 cierres por corrida; no llama a la IA.
4. **Clasificación con IA** (último paso, después de todo lo anterior): solo en
   las cuentas con el ajuste encendido, clasifica los agradecimientos dudosos
   (único lugar donde corre esa IA): 15 s por llamada impuestos desde el código,
   corte al primer error de cada clave, 60 s y 100 llamadas por corrida; un fallo
   se reintenta a las 2 horas. Los pasos 3 y 4 van en try. Lógica en
   `whatsapp/cierre_agradecimiento.py::cerrar_agradecidas` (ver
   `.ai/docs/conversaciones.md` § Cierre cuando el cliente agradece).

**Qué hace:** delega el cierre en `ConversacionWhatsApp.cerrar()` (despedida opcional +
resumen + sentimiento + acciones de fin de conversación). Al cerrar, el resumen también
se indexa en la memoria RAG del agente.

**Frecuencia:** cada 10 minutos (`*/10 * * * *`).

**Si no corre:** las conversaciones quedan abiertas indefinidamente — los asesores ven
bandejas infladas y los resúmenes/aprendizaje no se generan.

## reabrir_pospuestas.py

**Objetivo:** devolver a la bandeja "abierta" las conversaciones que un asesor pospuso
(snooze) cuando llega su hora.

**Qué hace:** busca conversaciones con `snooze_hasta <= ahora`, limpia el snooze y las
marca `estado_atencion='abierta'`.

**Frecuencia:** cada 5 minutos (`*/5 * * * *`).

**Si no corre:** las conversaciones pospuestas nunca reaparecen y el cliente queda esperando respuesta.

## reconciliar_comentarios.py

**Objetivo:** red de seguridad del webhook de comentarios. Meta no avisa de todos los
comentarios (los colapsados en "ver más", los de cuentas nuevas o sin seguidores, los
filtrados) y esos nunca recibían la respuesta ni el DM de las reglas.

**Qué hace:** por cada sesión Instagram/Facebook con reglas activas, revisa las últimas
10 publicaciones (o la publicación fija de cada regla) y pasa por el motor de reglas los
comentarios de las últimas 24h que no están en BD, no son de la propia cuenta y que la
cuenta todavía no respondió. La lógica vive en
`whatsapp/funciones_comentarios.reconciliar_comentarios_sesion`.

**Topes:** 30 acciones por sesión y corrida, y corta la sesión al primer error de Graph
(Instagram limita fuerte la API de comentarios, error 368). Es idempotente: lo que ya
llegó por webhook se saltea por `comment_id` único.

**Frecuencia:** cada 10 minutos (`*/10 * * * *`). Instalado en el crontab de root el
2026-10-21.

**Si no corre:** todo sigue funcionando por webhook, pero se pierden los comentarios de
los que Meta no avisa.

## enviar_seguimientos_comentarios.py

**Objetivo:** enviar el mensaje de seguimiento de las reglas de comentarios
(`ReglaComentario.mensaje_seguimiento`) N minutos después de que la persona tocó el
botón del DM de apertura y recibió el Mensaje DM.

**Condiciones:** `ComentarioSocial.seguimiento_en` vencido, sesión activa, regla activa
con seguimiento. Se **cancela** si la persona escribió desde la entrega (la atiende el
agente) o si pasaron más de 23h (Meta cierra la ventana de 24h). Claim atómico vaciando
`seguimiento_en`: correr dos veces no duplica. Lógica en
`whatsapp/funciones_comentarios.enviar_seguimientos_pendientes` (lote de 100).

**Frecuencia:** cada 5 minutos (`*/5 * * * *`). Instalado en el crontab de root el
2026-10-21.

**Si no corre:** el resto de la regla funciona; solo el seguimiento no sale.

## reanudar_flujos.py

Retoma los flujos del chatbot tradicional que quedaron en una espera entre mensajes. El motor
(`crm/motor_flujo_chatbot.py`) nunca duerme dentro del webhook: cuando un paso tiene
`config.espera_seg` (o es un paso `esperar`), guarda el siguiente paso en `EstadoFlujoChatbot.nodo_actual`,
pone `reanudar_en = ahora + N s` y termina el turno. La lógica vive en `crm/reanudar_flujos.py`
(`reanudar_vencidos`).

- **Servicio** (lo normal): `reanudar_flujos.service` en la raíz del repo, `Type=simple`, `Restart=always`,
  bucle de 1 s. Instalación (la hace el administrador del servidor):
  `cp reanudar_flujos.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now reanudar_flujos`.
- **Respaldo** por si el servicio se cae (crontab, cada minuto):
  `* * * * * set -a; . /etc/fastchatdj.env; set +a; cd /home/fastchat/fastchatdj && /usr/bin/flock -n /run/lock/fastchat-reanudar_flujos.lock /home/fastchat/fastchatdj/venv/bin/python cron_jobs/reanudar_flujos.py --una-vez >> /var/log/fastchat_crons.log 2>&1`
- **Entorno**: igual que `fastchatdj` y daphne, el servicio carga `/etc/fastchatdj.env` (`EnvironmentFile=` en el
  unit) y la línea de cron lo exporta con `set -a; . /etc/fastchatdj.env; set +a;`. Sin eso, un paso `funcion` (por
  ejemplo el cotizador) que se ejecute después de una espera fallaría por falta de variables.
- **Sin duplicados**: cada espera la toma un solo proceso con un `UPDATE ... WHERE reanudar_en IS NOT NULL`
  (`reclamar_espera`). Servicio, cron y webhook compiten por la misma fila y solo uno envía. Además, el webhook y el
  servicio toman un candado por conversación (`estado_compartido.add` con un token propio, TTL 120 s, liberado con
  un borrado condicional en Lua para no soltar el candado de otro proceso): el servicio, si está ocupado, deja la
  espera para la próxima vuelta; el webhook espera hasta 1 s y, si no se libera, procesa igual con un warning.
- **Si el cliente escribe durante la espera**: el webhook envía lo pendiente de inmediato y luego procesa
  su mensaje, para no cambiar el orden de la conversación.
- **No reanuda** si la conversación ya pasó a un asesor, terminó o tiene el bot pausado, si la cuenta está
  inactiva o dada de baja, o si la cuenta no está en modo `tradicional` (el mismo criterio con el que el motor
  atiende un mensaje: una espera solo nace de ese modo).

## reconectar_sesiones.py

**Objetivo:** levantar automáticamente las sesiones Baileys que se cayeron sin
intervención del usuario (caída del Node, pérdida de red).

**Condiciones:** sesión activa (`status=True`), en estado `desconectado` o `error`, y
que NO fue desconectada manualmente (`desconectado_manualmente=False`).

**Nunca reconecta solo** baneos (403), conflictos (440, el número abierto en otro
WhatsApp Web) ni sesiones que necesitan QR (401/411/500 o Node devuelve QR al
reintentar): el webhook o el propio cron las marcan con
`desconectado_manualmente=True` (`alertas_sesion.bloquear_sesion`) y avisan al
dueño una sola vez. Lo mismo si Node rechaza el reintento con
`codigo: 'baneado'` (el cron nunca manda `relink`) o si el `disconnected`
terminal trae un motivo no reconocido. Solo una persona las reconecta
(Reconectar → `relink: true`).

**Backoff:** `MIN_MINUTOS_ENTRE_INTENTOS = (15, 60, 240)` — minutos desde la
caída para el 1.º, 2.º y 3.º intento (contador en caché
`reconexion_backoff_<sesion_id>`, se borra con `ready`). Agotados: la sesión
queda con `desconectado_manualmente=True` y el dueño recibe "No pudimos
reconectar…". Con `willReconnect=true` la sesión queda `desconectado` (reconectable) y el
cron no la toca hasta los 15 min del inicio de la caída (Node reintenta solo):
los plazos cuentan desde ese inicio (`alertas_sesion.inicio_caida`).

**Salud (cada corrida, `whatsapp/alertas_sesion.py`):**
- `revisar_heartbeat_node()`: si hubo latido en las últimas 24 h
  (`node_heartbeat_ultimo`, ver `whatsapp/heartbeat_view.py`) y el latido
  global lleva >3 min ausente, avisa a los superusuarios (cooldown 1 h); cuando
  vuelve, manda el aviso de recuperación. Nunca frena los reintentos.
- `revisar_alertas_pendientes()`: aviso "Perdimos la conexión…" si la caída
  pasa de 15 min y escalamiento por correo de las alertas que siguen sin
  resolverse a los 30 min.

**Frecuencia:** cada 5 minutos (`*/5 * * * *`).

**Contabilización:** cada intento (éxito o fallo) crea un `EventoReconexionSesion`
(`whatsapp/models.py`) con `resultado`, `estado_previo`, `requiere_qr` y `detalle`
— best-effort, nunca rompe el cron. Sirve para medir la estabilidad por cliente
(cuántas veces se cae/reconecta su número) y, si se decide, tarifar la reconexión
del canal NO oficial. El desglose mensual por sesión se ve en `/whatsapp/tarifas/`
(tabla "Consumo por número"). Solo aplica a Baileys; Meta Cloud API no reconecta.

**Si no corre:** una sesión caída deja de recibir y responder mensajes hasta que
alguien la reconecte a mano — clientes sin respuesta y campañas frenadas.

## enviar_recordatorios_turnos.py

**Objetivo:** recordar por WhatsApp los turnos/citas próximos (módulo agenda), con
opción de confirmar, cancelar o reagendar respondiendo. Las respuestas *confirmar* y
*cancelar* las captura `agenda/respuestas_recordatorio.py` de forma determinista
(sin tokens LLM, funciona con cualquier `modo_bot`): confirma el turno
(`pending`→`confirmed`) o lo cancela (`cancelled` + notificación interna al
responsable del grupo). *Reagendar* sigue el pipeline normal (motor/IA con tools de
agenda).

**Qué hace:** selecciona turnos activos futuros con `recordatorio_enviado=False` e
`recordatorio_intentos < 3` cuyo momento de aviso ya llegó: desde
`inicio − horas_antes` hasta el `inicio` del turno (semántica *catch-up* — si el cron
estuvo caído, el recordatorio sale igual en la próxima corrida en vez de perderse).
`horas_antes` sale de `Turno.recordatorio_horas_antes` si el cliente pidió una
anticipación propia al agendar ("avísame 2 días antes", vía tool `agenda_registrar_turno`),
sino de `GrupoAgenda.recordatorio_horas_antes` (default 24). Reservas hechas DESPUÉS
del momento de aviso (ej. turno para dentro de 2 h con recordatorio de 24 h) no se
recuerdan — el cliente acaba de agendar y ya recibió la confirmación.
Es mensajería transaccional: NO se filtra por opt-out (el opt-out es de
masivos/promociones), pero sí respeta números inválidos a nivel de envío.

**Anti doble envío:** claim atómico del flag antes de enviar
(`UPDATE ... WHERE recordatorio_enviado=False`); dos crons concurrentes no duplican.
En fallo revierte el flag e incrementa `recordatorio_intentos`; al tercer fallo deja
de reintentar.

**Frecuencia:** cada 15 minutos (`*/15 * * * *`).

**Si no corre:** los recordatorios se acumulan y salen al reanudar, siempre que el
turno no haya empezado todavía.

## aprender_conversaciones.py

**Objetivo:** que los agentes aprendan de lo que salió bien — minería de
conversaciones finalizadas exitosas.

**Qué hace:**
1. De conversaciones finalizadas con sentimiento positivo/neutral y sin feedback
   negativo, extrae pares pregunta→respuesta y los crea como `FaqAgente` en estado
   `pendiente` (revisión humana antes de inyectarse al prompt).
2. Actualiza el resumen persistente por contacto (`PerfilContacto.resumen`, vía
   `AgenteResumidor`) — es lo que llega al prompt como `{historial_contacto}`.

**Costo:** consume tokens LLM (resumidor + extractor) — por eso corre 1 vez al día, no
cada minuto. También se puede disparar por agente desde la UI ("Aprender ahora" en entrenamiento).

**Frecuencia:** 1 vez al día en madrugada (`0 3 * * *`).

**Si no corre:** los agentes no generan FAQs nuevas ni actualizan la memoria por
contacto; el chat sigue funcionando normal.

## enviar_correo_prueba.py

**Objetivo:** verificar manualmente que la configuración SMTP del sistema funciona
(envía un correo de prueba con la plantilla de registro).

**Frecuencia:** NO programar — es un script de diagnóstico manual. Ejecutar a mano
cuando se cambien credenciales de email: `python cron_jobs/enviar_correo_prueba.py`.

## Estado compartido (2026-11-26)

`reconectar_sesiones.py` (backoff) y `ejecutar_secuencias.py` (`seq_meta_bloqueado_`) guardan su estado en `whatsapp/estado_compartido.py` (Redis): cada corrida es un proceso nuevo y la caché por defecto (`LocMemCache`) no sobrevive entre corridas. `ejecutar_campanas.py` lo usa a través de `whatsapp/alertas_sesion.py`.

## capturar_historias.py

Copia a `HistoriaSocial` las historias activas de Instagram y Facebook (Graph las entrega 24 horas). Idempotente; un fallo de una cuenta no corta a las demás. Cada hora, con candado:

`0 * * * * /usr/bin/flock -n /run/lock/fastchat-historias.lock /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/capturar_historias.py >> /var/log/fastchat_crons.log 2>&1`

## publicar_programadas.py

Publica las piezas aprobadas del Planificador de contenido (Contenido › Planificador, `/publicaciones/planificador/`) en
Facebook (feed y fotos), Instagram (feed, en dos fases: contenedor y `media_publish`) y TikTok (video propio por Direct
Post: sube el video y consulta `/v2/post/publish/status/fetch/` hasta que queda publicado o falla). La lógica vive en
`whatsapp/planificador_publicar.py`; el script solo la llama y deja el resumen con `logCron`. En cada corrida concilia
los destinos que quedaron a medias, reserva cada destino con una actualización condicional (nunca publica dos veces),
respeta la tolerancia (3 h; historias 1 h: después no publica tarde), reintenta a +5 y +15 min (3 intentos), pospone
sin gastar intento si la cuenta está desconectada, el token venció o Instagram llegó a su cupo, y borra las imágenes
publicadas hace más de 30 días. Los logs no llevan tokens. Detalle en `.ai/docs/planificador_contenido.md` § 5. Cada
5 minutos, con candado (no instalado todavía):

`*/5 * * * * /usr/bin/flock -n /run/lock/fastchat-publicar-programadas.lock /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/publicar_programadas.py >> /var/log/fastchat_crons.log 2>&1`

## armar_reels.py

Arma los videos de los reels del Planificador (`TrabajoVideo`). La lógica vive en `whatsapp/reel_cola.py`; el script
solo la llama y deja el resumen con `logCron` cuando hizo algo. Un solo armado a la vez en todo el servidor (candado de
archivo propio en `/run/lock/fastchat-armar-reels.lock`, por eso la línea no lleva `flock`), reserva con
`UPDATE … WHERE estado='pendiente'` y lease de 10 minutos, ffmpeg con `timeout -k 10 300 nice -n 19` y `-threads 2` en
su propio grupo de procesos (el tope de 5 minutos se cumple aunque el cron muera; ~140 s de CPU y ~1 GB de memoria por
reel de 24 s). En la misma corrida borra los MP4 y la música de los reels publicados hace más de 30 días y de los
descartados hace más de 24 horas (con sus clips de IA), y las carpetas temporales `reel_*` de más de 1 hora. Antes de la
cola revisa los clips de video con IA que se están generando (`whatsapp/reel_clip.procesar_clips`, candado propio en
`/run/lock/fastchat-clips-reel.lock`): una consulta corta a MiniMax por clip, el consumo una sola vez y la descarga del
MP4 al terminar. También da de baja los borradores de «Crear con IA» sin actividad en 30 días y borra sus imágenes
(`whatsapp/funciones_borradores_ia.limpiar_vencidos`, de a 50 por corrida; si la tabla aún no existe, no hace nada).
Detalle en `.ai/docs/planificador_contenido.md` § 12 y § 12b. Cada minuto (no instalado todavía):

`* * * * * /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/armar_reels.py >> /var/log/fastchat_crons.log 2>&1`

## recolectar_metricas.py

Colector de métricas diarias (lote P1b, 2026-12-02). La lógica vive en `whatsapp/colector_metricas.py`; diseño y tablas en
`.ai/docs/metricas_diarias.md`. Tres tareas, cada una con su línea de crontab:

- `--organico`: una foto por publicación de los últimos 90 días de cada cuenta activa de Instagram, Facebook, TikTok,
  YouTube y LinkedIn (`MetricaPublicacionDia`) y el día de cada cuenta (`MetricaCuentaDia`, fuente orgánico: lo que sumó
  cada publicación desde su foto anterior).
- `--pauta`: insights por anuncio y día de los últimos 3 días cerrados (Meta corrige esos días) de cada cuenta
  publicitaria (`MetricaAnuncioDia`) y el gasto de cada día (`MetricaCuentaDia`, fuente pauta). Al terminar (lote P2a)
  calcula las alertas de "Pauta con IA" con reglas fijas (`whatsapp/pauta_monitor.revisar_cuentas`, tabla `HallazgoPauta`):
  sin IA, sin llamar a Meta, con su propio try/except (si falla, deja una línea en el log y la colecta guardada no se
  pierde) y nunca con `--vista-previa`. El crontab no cambia.
- `--retencion`: borra de verdad las fotos de más de 13 meses y el resto de más de 37, en tandas de 5.000 filas.

Opciones: `--cuenta ID` (repetible, solo esas `SesionWhatsApp`) y `--vista-previa` (no llama a ninguna red ni escribe;
lista las cuentas y las llamadas estimadas, o cuántas filas borraría). Frenos: un candado por tarea en Redis
(`metricas:colector:candado:<tarea>`, TTL de 15 minutos que se renueva cada 5 mientras corre y se suelta con un borrado
condicional atómico; si otra corrida tiene esa tarea, la salta, sigue con las otras y sale con código 3; si el latido
pierde el candado, la tarea corta antes de la próxima escritura y sale con código 1), tope de 2.000
llamadas por corrida (`settings.METRICAS_TOPE_LLAMADAS`), hasta 4 cuentas a la vez y, si Meta informa uso alto o un error
por límite, las cuentas de Meta, también las que ya están en curso, dejan de llamar y quedan `parcial` hasta la próxima
corrida. YouTube para al 80 % de la cuota compartida. Cada cuenta deja su estado en `MetricaCuentaDia`
(`completo`, `parcial`, `sin_permiso`, `sin_conexion`, `error`) con un motivo de texto fijo, sin tokens.

Relleno: `scripts/rellenar_metricas.py` (vista previa por defecto; `--aplicar`, `--dias N` de 1 a 90, `--cuenta ID`).
Solo la pauta se puede rellenar hacia atrás.

Crontab (**pendiente de autorización del dueño, NO instalado**; antes, una corrida manual en vista previa y otra aplicada
con sus cuentas):

```
30 4 * * * cd /home/fastchat/fastchatdj && venv/bin/python cron_jobs/recolectar_metricas.py --organico >> /var/log/fastchat_crons.log 2>&1
45 4 * * * cd /home/fastchat/fastchatdj && venv/bin/python cron_jobs/recolectar_metricas.py --pauta >> /var/log/fastchat_crons.log 2>&1
30 5 * * * cd /home/fastchat/fastchatdj && venv/bin/python cron_jobs/recolectar_metricas.py --retencion >> /var/log/fastchat_crons.log 2>&1
```

## importar_historial.py

Importa en segundo plano el historial de publicaciones de las cuentas de Instagram, Facebook, TikTok, YouTube y LinkedIn
(se encola solo al conectar una cuenta, o con el botón "Traer historial" de Redes conectadas). La lógica vive en
`whatsapp/historial_publicaciones.py`; detalle en `.ai/docs/historial_publicaciones.md`. Cada corrida toma hasta 3
importaciones vencidas y hace una tanda de cada una (2 o 3 páginas, sin hilos, 40 segundos como máximo) con un candado por
cuenta en Redis; si la red pide esperar queda "en pausa por cupo" con la hora de reanudación; YouTube no usa más de la
mitad de la cuota diaria compartida. Deja el resumen con `logCron` solo cuando hizo algo. Cada minuto, con candado
(**NO instalado**; lo instala el dueño):

`* * * * * /usr/bin/flock -n /run/lock/fastchat-importar-historial.lock nice -n 10 /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/importar_historial.py >> /var/log/fastchat_crons.log 2>&1`

`recolectar_metricas.py --importadas` (2026-12-06): actualiza por tandas las cifras y la miniatura del historial importado
con más de 90 días (cada publicación una vez por semana, hasta 300 por cuenta y noche). Línea propuesta (**NO instalada**):

`15 5 * * * cd /home/fastchat/fastchatdj && venv/bin/python cron_jobs/recolectar_metricas.py --importadas >> /var/log/fastchat_crons.log 2>&1`

La retención (`--retencion`) no borra el historial importado ni sus series diarias.

## actualizar_tarifas_meta.py

Actualiza «Tarifas Meta» (`/whatsapp/tarifas/`) desde la tarjeta oficial de precios de Meta (2026-12-10). La lógica vive
en `whatsapp/tarifas_descarga.py` y es la misma del botón «Actualizar desde Meta»; detalle en `.ai/docs/plantillas_meta.md`
§ Tarifas oficiales. Baja la página de precios y las planillas de la tarjeta vigente y las anunciadas, y en una
transacción agrega las tarifas nuevas con su vigencia y cierra las anteriores el día previo; nada se borra. Idempotente:
sin cambios en Meta no escribe tarifas. Si Meta no responde o cambió el formato, no escribe tarifas, deja el motivo en la
pantalla y en `logCron` y sale con código 1. Una sola a la vez (candado en la caché). La pantalla avisa si no corrió en
50 horas. Una vez al día (**NO instalado**; lo instala el dueño):

`10 6 * * * cd /home/fastchat/fastchatdj && /usr/bin/flock -n /run/lock/fastchat-actualizar_tarifas_meta.lock /home/fastchat/fastchatdj/venv/bin/python cron_jobs/actualizar_tarifas_meta.py >> /var/log/fastchat_crons.log 2>&1`

## sondear_generaciones_ia.py

Termina en segundo plano los clips de video con IA de «Generar con IA» (cambio de video, «Generar video con IA» del tipo
Video y el reel con IA). La lógica vive en `whatsapp/generaciones_ia_fondo.py`: recorre el índice
`crear_ia:video_ia:pendientes` del estado compartido, avanza cada tarea con `cambio_video_ia.avanzar` (el mismo camino
que la pregunta del navegador, con candado y relectura: el consumo se registra una sola vez), deja el clip o el error en
el borrador y, si la pantalla no estaba mirando, crea la notificación de la campana y manda el push. Deja una línea en
el log solo cuando cerró alguna tarea. **No instalado** al 2026-12-10: el dueño agrega la línea:

`* * * * * cd /home/fastchat/fastchatdj && /usr/bin/flock -n /run/lock/fastchat-sondear-generaciones-ia.lock /home/fastchat/fastchatdj/venv/bin/python cron_jobs/sondear_generaciones_ia.py >> /var/log/fastchat_crons.log 2>&1`

Detalle en `.ai/docs/planificador_contenido.md` § Generaciones en segundo plano.

## renovar_tokens_instagram.py

Instagram Login directo, lote 3 (2026-12-21). Llama a `instagram.login_instagram.renovar_tokens()`: toma las
`ConfigInstagram` con `via='instagram'`, activas, cuyo `token_expira_en` cae en los próximos 15 días (Instagram solo
renueva tokens de 24 horas o más; sin vencimiento conocido no se tocan) y pide
`GET https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token` por `cuentas_oauth.pedir`. Guarda el
token nuevo (cifrado) y su vencimiento y limpia `ultimo_error`. Si Instagram no responde, deja el aviso en
`ultimo_error` y reintenta al día siguiente; si lo rechaza, deja el aviso y, con código 190, pasa la cuenta a
«desconectado» (`meta.errores_token.marcar_reconexion`) para «Volver a conectar». Una cuenta que falla no corta a las
demás; los logs no llevan tokens. **No instalado** al entregarse; línea para el crontab:

```
20 4 * * * cd /home/fastchat/fastchatdj && /usr/bin/flock -n /run/lock/fastchat-renovar_tokens_instagram.lock /home/fastchat/fastchatdj/venv/bin/python cron_jobs/renovar_tokens_instagram.py >> /var/log/fastchat_crons.log 2>&1
```

Pruebas: `meta/test_instagram_login_servicio.Renovar`.
