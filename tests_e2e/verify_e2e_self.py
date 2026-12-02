"""Self-verification harness for tests_e2e.

Builds an isolated synthetic compliant fixture project in /tmp, verifies all
114 E2E tests pass (normal and --strict-publish), injects 7 targeted negative
mutations confirming run_e2e exits non-zero on every defect, and cleans up all
temporary directories completely.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from tests_e2e.common import (
    FORBIDDEN_COAUTHOR_TOKEN,
    FORBIDDEN_GIT_ADD_TOKENS,
    FORBIDDEN_MEDIA_TOKEN,
    FORBIDDEN_PORT_STRS,
    FORBIDDEN_PROJECT_TOKENS,
    HOME_LEAK_TOKEN,
    REQUIRED_ABOVE_ELBOW_AND_SIZING_STLS,
    REQUIRED_TRANSRADIAL_STLS,
    extract_a_tau_readouts,
    extract_force_readouts_N,
    inspect_png_image,
    resolve_security_python,
)


def _box_triangles(
    origin_mm: tuple[float, float, float],
    dims_mm: tuple[float, float, float],
    invert: bool = False,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    ox, oy, oz = origin_mm
    lx, ly, lz = dims_mm
    verts = [
        (ox, oy, oz),
        (ox + lx, oy, oz),
        (ox + lx, oy + ly, oz),
        (ox, oy + ly, oz),
        (ox, oy, oz + lz),
        (ox + lx, oy, oz + lz),
        (ox + lx, oy + ly, oz + lz),
        (ox, oy + ly, oz + lz),
    ]
    tris = [
        (0, 2, 1), (0, 3, 2),
        (4, 5, 6), (4, 6, 7),
        (0, 1, 5), (0, 5, 4),
        (2, 3, 7), (2, 7, 6),
        (0, 4, 7), (0, 7, 3),
        (1, 2, 6), (1, 6, 5),
    ]
    if invert:
        return [(verts[a], verts[c], verts[b]) for (a, b, c) in tris]
    return [(verts[a], verts[b], verts[c]) for (a, b, c) in tris]


def _write_triangles_stl(
    path: Path,
    tri_verts: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]],
    header_tag: str = "zoe-gentle-arm educational research prototype non-clinical",
) -> None:
    hdr = header_tag.encode("ascii")[:80].ljust(80, b"\x00")
    buf = bytearray(hdr)
    buf.extend(struct.pack("<I", len(tri_verts)))
    for v0, v1, v2 in tri_verts:
        ax, ay, az = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        bx, by, bz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
        nlen = max((nx * nx + ny * ny + nz * nz) ** 0.5, 1e-12)
        buf.extend(
            struct.pack(
                "<12fH",
                nx / nlen, ny / nlen, nz / nlen,
                *v0, *v1, *v2,
                0,
            )
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(buf))


def _make_watertight_box_stl(
    path: Path,
    dims_mm: tuple[float, float, float],
    header_tag: str = "zoe-gentle-arm educational research prototype non-clinical",
) -> None:
    """Create a genuine watertight manifold closed cuboid binary STL."""
    _write_triangles_stl(path, _box_triangles((0.0, 0.0, 0.0), dims_mm, invert=False), header_tag)


def _build_synthetic_fixture(root: Path) -> None:
    """Populate a complete compliant zoe-gentle-arm project fixture."""
    pkg = root / "zoe_gentle_arm"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text('"""Synthetic zoe_gentle_arm package."""\n', encoding="utf-8")

    (pkg / "specs.py").write_text(
        '''"""Canonical pediatric specs and R4 safety metadata (pure stdlib)."""

SAFETY_METADATA = {
    "medical_device_cleared": False,
    "clinical_action_authorized": False,
    "cure_claim": False,
    "sentience_claimed": False,
    "executed": False,
    "tokens_used": 0,
}

DISCLAIMER_TEXT = (
    "Open-Source Educational & Research Hardware Prototype ONLY. "
    "Real prosthetic fitting for any child requires a licensed Certified Prosthetist-Orthotist (CPO), "
    "pediatric occupational therapist (OT), and appropriate regulatory/medical review."
)

PEDIATRIC_SIZES = {
    "small": {
        "forearm_length_mm": 150.0,
        "proximal_radius_mm": 32.0,
        "wrist_radius_mm": 22.0,
        "liner_allowance_mm": 2.8,
        "upper_cuff_length_mm": 110.0,
        "upper_radius_mm": 36.0,
        "palm_width_mm": 54.0,
        "finger_lengths_mm": {"thumb": 34.0, "index": 46.0, "middle": 50.0, "ring": 46.0, "pinky": 38.0},
        "growth_slot_travel_mm": 18.0,
        "joint_clearance_mm": 0.6,
    },
    "medium": {
        "forearm_length_mm": 185.0,
        "proximal_radius_mm": 37.0,
        "wrist_radius_mm": 25.0,
        "liner_allowance_mm": 3.0,
        "upper_cuff_length_mm": 135.0,
        "upper_radius_mm": 41.0,
        "palm_width_mm": 64.0,
        "finger_lengths_mm": {"thumb": 40.0, "index": 54.0, "middle": 59.0, "ring": 54.0, "pinky": 44.0},
        "growth_slot_travel_mm": 22.0,
        "joint_clearance_mm": 0.6,
    },
    "large": {
        "forearm_length_mm": 220.0,
        "proximal_radius_mm": 42.0,
        "wrist_radius_mm": 28.0,
        "liner_allowance_mm": 3.2,
        "upper_cuff_length_mm": 160.0,
        "upper_radius_mm": 46.0,
        "palm_width_mm": 74.0,
        "finger_lengths_mm": {"thumb": 46.0, "index": 62.0, "middle": 68.0, "ring": 62.0, "pinky": 50.0},
        "growth_slot_travel_mm": 26.0,
        "joint_clearance_mm": 0.7,
    },
}

CLUTCH_SPEC = {
    "min_force_N": 1.5,
    "nominal_force_N": 2.2,
    "max_force_N": 3.0,
    "moment_arm_mm": 18.0,
    "tendon_stiffness_N_per_mm": 0.45,
}

KLOSTER_SAFETY_SPEC = {
    "grid_rows": 8,
    "grid_cols": 8,
    "default_tau": 0.55,
    "max_safe_a_tau": 18,
    "max_peak_pressure_N": 3.0,
}
''',
        encoding="utf-8",
    )

    (pkg / "simulator.py").write_text(
        '''"""Pure-stdlib passive force-limiting clutch & compliant-tendon simulator."""

from zoe_gentle_arm.specs import CLUTCH_SPEC, PEDIATRIC_SIZES, SAFETY_METADATA


def simulate_gentle_touch(
    applied_tension_N: float,
    target_compliance_N_per_mm: float,
    size_key: str = "medium",
    clutch_limit_N: float = 2.2,
    steps: int = 50,
) -> dict:
    if size_key not in PEDIATRIC_SIZES:
        raise KeyError(f"Unknown pediatric size_key: {size_key!r}")
    if steps <= 0:
        raise ValueError(f"steps must be > 0, got {steps}")
    if applied_tension_N < 0.0:
        raise ValueError(f"applied_tension_N must be >= 0, got {applied_tension_N}")

    eff_limit = min(max(float(clutch_limit_N), CLUTCH_SPEC["min_force_N"]), CLUTCH_SPEC["max_force_N"])
    k_tendon = CLUTCH_SPEC["tendon_stiffness_N_per_mm"]
    k_eff = (k_tendon * target_compliance_N_per_mm) / (k_tendon + target_compliance_N_per_mm)
    slipped = applied_tension_N > eff_limit
    raw_cap = min(applied_tension_N, eff_limit)

    traj = []
    for i in range(1, steps + 1):
        frac = i / steps
        f_step = min(applied_tension_N * frac, eff_limit)
        traj.append({"step": i, "fingertip_force_N": round(f_step, 6)})

    elongation = round(raw_cap / max(k_eff, 1e-6), 6) if raw_cap > 0.0 else 0.0
    angles = {
        "mcp_deg": round(min(75.0, raw_cap * 18.0), 3),
        "pip_deg": round(min(65.0, raw_cap * 15.0), 3),
    }
    return {
        "fingertip_force_N": round(raw_cap, 6),
        "clutch_slipped": slipped,
        "tendon_elongation_mm": elongation,
        "joint_angles_deg": angles,
        "trajectory": traj,
        "safety_metadata": dict(SAFETY_METADATA),
    }
''',
        encoding="utf-8",
    )

    (pkg / "tactile_safety.py").write_text(
        '''"""Pure-stdlib Kloster A_tau(p) tactile-safety gating."""

import math
from zoe_gentle_arm.specs import KLOSTER_SAFETY_SPEC, SAFETY_METADATA


def kloster_accessible_volume(pressure_field: list[float], tau: float) -> int:
    return sum(1 for p in pressure_field if p > tau)


def evaluate_tactile_safety(
    pressure_field: list[float],
    uncertainty_field: list[float] | None = None,
    tau: float = 0.55,
    max_a_tau: int = 18,
) -> dict:
    if any((not math.isfinite(p)) or p < 0.0 for p in pressure_field):
        raise ValueError("Invalid negative or non-finite pressure value")
    eff_field = list(pressure_field)
    if uncertainty_field is not None:
        eff_field = [p + 0.5 * max(0.0, u) for p, u in zip(eff_field, uncertainty_field)]
    a_tau = kloster_accessible_volume(eff_field, tau)
    peak = max(eff_field) if eff_field else 0.0
    gate_open = (a_tau <= max_a_tau) and (peak <= KLOSTER_SAFETY_SPEC["max_peak_pressure_N"])
    return {
        "a_tau": a_tau,
        "grid_size": len(pressure_field),
        "tau": float(tau),
        "gate_open": gate_open,
        "action": "ALLOW_GENTLE_TOUCH" if gate_open else "CLAMP_AND_SLIP",
        "safety_metadata": dict(SAFETY_METADATA),
    }
''',
        encoding="utf-8",
    )

    (pkg / "dxf_generator.py").write_text(
        '''"""Pure-stdlib AC1009 AutoCAD DXF generator."""

from pathlib import Path
from zoe_gentle_arm.specs import CLUTCH_SPEC, PEDIATRIC_SIZES


def _dxf_pair(code: int, val: object) -> str:
    return f"{code}\\n{val}\\n"


def _build_sheet(title: str, callouts: list[str]) -> str:
    parts = [
        _dxf_pair(0, "SECTION"),
        _dxf_pair(2, "HEADER"),
        _dxf_pair(9, "$ACADVER"),
        _dxf_pair(1, "AC1009"),
        _dxf_pair(9, "$INSUNITS"),
        _dxf_pair(70, 4),
        _dxf_pair(0, "ENDSEC"),
        _dxf_pair(0, "SECTION"),
        _dxf_pair(2, "TABLES"),
        _dxf_pair(0, "TABLE"),
        _dxf_pair(2, "LAYER"),
        _dxf_pair(0, "LAYER"),
        _dxf_pair(2, "OUTLINE"),
        _dxf_pair(0, "LAYER"),
        _dxf_pair(2, "DIMENSIONS"),
        _dxf_pair(0, "LAYER"),
        _dxf_pair(2, "SAFETY_NOTE"),
        _dxf_pair(0, "ENDTAB"),
        _dxf_pair(0, "ENDSEC"),
        _dxf_pair(0, "SECTION"),
        _dxf_pair(2, "ENTITIES"),
    ]
    # Border polyline
    parts.append(_dxf_pair(0, "POLYLINE") + _dxf_pair(8, "OUTLINE") + _dxf_pair(66, 1) + _dxf_pair(70, 1))
    for x, y in ((0.0, 0.0), (297.0, 0.0), (297.0, 210.0), (0.0, 210.0)):
        parts.append(_dxf_pair(0, "VERTEX") + _dxf_pair(8, "OUTLINE") + _dxf_pair(10, x) + _dxf_pair(20, y))
    parts.append(_dxf_pair(0, "SEQEND"))
    # Geometry lines & circle
    for i in range(6):
        parts.append(
            _dxf_pair(0, "LINE") + _dxf_pair(8, "OUTLINE")
            + _dxf_pair(10, 20.0 + i * 20.0) + _dxf_pair(20, 40.0)
            + _dxf_pair(11, 35.0 + i * 20.0) + _dxf_pair(21, 140.0)
        )
    parts.append(_dxf_pair(0, "CIRCLE") + _dxf_pair(8, "DIMENSIONS") + _dxf_pair(10, 150.0) + _dxf_pair(20, 100.0) + _dxf_pair(40, 25.0))
    texts = [
        title,
        *callouts,
        "Open-Source Educational & Research Hardware Prototype ONLY",
        "Requires licensed CPO, pediatric occupational therapist (OT), and regulatory/medical review.",
        "medical_device_cleared=False clinical_action_authorized=False cure_claim=False sentience_claimed=False executed=False tokens_used=0",
    ]
    for idx, t in enumerate(texts):
        parts.append(
            _dxf_pair(0, "TEXT") + _dxf_pair(8, "SAFETY_NOTE")
            + _dxf_pair(10, 10.0) + _dxf_pair(20, 190.0 - idx * 10.0)
            + _dxf_pair(40, 3.5) + _dxf_pair(1, t)
        )
    parts.append(_dxf_pair(0, "EOF"))
    return "".join(parts)


def generate_all_dxf(output_dir: str) -> list[str]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    sheets = {
        "transradial_assembly.dxf": (
            "TRANSRADIAL ASSEMBLY",
            ["Socket with washable liner allowance 3.0 mm and compliant hand"],
        ),
        "above_elbow_extension.dxf": (
            "ABOVE-ELBOW EXTENSION",
            ["Upper cuff and hinged elbow joint 0-135 deg flexion stops"],
        ),
        "passive_clutch_tendon.dxf": (
            "PASSIVE CLUTCH & TENDON",
            [f"Passive force-limiting clutch {CLUTCH_SPEC['min_force_N']}-{CLUTCH_SPEC['max_force_N']} N compliant tendon"],
        ),
        "growth_sizing_matrix.dxf": (
            "PEDIATRIC GROWTH SIZING MATRIX",
            [
                f"small={PEDIATRIC_SIZES['small']['forearm_length_mm']}mm "
                f"medium={PEDIATRIC_SIZES['medium']['forearm_length_mm']}mm "
                f"large={PEDIATRIC_SIZES['large']['forearm_length_mm']}mm"
            ],
        ),
    }
    written = []
    for fname, (title, callouts) in sheets.items():
        fpath = out / fname
        fpath.write_text(_build_sheet(title, callouts), encoding="utf-8")
        written.append(str(fpath))
    return written
''',
        encoding="utf-8",
    )

    # Generate DXF files into root/dxf/
    subprocess.run(
        [
            "/usr/bin/python3",
            "-I",
            "-S",
            "-c",
            f"import sys; sys.path.insert(0, {json.dumps(str(root))}); "
            f"from zoe_gentle_arm.dxf_generator import generate_all_dxf; generate_all_dxf({json.dumps(str(root / 'dxf'))})",
        ],
        check=True,
    )

    # SCAD files
    scad_dir = root / "cad" / "scad"
    scad_dir.mkdir(parents=True, exist_ok=True)
    scad_header = "// Open-Source Educational & Research Hardware Prototype ONLY (CPO/OT required; medical_device_cleared=False)\n"
    (scad_dir / "params.scad").write_text(
        scad_header
        + """$fn = 32;
liner_allowance_mm = 3.0;
clutch_min_force_N = 1.5;
clutch_max_force_N = 3.0;
forearm_length_small = 150.0;
forearm_length_medium = 185.0;
forearm_length_large = 220.0;
growth_slot_travel_mm = 22.0;
""",
        encoding="utf-8",
    )
    for sf in (
        "transradial_socket.scad",
        "compliant_hand.scad",
        "passive_clutch.scad",
        "above_elbow_extension.scad",
        "full_arm_assembly.scad",
    ):
        (scad_dir / sf).write_text(
            scad_header
            + f"include <params.scad>;\nmodule {sf.replace('.scad', '')}() {{ difference() {{ cylinder(h=20, r=15); cylinder(h=22, r=10); }} }}\n{sf.replace('.scad', '')}();\n",
            encoding="utf-8",
        )

    # Watertight STL files with S < M < L and full_arm > transradial_M
    stl_dir = root / "cad" / "stl"
    dims_map = {
        "forearm_socket_M.stl": (60.0, 60.0, 185.0),
        "washable_liner_spacer_M.stl": (54.0, 54.0, 175.0),
        "passive_clutch_assembly.stl": (36.0, 36.0, 42.0),
        "compliant_palm_M.stl": (64.0, 24.0, 72.0),
        "pinch_free_fingers_M.stl": (60.0, 22.0, 62.0),
        "transradial_assembly_S.stl": (58.0, 58.0, 210.0),
        "transradial_assembly_M.stl": (68.0, 68.0, 255.0),
        "transradial_assembly_L.stl": (78.0, 78.0, 300.0),
        "upper_arm_cuff_M.stl": (82.0, 82.0, 135.0),
        "hinged_elbow_joint_M.stl": (52.0, 52.0, 65.0),
        "humeral_growth_rail_M.stl": (22.0, 18.0, 140.0),
        "full_arm_assembly_M.stl": (84.0, 84.0, 410.0),
    }
    for name, dims in dims_map.items():
        _make_watertight_box_stl(stl_dir / name, dims)

    # Preview PNGs
    prev_dir = root / "cad" / "previews"
    prev_dir.mkdir(parents=True, exist_ok=True)
    from PIL import Image, ImageDraw

    for idx, pname in enumerate(("transradial_preview.png", "dxf_overview.png")):
        im = Image.new("RGB", (640, 480), (240, 244, 248))
        dr = ImageDraw.Draw(im)
        dr.rectangle([40 + idx * 30, 40, 600 - idx * 30, 440], outline=(30, 80, 140), width=6)
        dr.ellipse([180, 120, 460, 360], fill=(70 + idx * 40, 130, 190))
        im.save(prev_dir / pname)

    # Scripts
    scripts_dir = root / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    (scripts_dir / "generate_cad_stl.py").write_text('"""Synthetic generator stub."""\nprint("OK")\n', encoding="utf-8")
    (scripts_dir / "verify_cad.py").write_text(
        '"""Synthetic verifier."""\nimport sys\nfrom pathlib import Path\nstls = list((Path(__file__).resolve().parent.parent / "cad" / "stl").glob("*.stl"))\nassert len(stls) >= 12\nprint("CAD_OK", len(stls))\n',
        encoding="utf-8",
    )
    (scripts_dir / "generate_pptx.py").write_text('"""Synthetic pptx generator stub."""\nprint("OK")\n', encoding="utf-8")
    (scripts_dir / "check_invariants.py").write_text(
        '"""Synthetic invariant checker."""\nfrom pathlib import Path\nroot = Path(__file__).resolve().parent.parent\nassert not list(root.rglob("*.md"))\nprint("INVARIANTS_OK")\n',
        encoding="utf-8",
    )

    # Unit tests
    tests_dir = root / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    (tests_dir / "test_simulator.py").write_text(
        '''import unittest
from zoe_gentle_arm.simulator import simulate_gentle_touch
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety

class TestSim(unittest.TestCase):
    def test_cap(self):
        r = simulate_gentle_touch(20.0, 0.45)
        self.assertLessEqual(r["fingertip_force_N"], 3.0)
        self.assertTrue(r["clutch_slipped"])
    def test_a_tau(self):
        ev = evaluate_tactile_safety([0.55] * 64, tau=0.55)
        self.assertEqual(ev["a_tau"], 0)
''',
        encoding="utf-8",
    )
    (tests_dir / "test_dxf.py").write_text(
        '''import tempfile, unittest
from pathlib import Path
from zoe_gentle_arm.dxf_generator import generate_all_dxf

class TestDxf(unittest.TestCase):
    def test_gen(self):
        with tempfile.TemporaryDirectory() as d:
            paths = generate_all_dxf(d)
            self.assertEqual(len(paths), 4)
            self.assertTrue(all(Path(p).is_file() for p in paths))
''',
        encoding="utf-8",
    )

    # Web assets
    assets = root / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "styles.css").write_text("body { font-family: sans-serif; margin: 1rem; }\n", encoding="utf-8")
    (assets / "kinematics_demo.js").write_text(
        """// Gentle-touch kinematics & A_tau(p) demo (//viewer.html compatible comment)
(function () {
  const tSlider = document.getElementById('tensionSlider');
  const tauSlider = document.getElementById('tauSlider');
  const fOut = document.getElementById('forceOut');
  const aOut = document.getElementById('aTauOut');
  const modeOut = document.getElementById('modeOut');
  const modeBtn = document.getElementById('modeToggle');
  let fullArm = false;
  const pressures = Array.from({length: 64}, (_, i) => i < 16 ? 0.72 : 0.25);
  function update() {
    const t = parseFloat(tSlider.value || '0');
    const capped = Math.min(t, 2.2);
    fOut.textContent = 'Fingertip Force: ' + capped.toFixed(2) + ' N' + (t > 2.2 ? ' (CLUTCH SLIP)' : '');
    const tau = parseFloat(tauSlider.value || '0.55');
    const aTau = pressures.filter(p => p > tau).length;
    aOut.textContent = 'Kloster A_tau(p): ' + aTau + (aTau > 18 ? ' CLAMP_AND_SLIP' : ' ALLOW_GENTLE_TOUCH');
    modeOut.textContent = fullArm ? 'Full-Arm Above-Elbow Module' : 'Transradial Assembly';
  }
  tSlider.addEventListener('input', update);
  tauSlider.addEventListener('input', update);
  modeBtn.addEventListener('click', () => { fullArm = !fullArm; update(); });
  update();
})();
""",
        encoding="utf-8",
    )
    (assets / "stl_viewer.js").write_text(
        """(function () {
  const canvas = document.getElementById('stlCanvas');
  const gl = canvas.getContext('webgl') || canvas.getContext('experimental-webgl');
  const partSel = document.getElementById('partSelect');
  const sizeSel = document.getElementById('sizeSelect');
  const info = document.getElementById('stlInfo');
  async function loadStl(fname) {
    const resp = await fetch('./cad/stl/' + fname);
    const buf = await resp.arrayBuffer();
    const view = new DataView(buf);
    const tris = view.getUint32(80, true);
    info.textContent = 'Loaded ' + fname + ' (' + tris + ' triangles)';
    if (gl) {
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0.12, 0.26, 0.42, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.SCISSOR_TEST);
      gl.scissor(80, 60, 240, 180);
      gl.clearColor(0.85, 0.55, 0.25, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.disable(gl.SCISSOR_TEST);
    }
  }
  partSel.addEventListener('change', () => loadStl(partSel.value));
  sizeSel.addEventListener('change', () => loadStl('transradial_assembly_' + sizeSel.value + '.stl'));
  loadStl(partSel.value);
})();
""",
        encoding="utf-8",
    )

    r4_banner = (
        "Open-Source Educational & Research Hardware Prototype ONLY. "
        "Requires licensed Certified Prosthetist-Orthotist (CPO), pediatric occupational therapist (OT), "
        "and appropriate regulatory/medical review. "
        "medical_device_cleared=False clinical_action_authorized=False cure_claim=False "
        "sentience_claimed=False executed=False tokens_used=0"
    )

    (assets / "manifest.json").write_text(
        json.dumps(
            {
                "name": "zoe-gentle-arm",
                "framing": "Open-Source Educational & Research Hardware Prototype ONLY; CPO, pediatric OT, regulatory/medical review required",
                "safety_metadata": {
                    "medical_device_cleared": False,
                    "clinical_action_authorized": False,
                    "cure_claim": False,
                    "sentience_claimed": False,
                    "executed": False,
                    "tokens_used": 0,
                },
                "stl_parts": sorted(dims_map.keys()),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    (root / "index.html").write_text(
        f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Zoe Gentle Arm</title><link rel="stylesheet" href="./assets/styles.css"></head>
<body>
  <h1>Zoe Gentle Arm — Because every kid should be able to pet a cat</h1>
  <p>{r4_banner}</p>
  <label>Applied Tension (N): <input id="tensionSlider" type="range" min="0" max="20" step="0.5" value="1.8"></label>
  <label>Kloster Tau: <input id="tauSlider" type="range" min="0" max="1" step="0.05" value="0.55"></label>
  <button id="modeToggle" type="button">Toggle Transradial / Full-Arm</button>
  <div id="forceOut"></div>
  <div id="aTauOut"></div>
  <div id="modeOut"></div>
  <script src="./assets/kinematics_demo.js"></script>
</body>
</html>
""",
        encoding="utf-8",
    )

    (root / "viewer.html").write_text(
        f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Zoe Gentle Arm 3D Viewer</title><link rel="stylesheet" href="./assets/styles.css"></head>
<body>
  <h1>3D Binary STL Viewer</h1>
  <p>{r4_banner}</p>
  <select id="partSelect">
    <option value="transradial_assembly_M.stl">Transradial Assembly M</option>
    <option value="full_arm_assembly_M.stl">Full Arm Assembly M</option>
  </select>
  <select id="sizeSelect">
    <option value="M">Medium</option>
    <option value="S">Small</option>
    <option value="L">Large</option>
  </select>
  <div id="stlInfo">Loading...</div>
  <canvas id="stlCanvas" width="640" height="400"></canvas>
  <script src="./assets/stl_viewer.js"></script>
</body>
</html>
""",
        encoding="utf-8",
    )

    # PRINT_GUIDE.txt
    (root / "PRINT_GUIDE.txt").write_text(
        f"""ZOE GENTLE ARM — PRINT, BOM & CALIBRATION GUIDE
{r4_banner}

1. Materials & Print Settings:
- Rigid structural shells (forearm socket, upper cuff, clutch housing): PLA or PETG (0.2 mm layer, 30% gyroid infill).
- Compliant pads, fingertip traction surfaces, and elastic tendon sleeves: TPU 95A.

2. Bill of Materials (BOM), Fasteners & Elastic Bands:
- M3x12 stainless button-head screws, M3 locknuts, silicone elastic bands (1.5-3.0 N rated), 3 mm breathable washable liner spacer.

3. Pediatric Growth Sizing (Small / Medium / Large):
- Small (4-6y): forearm 150 mm, liner allowance 2.8 mm
- Medium (7-9y): forearm 185 mm, liner allowance 3.0 mm
- Large (10-12y): forearm 220 mm, liner allowance 3.2 mm
- Optional above-elbow / full-arm upper cuff and hinged elbow extension module (0-135 deg stops).

4. Passive Force-Limiting Clutch Calibration:
- Calibrate detent/slip threshold between 1.5 N and 3.0 N (nominal 2.2 N) prior to educational benchtop demonstration.
""",
        encoding="utf-8",
    )

    # PPTX via security-tools python3
    docs_dir = root / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    sec_py = resolve_security_python()
    pptx_gen_code = '''
import sys
from pptx import Presentation
from pptx.util import Inches, Pt

out_pptx, img_path = sys.argv[1], sys.argv[2]
prs = Presentation()
blank_layout = prs.slide_layouts[6]
footer = (
    "Open-Source Educational & Research Hardware Prototype ONLY | "
    "Licensed CPO, pediatric OT & regulatory review required | "
    "medical_device_cleared=False clinical_action_authorized=False "
    "cure_claim=False sentience_claimed=False executed=False tokens_used=0"
)
topics = [
    ("Zoe Gentle Arm Showcase", "Bio-Inspired Synthetic Interface (sentience_claimed=False) — Transradial gentle petting."),
    ("Above-Elbow Extension", "Optional above-elbow upper cuff and hinged elbow extension module across S/M/L growth sizing."),
    ("Passive Force Clutch", "Passive force-limiting clutch & compliant tendon capping fingertip force to 1.5-3.0 N."),
    ("Kloster A_tau(p) Safety", "Kloster accessible volume A_tau(p) = |{x in X : p(x) > tau}| tactile safety gating."),
    ("Zero-CDN Web & STL", "Interactive index.html and viewer.html with watertight binary STL meshes and DXF sheets."),
    ("Print Guide & Governance", "PRINT_GUIDE.txt BOM, washable liner, PLA/PETG/TPU specs, and full R4 prototype framing."),
]
for idx, (title, body) in enumerate(topics):
    slide = prs.slides.add_slide(blank_layout)
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(9.0), Inches(3.2))
    tf = tb.text_frame
    p1 = tf.paragraphs[0]
    p1.text = title
    p1.font.size = Pt(28)
    p2 = tf.add_paragraph()
    p2.text = body
    p2.font.size = Pt(16)
    if idx == 0:
        slide.shapes.add_picture(img_path, Inches(5.2), Inches(2.2), width=Inches(3.6))
    fb = slide.shapes.add_textbox(Inches(0.4), Inches(6.2), Inches(9.2), Inches(1.1))
    ftf = fb.text_frame
    fp = ftf.paragraphs[0]
    fp.text = footer
    fp.font.size = Pt(10)
prs.save(out_pptx)
'''
    subprocess.run(
        [
            str(sec_py),
            "-c",
            pptx_gen_code,
            str(docs_dir / "Zoe_Gentle_Arm_Showcase.pptx"),
            str(prev_dir / "transradial_preview.png"),
        ],
        check=True,
    )

    # .gitignore, .nojekyll, and single-line git repo
    (root / ".gitignore").write_text("__pycache__/\n*.py[cod]\n*$py.class\n.pytest_cache/\n", encoding="utf-8")
    (root / ".nojekyll").write_text("", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Synthetic Test"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "synthetic@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(root), "add", "PRINT_GUIDE.txt", ".gitignore", ".nojekyll"], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "Add synthetic compliant fixture"], check=True)


def _run_cli(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/usr/bin/python3", "-m", "tests_e2e.run_e2e", *args],
        capture_output=True,
        text=True,
        cwd=str(cwd),
        timeout=180,
    )


def _audit_tests_e2e_no_raw_forbidden_literals(tests_dir: Path) -> None:
    forbidden = [
        HOME_LEAK_TOKEN,
        FORBIDDEN_MEDIA_TOKEN,
        *FORBIDDEN_PROJECT_TOKENS,
        *FORBIDDEN_PORT_STRS,
        FORBIDDEN_COAUTHOR_TOKEN,
        *FORBIDDEN_GIT_ADD_TOKENS,
    ]
    for p in sorted(tests_dir.glob("*.py")):
        txt = p.read_text(encoding="utf-8")
        for tok in forbidden:
            assert tok not in txt, f"Raw forbidden literal {tok!r} found in {p.name}"


def main() -> int:
    tests_dir = Path(__file__).resolve().parent
    repo_root = tests_dir.parent
    _audit_tests_e2e_no_raw_forbidden_literals(tests_dir)
    print("[SELF-TEST] Verified tests_e2e/*.py contains zero raw forbidden literals.")

    created_tmp_paths: list[Path] = []
    try:
        with tempfile.TemporaryDirectory(prefix="zoe_e2e_selftest_") as tmp_dir:
            base = Path(tmp_dir)
            created_tmp_paths.append(base)
            fixture = base / "fixture"
            _build_synthetic_fixture(fixture)
            print(f"[SELF-TEST] Built synthetic fixture at {fixture}")

            # 1. Positive run (normal)
            r_pos = _run_cli(["--tier", "all", "--project-root", str(fixture)], repo_root)
            assert r_pos.returncode == 0, f"Positive run failed:\n{r_pos.stdout}\n{r_pos.stderr}"
            assert "114/114 passed, 0 failed" in r_pos.stdout, r_pos.stdout
            print("[SELF-TEST] Positive normal run: 114/114 PASSED")

            # 2. Positive run (--strict-publish)
            r_strict = _run_cli(
                ["--tier", "all", "--project-root", str(fixture), "--strict-publish"],
                repo_root,
            )
            assert r_strict.returncode == 0, (
                f"Positive --strict-publish failed:\n{r_strict.stdout}\n{r_strict.stderr}"
            )
            assert "114/114 passed, 0 failed" in r_strict.stdout, r_strict.stdout
            print("[SELF-TEST] Positive --strict-publish run: 114/114 PASSED")

            # Helper unit checks for hardened parsers / PNG stddev clamp
            from PIL import Image

            white_png = base / "solid_white.png"
            Image.new("RGB", (1500, 1125), (255, 255, 255)).save(white_png)
            w_info = inspect_png_image(white_png)
            assert w_info["max_stddev"] == 0.0, f"Expected 0.0 stddev on solid white PNG: {w_info}"
            assert extract_force_readouts_N(
                "Applied Input: 20.00 N | Tip Force: 2.20 N | Accessible cells > \u03c4: 4 / 64"
            ) == [2.2]
            assert extract_a_tau_readouts("A_tau(0.55) = 16") == [16]
            assert extract_a_tau_readouts(
                "Applied Input: 1.80 N | Tip Force: 1.80 N | Accessible cells > \u03c4: 4 / 64"
            ) == [4]

            # Helper checks for .gitignore Python bytecode glob patterns
            from tests_e2e.common import E2EContext
            from tests_e2e.test_tier1_features import test_nojekyll_and_gitignore_present

            gi_probe_dir = base / "gi_probe"
            gi_probe_dir.mkdir(parents=True, exist_ok=True)
            (gi_probe_dir / ".nojekyll").write_text("", encoding="utf-8")
            for good_gi in (
                "__pycache__/\n*.py[cod]\n",
                "__pycache__/\n*.py[co]\n",
                "__pycache__/\n*.pyc\n",
            ):
                (gi_probe_dir / ".gitignore").write_text(good_gi, encoding="utf-8")
                test_nojekyll_and_gitignore_present(E2EContext(gi_probe_dir))
            for bad_gi in ("__pycache__/\n", "__pycache__/\n# *.pyc\n", "*.py[cod]\n"):
                (gi_probe_dir / ".gitignore").write_text(bad_gi, encoding="utf-8")
                try:
                    test_nojekyll_and_gitignore_present(E2EContext(gi_probe_dir))
                except AssertionError:
                    pass
                else:
                    raise AssertionError(f"Expected bad .gitignore to fail: {bad_gi!r}")
            print("[SELF-TEST] Verified PNG solid-white clamp, UI parsers, and .gitignore glob checks.")

            # 3. Negative mutations on isolated copies
            def run_mutation(name: str, mutator, extra_args: list[str] | None = None, check_fn=None) -> None:
                mut_dir = base / f"mut_{name}"
                shutil.copytree(fixture, mut_dir)
                mutator(mut_dir)
                args = ["--tier", "all", "--project-root", str(mut_dir)]
                if extra_args:
                    args.extend(extra_args)
                res = _run_cli(args, repo_root)
                assert res.returncode != 0, (
                    f"Negative mutation {name!r} was NOT caught (exited 0)!\n{res.stdout}"
                )
                if check_fn is not None:
                    check_fn(res)
                print(f"[SELF-TEST] Negative mutation {name!r}: CAUGHT (exit={res.returncode})")

            # Mutation 1: Open STL edge (drop 1 tri and update tri_count so binary format valid but open=3)
            def mut_open_stl(d: Path) -> None:
                p = d / "cad" / "stl" / "forearm_socket_M.stl"
                raw = bytearray(p.read_bytes())
                (tris,) = struct.unpack_from("<I", raw, 80)
                struct.pack_into("<I", raw, 80, tris - 1)
                p.write_bytes(bytes(raw[:-50]))

            # Mutation 2: A_tau >= off-by-one
            def mut_a_tau_ge(d: Path) -> None:
                p = d / "zoe_gentle_arm" / "tactile_safety.py"
                p.write_text(p.read_text(encoding="utf-8").replace("p > tau", "p >= tau"), encoding="utf-8")

            # Mutation 3: Overload force > 3.0 N
            def mut_overload_force(d: Path) -> None:
                p = d / "zoe_gentle_arm" / "simulator.py"
                txt = p.read_text(encoding="utf-8").replace(
                    "raw_cap = min(applied_tension_N, eff_limit)",
                    "raw_cap = applied_tension_N",
                )
                p.write_text(txt, encoding="utf-8")

            # Mutation 4: CDN <script src="https://...">
            def mut_cdn_script(d: Path) -> None:
                p = d / "index.html"
                txt = p.read_text(encoding="utf-8").replace(
                    "</body>",
                    '<script src="https://cdn.example.invalid/three.min.js"></script></body>',
                )
                p.write_text(txt, encoding="utf-8")

            # Mutation 5: Home-path leak
            def mut_home_leak(d: Path) -> None:
                p = d / "PRINT_GUIDE.txt"
                p.write_text(p.read_text(encoding="utf-8") + f"\nBuilt at {HOME_LEAK_TOKEN}/work\n", encoding="utf-8")

            # Mutation 6: Missing medical_device_cleared=False on a PPTX slide
            def mut_pptx_missing_flag(d: Path) -> None:
                sec_py = resolve_security_python()
                pptx_path = d / "docs" / "Zoe_Gentle_Arm_Showcase.pptx"
                code = '''
import sys
from pptx import Presentation
prs = Presentation(sys.argv[1])
for shape in prs.slides[1].shapes:
    if shape.has_text_frame and "medical_device_cleared=False" in shape.text_frame.text:
        shape.text_frame.text = shape.text_frame.text.replace("medical_device_cleared=False", "prototype_flag_omitted")
prs.save(sys.argv[1])
'''
                subprocess.run([str(sec_py), "-c", code, str(pptx_path)], check=True)

            # Mutation 7: .md file inside project root
            def mut_markdown_in_root(d: Path) -> None:
                (d / "README.md").write_text("# Forbidden markdown\n", encoding="utf-8")

            # Mutation 8: Mixed inverted shell hidden behind larger positive shell (+64000 - 1000 = +63000)
            def mut_stl_mixed_inverted_shell(d: Path) -> None:
                p = d / "cad" / "stl" / "forearm_socket_M.stl"
                tris = _box_triangles((0.0, 0.0, 0.0), (40.0, 40.0, 40.0), invert=False)
                tris.extend(_box_triangles((100.0, 0.0, 0.0), (10.0, 10.0, 10.0), invert=True))
                _write_triangles_stl(p, tris)

            # Mutation 9: Unexecuted dynamic importlib.import_module('numpy')
            def mut_sim_importlib_numpy(d: Path) -> None:
                p = d / "zoe_gentle_arm" / "simulator.py"
                orig = p.read_text(encoding="utf-8")
                injected = orig.replace(
                    '    return {',
                    '    if applied_tension_N > 999999:\n'
                    '        __import__("importlib").import_module("numpy")\n'
                    '    return {',
                )
                assert injected != orig
                p.write_text(injected, encoding="utf-8")

            # Mutation 10: Blank solid-white PPTX slide raises AssertionError cleanly (not ValueError)
            def mut_solid_white_pptx_slide(d: Path) -> None:
                sec_py = resolve_security_python()
                pptx_path = d / "docs" / "Zoe_Gentle_Arm_Showcase.pptx"
                code = '''
import sys
from pptx import Presentation
prs = Presentation(sys.argv[1])
slide = prs.slides[1]
for shape in list(slide.shapes):
    sp = shape._element
    sp.getparent().remove(sp)
prs.save(sys.argv[1])
'''
                subprocess.run([str(sec_py), "-c", code, str(pptx_path)], check=True)

            def check_solid_white_pptx(res: subprocess.CompletedProcess[str]) -> None:
                assert "ValueError: expected a nonnegative input" not in res.stdout, res.stdout
                assert "Blank slide PNG" in res.stdout, res.stdout

            # Mutation 11: Protocol-relative external host //unpkg.com/
            def mut_cdn_protocol_relative(d: Path) -> None:
                p = d / "index.html"
                txt = p.read_text(encoding="utf-8").replace(
                    "</body>",
                    '<script src="//unpkg.com/three.min.js"></script></body>',
                )
                p.write_text(txt, encoding="utf-8")

            # Mutation 12: Aliased `from importlib import import_module as im` in unexecuted branch
            def mut_sim_aliased_importlib(d: Path) -> None:
                p = d / "zoe_gentle_arm" / "simulator.py"
                orig = p.read_text(encoding="utf-8")
                injected = orig.replace(
                    "    return {",
                    '    if applied_tension_N > 999999:\n'
                    '        from importlib import import_module as im\n'
                    '        im("numpy")\n'
                    '    return {',
                )
                assert injected != orig
                p.write_text(injected, encoding="utf-8")

            run_mutation("open_stl_edge", mut_open_stl)
            run_mutation("a_tau_off_by_one", mut_a_tau_ge)
            run_mutation("overload_force_gt_3N", mut_overload_force)
            run_mutation("cdn_script_tag", mut_cdn_script)
            run_mutation("home_path_leak", mut_home_leak)
            run_mutation("missing_pptx_slide_flag", mut_pptx_missing_flag)
            run_mutation("markdown_in_project_root", mut_markdown_in_root)
            run_mutation("stl_mixed_inverted_shell", mut_stl_mixed_inverted_shell)
            run_mutation("sim_importlib_numpy", mut_sim_importlib_numpy)
            run_mutation("solid_white_pptx_slide", mut_solid_white_pptx_slide, check_fn=check_solid_white_pptx)
            run_mutation("cdn_protocol_relative", mut_cdn_protocol_relative)
            run_mutation("sim_aliased_importlib", mut_sim_aliased_importlib)

        # Verify temp directory completely removed
        for tp in created_tmp_paths:
            assert not tp.exists(), f"Temp directory was not removed: {tp}"
        print("[SELF-TEST] All temporary /tmp directories removed cleanly.")
        print("[SELF-TEST] ALL POSITIVE AND NEGATIVE CHECKS PASSED.")
        return 0
    finally:
        for tp in created_tmp_paths:
            if tp.exists():
                shutil.rmtree(tp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
