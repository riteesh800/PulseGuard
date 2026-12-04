"""Model loading and real-time inference service for monitor health risk scoring."""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, cast

import joblib

from app.core.metrics import ML_PREDICTION_DURATION_SECONDS, ML_PREDICTIONS_TOTAL
from app.ml.features import FEATURE_NAMES, TelemetrySample, extract_features
from app.ml.train import ARTIFACTS_DIR, METADATA_FILENAME, MODEL_FILENAME

RiskLevel = Literal["low", "elevated", "high_risk"]


@dataclass(frozen=True, slots=True)
class RiskPrediction:
    """Structured ML anomaly and outage-risk assessment for a monitor."""

    risk_score: float
    risk_level: RiskLevel
    is_anomalous: bool
    contributing_factors: list[str]
    model_version: str
    evaluated_checks: int
    recommended_action: str


@lru_cache(maxsize=2)
def load_model_bundle(
    model_path: str | None = None,
) -> tuple[Any, list[str], str]:
    """Load and validate the persisted scikit-learn model bundle."""
    resolved = Path(model_path) if model_path else (ARTIFACTS_DIR / MODEL_FILENAME)
    if not resolved.exists():
        raise FileNotFoundError(
            f"ML model artifact not found at {resolved}. Run `python -m app.ml.train` first."
        )

    raw_bundle = cast(dict[str, Any], joblib.load(resolved))
    pipeline = raw_bundle["pipeline"]
    feature_names = [str(f) for f in raw_bundle["feature_names"]]
    model_version = str(raw_bundle["model_version"])

    if tuple(feature_names) != FEATURE_NAMES:
        raise ValueError(
            f"Model feature schema mismatch: expected {FEATURE_NAMES}, got {tuple(feature_names)}"
        )

    return pipeline, feature_names, model_version


def load_model_metadata(metadata_path: Path | None = None) -> dict[str, Any]:
    """Load persisted model metadata JSON."""
    resolved = metadata_path or (ARTIFACTS_DIR / METADATA_FILENAME)
    return cast(dict[str, Any], json.loads(resolved.read_text(encoding="utf-8")))


def _describe_contributing_factors(vec: list[float]) -> list[str]:
    (
        latency_ratio,
        latency_zscore,
        latency_slope,
        latency_cv,
        error_rate,
        degraded_rate,
        size_dev,
        consec_fail,
    ) = vec

    factors: list[str] = []
    if consec_fail >= 1:
        factors.append(f"{int(consec_fail)} consecutive failed probe(s)")
    if error_rate > 0.0:
        factors.append(f"Recent failure rate {round(error_rate * 100, 1)}%")
    if latency_ratio >= 1.8 or latency_zscore >= 2.0:
        factors.append(f"Latency spike ({latency_ratio:.2f}x baseline)")
    if latency_slope >= 0.10:
        factors.append("Upward latency drift trend detected")
    if latency_cv >= 0.30:
        factors.append(f"Elevated response jitter (CV {latency_cv:.2f})")
    if degraded_rate > 0.0:
        factors.append(f"Degraded latency rate {round(degraded_rate * 100, 1)}%")
    if size_dev >= 0.40:
        factors.append(f"Response body size shift ({round(size_dev * 100, 1)}%)")

    if not factors:
        factors.append("Latency, status codes, and payload size within nominal baseline")
    return factors


def predict_monitor_risk(
    checks_chronological: Sequence[TelemetrySample],
    *,
    latency_threshold_ms: int | None = None,
    model_path: Path | None = None,
) -> RiskPrediction:
    """Score recent monitor check telemetry for anomaly & outage risk."""
    start = time.perf_counter()
    pipeline, _feature_names, model_version = load_model_bundle(
        str(model_path) if model_path is not None else None
    )

    if not checks_chronological:
        prediction = RiskPrediction(
            risk_score=0.0,
            risk_level="low",
            is_anomalous=False,
            contributing_factors=["Insufficient telemetry: awaiting initial monitor probes"],
            model_version=model_version,
            evaluated_checks=0,
            recommended_action="Allow scheduled checks to establish a baseline",
        )
        ML_PREDICTIONS_TOTAL.labels(risk_level=prediction.risk_level).inc()
        ML_PREDICTION_DURATION_SECONDS.observe(time.perf_counter() - start)
        return prediction

    feature_vec = extract_features(
        checks_chronological, latency_threshold_ms=latency_threshold_ms
    )
    prob = float(pipeline.predict_proba(feature_vec.reshape(1, -1))[0, 1])
    risk_score = round(max(0.0, min(1.0, prob)), 4)

    if risk_score >= 0.70:
        risk_level: RiskLevel = "high_risk"
        recommended_action = "Investigate upstream health and verify remediation webhook readiness"
    elif risk_score >= 0.40:
        risk_level = "elevated"
        recommended_action = "Inspect latency trends and monitor for intermittent errors"
    else:
        risk_level = "low"
        recommended_action = "No action needed; endpoint operating within baseline"

    is_anomalous = risk_score >= 0.50
    factors = _describe_contributing_factors([float(v) for v in feature_vec])

    ML_PREDICTIONS_TOTAL.labels(risk_level=risk_level).inc()
    ML_PREDICTION_DURATION_SECONDS.observe(time.perf_counter() - start)

    return RiskPrediction(
        risk_score=risk_score,
        risk_level=risk_level,
        is_anomalous=is_anomalous,
        contributing_factors=factors,
        model_version=model_version,
        evaluated_checks=min(len(checks_chronological), 20),
        recommended_action=recommended_action,
    )
