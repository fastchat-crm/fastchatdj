# Estudio: automatizaciones de Instagram (comentario o historia, respuesta automática y tarjeta con enlace)

> Fecha de consulta: 2026-11-27. Versión vigente de Graph API: v26.0 (publicada el 29 de julio de 2026, según el registro de versiones de Meta).
> Alcance: qué permite Meta hoy, qué hacen ManyChat y HighLevel, y qué tiene ya MensajerIA. Solo lectura: no se tocó código.
> Método: búsqueda web sobre la documentación oficial de Meta y lectura del código. No se hizo ninguna prueba contra una cuenta real de Meta. Lo que no se pudo confirmar está en la sección (e).
> Documentos previos relacionados: `instagram_comentarios.md`, `publicacion_redes.md`, `tiktok_integracion.md`.

---

## (a) Resumen de una página para el dueño

**Lo que el dueño describió** es la automatización de "comenta y te mando el enlace". Una persona comenta una publicación (o responde una historia). El sistema le contesta solo, en público y por mensaje directo. El mensaje trae una tarjeta con botón de enlace.

**Buena noticia: MensajerIA ya hace gran parte.**
- Ya recibe el comentario, lo compara con palabras clave (o con la IA), responde en público y manda el mensaje privado.
- Ya manda un mensaje con hasta 3 botones, y los botones de enlace llevan conteo de clics.
- Ya tiene "exigir seguir", mensaje de apertura con botón, seguimiento y un juego de 9 reglas base.
- Ya reacciona a la palabra clave escrita por mensaje directo o como respuesta a una historia.

**Lo que falta, en orden de valor:**
1. **La tarjeta con imagen.** Hoy el mensaje es texto con botones. Meta admite una "plantilla genérica": imagen, título, subtítulo y hasta 3 botones. Es lo que se ve como "cajita con enlace".
2. **Historias bien resueltas.** Hoy una respuesta a una historia se trata como un mensaje cualquiera. No se lee de qué historia viene. La mención en una historia no dispara nada.
3. **Plantillas listas** tipo "comenta LA PALABRA y te envío el enlace", en tres pasos y sin jerga.
4. **Comentarios en vivo** (Instagram Live): no está.
5. **Menú de bienvenida:** "ice breakers" (preguntas de arranque), menú persistente y respuestas rápidas: no están.

**Reglas de Meta que mandan:**
- Solo se permite **un mensaje privado por comentario**, hasta **7 días** después del comentario. En Instagram Live, solo mientras dura la transmisión.
- Después de ese mensaje, la persona tiene que contestar o tocar un botón. Entonces se abre una ventana de **24 horas** para seguir escribiendo.
- Hay que tener consentimiento y avisar que es un asistente automático donde la ley lo pida.

**TikTok:** no hay forma oficial de mandar un mensaje privado a quien comenta. Solo se puede responder en público e invitar a escribir.

**Propuesta:** tres lotes pequeños (tarjeta, historias, plantillas) y dos opcionales (en vivo, menú de bienvenida). Detalle en (d).

---

## (b) Cómo funciona cada automatización, con sus límites

### 1. Instagram: comentario a respuesta pública y mensaje privado

Pasos que sigue el sistema:
1. Alguien comenta una publicación o reel. Meta avisa por webhook (`comments`).
2. El sistema revisa las reglas: palabra clave, publicación elegida o, si ninguna coincide, la IA por intención.
3. Responde en público (`POST /{comment_id}/replies`). Conviene rotar varios textos: repetir el mismo atrae marcas de spam.
4. Manda el mensaje privado (`private reply`): `POST /{page_id}/messages` con `recipient.comment_id`. Con "Instagram API with Instagram Login" el camino es `/{IG_ID}/messages` en `graph.instagram.com`.
5. Si la persona contesta o toca un botón, se abre la ventana de 24 horas y el chat sigue como cualquier conversación.

Límites confirmados en la documentación oficial:
- Plazo: 7 días desde que se creó el comentario. Instagram Live es la excepción: solo mientras dura la transmisión.
- Un solo mensaje enviado a quien comentó. Un segundo mensaje solo si la persona responde, dentro de 24 horas de su respuesta.
- Desde 2021, el mensaje privado de comentario ya no necesita la etiqueta `human_agent`.

Permisos:
| Conexión | Permisos para comentarios y respuesta privada |
|---|---|
| Facebook Login (la que usa MensajerIA hoy: página + token de página) | `instagram_manage_comments`, `pages_messaging` (más `instagram_manage_messages` para los chats) |
| Instagram Login | `instagram_business_basic`, `instagram_business_manage_comments`, `instagram_business_manage_messages` |

Webhooks: `comments` y `live_comments` (con Instagram Login ambos piden `instagram_business_basic` y `instagram_business_manage_comments`). Para recibirlos hace falta que la app esté en modo "Live" y con Acceso Avanzado cuando se atienden cuentas ajenas.

Diferencias entre las dos conexiones:
- Facebook Login exige página de Facebook enlazada y token de página.
- Instagram Login no exige página de Facebook. Es más sencillo para el cliente, pero es otro flujo de autorización y otros nombres de permisos.
- Acceso Avanzado exige revisión de la app y verificación de empresa cuando la app atiende cuentas que no son del dueño de la app.

### 2. Instagram: comentarios durante un Live

- Llega por el webhook `live_comments`.
- El mensaje privado solo se puede enviar mientras la transmisión sigue. Al terminar, ya no.
- ManyChat lo ofrece como disparador aparte: responde una sola vez al primer comentario de cada espectador.

### 3. Instagram: respuesta a una historia (story reply)

- La persona responde la historia con texto o reacción. Llega como un mensaje normal por el webhook `messages`.
- El mensaje trae un objeto `reply_to.story` con el identificador y la dirección de la historia. Meta añadió `link_sticker_url` dentro de `reply_to.story` (cuando la historia tiene un sticker de enlace).
- Como la persona escribió primero, la ventana de 24 horas queda abierta. Se puede contestar con texto, botones o tarjeta.
- Un detalle documentado: en historias solo se puede responder con la API a lo que la persona envió. No hay forma de empezar una conversación sin esa acción.

### 4. Instagram: mención en una historia (story mention)

- Cuando alguien menciona la cuenta en su historia, Meta entrega un mensaje con un adjunto de tipo `story_mention` (según los ejemplos oficiales de webhooks).
- El campo `mentions` NO cubre historias: la documentación dice que las menciones en historias no están soportadas por ese campo.
- La imagen o video de la historia vence a las 24 horas. Si se quiere guardar, hay que bajarla de inmediato.
- Si se puede contestar con una tarjeta o un texto: no confirmado al detalle (ver (e)). ManyChat lo ofrece como "Story mention", pero no se leyó su documentación.

### 5. Reacciones a mensajes

- Llegan por el webhook de reacciones. El nombre del campo difiere entre páginas de Meta: `message_reactions` en la referencia general y `messaging_reactions` en la guía de Instagram Login. Hay que comprobar el nombre al suscribirse.
- El evento trae el identificador del mensaje, si fue "react" o "unreact" y el emoji.
- Valor para el negocio: bajo. Sirve para métricas y para no responder un "👍" como si fuera una pregunta.

### 6. La "cajita con enlace": formatos de mensaje de Instagram

| Formato | Qué es | Límites documentados | Fuera de las 24 horas |
|---|---|---|---|
| **Plantilla genérica** (tarjeta) | Imagen, título, subtítulo y botones. Con varios elementos es un carrusel | Hasta 10 elementos y 3 botones por elemento. Solo botones `web_url` y `postback`. No disponible en escritorio | No. Solo dentro de 24 horas. El mensaje privado de comentario es la excepción: abre la ventana |
| **Plantilla de botones** | Texto con 1 a 3 botones | Texto hasta 640 caracteres. Botones `web_url` y `postback` | Igual |
| **Respuestas rápidas** | Botones de una sola vez bajo el mensaje | Hasta 13. Hasta 20 caracteres por título. Solo texto. No disponible en escritorio | Igual |
| **Ice breakers** | Preguntas de arranque que ve quien abre un chat nuevo | Hasta 4 preguntas por idioma. Se fijan en `/{IG_ID}/messenger_profile`. No disponible en escritorio | No aplica (son previos al chat) |
| **Menú persistente** | Menú fijo en el chat | Tipos `web_url` y `postback`. Se recomiendan hasta 5 ítems. No se actualiza en vivo | No aplica |

Notas:
- Para estos formatos hay que estar suscrito a `messages` y `messaging_postbacks`.
- Los botones de tipo `web_url` abren el enlace del cliente. MensajerIA ya rodea cada enlace con un redirector propio para contar clics.
- Si una plantilla se rechaza, conviene caer a un mensaje de texto con el enlace. MensajerIA ya lo hace con la plantilla de botones.

### 7. Facebook (páginas)

- Comentario del feed llega por el webhook `feed`.
- Respuesta pública: `POST /{comment_id}/comments`. Mensaje privado: `POST /{page_id}/messages` con `recipient.comment_id`.
- Mismas reglas: un mensaje privado por comentario, 7 días, y 24 horas tras la respuesta de la persona.
- Permiso: `pages_messaging` con token de página (leer y responder comentarios usa `pages_read_engagement` y `pages_manage_engagement`).
- Plantillas de Messenger: genérica, de botones, respuestas rápidas, menú persistente y botón "Comenzar". Messenger admite más tipos de botón que Instagram (por ejemplo, llamar por teléfono, según la documentación de Messenger; no se contrastó contra la de Instagram).
- Diferencia clave: en Facebook no se puede consultar si la persona sigue la página. MensajerIA ya lo refleja (la opción "exigir seguir" es solo de Instagram).

### 8. TikTok

- Comentarios: la API de negocio permite listar y responder comentarios en público y ocultarlos.
- Mensajes: la API de mensajería de negocio es por invitación (beta) y exige que la persona escriba primero.
- Mensaje privado a quien comenta: **no existe por API**. Varios proveedores lo dicen así. Uno de ellos, Chatfuel, lo anuncia en su página de ventas pero su propia documentación dice que TikTok no lo permite.
- Lo que sí existe en TikTok: respuestas automáticas por palabra clave a mensajes entrantes dentro de la propia app de TikTok Business (según la ayuda de TikTok; disponible según la región de la cuenta).
- Receta posible: responder en público "escríbenos al privado con la palabra X" y reaccionar a la palabra cuando llegue el mensaje.

### 9. Reglas de la plataforma que hay que respetar

| Regla | Qué dice Meta | Qué implica |
|---|---|---|
| Consentimiento | No contactar a nadie sin consentimiento legalmente suficiente. El método de aceptación es responsabilidad del cliente | Comentar para recibir algo cuenta como pedido. Aun así, no escribir de más |
| Respuesta del bot | Un bot automatizado debe responder a cualquier entrada de la persona y hacerlo en 30 segundos (la cifra de 30 segundos viene de un resumen; confirmar en la página de política) | El bot nunca debe quedar mudo ante un texto libre. Hay que pasar a un asesor |
| Aviso de automatización | Cuando la ley lo exige, avisar que es un servicio automatizado: al inicio, tras un silencio largo y al volver de un humano a la automatización. Meta recomienda avisar siempre | Frase corta fija en el primer mensaje |
| Etiqueta `human_agent` | Permite responder hasta 7 días después, solo a una persona real. Prohibida para mensajes automáticos. Requiere solicitar el permiso y que se apruebe | No usarla en automatizaciones. Hoy el código no la usa |
| Spam | Textos repetidos y volumen alto llevan a bloqueos | Rotar respuestas públicas (ya existe). Tope por corrida (ya existe) |
| Frecuencia | 2 llamadas por segundo por cuenta profesional de Instagram (según resumen); el límite de perfil de mensajería es 10 llamadas cada 10 minutos por página | Cola con ritmo. Ya hay un tope de 30 acciones por corrida del reconciliador |
| App | Para atender cuentas de terceros: Acceso Avanzado, revisión de app y verificación de empresa | Es el paso lento. Conviene pedirlo antes de construir cada lote |

### 10. Cómo lo presentan ManyChat y HighLevel al usuario

**ManyChat (comentario a mensaje, en pocos pasos):**
1. Conectar la cuenta de Instagram.
2. Elegir la plantilla "Auto-DM links from comments" (o, en la app móvil: Automatización, Nueva, "Comentarios de publicación o reel").
3. Elegir la publicación (o "cualquiera").
4. Escribir la palabra clave que dispara (por ejemplo, "CHECKLIST"). Se puede bloquear palabras que disparen sin querer.
5. Escribir el comentario público (varias variantes; elige una al azar para parecer natural).
6. Escribir el mensaje y poner el botón de enlace. Muestra el orden de envío: mensaje de apertura, correo, pedir seguir.
7. Tocar "Go Live" (activar).
Ideas de presentación: una plantilla lista, lenguaje de "cuando alguien comenta... entonces envía...", y un solo botón final para activar.

**HighLevel:**
- Disparador "Comentario en una publicación de Instagram" con filtros "contiene la frase" o "coincide exacto" y opción de solo comentarios de primer nivel.
- Acción "Responder en comentarios" (hasta 10 textos al azar) y acción "Instagram Interactive Messenger" para el mensaje privado, que es la que sirve cuando viene de un comentario.
- Hay una "receta" lista: "Comment Instagram Automation" (comenta y recibe el archivo).
- Debilidad: se arma dentro del constructor de flujos, con varias piezas. Es más pesado que ManyChat para esta tarea concreta. No se confirmó un disparador de respuesta a historia en HighLevel.

Lección de interfaz: ManyChat resuelve esta tarea con una plantilla y 6 o 7 campos. MensajerIA ya tiene el formulario de regla con un tour guiado; falta la plantilla que lo prellene.

---

## (c) Lo que ya tenemos y lo que falta

Leído en `whatsapp/funciones_comentarios.py`, `whatsapp/view_reglas_comentarios.py`, `whatsapp/reglas_comentarios_base.py`, `whatsapp/models.py` (`ReglaComentario`, `ComentarioSocial`, `EnlaceRastreado`), `meta/instagram.py`, `whatsapp/meta_social_webhook_view.py` y `.ai/docs/instagram_comentarios.md`.

| # | Punto | Estado | Evidencia y detalle |
|---|---|---|---|
| 1 | Comentario a respuesta pública | **Ya existe** | `responder_comentario`; respuestas rotativas (`respuestas_publicas_extra`) |
| 2 | Comentario a mensaje privado (private reply) | **Ya existe** | `enviar_dm_desde_comentario`; una por comentario; reconciliador cada 10 min para comentarios sin webhook |
| 3 | Reglas por palabra clave, publicación y IA | **Ya existe** | `ReglaComentario` (keywords, `media_id`, `intencion`); orden y 9 reglas base |
| 4 | Mensaje con botones de enlace | **Ya existe** | Plantilla de botones (hasta 3, texto hasta 640). Hasta 2 enlaces por regla con conteo de clics (`EnlaceRastreado`) |
| 5 | Mensaje de apertura con botón, exigir seguir, seguimiento | **Ya existe** | `mensaje_apertura`, `exigir_seguir`, `mensaje_seguimiento`; `procesar_postback_regla` |
| 6 | **Tarjeta con imagen (plantilla genérica)** | **Falta** | Solo existe `template_type: 'button'`. No hay imagen, título ni subtítulo |
| 7 | Palabra clave por mensaje directo | **Ya existe** | `disparar_por_dm` + `procesar_reglas_dm` (una vez cada 24 h por contacto y regla) |
| 8 | Respuesta a historia | **Existe a medias** | La respuesta llega como un mensaje de texto y puede disparar una regla con `disparar_por_dm`. No se lee `reply_to.story`: no se sabe de qué historia viene ni se puede limitar una regla a una historia |
| 9 | Mención en historia | **Falta** | El adjunto `story_mention` se guarda como archivo en la conversación. No dispara reglas ni respuesta. El campo `mentions` de Instagram no la cubre |
| 10 | Historias propias guardadas | **Ya existe** | `HistoriaSocial` + cron cada hora (útil para elegir historia en una regla) |
| 11 | Comentarios en vivo (`live_comments`) | **Falta** | No hay código ni suscripción |
| 12 | Reacciones a mensajes | **Falta** | Los eventos de reacción se descartan de forma explícita (`meta_social_webhook_view.py`) |
| 13 | Ice breakers, menú persistente | **Falta** | No hay llamadas a `messenger_profile` |
| 14 | Respuestas rápidas de Meta (botones bajo el mensaje) | **Falta** | Existen las respuestas rápidas internas del asesor, que son otra cosa |
| 15 | Conexión "Instagram API with Instagram Login" | **Falta** | `ConfigInstagram` guarda `page_id` y token de página; todas las llamadas van a `graph.facebook.com/{page_id}/messages` |
| 16 | Facebook: respuesta privada y plantillas | **Existe a medias** | Respuesta pública y privada igual que Instagram; plantilla de botones sí; genérica no |
| 17 | TikTok: automatización | **Existe a medias** | Lista y responde comentarios en público (ya hay `ComentarioSocial` con canal `tiktok`). Mensaje privado desde comentario: no existe en la API |
| 18 | Etiqueta `human_agent` | **No se usa (correcto)** | Solo `messaging_type: RESPONSE`. Debe seguir sin usarse en automatizaciones |
| 19 | Aviso "asistente automático" | **No confirmado** | No se vio un texto fijo en las reglas base; revisar |
| 20 | Versión de Graph | **Atención** | El valor por defecto es `v22.0` (`meta/urls.py`, `settings.py`, `META_API_VERSION`). La vigente es v26.0. Según el registro de Meta, v21 vence el 21 de enero de 2027; la fecha de v22 no se confirmó. Revisar la versión puesta en las credenciales del servidor |
| 21 | Plantilla lista "comenta la palabra" | **Existe a medias** | Hay reglas base de intención (precio, agendar...), pero no la plantilla de captación con enlace en 3 pasos |
| 22 | Lenguaje de las reglas base | **A revisar** | Algunos textos usan voseo ("Contame qué te interesa"). Para LATAM conviene tuteo neutro |

---

## (d) Propuesta en lotes pequeños

Orden pensado para que cada lote sea útil por sí solo y no deje nada a medias. Cada lote se prueba en una cuenta de pruebas antes de activarse.

### Lote 1. Tarjeta con imagen y botón de enlace en la regla de comentarios

**Qué hace:** en la regla, además del texto, se puede elegir una imagen, un título, un subtítulo y el botón de enlace. La persona recibe la "cajita".
**Cómo:**
- Mensaje privado desde el comentario: si Meta acepta la plantilla genérica como respuesta privada, se manda directo. Si no, se manda el mensaje de apertura con botón y, al tocarlo, llega la tarjeta (la ventana de 24 horas ya está abierta). El código ya tiene ese segundo camino.
- Botón de enlace: se reutiliza `EnlaceRastreado`, así sigue el conteo de clics.
- Si Meta rechaza la tarjeta, cae a botones y luego a texto con el enlace (cadena que ya existe).
**Permisos de Meta:** los mismos que hoy (`instagram_manage_comments`, `pages_messaging`, `instagram_manage_messages`). No se piden permisos nuevos.
**Tabla nueva:** no. Basta agregar columnas a `ReglaComentario` (imagen, título de tarjeta, subtítulo). Necesita una migración (la hace el desarrollador, no se ejecuta aquí). La imagen debe ser una dirección pública con https. Hay que validar tipo y tamaño del archivo.
**Riesgos:**
- No está confirmado que la plantilla genérica sirva en una respuesta privada (ver (e)). Por eso se propone el camino con botón de apertura como respaldo.
- No funciona en escritorio de Instagram (documentado).
- Imágenes lentas o rotas hacen que Meta rechace el mensaje.
**Esfuerzo orientativo:** pequeño. Ya existen el envío de plantillas, el postback y el rastreo de clics.

### Lote 2. Respuesta a historias y menciones

**Qué hace:** una regla puede dispararse cuando alguien responde una historia (con palabra clave o con cualquier texto) o menciona la cuenta en su historia. Responde con texto, botones o tarjeta (usa el lote 1).
**Cómo:**
- Leer `reply_to.story` del mensaje y guardar el identificador de la historia. Así la regla puede limitarse a "esta historia", usando las historias que ya captura `HistoriaSocial`.
- Reconocer el adjunto `story_mention` y tratarlo como disparador. Guardar la imagen de inmediato, porque vence en 24 horas.
- Una vez cada 24 horas por persona y regla (ya existe ese freno con Redis).
- Sin respuesta a una persona que no escribió ni mencionó: Meta no lo permite.
**Permisos de Meta:** `instagram_manage_messages` (mensajes). El webhook `messages` ya está suscrito. Para la mención conviene confirmar en la prueba que el evento llegue con la suscripción actual (ver (e)).
**Tabla nueva:** no. Columnas en `ReglaComentario`: tipo de disparador (comentario, respuesta a historia, mención en historia) y, opcional, identificador de historia. Una migración. Hoy `ReglaComentario` solo habla de comentarios y `ComentarioSocial` es único por `comment_id`: para historias hace falta decidir si se registra cada disparo en `ComentarioSocial` o en un registro nuevo. Recomendación: **sí tabla nueva pequeña de "disparos"** si se quiere medir por historia; si no, basta con los contadores `usos` de la regla.
**Riesgos:**
- Una regla de "todo texto" sobre historias puede responder cosas que no son pedidos (un "jajaja"). Por defecto exigir palabra clave y dejar "cualquier respuesta" como opción avanzada, con aviso.
- Meta dice que el bot debe contestar a cualquier entrada libre. Si el cliente escribe algo que no coincide, debe pasar al asesor o a la IA, no quedar mudo.
- Las historias de la persona vencen a las 24 horas: no se puede reprocesar tarde.

### Lote 3. Plantillas listas tipo "comenta LA PALABRA y te envío el enlace"

**Qué hace:** un asistente en 3 pasos sin jerga, con el estilo de ManyChat:
1. "¿En qué publicación?" (se elige de la cuadrícula de publicaciones, que ya existe) o "en todas".
2. "¿Qué palabra deben escribir?" (se sugiere una) y "¿qué les respondemos en público?" (3 variantes ya rellenas).
3. "¿Qué les enviamos?" (texto, imagen opcional, botón con el enlace).
Un botón final "Activar". Debajo, un resumen: "Cuando alguien comente CHECKLIST en esta publicación, responderemos en público y enviaremos este mensaje".
**Plantillas de arranque (todas en español neutro, con tuteo):** enviar enlace, entregar archivo o guía, agendar cita, enviar lista de precios, invitar a seguir antes de entregar, sorteo (palabra y enlace de bases).
**Permisos de Meta:** ninguno nuevo.
**Tabla nueva:** no. Son datos prellenados que crean una `ReglaComentario`. Puede usar un catálogo en código, como `reglas_comentarios_base.py`.
**Riesgos:**
- Palabras clave demasiado comunes ("quiero", "info") que disparan sin querer: validar y avisar.
- Que el cliente use la plantilla para prometer premios o enlaces dudosos: incluir aviso de uso responsable y revisar los enlaces.
- Meta puede pedir revisión de la app si cambia el caso de uso; documentar la demostración para el video de revisión.
**Esfuerzo orientativo:** pequeño si el lote 1 ya está; la parte de diseño es la que más pesa.

### Lote 4 (opcional). Comentarios en vivo

**Qué hace:** regla sobre comentarios durante un Live: responde una sola vez al primer comentario de cada espectador.
**Permisos:** `live_comments` (Instagram Login: `instagram_business_basic` + `instagram_business_manage_comments`). Acceso Avanzado.
**Tabla nueva:** no.
**Riesgos:** solo se puede mandar el mensaje privado mientras dura la transmisión; mucho volumen en poco tiempo (límites de frecuencia); necesita campo suscrito en la app de Meta.

### Lote 5 (opcional). Menú de bienvenida

**Qué hace:** "ice breakers" (hasta 4 preguntas de arranque por idioma), menú persistente (web_url y postback) y respuestas rápidas de Meta. Se configura en una pantalla y se publica con `messenger_profile`.
**Permisos:** `instagram_manage_messages`.
**Tabla nueva:** sí conviene una pequeña (configuración por cuenta), o guardar un JSON en la configuración de la cuenta.
**Riesgos:** los cambios no se ven en vivo en chats ya abiertos; no aparece en escritorio; el límite de llamadas al perfil es bajo (10 cada 10 minutos por página, según Meta).

### Lo que NO se propone ahora
- **Instagram Login como segunda forma de conectar.** Es útil (no pide página de Facebook), pero es un proyecto aparte: otra autorización, otros permisos y otro servidor de mensajes. Se anota como idea futura.
- **Mensaje privado desde TikTok:** no existe.
- **Flujos largos de chatbot en Instagram.** Va en línea con lo que dijo el dueño: en las redes, contenido y reglas; los flujos largos para WhatsApp.

### Resumen de permisos por lote

| Lote | Permisos de Meta | Tabla nueva | Migración |
|---|---|---|---|
| 1 Tarjeta | Los actuales | No | Sí (columnas) |
| 2 Historias y menciones | `instagram_manage_messages` (ya pedido) | Opcional (disparos) | Sí |
| 3 Plantillas | Ninguno | No | No |
| 4 En vivo | `live_comments` + comentarios | No | No |
| 5 Menú | `instagram_manage_messages` | Opcional | Opcional |

---

## (e) Lo no confirmado

- **No se hizo ninguna prueba con una cuenta real de Meta.** Todo sale de documentación y de lectura del código.
- **Plantilla genérica como respuesta privada a un comentario.** La documentación oficial de respuestas privadas habla de enviar un mensaje con el texto. No se encontró una frase que confirme o prohíba la plantilla genérica. El código actual ya manda la plantilla de botones como respuesta privada y cae a texto si Meta la rechaza, lo que sugiere que se aceptó o se probó. Falta probar la genérica.
- **Responder a una mención en historia.** Se confirmó que llega como adjunto `story_mention`. No se confirmó qué tipos de mensaje se pueden mandar de vuelta ni si abre la ventana de 24 horas.
- **Suscripción de la mención.** No se confirmó si el campo de suscripción actual (`messages`) basta para recibir el adjunto `story_mention`.
- **Nombre exacto del webhook de reacciones** (`message_reactions` o `messaging_reactions`): las páginas de Meta no coinciden.
- **Límite de 30 segundos de respuesta del bot:** viene de un resumen de la política. Leerlo en la página completa.
- **Límite de 2 llamadas por segundo por cuenta de Instagram:** viene de un resumen; confirmar en la guía de límites.
- **Vencimiento de v22.0:** no se halló la fecha. Solo se vio que v21 vence el 21 de enero de 2027 y v25 el 29 de julio de 2028.
- **Botones tipo teléfono en Instagram:** las páginas de Meta se contradicen para las respuestas rápidas con teléfono y correo. No se propone usarlos.
- **Botones de tarjeta en escritorio:** Meta dice que varias funciones no están disponibles en escritorio. Cuáles exactamente: no confirmado.
- **TikTok:** no se leyó la documentación del portal de desarrolladores de TikTok (la búsqueda no la devolvió). La afirmación "no hay mensaje privado desde un comentario" viene de proveedores y de la ayuda de TikTok. Un proveedor (Chatfuel) se contradice. Tratarlo como "no existe hasta que TikTok diga lo contrario".
- **Story reply en HighLevel y ManyChat:** no se leyó su documentación. ManyChat ofrece historias, pero el detalle no se confirmó.
- **Pasos y tiempos de ManyChat y HighLevel:** de blogs y de la ayuda de cada uno, sin probarlos.
- **Aviso de automatización en las reglas base de MensajerIA:** no se verificó el texto de todas las reglas.
- **Qué versión de Graph usa el servidor real:** el código dice `v22.0` por defecto; el valor real está en las credenciales (que no se leen).

---

## (f) Fuentes (consultadas el 2026-11-27)

**Meta, documentación oficial**
- [Respuestas privadas, Instagram (plataforma)](https://developers.facebook.com/documentation/instagram-platform/private-replies)
- [Respuestas privadas, Instagram Messaging](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/features/private-replies)
- [Respuestas privadas, Messenger](https://developers.facebook.com/documentation/business-messaging/messenger-platform/discovery/private-replies)
- [Webhooks de Instagram](https://developers.facebook.com/documentation/instagram-platform/webhooks)
- [Ejemplos de notificaciones de webhook de Instagram](https://developers.facebook.com/documentation/instagram-platform/webhooks/examples)
- [Referencia de webhooks de Instagram](https://developers.facebook.com/docs/graph-api/webhooks/reference/instagram)
- [Menciones, Instagram Login](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/mentions/)
- [Moderación de comentarios](https://developers.facebook.com/documentation/instagram-platform/comment-moderation.md)
- [Plantilla genérica, Instagram Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/messaging-api/generic-template.md)
- [Plantilla de botones, Instagram Messaging](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/button-template)
- [Respuestas rápidas, Instagram Messaging](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/features/quick-replies)
- [Menú persistente, Instagram Messaging](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/features/persistent-menu)
- [Ice breakers, Instagram Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/messaging-api/ice-breakers.md)
- [Enviar mensajes, Instagram Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/messaging-api)
- [Política de Messenger e Instagram Messaging](https://developers.facebook.com/documentation/business-messaging/messenger-platform/policy/)
- [Escalamiento a agente humano](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/features/human-agent-escalation)
- [Cambios en Instagram Messaging](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/changelog)
- [Cambios de la plataforma de Instagram](https://developers.facebook.com/documentation/instagram-platform/changelog/)
- [Revisión de la app de Instagram](https://developers.facebook.com/documentation/instagram-platform/app-review)
- [Instagram Messaging, primeros pasos](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/get-started)
- [Comentarios y menciones, API de páginas](https://developers.facebook.com/documentation/pages-api/comments-mentions.md)
- [Versiones de Graph API](https://developers.facebook.com/docs/graph-api/changelog/versions/)
- [Graph API v26.0](https://developers.facebook.com/docs/graph-api/changelog/version26.0)
- [Anuncio de Graph API v26.0](https://developers.facebook.com/blog/post/2026/07/29/introducing-graph-api-v26-and-marketing-api-v26/)

**ManyChat**
- [Guía rápida: comentario a mensaje en Instagram](https://manychat.com/blog/instagram-quick-automation-comment-to-dm-guide/)
- [Automatizar comentarios con ManyChat](https://manychat.com/blog/how-to-automate-your-comments-with-manychat/)
- [Guía completa de automatización de comentarios](https://manychat.com/blog/the-ultimate-guide-for-instagram-comment-automation/)
- [Automatización de mensajes en Instagram Live](https://manychat.com/blog/dm-automation-instagram-lives/)

**HighLevel**
- [Disparador: comentario en una publicación de Instagram](https://help.gohighlevel.com/support/solutions/articles/155000004646-workflow-trigger-instagram-comment-s-on-a-post)
- [Acción: Instagram Interactive Messenger](https://help.gohighlevel.com/support/solutions/articles/155000004662-workflow-action-instagram-interactive-messenger)
- [Acción: responder en comentarios](https://help.gohighlevel.com/support/solutions/articles/155000003302-workflow-action-reply-in-comments)
- [Receta: automatización de comentarios de Instagram](https://help.gohighlevel.com/support/solutions/articles/155000004658-workflow-recipes-instagram-comment-automation)
- [Guía de automatización de comentarios de Facebook e Instagram](https://help.gohighlevel.com/support/solutions/articles/155000002055-guide-to-facebook-instagram-comment-automation-ai)

**TikTok (proveedores y ayuda; no oficial de desarrolladores)**
- [Ayuda de TikTok: API para empresas](https://ads.tiktok.com/help/article/marketing-api)
- [Ayuda de TikTok: mensajes automáticos](https://ads.tiktok.com/resources/help/article/navigate-auto-message-business-accounts?redirected=2)
- [Chatfuel: ¿se puede mandar un mensaje tras un comentario de TikTok?](https://chatfuel.com/docs/tiktok/can-i-send-dm-after-tiktok-comment)
- [respond.io: solicitud de función para responder por mensaje a comentarios de TikTok](https://roadmap.respond.io/feature-request/p/tiktok-auto-reply-to-dms-from-public-post-comments)

**Código leído (solo lectura)**
- `whatsapp/funciones_comentarios.py`, `whatsapp/view_reglas_comentarios.py`, `whatsapp/reglas_comentarios_base.py`, `whatsapp/models.py` (`ReglaComentario`, `ComentarioSocial`, `EnlaceRastreado`, `ConfigInstagram`), `meta/instagram.py`, `meta/urls.py`, `whatsapp/meta_social_webhook_view.py`
- `.ai/docs/instagram_comentarios.md`, `.ai/docs/tiktok_integracion.md`
