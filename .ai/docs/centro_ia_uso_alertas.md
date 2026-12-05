# Centro de IA: pestañas "Uso y costos" y "Alertas de consumo"

Pedido del dueño: ver cuánto gasta la IA de toda la plataforma y recibir avisos antes de pasarse. Solo Administrador:
`/crm/centro-ia/` está en `PANTALLAS_SOLO_ADMINISTRATIVAS` y las dos acciones nuevas comprueban además
`es_administrador_plataforma`. Sin migraciones ni tablas nuevas.

Desde el 2026-11-27 las dos pestañas, con Optimización, forman Configurar IA › Uso y costos (`/crm/centro-ia/uso/`). Ver
`perfiles.md` §15.3.

## Uso y costos (`crm/uso_ia.py`)

- Fuente: `ConsumoTokenIA` agregado con `values().annotate()`; una consulta por dimensión (día y modelo, clave, cliente,
  marca, especialista), en total 5. Nunca se leen `prompt_full`, `respuesta_full`, `mensaje_usuario` ni `prompt_preview`.
- Período: 7, 30 o 90 días (otro valor cae a 30). Gráfico de barras de tokens por día con ApexCharts, que ya carga
  `base.html`; tablas por modelo (20), por clave (20), por cliente (50), por marca (50) y por especialista (20) con aviso
  de cuántas quedan fuera.
- Cliente = dueño del perfil de la clave (`ApiKeyIA.perfil.usuario`); las claves sin perfil salen como "Claves globales".
- Marca = `ConsumoTokenIA.perfil`, la marca a la que se le cuenta el contenido de Equipos de marca hecho con claves de la
  plataforma (nombre de empresa o, si falta, el del dueño); las filas sin marca no entran en esta tabla.
- Especialista = `ConsumoTokenIA.rol_experto`, con el cargo de la base inicial (`crm/equipos_marca_base.py`); incluye las
  pruebas del administrador.
- Costo estimado = `crm/costos_ia.costo_usd` (los modelos con suscripción fija cuentan 0). Equivalente de referencia =
  `costo_referencia_usd` (lo que costaría en un modelo de pago por token).
- La pestaña se carga al abrirla, por POST con CSRF a la misma URL (`action=uso_costos`), y devuelve HTML y la serie.
  Enlace a Trazas IA (`/whatsapp/trazas/`).

## Alertas de consumo (`crm/view_centro_ia_uso.py`)

- Una tarjeta por clave activa (hasta 200) con umbral diario y mensual, consumo de hoy y del mes, último aviso y los
  administradores a quienes avisar (superusuarios o grupo Administrador activos).
- Guarda con `action=guardar_alerta` sobre `AlertaConsumoIA`. Validación: enteros de 0 a 10.000.000.000; el mensual no puede
  ser menor que el diario; con algún umbral, al menos un destinatario válido; la clave debe existir y estar activa.
  Cada guardado deja registro con `log`.
- Quien envía los avisos sigue siendo `crm/alertas_consumo.py` (una vez por día y umbral, notificación interna).

## Corrección en la plantilla

`crm/templates/crm/centro_ia/index.html` tenía un `</div>` de menos en el modal "Conocimiento de", así que el panel de
Optimización quedaba dentro del modal y nunca se veía. Se cerró el modal y los paneles nuevos y el de Optimización
viven dentro de `.tab-content`.

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_uso_alertas
