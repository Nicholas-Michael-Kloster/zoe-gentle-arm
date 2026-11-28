"""Pure-Python stdlib AC1009 DXF structural, parametric, and R4 framing tests."""

from __future__ import annotations

import ast
import math
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from zoe_gentle_arm.dxf_generator import DXF_LAYERS, SHEET_SPECS, generate_all_dxf
from zoe_gentle_arm.specs import CLUTCH_SPEC, PEDIATRIC_SIZES, SAFETY_METADATA

_DXF_DIR = _PROJECT_ROOT / "dxf"
_GENERATOR_PATH = _PROJECT_ROOT / "zoe_gentle_arm" / "dxf_generator.py"
_FORBIDDEN_HOME = "/home/" + "cowboy"
_FORBIDDEN_USER = "cow" + "boy"


def parse_dxf(path: Path) -> dict[str, Any]:
    raw_text = path.read_text(encoding="ascii")
    raw_text.encode("ascii")

    lines = raw_text.splitlines()
    if len(lines) % 2 != 0:
        raise AssertionError(f"{path.name}: odd number of DXF lines ({len(lines)})")

    pairs: list[tuple[int, str]] = []
    for idx in range(0, len(lines), 2):
        code = int(lines[idx].strip())
        value = lines[idx + 1]
        pairs.append((code, value))

    if pairs[-1] != (0, "EOF"):
        raise AssertionError(f"{path.name}: missing trailing (0, EOF), got {pairs[-1]}")

    header: dict[str, Any] = {}
    ltypes: set[str] = set()
    layers: dict[str, tuple[int, str]] = {}
    styles: set[str] = set()
    entities: list[dict[str, Any]] = []

    section_stack: list[str] = []
    table_stack: list[str] = []
    current_section: str | None = None
    current_table: str | None = None

    i = 0
    while i < len(pairs) - 1:
        code, val = pairs[i]
        if code == 0 and val == "SECTION":
            i += 1
            _, sec_name = pairs[i]
            section_stack.append(sec_name)
            current_section = sec_name
            i += 1
            continue
        if code == 0 and val == "ENDSEC":
            if not section_stack:
                raise AssertionError(f"{path.name}: unmatched ENDSEC")
            section_stack.pop()
            current_section = section_stack[-1] if section_stack else None
            i += 1
            continue

        if current_section == "HEADER":
            if code == 9:
                var_name = val
                i += 1
                coords: dict[int, Any] = {}
                while i < len(pairs) - 1 and pairs[i][0] not in (0, 9):
                    c, v = pairs[i]
                    coords[c] = v
                    i += 1
                if 10 in coords and 20 in coords:
                    header[var_name] = (
                        float(coords[10]),
                        float(coords[20]),
                        float(coords.get(30, 0.0)),
                    )
                elif 1 in coords:
                    header[var_name] = coords[1]
                elif 8 in coords:
                    header[var_name] = coords[8]
                elif 7 in coords:
                    header[var_name] = coords[7]
                elif 70 in coords:
                    header[var_name] = int(coords[70])
                continue
        elif current_section == "TABLES":
            if code == 0 and val == "TABLE":
                i += 1
                _, tbl_name = pairs[i]
                table_stack.append(tbl_name)
                current_table = tbl_name
                i += 1
                continue
            if code == 0 and val == "ENDTAB":
                if not table_stack:
                    raise AssertionError(f"{path.name}: unmatched ENDTAB")
                table_stack.pop()
                current_table = table_stack[-1] if table_stack else None
                i += 1
                continue
            if code == 0 and current_table == "LTYPE" and val == "LTYPE":
                i += 1
                name = ""
                while i < len(pairs) - 1 and pairs[i][0] != 0:
                    if pairs[i][0] == 2:
                        name = pairs[i][1]
                    i += 1
                ltypes.add(name)
                continue
            if code == 0 and current_table == "LAYER" and val == "LAYER":
                i += 1
                lname = ""
                color = 0
                ltype = ""
                while i < len(pairs) - 1 and pairs[i][0] != 0:
                    c, v = pairs[i]
                    if c == 2:
                        lname = v
                    elif c == 62:
                        color = int(v)
                    elif c == 6:
                        ltype = v
                    i += 1
                layers[lname] = (color, ltype)
                continue
            if code == 0 and current_table == "STYLE" and val == "STYLE":
                i += 1
                sname = ""
                while i < len(pairs) - 1 and pairs[i][0] != 0:
                    if pairs[i][0] == 2:
                        sname = pairs[i][1]
                    i += 1
                styles.add(sname)
                continue
        elif current_section == "ENTITIES":
            if code == 0:
                etype = val
                i += 1
                edata: dict[str, Any] = {"type": etype}
                while i < len(pairs) - 1 and pairs[i][0] != 0:
                    c, v = pairs[i]
                    if c == 8:
                        edata["layer"] = v
                    elif c == 1:
                        edata["text"] = v
                    elif c == 10:
                        edata["x"] = float(v)
                    elif c == 20:
                        edata["y"] = float(v)
                    elif c == 11:
                        edata["x2"] = float(v)
                    elif c == 21:
                        edata["y2"] = float(v)
                    elif c == 40:
                        edata["val40"] = float(v)
                    elif c == 50:
                        edata["val50"] = float(v)
                    elif c == 51:
                        edata["val51"] = float(v)
                    elif c == 66:
                        edata["val66"] = int(v)
                    elif c == 70:
                        edata["val70"] = int(v)
                    i += 1
                entities.append(edata)
                continue
        i += 1

    if section_stack:
        raise AssertionError(f"{path.name}: unclosed SECTIONs {section_stack}")
    if table_stack:
        raise AssertionError(f"{path.name}: unclosed TABLEs {table_stack}")

    # Validate POLYLINE -> VERTEX (>=2) -> SEQEND nesting
    poly_open = False
    vertex_count = 0
    for ent in entities:
        et = ent["type"]
        if et == "POLYLINE":
            if poly_open:
                raise AssertionError(f"{path.name}: nested POLYLINE before SEQEND")
            if ent.get("val66") != 1:
                raise AssertionError(f"{path.name}: POLYLINE missing 66=1")
            poly_open = True
            vertex_count = 0
        elif et == "VERTEX":
            if not poly_open:
                raise AssertionError(f"{path.name}: VERTEX outside POLYLINE")
            vertex_count += 1
        elif et == "SEQEND":
            if not poly_open:
                raise AssertionError(f"{path.name}: SEQEND without POLYLINE")
            if vertex_count < 2:
                raise AssertionError(f"{path.name}: POLYLINE has fewer than 2 VERTEX items")
            poly_open = False
    if poly_open:
        raise AssertionError(f"{path.name}: unclosed POLYLINE missing SEQEND")

    return {
        "header": header,
        "ltypes": ltypes,
        "layers": layers,
        "styles": styles,
        "entities": entities,
        "raw_text": raw_text,
    }


class TestAc1009DxfGenerator(unittest.TestCase):
    def test_generate_all_dxf_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_all_dxf(tmp)
            self.assertEqual(len(paths), 4)
            names = [Path(p).name for p in paths]
            self.assertEqual(names, list(SHEET_SPECS.keys()))
            for p in paths:
                fp = Path(p)
                self.assertTrue(fp.is_file())
                self.assertGreater(fp.stat().st_size, 1000)

    def test_repo_dxf_outputs_exist(self) -> None:
        for fname in SHEET_SPECS:
            target = _DXF_DIR / fname
            self.assertTrue(target.is_file(), f"Missing generated DXF {target}")
            self.assertGreater(target.stat().st_size, 1000)

    def test_ac1009_structure_header_and_layers(self) -> None:
        for fname in SHEET_SPECS:
            parsed = parse_dxf(_DXF_DIR / fname)
            hdr = parsed["header"]
            self.assertEqual(hdr.get("$ACADVER"), "AC1009")
            self.assertEqual(hdr.get("$MEASUREMENT"), 1)
            self.assertEqual(hdr.get("$INSUNITS"), 4)
            extmin = hdr["$EXTMIN"]
            extmax = hdr["$EXTMAX"]
            self.assertTrue(all(math.isfinite(v) for v in (*extmin, *extmax)))
            self.assertLess(extmin[0], extmax[0])
            self.assertLess(extmin[1], extmax[1])

            self.assertTrue({"CONTINUOUS", "DASHED", "CENTER"}.issubset(parsed["ltypes"]))
            self.assertIn("STANDARD", parsed["styles"])
            self.assertEqual(set(parsed["layers"].keys()), set(DXF_LAYERS.keys()))
            colors = {color for color, _ in parsed["layers"].values()}
            self.assertEqual(len(colors), 6)

            entity_types = {e["type"] for e in parsed["entities"]}
            self.assertNotIn("LWPOLYLINE", entity_types)

    def test_entities_orthographic_geometry_and_bounds(self) -> None:
        for fname in SHEET_SPECS:
            parsed = parse_dxf(_DXF_DIR / fname)
            ents = parsed["entities"]
            self.assertGreaterEqual(len(ents), 40)
            etypes = {e["type"] for e in ents}
            self.assertTrue({"LINE", "POLYLINE", "TEXT"}.issubset(etypes))
            self.assertTrue(bool({"CIRCLE", "ARC"} & etypes))

            min_x, min_y, _ = parsed["header"]["$EXTMIN"]
            max_x, max_y, _ = parsed["header"]["$EXTMAX"]
            tol = 1e-3
            for ent in ents:
                if ent["type"] in ("LINE", "VERTEX", "TEXT"):
                    self.assertGreaterEqual(ent["x"], min_x - tol)
                    self.assertLessEqual(ent["x"], max_x + tol)
                    self.assertGreaterEqual(ent["y"], min_y - tol)
                    self.assertLessEqual(ent["y"], max_y + tol)
                if ent["type"] == "LINE":
                    self.assertGreaterEqual(ent["x2"], min_x - tol)
                    self.assertLessEqual(ent["x2"], max_x + tol)
                    self.assertGreaterEqual(ent["y2"], min_y - tol)
                    self.assertLessEqual(ent["y2"], max_y + tol)
                if ent["type"] == "CIRCLE":
                    r = ent["val40"]
                    self.assertGreaterEqual(ent["x"] - r, min_x - tol)
                    self.assertLessEqual(ent["x"] + r, max_x + tol)
                    self.assertGreaterEqual(ent["y"] - r, min_y - tol)
                    self.assertLessEqual(ent["y"] + r, max_y + tol)
                if ent["type"] == "ARC":
                    cx, cy, r = ent["x"], ent["y"], ent["val40"]
                    s_norm = ent["val50"] % 360.0
                    e_norm = ent["val51"] % 360.0
                    sweep = (e_norm - s_norm) % 360.0
                    if sweep == 0.0 and e_norm != s_norm:
                        sweep = 360.0
                    angles = [s_norm, e_norm]
                    for cardinal in (0.0, 90.0, 180.0, 270.0):
                        if 0.0 <= ((cardinal - s_norm) % 360.0) <= sweep:
                            angles.append(cardinal)
                    for ang_deg in angles:
                        rad = math.radians(ang_deg)
                        px = cx + r * math.cos(rad)
                        py = cy + r * math.sin(rad)
                        self.assertGreaterEqual(px, min_x - tol)
                        self.assertLessEqual(px, max_x + tol)
                        self.assertGreaterEqual(py, min_y - tol)
                        self.assertLessEqual(py, max_y + tol)

    def test_growth_matrix_panel_separation_and_no_text_overlaps(self) -> None:
        def text_bbox(ent: dict[str, Any]) -> tuple[float, float, float, float]:
            x, y = ent["x"], ent["y"]
            h = ent["val40"]
            w = max(1.0, len(ent["text"])) * h * 0.72
            rot = ent.get("val50", 0.0)
            if abs(rot) < 1e-6:
                return (x, y, x + w, y + h)
            rad = math.radians(rot)
            ca, sa = math.cos(rad), math.sin(rad)
            xs, ys = [], []
            for lx, ly in ((0.0, 0.0), (w, 0.0), (w, h), (0.0, h)):
                xs.append(x + lx * ca - ly * sa)
                ys.append(y + lx * sa + ly * ca)
            return (min(xs), min(ys), max(xs), max(ys))

        for fname in SHEET_SPECS:
            parsed = parse_dxf(_DXF_DIR / fname)
            texts = [e for e in parsed["entities"] if e["type"] == "TEXT"]
            for i in range(len(texts)):
                bx0, by0, bx1, by1 = text_bbox(texts[i])
                for j in range(i + 1, len(texts)):
                    cx0, cy0, cx1, cy1 = text_bbox(texts[j])
                    overlaps = not (bx1 <= cx0 or cx1 <= bx0 or by1 <= cy0 or cy1 <= by0)
                    self.assertFalse(
                        overlaps,
                        f"{fname}: overlapping TEXT entities {texts[i]['text']!r} and {texts[j]['text']!r}",
                    )

        # Verify growth_sizing_matrix.dxf left orthographic profiles stay >= 10 mm clear of table (tx=290.0)
        matrix = parse_dxf(_DXF_DIR / "growth_sizing_matrix.dxf")
        ents = matrix["entities"]
        table_x0, table_x1 = 290.0, 506.0
        table_y0, table_y1 = 110.0, 250.0
        corridor_x_min = table_x0 - 10.0

        # Non-table profile/centerline/tendon entities (y in [95, 335], excluding sheet frame x in {0, 8, 512, 520})
        idx = 0
        while idx < len(ents):
            ent = ents[idx]
            et = ent["type"]
            if et == "POLYLINE":
                pts: list[tuple[float, float]] = []
                idx += 1
                while idx < len(ents) and ents[idx]["type"] == "VERTEX":
                    pts.append((ents[idx]["x"], ents[idx]["y"]))
                    idx += 1
                # Skip sheet borders and right-hand panels (table / detail)
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                is_frame = min(xs) <= 8.1 and max(xs) >= 511.9
                is_right_panel = min(xs) >= table_x0 - 0.1
                is_bottom_band = max(ys) <= 90.0
                if not is_frame and not is_right_panel and not is_bottom_band:
                    for vx, vy in pts:
                        self.assertLess(
                            vx,
                            corridor_x_min,
                            f"Left profile VERTEX ({vx}, {vy}) intrudes toward sizing table",
                        )
                continue
            if et == "LINE":
                x1, y1, x2, y2 = ent["x"], ent["y"], ent["x2"], ent["y2"]
                in_vertical_band = (95.0 <= y1 <= 335.0) or (95.0 <= y2 <= 335.0)
                is_right_panel = min(x1, x2) >= table_x0 - 0.1
                if in_vertical_band and not is_right_panel:
                    self.assertLess(
                        max(x1, x2),
                        corridor_x_min,
                        f"Left profile LINE ({x1},{y1})->({x2},{y2}) intrudes toward sizing table",
                    )
                    in_table = (
                        (table_x0 <= x1 <= table_x1 and table_y0 <= y1 <= table_y1)
                        or (table_x0 <= x2 <= table_x1 and table_y0 <= y2 <= table_y1)
                    )
                    self.assertFalse(in_table, f"Non-table LINE enters table bbox: {ent}")
            elif et == "CIRCLE":
                cx, cy, r = ent["x"], ent["y"], ent["val40"]
                if 95.0 <= cy <= 335.0 and cx < table_x0:
                    self.assertLess(
                        cx + r,
                        corridor_x_min,
                        f"Left profile CIRCLE ({cx},{cy},r={r}) intrudes toward sizing table",
                    )
            idx += 1

    def test_parametric_dimensions_and_tolerances(self) -> None:
        med = PEDIATRIC_SIZES["medium"]
        trans = parse_dxf(_DXF_DIR / "transradial_assembly.dxf")["raw_text"]
        self.assertIn(f"{med['forearm_length_mm']:.1f}", trans)
        self.assertIn(f"{med['liner_allowance_mm']:.1f}", trans)
        self.assertIn(f"{med['palm_width_mm']:.1f}", trans)
        self.assertIn("+/-0.2 mm", trans)
        self.assertIn(f"{CLUTCH_SPEC['min_force_N']:.1f}-{CLUTCH_SPEC['max_force_N']:.1f} N", trans)

        ae = parse_dxf(_DXF_DIR / "above_elbow_extension.dxf")["raw_text"]
        self.assertIn(f"{med['upper_cuff_length_mm']:.1f}", ae)
        self.assertIn("0-135 deg", ae)

        clutch = parse_dxf(_DXF_DIR / "passive_clutch_tendon.dxf")["raw_text"]
        self.assertIn(f"{CLUTCH_SPEC['moment_arm_mm']:.1f}", clutch)
        self.assertIn(f"{CLUTCH_SPEC['tendon_stiffness_N_per_mm']:.2f}", clutch)

        matrix = parse_dxf(_DXF_DIR / "growth_sizing_matrix.dxf")["raw_text"]
        for k in ("small", "medium", "large"):
            self.assertIn(f"{PEDIATRIC_SIZES[k]['forearm_length_mm']:.1f}", matrix)

    def test_r4_disclaimers_and_safety_metadata(self) -> None:
        for fname in SHEET_SPECS:
            parsed = parse_dxf(_DXF_DIR / fname)
            safety_texts = " ".join(
                e["text"]
                for e in parsed["entities"]
                if e["type"] == "TEXT" and e.get("layer") == "SAFETY_NOTE"
            )
            self.assertIn("PROTOTYPE", safety_texts.upper())
            self.assertIn("CPO", safety_texts)
            self.assertIn("occupational therapist", safety_texts.lower())
            self.assertIn("regulatory", safety_texts.lower())
            for k, v in SAFETY_METADATA.items():
                self.assertIn(f"{k}={v}", safety_texts)

    def test_pure_stdlib_and_no_home_leaks(self) -> None:
        allowed_roots = set(sys.stdlib_module_names) | {"zoe_gentle_arm", "__future__"}
        gen_src = _GENERATOR_PATH.read_text(encoding="utf-8")
        tree = ast.parse(gen_src, filename=str(_GENERATOR_PATH))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name.split(".")[0], allowed_roots)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                self.assertIn(node.module.split(".")[0], allowed_roots)

        self.assertNotIn(_FORBIDDEN_HOME, gen_src)
        for fname in SHEET_SPECS:
            text = (_DXF_DIR / fname).read_text(encoding="ascii")
            self.assertNotIn(_FORBIDDEN_HOME, text)
            self.assertNotIn(_FORBIDDEN_USER, text.lower())


if __name__ == "__main__":
    unittest.main()
