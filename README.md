# Data / ML Platform — Incendios, Clima y NDVI

- **Dominio:** `https://data.edmarod.com`
- **Fase:** Fase 6
- **Hosting:** VPS (Coolify + Docker + DuckDB/Parquet + S3/R2)

## Resumen

Plataforma de datos geoespaciales y machine learning en Python, Parquet y DuckDB. Datasets activos locales en SSD (500 GB) y archivos frios en almacenamiento objeto externo.

## Estandar de despliegue (edmarod.com)

- Endpoint de salud obligatorio: `GET /health` (HTTP 200)
- Secretos gestionados fuera de Git (ver `.env.example`)
- Imagenes publicadas en GHCR con tags inmutables `sha-<commit>` (cuando aplica VPS)
