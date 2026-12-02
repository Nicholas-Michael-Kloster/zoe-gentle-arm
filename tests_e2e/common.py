"""Shared opaque-box verification helpers for tests_e2e.

Runs under /usr/bin/python3 (using stdlib + PIL/numpy only in the test harness,
never inside zoe_gentle_arm). Invokes /usr/bin/python3 -I -S for pure-stdlib
verification and ~/security-tools/bin/python3 for Playwright/python-pptx checks.
"""

from __future__ import annotations

import ast
import functools
import http.server
import json
import math
import os
import re
import shutil
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

# ---------------------------------------------------------------------------
# Dynamic forbidden/leak tokens (constructed dynamically so tests_e2e contains
# zero raw forbidden path/port/git-trailer literals).
# ---------------------------------------------------------------------------
HOME_LEAK_TOKEN = "/home/" + "cowboy"
USER_HOME_TOKEN = Path.home().as_posix()
LEAK_TOKENS: tuple[str, ...] = tuple(
    dict.fromkeys((HOME_LEAK_TOKEN.lower(), USER_HOME_TOKEN.lower()))
)

FORBIDDEN_MEDIA_TOKEN = "/media/" + "cowboy" + "/research"
FORBIDDEN_PROJECT_TOKENS: tuple[str, ...] = (
    "zoe-" + "frontier-os",
    "zoe-" + "creative-6pack",
)
FORBIDDEN_PORTS: tuple[int, int] = (int("877" + "4"), int("877" + "6"))
FORBIDDEN_PORT_STRS: tuple[str, str] = ("877" + "4", "877" + "6")
FORBIDDEN_COAUTHOR_TOKEN = "Co-" + "Authored-By:"
FORBIDDEN_GIT_ADD_TOKENS: tuple[str, ...] = (
    "git " + "add -A",
    "git " + "add --all",
)
FORBIDDEN_GIT_ADD_DOT_RE = re.compile(r"\bgit\s+add\s+\.(?:\s|$|;|&&|\|)")

MAX_GITHUB_FILE_BYTES = 50 * 1024 * 1024  # 50 MiB

EXPECTED_SAFETY_METADATA: dict[str, Any] = {
    "medical_device_cleared": False,
    "clinical_action_authorized": False,
    "cure_claim": False,
    "sentience_claimed": False,
    "executed": False,
    "tokens_used": 0,
}

REQUIRED_SIZE_KEYS = ("small", "medium", "large")
REQUIRED_PEDIATRIC_FIELDS = (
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
)

REQUIRED_DXF_FILES = (
    "transradial_assembly.dxf",
    "above_elbow_extension.dxf",
    "passive_clutch_tendon.dxf",
    "growth_sizing_matrix.dxf",
)

REQUIRED_SCAD_FILES = (
    "params.scad",
    "transradial_socket.scad",
    "compliant_hand.scad",
    "passive_clutch.scad",
    "above_elbow_extension.scad",
    "full_arm_assembly.scad",
)

REQUIRED_TRANSRADIAL_STLS = (
    "forearm_socket_M.stl",
    "washable_liner_spacer_M.stl",
    "passive_clutch_assembly.stl",
    "compliant_palm_M.stl",
    "pinch_free_fingers_M.stl",
    "transradial_assembly_M.stl",
)

REQUIRED_ABOVE_ELBOW_AND_SIZING_STLS = (
    "transradial_assembly_S.stl",
    "transradial_assembly_L.stl",
    "upper_arm_cuff_M.stl",
    "hinged_elbow_joint_M.stl",
    "humeral_growth_rail_M.stl",
    "full_arm_assembly_M.stl",
)

THIRD_PARTY_FORBIDDEN_IN_ZOE_PKG = {
    "numpy",
    "PIL",
    "Pillow",
    "matplotlib",
    "scipy",
    "pptx",
    "playwright",
    "ezdxf",
    "trimesh",
    "admesh",
    "open3d",
    "vtk",
}

METADATA_FLAG_REGEXES: dict[str, re.Pattern[str]] = {
    "medical_device_cleared": re.compile(
        r"""["']?medical_device_cleared["']?\s*[:=]\s*false\b""", re.IGNORECASE
    ),
    "clinical_action_authorized": re.compile(
        r"""["']?clinical_action_authorized["']?\s*[:=]\s*false\b""", re.IGNORECASE
    ),
    "cure_claim": re.compile(
        r"""["']?cure_claim["']?\s*[:=]\s*false\b""", re.IGNORECASE
    ),
    "sentience_claimed": re.compile(
        r"""["']?sentience_claimed["']?\s*[:=]\s*false\b""", re.IGNORECASE
    ),
    "executed": re.compile(
        r"""["']?executed["']?\s*[:=]\s*false\b""", re.IGNORECASE
    ),
    "tokens_used": re.compile(
        r"""["']?tokens_used["']?\s*[:=]\s*0\b""", re.IGNORECASE
    ),
}


@dataclass
class E2EContext:
    project_root: Path
    strict_publish: bool = False
    sys_python: Path = field(default_factory=lambda: Path("/usr/bin/python3"))
    sec_python: Path = field(default_factory=lambda: resolve_security_python())
    _cache: dict[str, Any] = field(default_factory=dict)


_CURRENT_CONTEXT: E2EContext | None = None


def resolve_security_python() -> Path:
    candidate = Path.home() / "security-tools" / "bin" / "python3"
    if candidate.exists():
        return candidate
    found = shutil.which("python3")
    if found:
        return Path(found)
    return Path("/usr/bin/python3")


def default_project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def set_context(ctx: E2EContext) -> None:
    global _CURRENT_CONTEXT
    _CURRENT_CONTEXT = ctx


def get_context() -> E2EContext:
    global _CURRENT_CONTEXT
    if _CURRENT_CONTEXT is None:
        _CURRENT_CONTEXT = E2EContext(project_root=default_project_root())
    return _CURRENT_CONTEXT


# ---------------------------------------------------------------------------
# R4 Framing, Metadata, and Leak Helpers
# ---------------------------------------------------------------------------
def contains_home_leak(text: str) -> list[str]:
    low = text.lower()
    return [tok for tok in LEAK_TOKENS if tok in low]


def missing_safety_metadata_flags(text: str) -> list[str]:
    return [k for k, pat in METADATA_FLAG_REGEXES.items() if not pat.search(text)]


def has_prototype_framing(text: str) -> bool:
    low = text.lower()
    return ("educational" in low) and ("research" in low) and ("prototype" in low)


def has_cpo_ot_notice(text: str) -> bool:
    low = text.lower()
    has_cpo = (
        "cpo" in low
        or "certified prosthetist-orthotist" in low
        or "prosthetist" in low
    )
    has_ot = (
        "occupational therapist" in low
        or "pediatric ot" in low
        or bool(re.search(r"\bot\b", low))
    )
    has_reg = (
        "regulatory" in low
        or "medical review" in low
        or "clinical" in low
    )
    return has_cpo and has_ot and has_reg


def assert_r4_text_complete(text: str, label: str, require_all_6_flags: bool = True) -> None:
    if not has_prototype_framing(text):
        raise AssertionError(
            f"{label}: missing Educational & Research Prototype framing"
        )
    if not has_cpo_ot_notice(text):
        raise AssertionError(
            f"{label}: missing licensed CPO / pediatric OT / regulatory review notice"
        )
    if require_all_6_flags:
        missing = missing_safety_metadata_flags(text)
        if missing:
            raise AssertionError(
                f"{label}: missing R4 safety metadata flag(s): {missing}"
            )


def flatten_to_text(obj: Any) -> str:
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        return " ".join(f"{k}={v}" for k, v in obj.items())
    if isinstance(obj, (list, tuple)):
        return " ".join(flatten_to_text(x) for x in obj)
    return str(obj)


# ---------------------------------------------------------------------------
# Pure-Stdlib Isolated Python (-I -S) Subprocess Runner & AST Audit
# ---------------------------------------------------------------------------
def run_isolated_stdlib(
    ctx: E2EContext, python_snippet: str, timeout: int = 30
) -> Any:
    """Execute snippet inside /usr/bin/python3 -I -S with project_root on sys.path.

    Snippet must assign JSON-serializable output to `RESULT`.
    """
    wrapper = (
        "import json, sys\n"
        f"sys.path.insert(0, {json.dumps(str(ctx.project_root))})\n"
        "RESULT = None\n"
        + python_snippet
        + "\nprint(json.dumps({'ok': True, 'result': RESULT}))\n"
    )
    proc = subprocess.run(
        [str(ctx.sys_python), "-I", "-S", "-c", wrapper],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=str(ctx.project_root),
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Isolated stdlib execution failed (rc={proc.returncode}):\n"
            f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )
    lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    if not lines:
        raise AssertionError("Isolated stdlib execution produced no JSON output")
    payload = json.loads(lines[-1])
    return payload["result"]


def audit_package_no_third_party_imports(pkg_dir: Path) -> list[str]:
    violations: list[str] = []
    if not pkg_dir.is_dir():
        raise AssertionError(f"Package directory missing: {pkg_dir}")
    py_files = sorted(pkg_dir.rglob("*.py"))
    if not py_files:
        raise AssertionError(f"No Python files found in {pkg_dir}")
    allowed_stdlib = getattr(sys, "stdlib_module_names", frozenset()) | {"__future__"}
    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if (
                        top in THIRD_PARTY_FORBIDDEN_IN_ZOE_PKG
                        or top == "importlib"
                        or (allowed_stdlib and top not in allowed_stdlib and top != "zoe_gentle_arm")
                    ):
                        violations.append(f"{py_file.name}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if (
                        top in THIRD_PARTY_FORBIDDEN_IN_ZOE_PKG
                        or top == "importlib"
                        or any(a.name == "import_module" for a in node.names)
                        or (allowed_stdlib and top not in allowed_stdlib and top != "zoe_gentle_arm")
                    ):
                        violations.append(f"{py_file.name}: from {node.module} import ...")
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in ("__import__", "import_module"):
                    violations.append(f"{py_file.name}: dynamic call {node.func.id}(...)")
                elif isinstance(node.func, ast.Attribute) and node.func.attr in ("import_module", "__import__"):
                    violations.append(f"{py_file.name}: dynamic call .{node.func.attr}(...)")
    return violations


# ---------------------------------------------------------------------------
# Binary STL Watertightness & Topology Parser
# ---------------------------------------------------------------------------
def verify_binary_stl(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    size_bytes = len(raw)
    if size_bytes < 84:
        raise AssertionError(f"{path.name}: STL too small ({size_bytes} bytes)")
    if size_bytes >= MAX_GITHUB_FILE_BYTES:
        raise AssertionError(f"{path.name}: STL >= 50 MiB ({size_bytes} bytes)")

    header_bytes = raw[:80]
    header_clean = header_bytes.split(b"\x00", 1)[0]
    try:
        header_text = header_clean.decode("ascii")
    except UnicodeDecodeError as exc:
        raise AssertionError(f"{path.name}: 80-byte header is not valid ASCII: {exc}") from exc

    if contains_home_leak(header_text):
        raise AssertionError(f"{path.name}: home path leak in 80-byte STL header")

    (tri_count,) = struct.unpack_from("<I", raw, 80)
    expected_size = 84 + 50 * tri_count
    if tri_count < 12 or size_bytes != expected_size:
        raise AssertionError(
            f"{path.name}: invalid binary STL size {size_bytes} != {expected_size} (tris={tri_count})"
        )

    directed: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = {}
    undirected: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = {}
    edge_tris: dict[tuple[tuple[float, float, float], tuple[float, float, float]], list[int]] = {}
    tri_vol6: list[float] = []
    degenerate = 0
    vol6 = 0.0
    min_pt = [math.inf, math.inf, math.inf]
    max_pt = [-math.inf, -math.inf, -math.inf]

    def q(v: tuple[float, float, float]) -> tuple[float, float, float]:
        return (round(v[0], 5), round(v[1], 5), round(v[2], 5))

    offset = 84
    for t_idx in range(tri_count):
        vals = struct.unpack_from("<12fH", raw, offset)
        offset += 50
        if not all(math.isfinite(x) for x in vals[:12]):
            raise AssertionError(f"{path.name}: non-finite float in STL facet")
        v0 = vals[3:6]
        v1 = vals[6:9]
        v2 = vals[9:12]
        for v in (v0, v1, v2):
            for i in range(3):
                if v[i] < min_pt[i]:
                    min_pt[i] = v[i]
                if v[i] > max_pt[i]:
                    max_pt[i] = v[i]

        ax, ay, az = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        bx, by, bz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        cx, cy, cz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
        area = 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)

        t_vol6 = (
            v0[0] * (v1[1] * v2[2] - v1[2] * v2[1])
            + v0[1] * (v1[2] * v2[0] - v1[0] * v2[2])
            + v0[2] * (v1[0] * v2[1] - v1[1] * v2[0])
        )
        vol6 += t_vol6
        tri_vol6.append(t_vol6)

        p0, p1, p2 = q(v0), q(v1), q(v2)
        if area <= 1e-12 or p0 == p1 or p1 == p2 or p2 == p0:
            degenerate += 1

        for u, w in ((p0, p1), (p1, p2), (p2, p0)):
            directed[(u, w)] = directed.get((u, w), 0) + 1
            ek = (u, w) if u < w else (w, u)
            undirected[ek] = undirected.get(ek, 0) + 1
            edge_tris.setdefault(ek, []).append(t_idx)

    parent = list(range(tri_count))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for t_list in edge_tris.values():
        if len(t_list) > 1:
            r0 = _find(t_list[0])
            for t_other in t_list[1:]:
                r_other = _find(t_other)
                if r0 != r_other:
                    parent[r_other] = r0

    comp_vol6: dict[int, float] = {}
    for t_idx, tv6 in enumerate(tri_vol6):
        r = _find(t_idx)
        comp_vol6[r] = comp_vol6.get(r, 0.0) + tv6
    component_volumes_mm3 = [v6 / 6.0 for v6 in comp_vol6.values()]
    min_component_volume_mm3 = (
        min(component_volumes_mm3) if component_volumes_mm3 else 0.0
    )

    open_edges = sum(1 for c in undirected.values() if c == 1)
    non_manifold_edges = sum(1 for c in undirected.values() if c > 2)
    orientation_errors = sum(
        1
        for (u, w) in undirected
        if directed.get((u, w), 0) != 1 or directed.get((w, u), 0) != 1
    )

    extents = (
        max_pt[0] - min_pt[0],
        max_pt[1] - min_pt[1],
        max_pt[2] - min_pt[2],
    )

    return {
        "name": path.name,
        "tri_count": tri_count,
        "size_bytes": size_bytes,
        "header_text": header_text,
        "open_edges": open_edges,
        "non_manifold_edges": non_manifold_edges,
        "orientation_errors": orientation_errors,
        "degenerate_tris": degenerate,
        "signed_volume_mm3": vol6 / 6.0,
        "component_count": len(component_volumes_mm3),
        "min_component_volume_mm3": min_component_volume_mm3,
        "bbox_mm": (tuple(min_pt), tuple(max_pt)),
        "extents_mm": extents,
    }


def get_all_stl_stats(ctx: E2EContext) -> dict[str, dict[str, Any]]:
    cached = ctx._cache.get("stl_stats")
    if cached is not None:
        return cached
    stl_dir = ctx.project_root / "cad" / "stl"
    if not stl_dir.is_dir():
        raise AssertionError(f"Missing STL directory: {stl_dir}")
    files = sorted(stl_dir.glob("*.stl"))
    if not files:
        raise AssertionError(f"No .stl files found in {stl_dir}")
    stats = {f.name: verify_binary_stl(f) for f in files}
    ctx._cache["stl_stats"] = stats
    return stats


# ---------------------------------------------------------------------------
# Pure-Python AC1009 DXF Parser
# ---------------------------------------------------------------------------
DXF_NUMERIC_CODES = {10, 20, 30, 11, 21, 31, 40, 41, 42, 50, 51}


def parse_dxf_file(path: Path) -> dict[str, Any]:
    raw_text = path.read_text(encoding="utf-8", errors="replace")
    lines = raw_text.splitlines()
    if len(lines) < 4 or len(lines) % 2 != 0:
        raise AssertionError(
            f"{path.name}: DXF line count ({len(lines)}) is invalid or odd"
        )

    pairs: list[tuple[int, str]] = []
    numeric_errors: list[str] = []
    for idx in range(0, len(lines), 2):
        code_str = lines[idx].strip()
        val_str = lines[idx + 1].rstrip("\r\n")
        try:
            code = int(code_str)
        except ValueError as exc:
            raise AssertionError(
                f"{path.name}: non-integer DXF group code {code_str!r} at line {idx + 1}"
            ) from exc
        if code in DXF_NUMERIC_CODES:
            try:
                num = float(val_str.strip())
                if not math.isfinite(num):
                    numeric_errors.append(f"line {idx + 2}: non-finite {val_str!r}")
            except ValueError:
                numeric_errors.append(f"line {idx + 2}: non-float {val_str!r}")
        pairs.append((code, val_str))

    if pairs[-1] != (0, "EOF"):
        raise AssertionError(
            f"{path.name}: DXF does not end with (0, 'EOF'), got {pairs[-1]!r}"
        )

    acadver = ""
    insunits = ""
    layers: set[str] = set()
    entities: list[dict[str, Any]] = []
    texts: list[str] = []
    min_x, min_y = math.inf, math.inf
    max_x, max_y = -math.inf, -math.inf

    section: str | None = None
    i = 0
    n = len(pairs)
    current_var: str | None = None
    in_layer_entry = False
    current_entity: dict[str, Any] | None = None
    in_polyline = False
    polyline_vertices = 0
    polyline_errors: list[str] = []

    def flush_entity() -> None:
        nonlocal current_entity
        if current_entity is not None:
            entities.append(current_entity)
            current_entity = None

    while i < n:
        code, val = pairs[i]
        v_strip = val.strip()

        if code == 0 and v_strip == "SECTION":
            if i + 1 < n and pairs[i + 1][0] == 2:
                section = pairs[i + 1][1].strip().upper()
                i += 2
                continue
        elif code == 0 and v_strip == "ENDSEC":
            flush_entity()
            in_layer_entry = False
            section = None
            i += 1
            continue

        if section == "HEADER":
            if code == 9:
                current_var = v_strip
            elif current_var == "$ACADVER" and code == 1:
                acadver = v_strip
            elif current_var == "$INSUNITS" and code == 70:
                insunits = v_strip
        elif section == "TABLES":
            if code == 0 and v_strip == "LAYER":
                in_layer_entry = True
            elif code == 0:
                in_layer_entry = False
            elif in_layer_entry and code == 2:
                layers.add(v_strip)
        elif section == "ENTITIES":
            if code == 0:
                flush_entity()
                if v_strip == "POLYLINE":
                    if in_polyline:
                        polyline_errors.append("Nested POLYLINE without SEQEND")
                    in_polyline = True
                    polyline_vertices = 0
                elif v_strip == "VERTEX":
                    if not in_polyline:
                        polyline_errors.append("Orphaned VERTEX outside POLYLINE")
                    else:
                        polyline_vertices += 1
                elif v_strip == "SEQEND":
                    if not in_polyline:
                        polyline_errors.append("Orphaned SEQEND without POLYLINE")
                    else:
                        if polyline_vertices < 2:
                            polyline_errors.append(
                                f"POLYLINE closed with only {polyline_vertices} VERTEX records"
                            )
                        in_polyline = False
                        polyline_vertices = 0
                if v_strip not in ("SEQEND",):
                    current_entity = {"type": v_strip, "layer": "0", "text": ""}
            elif current_entity is not None:
                if code == 8:
                    current_entity["layer"] = v_strip
                elif code in (1, 3):
                    current_entity["text"] += val
                    texts.append(val)
                elif code in (10, 11):
                    try:
                        x = float(v_strip)
                        if math.isfinite(x):
                            min_x = min(min_x, x)
                            max_x = max(max_x, x)
                    except ValueError:
                        pass
                elif code in (20, 21):
                    try:
                        y = float(v_strip)
                        if math.isfinite(y):
                            min_y = min(min_y, y)
                            max_y = max(max_y, y)
                    except ValueError:
                        pass
        i += 1

    if in_polyline:
        polyline_errors.append("Unclosed POLYLINE at EOF")

    bbox = None
    if math.isfinite(min_x) and math.isfinite(max_x) and math.isfinite(min_y) and math.isfinite(max_y):
        bbox = (min_x, min_y, max_x, max_y)

    return {
        "name": path.name,
        "acadver": acadver,
        "insunits": insunits,
        "layers": sorted(layers),
        "entities": entities,
        "texts": texts,
        "bbox": bbox,
        "raw_text": raw_text,
        "polyline_errors": polyline_errors,
        "numeric_errors": numeric_errors,
        "pair_count": len(pairs),
    }


def get_all_parsed_dxfs(ctx: E2EContext) -> dict[str, dict[str, Any]]:
    cached = ctx._cache.get("dxf_parsed")
    if cached is not None:
        return cached
    dxf_dir = ctx.project_root / "dxf"
    if not dxf_dir.is_dir():
        raise AssertionError(f"Missing dxf directory: {dxf_dir}")
    out: dict[str, dict[str, Any]] = {}
    for fname in REQUIRED_DXF_FILES:
        fpath = dxf_dir / fname
        if not fpath.is_file():
            raise AssertionError(f"Missing required DXF file: {fpath}")
        out[fname] = parse_dxf_file(fpath)
    ctx._cache["dxf_parsed"] = out
    return out


# ---------------------------------------------------------------------------
# OpenSCAD Lexer & Parameter Inspector
# ---------------------------------------------------------------------------
SCAD_CSG_RE = re.compile(
    r"\b(cylinder|cube|sphere|polyhedron|linear_extrude|rotate_extrude|hull|difference|union|intersection)\b"
)
SCAD_ASSIGN_RE = re.compile(r"(?m)^\s*([A-Za-z_][A-Za-z0-9_$]*)\s*=\s*([-+]?\d+(?:\.\d+)?)\s*;")
SCAD_FN_RE = re.compile(r"\$fn\s*=\s*([^;\n]+);")


def strip_scad_comments_and_strings(src: str) -> str:
    out: list[str] = []
    i = 0
    n = len(src)
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n:
                if src[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if src[i] == '"':
                    i += 1
                    break
                i += 1
        elif ch == "/" and nxt == "/":
            i += 2
            while i < n and src[i] != "\n":
                i += 1
        elif ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (src[i] == "*" and src[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def verify_scad_file(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        raise AssertionError(f"{path.name}: empty .scad file")
    if contains_home_leak(raw):
        raise AssertionError(f"{path.name}: home path leak in .scad file")

    clean = strip_scad_comments_and_strings(raw)
    stack: list[str] = []
    pairs = {"{": "}", "(": ")", "[": "]"}
    closing = {v: k for k, v in pairs.items()}
    for ch in clean:
        if ch in pairs:
            stack.append(ch)
        elif ch in closing:
            if not stack or stack[-1] != closing[ch]:
                raise AssertionError(f"{path.name}: unbalanced delimiter {ch!r}")
            stack.pop()
    if stack:
        raise AssertionError(f"{path.name}: unclosed delimiters at EOF: {stack}")

    has_module_or_param = ("module " in clean) or ("function " in clean) or bool(SCAD_ASSIGN_RE.search(clean))
    has_csg = bool(SCAD_CSG_RE.search(clean))
    fn_vals: list[int] = []
    for m in SCAD_FN_RE.finditer(clean):
        fn_vals.extend(int(d) for d in re.findall(r"\b(\d+)\b", m.group(1)))
    scalars = {m.group(1): float(m.group(2)) for m in SCAD_ASSIGN_RE.finditer(clean)}

    return {
        "name": path.name,
        "raw": raw,
        "clean": clean,
        "has_module_or_param": has_module_or_param,
        "has_csg": has_csg,
        "fn_vals": fn_vals,
        "scalars": scalars,
    }


# ---------------------------------------------------------------------------
# PNG Verification (via PIL)
# ---------------------------------------------------------------------------
def inspect_png_image(path: Path) -> dict[str, Any]:
    from PIL import Image, ImageStat

    data = path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(f"{path.name}: invalid PNG magic header")
    if len(data) >= MAX_GITHUB_FILE_BYTES:
        raise AssertionError(f"{path.name}: PNG >= 50 MiB")
    with Image.open(path) as img:
        img.load()
        rgb = img.convert("RGB")
        w, h = rgb.size
        stat = ImageStat.Stat(rgb)
        extrema = rgb.getextrema()
        stddev = max((math.sqrt(max(0.0, v)) for v in stat.var), default=0.0)
    return {
        "name": path.name,
        "width": w,
        "height": h,
        "extrema": extrema,
        "max_stddev": stddev,
        "size_bytes": len(data),
    }


# ---------------------------------------------------------------------------
# Ephemeral Local HTTP Server + Playwright Headless Chrome Sub-Runner
# ---------------------------------------------------------------------------
class _QuietStaticHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/favicon.ico":
            fav = Path(self.directory) / "favicon.ico"
            if not fav.is_file():
                self.send_response(204)
                self.end_headers()
                return
        super().do_GET()

    def log_message(self, format: str, *args: Any) -> None:
        return


def _start_ephemeral_server(root_dir: Path) -> tuple[socketserver.ThreadingTCPServer, int, threading.Thread]:
    handler = functools.partial(_QuietStaticHandler, directory=str(root_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = int(server.server_address[1])
    if port in FORBIDDEN_PORTS:
        server.server_close()
        raise AssertionError(f"Ephemeral server bound forbidden port {port}")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port, thread


_PW_WORKER_CODE = r'''
import json, sys, os
from pathlib import Path
from playwright.sync_api import sync_playwright

cfg = json.loads(sys.stdin.read())
base_url = cfg["base_url"]
out_dir = Path(cfg["out_dir"])

def setup_listeners(page, base_url):
    rec = {
        "console_errors": [],
        "page_errors": [],
        "external_requests": [],
        "failed_responses": [],
        "stl_fetches": [],
        "all_requests": [],
    }
    def on_console(msg):
        if msg.type == "error":
            rec["console_errors"].append(msg.text)
    def on_pageerror(err):
        rec["page_errors"].append(str(err))
    def on_request(req):
        url = req.url
        rec["all_requests"].append(url)
        if not (url.startswith(base_url) or url.startswith("data:") or url.startswith("blob:")):
            rec["external_requests"].append(url)
    def on_response(resp):
        url = resp.url
        status = resp.status
        if url.lower().endswith(".stl"):
            rec["stl_fetches"].append({"url": url, "status": status})
        if status >= 400:
            rec["failed_responses"].append({"url": url, "status": status})
    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("request", on_request)
    page.on("response", on_response)
    return rec

result = {"index": {}, "viewer": {}}

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path="/usr/bin/google-chrome",
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    try:
        # ---------------- INDEX.HTML ----------------
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.add_init_script("""
            window.__autoPlayDetected = false;
            const origAudioCtx = window.AudioContext || window.webkitAudioContext;
            if (origAudioCtx) {
                window.AudioContext = class extends origAudioCtx {
                    constructor(...a) { window.__autoPlayDetected = true; super(...a); }
                };
            }
            const origPlay = HTMLMediaElement.prototype.play;
            HTMLMediaElement.prototype.play = function(...a) {
                window.__autoPlayDetected = true;
                return origPlay.apply(this, a);
            };
        """)
        rec_idx = setup_listeners(page, base_url)
        resp = page.goto(f"{base_url}/index.html", wait_until="networkidle", timeout=20000)
        page.wait_for_timeout(300)
        idx_status = resp.status if resp else 0
        body_initial = page.inner_text("body")
        autoplay_dom_count = page.evaluate(
            "document.querySelectorAll('video[autoplay], audio[autoplay]').length"
        )
        autoplay_runtime = page.evaluate("Boolean(window.__autoPlayDetected)")

        # Semantic control discovery on index.html
        sliders = page.evaluate("""() => {
            return Array.from(document.querySelectorAll('input[type="range"], input[type="number"]')).map((el, i) => {
                const labels = el.labels ? Array.from(el.labels).map(l => l.innerText).join(' ') : '';
                const parentText = el.parentElement ? el.parentElement.innerText : '';
                return {
                    idx: i,
                    type: el.type,
                    id: el.id || '',
                    name: el.name || '',
                    aria: el.getAttribute('aria-label') || '',
                    min: el.min || '0',
                    max: el.max || '100',
                    val: el.value || '0',
                    hint: (labels + ' ' + parentText + ' ' + (el.id||'') + ' ' + (el.name||'') + ' ' + (el.getAttribute('aria-label')||'')).toLowerCase()
                };
            });
        }""")

        tension_slider = None
        tau_slider = None
        for s in sliders:
            h = s["hint"]
            if tension_slider is None and any(k in h for k in ("tension", "force", "pull", "input", "newton", "load")):
                tension_slider = s
            elif tau_slider is None and any(k in h for k in ("tau", "threshold", "kloster", "a_tau", "pressure")):
                tau_slider = s
        if tension_slider is None and sliders:
            # Prefer slider with max > 2.0
            for s in sliders:
                try:
                    if float(s["max"]) > 2.0:
                        tension_slider = s
                        break
                except Exception:
                    pass
            if tension_slider is None:
                tension_slider = sliders[0]
        if tau_slider is None and len(sliders) >= 2:
            for s in sliders:
                if tension_slider is None or s["idx"] != tension_slider["idx"]:
                    tau_slider = s
                    break

        def set_slider_idx(s_idx, new_val):
            page.evaluate("""([idx, val]) => {
                const els = document.querySelectorAll('input[type="range"], input[type="number"]');
                const el = els[idx];
                if (!el) return;
                el.value = String(val);
                el.dispatchEvent(new Event('input', {bubbles: true}));
                el.dispatchEvent(new Event('change', {bubbles: true}));
            }""", [s_idx, new_val])
            page.wait_for_timeout(120)
            return page.inner_text("body")

        text_tension_min = body_initial
        text_tension_max = body_initial
        if tension_slider is not None:
            s_min = float(tension_slider["min"] or 0)
            s_max = float(tension_slider["max"] or 25)
            text_tension_min = set_slider_idx(tension_slider["idx"], s_min)
            text_tension_max = set_slider_idx(tension_slider["idx"], max(s_max, min(s_max, 25.0)) if s_max >= 5 else 20.0)

        text_tau_low = body_initial
        text_tau_high = body_initial
        if tau_slider is not None:
            t_min = float(tau_slider["min"] or 0.0)
            t_max = float(tau_slider["max"] or 1.0)
            text_tau_low = set_slider_idx(tau_slider["idx"], t_min)
            text_tau_high = set_slider_idx(tau_slider["idx"], t_max)

        # Also check clickable tactile cells or preset buttons for A_tau / mode switching
        buttons_info = page.evaluate("""() => {
            return Array.from(document.querySelectorAll('button, [role="button"], select')).map((el, i) => ({
                idx: i,
                tag: el.tagName.toLowerCase(),
                text: (el.innerText || el.getAttribute('aria-label') || el.id || '').trim().toLowerCase()
            }));
        }""")
        mode_texts = []
        for b in buttons_info:
            if b["tag"] == "button" and any(k in b["text"] for k in ("full", "above", "elbow", "transradial", "overload", "startle", "pet", "spike", "reset")):
                try:
                    page.locator("button, [role='button'], select").nth(b["idx"]).click(timeout=2000)
                    page.wait_for_timeout(120)
                    mode_texts.append(page.inner_text("body"))
                except Exception:
                    pass
            elif b["tag"] == "select":
                opts = page.evaluate("""(idx) => {
                    const el = document.querySelectorAll('button, [role="button"], select')[idx];
                    return Array.from(el.options).map(o => o.value);
                }""", b["idx"])
                for ov in opts[:3]:
                    try:
                        page.locator("button, [role='button'], select").nth(b["idx"]).select_option(ov)
                        page.wait_for_timeout(120)
                        mode_texts.append(page.inner_text("body"))
                    except Exception:
                        pass

        result["index"] = {
            "status": idx_status,
            "body_initial": body_initial,
            "autoplay_dom_count": autoplay_dom_count,
            "autoplay_runtime": autoplay_runtime,
            "sliders": sliders,
            "tension_slider": tension_slider,
            "tau_slider": tau_slider,
            "text_tension_min": text_tension_min,
            "text_tension_max": text_tension_max,
            "text_tau_low": text_tau_low,
            "text_tau_high": text_tau_high,
            "mode_texts": mode_texts,
            "listeners": rec_idx,
        }
        ctx.close()

        # ---------------- VIEWER.HTML ----------------
        ctx_v = browser.new_context(viewport={"width": 1440, "height": 900})
        page_v = ctx_v.new_page()
        page_v.add_init_script("""
            window.__autoPlayDetected = false;
            const origPlay = HTMLMediaElement.prototype.play;
            HTMLMediaElement.prototype.play = function(...a) {
                window.__autoPlayDetected = true;
                return origPlay.apply(this, a);
            };
        """)
        rec_v = setup_listeners(page_v, base_url)
        resp_v = page_v.goto(f"{base_url}/viewer.html", wait_until="networkidle", timeout=25000)
        page_v.wait_for_timeout(600)
        v_status = resp_v.status if resp_v else 0
        v_body = page_v.inner_text("body")
        v_autoplay_dom = page_v.evaluate(
            "document.querySelectorAll('video[autoplay], audio[autoplay]').length"
        )
        v_autoplay_rt = page_v.evaluate("Boolean(window.__autoPlayDetected)")

        canvas_info = page_v.evaluate("""() => {
            const c = document.querySelector('canvas');
            if (!c) return null;
            const rect = c.getBoundingClientRect();
            let hasWebGL = false;
            let has2D = false;
            try {
                hasWebGL = Boolean(c.getContext('webgl2') || c.getContext('webgl') || c.getContext('experimental-webgl'));
            } catch (e) {}
            try {
                if (!hasWebGL) has2D = Boolean(c.getContext('2d'));
            } catch (e) {}
            return {width: rect.width, height: rect.height, cw: c.width, ch: c.height, hasWebGL: hasWebGL, hasContext: hasWebGL || has2D};
        }""")

        shot_initial = str(out_dir / "viewer_initial.png")
        if canvas_info and canvas_info["width"] > 0 and canvas_info["height"] > 0:
            page_v.locator("canvas").first.screenshot(path=shot_initial)

        # Pointer drag (orbit) on canvas
        if canvas_info and canvas_info["width"] > 20 and canvas_info["height"] > 20:
            cx = canvas_info["width"] * 0.5
            cy = canvas_info["height"] * 0.5
            box = page_v.locator("canvas").first.bounding_box()
            if box:
                mx, my = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                page_v.mouse.move(mx, my)
                page_v.mouse.down()
                page_v.mouse.move(mx + 60, my - 35, steps=5)
                page_v.mouse.up()
                page_v.wait_for_timeout(200)

        # Semantically discover selects, buttons, sliders on viewer.html and switch parts/sizes
        v_selects = page_v.evaluate("""() => {
            return Array.from(document.querySelectorAll('select')).map((el, i) => ({
                idx: i,
                id: el.id || '',
                name: el.name || '',
                value: el.value || '',
                options: Array.from(el.options).map(o => ({value: o.value, text: o.text.trim()}))
            }));
        }""")
        switched_parts = []
        for sel in v_selects:
            for opt in sel["options"]:
                if opt["value"] != sel["value"]:
                    try:
                        page_v.locator("select").nth(sel["idx"]).select_option(opt["value"])
                        page_v.wait_for_load_state("networkidle", timeout=10000)
                        page_v.wait_for_timeout(400)
                        switched_parts.append(opt["value"])
                        break
                    except Exception:
                        pass

        # Also click/check radio selectors and part/size/explode buttons if present
        v_radios = page_v.evaluate("""() => {
            return Array.from(document.querySelectorAll('input[type="radio"]')).map((el, i) => {
                const labels = el.labels ? Array.from(el.labels).map(l => l.innerText).join(' ') : '';
                const parentText = el.parentElement ? el.parentElement.innerText : '';
                return {
                    idx: i,
                    name: el.name || '',
                    value: el.value || '',
                    checked: Boolean(el.checked),
                    text: (labels + ' ' + parentText + ' ' + (el.value || '') + ' ' + (el.id || '') + ' ' + (el.getAttribute('aria-label') || '')).trim().toLowerCase()
                };
            });
        }""")
        for vr in v_radios:
            if not vr["checked"]:
                try:
                    loc = page_v.locator('input[type="radio"]').nth(vr["idx"])
                    try:
                        loc.click(timeout=2000)
                    except Exception:
                        loc.check(force=True, timeout=2000)
                    page_v.wait_for_load_state("networkidle", timeout=10000)
                    page_v.wait_for_timeout(250)
                    switched_parts.append(vr["value"] or vr["text"] or f"radio-{vr['idx']}")
                except Exception:
                    pass

        v_buttons = page_v.evaluate("""() => {
            return Array.from(document.querySelectorAll('button, [role="button"], [role="radio"]')).map((el, i) => ({
                idx: i,
                text: (el.innerText || el.getAttribute('aria-label') || '').trim().toLowerCase()
            }));
        }""")
        for vb in v_buttons:
            if any(
                k in vb["text"]
                for k in (
                    "full", "above", "elbow", "upper", "extension", "transradial",
                    "small", "medium", "large", "4-6", "7-9", "10-12",
                    "4\u20136", "7\u20139", "10\u201312",
                    "socket", "hand", "palm", "clutch", "liner", "explode", "reset",
                )
            ):
                try:
                    page_v.locator('button, [role="button"], [role="radio"]').nth(vb["idx"]).click(timeout=2000)
                    page_v.wait_for_load_state("networkidle", timeout=10000)
                    page_v.wait_for_timeout(250)
                    switched_parts.append(vb["text"])
                except Exception:
                    pass

        # Exercise viewer range sliders (e.g., explode)
        v_ranges = page_v.evaluate("document.querySelectorAll('input[type=\"range\"]').length")
        for r_idx in range(v_ranges):
            page_v.evaluate("""(idx) => {
                const el = document.querySelectorAll('input[type="range"]')[idx];
                el.value = el.max || '1';
                el.dispatchEvent(new Event('input', {bubbles: true}));
                el.dispatchEvent(new Event('change', {bubbles: true}));
            }""", r_idx)
            page_v.wait_for_timeout(150)

        shot_after = str(out_dir / "viewer_after.png")
        if canvas_info and canvas_info["width"] > 0 and canvas_info["height"] > 0:
            page_v.locator("canvas").first.screenshot(path=shot_after)

        v_body_after = page_v.inner_text("body")

        # Mobile responsive viewport check
        page_v.set_viewport_size({"width": 375, "height": 812})
        page_v.wait_for_timeout(200)
        canvas_mobile = page_v.evaluate("""() => {
            const c = document.querySelector('canvas');
            if (!c) return null;
            const rect = c.getBoundingClientRect();
            return {width: rect.width, height: rect.height};
        }""")

        result["viewer"] = {
            "status": v_status,
            "body_text": v_body,
            "body_after": v_body_after,
            "autoplay_dom_count": v_autoplay_dom,
            "autoplay_runtime": v_autoplay_rt,
            "canvas_info": canvas_info,
            "canvas_mobile": canvas_mobile,
            "shot_initial": shot_initial if Path(shot_initial).exists() else None,
            "shot_after": shot_after if Path(shot_after).exists() else None,
            "selects": v_selects,
            "radios": v_radios,
            "switched_parts": switched_parts,
            "listeners": rec_v,
        }
        ctx_v.close()
    finally:
        browser.close()

print(json.dumps(result))
'''


def run_playwright_audit(ctx: E2EContext) -> dict[str, Any]:
    cached = ctx._cache.get("playwright_audit")
    if cached is not None:
        return cached

    server, port, _thread = _start_ephemeral_server(ctx.project_root)
    base_url = f"http://127.0.0.1:{port}"
    try:
        with tempfile.TemporaryDirectory(prefix="zoe_e2e_pw_") as tmp_dir:
            cfg = {"base_url": base_url, "out_dir": tmp_dir}
            proc = subprocess.run(
                [str(ctx.sec_python), "-c", _PW_WORKER_CODE],
                input=json.dumps(cfg),
                capture_output=True,
                text=True,
                timeout=90,
            )
            if proc.returncode != 0:
                raise AssertionError(
                    f"Playwright worker failed (rc={proc.returncode}):\n"
                    f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
                )
            lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
            data = json.loads(lines[-1])

            # Inspect canvas screenshots before TemporaryDirectory cleanup
            viewer = data.get("viewer", {})
            for key in ("shot_initial", "shot_after"):
                shot_path = viewer.get(key)
                if shot_path and Path(shot_path).is_file():
                    viewer[f"{key}_stats"] = inspect_png_image(Path(shot_path))
                else:
                    viewer[f"{key}_stats"] = None
    finally:
        server.shutdown()
        server.server_close()

    ctx._cache["playwright_audit"] = data
    return data


# ---------------------------------------------------------------------------
# PPTX XML + python-pptx + LibreOffice + pdftoppm Verifier
# ---------------------------------------------------------------------------
_PPTX_INSPECT_CODE = r'''
import json, sys
from pptx import Presentation

prs = Presentation(sys.argv[1])
slides = []
for idx, slide in enumerate(prs.slides, start=1):
    texts = []
    pic_count = 0
    placeholder_trash = []
    for shape in slide.shapes:
        if shape.shape_type == 13:  # PICTURE
            pic_count += 1
        if shape.has_text_frame:
            t = shape.text_frame.text.strip()
            if t:
                texts.append(t)
                if "click to add" in t.lower():
                    placeholder_trash.append(t)
        if shape.has_table:
            for row in shape.table.rows:
                for cell in row.cells:
                    ct = cell.text.strip()
                    if ct:
                        texts.append(ct)
    notes_text = ""
    if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
        notes_text = slide.notes_slide.notes_text_frame.text.strip()
    slides.append({
        "index": idx,
        "text": "\n".join(texts),
        "notes": notes_text,
        "picture_count": pic_count,
        "placeholder_trash": placeholder_trash,
    })

print(json.dumps({
    "slide_count": len(prs.slides),
    "slides": slides,
}))
'''


def _extract_xml_text(xml_bytes: bytes) -> str:
    root = ET.fromstring(xml_bytes)
    parts: list[str] = []
    for elem in root.iter():
        if elem.text and elem.text.strip():
            parts.append(elem.text.strip())
    return "\n".join(parts)


def inspect_pptx_and_render(ctx: E2EContext) -> dict[str, Any]:
    cached = ctx._cache.get("pptx_audit")
    if cached is not None:
        return cached

    pptx_path = ctx.project_root / "docs" / "Zoe_Gentle_Arm_Showcase.pptx"
    if not pptx_path.is_file():
        raise AssertionError(f"Missing PPTX deck: {pptx_path}")
    size_bytes = pptx_path.stat().st_size
    if size_bytes >= MAX_GITHUB_FILE_BYTES:
        raise AssertionError(f"PPTX >= 50 MiB ({size_bytes} bytes)")

    # 1. Pure-stdlib zipfile XML audit (including leak scan across all XML members)
    xml_leaks: list[str] = []
    media_entries: list[str] = []
    xml_slide_texts: list[str] = []
    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = zf.namelist()
        slide_names = sorted(
            [n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)],
            key=lambda s: int(re.search(r"(\d+)", s).group(1)),
        )
        for sn in slide_names:
            xml_slide_texts.append(_extract_xml_text(zf.read(sn)))
        for n in names:
            if n.startswith("ppt/media/"):
                media_entries.append(n)
            if n.endswith(".xml") or n.endswith(".rels"):
                content = zf.read(n).decode("utf-8", errors="replace")
                leaks = contains_home_leak(content)
                if leaks:
                    xml_leaks.append(f"{n}: {leaks}")

    # 2. python-pptx inspection via security-tools python3
    proc = subprocess.run(
        [str(ctx.sec_python), "-c", _PPTX_INSPECT_CODE, str(pptx_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"python-pptx inspection failed (rc={proc.returncode}): {proc.stderr}"
        )
    pptx_meta = json.loads(proc.stdout.strip().splitlines()[-1])

    # 3. LibreOffice headless -> PDF -> pdftoppm PNG in isolated HOME
    from PIL import Image, ImageChops, ImageStat

    slide_png_stats: list[dict[str, Any]] = []
    adjacent_diffs: list[float] = []
    with tempfile.TemporaryDirectory(prefix="zoe_e2e_lo_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        lo_home = tmp_path / "lo_home"
        out_dir = tmp_path / "out"
        lo_home.mkdir()
        out_dir.mkdir()

        env = os.environ.copy()
        env["HOME"] = str(lo_home)
        lo_cmd = [
            "soffice",
            "--headless",
            "--norestore",
            "--nolockcheck",
            "--nodefault",
            "--nofirststartwizard",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out_dir),
            str(pptx_path),
        ]
        lo_proc = subprocess.run(
            lo_cmd, capture_output=True, text=True, env=env, timeout=120
        )
        if lo_proc.returncode != 0:
            raise AssertionError(
                f"LibreOffice PDF conversion failed (rc={lo_proc.returncode}): "
                f"STDOUT={lo_proc.stdout}\nSTDERR={lo_proc.stderr}"
            )
        pdf_path = out_dir / f"{pptx_path.stem}.pdf"
        if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            raise AssertionError(f"Expected PDF missing or empty: {pdf_path}")

        ppm_cmd = ["pdftoppm", "-png", "-r", "150", str(pdf_path), str(out_dir / "slide")]
        ppm_proc = subprocess.run(ppm_cmd, capture_output=True, text=True, timeout=120)
        if ppm_proc.returncode != 0:
            raise AssertionError(
                f"pdftoppm PNG rendering failed (rc={ppm_proc.returncode}): {ppm_proc.stderr}"
            )

        png_files = sorted(
            out_dir.glob("slide-*.png"),
            key=lambda p: int(re.search(r"(\d+)", p.stem).group(1)),
        )
        prev_img = None
        for pf in png_files:
            info = inspect_png_image(pf)
            slide_png_stats.append(info)
            with Image.open(pf) as im:
                rgb = im.convert("RGB")
                if prev_img is not None:
                    if prev_img.size == rgb.size:
                        diff = ImageChops.difference(prev_img, rgb)
                        diff_mean = max(ImageStat.Stat(diff).mean)
                    else:
                        diff_mean = 1.0
                    adjacent_diffs.append(diff_mean)
                prev_img = rgb.copy()

    result = {
        "size_bytes": size_bytes,
        "xml_leaks": xml_leaks,
        "media_entries": media_entries,
        "xml_slide_texts": xml_slide_texts,
        "slide_count": pptx_meta["slide_count"],
        "slides": pptx_meta["slides"],
        "slide_png_stats": slide_png_stats,
        "adjacent_diffs": adjacent_diffs,
    }
    ctx._cache["pptx_audit"] = result
    return result


# ---------------------------------------------------------------------------
# Workspace Tree Helpers
# ---------------------------------------------------------------------------
def iter_project_files(
    root: Path,
    exclude_git: bool = True,
    exclude_pycache: bool = True,
    exclude_tests_e2e: bool = False,
) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if exclude_git and d == ".git":
                continue
            if exclude_pycache and d in ("__pycache__", ".pytest_cache"):
                continue
            if exclude_tests_e2e and rel_dir == Path(".") and d == "tests_e2e":
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs
        for fname in sorted(filenames):
            if exclude_pycache and fname.endswith(".pyc"):
                continue
            out.append(Path(dirpath) / fname)
    return out


_OUTPUT_FORCE_KW_RE = re.compile(
    r"(?:fingertip(?:\s+force)?|tip\s+force|output\s+force|delivered(?:\s+force)?|"
    r"pinch\s+force|stroke\s+force|contact\s+force|clamped\s+force|clutch\s+output)"
)
_A_TAU_KW_RE = re.compile(
    r"(?:\ba[\s_]*(?:tau|τ)\b|accessible\s+(?:volume|cells)|\bkloster\b)"
)
_A_TAU_PAREN_RE = re.compile(r"(\ba[\s_]*(?:tau|τ))\s*\([^)\n]{0,20}\)")


def extract_force_readouts_N(text: str) -> list[float]:
    """Semantically extract numeric Newton output force readouts from rendered UI text.

    Focuses on segments/phrases referencing fingertip/tip/output/delivered/clamp/clutch force
    so input tension labels (e.g., 'Applied Input: 15.0 N') on the same line are not
    mistaken for output fingertip force.
    """
    forces: list[float] = []
    for line in text.splitlines():
        for seg in re.split(r"[|;]|,\s*(?=[a-zA-Z])", line.lower()):
            m_kw = _OUTPUT_FORCE_KW_RE.search(seg)
            if m_kw:
                tail = seg[m_kw.start():]
                matches = [
                    float(m.group(1))
                    for m in re.finditer(r"(-?\d+(?:\.\d+)?)\s*n\b", tail)
                ]
                if matches:
                    if any(w in tail for w in ("input", "applied", "from")):
                        forces.append(matches[0])
                    else:
                        forces.extend(matches)
    if not forces:
        # Fallback: look for 'force: X N' excluding 'input'/'applied'
        for line in text.splitlines():
            for seg in re.split(r"[|;]|,\s*(?=[a-zA-Z])", line.lower()):
                if "force" in seg and "input" not in seg and "applied" not in seg:
                    for m in re.finditer(r"(-?\d+(?:\.\d+)?)\s*n\b", seg):
                        forces.append(float(m.group(1)))
    return forces


def extract_a_tau_readouts(text: str) -> list[int]:
    vals: list[int] = []
    for line in text.splitlines():
        for seg in re.split(r"[|;]", line.lower()):
            m_kw = _A_TAU_KW_RE.search(seg)
            if not m_kw:
                continue
            tail = _A_TAU_PAREN_RE.sub(r"\1", seg[m_kw.start():])
            eq_split = re.split(r"[:=]", tail, maxsplit=1)
            search_region = eq_split[1] if len(eq_split) > 1 else tail
            m_num = re.search(r"(?<![\d.])(\d+)(?![\d.])", search_region)
            if m_num:
                vals.append(int(m_num.group(1)))
    return vals
