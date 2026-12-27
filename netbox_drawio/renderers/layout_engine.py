"""Pure-Python geometry, facing-side selection, obstacle-avoiding orthogonal router,
collision-free edge label placement, and Draw.io XML layout auditor.

Implements proactive obstacle-avoiding geometry, normal-stub corridor routing,
and XML layout auditing with zero external dependencies for Draw.io & A3 PDF generation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import heapq
import html as _html
import math
import re
from typing import Callable, Iterable, Optional, Sequence, TypeVar
import xml.etree.ElementTree as ET

STUB = 16.0
ZONE_CLEARANCE = 12.0
NODE_CLEARANCE = 8.0
LABEL_CLEARANCE = 4.0
TRACK = 14.0
PARALLEL_CLUSTER_TOL = 12.0

T = TypeVar("T")


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    @property
    def area(self) -> float:
        return max(0.0, self.w) * max(0.0, self.h)

    def expand(self, pad: float) -> "Rect":
        return Rect(self.x - pad, self.y - pad, self.w + 2.0 * pad, self.h + 2.0 * pad)

    def intersects(self, other: "Rect", margin: float = 0.0) -> bool:
        return separation(self, other) < -margin if margin < 0 else (
            self.x < other.right + margin
            and self.right + margin > other.x
            and self.y < other.bottom + margin
            and self.bottom + margin > other.y
        )


def separation(a: Rect, b: Rect) -> float:
    """Signed axis separation between two rects: negative when overlapping, 0 touching, >0 gap."""
    dx = max(b.x - a.right, a.x - b.right)
    dy = max(b.y - a.bottom, a.y - b.bottom)
    return max(dx, dy)


def contains(outer: Rect, inner: Rect, tol: float = 0.0) -> bool:
    return (
        inner.x >= outer.x - tol
        and inner.y >= outer.y - tol
        and inner.right <= outer.right + tol
        and inner.bottom <= outer.bottom + tol
    )


def _strip_html_lines(html_text: str) -> list[str]:
    if not html_text:
        return []
    txt = re.sub(r"<br\s*/?>", "\n", html_text, flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = _html.unescape(txt)
    return txt.split("\n")


def measure_text_box(html_text: str, font_size: float = 11.0) -> tuple[float, float]:
    """Measure rendered HTML text width & height using CJK (~1.05x) vs ASCII (~0.60x) heuristics."""
    lines = _strip_html_lines(html_text)
    if not lines or all(not ln.strip() for ln in lines):
        return (0.0, 0.0)
    max_w = 0.0
    for ln in lines:
        lw = 0.0
        for ch in ln:
            lw += font_size * (1.05 if ord(ch) > 127 else 0.60)
        if lw > max_w:
            max_w = lw
    line_h = font_size * 1.32
    return (max_w + 4.0, len(lines) * line_h + 2.0)


def node_label_rect(
    icon_rect: Rect,
    label_html: str,
    label_pos: str = "bottom",
    font_size: float = 11.0,
    is_group: bool = False,
    spacing: float = 4.0,
    child_label_rect: Optional[Rect] = None,
) -> Optional[Rect]:
    """Compute exact bounding box of a vertex's label relative to its icon rect."""
    if is_group and child_label_rect is not None:
        return child_label_rect
    if not label_html or not label_html.strip():
        return None
    tw, th = measure_text_box(label_html, font_size)
    if tw <= 0 or th <= 0:
        return None
    pos = (label_pos or "bottom").lower()
    if pos == "left":
        return Rect(icon_rect.x - spacing - tw, icon_rect.cy - th / 2.0, tw, th)
    if pos == "right":
        return Rect(icon_rect.right + spacing, icon_rect.cy - th / 2.0, tw, th)
    if pos == "top":
        return Rect(icon_rect.cx - tw / 2.0, icon_rect.y - spacing - th, tw, th)
    if pos == "center":
        return Rect(icon_rect.cx - tw / 2.0, icon_rect.cy - th / 2.0, tw, th)
    # default: bottom
    return Rect(icon_rect.cx - tw / 2.0, icon_rect.bottom + spacing, tw, th)


def order_by_barycenter(
    items: Sequence[T],
    item_key_fn: Callable[[T], object],
    peer_xs_fn: Callable[[object], Sequence[float]],
) -> list[T]:
    """Order items in a row/zone by average X coordinate of connected peer(s) in adjacent row."""
    if len(items) <= 1:
        return list(items)
    scored: list[tuple[float, int, T]] = []
    for idx, it in enumerate(items):
        xs = [float(x) for x in peer_xs_fn(item_key_fn(it)) if x is not None]
        bary = (sum(xs) / len(xs)) if xs else float("inf")
        scored.append((bary, idx, it))
    # If all items have no peers, keep original order
    if all(math.isinf(s[0]) for s in scored):
        return list(items)
    scored.sort(key=lambda t: (t[0], t[1]))
    return [t[2] for t in scored]


def choose_facing_sides(
    a_rect: Rect,
    b_rect: Rect,
    a_is_group: bool = False,
    b_is_group: bool = False,
    a_body_ratio: float = 0.38,
    b_body_ratio: float = 0.38,
) -> tuple[str, str, float, float, float, float]:
    """Pick facing sides by comparing horizontal gap vs vertical gap.

    Returns (exit_side, entry_side, exit_x, exit_y, entry_x, entry_y).
    For composite groups, horizontal anchors sit on the upper icon artwork (~0.38).
    """
    gx = max(b_rect.x - a_rect.right, a_rect.x - b_rect.right)
    gy = max(b_rect.y - a_rect.bottom, a_rect.y - b_rect.bottom)
    if gx >= gy:
        ay = a_body_ratio if a_is_group else 0.5
        by = b_body_ratio if b_is_group else 0.5
        if b_rect.cx >= a_rect.cx:
            return ("right", "left", 1.0, ay, 0.0, by)
        return ("left", "right", 0.0, ay, 1.0, by)
    if b_rect.cy >= a_rect.cy:
        return ("bottom", "top", 0.5, 1.0, 0.5, 0.0)
    return ("top", "bottom", 0.5, 0.0, 0.5, 1.0)


# ---------------------------------------------------------------------------
# Geometry primitives
# ---------------------------------------------------------------------------

def _segment_intersects_rect(p1: tuple[float, float], p2: tuple[float, float], r: Rect, shrink: float = 0.5) -> bool:
    """Liang-Barsky segment-vs-AABB intersection. Positive shrink ignores grazing edges."""
    rx0 = r.x + shrink
    ry0 = r.y + shrink
    rx1 = r.right - shrink
    ry1 = r.bottom - shrink
    if rx1 <= rx0 or ry1 <= ry0:
        return False
    x1, y1 = p1
    x2, y2 = p2
    dx = x2 - x1
    dy = y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - rx0), (dx, rx1 - x1), (-dy, y1 - ry0), (dy, ry1 - y1)):
        if abs(p) < 1e-9:
            if q < 0.0:
                return False
        else:
            t = q / p
            if p < 0.0:
                if t > t1:
                    return False
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return False
                if t < t1:
                    t1 = t
    return t1 >= t0


def _point_eq(a: tuple[float, float], b: tuple[float, float], tol: float = 1.5) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def _segment_intersection_point(
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    p4: tuple[float, float],
) -> Optional[tuple[float, float]]:
    """Return exact proper crossing point of segments p1-p2 and p3-p4, or None."""
    if _point_eq(p1, p3) or _point_eq(p1, p4) or _point_eq(p2, p3) or _point_eq(p2, p4):
        return None
    dx1, dy1 = p2[0] - p1[0], p2[1] - p1[1]
    dx2, dy2 = p4[0] - p3[0], p4[1] - p3[1]
    denom = dx1 * dy2 - dy1 * dx2
    if abs(denom) < 1e-9:
        return None
    t = ((p3[0] - p1[0]) * dy2 - (p3[1] - p1[1]) * dx2) / denom
    u = ((p3[0] - p1[0]) * dy1 - (p3[1] - p1[1]) * dx1) / denom
    eps = 1e-4
    if eps < t < 1.0 - eps and eps < u < 1.0 - eps:
        return (p1[0] + t * dx1, p1[1] + t * dy1)
    return None


def _segments_cross(
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    p4: tuple[float, float],
) -> bool:
    return _segment_intersection_point(p1, p2, p3, p4) is not None


def _parallel_seg_metrics(
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    p4: tuple[float, float],
) -> Optional[tuple[float, float]]:
    """If two segments are both H or both V, return (perp_dist, proj_overlap), else None."""
    h1 = abs(p1[1] - p2[1]) < 1.5 and abs(p1[0] - p2[0]) > 1.5
    h2 = abs(p3[1] - p4[1]) < 1.5 and abs(p3[0] - p4[0]) > 1.5
    if h1 and h2:
        dist = abs((p1[1] + p2[1]) / 2.0 - (p3[1] + p4[1]) / 2.0)
        ov = min(max(p1[0], p2[0]), max(p3[0], p4[0])) - max(min(p1[0], p2[0]), min(p3[0], p4[0]))
        return (dist, ov)
    v1 = abs(p1[0] - p2[0]) < 1.5 and abs(p1[1] - p2[1]) > 1.5
    v2 = abs(p3[0] - p4[0]) < 1.5 and abs(p3[1] - p4[1]) > 1.5
    if v1 and v2:
        dist = abs((p1[0] + p2[0]) / 2.0 - (p3[0] + p4[0]) / 2.0)
        ov = min(max(p1[1], p2[1]), max(p3[1], p4[1])) - max(min(p1[1], p2[1]), min(p3[1], p4[1]))
        return (dist, ov)
    return None


def _segment_hugs_zone_border(
    a: tuple[float, float],
    b: tuple[float, float],
    zr: Rect,
    min_dist: float = 8.0,
    min_overlap: float = 16.0,
) -> bool:
    """Return True when segment runs parallel within min_dist of any edge of zr."""
    borders = (
        ((zr.x, zr.y), (zr.right, zr.y)),
        ((zr.x, zr.bottom), (zr.right, zr.bottom)),
        ((zr.x, zr.y), (zr.x, zr.bottom)),
        ((zr.right, zr.y), (zr.right, zr.bottom)),
    )
    for p3, p4 in borders:
        m = _parallel_seg_metrics(a, b, p3, p4)
        if m is not None and m[0] < min_dist and m[1] >= min_overlap:
            return True
    return False


def _polyline_border_hugs(
    pts: Sequence[tuple[float, float]],
    zone_borders: Sequence[Rect],
    min_dist: float = 8.0,
    min_overlap: float = 16.0,
) -> int:
    if not zone_borders:
        return 0
    hits = 0
    for a, b in _polyline_segments(pts):
        for zr in zone_borders:
            if _segment_hugs_zone_border(a, b, zr, min_dist=min_dist, min_overlap=min_overlap):
                hits += 1
    return hits


def _exit_side_from_anchor(fx: float, fy: float) -> str:
    if fx <= 0.01:
        return "left"
    if fx >= 0.99:
        return "right"
    if fy <= 0.01:
        return "top"
    if fy >= 0.99:
        return "bottom"
    dists = [("left", fx), ("right", 1.0 - fx), ("top", fy), ("bottom", 1.0 - fy)]
    return min(dists, key=lambda t: t[1])[0]


def _side_normal(side: str) -> tuple[float, float]:
    if side == "left":
        return (-1.0, 0.0)
    if side == "right":
        return (1.0, 0.0)
    if side == "top":
        return (0.0, -1.0)
    return (0.0, 1.0)


def _compute_stub_point(
    p: tuple[float, float],
    side: str,
    owner_id: str,
    peer_id: str,
    node_rects: dict[str, Rect],
    zone_borders: Sequence[Rect],
    stub: float = STUB,
    zone_clearance: float = ZONE_CLEARANCE,
) -> tuple[float, float]:
    """Compute outward normal stub endpoint clearing owner node AND any enclosing non-shared zone border."""
    nx, ny = _side_normal(side)
    dist = stub
    own_r = node_rects.get(owner_id)
    peer_r = node_rects.get(peer_id)
    if own_r is not None and peer_r is not None and zone_borders and not owner_id.startswith("srv_"):
        for zr in zone_borders:
            if contains(zr, own_r, tol=2.0) and not contains(zr, peer_r, tol=2.0):
                if side == "left" and p[0] >= zr.x - 1.0:
                    dist = max(dist, (p[0] - zr.x) + zone_clearance)
                elif side == "right" and p[0] <= zr.right + 1.0:
                    dist = max(dist, (zr.right - p[0]) + zone_clearance)
                elif side == "top" and p[1] >= zr.y - 1.0:
                    dist = max(dist, (p[1] - zr.y) + zone_clearance)
                elif side == "bottom" and p[1] <= zr.bottom + 1.0:
                    dist = max(dist, (zr.bottom - p[1]) + zone_clearance)
    return (round(p[0] + nx * dist, 2), round(p[1] + ny * dist, 2))


def _respects_stub_dir(
    pts: Sequence[tuple[float, float]],
    exit_side: str,
    entry_side: str,
    min_len: float = 2.0,
) -> bool:
    """Verify first segment exits strictly along exit_side outward normal and last enters opposite entry_side normal."""
    if len(pts) < 2:
        return False
    a, b = pts[0], pts[1]
    nx, ny = _side_normal(exit_side)
    dot0 = (b[0] - a[0]) * nx + (b[1] - a[1]) * ny
    ortho0 = abs((b[0] - a[0]) * ny - (b[1] - a[1]) * nx)
    if dot0 < min_len - 0.5 or ortho0 > 1.0:
        return False
    c, d = pts[-2], pts[-1]
    # Entering target from outside means vector c->d points OPPOSITE to entry outward normal
    ex, ey = _side_normal(entry_side)
    dot1 = (c[0] - d[0]) * ex + (c[1] - d[1]) * ey
    ortho1 = abs((c[0] - d[0]) * ey - (c[1] - d[1]) * ex)
    if dot1 < min_len - 0.5 or ortho1 > 1.0:
        return False
    return True


def _collinear_overlap_len(
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    p4: tuple[float, float],
    tol: float = 3.5,
    min_overlap: float = 6.0,
) -> float:
    h1 = abs(p1[1] - p2[1]) < 1.5 and abs(p1[0] - p2[0]) > 2.0
    h2 = abs(p3[1] - p4[1]) < 1.5 and abs(p3[0] - p4[0]) > 2.0
    if h1 and h2:
        if abs((p1[1] + p2[1]) / 2.0 - (p3[1] + p4[1]) / 2.0) <= tol:
            lo = max(min(p1[0], p2[0]), min(p3[0], p4[0]))
            hi = min(max(p1[0], p2[0]), max(p3[0], p4[0]))
            return (hi - lo) if (hi - lo) >= min_overlap else 0.0
        return 0.0
    v1 = abs(p1[0] - p2[0]) < 1.5 and abs(p1[1] - p2[1]) > 2.0
    v2 = abs(p3[0] - p4[0]) < 1.5 and abs(p3[1] - p4[1]) > 2.0
    if v1 and v2:
        if abs((p1[0] + p2[0]) / 2.0 - (p3[0] + p4[0]) / 2.0) <= tol:
            lo = max(min(p1[1], p2[1]), min(p3[1], p4[1]))
            hi = min(max(p1[1], p2[1]), max(p3[1], p4[1]))
            return (hi - lo) if (hi - lo) >= min_overlap else 0.0
        return 0.0
    return 0.0


def _simplify_polyline(pts: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    if len(pts) <= 2:
        return list(pts)
    dedup: list[tuple[float, float]] = [pts[0]]
    for p in pts[1:]:
        if not _point_eq(p, dedup[-1], tol=0.05):
            dedup.append(p)
    if len(dedup) <= 2:
        return dedup
    out: list[tuple[float, float]] = [dedup[0]]
    for i in range(1, len(dedup) - 1):
        a, b, c = out[-1], dedup[i], dedup[i + 1]
        same_x = abs(a[0] - b[0]) < 0.4 and abs(b[0] - c[0]) < 0.4
        same_y = abs(a[1] - b[1]) < 0.4 and abs(b[1] - c[1]) < 0.4
        if same_x or same_y:
            continue
        out.append(b)
    out.append(dedup[-1])
    return out


def _polyline_segments(pts: Sequence[tuple[float, float]]) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]


def _polyline_length(pts: Sequence[tuple[float, float]]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in _polyline_segments(pts))


def point_along_polyline(pts: Sequence[tuple[float, float]], rel_x: float = 0.0) -> tuple[float, float]:
    """Convert Draw.io relative edgeLabel offset [-1, 1] to absolute point along polyline."""
    if not pts:
        return (0.0, 0.0)
    if len(pts) == 1:
        return pts[0]
    segs = _polyline_segments(pts)
    lens = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs]
    total = sum(lens)
    if total < 1e-6:
        return pts[0]
    t = max(0.0, min(1.0, (rel_x + 1.0) / 2.0))
    target_d = t * total
    acc = 0.0
    for (a, b), sl in zip(segs, lens):
        if acc + sl >= target_d - 1e-9 or sl == 0:
            u = (target_d - acc) / sl if sl > 1e-9 else 0.0
            return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
        acc += sl
    return pts[-1]


# ---------------------------------------------------------------------------
# Obstacle-avoiding orthogonal router + parallel track spreading
# ---------------------------------------------------------------------------

@dataclass
class Obstacle:
    rect: Rect
    kind: str  # 'node' | 'label' | 'badge' | 'zone_title'
    owner_id: Optional[str] = None


@dataclass
class EdgeRouteSpec:
    edge_id: str
    src_id: str
    dst_id: str
    exit_x: float
    exit_y: float
    entry_x: float
    entry_y: float
    force_orthogonal: bool = False
    fixed_points: Optional[list[tuple[float, float]]] = None
    ignore_owners: tuple[str, ...] = ()
    allow_straight: bool = True
    preferred_track_y: Optional[float] = None
    preferred_track_x: Optional[float] = None
    lock_fixed: bool = False


def _active_obstacles(
    obstacles: Sequence[Obstacle],
    spec: EdgeRouteSpec,
) -> list[Obstacle]:
    ignored = set(spec.ignore_owners)
    out: list[Obstacle] = []
    for obs in obstacles:
        if obs.owner_id and obs.owner_id in ignored:
            continue
        out.append(obs)
    return out


def _inflated_rect(obs: Obstacle) -> Rect:
    if obs.kind == "node":
        return obs.rect.expand(NODE_CLEARANCE)
    return obs.rect.expand(LABEL_CLEARANCE)


def _polyline_hits_obstacles(
    pts: Sequence[tuple[float, float]],
    active_obs: Sequence[Obstacle],
    src_id: Optional[str] = None,
    dst_id: Optional[str] = None,
    inflate: bool = True,
) -> int:
    segs = _polyline_segments(pts)
    n_segs = len(segs)
    hits = 0
    for si, (a, b) in enumerate(segs):
        is_first = (si == 0)
        is_last = (si == n_segs - 1)
        for obs in active_obs:
            if obs.kind in ("node", "badge"):
                if is_first and src_id and obs.owner_id == src_id:
                    continue
                if is_last and dst_id and obs.owner_id == dst_id:
                    continue
            r = _inflated_rect(obs) if inflate else obs.rect
            shrink = 0.05 if inflate else (1.0 if obs.kind == "node" else 0.5)
            if _segment_intersects_rect(a, b, r, shrink=shrink):
                hits += 1
    return hits


def _is_orthogonal_polyline(pts: Sequence[tuple[float, float]], tol: float = 0.45) -> bool:
    return all(abs(a[0] - b[0]) < tol or abs(a[1] - b[1]) < tol for a, b in _polyline_segments(pts))


def _polyline_score(
    pts: Sequence[tuple[float, float]],
    active_obs: Sequence[Obstacle],
    existing_polylines: Sequence[Sequence[tuple[float, float]]],
    preferred_track_y: Optional[float] = None,
    preferred_track_x: Optional[float] = None,
    src_id: Optional[str] = None,
    dst_id: Optional[str] = None,
    zone_borders: Sequence[Rect] = (),
) -> tuple[int, int, float]:
    hits = _polyline_hits_obstacles(pts, active_obs, src_id=src_id, dst_id=dst_id, inflate=True)
    border_hugs = _polyline_border_hugs(pts, zone_borders, min_dist=NODE_CLEARANCE, min_overlap=16.0)
    crossings = 0
    too_close = 0
    overlaps = 0
    pref_bonus = 0.0
    segs = _polyline_segments(pts)
    n_segs = len(segs)
    for si, (a, b) in enumerate(segs):
        is_stub = (si == 0 or si == n_segs - 1)
        if preferred_track_y is not None and abs(a[1] - b[1]) < 0.5 and abs(a[1] - preferred_track_y) < 1.0:
            pref_bonus -= 0.5
        if preferred_track_x is not None and abs(a[0] - b[0]) < 0.5 and abs(a[0] - preferred_track_x) < 1.0:
            pref_bonus -= 0.5
        for ep in existing_polylines:
            ep_segs = _polyline_segments(ep)
            ep_n = len(ep_segs)
            for ei, (c, d) in enumerate(ep_segs):
                if _segments_cross(a, b, c, d):
                    crossings += 1
                else:
                    pm = _parallel_seg_metrics(a, b, c, d)
                    if pm is not None and pm[1] >= 8.0:
                        pdist, pov = pm
                        if pdist <= 3.5:
                            overlaps += 1
                        elif (not is_stub and ei not in (0, ep_n - 1)) and pdist < 10.5 and pov >= 14.0:
                            too_close += 1
                        elif pdist < 7.5 and pov >= 14.0:
                            too_close += 1
    bends = max(0, len(pts) - 2)
    cost = border_hugs * 400 + overlaps * 60 + too_close * 25 + crossings * 10 + bends * 2
    return (hits, cost, _polyline_length(pts) + pref_bonus)


def _grid_route_orthogonal(
    p0: tuple[float, float],
    p1: tuple[float, float],
    active_obs: Sequence[Obstacle],
    existing_polylines: Sequence[Sequence[tuple[float, float]]],
    xs_hint: Sequence[float],
    ys_hint: Sequence[float],
    track: float,
    canvas_rect: Optional[Rect],
    zone_borders: Sequence[Rect] = (),
) -> list[tuple[float, float]]:
    xs_set: set[float] = {round(p0[0], 1), round(p1[0], 1), round((p0[0] + p1[0]) / 2.0, 1)}
    ys_set: set[float] = {round(p0[1], 1), round(p1[1], 1), round((p0[1] + p1[1]) / 2.0, 1)}
    for x in xs_hint:
        xs_set.add(round(x, 1))
    for y in ys_hint:
        ys_set.add(round(y, 1))
    for obs in active_obs:
        r = _inflated_rect(obs)
        xs_set.update((round(r.x - track * 0.5, 1), round(r.right + track * 0.5, 1)))
        ys_set.update((round(r.y - track * 0.5, 1), round(r.bottom + track * 0.5, 1)))
    for zr in zone_borders:
        xs_set.update((round(zr.x - ZONE_CLEARANCE, 1), round(zr.right + ZONE_CLEARANCE, 1)))
        ys_set.update((round(zr.y - ZONE_CLEARANCE, 1), round(zr.bottom + ZONE_CLEARANCE, 1)))
    if canvas_rect is not None:
        lo_x, hi_x = canvas_rect.x + 8.0, canvas_rect.right - 8.0
        lo_y, hi_y = canvas_rect.y + 8.0, canvas_rect.bottom - 8.0
        xs_set = {x for x in xs_set if lo_x <= x <= hi_x} | {round(p0[0], 1), round(p1[0], 1)}
        ys_set = {y for y in ys_set if lo_y <= y <= hi_y} | {round(p0[1], 1), round(p1[1], 1)}
    xs = sorted(xs_set)
    ys = sorted(ys_set)

    def _snap_idx(arr: list[float], val: float) -> int:
        return min(range(len(arr)), key=lambda i: abs(arr[i] - val))

    if len(xs) > 56:
        keep = {round(p0[0], 1), round(p1[0], 1)} | {round(v, 1) for v in xs_hint}
        filtered: list[float] = []
        for v in xs:
            if v in keep or not filtered or abs(v - filtered[-1]) >= 9.0:
                filtered.append(v)
        xs = sorted(set(filtered) | keep)
    if len(ys) > 56:
        keep = {round(p0[1], 1), round(p1[1], 1)} | {round(v, 1) for v in ys_hint}
        filtered = []
        for v in ys:
            if v in keep or not filtered or abs(v - filtered[-1]) >= 9.0:
                filtered.append(v)
        ys = sorted(set(filtered) | keep)

    sx, sy = _snap_idx(xs, p0[0]), _snap_idx(ys, p0[1])
    tx, ty = _snap_idx(xs, p1[0]), _snap_idx(ys, p1[1])

    grid_pad = max(track, ZONE_CLEARANCE, 16.0)
    grid_bbox = Rect(xs[0] - grid_pad, ys[0] - grid_pad, (xs[-1] - xs[0]) + 2.0 * grid_pad, (ys[-1] - ys[0]) + 2.0 * grid_pad)

    exist_segs: list[tuple[tuple[float, float], tuple[float, float], float, float, float, float]] = []
    for ep in existing_polylines:
        for c, dd in _polyline_segments(ep):
            minx, maxx = (c[0], dd[0]) if c[0] <= dd[0] else (dd[0], c[0])
            miny, maxy = (c[1], dd[1]) if c[1] <= dd[1] else (dd[1], c[1])
            if maxx < grid_bbox.x or minx > grid_bbox.right or maxy < grid_bbox.y or miny > grid_bbox.bottom:
                continue
            exist_segs.append((c, dd, minx - 11.0, maxx + 11.0, miny - 11.0, maxy + 11.0))
    inf_obs = [
        (obs, ir) for obs in active_obs
        if (ir := _inflated_rect(obs)).intersects(grid_bbox)
    ]
    pruned_zones = [zr for zr in zone_borders if zr.intersects(grid_bbox)]

    tx_coord, ty_coord = xs[tx], ys[ty]
    h0 = (abs(xs[sx] - tx_coord) + abs(ys[sy] - ty_coord)) * 0.01
    pq: list[tuple[float, float, int, int, int]] = [(h0, 0.0, sx, sy, 0), (h0, 0.0, sx, sy, 1)]
    dist: dict[tuple[int, int, int], float] = {(sx, sy, 0): 0.0, (sx, sy, 1): 0.0}
    prev: dict[tuple[int, int, int], Optional[tuple[int, int, int]]] = {(sx, sy, 0): None, (sx, sy, 1): None}
    best_end: Optional[tuple[float, tuple[int, int, int]]] = None

    while pq:
        _f, cost, ix, iy, d = heapq.heappop(pq)
        if cost > dist.get((ix, iy, d), float("inf")) + 1e-6:
            continue
        if ix == tx and iy == ty:
            best_end = (cost, (ix, iy, d))
            break
        a = (xs[ix], ys[iy])
        for nd, dx, dy in ((0, -1, 0), (0, 1, 0), (1, 0, -1), (1, 0, 1)):
            nx, ny = ix + dx, iy + dy
            if not (0 <= nx < len(xs) and 0 <= ny < len(ys)):
                continue
            b = (xs[nx], ys[ny])
            seg_len = abs(b[0] - a[0]) + abs(b[1] - a[1])
            if seg_len < 1e-6:
                continue
            s_minx, s_maxx = (a[0], b[0]) if a[0] <= b[0] else (b[0], a[0])
            s_miny, s_maxy = (a[1], b[1]) if a[1] <= b[1] else (b[1], a[1])
            step_cost = seg_len * 0.01 + (4.0 if nd != d else 0.0)
            for obs, ir in inf_obs:
                if s_maxx < ir.x or s_minx > ir.right or s_maxy < ir.y or s_miny > ir.bottom:
                    continue
                if _segment_intersects_rect(a, b, obs.rect, shrink=0.5):
                    step_cost += 20000.0
                elif _segment_intersects_rect(a, b, ir, shrink=0.05):
                    step_cost += 6000.0
            for zr in pruned_zones:
                if s_maxx < zr.x - NODE_CLEARANCE or s_minx > zr.right + NODE_CLEARANCE or s_maxy < zr.y - NODE_CLEARANCE or s_miny > zr.bottom + NODE_CLEARANCE:
                    continue
                if _segment_hugs_zone_border(a, b, zr, min_dist=NODE_CLEARANCE, min_overlap=16.0):
                    step_cost += 4000.0
            for c, dd, c_x0, c_x1, c_y0, c_y1 in exist_segs:
                if s_maxx < c_x0 or s_minx > c_x1 or s_maxy < c_y0 or s_miny > c_y1:
                    continue
                if _segments_cross(a, b, c, dd):
                    step_cost += 20.0
                else:
                    pm = _parallel_seg_metrics(a, b, c, dd)
                    if pm is not None and pm[1] >= 6.0:
                        if pm[0] <= 4.0:
                            step_cost += 900.0
                        elif pm[0] < 10.5 and pm[1] >= 12.0:
                            step_cost += 350.0
            nc = cost + step_cost
            st = (nx, ny, nd)
            if nc + 1e-6 < dist.get(st, float("inf")):
                dist[st] = nc
                prev[st] = (ix, iy, d)
                h = (abs(xs[nx] - tx_coord) + abs(ys[ny] - ty_coord)) * 0.01
                heapq.heappush(pq, (nc + h, nc, nx, ny, nd))

    if best_end is None:
        return _simplify_polyline([p0, (p0[0], p1[1]), p1])
    path: list[tuple[float, float]] = []
    cur: Optional[tuple[int, int, int]] = best_end[1]
    while cur is not None:
        path.append((xs[cur[0]], ys[cur[1]]))
        cur = prev.get(cur)
    path.reverse()
    if path:
        path[0] = p0
        path[-1] = p1
    return _simplify_polyline(path)


def _count_bundle_crossings(bundle_polys: Sequence[Sequence[tuple[float, float]]]) -> int:
    cnt = 0
    segs_list = [_polyline_segments(p) for p in bundle_polys]
    for i in range(len(segs_list)):
        for j in range(i + 1, len(segs_list)):
            for a, b in segs_list[i]:
                for c, d in segs_list[j]:
                    if _segments_cross(a, b, c, d):
                        cnt += 1
    return cnt


def _least_crossings_order(
    idxs: list[int],
    segs: Sequence[tuple[str, int, float, float, float]],
    polylines: dict[str, list[tuple[float, float]]],
    track_coords: Sequence[float],
    is_h: bool,
) -> list[int]:
    def _fan_key(idx: int) -> tuple[float, float]:
        eid, _si, _cv, lo, hi = segs[idx]
        pts = polylines[eid]
        tend = ((pts[0][1] + pts[-1][1]) / 2.0) if is_h else ((pts[0][0] + pts[-1][0]) / 2.0)
        return (tend, (lo + hi) / 2.0)

    def _build(order: Sequence[int]) -> list[list[tuple[float, float]]]:
        out: list[list[tuple[float, float]]] = []
        for idx, nc in zip(order, track_coords):
            eid, si, _cv, _lo, _hi = segs[idx]
            cand = list(polylines[eid])
            cand[si] = (cand[si][0], nc) if is_h else (nc, cand[si][1])
            cand[si + 1] = (cand[si + 1][0], nc) if is_h else (nc, cand[si + 1][1])
            out.append(cand)
        return out

    ordered = sorted(idxs, key=_fan_key)
    k = len(ordered)
    if k <= 1:
        return ordered
    if k <= 5:
        import itertools
        best_ord, best_cr = ordered, _count_bundle_crossings(_build(ordered))
        if best_cr > 0:
            for perm in itertools.permutations(ordered):
                cr = _count_bundle_crossings(_build(perm))
                if cr < best_cr:
                    best_cr, best_ord = cr, list(perm)
                    if cr == 0:
                        break
        return best_ord
    best_cr = _count_bundle_crossings(_build(ordered))
    for _ in range(k * 2):
        improved = False
        for i in range(k - 1):
            trial = list(ordered)
            trial[i], trial[i + 1] = trial[i + 1], trial[i]
            cr = _count_bundle_crossings(_build(trial))
            if cr < best_cr:
                ordered, best_cr, improved = trial, cr, True
        if not improved or best_cr == 0:
            break
    return ordered


def _spread_parallel_tracks(
    polylines: dict[str, list[tuple[float, float]]],
    obstacles_by_edge: dict[str, list[Obstacle]],
    endpoints_by_edge: dict[str, tuple[str, str]],
    zone_borders: Sequence[Rect] = (),
    track: float = TRACK,
    cluster_tol: float = PARALLEL_CLUSTER_TOL,
    locked_edges: Optional[set[str]] = None,
) -> dict[str, list[tuple[float, float]]]:
    locked = locked_edges or set()

    def _valid(eid: str, cand: list[tuple[float, float]], bundle: set[str], inflate: bool = True) -> bool:
        src_id, dst_id = endpoints_by_edge.get(eid, ("", ""))
        if len(cand) >= 3:
            s_len = abs(cand[1][0] - cand[0][0]) + abs(cand[1][1] - cand[0][1])
            e_len = abs(cand[-1][0] - cand[-2][0]) + abs(cand[-1][1] - cand[-2][1])
            min_stub = NODE_CLEARANCE if inflate else 6.0
            if s_len < min_stub or e_len < min_stub:
                return False
        if _polyline_hits_obstacles(cand, obstacles_by_edge.get(eid, ()), src_id=src_id, dst_id=dst_id, inflate=inflate) != 0:
            return False
        if _polyline_border_hugs(cand, zone_borders, min_dist=(NODE_CLEARANCE if inflate else 6.5), min_overlap=16.0) != 0:
            return False
        c_segs = _polyline_segments(cand)
        for oeid, opx in polylines.items():
            if oeid == eid or oeid in bundle:
                continue
            for a, b in c_segs:
                for c, d in _polyline_segments(opx):
                    pm = _parallel_seg_metrics(a, b, c, d)
                    if pm is not None and pm[0] < 9.0 and pm[1] >= 14.0:
                        return False
        return True

    def _spread_axis(axis: str) -> None:
        is_h = (axis == "h")
        segs: list[tuple[str, int, float, float, float]] = []
        for eid, pts in polylines.items():
            if eid in locked or len(pts) < 4:
                continue
            for i in range(1, len(pts) - 2):
                a, b = pts[i], pts[i + 1]
                if is_h and abs(a[1] - b[1]) < 1.5 and abs(a[0] - b[0]) >= 10.0:
                    segs.append((eid, i, (a[1] + b[1]) / 2.0, min(a[0], b[0]), max(a[0], b[0])))
                elif (not is_h) and abs(a[0] - b[0]) < 1.5 and abs(a[1] - b[1]) >= 10.0:
                    segs.append((eid, i, (a[0] + b[0]) / 2.0, min(a[1], b[1]), max(a[1], b[1])))
        if len(segs) < 2:
            return
        parent = list(range(len(segs)))

        def _find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                if segs[i][0] == segs[j][0]:
                    continue
                if abs(segs[i][2] - segs[j][2]) < cluster_tol:
                    ov = min(segs[i][4], segs[j][4]) - max(segs[i][3], segs[j][3])
                    if ov >= 8.0:
                        ra, rb = _find(i), _find(j)
                        if ra != rb:
                            parent[ra] = rb

        groups: dict[int, list[int]] = {}
        for i in range(len(segs)):
            groups.setdefault(_find(i), []).append(i)

        for idxs in groups.values():
            if len(idxs) < 2:
                continue
            already_ok = all(
                (min(segs[a][4], segs[b][4]) - max(segs[a][3], segs[b][3]) < 8.0)
                or abs(segs[a][2] - segs[b][2]) >= 11.5
                for i_a, a in enumerate(idxs) for b in idxs[i_a + 1:]
            )
            if already_ok:
                continue
            bundle = {segs[i][0] for i in idxs}
            base = sum(segs[i][2] for i in idxs) / len(idxs)
            k = len(idxs)
            chosen_ok = False
            for shift_m in (0.0, 0.5, -0.5, 1.0, -1.0, 1.5, -1.5, 2.0, -2.0):
                sc = base + shift_m * track
                coords = [sc + (rank - (k - 1) / 2.0) * track for rank in range(k)]
                ord_i = _least_crossings_order(idxs, segs, polylines, coords, is_h)
                cands: dict[str, list[tuple[float, float]]] = {}
                ok = True
                for idx, nc in zip(ord_i, coords):
                    eid, si, _cv, _lo, _hi = segs[idx]
                    pts = cands.get(eid, polylines[eid])
                    cand = list(pts)
                    cand[si] = (pts[si][0], nc) if is_h else (nc, pts[si][1])
                    cand[si + 1] = (pts[si + 1][0], nc) if is_h else (nc, pts[si + 1][1])
                    if not _valid(eid, cand, bundle, inflate=True):
                        ok = False
                        break
                    cands[eid] = cand
                if ok:
                    polylines.update(cands)
                    chosen_ok = True
                    break
            if not chosen_ok:
                for shift_m in (0.0, 0.5, -0.5, 1.0, -1.0, 1.5, -1.5, 2.0, -2.0):
                    sc = base + shift_m * track
                    coords = [sc + (rank - (k - 1) / 2.0) * track for rank in range(k)]
                    ord_i = _least_crossings_order(idxs, segs, polylines, coords, is_h)
                    cands = {}
                    ok = True
                    for idx, nc in zip(ord_i, coords):
                        eid, si, _cv, _lo, _hi = segs[idx]
                        pts = cands.get(eid, polylines[eid])
                        cand = list(pts)
                        cand[si] = (pts[si][0], nc) if is_h else (nc, pts[si][1])
                        cand[si + 1] = (pts[si + 1][0], nc) if is_h else (nc, pts[si + 1][1])
                        if not _valid(eid, cand, bundle, inflate=False):
                            ok = False
                            break
                        cands[eid] = cand
                    if ok:
                        polylines.update(cands)
                        chosen_ok = True
                        break
            if not chosen_ok:
                coords = [base + (rank - (k - 1) / 2.0) * track for rank in range(k)]
                ord_i = _least_crossings_order(idxs, segs, polylines, coords, is_h)
                for idx, nc in zip(ord_i, coords):
                    eid, si, _cv, _lo, _hi = segs[idx]
                    pts = polylines[eid]
                    cand = list(pts)
                    cand[si] = (pts[si][0], nc) if is_h else (nc, pts[si][1])
                    cand[si + 1] = (pts[si + 1][0], nc) if is_h else (nc, pts[si + 1][1])
                    if _valid(eid, cand, set(), inflate=False):
                        polylines[eid] = cand

    _spread_axis("h")
    _spread_axis("v")
    return {eid: _simplify_polyline(pts) for eid, pts in polylines.items()}


def _straighten_internal_jogs(
    polylines: dict[str, list[tuple[float, float]]],
    obstacles_by_edge: dict[str, list[Obstacle]],
    endpoints_by_edge: dict[str, tuple[str, str]],
    zone_borders: Sequence[Rect],
    locked_edges: set[str],
    jog_tol: float = 5.5,
) -> dict[str, list[tuple[float, float]]]:
    """Collapse tiny 2-5px internal Z-jogs when collapsing stays obstacle- and border-clear."""
    out: dict[str, list[tuple[float, float]]] = {}
    for eid, pts in polylines.items():
        if eid in locked_edges or len(pts) < 5:
            out[eid] = pts
            continue
        src_id, dst_id = endpoints_by_edge.get(eid, ("", ""))
        active = obstacles_by_edge.get(eid, ())
        cur = list(pts)
        changed = True
        while changed and len(cur) >= 5:
            changed = False
            for i in range(1, len(cur) - 3):
                a, b, c, d = cur[i], cur[i + 1], cur[i + 2], cur[i + 3]
                cand: Optional[list[tuple[float, float]]] = None
                # H-V-H micro jog in Y
                if abs(a[1] - b[1]) < 0.5 and abs(b[0] - c[0]) < 0.5 and abs(c[1] - d[1]) < 0.5:
                    if 0.5 < abs(b[1] - c[1]) <= jog_tol:
                        mid_y = round((a[1] + d[1]) / 2.0, 2)
                        if i >= 2 and i + 3 < len(cur) - 1:
                            cand = _simplify_polyline([*cur[:i], (a[0], mid_y), (d[0], mid_y), *cur[i + 4:]])
                # V-H-V micro jog in X
                elif abs(a[0] - b[0]) < 0.5 and abs(b[1] - c[1]) < 0.5 and abs(c[0] - d[0]) < 0.5:
                    if 0.5 < abs(b[0] - c[0]) <= jog_tol:
                        mid_x = round((a[0] + d[0]) / 2.0, 2)
                        if i >= 2 and i + 3 < len(cur) - 1:
                            cand = _simplify_polyline([*cur[:i], (mid_x, a[1]), (mid_x, d[1]), *cur[i + 4:]])
                if cand is None:
                    continue
                if _polyline_hits_obstacles(cand, active, src_id=src_id, dst_id=dst_id, inflate=True) != 0:
                    continue
                if _polyline_border_hugs(cand, zone_borders, min_dist=NODE_CLEARANCE, min_overlap=16.0) != 0:
                    continue
                # Check parallel proximity against all other edges
                ok = True
                c_segs = _polyline_segments(cand)
                for oeid, opx in polylines.items():
                    if oeid == eid:
                        continue
                    for sa, sb in c_segs:
                        for sc, sd in _polyline_segments(opx):
                            pm = _parallel_seg_metrics(sa, sb, sc, sd)
                            if pm is not None and pm[0] < 9.5 and pm[1] >= 14.0:
                                ok = False
                                break
                        if not ok:
                            break
                    if not ok:
                        break
                if ok:
                    cur = cand
                    changed = True
                    break
        out[eid] = _simplify_polyline(cur)
    return out


def route_edges(
    edge_specs: Sequence[EdgeRouteSpec],
    node_rects: dict[str, Rect],
    obstacles: Sequence[Obstacle],
    track: float = TRACK,
    corridor_xs: Optional[Sequence[float]] = None,
    corridor_ys: Optional[Sequence[float]] = None,
    canvas_rect: Optional[Rect] = None,
    zone_borders: Optional[Sequence[Rect]] = None,
    stub: float = STUB,
    zone_clearance: float = ZONE_CLEARANCE,
) -> tuple[dict[str, list[tuple[float, float]]], dict[str, list[tuple[float, float]]]]:
    """Route edges cleanly around inflated obstacles & zone borders using normal stubs.

    Returns (interior_waypoints_by_edge, full_polyline_by_edge).
    """
    xs_hint = list(corridor_xs or ())
    ys_hint = list(corridor_ys or ())
    z_borders = list(zone_borders or ())
    polylines: dict[str, list[tuple[float, float]]] = {}
    obs_by_edge: dict[str, list[Obstacle]] = {}
    endpoints_by_edge: dict[str, tuple[str, str]] = {}
    locked_edges: set[str] = set()

    def _anchor(nid: str, fx: float, fy: float) -> tuple[float, float]:
        r = node_rects[nid]
        return (r.x + r.w * fx, r.y + r.h * fy)

    # Register fixed routes first
    pending: list[EdgeRouteSpec] = []
    for spec in edge_specs:
        if spec.src_id not in node_rects or spec.dst_id not in node_rects:
            continue
        active = _active_obstacles(obstacles, spec)
        obs_by_edge[spec.edge_id] = active
        endpoints_by_edge[spec.edge_id] = (spec.src_id, spec.dst_id)
        p0 = _anchor(spec.src_id, spec.exit_x, spec.exit_y)
        p1 = _anchor(spec.dst_id, spec.entry_x, spec.entry_y)
        if spec.fixed_points is not None:
            polylines[spec.edge_id] = _simplify_polyline([p0, *spec.fixed_points, p1])
            if spec.lock_fixed:
                locked_edges.add(spec.edge_id)
        else:
            pending.append(spec)

    def _edge_len(sp: EdgeRouteSpec) -> float:
        a = _anchor(sp.src_id, sp.exit_x, sp.exit_y)
        b = _anchor(sp.dst_id, sp.entry_x, sp.entry_y)
        return math.hypot(b[0] - a[0], b[1] - a[1])

    # Route straight/shorter edges first so orthogonal corridors weave cleanly around them
    pending.sort(key=lambda sp: (1 if sp.force_orthogonal else 0, _edge_len(sp), sp.edge_id))

    for spec in pending:
        p0 = _anchor(spec.src_id, spec.exit_x, spec.exit_y)
        p1 = _anchor(spec.dst_id, spec.entry_x, spec.entry_y)
        active = obs_by_edge[spec.edge_id]
        existing = list(polylines.values())
        exit_side = _exit_side_from_anchor(spec.exit_x, spec.exit_y)
        entry_side = _exit_side_from_anchor(spec.entry_x, spec.entry_y)

        # 1. Try crisp straight segment when permitted (inflated +8px node / +4px label clearance)
        if spec.allow_straight and not spec.force_orthogonal:
            straight = [p0, p1]
            hits = _polyline_hits_obstacles(straight, active, src_id=spec.src_id, dst_id=spec.dst_id, inflate=True)
            bhugs = _polyline_border_hugs(straight, z_borders, min_dist=NODE_CLEARANCE, min_overlap=16.0)
            too_close = False
            for ep in existing:
                ep_segs = _polyline_segments(ep)
                for ei, (c, d) in enumerate(ep_segs):
                    pm = _parallel_seg_metrics(p0, p1, c, d)
                    if pm is not None and pm[1] >= 12.0:
                        lim = 7.0 if (ei in (0, len(ep_segs) - 1)) else 9.0
                        if pm[0] < lim:
                            too_close = True
                            break
                if too_close:
                    break
            if hits == 0 and bhugs == 0 and not too_close:
                polylines[spec.edge_id] = straight
                continue

        # 2. Compute outward normal stubs clearing own node AND any unshared enclosing zone border
        s0 = _compute_stub_point(p0, exit_side, spec.src_id, spec.dst_id, node_rects, z_borders, stub=stub, zone_clearance=zone_clearance)
        s3 = _compute_stub_point(p1, entry_side, spec.dst_id, spec.src_id, node_rects, z_borders, stub=stub, zone_clearance=zone_clearance)

        strict_ortho = bool(spec.force_orthogonal and not spec.allow_straight)
        candidates: list[list[tuple[float, float]]] = []

        # Direct axis-aligned straight connection (e.g. horizontal HA/stack or perfectly aligned vertical link)
        if abs(p0[0] - p1[0]) < 0.45 or abs(p0[1] - p1[1]) < 0.45:
            candidates.append([p0, p1])

        mid_x = (s0[0] + s3[0]) / 2.0
        mid_y = (s0[1] + s3[1]) / 2.0
        local_xs: list[float] = list(xs_hint) + [mid_x, s0[0], s3[0]]
        local_ys: list[float] = list(ys_hint) + [mid_y, s0[1], s3[1]]
        if spec.preferred_track_x is not None:
            local_xs.insert(0, spec.preferred_track_x)
        if spec.preferred_track_y is not None:
            local_ys.insert(0, spec.preferred_track_y)
        for obs in active:
            ir = _inflated_rect(obs)
            local_xs.extend([ir.x - 6.0, ir.right + 6.0])
            local_ys.extend([ir.y - 6.0, ir.bottom + 6.0])
        for zr in z_borders:
            local_xs.extend([zr.x - zone_clearance, zr.right + zone_clearance])
            local_ys.extend([zr.y - zone_clearance, zr.bottom + zone_clearance])

        # Build ONLY stub-respecting orthogonal candidates (NO immediate 90° bend hugging node border!)
        def _add_stub_cand(mid_pts: list[tuple[float, float]]) -> None:
            candidates.append([p0, s0, *mid_pts, s3, p1])

        # Direct L-connectors between stub endpoints s0 and s3
        _add_stub_cand([])
        _add_stub_cand([(s3[0], s0[1])])
        _add_stub_cand([(s0[0], s3[1])])
        # Z / U connectors via candidate X / Y lanes
        uniq_xs = sorted(set(round(v, 1) for v in local_xs))
        uniq_ys = sorted(set(round(v, 1) for v in local_ys))
        for lx in uniq_xs:
            _add_stub_cand([(lx, s0[1]), (lx, s3[1])])
        for ly in uniq_ys:
            _add_stub_cand([(s0[0], ly), (s3[0], ly)])
        # Parallel shifted lanes around explicit corridor hints
        for lx in list(xs_hint):
            for sh in (-track, track, -2.0 * track, 2.0 * track, -3.0 * track, 3.0 * track):
                rx = round(lx + sh, 1)
                _add_stub_cand([(rx, s0[1]), (rx, s3[1])])
        for ly in list(ys_hint):
            for sh in (-track, track, -2.0 * track, 2.0 * track, -3.0 * track, 3.0 * track):
                ry = round(ly + sh, 1)
                _add_stub_cand([(s0[0], ry), (s3[0], ry)])

        # Pre-compute inflated obstacles & AABB-indexed existing segments once per edge
        active_inf = [
            (obs.kind, obs.owner_id, _inflated_rect(obs), obs.rect)
            for obs in active
        ]
        existing_segs_box: list[tuple[tuple[float, float], tuple[float, float], bool, float, float, float, float]] = []
        for ep in existing:
            ep_s = _polyline_segments(ep)
            ep_n = len(ep_s)
            for ei, (c, d) in enumerate(ep_s):
                x0, x1 = (c[0], d[0]) if c[0] <= d[0] else (d[0], c[0])
                y0, y1 = (c[1], d[1]) if c[1] <= d[1] else (d[1], c[1])
                existing_segs_box.append((c, d, ei == 0 or ei == ep_n - 1, x0 - 11.0, x1 + 11.0, y0 - 11.0, y1 + 11.0))

        def _fast_hits(pts_c: Sequence[tuple[float, float]], inflate_c: bool, abort_after: int = 0) -> int:
            segs_c = _polyline_segments(pts_c)
            ns = len(segs_c)
            hits_c = 0
            for si, (a, b) in enumerate(segs_c):
                ax0, ax1 = (a[0], b[0]) if a[0] <= b[0] else (b[0], a[0])
                ay0, ay1 = (a[1], b[1]) if a[1] <= b[1] else (b[1], a[1])
                is_first = (si == 0)
                is_last = (si == ns - 1)
                for okind, ooid, ir, raw_r in active_inf:
                    if okind in ("node", "badge"):
                        if is_first and spec.src_id and ooid == spec.src_id:
                            continue
                        if is_last and spec.dst_id and ooid == spec.dst_id:
                            continue
                    rr = ir if inflate_c else raw_r
                    if ax1 < rr.x or ax0 > rr.right or ay1 < rr.y or ay0 > rr.bottom:
                        continue
                    shrink_c = 0.05 if inflate_c else (1.0 if okind == "node" else 0.5)
                    if _segment_intersects_rect(a, b, rr, shrink=shrink_c):
                        hits_c += 1
                        if abort_after and hits_c >= abort_after:
                            return hits_c
            return hits_c

        def _fast_score(pts_c: Sequence[tuple[float, float]], require_zero_hits: bool = False) -> tuple[int, int, float]:
            hits_c = _fast_hits(pts_c, inflate_c=True, abort_after=(1 if require_zero_hits else 0))
            if require_zero_hits and hits_c > 0:
                return (hits_c, 0, 0.0)
            bh = _polyline_border_hugs(pts_c, z_borders, min_dist=NODE_CLEARANCE, min_overlap=16.0)
            crossings = 0
            too_close = 0
            overlaps = 0
            pref_bonus = 0.0
            segs_c = _polyline_segments(pts_c)
            ns = len(segs_c)
            for si, (a, b) in enumerate(segs_c):
                is_stub = (si == 0 or si == ns - 1)
                if spec.preferred_track_y is not None and abs(a[1] - b[1]) < 0.5 and abs(a[1] - spec.preferred_track_y) < 1.0:
                    pref_bonus -= 0.5
                if spec.preferred_track_x is not None and abs(a[0] - b[0]) < 0.5 and abs(a[0] - spec.preferred_track_x) < 1.0:
                    pref_bonus -= 0.5
                ax0, ax1 = (a[0], b[0]) if a[0] <= b[0] else (b[0], a[0])
                ay0, ay1 = (a[1], b[1]) if a[1] <= b[1] else (b[1], a[1])
                for c, d, ep_stub, ex0, ex1, ey0, ey1 in existing_segs_box:
                    if ax1 < ex0 or ax0 > ex1 or ay1 < ey0 or ay0 > ey1:
                        continue
                    if _segments_cross(a, b, c, d):
                        crossings += 1
                    else:
                        pm = _parallel_seg_metrics(a, b, c, d)
                        if pm is not None and pm[1] >= 8.0:
                            pdist, pov = pm
                            if pdist <= 3.5:
                                overlaps += 1
                            elif (not is_stub and not ep_stub) and pdist < 10.5 and pov >= 14.0:
                                too_close += 1
                            elif pdist < 7.5 and pov >= 14.0:
                                too_close += 1
            bends = max(0, len(pts_c) - 2)
            cost = bh * 400 + overlaps * 60 + too_close * 25 + crossings * 10 + bends * 2
            return (hits_c, cost, _polyline_length(pts_c) + pref_bonus)

        best_pts: Optional[list[tuple[float, float]]] = None
        best_score: Optional[tuple[int, int, float]] = None
        min_stub_ok = 6.0 if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) >= 24.0 else 2.0
        for cand in candidates:
            sc_pts = _simplify_polyline(cand)
            if strict_ortho and not _is_orthogonal_polyline(sc_pts):
                continue
            if len(sc_pts) >= 3 and not _respects_stub_dir(sc_pts, exit_side, entry_side, min_len=min_stub_ok):
                continue
            sc = _fast_score(sc_pts, require_zero_hits=True)
            if sc[0] == 0 and (best_score is None or sc < best_score):
                best_score = sc
                best_pts = sc_pts

        # If best candidate has border hug / overlap / tight parallel spacing, try Dijkstra grid between s0..s3
        if best_score is None or best_score[1] >= 25:
            mid_grid = _grid_route_orthogonal(
                s0, s3, active, existing, local_xs, local_ys, track, canvas_rect, zone_borders=z_borders
            )
            grid_pts = _simplify_polyline([p0, *mid_grid, p1])
            if ((not strict_ortho) or _is_orthogonal_polyline(grid_pts)) and _respects_stub_dir(grid_pts, exit_side, entry_side, min_len=2.0):
                gsc = _polyline_score(
                    grid_pts, active, existing, spec.preferred_track_y, spec.preferred_track_x,
                    src_id=spec.src_id, dst_id=spec.dst_id, zone_borders=z_borders,
                )
                if gsc[0] == 0 and (best_score is None or gsc < best_score):
                    best_pts = grid_pts
                    best_score = gsc

        # Relaxed fallback if inflated obstacles completely boxed in a tight gap
        if best_pts is None:
            best_raw_score: Optional[tuple[int, int, float]] = None
            for cand in candidates:
                sc_pts = _simplify_polyline(cand)
                if strict_ortho and not _is_orthogonal_polyline(sc_pts):
                    continue
                if len(sc_pts) >= 3 and not _respects_stub_dir(sc_pts, exit_side, entry_side, min_len=2.0):
                    continue
                raw_hits = _fast_hits(sc_pts, inflate_c=False, abort_after=1)
                if raw_hits == 0:
                    sc = _fast_score(sc_pts, require_zero_hits=False)
                    # Prefer uninflated-clean candidates with fewest inflated/border hits
                    rscore = (sc[0], sc[1], sc[2])
                    if best_raw_score is None or rscore < best_raw_score:
                        best_raw_score = rscore
                        best_pts = sc_pts

        if best_pts is None:
            mid_grid = _grid_route_orthogonal(
                s0, s3, active, existing, local_xs, local_ys, track, canvas_rect, zone_borders=z_borders
            )
            best_pts = _simplify_polyline([p0, *mid_grid, p1])
        polylines[spec.edge_id] = best_pts

    # 3. Spread overlapping/tight parallel orthogonal interior segments (<12px -> >=14px) with least_crossings
    polylines = _spread_parallel_tracks(
        polylines, obs_by_edge, endpoints_by_edge=endpoints_by_edge,
        zone_borders=z_borders, track=track, cluster_tol=PARALLEL_CLUSTER_TOL,
        locked_edges=locked_edges,
    )
    # 4. Eliminate tiny 2-5px internal micro-jogs when safe
    polylines = _straighten_internal_jogs(
        polylines, obs_by_edge, endpoints_by_edge=endpoints_by_edge,
        zone_borders=z_borders, locked_edges=locked_edges,
    )
    waypoints = {eid: pts[1:-1] if len(pts) > 2 else [] for eid, pts in polylines.items()}
    return waypoints, polylines


# ---------------------------------------------------------------------------
# Collision-free edge label placer
# ---------------------------------------------------------------------------

def _line_label_rel_candidates(
    pts: Sequence[tuple[float, float]],
    tw: float,
    th: float,
    extra_rels: Optional[Sequence[float]] = None,
) -> list[tuple[float, int, float, bool]]:
    """Sample interior spots along the longest 1-2 straight segments.

    Returns list of (rel_x, seg_rank, dist_from_seg_mid, clears_corners).
    """
    segs = _polyline_segments(pts)
    if not segs:
        return [(0.0, 0, 0.0, True)]
    lens = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs]
    total = sum(lens)
    if total < 1e-6:
        return [(0.0, 0, 0.0, True)]
    cum: list[float] = []
    acc = 0.0
    for sl in lens:
        cum.append(acc)
        acc += sl

    ranked = sorted(range(len(segs)), key=lambda i: lens[i], reverse=True)
    out: list[tuple[float, int, float, bool]] = []
    seen_rel: set[int] = set()
    seg_samples = (0.5, 0.36, 0.64, 0.24, 0.76, 0.16, 0.84)

    for rank_i, si in enumerate(ranked):
        a, b = segs[si]
        sl = lens[si]
        if sl < 24.0 and rank_i >= 1:
            continue
        if sl < 1e-3:
            continue
        ux = abs(b[0] - a[0]) / sl
        uy = abs(b[1] - a[1]) / sl
        half_ext = (ux * tw + uy * th) / 2.0
        for u in seg_samples:
            arc_d = cum[si] + u * sl
            rel_x = round((arc_d / total) * 2.0 - 1.0, 4)
            rk = int(round(rel_x * 1000))
            if rk in seen_rel:
                continue
            seen_rel.add(rk)
            clears_start = (si == 0) or (u * sl >= half_ext + 4.0)
            clears_end = (si == len(segs) - 1) or ((1.0 - u) * sl >= half_ext + 4.0)
            out.append((rel_x, rank_i, abs(u - 0.5), clears_start and clears_end))

    # Add fallback samples on shorter remaining segments for cramped edges
    for rank_i, si in enumerate(ranked):
        a, b = segs[si]
        sl = lens[si]
        if sl >= 24.0 or sl < 12.0:
            continue
        ux = abs(b[0] - a[0]) / sl
        uy = abs(b[1] - a[1]) / sl
        half_ext = (ux * tw + uy * th) / 2.0
        for u in (0.5, 0.35, 0.65):
            arc_d = cum[si] + u * sl
            rel_x = round((arc_d / total) * 2.0 - 1.0, 4)
            rk = int(round(rel_x * 1000))
            if rk in seen_rel:
                continue
            seen_rel.add(rk)
            clears_start = (si == 0) or (u * sl >= half_ext + 4.0)
            clears_end = (si == len(segs) - 1) or ((1.0 - u) * sl >= half_ext + 4.0)
            out.append((rel_x, rank_i + len(segs), abs(u - 0.5), clears_start and clears_end))

    if extra_rels:
        for rel in extra_rels:
            rel_x = round(float(rel), 4)
            rk = int(round(rel_x * 1000))
            if rk not in seen_rel:
                seen_rel.add(rk)
                out.append((rel_x, 3, abs(rel_x), False))
    return out


def place_edge_labels(
    labeled_edges: Sequence[tuple[str, Sequence[tuple[float, float]], str, float]],
    obstacles: Sequence[Obstacle],
    all_polylines: dict[str, Sequence[tuple[float, float]]],
    candidates: Optional[Sequence[float]] = None,
    zone_borders: Optional[Sequence[Rect]] = None,
) -> dict[str, float]:
    """Place edge labels along the interior of the longest straight segments.

    Avoids 90° bend vertices, line-crossing intersections, obstacles, zone borders,
    and previously placed labels. Exact arc-length rel_x maps straight back to
    `point_along_polyline(pts, rel_x)`.
    """
    placed_rects: list[Rect] = []
    result: dict[str, float] = {}
    border_segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    if zone_borders:
        for zr in zone_borders:
            border_segs.extend([
                ((zr.x, zr.y), (zr.right, zr.y)),
                ((zr.x, zr.bottom), (zr.right, zr.bottom)),
                ((zr.x, zr.y), (zr.x, zr.bottom)),
                ((zr.right, zr.y), (zr.right, zr.bottom)),
            ])

    fallback_rels = candidates if candidates is not None else (0.0, -0.22, 0.22, -0.38, 0.38, -0.55, 0.55, -0.72, 0.72)

    for eid, pts, lbl_html, font_size in labeled_edges:
        if not lbl_html or not pts:
            result[eid] = 0.0
            continue
        tw, th = measure_text_box(lbl_html, font_size)
        if tw <= 0 or th <= 0:
            result[eid] = 0.0
            continue
        own_segs = _polyline_segments(pts)
        own_corners = list(pts[1:-1])
        other_segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
        cross_pts: list[tuple[float, float]] = []
        for oeid, opx in all_polylines.items():
            if oeid == eid:
                continue
            osegs = _polyline_segments(opx)
            other_segs.extend(osegs)
            for a, b in own_segs:
                for c, d in osegs:
                    ip = _segment_intersection_point(a, b, c, d)
                    if ip is not None:
                        cross_pts.append(ip)

        rel_cands = _line_label_rel_candidates(pts, tw, th, extra_rels=fallback_rels)
        best_rel = 0.0
        best_pen: Optional[tuple[int, int, int, int, float, int, float]] = None
        for rel, seg_rank, mid_dist, clears_c in rel_cands:
            px, py = point_along_polyline(pts, rel)
            raw_lrect = Rect(px - tw / 2.0, py - th / 2.0, tw, th)
            lrect = raw_lrect.expand(1.5)
            coll = 0
            node_near = 0
            ov_area = 0.0
            for obs in obstacles:
                if lrect.intersects(obs.rect, margin=1.0):
                    coll += 1
                    dx = min(lrect.right, obs.rect.right) - max(lrect.x, obs.rect.x)
                    dy = min(lrect.bottom, obs.rect.bottom) - max(lrect.y, obs.rect.y)
                    ov_area += max(0.0, dx) * max(0.0, dy)
                elif obs.kind == "node" and raw_lrect.intersects(obs.rect, margin=6.0):
                    node_near += 1
            for pr in placed_rects:
                if lrect.intersects(pr, margin=2.0):
                    coll += 1
                    dx = min(lrect.right, pr.right) - max(lrect.x, pr.x)
                    dy = min(lrect.bottom, pr.bottom) - max(lrect.y, pr.y)
                    ov_area += max(0.0, dx) * max(0.0, dy)
            for a, b in other_segs:
                if _segment_intersects_rect(a, b, lrect, shrink=0.0):
                    coll += 1
                    ov_area += 50.0
            cross_hits = 0
            lcross = lrect.expand(4.0)
            for cx_p, cy_p in cross_pts:
                if lcross.x <= cx_p <= lcross.right and lcross.y <= cy_p <= lcross.bottom:
                    cross_hits += 1
                    ov_area += 40.0
            corner_hits = 0 if clears_c else 1
            for vx, vy in own_corners:
                if lrect.x <= vx <= lrect.right and lrect.y <= vy <= lrect.bottom:
                    corner_hits += 1
            border_hits = 0
            for a, b in border_segs:
                if _segment_intersects_rect(a, b, lrect, shrink=0.0):
                    border_hits += 1
                    ov_area += 50.0
            pen = (coll, border_hits, cross_hits, node_near, corner_hits, ov_area, seg_rank, mid_dist)
            if coll == 0 and cross_hits == 0 and corner_hits == 0 and border_hits == 0 and seg_rank == 0 and mid_dist < 0.01:
                best_rel = rel
                best_pen = pen
                break
            if best_pen is None or pen < best_pen:
                best_pen = pen
                best_rel = rel
        px, py = point_along_polyline(pts, best_rel)
        placed_rects.append(Rect(px - tw / 2.0, py - th / 2.0, tw, th).expand(1.5))
        result[eid] = best_rel
    return result


# ---------------------------------------------------------------------------
# Self-checking Draw.io XML Layout Auditor
# ---------------------------------------------------------------------------

@dataclass
class LayoutProblem:
    page: str
    kind: str
    message: str


def _parse_style(style: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (style or "").split(";"):
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
        else:
            out[part.strip()] = ""
    return out


def _is_legend_id(cid: str) -> bool:
    return (
        cid == "legend_box"
        or cid.startswith("leg_")
        or cid.startswith("pleg_")
        or cid.startswith("sleg_")
        or cid.startswith("rleg_")
    )


def _is_rack_chrome_id(cid: str) -> bool:
    return cid.startswith("rack_") and ("_rail_" in cid or "_cap_" in cid or "_bg" in cid or "_u_" in cid)


def _is_zone_id(cid: str, st: dict[str, str], child_count: int, rect: Rect) -> bool:
    if cid in ("legend_box", "phys_downlink_region"):
        return cid == "phys_downlink_region"
    if _is_legend_id(cid) or cid.startswith("rack_") or cid.startswith("srv_"):
        return False
    if "text" in st and st.get("text") == "":
        return False
    if st.get("shape") in ("cloud",) or "shape=mxgraph" in ";".join(st.keys()):
        return False
    if cid in ("security_boundary", "core_area", "secops_pool", "cluster_pool", "phys_srv_zone",
               "ot_security_boundary", "agg_band", "access_band",
               "sec_center_outer", "sec_srv_zone", "sec_core_zone", "sec_ops_zone",
               "phys_otfw_box", "phys_secops_box", "phys_agg_box"):
        return True
    if cid.startswith("zone_") or cid.startswith("sec_dom_"):
        return True
    # Generic container heuristic
    if st.get("dashed") == "1" and rect.area >= 12000 and child_count == 0:
        return True
    if st.get("verticalAlign") == "top" and rect.area >= 20000 and "fillColor" in st:
        return True
    return False


def _zone_title_rect(rect: Rect, value: str, st: dict[str, str]) -> Optional[Rect]:
    if not value or not value.strip():
        return None
    fs = float(st.get("fontSize", "12") or 12)
    tw, th = measure_text_box(value, fs)
    if tw <= 0 or th <= 0:
        return None
    align = st.get("align", "center").lower()
    valign = st.get("verticalAlign", "middle").lower()
    sl = float(st.get("spacingLeft", "0") or 0)
    st_pad = float(st.get("spacingTop", "0") or 0)
    if align == "left":
        tx = rect.x + sl
    elif align == "right":
        tx = rect.right - tw
    else:
        tx = rect.cx - tw / 2.0
    if valign == "top":
        ty = rect.y + st_pad
    elif valign == "bottom":
        ty = rect.bottom - th
    else:
        ty = rect.cy - th / 2.0
    return Rect(tx, ty, tw, th)


def _is_meta_text_id(cid: str) -> bool:
    low = cid.lower()
    if low in ("title", "version_top", "version_footer", "phys_title", "phys_ver_top", "phys_version",
               "sec_title", "sec_ver_top", "sec_footer", "rack_title", "rack_ver_top", "rack_version_footer",
               "cluster_title", "cluster_sub", "fw_gateway_label", "sec_isolation_policy",
               "phys_downlink_label", "rack_empty"):
        return True
    if low.endswith("_stat") or low.endswith("_hdr") or low.endswith("_ulbl") or low.endswith("_rlbl"):
        return True
    if "_u_" in low and low.startswith("rack_"):
        return True
    return False


def audit_drawio_layout(xml_str: str) -> list[LayoutProblem]:
    """Audit every <diagram> page in a .drawio XML string for layout & integrity problems."""
    problems: list[LayoutProblem] = []
    if not xml_str or not xml_str.strip():
        return [LayoutProblem("<root>", "xml_integrity", "Empty Draw.io XML")]
    try:
        mxfile = ET.fromstring(xml_str.strip())
    except ET.ParseError as exc:
        return [LayoutProblem("<root>", "xml_integrity", f"XML parse error: {exc}")]

    diagrams = mxfile.findall("diagram") if mxfile.tag == "mxfile" else []
    if not diagrams:
        return [LayoutProblem("<root>", "xml_integrity", "No <diagram> pages found")]

    for diag in diagrams:
        page_name = diag.attrib.get("name") or diag.attrib.get("id") or "Diagram"
        mgm = diag.find("mxGraphModel")
        if mgm is None:
            problems.append(LayoutProblem(page_name, "xml_integrity", "Missing <mxGraphModel>"))
            continue
        pw = float(mgm.attrib.get("pageWidth", "1360"))
        ph = float(mgm.attrib.get("pageHeight", "960"))
        canvas = Rect(0.0, 0.0, pw, ph)
        cells = mgm.findall("./root/mxCell")

        # 1. XML integrity: duplicate IDs and broken refs
        seen_ids: set[str] = set()
        by_id: dict[str, ET.Element] = {}
        for c in cells:
            cid = c.attrib.get("id", "")
            if cid in seen_ids:
                problems.append(LayoutProblem(page_name, "xml_integrity", f"Duplicate cell id '{cid}'"))
            seen_ids.add(cid)
            by_id[cid] = c

        for c in cells:
            cid = c.attrib.get("id", "")
            if cid == "0":
                continue
            par = c.attrib.get("parent", "")
            if par and par not in by_id:
                problems.append(LayoutProblem(page_name, "xml_integrity", f"Cell '{cid}' has broken parent='{par}'"))
            if c.attrib.get("edge") == "1":
                for attr in ("source", "target"):
                    ref = c.attrib.get(attr, "")
                    if ref and ref not in by_id:
                        problems.append(LayoutProblem(page_name, "xml_integrity", f"Edge '{cid}' has broken {attr}='{ref}'"))

        # Helper: absolute offset of parent chain
        def _abs_origin(cell: ET.Element) -> tuple[float, float]:
            ox, oy = 0.0, 0.0
            cur = cell
            visited: set[str] = set()
            while cur is not None:
                pid = cur.attrib.get("parent", "")
                if not pid or pid in ("0", "1") or pid in visited:
                    break
                visited.add(pid)
                pc = by_id.get(pid)
                if pc is None:
                    break
                pg = pc.find("mxGeometry")
                if pg is not None and pg.attrib.get("relative") != "1":
                    ox += float(pg.attrib.get("x", "0") or 0)
                    oy += float(pg.attrib.get("y", "0") or 0)
                cur = pc
            return ox, oy

        children_by_parent: dict[str, list[ET.Element]] = {}
        for c in cells:
            par = c.attrib.get("parent", "")
            if par:
                children_by_parent.setdefault(par, []).append(c)

        # Classify top-level vertices (parent == '1')
        all_vertex_rects: dict[str, Rect] = {}
        device_icons: dict[str, Rect] = {}  # non-zone, non-legend, non-text device icon rect
        device_labels: dict[str, Rect] = {}  # owner_id -> label rect
        zone_rects: dict[str, Rect] = {}
        zone_titles: dict[str, Rect] = {}
        badge_rects: dict[str, Rect] = {}
        srv_body_owner: dict[str, str] = {}  # srv_X_body -> srv_X
        port_to_srv: dict[str, str] = {}  # srv_X_top_ge_0 -> srv_X_body

        for c in cells:
            if c.attrib.get("vertex") != "1":
                continue
            cid = c.attrib.get("id", "")
            par = c.attrib.get("parent", "")
            if par != "1":
                continue
            g = c.find("mxGeometry")
            if g is None:
                continue
            st = _parse_style(c.attrib.get("style", ""))
            x = float(g.attrib.get("x", "0") or 0)
            y = float(g.attrib.get("y", "0") or 0)
            w = float(g.attrib.get("width", "0") or 0)
            h = float(g.attrib.get("height", "0") or 0)
            rect = Rect(x, y, w, h)
            all_vertex_rects[cid] = rect

            if not contains(canvas, rect, tol=2.0):
                problems.append(LayoutProblem(
                    page_name, "out_of_bounds",
                    f"Cell '{cid}' ({rect.x:.0f},{rect.y:.0f},{rect.right:.0f},{rect.bottom:.0f}) outside canvas ({pw:.0f}x{ph:.0f})",
                ))

            if _is_legend_id(cid) or _is_rack_chrome_id(cid):
                continue
            if cid.startswith("rack_dev_"):
                # Rack elevations are vertical stacks inside rails; skip edge/overlap checks
                continue

            # Badges (physical server XGE numeric badges)
            if cid.endswith("_badge"):
                badge_rects[cid] = rect
                if cid.startswith("srv_") and ("_top_" in cid or "_bottom_" in cid):
                    parts = cid.split("_top_" if "_top_" in cid else "_bottom_")
                    port_to_srv[cid] = f"{parts[0]}_body"
                continue

            # Physical server chassis parts
            if cid.startswith("srv_"):
                if cid.endswith("_body"):
                    device_icons[cid] = rect
                    srv_body_owner[cid] = cid
                elif "_top_" in cid or "_bottom_" in cid:
                    if cid.endswith("_lbl"):
                        continue
                    if "_bond_" in cid:
                        continue
                    parts = cid.split("_top_" if "_top_" in cid else "_bottom_")
                    port_to_srv[cid] = f"{parts[0]}_body"
                continue

            kids = children_by_parent.get(cid, [])
            val = c.attrib.get("value", "")

            # Standalone text labels
            if "text" in st and st.get("text") == "":
                if cid in ("cluster_title", "phys_downlink_label"):
                    tw, th = measure_text_box(val, float(st.get("fontSize", "12") or 12))
                    al = st.get("align", "left")
                    tx = rect.x if al == "left" else (rect.right - tw if al == "right" else rect.cx - tw / 2.0)
                    zone_titles[cid] = Rect(tx, rect.cy - th / 2.0, tw, th)
                continue

            # Zone/pool container boxes
            if _is_zone_id(cid, st, len(kids), rect):
                zone_rects[cid] = rect
                zt = _zone_title_rect(rect, val, st)
                if zt is not None:
                    zone_titles[cid] = zt
                continue

            # Composite group icon vs simple icon
            if kids:
                child_lbl_rect: Optional[Rect] = None
                body_min_x, body_min_y = float("inf"), float("inf")
                body_max_x, body_max_y = float("-inf"), float("-inf")
                for k in kids:
                    if k.attrib.get("vertex") != "1":
                        continue
                    kg = k.find("mxGeometry")
                    if kg is None or kg.attrib.get("relative") == "1":
                        continue
                    kx = x + float(kg.attrib.get("x", "0") or 0)
                    ky = y + float(kg.attrib.get("y", "0") or 0)
                    kw = float(kg.attrib.get("width", "0") or 0)
                    kh = float(kg.attrib.get("height", "0") or 0)
                    kid_id = k.attrib.get("id", "")
                    if kid_id.endswith("_label"):
                        kval = k.attrib.get("value", "")
                        kst = _parse_style(k.attrib.get("style", ""))
                        kfs = float(kst.get("fontSize", "11") or 11)
                        tw, th = measure_text_box(kval, kfs)
                        if tw > 0 and th > 0:
                            child_lbl_rect = Rect(kx + kw / 2.0 - tw / 2.0, ky, tw, th)
                    else:
                        body_min_x = min(body_min_x, kx)
                        body_min_y = min(body_min_y, ky)
                        body_max_x = max(body_max_x, kx + kw)
                        body_max_y = max(body_max_y, ky + kh)
                if body_min_x < float("inf"):
                    device_icons[cid] = Rect(body_min_x, body_min_y, body_max_x - body_min_x, body_max_y - body_min_y)
                else:
                    device_icons[cid] = rect
                if child_lbl_rect is not None:
                    device_labels[cid] = child_lbl_rect
                    if not contains(canvas, child_lbl_rect, tol=4.0):
                        problems.append(LayoutProblem(
                            page_name, "out_of_bounds",
                            f"Label of '{cid}' outside canvas ({pw:.0f}x{ph:.0f})",
                        ))
            else:
                device_icons[cid] = rect
                if val and val.strip():
                    lpos = st.get("labelPosition", "center")
                    vlpos = st.get("verticalLabelPosition", "middle")
                    fs = float(st.get("fontSize", "11") or 11)
                    if lpos == "left":
                        sp = float(st.get("spacingRight", "4") or 4)
                        lr = node_label_rect(rect, val, "left", fs, spacing=sp)
                    elif lpos == "right":
                        sp = float(st.get("spacingLeft", "4") or 4)
                        lr = node_label_rect(rect, val, "right", fs, spacing=sp)
                    elif vlpos == "bottom":
                        sp = float(st.get("spacingTop", "3") or 3)
                        lr = node_label_rect(rect, val, "bottom", fs, spacing=sp)
                    elif vlpos == "top":
                        sp = float(st.get("spacingBottom", "3") or 3)
                        lr = node_label_rect(rect, val, "top", fs, spacing=sp)
                    else:
                        # Centered inside shape (e.g. cloud / downlink chip) - part of icon itself
                        lr = None
                    if lr is not None:
                        device_labels[cid] = lr
                        if not contains(canvas, lr, tol=4.0):
                            problems.append(LayoutProblem(
                                page_name, "out_of_bounds",
                                f"Label of '{cid}' ({lr.x:.0f},{lr.y:.0f},{lr.right:.0f},{lr.bottom:.0f}) outside canvas ({pw:.0f}x{ph:.0f})",
                            ))

        # 2. Check node_overlap (device icon vs icon, label vs label, icon vs other label)
        dev_keys = sorted(device_icons.keys())
        for i in range(len(dev_keys)):
            k1 = dev_keys[i]
            r1 = device_icons[k1]
            for j in range(i + 1, len(dev_keys)):
                k2 = dev_keys[j]
                r2 = device_icons[k2]
                if separation(r1, r2) < -1.0:
                    problems.append(LayoutProblem(
                        page_name, "node_overlap",
                        f"Icons '{k1}' and '{k2}' overlap (sep={separation(r1, r2):.1f}px)",
                    ))
        lbl_keys = sorted(device_labels.keys())
        for i in range(len(lbl_keys)):
            k1 = lbl_keys[i]
            l1 = device_labels[k1]
            for j in range(i + 1, len(lbl_keys)):
                k2 = lbl_keys[j]
                l2 = device_labels[k2]
                if separation(l1, l2) < -1.0:
                    problems.append(LayoutProblem(
                        page_name, "node_overlap",
                        f"Labels of '{k1}' and '{k2}' overlap (sep={separation(l1, l2):.1f}px)",
                    ))
        for lk, lrect in device_labels.items():
            for dk, drect in device_icons.items():
                if lk == dk:
                    continue
                if separation(lrect, drect) < -1.0:
                    problems.append(LayoutProblem(
                        page_name, "node_overlap",
                        f"Label of '{lk}' overlaps icon '{dk}' (sep={separation(lrect, drect):.1f}px)",
                    ))
            for zk, zt in zone_titles.items():
                if separation(lrect, zt) < -1.0:
                    problems.append(LayoutProblem(
                        page_name, "node_overlap",
                        f"Label of '{lk}' overlaps zone title '{zk}' (sep={separation(lrect, zt):.1f}px)",
                    ))

        # 3. Reconstruct top-level edges (ignore internal composite artwork edges with parent != '1')
        edge_polylines: dict[str, list[tuple[float, float]]] = {}
        edge_endpoints: dict[str, tuple[str, str]] = {}
        edge_styles: dict[str, dict[str, str]] = {}
        edge_labels: list[tuple[str, Rect]] = []

        def _edge_anchor_point(cid: str, st: dict[str, str], is_src: bool) -> Optional[tuple[float, float]]:
            # Check top-level vertices first, else nested port cells
            r = all_vertex_rects.get(cid)
            if r is None:
                cell = by_id.get(cid)
                if cell is None:
                    return None
                g = cell.find("mxGeometry")
                if g is None:
                    return None
                ox, oy = _abs_origin(cell)
                r = Rect(
                    ox + float(g.attrib.get("x", "0") or 0),
                    oy + float(g.attrib.get("y", "0") or 0),
                    float(g.attrib.get("width", "0") or 0),
                    float(g.attrib.get("height", "0") or 0),
                )
            kx = "exitX" if is_src else "entryX"
            ky = "exitY" if is_src else "entryY"
            fx = float(st.get(kx, "0.5") or 0.5)
            fy = float(st.get(ky, "0.5") or 0.5)
            return (r.x + r.w * fx, r.y + r.h * fy)

        # Map edge_id -> child edgeLabel cells
        child_edge_labels: dict[str, list[ET.Element]] = {}
        for c in cells:
            if c.attrib.get("vertex") == "1" and c.attrib.get("connectable") == "0":
                par = c.attrib.get("parent", "")
                if par in by_id and by_id[par].attrib.get("edge") == "1":
                    child_edge_labels.setdefault(par, []).append(c)

        for c in cells:
            if c.attrib.get("edge") != "1":
                continue
            if c.attrib.get("parent", "1") != "1":
                continue
            eid = c.attrib.get("id", "")
            if _is_legend_id(eid):
                continue
            st = _parse_style(c.attrib.get("style", ""))
            g = c.find("mxGeometry")
            if g is None:
                continue
            src = c.attrib.get("source", "")
            dst = c.attrib.get("target", "")
            sp_el = g.find("mxPoint[@as='sourcePoint']")
            tp_el = g.find("mxPoint[@as='targetPoint']")
            p0: Optional[tuple[float, float]] = None
            p1: Optional[tuple[float, float]] = None
            if sp_el is not None:
                p0 = (float(sp_el.attrib.get("x", "0") or 0), float(sp_el.attrib.get("y", "0") or 0))
            elif src:
                p0 = _edge_anchor_point(src, st, True)
            if tp_el is not None:
                p1 = (float(tp_el.attrib.get("x", "0") or 0), float(tp_el.attrib.get("y", "0") or 0))
            elif dst:
                p1 = _edge_anchor_point(dst, st, False)
            if p0 is None or p1 is None:
                continue

            wpts: list[tuple[float, float]] = []
            arr = g.find("Array[@as='points']")
            if arr is not None:
                for pt in arr.findall("mxPoint"):
                    wpts.append((float(pt.attrib.get("x", "0") or 0), float(pt.attrib.get("y", "0") or 0)))
            poly = _simplify_polyline([p0, *wpts, p1])
            edge_polylines[eid] = poly
            edge_endpoints[eid] = (src, dst)
            edge_styles[eid] = st

            # Out-of-bounds check on waypoints
            for px, py in poly:
                if px < -2.0 or py < -2.0 or px > pw + 2.0 or py > ph + 2.0:
                    problems.append(LayoutProblem(
                        page_name, "out_of_bounds",
                        f"Edge '{eid}' point ({px:.0f},{py:.0f}) outside canvas ({pw:.0f}x{ph:.0f})",
                    ))

            # Collect inline edge label & child edgeLabel cells
            val = c.attrib.get("value", "")
            if val and val.strip():
                fs = float(st.get("fontSize", "10") or 10)
                tw, th = measure_text_box(val, fs)
                px, py = point_along_polyline(poly, 0.0)
                edge_labels.append((eid, Rect(px - tw / 2.0, py - th / 2.0, tw, th)))
            for lbl_c in child_edge_labels.get(eid, []):
                lv = lbl_c.attrib.get("value", "")
                if not lv or not lv.strip():
                    continue
                lst = _parse_style(lbl_c.attrib.get("style", ""))
                lfs = float(lst.get("fontSize", "10") or 10)
                lg = lbl_c.find("mxGeometry")
                rel_x = float(lg.attrib.get("x", "0") or 0) if lg is not None else 0.0
                tw, th = measure_text_box(lv, lfs)
                px, py = point_along_polyline(poly, rel_x)
                edge_labels.append((eid, Rect(px - tw / 2.0, py - th / 2.0, tw, th)))

        # Helper: point-to-rect, point-to-segment and segment-to-rect Euclidean distance
        def _pt_rect_d(p: tuple[float, float], r: Rect) -> float:
            dx = max(r.x - p[0], 0.0, p[0] - r.right)
            dy = max(r.y - p[1], 0.0, p[1] - r.bottom)
            return math.hypot(dx, dy)

        def _pt_to_seg_dist(pt: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
            dx, dy = b[0] - a[0], b[1] - a[1]
            l2 = dx * dx + dy * dy
            if l2 < 1e-9:
                return math.hypot(pt[0] - a[0], pt[1] - a[1])
            t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / l2))
            return math.hypot(pt[0] - (a[0] + t * dx), pt[1] - (a[1] + t * dy))

        def _seg_to_rect_dist(a: tuple[float, float], b: tuple[float, float], r: Rect) -> float:
            if _segment_intersects_rect(a, b, r, shrink=0.0):
                return 0.0
            corners = ((r.x, r.y), (r.right, r.y), (r.x, r.bottom), (r.right, r.bottom))
            redges = (
                ((r.x, r.y), (r.right, r.y)),
                ((r.x, r.bottom), (r.right, r.bottom)),
                ((r.x, r.y), (r.x, r.bottom)),
                ((r.right, r.y), (r.right, r.bottom)),
            )
            for c0, c1 in redges:
                if _segments_cross(a, b, c0, c1):
                    return 0.0
            return min(
                _pt_rect_d(a, r),
                _pt_rect_d(b, r),
                *(_pt_to_seg_dist(cn, a, b) for cn in corners),
            )

        # 4. Edge-vs-node, edge-vs-badge, edge-vs-label, edge-vs-zone_title + edge_hugs_node + edge_hugs_zone_border
        for eid, poly in edge_polylines.items():
            src, dst = edge_endpoints[eid]
            est = edge_styles.get(eid, {})
            src_srv = port_to_srv.get(src, src if src in srv_body_owner else "")
            dst_srv = port_to_srv.get(dst, dst if dst in srv_body_owner else "")
            ep_skip = {src, dst}
            if src in port_to_srv:
                ep_skip.add(port_to_srv[src])
            if dst in port_to_srv:
                ep_skip.add(port_to_srv[dst])
            segs = _polyline_segments(poly)
            n_segs = len(segs)
            hugged_nodes: set[str] = set()
            hugged_zones: set[str] = set()

            # Enforce outward-normal exit/entry stub clearance for multi-segment polylines
            if len(poly) >= 3:
                if src in device_icons or src in badge_rects or src_srv in device_icons:
                    s_rect = badge_rects.get(src) or device_icons.get(src) or device_icons.get(src_srv)
                    ex_fx = float(est.get("exitX", "0.5") or 0.5)
                    ex_fy = float(est.get("exitY", "0.5") or 0.5)
                    ex_side = _exit_side_from_anchor(ex_fx, ex_fy)
                    nx_o, ny_o = _side_normal(ex_side)
                    p0, p1 = poly[0], poly[1]
                    dot0 = (p1[0] - p0[0]) * nx_o + (p1[1] - p0[1]) * ny_o
                    d1 = _pt_rect_d(p1, s_rect)
                    pierced_s = _segment_intersects_rect(p0, p1, s_rect, shrink=1.5)
                    if dot0 < 5.5 or d1 < 6.0 or pierced_s:
                        problems.append(LayoutProblem(
                            page_name, "edge_hugs_node",
                            f"Edge '{eid}' ({src}->{dst}) first seg hugs/mis-exits src '{src}' (dot={dot0:.1f}px, dist={d1:.1f}px, pierced={pierced_s})",
                        ))
                        hugged_nodes.add(src)
                if dst in device_icons or dst in badge_rects or dst_srv in device_icons:
                    d_rect = badge_rects.get(dst) or device_icons.get(dst) or device_icons.get(dst_srv)
                    en_fx = float(est.get("entryX", "0.5") or 0.5)
                    en_fy = float(est.get("entryY", "0.5") or 0.5)
                    en_side = _exit_side_from_anchor(en_fx, en_fy)
                    ex_n, ey_n = _side_normal(en_side)
                    pm2, pm1 = poly[-2], poly[-1]
                    dot1 = (pm2[0] - pm1[0]) * ex_n + (pm2[1] - pm1[1]) * ey_n
                    dm2 = _pt_rect_d(pm2, d_rect)
                    pierced_d = _segment_intersects_rect(pm2, pm1, d_rect, shrink=1.5)
                    if dot1 < 5.5 or dm2 < 6.0 or pierced_d:
                        problems.append(LayoutProblem(
                            page_name, "edge_hugs_node",
                            f"Edge '{eid}' ({src}->{dst}) last seg hugs/mis-enters dst '{dst}' (dot={dot1:.1f}px, dist={dm2:.1f}px, pierced={pierced_d})",
                        ))
                        hugged_nodes.add(dst)

            for si, (a, b) in enumerate(segs):
                is_first = (si == 0)
                is_last = (si == n_segs - 1)
                stub_exempt: set[str] = set()
                if is_first:
                    stub_exempt.add(src)
                    if src_srv:
                        stub_exempt.add(src_srv)
                if is_last:
                    stub_exempt.add(dst)
                    if dst_srv:
                        stub_exempt.add(dst_srv)

                for dk, drect in device_icons.items():
                    if dk not in ep_skip and _segment_intersects_rect(a, b, drect, shrink=1.5):
                        problems.append(LayoutProblem(
                            page_name, "edge_pierces_node",
                            f"Edge '{eid}' ({src}->{dst}) pierces node '{dk}'",
                        ))
                        hugged_nodes.add(dk)
                    elif dk not in stub_exempt and dk not in hugged_nodes:
                        nd = _seg_to_rect_dist(a, b, drect)
                        if nd < 6.0:
                            problems.append(LayoutProblem(
                                page_name, "edge_hugs_node",
                                f"Edge '{eid}' ({src}->{dst}) seg#{si} hugs node '{dk}' (dist={nd:.1f}px < 6px)",
                            ))
                            hugged_nodes.add(dk)
                for bk, brect in badge_rects.items():
                    b_srv = port_to_srv.get(bk, "")
                    b_same_srv_stub = (is_first and src_srv and b_srv == src_srv) or (is_last and dst_srv and b_srv == dst_srv)
                    if bk not in ep_skip and _segment_intersects_rect(a, b, brect, shrink=1.0):
                        problems.append(LayoutProblem(
                            page_name, "edge_pierces_node",
                            f"Edge '{eid}' ({src}->{dst}) pierces badge '{bk}'",
                        ))
                        hugged_nodes.add(bk)
                    elif (not b_same_srv_stub) and bk not in stub_exempt and bk not in hugged_nodes:
                        bd = _seg_to_rect_dist(a, b, brect)
                        if bd < 6.0:
                            problems.append(LayoutProblem(
                                page_name, "edge_hugs_node",
                                f"Edge '{eid}' ({src}->{dst}) seg#{si} hugs badge '{bk}' (dist={bd:.1f}px < 6px)",
                            ))
                            hugged_nodes.add(bk)
                for lk, lrect in device_labels.items():
                    if _segment_intersects_rect(a, b, lrect, shrink=1.0):
                        problems.append(LayoutProblem(
                            page_name, "edge_pierces_label",
                            f"Edge '{eid}' ({src}->{dst}) pierces label of '{lk}'",
                        ))
                for zk, zt in zone_titles.items():
                    if _segment_intersects_rect(a, b, zt, shrink=1.0):
                        problems.append(LayoutProblem(
                            page_name, "edge_pierces_label",
                            f"Edge '{eid}' ({src}->{dst}) pierces zone title '{zk}'",
                        ))
                for zk, zr in zone_rects.items():
                    if zk in hugged_zones:
                        continue
                    borders = (
                        ((zr.x, zr.y), (zr.right, zr.y)),
                        ((zr.x, zr.bottom), (zr.right, zr.bottom)),
                        ((zr.x, zr.y), (zr.x, zr.bottom)),
                        ((zr.right, zr.y), (zr.right, zr.bottom)),
                    )
                    for bp0, bp1 in borders:
                        pm = _parallel_seg_metrics(a, b, bp0, bp1)
                        if pm is not None and pm[0] < 6.0 and pm[1] >= 20.0:
                            problems.append(LayoutProblem(
                                page_name, "edge_hugs_zone_border",
                                f"Edge '{eid}' ({src}->{dst}) seg#{si} hugs zone '{zk}' border (dist={pm[0]:.1f}px, ov={pm[1]:.0f}px)",
                            ))
                            hugged_zones.add(zk)
                            break

        # 5. Edge collinear overlap & edge_too_close
        eids = sorted(edge_polylines.keys())
        for i in range(len(eids)):
            e1 = eids[i]
            s1 = _polyline_segments(edge_polylines[e1])
            n1 = len(s1)
            for j in range(i + 1, len(eids)):
                e2 = eids[j]
                s2 = _polyline_segments(edge_polylines[e2])
                n2 = len(s2)
                found_ov = False
                found_close = False
                for i1, (a, b) in enumerate(s1):
                    for i2, (c, d) in enumerate(s2):
                        ov = _collinear_overlap_len(a, b, c, d, tol=3.0, min_overlap=10.0)
                        if ov > 0 and not found_ov:
                            problems.append(LayoutProblem(
                                page_name, "edge_collinear_overlap",
                                f"Edges '{e1}' and '{e2}' overlap collinearly ({ov:.0f}px)",
                            ))
                            found_ov = True
                            break
                        if not found_close:
                            pm = _parallel_seg_metrics(a, b, c, d)
                            if pm is not None and pm[0] > 3.0 and pm[1] >= 18.0:
                                is_stub_pair = (i1 in (0, n1 - 1)) or (i2 in (0, n2 - 1))
                                min_sep = 6.5 if is_stub_pair else 8.5
                                if pm[0] < min_sep:
                                    problems.append(LayoutProblem(
                                        page_name, "edge_too_close",
                                        f"Edges '{e1}' and '{e2}' parallel tracks too close (dist={pm[0]:.1f}px < {min_sep:.1f}px, ov={pm[1]:.0f}px)",
                                    ))
                                    found_close = True
                    if found_ov:
                        break

        # 6. Edge label collisions (including crossing other edges & zone borders)
        zone_border_segs: list[tuple[str, tuple[float, float], tuple[float, float]]] = []
        for zk, zr in zone_rects.items():
            zone_border_segs.extend([
                (zk, (zr.x, zr.y), (zr.right, zr.y)),
                (zk, (zr.x, zr.bottom), (zr.right, zr.bottom)),
                (zk, (zr.x, zr.y), (zr.x, zr.bottom)),
                (zk, (zr.right, zr.y), (zr.right, zr.bottom)),
            ])
        for i, (eid, lrect) in enumerate(edge_labels):
            for dk, drect in device_icons.items():
                if separation(lrect, drect) < -1.0:
                    problems.append(LayoutProblem(
                        page_name, "edge_label_collision",
                        f"Edge label '{eid}' collides with icon '{dk}'",
                    ))
            for bk, brect in badge_rects.items():
                if separation(lrect, brect) < -1.0:
                    problems.append(LayoutProblem(
                        page_name, "edge_label_collision",
                        f"Edge label '{eid}' collides with badge '{bk}'",
                    ))
            for lk, dlr in device_labels.items():
                if separation(lrect, dlr) < -1.0:
                    problems.append(LayoutProblem(
                        page_name, "edge_label_collision",
                        f"Edge label '{eid}' collides with label of '{lk}'",
                    ))
            for zk, zt in zone_titles.items():
                if separation(lrect, zt) < -1.0:
                    problems.append(LayoutProblem(
                        page_name, "edge_label_collision",
                        f"Edge label '{eid}' collides with zone title '{zk}'",
                    ))
            for oeid, opoly in edge_polylines.items():
                if oeid == eid:
                    continue
                for sa, sb in _polyline_segments(opoly):
                    if _segment_intersects_rect(sa, sb, lrect, shrink=1.0):
                        problems.append(LayoutProblem(
                            page_name, "edge_label_collision",
                            f"Edge label '{eid}' crosses edge '{oeid}'",
                        ))
                        break
            seen_zb: set[str] = set()
            for zk, za, zb in zone_border_segs:
                if zk in seen_zb:
                    continue
                if _segment_intersects_rect(za, zb, lrect, shrink=1.0):
                    problems.append(LayoutProblem(
                        page_name, "edge_label_collision",
                        f"Edge label '{eid}' crosses zone '{zk}' border",
                    ))
                    seen_zb.add(zk)
            for j in range(i + 1, len(edge_labels)):
                oeid, orect = edge_labels[j]
                if separation(lrect, orect) < -1.0:
                    problems.append(LayoutProblem(
                        page_name, "edge_label_collision",
                        f"Edge label '{eid}' collides with edge label '{oeid}'",
                    ))

    return problems
