# AGENTS.md — fastchat

Entrada para cualquier asistente de IA que no sea Claude Code (Codex, Cursor, Copilot, Gemini y otros). No repite
las reglas: dice dónde están.

1. **Lee `CLAUDE.md` completo antes de tocar nada.** Es la única fuente de reglas del repo.
2. **Skills en `.claude/skills/<nombre>/SKILL.md`.** Antes de crear o cambiar un modelo, vista, URL o pantalla lee
   `fastchat-forma-de-programar` y `fastchat-urls-y-menu`; para la interfaz, `impecable`.
3. **Antes de dar algo por terminado** corre `python scripts/validar_estructura.py`. Con violaciones nuevas el cambio
   no está terminado.

## Lo que nunca haces

- Leer o modificar `credenciales.json` ni otro archivo de secretos.
- Correr el servidor, `makemigrations`, `migrate` u otro comando de `manage.py`; editar o escribir migraciones.
- `git commit` o `git push` sin que el usuario lo pida; `git push` forzado, `git reset --hard`, `--no-verify`.
- Escribir en el código listas de rutas, roles o nombres que decidan el acceso o el menú: eso vive en las tablas.
- Editar `scripts/estructura_base.json`, correr `--actualizar-base` o tocar `scripts/guardia_ia.py`,
  `scripts/validar_estructura.py`, `.githooks/` o `.claude/settings.json` para que un cambio pase.

Si una guardia frena tu cambio, el cambio está mal: corrige el código y explica qué regla incumplía.
