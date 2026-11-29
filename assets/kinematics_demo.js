/* zoe-gentle-arm — Pure JS Compliant-Force & Kloster A_tau(p) Simulator
 * Original zero-CDN implementation matching zoe_gentle_arm/simulator.py & tactile_safety.py.
 * Zero animation loops: renders synchronously on load and on user input only.
 */
(function (global) {
  "use strict";

  const SAFETY_METADATA = Object.freeze({
    medical_device_cleared: false,
    clinical_action_authorized: false,
    cure_claim: false,
    sentience_claimed: false,
    executed: false,
    tokens_used: 0
  });

  const DISCLAIMER_SINGLE_LINE =
    "OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY " +
    "(not a medical device; medical_device_cleared=False, " +
    "clinical_action_authorized=False, cure_claim=False, " +
    "sentience_claimed=False, executed=False, tokens_used=0). " +
    "Real prosthetic fitting for any child requires a licensed Certified " +
    "Prosthetist-Orthotist (CPO), pediatric occupational therapist (OT), " +
    "and appropriate regulatory/medical review.";

  const PEDIATRIC_SIZES = Object.freeze({
    small: {
      age_range_years: "4-6",
      forearm_length_mm: 160.0,
      proximal_radius_mm: 26.0,
      wrist_radius_mm: 19.0,
      liner_allowance_mm: 2.8,
      upper_cuff_length_mm: 115.0,
      upper_radius_mm: 29.0,
      palm_width_mm: 54.0,
      finger_lengths_mm: { thumb: 34.0, index: 46.0, middle: 51.0, ring: 47.0, pinky: 38.0 },
      growth_slot_travel_mm: 20.0,
      joint_clearance_mm: 0.35,
      socket_wall_mm: 3.0,
      elbow_flexion_min_deg: 0.0,
      elbow_flexion_max_deg: 135.0
    },
    medium: {
      age_range_years: "7-9",
      forearm_length_mm: 190.0,
      proximal_radius_mm: 30.0,
      wrist_radius_mm: 22.0,
      liner_allowance_mm: 3.0,
      upper_cuff_length_mm: 135.0,
      upper_radius_mm: 33.5,
      palm_width_mm: 62.0,
      finger_lengths_mm: { thumb: 40.0, index: 54.0, middle: 60.0, ring: 55.0, pinky: 44.0 },
      growth_slot_travel_mm: 25.0,
      joint_clearance_mm: 0.35,
      socket_wall_mm: 3.0,
      elbow_flexion_min_deg: 0.0,
      elbow_flexion_max_deg: 135.0
    },
    large: {
      age_range_years: "10-12",
      forearm_length_mm: 225.0,
      proximal_radius_mm: 34.5,
      wrist_radius_mm: 25.0,
      liner_allowance_mm: 3.2,
      upper_cuff_length_mm: 155.0,
      upper_radius_mm: 38.0,
      palm_width_mm: 70.0,
      finger_lengths_mm: { thumb: 46.0, index: 62.0, middle: 69.0, ring: 63.0, pinky: 51.0 },
      growth_slot_travel_mm: 30.0,
      joint_clearance_mm: 0.35,
      socket_wall_mm: 3.2,
      elbow_flexion_min_deg: 0.0,
      elbow_flexion_max_deg: 135.0
    }
  });

  const CLUTCH_SPEC = Object.freeze({
    min_force_N: 1.5,
    nominal_force_N: 2.2,
    max_force_N: 3.0,
    moment_arm_mm: 18.0,
    tendon_stiffness_N_per_mm: 0.45,
    detent_preload_N: 2.2,
    knee_fraction: 0.85,
    slip_damping_ratio: 0.15,
    max_tendon_travel_mm: 22.0,
    detent_cam_radius_mm: 12.0,
    clutch_pulley_radius_mm: 9.0,
    transmission_efficiency: 0.92
  });

  const KLOSTER_SAFETY_SPEC = Object.freeze({
    grid_rows: 8,
    grid_cols: 8,
    default_tau: 0.55,
    max_safe_a_tau: 18,
    max_peak_pressure_N: 3.0
  });

  const SIZE_EFFICIENCY = Object.freeze({
    small: 0.90,
    medium: 0.92,
    large: 0.94
  });

  function roundHalfEven6(x) {
    if (!Number.isFinite(x)) {
      throw new Error("Expected finite number for rounding");
    }
    if (x === 0) return 0;
    const sign = x < 0 ? -1 : 1;
    const absScaled = Math.abs(x) * 1e6;
    const floorVal = Math.floor(absScaled);
    const frac = absScaled - floorVal;
    let rounded;
    if (Math.abs(frac - 0.5) < 1e-11) {
      rounded = floorVal % 2 === 0 ? floorVal : floorVal + 1;
    } else {
      rounded = Math.round(absScaled);
    }
    return (sign * rounded) / 1e6;
  }

  function validateFiniteNumber(value, name) {
    if (typeof value !== "number" || !Number.isFinite(value)) {
      throw new Error(name + " must be a finite real number");
    }
    return value;
  }

  function getSafetyMetadata() {
    return Object.assign({}, SAFETY_METADATA);
  }

  function simulate_gentle_touch(
    applied_tension_N,
    target_compliance_N_per_mm,
    size_key = "medium",
    clutch_limit_N = 2.2,
    steps = 50
  ) {
    const tension = validateFiniteNumber(applied_tension_N, "applied_tension_N");
    if (tension < 0.0) {
      throw new Error("applied_tension_N must be >= 0.0");
    }
    const k_target = validateFiniteNumber(target_compliance_N_per_mm, "target_compliance_N_per_mm");
    if (k_target <= 0.0) {
      throw new Error("target_compliance_N_per_mm must be > 0.0");
    }
    if (typeof size_key !== "string" || !Object.prototype.hasOwnProperty.call(PEDIATRIC_SIZES, size_key)) {
      throw new Error("Unknown size_key: " + String(size_key));
    }
    const requested_clutch = validateFiniteNumber(clutch_limit_N, "clutch_limit_N");
    if (requested_clutch <= 0.0) {
      throw new Error("clutch_limit_N must be > 0.0");
    }
    if (!Number.isInteger(steps) || steps < 1 || steps > 10000) {
      throw new Error("steps must be an integer in [1, 10000]");
    }

    const min_f = CLUTCH_SPEC.min_force_N;
    const max_f = CLUTCH_SPEC.max_force_N;
    const effective_clutch_limit_N = Math.min(max_f, Math.max(min_f, requested_clutch));
    const clutch_clamped = effective_clutch_limit_N !== requested_clutch;

    const medium_spec = PEDIATRIC_SIZES.medium;
    const size_spec = PEDIATRIC_SIZES[size_key];
    const ref_index = medium_spec.finger_lengths_mm.index;
    const ref_palm = medium_spec.palm_width_mm;
    const index_len = size_spec.finger_lengths_mm.index;
    const palm_width = size_spec.palm_width_mm;

    const r_arm_mm = CLUTCH_SPEC.moment_arm_mm * (palm_width / ref_palm);
    const dx_max_mm = CLUTCH_SPEC.max_tendon_travel_mm * (index_len / ref_index);
    const eta_size = SIZE_EFFICIENCY[size_key];

    const k_t = CLUTCH_SPEC.tendon_stiffness_N_per_mm;
    const k_eff = (k_t * k_target) / (k_t + k_target);

    const f_cap = effective_clutch_limit_N;
    const f_knee = CLUTCH_SPEC.knee_fraction * f_cap;
    const span = f_cap - f_knee;

    const trajectory = [];
    let peak_force_N = 0.0;
    let any_slipped = false;

    for (let i = 1; i <= steps; i++) {
      const fraction = i / steps;
      const t_step = tension * fraction;
      const f_demand = Math.min(t_step * eta_size, k_eff * dx_max_mm);

      let f_tip_raw;
      if (f_demand <= f_knee) {
        f_tip_raw = f_demand;
      } else if (span > 0.0) {
        f_tip_raw = f_knee + span * Math.tanh((f_demand - f_knee) / span);
      } else {
        f_tip_raw = f_cap;
      }

      const f_tip = Math.max(0.0, Math.min(roundHalfEven6(f_tip_raw), f_cap, max_f));
      const slipped = f_demand > f_cap;
      if (slipped) any_slipped = true;

      const dx_tendon = f_tip / k_t;
      const dx_target = f_tip / k_target;
      const dx_flex = Math.min(dx_max_mm, dx_target + 0.35 * dx_tendon);

      const theta_pre = t_step > 0.0 ? Math.min(1.0, t_step / 0.5) * 12.0 : 0.0;
      const theta_total = Math.min(135.0, theta_pre + (dx_flex / r_arm_mm) * (180.0 / Math.PI));

      const joint_angles = {
        mcp_deg: roundHalfEven6(Math.min(65.0, theta_total * 0.45)),
        pip_deg: roundHalfEven6(Math.min(50.0, theta_total * 0.35)),
        dip_deg: roundHalfEven6(Math.min(25.0, theta_total * 0.20))
      };

      if (f_tip > peak_force_N) {
        peak_force_N = f_tip;
      }

      trajectory.push({
        step: i,
        fraction: roundHalfEven6(fraction),
        applied_tension_N: roundHalfEven6(t_step),
        fingertip_force_N: f_tip,
        tendon_elongation_mm: roundHalfEven6(dx_tendon),
        target_deflection_mm: roundHalfEven6(dx_target),
        clutch_slipped: slipped,
        joint_angles_deg: joint_angles
      });
    }

    const final_step = trajectory[trajectory.length - 1];
    return {
      size_key: size_key,
      applied_tension_N: tension,
      target_compliance_N_per_mm: k_target,
      requested_clutch_limit_N: requested_clutch,
      effective_clutch_limit_N: effective_clutch_limit_N,
      clutch_clamped: clutch_clamped,
      fingertip_force_N: final_step.fingertip_force_N,
      peak_force_N: peak_force_N,
      clutch_slipped: any_slipped,
      tendon_elongation_mm: final_step.tendon_elongation_mm,
      target_deflection_mm: final_step.target_deflection_mm,
      joint_angles_deg: Object.assign({}, final_step.joint_angles_deg),
      trajectory: trajectory,
      safety_metadata: getSafetyMetadata(),
      disclaimer: DISCLAIMER_SINGLE_LINE
    };
  }

  function kloster_accessible_volume(pressure_field, tau) {
    if (!Array.isArray(pressure_field) || pressure_field.length === 0) {
      throw new Error("pressure_field must be a non-empty array of numbers");
    }
    const tau_val = validateFiniteNumber(tau, "tau");
    if (tau_val < 0.0) {
      throw new Error("tau must be >= 0.0");
    }
    let count = 0;
    for (let i = 0; i < pressure_field.length; i++) {
      const p = validateFiniteNumber(pressure_field[i], "pressure_field[" + i + "]");
      if (p < 0.0) {
        throw new Error("pressure_field[" + i + "] must be >= 0.0");
      }
      if (p > tau_val) {
        count += 1;
      }
    }
    return count;
  }

  function evaluate_tactile_safety(
    pressure_field,
    uncertainty_field = null,
    tau = 0.55,
    max_a_tau = 18
  ) {
    const rows = KLOSTER_SAFETY_SPEC.grid_rows;
    const cols = KLOSTER_SAFETY_SPEC.grid_cols;
    const expected_cells = rows * cols;

    if (!Array.isArray(pressure_field) || pressure_field.length !== expected_cells) {
      throw new Error("pressure_field must be an array of length " + expected_cells);
    }
    const tau_val = validateFiniteNumber(tau, "tau");
    if (tau_val < 0.0) {
      throw new Error("tau must be >= 0.0");
    }
    if (!Number.isInteger(max_a_tau) || max_a_tau < 0 || max_a_tau > expected_cells) {
      throw new Error("max_a_tau must be an integer in [0, " + expected_cells + "]");
    }

    const validated_p = new Array(expected_cells);
    for (let i = 0; i < expected_cells; i++) {
      const p = validateFiniteNumber(pressure_field[i], "pressure_field[" + i + "]");
      if (p < 0.0) throw new Error("pressure_field[" + i + "] must be >= 0.0");
      validated_p[i] = p;
    }

    let effective_field;
    let uncertainty_applied = false;
    if (uncertainty_field !== null && uncertainty_field !== undefined) {
      if (!Array.isArray(uncertainty_field) || uncertainty_field.length !== expected_cells) {
        throw new Error("uncertainty_field must be an array of length " + expected_cells);
      }
      effective_field = new Array(expected_cells);
      for (let i = 0; i < expected_cells; i++) {
        const u = validateFiniteNumber(uncertainty_field[i], "uncertainty_field[" + i + "]");
        if (u < 0.0) throw new Error("uncertainty_field[" + i + "] must be >= 0.0");
        effective_field[i] = validated_p[i] + u;
      }
      uncertainty_applied = true;
    } else {
      effective_field = validated_p.slice();
    }

    const a_tau_raw = kloster_accessible_volume(validated_p, tau_val);
    const a_tau = kloster_accessible_volume(effective_field, tau_val);
    const peak_pressure_N = Math.max.apply(null, validated_p);
    const effective_peak_pressure_N = Math.max.apply(null, effective_field);
    const max_peak = KLOSTER_SAFETY_SPEC.max_peak_pressure_N;

    const area_ok = a_tau <= max_a_tau;
    const peak_ok = effective_peak_pressure_N <= max_peak;
    const gate_open = area_ok && peak_ok;

    let action;
    let reason;
    if (gate_open) {
      action = "ALLOW_GENTLE_TOUCH";
      reason = "within_safe_bounds";
    } else {
      action = "CLAMP_AND_SLIP";
      if (!area_ok && !peak_ok) {
        reason = "a_tau_and_peak_pressure_exceeded";
      } else if (!area_ok) {
        reason = "a_tau_exceeded";
      } else {
        reason = "peak_pressure_exceeded";
      }
    }

    return {
      a_tau: a_tau,
      a_tau_raw: a_tau_raw,
      grid_size: expected_cells,
      grid_shape: [rows, cols],
      tau: tau_val,
      max_a_tau: max_a_tau,
      gate_open: gate_open,
      action: action,
      peak_pressure_N: roundHalfEven6(peak_pressure_N),
      effective_peak_pressure_N: roundHalfEven6(effective_peak_pressure_N),
      uncertainty_applied: uncertainty_applied,
      reason: reason,
      safety_metadata: getSafetyMetadata(),
      disclaimer: DISCLAIMER_SINGLE_LINE
    };
  }

  function buildScenarioPresets() {
    // 1. Gentle Cat Stroke: soft dispersed patch ~10 taxels > 0.55 N, peak ~0.95 N, u=0.05 N
    const catP = new Array(64);
    const catU = new Array(64);
    for (let r = 0; r < 8; r++) {
      for (let c = 0; c < 8; c++) {
        const idx = r * 8 + c;
        const dr = r - 3.5;
        const dc = c - 3.5;
        const d2 = dr * dr + dc * dc;
        catP[idx] = Number((0.12 + 0.83 * Math.exp(-d2 / 3.2)).toFixed(2));
        catU[idx] = 0.05;
      }
    }

    // 2. Broad Palm Press: 28 taxels at 0.85 N -> A_tau > 18 -> CLAMP_AND_SLIP (a_tau_exceeded)
    const broadP = new Array(64).fill(0.18);
    const broadU = new Array(64).fill(0.05);
    for (let r = 1; r <= 6; r++) {
      for (let c = 1; c <= 5; c++) {
        if (!(r === 1 && c === 1) && !(r === 6 && c === 5)) {
          broadP[r * 8 + c] = 0.85;
        }
      }
    }

    // 3. Sharp Corner Poke: 2 taxels spiked at 3.25 N -> A_tau <= 18, peak > 3.0 N -> CLAMP_AND_SLIP (peak_pressure_exceeded)
    const sharpP = new Array(64).fill(0.10);
    const sharpU = new Array(64).fill(0.05);
    sharpP[3 * 8 + 3] = 3.25;
    sharpP[3 * 8 + 4] = 2.10;
    sharpP[4 * 8 + 3] = 1.40;

    // 4. Noisy Sensor Uncertainty: 10 taxels at 0.60 N + 10 marginal at 0.45 N + 44 at 0.10 N
    // With u = [10*0.05, 10*0.20, 44*0.00]: a_tau_raw = 10 (safe), a_tau = 20 (>18 -> CLAMP_AND_SLIP)
    const noisyP = new Array(64).fill(0.10);
    const noisyU = new Array(64).fill(0.0);
    for (let i = 0; i < 10; i++) {
      noisyP[i] = 0.60;
      noisyU[i] = 0.05;
    }
    for (let i = 10; i < 20; i++) {
      noisyP[i] = 0.45;
      noisyU[i] = 0.20;
    }

    return {
      gentle_cat_stroke: {
        id: "gentle_cat_stroke",
        label: "Gentle Cat Stroke",
        description: "Soft compliant fur contact (~12 taxels > tau, peak ~1.00 N). Safe to pet.",
        pressure: catP,
        uncertainty: catU
      },
      broad_palm_press: {
        id: "broad_palm_press",
        label: "Broad Palm Press",
        description: "Wide 28-taxel press exceeding A_tau <= 18 accessible-volume bound.",
        pressure: broadP,
        uncertainty: broadU
      },
      sharp_corner_poke: {
        id: "sharp_corner_poke",
        label: "Sharp Corner Poke",
        description: "Localized sharp corner spike (3.30 N effective peak) trips peak pressure cap.",
        pressure: sharpP,
        uncertainty: sharpU
      },
      noisy_sensor_uncertainty: {
        id: "noisy_sensor_uncertainty",
        label: "Noisy Sensor Uncertainty",
        description: "Raw A_tau=10 looks safe, but p+u uncertainty inflation pushes A_tau=20 (>18).",
        pressure: noisyP,
        uncertainty: noisyU
      }
    };
  }

  const PRESETS = buildScenarioPresets();

  // Interactive DOM controller (only activates when index.html simulator DOM elements exist)
  const uiState = {
    tension_N: 2.0,
    compliance_N_per_mm: 0.35,
    clutch_limit_N: 2.2,
    size_key: "medium",
    assembly_mode: "transradial",
    tau: 0.55,
    max_a_tau: 18,
    preset_id: "gentle_cat_stroke",
    pressure_field: PRESETS.gentle_cat_stroke.pressure.slice(),
    uncertainty_field: PRESETS.gentle_cat_stroke.uncertainty.slice()
  };

  function taxelBackgroundColor(pEff, tau) {
    if (pEff > 3.0) return "#dc2626";
    if (pEff > tau) {
      const t = Math.min(1, (pEff - tau) / Math.max(0.1, 3.0 - tau));
      const r = Math.round(245 - t * 25);
      const g = Math.round(185 - t * 105);
      const b = Math.round(70 - t * 40);
      return "rgb(" + r + "," + g + "," + b + ")";
    }
    const t = Math.min(1, pEff / Math.max(0.05, tau));
    const r = Math.round(235 - t * 155);
    const g = Math.round(244 - t * 54);
    const b = Math.round(252 - t * 62);
    return "rgb(" + r + "," + g + "," + b + ")";
  }

  function renderForceCurveSvg(svgEl, simResult) {
    if (!svgEl) return;
    const W = 520;
    const H = 290;
    const padL = 52;
    const padR = 20;
    const padT = 22;
    const padB = 42;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const maxX = 15.0;
    const maxY = 15.0;

    const toX = (t) => padL + (t / maxX) * plotW;
    const toY = (f) => padT + plotH - (Math.min(maxY, f) / maxY) * plotH;

    const eta = SIZE_EFFICIENCY[uiState.size_key];
    const clutchPoints = [];
    const rigidPoints = [];
    for (let t = 0; t <= 15.0001; t += 0.25) {
      const tClamped = Math.min(15.0, t);
      const res = simulate_gentle_touch(
        tClamped,
        uiState.compliance_N_per_mm,
        uiState.size_key,
        uiState.clutch_limit_N,
        1
      );
      clutchPoints.push(toX(tClamped).toFixed(1) + "," + toY(res.fingertip_force_N).toFixed(1));
      rigidPoints.push(toX(tClamped).toFixed(1) + "," + toY(tClamped * eta).toFixed(1));
    }

    const bandTop = toY(3.0);
    const bandBot = toY(1.5);
    const capY = toY(simResult.effective_clutch_limit_N);
    const curX = toX(uiState.tension_N);
    const curY = toY(simResult.fingertip_force_N);

    const gridLines = [];
    for (let y = 0; y <= 15; y += 3) {
      const py = toY(y).toFixed(1);
      gridLines.push(
        '<line x1="' + padL + '" y1="' + py + '" x2="' + (W - padR) + '" y2="' + py + '" stroke="#dce6f0" stroke-width="1"/>' +
        '<text x="' + (padL - 8) + '" y="' + (Number(py) + 4) + '" text-anchor="end" font-size="11" fill="#455a70">' + y + '</text>'
      );
    }
    for (let x = 0; x <= 15; x += 3) {
      const px = toX(x).toFixed(1);
      gridLines.push(
        '<line x1="' + px + '" y1="' + padT + '" x2="' + px + '" y2="' + (H - padB) + '" stroke="#dce6f0" stroke-width="1"/>' +
        '<text x="' + px + '" y="' + (H - padB + 16) + '" text-anchor="middle" font-size="11" fill="#455a70">' + x + '</text>'
      );
    }

    svgEl.setAttribute("viewBox", "0 0 " + W + " " + H);
    svgEl.innerHTML =
      '<rect x="' + padL + '" y="' + bandTop.toFixed(1) + '" width="' + plotW + '" height="' + (bandBot - bandTop).toFixed(1) + '" fill="#d1fae5" opacity="0.75"/>' +
      gridLines.join("") +
      '<line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (H - padB) + '" stroke="#64748b" stroke-width="1.5"/>' +
      '<line x1="' + padL + '" y1="' + (H - padB) + '" x2="' + (W - padR) + '" y2="' + (H - padB) + '" stroke="#64748b" stroke-width="1.5"/>' +
      '<line x1="' + padL + '" y1="' + capY.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + capY.toFixed(1) + '" stroke="#0f766e" stroke-width="1.2" stroke-dasharray="5 4"/>' +
      '<polyline fill="none" stroke="#b91c1c" stroke-width="2" stroke-dasharray="6 4" points="' + rigidPoints.join(" ") + '"/>' +
      '<polyline fill="none" stroke="#0f766e" stroke-width="3" points="' + clutchPoints.join(" ") + '"/>' +
      '<circle cx="' + curX.toFixed(1) + '" cy="' + curY.toFixed(1) + '" r="6" fill="' + (simResult.clutch_slipped ? "#b45309" : "#145e8c") + '" stroke="#ffffff" stroke-width="2"/>' +
      '<text x="' + (padL + 8) + '" y="' + (bandTop + 14).toFixed(1) + '" font-size="11" font-weight="700" fill="#065f46">Gentle Petting Band (1.5-3.0 N)</text>' +
      '<text x="' + (W - padR - 4) + '" y="' + (padT + 14) + '" text-anchor="end" font-size="11" font-weight="700" fill="#b91c1c">Rigid Unclutched Claw (unsafe)</text>' +
      '<text x="' + (W - padR - 4) + '" y="' + (capY - 6).toFixed(1) + '" text-anchor="end" font-size="11" font-weight="700" fill="#0f766e">Zoe Passive Clutch Cap (' + simResult.effective_clutch_limit_N.toFixed(2) + ' N)</text>' +
      '<text x="' + (padL + plotW / 2) + '" y="' + (H - 6) + '" text-anchor="middle" font-size="12" font-weight="600" fill="#102133">Applied Tendon Tension (N)</text>' +
      '<text x="15" y="' + (padT + plotH / 2) + '" text-anchor="middle" font-size="12" font-weight="600" fill="#102133" transform="rotate(-90 15 ' + (padT + plotH / 2) + ')">Fingertip Force (N)</text>';
  }

  function renderTaxelHeatmap(gridEl, safetyResult) {
    if (!gridEl) return;
    gridEl.innerHTML = "";
    for (let i = 0; i < 64; i++) {
      const p = uiState.pressure_field[i];
      const u = uiState.uncertainty_field[i];
      const pEff = p + u;
      const cell = document.createElement("button");
      cell.type = "button";
      cell.className = "taxel-cell";
      if (pEff > safetyResult.tau) cell.classList.add("exceeds-tau");
      if (pEff > 3.0) cell.classList.add("exceeds-peak");
      cell.style.backgroundColor = taxelBackgroundColor(pEff, safetyResult.tau);
      cell.style.color = pEff > 1.6 ? "#ffffff" : "#102133";
      cell.textContent = pEff.toFixed(2);
      const r = Math.floor(i / 8);
      const c = i % 8;
      cell.title = "Taxel (" + r + "," + c + "): p=" + p.toFixed(2) + " N, u=" + u.toFixed(2) + " N, p_eff=" + pEff.toFixed(2) + " N (click to boost +0.5 N, Shift+click to reset)";
      cell.setAttribute("aria-label", cell.title);
      cell.dataset.index = String(i);
      cell.addEventListener("click", function (ev) {
        const idx = Number(cell.dataset.index);
        if (ev.shiftKey) {
          uiState.pressure_field[idx] = 0.10;
        } else {
          const next = uiState.pressure_field[idx] + 0.50;
          uiState.pressure_field[idx] = next > 3.55 ? 0.10 : Number(next.toFixed(2));
        }
        uiState.preset_id = "custom";
        renderDashboard();
      });
      gridEl.appendChild(cell);
    }
  }

  function renderDashboard() {
    const simResult = simulate_gentle_touch(
      uiState.tension_N,
      uiState.compliance_N_per_mm,
      uiState.size_key,
      uiState.clutch_limit_N,
      50
    );
    const safetyResult = evaluate_tactile_safety(
      uiState.pressure_field,
      uiState.uncertainty_field,
      uiState.tau,
      uiState.max_a_tau
    );

    const setText = (id, text) => {
      const el = document.getElementById(id);
      if (el) el.textContent = text;
    };

    setText("val-tension", uiState.tension_N.toFixed(1) + " N");
    setText("val-compliance", uiState.compliance_N_per_mm.toFixed(2) + " N/mm");
    setText("val-clutch", uiState.clutch_limit_N.toFixed(1) + " N");
    setText("val-tau", uiState.tau.toFixed(2) + " N");
    setText("val-max-atau", String(uiState.max_a_tau));

    setText("out-fingertip-force", simResult.fingertip_force_N.toFixed(3) + " N");
    setText("out-clutch-state", simResult.clutch_slipped ? "SLIPPED (capped)" : "COMPLIANT");
    setText("out-tendon-elong", simResult.tendon_elongation_mm.toFixed(2) + " mm");
    setText("out-joint-angles", "MCP " + simResult.joint_angles_deg.mcp_deg.toFixed(1) + "° / PIP " + simResult.joint_angles_deg.pip_deg.toFixed(1) + "° / DIP " + simResult.joint_angles_deg.dip_deg.toFixed(1) + "°");

    setText("out-atau-raw", String(safetyResult.a_tau_raw) + " / 64");
    setText("out-atau-eff", String(safetyResult.a_tau) + " / " + safetyResult.max_a_tau);
    setText("out-peak-eff", safetyResult.effective_peak_pressure_N.toFixed(2) + " N");
    setText("out-reason", safetyResult.reason);

    const badge = document.getElementById("out-gate-badge");
    if (badge) {
      badge.textContent = safetyResult.action;
      badge.className = "status-badge " + (safetyResult.gate_open ? "safe" : "clamp");
    }

    const metaBox = document.getElementById("out-safety-metadata");
    if (metaBox) {
      metaBox.textContent = JSON.stringify(simResult.safety_metadata) + " | reason=" + safetyResult.reason;
    }

    // Update size spec summary & assembly mode deep link
    const sz = PEDIATRIC_SIZES[uiState.size_key];
    const modeLabel = uiState.assembly_mode === "full_arm"
      ? "Above-Elbow Full Arm (Upper Cuff " + sz.upper_cuff_length_mm + " mm + Hinged Elbow 0-" + sz.elbow_flexion_max_deg + "° + Transradial)"
      : "Transradial Below-Elbow (Forearm " + sz.forearm_length_mm + " mm + Washable Liner " + sz.liner_allowance_mm + " mm + Clutch + Compliant Hand)";
    setText("out-assembly-summary", modeLabel + " | Growth travel: " + sz.growth_slot_travel_mm + " mm | Palm: " + sz.palm_width_mm + " mm");

    const sizeCode = uiState.size_key === "small" ? "S" : (uiState.size_key === "large" ? "L" : "M");
    const viewerHref = "./viewer.html?mode=" + encodeURIComponent(uiState.assembly_mode) + "&size=" + encodeURIComponent(sizeCode);
    const deepLink = document.getElementById("assembly-viewer-link");
    if (deepLink) {
      deepLink.setAttribute("href", viewerHref);
    }

    // Sync active button states
    document.querySelectorAll("[data-size-btn]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-size-btn") === uiState.size_key);
    });
    document.querySelectorAll("[data-mode-btn]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-mode-btn") === uiState.assembly_mode);
    });
    document.querySelectorAll("[data-preset-btn]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-preset-btn") === uiState.preset_id);
    });
    document.querySelectorAll("[data-size-card]").forEach((card) => {
      card.classList.toggle("highlight", card.getAttribute("data-size-card") === uiState.size_key);
    });

    const presetDesc = document.getElementById("preset-description");
    if (presetDesc) {
      if (uiState.preset_id === "custom") {
        presetDesc.textContent = "Custom interactive taxel pattern (click taxels to boost pressure, Shift+click to reset).";
      } else if (PRESETS[uiState.preset_id]) {
        presetDesc.textContent = PRESETS[uiState.preset_id].description;
      }
    }

    renderForceCurveSvg(document.getElementById("force-curve-svg"), simResult);
    renderTaxelHeatmap(document.getElementById("taxel-grid"), safetyResult);
  }

  function bindDashboardDom() {
    const tensionSlider = document.getElementById("ctrl-tension");
    if (!tensionSlider) return; // Not on index.html

    const compSlider = document.getElementById("ctrl-compliance");
    const clutchSlider = document.getElementById("ctrl-clutch");
    const tauSlider = document.getElementById("ctrl-tau");
    const maxATauSlider = document.getElementById("ctrl-max-atau");

    tensionSlider.addEventListener("input", () => {
      uiState.tension_N = parseFloat(tensionSlider.value);
      renderDashboard();
    });
    if (compSlider) {
      compSlider.addEventListener("input", () => {
        uiState.compliance_N_per_mm = parseFloat(compSlider.value);
        renderDashboard();
      });
    }
    if (clutchSlider) {
      clutchSlider.addEventListener("input", () => {
        uiState.clutch_limit_N = parseFloat(clutchSlider.value);
        renderDashboard();
      });
    }
    if (tauSlider) {
      tauSlider.addEventListener("input", () => {
        uiState.tau = parseFloat(tauSlider.value);
        renderDashboard();
      });
    }
    if (maxATauSlider) {
      maxATauSlider.addEventListener("input", () => {
        uiState.max_a_tau = parseInt(maxATauSlider.value, 10);
        renderDashboard();
      });
    }

    document.querySelectorAll("[data-size-btn]").forEach((btn) => {
      btn.addEventListener("click", () => {
        uiState.size_key = btn.getAttribute("data-size-btn");
        renderDashboard();
      });
    });

    document.querySelectorAll("[data-mode-btn]").forEach((btn) => {
      btn.addEventListener("click", () => {
        uiState.assembly_mode = btn.getAttribute("data-mode-btn");
        renderDashboard();
      });
    });

    document.querySelectorAll("[data-preset-btn]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pid = btn.getAttribute("data-preset-btn");
        if (PRESETS[pid]) {
          uiState.preset_id = pid;
          uiState.pressure_field = PRESETS[pid].pressure.slice();
          uiState.uncertainty_field = PRESETS[pid].uncertainty.slice();
          renderDashboard();
        }
      });
    });

    renderDashboard();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", bindDashboardDom);
    } else {
      bindDashboardDom();
    }
  }

  global.ZoeKinematics = Object.freeze({
    SAFETY_METADATA: SAFETY_METADATA,
    DISCLAIMER_SINGLE_LINE: DISCLAIMER_SINGLE_LINE,
    PEDIATRIC_SIZES: PEDIATRIC_SIZES,
    CLUTCH_SPEC: CLUTCH_SPEC,
    KLOSTER_SAFETY_SPEC: KLOSTER_SAFETY_SPEC,
    PRESETS: PRESETS,
    roundHalfEven6: roundHalfEven6,
    simulate_gentle_touch: simulate_gentle_touch,
    kloster_accessible_volume: kloster_accessible_volume,
    evaluate_tactile_safety: evaluate_tactile_safety,
    getState: function () {
      return Object.assign({}, uiState, {
        pressure_field: uiState.pressure_field.slice(),
        uncertainty_field: uiState.uncertainty_field.slice()
      });
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
