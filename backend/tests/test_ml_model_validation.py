"""Automated ML model validation tests run on every Pull Request."""

from __future__ import annotations

import json
import math
from pathlib import Path

from app.ml.dataset import generate_dataset
from app.ml.features import FEATURE_NAMES, TelemetrySample, extract_features
from app.ml.predictor import load_model_bundle, load_model_metadata, predict_monitor_risk
from app.ml.train import EVAL_SEED, MODEL_VERSION, train_and_evaluate
from app.ml.validation import (
    MIN_ACCURACY,
    MIN_F1,
    MIN_PRECISION,
    MIN_RECALL,
    MIN_ROC_AUC,
    validate_ml_model,
)


def test_ml_model_validation_gate_passes() -> None:
    """Verify the bundled model artifact clears all quality, schema, and SLA gates."""
    report = validate_ml_model()
    assert report.passed, f"ML model validation failed: {report.failures}"
    assert report.model_version == MODEL_VERSION
    assert report.accuracy >= MIN_ACCURACY
    assert report.precision >= MIN_PRECISION
    assert report.recall >= MIN_RECALL
    assert report.f1 >= MIN_F1
    assert report.roc_auc >= MIN_ROC_AUC
    assert all(report.checks.values())


def test_ml_feature_extraction_invariants() -> None:
    """Verify feature extraction produces finite bounded vectors across edge cases."""
    empty_vec = extract_features([])
    assert empty_vec.shape == (len(FEATURE_NAMES),)
    assert all(math.isfinite(float(v)) for v in empty_vec)

    single_fail = extract_features(
        [TelemetrySample(success=False, response_time_ms=None, response_size_bytes=None)]
    )
    assert single_fail.shape == (len(FEATURE_NAMES),)
    assert all(math.isfinite(float(v)) for v in single_fail)
    assert single_fail[4] == 1.0  # error_rate == 1.0
    assert single_fail[7] == 1.0  # consecutive_failures == 1.0


def test_ml_behavioral_monotonicity_and_risk_tiers() -> None:
    """Verify nominal telemetry stays low risk and progressive degradation escalates risk."""
    nominal = [
        TelemetrySample(success=True, is_degraded=False, response_time_ms=90.0 + (i % 2) * 3.0)
        for i in range(15)
    ]
    degraded = [
        TelemetrySample(
            success=True,
            is_degraded=(i >= 10),
            response_time_ms=90.0 + i * 50.0,
        )
        for i in range(15)
    ]
    failing = [
        *[TelemetrySample(success=True, response_time_ms=95.0) for _ in range(11)],
        *[
            TelemetrySample(success=False, response_time_ms=600.0, status_code=503)
            for _ in range(4)
        ],
    ]

    pred_nom = predict_monitor_risk(nominal)
    pred_deg = predict_monitor_risk(degraded)
    pred_fail = predict_monitor_risk(failing)

    assert pred_nom.risk_level == "low"
    assert not pred_nom.is_anomalous
    assert pred_deg.is_anomalous
    assert pred_fail.risk_level == "high_risk"
    assert pred_fail.risk_score >= pred_nom.risk_score


def test_ml_training_reproducibility(tmp_path: Path) -> None:
    """Verify training pipeline reproduces model artifacts deterministically within CI gates."""
    meta = train_and_evaluate(
        output_dir=tmp_path,
        train_samples_per_class=200,
        eval_samples_per_class=120,
        train_seed=42,
        eval_seed=EVAL_SEED,
    )
    assert meta["metrics"]["f1"] >= MIN_F1
    assert meta["metrics"]["roc_auc"] >= MIN_ROC_AUC

    pipeline, fnames, version = load_model_bundle(str(tmp_path / "outage_risk_model.joblib"))
    assert tuple(fnames) == FEATURE_NAMES
    assert version == MODEL_VERSION

    saved_meta = json.loads((tmp_path / "model_metadata.json").read_text(encoding="utf-8"))
    assert saved_meta["metrics"] == meta["metrics"]

    x_eval, y_eval, _ = generate_dataset(samples_per_class=60, seed=EVAL_SEED)
    preds = pipeline.predict(x_eval)
    assert len(preds) == len(y_eval)

    bundled_meta = load_model_metadata()
    assert bundled_meta["model_version"] == MODEL_VERSION
