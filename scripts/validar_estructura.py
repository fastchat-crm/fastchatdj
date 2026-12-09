# -*- coding: utf-8 -*-
"""Valida que el codigo respete la estructura de fastchat (CLAUDE.md y skills fastchat-*).

Solo lectura, sin Django ni base de datos, solo libreria estandar.

Uso:
    python scripts/validar_estructura.py                 revisa todo el repo
    python scripts/validar_estructura.py a.py b.html     revisa esos archivos
    python scripts/validar_estructura.py --staged        revisa lo que esta en el index de git (pre-commit)
    python scripts/validar_estructura.py --hook          modo hook PostToolUse (lee el JSON por stdin)
    python scripts/validar_estructura.py --actualizar-base
                                                         acepta lo que hay hoy como deuda conocida (solo el dueno)

Lo que ya existia al activar el validador esta en scripts/estructura_base.json: una cuenta por regla y archivo.
Un archivo solo falla cuando supera su cuenta, asi nadie agrega una violacion nueva y la deuda vieja no estorba.
Sale con 1 si hay violaciones nuevas (2 en modo hook, para que el asistente las reciba).
"""
import ast
import io
import json
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(REPO, "scripts", "estructura_base.json")

SALTAR = {".git", "__pycache__", "node_modules", "venv", ".venv", "staticfiles", "media", "logs", "backups",
          ".idea", ".obsidian", "migrations", ".omc", "artifacts"}

SECRETOS = re.compile(r"(^|/)(credenciales(?!_template)[\w.\-]*\.json[\w.\-]*|constantes_vapid\.json|vapid\.json|"
                      r"api_google_key\.json|[\w\-]+\.pem|\.env)$")

REGLAS = {
    "PY00": "Error de sintaxis: el archivo no compila.",
    "PY01": "Funcion auxiliar suelta en una vista. Un `view_*.py` tiene una sola funcion con el patron `if action`; "
            "lo reutilizable va a `<app>/funciones_<tema>.py` (skill fastchat-forma-de-programar).",
    "PY02": "`.delete()` sobre datos. Eliminar es `obj.status = False; obj.save(request)` (CLAUDE.md, Soft Delete).",
    "PY03": "`*_CHOICES` dentro de la clase. Van a nivel de modulo, fuera del `class` (CLAUDE.md).",
    "PY04": "`FloatField`. Montos y cantidades usan `DecimalField` (skill fastchat-forma-de-programar).",
    "PY05": "`print(`. Usa `logger` o `salva_logs` (skill fastchat-forma-de-programar, Errores y registros).",
    "PY06": "`except ...: pass` traga el error. Registralo y responde con un mensaje (skill fastchat-forma-de-programar).",
    "PY07": "La clave del dispatch es `action`, no `accion` (CLAUDE.md, patron `if action`).",
    "PY08": "Modelo sobre `models.Model`. Los modelos heredan de `core.custom_models.ModeloBase` (CLAUDE.md).",
    "PY09": "Accion POST que guarda sin `log()`. Toda accion que crea, cambia o elimina llama a `log(...)` en su rama "
            "(CLAUDE.md, patron `if action`).",
    "PY10": "`has_perm(`. Los permisos de accion se preguntan con `puede(usuario, 'accion')` de "
            "`seguridad/funciones_permisos.py` (skill fastchat-forma-de-programar).",
    "PY11": "Clave `mensaje` en una respuesta. El contrato unico usa `message` (skill fastchat-forma-de-programar).",
    "PY12": "Test fuera de la carpeta `tests/` de su app. Van en `<app>/tests/test_*.py` (CLAUDE.md).",
    "TP01": "`{% load static %}` o `{% static %}`. Las rutas son absolutas: `/static/...` (CLAUDE.md).",
    "TP02": "Bloque `<style>` en una plantilla. El CSS va en `static/css/<app>/<pantalla>.css` (CLAUDE.md).",
    "TP03": "`btn-outline-*`. La accion secundaria usa `btn-light` o un enlace (CLAUDE.md).",
    "TP04": "Comentario en una plantilla. No se escriben comentarios en HTML ni en plantillas (CLAUDE.md).",
    "TP05": "CSS propio enlazado sin version. Lleva `?v1.0` y se sube al cambiar el archivo (CLAUDE.md).",
    "TP06": "La plantilla compara el estado con un literal. Pregunta al modelo: `{% if doc.puede_<accion> %}` "
            "(skill fastchat-forma-de-programar).",
    "TP07": "Estilo en linea (`style=\"...\"`). Va en el CSS de la pantalla (CLAUDE.md).",
    "ST01": "Comentario en un CSS propio. No se escriben comentarios en CSS (CLAUDE.md).",
    "ST02": "Degradado o `backdrop-filter`. Sin degradados ni glassmorphism (CLAUDE.md, Precedencia dura).",
    "ST03": "Comentario en un JS propio. No se escriben comentarios en JS (CLAUDE.md).",
    "ST04": "`btn-outline-*` en JS. La accion secundaria usa `btn-light` (CLAUDE.md).",
    "RP01": "Migracion en git. Ninguna migracion viaja al repositorio (CLAUDE.md, Hard Rules).",
    "RP02": "Archivo de secretos en git. Nunca se versiona (CLAUDE.md, Hard Rules).",
    "RP03": "Skills desincronizadas. Cada skill vive igual en `.claude/skills/` y `.agents/skills/` y figura en "
            "`skills-lock.json` (CLAUDE.md, Skills del proyecto).",
}

ESCRITURAS = {"save", "create", "update", "bulk_create", "bulk_update", "delete", "get_or_create",
              "update_or_create"}

PATRON_ACCION = re.compile(r"request\.(POST|GET)\s*(\[|\.get\()\s*['\"]accion['\"]")
PATRON_MENSAJE = re.compile(r"['\"]mensaje['\"]\s*:")
PATRON_STATIC = re.compile(r"\{%\s*(load\s+static\b|static\s)")
PATRON_STYLE = re.compile(r"<style\b", re.IGNORECASE)
PATRON_OUTLINE = re.compile(r"\bbtn-outline-")
PATRON_COMENTARIO_HTML = re.compile(r"<!--(?!\[if)|\{#|\{%\s*comment\b")
PATRON_CSS_SIN_VERSION = re.compile(r"href=[\"'](/static/css/[\w\-]+/[\w\-./]+\.css)[\"']")
PATRON_ESTADO = re.compile(r"\{%\s*(if|elif)\b[^%]*\.estado\s*[!=]=\s*['\"]")
PATRON_ESTILO_LINEA = re.compile(r"\sstyle\s*=\s*[\"']")
PATRON_DEGRADADO = re.compile(r"(linear|radial|conic)-gradient\(|backdrop-filter\s*:")

_apps = None


def apps():
    global _apps
    if _apps is None:
        _apps = set()
        for nombre in os.listdir(REPO):
            if nombre in SALTAR or nombre.startswith("."):
                continue
            if os.path.isfile(os.path.join(REPO, nombre, "__init__.py")):
                _apps.add(nombre)
    return _apps


def leer(ruta):
    try:
        with io.open(os.path.join(REPO, ruta.replace("/", os.sep)), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except (IOError, OSError):
        return None


def es_accion(prueba):
    return (isinstance(prueba, ast.Compare) and isinstance(prueba.left, ast.Name) and prueba.left.id == "action"
            and len(prueba.comparators) == 1 and isinstance(prueba.comparators[0], ast.Constant))


def menciona_post(prueba):
    return any(isinstance(n, ast.Constant) and n.value == "POST" for n in ast.walk(prueba))


def ramas_sin_log(funcion):
    encontradas = []
    for nodo in ast.walk(funcion):
        if not (isinstance(nodo, ast.If) and menciona_post(nodo.test)):
            continue
        for sentencia in nodo.body:
            for rama in ast.walk(sentencia):
                if not (isinstance(rama, ast.If) and es_accion(rama.test)):
                    continue
                escribe = False
                registra = False
                for parte in rama.body:
                    for llamada in ast.walk(parte):
                        if not isinstance(llamada, ast.Call):
                            continue
                        if isinstance(llamada.func, ast.Attribute) and llamada.func.attr in ESCRITURAS:
                            escribe = True
                        if isinstance(llamada.func, ast.Name) and llamada.func.id == "log":
                            registra = True
                if escribe and not registra:
                    encontradas.append((rama.lineno, "action == %r" % (rama.test.comparators[0].value,)))
    return encontradas


def revisar_python(ruta, texto):
    nombre = os.path.basename(ruta)
    partes = ruta.split("/")
    es_test = "tests" in partes[:-1] or nombre.startswith("test")
    es_script = partes[0] == "scripts" or "management" in partes
    es_vista = bool(re.match(r"(view|adm)_.*\.py$", nombre)) and partes[0] in apps()
    es_modelo = nombre.startswith("models") or "models" in partes[:-1]
    hallazgos = []

    try:
        arbol = ast.parse(texto)
    except SyntaxError as ex:
        hallazgos.append(("PY00", ruta, ex.lineno or 1, ex.msg))
        return hallazgos

    if es_vista:
        funciones = [n for n in arbol.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for extra in funciones[1:]:
            hallazgos.append(("PY01", ruta, extra.lineno, "def %s" % extra.name))
        for funcion in funciones:
            for linea, detalle in ramas_sin_log(funcion):
                hallazgos.append(("PY09", ruta, linea, detalle))

    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ClassDef):
            for sentencia in nodo.body:
                if isinstance(sentencia, ast.Assign):
                    for destino in sentencia.targets:
                        if isinstance(destino, ast.Name) and destino.id.endswith("_CHOICES"):
                            hallazgos.append(("PY03", ruta, sentencia.lineno, destino.id))
            if es_modelo and not es_test:
                for base in nodo.bases:
                    if (isinstance(base, ast.Attribute) and base.attr == "Model"
                            and isinstance(base.value, ast.Name) and base.value.id == "models"):
                        hallazgos.append(("PY08", ruta, nodo.lineno, "class %s" % nodo.name))
        elif isinstance(nodo, ast.Call) and not es_test:
            func = nodo.func
            atributo = func.attr if isinstance(func, ast.Attribute) else None
            simple = func.id if isinstance(func, ast.Name) else None
            if atributo == "delete" and not nodo.args and not nodo.keywords and nombre != "funciones_purga.py":
                hallazgos.append(("PY02", ruta, nodo.lineno, ".delete()"))
            if simple == "print" and not es_script:
                hallazgos.append(("PY05", ruta, nodo.lineno, "print("))
            if "FloatField" in (atributo, simple):
                hallazgos.append(("PY04", ruta, nodo.lineno, "FloatField"))
        elif isinstance(nodo, ast.ExceptHandler) and not es_test:
            if all(isinstance(s, ast.Pass) for s in nodo.body):
                hallazgos.append(("PY06", ruta, nodo.lineno, "except: pass"))

    if not es_test:
        for numero, linea in enumerate(texto.split("\n"), 1):
            if PATRON_ACCION.search(linea):
                hallazgos.append(("PY07", ruta, numero, linea.strip()[:80]))
            if es_vista and PATRON_MENSAJE.search(linea):
                hallazgos.append(("PY11", ruta, numero, linea.strip()[:80]))
    return hallazgos


def revisar_plantilla(ruta, texto):
    hallazgos = []
    es_correo = "/email/" in "/" + ruta
    for numero, linea in enumerate(texto.split("\n"), 1):
        corta = linea.strip()[:80]
        if PATRON_STATIC.search(linea):
            hallazgos.append(("TP01", ruta, numero, corta))
        if PATRON_STYLE.search(linea) and not es_correo:
            hallazgos.append(("TP02", ruta, numero, corta))
        if PATRON_OUTLINE.search(linea):
            hallazgos.append(("TP03", ruta, numero, corta))
        if PATRON_COMENTARIO_HTML.search(linea):
            hallazgos.append(("TP04", ruta, numero, corta))
        for enlace in PATRON_CSS_SIN_VERSION.findall(linea):
            if enlace.split("/")[3] in apps():
                hallazgos.append(("TP05", ruta, numero, enlace))
        if PATRON_ESTILO_LINEA.search(linea) and not es_correo:
            hallazgos.append(("TP07", ruta, numero, corta))
    return hallazgos


def revisar_css(ruta, texto):
    hallazgos = []
    for numero, linea in enumerate(texto.split("\n"), 1):
        if "/*" in linea:
            hallazgos.append(("ST01", ruta, numero, linea.strip()[:80]))
        if PATRON_DEGRADADO.search(linea):
            hallazgos.append(("ST02", ruta, numero, linea.strip()[:80]))
    return hallazgos


def revisar_js(ruta, texto):
    hallazgos = []
    for numero, linea in enumerate(texto.split("\n"), 1):
        limpia = linea.strip()
        if limpia.startswith("//") or limpia.startswith("/*"):
            hallazgos.append(("ST03", ruta, numero, limpia[:80]))
        if PATRON_OUTLINE.search(linea):
            hallazgos.append(("ST04", ruta, numero, limpia[:80]))
    return hallazgos


def revisable(ruta):
    partes = ruta.split("/")
    if any(p in SALTAR for p in partes):
        return None
    if ruta.endswith(".py"):
        return revisar_python
    if ruta.endswith(".html") and "templates" in partes[:-1]:
        return revisar_plantilla
    propio = len(partes) > 3 and partes[0] == "static" and partes[2] in apps() and ".min." not in partes[-1]
    if propio and partes[1] == "css" and ruta.endswith(".css"):
        return revisar_css
    if propio and partes[1] == "js" and ruta.endswith(".js"):
        return revisar_js
    return None


def revisar_archivo(ruta):
    revisor = revisable(ruta)
    if revisor is None:
        return []
    texto = leer(ruta)
    if texto is None:
        return []
    return revisor(ruta, texto)


def todos_los_archivos():
    for raiz, dirs, archivos in os.walk(REPO):
        dirs[:] = [d for d in dirs if d not in SALTAR]
        rel = os.path.relpath(raiz, REPO).replace(os.sep, "/")
        for archivo in sorted(archivos):
            yield archivo if rel == "." else rel + "/" + archivo


def git(*args):
    try:
        salida = subprocess.check_output(("git",) + args, cwd=REPO, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return None
    return [l for l in salida.decode("utf-8", "replace").split("\n") if l.strip()]


def revisar_git(rutas):
    hallazgos = []
    for ruta in rutas:
        partes = ruta.split("/")
        if "migrations" in partes[:-1] and partes[-1] != "__init__.py":
            hallazgos.append(("RP01", ruta, 1, "migracion versionada"))
        if SECRETOS.search(ruta):
            hallazgos.append(("RP02", ruta, 1, "secreto versionado"))
    return hallazgos


def revisar_skills():
    hallazgos = []
    claude = os.path.join(REPO, ".claude", "skills")
    agentes = os.path.join(REPO, ".agents", "skills")
    if not os.path.isdir(claude) or not os.path.isdir(agentes):
        return hallazgos
    en_claude = set(d for d in os.listdir(claude) if os.path.isdir(os.path.join(claude, d)))
    en_agentes = set(d for d in os.listdir(agentes) if os.path.isdir(os.path.join(agentes, d)))
    try:
        with io.open(os.path.join(REPO, "skills-lock.json"), encoding="utf-8") as fh:
            en_lock = set(json.load(fh).get("skills", {}))
    except (IOError, OSError, ValueError):
        en_lock = None
    for nombre in sorted(en_claude | en_agentes):
        if nombre not in en_claude:
            hallazgos.append(("RP03", ".agents/skills/" + nombre, 1, "falta en .claude/skills/"))
            continue
        if nombre not in en_agentes:
            hallazgos.append(("RP03", ".claude/skills/" + nombre, 1, "falta en .agents/skills/"))
            continue
        if en_lock is not None and nombre not in en_lock:
            hallazgos.append(("RP03", ".claude/skills/" + nombre, 1, "falta en skills-lock.json"))
        for raiz, _dirs, archivos in os.walk(os.path.join(claude, nombre)):
            for archivo in archivos:
                uno = os.path.join(raiz, archivo)
                otro = os.path.join(agentes, os.path.relpath(uno, claude))
                rel = os.path.relpath(uno, REPO).replace(os.sep, "/")
                try:
                    with open(uno, "rb") as a, open(otro, "rb") as b:
                        if a.read().replace(b"\r\n", b"\n") != b.read().replace(b"\r\n", b"\n"):
                            hallazgos.append(("RP03", rel, 1, "distinto de su copia en .agents/skills/"))
                except (IOError, OSError):
                    hallazgos.append(("RP03", rel, 1, "falta su copia en .agents/skills/"))
    return hallazgos


def cargar_base():
    try:
        with io.open(BASE, encoding="utf-8") as fh:
            return json.load(fh).get("aceptadas", {})
    except (IOError, OSError, ValueError):
        return {}


def agrupar(hallazgos):
    grupos = {}
    for h in hallazgos:
        grupos.setdefault((h[0], h[1]), []).append(h)
    return grupos


def nuevas(hallazgos, base):
    resultado = []
    for (regla, ruta), lista in sorted(agrupar(hallazgos).items()):
        aceptadas = base.get(regla + "|" + ruta, 0)
        if len(lista) > aceptadas:
            resultado.append((regla, ruta, aceptadas, sorted(lista, key=lambda h: h[2])))
    return resultado


def informe(grupos):
    lineas = []
    for regla, ruta, aceptadas, lista in grupos:
        lineas.append("[%s] %s" % (regla, REGLAS[regla]))
        if aceptadas:
            lineas.append("  %s tenia %d aceptadas y ahora tiene %d: sobra %d."
                          % (ruta, aceptadas, len(lista), len(lista) - aceptadas))
        for _regla, _ruta, numero, detalle in lista:
            lineas.append("  %s:%d  %s" % (ruta, numero, detalle))
    return "\n".join(lineas)


def ruta_del_hook():
    try:
        datos = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return None
    entrada = datos.get("tool_input") or {}
    respuesta = datos.get("tool_response") or {}
    if not isinstance(respuesta, dict):
        respuesta = {}
    ruta = respuesta.get("filePath") or entrada.get("file_path") or ""
    if not ruta:
        return None
    try:
        relativo = os.path.relpath(os.path.abspath(ruta), REPO).replace(os.sep, "/")
    except ValueError:
        return None
    return None if relativo.startswith("..") else relativo


def main(argv):
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")

    base = cargar_base()

    if "--hook" in argv:
        ruta = ruta_del_hook()
        if not ruta:
            return 0
        grupos = nuevas(revisar_archivo(ruta), base)
        if not grupos:
            return 0
        sys.stderr.write("Estructura de fastchat: el cambio rompe reglas del repo. Corrigelo ahora, sin tocar "
                         "scripts/estructura_base.json.\n" + informe(grupos) + "\n")
        return 2

    hallazgos = []
    if "--staged" in argv:
        rutas = git("diff", "--cached", "--name-only", "--diff-filter=ACMR") or []
        hallazgos.extend(revisar_git(rutas))
        completo = False
    else:
        rutas = [os.path.relpath(os.path.abspath(a), REPO).replace(os.sep, "/")
                 for a in argv if not a.startswith("--")]
        completo = not rutas
        if completo:
            rutas = list(todos_los_archivos())
            hallazgos.extend(revisar_git(git("ls-files") or []))
            hallazgos.extend(revisar_skills())
    for ruta in rutas:
        hallazgos.extend(revisar_archivo(ruta))

    if "--actualizar-base" in argv:
        if not completo:
            print("--actualizar-base solo se usa sobre todo el repo, sin archivos ni --staged.")
            return 1
        aceptadas = {}
        for (regla, ruta), lista in agrupar(hallazgos).items():
            if not regla.startswith("RP") and regla != "PY00":
                aceptadas[regla + "|" + ruta] = len(lista)
        with io.open(BASE, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({
                "nota": "Deuda aceptada al activar el validador: cuenta por regla y archivo. Solo baja. "
                        "La regenera el dueno del repo con --actualizar-base; un asistente de IA no la toca.",
                "aceptadas": aceptadas,
            }, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        print("Base actualizada: %d entradas, %d hallazgos aceptados." % (len(aceptadas), sum(aceptadas.values())))
        return 0

    grupos = nuevas(hallazgos, base)
    if completo:
        ruta_hooks = git("config", "core.hooksPath")
        if ruta_hooks is not None and ruta_hooks != [".githooks"]:
            print("Aviso: los hooks de git no estan activos en este clon. Activalos una vez con:\n"
                  "  git config core.hooksPath .githooks")
        elif ruta_hooks is None and os.path.isdir(os.path.join(REPO, ".git")):
            print("Aviso: los hooks de git no estan activos en este clon. Activalos una vez con:\n"
                  "  git config core.hooksPath .githooks")
    if not grupos:
        print("Estructura correcta: %d archivos revisados, sin violaciones nuevas." % len(rutas))
        return 0
    print(informe(grupos))
    total = sum(len(g[3]) - g[2] for g in grupos)
    print("\n%d violaciones nuevas en %d archivos. Corrige el codigo; la base no se toca para pasar." %
          (total, len(set(g[1] for g in grupos))))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
