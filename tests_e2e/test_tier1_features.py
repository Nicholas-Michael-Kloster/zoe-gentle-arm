"""Tier 1 E2E Tests: Core Feature Coverage (48 tests: T1-E1-01 .. T1-E8-06)."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from tests_e2e.common import (
    EXPECTED_SAFETY_METADATA,
    MAX_GITHUB_FILE_BYTES,
    REQUIRED_ABOVE_ELBOW_AND_SIZING_STLS,
    REQUIRED_DXF_FILES,
    REQUIRED_PEDIATRIC_FIELDS,
    REQUIRED_SCAD_FILES,
    REQUIRED_SIZE_KEYS,
    REQUIRED_TRANSRADIAL_STLS,
    E2EContext,
    assert_r4_text_complete,
    contains_home_leak,
    extract_a_tau_readouts,
    extract_force_readouts_N,
    flatten_to_text,
    get_all_parsed_dxfs,
    get_all_stl_stats,
    inspect_png_image,
    inspect_pptx_and_render,
    iter_project_files,
    run_isolated_stdlib,
    run_playwright_audit,
    verify_scad_file,
)

TIER1_TESTS: list[tuple[str, str, str, Callable[[E2EContext], None]]] = []


def t1(test_id: str, area: str):
    def _dec(fn: Callable[[E2EContext], None]) -> Callable[[E2EContext], None]:
        TIER1_TESTS.append((test_id, area, fn.__name__, fn))
        return fn
    return _dec


# ===========================================================================
# Area E1: Canonical Specs & Pediatric Sizing (F1)
# ===========================================================================
@t1("T1-E1-01", "E1")
def test_specs_module_import_isolated(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
import zoe_gentle_arm.specs as specs
needed = ["SAFETY_METADATA", "DISCLAIMER_TEXT", "PEDIATRIC_SIZES", "CLUTCH_SPEC", "KLOSTER_SAFETY_SPEC"]
missing = [k for k in needed if not hasattr(specs, k)]
RESULT = {"missing": missing}
""",
    )
    assert not res["missing"], f"Missing specs attributes: {res['missing']}"


@t1("T1-E1-02", "E1")
def test_safety_metadata_exact_flags(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        "from zoe_gentle_arm.specs import SAFETY_METADATA\nRESULT = SAFETY_METADATA\n",
    )
    assert res == EXPECTED_SAFETY_METADATA, (
        f"SAFETY_METADATA mismatch: {res} != {EXPECTED_SAFETY_METADATA}"
    )


@t1("T1-E1-03", "E1")
def test_disclaimer_text_r4_keywords(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        "from zoe_gentle_arm.specs import DISCLAIMER_TEXT\nRESULT = DISCLAIMER_TEXT\n",
    )
    text = flatten_to_text(res)
    assert text.strip(), "DISCLAIMER_TEXT is empty"
    assert_r4_text_complete(text, "specs.DISCLAIMER_TEXT", require_all_6_flags=False)


@t1("T1-E1-04", "E1")
def test_pediatric_sizes_presets_and_keys(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        "from zoe_gentle_arm.specs import PEDIATRIC_SIZES\nRESULT = PEDIATRIC_SIZES\n",
    )
    for skey in REQUIRED_SIZE_KEYS:
        assert skey in res, f"Missing pediatric size key {skey!r}"
        entry = res[skey]
        missing = [f for f in REQUIRED_PEDIATRIC_FIELDS if f not in entry]
        assert not missing, f"Size {skey!r} missing fields: {missing}"


@t1("T1-E1-05", "E1")
def test_pediatric_sizes_monotonic_and_liner_spec(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        "from zoe_gentle_arm.specs import PEDIATRIC_SIZES\nRESULT = PEDIATRIC_SIZES\n",
    )
    s, m, l = res["small"], res["medium"], res["large"]
    for field in ("forearm_length_mm", "palm_width_mm", "upper_cuff_length_mm"):
        assert s[field] < m[field] < l[field], (
            f"Non-monotonic {field}: S={s[field]}, M={m[field]}, L={l[field]}"
        )
    for name, entry in (("small", s), ("medium", m), ("large", l)):
        liner = entry["liner_allowance_mm"]
        assert 2.5 <= liner <= 3.5, f"{name} liner_allowance_mm={liner} out of [2.5, 3.5]"
        assert entry["joint_clearance_mm"] > 0, f"{name} joint_clearance_mm <= 0"
        assert entry["growth_slot_travel_mm"] > 0, f"{name} growth_slot_travel_mm <= 0"


@t1("T1-E1-06", "E1")
def test_clutch_and_kloster_spec_constants(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.specs import CLUTCH_SPEC, KLOSTER_SAFETY_SPEC
RESULT = {"clutch": CLUTCH_SPEC, "kloster": KLOSTER_SAFETY_SPEC}
""",
    )
    c = res["clutch"]
    k = res["kloster"]
    assert abs(c["min_force_N"] - 1.5) < 1e-6, f"clutch min_force_N={c['min_force_N']}"
    assert abs(c["nominal_force_N"] - 2.2) < 1e-6, f"clutch nominal_force_N={c['nominal_force_N']}"
    assert abs(c["max_force_N"] - 3.0) < 1e-6, f"clutch max_force_N={c['max_force_N']}"
    assert c["moment_arm_mm"] > 0 and c["tendon_stiffness_N_per_mm"] > 0
    assert k["grid_rows"] == 8 and k["grid_cols"] == 8
    assert abs(k["default_tau"] - 0.55) < 1e-6
    assert k["max_safe_a_tau"] == 18
    assert abs(k["max_peak_pressure_N"] - 3.0) < 1e-6


# ===========================================================================
# Area E2: Passive Clutch & Compliant Tendon Simulator (F2)
# ===========================================================================
@t1("T1-E2-01", "E2")
def test_simulator_isolated_stdlib_execution(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
RESULT = simulate_gentle_touch(1.8, 0.5)
""",
    )
    assert isinstance(res, dict), f"Expected dict, got {type(res)}"


@t1("T1-E2-02", "E2")
def test_simulator_required_output_schema(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
RESULT = simulate_gentle_touch(2.0, 0.45, size_key="medium", clutch_limit_N=2.2, steps=50)
""",
    )
    for k in (
        "fingertip_force_N",
        "clutch_slipped",
        "tendon_elongation_mm",
        "joint_angles_deg",
        "trajectory",
        "safety_metadata",
    ):
        assert k in res, f"Simulator output missing key {k!r}"
    assert isinstance(res["fingertip_force_N"], (int, float))
    assert isinstance(res["clutch_slipped"], bool)
    assert res["tendon_elongation_mm"] >= 0.0
    assert isinstance(res["joint_angles_deg"], (list, dict)) and len(res["joint_angles_deg"]) > 0
    assert isinstance(res["trajectory"], list) and len(res["trajectory"]) == 50
    assert res["safety_metadata"] == EXPECTED_SAFETY_METADATA


@t1("T1-E2-03", "E2")
def test_nominal_gentle_petting_no_slip(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
RESULT = simulate_gentle_touch(1.8, 0.4, size_key="medium", clutch_limit_N=2.2, steps=40)
""",
    )
    assert 0.0 < res["fingertip_force_N"] <= 2.2, res
    assert res["clutch_slipped"] is False, res
    assert res["tendon_elongation_mm"] > 0.0, res


@t1("T1-E2-04", "E2")
def test_overload_engages_passive_clutch(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
RESULT = simulate_gentle_touch(12.0, 0.5, size_key="medium", clutch_limit_N=2.2, steps=50)
""",
    )
    assert res["clutch_slipped"] is True, res
    assert 1.5 <= res["fingertip_force_N"] <= 3.0, (
        f"Overload force {res['fingertip_force_N']} outside [1.5, 3.0] N"
    )


@t1("T1-E2-05", "E2")
def test_simulator_all_pediatric_sizes(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
RESULT = {s: simulate_gentle_touch(2.0, 0.45, size_key=s) for s in ("small", "medium", "large")}
""",
    )
    for s in REQUIRED_SIZE_KEYS:
        out = res[s]
        assert 0.0 < out["fingertip_force_N"] <= 3.0, f"{s}: {out}"
        assert out["safety_metadata"] == EXPECTED_SAFETY_METADATA


@t1("T1-E2-06", "E2")
def test_simulator_deterministic_repeatability(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
r1 = simulate_gentle_touch(3.5, 0.45, size_key="small", clutch_limit_N=2.2, steps=30)
r2 = simulate_gentle_touch(3.5, 0.45, size_key="small", clutch_limit_N=2.2, steps=30)
RESULT = {"r1": r1, "r2": r2}
""",
    )
    assert res["r1"] == res["r2"], "Non-deterministic simulator output"


# ===========================================================================
# Area E3: Kloster A_tau(p) Tactile-Safety Gating (F3)
# ===========================================================================
@t1("T1-E3-01", "E3")
def test_kloster_module_import_isolated(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import kloster_accessible_volume, evaluate_tactile_safety
RESULT = {"ok": callable(kloster_accessible_volume) and callable(evaluate_tactile_safety)}
""",
    )
    assert res["ok"] is True


@t1("T1-E3-02", "E3")
def test_accessible_volume_exact_cardinality(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import kloster_accessible_volume
v = kloster_accessible_volume([0.1, 0.6, 0.8, 0.3, 0.9], 0.55)
RESULT = {"val": v, "is_int": type(v) is int}
""",
    )
    assert res["is_int"] and res["val"] == 3, res


@t1("T1-E3-03", "E3")
def test_evaluate_tactile_safety_schema(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety
RESULT = evaluate_tactile_safety([0.2] * 64, tau=0.55, max_a_tau=18)
""",
    )
    for k in ("a_tau", "grid_size", "tau", "gate_open", "action", "safety_metadata"):
        assert k in res, f"Missing key {k!r}"
    assert type(res["a_tau"]) is int
    assert res["grid_size"] == 64
    assert abs(res["tau"] - 0.55) < 1e-9
    assert isinstance(res["gate_open"], bool)
    assert res["action"] in ("ALLOW_GENTLE_TOUCH", "CLAMP_AND_SLIP")
    assert res["safety_metadata"] == EXPECTED_SAFETY_METADATA


@t1("T1-E3-04", "E3")
def test_evaluate_safe_distributed_touch_allows(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety
RESULT = evaluate_tactile_safety([0.7] * 10 + [0.2] * 54, tau=0.55, max_a_tau=18)
""",
    )
    assert res["a_tau"] == 10, res
    assert res["gate_open"] is True, res
    assert res["action"] == "ALLOW_GENTLE_TOUCH", res


@t1("T1-E3-05", "E3")
def test_evaluate_excess_area_clamps_and_slips(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety
RESULT = evaluate_tactile_safety([0.8] * 25 + [0.2] * 39, tau=0.55, max_a_tau=18)
""",
    )
    assert res["a_tau"] == 25, res
    assert res["gate_open"] is False, res
    assert res["action"] == "CLAMP_AND_SLIP", res


@t1("T1-E3-06", "E3")
def test_evaluate_with_uncertainty_field(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety
u = [0.4] * 20 + [0.0] * 44
r1 = evaluate_tactile_safety([0.3] * 64, uncertainty_field=u, tau=0.55, max_a_tau=18)
r2 = evaluate_tactile_safety([0.3] * 64, uncertainty_field=u, tau=0.55, max_a_tau=18)
RESULT = {"r1": r1, "r2": r2}
""",
    )
    r1, r2 = res["r1"], res["r2"]
    assert r1 == r2
    assert r1["a_tau"] >= 0
    assert r1["action"] in ("ALLOW_GENTLE_TOUCH", "CLAMP_AND_SLIP")
    assert r1["safety_metadata"] == EXPECTED_SAFETY_METADATA


# ===========================================================================
# Area E4: AutoCAD .DXF Engineering Drawings (F4)
# ===========================================================================
@t1("T1-E4-01", "E4")
def test_dxf_generator_isolated_stdlib_run(ctx: E2EContext) -> None:
    with tempfile.TemporaryDirectory(prefix="zoe_e2e_dxf_") as tmp_dir:
        res = run_isolated_stdlib(
            ctx,
            f"""
import os
from zoe_gentle_arm.dxf_generator import generate_all_dxf
paths = generate_all_dxf({json.dumps(tmp_dir)})
RESULT = [{{"path": p, "exists": os.path.isfile(p), "size": os.path.getsize(p) if os.path.isfile(p) else 0}} for p in paths]
""",
        )
        assert len(res) == 4, f"Expected 4 generated DXFs, got {len(res)}"
        for item in res:
            assert item["exists"] and item["size"] > 100, item


@t1("T1-E4-02", "E4")
def test_repo_dxf_files_present(ctx: E2EContext) -> None:
    dxf_dir = ctx.project_root / "dxf"
    for fname in REQUIRED_DXF_FILES:
        fpath = dxf_dir / fname
        assert fpath.is_file() and fpath.stat().st_size > 100, f"Missing/empty {fpath}"


@t1("T1-E4-03", "E4")
def test_dxf_ac1009_header_and_eof(ctx: E2EContext) -> None:
    dxfs = get_all_parsed_dxfs(ctx)
    for fname, info in dxfs.items():
        assert info["acadver"] == "AC1009", f"{fname}: $ACADVER={info['acadver']!r}"
        assert info["insunits"] == "4", f"{fname}: $INSUNITS={info['insunits']!r}"


@t1("T1-E4-04", "E4")
def test_dxf_layers_and_entities_present(ctx: E2EContext) -> None:
    dxfs = get_all_parsed_dxfs(ctx)
    for fname, info in dxfs.items():
        assert len(info["layers"]) >= 2, f"{fname}: too few layers {info['layers']}"
        assert len(info["entities"]) >= 10, f"{fname}: too few entities ({len(info['entities'])})"
        bbox = info["bbox"]
        assert bbox is not None and bbox[2] > bbox[0] and bbox[3] > bbox[1], (
            f"{fname}: invalid bbox {bbox}"
        )


@t1("T1-E4-05", "E4")
def test_dxf_r4_disclaimer_title_block(ctx: E2EContext) -> None:
    dxfs = get_all_parsed_dxfs(ctx)
    for fname, info in dxfs.items():
        joined = "\n".join(info["texts"])
        assert_r4_text_complete(joined, f"dxf/{fname}", require_all_6_flags=True)


@t1("T1-E4-06", "E4")
def test_dxf_technical_callouts_per_sheet(ctx: E2EContext) -> None:
    dxfs = get_all_parsed_dxfs(ctx)
    checks: dict[str, tuple[str | tuple[str, ...], ...]] = {
        "transradial_assembly.dxf": ("socket", "liner", ("hand", "palm", "finger")),
        "above_elbow_extension.dxf": ("cuff", "elbow", "135"),
        "passive_clutch_tendon.dxf": ("clutch", "tendon", "3.0"),
        "growth_sizing_matrix.dxf": ("small", "medium", "large"),
    }
    for fname, kws in checks.items():
        low = "\n".join(dxfs[fname]["texts"]).lower()
        for kw in kws:
            if isinstance(kw, tuple):
                assert any(alt in low for alt in kw), (
                    f"dxf/{fname}: missing technical callout (any of {kw})"
                )
            else:
                assert kw in low, f"dxf/{fname}: missing technical callout {kw!r}"


# ===========================================================================
# Area E5: Parametric .SCAD, Watertight .STL & .PNG Previews (F6, F7, F8)
# ===========================================================================
@t1("T1-E5-01", "E5")
def test_scad_sources_present_and_parameterized(ctx: E2EContext) -> None:
    scad_dir = ctx.project_root / "cad" / "scad"
    assert scad_dir.is_dir(), f"Missing {scad_dir}"
    for fname in REQUIRED_SCAD_FILES:
        info = verify_scad_file(scad_dir / fname)
        assert info["has_module_or_param"], f"{fname}: no module or parameter definitions"
        assert has_scad_r4_comment(info["raw"]), f"{fname}: missing prototype/R4 header comment"


def has_scad_r4_comment(raw: str) -> bool:
    low = raw.lower()
    return ("prototype" in low or "educational" in low) and ("cpo" in low or "medical_device_cleared" in low)


@t1("T1-E5-02", "E5")
def test_transradial_stl_parts_present(ctx: E2EContext) -> None:
    stats = get_all_stl_stats(ctx)
    for fname in REQUIRED_TRANSRADIAL_STLS:
        assert fname in stats, f"Missing transradial STL: {fname}"
        assert stats[fname]["size_bytes"] > 84


@t1("T1-E5-03", "E5")
def test_above_elbow_and_sizing_stl_present(ctx: E2EContext) -> None:
    stats = get_all_stl_stats(ctx)
    for fname in REQUIRED_ABOVE_ELBOW_AND_SIZING_STLS:
        assert fname in stats, f"Missing above-elbow/sizing STL: {fname}"
        assert stats[fname]["size_bytes"] > 84


@t1("T1-E5-04", "E5")
def test_all_stl_watertight_topology_and_volume(ctx: E2EContext) -> None:
    stats = get_all_stl_stats(ctx)
    for fname, st in stats.items():
        assert st["open_edges"] == 0, f"{fname}: open_edges={st['open_edges']}"
        assert st["non_manifold_edges"] == 0, f"{fname}: non_manifold_edges={st['non_manifold_edges']}"
        assert st["degenerate_tris"] == 0, f"{fname}: degenerate_tris={st['degenerate_tris']}"
        assert st["signed_volume_mm3"] > 0.0, f"{fname}: signed_volume={st['signed_volume_mm3']}"
        assert st["min_component_volume_mm3"] > 0.0, (
            f"{fname}: inverted/non-positive STL shell component min_component_volume={st['min_component_volume_mm3']}"
        )


@t1("T1-E5-05", "E5")
def test_cad_previews_png_valid(ctx: E2EContext) -> None:
    prev_dir = ctx.project_root / "cad" / "previews"
    assert prev_dir.is_dir(), f"Missing {prev_dir}"
    pngs = sorted(prev_dir.glob("*.png"))
    assert len(pngs) >= 2, f"Expected >= 2 preview PNGs in {prev_dir}, found {len(pngs)}"
    for p in pngs:
        info = inspect_png_image(p)
        assert info["width"] >= 200 and info["height"] >= 200, info
        assert info["max_stddev"] > 1.0, f"{p.name}: uniform/blank preview PNG"


@t1("T1-E5-06", "E5")
def test_verify_cad_script_exits_zero(ctx: E2EContext) -> None:
    script = ctx.project_root / "scripts" / "verify_cad.py"
    assert script.is_file(), f"Missing {script}"
    proc = subprocess.run(
        [str(ctx.sys_python), str(script)],
        capture_output=True,
        text=True,
        cwd=str(ctx.project_root),
        timeout=60,
    )
    assert proc.returncode == 0, (
        f"verify_cad.py failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
    )


# ===========================================================================
# Area E6: Zero-CDN Web Showcase (F9, F10)
# ===========================================================================
@t1("T1-E6-01", "E6")
def test_web_files_present(ctx: E2EContext) -> None:
    required = [
        ctx.project_root / "index.html",
        ctx.project_root / "viewer.html",
        ctx.project_root / "assets" / "styles.css",
        ctx.project_root / "assets" / "kinematics_demo.js",
        ctx.project_root / "assets" / "stl_viewer.js",
        ctx.project_root / "assets" / "manifest.json",
    ]
    for f in required:
        assert f.is_file() and f.stat().st_size > 0, f"Missing/empty web file: {f}"
        f.read_text(encoding="utf-8")
    manifest = json.loads((ctx.project_root / "assets" / "manifest.json").read_text(encoding="utf-8"))
    assert isinstance(manifest, (dict, list)) and len(manifest) > 0


@t1("T1-E6-02", "E6")
def test_index_html_renders_headless_clean(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    idx = audit["index"]
    assert idx["status"] == 200, f"index.html status={idx['status']}"
    low = idx["body_initial"].lower()
    assert ("pet a cat" in low) or ("gentle" in low and "touch" in low), (
        "index.html missing gentle-touch / pet-a-cat showcase text"
    )
    lst = idx["listeners"]
    assert not lst["console_errors"], f"index.html console errors: {lst['console_errors']}"
    assert not lst["page_errors"], f"index.html page errors: {lst['page_errors']}"
    assert not lst["failed_responses"], f"index.html failed responses: {lst['failed_responses']}"


@t1("T1-E6-03", "E6")
def test_index_html_interactive_controls(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    idx = audit["index"]
    assert idx["sliders"], "No range/number sliders found on index.html"
    assert idx["text_tension_min"] != idx["text_tension_max"], (
        "Updating tension slider did not change DOM output on index.html"
    )
    forces = extract_force_readouts_N(idx["text_tension_max"])
    assert forces, f"Could not find numeric output force (N) readout in index.html overload text"
    assert all(0.0 <= f <= 3.0 for f in forces), (
        f"Displayed output force exceeded 3.0 N cap under overload: {forces}"
    )
    a_tau_vals = extract_a_tau_readouts(idx["text_tau_low"] + "\n" + idx["text_tau_high"])
    assert a_tau_vals, "No A_tau(p) readout detected on index.html"


@t1("T1-E6-04", "E6")
def test_viewer_html_renders_headless_clean(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    v = audit["viewer"]
    assert v["status"] == 200, f"viewer.html status={v['status']}"
    ci = v["canvas_info"]
    assert ci is not None, "No <canvas> found on viewer.html"
    assert ci["width"] > 100 and ci["height"] > 100, f"Canvas too small: {ci}"
    assert ci["hasContext"], "Canvas has no active 3D/WebGL/2D rendering context"
    lst = v["listeners"]
    assert not lst["console_errors"], f"viewer.html console errors: {lst['console_errors']}"
    assert not lst["page_errors"], f"viewer.html page errors: {lst['page_errors']}"


@t1("T1-E6-05", "E6")
def test_viewer_html_loads_stl_and_switches_parts(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    v = audit["viewer"]
    fetches = v["listeners"]["stl_fetches"]
    assert fetches, "viewer.html made zero .stl fetch requests"
    assert all(f["status"] == 200 for f in fetches), f"Non-200 STL fetch: {fetches}"
    shot = v.get("shot_initial_stats")
    assert shot is not None and shot["max_stddev"] > 1.0, (
        f"viewer.html canvas screenshot blank or uniform: {shot}"
    )
    assert v["selects"] or v.get("radios") or v["switched_parts"], (
        "viewer.html lacks interactive part/size selector controls"
    )
    assert not v["listeners"]["console_errors"] and not v["listeners"]["page_errors"]


@t1("T1-E6-06", "E6")
def test_web_pages_r4_framing_visible(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    assert_r4_text_complete(
        audit["index"]["body_initial"], "index.html rendered innerText", require_all_6_flags=True
    )
    assert_r4_text_complete(
        audit["viewer"]["body_text"], "viewer.html rendered innerText", require_all_6_flags=True
    )


# ===========================================================================
# Area E7: PRINT_GUIDE.txt & Visually Verified .pptx Deck (F11, F12)
# ===========================================================================
@t1("T1-E7-01", "E7")
def test_print_guide_present_and_complete(ctx: E2EContext) -> None:
    pg = ctx.project_root / "PRINT_GUIDE.txt"
    assert pg.is_file(), f"Missing {pg}"
    text = pg.read_text(encoding="utf-8")
    assert len(text) > 1000, f"PRINT_GUIDE.txt too short ({len(text)} chars)"
    low = text.lower()
    for kw in ("pla", "tpu", "liner", "clutch", "small", "medium", "large"):
        assert kw in low, f"PRINT_GUIDE.txt missing {kw!r}"
    assert any(k in low for k in ("bom", "bill of materials", "fastener", "elastic")), (
        "PRINT_GUIDE.txt missing BOM/fasteners/elastic bands section"
    )
    assert "1.5" in text and "3.0" in text, "PRINT_GUIDE.txt missing 1.5-3.0 N calibration spec"


@t1("T1-E7-02", "E7")
def test_print_guide_r4_framing_and_metadata(ctx: E2EContext) -> None:
    text = (ctx.project_root / "PRINT_GUIDE.txt").read_text(encoding="utf-8")
    assert_r4_text_complete(text, "PRINT_GUIDE.txt", require_all_6_flags=True)


@t1("T1-E7-03", "E7")
def test_pptx_file_valid_and_multi_slide(ctx: E2EContext) -> None:
    gen_script = ctx.project_root / "scripts" / "generate_pptx.py"
    assert gen_script.is_file(), f"Missing {gen_script}"
    info = inspect_pptx_and_render(ctx)
    assert info["slide_count"] >= 6, f"Expected >= 6 slides, got {info['slide_count']}"


@t1("T1-E7-04", "E7")
def test_pptx_embedded_images_and_text(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    total_pics = sum(s["picture_count"] for s in info["slides"])
    assert len(info["media_entries"]) >= 1 and total_pics >= 1, (
        "PPTX has no embedded CAD/DXF/simulator picture shapes"
    )
    all_text = "\n".join(s["text"] for s in info["slides"]).lower()
    for kw in ("transradial", "above-elbow", "clutch", "a_tau", "print_guide"):
        # Allow a_tau or kloster, above-elbow or above elbow
        if kw == "above-elbow":
            assert ("above-elbow" in all_text) or ("above elbow" in all_text), "PPTX missing above-elbow"
        elif kw == "a_tau":
            assert ("a_tau" in all_text) or ("kloster" in all_text), "PPTX missing A_tau(p)/Kloster"
        elif kw == "print_guide":
            assert ("print_guide" in all_text) or ("print guide" in all_text) or ("viewer.html" in all_text)
        else:
            assert kw in all_text, f"PPTX deck missing {kw!r}"


@t1("T1-E7-05", "E7")
def test_pptx_every_slide_r4_notice_and_metadata(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    for s in info["slides"]:
        combined = f"{s['text']}\n{s['notes']}"
        assert_r4_text_complete(
            combined,
            f"PPTX slide {s['index']}",
            require_all_6_flags=True,
        )


@t1("T1-E7-06", "E7")
def test_pptx_libreoffice_pdftoppm_renders(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    pngs = info["slide_png_stats"]
    assert len(pngs) == info["slide_count"], (
        f"Rendered PNG count {len(pngs)} != slide count {info['slide_count']}"
    )
    for p in pngs:
        assert p["width"] >= 800 and p["height"] >= 450, f"Low-res slide PNG: {p}"
        assert p["max_stddev"] > 1.0, f"Blank slide PNG: {p}"


# ===========================================================================
# Area E8: R4 Disclaimers, Metadata & Workspace Invariants (R4, F15)
# ===========================================================================
@t1("T1-E8-01", "E8")
def test_zero_markdown_in_project_root(ctx: E2EContext) -> None:
    md_files = [
        p
        for p in iter_project_files(ctx.project_root, exclude_git=True, exclude_pycache=False)
        if p.suffix.lower() == ".md"
    ]
    assert not md_files, f"Markdown files forbidden in project root: {md_files}"


@t1("T1-E8-02", "E8")
def test_all_files_under_50mb(ctx: E2EContext) -> None:
    oversize = [
        (str(p), p.stat().st_size)
        for p in iter_project_files(ctx.project_root, exclude_git=True, exclude_pycache=False)
        if p.stat().st_size >= MAX_GITHUB_FILE_BYTES
    ]
    assert not oversize, f"Files >= 50 MiB found: {oversize}"


@t1("T1-E8-03", "E8")
def test_zero_cowboy_home_path_leaks(ctx: E2EContext) -> None:
    text_exts = {
        ".html", ".css", ".js", ".json", ".txt", ".py", ".scad", ".dxf", ".gitignore", ".svg"
    }
    leaks: list[str] = []
    for p in iter_project_files(ctx.project_root, exclude_git=True, exclude_pycache=True):
        if p.suffix.lower() in text_exts or p.name in (".gitignore", ".nojekyll"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            found = contains_home_leak(txt)
            if found:
                leaks.append(f"{p.relative_to(ctx.project_root)}: {found}")
    for fname, st in get_all_stl_stats(ctx).items():
        if contains_home_leak(st["header_text"]):
            leaks.append(f"cad/stl/{fname} header")
    pptx_info = inspect_pptx_and_render(ctx)
    if pptx_info["xml_leaks"]:
        leaks.extend(pptx_info["xml_leaks"])
    assert not leaks, f"Home path leaks detected: {leaks}"


@t1("T1-E8-04", "E8")
def test_nojekyll_and_gitignore_present(ctx: E2EContext) -> None:
    gi = ctx.project_root / ".gitignore"
    assert gi.is_file(), f"Missing {gi}"
    gi_txt = gi.read_text(encoding="utf-8")
    active_txt = "\n".join(
        ln.split("#", 1)[0].strip() for ln in gi_txt.splitlines() if ln.split("#", 1)[0].strip()
    )
    has_pycache = "__pycache__" in active_txt
    has_pyc_glob = bool(
        re.search(r"(?:^|[\s/])\*\.py(?:\[[^\]]*c[^\]]*\]|c)(?:\s|$)", active_txt)
    )
    assert has_pycache and has_pyc_glob, (
        ".gitignore missing Python cache ignore patterns"
    )
    nj = ctx.project_root / ".nojekyll"
    if ctx.strict_publish:
        assert nj.is_file(), f"Missing {nj} (required under --strict-publish)"
    elif nj.exists():
        assert nj.is_file() and nj.stat().st_size < MAX_GITHUB_FILE_BYTES


@t1("T1-E8-05", "E8")
def test_baseline_home_md_count_unchanged(ctx: E2EContext) -> None:
    home = Path.home()
    home_mds = sorted(home.glob("*.md"))
    bad = [p.name for p in home_mds if "zoe-gentle-arm" in p.name.lower() or "gentle-arm" in p.name.lower()]
    assert not bad, f"Project-related .md file found in home directory: {bad}"
    if ctx.project_root.resolve() == (home / "zoe-gentle-arm").resolve():
        assert len(home_mds) == 14, (
            f"Expected 14 baseline .md files in home directory, found {len(home_mds)}"
        )


@t1("T1-E8-06", "E8")
def test_check_invariants_script_passes(ctx: E2EContext) -> None:
    # Core invariants always enforced
    test_zero_markdown_in_project_root(ctx)
    test_all_files_under_50mb(ctx)
    script = ctx.project_root / "scripts" / "check_invariants.py"
    if ctx.strict_publish:
        assert script.is_file(), f"Missing {script} (required under --strict-publish)"
    if script.is_file():
        proc = subprocess.run(
            [str(ctx.sys_python), str(script)],
            capture_output=True,
            text=True,
            cwd=str(ctx.project_root),
            timeout=60,
        )
        assert proc.returncode == 0, (
            f"check_invariants.py failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
