# Asignación de asesores y motor del chatbot tradicional

Referencia técnica del modelo de **quién atiende** una conversación y del
**motor del flujo pregunta→respuesta**. Estado vigente tras la consolidación a
fuente única por sesión/número.

---

## 1. Regla de oro

**La fuente única de verdad de "qué asesor atiende" una conversación es el
NÚMERO/SESIÓN de WhatsApp.**

- Los asesores se configuran en la sesión vía `whatsapp.PerfilSesionWhatsApp`
  (roles `supervisor` y `asesor` — **ambos** reciben asignación).
- La disponibilidad (`whatsapp.DisponibilidadAgente`) es un **filtro
  ortogonal** (online + tope de carga), NO un pool aparte.
- Los **departamentos** (`crm.DepartamentoChatBot`) definen **solo el flujo del
  bot**, no quién atiende. El modelo `PerfilDepartamentoChatBot` fue eliminado.

UI para configurar el equipo del número: `whatsapp/view_sesiones.py`
(acciones `guardar_usuarios` / `eliminar_usuario`) + modal
`whatsapp/templates/whatsapp/sesiones/_modal_usuarios.html`.

Quién se puede sumar (lote `idor_usuarios_sesion`, 2026-12-09): `guardar_usuarios` y el buscador `buscarpersonas`
usan `usuarios_asignables`: la administración de la plataforma (`es_administrador_plataforma`) alcanza a cualquier
cuenta activa; el resto, solo a quienes ya comparten alguna sesión con él (`permisos_sesion.companeros_de_equipo`).
Para sumar a alguien nuevo está «Tu equipo» (invitación por correo). Los ids llegan como lista JSON y solo valen
enteros positivos o su texto sin signos, espacios ni ceros a la izquierda (`ids_canonicos`, como mucho 50 por envío; solo mira los primeros 200 elementos y corta al llegar al tope, así una lista enorme no bloquea el proceso);
un id ajeno, inexistente, inactivo o mal escrito se ignora igual y la respuesta no trae datos de nadie más. El
documento (en el buscador y en la respuesta de `guardar_usuarios`, y buscar por él) solo lo ve la administración. `cambiar_rol_usuario`, `toggle_asignacion_masiva` y
`eliminar_usuario` reciben el id de la relación y ya exigen que la sesión sea propia. Pruebas:
`whatsapp.test_idor_usuarios_sesion`.

---

## 2. Fuente única de selección

Todo punto de asignación lee de **una sola función**:

`crm/helpers_asignacion.py` → `candidatos_ordenados(conversacion)` →
`[(usuario, carga), ...]` ya filtrado por disponibilidad y ordenado por **menos
asignaciones recibidas en las últimas 24 horas** (`HistorialAsignacion`,
ventana `HORAS_VENTANA_REPARTO=24`). Empate → quien lleva más tiempo sin
recibir asignación; luego menor carga abierta.

```
candidatos_ordenados(conv)
   │
   ├─ agentes_candidatos(conv)
   │     ├─ _agentes_de_sesion(sesion)          → PerfilSesionWhatsApp (status=True, is_active)
   │     └─ (si vacío) _agentes_legacy_disponibilidad(conv)   ← fallback de migración
   │
   ├─ por cada agente: _carga_abierta(u)        → ConversacionWhatsApp abiertas asignadas
   ├─ _asignaciones_ultimas_24h(agentes)        → HistorialAsignacion en ventana 24h
   ├─ filtra con DisponibilidadAgente            → disponible=True y carga < max_conversaciones
   │     (sin registro = disponible, sin tope)
   └─ ordena por (asignaciones_24h asc, ultimo_asignado_en asc, carga asc)
```

### Quién la consume

| Punto de asignación | Archivo | Nota |
|---|---|---|
| Handoff del flujo / timeout | `crm/helpers_asignacion.py:auto_asignar_agente` | Setea `ai_activo=False` (pausa IA) + notifica al agente (triple aviso) + **avisa al CLIENTE "te atenderá X"** (`_avisar_cliente_asignacion`, respeta `sesion.mensaje_handoff`; persistido+difundido vía `persistir_y_difundir_automatico` de `whatsapp/funcionesWhatsappConversacion.py`). Desactivable con `avisar_cliente=False` |
| Nodo `fin` con `notificar_asesor` | `crm/motor_flujo_chatbot.py` (rama `tipo == 'fin'`) | Motivo `fin_flujo`. Si la conv no tiene `asignado_a`, llama `auto_asignar_agente` — el agente elegido recibe notificación interna + correo con el link del chat, y se OMITE el broadcast al departamento (`_fin_asignado_nodo_id`). Si no hay candidatos o ya estaba asignada, cae al broadcast normal |
| Round-robin automático | `whatsapp/services_round_robin.py:asignar_automaticamente` | Lock transaccional + traza `AsignacionAutomatica`. **No** toca `ai_activo` |
| Asignar apenas llega la conversación | `whatsapp/procesar_mensaje.py` (rama `created`) con `SesionWhatsApp.auto_asignar_round_robin` | La conversación nace con asesor sin esperar el handoff. Silencioso a propósito: no pausa el bot, no avisa al cliente ni dispara el triple aviso (sería un aviso por lead). Cuando el flujo llega a "hablar con un asesor", `auto_asignar_agente(..., avisar_si_ya_asignado=True)` NO reasigna: pausa la IA, notifica al asesor que ya la tiene y manda el handoff al cliente |
| Dropdown manual | `whatsapp/forms.py:AsignarAgenteForm` | Mismo pool; muestra rol + carga |
| Asignación automática masiva | `whatsapp/funcionesWhatsappConversacion.py:asignacion_automatica_masiva_post` | Botón del inbox junto al chip "Sin asesor". Requiere el permiso por sesión `PerfilSesionWhatsApp.puede_asignar_masivo_asesores` (`permisos_sesion.puede_asignar_masivo`; el superusuario siempre puede). Se marca desde el modal "Usuarios asignables" de `/whatsapp/sesiones/` (acción `toggle_asignacion_masiva`). Itera las conversaciones abiertas sin asesor y llama `auto_asignar_agente(motivo='masivo', avisar_cliente=False, pausar_ia=False)` una por una: conserva `HistorialAsignacion` y el triple aviso al asesor, pero NO cierra la conversación, NO pausa el bot y NO le escribe al cliente. El reparto es justo porque `candidatos_ordenados` se recalcula en cada vuelta. Tope `LIMITE_ASIGNACION_MASIVA=200` |
| Botón "Tomar" en el panel | `whatsapp/view_conversaciones.py` action `tomar-conversacion` | Pull-based: el primer asesor que lo toca gana (UPDATE condicional atómico). Setea `ai_activo=False` + `HistorialAsignacion` + broadcast al sessionroom. Para habilitarlo, el rol asesor ahora ve también las conversaciones SIN asignar (`filtro_conversaciones_por_rol` → `asignado_a=user OR asignado_a is null`) |

---

## 3. Árbol de decisión — ¿a quién se asigna?

```
Mensaje / handoff / nueva conversación
        │
        ▼
¿conversacion.asignado_a ya existe?
   ├─ SÍ ──────────────────────────────────► no cambia (respeta al humano actual)
   └─ NO
        ▼
   Pool = asesores de la SESIÓN (PerfilSesionWhatsApp)
        │
        ├─ ¿pool vacío? ──► fallback legacy DisponibilidadAgente por sesión
        │                       └─ ¿también vacío? ──► NO asigna (queda en cola)
        ▼
   Filtra por disponibilidad:
        ├─ con registro DisponibilidadAgente: disponible=True Y carga < max
        └─ sin registro: se considera disponible
        ▼
   Ordena por (menos asignaciones en 24h, más antiguo sin asignación, menor carga)
        ▼
   Elige el primero
        ├─ handoff/timeout  → asignado_a + ai_activo=False + Historial + Notificación
        ├─ fin_flujo        → idem handoff; correo con link al agente; omite broadcast depto
        ├─ round-robin      → asignado_a + AsignacionAutomatica + Historial (NO toca ai_activo)
        └─ manual           → el operador elige del dropdown (mismo pool, ordenado por carga)
```

---

## 4. Notificaciones del flujo

Nodos con `config.notificar_asesor` o `config.envia_correo` disparan
`crm/helpers_correo_flujo.py:notificar_asesores_depto`, que ahora notifica a los
**asesores DISPONIBLES de la sesión** (correo + notificación interna), vía
`crm/helpers_asignacion.py:asesores_disponibles_sesion(conv)`.

Diferencia con la asignación: las notificaciones **no** filtran por tope de
carga — se avisa a todo el equipo que esté online. El departamento solo aporta
una etiqueta informativa en el texto.

La etiqueta sale del depto activo del flujo (`EstadoFlujoChatbot`) o del
`departamento_default` de la sesión. Desde 2026-11-26 **no hay respaldo global**
(antes: el depto `es_default=True` en `helpers_asignacion._resolver_departamento`
y el de `codigo='aria'` en `helpers_correo_flujo._resolver_departamento`): esos
deptos pueden ser de otro cliente y su nombre aparecía en la notificación. Sin
depto, `notificar_agente_asignado` omite la línea "Departamento:" y
`notificar_asesores_depto` usa el nombre de la sesión.

---

## 5. Motor del chatbot tradicional (pregunta→respuesta)

`crm/motor_flujo_chatbot.py`. Máquina de estados sobre el árbol/DAG de nodos.
Entry point: `procesar_mensaje_tradicional(session, conversation, contacto,
texto, boton_id)`. Corre si `SesionWhatsApp.modo_bot` está en `MODOS_CON_FLUJO`
(`'tradicional'` o `'hibrido'`; también `reanudar_flujo_tradicional` y `reiniciar_flujo_tradicional`).

**Modo híbrido** (lote 0 de flujos, F1; antes el motor salía sin hacer nada y todo lo contestaba la IA):
- Flujo en curso (`nodo_actual`, meta-menú de departamentos o espera): lo atiende el flujo, igual que en
  tradicional.
- Sin flujo en curso: arranca el flujo solo (a) el **primer mensaje** del cliente en la conversación
  (`_es_primer_mensaje`: un solo `MensajeWhatsApp` suyo, el actual), con el ruteo completo (palabras clave,
  número, departamento de entrada, meta-menú); (b) una **palabra clave** de un departamento de la cuenta o del de
  entrada (`_departamento_por_palabra_clave`); (c) una palabra de `RESET_KEYWORDS` (`menu`, `inicio`…).
- Cualquier otro mensaje devuelve `manejado=False` y `procesar_mensaje` lo pasa a la IA (traza
  `hibrido_fallback_ia`). Al terminar el flujo (`fin`), los mensajes siguientes vuelven a la IA.
- En curso, un texto que no es opción válida lo sigue tratando el flujo (reintentos), no la IA.
- El simulador «Probar» no aplica la regla del primer mensaje: siempre corre el ruteo completo.

```
ChatBot tradicional
├── Ruteo a departamento (_elegir_departamento)
│     ├── palabras clave (sin tildes/mayúsculas vía _normalizar_texto)
│     ├── selector numérico
│     ├── departamento_default de la sesión
│     └── meta-menú si hay ambigüedad
│
├── Tipos de nodo (_procesar_nodo)
│     ├── respuesta / cta_url     envía texto (o botón link en Meta)
│     ├── menu                    presenta opciones, espera elección
│     ├── pregunta                pide dato, valida, captura en variable
│     ├── http / funcion          API externa / función Python, branch ok|error
│     ├── condicional / switch     ramas true|false|caso
│     ├── set_variable / loop      lógica interna
│     ├── handoff                  transfiere a asesor (auto_asignar_agente)
│     └── fin                      cierra el flujo
│
├── Robustez de entrada (mejoras recientes)
│     ├── _normalizar_texto       match sin tildes ni mayúsculas (keywords/menús)
│     ├── re-mostrar opciones      en menú/pregunta inválidos se reenvía el nodo
│     └── timeout → handoff        agotados los reintentos sin arista 'timeout',
│                                  _forzar_handoff transfiere a un humano
│
└── Anti-rebobinado (botones viejos de WhatsApp)
      ├── _marcar_historial        registra nodos visitados en variables['__historial']
      ├── _destinos_directos       nodos alcanzables desde el nodo actual
      └── guarda en salto boton_id  si el botón apunta a un nodo YA pasado y NO
                                    alcanzable desde el actual → ignora y re-orienta
```

### Reglas clave del motor
- **Reset por depto**: `DepartamentoChatBot.reset_triggers` reinicia el flujo
  del mismo depto; `RESET_KEYWORDS` (`menu`, `inicio`, `volver`, …) vuelve al
  meta-menú.
- **Estado runtime**: `crm.EstadoFlujoChatbot` (OneToOne por conversación):
  `nodo_actual`, `variables`, `intentos`, `en_handoff`, `finalizado`.
- **En handoff** (`en_handoff=True`) el motor no responde mientras el bot esté
  pausado (`ai_activo=False`, lo deja así toda asignación del handoff).
- **Liberar el handoff** (lote 0, F2): `liberar_handoff(conversacion)` pone
  `en_handoff=False` y `finalizado=True` (el próximo mensaje empieza el flujo de
  nuevo). Lo llaman: el botón Bot al activar (`toggle-bot`), quitar el asesor
  (`asignar-conversacion` con asesor vacío), `ConversacionWhatsApp.cerrar()`, y en
  `procesar_mensaje` la reapertura de una «resuelta» y la reactivación por horas
  (`bot_reactivado_por_inactividad`). Red de seguridad para estados viejos: si el
  motor recibe un mensaje con `en_handoff=True` y el bot ya activo, libera y
  reinicia el flujo. «Reiniciar flujo del chatbot» ya lo limpiaba.
- **Handoff sin asesor** (lote 0, F3): el nodo `handoff` asigna PRIMERO
  (`auto_asignar_agente`, como `cola` y `_forzar_handoff`). Si no hay a quién
  asignar: no fija `en_handoff` ni pausa el bot; la conversación queda sin asesor
  (chip «Sin asesor» de la bandeja); avisa al equipo en línea
  (`notificar_asesores_depto`) y al dueño de la cuenta (`Notificacion`, «Cliente
  esperando asesor — Conv #N»); si el nodo tiene salida `sin_asesores` sigue por
  ella, si no envía `_mensaje_sin_asesores()` (fuera de horario, el
  `mensaje_fuera_horario` de la cuenta si lo tiene; si no, el aviso fijo
  `MENSAJE_SIN_ASESORES`) y termina el flujo: el siguiente mensaje lo atiende de
  nuevo el bot (menú en tradicional, IA en híbrido). Con asesor, el orden es: aviso
  de asignación al cliente, mensaje del nodo, `en_handoff=True`.
- **Navegación de menús por texto/número**: al elegir una opción de un menú de
  varias opciones (árbol `opcion_padre`), el motor navega al **hijo elegido**
  puntualmente (no al primero). Lo resuelve `_hijo_menu_elegido` + `_avanzar`
  — clave para Baileys, donde no hay `boton_id` interactivo. El menú pasa el
  título completo de cada opción: por QR sale como texto numerado sin cortar y
  Meta lo acorta al enviar (`titulo_boton_interactivo`: 20 en botones, 24 en listas).

### Quién contesta antes del motor (`whatsapp/procesar_mensaje.py`, lote 0 del Asistente, 10-dic-2026)
- `_bot_atiende = modo_bot != 'ninguno' and ai_activo`. Solo si el bot atiende sale el saludo
  (`mensaje_bienvenida`, una vez por conversación con el reclamo atómico de `bienvenida_enviado`) y el aviso de
  multimedia no descargada.
- Con `modo_bot='ninguno'` el mensaje queda en la bandeja (traza `modo_bot_ninguno`). Con el bot pausado
  (`ai_activo=False`) tampoco contesta nadie, en ningún modo (traza `motor_flujo_pausado`).
- Se retiró el menú viejo de departamentos (`ConversacionWhatsApp.estado_mensaje`): el campo queda en el modelo y
  ningún código lo lee. En modo `ia` sin asistente solo sale el saludo.
- Los mensajes de grupos (`@g.us`, solo llegan por QR) quedan en la bandeja y el bot no les contesta.
- **El asesor contesta desde el teléfono** (lote QR-1, 11-dic-2026): `whatsapp/funciones_atencion.pausar_por_respuesta_del_telefono`
  pausa el bot como si contestara desde la bandeja (`ai_activo=False`) y deja el menú en curso con `en_handoff=True`
  (al volver el bot empieza de nuevo). Traza `motor_flujo_pausado` con `accion=bot_pausado_por_telefono` y el motivo
  «El asesor contestó desde el teléfono», una sola vez por pausa. Lo llaman: QR, `process_sent_message` con el evento de
  Node `origen='telefono'` (Node sin `origen` o con `plataforma` no pausa); Meta en coexistencia, el eco
  `smb_message_echoes` (solo trae lo escrito en la app). Vuelve al bot con el botón Bot, la reapertura de una «resuelta»
  o `horas_reactivar_bot` contadas desde el último mensaje.
- **Modo «Sugerir»** (lote 3, 12-dic-2026; `crm.funciones_asistente.es_sugerir`, fila `asistente_sugerir_sesion_<id>`
  de `ParametroSistema`): nada automático sale al cliente. Sin saludo, sin aviso de multimedia, sin menú del chat
  (el motor no corre) y, en el camino de la IA, `EnvioEnBorrador` (`whatsapp/funciones_atencion.py`) descarta los
  envíos y el «escribiendo…»; la respuesta queda como borrador (`guardar_borrador_asistente`) y no se cierra la
  conversación por «fin detectado». En «Sugerir» ni la respuesta del asesor desde la bandeja ni la del teléfono
  pausan el bot. Igual con QR (Baileys) y con Meta.
- **Quién atiende, en un solo lugar** (lote 6, 14-dic-2026; `whatsapp.funciones_atencion.quien_atiende`): el
  webhook decide una vez por mensaje, con la cuenta (`modo_bot`, modo Sugerir) y la conversación (`ai_activo`), y deja
  la traza `quien_atiende` con el motivo (`cuenta_apagada`, `pausado_por_asesor`, `menu`, `menu_y_asistente`,
  `asistente`, `asistente_borrador`, `sin_asistente`) y su explicación (`POR_QUE`). Los pasos van en orden: menú del
  chat y, en `hibrido`, el asistente con lo que el menú no maneja. Lo que sale al cliente no cambió
  (`whatsapp/test_motor_un_camino.py`). La vuelta al bot (botón Bot, reapertura de una «resuelta», reactivación por
  horas) pasa por `devolver_al_bot`, y el tope de consumo de la IA y el filtro de contenido (`crm.topes_ia._derivar`)
  por `pasar_a_humano` con sus mismos parámetros de asignación (`asignacion`), pausando aunque no haya asesor y sin
  tocar el menú en curso. Con `asignar=False` (lote 8: botón «Pausar asistente» de la bandeja y paso «Pausar el
  asistente» de las reglas) solo pausa, sin asignar a nadie. El paso «Pasar a un asesor» del menú del chat sigue en el motor
  (`MotorFlujo._auto_asignar`): el «Probar» del editor (`crm/motor_simulado.py`) lo reemplaza para no asignar a nadie.
- **Chat web (widget, lote 9, 14-dic-2026; alternativa mínima, decisión del dueño):** cada mensaje del widget
  (`crm/chat_widget.widget_mensaje_view`) pasa por `quien_atiende` y deja la misma traza `quien_atiende`, con
  `canal: chat_web` (`funciones_atencion.quien_atiende_chat_web`), usando la cuenta «Cotizador Web» y la conversación
  del lead si existen (`crm.lead_panel.conversacion_del_lead`, por el `session_id` que `registrar_lead` guarda en
  `PerfilContacto.intereses_json`). **Pausar y Sugerir no aplican al chat web:** el widget no tiene canal de salida para
  el asesor, así que el asistente le contesta igual al visitante y la traza lleva `aplicado: False` con la nota. Queda
  para un lote futuro «chat web en la bandeja con respuesta del asesor». «El cliente escribió» se dispara solo con la
  conversación del lead (`disparar_chat_web`).
- **Acción «Pasar a un humano» del asistente** (lote 4, 13-dic-2026; `whatsapp.funciones_atencion.pasar_a_humano`):
  `auto_asignar_agente` sin aviso al cliente (lo dice el asistente) asigna solo si la conversación no tiene asesor;
  con asesor pausa la IA (`ai_activo=False`) y deja el menú en curso en manos del asesor (`en_handoff=True`). Sin
  asesores no pausa nada y queda la traza `pasar_a_humano_sin_asesores`. `devolver_al_bot` reactiva la IA y llama a
  `liberar_handoff`. En «Sugerir» queda como propuesta que el asesor aprueba en la bandeja. No es el corte por tope
  (`crm.topes_ia.pasar_a_humano`). Detalle en `.ai/docs/propuesta_asistente_ia.md` §17.
- Paridad QR (Baileys) con Meta y lo que falta: `.ai/docs/propuesta_asistente_ia.md` §12.

---

## 6. Generación de flujos con IA

- **Generador rápido** (botón "Menú rápido"):
  `crm/funciones_departamento_chatbot.py:_generar_departamento_con_ia` (action
  `generar_con_ia`) → `agents_ai/ai_actions/dpchatbots_crm.py:generar`. Crea
  `DepartamentoChatBot` + árbol de nodos `menu`/`respuesta`/`cta_url` desde una
  descripción libre.
- **Asistente Q&A** (botón "Armar proceso (Q&A)"):
  `_generar_departamento_wizard` (action `generar_con_ia_wizard`) →
  `dpchatbots_crm.generar_wizard`. Toma respuestas guiadas (objetivo, datos a
  pedir, opciones de menú, cuándo handoff) y arma un proceso **pregunta→respuesta**
  con nodos `pregunta` (captura + validación: email/cédula/teléfono/fecha/número)
  y `handoff`. Persistencia: `_crear_nodos_wizard` (respeta el `tipo` explícito
  de cada nodo). Prompt: `dpchatbots_wizard` en `agents_ai/ai_actions/prompts.py`.
  UI: modal `modalCrearConIA` en `templates/crm/departamento_chatbots/view.html`.
- **Asistente conversacional (chat)** (botón "Asistente IA (chat)"):
  `_wizard_chat` (action `wizard_chat`) → `dpchatbots_crm.conversar` (multi-turno:
  recibe historial + borrador, devuelve `{respuesta, flujo, listo}`) y
  `_wizard_crear` (action `wizard_crear`) → `dpchatbots_crm.crear_desde_borrador`.
  El frontend mantiene el historial y el borrador y los reenvía cada turno (el
  servidor es sin estado). Prompt: `dpchatbots_chat`. Persistencia compartida:
  `_persistir_flujo` + `_crear_nodos_wizard`. UI: modal `modalAsistenteChat` +
  `static/css/crm/asistente_chat.css`.
- **Editar un departamento por chat** (menú ⋮ → "Editar con chat (IA)"):
  GET `wizard_cargar_borrador` → `dpchatbots_crm.serializar_a_borrador` precarga
  el flujo actual como borrador (reverso de `_crear_nodos_wizard`, solo árbol
  `opcion_padre`). Al guardar, POST `wizard_actualizar` →
  `dpchatbots_crm.actualizar_desde_borrador`: **reemplaza** el flujo (soft-delete
  de nodos + aristas, recrea desde el borrador, resetea `EstadoFlujoChatbot` en
  vuelo del depto). Limitación: flujos con aristas complejas del canvas se
  aproximan al serializar — para esos, editar en el canvas.
- `explicar_flujo` genera/cachea una explicación narrativa del flujo existente.

Todos están desacoplados del modelo de asesores: el refactor de asignación no
los afecta.

---

## 6.b Reporte de carga y actividad de asesores

`/whatsapp/sesiones/` → kebab de la sesión → **Carga de asesores**. El ítem del
kebab es un enlace `?action=carga_asesores&id=<id>` con `target="_blank"`: el
branch en `view_sesiones.py` hace `render` de la **página completa**
`whatsapp/sesiones/carga_asesores.html` (extiende `base.html`), ya no un modal
SweetAlert. Sin acceso → `redirect('/whatsapp/sesiones/')`.

- Datos: `whatsapp/funciones_carga_asesores.py:reporte_carga_asesores(sesion)`.
- Por asesor: conversaciones **abiertas**, **respondidas** en las últimas 24 h
  (conversaciones donde escribió al menos un mensaje: `MensajeWhatsApp.agente`),
  **sin tocar** (abiertas − respondidas), mensajes escritos, **última respuesta**,
  asignaciones recibidas en 24 h (`HistorialAsignacion`) y disponibilidad
  (`DisponibilidadAgente`).
- Resumen arriba: abiertas totales, sin asignar, asesores y cuántos tienen
  conversaciones abiertas y **no** respondieron nada en la ventana.
- Cada fila enlaza a `/whatsapp/conversaciones/?sesion=<token>&asesor=<id>` (token
  con `|urlencode`) para ir a ver lo que viene respondiendo. `asesor` es el
  `Usuario.id` (= `ConversacionWhatsApp.asignado_a_id`). En conversaciones el chip
  "Asesor" queda marcado con el nombre del asesor (`nombre_asesor_filtro`); ver
  `conversaciones.md`. Orden: primero los que más "sin tocar" tienen.

## 7. Archivos referenciados

| Archivo | Rol |
|---|---|
| `crm/helpers_asignacion.py` | Fuente única: `candidatos_ordenados`, `auto_asignar_agente`, `asesores_disponibles_sesion`, notificación. `notificar_agente_asignado` dispara TRIPLE aviso: Notificacion interna (+push), correo con link, y WhatsApp al teléfono del agente (`_avisar_agente_por_whatsapp`, usa la sesión de la conversación; normaliza 09XXXXXXXX → 593...; en Meta puede fallar fuera de la ventana 24h — best-effort logueado). **Cada intento (los 3 canales, éxito o fallo con detalle) se persiste en `crm.LogNotificacionAsignacion`** (`_log_notif`) — visible en el modal "Avisos al asesor" del inbox (action GET `logs-notificaciones`) y del kebab del tablero de sesiones (action `logs_notificaciones`). El WhatsApp al asesor incluye nombre del cliente + link `wa.me/<numero_cliente>` + link al panel. El kebab del tablero también tiene "Carga de asesores" (action `carga_asesores`): conversaciones abiertas por asesor, asignaciones 24h, disponibilidad y sin-asignar de la sesión. **Configurable por sesión** (modal "Configuración de alertas" en `/whatsapp/sesiones/`): `SesionWhatsApp.avisar_asesor_llegada` (eventos automáticos: handoff/fin_flujo/masivo) y `avisar_asesor_reasignacion` (motivo `manual`) activan/desactivan el aviso; `avisar_asesor_por_correo` y `avisar_asesor_por_whatsapp` eligen canales. La **Notificacion interna (campanita) siempre se envía**; un canal desactivado se registra en `LogNotificacionAsignacion` con detalle "desactivado en la configuración". Guardado por la acción `editar_alertas` de `view_sesiones.py` |
| `whatsapp/services_round_robin.py` | Round-robin (lock + traza), delega el pool |
| `whatsapp/forms.py` (`AsignarAgenteForm`) | Dropdown manual, pool por sesión |
| `crm/helpers_correo_flujo.py` | Notificación del flujo a asesores disponibles de la sesión |
| `crm/motor_flujo_chatbot.py` | Motor del chatbot tradicional |
| `agents_ai/ai_actions/dpchatbots_crm.py` | Generación/explicación de flujos con IA |
| `whatsapp/models.py` | `PerfilSesionWhatsApp`, `DisponibilidadAgente`, `ConversacionWhatsApp`, `HistorialAsignacion`, `AsignacionAutomatica` |
| `whatsapp/view_sesiones.py` + `_modal_usuarios.html` | UI para configurar el equipo del número |
