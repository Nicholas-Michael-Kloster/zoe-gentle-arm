"""
Pure-Python stdlib compliant-force and passive slip-clutch simulator for
zoe-gentle-arm.

Educational & Research Hardware Prototype ONLY (medical_device_cleared=False,
clinical_action_authorized=False, cure_claim=False, sentience_claimed=False,
executed=False, tokens_used=0).
"""

from __future__ import annotations

import math
from typing import Any

from .specs import (
    CLUTCH_SPEC,
    DISCLAIMER_SINGLE_LINE,
    PEDIATRIC_SIZES,
    get_safety_metadata,
)

_SIZE_EFFICIENCY: dict[str, float] = {
    "small": 0.90,
    "medium": 0.92,
    "large": 0.94,
}


def _validate_finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite real number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return result


def simulate_gentle_touch(
    applied_tension_N: float,
    target_compliance_N_per_mm: float,
    size_key: str = "medium",
    clutch_limit_N: float = 2.2,
    steps: int = 50,
) -> dict[str, Any]:
    """
    Simulate quasi-static gentle-touch tendon actuation with series-elastic
    compliance and a C^1 progressive passive force-limiting clutch.

    Guarantees ``0.0 <= fingertip_force_N <= effective_clutch_limit_N <= 3.0``
    for all valid ``applied_tension_N >= 0.0`` and all target stiffnesses.
    """
    tension = _validate_finite_float(applied_tension_N, "applied_tension_N")
    if tension < 0.0:
        raise ValueError(f"applied_tension_N must be >= 0.0, got {tension}")

    k_target = _validate_finite_float(
        target_compliance_N_per_mm, "target_compliance_N_per_mm"
    )
    if k_target <= 0.0:
        raise ValueError(
            f"target_compliance_N_per_mm must be > 0.0, got {k_target}"
        )

    if not isinstance(size_key, str) or size_key not in PEDIATRIC_SIZES:
        valid = ", ".join(sorted(PEDIATRIC_SIZES))
        raise ValueError(f"Unknown size_key {size_key!r}; expected one of: {valid}")

    requested_clutch = _validate_finite_float(clutch_limit_N, "clutch_limit_N")
    if requested_clutch <= 0.0:
        raise ValueError(f"clutch_limit_N must be > 0.0, got {requested_clutch}")

    if isinstance(steps, bool) or not isinstance(steps, int) or not (1 <= steps <= 10000):
        raise ValueError(f"steps must be an int in [1, 10000], got {steps!r}")

    min_f = float(CLUTCH_SPEC["min_force_N"])
    max_f = float(CLUTCH_SPEC["max_force_N"])
    effective_clutch_limit_N = min(max_f, max(min_f, requested_clutch))
    clutch_clamped = effective_clutch_limit_N != requested_clutch

    medium_spec = PEDIATRIC_SIZES["medium"]
    size_spec = PEDIATRIC_SIZES[size_key]
    ref_index = float(medium_spec["finger_lengths_mm"]["index"])
    ref_palm = float(medium_spec["palm_width_mm"])
    index_len = float(size_spec["finger_lengths_mm"]["index"])
    palm_width = float(size_spec["palm_width_mm"])

    r_arm_mm = float(CLUTCH_SPEC["moment_arm_mm"]) * (palm_width / ref_palm)
    dx_max_mm = float(CLUTCH_SPEC["max_tendon_travel_mm"]) * (index_len / ref_index)
    eta_size = _SIZE_EFFICIENCY[size_key]

    k_t = float(CLUTCH_SPEC["tendon_stiffness_N_per_mm"])
    k_eff = (k_t * k_target) / (k_t + k_target)

    f_cap = effective_clutch_limit_N
    f_knee = float(CLUTCH_SPEC["knee_fraction"]) * f_cap
    span = f_cap - f_knee

    trajectory: list[dict[str, Any]] = []
    peak_force_N = 0.0

    for i in range(1, steps + 1):
        fraction = i / steps
        t_step = tension * fraction
        f_demand = min(t_step * eta_size, k_eff * dx_max_mm)

        if f_demand <= f_knee:
            f_tip_raw = f_demand
        elif span > 0.0:
            f_tip_raw = f_knee + span * math.tanh((f_demand - f_knee) / span)
        else:
            f_tip_raw = f_cap

        f_tip = min(round(f_tip_raw, 6), f_cap, max_f)
        f_tip = max(0.0, f_tip)
        slipped = bool(f_demand > f_cap)

        dx_tendon = f_tip / k_t
        dx_target = f_tip / k_target
        dx_flex = min(dx_max_mm, dx_target + 0.35 * dx_tendon)

        theta_pre = min(1.0, t_step / 0.5) * 12.0 if t_step > 0.0 else 0.0
        theta_total = min(
            135.0,
            theta_pre + (dx_flex / r_arm_mm) * (180.0 / math.pi),
        )

        joint_angles = {
            "mcp_deg": round(min(65.0, theta_total * 0.45), 6),
            "pip_deg": round(min(50.0, theta_total * 0.35), 6),
            "dip_deg": round(min(25.0, theta_total * 0.20), 6),
        }

        if f_tip > peak_force_N:
            peak_force_N = f_tip

        trajectory.append(
            {
                "step": i,
                "fraction": round(fraction, 6),
                "applied_tension_N": round(t_step, 6),
                "fingertip_force_N": f_tip,
                "tendon_elongation_mm": round(dx_tendon, 6),
                "target_deflection_mm": round(dx_target, 6),
                "clutch_slipped": slipped,
                "joint_angles_deg": joint_angles,
            }
        )

    final_step = trajectory[-1]
    any_slipped = any(entry["clutch_slipped"] for entry in trajectory)

    return {
        "size_key": size_key,
        "applied_tension_N": tension,
        "target_compliance_N_per_mm": k_target,
        "requested_clutch_limit_N": requested_clutch,
        "effective_clutch_limit_N": effective_clutch_limit_N,
        "clutch_clamped": clutch_clamped,
        "fingertip_force_N": final_step["fingertip_force_N"],
        "peak_force_N": peak_force_N,
        "clutch_slipped": any_slipped,
        "tendon_elongation_mm": final_step["tendon_elongation_mm"],
        "target_deflection_mm": final_step["target_deflection_mm"],
        "joint_angles_deg": dict(final_step["joint_angles_deg"]),
        "trajectory": trajectory,
        "safety_metadata": get_safety_metadata(),
        "disclaimer": DISCLAIMER_SINGLE_LINE,
    }
