# Configuración del sitio por pestañas y landing parametrizable

Fecha: 2026-11-26. Estado: implementado en la copia de trabajo, sin cambios de esquema ni migraciones.
Pedido del dueño: "las imágenes y la configuración del landing: esos datos parametrizables; las imágenes
que se suban desde Configuración; mandar la configuración por tabs para mejorar la administración".

## 1. Pantalla `/seguridad/configuracion/`

Vista `seguridad/view_configuracion.py`, plantilla `templates/seguridad/configuracion/form.html` y parciales
`_campos.html`, `_campo.html`, `_acciones.html`, `_landing.html`, `_landing_imagen.html`, `_testimonios.html`,
`_testimonio.html`, `_legal.html`, `_colores.html`, `_colores_campos.html`. Estilo `static/css/seguridad/configuracion.css`
y `configuracion_colores.css`, comportamiento `static/js/seguridad/configuracion.js?v1.1` y `configuracion_colores.js`.
Es pantalla administrativa (`perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS`).

| Pestaña | Campos de `Configuracion` | Cómo se guarda |
| --- | --- | --- |
| General | nombre_empresa, alias, titulo, descripcion | `action=change`, `pestana=general` |
| Marca | logo_sistema, logo_sistema_white, ico, fondoprincipal, imagenprincipal, imagen_landing | igual, multipart |
| Colores | (dato en `ParametroSistema`, §1b) | `action=colores_guardar` |
| Contacto | telefono, email, web, direccion, email_notificacion | igual |
| Landing | (datos en `ParametroSistema`, §2) | acciones `landing_*` |
| Canales | los siete `canal_*_activo`: WhatsApp QR, WhatsApp API, Instagram, Messenger, TikTok, LinkedIn y YouTube (los dos últimos desde 2026-12-07, migración `seguridad/0013`, encendidos por defecto) | igual |
| IA | token_ia, ia_features_activas, tika_activo, tika_url | igual; muestra el estado de Tika al abrir la pestaña |
| Legal | ninguno: enlaza al editor `/seguridad/terminosycondiciones/` y a `/terminosycondiciones/` y `/privacidad/` | — |
| Avanzado | dias_cierre_higienico, dias_nuevo | igual |

- La lista vive en `seguridad/forms.py` (`PESTANAS_CONFIGURACION`, con etiquetas y ayudas en
  `ETIQUETAS_CONFIGURACION`). Una prueba exige que cada campo del formulario esté en una sola pestaña: un
  campo nuevo en el modelo hace fallar la prueba hasta que se le asigne pestaña.
- Guardado por pestaña: `formulario_de(pestana)` arma un ModelForm solo con esos campos y guarda con
  `save(update_fields=...)`. Una pestaña no toca los campos de otra (ni siquiera los interruptores: un
  checkbox ausente no apaga canales de otra pestaña) y dos administradores editando pestañas distintas no
  se pisan. La respuesta trae el HTML fresco de la pestaña; la página no se recarga, así que lo escrito en
  otras pestañas se conserva. Un error marca los campos de esa pestaña y no guarda nada.
- `action=change` sin `pestana` o con una desconocida responde 400 (antes guardaba el formulario completo y podía
  apagar interruptores de otras pestañas). Se conservan `eliminar_icono`, `eliminar_logo`, `eliminar_logo_white`,
  `eliminar_fondo_perfil`, `eliminar_banner_login` y `estado_tika`.
- Interfaz: pestañas de Bootstrap (flechas del teclado, `role=tablist`) desde 768 px; en celular una lista
  "Sección". La pestaña abierta queda en el hash (`#landing`) y sobrevive a recargas y enlaces. Cada pestaña
  tiene un botón "Guardar cambios" en una barra fija al pie (sube si se ve la barra "Instala MensajerIA").
  Las pestañas con cambios sin guardar muestran un punto (y "(sin guardar)" en la lista) y el navegador
  avisa al salir. Interruptores nativos de Bootstrap (ya no Switchery) y selector nativo para la API key.
  Archivos de Marca: vista previa local, imagen actual y casilla "Quitar la imagen actual"
  (`<campo>-clear` de Django, sin Dropify). El logo en blanco se previsualiza sobre fondo oscuro.

## 1b. Pestaña Colores (colores de la plataforma)

Pedido del dueño (2026-11-26): «la personalización de color secundario y primario de configuración»,
adaptando lo que hace MoAI. El primario y el secundario que se eligen aquí gobiernan la plantilla
original (Rizz) en toda la plataforma: botones, enlaces, menú lateral, pestañas, casillas, paginación y,
con el lote de bandeja del flujo F, el chat. Las reglas, la hoja generada y la precedencia están en
`.ai/docs/tema_organizacion.md`. Lo esencial:

- **Precedencia (desde el 2026-12-10).** La interfaz usa la paleta base de PostIA (`tema_kuntur.css`,
  `.ai/docs/tema_organizacion.md` §0). Los colores que se guardan aquí son un ajuste explícito que pisa esa
  paleta en toda la app; los de cada organización ya no cambian la interfaz. Con los colores «Original»
  (`#00cdff` / `#95a0c5`, sin ajuste) no se carga ninguna hoja y se ve la paleta base.
- **Dato.** Va en la fila `colores_plataforma` de `ParametroSistema`: grupo `general`, `editable=False` y
  JSON `{"primario", "secundario"}`. Se crea al primer guardado y no necesita migraciones. Volver a los
  originales deja el valor vacío.
- **Interfaz** (regla del dueño: «donde tengas muchos forms usa tabs»). Es compacta: a la izquierda,
  subpestañas con los `nav-pills` de la plantilla; a la derecha, la vista previa siempre visible. En
  celular las pastillas se desplazan en horizontal y la vista previa va debajo.
  - **Paletas:** ocho paletas sugeridas (radios nativos). «Original» son los colores de la plantilla.
  - **Colores propios:** para cada color, un `<input type="color">` y un campo de texto con el hex. Se
    envía el de texto, y una validación en vivo explica el formato (el error está enlazado con
    `aria-describedby`). Se abre esta subpestaña si los colores guardados no son de una paleta.
  - **Contraste:** los avisos y los tres contrastes resultantes. La pastilla muestra cuántos avisos hay,
    y un anuncio oculto para lectores de pantalla avisa solo cuando cambia esa cantidad.
  - La pastilla activa usa `--fc-marca` con `--fc-marca-contraste` (oscuro sobre el cian: 7,81:1), no el
    blanco del vendor (1,88:1).
  - **Vista previa:** un iframe de `/crm/tema/muestra/`, la misma de Perfil de empresa, con componentes
    reales de la plantilla. Se refresca 150 ms después de cada cambio, con `action=colores_derivar` (GET,
    responde antes de armar la página y no guarda) y `contentWindow.location.replace`, que no suma
    entradas al historial.
  - **Barra de acciones:** «Volver a los originales» rellena los originales (no marca cambios si ya lo
    eran; se aplican al guardar), junto a «Guardar colores».
  - El punto de «sin guardar» y el aviso al salir son los de siempre. Después de guardar, la pestaña
    vuelve a la subpestaña en la que estabas.
- **Guardar.** `action=colores_guardar` (POST) exige `puede_editar_configuracion`: superusuario en perfil
  administrativo; si no, 403. Valida `#RRGGBB` por campo y responde `form: [{primario: …}]` con el error.
  El guardado y el registro de auditoría van en la misma transacción. Si todo va bien, devuelve la pestaña
  fresca (`html`) y `tema_css_url`, la hoja que debe ver ahora quien guardó: la de su organización si
  tiene colores propios.
- **Hoja sin recargar.** `configuracion.js` emite el evento `cfg-guardado` (con la respuesta) en el
  formulario que guardó. `configuracion_colores.js` lo escucha y cambia, crea o quita el
  `<link href="/crm/tema/…">` de la página, así toda la pantalla cambia de color sin recargar.
- **Qué se tomó de MoAI.**
  - La idea de redefinir las variables de Bootstrap en `:root` sin tocar el vendor
    (`MoAI:static/base_adicional.css`, primario, `-rgb`, `-text-emphasis`, `-bg-subtle`, `-border-subtle` y
    enlaces).
  - El selector nativo de color.
  - Los tintes derivados de un solo color.
- **Qué no se tomó de MoAI.**
  - Sus degradados y sombras de color en botones y menú.
  - Sus radios y sombras globales: cambiarían el aspecto.
  - El color sin validar en el servidor (`strip()[:9]`) e inyectado con un `<script>`.
  - Su marca, sus textos y su voseo.
- **Qué no tiene MoAI.** No tiene colores de plataforma configurables, ni vista previa, ni aviso de
  contraste, ni restablecer. Esas mejoras vienen de la pestaña de colores de Perfil de empresa de
  fastchat y se unificaron con la muestra.

## 2. Datos del landing (`seguridad/landing_config.py`)

Se guardan en `seguridad.ParametroSistema`, sin campos nuevos: una fila por dato, valor en JSON, grupo
`general`, tipo `texto`, `editable=False` (el guardado genérico `crm/parametros_base._guardar` solo toca
filas editables de los grupos que recibe, así que nunca las pisa). Las filas se crean al primer guardado.

| Clave | Valor |
| --- | --- |
| `landing_imagen_<hueco>` (9) | `{maestra, grande, pequena, ancho, alto, ancho_pequeno, alto_pequeno, alt}` |
| `landing_demo_url` | `{tipo: ''\|enlace\|whatsapp\|correo, url}`; sin destino el landing dice «Crear cuenta» y va a `/register/` |
| `landing_canales` | `{whatsapp, instagram, messenger, tiktok, linkedin, youtube, meta_ads: disponible\|beta\|proximamente}`; YouTube nace en «Próximamente» (2026-11-26). Desde el landing v3 (2026-12-05) ninguna página pública lo pinta: las seis redes se muestran como integradas |
| `legal_actualizado` | `{fecha}`: se escribe al guardar un texto legal distinto; la muestra «Última actualización» |
| `landing_testimonios` | lista de `{id (12 hex), nombre, cargo, empresa, texto, visible, foto: {maestra, archivo} \| null}`; el landing v3 los pinta entre Planes y Preguntas solo si hay alguno visible |

Sin foto subida, cada hueco muestra su foto de fábrica (`static/img/public/landing/<archivo>.webp` y `-<ancho>.webp`, alt de `imagenes_landing/fotos.json`, pasadas por `landing.html` a `_imagen.html` hasta el landing v2; el v3 no pinta fotos, ver §3); la ilustración queda como último recurso. Huecos (contrato del flujo B, `/home/fastchat/staging_diseno/imagenes_landing/prompts.json`): `portada`
4:5 1280/640; `ejemplo_campana`, `ejemplo_comentario`, `ejemplo_pipeline`, `ejemplo_reporte` 4:3 1200/600;
`para_comunicadores`, `para_marketing`, `para_agencias`, `para_pauta` 4:5 960/480.

**Fotos.** Van a `MEDIA_ROOT/landing/` con nombre generado `<hueco>-<16 hex>-<ancho>.webp` y
`...-maestra.<jpg|png|webp>`. Al subir: extensión jpg, jpeg, png o webp (nunca SVG), hasta 8 MB, formato real
comprobado con Pillow (un PNG con extensión .jpg vale; un GIF o un texto, no), hasta 40 megapíxeles antes de
decodificar, decodificación completa (detecta archivos truncados), orientación EXIF aplicada, recorte al
centro a la proporción y mínimo igual al ancho pequeño. Genera los dos WebP (calidad 82) sin agrandar nunca
la foto y una maestra sin metadatos (sin EXIF ni GPS; conserva el perfil de color) de 2560 px como máximo.
Reemplazar o quitar borra los archivos anteriores cuando la transacción confirma; si algo falla no quedan
archivos sueltos. Solo se borran nombres que cumplen el patrón dentro de `landing/`. Fotos de testimonios:
cuadradas, un WebP de 144 px.

**Lectura sin caché.** `contexto_landing()` hace una consulta por petición (`clave__in`, 12 filas) y comprueba
que los archivos existan. No usa `ParametroSistema.valor_de`, que cachea 60 s en la caché de Django (por
proceso): con varios procesos, un cambio tardaría hasta un minuto en verse y nada lo invalidaría entre ellos.
Así no hace falta invalidar (`whatsapp/estado_compartido.py` queda sin usar aquí) y un archivo borrado del
disco vuelve a la ilustración en la siguiente petición. Nunca lanza: base caída, JSON roto o archivo ausente
devuelven los valores por defecto del flujo B.

**Enlaces.** `validar_enlace` acepta `https://`, `http://` (URLValidator), `mailto:` (correo válido),
`tel:` (6-15 dígitos, normaliza separadores) y rutas internas (`/...` sin `//` ni `\`, o `#ancla`). Rechaza
`javascript:`, `data:`, espacios y caracteres de control. Se vuelve a validar al leer.

## 3. Contexto que recibe `landing.html`

El contrato del lado de las plantillas está en `.ai/docs/landing_publico.md`, sección «Contexto».

`public/view_landing.py`, `view_acerade.py`, `view_quienessomos.py` y `view_terminoscondiciones.py` agregan `contexto_landing(confi)`:
`landing_imagenes[<hueco>]` = `None` o `{src, src_pequena, srcset, ancho, alto, alt, sizes}`;
`landing_demo_url` (enlace validado, `https://wa.me/<whatsapp>?text=...`, `mailto:<correo>?subject=...` o `''`);
`landing_whatsapp` (solo dígitos para wa.me, p. ej. `593991234567`, o `''`); `testimonios` (solo visibles con nombre y texto: `texto, nombre, cargo, empresa, foto`);
`landing_canales[<canal>]` = `{estado, etiqueta}`. Con sesión, `/?vista=landing` muestra el landing en vez
del panel (botón "Ver el landing").

**Qué pinta el landing v3 «Esencial» (2026-12-05).**

| Dato de Configuración | Se usa | Dónde |
| --- | --- | --- |
| Pestaña Landing → destino del botón de demo | Sí | Los 6 botones principales (`_boton_principal.html`) y el texto de la banda final |
| Pestaña Contacto → `direccion`, `telefono`, `email` | Sí | Barra superior, cada dato solo si está configurado; el correo también en el pie y como respaldo de «Escríbenos» |
| `landing_whatsapp` (derivado del teléfono) | Sí | «Soporte por WhatsApp» (barra y pie) y «Escríbenos» en la banda final |
| Pestaña Landing → testimonios | Sí, opcional | Bloque entre Planes y Preguntas, solo con testimonios visibles |
| Pestaña Landing → fotos (9 huecos) | No | La propuesta A no lleva fotos. Se siguen guardando; `_imagen.html` e `ilustraciones/` quedan sin uso |
| Pestaña Landing → estado de los canales | No | Ninguna página pública muestra «Beta» ni «Próximamente» |

Parcial `templates/public/landing/_imagen.html` (sin uso desde el landing v3, se conserva para volver a usar fotos):
`{% include 'public/landing/_imagen.html' with imagen=landing_imagenes.portada ilustracion='public/landing/ilustraciones/portada.html' prioridad=True sizes='...' %}`.
Con foto pinta `<img>` con `src`, `srcset`, `sizes` (el del include o el del hueco), `width`, `height`, `alt`,
`decoding="async"` y `fetchpriority="high"` o `loading="lazy"`; sin foto incluye la ilustración. Todo se
escapa con el autoescape de Django.

## 4. Seguridad

- Cambiar cualquier cosa (todas las acciones POST salvo `estado_tika`) exige superusuario en perfil
  administrativo (`puede_editar_configuracion`); si no, 403 y la pantalla se ve en solo lectura. En producción
  (2026-11-26) solo el grupo `Administrador` tiene el módulo y sus miembros activos son superusuarios: nadie
  pierde acceso. `estado_tika` con una URL distinta a la guardada también exige poder editar (la respuesta
  devuelve hasta 100 caracteres de lo que contesta esa URL), y el estado se pinta con `textContent`.
- Ninguna ruta de archivo sale del usuario: el hueco se busca en el catálogo, los nombres se generan y el id
  de un testimonio solo hereda la foto si existe entre los guardados.
- Los fragmentos que devuelve el servidor se pintan con `innerHTML` porque ya vienen escapados; los mensajes
  y nombres de archivo del navegador, con `textContent`.

## 4b. Texto legal (términos y privacidad)

- Editor `/seguridad/terminosycondiciones/` (`seguridad/view_configuracion_terminos.py`): guardar exige superusuario en
  perfil administrativo (403 si no; el botón se desactiva). `ConfiguracionTerminosForm` sanea al guardar.
- `seguridad/html_seguro.py` (`sanear_html`, con `nh3`, ya instalado en el venv): lista blanca de etiquetas de texto,
  listas, tablas, `code`, `pre`, `class` (solo nombres de clase válidos) y enlaces `http(s)`, `mailto`, `tel` (con `rel="noopener noreferrer nofollow"`); fuera scripts,
  estilos, iframes, formularios, imágenes y atributos `on*`/`style`. Sin `nh3`, escapa todo.
- `public/view_terminoscondiciones.py` vuelve a sanear al mostrar (cubre lo guardado antes de este cambio, que la
  plantilla del flujo B pinta con `|safe`) y pasa como `fecha` la de `legal_actualizado`; si nunca se registró,
  `Configuracion.fecha_modificacion` (antes era siempre el día de hoy).

Con el texto real (2026-11-26): 12150 caracteres, 11199 tras sanear; se conservan las 117 `class` y los 3 `<code>` y
solo se pierden los 20 `style`. Las clases quedan, pero la página pública solo carga `bootstrap-grid` y no Font
Awesome: los 8 íconos `fa-*` se ven vacíos y las clases de color o texto de Bootstrap no aplican.

## 4c. Fotos de fábrica en la base

`cargar_fotos_de_fabrica()` y `scripts/cargar_fotos_landing.py` registran las 9 fotos de `static/img/public/landing/` como
fotos configuradas por el mismo camino que la pantalla (`subir_imagen`, mismas claves y alt del landing oficial),
con `origen: fabrica` (la tarjeta dice «Foto de fábrica»). Sin `--aplicar` es vista previa; no toca huecos con foto;
`--revertir --aplicar` quita solo las de fábrica.

## 5. Pruebas

La pestaña Colores tiene sus propias pruebas en `seguridad/test_colores_plataforma.py`, con la misma base
cortada: `correr_pruebas.py seguridad.test_colores_plataforma`. Ver `.ai/docs/tema_organizacion.md` §10.

`seguridad/test_configuracion.py` (87 pruebas, sin base: cualquier consulta hace fallar la prueba; filas en
memoria; `MEDIA_ROOT` temporal):

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \
    -m unittest seguridad.test_configuracion -v

Cubren el procesamiento de fotos (tamaños exactos, recorte centrado, sin agrandar, mínimos, SVG, formato
falso o truncado, 8 MB, megapíxeles, transparencia, EXIF, maestra sin metadatos y de 2560 px como máximo,
reemplazo, rollback y quitar), el contexto del landing (valores por defecto, archivo borrado, JSON roto, base
caída, nombres fuera de `landing/`), los enlaces, el guardado del landing (errores sin escritura, canales,
orden y fotos de testimonios, ids inventados, máximo 12), el formulario por pestañas, los permisos (cliente,
administrador sin superusuario, Tika), el parcial `_imagen.html`, el teléfono y `landing_whatsapp`, los destinos del botón de demo, el saneado y la fecha del texto legal y el contexto de las páginas públicas.

## 6. Pendientes y decisiones del dueño

1. Los campos de imagen de Marca (`logo_sistema`, `ico`, etc.) siguen aceptando SVG porque así lo declara el
   modelo; un SVG abierto directamente puede ejecutar script. Quitarlo exige migración.
2. `imagen_landing`, `imagenprincipal` y `titulo` solo los usaba el inicio anterior (`seguridad/index.html`);
   `fondoprincipal`, `email_notificacion` y `dias_nuevo` no se leen en ninguna plantilla. Se conservan.
3. Teléfono (pestaña Contacto): se guarda como número nacional con su 0 (`0991234567`), así sirve a `tel:` en
   `sin_acceso.html`; `landing_whatsapp` deriva `593991234567` al leer. Si el teléfono guardado no cambia, la pestaña
   se guarda aunque no sea de Ecuador. Pendiente del flujo C: `public/base.html` y `base_riz.html` arman
   `+593{{ telefonoempresa }}` y con el 0 quedan `+5930991234567`; deberían usar `landing_whatsapp`.
4. Para editar textos del landing (titulares, planes, FAQ) haría falta otro bloque de datos; no se pidió.
5. Los colores de la plataforma todavía no llegan al landing ni a las pantallas de acceso: usan su propia escala
   cian (`marca_original.css`). La propuesta para llevarlos está en `.ai/docs/tema_organizacion.md` §9.
