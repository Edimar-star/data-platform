"""DuckDB analytical engine querying Hive-partitioned Parquet and a read-only SQL sandbox."""

from __future__ import annotations

import re
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import duckdb

from data_platform.config import Settings
from data_platform.etl.regions import REGION_BY_SLUG, REGIONS


class SQLValidationError(ValueError):
    """Raised when a user-submitted SQL query violates read-only sandbox rules."""


_FORBIDDEN_TOKENS = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|MERGE|REPLACE|DROP|ALTER|CREATE|TRUNCATE|"
    r"ATTACH|DETACH|COPY|EXPORT|IMPORT|PRAGMA|INSTALL|LOAD|CALL|SET|RESET|"
    r"EXECUTE|PREPARE|DEALLOCATE|VACUUM|CHECKPOINT|"
    r"READ_CSV|READ_CSV_AUTO|READ_PARQUET|READ_JSON|READ_JSON_AUTO|"
    r"READ_TEXT|READ_BLOB|PARQUET_SCAN|PARQUET_METADATA|GLOB|"
    r"DUCKDB_SETTINGS|DUCKDB_SECRETS|DUCKDB_EXTENSIONS|CURRENT_SETTING|GETENV"
    r")\b",
    re.IGNORECASE,
)

SQL_PRESETS: list[dict[str, str]] = [
    {
        "id": "regional-risk-ranking",
        "title": "Regional Wildfire Risk Ranking",
        "description": "Compare total detections, fire rate, temperature, and NDVI across all 6 monitored ecosystems.",
        "sql": (
            "SELECT region_label, observations, fire_detections, fire_rate_pct,\n"
            "       avg_temp_c, avg_humidity_pct, avg_ndvi, avg_fire_frp_mw\n"
            "FROM region_summary\n"
            "ORDER BY fire_rate_pct DESC"
        ),
    },
    {
        "id": "ndvi-drought-correlation",
        "title": "Drought Duration vs. Fire Rate & NDVI Stress",
        "description": "Bucket observations by consecutive dry days to quantify fire probability escalation.",
        "sql": (
            "SELECT\n"
            "  CASE\n"
            "    WHEN drought_days < 7 THEN '0-6 days'\n"
            "    WHEN drought_days < 20 THEN '7-19 days'\n"
            "    WHEN drought_days < 40 THEN '20-39 days'\n"
            "    ELSE '40+ days'\n"
            "  END AS drought_bucket,\n"
            "  COUNT(*) AS observations,\n"
            "  SUM(fire_detected) AS fires,\n"
            "  ROUND(100.0 * AVG(fire_detected), 2) AS fire_rate_pct,\n"
            "  ROUND(AVG(ndvi_anomaly), 4) AS avg_ndvi_anomaly\n"
            "FROM observations\n"
            "GROUP BY 1\n"
            "ORDER BY fire_rate_pct DESC"
        ),
    },
    {
        "id": "yearly-trend",
        "title": "Annual Climate & Wildfire Escalation (2020-2026)",
        "description": "Track multi-year warming anomalies and high-intensity fire detections.",
        "sql": (
            "SELECT year,\n"
            "       COUNT(*) AS observations,\n"
            "       SUM(fire_detected) AS total_fires,\n"
            "       SUM(CASE WHEN severity IN ('high', 'extreme') THEN 1 ELSE 0 END) AS severe_fires,\n"
            "       ROUND(AVG(temp_c), 2) AS avg_temp_c,\n"
            "       ROUND(AVG(ndvi), 3) AS avg_ndvi\n"
            "FROM observations\n"
            "GROUP BY year\n"
            "ORDER BY year ASC"
        ),
    },
    {
        "id": "extreme-hotspots",
        "title": "Top 25 Most Intense Fire Detections (FRP MW)",
        "description": "Highest Fire Radiative Power events with concurrent wind and drought conditions.",
        "sql": (
            "SELECT observed_date, region_label, ROUND(lat, 3) AS lat, ROUND(lon, 3) AS lon,\n"
            "       ROUND(frp_mw, 1) AS frp_mw, ROUND(temp_c, 1) AS temp_c,\n"
            "       ROUND(humidity_pct, 1) AS humidity_pct, ROUND(wind_kmh, 1) AS wind_kmh,\n"
            "       drought_days, ROUND(ndvi, 3) AS ndvi, severity\n"
            "FROM observations\n"
            "WHERE fire_detected = 1\n"
            "ORDER BY frp_mw DESC\n"
            "LIMIT 25"
        ),
    },
    {
        "id": "peak-months-by-region",
        "title": "Peak Fire Month per Ecosystem (Window Function)",
        "description": "Uses DuckDB QUALIFY + ROW_NUMBER() over monthly_metrics to isolate peak fire season.",
        "sql": (
            "SELECT region, month,\n"
            "       SUM(fire_detections) AS fires,\n"
            "       ROUND(AVG(avg_temp_c), 1) AS mean_temp_c,\n"
            "       ROUND(AVG(avg_ndvi), 3) AS mean_ndvi\n"
            "FROM monthly_metrics\n"
            "GROUP BY region, month\n"
            "QUALIFY ROW_NUMBER() OVER (PARTITION BY region ORDER BY SUM(fire_detections) DESC) = 1\n"
            "ORDER BY fires DESC"
        ),
    },
]


def validate_readonly_sql(raw_sql: str) -> str:
    """Validate that user SQL is a single read-only SELECT/WITH query."""
    if not raw_sql or not raw_sql.strip():
        raise SQLValidationError("SQL query cannot be empty.")

    cleaned = raw_sql.strip()
    if len(cleaned) > 2000:
        raise SQLValidationError("SQL query exceeds maximum length of 2,000 characters.")

    if "--" in cleaned or "/*" in cleaned or "*/" in cleaned:
        raise SQLValidationError("SQL comments (-- or /* */) are not allowed in the public sandbox.")

    # Allow a single optional trailing semicolon, block stacked queries
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        raise SQLValidationError("Multiple SQL statements are not allowed.")

    upper_head = cleaned[:16].upper()
    if not (upper_head.startswith("SELECT ") or upper_head.startswith("SELECT\n") or upper_head.startswith("WITH ") or upper_head.startswith("WITH\n")):
        raise SQLValidationError("Only read-only SELECT or WITH queries are permitted.")

    match = _FORBIDDEN_TOKENS.search(cleaned)
    if match:
        raise SQLValidationError(f"Forbidden SQL keyword or function detected: '{match.group(1)}'.")

    return cleaned


def _serialize_value(val: Any) -> Any:
    if isinstance(val, (date, datetime)):
        return val.isoformat()
    if isinstance(val, Decimal):
        return float(val)
    return val


class DuckDBAnalyticsEngine:
    """Executes analytical queries over Hive-partitioned Parquet and sandboxed DuckDB."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._parquet_glob = (settings.curated_observations_dir / "**" / "*.parquet").as_posix()

    def _build_where(
        self,
        region: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        severity: str | None = None,
        only_fires: bool = False,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if region and region != "all":
            if region not in REGION_BY_SLUG:
                raise ValueError(f"Unknown region: {region}")
            clauses.append("region = ?")
            params.append(region)
        if year_from is not None:
            clauses.append("year >= ?")
            params.append(year_from)
        if year_to is not None:
            clauses.append("year <= ?")
            params.append(year_to)
        if severity and severity != "all":
            if severity not in {"low", "moderate", "high", "extreme"}:
                raise ValueError(f"Unknown severity: {severity}")
            clauses.append("severity = ?")
            params.append(severity)
        if only_fires:
            clauses.append("fire_detected = 1")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where_sql, params

    def _query_parquet(self, sql: str, params: list[Any] | None = None) -> tuple[list[dict[str, Any]], float]:
        t0 = time.perf_counter()
        con = duckdb.connect(":memory:")
        try:
            con.execute(
                f"CREATE VIEW observations AS SELECT * FROM read_parquet('{self._parquet_glob}', hive_partitioning=true)"
            )
            cur = con.execute(sql, params or [])
            columns = [desc[0] for desc in cur.description]
            rows = [
                {col: _serialize_value(val) for col, val in zip(columns, row)}
                for row in cur.fetchall()
            ]
        finally:
            con.close()
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return rows, elapsed_ms

    def get_overview(
        self,
        region: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> dict[str, Any]:
        where_sql, params = self._build_where(region=region, year_from=year_from, year_to=year_to)
        rows, query_ms = self._query_parquet(
            f"""
            SELECT
                COUNT(*) AS total_observations,
                COALESCE(SUM(fire_detected), 0) AS total_fires,
                COALESCE(SUM(CASE WHEN severity IN ('high', 'extreme') THEN 1 ELSE 0 END), 0) AS severe_fires,
                ROUND(COALESCE(100.0 * AVG(fire_detected), 0), 2) AS fire_rate_pct,
                ROUND(COALESCE(AVG(temp_c), 0), 2) AS avg_temp_c,
                ROUND(COALESCE(AVG(humidity_pct), 0), 1) AS avg_humidity_pct,
                ROUND(COALESCE(AVG(ndvi), 0), 3) AS avg_ndvi,
                ROUND(COALESCE(AVG(ndvi_anomaly), 0), 4) AS avg_ndvi_anomaly,
                ROUND(COALESCE(AVG(CASE WHEN fire_detected = 1 THEN frp_mw END), 0), 1) AS avg_fire_frp_mw,
                ROUND(COALESCE(MAX(frp_mw), 0), 1) AS max_frp_mw
            FROM observations
            {where_sql}
            """,
            params,
        )
        kpis = rows[0] if rows else {}
        return {
            "kpis": kpis,
            "query_ms": query_ms,
            "engine": "duckdb-hive-parquet",
        }

    def get_region_breakdown(
        self,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> dict[str, Any]:
        where_sql, params = self._build_where(year_from=year_from, year_to=year_to)
        rows, query_ms = self._query_parquet(
            f"""
            SELECT
                region,
                MIN(region_label) AS region_label,
                COUNT(*) AS observations,
                SUM(fire_detected) AS fire_detections,
                SUM(CASE WHEN severity IN ('high', 'extreme') THEN 1 ELSE 0 END) AS severe_fires,
                ROUND(100.0 * AVG(fire_detected), 2) AS fire_rate_pct,
                ROUND(AVG(temp_c), 2) AS avg_temp_c,
                ROUND(AVG(humidity_pct), 1) AS avg_humidity_pct,
                ROUND(AVG(ndvi), 3) AS avg_ndvi,
                ROUND(COALESCE(AVG(CASE WHEN fire_detected = 1 THEN frp_mw END), 0), 1) AS avg_fire_frp_mw
            FROM observations
            {where_sql}
            GROUP BY region
            ORDER BY fire_detections DESC
            """,
            params,
        )
        enriched = []
        for row in rows:
            spec = REGION_BY_SLUG.get(row["region"])
            enriched.append(
                {
                    **row,
                    "country": spec.country if spec else "",
                    "biome": spec.biome if spec else "",
                    "lat": spec.lat if spec else 0.0,
                    "lon": spec.lon if spec else 0.0,
                }
            )
        return {"regions": enriched, "query_ms": query_ms}

    def get_timeseries(
        self,
        region: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> dict[str, Any]:
        where_sql, params = self._build_where(region=region, year_from=year_from, year_to=year_to)
        rows, query_ms = self._query_parquet(
            f"""
            SELECT
                strftime(make_date(CAST(year AS INT), CAST(month AS INT), 1), '%Y-%m') AS period,
                year,
                month,
                COUNT(*) AS observations,
                SUM(fire_detected) AS fires,
                ROUND(AVG(temp_c), 2) AS avg_temp_c,
                ROUND(AVG(humidity_pct), 1) AS avg_humidity_pct,
                ROUND(AVG(precip_mm), 2) AS avg_precip_mm,
                ROUND(AVG(ndvi), 3) AS avg_ndvi,
                ROUND(AVG(ndvi_anomaly), 4) AS avg_ndvi_anomaly
            FROM observations
            {where_sql}
            GROUP BY year, month
            ORDER BY year ASC, month ASC
            """,
            params,
        )
        return {"series": rows, "query_ms": query_ms}

    def get_hotspots(
        self,
        region: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        severity: str | None = None,
        limit: int = 350,
    ) -> dict[str, Any]:
        safe_limit = max(10, min(limit, 800))
        where_sql, params = self._build_where(
            region=region,
            year_from=year_from,
            year_to=year_to,
            severity=severity,
            only_fires=True,
        )
        rows, query_ms = self._query_parquet(
            f"""
            SELECT
                event_id,
                observed_date,
                region,
                region_label,
                ROUND(lat, 4) AS lat,
                ROUND(lon, 4) AS lon,
                ROUND(temp_c, 1) AS temp_c,
                ROUND(humidity_pct, 1) AS humidity_pct,
                ROUND(wind_kmh, 1) AS wind_kmh,
                drought_days,
                ROUND(ndvi, 3) AS ndvi,
                ROUND(frp_mw, 1) AS frp_mw,
                severity
            FROM observations
            {where_sql}
            ORDER BY frp_mw DESC
            LIMIT ?
            """,
            [*params, safe_limit],
        )
        return {"hotspots": rows, "count": len(rows), "query_ms": query_ms}

    def execute_safe_sql(self, raw_sql: str) -> dict[str, Any]:
        """Execute validated read-only SQL against the locked, external-access-disabled DuckDB file."""
        cleaned = validate_readonly_sql(raw_sql)
        max_rows = self._settings.sql_max_rows

        t0 = time.perf_counter()
        con = duckdb.connect(str(self._settings.duckdb_sandbox_path), read_only=True)
        try:
            con.execute("SET enable_external_access = false")
            con.execute("SET lock_configuration = true")
            wrapped = f"SELECT * FROM ({cleaned}) AS _sandbox_q LIMIT {max_rows}"
            cur = con.execute(wrapped)
            columns = [desc[0] for desc in cur.description]
            rows = [
                [_serialize_value(v) for v in row]
                for row in cur.fetchall()
            ]
        finally:
            con.close()

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": len(rows) >= max_rows,
            "max_rows": max_rows,
            "execution_ms": elapsed_ms,
        }

    def list_regions_catalog(self) -> list[dict[str, Any]]:
        return [r.to_dict() for r in REGIONS]
