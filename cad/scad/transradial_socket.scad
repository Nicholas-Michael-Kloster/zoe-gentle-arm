/*
 * zoe-gentle-arm — Parametric Transradial Socket & Washable Liner Spacer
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
 * Coordinate frame: +X distal from proximal rim (x=0) to wrist collar,
 *                   +Y radial-ulnar, +Z dorsal.
 */

include <params.scad>

module transradial_socket(size_key="medium", include_clutch_bosses=true) {
    L = forearm_length_mm(size_key);
    prox_limb_r = proximal_radius_mm(size_key);
    wrist_limb_r = wrist_radius_mm(size_key);
    liner = liner_allowance_mm(size_key);
    wall = socket_wall_mm(size_key);
    travel = growth_slot_travel_mm(size_key);

    r_in_prox = socket_inner_r(prox_limb_r, liner);
    r_out_prox = socket_outer_r(prox_limb_r, liner, wall);
    r_in_wrist = socket_inner_r(wrist_limb_r, liner);
    r_out_wrist = socket_outer_r(wrist_limb_r, liner, wall);

    difference() {
        union() {
            // Tapered forearm shell
            x_cylinder(h=L, r1=r_out_prox, r2=r_out_wrist);

            // Smooth rounded proximal comfort lip
            translate([0, 0, 0])
                rotate([0, 90, 0])
                    rotate_extrude()
                        translate([r_in_prox + wall * 0.5, 0, 0])
                            circle(r=wall * 0.55);

            // Distal wrist-collar flange (8.0 mm axial)
            translate([L - 8.0, 0, 0])
                x_cylinder(h=8.0, r1=r_out_wrist + 1.8, r2=r_out_wrist + 1.8);

            // Internal/dorsal passive clutch mounting bosses
            if (include_clutch_bosses) {
                bay_x = 0.316 * L;
                for (dx = [-18.0, 18.0], dy = [-10.0, 10.0]) {
                    translate([bay_x + dx, dy, r_out_prox * 0.82])
                        cylinder(h=5.0, r=3.6);
                }
            }
        }

        // Inner anatomical + breathable liner bore
        translate([-1.0, 0, 0])
            x_cylinder(
                h=L + 2.0,
                r1=r_in_prox + 0.04,
                r2=r_in_wrist - 0.04
            );

        // Dual opposing proximal growth slots (+Y and -Y)
        slot_cx = 18.0 + travel * 0.5;
        for (sy = [-1, 1]) {
            translate([slot_cx, sy * r_out_prox * 0.85, 0])
                rotate([90, 0, 0])
                    linear_extrude(height=r_out_prox * 0.6, center=true)
                        rounded_slot_2d(length_mm=travel, width_mm=4.0);
        }

        // Breathable ventilation cutouts across 3 axial stations
        for (frac = [0.36, 0.54, 0.72]) {
            vx = frac * L;
            // Dorsal longitudinal vent slot (22.0 x 8.0 mm)
            translate([vx, 0, r_out_prox * 0.7])
                linear_extrude(height=r_out_prox * 0.7)
                    rounded_slot_2d(length_mm=22.0, width_mm=8.0);
            // Lateral circular ventilation ports (r = 4.5 mm)
            for (sy = [-1, 1]) {
                translate([vx, sy * r_out_prox, 0])
                    rotate([90, 0, 0])
                        cylinder(h=r_out_prox * 0.8, r=4.5, center=true);
            }
        }

        // M3 mounting bores on clutch bay
        if (include_clutch_bosses) {
            bay_x = 0.316 * L;
            for (dx = [-18.0, 18.0], dy = [-10.0, 10.0]) {
                translate([bay_x + dx, dy, r_out_prox * 0.75])
                    cylinder(h=10.0, r=CLUTCH_M3_BORE_R_MM);
            }
        }

        // Distal 2.4 mm tendon exit channel
        translate([L - 10.0, 0, r_in_wrist + 1.0])
            x_cylinder(h=14.0, r1=1.2, r2=1.2);
    }
}

module washable_liner_spacer(size_key="medium") {
    L = forearm_length_mm(size_key);
    prox_limb_r = proximal_radius_mm(size_key);
    wrist_limb_r = wrist_radius_mm(size_key);
    liner = liner_allowance_mm(size_key);
    clearance = joint_clearance_mm(size_key);

    liner_len = L - 16.0;
    r_in_prox = prox_limb_r;
    r_out_prox = prox_limb_r + liner - clearance * 0.5;
    r_in_wrist = wrist_limb_r + (prox_limb_r - wrist_limb_r) * (16.0 / L);
    r_out_wrist = r_in_wrist + liner - clearance * 0.5;

    translate([2.0, 0, 0])
        difference() {
            x_cylinder(h=liner_len, r1=r_out_prox, r2=r_out_wrist);

            translate([-0.5, 0, 0])
                x_cylinder(h=liner_len + 1.0, r1=r_in_prox, r2=r_in_wrist);

            // 6 longitudinal breathable air-relief channels
            for (k = [0 : 5]) {
                ang = k * 60.0 + 30.0;
                rotate([ang, 0, 0])
                    translate([liner_len * 0.5, 0, r_out_prox * 0.9])
                        linear_extrude(height=12.0, center=true)
                            rounded_slot_2d(length_mm=liner_len * 0.65, width_mm=5.0);
            }
        }
}

if (is_undef(__ASSEMBLY__)) {
    transradial_socket(size_key);
    color([0.35, 0.78, 0.85, 0.7]) washable_liner_spacer(size_key);
}
