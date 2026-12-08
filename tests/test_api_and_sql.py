"""Tests for FastAPI endpoints, DuckDB Parquet queries, and SQL sandbox security."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_health_and_ui_endpoints(client: TestClient):
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["rows_total"] > 10_000
    assert body["model_roc_auc"] >= 0.78

    ui = client.get("/")
    assert ui.status_code == 200
    assert "EDMAROD · DATA / ML PLATFORM" in ui.text


def test_analytics_endpoints_return_duckdb_results(client: TestClient):
    ov = client.get("/api/v1/overview?region=california_sierra&year_from=2022&year_to=2025")
    assert ov.status_code == 200
    assert ov.json()["kpis"]["total_observations"] > 0
    assert ov.json()["query_ms"] >= 0

    regions = client.get("/api/v1/regions")
    assert regions.status_code == 200
    assert len(regions.json()["regions"]) == 6

    ts = client.get("/api/v1/timeseries?region=amazon_arc")
    assert ts.status_code == 200
    assert len(ts.json()["series"]) >= 40

    hotspots = client.get("/api/v1/hotspots?severity=high&limit=25")
    assert hotspots.status_code == 200
    assert hotspots.json()["count"] <= 25

    weather = client.get("/api/v1/live-weather/california_sierra")
    assert weather.status_code == 200
    assert weather.json()["region"] == "california_sierra"


def test_invalid_region_returns_400(client: TestClient):
    resp = client.get("/api/v1/overview?region=nonexistent_region")
    assert resp.status_code == 400


def test_sql_presets_all_execute_cleanly(client: TestClient):
    presets_resp = client.get("/api/v1/sql/presets")
    assert presets_resp.status_code == 200
    presets = presets_resp.json()["presets"]
    assert len(presets) >= 5

    for preset in presets:
        res = client.post("/api/v1/sql", json={"sql": preset["sql"]})
        assert res.status_code == 200, f"Preset {preset['id']} failed: {res.text}"
        payload = res.json()
        assert payload["row_count"] > 0
        assert len(payload["columns"]) > 0


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DROP TABLE observations",
        "DELETE FROM observations WHERE 1=1",
        "INSERT INTO observations VALUES (1)",
        "SELECT * FROM read_csv_auto('/etc/passwd')",
        "SELECT * FROM read_parquet('/etc/passwd')",
        "COPY observations TO '/tmp/pwn.csv'",
        "PRAGMA database_list",
        "SELECT 1; DROP TABLE observations",
        "SELECT 1 -- inline comment",
        "CALL duckdb_settings()",
        "ATTACH '/tmp/evil.db' AS evil",
        "SELECT getenv('PATH')",
    ],
)
def test_sql_sandbox_blocks_dangerous_queries(client: TestClient, malicious_sql: str):
    resp = client.post("/api/v1/sql", json={"sql": malicious_sql})
    assert resp.status_code == 400
