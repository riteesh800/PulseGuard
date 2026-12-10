"""Deterministic feature engineering from monitor check telemetry."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

FEATURE_NAMES: tuple[str, ...] = (
    "latency_ratio",
    "latency_zscore",
    "latency_slope",
    "latency_cv",
    "error_rate",
    "degraded_rate",
    "size_deviation_ratio",
    "consecutive_failures",
)


@dataclass(frozen=True, slots=True)
class TelemetrySample:
    """Lightweight immutable telemetry point used for ML training, validation, and inference."""

    success: bool
    is_degraded: bool = False
    response_time_ms: float | None = 100.0
    response_size_bytes: int | None = 512
    status_code: int | None = 200


def _clamp(value: float, low: float, high: float) -> float:
    if not math.isfinite(value):
        return low
    return max(low, min(high, value))


def extract_features(
    checks_chronological: Sequence[TelemetrySample],
    *,
    latency_threshold_ms: int | None = None,
) -> np.ndarray:
    """Extract a 1D float64 feature vector from checks ordered oldest -> newest.

    Returns an array of shape ``(len(FEATURE_NAMES),)`` with finite bounded values
    safe for model inference even on empty, single-sample, or partial telemetry.
    """
    if not checks_chronological:
        return np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float64)

    window = list(checks_chronological[-20:])
    latencies = [
        float(c.response_time_ms)
        for c in window
        if c.response_time_ms is not None and math.isfinite(float(c.response_time_ms))
    ]
    sizes = [
        float(c.response_size_bytes)
        for c in window
        if c.response_size_bytes is not None and c.response_size_bytes >= 0
    ]

    if latencies:
        raw_base = latencies[:-1] if len(latencies) > 2 else latencies
        baseline_arr = np.array(raw_base, dtype=np.float64)
        baseline_median = float(np.median(baseline_arr))
        baseline_mean = float(np.mean(baseline_arr))
        baseline_std = float(np.std(baseline_arr))
        latest_latency = latencies[-1]

        effective_baseline = max(baseline_median, 10.0)
        latency_ratio = _clamp(latest_latency / effective_baseline, 0.0, 20.0)
        latency_zscore = _clamp(
            (latest_latency - baseline_mean) / max(baseline_std, 15.0),
            -5.0,
            15.0,
        )

        # Normalized linear trend across the recent latency window
        if len(latencies) >= 3:
            x = np.arange(len(latencies), dtype=np.float64)
            y = np.array(latencies, dtype=np.float64)
            slope_raw = float(np.polyfit(x, y, 1)[0])
            latency_slope = _clamp(slope_raw / effective_baseline, -2.0, 5.0)
        else:
            latency_slope = 0.0

        window_mean = float(np.mean(np.array(latencies, dtype=np.float64)))
        window_std = float(np.std(np.array(latencies, dtype=np.float64)))
        latency_cv = _clamp(window_std / max(window_mean, 10.0), 0.0, 5.0)

        if latency_threshold_ms is not None and latency_threshold_ms > 0:
            threshold_ratio = latest_latency / float(latency_threshold_ms)
            if threshold_ratio > 1.0:
                latency_ratio = _clamp(max(latency_ratio, threshold_ratio * 1.5), 0.0, 20.0)
    else:
        # No valid latency measurements (e.g., all checks timed out / failed DNS)
        latency_ratio = 3.0 if any(not c.success for c in window) else 1.0
        latency_zscore = 2.5 if any(not c.success for c in window) else 0.0
        latency_slope = 0.0
        latency_cv = 0.0

    total = len(window)
    error_rate = sum(1 for c in window if not c.success) / float(total)
    degraded_rate = sum(1 for c in window if c.is_degraded) / float(total)

    if len(sizes) >= 2:
        size_base = float(np.median(np.array(sizes[:-1], dtype=np.float64)))
        size_deviation_ratio = _clamp(
            abs(sizes[-1] - size_base) / max(size_base, 1.0),
            0.0,
            10.0,
        )
    else:
        size_deviation_ratio = 0.0

    consec_fail = 0
    for chk in reversed(window):
        if not chk.success:
            consec_fail += 1
        else:
            break

    return np.array(
        [
            latency_ratio,
            latency_zscore,
            latency_slope,
            latency_cv,
            _clamp(error_rate, 0.0, 1.0),
            _clamp(degraded_rate, 0.0, 1.0),
            size_deviation_ratio,
            _clamp(float(consec_fail), 0.0, 20.0),
        ],
        dtype=np.float64,
    )
