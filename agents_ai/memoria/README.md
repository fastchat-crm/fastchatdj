# agents_ai/memoria — memoria del agente

Dos memorias distintas, no confundirlas:

| Archivo | Para qué es |
|---|---|
| `historial.py` | `DjangoChatMessageHistory` — memoria CONVERSACIONAL: los mensajes de UNA conversación, guardados en la tabla `MessageStore`. Es lo que permite "agregale otra al pedido" dentro del mismo chat. `get_recent(n)` trae los últimos n con LIMIT (no carga todo), filtra mensajes internos `LISTA_GUARDADA:`. |
| `rag_conversaciones.py` | Memoria RAG por AGENTE — conocimiento aprendido ENTRE conversaciones. FAISS en `media/vectorstores/agente_<id>_memoria/`. Se alimenta de: (1) cada pregunta→respuesta válida en vivo (`guardar_interaccion_async`, hilo background con debounce), y (2) el resumen de cada conversación cerrada (`guardar_conocimiento`, se llama desde `resumir_conversacion`). Se consulta en cada mensaje (`recuperar_memoria`, bloque compacto k=3 ≤900 chars, excluye la conversación actual). Solo conversaciones REALES de WhatsApp escriben — los chats de prueba no contaminan. |

Escritura entre procesos: cargar + agregar + guardar corre bajo un candado por
agente en Redis (`_candado_memoria_agente`, clave `memoria_rag_indice_<id>` vía
`whatsapp.estado_compartido`, valor = token propio y se libera solo si sigue
siendo el nuestro: DEL condicional en Lua en Redis, o comparar y borrar en la
caché local si Redis no responde; TTL 120 s; espera hasta 15 s en el hilo de fondo de cada
mensaje y 1 s en `guardar_conocimiento`, que corre en el hilo de quien cierra
la conversación; si no lo obtiene omite ese recuerdo). Si Redis no responde, `estado_compartido` cae a la caché del
proceso; si el candado falla, se escribe sin candado y queda en el log (falla
abierta). El guardado es atómico (`rag/indice_atomico.py`).

Costos: escribir = 1 embedding (el mismo vector sirve para dedupe e indexado);
leer = 0 embeddings extra si llega `query_vector`. Tope 4.000 docs por agente,
dedupe por similitud ≤0.05. Switch por agente: `AgentesIA.memoria_rag_activa`.

Umbral de relevancia en lectura: `recuperar_memoria` descarta recuerdos con
distancia L2² mayor a `umbral_distancia` (default `_UMBRAL_RELEVANCIA = 1.4` ≈
coseno 0.3 con embeddings normalizados) — antes se inyectaba el top-k aunque no
tuviera relación con la pregunta, gastando tokens del prompt.
