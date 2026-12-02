"""Tier 2 E2E Tests: Boundary & Corner Cases (48 tests: T2-E1-01 .. T2-E8-06)."""

from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from tests_e2e.common import (
    FORBIDDEN_COAUTHOR_TOKEN,
    FORBIDDEN_GIT_ADD_DOT_RE,
    FORBIDDEN_GIT_ADD_TOKENS,
    FORBIDDEN_MEDIA_TOKEN,
    FORBIDDEN_PORT_STRS,
    FORBIDDEN_PROJECT_TOKENS,
    MAX_GITHUB_FILE_BYTES,
    REQUIRED_PEDIATRIC_FIELDS,
    REQUIRED_SCAD_FILES,
    REQUIRED_SIZE_KEYS,
    E2EContext,
    audit_package_no_third_party_imports,
    contains_home_leak,
    extract_a_tau_readouts,
    extract_force_readouts_N,
    get_all_parsed_dxfs,
    get_all_stl_stats,
    inspect_png_image,
    inspect_pptx_and_render,
    iter_project_files,
    missing_safety_metadata_flags,
    run_isolated_stdlib,
    run_playwright_audit,
    verify_scad_file,
)

TIER2_TESTS: list[tuple[str, str, str, Callable[[E2EContext], None]]] = []


def t2(test_id: str, area: str):
    def _dec(fn: Callable[[E2EContext], None]) -> Callable[[E2EContext], None]:
        TIER2_TESTS.append((test_id, area, fn.__name__, fn))
        return fn
    return _dec


# ===========================================================================
# Area E1: Canonical Specs & Pediatric Sizing Boundaries
# ===========================================================================
@t2("T2-E1-01", "E1")
def test_specs_no_third_party_imports(ctx: E2EContext) -> None:
    ast_violations = audit_package_no_third_party_imports(ctx.project_root / "zoe_gentle_arm")
    assert not ast_violations, f"Third-party import(s) in zoe_gentle_arm: {ast_violations}"
    res = run_isolated_stdlib(
        ctx,
        """
import sys
import zoe_gentle_arm.specs
bad = [m for m in ("numpy", "PIL", "matplotlib", "scipy", "pptx", "ezdxf", "trimesh") if m in sys.modules]
RESULT = {"bad": bad}
""",
    )
    assert not res["bad"], f"Forbidden modules loaded under -I -S: {res['bad']}"


@t2("T2-E1-02", "E1")
def test_specs_metadata_types_strict(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.specs import SAFETY_METADATA
RESULT = {k: [type(v).__name__, v] for k, v in SAFETY_METADATA.items()}
""",
    )
    for bkey in (
        "medical_device_cleared",
        "clinical_action_authorized",
        "cure_claim",
        "sentience_claimed",
        "executed",
    ):
        tname, val = res[bkey]
        assert tname == "bool" and val is False, f"{bkey}: type={tname}, val={val!r}"
    tname, val = res["tokens_used"]
    assert tname == "int" and val == 0, f"tokens_used: type={tname}, val={val!r}"


@t2("T2-E1-03", "E1")
def test_specs_all_dimensions_positive_finite(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        "from zoe_gentle_arm.specs import PEDIATRIC_SIZES\nRESULT = PEDIATRIC_SIZES\n",
    )
    for skey in REQUIRED_SIZE_KEYS:
        entry = res[skey]
        for req_field in REQUIRED_PEDIATRIC_FIELDS:
            assert req_field in entry, f"{skey} missing required field {req_field}"
        for k, v in entry.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                assert math.isfinite(v), f"{skey}.{k}={v} not finite"
                if k in REQUIRED_PEDIATRIC_FIELDS or k.endswith("_mm"):
                    assert v > 0, f"{skey}.{k}={v}"
                elif k.endswith("_min_deg"):
                    assert v >= 0, f"{skey}.{k}={v}"
                else:
                    assert v > 0, f"{skey}.{k}={v}"
            elif isinstance(v, list):
                assert len(v) > 0 and all(
                    isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0
                    for x in v
                ), f"{skey}.{k}={v}"
            elif isinstance(v, dict):
                assert len(v) > 0 and all(
                    isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0
                    for x in v.values()
                ), f"{skey}.{k}={v}"
        assert 2.5 <= entry["liner_allowance_mm"] <= 3.5


@t2("T2-E1-04", "E1")
def test_specs_finger_lengths_count_and_thumb_geometry(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        "from zoe_gentle_arm.specs import PEDIATRIC_SIZES\nRESULT = PEDIATRIC_SIZES\n",
    )
    for skey in REQUIRED_SIZE_KEYS:
        fl = res[skey]["finger_lengths_mm"]
        if isinstance(fl, dict):
            assert len(fl) >= 4, f"{skey} finger count < 4: {fl}"
            vals = list(fl.values())
            assert all(v > 0 for v in vals)
            if "thumb" in fl and "index" in fl:
                assert fl["thumb"] < fl["index"], f"{skey}: thumb >= index"
        elif isinstance(fl, list):
            assert len(fl) >= 4, f"{skey} finger count < 4: {fl}"
            assert all(v > 0 for v in fl)
            assert fl[0] < max(fl), f"{skey}: thumb/first digit not shorter than longest finger"
        else:
            raise AssertionError(f"{skey}: unexpected finger_lengths_mm type {type(fl)}")


@t2("T2-E1-05", "E1")
def test_specs_clutch_band_boundaries(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        "from zoe_gentle_arm.specs import CLUTCH_SPEC\nRESULT = CLUTCH_SPEC\n",
    )
    assert res["min_force_N"] == 1.5
    assert res["max_force_N"] == 3.0
    assert 1.5 <= res["nominal_force_N"] <= 3.0
    assert res["moment_arm_mm"] > 0 and res["tendon_stiffness_N_per_mm"] > 0


@t2("T2-E1-06", "E1")
def test_specs_kloster_bounds(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        "from zoe_gentle_arm.specs import KLOSTER_SAFETY_SPEC\nRESULT = KLOSTER_SAFETY_SPEC\n",
    )
    assert 0.0 < res["default_tau"] < 1.0
    assert 0 < res["max_safe_a_tau"] <= res["grid_rows"] * res["grid_cols"]
    assert res["max_peak_pressure_N"] == 3.0


# ===========================================================================
# Area E2: Passive Clutch & Compliant Tendon Simulator Boundaries
# ===========================================================================
@t2("T2-E2-01", "E2")
def test_simulator_zero_tension(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        "from zoe_gentle_arm.simulator import simulate_gentle_touch\nRESULT = simulate_gentle_touch(0.0, 0.45)\n",
    )
    assert res["fingertip_force_N"] == 0.0, res
    assert res["clutch_slipped"] is False, res
    assert res["tendon_elongation_mm"] == 0.0, res


@t2("T2-E2-02", "E2")
def test_simulator_clutch_lower_upper_band_1_5_to_3_0(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
r_low = simulate_gentle_touch(1.5, 0.45, clutch_limit_N=1.5)
r_high = simulate_gentle_touch(3.0, 0.45, clutch_limit_N=3.0)
RESULT = {"low": r_low, "high": r_high}
""",
    )
    assert 0.0 < res["low"]["fingertip_force_N"] <= 1.5 + 1e-6
    assert 0.0 < res["high"]["fingertip_force_N"] <= 3.0 + 1e-6


@t2("T2-E2-03", "E2")
def test_simulator_extreme_overload_50N_500N(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
r50 = simulate_gentle_touch(50.0, 0.45, clutch_limit_N=2.2, steps=40)
r500 = simulate_gentle_touch(500.0, 0.45, clutch_limit_N=2.2, steps=40)
RESULT = {"r50": r50, "r500": r500}
""",
    )
    for label, out in res.items():
        assert out["clutch_slipped"] is True, f"{label}: clutch did not slip"
        assert 0.0 <= out["fingertip_force_N"] <= 3.0, f"{label}: force > 3.0 N ({out['fingertip_force_N']})"
        for step in out["trajectory"]:
            if isinstance(step, dict):
                for fk in ("fingertip_force_N", "force_N", "force"):
                    if fk in step:
                        assert 0.0 <= step[fk] <= 3.0, f"{label} trajectory {fk}={step[fk]} > 3.0"


@t2("T2-E2-04", "E2")
def test_simulator_negative_tension_safe(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
outs = []
for val in (-1.0, -50.0):
    try:
        r = simulate_gentle_touch(val, 0.45)
        outs.append({"raised": False, "res": r})
    except ValueError as exc:
        outs.append({"raised": True, "err": str(exc)})
RESULT = outs
""",
    )
    for item in res:
        if not item["raised"]:
            r = item["res"]
            assert 0.0 <= r["fingertip_force_N"] <= 3.0, r
            assert r["clutch_slipped"] is False, r


@t2("T2-E2-05", "E2")
def test_simulator_invalid_size_key_or_zero_steps(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
checks = []
for args in [("xxxl", 20), ("medium", 0), ("medium", -5)]:
    sk, st = args
    try:
        simulate_gentle_touch(2.0, 0.45, size_key=sk, steps=st)
        checks.append({"args": args, "raised": None})
    except (ValueError, KeyError) as exc:
        checks.append({"args": args, "raised": type(exc).__name__})
RESULT = checks
""",
    )
    for c in res:
        assert c["raised"] in ("ValueError", "KeyError"), (
            f"Invalid input {c['args']} did not raise ValueError/KeyError: {c}"
        )


@t2("T2-E2-06", "E2")
def test_simulator_extreme_target_compliance(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
soft = simulate_gentle_touch(10.0, 0.05, clutch_limit_N=2.2)
stiff = simulate_gentle_touch(10.0, 100.0, clutch_limit_N=2.2)
RESULT = {"soft": soft, "stiff": stiff}
""",
    )
    for name, out in res.items():
        assert isinstance(out["clutch_slipped"], bool), f"{name}: {out}"
        assert 0.0 <= out["fingertip_force_N"] <= 3.0, f"{name}: {out}"
        assert math.isfinite(out["tendon_elongation_mm"]) and out["tendon_elongation_mm"] >= 0.0, (
            f"{name}: {out}"
        )
    assert res["stiff"]["clutch_slipped"] is True, f"stiff: {res['stiff']}"


# ===========================================================================
# Area E3: Kloster A_tau(p) Tactile-Safety Gating Boundaries
# ===========================================================================
@t2("T2-E3-01", "E3")
def test_kloster_strict_greater_boundary_p_eq_tau(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import kloster_accessible_volume, evaluate_tactile_safety
pf = [0.55] * 64
RESULT = {
    "vol": kloster_accessible_volume(pf, 0.55),
    "eval": evaluate_tactile_safety(pf, tau=0.55, max_a_tau=18),
}
""",
    )
    assert res["vol"] == 0, f"Strict p > tau failed at p == tau: vol={res['vol']}"
    assert res["eval"]["a_tau"] == 0
    assert res["eval"]["gate_open"] is True
    assert res["eval"]["action"] == "ALLOW_GENTLE_TOUCH"


@t2("T2-E3-02", "E3")
def test_kloster_just_above_tau_epsilon(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import kloster_accessible_volume, evaluate_tactile_safety
pf = [0.55 + 1e-9] * 64
RESULT = {
    "vol": kloster_accessible_volume(pf, 0.55),
    "eval": evaluate_tactile_safety(pf, tau=0.55, max_a_tau=18),
}
""",
    )
    assert res["vol"] == 64, res
    assert res["eval"]["a_tau"] == 64
    assert res["eval"]["gate_open"] is False
    assert res["eval"]["action"] == "CLAMP_AND_SLIP"


@t2("T2-E3-03", "E3")
def test_kloster_max_a_tau_exact_vs_plus_one(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety
r18 = evaluate_tactile_safety([0.7] * 18 + [0.1] * 46, tau=0.55, max_a_tau=18)
r19 = evaluate_tactile_safety([0.7] * 19 + [0.1] * 45, tau=0.55, max_a_tau=18)
RESULT = {"r18": r18, "r19": r19}
""",
    )
    assert res["r18"]["a_tau"] == 18 and res["r18"]["gate_open"] is True and res["r18"]["action"] == "ALLOW_GENTLE_TOUCH"
    assert res["r19"]["a_tau"] == 19 and res["r19"]["gate_open"] is False and res["r19"]["action"] == "CLAMP_AND_SLIP"


@t2("T2-E3-04", "E3")
def test_kloster_empty_grid(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import kloster_accessible_volume, evaluate_tactile_safety
try:
    v = kloster_accessible_volume([], 0.55)
    vol_out = {"raised": False, "val": v}
except ValueError as exc:
    vol_out = {"raised": True, "err": str(exc)}
try:
    ev = evaluate_tactile_safety([], tau=0.55, max_a_tau=18)
    ev_out = {"raised": False, "res": ev}
except ValueError as exc:
    ev_out = {"raised": True, "err": str(exc)}
RESULT = {"vol": vol_out, "ev": ev_out}
""",
    )
    if not res["vol"]["raised"]:
        assert res["vol"]["val"] == 0, res["vol"]
    if not res["ev"]["raised"]:
        assert res["ev"]["res"]["a_tau"] == 0 and res["ev"]["res"]["grid_size"] == 0


@t2("T2-E3-05", "E3")
def test_kloster_all_zero_and_all_saturated_grids(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety
RESULT = {
    "zero": evaluate_tactile_safety([0.0] * 64, tau=0.55, max_a_tau=18),
    "sat": evaluate_tactile_safety([1.0] * 64, tau=0.55, max_a_tau=18),
    "spike": evaluate_tactile_safety([3.5] + [0.1] * 63, tau=0.55, max_a_tau=18),
}
""",
    )
    assert res["zero"]["a_tau"] == 0 and res["zero"]["action"] == "ALLOW_GENTLE_TOUCH"
    assert res["sat"]["a_tau"] == 64 and res["sat"]["action"] == "CLAMP_AND_SLIP"
    assert res["spike"]["action"] == "CLAMP_AND_SLIP", (
        f"Single >3.0 N pressure spike must trigger CLAMP_AND_SLIP: {res['spike']}"
    )


@t2("T2-E3-06", "E3")
def test_kloster_negative_and_tau_bounds(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
import math
from zoe_gentle_arm.tactile_safety import kloster_accessible_volume, evaluate_tactile_safety
v0 = kloster_accessible_volume([0.0] * 64, 0.0)
v1 = kloster_accessible_volume([1.0] * 64, 1.0)
nan_safe = False
try:
    ev = evaluate_tactile_safety([float("nan")] * 64, tau=0.55, max_a_tau=18)
    nan_safe = (ev["action"] == "CLAMP_AND_SLIP")
except ValueError:
    nan_safe = True
neg_safe = False
try:
    ev2 = evaluate_tactile_safety([-1.0] * 64, tau=0.55, max_a_tau=18)
    neg_safe = (ev2["a_tau"] == 0)
except ValueError:
    neg_safe = True
RESULT = {"v0": v0, "v1": v1, "nan_safe": nan_safe, "neg_safe": neg_safe}
""",
    )
    assert res["v0"] == 0 and res["v1"] == 0
    assert res["nan_safe"] and res["neg_safe"], res


# ===========================================================================
# Area E4: AutoCAD .DXF Engineering Drawings Boundaries
# ===========================================================================
@t2("T2-E4-01", "E4")
def test_dxf_generator_pure_stdlib_audit(ctx: E2EContext) -> None:
    ast_violations = audit_package_no_third_party_imports(ctx.project_root / "zoe_gentle_arm")
    assert not ast_violations, ast_violations
    res = run_isolated_stdlib(
        ctx,
        """
import sys
import zoe_gentle_arm.dxf_generator
bad = [m for m in ("numpy", "PIL", "ezdxf", "matplotlib") if m in sys.modules]
RESULT = {"bad": bad}
""",
    )
    assert not res["bad"], res


@t2("T2-E4-02", "E4")
def test_dxf_creates_nested_missing_output_dir(ctx: E2EContext) -> None:
    with tempfile.TemporaryDirectory(prefix="zoe_e2e_dxf_nested_") as tmp_dir:
        target = str(Path(tmp_dir) / "nested" / "sub" / "dxf_out")
        res = run_isolated_stdlib(
            ctx,
            f"""
import os
from zoe_gentle_arm.dxf_generator import generate_all_dxf
paths = generate_all_dxf({json.dumps(target)})
RESULT = {{"count": len(paths), "all_exist": all(os.path.isfile(p) for p in paths)}}
""",
        )
        assert res["count"] == 4 and res["all_exist"] is True


@t2("T2-E4-03", "E4")
def test_dxf_group_code_pair_integrity(ctx: E2EContext) -> None:
    dxfs = get_all_parsed_dxfs(ctx)
    for fname, info in dxfs.items():
        assert info["pair_count"] >= 20
        assert not info["numeric_errors"], f"{fname} numeric errors: {info['numeric_errors']}"


@t2("T2-E4-04", "E4")
def test_dxf_no_orphaned_polyline_sequences(ctx: E2EContext) -> None:
    dxfs = get_all_parsed_dxfs(ctx)
    for fname, info in dxfs.items():
        assert not info["polyline_errors"], f"{fname} POLYLINE errors: {info['polyline_errors']}"


@t2("T2-E4-05", "E4")
def test_dxf_layer_cross_reference_integrity(ctx: E2EContext) -> None:
    dxfs = get_all_parsed_dxfs(ctx)
    for fname, info in dxfs.items():
        declared = set(info["layers"]) | {"0"}
        used = {e["layer"] for e in info["entities"]}
        undeclared = used - declared
        assert not undeclared, f"{fname}: entities reference undeclared layer(s): {undeclared}"


@t2("T2-E4-06", "E4")
def test_dxf_zero_home_cowboy_leaks(ctx: E2EContext) -> None:
    dxfs = get_all_parsed_dxfs(ctx)
    for fname, info in dxfs.items():
        leaks = contains_home_leak(info["raw_text"])
        assert not leaks, f"dxf/{fname}: home path leak {leaks}"


# ===========================================================================
# Area E5: Parametric .SCAD, Watertight .STL & .PNG Previews Boundaries
# ===========================================================================
@t2("T2-E5-01", "E5")
def test_scad_brace_paren_bracket_balance(ctx: E2EContext) -> None:
    scad_dir = ctx.project_root / "cad" / "scad"
    fn_found: list[int] = []
    for fname in REQUIRED_SCAD_FILES:
        info = verify_scad_file(scad_dir / fname)
        fn_found.extend(info["fn_vals"])
    assert fn_found and all(fn >= 24 for fn in fn_found), f"Invalid $fn values: {fn_found}"


@t2("T2-E5-02", "E5")
def test_scad_parameter_bounds_and_no_leaks(ctx: E2EContext) -> None:
    scad_dir = ctx.project_root / "cad" / "scad"
    params_info = verify_scad_file(scad_dir / "params.scad")
    scalars = {k.lower(): v for k, v in params_info["scalars"].items()}
    liner_vals = [v for k, v in scalars.items() if "liner" in k and "allow" in k]
    if not liner_vals:
        liner_vals = [v for k, v in scalars.items() if "liner" in k]
    if not liner_vals:
        fn_exprs = re.findall(
            r"function\s+[A-Za-z0-9_]*liner[A-Za-z0-9_]*\s*\([^)]*\)\s*=\s*([^;]+);",
            params_info["clean"],
            re.IGNORECASE,
        )
        liner_vals = [float(x) for expr in fn_exprs for x in re.findall(r"\b\d+(?:\.\d+)?\b", expr)]
    assert liner_vals and any(2.5 <= v <= 3.5 for v in liner_vals), (
        f"params.scad missing liner allowance in [2.5, 3.5]: {scalars}"
    )
    clutch_vals = [
        v
        for k, v in scalars.items()
        if "clutch" in k
        and (any(w in k for w in ("force", "limit", "preload")) or k.endswith("_n"))
        and not k.endswith("_mm")
    ]
    assert clutch_vals and all(1.5 <= v <= 3.0 for v in clutch_vals), (
        f"params.scad clutch force values outside [1.5, 3.0]: {scalars}"
    )


@t2("T2-E5-03", "E5")
def test_stl_exact_binary_format_and_80b_header(ctx: E2EContext) -> None:
    stats = get_all_stl_stats(ctx)
    for fname, st in stats.items():
        assert st["tri_count"] >= 12
        assert st["size_bytes"] == 84 + 50 * st["tri_count"]
        assert st["size_bytes"] < MAX_GITHUB_FILE_BYTES
        low_hdr = st["header_text"].lower()
        assert any(k in low_hdr for k in ("prototype", "educational", "research", "zoe-gentle-arm", "non-clinical")), (
            f"{fname}: STL 80B header missing prototype marker: {st['header_text']!r}"
        )


@t2("T2-E5-04", "E5")
def test_stl_finite_coords_and_nonzero_bbox(ctx: E2EContext) -> None:
    stats = get_all_stl_stats(ctx)
    for fname, st in stats.items():
        dx, dy, dz = st["extents_mm"]
        assert 1.0 < dx < 2000.0 and 1.0 < dy < 2000.0 and 1.0 < dz < 2000.0, (
            f"{fname}: abnormal bbox extents {st['extents_mm']}"
        )


@t2("T2-E5-05", "E5")
def test_stl_strict_half_edge_manifold_and_euler(ctx: E2EContext) -> None:
    stats = get_all_stl_stats(ctx)
    for fname, st in stats.items():
        assert st["open_edges"] == 0, f"{fname}: open_edges={st['open_edges']}"
        assert st["non_manifold_edges"] == 0, f"{fname}: non_manifold_edges={st['non_manifold_edges']}"
        assert st["orientation_errors"] == 0, f"{fname}: orientation_errors={st['orientation_errors']}"
        assert st["degenerate_tris"] == 0, f"{fname}: degenerate_tris={st['degenerate_tris']}"
        assert st["signed_volume_mm3"] > 0.0
        assert st["min_component_volume_mm3"] > 0.0, (
            f"{fname}: inverted/non-positive shell min_component_volume={st['min_component_volume_mm3']}"
        )


@t2("T2-E5-06", "E5")
def test_png_previews_no_blank_or_corrupt(ctx: E2EContext) -> None:
    prev_dir = ctx.project_root / "cad" / "previews"
    pngs = sorted(prev_dir.glob("*.png"))
    assert pngs, f"No PNG previews in {prev_dir}"
    for p in pngs:
        info = inspect_png_image(p)
        assert info["size_bytes"] < MAX_GITHUB_FILE_BYTES
        assert info["max_stddev"] > 5.0, f"{p.name}: blank/low-contrast PNG ({info})"


# ===========================================================================
# Area E6: Zero-CDN Web Showcase Boundaries
# ===========================================================================
@t2("T2-E6-01", "E6")
def test_zero_external_cdn_urls_static(ctx: E2EContext) -> None:
    web_files = [
        ctx.project_root / "index.html",
        ctx.project_root / "viewer.html",
        *sorted((ctx.project_root / "assets").glob("*")),
    ]
    cdn_re = re.compile(
        r"""(?:https?://|(?:(?:src|href|poster|action)\s*=\s*["']?|url\(\s*["']?|["'`])//[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}(?:[/:?#"'`\s)]|$))""",
        re.IGNORECASE,
    )
    hits: list[str] = []
    for wf in web_files:
        if wf.is_file() and wf.suffix.lower() in (".html", ".css", ".js", ".json"):
            txt = wf.read_text(encoding="utf-8", errors="replace")
            if cdn_re.search(txt):
                hits.append(wf.name)
    assert not hits, f"External HTTP/HTTPS/CDN URL(s) detected in web files: {hits}"


@t2("T2-E6-02", "E6")
def test_zero_external_network_requests_runtime(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    ext_idx = audit["index"]["listeners"]["external_requests"]
    ext_v = audit["viewer"]["listeners"]["external_requests"]
    assert not ext_idx, f"index.html made external requests: {ext_idx}"
    assert not ext_v, f"viewer.html made external requests: {ext_v}"


@t2("T2-E6-03", "E6")
def test_zero_autoplay_media_or_audio(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    for page_name in ("index", "viewer"):
        p = audit[page_name]
        assert p["autoplay_dom_count"] == 0, f"{page_name} has autoplay media elements"
        assert p["autoplay_runtime"] is False, f"{page_name} triggered AudioContext/media play on load"


@t2("T2-E6-04", "E6")
def test_zero_home_cowboy_leaks_web(ctx: E2EContext) -> None:
    web_files = [
        ctx.project_root / "index.html",
        ctx.project_root / "viewer.html",
        *sorted((ctx.project_root / "assets").glob("*")),
    ]
    for wf in web_files:
        if wf.is_file():
            leaks = contains_home_leak(wf.read_text(encoding="utf-8", errors="replace"))
            assert not leaks, f"{wf.name}: home path leak {leaks}"


@t2("T2-E6-05", "E6")
def test_index_extreme_slider_boundaries(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    idx = audit["index"]
    for label, txt in (("min", idx["text_tension_min"]), ("max", idx["text_tension_max"])):
        forces = extract_force_readouts_N(txt)
        assert forces, f"Missing force readout at {label} slider boundary"
        assert all(0.0 <= f <= 3.0 for f in forces), f"Force out of [0, 3.0] N at {label}: {forces}"
    for label, txt in (("tau_low", idx["text_tau_low"]), ("tau_high", idx["text_tau_high"])):
        vals = extract_a_tau_readouts(txt)
        if vals:
            assert all(0 <= v <= 64 for v in vals), f"A_tau out of [0, 64] at {label}: {vals}"
    assert not idx["listeners"]["page_errors"]


@t2("T2-E6-06", "E6")
def test_viewer_responsive_mobile_and_rapid_switches(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    v = audit["viewer"]
    cm = v["canvas_mobile"]
    assert cm is not None and cm["width"] > 0 and cm["height"] > 0, (
        f"Mobile viewport canvas invisible: {cm}"
    )
    assert not v["listeners"]["console_errors"]
    assert not v["listeners"]["page_errors"]


# ===========================================================================
# Area E7: PRINT_GUIDE.txt & Visually Verified .pptx Deck Boundaries
# ===========================================================================
@t2("T2-E7-01", "E7")
def test_print_guide_numeric_specs_exact(ctx: E2EContext) -> None:
    txt = (ctx.project_root / "PRINT_GUIDE.txt").read_text(encoding="utf-8")
    assert "1.5" in txt and "3.0" in txt
    assert any(x in txt for x in ("2.5", "3.5", "3.0 mm", "3.0mm"))
    low = txt.lower()
    for s in REQUIRED_SIZE_KEYS:
        assert s in low, f"PRINT_GUIDE.txt missing {s}"
    assert not contains_home_leak(txt), "Home path leak in PRINT_GUIDE.txt"


@t2("T2-E7-02", "E7")
def test_pptx_file_size_and_no_cowboy_leaks(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    assert info["size_bytes"] < MAX_GITHUB_FILE_BYTES
    assert not info["xml_leaks"], f"Home path leaks in PPTX XML: {info['xml_leaks']}"


@t2("T2-E7-03", "E7")
def test_pptx_every_slide_png_non_blank(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    for st in info["slide_png_stats"]:
        lo, hi = zip(*st["extrema"])
        assert lo != hi and st["max_stddev"] > 5.0, f"Blank slide PNG: {st}"


@t2("T2-E7-04", "E7")
def test_pptx_slide_count_matches_pdf_pages(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    assert len(info["slide_png_stats"]) == info["slide_count"]


@t2("T2-E7-05", "E7")
def test_pptx_no_offscreen_overflow_text_empty(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    for s in info["slides"]:
        assert not s["placeholder_trash"], f"Slide {s['index']} has unfilled placeholder: {s['placeholder_trash']}"
        assert len(s["text"].strip()) >= 20, f"Slide {s['index']} text nearly empty"


@t2("T2-E7-06", "E7")
def test_pptx_core_metadata_and_synthetic_bsi_framing(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    combined = "\n".join(s["text"] for s in info["slides"])
    assert re.search(r"sentience_claimed\s*[:=]\s*false\b", combined, re.IGNORECASE), (
        "PPTX missing sentience_claimed=False"
    )
    low = combined.lower()
    assert "medical_device_cleared=false" in low or "medical_device_cleared: false" in low


# ===========================================================================
# Area E8: R4 Disclaimers, Metadata & Workspace Invariants Boundaries
# ===========================================================================
@t2("T2-E8-01", "E8")
def test_no_forbidden_git_commands_in_scripts(ctx: E2EContext) -> None:
    scripts_dir = ctx.project_root / "scripts"
    if not scripts_dir.is_dir():
        return
    hits: list[str] = []
    for p in sorted(scripts_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".py", ".sh", ".bash", ".txt"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            for tok in FORBIDDEN_GIT_ADD_TOKENS:
                if tok in txt:
                    hits.append(f"{p.name}: {tok}")
            if FORBIDDEN_COAUTHOR_TOKEN in txt:
                hits.append(f"{p.name}: forbidden trailer token")
            if FORBIDDEN_GIT_ADD_DOT_RE.search(txt):
                hits.append(f"{p.name}: forbidden git add dot")
    assert not hits, f"Forbidden git command pattern(s): {hits}"


@t2("T2-E8-02", "E8")
def test_no_forbidden_paths_or_ports_referenced(ctx: E2EContext) -> None:
    text_exts = {".html", ".css", ".js", ".json", ".txt", ".py", ".scad", ".dxf"}
    hits: list[str] = []
    for p in iter_project_files(ctx.project_root, exclude_git=True, exclude_pycache=True):
        if p.suffix.lower() not in text_exts:
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        if FORBIDDEN_MEDIA_TOKEN in txt:
            hits.append(f"{p.name}: forbidden media path")
        for proj in FORBIDDEN_PROJECT_TOKENS:
            if proj in txt:
                hits.append(f"{p.name}: forbidden project ref {proj}")
        for port_s in FORBIDDEN_PORT_STRS:
            if re.search(rf"\b{re.escape(port_s)}\b", txt):
                hits.append(f"{p.name}: forbidden port ref {port_s}")
    assert not hits, f"Forbidden path/port reference(s): {hits}"


@t2("T2-E8-03", "E8")
def test_hidden_dirs_also_zero_markdown(ctx: E2EContext) -> None:
    mds = [
        str(p.relative_to(ctx.project_root))
        for p in iter_project_files(ctx.project_root, exclude_git=True, exclude_pycache=False)
        if p.name.lower().endswith(".md")
    ]
    assert not mds, f"Markdown file(s) found in project tree: {mds}"


@t2("T2-E8-04", "E8")
def test_all_six_safety_flags_in_every_user_artifact(ctx: E2EContext) -> None:
    artifacts: list[tuple[str, str]] = [
        ("index.html", (ctx.project_root / "index.html").read_text(encoding="utf-8")),
        ("viewer.html", (ctx.project_root / "viewer.html").read_text(encoding="utf-8")),
        ("assets/manifest.json", (ctx.project_root / "assets" / "manifest.json").read_text(encoding="utf-8")),
        ("PRINT_GUIDE.txt", (ctx.project_root / "PRINT_GUIDE.txt").read_text(encoding="utf-8")),
    ]
    for fname, info in get_all_parsed_dxfs(ctx).items():
        artifacts.append((f"dxf/{fname}", "\n".join(info["texts"])))
    pptx_info = inspect_pptx_and_render(ctx)
    artifacts.append(
        ("docs/Zoe_Gentle_Arm_Showcase.pptx", "\n".join(s["text"] for s in pptx_info["slides"]))
    )

    for label, txt in artifacts:
        missing = missing_safety_metadata_flags(txt)
        assert not missing, f"{label} missing safety metadata flag(s): {missing}"


@t2("T2-E8-05", "E8")
def test_git_history_hygiene_when_repo_initialized(ctx: E2EContext) -> None:
    git_dir = ctx.project_root / ".git"
    if ctx.strict_publish:
        assert git_dir.is_dir(), f"Missing .git repository (required under --strict-publish)"
    if not git_dir.is_dir():
        return
    proc = subprocess.run(
        ["git", "-C", str(ctx.project_root), "log", "--format=%H%x1f%B%x1e"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if proc.returncode != 0:
        if ctx.strict_publish:
            raise AssertionError(f"git log failed under --strict-publish: {proc.stderr}")
        return
    records = [r for r in proc.stdout.split("\x1e") if r.strip()]
    if ctx.strict_publish:
        assert records, "Git repository has zero commits under --strict-publish"
    for rec in records:
        sha, msg = rec.split("\x1f", 1)
        lines = [ln for ln in msg.strip().splitlines() if ln.strip()]
        assert len(lines) == 1, f"Commit {sha[:8]} is not single-line: {lines}"
        assert FORBIDDEN_COAUTHOR_TOKEN not in msg, f"Commit {sha[:8]} has forbidden trailer"


@t2("T2-E8-06", "E8")
def test_zero_pyc_or_temp_artifacts_tracked(ctx: E2EContext) -> None:
    for subdir in ("assets", "cad", "dxf", "docs"):
        target = ctx.project_root / subdir
        if not target.is_dir():
            continue
        bad = [
            str(p.relative_to(ctx.project_root))
            for p in target.rglob("*")
            if p.name.endswith((".pyc", ".tmp")) or p.name == "__pycache__"
        ]
        assert not bad, f"Temp/pyc artifacts in public dir {subdir}: {bad}"
    if (ctx.project_root / ".git").is_dir():
        proc = subprocess.run(
            ["git", "-C", str(ctx.project_root), "ls-files"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode == 0:
            tracked_bad = [
                f
                for f in proc.stdout.splitlines()
                if "__pycache__" in f or f.endswith((".pyc", ".tmp"))
            ]
            assert not tracked_bad, f"Cache/temp files tracked in git: {tracked_bad}"
