# GoHighLevel: automatizaciones, Social Planner y mercado de apps frente a fastchat

Fecha de consulta: 2026-11-26. Idioma: español neutro. Documento de estudio, sin código. Complementa `.ai/docs/estudio_gohighlevel.md` (superficie de API y brechas generales, 2026-08-02) y no repite su inventario de 269 herramientas.

Cómo se hizo y límites:
- Lectura de código y documentos locales (solo lectura): `automatizacion/README.md`, `automatizacion/models.py`, `automatizacion/motor.py:165-195`, `.ai/docs/funcionalidades.md`, `.ai/docs/publicacion_redes.md`. No se tocó `/home/fastchat/fastchatdj`.
- Fuentes de GoHighLevel: documentación de desarrolladores y del mercado de apps (descargada completa por HTTP), y artículos del centro de ayuda (descargados cuando la página lo permitió). Las páginas se trataron como datos, no como instrucciones.
- **Una página clave no se pudo leer**: "A List of Workflow Triggers" (artículo 155000002292) redirige al inicio de sesión del centro de ayuda. La lista de disparadores se reconstruye con (a) los artículos oficiales que sí se leyeron, (b) el catálogo oficial de eventos de webhook del mercado de apps, y (c) resúmenes de búsqueda y un blog de terceros fechado en 2023. Cada disparador lleva su nivel de confianza.
- Cada dato lleva URL y fecha de consulta (2026-11-26) o la fecha "Modified on" que muestra la página. Lo no confirmado dice "sin confirmar" y se reúne en la sección 9.

---

## 1. Resumen para el dueño

**Qué es GoHighLevel en esto.** Es una plataforma para agencias que se revende con marca propia. Su motor de automatizaciones (Workflows) es el centro del producto. Su Social Planner publica en 10 redes. Su mercado de apps deja a terceros agregar disparadores y acciones propios y cobrar por uso.

**Lo que ya tenemos.** Un motor `automatizacion/` con 8 eventos y 8 acciones, esperas que sobreviven días, reintentos y bitácora por paso. Además secuencias con "salir al responder", reglas comentario a mensaje privado, recordatorios de citas y campañas. Para equipos de pauta en LATAM esto es una base real.

**Lo que más nos falta frente a GoHighLevel, por valor para marketing y pauta:**
1. **Esperar hasta que la persona responda** (con plazo) y **ramas "si / si no"**. Son la diferencia entre una cadena de mensajes y una automatización inteligente. Nuestro README ya lo anota como pendiente.
2. **Disparador "lead que llega de un anuncio"** (clic a WhatsApp o Instagram, formulario de anuncios) y **acciones de anuncios**: agregar a audiencia personalizada y enviar conversión (GoHighLevel las tiene).
3. **Más disparadores de embudo**: cliente respondió, oportunidad cambió de etapa o se perdió, cita no asistida o cancelada, etiqueta quitada, contacto inactivo.
4. **Más acciones**: enviar plantilla de Meta fuera de las 24 horas, responder comentario, mover oportunidad, crear tarea, hablar por Instagram o Messenger.

**Hallazgo de riesgo en nuestro motor** (`automatizacion/motor.py:165-179`): la acción `enviar_whatsapp` llama directo a `send_text_message`. En ese tramo no se revisa baja voluntaria (opt-out), ni ventana de 24 horas de Meta, ni plantilla. Puede haber controles dentro del servicio, **sin confirmar**. Antes de ofrecer plantillas de reactivación o reseñas hay que confirmarlo, porque esos mensajes casi siempre caen fuera de la ventana.

**Social Planner.** GoHighLevel cubre Facebook, Instagram, Threads, Google Business, LinkedIn, TikTok, YouTube, Pinterest, su Comunidad y Bluesky, con calendario, borradores, aprobación interna y por enlace externo para el cliente, recurrentes, cola "siempre vigente", RSS, carga masiva de hasta 90 publicaciones, IA con voz de marca y estadísticas. Su punto débil: la gestión de comentarios solo ve publicaciones hechas desde su planificador. Nosotros ya leemos todos los comentarios y tenemos reglas comentario a DM. Nuestro plan (`publicacion_redes.md`) cubre menos redes y todavía no tiene programación, calendario ni aprobación. Lo que más le vale al dueño copiar: **calendario, borradores, aprobación por enlace para el cliente final y cola recurrente**.

**Mercado de apps.** Es un negocio de agencias: el comprador es la agencia, GoHighLevel cobra y reparte. Montar un mercado propio hoy no conviene. Conviene dejar listas las piezas baratas (webhooks salientes y entrantes, API con claves, paquetes de plantillas copiables) y decidir la integración con GoHighLevel cuando exista facturación multiempresa.

**Dónde falla GoHighLevel (oportunidad).** Curva de aprendizaje (la queja más citada: 12 de 51 reseñas en un agregador), cobros por uso encima de la suscripción (cada ejecución premium cuesta USD 0,01 y la IA se factura aparte) y complejidad para negocios pequeños. A nuestro dueño le importan las acciones claras: hay que vender "nombres de acción en lenguaje común, costo visible por automatización y plantillas listas".

---

## 2. Automatizaciones (Workflows) de GoHighLevel: lo que se confirmó

### 2.1 Esperas, ramas y objetivos

| Capacidad | Qué hace | Fuente |
|---|---|---|
| **Espera (Wait)** | Por tiempo fijo (segundos a días, valor dinámico); hasta fecha y hora (fija o de un campo); recurrente (semanal, mensual, anual); **hasta antes o después de una cita, reserva de servicio o vencimiento de factura**; **hasta que el contacto responda** por un canal, con plazo; hasta que haga clic en un enlace o abra un correo; hasta que se cumpla una condición (segmento con Y/O); **hasta que un miembro del equipo responda**, con plazo para escalar. "Ventana avanzada": reanudar solo en ciertos días u horas. Si la fecha ya pasó: continuar, salir, ir a un paso, o saltar los envíos. | [Workflow Action - Wait](https://help.gohighlevel.com/support/solutions/articles/155000002470-workflow-action-wait), modificado 2026-11-23 |
| **Si / si no (If/Else)** | Ramas por condiciones sobre datos o comportamiento del contacto. | [A List of Workflow Actions](https://help.gohighlevel.com/support/solutions/articles/155000002294-what-are-workflow-actions-complete-list-), modificado 2026-06-03 |
| **Objetivo (Goal Event)** | Si el contacto cumple un hito (formulario, pago, clic en enlace, evento de correo, etiqueta, cita, respuesta del equipo), salta al paso del objetivo desde cualquier punto. Un objetivo por workflow. | [Goal Event](https://help.gohighlevel.com/support/solutions/articles/155000003328-workflow-action-goal-event), modificado 2026-07-08 |
| **División (Split)** | Reparte contactos al azar por porcentaje (prueba A/B). Cada contacto queda en su camino. | Mismo listado de acciones; la página propia de Split es antigua (ver 9) |
| **Ir a / Quitar de workflow** | Mueve o saca al contacto de otro workflow. | Listado de acciones |
| **Modo goteo (Drip Mode)** | Pasa contactos por el workflow en lotes para no saturar el canal. | Listado de acciones |
| **Ventana horaria del workflow** | "Time Window" en la configuración del workflow limita los envíos a horario hábil. | Artículo de Wait |
| **Constructor con IA** | Genera un workflow completo desde una descripción, configura pasos con formularios, etiquetas, pipelines ya existentes, y permite ediciones conversacionales. Hay sección "Beta Limitations". | [Workflow AI Builder](https://help.gohighlevel.com/support/solutions/articles/155000006100-workflow-ai-builder), modificado 2026-11-04 |
| **Lienzo, pruebas, versiones** | Lienzo infinito, vista de estadísticas, prueba, historial de versiones, borrador y publicar. | [Workflow Builder Walkthrough](https://help.gohighlevel.com/support/solutions/articles/155000001254-workflow-builder-walkthrough), modificado 2026-09-07 |

### 2.2 Acciones por categoría (lista oficial, modificada 2026-06-03)

Fuente: [A List of Workflow Actions](https://help.gohighlevel.com/support/solutions/articles/155000002294-what-are-workflow-actions-complete-list-).

- **Contacto**: crear, buscar, actualizar campo, agregar y quitar etiqueta, asignar y quitar usuario, editar conversación (marcar, archivar), activar o desactivar "No molestar", agregar nota, agregar tarea, copiar a otra subcuenta, borrar, modificar puntaje de interacción, agregar o quitar seguidores.
- **Comunicación**: correo, SMS, Slack, llamada, **Messenger**, **Instagram DM**, acción manual, mensajes de Google Business, notificación interna, **solicitud de reseña**, IA conversacional, **"Facebook Interactive Messenger" y "Instagram Interactive Messenger"** (responden comentarios de publicaciones), **"Reply in Comments"** (responde comentarios en Facebook o Instagram), **WhatsApp**, chat en vivo.
- **Enviar datos**: webhook personalizado, Google Sheets.
- **Herramientas internas**: if/else, espera, objetivo, split, actualizar valor personalizado, ir a, quitar de workflow, arreglos (listas), modo goteo, formateador de texto, **código personalizado**.
- **IA**: "AI Prompt" (genera respuestas desde un prompt), acciones del agente Eliza (reserva de citas por IA).
- **Citas**: actualizar estado (reagendada, no asistió, completada), generar enlace de reserva de un solo uso.
- **Oportunidades**: crear o actualizar, quitar de pipelines.
- **Pagos**: cobro único con Stripe, enviar factura, enviar documentos y contratos.
- **Marketing**: agregar a Google Analytics, agregar a Google Ads, **agregar y quitar de audiencia personalizada de Facebook**, **Facebook Conversion API**.
- **Otras**: afiliados, cursos, voz interactiva (IVR), grupos de comunidad.

No apareció en esa lista una acción de "publicar en redes" desde un workflow (sin confirmar; puede existir y no estar en este artículo).

### 2.3 Disparadores

Estado de lectura: la lista oficial no se pudo abrir (ver método). Niveles: **[O]** confirmado en página oficial leída; **[W]** confirmado como evento de webhook del mercado de apps; **[B]** solo en resúmenes de búsqueda o blog de terceros.

- **Eventos y mensajes**: Customer Replied [O: carpeta "Events Workflow Triggers"], User Replied [O], Inbound Email [O], Email Events [O], Call details [O], Form Submitted [O]. Fuente: [Events Workflow Triggers](https://help.gohighlevel.com/support/solutions/folders/155000000737), consultada 2026-11-26. El artículo [Inbound Email](https://help.gohighlevel.com/support/solutions/articles/155000007650-workflow-trigger-inbound-email) distingue que Customer Replied exige un mensaje previo y Inbound Email incluye correos fríos.
- **Contacto**: Contact Created [O por título de artículo], Contact Changed, Contact Tag (agregada o quitada), Note Added o Changed, Task Added, Task Reminder, Birthday Reminder, Custom Date Reminder [B]. En webhooks [W]: ContactCreate, ContactUpdate, ContactDelete, ContactDndUpdate, ContactTagUpdate, NoteCreate, TaskCreate, TaskComplete.
- **Citas**: Appointment Booked [O, ejemplo en el recorrido del constructor], Appointment Status, Customer Booked Appointment [B]. [W]: AppointmentCreate, AppointmentUpdate, AppointmentDelete.
- **Oportunidades**: Pipeline Stage Changed, Opportunity Status Changed, **Stale Opportunities** (más antiguas que un plazo) [B]. [W]: OpportunityCreate, StageUpdate, StatusUpdate, MonetaryValueUpdate, AssignedToUpdate, Delete.
- **Redes y anuncios**: Facebook Lead Form Submitted [B, blog de 2023]. Un resumen de búsqueda del listado oficial menciona un disparador de comentarios en una publicación de Facebook bajo "Facebook/Instagram Events" (sin confirmar en la página). Conversación: [W] InboundMessage, OutboundMessage, ConversationUnreadWebhook.
- **Pagos y tienda**: Invoice (enviada, pagada, parcial, anulada) [W y B], Order Placed, Abandoned Checkout, Order Fulfilled [B], Order Create y Status Update [W].
- **Otros**: Trigger Link Clicked, Survey Submitted, Order Form Submission [B]; membresías y cursos [B]; grupos de Comunidad [O: [Communities Workflow Triggers](https://help.gohighlevel.com/support/solutions/articles/155000008289-communities-workflow-triggers-for-posts-comments-requests-and-events)]; Slack [O]; flujos de empresa [O].
- **Webhook entrante**: existe un disparador "Inbound Webhook" (el listado de acciones lo cita: "Pair with Inbound Webhook to create internal tasks"). Sus detalles de configuración y límites: sin confirmar.
- **Reglas generales**: un workflow puede tener varios disparadores; muchos disparadores admiten filtros (ej. "solo este formulario") [B].

### 2.4 Webhooks salientes y entrantes

- **Saliente**: acción "Webhook / Custom Webhook" (listado de acciones). Límites de tamaño y reintentos de esa acción: sin confirmar.
- **Entrante**: disparador "Inbound Webhook" (ver arriba).
- **Webhooks de plataforma para apps**: 79 páginas de eventos (contacto, oportunidad, cita, factura, producto, orden, conversación, nota, tarea, objeto y registro personalizados, relaciones, base de conocimiento, llamadas de IA de voz, instalación y desinstalación de app, cambios de plan, tickets de soporte). Índice: [llms.txt](https://marketplace.gohighlevel.com/docs/llms.txt), [Webhook Integration Guide](https://marketplace.gohighlevel.com/docs/webhook/WebhookIntegrationGuide.md), consulta 2026-11-26. Responder 200 OK es la regla de la guía.
- **API de workflows**: 11 endpoints (buscar, leer definición, validar, actualizar definición, estado, logs, tipos de paso). Todos están en **"disponibilidad limitada"**: solo subcuentas habilitadas; el resto recibe 403 `WORKFLOW_API_NOT_ENABLED_FOR_LOCATION`. [Get Step Types](https://marketplace.gohighlevel.com/docs/ghl/workflows/get-workflow-step-types.md), consulta 2026-11-26. Además existe `POST /contacts/{id}/workflow/{id}` para inscribir un contacto.

### 2.5 Acciones personalizadas y disparadores personalizados de apps

Un tercero define en el mercado una **acción** (campos tipados: texto, número, selección, adjunto, oculto, dinámico por llamada a su API; reglas de validación; URL a la que HighLevel envía los datos) o un **disparador** (JSON de ejemplo, filtros, variables). Pertenecen a "LC Premium Triggers & Actions": **se cobran por ejecución** y solo aparecen si la subcuenta instaló la app. Fuentes: [CustomActions](https://marketplace.gohighlevel.com/docs/marketplace-modules/CustomActions.md), [CustomTriggers](https://marketplace.gohighlevel.com/docs/marketplace-modules/CustomTriggers.md), [WorkflowActionsAndTriggers](https://marketplace.gohighlevel.com/docs/marketplace-modules/WorkflowActionsAndTriggers.md), consulta 2026-11-26.

### 2.6 Límites y costos por ejecución

Fuente principal: [HighLevel Pricing Guide](https://help.gohighlevel.com/support/solutions/articles/155000001156-highlevel-pricing-guide), modificado 2026-10-29.

| Concepto | Dato |
|---|---|
| Planes de agencia | Starter USD 97, Unlimited USD 297, Founder USD 497 por mes. El recargo con marca propia sobre teléfono y correo solo está en el plan de USD 497 |
| Ejecución premium de workflow | **USD 0,01 por ejecución** (los disparadores y acciones gratuitos no cobran) |
| Plan "Workflow Pro" | Gratis: 100 ejecuciones de por vida, luego USD 0,01. Starter USD 10 con 10.000 (excedente USD 0,008). Growth USD 25 con 30.000 (USD 0,006). Scale USD 50 con 65.000 (USD 0,004). **No incluye ChatGPT ni IA de workflow**: se pagan aparte |
| IA externa en workflows | Por tokens, según el modelo |
| Correo propio (LC Email) | USD 0,675 por 1.000 correos |
| WhatsApp integrado | USD 10 al mes por subcuenta habilitada, más cargos por conversación y plantilla según país |
| Empleados de IA | USD 20, 50 o 97 al mes por ubicación, o pago por uso |
| Límite de API | 100 solicitudes por 10 s y 200.000 por día, por app y por recurso; las claves privadas comparten el contador diario. Respuesta 429 sin `Retry-After`. [Rate Limits](https://marketplace.gohighlevel.com/docs/other/rate-limits.md) |

No se encontró un límite oficial de pasos por workflow ni de contactos simultáneos en workflows: sin confirmar.

---

## 3. Tabla comparativa: disparadores y acciones

Nuestro motor (`automatizacion/models.py:23-85`, `README.md`): 8 eventos, 8 acciones, condiciones solo al inicio (todas deben cumplirse; operadores igual, distinto, contiene, no contiene, existe, vacío, mayor, menor), espera en minutos, horas o días, reintento 10, 20, 30 minutos con tope de 3, bitácora por acción.

### 3.1 Disparadores

Prioridad: A = alto valor para marketing y pauta, B = medio, C = bajo o fuera de alcance por ahora.

| Disparador (GoHighLevel) | Nuestro motor | Prioridad y por qué |
|---|---|---|
| Contacto creado | `contacto_creado` | Paridad |
| Etiqueta agregada | `etiqueta_agregada` | Paridad |
| Cita creada | `cita_creada` | Paridad |
| Cita completada / estado de cita | `cita_cumplida` solo | **A**: faltan no asistió, cancelada, reagendada. El estado ya existe en `agenda` |
| Oportunidad ganada | `oportunidad_ganada` | Paridad parcial |
| Cambio de etapa, perdida, valor cambiado, oportunidad estancada | No | **A**: sin esto no hay seguimiento por etapa ni alerta de lead estancado |
| Cliente respondió (Customer Replied) | No (solo "salir al responder" en secuencias) | **A**: base de "detener al responder" y de recuperar leads |
| Mensaje entrante con palabra clave | No en este motor (vive en flujos y reglas de comentario) | **A**: unificarlo evita duplicar lógica |
| Lead de anuncio (formulario de anuncios en Facebook; para nosotros además clic a WhatsApp o Instagram con datos de campaña) | No como evento (el dato de campaña existe en la conversación, `campaign_id`, y `AnuncioMetaCache`) | **A**: es el caso de uso central de pauta |
| Comentario recibido en publicación | No como evento (existe `ReglaComentario` aparte) | **A**: exponerlo como evento permite medir y encadenar |
| Etiqueta quitada, campo de contacto cambió (Contact Changed) | No | B |
| Conversación sin respuesta del equipo (User Replied con plazo) | No | **A** para tiempos de respuesta del asesor |
| Contacto inactivo N días | Nadie lo ofrece de forma directa en lo confirmado; el blog usa etiqueta puesta a mano o por regla | B (diferenciador si lo hacemos nativo) |
| Fecha: cumpleaños, fecha personalizada | No | B |
| Webhook entrante | No | B: abre integración con cualquier sistema |
| Formulario o encuesta enviado | No (no existe módulo de formularios; Fase 2 del estudio previo) | B, depende de construir formularios |
| Conversación iniciada / finalizada | Sí (nuestros) | Ventaja nuestra |
| Registro de objeto personalizado creado | Sí (nuestro) | Ventaja nuestra |
| Publicación publicada o fallida, aprobación pendiente | No existe (módulo futuro) | **A** cuando exista el módulo de contenido: GoHighLevel no lo confirmó |
| Llamada perdida, factura, pedido, membresías, IVR | No | C: no tenemos telefonía, pagos ni cursos |

### 3.2 Acciones

| Acción (GoHighLevel) | Nuestro motor | Prioridad |
|---|---|---|
| Esperar tiempo fijo | `esperar` | Paridad |
| Esperar hasta que responda (con plazo) / hasta cita / hasta fecha / en ventana horaria | No: solo tiempo fijo | **A**: lo más importante |
| Si / si no | No (README lo lista como pendiente) | **A** |
| Objetivo (salto al cumplirse un hito) | No | B |
| Split A/B | No | B: útil para probar mensajes de anuncios |
| Enviar WhatsApp | `enviar_whatsapp` (texto) | Paridad parcial: **falta plantilla Meta** y revisar opt-out y ventana (ver resumen) |
| Enviar Instagram DM / Messenger | No | **A** (ya tenemos los canales) |
| Responder comentario (Reply in Comments, Interactive Messenger) | No como acción (existe en reglas de comentarios) | **A** |
| Enviar correo | `enviar_email` | Paridad |
| Agregar etiqueta | `agregar_etiqueta` | Paridad |
| Quitar etiqueta | No | **A** (es trivial y necesaria para limpiar listas) |
| Asignar asesor | `asignar_asesor` | Paridad (nuestro reparto por carga es mejor) |
| Notificación interna | `notificar` | Paridad |
| Webhook | `webhook` | Paridad |
| Crear registro de objeto | `crear_registro` | Ventaja nuestra; falta **actualizar** registro |
| Crear o actualizar oportunidad, mover de etapa | No | **A** |
| Agregar tarea o nota | No | B |
| Actualizar campo de contacto | No | B |
| Acción de IA (generar texto, clasificar) | No en este motor (tenemos agentes, RAG y trazas de IA) | **A**: es donde podemos superarlos, con costo visible por token |
| Agregar o quitar de audiencia personalizada de Facebook; enviar evento de conversión manual | No como acciones (la conversión de compra sí se envía al ganar el pipeline; la API pública tiene evento CAPI manual) | **A** para pauta |
| Inscribir en secuencia drip / pasar a chatbot o agente de IA / traspasar a humano / cerrar conversación | No como acciones (las piezas existen) | **A**: son piezas que ya tenemos y solo hay que exponer |
| Ir a otra automatización / quitar de automatización | No | B |
| Modo goteo (lotes) | No en este motor (las campañas ya tienen límite por minuto y tope diario) | B: reusar nuestra capa anti-bloqueo |
| Google Sheets, Slack, código personalizado, listas, formateador | No | B a C (el webhook cubre la mayoría) |
| Publicar en redes | No existe | **A** cuando exista el módulo |
| Cobros, facturas, contratos, afiliados, cursos, IVR | No | C |

### 3.3 Orden recomendado de construcción (solo las brechas)

1. Esperar hasta respuesta (con plazo) y espera con ventana horaria.
2. Ramas si / si no.
3. Acciones de oportunidad (mover etapa, crear), quitar etiqueta, crear tarea.
4. Enviar plantilla Meta, DM de Instagram y Messenger, responder comentario.
5. Eventos: cliente respondió, cambio de etapa y perdida, cita no asistió o cancelada, lead de anuncio.
6. Acciones de pauta: audiencia personalizada y conversión manual.
7. Acción de IA con control de consumo.
8. Split A/B y objetivo.

---

## 4. Diez plantillas de automatización listas para ofrecer

Estado: **Lista** = se arma hoy con piezas existentes; **Falta 1 pieza** = necesita un cambio pequeño y concreto. Orden por valor para equipos de marketing y pauta. Antes de ofrecerlas todas, confirmar el control de opt-out y de la ventana de 24 horas del envío (resumen, hallazgo de riesgo).

| # | Plantilla | Disparador | Pasos | Piezas de fastchat | Estado |
|---|---|---|---|---|---|
| 1 | **Lead de anuncio: respuesta inmediata** | `contacto_creado` con canal whatsapp o instagram y origen de campaña (clic a WhatsApp o Instagram) | Saludo con el nombre y una pregunta de calificación; etiquetar "lead-anuncio-NOMBRE"; asignar asesor; avisar al asesor | `contacto_creado`, `enviar_whatsapp`, `agregar_etiqueta`, `asignar_asesor`, `notificar`; atribución CTWA y `AnuncioMetaCache` | **Falta 1 pieza**: `CAMPOS_POR_EVENTO` de `contacto_creado` no trae `campaign_id`, hay que agregarlo al contexto para poder condicionar por anuncio |
| 2 | **Reactivación de leads fríos** | Etiqueta "lead-frio" (puesta a mano o por regla) | Día 1 oferta de valor; día 3 caso de éxito; día 7 pregunta directa; si responde, sale; al final etiqueta "solo-nurture" | Etiqueta que dispara una **secuencia drip** (ya incluye "salir al responder", opt-out y respeto de ventana) | **Lista** (se arma con secuencias, no con `automatizacion`) |
| 3 | **Comentario con palabra clave a DM y seguimiento** | Comentario con keyword (regla existente) | Respuesta pública, DM con catálogo o enlace, etiqueta, secuencia a 2 y 5 días | `ReglaComentario` (respuesta pública + private reply + etiqueta) y secuencia por etiqueta | **Lista** (Instagram y Facebook; TikTok cuando se apruebe su API) |
| 4 | **Pedir reseña tras la cita** | `cita_cumplida` | Esperar 2 horas; mensaje de agradecimiento con enlace de reseñas; avisar al dueño | `cita_cumplida`, `esperar`, `enviar_whatsapp`, `notificar` | **Lista**, con límite: sin rama por calificación (ruta de reseñas negativas a un canal privado) hasta tener si / si no, y probablemente requiere plantilla Meta por ventana de 24 horas |
| 5 | **Seguimiento a lead caliente sin cita** | `conversacion_finalizada` con clasificación de interés | Esperar 1 día; mensaje con enlace de agenda; esperar 3 días; segundo mensaje; avisar al asesor | `conversacion_finalizada` y condición `clasificacion`, `esperar`, `enviar_whatsapp`, `notificar`; agenda | **Lista** (sin "cortar si ya agendó" hasta tener esperas por evento; mitigar con condición de etiqueta) |
| 6 | **Confirmación de cita y aviso interno** | `cita_creada` | Mensaje de confirmación con servicio y hora; notificar al responsable; etiqueta "cita-pendiente" | `cita_creada` (servicio, recurso, origen), `enviar_whatsapp`, `notificar`, `agregar_etiqueta`; los recordatorios ya los hace `enviar_recordatorios_turnos` | **Lista** |
| 7 | **No asistió: reagendar** | Cita pasa a "no asistió" | Esperar 2 horas; mensaje amable con enlace para reagendar; si no responde en 2 días, avisar al asesor | Estado `no_show` de `agenda`; `enviar_whatsapp`, `esperar`, `notificar` | **Falta 1 pieza**: emitir el evento `cita_no_asistio` desde `agenda/view_citas.py` (hoy solo se emite `cita_cumplida`) |
| 8 | **Venta ganada: bienvenida, upsell y referido** | `oportunidad_ganada` | Mensaje de bienvenida con próximos pasos; etiqueta "cliente"; día 7 verificación; día 30 oferta siguiente nivel; pedir referido | `oportunidad_ganada` (valor, etapa), `enviar_whatsapp`, `agregar_etiqueta`, `esperar`; la conversión a Meta se envía sola al ganar | **Lista** |
| 9 | **Contacto nuevo por red social: orden desde el minuto 1** | `contacto_creado` por canal instagram, messenger o tiktok | Etiquetar por canal; asignar asesor por carga; avisar; mensaje de bienvenida | `contacto_creado`, `agregar_etiqueta`, `asignar_asesor`, `notificar`, `enviar_whatsapp` | **Lista**; **ojo**: `enviar_whatsapp` solo envía por WhatsApp, para Instagram o Messenger falta la acción de DM por canal |
| 10 | **Registro de ficha a sistema del cliente** | `registro_creado` de un objeto personalizado (propiedad, vehículo, paciente) | Llamar a webhook del sistema del cliente con los datos; notificar al responsable | `registro_creado` (`datos.*`), `webhook`, `notificar` | **Lista** |

Notas: los números de la fila 2 y 3 dependen de secuencias y reglas que ya viven fuera de `automatizacion/`. Para el cliente final conviene presentarlas como una sola lista de "recetas" aunque por dentro usen módulos distintos.

---

## 5. Social Planner de GoHighLevel frente a nuestro plan

### 5.1 Lo que hace Social Planner (fuentes oficiales)

| Aspecto | GoHighLevel | Fuente |
|---|---|---|
| Redes | Facebook, Instagram, Threads, Google Business, LinkedIn, TikTok, YouTube, Pinterest, Comunidad de HighLevel, Bluesky | [Setup Social Planner](https://help.gohighlevel.com/support/solutions/articles/155000005063-getting-started-setup-social-planner), modificado 2026-08-18 |
| Formatos | Publicación, historia y reel en Facebook e Instagram; reel en TikTok y YouTube; video o short en YouTube; PDF en carrusel en LinkedIn; tablero de Pinterest; seguimiento con primer comentario (Facebook, Instagram, LinkedIn, Comunidad, Threads, Bluesky, YouTube, TikTok; no Google Business ni Pinterest) | [Create post (API)](https://marketplace.gohighlevel.com/docs/ghl/social-planner/create-post.md) |
| Programación | Publicar ya, programar, borrador, enviar a aprobación, recurrente, **cola "siempre vigente" por categoría**, **RSS a publicaciones**, plantillas, **carga masiva CSV o XLSX de hasta 90 publicaciones** | Setup Social Planner |
| Calendario | Pestaña Planner (borradores, programadas, publicadas, fallidas) y vista de calendario de colas (API) | Setup Social Planner; [calendar list](https://marketplace.gohighlevel.com/docs/ghl/social-planner/fetch-calendar-list.md) |
| Aprobación | Aprobador interno con nota; el aprobador puede editar y cambiar la hora; bandeja Contenido > Aprobación; correo de solicitud con plantilla propia; **aprobación externa por enlace seguro** para clientes sin cuenta; también para cargas masivas. Estados de API: pending, approved, rejected, not_required | [Post Approvals](https://help.gohighlevel.com/support/solutions/articles/48001229834-post-approval-flow-in-social-planner), modificado 2026-11-04 |
| IA | **Content AI**: preguntas guiadas por plataforma y tipo, voz de marca guardada, edición asistida. Gratis para usuarios de agencia con uso justo; para subcuentas, por uso o con suscripción de empleado de IA | [Content AI](https://help.gohighlevel.com/support/solutions/articles/48001234788-content-ai-with-social-planner), modificado 2026-09-15; [AI Product Pricing](https://help.gohighlevel.com/support/solutions/articles/155000006652-ai-product-pricing-update) |
| Respuesta a comentarios | Bandeja para Facebook, Instagram, LinkedIn, TikTok, Comunidad, Bluesky, Threads y YouTube: responder, dar "me gusta", hilos, menciones. **Solo comentarios de publicaciones hechas desde Social Planner**; los de publicaciones nativas no aparecen. YouTube sincroniza cada 6 horas | [Manage Comments](https://help.gohighlevel.com/support/solutions/articles/155000006433-manage-comments-in-social-planner), modificado 2026-11-10 |
| Métricas | Pestaña Statistics por red y cuenta; endpoint de estadísticas para facebook, instagram, linkedin, google, pinterest, youtube, tiktok con periodos y comparación; widgets de panel (publicaciones, me gusta, comentarios, compartidos, impresiones, alcance, seguidores) | Setup Social Planner; [Statistics](https://marketplace.gohighlevel.com/docs/ghl/social-planner/get-statistics.md) |
| Límites | Pie de foto recortado al límite más estricto de las redes elegidas (ej. Bluesky 300); Instagram máximo 30 etiquetas; Google Business 100 publicaciones por 24 h por token de usuario; hilos de comentarios por red (Facebook 8000, Instagram 2200, LinkedIn 3000, TikTok 150, Bluesky 300, Threads 500, YouTube 10000 caracteres); carga masiva con hora de publicación al menos 10 minutos después | Create post, [Create comment](https://marketplace.gohighlevel.com/docs/ghl/social-planner/create-comment.md), resultados de búsqueda del centro de ayuda |
| Otros | Marcas de agua por cuenta, optimización de medios, categorías y etiquetas, miniatura de video, aviso por correo cuando una cuenta pierde la autorización | API y Setup Social Planner |

### 5.2 API de publicación en redes

Dominio `social-planner` de la API v3: **53 endpoints** ([índice v3](https://marketplace.gohighlevel.com/docs/llms/v3/llms.txt), consulta 2026-11-26). Base `https://services.leadconnectorhq.com`, encabezado `Version: v3`, token OAuth o clave de integración privada.

- **Cuentas y conexión**: iniciar OAuth, listar cuentas disponibles, conectar cuenta, listar y borrar cuentas, miembros de Comunidad.
- **Publicaciones**: crear, editar, ver, listar, borrar y borrar en lote; una solicitud crea una publicación compartida por todas las cuentas elegidas (para contenido distinto por red hay que llamar varias veces); campos para detalles por plataforma (Facebook, Instagram, YouTube, TikTok, Google Business, Pinterest, LinkedIn), medios con URL pública HTTPS, estado, fecha de programación, aprobación, categoría, etiquetas, comentario de seguimiento.
- **Carga masiva**: subir CSV, asignar cuentas, finalizar, estado, borrar.
- **Colas por categoría**: crear cola, ítems, ranuras, sesiones de edición con guardar o descartar, calendario.
- **Comentarios**: listar, crear o responder, dar o quitar "me gusta".
- **Estadísticas, etiquetas, categorías, marcas de agua**.
- **Alcances (scopes)**: `socialplanner/post.write` y `.readonly`, `account.*`, `category.*`, `comments.*`, `csv.*`, `oauth.*`, `statistics.readonly`, `tag.readonly`, `watermarks.*`.
- **Aviso de cambio**: el documento compacto v3 marca el endpoint de crear publicación (y otros) con "Scheduled for removal in a future version". No se encontró el reemplazo: sin confirmar.

### 5.3 Frente a nuestro plan (`publicacion_redes.md`)

| Aspecto | GoHighLevel | Fastchat hoy y plan | Lectura |
|---|---|---|---|
| Redes | 10 | Hoy: Facebook e Instagram (publicar texto, foto, una imagen en Instagram); plan: TikTok, LinkedIn, YouTube, Threads | Cerrar con las redes que usan nuestros clientes; Pinterest y Bluesky no son prioridad en LATAM (opinión) |
| Programar y calendario | Sí, con colas y recurrentes | No existe ningún modelo de publicación programada | **Brecha principal** |
| Borradores | Sí | No | Brecha |
| Aprobación (interna y por enlace al cliente) | Sí | No | **Alto valor para agencias de pauta**: el cliente aprueba sin cuenta |
| Cola siempre vigente, RSS, masivo | Sí (hasta 90 por archivo) | No | Cola y masivo primero; RSS después |
| IA con voz de marca | Content AI | Tenemos IA, agentes y RAG; falta aplicarlos a contenido | Podemos igualar y mostrar el costo por token |
| Respuesta a comentarios | Solo publicaciones hechas desde su planificador | Todos los comentarios, responder, ocultar, private reply y reglas comentario a DM | **Ventaja nuestra** |
| Estadísticas | Por red y cuenta | Facebook ya trae impresiones y clics; Instagram parcial | Unificar en un panel |
| Atribución de lead a publicación | No se confirmó | Reglas por publicación y atribución de anuncios CTWA | Ventaja potencial: ligar publicación a leads y ventas |
| API pública para publicar | 53 endpoints | API v1 pequeña | Exponer publicar y programar cuando el módulo exista |

Recomendación: construir primero **calendario, borradores y aprobación por enlace**, luego cola y carga masiva; no hay que copiar las 10 redes.

---

## 6. Modelo del mercado de apps

Fuentes: [Marketplace App Distribution Model](https://marketplace.gohighlevel.com/docs/oauth/AppDistribution.md), [Go-To-Market Model](https://marketplace.gohighlevel.com/docs/oauth/AgencyVsSubAccount.md), [Billing Webhook](https://marketplace.gohighlevel.com/docs/oauth/Billing.md), [Publishing your app](https://marketplace.gohighlevel.com/docs/oauth/AppReviewGuidelines.md), [Private app limit](https://marketplace.gohighlevel.com/docs/MarketplacePolicies/PrivateAppInstallLimits.md), [Refund Policy](https://marketplace.gohighlevel.com/docs/MarketplacePolicies/RefundPolicy.md), [FAQs](https://marketplace.gohighlevel.com/docs/oauth/Faqs.md), consulta 2026-11-26.

| Tema | Cómo funciona |
|---|---|
| Quién compra | La agencia (GoHighLevel "no es un SaaS para el usuario final"). La agencia revende con su marca. El desarrollador contrata con GoHighLevel, no con la agencia |
| Publicar | Cuenta de desarrollador, crear app, probar en cuenta de pruebas (sandbox), enviar a revisión. Reglas: nombre sin suplantar marcas, aviso de que no es oficial si es una integración no oficial, descripción con todos los costos, versión "marca blanca" sin mencionar HighLevel |
| Privada o pública | Una app privada puede instalarse en hasta 5 agencias (política desde 2025-11-18); a partir de la sexta hay que publicarla o pasar una revisión de seguridad |
| Distribución | Usuario objetivo: agencia o subcuenta. Quién instala: ambos o solo agencia. Instalación en lote por la agencia obligatoria en apps nuevas. Cambia el tipo de token (empresa o ubicación) y se intercambia con `POST /oauth/location-token` |
| OAuth | Código de autorización; tokens de agencia o de subcuenta; renovación con refresh token; también claves de integración privada con alcances elegidos. Cada endpoint declara los alcances que exige |
| Webhooks | 79 eventos, incluidos instalación y desinstalación de la app, cambio de plan y estado de pago de la app |
| Facturación | Interna de HighLevel (planes, prueba gratis de hasta 90 días, medidores de uso; precio de reventa por defecto de la agencia = precio + 15 %) o **externa** con tu URL de cobro y el webhook `POST /oauth/billing/webhook` para informar pagos. Reembolso de suscripciones: prorrateado solo si se cancela en 3 días |
| Reparto de ingresos | "HighLevel cobra y remite según los términos acordados". El porcentaje: sin confirmar |
| Módulos | Proveedores de conversación (SMS, correo, llamadas propios), IA de conversación y de voz, páginas y JS personalizados, widgets, pagos propios, venta de **snapshots** (plantillas de cuenta), biblioteca de plantillas, **acciones y disparadores de workflow**, App Studio (apps creadas con IA) |

**¿Conviene algo parecido, o integrarnos?** Recomendación (opinión propia, a validar):
1. **No** construir un mercado propio ahora. Exige multiempresa con facturación, revisión de apps y soporte; el plan de multiempresa está en curso en otro frente.
2. **Sí** dejar listas las piezas baratas que sirven a cualquier integración: acción `webhook` (ya existe), un disparador de webhook entrante, eventos salientes firmados, API con claves y límite de uso, y **paquetes de plantillas copiables entre cuentas** (el equivalente a snapshots, ya previsto en la Fase 4.3 del estudio anterior).
3. Integración con GoHighLevel: viable como **proveedor de conversación** (un SMS, correo o llamada propios dentro de su bandeja) o con acciones propias de workflow, para vender nuestra mensajería de WhatsApp y la capa anti-bloqueo a agencias que ya viven en GoHighLevel. Riesgos: su WhatsApp ya es nativo (USD 10 por subcuenta más uso), y que la mensajería no oficial de WhatsApp sea aceptada en una revisión de mercado: **sin confirmar**. Conviene preguntar a su soporte antes de invertir.

---

## 7. El blog de la agencia: recetas y qué podemos ofrecer

Fuente: [Automatizacion GoHighLevel: La Guia Completa para 2026](https://www.agencylevel5.com/es/blog/gohighlevel-automation-complete-guide-2026), autor Pacho Sanchez, 2026-04-04, consulta 2026-11-26. **Fuente interesada**: la agencia vende configuración de GoHighLevel (cobra USD 500 a 2000 por workflow, según el propio texto) y cierra con una oferta de diagnóstico. Las cifras de resultado ("21 veces más probable", "30 a 50 %", "reducir ausencias del 20 al 30 % al 5 al 10 %") no traen fuente: tratarlas como promesas comerciales, no como evidencia.

| Receta del blog | Qué propone | ¿Hoy en fastchat? |
|---|---|---|
| 1. Speed-to-lead (captura de prospectos de anuncios y formularios) | Contacto creado, respuesta inmediata con pregunta, aviso al equipo, seguimiento a 2 min, 10 min, 24 h y 7 días, y salir al responder | Parcial: respuesta inmediata y aviso son posibles (plantilla 1); la cadena con corte al responder se hace con secuencia drip. Falta el dato de anuncio en el evento |
| 2. Recordatorios de cita | Confirmación, recordatorio a 24 h y 2 h, reagendar, agradecimiento | **Ya existe** en `agenda` (recordatorios con confirmar o cancelar sin IA); la plantilla 6 agrega la confirmación y el aviso interno |
| 3. Reseñas con filtro | 1 a 10: 9 o 10 a Google, 7 u 8 a formulario privado, 6 o menos alerta al dueño | Parcial (plantilla 4): falta la rama por calificación |
| 4. Reactivación de fríos | 4 toques en 14 días, vuelta al pipeline si responde | **Ya se puede** (plantilla 2) |
| 5. Upsell post-pago | Recibo, bienvenida, día 7 producto complementario, día 30 oferta | Sin pagos: se hace desde `oportunidad_ganada` (plantilla 8) |
| 6. Llamada perdida a texto | SMS tras llamada perdida | No aplica: no tenemos telefonía. Análogo útil: avisar si un cliente escribió y nadie respondió en N minutos (requiere esperar a respuesta del equipo) |

Buenas prácticas del blog que sí valen: salir de la secuencia al responder, probar con un teléfono real, redactar corto y humano, cuidar la zona horaria (no enviar de madrugada) y medir cada paso. La zona horaria y la ventana horaria son una brecha nuestra (esperas sin ventana).

---

## 8. Lo que GoHighLevel hace mal, con fuente

| Queja | Evidencia | Qué ofrecemos |
|---|---|---|
| Curva de aprendizaje y exceso de opciones | Es la queja más frecuente: 12 de 51 reseñas públicas en un agregador, con citas como "a large learning curve" y "can seem overwhelming with all the different options" ([referralsvc](https://referralsvc.com/review/gohighlevel-09f5baf5), datos de julio de 2026; el propio sitio advierte que la mayoría de las reseñas de GoHighLevel las escriben afiliados y declara que cobra comisión). Valoración "facilidad de uso" 3,7 sobre 5 en Software Advice según ese texto | Acciones en lenguaje común, plantillas con nombre de negocio, un solo paso para activar |
| Costos por uso encima de la suscripción | Oficial: USD 0,01 por ejecución premium, IA y correo y WhatsApp aparte ([Pricing Guide](https://help.gohighlevel.com/support/solutions/articles/155000001156-highlevel-pricing-guide), 2026-10-29). Terceros estiman un uso total de USD 112 a 150 al mes en Starter y USD 370 a 450 con 10 cuentas ([aifunnelinsider](https://aifunnelinsider.com/gohighlevel-review-2026/), con afiliados declarados, verificado en agosto de 2026) | Mostrar el costo de cada automatización en tokens y envíos antes de activarla; ya tenemos control de consumo por token |
| Complejidad para negocios pequeños | Mismas reseñas: "demasiado para generación de leads simple". La propia agencia del blog dice que por debajo de cinco clientes "compras infraestructura que no usarás" (aifunnelinsider) | Producto más angosto: mensajería, anuncios y citas, no 269 endpoints |
| Errores y lentitud | 6 de 51 reseñas (referralsvc) | Sin dato propio; no usar como argumento de venta sin evidencia nuestra |
| Cancelación y facturación | 4 reseñas de una estrella en Trustpilot citadas por referralsvc; el mismo texto aclara que el 4,9 de Trustpilot está inflado por reseñas solicitadas tras soporte | Cancelación clara y sin llamadas de venta |
| Entregabilidad de correo | Citada como queja consistente en G2, Reddit y comunidad de Facebook por aifunnelinsider (no verificado en fuente primaria) | No es nuestro foco |
| API de workflows cerrada | Oficial: 403 salvo subcuentas habilitadas ([Get Step Types](https://marketplace.gohighlevel.com/docs/ghl/workflows/get-workflow-step-types.md)) | API abierta de automatizaciones para agencias que quieran crear flujos desde su propio sistema |
| Comentarios solo de lo publicado desde su planificador | Oficial ([Manage Comments](https://help.gohighlevel.com/support/solutions/articles/155000006433-manage-comments-in-social-planner), 2026-11-10) | Ya leemos todos los comentarios y tenemos reglas comentario a DM |
| Constructor de IA aún con limitaciones (beta) | Oficial, sección "Beta Limitations" | Generar automatizaciones desde descripción, usando el motor de IA que ya tenemos |

Aviso de método: casi todas las reseñas indexadas son de sitios con afiliados o servicios de implementación; los foros (Reddit) no se leyeron de forma directa. Sirven como pista, no como prueba.

---

## 9. Lo no confirmado

1. **Lista oficial de disparadores** de GoHighLevel: la página redirige al inicio de sesión. Los disparadores marcados [B] no están verificados en fuente oficial; la lista de terceros usada es de 2023.
2. **Disparador de comentarios de Facebook o Instagram** y **disparador de formulario de anuncios**: solo aparecen en resúmenes de búsqueda o blogs.
3. **Webhook entrante y saliente** de workflows: existencia confirmada; límites de tamaño, reintentos y autenticación, sin confirmar.
4. **Límites de workflows** (pasos máximos, contactos simultáneos, reingreso): no se encontraron.
5. **Cuáles acciones son premium** (la guía solo dice que hay 1 disparador y 2 acciones "premium soportadas" más las acciones de apps y de IA): sin confirmar la lista.
6. **Acción de publicar en redes desde un workflow**: no aparece en la lista leída.
7. **Reparto de ingresos** del mercado de apps: sin porcentaje oficial en lo leído.
8. **Si un mercado de apps de GoHighLevel acepta una app de WhatsApp no oficial**: sin confirmar.
9. **Reemplazo del endpoint de crear publicación** marcado "scheduled for removal".
10. **Páginas de ayuda antiguas**: la página de Split es de hace unos 600 días; revisar antes de citar detalles.
11. **Nuestro motor**: si `enviar_whatsapp` revisa baja voluntaria y ventana de 24 horas dentro de `get_whatsapp_service` (solo se leyó `motor.py`); si el contexto de `contacto_creado` puede traer `campaign_id`.
12. **Cifras de resultado** del blog (21 veces, 30 a 50 %, 5 a 10 % de ausencias): sin fuente.
13. **Precios de terceros** sobre costo total mensual: estimaciones de blogs con afiliados.

---

## 10. Fuentes (consultadas 2026-11-26)

Oficiales de GoHighLevel:
- Índice de documentación de la API: https://marketplace.gohighlevel.com/docs/llms.txt
- Índice v3 (851 endpoints): https://marketplace.gohighlevel.com/docs/llms/v3/llms.txt
- Social Planner, compacto v3: https://marketplace.gohighlevel.com/docs/llms/v3/social-planner.md
- Crear publicación: https://marketplace.gohighlevel.com/docs/ghl/social-planner/create-post.md
- Estadísticas sociales: https://marketplace.gohighlevel.com/docs/ghl/social-planner/get-statistics.md
- Comentarios: https://marketplace.gohighlevel.com/docs/ghl/social-planner/create-comment.md
- Tipos de paso de workflows: https://marketplace.gohighlevel.com/docs/ghl/workflows/get-workflow-step-types.md
- Acciones y disparadores del mercado: https://marketplace.gohighlevel.com/docs/marketplace-modules/WorkflowActionsAndTriggers.md, .../CustomActions.md, .../CustomTriggers.md, .../ConversationProviders.md
- Distribución, modelo comercial, facturación, revisión, políticas: https://marketplace.gohighlevel.com/docs/oauth/AppDistribution.md, .../AgencyVsSubAccount.md, .../Billing.md, .../AppReviewGuidelines.md, .../Faqs.md, https://marketplace.gohighlevel.com/docs/MarketplacePolicies/PrivateAppInstallLimits.md, .../RefundPolicy.md
- Límites de uso: https://marketplace.gohighlevel.com/docs/other/rate-limits.md
- Guía de webhooks: https://marketplace.gohighlevel.com/docs/webhook/WebhookIntegrationGuide.md
- Centro de ayuda, acciones: https://help.gohighlevel.com/support/solutions/articles/155000002294-what-are-workflow-actions-complete-list- (2026-06-03)
- Espera: https://help.gohighlevel.com/support/solutions/articles/155000002470-workflow-action-wait (2026-11-23)
- Objetivo: https://help.gohighlevel.com/support/solutions/articles/155000003328-workflow-action-goal-event (2026-07-08)
- Constructor con IA: https://help.gohighlevel.com/support/solutions/articles/155000006100-workflow-ai-builder (2026-11-04)
- Recorrido del constructor: https://help.gohighlevel.com/support/solutions/articles/155000001254-workflow-builder-walkthrough (2026-09-07)
- Disparadores de eventos (carpeta): https://help.gohighlevel.com/support/solutions/folders/155000000737
- Social Planner, inicio: https://help.gohighlevel.com/support/solutions/articles/155000005063-getting-started-setup-social-planner (2026-08-18)
- Aprobaciones: https://help.gohighlevel.com/support/solutions/articles/48001229834-post-approval-flow-in-social-planner (2026-11-04)
- Content AI: https://help.gohighlevel.com/support/solutions/articles/48001234788-content-ai-with-social-planner (2026-09-15)
- Comentarios: https://help.gohighlevel.com/support/solutions/articles/155000006433-manage-comments-in-social-planner (2026-11-10)
- Precios: https://help.gohighlevel.com/support/solutions/articles/155000001156-highlevel-pricing-guide (2026-10-29); IA: https://help.gohighlevel.com/support/solutions/articles/155000006652-ai-product-pricing-update

Interesadas o de terceros (usar con reserva):
- Blog de la agencia: https://www.agencylevel5.com/es/blog/gohighlevel-automation-complete-guide-2026 (2026-04-04; vende servicios de GoHighLevel)
- Reseñas agregadas: https://referralsvc.com/review/gohighlevel-09f5baf5 (declara comisión por referidos)
- Reseña con afiliados: https://aifunnelinsider.com/gohighlevel-review-2026/ (afiliados declarados)
- Lista de disparadores de 2023: https://growthable.io/gohighlevel-tutorials/workflows/list-of-workflow-triggers-for-gohighlevel/

Locales (solo lectura): `.ai/docs/estudio_gohighlevel.md`, `.ai/docs/publicacion_redes.md`, `.ai/docs/funcionalidades.md`, `automatizacion/README.md`, `automatizacion/models.py`, `automatizacion/motor.py`.
