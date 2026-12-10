"""Automated ML model validation gates executed in CI on every Pull Request."""

from __future__ import annotations

import json
import math
import time
from dataclasses import asdict, dataclass

from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score

from app.ml.dataset import generate_dataset
from app.ml.features import FEATURE_NAMES, TelemetrySample
from app.ml.predictor import load_model_bundle, load_model_metadata, predict_monitor_risk
from app.ml.train import EVAL_SEED, MODEL_VERSION

MIN_ACCURACY = 0.90
MIN_PRECISION = 0.88
MIN_RECALL = 0.88
MIN_F1 = 0.88
MIN_ROC_AUC = 0.94
MAX_SINGLE_INFERENCE_MS = 50.0


@dataclass(frozen=True, slots=True)
class ModelValidationReport:
    """Result summary emitted by the CI ML model validation gate."""

    passed: bool
    model_version: str
    accuracy: float
    precision: float
    recall: float
    f1: float
    roc_auc: float
    avg_inference_ms: float
    checks: dict[str, bool]
    failures: list[str]


def validate_ml_model() -> ModelValidationReport:
    """Run schema, performance, behavioral invariant, determinism, and latency checks."""
    failures: list[str] = []
    checks: dict[str, bool] = {}

    pipeline, feature_names, model_version = load_model_bundle()
    metadata = load_model_metadata()

    schema_ok = (
        tuple(feature_names) == FEATURE_NAMES
        and tuple(metadata.get("feature_names", [])) == FEATURE_NAMES
        and model_version == MODEL_VERSION
    )
    checks["schema_and_metadata"] = schema_ok
    if not schema_ok:
        failures.append("Model schema or metadata mismatch with FEATURE_NAMES / MODEL_VERSION")

    # 1. Held-out evaluation metrics gate
    x_eval, y_eval, _ = generate_dataset(samples_per_class=250, seed=EVAL_SEED)
    y_pred = pipeline.predict(x_eval)
    y_prob = pipeline.predict_proba(x_eval)[:, 1]

    accuracy = round(float(accuracy_score(y_eval, y_pred)), 4)
    precision = round(float(precision_score(y_eval, y_pred, zero_division=0)), 4)
    recall = round(float(recall_score(y_eval, y_pred, zero_division=0)), 4)
    f1 = round(float(f1_score(y_eval, y_pred, zero_division=0)), 4)
    roc_auc = round(float(roc_auc_score(y_eval, y_prob)), 4)

    metrics_ok = (
        accuracy >= MIN_ACCURACY
        and precision >= MIN_PRECISION
        and recall >= MIN_RECALL
        and f1 >= MIN_F1
        and roc_auc >= MIN_ROC_AUC
    )
    checks["evaluation_thresholds"] = metrics_ok
    if not metrics_ok:
        failures.append(
            f"Evaluation metrics below gate: acc={accuracy}, prec={precision}, "
            f"rec={recall}, f1={f1}, roc_auc={roc_auc}"
        )

    # 2. Behavioral slice & monotonicity checks
    healthy_seq = [
        TelemetrySample(success=True, is_degraded=False, response_time_ms=85.0 + (i % 3) * 2.0)
        for i in range(12)
    ]
    drift_seq = [
        TelemetrySample(
            success=True,
            is_degraded=(i >= 8),
            response_time_ms=85.0 + i * 45.0,
        )
        for i in range(12)
    ]
    outage_seq = [
        *[TelemetrySample(success=True, response_time_ms=85.0) for _ in range(9)],
        *[
            TelemetrySample(
                success=False, is_degraded=False, response_time_ms=520.0, status_code=503
            )
            for _ in range(3)
        ],
    ]

    pred_healthy = predict_monitor_risk(healthy_seq)
    pred_drift = predict_monitor_risk(drift_seq)
    pred_outage = predict_monitor_risk(outage_seq)

    slices_ok = (
        pred_healthy.risk_score < 0.35
        and not pred_healthy.is_anomalous
        and pred_drift.risk_score >= 0.55
        and pred_drift.is_anomalous
        and pred_outage.risk_score >= 0.70
        and pred_outage.is_anomalous
        and pred_outage.risk_score >= pred_healthy.risk_score
    )
    checks["behavioral_slices_and_monotonicity"] = slices_ok
    if not slices_ok:
        failures.append(
            f"Behavioral slice failed: healthy={pred_healthy.risk_score}, "
            f"drift={pred_drift.risk_score}, outage={pred_outage.risk_score}"
        )

    # 3. Determinism & edge-case robustness
    pred_healthy_repeat = predict_monitor_risk(healthy_seq)
    pred_empty = predict_monitor_risk([])
    pred_nulls = predict_monitor_risk(
        [TelemetrySample(success=False, response_time_ms=None, response_size_bytes=None)]
    )
    robustness_ok = (
        pred_healthy.risk_score == pred_healthy_repeat.risk_score
        and pred_empty.evaluated_checks == 0
        and math.isfinite(pred_nulls.risk_score)
        and 0.0 <= pred_nulls.risk_score <= 1.0
    )
    checks["determinism_and_edge_cases"] = robustness_ok
    if not robustness_ok:
        failures.append("Determinism or edge-case robustness check failed")

    # 4. Inference latency SLA
    start = time.perf_counter()
    for _ in range(25):
        predict_monitor_risk(drift_seq)
    avg_ms = round(((time.perf_counter() - start) / 25.0) * 1000.0, 3)
    latency_ok = avg_ms <= MAX_SINGLE_INFERENCE_MS
    checks["inference_latency_sla"] = latency_ok
    if not latency_ok:
        failures.append(
            f"Average inference latency {avg_ms}ms exceeded {MAX_SINGLE_INFERENCE_MS}ms"
        )

    return ModelValidationReport(
        passed=len(failures) == 0,
        model_version=model_version,
        accuracy=accuracy,
        precision=precision,
        recall=recall,
        f1=f1,
        roc_auc=roc_auc,
        avg_inference_ms=avg_ms,
        checks=checks,
        failures=failures,
    )


if __name__ == "__main__":
    report = validate_ml_model()
    print(json.dumps(asdict(report), indent=2))
    if not report.passed:
        raise SystemExit(1)
