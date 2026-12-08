"""FastAPI application wiring ETL bootstrap, DuckDB Parquet analytics, ML inference, and Web UI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from data_platform import __version__
from data_platform.analytics import DuckDBAnalyticsEngine, SQL_PRESETS, SQLValidationError
from data_platform.api.schemas import PredictRequest, SQLQueryRequest
from data_platform.config import Settings, get_settings
from data_platform.etl import REGION_BY_SLUG, run_etl
from data_platform.ml import FireRiskModelService

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

SANDBOX_SCHEMA = [
    {
        "table": "observations",
        "description": "Full daily geospatial climate, NDVI, and wildfire observations (Hive-partitioned Parquet lake).",
        "columns": [
            "event_id", "observed_date", "year", "month", "region", "region_label",
            "lat", "lon", "temp_c", "humidity_pct", "wind_kmh", "precip_mm",
            "drought_days", "ndvi", "ndvi_anomaly", "frp_mw", "fire_detected", "severity",
        ],
    },
    {
        "table": "region_summary",
        "description": "Pre-aggregated KPI summary per monitored ecosystem.",
        "columns": [
            "region", "region_label", "observations", "fire_detections",
            "fire_rate_pct", "avg_temp_c", "avg_humidity_pct", "avg_ndvi", "avg_fire_frp_mw",
        ],
    },
    {
        "table": "monthly_metrics",
        "description": "Monthly climate, NDVI anomaly, and wildfire counts by region.",
        "columns": [
            "year", "month", "region", "observations", "fire_detections",
            "avg_temp_c", "avg_humidity_pct", "avg_wind_kmh", "avg_precip_mm",
            "avg_ndvi", "avg_ndvi_anomaly", "max_frp_mw",
        ],
    },
]


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        manifest = run_etl(cfg)
        analytics = DuckDBAnalyticsEngine(cfg)
        ml_service = FireRiskModelService(cfg)

        application.state.settings = cfg
        application.state.manifest = manifest
        application.state.analytics = analytics
        application.state.ml = ml_service
        yield

    app = FastAPI(
        title="edmarod · Data / ML Platform",
        description=(
            "Geospatial Wildfire, Climate & NDVI Analytics Platform powered by "
            "DuckDB over Hive-partitioned Parquet, HistGradientBoosting ML, and a read-only SQL sandbox."
        ),
        version=__version__,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "https://data.edmarod.com",
            "https://edmarod.com",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def serve_ui():
        index_file = WEB_DIR / "index.html"
        if not index_file.exists():
            return {"service": "edmarod-data-platform", "docs": "/docs", "health": "/health"}
        return FileResponse(index_file)

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, Any]:
        manifest = app.state.manifest
        ml_service: FireRiskModelService = app.state.ml
        analytics: DuckDBAnalyticsEngine = app.state.analytics
        probe = analytics.execute_safe_sql("SELECT COUNT(*) AS n FROM observations")
        row_count = probe["rows"][0][0] if probe["rows"] else 0
        return {
            "status": "ok",
            "service": "edmarod-data-platform",
            "version": __version__,
            "rows_total": row_count,
            "parquet_partitions": manifest["parquet_partitions"],
            "model_name": ml_service.model_card["model_name"],
            "model_roc_auc": ml_service.model_card["metrics"]["roc_auc"],
            "duckdb_probe_ms": probe["execution_ms"],
        }

    @app.get("/api/v1/manifest", tags=["etl"])
    async def get_manifest() -> dict[str, Any]:
        return app.state.manifest

    @app.get("/api/v1/overview", tags=["analytics"])
    async def get_overview(
        region: str = Query(default="all"),
        year_from: int | None = Query(default=None, ge=2020, le=2026),
        year_to: int | None = Query(default=None, ge=2020, le=2026),
    ) -> dict[str, Any]:
        try:
            return app.state.analytics.get_overview(region=region, year_from=year_from, year_to=year_to)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/regions", tags=["analytics"])
    async def get_regions(
        year_from: int | None = Query(default=None, ge=2020, le=2026),
        year_to: int | None = Query(default=None, ge=2020, le=2026),
    ) -> dict[str, Any]:
        return app.state.analytics.get_region_breakdown(year_from=year_from, year_to=year_to)

    @app.get("/api/v1/timeseries", tags=["analytics"])
    async def get_timeseries(
        region: str = Query(default="all"),
        year_from: int | None = Query(default=None, ge=2020, le=2026),
        year_to: int | None = Query(default=None, ge=2020, le=2026),
    ) -> dict[str, Any]:
        try:
            return app.state.analytics.get_timeseries(region=region, year_from=year_from, year_to=year_to)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/hotspots", tags=["analytics"])
    async def get_hotspots(
        region: str = Query(default="all"),
        year_from: int | None = Query(default=None, ge=2020, le=2026),
        year_to: int | None = Query(default=None, ge=2020, le=2026),
        severity: str = Query(default="all"),
        limit: int = Query(default=350, ge=10, le=800),
    ) -> dict[str, Any]:
        try:
            return app.state.analytics.get_hotspots(
                region=region,
                year_from=year_from,
                year_to=year_to,
                severity=severity,
                limit=limit,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/model/card", tags=["ml"])
    async def get_model_card() -> dict[str, Any]:
        return app.state.ml.model_card

    @app.post("/api/v1/predict", tags=["ml"])
    async def predict_fire_risk(payload: PredictRequest) -> dict[str, Any]:
        return app.state.ml.predict(
            temp_c=payload.temp_c,
            humidity_pct=payload.humidity_pct,
            wind_kmh=payload.wind_kmh,
            precip_mm=payload.precip_mm,
            drought_days=payload.drought_days,
            ndvi=payload.ndvi,
            ndvi_anomaly=payload.ndvi_anomaly,
            month=payload.month,
        )

    @app.get("/api/v1/live-weather/{region}", tags=["ml"])
    async def get_live_weather(region: str) -> dict[str, Any]:
        spec = REGION_BY_SLUG.get(region)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Unknown region '{region}'")

        now_month = datetime.now(timezone.utc).month
        if cfg.enable_live_weather:
            try:
                async with httpx.AsyncClient(timeout=4.0) as client:
                    resp = await client.get(
                        "https://api.open-meteo.com/v1/forecast",
                        params={
                            "latitude": spec.lat,
                            "longitude": spec.lon,
                            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation",
                        },
                    )
                    resp.raise_for_status()
                    cur = resp.json().get("current", {})
                    if "temperature_2m" in cur:
                        temp_c = float(cur["temperature_2m"])
                        humidity = float(cur.get("relative_humidity_2m", spec.base_humidity))
                        wind = float(cur.get("wind_speed_10m", spec.base_wind_kmh))
                        precip = float(cur.get("precipitation", 0.0))
                        return {
                            "source": "open-meteo-live",
                            "region": spec.slug,
                            "region_label": spec.label,
                            "lat": spec.lat,
                            "lon": spec.lon,
                            "temp_c": round(temp_c, 1),
                            "humidity_pct": round(humidity, 1),
                            "wind_kmh": round(wind, 1),
                            "precip_mm": round(precip, 1),
                            "drought_days": 12 if precip < 1.0 else 0,
                            "ndvi": round(spec.base_ndvi, 2),
                            "ndvi_anomaly": -0.04 if temp_c > spec.base_temp_c + 4 else 0.0,
                            "month": now_month,
                        }
            except Exception:
                pass

        # Deterministic ecological fallback when offline or Open-Meteo unavailable
        return {
            "source": "ecological-baseline-fallback",
            "region": spec.slug,
            "region_label": spec.label,
            "lat": spec.lat,
            "lon": spec.lon,
            "temp_c": round(spec.base_temp_c + 4.0, 1),
            "humidity_pct": round(max(18.0, spec.base_humidity - 8.0), 1),
            "wind_kmh": round(spec.base_wind_kmh + 3.0, 1),
            "precip_mm": 0.0,
            "drought_days": 14,
            "ndvi": round(spec.base_ndvi, 2),
            "ndvi_anomaly": -0.05,
            "month": now_month,
        }

    @app.get("/api/v1/sql/presets", tags=["sql"])
    async def get_sql_presets() -> dict[str, Any]:
        return {"presets": SQL_PRESETS, "tables": SANDBOX_SCHEMA, "max_rows": cfg.sql_max_rows}

    @app.post("/api/v1/sql", tags=["sql"])
    async def run_sql(payload: SQLQueryRequest) -> dict[str, Any]:
        try:
            return app.state.analytics.execute_safe_sql(payload.sql)
        except SQLValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except duckdb.Error as exc:
            raise HTTPException(status_code=400, detail=f"DuckDB query error: {exc}") from exc

    return app


app = create_app()
