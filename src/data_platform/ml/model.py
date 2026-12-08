"""HistGradientBoosting wildfire risk classifier with temporal validation and factor sensitivity."""

from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from typing import Any

import duckdb
import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from data_platform.config import Settings

FEATURE_NAMES: tuple[str, ...] = (
    "temp_c",
    "humidity_pct",
    "wind_kmh",
    "precip_mm",
    "drought_days",
    "ndvi",
    "ndvi_anomaly",
    "month_sin",
    "month_cos",
)

FEATURE_LABELS: dict[str, str] = {
    "temp_c": "Temperature (°C)",
    "humidity_pct": "Relative Humidity (%)",
    "wind_kmh": "Wind Speed (km/h)",
    "precip_mm": "Daily Precipitation (mm)",
    "drought_days": "Consecutive Drought Days",
    "ndvi": "Vegetation Index (NDVI)",
    "ndvi_anomaly": "NDVI Drought Anomaly",
    "month_sin": "Seasonality (sin)",
    "month_cos": "Seasonality (cos)",
}

# Ecological neutral reference values for per-prediction sensitivity attribution
BASELINE_VECTOR: dict[str, float] = {
    "temp_c": 21.0,
    "humidity_pct": 58.0,
    "wind_kmh": 14.0,
    "precip_mm": 2.0,
    "drought_days": 5.0,
    "ndvi": 0.62,
    "ndvi_anomaly": 0.0,
}

DECISION_THRESHOLD = 0.35


def _build_feature_matrix(
    temp_c: np.ndarray,
    humidity_pct: np.ndarray,
    wind_kmh: np.ndarray,
    precip_mm: np.ndarray,
    drought_days: np.ndarray,
    ndvi: np.ndarray,
    ndvi_anomaly: np.ndarray,
    month: np.ndarray,
) -> np.ndarray:
    angle = 2.0 * np.pi * (month.astype(np.float64) - 1.0) / 12.0
    return np.column_stack(
        [
            temp_c,
            humidity_pct,
            wind_kmh,
            precip_mm,
            drought_days,
            ndvi,
            ndvi_anomaly,
            np.sin(angle),
            np.cos(angle),
        ]
    ).astype(np.float32)


def _load_training_arrays(settings: Settings) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    glob_pattern = (settings.curated_observations_dir / "**" / "*.parquet").as_posix()
    con = duckdb.connect(":memory:")
    try:
        cols = con.execute(
            f"""
            SELECT
                year,
                month,
                temp_c,
                humidity_pct,
                wind_kmh,
                precip_mm,
                drought_days,
                ndvi,
                ndvi_anomaly,
                fire_detected
            FROM read_parquet('{glob_pattern}', hive_partitioning=true)
            """
        ).fetchnumpy()
    finally:
        con.close()

    X = _build_feature_matrix(
        cols["temp_c"],
        cols["humidity_pct"],
        cols["wind_kmh"],
        cols["precip_mm"],
        cols["drought_days"],
        cols["ndvi"],
        cols["ndvi_anomaly"],
        cols["month"],
    )
    y = cols["fire_detected"].astype(np.int8)
    years = cols["year"].astype(np.int16)
    return X, y, years


def train_fire_risk_model(settings: Settings) -> dict[str, Any]:
    """Train HistGradientBoostingClassifier with temporal holdout and save artifacts."""
    t0 = time.perf_counter()
    settings.model_dir.mkdir(parents=True, exist_ok=True)

    X, y, years = _load_training_arrays(settings)
    unique_years = sorted(int(yr) for yr in np.unique(years))

    if len(unique_years) >= 3:
        split_year = unique_years[-2]
        train_mask = years < split_year
        test_mask = years >= split_year
        split_desc = f"Temporal split: train {unique_years[0]}-{split_year - 1}, test {split_year}-{unique_years[-1]}"
    else:
        cutoff = int(len(X) * 0.75)
        train_mask = np.arange(len(X)) < cutoff
        test_mask = ~train_mask
        split_desc = "75/25 chronological split"

    X_train, y_train = X[train_mask], y[train_mask]
    X_test, y_test = X[test_mask], y[test_mask]

    model = HistGradientBoostingClassifier(
        max_iter=120,
        max_depth=6,
        learning_rate=0.07,
        l2_regularization=1.0,
        random_state=settings.etl_seed,
    )
    model.fit(X_train, y_train)

    y_prob = model.predict_proba(X_test)[:, 1]
    y_pred = (y_prob >= DECISION_THRESHOLD).astype(np.int8)

    tn, fp, fn, tp = confusion_matrix(y_test, y_pred, labels=[0, 1]).ravel()

    # Permutation importance on up to 4,000 test rows for fast startup
    rng = np.random.default_rng(settings.etl_seed)
    sample_n = min(4000, len(X_test))
    sample_idx = rng.choice(len(X_test), size=sample_n, replace=False)
    perm = permutation_importance(
        model,
        X_test[sample_idx],
        y_test[sample_idx],
        scoring="roc_auc",
        n_repeats=5,
        random_state=settings.etl_seed,
    )
    raw_imp = np.maximum(perm.importances_mean, 0.0)
    imp_sum = float(raw_imp.sum()) or 1.0
    feature_importance = sorted(
        [
            {
                "feature": name,
                "label": FEATURE_LABELS[name],
                "importance": round(float(val / imp_sum), 4),
            }
            for name, val in zip(FEATURE_NAMES, raw_imp)
        ],
        key=lambda item: item["importance"],
        reverse=True,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    model_card: dict[str, Any] = {
        "model_name": "WildfireRisk-HGB-v1",
        "algorithm": "HistGradientBoostingClassifier (scikit-learn)",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "training_duration_ms": elapsed_ms,
        "validation_strategy": split_desc,
        "decision_threshold": DECISION_THRESHOLD,
        "train_rows": int(len(X_train)),
        "test_rows": int(len(X_test)),
        "positive_rate_test_pct": round(float(y_test.mean()) * 100.0, 2),
        "features": list(FEATURE_NAMES),
        "metrics": {
            "roc_auc": round(float(roc_auc_score(y_test, y_prob)), 4),
            "pr_auc": round(float(average_precision_score(y_test, y_prob)), 4),
            "f1": round(float(f1_score(y_test, y_pred, zero_division=0)), 4),
            "precision": round(float(precision_score(y_test, y_pred, zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, y_pred, zero_division=0)), 4),
            "brier_score": round(float(brier_score_loss(y_test, y_prob)), 4),
        },
        "confusion_matrix": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
        "feature_importance": feature_importance,
    }

    joblib.dump(model, settings.model_path, compress=3)
    settings.model_card_path.write_text(json.dumps(model_card, indent=2), encoding="utf-8")
    return model_card


def ensure_model_trained(settings: Settings, force: bool = False) -> dict[str, Any]:
    """Load existing model card or train from curated Parquet lake."""
    if not force and settings.model_path.exists() and settings.model_card_path.exists():
        return json.loads(settings.model_card_path.read_text(encoding="utf-8"))
    return train_fire_risk_model(settings)


def _classify_risk_level(score: float) -> str:
    if score >= 70.0:
        return "critical"
    if score >= 45.0:
        return "high"
    if score >= 20.0:
        return "moderate"
    return "low"


class FireRiskModelService:
    """Thread-safe in-memory wrapper for wildfire risk inference + sensitivity attribution."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model_card = ensure_model_trained(settings)
        self._model: HistGradientBoostingClassifier = joblib.load(settings.model_path)

    @property
    def model_card(self) -> dict[str, Any]:
        return self._model_card

    def predict(
        self,
        *,
        temp_c: float,
        humidity_pct: float,
        wind_kmh: float,
        precip_mm: float,
        drought_days: int,
        ndvi: float,
        ndvi_anomaly: float,
        month: int,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        angle = 2.0 * math.pi * (month - 1) / 12.0
        base_row = np.array(
            [
                temp_c,
                humidity_pct,
                wind_kmh,
                precip_mm,
                float(drought_days),
                ndvi,
                ndvi_anomaly,
                math.sin(angle),
                math.cos(angle),
            ],
            dtype=np.float32,
        )

        # Build batch: row 0 = actual input; rows 1..7 = counterfactual with 1 feature neutralized
        explain_keys = list(BASELINE_VECTOR.keys())
        batch = np.tile(base_row, (1 + len(explain_keys), 1))
        for idx, key in enumerate(explain_keys, start=1):
            col_idx = FEATURE_NAMES.index(key)
            batch[idx, col_idx] = BASELINE_VECTOR[key]

        probs = self._model.predict_proba(batch)[:, 1]
        actual_prob = float(probs[0])
        risk_score = round(actual_prob * 100.0, 1)

        factors = []
        for idx, key in enumerate(explain_keys, start=1):
            delta_pts = round((actual_prob - float(probs[idx])) * 100.0, 1)
            factors.append(
                {
                    "feature": key,
                    "label": FEATURE_LABELS[key],
                    "value": round(float(base_row[FEATURE_NAMES.index(key)]), 3),
                    "baseline": BASELINE_VECTOR[key],
                    "impact_pts": delta_pts,
                    "direction": "increases_risk" if delta_pts > 0.5 else ("reduces_risk" if delta_pts < -0.5 else "neutral"),
                }
            )
        factors.sort(key=lambda item: abs(item["impact_pts"]), reverse=True)

        return {
            "probability": round(actual_prob, 4),
            "risk_score": risk_score,
            "risk_level": _classify_risk_level(risk_score),
            "alert_triggered": actual_prob >= DECISION_THRESHOLD,
            "decision_threshold": DECISION_THRESHOLD,
            "model_name": self._model_card["model_name"],
            "inference_ms": round((time.perf_counter() - t0) * 1000, 2),
            "factors": factors,
        }
