# Metodología de contenido con IA: validación y traducción a diseño de producto

> Fecha de consulta de todas las fuentes: **2026-11-26**. Idioma: español neutro.
> Alcance: investigación y diseño. No hay código ni textos finales de prompts.
> Las páginas de terceros se leyeron como DATO. Ninguna traía instrucciones dirigidas a asistentes de IA (único hallazgo parecido: la casilla "Asistente de IA" en la caja comercial de smmteam.pro, que es publicidad de su producto, no una instrucción).
> Ninguna consulta externa incluyó datos del dueño ni del proyecto (solo se descargaron URL públicas con un agente de usuario genérico).

## Resumen ejecutivo

- **Se sostiene:** el esqueleto de cinco etapas (estrategia/voz, ideación por lotes, borrador asistido, revisión humana, medición) coincide en todas las fuentes que cargaron. La revisión humana y el etiquetado de contenido hecho con IA además están **exigidos por las plataformas**, no solo recomendados.
- **No se sostiene (o no se puede confirmar):** las cifras concretas del resumen ("5 a 10 ganchos por idea", "guiones de 15 a 60 segundos") **no aparecen en ninguna fuente leída**. Las cuatro métricas de la etapa 5 (retención, guardados, compartidos, clics) **no están completas en ninguna red** vía API.
- **Sesgo:** las 7 páginas que cargaron las publica una agencia o un proveedor que vende servicios o un producto. Ninguna cita estudios ni datos medibles de rendimiento. Son opinión de oficio, útil como estructura, no como evidencia.
- **Riesgo de producto más serio detectado:** las reglas de TikTok para su API de publicación declaran "no aceptable" una herramienta para subir contenido a cuentas que gestiona uno mismo o su equipo, y exigen auditoría para que lo publicado no quede privado. Afecta directamente al modelo agencia/comunicador de fastchat.

---

## Parte 1. Validación de las fuentes

### 1.1 Tabla por fuente

| # | Fuente | Quién publica y qué vende (sesgo) | Fecha visible | Qué afirma de verdad | ¿Respalda la etapa para la que la cita el resumen? |
|---|---|---|---|---|---|
| 1 | titular.com (blog) | Agencia de marketing/comunicación (autoría: Camila Aschettino). Cierra con "podemos ayudarte a definir el enfoque". Vende servicios. | 16/01/26 | La IA no define estrategia, público ni tono. Usarla para primer borrador, no texto final; mejorar textos existentes; generar ideas y ángulos; SEO sin sobrecargar; mantener voz humana; errores: publicar sin editar, prompts vagos. | **Etapas 1, 3 y 4: sí** (voz, primer borrador, edición humana). Etapa 2: solo "ideas y títulos alternativos", sin cifras. Etapa 5: **no** la trata. |
| 2 | bimsoluciones.com | Agencia de diseño web y e-commerce ("Cotizar mi web"). Artículo de 2023 actualizado oct-2026. | Actualizado 12/10/2026 (original abr-2023) | Diez consejos de redacción de prompts: propósito, público, lenguaje claro, palabras clave, preguntas específicas, ejemplos de estilo, canal e idioma, iterar variantes. Dice que la IA puede analizar datos para hallar los titulares/imágenes más efectivos (afirmación genérica, sin dato). | **Etapa 1 (insumos del prompt): sí.** Etapa 5: solo la frase genérica sobre analizar datos, sin métricas. No habla de calendario por red ni de video. Contiene definiciones copiadas de ChatGPT (dato de relleno). |
| 3 | aurorayazilim.com | Agencia de software y gestión de redes de Turquía, vende "gestión de redes sociales". Autoría no visible. | Sin fecha visible | Es la más cercana al resumen: guía de voz de marca de una página con ejemplos reales (3 publicaciones que gustan y 1 que no), palabras que se usan y que nunca se usan, tuteo/usted, emojis, longitud; calendario en tabla (fecha, formato, tema, descripción, CTA); aprobación humana de todo; resúmenes de comentarios; quitar datos personales antes de pegar texto en la IA; riesgos: etiquetado, derechos de autor y de personalidad, imágenes que exageran el producto; flujo semanal (lunes: resumir resultados). Dice que decisión de publicar, comunidad y **gestión de crisis** quedan en manos humanas. | **Etapas 1, 2, 4: sí, con detalle.** Etapa 3: imágenes y borradores, sin cifras de video. Etapa 5: solo "resumir resultados de la semana"; **no nombra retención, guardados ni clics**. Es la fuente que más respalda lo que falta (parte 4). |
| 4 | smmteam.pro | **Vende una plataforma de gestión de redes** (caja final "Probar SMM Team gratis": plan de contenidos, asistente de IA, editor, publicación automática). Competidor directo de la idea de fastchat: sesgo comercial fuerte. | Sin fecha visible | Flujo "Idea → Investigación → Plan → Borrador → Edición → Diseño → Adaptación → Publicación → Análisis → Nuevas ideas"; un artículo se transforma en LinkedIn, hilo de Threads, carrusel, guion de Reels/TikTok, descripción de Shorts; tabla de herramientas (ChatGPT, Claude, Midjourney, Veo, Kling, Runway, Canva AI, ElevenLabs); lista de lo que no se debe delegar (estrategia, posicionamiento, publicar sin revisión, estadísticas sin verificar). | **Etapa 3 (adaptar por canal, guiones): sí en el concepto.** Etapa 5: menciona analizar alcance, comentarios, "formatos más guardados" y reutilizar, **sin decir de dónde salen los datos**. No da duraciones de guion. |
| 5 | themediapower.com | Agencia de marketing/IA (autor: Head de IA de la propia agencia). Vende servicios. | 15/07/2026 | Definir objetivo, red, audiencia, tono y formato antes de usar IA; partir de contexto real; usar IA para idear (pide "20 ideas"), generar títulos y ganchos; adaptar (carrusel de 7 slides, post LinkedIn, guion corto, story con CTA, hook TikTok); revisar tono, naturalidad, veracidad. | **Etapas 1, 2, 3: sí.** Habla de ganchos pero **no da "5 a 10"** (el único número es "20 ideas"). Etapa 5: no la desarrolla en lo leído. |
| 6 | bilnea.com | Agencia de social media ("somos una agencia ... cuentas con nosotros"). Artículo de listado de herramientas (Canva, OpusClip, Metricool, ChatGPT, Gemini, Claude, ManyChat, Mention, Notion, Zapier). Puede contener enlaces comerciales no declarados (no verificado). | 12/03/2026 | Lista de herramientas y beneficios generales (ahorro de tiempo, productividad, análisis). Sin pasos metodológicos ni datos. | **Ninguna etapa de forma sustantiva.** Útil solo como panorama de competencia/integraciones (Metricool, ManyChat). Afirmaciones como "IA para Instagram gratis" son SEO, no contenido. |
| 7 | latevaweb.com | Agencia (La Teva Web). Autoría: especialista de redes de la agencia. | 23/07/2025 | Beneficios (tiempo, ideas, calendarios), herramientas (ChatGPT, Jasper, Copy.ai, Canva Magic Write, Lately, Predis.ai, Metricool) y límites: revisión humana, riesgo de contenido frío. | **Etapas 2 y 3: de forma genérica.** Sin cifras ni método. Menciona Metricool como "mejores horas para publicar" (afirmación del proveedor, no verificada). |
| 8 | reddit.com/r/SocialMediaManagers (hilo 1s33wvd) | Foro de usuarios. | n/d | **No se pudo leer: HTTP 403** (también con `.json` y `old.reddit.com`). | **No evaluado.** No se supone su contenido. |
| 9 | YouTube O9CnVe0L6r0 | Canal "SocialGest" (app de gestión; vende producto). Título: "Aprende a crear contenidos con IA: Publicación única". | n/d | **Contenido no obtenido** (la página devolvió 429; solo se obtuvo título y canal por oEmbed). | **No evaluado.** |
| 10 | YouTube 4OB_knrVCp8 | Canal "Cómo usar Apps". Título: "411-Guía Estratégica para Crecimiento en Redes Sociales con IA". | n/d | Contenido no obtenido (429). | **No evaluado.** |
| 11 | YouTube ywYFm1oBMxs | Canal "AulaSimple". Título: "Cómo automatizar tus Redes con IA: No vuelvas a publicar a mano". | n/d | Contenido no obtenido (429). El título sugiere publicación automática; **no se asume más**. | **No evaluado.** |
| 12 | YouTube hupLoqXWrvg | Canal "Cómo usar Apps". Título: "728-7 formas de crear contenido con IA que todavía funcionan". | n/d | Contenido no obtenido (429). | **No evaluado.** |
| 13 | YouTube JXrrvWwkmuk | Canal "Cómo usar Apps". Título: "698-Cómo Usar la IA para Crear Contenido y Construir una Agencia de Una Sola Persona". | n/d | Contenido no obtenido (429). | **No evaluado.** |

### 1.2 Lo que el resumen le atribuye y las fuentes NO dicen

| Atribución del resumen | Qué se encontró |
|---|---|
| "De 5 a 10 ganchos por idea" | Ninguna fuente da ese rango. Media Power pide "20 ideas" y "títulos y ganchos"; Titular habla de "títulos alternativos". El rango es una **convención del resumen**, no un hallazgo. |
| "Guiones de 15 a 60 segundos" | Ninguna fuente da duraciones. Mencionan "guion corto" y "guion de Reels/TikTok" sin segundos. |
| "Subtítulos" como parte del apoyo de video | No aparece en las páginas leídas como recomendación; Bilnea lista OpusClip sin explicar sus funciones (no verificado). |
| Etapa 5 con "retención, guardados, compartidos, clics" | Solo smmteam.pro menciona "formatos más guardados" y alcance/comentarios. **Retención y clics no se mencionan**; compartidos tampoco. Ninguna fuente explica la fuente de datos. |
| "Calendario semanal o mensual por red" | Aurora da un calendario mensual en tabla y un flujo semanal. "Por red" solo de forma implícita (adaptar por canal). |
| "Las mejores publicaciones como ejemplos" | **Sí respaldado** por Aurora (3 ejemplos que gustan y 1 que no). |

---

## Parte 2. Contraste con fuentes de autoridad

Clasificación: **R** = respaldada por la plataforma; **P** = práctica común sin respaldo medible; **D** = dudosa o contraria a lo que dice la plataforma.

### 2.1 Tabla de validación por recomendación

| # | Recomendación del resumen | Clase | Qué dicen las fuentes de mayor autoridad | Fuente (consultada 2026-11-26) |
|---|---|---|---|---|
| 1 | Manual de marca/voz de marca para la IA (tono, palabras, ejemplos, qué evitar) | **P** | Las plataformas no tienen guía sobre "manual para la IA". Las 3 agencias convergen, pero no hay estudio medible. Es buena práctica de prompting, bajo riesgo. | Fuentes 1, 3, 5 |
| 2 | Pilares y ángulos, calendario por lotes | **P** | Sin respaldo de plataforma sobre cadencia. Meta y TikTok limitan la publicación por API (ver 2.3), lo que acota la planificación. | Ver 2.3 |
| 3 | 5 a 10 ganchos por idea y variantes | **P** (cifra: sin respaldo) | No hay política ni dato que respalde el número. Probar variantes es válido; el rango es una convención. | Fuentes 4, 5 |
| 4 | Adaptar un mismo contenido por canal | **R con matices** | TikTok exige que el contenido publicado por API **no lleve marcas de agua ni texto promocional de terceros** y que sea contenido original del creador; una app que copia contenido de otras plataformas "no es aceptable". Adaptar guion y formato sí; reutilizar archivos con marca de agua de otra red, no. | developers.tiktok.com/doc/content-sharing-guidelines |
| 5 | Guiones de 15 a 60 segundos | **P** (no verificado) | La API de TikTok devuelve la duración máxima por creador (`max_video_post_duration_sec`, 300 s en el ejemplo oficial); no se leyó ninguna recomendación oficial de duración óptima. | developers.tiktok.com/doc/content-posting-api-get-started |
| 6 | Apoyo visual y de video con IA | **R con obligación** | Si el video/imagen es realista y generado o muy editado con IA, **TikTok exige etiquetarlo** y puede quitarlo, restringirlo o etiquetarlo si no se declara. Meta añade "AI info" cuando detecta señales estándar o cuando la persona lo declara. LinkedIn prohíbe contenido falso, engañoso o medios sintéticos/manipulados que muestren a alguien diciendo algo que no dijo. | tiktok.com/community-guidelines/en/integrity-authenticity; about.fb.com/news/2024/04/metas-approach-to-labeling-ai-generated-content-and-manipulated-media/; linkedin.com/legal/professional-community-policies |
| 7 | Edición humana y control de calidad antes de publicar | **R** | Las políticas anteriores hacen responsable al publicador del contenido. WhatsApp exige consentimiento (opt-in) y rutas de escalamiento a una persona cuando hay automatización. Aurora y Smm Team coinciden. | whatsapp.com/legal/business-policy/ |
| 8 | Medir retención | **R parcial** | Posible solo en parte: Instagram Reels (tiempo medio de reproducción) y Facebook (video: tiempo medio visto y gráfico de retención). No en TikTok (Display API) ni LinkedIn. Ver 3. | Ver Parte 3 |
| 9 | Medir guardados | **R parcial** | Solo Instagram (`saved`). No hay guardados en Facebook Insights, TikTok Display API ni LinkedIn. | Ver Parte 3 |
| 10 | Medir compartidos | **R parcial** | Instagram (`shares`), TikTok (`share_count`), LinkedIn (`shareCount`); en Facebook solo dentro de `post_activity_by_action_type`. | Ver Parte 3 |
| 11 | Medir clics | **R parcial** | Facebook (`post_clicks`, `post_clicks_by_type`), LinkedIn (`clickCount`), Instagram solo en **Stories** (`link_clicks`); no hay clics por publicación para feed/Reels. TikTok: no. | Ver Parte 3 |
| 12 | Reutilizar lo que mejor rindió como referencia | **P** | Sensato y sin riesgo de plataforma. Condicionado a la calidad de datos de la parte 3. | Fuentes 3, 4 |
| 13 | Automatizar la publicación (títulos de YouTube) | **D** (sin revisión) / **R** (con aprobación) | Publicar sin revisión humana contradice lo que dicen las propias fuentes y las políticas de etiquetado. TikTok exige además que el usuario elija privacidad, interacciones y declaración de contenido comercial **manualmente**, sin valores por defecto. | developers.tiktok.com/doc/content-sharing-guidelines |

### 2.2 Etiquetado de contenido hecho con IA, por red

| Red | Qué exige / permite | Hallazgo verificado |
|---|---|---|
| TikTok | Etiquetar contenido generado o muy editado con IA que muestre escenas o personas realistas. Sin etiqueta puede ser removido, restringido o etiquetado. En la API de publicación existe el parámetro `is_aigc` ("el video llevará la etiqueta 'Creator labeled as AI-generated'"). | Verificado en directrices de comunidad y en el parámetro `is_aigc` del endpoint de Direct Post. |
| Facebook / Instagram | Meta etiqueta "AI info" por señales técnicas estándar (C2PA/IPTC) o por declaración de la persona. Dejó de eliminar la mayoría del contenido manipulado para etiquetarlo. | Verificado en la publicación oficial (actualizada 2024). **No se encontró un parámetro de etiquetado de IA en la documentación de publicación de la API de Instagram leída**; hay que declararlo en la app o confirmar con Meta. |
| LinkedIn | Prohibido contenido falso, engañoso o medios sintéticos que atribuyan dichos falsos. No se encontró hoy una guía oficial de etiquetado con credenciales de contenido. | Parcial. |

### 2.3 Límites de publicación por API (verificados)

| Red | Límite | Fuente |
|---|---|---|
| Instagram | 100 publicaciones por API en 24 h móviles (el carrusel cuenta como una); se consulta con `content_publishing_limit`. **La misma documentación contiene otra frase de 50 publicaciones por 24 h bajo carruseles: inconsistencia interna de Meta, usar siempre `content_publishing_limit`.** | developers.facebook.com/docs/instagram-platform/content-publishing |
| TikTok | Tope de unas 15 publicaciones diarias por cuenta de creador (compartido entre todos los clientes de la API), tope de creadores activos por cliente en 24 h, 6 solicitudes por minuto por token en el inicio de publicación. Contenido de clientes no auditados queda **en modo privado**. | developers.tiktok.com/doc/content-sharing-guidelines y content-posting-api-reference-direct-post |
| TikTok (restricción de modelo) | "No aceptable: una herramienta para subir contenido a cuentas que usted o su equipo gestionan"; la API debe orientarse a un público amplio y creadores auténticos. | content-sharing-guidelines |
| LinkedIn y Facebook | No se leyó un límite numérico equivalente; no se afirma. | n/d |

---

## Parte 3. Qué métricas entrega de verdad cada API

Consultado en documentación oficial el 2026-11-26. "Sí" = existe en la API para una app de terceros con los permisos indicados. Cuando se cita una métrica, es la que aparece por nombre en la referencia.

### 3.1 Matriz por red

| Métrica del texto | Instagram (publicaciones) | Facebook Páginas | TikTok | LinkedIn páginas | WhatsApp |
|---|---|---|---|---|---|
| **Alcance** (personas únicas) | **Sí**: `reach` (feed, Reels, Stories). | **Parcial/inestable**: `post_impressions_unique` y `page_impressions_unique` figuran como "deprecated above Graph API v25"; el reemplazo es `post_media_view`/`page_media_view` (veces reproducido o mostrado, no personas únicas). | **No** en Display API (solo `view_count`). | **Parcial**: `uniqueImpressionsCount` en estadísticas de publicaciones de la organización (ventana móvil de 12 meses). | **No aplica** (no hay publicaciones). |
| **Reproducciones / vistas** | **Sí**: `views` (en desarrollo) y `ig_reels_video_view_total_time` (en desarrollo). | **Sí**: `page_video_views` (3 s), `post_media_view`. | **Sí**: `view_count`. | **Parcial**: `impressionCount` (no son reproducciones de video; no se verificó una API de analítica de video). | No aplica. |
| **Retención** (curva o tiempo medio) | **Parcial**: `ig_reels_avg_watch_time` (tiempo medio, solo Reels) y `reels_skip_rate` (porcentaje que sale en los primeros 3 s; **estimado y en desarrollo**). **No hay curva de retención.** | **Sí, solo video**: `post_video_avg_time_watched`, `post_video_retention_graph` (40 intervalos), `post_video_view_time`. | **No**. La Display API entrega solo `duration`, `like_count`, `comment_count`, `share_count`, `view_count`. | **No** (ningún campo de tiempo visto en las estadísticas de organización leídas). | No aplica. |
| **Guardados** | **Sí**: `saved` (feed y Reels). | **No** en Page Insights (no figura). | **No**. | **No**. | No aplica. |
| **Compartidos** | **Sí**: `shares` (feed, Reels, Stories); `reposts`. | **Parcial**: dentro de `post_activity_by_action_type` (historias creadas por tipo de acción); no es un contador simple. | **Sí**: `share_count`. | **Sí**: `shareCount`. | No aplica. |
| **Clics** | **Solo Stories**: `link_clicks`. En feed/Reels **no hay clics por publicación** (solo `profile_visits`, `profile_activity` y `follows`). | **Sí**: `post_clicks`, `post_clicks_by_type`. | **No**. | **Sí**: `clickCount` (estadísticas de publicaciones) y clics de botones/vistas de página en `organizationPageStatistics`. | **Sí, solo plantillas**: `template_analytics` con enviados, entregados, leídos y **clics** en botones de URL o respuesta rápida. Lectura y clics solo disponibles ~7 días tras el envío. |

### 3.2 Respuesta directa: las cuatro métricas del texto que NO están disponibles

| Red | Retención | Guardados | Compartidos | Clics |
|---|---|---|---|---|
| Instagram | Parcial (sin curva) | disponible | disponible | **No** para feed/Reels (solo Stories) |
| Facebook Páginas | disponible solo en video | **No** | Parcial (indirecto) | disponible |
| TikTok | **No** | **No** | disponible | **No** |
| LinkedIn páginas | **No** | **No** | disponible | disponible |
| WhatsApp | no aplica a contenido de feed | no aplica | no aplica | solo plantillas |

**Conclusión de diseño:** el módulo de medición (etapa 5) debe guardar una **tabla de métricas normalizada con disponibilidad por red**, mostrar "no disponible" en vez de cero y construir sus rankings solo con métricas presentes en todas las redes comparadas (hoy: alcance/vistas y compartidos para IG/TikTok/LinkedIn; interacciones). Un "ranking de retención" multired no es construible con las API.

### 3.3 Restricciones operativas de las API (todas verificadas)

- Instagram: los datos pueden tardar hasta 48 h; se conservan hasta 2 años; las métricas devuelven vacío (no 0) si no existen; no hay insights para elementos dentro de un álbum; las Stories solo duran 24 h (webhook `story_insights` para capturarlas) y con menos de 5 espectadores devuelven error de "pocos espectadores". `impressions` está obsoleta para contenido posterior al 2-jul-2024. `views`, `total_interactions` y `reels_skip_rate` figuran "en desarrollo".
- Facebook: Meta anuncia la baja de varios Page Insights para el **15-jun-2026** (la fecha ya pasó: confirmar en el changelog cuáles de las métricas a usar siguen vivas antes de diseñar). Solo 90 días por consulta con `since/until`.
- TikTok: la Display API lista los videos públicos del usuario con paginación (máximo 20 por página) y requiere el alcance `video.list`; `video.publish` exige aprobación y auditoría.
- LinkedIn: estadísticas de publicaciones de la organización con ventana móvil de 12 meses.
- WhatsApp: la ventana de consulta de analítica de mensajes baja de 10 años a 1 año desde el 1-dic-2025; `conversation_analytics` queda **obsoleto el 1-nov-2026** (usar `pricing_analytics`).

---

## Parte 4. Qué le falta a la metodología para un producto serio

| Faltante | Por qué importa (evidencia) | Qué debe hacer el producto |
|---|---|---|
| **Aprobación y roles** | Aurora y las políticas de plataforma hacen a la persona responsable. TikTok exige confirmación manual antes de publicar. | Estados de pieza con aprobador distinto del autor, roles (redactor, revisor, publicador, administrador), registro de quién aprobó qué versión. |
| **Derechos de imagen y música** | TikTok exige declaración de consentimiento de "Music Usage Confirmation" y prohíbe marcas de agua/promoción; Aurora advierte sobre rostros de personas reales y diseños de otras marcas. | Campo de licencia/origen del activo, prueba de consentimiento de imagen, lista de música permitida; bloquear publicar con audio sin licencia declarada. |
| **Etiquetado de contenido hecho con IA** | TikTok lo exige para contenido realista (parámetro `is_aigc` en API); Meta etiqueta o castiga según declaración. | Campo obligatorio "¿generado/muy editado con IA y realista?" por pieza y por variante; propagarlo al parámetro de la red cuando exista; preservar metadatos de procedencia. |
| **Datos personales** | Aurora pide quitar nombre y número de pedido antes de pegar texto en la IA. WhatsApp exige opt-in y prohíbe usar datos de personas fuera de la mensajería. Normativa local (Argentina, México, Colombia, Brasil y otras) varía. | No enviar datos personales al LLM salvo necesidad; anonimizar comentarios antes de resumirlos; base legal por canal. *Normas locales: conocimiento general, no consultado hoy; validar con asesoría legal.* |
| **Límites de publicación por red** | Instagram 100/24 h (o 50 según otra frase de la misma doc), TikTok ~15/día por creador, 6 solicitudes/min. | Cola con cuotas por cuenta y red; consultar `content_publishing_limit` e `creator_info` antes de publicar; reprogramar en vez de fallar. |
| **Gestión de crisis (pausa global)** | Aurora deja la gestión de crisis en manos humanas. | Interruptor por empresa y por cuenta que pause toda publicación programada y las respuestas automáticas; auditoría de quién lo activó; retoma manual. |
| **Pruebas de variantes** | El resumen lo implica ("5 a 10 ganchos") pero **no da método**; ninguna fuente mide. | Modelo de experimento: variantes comparables en la misma red y ventana, métrica primaria elegida **entre las disponibles en la red**, tamaño mínimo de muestra, sin declarar ganador con datos incompletos. |
| **Declaración de contenido comercial** | TikTok: casilla "tu marca" / "contenido de marca" obligatoria en la interfaz, sin valor por defecto. | Campo por pieza; no publicar sin elección explícita. |
| **Cuenta propia vs. cuentas de terceros (TikTok)** | La guía de TikTok declara no aceptable una herramienta para cuentas del propio equipo y limita a clientes no auditados a modo privado. | Decisión de negocio previa: auditoría con TikTok y perfil de uso, o aceptar publicación asistida (subir a borrador/bandeja) en lugar de directa. |
| **Calidad de datos** | Instagram y Facebook cambian y retiran métricas. | Versionar el catálogo de métricas y su disponibilidad; alertas cuando una métrica deja de llegar. |
| **Moderación de salida** | Meta puede quitar contenido; TikTok lo restringe sin etiqueta. | Revisión de reglas por red antes de la aprobación final (lista de comprobación por canal). |

---

## Parte 5. Traducción a diseño de producto

> Los nombres de entidades son conceptuales; hay que alinearlos con los modelos existentes de fastchat (campañas, empresa) antes de implementar. No se verificó contra el código.

### 5.1 Campos del "manual de marca para la IA"

Uno por empresa (y opcionalmente uno por red). Cada campo indica tipo y si es obligatorio.

| Grupo | Campo | Tipo | Oblig. | Nota |
|---|---|---|---|---|
| Identidad | Nombre de marca y descripción del negocio | texto | sí | Contexto base de todos los prompts |
| Identidad | Propuesta de valor y productos/servicios | texto | sí | Para no inventar ofertas |
| Objetivo | Objetivo del contenido (alcance, tráfico, leads, venta, comunidad) | selección múltiple | sí | Condiciona métrica primaria |
| Audiencia | Público objetivo (edad, ubicación, intereses) | texto | sí | |
| Audiencia | Preguntas frecuentes y objeciones | lista | no | Fuente de ideas |
| Voz | Descripción del tono | texto corto | sí | Evitar abstracciones sin ejemplo (Aurora) |
| Voz | Tratamiento (tú / usted / vos) y variante regional | selección | sí | |
| Voz | Emojis (ninguno / pocos / libres) | selección | sí | |
| Voz | Longitud de frases y estructura de párrafos | selección | no | |
| Voz | Palabras y expresiones obligatorias o preferidas | lista | no | |
| Voz | Palabras y expresiones prohibidas | lista | sí | "Lo que se debe evitar" |
| Voz | Idioma y variante (es-AR, es-MX, es-CO, pt-BR, etc.) | selección | sí | |
| Ejemplos | Publicaciones modelo que gustan (3 a 5) | lista con red y enlace | sí | Respaldado por Aurora |
| Ejemplos | Publicación que NO gusta (1 a 2) con el motivo | lista | no | |
| Contenido | Pilares de contenido (referencia a Pilar) | relación | sí | |
| Contenido | Temas vetados (política, salud, promesas de resultados, etc.) | lista | sí | |
| Contenido | Reglas de claims: qué se puede afirmar, qué requiere dato | texto | sí | |
| Visual | Colores, tipografías, estilo de imagen, logo y zonas de uso | archivos/valores | no | |
| Visual | Política de imágenes con IA (permitidas, personas reales vetadas) | selección | sí | Derechos de imagen |
| Palabras clave | Palabras clave y hashtags aprobados | lista | no | Con aviso de no sobrecargar |
| CTA | Llamadas a la acción permitidas y enlaces/UTM | lista | no | |
| Legal | Textos legales obligatorios y exenciones | texto | no | |
| Legal | Política de etiquetado de IA de la marca | selección | sí | |
| Por red | Ajustes de tono, longitud y formatos por red | objeto | no | Hereda del general |
| Versión | Versión del manual, autor, fecha, estado (borrador/vigente) | metadatos | sí | Para reproducibilidad |

### 5.2 Entidades de datos

| Entidad | Campos principales | Relaciones y reglas |
|---|---|---|
| **Pilar** | empresa, nombre, descripción, objetivo, proporción objetivo (% del calendario), activo | Muchos Idea. Se alimenta del manual. |
| **Idea** | pilar, título, resumen, ángulo, audiencia, objetivo, estado (propuesta/aprobada/descartada), origen (humano/IA), lote de generación | Muchos Gancho; muchas Pieza. |
| **Gancho** | idea, texto, tipo (pregunta, dato, historia, contraste, etc.), puntuación interna opcional, elegido (sí/no) | Variantes de apertura; entra en Prueba de variantes. |
| **Pieza** | idea, formato (post, carrusel, reel, story, artículo, guion), estado, autor, versión, flag "contenido con IA", flag "realista", declaración comercial, activos, derechos | Muchas Variante por red; muchas Aprobación. |
| **Variante por red** | pieza, red, cuenta conectada, texto/medios adaptados, hashtags, programación, estado de publicación, id externo, errores, límite aplicado, parámetros de etiquetado/privacidad/interacción por red | Respeta reglas de cada red (duración máxima, formato). Genera Medición. |
| **Aprobación** | pieza/variante, versión aprobada, rol requerido, aprobador, decisión, comentario, fecha | Aprobador distinto del autor; invalida si la pieza cambia. |
| **Calendario / Entrada de calendario** | empresa, red, fecha, variante, estado, bloqueo por pausa global | Calendario semanal o mensual; respeta cuotas. |
| **Activo** | archivo, origen, licencia, consentimiento de imagen, música, generado con IA, metadatos de procedencia | Bloquea publicación si falta licencia. |
| **Medición** | variante, red, métrica, valor, ventana, fecha de captura, disponible (sí/no), fuente (campo de API) | Una fila por métrica y captura. "No disponible" distinto de cero. |
| **Catálogo de métricas** | red, métrica canónica, campo de la API, tipo (conteo/promedio/tasa), estado (vigente/en desarrollo/obsoleta), notas | Versionado; alimenta la matriz de la Parte 3. |
| **Experimento / Prueba de variantes** | hipótesis, variantes, métrica primaria, ventana, tamaño mínimo, resultado, decisión | Solo con métricas disponibles en la red. |
| **Referencia (mejor rendimiento)** | variante origen, motivo, métrica, fecha, vigente | Alimenta el manual (ejemplos) y las plantillas con revisión humana. |
| **Pausa global / Interruptor** | alcance (empresa/cuenta/red), activado por, motivo, fecha, desactivado por | Bloquea cola y respuestas automáticas. |
| **Registro de generación** | etapa, plantilla y versión, modelo, entrada, salida, consumo, usuario | Auditoría, costos, reproducibilidad. |

### 5.3 Estructura de las plantillas de instrucciones para la IA (sin textos finales)

Estructura común a todas las plantillas: **Rol → Contexto (manual de marca) → Entrada específica → Tarea → Reglas → Formato de salida → Autocomprobación**. Versionadas, con salida en JSON o tabla validable y campo de justificación.

| Etapa | Qué entra | Qué sale | Reglas específicas |
|---|---|---|---|
| **1. Base estratégica y voz** (asistente de diagnóstico del manual) | Respuestas del usuario, publicaciones de ejemplo, enlaces a perfiles | Borrador del manual: campos de 5.1 completados, huecos detectados, 3 a 5 reglas de voz derivadas de los ejemplos | No inventar datos del negocio; marcar cada campo como "dado por el usuario" o "inferido"; pedir confirmación humana |
| **2a. Pilares y ángulos** | Manual, objetivo, estacionalidad/fechas, historial de Referencias | Lista de pilares con proporción sugerida y 3 a 5 ángulos por pilar | Respetar temas vetados; no repetir ideas ya publicadas |
| **2b. Ideas y ganchos** | Pilar, ángulo, cantidad N (configurable, p. ej. 5 a 10), red destino | N ideas con N ganchos cada una, con tipo de gancho | No prometer resultados; no afirmar datos sin fuente; evitar la fórmula repetida en el lote |
| **2c. Calendario** | Ideas aprobadas, red(es), frecuencia, cuotas reales de la red, fechas | Tabla (fecha, red, formato, tema, descripción, CTA) | No exceder cuota; respetar horarios definidos por el usuario; no inventar "mejores horas" sin dato propio |
| **3a. Primer borrador** | Idea aprobada, gancho elegido, manual, red, formato | Borrador con texto, CTA, hashtags; lista de afirmaciones que requieren verificación | Etiquetar como borrador; no usar rostros/marcas de terceros; no afirmar sin fuente |
| **3b. Adaptación por canal** | Pieza aprobada, red destino, reglas de red | Variante con longitud, formato, hashtags y CTA de esa red | No copiar marcas de agua; respetar límites de caracteres y duración |
| **3c. Guion de video y apoyo visual** | Pieza, duración objetivo (parámetro, no fijo), red, tono | Guion por escenas con texto en pantalla, voz en off y subtítulos; indicación de si habrá imagen realista | Marcar si se requiere etiqueta de IA; no sugerir música sin licencia; respetar `max_video_post_duration_sec` de la red |
| **4. Control de calidad** (asistente de revisión, no aprobador) | Variante, manual, políticas de red | Lista de comprobación con hallazgos (tono, veracidad, derechos, etiquetado, prohibiciones, límites), nivel de riesgo y propuestas de cambio | Solo propone; la aprobación es humana y registrada; no reescribe sin señalar |
| **5. Medición e iteración** | Mediciones disponibles (con campo `disponible`), objetivo, ventana | Resumen con lectura honesta: qué métricas existían, comparaciones válidas, hipótesis para el siguiente lote, Referencias candidatas | Prohibido comparar con métricas no disponibles; declarar tamaño de muestra y ventana; no atribuir causalidad sin experimento |

---

## Lo que no se pudo confirmar

1. **Reddit** (hilo `1s33wvd`): HTTP 403 con todos los métodos probados. No evaluado.
2. **Los 5 videos de YouTube**: transcripción no obtenida (429). Solo título y canal por oEmbed. Se desconoce su contenido.
3. **Instagram**: no se localizó un parámetro de etiquetado de IA en la publicación por API; la doc de ayuda de Instagram devolvió página vacía al descargarla sin navegador.
4. **TikTok Business API (organic)**: se descargó una página del portal pero no se pudo leer su contenido (se renderiza en el navegador). Puede existir una API de cuentas de empresa con más métricas (p. ej. tiempo visto) que la Display API; **no verificado**. Si el producto necesita retención en TikTok, hay que revisar ese producto aparte.
5. **LinkedIn**: no se leyó una API de analítica de video, ni una política oficial de etiquetado de contenido con IA; la página de ayuda probada (`a1342448`) resultó ser otra (cuentas de adolescentes). El portal de ayuda de LinkedIn devolvió 404/403 en otras rutas.
6. **Facebook**: la ayuda de negocios de Meta devolvió 404 en las rutas probadas; la baja de métricas del 15-jun-2026 se citó del propio documento, sin leer el changelog detallado.
7. **Normativa de datos personales** (LGPD, leyes de Argentina/México/Colombia, reglas de transparencia de contenido sintético de otras jurisdicciones): conocimiento general; **no consultado hoy**. Requiere revisión legal.
8. **Eficacia medible** de cualquiera de las cinco etapas (aumento de alcance, retención, conversiones): ninguna fuente aporta datos. No se debe prometer resultados al cliente.
9. Duraciones óptimas de video (15 a 60 s) y rango de ganchos: sin respaldo en lo leído; tratarlos como parámetros configurables, no como reglas.
10. Si las funciones comerciales mencionadas (Metricool, OpusClip, etc.) hacen lo que dicen los blogs: no verificado.

## Fuentes consultadas (todas el 2026-11-26)

**Blogs de terceros (DATO, con sesgo comercial):**
- https://www.titular.com/blog/c%C3%B3mo-usar-ia-para-generar-textos-para-tus-redes-m%C3%A1s-r%C3%A1pido-sin-perder-calidad
- https://bimsoluciones.com/ia-para-crear-contenido/
- https://www.aurorayazilim.com/es/blog/gestion-redes-sociales-ia/
- https://smmteam.pro/es/blog/como-usar-la-ia-para-crear-contenido-para-redes-sociales-guia-paso-a-paso-para-empresas
- https://themediapower.com/blog/crear-contenido-para-redes-sociales-con-ia/
- https://bilnea.com/blog/mejores-herramientas-de-ia-para-redes-sociales/
- https://www.latevaweb.com/ia-redes-sociales
- https://www.reddit.com/r/SocialMediaManagers/comments/1s33wvd/best_ai_tools_for_social_media_content_creation/ (403, no leída)
- YouTube (solo oEmbed): O9CnVe0L6r0, 4OB_knrVCp8, ywYFm1oBMxs, hupLoqXWrvg, JXrrvWwkmuk

**Documentación oficial (autoridad):**
- Instagram Media Insights (Meta, actualizado 11-sep-2026): https://developers.facebook.com/docs/instagram-platform/reference/instagram-media/insights
- Instagram Content Publishing (límites): https://developers.facebook.com/docs/instagram-platform/content-publishing
- Facebook Page Insights: https://developers.facebook.com/docs/graph-api/reference/page/insights/
- Meta, etiquetado de IA: https://about.fb.com/news/2024/04/metas-approach-to-labeling-ai-generated-content-and-manipulated-media/
- TikTok Display API (List Videos, Video Object): https://developers.tiktok.com/doc/tiktok-api-v2-video-list y https://developers.tiktok.com/doc/tiktok-api-v2-video-object
- TikTok Content Posting API (Direct Post y parámetros `is_aigc`, brand): https://developers.tiktok.com/doc/content-posting-api-get-started y https://developers.tiktok.com/doc/content-posting-api-reference-direct-post
- TikTok Content Sharing Guidelines (actualizado 4-ago-2026): https://developers.tiktok.com/doc/content-sharing-guidelines
- TikTok Community Guidelines, integridad y autenticidad (AIGC): https://www.tiktok.com/community-guidelines/en/integrity-authenticity
- LinkedIn Organization Share Statistics y Page Statistics: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/organizations/share-statistics y .../page-statistics
- LinkedIn Professional Community Policies: https://www.linkedin.com/legal/professional-community-policies
- WhatsApp Business Messaging Analytics (template_analytics): https://developers.facebook.com/docs/whatsapp/business-management-api/analytics
- WhatsApp Business Policy: https://www.whatsapp.com/legal/business-policy/
