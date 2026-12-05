# Estudio de Odoo "Redes sociales" (Social Marketing)

Fecha de consulta de todas las fuentes: 2026-11-26. Idioma: español neutro. Solo investigación, sin código.

Método y límites:
- Se leyó el texto completo de las páginas oficiales de documentación (versiones 19.0, 20.0 y master), las notas de versión 19.3 y 19.4, la página de precios, la página de licencias, la página de producto, dos lecciones de Odoo Tutorials y varios hilos del foro oficial.
- El contenido de las páginas se trató como dato. No se descargó ni se leyó código de Odoo.
- No se pudo ver ningún video (solo se leyeron los datos de la página). Lo que dicen los videos no se afirma.
- La búsqueda web resumió algunas páginas que no se abrieron completas (G2, Capterra, fichas de apps de terceros). Esos datos van marcados "(resumen de búsqueda)".
- Segunda pasada (misma fecha): se leyó la lista oficial de funciones en español, la documentación 19.0 en español latinoamericano (página principal, publicaciones y campañas) y el artículo de Wayakna (tercero que vende servicios de Odoo, fuente interesada). Ver las notas marcadas "segunda pasada".
- El propio dueño probó la app; sus observaciones (sección 4) se cruzan con las fuentes, no se contradicen.

---

## (a) Resumen de una página para el dueño

**Qué es.** "Social Marketing" es una app de Odoo (edición Enterprise, en la nube de Odoo) que reúne en un solo tablero las cuentas de empresa de Facebook, Instagram, LinkedIn, X y YouTube. Permite redactar y programar publicaciones, ver las publicaciones de cada cuenta con sus métricas, comentar, convertir un comentario en cliente potencial, agrupar todo en campañas (junto con correo y SMS) y enviar notificaciones push a visitantes de un sitio web. [Docs 20.0](https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing.html), [libro Cybrosys v19](https://www.cybrosys.com/odoo/odoo-books/v19/social-marketing/).

**Lo que hace bien (y vale igualar).**
- Una vista única "Feed" con una columna por cuenta, con seguimiento de actividad de cada cuenta.
- Publicar en varias cuentas a la vez con vista previa por red.
- Calendario, kanban, lista y tabla dinámica de las publicaciones.
- Campañas que unen publicaciones, correos, SMS y notificaciones, con métricas de ingresos, oportunidades y clics.
- Comentario convertido en cliente potencial con un clic.
- Novedades 2026 (versiones 19.3 y 19.4): asistente de IA para redactar, historias de Facebook e Instagram, orden de imágenes, LinkedIn personal, "primer comentario" programado, menciones. [Notas 19.3](https://www.odoo.com/odoo-19-3-release-notes), [notas 19.4](https://www.odoo.com/odoo-19-4-release-notes).

**Discrepancia que hay que tener presente.** La documentación oficial (incluida la 19.0 en español, [es_419](https://www.odoo.com/documentation/19.0/es_419/applications/marketing/social_marketing.html), y la 20.0) dice que "no puede agregar perfiles personales como flujo" y que la app es para cuentas empresariales. El dueño, en su prueba, vio la opción "LinkedIn cuenta personal", y las notas de la versión 19.4 anuncian "vincular tu cuenta personal de LinkedIn". La documentación está atrasada respecto al producto; para el resto de redes personales la regla sigue vigente (sin confirmar). El artículo de Wayakna repite la versión de la documentación ("no, intencionalmente") y por tanto también está desfasado.

**Lo que hace mal o no hace.**
- Experiencia de usuario: coincide con la queja del dueño. Es un formulario genérico de Odoo (campos sueltos, nombres técnicos como "Match all records", "Post on", "Streams", "Developer Accounts"), sin guía paso a paso. Ver sección (d).
- La documentación oficial está desfasada respecto al producto: la página 20.0 todavía dice que los perfiles personales no se pueden agregar, pero las notas 19.4 anuncian LinkedIn personal. Tampoco documenta YouTube ni el primer comentario.
- Conexión frágil: hilos del foro (2024 a 2025) reportan Instagram que se desconecta, error "No media ID" al publicar programado, y LinkedIn que no entrega el token. Ver sección (g).
- Límites declarados por Odoo: no maneja bien unas 40 páginas bajo una empresa, y en entornos multiempresa hay errores de permisos y desautenticación.
- No consta en la documentación revisada: bandeja de mensajes directos, respuesta automática a comentarios con mensaje privado, generación de imágenes o video con IA, TikTok, WhatsApp como canal de contenido.

**Qué significa para nosotros.** Odoo es una buena lista de funciones para no olvidar, pero su flujo es el ejemplo de lo que no copiar. Nuestra ventaja es hacerlo con lenguaje llano, una acción principal por pantalla, pasos guiados y la IA completa de contenido (texto, imágenes, video) que Odoo no tiene, más lo que ya existe en fastchat (respuestas a comentarios con mensaje privado, bandeja de mensajes).

**Sobre las aprobaciones de cada red (clave para la decisión de "app de la plataforma por red").** La documentación oficial no dice cómo conecta Odoo en la nube con Meta, LinkedIn o Google. Hay indicios de que Odoo ofrece una conexión lista para usar y, aparte, una sección "Developer Accounts" para que el cliente ponga sus propias credenciales. Es la misma decisión que tomó el dueño (app de la plataforma por red, con opción propia para Enterprise). Ver sección (c), con lo confirmado y lo inferido separados.

---

## (b) Mapa de funciones por red

Fuentes base: [docs 20.0 Social Marketing](https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing.html), [docs 20.0 Social posts](https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing/social_posts.html), [notas 19.3](https://www.odoo.com/odoo-19-3-release-notes), [notas 19.4](https://www.odoo.com/odoo-19-4-release-notes), [libro Cybrosys v19](https://www.cybrosys.com/odoo/odoo-books/v19/social-marketing/). "Docs" = documentación oficial. "Notas" = notas de versión oficiales. "Terceros" = no oficial.

| Función | Facebook (Página) | Instagram | LinkedIn | X (Twitter) | YouTube |
|---|---|---|---|---|---|
| Vincular cuenta | Sí. Debe ser administrador de la Página (docs). | Sí, por inicio de sesión de Facebook; la cuenta de Instagram debe estar enlazada a Facebook (docs). | Sí (docs). Personal: notas 19.4 lo anuncian; docs 20.0 dicen que no se puede (contradicción). | Sí (docs). | Sí (docs). |
| Publicar texto | Sí | Sin confirmar (pide imagen en la práctica; ver nota 1) | Sí (docs genéricas) | Sí; contador de caracteres (docs) | Sin confirmar en docs oficiales |
| Publicar imágenes | Sí | Sí (adjuntar imágenes; docs) | Sí | Sí | No aplica |
| Varias imágenes y orden | Notas 19.4: orden de imágenes al subir varias | Igual | Igual | Igual | No aplica |
| Video | Un hilo del foro dice que subir MP4 a Facebook, Instagram o LinkedIn da error y que el video solo funciona hacia YouTube (respuesta de foro, no oficial). Sin confirmar en docs. | Igual | Igual | Igual | Sí según el foro y según la prueba del dueño (título, descripción, privacidad, subir video). Docs oficiales no lo describen. |
| Historias | Sí (notas 19.4) | Sí (notas 19.4) | No consta | No consta | No consta |
| Programar ("Enviar ahora" o "Programar más tarde") | Sí (docs). | Sí (docs). Un hilo reporta que programadas fallan con "No media ID" si la cuenta se desconectó. | Sí (docs) | Sí (docs) | Sin confirmar |
| Primer comentario programado | Sí (notas 19.4) | Sí (notas 19.4) | Sin confirmar por red | Sin confirmar | Lo vio el dueño ("primer comentario"); docs no lo detallan. |
| Menciones | Sí (notas 19.3, "notificar cuentas o etiquetar personas"); por red sin confirmar | Igual | Igual | Igual | Sin confirmar |
| Asistente de IA para redactar | Texto (notas 19.4) | Texto | Texto | Texto | Texto |
| Ver publicaciones y métricas | Sí: tarjetas con me gusta, comentarios, compartidos, vistas (libro v19) | Sí | Sí | Sí | Sí |
| "Insights" de la cuenta (KPIs) | Enlace "Insights" por columna, si la plataforma los da (docs) | Igual | Igual | Igual | Igual |
| Comentar y responder | Sí: comentar desde la ventana de la publicación y "responder" (docs, libro v19) | Sí | Sí | Sí | Sí |
| Comentario a cliente potencial | Sí (docs: "Create Lead") | Sí | Sí | Sí | Sí |
| Mensajes directos | No consta en la documentación revisada | No consta | No consta | No consta | No consta |

Nota 1. La afirmación "pide imagen en Instagram" viene de módulos de terceros que dicen que la API de Instagram lo exige; no es afirmación de Odoo. Sin confirmar para el módulo oficial.

**Lista oficial de funciones (segunda pasada)** — [Funciones de Redes sociales](https://www.odoo.com/es/app/social-marketing-features): flujos de redes en el tablero; creación de leads y oportunidades desde cualquier publicación o comentario; **cuentas de desarrollador** ("usa tus propias cuentas de desarrollador"); **seguimiento de ingresos y leads por enlace** (cuántos ingresos y leads generó cada enlace de una publicación); **propietarios de la cuenta** (quién vinculó cada cuenta y creó cada flujo); visitantes en línea con contacto en un clic; solicitudes de chat en vivo a visitantes (el mensaje aparece en su siguiente acción en una página con seguimiento). La página no menciona IA, YouTube, historias ni primer comentario (es una lista breve y general).

**Funciones transversales (no son de una red):**
- Vistas de publicaciones: kanban, calendario, lista y tabla dinámica; el calendario permite hacer clic en un día para crear una publicación en esa fecha (docs).
- Estados de la publicación: Borrador, Programada, Publicando, Publicada (libro v19). El dueño vio Borrador, Planeado, Publicado.
- Campañas: tablero por etapas (Nueva, Programada, Diseño, Enviada, según libro v19), con responsable y etiquetas; botones para agregar correo, SMS, publicación social y notificación push; botones inteligentes con ingresos, cotizaciones, oportunidades y clics (docs, libro v19). Requiere las apps Email Marketing y SMS Marketing para esas opciones.
- Notificaciones push web: solo con la app Website de Odoo; título, URL de destino, ícono, "hora local del visitante" y filtro de destinatarios con reglas "si... entonces" (docs 20.0 y 13.0). [Docs push 13.0](https://www.odoo.com/documentation/user/13.0/uk/social_marketing/overview/push_notifications.html).
- Visitantes: lista de visitantes del sitio con envío de correo o SMS si ya son contactos (docs).
- Chat en vivo: app aparte, con canales, operadores, reglas de canal y un widget (también para sitios fuera de Odoo); los operadores cuentan para la facturación de usuarios (docs). [Docs 19.0 chat en vivo](https://www.odoo.com/documentation/19.0/applications/websites/livechat.html).
- Automatización: la configuración de etapas de campaña incluye "Automatizar" (libro v19). No se leyó la documentación de Marketing Automation; el detalle de las reglas "cuando... entonces" que vio el dueño queda sin confirmar con fuente.
- Enlaces rastreados: el contador de clics por publicación y por campaña aparece en docs y libro; la documentación de enlaces rastreados no se leyó (sin confirmar el detalle).
- Configuración y demo: "Modo demostración" para probar con datos de ejemplo y "Developer Accounts" (solo con modo desarrollador). Fuente de terceros: [Cybrosys v18](https://www.cybrosys.com/odoo/odoo-books/v18/social-marketing/configuration/), [Cybrosys v19](https://www.cybrosys.com/odoo/odoo-books/v19/social-marketing/).

**Roles.** Existe una pregunta del foro sobre "Social User" y "Social Manager" (el contenido no se pudo leer; solo consta que existen esos roles): [foro 288251](https://odoo.com/forum/help-1/what-is-the-role-of-social-user-and-social-manager-in-social-marketing-module-288251).

**Requisitos y límites por red declarados:**
- Facebook: ser administrador de la Página (docs 20.0).
- Instagram: cuenta enlazada a una Página de Facebook (docs 20.0; mensajes de error del foro lo confirman).
- Perfiles personales: no se pueden agregar como flujo (docs 20.0). Contradicho por las notas 19.4 para LinkedIn.
- ~40 páginas bajo una empresa: Odoo no lo maneja bien; en multiempresa, si cada empresa no activa la página, error de permisos; si no se autorizan todas las páginas a la vez, se pierde la autenticación y los Insights hasta eliminar y volver a crear el flujo (docs 20.0).

---

## (c) Cómo gestiona las aprobaciones de cada red

**Confirmado (con fuente):**
1. Al vincular, Odoo lleva al usuario a la página de autorización de la red y vuelve al Feed; no pide crear una app de desarrollador en ese paso. [Docs 20.0](https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing.html).
2. La lista oficial de funciones confirma la función "Cuentas de desarrollador": usar tus propias cuentas de desarrollador en el tablero, con credenciales tomadas de la sección de desarrollador de tus cuentas profesionales ([funciones, 2026-11-26](https://www.odoo.com/es/app/social-marketing-features)). Existe la sección "Developer Accounts" en la configuración de Social Marketing (visible con modo desarrollador), donde "se agregan credenciales de la sección de desarrollador de las cuentas profesionales". Es el lugar donde el cliente pone credenciales propias. [Cybrosys v18](https://www.cybrosys.com/odoo/odoo-books/v18/social-marketing/configuration/), [Cybrosys v19](https://www.cybrosys.com/odoo/odoo-books/v19/social-marketing/) (terceros, pero concuerdan; un hilo oficial del foro también la menciona: [foro 254361](https://www.odoo.com/forum/help-1/configure-social-marketing-settings-254361)).
3. Una guía de terceros de Odoo 15 describe el interruptor "Use your own" para LinkedIn (ID y secreto de la app) y X (clave y secreto del consumidor) y dice que las cuentas de desarrollador no son obligatorias. [Cybrosys v15](https://www.cybrosys.com/odoo/odoo-books/odoo-book-v15/odoo-social-marketing/configurations/) (resumen de búsqueda; versión antigua).
4. Un usuario del foro que conectó su propia app de LinkedIn reporta "LinkedIn did not provide a valid access token"; una respuesta dice que hace falta solicitar el acceso a la API de publicidad de LinkedIn. En el mismo mensaje dice que Facebook y YouTube funcionaron. Es una prueba de que, al usar app propia, el cliente hereda el proceso de aprobación de cada red. [Foro 277045](https://www.odoo.com/forum/help-1/issue-connecting-linkedin-developer-account-to-odoo-social-marketing-277045).

**Inferido (no confirmado oficialmente):**
- En Odoo en la nube, lo probable es que la conexión por defecto use una app registrada por Odoo (por eso el cliente no crea nada) y que "Developer Accounts" sea la vía para usar una app propia, sobre todo en instalación propia (on-premise). Ningún documento oficial lo afirma de forma directa. Por memoria (no verificada, la búsqueda no lo encontró) el servicio intermediario de Odoo se llama `social.api.odoo.com`; no lo usar como dato hasta confirmarlo con una prueba en una instancia real.
- Módulos de terceros para Instagram, Facebook y TikTok funcionan al revés: piden App ID y App Secret del cliente y una URL de redirección. Eso indica que, sin el intermediario de Odoo, la app propia es obligatoria. [Ejemplo, d_social_facebook v19](https://apps.odoo.com/apps/modules/19.0/d_social_facebook), [crowe_social_tiktok](https://apps.odoo.com/apps/modules/19.0/crowe_social_tiktok).

**Cómo comprobarlo (barato):** en la prueba de Odoo que ya tiene el dueño, abrir Configuración, activar modo desarrollador y mirar si "Developer Accounts" tiene campos vacíos por red y si al vincular Facebook aparece el nombre de la app de Odoo en la pantalla de permisos de Meta (la pantalla dice "Odoo" o el nombre de la app). Con eso queda resuelto en minutos.

**Qué implica para nuestra decisión (app de la plataforma por red):**
- El modelo "app de la plataforma, el cliente solo autoriza" es el mismo que parece usar Odoo en la nube. Es válido y es lo que el cliente espera.
- Odoo dejó, además, la puerta abierta a credenciales propias. Conviene tener lo mismo para el plan Enterprise o instancia propia.
- El costo oculto que sufren los usuarios de Odoo es la fragilidad al reconectar (sección g). La app de la plataforma debe mostrar el estado de cada conexión y avisar antes de que venza.

---

## (d) Recorrido de uso paso a paso y crítica de experiencia de usuario

Basado en lo que probó el dueño y en lo que dice la documentación. La crítica de interfaz parte de la opinión del dueño ("no están entendibles las acciones, UX fea y terrible"); donde Odoo no documenta algo, se juzga solo por lo que describe la prueba.

### Recorrido en Odoo

| Paso | Qué hace Odoo | Problema para el usuario | Propuesta para fastchat |
|---|---|---|---|
| 1. Registro | Un paso, con subdominio propio por empresa y acceso inmediato. | Ninguno grave; es un acierto. | Igualar: crear cuenta en un paso y entrar ya. Mostrar una pantalla "Empecemos" con tres tareas, no un panel vacío. |
| 2. Inicio | Íconos grandes de las apps. | Íconos sin explicación de qué hace cada uno; mezcla de apps no relacionadas. | Inicio con "Lo que sigue": 1 tarea principal ("Conectar tu primera red") y, después, "Escribir tu primera publicación". |
| 3. Conectar redes | Una tarjeta por red con botón "Link account"; también "Add a Stream" desde el Feed. Dos entradas distintas para lo mismo. | "Stream", "Social account" y "Social media" son tres conceptos casi iguales. No explica qué permisos pide cada red ni qué falta (por ejemplo, Página de Facebook). | Una sola entrada: "Conectar mis redes". Tarjeta por red con una frase de qué se podrá hacer ("Publicar en tu página, responder comentarios"), qué se necesita ("Ser administrador de la página") y un solo botón "Conectar Facebook". Tras conectar: marca verde con nombre de la cuenta y botón "Probar publicación". |
| 4. Feed | Columna por cuenta con resumen. | Columnas anchas e iguales; en pantalla pequeña es un desplazamiento horizontal. Mezcla "ver lo publicado" con "interactuar". Botón de sincronizar sin explicar. | Pantalla "Mis redes": una tarjeta por cuenta con 3 números (seguidores, alcance, interacciones de la semana) y un enlace "Ver publicaciones". La pantalla de interacción (comentarios) va aparte y se llama "Comentarios". |
| 5. Nueva publicación | Formulario largo: empresa, "Post on" con casillas, mensaje, imágenes, campaña, "When", opciones push, una pestaña por red. | Todo a la vez. Campos opcionales con el mismo peso que los obligatorios. Vista previa solo al salir del campo de mensaje. Términos en inglés ("Post on", "When", "Match all records") y técnicos. | Asistente de 4 pasos con una acción principal por paso: (1) "¿Dónde quieres publicar?" casillas de cuentas; (2) "¿Qué quieres decir?" texto + "Ayúdame a escribirlo" con IA + subir foto o video; (3) "¿Cuándo?" "Ahora" o "Programar" con fecha y hora; (4) "Revisar" con vista previa por red y botón "Publicar". Lo avanzado (campaña, primer comentario, ajustes por red) bajo "Más opciones", cerrado por defecto. |
| 6. Opciones por red | Una pestaña por red (en YouTube: título, descripción, privacidad, subir video, primer comentario). | El usuario no sabe si debe llenar cada pestaña; los errores aparecen al publicar. | Solo mostrar la pestaña de la red que realmente necesita datos extra (YouTube: título y privacidad). Marcar con un punto rojo la red a la que le falta algo y decir qué ("Falta el título del video"). Validar antes del paso 4. |
| 7. Estados | Borrador, Planeado, Publicado; botón de duplicar; historial con notas internas. | "Planeado" y "Programado" suenan igual. No se ve quién cambió qué. | Cuatro etiquetas con color y frase: Borrador (gris), Programada (azul, con fecha), Publicada (verde), Con error (rojo, con motivo y botón "Reintentar"). "Duplicar" se llama "Usar como base". Historial con "Nota para el equipo". |
| 8. Calendario | Vista calendario y kanban y lista y tabla dinámica. | Cuatro vistas que obligan a elegir. Tabla dinámica es para analistas. | Dos vistas: "Calendario" (por defecto) y "Lista". Arrastrar una publicación a otro día para reprogramar. La tabla dinámica se reemplaza por 3 tarjetas de resumen. |
| 9. Campañas | Tablero con etapas (Nueva, Programada, Diseño, Enviada). | La etapa es manual y no refleja el estado real. Mezcla correo, SMS y social en una ficha. | Campaña = una carpeta con nombre y objetivo; el estado se calcula (cuántas publicaciones, cuántas salieron). |
| 10. Comentarios | Se abre la publicación y se responde desde la ventana; "Create Lead" en el menú de tres puntos. | Acción importante escondida en un menú de tres puntos. No hay respuesta automática ni bandeja unificada. | "Comentarios": bandeja única con tres botones visibles: "Responder", "Responder por mensaje privado", "Pasar a contacto". Ya existe la lógica en fastchat; solo falta ponerle esta cara. |
| 11. Automatización | Reglas "cuando... entonces". | Constructor genérico, con condiciones en forma de ecuación. | Plantillas listas ("Cuando alguien comente 'precio', enviarle el catálogo por mensaje privado") con campos para completar, no un constructor vacío. |
| 12. Asistente de IA lateral | Panel de IA. | Es genérico y vive aparte de la acción. Solo escribe texto (notas 19.4). | La IA vive dentro del paso "¿Qué quieres decir?" con botones concretos: "Escribirlo por mí", "Hacerlo más corto", "Cambiar el tono", "Crear una imagen". |

### Principios de claridad para el módulo de fastchat

1. **Nombres de acciones en lenguaje llano.** Verbos del usuario, no sustantivos del sistema:
   - "Conectar mis redes" (no "Streams", "Social accounts" ni "Developer accounts").
   - "Escribir publicación", "Programar", "Publicar ahora", "Usar como base", "Reintentar".
   - "Comentarios" y "Mensajes" como bandejas separadas.
   - "Pasar a contacto" (en vez de "Create lead").
   - Nunca mostrar "token", "webhook", "scope" ni "app ID" al cliente final.
2. **Una acción principal por pantalla.** Un solo botón relleno de color por pantalla; lo secundario va en gris. Si hay más de una cosa que decidir, es otra pantalla.
3. **Pasos guiados con avance visible.** Para conectar y para publicar: "Paso 2 de 4", botón "Atrás" siempre visible, sin perder lo escrito.
4. **Errores que dicen qué hacer.** En vez de "400 Bad Request", mostrar "Tu cuenta de Instagram se desconectó. Toca aquí para volver a conectarla" y que la publicación programada quede guardada, no perdida. Los usuarios de Odoo sufren justamente esto (sección g).
5. **Estado de conexión siempre a la vista.** Etiqueta "Conectada", "Por vencer" o "Desconectada" en cada cuenta y aviso por correo y dentro de la app antes de que falle.
6. **Vista previa fiel.** La vista previa por red aparece mientras se escribe, no al salir del campo.

### Versión para celular y tablet

- **Celular (menos de 600 px):**
  - El asistente de publicación ocupa toda la pantalla, un paso por pantalla, botón principal fijo abajo ("Siguiente", luego "Publicar").
  - "Mis redes" es una lista vertical de tarjetas, no columnas con desplazamiento horizontal.
  - El calendario cambia a una lista agrupada por día con un botón flotante "+".
  - Subir foto o video desde la cámara o galería con un toque.
  - Aprobar o reprogramar con un gesto; objetivos táctiles de al menos 44 px.
- **Tablet (600 a 1024 px):**
  - Dos paneles: a la izquierda el asistente o el texto, a la derecha la vista previa por red.
  - El calendario muestra la semana con arrastrar y soltar.
  - La bandeja de comentarios es lista a la izquierda y detalle a la derecha.
- **Escritorio:** lo mismo que tablet, con el calendario mensual y la columna de "Siguientes publicaciones".
- Odoo no documenta una versión móvil específica de esta app (sin confirmar); la crítica de celular y tablet es propuesta nuestra, no observación de Odoo.

---

## (e) Tabla "igualar / mejorar / no copiar"

| Elemento de Odoo | Decisión | Detalle |
|---|---|---|
| Ingresos y leads por enlace de cada publicación (lista oficial) | Igualar | Enlace corto por publicación con "contactos" y "ventas" atribuidos; fastchat ya tiene contactos y pipeline. |
| Propietario de cada cuenta conectada (lista oficial) | Igualar | Mostrar "Conectada por: nombre" para saber a quién pedir que reconecte. |
| Credenciales propias de desarrollador (lista oficial) | Igualar para plan Enterprise | App de la plataforma por defecto; credenciales propias opcionales. |
| Registro en un paso con subdominio y acceso inmediato | Igualar | Mantener cero fricción. Subdominio por empresa ya es parte del diseño multiempresa. |
| Tarjeta por red con botón de vincular | Igualar | Agregar qué permite hacer, qué requiere y estado de la conexión. |
| Feed con una columna por cuenta | Mejorar | Tarjeta por cuenta con 3 números; columnas solo en pantallas grandes. |
| Publicar en varias cuentas a la vez | Igualar | Casillas de cuentas en el primer paso del asistente. |
| Vista previa por red | Mejorar | En vivo, mientras se escribe. |
| Programar con fecha y hora | Igualar | Con zona horaria visible y reprogramar arrastrando en el calendario. |
| Calendario, kanban, lista, tabla dinámica | Mejorar | Dos vistas (calendario y lista). Sin tabla dinámica. |
| Estados Borrador, Planeado, Publicado | Mejorar | Agregar "Con error" con motivo y "Reintentar". |
| Campaña asociada a la publicación | Igualar | Opcional, bajo "Más opciones". |
| Pestaña por red con ajustes propios | Mejorar | Mostrar solo lo que la red necesita; validar antes de publicar. |
| YouTube: título, descripción, privacidad, video, primer comentario | Igualar | Con carga reanudable y progreso visible. |
| Contador de clics por publicación | Igualar | Con enlace corto propio y lectura simple ("42 personas tocaron el enlace"). |
| Duplicar publicación | Igualar | Llamarlo "Usar como base". |
| Historial con notas internas | Igualar | "Nota para el equipo" visible en la tarjeta. |
| Asistente de IA lateral | Mejorar | IA integrada en cada paso, y con imagen y video (Odoo solo tiene texto, notas 19.4). |
| Reglas "cuando... entonces" | Mejorar | Plantillas listas para comentarios y mensajes; sin constructor vacío. |
| Notificaciones push web y chat en vivo como canales | No copiar por ahora | Dependen de que el cliente tenga sitio web con Odoo. Fastchat vive en mensajería (WhatsApp, Instagram, Messenger, TikTok). |
| Comentario a cliente potencial en un menú oculto | Mejorar | Botón visible "Pasar a contacto". |
| "Stream", "Social account", "Developer accounts" | No copiar | Lenguaje técnico para el cliente. |
| Formulario único con todos los campos | No copiar | Asistente por pasos. |
| Tablero de campañas con etapas manuales | No copiar | Estado calculado por lo que realmente se publicó. |
| Tabla dinámica y "Insertar en hoja de cálculo" | No copiar | Solo para analistas; exportar a CSV basta. |
| Panel de visitantes del sitio | No copiar | Fuera del alcance (depende de sitio web propio). |
| Reconectar cuentas a mano tras cada fallo | No copiar | Aviso previo, renovación de credenciales automática cuando la red lo permita y reintento de publicaciones programadas. |
| Respuesta automática a comentarios con mensaje privado | Mejorar (ventaja) | No consta en Odoo; fastchat ya lo tiene. Poner en primer plano. |
| Bandeja de mensajes directos | Mejorar (ventaja) | No consta en Odoo; es el centro de fastchat. |
| Aprobación de publicaciones por un jefe o el cliente de una agencia | Mejorar (ventaja) | Los usuarios de G2 la echan en falta (resumen de búsqueda). Clave para agencias: estado "Pendiente de aprobación" y enlace de revisión sin contraseña. |

---

## (f) Videos y documentación recomendados

### Videos oficiales (Odoo Tutorials, eLearning)
Los datos salen de las páginas de la lección y de la ficha de YouTube (título y canal). No se vio el contenido.

| Título | Enlace | Duración | De qué trata (según la descripción oficial) |
|---|---|---|---|
| Social Marketing Basics (lección "Manage Social Media Pages") | [odoo.com/slides](https://www.odoo.com/slides/slide/social-marketing-basics-866), [YouTube](https://www.youtube.com/watch?v=zfpwtFFw9Oc) | No consta en la página | "Aprender a vincular y administrar tus páginas de redes en la app Social Marketing." |
| Social Marketing Campaigns (lección del mismo curso) | Aparece en el índice del curso "Marketing"; el enlace no se abrió | No consta | Sin leer. |
| Social Marketing Campaign Channels | [odoo.com/slides](https://www.odoo.com/slides/slide/social-marketing-campaign-channels-5319), [YouTube](https://www.youtube.com/watch?v=mQqkd3Vl7eU) | 9 min 33 s (capítulos con marcas de tiempo: intro 0:00, ajustes 1:09, crear campaña 2:10, correo 3:08, SMS 4:56, publicación social 6:31, envío 8:25, conclusión 9:15) | Crear una campaña desde un solo lugar con correo, SMS y publicaciones sociales. |

Curso completo: sección "Social Marketing" del curso "Marketing" de Odoo eLearning (incluye cuestionarios por lección). [odoo.com/slides/marketing-27](https://www.odoo.com/fr_FR/slides/marketing-27).

### Videos de terceros
- "How to Use Odoo 16 Social Marketing | Odoo 16 Enterprise Edition", Cybrosys Technologies. [YouTube](https://www.youtube.com/watch?v=0NSTrHgD8Bs). Duración no consta. Es de la versión 16, anterior a LinkedIn personal y YouTube nativo (versión del video; el contenido no se vio).
- La búsqueda disponible no devolvió videos de terceros más recientes (Odoo 19). Sin confirmar si existen; hay que buscarlos directamente en YouTube.

### Documentación recomendada (orden de lectura)
1. [Social Marketing, docs 20.0](https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing.html): cuentas, flujos, Insights, límites.
2. [Social posts, docs 20.0](https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing/social_posts.html): formulario de publicación, programación, push.
3. [Social campaigns, docs 20.0](https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing/social_campaigns.html): campañas y botones inteligentes.
4. [Libro Cybrosys v19](https://www.cybrosys.com/odoo/odoo-books/v19/social-marketing/): el recorrido de menús más completo y más actual (tercero), incluye estados y "Developer Accounts".
5. [Notas de versión 19.3](https://www.odoo.com/odoo-19-3-release-notes) y [19.4](https://www.odoo.com/odoo-19-4-release-notes): las novedades que la documentación no refleja.
6. [Chat en vivo, docs 19.0](https://www.odoo.com/documentation/19.0/applications/websites/livechat.html) y [push web, docs 13.0](https://www.odoo.com/documentation/user/13.0/uk/social_marketing/overview/push_notifications.html).

---

## (g) Problemas conocidos

Fuentes del foro oficial de Odoo. Son reportes de usuarios, sin respuesta oficial confirmada en lo leído. Las fechas de publicación de los hilos no aparecen en el texto de la página; el hilo 244636 menciona agosto de 2024 en una firma.

| Problema | Detalle | Fuente |
|---|---|---|
| Instagram y Facebook se desconectan | Varias bases con Social Marketing (versiones 17 y 18) no pudieron sincronizar ni reconectar: "400 Bad Request, Must be unique", error interno o publicación fallida sin motivo. Otro usuario debe reconectar Instagram cada vez antes de publicar; las programadas fallan con "No media ID". | [Foro 286158](https://www.odoo.com/forum/help-1/meta-apps-started-with-instagram-cannot-reconnect-286158) |
| No deja vincular aunque Instagram y Facebook estén enlazados | Mensajes "You need to link your Instagram page to your Facebook account" y "You need to be the manager of a Facebook Page" a pesar de tenerlo configurado. Una solución reportada: conectar primero Instagram y después Facebook. | [Foro 245447](https://www.odoo.com/hi_IN/forum/help-1/an-error-occurred-while-trying-to-link-your-account-245447), [foro 244636](https://www.odoo.com/pl_PL/forum/pomoc-1/facebookinsatgram-connection-244636) |
| LinkedIn con app propia no obtiene token | "LinkedIn did not provide a valid access token" aun con permisos y URL de redirección correctos; una respuesta dice que falta acceso a la API de publicidad. Instagram y X con problemas menores. | [Foro 277045](https://www.odoo.com/forum/help-1/issue-connecting-linkedin-developer-account-to-odoo-social-marketing-277045) |
| LinkedIn personal no vinculaba | Existe un hilo titulado "Social Marketing - Linkedin Personal account not linking" (solo el título, resumen de búsqueda). Las notas 19.4 anuncian ahora LinkedIn personal. Sin confirmar si ya funciona estable. | Resumen de búsqueda; [notas 19.4](https://www.odoo.com/odoo-19-4-release-notes) |
| Video solo hacia YouTube | Un usuario recibe respuesta (no oficial) de que subir MP4 a Facebook, Instagram o LinkedIn da error y que solo YouTube lo soporta; el sugerido es subir a YouTube o Vimeo y pegar el enlace. | [Foro 274242](https://www.odoo.com/forum/help-1/posting-videos-with-my-social-media-app-274242) |
| Pocas redes | Un usuario que migró desde Zoho echa en falta Google Business, Bluesky, Threads, WhatsApp y Telegram, y que no se usen archivos de video locales. Sin respuesta en lo leído. | [Foro 275823](https://www.odoo.com/forum/help-1/re-social-plugin-275823) |
| No se ven los anuncios pagados en el módulo | Un usuario que publica anuncios en Facebook e Instagram no los ve en Social Marketing y pregunta si "Developer Accounts" sirve para eso. Sin respuesta. | [Foro 254361](https://www.odoo.com/forum/help-1/configure-social-marketing-settings-254361) |
| Muchas páginas y multiempresa | Con unas 40 páginas bajo una empresa falla; errores de permisos en multiempresa; desautenticación si no se autorizan todas las páginas a la vez. | [Docs 20.0](https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing.html), [docs posts 20.0](https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing/social_posts.html) |
| Valoración y quejas en G2 | Alrededor de 25 reseñas con promedio 3,9 de 5; ventajas: facilidad de uso e integración con campañas; quejas: poca profundidad (video, carrusel de LinkedIn, aprobaciones, colaboración) y pocas plantillas. | [G2](https://www.g2.com/products/odoo-social-marketing) (resumen de búsqueda; la página no se pudo abrir completa) |

**Lecciones para el diseño de fastchat:** que el estado de la conexión se vea siempre, que las publicaciones programadas no se pierdan si la cuenta se desconecta, que los mensajes de error indiquen qué hacer, que los requisitos (Página de Facebook, cuenta profesional de Instagram) se expliquen antes de conectar y no después del error.

---

## (h) Lo no confirmado

| Tema | Estado |
|---|---|
| Si Odoo en la nube conecta con una app registrada por Odoo y servicio intermediario | Sin confirmar. Solo hay indicios (sección c). Se resuelve con una prueba en la instancia del dueño. |
| Nombre y funcionamiento del intermediario `social.api.odoo.com` | Sin confirmar; solo recuerdo, la búsqueda no lo encontró. |
| Si en instalación propia (on-premise) el cliente debe usar sus propias credenciales de cada red | Sin confirmar oficialmente. Probable por "Developer Accounts". |
| Si la edición Community incluye Social Marketing | Sin confirmar con fuente oficial. Indicios: existen módulos de terceros que lo ofrecen "como alternativa para Community sin suscripción Enterprise" (ficha de apps.odoo.com, resumen de búsqueda), lo que sugiere que la app oficial es solo Enterprise; la página de licencias solo describe Enterprise en general. |
| Licencia específica del módulo y si su código es público | Sin confirmar. La licencia general de Enterprise exige suscripción válida, prohíbe publicar o redistribuir copias; las apps de Odoo SA son propietarias salvo que se indique otra cosa. Todo código Enterprise se considera propietario. No se descargó nada. [Licencias](https://www.odoo.com/documentation/master/legal/licenses.html). |
| Que "Una app gratis" incluya Social Marketing | La página de producto dice "Free, forever, with unlimited users" y la página de precios lista "One App Free: una app, usuarios ilimitados, solo Odoo Online". No consta si las funciones de push y visitantes (que requieren la app Website) cuentan como una segunda app. Sin confirmar. |
| Publicar video nativo en Facebook, Instagram y LinkedIn | Sin confirmar en documentación oficial; solo respuestas de foro. |
| Publicar video en YouTube con título, privacidad y primer comentario | Lo vio el dueño; la documentación oficial no lo describe. Sin confirmar el alcance (límites de duración, miniatura, etc.). |
| Cambios de las versiones 19.0, 19.1 y 19.2 en Social Marketing | Sin confirmar. Las páginas de notas 19.1 y 19.2 no se pudieron leer con contenido. |
| Fecha de la versión 19.4 | La búsqueda la dató en julio de 2026; la página no la muestra en el texto leído. Sin confirmar. |
| Seguimiento de ingresos y leads por enlace | La lista oficial de funciones lo anuncia; no se leyó la documentación del detalle (atribución, ventana de tiempo). |
| Reglas "cuando... entonces" y enlaces rastreados | No se leyó su documentación específica; sin confirmar detalle (disparadores, acciones, límites). |
| Funciones de los roles "Social User" y "Social Manager" | Solo se confirmó que existe la pregunta; contenido no leído. |
| Reseñas de Capterra y otras comunidades (Reddit, etc.) | No se obtuvieron resultados; sin confirmar. |
| Videos de terceros recientes (Odoo 19) y su contenido | No hallados con la herramienta disponible; no se vio ningún video. |
| Versión móvil de la app | No consta en la documentación revisada. |

**No consta en la documentación revisada** (no se afirma que Odoo no lo haga, solo que no aparece en las páginas leídas, salvo la excepción indicada):
- WhatsApp como canal de contenido o publicaciones (Odoo tiene una app de WhatsApp aparte, pero no se vio relacionada con Social Marketing).
- Respuesta automática a comentarios con mensaje privado.
- Bandeja de mensajes directos de las redes (la documentación habla solo de comentarios).
- Generación de imágenes o video con IA (las notas 19.4 hablan solo de "escribir publicaciones").
- TikTok (no aparece en las redes oficiales; existen módulos de terceros: [d_social_tiktok](https://apps.odoo.com/apps/modules/19.0/d_social_tiktok), [crowe_social_tiktok](https://apps.odoo.com/apps/modules/19.0/crowe_social_tiktok)).
- Flujo de aprobación de publicaciones: no consta en la documentación; existe un módulo de terceros ([d_social_approval](https://apps.odoo.com/apps/modules/18.0/d_social_approval)) y los usuarios de G2 lo echan en falta (resumen de búsqueda).
- Threads, Bluesky, Google Business, Telegram: el foro reporta que no existen ([foro 275823](https://www.odoo.com/forum/help-1/re-social-plugin-275823)); la documentación oficial no los menciona.

---

## Ediciones y precio (apoyo a la sección a; consultado 2026-11-26)

Fuente: [odoo.com/pricing-plan](https://www.odoo.com/pricing-plan), [licencias](https://www.odoo.com/documentation/master/legal/licenses.html), [producto Social Marketing](https://www.odoo.com/app/social-marketing). Los precios dependen del país de quien consulta (Odoo usa precios por ubicación, según resúmenes de terceros; la consulta se hizo desde un servidor, probablemente con precios de EE. UU.). Sin confirmar para LATAM.

| Plan | Precio por usuario al mes (lo mostrado) | Qué incluye |
|---|---|---|
| One App Free | 0 | Una app, usuarios ilimitados, solo Odoo Online. |
| Standard | 24,90 USD con descuento de 12 meses sobre pago anual; 31,10 USD regular anual; 38,90 USD pago mensual (interpretación mía de la página: el descuento es del 20 % durante 12 meses) | Todas las apps, solo Odoo Online. |
| Custom | 49,00 USD con descuento sobre pago anual; 61,00 USD regular anual; 76,20 USD pago mensual | Todas las apps; Odoo Online, Odoo.sh (hosting aparte) o instalación propia; Studio y IA con agentes; multiempresa; API externa. |
| Usuario ligero | 8,90 USD | Sin detalle leído. |

- La instalación propia con Odoo solo está en el plan Custom (según la página de precios).
- Terceros reportan cifras distintas para Custom (por ejemplo 46,70 o 76,20); la página oficial leída hoy es la que manda.
- "Una app gratis" significa elegir una sola app (por ejemplo Social Marketing) sin pagar por usuario, solo en la nube de Odoo. Los usuarios del chat en vivo cuentan como usuarios de la base.
- La licencia Enterprise exige suscripción válida; no se puede usar el código sin pagar, ni redistribuirlo (texto oficial, enlace arriba).

---

## (i) Fuentes (todas consultadas el 2026-11-26)

Oficiales de Odoo:
1. https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing.html (también 19.0 y master; mismo contenido esencial)
2. https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing/social_posts.html
3. https://www.odoo.com/documentation/20.0/applications/marketing/social_marketing/social_campaigns.html
4. https://www.odoo.com/documentation/16.0/applications/marketing/social_marketing/essentials/social_essentials.html (versión antigua)
5. https://www.odoo.com/documentation/19.0/applications/websites/livechat.html
6. https://www.odoo.com/documentation/user/13.0/uk/social_marketing/overview/push_notifications.html (versión antigua)
7. https://www.odoo.com/odoo-19-3-release-notes
8. https://www.odoo.com/odoo-19-4-release-notes
9. https://www.odoo.com/pricing-plan
10. https://www.odoo.com/documentation/master/legal/licenses.html
11. https://www.odoo.com/app/social-marketing
12. https://www.odoo.com/slides/slide/social-marketing-basics-866
13. https://www.odoo.com/slides/slide/social-marketing-campaign-channels-5319
14. https://www.youtube.com/watch?v=zfpwtFFw9Oc y https://www.youtube.com/watch?v=mQqkd3Vl7eU (solo título y canal; sin ver)

Foro oficial de Odoo:
15. https://www.odoo.com/forum/help-1/meta-apps-started-with-instagram-cannot-reconnect-286158
16. https://www.odoo.com/hi_IN/forum/help-1/an-error-occurred-while-trying-to-link-your-account-245447
17. https://www.odoo.com/pl_PL/forum/pomoc-1/facebookinsatgram-connection-244636
18. https://www.odoo.com/forum/help-1/issue-connecting-linkedin-developer-account-to-odoo-social-marketing-277045
19. https://www.odoo.com/forum/help-1/posting-videos-with-my-social-media-app-274242
20. https://www.odoo.com/forum/help-1/re-social-plugin-275823
21. https://www.odoo.com/forum/help-1/configure-social-marketing-settings-254361
22. https://odoo.com/forum/help-1/what-is-the-role-of-social-user-and-social-manager-in-social-marketing-module-288251 (contenido no leído)

Terceros:
23a. https://www.odoo.com/es/app/social-marketing-features (lista oficial de funciones; segunda pasada)
23b. https://www.odoo.com/documentation/19.0/es_419/applications/marketing/social_marketing.html y sus subpáginas social_posts y social_campaigns (documentación 19.0 en español; mismo contenido que la inglesa: perfiles personales no permitidos, límite de unas 40 páginas, estados Programado, push, campañas)
23c. https://www.wayakna.com/odoo-modulo-de-marketing-social (tercero con interés comercial: es una agencia que ofrece implementación; resume la documentación oficial, no aporta funciones nuevas ni contrastes; repite que las cuentas personales no se pueden agregar, lo que contradice la prueba del dueño y las notas 19.4)
23. https://www.cybrosys.com/odoo/odoo-books/v19/social-marketing/ y https://www.cybrosys.com/odoo/odoo-books/v18/social-marketing/configuration/
24. https://www.cybrosys.com/odoo/odoo-books/odoo-book-v15/odoo-social-marketing/configurations/ (resumen de búsqueda)
25. https://www.youtube.com/watch?v=0NSTrHgD8Bs (solo título y canal)
26. https://www.g2.com/products/odoo-social-marketing (resumen de búsqueda)
27. https://apps.odoo.com/apps/modules/19.0/d_social_facebook, https://apps.odoo.com/apps/modules/19.0/crowe_social_tiktok, https://apps.odoo.com/apps/modules/19.0/d_social_tiktok, https://apps.odoo.com/apps/modules/18.0/d_social_approval (fichas de módulos de terceros; resumen de búsqueda)
