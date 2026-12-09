# Landing pública (MensajerIA)

Versión 3 «Esencial» del 2026-12-05 (propuesta A aprobada por el dueño: «me gusta el landing que presentaste, vamos con eso»). Reemplaza la v2 cálida con fotos e ilustraciones. Maquetas aprobadas: `a.html` y `login1.html` del estudio (capturas `a_escritorio.png`, `a_celular.png`, `login1_*.png`). Las seis redes (WhatsApp, Instagram, Facebook, TikTok, LinkedIn y YouTube) se presentan como integradas en todas las páginas públicas.

## Archivos

| Archivo | Qué hace |
|---|---|
| `templates/public/landing/baselanding.html` | Shell público: `bootstrap-grid`, `landing_esencial.css?v1.0`, `landing.js?v1.3`, sprite de iconos, barra superior de contacto (solo lo configurado), cabecera (Redes, Funciones, Planes, Preguntas, «Ingresar» y botón principal) y pie (Producto, Legal, Contacto). Sin Google Fonts ni selector de idioma. |
| `templates/public/landing/landing.html` | Portada con bandeja, «Todo en un solo lugar» con las seis redes, tres beneficios alternados con maquetas, planes compactos, testimonios opcionales, preguntas (4) con banda final y pie. |
| `templates/public/landing/_demo_bandeja.html`, `_demo_conversacion.html`, `_demo_planificador.html`, `_demo_pipeline.html`, `_demo_avatar.html` | Maquetas del producto en HTML/CSS con datos genéricos de «Café Aurora». Cada una es `role="img"` con un `aria-label` que la resume; los iconos van `aria-hidden`. |
| `templates/public/landing/_meta.html` | `description`, `canonical`, Open Graph y Twitter. |
| `templates/public/landing/_iconos.html` | Sprite (Font Awesome Free 6.6.0 más trazos propios: teléfono, correo, ubicación, buscar, clip, calendario, más, usuario, menú). |
| `templates/public/landing/_boton_principal.html` | Botón principal: «Solicitar demo» hacia `landing_demo_url` si está configurado; si no, «Crear cuenta» hacia `/register/`. Es el único botón de llamada a la acción (cabecera, portada, los tres planes y la banda final). |
| `templates/public/landing/acercade.html`, `quienessomos.html`, `templates/public/terminosycondiciones.html`, `eliminacion_datos.html`, `eliminacion_estado.html` | Páginas que heredan el shell; usan `.legal`, `.legal-title`, `.legal-updated` y `.legal-card` de `landing_esencial.css`. |
| `static/css/public/landing_esencial.css` | Todo el estilo público: Poppins (400-700) y JetBrains Mono (400/700, para cifras) servidas desde `static/fonts/`, paleta navy/turquesa/verde, maquetas, páginas legales, responsive 390/768/1440 y `prefers-reduced-motion`. |
| `static/js/public/landing.js` | Menú móvil (por debajo de 992 px) y bloque de color si una foto configurada no carga. |
| `static/img/public/mensajeria_marca_agua.webp` | Silueta blanca del logo (19 KB) para la marca de agua de la portada, la banda final y el panel de acceso. |
| `static/fonts/JetBrainsMono/` | JetBrains Mono Regular y Bold con su licencia OFL. |

Sin uso desde este lote (se conservan para no romper otros lotes; se pueden borrar tras desplegar): `static/css/public/landing_v2.css`, `landing.css`, `landing_atractivo.css`, `marca_original.css`, `_imagen.html` y `ilustraciones/`. Se borraron `_chip_canal.html` y `static/img/public/acceso_fondo_redes.svg`.

## Contexto (contrato con el flujo de Configuración)

Las vistas públicas añaden `contexto_landing()` (`seguridad/landing_config.py`). Las plantillas toleran que falte cualquier clave.

| Clave | Uso en la plantilla | Si falta |
|---|---|---|
| `landing_demo_url` | Configurado si no está vacío y es distinto de `/register/`: los 6 botones dicen «Solicitar demo» y la banda final dice «Agenda una demo y te mostramos cómo se conectan tus redes en el panel.» | «Crear cuenta» → `/register/`; la banda dice «Crea tu cuenta y te ayudamos a conectar la primera.» |
| `confi.direccion`, `confi.telefono`, `confi.email` | Barra superior: cada dato aparece solo si está configurado (en celular solo queda «Soporte por WhatsApp»). El correo también va al pie. | Si no hay ningún dato ni WhatsApp, la barra no se pinta. |
| `landing_whatsapp` | «Soporte por WhatsApp» en la barra y el pie; «Escríbenos» en la banda final (con correo como respaldo si no hay WhatsApp). | No se muestra. |
| `testimonios` | Bloque «Lo que cuentan quienes ya lo usan.» entre Planes y Preguntas. | El bloque no aparece. |
| `landing_imagenes` | Ya no se usa: la propuesta A no lleva fotos. La pestaña Landing las sigue guardando. | — |
| `landing_canales` | Ya no se usa: las seis redes se presentan como integradas, sin «Beta» ni «Próximamente», en el landing, Acerca de y Quiénes somos. | — |

## Dirección visual

- Navy `#1b2a41` (portada, banda final, panel de acceso) y `#13203a` (barra superior y pie). Turquesa `#5bc8d4` solo sobre navy; sobre blanco el turquesa de texto es `#137a86` (5,05:1). Verde `#6cc04a` con texto navy (6,38:1) en el botón principal. Botones en píldora y rellenos; el secundario es gris (`#edf0f4`).
- Poppins para todo; JetBrains Mono solo para horas, cantidades y montos de las maquetas y el teléfono.
- Marca de agua del logo al 3,5 % en la portada, la banda final y el panel de acceso.
- Una sola `h1` por página; antetítulos pequeños en las secciones aprobadas (bandeja, planificador, pipeline, planes y preguntas).

## Veracidad: qué se promete y dónde está en el código

| Promesa en la página | Evidencia | Cómo se dice |
|---|---|---|
| Mismo panel, una bandeja por canal y pipeline común | Inbox por canal y por sesión (`whatsapp/view_conversaciones.py:422-424`, `:462-464`); los comentarios tienen su bandeja; el pipeline es multicanal | La v3 dice «una sola bandeja» y «Bandeja unificada», como la maqueta aprobada. Pendiente de confirmar con el dueño: la bandeja real se filtra por red y por cuenta. |
| Anuncio de origen del chat | `_referral` solo desde la API oficial (`meta_webhook_view.py:554`) y desde Instagram/Messenger (`meta_social_webhook_view.py:396`), guardado al crear la conversación (`procesar_mensaje.py:260-285`). En `campaign_id` se guarda el ID del anuncio | «Con la API oficial… el anuncio que lo originó». No se dice «campaña» ni se habla de QR junto a esto. |
| Conversaciones, leads y clientes por anuncio (tarjeta «Un reporte de lo que trae cada anuncio» y perfil de pauta) | `view_analytics.py:218` cuenta conversaciones, leads y clientes por anuncio; nadie lee el gasto | «Con la API oficial», sin «ROI». |
| Reporte de cada campaña que envías | Pestaña «Campañas del sistema» (`funciones_campanas_reporte.py:127`) | Solo campañas enviadas desde MensajerIA. |
| Venta reportada a Meta | `Purchase` al marcar «ganado» (`view_pipeline.py:167` → `meta/capi.py:188`); exige píxel | «Con la API oficial y tu píxel conectado». |
| Webhooks de automatizaciones | `automatizacion/motor.py:234` con los eventos contacto creado, conversación iniciada o finalizada, etiqueta agregada, cita creada o cumplida y oportunidad ganada | Sin «firmados». Los webhooks salientes (`webhooks_salientes.py:44`) no tienen llamadores y no se mencionan. |
| Integraciones | La API v1 tiene una sola llave global (`api_rest.py:51`) | No se ofrece la API: «nuestro equipo conecta MensajerIA con tu CRM, ERP o e-commerce». |
| LinkedIn | Integrada (lotes de LinkedIn y YouTube, dic. 2026); pedido del dueño: presentar las seis redes como integradas | Nombrada junto a las otras cinco, sin etiquetas de estado. |
| YouTube | Igual que LinkedIn | Nombrada junto a las otras cinco, sin etiquetas de estado. |
| Crear cuenta | Una cuenta recién registrada no entra al panel hasta que el equipo la habilita | «para solicitar acceso; nuestro equipo la revisa y te habilita el panel». Nada promete acceso inmediato. |
| Maquetas de «Café Aurora» | Datos genéricos, no son clientes | Sin logos, testimonios ni cifras de clientes reales. El chip «Anuncio» y «Borrador de la IA · revisa antes de enviar» reflejan funciones reales. |

Las demás afirmaciones (IA entrenable, flujos, secuencias, enlaces con QR, horarios, agenda, asignación por carga, plantillas con IA, ventana de 24 h, transcripción, trazas y costo de IA) tienen código, según la revisión. Afirmaciones comerciales que confirma el dueño: demo de 15 minutos y onboarding (solo con destino de demo), «sin plan gratuito» (solo con destino de demo), límites de planes, SLA, soporte, desarrollo a medida, «opera 24/7», la columna de competidores y los derechos de las fotos que se suban.

## Accesibilidad e interacción

- Menú: `<button>` con `aria-controls` y `aria-expanded`. Al abrir, el foco pasa al primer enlace; Esc cierra y devuelve el foco; tocar un enlace o fuera cierra; si el foco sale del menú con Tab o Shift+Tab, se cierra para no dejar elementos tapados. Sin JavaScript, los enlaces se muestran como lista bajo el logo.
- Cabecera según sesión: con sesión, «Ir al panel»; sin sesión, «Ingresar» y el botón principal. En celular «Ingresar» pasa al menú.
- Enlace «Saltar al contenido», anillo de foco de 3 px (`#137a86` sobre claro, `#5bc8d4` sobre navy), objetivos táctiles de 44 px o más, un `h1` por página, `prefers-reduced-motion` respetado (sin scroll suave ni transiciones). Pruebas: `public/test_landing_esencial.py`.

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
