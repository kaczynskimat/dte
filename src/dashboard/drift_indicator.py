"""Decide whether the dashboard shows the optional ML drift indicator, and what it says.

The ML backend may add drift fields to the Redis hash ``bus:{bus_id}:state``. They are optional: a
backend without drift monitoring writes none of them. This module only holds the rules. It reads no
Redis and draws nothing: the dashboard passes it the state it already fetched and tells it whether the
stream is active, by its own check for a stopped or stale stream.

``drift_indicator`` returns ``None`` whenever nothing must be shown: no active stream, no
``ml_drift_status``, or a status it does not know. Missing data is never read as "ok".
"""

from __future__ import annotations

import math
from typing import Any, Mapping


STATUS_FIELD = "ml_drift_status"
DETECTED_FIELD = "ml_drift_detected"

# The only statuses that are shown, with the text of each.
DRIFT_LABELS = {
    "warming_up": "Drift monitoring warming up",
    "ok": "No drift detected",
    "possible_drift": "Possible model drift",
}


def _text(value: Any) -> str | None:
    """Redis values arrive as strings, or as bytes when the client does not decode them."""
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    return value.strip() if isinstance(value, str) else None


def finite_number(value: Any) -> float | None:
    """The value as a finite number, or ``None`` when it is missing, malformed, NaN or infinite."""
    if isinstance(value, bool):
        return None
    if not isinstance(value, (int, float)):
        value = _text(value)
        if not value:
            return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def whole_count(value: Any) -> int | None:
    """The value as a count (0, 1, 2, ...), or ``None`` when it is not one."""
    number = finite_number(value)
    if number is None or number < 0 or number != int(number):
        return None
    return int(number)


def drift_indicator(state: Mapping[str, Any] | None, stream_active: bool = False) -> dict[str, Any] | None:
    """What the drift indicator shows for this state, or ``None`` when it must stay hidden.

    ``stream_active`` is the dashboard's own judgement that it is receiving a live stream. It is false
    by default, so the indicator is hidden unless the caller says otherwise.

    The result has ``status``, ``label``, ``warning`` and ``detail`` (the valid numbers as one line of
    text, possibly empty), followed by each number on its own, ``None`` when it is absent or not valid.
    """
    if not stream_active or not isinstance(state, Mapping):
        return None
    status = _text(state.get(STATUS_FIELD))
    if status not in DRIFT_LABELS:
        return None
    if finite_number(state.get(DETECTED_FIELD)) == 1:
        status = "possible_drift"

    window_mae = finite_number(state.get("ml_drift_window_mae_kw"))
    if window_mae is not None and window_mae < 0:
        window_mae = None
    threshold = finite_number(state.get("ml_drift_threshold_kw"))
    if threshold is not None and threshold <= 0:
        threshold = None
    collected = whole_count(state.get("ml_drift_samples_collected"))
    required = whole_count(state.get("ml_drift_samples_required"))
    exceedances = whole_count(state.get("ml_drift_consecutive_exceedances"))
    windows = whole_count(state.get("ml_drift_confirmation_windows"))

    parts = []
    if status == "warming_up" and collected is not None and required:
        parts.append(f"{collected}/{required} samples")
    if window_mae is not None:
        parts.append(f"rolling MAE {window_mae:.1f} kW")
    if threshold is not None:
        parts.append(f"threshold {threshold:.1f} kW")
    if status != "warming_up" and exceedances is not None and windows:
        parts.append(f"{exceedances} of {windows} consecutive windows above the threshold")

    return {
        "status": status,
        "label": DRIFT_LABELS[status],
        "warning": status == "possible_drift",
        "detail": " · ".join(parts),
        "window_mae_kw": window_mae,
        "threshold_kw": threshold,
        "samples_collected": collected,
        "samples_required": required,
        "consecutive_exceedances": exceedances,
        "confirmation_windows": windows,
    }
