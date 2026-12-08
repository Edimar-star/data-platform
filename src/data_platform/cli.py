"""CLI helper to pre-build ETL Parquet lake and train ML model offline or in cron."""

from __future__ import annotations

import json
import sys

from data_platform.config import get_settings
from data_platform.etl import run_etl
from data_platform.ml import ensure_model_trained


def main() -> int:
    force = "--force" in sys.argv
    settings = get_settings()
    manifest = run_etl(settings, force=force)
    model_card = ensure_model_trained(settings, force=force)
    print(
        json.dumps(
            {
                "etl": {
                    "rows_total": manifest["rows_total"],
                    "parquet_partitions": manifest["parquet_partitions"],
                    "curated_size_mb": manifest["curated_size_mb"],
                    "duration_ms": manifest["duration_ms"],
                },
                "ml": {
                    "model_name": model_card["model_name"],
                    "metrics": model_card["metrics"],
                    "training_duration_ms": model_card["training_duration_ms"],
                },
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
