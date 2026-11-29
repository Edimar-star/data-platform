# Contexto del Repositorio: `data-platform` (Ecosistema `edmarod.com`)

- **Rol:** Proyecto 3 — Data / ML Platform (incendios, clima, NDVI) en data.edmarod.com.
- **Stack:** Python, ETL reproducible, datos geoespaciales, Parquet, DuckDB (datasets activos en SSD 500 GB), almacenamiento frío en S3/R2, ML y API/visualización.
- **Foco clave:** Consultas rápidas con DuckDB sobre Parquet, exponer GET /health y evitar subir datasets grandes a Git.
- **Docs bajo demanda:** README.md

## Reglas obligatorias (Gemini/Antigravity, Claude Code y OpenCode)
1. **Flujo Git estricto:** nunca trabajar directo sobre `main` ni modificar entornos `dev`/`prod` directamente. Crear rama (`feat/...`, `fix/...`, `docs/...`, `chore/...`) y abrir PR en GitHub.
2. **Commits atómicos y pequeños:** divide el trabajo en varios commits enfocados (< ~300 líneas de lógica por commit). Mensajes cortos en formato Conventional Commits (<=72 chars), ej.: `feat(data-platform): add health endpoint`.
3. **Seguridad:** jamás leer, imprimir ni commitear `.env`, secretos o datos reales de terceros.
4. **Ahorro de tokens:** lee solo los archivos necesarios para la tarea actual; ignora lockfiles, builds y datasets pesados.
5. **Trazabilidad:** al cerrar un hito o decisión importante, sugiere una breve actualización en `../docs-hub/content/build-log/`.
