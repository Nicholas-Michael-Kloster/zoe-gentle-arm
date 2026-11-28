"""
zoe_gentle_arm — Open-Source Educational & Research Hardware Prototype ONLY.

Bio-inspired synthetic interface ("synthetic BSI") for a pediatric gentle-touch
prosthetic arm research showcase ("because every kid should be able to pet a cat").

Safety & Regulatory Notice:
    medical_device_cleared=False | clinical_action_authorized=False |
    cure_claim=False | sentience_claimed=False | executed=False | tokens_used=0
    Real prosthetic fitting for any child requires a licensed Certified
    Prosthetist-Orthotist (CPO), pediatric occupational therapist (OT), and
    appropriate regulatory/medical review.
"""

from __future__ import annotations

from .dxf_generator import generate_all_dxf
from .simulator import simulate_gentle_touch
from .specs import (
    CLUTCH_SPEC,
    DISCLAIMER_FULL,
    DISCLAIMER_SINGLE_LINE,
    DISCLAIMER_TEXT,
    KLOSTER_SAFETY_SPEC,
    PEDIATRIC_SIZES,
    SAFETY_METADATA,
    get_safety_metadata,
    get_size_spec,
)
from .tactile_safety import evaluate_tactile_safety, kloster_accessible_volume

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "SAFETY_METADATA",
    "DISCLAIMER_SINGLE_LINE",
    "DISCLAIMER_FULL",
    "DISCLAIMER_TEXT",
    "PEDIATRIC_SIZES",
    "CLUTCH_SPEC",
    "KLOSTER_SAFETY_SPEC",
    "get_safety_metadata",
    "get_size_spec",
    "simulate_gentle_touch",
    "kloster_accessible_volume",
    "evaluate_tactile_safety",
    "generate_all_dxf",
]
