---
name: impecable
description: Skill de referencia para cualquier trabajo de UI en fastchat (rediseño, pulido, auditoría, landing). Usar antes de tocar plantillas o CSS.
---

# Impecable (UI de fastchat)

Adaptada de MoAI el 2026-11-26. MoAI no la incluye: la fuente es pbakaus/impeccable v4.6 (copia en /home/backcalendar/backcalendar/.claude/skills/impeccable). Se tomó el método y el piso de oficio, sin el binario ni los subagentes.

## Reglas del repo (mandan sobre la skill)
- Django 4.2 + Bootstrap 5 + jQuery. Layouts: `base.html` (interno), `base_chat.html` (chat), `templates/public/landing/baselanding.html` (público, con `/static/css/public/landing.css`).
- Sin `<style>` en plantillas: CSS en `static/css/<app>/`, rutas absolutas `/static/...`, `?vX.Y` subido en cada cambio. Sin comentarios en plantillas/CSS/JS. Copy en español.
- Dirección decidida: un solo archivo de tokens (marca / acción / texto), contraste AA, un layout base compartido, color de marca opcional por empresa, sin degradados decorativos.
- Seguridad: todo lo que se pinte con `innerHTML` se escapa; vistas con id de sesión usan `permisos_sesion.sesion_propia`; estado entre procesos en `whatsapp/estado_compartido.py`.

## Método
1. Modo por superficie: Persuadir (landing, precios), Operar (panel, inbox, admin), Leer (docs). El brief manda.
2. Refinar conserva la estética actual; rediseñar la reemplaza. Nunca pulir algo que se va a descartar.
3. Antes de editar: plan de tokens (roles de color, 2 roles tipográficos, escala de espacio base 4), luego criticarlo contra el "look por defecto de IA" (crema + serif + terracota, casi negro + neón, filetes editoriales + mono, neobrutalismo).
4. Revisar el resultado renderizado a 390 y 1440 px (y 1280-1600), máximo 2 rondas.

## Piso de oficio (verificar)
- Contraste: texto ≥ 4.5:1, texto grande y controles/iconos/foco ≥ 3:1; nunca el color como única señal.
- Tipografía: cuerpo ≥ 16px, medida 65-75ch, display ≤ 6rem, tracking ≥ -0.03em; cargar solo los pesos usados.
- Espacio: grupos juntos, separación generosa, más aire encima de un título que debajo; `gap` entre hermanos; orden del DOM = orden visual.
- Estados: hover, focus visible, disabled, cargando, error, vacío. Objetivos táctiles ≥ 44×44.
- Movimiento: un solo momento, ease-out, solo transform/opacity, respetar `prefers-reduced-motion` (sin anularlo global).
- Copy: botones con verbo de su acción ("Guardar cambios"); errores dicen el problema y la salida.
- Rendimiento: LCP < 2.5 s, INP < 200 ms, CLS < 0.1.

## Prohibido
Eyebrow/kicker sobre un título; grillas de tarjetas idénticas icono+título+texto; tarjetas anidadas; numeración 01/02/03; texto con degradado, vidrio o blur decorativo; borde lateral de color > 1px; "ghost card" (borde 1px + sombra ancha); radio de tarjeta fuera de 12-16px; emoji o ✓ como iconos (usar Font Awesome del proyecto); métricas o testimonios inventados; modales innecesarios.

## Auditoría rápida (0-4 cada una, total /20)
Accesibilidad, rendimiento, tematización (todo sale de tokens), responsive, integridad (sin estilos sueltos ni `!important` nuevos). Hallazgos P0-P3 con `archivo:línea`.

## Checklist: restyle de la landing
- Archivos: `templates/public/landing/baselanding.html`, `landing.html`, `acercade.html`, `quienessomos.html`, `templates/public/terminosycondiciones.html`; CSS `static/css/public/landing.css` (subir `?v1.9`).
- Primero los tokens: crear `static/css/core/tokens.css` (`--fc-brand`, `--fc-brand-contraste`, `--fc-accion`, `--fc-accion-hover`, `--fc-texto`, `--fc-texto-suave`, `--fc-superficie`, `--fc-lienzo`, `--fc-borde`, `--fc-foco`, `--fc-exito/-aviso/-error/-info`, radios, sombras, escala de espacio) y mapear sobre ellos los `--green-*`, `--ink-*`, `--purple-*` de `landing.css` antes de cambiar nada visual. Marca por empresa: hoja propia que redefine `--fc-brand`, nunca inline.
- Corregir contra el piso: `class="eyebrow"` (landing.html:8), `✓` como icono, fuentes por defecto (Inter/Plus Jakarta Sans cargadas en baselanding).
- No cambiar: URLs y anclas (`/login/`, `/register/`, `/#cta`, `#canales`, `#features`, `#pipeline`, `#panel`, `#comparativa`, `#precios`, `#faq`, `/privacidad/`, `/terminosycondiciones/`, `/acercade/`, `/quienes-somos/`), los radios `journey-tab`, el flujo de login (`seguridad/login.html` y `sigin.html`: campos `usuario`, `password`, `next`) y registro (`email`, `documento`, `first_name`, `last_name`, `ciudad`, `telefono`, `terminoscondiciones`).
- Pendiente de decidir con el dueño: "Hablar por WhatsApp" apunta a `/login/` (landing.html:757); `quienessomos.html` usa `{% static %}`.
- Estudio comparativo con MoAI y primeros 10 cambios: `.ai/docs/diseno_moai.md`.
