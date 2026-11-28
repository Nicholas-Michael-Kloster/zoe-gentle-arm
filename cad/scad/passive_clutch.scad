/*
 * zoe-gentle-arm — Parametric Passive Force-Limiting Clutch & Tendon Spool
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
 * Mechanics: Passive mechanical slip/detent clutch capping fingertip force
 *            within 1.5 - 3.0 N (nominal 2.2 N) at 1:1 physical scale
 *            (note: passive_clutch_tendon.dxf Detail A/B are drawn at 2:1).
 */

include <params.scad>

module passive_clutch_housing(clearance=0.35) {
    plate_l = 90.0;
    plate_w = 28.0;
    plate_t = 4.5;
    shroud_h = 11.5;

    difference() {
        union() {
            // Base mounting plate (90.0 x 28.0 mm, M3 span 78.0 x 20.0 mm)
            translate([0, 0, plate_t * 0.5])
                linear_extrude(height=plate_t, center=true)
                    rounded_slot_2d(length_mm=plate_l, width_mm=plate_w);

            // Central axle boss
            cylinder(h=plate_t + shroud_h, r=4.0);

            // Protective outer side rails
            for (sy = [-1, 1]) {
                translate([0, sy * (plate_w * 0.5 - 2.2), plate_t + shroud_h * 0.38])
                    cube([54.0, 4.0, shroud_h * 0.76], center=true);
            }

            // Spring-detent preload boss at -X end (2.2 N nominal calibration)
            translate([-24.0, 0, plate_t + 5.0])
                cube([14.0, 14.0, 10.0], center=true);
        }

        // 4x M3 mounting bores (78.0 mm X span, 20.0 mm Y span)
        for (dx = [-CLUTCH_BORE_SPAN_MM * 0.5, CLUTCH_BORE_SPAN_MM * 0.5], dy = [-10.0, 10.0]) {
            translate([dx, dy, -0.5])
                cylinder(h=plate_t + 1.0, r=CLUTCH_M3_BORE_R_MM);
        }

        // Spring bore in preload boss
        translate([-32.0, 0, plate_t + 5.0])
            x_cylinder(h=18.0, r1=2.6, r2=2.6);
    }
}

module detent_cam_wheel(
    cam_r=CLUTCH_DETENT_CAM_R_MM,
    pulley_r=CLUTCH_PULLEY_R_MM,
    moment_arm=CLUTCH_MOMENT_ARM_MM,
    clearance=0.35
) {
    cam_h = 6.0;
    pulley_h = 5.0;
    lobe_amp = 1.4;
    steps = 72;

    cam_pts = [
        for (i = [0 : steps - 1])
            let(a = i * 360.0 / steps,
                r = cam_r - lobe_amp * 0.5 * (1.0 - cos(6 * a)))
            [r * cos(a), r * sin(a)]
    ];

    difference() {
        union() {
            // 6-lobe smooth detent cam
            linear_extrude(height=cam_h)
                polygon(cam_pts);

            // Coaxial tendon pulley with flanges
            translate([0, 0, cam_h]) {
                cylinder(h=1.0, r=pulley_r + 1.8);
                translate([0, 0, 1.0])
                    cylinder(h=pulley_h - 2.0, r=pulley_r);
                translate([0, 0, pulley_h - 1.0])
                    cylinder(h=1.0, r=pulley_r + 1.8);
            }

            // 18.0 mm input actuation moment-arm tab
            translate([moment_arm * 0.5, 0, cam_h * 0.5])
                cube([moment_arm, 5.5, cam_h], center=true);
        }

        // Central bearing bore (4.0 mm + clearance)
        translate([0, 0, -0.5])
            cylinder(h=cam_h + pulley_h + 1.0, r=4.0 + clearance);
    }
}

module tendon_spool_and_detent_follower(clearance=0.35) {
    // 4.5 mm radius rounded detent follower riding the 12.0 mm cam
    translate([-(CLUTCH_DETENT_CAM_R_MM + 4.5 + clearance), 0, 0]) {
        cylinder(h=6.0, r=4.5);
        translate([-7.0, 0, 3.0])
            cube([14.0, 6.0, 5.0], center=true);
    }

    // Series-elastic tendon anchor post (k = 0.45 N/mm, max travel 22.0 mm)
    translate([24.0, 8.0, 0])
        cylinder(h=10.5, r=3.2);
}

module passive_clutch_assembly(clearance=0.35, exploded_mm=0.0) {
    passive_clutch_housing(clearance=clearance);
    translate([0, 0, 4.8 + exploded_mm])
        detent_cam_wheel(clearance=clearance);
    translate([0, 0, 4.8 + exploded_mm * 0.5])
        tendon_spool_and_detent_follower(clearance=clearance);
}

if (is_undef(__ASSEMBLY__)) {
    passive_clutch_assembly();
}
