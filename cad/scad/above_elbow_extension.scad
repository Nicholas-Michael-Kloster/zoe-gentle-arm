/*
 * zoe-gentle-arm — Parametric Above-Elbow Cuff, Growth Rail & Hinged Elbow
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
 * Coordinate frame: Elbow pivot centered at (0,0,0) in assembly,
 *                   hinge axis along Y, 0-135 deg flexion toward +Z.
 */

include <params.scad>

module upper_arm_cuff(size_key="medium") {
    L = upper_cuff_length_mm(size_key);
    upper_r = upper_radius_mm(size_key);
    liner = liner_allowance_mm(size_key);
    wall = socket_wall_mm(size_key);

    r_in = socket_inner_r(upper_r, liner);
    r_out = socket_outer_r(upper_r, liner, wall);

    difference() {
        union() {
            x_cylinder(h=L, r1=r_out, r2=r_out - 0.8);

            // Smooth proximal comfort lip
            rotate([0, 90, 0])
                rotate_extrude()
                    translate([r_in + wall * 0.5, 0, 0])
                        circle(r=wall * 0.55);

            // Distal dorsal mounting saddle for telescoping growth rail
            translate([L - 18.0, 0, r_out - 1.0])
                cube([32.0, 28.0, 8.0], center=true);
        }

        // Inner bore
        translate([-1.0, 0, 0])
            x_cylinder(h=L + 2.0, r1=r_in, r2=r_in - 0.6);

        // 3 dorsal ventilation slots (18.0 x 10.0 mm)
        for (frac = [0.28, 0.50, 0.72]) {
            translate([frac * L, 0, r_out * 0.7])
                linear_extrude(height=r_out * 0.6)
                    rounded_slot_2d(length_mm=18.0, width_mm=10.0);
        }
    }
}

module humeral_growth_rail(size_key="medium") {
    travel = growth_slot_travel_mm(size_key);
    rail_len = 52.0 + travel;
    rail_w = 24.0;
    rail_t = 10.0;
    step = travel / 4.0;

    difference() {
        linear_extrude(height=rail_t, center=true)
            rounded_slot_2d(length_mm=rail_len, width_mm=rail_w);

        // 5 indexed 5.0 mm (r = 2.5 mm) pin bores along growth span
        for (idx = [0 : 4]) {
            translate([-travel * 0.5 + idx * step, 0, 0])
                cylinder(h=rail_t + 2.0, r=2.5, center=true);
        }
    }
}

module hinged_elbow_joint(size_key="medium", flexion_deg=25.0) {
    clearance = joint_clearance_mm(size_key);
    wrist_or_prox = proximal_radius_mm(size_key) + liner_allowance_mm(size_key);
    r_shroud = 20.0;
    r_pin = 7.0;
    ear_span = 18.0;

    // Proximal clevis body + hard-stop lugs (0 deg & 135 deg)
    difference() {
        union() {
            for (sy = [-1, 1]) {
                translate([0, sy * (ear_span - 3.0), 0])
                    rotate([90, 0, 0])
                        cylinder(h=6.0, r=r_shroud, center=true);
                translate([-22.0, sy * (ear_span - 3.0), 0])
                    cube([40.0, 6.0, 26.0], center=true);
            }
            // Cross bridge for humeral growth rail
            translate([-36.0, 0, 0])
                cube([22.0, ear_span * 2.0, 14.0], center=true);
            // 0-deg extension hard-stop lug
            translate([-16.0, 0, -14.0])
                cube([10.0, 14.0, 8.0], center=true);
            // 135-deg flexion hard-stop lug
            rotate([0, -135.0, 0])
                translate([16.0, 0, 10.0])
                    cube([10.0, 14.0, 8.0], center=true);
        }
        // Central pivot pin bore
        rotate([90, 0, 0])
            cylinder(h=ear_span * 2.5, r=r_pin + clearance, center=true);
    }

    // Pinch-free pivot pin
    rotate([90, 0, 0])
        cylinder(h=ear_span * 2.1, r=r_pin, center=true);

    // Distal rotating tongue + 38.0 mm quick-latch adapter collar
    rotate([0, -flexion_deg, 0]) {
        difference() {
            union() {
                rotate([90, 0, 0])
                    cylinder(h=ear_span * 1.15, r=r_shroud - clearance - 2.0, center=true);
                translate([18.0, 0, 0])
                    cube([24.0, ear_span * 1.15, 22.0], center=true);
                // 38.0 mm quick-latch adapter collar mating to forearm socket
                translate([24.0, 0, 0])
                    x_cylinder(h=38.0, r1=min(22.0, wrist_or_prox * 0.72), r2=min(22.0, wrist_or_prox * 0.72));
            }
            rotate([90, 0, 0])
                cylinder(h=ear_span * 2.0, r=r_pin + clearance, center=true);
            // Quick-latch detent slot (18.0 x 8.0 mm)
            translate([43.0, 0, 0])
                cube([18.0, 50.0, 8.0], center=true);
        }
    }
}

module above_elbow_extension_assembly(size_key="medium", flexion_deg=25.0) {
    cuff_len = upper_cuff_length_mm(size_key);
    upper_r = upper_radius_mm(size_key);
    liner = liner_allowance_mm(size_key);
    wall = socket_wall_mm(size_key);
    r_out = socket_outer_r(upper_r, liner, wall);

    translate([-(cuff_len + 44.0), 0, 0])
        upper_arm_cuff(size_key);

    translate([-60.0, 0, r_out * 0.55])
        humeral_growth_rail(size_key);

    hinged_elbow_joint(size_key, flexion_deg=flexion_deg);
}

if (is_undef(__ASSEMBLY__)) {
    above_elbow_extension_assembly(size_key);
}
