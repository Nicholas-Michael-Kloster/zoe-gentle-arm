/*
 * zoe-gentle-arm — Parametric OpenSCAD Constants & Pediatric Sizing Parameters
 *
 * OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY
 * ("because every kid should be able to pet a cat" — bio-inspired synthetic BSI)
 *
 * Mandatory Clinical & Regulatory Notice:
 *   This file is NOT a medical device and is NOT cleared or authorized for
 *   clinical use. Real prosthetic fitting for any child requires a licensed
 *   Certified Prosthetist-Orthotist (CPO), pediatric occupational therapist (OT),
 *   and appropriate regulatory/medical review.
 *
 * Safety Metadata Flags:
 *   medical_device_cleared=False, clinical_action_authorized=False,
 *   cure_claim=False, sentience_claimed=False, executed=False, tokens_used=0
 *
 * Units: millimeters (mm). Coordinate frame: +X distal, +Y radial-ulnar, +Z dorsal.
 */

// ---------------------------------------------------------------------------
// R4 Non-Clinical Safety Metadata Constants
// ---------------------------------------------------------------------------
MEDICAL_DEVICE_CLEARED = false;
CLINICAL_ACTION_AUTHORIZED = false;
CURE_CLAIM = false;
SENTIENCE_CLAIMED = false;
EXECUTED = false;
TOKENS_USED = 0;

DISCLAIMER_SINGLE_LINE = "OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY (not a medical device; medical_device_cleared=False, clinical_action_authorized=False, cure_claim=False, sentience_claimed=False, executed=False, tokens_used=0). Real prosthetic fitting for any child requires a licensed Certified Prosthetist-Orthotist (CPO), pediatric occupational therapist (OT), and appropriate regulatory/medical review.";

// Active pediatric preset ("small", "medium", "large")
size_key = "medium";

// Mesh tessellation quality
$fn = $preview ? 36 : 64;

// ---------------------------------------------------------------------------
// Passive Mechanical Force-Limiting Clutch & Tendon Spec (CLUTCH_SPEC)
// ---------------------------------------------------------------------------
CLUTCH_MIN_FORCE_N = 1.5;
CLUTCH_NOMINAL_FORCE_N = 2.2;
CLUTCH_MAX_FORCE_N = 3.0;
CLUTCH_MOMENT_ARM_MM = 18.0;
CLUTCH_TENDON_K_N_MM = 0.45;
CLUTCH_DETENT_PRELOAD_N = 2.2;
CLUTCH_KNEE_FRACTION = 0.85;
CLUTCH_SLIP_DAMPING = 0.15;
CLUTCH_MAX_TRAVEL_MM = 22.0;
CLUTCH_DETENT_CAM_R_MM = 12.0;
CLUTCH_PULLEY_R_MM = 9.0;
CLUTCH_EFFICIENCY = 0.92;
CLUTCH_BORE_SPAN_MM = 78.0;
CLUTCH_M3_BORE_R_MM = 1.6;

// ---------------------------------------------------------------------------
// Kloster Tactile Accessibility Gating Reference (KLOSTER_SAFETY_SPEC)
// ---------------------------------------------------------------------------
KLOSTER_GRID_ROWS = 8;
KLOSTER_GRID_COLS = 8;
KLOSTER_DEFAULT_TAU = 0.55;
KLOSTER_MAX_SAFE_A_TAU = 18;
KLOSTER_MAX_PEAK_PRESSURE_N = 3.0;

// ---------------------------------------------------------------------------
// Pediatric Sizing Lookup Functions (matching zoe_gentle_arm.specs.PEDIATRIC_SIZES)
// ---------------------------------------------------------------------------
function forearm_length_mm(s="medium") =
    (s == "small") ? 160.0 :
    (s == "large") ? 225.0 : 190.0;

function proximal_radius_mm(s="medium") =
    (s == "small") ? 26.0 :
    (s == "large") ? 34.5 : 30.0;

function wrist_radius_mm(s="medium") =
    (s == "small") ? 19.0 :
    (s == "large") ? 25.0 : 22.0;

function liner_allowance_mm(s="medium") =
    (s == "small") ? 2.8 :
    (s == "large") ? 3.2 : 3.0;

function socket_wall_mm(s="medium") =
    (s == "large") ? 3.2 : 3.0;

function upper_cuff_length_mm(s="medium") =
    (s == "small") ? 115.0 :
    (s == "large") ? 155.0 : 135.0;

function upper_radius_mm(s="medium") =
    (s == "small") ? 29.0 :
    (s == "large") ? 38.0 : 33.5;

function palm_width_mm(s="medium") =
    (s == "small") ? 54.0 :
    (s == "large") ? 70.0 : 62.0;

function palm_length_mm(s="medium") =
    palm_width_mm(s) * (52.0 / 62.0);

function growth_slot_travel_mm(s="medium") =
    (s == "small") ? 20.0 :
    (s == "large") ? 30.0 : 25.0;

function joint_clearance_mm(s="medium") = 0.35;

function elbow_flexion_min_deg(s="medium") = 0.0;

function elbow_flexion_max_deg(s="medium") = 135.0;

// Order: [thumb, index, middle, ring, pinky]
function finger_lengths_mm(s="medium") =
    (s == "small") ? [34.0, 46.0, 51.0, 47.0, 38.0] :
    (s == "large") ? [46.0, 62.0, 69.0, 63.0, 51.0] :
                     [40.0, 54.0, 60.0, 55.0, 44.0];

// Derived socket & cuff bore/outer radii
function socket_inner_r(limb_r, liner) = limb_r + liner;
function socket_outer_r(limb_r, liner, wall) = limb_r + liner + wall;

// ---------------------------------------------------------------------------
// Shared 2D / 3D Primitives
// ---------------------------------------------------------------------------
module rounded_slot_2d(length_mm=20.0, width_mm=4.0) {
    r = width_mm * 0.5;
    half_span = max(0.01, (length_mm - width_mm) * 0.5);
    hull() {
        translate([-half_span, 0]) circle(r=r);
        translate([ half_span, 0]) circle(r=r);
    }
}

module x_cylinder(h=10.0, r1=10.0, r2=10.0, center=false) {
    rotate([0, 90, 0])
        cylinder(h=h, r1=r1, r2=r2, center=center);
}
