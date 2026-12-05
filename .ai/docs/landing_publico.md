# Landing pública (MensajerIA)

Versión 2 del 2026-11-26. El dueño rechazó la v1 ("feo") y pidió que se pareciera a Lienzo Creativo, otro producto suyo: cálida, humana y con imágenes. Las imágenes y varios datos se configuran desde Configuración (perfil administrativo, flujo de Configuración). Lo que se ve por defecto son ilustraciones hechas con código. Público: comunicadores, equipos de marketing, agencias y equipos de pauta.

## Archivos

| Archivo | Qué hace |
|---|---|
| `templates/public/landing/baselanding.html` | Shell público: Manrope, `bootstrap-grid`, `core/tokens.css?v1.0`, `landing_v2.css?v1.0`, `landing.js?v1.2`, sprite de iconos, cabecera con menú y pie en columnas. Marca `html.js` con una línea en `<head>`. |
| `templates/public/landing/_meta.html` | `description`, `canonical`, Open Graph y Twitter (`summary_large_image` con `compartir.jpg`). |
| `templates/public/landing/_iconos.html` | Sprite de iconos (18 `<symbol>` de Font Awesome Free 6.6.0). |
| `templates/public/landing/_boton_principal.html` | Botón principal: «Solicitar demo» hacia `landing_demo_url` si está configurado; si no, «Crear cuenta» hacia `/register/`. |
| `templates/public/landing/_chip_canal.html` | Etiqueta de un canal en la franja, según `landing_canales`. |
| `templates/public/landing/_imagen.html` | Del flujo de Configuración: pinta la foto configurada o, si no hay, la ilustración. |
| `templates/public/landing/ilustraciones/_base.html` y `*.html` | Piezas comunes y las 9 escenas (una por hueco). |
| `templates/public/landing/landing.html`, `acercade.html`, `quienessomos.html`, `templates/public/terminosycondiciones.html` | Páginas. |
| `static/css/public/landing_v2.css` | Todo el estilo nuevo. Solo `var(--fc-*)`, sin colores literales. |
| `static/css/public/landing.css` | El CSS viejo, intacto: igual al de producción. No lo usa ninguna plantilla nueva; se borra después del despliegue. |
| `static/js/public/landing.js` | Menú móvil y bloque de color si una foto configurada no carga. |
| `static/img/public/landing/compartir.jpg`, `static/img/public/mensajeria_logo_96.png` | Imagen para compartir (1200×630, renderizada con Playwright desde HTML propio) y logo de 7 KB. |

## Contexto (contrato con el flujo de Configuración)

Las cuatro vistas públicas añaden `contexto_landing()` (`seguridad/landing_config.py`): `public/view_landing.py`, `view_acerade.py`, `view_quienessomos.py` y `view_terminoscondiciones.py` (esta también atiende `/privacidad/`). Las plantillas toleran que falte cualquier clave y, si falta, aplican el valor por defecto.

| Clave | Forma | Uso en la plantilla | Si falta |
|---|---|---|---|
| `landing_imagenes.<clave>` | `None` o `{src, srcset, ancho, alto, alt, sizes}`. Claves: `portada`, `ejemplo_campana`, `ejemplo_comentario`, `ejemplo_pipeline`, `ejemplo_reporte`, `para_comunicadores`, `para_marketing`, `para_agencias`, `para_pauta` | `{% include 'public/landing/_imagen.html' with imagen=landing_imagenes.<clave> ilustracion='public/landing/ilustraciones/<clave>.html' sizes='…' %}`, con `prioridad=True` solo en la portada | Se ve la ilustración. |
| Proporción y anchos | portada 4:5 (1280/640), ejemplos 4:3 (1200/600), perfiles 4:5 (960/480), WebP recortado al centro | `.foto` reserva la proporción con `aspect-ratio` | — |
| `sizes` | portada `(min-width: 1400px) 520px, (min-width: 992px) 40vw, 90vw`; ejemplos `(min-width: 1400px) 620px, (min-width: 768px) 46vw, 92vw`; perfiles `(min-width: 1400px) 300px, (min-width: 992px) 23vw, 46vw` | Se pasa explícito | — |
| `landing_demo_url` | Destino ya armado: un enlace validado (https, http, tel, mailto o ruta interna), el WhatsApp de la empresa (`wa.me` con mensaje) o su correo (`mailto` con asunto). Por defecto «», y también «» si falta el dato elegido o no es válido | Se considera configurado si no está vacío y es distinto de `/register/`. Así los 6 botones principales y los textos de demo de la banda final y de planes dicen «Solicitar demo». | «Crear cuenta» → `/register/`. No se promete demo en ningún texto; la banda final dice «Solicita tu acceso a MensajerIA. Crea tu cuenta para solicitar acceso. Nuestro equipo la revisa y te habilita el panel.» |
| `landing_whatsapp` | Solo dígitos listos para `wa.me` (los normaliza el flujo de Configuración), o «» | Botón secundario «Hablar por WhatsApp» en la banda final y línea en Quiénes somos | No se muestra. |
| `confi.email` | Llega por `addData` | Botón secundario «Escribir por correo» y línea en Quiénes somos | No se muestra. |
| `landing_canales.<canal>` | `{estado: disponible|beta|proximamente, etiqueta}` para `whatsapp`, `instagram`, `messenger`, `tiktok`, `linkedin`, `meta_ads` | Chips de la franja (`chip-<estado>`). TikTok condiciona la nota de portada, la FAQ de canales, la fila de la comparativa, Acerca de y Quiénes somos; LinkedIn condiciona su línea en la FAQ. | TikTok «Beta», LinkedIn «Próximamente», el resto sin etiqueta. |
| `testimonios` | Lista de `{texto, nombre, cargo, empresa, foto}` con `foto` como URL o «» | Bloque «Lo que cuentan quienes ya lo usan», antes de Planes | El bloque no aparece. |

Los textos dan por hecho que WhatsApp, Instagram y Messenger están disponibles; solo TikTok y LinkedIn son condicionales.

## Dirección visual

- Hermana de Lienzo, no clon: imagen protagonista junto al titular, etiquetas pequeñas con punto, tarjetas grandes con imagen, panel claro con pasos, tarjetas «Ejemplo», banda final turquesa, mucho aire y esquinas redondeadas. Lo propio: la imagen de portada tiene forma de burbuja de chat y lleva dos tarjetas de producto flotando encima.
- Excepción a la skill `impecable`, por preferencia expresa del dueño: en la landing se permiten las etiquetas pequeñas de sección (`.etiqueta`, usadas con moderación en 4 secciones) y la numeración 01/02/03 del panel de pasos (lista `<ol>`, con el número visible oculto al lector).
- Tipografía: una sola familia, Manrope variable 400-800, con respaldos locales de `size-adjust` medido para que el cambio de fuente no mueva el diseño.
- Titular: cada frase es un bloque (`.titulo-frase`) y el tamaño es `10.4cqi` de la columna (`container-type: inline-size`), con respaldo en `vw` y topes de 3,75 rem (celular y tablet) y 4,375 rem (escritorio). Así «Del anuncio al chat.» y «Del chat a la venta.» ocupan una línea cada una; probado de 320 a 1920 px.
- Color: solo tokens. Las ilustraciones usan `--il-*`, derivadas de `--fc-accion`, `--fc-marca`, `--fc-texto` y un tono cálido (arena, durazno y caramelo) mezclado desde `--fc-aviso`. Los tonos de piel salen de `--fc-aviso`, `--fc-aviso-suave` y `--fc-aviso-texto`.

## Ilustraciones y fotos

- 9 escenas SVG en línea con `role="img"` y `aria-label`, hechas con las mismas piezas: busto, expresiones, peinados, celular, laptop, taza y planta. Personajes `pj-a` a `pj-f`. Solo la portada y los ejemplos llevan texto real (15-19 unidades: 11-14 px en celular). Peso: HTML de 92 KB, 17,8 KB con gzip; ninguna petición de imagen.
- Para usar fotos, se suben desde Configuración: el parcial las pinta en el mismo hueco y con la misma proporción, sin tocar plantillas. Los pedidos de foto (prompt, `alt`, tamaños) siguen en `/home/fastchat/staging_diseno/imagenes_landing/prompts.json`. Probado con fotos de relleno: CLS ≤ 0,0008 y LCP de la portada 1,7 s en celular con red lenta.

## Veracidad: qué se promete y dónde está en el código

| Promesa en la página | Evidencia | Cómo se dice |
|---|---|---|
| Mismo panel, una bandeja por canal y pipeline común | Inbox por canal y por sesión (`whatsapp/view_conversaciones.py:422-424`, `:462-464`); los comentarios tienen su bandeja; el pipeline es multicanal | Nunca «bandeja única». |
| Anuncio de origen del chat | `_referral` solo desde la API oficial (`meta_webhook_view.py:554`) y desde Instagram/Messenger (`meta_social_webhook_view.py:396`), guardado al crear la conversación (`procesar_mensaje.py:260-285`). En `campaign_id` se guarda el ID del anuncio | «Con la API oficial… el anuncio que lo originó». No se dice «campaña» ni se habla de QR junto a esto. |
| Conversaciones, leads y clientes por anuncio (tarjeta «Un reporte de lo que trae cada anuncio» y perfil de pauta) | `view_analytics.py:218` cuenta conversaciones, leads y clientes por anuncio; nadie lee el gasto | «Con la API oficial», sin «ROI». |
| Reporte de cada campaña que envías | Pestaña «Campañas del sistema» (`funciones_campanas_reporte.py:127`) | Solo campañas enviadas desde MensajerIA. |
| Venta reportada a Meta | `Purchase` al marcar «ganado» (`view_pipeline.py:167` → `meta/capi.py:188`); exige píxel | «Con la API oficial y tu píxel conectado». |
| Webhooks de automatizaciones | `automatizacion/motor.py:234` con los eventos contacto creado, conversación iniciada o finalizada, etiqueta agregada, cita creada o cumplida y oportunidad ganada | Sin «firmados». Los webhooks salientes (`webhooks_salientes.py:44`) no tienen llamadores y no se mencionan. |
| Integraciones | La API v1 tiene una sola llave global (`api_rest.py:51`) | No se ofrece la API: «nuestro equipo conecta MensajerIA con tu CRM, ERP o e-commerce». |
| LinkedIn | Sin integración; el dueño la confirmó como próxima | Solo la etiqueta «Próximamente» y «todavía no está disponible». |
| YouTube | Sin integración; pedido del dueño 2026-11-26 | Ítem `#i-youtube` en la franja con `landing_canales.youtube` (por defecto «Próximamente») y en la FAQ junto a LinkedIn («LinkedIn y YouTube todavía no están disponibles»). |
| Crear cuenta | Una cuenta recién registrada no entra al panel hasta que el equipo la habilita | «para solicitar acceso; nuestro equipo la revisa y te habilita el panel». Nada promete acceso inmediato. |
| Maqueta de la bandeja | El producto muestra la insignia de anuncio en el chat | Solo el chip «Anuncio» en el chat abierto; sin chips de «Enlace QR» ni «Campaña». |

Las demás afirmaciones (IA entrenable, flujos, secuencias, enlaces con QR, horarios, agenda, asignación por carga, plantillas con IA, ventana de 24 h, transcripción, trazas y costo de IA) tienen código, según la revisión. Afirmaciones comerciales que confirma el dueño: demo de 15 minutos y onboarding (solo con destino de demo), «sin plan gratuito» (solo con destino de demo), límites de planes, SLA, soporte, desarrollo a medida, «opera 24/7», la columna de competidores y los derechos de las fotos que se suban.

## Accesibilidad e interacción

- Menú: `<button>` con `aria-controls` y `aria-expanded`. Al abrir, el foco pasa al primer enlace; Esc cierra y devuelve el foco; tocar un enlace o fuera cierra; si el foco sale del menú con Tab o Shift+Tab, se cierra para no dejar elementos tapados. Sin JavaScript, los enlaces se muestran como lista bajo el logo.
- Cabecera según sesión: con sesión, «Ir al panel»; sin sesión, «Iniciar sesión» y el botón principal.
- Enlace «Saltar al contenido», anillo de foco de 3 px, objetivos táctiles de 44 px o más, un `h1` por página, `prefers-reduced-motion` respetado. La etiqueta pequeña usa `--fc-accion-hover` para pasar de 4,5:1 con margen.

## Despliegue (orden obligatorio, según la revisión)

nginx sirve `/static/` sin caché e ignora `?v`, y los workers de gunicorn se reciclan solos y leen las plantillas del disco.
1. Copiar lo aditivo: `tokens.css` tal como se probó, `landing_v2.css`, `landing.js`, `mensajeria_logo_96.png` y `static/img/public/landing/`.
2. Copiar las plantillas (incluido `_imagen.html` y `seguridad/landing_config.py` del flujo de Configuración) y enviar HUP a gunicorn en el mismo paso, con permiso del dueño.
3. Borrar `landing.css` cuando ninguna página lo pida.

## Pendientes del dueño

- El texto legal de `Configuracion.terminosycondiciones` trae su propio `h1`, salta niveles y muestra un `{% now "Y" %}` literal. Ya se sanea con la lista blanca de `nh3` (`seguridad/html_seguro.py`) antes del `|safe`, y «Última actualización» muestra la fecha de su última edición (`fecha_legal()`) o, si nunca se registró, la de modificación de la configuración.
- El favicon de Configuración pesa 334 KB. nginx no comprime CSS ni JS (`gzip_types` comentado).
- `templates/public/quienessomos.html` no lo usa ninguna vista (se le quitó `{% static %}`).

## Verificación

Capturas en `/home/fastchat/staging_diseno/capturas/flujo_b/v2/`. Con Playwright: 5 páginas × 390/768/1440 sin scroll horizontal ni errores de consola; teclado del menú, pestañas y FAQ; cabecera con y sin sesión; contraste sin fallos (el texto SVG, calculado aparte: mínimo 4,89:1); LCP 2,0-2,2 s y CLS 0 con red lenta en celular. Las ramas de configuración (demo, canales, WhatsApp, correo, fotos y testimonios) se probaron renderizando las plantillas con contextos simulados.

## Acceso

Login, registro, recuperación y cambio de clave usan este mismo shell a través de `templates/public/seguridad/base_auth.html`, con su propia hoja `static/css/public/auth.css` (no depende de las clases de `landing*.css`). Contrato de cada formulario, copy, peso antes y después y verificación: `.ai/docs/acceso_publico.md`.
