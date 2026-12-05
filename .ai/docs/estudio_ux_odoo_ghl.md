# Estudio de experiencia de uso: Odoo y GoHighLevel (noviembre 2026)

> Fecha de consulta de todas las fuentes: 2026-11-27.
> Alcance: cómo SE SIENTE usar cada producto, cuántos pasos lleva cada tarea y qué patrones de interfaz ayudan o estorban.
> No repite los mapas de funciones de `estudio_gohighlevel.md`, `estudio_ghl_social_automatizacion.md` y `estudio_odoo_redes.md`.
> Método: lectura de documentación oficial, notas de versión y opiniones públicas, vía búsqueda web. NO se usó una cuenta real de ninguno de los dos productos. Los pasos son estimaciones leídas de la documentación, no medidas con cronómetro.
> Regla del estudio: lo que no se pudo confirmar está marcado "no confirmado" y se junta en la sección (f).

---

## (a) Resumen de una página

**Versiones hoy.**
- Odoo: la versión 19.0 salió en septiembre de 2025. Hubo versiones intermedias 19.2 (marzo 2026), 19.3 (mayo 2026) y 19.4 (julio 2026). Odoo 20 ya existe: sus notas oficiales están publicadas y un socio de Odoo dice que salió el 24 de septiembre de 2026 (fecha no confirmada por Odoo). Odoo 20 trae agentes de IA que crean y actualizan registros y un modo sin conexión.
- GoHighLevel (hoy marca "HighLevel"): tiene Launchpad por subcuenta, bandeja de Conversaciones rediseñada, Agent Studio, "Managed Agents" (antes "Super Agents"), asistente "Ask AI", constructor de flujos con IA y una app móvil rediseñada. El producto "AI Employee" y la navegación personalizable aparecen en blogs de terceros; no se confirmaron en fuente oficial.

**Lo esencial en cinco ideas.**
1. **Odoo es un sistema de piezas.** Cada pieza es sólida (kanban, chatter, actividades), pero la bandeja de chats (Discuss) está separada del CRM y de Redes sociales. El usuario salta entre apps. La configuración pesa y suele pedir ayuda técnica.
2. **GoHighLevel es una caja de herramientas enorme.** Su bandeja unificada, sus listas inteligentes y su constructor de flujos con plantillas e IA son buenos. Pero abruma. La queja número uno en G2 es la curva de aprendizaje (unas 140 reseñas la mencionan según un resumen de G2; la cifra cambia según la captura).
3. **Lo que mejor funciona en ambos** es lo simple y visible: una tarjeta que se arrastra, un reloj para agendar una actividad, un panel de contacto al lado del chat, una nota interna que el cliente no ve, un registro paso a paso de lo que hizo el bot.
4. **Lo que peor funciona** es lo oculto: funciones detrás de "Labs" o de módulos, menús con muchos niveles, configuración sin guía, errores sin explicación.
5. **Oportunidad para MensajerIA:** tomar lo visible y directo de los dos, y evitar la sensación de "caja de herramientas sin manual". Una pantalla = una tarea. Cada acción con nombre claro. Cada envío con resultado visible.

**Opinión de usuarios, en una línea cada uno.**
- GoHighLevel: potente y flexible, pero "abrumador" y con errores. Lo elogian por la flexibilidad y la facilidad del día a día una vez aprendido.
- Odoo: capaz y flexible, pero con curva de aprendizaje y configuración que pide técnicos. Su módulo de Redes sociales tiene pocas reseñas y críticas de interfaz poco limpia y de aprobaciones/colaboración limitadas.

---

## (b) Los 10 flujos comparados

Nota sobre los pasos: son el número aproximado de clics o pantallas para llegar al resultado, leído de la documentación. No son medidas reales. Se marcan "est." (estimado).

### Flujo 1. Primer ingreso y guía de primeros pasos

| | Odoo (19/20) | GoHighLevel |
|---|---|---|
| Cómo lo hace | Al instalar una app aparecen paneles de "onboarding" y datos de ejemplo según la app. En CRM, el usuario crea etapas y primer pipeline. No se confirmó un asistente único tipo "checklist global" en la documentación 19. | **Launchpad**: espacio guiado en el menú izquierdo de cada subcuenta. Sale en el primer ingreso y se puede reabrir. Agrupa acciones en: base, marketing, ventas y conversaciones, sitio y cobros. Cada acción abre un video o un recorrido guiado y el progreso se ve al volver. |
| Pasos (est.) | 5-10 para tener un pipeline útil; sin guía central | 3-4 por tarea (abrir Launchpad, elegir acción, seguir el recorrido, volver) |
| Patrón clave | Datos de ejemplo + vistas vacías con texto de ayuda | Checklist con progreso y recorrido guiado en pantalla |
| Riesgo | El usuario nuevo no sabe por dónde empezar | Si falta dominio o número de teléfono, el recorrido se traba. La propia ayuda pide tenerlos antes |

Fuentes: [Launchpad de subcuenta (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000005436-sub-account-launchpad); [Odoo 19, notas](https://www.odoo.com/odoo-19-release-notes). Lo de Odoo sobre paneles de onboarding: no confirmado en detalle.

### Flujo 2. Conectar canales (WhatsApp, Facebook/Instagram, TikTok)

| | Odoo | GoHighLevel |
|---|---|---|
| WhatsApp | Requiere cuenta Meta Business, app Meta, credenciales y pasar la app de "desarrollo" a "producción". Si no, solo escribe a números de prueba. Los chats viven en Discuss. | La ficha oficial hallada no detalla el paso a paso de WhatsApp; no confirmado. WhatsApp aparece como canal más en la bandeja. |
| Facebook/Instagram | Parte de Redes sociales (cuentas de red) y de mensajería en Discuss. Detalle en `estudio_odoo_redes.md`. | "Configuración > Integraciones": se enlaza una página de Facebook con su Instagram. Hay prueba de mensajes incluida en la guía. |
| TikTok | En Redes sociales no se confirmó TikTok oficial en 19. | Mensajes y comentarios de TikTok llegan a la misma bandeja. Los comentarios solo se sincronizan si el post se publicó desde Social Planner. |
| Pasos (est.) | 10-20 (mucho trabajo fuera de Odoo, en Meta) | 4-8 por red Meta; TikTok similar |
| Patrón clave | Documentación larga, paso a paso externo | "Conectar con tu cuenta" en un solo flujo OAuth + mensaje de prueba |

Fuentes: [WhatsApp en Odoo 19](https://www.odoo.com/documentation/19.0/applications/productivity/whatsapp.html); [Conectar Facebook e Instagram (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000005068-getting-started-setup-facebook-and-instagram-messenger); [TikTok en Conversaciones (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000006703-tiktok-dms-comment-automations); [Comentarios sociales en Conversaciones (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000009227-how-to-manage-social-comments-in-conversations).

### Flujo 3. Bandeja unificada

| Tarea | Odoo (Discuss) | GoHighLevel (Conversaciones) |
|---|---|---|
| Responder | Chat estilo mensajería dentro de Discuss. Una plantilla de WhatsApp abre la ventana si el cliente responde en 15 días. | Bandeja de 4 paneles: lista, chat, detalle del contacto, filtros. |
| Asignar | Se agrega a otro usuario con el icono de "añadir usuario" arriba a la derecha (documentado para WhatsApp). | Asignación como filtro y como acción masiva. |
| Etiquetar | Etiquetas en el registro (contacto o lead), no en el chat. | Etiquetas en el panel derecho del contacto, junto al chat. |
| Ficha sin salir del chat | No de forma estándar. Un chat de Discuss no muestra el lead. Existen apps de terceros que lo añaden (no oficiales). | Sí. Panel unificado a la derecha con datos y etiquetas. |
| Respuestas rápidas | Respuestas predefinidas y plantillas (no confirmado el detalle en 19). | "Snippets" (plantillas de texto reutilizables). Detalle no confirmado. |
| Notas internas | Notas en el chatter del registro. | Comentarios internos con @mención. No se pueden editar ni borrar. Borradores se conservan al cambiar de chat. |
| Filtros y pestañas | Filtros del buscador estándar de Odoo. | Filtros con reglas Y/O, filtros rápidos, divisor "Nuevo" en el primer mensaje no leído, contador en tiempo real. Acciones masivas: leído/no leído, destacar, borrar. |
| Pasos (est.) | Responder: 2-3. Ver ficha: 3-4 (salir a otra app) | Responder: 2. Ver ficha: 0 |

Fuentes: [WhatsApp en Odoo 19](https://www.odoo.com/documentation/19.0/applications/productivity/whatsapp.html); [Odoo WhatsApp CRM en Discuss, app de terceros](https://apps.odoo.com/apps/modules/19.0/eb_whatsapp_crm_to_discuss); [Conversaciones en GHL (nueva experiencia)](https://help.gohighlevel.com/support/solutions/articles/155000006610-getting-started-with-the-new-conversations-experience); [Comentarios internos (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000003877-conversations-adding-internal-comments-and-mentioning-users); [Filtros y acciones masivas (GHL)](https://help.gohighlevel.com/support/solutions/articles/48001222121-overview-of-conversation-filters).

### Flujo 4. Contactos: búsqueda, historial, segmentos

| | Odoo | GoHighLevel |
|---|---|---|
| Búsqueda | Barra de búsqueda con filtros, agrupar por y favoritos. Chatter con búsqueda de texto dentro de mensajes y notas. | Búsqueda en la lista y búsqueda universal (más clara en móvil). |
| Historial | **Chatter**: un solo hilo con mensajes, notas y actividades del registro. Patrón central de Odoo. | Línea de tiempo y pestañas del contacto. Los chats se ven en Conversaciones. |
| Segmentos | Filtros guardados como favoritos. | **Smart Lists**: filtros avanzados (campo, operador, valor, filtros anidados) que se guardan, se comparten y se usan para acciones masivas o campañas. |
| Pasos (est.) | Guardar un filtro: 3-4 | Crear Smart List: 4-6 |
| Patrón clave | Chatter único por registro | Lista guardada que alimenta acciones masivas y campañas |

Fuentes: [Chatter en Odoo 19](https://www.odoo.com/documentation/19.0/applications/productivity/discuss/chatter.html); [Filtros avanzados en Smart Lists (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000007530-advanced-filters-in-smart-lists); [Acciones masivas de contactos (GHL)](https://help.gohighlevel.com/support/solutions/articles/48001167703-bulk-actions-for-contacts-smartlists).

### Flujo 5. Pipeline

| | Odoo CRM | GoHighLevel Oportunidades |
|---|---|---|
| Kanban | Columnas por etapa. Tarjetas arrastrables. La referencia de vistas dice que la creación rápida permite agregar registros sin salir del kanban. | Tablero y lista. Vistas guardadas (Smart Lists de oportunidades) con filtros y orden. Se pueden compartir y fijar como vista por defecto. |
| Actividades | Reloj en la tarjeta > "Programar una actividad". Colores: verde (futuro), naranja (hoy), rojo (vencida) en 19. | Tareas del contacto; automatizaciones crean tareas. |
| Estado por colores | Borde izquierdo de la tarjeta por color con selector. | Estados abierto/ganado/perdido. Colores detallados: no confirmado. |
| Smart buttons | Botones arriba del formulario con contadores (reuniones, presupuestos...). Patrón típico de Odoo. Detalle de CRM en 19: no confirmado. | No existe equivalente exacto. Pestañas del contacto. |
| Acciones masivas | Selección en lista. | Edición masiva de oportunidades: título hallado sin contenido; no confirmado. |
| Pasos (est.) | Crear una oportunidad: 2-3. Agendar actividad: 3 | Crear: 3-4. Mover de etapa: 1 (arrastrar) |

Fuentes: [Referencia de vistas, Odoo 19](https://www.odoo.com/documentation/19.0/developer/reference/user_interface/view_architectures.html); [Actividades, Odoo 19](https://www.odoo.com/documentation/19.0/applications/essentials/activities.html); [Smart Lists de oportunidades (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000007734-smart-lists-in-opportunities).

### Flujo 6. Campañas masivas y automatizaciones

| | Odoo Marketing Automation | GoHighLevel Workflows |
|---|---|---|
| Constructor | Lienzo con "actividades" (correo, SMS, acciones). Solo un flujo por campaña. | Tres puntos de partida: **Construir con IA**, **plantilla** o **lienzo en blanco**. Constructor visual avanzado. |
| Plantillas | Plantillas de campaña (por ejemplo doble confirmación). | Biblioteca de plantillas. Acción "Agente IA" con plantillas (seguimiento de formulario, recuperar citas perdidas). |
| Resultado de cada envío | En cada bloque: enviados y % de clics, respuestas y rebotes. Informes de trazas y participantes. Rastreador de enlaces. Botones inteligentes con contadores en vivo. | Estadísticas de acciones masivas con éxitos y errores y registro de errores exportable. Detalle por acción en el constructor: no confirmado. |
| Pasos (est.) | 8-15 para una secuencia simple | Con IA: 3-5 (describir, revisar, publicar). Con plantilla: 4-6 |
| Patrón clave | Estadística pegada al bloque del flujo | Describir en lenguaje natural y editar lo generado |

Fuentes: [Métricas de campaña, Odoo 19](https://www.odoo.com/documentation/19.0/applications/marketing/marketing_automation/understanding_metrics.html); [Constructor de flujos con IA (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000006100-workflow-ai-builder); [Página de inicio de flujos (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000004871-workflows-landing-page).

### Flujo 7. Contenido y redes

| | Odoo Redes sociales | GoHighLevel Social Planner |
|---|---|---|
| Calendario | Vistas kanban, calendario, lista y pivote. Clic en una fecha abre un post nuevo para ese día. Estados: borrador, programado, publicado. | Vista de lista y de calendario. Panel de vista previa sin abrir el editor. |
| Aprobación | La documentación 19 oficial no muestra paso de aprobación. Módulos de terceros lo añaden. | **Sí.** Bandeja de aprobación. Se activa al subir un lote y se elige aprobador. **Enlaces mágicos** para aprobar sin cuenta (protegidos con clave, vencen a los 30 días). Aprobar/rechazar todo con notas y reprogramar. |
| Vista previa por red | Vista previa en el formulario. Detalle por red: ver `estudio_odoo_redes.md`. | Vista previa en el planificador. Detalle por red: no confirmado. |
| Carga masiva | No confirmado. | CSV/XLSX de hasta 90 publicaciones, con revisión de errores antes de importar. |
| Pasos (est.) | Programar un post: 5-7 | Programar un post: 5-7. Aprobar vía enlace: 2 |

Fuentes: [Posts sociales, Odoo 19](https://www.odoo.com/documentation/19.0/applications/marketing/social_marketing/social_posts.html); [Flujo de aprobación (GHL)](https://help.gohighlevel.com/support/solutions/articles/48001229834-post-approval-flow-in-social-planner); [Enlaces mágicos de aprobación (GHL)](https://ideas.gohighlevel.com/changelog/social-planner-share-approve-posts-via-magic-links); [CSV avanzado (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000005542-social-planner-advanced-csv-for-bulk-scheduling).

### Flujo 8. Asistente de IA

| | Odoo (19 y 20) | GoHighLevel |
|---|---|---|
| Configuración | En 19: agente "Ask AI" que consulta registros; se abre con Ctrl+K o el botón de IA arriba a la derecha. En 20: agentes con instrucciones del sistema, habilidades y fuentes. En 20 pueden crear y actualizar registros (según notas y blogs). | Agent Studio (lienzo con nodos). Plantillas guiadas. Se puede conectar servidores MCP. Hay plantillas y asistente guiado para agentes de voz. |
| Dónde ve lo que hizo | Conversación de IA y chatter. Un registro de acciones del agente: no confirmado. | **Agent Logs** (por sesión: mensajes, pasos, entradas y salidas de herramientas). Filtro "AI Action Logs" en Conversaciones. En la prueba, línea de tiempo con nodo, modelo, tokens y tiempo, con marcas de lento/rápido. |
| Probar antes de publicar | No confirmado. | **Emulador de chat** con línea de tiempo en vivo y botón de reiniciar. |
| Pasos (est.) | No determinado | Crear bot y probarlo: 6-10 |
| Patrón clave | Atajo global a la IA | Probar con línea de tiempo y revisar sesiones después |

Fuentes: [IA en Odoo 19](https://www.odoo.com/documentation/19.0/applications/productivity/ai.html); [IA en Odoo 20](https://www.odoo.com/documentation/20.0/applications/productivity/ai.html); [Probar y depurar en Agent Studio (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000007425-how-to-test-and-debug-ai-conversations-in-agent-studio); [Agent Logs (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000007996-conversation-ai-agent-logs); [Registro de acciones de IA (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000005004-ai-action-logging-filtering-in-conversations).

### Flujo 9. Navegación general

| | Odoo | GoHighLevel |
|---|---|---|
| Menú | Selector de apps (cuadrícula) y menú superior por app. | Menú lateral izquierdo. Navegación personalizable (renombrar, reordenar, fijar, ocultar) vía Labs según blogs de terceros; no confirmado oficialmente. |
| Buscador / paleta | **Ctrl+K**: paleta de comandos (navegar, buscar, preguntar a la IA). En móvil, según las notas de Odoo 20, se abre deslizando hacia abajo en el tablero (no verificado en la página). | Ctrl/Cmd+K como búsqueda global en Conversaciones; también en Agent Studio. Una paleta global para toda la app: no confirmada. En móvil: búsqueda universal y widget de 8 acciones rápidas. |
| Atajos | Lista oficial de atajos de teclado. | Atajos en el constructor de flujos (tecla K abre la lista agrupada). |
| Notificaciones | Campana y chatter. | Contador de no leídos en tiempo real. |
| Celular | App y versión web adaptable. Drag and drop del kanban con quejas en tablet/móvil (foros, versiones viejas). Odoo 20: modo sin conexión (según publicación oficial "Meet Odoo 20"). | App LeadConnector, con un rediseño completo anunciado. Quejas en G2 y en el tablero de ideas de la app: "buggy", llamadas perdidas. |

Fuentes: [Atajos, Odoo 19](https://www.odoo.com/documentation/19.0/applications/essentials/keyboard_shortcuts.html); [Meet Odoo 20](https://www.odoo.com/blog/odoo-news-5/meet-odoo-20-2439); [Nueva app móvil HighLevel](https://help.gohighlevel.com/support/solutions/articles/155000008398-highlevel-mobile-app-experience); [Atajos del constructor (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000006694); [App LeadConnector inestable (ideas GHL)](https://ideas.gohighlevel.com/mobile-app/p/lead-connector-app-seems-buggy-and-keeps-breaking).

### Flujo 10. Administración de agencia

| | Odoo | GoHighLevel |
|---|---|---|
| Varias cuentas | Multiempresa en una misma base, con selector de empresa arriba. Límites con muchas páginas de redes en multiempresa (documentación 16). | **Subcuentas**. Selector de cuenta; "Cambiar a vista de agencia" para volver. Cuentas nuevas desde **snapshots** (copian flujos y embudos como borrador). |
| Entrar como cliente | Cambio de empresa o de usuario con permisos. Detalle: no confirmado. | Se entra a la subcuenta desde el selector. Los clientes se agregan dentro de su propia subcuenta. |
| Reportes agregados | Informes por empresa; consolidación según app. | Panel de agencia (resumen, SaaS, reventa) con filtros. Reportes por correo programados, sin personalizar y con regla de mínimo de tarjetas con valor. Varios paneles por subcuenta y duplicación entre subcuentas. |
| Pasos (est.) | No determinado | Cambiar de subcuenta: 2. Nueva desde snapshot: 4-6 |

Fuentes: [Tablero de agencia (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000007327-agency-dashboard-overview-summary-saas-and-reselling-metrics); [Reportes programados (GHL)](https://help.gohighlevel.com/support/solutions/articles/48001236324-setting-up-automated-email-reports-for-sub-accounts-with-the-report-scheduler); [Crear subcuenta desde snapshot (GHL)](https://help.gohighlevel.com/support/solutions/articles/155000005762-create-a-new-sub-account-using-snapshot); [Redes sociales, límites (Odoo 16)](https://www.odoo.com/documentation/16.0/applications/marketing/social_marketing/essentials/social_essentials.html).

---

## (c) Los 20 patrones de interfaz que más ayudan

| # | Patrón | Ejemplo | Fuente |
|---|---|---|---|
| 1 | Checklist de inicio con progreso | Launchpad de GHL: acciones agrupadas y avance visible | [GHL Launchpad](https://help.gohighlevel.com/support/solutions/articles/155000005436-sub-account-launchpad) |
| 2 | Recorrido guiado sobre la pantalla real | Launchpad abre un tour en el propio producto | [GHL Launchpad](https://help.gohighlevel.com/support/solutions/articles/155000005436-sub-account-launchpad) |
| 3 | Panel de contacto junto al chat | Panel derecho unificado en Conversaciones de GHL | [GHL Conversaciones](https://help.gohighlevel.com/support/solutions/articles/155000006610-getting-started-with-the-new-conversations-experience) |
| 4 | Nota interna con @mención | Comentarios internos en GHL; notas en el chatter de Odoo | [GHL](https://help.gohighlevel.com/support/solutions/articles/155000003877-conversations-adding-internal-comments-and-mentioning-users) |
| 5 | Un solo hilo por registro (chatter) | Mensajes, notas y actividades juntos en Odoo | [Odoo chatter](https://www.odoo.com/documentation/19.0/applications/productivity/discuss/chatter.html) |
| 6 | Divisor "Nuevo" en el primer mensaje sin leer | Conversaciones de GHL salta al primer no leído | [GHL](https://help.gohighlevel.com/support/solutions/articles/155000006610-getting-started-with-the-new-conversations-experience) |
| 7 | Borrador que no se pierde al cambiar de chat | Comentarios internos en GHL conservan el borrador | [GHL](https://help.gohighlevel.com/support/solutions/articles/155000003877-conversations-adding-internal-comments-and-mentioning-users) |
| 8 | Filtros con lógica Y/O y filtros rápidos | Panel de filtros de Conversaciones en GHL | [GHL filtros](https://help.gohighlevel.com/support/solutions/articles/48001222121-overview-of-conversation-filters) |
| 9 | Vista guardada que se comparte | Smart Lists de GHL; favoritos de Odoo | [GHL Smart Lists](https://help.gohighlevel.com/support/solutions/articles/155000007530-advanced-filters-in-smart-lists) |
| 10 | Arrastrar tarjeta entre etapas | Kanban de Odoo CRM y de GHL | [Odoo vistas](https://www.odoo.com/documentation/19.0/developer/reference/user_interface/view_architectures.html) |
| 11 | Creación rápida sin salir del tablero | `quick_create` en el kanban de Odoo | [Odoo vistas](https://www.odoo.com/documentation/19.0/developer/reference/user_interface/view_architectures.html) |
| 12 | Actividad desde la tarjeta con color de urgencia | Reloj en la tarjeta; verde/naranja/rojo en Odoo 19 | [Odoo actividades](https://www.odoo.com/documentation/19.0/applications/essentials/activities.html) |
| 13 | Botones inteligentes con contador | Smart buttons de Odoo; contadores en vivo en Marketing Automation | [Odoo campañas](https://www.odoo.com/documentation/19.0/applications/marketing/marketing_automation/testing_running.html) |
| 14 | Tres puertas para crear un flujo: IA, plantilla, en blanco | Página de inicio de flujos de GHL | [GHL flujos](https://help.gohighlevel.com/support/solutions/articles/155000002288-getting-started-with-workflows) |
| 15 | Estadística pegada al bloque del flujo | Enviados, % clics, respuestas y rebotes en cada actividad | [Odoo métricas](https://www.odoo.com/documentation/19.0/applications/marketing/marketing_automation/understanding_metrics.html) |
| 16 | Emulador de prueba con línea de tiempo | Agent Studio de GHL: nodo, modelo, tokens, tiempo | [GHL prueba](https://help.gohighlevel.com/support/solutions/articles/155000007425-how-to-test-and-debug-ai-conversations-in-agent-studio) |
| 17 | Registro por sesión de lo que hizo la IA | Agent Logs de GHL; filtro de acciones de IA en el chat | [GHL logs](https://help.gohighlevel.com/support/solutions/articles/155000007996-conversation-ai-agent-logs) |
| 18 | Aprobación con enlace sin cuenta | Enlaces mágicos de Social Planner (30 días, con clave) | [GHL enlaces](https://ideas.gohighlevel.com/changelog/social-planner-share-approve-posts-via-magic-links) |
| 19 | Revisión de errores antes de importar | Carga CSV de posts con errores marcados | [GHL CSV](https://help.gohighlevel.com/support/solutions/articles/155000005542-social-planner-advanced-csv-for-bulk-scheduling) |
| 20 | Paleta de comandos Ctrl+K con IA | Odoo 19: navegar, buscar y preguntar a la IA desde cualquier pantalla | [Odoo IA](https://www.odoo.com/documentation/19.0/applications/productivity/ai.html) |

Extras que se vieron y no entraron al top 20: clic en una fecha del calendario abre un post nuevo para ese día ([Odoo posts](https://www.odoo.com/documentation/19.0/applications/marketing/social_marketing/social_posts.html)); cambio rápido de subcuenta y "volver a vista de agencia" ([GHL agencia](https://help.gohighlevel.com/support/solutions/articles/155000007327-agency-dashboard-overview-summary-saas-and-reselling-metrics)).

---

## (d) Lo que entorpece: anti-patrones a evitar

### GoHighLevel

| Problema | Evidencia | Fuente |
|---|---|---|
| **Abruma.** Demasiadas herramientas en un menú. | G2 muestra etiquetas de queja como "experiencia abrumadora" y "no amigable". Un resumen de G2 cita unas 140 reseñas sobre curva de aprendizaje (cifra variable). Otro resumen cita 56 reseñas sobre interfaz no intuitiva. | [G2 HighLevel](https://www.g2.com/products/HighLevel/reviews) |
| **Curva larga.** Semanas para sentirse cómodo. | Un blog de terceros dice 2 a 4 semanas. Una reseña de una agencia en DEV dice unas 120 horas de capacitación y montaje en el primer trimestre (anecdótico). | [DEV: 18 meses con GHL](https://dev.to/robert_denim/gohighlevel-review-2026-real-agency-experience-after-18-months-31i6) |
| **Errores.** Funciones con fallos. | Hay un hilo en G2 titulado "HighLevel se siente lleno de fallos" y reseñas de "bugs". La respuesta oficial en G2 dice que se resuelven rápido. | [G2: hilo de fallos](https://www.g2.com/discussions/highlevel-feels-full-of-glitches-and-bugs-for-me-how-are-you-getting-it-stable) |
| **App móvil inestable.** Se rompe y se pierden llamadas. | Un usuario dice que la app "sigue rompiéndose" y que reinstalar la arregla. | [Ideas GHL](https://ideas.gohighlevel.com/mobile-app/p/lead-connector-app-seems-buggy-and-keeps-breaking) |
| **Funciones escondidas en "Labs".** | Las guías de Company Smart Lists y del constructor de flujos con IA piden activarlas en Labs. | [GHL Smart Lists de empresas](https://help.gohighlevel.com/support/solutions/articles/155000008008-smart-lists-in-companies) |
| **Reglas ocultas.** | El reporte programado no se envía si no hay al menos 4 tarjetas con valores distintos de cero. | [GHL reportes](https://help.gohighlevel.com/support/solutions/articles/48001236324-setting-up-automated-email-reports-for-sub-accounts-with-the-report-scheduler) |
| **Cosas que no se pueden deshacer.** | Los comentarios internos no se editan ni se borran. | [GHL](https://help.gohighlevel.com/support/solutions/articles/155000003877-conversations-adding-internal-comments-and-mentioning-users) |
| **Límite de comentarios.** Los comentarios sociales solo se sincronizan si el post salió de Social Planner. | | [GHL comentarios](https://help.gohighlevel.com/support/solutions/articles/155000009227-how-to-manage-social-comments-in-conversations) |
| **Soporte desigual.** | G2: unas 52 reseñas critican respuestas vagas; unas 135-139 elogian el soporte. Trustpilot: elogios al personal y algunas quejas de interfaz compleja. | [Trustpilot HighLevel](https://uk.trustpilot.com/review/www.gohighlevel.com?page=9) |

### Odoo

| Problema | Evidencia | Fuente |
|---|---|---|
| **Configuración pesada.** Pide ayuda técnica. | Resumen de G2 de Odoo CRM: configuración compleja, personalización con ayuda técnica. Unas 13 reseñas citan la curva de aprendizaje. Capterra: facilidad de uso 4.0 (la cifra cambia según la captura). | [G2 Odoo CRM](https://www.g2.com/products/odoo-crm/reviews) / [Capterra Odoo](https://www.capterra.com/p/135618/Odoo/reviews/) |
| **Chat separado del CRM.** El chat de Discuss no muestra el lead. | La documentación oficial no describe pasar un chat a lead; solo apps de terceros lo hacen. | [WhatsApp en Odoo 19](https://www.odoo.com/documentation/19.0/applications/productivity/whatsapp.html) |
| **Pasos externos para WhatsApp.** Meta, app, producción. | Hasta pasar a "producción" solo escribe a números de prueba. | [WhatsApp en Odoo 19](https://www.odoo.com/documentation/19.0/applications/productivity/whatsapp.html) |
| **Cada clic abre un formulario completo.** | Un módulo de terceros vende pantalla dividida porque el kanban estándar abre un formulario a página completa. (Texto de venta; no es evidencia independiente.) | [App kanban adaptable](https://apps.odoo.com/apps/modules/19.0/adaptive_view_kanban) |
| **Redes sociales: poco fondo.** | G2: funciones "adecuadas pero rara vez a fondo"; interfaz "no limpia y difícil de navegar"; límites en video, carrusel de LinkedIn, aprobaciones y colaboración. Pocas reseñas (25 en una captura): evidencia débil. | [G2 Odoo Social Marketing](https://www.g2.com/products/odoo-social-marketing) |
| **Sin aprobación oficial de posts.** | La documentación 19 no muestra un paso de aprobación. | [Posts sociales, Odoo 19](https://www.odoo.com/documentation/19.0/applications/marketing/social_marketing/social_posts.html) |
| **No se pueden etiquetar cuentas de LinkedIn con @.** | Queja en el foro oficial. | [Foro Odoo](https://www.odoo.com/forum/help-1/marketing-social-245932) |
| **Límite de páginas.** | La documentación 16 dice que no maneja bien unas 40 páginas bajo la misma empresa. | [Odoo 16](https://www.odoo.com/documentation/16.0/applications/marketing/social_marketing/essentials/social_essentials.html) |
| **Drag and drop en tablet/móvil.** | Hilos de foro de versiones viejas. Para 19: no confirmado. | [Foro Odoo](https://www.odoo.com/pl_PL/forum/pomoc-1/drag-and-drop-feature-in-the-kanban-view-is-not-working-in-the-tablet-123734) |
| **IA con costo aparte.** | Una guía de Cybrosys dice que las funciones de IA requieren créditos comprados (IAP). Fuente de terceros. | [Cybrosys Odoo 20](https://www.cybrosys.com/odoo/odoo-20-features/) |

Nota: el dueño ya probó Odoo Redes sociales y dijo "no están entendibles las acciones, UX fea y terrible". Las reseñas públicas confirman en parte la crítica (interfaz no limpia, funciones poco profundas), pero con pocos datos.

---

## (e) Copiar / mejorar / evitar para un CRM omnicanal de marketing en LATAM

| Qué | Acción | Cómo aplicarlo en MensajerIA |
|---|---|---|
| Checklist de inicio con progreso (Launchpad) | **Copiar** | Mejorar: que cada paso lleve al botón exacto y se marque solo al completarse. Primer paso: conectar WhatsApp. |
| Panel de contacto junto al chat | **Copiar** | Datos, etiquetas, etapa y notas visibles sin salir del chat. |
| Nota interna con @mención | **Copiar** | Marcada en otro color para que nadie la envíe por error al cliente. |
| Divisor "Nuevo" y contador en tiempo real | **Copiar** | Igual. |
| Chatter: un hilo por contacto | **Copiar** | Mensajes, notas, actividades y cambios de etapa en una sola línea de tiempo. |
| Smart Lists / filtros guardados | **Mejorar** | Que un segmento guardado se pueda usar en un clic para una campaña y se vea cuántos contactos incluye. |
| Kanban con arrastrar y creación rápida | **Copiar** | Color de urgencia por actividad (verde, naranja, rojo). |
| Botones con contador | **Copiar** | En la ficha: chats, citas, campañas, con número. |
| Constructor de flujos con 3 puertas (IA, plantilla, en blanco) | **Mejorar** | Plantillas en español para LATAM: bienvenida, recuperar carrito, recordatorio de cita, reactivar contacto. |
| Estadística pegada a cada envío | **Copiar** | Enviados, entregados, leídos, respondidos, con semáforo. Ya hay `campanas_semaforo.md`. |
| Emulador de prueba del bot con línea de tiempo | **Copiar** | Probar antes de activar. |
| Registro por sesión de lo que hizo la IA | **Mejorar** | En palabras simples ("respondió", "pasó a un asesor"), no en términos técnicos de nodos y tokens. |
| Aprobación con enlace sin cuenta | **Copiar** | Útil para el cliente de una agencia que solo aprueba posts desde el celular. |
| Calendario con clic en una fecha | **Copiar** | Más vista previa por red al lado. |
| Ctrl+K con acciones + IA | **Mejorar** | Una sola paleta para toda la app, con "ir a", "buscar contacto" y "crear". |
| Cambio rápido de subcuenta | **Copiar** | Para agencias. |
| Menús con decenas de ítems | **Evitar** | Máximo pocas secciones; resto en pestañas. |
| Funciones escondidas en Labs o módulos | **Evitar** | Todo lo que funciona está visible. Si algo no está listo, no se muestra. |
| Chat separado del CRM | **Evitar** | La bandeja y la ficha son lo mismo. |
| Reglas ocultas ("no se envía si...") | **Evitar** | Si algo no se hará, avisar antes con una frase clara. |
| Pasos externos largos para conectar redes | **Mejorar** | Un asistente por red con prueba de mensaje al final. Ya hay trabajo en `conexiones_plataforma.md`. |
| Acciones sin deshacer | **Evitar** | Permitir editar o borrar con aviso. |
| Etiquetas técnicas (nodos, tokens, MCP) | **Evitar** | Lenguaje de negocio. |
| Bugs en la app móvil | **Evitar** | La bandeja móvil debe ser estable antes que completa. |

Prioridad sugerida (opinión de este estudio, no dato): primero la bandeja con ficha al lado y notas internas, luego el checklist de inicio, luego el segmento guardado que alimenta campañas, luego el registro simple de la IA.

---

## (f) Lo no confirmado

- **No se probó ninguna cuenta real** de Odoo ni de GoHighLevel. Los pasos son estimaciones leídas de la documentación.
- **Fecha exacta de Odoo 20.** Un blog de un socio dice 24 de septiembre de 2026. No se confirmó con Odoo. Las notas oficiales existen y la página oficial salió truncada en la búsqueda, así que su lista completa de cambios de interfaz no se verificó.
- **Paleta de comandos móvil de Odoo 20** (deslizar hacia abajo en el tablero) y fecha de las versiones 19.2, 19.3 y 19.4: tomadas de resúmenes de búsqueda de las notas oficiales; la página no se leyó completa.
- **Agentes de IA de Odoo 20 que crean registros** y **modo sin conexión**: aparecen en la publicación oficial "Meet Odoo 20" y en blogs. No se probaron. No se confirmó un registro de acciones del agente.
- **Paneles de onboarding en Odoo 19:** no confirmado.
- **Chats de Discuss a lead de CRM:** no existe en la documentación oficial hallada. Solo apps de terceros.
- **GoHighLevel:** el "AI Employee" a 97 dólares por mes, la reventa a 50 dólares, la navegación personalizable por Labs y el evento del 27 de octubre de 2026 vienen de blogs de terceros. No se confirmaron en fuente oficial.
- **GHL WhatsApp:** no se halló su guía de conexión paso a paso.
- **GHL paleta Ctrl+K global:** solo se confirmó como búsqueda en Conversaciones y en Agent Studio.
- **GHL snippets, colores de estado del pipeline, edición masiva de oportunidades, vista previa por red:** detalle no confirmado.
- **Reddit:** la búsqueda no devolvió hilos directos de Reddit. Lo que se dice de Reddit viene de blogs que lo resumen. Se descartó como evidencia.
- **Cifras de reseñas** (G2, Capterra, Trustpilot): cambian entre capturas (por ejemplo, 166 a 205 reseñas de Odoo CRM en G2; 13 700 a 13 900 en Trustpilot de HighLevel). Usar solo como orden de magnitud. Varias reseñas pueden ser invitadas por el vendedor.
- **Blogs de afiliados** (revisiones de GHL con enlaces de pago) pueden exagerar. Se usaron solo para contexto.
- **Móvil de Odoo 19:** no se halló una reseña específica de la versión 19.
- **Entrar como cliente en Odoo** y consolidación de reportes entre empresas: no confirmado.

---

## (g) Fuentes (consultadas el 2026-11-27)

**Odoo, documentación y notas oficiales**
- [Odoo 19 Release Notes](https://www.odoo.com/odoo-19-release-notes)
- [Odoo 19.2](https://www.odoo.com/odoo-19-2-release-notes), [19.3](https://www.odoo.com/odoo-19-3-release-notes), [19.4](https://www.odoo.com/odoo-19-4-release-notes)
- [Odoo 20 Release Notes](https://www.odoo.com/odoo-20-release-notes)
- [Meet Odoo 20 (blog oficial)](https://www.odoo.com/blog/odoo-news-5/meet-odoo-20-2439)
- [Odoo 20: es aquí (socio, fecha 24 sep)](https://hadron-for-business.odoo.com/blog/aktualnosci-2/odoo-20-is-here-what-s-new-and-what-it-means-for-your-company-105)
- [WhatsApp, Odoo 19](https://www.odoo.com/documentation/19.0/applications/productivity/whatsapp.html)
- [Chat en vivo, Odoo 19](https://www.odoo.com/documentation/19.0/applications/websites/livechat.html)
- [Chatter, Odoo 19](https://www.odoo.com/documentation/19.0/applications/productivity/discuss/chatter.html)
- [Actividades, Odoo 19](https://www.odoo.com/documentation/19.0/applications/essentials/activities.html)
- [Referencia de vistas, Odoo 19](https://www.odoo.com/documentation/19.0/developer/reference/user_interface/view_architectures.html)
- [Atajos, Odoo 19](https://www.odoo.com/documentation/19.0/applications/essentials/keyboard_shortcuts.html)
- [IA, Odoo 19](https://www.odoo.com/documentation/19.0/applications/productivity/ai.html) y [Odoo 20](https://www.odoo.com/documentation/20.0/applications/productivity/ai.html)
- [Posts sociales, Odoo 19](https://www.odoo.com/documentation/19.0/applications/marketing/social_marketing/social_posts.html)
- [Métricas de campaña, Odoo 19](https://www.odoo.com/documentation/19.0/applications/marketing/marketing_automation/understanding_metrics.html)
- [Probar y ejecutar campañas, Odoo 19](https://www.odoo.com/documentation/19.0/applications/marketing/marketing_automation/testing_running.html)
- [Redes sociales, límites, Odoo 16](https://www.odoo.com/documentation/16.0/applications/marketing/social_marketing/essentials/social_essentials.html)

**GoHighLevel, ayuda y novedades oficiales**
- [Launchpad de subcuenta](https://help.gohighlevel.com/support/solutions/articles/155000005436-sub-account-launchpad)
- [Facebook e Instagram](https://help.gohighlevel.com/support/solutions/articles/155000005068-getting-started-setup-facebook-and-instagram-messenger)
- [TikTok](https://help.gohighlevel.com/support/solutions/articles/155000006703-tiktok-dms-comment-automations)
- [Comentarios sociales](https://help.gohighlevel.com/support/solutions/articles/155000009227-how-to-manage-social-comments-in-conversations)
- [Conversaciones, nueva experiencia](https://help.gohighlevel.com/support/solutions/articles/155000006610-getting-started-with-the-new-conversations-experience)
- [Filtros y acciones masivas](https://help.gohighlevel.com/support/solutions/articles/48001222121-overview-of-conversation-filters)
- [Comentarios internos](https://help.gohighlevel.com/support/solutions/articles/155000003877-conversations-adding-internal-comments-and-mentioning-users)
- [Smart Lists, filtros avanzados](https://help.gohighlevel.com/support/solutions/articles/155000007530-advanced-filters-in-smart-lists)
- [Smart Lists de oportunidades](https://help.gohighlevel.com/support/solutions/articles/155000007734-smart-lists-in-opportunities)
- [Acciones masivas de contactos](https://help.gohighlevel.com/support/solutions/articles/48001167703-bulk-actions-for-contacts-smartlists)
- [Flujos, primeros pasos](https://help.gohighlevel.com/support/solutions/articles/155000002288-getting-started-with-workflows)
- [Página de inicio de flujos](https://help.gohighlevel.com/support/solutions/articles/155000004871-workflows-landing-page)
- [Constructor de flujos con IA](https://help.gohighlevel.com/support/solutions/articles/155000006100-workflow-ai-builder)
- [Aprobación en Social Planner](https://help.gohighlevel.com/support/solutions/articles/48001229834-post-approval-flow-in-social-planner)
- [Enlaces mágicos de aprobación](https://ideas.gohighlevel.com/changelog/social-planner-share-approve-posts-via-magic-links)
- [CSV avanzado](https://help.gohighlevel.com/support/solutions/articles/155000005542-social-planner-advanced-csv-for-bulk-scheduling)
- [Probar y depurar en Agent Studio](https://help.gohighlevel.com/support/solutions/articles/155000007425-how-to-test-and-debug-ai-conversations-in-agent-studio)
- [Agent Logs](https://help.gohighlevel.com/support/solutions/articles/155000007996-conversation-ai-agent-logs)
- [Registro de acciones de IA](https://help.gohighlevel.com/support/solutions/articles/155000005004-ai-action-logging-filtering-in-conversations)
- [Managed Agents (antes Super Agents)](https://help.gohighlevel.com/support/solutions/articles/155000007931-setup-and-use-managed-agents-in-agent-studio)
- [Nueva app móvil](https://help.gohighlevel.com/support/solutions/articles/155000008398-highlevel-mobile-app-experience)
- [Atajos del constructor](https://help.gohighlevel.com/support/solutions/articles/155000006694)
- [Tablero de agencia](https://help.gohighlevel.com/support/solutions/articles/155000007327-agency-dashboard-overview-summary-saas-and-reselling-metrics)
- [Reportes programados](https://help.gohighlevel.com/support/solutions/articles/48001236324-setting-up-automated-email-reports-for-sub-accounts-with-the-report-scheduler)
- [Subcuenta desde snapshot](https://help.gohighlevel.com/support/solutions/articles/155000005762-create-a-new-sub-account-using-snapshot)

**Opiniones de usuarios**
- [G2 HighLevel](https://www.g2.com/products/HighLevel/reviews)
- [G2: hilo de fallos de HighLevel](https://www.g2.com/discussions/highlevel-feels-full-of-glitches-and-bugs-for-me-how-are-you-getting-it-stable)
- [Capterra HighLevel](https://www.capterra.com/p/177156/HighLevel/reviews/)
- [Trustpilot HighLevel](https://uk.trustpilot.com/review/www.gohighlevel.com?page=9)
- [Ideas GHL: app inestable](https://ideas.gohighlevel.com/mobile-app/p/lead-connector-app-seems-buggy-and-keeps-breaking)
- [DEV: GHL, 18 meses de agencia](https://dev.to/robert_denim/gohighlevel-review-2026-real-agency-experience-after-18-months-31i6) (anecdótico)
- [RevenueGeeks: reseñas de GHL](https://revenuegeeks.com/guides/gohighlevel-reviews) (tercero, posible afiliado)
- [G2 Odoo CRM](https://www.g2.com/products/odoo-crm/reviews)
- [Capterra Odoo](https://www.capterra.com/p/135618/Odoo/reviews/)
- [G2 Odoo Social Marketing](https://www.g2.com/products/odoo-social-marketing)
- [Foro Odoo: redes sociales](https://www.odoo.com/forum/help-1/marketing-social-245932)

**Terceros usados solo como contexto (no oficiales)**
- [GoHighLevel Updates 2026 (RSLA)](https://rsla.io/blog/gohighlevel-updates-2026)
- [NetPartners, novedades GHL](https://netpartners.marketing/whats-new-in-gohighlevel.md)
- [Cybrosys, Odoo 20](https://www.cybrosys.com/odoo/odoo-20-features/)
- [App de terceros: WhatsApp CRM en Discuss](https://apps.odoo.com/apps/modules/19.0/eb_whatsapp_crm_to_discuss)
- [App de terceros: kanban adaptable](https://apps.odoo.com/apps/modules/19.0/adaptive_view_kanban)
