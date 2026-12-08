"""ETL package for geospatial climate, NDVI, and wildfire observations."""

from .pipeline import run_etl
from .regions import REGIONS, REGION_BY_SLUG, RegionSpec

__all__ = ["REGIONS", "REGION_BY_SLUG", "RegionSpec", "run_etl"]
