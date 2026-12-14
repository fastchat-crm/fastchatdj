# App `automatizacion/` — motor de reglas transversal

> Fase 1.3 del plan en `.ai/docs/estudio_gohighlevel.md`. Es el equivalente al
> Workflow Builder de GoHighLevel.

## En qué se diferencia del motor de flujos que ya existía

`crm/motor_flujo_chatbot.py` vive **dentro de la conversación**: recibe un
mensaje y decide qué responder. Esto es otra cosa: escucha eventos de
**cualquier** parte del sistema y ejecuta pasos que pueden tardar días.

    cita cumplida  →  esperar 2 días  →  pedir reseña por WhatsApp
    contacto creado (canal = instagram)  →  etiquetar  →  asignar asesor

## La pieza clave: el `esperar` se persiste

Una ejecución que llega a un paso `esperar` guarda **en qué acción quedó**
(`indice_accion`) y **cuándo retomar** (`ejecutar_en`), y devuelve el control.
El cron `procesar_automatizaciones` la levanta cuando vence. Sin eso, "esperar 2
días" exigiría un proceso vivo esos dos días.

El índice se avanza **antes** de dormir, así al retomar no se vuelve a esperar
el mismo paso.

## Modelos

| Modelo | Rol |
|---|---|
| `Automatizacion` | Disparador (`evento`) + condiciones + estado activo |
| `AccionAutomatizacion` | Un paso ordenado, con `parametros` en JSONB |
| `EjecucionAutomatizacion` | Una corrida. Sobrevive a los `esperar` |
| `LogAutomatizacion` | Traza por acción. Es lo que se mira cuando algo no pasó |

## Eventos y su contexto

Los ocho eventos declarados emiten. Cuatro se disparan a mano desde su punto de
origen y cuatro por señal — la diferencia está explicada abajo.

| Evento | Contexto que trae | Emitido desde |
|---|---|---|
| `contacto_creado` | `contacto_id`, `contacto_nombre`, `numero`, `canal`, `sesion_id`, `sesion` | `whatsapp/procesar_mensaje.py` (explícito) |
| `conversacion_finalizada` | `conversacion_id`, `contacto_id`, `contacto_nombre`, `numero`, `sesion_id`, `clasificacion`, `estado_atencion` | `ConversacionWhatsApp.cerrar()` (explícito) |
| `cita_cumplida` | `turno_id`, `contacto_id`, `servicio`, `recurso`, `estado_anterior` | `agenda/view_citas.py` (explícito) |
| `oportunidad_ganada` | `card_id`, `conversacion_id`, `contacto_id`, `etapa`, `etapa_anterior`, `pipeline`, `valor`, `moneda` | `whatsapp/view_pipeline.py` → `mover_card` a una etapa con `es_ganado` (explícito) |
| `etiqueta_agregada` | `contacto_id`, `contacto_nombre`, `numero`, `canal`, `etiqueta`, `etiqueta_id` | `signals.py` — `m2m_changed` sobre `Contacto.etiquetas` |
| `conversacion_iniciada` | `conversacion_id`, `contacto_id`, `contacto_nombre`, `numero`, `canal`, `sesion_id` | `signals.py` — `post_save` de `ConversacionWhatsApp` |
| `cita_creada` | `turno_id`, `contacto_id`, `servicio`, `recurso`, `inicio`, `origen`, `reagendado` | `signals.py` — `post_save` de `Turno` |
| `registro_creado` | `registro_id`, `objeto`, `objeto_slug`, `titulo`, `datos` | `signals.py` — `post_save` de `RegistroPersonalizado` |

**Por qué unos por señal y otros a mano.** Los cuatro de señal se originan en
varios sitios: cinco lugares distintos hacen `contacto.etiquetas.add(...)` y tres
construyen un `Turno`. Engancharlos uno por uno sería frágil — cualquier sitio
nuevo quedaría sin emitir y nadie lo notaría hasta que una automatización no
corriera. Los cuatro explícitos tienen un único origen y **contexto que la señal
no vería**: desde qué etapa venía la oportunidad, si el cierre fue manual o por
cron, con qué clasificación terminó la conversación.

Para emitir un evento nuevo desde un punto único basta con llamar a
`motor.disparar(evento, contexto, usuario=<dueño de los datos>)`; si el origen es
múltiple, agregar un receptor en `signals.py`. **Sin `usuario` no corre nada**
(ver «Dueño» abajo).

## Dueño: cada automatización solo ve los datos de su organización

- **Dueño de un evento**: el `usuario` de la sesión del contacto
  (`motor.dueno_de_contacto`: contacto, conversación, tarjeta del pipeline, turno)
  o, para `registro_creado`, el dueño de la organización de quien creó el objeto
  personalizado. Nunca `request.user`: un asesor que mueve una tarjeta actúa sobre
  datos del dueño.
- **Dueño de una automatización**: `motor.dueno_de_usuario(automatizacion.usuario)`,
  la misma regla que los colores de la organización (`crm.tema_resolucion.calcular_dueno`):
  quien tiene sesiones propias es el dueño; un miembro pertenece al dueño de su
  membresía activa más antigua. Así la automatización que creó un asesor corre con
  los eventos de su dueño y no con los de otro cliente.
- `disparar` solo crea ejecuciones de automatizaciones cuyo dueño es el del evento.
  **Sin dueño no dispara ninguna** (deja un aviso en el log). Antes, sin `usuario`,
  corrían las de todos los clientes con los contactos de otro.
- **Acciones**: el contacto (`enviar_whatsapp`, `agregar_etiqueta`) y la conversación
  (`asignar_asesor`) tienen que ser de una sesión del dueño; la etiqueta se busca
  entre las creadas por el dueño o su equipo (`equipo_del_dueno`: él y los miembros
  activos de sus sesiones); `notificar` solo llega a alguien de ese equipo (el editor
  ofrece un selector con el equipo del dueño de la regla que se edita, que trae
  `listar_acciones`, también si la abre un superusuario, y el servidor rechaza otro id); `crear_registro` solo
  usa objetos del equipo.
- `disparar` abre un punto de guardado (`transaction.atomic()`): un error de base
  dentro no deja inservible la transacción del webhook o de la petición que lo llamó.

Los valores de un objeto personalizado viajan planos en el contexto, así que una
condición puede leerlos con notación de punto: `datos.precio`, `datos.titulo`.

## Acciones disponibles

`esperar` · `enviar_whatsapp` · `enviar_email` · `agregar_etiqueta` ·
`asignar_asesor` · `crear_registro` · `webhook` · `notificar`

`crear_registro` cierra el circuito con `objetos/`: un evento del CRM materializa
una ficha en la entidad que el usuario se definió. Los parámetros son
`objeto_slug` y un mapa `valores` de `{campo: plantilla}`, y las plantillas se
interpolan antes de validarse. **La validación es completa, no parcial**: si la
acción no mapeó un campo obligatorio se reporta el error en vez de crear una
ficha a medias que después nadie sabe de dónde salió.

Los textos admiten interpolación `{{campo}}` contra el contexto, con rutas
anidadas (`{{cliente.plan}}`). Un placeholder inexistente se reemplaza por vacío
en lugar de romper el envío.

## Decisiones que conviene no revertir

- **`disparar()` no ejecuta nada de forma síncrona.** Crea la ejecución y
  vuelve. Así un webhook lento o un SMTP caído nunca bloquean el flujo que
  disparó el evento — y eso incluye el webhook de WhatsApp, donde una demora se
  traduce en reintentos de Meta.

- **`disparar()` nunca lanza excepción.** Está envuelto en `try/except` porque
  se lo llama desde `cerrar()` y desde el procesamiento de mensajes: un error de
  automatización no puede impedir que se cierre una conversación.

- **`asignar_asesor` usa `crm.helpers_asignacion.auto_asignar_agente`** (motivo
  `automatizacion`, sin mensaje al cliente): el mismo asignador del chat, con
  bloqueo de fila, historial y aviso al asesor. Antes guardaba el par
  `(usuario, carga)` de `candidatos_ordenados` y fallaba siempre. Si ya tiene
  asesor, no la reasigna.

- **Una acción fallida no cancela la automatización entera.** Se reintenta la
  ejecución desde ese paso, con backoff lineal (10, 20, 30 min) y tope de 3
  intentos; recién ahí queda `fallida`.

- **`select_for_update(skip_locked=True)` en `procesar_pendientes`.** Dos
  corridas solapadas del cron no pueden procesar la misma ejecución dos veces.

- **Apagar una automatización no mata las ejecuciones en curso.** `activo=False`
  solo impide crear nuevas; las que estaban esperando siguen su curso. Para
  cortarlas hay que cancelarlas desde la UI.

## Cron

`cron_jobs/procesar_automatizaciones.py`, cada 1 minuto. Sin él las
automatizaciones con `esperar` nunca terminan.

## Condiciones

El armador vive en el modal de la automatización: campo, operador y valor, con
los campos disponibles sugeridos según el disparador elegido
(`CAMPOS_POR_EVENTO`). El campo va como `datalist` y no como select cerrado
porque los objetos personalizados aportan claves que no están en el catálogo
(`datos.precio`), así que hay que poder escribir una a mano.

Dos cosas que el armador cuida:

- **Los operadores de presencia (`existe`, `vacio`) deshabilitan el valor.** Sin
  eso quedaba un dato escrito que la evaluación ignora en silencio.
- **`_leer_condiciones` descarta filas incompletas**: sin campo, con operador
  desconocido, o con un operador que necesita valor y no lo tiene. Una condición
  `igual` sin valor compararía contra cadena vacía y filtraría todo sin que se
  note.

Sin condiciones, la automatización corre cada vez que ocurre el evento. Con
varias, deben cumplirse todas.

## Listado

`/automatizacion/` pagina en la base con el paginador del sistema (`core.funciones.paginador` +
`paginacion.html`, arriba y abajo): 24 reglas por página (`POR_PAGINA`), con «en curso» anotado en la misma consulta
(`Count` filtrado) y los pasos con un `Prefetch` (`resumen_pasos`), así la página no hace una consulta por regla.
«Últimas ejecuciones» tiene su propio paginador de a 25 con el parámetro `pagina_ejecuciones`; cada paginador
conserva la página del otro en la URL.

## Pruebas

`automatizacion/test_dueno.py` y `automatizacion/test_listado.py` (SQLite en memoria,
`correr_pruebas.py automatizacion.test_dueno automatizacion.test_listado`).

## Reglas útiles (lote 7 del Asistente, 14-dic-2026)

Todo en `reglas.py`, sin tocar `models.py` ni migraciones: los códigos nuevos son textos y la pantalla valida contra
`reglas.EVENTOS`, `reglas.ACCIONES` y `reglas.OPERADORES` (los de `models.py` más los nuevos).

| Qué | Código | Detalle |
|---|---|---|
| Disparador «El cliente escribió» | `mensaje_recibido` | `whatsapp/procesar_mensaje.py`, junto a la decisión única `quien_atiende` (lote 6). Contexto: `texto`, `primer_mensaje` (si/no), `quien` (el motivo de la decisión), `conversacion_id`, `contacto_id`, `contacto_nombre`, `numero`, `canal`, `sesion_id`, `sesion` |
| Disparador «El asesor respondió» | `asesor_respondio` | `whatsapp.funciones_atencion.avisar_respuesta_del_asesor`: `send` de la bandeja, teléfono por QR y eco de Meta. Contexto: `texto`, `origen` (bandeja/telefono), `primera_respuesta` (si/no) y los datos del contacto |
| Paso «Mover el negocio a una etapa» | `mover_negocio` | `whatsapp.notas_actividades.mover_a_etapa`. Parámetros: `etapa_id`, opcional `desde_etapa_id` (solo si está ahí) o `solo_si_no_esta`. Solo etapas de embudos del equipo del dueño. Si la etapa es de «ganado», informa la compra a Meta y dispara `oportunidad_ganada` con el dueño |
| Paso «Pasar a un asesor» | `pasar_a_humano` | `funciones_atencion.pasar_a_humano` (camino único del lote 6), motivo `automatizacion`, sin aviso al cliente. Sin asesores no cambia nada (queda en el log) |
| Paso «Devolver al bot» | `devolver_al_bot` | `funciones_atencion.devolver_al_bot` (camino único del lote 6) |
| Condición «contiene alguna de» | `contiene_alguna` | Palabras separadas por coma; basta una |
| Paso «Iniciar menú» (lote 8) | `iniciar_menu` | `crm.motor_flujo_chatbot.reiniciar_flujo_tradicional`, el camino del motor de menús. Parámetro opcional `departamento_id` (un menú de la organización, `reglas.menus_de`); sin él, el de la cuenta. Con el bot pausado o una cuenta sin menús no hace nada (queda en el log) |
| Paso «Pausar el asistente» (lote 8) | `pausar_asistente` | `funciones_atencion.pasar_a_humano(motivo='regla:<nombre>', asignar=…)`: sin asignar a nadie salvo `asignar` |

Las reglas no deciden quién contesta: corren con el cron (menos de un minuto después) y sus pasos usan los caminos
únicos. **«Sugerir»**: antes de un paso que escribe o envía (`reglas.ACCIONES_QUE_ESCRIBEN`), si la cuenta de la
conversación está en «Sugerir», el paso queda como propuesta en la bandeja (`registrar_propuesta_de_regla`) y el log
lo dice; «Aprobar» lo hace de verdad (`motor.ejecutar_accion`). Sin conversación donde proponerlo, no se hace.
**Eventos frecuentes**: `mensaje_recibido` y `asesor_respondio` solo consultan la base si alguna regla encendida los
escucha (`motor.eventos_con_reglas`, en el estado compartido, se borra al guardar una regla);
`avisar_respuesta_del_asesor` lo mira antes de calcular `primera_respuesta` (un `exists` de otro mensaje del asesor).
`oportunidad_ganada` lleva el dueño de la cuenta también desde el tablero (`whatsapp/view_pipeline.py`).

**Pantalla:** «Reglas listas para usar» (`?action=reglas_listas`, se carga aparte para no sumar consultas al
listado): seis plantillas armadas con las etiquetas y el embudo por defecto de la organización (`reglas.catalogo`):
etiquetar «Interesado» cuando pregunta el precio, pasar a un asesor cuando lo pide, etiquetar «Soporte» con un
reclamo, etiquetar «Agenda» cuando quiere una cita, agregar al embudo en la primera etapa cuando el asesor responde por
primera vez y pasar a la segunda etapa cuando el asesor envía el precio. Cada una con **«Esto es lo que pasará»**,
**Probar** (un mensaje de ejemplo: si se activaría y qué haría, sin escribir nada) y **Encender** / **Apagar**; la
etiqueta que falta se crea al encenderla. Cada regla del listado también muestra «Esto es lo que pasará» y «Probar».

## Pendiente

- Acción para **actualizar** un registro existente (hoy solo se puede crear).
- Ramas condicionales dentro del flujo (si/entonces por paso, no solo al inicio).
