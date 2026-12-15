# agents_ai/providers — proveedores LLM

Registry de proveedores. El resto del código NUNCA importa un proveedor
concreto — siempre `get_provider(nombre_o_id)`.

| Archivo | Para qué es |
|---|---|
| `__init__.py` | El registry: `get_provider()`, mapa id→nombre (`PROVEEDOR_ID_TO_NAME`), la lista de modelos para el dropdown (`MODELOS_DISPONIBLES`) y el cache de clientes `get_llm_cached()` / `get_embeddings_cached()` — reutiliza la instancia LangChain (y su pool de conexiones HTTP) mientras la config (provider, key, modelo, max_tokens, temperature, base_url) no cambie; cap de 64 entradas. El hot path (`AgenteConsultor`) usa siempre las variantes cacheadas. Aquí se registra todo provider nuevo. |
| `base.py` | `BaseProvider` (ABC): `default_model()`, `get_llm(apikey, modelo, max_tokens, temperature, base_url)`, `get_embeddings(apikey, base_url)`, `extract_tokens(ai_message)`. Define los presupuestos de red compartidos: `LLM_TIMEOUT_SEGUNDOS` (60s cloud), `LLM_TIMEOUT_LOCAL_SEGUNDOS` (120s Ollama/compat), `LLM_MAX_RETRIES` (1) y `EMBEDDINGS_TIMEOUT_SEGUNDOS` (30s) — todo provider debe pasarlos a su cliente para que una API colgada no bloquee el webhook por minutos. |
| `gemini.py` | Google Gemini (id 2) — LLM + embeddings `text-embedding-004`. |
| `openai.py` | OpenAI GPT (id 3) — LLM + embeddings; acepta `base_url` para gateways compatibles. |
| `claude.py` | Anthropic Claude (id 4) — solo LLM (sin embeddings: el agente usa otra key para el vectorstore). |
| `openai_compat.py` | Base compartida para providers con endpoint OpenAI-compatible: resuelve `base_url` (agrega `/v1`), construye `ChatOpenAI` y extrae tokens. |
| `ollama.py` | Ollama (id 5) — modelos locales auto-hospedados, costo cero por token; embeddings `nomic-embed-text`. |
| `deepseek.py` | DeepSeek cloud (id 6) — `deepseek-chat` / `deepseek-reasoner`; sin embeddings. |
| `huawei.py` | Huawei Cloud MaaS (id 7) — requiere `base_url` del despliegue; sin embeddings. |
| `magnific.py` | Magnific (id 10), antes Freepik: imágenes con FLUX.2 Pro (`magnific-flux-2-pro`), video con Kling 2.6 Pro (`magnific-kling-v2-6-pro`) música con Google Lyria (`musica`, pista de 30 s; consumo con el modelo `magnific-google-lyria`) y efectos de sonido con Sound Effects (`efecto`: `POST /v1/ai/sound-effects` con `text` de hasta 2500 caracteres, `duration_seconds` de 0,5 a 22 y `loop`; consumo con `magnific-sound-effects`, precio sin publicar y por confirmar) por su API asíncrona (`x-magnific-api-key`, tarea → consulta → URL del resultado). Edita una imagen de entrada o combina hasta 4 referencias (`input_image` a `input_image_4`) y arma video desde una imagen (`image`). La música y los efectos los usa `whatsapp/musica_crear_ia.py`. `MagnificProvider` solo registra el proveedor: no responde chats ni hace embeddings. Lo usan `agents_ai/generacion_imagen.py` y `agents_ai/generacion_video.py`. Ver `.ai/docs/magnific.md`. |
| `autorizacion.py` | Control único de las claves de la plataforma: `exigir_clave(valor, clave, uso)` corta con `SinPermisoDePlataforma` una clave global sin perfil si no hay un permiso vigente de `crm.ia_disponible` que pase su verificación. Lo llaman los wrappers de `base.py`, la caché de clientes y todo sitio que construye un cliente a mano (inventario en `crm/test_control_ia_plataforma.py`). |
| `capacidades.py` | Qué hace cada modelo (fuente: `crm/claves_defecto.CAPACIDADES_MODELO`): `es_modelo_imagen`, `es_modelo_video`, `etiqueta_capacidad` ('Solo imágenes', 'Solo video' o ''), `tipo_de_modelo` ('imagenes', 'video' o 'chat'), `no_responde_chat` y `modelos_sin_chat` (la regla única que usan `crm.ia_config.resolver_key_default`, la rotación y los respaldos de `crm.topes_ia` y `ApiKeyIA.problema_respaldo`), `permite_editar` (capacidad `edita`: el modelo de imágenes edita una imagen de entrada), `video_desde_imagen` (arma el clip desde una imagen inicial) y `edita_video` (video a video; ningún modelo integrado hoy), `solo_chat` (quita las keys de imágenes y de video de un queryset) y `exigir_modelo_de_chat`, la guardia que falla cerrado con `ModeloDeImagenEnChat` antes de mandar un chat con un modelo de imágenes o de video. Los modelos de video de MiniMax (`MiniMax-H3`, `-H3-Lite`, `-H3-Highspeed`, `MiniMax-Hailuo`) solo se asignan como clave de video; todavía no hay integración que genere video. |

Para agregar un proveedor: clase nueva aquí + registrarla en `__init__.py` +
choice en `crm.models.PROVEEDOR_CHOICES` + modelos en `MODELOS_DISPONIBLES` +
default en `crm/view_mientrenamiento._DEFAULT_MODEL_BY_PROVIDER`.
