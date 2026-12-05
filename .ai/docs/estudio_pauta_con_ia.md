# Estudio: Pauta con IA para MensajerIA (habilidades de anuncios y "simular y aceptar")

Fecha: 2026-11-28. Solo lectura de páginas públicas y del repositorio. No se abrió ninguna cuenta ni se envió ningún dato del dueño. No hay código, migraciones ni cambios en el oficial: es estudio y diseño.

Marcas de fuente: **[oficial]** es una página del propio proveedor leída el 2026-11-28. **[oficial, por búsqueda]** es una página oficial que solo vi en el resumen de un buscador. **[tercero]** es un repositorio o blog de terceros.

---

## 1. Resumen para el dueño

**Qué es el carrusel.** Es un resumen de un conjunto de "skills" (habilidades) de Claude Code para anuncios. El que coincide al detalle es el proyecto público **Claude Ads** (`AgriciDaniel/claude-ads`, licencia MIT, gratis). No pude ver el carrusel; lo comparé con la descripción que mandó el equipo.

**Dato clave que el carrusel no dice.** Esas habilidades no se conectan a las cuentas de anuncios. El usuario les da un archivo exportado (CSV o JSON) o capturas, y ellas lo analizan. No cambian nada por su cuenta. Es decir, son "recetas de análisis" para un asistente, no una integración.

**Lo que nos da ventaja.** Una herramienta genérica ve gasto, clics y chats que Meta reporta. Nosotros sabemos, además, qué anuncio trajo cada conversación (`ToqueCampana`) y cuáles terminaron en venta en el pipeline. Con eso podemos calcular **costo por chat y costo por venta reales**. Eso no lo tiene un Claude con un CSV.

**Lo que le gustó al dueño: simular y aceptar.** Es el principio de `/optimizar --borrador`: la IA propone, muestra qué va a pasar y nada avanza sin una persona. Propongo un componente común, **"Propuesta de cambio"**, que sirva para Pauta, el Planificador, las reglas de Instagram y el Constructor con IA. Está en la sección 5.

**Orden recomendado de habilidades:**

| # | Habilidad | Datos de plataforma | Permiso | Esfuerzo (estimado) |
|---|---|---|---|---|
| 1 | Reportar | Insights de Meta, más nuestras conversaciones y ventas | `ads_read` | Medio |
| 2 | Monitorear | Lo mismo, cada día | `ads_read` | Medio |
| 3 | Crear anuncios | Ninguno de la plataforma | Ninguno | Bajo |
| 4 | Auditar | Estructura de campañas, conjuntos y anuncios | `ads_read` | Medio |
| 5 | Optimizar, solo borradores | Lo anterior | `ads_read` | Medio |
| 6 | Planificar | Historial propio | `ads_read` | Medio |
| 7 | Aplicar cambios | Escribir en la cuenta | `ads_management` con revisión de Meta | Alto, más plazo externo |

Primero lectura y borradores. Escribir en la cuenta de anuncios (dinero real) va al final y con revisión de la app.

**Qué no prometer.** Más ventas o mejor ROAS. Análisis de la competencia. Atribución de anuncios que no abren un chat. Detalle en la sección 6.

---

## 2. Qué es lo que mostró el carrusel

### 2.1 Origen [tercero: github.com/AgriciDaniel/claude-ads, README leído el 2026-11-28]

- **Claude Ads:** habilidad de código abierto (MIT) para Claude Code. Doce plataformas (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat y X). Hecha para agencias y equipos de marketing.
- **Comandos:** `/ads setup`, `/ads audit`, `/ads plan`, `/ads create`, `/ads launch --draft`, `/ads monitor`, `/ads optimize --draft`, `/ads experiment`, `/ads report`, entre otros. Casi todos coinciden con las seis habilidades del carrusel.
- **Cómo trabaja:** se instala como plugin (`/plugin marketplace add agricidaniel/claude-ads`). Con `/ads setup` se responde: modelo de negocio, objetivo, conversión principal, gasto mensual, plataformas y quién aprueba los cambios. El README dice "Never paste API keys or tokens". La evidencia que usa es un archivo exportado, capturas o un resumen pegado con su rango de fechas.
- **Sin datos no inventa:** cada control termina en `pass`, `fail`, `unknown` o `not_applicable`. Si falta el dato, dice "desconocido" y no lo adivina. Los hallazgos llevan evidencia.
- **Solo lectura por defecto:** "It reads your data and reports back. It does not change your accounts on its own." Los cambios quedan como borrador salvo que pasen una compuerta de mutación.
- **Estado del proyecto:** el propio README dice "development candidate". Los perfiles de puntuación de salud están desactivados, así que no entrega un puntaje.
- **Otros proyectos parecidos [tercero, por búsqueda, sin abrir los repositorios]:** `Hainrixz/claude-ads` (Meta, Google y TikTok), `adkit-so/ads-skills` (Meta) y el plugin `adkit`, que según los listados maneja campañas de Meta, Google y TikTok con un servidor MCP. No verifiqué lo que hace cada uno.

### 2.2 Lo que hace cada habilidad (según la descripción del equipo y el README)

| Habilidad | Qué entrega | Datos que necesita |
|---|---|---|
| Planificar | Mezcla de canales, audiencias, reparto de presupuesto, hoja de pruebas, medición, competencia | Objetivo, presupuesto y, si hay, resultados pasados |
| Crear | Ángulos, 10 ganchos para los primeros 2 segundos, variaciones de texto, llamadas a la acción, briefs de imagen y guion toma por toma, y una matriz de pruebas | Marca y oferta |
| Auditar | Estructura, seguimiento (píxeles y conversiones), fugas de presupuesto, vacíos de creativos, página de destino. Cada hallazgo con evidencia | Exportación de la cuenta |
| Monitorear | CPA y ROAS frente a los 7 días previos, ritmo de gasto, problemas de entrega, fatiga de creativos, alertas | Métricas diarias |
| Optimizar, en borrador | Escalar, pausar, renovar creativos, revisar pujas, probar ideas. "Primero los borradores. Nada avanza sin ti." | Lo anterior |
| Reportar | Resultados y el porqué | Métricas del periodo |

---

## 3. Qué tenemos ya (leído en el repositorio)

| Pieza | Estado | Dónde |
|---|---|---|
| Cliente de la Marketing API de Meta, solo lectura | Existe. Lee cuenta, un anuncio y sus padres, campañas e insights por anuncio | `whatsapp/services_ads.py` (no está en `meta/`) |
| Campos de insights que pide hoy | `campaign_id/name`, `adset_id/name`, `ad_id/name`, `spend`, `impressions`, `clicks`, `cpc`, `cpm`, `actions` | `services_ads.py`, método `insights` |
| Versión de Graph que usa | `v21.0` fija en el código | `services_ads.py`, `GRAPH_API_VERSION` |
| Pantalla de conexión de anuncios | Cuenta `act_…` y token propio opcional, "probar" y "extraer campañas" | `_modal_ads_config.html` |
| Origen de campaña por contacto | Fase 1 hecha el 27-nov-2026: `ToqueCampana` guarda anuncio, conjunto, campaña, red y `ctwa_clid` desde el `referral` | `whatsapp/origen_campana.py`, `origen_campana.md` |
| Reportes por campaña, filtros y último toque | Diseñados, no hechos (fase 2) | `origen_campana.md` §6 y §8 |
| Pipeline con valor y moneda por tarjeta, ganado y perdido | Existe. Ganado envía Purchase a Meta (CAPI) | `funcionalidades.md`, Pipeline |
| Eventos de conversión enviados a Meta | Existe (`EventoCAPI`, `meta/capi.py`) | `origen_campana.md` §1 |
| "Campañas con semáforos" | Son las **difusiones de WhatsApp**, no los anuncios de pago. Sirve el patrón del semáforo, no los datos | `campanas_semaforo.md` |
| Equipo de marca: "Especialista en pauta" (Andrés) y "Analista de resultados" (Lucía) | Diseño y lote A. El motor (lote B) está diseñado, sin construir | `equipos_de_marca.md`, `equipos_de_marca_lote_b.md` |
| Topes de IA por marca y registro de consumo | Existe (`crm/topes_ia.py`, `ConsumoTokenIA`) | lote B §5 |
| Planificador de contenido | Lote 1 hecho. Su flujo "borrador, aprobar por pieza" ya es "simular y aceptar" en pequeño | `planificador_contenido.md` |

Observaciones:
- Andrés y Lucía hoy solo están como "usos posteriores" en el diseño. Esta propuesta les da trabajo concreto.
- Falta una tabla local de métricas por día. Hoy cada consulta va a Meta. Para comparar contra "los 7 días previos" hay que guardar el historial.
- Los campos que hoy se piden no alcanzan: faltan `reach`, `frequency` (fatiga), `action_values` (valor de compra) y `cost_per_action_type`. Se pueden agregar, pero cambia el contrato de la consulta.
- **Revisar la versión de la API.** `v21.0` está fija en el código. Un resumen de búsqueda de un aviso de Meta del 29-jul-2026 dice que Graph API v21.0 se retira el 21-ene-2027, y que la Marketing API sigue un calendario de 90 días [oficial, por búsqueda, con posibles contradicciones entre páginas]. Antes de construir hay que subir la versión y probar.

---

## 4. Las habilidades, una por una

La idea común: cada habilidad es una función del **Especialista en pauta (Andrés)** y del **Analista de resultados (Lucía)**, sobre el motor del lote B. Siguen sus reglas: sin herramientas, solo devuelven JSON validado, y todo cambio queda como borrador.

### 4.1 Reportar anuncios (valor alto, esfuerzo medio)

- **Entrega:** informe del periodo por campaña, conjunto y anuncio: gasto, chats iniciados, **costo por chat, costo por conversación calificada y costo por venta**, ventas del pipeline por anuncio y el porqué (texto de Lucía).
- **Datos:** insights de Meta (`ads_read`) más `ToqueCampana` más tarjetas ganadas del pipeline. Une por `ad_id`.
- **Permisos:** `ads_read`. Ya se usa hoy.
- **Tablas nuevas:** sí. Una tabla de métricas por día y anuncio. Es lo que luego usan Monitorear, Auditar y Optimizar.
- **Cuidado:** solo cuenta lo que abre un chat con `referral` (anuncios de clic a mensaje). Anuncios que llevan a una página o a un formulario no se atribuyen hasta la fase 3 del origen. El informe debe decirlo.
- **Moneda:** el gasto viene en la moneda de la cuenta y el pipeline en la de cada tarjeta. Hay que convertir o avisar.

### 4.2 Monitorear anuncios (valor alto, esfuerzo medio)

- **Entrega:** alertas con semáforo: costo por chat o por venta frente a los 7 días previos, ritmo de gasto del día, anuncios sin entrega, fatiga (frecuencia alta y caída de clics), y caídas bruscas. Llega a notificaciones internas.
- **Datos:** la misma tabla diaria. Una tarea programada (como las de `cron_jobs/`).
- **Permisos:** `ads_read`.
- **Cuidado:** muestras pequeñas dan falsas alarmas. Hay que fijar un mínimo de gasto y de chats antes de alertar. Las reglas de alerta son código determinista (como `semaforo_campanas.py`). La IA solo explica; no decide la alerta.

### 4.3 Crear anuncios (valor alto, esfuerzo bajo)

- **Entrega:** ángulos, 10 ganchos, variaciones de texto por red, llamadas a la acción, brief de imagen y guion de video toma por toma, y una **matriz de pruebas** (qué variante contra cuál, qué se mide, cuánto presupuesto mínimo).
- **Datos:** la marca (`PerfilNegocioIA`, guía de voz, "Mi equipo de marca") y, si hay, los anuncios que mejor rinden según Reportar.
- **Permisos:** ninguno de plataforma. Es texto y briefs.
- **Tablas nuevas:** una para la matriz de pruebas y sus variantes. Hereda el estado "borrador, aprobado, usado".
- **Cuidado:** cumplir las reglas de anuncios de cada red. Gabriel (Revisor) revisa promesas, "antes y después" y atributos personales. Los textos que prometen resultados no se aceptan. Etiqueta de contenido con IA donde la red la pida.
- Se puede construir en paralelo con Reportar, porque no depende de permisos.

### 4.4 Auditar anuncios (valor medio, esfuerzo medio)

- **Entrega:** hallazgos con evidencia (cada uno enlaza a las filas o campos que lo prueban): estructura (demasiados conjuntos con poco gasto, solapamiento de audiencias), fugas de presupuesto (gasto sin chats), vacíos de creativos (un solo anuncio por conjunto), seguimiento (¿llegan eventos a Meta?).
- **Datos:** estructura de campañas, conjuntos y anuncios (campos de objetivo, presupuesto, estado, segmentación) y, para seguimiento, nuestros `EventoCAPI` enviados. Esto último lo tenemos y una herramienta genérica no.
- **Permisos:** `ads_read`. No verifiqué si el estado del píxel o los diagnósticos de señal exigen más permisos con la API directa. El servidor MCP de Meta sí lista "Signal Diagnostics" [oficial: developers.facebook.com/blog/post/2026/07/16/meta-ads-mcp-server/].
- **Regla del README que conviene copiar:** cada control termina en pasa, falla, desconocido o no aplica. "Desconocido" es una respuesta válida y no se adivina.
- **Cuidado:** problemas de página de destino no aplican a clic a mensaje. Para otros destinos hay que abrir la página, y eso es otro trabajo.

### 4.5 Optimizar, solo borradores (valor alto, esfuerzo medio, depende del componente común)

- **Entrega:** lista de **propuestas de cambio**, cada una con evidencia, el cambio exacto, el efecto esperado y su nivel de riesgo. Ejemplos: pausar un anuncio con 40 USD de gasto y 0 chats en 7 días; subir 15% el presupuesto de un conjunto con costo por venta bajo; renovar un creativo con fatiga.
- **En esta etapa no se aplica nada.** La persona ve la propuesta y, si acepta, la hace a mano en Meta (con la instrucción paso a paso) o la marca como "hecha". Eso ya da valor sin pedir permisos de escritura.
- Usa el componente de la sección 5.

### 4.6 Planificar anuncios (valor medio, esfuerzo medio)

- **Entrega:** propuesta de reparto entre redes y de presupuesto, audiencias sugeridas, hoja de pruebas y qué medir.
- **Datos:** historial propio (Reportar), objetivo y presupuesto.
- **Permisos:** `ads_read` para el historial.
- **Cuidado:** sin datos propios, la IA solo puede dar consejos genéricos y cifras de referencia inventadas. Regla: no mostrar cifras de referencia (CPA típico, ROAS esperado) que no vengan de nuestros datos o de una fuente citada. El análisis de competencia no lo prometo: no confirmé una fuente de datos de anuncios de la competencia para LATAM.

### 4.7 Aplicar cambios en la cuenta (valor alto, riesgo alto, esfuerzo alto)

- **Qué:** pausar y reactivar anuncios o conjuntos, y ajustar presupuesto dentro de un límite. Más adelante, crear un anuncio nuevo en pausa.
- **Permisos:** `ads_management`. Con la cuenta del propio cliente basta el acceso estándar; para cuentas de clientes de una agencia hace falta **acceso avanzado, verificación del negocio y revisión de la app** (sección 5.2).
- **Nunca:** borrar, ni activar un anuncio nuevo sin que una persona lo apruebe, ni subir el presupuesto por encima del tope que la persona fijó.

---

## 5. Permisos y límites por plataforma

### 5.1 Resumen

| Plataforma | Leer | Escribir | Revisión de la app | Estado de lo que verifiqué |
|---|---|---|---|---|
| Meta (Marketing API) | `ads_read` | `ads_management` | Acceso avanzado, con verificación del negocio, si se manejan cuentas de otros | Leído en fuente oficial |
| Google Ads | Token de desarrollador más OAuth de Google | Igual, con nivel de acceso | Niveles Explorer, Basic y Standard | Leído en fuente oficial |
| TikTok Ads | Por confirmar | Por confirmar | Por confirmar | No confirmado |
| YouTube, LinkedIn, X | No estudiado a fondo en este estudio | | | LinkedIn: ver `origen_campana.md` |

### 5.2 Meta [oficial: developers.facebook.com, autorización de la Marketing API, leída el 2026-11-28]

- `ads_read` permite leer los informes de insights. `ads_management` permite leer y administrar la cuenta.
- **Con la cuenta propia** del que usa la app, el acceso estándar basta. **Para administrar cuentas de otras personas** hace falta acceso avanzado en `ads_read` o `ads_management`. El acceso avanzado se aprueba por permiso mediante App Review, y exige verificación del negocio.
- **Nivel de acceso a la Marketing API** (antes "Ads Management Standard Access"): desde el 4-may-2026 se llama "Marketing API Access Tier" y sus niveles ahora son "Limited" y "Full". Para subir a Full hacen falta 500 llamadas a la Marketing API en los últimos 15 días con menos de 15% de error (antes 1.500). Este nivel controla límites de velocidad y cuántos usuarios del sistema se permiten [oficial: developers.meta.com/blog/updates-to-ads-management-standard-access-feature/].
- **Simulación en la API de Meta.** El campo `execution_options` de las campañas acepta `validate_only`: la llamada valida los campos y no escribe nada [oficial, por búsqueda, referencia de la campaña]. No encontré un ejemplo oficial completo para cada tipo de objeto, así que hay que probarlo por tipo (campaña, conjunto, anuncio). Para pausar o cambiar el presupuesto de un objeto que ya existe, no confirmé que `validate_only` aplique; esa vista previa la armaríamos nosotros comparando el estado actual con el cambio.
- **Servidor MCP de Meta para anuncios** [oficial: developers.facebook.com/blog/post/2026/07/16/meta-ads-mcp-server/, publicado el 16-jul-2026 y actualizado el 22-sep-2026]:
  - Está abierto a cualquier desarrollador con su propia app de Meta. Crea y edita campañas, conjuntos y anuncios, audiencias y catálogos, saca informes, diagnostica señales y gestiona pruebas A/B.
  - Si se manejan datos de otros negocios (una agencia, un socio), hay que enviar la app a revisión y pedir acceso avanzado al permiso `ads_mcp_management`.
  - Autenticación por OAuth (Facebook Login for Business) o con un token propio.
  - **Reglas de agente:** se define qué puede y qué no puede hacer un agente en cada cuenta (por ejemplo, leer informes pero no cambiar presupuestos). Hay un endpoint de la Marketing API para fijarlas en bloque. Meta propone empezar en solo lectura o en "pide aprobación" y ampliar después.
  - Mi lectura: es una referencia útil de diseño (permisos por cuenta, empezar en solo lectura, ampliar con la confianza). Para producción no recomiendo cambiar nuestra integración directa por el MCP de Meta sin una prueba aparte. No lo evalué a fondo.
- **Dos riesgos propios de hoy:**
  1. La pantalla actual dice "Dejalo vacío para reusar el token de WhatsApp (debe tener permiso `ads_read`)". Para escribir no conviene reusar el token de WhatsApp: un token con `ads_management` sería demasiado poder en una sola credencial. Propongo una **conexión de anuncios separada** para escritura, por cuenta y revocable.
  2. La versión `v21.0` fija (sección 3).

### 5.3 Google Ads [oficial: developers.google.com/google-ads/api/docs/access-levels, leída el 2026-11-28]

- Se necesita un token de desarrollador y OAuth del usuario. Los niveles de acceso: **Test** (solo cuentas de prueba, 15.000 operaciones al día), **Explorer** (producción, hasta 2.880 operaciones al día), **Basic** (15.000 al día) y **Standard** (sin límite diario). Basic y Standard exigen declarar el uso permitido; Standard además exige funcionalidad mínima requerida (RMF).
- Según la búsqueda del 2026-11-28, desde el 9-sep-2026 los niveles se asignan al **proyecto de Google Cloud**, no al token. Hay reportes de errores de autorización de producción tras subir de nivel. Verificar antes de planear fechas.
- **Simulación:** `GoogleAdsService.Mutate` admite `validate_only`; la página de mutaciones aclara que `BatchJobService` no lo admite [oficial: developers.google.com/google-ads/api/docs/mutating/overview]. Es la mejor base técnica para "simular".
- No verifiqué el alcance OAuth exacto ni si Google exige verificación de la pantalla de consentimiento para ese alcance. Marcado como pendiente.

### 5.4 TikTok

La búsqueda indica que la Marketing API vive en **TikTok for Business**, separada de TikTok for Developers, y que la revisión de apps tarda de varios días a dos semanas, sin plazo garantizado (la página que lo dice es de TikTok for Developers, no de la parte de anuncios). No encontré los alcances ni el proceso de la Marketing API. Queda como **no confirmado**; no lo incluyo en los primeros lotes.

---

## 6. El principio "simular y aceptar" y el componente común

### 6.1 Qué entiende el dueño y qué proponemos

La IA nunca aplica un cambio sola. Antes de aplicar muestra "esto es lo que va a pasar": qué cambia, en qué cuenta, con qué presupuesto y con qué efecto esperado. Una persona acepta o rechaza cada propuesta. Lo aplicado queda registrado y, cuando se puede, se deshace.

Hoy ese patrón existe en pequeño: el Planificador ya lleva la pieza a "borrador" y exige aprobación pieza por pieza, con huella de lo aprobado (`planificador_contenido.md`). Propongo **generalizarlo** en un componente: **Propuesta de cambio**.

### 6.2 Reglas del componente

1. **Una propuesta, un cambio.** Cada una describe una sola acción sobre un solo objeto. No hay "aprobar todo". Es la misma regla del Planificador.
2. **Siempre con evidencia.** No se muestra una propuesta sin los datos que la sostienen: periodo, cifras y de dónde salen (enlace a la fila o a la pantalla).
3. **Vista previa con antes y después.** Estado actual, estado propuesto, diferencia de dinero, y objeto afectado con su cuenta. Si el cambio gasta dinero, se muestra el **tope máximo** que podría gastar.
4. **Efecto esperado como rango y marcado "estimación".** Nunca como promesa. Si no hay datos suficientes, la propuesta dice "no hay datos suficientes para estimar" y se muestra igual.
5. **Aceptar se ata a lo que se vio.** La aceptación guarda una huella del contenido exacto (como la `huella_aprobada` del Planificador). Si el contenido cambia, la aceptación se anula.
6. **Revalidar al aplicar.** Antes de ejecutar, se lee el estado actual. Si el objeto ya cambió (alguien lo editó en Meta), la propuesta pasa a "desactualizada" y no se aplica.
7. **Vence.** Las propuestas de optimización caducan (propongo 48 horas, ajustable) porque las métricas cambian.
8. **Límites duros definidos por el cliente.** Presupuesto máximo por día, cambio máximo por propuesta en porcentaje y lista de cosas que nunca se tocan. La IA no puede proponer por encima; el sistema tampoco aplica por encima.
9. **Rol.** Aceptar lo hace el dueño o un supervisor. Los asesores no, igual que con los planes de contenido.
10. **Deshacer cuando es posible.** Pausar se deshace reactivando. Un cambio de presupuesto se deshace volviendo al valor anterior, que se guarda. Crear algo se deshace pausándolo, no borrándolo. **Borrar no existe** como acción. Lo que no se puede deshacer se marca "irreversible" y exige una confirmación aparte.
11. **Registro que no se edita.** Quién propuso (qué especialista y qué versión), quién aceptó, cuándo, qué se aplicó, respuesta de la plataforma, y quién deshizo.
12. **Apagado general.** Un interruptor por empresa y por cuenta de anuncios que desactiva la aplicación y deja solo propuestas.
13. **Sin herramientas para la IA.** Es la regla del motor: la IA devuelve JSON. El código, no la IA, aplica.

### 6.3 Estados

`borrador` → `simulada` (con vista previa válida) → `aceptada` → `aplicada`. Salidas: `rechazada`, `vencida`, `desactualizada`, `fallida` (la plataforma rechazó el cambio) y `revertida`. Cada paso queda en el registro.

### 6.4 Cómo se ve para Optimizar

**Lista de propuestas (pantalla Pauta, pestaña "Propuestas"):**
- Una franja con conteos por semáforo: por decidir, aplicadas hoy, vencidas, con error. Usa el mismo `Semaforo` que las campañas y el Planificador.
- Cada tarjeta dice en una frase qué se propone: "Pausar el anuncio Promo diciembre 1". Debajo, la evidencia en una línea: "Gastó 38 USD en 7 días y no trajo ningún chat".
- Insignia de riesgo: "Se puede deshacer" o "No se puede deshacer"; "Gasta más" o "Ahorra".
- Botones: **Ver detalle**, **Aceptar** y **Rechazar**. Aceptar abre siempre la vista previa. No hay aceptar masivo.

**Vista previa (el detalle):**

| Bloque | Contenido |
|---|---|
| Qué cambia | Hoy: activo. Quedará: en pausa |
| Dónde | Cuenta `act_…`, campaña, conjunto, anuncio, con nombres |
| Dinero | Ahorro o gasto adicional estimado por día y tope máximo |
| Efecto esperado | Rango, con la palabra "estimación" y el periodo de los datos |
| Evidencia | Tabla corta con las cifras y enlace a cada fila |
| Cómo se deshace | Qué se hará si se revierte |
| Comprobación | "La plataforma validó este cambio" si se usó `validate_only`, o "no se pudo comprobar de antemano" |
| Acción | **Aceptar y aplicar**, **Rechazar**, o **Lo hice yo a mano** (en la etapa sin permisos de escritura) |

**Historial (pestaña "Registro"):** una fila por propuesta aplicada o rechazada, con quién, cuándo, el antes y el después, y el botón **Deshacer** cuando se puede.

Textos en lenguaje de negocio. Sin términos técnicos (sin "mutación", sin "token").

### 6.5 Modelo de datos (propuesta, sin migración hasta que el dueño autorice)

Una tabla `PropuestaCambio` en `crm` o en `whatsapp`, con `ModeloBase`:

| Campo | Para qué |
|---|---|
| `origen` | pauta, planificador, regla_instagram, constructor |
| `tipo` | pausar, reactivar, ajustar_presupuesto, crear_publicacion, crear_regla… |
| `empresa` / `perfil` | A quién pertenece |
| `objetivo_tipo`, `objetivo_id`, `cuenta` | Qué objeto toca y en qué cuenta |
| `antes` y `despues` (JSON) | Estado actual y propuesto |
| `evidencia` (JSON) | Cifras y referencias |
| `efecto_esperado` (JSON) | Rango y nivel de confianza |
| `riesgo`, `reversible`, `inverso` (JSON) | Cómo se deshace |
| `estado`, `vence_en`, `huella` | Ciclo de vida y control |
| `propuesto_por` (especialista y versión), `aceptado_por`, `aceptado_en`, `aplicado_en`, `resultado` | Registro |

Un servicio único (`propuestas.py`) con funciones puras para pasar de estado, calcular la huella y validar los límites, más un "aplicador" por tipo y plataforma. Cada tipo declara si puede simular, cómo aplica y cómo deshace.

### 6.6 Cómo lo reutilizan los demás

| Módulo | Qué propone | Qué cambia |
|---|---|---|
| Pauta (Optimizar) | Pausar, reactivar, ajustar presupuesto | Se aplica en la plataforma |
| Planificador | Un plan de publicaciones, pieza por pieza | Hoy el flujo "borrador y aprobar" existe; se migra al mismo componente más adelante, sin apuro |
| Reglas de Instagram (comentario a mensaje) | Reglas nuevas o cambios de reglas sugeridos por la IA | Se activan al aceptar |
| Constructor con IA | Cada tarjeta del paquete (pipeline, etiquetas, secuencias) | Crear, con la opción de revertir el paquete |

Orden: construirlo primero para Pauta (que es donde hay dinero) o para el Constructor (que ya está aprobado para después). Recomiendo construirlo una sola vez, con Pauta como primer cliente y el Constructor como segundo.

---

## 7. Riesgos y qué no prometer

| Riesgo | Control |
|---|---|
| **Dinero real.** Un error de escritura gasta presupuesto | Escritura al final; tope por propuesta y por día; aceptar uno por uno; interruptor de apagado; revalidar antes de aplicar |
| **Permisos demasiado amplios** | Conexión de anuncios aparte para escribir, por cuenta y revocable; no reusar el token de WhatsApp |
| **Revisión de apps y plazos externos** | Pedir acceso avanzado de Meta y, si se va a Google, el nivel de acceso, cuanto antes. El plazo no depende de nosotros y no lo pude confirmar |
| **Costos de IA** | Reglas de alerta en código, no en IA; la IA solo explica; topes por marca (`topes_ia`); informes en una sola llamada |
| **Datos de clientes** | A la IA solo van cifras agregadas y textos de anuncios, nunca nombres, teléfonos ni mensajes. Los textos de comentarios de terceros se tratan como datos (defensas del lote B) |
| **Límites de las API** | Guardar métricas por día en una tabla propia y consultar una vez al día; respetar los límites de velocidad del nivel de acceso |
| **Cambios de la API** | Subir `v21.0` antes de construir y revisar cada vez que Meta publique versión |
| **Falsa precisión** | Efecto esperado como rango y "estimación"; si hay pocos datos, decirlo |
| **Atribución incompleta** | Solo anuncios con chat y `referral`; mostrar qué parte del gasto queda sin atribuir |

**Qué NO prometer al cliente:**
- Más ventas, menor costo o mejor ROAS. La IA propone con evidencia; no garantiza resultados.
- "Auditoría completa" cuando faltan datos. Decir qué se pudo y qué no ("desconocido").
- Análisis de la competencia. No hay una fuente confirmada para LATAM.
- Atribución de ventas de anuncios que no abren chat, hasta que existan las fases 3 y 4 del origen de campaña.
- Que los números coincidan con Meta. Meta atribuye con sus propias ventanas; nuestro costo por venta usa nuestras conversaciones y ventas. Hay que explicar la diferencia.
- Funciones en TikTok o Google antes de confirmar permisos y revisión.

---

## 8. Lotes y estimación

Las cifras en días son **estimaciones mías**, sin medir el código por dentro. Sirven para ordenar.

| Lote | Contenido | Migración | Requiere | Esfuerzo |
|---|---|---|---|---|
| P0 | Subir la versión de la API y probar el cliente actual; agregar campos de insights (alcance, frecuencia, valor de compra) | No | Nada | 1 a 2 días |
| P1 | **Reportar** y base de datos de métricas diarias; costo por chat y por venta reales; informe de Lucía | Sí (tabla de métricas) | Origen de campaña fase 1 (hecha) y los reportes por campaña (fase 2) | 8 a 12 días |
| P2 | **Monitorear**: alertas con semáforo y notificaciones | Probablemente una tabla de alertas | P1 | 4 a 6 días |
| P3 | **Crear anuncios**: ángulos, ganchos, textos, briefs y matriz de pruebas | Sí (matriz de pruebas) | Motor del lote B | 5 a 7 días |
| P4 | **Componente "Propuesta de cambio"**: modelo, servicio, pantallas, registro | Sí | Nada de plataforma | 6 a 9 días |
| P5 | **Auditar** con evidencia | No, o pequeña | P1 | 6 a 9 días |
| P6 | **Optimizar en borrador**: propuestas sin aplicar | No | P2, P4 | 4 a 6 días |
| P7 | **Planificar** | No | P1 | 5 a 7 días |
| P8 | **Aplicar en Meta**: pausar, reactivar, ajustar presupuesto con tope; conexión de escritura separada | Sí (conexión) | P4, P6, acceso avanzado de Meta | 8 a 12 días, más el plazo de revisión |
| P9 | Google Ads y TikTok | | Niveles y revisiones | Por confirmar |

Orden sugerido: P0, P1, P2, luego P4 y P3 en paralelo, después P5 y P6. P8 solo cuando la revisión de Meta esté lista y el dueño lo autorice. Las migraciones de P1, P3, P4 y P8 hay que pedirlas por separado al dueño.

---

## 9. Lo no confirmado

- No vi el carrusel original. La identificación con Claude Ads se basa en la coincidencia de comandos y en el README.
- Qué hacen en realidad los otros proyectos parecidos (`Hainrixz/claude-ads`, `adkit`). No abrí sus repositorios.
- Si `execution_options=validate_only` sirve para pausar o cambiar el presupuesto de objetos ya creados en Meta, y para cada tipo de objeto.
- Los permisos exactos para leer el estado del píxel y los diagnósticos de señal por la API directa.
- El alcance OAuth de Google Ads y si requiere verificación de la pantalla de consentimiento.
- El proceso y los alcances de la Marketing API de TikTok for Business y sus plazos.
- Los plazos reales de la revisión de Meta y de Google. No hay fecha publicada que yo pueda citar.
- La fecha exacta en que se retira la versión `v21.0` para nuestra integración. Hay fechas distintas según la página; verificar en el changelog vivo.
- Cualquier fuente de datos de anuncios de la competencia para LATAM.
- X (Twitter), LinkedIn y YouTube como plataformas de pauta con escritura: no los estudié a fondo.
- Costos de IA por informe o por auditoría: no los medí. La única cifra del repositorio es la del Planificador (unos 0,65 USD por 16 piezas con imagen, en `equipos_de_marca.md`) y no sirve para estimar pauta.
- Los esfuerzos en días son estimaciones.

---

## 10. Fuentes (consultadas el 2026-11-28 salvo que se indique)

**Oficiales**
- Meta, autorización de la Marketing API (permisos, acceso estándar y avanzado, nota del 5-may-2026): https://developers.facebook.com/documentation/ads-commerce/marketing-api/get-started/authorization
- Meta, "Ads Management Standard Access is now Marketing API Access Tier" (vigente desde el 4-may-2026): https://developers.meta.com/blog/updates-to-ads-management-standard-access-feature/
- Meta, servidor MCP de anuncios (16-jul-2026, actualizado 22-sep-2026): https://developers.facebook.com/blog/post/2026/07/16/meta-ads-mcp-server/
- Google Ads API, niveles de acceso: https://developers.google.com/google-ads/api/docs/access-levels
- Google Ads API, mutaciones y `validate_only`: https://developers.google.com/google-ads/api/docs/mutating/overview

**Oficiales, vistos solo en resúmenes de buscador**
- Meta, referencia de campañas (`execution_options`, `validate_only`): https://developers.facebook.com/documentation/ads-commerce/marketing-api/reference/ad-account/campaigns
- Meta, anuncio de Graph API v26 y Marketing API v26 (29-jul-2026): https://developers.facebook.com/blog/post/2026/07/29/introducing-graph-api-v26-and-marketing-api-v26/
- Meta, versiones y calendario: https://developers.facebook.com/docs/graph-api/changelog/versions
- Google, Explorer access (oct-2025): https://developers.google.com/ads/blog/posts/2025/10/explorer-access-is-now-available-for
- TikTok for Developers, preguntas frecuentes y revisión de apps: https://developers.tiktok.com/docs/en/getting-started-faq

**De terceros**
- Claude Ads, README: https://raw.githubusercontent.com/AgriciDaniel/claude-ads/main/README.md
- Otros proyectos: https://github.com/Hainrixz/claude-ads, https://github.com/adkit/ads-skills, https://github.com/adkit/adkit-plugin

**Internas**
- `whatsapp/services_ads.py`, `whatsapp/templates/whatsapp/sesiones/_modal_ads_config.html`
- `.ai/docs/origen_campana.md`, `funcionalidades.md`, `planificador_contenido.md`, `campanas_semaforo.md`, `estudio_ghl_claude_code.md`
- `/home/fastchat/staging_diseno/propuestas/equipos_de_marca.md`, `equipos_de_marca_lote_b.md`
