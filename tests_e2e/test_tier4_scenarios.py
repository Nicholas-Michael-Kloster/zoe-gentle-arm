"""Tier 4 E2E Tests: Real-World Application Scenarios (8 tests: T4-01 .. T4-08)."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from tests_e2e.common import (
    EXPECTED_SAFETY_METADATA,
    FORBIDDEN_COAUTHOR_TOKEN,
    FORBIDDEN_GIT_ADD_DOT_RE,
    FORBIDDEN_GIT_ADD_TOKENS,
    FORBIDDEN_MEDIA_TOKEN,
    FORBIDDEN_PORT_STRS,
    FORBIDDEN_PROJECT_TOKENS,
    MAX_GITHUB_FILE_BYTES,
    REQUIRED_DXF_FILES,
    REQUIRED_SCAD_FILES,
    REQUIRED_SIZE_KEYS,
    E2EContext,
    assert_r4_text_complete,
    audit_package_no_third_party_imports,
    contains_home_leak,
    extract_force_readouts_N,
    get_all_parsed_dxfs,
    get_all_stl_stats,
    inspect_png_image,
    inspect_pptx_and_render,
    iter_project_files,
    run_isolated_stdlib,
    run_playwright_audit,
    verify_scad_file,
)

TIER4_TESTS: list[tuple[str, str, str, Callable[[E2EContext], None]]] = []


def t4(test_id: str, area: str = "S"):
    def _dec(fn: Callable[[E2EContext], None]) -> Callable[[E2EContext], None]:
        TIER4_TESTS.append((test_id, area, fn.__name__, fn))
        return fn
    return _dec


@t4("T4-01", "Scenario-1")
def test_scenario_pet_a_cat_across_sizes_and_extensions(ctx: E2EContext) -> None:
    sim_out = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.simulator import simulate_gentle_touch
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety

sims = {s: simulate_gentle_touch(1.9, 0.45, size_key=s, clutch_limit_N=2.2) for s in ("small", "medium", "large")}
gate = evaluate_tactile_safety([0.65] * 10 + [0.12] * 54, tau=0.55, max_a_tau=18)
RESULT = {"sims": sims, "gate": gate}
""",
    )
    for skey in REQUIRED_SIZE_KEYS:
        out = sim_out["sims"][skey]
        assert 0.0 < out["fingertip_force_N"] <= 2.2, f"{skey}: {out}"
        assert out["clutch_slipped"] is False, f"{skey}: {out}"
        assert out["safety_metadata"] == EXPECTED_SAFETY_METADATA
    assert sim_out["gate"]["gate_open"] is True
    assert sim_out["gate"]["action"] == "ALLOW_GENTLE_TOUCH"

    stats = get_all_stl_stats(ctx)
    for stl_name in (
        "transradial_assembly_S.stl",
        "transradial_assembly_M.stl",
        "transradial_assembly_L.stl",
        "full_arm_assembly_M.stl",
    ):
        assert stl_name in stats and stats[stl_name]["open_edges"] == 0
        assert stats[stl_name]["signed_volume_mm3"] > 0.0

    dxfs = get_all_parsed_dxfs(ctx)
    assert "transradial_assembly.dxf" in dxfs and "above_elbow_extension.dxf" in dxfs
    pg_txt = (ctx.project_root / "PRINT_GUIDE.txt").read_text(encoding="utf-8").lower()
    for kw in ("small", "medium", "large", "above-elbow" if "above-elbow" in pg_txt else "above elbow"):
        assert kw in pg_txt


@t4("T4-02", "Scenario-2")
def test_scenario_sudden_child_overpull_cat_startle_slip(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
import math
from zoe_gentle_arm.simulator import simulate_gentle_touch

tensions = [2.0, 15.0, 50.0, 200.0, 500.0]
out = {}
for s in ("small", "medium", "large"):
    out[s] = [simulate_gentle_touch(t, 0.45, size_key=s, clutch_limit_N=2.2, steps=40) for t in tensions]
RESULT = out
""",
    )
    for skey in REQUIRED_SIZE_KEYS:
        runs = res[skey]
        assert runs[0]["clutch_slipped"] is False and runs[0]["fingertip_force_N"] <= 2.2
        for overload_run in runs[1:]:
            assert overload_run["clutch_slipped"] is True
            assert 0.0 <= overload_run["fingertip_force_N"] <= 3.0
            assert overload_run["tendon_elongation_mm"] >= 0.0
            assert overload_run["safety_metadata"] == EXPECTED_SAFETY_METADATA
            for step in overload_run["trajectory"]:
                if isinstance(step, dict):
                    for fk in ("fingertip_force_N", "force_N", "force"):
                        if fk in step:
                            assert 0.0 <= step[fk] <= 3.0


@t4("T4-03", "Scenario-3")
def test_scenario_kloster_tactile_safety_uncertain_spike_gating(ctx: E2EContext) -> None:
    res = run_isolated_stdlib(
        ctx,
        """
from zoe_gentle_arm.tactile_safety import kloster_accessible_volume, evaluate_tactile_safety
from zoe_gentle_arm.simulator import simulate_gentle_touch

soft_paw = [0.68] * 12 + [0.10] * 52
sharp_spike = [0.85] * 24 + [0.10] * 40
ev_soft = evaluate_tactile_safety(soft_paw, tau=0.55, max_a_tau=18)
ev_spike = evaluate_tactile_safety(sharp_spike, tau=0.55, max_a_tau=18)
vol_soft = kloster_accessible_volume(soft_paw, 0.55)
vol_spike = kloster_accessible_volume(sharp_spike, 0.55)
clamped_sim = simulate_gentle_touch(18.0, 0.45, clutch_limit_N=2.2)
RESULT = {
    "ev_soft": ev_soft,
    "ev_spike": ev_spike,
    "vol_soft": vol_soft,
    "vol_spike": vol_spike,
    "clamped_sim": clamped_sim,
}
""",
    )
    assert res["vol_soft"] == 12 and res["ev_soft"]["a_tau"] == 12
    assert res["ev_soft"]["gate_open"] is True and res["ev_soft"]["action"] == "ALLOW_GENTLE_TOUCH"
    assert res["vol_spike"] == 24 and res["ev_spike"]["a_tau"] == 24
    assert res["ev_spike"]["gate_open"] is False and res["ev_spike"]["action"] == "CLAMP_AND_SLIP"
    assert res["clamped_sim"]["fingertip_force_N"] <= 3.0


@t4("T4-04", "Scenario-4")
def test_scenario_headless_browser_user_walkthrough(ctx: E2EContext) -> None:
    audit = run_playwright_audit(ctx)
    idx = audit["index"]
    v = audit["viewer"]

    assert idx["status"] == 200 and v["status"] == 200
    assert idx["autoplay_dom_count"] == 0 and idx["autoplay_runtime"] is False
    assert v["autoplay_dom_count"] == 0 and v["autoplay_runtime"] is False
    assert not idx["listeners"]["external_requests"], f"index external requests: {idx['listeners']['external_requests']}"
    assert not v["listeners"]["external_requests"], f"viewer external requests: {v['listeners']['external_requests']}"
    assert not idx["listeners"]["console_errors"], f"index console errors: {idx['listeners']['console_errors']}"
    assert not v["listeners"]["console_errors"], f"viewer console errors: {v['listeners']['console_errors']}"
    assert not idx["listeners"]["page_errors"], f"index page errors: {idx['listeners']['page_errors']}"
    assert not v["listeners"]["page_errors"], f"viewer page errors: {v['listeners']['page_errors']}"

    overload_forces = extract_force_readouts_N(idx["text_tension_max"])
    assert overload_forces and all(0.0 <= f <= 3.0 for f in overload_forces)

    assert v["listeners"]["stl_fetches"] and all(
        f["status"] == 200 for f in v["listeners"]["stl_fetches"]
    )
    assert v["shot_initial_stats"] and v["shot_initial_stats"]["max_stddev"] > 1.0
    assert_r4_text_complete(idx["body_initial"], "index.html", require_all_6_flags=True)
    assert_r4_text_complete(v["body_text"], "viewer.html", require_all_6_flags=True)


@t4("T4-05", "Scenario-5")
def test_scenario_3d_print_shop_and_cpo_prereview_bundle(ctx: E2EContext) -> None:
    scad_dir = ctx.project_root / "cad" / "scad"
    for fname in REQUIRED_SCAD_FILES:
        verify_scad_file(scad_dir / fname)

    stl_stats = get_all_stl_stats(ctx)
    assert len(stl_stats) >= 12
    for st in stl_stats.values():
        assert st["open_edges"] == 0
        assert st["non_manifold_edges"] == 0
        assert st["degenerate_tris"] == 0
        assert st["signed_volume_mm3"] > 0.0
        assert st["min_component_volume_mm3"] > 0.0
        assert st["size_bytes"] < MAX_GITHUB_FILE_BYTES

    dxfs = get_all_parsed_dxfs(ctx)
    assert len(dxfs) == len(REQUIRED_DXF_FILES)
    for fname, info in dxfs.items():
        assert info["acadver"] == "AC1009"
        assert_r4_text_complete("\n".join(info["texts"]), f"dxf/{fname}", require_all_6_flags=True)

    pngs = sorted((ctx.project_root / "cad" / "previews").glob("*.png"))
    assert len(pngs) >= 2
    for p in pngs:
        assert inspect_png_image(p)["max_stddev"] > 1.0

    pg_txt = (ctx.project_root / "PRINT_GUIDE.txt").read_text(encoding="utf-8")
    assert_r4_text_complete(pg_txt, "PRINT_GUIDE.txt", require_all_6_flags=True)


@t4("T4-06", "Scenario-6")
def test_scenario_presentation_visual_and_framing_readiness(ctx: E2EContext) -> None:
    info = inspect_pptx_and_render(ctx)
    assert info["slide_count"] >= 6
    assert len(info["slide_png_stats"]) == info["slide_count"]
    assert not info["xml_leaks"]
    for st in info["slide_png_stats"]:
        assert st["max_stddev"] > 5.0
    if info["adjacent_diffs"]:
        assert all(d > 0.5 for d in info["adjacent_diffs"])
    for s in info["slides"]:
        assert_r4_text_complete(
            f"{s['text']}\n{s['notes']}",
            f"PPTX slide {s['index']}",
            require_all_6_flags=True,
        )


@t4("T4-07", "Scenario-7")
def test_scenario_pure_stdlib_runtime_isolation_audit(ctx: E2EContext) -> None:
    ast_violations = audit_package_no_third_party_imports(ctx.project_root / "zoe_gentle_arm")
    assert not ast_violations, f"Third-party import violations: {ast_violations}"
    with tempfile.TemporaryDirectory(prefix="zoe_e2e_iso_dxf_") as tmp_dir:
        res = run_isolated_stdlib(
            ctx,
            f"""
import os, sys
from zoe_gentle_arm import specs, simulator, tactile_safety, dxf_generator

sim = simulator.simulate_gentle_touch(2.5, 0.45, clutch_limit_N=2.2)
ts = tactile_safety.evaluate_tactile_safety([0.7] * 10 + [0.1] * 54, tau=0.55, max_a_tau=18)
dxfs = dxf_generator.generate_all_dxf({json.dumps(tmp_dir)})
loaded = sorted(sys.modules.keys())
RESULT = {{
    "sim_force": sim["fingertip_force_N"],
    "ts_action": ts["action"],
    "dxf_count": len(dxfs),
    "all_dxf_exist": all(os.path.isfile(p) for p in dxfs),
    "forbidden_loaded": [m for m in ("numpy", "PIL", "matplotlib", "scipy", "pptx", "playwright", "ezdxf", "trimesh") if m in loaded],
}}
""",
        )
        assert not res["forbidden_loaded"], res
        assert 0.0 <= res["sim_force"] <= 3.0
        assert res["ts_action"] == "ALLOW_GENTLE_TOUCH"
        assert res["dxf_count"] == 4 and res["all_dxf_exist"] is True


@t4("T4-08", "Scenario-8")
def test_full_pre_publish_workspace_and_git_hygiene(ctx: E2EContext) -> None:
    # 1. Zero .md files in project root
    mds = [
        str(p.relative_to(ctx.project_root))
        for p in iter_project_files(ctx.project_root, exclude_git=True, exclude_pycache=False)
        if p.suffix.lower() == ".md"
    ]
    assert not mds, f"Markdown files found in project root: {mds}"

    # 2. Baseline 14 .md files in Path.home() when auditing real workspace
    home = Path.home()
    home_mds = sorted(home.glob("*.md"))
    bad_home = [p.name for p in home_mds if "zoe-gentle-arm" in p.name.lower() or "gentle-arm" in p.name.lower()]
    assert not bad_home, f"Project-related .md in home: {bad_home}"
    if ctx.project_root.resolve() == (home / "zoe-gentle-arm").resolve():
        assert len(home_mds) == 14, f"Expected 14 baseline .md in home, found {len(home_mds)}"

    # 3. All files < 50 MB, zero home leaks, zero forbidden paths/ports/git patterns
    text_exts = {".html", ".css", ".js", ".json", ".txt", ".py", ".scad", ".dxf", ".gitignore"}
    for p in iter_project_files(ctx.project_root, exclude_git=True, exclude_pycache=True):
        assert p.stat().st_size < MAX_GITHUB_FILE_BYTES, f"File >= 50 MiB: {p}"
        if p.suffix.lower() in text_exts or p.name in (".gitignore", ".nojekyll"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            leaks = contains_home_leak(txt)
            assert not leaks, f"Home leak in {p.relative_to(ctx.project_root)}: {leaks}"
            assert FORBIDDEN_MEDIA_TOKEN not in txt, f"Forbidden media path in {p.name}"
            for proj in FORBIDDEN_PROJECT_TOKENS:
                assert proj not in txt, f"Forbidden project {proj} in {p.name}"
            for ps in FORBIDDEN_PORT_STRS:
                assert not re.search(rf"\b{re.escape(ps)}\b", txt), f"Forbidden port {ps} in {p.name}"
            if p.parent.name == "scripts":
                for tok in FORBIDDEN_GIT_ADD_TOKENS:
                    assert tok not in txt, f"Forbidden git command {tok} in {p.name}"
                assert FORBIDDEN_COAUTHOR_TOKEN not in txt, f"Forbidden trailer in {p.name}"
                assert not FORBIDDEN_GIT_ADD_DOT_RE.search(txt), f"Forbidden git add dot in {p.name}"

    # 4. .gitignore always required; M6 artifacts (.nojekyll, check_invariants.py, .git log)
    # validated when present AND strictly required under --strict-publish.
    assert (ctx.project_root / ".gitignore").is_file(), "Missing .gitignore"
    nj = ctx.project_root / ".nojekyll"
    if ctx.strict_publish:
        assert nj.is_file(), "Missing .nojekyll under --strict-publish"
    elif nj.exists():
        assert nj.is_file()

    inv_script = ctx.project_root / "scripts" / "check_invariants.py"
    if ctx.strict_publish:
        assert inv_script.is_file(), "Missing scripts/check_invariants.py under --strict-publish"
    if inv_script.is_file():
        proc = subprocess.run(
            [str(ctx.sys_python), str(inv_script)],
            capture_output=True,
            text=True,
            cwd=str(ctx.project_root),
            timeout=60,
        )
        assert proc.returncode == 0, f"check_invariants.py failed: {proc.stdout}\n{proc.stderr}"

    git_dir = ctx.project_root / ".git"
    if ctx.strict_publish:
        assert git_dir.is_dir(), "Missing .git under --strict-publish"
    if git_dir.is_dir():
        proc = subprocess.run(
            ["git", "-C", str(ctx.project_root), "log", "--format=%H%x1f%B%x1e"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            if ctx.strict_publish:
                raise AssertionError(f"git log failed under --strict-publish: {proc.stderr}")
        else:
            records = [r for r in proc.stdout.split("\x1e") if r.strip()]
            if ctx.strict_publish:
                assert records, "No git commits found under --strict-publish"
            for rec in records:
                sha, msg = rec.split("\x1f", 1)
                lines = [ln for ln in msg.strip().splitlines() if ln.strip()]
                assert len(lines) == 1, f"Commit {sha[:8]} not single-line"
                assert FORBIDDEN_COAUTHOR_TOKEN not in msg, f"Commit {sha[:8]} has forbidden trailer"
