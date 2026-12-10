"""Reproducible synthetic monitoring telemetry generator for ML training & validation."""

from __future__ import annotations

import numpy as np

from app.ml.features import TelemetrySample, extract_features


def _make_healthy_window(rng: np.random.Generator, noisy: bool = False) -> list[TelemetrySample]:
    base_lat = float(rng.uniform(35.0, 320.0))
    base_size = int(rng.integers(256, 8192))
    length = int(rng.integers(10, 21))
    samples: list[TelemetrySample] = []
    for idx in range(length):
        jitter = rng.normal(1.0, 0.10 if noisy else 0.05)
        lat = max(5.0, base_lat * float(jitter))
        if noisy and idx == length - 1 and rng.random() < 0.35:
            lat *= float(rng.uniform(1.15, 1.45))
        size = max(64, int(base_size * float(rng.normal(1.0, 0.03))))
        samples.append(
            TelemetrySample(
                success=True,
                is_degraded=False,
                response_time_ms=round(lat, 2),
                response_size_bytes=size,
                status_code=200,
            )
        )
    return samples


def _make_latency_drift_window(rng: np.random.Generator) -> list[TelemetrySample]:
    base_lat = float(rng.uniform(40.0, 260.0))
    base_size = int(rng.integers(256, 4096))
    length = int(rng.integers(12, 21))
    slope_factor = float(rng.uniform(0.12, 0.32))
    samples: list[TelemetrySample] = []
    for idx in range(length):
        growth = 1.0 + max(0, idx - 3) * slope_factor
        lat = max(5.0, base_lat * growth * float(rng.normal(1.0, 0.06)))
        degraded = idx >= length - 4 and growth >= 1.8
        samples.append(
            TelemetrySample(
                success=True,
                is_degraded=degraded,
                response_time_ms=round(lat, 2),
                response_size_bytes=base_size,
                status_code=200,
            )
        )
    return samples


def _make_flaky_degraded_window(rng: np.random.Generator) -> list[TelemetrySample]:
    base_lat = float(rng.uniform(50.0, 300.0))
    base_size = int(rng.integers(512, 6000))
    length = int(rng.integers(10, 21))
    samples: list[TelemetrySample] = []
    for idx in range(length):
        unstable = idx >= length // 2 and rng.random() < 0.65
        if unstable:
            failed = rng.random() < 0.45
            lat = float(base_lat * rng.uniform(2.2, 5.5))
            size = int(base_size * rng.uniform(0.1, 0.4)) if failed else int(base_size * 0.7)
            samples.append(
                TelemetrySample(
                    success=not failed,
                    is_degraded=not failed,
                    response_time_ms=round(lat, 2),
                    response_size_bytes=max(0, size),
                    status_code=503 if failed else 200,
                )
            )
        else:
            samples.append(
                TelemetrySample(
                    success=True,
                    is_degraded=False,
                    response_time_ms=round(base_lat * float(rng.normal(1.0, 0.08)), 2),
                    response_size_bytes=base_size,
                    status_code=200,
                )
            )
    return samples


def _make_outage_onset_window(rng: np.random.Generator) -> list[TelemetrySample]:
    base_lat = float(rng.uniform(40.0, 280.0))
    base_size = int(rng.integers(256, 4096))
    length = int(rng.integers(10, 21))
    fail_tail = int(rng.integers(2, min(6, length)))
    samples: list[TelemetrySample] = []
    for idx in range(length):
        if idx >= length - fail_tail:
            timed_out = rng.random() < 0.4
            samples.append(
                TelemetrySample(
                    success=False,
                    is_degraded=False,
                    response_time_ms=None if timed_out else round(base_lat * 4.5, 2),
                    response_size_bytes=0 if timed_out else 48,
                    status_code=None if timed_out else 503,
                )
            )
        else:
            samples.append(
                TelemetrySample(
                    success=True,
                    is_degraded=False,
                    response_time_ms=round(base_lat * float(rng.normal(1.0, 0.07)), 2),
                    response_size_bytes=base_size,
                    status_code=200,
                )
            )
    return samples


def generate_dataset(
    *,
    samples_per_class: int = 300,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Generate a balanced, reproducible labeled dataset of monitor check windows.

    Labels:
        - ``0``: Healthy / nominal operation (including minor harmless jitter)
        - ``1``: Anomalous / elevated outage risk (latency drift, flakiness, outage onset)
    """
    rng = np.random.default_rng(seed)
    features: list[np.ndarray] = []
    labels: list[int] = []
    regimes: list[str] = []

    half_healthy = samples_per_class // 2
    for _ in range(half_healthy):
        features.append(extract_features(_make_healthy_window(rng, noisy=False)))
        labels.append(0)
        regimes.append("healthy")

    for _ in range(samples_per_class - half_healthy):
        features.append(extract_features(_make_healthy_window(rng, noisy=True)))
        labels.append(0)
        regimes.append("healthy_noisy")

    per_anom = samples_per_class // 3
    remainder = samples_per_class - per_anom * 3
    for _ in range(per_anom):
        features.append(extract_features(_make_latency_drift_window(rng)))
        labels.append(1)
        regimes.append("latency_drift")

    for _ in range(per_anom):
        features.append(extract_features(_make_flaky_degraded_window(rng)))
        labels.append(1)
        regimes.append("flaky_degraded")

    for _ in range(per_anom + remainder):
        features.append(extract_features(_make_outage_onset_window(rng)))
        labels.append(1)
        regimes.append("outage_onset")

    x_arr = np.vstack(features).astype(np.float64)
    y_arr = np.array(labels, dtype=np.int64)

    perm = rng.permutation(len(y_arr))
    shuffled_regimes = [regimes[int(idx)] for idx in perm]
    return x_arr[perm], y_arr[perm], shuffled_regimes
