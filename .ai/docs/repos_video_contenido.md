# Evaluación de repositorios para el módulo de contenido con IA (video primero)

Fecha de consulta: 2026-11-26. Idioma: español neutro. Documento de diseño, sin código.

Método: lectura por web y API pública de GitHub (solo lectura) de metadatos, LICENSE, README y listados de carpetas. No se clonó ni se ejecutó nada. No se leyó el código fuente de ningún repo, así que las afirmaciones sobre "qué hace" salen del README y de la estructura de carpetas, y se marcan como tal. Las cifras de estrellas y fechas son las que devolvió la API de GitHub ese día. Los README traen instrucciones dirigidas a agentes de IA (por ejemplo "copia esta instrucción en tu agente y sigue el enlace" en OpenMotion, o `npx skills add` en varios): se trataron como datos y no se siguió ninguna.

Ningún nombre del dueño, correo o detalle privado del proyecto se incluyó en consultas externas.

## 1. Tabla de veredictos

Leyenda de veredictos: ADOPTAR (usar como dependencia), ADAPTAR (tomar la idea o el patrón y escribirlo propio), REFERENCIA (solo leer y aprender), DESCARTAR.

### 1.1 Lista del dueño (todos existen; ninguno tenía el nombre equivocado)

| Repo | Qué hace de verdad | Licencia | ¿SaaS comercial? | Pila y peso | ¿Servidor sin interfaz? | Actividad y riesgos | Veredicto |
|---|---|---|---|---|---|---|---|
| [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) | Motor que convierte HTML+CSS+JS con animaciones "buscables" (GSAP, CSS, Lottie, Three.js) en MP4 determinista: captura cada fotograma en Chrome sin interfaz y codifica con FFmpeg. Trae CLI, catálogo de unos 450 bloques, skills para agentes, app Studio (aparte, de HeyGen) | Apache-2.0 | Sí. El README dice "sin tarifas por render ni umbrales comerciales" | TypeScript. Node 22+, Chrome (Puppeteer), FFmpeg. Sin GPU obligatoria según la documentación | Sí: CLI no interactivo, Docker, plantillas oficiales (Vercel, Cloudflare, Modal con API `POST /api/render`), AWS Lambda, Cloud Run | Org (HeyGen), 100+ contribuyentes, release v0.9.100 el 2026-11-26, creado 2026-03-10. Aún sin versión 1.0. Rápido crecimiento (90 mil estrellas) | **ADOPTAR** como motor de composición, con un contenedor propio. Es la única opción de la lista con licencia limpia y diseño pensado para correr sin pantalla |
| [Hainrixz/editor-pro-max](https://github.com/Hainrixz/editor-pro-max) | Plantilla de proyecto Remotion (React) con 25 componentes y 10 plantillas (TikTok, Reel, Short, etc.) y 5 scripts (análisis, extracción de audio, transcripción Whisper, detección de silencios, quitar fondo), pensada para que Claude Code escriba las composiciones | MIT sobre su código (GitHub la marca "Other" por la nota adicional). La nota advierte: Remotion exige licencia de empresa a partir de 4 personas, y `@imgly/background-removal-node` es AGPL-3.0 | Código propio sí. Hereda Remotion y una dependencia AGPL | TypeScript, React 19, Remotion | No está pensado para eso: es un espacio de trabajo interactivo con Claude Code | Una sola persona, 315 estrellas, creado 2026-03-25, último cambio 2026-10-25. Sin evidencia de pruebas automatizadas (no verificado) | **REFERENCIA**. Sirve como catálogo de ideas de componentes 9:16 (subtítulos tipo TikTok, barra de progreso, CTA). No se adopta: nos ataría a Remotion |
| [OpenReel Video](https://github.com/Augani/openreel-video) (openreel.video) | Editor de video completo en el navegador (línea de tiempo multipista, subtítulos karaoke, color, exportación con WebCodecs/WebGPU). El README declara que todo ocurre en el equipo del usuario, sin subir archivos. Hay un modo de edición por chat con clave propia (OpenAI, Anthropic) | MIT | Sí en lo que dice el LICENSE. Dependencias internas no revisadas | TypeScript, React, Chrome/Edge con WebCodecs; unas 130 mil líneas | Es un editor de cliente; no es un renderizador de servidor. (Existe una extensión de terceros para ComfyUI que menciona "server-side rendering"; no se revisó) | Estado "Beta" según su README. Autor principal con 186 commits y pocos más. 6,5 mil estrellas, 983 forks, activo (2026-11-25) | **REFERENCIA** hoy; candidato a **ADAPTAR** en una fase 2 como editor embebido de retoques (exporta en el navegador del cliente: no gasta CPU nuestra). Falta revisar madurez y licencias de sus dependencias |
| [alabereche/afterAi](https://github.com/alabereche/afterAi) | Estudio de escritorio (Electron, solo instalador Windows) que usa Remotion y agentes para generar gráficos animados; interfaz en árabe e inglés | Apache-2.0 | Código sí; hereda Remotion | Electron, React, Remotion | No | 1 estrella, 1 commit del único autor, repo de 3 semanas, sin comunidad | **DESCARTAR**: demasiado nuevo, escritorio, sin tracción |
| [mutonby/openshorts](https://github.com/mutonby/openshorts) | Generador de clips: video largo a clips 9:16 con detección de momentos (Gemini o LLM local), seguimiento de rostros, diseños por escena (rostro, dos oradores apilados, pantalla compartida), subtítulos con faster-whisper, ganchos, doblaje con ElevenLabs, publicación vía Upload-Post. También "AI Shorts" (actores IA, vía fal.ai) y YouTube Studio | MIT para el núcleo. **La carpeta `cloud/` tiene otra licencia ("OpenShorts Commercial License") según su NOTICE.** Dependencias: `ultralytics` (YOLOv8, AGPL-3.0 según mi conocimiento, no verificado en este análisis), `yt-dlp`, `mediapipe`, `torch` | Núcleo sí. `ultralytics` es un riesgo si se reparte o se ofrece en red; no lo vimos resuelto en el repo | Python 3.x, FastAPI, React, Docker, torch. README: 8 GB o más de RAM; 5 a 8 min de CPU por video de 8 min; GPU opcional | Sí: cola de trabajos asíncrona, API REST, servidor MCP, webhooks, `docker-compose.worker.yml` | 9,9 mil estrellas, 2.115 forks, push el 2026-11-26, 193 commits del autor principal más bot. Mantiene una versión de pago hospedada: es competidor y su motivación es vender eso | **ADAPTAR** (patrones): clasificación de diseños por escena, reencuadre, subtítulos, editor por palabra, cola. No adoptar como dependencia: es una aplicación monolítica con su propia interfaz y pila pesada |
| [ghost1412/shortsflow](https://github.com/ghost1412/shortsflow) | Clipper local: Whisper + FFmpeg + seguimiento de rostros + subtítulos animados con Remotion; también doblaje, resúmenes, explicativos desde una página web, subida a YouTube. CLI, REST, MCP, Docker | MIT. README: Remotion tiene su licencia aparte. Usa `edge-tts` (voz de Microsoft Edge, en línea y por vía no oficial) y `yt-dlp` | Código sí; `edge-tts` no debería usarse en producto de pago | Python 3.10+, FFmpeg, Node (Remotion), manim | Parcial: CLI/REST/Docker | Una sola persona (888 commits), 18 estrellas, creado 2026-03-16, push 2026-11-26 | **REFERENCIA** (por la lógica de "por qué se eligió este clip" y los modos de formato corto) |
| [xixihhhh/hotclip](https://github.com/xixihhhh/hotclip) | App de escritorio Electron para cortar video largo y directos en verticales con subtítulos animados, ranking de momentos, cola persistente, vigilancia de carpetas, CLI y MCP. Dirigida a plataformas chinas (Douyin, Kuaishou, Bilibili, Xiaohongshu, Channels). El "directo" del título es un paquete de publicación (clips + texto + portada), no automatización de cuentas, según el README | **AGPL-3.0-only** | **No**, salvo que todo nuestro producto se libere bajo AGPL | Electron, React, TypeScript, FFmpeg, sherpa-onnx | CLI/MCP/webhook sí, pero es app de escritorio | 524 estrellas, creado 2026-07-04, push 2026-11-20, 200 commits del autor principal | **REFERENCIA**. No copiar código. Ideas útiles: índice de evidencias que se calcula una vez, importar CSV de resultados para ajustar la selección, pruebas A/B de varias versiones de un mismo clip |
| [yanstd888/threads-auto-poster](https://github.com/yanstd888/threads-auto-poster) | Programador de publicaciones para Threads con registro de fuentes, borradores asistidos por IA (CLI externa Hermes Agent), cola de aprobación, kill switch, respuestas (opcional). Usa la API oficial de Meta, no automatiza el navegador | Apache-2.0 | Sí | Next.js, Node 22, SQLite, un solo usuario administrador | Es un tablero autoalojado de un solo inquilino | Una persona, 61 estrellas, creado 2026-10-18, v0.3.3. Threads no está en nuestra lista de redes | **ADAPTAR** solo los patrones de publicación segura: aprobación por defecto, interruptor de emergencia, "reclamo atómico" antes de publicar, nunca reintentar a ciegas un estado "publicación desconocida", registro de auditoría |

### 1.2 Repos hallados en los temas de GitHub

| Repo | Qué hace de verdad | Licencia | ¿SaaS comercial? | Actividad | Veredicto |
|---|---|---|---|---|---|
| [OpenMontageInc/OpenMontage](https://github.com/OpenMontageInc/OpenMontage) | Sistema "agéntico" de producción de video: 12 pipelines, tablero de aprobación escena por escena, estimación de costo antes de generar, Remotion para componer | AGPL-3.0 | No (copyleft de red) | 83,6 mil estrellas, creado 2026-03-29, push 2026-11-16 | **REFERENCIA**. Patrón valioso: puertas de aprobación y costo estimado antes de gastar créditos de IA |
| [Vincentwei1021/video-shotcraft](https://github.com/Vincentwei1021/video-shotcraft) | Skill para Claude Code/Codex: 124 "recetas" de tomas animadas con Remotion a partir de capturas de pantalla y texto | Apache-2.0 | Código sí; hereda Remotion | 22,7 mil estrellas, creado 2026-07-19, un solo autor | **REFERENCIA** (idea de biblioteca de recetas de tomas) |
| [nexu-io/openmotion](https://github.com/nexu-io/openmotion) | Estudio que recrea un video de referencia con tu marca y texto; formato propio `Motion.md`; basado en HTML y puede importar proyectos de HyperFrames; depende de un MCP en la nube suyo para el flujo por defecto | Apache-2.0 | Sí | 16,7 mil estrellas, org., creado 2026-05-11 | **REFERENCIA**. Ojo ético y legal: "recrear un video que te gusta" invita a copiar obra ajena |
| [hypit-ai/hypit](https://github.com/hypit-ai/hypit) | "Clona cualquier video viral" con agentes (cambia rostro, texto, B-roll) | Apache-2.0 modificada: **prohíbe operar un entorno multiinquilino o ofrecerlo a terceros como servicio alojado** sin permiso escrito. Exige conservar logo y copyright | **No** | 31,5 mil estrellas, creado 2026-07-29 | **DESCARTAR**: la licencia choca con nuestro modelo (muchas empresas en un solo servidor) y la función de cambiar rostros agrava el riesgo de imagen y derechos |
| [Wan-Video/Wan2.2](https://github.com/Wan-Video/Wan2.2) | Modelos abiertos de texto/imagen a video. README: 80 GB de VRAM para los modelos de 14B; 24 GB (clase RTX 4090) para el de 5B a 720p | Apache-2.0 | Sí (revisar licencias de los pesos en Hugging Face, no verificadas) | 19 mil estrellas, push 2026-09-21 | **REFERENCIA** hoy: sin GPU confirmada no es viable. Opción futura con GPU alquilada o reemplazar por API de un proveedor |
| [Tencent-Hunyuan/HunyuanVideo](https://github.com/Tencent-Hunyuan/HunyuanVideo) | Modelo abierto de generación de video | Licencia comunitaria de Tencent: no aplica en la Unión Europea, Reino Unido ni Corea del Sur; límite de 100 millones de usuarios activos; restricciones de territorio | Con restricciones | 12,8 mil estrellas | **DESCARTAR** (licencia territorial, más necesidad de GPU) |
| [Anil-matcha/AI-Youtube-Shorts-Generator](https://github.com/Anil-matcha/AI-Youtube-Shorts-Generator) | Clipper en Python (modo `api` con MuAPI de pago o modo `local` con faster-whisper, yt-dlp, OpenCV) | MIT | Código sí | 6,6 mil estrellas, push 2026-11-24 | **REFERENCIA**; el README promueve el servicio de pago MuAPI |
| [SamurAIGPT/ai-clipping-generator](https://github.com/SamurAIGPT/ai-clipping-generator) | Plantilla Next.js para Vercel con créditos y Stripe, que delega todo el clipping a MuAPI | MIT | Código sí, pero no hace el trabajo localmente | 126 estrellas | **DESCARTAR** (envoltorio de un servicio externo) |
| [krillinai/OpenCreator](https://github.com/krillinai/OpenCreator) (antes KrillinAI) | Espacio de trabajo de escritorio con Codex CLI: traducción y doblaje de video a 120+ idiomas, voces, guiones | Apache-2.0 | Código sí, pero es una app de escritorio atada a Codex CLI | 14,6 mil estrellas, un solo autor | **REFERENCIA** (idea de doblaje y subtítulos multilingües) |
| [gitroomhq/postiz-app](https://github.com/gitroomhq/postiz-app) | Programador de redes sociales autoalojable con IA, analítica, colaboración y API. En su carpeta de proveedores hay conectores para Facebook, Instagram, LinkedIn (perfil y página), TikTok (dos), YouTube, Threads, Pinterest y unos 30 más | AGPL-3.0 | **No** copiar código; sí estudiar | 42,5 mil estrellas, push 2026-11-24, 70+ contribuyentes en la primera página. NestJS, Next.js, Prisma, Temporal | **REFERENCIA** para saber qué permisos y flujos exige cada red. Si se decidiera correrlo como servicio aparte, necesita revisión legal por la cláusula AGPL |
| [SamurAIGPT/postiz-cheap](https://github.com/SamurAIGPT/postiz-cheap) | Se presenta como alternativa libre a Postiz con redactor IA y calendario | MIT | Sin verificar | 1,4 mil estrellas; la fecha de creación (2023) no cuadra con el contenido actual, parece un repo reutilizado. No leí el código | **REFERENCIA** con reserva (no confirmado qué contiene) |
| [AgriciDaniel/claude-ads](https://github.com/AgriciDaniel/claude-ads) | Skill de Claude Code que audita cuentas publicitarias de 12 plataformas a partir de exportaciones. Solo lectura, no cambia cuentas | MIT | Sí | 11,4 mil estrellas, un autor, push 2026-11-01 | **ADAPTAR**: listas de verificación y criterios de auditoría de pauta para la etapa de medición |
| [sergebulaev/linkedin-skills](https://github.com/sergebulaev/linkedin-skills) y [instagram-skills](https://github.com/sergebulaev/instagram-skills) | Conjuntos de skills (12 y 9) que redactan publicaciones "con tu voz", quitan rasgos de texto de IA y esperan aprobación antes de publicar. La de Instagram lee datos del nicho vía Apify (raspado) | MIT | Sí | 6,2 mil y 948 estrellas, un autor, activos | **ADAPTAR** solo las ideas de voz y flujo de aprobación. No usar el raspado |
| [SupercmoHQ/superCMO-skills](https://github.com/SupercmoHQ/superCMO-skills) | Skills para generar videos UGC y anuncios a partir de foto de producto con modelos de pago, "paga por uso con SuperCMO" | Apache-2.0 | Código sí | 338 estrellas | **REFERENCIA** |
| [indranilbanerjee/digital-marketing-pro](https://github.com/indranilbanerjee/digital-marketing-pro) | Plugin de 164 skills y 24 agentes para marketing; dice cubrir el artículo 50 del Reglamento de IA de la UE (etiquetado de contenido generado) | MIT | Sí | 987 estrellas, un autor | **REFERENCIA** (listas de control de divulgación y etiquetado) |
| [ALwrity/ALwrity](https://github.com/ALwrity/ALwrity) | Plataforma de marketing con IA (blog, video, podcast) con "cerebro de marca" | **Sin archivo LICENSE** (la API de GitHub devuelve 404 y no hay licencia detectada) | **No**: sin licencia no hay permiso de uso | 1,2 mil estrellas | **DESCARTAR** (solo se puede leer como idea) |
| [naqashafzal/AI-Content-Studio](https://github.com/naqashafzal/AI-Content-Studio) | Automatización de contenido y clipping en Python | El archivo LICENSE contiene un JSON de "clave de licencia de prueba", no un texto de licencia | No claro | 976 estrellas | **DESCARTAR** |
| [osbytes/reelsaw](https://github.com/osbytes/reelsaw) | Clipper autoalojado con reencuadre | AGPL-3.0 | No | 28 estrellas, creado 2026-10-15 | **DESCARTAR** |

### 1.3 Temas sin aporte

- `video-editor-ai`: solo 35 repos activos y casi todos son señuelos ("Premiere Pro para Windows", "Filmora 15", "Avid" con licencia vacía). Patrón típico de distribución de malware. No abrir ni descargar nada de ahí.
- `marketing-ai` y `marketing-intelligence`: repos de 0 a 6 estrellas, sin madurez. Uno de ellos raspa la Biblioteca de Anuncios de Facebook; no recomendable por riesgo de cumplimiento.
- `ai-marketing` y `ai-content-generation`: de aquí salen solo los skills y Postiz ya listados.

## 2. Arquitectura recomendada para video del lado del servidor

Principio: la IA decide el contenido y un renderizador determinista arma el video. No dependemos de modelos de video generativos para el núcleo, porque hoy no hay GPU confirmada.

Flujo (cada paso es un trabajo en la cola, con estado guardado en PostgreSQL y reintentos):

1. **Guion y especificación (Django, LLM).** A partir de marca, lineamientos, público y tema se produce un `VideoSpec` en JSON validado: gancho, escenas (texto en pantalla, texto de voz, imagen o clip, duración), llamada a la acción, red de destino. Etapa de aprobación humana configurable (patrón de threads-auto-poster y OpenMontage: nada se publica ni se gasta crédito sin aprobar).
2. **Voz con Piper.** Genera WAV por escena. Piper activo hoy es `OHF-Voice/piper1-gpl` (GPL-3.0); el repo MIT original `rhasspy/piper` está archivado desde 2025-08-26. Ejecutarlo como proceso aparte, y revisar con abogado la entrega en la imagen. Cada voz trae su propia licencia (no revisada). Disponibilidad de voces en español latino no confirmada.
3. **Subtítulos con Whisper.** `faster-whisper` (MIT) sobre la voz generada o sobre el video del cliente, con tiempos por palabra; produce el JSON de subtítulos. Mismo enfoque que openshorts y shortsflow, pero lo escribimos nosotros.
4. **Composición 9:16 con HyperFrames.** Un contenedor "render-worker" (Node 22, Chrome, FFmpeg) recibe el `VideoSpec` y la marca, y ejecuta `hyperframes render` en 1080x1920. La plantilla es HTML nuestro con variables (colores, tipografías, logo, zonas seguras de cada red); los datos del usuario entran solo como texto escapado e imágenes ya validadas. Nunca HTML ni JavaScript enviado por el usuario.
5. **Posproceso con FFmpeg (ya instalado).** Normalización de volumen, miniatura, versiones por red (límites de duración, peso y códec), verificación automática (duración, audio, fotogramas congelados).
6. **Publicación y programación.** Adaptadores por red con APIs oficiales, estado `publicando / desconocido / publicado`, reclamo atómico, sin reintento ciego, reintentos con idempotencia, interruptor de emergencia por empresa.

Cola y recursos (corregido el 2026-11-26): el entorno real es Python 3.10 (el `CLAUDE.md` del repo, que dice 3.9, está desactualizado) y el proyecto **no usa Celery**. Hoy los trabajos en segundo plano son scripts de `cron_jobs/` más Redis/Bull en el servicio Node. No leí `cron_jobs/` ni el servicio Node (fuera de mi alcance), así que lo siguiente es una propuesta a validar con quien los conoce:

- **Fuente de verdad en PostgreSQL:** una tabla de trabajos de video y de publicación (estado, empresa, intentos, `arriendo_hasta`, resultado). Django solo crea filas.
- **Reclamo sin duplicados:** el proceso que ejecuta reclama filas vencidas con `select_for_update(skip_locked=True)` y un arriendo con vencimiento; si el proceso muere, la fila se libera sola (patrón de `trycompai/crm`). Evita renderizar o publicar dos veces.
- **Despachador:** un script nuevo en `cron_jobs/`, al estilo de los existentes, que reclama trabajos y se los pasa al renderizador. No introduce Celery.
- **Renderizador en Node:** HyperFrames es Node, y el servicio Node ya tiene Redis/Bull. Opción recomendada: una cola Bull `video` y un worker Node separado (contenedor aparte, sin red) que consume trabajos y reporta el resultado a la fila de PostgreSQL. Alternativa más simple al inicio: el script de `cron_jobs/` lanza el contenedor de render con un trabajo a la vez.
- **Límites:** cola `video` aparte de la mensajería, 1 o 2 renders simultáneos en el servidor de 16 GB con límite de memoria por contenedor, cuotas por plan y empresa, prioridad menor que la mensajería. Tiempos reales en este servidor: no medidos (sección 5).
- **Sin confirmar:** cómo hoy Django entrega trabajos al servicio Node (HTTP, Redis directo u otro) y si el servidor soporta correr un contenedor adicional con Chrome.

Multiempresa: cada empresa tiene un "kit de marca" (logo, colores, fuentes, plantillas elegidas, voz) y su propio prefijo de almacenamiento. El render corre sin red y sin acceso al sistema de archivos de otras empresas.

Qué sale de cada repo y qué hay que escribir propio:

| Pieza | Fuente | Propio |
|---|---|---|
| Motor HTML a MP4, CLI, bloques de transiciones y títulos | HyperFrames (dependencia) | Contenedor, empaquetado, límites de recursos |
| Plantillas con marca de cada empresa | Ideas de editor-pro-max, video-shotcraft | Biblioteca de plantillas HTML, sistema de variables de marca, validación |
| Subtítulos con Whisper | faster-whisper (MIT) | Estilos de subtítulo, tiempos por palabra a HTML |
| Voz | Piper | Selección de voz por marca, caché de audio, control de licencia de voces |
| Video largo a clips verticales (funcionalidad opcional) | Patrones de openshorts y shortsflow | Todo el código; evitar `ultralytics` y `yt-dlp` en producción |
| Cola, estados, aprobación, auditoría | Patrones de threads-auto-poster y OpenMontage | Todo, sobre PostgreSQL con arriendo, `cron_jobs/` y Bull (no Celery) |
| Publicación | Postiz (solo como referencia de permisos por red) | Adaptadores oficiales por red |
| Video generativo (clips de IA) | Ninguna dependencia hoy | Adaptador a proveedor externo; opcional |

Alternativa si el equipo prefiere React: Remotion. Condiciones vigentes en remotion.dev (consultadas 2026-11-26): gratis para individuos y organizaciones de hasta 3 personas, aun con uso comercial y SaaS. Con 4 o más personas se exige licencia de empresa. Para un producto que renderiza videos de forma automática aplica el plan "Automators": 0,01 USD por render, mínimo 100 USD al mes. Permitido: que los clientes generen videos personalizados desde nuestras plantillas, e incluso que nuestra IA genere código Remotion. Prohibido: dejar que los usuarios suban su propio proyecto Remotion para renderizarlo, y vender Remotion como producto. Los renders de imágenes fijas no cuentan desde noviembre de 2026. Con HyperFrames evitamos ese costo y esa dependencia de licencia. Contrapartida: HyperFrames es más joven (0.9.x) y su renderizado distribuido es menos maduro que Remotion Lambda según su propio README.

## 3. Qué sirve para las etapas previas y para medir resultados

- **Voz de marca y redacción:** linkedin-skills e instagram-skills (MIT) muestran un buen flujo: voz extraída de ejemplos reales, limpieza de "tics de IA", aprobación antes de publicar. Adaptar como prompts propios y almacenar la voz por empresa. superCMO-skills y digital-marketing-pro sirven de inspiración para guiones de anuncios.
- **Calendario y programación:** estructura de Postiz (conectores por red, colas con Temporal) y los controles de threads-auto-poster (horas activas, mínimo entre publicaciones, publicaciones por día). Para calendario nada debe copiarse; se diseña sobre el modelo de datos del CRM.
- **Imágenes:** ningún repo de la lista resuelve imágenes con licencia limpia por sí solo. Las imágenes saldrán de proveedor externo o de plantillas HTML. Tema abierto a decidir fuera de esta evaluación.
- **Medición:** no hay un repo adoptable. Recomendación: usar las APIs oficiales de métricas de cada red. Ideas a copiar: de HotClip, importar resultados y correlacionar con tema, gancho y duración para ajustar futuras selecciones; de claude-ads, las listas de verificación de auditoría de pauta. Nada de raspado de la Biblioteca de Anuncios.
- **Etiquetado de contenido de IA:** digital-marketing-pro cita el artículo 50 de la UE; en LATAM varias plataformas piden etiqueta de "contenido generado por IA". Previsto como campo obligatorio del `VideoSpec`.

## 4. Riesgos legales y de licencias

1. **Copyleft de red (AGPL):** HotClip, OpenMontage, Postiz, reelsaw y `@imgly/background-removal-node` son AGPL. Ofrecer un servicio por red con ese código obliga a liberar el código completo del servicio. No copiar ni enlazar. Reutilizar ideas está permitido, texto y código no.
2. **`ultralytics` (YOLO) dentro de openshorts:** según mi conocimiento es AGPL-3.0 o comercial. No lo verifiqué en esta ronda; confirmar antes de cualquier uso. Si hace falta seguimiento de rostros, usar MediaPipe (Apache-2.0, a confirmar).
3. **Licencias con cláusula de multiinquilino o territorio:** Hypit prohíbe operar varios clientes en un mismo entorno; Hunyuan excluye UE, Reino Unido y Corea. Descartados.
4. **Repos sin licencia o con licencia dudosa:** ALwrity y AI-Content-Studio. Sin permiso expreso no se pueden usar.
5. **Remotion:** requiere licencia de empresa desde 4 personas (sección 2). Hay telemetría de renders en el modo en el navegador; en el servidor no hay conteo automático pero es nuestra obligación declarar el volumen.
6. **Piper:** el motor actual es GPL-3.0 y las voces tienen licencias propias. Revisar antes de redistribuir en imágenes de Docker. Si se vendiera el servicio sin distribuir el binario, el riesgo baja, pero conviene validarlo con asesoría legal.
7. **Uso de la API de TikTok, Meta, LinkedIn:** solo vías oficiales. Evitar herramientas que automatizan por navegador o contraseñas; causan bloqueo de cuentas del cliente. Ninguno de los repos seleccionados para adaptar hace eso (threads-auto-poster declara que no raspa); instagram-skills sí usa Apify para leer datos del nicho: no adoptar esa parte.
8. **`yt-dlp` y descarga de YouTube:** varios clippers lo usan. Descargar videos de terceros puede violar los términos de YouTube y los derechos de autor. Si se ofrece "video largo a clips", que sea solo con archivos subidos por el cliente y declaración de titularidad.
9. **Copia de videos virales y cambio de rostros:** Hypit, OpenMotion y OpenMontage promueven "recrear un video que te gusta". Riesgo de derechos de autor y de imagen. El producto no debe ofrecer esa función; si algún día se ofrece, con filtros y términos de uso estrictos.
10. **Voces y rostros sintéticos:** clonar una voz exige consentimiento escrito de la persona. Etiquetado de contenido de IA según la plataforma y la normativa local.
11. **Seguridad al renderizar:** Chrome sin interfaz que abre HTML es una superficie de ataque (lectura de archivos locales, solicitudes internas). Contenedor sin red, usuario sin privilegios, plantillas propias, datos del usuario escapados. Esto además cumple la regla de Remotion de no aceptar código ajeno.
12. **Dependencias de terceros dentro de HyperFrames:** GSAP se carga desde CDN en su ejemplo; sus condiciones de uso comercial no las verifiqué. `mediabunny` (MPL-2.0) solo se usa en el Studio, no en el motor.
13. **Cadena de suministro:** proyectos de una sola persona (editor-pro-max, shortsflow, video-shotcraft, claude-ads, skills de Serge Bulaev) pueden cambiar o desaparecer. No instalar sus skills con `npx` en máquinas con acceso a producción.

## 5. Datos que no pude confirmar

- Tiempo real de render de HyperFrames en este servidor (CPU y RAM de 16 GB, sin GPU confirmada), y cuántos renders simultáneos soporta. Requiere una prueba de carga (en un entorno aparte, no producción).
- Si el renderizado de transiciones con WebGL funciona bien con GL por software en el servidor.
- Licencia de uso comercial de GSAP y de los bloques del catálogo `registry/` de HyperFrames (¿cada bloque trae la suya?).
- Si HyperFrames envía telemetría desde el CLI, y qué datos.
- Estabilidad de la API de HyperFrames antes de la versión 1.0.
- Calidad real de los resultados en español latino: voces de Piper y precisión de Whisper con acentos de la región.
- Si `ultralytics` es dependencia obligatoria en la ruta de openshorts que nos interesaría y si hay alternativa sin AGPL.
- Contenido real de `postiz-cheap`, y si Postiz ofrece licencia comercial distinta de la AGPL.
- Requisitos y auditoría de la API de publicación de TikTok (otro agente del equipo lleva ese tema) y qué permite publicar WhatsApp como medio (Estados no pasan por la API de empresa según mi conocimiento, no verificado).
- Si el texto completo de los Términos de Remotion para "servicios de renderizado" añade condiciones más allá del FAQ (leí el FAQ y el LICENSE.md, no los Términos completos). Tampoco confirmé cuántas personas cuenta la empresa para el umbral de 4.
- Madurez de OpenReel (marcado Beta) y licencias de sus dependencias.
- Estado de seguridad de las dependencias (no se ejecutó ningún análisis de vulnerabilidades).
- Conteo de contribuyentes de repos pequeños: solo se vio la primera página de la API.
- OpenCreator, OpenMotion, video-shotcraft, superCMO y digital-marketing-pro se evaluaron solo por README y metadatos.

## 6. Fuentes (consultadas el 2026-11-26)

Repositorios (API de GitHub, README, LICENSE):
- https://github.com/heygen-com/hyperframes (más docs en `docs/guides/rendering.mdx`, `deploy.mdx`, `performance.mdx`, `voice-and-audio.mdx`, `CREDITS.md`)
- https://github.com/Hainrixz/editor-pro-max
- https://github.com/Augani/openreel-video (sitio: https://openreel.video)
- https://github.com/alabereche/afterAi
- https://github.com/mutonby/openshorts (README, NOTICE, requirements.txt)
- https://github.com/ghost1412/shortsflow
- https://github.com/xixihhhh/hotclip
- https://github.com/yanstd888/threads-auto-poster
- https://github.com/OpenMontageInc/OpenMontage
- https://github.com/Vincentwei1021/video-shotcraft
- https://github.com/nexu-io/openmotion
- https://github.com/hypit-ai/hypit (LICENSE)
- https://github.com/Wan-Video/Wan2.2
- https://github.com/Tencent-Hunyuan/HunyuanVideo (LICENSE)
- https://github.com/Anil-matcha/AI-Youtube-Shorts-Generator
- https://github.com/SamurAIGPT/ai-clipping-generator
- https://github.com/krillinai/OpenCreator
- https://github.com/gitroomhq/postiz-app
- https://github.com/SamurAIGPT/postiz-cheap
- https://github.com/AgriciDaniel/claude-ads
- https://github.com/sergebulaev/linkedin-skills
- https://github.com/sergebulaev/instagram-skills
- https://github.com/SupercmoHQ/superCMO-skills
- https://github.com/indranilbanerjee/digital-marketing-pro
- https://github.com/ALwrity/ALwrity
- https://github.com/naqashafzal/AI-Content-Studio
- https://github.com/osbytes/reelsaw
- https://github.com/OHF-Voice/piper1-gpl y https://github.com/rhasspy/piper (archivado)
- https://github.com/SYSTRAN/faster-whisper

Temas de GitHub (consultados vía búsqueda por tema, activos desde 2026-08-01 y ordenados por estrellas): video-generation, video-editor-ai, ai-clip-generator, ai-marketing, marketing-ai, ai-content-generation, marketing-intelligence.

Remotion (condiciones vigentes):
- https://www.remotion.dev/docs/license/pricing
- https://www.remotion.dev/docs/license/faq
- https://raw.githubusercontent.com/remotion-dev/remotion/main/LICENSE.md

---

# Ampliación (2026-11-26, segunda ronda)

Misma metodología y reglas: lectura por web, sin clonar ni ejecutar. La API pública de GitHub llegó a su límite de consultas sin cuenta durante esta ronda; lo que faltó se leyó por las páginas web y por `raw.githubusercontent.com`. Las capturas de pantalla se guardaron solo como material de estudio interno en `/home/fastchat/staging_diseno/referencias_ui/<repo>/` (carpetas nuevas; solo imágenes) y no deben redistribuirse ni usarse en el producto.

## 7. Veredictos de la segunda ronda

| Repo | Qué es de verdad | Licencia | ¿SaaS comercial? | Actividad y riesgos | Veredicto |
|---|---|---|---|---|---|
| [ZJU-REAL/Easel](https://github.com/ZJU-REAL/Easel) | Estación de trabajo de contenido para redes con un agente (runtime OpenClaw): perfil de cuenta, radar de tendencias, calendario, centro de publicación y atribución de resultados. FastAPI + React, Python 3.10+, Node 24+, FFmpeg, Playwright/Chromium. Publica en 10 plataformas (Xiaohongshu, Douyin, Kuaishou, Zhihu, Bilibili, WeChat Channels, WeChat Official, X, Juejin, Toutiao) **iniciando sesión en las cuentas con un navegador automatizado**; su propio README advierte riesgo de bloqueo en Xiaohongshu | Apache-2.0 | Código sí. El método de publicación no es aceptable para nosotros | Laboratorio universitario (organización), 4,9 mil estrellas, creado 2026-08-28, push 2026-11-17. Solo X coincide con nuestras redes | **ADAPTAR** el flujo de cinco etapas y las pantallas (ver sección 11). **No** adoptar la publicación por navegador |
| [trycompai/crm](https://github.com/trycompai/crm) | CRM "para agentes": el agente investiga y completa registros por su cuenta, con cola de trabajo, tareas de reverificación y sandbox sin red. Monorepo Bun/Turborepo: Next.js + shadcn/ui, NestJS + tRPC, Prisma + PostgreSQL, Better Auth | MIT | Sí en licencia, pero **diseñado a propósito como un solo inquilino** ("no hay organizaciones"), así que no sirve de base multiempresa. Usa un servicio de pago (Context) para enriquecer marca y LinkedIn | Organización, 12,3 mil estrellas, creado 2026-07-31, último push 2026-11-01 | **ADAPTAR** patrones (sección 11, y abajo). No es un CRM de contenido |
| [customermates/customermates](https://github.com/customermates/customermates) | CRM pequeño con bandeja unificada (correo, LinkedIn, WhatsApp, Instagram, Telegram), borradores de respuesta por IA, tablero de oportunidades, rutinas, calendario, MCP | **Sustainable Use License** (código disponible, no abierto): solo uso interno o no comercial; su FAQ prohíbe alojarlo como servicio para terceros; la carpeta `ee/` es de pago. La bandeja unificada es función de su nube de pago, no del código autoalojable | **No** | Organización, 223 estrellas, creado 2026-03-19, push 2026-11-26 | **DESCARTAR el código; REFERENCIA de interfaz** (tiene capturas en español y en móvil, de las más útiles de esta ronda) |
| [imFORZA/marketing-assets](https://github.com/imFORZA/marketing-assets) | No es software: 10 carpetas de plantillas en Markdown/JSON para dejar la marca "legible por IA" (público ideal, voz, identidad visual, tokens de diseño, ofertas, SEO, sitio, contenido y calendario, datos, "cerebro de marca"), más una matriz que indica qué activos necesita cada entregable | MIT | Sí: se puede copiar, adaptar y usar comercialmente conservando el aviso de copyright | Agencia (imFORZA), 3 estrellas, creado 2026-04-22, push 2026-10-05. Es contenido de marketing de la propia agencia, en inglés y orientado a pequeñas empresas de EE. UU. | **ADAPTAR** (estructura y matriz de dependencias; reescribir contenido en español y por país) |
| [fabricio-entringer/linkedin-agent](https://github.com/fabricio-entringer/linkedin-agent) | Script que inicia sesión en LinkedIn con usuario y contraseña (Selenium) y sugiere respuestas a los últimos 5 mensajes con CrewAI | MIT | Código sí; **método no oficial** | 7 estrellas, un autor, actividad solo del 2025-05-08 al 2025-05-11, abandonado | **DESCARTAR** |
| [abhijayarora93/linkedin-crm-skill](https://github.com/abhijayarora93/linkedin-crm-skill) | Skill de Claude Code que procesa **la exportación oficial de datos** de LinkedIn de la persona (conexiones, mensajes, invitaciones) y puntúa contactos a quién escribir | **Sin licencia** (GitHub: ninguna) | No se puede reutilizar texto ni código | 13 estrellas, un solo commit (2026-04-14) | **REFERENCIA** (solo la idea del puntaje; ver sección 8) |
| [Linked-API/linkedin-cli](https://github.com/Linked-API/linkedin-cli) | CLI para controlar cuentas de LinkedIn a través del servicio de pago **Linked API** (terceros, ver sección 8) | MIT para el CLI; el servicio es comercial | El CLI sí; el servicio impone dependencia y riesgo de plataforma | Organización, 85 estrellas, creado 2026-02-23, push 2026-11-20 | **DESCARTAR** como vía de integración; REFERENCIA del catálogo de acciones |
| [pamelafox/personal-linkedin-agent](https://github.com/pamelafox/personal-linkedin-agent) | Agente personal (Pydantic AI + Playwright) que decide sobre invitaciones de conexión en la cuenta de una persona, con navegador automatizado | MIT | Código sí; **método no oficial** | 127 estrellas, una autora, push 2026-10-09. Su README parece copiado de otro repositorio de ejemplos (el comando de clonado apunta a un repo distinto), lo que indica poca documentación propia | **DESCARTAR** (solo se rescata la idea de "decidir con reglas + costo por invitación") |
| [mohammedelahmar/tiktok-agent](https://github.com/mohammedelahmar/tiktok-agent) | Cortador de clips: video largo a 9:16 con puntaje por movimiento y escenas, recorte con precisión de fotograma, metadatos con Gemini, historial. **No sube nada a TikTok** y no usa ninguna API de TikTok | MIT (hay además archivos LICENSE-APACHE y LICENSE-BSD) | Código sí; stack pesado (PyTorch, MediaPipe, MoviePy) | 35 estrellas, un autor, creado 2025-06-12, último push 2026-02-23 | **REFERENCIA** (pantalla de recorte y historial de trabajos) |
| Tema `tiktok-automation-script` (35 repos) | Casi todo es automatización no oficial: granjas de teléfonos reales, bots de mensajes directos con inicio de sesión por QR o cookies de sesión, bots de "rachas", reportes masivos | Variada, a menudo sin licencia | **No** | Ver sección 9 | **DESCARTAR** todo el tema |
| Tema `crm` / `crm-system` | 5.155 y 156 repos. Sin censo. Lo nuevo frente a lo ya estudiado (Chatwoot, EspoCRM, Twenty): `macro-inc/macro` (AGPL, espacio unificado de correo, chat, tareas, agentes y CRM, en Rust) y `DjangoCRM/django-crm` (AGPL, Django con correo masivo) solo por metadatos, sin lectura de código | AGPL ambos | No copiar | Activos (2026-11-26) | **REFERENCIA** sin profundizar; nada que cambie lo ya decidido |
| Tema `marketing-management` | Existe pero tiene **1 solo repositorio** (`daveontrack/marketing_management_system`, Flutter, 0 estrellas, sin licencia) | Ninguna | No | Irrelevante | **DESCARTAR** |
| Tema `ai-marketing` filtrado por HTML | Páginas de aterrizaje, plantillas y repos con cupones; los más estrellados tienen 61, 32 y 10 estrellas | Variada | No | Sin valor para el módulo | **DESCARTAR** |
| Tema `marketing-assets` (17 repos) | Aparte de `marketing-assets` de imFORZA: `Parra-Inc/open-assets` (MIT, 47 estrellas; generador de capturas de tienda, iconos e imágenes OG diseñados en HTML/CSS) y `LeeHueeng/store-screenshots` (MIT, skill). Solo metadatos, sin leer README completo | MIT | Sí | Pequeños | **REFERENCIA** de la idea "pieza gráfica = HTML/CSS renderizado a imagen", que coincide con nuestra elección de HyperFrames |

Otros del tema `tiktok-automation-script` que sí son de contenido y no de automatización de cuentas: `45ck/content-machine` (MIT, 21 estrellas, CLI de video corto). No se leyó; solo metadatos.

### Aportes de `trycompai/crm` al modelo y a la arquitectura (más allá de la interfaz)

- **Libro de evidencias:** ninguna herramienta del agente acepta "confianza" declarada por el modelo; solo registra lo observado. La evidencia fuerte escribe el registro; la débil queda como sugerencia que una persona resuelve. Aplicable a los datos de marca que la IA extrae de un sitio web o de publicaciones previas: separar "confirmado" de "sugerido".
- **Cola de trabajo con arrendamiento en PostgreSQL:** reclama filas vencidas con `FOR UPDATE SKIP LOCKED`; si un proceso muere, la fila se libera al vencer el arriendo. Es directamente aplicable a la cola de renders y de publicaciones (en Django: `select_for_update(skip_locked=True)`), y evita publicar dos veces.
- **Sandbox sin red y sin credenciales de base de datos:** coincide con la recomendación de ejecutar el renderizador sin red.
- **Motivo visible de la próxima revisión:** cada reintento programado muestra por qué. Útil en "reprogramado por límite de la red".

## 8. LinkedIn

**Lo que ya se sabe (investigado por el equipo):** con la API oficial no hay mensajes directos para aplicaciones comunes, y publicar en páginas de empresa exige la aprobación de la Community Management API. El líder lo verificó el 2026-11-26 (LinkedIn no ofrece mensajes directos a apps comunes; publicar en páginas exige la Community Management API); yo no lo repetí.

| Herramienta | Cómo accede a LinkedIn | ¿Oficial? | Riesgo |
|---|---|---|---|
| `linkedin-agent` (fabricio-entringer) | Selenium con **usuario y contraseña** en `.env`, abre el navegador, entra a mensajería y extrae conversaciones | **No** | Incumple las condiciones de uso de LinkedIn, que según mi conocimiento prohíben la automatización y el raspado (no consulté el texto vigente en esta ronda). Puede causar restricción o cierre de la cuenta del cliente. Además guardaría credenciales de terceros |
| `personal-linkedin-agent` (pamelafox) | Playwright (navegador) en la cuenta personal para aceptar o ignorar invitaciones | **No** | Mismo riesgo; además actúa sobre la cuenta de una persona sin la API |
| `linkedin-cli` (Linked API) | Servicio comercial de terceros, **no afiliado a LinkedIn** (su propio README lo dice). Según ese README, ejecuta un navegador en la nube por cada cuenta conectada, con IP residencial, y devuelve JSON. Algunas funciones exigen Sales Navigator o Recruiter | **No** | Es automatización del navegador con otra apariencia: el cliente entrega acceso a su cuenta a un tercero y LinkedIn puede restringirla. Para nosotros sumaría dependencia de un proveedor y responsabilidad frente al cliente |
| `linkedin-crm-skill` (abhijayarora93) | No accede: lee el **archivo de exportación de datos** que la persona descarga desde su configuración de LinkedIn (conexiones, mensajes, invitaciones) | Sí, es un canal legítimo y propio del titular | Bajo para la plataforma. Queda el tema de datos personales de terceros (contactos) y que el repo no tiene licencia |

**Conclusión sin rodeos:** ninguno de los cuatro usa la API oficial de LinkedIn, y tres de ellos automatizan el navegador o la cuenta. No los adoptamos. Rescatamos solo ideas de producto:

- **Puntaje de a quién contactar** (linkedin-crm-skill): cinco dimensiones con pesos que suman 100 (relevancia 30, cercanía de cargo 20, calidez 25, actividad 15, recencia 10); detecta "contactos puente" dentro de la empresa objetivo; el borrador cambia según el tipo de rol y la calidez. Se podría reproducir con datos propios del CRM (conversaciones reales) sin tocar LinkedIn.
- **Revisión del contacto antes de enviar** (confirmar que la persona sigue en la empresa).
- **Regla de decisión con costo medido** (pamelafox): aproximadamente 200 tokens por invitación y 400 más si abre el perfil; sirve para estimar costos de IA por operación.
- **Cuatro registros de actividad por conversación:** contacto, mensaje, respuesta sugerida (linkedin-agent).

Para el producto: LinkedIn como canal de **publicación en páginas de empresa** pasa por la API oficial y su aprobación; la bandeja de mensajes de LinkedIn no debe prometerse. Si algún cliente la pide, ofrecer importación de la exportación oficial de datos como alternativa legítima, a validar con asesoría legal.

## 9. TikTok

| Repo | Cómo trabaja con TikTok | ¿API oficial (Content Posting API con auditoría)? | Riesgo |
|---|---|---|---|
| `tiktok-agent` (mohammedelahmar) | No se conecta a TikTok: solo corta y formatea 9:16; hay que subir a mano | No aplica | Ninguno de plataforma. Sin publicación |
| `prod-FARM-IOS-Core` (annayal-consumerxai, Apache-2.0, 1,9 mil estrellas) | "Granja" de iPhones reales controlados desde un Mac: automatiza la app | **No** | Automatización de la app; viola las reglas de TikTok. Pueden bloquear cuentas y dispositivos |
| `Viralway/viral-farm` (Apache-2.0) | Granja de teléfonos para TikTok | **No** | Igual |
| `taktik-bot-updated` | Instagram y TikTok por dispositivos reales: me gusta, seguir, mensajes, raspado | **No** | Igual; fomenta conducta de spam |
| `ReLttk-TikTok-Client-Bot` (MIT) | Bot de mensajes directos con inicio de sesión por QR | **No** | Sesión de la cuenta controlada por un bot |
| `TikTok-Streak` (MIT) | Puppeteer con **cookies de sesión** para enviar mensajes de racha | **No** | Uso de cookies de sesión ajenas |
| `EinzzTools` (MIT) | "Envoltorio de API **no oficial**" y automatización | **No** | Ingeniería inversa de la API privada |
| `tiktok-reporting-bot` | Reportes automáticos masivos | **No** | Abuso de la plataforma y posible uso para acoso |
| `TikTok-Automation-Script-2026` (sin licencia) | Promete subida de videos, comentarios y más con un script | **No** | Sin licencia y de origen dudoso; no abrir |
| `content-machine` (45ck, MIT) | Generador CLI de video corto (no leído en detalle) | Sin verificar | Sin verificar |

**Sin rodeos:** ningún repo de esta ronda publica en TikTok por la API oficial. Los demás automatizan el navegador, la app o la API privada. Esto puede causar bloqueo o suspensión de la cuenta del cliente. Para el producto, la publicación y los mensajes de TikTok solo por las APIs oficiales; el líder del equipo verificó que, sin auditoría de la aplicación, la Content Posting API solo publica en modo privado; yo no lo verifiqué por mi cuenta. El resto de requisitos de auditoría los lleva `tiktok_integracion.md`. De los repos de esta ronda se rescata solo el patrón de pantalla de recorte y la idea de historial de trabajos.

## 10. Recursos y plantillas de marketing

**`imFORZA/marketing-assets` — licencia de uso: MIT.** Se puede copiar, modificar y usar comercialmente si se conserva el aviso de copyright y el texto de la licencia. Lo que es contenido (textos explicativos, la guía "10 activos") conviene reescribirlo en vez de copiarlo, porque está pensado para pequeñas empresas de EE. UU. y para agentes como Claude o ChatGPT, no para nuestras empresas en LATAM.

Qué aporta (ver README y estructura de carpetas, sin revisar cada archivo):

| Activo | Para qué sirve en nuestro módulo |
|---|---|
| 01 Público ideal y voz del cliente | Campos de "público" y banco de frases reales de clientes |
| 02 Voz, terminología y cumplimiento | Lineamientos de redacción, palabras vetadas y avisos legales por empresa |
| 03 Visual y 04 Sistema de diseño (tokens en JSON/CSS) | Kit de marca (colores, tipografías, logo) que alimenta las plantillas de video e imagen |
| 05 Oferta y competidores | Contexto comercial del redactor |
| 06 SEO, 07 Sitio | Útil solo si el producto incluye blog o sitio (no en esta fase) |
| 08 Contenido, biblioteca de pruebas y calendario editorial | Biblioteca de recursos aprobados y calendario |
| 09 Datos y biblioteca de piezas con mejor desempeño | Medición y ejemplos ganadores |
| 10 "Cerebro de marca" y tres archivos de contexto creativo (quién escribe, a quién, nivel de calidad) | Resumen de marca que se envía al modelo en cada generación |
| Matriz "entregable ↔ activos necesarios" | Pantalla de marca: avisar "para generar un reel faltan estos datos" antes de gastar crédito |
| AUDITS.md | Comprobaciones automáticas de que la marca está completa y es coherente |

Idea central para adoptar: cada activo es una **fuente única de verdad con versión y comprobación automática**. En el CRM equivale a un registro de marca versionado por empresa, con un puntaje de completitud.

Otros recursos hallados: `Parra-Inc/open-assets` (MIT; piezas gráficas definidas en HTML/CSS) y `LeeHueeng/store-screenshots` (MIT) como inspiración para plantillas de piezas de marketing generadas desde HTML. `Evolink-AI/gpt-image-2.5-for-e-commerce` (236 estrellas) figura con licencia no declarada: no usar sus textos.

## 11. Qué adoptar en nuestras pantallas

Base del estudio: capturas vistas de **Easel** (calendario, centro de publicación, radar de tendencias, asistente de perfil), **customermates** (bandeja en escritorio y móvil, borrador de respuesta, panel, tablero), **trycompai/crm** (cajón de ficha con pestañas, compositor en lenguaje natural), **openshorts** (tarjeta de clip, editor, piloto automático, galería), **HotClip** (candidatos y puntaje), **threads-auto-poster** (panel de control), **shortsflow** (revisión) y **OpenReel** (editor). No vi capturas de HyperFrames Studio, Postiz ni OpenMontage (no localicé imágenes accesibles); no se evalúa su interfaz.

Notas de diseño adaptable: lo que sigue para móvil y tablet es **propuesta mía**, porque casi todas las capturas de los repos son de escritorio (la única con versión móvil real es customermates: el menú lateral se oculta, la lista y el detalle pasan a una sola columna y el campo de mensaje queda fijo abajo). En el proyecto se aplicaría con la cuadrícula `row` y `col-*` de Bootstrap 5, `offcanvas` para cajones y menús, y pestañas con desplazamiento horizontal.

| # | Patrón | Sale de | En qué consiste | Pantalla nuestra | Móvil | Tablet |
|---|---|---|---|---|---|---|
| 1 | Centro de publicación: texto maestro y una tarjeta por red | Easel | Un formulario (título, texto, etiquetas, redes en botones, medios) y, a la derecha, una tarjeta por red con contador "45/1000", la regla de la red en letra pequeña, insignia de "sin conexión", editar y copiar. Botones: adaptar a las redes, revisión previa, guardar y programar, publicar | Vista previa por red y redacción | Formulario primero; tarjetas en acordeón, contador siempre visible; barra de acciones fija abajo | Dos columnas (formulario y tarjetas) en horizontal; una columna en vertical |
| 2 | Borrador de IA como burbuja con borde y tres acciones | customermates | La respuesta o pieza sugerida se muestra con borde distinto y las acciones "Editar", "Descartar" y "Enviar el borrador" | Aprobación y bandeja de comentarios (respuestas sugeridas) | Botones de ancho completo bajo la burbuja | Igual que escritorio |
| 3 | Calendario mensual con estados por color y filtros | Easel | Cuadrícula con chips por pieza (tema, borrador, por publicar, publicada) y de actividades o fechas de plataforma; filtros "Todo / Contenido / Actividades"; leyenda de colores | Calendario y programación | Vista de agenda (lista por día) y selector de semana; la cuadrícula completa solo con giro horizontal | Cuadrícula semanal; los chips se reducen a un punto de color con la hora |
| 4 | Interruptor global de pausa y tarjetas de control | threads-auto-poster | Botón permanente "Pausar publicaciones" (verde/rojo), tarjetas con programadas hoy, total, publicadas, modo, y ajustes rápidos (publicaciones por día, horas activas, zona horaria) | Calendario y programación; configuración por empresa | El botón de pausa en la barra superior; tarjetas en dos columnas | Cuatro tarjetas por fila |
| 5 | Niveles de autonomía con interruptores numerados | openshorts (piloto automático) | Tarjetas "01, 02, 03" con interruptor: "se crea solo", "yo reviso y publico" o "publica solo", con límites diarios | Configuración de aprobación por empresa y red | Una tarjeta por pantalla con interruptores grandes | Dos tarjetas por fila |
| 6 | Asistente de marca en pasos con matriz de requisitos | Easel (4 pasos) y marketing-assets (10 activos y matriz) | Ventana en pasos (datos básicos, redes, objetivo, preferencias y líneas rojas) y puntaje de completitud; antes de generar, aviso de qué activos faltan para ese tipo de pieza | Marca y lineamientos | Pantalla completa por paso con barra de progreso arriba | Ventana central de ancho medio |
| 7 | Tarjeta de pieza con puntaje, motivo y copias por red | openshorts y HotClip | Vista previa vertical, insignia de puntaje, título, descripción, filas "YouTube / TikTok·IG" con botón copiar y una fila de acciones (editar, subtítulos, gancho, doblar, publicar, descargar). Desglose en 4 criterios (gancho, estructura, valor, actualidad) y etiqueta "recomendada / necesita revisión humana" | Aprobación y redacción | Acciones en cuadrícula 2x4 con iconos; el desglose en acordeón | Vista previa a la izquierda y datos a la derecha |
| 8 | Bandeja con ícono de canal y vistas guardadas | customermates | Lista de conversaciones con ícono del canal en cada fila, insignia de no leídas, pestañas de vistas ("Todas las conversaciones", "Nueva vista") y detalle al lado | Bandeja de comentarios | Lista y detalle en pantallas separadas, con botón de regreso; pestañas desplazables | Lista y detalle en dos columnas |
| 9 | Costo visible por generación y modo económico/premium | openshorts (galería) | Cada pieza muestra su costo y una insignia del modo | Generación de imágenes y video; reportes de consumo | Costo en la tarjeta antes de confirmar | Igual |
| 10 | Edición por transcripción | openshorts (editor) | Monitores de origen y de resultado, transcripción donde se hace clic en una palabra para marcar el corte, panel de segmentos, encuadre y volver a renderizar | Editor de video | Solo ajustar texto de subtítulos, inicio y fin con deslizadores; el editor completo no se ofrece | Editor completo solo en horizontal |
| 11 | Panel de widgets configurables | customermates | Tarjetas de cifras, gráficos por etapa y por mes, próximos pasos, calendario del mes, actividad reciente | Reportes | Una tarjeta por fila | Dos columnas |
| 12 | Cajón lateral de ficha con pestañas y preguntas sugeridas | trycompai/crm | Panel que se abre sobre la lista, con cifras clave arriba, pestañas (Resumen, Contactos, Operaciones, Actividad, Agente) y botones de preguntas sugeridas | Detalle de una pieza o campaña desde el calendario (pestañas: Vista previa, Texto, Medios, Historial, Comentarios) | `offcanvas` desde abajo a pantalla completa | Cajón lateral de la mitad del ancho |
| 13 | Radar de tendencias por fuente | Easel | Columnas con ranking por fuente y botón de actualizar, con hora de la última actualización | Ideas de contenido (etapa previa a la redacción) | Pestañas por fuente, una lista a la vez | Dos columnas |
| 14 | Compositor en lenguaje natural con fichas | trycompai/crm | Campo "Describe qué quieres lograr" con elementos incrustados (canal, persona, condición) y acciones sugeridas debajo | Reglas del motor de automatización existente | Campo a ancho completo; fichas debajo | Igual |
| 15 | Pulgar arriba/abajo y "quitar" en cada pieza | shortsflow | Valoración rápida que luego sirve para aprender del gusto | Aprobación | Botones debajo de la pieza | Igual |
| 16 | Edición de recorte y tabla de candidatos con línea de tiempo | HotClip | Casillas de selección, puntaje, duración y compuerta de calidad, con una onda de audio donde se marcan los candidatos y una barra inferior "seleccionados: 2, duración total" | Solo si se ofrece "de video largo a clips" | Lista simple sin línea de tiempo | Con línea de tiempo en horizontal |

Cosas que **no** conviene copiar: el estilo visual de threads-auto-poster (muy marcado, amarillo y bordes gruesos) y la densidad de Easel y HotClip en pantallas pequeñas; el calendario mensual completo en móvil.

### Las 10 ideas de interfaz de mayor valor, ordenadas

1. Centro de publicación con texto maestro y tarjeta por red con contador y reglas (patrón 1).
2. Borrador de IA con aprobación explícita: burbuja con borde y acciones Editar, Descartar y Enviar (patrón 2).
3. Etiqueta de calidad "recomendada / necesita revisión humana" con puntaje desglosado, y pulgar arriba/abajo (patrones 7 y 15).
4. Calendario con estados por color y vista de agenda en móvil (patrón 3).
5. Interruptor global de pausa y niveles de autonomía por empresa y red (patrones 4 y 5).
6. Asistente de marca en pasos con puntaje de completitud y aviso de datos faltantes por tipo de pieza (patrón 6).
7. Tarjeta de pieza con copias por red y fila de acciones (patrón 7).
8. Bandeja con ícono de canal, no leídas y vistas guardadas, en una sola columna en móvil (patrón 8).
9. Costo y cuota visibles antes de generar, con modo económico y premium (patrón 9).
10. Cajón lateral de detalle de pieza con pestañas (Vista previa, Texto, Medios, Historial, Comentarios), a pantalla completa en móvil (patrón 12).

## 12. Datos adicionales no confirmados (segunda ronda)

- Cómo obtiene customermates los mensajes de LinkedIn, WhatsApp e Instagram en su nube (no documentado en lo que leí; el contenido de su página de integración de LinkedIn no estaba disponible).
- Texto vigente de las condiciones de LinkedIn sobre automatización y raspado, y de TikTok sobre automatización: lo afirmado sale de mi conocimiento general y no se volvió a consultar.
- Requisitos detallados de la auditoría de la Content Posting API de TikTok (más allá de que sin auditoría solo publica en privado, dato aportado por el líder).
- Qué datos y licencias reales tienen `macro-inc/macro`, `DjangoCRM/django-crm`, `Parra-Inc/open-assets`, `45ck/content-machine` y `LeeHueeng/store-screenshots` (solo metadatos de GitHub).
- Si las capturas de pantalla de Easel y customermates (material de promoción) están amparadas por la misma licencia que su código; por eso se guardan solo para estudio interno.
- Pantallas de HyperFrames Studio, Postiz, OpenMontage (Backlot) y OpenReel en uso real (solo se vio la pantalla vacía de OpenReel).
- Cómo se comportan en móvil las interfaces de Easel, openshorts, HotClip y trycompai/crm: las capturas son de escritorio.
- Los conteos de estrellas y fechas de esta ronda son los de la API o de las páginas de GitHub del 2026-11-26.

## 13. Fuentes adicionales (consultadas el 2026-11-26)

- https://github.com/ZJU-REAL/Easel (README y capturas `assets/readme/features/*`)
- https://github.com/trycompai/crm (README y capturas `docs/images/*`)
- https://github.com/customermates/customermates (README, `LICENSE.md`, capturas `public/captures/light/*-es.png`) y https://customermates.com/docs/licence-faq
- https://github.com/imFORZA/marketing-assets
- https://github.com/fabricio-entringer/linkedin-agent
- https://github.com/abhijayarora93/linkedin-crm-skill
- https://github.com/Linked-API/linkedin-cli
- https://github.com/pamelafox/personal-linkedin-agent
- https://github.com/mohammedelahmar/tiktok-agent
- Temas: https://github.com/topics/crm, /crm-system, /tiktok-automation-script, /marketing-assets, /marketing-management y /ai-marketing?l=html&o=desc&s=stars
- Capturas adicionales de https://github.com/mutonby/openshorts, https://github.com/xixihhhh/hotclip, https://github.com/yanstd888/threads-auto-poster, https://github.com/ghost1412/shortsflow y https://github.com/Augani/openreel-video
- Archivo de enlaces del dueño `/home/fastchat/staging_diseno/enlaces_extra.txt` (releído antes de cerrar: 14 enlaces más la línea de encabezado, que el líder cuenta como 15, todas atendidas arriba).

---

# Ampliación 3 (2026-11-26): Facebook y prospectos de anuncios

Mismas reglas: lectura por web, sin clonar ni ejecutar. Los datos del módulo de Perfex salen de su documentación pública en GitHub (los archivos `.md` de la guía). El código de ese módulo no está en el repositorio. Lo que digo del estado de `fastchat` sale del `CLAUDE.md` del proyecto y de lo que el líder comprobó con grep (no hay nada de `leadgen` ni `leads_retrieval`); no leí el código.

## 14. Prospectos de anuncios (Lead Ads)

### 14.1 El repositorio de themesic

| Dato | Resultado |
|---|---|
| URL | https://github.com/themesic/Facebook-Instagram-Leads-Integration-module-for-Perfex-CRM |
| Qué es de verdad | **Solo documentación** (guía tipo GitBook: `README.md`, `SUMMARY.md` y carpetas `getting-started`, `facebook-app-setup`, `module-configuration`, `lead-ads`, `troubleshooting`). El código del módulo no está publicado ahí |
| Licencia | El repositorio **no tiene archivo LICENSE** (el acceso a `/LICENSE` devuelve 404), así que no hay permiso de reutilizar sus textos. El módulo es **comercial**: la propia FAQ dice que es una compra única en CodeCanyon, con "código de compra" válido para **una sola instalación** de Perfex CRM |
| Stack | Módulo PHP para Perfex CRM (PHP 7.4 o superior, cURL, HTTPS obligatorio) |
| Versión y mantenimiento | Versión 2.0.0 en el README. Usa Graph API v19.0 según su FAQ (probablemente atrasada; usar la versión vigente al implementar) |
| Veredicto | **REFERENCIA de producto** (idea y flujo). **DESCARTAR** como código o dependencia: no es abierto y es de otro stack |

### 14.2 Cómo lo hace (según su guía)

1. **Una app de Meta por cliente.** Cada comprador crea su propia app de Meta (tipo "sin caso de uso"), copia App ID y App Secret al módulo y el módulo genera una URL de webhook (`https://<crm>/facebookleadsintegration/webhook`) y un *verify token*.
2. **Webhook.** En la app de Meta se agrega el producto Webhooks, objeto **Page**, se pega la URL y el token (Meta hace una verificación inicial por GET) y se suscribe **solo el evento `leadgen`**. La URL debe ser HTTPS.
3. **Conexión de páginas.** Botón "Conectar con Facebook": el administrador de la página autoriza y el módulo guarda el token de acceso. Permisos que pide: `pages_show_list`, `pages_read_engagement`, **`leads_retrieval`**, `pages_manage_ads`, `ads_management`. Luego se pulsa "Suscribir" por cada página (estado "Monitoreando"). Los prospectos de Instagram llegan por el **mismo webhook de la página** si la página está vinculada a una cuenta de Instagram Business.
4. **Recepción.** Al llegar un evento, el módulo consulta a Meta los datos del formulario y crea el prospecto. Verifica la firma `X-Hub-Signature-256`, valida CSRF en sus endpoints y hace el intercambio de token en el servidor (el App Secret no se expone en JavaScript).
5. **Mapeo de campos.** Mapeos por defecto: `full_name` (o `first_name` más `last_name`), `email`, `phone_number`, `company_name`, `street_address`, `city`, `state`, `country`, `zip_code`, `website`, `job_title` van a los campos equivalentes del prospecto. Las preguntas personalizadas del formulario (por ejemplo "presupuesto") se asignan a mano a descripción o a un campo personalizado.
6. **A qué entidad llega.** A un **Lead** de Perfex (su entidad de prospecto, antes de convertirse en cliente), con origen por defecto "Meta Leads" o "Facebook", estado inicial configurable (por ejemplo "Nuevo") y responsable. El responsable se define global y se puede sobrescribir **por página** (la página A a Alicia, la página B a Beto).
7. **Operación.** Detección de duplicados opcional (por correo), cola de reintentos automática para sincronizaciones fallidas, historial de sincronización (éxito, fallo, omitido), botón "probar conexión", botón "enviar prospecto de prueba" y notificación por correo al responsable. Asistente de configuración de 10 a 15 minutos.
8. **Limitación señalada:** Facebook e Instagram comparten origen; para distinguirlos hay que crear campañas separadas con etiquetas de origen distintas.

### 14.3 Lo que cambia para un SaaS como fastchat (importante)

La guía afirma que **no hace falta revisión de la app de Meta**, pero solo porque cada cliente usa su propia app, en modo de desarrollo y con sus propias páginas. La misma guía dice que **sí** se necesita revisión si se construye una plataforma SaaS que accede a datos de terceros. Ese es nuestro caso: una sola app de fastchat conectada a las páginas de muchas empresas. Lo que sigue es mi lectura de ese dato y de mi conocimiento general de Meta; **debe confirmarse en la documentación vigente de Meta antes de planificar plazos**:

- Verificación de negocio de la empresa dueña de la app y revisión de la app para acceso avanzado a los permisos de páginas y de prospectos (`leads_retrieval` y los de lectura de páginas).
- Política de privacidad, URL de eliminación de datos y casos de uso documentados con video.
- Plazo de revisión incierto (no lo puedo estimar). Conviene que no bloquee el resto del producto.
- Alternativa que no depende de la revisión: el modo "cada empresa crea su app" que usa themesic. Funciona, pero es difícil para el público objetivo (comunicadores y equipos de pauta) y multiplica la gestión de credenciales. Recomendación mía: app propia con revisión, y la ruta "app del cliente" solo como respaldo para clientes grandes.

### 14.4 Qué haría falta en fastchat

Hoy no existe nada de `leadgen` ni `leads_retrieval`. Piezas necesarias (propuesta; los nombres son orientativos):

| Pieza | Contenido |
|---|---|
| App de Meta y permisos | Una app de fastchat, verificación de negocio, revisión de permisos de páginas y prospectos, versión vigente de Graph API |
| Conexión por empresa | Inicio de sesión con Facebook por empresa (multiempresa, ver `fase_empresa.md`), lista de páginas, selección de páginas, **token de página cifrado**, estado de la conexión y **renovación o aviso de vencimiento** del token. Suscripción de la página a la app con el campo `leadgen` |
| Webhook | Ruta nueva para la app de Meta: GET de verificación (`hub.challenge` más token) y POST con validación de la firma `X-Hub-Signature-256` usando el App Secret. Responder 200 rápido y procesar aparte. **Resolver la empresa a partir del identificador de la página** (igual que los webhooks de WhatsApp resuelven la empresa) |
| Obtención del prospecto | El evento trae identificadores (según mi conocimiento: prospecto, formulario, página, anuncio y fecha, no los datos del formulario); con ellos se consulta Graph con el token de la página para obtener los campos. Guardar el payload crudo para auditoría |
| Modelo de datos | Página conectada (empresa, página, token, estado, responsable por defecto); formulario conocido (identificador, nombre, mapeo de campos); evento de prospecto (**identificador único de Meta para idempotencia**, estado, intentos, error, payload, empresa, enlace al contacto creado). Siguiendo las reglas del proyecto: heredan de `ModeloBase`, borrado lógico con `status` |
| Entidad de destino | Contacto de WhatsApp (teléfono normalizado) más, según configuración, una oportunidad en el embudo y/o un registro de `objetos/` con los datos de campaña (campaña, conjunto, anuncio, formulario). Etiqueta de origen "Meta Lead Ads". Los campos personalizados del formulario van al JSONB de `objetos/` |
| Mapeo de campos | Pantalla de mapeo por formulario con valores por defecto para los nombres estándar de Meta y campos personalizados. Ver el patrón de themesic (sección 14.2, punto 5) |
| Asignación | Reutilizar la cadena de asignación de asesores existente (`asignacion_asesores.md`), con una regla por página como la de themesic |
| Deduplicación | Por **teléfono normalizado** (más relevante que el correo en WhatsApp) y por el identificador de Meta para no procesar dos veces el mismo evento |
| Reintentos e historial | Tabla de eventos con estados y reintentos con arriendo (ver sección 2, cola con `skip_locked` y `cron_jobs/`); pantalla de historial con filtros y botón de reproceso |
| Prueba | Botón "probar conexión" y uso de la herramienta oficial de prueba de Lead Ads de Meta; prospecto de prueba que no genere mensajes reales |
| Automatización | Nuevo evento "prospecto recibido" para el motor de `automatizacion/` (evento, condiciones, acciones). Ejemplo: enviar una plantilla de WhatsApp de primer contacto, asignar asesor, crear tarea |
| Pantallas | Conexión de páginas (estado, "suscribir", conteo de prospectos recibidos), mapeo, historial. En móvil, tarjetas por página y tabla del historial convertida en lista |

Puntos que pesan en el producto:

- **Respuesta rápida por WhatsApp:** el valor para el público de pauta está en contactar al prospecto enseguida. Requiere plantilla aprobada de Meta y consentimiento del prospecto para recibir mensajes. El formulario debería incluir un texto de consentimiento claro; la ventana de 24 horas y las plantillas siguen las reglas ya documentadas en `conversaciones.md`.
- **Datos personales:** el prospecto entrega datos personales a través de un anuncio. Hay que definir plazos de retención, acceso por empresa y cumplimiento de la política de plataforma de Meta sobre el uso de datos de prospectos (no la verifiqué).
- **Cierre del ciclo con la pauta (idea mía, sin verificar):** devolver a Meta el estado del prospecto (calificado, ganado) con la API de conversiones permitiría optimizar campañas. Es una fase posterior.
- **Instagram:** según la guía de themesic llega por la misma página; confirmar en pruebas.

## 15. Tema `facebook-automation`: qué usa la API oficial y qué no

Revisé por la página web del tema los 15 repos más estrellados y leí el README de los más relevantes. Casi todo automatiza el navegador, crea cuentas falsas o infla métricas. Ninguno sirve para el producto.

| Repo | Cómo accede a Facebook | ¿Oficial? | Riesgo | Veredicto |
|---|---|---|---|---|
| [Hao0321/claude-skill-social-post](https://github.com/Hao0321/claude-skill-social-post) (MIT, 903 estrellas, un autor) | Skill para Codex o Claude Code que aprende la voz de la persona, planifica y redacta; **para comentarios en FB, IG y Threads controla un Chrome con la sesión iniciada** (interruptor de ejecución en vivo apagado por defecto; su README admite que la respuesta automática real en FB y Threads aún no está validada) | **No** | Automatizar el navegador con una sesión real incumple las condiciones de la plataforma y puede restringir la cuenta | **REFERENCIA** solo de patrones: permiso de un solo uso por envío, el texto aprobado se amarra por hash al envío, recibos de solo anexar, conciliación posterior, "libro de capacidades" que separa lo probado de lo no probado. Útil para la pantalla de aprobación y para evitar doble publicación |
| [Mahdi-hasan-shuvo/facebook-automation-python](https://github.com/Mahdi-hasan-shuvo/facebook-automation-python) (37) | Selenium con usuario y contraseña | **No** | Bloqueo de cuenta; guarda credenciales | **DESCARTAR** |
| [RootDev4/Facebook-Toolkit](https://github.com/RootDev4/Facebook-Toolkit) (29) | Script de usuario (Tampermonkey) dentro del navegador | **No** | Mismo riesgo | **DESCARTAR** |
| [mohamed-ladjal-AI/auto_facebook_creator_v2](https://github.com/mohamed-ladjal-AI/auto_facebook_creator_v2) (23) | Crea **cuentas de Facebook falsas** con perfiles aleatorios usando Tor y Selenium | **No** | Fabricación de cuentas, contraria a las reglas y de uso abusivo | **DESCARTAR** |
| [CuttlefishAppreciate/facebook-reporting-bot](https://github.com/CuttlefishAppreciate/facebook-reporting-bot) (40) y [Sevenstre/facebook-auto-reporter](https://github.com/Sevenstre/facebook-auto-reporter) (20) | Reportes masivos automatizados (el primero se anuncia con un canal de Telegram) | **No** | Abuso de la herramienta de denuncias y posible acoso | **DESCARTAR** |
| [dhohirpradana/Facebook-Auto-Share-Private / Public](https://github.com/dhohirpradana/Facebook-Auto-Share-Public) (22 y 17) | Aumenta compartidos con cuentas auxiliares ("tumbal") | **No** | Métricas falsas y cuentas de sacrificio | **DESCARTAR** |
| [vonhatminh/FaceBook_Group_AutoPoster_Pro](https://github.com/vonhatminh/FaceBook_Group_AutoPoster_Pro) (8) | Aplicación de Windows con gestión de licencia que publica en grupos | Sin evidencia de API oficial | Publicar en grupos automatizado es la práctica más sancionada | **DESCARTAR** |
| [phuyalgaurav/facebook-auto-post](https://github.com/phuyalgaurav/facebook-auto-post) (12, MIT) | **Graph API con token de página** (la vía oficial) para publicar imágenes tomadas de Reddit | Sí | La fuente de imágenes (copias de Reddit) plantea derechos de autor | **REFERENCIA mínima** (confirma que la publicación en páginas es por token de página); no copiar la fuente de contenido |
| [naqashafzal/AI-Content-Studio](https://github.com/naqashafzal/AI-Content-Studio) | Ya evaluado antes | | LICENSE con clave de prueba | **DESCARTAR** |
| `krishjaat995/SMM-Panel-Bulk-Action-Bot`, `amirskhan/facebook-activity-bot`, `Mr-SxR/SxR-File-Dump_open-source`, `nova360-ai/nova360-full-version` | No leídos; los nombres sugieren acciones masivas, actividad automática o volcados de archivos | Sin verificar | Alto por el nombre | **DESCARTAR** sin leer (no vale el riesgo) |

**Conclusión:** la única vía oficial vista es publicar con token de página mediante Graph API; el resto automatiza el navegador, usa contraseñas o cookies, fabrica cuentas o infla métricas. Todo eso incumple las condiciones de Meta y puede causar restricción de la cuenta o de la página del cliente. Para fastchat: solo APIs oficiales, y los prospectos de anuncios por el webhook `leadgen` como en la sección 14.

## 16. Datos adicionales no confirmados (tercera ronda)

- Licencia exacta del módulo de themesic: solo sé que es una venta de CodeCanyon con un código por instalación y que el repositorio no tiene LICENSE; no vi los términos de CodeCanyon.
- Cómo se comporta el módulo en el código (solo leí la guía). Por ejemplo, qué campos devuelve exactamente Meta en el evento y cuántos reintentos hace.
- Requisitos y plazos vigentes de la verificación de negocio y la revisión de app de Meta para `leads_retrieval`; nombre exacto de los permisos y niveles de acceso hoy.
- Vigencia y renovación de los tokens de página.
- Reglas de Meta sobre la API de conversiones para estados de prospectos.
- Si Instagram Lead Ads entra por el mismo webhook de la página en la versión actual de Graph.
- No leí los README de 4 repos del tema `facebook-automation` (listados arriba) ni su licencia.
- El conteo de estrellas es el que mostró la página del tema el 2026-11-26.

## 17. Fuentes adicionales (consultadas el 2026-11-26)

- https://github.com/themesic/Facebook-Instagram-Leads-Integration-module-for-Perfex-CRM (`README.md`, `SUMMARY.md`, `getting-started/requirements.md`, `facebook-app-setup/*`, `module-configuration/*`, `lead-ads/*`, `troubleshooting/*`)
- https://github.com/topics/facebook-automation y los repos listados en la sección 15
