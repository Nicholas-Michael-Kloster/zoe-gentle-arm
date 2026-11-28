/*
 * zoe-gentle-arm — Master Parametric Assembly (Transradial & Full Above-Elbow)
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
 * Coordinate frame: +X distal, +Y radial-ulnar / elbow hinge axis, +Z dorsal.
 */

include <params.scad>

__ASSEMBLY__ = true;

use <transradial_socket.scad>
use <compliant_hand.scad>
use <passive_clutch.scad>
use <above_elbow_extension.scad>

module transradial_assembly(
    size_key="medium",
    show_liner=true,
    exploded_mm=0.0,
    curl_deg=12.0
) {
    L = forearm_length_mm(size_key);
    prox_r = proximal_radius_mm(size_key);
    liner = liner_allowance_mm(size_key);
    wall = socket_wall_mm(size_key);
    r_out_prox = socket_outer_r(prox_r, liner, wall);

    transradial_socket(size_key=size_key, include_clutch_bosses=true);

    if (show_liner) {
        translate([-exploded_mm * 0.6, 0, 0])
            color([0.35, 0.78, 0.85, 0.65])
                washable_liner_spacer(size_key=size_key);
    }

    // Passive mechanical force-limiting clutch mounted in dorsal bay
    translate([0.316 * L, 0, r_out_prox + 2.0 + exploded_mm * 0.5])
        color([0.92, 0.55, 0.20])
            passive_clutch_assembly(clearance=joint_clearance_mm(size_key), exploded_mm=exploded_mm * 0.2);

    // Distal compliant palm + pinch-free fingers
    translate([L + exploded_mm * 0.6, 0, 0])
        color([0.24, 0.56, 0.88])
            compliant_hand_assembly(size_key=size_key, curl_deg=curl_deg);
}

module full_arm_assembly(
    size_key="medium",
    include_above_elbow=true,
    flexion_deg=25.0,
    show_liner=true,
    exploded_mm=0.0,
    curl_deg=12.0
) {
    clamped_flex = min(elbow_flexion_max_deg(size_key), max(elbow_flexion_min_deg(size_key), flexion_deg));

    if (include_above_elbow) {
        above_elbow_extension_assembly(size_key=size_key, flexion_deg=clamped_flex);

        // Quick-latch mates distal elbow collar to forearm proximal rim
        rotate([0, -clamped_flex, 0])
            translate([44.0 + exploded_mm * 0.5, 0, 0])
                transradial_assembly(
                    size_key=size_key,
                    show_liner=show_liner,
                    exploded_mm=exploded_mm,
                    curl_deg=curl_deg
                );
    } else {
        transradial_assembly(
            size_key=size_key,
            show_liner=show_liner,
            exploded_mm=exploded_mm,
            curl_deg=curl_deg
        );
    }
}

// Default top-level render: Medium pediatric full-arm gentle-touch prototype
full_arm_assembly(
    size_key=size_key,
    include_above_elbow=true,
    flexion_deg=25.0,
    show_liner=true,
    exploded_mm=0.0,
    curl_deg=12.0
);
