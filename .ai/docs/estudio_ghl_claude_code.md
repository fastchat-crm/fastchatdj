# Estudio: el "hack" de Claude Code con GoHighLevel y qué hacer en MensajerIA

Fecha: 2026-11-28. Solo lectura de páginas públicas. No se abrió cuenta ni prueba, no se usó el enlace de afiliado y no se envió ningún dato del dueño.

Este estudio no repite lo que ya existe en `estudio_gohighlevel.md` (mapa de la API), `estudio_ghl_social_automatizacion.md` (workflows y Social Planner) y `estudio_ux_odoo_ghl.md` (UX).

Marcas de fuente: **[oficial]** es una página de HighLevel leída el 2026-11-28. **[oficial, por búsqueda]** es una página oficial que solo vi en el resumen de un buscador, sin releerla. **[tercero]** es un blog, un afiliado o un vendedor con interés comercial.

---

## 1. Resumen de una página para el dueño

**Qué es el "hack".** No es un truco oculto. HighLevel publicó un servidor MCP oficial. MCP es un estándar para que un asistente de IA (Claude, ChatGPT, Cursor) use las funciones de una aplicación. Se conecta con un comando de una línea en Claude Code y con el inicio de sesión de HighLevel. No pide clave API.

**Qué hace de verdad.** Según HighLevel, expone 717 acciones en 38 áreas. Sirve bien para trabajo del día a día: buscar contactos, ver conversaciones, reservar citas, mandar mensajes, crear facturas, programar publicaciones, editar campos personalizados. Desde hace poco puede crear y publicar workflows, pero esa parte está en beta privada y hay que pedir acceso.

**Qué NO hace (o no se pudo confirmar).** No hay acciones para construir páginas de embudos: solo se documentan 7 acciones de embudos y el ejemplo es redirigir visitas. Los agentes de Agent Studio solo se pueden leer (2 acciones). No se confirmó la creación de pipelines con etapas, de snapshots ni de plantillas de correo. Los propios usuarios piden esas funciones en el tablero de ideas de HighLevel (noviembre de 2026). Por eso la frase del afiliado "él construye todo" es exagerada.

**Costo.** La prueba oficial es de 14 días. Los planes son 97, 297 y 497 USD al mes. Lo que sube la cuenta es el uso: SMS, correo, WhatsApp, llamadas e IA se cobran aparte, desde una billetera que se recarga sola con la tarjeta. La IA para construir (Workflow AI, Funnel AI) es gratis con uso justo. Los agentes que atienden clientes (Conversation AI, Voice AI) son de pago: 50 o 97 USD al mes por subcuenta, o por uso.

**Riesgo principal.** Un asistente con permisos de escritura puede borrar, enviar mensajes reales o publicar. HighLevel dice que los cambios no se pueden deshacer. Un mensaje de un cliente con instrucciones ocultas puede engañar al asistente (inyección de instrucciones). Hay que dar solo permisos de lectura al inicio y probar en una subcuenta de prueba.

**Qué hacer en MensajerIA** (detalle en la sección 6):
1. **Constructor con IA dentro del producto (propuesta A).** El cliente describe su negocio y la IA le deja borradores para aprobar. Es lo que más valor da, porque no exige que el cliente sepa usar Claude. Ya tenemos la mitad de las piezas.
2. **Servidor MCP propio (propuesta B).** Para agencias que quieran conectar Claude. Primer corte: lectura más borradores, sin enviar, sin borrar, sin publicar. Necesita antes la fase multiempresa, porque hoy la API usa una sola clave de la plataforma.
3. Orden recomendado: A primero, B después. A sirve de base para B.

---

## 2. Cómo funciona la conexión de Claude con HighLevel y qué construye

### 2.1 El servidor MCP oficial [oficial: marketplace.gohighlevel.com/docs/other/mcp]

- **Dirección para Claude:** `https://services.leadconnectorhq.com/mcp/anthropic/v2`. Hay una dirección distinta para ChatGPT y Codex (`/mcp/openai/v2/`, con barra final), para Cursor (`/mcp/cursor/v2`) y para Muse (`/mcp/muse/v2/`).
- **Claude Code:** `claude mcp add --transport http highlevel https://services.leadconnectorhq.com/mcp/anthropic/v2`. Luego se escribe `/mcp` en Claude Code y se sigue el inicio de sesión. También se puede poner en `.mcp.json`.
- **Autenticación:** inicio de sesión de HighLevel (OAuth). Se elige la subcuenta o varias, y se aprueban los permisos. La página dice: "No API key to create or paste". La página no menciona el Private Integration Token en esta versión.
- **Versión anterior [oficial, por búsqueda: help.gohighlevel.com/…/155000007981]:** existe la dirección `services.leadconnectorhq.com/mcp/`, con Private Integration Token y el ID de la ubicación, y los permisos del token deciden qué herramientas aparecen. Con la página nueva se entiende que la v2 es la recomendada. La dirección vieja sigue funcionando según los resultados de búsqueda; no lo confirmé en la página nueva.
- **Cómo se expone:** no son 717 herramientas sueltas. Son cuatro: `list_locations`, `search_operations`, `describe_operation` y `execute_operation`. El asistente busca la acción, lee qué necesita y la ejecuta. Así no carga cientos de definiciones. `execute_operation` también puede hacer una vista previa sin ejecutar.
- **Agencias:** con la opción de instalación en varias subcuentas, el asistente puede cambiar de subcuenta dentro de un mismo chat. Cada acción corre en una sola subcuenta.

### 2.2 Áreas que expone (cifras de la página oficial)

| Área | Acciones | Qué se puede hacer según la página |
|---|---:|---|
| Calendarios | 59 | Disponibilidad, reservas |
| Social Planner | 51 | Programar publicaciones |
| Ad Manager | 96 | Ver resultados de anuncios y campañas conectadas |
| Proyectos | 45 | Proyectos de trabajo con clientes |
| Cursos | 42 | Contenido, accesos, progreso |
| Facturas y presupuestos | 40 | Crear, enviar, seguir |
| Contactos | 32 | Buscar, editar, etiquetas, tareas |
| Productos | 27 | Precios y ofertas |
| Ajustes de subcuenta | 25 | Ejemplo oficial: "agregar un campo Preferred contact time" |
| Conversaciones | 20 | Mensajes y respuestas |
| Oportunidades y pipelines | 16 | "Mostrar mis oportunidades abiertas de más de 5.000". No se dice si crea pipelines |
| Workflows | 11 | Buscar, leer, crear borrador, actualizar, publicar, borrar, registros y estadísticas |
| Embudos y sitios | 7 | El ejemplo es una redirección entre páginas |
| Marca (Brand Boards) | 12 | Voz de marca y kits de diseño |
| Agent Studio | 2 | Listar agentes publicados y ver su detalle |
| Objetos personalizados, campos y asociaciones | 8 + 8 + 10 | Crear y editar |

Total que declara la página: 717 acciones en 38 áreas. Las acciones disponibles dependen de los permisos aprobados y de las funciones activas en la subcuenta.

### 2.3 Workflows por MCP [oficial: ideas.gohighlevel.com/changelog/workflows-now-in-mcp…]

- Buscar workflows, leerlos completos (disparadores, pasos, ramas), crear uno a partir de una descripción, actualizar, publicar, volver a borrador, borrar con confirmación extra, ver registros por contacto y paso, y contar entradas, terminados y fallos por hora, día o semana.
- **Beta privada.** Solo funciona en subcuentas con la API de Workflows activada. Si no, el error es `WORKFLOW_API_NOT_ENABLED_FOR_LOCATION`. Hay que pedir acceso con un formulario.
- El workflow nuevo queda en borrador. Publicar es otra petición.
- Para cambiar uno publicado, primero pasa a borrador. Mientras tanto, sus disparadores se apagan y los contactos dentro quedan en pausa.
- Borrar es permanente y detiene a todos los que están dentro.
- Los registros cubren hasta 30 días por petición y 60 días hacia atrás. No incluyen las pruebas del constructor.
- La fecha exacta de la entrada del changelog no se ve en el texto que obtuve. La página principal del MCP ya habla de "construir y publicar workflows" como función.

### 2.4 Qué se puede construir y qué no

| Cosa | Estado | Evidencia |
|---|---|---|
| Contactos, notas, tareas, etiquetas aplicadas | Sí | Página MCP oficial |
| Campos personalizados | Sí, por "Ajustes de subcuenta" y objetos personalizados | Página MCP oficial |
| Calendarios y citas | Sí (59 acciones) | Página MCP oficial |
| Workflows (borrador, publicar) | Sí, **beta privada** | Changelog oficial |
| Publicaciones sociales | Sí (programar) | Página MCP oficial |
| Facturas, productos, cupones | Sí | Página MCP oficial |
| Pipelines y etapas (crear) | **No confirmado.** Hay 16 acciones de oportunidades y pipelines, sin detalle | Pedido de abril de 2026 en el tablero de ideas lo pide; no sé si ya se resolvió |
| Embudos y páginas (crear o editar) | **No** según las fuentes | Solo 7 acciones; pedidos de usuarios en nov-2026 (tablero de ideas) |
| Snapshots | **No confirmado** (no aparecen en la tabla) | Pedido de abril de 2026 |
| Plantillas de correo | **No confirmado** (18 acciones de correo, ejemplo: ver resultados) | Pedido de nov-2026 pide gestión de plantillas |
| Agentes de Agent Studio | Solo leer | Página MCP oficial |
| Deshacer cambios | **No** | Página oficial: "Treat changes as final" |

### 2.5 Servidores MCP de terceros [tercero]

Existen varios: GoHighLevel-MCP de mastanley13 (269 herramientas, es el del estudio anterior), hridayshah7/gohighlevel-mcp, REALSolutions605/Go-High-Level-MCP-2026-Complete, Composio, paquetes npm como `@elitedcs/ghl-mcp` y `ghl-master`, y herramientas comerciales como "GHL Command". Algunos dicen que crean y publican workflows por código. Eso no está verificado y viene de quien los vende. No recomiendo darles un token de cliente: ven todos los datos y no tienen respaldo de HighLevel.

### 2.6 Lo que muestran los afiliados [tercero]

Busqué demos y resultados reales de afiliados y no encontré ninguno independiente. Lo que hay son ofertas de servicio en Fiverr ("integro Claude a tu GoHighLevel") y guías de agencias que venden la configuración. Sobre "él construye todo": la evidencia oficial muestra lectura, escritura de datos del día a día y workflows en beta. No muestra embudos ni pipelines. Un usuario que usa la integración (abril de 2026, 96 votos) escribe que puede leer datos pero debe construir a mano pipelines, automatizaciones, embudos y plantillas. Otro (agosto de 2026) dice que el MCP nuevo de Claude "es mejor, pero todavía muy limitado". Mi conclusión: lo que enseñan es cierto para lo operativo y exagerado para "armar todo el negocio".

---

## 3. Lo que HighLevel ya trae de IA para construir sin Claude

Fuente: [oficial] "AI Product Pricing", modificada el 23-nov-2026. Dice que los precios pueden cambiar y que se confirme dentro de la app.

| Herramienta | Qué hace | Cobro |
|---|---|---|
| Ask AI | Asistente dentro de la app que consulta y actúa | Gratis con uso justo para usuarios de agencia. Subcuenta: pago por uso o plan AI Employee |
| AI Studio | Genera apps y páginas con código | Igual que Ask AI. El alojamiento en la nube se cobra aparte (Nano gratis) |
| Creator Studio | Imágenes y creativos | Igual. El plan de 497 USD incluye modelos avanzados |
| Content AI | Textos | Gratis para agencia. Subcuenta: pago por uso, ilimitado con AI Employee |
| Funnel & Website AI | Embudos y sitios con IA | Gratis con uso justo, también en subcuentas |
| Workflow AI Builder | Crea workflows desde una descripción | Gratis con uso justo |
| Email AI, Calendar AI, Layout AI, Base de conocimiento | Apoyos de construcción | Gratis con uso justo |
| Acciones de IA dentro de un workflow (Decision Maker, Intent Detection, Resumir, Traducir) | Pasos de IA en la automatización | 0,01 USD por ejecución |
| Acción "AI Agent" en workflow y modelos externos | Tareas de varios pasos | Por tokens del modelo, más herramientas |
| Conversation AI | Agente que responde clientes | Por tokens, o incluido en AI Employee |
| Voice AI | Agente de voz | Por minutos, o incluido; las llamadas se cobran aparte |
| Reviews AI | Respuestas a reseñas | Incluido en Growth y Unlimited |
| Managed Agents | Agentes administrados (antes "Super Agents" según búsqueda) | Growth: 100 ejecuciones al mes; Unlimited: 1.000 |
| Agent Studio | Lienzo de nodos para agentes con flujo | [oficial, por búsqueda] hoy es para mantener agentes existentes; los nuevos se crean en Managed Agents. Cobro de Agent Studio: las versiones de la ayuda no coinciden (una dice por uso en todos los planes, otra lo pone en un nivel Plus). No se confirmó |

Planes AI Employee por subcuenta [oficial]: Starter 20 USD al mes (solo para el plan de 497), Growth 50 USD, Unlimited 97 USD. Si se agota la cuota, el uso extra queda en pausa hasta activar "Extra Usage".

La tabla de precios por token de Conversation AI incluye modelos de Anthropic (por ejemplo Claude Sonnet 5.5 a 2,20 USD de entrada y 11,00 USD de salida por millón de tokens). Esos valores son los que HighLevel cobra, no los de Anthropic.

---

## 4. Prueba gratuita y costo real

### 4.1 Prueba

- **Oficial:** 14 días gratis en cualquier plan, con acceso completo al nivel elegido [oficial: gohighlevel.com/pricing]. "Billing begins automatically at the end of any free trial unless canceled". Los cargos por telecomunicaciones y servicios de terceros pueden aplicar durante la prueba.
- **Tarjeta:** la página oficial no lo dice. Los blogs se contradicen [tercero]: unos dicen que no hace falta, otros que sí y que no aceptan tarjetas prepago. **No confirmado.** Como el cobro es automático al final, lo prudente es asumir que sí la piden.
- **Afiliados:** varios hablan de 30 o 60 días. No hay confirmación oficial. Un resumen de búsqueda de junio de 2026 dice que no hay prueba oficial de 30 días. Tratar como promoción no verificada.

### 4.2 Planes [oficial: gohighlevel.com/pricing, 2026-11-28]

| Plan | Mensual | Notas |
|---|---:|---|
| Starter | 97 USD | 3 subcuentas, contactos y usuarios ilimitados |
| Unlimited | 297 USD | Subcuentas ilimitadas, marca blanca, API básica, cobro de uso con reventa |
| Founder (la página de ayuda lo llama así; el FAQ de precios lo llama "Pro") | 497 USD | Modo SaaS, reventa con margen, modelos avanzados de Creator Studio |

La página muestra precios anuales que no cuadran entre planes en el texto que obtuve (970, 2.970, 4.970). No los uso.

### 4.3 Cobros por uso [oficial: Pricing Guide, modificada 29-oct-2026]

- **Billetera de agencia:** se carga con la tarjeta. Si baja del mínimo, **se recarga sola** con la tarjeta registrada.
- **SMS y llamadas (LC Phone):** el precio es igual al de Twilio. Se cobran por separado.
- **Correo:** 0,675 USD por cada 1.000 correos. Validar correos: 2,50 USD por 1.000.
- **WhatsApp:** 10 USD al mes por subcuenta, más el uso de Meta por conversación y plantilla según el país.
- **Workflow Pro:** de 0 a 50 USD al mes según las ejecuciones premium. Cada ejecución premium cuesta 0,01 USD en el nivel gratis.
- **Extras:** IP dedicada 59 USD al mes, app de portal de clientes 49 USD por subcuenta, SEO 79 USD por subcuenta, HIPAA 297 USD al mes.

### 4.4 Lo que dicen los usuarios del costo total [tercero]

Los blogs coinciden en que el precio de lista deja fuera el uso. Hablan de facturas de 300 a 1.200 USD al mes frente a 97 anunciados, y de un caso de 297 que llegó a 450. Son anécdotas de sitios con interés comercial y no se pueden generalizar. Para LATAM falta además el costo del registro A2P 10DLC (solo para EE. UU.) y de las plantillas de WhatsApp por país. No se confirmó nada específico de LATAM.

---

## 5. Riesgos y límites de conectar una IA a un CRM por MCP

### 5.1 Lo que HighLevel ofrece [oficial, página MCP]

- Se eligen las subcuentas y los permisos al conectar. Cada acción se revisa de nuevo al ejecutar.
- No se comparte contraseña ni clave: el asistente nunca ve la contraseña.
- Vista previa de cualquier cambio antes de ejecutarlo. No simula el resultado.
- Aprobación por cada acción que cambia datos, **si el asistente la soporta**. En Claude Code, eso depende de los permisos de la herramienta que configure quien la use.
- Workflows nuevos en borrador.
- Desconectar en cualquier momento desde el asistente o revocando la app en HighLevel.

### 5.2 Lo que NO confirmé

- Un registro de auditoría de qué hizo el asistente en la cuenta: la página MCP no lo menciona. No lo afirmo. El tablero de ideas lo pide como mejora ("audit logs show which agent and token made each change").
- Límites de velocidad del MCP: no están en la página.
- Permisos por grupo de acciones más finos que "los que apruebes al conectar": no hay detalle.

### 5.3 Riesgos

| Riesgo | Por qué importa | Control sugerido |
|---|---|---|
| Acciones destructivas | Borrar contactos o workflows no se puede deshacer. Enviar un mensaje inicia la entrega. Comprar un número cobra dinero. La página lo dice | Permisos de solo lectura al inicio. Subcuenta de prueba. Aprobación por acción |
| Datos de clientes | El asistente lee mensajes, teléfonos y facturas y los envía al proveedor del modelo | Contrato y política con el cliente. Mínimo de datos. En LATAM revisar la ley de datos personales de cada país |
| Inyección de instrucciones | Un mensaje de un cliente puede traer texto que el asistente tome como orden (fuentes: Microsoft Security 30-jun-2026, Doppler, Softr, [tercero/oficial de seguridad]). No lo probé en HighLevel | Mínimo privilegio; aprobación humana para escribir; tratar el contenido del cliente como dato, nunca como orden |
| Costos | Cada acción puede gastar la billetera: SMS, correo, números, IA | Tope de billetera, recarga automática apagada, alertas |
| Token o sesión robados | Quien tenga la sesión puede actuar en las subcuentas | Revocar al terminar; una conexión por persona |
| Servidores de terceros | Ven todo y cambian sin aviso | Usar solo el oficial para clientes reales |
| Beta privada | Workflows en beta pueden cambiar | No depender de ello en producción |

---

## 6. Propuestas para MensajerIA

### 6.0 Lo que ya existe (leído en el repositorio)

- Acciones de IA de una sola vez (`agents_ai/ai_actions/`): generar agente, departamento o flujo, herramienta, campaña multicanal, horarios, pipeline con etapas, plantillas Meta, comentarios sociales. Hay un botón "Generar con IA" en el pipeline y un asistente de agentes en 3 pasos.
- Perfil de empresa con IA (`PerfilNegocioIA`): industria, actividad, descripción, público y productos.
- Planificador de contenido, lote 1 (27-nov-2026): piezas a mano con aprobación y publicación automática. Los lotes 2 a 4 (IA que propone el plan, imágenes, historias y video) están por hacer.
- Diseño de equipos de marca (`staging_diseno/propuestas/equipos_de_marca.md`): siete especialistas (Estratega, Redactor, Directora de arte, Community manager, Pauta, Analista, Revisor). Solo diseño y prototipo, sin migraciones.
- Respuestas rápidas con `/atajo`, etiquetas, secuencias, reglas comentario a mensaje directo, topes de IA por marca (`crm/topes_ia.py`).
- API REST v1 con una sola clave de la plataforma (`NODE_SECRET_KEY`): no sirve para dar acceso a un cliente o agencia.
- Fase multiempresa (`fase_empresa.md`): solo diseño.

Lo que **falta** para A: un generador de etiquetas, respuestas rápidas, secuencias y reglas de comentarios; un lugar común para guardar los borradores del paquete; el paso de aprobar y aplicar; y la parte de marca, equipo y plan de publicaciones que depende del Planificador lote 3 y de los equipos de marca.

Los esfuerzos de abajo son **estimaciones mías**, sin haber medido el código por dentro. Sirven para ordenar, no para comprometer fechas.

### 6.1 Propuesta A: Constructor con IA dentro de MensajerIA

**Qué ve el cliente.** Un asistente de pocos pasos: "¿A qué se dedica tu negocio? ¿A quién le vendes? ¿Cómo vendes hoy, de la primera consulta al cierre?". Con eso, la IA arma un **paquete de borradores**. Cada borrador es una tarjeta con "Revisar", "Editar", "Aprobar" o "Descartar". Nada se aplica sin aprobar. Al aprobar, se crea el elemento real.

**Qué incluye el paquete:**
1. Pipeline con etapas (ya existe la generación; se reutiliza `pipeline_wa.py`).
2. Etiquetas.
3. Respuestas rápidas.
4. Reglas de comentarios (ya hay `comentarios_social.py`).
5. Automatizaciones: secuencias con esperas y etiqueta que las dispara.
6. Plantilla de campaña (ya existe `campanas_wa.py` y `plantillas_wa.py`).
7. Marca: voz y equipo de agentes de contenido (depende de equipos de marca).
8. Primer plan de publicaciones (depende del Planificador, lote 3).

**Cómo funcionaría por dentro (resumen):**
- Una sola entrada: la descripción del negocio y el proceso, más el `PerfilNegocioIA` si ya existe.
- La IA devuelve un JSON con esquema fijo. Se valida antes de mostrar. Lo que no valida se descarta con aviso.
- Cada borrador se guarda como registro propio con tipo, contenido y estado (pendiente, aprobado, descartado, aplicado). Aplicar es idempotente y marca lo creado como "creado por el constructor", para poder revertir el paquete entero.
- Todas las llamadas pasan por los topes de IA existentes y registran consumo.
- Respuestas, textos y plantillas siguen las reglas de contenido ya definidas: sin inventar precios ni resultados, etiqueta de contenido con IA donde la red la pida, y plantillas Meta siempre por revisión.

**Lotes sugeridos:**

| Lote | Contenido | Esfuerzo (estimado) |
|---|---|---|
| A1 | Modelo de paquete y borradores, asistente de entrada, pantalla de revisión, aplicar y revertir. Con tres tipos: pipeline, etiquetas, respuestas rápidas | 6 a 8 días |
| A2 | Reglas de comentarios, secuencias, plantilla de campaña. Reúne los generadores que ya existen bajo el mismo paquete | 5 a 7 días |
| A3 | Marca y equipo de agentes de contenido, primer plan de publicaciones. Depende de equipos de marca lote 3 y Planificador lote 3 | 4 a 6 días, más lo de esos lotes |
| A4 | Recetas por nicho (clínica, inmobiliaria, tienda, academia) como punto de partida, pruebas de calidad con juez de IA, métricas de uso | 4 a 5 días |

**Valor para el cliente.** Pasa de cuenta vacía a cuenta lista en una sesión, sin saber de pipelines ni de automatizaciones. Reduce la mayor causa de abandono de un CRM: el primer día. No requiere Claude, cuenta de IA propia ni conocimientos técnicos. Es mejor que el "hack" para el cliente final, porque el hack exige saber pedirle a Claude y revisar lo que hizo.

**Riesgos.**
- Mala calidad de un borrador y cliente que aprueba sin leer. Mitigación: vista previa clara, aviso en lo que envía mensajes, y nada se activa solo (secuencias y campañas quedan en pausa hasta que el cliente las encienda).
- Costo de IA por paquete. Mitigación: una llamada grande en vez de muchas, tope por marca, modelo económico para etiquetas y respuestas.
- Contenido que incumple reglas de las redes. Mitigación: pasada de revisión (el Revisor de tono y cumplimiento del diseño de equipos).
- Duplicar lo que el cliente ya tiene. Mitigación: leer lo existente y proponer solo lo que falta.

**Qué copiar de HighLevel.**
- Borrador primero y publicar aparte (los workflows del MCP nacen en borrador).
- Vista previa antes de aplicar.
- Que construir con IA sea gratis dentro del plan (Workflow AI, Funnel AI): quita la fricción de adopción.
- Plantillas por nicho ("snapshots"), pero como recetas editables, no copias ciegas.

**Qué evitar.**
- Cobros que sorprenden: mostrar el costo estimado de IA antes de generar.
- Acciones que no se pueden deshacer: aquí todo lo del constructor se revierte.
- Etiquetas técnicas (nodos, tokens, MCP) en la pantalla, como ya decidió el estudio de UX.

### 6.2 Propuesta B: servidor MCP propio de MensajerIA

**Para quién.** Agencias y equipos técnicos que ya usan Claude y quieren conectarlo a su cuenta de MensajerIA. No es para el cliente final.

**Primer corte seguro.** Pocas herramientas con nombre claro (no las cuatro genéricas de HighLevel; con 20 herramientas es más fácil de auditar y de limitar por permiso).

| Grupo | Herramientas | Permiso |
|---|---|---|
| Lectura | listar canales, buscar contactos, ver ficha de contacto, listar conversaciones, ver mensajes de una conversación (con tope), listar pipelines y tarjetas, listar etiquetas, listar respuestas rápidas, listar campañas y sus cifras, listar publicaciones del planificador, consumo de IA | `leer` |
| Borradores | crear borrador de publicación (siempre en estado Borrador, nunca aprobada), proponer pipeline, proponer etiquetas, proponer respuestas rápidas, proponer regla de comentarios, proponer secuencia (todas entran al mismo paquete de la propuesta A) | `borradores` |
| Fuera del primer corte | Enviar mensajes, aprobar o publicar, borrar, tocar campañas o plantillas Meta, cambiar usuarios o claves | No existen |

**Autenticación.**
- OAuth con inicio de sesión de MensajerIA, como hace HighLevel (OAuth 2.1 con PKCE, que es lo que usan los clientes MCP remotos). El cliente elige la empresa y aprueba los permisos `leer` y `borradores`. Sin claves que pegar.
- Un token por persona, por empresa y por permiso, con vencimiento corto y renovación. Revocable desde la pantalla de Conexiones.
- No reusar `NODE_SECRET_KEY`: es una clave de plataforma sin dueño. Esta propuesta **depende de la fase multiempresa** (`Empresa` y `Membresia`) para que cada token quede atado a una sola empresa y respete los canales que ese usuario puede ver.
- Verificar con la especificación de MCP vigente antes de construir (autorización, registro de clientes, transporte HTTP). No la revisé en este estudio.

**Controles desde el día uno:**
- Registro de cada llamada: quién, con qué token, qué herramienta, con qué parámetros resumidos y resultado. Visible para el administrador. (HighLevel no lo muestra en su página MCP; aquí sería una ventaja.)
- Límite de velocidad y tope diario por token.
- Datos mínimos: teléfonos y correos enmascarados por defecto; mensajes con tope de cantidad y largo.
- El texto de los clientes se devuelve marcado como "contenido de tercero" y ninguna herramienta ejecuta acciones por ese texto. Aun así, nada que envíe o publique existe en el primer corte, así que el peor resultado es un borrador malo.
- Los borradores no gastan IA de la marca ni toman acciones; Claude gasta los créditos de quien lo opera.
- Interruptor por empresa para apagar el MCP.

**Lotes sugeridos:**

| Lote | Contenido | Esfuerzo (estimado) |
|---|---|---|
| B0 | Fase multiempresa y membresías (ya diseñada; no es parte de este estudio) | Ver `fase_empresa.md` |
| B1 | Servidor de solo lectura, OAuth, tokens por empresa, registro y pantalla de conexiones | 8 a 12 días |
| B2 | Herramientas de borradores sobre el paquete de la propuesta A | 4 a 6 días |
| B3 | Documentación, guía de conexión para Claude Code y Claude.ai, pruebas con una agencia piloto | 3 a 4 días |

**Valor.** Atrae a agencias, que ya miran a HighLevel y a Kommo. Les permite hacer informes, auditorías de cuenta y borradores con su propio Claude, sin que el equipo de MensajerIA programe cada caso. Es un argumento de venta frente a Kommo y Pancake, donde no confirmé un MCP oficial (no lo busqué en este estudio).

**Riesgos.** Seguridad de datos de clientes (por eso el primer corte es solo lectura y borradores). Soporte de un protocolo que cambia rápido: el estudio de video anterior ya anotó que servidores MCP de proveedores se archivaron o cambiaron sin aviso. Costo de soporte. Que la agencia espere que "construya todo": hay que decir con claridad qué hace y qué no.

**Qué copiar de HighLevel.** Inicio de sesión sin claves, elección de empresa al conectar, permisos que se aprueban al conectar, vista previa, borrador primero, desconexión fácil, y pruebas en una cuenta de prueba.

**Qué evitar.** Abrir cientos de acciones de golpe, acciones de borrado e irreversibles, beta privada con formulario (confunde), y no mostrar el registro de lo que hizo el asistente.

### 6.3 Orden recomendado

1. **A1 y A2** ahora. No dependen de la multiempresa y aprovechan generadores que ya existen.
2. **Multiempresa** (ya diseñada).
3. **B1 y B2**, usando el paquete de borradores de A como destino.
4. **A3** cuando el Planificador lote 3 y los equipos de marca estén listos.

---

## 7. Lo no confirmado

- Si la prueba de 14 días pide tarjeta. La página oficial no lo dice. Los blogs se contradicen.
- Las pruebas de 30 o 60 días de los afiliados.
- Si el MCP crea pipelines con etapas, etiquetas nuevas, snapshots o plantillas de correo. La tabla oficial no lo detalla.
- La fecha del cambio "Workflows en MCP" y cuántas cuentas ya tienen acceso.
- Si existe registro de auditoría de acciones del asistente y qué límites de velocidad tiene el MCP.
- El detalle de los permisos por grupo que se aprueban al conectar.
- Si la dirección anterior `/mcp/` con Private Integration Token sigue activa. Lo dicen los resultados de búsqueda, no la página nueva.
- El cobro vigente de Agent Studio y el estado de "Managed Agents" frente a "Agent Studio": las versiones de la ayuda no coinciden. Solo vi esas páginas en resúmenes de buscador.
- Costos reales para LATAM (WhatsApp por país, SMS fuera de EE. UU.). Las tarifas por país están en guías que no leí.
- Que los demos de afiliados sean reales: no encontré ninguno independiente.
- Si Kommo o Pancake tienen MCP oficial. No se buscó.
- Los esfuerzos en días de las propuestas A y B son estimaciones mías.
- No probé nada con una cuenta real, por instrucción.

---

## 8. Fuentes (consultadas el 2026-11-28 salvo que se indique)

**Oficiales de HighLevel (leídas)**
- [oficial] HighLevel MCP Server, guía del marketplace: https://marketplace.gohighlevel.com/docs/other/mcp (sin fecha visible; incluye 717 acciones, cuatro herramientas, direcciones y seguridad)
- [oficial] Changelog "Workflows Now in MCP": https://ideas.gohighlevel.com/changelog/workflows-now-in-mcp-ask-your-ai-assistant-to-build-debug-and-publish-workflows (sin fecha visible)
- [oficial] HighLevel Pricing Guide, modificada el 29-oct-2026: https://help.gohighlevel.com/support/solutions/articles/155000001156-highlevel-pricing-guide
- [oficial] AI Product Pricing, modificada el 23-nov-2026: https://help.gohighlevel.com/support/solutions/articles/155000006652-ai-product-pricing-update
- [oficial] Página de precios y prueba de 14 días: https://www.gohighlevel.com/pricing (sin parámetros de referido)
- [oficial, tablero de ideas de usuarios] "GHL MCP API: Critical Gaps", 14-abr-2026 con comentarios hasta 8-nov-2026: https://highlevel.canny.io/highlevel-mcp/p/ghl-mcp-api-critical-gaps-preventing-full-ai-automation
- [oficial, tablero de ideas] "Headless AI Builder", 8-nov-2026: https://ideas.gohighlevel.com/highlevel-mcp/p/headless-ai-builder-let-claude-codex-chatgpt-build-funnels-and-workflows-via-mcp
- [oficial, tablero de ideas] "Expand GHL MCP…": https://ideas.gohighlevel.com/highlevel-mcp/p/expand-ghl-mcp-so-ai-can-safely-build-audit-optimize-and-manage-more-of-the-plat

**Oficiales vistos solo en resumen de buscador**
- Ayuda "HighLevel MCP Server (Model Context Protocol)": https://help.gohighlevel.com/support/solutions/articles/155000007981-highlevel-mcp-server-connect-ai-agents-to-highlevel-tools
- Ayuda "Agent Studio Overview": https://help.gohighlevel.com/support/solutions/articles/155000007393-agent-studio-overview

**De terceros (marcados como tales en el texto)**
- Guía de RevenueGeeks sobre el MCP (actualizada 1-oct-2026): https://revenuegeeks.com/guides/gohighlevel-mcp
- Repositorios y paquetes: https://github.com/mastanley13/GoHighLevel-MCP, https://github.com/hridayshah7/gohighlevel-mcp, https://glama.ai/mcp/servers/REALSolutions605/Go-High-Level-MCP-2026-Complete, https://socket.dev/npm/package/@elitedcs/ghl-mcp
- Comparación "lectura frente a construir": https://www.skool.com/ghl-command-5986/readwrite-vs-build-ghl-command-and-the-official-highlevel-mcp
- Costos y prueba (blogs de afiliados y reseñas, contradictorios): https://dev.to/robert_denim/gohighlevel-pricing-2026-complete-cost-breakdown-hidden-fees-4cdm, https://saleoid.com/blog/gohighlevel-hidden-costs/, https://dev.to/itsvicmoreno/gohighlevel-free-trial-3dmb
- Seguridad de MCP: https://microsoft.com/en-us/security/blog/2026/06/30/securing-ai-agents-ai-tools-move-from-reading-acting, https://www.doppler.com/guides/mcp-server-security-risks-attack-scenarios/prompt-injection-triggers, https://www.softr.io/blog/mcp-security-risks (no abrí la guía de la NSA que cita Softr)

**Internas**
- `.ai/docs/estudio_gohighlevel.md`, `estudio_ghl_social_automatizacion.md`, `estudio_ux_odoo_ghl.md`, `estudio_video_ia_mcp.md`, `funcionalidades.md`, `planificador_contenido.md`, `fase_empresa.md`
- `/home/fastchat/staging_diseno/propuestas/equipos_de_marca.md`
