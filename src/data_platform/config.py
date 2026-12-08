"""Centralized application settings loaded from environment variables."""

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = Field(default="production", alias="APP_ENV")
    port: int = Field(default=8000, alias="PORT")
    data_dir: Path = Field(default=Path("/data/parquet"), alias="DATA_DIR")
    model_dir: Path = Field(default=Path("/data/models"), alias="MODEL_DIR")

    etl_seed: int = Field(default=42, alias="ETL_SEED")
    etl_start_year: int = Field(default=2020, alias="ETL_START_YEAR")
    etl_end_year: int = Field(default=2026, alias="ETL_END_YEAR")
    etl_grid_points_per_region: int = Field(default=7, alias="ETL_GRID_POINTS_PER_REGION")

    sql_max_rows: int = Field(default=200, alias="SQL_MAX_ROWS")
    enable_live_weather: bool = Field(default=True, alias="ENABLE_LIVE_WEATHER")
    object_storage_bucket: str = Field(default="", alias="OBJECT_STORAGE_BUCKET")

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def curated_dir(self) -> Path:
        return self.data_dir / "curated"

    @property
    def curated_observations_dir(self) -> Path:
        return self.curated_dir / "observations"

    @property
    def manifest_path(self) -> Path:
        return self.curated_dir / "etl_manifest.json"

    @property
    def duckdb_sandbox_path(self) -> Path:
        return self.curated_dir / "analytics.duckdb"

    @property
    def model_path(self) -> Path:
        return self.model_dir / "fire_risk_model.joblib"

    @property
    def model_card_path(self) -> Path:
        return self.model_dir / "model_card.json"


def get_settings() -> Settings:
    return Settings()
