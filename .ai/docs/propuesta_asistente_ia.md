# Propuesta: simplificar «Asistente IA» (de 7 entradas a 2)

Fecha: 10-dic-2026 · Estudio de solo lectura: no se tocó código, base ni servicios. Los conteos salen de `SELECT` de
solo conteo y fechas sobre `dbfastchat` del mismo día.

Base: las capturas de GoHighLevel en `docs/PMV_Agency_clon/pantallas/` (60 a 66 de IA y 70 a 90 de flujos), las capturas
de referencia del constructor de flujos «Conversa» que dejó el dueño (6 tipos de paso, «Probar bot», «Publicar
cambios»), los estudios anteriores `staging_diseno/propuestas/estudio_ghl_conversaciones_flujos_2026-12-05.md` y
`evaluacion_asistente_ia_2026-12-05.md`, `.ai/docs/estudio_gohighlevel.md`, `.ai/docs/constructor_ia.md`,
`.ai/docs/asignacion_asesores.md`, `automatizacion/README.md` y el código de producción.

---

## 0. La recomendación en 10 líneas

1. **Agentes de IA** (`/crm/entrenamiento/`): **se queda** y pasa a ser la entrada **«Asistente»**, una sola pantalla con pestañas.
2. **Crear agente rápido** (`/crm/entrenamiento/wizard/`): **se une a Asistente** como botón «Crear asistente». Sale del menú.
3. **Conocimiento** (`/crm/rag/`): **se borra**. Tiene 0 filas y el bot nunca lo lee. Lo que sabe el bot vive en la pestaña «Conocimiento» del asistente.
4. **Conexiones con otros sistemas (API)** (`/crm/endpoints_api/`): **se une a Asistente › Acciones** como «Sistemas conectados», una biblioteca que usan el asistente y los menús.
5. **Flujos de chatbot** (`/crm/departamentos_chatbots/`): **se une a Automatizaciones** como pestaña «Menús del chat». El lienzo no cambia.
6. **Automatizaciones** (`/automatizacion/`): **se queda** como el único constructor de reglas y flujos. Tiene dos pestañas: «Menús del chat» y «Reglas».
7. **Constructor con IA** (`/crm/constructor/`): **sale de Asistente IA**. Arma ventas, etiquetas y respuestas rápidas, no IA. Va al Inicio como «Completar mi cuenta con IA».
8. **El motor queda en un solo camino**: mensaje → ¿quién atiende? → menú o asistente (con conocimiento y acciones) → pasar a humano. Hay una sola forma de pasar a humano y una sola de devolver al bot.
9. **Cada cuenta tiene un modo, como en GHL**: Apagado, Sugerir (la IA deja un borrador al asesor) o Piloto automático. Se elige en la pestaña «Canales y horario» del asistente.
10. **No se pierde nada**: ninguna tabla se borra, el menú cambia solo con las tablas (`ModuloGrupo`, `GroupModulo`), las URL viejas redirigen y todo lo que la IA proponga se muestra antes como «Esto es lo que pasará».

---

## 1. Uso real en producción (10-dic-2026)

| Módulo | Filas vivas (`status=True`) | Último cambio | Uso en los últimos 30 días | Lectura |
|---|---|---|---|---|
| Constructor con IA | 0 paquetes y 0 elementos | — | 0 | Nadie lo usó desde que salió (2-dic) |
| Agentes de IA | 11 agentes (13 filas) de 2 perfiles; 40 fuentes de conocimiento (4 + 16 + 20 por tipo); 45 FAQs (25 aprobadas, 20 pendientes); 9 herramientas en 2 agentes | Agentes: 2026-08-10; fuentes: 2026-05-11 | 0 respuestas. Consumo `whatsapp`: último 2026-05-28. `chat_crm` (chat de prueba): 2026-08-02. Herramientas: 4 llamadas en total, la última el 2026-05-21 | Es lo más valioso que hay. Hoy no contesta en ninguna cuenta |
| Crear agente rápido | No tiene tabla propia (crea `AgentesIA`) | — | — | Es una puerta duplicada |
| Conocimiento (RAG) | **0 colecciones, 0 fuentes, 0 cuentas vinculadas** | — | 0 | Además, el chat no lo lee (`crm/models.py:2864`: «el consumo en el chat llega en fase 2») |
| Conexiones API | 6 endpoints (16 filas) de 1 dueño; 6 credenciales (15 filas) | 2026-04-29 | — | Los usan 20 pasos de 4 flujos (18, 34, 51 y 56) |
| Flujos de chatbot | 7 flujos publicados, todos con `activo_tradicional`; 217 pasos; 0 borradores; 0 versiones | 2026-07-21 | 0. Historial: 1.115 estados de conversación. El flujo 62 tiene 905 y el último es del 2026-10-03. 165 quedaron con `en_handoff` | **Es el único con uso real de clientes** |
| Automatizaciones | **0** automatizaciones, acciones, ejecuciones y registros | — | 0 | Motor listo y sin estrenar |
| (Secuencias, oculta) | 0 | — | 0 | Se retira con la plantilla «Nutrición» |
| (Reglas de comentarios) | 21 | — | — | No se tocan aquí; siguen en Respuestas automáticas |

Cuentas vivas: 5. Hay 2 de WhatsApp Meta en `tradicional`, apagadas (`activo=False`): la 37 con el flujo 51 y la 39 con el flujo 62 y el agente 25, que está vacío (0 fuentes, 0 FAQs y 0 herramientas). Las otras 3 están en `ia` (Messenger, Instagram y TikTok) y **ninguna tiene agente asignado**. Así la IA no responde (`whatsapp/procesar_mensaje.py:776`: `_ia_activa = bool(session.agente_ia and …)`). En toda la plataforma hubo 2 conversaciones en los últimos 30 días.

Menú hoy: la sección «Asistente IA» (`ModuloGrupo` 69, perfil cliente) tiene las 7 entradas, y los roles Cliente y Administrador tienen las 7.

**Conclusión:** hoy casi no hay tráfico de bot. Es el mejor momento para simplificar: el riesgo de migrar es bajo. Lo que hay que cuidar son los 7 flujos (217 pasos), los 11 agentes con sus 40 fuentes, 45 FAQs y 9 herramientas, y los 6 endpoints.

---

## 2. Por qué se siente pesado: los cruces

| Necesidad del dueño | Hoy hay que ir a… | Cruce |
|---|---|---|
| «Crear mi bot» | Constructor con IA, Crear agente rápido, Agentes de IA › Nuevo, Flujos › «Crear con IA» y «Generar agente IA desde departamento» (`crm/migrar_nodos_a_tools.py`) | 5 puertas para lo mismo |
| «Darle información al bot» | Agentes › pestaña Conocimiento (`DetalleAgentesAI`), Conocimiento (`RagColeccion`), Perfil de empresa › Respuestas personalizadas (ninguna IA lo lee) y FAQs | 3 almacenes. Solo uno llega al bot |
| «Que consulte mi sistema» | Conexiones API (`EndpointApiChatbot`, para pasos `http` de flujos) y Agentes › «Herramientas / APIs» (`HerramientaAgente`, con su propia URL y encabezados) | 2 formas de definir la misma API |
| «Que pase a un asesor» | Paso `handoff` o `cola` del flujo, el tope de consumo de la IA y el botón de la bandeja. **La IA no tiene una acción para pedir un humano** (sus herramientas fijas son `agregar_al_pedido`, `consultar_producto` y `cotizar_plan`; `agents_ai/agente_consultor.py:1447-1567`) | El asistente no puede derivar |
| «Qué bot atiende esta cuenta» | Conexiones › editar cuenta (`modo_bot`, `agente_ia`, `departamentos`, bienvenida y horario) | Se decide lejos del bot |
| «Cuando pase X, haz Y» | Flujos (dentro del chat), Automatizaciones (eventos), Secuencias (ocultas) y Reglas de comentarios | 4 motores. Para el dueño son lo mismo |
| «Probar» | Chat de prueba del agente, simulador del editor y prueba del flujo (`/crm/departamentos_chatbots/prueba/…`) | 3 simuladores |

Además, el motor tiene cuatro modos (`ninguno`, `tradicional`, `ia` e `hibrido`), un menú viejo de departamentos que sigue vivo (`procesar_mensaje.py:1345-1433`, `estado_mensaje`) y un saludo que sale antes de mirar el modo (`:787` contra `:927`).

---

## 3. Cómo lo resuelve GoHighLevel (capturas)

- **Una lista de agentes** (captura 62) con estas columnas: Nombre, **Estado** (Piloto automático / Apagado), Tipo, **Canales asignados** (íconos) y Última actualización. Botones «Crear agente» y «Gestionar base de conocimientos».
- **El editor del agente es una sola pantalla** (captura 63). A la izquierda van el prompt y el mensaje de apertura. Al centro, un acordeón: **Acciones**, Activadores de la base de conocimiento, Servidores MCP, **Modo**, Sincronización y ritmo, Comportamiento de respuesta y Configuración de salida. A la derecha, **«Pruebe su agente»**, siempre visible. Arriba hay dos pestañas: «Crear | Implementar».
- **Base de conocimiento** (capturas 64 y 65), con estas fuentes: Rastreador web, Preguntas frecuentes, Tablas, Texto enriquecido y Subir archivo. Además: **«Lagunas de conocimiento» (34)** y «Prueba de recuperación».
- **Registros del agente** (captura 66): sesiones con contacto, canal, hora, duración y mensajes.
- **Workflows es el único constructor** (capturas 70 a 90): carpetas, borrador y publicado, inscritos, registros y probar. La IA se enciende y apaga desde un paso «Update conversation AI bot and status» (capturas 89 y 90).
- **Lo que GHL hace mal y no copiamos** (estudio del 5-dic §1.5): el agente de la cuenta no tiene acciones («Todavía no se han configurado acciones», captura 63), el traspaso a humano no pausa el bot y hay disparadores sin filtro.
- **Referencia «Conversa»** (captura del dueño): un lienzo con solo 6 tipos de paso (Mensaje, Menú, Captura, Horario, Cola y Fin), interruptor Activo, «Probar bot», «Borrador guardado», Descartar y «Publicar cambios». Nuestro editor ya tiene borrador, horario y cola (`crm/test_borrador_flujo.py`, `test_flujo_horario.py`, `test_flujo_cola.py`), pero ofrece 15 tipos de paso a la vez (`crm/models.py:1887-1903`).

Qué tomamos: **un agente = una pantalla** (con probar al lado), **los canales y el modo se eligen desde el agente**, **un solo constructor de automatizaciones** y **el conocimiento con «lagunas»**. Lo que ya tenemos de más (RAG híbrido, herramientas, trazas y costo por conversación) se queda, pero detrás de nombres simples.

---

## 4. Estructura propuesta

### 4.1 Menú (sección «Asistente IA», solo por tablas)

```
Asistente IA
├─ Asistente           /crm/entrenamiento/      (antes «Agentes de IA»)
└─ Automatizaciones    /automatizacion/         (menús del chat + reglas)
Inicio
└─ tarjeta «Completar mi cuenta con IA» → /crm/constructor/
```

Se hace en Seguridad, no en el código. Las 5 entradas que salen se **quitan de la sección** (`ModuloGrupo` 69) y **se dejan en los roles** (`GroupModulo`). Así siguen abriéndose como pestaña o por enlace («Entra pero no la ve en el menú: el módulo no está en una sección», skill `fastchat-urls-y-menu`). No se apaga ningún `Modulo` (incidente del 09-dic: «Depurar URLs» apagó 42 pantallas). Depende del lote del dueño «menú sin ocultas» (`wip/menu-sin-ocultas`): nada de `ENTRADAS_OCULTAS` ni de `RENOMBRES_MENU`.

### 4.2 «Asistente»: lista y detalle

```
┌ Asistente ──────────────────────────────────────── [Crear asistente] ┐
│ Nombre            Modo               Canales            Actualizado  │
│ Sofía – ventas    ● Piloto automático WhatsApp · IG      10 dic   ⋯  │
│ Soporte           ○ Apagado           —                  02 ago   ⋯  │
└──────────────────────────────────────────────────────────────────────┘

┌ Sofía – ventas ───────────────────────────────── Modo: [Piloto automático ▾] ┐
│ [Personalidad y objetivo] [Conocimiento] [Acciones] [Canales y horario]      │
│ [Probar]                                         (Avanzado: solo Administrador)│
├──────────────────────────────────────────────┬───────────────────────────────┤
│ (contenido de la pestaña)                    │ Probar aquí                   │
│                                              │ [Entrante | Saliente]         │
│                                              │ … chat de prueba sin efectos  │
└──────────────────────────────────────────────┴───────────────────────────────┘
```

| Pestaña | Qué tiene | De dónde sale hoy (sin mover datos) |
|---|---|---|
| **Personalidad y objetivo** | Nombre del bot, personalidad, tono, bienvenida, **objetivo** («agendar», «vender», «calificar y pasar a un asesor») y qué no debe decir | `AgentesIA.nombre_bot`, `personalidad_preset`, `tono` y `mensaje_bienvenida`. El objetivo es texto que se suma al prompt (sin migración) |
| **Conocimiento** | Documentos, enlaces y texto · Preguntas frecuentes (aprobar las pendientes) · Productos y servicios (de Perfil de empresa, solo lectura con enlace) · **Lagunas**: preguntas que no supo responder y que se proponen como FAQ en borrador | `DetalleAgentesAI`, `FaqAgente` (estado y origen), `ProductoIA` y `ServicioIA`. Las lagunas salen del auditor y de `FeedbackMensajeBot` (9 filas) |
| **Acciones** | Interruptores con texto claro: **Pasar a un humano** (con frases: «precio», «asesor»…), **Agendar cita**, **Etiquetar**, **Mover el negocio de etapa**, **Consultar un sistema** (Sistemas conectados), **Tomar pedido / cotizar** | Pedido, producto y cotizar existen. Consultar un sistema = `HerramientaAgente` + `EndpointApiChatbot`. Pasar a humano, agendar, etiquetar y negocio son nuevas sobre `auto_asignar_agente`, `agenda/chatbot_handlers.py`, etiquetas y pipeline |
| **Canales y horario** | En qué cuentas contesta; **modo por cuenta** (Apagado · Sugerir · Piloto automático); quién habla primero (Asistente, Menú del chat o Menú y luego asistente); horario y mensaje fuera de horario; volver a activarse tras N horas | `SesionWhatsApp.agente_ia`, `modo_bot`, `departamentos`, `HorarioAtencion`, `mensaje_fuera_horario` y `horas_reactivar_bot` (los mismos campos de Conexiones) |
| **Probar** | Chat de prueba **sin efectos** (las acciones se simulan y dicen «Esto es lo que pasaría: se asignaría a Rosa, se movería a Calificado») y registros de las últimas conversaciones con costo | `view_chat_agente.py`, `TrazaMensajeIA` y `ConsumoTokenIA` |
| Avanzado (solo perfil Administrador) | Prompt completo, parámetros, memoria, humanización y auditor | Lo de hoy en «Prompt ★» y «Avanzado» |

«Crear asistente» abre los 3 pasos del asistente rápido en un modal: nombre y personalidad, «cuéntanos de tu negocio» y revisar. La IA propone personalidad, objetivo, 5 FAQs y acciones sugeridas como **borrador** con «Esto es lo que pasará». Nada se crea hasta pulsar «Crear».

### 4.3 «Automatizaciones»: el único constructor

```
┌ Automatizaciones ─────────────────────── [Crear con IA] [Desde plantilla] [+ Nueva] ┐
│ [Menús del chat (7)] [Reglas (0)]                                                   │
│ Nombre             Se activa con                 Cuentas    Estado      Último uso  │
│ Menú principal     El cliente escribe            WA Ventas  ● Publicado 03 oct  ⋯   │
│ Pedir reseña       Cita cumplida + 2 horas       —          ○ Borrador  —       ⋯   │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

- **Menús del chat** = los flujos actuales (`DepartamentoChatBot`). Al abrir uno se ve el lienzo de siempre (`/crm/departamentos_chatbots/?action=editor`). La paleta muestra por defecto los 6 pasos básicos (Mensaje, Menú, Pregunta, Horario, Pasar a humano o cola, Fin). Los otros 9 (`http`, `condicional`, `set_variable`, `funcion`, `agenda_turno`, `cta_url`, `ubicacion`, `loop` y «Pasar al asistente») van bajo «Más pasos». No se borra ningún tipo.
- **Reglas** = `Automatizacion` (evento → condiciones → pasos con espera). Se suman:
  - el disparador **«El cliente escribió» (con «contiene»)**;
  - los pasos **Pasar a humano**, **Pausar o activar el asistente**, **Iniciar un menú del chat** y **Mover negocio**.
- **Plantillas** en borrador: Bienvenida con menú, Pasar a humano por frases, Pedir reseña tras la cita, Nutrición 3 toques (reemplaza a Secuencias) y Lead de anuncio. Cada una muestra «Esto es lo que pasará» antes de publicar.

---

## 5. Decisión por módulo

| Módulo actual | Decisión | Datos: qué tablas se quedan o se mueven | Riesgo | Esfuerzo |
|---|---|---|---|---|
| Constructor con IA `/crm/constructor/` | **Sale del menú Asistente IA → tarjeta del Inicio** «Completar mi cuenta con IA». Su parte C2 (bot) pasa a ser «Crear asistente» | `PaqueteConstructor` y `ElementoConstructor` se quedan (0 filas). La URL y el rol siguen | Bajo: 0 uso. Revisar el enlace del puntaje del inicio (`crm/constructor/puntaje.py`) | S |
| Agentes de IA `/crm/entrenamiento/` | **Se queda** como «Asistente», con pestañas nuevas | Todo se queda: `AgentesIA`, `DetalleAgentesAI`, `FaqAgente`, `HerramientaAgente`, `EvaluacionAgente` y `AuditoriaAgenteIA`. Solo se reordena la pantalla | Medio: la vista tiene 2.627 líneas y 70 acciones. Se reusa su despachador; se rehacen plantillas, no lógica | M |
| Crear agente rápido `/crm/entrenamiento/wizard/` | **Se une**: modal «Crear asistente» | Sin tabla propia. La URL redirige a `/crm/entrenamiento/?crear=1` | Bajo | S |
| Conocimiento `/crm/rag/` | **Se borra** (pantalla y menú). El conocimiento vive en Asistente › Conocimiento | `RagColeccion` y `RagFuente` (0 filas) y `SesionWhatsApp.rag_coleccion` (0 cuentas) se quedan sin uso. Se borran en otro lote solo si el dueño lo pide. La URL redirige al Asistente | Muy bajo: 0 filas y nadie lo lee | S |
| Conexiones API `/crm/endpoints_api/` | **Se une**: Asistente › Acciones › «Sistemas conectados» (biblioteca compartida con los menús) | `EndpointApiChatbot` y `CredencialApiChatbot` se quedan; los 20 pasos `http` siguen apuntando igual. Nuevo (migración que autoriza el dueño): `HerramientaAgente.endpoint` opcional, para que una acción del asistente use el mismo endpoint y la misma credencial. Las 9 herramientas actuales siguen con su URL | Medio: los secretos nunca salen de la vista (regla actual). Probar con los 4 flujos que llaman APIs | M |
| Flujos de chatbot `/crm/departamentos_chatbots/` | **Se une** a Automatizaciones › «Menús del chat». El editor queda igual; la paleta se simplifica | Todo se queda: `DepartamentoChatBot`, `OpcionDepartamentoChatBot`, `ConexionNodoChatbot`, `EstadoFlujoChatbot` y `VersionFlujoChatbot`. Los `id` no cambian (los botones de Meta y los estados en curso siguen) | Bajo-medio: el único con uso real. Las cuentas 37 y 39 siguen con su flujo | M |
| Automatizaciones `/automatizacion/` | **Se queda** como única entrada de reglas y flujos | `Automatizacion` y sus tablas (0 filas). Pasos y disparadores nuevos sin cambiar las tablas (son `choices` y JSON) | Bajo: 0 filas. El alcance por dueño ya está corregido (`automatizacion/motor.py:140-176`) | M-L |
| (Secuencias, oculta) | Se retira con la plantilla «Nutrición» | `SecuenciaWhatsApp` (0 filas) se queda | Muy bajo | S |

**Nada se pierde:** no se borra ninguna fila ni tabla y no se apaga ningún `Modulo`. Las URL viejas responden con redirección y se marca a cuál pestaña van.

---

## 6. El motor en un solo camino

Hoy:
- el modo de la cuenta (`modo_bot`, cuatro valores) se decide en Conexiones;
- la pausa vive en dos lugares (`ConversacionWhatsApp.ai_activo` y `EstadoFlujoChatbot.en_handoff`);
- hay un menú viejo (`estado_mensaje`) que todavía responde;
- el saludo sale antes de mirar el modo;
- la IA no puede pasar a humano.

Propuesta:

```mermaid
flowchart LR
  M[Mensaje entrante<br/>WA · IG · FB · TikTok · web] --> R[Guardar y emitir<br/>«el cliente escribió» → Reglas]
  R --> Q{¿Quién atiende?<br/>una sola función}
  Q -->|humano| H0[Solo bandeja]
  Q -->|modo Apagado| H0
  Q -->|menú en curso o<br/>la cuenta empieza con menú| F[Menú del chat]
  Q -->|asistente| A[Asistente<br/>conocimiento + acciones]
  F -->|paso «Pasar al asistente»| A
  F -->|paso «Pasar a humano»| P[pasar_a_humano]
  A -->|acción «Pasar a humano»,<br/>frase, tope de consumo| P
  A -->|modo Sugerir| S[Borrador en el redactor<br/>del asesor: lo envía o lo edita]
  P --> H[Asigna (solo si no tiene) · pausa bot ·<br/>avisa al asesor y al cliente]
  H -->|botón «Devolver al bot»<br/>o N horas sin asesor| D[devolver_al_bot] --> Q
```

Piezas:
1. **`quien_atiende(conversacion)`**: una sola función que lee la cuenta (modo y quién habla primero) y la conversación (pausa y menú en curso). La usan el webhook, la barra «Quién atiende» de la bandeja y las trazas. Reemplaza las ramas de `procesar_mensaje.py:927-995`.
2. **`pasar_a_humano(conversacion, motivo)`**: envuelve `auto_asignar_agente` (`crm/helpers_asignacion.py:499`). Asigna solo si no hay asesor; si no hay nadie, avisa al cliente en vez de quedar en silencio. Pausa los dos indicadores y guarda el motivo. La llaman el paso del menú, la acción del asistente, las frases, el tope de consumo y las reglas.
3. **`devolver_al_bot(conversacion)`**: el único que reactiva. Pone `ai_activo=True` y llama a `liberar_handoff` (`crm/motor_flujo_chatbot.py:2188`). Lo usan el botón, la reapertura y la reactivación por horas.
4. **Modos** por cuenta:

   | Modo | Valor de hoy | Qué cambia |
   |---|---|---|
   | Apagado | `ninguno` | — |
   | Piloto automático | `ia`, `tradicional` o `hibrido`, según quién habla primero | — |
   | **Sugerir** | Nuevo | Campo nuevo `SesionWhatsApp.solo_sugerir` (booleano, por defecto falso; migración que autoriza el dueño). La respuesta de la IA va al redactor del asesor y no al cliente. Es la regla del dueño, «la IA propone y la persona acepta», aplicada al chat |

5. **Se retira** el menú viejo de departamentos (`procesar_mensaje.py:1345-1433`) y el saludo pasa a ir después de decidir quién atiende.
6. El chat web (`crm/chat_widget.py`) entra por el mismo `quien_atiende` cuando el lote 6 esté listo.

---

## 7. Lotes (uno activo a la vez)

| Lote | Qué | Esfuerzo | Depende de | Aceptación (se comprueba, no se marca) |
|---|---|---|---|---|
| **0. Limpieza del motor** | Retirar el menú viejo `estado_mensaje`; saludo después del modo; borrar plantillas muertas del editor (`diagrama.html`, `form_change.html`, `_diagrama_node.html`); pruebas aisladas (Redis falso) | S | — | Prueba: con `modo_bot=ninguno` no sale saludo; con el bot pausado no responde nada; los 7 flujos siguen pasando sus pruebas (`crm/test_*flujo*`, `test_borrador_flujo.py`) |
| **1. Dos puertas** | Pantalla «Automatizaciones» con pestañas «Menús del chat» y «Reglas»; lista de asistentes estilo GHL (Modo, Canales, Actualizado); redirecciones de `wizard/`, `rag/` y `endpoints_api/`; script de menú con vista previa, `--aplicar` y respaldo (quita 5 módulos de la sección 69, no de los roles); tarjeta del constructor en el Inicio | M | Lote del dueño «menú sin ocultas» | La sección Asistente IA muestra 2 entradas para Cliente y Administrador; las 5 URL viejas abren su pestaña o redirigen (prueba por URL); ningún `Modulo` cambia de `status` (consulta antes y después); captura 1440 y 390 aprobada por el dueño |
| **2. Asistente en una pantalla** | Pestañas Personalidad y objetivo · Conocimiento · Acciones · Canales y horario · Probar, con el panel «Probar aquí» al lado; Avanzado solo para el perfil Administrador; «Crear asistente» en modal con borrador de IA y «Esto es lo que pasará»; sin jerga («Prompt ★», «Docs/API ext/Tools») | M | 1 | Los 11 agentes abren con sus 40 fuentes, 45 FAQs y 9 herramientas (conteo antes y después igual); el perfil Normal no ve prompt, modelo, clave ni tokens (prueba de HTML); crear un asistente no escribe nada hasta «Crear» |
| **3. Canales y modos** | La pestaña Canales y horario escribe en los campos de la cuenta; Conexiones muestra «Responde: Sofía (Piloto automático)» con enlace; modo **Sugerir** (migración `solo_sugerir` + borrador en el redactor) | M | 2 | Cambiar el modo en el asistente se ve igual en Conexiones; con Sugerir no sale ningún mensaje al cliente y el asesor ve el borrador (prueba con servicio de envío falso); las 3 cuentas en `ia` sin agente muestran el aviso «Sin asistente: no responde» |
| **4. Acciones y Sistemas conectados** | `pasar_a_humano` y `devolver_al_bot` únicos; acciones del asistente: pasar a humano (con frases), agendar, etiquetar y mover negocio; «Sistemas conectados» = endpoints compartidos (migración `HerramientaAgente.endpoint`); en Probar las acciones se simulan | M | 2 | Prueba: la IA pide humano → asigna solo si no hay asesor, pausa los dos indicadores y avisa; sin asesores, el cliente recibe el aviso; `devolver_al_bot` limpia `en_handoff`; los 20 pasos `http` siguen respondiendo igual (prueba con HTTP falso); Probar no crea contactos ni conversaciones (`test_prueba_sin_efectos.py`) |
| **5. Conocimiento con lagunas** | Pestaña Conocimiento: fuentes, FAQs con aprobar o descartar, productos de solo lectura, **Lagunas** (preguntas sin respuesta → FAQ en borrador); retirar la pantalla `/crm/rag/` | M | 2 | Aprobar una laguna crea una FAQ solo tras aceptar; las 20 FAQs pendientes se ven y se pueden aprobar; `/crm/rag/` redirige; las tablas RAG siguen en 0 sin cambios |
| **6. Motor en un camino** | `quien_atiende()` en el webhook, la bandeja y las trazas; barra «Quién atiende y por qué» en el chat; chat web por el mismo camino | M-L | 0, 3, 4 | Las pruebas de `whatsapp/test_*` y `crm/test_*flujo*` siguen pasando; matriz de pruebas modo × pausa × menú en curso con resultado esperado por celda; trazas con la etapa `quien_atiende` |
| **7. Reglas útiles** | Disparador «El cliente escribió (contiene)»; pasos Pasar a humano, Pausar o activar el asistente, Iniciar menú y Mover negocio; paleta de 6 pasos básicos + «Más pasos»; 5 plantillas en borrador; retirar Secuencias | M-L | 1, 4 | Cada plantilla se crea en borrador y muestra «Esto es lo que pasará»; una regla de un cliente nunca corre con datos de otro (prueba de dos dueños); ejecución sin duplicados |

Cada lote se arma en staging, pasa `scripts/validar_estructura.py`, lleva capturas antes y después y se aplica solo con la aprobación del dueño. Las migraciones (`solo_sugerir` y `HerramientaAgente.endpoint`) se esbozan en el lote y las crea o autoriza el dueño.

---

## 8. Reglas del dueño que respeta la propuesta

- **La IA propone y la persona acepta**: crear asistente, lagunas → FAQ, plantillas de reglas y el modo Sugerir. Todo es un borrador con «Esto es lo que pasará».
- **Menú y acceso solo desde tablas**: se mueven módulos entre `ModuloGrupo` y `GroupModulo` con un script con vista previa y respaldo; no hay listas en el código.
- **Borrado lógico**: ninguna fila se borra; las pantallas retiradas redirigen.
- **Pestañas de la plantilla original** para pantallas con muchos bloques; botones rellenos (azul, gris y rojo); interfaz compacta.
- **Un lote activo a la vez** y pruebas sin el Redis real.

---

## 9. Preguntas para el dueño (con recomendación)

1. **¿La entrada se llama «Asistente» o «Agente de IA»?** Recomiendo «Asistente»: es más claro para un dueño de negocio y no choca con «agentes de contenido» de Mi marca.
2. **¿La entrada única de reglas es `/automatizacion/` o `/crm/departamentos_chatbots/`?** Recomiendo `/automatizacion/` (nombre corto y como GHL); el lienzo sigue en su URL.
3. **¿El modo Sugerir entra en el lote 3 o después?** Recomiendo en el lote 3: es la forma más segura de volver a encender la IA en cuentas reales.
4. **¿Las 3 cuentas en `ia` sin asistente (Messenger, Instagram y TikTok) se pasan a Apagado?** Recomiendo mostrarles el aviso y que el dueño elija; hoy no responden nada.
5. **¿Se borran algún día las tablas RAG vacías?** Recomiendo dejarlas hasta que el dueño lo pida; no estorban.

---

## 10. Evidencia y lo que no se comprobó

- Conteos: `SELECT count(*)` y `max(fecha)` sobre `crm_agentesia`, `crm_detalleagentesai`, `crm_faqagente`, `crm_herramientaagente`, `crm_logherramientaagente`, `crm_ragcoleccion`, `crm_ragfuente`, `crm_endpointapichatbot`, `crm_credencialapichatbot`, `crm_departamentochatbot`, `crm_opciondepartamentochatbot`, `crm_estadoflujochatbot`, `crm_versionflujochatbot`, `automatizacion_*`, `crm_paqueteconstructor`, `crm_consumotokenia`, `whatsapp_sesionwhatsapp`, `whatsapp_conversacionwhatsapp` y `seguridad_modulo*` (10-dic-2026). No se leyeron columnas con secretos.
- Desde el estudio del 5-dic ya están corregidos:
  - el alcance por dueño de `disparar` (`automatizacion/motor.py:140-176`);
  - «asignar asesor» con `auto_asignar_agente` (`motor.py:279-280`);
  - el modo híbrido corre el flujo (`crm/motor_flujo_chatbot.py:120`);
  - el asistente rápido ya no pide clave al cliente (`crm/view_agente_wizard.py`, docstring).
- Siguen pendientes:
  - el menú viejo `estado_mensaje`;
  - el saludo antes del modo;
  - la IA sin acción para pasar a humano;
  - las plantillas muertas del editor.
- No se comprobó: el comportamiento en la pantalla (no se abrió el navegador), qué cliente es dueño de cada flujo (`usuario_creacion_id` está vacío en los 7 vivos) y si las cuentas 37 y 39 se volverán a encender.
