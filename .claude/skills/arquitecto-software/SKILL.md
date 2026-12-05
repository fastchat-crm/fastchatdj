---
name: arquitecto-software
description: Diseñar un cambio grande en fastchat (módulo, integración, refactor) antes de programar: descubrimiento, diseño, plan y documentación.
---

# Arquitecto de software

Adaptada de MoAI el 2026-11-26.

## Reglas del repo (mandan sobre la skill)
- Django 4.2 + Bootstrap 5 + jQuery. Layouts: `base.html` (interno), `base_chat.html` (chat), `templates/public/landing/baselanding.html` (público, con `/static/css/public/landing.css`).
- Sin `<style>` en plantillas: CSS en `static/css/<app>/`, rutas absolutas `/static/...`, `?vX.Y` subido en cada cambio. Sin comentarios en plantillas/CSS/JS. Copy en español.
- Dirección decidida: un solo archivo de tokens (marca / acción / texto), contraste AA, un layout base compartido, color de marca opcional por empresa, sin degradados decorativos. Excepción (decisión del dueño, 27-nov-2026): el botón primario lleva un degradado sutil (`static/css/core/componentes.css`); el resto de la regla sigue vigente.
- Seguridad: todo lo que se pinte con `innerHTML` se escapa; vistas con id de sesión usan `permisos_sesion.sesion_propia`; estado entre procesos en `whatsapp/estado_compartido.py`.

## Fases
1. Descubrimiento: leer `.ai/docs/funcionalidades.md` y el doc del módulo; qué existe, quién lo usa, qué no puede romperse (URLs, nombres de campos, webhooks).
2. Diseño: monolito Django; vistas con `action` + `JsonResponse`; modelos con `ModeloBase` y borrado lógico; multiempresa según `.ai/docs/fase_empresa.md`; sin campos nuevos ni migraciones sin aprobación.
3. Riesgos: permisos por dueño (`sesion_propia`), estado entre procesos (`estado_compartido`), webhooks autenticados, XSS.
4. Plan por pasos verificables (`py_compile`, `manage.py check`), sin reiniciar servicios.
5. Documentación: regla doc-sync (README de la carpeta o doc en `.ai/docs/`).
