"""Tier 3 E2E Tests: Cross-Feature Integration Contracts (10 tests: T3-01 .. T3-10)."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from tests_e2e.common import (
    EXPECTED_SAFETY_METADATA,
    REQUIRED_DXF_FILES,
    REQUIRED_SCAD_FILES,
    REQUIRED_SIZE_KEYS,
    E2EContext,
    assert_r4_text_complete,
    contains_home_leak,
    extract_a_tau_readouts,
    extract_force_readouts_N,
    get_all_parsed_dxfs,
    get_all_stl_stats,
    inspect_png_image,
    inspect_pptx_and_render,
    parse_dxf_file,
    run_isolated_stdlib,
    run_playwright_audit,
    verify_scad_file,
)

TIER3_TESTS: list[tuple[str, str, str, Callable[[E2EContext], None]]] = []


def t3(test_id: str, area: str = "X"):
    def _dec(fn: Callable[[E2EContext], None]) -> Callable[[E2EContext], None]:
        TIER3_TESTS.append((test_id, area, fn.__name__, fn))
        return fn
    return _dec


@t3("T3-01", "E1+E4+E5")
def test_specs_scad_dxf_dimensional_alignment(ctx: E2EContext) -> None:
    specs_data = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.specs import PEDIATRIC_SIZES, CLUTCH_SPEC
RESULT = {"sizes": PEDIATRIC_SIZES, "clutch": CLUTCH_SPEC}
""",
    )
    scad_params = verify_scad_file(ctx.project_root / "cad" / "scad" / "params.scad")
    scad_raw = scad_params["raw"]
    dxfs = get_all_parsed_dxfs(ctx)
    sizing_dxf_txt = "\n".join(dxfs["growth_sizing_matrix.dxf"]["texts"])
    clutch_dxf_txt = "\n".join(dxfs["passive_clutch_tendon.dxf"]["texts"])

    # Check S/M/L forearm lengths appear in params.scad and growth_sizing_matrix.dxf
    scad_nums = [float(x) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", scad_params["clean"])]
    liner_matched = False
    for skey in REQUIRED_SIZE_KEYS:
        flen = float(specs_data["sizes"][skey]["forearm_length_mm"])
        assert any(abs(v - flen) <= 0.1 for v in scad_nums), (
            f"params.scad missing {skey} forearm_length_mm={flen}"
        )
        assert (f"{flen:g}" in sizing_dxf_txt) or (f"{flen:.1f}" in sizing_dxf_txt), (
            f"growth_sizing_matrix.dxf missing {skey} forearm_length_mm={flen}"
        )
        liner = float(specs_data["sizes"][skey]["liner_allowance_mm"])
        assert 2.5 <= liner <= 3.5, f"specs {skey} liner_allowance_mm={liner} out of [2.5, 3.5]"
        if any(abs(v - liner) <= 0.1 for v in scad_nums):
            liner_matched = True
    assert liner_matched, "params.scad missing liner_allowance_mm matching specs.py"

    c_min = float(specs_data["clutch"]["min_force_N"])
    c_max = float(specs_data["clutch"]["max_force_N"])
    assert any(abs(v - c_min) <= 0.05 for v in scad_nums) and any(
        abs(v - c_max) <= 0.05 for v in scad_nums
    ), "params.scad missing CLUTCH_SPEC force limits"
    assert str(c_min) in clutch_dxf_txt and str(c_max) in clutch_dxf_txt, (
        "passive_clutch_tendon.dxf missing CLUTCH_SPEC min/max forces"
    )
    assert scad_raw.strip()


@t3("T3-02", "E1+E5")
def test_specs_stl_bounding_box_scaling(ctx: E2EContext) -> None:
    stats = get_all_stl_stats(ctx)
    s_ext = max(stats["transradial_assembly_S.stl"]["extents_mm"])
    m_ext = max(stats["transradial_assembly_M.stl"]["extents_mm"])
    l_ext = max(stats["transradial_assembly_L.stl"]["extents_mm"])
    full_ext = max(stats["full_arm_assembly_M.stl"]["extents_mm"])

    assert s_ext < m_ext < l_ext, (
        f"STL S/M/L bounding box scaling not strictly monotonic: S={s_ext:.2f}, M={m_ext:.2f}, L={l_ext:.2f}"
    )
    assert full_ext > m_ext, (
        f"full_arm_assembly_M.stl ({full_ext:.2f} mm) not larger than transradial_assembly_M.stl ({m_ext:.2f} mm)"
    )


@t3("T3-03", "E2+E3")
def test_simulator_output_drives_a_tau_safety_gate(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety

gentle_sim = simulate_gentle_touch(1.8, 0.45, size_key="medium", clutch_limit_N=2.2)
# Distributed soft touch across 12 cells: total force ~1.8 N, per-cell normalized <= 0.7
gentle_field = [0.65] * 12 + [0.15] * 52
gentle_gate = evaluate_tactile_safety(gentle_field, tau=0.55, max_a_tau=18)

overload_sim = simulate_gentle_touch(25.0, 0.45, size_key="medium", clutch_limit_N=2.2)
# Concentrated high-pressure contact exceeding A_tau threshold
overload_field = [0.95] * 24 + [0.1] * 40
overload_gate = evaluate_tactile_safety(overload_field, tau=0.55, max_a_tau=18)

RESULT = {
    "gentle_sim": gentle_sim,
    "gentle_gate": gentle_gate,
    "overload_sim": overload_sim,
    "overload_gate": overload_gate,
}
""",
    )
    assert res["gentle_sim"]["fingertip_force_N"] <= 2.2
    assert res["gentle_gate"]["gate_open"] is True
    assert res["gentle_gate"]["action"] == "ALLOW_GENTLE_TOUCH"
    assert res["overload_sim"]["clutch_slipped"] is True
    assert res["overload_sim"]["fingertip_force_N"] <= 3.0
    assert res["overload_gate"]["gate_open"] is False
    assert res["overload_gate"]["action"] == "CLAMP_AND_SLIP"


@t3("T3-04", "E4+E5")
def test_dxf_regeneration_matches_previews_and_verifier(ctx: E2EContext) -> None:
    committed_dxfs = get_all_parsed_dxfs(ctx)
    with tempfile.TemporaryDirectory(prefix="zoe_e2e_dxf_regen_") as tmp_dir:
        run_isolated_stdlib(
            ctx,
            f"""
from zoe_gentle_arm.dxf_generator import generate_all_dxf
generate_all_dxf({json.dumps(tmp_dir)})
RESULT = True
""",
        )
        for fname in REQUIRED_DXF_FILES:
            regen = parse_dxf_file(Path(tmp_dir) / fname)
            comm = committed_dxfs[fname]
            assert regen["acadver"] == comm["acadver"] == "AC1009"
            assert set(regen["layers"]) == set(comm["layers"]), (
                f"{fname} layer mismatch: regen={regen['layers']} vs committed={comm['layers']}"
            )
            assert abs(len(regen["entities"]) - len(comm["entities"])) <= 5

    prev_dir = ctx.project_root / "cad" / "previews"
    pngs = sorted(prev_dir.glob("*.png"))
    assert pngs, "No PNG previews found"
    for p in pngs:
        assert inspect_png_image(p)["max_stddev"] > 1.0

    proc = subprocess.run(
        [str(ctx.sys_python), str(ctx.project_root / "scripts" / "verify_cad.py")],
        capture_output=True,
        text=True,
        cwd=str(ctx.project_root),
        timeout=60,
    )
    assert proc.returncode == 0, f"verify_cad.py failed: {proc.stdout}\n{proc.stderr}"


@t3("T3-05", "E5+E6")
def test_viewer_loads_real_stl_parts_and_presets_playwright(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    v = audit["viewer"]
    assert v["status"] == 200
    fetches = v["listeners"]["stl_fetches"]
    assert fetches and all(f["status"] == 200 for f in fetches), fetches
    init_stats = v.get("shot_initial_stats")
    after_stats = v.get("shot_after_stats")
    assert init_stats is not None and init_stats["max_stddev"] > 1.0, init_stats
    assert after_stats is not None and after_stats["max_stddev"] > 1.0, after_stats
    assert not v["listeners"]["console_errors"]
    assert not v["listeners"]["page_errors"]
    assert not v["listeners"]["external_requests"]


@t3("T3-06", "E1+E2+E3+E6")
def test_index_kinematics_and_a_tau_matches_contracts_playwright(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    idx = audit["index"]
    assert idx["status"] == 200
    assert idx["text_tension_min"] != idx["text_tension_max"]
    overload_forces = extract_force_readouts_N(idx["text_tension_max"])
    assert overload_forces and all(0.0 <= f <= 3.0 for f in overload_forces), overload_forces
    a_tau_vals = extract_a_tau_readouts(idx["text_tau_low"] + "\n" + idx["text_tau_high"])
    assert a_tau_vals, "No A_tau(p) readout found during index.html interaction"
    assert not idx["listeners"]["console_errors"], f"index.html console errors: {idx['listeners']['console_errors']}"
    assert not idx["listeners"]["page_errors"], f"index.html page errors: {idx['listeners']['page_errors']}"


@t3("T3-07", "E5+E7")
def test_pptx_end_to_end_libreoffice_pdf_pdftoppm_visual_integrity(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    assert info["slide_count"] >= 6
    assert len(info["slide_png_stats"]) == info["slide_count"]
    assert len(info["media_entries"]) >= 1
    for st in info["slide_png_stats"]:
        assert st["max_stddev"] > 5.0, f"Blank slide PNG: {st}"
    if info["adjacent_diffs"]:
        assert all(d > 0.5 for d in info["adjacent_diffs"]), (
            f"Duplicate/identical adjacent slides detected: {info['adjacent_diffs']}"
        )


@t3("T3-08", "E8+ALL")
def test_r4_metadata_and_cpo_notice_cross_artifact_consistency(ctx: E2EContext) -> None:
    rt = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.specs import SAFETY_METADATA, DISCLAIMER_TEXT
from zoe_gentle_arm.simulator import simulate_gentle_touch
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety
RESULT = {
    "specs_meta": SAFETY_METADATA,
    "sim_meta": simulate_gentle_touch(1.8, 0.45)["safety_metadata"],
    "ts_meta": evaluate_tactile_safety([0.2] * 64)["safety_metadata"],
    "disclaimer": str(DISCLAIMER_TEXT),
}
""",
    )
    assert rt["specs_meta"] == EXPECTED_SAFETY_METADATA
    assert rt["sim_meta"] == EXPECTED_SAFETY_METADATA
    assert rt["ts_meta"] == EXPECTED_SAFETY_METADATA
    assert_r4_text_complete(rt["disclaimer"], "specs.DISCLAIMER_TEXT", require_all_6_flags=False)

    for fname in REQUIRED_DXF_FILES:
        info = get_all_parsed_dxfs(ctx)[fname]
        assert_r4_text_complete("\n".join(info["texts"]), f"dxf/{fname}", require_all_6_flags=True)

    for fname in REQUIRED_SCAD_FILES:
        raw = (ctx.project_root / "cad" / "scad" / fname).read_text(encoding="utf-8")
        assert not contains_home_leak(raw), f"cad/scad/{fname} home leak"

    for fname, st in get_all_stl_stats(ctx).items():
        assert not contains_home_leak(st["header_text"]), f"cad/stl/{fname} header leak"

    for label, path in (
        ("PRINT_GUIDE.txt", ctx.project_root / "PRINT_GUIDE.txt"),
        ("index.html", ctx.project_root / "index.html"),
        ("viewer.html", ctx.project_root / "viewer.html"),
        ("assets/manifest.json", ctx.project_root / "assets" / "manifest.json"),
    ):
        txt = path.read_text(encoding="utf-8")
        assert not contains_home_leak(txt), f"{label} home leak"
        assert_r4_text_complete(txt, label, require_all_6_flags=True)

    pptx_info = inspect_pptx_and_render(ctx)
    assert not pptx_info["xml_leaks"]
    for s in pptx_info["slides"]:
        assert_r4_text_complete(s["text"], f"PPTX slide {s['index']}", require_all_6_flags=True)


@t3("T3-09", "E5")
def test_cad_generator_and_verifier_agreement(ctx: E2EContext) -> None:
    gen = ctx.project_root / "scripts" / "generate_cad_stl.py"
    ver = ctx.project_root / "scripts" / "verify_cad.py"
    assert gen.is_file() and ver.is_file()
    proc = subprocess.run(
        [str(ctx.sys_python), str(ver)],
        capture_output=True,
        text=True,
        cwd=str(ctx.project_root),
        timeout=60,
    )
    assert proc.returncode == 0, f"verify_cad.py failed: {proc.stdout}\n{proc.stderr}"
    stats = get_all_stl_stats(ctx)
    assert len(stats) >= 12
    for fname, st in stats.items():
        assert st["open_edges"] == 0
        assert st["non_manifold_edges"] == 0
        assert st["orientation_errors"] == 0
        assert st["degenerate_tris"] == 0
        assert st["signed_volume_mm3"] > 0.0
        assert st["min_component_volume_mm3"] > 0.0


@t3("T3-10", "E1..E4+Tests")
def test_unit_suite_passes_under_isolated_python(ctx: E2EContext) -> None:
    tests_dir = ctx.project_root / "tests"
    assert tests_dir.is_dir(), f"Missing {tests_dir}"
    stdlib_unit_files = ["test_simulator.py", "test_dxf.py"]
    for tf in stdlib_unit_files:
        fpath = tests_dir / tf
        assert fpath.is_file(), f"Missing unit test file {fpath}"
        proc = subprocess.run(
            [
                str(ctx.sys_python),
                "-I",
                "-S",
                "-c",
                f"import sys, unittest; sys.path.insert(0, {json.dumps(str(ctx.project_root))}); "
                f"suite = unittest.defaultTestLoader.discover({json.dumps(str(tests_dir))}, pattern={json.dumps(tf)}); "
                "assert suite.countTestCases() > 0; "
                "res = unittest.TextTestRunner(verbosity=2).run(suite); "
                "sys.exit(0 if res.wasSuccessful() else 1)",
            ],
            capture_output=True,
            text=True,
            cwd=str(ctx.project_root),
            timeout=60,
        )
        assert proc.returncode == 0, (
            f"Isolated -I -S unit tests failed for {tf}:\n{proc.stdout}\n{proc.stderr}"
        )

    cad_test = tests_dir / "test_cad_integrity.py"
    if cad_test.is_file():
        proc2 = subprocess.run(
            [
                str(ctx.sys_python),
                "-I",
                "-c",
                f"import sys, unittest; sys.path.insert(0, {json.dumps(str(ctx.project_root))}); "
                f"suite = unittest.defaultTestLoader.discover({json.dumps(str(tests_dir))}, pattern='test_cad_integrity.py'); "
                "assert suite.countTestCases() > 0; "
                "res = unittest.TextTestRunner(verbosity=2).run(suite); "
                "sys.exit(0 if res.wasSuccessful() else 1)",
            ],
            capture_output=True,
            text=True,
            cwd=str(ctx.project_root),
            timeout=60,
        )
        assert proc2.returncode == 0, (
            f"Isolated -I unit tests failed for test_cad_integrity.py:\n{proc2.stdout}\n{proc2.stderr}"
        )
