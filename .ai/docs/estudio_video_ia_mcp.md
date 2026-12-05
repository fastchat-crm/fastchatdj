# Video con IA para MensajerIA: APIs, voz, avatar, montaje y MCP

> Fecha: 2026-11-27. Español neutro. Estudio sin código. Amplía, sin repetir, `estudio_enfoque_automatizacion_ia.md` §2 (Higgsfield), `publicacion_redes.md` §5 (niveles 1, 2 y 3 de video), `repos_video_contenido.md` §2 (renderizador propio) y `evaluacion_tiempo_real_y_tareas.md` (proceso Huey).
> Convenciones: precios en USD leídos el 27-nov-2026 (los de Higgsfield, el 26-nov); cambian casi cada mes. "Cálculo propio" es una operación sobre esas tarifas; "por confirmar" (PC) es lo que no se verificó en una fuente oficial. Ninguna consulta llevó datos del proyecto, del dueño ni del servidor; no se ejecutó ni clonó nada de terceros. No es asesoría legal.
> Supuesto de costo: video vertical 9:16 de 30 s, con unas 80 palabras de locución (≈500 caracteres) y 4 escenas, sin reintentos (presupuestar ×2 en lo generativo).

## 1. Respuesta corta

1. Sí se puede armar el video completo por API desde nuestra cola: guion, voz, clips o avatar, subtítulos, música y montaje. Cuesta de 0,8 a 3,9 USD por video de 30 s sin reintentos, según cuántos segundos sean clips generados: la voz y la música cuestan centavos y casi todo el gasto se va en los clips o el avatar.
2. Dos novedades cambian el mapa: OpenAI cerró la API de Sora el 24-sep-2026 y Google apagó Veo 3.1 (también Lite y Fast) en la Gemini API el 22-oct-2026. Su sucesor, **Gemini Omni 1.2 Flash**, cuesta unos 0,07 USD/s a 720p, hace 9:16 de 3 a 15 s (extensible a 30 s), está disponible en Ecuador y usa la misma cuenta de Gemini que el sistema ya tiene. Su audio solo está evaluado en inglés, así que la locución va aparte.
3. Voz: ElevenLabs para calidad (0,02 a 0,04 USD por 30 s) y Azure para acento nativo, con voces es-EC, es-CO y es-MX (0,0075 USD por 30 s). OpenAI retira sus modelos TTS el 6-ene-2027 y Piper queda solo para pruebas internas por las licencias de sus voces.
4. Música: ElevenLabs Music (0,075 USD por 30 s) admite uso comercial en redes y anuncios generados dentro de nuestro producto. Suno y Udio no tienen API pública confirmada.
5. Avatar: HeyGen Avatar IV con voz de ElevenLabs (1,5 a 2 USD por 30 s) es la mejor opción, pero sus términos prohíben la marca blanca y "autorizar a terceros": no se ofrece a clientes sin un acuerdo escrito.
6. Montaje: ffmpeg propio con subtítulos de faster-whisper (sin costo por video) como base. Si se prefiere un motor externo, Shotstack cuesta de 2,5 a 10 centavos por 30 s.
7. MCP: ningún servidor MCP de proveedor sirve como motor de producción para varias empresas. Usan OAuth por persona, gastan créditos de un plan y cambian sin aviso (ElevenLabs y Runway archivaron el suyo y Remotion cerró el suyo). En producción va la API directa desde Huey; el MCP sirve como herramienta del equipo y, más adelante, MensajerIA puede tener un MCP propio.
8. Etiquetado: ya se puede declarar IA por API en TikTok (`is_aigc`, solo en publicación directa), Instagram (`is_ai_generated`, desde el 22-jun-2026) y YouTube (`containsSyntheticMedia`). Facebook Páginas no tiene un campo confirmado.
9. Lo legal pesa más que lo técnico: Kling, fal, Replicate, HeyGen, Hedra y ElevenLabs (sin términos OEM) prohíben revender o sublicenciar su servicio. Generar dentro de nuestra app con valor propio suele estar permitido, pero hay que pedir confirmación escrita a cada proveedor elegido, Google incluido.
10. Orden recomendado: (1) video por plantilla con voz, subtítulos y música (casi sin costo); (2) clips generativos con borrador a 360p y aprobación; (3) avatar solo después del acuerdo con HeyGen.

## 2. Tablas comparativas

### 2.1 Video generativo (clips)

| Proveedor y modelo vigente | 9:16 · duración · audio | USD por s → 30 s | Términos para un SaaS y marca | Ecuador · integración · MCP | Fuente |
|---|---|---|---|---|---|
| **Google Gemini Omni 1.2 Flash** (Gemini API, nivel de pago) | Sí · 3–15 s, extensión hasta 30 s · audio nativo; habla evaluada solo en inglés (español sin evaluar) | 12 USD por millón de tokens de video: 360p 0,023 · 720p ~0,07 · 1080p 0,104 · 4K 0,209 (1080p y 4K por escalado) → 0,69 / 2,10 / 3,12 / 6,27 | No reclama la propiedad; mayores de 18; prohíbe entrenar modelos competidores; revender acceso directo PC. SynthID en todos los videos | Disponible · baja (cuentas Gemini existentes, SDK `google-genai`) · solo el "genmedia" experimental de Google | aistudio.google.com/docs/omni, /docs/pricing, /docs/terms, /docs/available-regions |
| Google Veo 3.x | Apagado en la Gemini API el 22-oct-2026; las versiones estables solo siguen en la plataforma empresarial de Google (precio PC) | — | — | — | aistudio.google.com/docs/video |
| OpenAI Sora | API cerrada el 24-sep-2026 | — | — | Descartado | help.openai.com/en/articles/20001152 |
| Runway API | Sí · 2–10 s (propios) · audio PC | 1 crédito = 0,01. Gen-4 Turbo 0,05 → 1,50; Gen-4.5 0,12 → 3,60; también revende Veo 3.1 (0,40 con audio), Kling, Wan, Seedance (0,30) y Omni (0,07) | Términos para SaaS PC (página 404) | PC · media; cola THROTTLED, topes diarios (429), URLs vencen en 24–48 h · MCP oficial archivado | docs.dev.runwayml.com/guides/pricing |
| Kling directo | Sí · 3.0: 3–15 s; 4.0: 3–30 s · audio nativo, español PC | 3.0 con audio 0,126 a 720p (sin audio 0,084) → 3,78; 4.0: 0,157 → 4,71; 4.0 Flash 0,094 | Uso comercial; el resultado pertenece a quien tenga los derechos de la entrada; prohíbe vender o sublicenciar la API; hay que nombrar a Kling en la política de privacidad; licencia por territorio (PC) | PC · media (callbacks documentados) · solo MCP de la comunidad | kling.ai/document-api/pricing/base/video.md, …/protocols/paid-service.md |
| Luma Ray 3.2 | Sí · 5–10 s · audio PC | 100 créditos por 5 s a 720p; el crédito no tiene precio en USD publicado (PC) | Declara que no entrena con datos de la API (estudio previo) | PC · media · sin MCP oficial de generación | lumalabs.ai/api/pricing |
| MiniMax H3 | Sí a 768P (ficha de MiniMax-H3 en Alibaba Cloud; en la API de MiniMax, PC) · 4–15 s · audio por defecto | H3 768P 0,08 → 2,40; Lite 768P 0,04 → 1,20; Lite 480P 0,025 → 0,75 | Términos de su plataforma (30-mar-2026): el resultado es del cliente; uso "exclusivamente para sus propios productos o proyectos" (si cubre a un SaaS, PC); **exige marcar lo generado con identificadores y una marca visible** | PC · media (sondeo) · MCP oficial (stdio/SSE, una llave global) | platform.minimax.io/document/pricing, platform.minimax.io/protocol/terms-of-service, help.aliyun.com/en/model-studio/minimax-h3 |
| Alibaba Wan 3.0 (región Singapur) | Sí (opción 9:16 en fal) · hasta 30 s · audio por defecto (fal) | 480P 0,05 · 720P 0,10 → 3,00 · 1080P 0,20; fal cobra lo mismo | PC | PC · media; 300 solicitudes por minuto · — | alibabacloud.com/help/en/model-studio/wan3-0-video, fal.ai/wan-3 |
| Seedance 2.5 (ByteDance) | Sí (vía Runway e Higgsfield) | 0,30 en Runway → 9,00; 0,2647 en Higgsfield → 7,94 | Precio directo en BytePlus PC | PC | docs.dev.runwayml.com/guides/pricing |
| Pika | Pasarela a modelos de terceros | PC | PC | No aporta | dev.pika.art |
| fal.ai (agregador) | Según modelo; cola y webhooks | Veo 3.1 Fast 0,15; Kling v3 0,14; Kling 2.6 0,07; Wan 3.0 0,05 a 480p (0,10 a 720p); H3 Max 0,05. La tabla general suele dar la resolución más baja: revisar cada modelo (~10 % sobre el precio directo de Kling, PC) | Permite integrarlo en una solución propia; prohíbe exponer la API, revender y sublicenciar; no dice de quién es el resultado: zona gris | PC · baja · MCP oficial `mcp.fal.ai/mcp-relay` (OAuth) | fal.ai/pricing, fal.ai/terms |
| Replicate (agregador) | Según modelo | Según modelo | El resultado es del cliente, sujeto a la licencia de cada modelo; prohíbe ofrecer su servicio a terceros: zona gris para un SaaS (PC) | PC · baja · MCP oficial `mcp.replicate.com` | replicate.com/terms |
| Higgsfield (estudio previo) | Sí en varios modelos | Wan 3.0 0,075; Kling 3.0 Std 0,0714; Seedance 2.5 0,2647 (720p) | Permitido dentro de una app que "añada funcionalidad material"; pedir permiso escrito | Webhooks firmados · MCP solo con suscripción | `estudio_enfoque_automatizacion_ia.md` §2 |

Ninguna fuente compara la calidad entre modelos: hay que probarla con piezas propias en español (§4). Español latino: solo Google declara el idioma del audio (inglés evaluado); en los demás el habla en español está PC, y en todos la locución se hace con TTS (§2.3). Disponibilidad: solo la Gemini API publica a Ecuador en su lista de regiones; los demás venden con tarjeta en USD y no publican restricciones para Ecuador ni el resto de Latinoamérica (PC). Nadie publica tiempos de generación garantizados (D-ID declara de 1 a 5 min por video).

### 2.2 Avatar con voz y sincronía labial

| Opción | Formato | USD → 30 s vertical | Voz en español latino | Términos para un SaaS, consentimiento y marca | Integración y MCP | Fuente |
|---|---|---|---|---|---|---|
| **HeyGen Avatar IV** | 9:16, 720p/1080p, hasta 30 min por escena | Pago por uso sin suscripción (créditos vencen a los 12 meses): gemelo digital 0,0667/s → 2,00; avatar desde foto ~0,05/s → 1,50 (PC) | Acepta audio externo (`audio_url`), p. ej., de ElevenLabs; acentos propios PC | Prohíbe marca blanca, redistribución y "autorizar a terceros": acuerdo escrito o Enterprise. Gemelo: consentimiento por cámara (los otros niveles, solo Enterprise); avatar desde foto sin verificación, a cargo del integrador. Marcas invisibles en la UE desde el 2-dic-2026 | REST asíncrono con callback; 10 trabajos simultáneos (20 en Enterprise). MCP oficial remoto con OAuth que gasta créditos del plan | developers.heygen.com/docs/avatar-iv.md, /docs/usage-limits.md, /docs/avatar-consent.md, heygen.com/terms |
| Synthesia | 9:16 PC | Video API solo desde el plan Pro (89 USD/mes); ~0,75 por 30 s (inferido, PC) | Traducción con español de MX, AR, CO y US | No se halló cláusula de reventa: Enterprise | Webhooks. MCP oficial (inicio de sesión de cuenta) | synthesia.io/pricing, help.synthesia.io/en/articles/6341327 |
| Hedra Character-3 | 9:16, hasta 10 min, exige audio | 540p 0,025 · 720p 0,05 · 1080p 0,0625 por s → 0,75 / 1,50 / 1,88 + voz | Voz externa | Prohíbe distribuir o vender el servicio: acuerdo escrito | SDK Python; MCP oficial con OAuth | hedra.com/models/video/hedra/character-3, hedra.com/terms |
| Captions / Mirage Avatar X | PC | 0,15/s en bloques de 6 s → 4,50 | PC | PC | Sin MCP oficial | captions.ai/help/docs/api/pricing |
| Creatify Aurora (anuncios tipo UGC) | Hasta 59,7 s (v2) | Planes de API desde 99 USD/mes (500 créditos); 30 s ≈ 2,25–4,20 | Audio por URL | PC | Webhooks | docs.creatify.ai/billing.md |
| D-ID y Tavus | PC | ~0,30–0,50 por 30 s (terceros, PC) | D-ID usa voces de ElevenLabs y Microsoft | PC | MCP de D-ID (docs) y de Tavus | docs.d-id.com/llms.txt, tavus.io/pricing |
| Sincronía labial sobre video propio | Video del cliente + voz | Sync lipsync-2 0,05/s (pro 0,083) → 1,50 directo o en fal | La voz que se elija | Derechos comerciales PC | REST | sync.so/pricing, fal.ai/models/fal-ai/sync-lipsync/v2 |

Ninguna fuente confirma un acento ecuatoriano en los avatares: se logra con la voz externa (Azure es-EC o una voz de ElevenLabs).

### 2.3 Voz y música

| Servicio | Español latino | USD → 30 s (≈500 caracteres) | Términos y notas | Fuente |
|---|---|---|---|---|
| **ElevenLabs** (v4, v3, Multilingual v2, Flash v2.5) | Acentos oficiales: España y México; otros en la Voice Library (probar) | Flash 0,04 por 1.000 caracteres → 0,02; Multilingual v2 y v3 0,08 → 0,04 | Uso comercial en planes de pago; el audio es del cliente; licencia no sublicenciable; integrarlo en una solución cae en sus "OEM Terms" (PC). Clonación instantánea o profesional (con "voice captcha"); quien la pide garantiza los derechos de la voz. Doblaje v2 2,20 USD/min. MCP local archivado y reemplazado por uno alojado con OAuth (changelog del 22-ago-2026; uso personal) | elevenlabs.io/pricing/api, /docs/overview/models, /terms-of-use, github.com/elevenlabs/elevenlabs-mcp |
| **Azure AI Speech** | Voces neuronales es-EC (Andrea, Luis), es-CO, es-MX, es-AR, es-PE y es-US; HD solo es-MX y es-ES | Neural 15 USD por millón de caracteres → 0,0075; HD 22 → 0,011; 0,5 M caracteres gratis al mes | Voz personalizada solo con aprobación del caso de uso | learn.microsoft.com/…/speech-service/language-support, prices.azure.com/api/retail/prices |
| Google (Chirp 3 HD y Gemini TTS) | Chirp 3 HD solo es-ES y es-US; acento latino en Gemini TTS por instrucción (PC) | Chirp 3 HD 30 por millón (terceros) → 0,015; Gemini 3.8 Flash-Lite TTS → ~0,005 (sube en enero; versión preliminar) | — | docs.cloud.google.com/text-to-speech/docs/chirp3-hd, aistudio.google.com/docs/pricing |
| OpenAI TTS | Acento por instrucción | ~0,0075–0,015 | **Se retira el 6-ene-2027** y su reemplazo no usa el mismo endpoint: no construir sobre él | developers.openai.com/api/docs/deprecations |
| Local: Piper y faster-whisper (`voz/services.py`) | Voz por defecto `es_MX-ald-medium` | 0 | Motor GPL-3.0; esa voz tiene licencia dudosa para uso comercial (`publicacion_redes.md` §5). Piper solo para pruebas internas; faster-whisper (MIT) sí sirve para alinear subtítulos. Opción local a evaluar: Chatterbox Multilingual V3 (MIT, con un ajuste para español latino `es-mx-latam`; su marca de agua y su velocidad en CPU están PC). El español de Kokoro está PC | github.com/resemble-ai/chatterbox, huggingface.co/ResembleAI/Chatterbox-Multilingual-es-mx-latam |
| **ElevenLabs Music** (v2.5) | — | 0,15 USD/min → 0,075 | Uso comercial en redes y anuncios; generar dentro de nuestro producto no es reventa, pero dar a terceros acceso al modelo o a la API sí ("Model Resale", solo Enterprise); Scale y Business limitados a menos de 10 y 50 empleados | elevenlabs.io/music-terms |
| Stable Audio 2.5 / 3.0 · Soundraw · Mubert · Beatoven | — | 0,08 por pista · ~0,30 (100 canciones por 29,99 USD/mes) · plan de 49–199 USD/mes · PC | Stable Audio: licencia comercial por debajo de 1 M USD de ingresos (terceros); Soundraw menciona "Apps y SaaS" (texto de la licencia PC) | docs.stability.ai/pricing, soundraw.io/api |
| Suno · Udio | — | Sin API pública confirmada | Litigios y acuerdos con discográficas: no usar | — |

### 2.4 Montaje por plantillas

| Opción | USD → 30 s 9:16 | Subtítulos y voz integrados | Términos y MCP | Fuente |
|---|---|---|---|---|
| **ffmpeg propio + faster-whisper** | 0 (CPU; 1 o 2 renders a la vez) | Propios | Sin dependencia ni licencia de reventa; plantillas, zonas seguras y marca por empresa a cargo nuestro | `repos_video_contenido.md` §2 |
| Shotstack | 0,20 USD/min por uso → 0,10; con planes, de 0,025 a 0,078 | PC | Webhooks; programa de socios y editor de marca blanca (reventa PC). MCP oficial (OAuth o `x-api-key`) | shotstack.io/pricing, shotstack.io/docs/guide/agents/mcp-server/ |
| Creatomate | Desde 45 USD/mes; ≈0,16 por 30 s a 720p (1080x1920 PC) | Subtítulos automáticos; voz de ElevenLabs | Términos de reventa PC. MCP oficial con llave de proyecto u OAuth | creatomate.com/pricing |
| JSON2Video | 1 crédito por segundo: ≈0,10–0,17 según el plan | Subtítulos automáticos; voces de Azure y ElevenLabs | Reventa PC; MCP PC | json2video.com/pricing |
| Remotion | 0,01 USD por render, mínimo 100 USD/mes desde 4 personas | Propios | Cerró su MCP el 26-oct-2026 | remotion.dev/docs/license/pricing |
| Canva Connect API | Plan de Canva de cada cliente | Autofill con campos de video (GA 23-sep-2026) y exportación MP4 | Actúa con el OAuth de cada usuario: sirve si el cliente ya diseña en Canva ("conecta tu Canva"), no como motor por lotes. Su MCP (`mcp.canva.com/mcp`) prohíbe compartir caché entre usuarios y la automatización masiva | canva.dev/docs/connect/autofill-guide, canva.dev/docs/mcp/usage-policy |

## 3. Servidores MCP: cuáles existen y para qué sirven

| Servidor | ¿Oficial? · acceso | Sirve para |
|---|---|---|
| Google "genmedia" (Veo/Omni, Imagen, Chirp, Lyria) | Repositorio de Google Cloud marcado "not an officially supported Google product" · stdio o HTTP con credenciales de servicio | Referencia; en producción, la API |
| Runway | Repositorio oficial archivado; remoto con OAuth PC | Demos |
| fal.ai · Replicate | Oficiales y remotos (OAuth o llave) | Explorar modelos |
| MiniMax | Oficial (stdio/SSE, una llave global) | Se podría alojar, pero no aporta frente a REST |
| Kling · Luma · Pika · Captions | Solo de la comunidad | No usar |
| HeyGen · Hedra · Synthesia · D-ID · Tavus | Oficiales y remotos con la cuenta de la persona (gastan créditos del plan) | Demos y uso del equipo |
| ElevenLabs | Remoto con OAuth; el local se archivó | Probar voces y guiones en el equipo |
| Creatomate · Shotstack | Oficiales, con llave de proyecto u OAuth | Prototipar plantillas con un asistente |
| Canva | Oficial, con el OAuth de cada usuario | El asistente de cada persona con su cuenta |
| Higgsfield | Remoto con suscripción (estudio previo) | Demos de la landing |

Lectura: son servidores pensados para que una persona use su asistente con su cuenta. La especificación de MCP autoriza los servidores HTTP con OAuth 2.1 por usuario y los servidores stdio con credenciales de entorno (modelcontextprotocol.io/specification/2025-11-25/basic/authorization). Ninguno resuelve llaves por empresa, webhooks, idempotencia ni topes de gasto, y varios desaparecieron en 2026.

## 4. Tres combinaciones recomendadas (costo por video de 30 s, cálculo propio)

| Combinación | Piezas | Sin reintentos | Con un reintento | Para qué |
|---|---|---|---|---|
| **Económica** | 2 clips Omni de 5 s a 720p para el gancho y el cierre (0,70) y 20 s con fotos del cliente animadas con ffmpeg · voz Azure Neural es-EC (0,0075) · música ElevenLabs Music (0,075) · subtítulos con faster-whisper y montaje con ffmpeg (0) · guion con LLM (<0,01) | ≈0,8 | ≈1,5 | Promociones y tips en volumen. Piso sin clips (nivel 2): ≈0,09. Si los 30 s son clips, lo más barato es MiniMax H3-Lite 768P (1,20; ≈1,3 en total), pero exige una marca visible |
| **Calidad** | Borrador Omni a 360p (0,69) y final a 720p (2,10) o 1080p (3,12) · voz ElevenLabs Multilingual v2 (0,04) · ElevenLabs Music (0,075) · ffmpeg (0); Kling 3.0 como segundo proveedor (3,78 con audio) | ≈2,9 (720p) · ≈3,9 (1080p) | ≈5,0 · ≈7,0 | Producto, local o inmueble con buena imagen |
| **Con avatar** | HeyGen Avatar IV (gemelo 2,00; desde foto ~1,50) con voz ElevenLabs por `audio_url` (0,04) · 2 tomas de apoyo Omni de 5 s (0,70, opcional) · música (0,075) · ffmpeg | ≈1,6–2,8 | ≈3,1–4,8 | Vocero de la marca o testimonio declarado como IA. Alternativa: Hedra a 720p (≈1,6 en total) |

- Esto cambia dos decisiones previas: Higgsfield como proveedor por defecto (`estudio_enfoque_automatizacion_ia.md` §2) y "un solo proveedor" (`publicacion_redes.md` §5). Se propone uno por defecto y otro de respaldo detrás del mismo adaptador, ambos con sus términos leídos. Omni directo cuesta lo mismo por segundo que Higgsfield (0,07 frente a 0,0714–0,075) y usa la cuenta de Gemini existente. Sus términos no reclaman la propiedad del resultado, lo que actualiza el "sin confirmar" de `publicacion_redes.md` §5, aunque la reventa del acceso sigue PC. Conviene probar los dos proveedores con las mismas 10 piezas y elegir por calidad, tasa de rechazo y tiempo de entrega.
- En los tres casos la locución sale del TTS y no del audio del clip (Omni solo evalúa el inglés). Los clips se generan sin diálogo y con sonido ambiente.
- Precio al cliente: costo del proveedor ×2 más margen, en paquetes de segundos y con el costo visible antes de generar (estudio previo §2).

## 5. Arquitectura: API directa desde Huey; MCP solo donde aporta

La petición web solo crea la fila del trabajo y encola; todo lo largo corre en el proceso Huey sobre el Redis actual (`evaluacion_tiempo_real_y_tareas.md`, Fase 2).

- **Fila `TrabajoVideo`** con empresa, pieza del calendario, receta, `VideoSpec` aprobado, estado por paso, proveedor y modelo, id externo, costo estimado y real, intentos y huella del archivo aprobado. Es la fuente de verdad; Huey solo ejecuta.
- **Una tarea por paso, encadenadas**: guion → voz → subtítulos → clips o avatar → montaje → control de calidad → "en aprobación". Cada paso guarda su resultado, así que regenerar una escena no rehace el resto.
- **Ningún hilo espera**: "enviar" crea el trabajo en el proveedor y guarda su id; "consultar" se reprograma con retraso (`schedule(delay=…)`) hasta terminar o vencer. Si hay webhook, una vista verifica la firma y encola el paso siguiente; el sondeo queda de respaldo.
- **Idempotencia**: el id propio viaja como clave de idempotencia donde el proveedor la admite, y antes de reenviar se comprueba si ya existe un id externo.
- **Topes**: el costo se estima antes de enviar con la tabla de precios guardada como configuración con fecha y se reserva contra el tope mensual de la empresa. El costo real va al registro de consumo (`ConsumoTokenIA` con tipo "video" o un modelo hermano) y `AlertaConsumoIA` avisa al 80 %.
- **Concurrencia**: un candado por proveedor del tamaño de su cupo (p. ej., 10 en HeyGen) y una cola de video con prioridad menor que la mensajería. ffmpeg corre de 1 a 2 renders a la vez (hay 4 CPU libres medidas).
- **Archivos**: se descargan al terminar (Runway borra en 24–48 h) a `media/` con prefijo por empresa; nunca se entregan URLs del proveedor al cliente.
- **Adaptador por proveedor** con la misma interfaz (`estimar`, `enviar`, `consultar`, `descargar`), porque los modelos se retiran rápido: Sora, Veo 3.1 y los TTS de OpenAI en menos de un año.
- **Llaves**: las de la plataforma, que se revenden como unidades de consumo. Más adelante se puede ofrecer que una agencia use su propia llave, con su propio tope.

| Opción MCP | Veredicto |
|---|---|
| API REST directa desde la tarea Huey | **Producción.** Determinista, con webhooks, idempotencia, reintentos y costo controlado. |
| La tarea Huey como cliente MCP (SDK oficial de Python) | No. Un servidor stdio obliga a ejecutar código de terceros dentro del worker; los remotos autentican por persona, cambian sus herramientas sin versión y solo ofrecen sondeo. No aporta nada frente a REST. |
| Agente LLM con herramientas MCP (la API de Claude tiene un conector MCP en beta, solo para servidores remotos por URL) | Solo para un "asistente creativo" opcional o para el equipo: no decide gastos ni publica. |
| MensajerIA como servidor MCP ("crear borrador", "estado", "pedir aprobación") | Más adelante: es donde MCP suma al producto (estudio previo §6.4). |
| MCP de proveedores en el asistente del equipo (ElevenLabs, Canva, Shotstack, HeyGen) | Sí, para probar voces, prompts y plantillas y para demos, sin datos de clientes. |

## 6. Flujo propuesto dentro de Planificación

1. **Idea**: sale del calendario, del objetivo del mes o de "ideas desde tus conversaciones" (P1 del estudio previo). Se elige una receta: Producto en acción, Tip, Antes y después, Promoción o Vocero con avatar.
2. **Guion**: el LLM escribe el `VideoSpec` en JSON con gancho, escenas (texto en pantalla, locución, indicación visual, duración), llamada a la acción, música y redes de destino, a partir del perfil de marca. La persona lo edita y ve el costo estimado antes de seguir.
3. **Voz**: TTS con la voz de la marca, de catálogo y con licencia. Una voz clonada solo se usa con consentimiento firmado y la verificación del proveedor. Se escucha antes de seguir y cuesta centavos.
4. **Video**: plantilla (fotos del cliente), clips generativos o avatar. Primero se genera un borrador barato (Omni a 360p) y el final se renderiza solo al aprobar el borrador.
5. **Montaje**: subtítulos quemados alineados con el guion, música con licencia, logo y colores, zonas seguras de cada red, volumen normalizado y una salida por red; después, el control de calidad (duración, audio, peso).
6. **Aprobación del cliente**: enlace o WhatsApp con vista previa y botones "Aprobar" o "Pedir cambios" por escena. La aprobación queda atada a la huella del archivo y la IA nunca aprueba.
7. **Publicación por red con etiqueta de IA**: la marca "hecho con IA" viene marcada desde la planificación (U8 del estudio previo) y se traduce al campo de cada red (§7). Por defecto se etiqueta todo video con clips generados, avatar o voz sintética realista; desmarcarlo exige un motivo, que queda registrado.
8. **Seguimiento**: métricas y costo por pieza ("qué pieza vendió", S2 del estudio previo).

## 7. Etiquetado de IA por red (actualiza `metodologia_contenido.md` §2.2)

| Red | Por API | Fuente |
|---|---|---|
| TikTok | `post_info.is_aigc=true` en publicación directa → "Creator labeled as AI-generated". El envío a borradores no lo admite: la persona lo marca en la app. TikTok etiqueta solo si el archivo trae credenciales C2PA | developers.tiktok.com/doc/content-posting-api-reference-direct-post, …-upload-video, support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content |
| Instagram | `is_ai_generated=true` al crear el contenedor (changelog del 22-jun-2026); en carruseles, solo en el contenedor padre; funciona con los dos tipos de inicio de sesión y se puede leer en IG Media. El changelog solo detalla el carrusel: probar en Reels e historias | developers.facebook.com/documentation/instagram-platform/changelog.md |
| Facebook Páginas | Sin campo en el changelog de la v26.0; la v27.0 no se pudo leer (un medio habla de autodeclaración y un tercero de `video_labels`): PC. Mientras tanto, conservar C2PA y marcarlo a mano | developers.facebook.com/docs/graph-api/changelog/version26.0 |
| YouTube | `status.containsSyntheticMedia` | `estudio_youtube_automatizacion.md` §5 |
| Anuncios | Meta exige declarar IA en anuncios políticos o sociales y la detecta sola desde el 1-jun-2026; la obligación para anuncios comerciales y la regla de TikTok de jul-2026 están PC | transparency.meta.com/policies/ad-standards/SIEP-advertising/SIEP/ |

Procedencia: al recodificar con ffmpeg se pierde el manifiesto C2PA del proveedor (PC, probar). Por eso hay que volver a firmar el MP4 final con `c2pa-python`, de licencia MIT o Apache-2.0, que admite MP4 (github.com/contentauth/c2pa-python), y nunca quitar SynthID ni las marcas del proveedor.

## 8. Riesgos legales y de costo

**Legales**
- **Reventa y sublicencia**: casi todos la prohíben. Antes de lanzar hace falta confirmación escrita de que generar para nuestros clientes, dentro de nuestra app, está permitido (HeyGen, Hedra, ElevenLabs con OEM, Kling, fal, Higgsfield y Google). MiniMax, además, exige una marca visible en lo que genera.
- **Imagen y voz de personas**: en Ecuador la LOPDP (Registro Oficial 459, 26-may-2021) trata los datos biométricos como sensibles, así que un gemelo o una voz clonada exige consentimiento explícito, documentado y revocable (número de artículo PC). Nada de figuras públicas, menores ni voces de famosos.
- **Ley de IA en Ecuador**: el Pleno archivó el 15-sep-2026 el proyecto de ley de IA de 2024; otro proyecto, presentado el 1-sep-2026, sigue en comisión (asambleanacional.gob.ec/es/noticia/119354).
- **Unión Europea**: si las piezas llegan a público de la UE, el artículo 50 de su Ley de IA (deepfakes y contenido sintético) rige desde el 2-ago-2026. El reglamento ómnibus 2026/1744 solo dio plazo hasta el 2-dic-2026 al marcado legible por máquina de los sistemas que ya estaban en el mercado; de ahí la fecha de las marcas invisibles de HeyGen (resúmenes de despachos de abogados; texto oficial PC).
- **Engaño**: no presentar avatares como clientes reales ni inventar testimonios. Etiquetar, poner precios y direcciones como texto real y no mostrar productos inexistentes (lista P3 del estudio previo).
- **Música y datos**: solo música con licencia (la biblioteca comercial de TikTok e Instagram no está disponible por API). Firmar acuerdos de tratamiento de datos, activar la exclusión de entrenamiento donde exista y subir fotos de clientes solo para su pieza.

**De costo**
- **Reintentos y rechazos**: duplican el gasto generativo; se deciden con el borrador barato y se regenera por escena.
- **Precios que cambian**: Omni 1.1 se factura como 1.2 desde el 3-dic-2026, y Kling 3.0 tuvo tres precios en Higgsfield entre septiembre y noviembre (estudio previo). Por eso la tabla de precios va con fecha y se revisa cada mes.
- **Mínimos y vencimientos**: los créditos de HeyGen vencen a los 12 meses, Creatomate cobra desde 45 USD/mes y Remotion desde 100 USD/mes.
- **Abuso**: pruebas gratis convertidas en fábrica de videos. Topes por empresa, prepago y unidades de consumo, nunca "ilimitado".

## 9. Plan por fases

Requisito previo: el proceso Huey (`evaluacion_tiempo_real_y_tareas.md`, Fase 2) y la publicación de Reels y borradores de TikTok (`publicacion_redes.md`).

**Fase 0. Cuentas y contratos (propietario, 2 a 3 semanas, en paralelo al código)**
1. Activar el nivel de pago de la Gemini API en el proyecto de Google existente, poner un presupuesto con alertas en Google Cloud y confirmar con Google (o en sus términos, con revisión legal) que Omni puede usarse dentro de un SaaS.
2. Abrir una cuenta de ElevenLabs (plan Creator o Pro; voces y música) y pedir por escrito sus condiciones OEM para usarla dentro de un SaaS.
3. Abrir una suscripción de Azure con el servicio de voz (las voces es-EC entran en el nivel gratis para pruebas).
4. Elegir el segundo proveedor de clips (Higgsfield, con el permiso escrito pendiente, o fal) y pedir por escrito su confirmación de uso en un SaaS.
5. Para el avatar, abrir HeyGen con pago por uso y negociar el acuerdo que permita servir a terceros.
6. Actualizar los términos de MensajerIA: el cliente responde por sus fotos, voces y textos; usos prohibidos; obligación de etiquetar. Preparar el formulario de consentimiento de voz e imagen (LOPDP) y una revisión legal breve.
7. Fijar el precio por paquete de segundos y el tope por empresa.

**Fase 1. Video por plantilla (2 a 3 semanas)**: `VideoSpec`, voz con Azure y ElevenLabs, subtítulos con faster-whisper, música, montaje con ffmpeg, aprobación y etiqueta por red. Costo por video ≈0,09 USD. Propietario: aprobar las voces de la marca y las 3 plantillas iniciales.

**Fase 2. Clips generativos (2 a 3 semanas)**: adaptadores para Omni y el segundo proveedor, borrador a 360p, topes, firma C2PA y comparación de 10 piezas reales en español. Propietario: elegir el proveedor por defecto con esa comparación y conseguir el certificado de firma C2PA.

**Fase 3. Avatar (después del acuerdo con HeyGen)**: avatar desde foto o gemelo con consentimiento grabado y voz propia clonada con verificación. Propietario: firmar el acuerdo y custodiar los consentimientos.

**Fase 4. MCP**: servidor MCP propio de MensajerIA para borradores y estado, más los MCP de proveedores en el asistente del equipo. Propietario: decidir si se ofrece como función de pago.

## 10. Por confirmar

Si el precio de Omni incluye el audio (la página no lo separa); los términos de Google para usar Omni dentro de un SaaS; calidad del español en Omni, Kling y MiniMax; el precio de HeyGen desde foto y si deja marca visible; el texto de los términos OEM de ElevenLabs y los de reventa de Runway, Creatomate, Shotstack y JSON2Video; el territorio de la licencia de Kling; si la cláusula de MiniMax "para sus propios productos" cubre a un SaaS; las tarifas por resolución de cada modelo en fal; el campo de IA en Facebook Páginas v27.0; si ffmpeg conserva C2PA; el número del artículo de la LOPDP sobre datos biométricos; la regla de TikTok y Meta para anuncios comerciales.

## 11. Fuentes (consultadas el 2026-11-27)

- **Video**: aistudio.google.com/docs/video · /docs/omni · /docs/pricing · /docs/terms · /docs/available-regions · help.openai.com/en/articles/20001152 · docs.dev.runwayml.com/guides/pricing · kling.ai/document-api/pricing/base/video.md · kling.ai/document-api/guides/protocols/paid-service.md · lumalabs.ai/api/pricing · platform.minimax.io/document/pricing · platform.minimax.io/protocol/terms-of-service · help.aliyun.com/en/model-studio/minimax-h3 · alibabacloud.com/help/en/model-studio/wan3-0-video · fal.ai/pricing · fal.ai/wan-3 · fal.ai/terms · replicate.com/terms · dev.pika.art
- **Avatar**: developers.heygen.com/docs/avatar-iv.md · /docs/reference/create-video.md · /docs/usage-limits.md · /docs/avatar-consent.md · /docs/compliance.md · help.heygen.com/en/articles/10060327 · heygen.com/terms · synthesia.io/pricing · synthesia.io/api-pricing · docs.d-id.com/llms.txt · captions.ai/help/docs/api/pricing · hedra.com/models/video/hedra/character-3 · hedra.com/terms · docs.creatify.ai/billing.md · tavus.io/pricing · sync.so/pricing · fal.ai/models/fal-ai/sync-lipsync/v2
- **Voz y música**: elevenlabs.io/pricing/api · elevenlabs.io/docs/overview/models · elevenlabs.io/docs/capabilities/voices · elevenlabs.io/terms-of-use · elevenlabs.io/music-terms · github.com/elevenlabs/elevenlabs-mcp · elevenlabs.io/docs/changelog/2026/8/22 · developers.openai.com/api/docs/deprecations · learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support?tabs=tts · prices.azure.com/api/retail/prices · docs.cloud.google.com/text-to-speech/docs/chirp3-hd · docs.stability.ai/pricing · soundraw.io/api · beatoven.ai/api · github.com/resemble-ai/chatterbox · huggingface.co/ResembleAI/Chatterbox-Multilingual-es-mx-latam
- **Montaje y MCP**: shotstack.io/pricing · shotstack.io/docs/guide/agents/mcp-server/ · creatomate.com/pricing · creatomate.com/docs/fundamentals/getting-started/mcp-integration · json2video.com/pricing · remotion.dev/docs/license/pricing · remotion.dev/docs/ai/mcp · canva.dev/docs/connect/autofill-guide · canva.dev/docs/connect/changelog · canva.dev/docs/mcp/usage-policy · github.com/GoogleCloudPlatform/vertex-ai-creative-studio · github.com/MiniMax-AI/MiniMax-MCP · github.com/runwayml/runway-api-mcp-server · fal.ai/docs/mcp · replicate.com/docs/reference/mcp · developers.heygen.com/mcp/overview · synthesia.io/mcp · hedra.com/docs/pages/developer/v3/mcp · modelcontextprotocol.io/specification/2025-11-25/basic/authorization
- **Etiquetado y legal**: developers.tiktok.com/doc/content-posting-api-reference-direct-post · developers.tiktok.com/doc/content-posting-api-reference-upload-video · support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content · developers.facebook.com/documentation/instagram-platform/changelog.md · developers.facebook.com/docs/graph-api/changelog/version26.0 · transparency.meta.com/policies/ad-standards/SIEP-advertising/SIEP/ · github.com/contentauth/c2pa-python · asambleanacional.gob.ec/es/noticia/119354-pleno-archiva-proyecto-de-ley-de-inteligencia · whitecase.com/insight-alert/eu-ai-omnibus-enters-force-amending-ai-act · goodwinlaw.com/en/insights/publications/2026/08/alerts-technology-dpc-eu-ai-act-transparency-obligations-now-in-force
- **Locales**: `estudio_enfoque_automatizacion_ia.md`, `publicacion_redes.md` §5, `repos_video_contenido.md` §2, `metodologia_contenido.md` §2.2, `estudio_youtube_automatizacion.md` §5, `evaluacion_tiempo_real_y_tareas.md`, `voz/services.py`, `crm/models.py` (proveedores de IA existentes).
