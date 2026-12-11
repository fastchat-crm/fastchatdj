# Estudio: «PostIA», el generador de posts del community manager

Fecha: 2026-12-09. Proyecto revisado: `/home/fastchat/staging_diseno/posteos-ia/` (copia local, fuera de git: `/docs/` está en `.gitignore`).
Solo se leyó; no se ejecutó nada. Pedido del dueño: «revisemos ese proyecto que hizo nuestro CM, para tomar sus
recomendaciones y adaptaciones para nuestro planificador con IA; mira cómo tiene el donde a el texto, cómo trabaja las
cosas… qué podemos aprender de él para posteos y nuestro sistema».

Estudios previos que este no repite: `estudio_moai_ia.md` (claves por función, MiniMax para imágenes),
`estudio_storia_studio.md` y `estudio_video_ia_mcp.md` (video), `planificador_contenido.md` (nuestro Planificador),
`equipos_marca.md` (Estratega, Redactor, Directora de arte, Revisor).

---

## 0. Respuesta corta para el dueño

- **Su gran acierto: la IA de imágenes nunca escribe letras.** La IA hace solo la foto o ilustración, dejando libre la
  zona donde irá el texto, y el **texto, el botón, el precio y el logo los pone el código** encima, con reglas de
  diseño: márgenes, zonas que tapa cada app, contraste mínimo y texto que nunca se corta. Por eso los artes se ven
  profesionales y las letras salen perfectas.
- **Con un solo arte aprobado salen todos los formatos** (feed, cuadrado, historia, LinkedIn horizontal, TikTok), cada
  uno con sus márgenes, y un copy distinto por red. Cambiar texto, posición, letra o color **no gasta IA**.
- **Nosotros ganamos en todo lo que es sistema**: aprobación, programación y publicación real, claves cifradas con topes
  y consumo por cliente, equipo de marca, fichas técnicas por red, seguridad. PostIA es un demo: sin usuarios, guarda
  todo en archivos y no publica.
- **Recomendación:** traer a nuestro Planificador su **compositor de arte** (texto + logo encima de la imagen) y su
  **forma de pedir la imagen** (espacio libre, sin letras). Funciona con la clave de imágenes que ya tenemos (MiniMax) y
  con fotos subidas; **Magnific es una mejora aparte, no un requisito**.

---

## 1. Qué es y cómo funciona

Aplicación web independiente (FastAPI + Pillow + numpy, puerto 8002) con interfaz propia en HTML/JS sin dependencias.
Guarda marcas y posts como archivos JSON en `datos/`. README: `/home/fastchat/staging_diseno/posteos-ia/README.md`.

**Flujo (4 pantallas):**

1. **Mi marca.** Nombre, a qué se dedica y el logo. Al subir el logo se le quita el fondo, se crea una versión blanca y
   se detectan los 3 colores de la marca (`app/almacen.py:117-171`). Opcional («PRO»): tono, palabras a evitar,
   botones habituales, contacto, productos con foto (se les quita el fondo), isotipo, manual de marca en PDF (se extrae
   el texto) y tipografías propias (`app/main.py:173-226`).
2. **Describe tu post.** La persona escribe la idea. Claude devuelve en un JSON: título del arte (máx. 6 palabras),
   subtítulo (máx. 10), botón (máx. 3), precio solo si lo dijo, **descripción de la escena en inglés**, **posición del
   texto según el tipo de post**, estilo de imagen, copy y hashtags, y una «lectura» de por qué eligió cada cosa
   (`app/ia_texto.py:54-91`). Sin clave de Claude, un **redactor automático** reconoce el tipo de post (promoción,
   lanzamiento, fecha especial, vacante, evento, informativo) y llena plantillas (`app/redactor.py:44-56`).
3. **Imagen.** Magnific (Flux 2 Pro) genera **4 variantes en paralelo** o la persona sube su foto. El estilo puede ser
   foto, ilustración 2D, 3D o **montaje** (la IA hace solo el escenario y el producto real de la marca se pega encima con
   sombra) (`app/prompts.py:4-13`, `app/compositor.py:81-96`).
4. **Revisa tu arte.** Editor: textos, variante, posición del texto (6) y del logo (6), color, par tipográfico, franja
   de color y zoom. Cada cambio **re-maqueta sin IA** en menos de un segundo (`app/main.py:404-427`). Un interruptor
   muestra los márgenes y las zonas seguras (`app/compositor.py:357-374`).
5. **Elige tus redes.** Instagram, Facebook, LinkedIn y TikTok, con sus formatos (`app/formatos.py:12-32`). El mismo
   arte se reacomoda a cada tamaño y Claude adapta el copy a cada red (`app/main.py:485-530`,
   `app/ia_texto.py:94-107`). Se descarga un ZIP o se manda un «paquete» a un webhook del sistema de publicación
   (`app/main.py:552-575`).

**Cómo llama a Magnific** (`app/ia_imagen.py`):
- `POST https://api.magnific.com/v1/ai/text-to-image/flux-2-pro` con cabecera `x-magnific-api-key`, cuerpo
  `{prompt, width, height, seed}` y hasta 4 imágenes de referencia en base64 (`input_image`, `input_image_2`…)
  (`:76-83`).
- Tamaño: misma proporción del formato, unos 1,4 megapíxeles, múltiplos de 16, entre 512 y 2048 px (`:21-27`). Si
  Magnific rechaza el tamaño (400/422), reintenta con múltiplos de 64 y lado mayor de 1280 (`:84-89`).
- Es **asíncrono**: devuelve un `task_id` y consulta `GET …/{task_id}` cada 3 s hasta `COMPLETED` o `FAILED`, con un
  límite de 4 minutos (`:94-116`). La imagen llega como URL o base64.
- Errores traducidos a español: clave rechazada (401/403), sin créditos (402), límite (429), modelo no encontrado
  (404) (`:64-73`).
- 4 variantes con semillas distintas en hilos paralelos; si alguna falla, sigue con las demás (`:119-134`).

**Dónde va el texto (lo que el dueño preguntó)** (`app/formatos.py:106-225`, `app/compositor.py:201-289`):
- **6 posiciones** con su frecuencia en 20 empresas de Ecuador: arriba 37 %, abajo 20 %, izquierda 14 %, centro 13 %,
  sin texto 11 %, derecha 5 % (`formatos.py:35-42`). Claude elige según el tipo: oferta o producto → arriba;
  institucional, vacante o dato → izquierda; frase o fecha especial → centro; ambiente → abajo (`ia_texto.py:62`).
- Cada posición define a la vez **dónde va el bloque de texto, dónde debe quedar el sujeto de la foto** («foco», que va
  al prompt) y **de qué lado se oscurece** la imagen si hace falta (`formatos.py:128-167`). En formatos verticales,
  «abajo» va sobre la foto; en cuadrados y horizontales, sobre una **franja del color de la marca**
  (`formatos.py:132-141`); izquierda y derecha usan una franja lateral en formatos no verticales (`:142-158`).
- **Márgenes del 6,5 %** del lado menor (mín. 40 px) y **zonas que tapa la app**: historias 250 px arriba y 340 abajo;
  TikTok 150 arriba, 420 abajo y 150 a la derecha (`formatos.py:48-51`, `:111-125`).
- **Jerarquía**: título grande (máx. 4 líneas), subtítulo al ~42 % del título (máx. 3 líneas), botón en forma de
  píldora con el color de acento (`compositor.py:144-197`, `:292-318`).
- **El texto nunca se corta**: busca el tamaño más grande que entra; si no entra ni al 36 %, el subtítulo y luego el
  botón **pasan al copy** y la pantalla lo avisa (`compositor.py:178-185`).
- **Contraste mínimo 4,5:1** (el de accesibilidad): elige texto blanco u oscuro según la luminosidad de la zona; si no
  alcanza, aplica un **velo degradado solo del lado del texto**, subiendo la opacidad por pasos hasta lograrlo
  (`compositor.py:254-268`, `_velo` en `:99-122`).
- **Logo**: posición automática según la del texto, versión blanca si el fondo es oscuro, y el texto cede espacio si
  chocan (`formatos.py:169-191`, `:232-252`; `compositor.py:277-285`). El precio va en un círculo en la esquina libre
  que no tape texto, logo ni producto (`compositor.py:321-345`).
- **Tipografías**: 8 pares curados de Google Fonts (Moderna, Impacto, Elegante, Juvenil, Corporativa, Editorial,
  Fuerte, Manuscrita) o la fuente propia de la marca (`app/fuentes.py:14-23`, `:38-48`).

**El prompt de imagen** (`app/prompts.py:31-45`) = estilo (foto, 2D, 3D, montaje) + escena en inglés + **instrucción
de composición que deja libre la zona del texto** (p. ej. «the upper 35% of the image is clean negative space… for a
headline», `:16-25`) + paleta de la marca + «Absolutely no text, no letters, no words, no numbers, no logos…» (`:26`).

---

## 2. Lo que hace mejor que nosotros

| # | Qué | Dónde (su código) | Cómo estamos nosotros |
|---|---|---|---|
| 1 | La IA no escribe texto; título, botón, precio y logo los pone el código | `prompts.py:26`, `compositor.py:1-6` | La Directora de arte solo evita «texto largo» (`crm/equipos_marca_base.py:46-47`); el prompt dice «sin logotipos ni texto pequeño» (`whatsapp/crear_con_ia.py:192`). No componemos nada encima: la imagen sale tal cual |
| 2 | La imagen se pide con espacio libre donde irá el texto | `prompts.py:16-25`, `formatos.py:128-167` | No: el prompt es la idea + datos de marca (`crear_con_ia.py:183-193`) |
| 3 | Contraste garantizado (4,5:1) con velo automático | `compositor.py:254-268` | No aplica: no ponemos texto en la imagen |
| 4 | Márgenes y zonas que tapa cada app (historias, TikTok) | `formatos.py:48-51`, `:111-125` | Las fichas técnicas tienen medidas y proporciones (`whatsapp/fichas_tecnicas.py`), pero no zonas seguras |
| 5 | Un arte → todos los formatos de cada red, re-maquetado | `main.py:485-530`, `formatos.py:12-32` | Una sola proporción por tipo de pieza (`crear_con_ia.py:41`, `:169-180`) |
| 6 | Re-maquetar sin gastar IA (texto, posición, letra, color) | `main.py:404-427` | Cambiar algo de la imagen implica generarla de nuevo |
| 7 | 4 variantes por generación | `ia_imagen.py:119-134` | 1 imagen por pedido (MiniMax admite hasta 9: `agents_ai/generacion_imagen.py`, `MAX_N`) |
| 8 | Logo en versión blanca automática y colores sacados del logo | `almacen.py:117-171`, `compositor.py:280-281` | Usamos el logo y los colores del tema de la organización (`crm/equipos_marca_identidad.py:1-8`), sin versión blanca ni detección |
| 9 | Montaje con el producto real (foto sin fondo + sombra) | `compositor.py:81-96`, `almacen.py:97-114`, `prompts.py:233-235` | No tenemos catálogo de productos con foto |
| 10 | Pares tipográficos curados y fuente propia | `fuentes.py:14-48` | No elegimos letras (no componemos) |
| 11 | Explica sus decisiones («lectura»: por qué ese título, qué imagen, qué dirá el copy) | `ia_texto.py:89` | El Redactor devuelve el texto sin explicar la elección |
| 12 | Redactor sin IA de respaldo por tipo de post | `redactor.py:44-56` | Sin clave, «Puedes escribirlo a mano» (`crear_con_ia.py:28`) |

---

## 3. Lo que hacemos mejor nosotros

- **Flujo real de trabajo:** borradores, revisión antes de publicar, aprobación por dueño o supervisor, programación,
  publicación por API en cada red, reintentos por red y métricas (`planificador_contenido.md` §3-§5 y secciones del
  4 al 7-dic). PostIA termina en un ZIP o en un webhook de demo (`main.py:552-575`).
- **Claves y costos:** claves cifradas en la base, una por función (uso general, imágenes, video), topes por clave y
  por cliente y consumo atribuido a cada marca (`crm/claves_defecto.py`, `agents_ai/generacion_imagen.py:1-13`).
  PostIA guarda las claves en un `.env` en texto plano que se puede reescribir desde la web
  (`app/conexiones.py:213-224`, `main.py:68-75`).
- **Seguridad:** usuarios, roles, aislamiento entre clientes, URLs y hosts permitidos. PostIA no tiene login, abre CORS
  a cualquier origen (`main.py:31`) y publica toda la carpeta `datos/` (`main.py:33`).
- **Equipo de marca:** Estratega → Redactor → Directora de arte → Revisor con guía de voz por marca
  (`equipos_marca.md`). PostIA tiene un solo «director de arte + copywriter» en un prompt (`ia_texto.py:54-66`).
- **Texto por red con límites de cada red:** `texto_red` por destino y validación por ficha técnica
  (`whatsapp/planificador.py:2077-2095`, `fichas_tecnicas.py`). PostIA adapta el copy con reglas fijas en el prompt
  (`ia_texto.py:102-104`).
- **Tareas largas:** nuestra imagen espera en estado compartido con candado y vencimiento (`crear_con_ia.py:1-12`).
  PostIA bloquea la petición web hasta 4 minutos mientras Magnific responde (`ia_imagen.py:100-116`).

**Fallas vistas en sus propios ejemplos** (`/home/fastchat/staging_diseno/posteos-ia/datos/posts/`):
- En el post de EXDUCERE (`ce684db51546`), el prompt habla de «café de altura de Loja» y la imagen trae **bolsas de
  café junto a un portátil** (vista de historia y LinkedIn). La escena se armó con la descripción de otra marca
  (hipótesis: se interpretó la idea con la marca de ejemplo seleccionada y el post se guardó con EXDUCERE; el botón
  «Pide ya» también es de la marca de café).
- Sin Claude, la escena va **en español y con la idea literal** (`redactor.py:160-163`); Flux rinde mejor con inglés
  descriptivo.
- El título copia la idea tal cual: **«CONTRATA NUESTRO SERIVICO DE MOODLE»**, con el error de tipeo y todo en
  mayúsculas. No hay corrección ortográfica.
- Pese a «no text», la IA dibujó **pantallas de computadora con pseudo-letras** ilegibles (vista `2e2c3fc41670`).
- En LinkedIn horizontal, la foto 4:5 queda al centro con **los costados difuminados** (`compositor.py:66-73`): se nota
  armado. La opción «regenerar para formatos muy distintos» existe pero hay que activarla (`main.py:500-517`).

---

## 4. Recomendaciones para nuestro Planificador con IA

Ordenadas por valor sobre esfuerzo. Ninguna de las cuatro primeras depende de Magnific.

1. **Compositor de arte (texto y logo encima de la imagen).** *Valor muy alto · esfuerzo medio.*
   Módulo nuevo `whatsapp/arte_compositor.py` (Pillow y numpy ya están en el venv: numpy 1.26, Pillow 10.4) que, dada
   la imagen de la pieza (generada o subida), el título, el subtítulo, el botón, el logo (`equipos_marca_identidad.logo_de`)
   y los colores (`colores_de`), arme el arte con las reglas de PostIA: 6 posiciones, márgenes 6,5 %, contraste 4,5:1
   con velo, texto que nunca se corta (lo que no cabe pasa al texto de la publicación), logo blanco sobre fondo oscuro.
   Guardar el arte compuesto como el medio de la pieza y conservar la imagen original para re-maquetar. Toca:
   `whatsapp/crear_con_ia.py` (entregar título/subtítulo/botón aparte del copy), el modal del Planificador
   (`whatsapp/view_planificador.py` y su plantilla: controles de posición, color y letra con vista previa), y
   `planificador.convertir_jpeg`. Fuentes: copiar solo las de licencia OFL **con su archivo de licencia**.
2. **Pedir la imagen bien: sin letras y con espacio libre.** *Valor alto · esfuerzo bajo.*
   Cambiar `_prompt` (`whatsapp/crear_con_ia.py:183-193`) y las instrucciones de la Directora de arte
   (`crm/equipos_marca_base.py:40-47`) para: escena en inglés, instrucción de composición según la posición elegida
   (copiar el patrón de `prompts.py:16-25`) y la frase «no text, no letters, no logos» siempre. Pedir al Redactor un
   JSON con `titulo` (≤ 6 palabras), `subtitulo` (≤ 10), `cta` (≤ 3), `posicion` y `escena_en`, más la «lectura» de
   por qué. Mejora la imagen hoy, incluso antes del compositor.
3. **Un arte, todos los formatos por destino.** *Valor alto · esfuerzo medio (después de la 1).*
   Al guardar una pieza con varios destinos (feed 4:5, historia 9:16, LinkedIn horizontal), re-maquetar el mismo arte
   a la proporción de cada `FichaTecnica`, respetando zonas seguras (agregar `zona_segura` a las fichas de historia y
   reel: hoy no la tienen). Toca `whatsapp/fichas_tecnicas.py`, `whatsapp/planificador.py` (medios por destino) y
   `whatsapp/planificador_publicar.py` (publicar el medio del destino). Para formatos muy distintos, ofrecer
   «generar imagen para este formato» en vez del relleno difuminado.
4. **Variantes y cambios sin gastar IA.** *Valor medio-alto · esfuerzo bajo-medio.*
   Generar 2–4 variantes por pedido (`generar_imagen` con `n`; MiniMax ya lo permite) y mostrarlas en cuadrícula;
   cambiar texto, posición, letra o color solo re-maqueta. Cuidar los topes: cada variante cuenta como una imagen en
   `ConsumoTokenIA`.
5. **Magnific (Flux 2 Pro) como proveedor de imágenes.** *Valor medio · esfuerzo medio. Depende de Magnific.*
   Proveedor nuevo en `PROVEEDOR_CHOICES` (`crm/models.py:1077`, migración que corre el dueño), cliente
   `agents_ai/generacion_imagen_magnific.py` con las garantías de `generacion_imagen.py` (hosts fijos, sin
   redirecciones, tope y consumo), modelos en `CAPACIDADES_MODELO` (`crm/claves_defecto.py`), y la espera de la tarea
   **en segundo plano**, no dentro de la petición web. Su ventaja real: **imágenes de referencia** (el producto o el
   estilo de la marca). Tamaños: copiar `tam_generacion` y el reintento con tamaño seguro (`ia_imagen.py:21-27`, `:84-89`).
6. **Corrección y normalización del título.** *Valor medio · esfuerzo bajo.* Antes de componer: corrector ortográfico
   por IA (ya tenemos clave de texto) y pasar de MAYÚSCULAS COMPLETAS a frase normal salvo pares tipográficos en
   mayúsculas. Evita «SERIVICO».
7. **Colores sugeridos desde el logo y versión blanca del logo.** *Valor medio · esfuerzo bajo.* Adaptar
   `colores_de` y `preparar_logo` (`almacen.py:117-171`) a «Mi marca y mis agentes de contenido»
   (`crm/equipos_marca_identidad.py`), como sugerencia que el dueño acepta.
8. **Catálogo de productos con foto y «montaje».** *Valor alto para comercios · esfuerzo alto.* Modelo nuevo de
   productos por marca (migración), quitar fondo al subir, y en el compositor pegar el producto con sombra. Con
   Magnific, además, usarlo como referencia.
9. **Guía visible de márgenes y zonas** en la vista previa del Planificador. *Valor bajo-medio · esfuerzo bajo* (sale
   casi gratis con la 1).

---

## 5. Riesgos

- **Secretos:** en los archivos copiados **no hay claves** (no vino ningún `.env`; se buscaron patrones de claves en
  `.py`, `.json`, `.js`, `.md`, `.sh` y `.bat`). Pero el proyecto guarda las claves en texto plano y deja cambiarlas
  desde la web sin login (`conexiones.py:213-224`, `main.py:68-75`): **no copiar ese mecanismo**. La clave de Magnific
  que se pegó hoy en el chat conviene **regenerarla** al registrarla en el Centro de IA.
- **Carpeta pesada:** `/home/fastchat/staging_diseno/posteos-ia/.venv` es un entorno de Windows (~35 MB). No se versiona (`/docs/` está en
  `.gitignore`), pero no hay que copiarlo al código.
- **Licencias de fuentes:** son de Google Fonts (OFL), pero **la carpeta `app/fuentes/` no trae los archivos de
  licencia**; si las usamos, hay que incluir el `OFL.txt` de cada familia. Las fuentes propias que suba un cliente son
  responsabilidad del cliente.
- **Costos:** 4 variantes por post más «otra versión» y «regenerar por formato» multiplican el gasto por cada post.
  Con Magnific o MiniMax, fijar variantes por defecto (2) y respetar los topes por cliente que ya tenemos.
- **Calidad:** la IA puede dibujar pseudo-letras en pantallas y carteles aunque se le pida que no; mezcla de marcas si
  la escena se arma con datos de otra; relleno difuminado visible en horizontales. El compositor y el prompt mitigan,
  pero la revisión humana sigue siendo necesaria (ya la tenemos).
- **Inyección por el manual de marca:** PostIA mete hasta 3.000 caracteres del PDF del manual en el prompt
  (`ia_texto.py:50`). Si lo traemos, va como dato delimitado, como ya hacemos con el historial en Crear con IA.

---

## 6. Propuesta de lotes

| Lote | Qué | Depende de | Migración |
|---|---|---|---|
| **P1 · Prompt y piezas del arte** | Recomendación 2 y 6: Redactor devuelve título/subtítulo/botón/posición/escena en inglés + «lectura»; prompt sin letras y con espacio libre; corrección del título | — | No |
| **P2 · Compositor** | Recomendación 1 y 9: `arte_compositor.py`, controles en el modal (posición, color, letra, logo), vista previa, guía de márgenes, fuentes OFL con licencia | P1 | Probablemente no (el arte compuesto es el medio de la pieza; la imagen original y el diseño pueden ir en el JSON que ya tenga la pieza; verificar) |
| **P3 · Formatos por destino** | Recomendación 3: zonas seguras en fichas, un medio por destino, publicar el que corresponde | P2 | Sí, si hace falta guardar un medio por destino (a confirmar en el modelo de la pieza) |
| **P4 · Variantes** | Recomendación 4: 2–4 variantes, cuadrícula, cambios sin IA | P2 | No |
| **P5 · Magnific** | Recomendación 5: proveedor, cliente asíncrono en segundo plano, referencias de imagen; luego video | Decisión del dueño y clave nueva | Sí (proveedor nuevo) |
| **P6 · Marca y productos** | Recomendaciones 7 y 8: colores y logo blanco automáticos; catálogo de productos con montaje | P2 | Sí (productos) |

Lo no confirmado: no se ejecutó PostIA ni se probaron sus llamadas a Magnific o Claude (su README dice que solo se
probó en modo simulado: `README.md`, «Pendiente de probar con claves reales»; las vistas de ejemplo sí son de Magnific
según `post.json` → `"proveedor": "magnific"`). Las cifras de uso por posición (37 %, 20 %…) vienen de su análisis de 20
empresas de Ecuador, que no está en la carpeta.
