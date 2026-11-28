"""
Pure-stdlib deterministic CAD, STL, SCAD, DXF, and PNG integrity tests for zoe-gentle-arm (M2).

OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY
(medical_device_cleared=False, clinical_action_authorized=False, cure_claim=False,
sentience_claimed=False, executed=False, tokens_used=0).
"""

from __future__ import annotations

from collections import Counter
import json
import math
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from zoe_gentle_arm.specs import CLUTCH_SPEC, PEDIATRIC_SIZES, SAFETY_METADATA  # noqa: E402

_LEAK_TOKEN = "/" + "home" + "/" + "cow" + "boy"
_USER_TOKEN = "cow" + "boy"
_LEAK_RE = re.compile(re.escape(_LEAK_TOKEN) + r"|\b" + re.escape(_USER_TOKEN) + r"\b", re.IGNORECASE)

EXPECTED_STL_FILES = (
    "forearm_socket_M.stl",
    "washable_liner_spacer_M.stl",
    "passive_clutch_assembly.stl",
    "compliant_palm_M.stl",
    "pinch_free_fingers_M.stl",
    "transradial_assembly_S.stl",
    "transradial_assembly_M.stl",
    "transradial_assembly_L.stl",
    "upper_arm_cuff_M.stl",
    "hinged_elbow_joint_M.stl",
    "humeral_growth_rail_M.stl",
    "full_arm_assembly_M.stl",
)

EXPECTED_SCAD_FILES = (
    "params.scad",
    "transradial_socket.scad",
    "compliant_hand.scad",
    "passive_clutch.scad",
    "above_elbow_extension.scad",
    "full_arm_assembly.scad",
)

EXPECTED_DXF_FILES = (
    "transradial_assembly.dxf",
    "above_elbow_extension.dxf",
    "passive_clutch_tendon.dxf",
    "growth_sizing_matrix.dxf",
)

EXPECTED_PNG_FILES = (
    "transradial_assembly_preview.png",
    "full_arm_assembly_preview.png",
    "passive_clutch_preview.png",
    "pediatric_growth_sizes_preview.png",
    "dxf_transradial_preview.png",
    "dxf_above_elbow_preview.png",
    "dxf_clutch_preview.png",
    "dxf_growth_matrix_preview.png",
)


def _scan_scad_syntax(text: str) -> tuple[str, list[str]]:
    errors: list[str] = []
    out_chars: list[str] = []
    stack: list[tuple[str, int, int]] = []
    matching = {"}": "{", ")": "(", "]": "["}
    state = "NORMAL"
    line = 1
    col = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if state == "NORMAL":
            if ch == "/" and nxt == "/":
                state = "LINE_COMMENT"
                i += 2
                col += 2
                continue
            if ch == "/" and nxt == "*":
                state = "BLOCK_COMMENT"
                i += 2
                col += 2
                continue
            if ch == '"':
                state = "STRING"
                out_chars.append(" ")
                i += 1
                col += 1
                continue
            if ch in "{([":
                stack.append((ch, line, col + 1))
            elif ch in "})]":
                if not stack or stack[-1][0] != matching[ch]:
                    errors.append(f"Unmatched '{ch}' at {line}:{col + 1}")
                else:
                    stack.pop()
            out_chars.append(ch)
        elif state == "LINE_COMMENT":
            if ch == "\n":
                state = "NORMAL"
                out_chars.append("\n")
        elif state == "BLOCK_COMMENT":
            if ch == "*" and nxt == "/":
                state = "NORMAL"
                i += 2
                col += 2
                continue
            if ch == "\n":
                out_chars.append("\n")
        elif state == "STRING":
            if ch == "\\" and i + 1 < n:
                i += 2
                col += 2
                continue
            if ch == '"':
                state = "NORMAL"
        if ch == "\n":
            line += 1
            col = 0
        else:
            col += 1
        i += 1
    if state == "BLOCK_COMMENT":
        errors.append("Unclosed block comment")
    elif state == "STRING":
        errors.append("Unclosed string literal")
    for opener, oline, ocol in stack:
        errors.append(f"Unclosed '{opener}' at {oline}:{ocol}")
    return "".join(out_chars), errors


def _audit_binary_stl_stdlib(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    if len(data) < 84 + 50 or len(data) >= 50 * 1024 * 1024:
        raise AssertionError(f"{path.name}: invalid STL byte size {len(data)}")
    header = data[:80]
    if header.lstrip().lower().startswith(b"solid"):
        raise AssertionError(f"{path.name}: header must not start with 'solid'")
    if _LEAK_RE.search(data.decode("latin-1", errors="ignore")):
        raise AssertionError(f"{path.name}: leak detected in binary STL")

    tri_count = struct.unpack("<I", data[80:84])[0]
    if len(data) != 84 + 50 * tri_count:
        raise AssertionError(f"{path.name}: size mismatch for {tri_count} triangles")

    dir_edges: Counter[tuple[tuple[float, float, float], tuple[float, float, float]]] = Counter()
    undir_edges: Counter[tuple[tuple[float, float, float], tuple[float, float, float]]] = Counter()
    signed_vol = 0.0
    degenerate = 0
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []

    def _canon(x: float, y: float, z: float) -> tuple[float, float, float]:
        return (0.0 if x == 0.0 else x, 0.0 if y == 0.0 else y, 0.0 if z == 0.0 else z)

    for rec in struct.iter_unpack("<12fH", data[84:]):
        if not all(math.isfinite(val) for val in rec[:12]):
            raise AssertionError(f"{path.name}: non-finite float in STL")
        v0 = _canon(rec[3], rec[4], rec[5])
        v1 = _canon(rec[6], rec[7], rec[8])
        v2 = _canon(rec[9], rec[10], rec[11])
        xs.extend((v0[0], v1[0], v2[0]))
        ys.extend((v0[1], v1[1], v2[1]))
        zs.extend((v0[2], v1[2], v2[2]))
        if v0 == v1 or v1 == v2 or v2 == v0:
            degenerate += 1
            continue
        e1 = (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])
        e2 = (v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2])
        cx = e1[1] * e2[2] - e1[2] * e2[1]
        cy = e1[2] * e2[0] - e1[0] * e2[2]
        cz = e1[0] * e2[1] - e1[1] * e2[0]
        if math.sqrt(cx * cx + cy * cy + cz * cz) <= 1e-10:
            degenerate += 1
        signed_vol += (
            v0[0] * (v1[1] * v2[2] - v1[2] * v2[1])
            + v0[1] * (v1[2] * v2[0] - v1[0] * v2[2])
            + v0[2] * (v1[0] * v2[1] - v1[1] * v2[0])
        ) / 6.0
        for a, b in ((v0, v1), (v1, v2), (v2, v0)):
            dir_edges[(a, b)] += 1
            undir_edges[(a, b) if a < b else (b, a)] += 1

    open_edges = sum(1 for c in undir_edges.values() if c == 1)
    non_manifold = sum(1 for c in undir_edges.values() if c > 2) + sum(1 for c in dir_edges.values() if c > 1)
    dims = (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
    return {
        "triangles": tri_count,
        "degenerate": degenerate,
        "open_edges": open_edges,
        "non_manifold_edges": non_manifold,
        "signed_volume_mm3": signed_vol,
        "max_dim_mm": max(dims),
    }


def _inspect_png_stdlib(path: Path) -> tuple[int, int, float]:
    raw = path.read_bytes()
    if len(raw) <= 10 * 1024 or len(raw) >= 50 * 1024 * 1024:
        raise AssertionError(f"{path.name}: unexpected PNG byte size {len(raw)}")
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AssertionError(f"{path.name}: missing PNG magic signature")
    if _LEAK_RE.search(raw.decode("latin-1", errors="ignore")):
        raise AssertionError(f"{path.name}: raw leak detected in PNG")

    width = height = 0
    idat_parts: list[bytes] = []
    pos = 8
    while pos + 12 <= len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        ctype = raw[pos + 4 : pos + 8]
        cdata = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height = struct.unpack(">II", cdata[:8])
        elif ctype == b"IDAT":
            idat_parts.append(cdata)
        elif ctype in (b"tEXt", b"iTXt"):
            if _LEAK_RE.search(cdata.decode("latin-1", errors="ignore")):
                raise AssertionError(f"{path.name}: leak in {ctype!r} chunk")
        elif ctype == b"zTXt":
            nul = cdata.find(b"\x00")
            if nul != -1 and nul + 2 <= len(cdata):
                txt = zlib.decompress(cdata[nul + 2 :]).decode("latin-1", errors="ignore")
                if _LEAK_RE.search(txt):
                    raise AssertionError(f"{path.name}: leak in zTXt chunk")
        if ctype == b"IEND":
            break

    decomp = zlib.decompress(b"".join(idat_parts))
    sample = list(decomp[:: max(1, len(decomp) // 4000)])
    stdev = statistics.pstdev(sample) if len(sample) >= 2 else 0.0
    return width, height, stdev


class TestStlIntegrity(unittest.TestCase):
    def test_all_12_stl_files_watertight_manifold_and_framed(self) -> None:
        stl_dir = _REPO_ROOT / "cad" / "stl"
        present = {p.name for p in stl_dir.glob("*.stl")}
        self.assertEqual(set(EXPECTED_STL_FILES), present)
        for name in EXPECTED_STL_FILES:
            st = _audit_binary_stl_stdlib(stl_dir / name)
            self.assertEqual(st["open_edges"], 0, name)
            self.assertEqual(st["non_manifold_edges"], 0, name)
            self.assertEqual(st["degenerate"], 0, name)
            self.assertGreater(st["signed_volume_mm3"], 0.0, name)

    def test_pediatric_sizing_monotonicity_and_full_arm_extent(self) -> None:
        stl_dir = _REPO_ROOT / "cad" / "stl"
        s_st = _audit_binary_stl_stdlib(stl_dir / "transradial_assembly_S.stl")
        m_st = _audit_binary_stl_stdlib(stl_dir / "transradial_assembly_M.stl")
        l_st = _audit_binary_stl_stdlib(stl_dir / "transradial_assembly_L.stl")
        f_st = _audit_binary_stl_stdlib(stl_dir / "full_arm_assembly_M.stl")

        self.assertLess(s_st["signed_volume_mm3"], m_st["signed_volume_mm3"])
        self.assertLess(m_st["signed_volume_mm3"], l_st["signed_volume_mm3"])
        self.assertLess(s_st["max_dim_mm"], m_st["max_dim_mm"])
        self.assertLess(m_st["max_dim_mm"], l_st["max_dim_mm"])
        self.assertGreater(f_st["max_dim_mm"], m_st["max_dim_mm"])


class TestScadIntegrity(unittest.TestCase):
    def test_all_6_scad_files_valid_and_aligned_with_specs(self) -> None:
        scad_dir = _REPO_ROOT / "cad" / "scad"
        present = {p.name for p in scad_dir.glob("*.scad")}
        self.assertEqual(set(EXPECTED_SCAD_FILES), present)

        for name in EXPECTED_SCAD_FILES:
            raw = (scad_dir / name).read_text(encoding="utf-8")
            self.assertIsNone(_LEAK_RE.search(raw), name)
            code, errs = _scan_scad_syntax(raw)
            self.assertEqual(errs, [], f"{name}: {errs}")
            low = raw.lower()
            for term in ("educational", "research", "prototype", "occupational therapist", "regulatory"):
                self.assertIn(term, low, name)
            for k, v in SAFETY_METADATA.items():
                self.assertRegex(raw, rf"(?i)\b{re.escape(k)}\s*=\s*{re.escape(str(v).lower())}\b", name)
            if name != "params.scad":
                self.assertIn("params.scad", code, name)
                self.assertRegex(code, r"\bmodule\s+[A-Za-z_][A-Za-z0-9_]*\s*\(", name)

        params_txt = (scad_dir / "params.scad").read_text(encoding="utf-8")
        for sz in PEDIATRIC_SIZES.values():
            self.assertIn(str(sz["forearm_length_mm"]), params_txt)
            self.assertIn(str(sz["liner_allowance_mm"]), params_txt)
        self.assertIn(str(CLUTCH_SPEC["nominal_force_N"]), params_txt)
        self.assertIn(str(CLUTCH_SPEC["detent_cam_radius_mm"]), params_txt)

    def test_scad_scanner_handles_comments_strings_and_errors(self) -> None:
        good_scad = '''
        // unmatched { ( [ inside line comment
        /* block comment with [ { ( unmatched */
        label = "string with { ( [ and escaped \\" quote";
        module demo_part(r=10.0) {
            translate([1, 2, 3]) cylinder(r=r, h=5);
        }
        '''
        _, errs = _scan_scad_syntax(good_scad)
        self.assertEqual(errs, [])

        for bad in ("module broken() { cube([1, 2, 3]);", "/* unclosed\nmodule x() {}", 'x = "unterminated;'):
            _, b_errs = _scan_scad_syntax(bad)
            self.assertTrue(len(b_errs) > 0)


class TestDxfIntegrity(unittest.TestCase):
    def test_all_4_dxf_files_present_ascii_and_clean(self) -> None:
        dxf_dir = _REPO_ROOT / "dxf"
        for name in EXPECTED_DXF_FILES:
            raw = (dxf_dir / name).read_bytes()
            self.assertIsNone(_LEAK_RE.search(raw.decode("latin-1", errors="ignore")), name)
            txt = raw.decode("ascii")
            self.assertTrue(txt.strip().endswith("EOF"), name)


class TestPngPreviewsIntegrity(unittest.TestCase):
    def test_all_8_png_previews_crisp_nonblank_and_clean(self) -> None:
        prev_dir = _REPO_ROOT / "cad" / "previews"
        present = {p.name for p in prev_dir.glob("*.png")}
        self.assertEqual(set(EXPECTED_PNG_FILES), present)

        for name in EXPECTED_PNG_FILES:
            w, h, stdev = _inspect_png_stdlib(prev_dir / name)
            self.assertGreaterEqual(w, 1000, name)
            self.assertGreaterEqual(h, 700, name)
            self.assertGreater(stdev, 5.0, name)


class TestVerifyCadCli(unittest.TestCase):
    def test_verify_only_and_json_cli(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-I", str(_SCRIPTS_DIR / "verify_cad.py"), "--verify-only", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIsNone(_LEAK_RE.search(proc.stdout))
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["stl"]["ok"])
        self.assertTrue(payload["scad"]["ok"])
        self.assertTrue(payload["dxf"]["ok"])
        self.assertEqual(payload["safety_metadata"], SAFETY_METADATA)

    def test_temp_repo_render_and_negative_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            shutil.copytree(_REPO_ROOT / "cad", tmp_root / "cad")
            shutil.copytree(_REPO_ROOT / "dxf", tmp_root / "dxf")
            shutil.copytree(_REPO_ROOT / "zoe_gentle_arm", tmp_root / "zoe_gentle_arm")
            shutil.rmtree(tmp_root / "cad" / "previews")

            proc_render = subprocess.run(
                [sys.executable, "-I", str(_SCRIPTS_DIR / "verify_cad.py"), "--render-previews", "--repo-root", str(tmp_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_render.returncode, 0, proc_render.stdout + proc_render.stderr)
            for name in EXPECTED_PNG_FILES:
                self.assertTrue((tmp_root / "cad" / "previews" / name).is_file())

            proc_default = subprocess.run(
                [sys.executable, "-I", str(_SCRIPTS_DIR / "verify_cad.py"), "--repo-root", str(tmp_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_default.returncode, 0, proc_default.stdout + proc_default.stderr)

            # Negative 1: Drop 1 triangle from STL -> fail
            stl_path = tmp_root / "cad" / "stl" / "compliant_palm_M.stl"
            orig_stl = stl_path.read_bytes()
            tri_count = struct.unpack("<I", orig_stl[80:84])[0]
            stl_path.write_bytes(orig_stl[:80] + struct.pack("<I", tri_count - 1) + orig_stl[84:-50])
            neg1 = subprocess.run(
                [sys.executable, "-I", str(_SCRIPTS_DIR / "verify_cad.py"), "--verify-only", "--repo-root", str(tmp_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(neg1.returncode, 0)
            stl_path.write_bytes(orig_stl)

            # Negative 2: Inject unmatched '{' into SCAD -> fail
            scad_path = tmp_root / "cad" / "scad" / "passive_clutch.scad"
            orig_scad = scad_path.read_text(encoding="utf-8")
            scad_path.write_text(orig_scad + "\nmodule broken_unclosed() {\n", encoding="utf-8")
            neg2 = subprocess.run(
                [sys.executable, "-I", str(_SCRIPTS_DIR / "verify_cad.py"), "--verify-only", "--repo-root", str(tmp_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(neg2.returncode, 0)

            # Negative 3: Inject path leak into SCAD -> fail
            scad_path.write_text(orig_scad + f"\n// {_LEAK_TOKEN}/leak\n", encoding="utf-8")
            neg3 = subprocess.run(
                [sys.executable, "-I", str(_SCRIPTS_DIR / "verify_cad.py"), "--verify-only", "--repo-root", str(tmp_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(neg3.returncode, 0)


class TestWorkspaceInvariants(unittest.TestCase):
    def test_zero_markdown_and_zero_path_leaks_in_m2_files(self) -> None:
        md_files = list(_REPO_ROOT.rglob("*.md"))
        self.assertEqual(md_files, [])

        m2_files = (
            list((_REPO_ROOT / "cad" / "scad").glob("*.scad"))
            + [_SCRIPTS_DIR / "generate_cad_stl.py", _SCRIPTS_DIR / "verify_cad.py", Path(__file__).resolve()]
        )
        for path in m2_files:
            txt = path.read_text(encoding="utf-8")
            self.assertIsNone(_LEAK_RE.search(txt), f"Leak found in {path.name}")


if __name__ == "__main__":
    unittest.main()
