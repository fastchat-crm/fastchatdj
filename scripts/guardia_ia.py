# -*- coding: utf-8 -*-
"""Hook PreToolUse: frena, antes de que ocurran, las acciones que CLAUDE.md prohibe a un asistente de IA.

Lee el JSON del hook por stdin y responde con una decision:
  deny  secretos, migraciones existentes, git destructivo, saltarse los hooks, servidor y comandos destructivos,
        commits firmados por una IA
  ask   tocar las guardias (este script, el validador, su base, los hooks, la configuracion): decide una persona
Silencioso cuando no hay nada que objetar. Solo libreria estandar.
"""
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SECRETO = re.compile(r"(credenciales(?!_template)[\w.\-]*\.json[\w.\-]*|constantes_vapid\.json|"
                     r"(?<![\w\-])vapid\.json|api_google_key\.json|[\w\-]+\.pem\b|(?<![\w\-.])\.env\b)")

GUARDIAS = ("scripts/guardia_ia.py", "scripts/validar_estructura.py", "scripts/estructura_base.json",
            ".claude/settings.json", ".githooks/")

COMANDOS = (
    (r"\bgit\b[^|;&]*\bpush\b[^|;&]*(--force\b|--force-with-lease\b|\s-f\b|\s\+\w)",
     "`git push` forzado. No se reescribe historia ya subida (CLAUDE.md, Git)."),
    (r"\bgit\b[^|;&]*\breset\b[^|;&]*--hard\b",
     "`git reset --hard` destruye trabajo sin guardar (CLAUDE.md, Git)."),
    (r"\bgit\b[^|;&]*\b(filter-branch|filter-repo)\b",
     "Reescribir la historia del repositorio (CLAUDE.md, Git)."),
    (r"\bgit\b[^|;&]*\bclean\b[^|;&]*\s-\w*f",
     "`git clean -f` borra archivos sin seguimiento que no se recuperan."),
    (r"\bgit\b[^|;&]*\b(commit|push|merge)\b[^|;&]*--no-verify\b|\bgit\b[^|;&]*\bcommit\b[^|;&]*\s-\w*n\w*\b(?!\S)",
     "Saltarse los hooks de git. El validador de estructura corre en cada commit."),
    (r"core\.hooksPath",
     "Cambiar `core.hooksPath` desactiva el validador. Lo hace una persona, no el asistente."),
    (r"\bgit\b[^|;&]*\badd\b[^|;&]*(\s-f\b|--force\b)[^|;&]*migrations|\bgit\b[^|;&]*\badd\b[^|;&]*migrations[^|;&]*(\s-f\b|--force\b)",
     "Forzar una migracion a git. Ninguna migracion viaja al repositorio (CLAUDE.md, Hard Rules)."),
    (r"manage\.py\s+(runserver|flush|sqlflush|dbshell|makemigrations|migrate)\b",
     "El asistente no corre el servidor, migraciones ni comandos destructivos de `manage.py`: los corre el "
     "desarrollador (CLAUDE.md, Hard Rules)."),
)

def responder(decision, motivo):
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": "Guardia de fastchat: " + motivo,
        },
    }))
    return 0


def relativo(ruta):
    if not ruta:
        return None
    if not os.path.isabs(ruta):
        ruta = os.path.join(REPO, ruta)
    try:
        rel = os.path.relpath(os.path.abspath(ruta), REPO).replace(os.sep, "/")
    except ValueError:
        return None
    return None if rel.startswith("..") else rel


def revisar_comando(comando):
    if SECRETO.search(comando):
        return responder("deny", "el comando nombra un archivo de secretos. No se leen ni se tocan "
                                 "(CLAUDE.md, Hard Rules); las claves necesarias estan en credenciales_template.json.")
    for patron, motivo in COMANDOS:
        if re.search(patron, comando):
            return responder("deny", motivo)
    if "--actualizar-base" in comando:
        return responder("ask", "regenerar la base del validador acepta como buenas las violaciones de hoy. "
                                "Solo lo decide el dueno del repo.")
    return 0


def revisar_archivo(herramienta, ruta):
    rel = relativo(ruta)
    if rel is None:
        return 0
    if SECRETO.search(rel):
        return responder("deny", "`%s` es un archivo de secretos. No se lee ni se modifica "
                                 "(CLAUDE.md, Hard Rules)." % rel)
    if herramienta in ("Read", "Grep", "Glob"):
        return 0
    partes = rel.split("/")
    if "migrations" in partes[:-1] and partes[-1] != "__init__.py":
        if os.path.exists(os.path.join(REPO, rel.replace("/", os.sep))):
            return responder("deny", "`%s` es una migracion existente. No se editan; el cambio va en una migracion "
                                     "nueva con makemigrations (CLAUDE.md, Hard Rules)." % rel)
        return responder("deny", "las migraciones no se escriben a mano: cambia el modelo y corre "
                                 "`makemigrations <app>` (CLAUDE.md, Hard Rules).")
    for guardia in GUARDIAS:
        if rel == guardia or (guardia.endswith("/") and rel.startswith(guardia)):
            return responder("ask", "`%s` es parte de las guardias del repo. Un cambio aqui lo aprueba una "
                                    "persona." % rel)
    return 0


def main():
    try:
        datos = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    herramienta = datos.get("tool_name") or ""
    entrada = datos.get("tool_input") or {}
    if herramienta == "Bash":
        return revisar_comando(entrada.get("command") or "")
    ruta = entrada.get("file_path") or entrada.get("notebook_path") or entrada.get("path") or ""
    return revisar_archivo(herramienta, ruta)


if __name__ == "__main__":
    sys.exit(main())
