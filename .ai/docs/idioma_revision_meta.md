# Español / English para la revisión de Meta

Pedido del dueño (02/12/2026) para la App Review de Meta: un selector **Español / English** y la traducción solo de las
pantallas que salen en los videos. El resto del sistema sigue en español y el español no cambia: los `msgid` son el
texto español de siempre.

## Cómo funciona (sin LocaleMiddleware ni cambios en `settings.py`)
- `seguridad/idioma.py`: cookie `idioma` (`es`|`en`, un año, HttpOnly, SameSite Lax). El decorador `con_idioma` corre la
  vista con `translation.override('en')` solo si la cookie es `en` (renderiza dentro del override si la respuesta es
  diferida), marca `request.selector_idioma` para que la plantilla pinte el selector y agrega `Vary: Cookie`. Sin cookie,
  o con `es`, la vista corre igual que antes. `cambiar_idioma_view` (`/idioma/<es|en>/`) pone la cookie y vuelve a
  `next` o al Referer con `seguridad.redireccion.url_interna` (nunca fuera del sitio); un código desconocido es 404.
- `seguridad/templatetags/idioma.py`: filtro `traducir` (textos que llegan de la vista o de la base: títulos, menú,
  estados, nombres de red), `{% textos_idioma %}` (JSON con los textos de JavaScript traducidos, vacío en español, y la
  función `fcT('texto')`) y `{% idioma_html %}` para `<html lang>`.
- Selector: `templates/seguridad/_selector_idioma.html` + `static/css/core/selector_idioma.css`: dropdown de Bootstrap 5
  con un botón gris relleno (globo y ES/EN) y la lista Español / English con el activo marcado; en las páginas públicas
  también; en celular, dentro del menú del avatar (`lista=True`).
- Catálogos: `<app>/locale/en/LC_MESSAGES/django.po` y `.mo` en seguridad, public, whatsapp, facebook, instagram y pwa.
  Las plantillas de `/templates` de la raíz usan el catálogo de la app más cercana (`templates/public` → public,
  `templates/whatsapp` → whatsapp, las bases → seguridad); Django une todos los catálogos, así que un msgid sirve en
  cualquier plantilla. El `.mo` se compila con babel (`read_po` / `write_mo`), sin `manage.py`.
- `TEXTOS_JS` en `seguridad/idioma.py`: los textos que se dibujan desde JavaScript (`fcT(...)` en `auth.js`,
  `sesiones.js`, `comentarios_ventana.js`, `planificador.js`, `tour_guiado.js`). Los textos de JS dentro de una plantilla
  usan `{{ _("...")|escapejs }}`.

## Pantallas con selector
Inicio de sesión (`/login/`), Conexiones (`/whatsapp/sesiones/`, `/facebook/sesiones/`, `/instagram/sesiones/`,
"Conectar con Facebook" `/facebook/oauth/*`), bandeja de mensajes (`/conversaciones/...`), bandeja de comentarios
(`/comentarios/...`), publicaciones (`/publicaciones/...`), Planificador (`/publicaciones/planificador/`), Resultados por
red (`/publicaciones/resultados/`), Cuentas publicitarias (`/whatsapp/campanas/cuentas-publicitarias/`), Plantillas de WhatsApp (`/whatsapp/plantillas/`), eliminación de datos
(`/eliminacion-de-datos/`, y el estado de la solicitud sin selector para no repetir el código en la página), privacidad
y términos.

## Qué no se traduce
Fechas y números, textos que vienen de la base (nombres de cuentas, la política de privacidad propia guardada en
Configuración y los términos), mensajes que devuelve Meta y textos armados en Python con datos (por ejemplo "hace 5
min", frases del semáforo del Planificador, resultados de la verificación de una cuenta). Excepción: en "Esto es lo que
pasará" la línea de la hora con la tolerancia y la del video se traducen enteras (una frase no mezcla idiomas). Modales
de administración (token manual, QR de Baileys, mensaje de prueba) siguen en español.

## Agregar un texto
Envolverlo en `{% trans %}` / `{% blocktrans trimmed %}` (o `fcT` / `_()` en JS), agregar el msgid y su traducción al
`.po` de la app y recompilar el `.mo`. Pruebas: `seguridad/test_idioma.py`.

## Solo español (2026-12-05)

Pedido del dueño: "ahora solo español para todo; solo lo usábamos para los videos para que Facebook nos autorice".
`seguridad/idioma.MULTIDIOMA = False`: `idioma_pedido` devuelve siempre `es` (aunque la cookie diga `en`) y `con_idioma`
deja `request.selector_idioma` en False, así el selector no sale en ninguna pantalla. Los catálogos y `TEXTOS_JS` se
mantienen. Para grabar videos de revisión en inglés ya no hace falta encenderlo: ver § Inglés solo para quien graba.
Las pruebas de `seguridad/test_idioma.py` lo encienden en `setUpModule`.

## Inglés solo para quien graba (2026-12-07, lote `cumplimiento_redes`)

Google pide el video de verificación de `youtube.force-ssl` en inglés. Sin cambiar lo que ven los clientes,
`ingles_permitido(request)` deja pasar la cookie `idioma=en` aunque `MULTIDIOMA` siga en False a: un superusuario, o un
usuario del grupo `GRUPO_REVISION` («Revisión de apps», se crea y se asigna en el admin de Django; el resultado se
guarda en la petición y solo se consulta si la cookie es `en`). Con la cookie en `en`, `con_idioma` muestra el selector
para volver al español. Los demás siguen en español y sin selector, y sin consulta extra a la base.
Para grabar: iniciar sesión con ese usuario, abrir `/idioma/en/` (vuelve a la página de origen) y, al terminar,
`/idioma/es/`. Pantallas traducidas en este lote (catálogo `whatsapp`, y `public` para el bloque fijo de las páginas
legales): subir video de YouTube, publicar en LinkedIn y elegir página, comentarios de YouTube y LinkedIn, cuentas OAuth
y su botón «Conectar», el aviso de vencimiento y el de permisos de la tarjeta, el aviso de 30 días de Resultados (solo con
`youtube.retencion.BORRAR_CIFRAS_ANTIGUAS` encendida) y los mensajes de esas vistas (incluidos los `ErrorRed` constantes como `RECONECTAR`). Sus vistas de
`youtube/` y `linkedin/` llevan `@con_idioma`. Los `.mo` se compilan en el script de aplicación con `compilar_mo.py`.
