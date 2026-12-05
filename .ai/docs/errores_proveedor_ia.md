# Errores de los proveedores de IA: un solo clasificador

Lote "clasificador de errores" (2026-11-28). Sale de la revisión `.ai/docs/estudio_moai_ia.md` (claves-1, claves-2 y el
botón Probar). Sin migraciones y sin cambios de pantalla, salvo el texto del resultado de "Probar".

## Qué se arregló

1. Un límite de ritmo (HTTP 429 por velocidad) se trataba como cupo agotado y pausaba la clave global hasta fin de
   período. Ahora deja una pausa corta.
2. Un filtro de contenido del proveedor (Huawei lo manda como HTTP 403) desactivaba la clave. Ahora no la toca.
3. El botón "Probar" apagaba la clave ante cualquier error sin clasificar, por ejemplo un tiempo de espera agotado.
   Ahora solo la apagan una credencial rechazada o el cupo agotado.

## Las seis clases (`crm/errores_ia.py`)

`clasificar(error)` recibe la excepción (recorre su cadena de causas), la respuesta HTTP, el cuerpo ya leído o un texto.
No importa Django ni los SDK, no guarda y nunca lanza.

| Clase | Cuándo | Qué le pasa a la clave (`crm.topes_ia.registrar_error_de_clave`) | Aviso |
|---|---|---|---|
| `credencial` | 401, clave inválida, vencida, revocada o reportada como filtrada | Se desactiva | Sí |
| `cupo` | Saldo o cuota del período agotados de verdad | Global: pausa hasta fin de su período (o del día, si la cuota es diaria). De un cliente: se desactiva, como antes | Sí |
| `ritmo` | 429 por velocidad (por segundo o por minuto), con o sin `Retry-After` | Pausa corta: lo que pida `Retry-After`, entre 5 s y 5 min; 60 s si no lo dice. Sigue activa | Sí |
| `contenido` | El filtro de seguridad rechazó el texto | Nada | No |
| `pasajero` | Tiempo de espera, 5xx, 408, 409, red | Nada | No |
| `desconocido` | Modelo inexistente, permiso (403 sin más datos), solicitud mal formada, error propio | Nada; queda anotado en `msgerror` y en el registro | No |

Orden de decisión: manda el **código HTTP real**; después los **códigos de máquina del cuerpo** (`error.code`,
`error.type`, `error.status`, `error_code`, `details.error_code`, `quotaId`); el **texto solo decide como último
recurso**, cuando no hay respuesta HTTP. Ante la duda entre cupo y ritmo se elige ritmo, que no apaga nada.

Sin respuesta HTTP, un `401` o un `402` que solo aparecen en el texto no bastan: hace falta además una frase de
credencial o de saldo. Así un `KeyError('401')` o un id repetido «(401)» de la base quedan en `desconocido` y no tocan
la clave. Límite conocido: un 401 real de otro servicio que se escape dentro de la llamada (por ejemplo una herramienta
que consulta el sistema del cliente) sí contaría como credencial; hoy herramientas, embeddings, Weaviate y el registro
de consumo atrapan sus errores dentro del consultor.

## A quién se avisa

Un aviso por clave y por clase al día (`topes_ia._avisar_de_clave`, marcas en `whatsapp.estado_compartido`), igual
desde cualquier punto de uso:

| Clave | `credencial` | `cupo` | `ritmo` |
|---|---|---|---|
| Global | Administrador, con enlace a Claves y proveedores | Administrador (una vez por período de la pausa) | Administrador |
| De un cliente | Su dueño (`clave.perfil.usuario`), con el texto simple de `texto_de_error` y enlace a `/crm/entrenamiento/`. El administrador recibe un aviso informativo con el nombre del cliente y sin enlace a una pantalla donde esa clave no aparece | Igual que credencial | Solo su dueño: la capacidad la resuelve él con su proveedor |

- Si el dueño de la clave es un administrador, recibe un solo aviso (el suyo, con enlace a Claves y proveedores).
- El cuerpo de las notificaciones se pinta como HTML: el alias de la clave y el nombre del cliente van escapados.
- Si el aviso al dueño no se puede guardar, la marca se quita para reintentar y el aviso al administrador lo dice.
- Ni el aviso, ni `msgerror`, ni la traza, ni el registro llevan la clave: todo pasa por `errores_ia.texto_seguro`,
  que tapa la clave de la key y lo que tenga forma de credencial. Si algo propio falla mientras se atiende el error
  del proveedor, se registra con `errores_ia.traza_propia` (la traza del fallo propio, sin las excepciones
  encadenadas): `logger.exception` escribiría también el texto crudo del proveedor.

## Qué devuelve cada proveedor

Las respuestas de ejemplo están como pruebas en `crm/test_errores_ia.py` (una tabla por proveedor).

| Proveedor | Ritmo | Cupo | Credencial | Contenido | Pasajero |
|---|---|---|---|---|---|
| OpenAI y compatibles | 429 `rate_limit_exceeded` (tipo `requests` o `tokens`), con `retry-after` | 429 `insufficient_quota`, `billing_not_active`, `billing_hard_limit_reached` | 401 `invalid_api_key` | 400 `content_policy_violation`; Azure 400 `content_filter` | 500, 503, tiempo agotado, sin conexión |
| Huawei MaaS | 429 `ModelArts.81101` (por segundo o por minuto), `81114` y `81111` (tokens por minuto), `81116`, `APIG.0308` | 403 `ModelArts.81112` (cuenta en mora) | 401 `ModelArts.81003`, 400 `ModelArts.81002` | **403** `ModelArts.81011` | 500 `81102`, 503 `81104`, 504 `81110` |
| DeepSeek | 429 "Rate Limit Reached" | **402** "Insufficient Balance" | 401 "Authentication Fails" | 400 "Content Exists Risk" | 500, 503 |
| Gemini | 429 `RESOURCE_EXHAUSTED` con `quotaId` por minuto y `RetryInfo.retryDelay`; código nuevo `rate_limit_exceeded` | 429 con `quotaId` **PerDay** o código `quota_exceeded` (cuota diaria); 402 `payment_required`; "prepayment credits are depleted" | **400** `API_KEY_INVALID`; 403 "reported as leaked" | Bloqueo `SAFETY`, `prohibited_content`, `blocklist` | 500 `INTERNAL`, 503 `UNAVAILABLE`, 504 `DEADLINE_EXCEEDED` |
| Claude | 429 `rate_limit_error` con `retry-after` | 429 `rate_limit_error` con `details.error_code = enforced_spend_limit_reached` (sin `retry-after`); 400 "credit balance is too low"; 402 `billing_error` | 401 `authentication_error` | 400 "Output blocked by content filtering policy" | 500 `api_error`, 504 `timeout_error`, 529 `overloaded_error` |

Notas:

- Huawei MaaS no tiene un 429 de cupo: todos sus 429 son de ritmo. Es la única clave global de hoy.
- Gemini usa el mismo 429 `RESOURCE_EXHAUSTED` para el límite por minuto y para la cuota diaria. Los separa el
  `quotaId`. La cuota diaria pausa la clave global hasta fin del día, no hasta fin de mes.
- Un 403 sin código de contenido ni de credencial (permiso, país no admitido, cuenta bloqueada para un modelo) es
  `desconocido`: la clave no se toca.

## La pausa corta

- Marca `topes_ia:pausa_ritmo:<id>` en `whatsapp.estado_compartido`, para claves globales y de clientes.
- `claves_para` deja la clave en pausa al final y `clave_disponible` prefiere su respaldo. **Si no hay otra clave, la
  que está en pausa sigue respondiendo**: con una sola clave en la plataforma, cortar la IA durante la pausa pasaría
  conversaciones a un asesor y dejaría la IA apagada en ellas por un límite de segundos.
- "Reactivar" en Claves y proveedores quita también esta pausa.
- El reintento acotado ya lo hace el SDK (`LLM_MAX_RETRIES = 1` en `agents_ai/providers/base.py`).

## Filtro de contenido en mensajes entrantes

`topes_ia.pasar_a_persona(conversacion)` pausa la IA en esa conversación y siempre deja a alguien avisado:

- Si la conversación ya tiene asesor (pasa cuando el bot se reactivó en una conversación asignada), no se reasigna:
  el asesor recibe el aviso y el contacto el mensaje de traspaso (`auto_asignar_agente(...,
  avisar_si_ya_asignado=True)`).
- Si no tiene asesor, se le asigna uno con el reparto de siempre, con el mismo aviso y el mismo mensaje.
- Si no hay a quién pasarla, el contacto recibe el texto de espera y el dueño de la cuenta (`sesion.usuario`) una
  notificación con el contacto y el enlace a la conversación, una vez por conversación y día.

El aviso al asesor lleva el motivo `ia_sin_respuesta` («La IA no pudo responder un mensaje del contacto»,
`helpers_asignacion.MOTIVOS_LABEL`). El corte por tope (`pasar_a_humano`) no cambia: `_derivar` recibe este
comportamiento por parámetro (`avisar_siempre`).

## Dónde se usa

Todos llaman a `topes_ia.registrar_error_de_clave(clave, error, origen=...)`, que devuelve
`ErrorDeClave(clase, efecto, clasificacion, pausa_seg)`. Los guardados van en savepoints (`ATOMIC_REQUESTS=True`) y, si
algo propio falla, la clave no se toca.

| Punto | Archivo | Qué hace además |
|---|---|---|
| Mensajes entrantes | `whatsapp/procesar_mensaje._atender_error_de_ia` | `contenido`: no prueba otra clave y pasa la conversación a una persona (`topes_ia.pasar_a_persona`, ver arriba). El resto: sigue con la clave siguiente; si ninguna responde, el texto genérico de siempre. Un fallo posterior a la respuesta del proveedor (envío, guardado) es propio y no toca la clave |
| Widget | `crm/chat_widget.widget_mensaje_view` | Prueba hasta 3 claves. Mensaje genérico: 503, 422 si fue contenido, 500 si no se pudo clasificar |
| Servicio web | `crm/api_ia.consultar_ia_view` | Pasa al respaldo (`clave_disponible(..., excluir=probadas)`). Responde `PROCESSING_ERROR` 500 con texto genérico |
| Chat de prueba | `crm/view_chat_agente._clasificar_error_llm` | Con clave de la plataforma, texto genérico sin proveedor, modelo ni alias |
| Comentarios | `agents_ai/ai_actions/comentarios_social.clasificar_comentario` | Solo cuenta el error del proveedor (`IAProveedorError`), no una respuesta que no es JSON |
| Probar y Probar todas | `crm/view_mientrenamiento._probar_apikey_simple` y la acción `testapikey` | El resultado dice la clase en palabras simples (`topes_ia.texto_de_error` y `titulo_de_error`). Si la prueba no llegó al proveedor (falta la Base URL, por ejemplo) lo dice y agrega el detalle del fallo con la clave tapada. La espera se dice en minutos desde 120 s |
| Entrenamiento | `crm/models.py`, vectorizado de enlaces | Solo `credencial` desactiva la clave |

## Claves que ya estaban pausadas o desactivadas

El lote no cambia ninguna. Para verlas, solo lectura:

    SELECT id, alias, proveedor, modelo, es_global, perfil_id, fecha_modificacion, LEFT(msgerror, 200) AS motivo
    FROM crm_apikeyia
    WHERE status = TRUE AND estado = FALSE
    ORDER BY es_global DESC, fecha_modificacion DESC;

Motivos sospechosos de mala clasificación: `403`, `sensitive`, `ModelArts.81011`, `timeout`, `timed out`,
`Connection`, `502`, `503`, `504`, y `Quota/rate limit` cuando el texto habla de `rate limit`, `per minute`,
`per second` o `ModelArts.81101` y no de saldo. Las claves globales en pausa por cupo no están en la base: son marcas
`fastchatdj:estado:topes_ia:sin_cupo:<id>` en Redis (`redis-cli --scan --pattern 'fastchatdj:estado:topes_ia:sin_cupo:*'`
y `redis-cli TTL <clave>`), y se ven como "Sin cupo" en Configurar IA › Claves y proveedores.

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_errores_ia

Una por clase y por punto de uso, más las respuestas de ejemplo de cada proveedor.
