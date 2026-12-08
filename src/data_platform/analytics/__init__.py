"""DuckDB Parquet OLAP queries and sandboxed read-only SQL explorer."""

from .duckdb_engine import DuckDBAnalyticsEngine, SQL_PRESETS, SQLValidationError, validate_readonly_sql

__all__ = [
    "DuckDBAnalyticsEngine",
    "SQL_PRESETS",
    "SQLValidationError",
    "validate_readonly_sql",
]
