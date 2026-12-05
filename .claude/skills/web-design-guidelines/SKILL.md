---
name: web-design-guidelines
description: Revisar una plantilla o CSS de fastchat contra las pautas de interfaz y las reglas del repo; devuelve hallazgos archivo:línea.
---

# Revisión de interfaz (web-design-guidelines)

Adaptada de MoAI el 2026-11-26 (origen: vercel-labs/web-interface-guidelines). Mejora: no depende solo de la red.

## Reglas del repo (mandan sobre la skill)
- Django 4.2 + Bootstrap 5 + jQuery. Layouts: `base.html` (interno), `base_chat.html` (chat), `templates/public/landing/baselanding.html` (público, con `/static/css/public/landing.css`).
- Sin `<style>` en plantillas: CSS en `static/css/<app>/`, rutas absolutas `/static/...`, `?vX.Y` subido en cada cambio. Sin comentarios en plantillas/CSS/JS. Copy en español.
- Dirección decidida: un solo archivo de tokens (marca / acción / texto), contraste AA, un layout base compartido, color de marca opcional por empresa, sin degradados decorativos. Excepción (decisión del dueño, 27-nov-2026): el botón primario lleva un degradado sutil (`static/css/core/componentes.css`); el resto de la regla sigue vigente.
- Seguridad: todo lo que se pinte con `innerHTML` se escapa; vistas con id de sesión usan `permisos_sesion.sesion_propia`; estado entre procesos en `whatsapp/estado_compartido.py`.

## Pasos
1. Si hay red, leer https://raw.githubusercontent.com/vercel-labs/web-interface-guidelines/main/command.md y aplicarlo.
2. Siempre, revisar localmente: piso de oficio de `impecable`, reglas del repo de arriba, `innerHTML` sin escapar, textos en inglés, `{% static %}`, `<style>` inline, `?v` sin subir.
3. Informar hallazgos breves `archivo:línea — problema — arreglo`, ordenados P0-P3. No corregir nada sin pedido.
