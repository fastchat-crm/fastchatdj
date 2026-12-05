---
name: frontend-design
description: Fijar la dirección visual de una pantalla nueva o rediseñada en fastchat antes de escribir CSS. Usar junto con impecable.
---

# Dirección visual (frontend-design)

Adaptada de MoAI el 2026-11-26 (origen: anthropics/frontend-design).

## Reglas del repo (mandan sobre la skill)
- Django 4.2 + Bootstrap 5 + jQuery. Layouts: `base.html` (interno), `base_chat.html` (chat), `templates/public/landing/baselanding.html` (público, con `/static/css/public/landing.css`).
- Sin `<style>` en plantillas: CSS en `static/css/<app>/`, rutas absolutas `/static/...`, `?vX.Y` subido en cada cambio. Sin comentarios en plantillas/CSS/JS. Copy en español.
- Dirección decidida: un solo archivo de tokens (marca / acción / texto), contraste AA, un layout base compartido, color de marca opcional por empresa, sin degradados decorativos. Excepción (decisión del dueño, 27-nov-2026): el botón primario lleva un degradado sutil (`static/css/core/componentes.css`); el resto de la regla sigue vigente.
- Seguridad: todo lo que se pinte con `innerHTML` se escapa; vistas con id de sesión usan `permisos_sesion.sesion_propia`; estado entre procesos en `whatsapp/estado_compartido.py`.

## Pasos
1. Fijar sujeto, audiencia y la única tarea de la pantalla; el primer bloque visible dice la idea principal.
2. Plan de tokens sobre `static/css/core/tokens.css`: 4-6 roles de color, 2 roles tipográficos, layout con la grilla de Bootstrap (`row`/`col-*`), un único rasgo distintivo.
3. Criticar el plan contra el look genérico y ser audaz en un solo lugar.
4. Base obligatoria: responsive, foco visible, movimiento reducido respetado.
5. Copy: voz activa, el mismo verbo en todo el flujo, errores sin disculpas, estados vacíos que invitan a actuar.
