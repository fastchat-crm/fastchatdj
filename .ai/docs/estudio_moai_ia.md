# Estudio de MoAI: claves de IA, imágenes, consumo, equipos y consola

Fecha: 2026-11-28. Para el dueño de MensajerIA y su equipo.
Complementa `.ai/docs/diseno_moai.md`, que cubre el diseño visual. Aquí no se repite nada visual.

## Cómo leer este documento

- **Solo lectura.** Se leyó código. No se ejecutó nada, no se abrió ninguna base de datos y no se llamó a ningún servicio externo. Ninguna afirmación está probada en ejecución.
- **Sin secretos.** No se abrieron archivos de credenciales ni de configuración con claves. Si un archivo de código trae una clave escrita, solo se dice dónde está.
- **Rutas abreviadas:**
  - `MoAI:` es `/home/iamanager/moodle-assistant-ai/`.
  - `prod:` es `/home/fastchat/fastchatdj/` (producción).
  - `stg:` es `/home/fastchat/staging_diseno/fastchatdj/` (staging).
  - `prop:` es `/home/fastchat/staging_diseno/propuestas/`.
  - `prod=stg:` quiere decir que el archivo es igual en los dos árboles. Se comparó hoy con `diff`.
- **Versión revisada de MoAI:** rama `master`, último commit `2fdaf3f8` del 24-sep-2026, sin cambios sin guardar. Es el único repositorio en ese servidor.
- **Staging cambia mientras se lee.** Los números de línea de `stg:` pueden moverse. Hay que revisarlos contra la versión final de cada lote.
- **Niveles de certeza:**
  - "Verificada": dos verificadores la confirmaron, uno leyendo MoAI y otro leyendo MensajerIA.
  - "Hipótesis": se deduce del código y falta probarla.
  - "No confirmado": no se encontró evidencia.
- **Contexto del producto:** manda `prop:modelo_perfiles.md`. El administrador configura la IA. El cliente nunca ve claves, modelos, precios, costos ni consumo (`prop:modelo_perfiles.md:8-18`).
- **Sobre la marca:** MoAI se nombra aquí solo como objeto de estudio. No se copian sus nombres, textos ni su identificador HTTP a ningún archivo del producto.

Contenido: (a) resumen, (b) MiniMax y clave por defecto, (c) cómo lo hace MoAI por área, (d) brechas verificadas, (e) brechas dudosas o refutadas, (f) lo que MensajerIA ya hace mejor, (g) lo no cubierto y lo no confirmado, (h) lotes propuestos.

---

## (a) Resumen para el dueño

**Qué es MoAI para nosotros.** Es un asistente de IA para aulas Moodle, con el mismo origen técnico que MensajerIA. No es un CRM. Ya resolvió problemas de operación de IA que nosotros apenas empezamos a tener: varias claves, cupos, costos e imágenes. Lo útil no son sus pantallas, sino sus lecciones de operación.

**Dato que cambia la prioridad.** El lote "clave por defecto" ya está en el árbol de producción. Sus archivos son iguales en producción y en staging (`prod=stg:crm/claves_defecto.py`, `crm/view_centro_ia_claves.py`, `crm/templates/crm/centro_ia/_claves_defecto.html`, `whatsapp/procesar_mensaje.py`; `crm/topes_ia.py` difiere en una línea, la 105). Varios "errores del lote" son entonces arreglos de algo publicado. No confirmado: si el servicio en marcha ya cargó ese código.

**Qué conviene traer, en orden de prioridad** (los códigos llevan a la tabla de la sección d):

1. **Distinguir los errores del proveedor antes de tocar una clave** (claves-1, claves-2). Hoy un límite de ritmo que dura segundos pausa la clave global hasta fin de mes. Un filtro de contenido la desactiva. MoAI sufrió los dos casos y los separó. Esfuerzo chico, sin migración.
2. **Quitar modelo, tokens y costo de la respuesta del widget público** (catalogo-1). Cualquier visitante los puede leer. Choca con el modelo de perfiles. Esfuerzo chico.
3. **No ofrecer lo que todavía no existe** (claves-4). La pantalla deja elegir una clave de imágenes y sugiere MiniMax. Pero MiniMax no es proveedor y nada usa esa clave. Ocultarlo, o publicarlo junto con MiniMax.
4. **Imágenes como un paquete completo** (imagenes-2 a imagenes-9, catalogo-8). De MoAI se trae el flujo: generar en segundo plano con estado, probar la clave sin cobrar, precio por imagen y controles de gasto. El cliente de imágenes debe ser el nuestro, que es más seguro.
5. **Costos confiables** (catalogo-2, catalogo-3, catalogo-4, catalogo-7, catalogo-9). Una sola tabla de precios. Precio según quién sirve el modelo. Costo guardado en cada llamada. Un solo punto que registra. Consumo atribuido al cliente aunque use la clave de la plataforma.
6. **Trato propio para Huawei** (claves-3). Es la única clave global de hoy según el diseño (`prop:clave_por_funcion.md:13`). Riesgo de respuestas vacías: es una hipótesis, falta revisar las trazas.
7. **Corregir Equipos de marca antes de publicarlo** (agentes-1 a agentes-7). No usa la clave que elige el administrador. Los límites que escribe la marca entran como instrucciones. Los ejemplos están en prosa y se pide JSON.
8. **Que la consola hable de IA** (consola-1, consola-3). Un bloque de IA en el Resumen, una cola "Requiere tu atención" y un aviso fijo cuando no hay clave de uso general.
9. **Proteger el agente de conversación** (agentes-17, agentes-18). Historial del prompt, reglas fijas que el cliente no pueda borrar, limpieza del mensaje entrante y plantilla por defecto sin voseo.
10. **Revisión asistida de precios y panel de tareas programadas** (catalogo-12, consola-6). En dos pasos cada uno. El primero no pide migración.

**Qué NO traer:**

- **Créditos, licencias y saldo.** MoAI cobra por uso al docente. Aquí el cliente no ve costos (`prop:modelo_perfiles.md:18`).
- **Clave por plantilla o por integrante a la vista del cliente.** Aquí el cliente nunca ve claves ni modelos.
- **Los números de proveedor.** En MoAI el 8 es MiniMax (`MoAI:agents_ai/models/models_ia.py:613`). Aquí el 8 es Ollama local (`prod=stg:crm/models.py:1002`). Mapear siempre por nombre.
- **Su manejo de la clave.** La muestra en pantalla y la deja completa en un atributo (`MoAI:templates/agents_ai/tokens/form.html:187`).
- **Su cliente de imágenes.** Descarga direcciones del proveedor sin validar (`MoAI:agents_ai/providers/images/minimax.py:99-103`).
- **Sus tiempos de espera y reintentos.** Espera de 90 a 180 segundos porque genera material de curso. Un chat de WhatsApp o Instagram necesita respuesta en segundos.
- **"Pedir esperar" ante un límite de ritmo.** En un canal entrante ese mensaje del cliente final se pierde. Aquí hay que pasar al respaldo o al asesor.
- **La tarea que cambia precios sola.** Aquí el costo alimenta topes que cortan la IA a clientes.
- **Sus defectos:** "Entrar como" por enlace GET, textos con voseo, filtro de clientes que recorre usuarios uno por uno y botón Probar que apaga la clave ante un tiempo agotado.
- **Su marca**, sus textos y su identificador HTTP (`MoAI:agents_ai/precios_ia.py:40`).

**Lo que MensajerIA ya hace mejor** (detalle en la sección f): la clave nunca sale a pantalla; cadena de respaldo y topes por plataforma, cliente y agente con paso a un asesor; cambios de clave con "simular y confirmar"; IA de la plataforma apagada por defecto para cada cliente; y un script de imágenes más seguro que el cliente de MoAI.

**Límites de este estudio.** Nada se probó en ejecución. Hay partes grandes de MoAI que nadie revisó, entre ellas su chat web con paso a persona y su búsqueda de conocimiento (sección g). 16 brechas resultaron dudosas o ya resueltas en MensajerIA (sección e).

---

## (b) Respuesta directa: MiniMax para imágenes y clave por defecto

### b.1 Cómo registra MoAI la clave de MiniMax para imágenes

1. **Es una fila más de la tabla de claves.** No hay tabla ni pantalla aparte. El proveedor es el número 8, MiniMax. Evidencia: `MoAI:agents_ai/models/models_ia.py:606-614` y `634-649`.
2. **Campos que se llenan:** la clave, un endpoint opcional, el modelo (`image-01` o vacío) y un alias. Evidencia: `MoAI:agents_ai/models/models_ia.py:636-657`.
3. **Interruptor "Solo para imágenes".** Es una casilla de la clave. Si está activa, la clave no entra al chat de texto. Evidencia: `MoAI:agents_ai/models/models_ia.py:708-713` (campo), `:785` (el resolvedor del chat la excluye) y `:832`.
4. **Se carga por formulario**, en la pantalla de claves. La clave se guarda en texto plano. Evidencia: `MoAI:agents_ai/models/models_ia.py:636-640`. MoAI tiene un campo cifrado listo (`MoAI:core/crypto.py:68`), pero nadie lo usa: no hay ninguna referencia fuera de ese archivo.
5. **Se prueba con un botón propio**, "imagen de prueba". Genera una imagen de 512×512, no cobra y no guarda registro. Evidencia: `MoAI:agents_ai/funciones_tokens.py:638-695`; botón en `MoAI:templates/agents_ai/tokens/form.html:300`.
6. **La prueba de chat no falla con una clave de imagen.** Si el modelo de la clave es de imagen, la prueba de chat usa el modelo de texto por defecto del proveedor. Evidencia: `MoAI:agents_ai/funciones_tokens.py:49-60`.
7. **Siembra por script:** existe `MoAI:scripts/seed_keys_imagenes.py:35-37`. No se reabrió hoy ese archivo.

### b.2 Cómo la usa

1. **No hay una clave global de imágenes.** Las imágenes de un curso usan solo la clave asignada al experto "imágenes" del equipo de su plantilla. Sin clave asignada, esa plantilla no genera imágenes. Evidencia: `MoAI:agents_ai/providers/images/servicio.py:45-57`.
2. **El modelo lo corrige el sistema.** Si el modelo de esa clave no es de imagen, usa el modelo de imagen por defecto del proveedor (`image-01` en MiniMax). Evidencia: `MoAI:agents_ai/providers/images/servicio.py:61-64`; `MoAI:agents_ai/providers/catalogo_images.py:8`.
3. **La llamada:** `POST {base}/image_generation`, con `Authorization: Bearer` y cuerpo JSON: `model`, `prompt` cortado a 1.500 caracteres, `aspect_ratio`, `response_format` en `base64` y `n` en 1. La base por defecto es `https://api.minimax.io/v1` y se puede cambiar por parámetro. Evidencia: `MoAI:agents_ai/providers/images/minimax.py:38-41` y `74-86`.
4. **Solo tres proporciones:** 1:1, 16:9 y 9:16, calculadas desde ancho y alto. Evidencia: `MoAI:agents_ai/providers/images/minimax.py:62-65`.
5. **Lectura de la respuesta:** primero el código HTTP. Después `base_resp.status_code`: si no es 0, es error. Después `data.image_base64[0]`. Si no hay base64, descarga `data.image_urls[0]`. Evidencia: `MoAI:agents_ai/providers/images/minimax.py:87-104`.
6. **Respaldo cuando nadie pasa clave** (por ejemplo, en una prueba): busca una clave activa del proveedor 8, primero las de solo imágenes y luego la predeterminada. Evidencia: `MoAI:agents_ai/providers/images/minimax.py:43-57`.
7. **Costo:** 0,0035 USD por imagen para `image-01`, en una tabla del código. Evidencia: `MoAI:agents_ai/providers/catalogo_images.py:11-13`. El precio sale de un comentario. No se contrastó con la lista de precios actual.
8. **Espera:** 180 segundos por defecto. Evidencia: `MoAI:agents_ai/providers/images/minimax.py:67`.

### b.3 Cómo marca MoAI la clave por defecto de cada función

En el código revisado hay **tres marcas**, no una por función:

| Marca | Qué hace | Cuántas | Evidencia |
|---|---|---|---|
| Predeterminada (botón estrella) | Responde el chat cuando el cliente no tiene clave propia | Una en toda la plataforma. Al marcar una, se desmarcan las demás | `MoAI:agents_ai/models/models_ia.py:686-691`; `MoAI:agents_ai/funciones_tokens.py:383-391`; `MoAI:templates/agents_ai/tokens/form.html:154-157` |
| Vectoriza el material (botón vector) | Genera los embeddings del conocimiento | Una. Solo se deja marcar si la clave puede vectorizar | `MoAI:agents_ai/models/models_ia.py:692-707`; `MoAI:agents_ai/funciones_tokens.py:394-408`; `MoAI:templates/agents_ai/tokens/form.html:161-164` |
| Solo para imágenes (casilla) | Saca la clave del chat y la reserva para imágenes | Varias | `MoAI:agents_ai/models/models_ia.py:708-713` |

Reglas que acompañan a esas marcas:

- **Sin predeterminada, MoAI no responde.** No toma "cualquier clave activa". Devuelve vacío y avisa al administrador. Evidencia: `MoAI:agents_ai/models/models_ia.py:793-798` y `826-835`.
- **Orden al resolver el chat:** primero las claves asignadas a la licencia del cliente, después la predeterminada. Las que llegaron a su tope se saltan. Evidencia: `MoAI:agents_ai/models/models_ia.py:785-824`.
- **Clave por experto.** Además de las marcas, cada plantilla puede fijar una clave por rol. Así se elige la de imágenes. Evidencia: `MoAI:agents_ai/models/models_ia.py:119-133` y `245-266`.
- **No existe "clave por defecto de imágenes".** Tampoco aparecen las marcas "lee fotos y PDF" ni "permite editar imágenes". Si se vieron en pantalla, vienen de un despliegue que no es este código: no confirmado.

### b.4 Diferencias con lo que MensajerIA está construyendo

| Tema | MoAI | MensajerIA | Qué conviene |
|---|---|---|---|
| Número de MiniMax | 8 (`MoAI:agents_ai/models/models_ia.py:613`) | El 8 es Ollama local (`prod=stg:crm/models.py:1002`). El diseño propone el 9 (`prop:proveedor_minimax.md:44-48`) | Mapear por nombre, nunca por número |
| "Solo imágenes" | Casilla por clave | Capacidad del modelo, en un diccionario (`prod=stg:crm/claves_defecto.py:40-57`) | Mantener lo nuestro: no puede quedar una clave "solo imágenes" con un modelo de chat |
| Dónde se guarda "por defecto" | Columna booleana en la clave | Id de la clave en un parámetro del sistema (`prod=stg:crm/claves_defecto.py:25-28`), con simular y confirmar (`prod=stg:crm/view_centro_ia_claves.py:90-150`) | Mantener. Sumar un candado al desactivar la clave elegida |
| Clave de imágenes | Por plantilla, en el experto "imágenes" | Una para toda la plataforma, elegida por el administrador | Mantener: el cliente no ve claves |
| Sin clave elegida | No responde y avisa en todas las pantallas | Los chats de clientes no responden con la plataforma (`prod=stg:crm/claves_defecto.py:167-173`). Las funciones del sistema caen a la global marcada o a la más nueva (`prod=stg:crm/ia_config.py:225-238`). El aviso solo sale dentro de Configurar IA (`prod=stg:crm/templates/crm/centro_ia/_claves_defecto.html:13` y `19-21`) | Sumar un aviso fijo fuera de esa pantalla |
| Errores del proveedor | Seis casos (`MoAI:agents_ai/funciones_tokens.py:163-306`) | Dos casos: cupo o credencial (`prod=stg:crm/topes_ia.py:136-196`) | Un clasificador único |
| Cliente de imágenes | Descarga direcciones, no valida la imagen | Script que solo acepta base64 y valida con Pillow (`prod=stg:scripts/imagen_de_prueba_minimax.py:78-107`) | Usar el script como base del cliente real |
| Proporciones | 1:1, 16:9 y 9:16 | 4:5 y 1:1 (`prod=stg:scripts/imagen_de_prueba_minimax.py:33-34`) | Una tabla única con las cuatro |
| Prueba de la clave de imagen | Sí, sin cobrar | No existe. La prueba es de chat (`prod:crm/view_mientrenamiento.py:48-55`) | Agregarla |
| Costo por imagen | Tabla en USD por imagen | Precio por millón de tokens. El diseño propone 1 imagen = 1.000 tokens (`prop:proveedor_minimax.md:166-171`) | Sembrar la fila exacta antes de la primera imagen |
| Clave en pantalla | Primeros 16 y últimos 4 caracteres, y completa en un atributo | Solo los últimos 4, calculados en el servidor (`prod=stg:crm/claves_defecto.py:75-93`) | Mantener lo nuestro |
| Estado | Subsistema completo | Clave por defecto: en el árbol de producción. MiniMax: solo diseño y un script (`prop:proveedor_minimax.md:3`) | Ver errores abajo |

### b.5 Errores probables a corregir

**Ya están en el árbol de producción (son arreglos, no ajustes de lote):**

1. **Un límite de ritmo pausa la clave global hasta fin de mes** (claves-1). La lista de palabras de cupo incluye "rate limit", "too many requests" y el código 429. La pausa dura hasta el fin del período de la clave, que por defecto es un mes. Evidencia: `prod=stg:crm/topes_ia.py:136-149` y `176-188`; `prod=stg:crm/models.py:1054-1056`. Atenuante: el administrador recibe un aviso y puede reactivar.
2. **Un filtro de contenido desactiva la clave** (claves-2). La lista de "error de API" incluye "403" y "permission denied". Huawei responde 403 cuando su filtro bloquea un texto. Evidencia: `prod=stg:whatsapp/procesar_mensaje.py:1146-1154` y `1169-1172`; `prod=stg:crm/topes_ia.py:189-191`.
3. **El botón Probar apaga la clave ante cualquier error no clasificado**, por ejemplo un tiempo agotado. Evidencia: `prod:crm/view_mientrenamiento.py:93-96`.
4. **Se ofrece una clave de imágenes que no se puede registrar ni usar** (claves-4). La pantalla nombra MiniMax `image-01`. La lista de proveedores termina en 8. La lista de modelos no trae ninguno de imagen y el campo valida contra esa lista. Ningún código pide esa clave. Evidencia: `prod=stg:crm/templates/crm/centro_ia/_claves_defecto.html:34-37`; `prod=stg:crm/models.py:995-1003` y `1009-1010`; `prod=stg:crm/claves_defecto.py:124-136`.
5. **Una clave de imagen propia de un agente puede entrar al chat.** El filtro "no es de imágenes" está en la clave por defecto, no en las claves propias del agente. Evidencia: `prod=stg:crm/ia_config.py:221` y `235`; `prod=stg:crm/topes_ia.py:255-266`.
6. **El texto crudo del error se guarda sin tapar la clave** (claves-9). Evidencia: `prod=stg:crm/topes_ia.py:189-191`; `prod=stg:whatsapp/procesar_mensaje.py:1139-1142` y `1169-1180`.
7. **Huawei sin trato de razonamiento** (claves-3). Hipótesis: respuestas vacías en llamadas cortas y error 400 en turnos con herramientas. Evidencia del código: `prod=stg:agents_ai/providers/huawei.py:10-21`; `prod=stg:agents_ai/providers/openai_compat.py:33-44`.

**Antes de publicar el lote de MiniMax:**

8. **Proporciones.** El script solo conoce 4:5 y 1:1. La Directora de arte de staging puede pedir 9:16. Si se reutiliza la función tal cual, falla con un error de programa. Evidencia: `prod=stg:scripts/imagen_de_prueba_minimax.py:33-34` y `:80`; `stg:crm/equipos_marca_base.py:49-50`.
9. **Costo.** Sin una fila exacta de precio, `image-01` cae al precio por defecto y contaría 0,0006 USD por imagen en vez de 0,0035. Evidencia: `prod=stg:crm/costos_ia.py:66` y `158-180`; `prop:proveedor_minimax.md:171`.
10. **Errores con HTTP distinto de 200.** El script corta y pierde el código de MiniMax. El host está fijo. Evidencia: `prod=stg:scripts/imagen_de_prueba_minimax.py:28` y `89-90`.
11. **`failed_count` como texto.** Si llega como texto "0", se informaría "contenido bloqueado" por error. Hipótesis: no se sabe cómo lo manda MiniMax. Evidencia: `prod=stg:scripts/imagen_de_prueba_minimax.py:100-101`.
12. **La prueba de una clave de imagen fallaría**, porque hoy la prueba es de chat. Evidencia: `prod:crm/view_mientrenamiento.py:48-55`.
13. **Las imágenes no dejarían consumo.** El origen `contenido_imagen` está declarado y nadie lo escribe. Evidencia: `stg:crm/models.py:1351-1352`.
14. **Números de migración en disputa** (claves-15). En staging hay compilados huérfanos `0072_apikeyia_proveedor_minimax` y `0073_consumo_ia_marca` sin su archivo fuente. El diseño de MiniMax todavía dice que tomaría la 0071. Evidencia: `stg:crm/migrations/__pycache__/`; `prop:proveedor_minimax.md:54-57`.

**Antes de publicar Equipos de marca junto con la clave por defecto:**

15. **El motor de marca no usa la clave de uso general elegida** (agentes-1). Toma cualquier clave global activa, ordenada por la marca antigua y por id, y no descarta claves de imagen. Evidencia: `stg:crm/equipos_marca_claves.py:19-34`. La función prevista existe y nadie la llama: `prod=stg:crm/claves_defecto.py:176-189`.
16. **Al unirlos, las marcas sin tope mensual se quedan sin contenido.** La función devuelve vacío si el cliente no tiene tope. Hay que decidirlo a propósito. Evidencia: `prod=stg:crm/claves_defecto.py:183-184`.
17. **El consumo con claves de la plataforma no se atribuye al cliente en Uso y costos** (catalogo-7). Evidencia: `prod=stg:crm/uso_ia.py:79-88`; `stg:crm/equipos_marca_motor.py:283-284`.
18. **Bloques marcados SOLO-STAGING dentro de vistas reales** (consola-19). Evidencia: `stg:crm/view_centro_ia.py:188-191`.

---

## (c) Cómo lo hace MoAI, por área

Cada punto lleva su evidencia. Las precisiones de los verificadores ya están incorporadas.

### c.1 Claves y proveedores de IA

- **Proveedores.** Siete de chat: Gemini (2), OpenAI (3), Claude (4), Ollama (5), DeepSeek (6), Huawei MaaS (7) y MiniMax (8). Cada uno es una clase con un contrato común y el resto del código solo pide el proveedor por su número. Evidencia: `MoAI:agents_ai/models/models_ia.py:606-614`; `MoAI:agents_ai/providers/llm/__init__.py:26-45` y `144-160`; `MoAI:agents_ai/providers/llm/base.py:86-140`.
- **Vectorizador local sin nube.** Además de los siete, hay un proveedor de embeddings que corre en CPU y no envía contenido a terceros. Evidencia: `MoAI:agents_ai/providers/llm/fastembed_local.py:1-5`; `MoAI:agents_ai/databuilder/conector.py:147-150`.
- **Huawei MaaS.** Es compatible con OpenAI. El orden del endpoint es: el propio de la clave, luego un parámetro global, luego el valor por defecto. Tiene dos arreglos propios. Uno: guarda y reenvía el campo de razonamiento, porque sin él la segunda llamada de un turno con herramientas da error 400. Dos: apaga el razonamiento cuando el tope de salida es de 4.000 tokens o menos, porque si no el modelo gasta todo en razonar y devuelve texto vacío. Evidencia: `MoAI:agents_ai/providers/llm/huawei.py:24`, `27-74`, `80-85` y `87-110`.
- **MiniMax chat.** Compatible con OpenAI, con base por defecto `https://api.minimax.io/v1`. No vectoriza salvo que la clave declare un modelo de embeddings. Evidencia: `MoAI:agents_ai/providers/llm/minimax.py:27-50`; `MoAI:agents_ai/providers/llm/__init__.py:139-141`.
- **MiniMax imágenes.** Es un módulo aparte del chat. Ver la sección b.2.
- **Endpoint pegado completo.** Si el administrador pega la dirección completa de la llamada, el sistema la recorta a la base. Solo recorta el endpoint propio de la clave, no el parámetro global. Evidencia: `MoAI:agents_ai/providers/llm/base.py:27-45`; `MoAI:agents_ai/providers/llm/huawei.py:83-85`.
- **Tiempos y reintentos.** 90 segundos de espera y cero reintentos del SDK. Los reintentos los decide el código de arriba. Evidencia: `MoAI:agents_ai/providers/llm/base.py:22-23`.
- **Elección de la clave en cada consulta.** Una sola función. Orden: claves asignadas a la licencia del cliente, luego la predeterminada. Nunca entran las de solo imágenes ni las inactivas. Evidencia: `MoAI:agents_ai/models/models_ia.py:773-824`.
- **Sin predeterminada no hay respuesta.** Devuelve vacío y el producto muestra un aviso. El aviso no sale si alguna clave está asignada a una licencia. Evidencia: `MoAI:agents_ai/models/models_ia.py:793-798` y `826-835`.
- **Clave sobre su tope.** Se salta y se anota un texto de "balanceo" en la clave, con freno de 10 minutos para no escribir en cada consulta. Cuando vuelve a servir, el texto se borra. Evidencia: `MoAI:agents_ai/models/models_ia.py:800-823`.
- **Cambio de clave en plena llamada.** Si una clave cae, se vuelve a pedir clave excluyendo las ya usadas, hasta 3. Solo cambia si el error desactivó la clave. Ante un filtro de contenido, un reintento con la misma. Si ya hubo una escritura, no se repite el pedido. Evidencia: `MoAI:agents_ai/motor_moodle/helper_chat.py:214`, `509-570` y `573-632`.
- **Marcas por función.** Tres: predeterminada, vectoriza y solo imágenes. Ver la sección b.3.
- **Vectorizar.** Prueba en orden: la clave marcada "vectoriza", la del rol de embeddings de la plantilla, la del chat si puede vectorizar y, al final, cualquier clave capaz. La capacidad se decide por proveedor o porque la clave declara un modelo de embeddings. El servicio en la nube de Ollama no ofrece embeddings. Evidencia: `MoAI:agents_ai/motor_moodle/entrenamiento_curso.py:774-815`; `MoAI:agents_ai/providers/llm/__init__.py:49-53` y `77-93`.
- **Clave por experto.** Cada plantilla puede fijar una clave por rol y una segunda para "refinar". Si el rol no tiene clave, cae a un valor global por rol y luego a la clave de la licencia. La segunda clave solo se usa en un experto. Evidencia: `MoAI:agents_ai/models/models_ia.py:119-133` y `245-266`; `MoAI:agents_ai/motor_moodle/nodos/especialista.py:640`.
- **Al eliminar una clave.** Se quita de las claves por rol de las plantillas y se avisa si era la predeterminada. Las demás asignaciones quedan apuntando a la clave borrada y se ignoran, porque la resolución exige clave activa. Evidencia: `MoAI:agents_ai/models/models_ia.py:841-889`; `MoAI:agents_ai/funciones_tokens.py:349-367`.
- **Tope de tokens por período.** Dos campos: tope (0 es sin tope) y período (día o mes). El consumo del período se guarda en caché una hora y se suma en cada registro. El texto aclara que el tope protege la cuota del proveedor y no se mezcla con el saldo del cliente. Evidencia: `MoAI:agents_ai/models/models_ia.py:672-681` y `723-771`; `MoAI:templates/agents_ai/tokens/form.html:197-216`.
- **Máximo de clientes por clave.** Una clave se asigna a licencias de clientes. El máximo se valida al guardar. Evidencia: `MoAI:agents_ai/models/models_ia.py:665-671` y `682-685`; `MoAI:agents_ai/funciones_tokens.py:698-713`.
- **Tarifa propia en créditos.** Opcional por clave. La tarjeta muestra cuántas veces se cobra el costo y avisa si hay pérdida. Evidencia: `MoAI:agents_ai/models/models_ia.py:658-664`; `MoAI:agents_ai/creditos/tarifas.py:271-287`; `MoAI:templates/agents_ai/tokens/form.html:242-250`.
- **Cuatro pruebas de una clave.** Probar una, probar todas, probar los datos del formulario sin guardar y probar imagen. La prueba buena reactiva la clave y limpia el error. Una clave vacía no se prueba. Evidencia: `MoAI:agents_ai/funciones_tokens.py:63-83`, `118-126`, `568-588`, `591-631` y `638-695`.
- **Clasificador de errores.** Separa seis casos. Evidencia, todo en `MoAI:agents_ai/funciones_tokens.py`:
  - Filtro de contenido (`188-224`): no toca la clave. Va antes que la credencial, porque Huawei lo manda como 403.
  - Límite de ritmo pasajero (`225-241`): no toca la clave y pide esperar.
  - Cupo real (`242-258`): desactiva la clave y guarda el motivo.
  - Credencial inválida (`259-268`): desactiva la clave.
  - Modelo inexistente (`269-278`): solo guarda el error.
  - Error pasajero 502, 503, 504 o tiempo agotado (`279-303`): no toca la clave.
  - Los comentarios del código cuentan incidentes reales: una clave buena apagada dos veces por filtro de contenido (`188-193`) y la predeterminada apagada por cinco pedidos seguidos (`225-229`).
- **El botón Probar de MoAI no aplica todo eso.** Trata cualquier 429 como cupo y apaga la clave. También la apaga con errores no clasificados. Evidencia: `MoAI:agents_ai/funciones_tokens.py:91-94`, `127-132` y `144-149`.
- **Protección de la clave: lo bueno.** Las acciones filtran por perfil. Hay aviso global al administrador cuando no queda conexión de IA. No hay claves de respaldo escritas en el código de imágenes. Evidencia: `MoAI:agents_ai/funciones_tokens.py:384`; `MoAI:agents_ai/context_processors.py:15-39`; `MoAI:agents_ai/providers/images/minimax.py:54-57`.
- **Protección de la clave: lo malo.** La clave va en texto plano. La tarjeta muestra los primeros 16 y los últimos 4 caracteres y pone la clave completa en un atributo. El texto crudo del error del proveedor se guarda sin tapar. El campo cifrado que existe no se usa. Evidencia: `MoAI:agents_ai/models/models_ia.py:636`; `MoAI:templates/agents_ai/tokens/form.html:187`; `MoAI:agents_ai/funciones_tokens.py:254` y `264`; `MoAI:core/crypto.py:68`.
- **Alertas por clave.** Umbral diario y mensual, con lista de usuarios a notificar. Evidencia: `MoAI:agents_ai/models/models_ia.py:1100`; `MoAI:agents_ai/funciones_tokens.py:370-381`.

### c.2 Generación de imágenes

- **Cuatro proveedores con un contrato único.** MiniMax, Gemini, OpenAI y un render local. Todos reciben un texto, ancho, alto y tiempo, y devuelven bytes. Evidencia: `MoAI:agents_ai/providers/images/__init__.py:7-12`; `MoAI:agents_ai/providers/images/base.py:4-24`.
- **MiniMax.** Ver la sección b.2. No envía semilla, optimizador de prompt, ancho, alto ni imagen de referencia. No mira `metadata.failed_count`, no limita el tamaño y no valida la imagen. Evidencia: `MoAI:agents_ai/providers/images/minimax.py:74-104`.
- **Gemini.** Dos familias. Los modelos `gemini-*-image` usan `generateContent` y devuelven la imagen en base64; a estos no les envía proporción. Los modelos `imagen-*` usan `predict` con proporción. El código existe; su uso real no está confirmado. Evidencia: `MoAI:agents_ai/providers/images/gemini.py:74-96` y `98-115`.
- **OpenAI y render local.** OpenAI adapta el tamaño al modelo y, si no llega base64, descarga la dirección. El render local dibuja con Pillow un degradado con círculos y cuesta cero. Evidencia: `MoAI:agents_ai/providers/images/openai.py:54-100`; `MoAI:agents_ai/providers/images/plantilla.py:11-17` y `37-77`.
- **No hay edición de imágenes.** Se buscó "redibuj", "subject_reference", "images/edits" y "permite_editar" en código, plantillas y JavaScript: sin resultados. Ningún proveedor recibe imagen de referencia. El parámetro para "lo que se evita" existe en el contrato y nadie lo envía. Evidencia: `MoAI:agents_ai/providers/images/base.py:22`; `MoAI:agents_ai/providers/images/minimax.py:67-81`.
- **Flujo en segundo plano con dirección estable.** Se crea un registro "pendiente" con un identificador y se lanza la generación en una tarea. El contenido se publica de inmediato con una imagen que apunta a una dirección fija. Esa dirección sirve un dibujo "generando" mientras espera, la imagen cuando está lista y un dibujo "no disponible" si falló. Evidencia: `MoAI:agents_ai/providers/images/servicio.py:122-178` y `271-316`; `MoAI:agents_ai/view_imagen_ia.py:26-46`; `MoAI:agents_ai/providers/images/tasks.py:12-18`.
- **Imágenes colgadas.** Las que pasan de 15 minutos se cierran como error. No es una tarea propia: corre al abrir el reporte y desde el reconciliador. Evidencia: `MoAI:agents_ai/providers/images/servicio.py:247-263`; `MoAI:agents_ai/view_imagenes_ia.py:31`; `MoAI:agents_ai/operaciones/reconciliador.py:223-224`.
- **La prueba de imagen sí espera.** Corre dentro de la petición, hasta 90 segundos. Evidencia: `MoAI:agents_ai/funciones_tokens.py:638` y `666`.
- **Dónde se guarda.** En un campo de imagen con ruta por aula, curso, año y mes. Acepta png, jpg, jpeg y webp hasta 10 MB. Los bytes del proveedor se guardan tal cual, con nombre `.png`, sin revisar el formato. Evidencia: `MoAI:agents_ai/models/models_ia.py:1024-1036`; `MoAI:agents_ai/providers/images/servicio.py:306-310`.
- **Registro por imagen.** Descripción, texto enviado, proveedor, modelo, estado, tamaño, créditos, identificador, origen, error (300 caracteres) y tiempo. El texto enviado solo se guarda si la imagen salió bien. Evidencia: `MoAI:agents_ai/models/models_ia.py:1040-1097`; `MoAI:agents_ai/providers/images/servicio.py:298-310`.
- **Costo.** Dos medidas. Créditos fijos por imagen según proveedor, debitados solo si la imagen salió. Y costo real en USD por imagen desde una tabla del código. Un modelo desconocido toma 0,042 USD. El precio de uno de los modelos es un valor medio supuesto. Las imágenes no entran en la tabla de tokens. Evidencia: `MoAI:agents_ai/providers/images/servicio.py:143-149` y `319-344`; `MoAI:agents_ai/providers/catalogo_images.py:11-28`; `MoAI:agents_ai/constantes.py:41-42`.
- **Seis controles de gasto.** Interruptor global, corte por plan del cliente, revisión de saldo, máximo 3 imágenes por contenido, no repetir por identificador y consentimiento del docente. Evidencia: `MoAI:agents_ai/constantes.py:33-50`; `MoAI:agents_ai/providers/images/servicio.py:34`, `132-149`, `193` y `225-237`.
- **Límites de esos controles.** El "no repetir" solo aplica si llega el identificador y la tabla no tiene restricción única. La revisión de saldo no bloquea la fila: dos pedidos a la vez pueden pasar. Evidencia: `MoAI:agents_ai/models/models_ia.py:1081`.
- **Armado del prompt.** El modelo de texto escribe un marcador con la descripción visual en inglés, máximo 2 por contenido. Regla: ilustración simple, sin texto y sin personas reconocibles. Se agrega un sufijo fijo de calidad. No usa colores ni estilo del cliente. El sufijo se agrega antes del recorte a 1.500, así que puede perderse. Evidencia: `MoAI:agents_ai/prompts/imagenes.py:10` y `13-26`; `MoAI:agents_ai/providers/images/servicio.py:18` y `290`.
- **Botón "Probar imagen".** Con texto editable. Devuelve la imagen, el modelo, la latencia y los créditos que costaría, o el error del proveedor. Evidencia: `MoAI:agents_ai/funciones_tokens.py:638-695`; `MoAI:agents_ai/view_plantillas.py:215-229`.
- **Reporte del administrador.** Tablero por estado con conteos, filtros por estado, origen, fecha y búsqueda. Evidencia: `MoAI:agents_ai/view_imagenes_ia.py:20-31` y `62-87`.

### c.3 Catálogo de modelos, precios, consumo y créditos

- **Catálogo en una tabla.** Clave única, proveedor, etiqueta, precio de entrada, de salida y de caché por 1.000 tokens, visible en el selector, si es de embeddings, orden y notas. Evidencia: `MoAI:agents_ai/models/models_ia.py:1129-1184`.
- **La tabla manda sobre el código.** El código trae una tabla semilla. Las filas de la base la pisan una a una. Caché de 60 segundos. Si la base falla, responde el código. Evidencia: `MoAI:agents_ai/providers/catalogo_llm.py:64-128` y `158-198`.
- **Modelo fuera del catálogo.** Usa un precio por defecto, sin aviso. Evidencia: `MoAI:agents_ai/creditos/tarifas.py:40-53`.
- **Precio según quién sirve el modelo.** Busca primero "proveedor:modelo" y después el nombre solo. Un revendedor cobra su propia tarifa. Evidencia: `MoAI:agents_ai/creditos/tarifas.py:40-61`; `MoAI:agents_ai/providers/catalogo_llm.py:106-118`.
- **Pantalla del catálogo.** Solo administrador. Busca y filtra por proveedor, visibles, embeddings, sin tarifa y en uso. Muestra qué claves usan cada modelo. Insignia cuando falta la tarifa. Evidencia: `MoAI:agents_ai/view_catalogo_llm.py:21-24`, `43-89` y `141-213`; `MoAI:templates/agents_ai/catalogo_llm/listado.html:28-165`.
- **El catálogo alimenta el selector de modelos.** El formulario de claves lee las filas visibles. Si no hay filas, vuelve a la lista del código. Dar de alta un modelo no pide despliegue. Evidencia: `MoAI:agents_ai/providers/catalogo_llm.py:201-230`; `MoAI:agents_ai/funciones_tokens.py:798-800`.
- **Revisar precios con IA, en dos pasos.** Revisar: descarga las páginas oficiales de precios, deja solo las líneas con señales de precio y pregunta al modelo una vez por proveedor. No escribe nada. El servidor descarta los cambios falsos y calcula la variación. Aplicar: escribe solo las filas que el administrador aprobó. Evidencia: `MoAI:agents_ai/precios_ia.py:62-104`, `119-166`, `186-281` y `284-362`; `MoAI:agents_ai/view_catalogo_llm.py:91-121`.
- **Pero hay una tarea semanal que cambia precios sola.** Sin aprobación. Respeta los precios puestos a mano solo si la nota del modelo lo dice. El antes y el después van a un archivo de registro, no a la base. Evidencia: `MoAI:cron_jobs/sync_precios_litellm.py:1-16`, `63-64` y `101`.
- **Qué se guarda por llamada.** Clave (el historial no se borra con ella), tokens de entrada, salida, total y de caché, modelo, proveedor que sirvió, origen, acción de negocio, identificador único, costo real en USD en columna, licencia y créditos. Evidencia: `MoAI:agents_ai/models/models_ia.py:892-1022`; `MoAI:agents_ai/creditos/debito.py:289-294`.
- **Costo exacto.** Entrada y salida van cada una a su precio. Los tokens de caché van al precio de caché si existe; si no, al 25 % del de entrada. Evidencia: `MoAI:agents_ai/creditos/tarifas.py:110-172`.
- **Un solo punto que registra y cobra.** Siempre guarda la fila. No repite por identificador. Si el cobro falla, la fila queda marcada como no cobrada. Evidencia: `MoAI:agents_ai/creditos/debito.py:148-390`.
- **Uso no informado.** Existe la regla "desconocido no es cero", pero solo la usa un módulo. Evidencia: `MoAI:agents_ai/providers/llm/uso.py:1-95`; `MoAI:agents_ai/databuilder/conector.py:163-164`.
- **Créditos, saldo y licencias.** Saldo por usuario, licencias con créditos, libro de movimientos que solo agrega filas, planes de recarga y de suscripción. Las compras se registran a mano: no hay pasarela de pago. El margen mínimo y el precio del crédito están escritos en el código. Evidencia: `MoAI:crm/services_wallet.py:18-192`; `MoAI:crm/services_licencias.py:38-272`; `MoAI:agents_ai/creditos/tarifas.py:199-200`. Las líneas de `MoAI:crm/models.py` citadas por el área no se reabrieron: no confirmado línea por línea.
- **Control antes de llamar.** Una puerta de saldo y una reserva de créditos estimados por intento. La reserva solo aplica cuando hay operación y licencia. Evidencia: `MoAI:agents_ai/creditos/previo.py:29-151`; `MoAI:agents_ai/operaciones/presupuesto.py:16-155`.
- **Topes.** Por clave, por herramienta, por profesor, por minuto, por rol y por curso. El tope por rol viene en 0 y vive en caché. Evidencia: `MoAI:agents_ai/creditos/topes.py:24-362`.
- **Informes del administrador.** Monitor con rango de fechas libre y varias claves. Cortes por clave, día, origen, acción, curso y modelo. Últimas llamadas con detalle. Marca anomalía si una operación supera 1,6 veces la mediana. Evidencia: `MoAI:agents_ai/view_consumo_api.py:21-152`; `MoAI:agents_ai/funciones_consumo.py:49-347`.
- **Alertas de dinero.** Umbral en USD por día y por mes para toda la plataforma, alerta de "sin conexión con la IA" y alerta de costo anormal. Cada una enlaza al detalle. Evidencia: `MoAI:agents_ai/funciones_consumo.py:351-444`.
- **Embeddings medidos.** Un envoltorio registra cada vectorización. Los tokens son estimados por caracteres. Evidencia: `MoAI:agents_ai/providers/llm/medicion.py:1-42` y `108-133`.
- **Trazabilidad.** El detalle de cada llamada guarda lo enviado y lo recibido, recortado a 4.000 caracteres y limpio de secretos. Un parámetro permite no guardar lo enviado. Evidencia: `MoAI:agents_ai/creditos/debito.py:76-124` y `270`.
- **Lo que ve el cliente.** Créditos. El reporte oculta USD y tokens. Pero la respuesta en modo continuo sí lleva el total de tokens. Evidencia: `MoAI:crm/cli_consumo_detallado.py:70-71`; `MoAI:agents_ai/view_notebook/chat.py:919`; `MoAI:agents_ai/motor_moodle/helper_chat.py:852-858`.

### c.4 Plantillas de agentes, equipos, instrucciones y parámetros

- **Base reutilizable y herencia.** La base guarda nombre, tipo, instrucciones y modelos por uso. Cada curso apunta a una base. El motor la lee con una memoria de 20 segundos: un cambio rige desde el siguiente mensaje. Evidencia: `MoAI:agents_ai/models/models_ia.py:136-169`; `MoAI:agents_ai/motor_moodle/nodos/contexto.py:36-48`.
- **"Importar" no es un archivo.** Asigna la base a los cursos sin base o a todos. No hay acción de exportar en la vista. Evidencia: `MoAI:agents_ai/view_plantillas.py:342-361`, `374-397` y `693-702`.
- **Equipo por rol.** Roles fijos por tipo. Por experto: nombre propio, cinco textos de afinado, estilo, prompt completo opcional con el estándar a la vista y clave propia. Evidencia: `MoAI:agents_ai/models/models_ia.py:32-53`, `170-201` y `269-317`; `MoAI:agents_ai/view_plantillas.py:90-189` y `514-555`.
- **Expertos propios.** El administrador puede crear un experto nuevo con estado borrador o activo. La función viene apagada: el motor los ignora mientras un parámetro esté en 0, que es el valor por defecto. Evidencia: `MoAI:agents_ai/view_plantillas.py:240-313`; `MoAI:agents_ai/motor_moodle/nodos/expertos.py:23-27`; `MoAI:agents_ai/models/models_ia.py:447-449`.
- **Historial.** Se guarda una foto antes de editar el equipo y antes de restaurar. El detalle compara campo por campo con lo actual. Se listan las últimas 15. Huecos: editar la identidad no guarda foto y la foto no incluye los expertos propios. Evidencia: `MoAI:agents_ai/view_plantillas.py:95-98`, `399-494` y `559`.
- **Pantalla de instrucciones.** De solo lectura. Muestra los prompts estándar del código, no el mensaje final de un pedido real. Evidencia: `MoAI:agents_ai/view_comportamiento_ia.py:14-26` y `92-141`.
- **Huella de versión de los prompts.** Viaja en cada registro de consumo. Solo cubre los archivos de prompts del código: no cambia cuando el administrador edita una plantilla. Evidencia: `MoAI:agents_ai/prompts/version.py:1-27`; `MoAI:agents_ai/creditos/debito.py:239-245`.
- **Vocabulario.** Es una tabla de frases para entender cómo piden las cosas los docentes. Es de entrada, no revisa la salida. La pantalla permite probar una frase contra pedidos reales y ver los pedidos no reconocidos. Evidencia: `MoAI:agents_ai/motor_moodle/lexico.py:300-342`; `MoAI:agents_ai/view_lexico.py:85-130`.
- **Parámetros y límites.** Tabla clave-valor con etiqueta, explicación, grupo, tipo, valor por defecto, unidad y si es editable. Se valida por tipo al guardar. Evidencia: `MoAI:seguridad/models.py:415-499`; `MoAI:agents_ai/view_parametros_ia.py:35-47` y `59-65`.
- **Armado del prompt.** Bloques ordenados de lo más estable a lo más variable. Hay un presupuesto de caracteres: lo que sobra se recorta en un orden fijo, con una marca visible y un registro. Evidencia: `MoAI:agents_ai/motor_moodle/nodos/especialista.py:548-553` y `601-651`; `MoAI:agents_ai/motor_moodle/nodos/contexto.py:177-207`.
- **Defensas de entrada.** Se quitan caracteres de control, espacios de ancho cero y etiquetas. El texto de terceros que devuelve una herramienta lleva un cartel: son datos, no instrucciones. Los borrados están cerrados por código. Evidencia: `MoAI:agents_ai/motor_moodle/sanitizar.py:19-51`; `MoAI:agents_ai/motor_moodle/nodos/herramientas.py:277-285` y `312-333`.
- **Validación de la salida.** Una guarda detecta si el modelo devolvió texto interno. Otra conserva solo los enlaces respaldados por el contexto. Otra quita el voseo. Los contratos entre pasos se validan, aceptan campos extra y solo dejan registro. Evidencia: `MoAI:agents_ai/motor_moodle/saneo_salida.py:13-35` y `88-119`; `MoAI:agents_ai/motor_moodle/contratos.py:18-53`.
- **Tope de salida.** El experto usa como mínimo 6.000 tokens de salida. Evidencia: `MoAI:agents_ai/motor_moodle/nodos/especialista.py:382-385`.
- **Cómo se prueba un experto.** En pantalla solo el de imágenes. El resto, con baterías por script que disparan pedidos reales y marcan correcto solo si pasa una comprobación objetiva. Evidencia: `MoAI:agents_ai/view_plantillas.py:215-238`; `MoAI:agents_ai/motor_moodle/pruebas_humo.py:1-21`.

### c.5 Consola de administración, clientes y experiencia de uso

- **Menú.** Vive en la base de datos y lo arman scripts de siembra. El árbol se guarda en caché por usuario y perfil. Evidencia: `MoAI:scripts/seed_menu_ia.py:25-81`; `MoAI:core/funciones_menu.py:20-89`.
- **Panel: indicadores enlazados.** Cuatro grupos: registros, consumo, dinero y alertas. Cada indicador lleva a la pantalla que lo explica y trae una línea que dice qué mide. Evidencia: `MoAI:templates/seguridad/index_adm.html:31-191`; `MoAI:seguridad/funciones_panel_adm.py:18-87`.
- **Panel: listas y gráficos.** Los 10 clientes que más gastaron, consumo diario de 14 días y consumo por acción de IA. Evidencia: `MoAI:templates/seguridad/index_adm.html:193-295`; `MoAI:seguridad/view_index_adm.py:29-63`.
- **Panel: estado de servicios.** Cada fila tiene estado, detalle, hace cuánto se validó y un botón para validar solo ese servicio. Evidencia: `MoAI:seguridad/view_index_adm.py:65-80` y `88-248`.
- **Clientes: listado.** Tarjetas con insignias de plan, de configuración de IA y de aula repetida. Filtra por cada una. Ojo: ese filtro recorre los usuarios uno por uno. Evidencia: `MoAI:templates/autenticacion/personas/listado.html:128-152`; `MoAI:autenticacion/cli_usuario.py:571-586`.
- **Clientes: ficha.** Cuánto pagó, cuánto costó atenderlo, consumo por mes y libro de movimientos. Evidencia: `MoAI:autenticacion/cli_usuario.py:214-349`; `MoAI:templates/autenticacion/personas/ficha.html:4-78`. El margen y el libro no se leyeron línea por línea.
- **Entrar como.** Solo superusuario. Es un enlace GET. Registra inicio y fin en auditoría. Guarda el camino de vuelta en la sesión y en una cookie firmada de 8 horas, porque la sesión se perdía. Evidencia: `MoAI:seguridad/cambiar_sesion_view.py:8-18`, `24-29` y `52-56`.
- **Centros de IA.** Tres pantallas de entrada con tarjetas y un dato vivo. La de IA tiene una guía de tres pasos: crear la clave, asignarla y poner topes. Evidencia: `MoAI:templates/agents_ai/centro/hub.html:18-47`; `MoAI:agents_ai/funciones_centro.py:12-145`.
- **Campana y aviso global.** Se calcula al cargar una página, solo para el administrador, y se guarda 60 segundos. Si no hay clave por defecto, sale un aviso en todas las pantallas. Evidencia: `MoAI:agents_ai/context_processors.py:15-39`; `MoAI:templates/base.html:68-78` y `324-331`.
- **Cola "Requiere tu atención".** Reúne claves con error o sobre su tope, imágenes fallidas y umbrales superados. Cada fila enlaza a donde se arregla. Solo mira claves todavía activas: una clave ya apagada no aparece. Evidencia: `MoAI:agents_ai/view_equipo_ia.py:153-193`.
- **Tareas programadas.** Modelo con clave, comando, horario, activo, última corrida, resultado y duración. Pantalla con estados e interruptor. Pero el envoltorio común no lo llama nadie y el candado está en 1 de 12 scripts. Tres scripts no dejan latido. Evidencia: `MoAI:seguridad/models.py:530-569`; `MoAI:seguridad/adm_crons.py:32-81`; `MoAI:seguridad/funciones_cron.py:78-92`; `MoAI:cron_jobs/databuilder_periodicos.py:78`.
- **Mantenimiento.** Purga de históricos por días de retención, en tandas y con modo de prueba. Evidencia: `MoAI:seguridad/management/commands/purgar_historicos.py:12-36`; `MoAI:core/funciones_purga.py:1-21`.
- **Documentación de operación.** Páginas de despliegue, servicios y tareas programadas dentro de la consola, y un manual del administrador. La lista de tareas de esa página es una copia a mano. Evidencia: `MoAI:seguridad/docs/documentacion.py:15-53` y `75-79`; `MoAI:.ai/docs/manual_administrador.md`.
- **Ayudas en pantalla.** Cada pantalla envía una descripción que sale bajo el título. Las acciones peligrosas piden confirmación con un texto que nombra al afectado. Evidencia: `MoAI:templates/base.html:55-66`; `MoAI:templates/autenticacion/personas/listado.html:219`.
- **Copiloto del administrador.** Un asistente en la consola. Propone acciones de un catálogo cerrado. La propuesta se guarda con un código de un solo uso de 10 minutos y solo corre si el administrador confirma. Evidencia: `MoAI:agents_ai/copiloto/README.md:1-22`; `MoAI:agents_ai/copiloto/acciones.py:1-13`.

---

## (d) Brechas verificadas

Son 68 filas. Salen de 71 hallazgos, después de unir los repetidos (agentes-1 con consola-16; claves-4 con imagenes-1 y consola-17).

- **Valor y esfuerzo:** estimaciones de la revisión, sin medir.
- **Migración "Sí":** requiere autorización del dueño. "Estado" quiere decir que cambia el modelo pero no genera SQL; también hay que autorizarla.
- **"Ya en prod.":** el código con el problema está en el árbol de producción, no solo en staging.
- Debajo de cada tabla va la evidencia y las precisiones de los verificadores.

### d.1 Claves y proveedores de IA

| Id | Brecha | Valor | Esfuerzo | Migración | Recomendación |
|---|---|---|---|---|---|
| claves-1 | Un límite de ritmo (429) pausa la clave global hasta fin de mes. Ya en prod. | Alto | Chico | No | Separar "ritmo" de "cupo". Para ritmo: no pausar, o pausar 1 a 2 minutos, y pasar al respaldo solo en esa llamada |
| claves-2 | Un filtro de contenido (403) desactiva la clave. Ya en prod. | Alto | Chico | No | Un solo clasificador de errores para mensajes entrantes, widget, chat de prueba y botón Probar. Solo cupo y credencial cambian el estado de la clave |
| claves-3 | Huawei MaaS sin el trato de razonamiento. Ya en prod. | Alto | Mediano | No | Dar a Huawei su propia construcción del modelo. Antes, buscar en las trazas respuestas vacías. Escribir código propio |
| claves-4 (= imagenes-1, consola-17) | La clave de imágenes se puede elegir pero no registrar ni usar; MiniMax no existe como proveedor. Ya en prod. | Alto | Mediano | Sí (estado) | Ocultar el selector y la mención a MiniMax hasta que salga el proveedor, o publicarlos juntos. Proveedor 9, mapeado por nombre |
| claves-7 | No se recorta la Base URL pegada con la ruta completa | Medio | Chico | No | Normalizar al resolver, al guardar el formulario y en el script de registro. Mantener la exigencia de https |
| claves-9 | El texto de error se guarda sin tapar la clave | Medio | Chico | No | Pasar todo error por una función que tape la clave antes de guardarlo o notificarlo. El script de registro ya tiene una |
| claves-11 | Solo Gemini y OpenAI vectorizan | Medio | Mediano | Sí | Guardar el modelo de embeddings en la función "conocimiento" cuando exista la tabla de clave por función. Evaluar el vectorizador local |
| claves-12 | No se puede repartir clientes entre varias claves | Medio | Mediano | Sí | No hace falta ahora. Si crecen los clientes, un cliente opcional en la tabla de clave por función |
| claves-14 | No hay tarifa propia por clave ni margen a la vista | Bajo | Grande | Sí | Esperar la decisión de licencias de IA. Lo urgente es cargar el precio del modelo en uso |
| claves-15 | Números de migración en disputa entre lotes | Medio | Chico | No | Fijar el orden en un solo lugar y borrar los compilados huérfanos al armar el lote |

Evidencia y precisiones:

- **claves-1.** MoAI: `MoAI:agents_ai/funciones_tokens.py:225-241`. MensajerIA: `prod=stg:crm/topes_ia.py:136-149` y `176-188`; `prod=stg:crm/models.py:1054-1056`. Precisión: MoAI lo separó solo en el camino del chat; su botón Probar todavía apaga la clave con cualquier 429 (`MoAI:agents_ai/funciones_tokens.py:91-94` y `127-132`). Con cupo real MoAI apaga la clave; nosotros la pausamos, que es mejor. Atenuante nuestro: aviso al administrador y botón Reactivar (`prod:crm/templates/crm/centro_ia/_claves_plataforma.html:34`).
- **claves-2.** MoAI: `MoAI:agents_ai/funciones_tokens.py:188-224`; reintento en `MoAI:agents_ai/motor_moodle/helper_chat.py:557-564`. MensajerIA: `prod=stg:whatsapp/procesar_mensaje.py:1146-1154` y `1169-1172`; `prod=stg:crm/topes_ia.py:189-191`; `prod:crm/view_mientrenamiento.py:66-97`. Precisión: el botón Probar de MoAI también apaga la clave con errores no clasificados (`MoAI:agents_ai/funciones_tokens.py:144-149`). Esa parte no es modelo.
- **claves-3.** MoAI: `MoAI:agents_ai/providers/llm/huawei.py:24`, `27-74` y `99-100`; `MoAI:agents_ai/providers/llm/base.py:22-23`. MensajerIA: `prod=stg:agents_ai/providers/huawei.py:10-21`; `prod=stg:agents_ai/providers/openai_compat.py:21` y `33-44`; `prod=stg:agents_ai/providers/base.py:18-20`. Hipótesis: las respuestas vacías y el error 400 no se probaron. Que la única clave global sea Huawei sale solo de `prop:clave_por_funcion.md:13`.
- **claves-4.** MoAI: `MoAI:agents_ai/providers/images/minimax.py:62-104`; `MoAI:agents_ai/providers/images/__init__.py:7-12`; `MoAI:agents_ai/providers/catalogo_images.py:5` y `8`. MensajerIA: `prod=stg:crm/templates/crm/centro_ia/_claves_defecto.html:34-37`; `prod=stg:crm/models.py:995-1003` y `1009-1010`; `prod=stg:agents_ai/providers/__init__.py:58-95`; `prod=stg:crm/claves_defecto.py:40-47`, `68-71` y `124-136`; `prod=stg:crm/topes_ia.py:255-266`. Precisión: una clave Gemini de imagen solo entra por el script de registro, no por el formulario. No confirmado: el rechazo de "minimax" en `stg:scripts/test_registrar_clave_ia.py:258-262`, que no se abrió.
- **claves-7.** MoAI: `MoAI:agents_ai/providers/llm/base.py:27-45`. MensajerIA: `prod=stg:agents_ai/providers/openai_compat.py:23-31`.
- **claves-9.** MoAI guarda el texto crudo (`MoAI:agents_ai/funciones_tokens.py:254` y `264`), pero sí limpia secretos en el detalle del consumo (`MoAI:agents_ai/creditos/debito.py:270`). MensajerIA: `prod=stg:crm/topes_ia.py:189-191`; `prod=stg:whatsapp/procesar_mensaje.py:1139-1142` y `1169-1180`; `prod:crm/view_mientrenamiento.py:78`, `84`, `89` y `95`. La única función que tapa está en `prod:scripts/registrar_clave_ia.py:175`. Precisión: el aviso de la clave global no lleva el texto del error (`prod=stg:crm/topes_ia.py:192-195`).
- **claves-11.** MoAI: `MoAI:agents_ai/models/models_ia.py:699-707`; `MoAI:agents_ai/providers/llm/base.py:48-83`; `MoAI:agents_ai/providers/llm/__init__.py:77-93`; vectorizador local en `MoAI:agents_ai/providers/llm/fastembed_local.py:1-5`. MensajerIA: `prod=stg:crm/models.py:993`; `prod=stg:agents_ai/providers/huawei.py:17-21`; `prod=stg:agents_ai/providers/openai_compat.py:46-50`. No confirmado: que hoy no haya conocimiento vectorizado; depende de la base.
- **claves-12.** MoAI: `MoAI:agents_ai/models/models_ia.py:665-671` y `682-685`; `MoAI:agents_ai/funciones_tokens.py:698-713`. MensajerIA: `prod=stg:crm/claves_defecto.py:139-152` y `167-173`.
- **claves-14.** MoAI: `MoAI:agents_ai/models/models_ia.py:658-664`; `MoAI:agents_ai/creditos/tarifas.py:271-287`. MensajerIA: `prod:crm/models.py:1155-1172`; `prod:crm/costos_ia.py:158-181`.
- **claves-15.** No aplica a MoAI. MensajerIA: `stg:crm/migrations/0071_equipos_marca.py` y `0072_consumo_ia_marca.py`; en `stg:crm/migrations/__pycache__/` quedan `0072_apikeyia_proveedor_minimax` y `0073_consumo_ia_marca` sin su fuente; `prop:proveedor_minimax.md:54-57`; `prop:clave_por_funcion.md:9`. Producción termina en la 0070.

### d.2 Generación de imágenes

| Id | Brecha | Valor | Esfuerzo | Migración | Recomendación |
|---|---|---|---|---|---|
| imagenes-2 | No hay cliente de imágenes en la aplicación: solo un script | Alto | Mediano | No | Pasar las funciones del script a un módulo con un contrato único (clave, prompt, proporción). Conservar sus validaciones |
| imagenes-3 | Proporciones: faltan 9:16 y 16:9, y el 4:5 sale pequeño | Alto | Chico | No | Una tabla única: proporción pedida, proporción de MiniMax y recorte final. Rechazar las demás con un mensaje claro |
| imagenes-4 | `failed_count` puede llegar como texto y se clasifica mal | Medio | Chico | No | Convertir a entero antes de comparar. Sumar pruebas con "0" y con "1" |
| imagenes-5 | Con HTTP distinto de 200 se pierde el código de MiniMax; host fijo | Medio | Chico | No | Leer el código del cuerpo también con HTTP de error. Para el host, una lista corta de hosts https conocidos |
| imagenes-6 | El costo por imagen se calcularía mal | Alto | Chico | No (escribe una fila de precio: pedir permiso) | Cargar una fila exacta por modelo de imagen antes de la primera imagen real. Negarse a generar si falta |
| imagenes-7 | No hay prueba de imagen para una clave | Alto | Chico | No | Si el modelo genera imágenes, el botón Probar pide una imagen pequeña y la muestra. Devolver solo la categoría del error |
| imagenes-8 | Falta el flujo en segundo plano con estado | Alto | Mediano | No | Generar fuera de la petición web. Guardar el estado en `datos_ia` de la pieza. Cerrar como error las que pasen de un tiempo |
| imagenes-9 | No hay controles de gasto de imágenes | Alto | Mediano | No | Interruptor global, tope de la clave y del cliente, una imagen por pieza y registro solo si la imagen se guardó |
| imagenes-10 | No hay registro por imagen ni reporte | Medio | Mediano | No | Guardar en `datos_ia`: modelo, proporción, prompt, tiempo y categoría del error. Un corte por origen en el consumo |
| imagenes-11 | Armado del prompt de imagen para MiniMax | Medio | Chico | No | Prompt en inglés. Unir "lo que se evita" al final del prompt. Nombres de color en vez de códigos. Probar con imágenes reales |
| imagenes-12 | Falta el segundo proveedor de imágenes (Gemini) | Medio | Mediano | No | Mismo contrato y mismas validaciones que el de MiniMax. Confirmar antes cómo se pide la proporción |

Evidencia y precisiones:

- **imagenes-2.** MoAI: `MoAI:agents_ai/providers/images/__init__.py:7-12`; `MoAI:agents_ai/providers/images/servicio.py:122-178`. MensajerIA: `prod=stg:scripts/imagen_de_prueba_minimax.py:1-16`; `prod=stg:crm/claves_defecto.py:124-136` (sin consumidores); `stg:crm/models.py:1352`; `prop:proveedor_minimax.md:3`.
- **imagenes-3.** MoAI: `MoAI:agents_ai/providers/images/minimax.py:62-65`. MensajerIA: `prod=stg:scripts/imagen_de_prueba_minimax.py:33-34` y `:80`; `stg:crm/equipos_marca_base.py:49-50`; `prop:proveedor_minimax.md:26` y `195`. Precisión: por línea de comandos no hay fallo, porque las opciones están limitadas; el fallo aparece si se reutiliza la función directa. El tamaño 864×1080 no se confirmó.
- **imagenes-4.** MoAI no lee ese campo (`MoAI:agents_ai/providers/images/minimax.py:88-104`). MensajerIA: `prod=stg:scripts/imagen_de_prueba_minimax.py:100-101`. Hipótesis: no se sabe si MiniMax lo manda como texto.
- **imagenes-5.** MoAI tiene el mismo defecto (`MoAI:agents_ai/providers/images/minimax.py:87`), pero deja cambiar la base (`:38-41`). MensajerIA: `prod=stg:scripts/imagen_de_prueba_minimax.py:28` y `89-90`.
- **imagenes-6.** MoAI: `MoAI:agents_ai/providers/catalogo_images.py:11-28`; `MoAI:agents_ai/creditos/tarifas.py:92-103`. MensajerIA: `prod=stg:crm/costos_ia.py:66` y `158-180`; `prop:proveedor_minimax.md:166-171`.
- **imagenes-7.** MoAI: `MoAI:agents_ai/funciones_tokens.py:638-686`; devuelve créditos por imagen, no costo en USD (`:663`). MensajerIA: `prod:crm/view_mientrenamiento.py:48-55`; `prop:proveedor_minimax.md:160`.
- **imagenes-8.** MoAI: `MoAI:agents_ai/providers/images/servicio.py:151-178` y `247-263`. MensajerIA: `prod=stg:scripts/imagen_de_prueba_minimax.py:30` y `83-84`. Precisión: hoy ninguna vista llama al script; es un riesgo futuro. La prueba de imagen de MoAI sí espera dentro de la petición.
- **imagenes-9.** MoAI: `MoAI:agents_ai/constantes.py:33-50`; `MoAI:agents_ai/providers/images/servicio.py:34`, `132-149`, `193` y `225-237`. MensajerIA: solo diseño (`prop:proveedor_minimax.md:175-180`); `prod=stg:crm/claves_defecto.py:8-9`.
- **imagenes-10.** MoAI: `MoAI:agents_ai/models/models_ia.py:1040-1097`; `MoAI:agents_ai/view_imagenes_ia.py:62-72`. MensajerIA: `stg:crm/models.py:1351-1352`. No confirmado: la cita de `stg:whatsapp/models.py:3710-3711`.
- **imagenes-11.** MoAI: `MoAI:agents_ai/prompts/imagenes.py:10` y `16-25`; `MoAI:agents_ai/providers/images/minimax.py:67` y `75-81`. MensajerIA: `stg:crm/equipos_marca_base.py:47-53`; `stg:crm/equipos_marca_motor.py:104-110` y `127-128`. Hipótesis: que el modelo dibuje el código de color como texto.
- **imagenes-12.** MoAI: `MoAI:agents_ai/providers/images/gemini.py:78-96` y `98-115`. MensajerIA: `prod=stg:crm/claves_defecto.py:40-43`; `prop:proveedor_minimax.md:193`. Precisión: la capacidad "edita" no debe mostrarse en pantalla hasta que exista la función.

### d.3 Catálogo de modelos, precios, consumo y créditos

| Id | Brecha | Valor | Esfuerzo | Migración | Recomendación |
|---|---|---|---|---|---|
| catalogo-1 | El widget público y el chat de prueba devuelven modelo, tokens y costo en USD. Ya en prod. | Alto | Chico | No | Quitar esos campos del widget. En el chat de prueba, enviarlos solo al administrador. Antes, revisar qué JavaScript los lee |
| catalogo-2 | Hay dos tablas de precios que no coinciden. Ya en prod. | Alto | Chico | No | Una sola fuente: que la función vieja llame a la nueva. Una prueba que compare las dos |
| catalogo-3 | El costo no se guarda por llamada: se recalcula con el precio de hoy | Alto | Mediano | Sí | Columnas de costo y proveedor en el consumo, llenadas al registrar |
| catalogo-4 | El precio no distingue quién sirve el modelo; la regla de suscripción por prefijo pone 0 USD | Alto | Mediano | No | Pasar el proveedor de la clave. Buscar primero "proveedor:modelo". Regla de suscripción solo para claves de Ollama |
| catalogo-5 | "Cargar precios actuales" pasa a pago los modelos de suscripción. Ya en prod. | Alto | Chico | No | Marcar suscripción al cargar, o no cargarlos. Mostrar antes una vista previa |
| catalogo-6 | El aviso "Falta el precio" no ve los modelos que caen al precio por defecto. Ya en prod. | Medio | Chico | No | Que el cálculo diga de dónde salió el precio. Avisar de todo modelo sin fila exacta |
| catalogo-7 | Con claves de la plataforma, Uso y costos no atribuye el consumo al cliente | Alto | Chico | Sí (columna de la 0072) | Llenar el cliente en todos los registros y agrupar por él. No encender la IA de la plataforma a más clientes sin esto |
| catalogo-8 | Las imágenes no dejan consumo ni costo | Alto | Mediano | Sí | Registrar cada imagen con origen y cliente. Sembrar el precio en el mismo lote. Mostrarlas aparte |
| catalogo-9 | El registro de consumo está repartido en 12 lugares, se pierde en silencio y puede duplicarse | Alto | Mediano | Sí (solo el identificador único) | Una sola función de registro. Registrar también las llamadas sin uso informado. Dejar el error en el registro |
| catalogo-12 | No hay revisión asistida de precios | Medio | Mediano | No (llama a internet: pedir permiso) | Dos pasos: propuesta sin escribir y aplicación fila por fila. En segundo plano. Guardar la fecha de verificación |
| catalogo-14 | La vectorización no deja consumo | Medio | Mediano | Sí (estado) | Envolver el vectorizador para que registre, con tokens estimados y marca de estimado |
| catalogo-16 | El texto completo del prompt y de la respuesta se guarda sin interruptor ni limpieza | Medio | Chico | No | Un parámetro para guardar el texto o solo tamaño y huella. Recortar y limpiar secretos |
| catalogo-17 | No se leen los tokens servidos desde caché | Bajo | Mediano | Sí | Dejarlo para después de guardar el costo por llamada |
| catalogo-18 | El costo fijo de la suscripción está escrito en el código | Bajo | Chico | No | Pasarlo a parámetros del sistema |
| catalogo-19 | No existe un sistema de créditos, saldos ni licencias | Medio | Grande | Sí | No copiarlo ahora. Es coherente con el modelo de perfiles |
| catalogo-20 | El tope es blando: no hay estimación antes de llamar | Bajo | Mediano | No | Mantenerlo. Solo para pedidos caros, estimar antes y cortar si ya pasa el tope |

Evidencia y precisiones:

- **catalogo-1.** MensajerIA: `prod=stg:crm/chat_widget.py:131-133` (vista sin sesión) y `202-223`; `prod:crm/view_chat_agente.py:280-305`; `prop:modelo_perfiles.md:18`. MoAI: oculta USD y tokens en el reporte del cliente (`MoAI:crm/cli_consumo_detallado.py:70-71`), pero su respuesta en modo continuo lleva el total de tokens (`MoAI:agents_ai/view_notebook/chat.py:919`). No sirve como ejemplo perfecto. Precisión: el chat de prueba pide sesión; lo ve el cliente, no cualquier visitante.
- **catalogo-2.** MoAI: `MoAI:agents_ai/providers/catalogo_llm.py:192-198`; `MoAI:agents_ai/creditos/tarifas.py:40-53`. MensajerIA: `prod:agents_ai/consumo.py:9-62`; `prod:whatsapp/view_trazas.py:60`; `prod:crm/view_chat_agente.py:37` y `280`; `prod:crm/view_mientrenamiento.py:2238` y `2295`; `prod:agents_ai/optimizador.py:164`, `215` y `328`; `prod=stg:crm/costos_ia.py:158-181`.
- **catalogo-3.** MoAI: `MoAI:agents_ai/models/models_ia.py:958-972`; `MoAI:agents_ai/creditos/debito.py:289-294`. MensajerIA: `prod:crm/models.py:1318-1378`; `prod=stg:crm/uso_ia.py:28-31`.
- **catalogo-4.** MoAI: `MoAI:agents_ai/creditos/tarifas.py:40-53`; `MoAI:agents_ai/providers/catalogo_llm.py:106-118`. MensajerIA: `prod=stg:crm/costos_ia.py:8-14`, `44-45`, `79-83` y `158-169`. Los dos comentarios del archivo se contradicen.
- **catalogo-5.** MensajerIA: `prod:crm/view_centro_ia_precios.py:134-145`; `prod=stg:crm/costos_ia.py:46-62` y `165-169`; `prod:crm/models.py:1160-1161`. MoAI: en la revisión asistida nada se aplica sin aprobar (`MoAI:agents_ai/precios_ia.py:331-362`); aparte, una tarea semanal sí cambia precios sola (`MoAI:cron_jobs/sync_precios_litellm.py:63-101`). No confirmado: la prueba `stg:crm/test_precios_topes.py:447-454`.
- **catalogo-6.** MensajerIA: `prod=stg:crm/view_centro_ia_claves.py:33` y `162-180`; `prod=stg:crm/costos_ia.py:66` y `172-180`. MoAI tiene el mismo punto ciego para modelos fuera de su catálogo (`MoAI:agents_ai/creditos/tarifas.py:51-52`).
- **catalogo-7.** MoAI: `MoAI:agents_ai/models/models_ia.py:976-979`; `MoAI:agents_ai/view_consumo_api.py:63-93`. MensajerIA: `prod=stg:crm/uso_ia.py:79-88`; `stg:crm/equipos_marca_motor.py:283-284`; `prod=stg:whatsapp/procesar_mensaje.py:1123-1133` (sin cliente). Precisión: los topes sí atribuyen al cliente por el agente (`prod=stg:crm/topes_ia.py:105`). El dato existe en parte; falta que el informe lo lea.
- **catalogo-8.** MoAI: `MoAI:agents_ai/providers/images/servicio.py:319-343`; `MoAI:agents_ai/funciones_consumo.py:244-279`. MensajerIA: `stg:crm/models.py:995-1003` y `1351-1352`; `prop:proveedor_minimax.md:12` y `166-171`. Se cruza con imagenes-6.
- **catalogo-9.** MoAI: `MoAI:agents_ai/creditos/debito.py:148-166` y `272-320`. MensajerIA: `prod=stg:whatsapp/procesar_mensaje.py:1120-1135`; `stg:crm/api_ia.py:378`; `stg:crm/view_chat_agente.py:78`, `246`, `613` y `667`; `stg:crm/funciones_evaluacion_agente.py:136`; `stg:agents_ai/ai_actions/base.py:244`; `stg:agents_ai/agentes/auditor.py:415`; `stg:agents_ai/agentes/resumidor.py:244`; `stg:agents_ai/rag/reproceso.py:188`; `stg:crm/equipos_marca_motor.py:283`.
- **catalogo-12.** MoAI: `MoAI:agents_ai/precios_ia.py:186-362`; `MoAI:agents_ai/providers/catalogo_llm.py:131-146`. MensajerIA: `prod:crm/view_centro_ia_precios.py:134-145`; `prod=stg:crm/costos_ia.py:17-66`. No copiar el identificador HTTP con su marca (`MoAI:agents_ai/precios_ia.py:40`). Se cruza con consola-13.
- **catalogo-14.** MoAI: `MoAI:agents_ai/providers/llm/medicion.py:1-42` y `108-133`. MensajerIA: `stg:crm/models.py:1337-1353` (orígenes sin embeddings); `stg:agents_ai/rag/reproceso.py:184-194`.
- **catalogo-16.** MoAI: `MoAI:agents_ai/creditos/debito.py:76-124` y `270`. MensajerIA: `prod:crm/models.py:1359-1366`; `prod:crm/api_ia.py:281-282` y `384`; `prod:crm/view_chat_agente.py:254-255`.
- **catalogo-17.** MoAI: `MoAI:agents_ai/creditos/tarifas.py:113-168`. MensajerIA: `prod=stg:agents_ai/providers/openai_compat.py:52-64`; `prod:agents_ai/providers/gemini.py:46-60`; `prod:agents_ai/providers/claude.py:38-51`.
- **catalogo-18.** MensajerIA: `prod=stg:crm/costos_ia.py:79` y `87`; `prod=stg:crm/uso_ia.py:104`. MoAI no es modelo limpio: su margen mínimo y su precio del crédito también están en el código (`MoAI:agents_ai/creditos/tarifas.py:199-200`).
- **catalogo-19.** MoAI: `MoAI:crm/services_wallet.py:18-192`; `MoAI:crm/services_licencias.py:145-272`. MensajerIA: `prod:crm/models.py:1179-1200`; `prop:modelo_perfiles.md:16-18`.
- **catalogo-20.** MoAI: `MoAI:agents_ai/creditos/previo.py:29-92`; `MoAI:agents_ai/operaciones/presupuesto.py:82-118`. MensajerIA: `prod=stg:crm/topes_ia.py:21` y `57-62`; `prod:.ai/docs/topes_ia.md:17`.

### d.4 Plantillas de agentes, equipos, instrucciones y parámetros

Casi todo es del lote Equipos de marca, que está solo en staging. Las dos últimas filas son del agente de conversación, que está en producción.

| Id | Brecha | Valor | Esfuerzo | Migración | Recomendación |
|---|---|---|---|---|---|
| agentes-1 (= consola-16) | El motor de marca no usa la clave de uso general que elige el administrador | Alto | Chico | No | Después de la clave del especialista, usar la de uso general. Excluir claves de imagen. Decidir qué pasa con las marcas sin tope mensual |
| agentes-2 | Los límites que escribe la marca entran como instrucciones de máxima prioridad | Alto | Chico | No | Moverlos dentro del bloque de datos, como "restricciones extra de la marca". Al final, solo los límites de la base |
| agentes-3 | El motor de marca no cambia de clave cuando la llamada falla | Alto | Chico | No | Clasificar el error y seguir con la siguiente clave, con un máximo de 3. Un solo concepto de respaldo |
| agentes-4 | Los siete ejemplos sembrados están en prosa y el mensaje exige solo JSON | Alto | Chico | No | Reescribir cada ejemplo como un JSON válido. Validar el ejemplo al guardarlo |
| agentes-5 | La validación de la salida es débil y depende de un texto libre | Alto | Mediano | No | Un esquema en código por rol: tipos, largos, valores permitidos y fechas |
| agentes-6 | Tope de 3.000 tokens de salida igual para todos | Alto | Chico | No | Tope por rol, más alto para el Estratega, o pedir el plan por semanas. Aviso propio si la respuesta llega cortada |
| agentes-7 | El bloque de datos de la marca se corta por la cola y sin aviso | Medio | Chico | No | Armar por prioridad: primero lo del especialista. Dejar registro cuando se recorta |
| agentes-8 | No se puede asignar ni cambiar la base de una marca | Alto | Mediano | No | Acción "Asignar esta base" en la pestaña Marcas. Contar también las marcas sin registro |
| agentes-10 | Editar una base publicada llega en vivo a todas las marcas | Medio | Mediano | No | Trabajar en una copia en borrador y "publicar sobre la base" |
| agentes-11 | El historial no muestra qué cambió y pierde revisiones rápido | Medio | Chico | No | "Ver cambios" por especialista y por campo. Juntar los guardados seguidos del mismo usuario |
| agentes-12 | El campo "mensaje completo" existe pero no se usa | Bajo | Chico | No | Decidir antes de publicar: quitarlo o conectarlo sin que toque los límites |
| agentes-13 | "Probar" es de un solo pedido: sin imagen, sin casos guardados y sin ver el mensaje armado | Medio | Mediano | No | Primero, "ver el mensaje que recibe el modelo" sin llamar a la IA. Después, casos fijos por rol |
| agentes-14 | El consumo no guarda con qué versión de la base se generó | Medio | Chico | No | Devolver base y versión, y guardarlas en `datos_ia` de cada pieza |
| agentes-15 | La limpieza del texto del cliente es más corta que la de MoAI | Bajo | Chico | No | Sumar el filtro de caracteres invisibles, conservando saltos de línea |
| agentes-16 | La guarda de fuga mira poco y puede fallar con el Revisor | Bajo | Chico | No | Comparar contra el mensaje de sistema completo, no contra los límites. Tratar la fuga como intento fallido con reintento |
| agentes-20 | Sin tope ni tablero por especialista | Bajo | Mediano | No | Mostrar tokens por especialista con el dato que ya se guarda. Tope por rol, cuando haya uso real |
| agentes-17 | Agente de conversación: prompt completo editable, sin historial y casi sin defensas. En prod. | Alto | Mediano | Sí | Tabla de revisiones con Restaurar. Limpiar el mensaje entrante. Un bloque corto de reglas fijas por código |
| agentes-18 | La plantilla maestra del agente de conversación está escrita con voseo. En prod. | Medio | Chico | No | Reescribirla con "tú". Afecta a los agentes sin plantilla propia: que el dueño lo apruebe |

Evidencia y precisiones:

- **agentes-1.** MoAI: `MoAI:agents_ai/models/models_ia.py:245-254` y `793-798`. MensajerIA: `stg:crm/equipos_marca_claves.py:19-34`; `prod=stg:crm/claves_defecto.py:176-189`; `prop:equipos_de_marca_lote_b.md:47`. La función de claves ya está en producción; lo que sigue en staging es Equipos de marca.
- **agentes-2.** MoAI: `MoAI:agents_ai/motor_moodle/nodos/herramientas.py:277-285`. MensajerIA: `stg:crm/equipos_marca_motor.py:153-158`; `prop:equipos_de_marca_lote_b.md:22`. Precisión: MoAI también pone la pedagogía del cliente con prioridad (`MoAI:agents_ai/motor_moodle/nodos/contexto.py:136-140`). No confirmado: la prueba `stg:crm/test_equipos_marca_motor.py:128-134`.
- **agentes-3.** MoAI: `MoAI:agents_ai/motor_moodle/helper_chat.py:546-569`. MensajerIA: `stg:crm/equipos_marca_motor.py:312-317`; `stg:crm/equipos_marca_claves.py:23`; `stg:crm/models.py:1057-1062` y `2660-2663`.
- **agentes-4.** MensajerIA: `stg:crm/equipos_marca_base.py:27-30`, `40-41` y `52-53`; `stg:crm/equipos_marca_motor.py:146-149`. Hipótesis: el efecto (más respuestas inválidas y más costo) no se midió.
- **agentes-5.** MoAI: `MoAI:agents_ai/motor_moodle/contratos.py:18-41`; `MoAI:agents_ai/motor_moodle/nodos/herramientas.py:125-131`. MensajerIA: `stg:crm/equipos_marca_motor.py:162-199` y `216-225`; `prop:equipos_de_marca_lote_b.md:38`.
- **agentes-6.** MoAI: `MoAI:agents_ai/motor_moodle/nodos/especialista.py:383`. MensajerIA: `stg:crm/equipos_marca_motor.py:29`, `264-270` y `312-327`. Hipótesis: que un plan de 16 piezas pase de 3.000 tokens. Agravante: el motor pide "sin razonamiento", pero Huawei lo ignora (`prod=stg:agents_ai/providers/openai_compat.py:33-44`).
- **agentes-7.** MoAI: `MoAI:agents_ai/motor_moodle/nodos/contexto.py:177-207`. MensajerIA: `stg:crm/equipos_marca_motor.py:31-32` y `111-133`; `stg:crm/equipos_marca.py:581`.
- **agentes-8.** MoAI: `MoAI:agents_ai/view_plantillas.py:342-361`, `374-397` y `693-702`. MensajerIA: `stg:crm/equipos_marca.py:160-174`, `227-229` y `430-436`; `stg:crm/view_equipos_marca.py:86-102` y `186-201`.
- **agentes-10.** MoAI también aplica en vivo (`MoAI:agents_ai/motor_moodle/nodos/contexto.py:36-48`). MensajerIA: `stg:crm/equipos_marca.py:160-165`, `385-388` y `419-427`.
- **agentes-11.** MoAI: `MoAI:agents_ai/view_plantillas.py:399-494`. MensajerIA: `stg:templates/crm/equipos_marca/equipo.html:101-108`; `stg:crm/equipos_marca.py:23` y `264-272`. MoAI también lista solo 15 revisiones (`MoAI:agents_ai/view_plantillas.py:559`).
- **agentes-12.** MoAI: `MoAI:agents_ai/models/models_ia.py:187-193`; `MoAI:agents_ai/motor_moodle/nodos/especialista.py:548`. MensajerIA: `stg:crm/models.py:2664`; `stg:crm/equipos_marca_motor.py:136-159`.
- **agentes-13.** MoAI: `MoAI:agents_ai/view_plantillas.py:215-238`; `MoAI:agents_ai/motor_moodle/pruebas_humo.py:1-8`. MensajerIA: `stg:crm/view_equipos_marca.py:166-177`; `stg:crm/view_mi_equipo_marca.py:82-92`; `stg:crm/equipos_marca_motor.py:245-252` y `264-270`. La suite con juez existe para conversación: `prod:crm/funciones_evaluacion_agente.py:1-7`.
- **agentes-14.** MoAI: `MoAI:agents_ai/prompts/version.py:1-27`. MensajerIA: `stg:crm/equipos_marca_motor.py:279-289`. No sirve copiar la huella de MoAI: no cambia cuando se edita una plantilla.
- **agentes-15.** MoAI: `MoAI:agents_ai/motor_moodle/sanitizar.py:19-36`. MensajerIA: `stg:crm/equipos_marca_motor.py:39-40` y `89-94`.
- **agentes-16.** MoAI: `MoAI:agents_ai/motor_moodle/saneo_salida.py:13-22`. MensajerIA: `stg:crm/equipos_marca_motor.py:34`, `228-233` y `320-321`. Precisión: la ventana es de 60 caracteres con saltos de 30; una cita de unos 90 o más dispara siempre.
- **agentes-20.** MoAI: `MoAI:agents_ai/creditos/topes.py:190-242`; `MoAI:agents_ai/view_equipo_ia.py:24-60`. MensajerIA: `stg:crm/equipos_marca_motor.py:283-284` y `303`; `stg:crm/equipos_marca.py:211-224` y `236-242`.
- **agentes-17.** MoAI: `MoAI:agents_ai/view_plantillas.py:95-98`; `MoAI:agents_ai/motor_moodle/sanitizar.py:33-36`. MensajerIA: `prod:agents_ai/agente_consultor.py:274-287` y `1121-1125`; `prod:agents_ai/prompts/plantillas.py:23`; `prod:agents_ai/agentes/auditor.py:444-473`. Precisión: en MoAI quien reemplaza el prompt es el administrador, no el cliente.
- **agentes-18.** MoAI: `MoAI:agents_ai/motor_moodle/saneo_salida.py:88-100`. MensajerIA: `prod:agents_ai/prompts/plantillas.py:16-34`; `stg:crm/equipos_marca_base.py:11-13`. Precisión: los textos de pantalla de MoAI siguen con voseo (`MoAI:agents_ai/funciones_tokens.py:122`).

### d.5 Consola de administración, clientes y experiencia de uso

| Id | Brecha | Valor | Esfuerzo | Migración | Recomendación |
|---|---|---|---|---|---|
| consola-1 | El inicio del administrador no muestra nada de IA | Alto | Mediano | No | Un bloque "IA de la plataforma" en el Resumen con 4 datos enlazados, con el mismo patrón tolerante a fallos |
| consola-3 | Falta una cola "Requiere tu atención" | Alto | Mediano | No | Un bloque arriba del Resumen con filas de gravedad, título, detalle y enlace. Si no hay nada, "Todo en orden" |
| consola-5 | El listado de clientes no deja ver el estado de un vistazo ni filtrar por él | Medio | Mediano | No | Insignias de redes, cuenta caída, IA encendida y sin tope. Calcular con consultas agregadas, no una por fila |
| consola-6 | No hay panel de tareas programadas | Alto | Grande | Sí (solo el paso 2) | Paso 1, sin migración: pantalla de solo lectura con la última corrida de cada proceso. Paso 2: tabla con interruptor y latido |
| consola-8 | Configurar IA no explica el orden de los pasos. Ya en prod. | Medio | Chico | No | Una lista corta de pasos con su estado real. Dejar la clave por defecto en un solo lugar |
| consola-11 | Dos estados vacíos piden correr comandos del servidor | Medio | Chico | No | Cambiar el texto por un botón "Cargar valores base", como ya existe para precios |
| consola-12 | "Entrar como": sin aviso de regreso en el chat y sin respaldo del camino de vuelta | Medio | Chico | No | Llevar la franja a un parcial y cargarlo en los tres layouts. Evaluar el respaldo en cookie firmada |
| consola-13 | No hay purga programada de históricos | Medio | Mediano | No | Evaluarla por días de retención, en tandas y con modo de prueba. La parte de precios va en catalogo-12 |
| consola-14 | La documentación de la consola no cubre la operación | Medio | Mediano | No | Una sección "Operación" solo para el administrador. Empezar por el mapa de pantallas |
| consola-15 | No hay copiloto del administrador | Bajo | Grande | No | No hacerlo ahora. Antes deben existir los indicadores y la cola de atención |
| consola-18 | Hay dos funciones con clave propia de las seis que pide el modelo de perfiles. Ya en prod. | Medio | Mediano | Sí | Decir en la pantalla qué funciones usan hoy la clave de uso general. Mover la capacidad al catálogo cuando se autorice |
| consola-19 | Bloques marcados SOLO-STAGING dentro de vistas reales | Medio | Chico | No | Antes de cada publicación, buscar el marcador en los archivos del lote y fallar si aparece |
| consola-20 | Detalles: orden de Equipos de marca, ficha sin bloque de IA y confirmación | Bajo | Chico | No | Orden 5. Mostrar siempre el bloque con un texto cuando no haya perfil de IA. Avisar que hay que revisar otra vez |

Evidencia y precisiones:

- **consola-1.** MoAI: `MoAI:templates/seguridad/index_adm.html:51-58` y `94-100`; `MoAI:seguridad/funciones_panel_adm.py:57-66`. MensajerIA: `prod:seguridad/resumen_plataforma.py:88-112` y `211-250`.
- **consola-3.** MoAI: `MoAI:agents_ai/view_equipo_ia.py:153-193`. MensajerIA: `prod:seguridad/funciones_inicio.py:373-388`; `prod:crm/templates/crm/centro_ia/_claves_plataforma.html:22-23`. Precisión: la campana general ya junta parte de los avisos de IA (`prod=stg:crm/topes_ia.py:269-289`), pero no es una cola de pendientes.
- **consola-5.** MoAI: `MoAI:templates/autenticacion/personas/listado.html:128-152`; `MoAI:autenticacion/cli_usuario.py:571-586`. MensajerIA: `prod:templates/autenticacion/personas/listado.html:14-47` y `176-181`.
- **consola-6.** MoAI: `MoAI:seguridad/models.py:530-569`; `MoAI:seguridad/adm_crons.py:32-40` y `59-81`; `MoAI:seguridad/funciones_cron.py:43-75`. MensajerIA: `prod:core/funciones.py:1082-1091`; `prod:seguridad/models.py:488`; `prod:seguridad/funciones_inicio.py:373-388`. Precisión: son 17 scripts más el archivo de inicio del paquete, no 18.
- **consola-8.** MoAI: `MoAI:templates/agents_ai/centro/hub.html:18-47` (guía de tres pasos). MensajerIA: `prod=stg:crm/templates/crm/centro_ia/index.html:122` y `134`; `prod=stg:crm/view_centro_ia_claves.py:71`.
- **consola-11.** MensajerIA: `prod:crm/templates/crm/centro_ia/index.html:201` y `279`. MoAI tiene el mismo defecto (`MoAI:templates/seguridad/crons/listado.html:81`).
- **consola-12.** MoAI: `MoAI:seguridad/cambiar_sesion_view.py:8-18` y `52-56`. MensajerIA: `prod:templates/base.html:229-230` y `331-335`; `prod:seguridad/cambiar_sesion_view.py:38` y `53`. Hipótesis: que la sesión se pierda aquí como en MoAI.
- **consola-13.** MoAI: `MoAI:core/funciones_purga.py:9-21`; `MoAI:seguridad/management/commands/purgar_historicos.py:12-24`. MensajerIA: no hay script de purga en `prod:cron_jobs/`.
- **consola-14.** MoAI: `MoAI:seguridad/docs/documentacion.py:25` y `28`; `MoAI:.ai/docs/manual_administrador.md`. MensajerIA: `prod:seguridad/docs/documentacion.py:16-53`.
- **consola-15.** MoAI: `MoAI:agents_ai/copiloto/acciones.py:1-13`. MensajerIA: sin equivalente. El patrón "proponer y confirmar con código de un solo uso" ya existe para las claves (`prod=stg:crm/view_centro_ia_claves.py:90-150`).
- **consola-18.** MoAI: `MoAI:agents_ai/models/models_ia.py:686-713`. MensajerIA: `prod=stg:crm/claves_defecto.py:25-28` y `40-47`; `prop:modelo_perfiles.md:8`. Precisión: MoAI tampoco cubre las seis; no tiene clave propia de transcripción ni de visión. Atenuante: aquí la transcripción no usa clave (`prop:clave_por_funcion.md:13`).
- **consola-19.** MensajerIA: `stg:crm/view_centro_ia.py:188-191`; `stg:autenticacion/view_persona.py:237-240`; `stg:seguridad/view_resumen_plataforma.py:29-33`; `stg:crm/view_mientrenamiento.py:2495-2498`. El marcador aparece en 13 archivos. Precisión: están protegidos por un ajuste; el riesgo es copiarlos tal cual.
- **consola-20.** MoAI: `MoAI:templates/autenticacion/personas/ficha.html:239-248`. MensajerIA: `stg:seguridad/etapas.py:78` y `196`; `stg:autenticacion/view_persona.py:256-262`; `stg:crm/view_centro_ia_claves.py:121-128`. Los puntos 2 y 3 ya están en producción.

---

## (e) Brechas dudosas o refutadas

Estas 16 brechas no pasaron la verificación tal como se escribieron. No son hechos. Se anota qué se afirmó, qué corrigieron los verificadores y qué queda en pie. Las repetidas van juntas.

**1. claves-5 y catalogo-11: "el modelo nuevo pide tocar código".**
- Se afirmó: el modelo de una clave solo se elige de una lista fija del código.
- Corrección: MensajerIA ya lista modelos en vivo desde el proveedor y los guarda sin pasar por la lista fija. Funciona para Gemini, OpenAI, Claude y Ollama, en claves del perfil, desde Mi entrenamiento. Evidencia: `prod:agents_ai/providers/__init__.py:191-222`; `prod:crm/view_mientrenamiento.py:200-229` y `268-279`.
- Queda en pie: falta para Huawei y DeepSeek, para las claves globales y en el formulario de Configurar IA, que valida contra la lista fija (`prod=stg:crm/models.py:1009-1010`). Por eso el modelo en uso solo entró por el script (`prod:scripts/registrar_clave_ia.py:27-32`). Precios y lista de modelos siguen separados.
- El lado de MoAI sí se sostiene: su selector sale del catálogo (`MoAI:agents_ai/providers/catalogo_llm.py:201-230`; `MoAI:agents_ai/forms.py:19-30` y `68-77`).

**2. claves-6: "no se puede probar la conexión antes de guardar".**
- Corrección: la clave global ya aparece en Configurar IA, con botón Reactivar (`prod:crm/templates/crm/centro_ia/_claves_plataforma.html:34`). Y sí hay prueba antes de guardar, pero solo por script (`prod:scripts/registrar_clave_ia.py:37-43`).
- Queda en pie: falta probar en pantalla antes de guardar y falta el botón Probar para las claves globales.
- Ojo al copiar: la prueba de MoAI devuelve a la pantalla el texto crudo del proveedor (`MoAI:agents_ai/funciones_tokens.py:631`).

**3. claves-8: "sin clave elegida, el sistema usa otra en silencio".**
- Corrección: no es en silencio y no afecta a los chats de clientes. La pantalla dice "Sin elegir: se usa…" y "La clave elegida ya no sirve" (`prod=stg:crm/templates/crm/centro_ia/_claves_defecto.html:13` y `19-21`). Para los asistentes de clientes no hay caída: devuelve vacío (`prod=stg:crm/claves_defecto.py:167-173`).
- Queda en pie: las funciones del sistema, como clasificar comentarios, sí caen a la global marcada o a la más nueva (`prod=stg:crm/ia_config.py:225-238`). El aviso solo se ve dentro de Configurar IA.

**4. claves-10: "eliminar una clave asignada deja la función sin dueño y sin aviso".**
- Corrección sobre MoAI: no limpia todas las asignaciones. Solo las claves por rol de las plantillas (`MoAI:agents_ai/models/models_ia.py:882-889`).
- Corrección sobre MensajerIA: la pantalla marca la clave que ya no sirve. Si el proveedor desactiva una global, el administrador recibe aviso (`prod=stg:crm/topes_ia.py:192-195`). No se encontró en pantalla una acción para eliminar una clave global (`prod:crm/view_centro_ia.py:379-384` y `430-438`).
- Queda en pie: no hay candado que impida desactivar una clave elegida, ni aviso fuera de Configurar IA.

**5. claves-13: "falta la clave por experto".**
- Corrección: staging ya trae clave por especialista y una segunda clave (`stg:crm/models.py:2660-2663`; `stg:crm/equipos_marca_claves.py:23`).
- Queda en pie: falta el valor global por rol y la tabla de clave por función, que sigue en diseño (`prop:clave_por_funcion.md:9`).

**6. catalogo-10 y consola-9: "Uso y costos tiene pocos cortes y no se ve por función".**
- Corrección: los cortes por día, por agente y por origen ya existen, con fechas libres y detalle de hasta 100 llamadas. Están en Mi entrenamiento, por clave de un perfil (`prod:crm/view_mientrenamiento.py:2207-2264` y `2269-2312`). El modelo de perfiles pide "consumo, uso y trazabilidad"; no pide literalmente el uso por función (`prop:modelo_perfiles.md:8-11`).
- Queda en pie: la vista del administrador solo tiene 7, 30 o 90 días y cortes por modelo, clave y cliente (`prod=stg:crm/uso_ia.py:58-105`). Falta llevar esos cortes ahí y a las claves globales. La columna del especialista se escribe y nadie la lee.

**7. catalogo-13 y consola-10: "las alertas son solo en tokens y por clave".**
- Corrección: no son solo por clave. Hay aviso de consumo mensual de toda la plataforma, avisos al cortar por tope de plataforma, de cliente o de agente, y aviso de clave global sin cupo o desactivada (`prod=stg:crm/topes_ia.py:184-195`, `355-359` y `407`).
- Queda en pie: todos los umbrales están en tokens, no en USD. La alerta por clave enlaza a la pantalla de entrenamiento y no al detalle del gasto (`prod:crm/alertas_consumo.py:55` y `76`). No hay alerta de costo anormal.

**8. catalogo-15: "borrar una clave borra su historial de consumo".**
- Corrección: la relación es en cascada (`prod:crm/models.py:1320-1323`), pero la aplicación no borra claves de forma física. Eliminar es un borrado lógico (`prod:crm/view_centro_ia.py:430-438`).
- Queda en pie: es un riesgo latente. El historial solo se perdería con un borrado hecho fuera de las pantallas o al borrar un perfil (`prod=stg:crm/models.py:1006`). Cambiar la relación lo cierra; es una migración de estado.

**9. agentes-9: "MoAI permite crear y quitar expertos; nosotros no".**
- Corrección sobre MoAI: la pantalla existe, pero la función viene apagada. El motor ignora esos expertos mientras un parámetro esté en 0 (`MoAI:agents_ai/motor_moodle/nodos/expertos.py:23-27`). No se confirmó su valor real.
- Queda en pie: en staging no hay acción para crear ni quitar un especialista (`stg:crm/view_equipos_marca.py:186-201`). Es una carencia real, pero MoAI no es prueba de que haga falta.

**10. agentes-19: "MoAI controla el vocabulario por código".**
- Corrección: la comparación no aplica. El vocabulario de MoAI sirve para entender pedidos de entrada. No revisa palabras de la respuesta (`MoAI:agents_ai/motor_moodle/lexico.py:300-306`).
- Queda en pie: MensajerIA confía al modelo las palabras que la marca evita y nada revisa la salida (`stg:crm/equipos_marca_motor.py:116` y `216-225`). Paso barato propio: buscarlas por código después del Redactor.

**11. consola-2: "no hay campana de alertas de IA".**
- Corrección: sí hay campana y sí recibe avisos de IA (`prod:templates/base.html:175-201`; `prod=stg:crm/topes_ia.py:269-289`).
- Queda en pie: falta un indicador fijo del estado de la IA y un aviso global cuando no hay clave de uso general.

**12. consola-4: "la ficha del cliente no muestra su uso de IA".**
- Corrección: la ficha ya muestra el tope mensual del cliente y el nivel de IA de la plataforma (`prod:crm/templates/crm/centro_ia/_ia_cliente.html:16`; `prod:templates/autenticacion/personas/ficha.html:90`). Staging ya calcula tokens por marca (`stg:crm/equipos_marca.py:211-224` y `236-242`).
- Queda en pie: faltan los tokens y el costo del cliente, el último ingreso y la historia.

**13. consola-7: "MoAI tiene candado y envoltorio común en sus tareas".**
- Corrección: el envoltorio existe pero nadie lo llama (`MoAI:seguridad/funciones_cron.py:78-92`). El candado está en 1 de 12 scripts (`MoAI:cron_jobs/databuilder_periodicos.py:78`). MoAI no está mejor que MensajerIA, que lo tiene en 2 de 17.
- Queda en pie: conviene una función común de candado para los scripts que envían, por valor propio. No confirmado: si el servidor ya evita el solape por otro medio.

---

## (f) Lo que MensajerIA ya hace mejor

**Claves**
- La clave nunca sale a pantalla: solo los últimos 4 caracteres, calculados en el servidor. Evidencia: `prod=stg:crm/claves_defecto.py:75-93`.
- El script de registro lee la clave de un archivo con permisos 600, no la imprime y la tapa en los errores. Evidencia: `prod:scripts/registrar_clave_ia.py:14-20`.
- Cadena de respaldo explícita por clave, con tope de saltos y protección contra ciclos. Evidencia: `prod=stg:crm/models.py:1048` y `1057-1062`; `prod=stg:crm/topes_ia.py:123-129`.
- Cupo real en una clave global: se pausa en lugar de desactivarla, y se avisa al administrador una vez, nunca al cliente. Evidencia: `prod=stg:crm/topes_ia.py:169-188`. Conservar esto, corrigiendo solo el caso de ritmo.
- IA de la plataforma apagada por defecto para cada cliente, con niveles y tope mensual obligatorio. Evidencia: `prod=stg:crm/claves_defecto.py:35-36`, `139-152` y `167-173`.
- Topes por plataforma, cliente y agente, con paso a un asesor. Evidencia: `prod:.ai/docs/topes_ia.md:3-5` y `29-32`; `prod:crm/models.py:1179-1200`.
- A prueba de fallos: si el cálculo de topes o de claves falla, la IA sigue y no se rompe la transacción. Evidencia: `prod=stg:crm/topes_ia.py:207-216` y `247-252`; `prod=stg:crm/claves_defecto.py:109-121`.
- La capacidad de imagen es del modelo, no un interruptor de la clave. Evidencia: `prod=stg:crm/claves_defecto.py:40-57`.
- Separación en los dos sentidos: la clave de imágenes no puede ser la de uso general, y al revés. Evidencia: `prod=stg:crm/claves_defecto.py:68-71`.
- Cambiar una clave por defecto exige simular y confirmar con un código de un solo uso. Evidencia: `prod=stg:crm/view_centro_ia_claves.py:90-150`.
- El formulario valida que el modelo corresponda al proveedor y borra la Base URL donde no aplica. Evidencia: `prod=stg:crm/forms.py:483-494`.

**Imágenes** (todo en `prod=stg:scripts/imagen_de_prueba_minimax.py`, salvo que se indique)
- Nunca descarga direcciones: solo acepta base64 (`:98-99`).
- Tiempos separados para conectar y para leer, sin seguir redirecciones (`:30` y `:83-84`).
- Valida la imagen: tope de tamaño y revisión con Pillow (`:31` y `:102-107`).
- Traduce los códigos de MiniMax a categorías y no muestra el texto crudo (`:35-36` y `:95-97`).
- Detecta la imagen bloqueada por contenido (`:100-101`).
- Recorte al centro a 4:5, pensado para Instagram (`:110-120`).
- Lee la clave de un archivo con permisos 600, sin seguir enlaces (`:45-75`).
- El prompt de imagen ya considera la marca: estilo, qué mostrar, qué evitar y colores. Evidencia: `stg:crm/equipos_marca_motor.py:104-128`.
- La pieza guarda si fue hecha con IA y pasa por aprobación humana. Evidencia: `prod:whatsapp/models.py:3690-3691`.

**Precios y consumo**
- Uso y costos nunca lee textos de prompts ni respuestas; solo cantidades. Evidencia: `prod=stg:crm/uso_ia.py:1-6`.
- La unicidad del precio por modelo respeta el borrado lógico. En MoAI, volver a crear un modelo dado de baja choca con la base. Evidencia: `prod:crm/models.py:1166-1172`; `MoAI:agents_ai/models/models_ia.py:1136-1137`.
- Validación estricta de precios, con restricción en la base. Evidencia: `prod:crm/view_centro_ia_precios.py:41-53`.
- Precios en USD por millón de tokens, la unidad que publican los proveedores. Evidencia: `prod:crm/models.py:1155-1158`.
- El aviso de precio faltante parte del consumo real de 90 días. Evidencia: `prod=stg:crm/view_centro_ia_claves.py:162-180`.
- Las acciones de precios y topes comprueban dos veces que quien pide es administrador. Evidencia: `prod:crm/view_centro_ia_precios.py:87-89` y `96-99`.
- La vista web no llama a internet. MoAI descarga páginas y consulta al modelo dentro de la petición. Evidencia: `MoAI:agents_ai/precios_ia.py:84-88` y `207-230`.

**Equipos de marca y agentes**
- Bloque de datos con delimitador nuevo en cada llamada y aviso de que lo de adentro son datos. Evidencia: `stg:crm/equipos_marca_motor.py:141-152`.
- Los especialistas no tienen herramientas: lo peor que pasa es un borrador malo. Evidencia: `stg:crm/equipos_marca_motor.py:1-8`.
- La salida se exige en JSON, se valida y hay un reintento con la pista del error. Evidencia: `stg:crm/equipos_marca_motor.py:312-327`.
- Exportar e importar una base en JSON, sin claves ni datos de clientes. MoAI no exporta. Evidencia: `stg:crm/equipos_marca.py:470-477` y `487-553`.
- Historial más completo: foto antes de cada cambio, también de la identidad. Evidencia: `stg:crm/equipos_marca.py:254-309`.
- Versión de la base y aviso "hay una base nueva" por marca. Evidencia: `stg:crm/models.py:2622` y `2683`.
- El cliente nunca ve clave, modelo ni tokens al probar. Evidencia: `stg:crm/view_mi_equipo_marca.py:92`.
- Errores del motor en español y sin texto técnico. Evidencia: `stg:crm/equipos_marca_motor.py:35-38`.
- Parámetros en cascada de cuatro niveles: agente, perfil, plataforma y código. Evidencia: `prod:crm/ia_config.py:9-18`.
- Pruebas del agente de conversación dentro de la plataforma: suite con juez y auditor con aplicar y revertir. En MoAI son scripts. Evidencia: `prod:crm/funciones_evaluacion_agente.py:1-7`; `prod:agents_ai/agentes/auditor.py:382`, `440` y `524`.

**Consola**
- "Entrar como" va por POST, valida el destino, no deja anidar y muestra una franja de regreso. Evidencia: `prod:seguridad/cambiar_sesion_view.py:14-31`; `prod:templates/base.html:331-335`.
- El menú del administrador sale de reglas en código. Evidencia: `prod:seguridad/etapas.py:205-221` y `375-400`.
- El Resumen falla por bloques: si una consulta falla, el resto se muestra. Evidencia: `prod:seguridad/resumen_plataforma.py:217-224`.
- La consola solo maneja cantidades, nunca contenido del cliente. Evidencia: `prod:seguridad/resumen_plataforma.py:1-6` y `253-256`.
- Las alertas de consumo se envían a destinatarios elegidos, una vez por día. Evidencia: `prod:crm/templates/crm/centro_ia/_alertas.html:2-4`.
- El estado de servicios cubre base de datos, Redis, pasarela, Tika, Weaviate y Meta. Evidencia: `prod:seguridad/funciones_inicio.py:395-478`.
- Configurar IA está en 4 entradas con sus pestañas. MoAI necesitó tres centros para ordenar más de 20 pantallas. Evidencia: `stg:crm/view_centro_ia.py:56-74`.

---

## (g) Lo no cubierto y lo no confirmado

### g.1 Partes de MoAI que nadie revisó

El material de la revisión decía "áreas no cubiertas: ninguna". Es incorrecto. Estas partes existen, se comprobó hoy que los archivos están, y no se estudiaron. Van en orden de interés para un CRM omnicanal:

1. **Chat web público con paso a persona.** Presencia de asesores, cola "esperando agente", historial y reportes. Es lo más parecido a nuestro widget y a nuestra bandeja. Evidencia: `MoAI:agents_ai/agentes_web/handoff.py:1-14`; `MoAI:agents_ai/agentes_web/urls_publicas.py`.
2. **Caché de respuestas por significado y atajos de chat.** Ahorro directo de tokens en preguntas repetidas. Evidencia: `MoAI:agents_ai/motor_moodle/cache_semantico.py:1-6`; `MoAI:agents_ai/motor_moodle/atajos_chat.py`.
3. **Operaciones confiables.** Despachos, reconciliador, trabajos y autorización. Sirve para envíos sin duplicar. Evidencia: `MoAI:agents_ai/operaciones/` (15 entradas).
4. **Búsqueda de conocimiento completa.** Almacén de vectores, reordenador, traza de búsqueda y pantallas de administración. Las áreas solo vieron la clave de embeddings. Evidencia: `MoAI:agents_ai/vectorstore/` (12 entradas); `MoAI:agents_ai/motor/rag_core.py`; `MoAI:agents_ai/motor/reranker.py`; `MoAI:agents_ai/view_rag_admin.py`.
5. **Embeddings locales sin nube.** Hay una vía para vectorizar sin clave de pago. Cambia la brecha claves-11. Evidencia: `MoAI:agents_ai/providers/llm/fastembed_local.py:1-5`.
6. **Memoria y resumen de conversaciones, minería y aprendizaje.** Evidencia: `MoAI:agents_ai/memoria/historial.py`; `MoAI:agents_ai/analitica/mineria_conversaciones.py`; `MoAI:cron_jobs/resumir_conversaciones.py`.
7. **Voz.** Transcripción con consumo por minuto y origen propio. El modelo de perfiles pide "transcripción" como función. Evidencia: `MoAI:agents_ai/funciones_voz.py:1-6`.
8. **Protección de datos personales** en las herramientas del motor. Evidencia: `MoAI:agents_ai/herramientas_motor/pii.py`.
9. **Monitoreo de las instalaciones del cliente**, con motor de alertas y sondeo. Equivale a vigilar cuentas conectadas. Evidencia: `MoAI:monitoreo/README.md:1-4`; `MoAI:monitoreo/motor_alertas.py`.
10. **Otras:** la aplicación `databuilder` (165 archivos, la segunda más grande), el servicio web y su autenticación (`MoAI:agents_ai/urls_webservice.py`), el asistente del sitio público (`MoAI:public/view_asistente_producto.py`), avisos push (`MoAI:pwa/notificaciones.py`), auditoría y respaldo (`MoAI:seguridad/view_auditoria.py`), evaluaciones y salud del motor (`MoAI:agents_ai/view_evaluaciones.py`) y la suite de pruebas (`MoAI:agents_ai/tests/`).

### g.2 Hipótesis sin probar

Nada se ejecutó. Estas afirmaciones se deducen del código:

- Respuestas vacías y error 400 con Huawei (claves-3).
- `failed_count` como texto (imagenes-4).
- Plan del Estratega cortado a 3.000 tokens (agentes-6).
- Efecto de los ejemplos en prosa (agentes-4).
- Código de color dibujado como texto en la imagen (imagenes-11).
- Pérdida de la sesión al "Entrar como" (consola-12).

### g.3 Datos que dependen de la base y no se leyeron

- Que la única clave global sea de Huawei. Lo dice solo `prop:clave_por_funcion.md:13`.
- Que no haya conocimiento vectorizado hoy.
- Qué valores guarda hoy el campo de origen del consumo.
- Los nombres reales del menú de MoAI. En el código las pantallas se llaman distinto que en la descripción (`MoAI:agents_ai/view_plantillas.py:40`; `MoAI:agents_ai/view_lexico.py:33`).
- Si los expertos propios de MoAI están encendidos.
- Si la migración 0072 de staging está autorizada o aplicada.
- Si el servicio de producción ya cargó el código de "clave por defecto".

### g.4 No confirmado

- **"Lee fotos y PDF" y "Permite editar imágenes".** No aparecen en el código de MoAI revisado, ni como campo, ni en el formulario, ni en la plantilla. Si se vieron en pantalla, vienen de otro despliegue.
- **Precios y modelos de proveedores.** `image-01` a 0,0035 USD, MiniMax-M2 y deepseek-v4-flash salen de comentarios del código de MoAI. No se contrastaron. El diseño de MiniMax dice que `image-01` está en la sección antigua y que MiniMax-M2 ya no figura (`prop:proveedor_minimax.md:41-42`).
- **Cifrado de las claves en reposo.** En los dos productos el campo es texto plano. No se revisó si hay cifrado de base o de disco.
- **Forma real de la respuesta de MiniMax:** si los errores llegan siempre con HTTP 200, si acepta ancho y alto exactos, el tamaño en píxeles de cada proporción y el formato real de salida.
- **Qué JavaScript del widget muestra el costo y el modelo.** Sí está confirmado que la respuesta los lleva.
- **Si MoAI exporta informes a hoja de cálculo.** No se encontró.
- **Si los scripts de tareas de MensajerIA evitan el solape por otro medio**, por ejemplo en el crontab del servidor.
- **Citas que no se reabrieron:** `stg:scripts/test_registrar_clave_ia.py:258-262`; `stg:crm/test_precios_topes.py:447-454`; `stg:crm/test_equipos_marca_motor.py:128-134`; `stg:whatsapp/models.py:3710-3711`; `prop:equipos_de_marca.md:27`; `MoAI:scripts/seed_keys_imagenes.py:35-37`; las líneas de `MoAI:crm/models.py`.
- **Plantillas de MoAI no leídas completas:** la del equipo (1.010 líneas), la del modal de prueba de imagen y las del cliente.
- **Claves escritas en código.** Hay una clave escrita en `MoAI:scripts/seed_modulos.py:55` (usuario de demostración). No se copió. El mensaje de error de `MoAI:agents_ai/providers/images/minimax.py:71-72` nombra un archivo de credenciales. No se abrió.
- **Líneas corridas.** Muchas citas del material tenían las líneas movidas. Se corrigieron las que los verificadores señalaron. Las de staging pueden moverse otra vez.

### g.5 Riesgos de copiar algo de MoAI tal cual

- **Tiempos y reintentos.** 90 segundos por llamada y 180 por imagen, con hasta 3 claves en serie y sin tope de tiempo total. Evidencia: `MoAI:agents_ai/providers/llm/base.py:22-23`; `MoAI:agents_ai/providers/images/minimax.py:67`; `MoAI:agents_ai/motor_moodle/helper_chat.py:546-569`. Un chat entrante necesita respuesta en segundos y tiene ventana de 24 horas.
- **Prompts de imagen.** Piden ilustración didáctica, sin texto ni personas, y solo tres proporciones. Las redes piden 4:5, marca y a veces producto real. Evidencia: `MoAI:agents_ai/prompts/imagenes.py:13-26`; `MoAI:agents_ai/providers/images/minimax.py:62-65`.
- **Tarea que cambia precios sola.** Evidencia: `MoAI:cron_jobs/sync_precios_litellm.py:63-101`.
- **Botón Probar que apaga la clave** ante un error no clasificado. Evidencia: `MoAI:agents_ai/funciones_tokens.py:144-149`.
- **Filtro de clientes que recorre usuarios uno por uno.** Evidencia: `MoAI:autenticacion/cli_usuario.py:575-585`.
- **"Entrar como" por enlace GET.** Evidencia: `MoAI:seguridad/cambiar_sesion_view.py:24-29`.
- **Textos con voseo.** Evidencia: `MoAI:agents_ai/funciones_tokens.py:122`.
- **Identificador HTTP con su marca.** Evidencia: `MoAI:agents_ai/precios_ia.py:40`.

### g.6 Duplicados que inflaban el conteo

- agentes-1 con consola-16.
- claves-4 con imagenes-1 y consola-17.
- catalogo-13 con consola-10.
- claves-5 con catalogo-11.
- catalogo-10 con consola-9.

### g.7 Qué se releyó al escribir este documento

Se releyeron hoy, línea por línea: el cliente de imágenes de MiniMax de MoAI, su tabla de claves y su resolvedor, su clasificador de errores y sus acciones de "predeterminada"; y en MensajerIA, los módulos de topes, claves por defecto, resolución de clave por defecto, el manejo de errores de mensajes entrantes, el motor de claves de Equipos de marca, la plantilla de claves por defecto, el script de imagen de MiniMax, el proveedor de Huawei, la prueba de clave, el cálculo de costos y la respuesta del widget. También se comparó producción con staging en 16 archivos. El resto sale de las cinco revisiones por área y de las dos pasadas de verificación.

---

## (h) Propuesta de lotes pequeños, en orden

Reglas que se respetan: lotes pequeños, directo en el repositorio principal, sin reescribir un lote ya entregado. Lo que está publicado se corrige con un lote de arreglo. Lo que sigue en staging se corrige dentro de su lote, antes de entregarlo.

| Orden | Lote | Qué incluye | Migración | Encaja en |
|---|---|---|---|---|
| 1 | Arreglos de claves publicadas | Clasificador único de errores (claves-1, claves-2). Tapar la clave en los errores (claves-9). Botón Probar que no apague la clave por un error no clasificado. Aviso fijo "sin clave de uso general" y candado al desactivar la clave elegida (lo que queda de claves-8, claves-10 y consola-2). Ocultar el selector de imágenes y la mención a MiniMax (claves-4). Un solo lugar para la clave por defecto y botón en los estados vacíos (consola-8, consola-11) | No | **Clave por defecto**, como lote de arreglo aparte: ese lote ya está en el árbol de producción |
| 2 | Lo que ve el cliente | Quitar modelo, tokens y costo del widget y del chat de prueba (catalogo-1). Interruptor y recorte del texto guardado (catalogo-16) | No | Lote propio |
| 3 | Precios coherentes | Una sola tabla (catalogo-2). Precio según quién sirve el modelo (catalogo-4). "Cargar precios" sin romper la suscripción (catalogo-5). Aviso por procedencia del precio (catalogo-6). Costo de suscripción a parámetros (catalogo-18). Recorte de la Base URL (claves-7) | No | Lote propio |
| 4 | Huawei | Trato de razonamiento y tiempo de espera de nube (claves-3). Antes, revisar las trazas | No | Lote propio |
| 5 | Equipos de marca, antes de entregar el lote B | Clave de uso general (agentes-1). Límites de la marca como datos (agentes-2). Cambio de clave ante error (agentes-3). Ejemplos en JSON (agentes-4). Esquema por rol (agentes-5). Tope por rol (agentes-6). Recorte ordenado (agentes-7). Campo sin uso (agentes-12). Base y versión en la pieza (agentes-14). Limpieza y guarda (agentes-15, agentes-16). Consumo atribuido al cliente (catalogo-7). Marcador SOLO-STAGING (consola-19). Orden del menú (consola-20). Orden de migraciones (claves-15) | Sí: las 0071 y 0072 del propio lote, por autorizar | **Equipos de marca** |
| 6 | MiniMax M1: proveedor y chat | Proveedor 9, mapeado por nombre. Modelos en la lista. Volver a mostrar el selector de imágenes cuando exista el proveedor (claves-4) | Sí (estado) | **MiniMax** |
| 7 | MiniMax M2: imágenes | Cliente en la aplicación a partir del script (imagenes-2). Tabla de proporciones (imagenes-3). `failed_count` y errores HTTP (imagenes-4, imagenes-5). Fila de precio y consumo por imagen (imagenes-6, catalogo-8). Prueba de imagen (imagenes-7). Controles de gasto (imagenes-9). Prompt (imagenes-11). Filtro "no chat" en las claves propias del agente | Depende: la fila de precio escribe en la base; una columna de unidades, si se elige, es migración | **MiniMax** |
| 8 | Imágenes en el Planificador | Generación en segundo plano con estado (imagenes-8). Registro por imagen (imagenes-10). Gemini como segundo proveedor (imagenes-12) | No | **MiniMax M3** y el lote 3 del Planificador |
| 9 | Consumo con costo | Costo y proveedor por llamada (catalogo-3). Un solo punto de registro (catalogo-9). Consumo de la vectorización (catalogo-14). Cortes por origen, agente y especialista en la vista del administrador (lo que queda de catalogo-10 y consola-9) | Sí | Lote propio. Conviene antes de **Pauta con IA** |
| 10 | Consola con IA | Bloque de IA en el Resumen (consola-1). Cola "Requiere tu atención" (consola-3). Tokens y costo en la ficha (lo que queda de consola-4). Insignias y filtros de clientes (consola-5). Franja de "Entrar como" en el chat (consola-12) | No | Lote propio |
| 11 | Agente de conversación | Historial del prompt, reglas fijas y limpieza de entrada (agentes-17). Plantilla por defecto sin voseo (agentes-18) | Sí (tabla de revisiones) | Lote propio |
| 12 | Equipos de marca, segunda vuelta | Asignar base (agentes-8). Borrador y publicar (agentes-10). Ver cambios (agentes-11). Ver el mensaje armado y casos de prueba (agentes-13). Tokens por especialista (agentes-20) | No | **Equipos de marca**, después del lote B |
| 13 | Tareas programadas y operación | Pantalla de solo lectura de tareas (consola-6, paso 1). Candado común (lo que queda de consola-7). Purga (consola-13). Documentación de operación (consola-14) | No en el paso 1 | Lote propio |
| 14 | Revisión asistida de precios | Propuesta sin escribir y aplicación fila por fila (catalogo-12) | No. Llama a internet: pedir permiso | Puede ser el primer uso del componente "Propuesta de cambio" de **Pauta con IA** |

**Para después o a la espera de una decisión:** vectorizar con más proveedores (claves-11), repartir clientes entre claves (claves-12), tabla de clave por función (lo que queda de claves-13 y consola-18), tarifa por clave (claves-14), catálogo como selector de modelos (lo que queda de claves-5 y catalogo-11), proteger el historial al borrar una clave (catalogo-15), tokens de caché (catalogo-17), créditos (catalogo-19), estimación antes de llamar (catalogo-20), copiloto (consola-15), crear especialistas (agentes-9), palabras a evitar (agentes-19) y el paso 2 de tareas programadas (consola-6).

**Cómo encaja Pauta con IA** (`prod:.ai/docs/estudio_pauta_con_ia.md`, secciones 6 y 8):

- **"Crear anuncios" usa el motor del lote B.** Hereda los arreglos del lote 5: clave de uso general, cambio de clave, tope por rol y validación por esquema. Conviene cerrarlos antes.
- **"Propuesta de cambio" es el mismo principio** que MoAI usa en su copiloto y en su revisión de precios: proponer, mostrar y aplicar solo lo aprobado. MensajerIA ya lo tiene para las claves (`prod=stg:crm/view_centro_ia_claves.py:90-150`). No hace falta copiar nada de MoAI: basta con reutilizar lo nuestro.
- **Antes de sumar funciones de Pauta**, conviene tener el registro único de consumo (lote 9) y la estimación previa para pedidos caros (catalogo-20).
- **Las imágenes de los anuncios** usarían el cliente del lote 7.

**Decisiones y permisos que se piden al dueño:**

1. Autorizar las migraciones: las 0071 y 0072 de Equipos de marca, el proveedor 9 de MiniMax (de estado), el costo por llamada y la tabla de revisiones del agente.
2. Selector de imágenes: ocultarlo ahora, o esperar a MiniMax.
3. Marcas sin tope mensual: si pueden pedir contenido con la clave de la plataforma o no.
4. Plantilla por defecto del agente de conversación: aprobar el cambio a "tú", porque afecta a los agentes sin plantilla propia.
5. Permiso para escribir la fila de precio de `image-01` y para una revisión de precios que llama a internet.
6. Modelo de imágenes: `image-01`, que es barato y antiguo, o el modelo actual de MiniMax, que edita y cuesta más (`prop:proveedor_minimax.md:41` y `233-239`).
