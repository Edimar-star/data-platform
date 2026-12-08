"""Pydantic request/response schemas for the Data/ML Platform API."""

from pydantic import BaseModel, Field


class PredictRequest(BaseModel):
    temp_c: float = Field(..., ge=-20.0, le=55.0, description="Air temperature in Celsius")
    humidity_pct: float = Field(..., ge=1.0, le=100.0, description="Relative humidity (%)")
    wind_kmh: float = Field(..., ge=0.0, le=140.0, description="Surface wind speed (km/h)")
    precip_mm: float = Field(0.0, ge=0.0, le=300.0, description="Daily precipitation (mm)")
    drought_days: int = Field(14, ge=0, le=365, description="Consecutive dry days (<1.5 mm)")
    ndvi: float = Field(0.45, ge=0.0, le=1.0, description="Normalized Difference Vegetation Index")
    ndvi_anomaly: float = Field(-0.06, ge=-0.5, le=0.5, description="Deviation from seasonal NDVI baseline")
    month: int = Field(8, ge=1, le=12, description="Calendar month (1-12)")


class SQLQueryRequest(BaseModel):
    sql: str = Field(..., min_length=6, max_length=2000, description="Read-only SELECT/WITH DuckDB SQL query")
