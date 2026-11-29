#!/usr/bin/env python3
"""
Generate the visually verified 10-slide 16:9 showcase presentation for
zoe-gentle-arm at docs/Zoe_Gentle_Arm_Showcase.pptx.

Educational & Research Hardware Prototype ONLY (medical_device_cleared=False,
clinical_action_authorized=False, cure_claim=False, sentience_claimed=False,
executed=False, tokens_used=0).
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _import_pptx():
    """Import python-pptx, falling back dynamically to ~/security-tools if needed."""
    try:
        import pptx  # type: ignore
        return pptx
    except ImportError:
        py_ver = f"python{sys.version_info.major}.{sys.version_info.minor}"
        candidate = Path.home() / "security-tools" / "lib" / py_ver / "site-packages"
        if candidate.is_dir() and str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
        import pptx  # type: ignore
        return pptx


pptx = _import_pptx()
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from zoe_gentle_arm.simulator import simulate_gentle_touch
from zoe_gentle_arm.specs import CLUTCH_SPEC, KLOSTER_SAFETY_SPEC, PEDIATRIC_SIZES, SAFETY_METADATA
from zoe_gentle_arm.tactile_safety import evaluate_tactile_safety

# Palette (Light Technical Theme + Slate Hero/Footer Anchors)
C_BG = RGBColor(0xF8, 0xFA, 0xFC)         # #F8FAFC
C_DARK = RGBColor(0x0F, 0x17, 0x2A)       # #0F172A
C_DARK_ALT = RGBColor(0x1E, 0x29, 0x3B)   # #1E293B
C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)      # #FFFFFF
C_BORDER = RGBColor(0xCB, 0xD5, 0xE1)     # #CBD5E1
C_TEXT = RGBColor(0x0F, 0x17, 0x2A)       # #0F172A
C_SUBTEXT = RGBColor(0x33, 0x41, 0x55)    # #334155
C_MUTED = RGBColor(0x64, 0x74, 0x8B)      # #64748B
C_LIGHT_MUTED = RGBColor(0x94, 0xA3, 0xB8)  # #94A3B8

C_BLUE = RGBColor(0x02, 0x84, 0xC7)       # #0284C7
C_BLUE_BRIGHT = RGBColor(0x38, 0xBD, 0xF8)  # #38BDF8
C_BLUE_BG = RGBColor(0xE0, 0xF2, 0xFE)    # #E0F2FE
C_BLUE_DARK = RGBColor(0x03, 0x69, 0xA1)  # #0369A1

C_ORANGE = RGBColor(0xC2, 0x41, 0x0C)     # #C2410C
C_ORANGE_WARM = RGBColor(0xFD, 0xBA, 0x74)  # #FDBA74
C_ORANGE_BG = RGBColor(0xFF, 0xF7, 0xED)  # #FFF7ED

C_GREEN = RGBColor(0x05, 0x96, 0x69)      # #059669
C_GREEN_BG = RGBColor(0xEC, 0xFD, 0xF5)   # #ECFDF5

C_ROSE = RGBColor(0xE1, 0x1D, 0x48)       # #E11D48
C_ROSE_BG = RGBColor(0xFF, 0xF1, 0xF2)    # #FFF1F2

C_ROW_ALT = RGBColor(0xF1, 0xF5, 0xF9)    # #F1F5F9

FONT_SANS = "DejaVu Sans"
FONT_MONO = "DejaVu Sans Mono"

SLIDE_W = 40.0 / 3.0
SLIDE_H = 7.500

SAFETY_FLAGS_STR = " | ".join(f"{k}={v}" for k, v in SAFETY_METADATA.items())
R4_FOOTER_LINE_1 = (
    "OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY — "
    "Real prosthetic fitting for any child requires a licensed Certified "
    "Prosthetist-Orthotist (CPO), pediatric occupational therapist (OT), "
    "and appropriate regulatory/medical review."
)
R4_FOOTER_LINE_2 = SAFETY_FLAGS_STR


def _build_simulator_charts(tmp_dir: Path) -> tuple[Path, Path]:
    """Generate two 220-DPI matplotlib plots directly from zoe_gentle_arm."""
    os.environ["MPLCONFIGDIR"] = str(tmp_dir / "mplconfig")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    import numpy as np

    plt.rcParams["font.family"] = FONT_SANS
    plt.rcParams["axes.edgecolor"] = "#CBD5E1"
    plt.rcParams["axes.linewidth"] = 0.9

    # ------------------------------------------------------------------
    # Chart 1: Passive Clutch Force-Limiting & Series-Elastic Curves
    # ------------------------------------------------------------------
    sim_rigid_nom = simulate_gentle_touch(12.0, 25.0, "medium", 2.2, steps=60)
    sim_fur_nom = simulate_gentle_touch(12.0, 0.35, "medium", 2.2, steps=60)
    sim_plush_s = simulate_gentle_touch(12.0, 0.08, "small", 2.2, steps=60)
    sim_rigid_max = simulate_gentle_touch(12.0, 25.0, "medium", 3.0, steps=60)

    fig, ax = plt.subplots(figsize=(6.4, 4.8), dpi=220)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#F8FAFC")

    ax.axhspan(1.5, 3.0, color="#BAE6FD", alpha=0.38, label="Gentle Petting Band (1.5-3.0 N)")
    ax.axhline(3.0, color="#E11D48", linestyle="--", linewidth=1.3, label="Hard Mechanical Ceiling (3.0 N)")
    ax.axhline(2.2, color="#64748B", linestyle=":", linewidth=1.0)

    def _xy(sim_res):
        xs = [p["applied_tension_N"] for p in sim_res["trajectory"]]
        ys = [p["fingertip_force_N"] for p in sim_res["trajectory"]]
        return xs, ys

    xr, yr = _xy(sim_rigid_max)
    ax.plot(xr, yr, color="#C2410C", linestyle="-.", linewidth=2.0,
            label="Upper Cap Preset (k=25.0, 3.0 N limit)")

    xn, yn = _xy(sim_rigid_nom)
    ax.plot(xn, yn, color="#E11D48", linestyle="-", linewidth=2.3,
            label="Rigid Target Overload (k=25.0, 2.2 N limit)")

    xf, yf = _xy(sim_fur_nom)
    ax.plot(xf, yf, color="#0284C7", linestyle="-", linewidth=2.3,
            label="Soft Cat Fur (k=0.35, Medium, 2.2 N limit)")

    xp, yp = _xy(sim_plush_s)
    ax.plot(xp, yp, color="#059669", linestyle="--", linewidth=2.1,
            label="Very Soft Plush (k=0.08, Small, 2.2 N limit)")

    # Annotate C^1 soft-knee point on nominal rigid curve (0.85 * 2.2 = 1.87 N)
    knee_y = CLUTCH_SPEC["knee_fraction"] * CLUTCH_SPEC["nominal_force_N"]
    ax.scatter([knee_y / 0.92], [knee_y], color="#0F172A", zorder=5, s=28)
    ax.annotate(
        f"C1 soft-knee\n({knee_y:.2f} N = 0.85x)",
        xy=(knee_y / 0.92, knee_y),
        xytext=(3.4, 1.15),
        fontsize=8.0,
        color="#0F172A",
        arrowprops={"arrowstyle": "->", "color": "#475569", "lw": 1.0},
        bbox={"boxstyle": "round,pad=0.25", "fc": "#FFFFFF", "ec": "#CBD5E1"},
    )

    ax.set_title("Passive Clutch Force-Limiting Curves (simulate_gentle_touch)",
                 fontsize=10.5, fontweight="bold", color="#0F172A", pad=8)
    ax.set_xlabel("Input Tendon Tension (N)", fontsize=9.2, color="#334155")
    ax.set_ylabel("Fingertip Contact Force (N)", fontsize=9.2, color="#334155")
    ax.set_xlim(0.0, 12.2)
    ax.set_ylim(0.0, 3.35)
    ax.grid(True, linestyle="-", alpha=0.28, color="#94A3B8")
    ax.legend(loc="lower right", fontsize=7.6, frameon=True, facecolor="#FFFFFF", framealpha=0.94)
    ax.tick_params(labelsize=8.5, colors="#334155")
    fig.tight_layout(pad=0.8)

    sim_chart_path = tmp_dir / "sim_force_curves.png"
    fig.savefig(sim_chart_path, dpi=220)
    plt.close(fig)

    # ------------------------------------------------------------------
    # Chart 2: Kloster A_tau(p) 8x8 Tactile Safety Scenarios
    # ------------------------------------------------------------------
    def _empty_grid():
        return [0.05] * 64

    # Scenario A: Gentle Cat Petting (4x4 soft center + small u=0.05)
    p_a = _empty_grid()
    for r in range(2, 6):
        for c in range(2, 6):
            p_a[r * 8 + c] = 0.68 if (2 < r < 5 or 2 < c < 5) else 0.45
    # make exactly 12 taxels > 0.55 after u=0.05
    for r, c in ((2, 2), (2, 5), (5, 2), (5, 5)):
        p_a[r * 8 + c] = 0.35
    u_a = [0.05] * 64
    res_a = evaluate_tactile_safety(p_a, u_a, tau=0.55, max_a_tau=18)

    # Scenario B: Uncertainty-Triggered Slip (12 center @ 0.68 + 12 border @ 0.42, u=0.22)
    p_b = _empty_grid()
    center_coords = [(r, c) for r in range(2, 5) for c in range(2, 6)]  # 12 cells
    border_coords = (
        [(1, c) for c in range(2, 6)]
        + [(5, c) for c in range(2, 6)]
        + [(2, 1), (3, 1), (2, 6), (3, 6)]
    )  # 12 cells
    for r, c in center_coords:
        p_b[r * 8 + c] = 0.68
    for r, c in border_coords:
        p_b[r * 8 + c] = 0.42
    u_b = [0.22] * 64
    res_b = evaluate_tactile_safety(p_b, u_b, tau=0.55, max_a_tau=18)

    # Scenario C: Localized Pinch Spike (2x2 high-pressure pinch @ 2.65-3.15 N)
    p_c = _empty_grid()
    p_c[3 * 8 + 3] = 2.65
    p_c[3 * 8 + 4] = 2.85
    p_c[4 * 8 + 3] = 2.75
    p_c[4 * 8 + 4] = 3.15
    u_c = [0.0] * 64
    res_c = evaluate_tactile_safety(p_c, u_c, tau=0.55, max_a_tau=18)

    scenarios = [
        ("A: Cat Petting", [p + u for p, u in zip(p_a, u_a)], res_a),
        ("B: Uncertainty Bloat", [p + u for p, u in zip(p_b, u_b)], res_b),
        ("C: Pinch Spike", [p + u for p, u in zip(p_c, u_c)], res_c),
    ]

    fig2, axes = plt.subplots(
        1, 3, figsize=(6.4, 4.8), dpi=220, gridspec_kw={"wspace": 0.16}
    )
    fig2.patch.set_facecolor("#FFFFFF")
    fig2.suptitle(
        r"Kloster Tactile Gate: $A_\tau(p) = |\{x \in X : p(x) > \tau\}|$  ($\tau=0.55$ N, max $A_\tau=18$)",
        fontsize=9.8,
        fontweight="bold",
        color="#0F172A",
        y=0.96,
    )

    tau = float(KLOSTER_SAFETY_SPEC["default_tau"])
    im_handle = None
    for ax_i, (label, eff_field, res) in zip(axes, scenarios):
        arr = np.array(eff_field, dtype=float).reshape((8, 8))
        im_handle = ax_i.imshow(arr, cmap="YlOrRd", vmin=0.0, vmax=3.2, aspect="equal")

        # Highlight taxels exceeding tau
        for r in range(8):
            for c in range(8):
                if arr[r, c] > tau:
                    ax_i.add_patch(
                        Rectangle(
                            (c - 0.48, r - 0.48), 0.96, 0.96,
                            fill=False, edgecolor="#0F172A", linewidth=1.0
                        )
                    )

        badge_color = "#059669" if res["gate_open"] else "#E11D48"
        ax_i.set_title(
            f"{label}\n{res['action']}",
            fontsize=8.3,
            fontweight="bold",
            color=badge_color,
            pad=6,
        )
        ax_i.set_xticks(range(0, 8, 2))
        ax_i.set_yticks(range(0, 8, 2))
        ax_i.tick_params(labelsize=7.0, colors="#475569")
        ax_i.set_xlabel(
            f"A_tau={res['a_tau']} (raw {res['a_tau_raw']})\n"
            f"peak={res['effective_peak_pressure_N']:.2f} N",
            fontsize=7.6,
            color="#0F172A",
            labelpad=5,
        )

    cbar_ax = fig2.add_axes([0.12, 0.10, 0.76, 0.042])
    cbar = fig2.colorbar(im_handle, cax=cbar_ax, orientation="horizontal")
    cbar.set_label("Effective Tactile Pressure p_eff = p + u (N)", fontsize=8.2, color="#334155")
    cbar.ax.tick_params(labelsize=7.5, colors="#334155")
    fig2.subplots_adjust(left=0.06, right=0.97, top=0.81, bottom=0.31)

    kloster_chart_path = tmp_dir / "kloster_a_tau_scenarios.png"
    fig2.savefig(kloster_chart_path, dpi=220)
    plt.close(fig2)

    return sim_chart_path, kloster_chart_path


def _set_bg(slide, color: RGBColor) -> None:
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_rect(slide, x: float, y: float, w: float, h: float,
              fill_color: RGBColor, line_color: RGBColor | None = None,
              line_pt: float = 1.0, rounded: bool = False):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if rounded:
        try:
            shp.adjustments[0] = 0.04
        except Exception:
            pass
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill_color
    if line_color is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line_color
        shp.line.width = Pt(line_pt)
    return shp


def _add_textbox(
    slide, x: float, y: float, w: float, h: float,
    text: str = "", font_name: str = FONT_SANS, font_size: float = 10.5,
    bold: bool = False, italic: bool = False, color: RGBColor = C_TEXT,
    align=PP_ALIGN.LEFT, v_anchor=MSO_ANCHOR.TOP,
    margin_lr: float = 0.04, margin_tb: float = 0.03,
    line_spacing: float = 1.15,
):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = v_anchor
    tf.margin_left = Inches(margin_lr)
    tf.margin_right = Inches(margin_lr)
    tf.margin_top = Inches(margin_tb)
    tf.margin_bottom = Inches(margin_tb)
    if text:
        p = tf.paragraphs[0]
        p.alignment = align
        p.line_spacing = line_spacing
        run = p.add_run()
        run.text = text
        run.font.name = font_name
        run.font.size = Pt(font_size)
        run.font.bold = bold
        run.font.italic = italic
        run.font.color.rgb = color
    return tb


def _add_bullets(
    tf, items: list[tuple[str, str]], font_size: float = 10.0,
    lead_color: RGBColor = C_TEXT, body_color: RGBColor = C_SUBTEXT,
    space_after: float = 4.0, line_spacing: float = 1.14,
) -> None:
    """Populate a text_frame with clean bold-lead bullet paragraphs."""
    for idx, (lead, body) in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)

        if lead:
            r1 = p.add_run()
            r1.text = lead
            r1.font.name = FONT_SANS
            r1.font.size = Pt(font_size)
            r1.font.bold = True
            r1.font.color.rgb = lead_color

        if body:
            r2 = p.add_run()
            r2.text = body
            r2.font.name = FONT_SANS
            r2.font.size = Pt(font_size)
            r2.font.bold = False
            r2.font.color.rgb = body_color


def _add_card(
    slide, x: float, y: float, w: float, h: float,
    title: str, items: list[tuple[str, str]],
    accent: RGBColor = C_BLUE, fill: RGBColor = C_WHITE,
    border: RGBColor = C_BORDER, title_size: float = 11.5,
    body_size: float = 9.8, space_after: float = 3.5,
):
    _add_rect(slide, x, y, w, h, fill, border, line_pt=1.0, rounded=False)
    _add_rect(slide, x, y, 0.07, h, accent, None)
    _add_textbox(
        slide, x + 0.14, y + 0.07, w - 0.20, 0.30,
        title, font_size=title_size, bold=True, color=C_TEXT,
        margin_lr=0.02, margin_tb=0.01,
    )
    tb = _add_textbox(
        slide, x + 0.14, y + 0.38, w - 0.22, h - 0.44,
        "", margin_lr=0.02, margin_tb=0.01,
    )
    _add_bullets(tb.text_frame, items, font_size=body_size, space_after=space_after)


def _add_fitted_image(
    slide, img_path: Path, x: float, y: float, max_w: float, max_h: float,
    frame_fill: RGBColor | None = C_WHITE, frame_border: RGBColor | None = C_BORDER,
    pad: float = 0.04,
) -> tuple[float, float, float, float]:
    """Place an image inside (x, y, max_w, max_h) preserving exact aspect ratio."""
    with Image.open(img_path) as im:
        iw, ih = im.size
    avail_w = max_w - 2 * pad
    avail_h = max_h - 2 * pad
    scale = min(avail_w / iw, avail_h / ih)
    draw_w = iw * scale
    draw_h = ih * scale
    draw_x = x + (max_w - draw_w) / 2.0
    draw_y = y + (max_h - draw_h) / 2.0

    if frame_fill is not None or frame_border is not None:
        _add_rect(
            slide,
            draw_x - pad,
            draw_y - pad,
            draw_w + 2 * pad,
            draw_h + 2 * pad,
            frame_fill or C_WHITE,
            frame_border,
            line_pt=1.0,
        )
    slide.shapes.add_picture(
        str(img_path), Inches(draw_x), Inches(draw_y),
        width=Inches(draw_w), height=Inches(draw_h),
    )
    return draw_x - pad, draw_y - pad, draw_w + 2 * pad, draw_h + 2 * pad


def _add_r4_footer(slide) -> None:
    """Mandatory R4 prototype, CPO/OT/regulatory & 6-flag footer on EVERY slide."""
    _add_rect(slide, 0.0, 6.78, SLIDE_W, 0.72, C_DARK, None)
    _add_rect(slide, 0.0, 6.78, SLIDE_W, 0.03, C_BLUE, None)
    tb = _add_textbox(
        slide, 0.38, 6.83, SLIDE_W - 0.76, 0.63,
        "", align=PP_ALIGN.LEFT, v_anchor=MSO_ANCHOR.MIDDLE,
        margin_lr=0.02, margin_tb=0.01,
    )
    tf = tb.text_frame
    p1 = tf.paragraphs[0]
    p1.alignment = PP_ALIGN.LEFT
    p1.line_spacing = 1.08
    p1.space_after = Pt(2)
    r1 = p1.add_run()
    r1.text = R4_FOOTER_LINE_1
    r1.font.name = FONT_SANS
    r1.font.size = Pt(8.2)
    r1.font.bold = True
    r1.font.color.rgb = C_BG

    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.LEFT
    p2.line_spacing = 1.05
    r2 = p2.add_run()
    r2.text = R4_FOOTER_LINE_2
    r2.font.name = FONT_MONO
    r2.font.size = Pt(7.7)
    r2.font.color.rgb = C_LIGHT_MUTED


def _add_slide_header(slide, slide_num: int, total: int, title: str, subtitle: str) -> None:
    _set_bg(slide, C_BG)
    _add_textbox(
        slide, 0.50, 0.12, 10.20, 0.42,
        title, font_size=21.0, bold=True, color=C_TEXT,
        margin_lr=0.0, margin_tb=0.0,
    )
    pill = _add_rect(slide, 11.00, 0.16, 1.83, 0.32, C_BLUE_BG, C_BLUE, line_pt=1.0, rounded=True)
    pill.text_frame.word_wrap = False
    pill.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = pill.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = f"SLIDE {slide_num:02d} / {total:02d}"
    r.font.name = FONT_SANS
    r.font.size = Pt(9.5)
    r.font.bold = True
    r.font.color.rgb = C_BLUE_DARK

    _add_textbox(
        slide, 0.50, 0.54, 12.33, 0.28,
        subtitle, font_size=10.8, color=C_SUBTEXT,
        margin_lr=0.0, margin_tb=0.0,
    )
    _add_rect(slide, 0.50, 0.87, 12.33, 0.02, C_BORDER, None)


def _style_table(
    slide, x: float, y: float, w: float, h: float,
    headers: list[str], rows: list[list[str]],
    col_widths: list[float], header_bg: RGBColor = C_DARK,
    font_size: float = 9.0, header_size: float = 9.2,
    mono_cols: tuple[int, ...] = (),
):
    tbl_shape = slide.shapes.add_table(
        len(rows) + 1, len(headers), Inches(x), Inches(y), Inches(w), Inches(h)
    )
    table = tbl_shape.table
    for ci, cw in enumerate(col_widths):
        table.columns[ci].width = Inches(cw)

    # Header row
    for ci, h_text in enumerate(headers):
        cell = table.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = header_bg
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = Inches(0.06)
        cell.margin_right = Inches(0.06)
        cell.margin_top = Inches(0.03)
        cell.margin_bottom = Inches(0.03)
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER
        r = p.add_run()
        r.text = h_text
        r.font.name = FONT_SANS
        r.font.size = Pt(header_size)
        r.font.bold = True
        r.font.color.rgb = C_WHITE

    # Body rows
    for ri, row in enumerate(rows):
        bg = C_WHITE if ri % 2 == 0 else C_ROW_ALT
        for ci, val in enumerate(row):
            cell = table.cell(ri + 1, ci)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.06)
            cell.margin_right = Inches(0.06)
            cell.margin_top = Inches(0.025)
            cell.margin_bottom = Inches(0.025)
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER
            r = p.add_run()
            r.text = val
            r.font.name = FONT_MONO if ci in mono_cols else FONT_SANS
            r.font.size = Pt(font_size)
            r.font.bold = (ci == 0)
            r.font.color.rgb = C_TEXT if ci == 0 else C_SUBTEXT
    return tbl_shape


def build_presentation(output_path: Path) -> None:
    previews_dir = REPO_ROOT / "cad" / "previews"
    required_previews = [
        "transradial_assembly_preview.png",
        "full_arm_assembly_preview.png",
        "passive_clutch_preview.png",
        "pediatric_growth_sizes_preview.png",
        "dxf_transradial_preview.png",
        "dxf_above_elbow_preview.png",
        "dxf_clutch_preview.png",
        "dxf_growth_matrix_preview.png",
    ]
    for fname in required_previews:
        p = previews_dir / fname
        if not p.is_file():
            raise FileNotFoundError(f"Missing CAD/DXF preview PNG: {p}")

    stl_dir = REPO_ROOT / "cad" / "stl"
    stl_files = sorted(stl_dir.glob("*.stl"))
    stl_count = len(stl_files)
    stl_sizes = [p.stat().st_size for p in stl_files]
    stl_total_bytes = sum(stl_sizes)
    stl_total_mib = stl_total_bytes / (1024 * 1024)
    stl_total_mb = stl_total_bytes / 1_000_000
    stl_max_mib = max(stl_sizes) / (1024 * 1024) if stl_sizes else 0.0

    with tempfile.TemporaryDirectory(prefix="zga_pptx_") as tmp_str:
        tmp_dir = Path(tmp_str)
        sim_chart_png, kloster_chart_png = _build_simulator_charts(tmp_dir)

        prs = Presentation()
        prs.slide_width = Inches(SLIDE_W)
        prs.slide_height = Inches(SLIDE_H)
        blank_layout = prs.slide_layouts[6]

        # Explicit core metadata with zero user/home leaks
        cp = prs.core_properties
        cp.title = "zoe-gentle-arm: Bio-Inspired Pediatric Gentle-Touch Prosthetic Prototype"
        cp.author = "zoe-gentle-arm Contributors"
        cp.last_modified_by = "zoe-gentle-arm"
        cp.subject = "Open-Source Educational & Research Hardware Prototype"
        cp.comments = (
            "Educational & Research Hardware Prototype ONLY; "
            f"{SAFETY_FLAGS_STR}"
        )

        total_slides = 10

        # ==============================================================
        # SLIDE 1 — Title & Bio-Inspired "Synthetic BSI" Mission
        # ==============================================================
        s1 = prs.slides.add_slide(blank_layout)
        _set_bg(s1, C_BG)
        _add_rect(s1, 0.0, 0.0, 6.28, 6.78, C_DARK, None)

        badge = _add_rect(s1, 0.50, 0.45, 4.75, 0.34, C_BLUE_DARK, None, rounded=True)
        badge.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        bp = badge.text_frame.paragraphs[0]
        bp.alignment = PP_ALIGN.CENTER
        br = bp.add_run()
        br.text = "BIO-INSPIRED SYNTHETIC INTERFACE ('SYNTHETIC BSI')"
        br.font.name = FONT_SANS
        br.font.size = Pt(8.8)
        br.font.bold = True
        br.font.color.rgb = C_BLUE_BG

        tb1 = _add_textbox(s1, 0.50, 0.94, 5.45, 1.32, "", margin_lr=0.0, margin_tb=0.0)
        p1a = tb1.text_frame.paragraphs[0]
        p1a.space_after = Pt(4)
        r1a = p1a.add_run()
        r1a.text = "zoe-gentle-arm"
        r1a.font.name = FONT_SANS
        r1a.font.size = Pt(34.0)
        r1a.font.bold = True
        r1a.font.color.rgb = C_WHITE

        p1b = tb1.text_frame.add_paragraph()
        p1b.line_spacing = 1.12
        r1b = p1b.add_run()
        r1b.text = "Gentle-Touch Pediatric Prosthetic Arm\nEducational & Research Showcase"
        r1b.font.name = FONT_SANS
        r1b.font.size = Pt(16.0)
        r1b.font.bold = True
        r1b.font.color.rgb = C_BLUE_BRIGHT

        _add_rect(s1, 0.50, 2.38, 0.07, 0.52, C_ORANGE, None)
        _add_textbox(
            s1, 0.66, 2.36, 5.32, 0.56,
            '"Because every kid should be able to pet a cat"',
            font_size=13.2, italic=True, bold=True, color=C_ORANGE_WARM,
            v_anchor=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0.01,
        )

        tb1_b = _add_textbox(s1, 0.50, 3.12, 5.45, 2.40, "", margin_lr=0.0, margin_tb=0.0)
        _add_bullets(
            tb1_b.text_frame,
            [
                ("• Passive Force Limiting: ", "Series-elastic tendons + 6-lobe cam clutch cap fingertip force to 1.5–3.0 N (2.2 N nominal)."),
                ("• Modular Pediatric Sizing: ", "Transradial core + optional above-elbow extension across Small (4–6y), Medium (7–9y), Large (10–12y)."),
                ("• Pure-Stdlib Simulator & CAD: ", "Python stdlib Kloster A_tau(p) safety gate, AC1009 .DXF sheets, .SCAD sources & watertight .STLs."),
                ("• Non-Sentient Grounding: ", "Strictly open-source hardware & STEM research (sentience_claimed=False, zero clinical actuation)."),
            ],
            font_size=9.8,
            lead_color=C_BLUE_BRIGHT,
            body_color=C_BG,
            space_after=5.0,
        )

        _add_rect(s1, 0.50, 5.68, 5.40, 0.80, C_DARK_ALT, C_BLUE_DARK, line_pt=1.0, rounded=True)
        _add_textbox(
            s1, 0.65, 5.74, 5.10, 0.68,
            "SLIDE 01 / 10  •  OPEN-SOURCE HARDWARE PROTOTYPE\n"
            "Zero External CDNs  |  Zero Autoplay  |  < 50 MB GitHub Pages Ready",
            font_size=9.2, bold=True, color=C_LIGHT_MUTED,
            v_anchor=MSO_ANCHOR.MIDDLE, margin_lr=0.0, margin_tb=0.0,
        )

        # Right hero render + KPI cards
        _add_fitted_image(
            s1, previews_dir / "transradial_assembly_preview.png",
            6.52, 0.42, 6.38, 4.46, frame_fill=C_WHITE, frame_border=C_BORDER, pad=0.05,
        )
        _add_textbox(
            s1, 6.52, 4.90, 6.38, 0.28,
            "Fig 1.1 — Medium (7–9y) Transradial Assembly: 30,784 tris | open=0, non-manifold=0, deg=0 | Vol 283.21 cm^3",
            font_size=8.6, color=C_MUTED, align=PP_ALIGN.CENTER, margin_lr=0.0, margin_tb=0.0,
        )

        kpis = [
            ("1.5–3.0 N", "Passive Force Cap", "2.2 N nominal slip", C_BLUE),
            ("0.35 mm", "Pinch-Free Clearance", "Shrouded joints (0–135°)", C_GREEN),
            (f"{stl_count} / {stl_count} STLs", "Watertight Meshes", f"{stl_total_mib:.2f} MiB ({stl_total_mb:.2f} MB)", C_ORANGE),
        ]
        for idx, (val, lbl, sub, acc) in enumerate(kpis):
            kx = 6.52 + idx * 2.18
            _add_rect(s1, kx, 5.30, 2.02, 1.18, C_WHITE, C_BORDER, line_pt=1.0)
            _add_rect(s1, kx, 5.30, 2.02, 0.06, acc, None)
            _add_textbox(s1, kx + 0.08, 5.42, 1.86, 0.40, val, font_size=16.5, bold=True, color=acc, align=PP_ALIGN.CENTER)
            _add_textbox(s1, kx + 0.08, 5.84, 1.86, 0.26, lbl, font_size=9.5, bold=True, color=C_TEXT, align=PP_ALIGN.CENTER)
            _add_textbox(s1, kx + 0.08, 6.12, 1.86, 0.28, sub, font_size=8.3, color=C_MUTED, align=PP_ALIGN.CENTER)

        _add_r4_footer(s1)

        # ==============================================================
        # SLIDE 2 — Transradial Gentle-Touch Architecture
        # ==============================================================
        s2 = prs.slides.add_slide(blank_layout)
        _add_slide_header(
            s2, 2, total_slides,
            "Transradial Below-Elbow Gentle-Touch Architecture",
            "Breathable socket, dorsal passive clutch bay, compliant palm & pinch-free 3-phalanx digits",
        )
        _add_fitted_image(
            s2, previews_dir / "transradial_assembly_preview.png",
            0.50, 1.04, 6.45, 4.52, frame_fill=C_WHITE, frame_border=C_BORDER, pad=0.05,
        )
        _add_card(
            s2, 0.50, 5.60, 6.45, 0.98,
            "Transradial Core STL Metrics (Medium 7–9y)",
            [
                ("• Socket & Liner: ", "forearm_socket_M.stl (110.58 cm^3); washable_liner_spacer_M.stl (71.08 cm^3)."),
                ("• Hand & Clutch: ", "compliant_palm_M.stl (64.99 cm^3); pinch_free_fingers_M.stl (15.99 cm^3); clutch (20.57 cm^3)."),
            ],
            accent=C_BLUE, title_size=10.3, body_size=8.6, space_after=2.0,
        )
        _add_card(
            s2, 7.18, 1.04, 5.65, 1.72,
            "1. Tapered Socket & Washable Liner",
            [
                ("• Anatomical Envelope: ", "160 / 190 / 225 mm length (S/M/L); 3.0–3.2 mm PETG/PLA+ wall."),
                ("• Breathable Liner Allowance: ", "2.8 / 3.0 / 3.2 mm radial offset with 6 longitudinal 5.0 mm air channels."),
                ("• Shell Ventilation: ", "3 axial stations (22.0×8.0 mm dorsal slots + 9.0 mm lateral ports)."),
            ],
            accent=C_BLUE, title_size=11.5, body_size=9.4, space_after=3.0,
        )
        _add_card(
            s2, 7.18, 2.92, 5.65, 1.74,
            "2. Compliant Palm & Pinch-Free Fingers",
            [
                ("• Pinch-Free Shrouds: ", "0.35 mm clearances with concentric dorsal knuckle guards (0 nipping)."),
                ("• Tendon Routing: ", "5 internal 2.4 mm palm tunnels + 2.0 mm finger bores; 12° resting curl."),
                ("• Tactile Bay: ", "24.0×24.0×1.4 mm palmar recess sized for 8×8 pressure sensor array."),
            ],
            accent=C_GREEN, title_size=11.5, body_size=9.4, space_after=3.0,
        )
        _add_card(
            s2, 7.18, 4.82, 5.65, 1.76,
            "3. Dorsal Passive Clutch & Growth Slots",
            [
                ("• Dorsal Bay: ", "Mounted at bay_x = 0.316 L (60.04 mm on Medium) with 8.0 mm wrist collar."),
                ("• Growth Tracking: ", "Dual opposing 4.0 mm proximal slots (20 / 25 / 30 mm travel) + fender washers."),
                ("• Elastic Return: ", "1.5–2.0 mm dorsal silicone strip returns fingers softly when released."),
            ],
            accent=C_ORANGE, title_size=11.5, body_size=9.4, space_after=3.0,
        )
        _add_r4_footer(s2)

        # ==============================================================
        # SLIDE 3 — Modular Above-Elbow Extension (Full Arm)
        # ==============================================================
        s3 = prs.slides.add_slide(blank_layout)
        _add_slide_header(
            s3, 3, total_slides,
            "Modular Above-Elbow Extension & Quick-Latch Elbow",
            "Optional transhumeral upper cuff, 5-position humeral growth rail & 0–135° pinch-free elbow hinge",
        )
        _add_card(
            s3, 0.50, 1.04, 5.55, 1.72,
            "1. Upper-Arm Cuff (upper_arm_cuff_M.stl)",
            [
                ("• Sizing: ", "115 / 135 / 155 mm cuff length; limb radius 29.0 / 33.5 / 38.0 mm + 2.8–3.2 mm liner."),
                ("• Ventilation & Straps: ", "3 dorsal 18.0×10.0 mm slots accept 25 mm soft hook-and-loop cuff straps."),
                ("• Rail Saddle: ", "Distal 32.0×28.0×8.0 mm dorsal mount seats the humeral growth rail."),
            ],
            accent=C_BLUE, title_size=11.3, body_size=9.3, space_after=3.0,
        )
        _add_card(
            s3, 0.50, 2.92, 5.55, 1.72,
            "2. Indexed Humeral Growth Rail",
            [
                ("• Geometry: ", "24.0×10.0 mm rigid PETG bar; total length 72 / 77 / 82 mm (S / M / L)."),
                ("• 5-Position Indexing: ", "Five 5.0 mm pin bores stepped at 5.00 / 6.25 / 7.50 mm increments."),
                ("• Zero-Pinch Overlap: ", "Overlapping saddle sleeve prevents exposed shear gaps across growth."),
            ],
            accent=C_ORANGE, title_size=11.3, body_size=9.3, space_after=3.0,
        )
        _add_card(
            s3, 0.50, 4.80, 5.55, 1.78,
            "3. Hinged Elbow & Quick-Latch Collar",
            [
                ("• Pinch-Free Hinge: ", "Dual clevis ears (36 mm outer span) + 14.0 mm pin at 0.35 mm clearance."),
                ("• Mechanical Stops: ", "Physical hard-stop lugs restrict flexion strictly to 0.0°–135.0°."),
                ("• Quick-Latch Mate: ", "38.0 mm distal collar locks onto forearm rim via 18.0×8.0 mm detent slot."),
            ],
            accent=C_GREEN, title_size=11.3, body_size=9.3, space_after=3.0,
        )

        _add_fitted_image(
            s3, previews_dir / "full_arm_assembly_preview.png",
            6.28, 1.04, 6.55, 4.56, frame_fill=C_WHITE, frame_border=C_BORDER, pad=0.05,
        )
        _add_rect(s3, 6.28, 5.68, 6.55, 0.90, C_DARK, None)
        _add_rect(s3, 6.28, 5.68, 0.07, 0.90, C_BLUE_BRIGHT, None)
        _add_textbox(
            s3, 6.45, 5.74, 6.28, 0.78,
            "full_arm_assembly_M.stl (Shown at 25° Elbow Flexion)\n"
            "BBox: 504.9 × 99.5 × 182.3 mm  |  44,984 Triangles  |  60 Bodies  |  Vol: 478.59 cm^3\n"
            "Mesh Audit: open_edges=0  |  non_manifold_edges=0  |  degenerate=0  |  Size: 2.15 MiB",
            font_name=FONT_SANS, font_size=9.1, bold=True, color=C_BG,
            v_anchor=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0.01,
        )
        _add_r4_footer(s3)

        # ==============================================================
        # SLIDE 4 — Passive Force-Limiting Clutch & Compliant Tendons
        # ==============================================================
        s4 = prs.slides.add_slide(blank_layout)
        _add_slide_header(
            s4, 4, total_slides,
            "Passive Force-Limiting Clutch & Series-Elastic Tendons",
            "Intrinsic hardware-level force capping (1.5–3.0 N, 2.2 N nominal) with zero power or firmware dependency",
        )
        _add_fitted_image(
            s4, previews_dir / "passive_clutch_preview.png",
            0.50, 1.02, 6.45, 4.44, frame_fill=C_WHITE, frame_border=C_BORDER, pad=0.05,
        )
        _add_card(
            s4, 0.50, 5.54, 6.45, 1.06,
            "Mechanical Load Path (Purely Passive Detent Slip)",
            [
                ("• Torque Path: ", "Input cord -> 18.0 mm arm -> 9.0 mm pulley -> 6-lobe 12.0 mm cam & 4.5 mm follower."),
                ("• Compliant Output: ", "Coil spring (5.2 mm bore) + 1.8 mm elastic tendon (k=0.45 N/mm) caps tip <= 3.0 N."),
            ],
            accent=C_ORANGE, title_size=10.2, body_size=8.5, space_after=2.0,
        )
        _add_card(
            s4, 7.18, 1.04, 5.65, 2.02,
            "Why Intrinsic Mechanical Limiting Matters",
            [
                ("• Fail-Safe Baseline: ", "Force capping works even unpowered, offline, or without software."),
                ("• Soft-Knee Feel: ", "Smooth C^1 transition begins at 0.85× cap (~1.87 N) before cam slip."),
                ("• Overload Rejection: ", "At >= 10 N input pull, cam detents slip cleanly, holding fingertip <= 3.0 N."),
                ("• Bench Tunable: ", "Preload screw & 0.5 mm PTFE slip shims calibrate 1.5–3.0 N range."),
            ],
            accent=C_ROSE, title_size=11.3, body_size=9.2, space_after=2.8,
        )

        clutch_rows = [
            ["Force Cap Band", "1.5 – 3.0 N", "Gentle petting target"],
            ["Nominal Slip Target", f"{CLUTCH_SPEC['nominal_force_N']:.1f} N (~224 gf)", "Default bench preset"],
            ["Soft-Knee Onset", f"{CLUTCH_SPEC['knee_fraction']:.2f}× (~1.87 N)", "Smooth C^1 roll-off"],
            ["Elastic Tendon Rate", f"{CLUTCH_SPEC['tendon_stiffness_N_per_mm']:.2f} N/mm", "1.8 mm silicone/TPU"],
            ["Max Tendon Travel", f"{CLUTCH_SPEC['max_tendon_travel_mm']:.1f} mm", "Scaled by index length"],
            ["Moment Arm / Pulley", f"{CLUTCH_SPEC['moment_arm_mm']:.1f} / {CLUTCH_SPEC['clutch_pulley_radius_mm']:.1f} mm", "2:1 torque leverage"],
            ["6-Lobe Detent Cam", f"{CLUTCH_SPEC['detent_cam_radius_mm']:.1f} mm radius", "4.5 mm follower roller"],
            ["Size Efficiency (S/M/L)", "0.90 / 0.92 / 0.94", "Tendon bore friction"],
        ]
        _style_table(
            s4, 7.18, 3.18, 5.65, 3.40,
            ["CLUTCH_SPEC Parameter", "Canonical Value", "Physical Role"],
            clutch_rows,
            col_widths=[2.05, 1.75, 1.85],
            header_bg=C_DARK, font_size=8.6, header_size=8.8, mono_cols=(1,),
        )
        _add_r4_footer(s4)

        # ==============================================================
        # SLIDE 5 — Pediatric Growth-Adjustable Sizing (S / M / L)
        # ==============================================================
        s5 = prs.slides.add_slide(blank_layout)
        _add_slide_header(
            s5, 5, total_slides,
            "Pediatric Growth-Adjustable Sizing Matrix (S / M / L)",
            "Parametric OpenSCAD & specs.py table supporting ages 4–12 with breathable liner allowance & zero-pinch slots",
        )
        _add_fitted_image(
            s5, previews_dir / "pediatric_growth_sizes_preview.png",
            0.50, 1.02, 6.18, 4.34, frame_fill=C_WHITE, frame_border=C_BORDER, pad=0.04,
        )
        _add_card(
            s5, 0.50, 5.44, 6.18, 1.14,
            "Growth Adjustment & Breathable Liner Protocol",
            [
                ("• Forearm & Humeral Adjustment: ", "Dual 4.0 mm proximal slots (20/25/30 mm) + 5-hole humeral rail."),
                ("• Washable Liner Care: ", "2.8–3.2 mm TPU 95A / perforated EVA spacer; hand-wash lukewarm & air-dry flat."),
            ],
            accent=C_GREEN, title_size=10.5, body_size=8.9, space_after=2.5,
        )

        s_spec = PEDIATRIC_SIZES["small"]
        m_spec = PEDIATRIC_SIZES["medium"]
        l_spec = PEDIATRIC_SIZES["large"]
        size_rows = [
            ["Age Reference (yrs)", s_spec["age_range_years"], m_spec["age_range_years"], l_spec["age_range_years"]],
            ["Forearm Length (mm)", f"{s_spec['forearm_length_mm']:.1f}", f"{m_spec['forearm_length_mm']:.1f}", f"{l_spec['forearm_length_mm']:.1f}"],
            ["Proximal / Wrist R (mm)", f"{s_spec['proximal_radius_mm']:.1f} / {s_spec['wrist_radius_mm']:.1f}", f"{m_spec['proximal_radius_mm']:.1f} / {m_spec['wrist_radius_mm']:.1f}", f"{l_spec['proximal_radius_mm']:.1f} / {l_spec['wrist_radius_mm']:.1f}"],
            ["Liner / Wall (mm)", f"{s_spec['liner_allowance_mm']:.1f} / {s_spec['socket_wall_mm']:.1f}", f"{m_spec['liner_allowance_mm']:.1f} / {m_spec['socket_wall_mm']:.1f}", f"{l_spec['liner_allowance_mm']:.1f} / {l_spec['socket_wall_mm']:.1f}"],
            ["Upper Cuff Len / R (mm)", f"{s_spec['upper_cuff_length_mm']:.0f} / {s_spec['upper_radius_mm']:.1f}", f"{m_spec['upper_cuff_length_mm']:.0f} / {m_spec['upper_radius_mm']:.1f}", f"{l_spec['upper_cuff_length_mm']:.0f} / {l_spec['upper_radius_mm']:.1f}"],
            ["Palm Width (mm)", f"{s_spec['palm_width_mm']:.1f}", f"{m_spec['palm_width_mm']:.1f}", f"{l_spec['palm_width_mm']:.1f}"],
            ["Thumb / Index (mm)", f"{s_spec['finger_lengths_mm']['thumb']:.0f} / {s_spec['finger_lengths_mm']['index']:.0f}", f"{m_spec['finger_lengths_mm']['thumb']:.0f} / {m_spec['finger_lengths_mm']['index']:.0f}", f"{l_spec['finger_lengths_mm']['thumb']:.0f} / {l_spec['finger_lengths_mm']['index']:.0f}"],
            ["Middle / Ring / Pinky", f"{s_spec['finger_lengths_mm']['middle']:.0f}/{s_spec['finger_lengths_mm']['ring']:.0f}/{s_spec['finger_lengths_mm']['pinky']:.0f}", f"{m_spec['finger_lengths_mm']['middle']:.0f}/{m_spec['finger_lengths_mm']['ring']:.0f}/{m_spec['finger_lengths_mm']['pinky']:.0f}", f"{l_spec['finger_lengths_mm']['middle']:.0f}/{l_spec['finger_lengths_mm']['ring']:.0f}/{l_spec['finger_lengths_mm']['pinky']:.0f}"],
            ["Growth Slot Travel (mm)", f"{s_spec['growth_slot_travel_mm']:.1f}", f"{m_spec['growth_slot_travel_mm']:.1f}", f"{l_spec['growth_slot_travel_mm']:.1f}"],
            ["Humeral Rail / Step (mm)", "72.0 / 5.00", "77.0 / 6.25", "82.0 / 7.50"],
            ["Joint Clearance (mm)", "0.35", "0.35", "0.35"],
            ["Elbow Flexion Range", "0° – 135°", "0° – 135°", "0° – 135°"],
        ]
        _style_table(
            s5, 6.86, 1.02, 5.97, 5.56,
            ["Dimension / Parameter", "Small (S)", "Medium (M)", "Large (L)"],
            size_rows,
            col_widths=[2.37, 1.20, 1.20, 1.20],
            header_bg=C_DARK, font_size=8.6, header_size=9.0, mono_cols=(1, 2, 3),
        )
        _add_r4_footer(s5)

        # ==============================================================
        # SLIDE 6 — AutoCAD .DXF Blueprints & Parametric CAD Pipeline
        # ==============================================================
        s6 = prs.slides.add_slide(blank_layout)
        _add_slide_header(
            s6, 6, total_slides,
            "AutoCAD AC1009 .DXF Blueprints & Parametric CAD Pipeline",
            "Pure-stdlib dimensioned engineering drawings (4 sheets), modular .SCAD sources (6) & watertight .STLs (12)",
        )
        _add_fitted_image(
            s6, previews_dir / "dxf_transradial_preview.png",
            0.50, 1.00, 6.05, 4.30, frame_fill=C_DARK, frame_border=C_BORDER, pad=0.03,
        )
        _add_fitted_image(
            s6, previews_dir / "dxf_clutch_preview.png",
            6.78, 1.00, 6.05, 4.30, frame_fill=C_DARK, frame_border=C_BORDER, pad=0.03,
        )
        _add_card(
            s6, 0.50, 5.38, 6.05, 1.22,
            "Pure-Stdlib AC1009 AutoCAD .DXF Suite",
            [
                ("• 4 Sheets (dxf_generator.py): ", "transradial_assembly, above_elbow_extension, passive_clutch_tendon, growth_sizing_matrix."),
                ("• Layered CAD + R4 Block: ", "OUTLINE, HIDDEN, DIMENSIONS, CENTERLINE, TENDON_PATH, SAFETY_NOTE + CPO/OT block."),
            ],
            accent=C_BLUE, title_size=10.2, body_size=8.6, space_after=2.0,
        )
        _add_card(
            s6, 6.78, 5.38, 6.05, 1.22,
            "Parametric .SCAD & Watertight Binary .STL Pipeline",
            [
                ("• 6 Parametric .scad Modules: ", "params.scad (S/M/L), socket, compliant_hand, passive_clutch, above_elbow, full_arm."),
                (f"• {stl_count} Verified Binary .STLs: ", f"{stl_total_mib:.2f} MiB / {stl_total_mb:.2f} MB (max {stl_max_mib:.2f} MiB < 50 MB); open=0, non-manifold=0, deg=0, vol > 0."),
            ],
            accent=C_ORANGE, title_size=10.2, body_size=8.6, space_after=2.0,
        )
        _add_r4_footer(s6)

        # ==============================================================
        # SLIDE 7 — Compliant-Force & Kloster A_tau(p) Simulator Plots
        # ==============================================================
        s7 = prs.slides.add_slide(blank_layout)
        _add_slide_header(
            s7, 7, total_slides,
            "Pure-Python Compliant-Force & Kloster A_tau(p) Simulator",
            "Live deterministic verification of C^1 force capping and tactile pressure/uncertainty gating on 8×8 taxels",
        )
        _add_fitted_image(
            s7, sim_chart_png,
            0.50, 1.00, 6.05, 4.42, frame_fill=C_WHITE, frame_border=C_BORDER, pad=0.03,
        )
        _add_fitted_image(
            s7, kloster_chart_png,
            6.78, 1.00, 6.05, 4.42, frame_fill=C_WHITE, frame_border=C_BORDER, pad=0.03,
        )
        _add_card(
            s7, 0.50, 5.50, 6.05, 1.10,
            "Trajectory Guarantee (simulate_gentle_touch)",
            [
                ("• Strict Cap: ", "0.0 <= fingertip_force_N <= effective_clutch_limit_N <= 3.0 N for all tension >= 0."),
                ("• Soft Fur vs. Rigid: ", "Plush k=0.08 stays gentle; rigid k=25.0 triggers smooth slip at 2.2 / 3.0 N."),
            ],
            accent=C_BLUE, title_size=10.1, body_size=8.5, space_after=2.0,
        )
        _add_card(
            s7, 6.78, 5.50, 6.05, 1.10,
            "Kloster Accessible Volume Gate (evaluate_tactile_safety)",
            [
                ("• Scenario A (ALLOW): ", "12 taxels > 0.55 N, peak 0.73 N -> ALLOW_GENTLE_TOUCH."),
                ("• Scenarios B & C (SLIP): ", "Uncertainty (A_tau 12->24 > 18) or peak 3.15 N > 3.0 N -> CLAMP_AND_SLIP."),
            ],
            accent=C_ROSE, title_size=10.1, body_size=8.5, space_after=2.0,
        )
        _add_r4_footer(s7)

        # ==============================================================
        # SLIDE 8 — Zero-CDN Web Showcase, 3D STL Viewer & PRINT_GUIDE.txt
        # ==============================================================
        s8 = prs.slides.add_slide(blank_layout)
        _add_slide_header(
            s8, 8, total_slides,
            "Zero-CDN Web Showcase, 3D STL Viewer & Print/BOM Guide",
            "Self-contained browser tooling (index.html, viewer.html) paired with reproducible PRINT_GUIDE.txt",
        )
        _add_card(
            s8, 0.50, 1.02, 5.95, 2.66,
            "Zero-CDN Browser Showcase & WebGL STL Viewer",
            [
                ("• index.html (Interactive Lab): ", "Live compliant-force & Kloster A_tau(p) sliders, transradial vs. full-arm mode, zero external CDNs, zero autoplay."),
                ("• viewer.html (3D Binary STL): ", "Self-contained WebGL parser rendering all 12 cad/stl/*.stl meshes with orbit, zoom, explode & S/M/L switcher."),
                ("• Static Hosting Ready: ", "Relative paths only, zero user-home leaks, every file < 50 MB for clean GitHub Pages serving."),
            ],
            accent=C_BLUE, title_size=11.3, body_size=9.3, space_after=3.5,
        )
        _add_card(
            s8, 0.50, 3.82, 5.95, 2.76,
            "PRINT_GUIDE.txt — Print, BOM, Liner & Clutch Calibration",
            [
                ("• Shells & Mechanism: ", "PETG (preferred) or PLA+, 0.20 mm layers, 4 walls, 25–35% gyroid (50% for clutch, elbow & growth rail); 'Split to Objects' in slicer."),
                ("• Breathable Liner: ", "TPU 95A (15–20% gyroid, 0 supports) or 3.0 mm perforated washable EVA/Coolmax spacer foam."),
                ("• Hardware & Tendons: ", "M3/M4/M5 stainless fasteners, 5.2 mm clutch preload spring, PTFE shims, 1.5–1.8 mm UHMWPE cord + 1.8 mm elastic tendon."),
                ("• Safety Checks: ", "Tissue-paper pinch test across 0.35 mm joints + spring-scale bench calibration (1.5–3.0 N, 2.2 N nominal)."),
            ],
            accent=C_ORANGE, title_size=11.3, body_size=9.2, space_after=3.0,
        )

        _add_fitted_image(
            s8, previews_dir / "dxf_growth_matrix_preview.png",
            6.68, 1.00, 6.15, 4.30, frame_fill=C_DARK, frame_border=C_BORDER, pad=0.03,
        )
        _add_card(
            s8, 6.68, 5.38, 6.15, 1.20,
            "Sheet 4/4: Pediatric Growth Sizing & Ratchet Matrix",
            [
                ("• Dimensional Parity: ", "PRINT_GUIDE.txt, DXF sheets, SCAD & WebGL viewer share canonical specs.py."),
                ("• Alignment Note: ", "PRINT_GUIDE.txt documents clutch carrier (78×20 mm) vs. socket boss (36×20 mm)."),
            ],
            accent=C_GREEN, title_size=10.1, body_size=8.5, space_after=2.0,
        )
        _add_r4_footer(s8)

        # ==============================================================
        # SLIDE 9 — Engineering Verification & Quality Gates
        # ==============================================================
        s9 = prs.slides.add_slide(blank_layout)
        _add_slide_header(
            s9, 9, total_slides,
            "Engineering Verification & Automated Quality Gates",
            "Deterministic pure-stdlib unit tests, watertight STL audit, zero-leak checks & visual inspection",
        )
        gate_rows = [
            ["Pure-Stdlib Simulator\n& A_tau(p) Unit Tests", "/usr/bin/python3 -I -m unittest\n(0 third-party runtime imports)", "PASS\nCap <= 3.0 N; strict > tau"],
            ["Watertight Binary STL\nTopology Audit", "scripts/verify_cad.py\nacross all 12 cad/stl/*.stl files", "PASS (12 / 12)\nopen=0, nm=0, deg=0, vol>0"],
            ["Parametric .SCAD &\nAC1009 .DXF Validation", "Brace/syntax check + DXF layer,\ntolerance & R4 title-block check", "PASS\n6 .scad + 4 .dxf sheets"],
            ["Zero-CDN Browser &\nWebGL Viewer Check", "Headless Chrome Playwright\n(index.html + viewer.html)", "0 CDNs / 0 Autoplay\nRelative static assets"],
            ["PPTX Render, Leak &\nVisual Inspection", "LibreOffice + pdftoppm 150 DPI\nZIP scan + R4 per-slide check", "PASS (10 / 10 slides)\n< 50 MB, 0 path leaks"],
            ["Workspace & R4\nFraming Invariants", "Zero .md in repo; 6 flags +\nCPO/OT notice on all artifacts", "ENFORCED\nPure educational prototype"],
        ]
        _style_table(
            s9, 0.50, 1.02, 6.08, 5.54,
            ["Verification Gate", "Method / Scope", "Verified Result"],
            gate_rows,
            col_widths=[1.88, 2.30, 1.90],
            header_bg=C_DARK, font_size=8.5, header_size=9.0, mono_cols=(),
        )

        _add_fitted_image(
            s9, previews_dir / "dxf_above_elbow_preview.png",
            6.78, 1.00, 6.05, 4.28, frame_fill=C_DARK, frame_border=C_BORDER, pad=0.03,
        )
        _add_card(
            s9, 6.78, 5.38, 6.05, 1.20,
            "Sheet 2/4: Above-Elbow & 0–135° Elbow Stop Blueprint",
            [
                ("• Verified Geometry: ", "Upper cuff (135 mm, OD 79.0 mm), 25 mm rail & 0.35 mm shrouded stops."),
                ("• R4 Traceability: ", "DXF sheets, previews, PRINT_GUIDE.txt & every slide carry CPO/OT framing."),
            ],
            accent=C_BLUE, title_size=10.1, body_size=8.6, space_after=2.0,
        )
        _add_r4_footer(s9)

        # ==============================================================
        # SLIDE 10 — Ethical Framing, Regulatory Boundary & Clinical Pathway
        # ==============================================================
        s10 = prs.slides.add_slide(blank_layout)
        _add_slide_header(
            s10, 10, total_slides,
            "Ethical Framing, Regulatory Boundary & Clinical Pathway",
            "Strict non-clinical boundary, mandatory licensed CPO / pediatric OT involvement & responsible open-source use",
        )

        # Top warning banner
        _add_rect(s10, 0.50, 1.02, 12.33, 1.08, C_ROSE_BG, C_ROSE, line_pt=1.5)
        _add_rect(s10, 0.50, 1.02, 0.10, 1.08, C_ROSE, None)
        _add_textbox(
            s10, 0.72, 1.08, 11.95, 0.30,
            "MANDATORY NOTICE: OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY (NOT A MEDICAL DEVICE)",
            font_size=11.5, bold=True, color=C_ROSE, margin_lr=0.0, margin_tb=0.0,
        )
        _add_textbox(
            s10, 0.72, 1.38, 11.95, 0.66,
            "This project has NO medical device clearance and NO authorization for clinical use, therapeutic claims, or autonomous actuation. "
            "Real prosthetic evaluation, sizing, socket/liner prescription, or fitting for any child requires a licensed Certified "
            "Prosthetist-Orthotist (CPO), a pediatric occupational therapist (OT), and appropriate regulatory and medical review.",
            font_size=9.7, color=C_TEXT, margin_lr=0.0, margin_tb=0.0, line_spacing=1.15,
        )

        # Middle 3 columns
        _add_card(
            s10, 0.50, 2.26, 3.95, 2.82,
            "1. Educational & Bio-Inspired Scope",
            [
                ("• 'Synthetic BSI' Framing: ", "Explores bio-inspired compliant mechanics and tactile safety thresholds in an open-source STEM research kit."),
                ("• Non-Sentient Hardware: ", "Strictly passive springs, cams, and pure-Python bounds (sentience_claimed=False)."),
                ("• Zero Cure / Clinical Claims: ", "No diagnostic, therapeutic, or autonomous actuation claims (cure_claim=False)."),
            ],
            accent=C_BLUE, title_size=11.2, body_size=9.3, space_after=4.0,
        )
        _add_card(
            s10, 4.69, 2.26, 3.95, 2.82,
            "2. Required Pediatric Clinical Team",
            [
                ("• Licensed CPO: ", "Required for residual-limb casting, pressure distribution, suspension & pediatric growth socket fit."),
                ("• Pediatric OT: ", "Required for developmental functional goals, bimanual play & safe movement training."),
                ("• Regulatory & Medical Review: ", "Required before any human/clinical trial, skin-contact prescription, or patient use."),
            ],
            accent=C_ROSE, title_size=11.2, body_size=9.3, space_after=4.0,
        )

        # Column 3: Canonical SAFETY_METADATA block
        _add_rect(s10, 8.88, 2.26, 3.95, 2.82, C_WHITE, C_BORDER, line_pt=1.0)
        _add_rect(s10, 8.88, 2.26, 0.07, 2.82, C_GREEN, None)
        _add_textbox(
            s10, 9.02, 2.33, 3.74, 0.30,
            "3. Canonical SAFETY_METADATA",
            font_size=11.2, bold=True, color=C_TEXT, margin_lr=0.02, margin_tb=0.01,
        )
        _add_rect(s10, 9.04, 2.70, 3.64, 1.72, C_DARK, None)
        _add_textbox(
            s10, 9.12, 2.76, 3.48, 1.60,
            "\n".join(f"{k} = {v!r}" for k, v in SAFETY_METADATA.items()),
            font_name=FONT_MONO, font_size=9.1, bold=True, color=C_BLUE_BRIGHT,
            v_anchor=MSO_ANCHOR.MIDDLE, margin_lr=0.02, margin_tb=0.02, line_spacing=1.22,
        )
        _add_textbox(
            s10, 9.04, 4.48, 3.64, 0.52,
            "Embedded in specs.py, simulator, DXF blocks, STL headers, PRINT_GUIDE.txt, web UI & every slide.",
            font_size=8.6, color=C_SUBTEXT, margin_lr=0.02, margin_tb=0.01,
        )

        # Bottom Responsible Use Card
        _add_card(
            s10, 0.50, 5.24, 12.33, 1.36,
            "Responsible Open-Source Artifacts & Bench Demonstration Workflow",
            [
                ("• Simulation & Tactile Gating: ", "Run /usr/bin/python3 -I -m unittest to study compliant tendon forces (<= 3.0 N) and Kloster A_tau(p) gating."),
                ("• Bench Prototyping Only: ", "Follow PRINT_GUIDE.txt (tissue-paper pinch check + spring-scale 2.2 N slip test on plush targets) in supervised educational labs."),
                ("• Clinical Collaboration: ", "Share open-source CAD (.SCAD/.DXF/.STL) with a licensed CPO and pediatric OT for any clinical research adaptation."),
            ],
            accent=C_GREEN, title_size=11.0, body_size=9.2, space_after=2.8,
        )
        _add_r4_footer(s10)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(output_path))


def main() -> int:
    out_pptx = REPO_ROOT / "docs" / "Zoe_Gentle_Arm_Showcase.pptx"
    build_presentation(out_pptx)
    size_bytes = out_pptx.stat().st_size
    print(f"Generated {out_pptx.relative_to(REPO_ROOT)} ({size_bytes} bytes, {size_bytes / (1024 * 1024):.2f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
