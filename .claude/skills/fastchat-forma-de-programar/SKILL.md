---
name: fastchat-forma-de-programar
description: Forma de programar obligatoria en fastchat — qué va en cada archivo, la vista con el patrón `if action` que solo orquesta, la lógica de negocio en `funciones_*.py`, la respuesta JSON única, el borrado lógico, `log()` en toda escritura y los errores. Úsala SIEMPRE antes de crear o cambiar un modelo, formulario, vista, acción o pantalla, y al revisar código o delegarlo a otro agente.
---

# Forma de programar en fastchat

Traída de Softar el 2026-12-09 y ajustada a lo que fastchat tiene. Las reglas de `CLAUDE.md` mandan sobre esta skill.
Lo comprobable lo revisa solo `scripts/validar_estructura.py`; si te frena, corrige el código.

## Orden de trabajo

1. Entiende el pedido y lee el doc del módulo en `.ai/docs/` antes de tocarlo. Si hay una duda de negocio, pregúntala.
2. Modelo en `<app>/models.py` → formulario en `<app>/forms.py` → lógica en `<app>/funciones_<tema>.py` → vista
   `<app>/view_<entidad>.py` → URL en la tupla `<app>_urls` (skill `fastchat-urls-y-menu`) → plantillas → tests → doc.
3. Las migraciones las genera y aplica el desarrollador; tú no corres `makemigrations`, `migrate` ni el servidor.
4. Antes de cerrar: `python scripts/validar_estructura.py` sin violaciones nuevas.

## Qué va en cada archivo

| Archivo | Contiene | No contiene |
|---|---|---|
| `<app>/models.py` | Campos, `*_CHOICES` a nivel de módulo (fuera de la clase), `Meta`, métodos de presentación | Efectos sobre otros modelos dentro de `save()` |
| `<app>/forms.py` | `ModelFormBase`, `clean_<campo>`, `clean` | Reglas que dependen de otras tablas de negocio |
| `<app>/funciones_<tema>.py` | Acciones de negocio y consultas que comparten varias vistas | `request`, `JsonResponse`, plantillas |
| `<app>/view_<entidad>.py` | Una función con el patrón `if action` que orquesta | Funciones auxiliares sueltas, cálculos, reglas |
| `templates/`, `static/js/<app>/` | Presentación | Decisiones de negocio |

## La vista (patrón `if action`)

```python
@login_required
@secure_module
def entidad(request):
    data = {'titulo': '...', 'modulo': '...', 'ruta': request.path}
    addData(request, data)
    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            with transaction.atomic():
                if action == 'add':
                    ...
                elif action == 'change':
                    ...
                elif action == 'delete':
                    ...
        except FormError as ex:
            res_json.append(ex.dict_error)
        except ValueError as ex:
            res_json.append({'error': True, 'message': str(ex)})
        except Exception as ex:
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            res_json.append({'error': True, 'message': 'No se pudo guardar. Intenta de nuevo.'})
        return JsonResponse(res_json, safe=False)
    elif request.method == 'GET':
        if 'action' in request.GET:
            ...
        ...listado con filtros Q(status=True) y paginador(...)...
        return render(request, 'app/entidad/listado.html', data)
```

Cada rama, en este orden: **lee** lo que llega → **resuelve** con `Modelo.objects.get(pk=..., status=True)` →
**comprueba** que el usuario puede → **guarda** o llama a una función de `funciones_*.py` → **audita** con `log(...)`
→ **responde**.

- La clave del dispatch es `action`, nunca `accion`.
- El CRUD directo va inline en su rama. Lo que cambia un estado, toca más de un modelo o se usa desde dos sitios va
  en `funciones_<tema>.py`, que recibe objetos y el `usuario`, nunca el `request`, y abre su propia transacción.
- Ningún `def` auxiliar suelto en el `view_*.py`.
- Toda acción POST que crea, cambia o elimina llama a `log(mensaje, request, 'add'|'change'|'del', obj=...)`.
- Un cambio de estado o una baja nunca va por GET.

## Respuesta JSON única

| Caso | Respuesta |
|---|---|
| POST correcto | `[{'error': False, 'to': redirectAfterPostGet(request)}]` |
| POST con formulario inválido | `raise FormError(form)` |
| POST con regla de negocio | `raise ValueError('qué pasó y cómo corregirlo')` |
| GET que devuelve datos | `JsonResponse({'result': True, ...})` o `{'result': False, 'message': '...'}` |

La clave es `message`, nunca `mensaje`. La vista no manda JavaScript para ejecutar.

## Reglas que no se negocian

- **Borrado lógico:** `obj.status = False; obj.save(request)`. Nunca `.delete()`. Todo listado, select y `get` filtra
  `status=True`. `status` no se muestra ni se edita.
- **Modelos** sobre `ModeloBase`; dinero y cantidades en `DecimalField`, nunca `FloatField`.
- **Errores:** nunca `except ...: pass` ni `print`; nunca `str(ex)` ni una traza al usuario.
- **Validar en el servidor** lo que el navegador calcula o esconde: ocultar un botón no es un permiso.
- **Acceso a pantallas:** lo dan las tablas de Seguridad (`@secure_module`). No se escribe en el código una lista de
  rutas, roles o usuarios para permitir, ocultar o renombrar pantallas.
- **Plantillas:** rutas `/static/...` (nunca `{% static %}`), sin `<style>`, sin estilos en línea, sin comentarios,
  CSS en `static/css/<app>/` con `?v`, sin `btn-outline-*`, columnas con `row` + `col-*`, copy en español.
- **Secretos:** `credenciales.json` no se lee ni se toca.

## Lo que fastchat todavía no tiene (no lo des por disponible)

Softar tiene y fastchat no: permisos por acción (`puede`, `PERMISOS_ACCION`), ids cifrados en URL (`leer_id_url`),
`auditoria_de_proceso`, el modal global `formModal`/`verDetalleModal` y `core/funciones_pdf.py`. Si una tarea los
necesita, dilo y propón traerlos; no los inventes ni los imites a medias.

## Antes de cerrar

- [ ] Cada cosa en su archivo; ningún `def` auxiliar en la vista.
- [ ] Cada acción POST resuelve con `status=True`, valida en el servidor, audita con `log()` y responde con el contrato.
- [ ] Sin `.delete()`, `print`, `except: pass`, `FloatField` ni `mensaje`.
- [ ] `python scripts/validar_estructura.py` sin violaciones nuevas; `scripts/estructura_base.json` sin tocar.
- [ ] Doc del módulo actualizada.
