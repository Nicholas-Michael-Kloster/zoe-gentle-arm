/*
 * zoe-gentle-arm — Parametric Compliant Palm & Pinch-Free Fingers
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
 * Coordinate frame: +X distal from wrist collar (x=0), +Y radial (thumb) to
 *                   ulnar (-Y, pinky), +Z dorsal.
 */

include <params.scad>

module compliant_palm(size_key="medium") {
    wrist_r = wrist_radius_mm(size_key);
    liner = liner_allowance_mm(size_key);
    palm_w = palm_width_mm(size_key);
    palm_l = palm_length_mm(size_key);

    collar_r = wrist_r + liner + 1.5;
    palm_t_prox = 19.0;
    palm_t_dist = 16.0;
    half_w = palm_w * 0.5;

    difference() {
        union() {
            // 8.0 mm wrist adapter collar
            x_cylinder(h=8.0, r1=collar_r, r2=collar_r);

            // Contoured rounded palm body via hull of proximal/distal cross-sections
            hull() {
                translate([8.0, 0, 0])
                    scale([1.0, (palm_w * 0.42) / (palm_t_prox * 0.5), 1.0])
                        x_cylinder(h=2.0, r1=palm_t_prox * 0.5, r2=palm_t_prox * 0.5);

                translate([8.0 + palm_l - 4.0, 0, 0])
                    for (sy = [-1, 1]) {
                        translate([0, sy * (half_w - 6.0), 0])
                            x_cylinder(h=4.0, r1=palm_t_dist * 0.5, r2=palm_t_dist * 0.5);
                    }
            }
        }

        // Wrist central tendon conduit bore
        translate([-1.0, 0, 0])
            x_cylinder(h=12.0, r1=5.5, r2=4.5);

        // 5 internal compliant tendon routing tunnels (2.4 mm diameter)
        for (y_frac = [0.35, 0.12, -0.11, -0.35]) {
            hull() {
                translate([6.0, y_frac * palm_w * 0.35, 0])
                    sphere(r=1.2);
                translate([8.0 + palm_l + 1.0, y_frac * palm_w, 0])
                    sphere(r=1.2);
            }
        }
        // Thumb tendon tunnel
        hull() {
            translate([8.0, half_w * 0.35, -1.5])
                sphere(r=1.2);
            translate([8.0 + palm_l * 0.42, half_w + 1.0, -2.0])
                sphere(r=1.2);
        }

        // Palmar 8x8 tactile sensor pad recess (Kloster A_tau(p) reference)
        translate([8.0 + palm_l * 0.52, 0, -palm_t_dist * 0.5 + 0.6])
            cube([24.0, 24.0, 1.4], center=true);

        // Dorsal elastomer-return groove
        translate([8.0 + palm_l * 0.5, 0, palm_t_prox * 0.48])
            cube([palm_l * 0.65, palm_w * 0.36, 2.2], center=true);
    }
}

module pinch_free_finger(total_len_mm=54.0, finger_w=10.0, finger_t=9.5, clearance=0.35, curl_deg=12.0) {
    seg_fracs = [0.44, 0.32, 0.24];
    l0 = total_len_mm * seg_fracs[0];
    l1 = total_len_mm * seg_fracs[1];
    l2 = total_len_mm * seg_fracs[2];
    r_link = finger_w * 0.46;
    r_knuckle = finger_t * 0.42;

    module phalanx_link(len_mm, is_tip=false) {
        difference() {
            union() {
                // Proximal knuckle barrel
                rotate([90, 0, 0])
                    cylinder(h=finger_w - 2 * clearance, r=r_knuckle, center=true);
                // Link body
                hull() {
                    translate([0, 0, 0])
                        scale([1.0, 1.0, finger_t / finger_w])
                            sphere(r=r_link);
                    translate([len_mm - r_link, 0, 0])
                        scale([1.0, 1.0, (is_tip ? 0.85 : 1.0) * finger_t / finger_w])
                            sphere(r=is_tip ? r_link * 0.88 : r_link);
                }
                // Concentric dorsal pinch-free shroud over distal knuckle gap
                if (!is_tip) {
                    translate([len_mm, 0, 0])
                        rotate([90, 0, 0])
                            difference() {
                                cylinder(h=finger_w, r=r_knuckle + clearance + 1.4, center=true);
                                cylinder(h=finger_w + 1.0, r=r_knuckle + clearance, center=true);
                                translate([0, -r_knuckle * 1.2, 0])
                                    cube([2 * (r_knuckle + 3), 2 * (r_knuckle + 3), finger_w + 2], center=true);
                            }
                }
            }
            // Internal 2.0 mm flexor tendon channel
            translate([-1.0, 0, -1.2])
                x_cylinder(h=len_mm + 2.0, r1=1.0, r2=1.0);
        }
    }

    // Proximal phalanx
    phalanx_link(l0, is_tip=false);
    // Middle phalanx
    translate([l0 + clearance, 0, 0])
        rotate([0, curl_deg, 0]) {
            phalanx_link(l1, is_tip=false);
            // Distal phalanx + soft-touch fingertip dome
            translate([l1 + clearance, 0, 0])
                rotate([0, curl_deg * 0.85, 0])
                    phalanx_link(l2, is_tip=true);
        }
}

module pinch_free_fingers(size_key="medium", curl_deg=12.0) {
    palm_w = palm_width_mm(size_key);
    palm_l = palm_length_mm(size_key);
    clearance = joint_clearance_mm(size_key);
    lens = finger_lengths_mm(size_key); // [thumb, index, middle, ring, pinky]

    half_palm = palm_w * 0.5;
    // Radial (+Y) to ulnar (-Y) spacing matching dxf_generator.py
    y_offsets = [
         half_palm * 0.71,
         half_palm * 0.23,
        -half_palm * 0.25,
        -half_palm * 0.71
    ];
    widths = [
        palm_w * 0.165,
        palm_w * 0.172,
        palm_w * 0.165,
        palm_w * 0.148
    ];

    // Index, middle, ring, pinky
    for (idx = [0 : 3]) {
        translate([8.0 + palm_l + clearance, y_offsets[idx], 0])
            rotate([0, curl_deg * 0.4, 0])
                pinch_free_finger(
                    total_len_mm=lens[idx + 1],
                    finger_w=widths[idx],
                    finger_t=widths[idx] * 0.92,
                    clearance=clearance,
                    curl_deg=curl_deg
                );
    }

    // Abducted compliant thumb on +Y radial edge (38 deg abduction, 18 deg opposition)
    translate([8.0 + palm_l * 0.42, half_palm + clearance, -2.0])
        rotate([18.0, curl_deg * 0.5, 38.0])
            pinch_free_finger(
                total_len_mm=lens[0],
                finger_w=palm_w * 0.185,
                finger_t=palm_w * 0.17,
                clearance=clearance,
                curl_deg=curl_deg * 0.8
            );
}

module compliant_hand_assembly(size_key="medium", curl_deg=12.0) {
    compliant_palm(size_key);
    pinch_free_fingers(size_key, curl_deg=curl_deg);
}

if (is_undef(__ASSEMBLY__)) {
    compliant_hand_assembly(size_key);
}
