# Precios por modelo y topes por cliente y por agente (Centro de IA, pestaña "Precios y topes")

Migración `crm/migrations/0070_preciomodeloia_topeconsumoia.py`: dos tablas nuevas y vacías (SQL y reversa en el `.sql` del
lote). Solo Administrador: `/crm/centro-ia/` es una pantalla administrativa y cada acción comprueba además
`es_administrador_plataforma`. Todo llega por POST con CSRF a `centro_ia_view` (`crm/view_centro_ia_precios.py`).

Desde el 2026-11-27 los precios se ven en Configurar IA › Modelos y precios (`/crm/centro-ia/modelos/`) y los topes en
Configurar IA › Parámetros y límites (`/crm/centro-ia/parametros/`): `precios_topes` acepta `parte` (`precios` o `topes`)
y cada parte vive en `_precios.html` y `_topes.html`. El Centro de IA completo sigue con las dos. Ver `perfiles.md` §15.3.

## Precios (`PrecioModeloIA`)

- USD por millón de tokens (entrada y salida, hasta 4 decimales, de 0 a 10.000), con marca "bajo suscripción" (cuenta 0).
- `crm/costos_ia.py` toma el precio de la base (caché de 60 s) por nombre exacto o prefijo más largo; si no hay fila o la
  lectura falla, usa la tabla fija `PRECIOS_USD_POR_MILLON` (fail-open). "Cargar precios actuales" copia esa tabla a la base.
- Quitar una fila (borrado lógico) devuelve ese modelo a la tabla fija. "Uso y costos" y el cotizador usan estos precios.

## Topes por cliente y por agente (`TopeConsumoIA`)

- Un tope de TOKENS por día o por mes, de un cliente (perfil dueño: cuenta el consumo de sus agentes y de sus keys) o de un
  agente. No se repite el mismo ámbito y período entre topes activos (restricción en la base).
- Se aplican en `crm/topes_ia.evaluar_topes` igual que los globales: corte, paso a humano (`pasar_a_humano`), un aviso al
  administrador por período, y fail-open si el cálculo falla.
- Sin asesor disponible, el cliente recibe "En este momento no podemos responder automáticamente; un asesor te atenderá
  pronto." una sola vez por conversación y período (las reactivaciones del bot no la repiten; si el envío falla se reintenta).
- Buscador de cliente o agente: devuelve solo id y nombre (hasta 15), para administradores.

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_precios_topes
