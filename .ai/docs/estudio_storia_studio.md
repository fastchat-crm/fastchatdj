# Estudio: Storia Studio y su encaje en MensajerIA

Fecha: 28-nov-2026. Repositorio estudiado: github.com/Mairon31/storia_studio, rama por defecto, commit d616e29 (27-nov-2026), versión 0.2.1.
Alcance: solo lectura. No se ejecutó nada del repositorio, no se instalaron dependencias y no se contactó al autor ni se interactuó con GitHub.
Las citas `repo/...` son rutas dentro del repositorio clonado. Las citas sin prefijo `repo/` son de MensajerIA o de documentos internos.

---

## (a) Respuesta corta para el dueño

- Storia Studio es un editor de video de escritorio para una sola persona. Saca un MP4 animado con voz, subtítulos y música libre en una carpeta local.
- No escribe guiones, no genera imágenes ni clips con IA y no publica en redes. La "IA" es un agente externo (Claude, ChatGPT…) que lo maneja por MCP.
- No se puede meter en MensajerIA. La licencia es propietaria. Prohíbe usarlo en un negocio, integrarlo en un producto, ofrecerlo como servicio y hacer derivados. Para el uso comercial no prevé ningún permiso.
- La licencia también prohíbe pasarlo a asistentes de IA. Este estudio se hizo con IA, así que conviene borrar la copia local y no seguir analizándolo.
- Lo útil para nosotros es el resultado: reels 9:16 con texto, música y voz como borrador en el Planificador. Eso ya está diseñado por nuestra cuenta (planificador_ia.md §5), antes de conocer Storia.
- Recomendación: construirlo nosotros con ffmpeg en el servidor (camino A, unos 0,06 a 0,40 USD por reel de 30 s). Clips generados por API (camino C) quedan como extra opcional.
- Primer lote: reel de 20 a 30 s con imágenes de la marca, texto animado y música, sin voz, que queda en borrador para aprobarlo a mano.
- Antes, el dueño decide: borrar la copia de Storia, qué voz usar y si autoriza la migración de video.

---

## (b) Qué es y qué hace

| Aspecto | Hecho | Evidencia |
|---|---|---|
| Tipo | Editor de video no lineal de escritorio. Corre en local en Windows, macOS y Linux. Apunta a contenido narrativo o educativo, Shorts/Reels y animación 2D o retro. | repo/README.md:7 y :41; repo/docs/getting-started.md:7-11 |
| Punto de partida | Un proyecto (project.json) armado en el editor o por un agente MCP. No hay flujo "tema → guion automático" ni edición de un video crudo grabado. La herramienta MCP `direct_and_assemble_video` arma el video, pero con los parámetros que manda el agente. | repo/docs/architecture.md:7; repo/docs/mcp-and-remote.md:3; repo/apps/mcp/src/server.ts:1238 |
| IA | No trae modelo de lenguaje. Un cliente MCP externo lo dirige con 68 herramientas, por stdio o HTTP /mcp con OAuth 2.1. | repo/apps/mcp/src/server.ts (68 llamadas a server.tool, la primera en :345); repo/docs/mcp-and-remote.md:3-33 |
| Voz | TTS sin conexión (Piper, Kokoro-82M; SAPI solo en Windows) o en la nube con clave (ElevenLabs, OpenAI). | repo/README.md:50; repo/apps/server/src/tts.ts:22-25 y :814-818 |
| Subtítulos | faster-whisper sin conexión. 36 presets estilo CapCut/Reels con karaoke palabra por palabra. Importa SRT y VTT. | repo/README.md:50; repo/docs/architecture.md:31 |
| Recursos | Imágenes, iconos, música y efectos de librerías libres sin clave (Openverse, Iconify, Wikimedia, Internet Archive, OpenMoji). Créditos en credits.txt. No genera imágenes ni clips con IA. | repo/README.md:52; repo/docs/architecture.md:32; repo/apps/server/src/libraries.ts:996-1001 y :1959 |
| Estilos y efectos | 23 estilos de animación, 40 transiciones con efectos de sonido y 49 efectos temporales. | repo/README.md:48; repo/docs/architecture.md:16 y :31 |
| Salida | Vista previa 9:16, 16:9 y 1:1 hasta 4K. MP4 con Chromium sin interfaz y FFmpeg. Audio a -16 LUFS. | repo/README.md:47 y :51; repo/docs/architecture.md:33 |
| Resultado | Un MP4 en la carpeta local de proyectos. No hay llamadas a APIs de redes sociales. "tiktok" solo es un modo de cortar subtítulos. | repo/docs/getting-started.md:79; repo/apps/server/src/app.ts:1309 |
| Madurez | Un solo commit y un solo autor. Versión 0.2.1 (server y schema en 0.1.0). Solo la etiqueta "nightly". Sin proyectos de ejemplo versionados. | git log; git tag; repo/package.json; repo/projects/.gitkeep y repo/models/.gitkeep |

---

## (c) Cómo está hecho y qué necesita

**Arquitectura**
- App de escritorio Tauri v2 (Rust). Arranca un servidor Node incluido (Fastify, puerto 4310) y muestra un editor web React 19 + Vite. Evidencia: repo/apps/desktop/src-tauri/Cargo.toml:15-21 y :26; repo/apps/desktop/src-tauri/tauri.conf.json:44-45; repo/apps/desktop/src-tauri/src/runtime.rs:19 y :186.
- Monorepo pnpm 11 con Node >= 22: schema (Zod), renderer (PixiJS v8/WebGL2), studio, server, mcp y desktop. Evidencia: repo/package.json:7-9; repo/docs/architecture.md:5-12.
- No depende de Remotion. Algunos archivos llevan ese nombre, pero el paquete no está en ningún package.json ni en el lockfile. Evidencia: repo/packages/renderer/src/remotionShapes.ts:5-7; búsqueda en repo/pnpm-lock.yaml con 0 coincidencias.
- Render: abre varias páginas de Chromium sin interfaz en /render, captura cada fotograma y FFmpeg lo codifica. Evidencia: repo/apps/server/src/exporter.ts:397-412.
- Codificación: NVENC si hay GPU NVIDIA; si no, libx264 o libx265 en CPU. La GPU solo acelera la codificación. Evidencia: repo/apps/server/src/ffmpegBuilder.ts:28-54.
- Sin GPU, Chromium usa WebGL por software (SwiftShader). Además arranca con `--no-sandbox` y `--disable-setuid-sandbox`. Evidencia: repo/apps/server/src/chromium.ts:98-111 y :103-104.
- Workers por defecto: la mitad de los núcleos, con un máximo de 4. Evidencia: repo/apps/server/src/exporter.ts:103.

**Requisitos**
- Node >= 22, FFmpeg en el PATH y Chromium de Playwright. Python 3.10+ opcional para faster-whisper, Piper y Kokoro. Evidencia: repo/docs/getting-started.md:13-18.
- No fija mínimos de RAM, disco ni GPU. Los modelos locales superan 600 MB. Evidencia: repo/.gitignore:31; repo/scripts/doctor.mjs:37-38.
- faster-whisper corre en CPU (int8, modelo "small"). Evidencia: repo/scripts/transcribe_audio.py:86 y :100-102.
- Claves opcionales: ElevenLabs u OpenAI para voz, ngrok o Cloudflare para acceso remoto. Las librerías de recursos no piden clave. Evidencia: repo/docs/mcp-and-remote.md:29-33; repo/docs/getting-started.md:82.

**Automatización**
- 98 rutas HTTP y 1 WebSocket. Ejemplos: crear proyecto, aplicar operaciones, exportar, consultar exportación, ensamblar con el director y generar voz. Evidencia: repo/apps/server/src/app.ts:772, :853, :1170, :1191, :2398, :4245 y :4792.
- CLI de exportación y formato project.json validado con Zod y versionado. Evidencia: repo/apps/server/src/cliExport.ts:15-47; repo/apps/server/src/storage.ts:41, :95 y :104; repo/packages/schema/src/project.ts:826-827.

**Riesgos para uso en servidor**
- Las peticiones locales a /api no se autentican. Las IP privadas de la LAN tampoco. No hay usuarios ni empresas. Un servidor en red privada quedaría abierto. Evidencia: repo/apps/server/src/app.ts:478-481 y :505-506; repo/apps/server/src/secretVault.ts:209-224.
- Actualizador automático que descarga y ejecuta instaladores desde GitHub. La comprobación SHA-256 se salta si el hash viene vacío, y con la API de GitHub de respaldo siempre viene vacío. No hay firma. Esto contradice lo que prometen README.md:62 y docs/releases-and-updates.md:22. Evidencia: repo/apps/server/src/updater.ts:346, :353 y :849; repo/apps/desktop/src-tauri/tauri.conf.json sin updater ni pubkey.
- Descarga ngrok y cloudflared ("latest") sin hash y hace `pip install --user` sin fijar versión. Evidencia: repo/apps/server/src/connectivity.ts:671-701 y :719-722; repo/apps/server/src/tts.ts:756.
- La ventana Tauri no tiene política de seguridad de contenido (`csp: null`). Evidencia: repo/apps/desktop/src-tauri/tauri.conf.json:25.
- Pruebas: 22 archivos y 83 llamadas it/test para unas 75.000 líneas. El CI solo corre las de schema y renderer. Evidencia: repo/.github/workflows/ci.yml:41-44.
- No se vio telemetría. Conecta con GitHub del autor, Google Fonts, huggingface.co, bin.equinox.io (ngrok), las librerías de recursos y ElevenLabs u OpenAI si se configuran. Evidencia: repo/apps/server/src/updater.ts:114-115; repo/apps/studio/src/lib/fonts.ts:82; repo/apps/server/src/tts.ts:25.

**Contexto de MensajerIA**
- Es un servidor Django 4.2 en Python. Ya usa ffmpeg y openai-whisper (modelo base) para audios de WhatsApp. No tiene motor de video. Evidencia: requirements (Django==4.2.15); whatsapp/transcribe_whatsapp_audio.py:10-11, :46 y :58.
- El host tiene 4 núcleos, 15 GB de RAM, sin GPU NVIDIA, ffmpeg 6.1.1 y Node v23.11.0. Evidencia: nproc, free, ausencia de nvidia-smi, ffmpeg -version, node -v.

---

## (d) Licencia: qué se puede y qué no

Se leyó repo/LICENSE.md completa. Es propietaria, "All Rights Reserved", titular Mairon Mayorga, 2026 (repo/LICENSE.md:1-4). Ningún package.json declara otra licencia.

**Se puede**
- Usarlo con fines personales, educativos o de evaluación no comercial. Evidencia: repo/LICENSE.md:8, :20-24.
- Vender o monetizar los videos creados con él, si no incluyen nada del programa. Evidencia: repo/LICENSE.md:28-37 y :86-98.
- Matiz: ese permiso habla de contenido "personally created by the user", y la sección 5 prohíbe que el programa se use "in a revenue-generating business" (repo/LICENSE.md:82). Que una empresa lo use para hacer sus videos de marketing es dudoso.

**No se puede**
- Modificar, traducir, hacer ingeniería inversa, "analizar", hacer forks o derivados, copiar o redistribuir. Evidencia: repo/LICENSE.md:43-49 y :61-67.
- Incluirlo en un producto, plataforma, API o plugin comercial, u ofrecerlo como SaaS. Evidencia: repo/LICENSE.md:51-53 y :69-84. Integrarlo en MensajerIA, como módulo, servicio interno o llamándolo por API, queda descartado.
- Desarrollar software competidor basado en sus conceptos o replicar sus funciones. Evidencia: repo/LICENSE.md:59, :137-141 y :167-168. Que esto se pueda hacer cumplir es dudoso, porque el derecho de autor no suele proteger ideas. Es una opinión general, no un dictamen legal. Lo prudente es no usar Storia como referencia.
- Entregarlo a asistentes de código, LLM o herramientas de análisis automático. Entre los fines prohibidos están "Competitive analysis" y "AI-assisted implementation". Quien lo procese queda "notificado". Evidencia: repo/LICENSE.md:116-117, :123, :145 y :215. Este estudio se hizo con agentes de IA sobre una copia clonada y se leyó código de apps/. Eso choca con la letra de la cláusula 7(b).

**Permiso escrito**
- El "prior written permission" solo aparece en la sección 4 (derivados, repo/LICENSE.md:65) y en la 8 (replicar funciones, :141).
- Las restricciones 3(a)-(i), la sección 5 (uso comercial) y la sección 7 (IA) no prevén ninguna excepción. Una licencia comercial sería un contrato aparte que el texto no contempla.
- La licencia no da correo ni proceso de contacto. Fija la ley de la jurisdicción del titular sin decir cuál. Evidencia: repo/LICENSE.md:211-213.

**Consecuencia del incumplimiento**
- La licencia termina sola, hay que destruir las copias y el autor se reserva acciones civiles o penales. Evidencia: repo/LICENSE.md:189 y :195-199.

**Dependencias abiertas**
- Sus piezas base son abiertas: fastify, zod, React, PixiJS, Tauri, playwright-core, el SDK de MCP y FFmpeg. Las licencias (MIT, Apache-2.0, ISC; FFmpeg LGPL o GPL) salen de conocimiento general y no se verificaron por URL. MensajerIA puede usar estas piezas por su cuenta sin tocar Storia. Evidencia de las dependencias: repo/apps/server/package.json:17-22; repo/apps/studio/package.json:15-28; repo/apps/mcp/package.json:18-20; repo/apps/desktop/src-tauri/Cargo.toml:25-32.

---

## (e) Para qué nos serviría

Lo útil para un equipo de marketing no es el programa, sino el resultado:
- Reel 9:16 de 15 a 30 s con imágenes de la marca, texto animado, música y voz.
- Historia en video de IG o FB a partir de la misma pieza.
- Video corto de una promoción armado desde el guion del Redactor (gancho, desarrollo y cierre).
- Subtítulos automáticos sobre un video propio del cliente.
- Versión 16:9 para YouTube y Facebook.
- Todo como borrador con vista previa en el Planificador.

Evidencia: /home/fastchat/staging_diseno/propuestas/crear_contenido_diseno.md:50-51 y :128-132; /home/fastchat/staging_diseno/propuestas/planificador_ia.md:272-320.

Storia no aporta lo que más falta: guiones, imágenes o clips con IA y publicación en redes (sección b).

**Nuestro plan ya existe y no viene de Storia.** planificador_ia.md §5 define el video por plantilla con ffmpeg del servidor: guion JSON aprobado, imágenes 1080×1920, voz, subtítulos .ass con faster-whisper, música con sidechaincompress, H.264 a 30 fps y una cola TrabajoVideo con cron y flock. El archivo es del 27-nov-2026 17:24 -0500. El commit de Storia es de las 19:06 -0500 del mismo día. La palabra "Storia" no aparece en propuestas/ ni en investigacion/. Evidencia: planificador_ia.md:272-330; stat del archivo; grep -w.

**Medición ya hecha en el servidor:** un video de 14,5 s a 1080×1920, con zoom, fundidos, subtítulos quemados y audio, tardó 13,1 s con nice 19. Usó 1,6 núcleos y unos 465 MB. Hay faster-whisper 1.2.1. Piper está instalado (piper-tts 1.4.2) pero sin voz. Huey no está instalado. Evidencia: planificador_ia.md:276-282 y :312-316.

**Estado actual de MensajerIA:**
- PublicacionProgramada ya tiene el tipo "reel". Evidencia: whatsapp/models.py:3695 y :3702.
- El Planificador solo publica feed e historias con imagen; "reel" no aparece en el publicador. Evidencia: whatsapp/planificador.py:49-51; whatsapp/planificador_publicar.py.
- meta/instagram.py solo lee reels de la página de Facebook. Evidencia: meta/instagram.py:698-701.
- MiniMax no es proveedor de ApiKeyIA; las funciones de clave son "general" e "imagenes". Evidencia: crm/models.py:991-999; crm/claves_defecto.py:25-27.

---

## (f) Tres caminos comparados

| | A. Construir lo nuestro con ffmpeg | B. Acuerdo con el autor de Storia | C. Clips de video por API |
|---|---|---|---|
| Qué entrega | MP4 9:16 o 16:9 de 15 a 30 s con imágenes, texto animado, subtítulos, música y voz opcional, como borrador | En teoría, licencia comercial o integración | Clips generados de 4 a 15 s por escena, unidos con ffmpeg |
| Viabilidad legal | Sin problema si no se usa Storia como referencia | La licencia no prevé licencia comercial ni da contacto (repo/LICENSE.md:65, :141, :211-213) | Revisar términos de reventa en SaaS de cada proveedor (no confirmado) |
| Encaje técnico | Alto: ffmpeg y faster-whisper ya están en el host | Bajo: escritorio, Node aparte, sin usuarios ni empresas, API abierta en local y LAN, actualizador sin firma | Alto: solo descarga y unión |
| Esfuerzo | Unos 4 lotes pequeños (estimación) | Negociación más varios lotes de adaptación | 1 a 2 lotes sobre A |
| Carga en el servidor | Unos 1,6 núcleos durante 1 a 1,5 min por video de 30 s, de uno en uno (estimación) | Render por software en CPU, previsiblemente lento (no medido) | Casi nula |
| Costo por 30 s | 0,06 a 0,40 USD; casi 0 con imágenes propias y sin voz | No confirmado | 1,20 USD (MiniMax H3-Lite 768P), 2,40 (H3 768P), unos 3,78 (Kling 3.0 con audio) |
| Riesgos | Calidad de plantilla, licencias de música y voz, CPU compartida con el sitio (se mitiga con nice y flock) | Legal, seguridad, madurez (1 commit, v0.2.1) | Resultado variable (manos, texto, marca), esperas, URLs que caducan en 24 a 48 h |

**Detalle de costos del camino A (reel de 30 s).** 5 imágenes con MiniMax image-01 cuestan unos 0,018 USD (0,0035 cada una). Con H3-Image, de 0,10 a 0,35 USD. Unos 450 caracteres de voz con speech-2.8-hd cuestan unos 0,045 USD (turbo, unos 0,027). La alternativa de la propuesta es Azure, unos 0,0075 USD por 30 s. El conteo de 450 caracteres es una estimación. Evidencia: https://platform.minimax.io/document/pricing (consultado el 28-nov-2026); /home/fastchat/staging_diseno/propuestas/proveedor_minimax.md:41; planificador_ia.md:288.

**Detalle del camino C.** Precios de MiniMax por segundo: H3 0,08 USD a 768P y 0,13 a 2K; H3-Highspeed 0,06 a 768P y 0,04 a 480P; H3-Lite 0,04 a 768P y 0,025 a 480P. La API de música de MiniMax está cerrada a usuarios nuevos desde el 20-ago-2026. Evidencia: https://platform.minimax.io/document/pricing. Duración por clip y Kling: /home/fastchat/staging_diseno/investigacion/video_ia_informe_subagente_20261127.md:9 y :12. Para armar con plantillas sin generar clips, Shotstack cuesta 0,05 a 0,20 USD por minuto renderizado (https://shotstack.io/pricing/).

---

## (g) Recomendación y primer lote

**Recomendación:** camino A como base. Camino C como extra opcional más adelante, por ejemplo un clip generado para la escena de gancho. Descartar B. No usar Storia como referencia.

**Lotes del camino A** (según planificador_ia.md:286-330 y crear_contenido_diseno.md:141):
- A1: reel con imágenes y música, sin voz. Sin migración nueva si se reutiliza lo existente (por confirmar).
- A2: campo de video y cola TrabajoVideo, con migración B2-3 (formato, duracion_seg y video).
- A3: voz y subtítulos.
- A4: publicar el reel en IG y FB.

**Primer lote demostrable (A1):**
- Reel 9:16 de 20 a 30 s a partir de una pieza del Planificador.
- 3 a 5 imágenes de la marca con zoom suave y fundidos.
- Texto animado con el gancho y el cierre en los colores de la marca.
- Una pista de música con licencia propia. Sin voz.
- Se arma con ffmpeg en segundo plano, con nice y flock.
- Queda como borrador con vista previa y el aviso "esto es lo que pasará". No se publica sin aprobación humana.
- El cliente no ve claves, modelos ni costos.
- No se toca producción hasta que el dueño lo apruebe.

---

## (h) Decisiones del dueño

a) Borrar la copia local de Storia y no seguir analizándola, por la cláusula 7 (repo/LICENSE.md:116-123 y :195-199). La copia está en /tmp/claude-0/-home-fastchat/913182bc-9e8f-4589-994d-65240b474cba/scratchpad/externo_storia/repo. Pedir permiso al autor no tiene vía prevista para el uso comercial: las secciones 3 y 5 no tienen excepción.
b) Aprobar el camino A y el primer lote sin voz.
c) Qué voz para los clientes: MiniMax T2A, Azure (hay que crear el recurso) o Piper solo para pruebas internas.
d) Autorizar la migración de video B2-3 (formato, duracion_seg y archivo de video) y la cola TrabajoVideo.
e) De dónde sale la música con licencia (biblioteca propia), porque la música de MiniMax está cerrada a usuarios nuevos.
f) Si se permiten clips generados (camino C) y con qué tope de costo por plan.
g) Prioridad de publicar reels en IG y FB, que hoy no existe en el Planificador.

---

## (i) Lo no confirmado

- Rendimiento de Storia en nuestro servidor (4 núcleos, sin GPU). Es una deducción de repo/apps/server/src/chromium.ts:98-111, exporter.ts:103 y :268 (motion blur de 1 a 16 muestras). El repositorio no publica mediciones y no se ejecutó.
- Si las 68 herramientas MCP funcionan. Existen en el código, pero no se probaron.
- El cifrado de claves con AES-256-GCM. Lo afirma repo/SECURITY.md:7; repo/apps/server/src/secretVault.ts no se auditó.
- Las licencias de las dependencias abiertas (MIT, Apache-2.0, ISC) y que piper-tts reciente sea GPL-3.0. Salen de conocimiento general, sin URL verificada. Usar piper-tts en el servidor sin distribuirlo no activaría la GPL (opinión general).
- Que las cláusulas sobre ideas y funciones (repo/LICENSE.md:59, :137-141) se puedan hacer cumplir. Es una opinión, no un dictamen legal.
- Si una empresa puede usar la app de escritorio para hacer sus videos de marketing. La sección 5 (repo/LICENSE.md:82) lo pone en duda.
- Que MiniMax tenga voces en español latino.
- Que Shotstack o MiniMax permitan incrustar o revender su servicio dentro de un SaaS.
- Que A1 no necesite migración nueva.
- Esfuerzo, carga y costos de los caminos: son estimaciones.
- La duración de 4 a 15 s por clip y el costo de Kling salen solo del informe local, no de la página oficial.
