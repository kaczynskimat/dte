"""Detect sustained degradation in online power forecasts."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable
from typing import Any

import numpy as np
import pandas as pd


DRIFT_WINDOW_SECONDS = 600
DRIFT_CONFIRMATION_SECONDS = 60
DRIFT_PERCENTILE = 0.995


def rolling_mae(errors: Iterable[float], window_size: int) -> pd.Series:
    """Return the rolling mean absolute error for consecutive forecasts."""
    if window_size <= 0:
        raise ValueError("drift window size must be greater than zero")
    values = pd.Series(np.abs(np.asarray(list(errors), dtype=float)))
    if not np.isfinite(values).all():
        raise ValueError("drift calibration errors must be finite")
    return values.rolling(window=window_size, min_periods=window_size).mean()


def calibrate_drift_threshold(
    validation_errors: Iterable[float],
    window_size: int = DRIFT_WINDOW_SECONDS,
    percentile: float = DRIFT_PERCENTILE,
) -> float:
    """Calibrate the drift threshold from validation rolling MAE values."""
    if not 0 < percentile < 1:
        raise ValueError("drift percentile must be between zero and one")
    calibration_values = rolling_mae(validation_errors, window_size).dropna()
    if calibration_values.empty:
        raise ValueError("validation data is shorter than the drift window")
    return float(calibration_values.quantile(percentile))


class DriftMonitor:
    """Flag forecast error that remains above validation levels."""

    def __init__(
        self,
        threshold_kw: float,
        window_size: int = DRIFT_WINDOW_SECONDS,
        confirmation_windows: int = DRIFT_CONFIRMATION_SECONDS,
    ) -> None:
        if not math.isfinite(threshold_kw) or threshold_kw <= 0:
            raise ValueError("drift threshold must be a positive finite number")
        if window_size <= 0:
            raise ValueError("drift window size must be greater than zero")
        if confirmation_windows <= 0:
            raise ValueError("drift confirmation must be greater than zero")

        self.threshold_kw = float(threshold_kw)
        self.window_size = int(window_size)
        self.confirmation_windows = int(confirmation_windows)
        self.errors: deque[float] = deque(maxlen=self.window_size)
        self.consecutive_exceedances = 0

    def reset(self) -> None:
        """Discard observations after a discontinuity in the replay."""
        self.errors.clear()
        self.consecutive_exceedances = 0

    def result(self) -> dict[str, Any]:
        """Return the current Redis-ready monitoring state."""
        result: dict[str, Any] = {
            "drift_status": "warming_up",
            "drift_detected": 0,
            "drift_threshold_kw": self.threshold_kw,
            "drift_samples_collected": len(self.errors),
            "drift_samples_required": self.window_size,
            "drift_confirmation_windows": self.confirmation_windows,
            "drift_consecutive_exceedances": self.consecutive_exceedances,
        }
        if len(self.errors) < self.window_size:
            return result

        window_mae = float(sum(self.errors) / self.window_size)
        detected = self.consecutive_exceedances >= self.confirmation_windows
        result.update({
            "drift_status": "possible_drift" if detected else "ok",
            "drift_detected": int(detected),
            "drift_window_mae_kw": window_mae,
        })
        return result

    def update(self, absolute_error_kw: float) -> dict[str, Any]:
        """Add one evaluated forecast and return the updated drift state."""
        error = float(absolute_error_kw)
        if not math.isfinite(error) or error < 0:
            raise ValueError("absolute forecast error must be finite and non-negative")

        self.errors.append(error)
        if len(self.errors) == self.window_size:
            window_mae = sum(self.errors) / self.window_size
            if window_mae > self.threshold_kw:
                self.consecutive_exceedances += 1
            else:
                self.consecutive_exceedances = 0
        return self.result()
