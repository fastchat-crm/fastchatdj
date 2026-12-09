"""Guía de redes: una sola pantalla con una pestaña por guía (WhatsApp, Instagram, Facebook, TikTok, YouTube, LinkedIn y CRM e IA).

Página de orientación: qué es cada módulo, para qué sirve, cuándo usarlo y en qué orden conviene configurarlo. Cada
guía tiene su URL bajo `/whatsapp/centro/` (`/whatsapp/centro/<red>/` y `/whatsapp/centro/crm/`, rutas en whatsapp/urls.py
desde el 2026-12-09; las viejas `/<red>/centro/` redirigen, whatsapp/rutas_viejas.py): todas pintan la misma pantalla
con su pestaña abierta, y el módulo único `/whatsapp/centro/` («Guía de redes») da el permiso de todas por prefijo. Los
wrappers por red viven en `instagram/`, `facebook/`, `tiktok/`, `youtube/`, `linkedin/` y `crm/view_centro.py`.
"""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from core.funciones import addData, secure_module

TITULO = 'Guías de uso'
DESCRIPCION = 'Qué hace cada pantalla, cuándo usarla y en qué orden conviene configurarla.'

GUIAS_CANAL = {
    'whatsapp': {
        'titulo': 'Guía de WhatsApp',
        'icono': 'fa-brands fa-whatsapp',
        'descripcion': 'Todos los módulos de WhatsApp: qué hace cada uno, cuándo usarlo y el orden recomendado para dejar tu operación funcionando.',
        'fases': [
            {
                'titulo': '1. Conexión y configuración',
                'descripcion': 'Lo primero: conectar tu número y definir cuándo atiendes.',
                'modulos': [
                    {'nombre': 'Cuentas de WhatsApp', 'url': '/whatsapp/sesiones/', 'icono': 'fa fa-plug', 'nivel': 'esencial',
                     'para_que': 'Conectar tus números de WhatsApp: por QR (WhatsApp Web) o por la API oficial de Meta.',
                     'cuando': 'Es el punto de partida — sin una cuenta conectada ningún otro módulo funciona. Aquí también eliges el modo de bot (IA, flujo tradicional, híbrido o solo humanos) y asignas asesores.'},
                    {'nombre': 'Credenciales de Meta', 'url': '/seguridad/conexiones/?red=meta&sub=credenciales', 'icono': 'fa fa-key', 'nivel': 'esencial',
                     'para_que': 'Registrar las credenciales de tu Meta App (App ID, Secret, token) para usar la API oficial.',
                     'cuando': 'Solo si vas a conectar números por API oficial de Meta, Instagram o Facebook. Con QR/Baileys no hace falta.'},
                    {'nombre': 'Horarios de atención', 'url': '/whatsapp/horarios/', 'icono': 'fa fa-clock', 'nivel': 'recomendado',
                     'para_que': 'Definir franjas de atención por día, feriados y el mensaje automático fuera de horario.',
                     'cuando': 'Apenas conectes la cuenta, para que los clientes que escriben de madrugada reciban respuesta y expectativa clara.'},
                ],
            },
            {
                'titulo': '2. Automatización (el bot)',
                'descripcion': 'Decide quién responde: agente IA, flujo de botones, o ambos.',
                'modulos': [
                    {'nombre': 'Agentes de IA', 'url': '/crm/entrenamiento/', 'icono': 'fa fa-robot', 'nivel': 'esencial',
                     'para_que': 'Crear y entrenar agentes IA: personalidad, documentos de conocimiento, FAQs, herramientas y memoria.',
                     'cuando': 'Si tu cuenta usa modo IA o híbrido. Empieza con el asistente rápido (wizard) y ve puliendo con las FAQs y el auditor.'},
                    {'nombre': 'Flujos de chatbot', 'url': '/crm/departamentos_chatbots/', 'icono': 'fa fa-diagram-project', 'nivel': 'recomendado',
                     'para_que': 'Diseñar flujos visuales de botones y menús (estilo árbol): preguntas, validaciones, llamadas a APIs, handoff a humano y reserva de citas.',
                     'cuando': 'Para procesos estructurados (cotizadores, agendamiento, triaje por departamentos) donde quieres control total del camino.'},
                    {'nombre': 'Agenda', 'url': '/agenda/configuracion/', 'icono': 'fa fa-calendar-check', 'nivel': 'avanzado',
                     'para_que': 'Configurar recursos, servicios y horarios para que el bot agende citas solo, con recordatorios automáticos que el cliente confirma o cancela respondiendo.',
                     'cuando': 'Si tu negocio trabaja con citas o turnos (consultorios, salones, asesorías).'},
                ],
            },
            {
                'titulo': '3. Audiencia y marketing',
                'descripcion': 'Organiza tus contactos y véndeles: etiquetas, segmentos, campañas y goteo.',
                'modulos': [
                    {'nombre': 'Contactos', 'url': '/whatsapp/contacto/', 'icono': 'fa fa-address-book', 'nivel': 'esencial',
                     'para_que': 'Tu base de datos: importación masiva desde Excel, campos personalizados, bajas (opt-out) y duplicados.',
                     'cuando': 'Importa tu base apenas conectes; el resto de contactos se crean solos cuando la gente escribe.'},
                    {'nombre': 'Etiquetas', 'url': '/whatsapp/etiquetas/', 'icono': 'fa fa-tags', 'nivel': 'esencial',
                     'para_que': 'Marcadores libres (VIP, Lead caliente, Newsletter) para clasificar contactos.',
                     'cuando': 'Desde el primer día — son la base de segmentos, campañas y secuencias.'},
                    {'nombre': 'Segmentos', 'url': '/whatsapp/segmentos/', 'icono': 'fa fa-filter', 'nivel': 'recomendado',
                     'para_que': 'Filtros guardados que se recalculan solos: combina etiquetas, red, campos personalizados y actividad reciente.',
                     'cuando': 'Cuando repites la misma audiencia en varias campañas ("VIP sin compra en 30 días") — defínela una vez y reutilízala.'},
                    {'nombre': 'Plantillas Meta', 'url': '/whatsapp/plantillas/', 'icono': 'fa fa-file-lines', 'nivel': 'recomendado',
                     'para_que': 'Crear y someter a aprobación las plantillas oficiales de Meta (con variables y botones).',
                     'cuando': 'Obligatorias en API oficial para escribirle a alguien fuera de la ventana de 24 horas. Genera borradores con IA.'},
                    {'nombre': 'Campañas', 'url': '/whatsapp/campanas/', 'icono': 'fa fa-bullhorn', 'nivel': 'recomendado',
                     'para_que': 'Envíos masivos segmentados con velocidad controlada y tope diario según tu nivel de Meta.',
                     'cuando': 'Promociones y anuncios puntuales a una audiencia (etiquetas o segmento).'},
                    {'nombre': 'Secuencias', 'url': '/whatsapp/secuencias/', 'icono': 'fa fa-stream', 'nivel': 'recomendado',
                     'para_que': 'Series de mensajes por goteo con esperas entre pasos; el contacto entra por etiqueta o a mano y sale solo al responder.',
                     'cuando': 'Seguimientos automáticos: bienvenida de leads, post-venta, reactivación. Lo que en ManyChat son las "sequences".'},
                    {'nombre': 'Enlaces de captación', 'url': '/whatsapp/enlaces/', 'icono': 'fa fa-link', 'nivel': 'recomendado',
                     'para_que': 'Links wa.me con seguimiento y QR: cada origen (bio de Instagram, volante, local) etiqueta a sus leads, puede dispararles una secuencia y cuenta cuántos llegaron.',
                     'cuando': 'Cuando quieras saber de dónde viene cada lead y automatizar su primera atención según el origen.'},
                    {'nombre': 'Tarifas Meta y consumo', 'url': '/whatsapp/tarifas/', 'icono': 'fa fa-coins', 'nivel': 'avanzado',
                     'para_que': 'Registrar los precios por país/categoría, simular el costo de envíos masivos y ver el consumo real de plantillas: total, mes actual, por origen y por número (con link al gasto facturado en Meta).',
                     'cuando': 'Antes de lanzar campañas grandes por API oficial, y cada mes para controlar cuánto gasta cada número.'},
                ],
            },
            {
                'titulo': '4. Operación diaria',
                'descripcion': 'Donde tu equipo vive: la bandeja de conversaciones y el tablero de ventas.',
                'modulos': [
                    {'nombre': 'Conversaciones', 'url': '/conversaciones/whatsapp/abiertas/', 'icono': 'fa fa-comments', 'nivel': 'esencial',
                     'para_que': 'La bandeja en vivo: responder, asignar asesores, pausar el bot, plantillas rápidas, notas de voz transcritas y ficha del cliente.',
                     'cuando': 'Todos los días. Los asesores toman conversaciones cuando el bot hace handoff o cuando quieren intervenir.'},
                    {'nombre': 'Conversaciones finalizadas', 'url': '/conversaciones/whatsapp/cerradas/', 'icono': 'fa fa-box-archive', 'nivel': 'recomendado',
                     'para_que': 'Historial de conversaciones cerradas con resumen IA y sentimiento; permite reactivar dentro de la ventana.',
                     'cuando': 'Para auditar atención pasada o retomar un cliente que quedó frío.'},
                    {'nombre': 'Pendientes de reconexión', 'url': '/conversaciones/whatsapp/por-reconectar/', 'icono': 'fa fa-rotate-left', 'nivel': 'avanzado',
                     'para_que': 'Conversaciones marcadas para reenganchar con plantilla cuando venció la ventana de 24h.',
                     'cuando': 'Cuando manejas volumen por API oficial y no quieres perder leads por la ventana.'},
                    {'nombre': 'Pipeline de ventas', 'url': '/crm/pipeline/', 'icono': 'fa fa-table-columns', 'nivel': 'recomendado',
                     'para_que': 'Tablero Kanban de oportunidades de todas tus redes (WhatsApp, Instagram, Messenger, TikTok): etapas con probabilidad, valor estimado y comentarios; al ganar reporta conversión a Meta.',
                     'cuando': 'Cuando vendes con seguimiento y quieres pronóstico de cierre, no solo chats sueltos.'},
                    {'nombre': 'Citas', 'url': '/agenda/citas/', 'icono': 'fa fa-calendar-days', 'nivel': 'avanzado',
                     'para_que': 'Calendario de turnos: crear, reagendar, marcar cumplido/no asistió.',
                     'cuando': 'La vista diaria del equipo si usas el módulo de agenda.'},
                ],
            },
            {
                'titulo': '5. Medición y control',
                'descripcion': 'Qué está funcionando, quién atiende bien y por qué falló un mensaje.',
                'modulos': [
                    {'nombre': 'Analytics', 'url': '/whatsapp/analytics/', 'icono': 'fa fa-chart-line', 'nivel': 'recomendado',
                     'para_que': 'KPIs y gráficos: conversaciones, leads, % de respuesta IA, consumo facturable de Meta, ROI de anuncios Click-to-WhatsApp.',
                     'cuando': 'Revisión semanal del negocio.'},
                    {'nombre': 'Supervisión', 'url': '/whatsapp/supervision/', 'icono': 'fa fa-eye', 'nivel': 'recomendado',
                     'para_que': 'Embudo de prospectos, rendimiento por asesor y monitor en vivo de esperas.',
                     'cuando': 'Para líderes de equipo: detectar conversaciones demoradas al momento.'},
                    {'nombre': 'Trazas / Logs', 'url': '/whatsapp/trazas/', 'icono': 'fa fa-bug', 'nivel': 'avanzado',
                     'para_que': 'El detective: timeline completo de cada mensaje por el pipeline (webhook → IA → envío) con errores y tokens. También accesible con el botón "Trazas" dentro de cada conversación.',
                     'cuando': 'Cuando algo no respondió y necesitas saber exactamente por qué.'},
                    {'nombre': 'Monitoreo webhook', 'url': '/whatsapp/monitoreo/', 'icono': 'fa fa-heart-pulse', 'nivel': 'avanzado',
                     'para_que': 'Auditoría de cada webhook que Meta envía a tu WhatsApp: firma, procesamiento, errores y payload completo.',
                     'cuando': 'Cuando sospechas que Meta envía eventos pero el sistema no los procesa (firma inválida, config faltante).'},
                ],
            },
        ],
    },
    'instagram': {
        'titulo': 'Guía de Instagram',
        'icono': 'fa-brands fa-instagram',
        'descripcion': 'Instagram: conecta tu cuenta, atiende DMs, modera comentarios y convierte seguidores en clientes.',
        'fases': [
            {
                'titulo': '1. Conexión',
                'descripcion': 'Credenciales de Meta y tu cuenta Business de Instagram.',
                'modulos': [
                    {'nombre': 'Credenciales de Meta', 'url': '/seguridad/conexiones/?red=meta&sub=credenciales', 'icono': 'fa fa-key', 'nivel': 'esencial',
                     'para_que': 'Registrar la Meta App (App ID, Secret, token) que da acceso a la API de Instagram.',
                     'cuando': 'Primero de todo — Instagram siempre requiere la API oficial de Meta.'},
                    {'nombre': 'Cuentas de Instagram', 'url': '/whatsapp/sesiones/?red=instagram', 'icono': 'fa fa-plug', 'nivel': 'esencial',
                     'para_que': 'Conectar tu cuenta profesional con «Conectar Instagram»: entras con tu usuario de Facebook, sin tokens.',
                     'cuando': 'Después de las credenciales. Aquí también asignas el agente IA y el modo de bot.'},
                ],
            },
            {
                'titulo': '2. Atención y moderación',
                'descripcion': 'DMs y comentarios en un solo lugar.',
                'modulos': [
                    {'nombre': 'Conversaciones Instagram', 'url': '/conversaciones/instagram/abiertas/', 'icono': 'fa fa-comments', 'nivel': 'esencial',
                     'para_que': 'La bandeja de DMs de Instagram con el mismo motor que WhatsApp: bot IA, asignación de asesores, tiempo real.',
                     'cuando': 'Todos los días — cada DM entra aquí y el bot responde según el modo configurado.'},
                    {'nombre': 'Comentarios', 'url': '/comentarios/instagram/', 'icono': 'fa fa-comment-dots', 'nivel': 'recomendado',
                     'para_que': 'Moderar comentarios de tus publicaciones: responder público, ocultar, o llevar al autor a DM (private reply).',
                     'cuando': 'Cuando publicas contenido con interacción — cada comentario es un lead potencial que puedes convertir en conversación.'},
                    {'nombre': 'Reglas de comentarios', 'url': '/respuestas-automaticas/instagram/', 'icono': 'fa fa-wand-magic-sparkles', 'nivel': 'recomendado',
                     'para_que': 'Automatizar los comentarios: si contiene una keyword (ej. "precio"), responde público, manda DM al autor y lo etiqueta — sin intervención humana.',
                     'cuando': 'Cuando lanzas posts tipo "comenta INFO y te escribo" — el growth tool clásico de Instagram.'},
                    {'nombre': 'Publicaciones', 'url': '/publicaciones/instagram/', 'icono': 'fa fa-images', 'nivel': 'recomendado',
                     'para_que': 'Ver tus posts en vivo con likes y comentarios, y moderarlos sin salir del panel.',
                     'cuando': 'Para trabajar los comentarios post por post.'},
                ],
            },
            {
                'titulo': '3. Automatización y marketing',
                'descripcion': 'El mismo cerebro que WhatsApp, aplicado a Instagram.',
                'modulos': [
                    {'nombre': 'Agentes de IA', 'url': '/crm/entrenamiento/', 'icono': 'fa fa-robot', 'nivel': 'recomendado',
                     'para_que': 'El agente IA que responde DMs es el mismo que entrenas para WhatsApp — un solo entrenamiento, todas las redes.',
                     'cuando': 'Al conectar la cuenta, asígnale un agente entrenado.'},
                    {'nombre': 'Campañas', 'url': '/whatsapp/campanas/', 'icono': 'fa fa-bullhorn', 'nivel': 'avanzado',
                     'para_que': 'Los envíos masivos llegan también por Instagram a contactos que ya te escribieron.',
                     'cuando': 'Reactivación de audiencia IG dentro de las ventanas permitidas.'},
                    {'nombre': 'Analytics', 'url': '/whatsapp/analytics/', 'icono': 'fa fa-chart-line', 'nivel': 'recomendado',
                     'para_que': 'Las métricas incluyen la red de origen — filtra conversaciones y leads que llegaron por Instagram.',
                     'cuando': 'Revisión semanal.'},
                    {'nombre': 'Supervisión', 'url': '/whatsapp/supervision/', 'icono': 'fa fa-eye', 'nivel': 'recomendado',
                     'para_que': 'El mismo monitor de asesores y esperas de WhatsApp cubre las cuentas de Instagram — filtra por la cuenta conectada.',
                     'cuando': 'Para líderes de equipo que atienden varias redes.'},
                    {'nombre': 'Monitoreo webhook', 'url': '/instagram/monitoreo/', 'icono': 'fa fa-heart-pulse', 'nivel': 'avanzado',
                     'para_que': 'Auditoría de cada evento que Instagram envió: firma HMAC, si se procesó y el error exacto si falló.',
                     'cuando': 'Cuando un DM o comentario no apareció en la bandeja y necesitas saber si Meta lo envió y qué pasó.'},
                ],
            },
        ],
    },
    'facebook': {
        'titulo': 'Guía de Facebook',
        'icono': 'fa-brands fa-facebook',
        'descripcion': 'Facebook: conecta tu página, atiende Messenger, modera los comentarios de tus publicaciones y convierte seguidores en clientes.',
        'fases': [
            {
                'titulo': '1. Conexión',
                'descripcion': 'Credenciales de Meta y tu página de Facebook.',
                'modulos': [
                    {'nombre': 'Credenciales de Meta', 'url': '/seguridad/conexiones/?red=meta&sub=credenciales', 'icono': 'fa fa-key', 'nivel': 'esencial',
                     'para_que': 'Registrar la Meta App (App ID, Secret, token) que da acceso a la API de páginas y Messenger.',
                     'cuando': 'Primero de todo — Facebook siempre requiere la API oficial de Meta.'},
                    {'nombre': 'Cuentas de Facebook', 'url': '/whatsapp/sesiones/?red=facebook', 'icono': 'fa fa-plug', 'nivel': 'esencial',
                     'para_que': 'Conectar tu página con «Conectar Facebook»: entras con tu usuario de Facebook, sin tokens.',
                     'cuando': 'Después de las credenciales. Aquí también asignas el agente IA y el modo de bot.'},
                ],
            },
            {
                'titulo': '2. Atención y moderación',
                'descripcion': 'Messenger y comentarios del feed en un solo lugar.',
                'modulos': [
                    {'nombre': 'Conversaciones Facebook', 'url': '/conversaciones/facebook/abiertas/', 'icono': 'fa fa-comments', 'nivel': 'esencial',
                     'para_que': 'La bandeja de Messenger con el mismo motor que WhatsApp: bot IA, asignación de asesores, tiempo real.',
                     'cuando': 'Todos los días — cada mensaje de Messenger entra aquí y el bot responde según el modo configurado.'},
                    {'nombre': 'Comentarios', 'url': '/comentarios/facebook/', 'icono': 'fa fa-comment-dots', 'nivel': 'recomendado',
                     'para_que': 'Moderar los comentarios de los posts de tu página: responder público, ocultar, o llevar al autor a Messenger (private reply).',
                     'cuando': 'Cuando publicas contenido con interacción — cada comentario es un lead potencial que puedes convertir en conversación.'},
                    {'nombre': 'Reglas de comentarios', 'url': '/respuestas-automaticas/facebook/', 'icono': 'fa fa-wand-magic-sparkles', 'nivel': 'recomendado',
                     'para_que': 'Automatizar los comentarios: si contiene una keyword (ej. "precio"), responde público, manda DM al autor por Messenger y lo etiqueta — sin intervención humana.',
                     'cuando': 'Cuando lanzas posts tipo "comenta INFO y te escribo" — el growth tool clásico, ahora en tu página.'},
                    {'nombre': 'Publicaciones', 'url': '/publicaciones/facebook/', 'icono': 'fa fa-images', 'nivel': 'recomendado',
                     'para_que': 'Ver los posts de tu página en vivo con likes y comentarios, y moderarlos sin salir del panel.',
                     'cuando': 'Para trabajar los comentarios post por post.'},
                ],
            },
            {
                'titulo': '3. Automatización y marketing',
                'descripcion': 'El mismo cerebro que WhatsApp, aplicado a tu página.',
                'modulos': [
                    {'nombre': 'Agentes de IA', 'url': '/crm/entrenamiento/', 'icono': 'fa fa-robot', 'nivel': 'recomendado',
                     'para_que': 'El agente IA que responde Messenger es el mismo que entrenas para WhatsApp — un solo entrenamiento, todas las redes.',
                     'cuando': 'Al conectar la cuenta, asígnale un agente entrenado.'},
                    {'nombre': 'Campañas', 'url': '/whatsapp/campanas/', 'icono': 'fa fa-bullhorn', 'nivel': 'avanzado',
                     'para_que': 'Los envíos masivos llegan también por Messenger a contactos que ya te escribieron.',
                     'cuando': 'Reactivación de audiencia dentro de las ventanas permitidas por Meta.'},
                    {'nombre': 'Analytics', 'url': '/whatsapp/analytics/', 'icono': 'fa fa-chart-line', 'nivel': 'recomendado',
                     'para_que': 'Las métricas incluyen la red de origen — filtra conversaciones y leads que llegaron por Messenger.',
                     'cuando': 'Revisión semanal.'},
                    {'nombre': 'Supervisión', 'url': '/whatsapp/supervision/', 'icono': 'fa fa-eye', 'nivel': 'recomendado',
                     'para_que': 'El mismo monitor de asesores y esperas de WhatsApp cubre las cuentas de Messenger — filtra por la página conectada.',
                     'cuando': 'Para líderes de equipo que atienden varias redes.'},
                    {'nombre': 'Monitoreo webhook', 'url': '/facebook/monitoreo/', 'icono': 'fa fa-heart-pulse', 'nivel': 'avanzado',
                     'para_que': 'Auditoría de cada evento que Facebook envió: firma HMAC, si se procesó y el error exacto si falló.',
                     'cuando': 'Cuando un mensaje de Messenger o un comentario no apareció y necesitas saber si Meta lo envió y qué pasó.'},
                ],
            },
        ],
    },
    'tiktok': {
        'titulo': 'Guía de TikTok',
        'icono': 'fa-brands fa-tiktok',
        'descripcion': 'TikTok (beta): deja tu cuenta pre-registrada para activarla apenas TikTok apruebe el acceso a su Business Messaging API.',
        'fases': [
            {
                'titulo': '1. Conexión y videos (disponible hoy)',
                'descripcion': 'Conecta tu cuenta y publica videos y fotos desde MensajerIA. La mensajería de TikTok sigue en beta con aprobación por solicitud.',
                'modulos': [
                    {'nombre': 'Cuentas de TikTok', 'url': '/whatsapp/sesiones/?red=tiktok', 'icono': 'fa fa-plug', 'nivel': 'esencial',
                     'para_que': 'Conectar tu cuenta con «Conectar TikTok»: entras con tu usuario de TikTok, sin tokens.',
                     'cuando': 'Ahora. Los mensajes directos se activan cuando TikTok apruebe Business Messaging (beta).'},
                    {'nombre': 'Planificador', 'url': '/publicaciones/planificador/', 'icono': 'fa fa-calendar-days', 'nivel': 'esencial',
                     'para_que': 'Programar videos, fotos y carruseles para tu cuenta de TikTok, con su revisión antes de publicar.',
                     'cuando': 'Cada vez que prepares contenido para TikTok.'},
                    {'nombre': 'Publicaciones', 'url': '/publicaciones/tiktok/videos/', 'icono': 'fa fa-images', 'nivel': 'recomendado',
                     'para_que': 'Ver tus videos de TikTok con vistas, me gusta, comentarios y compartidos.',
                     'cuando': 'Para revisar cómo le va a cada video.'},
                ],
            },
            {
                'titulo': '2. Atención (se activa con la aprobación)',
                'descripcion': 'Los mismos módulos de WhatsApp/Instagram, con branding TikTok.',
                'modulos': [
                    {'nombre': 'Conversaciones TikTok', 'url': '/conversaciones/tiktok/abiertas/', 'icono': 'fa fa-comments', 'nivel': 'recomendado',
                     'para_que': 'Bandeja de mensajes directos de TikTok con bot IA, asignación y tiempo real.',
                     'cuando': 'Se pobla automáticamente cuando el webhook empiece a recibir mensajes.'},
                    {'nombre': 'Comentarios TikTok', 'url': '/comentarios/tiktok/', 'icono': 'fa fa-comment-dots', 'nivel': 'recomendado',
                     'para_que': 'Moderación de comentarios de tus videos (fase 2 de la integración).',
                     'cuando': 'Pendiente de la aprobación de la Comments API.'},
                    {'nombre': 'Analytics', 'url': '/whatsapp/analytics/', 'icono': 'fa fa-chart-line', 'nivel': 'recomendado',
                     'para_que': 'Las métricas incluyen la red de origen — filtra conversaciones y leads que lleguen por TikTok.',
                     'cuando': 'Revisión semanal, cuando la red esté activa.'},
                    {'nombre': 'Supervisión', 'url': '/whatsapp/supervision/', 'icono': 'fa fa-eye', 'nivel': 'recomendado',
                     'para_que': 'El mismo monitor de asesores y esperas cubre las cuentas de TikTok — filtra por la cuenta conectada.',
                     'cuando': 'Para líderes de equipo que atienden varias redes.'},
                    {'nombre': 'Monitoreo webhook', 'url': '/tiktok/monitoreo/', 'icono': 'fa fa-heart-pulse', 'nivel': 'avanzado',
                     'para_que': 'Auditoría de cada evento que TikTok envió: si se procesó y el error exacto si falló.',
                     'cuando': 'Clave durante la beta — verifica que el sandbox de TikTok esté pegando al webhook.'},
                ],
            },
        ],
    },
    'youtube': {
        'titulo': 'Guía de YouTube',
        'icono': 'fa-brands fa-youtube',
        'descripcion': 'YouTube: conecta tu cuenta de YouTube con tu usuario de Google, sube videos y responde comentarios desde MensajerIA. YouTube no tiene mensajes privados.',
        'fases': [
            {
                'titulo': '1. Conexión y videos',
                'descripcion': 'Una cuenta de YouTube por cada ingreso con Google: la eliges en la pantalla de Google, sin tokens.',
                'modulos': [
                    {'nombre': 'Conectar YouTube', 'url': '/whatsapp/sesiones/?red=youtube', 'icono': 'fa fa-plug', 'nivel': 'esencial',
                     'para_que': 'Conectar tu cuenta con «Conectar YouTube»: entras con tu usuario de Google y eliges la cuenta de YouTube.',
                     'cuando': 'Ahora. Si la cuenta deja de responder, vuelve a conectarla desde su tarjeta.'},
                    {'nombre': 'Subir un video', 'url': '/publicaciones/youtube/nueva/', 'icono': 'fa fa-video', 'nivel': 'esencial',
                     'para_que': 'Subir un video de hasta 100 MB con privacidad, «hecho para niños», contenido sintético y promoción pagada, que YouTube exige siempre.',
                     'cuando': 'Cada vez que publiques un video. Puedes sumar un enlace de captación de WhatsApp al final de la descripción.'},
                    {'nombre': 'Publicaciones', 'url': '/publicaciones/youtube/', 'icono': 'fa fa-images', 'nivel': 'recomendado',
                     'para_que': 'Ver tus videos con vistas, me gusta y comentarios: los Shorts salen en Reels y el resto en Videos.',
                     'cuando': 'Para revisar cómo le va a cada video.'},
                ],
            },
            {
                'titulo': '2. Comentarios y límites',
                'descripcion': 'Los comentarios se leen en vivo de YouTube al abrir la pantalla; no se guardan.',
                'modulos': [
                    {'nombre': 'Comentarios', 'url': '/comentarios/youtube/', 'icono': 'fa fa-comment-dots', 'nivel': 'recomendado',
                     'para_que': 'Leer los comentarios de tu cuenta y de cada video y responder en público como la cuenta.',
                     'cuando': 'A diario, para no dejar preguntas sin respuesta.'},
                    {'nombre': 'Cuota diaria de YouTube', 'url': '/whatsapp/sesiones/?red=youtube', 'icono': 'fa fa-gauge-high', 'nivel': 'avanzado',
                     'para_que': 'YouTube da un cupo diario compartido: leer gasta poco y responder o subir gasta más. La tarjeta de la cuenta muestra el uso del día.',
                     'cuando': 'Si una respuesta o una subida no sale, revisa el cupo: se renueva cada día (hora del Pacífico).'},
                ],
            },
        ],
    },
    'linkedin': {
        'titulo': 'Guía de LinkedIn',
        'icono': 'fa-brands fa-linkedin',
        'descripcion': 'LinkedIn: conecta la página de empresa que administras, publica y responde comentarios como la página. LinkedIn no permite leer mensajes privados de una página.',
        'fases': [
            {
                'titulo': '1. Conexión y publicaciones',
                'descripcion': 'Entras con tu usuario de LinkedIn; si administras varias páginas, eliges una por vez.',
                'modulos': [
                    {'nombre': 'Conectar LinkedIn', 'url': '/whatsapp/sesiones/?red=linkedin', 'icono': 'fa fa-plug', 'nivel': 'esencial',
                     'para_que': 'Conectar tu página de empresa con «Conectar LinkedIn», sin tokens. El acceso dura 60 días: después, vuelve a conectarla.',
                     'cuando': 'Ahora, y cada vez que la tarjeta pida reconectar.'},
                    {'nombre': 'Publicar', 'url': '/publicaciones/linkedin/nueva/', 'icono': 'fa fa-pen-to-square', 'nivel': 'esencial',
                     'para_que': 'Publicar texto de hasta 3.000 caracteres, con una imagen o un video MP4, en el feed de tu página.',
                     'cuando': 'Cada vez que tengas una novedad. Puedes sumar un enlace de captación de WhatsApp al final.'},
                    {'nombre': 'Publicaciones', 'url': '/publicaciones/linkedin/', 'icono': 'fa fa-images', 'nivel': 'recomendado',
                     'para_que': 'Ver las publicaciones de tu página con sus cifras; los videos salen en Videos.',
                     'cuando': 'Para revisar qué publicaciones funcionan mejor.'},
                ],
            },
            {
                'titulo': '2. Comentarios',
                'descripcion': 'Los comentarios se leen en vivo de LinkedIn al abrir la pantalla.',
                'modulos': [
                    {'nombre': 'Comentarios', 'url': '/comentarios/linkedin/', 'icono': 'fa fa-comment-dots', 'nivel': 'recomendado',
                     'para_que': 'Leer los comentarios de cada publicación y responder en público como la página. Quien comenta sale como «Miembro de LinkedIn».',
                     'cuando': 'A diario. Si la página se conectó antes de pedir los permisos de comentarios, la tarjeta pide reconectarla.'},
                ],
            },
        ],
    },
    'crm': {
        'titulo': 'Guía del CRM e IA',
        'icono': 'fa fa-brain',
        'descripcion': 'CRM e inteligencia artificial: el cerebro que atiende todas tus redes (WhatsApp, Instagram, Messenger, TikTok) y el proceso comercial que convierte conversaciones en ventas.',
        'fases': [
            {
                'titulo': '1. Contexto del negocio',
                'descripcion': 'Antes de entrenar nada: quién eres, qué vendes y a quién.',
                'modulos': [
                    {'nombre': 'Perfil Empresa', 'url': '/crm/perfil_empresa/', 'icono': 'fa fa-building', 'nivel': 'esencial',
                     'para_que': 'Definir industria, actividad, público objetivo, catálogo de productos/servicios y respuestas con tono de marca. Alimenta el contexto de todos los agentes IA.',
                     'cuando': 'Primero de todo — un agente sin perfil de negocio responde genérico.'},
                    {'nombre': 'Industria', 'url': '/crm/industria/', 'icono': 'fa fa-industry', 'nivel': 'avanzado',
                     'para_que': 'Catálogo de industrias con etapas de venta configurables (embudo).',
                     'cuando': 'Si tu industria no aparece en el catálogo o quieres personalizar su embudo.'},
                    {'nombre': 'Actividad Económica', 'url': '/crm/actividad_economica/', 'icono': 'fa fa-briefcase', 'nivel': 'avanzado',
                     'para_que': 'Catálogo de actividades económicas que clasifican el perfil de empresa.',
                     'cuando': 'Solo mantenimiento del catálogo — normalmente ya viene poblado.'},
                ],
            },
            {
                'titulo': '2. Inteligencia Artificial',
                'descripcion': 'Crea, entrena y afina los agentes que responden en todas tus redes.',
                'modulos': [
                    {'nombre': 'Crear agente guiado', 'url': '/crm/entrenamiento/wizard/', 'icono': 'fa fa-wand-magic-sparkles', 'nivel': 'esencial',
                     'para_que': 'Wizard de 3 pasos que arma un agente IA funcional desde una descripción de tu negocio.',
                     'cuando': 'Tu primer agente — en minutos tienes un bot respondiendo; después lo pules en Agentes de IA.'},
                    {'nombre': 'Agentes de IA', 'url': '/crm/entrenamiento/', 'icono': 'fa fa-robot', 'nivel': 'esencial',
                     'para_que': 'El taller completo del agente: personalidad y tono, fuentes de conocimiento (archivos, enlaces, texto), FAQs curables, herramientas (function-calling), memoria, humanización, API Keys IA, chat de prueba, evaluación con juez LLM y auditor con sugerencias.',
                     'cuando': 'Trabajo continuo — cada vez que el bot responda mal, aquí se corrige: FAQs, contexto o prompt.'},
                    {'nombre': 'Conocimiento', 'url': '/crm/rag/', 'icono': 'fa fa-database', 'nivel': 'recomendado',
                     'para_que': 'Colecciones de conocimiento independientes del agente: indexa documentos en su propio buscador semántico y asígnalas a tus cuentas.',
                     'cuando': 'Cuando varios agentes o cuentas comparten la misma base documental (catálogos, reglamentos, manuales).'},
                ],
            },
            {
                'titulo': '3. Flujos estructurados',
                'descripcion': 'Cuando necesitas control total del camino: menús, validaciones y APIs.',
                'modulos': [
                    {'nombre': 'Flujos de chatbot', 'url': '/crm/departamentos_chatbots/', 'icono': 'fa fa-diagram-project', 'nivel': 'recomendado',
                     'para_que': 'Editor visual de flujos por departamento: menús, preguntas con validación, llamadas HTTP, condicionales, agendamiento y handoff a humano. Incluye generación y explicación del flujo por IA.',
                     'cuando': 'Para procesos con pasos fijos (cotizadores, triaje, agendamiento) donde la IA libre no basta.'},
                    {'nombre': 'Endpoints API', 'url': '/crm/endpoints_api/', 'icono': 'fa fa-plug-circle-bolt', 'nivel': 'avanzado',
                     'para_que': 'Registrar endpoints y credenciales (bearer/basic/apikey) reutilizables en nodos HTTP de flujos y en herramientas del agente IA.',
                     'cuando': 'Cuando el bot deba consultar o escribir en tus sistemas (ERP, e-commerce, CRM externo).'},
                ],
            },
            {
                'titulo': '4. Proceso comercial',
                'descripcion': 'De conversación a venta: el pipeline de todas tus redes y tu cartera de clientes.',
                'modulos': [
                    {'nombre': 'Pipeline de ventas', 'url': '/crm/pipeline/', 'icono': 'fa fa-table-columns', 'nivel': 'recomendado',
                     'para_que': 'Tablero Kanban de oportunidades donde conviven conversaciones de todas tus redes (WhatsApp, Instagram, Messenger, TikTok): etapas con probabilidad, valor estimado, comentarios y forecast; al ganar reporta Purchase a Meta CAPI.',
                     'cuando': 'Cuando vendes con seguimiento — cada lead prometedor se asigna al tablero desde su bandeja de conversaciones.'},
                    {'nombre': 'Clientes', 'url': '/crm/cliente/', 'icono': 'fa fa-users', 'nivel': 'recomendado',
                     'para_que': 'Cartera de clientes con trazabilidad del origen (chatbot, cotizador, agenda, manual) y recurrencia.',
                     'cuando': 'Para revisar quién compra, por dónde llegó y cuántas veces vuelve.'},
                ],
            },
        ],
    },
}


# (clave de GUIAS_CANAL, rótulo de la pestaña, URL de la guía, icono). El orden y las URL son los de
# `seguridad.etapas.GUIAS_USO` (verificado en whatsapp/test_guias_unificadas.py).
PESTANAS = (
    ('whatsapp', 'WhatsApp', '/whatsapp/centro/', 'fab fa-whatsapp'),
    ('instagram', 'Instagram', '/whatsapp/centro/instagram/', 'fab fa-instagram'),
    ('facebook', 'Facebook', '/whatsapp/centro/facebook/', 'fab fa-facebook'),
    ('tiktok', 'TikTok', '/whatsapp/centro/tiktok/', 'fab fa-tiktok'),
    ('youtube', 'YouTube', '/whatsapp/centro/youtube/', 'fab fa-youtube'),
    ('linkedin', 'LinkedIn', '/whatsapp/centro/linkedin/', 'fab fa-linkedin'),
    ('crm', 'CRM e IA', '/whatsapp/centro/crm/', 'fa fa-brain'),
)


def guias_disponibles(usuario, abierta=None):
    """Pestañas de la pantalla, en el orden de PESTANAS: las guías que el rol del usuario puede abrir (misma regla de
    `secure_module`: una URL de módulo permitida es prefijo de la ruta). `abierta` es la guía de la URL actual: va
    siempre, porque `secure_module` ya dejó entrar a su vista, y lleva `activa`."""
    from seguridad.redes import puede_abrir, urls_permitidas
    permitidas = urls_permitidas(usuario)
    return [{'clave': clave, 'nombre': nombre, 'url': url, 'icono': icono, 'activa': clave == abierta,
             'guia': GUIAS_CANAL[clave]}
            for clave, nombre, url, icono in PESTANAS
            if clave == abierta or permitidas is None or puede_abrir(permitidas, url)]


def _render_centro(request, canal):
    """Pinta la pantalla con la pestaña de `canal` abierta. La última miga es el nombre del módulo de esa guía
    ("Guía de TikTok"): aquí pasa a "Guías de uso", como el título y la entrada del menú. Va en la vista y no en
    `etapas.NOMBRES_MENU` para que el aviso 403 de quien no tiene la guía conserve su propio título."""
    data = {
        'titulo': TITULO,
        'descripcion': DESCRIPCION,
        'ruta': request.path,
        'pestanas': guias_disponibles(request.user, canal),
    }
    addData(request, data)
    if len(data.get('migas') or []) > 1:
        previas = [miga for miga in data['migas'][:-1] if not (miga.get('url') or '').startswith('/whatsapp/centro/')]
        data['migas'] = previas + [{'texto': TITULO, 'url': ''}]
    return render(request, 'whatsapp/centro/centro.html', data)


@login_required
@secure_module
def centroWhatsappView(request):
    return _render_centro(request, 'whatsapp')
