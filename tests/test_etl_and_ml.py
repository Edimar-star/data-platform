"""Tests for Medallion Parquet ETL and HistGradientBoosting wildfire risk model."""

from __future__ import annotations

from fastapi.testclient import TestClient

from data_platform.config import Settings


def test_etl_creates_raw_curated_hive_parquet_and_duckdb(client: TestClient, test_settings: Settings):
    resp = client.get("/api/v1/manifest")
    assert resp.status_code == 200
    manifest = resp.json()

    assert manifest["rows_total"] > 10_000
    assert manifest["fire_events"] > 0
    assert manifest["parquet_partitions"] == 4 * 6  # 4 years x 6 regions
    assert (test_settings.raw_dir / "observations_raw.parquet").exists()
    assert test_settings.duckdb_sandbox_path.exists()
    assert list(test_settings.curated_observations_dir.rglob("*.parquet"))


def test_model_card_meets_temporal_roc_auc_threshold(client: TestClient):
    resp = client.get("/api/v1/model/card")
    assert resp.status_code == 200
    card = resp.json()

    assert card["model_name"] == "WildfireRisk-HGB-v1"
    assert card["metrics"]["roc_auc"] >= 0.78
    assert card["train_rows"] > 0
    assert card["test_rows"] > 0
    assert len(card["feature_importance"]) == 9


def test_ml_prediction_respects_physical_monotonicity(client: TestClient):
    extreme_heat = {
        "temp_c": 41.0,
        "humidity_pct": 12.0,
        "wind_kmh": 46.0,
        "precip_mm": 0.0,
        "drought_days": 45,
        "ndvi": 0.34,
        "ndvi_anomaly": -0.15,
        "month": 8,
    }
    wet_monsoon = {
        "temp_c": 20.0,
        "humidity_pct": 88.0,
        "wind_kmh": 8.0,
        "precip_mm": 30.0,
        "drought_days": 0,
        "ndvi": 0.78,
        "ndvi_anomaly": 0.06,
        "month": 4,
    }

    r_high = client.post("/api/v1/predict", json=extreme_heat)
    r_low = client.post("/api/v1/predict", json=wet_monsoon)
    assert r_high.status_code == 200
    assert r_low.status_code == 200

    high_data = r_high.json()
    low_data = r_low.json()
    assert high_data["risk_score"] > low_data["risk_score"] + 35.0
    assert high_data["risk_level"] in {"high", "critical"}
    assert low_data["risk_level"] == "low"
    assert len(high_data["factors"]) == 7
