# Fase Empresa — diseño de multiempresa

> Fecha: 2026-11-26. Estado: diseño, sin código. Contexto y decisión de arquitectura en el
> estudio "Estudio fastchat: interfaces, administración y multiempresa" y en
> `.ai/docs/estudio_gohighlevel.md` §5 Fase 4.1.

## 1. Decisión

Una sola base de datos con una columna `empresa` en los modelos raíz. Los modelos hijos heredan
la empresa por su padre (mensaje → conversación → contacto → sesión). No se usa django-tenants:
complica los webhooks públicos (Meta, nodo Baileys), los consumers de Channels y los crons, que
son el corazón de fastchat.

Jerarquía:

```text
Usuario ── Membresia(rol, permisos) ──> Empresa (Exducere)
                                          ├─ PerfilNegocioIA  (1 a 1: voz de marca, productos, IA)
                                          ├─ SesionWhatsApp   (= Canal: WhatsApp, IG, FB, TikTok…)
                                          │     └─ PerfilSesionWhatsApp (quién atiende ESTE canal)
                                          ├─ Contacto, Etiquetas, Segmentos, Pipelines, Flujos…
                                          └─ (futuro) Plan y límites
```

Dos niveles de pertenencia, como Chatwoot (`AccountUser` + `inbox_members`):

- **`Membresia`** (nuevo): el usuario pertenece a la empresa con un rol. Define qué puede hacer.
- **`PerfilSesionWhatsApp`** (existe): el usuario atiende un canal concreto. Define qué bandejas ve.
  Se conserva tal cual; su `rol` asesor/supervisor pasa a ser el rol **en ese canal**.

## 2. Modelos

### 2.1 Se reutiliza `seguridad.Empresa`

Hoy existe (`seguridad/models.py:463`) pero nada la usa. Se le agregan campos; `responsables` M2M
e `IntegranteEmpresa` quedan obsoletos y se reemplazan por `Membresia`.

```python
class Empresa(ModeloBase):
    nombre = CharField(max_length=100)
    slug = SlugField(unique=True)
    logo = FileField(...)                      # ya existe
    zona_horaria = CharField(default='America/Guayaquil')
    pais = FK('area_geografica.Pais', null=True)
    moneda = CharField(max_length=3, default='USD')
    activa = BooleanField(default=True)        # suspender una empresa sin borrarla

class Membresia(ModeloBase):
    ROLES = [('propietario', 'Propietario'), ('administrador', 'Administrador'),
             ('supervisor', 'Supervisor'), ('agente', 'Agente')]
    empresa = FK(Empresa, related_name='membresias')
    usuario = FK(Usuario, related_name='membresias')
    rol = CharField(choices=ROLES, default='agente')
    puede_exportar = BooleanField(default=False)
    puede_borrar_contactos = BooleanField(default=False)
    puede_enviar_campanas = BooleanField(default=False)
    ver_telefono_completo = BooleanField(default=True)
    class Meta:
        unique_together = ('empresa', 'usuario')
```

Regla: toda empresa tiene al menos un `propietario` activo. Se valida al cambiar o borrar
membresías.

### 2.2 `PerfilNegocioIA` pasa a colgar de la empresa

Hoy es `OneToOneField(Usuario)` y el código ya lo trata como "la empresa" (`nombre_empresa`, y
`cotizador` lo usa como FK `empresa`). Se le agrega `empresa = OneToOneField(Empresa, null=True)`.
`usuario` se conserva durante la transición y se deja de usar como dueño en la fase 2d.
Así, `AgentesIA`, `ApiKeyIA`, `ConfiguracionIA`, `RagColeccion`, productos, servicios y el
cotizador quedan dentro de la empresa sin tocar sus FKs.

### 2.3 Credenciales por empresa: una por proveedor

Una empresa tiene **muchos canales** (varios números de WhatsApp, varias páginas de Facebook,
varias cuentas de Instagram, de TikTok, de LinkedIn…) y **una credencial por proveedor**. Lo que
esa credencial permita conectar es lo que la empresa puede configurar.

```python
class CredencialIntegracion(ModeloBase):
    PROVEEDORES = [('meta', 'Meta (WhatsApp Cloud, Facebook, Instagram)'),
                   ('tiktok', 'TikTok'), ('linkedin', 'LinkedIn'),
                   ('google', 'Google Business Profile')]
    empresa = FK(Empresa, related_name='credenciales')
    proveedor = CharField(choices=PROVEEDORES)
    app_id = CharField(max_length=100)
    app_secret = TextField()            # cifrado en reposo con core/crypto.py (Fernet)
    config = JSONField(default=dict)    # config_id del Embedded Signup, verify_token, scopes, etc.
    verificada_en = DateTimeField(null=True)   # último chequeo con meta/validacion.py
    class Meta:
        unique_together = ('empresa', 'proveedor')
```

- `SesionWhatsApp` (el canal) usa la credencial de su empresa para su proveedor. Los tokens
  propios de cada canal (token de página, de WABA, de cuenta IG) siguen en `ConfigMeta`,
  `ConfigMessenger`, `ConfigInstagram`, `ConfigTikTok`.
- `meta/credenciales.py`: `get_meta_app_credentials(empresa)` lee la credencial de esa empresa.
  Sin argumento o si la empresa no tiene una, usa la app de plataforma (`CredencialMetaApp` +
  `credenciales.json`), igual que hoy. Así las empresas actuales siguen funcionando y la
  credencial propia es opcional (o una condición de plan).
- **Webhooks:** cada app de Meta firma con su propio secreto. Se agrega una URL por empresa
  (`/whatsapp/meta_webhook/<empresa_slug>/`) que la empresa pega en su app de Meta: el receptor
  sabe la empresa por la URL, valida la firma solo con el secreto de esa empresa y rechaza eventos
  de canales de otra empresa. La URL compartida actual queda para la app de plataforma.
  `get_meta_app_secrets()` ya acepta varios secretos, lo que sirve de transición.
- Las credenciales de Meta (hoy en Conexiones de la plataforma › Meta › Credenciales; `/seguridad/credencial-meta/`
  solo redirige allí) pasan a Configuración → Integraciones de cada empresa,
  con una tarjeta por proveedor y el checklist de validación que ya existe (`meta/validacion.py`).
- El id externo de cada canal (número, página, cuenta) es **único en toda la plataforma**: no puede
  estar conectado en dos empresas, porque el webhook lo usa para saber a quién pertenece.

### 2.4 Modelos que reciben columna `empresa`

`empresa = ForeignKey(Empresa, null=True, blank=True, on_delete=PROTECT, db_index=True)`.
Nullable al inicio; se vuelve obligatoria en la fase 2d.

| Modelo | App | Por qué necesita columna propia |
| --- | --- | --- |
| `SesionWhatsApp` | whatsapp | Es el canal: raíz de contactos, conversaciones, campañas, comentarios |
| `Contacto` | whatsapp | Volumen alto y se filtra mucho; evita el join a sesión en cada listado |
| `ConversacionWhatsApp` | whatsapp | Volumen alto; inbox, analytics y pipeline filtran por ella |
| `EtiquetaContacto` | whatsapp | Hoy sin dueño |
| `CampoPersonalizadoContacto` | whatsapp | Hoy sin dueño |
| `SegmentoContacto` | whatsapp | Hoy sin dueño |
| `SecuenciaWhatsApp` | whatsapp | Hoy sin dueño |
| `PipelineVenta` | whatsapp | Hoy sin dueño (alcance provisional por equipo) |
| `RespuestaRapidaGlobal` | whatsapp | Hoy de plataforma; pasa a ser por empresa |
| `WebhookSaliente` | whatsapp | Hoy sin dueño |
| `AnuncioMetaCache` | whatsapp | Caché de nombres de campañas de la cuenta publicitaria de cada empresa |
| `CredencialIntegracion` (nuevo) | seguridad | Una por proveedor y empresa (§2.3) |
| `DisponibilidadAgente` | whatsapp | Un usuario puede estar disponible en una empresa y no en otra |
| `DepartamentoChatBot` | crm | Hoy sin dueño |
| `CredencialApiChatbot`, `EndpointApiChatbot` | crm | Hoy sin dueño; guardan secretos |
| `Cliente` | crm | Ficha CRM; hoy se deriva de forma inconsistente |
| `GrupoAgenda` | agenda | Raíz de recursos, servicios y turnos |
| `Automatizacion` | automatizacion | Hoy por `usuario` |
| `ObjetoPersonalizado` | objetos | Hoy por `usuario` |
| `LlamadaVoz` | voz | Hoy sin dueño |

**Heredan por su padre (sin columna):** mensajes, estadísticas, historial de asignación,
configs por proveedor (`ConfigMeta`, `ConfigBaileys`, …), plantillas, horarios, campañas y envíos
(vía `sesion`), comentarios y reglas (vía `sesion`), etapas y cards de pipeline, nodos y
conexiones del flujo, todo lo de `AgentesIA` (vía `perfil`), recursos/servicios/turnos (vía
`GrupoAgenda`), registros de objetos personalizados.

**Quedan de plataforma (sin empresa):** `TarifaPlantillaMeta`, `Industria`, `ActividadEconomica`,
`EtapaVenta`, catálogos geográficos, `MetaWebhookHit`, `CronLogEjecucion`, `Configuracion`,
`CredencialMetaApp` (queda como app de plataforma por defecto), `ParametroSistema`, `Modulo`/`ModuloGrupo`/`GroupModulo`.

**Se eliminan al final:** `IntegranteEmpresa`, `Empresa.responsables`, `PermisosCRM`.

## 3. Cómo se resuelve la empresa activa

| Entrada | Cómo sabe la empresa |
| --- | --- |
| Petición web | `request.session['empresa_id']`, validado contra `Membresia` en un middleware nuevo (`core.custom_middleware.EmpresaActivaMiddleware`) que deja `request.empresa` y `request.membresia`. Sin membresía válida: la primera membresía activa, o la pantalla "crear empresa". |
| Selector en la cabecera | "Empresa ▾" en `base.html` y `base_chat.html`; cambia `request.session['empresa_id']`. |
| Webhooks Meta | El receptor ya resuelve la sesión por `phone_number_id` / `page_id` / `ig_id`; de ahí `sesion.empresa`. |
| Webhook Baileys | Por `session_id` de la sesión; de ahí `sesion.empresa`. |
| Consumers de Channels | En `connect()`, desde la sesión o la conversación del grupo; los nombres de grupo llevan el prefijo `empresa_{id}_`. |
| Crons | Recorren empresas activas y procesan cada una por separado. |
| Superusuario | Consola de plataforma aparte (`/plataforma/`); en la app de cliente trabaja dentro de la empresa que elija en el selector, como cualquier miembro. |

## 4. Paso de los datos actuales (comando, no migración)

Las migraciones no se versionan en este repo (`README.md`), así que el traspaso no puede ir en una
migración de datos. Va en un comando idempotente: `seguridad/management/commands/poblar_empresas.py`.

1. `--dry-run` (por defecto): no escribe nada e imprime el reporte.
2. **Empresas:** una por cada "propietario" = usuario que es `SesionWhatsApp.usuario` o que tiene
   `PerfilNegocioIA`. Nombre = `PerfilNegocioIA.nombre_empresa` o el nombre del usuario.
   Si existe un `Empresa` antiguo con ese usuario en `responsables`, se reutiliza.
3. **Membresías:** el propietario queda como `propietario`. Cada `PerfilSesionWhatsApp` activo crea
   una membresía en la empresa del dueño de esa sesión: `supervisor` si su rol es supervisor, si no
   `agente`. Un usuario en sesiones de dos dueños queda con dos membresías (es el caso que hoy
   mezcla datos).
4. **Raíces con dueño claro:** `SesionWhatsApp` por `usuario`; `Contacto` y `ConversacionWhatsApp`
   por su sesión; `PerfilNegocioIA` por `usuario`; `Automatizacion` y `ObjetoPersonalizado` por
   `usuario`.
5. **Raíces sin dueño** (etiquetas, pipelines, flujos, endpoints, etc.): por
   `usuario_creacion` → la empresa donde ese usuario es propietario; si no es propietario y tiene
   una sola membresía, esa. Si es superusuario, no tiene creador o tiene varias membresías, queda
   `empresa = NULL` y sale en el reporte como **"a revisar"**.
6. Flujos (`DepartamentoChatBot`) ligados a sesiones de una sola empresa toman esa empresa aunque
   los haya creado otro. Ligados a sesiones de varias empresas: se reportan; la opción por defecto
   es duplicarlos, uno por empresa.
7. El reporte final lista: empresas creadas, membresías, filas asignadas por modelo y filas "a
   revisar" con su id y creador.

El desarrollador corre `makemigrations` + `migrate`, luego el comando en `--dry-run`, revisa el
reporte y lo corre con `--aplicar`.

## 5. Plan de implementación

### 2a — Modelos y traspaso (sin cambio de comportamiento)
- `Empresa` ampliada, `Membresia`, `PerfilNegocioIA.empresa`, columnas `empresa` nullable de §2.4.
- `ModeloBase.save`: si el modelo tiene `empresa` y viene vacía, tomar `request.empresa` del
  request actual (`core.custom_middleware.get_current_request`).
- Comando `poblar_empresas`.
- Criterio de salida: el reporte de `--dry-run` en producción revisado por el equipo.

### 2b — Empresa activa en la web
- Middleware, selector de empresa, pantalla "crear empresa" en el registro público
  (`public/view_registro.py`).
- Los helpers de alcance que hoy usan "equipo" (`whatsapp/permisos_sesion.py`:
  `sesiones_del_usuario`, `pipelines_visibles`, `cards_pipeline_visibles`,
  `respuestas_rapidas_globales_visibles`, …; `crm/permisos_departamento.py`) cambian su
  implementación a `empresa=request.empresa` **sin cambiar su firma**, así que las vistas que ya
  los usan no se tocan. Las vistas que aún filtran a mano (`usuario_creacion`, `is_superuser`)
  pasan a usarlos.
- Pantalla Configuración → Equipo: invitar, cambiar rol, quitar miembro.

### 2c — Webhooks, consumers y crons
- Receptores de webhook y consumers resuelven la empresa por la sesión.
- `CredencialIntegracion` (§2.3), URL de webhook por empresa y validación de firma con el secreto
  de la empresa; Configuración → Integraciones.
- Crons por empresa; `Configuracion.canal_*_activo` pasa a ser por empresa (o por plan).

### 2d — Cierre
- `empresa` obligatoria en las raíces (tras resolver las filas "a revisar").
- `django-scopes` (dependencia nueva, requiere aprobación) en los managers de las raíces: una
  consulta sin empresa activa lanza error en vez de devolver todo.
- Se eliminan `IntegranteEmpresa`, `Empresa.responsables`, `PermisosCRM`, y `PerfilNegocioIA.usuario`
  deja de usarse como dueño.
- Opcional después: Row Level Security de PostgreSQL en mensajes, contactos y conversaciones.

## 6. Decisiones tomadas y preguntas abiertas

Decidido (2026-11-26):

- **Varios canales, una credencial por proveedor.** Una empresa puede tener varios números de
  WhatsApp y varias cuentas de cada red; registra una sola credencial de Meta, una de TikTok, una
  de LinkedIn, etc. (§2.3). Un mismo número o cuenta no puede estar en dos empresas.
- **1 dueño = 1 empresa.** No hay clientes con varios dueños que sean la misma empresa; el comando
  crea una empresa por propietario sin archivo de equivalencias.
- **Biblioteca de plantillas.** Los flujos (`DepartamentoChatBot`) creados por superusuario o por
  seeds quedan con `empresa = NULL` como biblioteca de plataforma: de solo lectura para las
  empresas, con un botón "Usar plantilla" que los duplica dentro de la empresa activa (reutilizar
  `_duplicar_departamento` de `crm/funciones_departamento_chatbot.py`). El paso 5 de §4 deja de
  marcarlos "a revisar": los de superusuario van a la biblioteca. El mismo criterio aplica a
  `EndpointApiChatbot` y `RespuestaRapidaGlobal` creados por superusuario.

Abiertas:

1. ¿Las empresas que no registren su propia credencial pueden seguir usando la app de Meta de la
   plataforma? Propuesta: sí, como hoy; decidir si es una condición de plan.
2. ¿El superusuario necesita ver datos de clientes en la app normal, o basta la consola de plataforma
   con suplantación auditada (`seguridad/cambiar_sesion_view.py`)?
