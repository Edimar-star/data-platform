"""Reproducible Medallion ETL pipeline: Raw -> Curated Hive Parquet -> DuckDB Sandbox."""

from __future__ import annotations

import json
import os
import shutil
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from data_platform.config import Settings
from data_platform.etl.regions import REGIONS


def _build_date_axis(start_year: int, end_year: int) -> tuple[list[date], np.ndarray, np.ndarray, np.ndarray]:
    start = date(start_year, 1, 1)
    end = date(end_year, 11, 30)
    total_days = (end - start).days + 1
    dates = [start + timedelta(days=i) for i in range(total_days)]
    years = np.array([d.year for d in dates], dtype=np.int16)
    months = np.array([d.month for d in dates], dtype=np.int8)
    day_of_year = np.array([d.timetuple().tm_yday for d in dates], dtype=np.int16)
    return dates, years, months, day_of_year


def _compute_drought_streaks(precip_mm: np.ndarray) -> np.ndarray:
    """Compute consecutive dry days (< 1.5 mm rain) along a 1D daily series."""
    streaks = np.zeros(len(precip_mm), dtype=np.int16)
    count = 0
    for idx, rain in enumerate(precip_mm):
        if rain < 1.5:
            count = min(count + 1, 180)
        else:
            count = 0
        streaks[idx] = count
    return streaks


def generate_observations_table(settings: Settings) -> pa.Table:
    """Generate a deterministic, physically grounded geospatial climate-NDVI-fire dataset."""
    rng = np.random.default_rng(settings.etl_seed)
    dates, years, months, doy = _build_date_axis(settings.etl_start_year, settings.etl_end_year)
    n_days = len(dates)
    n_points = settings.etl_grid_points_per_region

    cols: dict[str, list] = {
        "event_id": [],
        "observed_date": [],
        "year": [],
        "month": [],
        "region": [],
        "region_label": [],
        "lat": [],
        "lon": [],
        "temp_c": [],
        "humidity_pct": [],
        "wind_kmh": [],
        "precip_mm": [],
        "drought_days": [],
        "ndvi": [],
        "ndvi_anomaly": [],
        "frp_mw": [],
        "fire_detected": [],
        "severity": [],
    }

    # Global multi-year climate warming & El Nino-like cycle (2023-2024 hotter/drier)
    year_anomaly = np.where((years == 2023) | (years == 2024), 1.35, 0.0) + (years - settings.etl_start_year) * 0.14

    event_counter = 1
    for region in REGIONS:
        peak_doy = (region.peak_dry_month - 1) * 30.4 + 15.0
        # +1 at peak dry season, -1 at peak wet season
        season = np.cos(2.0 * np.pi * (doy - peak_doy) / 365.25)

        for pt in range(n_points):
            cell_lat = region.lat + rng.uniform(-region.lat_spread, region.lat_spread)
            cell_lon = region.lon + rng.uniform(-region.lon_spread, region.lon_spread)
            cell_temp_offset = rng.normal(0.0, 1.1)
            cell_ndvi_offset = rng.normal(0.0, 0.04)

            # Daily temperature with synoptic weather wave + noise
            synoptic = np.sin(np.arange(n_days) * 0.23 + pt * 1.1) * 2.2
            temp_c = (
                region.base_temp_c
                + region.temp_amp_c * season
                + year_anomaly
                + cell_temp_offset
                + synoptic
                + rng.normal(0.0, 2.4, size=n_days)
            )
            temp_c = np.clip(temp_c, -4.0, 47.0).astype(np.float32)

            # Precipitation higher in wet season, rare during dry peak
            rain_prob = np.clip(0.34 - 0.24 * season - 0.03 * (year_anomaly > 1.0), 0.03, 0.72)
            has_rain = rng.random(n_days) < rain_prob
            precip_mm = np.where(has_rain, rng.gamma(shape=1.6, scale=7.5, size=n_days), 0.0)
            precip_mm = np.clip(precip_mm, 0.0, 120.0).astype(np.float32)

            drought_days = _compute_drought_streaks(precip_mm)

            # Relative humidity drops with heat, dry season, and drought
            humidity_pct = (
                region.base_humidity
                - 14.5 * season
                - 0.28 * drought_days
                + 0.65 * np.minimum(precip_mm, 25.0)
                + rng.normal(0.0, 6.5, size=n_days)
            )
            humidity_pct = np.clip(humidity_pct, 8.0, 98.0).astype(np.float32)

            # Wind speed (km/h) with occasional dry gusts
            wind_kmh = (
                region.base_wind_kmh
                + 4.0 * np.maximum(season, 0.0)
                + rng.gamma(shape=2.0, scale=3.2, size=n_days)
                - 4.5
            )
            wind_kmh = np.clip(wind_kmh, 2.0, 82.0).astype(np.float32)

            # NDVI vegetation index (drops during sustained drought/dry season)
            ndvi_baseline = region.base_ndvi - 0.09 * season + cell_ndvi_offset
            ndvi_stress = -0.0028 * np.minimum(drought_days, 75) - 0.015 * (year_anomaly > 1.0)
            ndvi = np.clip(
                ndvi_baseline + ndvi_stress + rng.normal(0.0, 0.025, size=n_days),
                0.08,
                0.92,
            ).astype(np.float32)
            ndvi_anomaly = (ndvi - ndvi_baseline).astype(np.float32)

            # Physically grounded fire ignition log-odds
            fuel_factor = np.where((ndvi >= 0.22) & (ndvi <= 0.78), 0.45, -0.35)
            logit = (
                region.fire_bias
                + 0.145 * (temp_c - 26.0)
                - 0.068 * (humidity_pct - 42.0)
                + 0.048 * (wind_kmh - 18.0)
                + 0.046 * np.minimum(drought_days, 60)
                - 6.2 * ndvi_anomaly
                - 0.42 * np.minimum(precip_mm, 12.0)
                + fuel_factor
                + rng.normal(0.0, 0.45, size=n_days)
            )
            fire_prob = 1.0 / (1.0 + np.exp(-np.clip(logit, -20.0, 20.0)))
            fire_detected = (rng.random(n_days) < fire_prob).astype(np.int8)

            # Fire Radiative Power (MW) only when fire detected
            intensity = np.clip(
                (temp_c - 15.0) * 1.8 + wind_kmh * 1.4 + drought_days * 1.1 + rng.gamma(2.0, 18.0, size=n_days),
                8.0,
                420.0,
            )
            frp_mw = np.where(fire_detected == 1, intensity, 0.0).astype(np.float32)

            severity = np.where(
                fire_detected == 0,
                "none",
                np.where(
                    frp_mw >= 190.0,
                    "extreme",
                    np.where(frp_mw >= 115.0, "high", np.where(frp_mw >= 55.0, "moderate", "low")),
                ),
            )

            # Subtle jitter around cell coordinates so hotspots spread naturally on the map
            lats = (cell_lat + rng.normal(0.0, 0.09, size=n_days)).astype(np.float32)
            lons = (cell_lon + rng.normal(0.0, 0.09, size=n_days)).astype(np.float32)

            ids = np.arange(event_counter, event_counter + n_days, dtype=np.int64)
            event_counter += n_days

            cols["event_id"].append(pa.array(ids, type=pa.int64()))
            cols["observed_date"].append(pa.array(dates, type=pa.date32()))
            cols["year"].append(pa.array(years, type=pa.int16()))
            cols["month"].append(pa.array(months, type=pa.int8()))
            cols["region"].append(pa.array([region.slug] * n_days, type=pa.string()))
            cols["region_label"].append(pa.array([region.label] * n_days, type=pa.string()))
            cols["lat"].append(pa.array(lats, type=pa.float32()))
            cols["lon"].append(pa.array(lons, type=pa.float32()))
            cols["temp_c"].append(pa.array(temp_c, type=pa.float32()))
            cols["humidity_pct"].append(pa.array(humidity_pct, type=pa.float32()))
            cols["wind_kmh"].append(pa.array(wind_kmh, type=pa.float32()))
            cols["precip_mm"].append(pa.array(precip_mm, type=pa.float32()))
            cols["drought_days"].append(pa.array(drought_days, type=pa.int16()))
            cols["ndvi"].append(pa.array(ndvi, type=pa.float32()))
            cols["ndvi_anomaly"].append(pa.array(ndvi_anomaly, type=pa.float32()))
            cols["frp_mw"].append(pa.array(frp_mw, type=pa.float32()))
            cols["fire_detected"].append(pa.array(fire_detected, type=pa.int8()))
            cols["severity"].append(pa.array(severity.tolist(), type=pa.string()))

    return pa.table({name: pa.chunked_array(chunks) for name, chunks in cols.items()})


def _dir_size_mb(path: Path) -> float:
    total = sum(p.stat().st_size for p in path.rglob("*.parquet") if p.is_file())
    return round(total / (1024 * 1024), 3)


def _build_duckdb_sandbox(curated_obs_dir: Path, sandbox_path: Path) -> None:
    """Materialize curated Parquet lake into a read-only DuckDB file for the SQL Explorer."""
    tmp_path = sandbox_path.with_suffix(".duckdb.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    glob_pattern = (curated_obs_dir / "**" / "*.parquet").as_posix()
    con = duckdb.connect(str(tmp_path))
    try:
        con.execute(
            f"""
            CREATE TABLE observations AS
            SELECT * FROM read_parquet('{glob_pattern}', hive_partitioning=true);
            """
        )
        con.execute(
            """
            CREATE TABLE region_summary AS
            SELECT
                region,
                MIN(region_label) AS region_label,
                COUNT(*) AS observations,
                SUM(fire_detected) AS fire_detections,
                ROUND(100.0 * AVG(fire_detected), 2) AS fire_rate_pct,
                ROUND(AVG(temp_c), 2) AS avg_temp_c,
                ROUND(AVG(humidity_pct), 2) AS avg_humidity_pct,
                ROUND(AVG(ndvi), 3) AS avg_ndvi,
                ROUND(AVG(CASE WHEN fire_detected = 1 THEN frp_mw END), 1) AS avg_fire_frp_mw
            FROM observations
            GROUP BY region
            ORDER BY fire_detections DESC;
            """
        )
        con.execute(
            """
            CREATE TABLE monthly_metrics AS
            SELECT
                year,
                month,
                region,
                COUNT(*) AS observations,
                SUM(fire_detected) AS fire_detections,
                ROUND(AVG(temp_c), 2) AS avg_temp_c,
                ROUND(AVG(humidity_pct), 2) AS avg_humidity_pct,
                ROUND(AVG(wind_kmh), 2) AS avg_wind_kmh,
                ROUND(AVG(precip_mm), 2) AS avg_precip_mm,
                ROUND(AVG(ndvi), 3) AS avg_ndvi,
                ROUND(AVG(ndvi_anomaly), 4) AS avg_ndvi_anomaly,
                ROUND(MAX(frp_mw), 1) AS max_frp_mw
            FROM observations
            GROUP BY year, month, region
            ORDER BY year, month, region;
            """
        )
    finally:
        con.close()

    os.replace(tmp_path, sandbox_path)


def run_etl(settings: Settings, force: bool = False) -> dict:
    """Run full Medallion ETL if artifacts are missing or force=True."""
    if not force and settings.manifest_path.exists() and settings.duckdb_sandbox_path.exists():
        return json.loads(settings.manifest_path.read_text(encoding="utf-8"))

    t0 = time.perf_counter()
    settings.raw_dir.mkdir(parents=True, exist_ok=True)
    settings.curated_dir.mkdir(parents=True, exist_ok=True)

    table = generate_observations_table(settings)

    # 1. Raw layer (single immutable zstd Parquet snapshot)
    raw_file = settings.raw_dir / "observations_raw.parquet"
    pq.write_table(table, raw_file, compression="zstd")

    # 2. Curated layer (Hive-partitioned by year and region)
    curated_obs = settings.curated_observations_dir
    if curated_obs.exists():
        shutil.rmtree(curated_obs)
    curated_obs.mkdir(parents=True, exist_ok=True)

    partitioning = ds.partitioning(
        pa.schema([("year", pa.int16()), ("region", pa.string())]),
        flavor="hive",
    )
    ds.write_dataset(
        table,
        base_dir=str(curated_obs),
        format="parquet",
        partitioning=partitioning,
        existing_data_behavior="overwrite_or_ignore",
    )

    # 3. Read-only DuckDB sandbox file for safe public SQL queries
    _build_duckdb_sandbox(curated_obs, settings.duckdb_sandbox_path)

    parquet_files = list(curated_obs.rglob("*.parquet"))
    fire_sum = int(np.sum(table["fire_detected"].to_numpy(zero_copy_only=False)))
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

    manifest = {
        "pipeline_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "duration_ms": elapsed_ms,
        "rows_total": table.num_rows,
        "fire_events": fire_sum,
        "fire_rate_pct": round((fire_sum / max(table.num_rows, 1)) * 100.0, 2),
        "regions": [r.slug for r in REGIONS],
        "year_range": [settings.etl_start_year, settings.etl_end_year],
        "parquet_partitions": len(parquet_files),
        "raw_size_mb": round(raw_file.stat().st_size / (1024 * 1024), 3),
        "curated_size_mb": _dir_size_mb(curated_obs),
        "duckdb_sandbox_mb": round(settings.duckdb_sandbox_path.stat().st_size / (1024 * 1024), 3),
        "storage_layers": {
            "raw": str(raw_file),
            "curated_parquet": str(curated_obs),
            "duckdb_sandbox": str(settings.duckdb_sandbox_path),
            "cold_archive_bucket": settings.object_storage_bucket or "optional-r2-archive",
        },
    }
    settings.manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
