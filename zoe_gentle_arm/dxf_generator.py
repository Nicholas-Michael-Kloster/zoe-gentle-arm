"""
Pure-Python stdlib AutoCAD R12 (AC1009) DXF engineering drawing generator for
zoe-gentle-arm.

Generates 4 multi-layer, dimensioned orthographic DXF sheets from the canonical
specs in ``zoe_gentle_arm.specs`` using only 7-bit ASCII AC1009 entities
(LINE, CIRCLE, ARC, POLYLINE/VERTEX/SEQEND, TEXT — no R14 LWPOLYLINE).

Educational & Research Hardware Prototype ONLY (medical_device_cleared=False,
clinical_action_authorized=False, cure_claim=False, sentience_claimed=False,
executed=False, tokens_used=0).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Sequence

from .specs import (
    CLUTCH_SPEC,
    DISCLAIMER_TEXT,
    KLOSTER_SAFETY_SPEC,
    PEDIATRIC_SIZES,
    SAFETY_METADATA,
)

DXF_LAYERS: dict[str, tuple[int, str]] = {
    "OUTLINE": (7, "CONTINUOUS"),
    "HIDDEN": (4, "DASHED"),
    "DIMENSIONS": (3, "CONTINUOUS"),
    "CENTERLINE": (1, "CENTER"),
    "TENDON_PATH": (6, "DASHED"),
    "SAFETY_NOTE": (5, "CONTINUOUS"),
}

SHEET_SPECS: dict[str, dict[str, str]] = {
    "transradial_assembly.dxf": {
        "drawing_id": "DWG-ZGA-001",
        "title": "TRANSRADIAL GENTLE-TOUCH ASSEMBLY (BELOW-ELBOW)",
        "scale": "1:1",
        "preset_note": "MEDIUM (7-9Y) CANONICAL PRESET",
    },
    "above_elbow_extension.dxf": {
        "drawing_id": "DWG-ZGA-002",
        "title": "ABOVE-ELBOW CUFF & HINGED ELBOW EXTENSION",
        "scale": "1:1",
        "preset_note": "MEDIUM (7-9Y) 0-135 DEG STOP",
    },
    "passive_clutch_tendon.dxf": {
        "drawing_id": "DWG-ZGA-003",
        "title": "PASSIVE FORCE-LIMITING CLUTCH & ELASTIC TENDON",
        "scale": "2:1 / SCHEMATIC",
        "preset_note": "1.5-3.0 N CAP (2.2 N NOMINAL)",
    },
    "growth_sizing_matrix.dxf": {
        "drawing_id": "DWG-ZGA-004",
        "title": "PEDIATRIC MODULAR GROWTH SIZING MATRIX (S / M / L)",
        "scale": "1:1",
        "preset_note": "SMALL 4-6Y / MED 7-9Y / LARGE 10-12Y",
    },
}

_SHEET_W = 520.0
_SHEET_H = 360.0

_ASCII_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("\u00b1", "+/-"),
    ("\u00b0", " deg"),
    ("\u2014", "-"),
    ("\u2013", "-"),
    ("\u03c4", "tau"),
    ("\u00d7", "x"),
    ("\u2264", "<="),
    ("\u2265", ">="),
    ("\u2018", "'"),
    ("\u2019", "'"),
    ("\u201c", '"'),
    ("\u201d", '"'),
)


def _ascii(text: str) -> str:
    cleaned = str(text)
    for src, dst in _ASCII_REPLACEMENTS:
        cleaned = cleaned.replace(src, dst)
    cleaned.encode("ascii")
    return cleaned


def _fmt_float(value: float) -> str:
    if abs(value) < 1e-9:
        value = 0.0
    return f"{value:.4f}"


def _finger_lengths(size_spec: dict[str, Any]) -> dict[str, float]:
    raw = size_spec["finger_lengths_mm"]
    if isinstance(raw, dict):
        return {
            "thumb": float(raw["thumb"]),
            "index": float(raw["index"]),
            "middle": float(raw["middle"]),
            "ring": float(raw["ring"]),
            "pinky": float(raw["pinky"]),
        }
    seq = list(raw)
    names = ("thumb", "index", "middle", "ring", "pinky")
    return {name: float(seq[idx]) for idx, name in enumerate(names)}


class Ac1009DxfBuilder:
    """Minimal, strict 7-bit ASCII AC1009 (AutoCAD R12) DXF emitter."""

    def __init__(self) -> None:
        self._entity_lines: list[str] = []
        self.min_x = math.inf
        self.min_y = math.inf
        self.max_x = -math.inf
        self.max_y = -math.inf

    def _pair(self, code: int, value: Any) -> list[str]:
        if isinstance(value, float):
            return [str(int(code)), _fmt_float(value)]
        if isinstance(value, int) and not isinstance(value, bool):
            return [str(int(code)), str(value)]
        return [str(int(code)), _ascii(str(value))]

    def _update_bounds(self, x: float, y: float) -> None:
        if x < self.min_x:
            self.min_x = x
        if x > self.max_x:
            self.max_x = x
        if y < self.min_y:
            self.min_y = y
        if y > self.max_y:
            self.max_y = y

    def _emit_entity(self, pairs: Sequence[tuple[int, Any]]) -> None:
        for code, value in pairs:
            self._entity_lines.extend(self._pair(code, value))

    def add_line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        layer: str = "OUTLINE",
        linetype: str | None = None,
    ) -> None:
        self._update_bounds(x1, y1)
        self._update_bounds(x2, y2)
        pairs: list[tuple[int, Any]] = [(0, "LINE"), (8, layer)]
        if linetype:
            pairs.append((6, linetype))
        pairs.extend(
            [
                (10, float(x1)),
                (20, float(y1)),
                (30, 0.0),
                (11, float(x2)),
                (21, float(y2)),
                (31, 0.0),
            ]
        )
        self._emit_entity(pairs)

    def add_circle(
        self,
        cx: float,
        cy: float,
        r: float,
        layer: str = "OUTLINE",
        linetype: str | None = None,
    ) -> None:
        self._update_bounds(cx - r, cy - r)
        self._update_bounds(cx + r, cy + r)
        pairs: list[tuple[int, Any]] = [(0, "CIRCLE"), (8, layer)]
        if linetype:
            pairs.append((6, linetype))
        pairs.extend(
            [
                (10, float(cx)),
                (20, float(cy)),
                (30, 0.0),
                (40, float(r)),
            ]
        )
        self._emit_entity(pairs)

    def add_arc(
        self,
        cx: float,
        cy: float,
        r: float,
        start_deg: float,
        end_deg: float,
        layer: str = "OUTLINE",
        linetype: str | None = None,
    ) -> None:
        s_norm = start_deg % 360.0
        e_norm = end_deg % 360.0
        sweep = (e_norm - s_norm) % 360.0
        if sweep == 0.0 and end_deg != start_deg:
            sweep = 360.0

        angles_to_check = [s_norm, e_norm]
        for cardinal in (0.0, 90.0, 180.0, 270.0):
            rel = (cardinal - s_norm) % 360.0
            if 0.0 <= rel <= sweep:
                angles_to_check.append(cardinal)

        for ang_deg in angles_to_check:
            rad = math.radians(ang_deg)
            self._update_bounds(cx + r * math.cos(rad), cy + r * math.sin(rad))

        pairs: list[tuple[int, Any]] = [(0, "ARC"), (8, layer)]
        if linetype:
            pairs.append((6, linetype))
        pairs.extend(
            [
                (10, float(cx)),
                (20, float(cy)),
                (30, 0.0),
                (40, float(r)),
                (50, float(s_norm)),
                (51, float(e_norm)),
            ]
        )
        self._emit_entity(pairs)

    def add_polyline(
        self,
        points: Sequence[tuple[float, float]],
        closed: bool = False,
        layer: str = "OUTLINE",
        linetype: str | None = None,
    ) -> None:
        if len(points) < 2:
            raise ValueError("POLYLINE requires at least 2 points")
        poly_pairs: list[tuple[int, Any]] = [(0, "POLYLINE"), (8, layer)]
        if linetype:
            poly_pairs.append((6, linetype))
        poly_pairs.extend(
            [
                (66, 1),
                (70, 1 if closed else 0),
                (10, 0.0),
                (20, 0.0),
                (30, 0.0),
            ]
        )
        self._emit_entity(poly_pairs)

        for x, y in points:
            self._update_bounds(x, y)
            self._emit_entity(
                [
                    (0, "VERTEX"),
                    (8, layer),
                    (10, float(x)),
                    (20, float(y)),
                    (30, 0.0),
                ]
            )

        self._emit_entity([(0, "SEQEND"), (8, layer)])

    def add_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        layer: str = "OUTLINE",
        linetype: str | None = None,
    ) -> None:
        self.add_polyline(
            [(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
            closed=True,
            layer=layer,
            linetype=linetype,
        )

    def add_text(
        self,
        x: float,
        y: float,
        text: str,
        height: float = 3.2,
        layer: str = "DIMENSIONS",
        rotation_deg: float = 0.0,
    ) -> None:
        clean = _ascii(text)
        width_est = max(1.0, len(clean)) * height * 0.72
        rad = math.radians(rotation_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        for lx, ly in ((0.0, 0.0), (width_est, 0.0), (width_est, height), (0.0, height)):
            wx = x + lx * cos_a - ly * sin_a
            wy = y + lx * sin_a + ly * cos_a
            self._update_bounds(wx, wy)

        self._emit_entity(
            [
                (0, "TEXT"),
                (8, layer),
                (10, float(x)),
                (20, float(y)),
                (30, 0.0),
                (40, float(height)),
                (1, clean),
                (50, float(rotation_deg)),
                (7, "STANDARD"),
            ]
        )

    def add_centerline(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self.add_line(x1, y1, x2, y2, layer="CENTERLINE", linetype="CENTER")

    def add_linear_dimension(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        offset: float,
        label: str,
        layer: str = "DIMENSIONS",
        text_height: float = 2.8,
    ) -> None:
        dx = x2 - x1
        dy = y2 - y1
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return
        ux = dx / length
        uy = dy / length
        nx = -uy
        ny = ux

        sign = 1.0 if offset >= 0.0 else -1.0
        ext_over = 2.0 * sign
        p1x, p1y = x1 + nx * offset, y1 + ny * offset
        p2x, p2y = x2 + nx * offset, y2 + ny * offset

        self.add_line(x1, y1, p1x + nx * ext_over, p1y + ny * ext_over, layer=layer)
        self.add_line(x2, y2, p2x + nx * ext_over, p2y + ny * ext_over, layer=layer)
        self.add_line(p1x, p1y, p2x, p2y, layer=layer)

        # 20-degree arrowheads at both ends
        arrow_len = min(3.0, length * 0.22)
        arrow_half_w = arrow_len * math.tan(math.radians(20.0))
        self.add_line(p1x, p1y, p1x + ux * arrow_len + nx * arrow_half_w, p1y + uy * arrow_len + ny * arrow_half_w, layer=layer)
        self.add_line(p1x, p1y, p1x + ux * arrow_len - nx * arrow_half_w, p1y + uy * arrow_len - ny * arrow_half_w, layer=layer)
        self.add_line(p2x, p2y, p2x - ux * arrow_len + nx * arrow_half_w, p2y - uy * arrow_len + ny * arrow_half_w, layer=layer)
        self.add_line(p2x, p2y, p2x - ux * arrow_len - nx * arrow_half_w, p2y - uy * arrow_len - ny * arrow_half_w, layer=layer)

        mid_x = 0.5 * (p1x + p2x)
        mid_y = 0.5 * (p1y + p2y)
        clean = _ascii(label)
        is_mostly_vertical = abs(dy) > abs(dx)
        if is_mostly_vertical:
            # Place rotated label on the outer side of the dimension line
            out_x_sign = 1.0 if (nx * offset) >= 0.0 else -1.0
            half_w = 0.5 * len(clean) * text_height * 0.72
            if out_x_sign < 0.0:
                tx = mid_x - 2.2
            else:
                tx = mid_x + 2.2 + text_height
            ty = max(10.0, mid_y - half_w)
            self.add_text(tx, ty, clean, height=text_height, layer=layer, rotation_deg=90.0)
        else:
            tx = max(10.0, mid_x - len(clean) * text_height * 0.36)
            ty = mid_y + (2.6 if offset >= 0.0 else -text_height - 2.6)
            self.add_text(tx, ty, clean, height=text_height, layer=layer, rotation_deg=0.0)

    def build(self) -> str:
        if not math.isfinite(self.min_x):
            self.min_x = 0.0
            self.min_y = 0.0
            self.max_x = _SHEET_W
            self.max_y = _SHEET_H

        lines: list[str] = []

        def add(*items: tuple[int, Any]) -> None:
            for code, val in items:
                lines.extend(self._pair(code, val))

        # HEADER
        add(
            (0, "SECTION"),
            (2, "HEADER"),
            (9, "$ACADVER"),
            (1, "AC1009"),
            (9, "$INSUNITS"),
            (70, 4),
            (9, "$MEASUREMENT"),
            (70, 1),
            (9, "$LUNITS"),
            (70, 2),
            (9, "$LUPREC"),
            (70, 2),
            (9, "$CLAYER"),
            (8, "OUTLINE"),
            (9, "$TEXTSTYLE"),
            (7, "STANDARD"),
            (9, "$EXTMIN"),
            (10, self.min_x),
            (20, self.min_y),
            (30, 0.0),
            (9, "$EXTMAX"),
            (10, self.max_x),
            (20, self.max_y),
            (30, 0.0),
            (0, "ENDSEC"),
        )

        # TABLES
        add((0, "SECTION"), (2, "TABLES"))

        # LTYPE table
        add(
            (0, "TABLE"),
            (2, "LTYPE"),
            (70, 3),
            (0, "LTYPE"),
            (2, "CONTINUOUS"),
            (70, 0),
            (3, "Solid line"),
            (72, 65),
            (73, 0),
            (40, 0.0),
            (0, "LTYPE"),
            (2, "DASHED"),
            (70, 0),
            (3, "Dashed __ __ __"),
            (72, 65),
            (73, 2),
            (40, 6.0),
            (49, 4.0),
            (49, -2.0),
            (0, "LTYPE"),
            (2, "CENTER"),
            (70, 0),
            (3, "Center ____ _ ____"),
            (72, 65),
            (73, 4),
            (40, 12.0),
            (49, 7.0),
            (49, -1.5),
            (49, 2.0),
            (49, -1.5),
            (0, "ENDTAB"),
        )

        # LAYER table
        add((0, "TABLE"), (2, "LAYER"), (70, len(DXF_LAYERS)))
        for layer_name, (color_aci, ltype_name) in DXF_LAYERS.items():
            add(
                (0, "LAYER"),
                (2, layer_name),
                (70, 0),
                (62, color_aci),
                (6, ltype_name),
            )
        add((0, "ENDTAB"))

        # STYLE table
        add(
            (0, "TABLE"),
            (2, "STYLE"),
            (70, 1),
            (0, "STYLE"),
            (2, "STANDARD"),
            (70, 0),
            (40, 0.0),
            (41, 1.0),
            (50, 0.0),
            (71, 0),
            (42, 2.5),
            (3, "txt"),
            (4, ""),
            (0, "ENDTAB"),
            (0, "ENDSEC"),
        )

        # BLOCKS
        add((0, "SECTION"), (2, "BLOCKS"), (0, "ENDSEC"))

        # ENTITIES
        add((0, "SECTION"), (2, "ENTITIES"))
        lines.extend(self._entity_lines)
        add((0, "ENDSEC"), (0, "EOF"))

        output = "\n".join(lines) + "\n"
        output.encode("ascii")
        return output


def _draw_sheet_frame_and_title_block(
    dxf: Ac1009DxfBuilder,
    filename: str,
) -> None:
    spec = SHEET_SPECS[filename]
    # Sheet frame
    dxf.add_rect(0.0, 0.0, _SHEET_W, _SHEET_H, layer="OUTLINE")
    dxf.add_rect(8.0, 8.0, _SHEET_W - 16.0, _SHEET_H - 16.0, layer="SAFETY_NOTE")

    # General notes & legend panel (bottom-left: x=12..224, y=12..82)
    dxf.add_rect(12.0, 12.0, 212.0, 70.0, layer="OUTLINE")
    dxf.add_line(12.0, 72.0, 224.0, 72.0, layer="OUTLINE")
    dxf.add_text(16.0, 74.5, "GENERAL NOTES & BIO-INSPIRED DESIGN INTENT", height=2.6, layer="DIMENSIONS")
    dxf.add_text(16.0, 65.5, "1. LINEAR TOLERANCE +/-0.2 MM UNLESS NOTED; BORES +/-0.1 MM.", height=2.2, layer="DIMENSIONS")
    dxf.add_text(16.0, 59.5, "2. PASSIVE FORCE-LIMITING CLUTCH: 1.5-3.0 N (2.2 N NOMINAL).", height=2.2, layer="DIMENSIONS")
    dxf.add_text(16.0, 53.5, "3. ALL JOINTS PINCH-FREE (0.35 MM CLEARANCE, ROUNDED GUARDS).", height=2.2, layer="DIMENSIONS")
    dxf.add_text(16.0, 47.5, "4. ALLOW 2.5-3.5 MM BREATHABLE WASHABLE LINER IN SOCKETS.", height=2.2, layer="DIMENSIONS")
    dxf.add_text(16.0, 41.5, "5. SYNTHETIC BSI = BIO-INSPIRED SYNTHETIC INTERFACE ONLY.", height=2.2, layer="SAFETY_NOTE")
    dxf.add_text(16.0, 35.5, "6. MISSION: BECAUSE EVERY KID SHOULD BE ABLE TO PET A CAT.", height=2.2, layer="SAFETY_NOTE")

    # Layer legend inside bottom of notes box
    dxf.add_line(16.0, 27.0, 40.0, 27.0, layer="OUTLINE")
    dxf.add_text(43.0, 25.8, "OUTLINE", height=2.1, layer="DIMENSIONS")
    dxf.add_line(86.0, 27.0, 110.0, 27.0, layer="HIDDEN", linetype="DASHED")
    dxf.add_text(113.0, 25.8, "LINER / HIDDEN", height=2.1, layer="DIMENSIONS")
    dxf.add_line(16.0, 18.0, 40.0, 18.0, layer="TENDON_PATH", linetype="DASHED")
    dxf.add_text(43.0, 16.8, "TENDON PATH", height=2.1, layer="DIMENSIONS")
    dxf.add_centerline(86.0, 18.0, 110.0, 18.0)
    dxf.add_text(113.0, 16.8, "CENTERLINE", height=2.1, layer="DIMENSIONS")

    # Title block & R4 Safety Notice (bottom-right: x=230..512, y=8..86)
    tb_x = 230.0
    tb_y = 8.0
    tb_w = 282.0
    tb_h = 78.0
    dxf.add_rect(tb_x, tb_y, tb_w, tb_h, layer="OUTLINE")
    for div_y in (76.0, 66.0, 56.0, 28.0, 18.0):
        dxf.add_line(tb_x, div_y, tb_x + tb_w, div_y, layer="OUTLINE")

    dxf.add_text(
        234.0,
        78.5,
        f"PROJECT: ZOE-GENTLE-ARM | DWG: {spec['drawing_id']} | UNITS: MM | SCALE: {spec['scale']}",
        height=2.6,
        layer="OUTLINE",
    )
    dxf.add_text(
        234.0,
        68.5,
        f"TITLE: {spec['title']} | REV: A",
        height=2.5,
        layer="OUTLINE",
    )
    dxf.add_text(
        234.0,
        58.5,
        f"PRESET: {spec['preset_note']} | ALL DIMENSIONS IN MM",
        height=2.4,
        layer="DIMENSIONS",
    )

    # Pull canonical framing keywords from DISCLAIMER_TEXT & SAFETY_METADATA
    prototype_header = (
        "OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY"
        if "PROTOTYPE ONLY" in DISCLAIMER_TEXT.upper()
        else "EDUCATIONAL & RESEARCH PROTOTYPE"
    )
    dxf.add_text(234.0, 50.0, prototype_header, height=2.6, layer="SAFETY_NOTE")
    dxf.add_text(
        234.0,
        44.0,
        "NOT A MEDICAL DEVICE. Real prosthetic fitting for any child requires",
        height=2.2,
        layer="SAFETY_NOTE",
    )
    dxf.add_text(
        234.0,
        38.5,
        "a licensed Certified Prosthetist-Orthotist (CPO), pediatric occupational",
        height=2.2,
        layer="SAFETY_NOTE",
    )
    dxf.add_text(
        234.0,
        33.0,
        "therapist (OT), and appropriate regulatory/medical review.",
        height=2.2,
        layer="SAFETY_NOTE",
    )

    meta_line_1 = (
        f"medical_device_cleared={SAFETY_METADATA['medical_device_cleared']} | "
        f"clinical_action_authorized={SAFETY_METADATA['clinical_action_authorized']} | "
        f"cure_claim={SAFETY_METADATA['cure_claim']}"
    )
    meta_line_2 = (
        f"sentience_claimed={SAFETY_METADATA['sentience_claimed']} | "
        f"executed={SAFETY_METADATA['executed']} | "
        f"tokens_used={SAFETY_METADATA['tokens_used']}"
    )
    dxf.add_text(234.0, 21.0, meta_line_1, height=2.2, layer="SAFETY_NOTE")
    dxf.add_text(234.0, 11.5, meta_line_2, height=2.2, layer="SAFETY_NOTE")


def _build_transradial_sheet() -> Ac1009DxfBuilder:
    dxf = Ac1009DxfBuilder()
    _draw_sheet_frame_and_title_block(dxf, "transradial_assembly.dxf")

    med = PEDIATRIC_SIZES["medium"]
    fingers = _finger_lengths(med)
    forearm_len = float(med["forearm_length_mm"])
    prox_r = float(med["proximal_radius_mm"])
    wrist_r = float(med["wrist_radius_mm"])
    liner = float(med["liner_allowance_mm"])
    wall = float(med["socket_wall_mm"])
    palm_w = float(med["palm_width_mm"])
    growth = float(med["growth_slot_travel_mm"])
    clearance = float(med["joint_clearance_mm"])

    outer_prox_r = prox_r + liner + wall
    outer_wrist_r = wrist_r + liner + wall
    inner_prox_r = prox_r + liner
    inner_wrist_r = wrist_r + liner

    # 1. Front Elevation (centered on y=268, socket starts at x=35)
    y_cl = 268.0
    x0 = 35.0
    x_wrist = x0 + forearm_len
    dxf.add_text(x0, 336.0, "VIEW A: TRANSRADIAL FRONT ELEVATION (MEDIUM 7-9Y)", height=3.2, layer="DIMENSIONS")
    dxf.add_centerline(x0 - 10.0, y_cl, x_wrist + 110.0, y_cl)

    # Outer tapered forearm shell
    dxf.add_polyline(
        [
            (x0, y_cl + outer_prox_r),
            (x_wrist, y_cl + outer_wrist_r),
            (x_wrist, y_cl - outer_wrist_r),
            (x0, y_cl - outer_prox_r),
        ],
        closed=True,
        layer="OUTLINE",
    )
    # Socket inner bore (outer edge of washable liner)
    dxf.add_line(x0, y_cl + inner_prox_r, x_wrist - 12.0, y_cl + inner_wrist_r, layer="HIDDEN", linetype="DASHED")
    dxf.add_line(x0, y_cl - inner_prox_r, x_wrist - 12.0, y_cl - inner_wrist_r, layer="HIDDEN", linetype="DASHED")
    # Anatomical limb / washable liner inner face
    dxf.add_line(x0, y_cl + prox_r, x_wrist - 14.0, y_cl + wrist_r, layer="HIDDEN", linetype="DASHED")
    dxf.add_line(x0, y_cl - prox_r, x_wrist - 14.0, y_cl - wrist_r, layer="HIDDEN", linetype="DASHED")

    # Modular growth slots (proximal slotted adjusters) & ventilation cutouts
    for slot_y in (y_cl + 16.0, y_cl - 20.0):
        dxf.add_rect(x0 + 18.0, slot_y, growth, 4.0, layer="OUTLINE")
    for vx in (x0 + 68.0, x0 + 102.0, x0 + 136.0):
        dxf.add_circle(vx, y_cl + 14.0, 4.5, layer="HIDDEN", linetype="DASHED")
        dxf.add_circle(vx, y_cl - 14.0, 4.5, layer="HIDDEN", linetype="DASHED")

    # Passive clutch housing inside forearm bay
    clutch_x = x0 + 60.0
    clutch_r = float(CLUTCH_SPEC["detent_cam_radius_mm"])
    dxf.add_circle(clutch_x, y_cl, clutch_r, layer="HIDDEN", linetype="DASHED")
    dxf.add_circle(clutch_x, y_cl, float(CLUTCH_SPEC["clutch_pulley_radius_mm"]), layer="HIDDEN", linetype="DASHED")

    # Wrist collar + compliant palm + pinch-free finger links
    palm_len = 52.0
    x_palm_end = x_wrist + palm_len
    dxf.add_rect(x_wrist, y_cl - 18.0, 8.0, 36.0, layer="OUTLINE")
    dxf.add_polyline(
        [
            (x_wrist + 8.0, y_cl + 20.0),
            (x_palm_end, y_cl + 17.0),
            (x_palm_end, y_cl - 17.0),
            (x_wrist + 8.0, y_cl - 20.0),
        ],
        closed=True,
        layer="OUTLINE",
    )

    # Index finger elevation showing pinch-free rounded phalanges & joint clearance
    idx_len = fingers["index"]
    seg1 = idx_len * 0.44
    seg2 = idx_len * 0.32
    seg3 = idx_len * 0.24
    fx = x_palm_end + clearance
    for seg in (seg1, seg2, seg3):
        dxf.add_rect(fx, y_cl - 5.5, seg - clearance, 11.0, layer="OUTLINE")
        dxf.add_circle(fx + seg - clearance * 0.5, y_cl, 2.2, layer="OUTLINE")
        fx += seg

    # Compliant elastic tendon path from clutch through wrist & palm to fingertip
    dxf.add_polyline(
        [
            (clutch_x, y_cl + 9.0),
            (x_wrist + 4.0, y_cl + 4.0),
            (x_palm_end, y_cl + 3.0),
            (x_palm_end + idx_len - 3.0, y_cl + 2.0),
        ],
        closed=False,
        layer="TENDON_PATH",
        linetype="DASHED",
    )

    # Dimensions on View A
    dxf.add_linear_dimension(
        x0, y_cl + outer_prox_r, x_wrist, y_cl + outer_prox_r,
        24.0, f"FOREARM LENGTH {forearm_len:.1f} +/-0.2 mm",
    )
    dxf.add_linear_dimension(
        x0, y_cl - outer_prox_r, x0, y_cl + outer_prox_r,
        14.0, f"PROX OD {2.0 * outer_prox_r:.1f}",
    )
    dxf.add_linear_dimension(
        x0 + 18.0, y_cl + 20.0, x0 + 18.0 + growth, y_cl + 20.0,
        14.0, f"GROWTH SLOT {growth:.1f} +/-0.2 mm",
    )
    dxf.add_text(
        x0 + 50.0, y_cl - outer_prox_r - 12.0,
        f"LINER ALLOWANCE {liner:.1f} +/-0.2 mm WASHABLE BREATHABLE",
        height=2.5, layer="DIMENSIONS",
    )
    dxf.add_text(
        x_wrist - 15.0, y_cl - 32.0,
        f"PINCH-FREE JOINT GAP {clearance:.2f} mm | CLUTCH {CLUTCH_SPEC['min_force_N']:.1f}-{CLUTCH_SPEC['max_force_N']:.1f} N (NOM {CLUTCH_SPEC['nominal_force_N']:.1f} N)",
        height=2.4, layer="DIMENSIONS",
    )

    # 2. Top / Plan View (centered around y=155, x=45..325)
    y_plan = 155.0
    dxf.add_text(35.0, 204.0, "VIEW B: TOP / PLAN VIEW (PALM & TENDON CHANNELS)", height=3.2, layer="DIMENSIONS")
    dxf.add_centerline(25.0, y_plan, 345.0, y_plan)

    # Forearm plan silhouette
    dxf.add_polyline(
        [
            (x0, y_plan + outer_prox_r * 0.85),
            (x_wrist, y_plan + outer_wrist_r * 0.85),
            (x_wrist, y_plan - outer_wrist_r * 0.85),
            (x0, y_plan - outer_prox_r * 0.85),
        ],
        closed=True,
        layer="OUTLINE",
    )
    # Dorsal vent slots
    for vx in (x0 + 45.0, x0 + 85.0, x0 + 125.0):
        dxf.add_rect(vx, y_plan - 4.0, 22.0, 8.0, layer="OUTLINE")

    # Palm plan width = palm_width_mm (62.0 mm)
    half_palm = palm_w * 0.5
    dxf.add_rect(x_wrist + 6.0, y_plan - half_palm, palm_len, palm_w, layer="OUTLINE")
    # 4 finger plan projections + thumb abduction
    finger_names = ("index", "middle", "ring", "pinky")
    finger_offsets = (half_palm - 9.0, half_palm - 24.0, half_palm - 39.0, half_palm - 53.0)
    for fname, fy_off in zip(finger_names, finger_offsets):
        flen = fingers[fname]
        fy = y_plan + fy_off
        dxf.add_rect(x_wrist + 6.0 + palm_len + clearance, fy - 5.0, flen, 10.0, layer="OUTLINE")
        dxf.add_line(
            x_wrist + 10.0, fy,
            x_wrist + 6.0 + palm_len + flen - 2.0, fy,
            layer="TENDON_PATH", linetype="DASHED",
        )
    # Thumb abduction at 38 deg
    thumb_len = fingers["thumb"]
    tx0 = x_wrist + 22.0
    ty0 = y_plan + half_palm
    tx1 = tx0 + thumb_len * math.cos(math.radians(38.0))
    ty1 = ty0 + thumb_len * math.sin(math.radians(38.0))
    dxf.add_line(tx0, ty0, tx1, ty1, layer="TENDON_PATH", linetype="DASHED")
    dxf.add_circle(tx1, ty1, 4.5, layer="OUTLINE")

    dxf.add_linear_dimension(
        x_wrist + 6.0 + palm_len, y_plan - half_palm, x_wrist + 6.0 + palm_len, y_plan + half_palm,
        -68.0, f"PALM WIDTH {palm_w:.1f} +/-0.2 mm",
    )

    # 3. Cross-Section A-A (right side, centered at (430, 250))
    cx, cy = 430.0, 250.0
    dxf.add_text(370.0, 315.0, "SECTION A-A: SOCKET & LINER", height=3.2, layer="DIMENSIONS")
    dxf.add_circle(cx, cy, outer_prox_r, layer="OUTLINE")
    dxf.add_circle(cx, cy, inner_prox_r, layer="HIDDEN", linetype="DASHED")
    dxf.add_circle(cx, cy, prox_r, layer="HIDDEN", linetype="DASHED")
    dxf.add_centerline(cx - outer_prox_r - 8.0, cy, cx + outer_prox_r + 8.0, cy)
    dxf.add_centerline(cx, cy - outer_prox_r - 8.0, cx, cy + outer_prox_r + 8.0)

    dxf.add_linear_dimension(
        cx - outer_prox_r, cy - outer_prox_r - 12.0, cx + outer_prox_r, cy - outer_prox_r - 12.0,
        -6.0, f"OUTER DIA {2.0 * outer_prox_r:.1f} +/-0.2 mm",
    )
    dxf.add_text(366.0, 182.0, f"LIMB R={prox_r:.1f} | LINER +{liner:.1f} | WALL +{wall:.1f}", height=2.3, layer="DIMENSIONS")
    return dxf


def _build_above_elbow_sheet() -> Ac1009DxfBuilder:
    dxf = Ac1009DxfBuilder()
    _draw_sheet_frame_and_title_block(dxf, "above_elbow_extension.dxf")

    med = PEDIATRIC_SIZES["medium"]
    cuff_len = float(med["upper_cuff_length_mm"])
    upper_r = float(med["upper_radius_mm"])
    liner = float(med["liner_allowance_mm"])
    wall = float(med["socket_wall_mm"])
    growth = float(med["growth_slot_travel_mm"])
    clearance = float(med["joint_clearance_mm"])
    flex_min = float(med["elbow_flexion_min_deg"])
    flex_max = float(med["elbow_flexion_max_deg"])

    outer_r = upper_r + liner + wall
    inner_r = upper_r + liner

    # 1. Front Elevation (upper-left: y_cl=258)
    y_cl = 258.0
    x0 = 40.0
    x_cuff_end = x0 + cuff_len
    dxf.add_text(x0, 332.0, "VIEW A: ABOVE-ELBOW CUFF & HINGED ELBOW ELEVATION", height=3.2, layer="DIMENSIONS")
    dxf.add_centerline(x0 - 12.0, y_cl, x_cuff_end + 145.0, y_cl)

    # Upper-arm cuff shell + liner inner boundary
    dxf.add_rect(x0, y_cl - outer_r, cuff_len, 2.0 * outer_r, layer="OUTLINE")
    dxf.add_line(x0, y_cl + inner_r, x_cuff_end, y_cl + inner_r, layer="HIDDEN", linetype="DASHED")
    dxf.add_line(x0, y_cl - inner_r, x_cuff_end, y_cl - inner_r, layer="HIDDEN", linetype="DASHED")
    dxf.add_line(x0, y_cl + upper_r, x_cuff_end, y_cl + upper_r, layer="HIDDEN", linetype="DASHED")
    dxf.add_line(x0, y_cl - upper_r, x_cuff_end, y_cl - upper_r, layer="HIDDEN", linetype="DASHED")

    # Humeral telescoping growth rail + index holes
    rail_x = x_cuff_end - 8.0
    rail_len = 52.0
    dxf.add_rect(rail_x, y_cl - 12.0, rail_len, 24.0, layer="OUTLINE")
    for idx in range(5):
        dxf.add_circle(rail_x + 10.0 + idx * (growth / 4.0), y_cl, 2.5, layer="OUTLINE")

    # Hinged elbow joint with rounded zero-pinch guard shroud
    elbow_x = rail_x + rail_len + 14.0
    dxf.add_circle(elbow_x, y_cl, 20.0, layer="OUTLINE")
    dxf.add_circle(elbow_x, y_cl, 7.0, layer="OUTLINE")
    dxf.add_arc(elbow_x, y_cl, 24.0, flex_min, flex_max, layer="DIMENSIONS")
    dxf.add_centerline(elbow_x, y_cl - 28.0, elbow_x, y_cl + 28.0)

    # Quick-latch adapter collar mating to forearm assembly
    latch_x = elbow_x + 18.0
    dxf.add_rect(latch_x, y_cl - 22.0, 38.0, 44.0, layer="OUTLINE")
    dxf.add_rect(latch_x + 8.0, y_cl - 8.0, 18.0, 16.0, layer="HIDDEN", linetype="DASHED")

    # Tendon bypass across elbow pivot
    dxf.add_polyline(
        [
            (x0 + 15.0, y_cl + 16.0),
            (rail_x + 20.0, y_cl + 15.0),
            (elbow_x, y_cl + 14.0),
            (latch_x + 38.0, y_cl + 10.0),
        ],
        closed=False,
        layer="TENDON_PATH",
        linetype="DASHED",
    )

    dxf.add_linear_dimension(
        x0, y_cl + outer_r, x_cuff_end, y_cl + outer_r,
        20.0, f"UPPER CUFF {cuff_len:.1f} +/-0.2 mm",
    )
    dxf.add_linear_dimension(
        x0, y_cl - outer_r, x0, y_cl + outer_r,
        16.0, f"CUFF OD {2.0 * outer_r:.1f}",
    )
    dxf.add_linear_dimension(
        rail_x + 10.0, y_cl - 12.0, rail_x + 10.0 + growth, y_cl - 12.0,
        -32.0, f"GROWTH RAIL {growth:.1f} +/-0.2 mm",
    )
    dxf.add_text(
        elbow_x - 24.0, y_cl - 38.0,
        f"FLEXION STOP {flex_min:.0f}-{flex_max:.0f} deg | LINER {liner:.1f} +/-0.2 mm",
        height=2.5, layer="DIMENSIONS",
    )

    # 2. Top / Plan View (lower-left: y_plan=142)
    y_plan = 142.0
    dxf.add_text(40.0, 188.0, "VIEW B: TOP / PLAN VIEW (CLEVIS EARS & QUICK-LATCH)", height=3.2, layer="DIMENSIONS")
    dxf.add_centerline(28.0, y_plan, latch_x + 48.0, y_plan)

    dxf.add_rect(x0, y_plan - outer_r * 0.8, cuff_len, 2.0 * outer_r * 0.8, layer="OUTLINE")
    for vx in (x0 + 25.0, x0 + 55.0, x0 + 85.0):
        dxf.add_rect(vx, y_plan - 5.0, 18.0, 10.0, layer="OUTLINE")
    # Dual clevis hinge ears
    dxf.add_rect(rail_x, y_plan + 10.0, elbow_x - rail_x + 16.0, 8.0, layer="OUTLINE")
    dxf.add_rect(rail_x, y_plan - 18.0, elbow_x - rail_x + 16.0, 8.0, layer="OUTLINE")
    dxf.add_centerline(elbow_x, y_plan - 24.0, elbow_x, y_plan + 24.0)
    # Quick-latch detent slot
    dxf.add_rect(latch_x, y_plan - 18.0, 38.0, 36.0, layer="OUTLINE")
    dxf.add_rect(latch_x + 10.0, y_plan - 4.0, 16.0, 8.0, layer="HIDDEN", linetype="DASHED")

    # 3. Detail B: Enlarged Elbow Hard-Stop & Pinch-Free Shroud (upper-right)
    dx_c, dy_c = 415.0, 235.0
    dxf.add_text(350.0, 315.0, "DETAIL B: ZERO-PINCH ELBOW STOP", height=3.2, layer="DIMENSIONS")
    dxf.add_circle(dx_c, dy_c, 42.0, layer="OUTLINE")
    dxf.add_circle(dx_c, dy_c, 34.0, layer="HIDDEN", linetype="DASHED")
    dxf.add_circle(dx_c, dy_c, 12.0, layer="OUTLINE")
    dxf.add_arc(dx_c, dy_c, 50.0, flex_min, flex_max, layer="DIMENSIONS")
    dxf.add_centerline(dx_c - 56.0, dy_c, dx_c + 56.0, dy_c)
    dxf.add_centerline(dx_c, dy_c - 56.0, dx_c, dy_c + 56.0)
    # Hard stop lugs at 0 and 135 deg
    dxf.add_rect(dx_c + 34.0, dy_c - 4.0, 10.0, 8.0, layer="OUTLINE")
    stop_x = dx_c + 38.0 * math.cos(math.radians(flex_max))
    stop_y = dy_c + 38.0 * math.sin(math.radians(flex_max))
    dxf.add_circle(stop_x, stop_y, 5.0, layer="OUTLINE")
    dxf.add_text(
        345.0, 174.0,
        f"SHROUD GAP {clearance:.2f} mm PINCH-FREE | STOP 0-{flex_max:.0f} deg",
        height=2.4, layer="DIMENSIONS",
    )
    return dxf


def _build_passive_clutch_sheet() -> Ac1009DxfBuilder:
    dxf = Ac1009DxfBuilder()
    _draw_sheet_frame_and_title_block(dxf, "passive_clutch_tendon.dxf")

    min_f = float(CLUTCH_SPEC["min_force_N"])
    nom_f = float(CLUTCH_SPEC["nominal_force_N"])
    max_f = float(CLUTCH_SPEC["max_force_N"])
    moment_arm = float(CLUTCH_SPEC["moment_arm_mm"])
    k_t = float(CLUTCH_SPEC["tendon_stiffness_N_per_mm"])
    cam_r = float(CLUTCH_SPEC["detent_cam_radius_mm"])
    pulley_r = float(CLUTCH_SPEC["clutch_pulley_radius_mm"])

    # 1. Detail View: Passive Clutch Section (2:1 scale, upper-left)
    cx, cy = 115.0, 265.0
    scale = 2.0
    dxf.add_text(32.0, 334.0, "DETAIL A: PASSIVE FORCE-LIMITING CLUTCH SECTION (2:1)", height=3.2, layer="DIMENSIONS")
    dxf.add_rect(cx - 58.0, cy - 42.0, 132.0, 84.0, layer="OUTLINE")
    dxf.add_circle(cx, cy, moment_arm * scale, layer="OUTLINE")
    dxf.add_circle(cx, cy, cam_r * scale, layer="HIDDEN", linetype="DASHED")
    dxf.add_circle(cx, cy, pulley_r * scale, layer="OUTLINE")
    dxf.add_circle(cx, cy, 4.0 * scale, layer="OUTLINE")
    dxf.add_centerline(cx - 64.0, cy, cx + 82.0, cy)
    dxf.add_centerline(cx, cy - 48.0, cx, cy + 48.0)

    # Spring-loaded ball/cam detent pocket
    dxf.add_rect(cx - 10.0, cy + cam_r * scale, 20.0, 16.0, layer="HIDDEN", linetype="DASHED")
    dxf.add_circle(cx, cy + cam_r * scale + 2.0, 4.5, layer="OUTLINE")
    # Output series-elastic tendon
    dxf.add_polyline(
        [
            (cx + pulley_r * scale, cy),
            (cx + 108.0, cy),
            (cx + 108.0, cy - 18.0),
        ],
        closed=False,
        layer="TENDON_PATH",
        linetype="DASHED",
    )

    dxf.add_linear_dimension(
        cx, cy, cx + moment_arm * scale, cy,
        -48.0, f"MOMENT ARM {moment_arm:.1f} +/-0.1 mm (2:1)",
    )
    dxf.add_text(
        34.0, 206.0,
        f"SLIP CLUTCH CAP: {min_f:.1f}-{max_f:.1f} N (NOM {nom_f:.1f} N) | TENDON k={k_t:.2f} N/mm",
        height=2.4, layer="DIMENSIONS",
    )

    # 2. Plan View: Pulley & Tendon Routing (2:1 scale, lower-left)
    py = 140.0
    dxf.add_text(32.0, 188.0, "VIEW B: PULLEY GUIDE & CALIBRATION PLAN (2:1)", height=3.2, layer="DIMENSIONS")
    dxf.add_rect(42.0, py - 28.0, 180.0, 56.0, layer="OUTLINE")
    dxf.add_centerline(34.0, py, 232.0, py)
    # M3 mounting bores
    for bx, by in ((54.0, py + 20.0), (54.0, py - 20.0), (210.0, py + 20.0), (210.0, py - 20.0)):
        dxf.add_circle(bx, by, 3.2, layer="OUTLINE")
    # Low-friction pulley guides
    dxf.add_circle(85.0, py, 14.0, layer="OUTLINE")
    dxf.add_circle(145.0, py + 8.0, 10.0, layer="OUTLINE")
    dxf.add_arc(145.0, py + 8.0, 13.0, 180.0, 360.0, layer="TENDON_PATH", linetype="DASHED")
    dxf.add_line(85.0, py + 14.0, 218.0, py + 6.0, layer="TENDON_PATH", linetype="DASHED")
    # Calibration marks
    for idx, label in enumerate((f"{min_f:.1f} N", f"{nom_f:.1f} N", f"{max_f:.1f} N")):
        mx = 166.0 + idx * 18.0
        dxf.add_line(mx, py - 24.0, mx, py - 14.0, layer="DIMENSIONS")
        dxf.add_text(mx - 4.0, py - 11.0, label, height=2.1, layer="DIMENSIONS")

    dxf.add_linear_dimension(
        54.0, py - 20.0, 210.0, py - 20.0,
        -16.0, "BORE SPAN 78.0 +/-0.2 mm (SHOWN 2:1)",
    )

    # 3. Kinematics & Kloster A_tau(p) Tactile Safety Schematic (upper-right)
    sx, sy = 285.0, 140.0
    dxf.add_text(sx, 334.0, "SCHEMATIC C: KLOSTER A_tau(p) TACTILE SAFETY GATE", height=3.2, layer="DIMENSIONS")
    dxf.add_rect(sx, sy + 60.0, 210.0, 124.0, layer="OUTLINE")

    # 8x8 tactile taxel grid illustration
    rows = int(KLOSTER_SAFETY_SPEC["grid_rows"])
    cols = int(KLOSTER_SAFETY_SPEC["grid_cols"])
    cell = 9.5
    gx0, gy0 = sx + 14.0, sy + 92.0
    for r in range(rows + 1):
        dxf.add_line(gx0, gy0 + r * cell, gx0 + cols * cell, gy0 + r * cell, layer="HIDDEN", linetype="DASHED")
    for c in range(cols + 1):
        dxf.add_line(gx0 + c * cell, gy0, gx0 + c * cell, gy0 + rows * cell, layer="HIDDEN", linetype="DASHED")

    # Highlight safe gentle-touch footprint inside 8x8 grid
    dxf.add_rect(gx0 + 2 * cell, gy0 + 2 * cell, 4 * cell, 4 * cell, layer="TENDON_PATH", linetype="DASHED")
    dxf.add_text(gx0, gy0 - 12.0, f"{rows}x{cols} TAXEL PAD (MAX A_tau <= {KLOSTER_SAFETY_SPEC['max_safe_a_tau']})", height=2.3, layer="DIMENSIONS")
    dxf.add_text(sx + 102.0, sy + 154.0, "A_tau(p) = |{x in X : p(x) > tau}|", height=2.5, layer="DIMENSIONS")
    dxf.add_text(sx + 102.0, sy + 142.0, f"DEFAULT tau = {KLOSTER_SAFETY_SPEC['default_tau']:.2f} N", height=2.3, layer="DIMENSIONS")
    dxf.add_text(sx + 102.0, sy + 130.0, f"PEAK CAP <= {KLOSTER_SAFETY_SPEC['max_peak_pressure_N']:.1f} N", height=2.3, layer="DIMENSIONS")
    dxf.add_text(sx + 102.0, sy + 118.0, "GATE: ALLOW_GENTLE_TOUCH", height=2.3, layer="DIMENSIONS")
    dxf.add_text(sx + 102.0, sy + 106.0, "ELSE: CLAMP_AND_SLIP", height=2.3, layer="SAFETY_NOTE")
    return dxf


def _build_growth_sizing_matrix_sheet() -> Ac1009DxfBuilder:
    dxf = Ac1009DxfBuilder()
    _draw_sheet_frame_and_title_block(dxf, "growth_sizing_matrix.dxf")

    dxf.add_text(22.0, 336.0, "PEDIATRIC GROWTH SIZING MATRIX: SMALL (4-6Y) / MEDIUM (7-9Y) / LARGE (10-12Y)", height=3.2, layer="DIMENSIONS")

    datum_x = 22.0
    dxf.add_centerline(datum_x, 102.0, datum_x, 330.0)

    # 1. 3-Size Orthographic Profiles stacked vertically on left half
    size_order = ("small", "medium", "large")
    y_bases = (292.0, 212.0, 132.0)

    for size_key, y_mid in zip(size_order, y_bases):
        spec = PEDIATRIC_SIZES[size_key]
        fingers = _finger_lengths(spec)
        forearm_len = float(spec["forearm_length_mm"])
        prox_r = float(spec["proximal_radius_mm"])
        wrist_r = float(spec["wrist_radius_mm"])
        liner = float(spec["liner_allowance_mm"])
        wall = float(spec["socket_wall_mm"])
        cuff_len = float(spec["upper_cuff_length_mm"])
        upper_r = float(spec["upper_radius_mm"])
        growth = float(spec["growth_slot_travel_mm"])

        scale = 0.42
        gap_elbow = 10.0
        gap_wrist = 5.0
        palm_scaled = 22.0
        x_cuff = datum_x
        x_forearm = x_cuff + cuff_len * scale + gap_elbow
        x_hand = x_forearm + forearm_len * scale + gap_wrist
        idx_scaled = fingers["index"] * scale
        centerline_end = x_hand + palm_scaled + 1.0 + idx_scaled + 8.0

        dxf.add_centerline(datum_x - 6.0, y_mid, centerline_end, y_mid)
        dxf.add_text(
            datum_x + 2.0, y_mid + (upper_r + liner + wall) * scale + 4.5,
            f"{size_key.upper()} ({spec['age_range_years']}Y): FOREARM {forearm_len:.0f} | CUFF {cuff_len:.0f} | TRAVEL {growth:.0f} mm",
            height=2.4, layer="DIMENSIONS",
        )

        # Upper cuff silhouette
        ur_out = (upper_r + liner + wall) * scale
        ur_in = (upper_r + liner) * scale
        dxf.add_rect(x_cuff, y_mid - ur_out, cuff_len * scale, 2.0 * ur_out, layer="OUTLINE")
        dxf.add_line(x_cuff, y_mid + ur_in, x_cuff + cuff_len * scale, y_mid + ur_in, layer="HIDDEN", linetype="DASHED")
        dxf.add_line(x_cuff, y_mid - ur_in, x_cuff + cuff_len * scale, y_mid - ur_in, layer="HIDDEN", linetype="DASHED")

        # Elbow pivot circle
        dxf.add_circle(x_forearm - 0.5 * gap_elbow, y_mid, 5.5, layer="OUTLINE")

        # Forearm tapered silhouette + liner
        pr_out = (prox_r + liner + wall) * scale
        wr_out = (wrist_r + liner + wall) * scale
        dxf.add_polyline(
            [
                (x_forearm, y_mid + pr_out),
                (x_forearm + forearm_len * scale, y_mid + wr_out),
                (x_forearm + forearm_len * scale, y_mid - wr_out),
                (x_forearm, y_mid - pr_out),
            ],
            closed=True,
            layer="OUTLINE",
        )
        dxf.add_line(
            x_forearm, y_mid + prox_r * scale,
            x_forearm + forearm_len * scale, y_mid + wrist_r * scale,
            layer="HIDDEN", linetype="DASHED",
        )
        dxf.add_line(
            x_forearm, y_mid - prox_r * scale,
            x_forearm + forearm_len * scale, y_mid - wrist_r * scale,
            layer="HIDDEN", linetype="DASHED",
        )

        # Palm + index silhouette + tendon
        dxf.add_rect(x_hand, y_mid - 9.0, palm_scaled, 18.0, layer="OUTLINE")
        dxf.add_rect(x_hand + palm_scaled + 1.0, y_mid - 3.5, idx_scaled, 7.0, layer="OUTLINE")
        dxf.add_line(x_forearm + 12.0, y_mid, x_hand + palm_scaled + idx_scaled - 1.5, y_mid, layer="TENDON_PATH", linetype="DASHED")

    # 2. Modular Growth Slot Detail (upper-right)
    gx, gy = 305.0, 268.0
    dxf.add_text(gx, 332.0, "DETAIL: ZERO-PINCH GROWTH RATCHET COLLAR", height=3.0, layer="DIMENSIONS")
    dxf.add_rect(gx, gy, 190.0, 44.0, layer="OUTLINE")
    dxf.add_rect(gx + 20.0, gy + 14.0, 110.0, 16.0, layer="HIDDEN", linetype="DASHED")
    for idx in range(6):
        dxf.add_circle(gx + 30.0 + idx * 18.0, gy + 22.0, 3.2, layer="OUTLINE")
    dxf.add_linear_dimension(gx + 30.0, gy + 44.0, gx + 120.0, gy + 44.0, 8.0, "TRAVEL 20-30 +/-0.2 mm")
    dxf.add_text(gx + 4.0, gy + 3.0, "OVERLAP SLEEVE CLEARANCE 0.35 mm (PINCH-FREE)", height=2.2, layer="DIMENSIONS")

    # 3. Parametric Sizing Table (middle-right: x=290..505, y=102..258)
    tx, ty_top = 290.0, 250.0
    row_h = 14.0
    rows = [
        ("PARAM (MM)", "SMALL", "MEDIUM", "LARGE", "TOL"),
        ("forearm_length_mm", f"{PEDIATRIC_SIZES['small']['forearm_length_mm']:.1f}", f"{PEDIATRIC_SIZES['medium']['forearm_length_mm']:.1f}", f"{PEDIATRIC_SIZES['large']['forearm_length_mm']:.1f}", "+/-0.2"),
        ("proximal_radius_mm", f"{PEDIATRIC_SIZES['small']['proximal_radius_mm']:.1f}", f"{PEDIATRIC_SIZES['medium']['proximal_radius_mm']:.1f}", f"{PEDIATRIC_SIZES['large']['proximal_radius_mm']:.1f}", "+/-0.2"),
        ("wrist_radius_mm", f"{PEDIATRIC_SIZES['small']['wrist_radius_mm']:.1f}", f"{PEDIATRIC_SIZES['medium']['wrist_radius_mm']:.1f}", f"{PEDIATRIC_SIZES['large']['wrist_radius_mm']:.1f}", "+/-0.2"),
        ("liner_allowance_mm", f"{PEDIATRIC_SIZES['small']['liner_allowance_mm']:.1f}", f"{PEDIATRIC_SIZES['medium']['liner_allowance_mm']:.1f}", f"{PEDIATRIC_SIZES['large']['liner_allowance_mm']:.1f}", "+/-0.2"),
        ("upper_cuff_length_mm", f"{PEDIATRIC_SIZES['small']['upper_cuff_length_mm']:.1f}", f"{PEDIATRIC_SIZES['medium']['upper_cuff_length_mm']:.1f}", f"{PEDIATRIC_SIZES['large']['upper_cuff_length_mm']:.1f}", "+/-0.2"),
        ("upper_radius_mm", f"{PEDIATRIC_SIZES['small']['upper_radius_mm']:.1f}", f"{PEDIATRIC_SIZES['medium']['upper_radius_mm']:.1f}", f"{PEDIATRIC_SIZES['large']['upper_radius_mm']:.1f}", "+/-0.2"),
        ("palm_width_mm", f"{PEDIATRIC_SIZES['small']['palm_width_mm']:.1f}", f"{PEDIATRIC_SIZES['medium']['palm_width_mm']:.1f}", f"{PEDIATRIC_SIZES['large']['palm_width_mm']:.1f}", "+/-0.2"),
        ("growth_slot_travel_mm", f"{PEDIATRIC_SIZES['small']['growth_slot_travel_mm']:.1f}", f"{PEDIATRIC_SIZES['medium']['growth_slot_travel_mm']:.1f}", f"{PEDIATRIC_SIZES['large']['growth_slot_travel_mm']:.1f}", "+/-0.2"),
        ("joint_clearance_mm", f"{PEDIATRIC_SIZES['small']['joint_clearance_mm']:.2f}", f"{PEDIATRIC_SIZES['medium']['joint_clearance_mm']:.2f}", f"{PEDIATRIC_SIZES['large']['joint_clearance_mm']:.2f}", "+/-0.05"),
    ]
    col_x = (tx + 2.0, tx + 92.0, tx + 124.0, tx + 158.0, tx + 188.0)
    table_h = len(rows) * row_h
    table_w = 216.0
    dxf.add_rect(tx, ty_top - table_h, table_w, table_h, layer="OUTLINE")
    for idx, row_vals in enumerate(rows):
        row_y = ty_top - (idx + 1) * row_h
        dxf.add_line(tx, row_y, tx + table_w, row_y, layer="OUTLINE")
        for c_idx, val in enumerate(row_vals):
            dxf.add_text(col_x[c_idx], row_y + 4.0, val, height=2.1, layer="DIMENSIONS")
    for cx_line in (tx + 89.0, tx + 121.0, tx + 155.0, tx + 185.0):
        dxf.add_line(cx_line, ty_top, cx_line, ty_top - table_h, layer="OUTLINE")

    return dxf


def generate_all_dxf(output_dir: str) -> list[str]:
    """
    Generate all 4 AC1009 AutoCAD DXF engineering sheets inside ``output_dir``
    and return their deterministic sorted file paths.
    """
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    builders = (
        ("transradial_assembly.dxf", _build_transradial_sheet),
        ("above_elbow_extension.dxf", _build_above_elbow_sheet),
        ("passive_clutch_tendon.dxf", _build_passive_clutch_sheet),
        ("growth_sizing_matrix.dxf", _build_growth_sizing_matrix_sheet),
    )

    generated: list[str] = []
    for filename, builder_fn in builders:
        dxf_doc = builder_fn()
        content = dxf_doc.build()
        target = out_path / filename
        target.write_text(content, encoding="ascii", newline="\n")
        generated.append(str(target))
    return generated


if __name__ == "__main__":
    import sys

    target_dir = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[1] / "dxf")
    for path in generate_all_dxf(target_dir):
        print(path)
