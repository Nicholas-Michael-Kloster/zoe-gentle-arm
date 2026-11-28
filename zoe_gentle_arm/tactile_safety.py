"""
Pure-Python stdlib Kloster A_tau(p) tactile pressure & uncertainty safety gating
for zoe-gentle-arm.

Canonical definition:
    A_tau(p) = |{x in X : p(x) > tau}|

Educational & Research Hardware Prototype ONLY (medical_device_cleared=False,
clinical_action_authorized=False, cure_claim=False, sentience_claimed=False,
executed=False, tokens_used=0).
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from .specs import (
    DISCLAIMER_SINGLE_LINE,
    KLOSTER_SAFETY_SPEC,
    get_safety_metadata,
)


def _validate_non_negative_finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite real number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if result < 0.0:
        raise ValueError(f"{name} must be >= 0.0, got {result}")
    return result


def kloster_accessible_volume(
    pressure_field: Sequence[float],
    tau: float,
) -> int:
    """
    Compute the exact Kloster accessible volume:
        A_tau(p) = |{x in X : p(x) > tau}|

    Uses a strict ``>`` threshold comparison (``p == tau`` is not counted).
    """
    if not isinstance(pressure_field, (list, tuple)) or len(pressure_field) == 0:
        raise ValueError("pressure_field must be a non-empty list or tuple of floats")

    tau_val = _validate_non_negative_finite_float(tau, "tau")
    validated = [
        _validate_non_negative_finite_float(p, f"pressure_field[{idx}]")
        for idx, p in enumerate(pressure_field)
    ]
    return sum(1 for p in validated if p > tau_val)


def evaluate_tactile_safety(
    pressure_field: Sequence[float],
    uncertainty_field: Sequence[float] | None = None,
    tau: float = 0.55,
    max_a_tau: int = 18,
) -> dict[str, Any]:
    """
    Evaluate tactile safety over the canonical 8x8 (64-taxel) grid using
    conservative uncertainty inflation ``p_eff(x) = p(x) + u(x)``, Kloster
    accessible volume ``A_tau(p_eff) <= max_a_tau``, and peak pressure cap
    ``effective_peak_pressure_N <= 3.0 N``.
    """
    rows = int(KLOSTER_SAFETY_SPEC["grid_rows"])
    cols = int(KLOSTER_SAFETY_SPEC["grid_cols"])
    expected_cells = rows * cols

    if not isinstance(pressure_field, (list, tuple)) or len(pressure_field) != expected_cells:
        actual_len = len(pressure_field) if isinstance(pressure_field, (list, tuple)) else type(pressure_field).__name__
        raise ValueError(
            f"pressure_field must be a list or tuple of length {expected_cells} ({rows}x{cols}), got {actual_len}"
        )

    tau_val = _validate_non_negative_finite_float(tau, "tau")

    if isinstance(max_a_tau, bool) or not isinstance(max_a_tau, int) or not (0 <= max_a_tau <= expected_cells):
        raise ValueError(
            f"max_a_tau must be an int in [0, {expected_cells}], got {max_a_tau!r}"
        )

    validated_p = [
        _validate_non_negative_finite_float(p, f"pressure_field[{idx}]")
        for idx, p in enumerate(pressure_field)
    ]

    if uncertainty_field is not None:
        if not isinstance(uncertainty_field, (list, tuple)) or len(uncertainty_field) != expected_cells:
            actual_u = (
                len(uncertainty_field)
                if isinstance(uncertainty_field, (list, tuple))
                else type(uncertainty_field).__name__
            )
            raise ValueError(
                f"uncertainty_field must be a list or tuple of length {expected_cells}, got {actual_u}"
            )
        validated_u = [
            _validate_non_negative_finite_float(u, f"uncertainty_field[{idx}]")
            for idx, u in enumerate(uncertainty_field)
        ]
        effective_field = [p + u for p, u in zip(validated_p, validated_u)]
        uncertainty_applied = True
    else:
        effective_field = list(validated_p)
        uncertainty_applied = False

    a_tau_raw = kloster_accessible_volume(validated_p, tau_val)
    a_tau = kloster_accessible_volume(effective_field, tau_val)
    peak_pressure_N = max(validated_p)
    effective_peak_pressure_N = max(effective_field)
    max_peak = float(KLOSTER_SAFETY_SPEC["max_peak_pressure_N"])

    area_ok = a_tau <= max_a_tau
    peak_ok = effective_peak_pressure_N <= max_peak
    gate_open = area_ok and peak_ok

    if gate_open:
        action = "ALLOW_GENTLE_TOUCH"
        reason = "within_safe_bounds"
    else:
        action = "CLAMP_AND_SLIP"
        if not area_ok and not peak_ok:
            reason = "a_tau_and_peak_pressure_exceeded"
        elif not area_ok:
            reason = "a_tau_exceeded"
        else:
            reason = "peak_pressure_exceeded"

    return {
        "a_tau": a_tau,
        "a_tau_raw": a_tau_raw,
        "grid_size": expected_cells,
        "grid_shape": [rows, cols],
        "tau": tau_val,
        "max_a_tau": max_a_tau,
        "gate_open": gate_open,
        "action": action,
        "peak_pressure_N": round(peak_pressure_N, 6),
        "effective_peak_pressure_N": round(effective_peak_pressure_N, 6),
        "uncertainty_applied": uncertainty_applied,
        "reason": reason,
        "safety_metadata": get_safety_metadata(),
        "disclaimer": DISCLAIMER_SINGLE_LINE,
    }
