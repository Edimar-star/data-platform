"""Shared pytest fixtures for fast, deterministic end-to-end testing."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from data_platform.api import create_app
from data_platform.config import Settings


@pytest.fixture(scope="session")
def test_settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    base = tmp_path_factory.mktemp("data_platform_test")
    return Settings(
        APP_ENV="test",
        DATA_DIR=base / "parquet",
        MODEL_DIR=base / "models",
        ETL_SEED=42,
        ETL_START_YEAR=2022,
        ETL_END_YEAR=2025,
        ETL_GRID_POINTS_PER_REGION=2,
        SQL_MAX_ROWS=50,
        ENABLE_LIVE_WEATHER=False,
    )


@pytest.fixture(scope="session")
def client(test_settings: Settings) -> TestClient:
    app = create_app(test_settings)
    with TestClient(app) as test_client:
        yield test_client
