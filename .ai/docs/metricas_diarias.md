# Métricas diarias por red y de pauta (lote P1a)

Base de las pantallas "Resultados por red" y "Resultados de pauta". Diseño completo, fuentes y decisiones del dueño
(2026-12-01): `staging_diseno/propuestas/reportes_y_pauta.md`. Este lote trae solo las tablas y las funciones puras;
el colector llegó en el lote P1b (sección "Colector") y las pantallas en P1d/P1e (sección "Pantallas").

## Tablas (migración `whatsapp/0082_metricas_diarias`, solo `CreateModel`)

| Modelo | Qué guarda | Clave única | Índices | Se guarda |
|---|---|---|---|---|
| `MetricaPublicacionDia` | Foto diaria de una publicación con sus totales **acumulados** (`me_gusta`, `comentarios`, `compartidos`, `guardados`, `vistas`, `alcance`). None = la red no lo da o falta el permiso; las que faltaron por permiso van en `faltan` | `sesion, red, publicacion_id, fecha` | `sesion, fecha` · `red, fecha` | 13 meses |
| `MetricaCuentaDia` | Lo **sumado** un día por una cuenta, `fuente` orgánico o pauta; `gasto` y `moneda` en pauta; `estado` de la colecta (`completo`, `parcial`, `sin_permiso`, `sin_conexion`, `error`), `motivo` de texto fijo, `llamadas` y `origen` (`foto` o `diario`) | `sesion, fuente, fecha` | `fuente, fecha` · `red, fecha` | 37 meses |
| `MetricaAnuncioDia` | Un día de un anuncio de Meta: gasto, impresiones, alcance, clics, frecuencia, `chats_meta`, `valor_compras_meta`, acciones de una lista blanca y la atribución usada. Sin datos de personas | `cuenta_publicitaria, anuncio_id, fecha` | `sesion, fecha` · `campana_id, fecha` · `anuncio_id` | 37 meses |

`red` admite `meta` ("Anuncios de Meta"): lo usan las filas de pauta de `MetricaCuentaDia` (`fuente='pauta'`), que no
son de una red social sino de la cuenta publicitaria. La clave única de `MetricaAnuncioDia` no lleva `sesion` a
propósito: un anuncio de un `act_` es uno solo aunque varias cuentas de WhatsApp tengan ese `act_` configurado; el
colector (P1b) decide qué sesión es la dueña de cada `act_` y guarda con esa.

Las tres heredan `ModeloBase` y se borran con la cuenta (FK `sesion` en cascada). La retención es borrado real (no
`status=False`), autorizado por el dueño el 2026-12-01; el cron que la aplica llega con el colector. El SQL revisado a
mano está en `staging_diseno/lote_metricas_p1a_migracion.sql`.

## Funciones puras (`whatsapp/metricas_diarias.py`)

- `diferencias(fotos, publicada_en)`: lo que sumó cada día una publicación (foto − foto anterior, piso 0). El primer
  día solo se sabe si la publicación salió ese día, comparado en hora local (`TIME_ZONE`; Graph da la hora en UTC);
  si faltan días entre fotos, `hueco=True`.
- `sumar(filas)`: suma por métrica; None si ninguna fila la trae (no se inventan ceros).
- `costo_por(gasto, cantidad)`: a centavos; None sin gasto conocido o con cantidad 0.
- `contar_chats(anuncio_ids)`: chats por anuncio a partir de los `ToqueCampana` de tipo anuncio.
- `atribuir_ventas(toques, ventas)`: cada tarjeta ganada va al último anuncio que tocó al contacto antes de la venta y
  dentro de `VENTANA_VENTA` (28 días); sin anuncio, a `sin_anuncio`. Una tarjeta cuenta una vez. Toques y ventas sin
  contacto se descartan.
- `resumen_por(gastos, chats, ventas, moneda, grupo)`: gasto, chats, ventas, valor (solo en la moneda de la cuenta
  publicitaria; las otras aparte, sin convertir), costo por chat y por venta, `pocos_chats` (< 10) y `pocas_ventas` (< 3),
  por anuncio o por campaña, y `gasto_incompleto` si algún anuncio del grupo trajo chats o ventas sin gasto conocido.
- `limites_de_retencion(hoy)`: hasta qué día se borra (fotos 13 meses, resto 37). YouTube suma reglas propias: ver
  § YouTube, 30 días.

## Pruebas

`whatsapp/test_metricas_diarias.py`: funciones puras, tablas en SQLite en memoria (unicidad, nulos, cascada, índices),
que la migración 0082 solo tenga `CreateModel` y cubra los modelos (autodetector sin cambios pendientes) y
`run_checks()` sin errores.

## Colector (lote P1b, `whatsapp/colector_metricas.py`)

Lo corren `cron_jobs/recolectar_metricas.py` (`--organico`, `--pauta`, `--retencion`, `--cuenta`, `--vista-previa`; líneas de
crontab en `cron_jobs/README.md`) y `scripts/rellenar_metricas.py` (pauta hacia atrás, vista previa por defecto).

| Red | Lector | Qué guarda | Llamadas por cuenta |
|---|---|---|---|
| Instagram | `leer_instagram` | me gusta y comentarios (`instagram_basic`); vistas, alcance, guardados y compartidos con `instagram_manage_insights` (`GET /?ids=...&fields=insights.metric(views,reach,saved,shares)`, tandas de 50). Sin el permiso: `sin_permiso`, esas cuatro en `faltan` | 1 + 1 por cada 50 publicaciones |
| Facebook | `leer_facebook` | reacciones, comentarios y compartidos; vistas y alcance con `read_insights` (`MessengerService.listar_publicaciones`; su `codigo_metricas` 10 o 200 → `sin_permiso`, y un código de límite → `parcial` con freno de Meta; me gusta y comentarios de `me_gusta_crudo` y `comentarios_crudo`: None si falta el summary). Solo las publicaciones del muro | 1 a 5 (se estiman 5) |
| TikTok | `leer_tiktok` | vistas, me gusta, comentarios y compartidos (`video.list`, `ClienteTikTok.videos(crudos=True)`: lo que TikTok no manda queda en None y en `faltan`); sin alcance | hasta 5 páginas de 20 |
| YouTube | `leer_youtube` | vistas, me gusta y comentarios (Data API, `statistics`), con la cuota compartida (`youtube/cuota.py`): para antes de cada llamada si llegó al aviso (80 %); agotada o `quotaExceeded` → `parcial`. La historia por día de YouTube Analytics llega con `yt-analytics.readonly` (P1c) | 2 a 3 |
| LinkedIn | `leer_linkedin` | reacciones y comentarios (`socialMetadata`); un 401 → `sin_conexion` (`listar_publicaciones` devuelve `reconectar` y `motivo`) | 2 (se estiman 3) |
| Pauta de Meta | `leer_pauta` | insights por anuncio y día (`ads_read`, `time_increment=1`), en consultas de hasta 30 días | 1 + páginas |

Reglas:
- Cada lector devuelve {'filas', 'estado', 'motivo', 'llamadas'} y nunca lanza; corre en hilos (hasta 4) sin tocar la base:
  la configuración y el token se preparan antes en el hilo principal, que es el único que escribe.
- Se guarda con `update_or_create` sobre la clave única: dos corridas el mismo día no duplican.
- Solo publicaciones de los últimos 90 días. Lo que la red no da queda en None. El día orgánico de una cuenta es la suma de
  lo que sumó cada publicación desde su foto anterior; el primer día de una publicación vieja no se sabe y no suma.
- Nada baja de calidad en el mismo día: la foto de hoy se combina campo a campo (un valor conocido no pasa a None ni un
  texto a vacío) y el día orgánico se calcula con todas las fotos de hoy; un día `completo` no pasa a `parcial`, `error`,
  `sin_permiso` ni `sin_conexion`.
- Pauta: una fila de anuncio se combina igual (con la consulta completa, unas acciones vacías son la verdad y no se
  reemplazan por las viejas). Con la consulta completa del rango, Meta es la verdad: un anuncio o día del rango que ya no
  vuelve queda en cero (gasto, impresiones, alcance, clics y chats en 0; frecuencia y valor de compras en None; sin
  acciones; la fila se conserva con su nombre) y todos los días se recalculan con la suma de las filas guardadas. Con una
  consulta parcial solo se reescriben los días que trajeron filas; un gasto conocido nunca pasa a None. Un intento que
  falla sin filas deja su marca en el día de hoy, que la pauta todavía no cubre: no pisa un día completo y la regla de la
  dueña lo ve. Sin permiso o sin conexión y sin filas, solo se marca
  el último día (si no estaba completo).
- **Sesión dueña de cada cuenta publicitaria** (`duenas_de_cuentas_publicitarias`, regla "pegajosa" que rota si deja de
  servir). Candidatas: las sesiones activas de WhatsApp API (`proveedor='meta'`) cuyo `ConfigMeta` tiene ese `act_` y
  puede leerlo (`MetaAdsService.configurado`: cuenta y token), por id. La dueña sale del último intento de pauta: entre
  las candidatas, la que tiene la `MetricaCuentaDia` de pauta con `capturado_en` más reciente (cada intento escribe una,
  también el que falla). Si ese intento quedó en `sin_permiso` o `sin_conexion`, pasa a la siguiente por id, dando la
  vuelta: se prueba una por noche hasta dar con una que sirve y ahí queda fija; si todas fallan, sigue rotando una por
  noche. Si nunca hubo intento, gana la de menor id. Sumar sesiones con el mismo `act_` no cambia la dueña (no se cuenta
  cuántas tiene cada usuario). No se prefiere una cuenta "validada": no queda guardado si `probar_conexion` funcionó y
  probar cada candidata costaría una llamada por corrida. Cada `act_` se lee una vez por corrida y sus filas se guardan
  con la dueña de esa noche. Con `--cuenta`, la cuenta publicitaria solo se lee si esa sesión es la dueña.
- **Pendiente para P2:** un `act_` configurado solo en sesiones sin token no es candidato y no deja ninguna fila (ni de
  error): la pantalla de pauta debe avisarlo leyendo `ConfigMeta` (cuenta publicitaria sin token), no las tablas.
- Frenos: un candado por tarea (`Candado`: TTL de 15 minutos renovado cada 5 mientras corre; se suelta con un borrado
  condicional atómico en Lua; si el latido no puede renovarlo marca `perdido` y la tarea corta con `CandadoPerdido` antes
  de la próxima escritura), tope de llamadas (las estimaciones por red cubren el peor caso), hasta 4 hilos y freno de
  Meta: un `threading.Event` de la corrida que cada lector de Meta revisa antes de cada llamada, así una cuenta que ya
  está en otro hilo también para (ver `cron_jobs/README.md`).
- **Candado con Redis caído:** `estado_compartido` cae a la caché local del proceso, así que el candado solo excluye
  dentro de ese proceso. Dos corridas a la vez (otro proceso u otro servidor) podrían leer las mismas cuentas: gastan el
  doble de llamadas, pero no duplican filas (las escrituras son `update_or_create` sobre la clave única). El cron lo
  registra en el log de `estado_compartido` ("Redis no disponible").
- Atribución de `MetricaAnuncioDia.atribucion`: `ads_manager` (desde el 10-jun-2025 Meta devuelve la de Ads Manager).

## Pantallas (lotes P1d y P1e, `whatsapp/view_resultados.py`, datos en `whatsapp/resultados.py`)

| Pantalla | Cliente (perfil Normal) | Administrador |
|---|---|---|
| Resultados por red | Analíticas › Resultados por red, `/publicaciones/resultados/` (en Contenido hasta el 2026-12-05) | Plataforma › Resultados de clientes, `/seguridad/resultados-redes/` |
| Resultados de pauta | Campañas › Resultados de pauta, `/whatsapp/campanas/resultados-pauta/` | Plataforma › Resultados de clientes, `/seguridad/resultados-pauta/` |

- Alcance: `permisos_sesion.sesiones_de_reportes(usuario, request, cliente_id)`. En perfil Normal, solo las cuentas de
  las que el usuario es dueño o supervisor, también para un superusuario (no usa el atajo de `sesiones_vista_completa`).
  En perfil Administrador, las del cliente elegido en el selector (`?cliente=`); sin cliente, ninguna. Los asesores
  (`es_solo_asesor`) reciben 403. Un filtro `cuenta` o `cuenta_publicitaria` ajeno no encuentra nada. Las rutas del
  Administrador están en `perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS`; las del cliente no dan acceso nuevo (`/publicaciones/` y
  `/whatsapp/campanas/` las cubren por prefijo).
- Resultados por red: pestañas Resumen (tarjetas con el cambio frente al periodo anterior y "en N de M redes", gráfico
  diario por red, tabla por red con "Historial desde" = fecha de la primera foto), Publicaciones (última foto de cada
  publicación del periodo), Qué se mide (`resultados.CAPACIDADES`) y, solo Administrador, Estado de la colecta. Avisos de
  las cuentas cuya última colecta quedó `sin_permiso` o `sin_conexion`.
- Resultados de pauta: por cuenta publicitaria (`act_`), con las cifras de `MetricaAnuncioDia`. Todas las lecturas
  (`MetricaAnuncioDia`, `MetricaCuentaDia`, último intento, avisos) se filtran con `sesion__in` del alcance. Solo se ve
  una `act_` cuya dueña (la sesión con la que el colector guarda sus filas: `colector.cuentas_de_pauta`, o la de su fila
  más reciente si ninguna sesión activa la lee) está en el alcance. Si la `act_` está configurada en el alcance pero su
  dueña es de otro cliente (un `act_` copiado), se avisa "se lee desde otra cuenta" sin ninguna cifra. Una `act_`
  configurada solo sin token da el aviso "Conecta tu cuenta publicitaria" (se lee de `ConfigMeta`). Desde 2026-12-02
  guardar la cuenta publicitaria en la conexión de WhatsApp API (`_accion_ads_guardar_config`) exige que
  `probar_conexion` funcione con el token de esa cuenta. "Falta permiso" sale del último intento de la dueña (la
  `MetricaCuentaDia` de pauta con `capturado_en` más reciente de las sesiones con ese `act_`). El estado de cada día
  prefiere la fila `completo`. El rango llega hasta ayer: hoy no entra en gráficos ni promedios, y un día con gasto None
  queda en blanco. Chats: `ToqueCampana` de tipo anuncio de los contactos del alcance; ventas: tarjetas que pasaron a
  ganado (`HistorialEtapaPipeline`) atribuidas con `metricas_diarias.atribuir_ventas` (último anuncio, 28 días). Costo
  por chat y por venta: gasto de los anuncios que trajeron chats ÷ chats o ventas.
- Lo que no se mide o falta por permiso se muestra como texto ("No se mide", "Falta permiso", "Sin datos"), nunca como
  0 (`resultados.celda`). En pauta, 0 chats o 0 ventas se leen "Sin chats" y "Sin ventas". La tarjeta de alcance dice
  "Suma de alcances por red" (una persona puede estar en dos redes).
- CSV (`?action=csv&que=publicaciones|redes|campanas|anuncios`): BOM UTF-8 y `escapar_csv` antepone una comilla a las
  celdas de texto que empiezan con `=`, `+`, `-`, `@`, tabulador o retorno (inyección de fórmulas).
- El cliente ve el gasto de su pauta; ninguna de las dos pantallas muestra claves ni costos de IA. Sin modo oscuro.
- Menú: `scripts/agregar_menu_resultados.py` (vista previa, `--aplicar` con respaldo JSON en /home/fastchat/respaldos/menu
  y transacción, `--revertir RESPALDO`, idempotente; no da las entradas de cliente a los roles de asesores, por nombre). Entradas en `seguridad.etapas.ENTRADAS_RESULTADOS`.
- Pruebas: `whatsapp/test_resultados.py` y `scripts/test_agregar_menu_resultados.py`.
- Desde el lote P2a, "Resultados de pauta" muestra arriba "Tienes N alertas nuevas de act_…" con el botón azul "Ver en
  Pauta con IA" cuando la cuenta publicitaria elegida tiene hallazgos nuevos recientes (`view_pauta_ia.nuevas_de`, `pauta_monitor.desde_recientes`).
- Diseño de las dos pantallas de pauta (2026-12-10, pedido del dueño: "no tienen el diseño como en Plantillas Meta, y
  repites título"): siguen la estructura de Plantillas Meta. El título y la descripción salen solo en la barra superior
  (`titulo` y `descripcion` de la vista: `view_resultados.DESCRIPCION_PAUTA` y `view_pauta_ia.DESCRIPCION`), sin un H2
  que los repita. Debajo: aviso `alert-info` con la explicación (en Resultados de pauta, con el rango de fechas),
  filtros en una `card` con `form-label`, fila de botones (azul "Cuentas publicitarias", gris "Descargar CSV"; en Pauta
  con IA, azul "Leer con IA" con el cupo del día), avisos amarillos, estados vacíos centrados con icono y las secciones
  en una `card` con `nav-tabs card-header-tabs` de la plantilla original (en el celular, desplazables en horizontal).
  Las tablas usan `table-hover` y `thead.table-light`; la tabla de campañas y anuncios ya no repite el nombre de la
  pestaña: muestra cuántas filas hay y "Descargar CSV". En Pauta con IA los hallazgos van uno tras otro con un filete
  de 1 px (sin borde lateral de color) y el nivel en una píldora; evidencia a la izquierda y recomendación a la derecha
  desde 992 px. Estilos comunes en `static/css/whatsapp/pauta.css` (tokens de `static/css/core/tema_kuntur.css`).
  Datos, filtros, acciones, CSV y mensajes de error (permiso `ads_read`/`ads_management`, conexión vencida, `act_`
  ajeno o sin token) no cambian.

## Pauta con IA, lote P2a Monitor (`whatsapp/pauta_monitor.py`, `whatsapp/view_pauta_ia.py`)

Diseño: `staging_diseno/propuestas/pauta_con_ia.md` § 3. Solo lee lo que el colector ya guardó: ninguna llamada nueva a
Meta y ningún método de escritura en `MetaAdsService`.

- Tabla `HallazgoPauta` (migración `whatsapp/0084_hallazgos_pauta`, solo `CreateModel`): sesión dueña, `act_`, tipo
  (`costo_chat_sube`, `gasta_sin_chats`, `cansancio`, `mejor_creativo`, `datos_incompletos`; `propuesta` queda para P2c),
  nivel (alerta, oportunidad, aviso), campaña, conjunto y anuncio, `desde`/`hasta`, `evidencia` (JSON con los números y
  fechas usados), `texto_ia` e `ia_leido_en`, `accion` y `efecto` (vacíos hasta P2c), estado (`nuevo`, `lo_hare`,
  `descartado`; `aplicado` y `anulado` para P2c), quién y cuándo decidió. Índices `(sesion, estado)` y
  `(anuncio_id, tipo)`; único parcial `(cuenta_publicitaria, anuncio_id, tipo, desde)` con `status=True`.
- Reglas puras (`hallazgos_de_cuenta(filas, chats, umbrales, hoy, estado_colecta, abren_chat)`, sin ORM). Semana actual =
  los 7 días cerrados hasta ayer; hoy nunca entra. Chats = `ToqueCampana` de tipo anuncio de las cuentas del mismo dueño.
  - Costo por chat sube: más de 30 % frente a los 7 días anteriores; cada semana con al menos 5 chats y 5 de gasto
    (con menos, pocos datos: no se avisa).
  - Gasta sin chats: en los últimos 3 días gastó más de 2 veces el costo por chat promedio de la cuenta (28 días) con 0
    chats. Solo anuncios que abren chat (alguna vez trajeron un chat propio o Meta dio un número de chats en un día con
    gasto); los demás se listan aparte (`anuncios_sin_chat`) y no alertan.
  - Cansancio: frecuencia de la semana (aproximada: la de cada día ponderada por impresiones) de 3,5 o más y clics por
    cada 100 impresiones más de 20 % abajo; al menos 1.000 impresiones por semana.
  - Mejor creativo: el menor costo por chat de 14 días, con al menos 10 chats y 25 % o más por debajo del promedio.
  - Datos incompletos: la última colecta de pauta de la dueña (desde ayer, `capturado_en` más reciente) no quedó
    `completo`, o no hubo ninguna. Mientras tanto no se calculan las demás reglas. El estado de la colecta se guarda por
    sesión, no por `act_` (`MetricaCuentaDia` es única por sesión, fuente y día): se lee el de la sesión dueña; si una
    sesión llegara a ser dueña de dos `act_`, las dos compartirían ese estado.
  - Las reglas que hacen promedios de la cuenta (gasta sin chats, mejor creativo) no se calculan si el promedio es 0 o
    no existe (por ejemplo, chats con gasto 0).
  - Umbrales en `pauta_monitor.UMBRALES_POR_DEFECTO`; `pauta_umbral_costo_chat_pct` y `pauta_frecuencia_cansancio` se
    leen de `ParametroSistema` si existen (no hay pantalla para editarlos en P2a).
- Recientes = `hasta` desde `desde_recientes(hoy)` (`DIAS_SIN_REPETIR` = 7 días): lo usan el guardado, la lista
  "Nuevas", el aviso de Resultados de pauta y "Leer con IA".
- Guardado (`guardar_hallazgos`): uno igual (misma `act_`, anuncio y tipo) reciente se actualiza en vez de duplicarse; si
  cambió su evidencia se borra `texto_ia`. El estado elegido por la persona no cambia. Con la colecta completa, los
  hallazgos aún nuevos que no volvieron a salir (mismo tipo y anuncio) se retiran (status False); "Lo haré" y
  "Descartada" se quedan. Con datos incompletos no se retira nada.
- Colector: `cron_jobs/recolectar_metricas.py --pauta` llama a `revisar_cuentas` al terminar (con su propio try/except y
  nunca en `--vista-previa`). Cada cuenta deja su resumen en el estado compartido (`pauta_ia:revision:<act>`, 3 días).
- Lectura con IA (`leer_con_ia`), solo cuando la persona pulsa "Leer con IA": Lucía (`rol='analista'`) por
  `crm/equipos_marca_motor.pedir` con la clave de uso general y los topes que ya aplica el motor (tope mensual de la marca,
  clave y respaldo, globales) más `limite_de_pruebas` (10 por hora por marca) y `MAX_LECTURAS_DIA` = 3 lecturas por
  `act_` al día (`pauta_ia:lecturas:<act>:<AAAAMMDD>`). El pedido lleva solo los hallazgos (máximo 20, sin datos de
  personas) recortado a 3.800 caracteres. Se llama con una copia en memoria de Lucía cuya estructura de salida es
  `hallazgos[{id, explicacion, recomendacion}], mejores_piezas[], recomendaciones[] y proxima_prueba` (sin los ejemplos
  de la base, que usan textos sueltos), así el motor valida esas claves; luego `items_por_id` toma solo los objetos con un
  id pedido. Si la IA falla (`ErrorMotor`) o no trae ningún hallazgo por id (por ejemplo, una lista de textos), la lectura
  se devuelve al contador (`incr` -1) y la persona ve "La explicación con IA no está disponible ahora". Cada texto pasa por `numeros_coinciden(texto, evidencia, nombre, fechas)`: si cita un número que no
  está en la evidencia (con su redondeo), se descarta y queda solo el hallazgo. El consumo queda en `ConsumoTokenIA`
  (`origen='contenido'`, `rol_experto='analista'`, la marca) como cualquier pedido del motor. Sin clave, con un tope o con
  la marca sin IA, el cliente ve "La explicación con IA no está disponible ahora".
- Pantalla: cliente en Campañas › Pauta con IA (`/whatsapp/campanas/pauta-ia/`); Administrador en Plataforma › Resultados
  de clientes › Pauta con IA (`/seguridad/pauta-ia/`, en `PANTALLAS_SOLO_ADMINISTRATIVAS`), con selector de cliente.
  Mismo alcance que Resultados de pauta (`view_resultados._alcance`, `resultados.cuentas_publicitarias`, `sesion__in`).
  Pestañas: Alertas y recomendaciones (filtros cuenta publicitaria y estado; tarjetas con evidencia, recomendación de la
  IA y "Esto es lo que pasará si aceptas: nada cambia en Meta"; botones azul "Lo haré" y gris "Descartar"), Cómo funciona
  y, solo Administrador, Estado (última revisión, error, lecturas del día y clave y modelo de la última lectura). Las
  acciones (`action=decidir|leer_ia`) son solo del dueño o un supervisor en perfil Normal; los asesores reciben 403 y el
  Administrador solo mira. Cada acción vuelve a filtrar por el alcance (IDOR). El cliente nunca ve claves, modelos ni
  costos de IA. Plantilla `whatsapp/pauta_ia/pauta_ia.html`, estilos `static/css/whatsapp/pauta_ia.css`.
- Menú: `scripts/agregar_menu_pauta_ia.py` (vista previa por defecto, `--aplicar` con respaldo JSON y transacción,
  `--revertir RESPALDO`; reutiliza `scripts/agregar_menu_resultados.py`). Entradas en `seguridad.etapas.ENTRADAS_PAUTA_IA`.
- Pruebas: `whatsapp/test_pauta_monitor.py` y `scripts/test_agregar_menu_pauta_ia.py`.

**2026-12-02 (errores de token):** en `colector_metricas._fallo_graph` el motivo de `sin_conexion` (código 190) es la frase de `meta/errores_token.py` según el subcódigo, con "(código 190/464)", en lugar de `MOTIVO_VENCIDA`. El colector no cambia el estado de la cuenta. Ver `.ai/docs/instagram_comentarios.md` § Errores de token de Meta.

**2026-12-06 (historial de publicaciones):** `guardar_organico` también guarda las publicaciones leídas en
`PublicacionImportada` (`historial_publicaciones.guardar_desde_colector`; `_fila` lleva además `texto` y
`miniatura_completa`, que no van a `MetricaPublicacionDia`). Nueva tarea `--importadas` (refresco semanal de lo importado
con más de 90 días). La retención no toca `PublicacionImportada` ni `SerieCuentaDia`. Ver `.ai/docs/historial_publicaciones.md`.

## YouTube, 30 días (2026-12-07, lote `cumplimiento_redes`)

Developer Policies de YouTube (III.E.4, leídas el 2026-12-07): lo que no es estadística (título, descripción,
miniatura, nombre del canal) se refresca o se borra a los 30 días; las estadísticas leídas con el token del dueño se
conservan mientras el canal siga autorizado, comprobándolo al menos cada 30 días (III.E.4.b). Por eso las cifras de YouTube (`MetricaPublicacionDia`, `MetricaCuentaDia`) siguen
la retención general (13 y 37 meses) mientras el canal esté autorizado. `colector_metricas.retencion` suma lo de
`youtube.retencion.borrar_vencidos`, canal por canal y con los conteos de cada canal en la auditoría, con las claves
`YouTube publicaciones`, `YouTube textos_de_fotos` (fotos de más de 30 días de un video que ya no se refresca: se vacían
`texto_corto` y `miniatura`, las cifras quedan), `YouTube cifras_antiguas`, `YouTube cuentas_de_baja` /
`YouTube sin_autorizacion` (canales borrados enteros: dados de baja, sin tokens, o conectados sin una comprobación
correcta en 30 días contados desde lo más reciente entre `ConfigOAuthRed.ultima_sincronizacion`, el alta y
`datos.retencion_desde`, y cuya comprobación de esa misma noche falló; en la vista previa, los que se borrarían si esa
comprobación falla), `YouTube aplazados` (la cuota no dejó comprobarlos) y `YouTube primera_vez`: la primera noche que
la retención ve un canal conectado solo lo marca y no borra nada de él. Además de un LogEntry de borrado por canal deja
otro con los totales de la noche. Una lectura completa de
`leer_youtube` actualiza la fecha de comprobación (`guardar_organico`) y `leer_youtube` guarda título y descripción para
que el historial quede refrescado.

`youtube.retencion.BORRAR_CIFRAS_ANTIGUAS` (apagada) es la lectura estricta, para que el dueño la encienda si lo decide:
borra también las fotos, días y series de YouTube de más de 30 días (`cifras_antiguas`) y solo entonces Resultados avisa
«YouTube solo permite conservar 30 días de datos: las cifras diarias de YouTube solo cubren los últimos 30 días.» con
periodos de 30 o 90 días. Apagada, no hay aviso: no se pierde ninguna cifra.

Métricas propias calculadas también con cifras de YouTube (III.E.4.h pide no crear métricas derivadas; decisión del
dueño, no se cambiaron): lo que sumó cada día a partir de los totales (`metricas_diarias.diferencias`, línea 56, y
`colector_metricas.guardar_organico`, líneas 604-605); el cambio porcentual frente al periodo anterior y la «Suma de
alcances por red» (`resultados.resumen_red`, líneas 195 y 199); «Destacando» por crecimiento de interacciones en 3 días
(`publicaciones_unificadas.anotar_metricas` y `marcar_destacando`, líneas 640-687); y la pieza «mejor» por interacciones
del panel (`seguridad/panel_social.py`, líneas 438-455).

## Instagram: código 100 en el pedido conjunto de métricas (2026-12-10)

Meta rechazaba con código 100 el pedido `insights.metric(views,reach,saved,shares)` de la tanda (una métrica no vale
para algún tipo de publicación) y la foto quedaba sin vistas ni alcance todos los días. Ahora, ante el código 100,
`_insights_ig_por_metrica` pide cada métrica por separado (4 pedidos por tanda de 50), guarda lo que llegue y anota en
`faltan` solo las que Meta volvió a rechazar (estado `parcial`).

## Panel: lo publicado hoy en el mosaico

`seguridad/panel_social.mosaico` suma con `_sin_foto_todavia` (una consulta, sin llamar a las redes) los destinos del
Planificador publicados en los últimos 30 días que todavía no tienen foto: van primero, con su imagen propia y la
etiqueta «Cifras mañana». Cuando llega la foto, salen con sus números y sin duplicarse.
