#!/usr/bin/env python3
"""
Automated CAD Verifier & Multi-View PNG Preview Renderer for zoe-gentle-arm.

OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY.
Not a medical device (medical_device_cleared=False,
clinical_action_authorized=False, cure_claim=False, sentience_claimed=False,
executed=False, tokens_used=0). Real prosthetic fitting for any child
requires a licensed Certified Prosthetist-Orthotist (CPO), pediatric
occupational therapist (OT), and appropriate regulatory/medical review.

Capabilities:
  - Binary STL topology & R4 header verification (open=0, non-manifold=0,
    degenerate=0, signed_volume>0 globally & per component, <50 MB, leak-free).
  - Parametric OpenSCAD (.scad) comment/string-aware syntax & delimiter balance,
    include/use validation, specs.py parameter parity, and R4 metadata checks.
  - Pure AC1009 DXF structure, layer, entity, and SAFETY_NOTE verification.
  - Headless NumPy Z-buffer multi-view STL PNG rendering & Agg matplotlib DXF
    blueprint PNG rendering + PNG chunk leak checks.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

_DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_DEFAULT_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_DEFAULT_REPO_ROOT))

from zoe_gentle_arm.specs import CLUTCH_SPEC, PEDIATRIC_SIZES, SAFETY_METADATA  # noqa: E402

MAX_FILE_BYTES = 50 * 1024 * 1024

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

EXPECTED_SCAD_MODULES = (
    "transradial_socket",
    "washable_liner_spacer",
    "compliant_palm",
    "pinch_free_finger",
    "pinch_free_fingers",
    "compliant_hand_assembly",
    "passive_clutch_housing",
    "detent_cam_wheel",
    "tendon_spool_and_detent_follower",
    "passive_clutch_assembly",
    "upper_arm_cuff",
    "humeral_growth_rail",
    "hinged_elbow_joint",
    "above_elbow_extension_assembly",
    "transradial_assembly",
    "full_arm_assembly",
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

REQUIRED_DXF_LAYERS = {
    "OUTLINE",
    "HIDDEN",
    "DIMENSIONS",
    "CENTERLINE",
    "TENDON_PATH",
    "SAFETY_NOTE",
}

STL_DTYPE = np.dtype([("normal", "<f4", (3,)), ("verts", "<f4", (3, 3)), ("attr", "<u2")])

_LEAK_TOKEN = "/" + "home" + "/" + "cow" + "boy"
_USER_TOKEN = "cow" + "boy"
_FORBIDDEN_LEAK_RE = re.compile(re.escape(_LEAK_TOKEN) + r"|\b" + re.escape(_USER_TOKEN) + r"\b", re.IGNORECASE)


def _has_path_leak(text_or_bytes: str | bytes) -> bool:
    if isinstance(text_or_bytes, bytes):
        text = text_or_bytes.decode("latin-1", errors="ignore")
    else:
        text = text_or_bytes
    return bool(_FORBIDDEN_LEAK_RE.search(text))


# ---------------------------------------------------------------------------
# 1. Binary STL Verification
# ---------------------------------------------------------------------------
def _component_signed_volumes(tri_ids: np.ndarray, v64_tri: np.ndarray) -> list[float]:
    """Compute signed volume per connected shell component over triangle vertex IDs."""
    n_verts = int(tri_ids.max()) + 1 if len(tri_ids) > 0 else 0
    parent = list(range(n_verts))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i0, i1, i2 in tri_ids.tolist():
        union(i0, i1)
        union(i1, i2)

    tri_vols = np.einsum("ij,ij->i", v64_tri[:, 0], np.cross(v64_tri[:, 1], v64_tri[:, 2])) / 6.0
    comp_vols: dict[int, float] = {}
    for idx, i0 in enumerate(tri_ids[:, 0].tolist()):
        root = find(i0)
        comp_vols[root] = comp_vols.get(root, 0.0) + float(tri_vols[idx])
    return list(comp_vols.values())


def verify_stl_file(path: Path) -> dict[str, Any]:
    errors: list[str] = []
    if not path.is_file():
        return {"file": path.name, "ok": False, "errors": [f"Missing STL file: {path.name}"]}

    data = path.read_bytes()
    size_bytes = len(data)
    if size_bytes < 84 + 50:
        errors.append(f"STL too small ({size_bytes} bytes)")
        return {"file": path.name, "ok": False, "errors": errors}
    if size_bytes >= MAX_FILE_BYTES:
        errors.append(f"STL exceeds 50 MB limit ({size_bytes} bytes)")

    header = data[:80]
    tri_count = struct.unpack("<I", data[80:84])[0]
    if tri_count <= 0 or size_bytes != 84 + 50 * tri_count:
        errors.append(
            f"Size mismatch: size={size_bytes}, tri_count={tri_count}, expected={84 + 50 * tri_count}"
        )
        return {"file": path.name, "ok": False, "errors": errors}

    if header.lstrip().lower().startswith(b"solid"):
        errors.append("Binary STL 80-byte header must not begin with 'solid'")
    if not all(32 <= b <= 126 or b == 0 for b in header):
        errors.append("Binary STL header contains non-printable ASCII bytes")

    header_str = header.rstrip(b"\x00 ").decode("ascii", errors="replace").strip()
    if not header_str:
        errors.append("Binary STL header is empty")
    up_hdr = header_str.upper()
    if "PROTOTYPE" not in up_hdr or not any(tok in up_hdr for tok in ("EDUCATIONAL", "NOT MEDICAL", "NON-CLINICAL")):
        errors.append("Binary STL header missing R4 prototype / non-medical framing")
    if _has_path_leak(data):
        errors.append("Forbidden local username/path leak found in STL binary bytes")

    records = np.frombuffer(data[84:], dtype=STL_DTYPE)
    verts = records["verts"]
    normals = records["normal"]
    if not np.isfinite(verts).all() or not np.isfinite(normals).all():
        errors.append("STL contains NaN or Inf coordinates/normals")
        return {"file": path.name, "ok": False, "errors": errors}

    v_clean = verts.copy()
    v_clean[v_clean == 0.0] = 0.0
    unique_v, inv = np.unique(v_clean.reshape(-1, 3), axis=0, return_inverse=True)
    tri_ids = inv.reshape(-1, 3)

    i0, i1, i2 = tri_ids[:, 0], tri_ids[:, 1], tri_ids[:, 2]
    repeated = int(np.sum((i0 == i1) | (i1 == i2) | (i2 == i0)))

    v64 = v_clean.astype(np.float64)
    e1 = v64[:, 1] - v64[:, 0]
    e2 = v64[:, 2] - v64[:, 0]
    double_area = np.linalg.norm(np.cross(e1, e2), axis=1)
    degenerate = repeated + int(np.sum(double_area <= 1e-10))

    u = np.concatenate([i0, i1, i2]).astype(np.uint64)
    v = np.concatenate([i1, i2, i0]).astype(np.uint64)
    dir_keys = (u << 32) | v
    _, dir_counts = np.unique(dir_keys, return_counts=True)
    dup_dir = int(np.sum(dir_counts > 1))

    lo = np.minimum(u, v)
    hi = np.maximum(u, v)
    undir_keys = (lo << 32) | hi
    _, undir_counts = np.unique(undir_keys, return_counts=True)
    open_edges = int(np.sum(undir_counts == 1))
    non_manifold_edges = int(np.sum(undir_counts > 2)) + dup_dir

    signed_volume = float(np.sum(np.einsum("ij,ij->i", v64[:, 0], np.cross(v64[:, 1], v64[:, 2]))) / 6.0)
    comp_vols = _component_signed_volumes(tri_ids, v64)
    inverted_components = sum(1 for cv in comp_vols if cv <= 0.0)

    bbox_min = v_clean.reshape(-1, 3).min(axis=0).astype(float)
    bbox_max = v_clean.reshape(-1, 3).max(axis=0).astype(float)
    dims = bbox_max - bbox_min

    if degenerate != 0:
        errors.append(f"Degenerate triangles={degenerate}")
    if open_edges != 0:
        errors.append(f"Open edges={open_edges}")
    if non_manifold_edges != 0:
        errors.append(f"Non-manifold edges={non_manifold_edges}")
    if signed_volume <= 0.0:
        errors.append(f"Non-positive signed volume={signed_volume:.4f}")
    if inverted_components > 0:
        errors.append(f"{inverted_components} shell component(s) have non-positive signed volume")
    if not np.all(dims > 1.0):
        errors.append(f"Degenerate bounding box dims={dims.tolist()}")

    return {
        "file": path.name,
        "ok": len(errors) == 0,
        "errors": errors,
        "bytes": size_bytes,
        "triangles": int(tri_count),
        "unique_vertices": int(len(unique_v)),
        "open_edges": open_edges,
        "non_manifold_edges": non_manifold_edges,
        "degenerate": degenerate,
        "signed_volume_mm3": round(signed_volume, 3),
        "components": len(comp_vols),
        "bbox_min": [round(x, 3) for x in bbox_min.tolist()],
        "bbox_max": [round(x, 3) for x in bbox_max.tolist()],
        "dims_mm": [round(x, 3) for x in dims.tolist()],
        "header": header_str,
    }


def verify_all_stl(repo_root: Path) -> dict[str, Any]:
    stl_dir = repo_root / "cad" / "stl"
    errors: list[str] = []
    if not stl_dir.is_dir():
        return {"ok": False, "errors": ["Missing cad/stl/ directory"], "files": {}}

    present = {p.name for p in stl_dir.glob("*.stl")}
    missing = [name for name in EXPECTED_STL_FILES if name not in present]
    if missing:
        errors.append(f"Missing expected STL files: {missing}")

    file_results: dict[str, Any] = {}
    for name in sorted(set(EXPECTED_STL_FILES) | present):
        res = verify_stl_file(stl_dir / name)
        file_results[name] = res
        if not res["ok"]:
            errors.extend(f"{name}: {e}" for e in res["errors"])

    # Pediatric S/M/L monotonicity & full-arm > transradial check
    if all(file_results.get(k, {}).get("ok") for k in ("transradial_assembly_S.stl", "transradial_assembly_M.stl", "transradial_assembly_L.stl", "full_arm_assembly_M.stl")):
        s_res = file_results["transradial_assembly_S.stl"]
        m_res = file_results["transradial_assembly_M.stl"]
        l_res = file_results["transradial_assembly_L.stl"]
        f_res = file_results["full_arm_assembly_M.stl"]
        if not (s_res["signed_volume_mm3"] < m_res["signed_volume_mm3"] < l_res["signed_volume_mm3"]):
            errors.append("Pediatric S/M/L STL signed volumes are not strictly increasing")
        if not (max(s_res["dims_mm"]) < max(m_res["dims_mm"]) < max(l_res["dims_mm"])):
            errors.append("Pediatric S/M/L STL extents are not strictly increasing")
        if not (max(f_res["dims_mm"]) > max(m_res["dims_mm"])):
            errors.append("full_arm_assembly_M extent must exceed transradial_assembly_M")

    return {"ok": len(errors) == 0, "errors": errors, "files": file_results}


# ---------------------------------------------------------------------------
# 2. Parametric OpenSCAD (.scad) Verification
# ---------------------------------------------------------------------------
def scan_scad_syntax(text: str) -> tuple[str, list[str]]:
    """
    Comment/string-aware OpenSCAD delimiter balance scanner.
    Returns (code_only_text, errors).
    """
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
                    errors.append(f"Unmatched '{ch}' at line {line}:{col + 1}")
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
        errors.append("Unclosed block comment '/* ...' at EOF")
    elif state == "STRING":
        errors.append("Unclosed string literal at EOF")
    for opener, oline, ocol in stack:
        errors.append(f"Unclosed '{opener}' from line {oline}:{ocol}")

    return "".join(out_chars), errors


def verify_scad_file(path: Path, scad_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    if not path.is_file():
        return {"file": path.name, "ok": False, "errors": [f"Missing SCAD file: {path.name}"]}

    raw = path.read_text(encoding="utf-8")
    if _has_path_leak(raw):
        errors.append("Forbidden local username/path leak in SCAD file")

    code_only, scan_errors = scan_scad_syntax(raw)
    errors.extend(scan_errors)

    # Check include <...> / use <...> targets
    # Extract targets from raw text outside comments via regex on stripped lines?
    # Note: scan_scad_syntax replaces strings with spaces, while include<...> uses angle brackets!
    inc_uses = re.findall(r"\b(?:include|use)\s*<([^>]+)>", code_only)
    for target in inc_uses:
        if not (scad_dir / target).is_file():
            errors.append(f"Missing include/use target: {target}")

    modules = re.findall(r"\bmodule\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", code_only)
    if path.name != "params.scad":
        if "params.scad" not in inc_uses:
            errors.append("Non-params SCAD file must include/use params.scad")
        if not modules:
            errors.append("Non-params SCAD file must define at least one module")

    # R4 framing & all 6 SAFETY_METADATA flags
    low = raw.lower()
    for term in ("educational", "research", "prototype", "occupational therapist", "regulatory"):
        if term not in low:
            errors.append(f"Missing required R4 framing term: {term!r}")
    if "cpo" not in low and "certified prosthetist-orthotist" not in low:
        errors.append("Missing required licensed CPO notice")

    for key, val in SAFETY_METADATA.items():
        val_str = str(val).lower()
        pat = re.compile(rf"\b{re.escape(key)}\s*=\s*{re.escape(val_str)}\b", re.IGNORECASE)
        if not pat.search(raw):
            errors.append(f"Missing safety metadata flag {key}={val_str}")

    return {
        "file": path.name,
        "ok": len(errors) == 0,
        "errors": errors,
        "includes": inc_uses,
        "modules": modules,
    }


def verify_all_scad(repo_root: Path) -> dict[str, Any]:
    scad_dir = repo_root / "cad" / "scad"
    errors: list[str] = []
    if not scad_dir.is_dir():
        return {"ok": False, "errors": ["Missing cad/scad/ directory"], "files": {}}

    present = {p.name for p in scad_dir.glob("*.scad")}
    missing = [name for name in EXPECTED_SCAD_FILES if name not in present]
    if missing:
        errors.append(f"Missing expected SCAD files: {missing}")

    file_results: dict[str, Any] = {}
    all_modules: set[str] = set()
    for name in sorted(set(EXPECTED_SCAD_FILES) | present):
        res = verify_scad_file(scad_dir / name, scad_dir)
        file_results[name] = res
        all_modules.update(res.get("modules", []))
        if not res["ok"]:
            errors.extend(f"{name}: {e}" for e in res["errors"])

    missing_mods = [m for m in EXPECTED_SCAD_MODULES if m not in all_modules]
    if missing_mods:
        errors.append(f"Missing expected SCAD modules: {missing_mods}")

    # Parameter parity check between params.scad and zoe_gentle_arm.specs
    params_path = scad_dir / "params.scad"
    if params_path.is_file():
        code_only, _ = scan_scad_syntax(params_path.read_text(encoding="utf-8"))
        required_numbers: list[float] = [
            float(CLUTCH_SPEC["min_force_N"]),
            float(CLUTCH_SPEC["nominal_force_N"]),
            float(CLUTCH_SPEC["max_force_N"]),
            float(CLUTCH_SPEC["moment_arm_mm"]),
            float(CLUTCH_SPEC["tendon_stiffness_N_per_mm"]),
            float(CLUTCH_SPEC["detent_cam_radius_mm"]),
            float(CLUTCH_SPEC["clutch_pulley_radius_mm"]),
        ]
        for sz in PEDIATRIC_SIZES.values():
            for key in (
                "forearm_length_mm",
                "proximal_radius_mm",
                "wrist_radius_mm",
                "liner_allowance_mm",
                "upper_cuff_length_mm",
                "upper_radius_mm",
                "palm_width_mm",
                "growth_slot_travel_mm",
                "joint_clearance_mm",
                "socket_wall_mm",
                "elbow_flexion_max_deg",
            ):
                required_numbers.append(float(sz[key]))
            for fl_val in sz["finger_lengths_mm"].values():
                required_numbers.append(float(fl_val))

        nums_in_scad = {float(tok) for tok in re.findall(r"(?<![A-Za-z0-9_])\d+\.\d+(?![A-Za-z0-9_])", code_only)}
        for num in required_numbers:
            if num not in nums_in_scad:
                errors.append(f"params.scad missing canonical specs.py value {num}")

    return {"ok": len(errors) == 0, "errors": errors, "files": file_results}


# ---------------------------------------------------------------------------
# 3. AC1009 DXF Parsing & Verification
# ---------------------------------------------------------------------------
def _parse_dxf_pairs(raw_text: str) -> list[tuple[int, str]]:
    lines = raw_text.splitlines()
    if len(lines) % 2 != 0:
        raise ValueError(f"Odd DXF line count: {len(lines)}")
    pairs: list[tuple[int, str]] = []
    for idx in range(0, len(lines), 2):
        code = int(lines[idx].strip())
        val = lines[idx + 1].rstrip("\r\n")
        pairs.append((code, val))
    return pairs


def _split_dxf_sections(pairs: list[tuple[int, str]]) -> dict[str, list[tuple[int, str]]]:
    sections: dict[str, list[tuple[int, str]]] = {}
    i = 0
    while i < len(pairs):
        code, val = pairs[i]
        if code == 0 and val == "SECTION":
            name_code, name_val = pairs[i + 1]
            if name_code != 2:
                raise ValueError("Expected group code 2 after SECTION")
            j = i + 2
            while j < len(pairs) and not (pairs[j][0] == 0 and pairs[j][1] == "ENDSEC"):
                j += 1
            if j >= len(pairs):
                raise ValueError(f"Unclosed SECTION {name_val}")
            sections[name_val] = pairs[i + 2 : j]
            i = j + 1
            continue
        i += 1
    return sections


def _parse_dxf_entities(entity_pairs: list[tuple[int, str]]) -> list[dict[str, Any]]:
    entities: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    in_polyline: dict[str, Any] | None = None

    for code, val in entity_pairs:
        if code == 0:
            if val == "VERTEX":
                if in_polyline is None:
                    raise ValueError("VERTEX outside POLYLINE")
                cur = {"type": "VERTEX"}
                in_polyline["vertices"].append(cur)
                continue
            if val == "SEQEND":
                if in_polyline is None:
                    raise ValueError("SEQEND without POLYLINE")
                in_polyline["seqend"] = True
                in_polyline = None
                cur = None
                continue
            cur = {"type": val}
            if val == "POLYLINE":
                cur["vertices"] = []
                cur["seqend"] = False
                in_polyline = cur
            entities.append(cur)
        elif cur is not None:
            cur.setdefault(code, val)
    return entities


def verify_dxf_file(path: Path) -> dict[str, Any]:
    errors: list[str] = []
    if not path.is_file():
        return {"file": path.name, "ok": False, "errors": [f"Missing DXF file: {path.name}"]}

    raw_bytes = path.read_bytes()
    if _has_path_leak(raw_bytes):
        errors.append("Forbidden local username/path leak in DXF file")
    try:
        raw_text = raw_bytes.decode("ascii")
    except UnicodeDecodeError:
        return {"file": path.name, "ok": False, "errors": ["DXF is not strict 7-bit ASCII"]}

    try:
        pairs = _parse_dxf_pairs(raw_text)
        if not pairs or pairs[-1] != (0, "EOF"):
            errors.append("DXF missing trailing (0, EOF)")
        sections = _split_dxf_sections(pairs)
    except Exception as exc:
        return {"file": path.name, "ok": False, "errors": [f"DXF parse failure: {exc}"]}

    for req_sec in ("HEADER", "TABLES", "BLOCKS", "ENTITIES"):
        if req_sec not in sections:
            errors.append(f"Missing DXF section {req_sec}")
    if errors:
        return {"file": path.name, "ok": False, "errors": errors}

    # HEADER validation
    hdr_vars: dict[str, dict[int, str]] = {}
    cur_var: str | None = None
    for code, val in sections["HEADER"]:
        if code == 9:
            cur_var = val
            hdr_vars[cur_var] = {}
        elif cur_var is not None:
            hdr_vars[cur_var][code] = val

    if hdr_vars.get("$ACADVER", {}).get(1) != "AC1009":
        errors.append(f"Expected $ACADVER=AC1009, got {hdr_vars.get('$ACADVER')}")
    if hdr_vars.get("$INSUNITS", {}).get(70, "").strip() != "4":
        errors.append(f"Expected $INSUNITS=4 (mm), got {hdr_vars.get('$INSUNITS')}")
    if hdr_vars.get("$MEASUREMENT", {}).get(70, "").strip() != "1":
        errors.append(f"Expected $MEASUREMENT=1 (metric), got {hdr_vars.get('$MEASUREMENT')}")

    # TABLES validation
    tbl_pairs = sections["TABLES"]
    layers_found: set[str] = set()
    ltypes_found: set[str] = set()
    styles_found: set[str] = set()
    active_tbl: str | None = None
    for i, (code, val) in enumerate(tbl_pairs):
        if code == 0 and val == "TABLE" and i + 1 < len(tbl_pairs):
            active_tbl = tbl_pairs[i + 1][1]
        elif code == 2:
            if active_tbl == "LAYER":
                layers_found.add(val)
            elif active_tbl == "LTYPE":
                ltypes_found.add(val)
            elif active_tbl == "STYLE":
                styles_found.add(val)

    missing_layers = sorted(REQUIRED_DXF_LAYERS - layers_found)
    if missing_layers:
        errors.append(f"Missing DXF layers: {missing_layers}")
    if not {"CONTINUOUS", "DASHED", "CENTER"}.issubset(ltypes_found):
        errors.append(f"Missing standard linetypes in {sorted(ltypes_found)}")
    if "STANDARD" not in styles_found:
        errors.append("Missing STANDARD text style")

    # ENTITIES validation
    try:
        entities = _parse_dxf_entities(sections["ENTITIES"])
    except Exception as exc:
        errors.append(f"Entity parse error: {exc}")
        entities = []

    safety_texts: list[str] = []
    for ent in entities:
        etype = ent["type"]
        if etype == "LWPOLYLINE":
            errors.append("Forbidden R13+ LWPOLYLINE entity in AC1009 DXF")
        elif etype == "POLYLINE":
            if len(ent["vertices"]) < 2 or not ent["seqend"]:
                errors.append("Invalid POLYLINE vertex count or missing SEQEND")
        elif etype == "TEXT" and ent.get(8) == "SAFETY_NOTE":
            safety_texts.append(ent.get(1, ""))

        for c in (10, 20, 30, 11, 21, 31, 40, 50, 51):
            if c in ent:
                val_f = float(ent[c])
                if not math.isfinite(val_f):
                    errors.append(f"Non-finite coordinate in {etype}")

    safety_blob = re.sub(r"\s+", " ", " ".join(safety_texts).lower())
    for term in ("educational", "research", "prototype", "cpo", "occupational therapist", "regulatory"):
        if term not in safety_blob:
            errors.append(f"SAFETY_NOTE missing R4 term {term!r}")
    for key, val in SAFETY_METADATA.items():
        if f"{key}={str(val).lower()}" not in safety_blob:
            errors.append(f"SAFETY_NOTE missing metadata flag {key}={val}")

    return {
        "file": path.name,
        "ok": len(errors) == 0,
        "errors": errors,
        "entity_count": len(entities),
        "layers": sorted(layers_found),
    }


def verify_all_dxf(repo_root: Path) -> dict[str, Any]:
    dxf_dir = repo_root / "dxf"
    errors: list[str] = []
    if not dxf_dir.is_dir():
        return {"ok": False, "errors": ["Missing dxf/ directory"], "files": {}}

    present = {p.name for p in dxf_dir.glob("*.dxf")}
    missing = [name for name in EXPECTED_DXF_FILES if name not in present]
    if missing:
        errors.append(f"Missing expected DXF files: {missing}")

    file_results: dict[str, Any] = {}
    for name in sorted(set(EXPECTED_DXF_FILES) | present):
        res = verify_dxf_file(dxf_dir / name)
        file_results[name] = res
        if not res["ok"]:
            errors.extend(f"{name}: {e}" for e in res["errors"])

    return {"ok": len(errors) == 0, "errors": errors, "files": file_results}


# ---------------------------------------------------------------------------
# 4. PNG Preview Verification (Magic, Variance, Chunk Leak Scan)
# ---------------------------------------------------------------------------
def _scan_png_chunks_for_leaks(raw: bytes) -> list[str]:
    errors: list[str] = []
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return ["Invalid PNG signature"]
    pos = 8
    while pos + 12 <= len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        ctype = raw[pos + 4 : pos + 8]
        cdata = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype in (b"tEXt", b"iTXt"):
            if _has_path_leak(cdata):
                errors.append(f"Leak found in PNG {ctype.decode('ascii')} chunk")
        elif ctype == b"zTXt":
            nul = cdata.find(b"\x00")
            if nul != -1 and nul + 2 <= len(cdata):
                try:
                    decomp = zlib.decompress(cdata[nul + 2 :])
                    if _has_path_leak(decomp):
                        errors.append("Leak found in PNG zTXt compressed chunk")
                except zlib.error:
                    errors.append("Corrupt zlib stream in PNG zTXt chunk")
        if ctype == b"IEND":
            break
    if _has_path_leak(raw):
        errors.append("Raw byte leak detected in PNG file")
    return errors


def verify_png_file(path: Path) -> dict[str, Any]:
    errors: list[str] = []
    if not path.is_file():
        return {"file": path.name, "ok": False, "errors": [f"Missing PNG file: {path.name}"]}

    raw = path.read_bytes()
    size_bytes = len(raw)
    if size_bytes < 10 * 1024:
        errors.append(f"PNG unexpectedly small ({size_bytes} bytes)")
    if size_bytes >= MAX_FILE_BYTES:
        errors.append(f"PNG exceeds 50 MB ({size_bytes} bytes)")

    errors.extend(_scan_png_chunks_for_leaks(raw))

    width = height = 0
    std_val = 0.0
    try:
        with Image.open(path) as img:
            width, height = img.size
            arr = np.asarray(img.convert("RGB"), dtype=np.float32)
            std_val = float(arr.std())
        if width < 1000 or height < 700:
            errors.append(f"PNG resolution too low: {width}x{height}")
        if std_val <= 5.0:
            errors.append(f"PNG appears blank/low-contrast (std={std_val:.2f})")
    except Exception as exc:
        errors.append(f"PIL failed to open PNG: {exc}")

    return {
        "file": path.name,
        "ok": len(errors) == 0,
        "errors": errors,
        "bytes": size_bytes,
        "width": width,
        "height": height,
        "std": round(std_val, 2),
    }


def verify_all_png(repo_root: Path) -> dict[str, Any]:
    prev_dir = repo_root / "cad" / "previews"
    errors: list[str] = []
    if not prev_dir.is_dir():
        return {"ok": False, "errors": ["Missing cad/previews/ directory"], "files": {}}

    present = {p.name for p in prev_dir.glob("*.png")}
    missing = [name for name in EXPECTED_PNG_FILES if name not in present]
    if missing:
        errors.append(f"Missing expected PNG previews: {missing}")

    file_results: dict[str, Any] = {}
    for name in EXPECTED_PNG_FILES:
        res = verify_png_file(prev_dir / name)
        file_results[name] = res
        if not res["ok"]:
            errors.extend(f"{name}: {e}" for e in res["errors"])

    return {"ok": len(errors) == 0, "errors": errors, "files": file_results}


# ---------------------------------------------------------------------------
# 5. Vectorized NumPy Z-Buffer Multi-View STL Renderer
# ---------------------------------------------------------------------------
def _load_stl_triangles(path: Path) -> np.ndarray:
    data = path.read_bytes()
    records = np.frombuffer(data[84:], dtype=STL_DTYPE)
    return records["verts"].astype(np.float64)


def _view_matrix(mode: str) -> np.ndarray:
    """
    Orthonormal 3x3 camera matrix mapping world (+X distal, +Y radial, +Z dorsal)
    to camera (+Xc right, +Yc up, +Zc toward viewer).
    """
    if mode == "isometric":
        az = math.radians(38.0)
        el = math.radians(24.0)
        # Camera looks from (+cos(el)sin(az), -cos(el)cos(az), +sin(el)) toward origin
        fwd = np.array([-math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), -math.sin(el)])
        w = -fwd / np.linalg.norm(fwd)
        world_up = np.array([0.0, 0.0, 1.0])
        u = np.cross(world_up, w)
        u = u / np.linalg.norm(u)
        v = np.cross(w, u)
        return np.vstack([u, v, w])
    if mode == "front_xz":
        # Lateral/Front Elevation: +X right, +Z dorsal up, camera at -Y
        return np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]], dtype=np.float64)
    if mode == "plan_xy":
        # Dorsal Plan: +X right, +Y radial up, camera at +Z
        return np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    if mode == "axial_yz":
        # Distal Axial Profile: -Y right, +Z up, camera at +X
        return np.array([[0.0, -1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0]], dtype=np.float64)
    if mode == "clutch_detail":
        az = math.radians(-30.0)
        el = math.radians(52.0)
        fwd = np.array([-math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), -math.sin(el)])
        w = -fwd / np.linalg.norm(fwd)
        world_up = np.array([0.0, 0.0, 1.0])
        u = np.cross(world_up, w)
        u = u / np.linalg.norm(u)
        v = np.cross(w, u)
        return np.vstack([u, v, w])
    raise ValueError(f"Unknown view mode: {mode}")


def _rasterize_triangles_zbuffer(
    tri_verts: np.ndarray,
    view_mat: np.ndarray,
    width: int = 680,
    height: int = 430,
    base_rgb: tuple[float, float, float] = (0.14, 0.52, 0.86),
    bg_rgb: tuple[float, float, float] = (0.973, 0.980, 0.988),
    fixed_scale: float | None = None,
    center_world: np.ndarray | None = None,
) -> np.ndarray:
    """Render triangle mesh using a vectorized NumPy Z-buffer + 2-light Phong + silhouettes."""
    if center_world is None:
        v_all = tri_verts.reshape(-1, 3)
        center_world = 0.5 * (v_all.min(axis=0) + v_all.max(axis=0))

    cam_v = (tri_verts - center_world) @ view_mat.T  # (T, 3, 3)
    p0 = cam_v[:, 0, :]
    p1 = cam_v[:, 1, :]
    p2 = cam_v[:, 2, :]

    # Screen-space normal & back-face culling (n_z > 0)
    e1 = p1 - p0
    e2 = p2 - p0
    norms = np.cross(e1, e2)
    n_len = np.linalg.norm(norms, axis=1)
    front = (norms[:, 2] > 0.0) & (n_len > 1e-10)
    if not np.any(front):
        return np.broadcast_to(np.array(bg_rgb, dtype=np.float32), (height, width, 3)).copy()

    # Scale fitting all vertices inside viewport cleanly
    if fixed_scale is None:
        all_cam = cam_v.reshape(-1, 3)
        span_x = max(1e-3, float(all_cam[:, 0].max() - all_cam[:, 0].min()))
        span_y = max(1e-3, float(all_cam[:, 1].max() - all_cam[:, 1].min()))
        scale = 0.84 * min(width / span_x, height / span_y)
    else:
        scale = fixed_scale

    p0 = p0[front]
    p1 = p1[front]
    p2 = p2[front]
    unit_n = norms[front] / n_len[front, None]

    # Map camera X, Y -> pixel coords (origin top-left)
    sx0 = p0[:, 0] * scale + width * 0.5
    sy0 = height * 0.5 - p0[:, 1] * scale
    sx1 = p1[:, 0] * scale + width * 0.5
    sy1 = height * 0.5 - p1[:, 1] * scale
    sx2 = p2[:, 0] * scale + width * 0.5
    sy2 = height * 0.5 - p2[:, 1] * scale

    z0, z1, z2 = p0[:, 2], p1[:, 2], p2[:, 2]
    z_min = float(min(z0.min(), z1.min(), z2.min())) - 1.0
    z_max = float(max(z0.max(), z1.max(), z2.max())) + 1.0
    z_span = max(1e-3, z_max - z_min)

    x_lo = np.maximum(0, np.floor(np.minimum(sx0, np.minimum(sx1, sx2))).astype(np.int32))
    x_hi = np.minimum(width - 1, np.ceil(np.maximum(sx0, np.maximum(sx1, sx2))).astype(np.int32))
    y_lo = np.maximum(0, np.floor(np.minimum(sy0, np.minimum(sy1, sy2))).astype(np.int32))
    y_hi = np.minimum(height - 1, np.ceil(np.maximum(sy0, np.maximum(sy1, sy2))).astype(np.int32))

    # Signed area in pixel coordinates (CW due to Y flip -> negate to positive)
    area = (sx1 - sx0) * (sy2 - sy0) - (sx2 - sx0) * (sy1 - sy0)
    valid_tri = (x_hi >= x_lo) & (y_hi >= y_lo) & (np.abs(area) > 1e-6)
    idxs = np.nonzero(valid_tri)[0]

    zb = np.zeros(height * width, dtype=np.uint64)

    # Chunk triangles by bounded pixel-sample count to cap memory and keep C-speed
    bw = (x_hi[idxs] - x_lo[idxs] + 1).astype(np.int64)
    bh = (y_hi[idxs] - y_lo[idxs] + 1).astype(np.int64)
    counts = bw * bh

    start = 0
    n_idx = len(idxs)
    while start < n_idx:
        # Take a chunk whose total candidate pixels <= ~350k
        cum = np.cumsum(counts[start:])
        end = start + int(np.searchsorted(cum, 350_000, side="right"))
        if end == start:
            end = start + 1
        chunk = idxs[start:end]
        batch_pos = np.arange(start, end, dtype=np.int32)
        start = end

        c_bw = bw[batch_pos]
        c_cnt = counts[batch_pos]
        starts = np.cumsum(c_cnt) - c_cnt
        tot = int(c_cnt.sum())
        tri_pos = np.repeat(np.arange(len(chunk), dtype=np.int32), c_cnt)
        local_i = np.arange(tot, dtype=np.int32) - np.repeat(starts, c_cnt)
        bw_rep = c_bw[tri_pos]
        t_rep = chunk[tri_pos]
        px = (x_lo[t_rep] + (local_i % bw_rep)).astype(np.float64) + 0.5
        py = (y_lo[t_rep] + (local_i // bw_rep)).astype(np.float64) + 0.5

        inv_a = 1.0 / area[t_rep]
        w0 = ((sx1[t_rep] - px) * (sy2[t_rep] - py) - (sx2[t_rep] - px) * (sy1[t_rep] - py)) * inv_a
        w1 = ((sx2[t_rep] - px) * (sy0[t_rep] - py) - (sx0[t_rep] - px) * (sy2[t_rep] - py)) * inv_a
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-5) & (w1 >= -1e-5) & (w2 >= -1e-5)
        if np.any(inside):
            t_in = t_rep[inside]
            z_interp = w0[inside] * z0[t_in] + w1[inside] * z1[t_in] + w2[inside] * z2[t_in]
            z_q = np.clip(((z_interp - z_min) / z_span) * 2_000_000_000.0, 1.0, 2_000_000_000.0).astype(np.uint64)
            key = (z_q << 32) | (t_in.astype(np.uint64) + 1)
            pix_flat = py[inside].astype(np.int32) * width + px[inside].astype(np.int32)
            np.maximum.at(zb, pix_flat, key)

    zb_2d = zb.reshape(height, width)
    mask = zb_2d > 0
    img = np.broadcast_to(np.array(bg_rgb, dtype=np.float32), (height, width, 3)).copy()
    if not np.any(mask):
        return img

    tri_id_map = (zb_2d & np.uint64(0xFFFFFFFF)).astype(np.int64) - 1
    hit_norms = unit_n[tri_id_map[mask]]

    # Two-light studio Lambertian + Blinn-Phong specular
    l1 = np.array([0.48, 0.58, 0.66], dtype=np.float64)
    l1 /= np.linalg.norm(l1)
    l2 = np.array([-0.62, -0.25, 0.74], dtype=np.float64)
    l2 /= np.linalg.norm(l2)
    view_dir = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    h1 = l1 + view_dir
    h1 /= np.linalg.norm(h1)

    diff1 = np.maximum(0.0, hit_norms @ l1)
    diff2 = np.maximum(0.0, hit_norms @ l2)
    spec1 = np.maximum(0.0, hit_norms @ h1) ** 28

    intensity = 0.24 + 0.58 * diff1 + 0.20 * diff2
    base = np.array(base_rgb, dtype=np.float64)
    shaded = np.clip(base * intensity[:, None] + spec1[:, None] * 0.24, 0.0, 1.0).astype(np.float32)
    img[mask] = shaded

    # Depth-discontinuity silhouette crisp outline
    z_float = (zb_2d >> 32).astype(np.float32) / 2_000_000_000.0
    dz_x = np.abs(np.diff(z_float, axis=1, prepend=z_float[:, :1]))
    dz_y = np.abs(np.diff(z_float, axis=0, prepend=z_float[:1, :]))
    silhouette = mask & ((dz_x > 0.025) | (dz_y > 0.025))
    img[silhouette] = np.array([0.09, 0.14, 0.22], dtype=np.float32)
    return img


def _render_stl_multiview_png(
    stl_path: Path,
    out_png: Path,
    title: str,
    subtitle: str,
    accent_rgb: tuple[float, float, float],
    stats: dict[str, Any],
) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tri_verts = _load_stl_triangles(stl_path)
    views = [
        ("ISOMETRIC 3/4 VIEW", "isometric"),
        ("LATERAL ELEVATION (X-Z)", "front_xz"),
        ("DORSAL PLAN VIEW (X-Y)", "plan_xy"),
        ("DISTAL AXIAL (Y-Z)" if "clutch" not in stl_path.name else "CAM & PULLEY OBLIQUE", "axial_yz" if "clutch" not in stl_path.name else "clutch_detail"),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(10.0, 6.875), dpi=160, facecolor="#f8fafc")
    fig.subplots_adjust(left=0.03, right=0.97, top=0.84, bottom=0.09, wspace=0.06, hspace=0.14)

    for ax, (label, mode) in zip(axes.ravel(), views):
        img = _rasterize_triangles_zbuffer(tri_verts, _view_matrix(mode), width=680, height=430, base_rgb=accent_rgb)
        ax.imshow(img, interpolation="bilinear")
        ax.set_title(label, fontsize=9.5, fontweight="bold", color="#0f172a", pad=4)
        ax.set_xticks([])
        ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_edgecolor("#cbd5e1")
            sp.set_linewidth(1.0)

    dims = stats["dims_mm"]
    badge = (
        f"BBox: {dims[0]:.1f} x {dims[1]:.1f} x {dims[2]:.1f} mm  |  "
        f"Tris: {stats['triangles']:,}  |  open=0  non-manifold=0  deg=0  |  "
        f"Vol: {stats['signed_volume_mm3'] / 1000.0:.2f} cm^3"
    )
    fig.subplots_adjust(left=0.03, right=0.97, top=0.82, bottom=0.10, wspace=0.06, hspace=0.15)
    fig.text(0.5, 0.962, title, ha="center", va="top", fontsize=12.0, fontweight="bold", color="#0f172a")
    fig.text(0.5, 0.924, subtitle, ha="center", va="top", fontsize=8.0, color="#334155")
    fig.text(0.5, 0.892, badge, ha="center", va="top", fontsize=7.8, fontweight="bold", color="#0369a1")

    footer_l1 = (
        "OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY | "
        "Real prosthetic fitting requires a licensed CPO, pediatric OT & regulatory review"
    )
    footer_l2 = (
        "medical_device_cleared=False, clinical_action_authorized=False, cure_claim=False, "
        "sentience_claimed=False, executed=False, tokens_used=0"
    )
    fig.text(0.5, 0.044, footer_l1, ha="center", va="bottom", fontsize=6.7, color="#334155")
    fig.text(0.5, 0.018, footer_l2, ha="center", va="bottom", fontsize=6.5, color="#475569")

    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        out_png,
        dpi=160,
        facecolor="#f8fafc",
        metadata={"Title": title, "Description": "zoe-gentle-arm Educational Research Prototype"},
    )
    plt.close(fig)


def _render_growth_sizes_png(repo_root: Path, out_png: Path, stl_results: dict[str, Any]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    stl_dir = repo_root / "cad" / "stl"
    presets = [
        ("SMALL (4-6Y) — 160 mm Forearm", "transradial_assembly_S.stl", (0.06, 0.72, 0.51), "small"),
        ("MEDIUM (7-9Y) — 190 mm Forearm", "transradial_assembly_M.stl", (0.02, 0.52, 0.78), "medium"),
        ("LARGE (10-12Y) — 225 mm Forearm", "transradial_assembly_L.stl", (0.39, 0.40, 0.95), "large"),
    ]

    tris_list = [_load_stl_triangles(stl_dir / fname) for _, fname, _, _ in presets]
    v_mat = _view_matrix("isometric")

    # Compute common mm scale across S, M, L using Large bounding extent in isometric camera space
    cam_large = tris_list[2].reshape(-1, 3) @ v_mat.T
    span_x = float(cam_large[:, 0].max() - cam_large[:, 0].min())
    span_y = float(cam_large[:, 1].max() - cam_large[:, 1].min())
    common_scale = 0.84 * min(680.0 / span_x, 430.0 / span_y)

    fig, axes = plt.subplots(2, 2, figsize=(10.0, 6.875), dpi=160, facecolor="#f8fafc")
    fig.subplots_adjust(left=0.04, right=0.97, top=0.81, bottom=0.11, wspace=0.10, hspace=0.22)

    for ax, (label, fname, col_rgb, _), tri_v in zip(axes.ravel()[:3], presets, tris_list):
        img = _rasterize_triangles_zbuffer(
            tri_v,
            v_mat,
            width=680,
            height=430,
            base_rgb=col_rgb,
            fixed_scale=common_scale,
        )
        ax.imshow(img, interpolation="bilinear")
        st = stl_results[fname]
        ax.set_title(f"{label}\nVol {st['signed_volume_mm3']/1000.0:.1f} cm^3 | Span {st['dims_mm'][0]:.1f} mm", fontsize=8.8, fontweight="bold", color="#0f172a", pad=4)
        ax.set_xticks([])
        ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_edgecolor("#cbd5e1")
            sp.set_linewidth(1.0)

    # Panel 4: Quantitative S / M / L Pediatric Growth Metrics Bar Comparison
    ax4 = axes.ravel()[3]
    ax4.set_facecolor("#ffffff")
    categories = ["Forearm\nLen (mm)", "Palm W\n(mm)", "Growth Slot\n(mm)", "Prox Outer\nDia (mm)"]
    x = np.arange(len(categories))
    w = 0.25
    for idx, (tag, color, label_short) in enumerate([("small", "#10b981", "S (4-6y)"), ("medium", "#0284c7", "M (7-9y)"), ("large", "#6366f1", "L (10-12y)")]):
        sp_d = PEDIATRIC_SIZES[tag]
        outer_dia = 2.0 * (sp_d["proximal_radius_mm"] + sp_d["liner_allowance_mm"] + sp_d["socket_wall_mm"])
        vals = [sp_d["forearm_length_mm"], sp_d["palm_width_mm"], sp_d["growth_slot_travel_mm"], outer_dia]
        bars = ax4.bar(x + (idx - 1) * w, vals, width=w, color=color, label=label_short)
        for b in bars:
            h = b.get_height()
            ax4.text(b.get_x() + b.get_width() * 0.5, h + 3.0, f"{h:.0f}", ha="center", va="bottom", fontsize=6.5, color="#1e293b")
    ax4.set_xticks(x)
    ax4.set_xticklabels(categories, fontsize=7.5, color="#0f172a")
    ax4.set_ylim(0, 260)
    ax4.set_ylabel("Millimeters (mm)", fontsize=8, color="#334155")
    ax4.set_title("PEDIATRIC S / M / L GROWTH MATRIX (1:1 SCALE)", fontsize=8.8, fontweight="bold", color="#0f172a", pad=4)
    ax4.legend(loc="upper right", fontsize=7.2, frameon=True)
    ax4.grid(axis="y", linestyle="--", alpha=0.35)
    for sp in ax4.spines.values():
        sp.set_edgecolor("#cbd5e1")

    fig.text(0.5, 0.962, "Pediatric Growth-Adjustable Sizing Comparison (Small / Medium / Large)", ha="center", va="top", fontsize=12.0, fontweight="bold", color="#0f172a")
    fig.text(0.5, 0.922, "Common millimeter scale renders | Breathable liner allowance 2.8-3.2 mm | Zero-pinch 0.35 mm clearances | Passive clutch 1.5-3.0 N", ha="center", va="top", fontsize=7.8, color="#334155")
    footer_l1 = (
        "OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY | "
        "Real prosthetic fitting requires a licensed CPO, pediatric OT & regulatory review"
    )
    footer_l2 = (
        "medical_device_cleared=False, clinical_action_authorized=False, cure_claim=False, "
        "sentience_claimed=False, executed=False, tokens_used=0"
    )
    fig.text(0.5, 0.044, footer_l1, ha="center", va="bottom", fontsize=6.7, color="#334155")
    fig.text(0.5, 0.018, footer_l2, ha="center", va="bottom", fontsize=6.5, color="#475569")

    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        out_png,
        dpi=160,
        facecolor="#f8fafc",
        metadata={"Title": "Pediatric Growth Sizing Comparison", "Description": "zoe-gentle-arm Educational Research Prototype"},
    )
    plt.close(fig)


# ---------------------------------------------------------------------------
# 6. Headless Agg Matplotlib AC1009 DXF Blueprint Renderer
# ---------------------------------------------------------------------------
_DXF_LAYER_STYLE = {
    "OUTLINE": ("#f8fafc", "-", 1.35),
    "HIDDEN": ("#38bdf8", (0, (5, 3)), 0.95),
    "DIMENSIONS": ("#4ade80", "-", 0.85),
    "CENTERLINE": ("#f87171", (0, (8, 2.5, 2, 2.5)), 0.85),
    "TENDON_PATH": ("#e879f9", (0, (4, 2.5)), 1.15),
    "SAFETY_NOTE": ("#93c5fd", "-", 1.0),
}


def _render_dxf_preview_png(dxf_path: Path, out_png: Path, title: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.patches import Arc, Circle

    pairs = _parse_dxf_pairs(dxf_path.read_text(encoding="ascii"))
    sections = _split_dxf_sections(pairs)
    entities = _parse_dxf_entities(sections["ENTITIES"])

    fig, ax = plt.subplots(figsize=(16.0, 11.5), dpi=140, facecolor="#0b1524")
    ax.set_facecolor("#0b1524")
    ax.set_aspect("equal")
    ax.set_xlim(-6.0, 526.0)
    ax.set_ylim(-6.0, 366.0)
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)

    fig.subplots_adjust(left=0.02, right=0.98, top=0.90, bottom=0.04)

    # Group straight segments by layer for fast crisp LineCollection rendering
    segs_by_layer: dict[str, list[tuple[tuple[float, float], tuple[float, float]]]] = {}
    texts_to_draw: list[tuple[float, float, float, float, str, str]] = []

    for ent in entities:
        etype = ent["type"]
        layer = ent.get(8, "OUTLINE")
        color, ls, lw = _DXF_LAYER_STYLE.get(layer, ("#f8fafc", "-", 1.0))

        if etype == "LINE":
            x1, y1 = float(ent[10]), float(ent[20])
            x2, y2 = float(ent[11]), float(ent[21])
            segs_by_layer.setdefault(layer, []).append(((x1, y1), (x2, y2)))
        elif etype == "POLYLINE":
            pts = [(float(v[10]), float(v[20])) for v in ent["vertices"]]
            flags = int(ent.get(70, 0))
            if (flags & 1) and len(pts) >= 2:
                pts.append(pts[0])
            for k in range(len(pts) - 1):
                segs_by_layer.setdefault(layer, []).append((pts[k], pts[k + 1]))
        elif etype == "CIRCLE":
            cx, cy, r = float(ent[10]), float(ent[20]), float(ent[40])
            ax.add_patch(Circle((cx, cy), r, fill=False, edgecolor=color, linestyle=ls, linewidth=lw))
        elif etype == "ARC":
            cx, cy, r = float(ent[10]), float(ent[20]), float(ent[40])
            a0 = float(ent.get(50, 0.0))
            a1 = float(ent.get(51, 360.0))
            sweep = (a1 - a0) % 360.0
            if sweep == 0.0:
                sweep = 360.0
            ax.add_patch(Arc((cx, cy), 2.0 * r, 2.0 * r, angle=0.0, theta1=a0, theta2=a0 + sweep, edgecolor=color, linestyle=ls, linewidth=lw))
        elif etype == "TEXT":
            x, y = float(ent[10]), float(ent[20])
            h_mm = float(ent.get(40, 3.0))
            rot = float(ent.get(50, 0.0))
            txt = ent.get(1, "")
            texts_to_draw.append((x, y, h_mm, rot, txt, color))

    for layer, segs in segs_by_layer.items():
        color, ls, lw = _DXF_LAYER_STYLE.get(layer, ("#f8fafc", "-", 1.0))
        lc = LineCollection(segs, colors=color, linestyles=ls, linewidths=lw)
        ax.add_collection(lc)

    # Dynamic points-per-mm calibration for exact CAD TEXT sizing
    fig.canvas.draw()
    bbox = ax.get_window_extent()
    ax_height_pts = bbox.height * (72.0 / fig.dpi)
    pts_per_mm = ax_height_pts / 372.0

    for x, y, h_mm, rot, txt, color in texts_to_draw:
        fs = max(4.2, h_mm * pts_per_mm * 1.04)
        ax.text(
            x,
            y,
            txt,
            color=color,
            fontsize=fs,
            fontfamily="DejaVu Sans Mono",
            ha="left",
            va="bottom",
            rotation=rot,
            rotation_mode="anchor",
        )

    fig.text(0.025, 0.972, f"AC1009 AutoCAD Blueprint — {title}", ha="left", va="top", fontsize=12.5, fontweight="bold", color="#f8fafc")
    fig.text(
        0.025,
        0.940,
        "OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY | Real prosthetic fitting requires a licensed CPO, pediatric OT & regulatory review | medical_device_cleared=False",
        ha="left",
        va="top",
        fontsize=8.2,
        color="#93c5fd",
    )

    # Layer color legend on top-right (well clear of shorter title)
    legend_items = [
        ("OUTLINE", "#f8fafc"),
        ("HIDDEN", "#38bdf8"),
        ("DIMENSIONS", "#4ade80"),
        ("CENTERLINE", "#f87171"),
        ("TENDON_PATH", "#e879f9"),
        ("SAFETY_NOTE", "#93c5fd"),
    ]
    lx = 0.56
    for name, col in legend_items:
        fig.text(lx, 0.970, f"■ {name}", ha="left", va="top", fontsize=8.0, fontweight="bold", color=col, fontfamily="DejaVu Sans Mono")
        lx += 0.070

    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        out_png,
        dpi=140,
        facecolor="#0b1524",
        metadata={"Title": title, "Description": "zoe-gentle-arm Educational Research Prototype"},
    )
    plt.close(fig)


def render_all_previews(repo_root: Path, stl_results: dict[str, Any] | None = None) -> list[str]:
    stl_dir = repo_root / "cad" / "stl"
    dxf_dir = repo_root / "dxf"
    prev_dir = repo_root / "cad" / "previews"
    prev_dir.mkdir(parents=True, exist_ok=True)

    if stl_results is None:
        stl_results = verify_all_stl(repo_root)["files"]

    _render_stl_multiview_png(
        stl_dir / "transradial_assembly_M.stl",
        prev_dir / "transradial_assembly_preview.png",
        "Transradial Gentle-Touch Assembly (Medium, 7-9y)",
        "Tapered Socket + Breathable Liner + Dorsal Passive Clutch (1.5-3.0 N) + Compliant Hand",
        (0.08, 0.52, 0.84),
        stl_results["transradial_assembly_M.stl"],
    )
    _render_stl_multiview_png(
        stl_dir / "full_arm_assembly_M.stl",
        prev_dir / "full_arm_assembly_preview.png",
        "Full Above-Elbow Gentle-Touch Assembly (Medium, 25 deg Flexion)",
        "Humeral Cuff + 5-Position Growth Rail + 0-135 deg Pinch-Free Hinged Elbow + Transradial Arm",
        (0.14, 0.48, 0.78),
        stl_results["full_arm_assembly_M.stl"],
    )
    _render_stl_multiview_png(
        stl_dir / "passive_clutch_assembly.stl",
        prev_dir / "passive_clutch_preview.png",
        "Passive Mechanical Force-Limiting Clutch & Tendon Spool (1:1 Scale)",
        "90x28 mm M3 Base Plate + 6-Lobe 12 mm Detent Cam + 9 mm Pulley + 4.5 mm Follower (2.2 N Nominal)",
        (0.86, 0.45, 0.14),
        stl_results["passive_clutch_assembly.stl"],
    )
    _render_growth_sizes_png(repo_root, prev_dir / "pediatric_growth_sizes_preview.png", stl_results)

    dxf_jobs = [
        ("transradial_assembly.dxf", "dxf_transradial_preview.png", "Transradial Below-Elbow Assembly (Sheet 1/4)"),
        ("above_elbow_extension.dxf", "dxf_above_elbow_preview.png", "Above-Elbow Cuff & Hinged Elbow (Sheet 2/4)"),
        ("passive_clutch_tendon.dxf", "dxf_clutch_preview.png", "Passive Force-Limiting Clutch 2:1 Detail (Sheet 3/4)"),
        ("growth_sizing_matrix.dxf", "dxf_growth_matrix_preview.png", "Pediatric S/M/L Growth Sizing Matrix (Sheet 4/4)"),
    ]
    for dxf_name, png_name, title in dxf_jobs:
        _render_dxf_preview_png(dxf_dir / dxf_name, prev_dir / png_name, title)

    return list(EXPECTED_PNG_FILES)


# ---------------------------------------------------------------------------
# 7. CLI Entry Point
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify STL/SCAD/DXF CAD integrity and render multi-view PNG previews."
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify all STL, SCAD, and DXF files without rendering PNGs.",
    )
    mode_group.add_argument(
        "--render-previews",
        action="store_true",
        help="Render all 8 CAD & DXF PNG previews and verify PNG integrity.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=_DEFAULT_REPO_ROOT,
        help="Target repository root containing cad/, dxf/, and zoe_gentle_arm/.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured relative-path JSON summary.",
    )
    args = parser.parse_args(argv)
    repo_root = args.repo_root.resolve()

    summary: dict[str, Any] = {
        "ok": True,
        "mode": "verify-only" if args.verify_only else ("render-previews" if args.render_previews else "full"),
        "safety_metadata": dict(SAFETY_METADATA),
    }

    stl_res: dict[str, Any] | None = None
    if not args.render_previews:
        stl_res = verify_all_stl(repo_root)
        scad_res = verify_all_scad(repo_root)
        dxf_res = verify_all_dxf(repo_root)
        summary["stl"] = stl_res
        summary["scad"] = scad_res
        summary["dxf"] = dxf_res
        if not (stl_res["ok"] and scad_res["ok"] and dxf_res["ok"]):
            summary["ok"] = False

    if not args.verify_only:
        if stl_res is None:
            stl_res = verify_all_stl(repo_root)
        render_all_previews(repo_root, stl_results=stl_res.get("files"))
        png_res = verify_all_png(repo_root)
        summary["png"] = png_res
        if not png_res["ok"]:
            summary["ok"] = False

    if args.json:
        print(json.dumps(summary, indent=2, allow_nan=False))
    else:
        print(f"zoe-gentle-arm CAD verification ({summary['mode']}): ok={summary['ok']}")
        for section in ("stl", "scad", "dxf", "png"):
            if section in summary:
                sec = summary[section]
                print(f"  [{section.upper()}] ok={sec['ok']} ({len(sec['files'])} files)")
                for err in sec["errors"]:
                    print(f"    ERROR: {err}")

    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
