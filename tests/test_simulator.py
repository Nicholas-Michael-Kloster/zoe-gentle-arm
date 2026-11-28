"""Pure-Python stdlib unit tests for zoe_gentle_arm specs, simulator, and tactile safety."""

from __future__ import annotations

import ast
import json
import sys
import unittest
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import zoe_gentle_arm
from zoe_gentle_arm.simulator import simulate_gentle_touch
from zoe_gentle_arm.specs import (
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
from zoe_gentle_arm.tactile_safety import (
    evaluate_tactile_safety,
    kloster_accessible_volume,
)

_FORBIDDEN_HOME = "/home/" + "cowboy"


class TestStdlibAndFraming(unittest.TestCase):
    def test_pure_stdlib_imports_only(self) -> None:
        allowed_roots = set(sys.stdlib_module_names) | {"zoe_gentle_arm", "__future__"}
        for folder in (_PROJECT_ROOT / "zoe_gentle_arm", _PROJECT_ROOT / "tests"):
            py_files = sorted(folder.glob("*.py"))
            self.assertGreaterEqual(len(py_files), 2)
            for py_file in py_files:
                tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            root_mod = alias.name.split(".")[0]
                            self.assertIn(
                                root_mod,
                                allowed_roots,
                                f"{py_file.name} imports non-stdlib module {alias.name!r}",
                            )
                    elif isinstance(node, ast.ImportFrom):
                        if node.level > 0:
                            continue
                        if node.module:
                            root_mod = node.module.split(".")[0]
                            self.assertIn(
                                root_mod,
                                allowed_roots,
                                f"{py_file.name} imports non-stdlib module {node.module!r}",
                            )

    def test_public_package_exports(self) -> None:
        expected = {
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
        }
        self.assertTrue(expected.issubset(set(zoe_gentle_arm.__all__)))
        for name in expected:
            self.assertTrue(hasattr(zoe_gentle_arm, name))

    def test_safety_metadata_exact(self) -> None:
        expected = {
            "medical_device_cleared": False,
            "clinical_action_authorized": False,
            "cure_claim": False,
            "sentience_claimed": False,
            "executed": False,
            "tokens_used": 0,
        }
        self.assertEqual(SAFETY_METADATA, expected)
        copy_meta = get_safety_metadata()
        self.assertEqual(copy_meta, expected)
        copy_meta["executed"] = True
        self.assertFalse(SAFETY_METADATA["executed"])

    def test_r4_disclaimers_and_no_home_leaks(self) -> None:
        for text in (DISCLAIMER_SINGLE_LINE, DISCLAIMER_FULL, DISCLAIMER_TEXT):
            self.assertIn("PROTOTYPE", text.upper())
            self.assertIn("Certified Prosthetist-Orthotist", text)
            self.assertIn("CPO", text)
            self.assertIn("pediatric occupational therapist", text.lower())
            self.assertIn("regulatory", text.lower())
            self.assertNotIn(_FORBIDDEN_HOME, text)
        self.assertEqual(DISCLAIMER_TEXT.splitlines()[0], DISCLAIMER_SINGLE_LINE)

        sim_out = json.dumps(simulate_gentle_touch(2.0, 0.35), allow_nan=False)
        safe_out = json.dumps(evaluate_tactile_safety([0.2] * 64), allow_nan=False)
        self.assertNotIn(_FORBIDDEN_HOME, sim_out)
        self.assertNotIn(_FORBIDDEN_HOME, safe_out)


class TestPediatricAndSafetySpecs(unittest.TestCase):
    def test_pediatric_sizes_geometry_and_monotonicity(self) -> None:
        self.assertEqual(set(PEDIATRIC_SIZES.keys()), {"small", "medium", "large"})
        required_fields = {
            "age_range_years",
            "forearm_length_mm",
            "proximal_radius_mm",
            "wrist_radius_mm",
            "liner_allowance_mm",
            "upper_cuff_length_mm",
            "upper_radius_mm",
            "palm_width_mm",
            "finger_lengths_mm",
            "growth_slot_travel_mm",
            "joint_clearance_mm",
            "socket_wall_mm",
        }
        for key, spec in PEDIATRIC_SIZES.items():
            self.assertTrue(required_fields.issubset(spec.keys()), f"Missing fields in {key}")
            self.assertGreaterEqual(spec["liner_allowance_mm"], 2.5)
            self.assertLessEqual(spec["liner_allowance_mm"], 3.5)
            self.assertGreater(spec["proximal_radius_mm"], spec["wrist_radius_mm"])
            self.assertGreater(spec["upper_radius_mm"], spec["proximal_radius_mm"])
            self.assertGreater(spec["joint_clearance_mm"], 0.0)
            self.assertGreater(spec["growth_slot_travel_mm"], 0.0)

        for field in (
            "forearm_length_mm",
            "proximal_radius_mm",
            "wrist_radius_mm",
            "upper_cuff_length_mm",
            "upper_radius_mm",
            "palm_width_mm",
            "growth_slot_travel_mm",
        ):
            self.assertLess(PEDIATRIC_SIZES["small"][field], PEDIATRIC_SIZES["medium"][field])
            self.assertLess(PEDIATRIC_SIZES["medium"][field], PEDIATRIC_SIZES["large"][field])

        copy_spec = get_size_spec("medium")
        copy_spec["forearm_length_mm"] = 999.0
        self.assertEqual(PEDIATRIC_SIZES["medium"]["forearm_length_mm"], 190.0)
        with self.assertRaises(ValueError):
            get_size_spec("xlarge")

    def test_clutch_and_kloster_constants(self) -> None:
        self.assertEqual(CLUTCH_SPEC["min_force_N"], 1.5)
        self.assertEqual(CLUTCH_SPEC["nominal_force_N"], 2.2)
        self.assertEqual(CLUTCH_SPEC["max_force_N"], 3.0)
        self.assertEqual(CLUTCH_SPEC["moment_arm_mm"], 18.0)
        self.assertEqual(CLUTCH_SPEC["tendon_stiffness_N_per_mm"], 0.45)

        self.assertEqual(KLOSTER_SAFETY_SPEC["grid_rows"], 8)
        self.assertEqual(KLOSTER_SAFETY_SPEC["grid_cols"], 8)
        self.assertEqual(KLOSTER_SAFETY_SPEC["default_tau"], 0.55)
        self.assertEqual(KLOSTER_SAFETY_SPEC["max_safe_a_tau"], 18)
        self.assertEqual(KLOSTER_SAFETY_SPEC["max_peak_pressure_N"], 3.0)


class TestGentleTouchSimulator(unittest.TestCase):
    def test_zero_tension(self) -> None:
        res = simulate_gentle_touch(0.0, 0.35)
        self.assertEqual(res["fingertip_force_N"], 0.0)
        self.assertFalse(res["clutch_slipped"])
        self.assertEqual(res["joint_angles_deg"], {"mcp_deg": 0.0, "pip_deg": 0.0, "dip_deg": 0.0})

    def test_under_threshold_gentle_touch(self) -> None:
        res = simulate_gentle_touch(1.0, 0.50)
        self.assertFalse(res["clutch_slipped"])
        self.assertGreater(res["fingertip_force_N"], 0.0)
        self.assertLess(res["fingertip_force_N"], 1.5)

    def test_nominal_gentle_touch_on_compliant_target(self) -> None:
        res = simulate_gentle_touch(2.0, 0.35, size_key="medium", clutch_limit_N=2.2)
        self.assertFalse(res["clutch_slipped"])
        self.assertGreaterEqual(res["fingertip_force_N"], 1.5)
        self.assertLessEqual(res["fingertip_force_N"], 2.2)

    def test_overload_forces_are_capped_by_passive_clutch(self) -> None:
        for tension in (15.0, 100.0, 500.0):
            res = simulate_gentle_touch(tension, 10.0, clutch_limit_N=2.2)
            self.assertTrue(res["clutch_slipped"])
            self.assertGreaterEqual(res["fingertip_force_N"], 1.5)
            self.assertLessEqual(res["fingertip_force_N"], 2.2)
            self.assertLessEqual(res["peak_force_N"], 3.0)

    def test_out_of_band_clutch_limit_is_clamped_safely(self) -> None:
        for requested, expected_cap in ((0.2, 1.5), (5.0, 3.0), (100.0, 3.0)):
            res = simulate_gentle_touch(25.0, 5.0, clutch_limit_N=requested)
            self.assertTrue(res["clutch_clamped"])
            self.assertEqual(res["effective_clutch_limit_N"], expected_cap)
            self.assertLessEqual(res["fingertip_force_N"], expected_cap)
            self.assertLessEqual(res["fingertip_force_N"], 3.0)

    def test_high_stiffness_under_overload_stays_below_3N(self) -> None:
        res = simulate_gentle_touch(500.0, 1000.0, clutch_limit_N=3.0)
        self.assertTrue(res["clutch_slipped"])
        self.assertLessEqual(res["fingertip_force_N"], 3.0)
        self.assertLessEqual(res["peak_force_N"], 3.0)

    def test_soft_vs_rigid_compliance_differentiation(self) -> None:
        soft = simulate_gentle_touch(2.0, 0.08, steps=40)
        rigid = simulate_gentle_touch(2.0, 25.0, steps=40)
        self.assertGreater(soft["target_deflection_mm"], rigid["target_deflection_mm"])
        self.assertGreater(soft["joint_angles_deg"]["mcp_deg"], rigid["joint_angles_deg"]["mcp_deg"])

    def test_size_presets_produce_distinct_valid_outputs(self) -> None:
        results = {k: simulate_gentle_touch(2.2, 0.4, size_key=k) for k in ("small", "medium", "large")}
        self.assertNotEqual(results["small"]["fingertip_force_N"], results["large"]["fingertip_force_N"])
        for res in results.values():
            self.assertLessEqual(res["fingertip_force_N"], 3.0)

    def test_trajectory_monotonicity_determinism_and_json(self) -> None:
        r1 = simulate_gentle_touch(12.0, 0.8, steps=30)
        r2 = simulate_gentle_touch(12.0, 0.8, steps=30)
        self.assertEqual(r1, r2)
        self.assertEqual(len(r1["trajectory"]), 30)

        prev_f = -1.0
        prev_mcp = -1.0
        for step in r1["trajectory"]:
            self.assertGreaterEqual(step["fingertip_force_N"], prev_f)
            self.assertLessEqual(step["fingertip_force_N"], 3.0)
            self.assertGreaterEqual(step["joint_angles_deg"]["mcp_deg"], prev_mcp)
            prev_f = step["fingertip_force_N"]
            prev_mcp = step["joint_angles_deg"]["mcp_deg"]

        encoded = json.dumps(r1, allow_nan=False)
        decoded = json.loads(encoded)
        self.assertEqual(decoded["safety_metadata"], SAFETY_METADATA)
        self.assertIn("CPO", decoded["disclaimer"])

        single = simulate_gentle_touch(5.0, 0.5, steps=1)
        self.assertEqual(len(single["trajectory"]), 1)
        self.assertLessEqual(single["fingertip_force_N"], 3.0)

    def test_invalid_inputs_raise_value_error(self) -> None:
        bad_calls = [
            (-1.0, 0.5, "medium", 2.2, 10),
            (1.0, 0.0, "medium", 2.2, 10),
            (1.0, -0.5, "medium", 2.2, 10),
            (1.0, 0.5, "xl", 2.2, 10),
            (1.0, 0.5, "medium", 2.2, 0),
            (1.0, 0.5, "medium", -1.0, 10),
            (float("nan"), 0.5, "medium", 2.2, 10),
            (float("inf"), 0.5, "medium", 2.2, 10),
            (True, 0.5, "medium", 2.2, 10),
        ]
        for args in bad_calls:
            with self.assertRaises(ValueError):
                simulate_gentle_touch(*args)


class TestKlosterTactileSafety(unittest.TestCase):
    def test_strict_greater_than_boundary(self) -> None:
        tau = 0.55
        field = [0.0, tau, tau + 1e-6, 1.0]
        self.assertEqual(kloster_accessible_volume(field, tau), 2)

    def test_kloster_and_evaluate_validation(self) -> None:
        with self.assertRaises(ValueError):
            kloster_accessible_volume([], 0.55)
        with self.assertRaises(ValueError):
            kloster_accessible_volume([-0.1, 0.2], 0.55)
        with self.assertRaises(ValueError):
            kloster_accessible_volume([float("nan"), 0.2], 0.55)
        with self.assertRaises(ValueError):
            kloster_accessible_volume([True, 0.2], 0.55)
        with self.assertRaises(ValueError):
            evaluate_tactile_safety([0.2] * 63)
        with self.assertRaises(ValueError):
            evaluate_tactile_safety([0.2] * 64, uncertainty_field=[0.1] * 63)

    def test_a_tau_threshold_gating(self) -> None:
        safe_field = [0.8] * 18 + [0.2] * 46
        safe_res = evaluate_tactile_safety(safe_field, tau=0.55, max_a_tau=18)
        self.assertEqual(safe_res["a_tau"], 18)
        self.assertTrue(safe_res["gate_open"])
        self.assertEqual(safe_res["action"], "ALLOW_GENTLE_TOUCH")

        unsafe_field = [0.8] * 19 + [0.2] * 45
        unsafe_res = evaluate_tactile_safety(unsafe_field, tau=0.55, max_a_tau=18)
        self.assertEqual(unsafe_res["a_tau"], 19)
        self.assertFalse(unsafe_res["gate_open"])
        self.assertEqual(unsafe_res["action"], "CLAMP_AND_SLIP")

    def test_single_taxel_peak_spike_triggers_clamp_and_slip(self) -> None:
        spike_field = [3.1] + [0.1] * 63
        res = evaluate_tactile_safety(spike_field, tau=0.55, max_a_tau=18)
        self.assertEqual(res["a_tau"], 1)
        self.assertFalse(res["gate_open"])
        self.assertEqual(res["action"], "CLAMP_AND_SLIP")
        self.assertEqual(res["reason"], "peak_pressure_exceeded")

    def test_uncertainty_inflation_trips_gate(self) -> None:
        p = [0.6] * 10 + [0.45] * 10 + [0.1] * 44
        u = [0.05] * 10 + [0.20] * 10 + [0.0] * 44
        res = evaluate_tactile_safety(p, uncertainty_field=u, tau=0.55, max_a_tau=18)
        self.assertEqual(res["a_tau_raw"], 10)
        self.assertEqual(res["a_tau"], 20)
        self.assertTrue(res["uncertainty_applied"])
        self.assertFalse(res["gate_open"])
        self.assertEqual(res["action"], "CLAMP_AND_SLIP")

        p2 = [2.8] + [0.1] * 63
        u2 = [0.3] + [0.0] * 63
        res2 = evaluate_tactile_safety(p2, uncertainty_field=u2, tau=0.55, max_a_tau=18)
        self.assertFalse(res2["gate_open"])
        self.assertEqual(res2["action"], "CLAMP_AND_SLIP")

    def test_determinism_and_json_metadata(self) -> None:
        field = [0.7] * 12 + [0.2] * 52
        r1 = evaluate_tactile_safety(field)
        r2 = evaluate_tactile_safety(field)
        self.assertEqual(r1, r2)
        encoded = json.dumps(r1, allow_nan=False)
        decoded = json.loads(encoded)
        self.assertEqual(decoded["safety_metadata"], SAFETY_METADATA)
        self.assertIn("CPO", decoded["disclaimer"])


if __name__ == "__main__":
    unittest.main()
