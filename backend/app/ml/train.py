"""Model training and evaluation script for PulseGuard outage risk prediction."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.ml.dataset import generate_dataset
from app.ml.features import FEATURE_NAMES

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_FILENAME = "outage_risk_model.joblib"
METADATA_FILENAME = "model_metadata.json"
MODEL_VERSION = "1.0.0"
TRAIN_SEED = 42
EVAL_SEED = 2026


def build_pipeline(random_state: int = TRAIN_SEED) -> Pipeline:
    """Create the scikit-learn preprocessing and classification pipeline."""
    return Pipeline(
        steps=[
            ("scaler", StandardScaler()),
            (
                "clf",
                RandomForestClassifier(
                    n_estimators=120,
                    max_depth=8,
                    min_samples_leaf=3,
                    class_weight="balanced",
                    random_state=random_state,
                    n_jobs=1,
                ),
            ),
        ]
    )


def train_and_evaluate(
    *,
    output_dir: Path | None = None,
    train_samples_per_class: int = 500,
    eval_samples_per_class: int = 250,
    train_seed: int = TRAIN_SEED,
    eval_seed: int = EVAL_SEED,
) -> dict[str, Any]:
    """Train the outage risk model, evaluate on held-out telemetry, and persist artifacts."""
    target_dir = output_dir or ARTIFACTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    x_train, y_train, _ = generate_dataset(
        samples_per_class=train_samples_per_class, seed=train_seed
    )
    x_eval, y_eval, _ = generate_dataset(
        samples_per_class=eval_samples_per_class, seed=eval_seed
    )

    pipeline = build_pipeline(random_state=train_seed)
    pipeline.fit(x_train, y_train)

    y_pred = pipeline.predict(x_eval)
    y_prob = pipeline.predict_proba(x_eval)[:, 1]
    tn, fp, fn, tp = confusion_matrix(y_eval, y_pred).ravel()

    metrics = {
        "accuracy": round(float(accuracy_score(y_eval, y_pred)), 4),
        "precision": round(float(precision_score(y_eval, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_eval, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_eval, y_pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_eval, y_prob)), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }

    model_path = target_dir / MODEL_FILENAME
    metadata_path = target_dir / METADATA_FILENAME

    bundle = {
        "pipeline": pipeline,
        "feature_names": list(FEATURE_NAMES),
        "model_version": MODEL_VERSION,
    }
    joblib.dump(bundle, model_path, compress=3)

    metadata: dict[str, Any] = {
        "model_name": "pulseguard_outage_risk_rf",
        "model_version": MODEL_VERSION,
        "algorithm": "StandardScaler + RandomForestClassifier",
        "feature_names": list(FEATURE_NAMES),
        "train_samples": int(len(y_train)),
        "eval_samples": int(len(y_eval)),
        "train_seed": train_seed,
        "eval_seed": eval_seed,
        "trained_at_utc": datetime.now(UTC).isoformat(),
        "metrics": metrics,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return metadata


if __name__ == "__main__":
    result = train_and_evaluate()
    print(json.dumps(result, indent=2))
