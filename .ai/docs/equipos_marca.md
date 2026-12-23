# Equipos de marca (lote A: bases y "Mi marca y mis agentes de contenido"; lote B1: el motor)

Bases de especialistas de IA para generar contenido. El administrador de la plataforma arma y publica **bases**; cada
marca usa una y la ajusta con su guía de voz y unos pocos ajustes por especialista. Diseño: `propuestas/equipos_de_marca.md`.
Este lote no llama a ningún modelo: el motor (lote B) usa estas tablas más adelante. Modelo de perfiles del dueño
(`propuestas/modelo_perfiles.md`, gana ante cualquier choque): el cliente no ve claves, modelos, proveedores, costos ni consumo de IA;
la biblioteca de bases, "Modelo y clave" por especialista, el historial y el consumo por marca son del administrador. Decisiones del dueño (2026-11-27):

- Quien cambia los especialistas de una marca es su **dueño o un supervisor de sus cuentas**; los asesores usan y prueban.
  Es la misma regla de quien aprueba en el Planificador (`whatsapp.planificador.ids_vista_completa`).
- Los cambios de la base llegan **en vivo** a las marcas y respetan lo que cada una personalizó.
- Los especialistas propios de una marca son la segunda etapa; no están en este lote.

## 1. Archivos

| Archivo | Para qué |
|---|---|
| `crm/models.py` | `EquipoMarca`, `ExpertoMarca`, `MarcaEquipo`, `AjusteExpertoMarca`, `RevisionEquipoMarca` |
| `crm/migrations/0072_equipos_marca.py` | Las cinco tablas (cinco `CreateModel` y sus restricciones; nada más). SQL: `staging_diseno/lote_equipos_marca_a_migracion.sql` |
| `crm/equipos_marca.py` | Reglas: quién es la marca de un usuario y quién ajusta, herencia en vivo, historial, importar y exportar, guardado validado |
| `crm/equipos_marca_base.py` | Texto de la base inicial (siete especialistas) |
| `crm/view_equipos_marca.py` | Biblioteca del administrador: `/crm/equipos-marca/` y `/crm/equipos-marca/equipo/?equipo=<id>` |
| `crm/view_mi_equipo_marca.py` | Dirección anterior `/crm/mi-equipo-de-marca/`: desde 2026-12-09 solo redirige a Mi marca (`/crm/perfil_empresa/`), pestañas «Cómo escribe la IA» (`#mm-ia`) y «Especialistas» (`#mm-especialistas`) |
| `crm/funciones_marca_ia.py` | Datos, guardado y «Probar» de esas dos pestañas de Mi marca, con los guardados de `equipos_marca.py` |
| `templates/crm/equipos_marca/`, `static/css/crm/equipos_marca.css`, `static/js/crm/equipos_marca.js` | Pantallas |
| `scripts/sembrar_equipo_marca.py`, `scripts/agregar_menu_equipos_marca.py` | Base inicial y menú (ver § 6 y § 7) |
| `crm/migrations/0073_consumo_ia_marca.py` | Lote B1: dos columnas en `crm_consumotokenia` (`rol_experto`, `perfil`) y los orígenes `contenido` y `contenido_imagen`. SQL: `staging_diseno/lote_equipos_marca_b_migracion.sql` |
| `crm/equipos_marca_motor.py` | Lote B1: `pedir(especialista, base, marca, pedido, perfil)` devuelve un JSON validado; armado del mensaje, defensas, topes, consumo |
| `crm/equipos_marca_claves.py` | Lote B1: `clave_para(experto, perfil, funcion)`, la única función que decide la clave |
| `crm/test_equipos_marca.py`, `crm/test_equipos_marca_motor.py` | Pruebas (el modelo siempre simulado) |

## 2. Modelos

Todos heredan de `ModeloBase` (borrado lógico con `status`). Las restricciones de unicidad ignoran las filas con `status=False`.

- `EquipoMarca`: nombre, descripción, icono, `estado` (borrador o publicada), `predeterminada` (una sola), `version`,
  `instrucciones` (identidad y reglas de la base, hasta 4.000 caracteres; se suman al mensaje de cada especialista).
- `ExpertoMarca` (`equipo.expertos`): `rol` (único por equipo), orden, activo, nombre (40), cargo (80), icono,
  `resumen_salida`, personalidad, propósito, límites, `estructura_salida` (hasta 2.000 cada uno), `nivel_detalle`
  (breve, normal, detallado), `estilo` (preciso 0,1, equilibrado, creativo 0,7), `ejemplos` (hasta 5 pares),
  `tipo_modelo` (texto o imagen), `modelo`, `apikey` y `apikey_refina` (FK a `ApiKeyIA`, `SET_NULL`), `prompt_completo`
  (reservado para el motor; no se edita en esta pantalla).
- `MarcaEquipo`: la marca (`PerfilNegocioIA`) y su base (`PROTECT`), `version_vista`, la voz (tono, palabras que se usan y
  que se evitan, hashtags, cierre, emojis, idioma) y `preferencias` (JSON con tres secciones: `publicaciones` con
  estructura, llamada a la acción y largo y hashtags por red; `video` con gancho, desarrollo, cierre, duración y estilo;
  `imagenes` con estilo, qué mostrar y qué no). Una fila activa por marca; se crea la primera vez que la marca guarda.
  La descripción y el público no se duplican: se leen y se guardan en `PerfilNegocioIA` (los de Perfil de empresa). Los
  colores y el logotipo tampoco: se cambian en Perfil de empresa.
- `AjusteExpertoMarca`: lo que la marca cambia de un rol: activo, `nivel_detalle` (vacío = el de la base),
  `instrucciones_extra` (hasta 500) y `extras` (JSON: personalidad y límites que suma, hasta 500 cada uno, y hasta 2
  ejemplos). Los límites de la marca se suman a los de la base, nunca los quitan. El cliente no elige clave ni modelo. Si
  un ajuste queda igual a la base, no deja fila.
- `RevisionEquipoMarca`: foto del equipo **antes** de cada cambio (últimas 15).

## 3. Herencia en vivo

`equipos_marca.especialistas_de(base, marca_equipo)` calcula el especialista efectivo al leer: lo de la base sale tal cual y
encima va el ajuste de la marca. No se copia nada, así un cambio de la base llega a todas las marcas sin pisar sus ajustes.
Una marca sin fila propia usa la base predeterminada publicada. "Publicar versión" sube `version`; las marcas con
`version_vista` menor ven "La base se actualizó a la versión N" y lo cierran con "Entendido" (no cambia nada: los cambios ya
estaban vivos). Mientras la base esté publicada, cada cambio guardado también sube la versión.

## 4. Quién puede qué

- **Biblioteca** (`/crm/equipos-marca/`): solo superusuario o miembro del grupo Administrador. Está en
  `PANTALLAS_SOLO_ADMINISTRATIVAS` (Plataforma › IA de la plataforma) y la vista lo vuelve a exigir (403).
- **Vista del cliente** (pestañas Marca, Publicaciones, Video, Imágenes y Especialistas; sin consumo, modelo ni clave): la marca es siempre la del usuario (`marca_del_usuario`): la suya, o la del dueño de las cuentas donde
  trabaja. No se recibe ningún id de marca ni de ajuste, así no hay forma de pedir la de otro (sin IDOR). Un POST de un
  asesor responde 403.
- El texto de instrucciones se escapa siempre al mostrarse (nada va con `|safe`). En la consola del administrador las claves
  de IA se muestran con su alias y los últimos 4 caracteres, nunca completas; el cliente no las ve.

### Colores y logotipo (pestaña Marca)

Una sola fuente de verdad, nada duplicado: el color principal y el secundario son los del tema de la organización
(`PerfilNegocioIA.tema` del dueño, el mismo de Perfil de empresa › Colores, `crm/tema_resolucion.py`); guardar los mismos que hereda
de la plataforma equivale a restablecer. El logotipo es el `Empresa.logo` del dueño (el de la bienvenida: PNG o JPG, hasta 2 MB,
con la misma validación). Solo se suman hasta 3 colores de apoyo, en `MarcaEquipo.preferencias['colores']`, todos `#RRGGBB`
validados en el servidor (`crm/equipos_marca_identidad.py`). Los guarda solo el dueño de la organización (o un superusuario), la misma regla de Perfil de empresa; un supervisor y un asesor los ven. Si el principal
con texto blanco no llega a 4,5:1 se avisa, pero se guarda. Cambiar los colores cambia también el panel de toda la organización.
La pestaña Imágenes muestra los mismos colores en solo lectura.

## 5. Historial, importar y exportar

- Cada cambio de la base guarda antes una foto en `RevisionEquipoMarca` con una nota ("Antes de ajustar a Mateo"). "Volver a
  antes" restaura esa foto (especialistas, identidad y claves por id) y guarda primero la de ahora, así también se deshace.
- Exportar baja un JSON (`formato: fastchat-equipo-marca`, `version_formato: 1`) con la base y sus especialistas, **sin claves
  de IA ni marcas**. Importar crea siempre una base nueva en borrador. Valida antes de crear nada: hasta 300 KB, UTF-8, formato y
  versión, de 1 a 20 especialistas, roles `[a-z0-9_]` únicos, largos, opciones, icono de Font Awesome, hasta 5 ejemplos por
  especialista y modelo con caracteres seguros; ignora cualquier campo que no conoce.

## 6. Base inicial

`python scripts/sembrar_equipo_marca.py` muestra la vista previa; `--aplicar` crea «Base de marca y contenido» (publicada,
versión 1, predeterminada si no hay otra) con los siete especialistas de `crm/equipos_marca_base.py`, sin claves de IA, y deja
un respaldo JSON en `/home/fastchat/respaldos/equipos_marca`; `--revertir RESPALDO` la desactiva y se niega si una marca la
usa. Si la base ya existe no toca nada. No va en la migración.

## 7. Menú

`etapas.ENTRADA_EQUIPO_MARCA` ("Mi marca y mis agentes", Asistente IA, orden 6) y `etapas.ENTRADA_EQUIPOS_ADMIN` (biblioteca del
administrador, en IA · Configuración (antes Configurar IA; con Fichas técnicas por red, `/crm/equipos-marca/fichas/`,
desde el 2026-12-05): su URL `/crm/equipos-marca/` ya está en
`PANTALLAS_SOLO_ADMINISTRATIVAS` y en el grupo del menú).
Ninguna ruta cuelga de un permiso existente: `python scripts/agregar_menu_equipos_marca.py` (vista previa, `--aplicar` con
respaldo en `/home/fastchat/respaldos/menu`, `--revertir RESPALDO`) crea los `Modulo`, los pone en la sección de
`/crm/entrenamiento/` y de `/crm/centro-ia/` y los da a los roles que ya tienen esas rutas. `seed_modulos` los crea en instalaciones
nuevas. Despliega el código y la migración antes de `--aplicar`.

## 8. Qué queda pendiente

- Lote B2: unión con el Planificador (Estratega → Redactor → Directora de arte → Revisor como borradores, en una tarea de fondo) y
  generación de imágenes cuando haya una clave de imágenes. El consumo por especialista ya se registra (`rol_experto`).
- Especialistas propios de una marca (segunda etapa).

## 9. Motor (lote B1)

`equipos_marca_motor.pedir(especialista, base, marca, pedido, perfil=None)` es la función que reutilizarán el Planificador (B2) y
el futuro Constructor con IA: recibe un especialista (un elemento de `especialistas_de`), los `DatosMarca` y un pedido, y devuelve un
`Resultado` con el JSON ya validado o lanza `ErrorMotor` con un aviso en español.

- **Mensaje** (`armar_mensaje`): el sistema lo escribe la plataforma (identidad de la base, personalidad, propósito, formato, ejemplos de
  la base). Lo que escribe el cliente (descripción, público, voz, preferencias, ajustes del especialista, pedido) va en un bloque de datos
  con delimitador aleatorio por llamada, sin caracteres de control ni nada que parezca un delimitador y con largo máximo. Los límites (los
  de la base más los de la marca, que solo suman) van al final. Los especialistas no tienen herramientas. El sistema lleva además el
  catálogo de formatos por red (`crm/formatos_redes.py`: largo máximo del texto y proporciones de imagen y video de Facebook, Instagram,
  LinkedIn, X, TikTok y YouTube) como referencia; si la estructura del especialista pide menos, manda la estructura.
- **Salida:** JSON; las claves de primer nivel de `estructura_salida` ("JSON con: a, b[], c") son obligatorias y las que llevan `[]` deben ser
  listas. Un reintento con el motivo como pista; si falla otra vez, aviso. Si la salida copia un fragmento largo de la identidad, el
  propósito o los límites, se descarta.
- **Clave** (`equipos_marca_claves.clave_para`): la del especialista (la elige el administrador), si no la global activa; las claves de la
  marca no se usan. Pasa al respaldo si llegó a su tope. El modelo del especialista solo vale si es de la familia de la clave; si no, el de
  la clave o el del proveedor. Nunca una clave ni un modelo de imágenes o de video (`capacidades.no_responde_chat`), tampoco como
  respaldo ni como modelo propio del especialista. Hoy solo hay una clave global de Huawei.
- **Topes y consumo:** antes de cada llamada, `evaluar_topes(perfil_id=...)`. Cada llamada registra `ConsumoTokenIA` con `origen='contenido'`,
  `perfil` y `rol_experto`; `topes_ia.consumo_de_tope` y `consumo_de_perfil` suman también `perfil`, así una marca que usa una clave de la
  plataforma cuenta contra su tope.
- **Probar:** el administrador (botón en cada especialista, con una marca de ejemplo: muestra modelo, clave y tokens y no cuenta contra
  ninguna marca) y el cliente (dueño o supervisor; solo el texto; máximo 10 por hora por marca; cuenta contra su tope). Los asesores no.
  Antes de llamar, una ventana "Esto es lo que pasará" espera la aceptación; al cliente le recuerda "Cada prueba usa la IA de tu plan"
  (sin costos ni modelos). El pedido admite hasta `MAX_PEDIDO` (4000) caracteres: el `maxlength` del campo sale de esa constante y el
  servidor avisa si se pasa (`exigir_largo_pedido`), en vez de cortarlo en silencio.
- **Avisos de error** (`_texto_sin_clave`, `_texto_del_corte`, `_texto_del_fallo`): reales según lo que pasó. A la marca: sin tope mensual,
  "Pide a tu administrador activar la IA para tu cuenta"; su tope o el de la plataforma, el límite de uso; la clave general sin saldo, en
  pausa de ritmo, en su tope o sin clave activa, cada uno su aviso; y los errores del proveedor según la clase de `crm/errores_ia.py`
  (credencial, cupo, ritmo con la espera, contenido, configuración del modelo o permiso, pasajero, no reconocido). Al administrador, la
  clave que falló y el texto de Configurar IA (`topes_ia.texto_de_error`).
- **Solo texto:** no hay clave de imágenes. La Directora de arte entrega el prompt de imagen como texto.

## 10. Pruebas

`DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_equipos_marca`

## Fichas técnicas por red (2026-12-05)

Pantalla `/crm/equipos-marca/fichas/` (`crm/view_fichas_tecnicas.py`, plantilla `crm/equipos_marca/fichas.html`,
mismo permiso que la biblioteca y solo administrador de la plataforma): lista y edita las fichas técnicas por red y
tipo de pieza (`whatsapp.FichaTecnica`, ver `planificador_contenido.md`). Son la base del equipo orquestado
(`staging_diseno/propuestas/orquestador_contenido.md`): en el lote 2 cada especialista recibirá
`fichas_tecnicas.texto_para_ia(red, tipo)`.

## Mi marca (pantalla simple, 2026-12-09)

Pedido del dueño: «Mi marca» como PostIA del CM (estudio en `.ai/docs/estudio_posteos_ia_cm.md`). `/crm/perfil_empresa/`
(`crm/view_perfilempresa.py`, `crm/templates/crm/perfil/view.html`, `crm/funciones_marca.py`, `static/css/crm/mi_marca.css`,
`static/js/crm/mi_marca.js`) edita las MISMAS fuentes que lee la IA de contenido (`equipos_marca_motor.datos_de_marca`),
sin tablas nuevas:

- **Tu marca · Solo una vez** (`action=guardar_tu_marca`): logo (se le quita el fondo liso y se recorta,
  `funciones_marca.preparar_logo`; queda en `Empresa.logo` del dueño), nombre y «¿A qué se dedica?» (`PerfilNegocioIA`) y
  colores principal/secundario (tema) + acento (primer color de apoyo). Logo y colores con
  `equipos_marca_identidad.guardar_colores(..., logo=)`: solo el dueño o un superusuario. Al elegir el logo,
  `action=detectar_colores` devuelve los colores sin guardar nada.
- **Material de la empresa** (modo profesional, plegado): Productos y servicios (tarjetas; foto cuando exista el campo),
  Logos y manual, Tipografía (cuando exista el campo), Tono y contacto (`action=guardar_voz`: industria, actividad,
  ciudad, sitio web y público en `PerfilNegocioIA`; tono, idioma, palabras, emojis, hashtags y cierre en `MarcaEquipo`
  con `eq.guardar_marca` y `eq.guardar_preferencias`, reenviando lo que la pantalla no muestra para no borrarlo; enlace
  «Ajustes avanzados de la voz»). La pestaña «Colores de la app» se quitó el 2026-12-10: la interfaz usa una sola
  paleta y los colores de la marca solo pintan publicaciones (`.ai/docs/tema_organizacion.md` §0).
- La marca es la de `eq.marca_del_usuario`: un supervisor o asesor ve la del dueño. Escribir exige `eq.puede_ajustar`
  (dueño, supervisor o superusuario); logo y colores, `identidad.puede_colores` (dueño o superusuario).
- Campos que llegan con migración (parche en `/home/fastchat/staging_diseno/mi_marca/`): `PerfilNegocioIA.tipografia`,
  `ProductoIA.foto`, `ServicioIA.foto`. `funciones_marca.disponibles()` los detecta y la pantalla solo muestra lo que existe.
- Pruebas: `crm/test_mi_marca.py`.


### Manual de marca (Logos y manual, 2026-12-10)

Pedido del dueño: subir el manual de marca (PDF o imágenes de sus páginas) o escribir sus reglas, y que la IA lo lea.
Bloque «Manual de marca» de la pestaña «Logos y manual» (`crm/templates/crm/perfil/_manual_marca.html`,
`crm/funciones_manual_marca.py`). **Sin migración**: todo vive en `MarcaEquipo.preferencias['manual']`
(`archivos`, `detalles`, `slogan`, `reglas`, `reglas_logo`, `usos_prohibidos`, `borrador`).

- **Subir** (`action=guardar_manual`, o `leer_manual` que guarda y lee): un PDF (≤ 20 MB, cabecera `%PDF-`, se abre con
  PyMuPDF, sin contraseña; uno nuevo reemplaza al anterior) e imágenes PNG/JPG/WEBP (≤ 10 MB cada una, hasta 8,
  verificadas con Pillow: vale el contenido, no el nombre). Van a `media/manual_marca/<32 hex>/<nombre-saneado>.<ext>`.
  «Quitar» (`quitar_archivo_manual`) saca el archivo de la lista y lo deja en disco.
- **Leer con IA** (`leer_manual`): `extraer` toma del PDF el texto y las fuentes incrustadas de las primeras 40 páginas,
  mide los colores dominantes (Pillow `quantize`, sin blancos) de las primeras 12 páginas y de las imágenes, y busca
  códigos HEX, RGB, CMYK y Pantone en el texto y los detalles. A la IA de texto de la marca (clave de uso general:
  `equipos_marca_claves.clave_para`, mismo estado, topes, permiso y consumo que los especialistas; `rol_experto =
  manual_marca`, cuenta en `limite_de_pruebas`) solo va texto: no se le mandan imágenes porque la plataforma no registra
  qué modelos de texto ven imágenes, y no se llama a otro proveedor. Devuelve JSON con colores, letra (una de
  `funciones_marca.LETRAS`), tono, eslogan, uso del logo, usos prohibidos y «Reglas del manual»; `validar_propuesta`
  descarta lo que no cumple. Queda como `borrador`: no cambia nada.
- **Esto es lo que pasará** (`aplicar_manual`): una fila por campo que cambia (antes → después), con casillas sin marcar;
  solo se guarda lo marcado. Colores con `identidad.guardar_colores` (solo dueño o superusuario: al supervisor le salen
  bloqueados), letra en `PerfilNegocioIA.tipografia`, tono en `MarcaEquipo.tono`, el resto en el manual.
  `descartar_manual` borra el borrador. El costo de la lectura (`whatsapp.consumos_crear_ia.resumen`) solo lo ve el
  superusuario.
- **Llega a los especialistas**: `datos_de_marca` arma `DatosMarca.manual` con `texto_para_motor` (lo aceptado más los
  detalles que escribió la marca, hasta 1.500 caracteres) y `_bloque_marca` lo manda a todos (redactor, directora de
  arte…) como «Manual de marca (respétalo en textos y artes)». El borrador no aceptado nunca llega.
- Pruebas: `crm/test_manual_marca.py`.

## Una sola puerta para la marca (lote 0 de «varias marcas», 22-dic-2026)

Estudio y plan: `staging_diseno/propuestas/estudio_varias_marcas_2026-12-21.md`. Hoy cada cliente sigue con una sola
marca (`PerfilNegocioIA`); este lote solo ordena quién la pide, sin cambio visible ni migración.

- `crm/marcas.py` es la puerta. `marca_activa(usuario)` (pantallas sin cuenta elegida: Mi marca, Crear con IA y todo lo
  que pasa por `crear_con_ia._marca_y_permiso`, borradores, consumos, ángulos, `resumen_marca`, `marca_para_arte`,
  `_video_ia` del Planificador) devuelve lo mismo que `eq.marca_del_usuario`. `marca_de_cliente(cliente_id)` y
  `marca_de_cuenta(sesion)` sirven a lo que ya está atado a una cuenta: cierre del reel (`planificador._marca_de`),
  clips (`reel_clip.perfil_de_pieza`) y lectura de pauta (`pauta_monitor.perfil_de`). No crean nada.
- `crm/test_marcas.py` falla si alguien llama a `marca_del_usuario(` fuera de `crm/marcas.py` y `crm/equipos_marca.py`,
  o si un archivo de contenido con IA de `whatsapp/` consulta `PerfilNegocioIA.objects` por su cuenta.
- Siguen consultando el perfil directo, a propósito, los usos del perfil como «cliente» (claves, topes, consumo,
  agentes, RAG, campañas, pipeline, horarios, cotizador, `ia_disponible`): no cambian con varias marcas. Quedan para
  los lotes 1 y 2 los usos de marca que todavía leen por dueño: colores (`tema_resolucion`), logo
  (`identidad.logo_de`), bienvenida (`seguridad/view_bienvenida.py`), inicio (`seguridad/funciones_inicio*.py`) y el
  constructor (`crm/constructor/`).

## Tabla `Marca` y columnas `marca` (lote 1 de «varias marcas», 22-dic-2026)

Solo esquema: nadie lee ni escribe estas columnas todavía y no hay cambio visible. La migración la generó y aplicó el
dueño (`makemigrations crm whatsapp` y `migrate`).

- `crm.Marca` (hija de `PerfilNegocioIA`, `related_name='marcas'`): nombre, descripción, público objetivo, sitio web,
  localidad, industria, actividad, `colores` (JSON con primario y secundario), `tipografia` (`LETRAS_MARCA`), `logo`
  (png, jpg, jpeg o webp, hasta 10 MB) y `por_defecto`. Restricción `marca_una_por_defecto`: una sola marca por defecto
  vigente por cliente.
- Columnas `marca` opcionales (vacía = la marca por defecto del cliente): `ProductoIA`, `ServicioIA` (`SET_NULL`;
  vacía también quiere decir «la ven todas las marcas»), `MarcaEquipo` (`CASCADE`), `SesionWhatsApp` (la marca de la
  cuenta), `BorradorCrearIA` y `PublicacionProgramada` (`SET_NULL`). `BorradorCrearIA.perfil` pasa a llamarse
  «Cliente» en el admin.
- `MarcaEquipo` sigue con `marca_equipo_un_perfil` (una voz vigente por cliente). Pasar a una voz por marca va en el
  lote 3 con su propia migración: en la misma migración que agrega `marca`, Django creaba la restricción nueva antes que
  la columna y fallaba (intento del 22-dic deshecho por PostgreSQL, sin cambios en la base).
- Migraciones: `crm/0085_marca_marcaequipo_marca_productoia_marca_and_more` y
  `whatsapp/0097_borradorcrearia_marca_publicacionprogramada_marca_and_more`.
- Pruebas: `crm/test_marcas.py` (`ModeloMarcaTest`, `MigracionMarcasTest`: la migración del lote solo crea `Marca` y
  agrega columnas opcionales, y los modelos coinciden con las migraciones).
- Lote 2: crear la marca por defecto de cada cliente con sus datos de hoy (script idempotente), y pasar a `Marca` las
  lecturas y escrituras de la identidad por medio de `crm/marcas.py`, reflejando la marca por defecto en
  `PerfilNegocioIA` para lo que lo usa como cliente (agentes, administración, inicio).

## `Marca` es la fuente de verdad de la identidad (lote 2 de «varias marcas», 22-dic-2026)

Sin cambio visible: cada cliente sigue con una sola marca, la por defecto.

- `crm/marcas.py`: `marca_por_defecto(perfil)` la crea la primera vez que se pide, con la identidad que ya tenía
  (nombre, descripción, público, sitio, localidad, industria, actividad y letra del perfil; colores de
  `PerfilNegocioIA.tema`; logo de la primera `Empresa` del dueño, el mismo archivo). No hace falta script.
- **Leen de `Marca`**: `equipos_marca_motor.datos_de_marca` (toda la IA de contenido), `equipos_marca_identidad.colores_de`
  y `logo_de` (Mi marca, Crear con IA, compositor), `funciones_crear_ia.resumen_marca`, el manual de marca (letra
  actual) y el cierre del reel (`planificador._marca_de`).
- **Guardan en `Marca`** con `guardar_identidad`, `guardar_colores` y `guardar_logo`: Mi marca (tu marca, tono y datos,
  letra), el manual al aplicar, la voz (`equipos_marca.guardar_marca`), los colores de la bienvenida
  (`tema_resolucion.guardar_colores_marca`) y su nombre, descripción y logo (`seguridad/view_bienvenida.py`). Cada una
  guarda solo sus campos (`update_fields`), así dos copias de la misma marca no se pisan.
- **Copia de la marca por defecto**: al perfil (nombre, descripción, público, sitio, localidad, industria, actividad y
  letra), al tema del dueño y a `Empresa.logo`. Los siguen leyendo los agentes del chat (`resumen_contexto_ia`), la
  administración, el inicio, la bienvenida y los horarios.
- Lo que todavía escribe directo en el perfil o en la `Empresa` avisa a la marca: `actualizar_perfil_negocio` (formulario
  viejo) con `actualizar_desde_el_perfil`, y la administración de empresas (`seguridad/view_empresa.py`) con
  `al_cambiar_empresa`.
- Los formularios de Mi marca siguen siendo de `PerfilNegocioIA` (mismos nombres de campo en la plantilla); validan y
  la vista guarda con la puerta. Pasan a `Marca` en el lote 3, con el selector de marcas.

## Varias marcas: base sin pantalla (lote 3a, 22-dic-2026)

- Voz por marca: `MarcaEquipo` con `marca_equipo_una_marca` (una voz vigente por marca) y `marca_equipo_un_perfil` solo
  para la voz sin marca (migración `crm/0086`). `marca_equipo_de(perfil, marca=None)`, `equipo_de` y
  `marca_equipo_para_guardar` aceptan la marca; sin ella (o con la por defecto) dan la voz de la marca por defecto (la
  suya o la que todavía no tiene marca).
- `crm/marcas.py`: `marcas_de`, `marca_del_cliente` (solo marcas vigentes del cliente; ids raros dan None),
  `cuentas_de`, `crear_marca` (vacía o copiando identidad, voz y ajustes; los productos no se copian), `renombrar`,
  `usar_por_defecto` (la voz sin marca queda con la anterior; copia la nueva al perfil, tema y `Empresa`), `dar_de_baja`
  (no la por defecto; sus cuentas vuelven a la por defecto) y `asignar_cuentas` (solo cuentas del dueño).
- `ProductoIAForm` y `ServicioIAForm` excluyen `marca`: desde el lote 1 mostraban un selector con todas las marcas de
  todos los clientes. La marca de un producto la pone la vista, nunca el navegador.
- La pantalla (pestañas en Mi marca, «Cuentas de esta marca») es el lote 3b.

## Mi marca con varias marcas (lote 3b, 22-dic-2026)

- Pestañas arriba (`crm/templates/crm/perfil/_marcas.html`): una por marca, estrella en la por defecto, «+ Nueva marca»
  (vacía o copia), «Usar por defecto», «Renombrar» y «Dar de baja» (no en la por defecto). Bloque «Cuentas de esta
  marca» (`_cuentas_marca.html`) con las cuentas del dueño; las que no tienen marca usan la por defecto.
- La marca elegida viaja en la dirección: `?marca=N` en `ruta` (acción de todos los formularios) y `data-marca` para
  `mi_marca.js` (v1.2). La vista la resuelve con `marcas.marca_del_cliente` (una ajena o un id raro dan la por defecto)
  y la fija para la petición con `marcas.fijar`/`soltar`; `marcas.marca_de(perfil)` la entrega a la voz
  (`marca_equipo_de`), el manual, los especialistas, «Cómo escribe la IA», «Probar IA», colores, logo y
  `datos_de_marca`. Fuera de Mi marca no se fija nada y todo sigue con la por defecto.
- Acciones nuevas en `ACCIONES_DE_LA_MARCA` (dueño o supervisor, `eq.exigir_ajustar`): `crear_marca`,
  `renombrar_marca`, `usar_por_defecto`, `baja_marca`, `asignar_cuentas`. Logo y colores siguen solo del dueño.
- Productos y servicios: con más de una marca el formulario suma «Para todas mis marcas» (`para_todas`); sin marcarlo
  quedan en la marca elegida (`funciones_marca.marca_del_catalogo`). Cada pestaña muestra los suyos y los que no tienen
  marca (`marcas.productos_de` y `servicios_de`, también para la IA).
- Pendiente (lote 4): selector de marca en Crear con IA y la marca de cada cuenta al publicar y responder.

## Publicaciones que me gustan (lote A de aprendizaje de marca, 22-dic-2026)

Estudio: `staging_diseno/propuestas/estudio_aprendizaje_marca_2026-12-22.md`. Tabla `crm.PublicacionReferencia`
(hija de `Marca`; migración `crm/0087`): red, texto, nota, origen (`pegada` o `historial`), `importada`
(`whatsapp.PublicacionImportada`) y orden.

- Mi marca › Material › «Publicaciones que me gustan» (`_referencias.html`): pegar (red, texto, por qué me gusta),
  elegir del historial de las cuentas de esa marca ordenado por interacción, y quitar. Hasta 8 por marca. Acciones
  `agregar_referencia`, `importar_referencia`, `quitar_referencia` (dueño o supervisor).
- `crm/funciones_referencias.py`: `candidatas` busca solo en las cuentas de la marca (en la por defecto, también las
  sin marca); `agregar_del_historial` rechaza publicaciones de otras marcas o clientes y repetidas; `quitar` solo desde
  su marca; `ejemplos_para` da las 3 primeras recortadas a 500 caracteres.
- IA: `DatosMarca.referencias`; `_bloque_marca` las suma para `ROLES_CON_REFERENCIAS` (redactor, community manager,
  estratega) con la instrucción de imitar estilo, largo y estructura sin copiar frases ni datos. `MAX_BLOQUE` pasó de
  6000 a 7600 caracteres. La IA de imágenes no las recibe.
- Pruebas: `crm/test_referencias.py`.

## Aprender de mis posts (lote B de aprendizaje de marca, 23-dic-2026)

- En «Publicaciones que me gustan», con 2 o más referencias, «Aprender de mis posts» (`crm/funciones_aprender_marca.py`):
  la IA lee las referencias de la marca elegida y propone tono, palabras que sí y que no, cómo se escribe un post,
  llamada a la acción y largo y hashtags por red. Queda como borrador en `MarcaEquipo.preferencias['aprender']`; la
  persona marca qué guardar («Guardar lo marcado», acción `aplicar_aprendizaje`) o lo descarta
  (`descartar_aprendizaje`). Solo dueño o supervisor.
- La llamada a la IA es `funciones_manual_marca.pedir_json`, compartida con «Leer con IA» del manual (clave de uso
  general, topes, permiso y consumo). Las publicaciones van entre delimitadores, como datos.
- Pruebas: `crm/test_referencias.py` (`AprenderDeMisPostsTest`).

## Aprender de lo aprobado (lote C de aprendizaje de marca, 23-dic-2026)

- `crm/funciones_correcciones.py`: al pedir textos en Generar con IA se recuerda el copy propuesto (estado compartido,
  7 días, `recordar_propuesta`); al enviar pasa a `datos_ia['propuesta_ia']` de la pieza (`guardar_en_pieza`, antes de
  «Publicar ahora»). Al aprobar (`planificador.aprobar` → `registrar_sin_frenar`, nunca frena la aprobación), si el
  copy final es una corrección (parecido ≥ 0,35 y distinto) se guarda en `MarcaEquipo.preferencias['correcciones']` de
  la marca de la pieza (últimas 10, una por pieza).
- Interruptor por marca `preferencias['aprender_correcciones']` (encendido si no existe). La IA de texto
  (`ROLES_CON_REFERENCIAS`) recibe las 2 más recientes en `DatosMarca.correcciones`.
- Mi marca › «Publicaciones que me gustan» › «Lo que corregiste»: interruptor (`interruptor_correcciones`) y quitar
  (`quitar_correccion`). Solo el copy de publicaciones de una imagen; carrusel y reel todavía no.
- Pruebas: `crm/test_referencias.py` (`CorreccionesTest`). mi_marca.css v2.1.

## Marca por cuenta al publicar (23-dic-2026)

- `crm/marcas.py`: `marca_propia_de_cuenta(sesion)` (la asignada vigente o la por defecto del dueño),
  `marca_de_pieza(pieza, destinos)` (la que guardó la pieza o la de la cuenta de su primer destino) y
  `usando(marca)` para fijar una marca en tareas sin pantalla.
- El cierre del reel (`planificador._marca_de`) usa la marca de la pieza; «Leer con IA» de la pauta
  (`view_pauta_ia`) usa la marca de la cuenta leída.
- Pendiente: agentes del chat por marca y los trabajos en segundo plano (ángulos, video en cola).
