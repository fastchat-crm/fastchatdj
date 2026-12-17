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

---

## 11. Lote 0: hecho (10-dic-2026)

Limpieza del motor, sin migraciones. Pendiente de reinicio para que corra en producción (ver «Reinicio»).

| Qué | Dónde | Cómo se comprueba |
|---|---|---|
| **Saludo después de decidir quién atiende.** `_bot_atiende = modo_bot != 'ninguno' and ai_activo`. El saludo (`mensaje_bienvenida`) y el aviso «Recibimos tu imagen…» salen solo si el bot atiende; el reclamo atómico de `bienvenida_enviado` también, así el saludo sale en el primer mensaje que el bot contesta | `whatsapp/procesar_mensaje.py:783-806` | `SaludoDespuesDelModo`: con `ninguno` no sale nada y `bienvenida_enviado` queda en falso; con el bot pausado no sale nada en `tradicional`, `hibrido` ni `ia`, ni el aviso de la imagen; con el bot activo saluda una vez y sigue el flujo; en `ia` sin asistente sigue saludando como antes |
| **Bot pausado = nadie contesta, en cualquier modo.** La comprobación de `ai_activo` sale de la rama de flujos y vale para todos los modos (traza `motor_flujo_pausado`) | `procesar_mensaje.py:949-960` | ídem |
| **Menú viejo de departamentos retirado** (`estado_mensaje`: `MENU_DEPARTAMENTOS`, `DEPARTAMENTO_ESCOGIDO`, `OPCION_ESCOGIDA`). Contestaba en modo `ia` cuando la IA no atendía (sin asistente o con el bot pausado) y la cuenta tenía departamentos. En la base solo lo usaba la cuenta 9 (QR, borrada); 2.003 conversaciones tienen el valor por defecto y 1 quedó en `DEPARTAMENTO_ESCOGIDO`. El campo sigue en el modelo (sin migración); ningún código lo lee | `procesar_mensaje.py` (bloque de 90 líneas e imports `Window`, `RowNumber`, `get_numero_emoji_ws`) | `MenuViejoRetirado`: en `ia` con departamentos, pausado o sin asistente, no sale ningún menú; el archivo ya no contiene `estado_mensaje` |
| **Plantillas muertas del editor borradas**: `diagrama.html`, `_diagrama_node.html` y `form_change.html`. Nadie las usa en HEAD ni en el código que corre: `action=diagrama` redirige al editor desde el 27-may (`fe5a1f15`) y `form_change.html` dejó de usarse en abril; los servicios se reiniciaron el 10-dic | `templates/crm/departamento_chatbots/` | `grep` sin referencias (solo se incluían entre ellas) |
| Pruebas aisladas | `whatsapp/test_quien_atiende_lote0.py` | Redis falso (`estado_compartido._conexion`), envíos simulados (ni Node ni Graph), SQLite en memoria |

**Aceptación.** Las pruebas de los 7 flujos y del webhook pasan antes y después del cambio con el mismo resultado
(ver «Pruebas» al final de la sección 12).

**Reinicio.** Cambiaron `whatsapp/procesar_mensaje.py`, `whatsapp/webhook_baileys_view.py` y
`crm/motor_flujo_chatbot.py`: hace falta reiniciar gunicorn (webhooks), daphne y el proceso
`cron_jobs/reanudar_flujos.py` (corre desde el 1-dic e importa el motor). Borrar las plantillas no necesita reinicio.

---

## 12. Paridad WhatsApp QR (Baileys) con WhatsApp Meta

Pedido del dueño (10-dic): WhatsApp por QR debe comportarse igual que WhatsApp Meta (mismo bot, menús, leads al
embudo y seguimientos), como «Conversa», que el instituto usó un año sin Meta y con la que vende.

**Uso real (consulta de solo lectura, 10-dic):** hay 23 cuentas `baileys` y **todas están borradas** (`status=False`);
ninguna viva. La última conversación por QR es del 2026-03-25 (cuenta 3, 365 conversaciones). Las cuentas vivas son 2
de WhatsApp Meta (37 y 39, `tradicional`, apagadas) y 5 de Messenger, Instagram y TikTok en `ia` sin asistente. La
paridad es para las cuentas QR que se conecten de nuevo.

**Recorrido:** los dos webhooks traducen al mismo formato interno y llaman a `process_incoming_message`
(`whatsapp/webhook_baileys_view.py:661` y `whatsapp/meta_webhook_view.py`). Desde ahí el camino es uno solo: contacto,
conversación, mensaje, modo, flujo o IA, envío por `get_whatsapp_service(sesion)` y pase a humano. Las únicas ramas por
proveedor del motor de flujos son los envíos interactivos (`es_meta`).

| Paso | Meta | QR (Baileys) | Brecha |
|---|---|---|---|
| Entrada y autenticación | Firma de Meta, `EventoMetaRecibido`, traductor a formato interno | `exigir_clave_node`; los chats `@lid` usan el teléfono real (`_resolver_lid`, `webhook_baileys_view.py:102`) | Ninguna |
| Contacto, conversación, mensaje, duplicados | `_process_incoming_message` (candado en Redis + BD) | El mismo | Ninguna |
| Nombre del contacto | `pushName` | `pushName` o la libreta del teléfono (`ConfigBaileys.contacts_list`) | Ninguna |
| Saludo, modo y pausa | Comunes | Comunes | **Arreglada en el lote 0** (ver sección 11) |
| Menú del flujo | Botones (≤3) o lista (≤10); la respuesta trae `_boton_id` (`meta_webhook_view.py:547`) | Texto numerado (`enviar_menu_interactivo`); responde con el número o el texto, sin tildes ni mayúsculas (`motor_flujo_chatbot.py`, pases 1 y 2 del menú) | **Arreglada:** el motor cortaba el título de cada opción a 24 letras (límite de Meta) también en QR, donde el menú es texto («Información de matrículas 2…»). Ahora pasa el título completo (`motor_flujo_chatbot.py:1471`); Meta lo acorta al enviar con `titulo_boton_interactivo` (20 en botones, 24 en listas, quitando primero los emojis) |
| Botón con enlace (`cta_url`) | Botón interactivo | Texto + enlace | Ninguna (es lo que permite QR) |
| Pasos Mensaje, Captura, Horario, Cola, Fin, http, espera | Mismo motor | Mismo motor | Ninguna. Prueba `MismoMenuPorQRyMeta`: el mismo flujo, por QR y por Meta, llega al mismo paso al responder «2» |
| Grupos | No existen en la API de Meta | Llegaban al bot: `Contacto.save()` guarda el id del grupo como teléfono (`<id>@s.whatsapp.net`), así que el flujo o la IA contestaban a un número que no existe, gastando tokens (y Node no envía a grupos: `ANTIBAN_PERMITIR_GRUPOS=false`) | **Arreglada:** el mensaje del grupo queda en la bandeja y el bot no contesta (`procesar_mensaje.py:708`, traza `grupo_sin_respuesta_del_bot`) |
| Multimedia y audio | `descargar_media` + `sync_transcribe_audio` (`meta/whatsapp.py:679`) | Node manda el archivo; `sync_transcribe_audio` (`whatsapp/services.py:300`) | Ninguna |
| Asistente de IA | Pipeline común; envío y «escribiendo…» con el mismo servicio | El mismo | Ninguna |
| Pase a humano, asignación y aviso al asesor | `auto_asignar_agente`; aviso por WhatsApp al asesor | El mismo; arma el JID `@s.whatsapp.net` para QR (`crm/helpers_asignacion.py:335`) | Ninguna |
| El asesor contesta desde la bandeja | Pausa el bot (`view_conversaciones.py:907`) | Igual | Ninguna |
| **El asesor contesta desde el teléfono** | Solo en coexistencia: `_procesar_eco_smb` guarda el mensaje y **no pausa** el bot | `process_sent_message` guarda el mensaje y **no pausa** el bot | **Arreglada en el lote QR-1 (§14).** Antes: Con QR es lo normal: el asesor contesta desde su celular y el bot sigue hablando encima. No se arregla aquí porque Node manda por el mismo camino los ecos de lo que envía la plataforma: pausar por cualquier `fromMe` apagaría el bot con su propio eco |
| Origen del anuncio (Click to WhatsApp) | `_referral` → `origen_campana` y CAPI (`meta_webhook_view.py:558`) | Node no reenvía `contextInfo.externalAdReply`; Django no lo lee | **Abierta (lote QR-2)** |
| Ventana de 24 h y plantillas | Solo Meta (`funcionesWhatsappConversacion.py:204`, `capacidades.py`) | No aplica: texto libre siempre | Ninguna (correcto así) |
| Secuencias | `ejecutar_secuencias.py` con espera de 6 h si la ventana venció | Además espera si la cuenta está en pausa o sin conexión | Ninguna |
| Mensajes programados, reconexión, despedida, recordatorios de turnos, automatizaciones (`_accion_enviar_whatsapp`), reanudar esperas del flujo | Sin ramas por proveedor | Igual | Ninguna |
| Embudo de ventas (tarjeta) | Ninguna conversación de WhatsApp crea tarjeta sola: solo a mano (`view_pipeline.py:186`), API (`api_rest.py:267`), notas (`notas_actividades.py:151`) y el chat web (`crm/lead_panel.py`) | Igual | Igual en los dos. Lo que pide el dueño («leads al embudo») falta en ambos: va en los lotes 4 y 7 (acción «Mover negocio» y regla «conversación nueva → tarjeta en Nuevo lead») |
| Ajustes de la cuenta (modo, asistente, departamentos, saludo, horario, reactivar tras N horas) | Mismo formulario y `_accion_editar` (`view_sesiones.py:503`) | Igual | Ninguna |
| «Probar bot» | `motor_simulado.py` usa la cuenta real: simula botones | Simula el menú en texto | Ninguna |
| Conexión de la cuenta | Token | QR, alertas de desconexión, `reconectar_sesiones.py`, límite de envíos de Node con aviso al cliente | Propio de cada proveedor |
| Registro | — | `process_sent_message` imprimía en el log del servicio cada mensaje saliente completo (texto y archivo en base64) | **Arreglada:** se quitó el `print` (`webhook_baileys_view.py:711`) |

**Lotes propuestos para lo abierto** (uno activo a la vez, en este orden):

| Lote | Qué | Esfuerzo | Aceptación |
|---|---|---|---|
| **QR-1. El asesor contesta desde el teléfono** | Node marca el origen del saliente (`origen: 'plataforma'` en lo que sale por su API, `'telefono'` en lo que el celular escribe) en los eventos `message`/`message_sent`; Django pausa el bot (`ai_activo=False`, como la bandeja) solo con `telefono`. Lo mismo para el eco de coexistencia de Meta | S-M (Node + Django, reinicio de los dos) | Prueba con eventos falsos: el eco de un envío del bot no pausa; un mensaje escrito en el teléfono pausa y queda la traza; `horas_reactivar_bot` lo devuelve al bot |
| **QR-2. Origen del anuncio por QR** | Node reenvía `contextInfo.externalAdReply` (URL, `sourceId`, `ctwaClid`) como `_referral`; Django reusa `origen_campana.desde_referral` (sin CAPI, que es de Meta) | S | Prueba: un entrante con `externalAdReply` deja el origen de campaña en la conversación; sin él no cambia nada |

**Pruebas** (`DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py …`):
- Antes del cambio (HEAD `8ddb715b`): `crm.test_arreglos_flujo_l0 crm.test_borrador_flujo crm.test_esperas_flujo
  crm.test_flujo_cola crm.test_flujo_horario whatsapp.test_candados_compartidos crm.test_ia_webhook_plataforma
  crm.test_errores_ia whatsapp.test_acuses_sociales whatsapp.test_menu_bienvenida` → `Ran 310 tests`, `OK (skipped=1)`.
- Después, en una sola corrida: los mismos módulos + `whatsapp.test_quien_atiende_lote0` (12 pruebas nuevas) +
  `whatsapp.test_bandeja_pausadas whatsapp.test_ventana_social core.test_red_segura crm.test_probar_editor
  crm.test_endpoints_api_dueno crm.test_prueba_sin_efectos seguridad.test_xss_notificaciones` → `Ran 480 tests`,
  `OK (skipped=1)`.

---

## 13. Lote 1 «Dos puertas»: hecho (10-dic-2026)

Decisiones del dueño (10-dic): la entrada se llama **«Asistente»**; la única entrada de reglas es
**Automatizaciones** (`/automatizacion/`) con las pestañas «Menús del chat» y «Reglas». Sin migraciones.

**Lo que ve el dueño**

| Pantalla | Qué cambia |
|---|---|
| **Asistente** (`/crm/entrenamiento/`) | Título «Asistente». Pestañas **Asistentes · Sistemas conectados** con su total. Lista estilo GHL con **Nombre · Modo · Canales · Actualizado · Acciones** (Editar, Probar y ⋯ con las acciones de antes). Botones «Crear asistente» (el asistente guiado) y «En blanco». En celular cada asistente es un bloque con sus rótulos; sin scroll horizontal |
| Modo y canales | `crm/funciones_asistente.canales_y_modo`: un canal por cuenta viva con ese asistente y lo que hace ahí («Responde el asistente» en `ia`, «Menú del chat y luego el asistente» en `hibrido`, «Atiende el menú del chat» en `tradicional`, «Bot apagado» en `ninguno`, «Cuenta en pausa» si `activo=False`). **Piloto automático** si contesta en al menos una cuenta encendida; si no, **Apagado**. Solo lee: el modo se sigue cambiando en Conexiones hasta el lote 3. En producción hoy los 11 agentes salen «Apagado» (la única cuenta viva con agente, la 39, está en `tradicional` y apagada) |
| **Sistemas conectados** (`/crm/endpoints_api/`) | La pantalla de endpoints y credenciales de siempre, en su URL, como segunda pestaña del Asistente |
| **Automatizaciones** (`/automatizacion/`) | Pestañas **Menús del chat · Reglas** con su total. La pestaña Reglas es la pantalla de antes («Reglas» en su cabecera) |
| **Menús del chat** (`/crm/departamentos_chatbots/`) | La lista de flujos de siempre, con el título «Automatizaciones» y el botón «Nuevo menú del chat». El lienzo y el resto de acciones siguen en su URL (los botones de Meta y los estados en curso no cambian) |
| **Inicio** | Dentro de «Tu configuración», la tarjeta **«Completar mi cuenta con IA»** → `/crm/constructor/`, solo si el rol tiene el Constructor (`crm/constructor/puntaje.puntaje_del_inicio`, clave `constructor`) |
| `/crm/rag/` | Abrirla redirige a `/crm/entrenamiento/` (0 colecciones; el chat no la lee). Las acciones por POST siguen respondiendo. `templates/crm/rag/listado.html` quedó sin uso y se borró en el lote 9 (14-dic-2026) |
| `/crm/entrenamiento/wizard/` | Sigue abriendo, titulado «Crear asistente», desde el botón del Asistente. **No redirige todavía:** el modal «Crear asistente» es del lote 2; redirigir ahora dejaría sin la creación guiada (y `crm/test_aislamiento_clientes.py` prueba la página) |

Cada pestaña sale solo si el rol puede abrir su URL (`seguridad.redes.puede_abrir_ruta`, las tablas de Seguridad), y la
activa siempre. Las pestañas son enlaces entre las pantallas de siempre (`templates/crm/_pestanas_seccion.html`,
`static/css/crm/asistente.css`): ninguna pantalla cambia de URL ni de permiso.

**Menú (solo por tablas, lo corre el dueño).** `scripts/menu_asistente_dos_puertas.py` quita de la sección «Asistente
IA» (id 69) Constructor con IA, Crear agente (rápido), Conocimiento, Conexiones con otros sistemas (API) y Flujos de
chatbot, y renombra `/crm/entrenamiento/` a «Asistente». No toca roles (`GroupModulo`) ni `Modulo.status`, ni las
secciones inactivas. Por defecto solo muestra el plan; `--aplicar` respalda a `/home/fastchat/respaldos/menu/` y
aplica en una transacción; `--revertir RESPALDO` lo deja como estaba. Vista previa contra producción (10-dic, sesión de
solo lectura):

```
Salen de la sección: Constructor con IA (217), Crear agente (rápido) (126), Conocimiento (161),
  Conexiones con otros sistemas (API) (127), Flujos de chatbot (129).
Nombre de /crm/entrenamiento/: «Agentes de IA» -> «Asistente».
Administrador: Constructor con IA, Agentes de IA, Crear agente (rápido), Conocimiento, Conexiones con otros sistemas (API), Flujos de chatbot, Automatizaciones
            -> Asistente, Automatizaciones
Asesores: Constructor con IA -> —        (sigue con el permiso: la abre desde la tarjeta del Inicio)
Cliente: (igual que Administrador) -> Asistente, Automatizaciones
```

Para que el nombre lo decida la tabla se quitó `/crm/entrenamiento/` de `etapas.RENOMBRES_MENU` (el código lo pintaba
«Agentes de IA» por encima de `Modulo.nombre`). Hasta correr el script el menú sigue diciendo «Agentes de IA», que es el
nombre guardado hoy. `seed_modulos` (instalaciones nuevas) no se tocó: choca con el lote del dueño «menú sin ocultas»
(`wip/menu-sin-ocultas`), que reescribe esa sección; se alinea al integrar ese lote.

**Pendiente o fuera de este lote**
- El menú lateral no marca «Automatizaciones» en Menús del chat ni «Asistente» en Sistemas conectados (no hay entrada
  que cubra esas URL). Si el dueño lo quiere, va con la regla de pestañas del menú (como Contactos).
- El título de Sistemas conectados sigue siendo «Conexiones con otros sistemas (API)» (`etapas.NOMBRES_MENU`); cambia en
  el lote 4, cuando la biblioteca pase a Asistente › Acciones.
- La guía del CRM e IA (`whatsapp/view_centro.py`) sigue nombrando «Agentes de IA» y «Crear agente guiado».

**Comando para el dueño** (desde `/home/fastchat/fastchatdj`, con el venv):

```
venv/bin/python scripts/menu_asistente_dos_puertas.py            # vista previa
venv/bin/python scripts/menu_asistente_dos_puertas.py --aplicar  # aplica con respaldo
```

**Reinicio:** cambian vistas y `seguridad/etapas.py` (gunicorn y daphne); las plantillas y el CSS no lo necesitan.

**Pruebas:** `crm/test_asistente_dos_puertas.py` (modo y canales, pestañas por rol, las URL que salen del menú, tarjeta
del Inicio, script con vista previa, aplicar y revertir sin tocar roles ni `status`). Corridas (SQLite en memoria):
- `crm.test_asistente_dos_puertas seguridad.test_menu_corto scripts.test_menu_corto crm.test_constructor_puntaje
  automatizacion.test_listado automatizacion.test_dueno crm.test_aislamiento_clientes seguridad.test_perfil_administrador
  crm.test_endpoints_api_dueno seguridad.test_arbol_modulos` → `Ran 218 tests`, `OK`.
- 27 módulos más que tocan el menú, el inicio, los flujos y el editor → `Ran 610 tests`, 20 fallas y 4 errores en
  `scripts.test_crear_grupo_cliente`, `scripts.test_reagrupar_menu_por_tipo`, `seguridad.test_cierre_menores_2`,
  `seguridad.test_menu_por_tipo` y `seguridad.test_menu_redes`: **los mismos 24 con el `seguridad/etapas.py` de HEAD**
  (comparación de nombres idéntica), así que vienen de antes; y `core.test_estructura` por los `print(` de
  `docs/posteos-ia/app/` (archivos sin seguimiento de otro trabajo).

---

## 14. Lote QR-1 «El asesor contesta desde el teléfono»: hecho (11-dic-2026)

**Qué cambia para el asesor.** Si contesta a un cliente desde su celular (WhatsApp por QR) o desde la app de WhatsApp
Business (Meta en coexistencia), el bot de esa conversación se pausa solo, igual que cuando contesta desde la bandeja:
el bot deja de hablar encima. En las trazas queda «El asesor contestó desde el teléfono». El menú del chat que estaba
en curso queda en manos del asesor (`en_handoff`); cuando el bot vuelve, empieza de nuevo. Vuelve con el botón Bot de
la bandeja, al reabrir una conversación «resuelta» o tras `horas_reactivar_bot` horas sin mensajes (contadas desde el
último, también el del asesor). Lo que envía la plataforma (bot, bandeja, campañas, secuencias) nunca pausa.

**Cómo se distingue.**
- Node (`fastchatnj/src/services/whatsappService.js`): Baileys emite lo que sale por su API como `append`, que Node no
  reenvía; lo escrito en el teléfono u otro dispositivo vinculado llega como `notify` con `fromMe`. Node agrega
  `origen` a esos eventos `message` (`origenDelMensaje`: `plataforma` si el id está en `enviadosRecientes`, si no
  `telefono`) y `origen: 'plataforma'` a `message_sent`. Documentado en `fastchatnj/README.md`.
- Django: `whatsapp/webhook_baileys_view.process_sent_message` pausa solo con `origen == 'telefono'`; **un Node sin el
  campo no pausa nada** (comportamiento de antes). Un saliente ya guardado (eco de lo enviado por la plataforma) sale
  antes por el control de duplicados.
- Meta: `smb_message_echoes` solo trae lo que el negocio escribe en la app de WhatsApp Business (lo enviado por la API
  no llega como eco, y si su id ya está guardado se descarta), así que `_procesar_eco_smb` pausa en cada eco nuevo.
- Lógica en `whatsapp/funciones_atencion.py` (`pausar_por_respuesta_del_telefono`), usada por los dos.

**Reinicio.** Django: gunicorn y daphne (`systemctl restart fastchatdj fastchatdjdaphne`). Node (servicio systemd
`fastchatnj`, `ExecStart=node /home/fastchat/fastchatnj/index.js`; no usa pm2): `systemctl restart fastchatnj`. Los tres de una vez,
con comprobación: `./reiniciar_servicios.sh` (como root, desde `/home/fastchat/fastchatdj`). El orden da igual: Django ya entiende el campo y lo ignora si falta; Node nuevo con Django viejo solo manda un campo de más. Al
reiniciar Node las cuentas QR se reconectan con su sesión guardada (sin QR nuevo) y `enviadosRecientes` empieza vacío,
lo que no cambia el origen de nada (lo enviado por la API no pasa por `notify`). Hoy no hay cuentas QR vivas.

**Pruebas:** `whatsapp/test_respuesta_desde_telefono.py` (8): `telefono` pausa y marca el menú; un segundo mensaje no
repite la traza; `plataforma` y Node sin `origen` no pausan; el eco de un mensaje ya guardado no pausa; sin menú solo
pausa; el cliente escribe enseguida y nadie automático contesta; tras `horas_reactivar_bot` vuelve el bot y se libera
el menú; el eco de la app de Meta pausa una sola vez. Node no tiene pruebas (`node --check` sin errores).


---

## 15. Lote 2 «El asistente en una pantalla»: hecho (11-dic-2026)

Sin migraciones. Ningún dato cambia: en producción siguen 11 asistentes, 40 fuentes, 45 preguntas frecuentes (20
pendientes) y 9 herramientas (consulta de solo lectura del 11-dic); el lote solo cambia pantallas y lo que se guarda
al editar.

**Lo que ve el dueño**

| Dónde | Qué |
|---|---|
| Lista del Asistente | «Crear asistente» abre una ventana de dos pasos. 1) Nombre y «Cuéntanos de tu negocio»; «Proponer con IA» o «Completar a mano». 2) Revisar la propuesta: nombre con el que se presenta, personalidad, objetivo, bienvenida y hasta 5 preguntas frecuentes (editar, quitar, agregar) y **«Esto es lo que pasará»**, al día con cada cambio. **Nada se guarda hasta «Crear asistente»**; entonces se crea el asistente y sus preguntas quedan **pendientes** de aprobar en Conocimiento. No contesta en ninguna cuenta hasta elegirlo. En el perfil Normal el menú ⋯ ofrece Editar, Probar, Duplicar y Eliminar; Procesar, Ver contexto, Inspeccionar RAG, Reprocesar RAG y Evaluar quedan para el perfil Administrador |
| `/crm/entrenamiento/wizard/` | Redirige a `/crm/entrenamiento/?crear=1`, que abre la ventana. El POST del asistente guiado sigue respondiendo. `crm/templates/crm/entrenamiento/agente/wizard.html` quedó sin uso y se borró en el lote 9 (14-dic-2026) |
| Editor del asistente | Pestañas **Personalidad y objetivo** (nombre, **objetivo** = `AgentesIA.descripcion`, que el prompt ya usa como `{descripcion_agente}`, y las personalidades, que estaban ocultas desde julio) · **Conocimiento** (documentos y, debajo, **Preguntas frecuentes** con aprobar y descartar; el número de la pestaña son las pendientes) · **Acciones** (las herramientas de siempre) · **Canales y horario** (cada cuenta con el asistente, qué hace ahí y su modo; se cambian en Conexión de redes sociales hasta el lote 3). Al lado, **«Probar aquí»**: la conversación de prueba de siempre (`/crm/entrenamiento/chat/<id>/`, ahora también `?action=historial` en JSON), sin salir del editor; debajo del formulario en el celular |
| Perfil Administrador | Además, **Prompt** y **Avanzado** (parámetros, memoria, humanización), y la clave y el modelo |

**El perfil Normal no ve ni cambia** el prompt, el modelo, la clave, los parámetros ni el auditor: la pantalla no los
pinta (tampoco las pestañas viejas ocultas de cierre y auditor) y, al guardar, `crm/funciones_asistente.ajustar_formulario_asistente`
saca del formulario esos campos (el asistente conserva lo que tenía) y el objetivo si la pantalla no lo manda. El
servidor responde 403 a `preview_prompt` y a `auditoria_generar`/`aplicar`/`revertir` fuera del perfil Administrador.
Textos sin jerga: «Volver a leer las fuentes» por «Reindexar al RAG», sin «Prompt ★», «tokens LLM» ni «APIs
externas».

**La IA de «Crear asistente»** (`borrador_asistente`): la clave de uso general de la plataforma con todo lo que decide
`ia_disponible.estado` para ese cliente (`claves_defecto.clave_general_para_contenido`), dentro de
`ia_disponible.autorizar(..., CANAL_CONTENIDO)`; el consumo queda con origen `otro` y el preview «Crear asistente ·
nombre». Si no hay IA disponible o falla, la ventana sigue con lo escrito y un aviso; un fallo del proveedor se anota
en la clave (`topes_ia.registrar_error_de_clave`). Se le pide no inventar precios, horarios ni direcciones.

**Pruebas:** `crm/test_asistente_una_pantalla.py` (borrador sin guardar, crear con preguntas pendientes, sin nombre no
crea, el asistente guiado lleva a la ventana, pestañas y «Probar aquí», el Normal no ve prompt/modelo/clave/parámetros
en el HTML, guardar desde el Normal conserva prompt y parámetros, 403 al pedir el prompt, menú ⋯ por perfil,
historial de la prueba). Se ajustaron `crm/test_aislamiento_clientes.py`, `crm/test_asistente_dos_puertas.py` y
`seguridad/test_menu_corto.py` (el asistente guiado ahora redirige; el botón abre la ventana).

**Reinicio:** gunicorn y daphne (`systemctl restart fastchatdj fastchatdjdaphne`). Node no cambia.

**Pendiente:** las acciones del asistente con «Esto es lo que pasaría» al probar (lote 4); escribir el modo y las
cuentas desde «Canales y horario» y el modo Sugerir (lote 3).

---

## 16. Lote 3 «Canales y modo Sugerir»: hecho (12-dic-2026)

**Sin migración (cambio de plan).** La propuesta pedía el campo `SesionWhatsApp.solo_sugerir`. La guardia del repo
(`scripts/guardia_ia.py`) no deja escribir migraciones a mano y las migraciones no van en git; además este equipo es
producción y desarrollo a la vez: un campo nuevo sin su migración rompe todas las pruebas con base y la web al
reiniciar. Por eso:
- el modo «Sugerir» de cada cuenta va en `ParametroSistema`, fila `asistente_sugerir_sesion_<id>` (booleana, no
  editable a mano), como la IA de la plataforma de cada cliente (`crm/claves_defecto.py`);
- el borrador va como traza de la conversación (`TrazaMensajeIA`, etapa `borrador_sugerido` con el texto;
  `borrador_descartado` al descartarlo). Vale el último mientras nadie del negocio haya escrito después.
Si el dueño prefiere los campos en el modelo, el cambio queda en `crm.funciones_asistente.es_sugerir/poner_sugerir`
y `whatsapp.funciones_atencion.guardar_borrador_asistente/borrador_asistente/descartar_borrador_asistente`.

**Lo que ve el dueño**

| Dónde | Qué |
|---|---|
| Asistente › **Canales y horario** | Cada cuenta de mensajes del usuario (WhatsApp QR, WhatsApp API, Instagram, Messenger, TikTok) con un interruptor «usa este asistente» y el modo: **Responder solo**, **Sugerir** o **Apagado** (las que no lo usan proponen Sugerir). «Guardar canales» muestra **«Esto es lo que pasará»** (qué cuenta empieza o deja de usarlo, qué asistente reemplaza, qué modo queda y si el menú del chat sigue primero) y escribe solo al confirmar. Solo las cuentas del usuario; otra cuenta en el pedido se ignora |
| Cómo se escribe en la cuenta | Responder solo o Sugerir: `agente_ia` = el asistente y `modo_bot` `hibrido` si la cuenta tenía menú del chat (`tradicional`/`hibrido`), si no `ia`. Apagado: `ia`→`ninguno`, `hibrido`→`tradicional` (el menú sigue). Quitar la cuenta: sin asistente y el modo de apagado. Ningún menú se pierde |
| Lista del Asistente | Modo «Sugerir» (pastilla azul) si deja borradores y no responde solo en ninguna cuenta |
| Conexión de redes sociales | Cada tarjeta dice «Asistente: Sofía · Sugerir» con enlace a su pestaña Canales; «Sin asistente: no responde» en `ia` sin asistente (hoy Messenger, Instagram y TikTok) y «Sin asistente: solo atiende el menú del chat» en `hibrido` sin asistente |
| Bandeja | Encima del redactor, «El asistente sugiere» con el borrador, **Usar respuesta** (lo copia al redactor) y **Descartar**. Nada sale hasta que el asesor pulsa enviar |

**Modo Sugerir en el motor** (`whatsapp/procesar_mensaje.py`): sin saludo, sin aviso de multimedia, sin menú del
chat; en el camino del asistente `EnvioEnBorrador` descarta todo envío y el «escribiendo…» (también los avisos de
error y el «Procesando…» del audio, que sí se transcribe) y la respuesta queda como borrador; no se guarda como
mensaje enviado ni dispara el cierre por «fin detectado». El consumo de IA se registra igual. Los avisos del sistema
que el cliente pidió (baja, recordatorios, enlaces de captación, reglas de comentarios) no cambian.

**QR y Meta iguales:** el borrador no depende del proveedor. Cuando el asesor envía desde la bandeja sale por la API
de la plataforma: en QR es `message_sent`/`origen='plataforma'` (Node no reenvía lo que envía su API) y en Meta no
hay eco, así que nada lo confunde con el teléfono (QR-1). En «Sugerir», además, ni el envío desde la bandeja ni la
respuesta desde el teléfono pausan el bot: el asistente sigue preparando borradores.

**Pruebas:** `crm/test_asistente_canales_sugerir.py` (14): reglas de cada modo sin perder el menú, vista previa sin
escribir, guardar solo en las cuentas propias y verlo en Conexiones, apagar y quitar, el editor con cuentas y modos;
en QR y en Meta no sale nada y queda el borrador; el asesor envía desde la bandeja y el bot no se pausa; descartar;
responder desde el teléfono no pausa y retira el borrador; sin Sugerir responde solo; `EnvioEnBorrador`; la bandeja
tiene la sugerencia junto al redactor. Corrida amplia (flujos, webhooks, QR-1, bandeja, Conexiones, idioma, lotes 0–2):
`Ran 692 tests`, `OK (skipped=1)`.

**Reinicio:** `systemctl restart fastchatdj fastchatdjdaphne`. Node no cambia. No hay migración que correr.

---

## 17. Lote 4 «Acciones»: hecho (13-dic-2026)

**Sin migración.** La propuesta pedía `HerramientaAgente.endpoint`. Después del incidente del lote 3 (un campo nuevo
reiniciado antes de su migración tumbó producción) este lote no toca ningún campo de `models.py`:
- cada acción del asistente es una `HerramientaAgente` con `funcion_codigo='accion:<tipo>'` y `url` vacía;
- su configuración va en `headers` (en las acciones no son encabezados HTTP): `tipo`, `cuando`, `frases` y, en las
  técnicas, `sistema_id` (el `EndpointApiChatbot`, «Sistema conectado»), `ruta`, `metodo` y `campos`;
- `parametros` lleva lo que el asistente le pide al cliente, como en cualquier herramienta.
Si el dueño quiere el campo `endpoint` más adelante, el cambio queda en `crm/acciones_asistente.py` (`_sistema`).
Las herramientas HTTP de antes (9 en producción) siguen funcionando, con la misma regla que las acciones desde el
17-dic-2026 (auditoría, hallazgo crítico): las que escriben, es decir con POST o funciones internas
(`acciones_asistente.escribe_herramienta_antigua`), en «Probar» solo se simulan y en modo «Sugerir» quedan como
propuesta para el asesor (`frenar_herramienta_antigua`, llamado desde `agents_ai/herramientas/builder.py`). Al
aprobarla, `ejecutar_de_verdad` la corre con `ejecutar_herramienta_antigua`. Las consultas con GET corren como antes.
Pruebas: `crm/test_auditoria_criticos.py`.

**Las acciones** (`crm/acciones_asistente.py`, `TIPOS`)

| Acción | Quién la agrega | Qué hace de verdad | ¿Escribe? |
|---|---|---|---|
| Pasar a un humano (con frases que la activan) | Normal y Administrador | `whatsapp.funciones_atencion.pasar_a_humano`: asigna solo si no hay asesor, pausa el bot y el menú en curso (`en_handoff`); sin asesores no pausa y el asistente le dice al cliente que le escribirán | Sí |
| Crear un lead | Normal y Administrador | `alta_en_pipeline`: primera etapa del embudo del equipo; si ya está, no duplica | Sí |
| Agendar una cita | Normal y Administrador | Agenda de la cuenta (`grupo_agenda`): sin hora devuelve horarios libres; con hora reserva el `Turno` (`origen='chatbot'`) | Sí |
| Consultar un sistema | Normal con los sistemas de su organización; Administrador con cualquiera, también los de la plataforma | El paso `http` de siempre (`ejecutar_http`) contra el sistema conectado: GET con la ruta y los datos | No |
| Enviar a un sistema | Igual que consultar | Igual, con POST y los datos en el cuerpo | Sí |

Un sistema conectado solo se usa si es de la organización de la conversación o de la plataforma
(`endpoint_permitido`), igual que en los menús del chat.

**Al usarse** (`ejecutar_accion`, llamada desde `agents_ai/herramientas/builder.py`):
- **Probar** (el chat de prueba no tiene una conversación real): solo simula y dice qué pasaría. Nunca escribe.
- **Modo Sugerir:** las acciones que escriben quedan como **propuesta** (traza `accion_propuesta`) y el asistente le
  dice al cliente que un asesor lo confirma. En la bandeja, «El asistente sugiere» lista las propuestas con
  **Aprobar** (la acción se hace de verdad, `resolver_propuesta`) y **Descartar** (traza `accion_resuelta`). Consultar
  un sistema solo lee, así que corre también en Sugerir.
- **Responder solo:** se hace de verdad y queda en `LogHerramientaAgente`. Si falla, el asistente le dice al cliente
  que un asesor lo revisa.
Igual con WhatsApp QR (Baileys) y con Meta: nada depende del proveedor.

**Lo que ve el dueño** (pestaña Acciones del editor, `crm/templates/crm/entrenamiento/agente/_acciones.html`)

| Perfil | Qué ve |
|---|---|
| Normal | «Lo que el asistente puede hacer»: tarjetas con para qué sirve, **Esto es lo que pasará**, Probar, Editar, Apagar y Quitar. Agrega pasar a un humano, crear un lead y agendar. También agrega y edita consultar y enviar a un sistema con los sistemas de su organización (los que administra en `/crm/endpoints_api/`, `sistemas_para_acciones`): elige el sistema por su nombre, escribe con sus palabras los datos que pide al cliente («número de pedido, cédula») y, si hace falta, una ruta opcional con los datos entre llaves (`/pedidos/{número de pedido}`). Cada dato se pasa al sistema con un nombre sin tildes ni espacios (`numero_de_pedido`) y «Esto es lo que pasará» y Probar lo muestran como lo escribió (`headers['etiquetas']`). La tarjeta nombra el sistema y enlaza a «Configurar «sistema»» en `/crm/endpoints_api/?criterio=<nombre>` (`enlace_del_sistema`); no muestra ruta, URL ni secreto. Edita y quita solo las que creó en el Normal (`headers['creada_en']`); las que creó el Administrador y las de sistemas de la plataforma las enciende, apaga y prueba, pero no las cambia (`puede_cambiar`). Probar siempre simula; «Enviar» en Sugerir queda como propuesta. Las herramientas HTTP de antes salen solo con su nombre en «Otras acciones» |
| Administrador | Lo mismo, con cualquier sistema visible, también los de la plataforma, y la ruta, «Consultar el sistema de verdad» en Probar (solo lee, hay que marcarlo) y la sección «Herramientas HTTP (avanzado)» con el editor y el simulador de siempre |

**Sistemas conectados:** la pantalla `/crm/endpoints_api/` no cambia (decisión del dueño del 06-dic, confirmada el
13-dic): cada cliente administra sus sistemas y credenciales en el perfil Normal, con el secreto completo y «Copiar»;
para sus propios sistemas no necesita el Administrador. Solo la pestaña Acciones queda en lenguaje sencillo.

**Pendiente:** que el botón Bot de la bandeja, el motor de menús y los topes de IA usen `pasar_a_humano` y
`devolver_al_bot` como camino único (hoy los dos existen para el asistente; los demás caminos siguen como estaban:
`crm.topes_ia.pasar_a_humano` es el corte por tope, otra cosa); acciones «etiquetar» y «mover negocio» (lote 7, con
los pasos de Reglas).

**Pruebas:** `crm/test_asistente_acciones.py` (17): guardar las sencillas en Normal; el Normal crea con su sistema,
datos en palabras y ruta opcional, y no con uno de otra organización ni de la plataforma (`endpoint_permitido` como
guardia); edita las suyas y no las del Administrador; «Enviar» creada en el Normal queda como propuesta en Sugerir y
al aprobarla manda los datos; datos válidos; el constructor de herramientas lleva a la acción y en Probar simula; pasar a un humano
asigna y pausa, sin asesores no; devolver al bot; crear lead; consultar un sistema propio y no uno ajeno; agendar sin
agenda; en Sugerir queda propuesta en QR y en Meta y el asesor la aprueba desde la bandeja; descartar no hace nada;
la bandeja trae las propuestas; el HTML del perfil Normal sin ruta, URL, secreto ni herramientas HTTP; guardar,
probar, apagar y quitar desde la pantalla; consultar de verdad solo confirmado y solo en el Administrador; en el Normal enciende
y apaga las de sistemas, quita las suyas y no las del Administrador ni las de la plataforma, y la tarjeta enlaza solo
a un sistema propio.

**Reinicio:** `systemctl restart fastchatdj fastchatdjdaphne`. Node no cambia. No hay migración que correr.

---

## 18. Lote 5 «Conocimiento con lagunas»: hecho (14-dic-2026)

**Sin tabla nueva ni migración.** Las lagunas salen de lo que ya se guarda (`crm/lagunas_asistente.py`):
- respuestas del asistente (`MensajeWhatsApp.ia_generado`) de los últimos 90 días que dicen que no tiene el dato
  (`NO_SUPO`: «No tengo esa información», «no lo tengo a mano», «lo consulto y te aviso», «no cuento con esa
  información»…; no cuenta «no contamos con milkshakes», que sí es una respuesta), con la pregunta del cliente que
  vino justo antes;
- respuestas que un asesor marcó como incorrectas (`FeedbackMensajeBot.es_correcto=False`), con su corrección.
La misma pregunta escrita distinto (tildes, signos, mayúsculas) cuenta una vez, con cuántas veces pasó y en qué
cuentas. Si un asesor contestó después en la conversación, su respuesta queda como propuesta.

**Alcance:** solo las conversaciones que el usuario ve (`conversaciones_del_equipo`): en el perfil Normal, las de su
organización; el asistente tiene que ser suyo (`perfil`). Al guardar se vuelve a comprobar que los mensajes sigan
pendientes y sean visibles: no se puede resolver un mensaje ajeno. Igual con WhatsApp QR (Baileys) y con Meta.

**Lo que ve el dueño** (pestaña Conocimiento, `crm/templates/crm/entrenamiento/agente/_lagunas.html`)

| Dónde | Qué |
|---|---|
| Arriba de la pestaña | «Por revisar: N preguntas que no supo responder · M preguntas frecuentes por aprobar», con enlaces. El número de la pestaña suma las dos |
| «Preguntas que no supo responder» | Una tarjeta por pregunta: cuántas veces, última vez y en qué cuentas (WhatsApp QR / WhatsApp API), lo que respondió el asistente y, si hay, la respuesta o corrección del asesor. **Responder** y **Descartar**. Diez por página con la paginación del sistema (`pagina_lagunas`) |
| Responder | Pregunta y respuesta editables (la del asesor viene propuesta) y «Guardar como»: **pregunta frecuente** (queda **pendiente** y se aprueba abajo, como las del lote 2) o **texto de conocimiento** (uno de los textos del asistente o uno nuevo, «Respuestas a preguntas de clientes»). «Revisar» muestra **«Esto es lo que pasará»** sin escribir nada; se guarda con «Confirmar y guardar» |
| Descartar | La pregunta sale de la lista sin crear nada (un saludo, algo que el negocio no ofrece) |

Resolver o descartar deja una traza por cada respuesta del asistente (`TrazaMensajeIA`, etapas `laguna_resuelta` y
`laguna_descartada`, con quién y cómo) y eso la saca de la lista. Agregar a un texto rehace el conocimiento del
asistente como al guardar sus textos (y el índice RAG después del commit).

**En producción (14-dic):** hay 2 respuestas «No tengo esa información» y 1 marcada como incorrecta, todas de abril
y mayo (la última respuesta de IA es del 28-may), fuera de los 90 días: la lista empieza vacía y se llena con el uso.
Las 20 preguntas frecuentes pendientes (aprendidas de conversaciones) sí se ven en «Por revisar».

**Pendiente:** productos y servicios de Perfil de empresa de solo lectura en la pestaña; una propuesta de respuesta
con IA cuando ningún asesor contestó. `/crm/rag/` ya redirige desde el lote 1.

**Pruebas:** `crm/test_asistente_lagunas.py` (11): reconoce cuándo no supo y cuándo sí respondió; agrupa la misma
pregunta de QR y Meta con la respuesta del asesor; la corrección de un asesor es laguna; «Esto es lo que pasará» no
escribe; responder crea la pregunta frecuente pendiente y la saca de la lista; responder en un texto existente o
nuevo; descartar; el Normal solo ve y resuelve las de su organización (no otro asistente ni otra organización); la
pestaña muestra lo pendiente con números y pagina de 10 en 10; sin lagunas lo dice.

**Reinicio:** `systemctl restart fastchatdj fastchatdjdaphne`. Node no cambia. No hay migración que correr.

---

## 19. Lote 6 «Motor en un camino»: hecho (14-dic-2026)

**Primero las pruebas, después el cambio.** `whatsapp/test_motor_un_camino.py` (13 pruebas, commit propio antes de
tocar el motor) fija lo que hacía el mensaje entrante, por WhatsApp QR (Baileys) y por Meta: matriz modo × bot pausado
× Sugerir (saludo, menú, respuesta del asistente o borrador, y la traza de cada camino), menú en curso (opción válida y
texto que no es opción), paso «Pasar a un asesor» con y sin asesores, botón Bot, reapertura de una «resuelta»,
reactivación por horas (y antes de las horas), tope de consumo con y sin asesores y el eco de la app en Meta. Con los
grupos, el título de 24 caracteres, la pausa por respuesta desde el teléfono y la acción del asistente de los lotes
0, QR-1 y 4, la línea base fue `Ran 780 tests, OK (skipped=2)`; después del cambio, los mismos 780, sin tocar ninguna
prueba.

**Un solo lugar que decide** (`whatsapp.funciones_atencion.quien_atiende`): con la cuenta (`modo_bot`, Sugerir) y la
conversación (`ai_activo`) devuelve el motivo, los pasos en orden (menú → asistente) y si sale el saludo.
`procesar_mensaje.py` lo calcula una vez, donde antes armaba `_bot_atiende`, y todas las ramas (saludo, aviso de
multimedia, cuenta apagada, bot pausado, menú del chat, asistente) leen esa decisión. La traza `quien_atiende` deja el
motivo y la explicación en palabras (`POR_QUE`) en cada mensaje.

| Motivo | Cuándo | Qué pasa |
|---|---|---|
| `cuenta_apagada` | `modo_bot='ninguno'` | Nada automático; el mensaje queda en la bandeja |
| `pausado_por_asesor` | `ai_activo=False` | Nada automático |
| `menu` | `tradicional`, o `hibrido` sin asistente con claves | Menú del chat |
| `menu_y_asistente` | `hibrido` con asistente | Menú; lo que el menú no maneja lo contesta el asistente |
| `asistente` | `ia` con asistente | El asistente responde |
| `asistente_borrador` | Sugerir con asistente (cualquier modo salvo `ninguno`) | Borrador al asesor; nada sale al cliente |
| `sin_asistente` | `ia` sin asistente con claves (o Sugerir sin él) | Solo el saludo, como antes |

**Paso a un asesor y vuelta al bot únicos:** el botón Bot, la reapertura de una «resuelta» y la reactivación por
horas usan `devolver_al_bot` (que ahora no falla si no puede liberar el menú: lo registra). El tope de consumo de la IA
y el filtro de contenido (`crm.topes_ia._derivar`) usan `pasar_a_humano`, con los mismos parámetros de asignación de
siempre (`asignacion`), pausando aunque no haya asesor (`pausar_sin_asesor`) y sin tocar el menú en curso
(`pausar_menu=False`). **No se unificó** el paso «Pasar a un asesor» del menú del chat (nodo handoff, cola y handoff
por reintentos agotados): va por `MotorFlujo._auto_asignar`, que el «Probar» del editor reemplaza para no asignar a
nadie, y manda sus propios mensajes al cliente dentro del flujo; pasarlo por `pasar_a_humano` haría que Probar asigne
asesores de verdad. Tampoco «quitar el asesor» en la bandeja (sigue con `liberar_handoff`, igual que antes).

**Pendiente:** la barra «Quién atiende y por qué» en la bandeja (puede leer `quien_atiende` y `POR_QUE`) y el chat web
por el mismo camino.

**Reinicio:** `systemctl restart fastchatdj fastchatdjdaphne`. Node no cambia. No hay migración que correr.

---

## 20. Lote 7 «Reglas útiles»: hecho (14-dic-2026)

**Sin migración.** Los disparadores, pasos y la condición nuevos viven en `automatizacion/reglas.py` (los campos
`evento` y `tipo` son textos); `models.py` no cambia. Detalle técnico en `automatizacion/README.md`.

**Lo que ve el dueño** (Automatizaciones › Reglas)

| Dónde | Qué |
|---|---|
| Reglas listas para usar | Seis reglas armadas con las etiquetas y el embudo de su organización (en producción: Interesado, Soporte, Agenda y el embudo «Asistencia Médica - Proceso de Venta»: «Nuevo Lead» → «Cotización Enviada»). Cada una con «Esto es lo que pasará», **Probar** con un mensaje de ejemplo (simula, no toca nada) y **Encender** / **Apagar**. Si falta la etiqueta se crea al encender; sin embudo, las del embudo dicen qué falta |
| Tus reglas | Cada regla con «Esto es lo que pasará» y Probar. El armador ofrece «El cliente escribió», «El asesor respondió», «Mover el negocio a una etapa», «Pasar a un asesor», «Devolver al bot» y la condición «contiene alguna de» |
| Asistente › Acciones | «Etiquetar al cliente» y «Mover el negocio» como acciones del asistente (perfil Normal), con las etiquetas y etapas de su organización; en «Sugerir» quedan como propuesta |
| Bandeja | En «Sugerir», los pasos de una regla que escriben aparecen como propuesta («Regla «…»: …») con Aprobar y Descartar |

**Camino único:** «El cliente escribió» se dispara junto a `quien_atiende` (lote 6) y las reglas nunca deciden quién
contesta; pasar a un asesor y devolver al bot usan `pasar_a_humano` y `devolver_al_bot`. Igual con WhatsApp QR
(Baileys) y Meta (el eco de la app también dispara «El asesor respondió»). Una regla solo corre con los datos de su
organización (cuentas, etiquetas y embudos).

**Arreglado después del lote:** el tablero del embudo (`whatsapp/view_pipeline.py`, `mover_card`) disparaba «Se ganó
una oportunidad» sin dueño y esas reglas nunca corrían desde el tablero; ahora pasa el dueño de la cuenta, como
`mover_a_etapa`. «El asesor respondió» no consulta la base si ninguna regla lo escucha y sabe si es la primera
respuesta con una sola consulta (`exists`).

**Pendiente:** «Iniciar menú» y «Pausar el asistente» como pasos; retirar Secuencias (la propuesta lo ponía en este
lote; queda para cuando el dueño lo confirme).

**Pruebas:** `automatizacion/test_reglas_utiles.py` (14). **Reinicio:** `systemctl restart fastchatdj
fastchatdjdaphne`. Node no cambia. No hay migración que correr.

---

## 21. Lote 8 «Quién atiende y por qué» + pasos «Iniciar menú» y «Pausar el asistente»: hecho (14-dic-2026)

**Sin migración.** **Bandeja:** franja compacta arriba del hilo del chat abierto que dice quién contesta el próximo
mensaje y por qué, desde la misma decisión del webhook (`quien_atiende`, lote 6), con un botón según el caso:
«Pausar asistente» o «Devolver al bot» (`devolver_al_bot`). Decisión del dueño (14-dic): quien pulsa «Pausar
asistente» queda asignado si el chat no tenía asesor (si tenía otro, no se le quita) y el botón viejo «Bot ACTIVO /
PAUSADO» se quitó de la cabecera. Igual con WhatsApp QR,
Meta e Instagram; se refresca sola al llegar mensajes, al enviar y con el botón Bot. Detalle en
`.ai/docs/conversaciones.md`.

**Reglas:** pasos «Iniciar menú» (el elegido o el de la cuenta, por el camino del motor de menús; con el bot pausado no
hace nada) y «Pausar el asistente» (sin asignar a nadie salvo que la regla lo pida), con «Esto es lo que pasará» y
propuesta en «Sugerir». Detalle en `automatizacion/README.md`.

**Pruebas:** `whatsapp/test_barra_quien_atiende.py` y `automatizacion/test_reglas_utiles.py` (pasos del lote 8).
**Reinicio:** `systemctl restart fastchatdj fastchatdjdaphne`. Node no cambia. No hay migración que correr.

---

## 22. Lote 9: chat web por el camino único (mínima), dos pruebas y plantillas viejas (14-dic-2026)

**Chat web (alternativa mínima, decisión del dueño).** El widget no comparte la bandeja: no tiene cuenta ni
conversación hasta que el visitante deja correo o teléfono (entonces `registrar_lead` lo pone en la cuenta «Cotizador
Web») y el asesor no puede responderle desde la bandeja. Por eso: cada mensaje pasa por `quien_atiende` y deja la
misma traza que WhatsApp (`canal: chat_web`); **pausar y Sugerir no aplican al chat web** (la traza los anota con
`aplicado: False` y el asistente contesta como siempre); «El cliente escribió» se dispara solo con la conversación del
lead. La barra «Quién atiende y por qué» no aplica (el widget no está en la bandeja). Pendiente: un lote «chat web en
la bandeja con respuesta del asesor». Pruebas: `crm/test_chat_web_caracterizacion.py` (6, antes del cambio) y
`crm/test_chat_web_quien_atiende.py` (5).

**Pruebas que fallaban:** `crm.test_probar_clave_ventana` al día con la clave de la plataforma (Revisión 2026-12-08,
ronda 5) y la versión de `centro_ia.css`; `seguridad.test_menu_corto` ya pasaba. **Plantillas borradas:**
`crm/templates/crm/entrenamiento/agente/wizard.html` y `templates/crm/rag/listado.html`.

**Reinicio:** `systemctl restart fastchatdj fastchatdjdaphne`. Node no cambia. No hay migración que correr.
