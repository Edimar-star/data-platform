# Data / ML Platform — Incendios, Clima y NDVI (`data.edmarod.com`)

Plataforma geoespacial de ingeniería de datos y machine learning construida con **DuckDB**, **Apache Parquet (Hive-partitioned)**, **scikit-learn (`HistGradientBoostingClassifier`)** y **FastAPI**.

- **URL en vivo:** `https://data.edmarod.com`
- **API Swagger:** `https://data.edmarod.com/docs`
- **Healthcheck:** `GET https://data.edmarod.com/health`
- **Hosting:** VPS Ubuntu 26.04 (Coolify + Docker no-root + volumen SSD local para Parquet + Cloudflare Tunnel)

## Arquitectura

1. **Medallion ETL reproducible (`src/data_platform/etl/`):**
   - Genera y particiona ~106,000 observaciones diarias geoespaciales (2020–2026) en 6 ecosistemas (`california_sierra`, `amazon_arc`, `orinoquia_colombia`, `iberian_west`, `patagonia_andes`, `sierra_madre`).
   - Persiste capa `raw/` (zstd Parquet), capa `curated/` (Hive-partitioned `year=YYYY/region=XXXX`) y una copia materializada `analytics.duckdb` para el explorador SQL público.
2. **Motor analítico DuckDB + Sandbox SQL (`src/data_platform/analytics/`):**
   - Consultas OLAP directas sobre Parquet particionado reportando latencia real (`query_ms`).
   - Explorador SQL público en `POST /api/v1/sql` con doble defensa: validación estricta solo `SELECT`/`WITH` + conexión DuckDB `read_only=True` con `enable_external_access = false` y `lock_configuration = true`.
3. **Modelo ML de Riesgo de Incendios (`src/data_platform/ml/`):**
   - `HistGradientBoostingClassifier` entrenado con split temporal estricto (train 2020–2024, test 2025–2026), `model_card.json` con ROC-AUC, PR-AUC, F1, matriz de confusión e importancia de variables por permutación.
   - Inferencia en vivo (`POST /api/v1/predict`) con explicación contrafactual de contribución por factor y carga opcional de clima actual desde **Open-Meteo** (`GET /api/v1/live-weather/{region}`).
4. **Dashboard Web Interactivo (`src/data_platform/web/`):**
   - Mapa geoespacial con Leaflet, gráficos Clima/NDVI con Chart.js, simulador ML en tiempo real y explorador SQL read-only.

## Desarrollo local

```bash
pip install -e ".[dev]"
pytest -v
DATA_DIR=./data/parquet MODEL_DIR=./models uvicorn data_platform.api.app:app --reload --port 8000
```
