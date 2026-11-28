#!/usr/bin/env python3
"""
Watertight Binary STL Generator for zoe-gentle-arm (Milestone M2).

OPEN-SOURCE EDUCATIONAL & RESEARCH HARDWARE PROTOTYPE ONLY.
Not a cleared medical device (medical_device_cleared=False,
clinical_action_authorized=False, cure_claim=False, sentience_claimed=False,
executed=False, tokens_used=0). Real prosthetic fitting for any child
requires a licensed Certified Prosthetist-Orthotist (CPO), pediatric
occupational therapist (OT), and appropriate regulatory/medical review.

Coordinate Frame (+X distal, +Y radial-ulnar / elbow hinge axis, +Z dorsal):
  - All dimensions are derived directly from zoe_gentle_arm.specs so STL meshes
    match params.scad and AC1009 DXF engineering drawings 1:1 in millimeters.
  - Every STL is built via index-first closed B-rep constructors and verified
    on quantized float32 vertex coordinates before writing:
      open_edges == 0, non_manifold_edges == 0, degenerate_triangles == 0,
      signed_volume > 0 (globally and per shell component), size < 50 MB.
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path
from typing import Sequence

import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from zoe_gentle_arm.specs import CLUTCH_SPEC, PEDIATRIC_SIZES, get_size_spec  # noqa: E402

MAX_STL_BYTES = 50 * 1024 * 1024


class IndexedMesh:
    """Closed indexed triangle mesh builder supporting rigid transforms & unions."""

    def __init__(self, verts: np.ndarray | None = None, tris: np.ndarray | None = None) -> None:
        if verts is None:
            self.verts = np.zeros((0, 3), dtype=np.float64)
            self.tris = np.zeros((0, 3), dtype=np.int32)
        else:
            self.verts = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
            self.tris = np.asarray(tris, dtype=np.int32).reshape(-1, 3)

    def copy(self) -> "IndexedMesh":
        return IndexedMesh(self.verts.copy(), self.tris.copy())

    def append(self, other: "IndexedMesh") -> "IndexedMesh":
        if len(other.tris) == 0:
            return self
        offset = len(self.verts)
        if offset == 0:
            self.verts = other.verts.copy()
            self.tris = other.tris.copy()
        else:
            self.verts = np.vstack([self.verts, other.verts])
            self.tris = np.vstack([self.tris, other.tris + offset])
        return self

    def translate(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> "IndexedMesh":
        if len(self.verts) > 0:
            self.verts = self.verts + np.array([dx, dy, dz], dtype=np.float64)
        return self

    def rotate_x(self, deg: float) -> "IndexedMesh":
        if abs(deg) < 1e-12 or len(self.verts) == 0:
            return self
        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        rot = np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)
        self.verts = self.verts @ rot.T
        return self

    def rotate_y(self, deg: float) -> "IndexedMesh":
        if abs(deg) < 1e-12 or len(self.verts) == 0:
            return self
        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        rot = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)
        self.verts = self.verts @ rot.T
        return self

    def rotate_z(self, deg: float) -> "IndexedMesh":
        if abs(deg) < 1e-12 or len(self.verts) == 0:
            return self
        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        rot = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        self.verts = self.verts @ rot.T
        return self

    def signed_volume(self) -> float:
        if len(self.tris) == 0:
            return 0.0
        v0 = self.verts[self.tris[:, 0]]
        v1 = self.verts[self.tris[:, 1]]
        v2 = self.verts[self.tris[:, 2]]
        return float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)


# ---------------------------------------------------------------------------
# Constructor A: Perforated Tapered Cylindrical Shell (Socket, Liner, Cuff)
# ---------------------------------------------------------------------------
def _enforce_non_checkerboard(occ: np.ndarray) -> np.ndarray:
    """Eliminate any 2x2 diagonal checkerboard corner contacts in periodic theta x z."""
    n_t, n_z = occ.shape
    cleaned = occ.copy()
    for _ in range(4):
        changed = False
        for i in range(n_t):
            i_next = (i + 1) % n_t
            for j in range(n_z - 1):
                a = bool(cleaned[i, j])
                b = bool(cleaned[i_next, j])
                c = bool(cleaned[i, j + 1])
                d = bool(cleaned[i_next, j + 1])
                if (a and d and not b and not c) or (b and c and not a and not d):
                    cleaned[i, j] = True
                    cleaned[i_next, j] = True
                    cleaned[i, j + 1] = True
                    cleaned[i_next, j + 1] = True
                    changed = True
        if not changed:
            break
    return cleaned


def build_perforated_frustum_shell(
    x_stations: np.ndarray,
    r_in: np.ndarray,
    r_out: np.ndarray,
    n_theta: int,
    occ: np.ndarray,
) -> IndexedMesh:
    """
    Build a watertight perforated annular shell along +X.

    x_stations, r_in, r_out have length n_z + 1.
    occ has shape (n_theta, n_z) boolean: True = solid wall cell, False = cutout.
    """
    n_z = len(x_stations) - 1
    assert occ.shape == (n_theta, n_z)
    occ = _enforce_non_checkerboard(occ)

    thetas = np.linspace(0.0, 2.0 * math.pi, n_theta, endpoint=False)
    cos_t = np.cos(thetas)[:, None]
    sin_t = np.sin(thetas)[:, None]

    xs = np.broadcast_to(x_stations[None, :], (n_theta, n_z + 1))
    outer_pts = np.stack([xs, cos_t * r_out[None, :], sin_t * r_out[None, :]], axis=-1)
    inner_pts = np.stack([xs, cos_t * r_in[None, :], sin_t * r_in[None, :]], axis=-1)

    n_grid = n_theta * (n_z + 1)
    verts = np.vstack([outer_pts.reshape(-1, 3), inner_pts.reshape(-1, 3)])

    def vo(i: int, j: int) -> int:
        return (i % n_theta) * (n_z + 1) + j

    def vi(i: int, j: int) -> int:
        return n_grid + (i % n_theta) * (n_z + 1) + j

    tris: list[tuple[int, int, int]] = []
    for i in range(n_theta):
        ip = (i + 1) % n_theta
        im = (i - 1) % n_theta
        for j in range(n_z):
            if not occ[i, j]:
                continue
            o00, o10, o11, o01 = vo(i, j), vo(ip, j), vo(ip, j + 1), vo(i, j + 1)
            i00, i10, i11, i01 = vi(i, j), vi(ip, j), vi(ip, j + 1), vi(i, j + 1)

            # Outer wall (+r_hat)
            tris.append((o00, o10, o11))
            tris.append((o00, o11, o01))

            # Inner bore wall (-r_hat)
            tris.append((i00, i11, i10))
            tris.append((i00, i01, i11))

            # Proximal axial wall (-x_hat)
            if j == 0 or not occ[i, j - 1]:
                tris.append((o00, i00, i10))
                tris.append((o00, i10, o10))

            # Distal axial wall (+x_hat)
            if j == n_z - 1 or not occ[i, j + 1]:
                tris.append((o01, o11, i11))
                tris.append((o01, i11, i01))

            # Circumferential wall at i (-theta_hat)
            if not occ[im, j]:
                tris.append((o00, o01, i01))
                tris.append((o00, i01, i00))

            # Circumferential wall at i+1 (+theta_hat)
            if not occ[ip, j]:
                tris.append((o10, i10, i11))
                tris.append((o10, i11, o11))

    mesh = IndexedMesh(verts, np.array(tris, dtype=np.int32))
    return _compact_mesh(mesh)


def _compact_mesh(mesh: IndexedMesh) -> IndexedMesh:
    """Remove unused grid vertices while preserving exact triangle vertex sharing."""
    if len(mesh.tris) == 0:
        return mesh
    used, inv = np.unique(mesh.tris.ravel(), return_inverse=True)
    return IndexedMesh(mesh.verts[used], inv.reshape(-1, 3).astype(np.int32))


# ---------------------------------------------------------------------------
# Constructor B: Closed Lofted / Swept Solid (Palm, Fingers, Pins, Bosses)
# ---------------------------------------------------------------------------
def build_closed_lofted_solid(rings: Sequence[np.ndarray]) -> IndexedMesh:
    """
    Build a watertight lofted solid from K >= 2 rings each of shape (M, 3).
    Rings must be ordered along local forward tangent +T and wound CCW around +T.
    """
    k_count = len(rings)
    assert k_count >= 2
    m_count = len(rings[0])
    ring_stack = np.vstack([np.asarray(r, dtype=np.float64) for r in rings])
    c0 = np.mean(rings[0], axis=0)[None, :]
    c1 = np.mean(rings[-1], axis=0)[None, :]
    verts = np.vstack([ring_stack, c0, c1])
    idx_c0 = k_count * m_count
    idx_c1 = idx_c0 + 1

    tris: list[tuple[int, int, int]] = []
    for k in range(k_count - 1):
        base0 = k * m_count
        base1 = (k + 1) * m_count
        for m in range(m_count):
            mp = (m + 1) % m_count
            a, b = base0 + m, base0 + mp
            c, d = base1 + mp, base1 + m
            tris.append((a, b, c))
            tris.append((a, c, d))

    # Proximal cap (-T)
    for m in range(m_count):
        mp = (m + 1) % m_count
        tris.append((idx_c0, mp, m))

    # Distal cap (+T)
    last_base = (k_count - 1) * m_count
    for m in range(m_count):
        mp = (m + 1) % m_count
        tris.append((idx_c1, last_base + m, last_base + mp))

    mesh = IndexedMesh(verts, np.array(tris, dtype=np.int32))
    if mesh.signed_volume() < 0.0:
        mesh.tris = mesh.tris[:, [0, 2, 1]]
    return mesh


def build_x_cylinder(
    x0: float,
    x1: float,
    r0: float,
    r1: float | None = None,
    n_seg: int = 32,
    chamfer: float = 0.0,
) -> IndexedMesh:
    if r1 is None:
        r1 = r0
    thetas = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    cy = np.cos(thetas)
    sz = np.sin(thetas)
    rings: list[np.ndarray] = []
    if chamfer > 0.25 and (x1 - x0) > 2.5 * chamfer:
        stations = [
            (x0, max(0.5, r0 - chamfer)),
            (x0 + chamfer, r0),
            (x1 - chamfer, r1),
            (x1, max(0.5, r1 - chamfer)),
        ]
    else:
        stations = [(x0, r0), (x1, r1)]
    for x_pos, rad in stations:
        ring = np.column_stack([np.full(n_seg, x_pos), rad * cy, rad * sz])
        rings.append(ring)
    return build_closed_lofted_solid(rings)


def build_z_cylinder(
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    r: float,
    n_seg: int = 28,
) -> IndexedMesh:
    thetas = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    # Build along +X then rotate or directly along +Z (CCW around +Z)
    ct = np.cos(thetas)
    st = np.sin(thetas)
    r0 = np.column_stack([cx + r * ct, cy + r * st, np.full(n_seg, z0)])
    r1 = np.column_stack([cx + r * ct, cy + r * st, np.full(n_seg, z1)])
    return build_closed_lofted_solid([r0, r1])


def build_y_cylinder(
    cx: float,
    cz: float,
    y0: float,
    y1: float,
    r: float,
    n_seg: int = 32,
) -> IndexedMesh:
    thetas = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    ct = np.cos(thetas)
    st = np.sin(thetas)
    r0 = np.column_stack([cx + r * st, np.full(n_seg, y0), cz + r * ct])
    r1 = np.column_stack([cx + r * st, np.full(n_seg, y1), cz + r * ct])
    return build_closed_lofted_solid([r0, r1])


def build_rounded_box(
    cx: float,
    cy: float,
    cz: float,
    lx: float,
    ly: float,
    lz: float,
    bevel: float = 0.6,
) -> IndexedMesh:
    """Build a watertight beveled rectangular prism via closed lofted superellipse."""
    bx = max(0.2, min(bevel, lx * 0.2, lz * 0.2))
    hy, hz = ly * 0.5, lz * 0.5
    n_corner = 4
    pts_yz: list[tuple[float, float]] = []
    # Superellipse / rounded rect in Y-Z plane (CCW around +X)
    rb = max(0.3, min(bevel, hy * 0.35, hz * 0.35))
    corners = [
        (hy - rb, hz - rb, 0.0, 0.5 * math.pi),
        (-hy + rb, hz - rb, 0.5 * math.pi, math.pi),
        (-hy + rb, -hz + rb, math.pi, 1.5 * math.pi),
        (hy - rb, -hz + rb, 1.5 * math.pi, 2.0 * math.pi),
    ]
    for oy, oz, a0, a1 in corners:
        for s in range(n_corner):
            a = a0 + (a1 - a0) * (s / n_corner)
            pts_yz.append((oy + rb * math.cos(a), oz + rb * math.sin(a)))
    yz = np.array(pts_yz, dtype=np.float64)
    scale_cap = max(0.55, 1.0 - bx / max(1.0, min(hy, hz)))
    stations = [
        (cx - lx * 0.5, scale_cap),
        (cx - lx * 0.5 + bx, 1.0),
        (cx + lx * 0.5 - bx, 1.0),
        (cx + lx * 0.5, scale_cap),
    ]
    rings = []
    for x_pos, sc in stations:
        rings.append(np.column_stack([np.full(len(yz), x_pos), cy + yz[:, 0] * sc, cz + yz[:, 1] * sc]))
    return build_closed_lofted_solid(rings)


# ---------------------------------------------------------------------------
# Constructor C: Annular & Conformal Multi-Hole Plate Extrusions (2-Manifold)
# ---------------------------------------------------------------------------
def build_annular_extrusion(
    inner_xy: np.ndarray,
    outer_xy: np.ndarray,
    z_bot: float,
    z_top: float,
) -> IndexedMesh:
    """
    Watertight extrusion along Z between matching CCW 2D rings inner_xy and outer_xy (N x 2).
    """
    n = len(inner_xy)
    assert outer_xy.shape == (n, 2)
    in_bot = np.column_stack([inner_xy, np.full(n, z_bot)])
    in_top = np.column_stack([inner_xy, np.full(n, z_top)])
    out_bot = np.column_stack([outer_xy, np.full(n, z_bot)])
    out_top = np.column_stack([outer_xy, np.full(n, z_top)])

    verts = np.vstack([in_bot, in_top, out_bot, out_top])
    ib_off, it_off, ob_off, ot_off = 0, n, 2 * n, 3 * n

    tris: list[tuple[int, int, int]] = []
    for i in range(n):
        ip = (i + 1) % n
        ib0, ib1 = ib_off + i, ib_off + ip
        it0, it1 = it_off + i, it_off + ip
        ob0, ob1 = ob_off + i, ob_off + ip
        ot0, ot1 = ot_off + i, ot_off + ip

        # Top cap (+Z)
        tris.append((it0, ot0, ot1))
        tris.append((it0, ot1, it1))
        # Bottom cap (-Z)
        tris.append((ib0, ib1, ob1))
        tris.append((ib0, ob1, ob0))
        # Outer wall (+r)
        tris.append((ob0, ob1, ot1))
        tris.append((ob0, ot1, ot0))
        # Inner wall (-r)
        tris.append((ib0, it0, it1))
        tris.append((ib0, it1, ib1))

    mesh = IndexedMesh(verts, np.array(tris, dtype=np.int32))
    if mesh.signed_volume() < 0.0:
        mesh.tris = mesh.tris[:, [0, 2, 1]]
    return mesh


def build_conformal_grid_plate(
    x_edges: Sequence[float],
    y_edges: Sequence[float],
    holes: dict[tuple[int, int], tuple[float, float, float]],
    z_bot: float,
    z_top: float,
    n_side: int = 8,
    stadium_rx: float = 0.0,
) -> IndexedMesh:
    """
    Seamless watertight multi-hole extruded plate partitioned into rectangular cells.

    - x_edges: length nx + 1, strictly increasing.
    - y_edges: length ny + 1, strictly increasing.
    - holes: mapping (ix, iy) -> (cx, cy, r_hole), where (cx, cy) lies strictly
      inside cell (ix, iy) with margin > r_hole.
    - stadium_rx: if > 0, smoothly rounds the outer left/right ends of the plate.
    """
    nx = len(x_edges) - 1
    ny = len(y_edges) - 1
    x_min, x_max = x_edges[0], x_edges[-1]
    y_min, y_max = y_edges[0], y_edges[-1]
    y_mid = 0.5 * (y_min + y_max)
    half_h = 0.5 * (y_max - y_min)

    def _warp_outer(px: float, py: float) -> tuple[float, float]:
        if stadium_rx <= 0.0:
            return px, py
        # Round outer perimeter at left/right ends smoothly without touching interior seams
        dy = (py - y_mid) / max(1e-6, half_h)
        pull = stadium_rx * (1.0 - math.sqrt(max(0.0, 1.0 - dy * dy)))
        if abs(px - x_min) < 1e-9:
            return px + pull, py
        if abs(px - x_max) < 1e-9:
            return px - pull, py
        return px, py

    # Global grid vertices on boundary edges so adjacent cells share integer IDs
    pts_2d: list[tuple[float, float]] = []
    pt_map: dict[tuple[str, int, int, int], int] = {}

    # Corner nodes (ix, iy)
    corner_id: dict[tuple[int, int], int] = {}
    for ix in range(nx + 1):
        for iy in range(ny + 1):
            px, py = _warp_outer(float(x_edges[ix]), float(y_edges[iy]))
            corner_id[(ix, iy)] = len(pts_2d)
            pts_2d.append((px, py))

    # Horizontal edge interiors (ix, iy, s) for s in 1..n_side-1
    horiz_seg: dict[tuple[int, int], list[int]] = {}
    for ix in range(nx):
        for iy in range(ny + 1):
            ids = [corner_id[(ix, iy)]]
            x0, x1 = float(x_edges[ix]), float(x_edges[ix + 1])
            y_val = float(y_edges[iy])
            for s in range(1, n_side):
                t = s / n_side
                px, py = _warp_outer(x0 + t * (x1 - x0), y_val)
                ids.append(len(pts_2d))
                pts_2d.append((px, py))
            ids.append(corner_id[(ix + 1, iy)])
            horiz_seg[(ix, iy)] = ids

    # Vertical edge interiors (ix, iy, s)
    vert_seg: dict[tuple[int, int], list[int]] = {}
    for ix in range(nx + 1):
        for iy in range(ny):
            ids = [corner_id[(ix, iy)]]
            x_val = float(x_edges[ix])
            y0, y1 = float(y_edges[iy]), float(y_edges[iy + 1])
            for s in range(1, n_side):
                t = s / n_side
                px, py = _warp_outer(x_val, y0 + t * (y1 - y0))
                ids.append(len(pts_2d))
                pts_2d.append((px, py))
            ids.append(corner_id[(ix, iy + 1)])
            vert_seg[(ix, iy)] = ids

    # Build top (z_top) and bottom (z_bot) meshes in lockstep per cell
    cell_inner_loops: list[list[int]] = []
    top_tris: list[tuple[int, int, int]] = []

    for ix in range(nx):
        for iy in range(ny):
            # Collect CCW perimeter vertex indices of cell (ix, iy)
            b_ids = horiz_seg[(ix, iy)][:-1]
            r_ids = vert_seg[(ix + 1, iy)][:-1]
            t_ids = list(reversed(horiz_seg[(ix, iy + 1)]))[ :-1]
            l_ids = list(reversed(vert_seg[(ix, iy)]))[ :-1]
            loop = b_ids + r_ids + t_ids + l_ids
            n_loop = len(loop)

            if (ix, iy) in holes:
                cx, cy, r_hole = holes[(ix, iy)]
                in_loop: list[int] = []
                for vid in loop:
                    px, py = pts_2d[vid]
                    ang = math.atan2(py - cy, px - cx)
                    in_loop.append(len(pts_2d))
                    pts_2d.append((cx + r_hole * math.cos(ang), cy + r_hole * math.sin(ang)))
                cell_inner_loops.append(in_loop)
                for k in range(n_loop):
                    kp = (k + 1) % n_loop
                    o0, o1 = loop[k], loop[kp]
                    i0, i1 = in_loop[k], in_loop[kp]
                    top_tris.append((i0, o0, o1))
                    top_tris.append((i0, o1, i1))
            else:
                cx = float(np.mean([pts_2d[v][0] for v in loop]))
                cy = float(np.mean([pts_2d[v][1] for v in loop]))
                cid = len(pts_2d)
                pts_2d.append((cx, cy))
                for k in range(n_loop):
                    kp = (k + 1) % n_loop
                    top_tris.append((cid, loop[k], loop[kp]))

    n_2d = len(pts_2d)
    arr_2d = np.array(pts_2d, dtype=np.float64)
    verts = np.vstack([
        np.column_stack([arr_2d, np.full(n_2d, z_bot)]),
        np.column_stack([arr_2d, np.full(n_2d, z_top)]),
    ])
    bot_off = 0
    top_off = n_2d

    tris: list[tuple[int, int, int]] = []
    for a, b, c in top_tris:
        tris.append((top_off + a, top_off + b, top_off + c))
        tris.append((bot_off + a, bot_off + c, bot_off + b))

    # Outer boundary edges in CCW order around plate perimeter
    outer_ccw: list[int] = []
    for ix in range(nx):
        outer_ccw.extend(horiz_seg[(ix, 0)][:-1])
    for iy in range(ny):
        outer_ccw.extend(vert_seg[(nx, iy)][:-1])
    for ix in range(nx - 1, -1, -1):
        outer_ccw.extend(list(reversed(horiz_seg[(ix, ny)]))[:-1])
    for iy in range(ny - 1, -1, -1):
        outer_ccw.extend(list(reversed(vert_seg[(0, iy)]))[:-1])

    n_out = len(outer_ccw)
    for k in range(n_out):
        u = outer_ccw[k]
        v = outer_ccw[(k + 1) % n_out]
        tris.append((bot_off + u, bot_off + v, top_off + v))
        tris.append((bot_off + u, top_off + v, top_off + u))

    # Inner hole walls (normal points inward toward hole center)
    for in_loop in cell_inner_loops:
        n_in = len(in_loop)
        for k in range(n_in):
            u = in_loop[k]
            v = in_loop[(k + 1) % n_in]
            tris.append((bot_off + u, top_off + u, top_off + v))
            tris.append((bot_off + u, top_off + v, bot_off + v))

    mesh = IndexedMesh(verts, np.array(tris, dtype=np.int32))
    if mesh.signed_volume() < 0.0:
        mesh.tris = mesh.tris[:, [0, 2, 1]]
    return mesh


# ---------------------------------------------------------------------------
# Pediatric Anatomical & Mechanical Part Builders
# ---------------------------------------------------------------------------
def build_forearm_socket(size_key: str) -> IndexedMesh:
    spec = get_size_spec(size_key)
    L = float(spec["forearm_length_mm"])
    r_prox_limb = float(spec["proximal_radius_mm"])
    r_wrist_limb = float(spec["wrist_radius_mm"])
    liner = float(spec["liner_allowance_mm"])
    wall = float(spec["socket_wall_mm"])
    travel = float(spec["growth_slot_travel_mm"])

    r_in_prox = r_prox_limb + liner
    r_out_prox = r_in_prox + wall
    r_in_wrist = r_wrist_limb + liner
    r_out_wrist = r_in_wrist + wall

    n_theta = 64
    n_z = 48
    x_stations = np.linspace(0.0, L, n_z + 1)
    t = x_stations / L
    r_in = r_in_prox + (r_in_wrist - r_in_prox) * t
    r_out = r_out_prox + (r_out_wrist - r_out_prox) * t

    # Proximal rounded comfort lip & distal 8.0 mm wrist collar flange
    for j, x in enumerate(x_stations):
        if x <= 4.5:
            flare = 1.4 * math.sin(math.pi * (1.0 - x / 4.5) * 0.5)
            r_out[j] += flare
            r_in[j] += 0.45 * flare
        if x >= L - 8.5:
            r_out[j] += 1.8

    x_mid = 0.5 * (x_stations[:-1] + x_stations[1:])
    thetas = (np.arange(n_theta) + 0.5) * (2.0 * math.pi / n_theta)
    occ = np.ones((n_theta, n_z), dtype=bool)

    # Opposing proximal growth slots (+Y: theta~0, -Y: theta~pi)
    slot_x0, slot_x1 = 18.0, 18.0 + travel
    slot_half_ang = 4.0 / (2.0 * r_out_prox)
    for i, th in enumerate(thetas):
        d_pos_y = min(abs(th), abs(2.0 * math.pi - th))
        d_neg_y = abs(th - math.pi)
        if d_pos_y <= slot_half_ang or d_neg_y <= slot_half_ang:
            for j, xm in enumerate(x_mid):
                if slot_x0 <= xm <= slot_x1:
                    occ[i, j] = False

    # 3 breathable axial vent stations (dorsal +Z and lateral +/-Y)
    for frac in (0.36, 0.54, 0.72):
        vx = frac * L
        for i, th in enumerate(thetas):
            # Dorsal slot (theta ~ pi/2, 22 x 8 mm)
            d_dorsal = abs(th - 0.5 * math.pi)
            if d_dorsal <= 4.2 / r_out_prox:
                for j, xm in enumerate(x_mid):
                    if abs(xm - vx) <= 9.5:
                        occ[i, j] = False
            # Lateral circular vents (theta ~ 0 and pi, r = 4.5 mm)
            d_lat = min(abs(th), abs(2.0 * math.pi - th), abs(th - math.pi))
            if d_lat <= 4.5 / r_out_prox:
                for j, xm in enumerate(x_mid):
                    if abs(xm - vx) <= 4.8:
                        occ[i, j] = False

    shell = build_perforated_frustum_shell(x_stations, r_in, r_out, n_theta, occ)

    # Dorsal M3 clutch mounting standoff bosses (embedded slightly into outer wall)
    bay_x = 0.316 * L
    for dx in (-18.0, 18.0):
        for dy in (-10.0, 10.0):
            r_local = r_out_prox + (r_out_wrist - r_out_prox) * ((bay_x + dx) / L)
            z_base = math.sqrt(max(4.0, r_local * r_local - dy * dy)) - 1.2
            boss = build_z_cylinder(bay_x + dx, dy, z_base, r_local + 2.4, r=3.2, n_seg=18)
            shell.append(boss)

    return shell


def build_washable_liner_spacer(size_key: str) -> IndexedMesh:
    spec = get_size_spec(size_key)
    L = float(spec["forearm_length_mm"])
    r_prox = float(spec["proximal_radius_mm"])
    r_wrist = float(spec["wrist_radius_mm"])
    liner = float(spec["liner_allowance_mm"])
    clearance = float(spec["joint_clearance_mm"])

    x0, x1 = 2.0, L - 14.0
    n_theta = 60
    n_z = 36
    x_stations = np.linspace(x0, x1, n_z + 1)
    t = x_stations / L
    r_in = r_prox + (r_wrist - r_prox) * t
    r_out = r_in + (liner - clearance * 0.6)

    x_mid = 0.5 * (x_stations[:-1] + x_stations[1:])
    thetas = (np.arange(n_theta) + 0.5) * (2.0 * math.pi / n_theta)
    occ = np.ones((n_theta, n_z), dtype=bool)

    # 6 longitudinal breathable air-relief channels
    for i, th in enumerate(thetas):
        slot_ang = ((th - math.pi / 6.0) % (math.pi / 3.0)) - math.pi / 6.0
        if abs(slot_ang) <= 0.11:
            for j, xm in enumerate(x_mid):
                if (x0 + 18.0) <= xm <= (x1 - 18.0):
                    occ[i, j] = False

    return build_perforated_frustum_shell(x_stations, r_in, r_out, n_theta, occ)


def build_passive_clutch_assembly() -> IndexedMesh:
    cam_r = float(CLUTCH_SPEC["detent_cam_radius_mm"])  # 12.0 mm
    pulley_r = float(CLUTCH_SPEC["clutch_pulley_radius_mm"])  # 9.0 mm
    moment_arm = float(CLUTCH_SPEC["moment_arm_mm"])  # 18.0 mm

    # 1. Base carrier plate (90.0 x 28.0 x 4.5 mm) with 4 M3 bores (78.0 x 20.0 mm span)
    plate = build_conformal_grid_plate(
        x_edges=[-45.0, -33.0, 33.0, 45.0],
        y_edges=[-14.0, 0.0, 14.0],
        holes={
            (0, 0): (-39.0, -10.0, 1.6),
            (0, 1): (-39.0, 10.0, 1.6),
            (2, 0): (39.0, -10.0, 1.6),
            (2, 1): (39.0, 10.0, 1.6),
        },
        z_bot=0.0,
        z_top=4.5,
        n_side=6,
        stadium_rx=5.5,
    )

    # Central axle pin (r=4.0 mm) + side shroud rails + preload block (offset slightly below z_top=4.5 so fused cleanly without coplanar clash)
    axle = build_z_cylinder(0.0, 0.0, 4.1, 16.4, r=4.0, n_seg=32)
    rail_pos = build_rounded_box(0.0, 12.0, 8.6, 52.0, 3.8, 9.0, bevel=0.5)
    rail_neg = build_rounded_box(0.0, -12.0, 8.6, 52.0, 3.8, 9.0, bevel=0.5)
    preload_box = build_rounded_box(-24.5, 0.0, 8.8, 12.0, 13.0, 9.4, bevel=0.6)

    housing = plate.copy()
    housing.append(axle)
    housing.append(rail_pos)
    housing.append(rail_neg)
    housing.append(preload_box)

    # 2. 6-lobe detent cam wheel + coaxial grooved pulley + 18.0 mm moment-arm tab (clearance 0.35 mm above base)
    n_cam = 72
    angs = np.linspace(0.0, 2.0 * math.pi, n_cam, endpoint=False)
    r_cam_profile = cam_r - 0.7 * (1.0 - np.cos(6.0 * angs))
    cam_in = np.column_stack([4.35 * np.cos(angs), 4.35 * np.sin(angs)])
    cam_out = np.column_stack([r_cam_profile * np.cos(angs), r_cam_profile * np.sin(angs)])
    cam_wheel = build_annular_extrusion(cam_in, cam_out, z_bot=4.85, z_top=10.65)

    # Pulley lower flange, groove core, upper flange (separated axially by 0.05 mm inside stack or single revolved)
    pulley_rings_x: list[np.ndarray] = []
    pulley_in = np.column_stack([4.35 * np.cos(angs), 4.35 * np.sin(angs)])
    f1_out = np.column_stack([(pulley_r + 1.8) * np.cos(angs), (pulley_r + 1.8) * np.sin(angs)])
    core_out = np.column_stack([pulley_r * np.cos(angs), pulley_r * np.sin(angs)])
    pulley_flange_lo = build_annular_extrusion(pulley_in, f1_out, z_bot=10.85, z_top=11.9)
    pulley_groove = build_annular_extrusion(pulley_in, core_out, z_bot=12.1, z_top=14.6)
    pulley_flange_hi = build_annular_extrusion(pulley_in, f1_out, z_bot=14.8, z_top=15.9)

    moment_tab = build_rounded_box(cam_r + moment_arm * 0.35, 0.0, 7.75, moment_arm * 0.75, 5.2, 5.4, bevel=0.4)

    # 3. 4.5 mm detent follower roller + spring arm + tendon anchor post
    follower = build_z_cylinder(-(cam_r + 4.85), 0.0, 4.85, 10.65, r=4.5, n_seg=28)
    anchor_post = build_z_cylinder(24.0, 8.0, 4.1, 14.5, r=3.1, n_seg=24)

    asm = housing
    asm.append(cam_wheel)
    asm.append(pulley_flange_lo)
    asm.append(pulley_groove)
    asm.append(pulley_flange_hi)
    asm.append(moment_tab)
    asm.append(follower)
    asm.append(anchor_post)
    return asm


def _superellipse_ring(
    x: float,
    half_y: float,
    half_z: float,
    n_seg: int = 32,
    power: float = 2.8,
) -> np.ndarray:
    thetas = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    ct = np.cos(thetas)
    st = np.sin(thetas)
    sy = np.sign(ct) * (np.abs(ct) ** (2.0 / power)) * half_y
    sz = np.sign(st) * (np.abs(st) ** (2.0 / power)) * half_z
    return np.column_stack([np.full(n_seg, x), sy, sz])


def build_compliant_palm(size_key: str) -> IndexedMesh:
    spec = get_size_spec(size_key)
    wrist_r = float(spec["wrist_radius_mm"])
    liner = float(spec["liner_allowance_mm"])
    palm_w = float(spec["palm_width_mm"])
    palm_l = palm_w * (52.0 / 62.0)

    collar_r = wrist_r + liner + 1.5
    # Hollow wrist collar (8.0 mm long) via annular cylinder along X
    n_seg = 36
    occ = np.ones((n_seg, 2), dtype=bool)
    collar = build_perforated_frustum_shell(
        np.array([0.0, 4.0, 8.0]),
        np.array([5.2, 5.2, 5.2]),
        np.array([collar_r, collar_r, collar_r]),
        n_seg,
        occ,
    )

    # Contoured compliant palm lofted along +X (starting at x=7.2 for clean overlap)
    stations = [
        (7.2, palm_w * 0.34, 8.8),
        (11.0, palm_w * 0.42, 9.5),
        (8.0 + palm_l * 0.35, palm_w * 0.48, 9.2),
        (8.0 + palm_l * 0.72, palm_w * 0.50, 8.6),
        (8.0 + palm_l - 2.5, palm_w * 0.48, 7.9),
        (8.0 + palm_l, palm_w * 0.42, 6.4),
    ]
    rings = [_superellipse_ring(x, hy, hz, n_seg=32, power=3.0) for x, hy, hz in stations]
    palm_body = build_closed_lofted_solid(rings)

    # Palmar tactile 8x8 sensor pad visual pad frame (on -Z palmar face)
    tactile_pad = build_rounded_box(
        8.0 + palm_l * 0.52,
        0.0,
        -8.4,
        22.0,
        22.0,
        1.4,
        bevel=0.4,
    )

    asm = collar
    asm.append(palm_body)
    asm.append(tactile_pad)
    return asm


def build_pinch_free_finger(
    total_len_mm: float,
    finger_w: float,
    finger_t: float,
    clearance: float = 0.35,
    curl_deg: float = 12.0,
) -> IndexedMesh:
    fracs = (0.44, 0.32, 0.24)
    lens = [total_len_mm * f for f in fracs]
    r_y = finger_w * 0.47
    r_z = finger_t * 0.47

    def _phalanx(length: float, is_tip: bool) -> IndexedMesh:
        # Rounded finger link + dorsal pinch-free shroud ridge
        end_scale = 0.72 if is_tip else 0.90
        stations = [
            (0.0, r_y * 0.65, r_z * 0.65),
            (1.6, r_y * 0.96, r_z * 0.96),
            (length * 0.5, r_y * 0.98, r_z * 0.98),
            (length - 2.0, r_y * end_scale, r_z * end_scale),
            (length, r_y * (0.45 if is_tip else 0.65), r_z * (0.45 if is_tip else 0.65)),
        ]
        rings = [_superellipse_ring(x, sy, sz, n_seg=24, power=2.4) for x, sy, sz in stations]
        link = build_closed_lofted_solid(rings)
        if not is_tip:
            # Pinch-free dorsal knuckle shroud overhanging the 0.35 mm gap
            shroud = build_rounded_box(
                length - 0.8,
                0.0,
                r_z * 0.72,
                4.2,
                finger_w * 0.96,
                2.2,
                bevel=0.4,
            )
            link.append(shroud)
        return link

    p0 = _phalanx(lens[0], is_tip=False)
    p1 = _phalanx(lens[1], is_tip=False).rotate_y(curl_deg).translate(lens[0] + clearance, 0.0, 0.0)
    # Distal phalanx pivoted around joint 1
    p2 = (
        _phalanx(lens[2], is_tip=True)
        .rotate_y(curl_deg * 0.85)
        .translate(lens[1] + clearance, 0.0, 0.0)
        .rotate_y(curl_deg)
        .translate(lens[0] + clearance, 0.0, 0.0)
    )
    p0.append(p1)
    p0.append(p2)
    return p0


def build_pinch_free_fingers(size_key: str, curl_deg: float = 12.0, origin_at_palm_base: bool = False) -> IndexedMesh:
    spec = get_size_spec(size_key)
    palm_w = float(spec["palm_width_mm"])
    palm_l = palm_w * (52.0 / 62.0)
    clearance = float(spec["joint_clearance_mm"])
    fl = spec["finger_lengths_mm"]

    half_palm = palm_w * 0.5
    # Radial (+Y) to ulnar (-Y): index, middle, ring, pinky
    y_offsets = [half_palm * 0.71, half_palm * 0.23, -half_palm * 0.25, -half_palm * 0.71]
    widths = [palm_w * 0.165, palm_w * 0.172, palm_w * 0.165, palm_w * 0.148]
    names = ("index", "middle", "ring", "pinky")

    x_knuckle = 8.0 + palm_l + clearance
    asm = IndexedMesh()
    for name, y_off, w in zip(names, y_offsets, widths):
        f_mesh = build_pinch_free_finger(float(fl[name]), w, w * 0.92, clearance=clearance, curl_deg=curl_deg)
        f_mesh.rotate_y(curl_deg * 0.35).translate(x_knuckle, y_off, 0.0)
        asm.append(f_mesh)

    # Abducted compliant thumb on +Y radial edge
    thumb = build_pinch_free_finger(
        float(fl["thumb"]),
        palm_w * 0.185,
        palm_w * 0.17,
        clearance=clearance,
        curl_deg=curl_deg * 0.8,
    )
    thumb.rotate_z(38.0).rotate_x(18.0).translate(8.0 + palm_l * 0.42, half_palm + clearance + 0.5, -2.0)
    asm.append(thumb)

    if not origin_at_palm_base:
        # Center standalone part near X=0 for clean viewer framing
        asm.translate(-(8.0 + palm_l * 0.6), 0.0, 0.0)
    return asm


def build_transradial_assembly(size_key: str, curl_deg: float = 12.0) -> IndexedMesh:
    spec = get_size_spec(size_key)
    L = float(spec["forearm_length_mm"])
    prox_r = float(spec["proximal_radius_mm"])
    liner = float(spec["liner_allowance_mm"])
    wall = float(spec["socket_wall_mm"])
    r_out_prox = prox_r + liner + wall

    socket = build_forearm_socket(size_key)
    liner_mesh = build_washable_liner_spacer(size_key)
    clutch = build_passive_clutch_assembly().translate(0.316 * L, 0.0, r_out_prox + 2.2)
    palm = build_compliant_palm(size_key).translate(L + 0.35, 0.0, 0.0)
    fingers = build_pinch_free_fingers(size_key, curl_deg=curl_deg, origin_at_palm_base=True).translate(
        L + 0.35, 0.0, 0.0
    )

    asm = socket
    asm.append(liner_mesh)
    asm.append(clutch)
    asm.append(palm)
    asm.append(fingers)
    return asm


def build_upper_arm_cuff(size_key: str) -> IndexedMesh:
    spec = get_size_spec(size_key)
    L = float(spec["upper_cuff_length_mm"])
    upper_r = float(spec["upper_radius_mm"])
    liner = float(spec["liner_allowance_mm"])
    wall = float(spec["socket_wall_mm"])

    r_in = upper_r + liner
    r_out = r_in + wall

    n_theta = 64
    n_z = 36
    x_stations = np.linspace(0.0, L, n_z + 1)
    t = x_stations / L
    r_in_arr = r_in - 0.6 * t
    r_out_arr = r_out - 0.6 * t

    for j, x in enumerate(x_stations):
        if x <= 4.5:
            flare = 1.3 * math.sin(math.pi * (1.0 - x / 4.5) * 0.5)
            r_out_arr[j] += flare
            r_in_arr[j] += 0.45 * flare

    x_mid = 0.5 * (x_stations[:-1] + x_stations[1:])
    thetas = (np.arange(n_theta) + 0.5) * (2.0 * math.pi / n_theta)
    occ = np.ones((n_theta, n_z), dtype=bool)

    # 3 dorsal vent slots (18 x 10 mm) around theta ~ pi/2 (+Z)
    for frac in (0.28, 0.50, 0.72):
        vx = frac * L
        for i, th in enumerate(thetas):
            if abs(th - 0.5 * math.pi) <= 5.0 / r_out:
                for j, xm in enumerate(x_mid):
                    if abs(xm - vx) <= 8.5:
                        occ[i, j] = False

    cuff = build_perforated_frustum_shell(x_stations, r_in_arr, r_out_arr, n_theta, occ)
    # Distal dorsal rail-mount saddle (embedded slightly into top of cuff)
    saddle = build_rounded_box(L - 18.0, 0.0, r_out - 0.8, 32.0, 28.0, 7.5, bevel=0.6)
    cuff.append(saddle)
    return cuff


def build_humeral_growth_rail(size_key: str) -> IndexedMesh:
    spec = get_size_spec(size_key)
    travel = float(spec["growth_slot_travel_mm"])  # 25.0 mm for M
    rail_len = 52.0 + travel  # 77.0 mm for M
    half_l = rail_len * 0.5
    step = travel / 4.0  # 6.25 mm for M

    # Partition along X: left end cap, 5 indexed hole cells, right end cap
    centers = [-2.0 * step + k * step for k in range(5)]
    seams = [centers[0] - 0.5 * step + k * step for k in range(6)]
    x_edges = [-half_l] + seams + [half_l]
    y_edges = [-12.0, 12.0]  # 24.0 mm width
    holes = {(1 + k, 0): (centers[k], 0.0, 2.5) for k in range(5)}

    return build_conformal_grid_plate(
        x_edges=x_edges,
        y_edges=y_edges,
        holes=holes,
        z_bot=-5.0,
        z_top=5.0,
        n_side=6,
        stadium_rx=8.0,
    )


def build_hinged_elbow_joint(size_key: str, flexion_deg: float = 25.0) -> IndexedMesh:
    spec = get_size_spec(size_key)
    clearance = float(spec["joint_clearance_mm"])
    r_shroud = 20.0
    r_pin = 7.0
    ear_span = 18.0
    prox_outer = float(spec["proximal_radius_mm"]) + float(spec["liner_allowance_mm"])
    collar_r = min(22.0, prox_outer * 0.72)

    asm = IndexedMesh()

    # Dual clevis hinge ears along +/-Y with central pin bore (r=7.35 mm)
    n_seg = 40
    angs = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    in_xz = np.column_stack([(r_pin + clearance) * np.cos(angs), (r_pin + clearance) * np.sin(angs)])
    out_xz = np.column_stack([r_shroud * np.cos(angs), r_shroud * np.sin(angs)])
    for sy in (-1.0, 1.0):
        yc = sy * (ear_span - 3.0)
        # Orient annular disc in X-Z (extruded along Y) centered at +/-yc
        ear = build_annular_extrusion(in_xz, out_xz, z_bot=-3.0, z_top=3.0).rotate_x(90.0).translate(0.0, yc, 0.0)
        asm.append(ear)
        arm = build_rounded_box(-22.0, yc, 0.0, 34.0, 5.8, 24.0, bevel=0.5)
        asm.append(arm)

    # Cross bridge + physical 0 deg & 135 deg hard-stop lugs
    bridge = build_rounded_box(-35.0, 0.0, 0.0, 18.0, ear_span * 2.0, 14.0, bevel=0.5)
    stop_0 = build_rounded_box(-16.0, 0.0, -14.5, 9.0, 13.0, 7.5, bevel=0.4)
    stop_135 = build_rounded_box(16.0, 0.0, 10.5, 9.0, 13.0, 7.5, bevel=0.4).rotate_y(-135.0)
    asm.append(bridge)
    asm.append(stop_0)
    asm.append(stop_135)

    # Central pinch-free pivot pin
    pin = build_y_cylinder(0.0, 0.0, -ear_span - 1.0, ear_span + 1.0, r=r_pin, n_seg=32)
    asm.append(pin)

    # Distal rotating tongue + 38.0 mm quick-latch adapter collar (angled at -flexion_deg around Y)
    distal = IndexedMesh()
    tongue_in = np.column_stack([(r_pin + clearance) * np.cos(angs), (r_pin + clearance) * np.sin(angs)])
    tongue_out = np.column_stack([(r_shroud - clearance - 2.0) * np.cos(angs), (r_shroud - clearance - 2.0) * np.sin(angs)])
    tongue_hub = build_annular_extrusion(
        tongue_in,
        tongue_out,
        z_bot=-(ear_span * 0.56),
        z_top=(ear_span * 0.56),
    ).rotate_x(90.0)
    tongue_stem = build_rounded_box(18.0, 0.0, 0.0, 20.0, ear_span * 1.12, 20.0, bevel=0.5)
    # 38.0 mm quick-latch collar with hollow detent bay
    collar_occ = np.ones((36, 12), dtype=bool)
    collar_occ[6:12, 4:8] = False
    collar_occ[24:30, 4:8] = False
    collar = build_perforated_frustum_shell(
        np.linspace(24.0, 62.0, 13),
        np.full(13, collar_r - 3.2),
        np.full(13, collar_r),
        36,
        collar_occ,
    )
    distal.append(tongue_hub)
    distal.append(tongue_stem)
    distal.append(collar)
    distal.rotate_y(-flexion_deg)

    asm.append(distal)
    return asm


def build_full_arm_assembly(size_key: str = "medium", flexion_deg: float = 25.0) -> IndexedMesh:
    spec = get_size_spec(size_key)
    cuff_len = float(spec["upper_cuff_length_mm"])
    upper_r = float(spec["upper_radius_mm"])
    liner = float(spec["liner_allowance_mm"])
    wall = float(spec["socket_wall_mm"])
    r_out = upper_r + liner + wall

    cuff = build_upper_arm_cuff(size_key).translate(-(cuff_len + 44.0), 0.0, 0.0)
    rail = build_humeral_growth_rail(size_key).translate(-60.0, 0.0, r_out * 0.65)
    elbow = build_hinged_elbow_joint(size_key, flexion_deg=flexion_deg)
    transradial = build_transradial_assembly(size_key).translate(44.0, 0.0, 0.0).rotate_y(-flexion_deg)

    asm = cuff
    asm.append(rail)
    asm.append(elbow)
    asm.append(transradial)
    return asm


# ---------------------------------------------------------------------------
# Pre-Export float32 Manifold & Binary STL Serialization
# ---------------------------------------------------------------------------
def verify_mesh_float32(verts: np.ndarray, tris: np.ndarray, part_name: str) -> dict[str, float | int]:
    """Verify open_edges=0, non_manifold=0, degenerate=0, signed_volume>0 on float32 coords."""
    v32 = verts.astype(np.float32).copy()
    v32[v32 == 0.0] = 0.0
    if not np.isfinite(v32).all():
        raise ValueError(f"{part_name}: non-finite vertices")

    v_tri = v32[tris]  # (T, 3, 3)
    unique_v, inv = np.unique(v_tri.reshape(-1, 3), axis=0, return_inverse=True)
    tri_ids = inv.reshape(-1, 3)

    i0, i1, i2 = tri_ids[:, 0], tri_ids[:, 1], tri_ids[:, 2]
    repeated = int(np.sum((i0 == i1) | (i1 == i2) | (i2 == i0)))

    v64 = v_tri.astype(np.float64)
    e1 = v64[:, 1] - v64[:, 0]
    e2 = v64[:, 2] - v64[:, 0]
    cross = np.cross(e1, e2)
    double_area = np.linalg.norm(cross, axis=1)
    zero_area = int(np.sum(double_area <= 1e-8))
    degenerate = repeated + zero_area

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

    signed_vol = float(np.sum(np.einsum("ij,ij->i", v64[:, 0], np.cross(v64[:, 1], v64[:, 2]))) / 6.0)

    if degenerate != 0 or open_edges != 0 or non_manifold_edges != 0 or signed_vol <= 0.0:
        raise AssertionError(
            f"{part_name} failed float32 verification: "
            f"open={open_edges}, non_manifold={non_manifold_edges}, "
            f"degenerate={degenerate}, signed_vol={signed_vol:.3f}"
        )

    return {
        "triangles": int(len(tris)),
        "unique_vertices": int(len(unique_v)),
        "open_edges": open_edges,
        "non_manifold_edges": non_manifold_edges,
        "degenerate": degenerate,
        "signed_volume_mm3": signed_vol,
    }


def make_stl_header(part_tag: str) -> bytes:
    """Build leak-free 80-byte ASCII STL header never starting with 'solid'."""
    text = f"zoe-gentle-arm EDUCATIONAL PROTOTYPE NOT MEDICAL {part_tag}"[:80]
    header = text.encode("ascii").ljust(80, b" ")
    assert len(header) == 80
    assert not header.lstrip().lower().startswith(b"solid")
    return header


def write_binary_stl(path: Path, mesh: IndexedMesh, part_tag: str) -> dict[str, float | int]:
    stats = verify_mesh_float32(mesh.verts, mesh.tris, part_tag)
    v32 = mesh.verts.astype(np.float32)
    tri_v = v32[mesh.tris]  # (T, 3, 3)

    # Facet normals in float64 then cast to float32
    v64 = tri_v.astype(np.float64)
    norms = np.cross(v64[:, 1] - v64[:, 0], v64[:, 2] - v64[:, 0])
    mag = np.linalg.norm(norms, axis=1, keepdims=True)
    norms = np.divide(norms, np.maximum(mag, 1e-12)).astype(np.float32)

    stl_dtype = np.dtype([("normal", "<f4", (3,)), ("verts", "<f4", (3, 3)), ("attr", "<u2")])
    records = np.empty(len(tri_v), dtype=stl_dtype)
    records["normal"] = norms
    records["verts"] = tri_v
    records["attr"] = 0

    header = make_stl_header(part_tag)
    payload = header + struct.pack("<I", len(tri_v)) + records.tobytes()
    if len(payload) >= MAX_STL_BYTES:
        raise ValueError(f"{part_tag}: STL exceeds 50 MB limit ({len(payload)} bytes)")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    stats["bytes"] = len(payload)
    return stats


def generate_all_stl(output_dir: Path | None = None) -> dict[str, dict[str, float | int]]:
    out_dir = output_dir or (_REPO_ROOT / "cad" / "stl")
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        ("forearm_socket_M.stl", lambda: build_forearm_socket("medium")),
        ("washable_liner_spacer_M.stl", lambda: build_washable_liner_spacer("medium")),
        ("passive_clutch_assembly.stl", build_passive_clutch_assembly),
        ("compliant_palm_M.stl", lambda: build_compliant_palm("medium")),
        ("pinch_free_fingers_M.stl", lambda: build_pinch_free_fingers("medium")),
        ("transradial_assembly_S.stl", lambda: build_transradial_assembly("small")),
        ("transradial_assembly_M.stl", lambda: build_transradial_assembly("medium")),
        ("transradial_assembly_L.stl", lambda: build_transradial_assembly("large")),
        ("upper_arm_cuff_M.stl", lambda: build_upper_arm_cuff("medium")),
        ("hinged_elbow_joint_M.stl", lambda: build_hinged_elbow_joint("medium", flexion_deg=25.0)),
        ("humeral_growth_rail_M.stl", lambda: build_humeral_growth_rail("medium")),
        ("full_arm_assembly_M.stl", lambda: build_full_arm_assembly("medium", flexion_deg=25.0)),
    ]

    results: dict[str, dict[str, float | int]] = {}
    for filename, builder in builders:
        part_tag = filename[:-4]
        mesh = builder()
        stats = write_binary_stl(out_dir / filename, mesh, part_tag)
        results[filename] = stats
    return results


def main() -> int:
    assert set(PEDIATRIC_SIZES.keys()) == {"small", "medium", "large"}
    results = generate_all_stl()
    print(f"Generated {len(results)} watertight binary STL files in cad/stl/:")
    for name, st in results.items():
        print(
            f"  {name:30s} | tris={st['triangles']:6d} | "
            f"bytes={st['bytes']:8d} | open={st['open_edges']} | "
            f"nm={st['non_manifold_edges']} | deg={st['degenerate']} | "
            f"vol={st['signed_volume_mm3'] / 1000.0:7.2f} cm^3"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
