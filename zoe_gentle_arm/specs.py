"""
Canonical engineering, pediatric sizing, passive clutch, Kloster tactile safety,
and medical/ethical framing constants for zoe-gentle-arm.

Strictly pure Python stdlib.

Geometry convention for socket & liner radii in PEDIATRIC_SIZES:
    - ``proximal_radius_mm``, ``wrist_radius_mm``, and ``upper_radius_mm``
      represent the nominal residual-limb anatomical radius.
    - Socket inner bore radius = anatomical radius + ``liner_allowance_mm``
      (providing a 2.5-3.5 mm breathable washable liner allowance).
    - Socket outer shell radius = socket inner bore radius + ``socket_wall_mm``.
"""

from __future__ import annotations

import copy
from typing import Any

SAFETY_METADATA: dict[str, bool | int] = {
    "medical_device_cleared": False,
    "clinical_action_authorized": False,
    "cure_claim": False,
    "sentience_claimed": False,
    "executed": False,
    "tokens_used": 0,
}

DISCLAIMER_SINGLE_LINE: str = (
    "OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY "
    "(not a medical device; medical_device_cleared=False, "
    "clinical_action_authorized=False, cure_claim=False, "
    "sentience_claimed=False, executed=False, tokens_used=0). "
    "Real prosthetic fitting for any child requires a licensed Certified "
    "Prosthetist-Orthotist (CPO), pediatric occupational therapist (OT), "
    "and appropriate regulatory/medical review."
)

DISCLAIMER_FULL: str = (
    f"{DISCLAIMER_SINGLE_LINE}\n\n"
    "Scope & Bio-Inspired Framing:\n"
    "  This project is an open-source educational and research hardware prototype "
    "exploring a bio-inspired synthetic interface ('synthetic BSI') with passive "
    "compliant mechanics for gentle touch ('because every kid should be able to "
    "pet a cat'). It models non-sentient passive mechanical force limiting and "
    "offline tactile bounds only, with zero autonomous clinical actuation.\n\n"
    "Mandatory Clinical & Regulatory Review:\n"
    "  This prototype is NOT a cleared or approved medical device and is NOT "
    "authorized for clinical use, patient fitting, or therapeutic claims. Any "
    "real prosthetic evaluation, sizing, liner selection, or fitting for a child "
    "requires a licensed Certified Prosthetist-Orthotist (CPO), a pediatric "
    "occupational therapist (OT), and appropriate regulatory and medical review.\n\n"
    "Safety Metadata Flags:\n"
    "  medical_device_cleared=False, clinical_action_authorized=False, "
    "cure_claim=False, sentience_claimed=False, executed=False, tokens_used=0."
)

DISCLAIMER_TEXT: str = DISCLAIMER_FULL

PEDIATRIC_SIZES: dict[str, dict[str, Any]] = {
    "small": {
        "age_range_years": "4-6",
        "forearm_length_mm": 160.0,
        "proximal_radius_mm": 26.0,
        "wrist_radius_mm": 19.0,
        "liner_allowance_mm": 2.8,
        "upper_cuff_length_mm": 115.0,
        "upper_radius_mm": 29.0,
        "palm_width_mm": 54.0,
        "finger_lengths_mm": {
            "thumb": 34.0,
            "index": 46.0,
            "middle": 51.0,
            "ring": 47.0,
            "pinky": 38.0,
        },
        "growth_slot_travel_mm": 20.0,
        "joint_clearance_mm": 0.35,
        "socket_wall_mm": 3.0,
        "elbow_flexion_min_deg": 0.0,
        "elbow_flexion_max_deg": 135.0,
    },
    "medium": {
        "age_range_years": "7-9",
        "forearm_length_mm": 190.0,
        "proximal_radius_mm": 30.0,
        "wrist_radius_mm": 22.0,
        "liner_allowance_mm": 3.0,
        "upper_cuff_length_mm": 135.0,
        "upper_radius_mm": 33.5,
        "palm_width_mm": 62.0,
        "finger_lengths_mm": {
            "thumb": 40.0,
            "index": 54.0,
            "middle": 60.0,
            "ring": 55.0,
            "pinky": 44.0,
        },
        "growth_slot_travel_mm": 25.0,
        "joint_clearance_mm": 0.35,
        "socket_wall_mm": 3.0,
        "elbow_flexion_min_deg": 0.0,
        "elbow_flexion_max_deg": 135.0,
    },
    "large": {
        "age_range_years": "10-12",
        "forearm_length_mm": 225.0,
        "proximal_radius_mm": 34.5,
        "wrist_radius_mm": 25.0,
        "liner_allowance_mm": 3.2,
        "upper_cuff_length_mm": 155.0,
        "upper_radius_mm": 38.0,
        "palm_width_mm": 70.0,
        "finger_lengths_mm": {
            "thumb": 46.0,
            "index": 62.0,
            "middle": 69.0,
            "ring": 63.0,
            "pinky": 51.0,
        },
        "growth_slot_travel_mm": 30.0,
        "joint_clearance_mm": 0.35,
        "socket_wall_mm": 3.2,
        "elbow_flexion_min_deg": 0.0,
        "elbow_flexion_max_deg": 135.0,
    },
}

CLUTCH_SPEC: dict[str, float] = {
    "min_force_N": 1.5,
    "nominal_force_N": 2.2,
    "max_force_N": 3.0,
    "moment_arm_mm": 18.0,
    "tendon_stiffness_N_per_mm": 0.45,
    "detent_preload_N": 2.2,
    "knee_fraction": 0.85,
    "slip_damping_ratio": 0.15,
    "max_tendon_travel_mm": 22.0,
    "detent_cam_radius_mm": 12.0,
    "clutch_pulley_radius_mm": 9.0,
    "transmission_efficiency": 0.92,
}

KLOSTER_SAFETY_SPEC: dict[str, int | float] = {
    "grid_rows": 8,
    "grid_cols": 8,
    "default_tau": 0.55,
    "max_safe_a_tau": 18,
    "max_peak_pressure_N": 3.0,
}


def get_safety_metadata() -> dict[str, bool | int]:
    """Return a fresh copy of the canonical non-clinical safety metadata."""
    return dict(SAFETY_METADATA)


def get_size_spec(size_key: str) -> dict[str, Any]:
    """Return a deep copy of the pediatric sizing specification for ``size_key``."""
    if not isinstance(size_key, str) or size_key not in PEDIATRIC_SIZES:
        valid = ", ".join(sorted(PEDIATRIC_SIZES))
        raise ValueError(f"Unknown size_key {size_key!r}; expected one of: {valid}")
    return copy.deepcopy(PEDIATRIC_SIZES[size_key])
