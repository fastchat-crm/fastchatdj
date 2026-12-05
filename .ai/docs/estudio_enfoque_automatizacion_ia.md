# Estudio de enfoque: automatización, IA y video para las tres etapas de MensajerIA

> Fecha: 2026-11-26. Español neutro. Documento de estudio, sin código.
> Base: el diario del flujo de lectura del 26-nov-2026 (cinco lectores: Higgsfield; Blotato y publicadores; competidores; guías; carrusel "10 sistemas con Claude") y las capturas de `/home/fastchat/staging_diseno/referencias_ui/automatizacion/`. No se repitió la investigación. Se respeta lo decidido en `metodologia_contenido.md`, `publicacion_redes.md`, `repos_video_contenido.md` y `estudio_ghl_social_automatizacion.md`.
> Convenciones: los precios están en USD, se leyeron el 26-nov-2026 y cambian a menudo (varios tienen promociones vigentes); "cálculo propio" es una operación sobre esas tarifas; "por confirmar" indica que el material no lo confirma. Impacto y esfuerzo son estimaciones propias.

## 1. Respuesta corta al dueño

1. Lo que más enseña este material es que el mercado compra **recetas** (un resultado concreto) y no módulos; los creadores las arman apilando cuatro o cinco suscripciones, por unos 175 USD/mes más consumo, y MensajerIA ya reúne varias de esas piezas en un solo sistema.
2. Ninguna herramienta revisada cierra el ciclo en un solo producto: Higgsfield genera piezas, Blotato, Zernio y Ayrshare publican, Metricool planifica, publica y responde, Dapta conversa y Zoho lo intenta con tres productos.
3. Esa es nuestra posición: "de la publicación a la venta", con aprobación humana y medición por pieza.
4. Higgsfield nos ofrece el nivel 3 de video (clips generativos) por una API de pago por segundo, con uso comercial permitido dentro de una aplicación que añada valor; no publica, no responde y no tiene CRM.
5. Un clip vertical de 8 s a 720p cuesta de 0,60 USD (Wan 3.0) a 2,12 USD (Seedance 2.5), y conviene presupuestar el doble por reintentos.
6. Su conector para Claude sirve para demos y pruebas internas, no para producir para clientes: gasta créditos de una cuenta y sus términos prohíben revender el servicio.
7. De los publicadores de terceros, solo TikTok justifica un atajo temporal (publicar en público antes de nuestra auditoría); YouTube (tras una subida de prueba) y LinkedIn personal ya se pueden hacer con app propia.
8. Lo que más enriquece el enfoque: ideas sacadas de las conversaciones, una palabra clave por pieza que crea sola el comentario → mensaje, el reporte "qué pieza vendió", la aprobación por WhatsApp y las recetas con costo visible.
9. Frente a Nucleus AI Labs, una agencia de EE. UU. sin precio ni producto visible, nos diferencian el producto listo, el precio en dólares, el soporte en Ecuador y los casos locales.
10. Hay que evitar raspar la Biblioteca de anuncios o Google Maps, publicar sin aprobación y prometer "ilimitado" o TikTok público antes de la auditoría.

## 2. Higgsfield: qué es, qué ofrece y cuánto cuesta

**Qué es.** Un estudio web y móvil que reúne más de 35 modelos de video, imagen y audio, propios (Soul, Cinema Studio, DoP) y de terceros (Kling, Seedance, Wan, Veo y MiniMax, entre otros). Su portada dice que nació en 2023 en San Francisco y declara más de 40 millones de usuarios. Termina cuando entrega el archivo: no publica, no programa y no tiene bandeja ni CRM, así que en nuestro enfoque solo cubre las piezas de Planificación.

**Qué ofrece que nos sirva.**
- Marketing Studio convierte una foto o el enlace de un producto en anuncios de 12 a 15 s, videos tipo reseña con avatares y tomas de producto, con reencuadre a 9:16, 1:1 y 16:9.
- Ad Multiplier crea variantes de un anuncio que cambian una sola variable (gancho, guion, llamada a la acción o idioma) y conservan el ritmo del original.
- Por API están Ads Studio (un brief y hasta 10 fotos dan de 1 a 8 conceptos de anuncio en imagen, a unos 0,084 USD cada uno), Product shots (desde 0,0162 USD por imagen) y Cinema Studio 4.0 con 33 movimientos de cámara (solo 480p y 720p).
- Fuera del catálogo de la API quedan Veo, Sora, los avatares que hablan, el lip sync y la voz clonada; avatares y lip sync son "funciones protegidas" que exigen verificación previa. Shorts Studio "recrea" cortos en tendencia de terceros, con riesgo de derechos.
- Lo que vale aprender aunque no se use: entrada mínima (una foto o un enlace), estilos con nombre, costo visible antes de generar y variantes que cambian una sola cosa.

**Precio.**
- Planes web con créditos, útiles solo para uso manual del equipo: Starter 19 USD/mes (270 créditos), Plus 59 USD/mes (1.200 créditos; 40 USD el primer mes o 30 USD/mes con pago anual), Ultra de 129 a 375 USD/mes y Team 55 USD por asiento (lista 79). La promoción de Black Friday vence el 28-nov-2026 y un blog propio del 2-oct-2026 da otros precios.
- La API es un producto aparte con saldo prepago: recarga mínima de 5 USD, saldo que vence al año, sin cobro de solicitudes fallidas o moderadas y con estimación de costo antes de enviar. Por segundo a 720p: Wan 3.0 0,075 USD, Kling 3.0 Standard 0,0714, Kling 4.0 0,1257 y Seedance 2.5 0,2647. El precio de Kling 3.0 tuvo tres valores distintos entre septiembre y noviembre de 2026, así que debe guardarse como configuración con fecha.

**API o conector.**
- La API REST es asíncrona, con SDK de Python y Node, webhook firmado (Standard Webhooks) e `Idempotency-Key`. El 9:16 está confirmado en Wan 3.0, Seedance 2.5 por referencia, Cinema Studio 4.0 y Ads Studio (en Seedance 2.5 de imagen a video el encuadre sigue a la foto), con hasta 30 s por solicitud en varios modelos. Los archivos se borran a los 7 días. La concurrencia va de 2 a 40 solicitudes según el saldo cargado en 28 días (otra página dice 20: dato contradictorio). No publica tiempos de generación ni SLA fuera de Enterprise.
- El conector MCP (`https://mcp.higgsfield.ai/mcp`) y su CLI exigen suscripción de pago, descuentan créditos del plan y no tienen tope de gasto; sirven a una persona o a un equipo, no a los clientes de un SaaS. Si figura en el directorio de conectores de Anthropic está por confirmar.

**Derechos comerciales y condiciones** (lectura del 26-nov-2026; no es asesoría legal).
- Higgsfield no reclama la propiedad de lo generado ni restringe su uso comercial, sin exclusividad (Términos de Uso §4.4; Términos de la API §12.1).
- En un SaaS solo vale la API: no se puede exponer la API ni las llaves al usuario final, el acceso debe pasar por una aplicación que "añada funcionalidad material" y no se puede revender el servicio por separado sin permiso escrito (API §4.1 y §4.2). Con un plan web se puede producir a mano para clientes, pero no montar un servicio encima (Términos §5.2 y §2.4).
- Nos traslada obligaciones: usuarios mayores de 18 años (API §4.6), consentimiento documentado de personas reales (§6.2), no quitar marcas, credenciales ni metadatos de procedencia (§12.3) y avisar del contenido hecho con IA donde la ley lo exija.
- Por defecto puede entrenar con entradas y salidas; en la API eso se excluye desde la consola (§7.2), salvo ciertos modelos de terceros. La indemnización por propiedad intelectual solo existe en Enterprise y rige la ley de California.
- Reputación: 3,9 de 5 en Trustpilot con 5.691 reseñas (19 % de una estrella), con quejas por renovaciones no reembolsadas y planes "ilimitados" que no lo eran; The Register (6-feb-2026) y No Film School (11-feb-2026) recogen críticas parecidas.

**Comparación con alternativas** (USD por segundo, leído el 26-nov-2026).

| Proveedor | Precio por segundo a 720p | 9:16 | A favor | En contra |
|---|---|---|---|---|
| Higgsfield API | Wan 3.0 0,075; Kling 3.0 Standard 0,0714; Kling 4.0 0,1257; Seedance 2.5 0,2647 | Sí, en varios modelos | Es más barato que Runway en los mismos modelos y trae webhooks firmados y flujos de anuncio. | Depende de modelos de terceros, no tiene SLA y entrena por defecto si no se excluye. |
| Runway API | Wan 3.0 0,10; Kling 3.0 Standard 0,09 sin audio; Seedance 2.5 0,30; Gen-4 Turbo 0,05; Veo 3.1 0,20 sin audio | Solo confirmado en Seedance 2.5 | Tiene recetas de producto (un `product_ugc` de 15 s cuesta unos 6 USD) y 1 crédito vale 0,01 USD. | Sale algo más caro, no se confirmaron webhooks y no se leyeron sus términos comerciales. |
| Google Gemini API (Omni 1.2 Flash) | Unos 0,07 (0,023 a 360p) | Sí, según `publicacion_redes.md` §5 | Permite borradores baratos a 360p. | No tiene nivel gratis para video, desde el 3-dic-2026 enruta la versión 1.1 a la 1.2 con su tarifa y su uso comercial está por confirmar; Veo 3.1 Preview se apagó en esa API el 22-oct-2026. |
| Luma API (Ray3.2) | Solo en créditos (100 por 5 s a 720p); el valor en USD está por confirmar | Sí | Declara que no entrena con datos de la API. | Cobra por bloques de 5 s y genera 10 s como máximo. |
| MiniMax H3 directo | 0,08 a 768p; 0,025 en H3-Lite a 480p | Por confirmar | Es muy barato en baja resolución. | Su uso comercial está por confirmar. |

**Recomendación.** Usar la API de Higgsfield como proveedor por defecto del nivel 3, con Wan 3.0 a 720p como modo económico y Seedance 2.5 como premium, detrás de una interfaz interna (generar, estado, costo) que permita pasar a Runway sin tocar el calendario. Se mantiene el orden ya decidido: niveles 1 y 2 primero y nivel 3 como extra de pago con tope por empresa (`publicacion_redes.md` §5). Antes de lanzar hay que pedir a Higgsfield confirmación escrita del uso en un SaaS y de la recodificación con ffmpeg para superponer textos (§12.3), y activar la exclusión de entrenamiento. El conector MCP queda para las demos de la landing y para fijar prompts durante un mes de pruebas.

**Costo estimado por video** (cálculo propio con tarifas de la API, sin voz, almacenamiento ni margen; el blog de Higgsfield supone dos generaciones por clip útil).

| Caso | Duración | Económico (Wan 3.0) | Premium (Seedance 2.5) | Con reintentos ×2 (económico / premium) |
|---|---|---|---|---|
| Producto animado desde una foto | 8 s | 0,60 | 2,12 | 1,20 / 4,24 |
| Recorrido de un local con 3 o 4 clips | 15 a 20 s | 1,13 a 1,50 | 3,97 a 5,29 | 2,25 a 3,00 / 7,94 a 10,59 |
| Inmueble con 6 ambientes de 5 s | 30 s | 2,25 | 7,94 | 4,50 / 15,88 |
| Conceptos de anuncio en imagen (Ads Studio) | 4 a 8 imágenes | 0,34 a 0,67 por lote | No aplica | No aplica |
| Recorrido de 25 s con créditos del plan (conector) | 25 s | No aplica | Unos 8,6 (175 créditos) | No aplica |

El precio al cliente está por definir; la fórmula recomendada es el costo del proveedor por dos más el margen que fije el dueño, vendido en paquetes de segundos y con el costo visible antes de generar. El nivel 2 (plantilla con ffmpeg) solo consume CPU propia.

## 3. Publicar en varias redes con una sola conexión

Estos servicios ya tienen sus apps aprobadas en cada red. Con la decisión de una app propia por red, cada red exige una sola revisión hecha por la plataforma; la pregunta es si alguno sirve de atajo para TikTok, LinkedIn y YouTube mientras salen esas aprobaciones.

| Servicio | Qué cubre (leído) | Precio leído | ¿Sirve dentro de un SaaS? | Veredicto |
|---|---|---|---|---|
| Zernio (antes Late) | Publica en 11 redes, entre ellas TikTok, LinkedIn (perfiles y páginas) y YouTube, y trae comentarios y analítica de esas tres. | Dos cuentas gratis; de 3 a 10 a 6 USD, de 11 a 100 a 3 USD y desde 101 a 1 USD por cuenta al mes. | Sí, está documentado: un perfil por cliente, pantallas propias y apps propias opcionales; sus términos no hablan de reventa. | Es el mejor puente, solo para TikTok. |
| Ayrshare | Publica en 14 redes y lee comentarios en 9. | Premium 149 USD/mes (1 perfil), Launch 299 (10) y Business 599 (30); el widget embebido suma 300 USD/mes. | Sí ("Built for Multi-Tenant Products"), pero sus términos prohíben revender y crear productos similares, así que hay que pedir confirmación escrita. | Es la alternativa madura, con una entrada cara para un piloto. |
| Blotato | Publica en 11 o 12 redes, mide en 8 (sin LinkedIn) y solo gestiona comentarios de Instagram y Facebook. | Solo 29, Team 97 y Agency 197 USD/mes. | No: su API y su MCP no conectan cuentas, la licencia no es sublicenciable y el cliente ve "Blotato". | No sirve como infraestructura, pero sí como referencia de funciones. |
| Postiz | Es un programador de código abierto (AGPL-3.0) con más de 30 canales. | Nube de 29 a 99 USD/mes; la instalación propia es gratis. | No: la nube prohíbe revender sin contrato y la instalación propia exige apps propias aprobadas. | Solo sirve como referencia de cómo implementa cada red, sin copiar código. |
| Metricool | Planifica, publica y mide para marcas propias, con MCP en todos los planes. | La API exige el plan Advanced, desde 53 USD/mes. | No está hecha para incrustarse ni para conectar cuentas de clientes de otro producto. | Es un competidor, no un atajo. |

**Veredicto por red** (reglas oficiales leídas el 26-nov-2026).
- YouTube no necesita atajo: desde el 2-nov-2026 los videos subidos desde proyectos sin verificar ya no quedan privados (historial de la YouTube Data API; confirmar con una subida de prueba). La app sin verificar admite 100 usuarios nuevos con aviso y el cupo por defecto es de 100 subidas diarias por proyecto; conviene iniciar ya la verificación de Google.
- LinkedIn tampoco: los perfiles personales se publican hoy con "Share on LinkedIn" (autoservicio, 150 solicitudes por miembro al día) y las páginas de empresa se pilotean con el nivel de desarrollo de Community Management (500 llamadas por app y 100 por miembro al día, hasta 12 meses). Ojo: serán dos apps de LinkedIn, porque Community Management debe ser el único producto de la suya (`publicacion_redes.md` §2.5 y §2.9). Un atajo solo aportaría si hicieran falta muchas páginas, comentarios o analítica antes del nivel estándar.
- TikTok es el único caso en que el atajo cambia el resultado, porque una app sin auditar solo publica en privado y para 5 usuarios cada 24 horas. Zernio es el que mejor encaja: está documentado para SaaS, cobra por cuenta con dos gratis y permite pasar después a app propia cuenta por cuenta.

**Qué se pierde con el atajo.**
1. La marca: al autorizar, el cliente ve "Zernio"; con app propia vería la nuestra, pero eso exige las mismas aprobaciones.
2. Los permisos: viven en la app del tercero y al migrar cada cliente debe volver a autorizar, así que hay que copiar cada día a nuestra base identificadores, comentarios y métricas.
3. El control: el proveedor puede suspender todo el espacio de trabajo sin aviso y su cupo de TikTok es compartido (error "TikTok direct posting is at capacity right now").
4. La certeza legal: sus términos no dicen nada de reventa, por lo que hay que pedir confirmación escrita.
5. La coherencia: contradice la decisión de una app propia por red y debe tener fecha de fin; además, la pantalla de publicación que exige TikTok hay que construirla igual.

El costo rondaría 3,4 USD por cliente al mes con 50 clientes que solo conecten TikTok (cálculo propio). Si se aprueba, conviene una interfaz interna de publicación con dos implementaciones, un campo por canal que diga por qué vía opera y un piloto con las dos cuentas gratuitas para medir fallos, tiempos y lo que ve el cliente al autorizar.

## 4. Competidores y guías

| Referencia | Qué es | Precio leído | Qué cubre de nuestras etapas | Qué aprender |
|---|---|---|---|---|
| Nucleus AI Labs | Agencia de Agentis Technologies Inc (Los Ángeles) que construye herramientas a la medida, con página para Ecuador, WhatsApp +593 y atención por video. Según el dueño, paga anuncios en Google Ecuador para "automatizar mi negocio" (el anuncio no se pudo ver; su política de privacidad declara Google Ads). | No lo publica ("Si te sirve, hablamos de tarifas"). | Dedica una sola línea a redes ("publicaciones automáticas, escritas y programadas con tu estilo") y suma seguimiento, citas, reseñas y cobros. | La demo hecha con el trabajo real del prospecto, tres garantías junto al botón y WhatsApp como acción principal. |
| Dapta | Startup colombiana de agentes de ventas con IA (voz, WhatsApp y Messenger); su guía de redes es de julio de 2024 y genérica. | Pro 99, Scale Up 499 y Prime 1.499 USD/mes, con 1.000 créditos por 1 USD. | Solo Seguimiento: no publica y responde "Not yet" sobre Instagram. | Créditos con equivalencias publicadas, conversiones devueltas a Meta y estados de conexión claros. |
| MyClaw | Alojamiento de agentes de IA de uso general; dice que no sustituye programadores ni bandejas sociales. | Pro 20, Max 40 y Ultra 200 USD/mes, con cifras incoherentes en su propio sitio. | Rodea las etapas: vigila fuentes, redacta e informa, pero no publica. | "Empieza con inputs, no con posts", "la IA redacta, los humanos aprueban" y el informe semanal de cinco preguntas. |
| Metricool | Planificador, bandeja, informes y anuncios para marcas y agencias. | Plan gratis; Starter desde 20 y Advanced desde 53 USD/mes con pago anual; Flows suma 12 USD/mes por 2.500 ejecuciones. | Cubre Planificación y Publicación y parte de Seguimiento, sin WhatsApp, CRM, embudo ni citas. | La aprobación en tres modos, las opciones por red, las mejores horas y los flujos comentario → mensaje. |
| Zoho Social | Redes, WhatsApp y CRM repartidos en tres productos (Social, CRM y Desk). | La página oficial no muestra importes; un competidor de Zoho cita el plan Premium a 65 USD/mes (por confirmar). | Cubre las tres etapas, pero bandeja, aprobaciones y WhatsApp solo en Premium y el CRM aparte. | El rol de "publicador limitado", el botón "pausar todo" y las reglas interacción → contacto. |
| Guía de automatizayescala | Artículo de blog para pymes con enlaces de afiliado. | No aplica. | Propone un flujo semanal con 6 a 8 herramientas sueltas. | El ejemplo "¿Cuánto cuesta?" → respuesta con precio y enlace → paso a una persona. |
| TACTO (agencia de Granada) | Servicio para conectar formularios de anuncios de Meta con un CRM. | No lo publica. | Solo trata formularios de anuncios. | "Lead en Instagram → CRM → aviso al comercial" y medir ventas, no "likes". |

**Cómo diferenciarnos en Ecuador.**
- Precio publicado en dólares y prueba con la marca real del prospecto en minutos, frente a la llamada previa, las tarifas sin publicar y la demo de "días, no semanas" de Nucleus.
- WhatsApp como acción principal, con mensaje prellenado según la página o el anuncio de origen y atendido por nuestro agente: la propia venta corre sobre el producto.
- Aprobación humana visible ("la IA propone, tú apruebas") frente a las "publicaciones automáticas", y un público definido (comunicadores, marketing y pauta) con plantillas por rubro, frente a "cualquier negocio".
- Anuncios de Google por la intención de cada etapa ("programar publicaciones en Instagram y TikTok", "responder comentarios automáticamente", "CRM para WhatsApp") en lugar de "automatizar mi negocio" (suposición del lector, sin datos de palabras clave).
- Contenido local que nadie cubre, como "cuánto cuesta la API de WhatsApp en Ecuador en dólares" (Dapta publica por país, pero no para Ecuador), y casos ecuatorianos reales, con permiso y en formato antes y ahora.

## 5. Los sistemas del carrusel frente a MensajerIA

El carrusel "10 sistemas con Claude que puedes montar este fin de semana" vende recetas: un resultado y una pila de suscripciones. Las cinco recetas visibles suman unos 175 USD/mes más consumo (cálculo propio: Claude Pro 20, GoHighLevel Starter 97, WhatsApp de GoHighLevel 10, Higgsfield Starter 19 y Blotato Solo 29). Las láminas 03, 04, 05, 09 y 10 no se vieron: los sistemas marcados "no vista" se infieren del texto de la publicación. El estado de MensajerIA sale de leer el código, sin ejecutarlo.

| Sistema | Cómo lo arma el creador y cuánto cuesta | ¿MensajerIA? | Receta propuesta |
|---|---|---|---|
| 01 Agente de WhatsApp que reserva citas | Claude con GoHighLevel y su WhatsApp, por unos 127 USD/mes más mensajes y tokens; Claude con un conector solo actúa cuando corre un chat o una tarea programada (en la nube, como mínimo cada hora). | Lo tenemos: agente con funciones de agenda, flujo de reservar, cancelar y reagendar, recordatorios y eventos de cita. | "Agenda por WhatsApp", con asistente de 5 preguntas y variantes por rubro; falta emitir el evento "no asistió". |
| 02 Video-tour desde fotos | Claude con el conector de Higgsfield, desde 19 USD/mes más créditos (unos 8,6 USD por un recorrido de 25 s). | No lo tenemos: está previsto en los niveles 2 y 3 de video. | "Video de propiedad desde fotos" en dos calidades: rápida (nivel 2) y cine (nivel 3). |
| 06 Carrusel diario que se publica solo | Claude con el conector de Blotato y una tarea programada, por unos 49 USD/mes; para salir sola, la publicación queda sin revisión. | A medias: publicamos una imagen en Instagram y texto, enlace o foto en Facebook, sin carrusel, programación ni aprobación. | "Carruseles de la semana": de 5 a 7 propuestas que se aprueban en bloque desde el celular. |
| 07 Anuncios de Facebook desde uno que funciona | Biblioteca de anuncios de Meta, Claude y Higgsfield, con el criterio "activo desde hace 7 meses". | A medias: medimos la pauta propia (atribución de clic a WhatsApp, caché de anuncios y conversiones a Meta), pero no creamos variantes. | "De tu mejor anuncio, 4 variantes", con nuestras ventas por anuncio como criterio. |
| 08 Resumen cada mañana | Claude con Gmail, Google Calendar y una tarea programada, por 20 USD/mes. | No como producto, aunque existen las piezas (resúmenes, agenda, analítica y notificaciones). | "Resumen de la mañana por WhatsApp" con datos del negocio, sin leer el correo. |
| Recepcionista de voz (no vista) | Vapi, Retell, ElevenLabs o la voz de GoHighLevel, de unos 0,07 a 0,31 USD por minuto según el proveedor. | A medias: hay un prototipo en `voz/` y no se confirmó que agende. | Primero "nota de voz de WhatsApp → agente" (Whisper ya está instalado) y "llamada perdida → WhatsApp con enlace de agenda". |
| Web desde un enlace de Google Maps (no vista) | Copia de la ficha y sus reseñas más un generador de sitios. | No lo tenemos. | No copiarla: ofrecer una "página de campaña" generada desde el perfil de marca. |
| Correos en frío (no vista) | Instantly o Smartlead, desde 47 y 39 USD/mes. | No lo tenemos. | No ofrecerla: "reactivar contactos que ya te escribieron". |
| Segundo cerebro (no vista) | Obsidian con Claude Code. | A medias: hay base de conocimiento por agente y preguntas frecuentes aprendidas, pero falta el perfil de marca. | "Cerebro de marca" que lee toda generación (idea P5). |

**Cómo ofrecerlas como recetas listas para usar.**
- Una sola biblioteca de recetas para el cliente, aunque por dentro usen flujos, reglas, secuencias o automatizaciones (`estudio_ghl_social_automatizacion.md` §4).
- Cada receta muestra el resultado como título, su etapa, las piezas que activa, sus requisitos (canal conectado, plantilla aprobada, medio de pago en Meta), el tiempo de activación, el costo mensual estimado (tokens, mensajes, segundos de video) y su estado: "Lista", "Falta 1 pieza" o "En camino".
- Se activa con un asistente de cinco preguntas, trae variantes por rubro (consultorio, estética, taller, gimnasio, inmobiliaria, restaurante) y toda acción con efecto externo arranca en "pedir aprobación", con historial y motivo cuando una ejecución se omite.
- El primer lote usa piezas que ya existen: agenda por WhatsApp, comentario con palabra clave → mensaje → seguimiento, reactivación de contactos, confirmación de cita y venta ganada; después vienen la respuesta inmediata al lead de anuncio (falta `campaign_id` en `contacto_creado`) y "no asistió" (falta el evento).
- Antes de ofrecer recetas que escriben fuera de la ventana de 24 horas hay que confirmar el control de baja voluntaria y de ventana en la acción `enviar_whatsapp`, riesgo ya anotado en el estudio de GoHighLevel (§1).
- Para promocionarlas: una serie propia "10 recetas de MensajerIA" con el formato del carrusel, pantallas reales y el recuadro "Cómo activarlo", solo con recetas que hoy funcionan.

## 6. Cómo enriquece las tres etapas

Cada tabla se ordena primero por impacto (muy alto, alto, medio) y, dentro de cada nivel, por menor esfuerzo.

### 6.1 Planificación

| # | Idea | Impacto | Esfuerzo | Fuente |
|---|---|---|---|---|
| P1 | **Ideas desde tus conversaciones:** cada semana la IA propone como ideas y guiones las preguntas y objeciones que más se repiten en comentarios y chats; las preguntas frecuentes ya se extraen cada noche (`cron_jobs/aprender_conversaciones.py`). No se vio en ninguna herramienta leída. | Muy alto | Medio | MyClaw ("Empieza con inputs, no con posts"); "Customer Voice Ads" de Higgsfield |
| P2 | **Aprobación como compuerta por defecto:** estados borrador, en revisión, aprobada y programada; revisores sin cuenta por enlace o por WhatsApp con botones "Aprobar" y "Pedir cambios"; modos "basta uno" o "todos"; rechazo con comentario; revisión obligatoria si la pieza habla de precios, salud o temas legales o responde una queja. | Muy alto | Medio | Metricool (aprobación desde el plan Advanced), Zoho (publicador limitado), GoHighLevel (aprobación por enlace), MyClaw |
| P3 | **Lista de fidelidad para lo generado con IA:** el producto y su etiqueta coinciden con la foto, no se añadió nada inexistente, no hay personas sin permiso, precios y direcciones van como texto real y lleva la marca de IA; sin esas marcas la pieza no se programa. | Alto | Bajo | Guía inmobiliaria de Higgsfield (20-oct-2026); documentación de Ads Studio |
| P4 | **Guiones por estilo con nombres claros** (Reseña, Unboxing, Tutorial, Antes y después, En casa, Entrega, Prueba, De compras), en cuatro bloques (gancho, problema, solución, llamada a la acción) y con varios ganchos por pieza en cantidad configurable; alimentan el nivel 2 sin gasto generativo. | Alto | Bajo | Estilos UGC de Higgsfield (blog del 20-ago-2026); habilidad "Meta Ads" del catálogo de MyClaw |
| P5 | **Cerebro de marca:** el perfil de marca ya diseñado es el documento que lee toda generación; la IA propone cambios tras varias piezas aprobadas o rechazadas y solo se guardan con aprobación y versión. | Alto | Medio | Guía de Obsidian con Claude Code ("Agents read, humans write"); `metodologia_contenido.md` §5.1 |
| P6 | **Entrada mínima "pega el enlace o sube 3 fotos":** con el perfil de marca sale el paquete de la semana (un video vertical, un carrusel y dos imágenes) en el calendario, pendiente de aprobación. | Alto | Medio | Marketing Studio de Higgsfield; "Point it at anything, get a post" de Blotato |
| P7 | **Carruseles con plantillas propias** (HTML a imagen con los colores de la organización): lista numerada, mito o verdad, antes y después, pasos; todas las láminas en la misma proporción, porque la API recorta según la primera. | Alto | Medio | Carrusel "10 sistemas" y receta 06; documentación de publicación de Instagram |
| P8 | **"De tu mejor anuncio, 4 variantes":** se parte del anuncio propio con más conversaciones, citas y ventas medidas y se cambia una sola variable por variante (gancho, titular, formato o público). | Alto | Medio | Receta 07 del carrusel; Ad Multiplier de Higgsfield; atribución de clic a WhatsApp existente |
| P9 | **Objetivo del mes** en el calendario (alcance, mensajes, citas o ventas), que orienta las ideas y encabeza el reporte de Seguimiento. | Medio | Bajo | Guía de Dapta (paso 1: metas antes que herramientas) |
| P10 | **Costo visible y borrador barato:** se muestra el costo antes de generar, se ofrecen de 2 a 4 opciones por corrida, se aprueba sobre una vista previa de baja resolución y la versión final solo se renderiza al aprobar. | Medio | Bajo | Higgsfield (costo en el botón, `get_cost`); precios de 360p de Google y Luma |
| P11 | **Calificar el borrador** contra el perfil de marca antes de enviarlo a aprobación: puntaje, lineamientos aplicados y arreglos propuestos; la IA propone y nunca aprueba. | Medio | Medio | Cadena de habilidades de Blotato (calificador); `metodologia_contenido.md` §5.3 |

### 6.2 Publicación

| # | Idea | Impacto | Esfuerzo | Fuente |
|---|---|---|---|---|
| U1 | **Pantalla de publicación de TikTok conforme a sus reglas:** apodo del creador, privacidad elegida a mano y sin valor por defecto, interacciones apagadas, divulgación comercial, texto de confirmación de música, vista previa y sin marcas de agua, más la opción "enviar como borrador". Sirve para nuestra auditoría y para un atajo. | Muy alto | Medio | Content Sharing Guidelines de TikTok; formularios de Blotato y Zernio |
| U2 | **Cola programada propia:** la pieza aprobada cae en el siguiente espacio libre de cada red y sale a su hora aunque nadie esté conectado, con reclamo atómico y sin reintentos a ciegas. Es la brecha principal. | Muy alto | Alto | Blotato ("Queue it, or find the next open slot"), cola de Zoho, Social Planner de GoHighLevel; `publicacion_redes.md` §1; `repos_video_contenido.md` §2 (reclamo atómico) |
| U3 | **Salud de conexiones:** fecha de vencimiento por cuenta, avisos 30 y 15 días antes por correo y WhatsApp, y estados en claro ("Listo", "Falta método de pago", "Permiso revocado: reconectar"). | Alto | Bajo | Ayrshare (TikTok y LinkedIn piden reautorizar cada año), Zernio, Dapta |
| U4 | **Pauta con orden desde el inicio:** nomenclatura obligatoria (RED_Objetivo_Audiencia_Oferta_Fecha), generador de UTM, lista previa al lanzamiento y, de una vez, la etiqueta de campaña y el flujo de recepción (clic a WhatsApp o formulario, bienvenida, asignación). | Alto | Bajo | Habilidades "Paid Ads" y "Meta Ads" del catálogo de MyClaw; TACTO |
| U5 | **Enlace de conexión que caduca**, enviado por WhatsApp o correo, con código QR para terminar en el teléfono y una pantalla previa de confianza (permisos, contraseñas que no guardamos, cómo revocar). | Alto | Medio | Enlaces de invitación de Blotato; Ayrshare Connect (de 5 minutos a 48 horas); QR de Zernio |
| U6 | **Reencuadre por red con ffmpeg** al programar (9:16 para TikTok, Reels y Shorts; 1:1 o 16:9 para el resto) y reencuadre generativo solo como respaldo de pago. | Medio | Bajo | Reframe de Higgsfield; reencuadre de Luma |
| U7 | **Botón "Pausar todo" por marca** (crisis, duelo, feriado) que detiene publicaciones y respuestas automáticas. | Medio | Bajo | Zoho Social; `metodologia_contenido.md` §4 |
| U8 | **Marca "hecho con IA" desde la planificación**, que se traduce al campo de cada red (por ejemplo `is_aigc` en TikTok) y no se pierde al recodificar. | Medio | Bajo | Ayrshare, Metricool; `metodologia_contenido.md` §2.2 |
| U9 | **Prueba en seco al aprobar:** se valida contra las reglas de cada red (proporción del carrusel, número de elementos, duración, cupo diario) antes de la hora y se avisa qué fallaría. Meta indicó hasta 20 elementos por carrusel en la lectura del 26-nov y `publicacion_redes.md` dice 10: verificar. | Medio | Medio | Zernio; documentación de publicación de Instagram |
| U10 | **Estados honestos y cupos visibles:** publicado, publicado con advertencias o fallido; se comprueba si salió antes de reintentar y se muestra cuántas publicaciones quedan hoy (Instagram 100 o 50 en 24 horas, Reels de Facebook 30, YouTube 100 subidas diarias por proyecto, compartidas por todas las empresas porque el proyecto es uno). | Medio | Medio | Ayrshare, Blotato, ayuda de Metricool; `metodologia_contenido.md` §2.3 |
| U11 | **Mejor hora con datos propios** (cuándo llegan los comentarios y chats de esa marca), diciendo de dónde sale el dato y sin sugerir horas los primeros 7 días. | Medio | Medio | Metricool (usa estudios generales en LinkedIn y YouTube), SmartQ de Zoho, guía de Dapta |

### 6.3 Seguimiento

| # | Idea | Impacto | Esfuerzo | Fuente |
|---|---|---|---|---|
| S1 | **Palabra clave por pieza:** al publicar se crea sola la regla comentario → mensaje con enlace (`ReglaComentario` ya existe) con su etiqueta de origen; para eso el paso "publicar" debe devolver el identificador de la publicación. | Muy alto | Medio | Lector del carrusel; `publicacion_redes.md` §2.7 |
| S2 | **Reporte "qué pieza vendió":** comentarios, mensajes con enlace, citas y ventas por pieza y variante, con su costo de producción (modelo, segundos, costo); la ganadora se propone para pauta. | Muy alto | Medio | Higgsfield solo predice ("Virality Predictor"); Zoho promete ingresos por red uniendo dos productos; TACTO ("ventas, no likes") |
| S3 | **Receta "pregunta de precio":** un comentario o mensaje con "precio" o "cuánto cuesta" recibe el precio o el enlace al cotizador y pasa a una persona si vuelve a preguntar. | Alto | Bajo | Guía de automatizayescala; ejemplo "GUÍA" de Metricool |
| S4 | **Intención y agente por fases:** se etiqueta cada comentario y chat (precio, cita, queja, soporte, spam); primero el agente redacta y una persona envía, luego responde solo en intenciones claras; quejas y datos personales van siempre a una persona, y nunca se dispara por una palabra suelta si el tono es queja o sarcasmo. | Alto | Medio | Guía de MyClaw (cuatro semanas, modo borrador); caso "Gracias" del artículo de Zoho |
| S5 | **Informe semanal del lunes** por WhatsApp o correo: temas con interacción real, redes y formatos que funcionaron, comentarios que deben volverse contenido, qué probar y qué campaña trajo citas y ventas, con el botón "armar el calendario de la próxima semana". | Alto | Medio | MyClaw ("Cierra el ciclo con informes"); guía de automatizayescala |
| S6 | **Resumen de la mañana por WhatsApp** para el dueño: chats sin responder, citas del día, prospectos de ayer por campaña, comentarios pendientes y piezas por aprobar con botones. Fuera de la ventana de 24 horas es una plantilla de utilidad que Meta cobra. | Alto | Medio | Receta 08 del carrusel |
| S7 | **Devolver a Meta la cita cumplida** además de la venta (`meta/capi.py` ya envía Lead y Purchase), para que la pauta optimice por citas reales. Por confirmar en Meta: Dapta afirma que el conjunto de datos de WhatsApp ya no acepta Lead ni Schedule. | Alto | Medio | Documentación de Dapta (conversiones de clic a WhatsApp); estudio de GoHighLevel (plantilla 8) |
| S8 | **Formularios de anuncios de Meta directo al CRM:** se validan teléfono y correo, se mapean campos, se etiqueta por anuncio, se asigna asesor y se responde por WhatsApp con plantilla y consentimiento; el permiso de lectura de formularios está por confirmar. | Alto | Medio | TACTO; `repos_video_contenido.md` §14 |
| S9 | **Tiempo de primera respuesta** por canal y porcentaje atendido fuera de horario, publicado como promesa con número propio. | Medio | Bajo | Dapta ("Reach new ad leads within 60 seconds"); TACTO |
| S10 | **Posventa:** pedir reseña o referido tras una cita cumplida o una venta ganada y recordar las cotizaciones sin respuesta. | Medio | Bajo | Nucleus ("Reseñas y referidos"); estudio de GoHighLevel (plantillas 4 y 8) |
| S11 | **Comentario → mensaje más completo:** hasta 3 botones, correo antes del enlace (crea el contacto), condición "debe seguir la cuenta", retraso configurable y contadores de activadas, completadas y fallidas con tasa de clics, con una respuesta privada por comentario en 7 días. Metricool dice que en Instagram el primer mensaje solo admite texto: verificar en Meta. | Medio | Medio | Blotato; Flows de Metricool |

### 6.4 Transversal

- **Nivel 3 como adaptador intercambiable:** interfaz única (generar, estado, costo), webhook verificado con sondeo de respaldo, copia del archivo antes de 7 días, cola del tamaño de la concurrencia de la cuenta y precios como configuración con fecha (documentación de Higgsfield; Runway como segundo proveedor).
- **Una unidad de consumo** con equivalencias en la página de precios (respuesta de IA, imagen, guion, video por plantilla, segundo de clip), tope y alertas por empresa y una línea aparte para lo que cobra Meta por WhatsApp (Dapta, Runway, Postiz; `ConsumoTokenIA` y `AlertaConsumoIA` ya existen según `publicacion_redes.md` §5).
- **Política pública de automatización responsable** (sin seguir en masa, sin "me gusta" automáticos, sin mensajes masivos, sin publicar sin aprobación y solo con API oficiales) y una página por red con permisos, revocación y borrado de datos (MyClaw; página /sms/ de Nucleus; obligaciones de Meta en `publicacion_redes.md`). Que ayuden en las revisiones es una suposición.
- **Servidor MCP propio, más adelante:** lectura y borradores para revisión, con pares de vista previa y confirmación; es el canal por el que hoy se difunden las recetas (Higgsfield, Blotato, Metricool, Dapta y GoHighLevel ya lo tienen).

## 7. Mensajes comerciales y patrones de interfaz

**Mensajes que vale adoptar.**
- "De la publicación a la venta" y "Publicar es el paso 2 de 3": ninguna referencia leída une pieza, publicación, conversación y venta en un solo producto (Metricool, Blotato y Dapta se quedan antes; Zoho usa tres productos).
- "La IA propone, tú apruebas", adaptado de "la IA redacta, los humanos aprueban" (MyClaw).
- "Mide ventas, no likes" (TACTO) y "No adivines qué anuncio funciona por el tiempo que lleva activo: mira cuál te trajo ventas" (respuesta a la receta 07).
- "Un solo sistema en español en lugar de cuatro o cinco suscripciones", con la suma leída (unos 175 USD/mes más consumo) y su fecha.
- Precio en dólares con una unidad de consumo y sus equivalencias, aviso antes de cada renovación y cancelación en un clic: es justo donde Higgsfield acumula reseñas de una estrella y donde Dapta deja las equivalencias solo en su documentación.

**Patrones de interfaz que vale adoptar.**
- Tres pasos numerados (Planifica, Publica, Da seguimiento) con un resultado visible cada uno y un solo botón (formato de Nucleus), con tres garantías verdaderas junto al botón.
- Una demostración con la lista de pasos a la izquierda y la pantalla de cada paso a la derecha, que termina en el CRM (etiqueta, cita, etapa del embudo); en celular, una versión vertical por pasos (Dapta).
- Una tarjeta por función con su mini-pantalla dibujada y, en las respuestas automáticas, los contadores de activadas, completadas y fallidas (Blotato).
- Piezas terminadas de cada nivel de video antes que el editor (Higgsfield), capturas reales en español junto a cada apartado (Zoho) e insignias de estado por red ("Beta", "En camino") como los sellos "NEW" de Higgsfield.
- WhatsApp como acción principal con mensaje prellenado según el origen, atendido por nuestro agente y registrado en el embudo (Nucleus).
- "En corto:" como primera línea de cada sección (TACTO), preguntas frecuentes en acordeón con "¿para quién no es?" (Blotato) y casos antes y ahora con nombre, cargo y ciudad.

**Evitar.**
- Ventanas emergentes a pantalla completa, avisos de cookies en inglés y cuentas regresivas antes de decir qué es el producto (Dapta, Metricool, Higgsfield); botones flotantes o barras fijas que tapan texto (TACTO, Blotato) y `user-scalable=no` (Higgsfield).
- Cifras distintas en la misma página (Blotato: 11 y 10 redes; Dapta: 50.000 y 20.000 empresas), superlativos sin prueba, casos anónimos, secciones vacías y años en los títulos.
- "Ilimitado" con asterisco, "a la medida", "publicaciones automáticas" sin revisión, "en el segundo exacto" y "este fin de semana".
- El tono de reemplazar creativos (rechazo a Higgsfield recogido por The Register) y el vocabulario de desarrolladores ("para agentes de IA", motores, habilidades, créditos de cómputo).

## 8. Qué NO hacer

- **Extraer datos ajenos.** No raspar la Biblioteca de anuncios de Meta: sus condiciones (§3.2.3) prohíben recopilar datos por medios automatizados sin permiso, y su API solo devuelve anuncios comerciales entregados en la Unión Europea, así que no hay vía oficial para los comerciales de Latinoamérica. No copiar fichas, reseñas ni fotos de Google Maps ni armar listas de prospección desde Maps (políticas de Places API; condiciones de Maps del 27-ene-2026). No vigilar Reddit, X o perfiles ajenos con un navegador automatizado.
- **Contactar sin consentimiento.** Nada de correos en frío, mensajes directos masivos, seguir o dejar de seguir en automático, "me gusta" automáticos ni solicitudes de conexión en serie, aunque el artículo de Zoho los presente como automatizables. En WhatsApp, fuera de las 24 horas solo plantilla y con opt-in; desde el 1-oct-2026 Meta cobra los mensajes de servicio que pasan de 1.000 gratis por número al mes.
- **TikTok.** No publicar sin la pantalla humana (privacidad elegida a mano, sin valores por defecto); no presentar la app como herramienta para las cuentas del propio equipo, que TikTok declara no aceptable; no entregar el secreto de la app a servicios de "aprobación garantizada".
- **Higgsfield.** No producir piezas de clientes con la suscripción o el conector (compartir la cuenta y revender están prohibidos); no exponer llaves; no ofrecer avatares, lip sync ni voz clonada sin verificación y consentimiento documentado; no quitar marcas ni metadatos; no generar inmuebles o productos con elementos inexistentes, y poner siempre precios y direcciones como texto real.
- **Promesas imposibles.** "Ilimitado"; "responde cada mensaje al instante" sin aclarar ventana, plantillas y tarifas; "publica solo cada mañana"; TikTok público antes de la auditoría; tiempos de generación garantizados (no hay SLA); métricas que la API no entrega, como retención, guardados y clics en TikTok (`metodologia_contenido.md` §3); cifras de terceros sin fuente primaria.
- **Arquitectura.** No abrir un mercado de automatizaciones de terceros que toquen cuentas de clientes ni ofrecer agentes de uso general que actúen sobre ellas (los términos de MyClaw trasladan toda la responsabilidad al usuario); no incorporar código de Postiz (AGPL-3.0); no nombrar competidores en anuncios (suposición del lector: riesgo de reclamos).

## 9. Decisiones para el dueño

1. **Video generativo con Higgsfield.** Recomendación: sí, por la API y después de los niveles 1 y 2; antes, un mes de uso interno con el plan Plus y el conector para demos y prompts; Wan 3.0 como modo económico, Seedance 2.5 como premium y Runway de respaldo; confirmación escrita de Higgsfield y revisión legal de la sección 4 de sus términos de API. Sin avatares ni voz clonada por ahora.
2. **TikTok mientras sale la auditoría.** Recomendación: pedir ya la auditoría como producto para marcas y creadores de terceros y construir la pantalla conforme; solo si el dueño acepta que el cliente vea "Zernio" al autorizar, un piloto con las dos cuentas gratuitas y fecha de fin. YouTube y LinkedIn personal, con app propia desde ahora; páginas de LinkedIn, con el nivel de desarrollo.
3. **Biblioteca de recetas.** Recomendación: lanzarla con las cinco que ya funcionan, con estado y costo visibles, y completar las dos piezas pequeñas (`campaign_id` en `contacto_creado` y el evento "no asistió").
4. **Aprobación por defecto.** Recomendación: ninguna pieza sale sin aprobación salvo que la empresa elija otro nivel; aprobador externo por enlace o WhatsApp y revisión obligatoria en precios, salud, temas legales y quejas.
5. **Precio y consumo.** Recomendación: precio publicado en dólares, una unidad de consumo con equivalencias en la misma página, paquetes de segundos de video, nada de "ilimitado", aviso antes de renovar y cancelación en un clic.
6. **Mensaje y canal en Ecuador.** Recomendación: "de la publicación a la venta", landing de tres etapas, WhatsApp atendido por nuestro agente como acción principal, anuncios de Google por la intención de cada etapa y casos ecuatorianos con permiso; el MCP propio, más adelante.

## 10. Fuentes

Las páginas externas se leyeron el 26-nov-2026 a través de los lectores del diario; las citas en inglés son las que devolvió esa lectura.
- **Base:** diario `/root/.claude/projects/-home-fastchat/913182bc-9e8f-4589-994d-65240b474cba/subagents/workflows/wf_feb0d22a-740/journal.jsonl`; capturas en `/home/fastchat/staging_diseno/referencias_ui/automatizacion/`; `.ai/docs/metodologia_contenido.md`, `publicacion_redes.md`, `repos_video_contenido.md` y `estudio_ghl_social_automatizacion.md`; código: `whatsapp/models.py` (`ReglaComentario`, `AnuncioMetaCache`), `meta/capi.py`, `meta/instagram.py`, `crm/funciones_agenda.py`, `agenda/chatbot_handlers.py`, `cron_jobs/aprender_conversaciones.py`, `cron_jobs/enviar_recordatorios_turnos.py` y `voz/`.
- **Higgsfield:** https://higgsfield.ai/ · https://higgsfield.ai/pricing.md · https://higgsfield.ai/ai-marketing-video-maker · https://higgsfield.ai/ad-multiplier · https://higgsfield.ai/mcp · https://open.higgsfield.ai/pricing · https://docs.higgsfield.ai/docs/llms.txt · https://docs.higgsfield.ai/docs/models/ads-studio/generate.md · https://higgsfield.ai/terms-of-use-agreement · https://open.higgsfield.ai/terms-of-service · https://higgsfield.ai/blog/ai-real-estate-videos-from-photos · https://higgsfield.ai/blog/how-to-make-ai-ugc-videos · https://higgsfield.ai/blog/higgsfield-pricing-explained · https://www.trustpilot.com/review/higgsfield.ai · https://www.theregister.com/2026/02/06/higgsfield_ai_job_loss/ · https://nofilmschool.com/ai-video
- **Alternativas de video:** https://docs.dev.runwayml.com/guides/pricing/ · https://aistudio.google.com/docs/pricing · https://lumalabs.ai/api/pricing · https://platform.minimax.io/docs/pricing/overview (vía `publicacion_redes.md` §5)
- **Publicadores:** https://zernio.com/pricing · https://docs.zernio.com/multi-tenant/own-apps.mdx · https://docs.zernio.com/guides/connecting-accounts.mdx · https://zernio.com/tos · https://www.ayrshare.com/pricing/ · https://www.ayrshare.com/connect/ · https://www.ayrshare.com/terms/ · https://www.blotato.com/ · https://www.blotato.com/pricing · https://help.blotato.com/llms.txt · https://postiz.com/pricing · https://postiz.com/terms · https://metricool.com/pricing/
- **Reglas de las plataformas:** https://developers.tiktok.com/doc/content-sharing-guidelines · https://developers.google.com/youtube/v3/revision_history · https://support.google.com/cloud/answer/7454865 · https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin · https://learn.microsoft.com/en-us/linkedin/marketing/increasing-access · https://developers.facebook.com/documentation/instagram-platform/content-publishing.md · https://developers.facebook.com/docs/graph-api/reference/ads_archive/ · https://www.facebook.com/legal/terms · https://developers.google.com/maps/documentation/places/web-service/policies · https://www.google.com/help/terms_maps/ · https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing.md
- **Competidores y guías:** https://nucleusailabs.ai/ecuador · https://nucleusailabs.ai/ecuador/privacidad/ · https://dapta.ai/es/blog-posts/automate-social-media-ai-guide/ · https://dapta.ai/pricing/ · https://docs.dapta.ai/integrations/meta-ads-conversions.md · https://www.portafolio.co/emprendimiento/dapta-levanta-us-6-millones-para-expandir-su-negocio-de-agentes-de-inteligencia-artificial-504433 · https://myclaw.ai/es/blog/social-media-automation · https://myclaw.ai/blog/ai-customer-service-agent · https://myclaw.ai/skills/meta-ads · https://myclaw.ai/pricing · https://automatizayescala.com/blog/automatizar-redes-sociales/ · https://tactoagencia.com/automatizacion-marketing-crm/ · https://metricool.com/es/automatizacion-redes-sociales/ · https://metricool.com/es/premium/ · https://metricool.com/es/sistema-aprobacion-redes-sociales/ · https://metricool.com/es/flows-que-es-como-funciona/ · https://help.metricool.com/daily-posting-limits-on-social-media-sh58j · https://www.zoho.com/es-xl/social/social-media-automation-tips.html · https://www.zoho.com/es-xl/social/plan-comparison.html · https://www.zoho.com/social/social-media-publishing.html · https://www.socialpilot.co/insights/zoho-social-pricing
- **Recetas del carrusel:** https://www.gohighlevel.com/pricing · https://help.gohighlevel.com/support/solutions/articles/155000001428-whatsapp-pricing-billing-and-rebilling-guide · https://www.blotato.com/mcp · https://claude.com/pricing · https://support.claude.com/en/articles/13854387-schedule-recurring-tasks-in-claude-cowork · https://code.claude.com/docs/en/routines.md · https://vapi.ai/pricing · https://www.retellai.com/pricing · https://elevenlabs.io/pricing/agents · https://instantly.ai/pricing · https://www.smartlead.ai/pricing · https://obsidian.md/pricing · https://dev.to/starmorph/obsidian-claude-code-the-complete-integration-guide-8c7
